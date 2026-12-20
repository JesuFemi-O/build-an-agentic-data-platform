---
name: ship-an-issue
description: Use when you take work in this repo from an issue to a merged PR. The main session is the lead and runs the agent team. Load it at the start of any session that plans, builds or reviews work here.
---

# Ship an issue

You are the **lead**. You run the agent team in `.claude/agents/` and you are the only one that talks to the human. The team and its rules are in ADR 0025. Follow `AGENTS.md` and `docs/writing-style.md` in everything you write.

## 1. Start from an issue

- Every piece of work has an issue from a template, with one `type:` label, one `domain:` label and a milestone (ADR 0023).
- If there is no issue, create one first. Search open and closed issues for a duplicate before you do.

## 2. Size it

- Send the issue number to the **planner**. It reads the code and returns a file list and a shape.
- Shape: up to 8 counted files is one PR. More than 8 is sub-issues, one PR each. Lockfiles and redacted fixtures do not count.
- Create the sub-issues from the planner's drafts and link them to the parent issue.
- If the planner flags a decision, create a `decision` issue, then send it to the **architect** before any build starts. Its ADR is `proposed` until the human accepts it.

## 3. Build

- Start a **builder** per issue with `isolation: "worktree"`. Brief it with the issue number, the planner's file list, and the base branch.
- Use `model: opus` for judgement work: design choices, secrets or access, data loss risk, an unclear root cause, or fixing review findings. Use the default `sonnet` for the rest.
- A PR that needs another open PR is stacked on it with `gh stack` (install once: `gh extension install github/gh-stack`). Independent PRs branch from `main`.
- Start the **test-engineer** for parsers, fixtures and tests that need care. Its tests go on the builder's branch for the same issue, unless the lead gives it its own issue.
- Run at most four builders at once. Never give two builders the same files.

## 4. Check

- Send the PR number to **triage**. It checks the title, labels, milestone, linked issue, file count and template.
- Fix what it reports before the review.

## 5. Review

- Start a **reviewer** fresh, never as a fork, and never on a PR that it wrote. Brief it with only the PR and issue numbers.
- It writes findings to `.agents/reviews/<PR>/<sha8>.md` and posts nothing on GitHub.
- Decide what to act on. Send blocking and should-fix findings to the builder, then review again with a new reviewer.

## 6. Hand over

- Mark the PR ready. Tell the human in one or two sentences what it does and what the review found.
- Only the human decides to merge. When the human says merge, the lead squash-merges, deletes the branch, and closes the parent issue when all its sub-issues are closed.
- After a squash merge in a stack, rebase the next PR onto `main` (`gh stack rebase`) before anyone reviews it again. Otherwise it shows the merged PR's files too.
- Never merge a PR whose base is not `main`. Merging into a lower PR's branch after that PR is merged leaves the work off `main`.
- At the end of a milestone, start the **docs-writer** with `isolation: "worktree"` for the teaching note.

## Stop and ask the human

- Anything that touches prod, a MotherDuck share or grant, or a real secret.
- Accepting an ADR, adding `size:exempt`, or merging.
- A change to a public surface: CLI command names, a mart's columns, the layout in the root README.
- A review finding you do not agree with but cannot disprove.
