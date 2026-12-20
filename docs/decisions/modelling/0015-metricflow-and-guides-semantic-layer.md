---
id: "0015"
title: MetricFlow and MotherDuck Guides for the semantic layer
status: accepted
date: 2026-12-20
domain: modelling
supersedes: null
plan_ref: D12
---

# 0015. MetricFlow and MotherDuck Guides for the semantic layer

## Context

MotherDuck has no built-in semantic layer. Agents and dashboards must agree on metric definitions (C16, later).

## Decision

When we reach C16: define metrics with open-source dbt MetricFlow next to our dbt models (needs a time spine and `DBT_TARGET`), and write MotherDuck Guides as context for agents and Dives. Boring Semantic Layer (Ibis, optional MCP server) is a phase 2 option for agents querying governed metrics.

## Consequences

- Metrics live in the same repo and review flow as models.
- Not part of the first build.

## Alternatives considered

- Cube, Rill, Malloy, Wren: more servers to run, and none works with Dives.
