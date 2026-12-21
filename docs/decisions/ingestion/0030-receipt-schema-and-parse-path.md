---
id: "0030"
title: Receipt schema and parse path
status: proposed
date: 2026-12-21
domain: ingestion
supersedes: ["0008"]  # only "run as a dlt transformer"
plan_ref: D2
---

# 0030. Receipt schema and parse path

## Context

[ADR 0008](0008-parse-receipts-in-python.md) runs parsers as a transformer on the `emails` resource (`ingestion/sources/inbox/__init__.py`). Each sender group reads from its UID cursor, so a transformer sees only new mail. The emails already in `raw.inbox.emails` need a second path. M2 needs 95% of all emails to parse. C3 needs replay after a parser fix. Issue #64 lists the options.

## Decision

- A custom source, `receipts`, lives in `ingestion/sources/receipts/` with one registry entry and no profiles. Each `adp run receipts` parses every row of `inbox.emails` again.
- It writes `raw.receipts.parsed_receipts` and `raw.receipts.parse_failures` with `write_disposition="replace"`. dlt truncates a replace table also when the run yields no rows ([full loading](https://dlthub.com/docs/general-usage/full-loading)). A fixed parser therefore clears its old failures.
- `SourceSpec` gets `reads: str | None`, here `"inbox"`. The factory opens `dlt.dataset(<run destination>, "inbox")` ([dataset access](https://dlthub.com/docs/general-usage/dataset-access/dataset)) and passes it to the source. The source never names a destination. `raw_dev` always reads `raw_dev`.
- `Receipt` fields: `inbox_id`, `message_id`, `service`, `ordered_at`, `amount`, `currency`, optional `charged_amount` and `charged_currency` ([ADR 0014](../modelling/0014-ngn-reporting-currency.md)), `merchant`, `city`, `line_items` (name, quantity, amount), `parser_version`. No addresses, driver names or phone numbers ([ADR 0012](../access/0012-city-level-location-only.md)).
- One dict maps `sender_group` to an ordered parser list. The first parser that returns a `Receipt` wins.
- A failure row has `inbox_id`, `message_id`, `sender_group`, `reason` (`no_parser`, `no_match`, `bad_field`, `no_html`) and `parsed_at`.
- Parsers use `beautifulsoup4` with the stdlib `html.parser`. No current dependency parses HTML.

## Consequences

- Replay is one command. It needs no re-download, and the inbox source does not change.
- Each run parses all emails. A few thousand emails take seconds. One read of `inbox.emails` fits the MotherDuck free tier.
- dlt replace is not atomic. A failed load can leave a table empty until the next good run.
- dlt loads `line_items` into a child table, `parsed_receipts__line_items`.
- `receipts` must run after `inbox`. The schedule runs them in that order.

## Alternatives considered

- **Transformer on `emails` (option A, ADR 0008):** sees only new mail and needs a separate backfill.
- **Merge on `(inbox_id, message_id)`:** keeps stale failures after a parser fix.
- **Core `sql_database` source on the raw file:** needs its own credentials and can read the wrong destination.
- **`selectolax` or `lxml`:** faster, but compiled. Speed does not matter at this volume, and BeautifulSoup is the common teaching choice.
