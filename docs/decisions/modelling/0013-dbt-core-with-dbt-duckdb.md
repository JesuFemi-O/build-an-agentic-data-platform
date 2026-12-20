---
id: "0013"
title: dbt Core with the dbt-duckdb adapter
status: accepted
date: 2026-12-20
domain: modelling
supersedes: null
plan_ref: D5
---

# 0013. dbt Core with the dbt-duckdb adapter

## Context

dbt v2 (Fusion) now ships a built-in DuckDB adapter, but dbt Core with dbt-duckdb has the most tutorials and is what MotherDuck's cookbooks use.

## Decision

Use dbt-core with dbt-duckdb. Dev target attaches the local files, prod target uses `md:` paths. Staging models are views, marts are tables. Unit tests and source freshness are part of `dbt build`.

## Consequences

- Beginners can follow any existing tutorial.
- We revisit v2 once its DuckDB support is mature, as a separate lesson.

## Alternatives considered

- dbt v2 / Fusion: faster, newer, fewer examples.
