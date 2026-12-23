.PHONY: check lint format-check test format dbt-check dbt-build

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
