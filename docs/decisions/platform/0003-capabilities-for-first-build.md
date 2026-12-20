---
id: "0003"
title: Capabilities for the first build
status: accepted
date: 2026-12-20
domain: platform
supersedes: null
plan_ref: D10
---

# 0003. Capabilities for the first build

## Context

We agreed what the platform must *do* before picking tools or milestones, so scope doesn't creep during the 8 to 12 hour build.

## Decision

Must for the first build: C1 multi-inbox ingestion, C2 incremental loads and backfill, C3 replay without re-ingest, C4 dev and prod environments, C5 tested documented models, C6 data quality that fails loudly, C7 PII stays private, C8 least-privilege access per tool, C9 dashboards as code, C10 agent access through MCP, C11 scheduled runs on free tiers, C12 one-command run, C13 run observability (run ledger), C14 CI on every PR, C15 plug-in pattern for new sources.

Later, in order: C16 metric definitions (semantic layer), C20 agent evals, then C19 usage and cost guardrails (with an observability stack), C21 synthetic public dataset, C17 DuckLake, C18 LLM-assisted parsing.

## Consequences

- Milestones M0 to M6 in `docs/00-plan.md` map to C1 to C15.
- Anything not on the must list waits, even if it's tempting.

## Alternatives considered

- Building the semantic layer and evals in the first pass: valuable, but they only make sense once marts exist.
