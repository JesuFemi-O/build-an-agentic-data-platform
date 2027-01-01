---
id: "0035"
title: The reader uses a normal token on the free plan, and its grant keeps it to the marts
status: proposed
date: 2027-01-01
domain: access
supersedes: ["0011", "0033"]  # only the reader token in 0011 and the reader token premise in 0033
plan_ref: M6
---

# 0035. The reader uses a normal token on the free plan, and its grant keeps it to the marts

## Context

The MotherDuck org moved to the free Lite plan. Only Business and Enterprise have read scaling ([pricing][1]). ADR 0011 says that `svc_reader` uses only read scaling tokens. ADR 0033 lets the reader token into the agent shell because the token is read-only.

In read-only mode, the pinned `mcp-server-motherduck` 1.1.1 refuses any token that is not a read scaling token (`database.py`, lines 223 to 228). PR #177 starts `motherduck-reader` with `--read-write` in `scripts/mcp-reader.sh`.

## Decision

- `svc_reader` uses a normal (read/write type) token. The variable name `MOTHERDUCK_READ_SCALING_TOKEN` does not change.
- The grant is the control, not the token type. `svc_reader` has only `GRANT READ ON SHARE marts_share` (`warehouse/03_grants.sql`), and shares are read-only.
- The agent's `motherduck-reader` server runs with `--read-write` and `--motherduck-saas-mode`. The launcher keeps its name checks.
- The ADR 0033 control stays: `MOTHERDUCK_TOKEN` never goes into an agent shell. The reader token can go there because of its grant, not its type.

This supersedes the token part of ADR 0011 and that premise of ADR 0033.

## Consequences

- Agents keep read access to `marts` on the free plan, at no cost.
- `svc_reader` can create and write its own databases. They start empty, and it can read only `marts` into them. A later `make prod-check` fails if one of them still holds data.
- The server no longer refuses a misplaced write token. If a human puts the `svc_pipeline` token in `reader.env`, the agent can write to `raw`, `analytics` and `marts`. Only `make prod-check` with that file finds it.
- On a paid plan, we return to a read scaling token and remove `--read-write`.

## Follow-ups

- An issue adds a check of the token's user at server start, for example init SQL that fails unless the user is `svc_reader`.
- The docs call `make prod-check` a check at one point in time.
- On acceptance, the index rows for 0011 and 0033 say "partly superseded by 0035".

## Alternatives considered

- Go back to the Business plan: the server stays read-only, but the platform must stay free (ADR 0034).
- No agent access to prod: safest, but agents cannot read the real marts, which M6 needs.
- Patch the pinned server to skip its token check: code we must keep against upstream.

[1]: https://motherduck.com/docs/about-motherduck/billing/pricing/
