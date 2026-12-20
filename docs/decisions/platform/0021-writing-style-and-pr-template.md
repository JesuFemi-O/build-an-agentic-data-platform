---
id: "0021"
title: Simplified Technical English and a capped PR template
status: accepted
date: 2026-12-20
domain: platform
supersedes: null
plan_ref: null
---

# 0021. Simplified Technical English and a capped PR template

## Context

Agents write most of the PRs, commits and comments in this repo. Unconstrained agent text is long and inconsistent, so a human cannot follow changes quickly. The project is also teaching material, so text must be easy for beginners to read.

## Decision

- All text that a person or agent acts on follows [`docs/writing-style.md`](../../writing-style.md), an adaptation of ASD-STE100 Simplified Technical English. It fixes project terms, sentence and paragraph lengths, active voice and one idea per sentence.
- Every PR uses [`.github/pull_request_template.md`](../../../.github/pull_request_template.md): Summary, Linked decisions, Changes, How to test, Risk and rollback, Checklist. No other headings.
- Caps: PR description 250 words outside code blocks and the checklist, commit body 6 lines, ADR 400 words, review comment 100 words.
- House style: British English, sentence case, no em dashes.

## Consequences

- Every PR has the same shape, so a reviewer knows where to look.
- Agents must sometimes split a large change into several PRs to stay inside the caps. This is intended.
- Teaching notes may be longer and friendlier, but they still follow the sentence rules.

## Alternatives considered

- No style guide: fast to start, and the reason we wrote this ADR.
- The full ASD-STE100 dictionary: too strict for a software project. We keep the rules and a short term list.
