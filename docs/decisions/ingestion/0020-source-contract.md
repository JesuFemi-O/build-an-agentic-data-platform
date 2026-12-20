---
id: "0020"
title: One source contract for core, verified and custom sources
status: accepted
date: 2026-12-20
domain: ingestion
supersedes: null
extends: "0009"
plan_ref: C15
---

# 0020. One source contract for core, verified and custom sources

## Context

Email is our first source, not our last. Tomorrow the data might be a CSV on a laptop, a spreadsheet, files in a bucket, or an API. [ADR 0009](0009-runtime-pipeline-factory.md) gives us a factory that joins any source to any destination at run time. This ADR fixes what a source must look like so that adding one is routine, whatever kind it is.

dlt offers three kinds of source, all open source (Apache 2.0):

- **Core sources** that ship inside `dlt`: `filesystem` (CSV, JSONL, Parquet from a local folder or an S3, GCS or Azure bucket), `rest_api` (any REST API described as config) and `sql_database`.
- **Verified sources** in `dlt-hub/verified-sources` (Google Sheets, Stripe, Notion, Inbox, …), copied into a project with `dlt init <name> <destination>`.
- **Custom sources**: our own `@dlt.source` functions.

## Decision

Every source, whatever its kind, lives in `ingestion/sources/<name>/` and is registered with one `SourceSpec` entry in `ingestion/sources/registry.py`:

| Field | Meaning |
| --- | --- |
| `name` | Short id, also the default `raw` dataset name (`raw.<name>`) |
| `kind` | `core`, `verified` or `custom` |
| `build` | A function that returns a configured `DltSource`. It never mentions a destination |
| `instances` | Whether the source has several config sections (like one per inbox) |
| `upstream` | For `verified`: the upstream path and commit it was copied from. For `core`: the dlt module |

How each kind is added:

- **Core** (CSV, spreadsheet export, bucket, REST API): no copied code. The module wraps the core source with our config, e.g. `filesystem(bucket_url=...) | read_csv()` or a `rest_api` config dict.
- **Verified** (Google Sheets, Stripe, …): `dlt init <name> duckdb`, move the code into `ingestion/sources/<name>/`, record the upstream commit in a short `ORIGIN.md`, then change it as needed. We own it from then on, as with the inbox source ([ADR 0007](0007-own-the-inbox-source.md)).
- **Custom**: write the `@dlt.source` directly.

Every new source must also:

1. Load into its own dataset, `raw.<name>`, so ownership and lineage stay obvious.
2. Take credentials only through `dlt.secrets.value` and settings through config sections. List the fake secret names in `.env.example`.
3. Get a dbt `sources.yml` entry with freshness checks and `stg_<name>__<entity>` models before anything downstream uses it.
4. Have a test: a fixture-based test for custom parsing logic, or at least a smoke run against `raw_dev`.

The factory, CLI, run ledger, destinations and schedule don't change when a source is added.

## Consequences

- Adding a CSV or API source is one module, one registry line, config, and a staging model: well under an hour.
- A "where did this come from?" question is answered by `kind` and `upstream` in the registry.
- Copied verified sources don't get upstream fixes automatically. `ORIGIN.md` makes it easy to compare later.

## Alternatives considered

- **Install verified sources as packages instead of copying:** dlt distributes them as code to copy, and we usually need to change them.
- **Separate frameworks per source type:** more to learn, and the run ledger and naming rules would fork.
