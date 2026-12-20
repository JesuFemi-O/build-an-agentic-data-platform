# Build an agentic data platform

A hands-on, beginner-friendly project: build a modern data platform end to end from your own **Uber and Glovo receipt emails**, then put agents, dashboards and a "Wrapped" on top of it. Everything runs on free tiers so you can copy it.

**Stack:** [dlt](https://dlthub.com/docs) for ingestion · Python parsers · [dbt](https://docs.getdbt.com) for modelling · [DuckDB](https://duckdb.org) locally · [MotherDuck](https://motherduck.com) in the cloud · MotherDuck Dives as code · MCP for agents.

## Status

🧭 **Planning done (P0).** Next up: M0, foundations. See the [plan](docs/00-plan.md) for milestones.

## Start here

| If you want to… | Read |
| --- | --- |
| Understand what we're building and why | [`docs/00-plan.md`](docs/00-plan.md) |
| See every decision and its reasoning | [`docs/decisions/`](docs/decisions/README.md) |
| Know the conventions (humans and agents) | [`AGENTS.md`](AGENTS.md) and [`docs/writing-style.md`](docs/writing-style.md) |
| Work on pipelines with an agent | [`.claude/skills/dlt-pipelines/`](.claude/skills/dlt-pipelines/SKILL.md) |

## Agent setup

Cloning the repo gives coding agents the same setup we use:

- **Claude Code** loads [`CLAUDE.md`](CLAUDE.md), the project's dlt skill, and the dbt and MotherDuck plugins from [`.claude/settings.json`](.claude/settings.json) once you trust the folder.
- **MCP servers** are in [`.mcp.json`](.mcp.json): a read-only DuckDB server for local data, a read-only MotherDuck server, and the dbt MCP server. Tokens come from environment variables; copy [`.env.example`](.env.example) to `.env`.

No secrets or personal data are ever committed. Raw emails stay in your own local DuckDB files and your own MotherDuck account.

## Licence

Code is [MIT](LICENSE). Documentation is [CC BY 4.0](LICENSE-docs.md).
