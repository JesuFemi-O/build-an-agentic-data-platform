"""Tests for the Uber Eats parser, `parse_other` and the Uber routes (ADR 0030).

The HTML is in `tests/uber_html.py`.
"""

from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from ingestion.parsers import SKIPPED, ParseError, parse_email
from ingestion.parsers.uber import EATS_VERSION, PARSERS, parse_eats, parse_other
from tests.uber_html import EATS_CAD, PROMO, RIDE_BASE_FARE, RIDE_CAD, _html


def _row(html: str) -> dict:
    return {
        "inbox_id": "a",
        "message_id": "m1",
        "sender_group": "uber",
        "text_html": html,
    }


def test_eats_order_parses():
    receipt = parse_eats(EATS_CAD)
    assert receipt is not None
    assert receipt.service == "eats"
    assert receipt.merchant == "Test Kitchen"
    assert (receipt.amount, receipt.currency) == (Decimal("12.34"), "CAD")
    assert receipt.ordered_at == datetime(
        2026, 10, 11, 12, 0, tzinfo=ZoneInfo("America/Toronto")
    )
    assert receipt.city == "St Testerines"
    assert receipt.parser_version == EATS_VERSION


@pytest.mark.parametrize("label", ["Total", "TOTAL:", "Total charged", "total"])
def test_any_total_label_is_an_unknown_layout(label):
    with pytest.raises(ParseError) as exc:
        parse_other(_html(label, "NGN\xa01.00", "Something new"))
    assert exc.value.reason == "unknown_layout"


def test_other_uber_mail_is_skipped():
    with pytest.raises(ParseError) as exc:
        parse_other(PROMO)
    assert exc.value.reason == SKIPPED
    with pytest.raises(ParseError) as exc:
        parse_other(_html("Totally new rides", "Book now"))
    assert exc.value.reason == SKIPPED


def test_parse_other_is_last():
    assert PARSERS[-1] is parse_other


@pytest.mark.parametrize(
    ("html", "out"),
    [
        (RIDE_CAD, {"service": "ride", "currency": "CAD"}),
        (RIDE_BASE_FARE.replace("Fare", "fare"), {"service": "ride"}),
        (EATS_CAD, {"service": "eats", "merchant": "Test Kitchen"}),
        (PROMO, {"reason": SKIPPED}),
        (_html("Total", "CA$1.00"), {"reason": "unknown_layout"}),
    ],
    ids=["ride", "base-fare-lower", "eats", "promo", "unknown"],
)
def test_router_runs_the_uber_parsers(html, out):
    row = parse_email(_row(html))
    assert (row["inbox_id"], row["message_id"]) == ("a", "m1")
    assert {key: row[key] for key in out} == out
