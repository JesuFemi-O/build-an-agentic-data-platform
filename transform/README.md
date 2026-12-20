# Transform

## What lives here

The dbt project. It turns the `raw` database into the `analytics` database, which agents and dashboards read.

## How it is organised

- `models/staging/`: views that rename, type and clean raw tables. Personal data stops here.
- `models/intermediate/`: business logic such as deduplication and the one-time NGN conversion ([ADR 0014](../docs/decisions/modelling/0014-ngn-reporting-currency.md)).
- `models/marts/`: star-schema tables (`fct_`, `dim_`, `mart_`). Only marts are read downstream.
- Targets: `dev` uses local DuckDB files. `prod` uses MotherDuck ([ADR 0013](../docs/decisions/modelling/0013-dbt-core-with-dbt-duckdb.md)).
- Metrics are defined in YAML ([ADR 0015](../docs/decisions/modelling/0015-metricflow-and-guides-semantic-layer.md)).

## Where to start

Read sections 5 and 6 of [the plan](../docs/00-plan.md#6-modelling-with-dbt). Then read the dbt rules in [`AGENTS.md`](../AGENTS.md).
