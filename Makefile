.PHONY: check lint format-check test format dbt-check dbt-build dives-validate dives-preview
.PHONY: prod prod-tokens prod-databases prod-ingest prod-build prod-warehouse prod-check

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

check: lint format-check test dbt-check dives-validate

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

# Dives (ADR 0017). The pinned md-blueprints CLI is a dev dependency in pyproject.toml.
BLUEPRINTS = PYTHONDONTWRITEBYTECODE=1 uv run md-blueprints
DIVES = $(CURDIR)/dives
DIVE_PREVIEW = $(DIVES)/.dive-preview
NO_TOKENS = env -u MOTHERDUCK_TOKEN -u MOTHERDUCK_READ_SCALING_TOKEN
# The branch name that the rendered preview uses.
DIVES_BRANCH ?= feature/local
# Some systems export NAME as the host name. Only NAME= on the command line counts.
ifeq ($(origin NAME),environment)
override NAME :=
endif

# No token and no network. `validate` renders and checks every target, prod too.
dives-validate:
	$(NO_TOKENS) $(BLUEPRINTS) validate --root $(DIVES)
	$(NO_TOKENS) $(BLUEPRINTS) render --root $(DIVES) --branch $(DIVES_BRANCH) > /dev/null

# Local live preview of one Dive: make dives-preview NAME=<package>. Needs Node.js 22.12+.
# The dev server reads data as svc_reader, with the read scaling token only.
# The preview app comes from the installed CLI. It stays out of git.
PREVIEW_APP = uv run python -c 'import md_blueprints, pathlib; \
	print(pathlib.Path(md_blueprints.__file__).parent / "template_repo" / ".dive-preview")'
dives-preview:
	@test -n "$(NAME)" || { echo "usage: make dives-preview NAME=<package>"; exit 1; }
	@$(NEED_READ) true
	@test -d $(DIVE_PREVIEW) || cp -R "$$($(PREVIEW_APP))" $(DIVE_PREVIEW)
	@SOURCE="$$($(BLUEPRINTS) dive-source --root $(DIVES) --blueprints "$(NAME)")" && \
		echo "export { default, REQUIRED_DATABASES } from \"../../$${SOURCE%.tsx}\";" \
		> $(DIVE_PREVIEW)/src/dive.tsx
	cd $(DIVE_PREVIEW) && { test -x node_modules/.bin/vite || npm ci; }
	cd $(DIVE_PREVIEW) && env -u MOTHERDUCK_TOKEN \
		VITE_MOTHERDUCK_TOKEN="$$MOTHERDUCK_READ_SCALING_TOKEN" npm run dev

# Prod (ADR 0004, ADR 0011). Only a human runs these, in their own shell.
# .github/workflows/refresh.yml runs them daily in CI, with environment secrets.
# They read the tokens from the environment only and never load a file.
# The write token is in ~/.config/adp/prod.env, the reader token in
# ~/.config/adp/reader.env, both outside the repo:
#   set -a; . ~/.config/adp/prod.env; . ~/.config/adp/reader.env; set +a; make prod
# NEED_WRITE and NEED_READ stop a recipe with a short message if a token is empty.
NEED = test -n "$$$(1)" || { echo "set $(1) in your shell: see warehouse/README.md"; exit 1; } &&
NEED_WRITE = $(call NEED,MOTHERDUCK_TOKEN)
NEED_READ = $(call NEED,MOTHERDUCK_READ_SCALING_TOKEN)
# config.toml holds no credentials keys, so the raw_prod database name is set here.
RAW_PROD = DESTINATION__RAW_PROD__CREDENTIALS__DATABASE=raw
WAREHOUSE = uv run python -m ingestion.warehouse

# The steps run in this order, one at a time.
.NOTPARALLEL: prod
prod: prod-tokens prod-databases prod-ingest prod-build prod-warehouse prod-check

# Both tokens are set before any step connects.
prod-tokens:
	$(NEED_WRITE) $(NEED_READ) true

# dlt and dbt do not create MotherDuck databases, so this runs first.
prod-databases:
	$(NEED_WRITE) $(WAREHOUSE) apply --only databases

prod-ingest:
	$(NEED_WRITE) $(RAW_PROD) uv run adp run inbox --profile all --dest raw_prod
	$(NEED_WRITE) $(RAW_PROD) uv run adp run receipts --dest raw_prod
	$(NEED_WRITE) $(RAW_PROD) uv run adp run fx_rates --dest raw_prod

prod-build:
	$(DBT) deps
	$(NEED_WRITE) $(DBT) build --target prod

prod-warehouse:
	$(NEED_WRITE) $(WAREHOUSE) apply

prod-check:
	$(NEED_READ) $(WAREHOUSE) check
