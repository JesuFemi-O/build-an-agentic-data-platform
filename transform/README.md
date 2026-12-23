# Transform

## What lives here

The dbt project. It turns the `raw` database into the `analytics` database. Agents and dashboards read only the `marts` schema of `analytics`, never the whole database.

## How it is organised

- `models/staging/`: views that rename, type and clean raw tables. Personal data stops here. Location stays at city level ([ADR 0012](../docs/decisions/access/0012-city-level-location-only.md)).
- `models/intermediate/`: business logic such as deduplication and the one-time NGN conversion ([ADR 0014](../docs/decisions/modelling/0014-ngn-reporting-currency.md)).
- `models/marts/`: star-schema tables (`fct_`, `dim_`, `mart_`). Dives, agents and apps read only marts.
- `seeds/`: small reviewed lookup tables, such as a time zone per currency.
- `tests/`: data tests that do not fit in a `.yml` file.
- `macros/`: project macros. `generate_schema_name` keeps the schema names as `staging`, `intermediate` and `marts`.
- `profiles.yml`: the connection. It holds no secret.
- Targets: `dev` uses local DuckDB files. `prod` uses MotherDuck ([ADR 0013](../docs/decisions/modelling/0013-dbt-core-with-dbt-duckdb.md)).
- We define metrics in YAML with MetricFlow from C16 ([ADR 0015](../docs/decisions/modelling/0015-metricflow-and-guides-semantic-layer.md)).

## Where to start

Run dbt from the repo root with `make`:

```bash
make dbt-build   # dbt build on dev: reads data/raw.duckdb, writes data/analytics.duckdb
make dbt-check   # dbt build --empty on an empty raw, with unit tests. Needs no data
```

`dbt-check` is part of `make check`, so CI builds every model with no real data. To run dbt by hand, `cd transform` first, then `uv run dbt build`. Never run `--target prod` unless the task says prod.

Read section [5](../docs/00-plan.md#5-storage-and-layers) and section [6](../docs/00-plan.md#6-modelling-with-dbt) of the plan. Then read the dbt rules in [`AGENTS.md`](../AGENTS.md).
