"""Guard tests: secret and data files stay out of git.

The ignore test uses real git in a temporary repo. It only uses fake
file names, and it never creates or reads a real secrets file.
"""

import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent

MUST_IGNORE = [
    ".env",
    ".env.local",
    ".dlt/secrets.toml",
    "x.secrets.toml",
    "data/x",
    "a.duckdb",
    ".claude/worktrees/x/file",
]

MUST_TRACK = [
    ".env.example",
    "tests/fixtures/a.eml",
]

# Variables that the shell sets. They do not belong in .env.example.
SHELL_BUILTINS = {"PWD", "HOME", "USER", "PATH"}


def _ignored(repo: Path, paths: list[str]) -> set[str]:
    """Return the paths that git check-ignore reports as ignored."""
    result = subprocess.run(
        ["git", "check-ignore", "--no-index", "--stdin"],
        cwd=repo,
        input="\n".join(paths),
        capture_output=True,
        text=True,
        check=False,
    )
    # Exit code 1 means "no path is ignored". Other non-zero codes are errors.
    assert result.returncode in (0, 1), result.stderr
    return set(result.stdout.split())


@pytest.fixture
def scratch_repo(tmp_path: Path) -> Path:
    if shutil.which("git") is None:
        pytest.skip("git is not installed, so check-ignore cannot run")
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    shutil.copy(ROOT / ".gitignore", tmp_path / ".gitignore")
    return tmp_path


def test_gitignore_blocks_secret_and_data_files(scratch_repo: Path) -> None:
    ignored = _ignored(scratch_repo, MUST_IGNORE)
    assert sorted(set(MUST_IGNORE) - ignored) == []


def test_gitignore_keeps_example_and_fixtures(scratch_repo: Path) -> None:
    ignored = _ignored(scratch_repo, MUST_TRACK)
    assert sorted(ignored) == []


def _env_example_keys() -> set[str]:
    keys = set()
    for line in (ROOT / ".env.example").read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            keys.add(line.split("=", 1)[0].strip())
    return keys


def test_mcp_variables_are_in_env_example() -> None:
    text = (ROOT / ".mcp.json").read_text()
    used = set(re.findall(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}", text))
    missing = sorted(used - SHELL_BUILTINS - _env_example_keys())
    assert missing == []
