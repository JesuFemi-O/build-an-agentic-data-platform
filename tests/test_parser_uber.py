"""Tests for the Uber trip parser and the shared text helpers (ADR 0030).

The HTML is in `tests/uber_html.py`.
"""

from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from ingestion.parsers import ParseError
from ingestion.parsers.uber import RIDE_VERSION, _city, parse_eats, parse_ride
from tests.uber_html import (
    EATS_CAD,
    PROMO,
    RIDE_BASE_FARE,
    RIDE_CAD,
    RIDE_FAILED_PAYMENT,
    RIDE_GBP_TIP,
    RIDE_NGN,
    RIDE_NGN_2025,
)

LAGOS = ZoneInfo("Africa/Lagos")
TORONTO = ZoneInfo("America/Toronto")
LONDON = ZoneInfo("Europe/London")


def _at(*parts: int, tz: ZoneInfo) -> datetime:
    return datetime(*parts, tzinfo=tz)


@pytest.mark.parametrize(
    ("html", "expected"),
    [
        (
            RIDE_NGN_2025,
            ("1234.56", "NGN", _at(2025, 3, 3, 9, 10, tz=LAGOS), "Lagos"),
        ),
        (RIDE_NGN, ("1234.56", "NGN", _at(2025, 9, 15, 10, 0, tz=LAGOS), "Lagos")),
        (RIDE_CAD, ("12.34", "CAD", _at(2026, 10, 10, 8, 0, tz=TORONTO), "Toronto")),
        (
            RIDE_FAILED_PAYMENT,
            ("12.34", "CAD", _at(2026, 10, 10, 21, 0, tz=TORONTO), "Toronto"),
        ),
        (RIDE_GBP_TIP, ("12.34", "GBP", _at(2026, 3, 3, 21, 5, tz=LONDON), "London")),
        (
            RIDE_BASE_FARE,
            ("4321.00", "NGN", _at(2026, 1, 5, 19, 15, tz=LAGOS), "Lagos"),
        ),
    ],
    ids=["ngn-2025", "ngn", "cad", "failed-payment", "gbp-tip", "base-fare"],
)
def test_ride_templates_parse(html, expected):
    amount, currency, ordered_at, city = expected
    receipt = parse_ride(html)
    assert receipt is not None
    assert receipt.service == "ride"
    assert receipt.amount == Decimal(amount)
    assert receipt.currency == currency
    assert receipt.ordered_at == ordered_at
    assert receipt.ordered_at.tzinfo is not None
    assert receipt.city == city
    assert receipt.merchant is None
    assert receipt.parser_version == RIDE_VERSION
    assert (receipt.charged_amount, receipt.charged_currency) == (None, None)


def test_foreign_trip_charged_in_ngn_keeps_both_amounts():
    html = RIDE_GBP_TIP.replace(
        "<td>£10.00</td></tr><tr><td>3/3/26",
        "<td>NGN\xa020,000.00</td></tr><tr><td>3/3/26",
    )
    html = html.replace(
        "(test ngn)</td></tr><tr><td>£2.34",
        "(test ngn)</td></tr><tr><td>NGN\xa04,000.00",
    )
    receipt = parse_ride(html)
    assert (receipt.amount, receipt.currency) == (Decimal("12.34"), "GBP")
    assert receipt.charged_amount == Decimal("24000.00")
    assert receipt.charged_currency == "NGN"


@pytest.mark.parametrize("parse", [parse_ride, parse_eats])
def test_parsers_return_none_for_another_template(parse):
    other = EATS_CAD if parse is parse_ride else RIDE_CAD
    assert parse(other) is None
    assert parse(PROMO) is None


def test_base_fare_without_a_distance_is_not_a_ride():
    html = RIDE_BASE_FARE.replace("12.00 kilometers, 1 hours 5 minutes", "Soon")
    assert parse_ride(html) is None


@pytest.mark.parametrize(
    ("parse", "html", "reason"),
    [
        (parse_ride, RIDE_CAD.replace("<td>Total</td>", "<td>Sum</td>"), "no_total"),
        (parse_ride, RIDE_CAD.replace("10 Oct 2026", "Someday"), "no_date"),
        (
            parse_ride,
            RIDE_CAD.replace("<td>08:10</td>", "<td>soon</td>").replace(
                "<td>08:30</td>", "<td>later</td>"
            ),
            "no_pickup",
        ),
        (parse_eats, EATS_CAD.replace(" - Pick-up", ""), "no_pickup"),
    ],
    ids=["no-total", "no-date", "ride-no-pickup", "eats-no-pickup"],
)
def test_missing_field_raises_a_reason(parse, html, reason):
    with pytest.raises(ParseError) as exc:
        parse(html)
    assert exc.value.reason == reason


def test_unknown_currency_fails_the_total():
    html = RIDE_NGN.replace(
        "<td>₦1,234.56</td></tr><tr><td>Trip fare",
        "<td>¥1,234</td></tr><tr><td>Trip fare",
    )
    with pytest.raises(ParseError) as exc:
        parse_ride(html)
    assert exc.value.reason == "unknown_currency"


def test_twelve_hour_time_with_no_space_parses():
    html = RIDE_GBP_TIP.replace("9:05\u202fPM", "9:05PM")
    assert parse_ride(html).ordered_at == _at(2026, 3, 3, 21, 5, tz=LONDON)


def test_values_split_across_text_nodes_join_up():
    html = RIDE_CAD.replace(
        "<td>CA$12.34</td>", "<td><span>CA$</span><span>12.34</span></td>", 1
    ).replace("<td>Total</td>", "<td><b>To</b><b>tal</b></td>", 1)
    receipt = parse_ride(html)
    assert (receipt.amount, receipt.currency) == (Decimal("12.34"), "CAD")


def test_spaces_between_inline_tags_stay():
    html = RIDE_NGN.replace(
        "<td>15 Sept 2025</td>",
        "<td><span>15</span> <span>Sept</span>\n<span>2025</span></td>",
        1,
    )
    assert parse_ride(html).ordered_at == _at(2025, 9, 15, 10, 0, tz=LAGOS)


def test_br_splits_one_cell_into_strings():
    html = RIDE_CAD.replace(
        "<td>Total</td></tr><tr><td>CA$12.34</td>", "<td>Total<br>CA$12.34</td>"
    )
    assert parse_ride(html).amount == Decimal("12.34")


@pytest.mark.parametrize(
    ("address", "city"),
    [
        ("1 Test Road", None),
        ("1 Test Road, Nigeria", None),
        ("1 Test Road, Lagos", None),
        ("Flat 2, 1 Test Road, Nigeria", None),
        ("Block C, Test Road, Nigeria", None),
        ("1 Test Road, Test Estate, Lagos State, Nigeria", "Lagos"),
        ("1 Test Road, Testwick, Greater London, England, E1 1AA", "London"),
        ("1 Test St W, Toronto, ON A1A 1A1, CA", "Toronto"),
    ],
)
def test_city_is_never_a_street(address, city):
    assert _city(address) == city
