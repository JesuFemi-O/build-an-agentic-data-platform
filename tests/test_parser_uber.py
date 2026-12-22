"""Tests for the Uber parsers (ADR 0030).

The HTML is hand-written. It copies the text order of each Uber template
version, with fake names, places and amounts.
"""

from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from ingestion.parsers import SKIPPED, ParseError, parse_email
from ingestion.parsers.uber import (
    EATS_VERSION,
    PARSERS,
    RIDE_VERSION,
    _city,
    parse_eats,
    parse_other,
    parse_ride,
)

LAGOS = ZoneInfo("Africa/Lagos")
TORONTO = ZoneInfo("America/Toronto")
LONDON = ZoneInfo("Europe/London")


def _html(*texts: str) -> str:
    cells = "".join(f"<tr><td>{text}</td></tr>" for text in texts)
    head = "<head><style>td {}</style></head>"
    return f"<html>{head}<body><table>{cells}</table></body></html>"


FOOTER = ("My trips", "Privacy", "Terms", "Example B.V.", "1 Test Street")

# Trip receipt in NGN with a Subtotal line, from 2025. No time in the header.
RIDE_NGN_2025 = _html(
    "Total",
    "NGN\xa01,234.56",
    "3 March 2025",
    "Thanks for riding, Test Rider",
    "Total",
    "NGN\xa01,234.56",
    "Trip fare",
    "NGN\xa01,000.00",
    "Subtotal",
    "NGN\xa01,000.00",
    "Booking fee",
    "NGN\xa0234.56",
    "Rounding",
    "-NGN\xa00.00",
    "Payments",
    "Cash",
    "03/03/2025 09:40",
    "NGN\xa01,234.56",
    "Visit the trip page",
    "You rode with Test Driver",
    "10.00 kilometres | 30 minutes",
    "09:10",
    "1 Test Road, Test Estate 100001, Lagos, Nigeria",
    "09:40",
    "2 Fake Avenue, Testville 100002, Lagos, Nigeria",
    *FOOTER,
)

# Trip receipt in NGN with a date and a time in the header.
RIDE_NGN = _html(
    "15 Sept 2025",
    "10:00",
    "15 Sept 2025 , 10:00",
    "Thanks for riding, Test Rider",
    "Total",
    "₦1,234.56",
    "Trip fare",
    "₦1,234.56",
    "Payments",
    "Cash",
    "₦1,234.56",
    "15/09/2025 10:30",
    "Download PDF",
    "Trip details",
    "5.00 kilometres, 20 minutes",
    "10:05",
    "1 Test Road, Test Estate 100001, Lagos, Nigeria",
    "10:30",
    "2 Fake Avenue, Lagos, Nigeria",
    *FOOTER,
)

# Trip receipt with no NGN marker, and a plate line before the pickup time.
RIDE_CAD = _html(
    "10 Oct 2026",
    "08:00",
    "Thanks for riding, Test Rider",
    "Total",
    "CA$12.34",
    "Trip fare",
    "CA$10.00",
    "HST",
    "CA$2.34",
    "Payments",
    "Test Card ••••0000",
    "CA$10.00",
    "10/10/2026 08:30",
    "Test Card ••••0000",
    "CA$2.34",
    "10/10/2026 09:00",
    "Want to switch your payment method?",
    "Trip details",
    "UberX",
    "2.50 kilometres, 15 minutes",
    "License Plate:",
    "TEST000",
    "08:10",
    "1 Test St W, Toronto, ON A1A 1A1, CA",
    "08:30",
    "2 Fake Crt, Toronto, ON B2B 2B2, CA",
    *FOOTER,
)

# The same trip layout after a failed payment.
RIDE_FAILED_PAYMENT = RIDE_CAD.replace(
    "<tr><td>08:00</td></tr>", "<tr><td>21:00</td></tr><tr><td>Failed payment</td></tr>"
)

# Trip receipt that lists a "Base Fare" and its parts, with no "Trip fare" line.
RIDE_BASE_FARE = _html(
    "Jan 5, 2026",
    "7:15 PM",
    "Thanks for riding, Test Rider",
    "Total",
    "NGN\xa04,321.00",
    "Estimated fare: NGN\xa05,000.00",
    "Base Fare",
    "NGN\xa03,000.00",
    "Distance",
    "NGN\xa0800.00",
    "Booking Fee",
    "NGN\xa0521.00",
    "Payments",
    "Cash",
    "NGN\xa04,321.00",
    "Trip details",
    "12.00 kilometers, 1 hours 5 minutes",
    "7:20 PM",
    "1 Test Road, Test Estate, 100001, Lagos, Nigeria",
    *FOOTER,
)

# UK trip in GBP after a tip, with 12-hour times.
RIDE_GBP_TIP = _html(
    "Mar 3, 2026",
    "9:05\u202fPM",
    "Tip",
    "Thanks for tipping, Test Rider",
    "Total",
    "£12.34",
    "Trip fare",
    "£10.00",
    "Tip",
    "£2.34",
    "Payments",
    "Test Card ••••0000 (test ngn)",
    "£10.00",
    "3/3/26 9:40 PM",
    "Test Card ••••0000 (test ngn)",
    "£2.34",
    "Download PDF",
    "Trip details",
    "3.00 miles, 20 minutes",
    "9:10 PM",
    "1 Test Street, Testwick, London, London, England, E1 1AA",
    "9:40 PM",
    "2 Fake Rd, London SE1 1AA, UK",
    *FOOTER,
)

# Uber Eats order receipt.
EATS_CAD = _html(
    "11 Oct 2026",
    "12:00",
    "Tip",
    "Thanks for tipping, Test Rider",
    "Here's your receipt for Test Kitchen.",
    "Total",
    "CA$12.34",
    "Payments",
    "Test Card ••••0000",
    "CA$12.34",
    "Want to switch your payment method?",
    "Order details",
    "Uber Delivery",
    "12:20 - Pick-up",
    "1 Test St, St Testerines, ON A1A 1A1, CA",
    "12:45 - Delivery",
    "2 Fake St, Fakeville, ON B2B 2B2, CA",
    "Order completed",
    *FOOTER,
)

PROMO = _html("Ride for less this week", "Get 20% off", "Book now", *FOOTER)


def _row(html: str) -> dict:
    return {
        "inbox_id": "a",
        "message_id": "m1",
        "sender_group": "uber",
        "text_html": html,
    }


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


def test_eats_order_parses():
    receipt = parse_eats(EATS_CAD)
    assert receipt is not None
    assert receipt.service == "eats"
    assert receipt.merchant == "Test Kitchen"
    assert (receipt.amount, receipt.currency) == (Decimal("12.34"), "CAD")
    assert receipt.ordered_at == _at(2026, 10, 11, 12, 0, tz=TORONTO)
    assert receipt.city == "St Testerines"
    assert receipt.parser_version == EATS_VERSION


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
