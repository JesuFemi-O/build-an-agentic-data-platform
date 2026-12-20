---
id: "0008"
title: Parse receipts in Python right after extract
status: accepted
date: 2026-12-20
domain: ingestion
supersedes: null
plan_ref: D2
---

# 0008. Parse receipts in Python right after extract

## Context

Totals are easy to pull with SQL, but line items and fees live in messy HTML. Templates change over time.

## Decision

Parsers are pure Python functions (`html -> Receipt`), one per sender template, run as a dlt transformer that writes `raw.parsed_receipts`. Unparseable emails go to a parser failure table instead of being dropped. Every template version gets a fixture test. dbt takes over from `parsed_receipts` for typing and modelling.

## Consequences

- Fixing a parser and re-running never needs a re-download, because raw emails are kept.
- Adding a sender means one parser module and one routing line (C15).

## Alternatives considered

- Regex in dbt: fine for totals, painful for HTML line items.
- LLM extraction: kept as a later experiment (C18).
