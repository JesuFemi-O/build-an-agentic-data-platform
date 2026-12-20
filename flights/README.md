# Flights

## What lives here

Pipelines packaged for MotherDuck Flights. A Flight is a Python program that MotherDuck stores, versions and runs.

## How it is organised

- One folder per Flight. Each wraps a pipeline from `ingestion/` or a dbt build from `transform/`.
- Flights run on demand. GitHub Actions provides the schedule ([ADR 0016](../docs/decisions/orchestration/0016-github-actions-schedule-flights-on-demand.md)).
- Flights read secrets from MotherDuck. No secret is stored in the repo.
- A Flight is a deploy target, not a second copy of the logic. Shared code stays in its own folder.

## Where to start

Read section 9 of [the plan](../docs/00-plan.md#9-where-pipelines-run). Then read ADR 0016.
