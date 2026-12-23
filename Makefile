.PHONY: check lint format-check test format dbt-check dbt-build
.PHONY: prod prod-databases prod-ingest prod-build prod-warehouse prod-check

DBT = DBT_PROJECT_DIR=transform DBT_PROFILES_DIR=transform uv run dbt
# dbt-check builds into these files, not into data/.
CI_DIR = $(CURDIR)/transform/target/ci
CI_ENV = ADP_RAW_DB=$(CI_DIR)/raw.duckdb ADP_ANALYTICS_DB=$(CI_DIR)/analytics.duckdb \
	ADP_MARTS_DB=$(CI_DIR)/marts.duckdb
# dbt-build uses the dev files. The paths in profiles.yml are relative to transform/.
DATA_DIR ?= $(CURDIR)/data
DEV_ENV = ADP_RAW_DB=$(DATA_DIR)/raw.duckdb ADP_ANALYTICS_DB=$(DATA_DIR)/analytics.duckdb \
	ADP_MARTS_DB=$(DATA_DIR)/marts.duckdb

# Our dbt SQL. Installed packages in transform/dbt_packages are not ours.
SQL_DIRS = $(wildcard transform/models transform/macros transform/tests)

check: lint format-check test dbt-check

lint:
	uv lock --check
	uv run ruff check .
	uv run sqlfluff lint $(SQL_DIRS)

format-check:
	uv run ruff format --check .

test:
	uv run pytest

format:
	uv run ruff format .

# dbt with no real data: an empty `raw`, then every model, test and unit test.
dbt-check:
	rm -rf $(CI_DIR) && mkdir -p $(CI_DIR)
	uv run python -c "import duckdb; duckdb.connect('$(CI_DIR)/raw.duckdb').execute(open('tests/fixtures/dbt/empty_raw.sql').read())"
	$(DBT) deps
	$(CI_ENV) $(DBT) build --empty

# dbt on the dev files in data/. Needs a loaded data/raw.duckdb.
dbt-build:
	$(DBT) deps
	$(DEV_ENV) $(DBT) build

# Prod (ADR 0004, ADR 0011). Only a human runs these, in their own shell.
# Each recipe loads the prod tokens from .env.prod (gitignored), never from .env.
# config.toml holds no credentials keys, so the raw_prod database name is set here.
PROD_ENV_FILE ?= .env.prod
PROD_ENV = test -f $(PROD_ENV_FILE) || { echo "missing $(PROD_ENV_FILE): see warehouse/README.md"; exit 1; }; \
	set -a && . "$(abspath $(PROD_ENV_FILE))" && set +a && export DESTINATION__RAW_PROD__CREDENTIALS__DATABASE=raw &&
WAREHOUSE = uv run python -m ingestion.warehouse

# The steps run in this order, one at a time.
.NOTPARALLEL: prod
prod: prod-databases prod-ingest prod-build prod-warehouse prod-check

# dlt and dbt do not create MotherDuck databases, so this runs first.
prod-databases:
	$(PROD_ENV) $(WAREHOUSE) apply --only databases

prod-ingest:
	$(PROD_ENV) uv run adp run inbox --profile all --dest raw_prod
	$(PROD_ENV) uv run adp run receipts --dest raw_prod
	$(PROD_ENV) uv run adp run fx_rates --dest raw_prod

prod-build:
	$(DBT) deps
	$(PROD_ENV) $(DBT) build --target prod

prod-warehouse:
	$(PROD_ENV) $(WAREHOUSE) apply

prod-check:
	$(PROD_ENV) $(WAREHOUSE) check
