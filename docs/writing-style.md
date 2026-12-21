# Writing style

This guide applies to every text that a person or an agent must read and act on: pull requests, commit messages, issues, ADRs, code comments, error messages and agent replies. It adapts the rules of **ASD-STE100 Simplified Technical English** (STE). STE is a controlled language from the aerospace industry. Its purpose is to make text that a reader cannot misread.

Agents must follow this guide. Humans should follow it.

## Why

Agent-written text is often correct but hard to read. Sentences are long, every claim has a hedge, and the same action has three names. A reviewer then reads a PR twice, or misses the one line that matters. Short, fixed-format text lets a human follow many changes quickly.

## House style

- British English spelling (modelling, organise, licence as a noun).
- Sentence case for headings.
- No em dashes. Use a full stop or a comma.
- Code, file names, commands and identifiers go in backticks.

## The rules

| # | Rule | Do | Do not |
| --- | --- | --- | --- |
| 1 | One meaning per word | Use the same verb for the same action every time | Rotate "check", "verify" and "confirm" for one action |
| 2 | Active voice | "dbt builds the marts." | "The marts are built." |
| 3 | Simple tenses | "This PR adds the CLI." | "This PR will be adding the CLI." |
| 4 | One idea per sentence | "Run the pipeline. Read the ledger." | "Run the pipeline and then read the ledger to make sure it matches." |
| 5 | Sentence length | 20 words or fewer for instructions, 25 or fewer for descriptions | Chains of clauses |
| 6 | Paragraph length | One topic, 5 sentences or fewer | Paragraphs with several topics |
| 7 | Noun clusters | 3 words or fewer ("run ledger table") | "inbox source incremental UID cursor state" |
| 8 | Keep small words | Keep the subject, verb and article | "Emails not parsed go to table." |
| 9 | Hedges | One hedge at most, only when you are unsure | "This could possibly perhaps cause…" |
| 10 | Lists | Use a list for 3 or more steps or items | A sequence hidden in one sentence |
| 11 | Terms | Use the project terms below. Define a new term once | Internal names the reader has not seen |
| 12 | No filler | Start with the fact | "Great question!", "It's worth noting that…", "In summary…" |

Precision is more important than brevity. If a shorter sentence loses a number, a condition or a limit, keep the longer sentence.

## Project terms

Use these words with these meanings only.

| Term | Meaning |
| --- | --- |
| source | A dlt source: a function that yields one or more resources |
| resource | One stream of rows inside a source |
| profile | One configured copy of a source, for example one inbox. It maps to one credential section |
| destination | A named place that dlt loads data into (`raw_dev`, `raw_prod`) |
| pipeline | A source profile joined to a destination by the factory |
| load | Move data into a destination with dlt |
| run | Execute a pipeline once. A run writes one ledger row |
| parse | Turn an email body into a `Receipt` |
| build | Run `dbt build` |
| test | An automated test (pytest or dbt) |
| check | A step that a human or `make check` does |
| deploy | Publish a Dive or a Flight to MotherDuck |
| share, grant | MotherDuck access: a share exposes data, a grant gives a user read access to a share |

## Length caps

| Text | Cap |
| --- | --- |
| PR description | 250 words, not counting code blocks and the checklist. Use the template sections only |
| PR summary | 3 sentences |
| PR changes list | 7 bullets, 20 words each |
| Commit subject | 72 characters, Conventional Commits format |
| Commit body | 6 lines. Explain why, not what |
| ADR | 400 words. Each section 150 words or fewer |
| Issue | 200 words, plus steps to reproduce |
| Review or agent comment | 100 words. One topic per comment |
| Code comment | Explain why. Do not repeat what the code says |

Teaching notes in `docs/NN-topic.md` may be longer and friendlier. They still follow rules 1 to 8.

## Self-check before you send

- Is any sentence longer than 25 words?
- Does any sentence have two instructions?
- Does one action have two names?
- Can a passive sentence name the actor?
- Is the text inside its cap?
- Can a reader who starts here know what to do next?

## Source

ASD-STE100 is published by the ASD Simplified Technical English Maintenance Group. These rules are a short adaptation of it for this project, not the full standard.
