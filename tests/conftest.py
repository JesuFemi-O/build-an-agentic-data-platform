"""Shared fixtures. Every pipeline test runs offline against a tmp DuckDB file."""

import dlt
import pytest
from dlt.common.configuration.container import Container
from dlt.common.configuration.providers import EnvironProvider, StringTomlProvider
from dlt.common.configuration.specs.config_providers_context import (
    ConfigProvidersContainer,
)
from dlt.common.configuration.specs.pluggable_run_context import PluggableRunContext

from ingestion.sources import registry

DEST = "raw_dev"

# The dummy source has a shared default and two instances, `a` and `b`.
# `credentials` and `items` are sub-tables, but they are not instances.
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
instances = ["a", "b"]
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
def dummy(instance: str | None = None, since=None, rows: int = dlt.config.value):
    """A source with one incremental resource. It yields `rows` items."""

    # dlt binds an incremental cursor through the parameter default.
    @dlt.resource(primary_key=("instance", "id"), write_disposition="merge")
    def items(cursor=dlt.sources.incremental("id", initial_value=0)):  # noqa: B008
        yield [{"id": i, "instance": instance} for i in range(1, rows + 1)]

    return items


@dlt.source
def broken(instance: str | None = None, since=None):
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
    monkeypatch.setenv(
        "DESTINATION__LOCAL_STAGE__BUCKET_URL", (tmp_path / "stage").as_uri()
    )
    monkeypatch.setenv(
        "DESTINATION__RAW_DEV__CREDENTIALS", str(tmp_path / "data" / "raw_dev.duckdb")
    )
    monkeypatch.setitem(
        registry.SOURCES,
        "dummy",
        registry.SourceSpec(name="dummy", kind="custom", build=dummy, instances=True),
    )
    monkeypatch.setitem(
        registry.SOURCES,
        "broken",
        registry.SourceSpec(name="broken", kind="custom", build=broken),
    )
    # Has instances, but no `instances` key in config.
    monkeypatch.setitem(
        registry.SOURCES,
        "unlisted",
        registry.SourceSpec(
            name="unlisted", kind="custom", build=dummy, instances=True
        ),
    )
    providers = ConfigProvidersContainer(
        [EnvironProvider(), StringTomlProvider(TEST_CONFIG)]
    )
    with Container()[PluggableRunContext].use_providers(providers):
        yield tmp_path
