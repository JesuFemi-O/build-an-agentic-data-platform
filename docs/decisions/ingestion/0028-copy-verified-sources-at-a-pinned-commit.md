---
id: "0028"
title: Copy verified sources at a pinned commit, never with dlt init
status: accepted
date: 2026-12-21
domain: ingestion
supersedes: ["0007", "0020"]  # only the `dlt init` copy step in each
plan_ref: D14
---

# 0028. Copy verified sources at a pinned commit, never with dlt init

## Context

[ADR 0007](0007-own-the-inbox-source.md) and [ADR 0020](0020-source-contract.md) copy a verified source with `dlt init <name> duckdb`. In dlt 1.33, `dlt init` does more than copy code (`dlt/_workspace/cli/_init_command.py`, `_write_state.py`):

- It writes placeholder keys for the source and the destination into `.dlt/secrets.toml` and `.dlt/config.toml`, then writes each file back.
- It writes a `requirements.txt` when it does not find a dependency system.
- It puts the source in `<name>/` at the repo root and adds an example `<name>_pipeline.py`.
- It keeps a local file index and remembers the last repo and branch.

Our committed `config.toml` holds the named destinations. Unplanned writes to it, or to a secrets file, are a risk. We move the code into `ingestion/sources/<name>/` after `dlt init` anyway.

## Decision

Never run `dlt init` in this repo. To copy a verified source:

1. Pick a commit SHA of `dlt-hub/verified-sources`. Do not use a branch name.
2. Fetch `sources/<name>/` at that SHA with `gh api`, for example `gh api "repos/dlt-hub/verified-sources/contents/sources/<name>?ref=<sha>"`, or download the tarball at that SHA.
3. Put the files in `ingestion/sources/<name>/`. Add the source's dependencies with `uv add`.
4. Write `ORIGIN.md` with the repo, the path, the full SHA and the copy date.
5. Set the registry `upstream` to `dlt-hub/verified-sources:sources/<name>@<sha>`.
6. Add the config keys to `config.toml` and the fake secret names to `.env.example` by hand.

The ingestion layer owns this step. Everything else in ADR 0007 and ADR 0020 stays.

## Consequences

- No tool writes to `.dlt/` or the repo root during a copy.
- `ORIGIN.md` and `upstream` give one exact SHA to compare with upstream later.
- We write config keys by hand, so we read the source's `settings.py` and `README.md` first.
- The inbox source needs an `ORIGIN.md` with the SHA it started from.
- The plan and the `dlt-pipelines` skill still say `dlt init`. A follow-up PR changes them.
- `gh api` uses the GitHub free tier. There is no MotherDuck cost.

## Alternatives considered

- **`dlt init` in a scratch folder, then copy:** safe, but two steps, and agents can run it in the repo by mistake.
- **`dlt init --branch <sha>`:** pins the commit, but still writes the toml files.
- **Git submodule or package:** we change the code, so we must own a copy.

Sources: dlt 1.33.0 `dlt/_workspace/cli/_init_command.py` and `_write_state.py`; dlt CLI reference (`https://dlthub.com/docs/reference/command-line-interface`).
