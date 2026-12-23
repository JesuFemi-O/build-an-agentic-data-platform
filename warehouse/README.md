# Warehouse

## What lives here

SQL that sets up MotherDuck access: databases, shares and grants. It is role-based access control (RBAC) as code, so a pull request reviews every change.

## How it is organised

One SQL file per concern. The runner executes them in file-name order:

| File | What it does |
| --- | --- |
| `01_databases.sql` | Creates the `raw` and `analytics` databases. `svc_pipeline` owns both ([ADR 0010](../docs/decisions/warehouse/0010-raw-and-analytics-databases.md)). |
| `02_marts_share.sql` | Creates `marts_share` from `analytics`. It is restricted and exposes only `marts.*`. |
| `03_grants.sql` | Grants read on `marts_share` to the user `svc_reader` ([ADR 0011](../docs/decisions/access/0011-least-privilege-service-accounts-and-shares.md)). |

Every statement can run again with no change: `create ... if not exists`, `alter share ... set`, and `grant`. The share uses `update automatic`, so each `dbt build` reaches readers, typically within 5 minutes. The include pattern must match a schema that exists. Run `02_marts_share.sql` after the first `dbt build --target prod`.

To grant to a role on a paid plan, change `to user svc_reader` to `to role <role name>` in `03_grants.sql`.

## How to run

Only a human runs these commands, against prod. They read the tokens from the shell and never print a token or a share URL.

```bash
uv run python -m ingestion.warehouse apply                  # every file, as svc_pipeline
uv run python -m ingestion.warehouse apply --only databases  # one file
uv run python -m ingestion.warehouse check                  # as svc_reader
```

- `apply` connects with `MOTHERDUCK_TOKEN`, the read/write token of `svc_pipeline`.
- `check` connects with `MOTHERDUCK_READ_SCALING_TOKEN`, the read scaling token of `svc_reader`. It attaches the share as `analytics` if needed. It prints the row count of each `marts` table. It fails if the reader can see `raw` or a schema other than `marts`.

A read scaling token cannot attach a database. The first attach of the share needs a read/write token of `svc_reader`, once. Impersonate `svc_reader` in the MotherDuck UI, or use a short-lived read/write token, and run `ATTACH '<share url>' AS analytics`. Get the URL from `FROM md_information_schema.shared_with_me`.

Tests replace the DuckDB connection, so CI never connects to MotherDuck.

## MotherDuck docs

- [CREATE DATABASE](https://motherduck.com/docs/sql-reference/motherduck-sql-reference/create-database/)
- [CREATE SHARE](https://motherduck.com/docs/sql-reference/motherduck-sql-reference/create-share/) and [ALTER SHARE](https://motherduck.com/docs/sql-reference/motherduck-sql-reference/alter-share/)
- [GRANT READ ON SHARE](https://motherduck.com/docs/sql-reference/motherduck-sql-reference/grant-access/)
- [ATTACH a share](https://motherduck.com/docs/sql-reference/motherduck-sql-reference/attach/) and [read scaling](https://motherduck.com/docs/key-tasks/authenticating-and-connecting-to-motherduck/read-scaling/)
- [Table-level security](https://motherduck.com/docs/key-tasks/sharing-data/table-level-security/): include patterns need a Business plan or a free trial.

## Where to start

Read section 8 of [the plan](../docs/00-plan.md#8-access-control-rbac). Then read ADR 0011.
