---
id: "0025"
title: A team of project agents does the build work, and a human merges
status: accepted
date: 2026-12-20
domain: agents
supersedes: null
plan_ref: null
---

# 0025. A team of project agents does the build work, and a human merges

## Context

From M0 on, agents write most of the code. One general agent that plans, builds and reviews its own work makes large PRs and misses its own mistakes. Different jobs also need different model sizes: judgement needs a large model, and mechanical checks do not.

## Decision

- Seven project agents live in `.claude/agents/`, committed so that anyone who clones the repo gets the same team:

  | Agent | Model | Job |
  | --- | --- | --- |
  | planner | opus | Sizes an issue from the code and splits it into sub-issues |
  | architect | opus | Drafts ADRs for `decision` issues. Docs only |
  | builder | sonnet, opus for judgement work | Builds one issue in its own worktree and opens a draft PR |
  | test-engineer | sonnet | Writes tests and redacted fixtures |
  | reviewer | opus | Reviews a PR it did not write, always started fresh |
  | docs-writer | sonnet | Writes the teaching note for each milestone |
  | triage | haiku | Checks labels, milestones, linked issues and PR size |

- The main session is the **lead**. It runs the team with the `shipping-a-task` skill and is the only one that talks to the human.
- The flow is: issue, planner, (architect), builder and test-engineer, triage, reviewer, human merge.
- Guardrails: no agent gets a prod token or touches prod. Reviewers never review their own work. At most four builders run at once. Only a human accepts an ADR, adds `size:exempt` or says merge.

## Consequences

- Every PR gets an independent review before a human sees it.
- Small models do cheap work, so the team costs less than one large model for everything.
- Review files stay local in `.agents/reviews/`, which git ignores.

## Alternatives considered

- One general agent: simpler, but it reviews its own work.
- User-level agents in `~/.claude/agents/`: private, so learners could not copy the team.
