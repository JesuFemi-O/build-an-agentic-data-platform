"""File length limits from ADR 0026. A file over its limit is split, not allowlisted."""

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

SKIP_DIRS = {
    ".venv",
    ".git",
    ".claude/worktrees",
    "transform/target",
    "transform/dbt_packages",
    "data",
}
SKIP_NAMES = {"__pycache__", ".pytest_cache", ".ruff_cache", ".mypy_cache"}


def limit_for(rel: str) -> int | None:
    """Return the line limit for a repo-relative path, or None if it has none."""
    if rel.startswith("tests/") and rel.endswith(".py"):
        return 400
    if rel.endswith(".py"):
        return 300
    if rel.startswith("transform/models/") and rel.endswith(".sql"):
        return 150
    return None


def repo_files() -> list[str]:
    """Return repo-relative paths of files on disk, without excluded directories."""
    found = []
    for dirpath, dirnames, filenames in os.walk(ROOT):
        rel_dir = Path(dirpath).relative_to(ROOT).as_posix()
        dirnames[:] = [
            d
            for d in dirnames
            if d not in SKIP_NAMES and Path(rel_dir, d).as_posix() not in SKIP_DIRS
        ]
        found += [Path(rel_dir, name).as_posix() for name in filenames]
    return found


def test_files_are_within_their_line_limits() -> None:
    offenders = []
    for rel in repo_files():
        limit = limit_for(rel)
        if limit is None:
            continue
        lines = len((ROOT / rel).read_text(encoding="utf-8").splitlines())
        if lines > limit:
            offenders.append(f"{rel}: {lines} lines (limit {limit})")
    assert not offenders, "Split these files (ADR 0026):\n" + "\n".join(offenders)
