# Decisions

Architecture Decision Records (ADRs) for this platform. Each one explains a choice: the context, what we decided, what follows from it, and what we didn't pick. The process itself is [ADR 0001](platform/0001-record-decisions-as-adrs.md).

- Folders group ADRs by **domain**: platform, ingestion, warehouse, modelling, access, orchestration, serving, agents.
- Numbers are **global**, so every ADR has one id.
- An accepted ADR is never rewritten. To change a decision, add a new ADR with `supersedes: NNNN` and set the old one to `superseded`.
- Start a new one from [`_template.md`](_template.md).
- `Plan` refers to the decision ids in [`docs/00-plan.md`](../00-plan.md), section 14.

| ADR | Title | Domain | Status | Plan |
| --- | --- | --- | --- | --- |
| [0001](platform/0001-record-decisions-as-adrs.md) | Record decisions as ADRs in domain folders | platform | accepted | D16 |
| [0002](platform/0002-coding-conventions.md) | Coding conventions | platform | accepted | D11 |
| [0003](platform/0003-capabilities-for-first-build.md) | Capabilities for the first build | platform | accepted | D10 |
| [0004](platform/0004-local-duckdb-dev-motherduck-prod.md) | Local DuckDB for dev, MotherDuck for prod | platform | accepted | D4 |
| [0005](platform/0005-defer-synthetic-dataset.md) | Defer the synthetic public dataset | platform | accepted | D7 |
| [0006](ingestion/0006-read-gmail-over-imap.md) | Read Gmail over IMAP with app passwords | ingestion | accepted | D1 |
| [0007](ingestion/0007-own-the-inbox-source.md) | Own the inbox source, starting from dlt's copy | ingestion | accepted, partly superseded by [0028](ingestion/0028-copy-verified-sources-at-a-pinned-commit.md) (copy step) | D14 |
| [0008](ingestion/0008-parse-receipts-in-python.md) | Parse receipts in Python right after extract | ingestion | accepted, partly superseded by [0030](ingestion/0030-receipt-schema-and-parse-path.md) (transformer and table location) | D2 |
| [0009](ingestion/0009-runtime-pipeline-factory.md) | Assemble pipelines at run time with a factory and CLI | ingestion | accepted, partly superseded by [0029](ingestion/0029-rename-instance-to-profile.md) (name) | D15 |
| [0010](warehouse/0010-raw-and-analytics-databases.md) | Separate raw and analytics databases | warehouse | accepted, partly superseded by [0034](warehouse/0034-marts-database.md) (marts database) | — |
| [0011](access/0011-least-privilege-service-accounts-and-shares.md) | Least privilege with two service accounts and restricted shares | access | accepted, partly superseded by [0034](warehouse/0034-marts-database.md) (share pattern) and [0035](access/0035-reader-token-on-the-free-plan.md) (reader token) | — |
| [0012](access/0012-city-level-location-only.md) | Keep only city-level location in marts | access | accepted | D3 |
| [0013](modelling/0013-dbt-core-with-dbt-duckdb.md) | dbt Core with the dbt-duckdb adapter | modelling | accepted | D5 |
| [0014](modelling/0014-ngn-reporting-currency.md) | NGN as the reporting currency | modelling | accepted, partly superseded by [0031](modelling/0031-fx-rate-source.md) (seed fallback) | D8 |
| [0015](modelling/0015-metricflow-and-guides-semantic-layer.md) | MetricFlow and MotherDuck Guides for the semantic layer | modelling | accepted | D12 |
| [0016](orchestration/0016-github-actions-schedule-flights-on-demand.md) | GitHub Actions for the schedule, Flights on demand | orchestration | accepted | D6 |
| [0017](serving/0017-dives-as-code-with-blueprints.md) | Dives as code with MotherDuck Blueprints | serving | accepted | — |
| [0018](agents/0018-agent-kits-and-own-dlt-skill.md) | Use open-licensed agent kits and write our own dlt skill | agents | accepted | D9 |
| [0019](agents/0019-agent-evals-after-metrics.md) | Write agent evals once metrics exist | agents | accepted | D13 |
| [0020](ingestion/0020-source-contract.md) | One source contract for core, verified and custom sources | ingestion | accepted, partly superseded by [0028](ingestion/0028-copy-verified-sources-at-a-pinned-commit.md) (copy step) and [0029](ingestion/0029-rename-instance-to-profile.md) (name) | C15 |
| [0021](platform/0021-writing-style-and-pr-template.md) | Simplified Technical English and a capped PR template | platform | accepted | — |
| [0022](platform/0022-licences.md) | MIT for code, CC BY 4.0 for documentation | platform | accepted | — |
| [0023](platform/0023-issues-first-workflow.md) | Every PR links an issue, and no PR closes without a comment | platform | accepted | — |
| [0024](platform/0024-stable-readmes.md) | The root README is stable, and folder READMEs have one fixed purpose | platform | accepted | — |
| [0025](agents/0025-agent-team.md) | A team of project agents does the build work, and a human merges | agents | accepted, partly superseded by [0033](access/0033-agents-cannot-reach-prod.md) (prod guardrail) | — |
| [0026](platform/0026-file-length-limits.md) | File length limits, and tests that enforce file and PR size | platform | accepted | — |
| [0027](ingestion/0027-cli-name-and-packaging.md) | Name the CLI and package the project | ingestion | accepted, partly superseded by [0029](ingestion/0029-rename-instance-to-profile.md) (name) | D15 |
| [0028](ingestion/0028-copy-verified-sources-at-a-pinned-commit.md) | Copy verified sources at a pinned commit, never with dlt init | ingestion | accepted | D14 |
| [0029](ingestion/0029-rename-instance-to-profile.md) | Rename "instance" to "profile" | ingestion | accepted | D15 |
| [0030](ingestion/0030-receipt-schema-and-parse-path.md) | Receipt schema and parse path | ingestion | accepted | D2 |
| [0031](modelling/0031-fx-rate-source.md) | Load FX rates from Frankfurter, with a hand-kept CSV fallback | modelling | accepted | D8 |
| [0032](ingestion/0032-parser-sent-at-and-receipt-flags.md) | Parsers can read the email date, and receipts carry two quality flags | ingestion | accepted | D2 |
| [0033](access/0033-agents-cannot-reach-prod.md) | Agents cannot hold prod tokens or run prod targets | access | accepted, partly superseded by [0035](access/0035-reader-token-on-the-free-plan.md) (reader token premise) | — |
| [0034](warehouse/0034-marts-database.md) | Write the marts to their own database, and share all of it | warehouse | accepted | M4 |
| [0035](access/0035-reader-token-on-the-free-plan.md) | The reader uses a normal token on the free plan, and its grant keeps it to the marts | access | accepted | M6 |
