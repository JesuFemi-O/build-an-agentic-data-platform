"""Mask exported receipt emails so parsers can be built without hand redaction.

The tool reads every `.html` file in `data/redact/` (written by
`ingestion.export_samples`) and writes a masked copy to `data/masked/`. The
rules live in `ingestion.masking`. Each email is masked with the template
words of its sender group in `raw.inbox.emails`. A masked file is a draft: a
human reviews it before it becomes a fixture.

Privacy boundary: the tool prints file paths and counts only, never email
content. An error prints its type only, because a message can quote email
text. The tool opens the local DuckDB file read-only and refuses a MotherDuck
path. The folders are fixed and git ignores both. The tool does not overwrite
a file without `--force` and never writes through a symlink.

Run it with
`uv run python -m ingestion.mask_samples [--db PATH] [--force] [--deny WORD ...]`.
"""

import argparse
import os
import sys
from collections.abc import Iterator, Sequence
from pathlib import Path

import duckdb

from ingestion.export_samples import Sample, refusals
from ingestion.masking import Masker, build_vocabulary, deny_words
from ingestion.templates import DB_ENV, DEFAULT_DB, check_local

IN_DIR = Path("data/redact")
OUT_DIR = Path("data/masked")
GROUP_QUERY = (
    "select sender_group from inbox.emails "
    "where inbox_id = ? and uidvalidity = ? and uid = ?"
)
HTML_QUERY = "select text_html from inbox.emails where sender_group = ?"
FETCH_SIZE = 200


def group_htmls(con: duckdb.DuckDBPyConnection, group: str) -> Iterator[str | None]:
    """Yield the `text_html` of every email in one sender group."""
    cursor = con.execute(HTML_QUERY, [group])
    while rows := cursor.fetchmany(FETCH_SIZE):
        for (html,) in rows:
            yield html


def parse_name(path: Path) -> Sample | None:
    """Read the sample key from `<inbox>_<uidvalidity>_<uid>.html`."""
    parts = path.stem.rsplit("_", 2)
    if len(parts) != 3 or not parts[0]:
        return None
    try:
        return Sample(parts[0], int(parts[1]), int(parts[2]))
    except ValueError:
        return None


def mask_files(
    db: str, files: Sequence[tuple[Path, Sample]], out: Path, deny: frozenset[str]
) -> tuple[list[Path], list[Path]]:
    """Mask each file with its group's words. Return written and skipped paths."""
    written: list[Path] = []
    skipped: list[Path] = []
    maskers: dict[str, Masker] = {}
    with duckdb.connect(check_local(db), read_only=True) as con:
        for path, sample in files:
            row = con.execute(GROUP_QUERY, list(sample)).fetchone()
            if row is None:
                skipped.append(path)
                continue
            group = row[0]
            if group not in maskers:
                maskers[group] = Masker(build_vocabulary(group_htmls(con, group), deny))
            html = path.read_text(encoding="utf-8")
            out.mkdir(parents=True, exist_ok=True)
            target = out / sample.filename
            target.write_text(maskers[group].html(html), encoding="utf-8")
            written.append(target)
    return written, skipped


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m ingestion.mask_samples",
        description=f"Mask the emails in {IN_DIR}/ and write them to {OUT_DIR}/.",
    )
    parser.add_argument(
        "--db",
        default=os.environ.get(DB_ENV, DEFAULT_DB),
        help=f"Local DuckDB file (default: ${DB_ENV} or {DEFAULT_DB}).",
    )
    parser.add_argument(
        "--deny",
        nargs="+",
        action="extend",
        default=[],
        metavar="WORD",
        help="Words to mask always, for example the account owner's name.",
    )
    parser.add_argument(
        "--force", action="store_true", help=f"Overwrite files in {OUT_DIR}/."
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Mask the exported emails. Return a process exit code."""
    args = build_parser().parse_args(argv)
    try:
        check_local(args.db)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    paths = sorted(IN_DIR.glob("*.html"))
    if not paths:
        print(f"error: no .html files in {IN_DIR}/", file=sys.stderr)
        return 1
    named = [(p, parse_name(p)) for p in paths]
    files = [(p, s) for p, s in named if s is not None]
    unnamed = [p for p, s in named if s is None]
    if reasons := refusals([s for _, s in files], OUT_DIR, args.force):
        print("\n".join(f"error: {reason}" for reason in reasons), file=sys.stderr)
        return 1
    try:
        written, missing = mask_files(args.db, files, OUT_DIR, deny_words(args.deny))
    except Exception as exc:
        # The exception type only: a message can quote email text.
        print(f"error: {type(exc).__name__} masking from {args.db}", file=sys.stderr)
        return 1
    for path in written:
        print(path)
    for path in sorted(unnamed + missing):
        print(f"skipped {path}: not an exported sample in the database")
    skipped = len(unnamed) + len(missing)
    print(f"masked {len(written)} files, {skipped} skipped")
    return 0 if not skipped else 1


if __name__ == "__main__":
    raise SystemExit(main())
