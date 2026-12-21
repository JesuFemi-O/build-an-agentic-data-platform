"""Receipt parsers (ADR 0030): one module per sender, routed by sender group."""

from ingestion.parsers.receipt import (
    ERROR,
    NO_HTML,
    NO_PARSER,
    SKIPPED,
    LineItem,
    ParseError,
    Parser,
    Receipt,
)
from ingestion.parsers.routing import ROUTES, parse_email

__all__ = [
    "ERROR",
    "NO_HTML",
    "NO_PARSER",
    "ROUTES",
    "SKIPPED",
    "LineItem",
    "ParseError",
    "Parser",
    "Receipt",
    "parse_email",
]
