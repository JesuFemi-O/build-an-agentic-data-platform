---
id: "0002"
title: Coding conventions
status: accepted
date: 2026-12-20
domain: platform
supersedes: null
plan_ref: D11
---

# 0002. Coding conventions

## Context

Agents and humans both write code here. Agents copy the patterns they see, so inconsistent code multiplies.

## Decision

We follow the conventions in `AGENTS.md` (also read by Claude via `CLAUDE.md`). In short: Python 3.12 with uv, ruff, pytest, type hints on public functions; `config.toml` committed, secrets never; parsers are pure functions with fixture tests; dbt models named `stg_`, `int_`, `fct_`, `dim_`, `mart_`, each with a description, grain and key tests; sqlfluff (DuckDB dialect); Conventional Commits, short branches, squash merge, green CI.

## Consequences

- One place (`AGENTS.md`) is the source of truth; this ADR records that we agreed to it.
- Changing a convention means updating `AGENTS.md` and writing a superseding ADR.

## Alternatives considered

- No written conventions: fastest to start, messiest by milestone three.
