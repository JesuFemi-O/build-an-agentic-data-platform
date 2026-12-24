---
id: "0034"
title: Write the marts to their own database, and share all of it
status: accepted
date: 2026-12-24
domain: warehouse
supersedes: ["0010", "0011"]  # only the `marts` schema in 0010 and the share pattern in 0011
plan_ref: M4
---

# 0034. Write the marts to their own database, and share all of it

## Context

ADR 0010 puts `staging`, `intermediate` and `marts` in one database, `analytics`. ADR 0011 shares only `marts` with `INCLUDE_PATTERN 'marts.*'`. The MotherDuck docs say that table-level security (`INCLUDE_PATTERN`) is on Business and Enterprise plans only ([CREATE SHARE][1], [Table-level security][2]). The project targets the free Lite plan. A share comes from one database and, with no pattern, exposes all of it. Staging and intermediate hold PII (ADR 0012), so a share of `analytics` is not safe.

## Decision

- A third database, `marts`, holds every model in `transform/models/marts/`. `dbt_project.yml` sets `+database: marts` and no custom schema, so the models land in `marts.main`.
- Staging, intermediate and seeds stay in `analytics`.
- `transform/profiles.yml` attaches `marts` in both targets: `md:marts` in prod, and `data/marts.duckdb` (variable `ADP_MARTS_DB`) in dev and CI. dbt-duckdb writes a model to an attached database through the `database` config ([dbt-duckdb README][3], [MotherDuck dbt docs][4]).
- `svc_pipeline` creates and owns `marts` in `warehouse/01_databases.sql`.
- The share is `create share marts_share from marts (access restricted, ...)`, with no pattern. The grant to `svc_reader` does not change.
- Readers use full names, `marts.main.<model>`. DuckDB rejects a short name when a catalog and a schema have the same name ([DuckDB ATTACH][5]).

This supersedes the `marts` schema in ADR 0010 and the share statement in ADR 0011. The rest of both ADRs stays.

## Consequences

- The share boundary is a database boundary. A wrong pattern cannot leak a staging model.
- Access works on the Lite plan. The marts move and are not copied, so storage and compute stay the same.
- The Makefile, CI and the `duckdb-dev` MCP server get a third file path.
- Old `analytics.marts` tables stay until we drop that schema once, in dev and prod.
- Whole-database shares also work on DuckLake databases, so C17 stays open.

## Alternatives considered

- Stay on a Business free trial: the trial ends, and the platform must stay free.
- Share all of `analytics`: it exposes PII from staging and intermediate.
- Secure views: also Business and Enterprise only.
- Keep dev marts in `analytics` with a target-aware `generate_database_name` macro: one file less, but dev and prod names differ, against ADR 0004.

[1]: https://motherduck.com/docs/sql-reference/motherduck-sql-reference/create-share/
[2]: https://motherduck.com/docs/key-tasks/sharing-data/table-level-security/
[3]: https://github.com/duckdb/dbt-duckdb#attaching-additional-databases
[4]: https://motherduck.com/docs/integrations/transformation/dbt/
[5]: https://duckdb.org/docs/stable/sql/statements/attach
