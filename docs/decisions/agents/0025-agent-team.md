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

From M0 on, agents write most of the code. One general agent that reviews its own work misses its own mistakes. Judgement needs a large model, and mechanical checks do not.

## Decision

- Seven project agents live in `.claude/agents/`, committed so that every clone gets the same team:

  | Agent | Model | Job |
  | --- | --- | --- |
  | planner | opus | Sizes an issue from the code and splits it into sub-issues |
  | architect | opus | Drafts ADRs for `decision` issues. Docs only |
  | builder | sonnet, opus for judgement work | Builds one issue in its own worktree and opens a draft PR |
  | test-engineer | sonnet | Writes tests and redacted fixtures |
  | reviewer | opus | Reviews a PR it did not write, always started fresh |
  | docs-writer | sonnet | Writes the teaching note for each milestone |
  | triage | haiku | Checks labels, milestones, linked issues and PR size |

- The main session is the **lead**. It runs the team with the `ship-an-issue` skill and is the only one that talks to the human.
- The flow is: issue, planner, architect (only when the planner flags a decision), builder and test-engineer, triage, reviewer, human merge.
- A PR changes at most 8 counted files. Lockfiles and redacted fixtures do not count. Larger work becomes sub-issues, one PR each. Only a human adds `size:exempt`, with a reason in the PR.
- Guardrails: no agent touches prod. Reviewers never review their own work. At most four builders run at once. Only a human accepts an ADR or decides to merge. When the human says merge, the lead squash-merges.

## Consequences

- Every PR gets an independent review before a human sees it, and small models do the cheap work.
- Review files stay local in `.agents/reviews/`, which git ignores.
- "No agent touches prod" is a rule, not yet a control. Prod does not exist until M4. Issue #21 adds the control before then.

## Alternatives considered

- One general agent: simpler, but it reviews its own work.
- User-level agents: private, so learners could not copy the team.
