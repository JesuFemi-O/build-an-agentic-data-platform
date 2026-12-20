---
id: "0026"
title: File length limits, and tests that enforce file and PR size
status: proposed
date: 2026-12-20
domain: platform
supersedes: null
plan_ref: null
---

# 0026. File length limits, and tests that enforce file and PR size

## Context

Agents write most of the code from M0 on. An agent adds to the file it already has open, so files grow until a reviewer cannot read them in one pass. Long files also fill the agent's own context window.

[ADR 0025](../agents/0025-agent-team.md) caps a PR at 8 counted files, but no job checks that rule yet. `pyproject.toml` on `chore/8-python-project` already sets the ruff function rules (`C901`, `PLR0913`, `PLR0915`). No rule limits the length of a whole file.

## Decision

- A file has a maximum number of lines:

  | File | Path | Maximum lines |
  | --- | --- | --- |
  | Python module | `*.py`, except under `tests/` | 300 |
  | Python test file | `tests/**/*.py` | 400 |
  | dbt model | `transform/models/**/*.sql` | 150 |

- ruff keeps functions small, with the settings in `pyproject.toml`:
  - `C901`, maximum complexity 10.
  - `PLR0913`, maximum 6 arguments.
  - `PLR0915`, maximum 40 statements.
- `tests/test_file_sizes.py` counts the lines of every tracked file in the table. The test fails and names each file over its limit. pytest runs it, so `make check` and CI run it too. The test has no allowlist. A file over its limit is split.
- A `pr-size` job in `.github/workflows/pr-hygiene.yml` enforces the 8-file rule from ADR 0025. It counts the changed files in the PR, without the files that ADR 0025 excludes. The job fails above 8, unless the PR has the `size:exempt` label.

## Consequences

- An agent learns about a long file from a failing test on its own machine, before review.
- Reviewers read small files and small PRs.
- Some changes need an extra module or a sub-issue. That costs a little planning time.
- The limits cover Python and dbt SQL only. Other file types need a new ADR.
- Both checks run in the free GitHub Actions minutes for public repos, and take seconds.

## Alternatives considered

- **A cap on changed lines per PR.** Emmanuel chose file length limits and the file count from ADR 0025 instead. A line cap punishes moves and renames, and it says nothing about the size of the result.
- **A pre-commit hook.** Agents and CI both run `make check`, so a pytest test needs no extra tool.
- **An allowlist for long files.** An allowlist only grows. Splitting the file is the fix.
