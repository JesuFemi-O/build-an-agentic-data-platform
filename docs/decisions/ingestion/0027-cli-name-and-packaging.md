---
id: "0027"
title: Name the CLI and package the project
status: accepted
date: 2026-12-21
domain: ingestion
supersedes: null
extends: "0009"
plan_ref: D15
---

# 0027. Name the CLI and package the project

## Context

[ADR 0009](0009-runtime-pipeline-factory.md) left the CLI name open (placeholder `dp`). `pyproject.toml` has `package = false`, so `uv sync` installs no command. With `package = true`, the current `Dockerfile` fails: `uv sync` runs before `COPY . .`, so `ingestion/` is not there yet. dlt 1.33 clones a source factory with `clone(name=..., section=...)`, not with `source.clone(section=...)` as ADR 0009 says.

## Decision

1. **Name.** The CLI is `adp` ("agentic data platform"). The maintainer chose it from these options, checked on 2026-12-21:

   | Name | Command on macOS/Linux | Homebrew, Debian | PyPI | Note |
   | --- | --- | --- | --- | --- |
   | `dp` | none | none | taken | Too generic, often a shell alias |
   | `adp` | none | none | free | Matches the repo name |
   | `rcpt` | none | none | free | Ties the CLI to receipts, but ADR 0020 adds other sources |
   | `platform` | none | none | free | Same name as a Python stdlib module |

2. **Packaging.** In `pyproject.toml`:
   - `[tool.uv] package = true`.
   - `[build-system]` uses `uv_build` with the version range that the uv docs give (now `>=0.14.0,<0.15`).
   - `[tool.uv.build-backend]` sets `module-name = "ingestion"` and `module-root = ""`, because the package is at the repo root.
   - `[project.scripts] adp = "ingestion.cli:app"`.
3. **Docker.** Run `uv sync --locked --no-install-project` before `COPY . .`, then `uv sync --locked`. The dependency layer stays cached.
4. **Instances.** The factory calls `inbox.clone(name=instance, section=source)`. dlt reads `[sources.<source>.<instance>]` first, then falls back to `[sources.<source>]` for shared defaults. This replaces the `source.clone(section=...)` wording in ADR 0009, on that point only.
5. **Engine.** Pin `duckdb<2`. dlt's `motherduck` extra requires it, and dev and prod then use one engine.

## Consequences

- `uv run adp ...` works in CI, Docker and on a laptop without a path hack.
- `uv_build` has no free-tier cost. It adds one build step to `uv sync`.
- Each new top-level package needs its own `module-name` entry.
- We cannot take DuckDB 2.x until dlt allows it.

## Alternatives considered

- **hatchling or setuptools:** more config, and a second tool to teach.
- **`python -m ingestion.cli`:** no packaging, but long commands in docs and CI.
- **`src/` layout:** the uv default, but it moves the top-level folders that `AGENTS.md` fixes.

Sources: uv docs (build backend, Docker guide), dlt 1.33 `dlt/extract/decorators.py` and `credentials/setup.md`, dlt 1.33 PyPI metadata.
