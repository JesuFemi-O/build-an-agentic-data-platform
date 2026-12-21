"""The `Receipt` type, the parser contract and the failure reason codes (ADR 0030).

A parser is a pure function `html -> Receipt | None`. It returns `None` when the
HTML is another template, and raises `ParseError(reason)` when it is the right
template but a field is missing. The key is not part of a parser's output: the
router adds `(inbox_id, message_id)`. A receipt holds no address or name.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal

# Reason codes for a failure row. The 95% target excludes SKIPPED.
NO_PARSER = "no_parser"  # no parser claims the email
NO_HTML = "no_html"  # the email has no HTML part
SKIPPED = "skipped"  # not a receipt: the unmatched group or non-receipt mail
ERROR = "error"  # a parser raised an unexpected exception


class ParseError(Exception):
    """The email is the right template but cannot be parsed.

    `reason` is a short code with no email text in it.
    """

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class LineItem:
    """One line of a receipt: a name, a quantity and the line total."""

    name: str
    quantity: int
    total: Decimal


@dataclass(frozen=True)
class Receipt:
    """One parsed receipt. `ordered_at` has a time zone."""

    service: str
    ordered_at: datetime
    amount: Decimal
    currency: str
    merchant: str | None
    city: str | None
    parser_version: str
    charged_amount: Decimal | None = None
    charged_currency: str | None = None
    line_items: list[LineItem] = field(default_factory=list)

    def __post_init__(self) -> None:
        if self.ordered_at.tzinfo is None:
            raise ValueError("ordered_at needs a time zone")


Parser = Callable[[str], Receipt | None]
