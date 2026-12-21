---
id: "0029"
title: Rename "instance" to "profile"
status: proposed
date: 2026-12-21
domain: ingestion
supersedes: ["0009"]  # only the term "instance"
plan_ref: D15
---

# 0029. Rename "instance" to "profile"

## Context

[ADR 0009](0009-runtime-pipeline-factory.md) calls one configured copy of a source an "instance". The word is in the config key (`instances = [...]` in `.dlt/config.toml`), the CLI flag (`--instance` in `ingestion/cli.py`), the factory (`ingestion/factory.py`), the ledger (`ingestion/ledger.py`) and the docs. The maintainer finds "profile" easier to remember, because one profile maps to one credential section. Issue #48 records the choice.

## Decision

- A **profile** is one configured copy of a source. It maps to one config and credential section, `[sources.<source>.<profile>]`. Shared defaults stay in `[sources.<source>]`.
- The config key is `profiles = [...]`. Without it, the only profile is `default`.
- The CLI flag is `--profile <name|all>`.
- The pipeline name stays `{source}__{profile}__{destination}`. The shape and the values do not change, so no incremental state resets.
- The ingestion layer owns the term: code, tests, config, docs and the `dlt-pipelines` skill.
- The `inbox_id` data column stays. [ADR 0007](0007-own-the-inbox-source.md) uses it in the merge key `(inbox_id, message_id)`. Its value is the profile name.
- The ledger column `instance` in `_ops.runs` becomes `profile`.

This ADR replaces the term in ADR 0009 only. ADRs 0009, 0020 and 0027 stay accepted and keep their text.

## Consequences

- One word maps to one credential section, so a beginner can find the secrets for a run.
- Old accepted ADRs still say "instance". The index note on 0009 points readers here.
- dlt does not rename columns. It adds a new column and stops loading the old one ([schema evolution docs](https://dlthub.com/docs/general-usage/schema-evolution)). An existing dev ledger keeps an `instance` column with old rows. Delete the local dev ledger, or read both columns. Prod has no ledger yet.
- No free-tier cost. MotherDuck storage and CI minutes do not change.

## Alternatives considered

- **Keep "instance".** No work, but the maintainer finds it harder to remember. In Python it also collides with "class instance".
- **Rename `inbox_id` to `profile`.** This changes the merge key from ADR 0007 and forces a full reload. The value is already the profile name, so the gain is small.
- **Accept both `--instance` and `--profile`.** Two names for one thing break rule 1 of `docs/writing-style.md`.
