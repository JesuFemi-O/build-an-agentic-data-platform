# M5: Dives as code

Milestone M5 adds the first dashboard. The dashboard lives in git, a reviewer reads and clicks it, and CI publishes it. **CI** (continuous integration) means programs that GitHub runs for you when code changes.

Before you start, finish [the M4 note](04-prod-and-access.md). It explains accounts, tokens, shares and grants. You need SQL and a little Python. You do not need to know React.

The M5 code is in three pull requests (PRs). A **pull request** asks to add the changes of one git branch to `main`.

| PR | What it adds |
| --- | --- |
| [#160](https://github.com/JesuFemi-O/build-an-agentic-data-platform/pull/160) | The folder layout, `make dives-validate` and `make dives-preview` |
| [#161](https://github.com/JesuFemi-O/build-an-agentic-data-platform/pull/161) | The Wrapped Dive |
| [#162](https://github.com/JesuFemi-O/build-an-agentic-data-platform/pull/162) | The CI workflows that deploy and clean up |

The commands in this note need the code from these PRs.

**Not yet run for real.** Nobody has deployed a Dive with these workflows. Nobody has confirmed the local preview with a read scaling token. Section 9 lists what is open.

## 1. Why put a dashboard in git

A **Dive** is an interactive dashboard in MotherDuck, written as code. The code is **React**, a JavaScript library for user interfaces, plus SQL. You can ask an agent to write the first draft.

You can also edit a Dive in the MotherDuck UI. Then nobody reviews the change, and no history shows what it was before. A wrong SQL sum reaches readers at once.

With the Dive in git, a change gets the same steps as any other code: a branch, a review and a merge. It also gets a **preview**, a separate copy of the Dive that you can click before you publish. [ADR 0017](decisions/serving/0017-dives-as-code-with-blueprints.md) records the choice.

## 2. The Blueprints layout

**Blueprints** is MotherDuck's open-source tool that deploys Dives from files. Its command is `md-blueprints`. This project pins version 0.14.0, so everyone runs the same one.

```text
dives/
  motherduck.yml          the list of packages, and the targets
  wrapped/
    blueprint.yml         what to deploy, what it reads, who can open it
    src/dive.tsx          the React and SQL code
```

A **package** is one folder with one `blueprint.yml`. This project uses one package per Dive. The `blueprint.yml` file is the package's **manifest**, a file that describes what to deploy.

`wrapped` shows one year of your Uber and Glovo orders: spend, services, top merchants, top city, the longest streak and more. It reads only the marts, through the share `marts_share`. Its manifest mounts that share under the name `marts` (shortened here):

```yaml
      requiredResources:
        - url: md:_share/marts_share/<fake id>
          alias: marts
      grants:
        organization: false
        users: [adp-owner-placeholder]
```

The SQL then uses full names, such as `marts.main.mart_wrapped` ([ADR 0034](decisions/warehouse/0034-marts-database.md)).

To check the files, run:

```bash
uv sync
make dives-validate
```

`dives-validate` needs no token and no network. `make check` runs it too, so CI checks each PR. PR #160 records this line as the success message:

```text
Validation passed for 1 blueprint(s).
```

A passing check means that the files are well formed. It does not mean that a deploy works.

## 3. Two targets: preview and prod

A **target** is a named set of deploy settings. `motherduck.yml` has two.

| | `preview` | `prod` |
| --- | --- | --- |
| When | A PR changes a Dive | A change reaches `main` |
| Title | Holds the branch name, such as `Wrapped:my-branch (Preview)` | `Wrapped` |
| Status | `draft` | `ready` |
| Scheduled jobs | Off | As the manifest says |
| Removed | When the PR closes | Only by you |

`preview` is the default target. The branch name in the title keeps a preview apart from the prod Dive and from other previews.

Both targets read the same share. A preview therefore shows the real marts, not test data. Treat a preview link and its screenshots with the same care as prod.

Both targets also deploy as `svc_pipeline`, with its token. Section 8 explains the risk.

## 4. The development loop

```mermaid
flowchart LR
  A[edit on a branch with an agent] --> B[local preview]
  B --> C[open a PR]
  C --> D[CI deploys a preview Dive]
  D --> E[review]
  E --> F[merge to main]
  F --> G[CI deploys prod]
```

### Step 1: see it on your machine

The **local preview** is a small web app on your laptop. It reloads when the code changes, so you watch the Dive while an agent edits it. It needs Node.js 22.12 or later. Run this in your own terminal:

```bash
set -a; . ~/.config/adp/reader.env; set +a; make dives-preview NAME=wrapped
```

The command loads only the **read scaling token**, the read-only token of `svc_reader`. The `make` target removes the write token before it starts the app. The deny rules stop an agent from reading that file, so you run the command yourself ([ADR 0033](decisions/access/0033-agents-cannot-reach-prod.md)).

First attach `marts_share` once as `svc_reader`, as [the M4 note](04-prod-and-access.md#attach-the-share-once) shows. **Not yet confirmed:** that the local preview then works with the read scaling token. The Blueprints template asks for a read/write token. If the preview fails to read, do not give it the `svc_pipeline` token. Report the error in an issue.

### Step 2: open a PR

CI validates the files. It then deploys a preview of each changed package and comments the links on the PR. A PR from a fork gets no preview, because GitHub gives it no secrets. A fork is another person's copy of the repo.

A reviewer reads the code and clicks the preview. Review both. Code can look right and still show a wrong number.

**A teammate cannot open the preview yet.** The manifest grants only the owner. Section 6 says what another viewer needs.

### Step 3: merge

After the merge, CI deploys prod. For the first prod deploy, a human starts the workflow by hand: **Actions > dives > Run workflow** on `main`.

Before any of this works, a human creates the GitHub Environment and its secrets once. `dives/README.md` lists the steps under "One-time setup for CI".

## 5. Why the repo holds placeholders

This repo is public. Anything in git is visible to everyone, and it stays in the history. Two values must not be there:

- The URL of `marts_share`, which says where your data is.
- Your MotherDuck username, which identifies you.

The manifest therefore holds **placeholders**, fake values with the right shape. CI swaps in the real values just before a deploy. It reads them from **GitHub Environment secrets**, private values that GitHub gives to a job.

| In the repo | Secret that replaces it |
| --- | --- |
| The share URL with a fake id | `MARTS_SHARE_URL` |
| `adp-owner-placeholder` | `ADP_OWNER_USER` |

The change exists only in the CI job's copy of the files. CI stops if a secret is empty or has an unexpected shape. It also removes both values from the report that it posts as a PR comment.

## 6. Who can open a Dive

A Dive is a page with queries. A viewer needs two permissions:

1. **A grant on the Dive**, so they can open it. A deployed Dive is private to `svc_pipeline` until its manifest names readers.
2. **READ on the share**, so its queries can read `marts`.

With only the first, the page opens and the queries fail. With only the second, the person can query the marts but cannot open the Dive.

The manifest grants one user: the owner. The owner already has READ on `marts_share` when `ADP_OWNER_USER` was set during `make prod`. The organisation grant stays off, because the share is restricted to named users.

To add a teammate, you must change two things. Add them to the Dive's `users`, without putting their name in git. A human must also grant them READ on `marts_share`. The current CI fills one username only, so this needs a code change.

## 7. Deleting files does not delete a Dive

Git holds the source. MotherDuck holds the deployed Dive. If you delete `dives/<name>/`, the prod Dive stays online and can still be opened.

To retire a Dive:

1. In a PR, delete the package, or set `deploy: false` on the Dive. Merge it.
2. In MotherDuck, delete the prod Dive.
3. Check that no other Dive or link uses it.

Previews are different. When a PR closes, merged or not, a cleanup workflow removes its preview Dives. If that workflow fails, remove them in MotherDuck.

ADR 0017 says that deleting the branch removes the preview. The workflow in #162 runs when the PR closes.

## 8. The risk: previews use a write token

`svc_pipeline` can write `raw`, `analytics` and `marts`. A preview deploy runs with its token, on code from a branch that nobody has reviewed yet.

These limits exist:

- A PR from a fork gets no token.
- CI refuses a package unless it holds only Dives that read `marts_share`.
- The job that comments on the PR gets no MotherDuck secrets.
- The prod job runs only on `main`.

These limits do not stop a collaborator. Anyone with write access to the repo can edit the workflow in a PR, remove the check and use the token. So give write access only to people you trust with your data.

A separate GitHub Environment cannot limit the token to `main` here. Preview and prod share one environment, because Blueprints 0.14.0 needs that without a third, `staging` target.

Why accept this? Blueprints deploys as one account, and [ADR 0017](decisions/serving/0017-dives-as-code-with-blueprints.md) chose `svc_pipeline`. For one person the risk is small. A team should revisit it.

## 9. What is not yet confirmed

| Open point | How we will find out |
| --- | --- |
| The local preview reads `marts` with a read scaling token | The first `make dives-preview` |
| `plan`, `deploy` and `cleanup` work against MotherDuck | The first PR that changes a Dive |
| The owner can open the deployed Dive and see numbers | The first prod deploy |

PR #161 reports checks without MotherDuck: the Dive compiles, and its queries run in DuckDB on synthetic tables. PR #162 reports that no plan, deploy, cleanup or workflow ran.

## What you learned

- A Dive is a dashboard as code, so it gets review, history and a preview.
- A package holds one Dive and its manifest. `preview` and `prod` deploy the same code with different settings.
- A public repo holds placeholders, and CI fills the real values from secrets.
- A viewer needs a grant on the Dive and READ on the share.
- Git does not delete a prod Dive, and a preview runs with a powerful token.

## Try it yourself

1. Run `make dives-validate`. Then rename `source` in `dives/wrapped/blueprint.yml` to a file that does not exist. Predict the result, run it again, and undo your change.
2. Open `dives/wrapped/src/dive.tsx` and find the query on `mart_wrapped`. Say which marts the whole Dive reads, and why none of them is a staging model.
3. A teammate says, "The preview opens but shows errors." Name the permission to check first, and who can grant it.
