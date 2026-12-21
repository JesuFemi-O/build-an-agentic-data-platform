"""A safe template report for receipt emails (issue #66).

It groups the emails in `raw.inbox.emails` by sender group and HTML template,
so the maintainer can pick emails to redact into fixtures (ADR 0008).

Privacy boundary: the report never prints email text, names, addresses or
amounts. It prints only structure fingerprints, counts, months, size buckets,
subject words from `SUBJECT_WORDS`, marker names from `MARKERS` and one
`(inbox_id, uidvalidity, uid)` sample per row. An error prints its type only,
because a message can quote email text. The tool opens the local DuckDB file
in read-only mode and refuses a MotherDuck path.

Run it with `uv run python -m ingestion.templates [--db PATH]`.
"""

import argparse
import hashlib
import os
import re
import sys
from collections import Counter
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser

import duckdb

DEFAULT_DB = "data/raw.duckdb"
DB_ENV = "DESTINATION__RAW_DEV__CREDENTIALS"
REMOTE_PREFIXES = ("md:", "motherduck:")
QUERY = (
    "select sender_group, inbox_id, uidvalidity, uid, subject, date, text_html "
    "from inbox.emails"
)

# Generic words only. A word here must never be a name, a place or a number.
SUBJECT_WORDS = frozenset(
    """
    a an and at by for from in is of on or the to with your you our
    thanks thank ordering order orders receipt receipts invoice trip trips
    ride rides eats uber glovo delivery delivered delivering confirmed
    cancelled canceled refund refunded payment business weekly monthly
    summary update new here has been its was account promo offer
    """.split()
)
# Marker names, matched in text nodes. Words match as whole words, symbols
# anywhere. Only the name prints.
MARKERS = ("Total", "Subtotal", "₦", "£", "NGN", "GBP", "VAT", "Tip", "Discount")
MARKER_PATTERNS = {
    m: re.compile(rf"(?<!\w){m}(?!\w)" if m.isalpha() else re.escape(m))
    for m in MARKERS
}
HIDDEN_TAGS = frozenset("head script style title".split())
VOID_TAGS = frozenset(
    "area base br col embed hr img input link meta source track wbr".split()
)
SIZE_BUCKETS = ((10_000, "<10KB"), (50_000, "10-50KB"), (100_000, "50-100KB"))
SIZE_TOP = ">=100KB"
NO_HTML = "no-html"
UNPARSED = "unparsed"
COLUMNS = tuple(
    "sender_group fingerprint messages first_month last_month size "
    "subject_shape markers sample".split()
)


class _Structure(HTMLParser):
    """Build a structure signature and keep the visible text for markers.

    Each element becomes a short hash of its tag, sorted class names and
    children. A run of identical sibling hashes counts once, so the number of
    line items or an extra row of the same shape does not split a template.
    """

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        # Each frame: tag, sorted class names, child hashes.
        self.frames: list[tuple[str, str, list[str]]] = [("#root", "", [])]
        self.text: list[str] = []

    def _add_child(self, node: str) -> None:
        children = self.frames[-1][2]
        if not children or children[-1] != node:
            children.append(node)

    def _close_top(self) -> None:
        tag, classes, children = self.frames.pop()
        self._add_child(_node(tag, classes, children))

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        classes = ".".join(
            sorted({c for k, v in attrs if k == "class" and v for c in v.split()})
        )
        if tag in VOID_TAGS:
            self._add_child(_node(tag, classes, []))
        else:
            self.frames.append((tag, classes, []))

    def handle_endtag(self, tag: str) -> None:
        # Malformed HTML: close up to the matching tag, or ignore a stray one.
        if tag not in (f[0] for f in self.frames[1:]):
            return
        while self.frames[-1][0] != tag:
            self._close_top()
        self._close_top()

    def handle_data(self, data: str) -> None:
        if not any(f[0] in HIDDEN_TAGS for f in self.frames):
            self.text.append(data)

    def signature(self) -> str:
        while len(self.frames) > 1:
            self._close_top()
        return _node(*self.frames[0])


def _node(tag: str, classes: str, children: list[str]) -> str:
    raw = f"{tag}.{classes}({','.join(children)})"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def scan(html: str | None) -> tuple[str, frozenset[str]]:
    """Return the structure fingerprint and the marker names of the HTML.

    Text never enters the fingerprint. A parser error gives `UNPARSED` and no
    markers. Its message is dropped, because it can quote the HTML.
    """
    if not html:
        return NO_HTML, frozenset()
    parser = _Structure()
    try:
        parser.feed(html)
        parser.close()
        signature = parser.signature()
    except Exception:
        return UNPARSED, frozenset()
    text = " ".join(parser.text)
    found = frozenset(m for m, p in MARKER_PATTERNS.items() if p.search(text))
    return signature[:12], found


def fingerprint(html: str | None) -> str:
    """Return a short hash of the HTML structure."""
    return scan(html)[0]


def size_bucket(html: str | None) -> str:
    """Return a coarse size bucket for the HTML, in UTF-8 bytes."""
    if not html:
        return NO_HTML
    size = len(html.encode("utf-8"))
    for limit, label in SIZE_BUCKETS:
        if size < limit:
            return label
    return SIZE_TOP


def subject_shape(subject: str | None) -> str:
    """Keep allowlisted words in lowercase. Replace each run of other words with `*`."""
    shape: list[str] = []
    for token in (subject or "").split():
        word = re.sub(r"[^\w]", "", token.lower())
        if not word:
            continue
        kept = word if word in SUBJECT_WORDS else "*"
        if not (kept == "*" and shape and shape[-1] == "*"):
            shape.append(kept)
    return " ".join(shape) or "-"


def month(date_header: str | None) -> str | None:
    """Return `YYYY-MM` from a Date header, or None if it does not parse."""
    if not date_header:
        return None
    try:
        return parsedate_to_datetime(date_header).strftime("%Y-%m")
    except (TypeError, ValueError, IndexError):
        return None


@dataclass(frozen=True)
class Email:
    """The columns the report reads from one email row."""

    sender_group: str
    inbox_id: str
    uidvalidity: int
    uid: int
    subject: str | None
    date: str | None
    text_html: str | None


@dataclass
class Template:
    """The safe summary of one sender group and fingerprint."""

    sender_group: str
    fingerprint: str
    messages: int = 0
    months: set[str] = field(default_factory=set)
    sizes: Counter[str] = field(default_factory=Counter)
    shapes: Counter[str] = field(default_factory=Counter)
    markers: set[str] = field(default_factory=set)
    sample: tuple[str, int, int] | None = None

    def add(self, email: Email, found: frozenset[str]) -> None:
        """Count one email. `found` holds its marker names."""
        self.messages += 1
        if when := month(email.date):
            self.months.add(when)
        self.sizes[size_bucket(email.text_html)] += 1
        self.shapes[subject_shape(email.subject)] += 1
        self.markers |= found
        key = (email.inbox_id, email.uidvalidity, email.uid)
        if self.sample is None or key < self.sample:
            self.sample = key

    def cells(self) -> tuple[str, ...]:
        sample = "({}, {}, {})".format(*self.sample) if self.sample else "-"
        ordered = [m for m in MARKERS if m in self.markers]
        return (
            self.sender_group,
            self.fingerprint,
            str(self.messages),
            min(self.months, default="-"),
            max(self.months, default="-"),
            self.sizes.most_common(1)[0][0],
            self.shapes.most_common(1)[0][0],
            ",".join(ordered) or "-",
            sample,
        )


def build_report(emails: Iterable[Email]) -> list[Template]:
    """Group emails by sender group and fingerprint. Largest groups first."""
    templates: dict[tuple[str, str], Template] = {}
    for email in emails:
        shape, found = scan(email.text_html)
        key = (email.sender_group, shape)
        templates.setdefault(key, Template(*key)).add(email, found)
    return sorted(
        templates.values(), key=lambda t: (t.sender_group, -t.messages, t.fingerprint)
    )


def format_report(templates: Sequence[Template]) -> str:
    """Return the report as tab-separated lines with a header."""
    lines = ["\t".join(COLUMNS)]
    lines += ["\t".join(t.cells()) for t in templates]
    return "\n".join(lines)


def check_local(path: str) -> str:
    """Return the path if it is a local file. Refuse a MotherDuck path."""
    if path.strip().lower().startswith(REMOTE_PREFIXES):
        raise ValueError("refusing a MotherDuck path. Use the local dev DuckDB file.")
    return path


def read_emails(path: str) -> Iterator[Email]:
    """Read the email rows from a local DuckDB file in read-only mode."""
    with duckdb.connect(check_local(path), read_only=True) as con:
        for row in con.execute(QUERY).fetchall():
            yield Email(*row)


def main(argv: Sequence[str] | None = None) -> int:
    """Print the template report. Return a process exit code."""
    parser = argparse.ArgumentParser(
        prog="python -m ingestion.templates",
        description="Group receipt emails by HTML template without email content.",
    )
    parser.add_argument(
        "--db",
        default=os.environ.get(DB_ENV, DEFAULT_DB),
        help=f"Local DuckDB file (default: ${DB_ENV} or {DEFAULT_DB}).",
    )
    args = parser.parse_args(argv)
    try:
        check_local(args.db)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    try:
        templates = build_report(read_emails(args.db))
    except Exception as exc:
        # The exception type only: a message can quote email text.
        print(f"error: {type(exc).__name__} reading {args.db}", file=sys.stderr)
        return 1
    print(format_report(templates))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
