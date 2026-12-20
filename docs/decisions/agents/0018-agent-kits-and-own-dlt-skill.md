---
id: "0018"
title: Use open-licensed agent kits and write our own dlt skill
status: accepted
date: 2026-12-20
domain: agents
supersedes: null
plan_ref: D9
---

# 0018. Use open-licensed agent kits and write our own dlt skill

## Context

Coding agents need tool knowledge. dbt's `dbt-agent-skills` and `dbt-mcp` are Apache 2.0, MotherDuck's `agent-skills` and `mcp-server-motherduck` are MIT. dltHub's AI Harness is under the dltHub License, which allows use only with paid dltHub Services and not for pipelines on other runtimes; no open-licensed skills exist for using core dlt.

## Decision

- Commit `.claude/settings.json` enabling the dbt and MotherDuck plugins with pinned refs, and `.mcp.json` with pinned MCP server versions and no secrets (tokens come from environment variables).
- Write our own dlt skill in `.claude/skills/dlt-pipelines/` and point agents at `https://dlthub.com/docs/llms.txt`.
- Keep shared rules in `AGENTS.md`, imported by `CLAUDE.md`.
- Read skill files before upgrading their pinned versions.

## Consequences

- Everyone who clones the repo gets the same agent setup.
- Our dlt skill is ours to maintain, and it doubles as a lesson in writing skills.

## Alternatives considered

- dltHub AI Harness: licence doesn't allow our use.
- No committed setup: every reader configures agents differently.
