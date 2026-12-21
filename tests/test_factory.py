"""The pipeline factory derives names, finds instances and runs offline."""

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


def test_all_finds_two_instances(pipeline_env):
    assert factory.list_instances("dummy") == ["a", "b"]
    assert factory.resolve_instances("dummy", "all") == ["a", "b"]


def test_source_without_instances_uses_default(pipeline_env):
    assert factory.resolve_instances("broken", "all") == ["default"]
    assert factory.resolve_instances("broken", None) == ["default"]


def test_instance_config_overrides_shared_default(pipeline_env):
    spec = factory.get_spec("dummy")
    assert len(list(factory.build_source(spec, "a", None).resources["items"])) == 2
    assert len(list(factory.build_source(spec, "zzz", None).resources["items"])) == 3


def test_run_all_loads_every_instance_into_one_dataset(pipeline_env):
    infos = factory.run_all("dummy", "all", DEST)
    assert len(infos) == 2
    names = [i.pipeline.pipeline_name for i in infos]
    assert names == ["dummy__a__raw_dev", "dummy__b__raw_dev"]
    # Both instances merge on `id`, so ids 1..4 remain.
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
