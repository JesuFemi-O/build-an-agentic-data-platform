# M6: Agents and the daily schedule

Milestone M6 does two jobs. An AI agent can answer questions from your marts. The data refreshes each day while your laptop is closed.

Before you start, finish [the M4 note](04-prod-and-access.md). It explains accounts, tokens, shares and grants. [The M5 note](05-dives-as-code.md) explains pull requests (PRs) and GitHub Environments. You need SQL and a little Python.

The M6 code is in two PRs.

| PR | What it adds |
| --- | --- |
| [#172](https://github.com/JesuFemi-O/build-an-agentic-data-platform/pull/172) | Agents read the marts, dev and prod |
| [#171](https://github.com/JesuFemi-O/build-an-agentic-data-platform/pull/171) | The daily refresh in GitHub Actions |

The commands in this note need the code from these PRs.

**Not yet run for real.** No scheduled refresh has run. No agent has answered a question from the prod marts. Section 7 lists what is open.

## 1. Why give an agent its own way in

A dashboard answers the questions that you planned. An agent can answer the next one, such as "what was my top restaurant in 2026?".

An **agent** is an AI program that can use tools to do a task. **MCP** (Model Context Protocol) is a standard plug for those tools. An **MCP server** is a small program that offers tools to an agent, such as "list tables" or "run this SQL".

The risk is in that second tool. An agent writes the SQL itself, and you may not read it first. A request in a prompt, such as "only read the marts", is not a control. The control must sit where the SQL runs.

So the agent gets its own identity with a small scope. It logs in as `svc_reader`, which gets the marts share and nothing else from us ([ADR 0011](decisions/access/0011-least-privilege-service-accounts-and-shares.md)). [ADR 0034](decisions/warehouse/0034-marts-database.md) explains why the marts have their own database.

## 2. Two servers, two sets of data

The file `.mcp.json` lists the MCP servers of this project. Two of them read data.

| Server | Reads | Use it for |
| --- | --- | --- |
| `duckdb-dev` | The dev files on your machine | Building models |
| `motherduck-reader` | The prod `marts` on MotherDuck | Questions about your real orders |

### `duckdb-dev`

This server opens `data/analytics.duckdb` read-only. It then runs two statements on each query connection:

- `ATTACH IF NOT EXISTS` adds `data/marts.duckdb` under the name `marts`, read-only. A second connection does not fail on it.
- `SET enable_external_access = false` stops SQL from reaching other files.

SQL cannot turn that access back on. DuckDB refuses while the database is running. `.mcp.json` also sets `MCP_READ_WRITE` and `MCP_ALLOW_SWITCH_DATABASES` to `false`, so a value in your shell cannot turn them on.

So the same name, `marts.main.<table>`, works in dev and prod. Run `make dbt-build` first, because it creates `data/marts.duckdb`. Without that file, queries fail.

Note that `duckdb-dev` can also read the other dev models in `analytics`. The marts-only rule applies to `motherduck-reader`.

### `motherduck-reader`

This server needs the token of `svc_reader`. The MotherDuck free plan has no read scaling, so it is a read/write token (#176). The variable keeps its old name, `MOTHERDUCK_READ_SCALING_TOKEN`. A short script, `scripts/mcp-reader.sh`, starts the server and hands it that token. Such a script is a **launcher**.

Put the token in the reader file, outside the repo, and let only your user read it:

```bash
chmod 600 ~/.config/adp/reader.env
```

The file holds one line, `MOTHERDUCK_READ_SCALING_TOKEN=...`. Do not paste the token into a chat. You also need to [attach the share once](04-prod-and-access.md#attach-the-share-once) as `svc_reader`, if `make prod-check` has not attached it yet. Then restart Claude Code.

`/mcp` can show the server as connected before it uses the token. To check the token, ask the agent to run `select 1` through `motherduck-reader`.

The launcher refuses to start in these cases:

- `MOTHERDUCK_TOKEN`, the write token, is set in the shell. The check ignores upper and lower case.
- The token file has `prod` in its name, in any case, or links to such a file.
- The token file sets `MOTHERDUCK_TOKEN`.
- It finds no reader token.

The server that the launcher starts gets a clean environment. It keeps basic values, such as `HOME` and `PATH`, and the reader token. So an `MCP_*` setting in your shell does not reach it.

This is the last case. The token file points at a path that does not exist. The folder is shortened to `...`.

```bash
env -u MOTHERDUCK_READ_SCALING_TOKEN ADP_READER_ENV=.../missing.env sh scripts/mcp-reader.sh
```

```text
mcp-reader: set MOTHERDUCK_READ_SCALING_TOKEN, or put it in .../missing.env.
```

The launcher does not print the token, and `.mcp.json` does not hold it. This is not a wall against all code. A script that an agent runs can still read a file that your user can read. So the token in this file must reach only the marts. The launcher starts the server with `--read-write`, because the pinned 1.1.1 refuses a read/write token in read-only mode. Grants, not the token type, keep the agent to the marts. `svc_reader` gets only `marts_share`, and a share is read-only. It can write only to databases that it owns. A later `make prod-check` fails if one of them still holds data ([ADR 0033](decisions/access/0033-agents-cannot-reach-prod.md)).

The tests run the launcher with fake tokens and a fake server:

```bash
uv run pytest tests/test_mcp_reader.py -q
```

The last line of the output was:

```text
18 passed in 2.35s
```

## 3. Ask a question

Open Claude Code and ask:

> What was my top restaurant in 2026? Use the `motherduck-reader` server.

The agent chooses its own SQL, so yours may differ. This query answers the question from `mart_wrapped`, a mart with one row per year, metric and rank:

```sql
select
    detail as merchant,
    metric_value as orders,
from marts.main.mart_wrapped
where year = 2026
    and metric_name = 'top_merchants'
    and rank = 1;
```

This note shows no result, because the result is personal data.

Check what the words mean before you trust an answer:

- "Top" here means the most orders. A tie goes to the higher spend. "Where I spent the most" is a different question.
- A **merchant** is a restaurant or a shop on Uber Eats or Glovo. No column tells them apart, so the top row can be a shop.
- A chain in two cities counts as two merchants.

Ask the agent to show its SQL. Then you can check which meaning it used.

An answer puts values from your marts into the chat, so the AI provider receives them. Do not copy an answer into an issue or a PR.

## 4. Why refresh on a schedule

An agent or a Dive is only as new as the last load. If you load by hand, you forget, and the answer is old without any sign.

A **workflow** is a file that tells GitHub which commands to run, and when. **GitHub Actions** is the service that runs it. A **cron** line is a short code for a repeating time. [ADR 0016](decisions/orchestration/0016-github-actions-schedule-flights-on-demand.md) chose GitHub Actions. It also plans a MotherDuck Flight run on demand, which these two PRs do not add.

`.github/workflows/refresh.yml` starts at this time:

```yaml
on:
  schedule:
    # 05:00 UTC is 06:00 in Lagos.
    - cron: "0 5 * * *"
  workflow_dispatch:
```

`workflow_dispatch` adds a **Run workflow** button in the **Actions** tab. The job runs on `main` only. Only one run works at a time. GitHub keeps one waiting run at most, and a newer one replaces it. A run stops after 60 minutes.

The workflow runs the same `make` targets as your [first prod run](04-prod-and-access.md#8-the-first-prod-run). Each step gets only the secrets that it needs.

| Step | Target | Secrets it gets |
| --- | --- | --- |
| Check the tokens | `prod-tokens` | Both tokens |
| Create the databases | `prod-databases` | Read/write token |
| Load raw | `prod-ingest` | Read/write token, inbox logins |
| Build the models | `prod-build` | Read/write token |
| Apply the shares and grants | `prod-warehouse` | Read/write token, your username |
| Check the reader | `prod-check` | Reader token only |

### How a new machine knows where it stopped

Each run starts on an empty machine. dlt keeps a **cursor**, a marker for the last item it read, so that it loads only new ones. It also stores that state in the destination and restores it from there. So a run in CI (the GitHub machines) continues from the last run. [ADR 0009](decisions/ingestion/0009-runtime-pipeline-factory.md) fixes the pipeline names. A changed name loses the state.

PR #171 tested the restore with DuckDB and an empty pipelines folder. It is not yet confirmed on MotherDuck.

## 5. No reviewer, and why

A **GitHub Environment** is a named set of secrets and rules that a job asks to use. This job uses `motherduck-schedule`. A human creates it once, with the steps under "Daily refresh" in `warehouse/README.md`.

The M5 environments wait for the owner to approve each job. This one does not, because nobody is there to approve a run at 06:00. These limits replace the approval:

- The environment accepts `main` only, so only merged code gets the secrets.
- A human merges every PR.
- `.claude/settings.json` denies agents the commands that start a workflow or approve a deploy.

A risk remains. A login with admin rights can push to `main` past the branch rules. The next run then gives the `svc_pipeline` token to that code. Dive deploys use the same token, and [#163](https://github.com/JesuFemi-O/build-an-agentic-data-platform/issues/163) tracks a weaker one for previews.

## 6. Logs that anyone can read

The repo is public, so its Actions logs are public. An error message can quote a row, such as a street or an amount.

So each `make` step runs through `ingestion/public_log.py`. The filter is an **allowlist**: a line prints only if it matches a known safe format. A known error line keeps its start and loses its details. All other lines are hidden and counted.

You can try it on your machine with invented lines. Save these three in a file named `fake.log`:

```text
[factory] inbox__personal__raw_prod loaded 1,204 rows in 12.5s
Conversion Error: Could not convert string 'Sample Street' to INT32
error: Binder Error: Sample Lane
```

Then run:

```bash
uv run python -m ingestion.public_log -- cat fake.log
```

```text
[factory] inbox__personal__raw_prod loaded 1,204 rows in 12.5s
error: (details hidden)
[public-log] hid 1 line(s) that can hold data
```

The line with the street does not appear. The filter keeps the exit code of the command, so a failed step still fails.

An allowlist can hide a line that you need. That is the safer mistake: a blocklist would print each format that nobody thought of. A safe pattern that is too wide can still let data through.

To read a hidden error, work in private. Run `uv run adp runs --dest raw_prod` to see the run ledger for a failed load. For other steps, run the failed `make` target in your own terminal.

The tests cover the filter and the shape of the workflow:

```bash
uv run pytest tests/test_public_log.py -q
```

```text
80 passed in 0.08s
```

## 7. What is not yet confirmed

| Open point | How we will find out |
| --- | --- |
| A scheduled run starts and passes | The first 05:00 UTC run after the merge and the setup |
| The inbox logins work from a GitHub machine | The first run |
| dlt restores the cursors from MotherDuck | The second run loads only new emails |
| Running the grants again succeeds | The first run against a database that has them |
| The filtered log is useful and holds no data | Read the log of the first run |
| `motherduck-reader` connects and reads `marts` | The first `select 1` with a real reader token |
| An agent answers the question in section 3 correctly | The first real answer, checked against your own query |

PR #172 reports that a test client read `marts` from fake files, not from MotherDuck.

## What you learned

- MCP gives an agent tools, and the login behind a tool limits what its SQL can reach.
- A launcher can pass a token to a server without writing it in the repo.
- A scheduled job runs on an empty machine, so its state must live in the destination.
- A job with no reviewer needs other limits: which branch, who merges and who can start it.
- A public log needs an allowlist, because error messages can quote data.

## Try it yourself

1. Run `make dbt-build`, then ask an agent for your most frequent service in 2026 through `duckdb-dev`. Read its SQL. Compare it with the `orders_by_service` rows of `mart_wrapped`.
2. Ask the agent to create a table with `duckdb-dev`. Predict the error, then read it.
3. Add an invented line to `fake.log` that you think the filter prints. Run the filter again. Find the rule in `ingestion/public_log.py` that explains the result.
