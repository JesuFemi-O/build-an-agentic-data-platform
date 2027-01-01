# AGENTS.md

Instructions for any coding agent (Claude Code, Codex, Cursor, …) working in this repo. Humans: this is also the short version of our conventions.

## What this repo is

A public, teachable data platform built from Uber and Glovo receipt emails: **dlt** pulls emails from Gmail, Python parsers extract receipts, **dbt** models them in **DuckDB** (dev) and **MotherDuck** (prod), and **Dives**, MCP agents and apps read the results. The plan is [`docs/00-plan.md`](docs/00-plan.md). Every decision has an ADR in [`docs/decisions/`](docs/decisions/README.md). If something here conflicts with an accepted ADR, the ADR wins; flag the conflict.

## Safety rules (always)

1. **Never ask for, print, log or commit secrets.** Credentials live in `.dlt/secrets.toml`, `.env` or CI secrets. If a task needs a credential, tell the human which variable to set; don't ask them to paste it into chat.
2. **Never paste raw email bodies, addresses, names or phone numbers into chat, commits, PRs, docs or fixtures.** Raw emails stay in the `raw` database. Test fixtures are hand-redacted.
3. **Read-only by default.** Use the read-only MCP servers for exploration. Only use write access when the task is a write, and say so.
4. **Never touch prod (`--dest raw_prod`, `--target prod`, MotherDuck shares or grants) unless the task explicitly says prod.**
   This is a control, not only a rule ([ADR 0033](docs/decisions/access/0033-agents-cannot-reach-prod.md)). The write token `MOTHERDUCK_TOKEN` is never in the repo folder or an agent's shell. `.claude/settings.json` denies agents `make prod-*`, `--dest raw_prod` and `--target prod`. Never try to get past a deny rule.
   The deny rules also match quoted text. Write PR, issue and commit text to a file and pass it with `--body-file` or `-F`. To search for a prod flag, use the Grep tool, not `grep` in Bash.
5. **Run `make check` before saying a task is done** (once it exists, from M0). Report failures honestly.

## Layout

```
ingestion/   dlt sources, parsers, pipeline factory, CLI
transform/   dbt project
warehouse/   SQL for shares and grants (RBAC as code)
dives/       Dives as code (Blueprints layout)
flights/     pipelines packaged for MotherDuck Flights
scripts/     launchers for agent tools (the motherduck-reader MCP server)
docs/        plan, teaching notes, ADRs
tests/       tests and redacted fixtures
```

## Python and dlt

- Python 3.12, managed with **uv**. Add dependencies with `uv add`; commit `pyproject.toml` and `uv.lock`.
- **ruff** for lint and format, **pytest** for tests, type hints on public functions.
- **Size limits** ([ADR 0026](docs/decisions/platform/0026-file-length-limits.md)): a Python module outside `tests/` has at most 300 lines, a test file 400, a dbt model 150. `tests/test_file_sizes.py` fails on a longer file. Split it.
- `config.toml` is committed; `secrets.toml` and `.env` never are. Every variable is listed in `.env.example` with a fake value.
- **Pipelines are assembled at run time** ([ADR 0009](docs/decisions/ingestion/0009-runtime-pipeline-factory.md)):
  - Sources are `@dlt.source` functions in `ingestion/sources/<name>/`, registered in one explicit dict. Resources are nouns (`emails`, `parsed_receipts`) and live with their source.
  - One source profile per inbox, via `source.clone(name=<profile>, section=<source>)`. A profile maps to one credential section, `[sources.<source>.<profile>]` ([ADR 0029](docs/decisions/ingestion/0029-rename-instance-to-profile.md)).
  - Destinations are dlt **named destinations** (`raw_dev`, `raw_prod`) configured in toml. Never hard-code a destination in a source.
  - Never call `dlt.pipeline()` directly. Use the factory, which names pipelines `{source}__{profile}__{destination}` and writes the run ledger. Changing a pipeline name resets incremental state.
  - Resources use `write_disposition="merge"` on a stable key. Emails are keyed on `(inbox_id, message_id)`.
- **New sources** of any kind (core `filesystem` / `rest_api` / `sql_database`, dlt verified, or custom) follow [ADR 0020](docs/decisions/ingestion/0020-source-contract.md): one folder in `ingestion/sources/`, one registry entry with its kind and origin, its own `raw.<name>` dataset, a staging model.
- **Parsers** are pure functions (`html -> Receipt`, plus an optional `sent_at` keyword, [ADR 0032](docs/decisions/ingestion/0032-parser-sent-at-and-receipt-flags.md)), one per sender template, with a fixture test for every template version. Emails that fail to parse go to the failure table, never silently dropped.
- For dlt APIs, consult `https://dlthub.com/docs/llms.txt` and the project skill `.claude/skills/dlt-pipelines/`. Don't use the dltHub AI Harness or `dlthub` CLI ([ADR 0018](docs/decisions/agents/0018-agent-kits-and-own-dlt-skill.md)).

## dbt and SQL

- dbt-core + dbt-duckdb. Targets: `dev` (local files) and `prod` (MotherDuck).
- Names: `stg_<source>__<entity>`, `int_<entity>__<verb>`, `fct_<event>`, `dim_<thing>`, `mart_<use>`.
- Every model has a `.yml` entry with a description, its **grain** ("one row per …"), and `unique` + `not_null` on its key.
- Staging = views, marts = tables. No `select *` after staging.
- CTE style: import CTEs first, one logical step per CTE, a `final` CTE last.
- Lowercase SQL, trailing commas, formatted with sqlfluff (DuckDB dialect).
- Only `marts` is read by Dives, apps and agents. PII never reaches `marts`.
- Money: keep the original `amount` and `currency`; convert to NGN once, in `intermediate`, at the order-date rate.

## Git and reviews

- **Agent team** ([ADR 0025](docs/decisions/agents/0025-agent-team.md)): the main session is the lead and runs the agents in `.claude/agents/` with the `ship-an-issue` skill. A fresh reviewer reviews every PR. Only a human decides to merge; the lead then squash-merges.
- **PR size:** at most 8 counted files per PR. Lockfiles and redacted fixtures do not count. Larger work becomes sub-issues. Only a human adds `size:exempt`.
- `main` is always deployable. Short branches: `feat/`, `fix/`, `docs/`, `chore/`.
- [Conventional Commits](https://www.conventionalcommits.org/), e.g. `feat(dbt): add fct_orders`.
- Small PRs, squash merge, CI must pass.
- **Issues first** ([ADR 0023](docs/decisions/platform/0023-issues-first-workflow.md)): every piece of work has an issue from a template, with one `type:` label, one `domain:` label and a milestone. Every PR description has `Closes #N` (or `Refs #N`). The `pr-hygiene` check fails without it.
- **Never close a PR without merging and without a comment.** Comment first: say why, and link the replacement PR or issue.
- A significant decision gets an ADR from [`docs/decisions/_template.md`](docs/decisions/_template.md). Accepted ADRs are superseded, never rewritten.

## Writing

- Every PR, commit, issue, ADR, comment and agent reply follows [`docs/writing-style.md`](docs/writing-style.md) (Simplified Technical English, [ADR 0021](docs/decisions/platform/0021-writing-style-and-pr-template.md)).
- PRs use [`.github/pull_request_template.md`](.github/pull_request_template.md). Keep every heading, add none, stay under 250 words outside code blocks.
- If a change does not fit the caps, split it into smaller PRs.
- No AI attribution in commits or PRs: no `Co-Authored-By` trailers for agents, no "Generated with" footers.

## Docs

- The root `README.md` holds the vision, the high-level design, the layout and the licence only. Never add status or progress to it ([ADR 0024](docs/decisions/platform/0024-stable-readmes.md)). Progress lives in GitHub milestones.
- Each top-level folder has a `README.md`: what lives here, how it is organised, where to start.
- Teaching notes are `docs/NN-topic.md`, one per phase, written for beginners. Each ends with **What you learned** and **Try it yourself**.
