---
id: "0010"
title: Separate raw and analytics databases
status: accepted
date: 2026-12-20
domain: warehouse
supersedes: null
plan_ref: docs/00-plan.md
---

# 0010. Separate raw and analytics databases

## Context

Different tools write different layers, and MotherDuck shares are created from one database at a time.

## Decision

Two databases. `raw` is written only by dlt (`inbox` dataset, `_ops` ledger). `analytics` is written only by dbt, with schemas `staging` (1:1 with raw, typed, PII removed), `intermediate` (dedupe, FX, joins) and `marts` (the only layer humans and agents read). Both are owned by `svc_pipeline` in prod.

## Consequences

- `analytics` can be dropped and rebuilt from `raw` at any time (C3).
- Readers get a share of `analytics` limited to `marts.*`; `raw` is never shared.

## Alternatives considered

- One database with schemas: simpler, but shares would need careful patterns to avoid exposing raw email bodies.
