"""Tests for sender routing and the parser contract (ADR 0030). Fake HTML only."""

from datetime import UTC, datetime
from decimal import Decimal

import pytest

from ingestion.parsers import (
    ERROR,
    NO_HTML,
    NO_PARSER,
    ROUTES,
    SKIPPED,
    ParseError,
    Receipt,
    parse_email,
)

HTML = "<html><body><p>fake</p></body></html>"


def _row(group: str | None = "uber", html: str | None = HTML) -> dict:
    return {
        "inbox_id": "a",
        "message_id": "m1",
        "sender_group": group,
        "text_html": html,
    }


def _receipt() -> Receipt:
    return Receipt(
        service="uber",
        ordered_at=datetime(2026, 1, 1, tzinfo=UTC),
        amount=Decimal("10.50"),
        currency="NGN",
        merchant=None,
        city="Lagos",
        parser_version="t1",
    )


@pytest.fixture
def parsers(monkeypatch):
    lst: list = []
    monkeypatch.setitem(ROUTES, "uber", lst)
    return lst


def test_routes_hold_uber_and_glovo_with_no_parsers_yet():
    assert set(ROUTES) == {"uber", "glovo"}
    assert ROUTES["uber"] == [] and ROUTES["glovo"] == []


@pytest.mark.parametrize("group", ["uber", "glovo", "other", None])
def test_no_parser_is_a_failure(group):
    out = parse_email(_row(group))
    assert out["reason"] == NO_PARSER
    assert (out["inbox_id"], out["message_id"]) == ("a", "m1")
    assert out["sender_group"] == group
    assert out["parsed_at"].tzinfo is not None


def test_unmatched_is_skipped():
    assert parse_email(_row("unmatched"))["reason"] == SKIPPED


@pytest.mark.parametrize("html", [None, ""])
def test_missing_html_is_a_failure(html):
    assert parse_email(_row(html=html))["reason"] == NO_HTML


def test_first_parser_that_claims_the_email_wins(parsers):
    parsers.extend([lambda h: None, lambda h: _receipt(), lambda h: 1 / 0])
    out = parse_email(_row())
    assert out["service"] == "uber" and out["amount"] == Decimal("10.50")
    assert (out["inbox_id"], out["message_id"]) == ("a", "m1")
    assert out["line_items"] == [] and "reason" not in out


def test_all_parsers_decline_is_no_parser(parsers):
    parsers.append(lambda h: None)
    assert parse_email(_row())["reason"] == NO_PARSER


def test_parse_error_reason_is_kept(parsers):
    def bad(html):
        raise ParseError("missing_total")

    parsers.append(bad)
    assert parse_email(_row())["reason"] == "missing_total"


def test_other_exceptions_become_error(parsers):
    parsers.append(lambda h: 1 / 0)
    assert parse_email(_row())["reason"] == ERROR


def test_receipt_needs_a_time_zone():
    with pytest.raises(ValueError):
        Receipt(
            service="uber",
            ordered_at=datetime(2026, 1, 1),
            amount=Decimal(1),
            currency="NGN",
            merchant=None,
            city=None,
            parser_version="t1",
        )
