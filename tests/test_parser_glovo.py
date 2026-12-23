"""Tests for the glovo parsers (ADR 0030). Hand-written HTML with fake values only.

The HTML keeps the shape of each real layout: the class names, the row cells
and the labels. Every name, address and amount is made up.
"""

from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from ingestion.parsers import SKIPPED, LineItem, ParseError, glovo, parse_email

LAGOS = ZoneInfo("Africa/Lagos")
STORE_2023 = "1 Fake Road, Fakeville 100001, Testcity, Testland"
STORE_2024 = "2 Fake Way, Fakeville, Testcity 100002, Testcity, Testland"
ITEMS = [
    LineItem("Fake Rice", 1, Decimal("1000.00")),
    LineItem("Fake Stew", 2, Decimal("2500.00")),
]


def _item_2023(qty: str, name: str, price: str) -> str:
    return (
        f'<tr class="products__row"><td class="products__amount">{qty}</td>'
        f'<td class="products__product">{name}'
        '<div class="products__product__comment">Extra fake topping</div></td>'
        f'<td class="products__price">{price}</td></tr>'
    )


def _fee_2023(label: str, price: str, note: str = "") -> str:
    return (
        f'<tr><td>{label}<div class="breakdown__comment">{note}</div></td>'
        f'<td class="breakdown__price">{price}</td></tr>'
    )


def _html_2023(message: str, bill: bool, fees: str, total: str = "₦3,500.00") -> str:
    bill_div = '<div class="order-bill">Number of bill simplified: FAKE1</div>'
    return f"""<html><body><div class="container"><div class="order">
    <h2 class="title">Title</h2>{bill_div if bill else ""}
    <div class="message">Hi Test,<br>Your glovo (<b>ID: FAKE</b>) {message}</div>
    <table class="addresses table"><tbody><tr class="addresses__row">
      <td class="addresses__row__icon"><img></td>
      <td class="addresses__row__caption">Test Kitchen
        <div class="addresses__row__caption__comment">{STORE_2023}<br></div>
      </td></tr></tbody></table>
    <table class="addresses table"><tbody><tr class="addresses__row">
      <td class="addresses__row__icon"><img></td>
      <td class="addresses__row__caption">Delivery time: Jan 2, 2023 3:04 PM</td>
    </tr></tbody></table>
    <table class="products table">
      {_item_2023("1x", "Fake Rice", "₦1,000.00")}
      {_item_2023("2x", "Fake Stew", "₦2,500.00")}
    </table>
    <table class="breakdown table">{fees}</table>
    <table class="table total"><tr><td>Total</td><td>{total}</td></tr></table>
    <div class="payment">{total} paid by your card</div>
    </div></div></body></html>"""


CONFIRMED = _html_2023(
    "was started on Jan 2, 2023 1:04 PM. Order details are below:",
    bill=False,
    fees=_fee_2023("Services", "₦100.00")
    + _fee_2023("Delivery", "₦200.00")
    + _fee_2023("Coupons", "-₦300.00"),
)
RECEIPT_2023 = _html_2023(
    "was just dropped off at the delivery address you requested.",
    bill=True,
    fees=_fee_2023("Supplied", "₦3,500.00")
    + _fee_2023("Coupons", "-₦300.00")
    + _fee_2023("Delivery", "₦200.00", "Taxable amount ₦186.05 plus VAT (7.5%) ₦13.95")
    + _fee_2023("Services", "₦100.00", "Taxable amount ₦93.02 plus VAT (7.5%) ₦6.98"),
)


def _item_2024(qty: str, names: list[str], price: str, original: str = "") -> str:
    lines = "".join(f"<tr><td>{name}</td></tr>" for name in names)
    was = f'<tr><td class="product__original-price">{original}</td></tr>'
    was = was if original else ""
    return (
        f"<tr><td><strong>{qty}</strong></td>"
        f'<td class="product"><table>{lines}</table></td>'
        f"<td><table><tr><td>{price}</td></tr>{was}</table></td></tr>"
    )


def _fee_2024(label: str, price: str, note: str = "") -> str:
    return (
        f"<tr><td><table><tr><td>{label}</td></tr><tr><td>{note}</td></tr></table></td>"
        f"<td>{price}</td></tr>"
    )


DEFAULT_ITEMS_2024 = _item_2024("1x", ["Fake Rice"], "₦1,000.00") + _item_2024(
    "2x", ["Fake Stew", "Big pack, Fake side"], "₦2,500.00"
)


def _html_2024(
    when: str, fees: str, total: str = "₦3,500.00", items: str = DEFAULT_ITEMS_2024
) -> str:
    return f"""<html><body><table><thead><tr><td><table><tr><td class="header">
    <table class="header__inner-container">
      <tr><td class="header__title">Hey Test, your order was delivered</td></tr>
      <tr><td class="header__subtitle">
        Find below the receipt from <strong>Test Kitchen</strong></td></tr>
    </table></td></tr></table></td></tr></thead>
    <tbody><tr><td class="body">
      <table class="table__padded"><tr><td><strong>Products</strong></td>
        <td><span class="highlight">Bill ID: FAKE1</span></td></tr></table>
      <table class="table__padded">
        {items}
        <tr><td><img></td><td>No cutlery requested</td><td></td></tr>
      </table>
      <table class="table__padded">{fees}</table>
      <table class="table__padded"><tr><td>Total</td><td>{total}</td></tr></table>
      <table class="body__delivery-details"><tr><td><table>
        <tr><td><span class="highlight">Deliver from</span></td></tr>
        <tr><td class="label">Test Kitchen</td></tr>
        <tr><td class="label-details">{STORE_2024}</td></tr>
        <tr><td><span class="highlight">Deliver to</span></td></tr>
        <tr><td>9 Other Road, Otherville, Othercity, Testland</td></tr>
      </table></td></tr></table>
      <table><tr><td>Courier Test</td></tr>
        <tr><td>Delivery time: {when}</td></tr></table>
    </td></tr></tbody></table></body></html>"""


FEES_2024 = (
    _fee_2024("Products", "₦3,500.00")
    + _fee_2024("Services", "₦300.00", "Taxable amount ₦279.07 plus VAT (7.5%) ₦20.93")
    + _fee_2024("Delivery", "No cost")
    + _fee_2024("Discount", "-₦300.00")
)
DELIVERED_2024 = _html_2024("Mar 04, 2024 | 18:05", FEES_2024)

CANCELLED = """<html><body><table><tr><td class="header__title">
<a class="no-color">Your order was cancelled and <span>refunded</span></a></td></tr>
<tr><td class="header__subtitle">Find the order details and refund information from
<strong>Test Kitchen</strong> below</td></tr>
<tr><td>Total refunded</td><td>₦3,500.00</td></tr></table></body></html>"""

REFUNDED_2023 = """<html><body><div class="order"><h2 class="title">Order refunded</h2>
<div class="message">Hi Test, we refunded you ₦3,500.00.</div>
<table class="addresses table"><tr class="addresses__row">
<td class="addresses__row__caption">Test Kitchen</td></tr></table>
<table class="products table"><tr class="products__row">
<td class="products__amount">x</td><td class="products__product"></td>
<td class="products__price">₦3,500.00</td></tr></table></div></body></html>"""

PROMO = "<html><body><h1>Fake deal</h1><p>Free delivery this week.</p></body></html>"
AMOUNT_NO_TOTAL = "<html><body><p>Amount paid</p><p>₦3,500.00</p></body></html>"


def _parse(html: str, subject: str | None = None) -> dict:
    row = {
        "inbox_id": "a",
        "message_id": "m1",
        "sender_group": "glovo",
        "subject": subject,
        "text_html": html,
    }
    return parse_email(row)


def test_glovo_route_holds_the_parsers():
    from ingestion.parsers import ROUTES

    assert ROUTES["glovo"] is glovo.PARSERS
    assert glovo.PARSERS[0] is glovo.parse_cancelled
    assert glovo.PARSERS[-1] is glovo.skip_non_receipt


def test_confirmed_2023():
    receipt = glovo.parse_confirmed_2023(CONFIRMED)
    assert receipt is not None
    assert receipt.service == "glovo"
    assert receipt.ordered_at == datetime(2023, 1, 2, 13, 4, tzinfo=LAGOS)
    assert (receipt.amount, receipt.currency) == (Decimal("3500.00"), "NGN")
    assert (receipt.charged_amount, receipt.charged_currency) == (None, None)
    assert (receipt.merchant, receipt.city) == ("Test Kitchen", "Testcity")
    assert receipt.line_items == ITEMS
    assert receipt.parser_version == "glovo-confirmed-2023"


def test_receipt_2023_uses_the_delivery_time():
    receipt = glovo.parse_receipt_2023(RECEIPT_2023)
    assert receipt is not None
    assert receipt.ordered_at == datetime(2023, 1, 2, 15, 4, tzinfo=LAGOS)
    assert (receipt.amount, receipt.currency) == (Decimal("3500.00"), "NGN")
    assert (receipt.merchant, receipt.city) == ("Test Kitchen", "Testcity")
    assert receipt.line_items == ITEMS
    assert receipt.parser_version == "glovo-receipt-2023"


def test_delivered_2024():
    receipt = glovo.parse_delivered_2024(DELIVERED_2024)
    assert receipt is not None
    assert receipt.ordered_at == datetime(2024, 3, 4, 18, 5, tzinfo=LAGOS)
    assert (receipt.amount, receipt.currency) == (Decimal("3500.00"), "NGN")
    assert (receipt.merchant, receipt.city) == ("Test Kitchen", "Testcity")
    assert receipt.line_items == ITEMS
    assert receipt.parser_version == "glovo-2024"


@pytest.mark.parametrize(
    ("when", "expected"),
    [
        ("Mar 04, 2024 | 18:05", datetime(2024, 3, 4, 18, 5)),
        ("Mar 4, 2026, 6:05\u202fPM", datetime(2026, 3, 4, 18, 5)),
        ("Mar 4, 2026, 6:05PM", datetime(2026, 3, 4, 18, 5)),
        ("Mar 4, 2026 12:05 AM", datetime(2026, 3, 4, 0, 5)),
    ],
)
def test_delivery_time_formats(when, expected):
    receipt = glovo.parse_delivered_2024(_html_2024(when, FEES_2024))
    assert receipt is not None
    assert receipt.ordered_at == expected.replace(tzinfo=LAGOS)
    assert receipt.ordered_at.utcoffset() is not None


@pytest.mark.parametrize(
    ("html", "version"),
    [
        (CONFIRMED, "glovo-confirmed-2023"),
        (RECEIPT_2023, "glovo-receipt-2023"),
        (DELIVERED_2024, "glovo-2024"),
    ],
)
def test_router_picks_one_parser_per_template(html, version):
    out = _parse(html)
    assert out["parser_version"] == version
    assert (out["inbox_id"], out["message_id"]) == ("a", "m1")
    assert [item["quantity"] for item in out["line_items"]] == [1, 2]


@pytest.mark.parametrize(
    "parse",
    [glovo.parse_confirmed_2023, glovo.parse_receipt_2023, glovo.parse_delivered_2024],
)
@pytest.mark.parametrize("html", [PROMO, "<html><body><p>fake</p></body></html>"])
def test_parsers_return_none_for_another_template(parse, html):
    assert parse(html) is None


def test_each_parser_claims_only_its_own_template():
    assert glovo.parse_confirmed_2023(RECEIPT_2023) is None
    assert glovo.parse_confirmed_2023(DELIVERED_2024) is None
    assert glovo.parse_receipt_2023(CONFIRMED) is None
    assert glovo.parse_delivered_2024(CONFIRMED) is None
    assert glovo.parse_cancelled(DELIVERED_2024) is None


def test_cancelled_order_is_skipped():
    with pytest.raises(ParseError) as exc:
        glovo.parse_cancelled(CANCELLED)
    assert exc.value.reason == SKIPPED
    assert _parse(CANCELLED)["reason"] == SKIPPED


def test_mail_with_no_total_and_no_amount_is_skipped():
    assert _parse(PROMO)["reason"] == SKIPPED


def test_amount_without_a_total_is_no_parser():
    assert _parse(AMOUNT_NO_TOTAL)["reason"] == "no_parser"


def test_merchant_name_does_not_make_a_receipt_cancelled():
    html = DELIVERED_2024.replace("Test Kitchen", "Refund Bistro")
    assert glovo.parse_cancelled(html) is None
    receipt = glovo.parse_delivered_2024(html)
    assert receipt is not None and receipt.merchant == "Refund Bistro"


@pytest.mark.parametrize(
    ("address", "city"),
    [
        ("1 Fake Road, Fakeville 100001, Testcity, Testland", "Testcity"),
        ("1 Fake Road, Testcity, Testland", "Testcity"),
        ("12 Fake Way, Fakeville", None),
        ("12 Fake Way", None),
        ("", None),
    ],
)
def test_city_needs_three_address_parts(address, city):
    html = DELIVERED_2024.replace(STORE_2024, address)
    receipt = glovo.parse_delivered_2024(html)
    assert receipt is not None and receipt.city == city


def test_unknown_layout_with_a_total_is_no_parser():
    html = "<html><body><p>Total</p><p>₦3,500.00</p></body></html>"
    assert _parse(html)["reason"] == "no_parser"


def test_wrong_total_is_a_mismatch():
    html = _html_2024("Mar 04, 2024 | 18:05", FEES_2024, total="₦9,999.00")
    with pytest.raises(ParseError) as exc:
        glovo.parse_delivered_2024(html)
    assert exc.value.reason == "total_mismatch"


def test_missing_total_is_a_failure():
    html = CONFIRMED.replace("<td>Total</td>", "<td>Sum</td>")
    with pytest.raises(ParseError) as exc:
        glovo.parse_confirmed_2023(html)
    assert exc.value.reason == "no_total"


def test_missing_date_is_a_failure():
    html = DELIVERED_2024.replace("Delivery time:", "Arrived:")
    with pytest.raises(ParseError) as exc:
        glovo.parse_delivered_2024(html)
    assert exc.value.reason == "no_date"


def test_unknown_currency_is_a_failure():
    html = DELIVERED_2024.replace("₦", "€")
    with pytest.raises(ParseError) as exc:
        glovo.parse_delivered_2024(html)
    assert exc.value.reason == "currency"


def test_no_line_items_is_a_failure():
    html = (
        _html_2024("Mar 04, 2024 | 18:05", FEES_2024)
        .replace("2x", "two")
        .replace("1x", "one")
    )
    with pytest.raises(ParseError) as exc:
        glovo.parse_delivered_2024(html)
    assert exc.value.reason == "no_items"


def test_receipt_holds_no_address():
    receipt = glovo.parse_delivered_2024(DELIVERED_2024)
    assert receipt is not None
    flat = repr(receipt)
    assert "Fake Way" not in flat and "Other Road" not in flat


def _discounted(*items: str) -> str:
    fees = _fee_2024("Products", "₦3,500.00") + _fee_2024("Delivery", "No cost")
    return _html_2024("Mar 04, 2024 | 18:05", fees, items="".join(items))


@pytest.mark.parametrize(
    "items",
    [
        # Every line has a discount: the old parser found no items.
        (
            _item_2024("1x", ["Fake Rice -10%"], "₦1,000.00", "₦1,100.00"),
            _item_2024("2x", ["Fake Stew Promo"], "₦2,500.00", "₦3,000.00"),
        ),
        # One line has a discount: the old parser dropped it and the total failed.
        (
            _item_2024("1x", ["Fake Rice"], "₦1,000.00"),
            _item_2024("2x", ["Fake Stew Promo"], "₦2,500.00", "₦3,000.00"),
        ),
    ],
)
def test_discounted_lines_use_the_paid_price(items):
    receipt = glovo.parse_delivered_2024(_discounted(*items))
    assert receipt is not None
    assert receipt.amount == Decimal("3500.00")
    lines = [(i.quantity, i.total) for i in receipt.line_items]
    assert lines == [(1, Decimal("1000.00")), (2, Decimal("2500.00"))]


def test_refunded_2023_order_is_skipped():
    assert _parse(REFUNDED_2023)["reason"] == SKIPPED


def test_items_that_were_not_available_are_left_out():
    removed = (
        '<tr><td><strong>1x</strong></td><td class="product"><table>'
        '<tr><td class="strikethrough">Fake Syrup</td></tr></table></td>'
        '<td><table><tr><td class="strikethrough">₦9,000.00</td></tr></table></td></tr>'
    )
    items = removed + _item_2024("1x", ["Fake Rice"], "₦1,000.00")
    items += _item_2024("2x", ["Fake Stew"], "₦2,500.00")
    receipt = glovo.parse_delivered_2024(_discounted(items))
    assert receipt is not None
    assert [i.name for i in receipt.line_items] == ["Fake Rice", "Fake Stew"]


def test_total_checks_the_products_subtotal_when_lines_disagree():
    # The line says 3,800 but the subtotal and the total agree on 3,500.
    items = _item_2024("1x", ["Fake Rice"], "₦1,300.00")
    items += _item_2024("2x", ["Fake Stew"], "₦2,500.00")
    receipt = glovo.parse_delivered_2024(_discounted(items))
    assert receipt is not None
    assert receipt.amount == Decimal("3500.00")
