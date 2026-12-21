"""A safe template report for receipt emails (issue #66).

It groups the emails in `raw.inbox.emails` by sender group and HTML template,
so the maintainer can pick emails to redact into fixtures (ADR 0008).

Privacy boundary: the report never prints email text, names, addresses or
amounts. It prints only these values:

- structure fingerprints (a hash of tag sequence, depth and sorted class names),
- counts, months and HTML size buckets,
- subject words from `SUBJECT_WORDS`, with every other word as `*`,
- marker names from `MARKERS`, and one `(inbox_id, uid)` sample per row.

`inbox_id` is a profile name and `sender_group` is a config name, never an
address. The tool opens the local DuckDB file in read-only mode. It refuses
a MotherDuck path.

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
QUERY = "select sender_group, inbox_id, uid, subject, date, text_html from inbox.emails"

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
# Marker names, matched as plain substrings of the HTML. Only the name prints.
MARKERS = ("Total", "Subtotal", "₦", "£", "NGN", "GBP", "VAT", "Tip", "Discount")
VOID_TAGS = frozenset(
    "area base br col embed hr img input link meta source track wbr".split()
)
SIZE_BUCKETS = ((10_000, "<10KB"), (50_000, "10-50KB"), (100_000, "50-100KB"))
SIZE_TOP = ">=100KB"
NO_HTML = "no-html"
COLUMNS = (
    "sender_group",
    "fingerprint",
    "messages",
    "first_month",
    "last_month",
    "size",
    "subject_shape",
    "markers",
    "sample",
)


class _Structure(HTMLParser):
    """Collect one token per start tag: depth, tag and sorted class names."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.stack: list[str] = []
        self.tokens: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        classes = sorted({c for k, v in attrs if k == "class" and v for c in v.split()})
        self.tokens.append(f"{len(self.stack)}:{tag}.{'.'.join(classes)}")
        if tag not in VOID_TAGS:
            self.stack.append(tag)

    def handle_endtag(self, tag: str) -> None:
        # Malformed HTML: close up to the matching tag, or ignore a stray one.
        if tag in self.stack:
            while self.stack.pop() != tag:
                pass


def fingerprint(html: str | None) -> str:
    """Return a short hash of the HTML structure. Text never enters the hash."""
    if not html:
        return NO_HTML
    parser = _Structure()
    parser.feed(html)
    parser.close()
    digest = hashlib.sha256("\n".join(parser.tokens).encode("utf-8"))
    return digest.hexdigest()[:12]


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


def markers(html: str | None) -> set[str]:
    """Return the names of the allowlisted markers that the HTML contains."""
    return {m for m in MARKERS if html and m in html}


@dataclass(frozen=True)
class Email:
    """The columns the report reads from one email row."""

    sender_group: str
    inbox_id: str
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
    sample: tuple[str, int] | None = None

    def add(self, email: Email) -> None:
        self.messages += 1
        if found := month(email.date):
            self.months.add(found)
        self.sizes[size_bucket(email.text_html)] += 1
        self.shapes[subject_shape(email.subject)] += 1
        self.markers |= markers(email.text_html)
        key = (email.inbox_id, email.uid)
        if self.sample is None or key < self.sample:
            self.sample = key

    def cells(self) -> tuple[str, ...]:
        sample = f"({self.sample[0]}, {self.sample[1]})" if self.sample else "-"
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
        key = (email.sender_group, fingerprint(email.text_html))
        templates.setdefault(key, Template(*key)).add(email)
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
        templates = build_report(read_emails(args.db))
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except duckdb.Error as exc:
        # The exception type only: a DuckDB message can quote data.
        print(f"error: {type(exc).__name__} reading {args.db}", file=sys.stderr)
        return 1
    print(format_report(templates))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
