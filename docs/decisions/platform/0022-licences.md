---
id: "0022"
title: MIT for code, CC BY 4.0 for documentation
status: accepted
date: 2026-12-20
domain: platform
supersedes: null
plan_ref: null
---

# 0022. MIT for code, CC BY 4.0 for documentation

## Context

The repo is public and meant to be copied. Without a licence, nobody may legally reuse it. Code and teaching text have different needs.

## Decision

- Code (Python, SQL, configuration, workflows) uses the MIT licence in `LICENSE`.
- Written material (`docs/`, `README.md`, `AGENTS.md`, `CLAUDE.md`, skill files) uses CC BY 4.0, described in `LICENSE-docs.md`.

## Consequences

- Anyone can reuse the code with little friction.
- Anyone can adapt the teaching material if they credit the source.
- Contributions are accepted under the same licences.

## Alternatives considered

- One licence for everything: MIT is unusual for prose, and CC BY is not meant for code.
- Apache 2.0 for code: adds a patent grant we do not need for a teaching project.
