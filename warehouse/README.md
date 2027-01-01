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
- If `ADP_OWNER_USER` is set, `apply` also grants `marts_share` to that MotherDuck user, so the org owner can read the marts in the UI. The username stays out of the repo. Put it in `~/.config/adp/prod.env` next to the token. The owner then attaches the share once, as `svc_reader` does (below).
- `check` connects with `MOTHERDUCK_READ_SCALING_TOKEN`, the token of `svc_reader`. On the free plan it is a read/write token, because the plan has no read scaling (#176). The grants keep `svc_reader` to `marts_share`. It attaches the share as `marts` if needed. It prints the row count of each marts table. It fails if the reader can see `raw` or `analytics`, or if the share holds a table that is not a marts model (`fct_`, `dim_` or `mart_` in `main`). It also fails if the reader has any share other than `marts_share`, or if the URL of `marts_share` does not start with `md:_share/marts_share/`. MotherDuck's public `sample_data` share is allowed. The account's default database, for example `my_db`, is allowed while it holds no tables. MotherDuck's own `md_information_schema` is allowed.

A read/write reader token attaches the share itself. A read scaling token cannot attach a database. Then the first attach needs a read/write token of `svc_reader`, once. Impersonate `svc_reader` in the MotherDuck UI, or use a short-lived read/write token, and run `ATTACH '<share url>' AS marts`. Get the URL from `FROM md_information_schema.shared_with_me`.

Tests replace the DuckDB connection, so CI never connects to MotherDuck.

## First prod run

The `make prod-*` targets read the tokens from the environment only. They never load a file, so the tokens stay outside the repo. Each target stops with a short message if its token is not set. The targets set the `raw_prod` database to `raw`. dbt `--target prod` reads `raw` and builds `analytics` and `marts` (`transform/profiles.yml`).

1. In MotherDuck, create the service accounts `svc_pipeline` and `svc_reader`.
2. Create a read/write token for `svc_pipeline` and a read/write token for `svc_reader`.
3. Keep each token in its own file outside the repo. Give only your user access to them (`chmod 600`):
   - `~/.config/adp/prod.env` holds `MOTHERDUCK_TOKEN=...`, the write token.
   - `~/.config/adp/reader.env` holds `MOTHERDUCK_READ_SCALING_TOKEN=...`, the reader token.
4. The inbox passwords stay where they are in dev, in `.dlt/secrets.toml`.
5. In your own shell, run:

   ```bash
   set -a; . ~/.config/adp/prod.env; . ~/.config/adp/reader.env; set +a; make prod
   ```

   `make prod` runs these targets in order:
   - `prod-tokens`: stops the run if `MOTHERDUCK_TOKEN` or `MOTHERDUCK_READ_SCALING_TOKEN` is empty.
   - `prod-databases`: creates `raw`, `analytics` and `marts`. dlt and dbt do not create them.
   - `prod-ingest`: `adp run` for `inbox` (every profile), `receipts` and `fx_rates`, with `--dest raw_prod`.
   - `prod-build`: `dbt build --target prod`.
   - `prod-warehouse`: `apply`. It creates the share and the grant.
   - `prod-check`: `check`.
6. If `prod-check` cannot attach the share, attach it once as `svc_reader` (see above). Then run `make prod-check` again. The check needs the reader token only:

   ```bash
   set -a; . ~/.config/adp/reader.env; set +a; make prod-check
   ```

7. If `check` says there is no grant, or the counts are old, wait a few minutes and run `make prod-check` again. Automatic share updates can be a few minutes behind.

Later runs use the same command. Every step is written to run again, but a repeated `grant` is not yet confirmed. A failed step stops the run. Fix it, then run that target and the targets after it.

## Daily refresh

`.github/workflows/refresh.yml` runs the `make prod` targets every day at 05:00 UTC (06:00 in Lagos). It runs on `main` only, in the GitHub Environment `motherduck-schedule`.

The runner starts with no dlt state. dlt restores each pipeline's state, with the inbox and FX cursors, from the `_dlt_pipeline_state` table in MotherDuck. A new run continues from the last run.

### One-time set-up

1. In the repo settings, open **Environments** and create `motherduck-schedule`.
2. Under **Deployment branches and tags**, pick **Selected branches** and add `main`.
3. Add no required reviewer, so the daily run does not wait.
4. In Gmail, create an app password for each inbox. Google shows it under **Security, App passwords**. It needs 2-step verification.
5. Add these environment secrets:

| Secret | Value |
| --- | --- |
| `MOTHERDUCK_TOKEN` | The read/write token of `svc_pipeline` |
| `MOTHERDUCK_READ_SCALING_TOKEN` | The token of `svc_reader`. Only the last step gets it |
| `ADP_OWNER_USER` | Your MotherDuck username |
| `SOURCES__INBOX__PERSONAL__EMAIL_ACCOUNT` | The Gmail address of the `personal` inbox |
| `SOURCES__INBOX__PERSONAL__PASSWORD` | Its app password |
| `SOURCES__INBOX__SECONDARY__EMAIL_ACCOUNT` | The Gmail address of the `secondary` inbox |
| `SOURCES__INBOX__SECONDARY__PASSWORD` | Its app password |

`.dlt/config.toml` has `profiles = ["personal", "secondary"]`, so the daily refresh reads both inboxes and needs all four inbox secrets. To read one inbox only, remove its name from `profiles`.

### Why this environment has no reviewer

`motherduck-production` needs an approval, because a PR can change the Dives workflow. This environment needs none:

- It accepts `main` only, so only merged code gets the secrets.
- A human merges every PR (ADR 0025).
- `.claude/settings.json` denies agents `gh workflow run`, `gh run rerun` and deploy approvals (ADR 0033).

The remaining risk: a login with admin rights can push to `main` past the branch rules. The next run then uses the `svc_pipeline` token with that code. Dives deploys share the same token, see #163.

### Run it by hand

Open the **Actions** tab, pick **refresh**, then **Run workflow** on `main`. A run from another branch skips the job.

### Public logs

The repo is public, so the logs are public. Each `make` step runs through `ingestion/public_log.py`. It prints lines that match a known format of names, counts and dates. It hides other lines, and error details, and prints the count of hidden lines. The workflow uploads no artifacts. dbt does not store failing rows, because no model or test sets `store_failures`.

If a step fails, read the error in private:

- `uv run adp runs --dest raw_prod` shows the ledger rows with the full error.
- Run the failed `make` target in your own shell.

## MotherDuck docs

- [CREATE DATABASE](https://motherduck.com/docs/sql-reference/motherduck-sql-reference/create-database/)
- [CREATE SHARE](https://motherduck.com/docs/sql-reference/motherduck-sql-reference/create-share/)
- [GRANT READ ON SHARE](https://motherduck.com/docs/sql-reference/motherduck-sql-reference/grant-access/)
- [ATTACH a share](https://motherduck.com/docs/sql-reference/motherduck-sql-reference/attach/) and [read scaling](https://motherduck.com/docs/key-tasks/authenticating-and-connecting-to-motherduck/read-scaling/)

## Where to start

Read section 8 of [the plan](../docs/00-plan.md#8-access-control-rbac). Then read ADR 0011.
