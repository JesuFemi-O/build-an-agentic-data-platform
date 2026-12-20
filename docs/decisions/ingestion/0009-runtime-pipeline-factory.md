---
id: "0009"
title: Assemble pipelines at run time with a factory and CLI
status: accepted
date: 2026-12-20
domain: ingestion
supersedes: null
plan_ref: D15
---

# 0009. Assemble pipelines at run time with a factory and CLI

## Context

We want sources, destinations and pipelines as separate objects, resources as children of sources, and one way to run anything to anywhere. dlt stores incremental state under the pipeline name, so names must be stable.

## Decision

- **Sources** are `@dlt.source` functions in `ingestion/sources/<name>/`, registered in an explicit dict.
- **Source instances** (one per inbox) use `source.clone(section=...)` with config sections.
- **Destinations** are dlt named destinations (`raw_dev`, `raw_prod`) configured in toml, never in code.
- A **factory** builds `dlt.pipeline` with the derived name `{source}__{instance}__{destination}`, runs it, and writes a row to the `_ops.runs` ledger in that destination.
- A **Typer CLI** wraps the factory (`run`, `sources`, `runs`, with `--instance`, `--dest`, `--resources`, `--since`). CI schedules and Flights call the same factory.

## Consequences

- Pipeline names can't drift, so incremental state is never lost by accident, and dev and prod state stay apart.
- New sources are one module plus one registry line.
- The CLI name is still to be picked (placeholder `dp`).

## Alternatives considered

- argparse: no dependency, more boilerplate.
- Entry-point plugin discovery: more flexible, harder for beginners to follow.
