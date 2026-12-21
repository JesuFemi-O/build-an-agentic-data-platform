"""Named destinations resolve from .dlt/config.toml. No network, no prod."""

from pathlib import Path

import dlt
import pytest

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(autouse=True)
def _project_config(monkeypatch):
    monkeypatch.chdir(ROOT)


def test_raw_dev_is_duckdb_with_env_credentials(tmp_path, monkeypatch):
    db = tmp_path / "raw_dev.duckdb"
    monkeypatch.setenv("DESTINATION__RAW_DEV__CREDENTIALS", str(db))
    pipeline = dlt.pipeline(
        "t_raw_dev", destination="raw_dev", pipelines_dir=str(tmp_path)
    )
    assert pipeline.destination.destination_type.endswith("duckdb")
    assert pipeline.destination.configuration(
        None, accept_partial=True
    ).credentials.database == str(db)


def test_raw_prod_is_motherduck_without_connecting(tmp_path):
    pipeline = dlt.pipeline(
        "t_raw_prod", destination="raw_prod", pipelines_dir=str(tmp_path)
    )
    assert pipeline.destination.destination_type.endswith("motherduck")


def test_config_toml_holds_no_credentials():
    text = (ROOT / ".dlt" / "config.toml").read_text()
    assert "credentials" not in [ln.split("=")[0].strip() for ln in text.splitlines()]
