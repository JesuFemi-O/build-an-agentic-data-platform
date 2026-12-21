---
name: dlt-pipelines
description: How this repo builds, runs and debugs dlt pipelines (open-source dlt only). Use for any work under ingestion/ - adding or changing a source, resource, parser or destination, running or backfilling a pipeline, reading the run ledger, or debugging incremental state.
---

# dlt pipelines in this repo

We use **open-source dlt** (Apache 2.0). Do not use the dltHub AI Harness, `dlt[hub]` or the `dlthub` CLI: their licence only covers dltHub's paid services ([ADR 0018](../../../docs/decisions/agents/0018-agent-kits-and-own-dlt-skill.md)). For dlt API details, read `https://dlthub.com/docs/llms.txt` and follow links from there instead of guessing.

## The model: four objects, joined at run time

See [ADR 0009](../../../docs/decisions/ingestion/0009-runtime-pipeline-factory.md).

| Object | Where | Rule |
| --- | --- | --- |
| **Source** | `ingestion/sources/<name>/__init__.py`, a `@dlt.source` function | Registered in the one registry dict. Knows nothing about destinations. |
| **Resource** | Same module as its source | Named as a noun (`emails`, `parsed_receipts`). `write_disposition="merge"` with a stable `primary_key`. |
| **Source profile** | `config.toml` section, e.g. `[sources.inbox.personal]` | Created with `source.clone(name=<profile>, section=<source>)`, e.g. `name="personal", section="inbox"`. One per inbox. Profile names are aliases, never email addresses. |
| **Destination** | Named destination in toml, e.g. `[destination.raw_dev] destination_type = "duckdb"` | Code refers to it only by name (`raw_dev`, `raw_prod`). |
| **Pipeline** | Built by the factory | Name is always `{source}__{profile}__{destination}`. Never call `dlt.pipeline()` yourself. |

Why the pipeline name matters: dlt keeps incremental state (cursors like the last IMAP UID) under the pipeline name, in the pipeline's working folder and in the destination. Rename a pipeline and dlt starts from scratch. The factory derives the name so it can't drift, and dev and prod never share state.

## Running things

Use the CLI, not ad-hoc scripts (`adp`, ADR 0027):

```bash
uv run adp sources                                          # what's registered
uv run adp run inbox --profile personal --dest raw_dev     # one inbox, local
uv run adp run inbox --profile all --dest raw_dev          # every configured inbox
uv run adp run inbox --profile personal --dest raw_dev --resources emails --since 2024-01-01   # backfill
uv run adp runs --last 10                                   # the run ledger (_ops.runs)
```

Never pass `--dest raw_prod` unless the task explicitly says prod.

## Adding a source

Follow [ADR 0020](../../../docs/decisions/ingestion/0020-source-contract.md). First pick the kind:

| Data is… | Kind | Start from |
| --- | --- | --- |
| CSV, JSONL or Parquet files, locally or in S3, GCS or Azure | `core` | `from dlt.sources.filesystem import filesystem, read_csv` (also `read_jsonl`, `read_parquet`) |
| An Excel file | `core` | `filesystem(...)` plus a small transformer that reads the bytes with pandas or openpyxl |
| A REST API | `core` | `from dlt.sources.rest_api import rest_api_source` with a config dict (client, auth, paginator, resources) |
| A SQL database | `core` | `from dlt.sources.sql_database import sql_database` |
| Something `dlt-hub/verified-sources` covers (Google Sheets, Stripe, Notion, …) | `verified` | Never run `dlt init` here ([ADR 0028](../../../docs/decisions/ingestion/0028-copy-verified-sources-at-a-pinned-commit.md)). Fetch `sources/<name>/` at a commit SHA with `gh api`, put it in `ingestion/sources/<name>/`, write `ORIGIN.md` (repo, path, SHA, date), and set `upstream` to `dlt-hub/verified-sources:sources/<name>@<sha>` |
| Anything else | `custom` | Your own `@dlt.source` |

Then, for every kind:

1. Create `ingestion/sources/<name>/__init__.py` exposing a `build(...)` function that returns a configured `DltSource`. It never mentions a destination.
2. Credentials default to `dlt.secrets.value`, settings to `dlt.config.value`. Add the config section to `.dlt/config.toml` and fake secret names to `.env.example`.
3. Add one `SourceSpec(name=..., kind=..., build=..., upstream=...)` line to `ingestion/sources/registry.py`. Data lands in `raw.<name>`.
4. Run it: `uv run adp run <name> --dest raw_dev`, and check `uv run adp runs`.
5. Add a dbt `sources.yml` entry with freshness, and `stg_<name>__<entity>` models.
6. Add a test (fixture-based for any custom parsing, otherwise a smoke run).

## Adding a receipt template (parser)

1. Save a **hand-redacted** example email to `tests/fixtures/<sender>/<template-version>.eml`. Remove names, addresses, phone numbers, card digits and tracking links.
2. Write or extend a pure function `parse(html: str) -> Receipt` in `ingestion/parsers/<sender>.py`. No I/O, no network.
3. Add a test that parses the fixture and checks every field.
4. Route the sender to the parser in the parser registry. Emails that no parser handles, or that raise, go to the failure table with the error, never dropped.

## Incremental loading and keys (inbox source)

- Emails are keyed on `(inbox_id, message_id)`, using the `Message-ID` header. IMAP UIDs are only unique inside one mailbox, so they're for the cursor, not the key.
- The cursor is the IMAP UID, valid only while the mailbox's `UIDVALIDITY` is unchanged. If it changes, do a full reload of that profile.
- Search Gmail with `X-GM-RAW` (e.g. `from:uber.com OR from:glovoapp.com`) in `[Gmail]/All Mail`.
- Store the raw RFC 822 message plus `text_html` and `text_plain`, each decoded with its part's charset.

## Debugging checklist

- **Everything reloaded unexpectedly** → the pipeline name changed, or the local pipeline folder was deleted and the destination state was not restored. Check the name the factory printed.
- **Duplicate rows** → missing or unstable `primary_key`, or `write_disposition` isn't `merge`.
- **Missing emails** → wrong folder (`INBOX` vs `[Gmail]/All Mail`), sender not in the search, or `--since` too recent.
- **Garbled ₦ or £** → a part was decoded with the wrong charset.
- **Schema surprises** → inspect with `uv run dlt pipeline <name> info` and `uv run dlt pipeline <name> schema`.

## Never

- Print, log or commit credentials or raw email content.
- Hard-code a destination inside a source.
- Change the pipeline naming scheme without an ADR.
