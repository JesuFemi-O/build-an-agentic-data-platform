---
id: "0033"
title: Agents cannot hold prod tokens or run prod targets
status: accepted
date: 2026-12-24
domain: access
supersedes: ["0025"]  # only the guardrail "no agent touches prod"
plan_ref: null
---

# 0033. Agents cannot hold prod tokens or run prod targets

## Context

ADR 0025 says "no agent touches prod", but only as a rule. An agent that holds the `svc_pipeline` write token (ADR 0011) can write to `raw` and `analytics` on MotherDuck. Agent shells inherit the environment of the shell that starts them, and agents can read the repo folder. M4 creates prod, so the rule must become a control.

## Decision

This replaces the prod guardrail in ADR 0025.

- The control: the write token `MOTHERDUCK_TOKEN` is not in the agent's environment or working tree.
  - No repo file holds it. `.env.example` does not list it.
  - The human keeps it outside the repo, for example in a password manager.
  - The human exports it only in a shell that starts no agent.
  - `make prod-*` targets read it from the environment, never from a file. CI uses a GitHub secret.
- Second layer: `.claude/settings.json` denies agents a read of `.env.prod` or `~/.config/adp/`, `make prod*`, `ingestion.warehouse apply`, `--dest raw_prod`, `--target prod` and `-t prod`.
- They match quoted text. Agents pass PR and commit text with `--body-file` or `-F`.
- `tests/test_agent_guard.py` tests the rules and `.env.example`.
- The read scaling token can go in the agent shell for the `motherduck-reader` server. It reads only `marts` after #127 adds the share.

## Consequences

- Deny rules are not a security boundary. `bash -c '...'`, `make -C . prod-load` or a script gets past them.
- A `Read` deny rule stops the file tools and `cat`. A script that an agent runs can read any file. A password manager or a sandbox closes that gap.
- If the human exports the write token in a shell that starts an agent, no layer stops a prod run. Follow-up #138 adds a `SessionStart` hook that warns when the token is set.
- A MotherDuck login in an MCP connector or the `motherduck` CLI is a second credential. Do not give agents a write-capable MotherDuck connector.

## Alternatives considered

- Keep the rule in `AGENTS.md` only: an agent can break it by mistake.
- A gitignored `.env.prod` in the repo: a script that an agent runs can read it.
- A PreToolUse hook that checks each command: more code to keep, and it has the same text-match limits.
- The Claude Code sandbox for agent shells: stronger, but it needs set-up for uv, dbt and network access. We can add it later.
