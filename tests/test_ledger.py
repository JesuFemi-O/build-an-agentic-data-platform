"""The run ledger writes and reads `_ops.runs` through its own pipeline."""

from datetime import UTC, datetime, timedelta

import duckdb
from conftest import DEST

from ingestion import factory, ledger

T0 = datetime(2026, 1, 1, tzinfo=UTC)


def _record(n: int, **overrides) -> ledger.RunRecord:
    values = {
        "pipeline_name": f"dummy__i{n}__raw_dev",
        "source": "dummy",
        "profile": f"i{n}",
        "destination": DEST,
        "started_at": T0 + timedelta(minutes=n),
        "duration_s": 1.5,
        "status": "succeeded",
        "rows_by_table": {"items": n},
        "load_id": f"load-{n}",
    }
    return ledger.RunRecord(**(values | overrides))


def test_ledger_pipeline_name_and_dataset(pipeline_env):
    pipeline = ledger.ledger_pipeline(DEST)
    assert pipeline.pipeline_name == "_ops__runs__raw_dev"
    assert pipeline.dataset_name == "_ops"


def test_read_runs_without_runs_is_empty(pipeline_env):
    assert ledger.read_runs(DEST) == []


def test_read_runs_returns_newest_first(pipeline_env):
    for n in (2, 1, 3):
        ledger.write_run(DEST, _record(n))
    rows = ledger.read_runs(DEST, last=10)
    assert [r["profile"] for r in rows] == ["i3", "i2", "i1"]
    assert set(rows[0]) == set(ledger.COLUMNS)


def test_read_runs_limits_rows(pipeline_env):
    for n in range(1, 4):
        ledger.write_run(DEST, _record(n))
    assert [r["profile"] for r in ledger.read_runs(DEST, last=2)] == ["i3", "i2"]


def test_row_round_trips(pipeline_env):
    ledger.write_run(DEST, _record(1, status="failed", error="X: y", load_id=None))
    (row,) = ledger.read_runs(DEST)
    assert row["status"] == "failed"
    assert row["error"] == "X: y"
    assert row["load_id"] is None
    assert row["rows_by_table"] == {"items": 1}
    assert row["duration_s"] == 1.5
    assert row["started_at"] == T0 + timedelta(minutes=1)


def test_each_checkout_writes_to_its_own_database(pipeline_env, monkeypatch):
    """Issue #59: with one shared dlt data folder, run B must not use A's database."""
    monkeypatch.setenv("DESTINATION__RAW_DEV__CREDENTIALS", "data/raw.duckdb")
    for name in ("a", "b"):
        checkout = pipeline_env / name
        checkout.mkdir()
        monkeypatch.chdir(checkout)
        monkeypatch.setattr(ledger, "ROOT", checkout)
        factory.run("dummy", "a", DEST)
    for name in ("a", "b"):
        database = str(pipeline_env / name / "data" / "raw.duckdb")
        with duckdb.connect(database, read_only=True) as con:
            runs = con.execute("select count(*) from _ops.runs").fetchone()
            items = con.execute("select count(*) from dummy.items").fetchone()
        assert (runs, items) == ((1,), (2,)), name
