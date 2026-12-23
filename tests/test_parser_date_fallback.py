"""The email Date header as a fallback order date (issue #94). Fake HTML only.

The HTML keeps the class names and the row shape of the glovo 2024 layout.
Every name and amount is made up.
"""

from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from ingestion.parsers import ParseError, Receipt, glovo, parse_email
from ingestion.parsers.receipt import BODY, EMAIL_HEADER

LAGOS = ZoneInfo("Africa/Lagos")
HEADER = "Sat, 02 Mar 2024 12:00:00 +0000"
SENT_AT = datetime(2024, 3, 2, 12, 0, tzinfo=UTC)


def _html(delivery: str = "", line: str = "₦1,000.00") -> str:
    """A fake 2024 receipt. An empty `delivery` gives no date in the HTML.

    The Products subtotal is ₦1,000.00, so another `line` disagrees with it.
    """
    when = f"<tr><td>Delivery time: {delivery}</td></tr>" if delivery else ""
    return f"""<html><body><table>
    <tr><td class="header__title">Hey Test, your order was delivered</td></tr>
    <tr><td class="header__subtitle">
      Find below the receipt from <strong>Test Kitchen</strong></td></tr>
    <tr><td><strong>1x</strong></td><td class="product">Fake Rice</td>
      <td>{line}</td></tr>
    <tr><td>Products</td><td>₦1,000.00</td></tr>
    <tr><td>Services</td><td>₦200.00</td></tr>
    <tr><td>Total</td><td>₦1,200.00</td></tr>
    {when}
    </table></body></html>"""


def _row(html: str, date: str | None) -> dict:
    return {
        "inbox_id": "a",
        "message_id": "m1",
        "sender_group": "glovo",
        "subject": "Your fake receipt",
        "date": date,
        "text_html": html,
    }


def _receipt(source: str = BODY) -> Receipt:
    return Receipt(
        service="fake",
        ordered_at=SENT_AT,
        amount=Decimal(1),
        currency="NGN",
        merchant=None,
        city=None,
        parser_version="t1",
        ordered_at_source=source,
    )


def test_no_date_in_html_uses_sent_at_in_local_time():
    receipt = glovo.parse_delivered_2024(_html(), sent_at=SENT_AT)
    assert receipt.ordered_at == datetime(2024, 3, 2, 13, 0, tzinfo=LAGOS)
    assert receipt.ordered_at.utcoffset() == timedelta(hours=1)
    assert receipt.ordered_at_source == EMAIL_HEADER
    assert receipt.amount == Decimal("1200.00")


def test_a_date_in_html_wins_over_sent_at():
    receipt = glovo.parse_delivered_2024(_html("Mar 04, 2024 | 18:05"), SENT_AT)
    assert receipt.ordered_at == datetime(2024, 3, 4, 18, 5, tzinfo=LAGOS)
    assert receipt.ordered_at_source == BODY


def test_no_date_and_no_sent_at_is_no_date():
    with pytest.raises(ParseError) as exc:
        glovo.parse_delivered_2024(_html())
    assert exc.value.reason == "no_date"


def test_a_date_that_does_not_parse_is_no_date_also_with_sent_at():
    with pytest.raises(ParseError) as exc:
        glovo.parse_delivered_2024(_html("Mar 99, 2024 | 18:05"), SENT_AT)
    assert exc.value.reason == "no_date"


def test_routing_passes_the_date_header_to_glovo():
    out = parse_email(_row(_html(), HEADER))
    assert "reason" not in out
    assert out["ordered_at"] == SENT_AT
    assert out["ordered_at_source"] == EMAIL_HEADER


@pytest.mark.parametrize("date", [None, "", "not a date"])
def test_a_missing_or_bad_date_header_keeps_no_date(date):
    assert parse_email(_row(_html(), date))["reason"] == "no_date"


@pytest.mark.parametrize(
    ("header", "expected"),
    [
        (HEADER, SENT_AT),
        (
            "Sat, 02 Mar 2024 13:00:00 +0100",
            datetime(2024, 3, 2, 13, 0, tzinfo=timezone(timedelta(hours=1))),
        ),
        ("Sat, 02 Mar 2024 12:00:00 -0000", SENT_AT),  # no local zone: UTC
        ("not a date", None),
        ("Mon, 1 Jan 99999999999999999999 10:00:00 +0000", None),  # OverflowError
        (None, None),
    ],
)
def test_routing_reads_the_header_as_an_aware_sent_at(header, expected):
    seen = []

    def parse(html: str, sent_at: datetime | None = None) -> Receipt:
        seen.append(sent_at)
        return _receipt()

    parse_email(_row("<p>fake</p>", header), {"glovo": [parse]})
    assert seen == [expected]
    assert expected is None or seen[0].tzinfo is not None


def test_a_parser_without_sent_at_gets_the_html_only():
    out = parse_email(_row("<p>fake</p>", HEADER), {"glovo": [lambda h: _receipt()]})
    assert out["ordered_at_source"] == BODY


def test_receipt_rejects_an_unknown_source():
    with pytest.raises(ValueError):
        _receipt("guess")


def test_line_items_match_when_lines_plus_fees_equal_the_total():
    receipt = glovo.parse_delivered_2024(_html("Mar 04, 2024 | 18:05"))
    assert receipt.line_items_match is True


def test_line_items_do_not_match_when_only_the_subtotal_agrees():
    receipt = glovo.parse_delivered_2024(_html("Mar 04, 2024 | 18:05", "₦1,300.00"))
    assert receipt.amount == Decimal("1200.00")
    assert receipt.line_items[0].total == Decimal("1300.00")
    assert receipt.line_items_match is False
