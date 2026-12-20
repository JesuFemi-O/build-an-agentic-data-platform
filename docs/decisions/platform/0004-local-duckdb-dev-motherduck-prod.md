---
id: "0004"
title: Local DuckDB for dev, MotherDuck for prod
status: accepted
date: 2026-12-20
domain: platform
supersedes: null
plan_ref: D4
---

# 0004. Local DuckDB for dev, MotherDuck for prod

## Context

We need a safe place to break things and a shared, always-on place for the dashboard and agents. The MotherDuck free plan includes 10 compute hours a month.

## Decision

Dev runs on two local DuckDB files, `data/raw.duckdb` and `data/analytics.duckdb`, attached as `raw` and `analytics`. Prod runs on MotherDuck databases with the same names. dlt switches with a named destination (`raw_dev` / `raw_prod`), dbt with `--target dev|prod`. Object names are identical in both, so only the connection changes.

## Consequences

- Dev is free, fast, offline and disposable.
- MotherDuck-only features (shares, Dives, Flights) can only be tested in prod. We accept that and test them in M4 to M6.

## Alternatives considered

- A MotherDuck `analytics_dev` database: closer to prod, but spends free compute hours on every experiment.
