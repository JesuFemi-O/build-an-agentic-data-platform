# Warehouse

## What lives here

SQL that sets up MotherDuck access: databases, shares and grants. It is role-based access control (RBAC) as code, so a pull request reviews every change.

## How it is organised

One SQL file per concern. The runner executes them in file-name order:

| File | What it does |
| --- | --- |
| `01_databases.sql` | Creates the `raw`, `analytics` and `marts` databases. `svc_pipeline` owns all three ([ADR 0010](../docs/decisions/warehouse/0010-raw-and-analytics-databases.md), ADR 0034). |
| `02_marts_share.sql` | Creates `marts_share`, a restricted share of the whole `marts` database. |
| `03_grants.sql` | Grants read on `marts_share` to the user `svc_reader` ([ADR 0011](../docs/decisions/access/0011-least-privilege-service-accounts-and-shares.md)). |

dbt writes only the marts models to `marts`, so the share needs no include pattern. Include patterns need a Business plan ([table-level security](https://motherduck.com/docs/key-tasks/sharing-data/table-level-security/)).

The `create ... if not exists` statements can run again with no change. A repeated `grant` is not yet confirmed: the MotherDuck docs do not say that it is a no-op. The first prod run will show it. The share uses `update automatic`, so each `dbt build` reaches readers, typically within 5 minutes.

To grant to a role on a paid plan, change `to user svc_reader` to `to role <role name>` in `03_grants.sql`.

## How to run

Only a human runs these commands, against prod. They read the tokens from the shell and never print a token or a share URL.

```bash
uv run python -m ingestion.warehouse apply                  # every file, as svc_pipeline
uv run python -m ingestion.warehouse apply --only databases  # one file
uv run python -m ingestion.warehouse check                  # as svc_reader
```

- `apply` connects with `MOTHERDUCK_TOKEN`, the read/write token of `svc_pipeline`.
- `check` connects with `MOTHERDUCK_READ_SCALING_TOKEN`, the read scaling token of `svc_reader`. It attaches the share as `marts` if needed. It prints the row count of each marts table. It fails if the reader can see `raw` or `analytics`, or if the share holds a table that is not a marts model (`fct_`, `dim_` or `mart_` in `main`). It also fails if the reader has any share other than `marts_share`, or if `marts_share` does not come from the `marts` database. MotherDuck's public `sample_data` share is allowed. The account's default database, for example `my_db`, is allowed while it holds no tables.

A read scaling token cannot attach a database. The first attach of the share needs a read/write token of `svc_reader`, once. Impersonate `svc_reader` in the MotherDuck UI, or use a short-lived read/write token, and run `ATTACH '<share url>' AS marts`. Get the URL from `FROM md_information_schema.shared_with_me`.

Tests replace the DuckDB connection, so CI never connects to MotherDuck.

## First prod run

The `make prod-*` targets load the tokens from `.env.prod`, a gitignored file in the repo root. They never read `.env`. They set the `raw_prod` database to `raw`. dbt `--target prod` builds `analytics` and reads `raw` (`transform/profiles.yml`).

1. In MotherDuck, create the service accounts `svc_pipeline` and `svc_reader`.
2. Create a read/write token for `svc_pipeline` and a read scaling token for `svc_reader`.
3. Put them in `.env.prod` as `MOTHERDUCK_TOKEN` and `MOTHERDUCK_READ_SCALING_TOKEN`. Copy the variable names from `.env.prod.example`. The inbox passwords stay where they are in dev, in `.dlt/secrets.toml`.
4. Run `make prod`. It runs these targets in order:
   - `prod-databases`: creates `raw` and `analytics`. dlt and dbt do not create them.
   - `prod-ingest`: `adp run` for `inbox` (every profile), `receipts` and `fx_rates`, with `--dest raw_prod`.
   - `prod-build`: `dbt build --target prod`.
   - `prod-warehouse`: `apply`. It creates the share and the grant.
   - `prod-check`: `check`.
5. If `prod-check` cannot attach the share, attach it once as `svc_reader` (see above). Then run `make prod-check` again.

Later runs use `make prod` too. Every step can run again. A failed step stops the run. Fix it, then run that target and the targets after it.

## MotherDuck docs

- [CREATE DATABASE](https://motherduck.com/docs/sql-reference/motherduck-sql-reference/create-database/)
- [CREATE SHARE](https://motherduck.com/docs/sql-reference/motherduck-sql-reference/create-share/)
- [GRANT READ ON SHARE](https://motherduck.com/docs/sql-reference/motherduck-sql-reference/grant-access/)
- [ATTACH a share](https://motherduck.com/docs/sql-reference/motherduck-sql-reference/attach/) and [read scaling](https://motherduck.com/docs/key-tasks/authenticating-and-connecting-to-motherduck/read-scaling/)

## Where to start

Read section 8 of [the plan](../docs/00-plan.md#8-access-control-rbac). Then read ADR 0011.
