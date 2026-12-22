"""Mask exported receipt emails so parsers can be built without hand redaction.

The tool reads every `.html` file in `data/redact/` (written by
`ingestion.export_samples`) and writes a masked copy to `data/masked/`. A
word stays only if it is a template word: it is all letters, it appears in at
least 5% (and at least `MIN_EMAILS`) of the emails of that sender group in
`raw.inbox.emails`, and it is not in the `--deny` list. Every other word keeps
its shape only: letters become `x` or `X`, digits become `9`. Email addresses,
phone numbers, URLs and long digit runs are always masked, also inside
attributes. Attribute values are masked, except the layout attributes in
`LAYOUT_ATTRS`, where only the always-masked patterns change.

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
import re
import sys
from collections import Counter
from collections.abc import Iterable, Iterator, Sequence
from pathlib import Path

import duckdb
from bs4 import BeautifulSoup

from ingestion.export_samples import Sample, refusals
from ingestion.templates import DB_ENV, DEFAULT_DB, check_local

IN_DIR = Path("data/redact")
OUT_DIR = Path("data/masked")
# A word must be in at least 1/KEEP_DIVISOR (5%) of the group's emails.
KEEP_DIVISOR = 20
# A floor for small groups: in a group of 10 emails, 5% is one email.
MIN_EMAILS = 3
LAYOUT_ATTRS = frozenset({"class", "style", "width", "height", "align", "colspan"})
GROUP_QUERY = (
    "select sender_group from inbox.emails "
    "where inbox_id = ? and uidvalidity = ? and uid = ?"
)
HTML_QUERY = "select text_html from inbox.emails where sender_group = ?"
FETCH_SIZE = 200

URL = r"(?:[a-z][a-z0-9+.-]*:)?//[^\s\"'<>()]+|www\.[^\s\"'<>()]+"
SCHEME = r"(?:mailto|tel|sms|callto):[^\s\"'<>()]+"
EMAIL = r"[\w.%+-]+@[\w-]+(?:\.[\w-]+)+"
PHONE = r"\+?\d[\d ().-]{6,}\d"
LONG_DIGITS = r"\d{5,}"
ALWAYS = re.compile(
    "|".join(f"(?:{p})" for p in (URL, SCHEME, EMAIL, PHONE, LONG_DIGITS)),
    re.IGNORECASE,
)
WORD = re.compile(r"\w+")


def shape(text: str) -> str:
    """Replace letters with `x` or `X` and digits with `9`. Keep the rest."""
    out = []
    for char in text:
        if char.isdigit():
            out.append("9")
        elif char.isalpha():
            out.append("X" if char.isupper() else "x")
        else:
            out.append(char)
    return "".join(out)


def _split(text: str) -> Iterator[tuple[str, bool]]:
    """Yield `(part, always)` pieces. `always` marks an always-masked span."""
    start = 0
    for match in ALWAYS.finditer(text):
        yield text[start : match.start()], False
        yield match.group(), True
        start = match.end()
    yield text[start:], False


def words(text: str) -> set[str]:
    """Return the lowercase all-letter words outside the always-masked spans."""
    found: set[str] = set()
    for part, always in _split(text):
        if not always:
            found.update(w.lower() for w in WORD.findall(part) if w.isalpha())
    return found


def deny_words(values: Iterable[str]) -> frozenset[str]:
    """Split each `--deny` value into lowercase words."""
    return frozenset(w.lower() for v in values for w in WORD.findall(v))


class Masker:
    """Mask text with one sender group's template words."""

    def __init__(self, keep: frozenset[str]) -> None:
        self.keep = keep

    def _word(self, match: re.Match[str]) -> str:
        word = match.group()
        return word if word.isalpha() and word.lower() in self.keep else shape(word)

    def text(self, text: str) -> str:
        """Keep template words. Mask every other word and every always span."""
        return "".join(
            shape(part) if always else WORD.sub(self._word, part)
            for part, always in _split(text)
        )

    def attr(self, name: str, value: str) -> str:
        """Mask an attribute value. Layout attributes keep all but always spans."""
        if name.lower() in LAYOUT_ATTRS:
            return ALWAYS.sub(lambda m: shape(m.group()), value)
        return self.text(value)

    def html(self, html: str) -> str:
        """Return the HTML with every text node and attribute value masked."""
        soup = _soup(html)
        for node in list(soup.find_all(string=True)):
            node.replace_with(type(node)(self.text(str(node))))
        for tag in soup.find_all(True):
            tag.attrs = {k: self.attr(k, v or "") for k, v in tag.attrs.items()}
        return soup.decode()


def _soup(html: str) -> BeautifulSoup:
    # Without multi-valued attributes, `class` stays one string, as written.
    return BeautifulSoup(html, "html.parser", multi_valued_attributes=None)


def email_words(html: str | None) -> set[str]:
    """Return the words of one email: text nodes and attribute values."""
    if not html:
        return set()
    soup = _soup(html)
    found: set[str] = set()
    for node in soup.find_all(string=True):
        found |= words(str(node))
    for tag in soup.find_all(True):
        for value in tag.attrs.values():
            found |= words(value or "")
    return found


def keep_words(htmls: Iterable[str | None], deny: frozenset[str]) -> frozenset[str]:
    """Return the template words of one sender group's emails."""
    counts: Counter[str] = Counter()
    total = 0
    for html in htmls:
        total += 1
        counts.update(email_words(html))
    return frozenset(
        w
        for w, n in counts.items()
        if n >= MIN_EMAILS and n * KEEP_DIVISOR >= total and w not in deny
    )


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
                maskers[group] = Masker(keep_words(group_htmls(con, group), deny))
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
