"""Route an email row to its parsers by `sender_group` (ADR 0030).

`parse_email` never drops a row: it returns a receipt row or a failure row.

A group in `SUBJECTS` has a list of receipt subject patterns. The parsers
run first. If no parser claims the mail (`no_parser`) and its subject matches
none of the patterns, the reason becomes `skipped`, for example for a promo.
So a receipt that parses is never skipped by subject. A blank subject and a
group that is not in `SUBJECTS` keep `no_parser`.

The row's `date` is the email `Date` header text (RFC 2822). The router reads
it as a time zone aware `sent_at`, or None if it is missing or does not parse.
A header with `-0000` has no local zone, so it is read as UTC. The router
passes `sent_at=` only to a parser that has a `sent_at` parameter. Other
parsers get the HTML only.
"""

import inspect
import logging
import re
from dataclasses import asdict
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Any

from ingestion.parsers import glovo, uber
from ingestion.parsers.receipt import (
    ERROR,
    NO_HTML,
    NO_PARSER,
    SKIPPED,
    ParseError,
    Parser,
    Receipt,
)

ROUTES: dict[str, list[Parser]] = {"uber": uber.PARSERS, "glovo": glovo.PARSERS}
SUBJECTS: dict[str, list[re.Pattern[str]]] = {"glovo": glovo.RECEIPT_SUBJECTS}
UNMATCHED = "unmatched"
log = logging.getLogger(__name__)


def _key(row: dict[str, Any]) -> dict[str, Any]:
    return {"inbox_id": row["inbox_id"], "message_id": row["message_id"]}


def _failure(row: dict[str, Any], reason: str) -> dict[str, Any]:
    return {
        **_key(row),
        "sender_group": row.get("sender_group"),
        "reason": reason,
        "parsed_at": datetime.now(UTC),
    }


def _name(parse: Parser) -> str:
    return getattr(parse, "__name__", type(parse).__name__)


def _sent_at(header: str | None) -> datetime | None:
    """Read the `Date` header as an aware datetime, or None."""
    if not header:
        return None
    try:
        sent = parsedate_to_datetime(header)
    except (TypeError, ValueError, OverflowError):
        return None
    return sent if sent.tzinfo else sent.replace(tzinfo=UTC)


def _takes_sent_at(parse: Parser) -> bool:
    try:
        return "sent_at" in inspect.signature(parse).parameters
    except (TypeError, ValueError):  # some callables have no signature
        return False


def _call(parse: Parser, html: str, sent_at: datetime | None) -> Receipt | None:
    if _takes_sent_at(parse):
        return parse(html, sent_at=sent_at)  # type: ignore[call-arg]
    return parse(html)


def _run(
    parsers: list[Parser], html: str, sent_at: datetime | None = None
) -> dict[str, Any] | str:
    """Try each parser in order. Return a receipt dict or a reason code."""
    for parse in parsers:
        try:
            receipt = _call(parse, html, sent_at)
        except ParseError as exc:
            return exc.reason
        except Exception as exc:  # a parser bug must not stop the run
            log.warning("parser %s raised %s", _name(parse), type(exc).__name__)
            return ERROR
        if receipt is None:
            continue
        if not isinstance(receipt, Receipt):
            log.warning("parser %s returned %s", _name(parse), type(receipt).__name__)
            return ERROR
        return asdict(receipt)
    return NO_PARSER


def _not_a_receipt(
    group: str | None,
    subject: str | None,
    subjects: dict[str, list[re.Pattern[str]]],
) -> bool:
    """Return True if the group has subject patterns and `subject` matches none."""
    patterns = subjects.get(group or "")
    if not patterns or not (subject or "").strip():
        return False
    return not any(pattern.search(subject) for pattern in patterns)


def parse_email(
    row: dict[str, Any],
    routes: dict[str, list[Parser]] | None = None,
    subjects: dict[str, list[re.Pattern[str]]] | None = None,
) -> dict[str, Any]:
    """Return a receipt row, or a failure row with a reason code.

    `routes` replaces `ROUTES` and `subjects` replaces `SUBJECTS`, for tests.
    """
    group = row.get("sender_group")
    if group == UNMATCHED:
        return _failure(row, SKIPPED)
    html = row.get("text_html")
    if not html:
        return _failure(row, NO_HTML)
    parsers = (ROUTES if routes is None else routes).get(group or "", [])
    result = _run(parsers, html, _sent_at(row.get("date")))
    if result == NO_PARSER and _not_a_receipt(
        group, row.get("subject"), SUBJECTS if subjects is None else subjects
    ):
        return _failure(row, SKIPPED)
    if isinstance(result, str):
        return _failure(row, result)
    return {**_key(row), **result}
