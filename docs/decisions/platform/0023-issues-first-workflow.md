---
id: "0023"
title: Every PR links an issue, and no PR closes without a comment
status: accepted
date: 2026-12-20
domain: platform
supersedes: null
plan_ref: null
---

# 0023. Every PR links an issue, and no PR closes without a comment

## Context

PR 1 closed during a history rewrite, and the reason was only clear from chat. As the project grows, work without an issue has no visible reason, no owner and no place in a milestone. Agents can open many PRs quickly, so the trail must be automatic.

## Decision

- Work starts with an issue, made from a template in `.github/ISSUE_TEMPLATE/`. Blank issues are off.
- Every issue has one `type:` label, one `domain:` label (the ADR domains) and a milestone (`P0`, `M0` to `M6`, or `Later`).
- Every PR links its issue in the description with `Closes #N`, or `Refs #N` for partial work. The `pr-hygiene` CI check fails a PR without a link.
- A PR that closes without merging gets a comment first. The comment says why, and links the replacement PR or issue.
- A decision that needs an ADR starts as a `decision` issue.

## Consequences

- Every change traces back to a reason and a milestone.
- Small fixes need a small issue too. The task template keeps that fast.
- GitHub cannot block a close without a comment. This rule depends on discipline and on `AGENTS.md`.

## Alternatives considered

- Issues only for large work: the boundary is unclear, and agents would skip them.
- A bot that reopens PRs closed without a comment: too aggressive for a small project.
