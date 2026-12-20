---
id: "0019"
title: Write agent evals once metrics exist
status: accepted
date: 2026-12-20
domain: agents
supersedes: null
plan_ref: D13
---

# 0019. Write agent evals once metrics exist

## Context

Evals tell us whether agents answer questions correctly, but they're only meaningful once metric definitions are fixed.

## Decision

After C16, write about 10 questions with hand-checked answers (for example "How much did I spend on Glovo in March 2026?") and run agents against them whenever models, metrics or agent setup change.

## Consequences

- The agentic part gets a regression test.
- Not part of the first build.

## Alternatives considered

- Evals from day one: answers would change every time the models do.
