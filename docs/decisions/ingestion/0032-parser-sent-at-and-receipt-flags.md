---
id: "0032"
title: Parsers can read the email date, and receipts carry two quality flags
status: proposed
date: 2026-12-23
domain: ingestion
supersedes: null
extends: "0030"
plan_ref: D2
---

# 0032. Parsers can read the email date, and receipts carry two quality flags

## Context

[ADR 0030](0030-receipt-schema-and-parse-path.md) defines a parser as `html -> Receipt`. Some glovo receipts have no order date in the HTML, so they failed with `no_date`. The email `Date` header has a usable time. Issue #94 and PR 95 added it.

Also, a glovo 2024 receipt can have a "Products" subtotal that disagrees with its line items. The parser keeps the receipt, but dbt must know which receipts these are (issue #93).

The code is on `main` in `ingestion/parsers/receipt.py`, `ingestion/parsers/routing.py`, `ingestion/parsers/glovo.py` and `ingestion/sources/receipts/__init__.py`.

## Decision

- A parser may accept an optional keyword, `sent_at: datetime | None`. The `Parser` type stays `Callable[[str], Receipt | None]`.
- The `receipts` source reads the `date` column of `inbox.emails`. Routing parses it with `email.utils.parsedate_to_datetime`. A missing or bad header becomes `None`. A naive result, for example from `-0000`, becomes UTC.
- Routing passes `sent_at=` only to a parser whose signature has that parameter. Other parsers get the HTML only.
- A parser uses `sent_at` only when the HTML has no order date. A date in the HTML that does not parse still raises `no_date`.
- `Receipt.ordered_at_source` is `body` (default) or `email_header`. `Receipt` rejects other values.
- `Receipt.line_items_match` is `True` when the line totals plus fees equal `amount`. It is `False` when only the Products subtotal check passes. It is `None` when the parser does not check it.
- Both fields are columns of `parsed_receipts`, with column hints.

## Consequences

- More glovo receipts parse, with no change to the Uber parsers.
- dbt can flag `email_header` dates and `False` matches. Staging models must carry both columns.
- A header time is the send time, not the order time. It can be some minutes late.
- Signature inspection is implicit. A parser that renames the keyword silently loses `sent_at`. Tests must cover each parser that uses it.
- No cost on the free tiers. The `date` column is already in `raw`.

## Alternatives considered

- **Change `Parser` to `(html, sent_at)` for all parsers:** every Uber parser changes, for no gain.
- **Pass the whole email row:** parsers stop being pure `html` functions and can see PII columns.
- **Fill missing dates in dbt from `inbox.emails`:** the receipt then fails in Python and never reaches dbt.
- **Drop receipts whose line items disagree:** we lose real totals. A flag is cheaper.
