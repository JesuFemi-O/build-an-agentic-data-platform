"""The receipts source parses fake email rows from a tmp DuckDB (ADR 0030)."""

import dataclasses
import logging
from datetime import UTC, date, datetime
from decimal import Decimal

import dlt
import duckdb
import pytest
from typer.testing import CliRunner

from ingestion import factory, logs
from ingestion.cli import app
from ingestion.parsers import LineItem, ParseError, Receipt
from ingestion.parsers.receipt import EMAIL_HEADER
from ingestion.sources import registry
from ingestion.sources.receipts import receipts
from ingestion.sources.receipts.tally import Tally

runner = CliRunner()
GOOD = "<p>fake-template-good</p>"
OTHER = "<p>fake-template-other</p>"
BROKEN = "<p>fake-template-broken</p>"
KEYS = ("inbox_id", "message_id", "sender_group", "subject", "text_html")
SENT = "Tue, 02 Jan 2024 09:30:00 +0000"
EMAILS = [
    {**dict(zip(KEYS, values, strict=True)), "date": SENT}
    for values in (
        ("a", "<m1@fake>", "ride", "Your trip", GOOD),
        ("a", "<m2@fake>", "ride", "Your trip", OTHER),
        ("b", "<m1@fake>", "food", "Your order", BROKEN),
        ("b", "<m3@fake>", "ride", "Your trip", None),
        ("b", "<m4@fake>", "unmatched", "Your trip", GOOD),
        # The real glovo subject patterns skip a promo subject.
        ("b", "<m5@fake>", "glovo", "Fake deal", GOOD),
    )
]
SUMMARY = (
    "[receipts] parsed 1 of 4 (25.0%), 3 failures "
    "(no_html=1, no_parser=1, no_total=1, skipped=2)"
)


def _receipt() -> Receipt:
    return Receipt(
        service="ride",
        ordered_at=datetime(2024, 1, 2, 9, 30, tzinfo=UTC),
        amount=Decimal("12.50"),
        currency="GBP",
        merchant=None,
        city="Fake City",
        parser_version="ride-v1",
        line_items=[LineItem(name="Trip", quantity=1, total=Decimal("12.50"))],
    )


def ride_parser(html: str, sent_at: datetime | None = None) -> Receipt | None:
    """Use the Date header, as a parser does when the HTML has no date."""
    if html != GOOD or sent_at is None:
        return None
    return dataclasses.replace(
        _receipt(),
        ordered_at=sent_at,
        ordered_at_source=EMAIL_HEADER,
        line_items_match=False,
    )


def food_parser(html: str) -> Receipt | None:
    raise ParseError("no_total")


@dlt.source(name="inbox")
def fake_inbox(profile=None, since=None, rows=None):
    """Stands in for the inbox source. It loads `rows` into `inbox.emails`."""

    @dlt.resource(name="emails", write_disposition="replace")
    def emails():
        yield rows

    return emails


ROUTES = {"ride": [ride_parser], "food": [food_parser]}


def _with_fake_routes(profile, since, **kwargs):
    return receipts(profile, since, routes=ROUTES, **kwargs)


@pytest.fixture
def env(pipeline_env, monkeypatch):
    """The real receipts entry, with fake parsers passed as `routes`."""
    spec = dataclasses.replace(registry.SOURCES["receipts"], build=_with_fake_routes)
    monkeypatch.setitem(registry.SOURCES, "receipts", spec)
    return pipeline_env


def _load_emails(monkeypatch, rows):
    spec = registry.SourceSpec(
        name="inbox",
        kind="custom",
        build=lambda profile, since: fake_inbox(profile, since, rows=rows),
    )
    monkeypatch.setitem(registry.SOURCES, "inbox", spec)
    factory.run("inbox", None, "raw_dev")


def _query(env, sql):
    con = duckdb.connect(str(env / "data" / "raw_dev.duckdb"), read_only=True)
    try:
        return con.execute(sql).fetchall()
    finally:
        con.close()


def _failures(env):
    sql = (
        "select inbox_id, message_id, sender_group, reason from receipts.parse_failures"
    )
    return sorted(_query(env, sql))


def test_run_writes_receipts_and_failures(env, monkeypatch):
    _load_emails(monkeypatch, EMAILS)
    factory.run("receipts", None, "raw_dev")
    receipts = _query(
        env,
        "select inbox_id, message_id, service, ordered_at, amount, currency, "
        "merchant, city, parser_version, charged_amount, ordered_at_source, "
        "line_items_match "
        "from receipts.parsed_receipts",
    )
    assert len(receipts) == 1
    row = receipts[0]
    assert row[:3] == ("a", "<m1@fake>", "ride")
    assert row[3].astimezone(UTC) == datetime(2024, 1, 2, 9, 30, tzinfo=UTC)
    assert row[4:] == (
        Decimal("12.50"),
        "GBP",
        None,
        "Fake City",
        "ride-v1",
        None,
        EMAIL_HEADER,
        False,
    )
    items = _query(
        env, "select name, quantity, total from receipts.parsed_receipts__line_items"
    )
    assert items == [("Trip", 1, Decimal("12.50"))]
    assert _failures(env) == [
        ("a", "<m2@fake>", "ride", "no_parser"),
        ("b", "<m1@fake>", "food", "no_total"),
        ("b", "<m3@fake>", "ride", "no_html"),
        ("b", "<m4@fake>", "unmatched", "skipped"),
        ("b", "<m5@fake>", "glovo", "skipped"),
    ]


def test_a_fixed_parser_clears_its_old_failures(env, monkeypatch):
    _load_emails(monkeypatch, EMAILS)
    factory.run("receipts", None, "raw_dev")
    _load_emails(monkeypatch, EMAILS[:1])
    factory.run("receipts", None, "raw_dev")
    assert _failures(env) == []
    count = "select count(*) from receipts.parsed_receipts"
    assert _query(env, count) == [(1,)]


def test_the_run_logs_counts_per_reason_and_no_email_text(env, monkeypatch, caplog):
    _load_emails(monkeypatch, EMAILS)
    with caplog.at_level(logging.INFO, logger=logs.LOGGER):
        factory.run("receipts", None, "raw_dev")
    assert SUMMARY in caplog.text
    for text in ("fake-template", "<m1@fake>", "Fake deal"):
        assert text not in caplog.text


def test_since_is_ignored_with_a_warning(env, monkeypatch, caplog):
    _load_emails(monkeypatch, EMAILS)
    with caplog.at_level(logging.INFO, logger=logs.LOGGER):
        factory.run("receipts", None, "raw_dev", since=date(2030, 1, 1))
    assert len(_failures(env)) == 5
    assert "[factory] receipts ignores --since" in caplog.text
    assert "receipts__default__raw_dev into raw_dev: full" in caplog.text
    assert "backfill" not in caplog.text


@pytest.mark.parametrize(
    ("rows", "empty", "full"),
    [
        (EMAILS[1:], "parsed_receipts", "parse_failures"),
        (EMAILS[:1], "parse_failures", "parsed_receipts"),
    ],
)
def test_a_first_run_creates_the_table_that_gets_no_rows(
    env, monkeypatch, rows, empty, full
):
    _load_emails(monkeypatch, rows)
    factory.run("receipts", None, "raw_dev")
    assert _query(env, f"select count(*) from receipts.{empty}") == [(0,)]
    assert _query(env, f"select count(*) from receipts.{full}") == [(len(rows),)]


def test_a_missing_emails_table_fails_clearly(env):
    with pytest.raises(Exception, match="has no table 'emails'"):
        factory.run("receipts", None, "raw_dev")


def test_raw_dev_without_a_path_fails_clearly(env, monkeypatch):
    monkeypatch.delenv("DESTINATION__RAW_DEV__CREDENTIALS")
    with pytest.raises(ValueError, match="DESTINATION__RAW_DEV__CREDENTIALS"):
        factory.run("receipts", None, "raw_dev")


def test_registry_lists_receipts_as_custom_without_profiles(env):
    spec = registry.SOURCES["receipts"]
    fields = (spec.kind, spec.profiles, spec.reads, spec.uses_since)
    assert fields == ("custom", False, "inbox", False)
    result = runner.invoke(app, ["sources"])
    assert "receipts\tcustom\tprofiles=false" in result.output


def test_tally_without_emails_reports_zero():
    assert Tally().summary() == "parsed 0 of 0 (0.0%), 0 failures"


def test_tally_leaves_skipped_out_of_the_rate():
    tally = Tally()
    for row in ({}, {"reason": "skipped"}, {"reason": "error"}):
        tally.add(row)
    assert tally.summary() == "parsed 1 of 2 (50.0%), 1 failures (error=1, skipped=1)"
