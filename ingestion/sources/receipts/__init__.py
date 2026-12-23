"""The receipts source: parse every loaded email again (ADR 0030).

The factory passes `dataset`, the `inbox` dataset on the run destination
(`SourceSpec.reads`). The source never names a destination.

One resource reads `inbox.emails` once. It writes each output row of
`parse_email` to `parsed_receipts` or to `parse_failures`. Both tables use
`replace`, so a fixed parser also clears its old failures. dlt loads
`line_items` into `parsed_receipts__line_items`. That table appears only after
the first receipt with line items loads.

The source has no profiles and ignores `since`: each run parses all emails.
"""

from collections.abc import Iterator
from datetime import date
from typing import Any

import dlt
from dlt.extract import DltResource

from ingestion.parsers import Parser, parse_email
from ingestion.sources.receipts.tally import Tally

EMAILS = "emails"
# `date` is the email Date header. Routing passes it to parsers as `sent_at`.
READ_COLUMNS = (
    "inbox_id",
    "message_id",
    "sender_group",
    "subject",
    "date",
    "text_html",
)
RECEIPTS = "parsed_receipts"
FAILURES = "parse_failures"
KEY = ("inbox_id", "message_id")
CHUNK_SIZE = 500


def _columns(**types: str) -> dict[str, dict[str, Any]]:
    """Return column hints. Each column gets its own dict, because dlt edits them."""
    timestamp = {"data_type": "timestamp", "timezone": True}
    return {
        name: dict(timestamp) if kind == "timestamp" else {"data_type": kind}
        for name, kind in types.items()
    }


# Hints keep nullable columns in the table when no row has a value yet.
RECEIPT_COLUMNS = _columns(
    inbox_id="text",
    message_id="text",
    service="text",
    ordered_at="timestamp",
    amount="decimal",
    currency="text",
    merchant="text",
    city="text",
    parser_version="text",
    charged_amount="decimal",
    charged_currency="text",
    ordered_at_source="text",
    line_items_match="bool",
)
FAILURE_COLUMNS = _columns(
    inbox_id="text",
    message_id="text",
    sender_group="text",
    reason="text",
    parsed_at="timestamp",
)


def email_rows(dataset: dlt.Dataset) -> Iterator[dict[str, Any]]:
    """Yield the columns that the parsers need, one dict per email."""
    if EMAILS not in dataset.tables:
        raise ValueError(
            f"dataset {dataset.dataset_name!r} has no table {EMAILS!r}. "
            "Run `adp run inbox` first."
        )
    relation = dataset[EMAILS].select(*READ_COLUMNS)
    for chunk in relation.iter_fetch(chunk_size=CHUNK_SIZE):
        for values in chunk:
            yield dict(zip(READ_COLUMNS, values, strict=True))


def _table_hints(table: str, columns: dict[str, dict[str, Any]]) -> Any:
    """Set the hints of `table`. dlt also creates the table when it gets no rows."""
    return dlt.mark.with_hints(
        dlt.mark.materialize_table_schema(),
        dlt.mark.make_hints(table_name=table, primary_key=KEY, columns=columns),
        create_table_variant=True,
    )


def parsed_receipts(
    dataset: dlt.Dataset, routes: dict[str, list[Parser]] | None = None
) -> DltResource:
    """Return the resource that writes `parsed_receipts` and `parse_failures`.

    `routes` replaces the parser routes, for tests.
    """

    @dlt.resource(name=RECEIPTS, write_disposition="replace")
    def _parse() -> Iterator[Any]:
        yield _table_hints(RECEIPTS, RECEIPT_COLUMNS)
        yield _table_hints(FAILURES, FAILURE_COLUMNS)
        tally = Tally()
        for email in email_rows(dataset):
            row = parse_email(email, routes)
            tally.add(row)
            table = FAILURES if "reason" in row else RECEIPTS
            yield dlt.mark.with_table_name(row, table)
        tally.log()

    return _parse()


@dlt.source(name="receipts")
def receipts(
    profile: str | None = None,
    since: date | None = None,
    dataset: Any = None,
    routes: Any = None,
) -> DltResource:
    """Parse every email in `dataset`. `profile` and `since` are not used.

    `routes` replaces the parser routes, for tests.
    """
    if dataset is None:
        raise ValueError("receipts needs `dataset`. Run it through the factory.")
    return parsed_receipts(dataset, routes)
