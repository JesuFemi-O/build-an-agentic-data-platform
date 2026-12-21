"""Log levels, progress options and log lines for `adp run`, offline."""

import json
import logging

import pytest
from typer.testing import CliRunner

from ingestion import factory, logs
from ingestion.cli import app
from tests.test_inbox_source import (  # noqa: F401 - boxes is a fixture
    ACCOUNTS,
    DEST,
    FOOD,
    PASSWORDS,
    RIDE,
    boxes,
    use_config,
)

runner = CliRunner()
SECRETS = [*PASSWORDS.values(), *ACCOUNTS.values()]


@pytest.fixture(autouse=True)
def _clean_logging(monkeypatch):
    """Undo `logs.configure`: the handler, the level and the dlt level."""
    logger = logging.getLogger(logs.LOGGER)
    handlers, level = list(logger.handlers), logger.level
    monkeypatch.delenv("RUNTIME__LOG_LEVEL", raising=False)
    yield
    logger.handlers[:] = handlers
    logger.setLevel(level)


def test_default_level_is_info_and_it_sets_dlt(pipeline_env):
    runner.invoke(app, ["sources"])
    assert logging.getLogger(logs.LOGGER).level == logging.INFO
    import os

    assert os.environ["RUNTIME__LOG_LEVEL"] == "INFO"


@pytest.mark.parametrize("level", ["warning", "info", "debug"])
def test_log_level_flag_sets_ours_and_dlt(pipeline_env, level):
    import os

    assert runner.invoke(app, ["--log-level", level, "sources"]).exit_code == 0
    assert logging.getLogger(logs.LOGGER).level == getattr(logging, level.upper())
    assert os.environ["RUNTIME__LOG_LEVEL"] == level.upper()


def test_bad_log_level_is_refused(pipeline_env):
    assert runner.invoke(app, ["--log-level", "loud", "sources"]).exit_code != 0


def test_factory_logs_start_and_the_result(pipeline_env, caplog):
    with caplog.at_level(logging.INFO, logger=logs.LOGGER):
        factory.run("dummy", "a", DEST)
    assert "[factory] dummy__a__raw_dev into raw_dev: incremental" in caplog.text
    assert "[factory] dummy__a__raw_dev loaded 2 rows in " in caplog.text


def test_factory_logs_the_backfill_date_and_the_failure(pipeline_env, caplog):
    from datetime import date

    with (
        caplog.at_level(logging.INFO, logger=logs.LOGGER),
        pytest.raises(Exception, match="boom"),
    ):
        factory.run("broken", None, DEST, since=date(2024, 1, 2))
    assert "backfill since 2024-01-02" in caplog.text
    assert "[factory] broken__default__raw_dev failed: " in caplog.text
    assert "boom" in caplog.text


def test_ledger_write_is_logged_at_debug(pipeline_env, caplog):
    with caplog.at_level(logging.DEBUG, logger=logs.LOGGER):
        factory.run("dummy", "a", DEST)
    assert "[ledger] wrote succeeded run of raw_dev" in caplog.text


@pytest.mark.parametrize("name", ["log", "tqdm", "enlighten", "alive_progress"])
def test_progress_names_are_passed_to_dlt(pipeline_env, monkeypatch, name):
    seen = {}
    real = factory.dlt.pipeline

    def spy(*args, **kwargs):
        seen.update(kwargs)
        return real(*args, **kwargs)

    monkeypatch.setattr(factory.dlt, "pipeline", spy)
    monkeypatch.setattr(logs.importlib.util, "find_spec", lambda _: object())
    if name != "log":
        # The real collector needs its package, so stop before it is built.
        monkeypatch.setattr(factory, "_pipeline", lambda *a: seen.update(p=a[3]))
        with pytest.raises(Exception):  # noqa: B017, PT011
            factory.run("dummy", "a", DEST, progress=name)
        assert seen["p"] == name
    else:
        factory.run("dummy", "a", DEST, progress=name)
        assert isinstance(seen["progress"], logs.dlt.progress.log)


def test_progress_none_passes_nothing(pipeline_env, monkeypatch):
    seen = {}
    real = factory.dlt.pipeline

    def spy(*args, **kwargs):
        seen.update(kwargs)
        return real(*args, **kwargs)

    monkeypatch.setattr(factory.dlt, "pipeline", spy)
    factory.run("dummy", "a", DEST, progress="none")
    assert "progress" not in seen


def test_a_missing_package_fails_before_the_run(pipeline_env, monkeypatch, caplog):
    monkeypatch.setattr(logs.importlib.util, "find_spec", lambda _: None)
    result = runner.invoke(
        app, ["run", "dummy", "--profile", "a", "--progress", "tqdm"]
    )
    assert result.exit_code == 1
    assert "needs the 'tqdm' package" in result.output
    assert "[factory]" not in caplog.text


def test_unknown_progress_is_refused(pipeline_env):
    result = runner.invoke(app, ["run", "dummy", "--profile", "a", "--progress", "x"])
    assert result.exit_code == 1
    assert "unknown progress 'x'" in result.output


def test_a_source_can_set_its_progress_default(pipeline_env, monkeypatch):
    monkeypatch.setenv("SOURCES__DUMMY__PROGRESS", "none")
    assert logs.progress_name(None, "dummy") == "none"
    assert logs.progress_name("log", "dummy") == "log"
    monkeypatch.delenv("SOURCES__DUMMY__PROGRESS")
    assert logs.progress_name(None, "dummy") == "log"


def test_run_prints_a_summary_line_per_pipeline(pipeline_env):
    result = runner.invoke(app, ["run", "dummy", "--profile", "all"])
    lines = result.stdout.splitlines()
    assert lines[0].startswith("ok: dummy__a__raw_dev load_id=")
    assert lines[1].startswith("ok: dummy__b__raw_dev load_id=")
    assert lines[-1] == "ok: 2 run(s) of dummy into raw_dev"


def test_json_prints_the_load_info(pipeline_env):
    result = runner.invoke(app, ["run", "dummy", "--profile", "a", "--json"])
    assert result.exit_code == 0, result.output
    (info,) = json.loads(result.stdout)
    assert info["pipeline"]["pipeline_name"] == "dummy__a__raw_dev"
    assert "ok:" not in result.stdout


def test_inbox_logs_the_funnel_batches_and_count(boxes, caplog):  # noqa: F811
    box = boxes["personal"]
    box.fill("ride", "ride", "food", "ride")
    with caplog.at_level(logging.INFO, logger=logs.LOGGER):
        factory.run("inbox", "personal", DEST)
        box.fill("ride", "ride")
        caplog.clear()
        factory.run("inbox", "personal", DEST)
    text = caplog.text
    assert "[inbox personal/ride] found 5, new 2 (cursor UID 4)" in text
    assert "[inbox personal/food] found 1, new 0 (cursor UID 3)" in text
    assert "[inbox personal] batch 1/1: 2 messages" in text
    assert "[inbox personal] read 2 messages" in text


def test_inbox_first_run_has_no_cursor(boxes, caplog):  # noqa: F811
    boxes["personal"].fill("ride", "food")
    with caplog.at_level(logging.INFO, logger=logs.LOGGER):
        factory.run("inbox", "personal", DEST)
    assert "[inbox personal/ride] found 1, new 1 (no cursor yet)" in caplog.text


def test_no_log_line_holds_a_credential(boxes, caplog):  # noqa: F811
    for name in ("personal", "work"):
        boxes[name].fill("ride", "food")
    with caplog.at_level(logging.DEBUG, logger=logs.LOGGER):
        factory.run_all("inbox", "all", DEST)
        factory.run_all("inbox", "all", DEST, progress="none")
    assert "[factory]" in caplog.text
    assert [s for s in SECRETS if s in caplog.text] == []


def test_inbox_config_lists_both_profiles():
    import tomllib
    from pathlib import Path

    config = tomllib.loads(Path(".dlt/config.toml").read_text())
    assert config["sources"]["inbox"]["profiles"] == ["personal", "work"]
