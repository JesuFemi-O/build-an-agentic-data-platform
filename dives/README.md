# Dives

## What lives here

Dives as code. A Dive is an interactive MotherDuck dashboard, written in React and SQL. It reads `marts` only.

## How it is organised

- The layout follows MotherDuck Blueprints ([ADR 0017](../docs/decisions/serving/0017-dives-as-code-with-blueprints.md)).
- One folder per Dive, with its source files.
- A branch gets a preview Dive. A merge to `main` updates the production Dive.
- Deleting files here does not delete a deployed Dive. Remove it in MotherDuck as well.
- CI deploys with a token from CI secrets. No token is stored in the repo.

## Where to start

Read section 10 of [the plan](../docs/00-plan.md#10-dashboards-as-code-dives-with-review-and-preview). Then read ADR 0017.
