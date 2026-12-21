"""The csv_demo source runs through the factory into a local DuckDB file."""

import json
import shutil
from pathlib import Path

import duckdb
import pytest
from typer.testing import CliRunner

from ingestion.cli import app

runner = CliRunner()
FIXTURE = Path(__file__).parent / "fixtures" / "csv_demo" / "sample.csv"


@pytest.fixture
def csv_env(pipeline_env, monkeypatch):
    """A tmp folder that holds a copy of the fixture, set as `bucket_url`."""
    folder = pipeline_env / "csv"
    folder.mkdir()
    shutil.copy(FIXTURE, folder / "sample.csv")
    monkeypatch.setenv("SOURCES__CSV_DEMO__BUCKET_URL", folder.as_uri())
    return pipeline_env


def _rows(env):
    con = duckdb.connect(str(env / "data" / "raw_dev.duckdb"), read_only=True)
    try:
        return con.execute(
            "select id, name, amount from csv_demo.rows order by id"
        ).fetchall()
    finally:
        con.close()


def _run():
    result = runner.invoke(app, ["run", "csv_demo", "--dest", "raw_dev"])
    assert result.exit_code == 0, result.output


def test_run_loads_the_fixture_rows(csv_env):
    _run()
    assert _rows(csv_env) == [(1, "alpha", 10.5), (2, "beta", 20.0), (3, "gamma", 7.25)]


def test_second_run_adds_no_duplicates_and_the_ledger_has_both(csv_env):
    _run()
    _run()
    assert len(_rows(csv_env)) == 3
    shown = runner.invoke(app, ["runs", "--last", "5"])
    runs = [json.loads(line) for line in shown.output.splitlines()]
    assert [r["status"] for r in runs] == ["succeeded", "succeeded"]
    assert {r["pipeline_name"] for r in runs} == {"csv_demo__default__raw_dev"}


def test_sources_lists_csv_demo_as_core(csv_env):
    result = runner.invoke(app, ["sources"])
    assert "csv_demo\tcore\tprofiles=false" in result.output


def test_same_id_in_two_files_loads_both_rows(csv_env):
    shutil.copy(FIXTURE, csv_env / "csv" / "other.csv")
    _run()
    _run()
    con = duckdb.connect(str(csv_env / "data" / "raw_dev.duckdb"), read_only=True)
    try:
        rows = con.execute(
            "select file_name, id from csv_demo.rows order by file_name, id"
        ).fetchall()
    finally:
        con.close()
    assert len(rows) == 6
    assert {name for name, _ in rows} == {"sample.csv", "other.csv"}
