"""Named destinations resolve from .dlt/config.toml. No network, no prod."""

import tomllib
from pathlib import Path

import pytest
from dlt.common.destination import Destination

ROOT = Path(__file__).resolve().parent.parent
FORBIDDEN = {"credentials", "password", "token", "secret", "api_key"}


@pytest.fixture(autouse=True)
def _project_config(monkeypatch):
    monkeypatch.chdir(ROOT)


def _config(name):
    return Destination.from_reference(name).configuration(None, accept_partial=True)


def test_raw_dev_is_duckdb_with_env_credentials(tmp_path, monkeypatch):
    db = tmp_path / "raw.duckdb"
    monkeypatch.setenv("DESTINATION__RAW_DEV__CREDENTIALS", str(db))
    destination = Destination.from_reference("raw_dev")
    assert destination.destination_type.endswith("duckdb")
    assert _config("raw_dev").credentials.database == str(db)


def test_raw_prod_is_motherduck_with_database_raw(monkeypatch):
    monkeypatch.setenv("DESTINATION__RAW_PROD__CREDENTIALS__DATABASE", "raw")
    destination = Destination.from_reference("raw_prod")
    assert destination.destination_type.endswith("motherduck")
    assert _config("raw_prod").credentials.database == "raw"


def _keys(node, path=()):
    for key, value in node.items():
        yield path + (key,)
        if isinstance(value, dict):
            yield from _keys(value, path + (key,))


def test_config_toml_holds_no_credentials():
    data = tomllib.loads((ROOT / ".dlt" / "config.toml").read_text())
    for path in _keys(data):
        assert path[-1].lower() not in FORBIDDEN, f"forbidden key {'.'.join(path)}"
