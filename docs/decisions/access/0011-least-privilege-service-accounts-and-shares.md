---
id: "0011"
title: Least privilege with two service accounts and restricted shares
status: accepted
date: 2026-12-20
domain: access
supersedes: null
plan_ref: docs/00-plan.md
---

# 0011. Least privilege with two service accounts and restricted shares

## Context

MotherDuck grants data access only through shares, shares are read-only, and only a database's owner can write. Custom roles need a Business plan. The free Lite plan allows two service accounts.

## Decision

- `svc_pipeline` owns `raw` and `analytics`; dlt and dbt run as it with a read/write token. CI and Dive deploys use this token.
- `svc_reader` receives `CREATE SHARE marts_share FROM analytics (INCLUDE_PATTERN 'marts.*', ACCESS RESTRICTED)` via `GRANT READ ON SHARE marts_share TO USER svc_reader`, and uses only read scaling tokens. Dives, MCP, the data app and the video script use it.
- All grants and shares are SQL in `warehouse/`, reviewed in PRs. We write them so switching to `GRANT ... TO ROLE` on a paid plan is one line.
- Locally, DuckDB has no users, so read-only consumers open the files in read-only mode.

## Consequences

- An agent can never see raw email bodies, whatever it is asked.
- Narrowed shares don't work on DuckLake databases; revisit if we adopt C17.

## Alternatives considered

- One shared personal token for everything: simplest, and exactly what not to teach.
