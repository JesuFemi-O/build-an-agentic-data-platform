"""`adp` loads `.env`, and a missing credential gives one short line per profile."""

import os
from datetime import UTC, datetime

import pytest
from dlt.common.configuration.exceptions import ConfigFieldMissingException
from dlt.common.configuration.resolve import resolve_configuration
from dlt.destinations.impl.postgres.configuration import PostgresClientConfiguration
from typer.testing import CliRunner

from ingestion import cli, config_errors, factory, ledger
from ingestion.cli import app
from ingestion.sources.inbox import imap
from tests.conftest import BASE, PASSWORDS, RIDE, use_config

runner = CliRunner()
DEFAULT_ENV_DIR = cli.ENV_DIR  # read at import, before the autouse fixture


@pytest.fixture
def env_var(monkeypatch):
    """Unset variables now, and again after a run loads them from a file."""

    def unset(*names: str) -> None:
        for name in names:
            monkeypatch.setenv(name, "")  # records the old state for the undo
            monkeypatch.delenv(name)

    return unset


def test_env_dir_is_the_repo_root():
    assert DEFAULT_ENV_DIR == ledger.ROOT


def test_env_file_values_reach_the_run(pipeline_env, env_var):
    env_var("SOURCES__DUMMY__PROFILES")
    (pipeline_env / ".env").write_text('SOURCES__DUMMY__PROFILES=["a","b","c"]\n')
    result = runner.invoke(app, ["run", "dummy", "--profile", "all"])
    assert result.exit_code == 0, result.output
    assert "3 run(s)" in result.output


def test_shell_values_win_over_the_env_file(pipeline_env, monkeypatch):
    monkeypatch.setenv("SOURCES__DUMMY__PROFILES", '["a"]')
    (pipeline_env / ".env").write_text('SOURCES__DUMMY__PROFILES=["a","b"]\n')
    result = runner.invoke(app, ["run", "dummy", "--profile", "all"])
    assert result.exit_code == 0, result.output
    assert "1 run(s)" in result.output


def test_env_prod_is_never_read(pipeline_env, env_var):
    env_var("ADP_TEST_DEV", "ADP_TEST_PROD")
    (pipeline_env / ".env").write_text("ADP_TEST_DEV=1\n")
    (pipeline_env / ".env.prod").write_text("ADP_TEST_PROD=1\n")
    assert runner.invoke(app, ["sources"]).exit_code == 0
    assert os.environ.get("ADP_TEST_DEV") == "1"
    assert "ADP_TEST_PROD" not in os.environ


def test_the_prod_token_in_the_env_file_is_skipped(pipeline_env, env_var):
    env_var("MOTHERDUCK_TOKEN", "ADP_TEST_DEV")
    (pipeline_env / ".env").write_text("MOTHERDUCK_TOKEN=fake\nADP_TEST_DEV=1\n")
    result = runner.invoke(app, ["sources"])
    assert result.exit_code == 0, result.output
    assert "MOTHERDUCK_TOKEN" not in os.environ
    assert os.environ.get("ADP_TEST_DEV") == "1"
    assert result.output.count("skipped MOTHERDUCK_TOKEN in .env") == 1
    assert "fake" not in result.output


# The `work` profile keeps its credentials, `personal` has none.
NO_PERSONAL = BASE.replace(f'password = "{PASSWORDS["personal"]}"\n', "").replace(
    'email_account = "inbox-one@example.com"\n', ""
)
NO_CREDENTIALS = NO_PERSONAL.split("[sources.inbox.work]")[0]


def _run_inbox(monkeypatch, tmp_path, config: str, *options: str):
    def no_network(*args: object) -> None:
        raise OSError("no network in tests")

    monkeypatch.setattr(imap, "login", no_network)
    # The developer's shell may set these. They would override the test config.
    monkeypatch.delenv("SOURCES__INBOX__PROFILES", raising=False)
    for section in ("", "PERSONAL__", "WORK__"):
        for key in ("EMAIL_ACCOUNT", "PASSWORD"):
            monkeypatch.delenv(f"SOURCES__INBOX__{section}{key}", raising=False)
    monkeypatch.setattr("tests.conftest.BASE", config)
    monkeypatch.setattr(ledger, "ROOT", tmp_path)
    monkeypatch.setenv("DLT_DATA_DIR", str(tmp_path / "dlt_data"))
    monkeypatch.setenv(
        "DESTINATION__RAW_DEV__CREDENTIALS", str(tmp_path / "raw.duckdb")
    )
    with use_config(RIDE):
        args = [*options, "run", "inbox", "--profile", "all"]
        return runner.invoke(app, args)


def test_missing_credentials_give_one_short_line_per_profile(monkeypatch, tmp_path):
    result = _run_inbox(monkeypatch, tmp_path, NO_CREDENTIALS)
    assert result.exit_code == 1
    for profile in ("personal", "work"):
        section = f"SOURCES__INBOX__{profile.upper()}__*"
        line = (
            f"{profile}: missing email_account, password in "
            f"[sources.inbox.{profile}] (secrets.toml) or {section}"
        )
        assert result.output.count(line) == 1
        assert result.output.count(section) == 1
    assert "were tried in" not in result.output
    assert not any(p in result.output for p in PASSWORDS.values())


def test_debug_keeps_the_full_text_without_secrets(monkeypatch, tmp_path):
    result = _run_inbox(monkeypatch, tmp_path, NO_PERSONAL, "--log-level", "debug")
    assert result.exit_code == 1
    assert "were tried in" in result.output
    assert not any(p in result.output for p in PASSWORDS.values())


def test_short_message_finds_a_wrapped_nested_field(pipeline_env):
    with pytest.raises(ConfigFieldMissingException) as caught:
        resolve_configuration(
            PostgresClientConfiguration()._bind_dataset_name("x"),
            sections=("destination", "md"),
        )
    wrapped = RuntimeError("step failed")
    wrapped.__cause__ = caught.value
    message = config_errors.short_message(wrapped)
    assert "password" in message
    assert "[destination.md.credentials]" in message
    assert "DESTINATION__MD__CREDENTIALS__*" in message
    assert config_errors.short_message(RuntimeError("boom")) is None


def test_a_failed_ledger_write_logs_the_short_line(pipeline_env, monkeypatch, caplog):
    with pytest.raises(ConfigFieldMissingException) as caught:
        resolve_configuration(
            PostgresClientConfiguration()._bind_dataset_name("x"),
            sections=("destination", "md"),
        )

    def fail(*args: object) -> None:
        raise caught.value

    monkeypatch.setattr(ledger, "write_run", fail)
    record = ledger.RunRecord("p", "s", "a", "md", datetime.now(UTC), 0.0, "failed")
    factory._write_ledger("md", record)
    (line,) = [m for m in caplog.messages if "LEDGER WRITE FAILED" in m]
    assert "missing" in line and "in [destination.md.credentials]" in line
    assert "were tried in" not in line
