"""The adp CLI runs, lists and reports against the dummy source, offline."""

import json

import pytest
from typer.testing import CliRunner

from ingestion.cli import app

runner = CliRunner()


def test_sources_lists_registered_sources(pipeline_env):
    result = runner.invoke(app, ["sources"])
    assert result.exit_code == 0
    assert "dummy\tcustom\tinstances=true" in result.output


def test_run_all_instances_then_runs_shows_the_ledger(pipeline_env):
    result = runner.invoke(
        app, ["run", "dummy", "--instance", "all", "--dest", "raw_dev"]
    )
    assert result.exit_code == 0, result.output
    assert "2 run(s)" in result.output
    shown = runner.invoke(app, ["runs", "--last", "5"])
    rows = [json.loads(line) for line in shown.output.splitlines()]
    assert {r["instance"] for r in rows} == {"a", "b"}
    assert all(r["status"] == "succeeded" for r in rows)


def test_run_accepts_resources_and_since(pipeline_env):
    args = [
        "run",
        "dummy",
        "--instance",
        "a",
        "--resources",
        "items",
        "--since",
        "2024-01-01",
    ]
    assert runner.invoke(app, args).exit_code == 0


def test_runs_with_no_runs_prints_nothing(pipeline_env):
    result = runner.invoke(app, ["runs"])
    assert result.exit_code == 0
    assert result.output == ""


@pytest.mark.parametrize("command", ["run", "runs"])
def test_unknown_dest_exits_non_zero(pipeline_env, command):
    args = (
        [command, "dummy", "--dest", "nowhere"]
        if command == "run"
        else [command, "--dest", "nowhere"]
    )
    result = runner.invoke(app, args)
    assert result.exit_code != 0
    assert "unknown destination" in result.output


def test_unknown_source_exits_non_zero(pipeline_env):
    result = runner.invoke(app, ["run", "nope"])
    assert result.exit_code == 1
    assert "unknown source" in result.output


def test_bad_since_exits_non_zero(pipeline_env):
    result = runner.invoke(app, ["run", "dummy", "--since", "yesterday"])
    assert result.exit_code == 1


def test_failed_run_exits_non_zero_and_is_in_the_ledger(pipeline_env):
    assert runner.invoke(app, ["run", "broken"]).exit_code == 1
    assert '"status": "failed"' in runner.invoke(app, ["runs"]).output


def test_unknown_instance_exits_non_zero(pipeline_env):
    result = runner.invoke(app, ["run", "dummy", "--instance", "zzz"])
    assert result.exit_code == 1
    assert "no instance" in result.output


def test_failed_run_prints_the_cause(pipeline_env):
    result = runner.invoke(app, ["run", "broken"])
    assert "boom" in result.output


def test_runs_with_an_unreadable_ledger_prints_one_error(pipeline_env):
    db = pipeline_env / "data" / "raw_dev.duckdb"
    db.parent.mkdir()
    db.write_text("not a duckdb file")
    result = runner.invoke(app, ["runs"])
    assert result.exit_code == 1
    assert "cannot read the run ledger" in result.output
    assert "Traceback" not in result.output


def test_dest_names_come_from_config(pipeline_env):
    # raw_staged exists only in test config. It has no SQL, so `runs` fails
    # later, at the ledger read, not at name validation.
    result = runner.invoke(app, ["runs", "--dest", "raw_staged"])
    assert result.exit_code == 1
    assert "cannot read the run ledger" in result.output
    bad = runner.invoke(app, ["runs", "--dest", "nowhere"])
    assert bad.exit_code != 0
    assert "raw_dev" in bad.output
    assert "raw_staged" in bad.output


@pytest.mark.parametrize("name", ["local_stage", "motherduck", "credentials"])
def test_staging_and_type_level_names_are_not_destinations(pipeline_env, name):
    result = runner.invoke(app, ["runs", "--dest", name])
    assert result.exit_code == 2
    assert "unknown destination" in result.output
