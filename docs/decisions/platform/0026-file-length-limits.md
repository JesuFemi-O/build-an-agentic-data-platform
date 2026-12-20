---
id: "0026"
title: File length limits, and tests that enforce file and PR size
status: accepted
date: 2026-12-20
domain: platform
supersedes: null
plan_ref: null
---

# 0026. File length limits, and tests that enforce file and PR size

## Context

Agents write most of the code from M0 on. An agent adds to the file it already has open, so files grow until a reviewer cannot read them in one pass. Long files also fill the agent's own context window.

[ADR 0025](../agents/0025-agent-team.md) caps a PR at 8 counted files, but no job checks that rule yet. ruff already limits functions. No rule limits the length of a whole file.

## Decision

- A file has a maximum number of lines:

  | File | Path | Maximum lines |
  | --- | --- | --- |
  | Python module | `*.py`, except under `tests/` | 300 |
  | Python test file | `tests/**/*.py` | 400 |
  | dbt model | `transform/models/**/*.sql` | 150 |

- ruff keeps functions small (`pyproject.toml`): complexity 10 (`C901`), 6 arguments (`PLR0913`), 40 statements (`PLR0915`).
- `tests/test_file_sizes.py` counts the lines of each file on disk, outside excluded directories such as `.venv/`. It does not use git, so it works in the Docker image. It names each file over its limit.
- A `pr-size` job in `pr-hygiene.yml` counts the changed files, without the files that ADR 0025 excludes. It fails above 8, unless the PR has the `size:exempt` label.
- Agents use the maintainer's token, so the job cannot tell who added the label. `AGENTS.md`, review and the triage agent, which checks the label event actor, enforce that only a human adds it.

## Consequences

- An agent learns about a long file from a failing test on its own machine, before review.
- Reviewers read small files and small PRs.
- Some changes need an extra module or a sub-issue. That costs a little planning time.
- The limits cover Python and dbt SQL only. Other file types need a new ADR.

## Alternatives considered

- **A cap on changed lines per PR.** The maintainer chose file length limits and the file count from ADR 0025 instead. A line cap punishes moves and renames, and it says nothing about the size of the result.
- **A pre-commit hook.** Agents and CI both run `make check`, so a pytest test needs no extra tool.
- **An allowlist for long files.** An allowlist only grows. Splitting the file is the fix.
