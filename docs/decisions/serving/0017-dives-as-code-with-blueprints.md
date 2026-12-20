---
id: "0017"
title: Dives as code with MotherDuck Blueprints
status: accepted
date: 2026-12-20
domain: serving
supersedes: null
plan_ref: docs/00-plan.md
---

# 0017. Dives as code with MotherDuck Blueprints

## Context

We want a team-style workflow even as one person: review the code, see a live preview, then publish.

## Decision

Dives live in `dives/` using MotherDuck's open-source Blueprints layout. A PR deploys a branch-tagged preview Dive and comments the link; merging to `main` creates or updates the production Dive; deleting the branch removes the preview. CI uses `svc_pipeline`'s token as `MOTHERDUCK_TOKEN`.

## Consequences

- Removing a Dive's files from git does not delete the production Dive; retire it explicitly.
- Dives read only `marts`.

## Alternatives considered

- Editing Dives only in the UI: no review, no history in git.
