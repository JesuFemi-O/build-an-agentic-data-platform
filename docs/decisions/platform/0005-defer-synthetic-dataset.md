---
id: "0005"
title: Defer the synthetic public dataset
status: accepted
date: 2026-12-20
domain: platform
supersedes: null
plan_ref: D7
---

# 0005. Defer the synthetic public dataset

## Context

A synthetic dataset would let readers run the platform without their own inbox and give CI real data. But we don't yet know the quirks of real receipts, so a synthetic set built now would be wrong.

## Decision

No synthetic dataset in the first build (it becomes C21). CI uses a few hand-redacted email fixtures for parser tests and dbt unit tests, which mock their own inputs.

## Consequences

- CI can't run a full `dbt build` on data yet.
- Fixtures must be carefully redacted before they are committed.

## Alternatives considered

- Build the synthetic set first: guesses at receipt formats we haven't seen.
