"""Shared fixtures. Every pipeline test runs offline against a tmp DuckDB file."""

import dlt
import pytest
from dlt.common.configuration.container import Container
from dlt.common.configuration.providers import EnvironProvider, StringTomlProvider
from dlt.common.configuration.specs.config_providers_context import (
    ConfigProvidersContainer,
)
from dlt.common.configuration.specs.pluggable_run_context import PluggableRunContext

from ingestion import cli, ledger
from ingestion.sources import registry
from ingestion.sources.inbox import imap
from tests.fake_imap import FakeImap, Mailbox

DEST = "raw_dev"


@pytest.fixture(autouse=True)
def no_local_env_file(tmp_path, monkeypatch):
    """Keep the developer's own `.env` out of every test."""
    monkeypatch.setattr(cli, "ENV_DIR", tmp_path)


# The dummy source has a shared default and two profiles, `a` and `b`.
# `credentials` and `items` are sub-tables, but they are not profiles.
TEST_CONFIG = """
[destination.raw_dev]
destination_type = "duckdb"

# DuckDB cannot load via staging, so the staging test uses dlt's dummy
# destination. Its jobs complete at once and keep no data.
[destination.raw_staged]
destination_type = "dummy"
completed_prob = 1.0

[destination.local_stage]
destination_type = "filesystem"

# A type-level section: not a destination name.
[destination.motherduck.credentials]
database = "fake"

[ingestion.destinations.raw_staged]
staging = "local_stage"

[sources.dummy]
profiles = ["a", "b"]
rows = 3

[sources.dummy.credentials]
token = "fake"

[sources.dummy.items]
note = "resource config"

[sources.dummy.a]
rows = 2

[sources.dummy.b]
rows = 4
"""


@dlt.source
def dummy(profile: str | None = None, since=None, rows: int = dlt.config.value):
    """A source with one incremental resource. It yields `rows` items."""

    # dlt binds an incremental cursor through the parameter default.
    @dlt.resource(primary_key=("profile", "id"), write_disposition="merge")
    def items(cursor=dlt.sources.incremental("id", initial_value=0)):  # noqa: B008
        yield [{"id": i, "profile": profile} for i in range(1, rows + 1)]

    return items


@dlt.source
def broken(profile: str | None = None, since=None):
    """A source whose resource fails during extract."""

    @dlt.resource
    def items():
        raise RuntimeError("boom")
        yield

    return items


@pytest.fixture
def pipeline_env(tmp_path, monkeypatch):
    """Point dlt at tmp folders and test config, and register the test sources.

    The DuckDB file sits in a folder that does not exist yet, so the factory
    must create it.
    """
    # dlt resolves `.dlt/` from the cwd when it first loads the run context.
    # Load it from the repo root, so later tests still find `.dlt/config.toml`.
    Container()[PluggableRunContext]
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("DLT_DATA_DIR", str(tmp_path / "dlt_data"))
    monkeypatch.setattr(ledger, "ROOT", tmp_path)  # pipeline state in tmp
    monkeypatch.setenv(
        "DESTINATION__LOCAL_STAGE__BUCKET_URL", (tmp_path / "stage").as_uri()
    )
    monkeypatch.setenv(
        "DESTINATION__RAW_DEV__CREDENTIALS", str(tmp_path / "data" / "raw_dev.duckdb")
    )
    monkeypatch.setitem(
        registry.SOURCES,
        "dummy",
        registry.SourceSpec(name="dummy", kind="custom", build=dummy, profiles=True),
    )
    monkeypatch.setitem(
        registry.SOURCES,
        "broken",
        registry.SourceSpec(name="broken", kind="custom", build=broken),
    )
    # Has profiles, but no `profiles` key in config.
    monkeypatch.setitem(
        registry.SOURCES,
        "unlisted",
        registry.SourceSpec(name="unlisted", kind="custom", build=dummy, profiles=True),
    )
    providers = ConfigProvidersContainer(
        [EnvironProvider(), StringTomlProvider(TEST_CONFIG)]
    )
    with Container()[PluggableRunContext].use_providers(providers):
        yield tmp_path


PASSWORDS = {"personal": "fake-pw-Q7zXk2", "work": "fake-pw-M4vRt9"}
ACCOUNTS = {"personal": "inbox-one@example.com", "work": "inbox-two@example.com"}

BASE = f"""
[destination.raw_dev]
destination_type = "duckdb"
[sources.inbox]
profiles = ["personal", "work"]
host = "imap.example.com"
folder = "[Gmail]/All Mail"
batch_size = 2
timeout = 5
[sources.inbox.personal]
email_account = "{ACCOUNTS["personal"]}"
password = "{PASSWORDS["personal"]}"
[sources.inbox.work]
email_account = "{ACCOUNTS["work"]}"
password = "{PASSWORDS["work"]}"
"""
RIDE = '[sources.inbox.senders.ride]\nfrom = ["ride.example"]\n'
FOOD = '[sources.inbox.senders.food]\nfrom = ["food.example"]\n'
SHOP = '[sources.inbox.senders.shop]\nfrom = ["shop.example"]\n'


def use_config(senders: str, cap: int | None = None):
    """Use BASE plus `senders`. `cap` sets `max_messages` in [sources.inbox]."""
    shared = "" if cap is None else f"max_messages = {cap}\n"
    toml = BASE.replace("timeout = 5\n", "timeout = 5\n" + shared) + senders
    providers = [EnvironProvider(), StringTomlProvider(toml)]
    return Container()[PluggableRunContext].use_providers(
        ConfigProvidersContainer(providers)
    )


@pytest.fixture
def boxes(tmp_path, monkeypatch) -> dict[str, Mailbox]:
    """Run with a tmp DuckDB, test config and one fake mailbox per profile."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("DLT_DATA_DIR", str(tmp_path / "dlt_data"))
    monkeypatch.setattr(ledger, "ROOT", tmp_path)  # pipeline state in tmp
    db = str(tmp_path / "data" / "raw.duckdb")
    monkeypatch.setenv("DESTINATION__RAW_DEV__CREDENTIALS", db)
    mailboxes = {name: Mailbox() for name in ACCOUNTS}
    by_account = {ACCOUNTS[n]: (PASSWORDS[n], box) for n, box in mailboxes.items()}

    def fake_login(host: str, email_account: str, password: str, timeout: float):
        assert (host, timeout) == ("imap.example.com", 5)
        expected, box = by_account[email_account]
        assert password == expected
        return FakeImap(box)

    monkeypatch.setattr(imap, "login", fake_login)
    with use_config(RIDE + FOOD):
        yield mailboxes
