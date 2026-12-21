"""Export chosen receipt emails as HTML files for hand redaction (issue #77).

The maintainer picks samples from the template report (`ingestion.templates`)
and writes each `text_html` to a file, so redacting a fixture (ADR 0008, ADR
0012) needs no Gmail search. A sample is `inbox_id:uidvalidity:uid`.

Privacy boundary: the tool prints file paths and a count only, never email
content. An error prints its type only, because a message can quote email text.
The tool opens the local DuckDB file read-only and refuses a MotherDuck path.
The default output folder `data/redact/` is git-ignored.

Run it with
`uv run python -m ingestion.export_samples [--db PATH] [--out DIR] SAMPLE...`.
"""

import argparse
import os
import re
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import NamedTuple

import duckdb

from ingestion.templates import DB_ENV, DEFAULT_DB, check_local

DEFAULT_OUT = "data/redact"
QUERY = (
    "select text_html from inbox.emails "
    "where inbox_id = ? and uidvalidity = ? and uid = ?"
)
SAFE_NAME = re.compile(r"[A-Za-z0-9_-]+")


class Sample(NamedTuple):
    """The key of one email."""

    inbox_id: str
    uidvalidity: int
    uid: int

    @property
    def filename(self) -> str:
        return f"{self.inbox_id}_{self.uid}.html"


def parse_sample(text: str) -> Sample:
    """Parse `inbox_id:uidvalidity:uid`. Raise ValueError without echoing it."""
    parts = text.split(":")
    if len(parts) != 3 or not SAFE_NAME.fullmatch(parts[0]):
        raise ValueError("a sample must look like inbox_id:uidvalidity:uid")
    try:
        return Sample(parts[0], int(parts[1]), int(parts[2]))
    except ValueError:
        raise ValueError("uidvalidity and uid must be integers") from None


def export(db: str, samples: Sequence[Sample], out: Path) -> tuple[list[Path], int]:
    """Write one file per found sample. Return the paths and the missing count."""
    written: list[Path] = []
    missing = 0
    with duckdb.connect(check_local(db), read_only=True) as con:
        for sample in samples:
            row = con.execute(QUERY, list(sample)).fetchone()
            if row is None or not row[0]:
                missing += 1
                continue
            out.mkdir(parents=True, exist_ok=True)
            path = out / sample.filename
            path.write_text(row[0], encoding="utf-8")
            written.append(path)
    return written, missing


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m ingestion.export_samples",
        description="Write chosen emails as HTML files for hand redaction.",
    )
    parser.add_argument(
        "--db",
        default=os.environ.get(DB_ENV, DEFAULT_DB),
        help=f"Local DuckDB file (default: ${DB_ENV} or {DEFAULT_DB}).",
    )
    parser.add_argument("--out", default=DEFAULT_OUT, help="Output folder.")
    parser.add_argument("samples", nargs="+", metavar="SAMPLE")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Export the samples. Return a process exit code."""
    args = build_parser().parse_args(argv)
    try:
        check_local(args.db)
        samples = [parse_sample(s) for s in args.samples]
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    try:
        written, missing = export(args.db, samples, Path(args.out))
    except Exception as exc:
        # The exception type only: a message can quote email text.
        print(f"error: {type(exc).__name__} reading {args.db}", file=sys.stderr)
        return 1
    for path in written:
        print(path)
    print(f"wrote {len(written)} files, {missing} not found")
    return 0 if not missing else 1


if __name__ == "__main__":
    raise SystemExit(main())
