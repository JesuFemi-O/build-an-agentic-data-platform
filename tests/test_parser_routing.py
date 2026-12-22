"""Tests for sender routing and the parser contract (ADR 0030). Fake HTML only."""

import re
from datetime import UTC, datetime
from decimal import Decimal

import pytest

from ingestion.parsers import (
    ERROR,
    NO_HTML,
    NO_PARSER,
    ROUTES,
    SKIPPED,
    ParseError,
    Receipt,
    parse_email,
)

HTML = "<html><body><p>fake</p></body></html>"


def _row(
    group: str | None = "uber", html: str | None = HTML, subject: str | None = None
) -> dict:
    return {
        "inbox_id": "a",
        "message_id": "m1",
        "sender_group": group,
        "subject": subject,
        "text_html": html,
    }


def _receipt() -> Receipt:
    return Receipt(
        service="uber",
        ordered_at=datetime(2026, 1, 1, tzinfo=UTC),
        amount=Decimal("10.50"),
        currency="NGN",
        merchant=None,
        city="Lagos",
        parser_version="t1",
    )


def _parse(*parsers):
    return parse_email(_row(), {"uber": list(parsers)})


def test_subject_patterns_are_lists_of_regexes():
    from ingestion.parsers.routing import SUBJECTS

    assert set(SUBJECTS) <= set(ROUTES)
    for patterns in SUBJECTS.values():
        assert patterns and all(isinstance(p, re.Pattern) for p in patterns)


RIDE_SUBJECTS = {"uber": [re.compile("trip"), re.compile("receipt")]}


def _by_subject(subject, group="uber", html=HTML):
    routes = {"uber": [lambda h: _receipt()], "other": [lambda h: _receipt()]}
    return parse_email(_row(group, html, subject), routes, RIDE_SUBJECTS)


@pytest.mark.parametrize("subject", ["Your fake trip", "A receipt", None, ""])
def test_a_receipt_subject_or_no_subject_reaches_the_parsers(subject):
    assert "reason" not in _by_subject(subject)


def test_a_subject_that_matches_no_pattern_is_skipped():
    out = _by_subject("Fake deal")
    assert out["reason"] == SKIPPED and out["sender_group"] == "uber"
    assert "subject" not in out


def test_a_skipped_subject_wins_over_missing_html():
    assert _by_subject("Fake deal", html=None)["reason"] == SKIPPED


def test_a_group_without_patterns_has_no_subject_filter():
    assert "reason" not in _by_subject("Fake deal", group="other")


def test_routes_hold_uber_and_glovo():
    assert set(ROUTES) == {"uber", "glovo"}


@pytest.mark.parametrize("group", ["other", None])
def test_no_parser_is_a_failure(group):
    out = parse_email(_row(group))
    assert out["reason"] == NO_PARSER
    assert (out["inbox_id"], out["message_id"]) == ("a", "m1")
    assert out["sender_group"] == group
    assert out["parsed_at"].tzinfo is not None


def test_unmatched_is_skipped():
    assert parse_email(_row("unmatched"))["reason"] == SKIPPED


@pytest.mark.parametrize("html", [None, ""])
def test_missing_html_is_a_failure(html):
    assert parse_email(_row(html=html))["reason"] == NO_HTML


def test_first_parser_that_claims_the_email_wins():
    out = _parse(lambda h: None, lambda h: _receipt(), lambda h: 1 / 0)
    assert out["service"] == "uber" and out["amount"] == Decimal("10.50")
    assert (out["inbox_id"], out["message_id"]) == ("a", "m1")
    assert out["line_items"] == [] and "reason" not in out


def test_all_parsers_decline_is_no_parser():
    assert _parse(lambda h: None)["reason"] == NO_PARSER


def test_parse_error_reason_is_kept():
    def bad(html):
        raise ParseError("missing_total")

    assert _parse(bad)["reason"] == "missing_total"


def test_other_exceptions_become_error(caplog):
    assert _parse(lambda h: 1 / 0)["reason"] == ERROR
    assert "ZeroDivisionError" in caplog.text
    assert "division" not in caplog.text


def test_non_receipt_return_value_is_an_error():
    assert _parse(lambda h: {"amount": 1})["reason"] == ERROR


def test_receipt_needs_a_time_zone():
    with pytest.raises(ValueError):
        Receipt(
            service="uber",
            ordered_at=datetime(2026, 1, 1),
            amount=Decimal(1),
            currency="NGN",
            merchant=None,
            city=None,
            parser_version="t1",
        )
