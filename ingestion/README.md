# Ingestion

## What lives here

The code that reads receipt emails from Gmail and loads them into the `raw` database. It holds dlt sources, the Python parsers, the pipeline factory and the CLI.

## How it is organised

- `sources/<name>/`: one folder per dlt source. A registry dict lists every source ([ADR 0020](../docs/decisions/ingestion/0020-source-contract.md)).
- `parsers/`: pure functions, one per sender template ([ADR 0008](../docs/decisions/ingestion/0008-parse-receipts-in-python.md)).
- The factory assembles each pipeline at run time from a source instance and a named destination ([ADR 0009](../docs/decisions/ingestion/0009-runtime-pipeline-factory.md)).
- `.dlt/config.toml` holds settings. Secrets never enter the repo.

The inbox source is our own, not dlt's verified source ([ADR 0007](../docs/decisions/ingestion/0007-own-the-inbox-source.md)).

## Where to start

Read section 4 of [the plan](../docs/00-plan.md#4-ingestion-getting-the-emails-out). Then read the `dlt-pipelines` skill in `.claude/skills/dlt-pipelines/`.
