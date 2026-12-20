---
id: "0024"
title: The root README is stable, and folder READMEs have one fixed purpose
status: accepted
date: 2026-12-20
domain: platform
supersedes: null
plan_ref: null
---

# 0024. The root README is stable, and folder READMEs have one fixed purpose

## Context

The first root README had a status line. A status line changes at every milestone, so it gets out of date, and every milestone PR has to touch the root README. An onlooker needs the vision and the design, not the progress.

## Decision

- The root `README.md` explains the vision, the high-level design, the repository layout and the licence. It holds no status, progress or dates.
- Progress lives in GitHub milestones and issues.
- Each top-level folder has a `README.md` that explains what lives in the folder, how it is organised and where to start. It does not hold progress either.
- A change to the root `README.md` is needed only when the vision, the layout or the licence changes.

## Consequences

- The root README stays correct without upkeep.
- Detail moves to the folder that owns it, so a change and its documentation are in the same place.

## Alternatives considered

- A status badge or table in the root README: needs an update at every milestone, and gets out of date.
