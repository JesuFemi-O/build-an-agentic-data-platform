# Build an agentic data platform

This project builds a modern data platform end to end from personal **Uber and Glovo receipt emails**. Agents, dashboards and a yearly "Wrapped" sit on top of it. It is written for beginners, and everything runs on free tiers so that you can copy it.

## The vision

Apps like Spotify and YouTube give their users a "Wrapped": a short story of their year, made from their own data. This project makes the same thing from food delivery and ride receipts, and shows every step of the platform behind it:

- a **Wrapped** animation and a data app built by an agent,
- dashboards that are reviewed and previewed as code before they go live,
- agents that answer questions about the data through MCP, inside clear access rules.

The real goal is to learn how to build, own and run an agentic data platform, and to teach it.

## How it works

```mermaid
flowchart LR
  gmail[Gmail inboxes] -->|dlt| raw[(raw)]
  raw -->|Python parsers| raw
  raw -->|dbt| analytics[(analytics: staging, intermediate)]
  analytics -->|dbt| marts[(marts)]
  marts --> dives[Dives]
  marts --> agents[MCP agents]
  marts --> apps[Wrapped and apps]
```

| Layer | Tool | Job |
| --- | --- | --- |
| Ingestion | [dlt](https://dlthub.com/docs) | Load receipt emails from several inboxes into the `raw` database |
| Parsing | Python | Turn each email into a receipt row, one parser per email template |
| Modelling | [dbt](https://docs.getdbt.com) | Build clean, tested tables in the `analytics` and `marts` databases |
| Storage | [DuckDB](https://duckdb.org) locally, [MotherDuck](https://motherduck.com) in the cloud | Same SQL in development and production |
| Serving | MotherDuck Dives, MCP, apps | Only the `marts` database is shared, and personal data never reaches it |

## Repository layout

Each folder has its own `README.md` that explains what lives there.

| Folder | Purpose |
| --- | --- |
| `ingestion/` | dlt sources, parsers, the pipeline factory and the CLI |
| `transform/` | The dbt project |
| `warehouse/` | Access rules as code: MotherDuck shares and grants |
| `dives/` | Dashboards as code |
| `flights/` | Pipelines packaged to run on MotherDuck |
| `scripts/` | Launchers that start tools for agents, such as the MotherDuck MCP server |
| `docs/` | The plan, teaching notes, decisions and the writing style |
| `tests/` | Tests and redacted fixtures |

## Learn more

| If you want to… | Read |
| --- | --- |
| Follow the plan and the teaching notes | [`docs/`](docs/) |
| See every decision and its reasons | [`docs/decisions/`](docs/decisions/README.md) |
| Contribute, as a human or an agent | [`AGENTS.md`](AGENTS.md) |
| See what is in progress | [Milestones](https://github.com/JesuFemi-O/build-an-agentic-data-platform/milestones) |

No secrets or personal data are committed. Raw emails stay in your own local DuckDB files and your own MotherDuck account.

## Licence

Code is [MIT](LICENSE). Documentation is [CC BY 4.0](LICENSE-docs.md).
