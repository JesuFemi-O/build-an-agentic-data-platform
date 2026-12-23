"""Read the item and amount rows of a glovo receipt (ADR 0030). Both layouts use them.

A line item is a row of three cells (quantity, name, line total). A fee or a
total is a row of two cells (label, amount). The functions find rows by that
shape and by labels, never by personal text.

A discounted line shows the paid line total and then the original price in a
`product__original-price` cell. Only the paid line total is read. An item the
shop did not have is struck through (`strikethrough`) and was not charged, so
it is left out.
"""

import copy
import re
from decimal import Decimal

from bs4 import BeautifulSoup, Tag

from ingestion.parsers.receipt import LineItem

MONEY = re.compile(r"(-?)\s*([^\w\s.,-]+)\s*(\d[\d,]*(?:\.\d+)?)")
NO_COST = "no cost"
QUANTITY = re.compile(r"(\d+)\s*x")
ORIGINAL_PRICE = "product__original-price"
REMOVED = "strikethrough"  # an item the shop did not have: not charged

AmountRow = tuple[str, Decimal, str | None]


def text(node: Tag) -> str:
    """Return the text of `node` with the white space collapsed."""
    return " ".join(node.get_text(" ").split())


def first_string(node: Tag) -> str:
    """Return the first text string in `node`, or an empty string."""
    for string in node.stripped_strings:
        return string
    return ""


def _cells(row: Tag) -> list[Tag]:
    return row.find_all("td", recursive=False)


def _money(value: str) -> tuple[Decimal, str] | None:
    """Return (amount, symbol), or None if `value` is not one amount."""
    match = MONEY.fullmatch(value.strip())
    if match is None:
        return None
    sign, symbol, digits = match.groups()
    return Decimal(sign + digits.replace(",", "")), symbol


def _amount_row(row: Tag) -> AmountRow | None:
    """Read a (label, amount) row. "No cost" is a zero amount with no symbol."""
    cells = _cells(row)
    if len(cells) != 2:
        return None
    value = text(cells[1])
    if value.lower() == NO_COST:
        return first_string(cells[0]), Decimal(0), None
    money = _money(value)
    if money is None:
        return None
    return first_string(cells[0]), money[0], money[1]


def _paid_price(cell: Tag) -> str:
    """Return the text of a price cell without the original (struck) price."""
    cell = copy.copy(cell)  # a deep copy: the soup stays whole
    for node in cell.select(f".{ORIGINAL_PRICE}"):
        node.decompose()
    return text(cell)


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
    quantity = QUANTITY.fullmatch(text(cells[0]))
    money = _money(_paid_price(cells[2]))
    if quantity is None or money is None:
        return None
    return LineItem(first_string(cells[1]), int(quantity.group(1)), money[0])


def amounts(soup: BeautifulSoup) -> tuple[list[LineItem], list[AmountRow]]:
    """Return the line items and the (label, amount, symbol) rows, in order."""
    rows = soup.find_all("tr")
    items = [item for row in rows if (item := _item_row(row))]
    amount_rows = [amount for row in rows if (amount := _amount_row(row))]
    return items, amount_rows
