"""Guard tests: secret and data files stay out of git.

The ignore test uses real git in a temporary repo. It only uses fake
file names, and it never creates or reads a real secrets file.
"""

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent

MUST_IGNORE = [
    ".env",
    ".env.local",
    ".env.prod",
    ".dlt/secrets.toml",
    "x.secrets.toml",
    "data/x",
    "a.duckdb",
    ".claude/worktrees/x/file",
]

MUST_TRACK = [
    ".env.example",
    ".env.prod.example",
    "tests/fixtures/a.eml",
]

# Variables that the shell sets. They do not belong in .env.example.
SHELL_BUILTINS = {"PWD", "HOME", "USER", "PATH"}


def _git(
    repo: Path, *args: str, stdin: str | None = None
) -> subprocess.CompletedProcess[str]:
    """Run git with no global or system config and no default excludes file.

    A user's own ignore rules must not hide a gap in the repo's .gitignore.
    """
    env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
    return subprocess.run(
        ["git", "-c", f"core.excludesFile={os.devnull}", *args],
        cwd=repo,
        env=env,
        input=stdin,
        capture_output=True,
        text=True,
        check=False,
    )


def _ignored(repo: Path, paths: list[str]) -> set[str]:
    """Return the paths that git check-ignore reports as ignored."""
    result = _git(repo, "check-ignore", "--no-index", "--stdin", stdin="\n".join(paths))
    # Exit code 1 means "no path is ignored". Other non-zero codes are errors.
    assert result.returncode in (0, 1), result.stderr
    return set(result.stdout.split())


@pytest.fixture
def scratch_repo(tmp_path: Path) -> Path:
    if shutil.which("git") is None:
        pytest.skip("git is not installed, so check-ignore cannot run")
    init = _git(tmp_path, "init", "-q")
    assert init.returncode == 0, init.stderr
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
