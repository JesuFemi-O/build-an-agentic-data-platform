"""Smoke test: the project imports and the function limits are set."""

import sys
import tomllib
from pathlib import Path

PYPROJECT = Path(__file__).resolve().parent.parent / "pyproject.toml"


def test_python_version_is_3_12() -> None:
    assert sys.version_info[:2] == (3, 12)


def test_ingestion_package_imports() -> None:
    import ingestion

    assert ingestion.__doc__


def test_function_limits_are_set() -> None:
    config = tomllib.loads(PYPROJECT.read_text())
    ruff_lint = config["tool"]["ruff"]["lint"]
    assert ruff_lint["mccabe"]["max-complexity"] == 10
    assert ruff_lint["pylint"]["max-statements"] == 40
    assert ruff_lint["pylint"]["max-args"] == 6
