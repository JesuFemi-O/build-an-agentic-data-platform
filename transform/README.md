# Transform

## What lives here

The dbt project. It reads the `raw` database. It writes staging and intermediate models to the `analytics` database, and the marts to the `marts` database. Agents and dashboards read only the `marts` database.

## How it is organised

- `models/staging/`: views that rename, type and clean raw tables. Personal data stops here. Location stays at city level ([ADR 0012](../docs/decisions/access/0012-city-level-location-only.md)).
- `models/intermediate/`: business logic such as deduplication and the one-time NGN conversion ([ADR 0014](../docs/decisions/modelling/0014-ngn-reporting-currency.md)).
- `models/marts/`: star-schema tables (`fct_`, `dim_`, `mart_`) in the `main` schema of the `marts` database. Queries use full names, such as `marts.main.fct_orders`. A share of the whole `marts` database holds marts only. Dives, agents and apps read only marts.
- `seeds/`: small reviewed lookup tables, such as a time zone per currency.
- `tests/`: data tests that do not fit in a `.yml` file.
- `macros/`: project macros. `generate_schema_name` keeps the schema names as `staging` and `intermediate`. The marts have no custom schema, so they use `main`.
- `profiles.yml`: the connection. It holds no secret.
- Targets: `dev` uses local DuckDB files. `prod` uses MotherDuck ([ADR 0013](../docs/decisions/modelling/0013-dbt-core-with-dbt-duckdb.md)).
- We define metrics in YAML with MetricFlow from C16 ([ADR 0015](../docs/decisions/modelling/0015-metricflow-and-guides-semantic-layer.md)).

## Where to start

Run dbt from the repo root with `make`:

```bash
make dbt-build   # dbt build on dev: reads data/raw.duckdb, writes data/analytics.duckdb and data/marts.duckdb
make dbt-check   # dbt build --empty on an empty raw, with unit tests. Needs no data
```

Dev uses three files. Environment variables change their paths, relative to `transform/`:

| Variable | Default | Database |
| --- | --- | --- |
| `ADP_RAW_DB` | `../data/raw.duckdb` | `raw`, read-only |
| `ADP_ANALYTICS_DB` | `../data/analytics.duckdb` | `analytics` |
| `ADP_MARTS_DB` | `../data/marts.duckdb` | `marts` |

`dbt-check` is part of `make check`, so CI builds every model with no real data. To run dbt by hand, `cd transform` first, then `uv run dbt build`. Never run `--target prod` unless the task says prod.

Read section [5](../docs/00-plan.md#5-storage-and-layers) and section [6](../docs/00-plan.md#6-modelling-with-dbt) of the plan. Then read the dbt rules in [`AGENTS.md`](../AGENTS.md).
