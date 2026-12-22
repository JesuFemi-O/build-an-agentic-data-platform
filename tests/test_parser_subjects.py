"""Tests for the subject filter in routing (ADR 0030). Fake subjects only.

The filter runs after the parsers. It turns `no_parser` into `skipped` only.
"""

import re
from datetime import UTC, datetime
from decimal import Decimal

import pytest

from ingestion.parsers import (
    NO_HTML,
    NO_PARSER,
    ROUTES,
    SKIPPED,
    Receipt,
    parse_email,
)
from ingestion.parsers.routing import SUBJECTS
from tests.test_parser_glovo import AMOUNT_NO_TOTAL, DELIVERED_2024

HTML = "<html><body><p>fake</p></body></html>"
RIDE_SUBJECTS = {"uber": [re.compile("trip"), re.compile("receipt")]}
# Fake subjects with the real shapes: "glovo confirmation", "details of your".
GLOVO_RECEIPT_SUBJECTS = (
    "Fake glovo confirmation|Details of your Glovo fake|Details of your order fake|"
    "Your receipt|Your order was cancelled|Order refunded"
).split("|")
# A promo shape: the word "orders" alone must not make a receipt.
PROMO_SUBJECTS = ["Unlimited free deliveries on supermarket orders", "Order now"]
BLANK_SUBJECTS = [None, "", "   "]


def _receipt() -> Receipt:
    when = datetime(2026, 1, 1, tzinfo=UTC)
    return Receipt("uber", when, Decimal("10.50"), "NGN", None, None, "t1")


def _row(subject, group="uber", html=HTML) -> dict:
    return {
        "inbox_id": "a",
        "message_id": "m1",
        "sender_group": group,
        "subject": subject,
        "text_html": html,
    }


def _ride(subject, group="uber", html=HTML, claims=False) -> dict:
    parser = (lambda h: _receipt()) if claims else (lambda h: None)
    routes = {"uber": [parser], "other": [parser]}
    return parse_email(_row(subject, group, html), routes, RIDE_SUBJECTS)


def _glovo(subject, html) -> dict:
    return parse_email(_row(subject, "glovo", html))


def test_subject_patterns_are_lists_of_regexes():
    assert set(SUBJECTS) <= set(ROUTES)
    for patterns in SUBJECTS.values():
        assert patterns and all(isinstance(p, re.Pattern) for p in patterns)


def test_no_parser_with_another_subject_is_skipped():
    out = _ride("Fake deal")
    assert out["reason"] == SKIPPED and out["sender_group"] == "uber"
    assert "subject" not in out


@pytest.mark.parametrize("subject", ["Your fake trip", "A receipt", *BLANK_SUBJECTS])
def test_no_parser_with_a_receipt_or_blank_subject_stays_no_parser(subject):
    assert _ride(subject)["reason"] == NO_PARSER


@pytest.mark.parametrize("subject", ["Fake deal", *BLANK_SUBJECTS])
def test_a_receipt_that_parses_is_never_skipped(subject):
    assert "reason" not in _ride(subject, claims=True)


def test_missing_html_stays_no_html():
    assert _ride("Fake deal", html=None)["reason"] == NO_HTML


def test_a_group_without_patterns_has_no_subject_filter():
    assert _ride("Fake deal", group="other")["reason"] == NO_PARSER


@pytest.mark.parametrize("subject", [*GLOVO_RECEIPT_SUBJECTS, *BLANK_SUBJECTS])
def test_glovo_receipt_subjects_keep_no_parser(subject):
    assert _glovo(subject, AMOUNT_NO_TOTAL)["reason"] == NO_PARSER


@pytest.mark.parametrize("subject", PROMO_SUBJECTS)
def test_glovo_promo_subjects_are_skipped(subject):
    assert _glovo(subject, AMOUNT_NO_TOTAL)["reason"] == SKIPPED


@pytest.mark.parametrize("subject", PROMO_SUBJECTS)
def test_a_glovo_receipt_with_a_promo_subject_still_parses(subject):
    assert _glovo(subject, DELIVERED_2024)["parser_version"] == "glovo-2024"
