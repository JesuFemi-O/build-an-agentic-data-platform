---
id: "0033"
title: Agents cannot hold prod tokens or run prod targets
status: proposed
date: 2026-12-24
domain: access
supersedes: ["0025"]  # only the guardrail "no agent touches prod"
plan_ref: null
---

# 0033. Agents cannot hold prod tokens or run prod targets

## Context

ADR 0025 says "no agent touches prod", but only as a rule. An agent that holds the `svc_pipeline` token (ADR 0011) can write to `raw` and `analytics` on MotherDuck. Agents work in the repo folder, so a token in `.env` or `.dlt/secrets.toml` is a token that an agent can use. M4 creates prod, so the rule must become a control first.

## Decision

This ADR replaces the guardrail "no agent touches prod" in ADR 0025. The rest of ADR 0025 stays.

- Prod tokens live in `.env.prod`, which git ignores. `.env.prod.example` lists them with fake values. They never go in `.env` or `.dlt/secrets.toml`.
- Only a human loads `.env.prod`, in a shell that does not start an agent. A `make prod-*` target also loads it.
- CI gets `MOTHERDUCK_TOKEN` from GitHub secrets.
- `.claude/settings.json` denies agents these actions:
  - read `.env.prod`
  - `source .env.prod` or `. .env.prod`
  - `make prod-*`
  - `--dest raw_prod`, `--target prod` and `-t prod`, in the space and `=` forms
- `tests/test_agent_guard.py` fails if a deny rule goes away, or if an allow or ask rule names prod.
- The human can export the read-only `MOTHERDUCK_READ_SCALING_TOKEN` for the `motherduck-reader` MCP server. That token reads only `marts`.

## Consequences

- An agent session has no write token, so a prod run fails even if a deny rule misses a command form.
- Deny rules match command text only. `bash -c '...'` or a script can get past them. The missing token is the main control, and the deny rules are a second layer.
- The human must move the prod tokens from `.env` to `.env.prod` by hand, and must not export them in a shell that starts an agent.
- An agent can still read a file that no deny rule names. A sandbox can close that gap later.

## Alternatives considered

- Keep the rule in `AGENTS.md` only: an agent can still break it by mistake.
- A PreToolUse hook that checks each command: more code to keep, and it has the same text-match limits.
- The Claude Code sandbox for all agent shells: stronger, but it needs more set-up for uv, dbt and network access. We can add it later.
