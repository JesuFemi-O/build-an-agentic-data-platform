"""File length limits from ADR 0026. A file over its limit is split, not allowlisted."""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

SKIP_PREFIXES = (
    ".venv/",
    ".git/",
    ".claude/worktrees/",
    "transform/target/",
    "transform/dbt_packages/",
    "data/",
)
SKIP_PARTS = {"__pycache__", ".pytest_cache", ".ruff_cache"}


def limit_for(rel: str) -> int | None:
    """Return the line limit for a repo-relative path, or None if it has none."""
    if rel.startswith("tests/") and rel.endswith(".py"):
        return 400
    if rel.endswith(".py"):
        return 300
    if rel.startswith("transform/models/") and rel.endswith(".sql"):
        return 150
    return None


def is_skipped(rel: str) -> bool:
    return rel.startswith(SKIP_PREFIXES) or not SKIP_PARTS.isdisjoint(rel.split("/"))


def test_files_are_within_their_line_limits() -> None:
    offenders = []
    for path in ROOT.rglob("*"):
        rel = path.relative_to(ROOT).as_posix()
        limit = limit_for(rel)
        if limit is None or is_skipped(rel) or not path.is_file():
            continue
        lines = len(path.read_text(encoding="utf-8").splitlines())
        if lines > limit:
            offenders.append(f"{rel}: {lines} lines (limit {limit})")
    assert not offenders, "Split these files (ADR 0026):\n" + "\n".join(offenders)
