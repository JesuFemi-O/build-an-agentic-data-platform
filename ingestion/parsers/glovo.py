"""Parsers for glovo receipt emails. One function per template version (ADR 0030).

Glovo has two layouts. The 2023 layout (`div.order`) has an order confirmation
and a receipt. The 2024 layout ("receipt from" in the header) has the receipt
only. `glovo_rows` reads the item and amount rows of both layouts.

Fees are not part of a `Receipt`. A parser reads them only to check the total.
When the 2024 layout has a "Products" subtotal, the check is subtotal plus fees,
and the line items are kept as shown even if they disagree (issue #93 flags
those in dbt). Otherwise the check is line totals plus fees, so a misread row
is a failure, not a wrong amount. The 2023 "Supplied" row is not used.
`line_items_match` is False when only the subtotal check passes.

Some receipts have no order date in the HTML. A receipt parser then uses
`sent_at`, the time of the email `Date` header, in the local time zone. It
sets `ordered_at_source` to `email_header`. Without `sent_at` it raises
`no_date`. A date that is in the HTML but does not parse also raises `no_date`.

`RECEIPT_SUBJECTS` lists the subject patterns of receipt mail. The router
skips glovo mail whose subject matches none of them, for example a promo.

Only ₦ amounts parse, because the currency also sets the time zone of the
local times in the email. Another currency raises `currency` until someone
adds it to `CURRENCIES`.
"""

import re
from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup

from ingestion.parsers.glovo_rows import AmountRow, amounts, first_string, text
from ingestion.parsers.receipt import (
    BODY,
    EMAIL_HEADER,
    SKIPPED,
    LineItem,
    ParseError,
    Parser,
    Receipt,
)

# Currency symbol -> (ISO code, time zone of the local times in the email).
CURRENCIES = {"₦": ("NGN", ZoneInfo("Africa/Lagos"))}
# Breakdown rows that repeat the sum of the line items.
SUBTOTALS = {"products", "supplied"}
DATE = re.compile(
    r"(?:started on|Delivery time:)\s*"
    r"([A-Z][a-z]{2} \d{1,2}, \d{4})[,|\s]+(\d{1,2}:\d{2}(?:\s?[AP]M)?)"
)
TIME_FORMATS = ("%b %d, %Y %I:%M %p", "%b %d, %Y %H:%M")
# Receipt subjects: "details of your ...", "... confirmation", and receipt,
# refund or cancel words. A bare "order" also matches promos, so it is not here.
RECEIPT_SUBJECTS = [
    re.compile(rf"\b{words}", re.IGNORECASE)
    for words in (
        r"details\s+of\s+your\b",
        r"glovo\s+confirmation\b",
        "receipt",
        "refund",
        "cancel",
    )
]


def _currency(symbol: str | None) -> tuple[str, ZoneInfo]:
    if symbol not in CURRENCIES:
        raise ParseError("currency")
    return CURRENCIES[symbol]


def _body_date(soup: BeautifulSoup, zone: ZoneInfo) -> datetime | None:
    """Read the order start time, or else the delivery time, in local time.

    Return None if the HTML has no date. Raise `no_date` if it does not parse.
    """
    page = text(soup).replace("\u202f", " ")
    match = DATE.search(page)
    if match is None:
        return None
    clock = re.sub(r"(\d)([AP]M)", r"\1 \2", match.group(2))
    stamp = f"{match.group(1)} {clock}"
    for fmt in TIME_FORMATS:
        try:
            return datetime.strptime(stamp, fmt).replace(tzinfo=zone)
        except ValueError:
            continue
    raise ParseError("no_date")


def _ordered_at(
    soup: BeautifulSoup, zone: ZoneInfo, sent_at: datetime | None
) -> tuple[datetime, str]:
    """Return the order time and its source: the HTML, or else `sent_at`."""
    found = _body_date(soup, zone)
    if found is not None:
        return found, BODY
    if sent_at is None:
        raise ParseError("no_date")
    return sent_at.astimezone(zone), EMAIL_HEADER


def _city(address: str | None) -> str | None:
    """Return the city of "street, ..., city, country", without a postcode.

    An address with fewer than 3 parts may have no country, so the part
    before the last one can be a street. Return None for it.
    """
    if not address:
        return None
    parts = [part.strip() for part in address.split(",") if part.strip()]
    if len(parts) < 3:
        return None
    return re.sub(r"\d+", "", parts[-2]).strip() or None


def _check_total(
    items: list[LineItem],
    subtotal: Decimal | None,
    fees: list[AmountRow],
    total: Decimal,
) -> bool:
    """Fees plus the Products subtotal, or the line totals if there is none.

    Return True if the line totals plus the fees equal the total.
    """
    goods = sum((item.total for item in items), Decimal(0))
    fee_sum = sum((fee[1] for fee in fees), Decimal(0))
    if (goods if subtotal is None else subtotal) + fee_sum != total:
        raise ParseError("total_mismatch")
    return goods + fee_sum == total


def _build(
    soup: BeautifulSoup,
    store: tuple[str | None, str | None],
    version: str,
    sent_at: datetime | None,
) -> Receipt:
    """Build a receipt from the rows of either layout. `store` is (merchant, city)."""
    items, rows = amounts(soup)
    totals = [row for row in rows if row[0].lower() == "total"]
    if not totals:
        raise ParseError("no_total")
    if not items:
        raise ParseError("no_items")
    _, total, symbol = totals[0]
    currency, zone = _currency(symbol)
    before_total = rows[: rows.index(totals[0])]
    fees = [row for row in before_total if row[0].lower() not in SUBTOTALS]
    subtotals = [row[1] for row in before_total if row[0].lower() == "products"]
    match = _check_total(items, subtotals[0] if subtotals else None, fees, total)
    ordered_at, source = _ordered_at(soup, zone, sent_at)
    return Receipt(
        service="glovo",
        ordered_at=ordered_at,
        amount=total,
        currency=currency,
        merchant=store[0],
        city=store[1],
        parser_version=version,
        line_items=items,
        ordered_at_source=source,
        line_items_match=match,
    )


def _store_2023(soup: BeautifulSoup) -> tuple[str | None, str | None]:
    """Read the merchant and its city from the first address block."""
    caption = soup.select_one("div.order td.addresses__row__caption")
    if caption is None:
        return None, None
    comment = caption.select_one(".addresses__row__caption__comment")
    return first_string(caption) or None, _city(comment and text(comment))


def _is_2023(soup: BeautifulSoup) -> bool:
    return soup.select_one("div.order table.products") is not None


def parse_confirmed_2023(html: str, sent_at: datetime | None = None) -> Receipt | None:
    """The 2023 order confirmation: "Order confirmed", with the start time."""
    soup = BeautifulSoup(html, "html.parser")
    if not _is_2023(soup) or soup.select_one("div.order-bill") is not None:
        return None
    message = soup.select_one("div.order div.message")
    if message is None or "started on" not in text(message):
        return None
    return _build(soup, _store_2023(soup), "glovo-confirmed-2023", sent_at)


def parse_receipt_2023(html: str, sent_at: datetime | None = None) -> Receipt | None:
    """The 2023 receipt: a bill number, VAT notes and the delivery time."""
    soup = BeautifulSoup(html, "html.parser")
    if not _is_2023(soup) or soup.select_one("div.order-bill") is None:
        return None
    return _build(soup, _store_2023(soup), "glovo-receipt-2023", sent_at)


def _header(soup: BeautifulSoup) -> str:
    subtitle = soup.select_one("td.header__subtitle")
    return text(subtitle).lower() if subtitle else ""


def parse_cancelled(html: str) -> Receipt | None:
    """A cancelled or refunded order is not a receipt.

    Only the title counts (`td.header__title` in 2024, `h2.title` in 2023).
    The subtitle and the address block hold the merchant name.
    """
    soup = BeautifulSoup(html, "html.parser")
    title = soup.select_one("td.header__title") or soup.select_one("div.order h2.title")
    words = text(title).lower() if title else ""
    if "cancelled" in words or "refund" in words:
        raise ParseError(SKIPPED)
    return None


def parse_delivered_2024(html: str, sent_at: datetime | None = None) -> Receipt | None:
    """The 2024 layout: "receipt from <merchant>", a bill ID, a delivery time."""
    soup = BeautifulSoup(html, "html.parser")
    subtitle = soup.select_one("td.header__subtitle")
    if subtitle is None or "receipt from" not in _header(soup):
        return None
    strong = subtitle.find("strong")
    merchant = text(strong) if strong else None
    address = soup.select_one("td.label-details")
    store = (merchant, _city(address and text(address)))
    return _build(soup, store, "glovo-2024", sent_at)


def skip_non_receipt(html: str) -> Receipt | None:
    """Glovo mail with no "Total" and no amount (a promo, for example) is skipped.

    Mail with a "Total" or a currency amount that no parser claims stays a
    `no_parser` failure, so a new receipt layout counts against the target.
    """
    page = text(BeautifulSoup(html, "html.parser"))
    has_total = re.search(r"\btotal\b", page, re.IGNORECASE) is not None
    has_amount = any(symbol in page for symbol in CURRENCIES)
    if not has_total and not has_amount:
        raise ParseError(SKIPPED)
    return None


PARSERS: list[Parser] = [
    parse_cancelled,
    parse_confirmed_2023,
    parse_receipt_2023,
    parse_delivered_2024,
    skip_non_receipt,
]
