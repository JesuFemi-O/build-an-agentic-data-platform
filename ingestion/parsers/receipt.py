"""The `Receipt` type, the parser contract and the failure reason codes (ADR 0030).

A parser is a pure function `html -> Receipt | None`. It returns `None` when the
HTML is another template, and raises `ParseError(reason)` when it is the right
template but a field is missing. The key is not part of a parser's output: the
router adds `(inbox_id, message_id)`. A receipt holds no address or name.

A parser can also take a keyword `sent_at: datetime | None`, the time of the
email `Date` header. It uses `sent_at` only when the HTML has no order date,
and then sets `ordered_at_source` to `EMAIL_HEADER`.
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

# Values of `Receipt.ordered_at_source`: where `ordered_at` came from.
BODY = "body"  # the email HTML
EMAIL_HEADER = "email_header"  # the email `Date` header: dbt can flag it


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
    """One parsed receipt. `ordered_at` has a time zone.

    `ordered_at_source` is `BODY` or `EMAIL_HEADER`. `line_items_match` is
    True when the line totals plus the fees equal `amount`, False when they do
    not, and None when the parser does not check it.
    """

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
    ordered_at_source: str = BODY
    line_items_match: bool | None = None

    def __post_init__(self) -> None:
        if self.ordered_at.tzinfo is None:
            raise ValueError("ordered_at needs a time zone")
        if self.ordered_at_source not in (BODY, EMAIL_HEADER):
            raise ValueError("ordered_at_source must be body or email_header")


# A parser may also accept an optional `sent_at` keyword. Routing passes it by
# name only to a parser that has the parameter, so the type stays `[str]`.
Parser = Callable[[str], Receipt | None]
