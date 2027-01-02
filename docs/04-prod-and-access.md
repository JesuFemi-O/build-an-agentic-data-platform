# M4: Production and access

Milestone M4 moves the platform from your laptop to MotherDuck, a hosted DuckDB service. The copy that readers depend on is **production**, or **prod**. Your laptop copy is **dev**. In prod, several programs and people reach the same data, so M4 decides who can see what.

Before you start, finish [the M3 note](03-modelling-with-dbt.md). You need Python and SQL. You do not need to know MotherDuck.

**Not yet run for real.** Nobody has run the prod steps in this note against MotherDuck yet. The code, tests and MotherDuck docs support them. We mark the open points with **we will confirm on the first run**.

The note has these sections:

1. **The problem** says what can go wrong.
2. **RBAC and least privilege** gives the two rules.
3. **Accounts and tokens** names who connects, and with what.
4. **Shares** explains how one account reads another account's data.
5. **Why `marts` is its own database** follows from the free plan.
6. **The warehouse SQL** shows the access rules as code.
7. **Keeping agents out** protects the write token.
8. **The first prod run** lists the steps.
9. **The check** proves what the reader can see.
10. **How to defend each decision** answers the likely questions.

## 1. The problem

The `raw` database holds whole emails, with names and addresses. A dashboard or an **agent** (an AI program that runs tools for you) needs totals, not emails.

On your laptop, whoever can open a DuckDB file can read and change all of it. A file has no users. Access control is a property of a server, not of SQL. MotherDuck is a server, so here we can set real limits.

A promise is not a limit. "The agent should not read `raw`" fails on the first mistake. We want a setup where the agent's login cannot read `raw` at all.

## 2. RBAC and least privilege

**RBAC** (role-based access control) means that you give permissions to a role. You then give the role to an identity, which is a person or a program. To change who does a job, you move the role, not each permission.

**Least privilege** means that each identity gets only what its job needs. A dashboard reads, so it gets no write access. It shows marts, so it gets no raw emails.

Least privilege also limits damage. If a read-only login leaks, nobody can change your data with it.

The free plan has no custom roles. We therefore grant access to a user directly. The rule stays the same. [ADR 0011](decisions/access/0011-least-privilege-service-accounts-and-shares.md) records the choice.

## 3. Accounts and tokens

A **service account** is a user for a program, not a person. We use two, which is what the free plan allows.

| Account | Used by | Can do |
| --- | --- | --- |
| `svc_pipeline` | dlt and dbt | Own and write `raw`, `analytics` and `marts` |
| `svc_reader` | Dives (MotherDuck dashboards), agents, apps | Read `marts` |

A **token** is a secret string that logs a program in. MotherDuck has two kinds: read/write, and **read scaling** (read-only, on separate compute). The free plan has only read/write tokens. So both accounts use one, and the reader variable keeps its old name (#176).

| Token | Variable | Account | Use |
| --- | --- | --- | --- |
| Read/write | `MOTHERDUCK_TOKEN` | `svc_pipeline` | Load and build |
| Read/write | `MOTHERDUCK_READ_SCALING_TOKEN` | `svc_reader` | Read `marts_share` only |

A token reaches everything that its account can reach. The real boundary is therefore the account. A read-only token for `svc_pipeline` would still show `raw`. The token of `svc_reader` can write, but `svc_reader` owns no data of ours and gets only the read-only marts share.

## 4. Shares

Only the owner of a database can write to it. MotherDuck has no statement that grants a user access to a database. To let another account read, the owner creates a **share**: a read-only view of one database, which others can attach.

Three steps give `svc_reader` access:

1. `svc_pipeline` creates a **restricted** share. Restricted means that only named users can use it.
2. `svc_pipeline` runs a **grant**, which gives `svc_reader` read access to the share.
3. `svc_reader` **attaches** the share, which makes it appear as a database named `marts`.

The other access settings are wider. `organization` opens a share to everyone in your organisation. `unrestricted` opens it to anyone who has the link.

## 5. Why `marts` is its own database

The plan first put all dbt layers in one database, `analytics` ([ADR 0010](decisions/warehouse/0010-raw-and-analytics-databases.md)). The share would then pick out the `marts` schema with `include_pattern`, a filter on a share.

MotherDuck offers that filter on Business and Enterprise plans only ([table-level security](https://motherduck.com/docs/key-tasks/sharing-data/table-level-security/)). This project uses the free plan. A share without the filter exposes the whole database. A share of `analytics` would then expose staging and intermediate, which still hold keys and details that readers must not see.

So dbt now writes the marts to a third database, `marts`. [ADR 0034](decisions/warehouse/0034-marts-database.md) records this. The database is now the access boundary. A wrong filter cannot leak a staging model, because no filter exists.

```mermaid
flowchart LR
  raw[(raw)] -->|dbt| analytics[(analytics: staging, intermediate)]
  analytics -->|dbt| marts[(marts)]
  marts --> share[marts_share]
  share --> reader[svc_reader]
```

One line in `transform/dbt_project.yml` moves the models:

```yaml
    marts:
      +database: marts
      +materialized: table
```

DuckDB names a table as `database.schema.table`. The marts have no custom schema, so they land in `main`, the default schema. Write the full name, such as `marts.main.fct_orders`.

You can see the split with no real data. `make dbt-check` builds every model on an empty `raw`. Its database files then hold these schemas and relations (tables and views):

```bash
make dbt-check
for d in analytics marts; do
  echo "-- $d"
  uv run python -c "import duckdb; duckdb.connect('transform/target/ci/$d.duckdb', read_only=True).sql('select schema_name, count(*) as relations from (select schema_name from duckdb_tables() union all select schema_name from duckdb_views() where not internal) group by 1 order by 1').show()"
done
```

```text
-- analytics
┌──────────────┬───────────┐
│ schema_name  │ relations │
│   varchar    │   int64   │
├──────────────┼───────────┤
│ intermediate │         4 │
│ seeds        │         1 │
│ staging      │         6 │
└──────────────┴───────────┘

-- marts
┌─────────────┬───────────┐
│ schema_name │ relations │
│   varchar   │   int64   │
├─────────────┼───────────┤
│ main        │         7 │
└─────────────┴───────────┘
```

## 6. The warehouse SQL

The access rules are SQL files in `warehouse/`, so a pull request reviews each change.

`01_databases.sql` creates the three databases. dlt and dbt do not create MotherDuck databases, so this file runs first:

```sql
create database if not exists raw;

create database if not exists analytics;

create database if not exists marts;
```

`02_marts_share.sql` creates the share:

```sql
create share if not exists marts_share from marts (
    access restricted,
    visibility discoverable,
    update automatic
);
```

- `access restricted` limits the share to granted users.
- `visibility discoverable` lets a granted user find the share URL.
- `update automatic` publishes changes to the share by itself.

`03_grants.sql` holds the grant:

```sql
grant read on share marts_share to user svc_reader;
```

On a paid plan with roles, you change `user svc_reader` to `role <role name>`.

### After `dbt build`

You do not publish the share by hand. Because of `update automatic`, a new `dbt build` reaches readers, typically within 5 minutes according to the MotherDuck docs. A reader can therefore see old numbers for a short time. **We will confirm the lag on the first run.**

### Running it twice

You can run setup again. `if not exists` skips what already exists, and it keeps the share URL. The MotherDuck docs do not say what a repeated `grant` does. **We will confirm on the first run** that it changes nothing and raises no error.

`if not exists` has one catch. If you edit the share's options, a second run keeps the old share. You must drop the share and create it again, which can change its URL.

## 7. Keeping agents out

The write token can change everything. An agent that helps you write code must never hold it. [ADR 0033](decisions/access/0033-agents-cannot-reach-prod.md) records this.

A program started from your shell inherits the shell's **environment variables**, the named values that the shell holds. An agent can also read the files in the repo folder. So the control has two layers.

**First layer: the token is not there.**

- Keep the write token outside the repo folder, for example in `~/.config/adp/prod.env`.
- Keep the reader token in another file, `~/.config/adp/reader.env`.
- Never put it in `.env` or any other repo file. If it is in `.env`, `adp` skips it and logs a warning.
- Export it only in a shell that does not start an agent.

A file outside the repo only stops an agent from reading it with the repo. A script that an agent runs can still read `~/.config/adp/prod.env`. A password manager is stronger, because no file holds the token. A **sandbox**, which limits what a program can open, also closes this gap.

**Second layer: deny rules.** `.claude/settings.json` tells the coding agent to refuse commands that look like prod, such as `--target prod`. A rule matches text, so a script can get past it. Treat the rules as a catch for mistakes, not a wall.

The rules also deny `make prod`, each `make prod-*` target and `ingestion.warehouse apply`, the command that writes shares and grants.

The reader token may go to an agent's tools. It belongs to `svc_reader`, which gets the marts share and nothing else from us. `scripts/mcp-reader.sh` starts the `motherduck-reader` MCP server with the token from `reader.env`. The token is not in the agent's shell. The script refuses to start if `MOTHERDUCK_TOKEN` is set, or if its file is a prod file. Never load `prod.env` in a shell that starts an agent.

## 8. The first prod run

Only a human runs these steps. They write to real MotherDuck databases.

1. In MotherDuck, create the service accounts `svc_pipeline` and `svc_reader`.
2. Create a read/write token for `svc_pipeline` and a read/write token for `svc_reader`.
3. Put `MOTHERDUCK_TOKEN=...` in `~/.config/adp/prod.env`. Put `MOTHERDUCK_READ_SCALING_TOKEN=...` in `~/.config/adp/reader.env`. Run `chmod 600` on both files, so only your user can read them.
4. Keep the inbox passwords where you set them for dev.
5. Open your own terminal, with no agent in it.

To see the steps before you run them, ask `make` for a **dry run**. The `-n` flag prints the commands and runs none:

```bash
make -n prod
```

The output is long, so we cut the token guards at the start of each line to `...`:

```text
... true
... uv run python -m ingestion.warehouse apply --only databases
... DESTINATION__RAW_PROD__CREDENTIALS__DATABASE=raw uv run adp run inbox --profile all --dest raw_prod
... DESTINATION__RAW_PROD__CREDENTIALS__DATABASE=raw uv run adp run receipts --dest raw_prod
... DESTINATION__RAW_PROD__CREDENTIALS__DATABASE=raw uv run adp run fx_rates --dest raw_prod
DBT_PROJECT_DIR=transform DBT_PROFILES_DIR=transform uv run dbt deps
... DBT_PROJECT_DIR=transform DBT_PROFILES_DIR=transform uv run dbt build --target prod
... uv run python -m ingestion.warehouse apply
... uv run python -m ingestion.warehouse check
```

Then run the real command:

```bash
set -a; . ~/.config/adp/prod.env; . ~/.config/adp/reader.env; set +a; make prod
```

`set -a` tells the shell to export every variable that it sets next. Each `.` command reads one file. `set +a` stops the automatic export. `make` then reads the tokens from the environment and never loads a file itself. Close the terminal when you finish, so the tokens go away.

`make prod` runs six targets in order, and stops at the first failure:

| Target | What it does | Token |
| --- | --- | --- |
| `prod-tokens` | Stops if either token is empty, before any step connects | both |
| `prod-databases` | Creates the three databases | read/write |
| `prod-ingest` | Loads `inbox`, `receipts` and `fx_rates` into `raw` | read/write |
| `prod-build` | Runs `dbt build --target prod` | read/write |
| `prod-warehouse` | Creates the share and the grant | read/write |
| `prod-check` | Reads the share as `svc_reader` | reader (read/write) |

dbt runs as `svc_pipeline`, which owns `raw`. The grants do not stop dbt from writing `raw`. Only the project's models decide where dbt writes.

### Attach the share once

A read scaling token cannot attach a database. The reader token on the free plan is read/write, so `prod-check` attaches `marts_share` itself. The steps below are for a read scaling token.

Attach it once as `svc_reader`. Impersonate `svc_reader` in the MotherDuck UI, or create a short-lived read/write token for it. Then find the URL:

```sql
from md_information_schema.shared_with_me;
```

Attach the share with that URL:

```sql
attach '<share url>' as marts;
```

Keep the URL private. Delete the short-lived token if you made one. Then run the check again. It needs the reader token only:

```bash
set -a; . ~/.config/adp/reader.env; set +a; make prod-check
```

If it says that there is no grant, or the counts look old, wait a few minutes and run it again. Share updates can be behind.

## 9. The check

A grant that looks right can still be wrong. `make prod-check` logs in as `svc_reader` and checks the result. It first removes the write token from its own environment, so it cannot use it by mistake.

It fails in these cases:

- The reader has no grant on `marts_share`, or that share does not come from the `marts` database.
- The reader has another share. MotherDuck's public `sample_data` share is allowed.
- The reader can see a database named `raw` or `analytics`.
- The reader can see another database that holds tables or views. An empty default database, such as `my_db`, is allowed.
- `marts` is still attached from an old share URL.
- The share holds a table outside `marts.main`, or without the prefix `fct_`, `dim_` or `mart_`.
- The share holds no tables.

This is the heart of it, in `ingestion/warehouse.py`:

```python
seen = sorted(set(PRIVATE_DATABASES) & attached)
if seen:
    raise CheckFailed(f"the reader can see the databases {seen}")
```

On success, it prints a row count for each mart and a final line that starts with `ok:`. It prints no row values.

The check has a limit. It looks at `svc_reader` only, and only when you run it. Run it again after any change to shares or grants.

The tests run the same checks with no network. They replace the MotherDuck connection with a fake:

```bash
uv run pytest tests/test_warehouse.py tests/test_prod_targets.py
```

The last line of the output was:

```text
============================== 32 passed in 0.69s ==============================
```

## 10. How to defend each decision

**Why two accounts, not one token for everything?** One token would give a dashboard the power to delete `raw`.

**Why not roles?** Custom roles need a paid plan. The grant changes in one line when you have them.

**Why a third database, not a filter?** The free plan has no filter. A database boundary is also easier to check.

**Why not secure views?** They need a paid plan too.

**Why is the write token outside the repo?** An agent can read repo files. A deny rule only matches text.

**Why does a human run prod?** A mistake there reaches real data and real readers.

**What can still be wrong?** A person can grant another share by hand, and you only learn this at the next check. A shell with the write token can start an agent. A script that an agent runs can read a token file. Nothing in this note has run against MotherDuck yet.

## What you learned

- Least privilege gives each program only what its job needs, and RBAC grants it through roles.
- On MotherDuck, a token reaches all that its account can reach, and shares are how another account reads data.
- The free plan cannot filter a share, so the `marts` database is the access boundary.
- An agent never holds the write token. Deny rules are only a second layer.
- A check that logs in as the reader looks at the result, not the intention.

## Try it yourself

1. Run `make -n prod`. For each line, say which token it needs and what a leak of that token would allow.
2. Open `tests/test_warehouse.py`. Find `test_check_fails_when_the_share_holds_a_non_marts_table`. Change `stg_inbox__emails` to a name that starts with `dim_`. Predict the result, run the test, then undo your change.
3. Write the grant for a role named `analyst` instead of the user `svc_reader`. Do not run it. Say which plan it needs.
