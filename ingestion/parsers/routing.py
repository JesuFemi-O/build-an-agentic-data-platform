"""Route an email row to its parsers by `sender_group` (ADR 0030).

`parse_email` never drops a row: it returns a receipt row or a failure row.
"""

import logging
from dataclasses import asdict
from datetime import UTC, datetime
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


def _run(parsers: list[Parser], html: str) -> dict[str, Any] | str:
    """Try each parser in order. Return a receipt dict or a reason code."""
    for parse in parsers:
        try:
            receipt = parse(html)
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


def parse_email(
    row: dict[str, Any], routes: dict[str, list[Parser]] | None = None
) -> dict[str, Any]:
    """Return a receipt row, or a failure row with a reason code.

    `routes` replaces `ROUTES`, for tests.
    """
    group = row.get("sender_group")
    if group == UNMATCHED:
        return _failure(row, SKIPPED)
    html = row.get("text_html")
    if not html:
        return _failure(row, NO_HTML)
    result = _run((ROUTES if routes is None else routes).get(group or "", []), html)
    if isinstance(result, str):
        return _failure(row, result)
    return {**_key(row), **result}
