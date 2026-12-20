---
id: "0014"
title: NGN as the reporting currency
status: accepted
date: 2026-12-20
domain: modelling
supersedes: null
plan_ref: D8
---

# 0014. NGN as the reporting currency

## Context

Most receipts are in NGN, with some Uber trips in GBP, MXN and CAD. Some foreign trips may have been charged in NGN.

## Decision

Every order keeps its original `amount` and `currency`. Parsers record the currency the receipt shows (and both amounts when a receipt shows a local fare and a charged amount). An intermediate model converts non-NGN amounts to NGN at the rate on the order date, from a dated `fx_rates` table that records its source.

## Consequences

- Old orders use historic rates, which matters for NGN.
- We still need a free FX source that covers NGN (to check in M2); a hand-loaded dbt seed is the fallback.

## Alternatives considered

- GBP or USD reporting: too few orders in those currencies to be the natural unit.
