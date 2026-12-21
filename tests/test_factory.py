"""The pipeline factory derives names, finds profiles and runs offline."""

import gzip
import tomllib
from pathlib import Path

import duckdb
import pytest
from conftest import DEST

from ingestion import factory, ledger


def _count(tmp_path, table: str) -> int:
    with duckdb.connect(str(tmp_path / "data" / "raw_dev.duckdb")) as con:
        return con.execute(f"select count(*) from {table}").fetchall()[0][0]


def test_pipeline_name_is_derived():
    assert factory.pipeline_name("inbox", "personal", "raw_dev") == (
        "inbox__personal__raw_dev"
    )


def test_unknown_source_is_rejected(pipeline_env):
    with pytest.raises(ValueError, match="unknown source"):
        factory.run("nope", None, DEST)


def test_all_finds_two_profiles(pipeline_env):
    # `credentials` and `items` sub-tables in the config are not profiles.
    assert factory.list_profiles("dummy") == ["a", "b"]
    assert factory.resolve_profiles("dummy", "all") == ["a", "b"]


def test_source_without_profiles_uses_default(pipeline_env):
    assert factory.resolve_profiles("broken", "all") == ["default"]
    assert factory.resolve_profiles("broken", None) == ["default"]


def test_missing_profiles_key_means_default(pipeline_env):
    assert factory.list_profiles("unlisted") == ["default"]


def test_profiles_key_can_come_from_env(pipeline_env, monkeypatch):
    monkeypatch.setenv("SOURCES__UNLISTED__PROFILES", '["x", "y"]')
    assert factory.list_profiles("unlisted") == ["x", "y"]


@pytest.mark.parametrize(
    ("value", "match"),
    [
        ('["Work"]', "bad profile name"),
        ('["1st"]', "bad profile name"),
        ('["my-inbox"]', "bad profile name"),
        ('["a__b"]', "bad profile name"),
        ('["all"]', "bad profile name"),
        ('["a", "a"]', "repeat"),
    ],
)
def test_bad_profile_names_are_rejected(pipeline_env, monkeypatch, value, match):
    monkeypatch.setenv("SOURCES__UNLISTED__PROFILES", value)
    with pytest.raises(ValueError, match=match):
        factory.list_profiles("unlisted")


@pytest.mark.parametrize("name", ["credentials", "items", "c", "default"])
def test_unknown_profile_is_rejected(pipeline_env, name):
    with pytest.raises(ValueError, match="has no profile"):
        factory.run("dummy", name, DEST)
    assert ledger.read_runs(DEST) == []


def test_run_rejects_all(pipeline_env):
    with pytest.raises(ValueError, match="run_all"):
        factory.run("dummy", "all", DEST)


def test_profile_config_overrides_shared_default(pipeline_env):
    spec = factory.get_spec("dummy")
    assert len(list(factory.build_source(spec, "a", None).resources["items"])) == 2
    assert len(list(factory.build_source(spec, "zzz", None).resources["items"])) == 3


def test_run_all_loads_every_profile_into_one_dataset(pipeline_env):
    infos = factory.run_all("dummy", "all", DEST)
    assert len(infos) == 2
    names = [i.pipeline.pipeline_name for i in infos]
    assert names == ["dummy__a__raw_dev", "dummy__b__raw_dev"]
    # The key holds the profile, so profiles never overwrite each other.
    assert _count(pipeline_env, "dummy.items") == 6


def test_all_profiles_share_one_schema(pipeline_env):
    factory.run_all("dummy", "all", DEST)
    sql = "select distinct schema_name from dummy._dlt_loads"
    with duckdb.connect(str(pipeline_env / "data" / "raw_dev.duckdb")) as con:
        assert con.execute(sql).fetchall() == [("dummy",)]


def test_run_all_runs_every_profile_then_raises(pipeline_env, monkeypatch):
    # A bad config value makes profile `a` fail. Profile `b` still runs.
    monkeypatch.setenv("SOURCES__DUMMY__A__ROWS", "not-a-number")
    with pytest.raises(factory.RunsFailed, match="profiles failed: a$") as err:
        factory.run_all("dummy", "all", DEST)
    assert list(err.value.errors) == ["a"]
    runs = {r["profile"]: r["status"] for r in ledger.read_runs(DEST)}
    assert runs == {"a": "failed", "b": "succeeded"}
    assert _count(pipeline_env, "dummy.items") == 4


def test_second_incremental_run_loads_no_new_rows(pipeline_env):
    factory.run("dummy", "a", DEST)
    factory.run("dummy", "a", DEST)
    first, second = reversed(ledger.read_runs(DEST, last=2))
    assert first["rows_by_table"] == {"items": 2}
    assert second["rows_by_table"].get("items", 0) == 0
    assert second["status"] == "succeeded"


def test_resources_selects_resources(pipeline_env):
    info = factory.run("dummy", "a", DEST, resources=["items"])
    assert info.loads_ids
    with pytest.raises(Exception, match="nope"):
        factory.run("dummy", "a", DEST, resources=["nope"])


def test_failed_run_writes_ledger_row_and_raises(pipeline_env):
    with pytest.raises(Exception, match="boom"):
        factory.run("broken", None, DEST)
    (row,) = ledger.read_runs(DEST, last=10)
    assert row["status"] == "failed"
    assert row["pipeline_name"] == "broken__default__raw_dev"
    assert "boom" in row["error"]
    assert row["load_id"] is None


def test_ledger_failure_keeps_the_run_error(pipeline_env, monkeypatch, caplog):
    monkeypatch.setattr(ledger, "write_run", _ledger_down)
    with pytest.raises(Exception, match="boom"):
        factory.run("broken", None, DEST)
    assert "LEDGER WRITE FAILED" in caplog.text


def test_ledger_failure_keeps_a_good_load(pipeline_env, monkeypatch, caplog):
    monkeypatch.setattr(ledger, "write_run", _ledger_down)
    info = factory.run("dummy", "a", DEST)
    assert info.loads_ids
    assert "LEDGER WRITE FAILED" in caplog.text
    assert "status succeeded" in caplog.text


def _ledger_down(dest, record):
    raise OSError("ledger down")


def _staged_rows(stage: Path, table: str) -> int:
    files = list(stage.glob(f"*/{table}/*.jsonl.gz"))
    return sum(len(gzip.decompress(f.read_bytes()).splitlines()) for f in files)


def test_staged_destination_loads_via_staging(pipeline_env):
    info = factory.run("dummy", "a", "raw_staged")
    assert info.staging_name == "local_stage"
    assert info.pipeline.staging.destination_name == "local_stage"
    stage = pipeline_env / "stage"
    assert _staged_rows(stage, "items") == 2
    # The ledger row goes through the same staging.
    assert _staged_rows(stage, "runs") == 1


def test_destinations_without_key_load_directly(pipeline_env):
    assert ledger.staging_for("raw_dev") is None
    info = factory.run("dummy", "a", DEST)
    assert info.staging_name is None


def test_repo_config_keeps_raw_dev_and_prod_unstaged():
    root = Path(__file__).resolve().parent.parent
    config = tomllib.loads((root / ".dlt" / "config.toml").read_text())
    staged = config.get("ingestion", {}).get("destinations", {})
    assert "raw_dev" not in staged
    assert "raw_prod" not in staged
