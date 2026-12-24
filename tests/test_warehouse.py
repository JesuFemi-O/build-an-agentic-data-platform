"""The warehouse runner, offline. Only `duckdb.connect` is replaced.

The fake answers the MotherDuck-only statements. Every other statement runs on
a real in-memory DuckDB, so the check queries run for real.
"""

import os

import duckdb
import pytest
from typer.testing import CliRunner

from ingestion import warehouse

runner = CliRunner()
WRITE = "md_fake_pipeline_token"
READ = "md_fake_read_scaling_token"
SHARE_URL = "md:_share/marts_share/fake-share-id"
MD_ONLY = (
    "install motherduck",
    "load motherduck",
    "set motherduck_token",
    "attach 'md:'",
    "create database",
    "create share",
    "grant ",
)


class Rows:
    def __init__(self, rows):
        self.rows = rows

    def fetchall(self):
        return self.rows


class FakeMotherDuck:
    """A real DuckDB connection that fakes the MotherDuck statements."""

    def __init__(self, can_attach=True, marts=("fct_orders",)):
        self.real = duckdb.connect()
        self.log: list[str] = []
        self.shares = [("marts_share", SHARE_URL)]
        self.can_attach = can_attach
        self.marts = marts
        # MotherDuck paths of attached shares, by alias.
        self.share_paths: dict[str, str] = {}

    def execute(self, sql, params=None):
        self.log.append(sql)
        low = sql.strip().lower()
        if low.startswith(MD_ONLY):
            return Rows([])
        if "md_information_schema.shared_with_me" in low:
            return Rows(sorted(self.shares))
        if "from duckdb_databases()" in low:
            rows = self.real.execute(sql, params).fetchall()
            return Rows([(name, self.share_paths.get(name, p)) for name, p in rows])
        if low.startswith(f"attach '{SHARE_URL}'"):
            return self._attach_share()
        return self.real.execute(sql, params)

    def _attach_share(self):
        if not self.can_attach:
            raise duckdb.PermissionException("read scaling tokens cannot attach")
        self.add_database("marts", {"main": self.marts})
        return Rows([])

    def add_database(self, name, schemas):
        """Attach an in-memory database with one row in each table."""
        self.real.execute(f"attach ':memory:' as {name}")
        for schema, tables in schemas.items():
            self.real.execute(f"create schema if not exists {name}.{schema}")
            for table in tables:
                self.real.execute(
                    f"create table {name}.{schema}.{table} as select 1 as id"
                )


@pytest.fixture
def fake(monkeypatch):
    con = FakeMotherDuck()
    monkeypatch.setattr(warehouse.duckdb, "connect", lambda *a, **k: con)
    monkeypatch.setenv("MOTHERDUCK_TOKEN", WRITE)
    monkeypatch.setenv("MOTHERDUCK_READ_SCALING_TOKEN", READ)
    monkeypatch.delenv("ADP_OWNER_USER", raising=False)
    return con


def all_statements():
    return [
        s
        for path in warehouse.sql_files()
        for s in warehouse.split_statements(path.read_text())
    ]


def test_sql_files_run_databases_then_share_then_grants():
    names = [p.name for p in warehouse.sql_files()]
    assert names == ["01_databases.sql", "02_marts_share.sql", "03_grants.sql"]


def test_every_create_is_idempotent():
    creates = [s for s in all_statements() if s.lower().startswith("create")]
    assert len(creates) == 4
    assert all("if not exists" in s.lower() for s in creates)
    assert not any("or replace" in s.lower() for s in all_statements())


def test_databases_are_raw_analytics_and_marts():
    statements = warehouse.split_statements(
        warehouse.sql_files("databases")[0].read_text()
    )
    names = [s.split()[-1] for s in statements]
    assert names == ["raw", "analytics", "marts"]


def test_share_is_the_whole_marts_database_restricted_to_the_reader():
    share = next(s for s in all_statements() if "create share" in s)
    assert "create share if not exists marts_share from marts (" in share
    for option in ["access restricted", "update automatic"]:
        assert option in share
    assert "include_pattern" not in " ".join(all_statements())
    grant = "grant read on share marts_share to user svc_reader"
    assert all_statements()[-1] == grant


def test_split_drops_comments_and_blank_parts():
    text = "-- a; comment\ncreate x;\n\n  -- b\nselect 1;\n"
    assert warehouse.split_statements(text) == ["create x", "select 1"]


def test_only_picks_one_file_and_rejects_unknown_names():
    assert [p.name for p in warehouse.sql_files("databases")] == ["01_databases.sql"]
    result = runner.invoke(warehouse.app, ["apply", "--only", "nope"])
    assert result.exit_code != 0


def test_apply_connects_with_the_write_token_and_runs_every_statement(fake):
    result = runner.invoke(warehouse.app, ["apply"])
    assert result.exit_code == 0, result.output
    assert fake.log[2] == f"set motherduck_token = '{WRITE}'"
    assert fake.log[3] == "attach 'md:'"
    assert fake.log[4:] == all_statements()
    assert "01_databases.sql: 3 statement(s)" in result.output
    assert "02_marts_share.sql: 1 statement(s)" in result.output
    assert WRITE not in result.output


def test_apply_grants_the_share_to_the_owner_when_set(fake, monkeypatch):
    monkeypatch.setenv("ADP_OWNER_USER", "owner@example.com")
    result = runner.invoke(warehouse.app, ["apply"])
    assert result.exit_code == 0, result.output
    grant = 'grant read on share marts_share to user "owner@example.com"'
    assert fake.log[-1] == grant
    assert "ADP_OWNER_USER: 1 statement(s)" in result.output


def test_apply_rejects_an_owner_name_with_a_quote(fake, monkeypatch):
    monkeypatch.setenv("ADP_OWNER_USER", 'x"; drop database raw; --')
    result = runner.invoke(warehouse.app, ["apply"])
    assert result.exit_code == 1
    assert not any("drop" in sql for sql in fake.log)


def test_apply_twice_runs_the_same_statements(fake):
    runner.invoke(warehouse.app, ["apply"])
    first = list(fake.log)
    runner.invoke(warehouse.app, ["apply"])
    assert fake.log[len(first) :] == first


def test_apply_without_a_token_names_the_variable_only(fake, monkeypatch):
    monkeypatch.delenv("MOTHERDUCK_TOKEN")
    result = runner.invoke(warehouse.app, ["apply"])
    assert result.exit_code == 1
    assert "set MOTHERDUCK_TOKEN" in result.output
    assert fake.log == []


def test_check_uses_the_read_token_and_prints_counts(fake):
    fake.marts = ("dim_city", "fct_orders")
    result = runner.invoke(warehouse.app, ["check"])
    assert result.exit_code == 0, result.output
    assert f"set motherduck_token = '{READ}'" in fake.log
    assert not any(WRITE in s for s in fake.log)
    assert "marts.dim_city: 1 rows" in result.output
    assert "marts.fct_orders: 1 rows" in result.output
    assert READ not in result.output
    assert SHARE_URL not in result.output


def test_check_drops_the_write_token_from_the_environment(fake):
    runner.invoke(warehouse.app, ["check"])
    assert "MOTHERDUCK_TOKEN" not in os.environ


def test_check_reuses_an_attached_share(fake):
    fake.add_database("marts", {"main": ["fct_orders"]})
    fake.can_attach = False
    result = runner.invoke(warehouse.app, ["check"])
    assert result.exit_code == 0, result.output


def test_check_fails_without_a_grant(fake):
    fake.shares = []
    result = runner.invoke(warehouse.app, ["check"])
    assert result.exit_code == 1
    assert "no grant on marts_share" in result.output


def test_check_fails_when_the_share_cannot_attach(fake):
    fake.can_attach = False
    result = runner.invoke(warehouse.app, ["check"])
    assert result.exit_code == 1
    assert "read/write token of svc_reader" in result.output


@pytest.mark.parametrize("database", ["raw", "analytics"])
def test_check_fails_when_a_private_database_is_visible(fake, database):
    fake.add_database(database, {"main": ["anything"]})
    result = runner.invoke(warehouse.app, ["check"])
    assert result.exit_code == 1
    assert f"can see the databases ['{database}']" in result.output


def test_check_fails_when_the_share_holds_another_schema(fake):
    fake.add_database("marts", {"main": ["fct_orders"], "staging": ["stg_x"]})
    result = runner.invoke(warehouse.app, ["check"])
    assert result.exit_code == 1
    assert "['staging.stg_x']" in result.output


def test_check_fails_when_the_share_holds_a_non_marts_table(fake):
    fake.marts = ("fct_orders", "stg_inbox__emails")
    result = runner.invoke(warehouse.app, ["check"])
    assert result.exit_code == 1
    assert "['main.stg_inbox__emails']" in result.output


def test_check_fails_when_the_share_is_empty(fake):
    fake.marts = ()
    result = runner.invoke(warehouse.app, ["check"])
    assert result.exit_code == 1
    assert "no tables in marts" in result.output


def test_check_fails_when_the_reader_has_another_share(fake):
    fake.shares.append(("analytics_share", "md:_share/analytics_share/other-id"))
    result = runner.invoke(warehouse.app, ["check"])
    assert result.exit_code == 1
    assert "other shares: ['analytics_share']" in result.output
    assert "other-id" not in result.output


def test_check_fails_when_marts_share_has_an_unexpected_url(fake):
    fake.shares = [("marts_share", "md:_share/other_share/fake-share-id")]
    result = runner.invoke(warehouse.app, ["check"])
    assert result.exit_code == 1
    assert "marts_share has an unexpected URL" in result.output
    assert "fake-share-id" not in result.output


def test_check_fails_when_marts_is_attached_from_an_old_url(fake):
    fake.add_database("marts", {"main": ["fct_orders"]})
    fake.share_paths["marts"] = "md:_share/marts_share/old-share-id"
    result = runner.invoke(warehouse.app, ["check"])
    assert result.exit_code == 1
    assert "attached from an old URL" in result.output


def test_check_accepts_marts_attached_from_the_current_url(fake):
    fake.add_database("marts", {"main": ["fct_orders"]})
    fake.share_paths["marts"] = SHARE_URL
    result = runner.invoke(warehouse.app, ["check"])
    assert result.exit_code == 0, result.output


def test_check_allows_the_sample_data_share(fake):
    fake.shares.append(("sample_data", "md:_share/sample_data/sample-id"))
    fake.add_database("sample_data", {"nyc": ["taxi"]})
    result = runner.invoke(warehouse.app, ["check"])
    assert result.exit_code == 0, result.output


def test_check_allows_an_empty_default_database(fake):
    fake.add_database("my_db", {})
    result = runner.invoke(warehouse.app, ["check"])
    assert result.exit_code == 0, result.output


def test_check_allows_the_motherduck_catalog(fake):
    fake.add_database("md_information_schema", {"main": ["databases"]})
    result = runner.invoke(warehouse.app, ["check"])
    assert result.exit_code == 0, result.output


def test_check_fails_when_the_default_database_holds_data(fake):
    fake.add_database("my_db", {"main": ["copied_emails"]})
    result = runner.invoke(warehouse.app, ["check"])
    assert result.exit_code == 1
    assert "other databases with data: ['my_db']" in result.output
