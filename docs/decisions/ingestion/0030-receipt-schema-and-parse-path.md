---
id: "0030"
title: Receipt schema and parse path
status: proposed
date: 2026-12-21
domain: ingestion
supersedes: ["0008"]  # the transformer and the table location only. The rest of 0008 stays
extends: "0020"
plan_ref: D2
---

# 0030. Receipt schema and parse path

## Context

[ADR 0008](0008-parse-receipts-in-python.md) parses in a transformer on `emails` (`ingestion/sources/inbox/__init__.py`). A transformer sees only new mail, so emails already in `raw.inbox.emails` need a second path. M2 needs 95% to parse. C3 needs replay. Issue #64 lists the options.

## Decision

- A custom source, `receipts`, parses all of `inbox.emails` on each `adp run receipts`. It has no profiles and ignores `--since`.
- `SourceSpec` gets `reads: str | None`. If set, the factory calls `build(profile, since, dataset=dlt.dataset(<run destination>, reads))`. The factory fails if `raw_dev` has no path.
- One resource reads once and writes `parsed_receipts` (key `(inbox_id, message_id)`) and `parse_failures`, with `replace`.
- `Receipt`: the key, `service`, `ordered_at` (with time zone), `amount`, `currency`, optional `charged_amount` and `charged_currency`, `merchant`, pickup `city`, `line_items` (name, quantity, line total), `parser_version`. No addresses or names.
- `sender_group` maps to an ordered parser list. A parser returns a `Receipt`, returns `None` for another template, or raises `ParseError(reason)`. The source catches other exceptions as `error`.
- A failure row: the key, `sender_group`, `reason`, `parsed_at`. Non-receipt mail and the `unmatched` group get `skipped`. The 95% target excludes `skipped`.
- Parsers use `beautifulsoup4` with `html.parser`.

## Consequences

- Replay is one command, with no re-download. The inbox source does not change.
- Each run reads `text_html` of every email. We expect this to be small, but nobody measured it.
- dlt truncates a `replace` table also after a run with no rows (dlt 1.33 `extract/extract.py`), so a fixed parser clears its old failures. Replace is not atomic. A failed load can leave a table empty until the next good run.
- dlt loads `line_items` into `parsed_receipts__line_items`.
- The schedule ([ADR 0016](../orchestration/0016-github-actions-schedule-flights-on-demand.md)) must run `receipts` after `inbox`.
- Follow-ups: the `merge` rule in `AGENTS.md`, `.claude/skills/dlt-pipelines/SKILL.md` and `docs/00-plan.md` still say merge or transformer. The ADR 0008 index row needs a note.

## Alternatives considered

- **Transformer on `emails` (option A):** sees only new mail.
- **Merge on the key:** keeps stale failures after a fix.
- **Core `sql_database` source:** needs its own credentials and can read the wrong destination.
- **`selectolax` or `lxml`:** compiled, and speed does not matter here.
