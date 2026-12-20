# Transform

## What lives here

The dbt project. It turns the `raw` database into the `analytics` database. Agents and dashboards read only the `marts` schema of `analytics`, never the whole database.

## How it is organised

- `models/staging/`: views that rename, type and clean raw tables. Personal data stops here. Location stays at city level ([ADR 0012](../docs/decisions/access/0012-city-level-location-only.md)).
- `models/intermediate/`: business logic such as deduplication and the one-time NGN conversion ([ADR 0014](../docs/decisions/modelling/0014-ngn-reporting-currency.md)).
- `models/marts/`: star-schema tables (`fct_`, `dim_`, `mart_`). Dives, agents and apps read only marts.
- Targets: `dev` uses local DuckDB files. `prod` uses MotherDuck ([ADR 0013](../docs/decisions/modelling/0013-dbt-core-with-dbt-duckdb.md)).
- We define metrics in YAML with MetricFlow from C16 ([ADR 0015](../docs/decisions/modelling/0015-metricflow-and-guides-semantic-layer.md)).

## Where to start

Read section [5](../docs/00-plan.md#5-storage-and-layers) and section [6](../docs/00-plan.md#6-modelling-with-dbt) of the plan. Then read the dbt rules in [`AGENTS.md`](../AGENTS.md).
