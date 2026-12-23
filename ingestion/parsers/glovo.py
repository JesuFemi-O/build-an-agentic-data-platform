"""Parsers for glovo receipt emails. One function per template version (ADR 0030).

Glovo has two layouts. The 2023 layout (`div.order`) has an order confirmation
and a receipt. The 2024 layout ("receipt from" in the header) has the receipt
only. Both lay out a line item as a row of three cells (quantity, name, line
total) and a fee or total as a row of two cells (label, amount). The parsers
find rows by that shape and by labels, never by personal text.

Fees are not part of a `Receipt`. A parser reads them only to check the total.
When the 2024 layout has a "Products" subtotal, the check is subtotal plus fees,
and the line items are kept as shown even if they disagree (issue #93 flags
those in dbt). Otherwise the check is line totals plus fees, so a misread row
is a failure, not a wrong amount. The 2023 "Supplied" row is not used.

A discounted line shows the paid line total and then the original price in a
`product__original-price` cell. The parsers read the paid line total only.
An item the shop did not have is struck through (`strikethrough`) and was
not charged, so it is left out.

`RECEIPT_SUBJECTS` lists the subject patterns of receipt mail. The router
skips glovo mail whose subject matches none of them, for example a promo.

Only ₦ amounts parse, because the currency also sets the time zone of the
local times in the email. Another currency raises `currency` until someone
adds it to `CURRENCIES`.
"""

import copy
import re
from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup, Tag

from ingestion.parsers.receipt import SKIPPED, LineItem, ParseError, Parser, Receipt

# Currency symbol -> (ISO code, time zone of the local times in the email).
CURRENCIES = {"₦": ("NGN", ZoneInfo("Africa/Lagos"))}
# Breakdown rows that repeat the sum of the line items.
SUBTOTALS = {"products", "supplied"}
MONEY = re.compile(r"(-?)\s*([^\w\s.,-]+)\s*(\d[\d,]*(?:\.\d+)?)")
NO_COST = "no cost"
QUANTITY = re.compile(r"(\d+)\s*x")
DATE = re.compile(
    r"(?:started on|Delivery time:)\s*"
    r"([A-Z][a-z]{2} \d{1,2}, \d{4})[,|\s]+(\d{1,2}:\d{2}(?:\s?[AP]M)?)"
)
TIME_FORMATS = ("%b %d, %Y %I:%M %p", "%b %d, %Y %H:%M")
ORIGINAL_PRICE = "product__original-price"
REMOVED = "strikethrough"  # an item the shop did not have: not charged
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


def _text(node: Tag) -> str:
    return " ".join(node.get_text(" ").split())


def _first_string(node: Tag) -> str:
    for text in node.stripped_strings:
        return text
    return ""


def _cells(row: Tag) -> list[Tag]:
    return row.find_all("td", recursive=False)


def _money(text: str) -> tuple[Decimal, str] | None:
    """Return (amount, symbol), or None if `text` is not one amount."""
    match = MONEY.fullmatch(text.strip())
    if match is None:
        return None
    sign, symbol, digits = match.groups()
    return Decimal(sign + digits.replace(",", "")), symbol


def _amount_row(row: Tag) -> tuple[str, Decimal, str | None] | None:
    """Read a (label, amount) row. "No cost" is a zero amount with no symbol."""
    cells = _cells(row)
    if len(cells) != 2:
        return None
    value = _text(cells[1])
    if value.lower() == NO_COST:
        return _first_string(cells[0]), Decimal(0), None
    money = _money(value)
    if money is None:
        return None
    return _first_string(cells[0]), money[0], money[1]


def _paid_price(cell: Tag) -> str:
    """Return the text of a price cell without the original (struck) price."""
    cell = copy.copy(cell)  # a deep copy: the soup stays whole
    for node in cell.select(f".{ORIGINAL_PRICE}"):
        node.decompose()
    return _text(cell)


def _removed(cell: Tag) -> bool:
    """True when the shop did not have the item: the cell or its content is struck."""
    return (
        REMOVED in (cell.get("class") or [])
        or cell.select_one(f".{REMOVED}") is not None
    )


def _item_row(row: Tag) -> LineItem | None:
    """Read a (quantity, name, line total) row. Modifier lines are not names."""
    cells = _cells(row)
    if len(cells) != 3 or any(_removed(cell) for cell in cells[1:]):
        return None
    quantity = QUANTITY.fullmatch(_text(cells[0]))
    money = _money(_paid_price(cells[2]))
    if quantity is None or money is None:
        return None
    return LineItem(_first_string(cells[1]), int(quantity.group(1)), money[0])


def _currency(symbol: str | None) -> tuple[str, ZoneInfo]:
    if symbol not in CURRENCIES:
        raise ParseError("currency")
    return CURRENCIES[symbol]


def _ordered_at(soup: BeautifulSoup, zone: ZoneInfo) -> datetime:
    """Read the order start time, or else the delivery time, in local time."""
    text = _text(soup).replace("\u202f", " ")
    match = DATE.search(text)
    if match is None:
        raise ParseError("no_date")
    clock = re.sub(r"(\d)([AP]M)", r"\1 \2", match.group(2))
    stamp = f"{match.group(1)} {clock}"
    for fmt in TIME_FORMATS:
        try:
            return datetime.strptime(stamp, fmt).replace(tzinfo=zone)
        except ValueError:
            continue
    raise ParseError("no_date")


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


def _amounts(soup: BeautifulSoup) -> tuple[list[LineItem], list[tuple]]:
    rows = soup.find_all("tr")
    items = [item for row in rows if (item := _item_row(row))]
    amounts = [amount for row in rows if (amount := _amount_row(row))]
    return items, amounts


def _check_total(
    items: list[LineItem], subtotal: Decimal | None, fees: list[tuple], total: Decimal
) -> None:
    """Fees plus the Products subtotal, or the line totals if there is none."""
    goods = sum((item.total for item in items), Decimal(0))
    charged = (goods if subtotal is None else subtotal) + sum(
        (fee[1] for fee in fees), Decimal(0)
    )
    if charged != total:
        raise ParseError("total_mismatch")


def _build(
    soup: BeautifulSoup, merchant: str | None, city: str | None, version: str
) -> Receipt:
    """Build a receipt from the rows of either layout."""
    items, amounts = _amounts(soup)
    totals = [row for row in amounts if row[0].lower() == "total"]
    if not totals:
        raise ParseError("no_total")
    if not items:
        raise ParseError("no_items")
    _, total, symbol = totals[0]
    currency, zone = _currency(symbol)
    before_total = amounts[: amounts.index(totals[0])]
    fees = [row for row in before_total if row[0].lower() not in SUBTOTALS]
    subtotals = [row[1] for row in before_total if row[0].lower() == "products"]
    _check_total(items, subtotals[0] if subtotals else None, fees, total)
    return Receipt(
        service="glovo",
        ordered_at=_ordered_at(soup, zone),
        amount=total,
        currency=currency,
        merchant=merchant,
        city=city,
        parser_version=version,
        line_items=items,
    )


def _store_2023(soup: BeautifulSoup) -> tuple[str | None, str | None]:
    """Read the merchant and its city from the first address block."""
    caption = soup.select_one("div.order td.addresses__row__caption")
    if caption is None:
        return None, None
    comment = caption.select_one(".addresses__row__caption__comment")
    return _first_string(caption) or None, _city(comment and _text(comment))


def _is_2023(soup: BeautifulSoup) -> bool:
    return soup.select_one("div.order table.products") is not None


def parse_confirmed_2023(html: str) -> Receipt | None:
    """The 2023 order confirmation: "Order confirmed", with the start time."""
    soup = BeautifulSoup(html, "html.parser")
    if not _is_2023(soup) or soup.select_one("div.order-bill") is not None:
        return None
    message = soup.select_one("div.order div.message")
    if message is None or "started on" not in _text(message):
        return None
    return _build(soup, *_store_2023(soup), "glovo-confirmed-2023")


def parse_receipt_2023(html: str) -> Receipt | None:
    """The 2023 receipt: a bill number, VAT notes and the delivery time."""
    soup = BeautifulSoup(html, "html.parser")
    if not _is_2023(soup) or soup.select_one("div.order-bill") is None:
        return None
    return _build(soup, *_store_2023(soup), "glovo-receipt-2023")


def _header(soup: BeautifulSoup) -> str:
    subtitle = soup.select_one("td.header__subtitle")
    return _text(subtitle).lower() if subtitle else ""


def parse_cancelled(html: str) -> Receipt | None:
    """A cancelled or refunded order is not a receipt.

    Only the title counts (`td.header__title` in 2024, `h2.title` in 2023).
    The subtitle and the address block hold the merchant name.
    """
    soup = BeautifulSoup(html, "html.parser")
    title = soup.select_one("td.header__title") or soup.select_one("div.order h2.title")
    words = _text(title).lower() if title else ""
    if "cancelled" in words or "refund" in words:
        raise ParseError(SKIPPED)
    return None


def parse_delivered_2024(html: str) -> Receipt | None:
    """The 2024 layout: "receipt from <merchant>", a bill ID, a delivery time."""
    soup = BeautifulSoup(html, "html.parser")
    subtitle = soup.select_one("td.header__subtitle")
    if subtitle is None or "receipt from" not in _header(soup):
        return None
    strong = subtitle.find("strong")
    merchant = _text(strong) if strong else None
    store = soup.select_one("td.label-details")
    return _build(soup, merchant, _city(store and _text(store)), "glovo-2024")


def skip_non_receipt(html: str) -> Receipt | None:
    """Glovo mail with no "Total" and no amount (a promo, for example) is skipped.

    Mail with a "Total" or a currency amount that no parser claims stays a
    `no_parser` failure, so a new receipt layout counts against the target.
    """
    text = _text(BeautifulSoup(html, "html.parser"))
    has_total = re.search(r"\btotal\b", text, re.IGNORECASE) is not None
    has_amount = any(symbol in text for symbol in CURRENCIES)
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
