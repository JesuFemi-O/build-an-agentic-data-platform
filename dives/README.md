# Dives

## What lives here

Dives as code. A Dive is an interactive MotherDuck dashboard, written in React and SQL. It reads `marts` only.

Read [DESIGN.md](DESIGN.md) before you build or edit a Dive.

## How it is organised

The layout follows MotherDuck Blueprints ([ADR 0017](../docs/decisions/serving/0017-dives-as-code-with-blueprints.md)). `dives/` is the Blueprints root:

```
dives/
  motherduck.yml          catalog and targets
  <name>/
    blueprint.yml         one package: its Dives and what they read
    src/dive.tsx          the Dive source
```

- `motherduck.yml` has two targets. `preview` is the default. It turns schedules off, cleans up when the PR closes, and puts the branch in every preview name. `prod` uses stable names.
- `.github/workflows/dives.yml` deploys both targets as `svc_pipeline` (ADR 0017). Preview and cleanup jobs use the GitHub Environment `motherduck-preview`. The prod job uses `motherduck-production`. No token is stored in the repo.
- `ci.py` holds the CI checks and the placeholder step. `tests/test_dives_ci.py` tests it.
- Deleting files here does not delete a deployed Dive. Remove it in MotherDuck as well.
- `wrapped/` holds the Wrapped Dive.

The CLI is `md-blueprints` 0.14.0, a dev dependency in `pyproject.toml`. `uv sync` installs it. After that, `make dives-validate` needs no network and no token. `make check` runs it.

## How to add a Dive

1. Make a folder `dives/<name>/`. The name is lowercase, with `a-z`, `0-9` and `-`.
2. Write `blueprint.yml`. Copy `wrapped/blueprint.yml` and change `name`, `title` and `source`.
3. Give the preview a title with `${target.branch}` in it, and `status: draft`.
4. Declare the data under `requiredResources`, with the alias `marts`. SQL uses full names, `marts.main.<model>` ([ADR 0034](../docs/decisions/warehouse/0034-marts-database.md)).
5. In `src/dive.tsx`, export `REQUIRED_DATABASES` with the same alias. Deploy replaces it from the manifest.
6. Run `make dives-validate`.

The marts share comes from `warehouse/`, not from a package here. Blueprints mounts a share that it does not manage with a literal URL: `- url: md:_share/...` and `alias: marts` ([Dives reference](https://github.com/motherduckdb/motherduck-blueprints/blob/v0.14.0/docs/blueprint-yml-reference.md#dives)). The repo is public, so the manifest holds a placeholder URL with a fake id, and the deploy replaces it with the real URL from a secret. The placeholder is `md:_share/marts_share/00000000-0000-0000-0000-000000000000`. CI replaces it with the secret `MARTS_SHARE_URL` before it plans or deploys.

A deployed Dive is private to `svc_pipeline` unless `grants` names readers. If the owner must open a Dive, put `adp-owner-placeholder` in its `grants.users`. CI replaces it with the secret `ADP_OWNER_USER`. CI removes both secret values from the PR comment.

CI deploys a package only if it holds Dives and nothing else, and every Dive reads `marts_share` only. The token can write `raw` and `analytics`, so this check keeps Flights and shares out of these workflows. A PR can edit the check, so it stops mistakes only. The human approval below is the stronger control, with the limit that it describes.

## Develop a Dive

1. Work on a branch with an agent. See the Dive live on your machine:

   ```bash
   set -a; . ~/.config/adp/reader.env; set +a; make dives-preview NAME=<name>
   ```

   The first run copies the preview app from the CLI to `dives/.dive-preview/` (ignored by git) and runs `npm ci`. It needs Node.js 22.12 or later. The dev server reads data as `svc_reader`, with `MOTHERDUCK_READ_SCALING_TOKEN`. It never gets the write token.
2. Open a PR. CI deploys a preview Dive for each changed package and comments the links on the PR. A teammate reviews it. A PR from a fork gets no preview.
3. Merge to `main`. CI updates the production Dive. Closing the PR removes its preview Dives.

The Blueprints template asks for a read/write token in the local preview, because a read scaling token cannot attach a share. `svc_reader` attaches `marts` once ([warehouse/README.md](../warehouse/README.md)). It is not yet confirmed that the preview then works with the read scaling token.

The local preview needs no share URL. If `REQUIRED_DATABASES` in `src/dive.tsx` has `shareName: "marts_share"` and no `path`, the preview app of CLI 0.14.0 finds the URL by name. It reads `MD_LIST_DATABASE_SHARES()`, then `md_information_schema.shared_with_me`.

After you upgrade `md-blueprints`, delete `dives/.dive-preview/`. The next `make dives-preview` copies the new preview app and runs `npm ci` again.

## One-time setup for CI

A human does these steps once, in GitHub and MotherDuck. Agents do not.

1. Get the URL of `marts_share`. As `svc_reader`, or as the org owner in the MotherDuck UI, run:

   ```sql
   select url from md_information_schema.shared_with_me where name = 'marts_share';
   ```

   As `svc_pipeline`, use `from md_information_schema.owned_shares` with the same filter. The URL starts with `md:_share/marts_share/`.
2. In **Settings > Environments**, create `motherduck-preview` and `motherduck-production`.
3. In both environments, add yourself under **Required reviewers**.
4. In `motherduck-production`, set **Deployment branches and tags** to **Selected branches**, and add `main`.
5. In both environments, add three secrets:
   - `MOTHERDUCK_TOKEN`: the `svc_pipeline` token.
   - `MARTS_SHARE_URL`: the URL from step 1.
   - `ADP_OWNER_USER`: your MotherDuck username, the same value as in `~/.config/adp/prod.env`. It already has read access to `marts_share`. It cannot hold a quote, comma, bracket, colon or newline.
6. For the first prod deploy, open **Actions > dives > Run workflow** on `main`, and approve the job. Later merges to `main` start the deploy without this step.

Every preview deploy, cleanup and prod deploy waits until you approve it in the run. The jobs hold the `svc_pipeline` write token, which can write `raw` and `analytics`. Agents push branches and can edit these workflows in a PR. ADR 0033 says an agent must never get that token, so a human approves each job that gets it. Before you approve, read the workflow and `dives/` changes in the PR.

The required reviewer on the `motherduck-preview` and `motherduck-production` environments is the control. Agents act on GitHub with your login, and your login is a repo admin. So an agent could approve a job or remove the reviewer. As a second layer, `.claude/settings.json` denies agents these `gh` commands:

- approve or reject a pending deployment (`*pending_deployments*`, `approveDeployments`, `rejectDeployments`),
- read or change environments, secrets, branch protection or rulesets, with REST or GraphQL (`gh api *environments*`, `*Environment*`, `*secrets*`, `*protection*`, `*Protection*`, `*rulesets*`, `*Ruleset*`, `gh secret *`),
- print your token (`gh auth token`).

The rules also deny starting or rerunning a workflow (`gh workflow run`, `gh run rerun`, `gh api *dispatches*`, `*rerun*`). These jobs still wait for your approval, but an agent cannot add them.

`tests/test_agent_guard.py` tests these rules. Deny rules match command text, so they stop mistakes only. A GraphQL query read from a file is denied (`gh api graphql` with `@` or `--input`), but a script or `bash -c` gets past every rule. The root issue is that agents use an admin login. The approval protects against an agent that ignores the rules only when agents use a login without admin rights. #163 makes preview deploys use a weaker token.

The CLI does not read the GitHub Environment of a job. It only checks that the `environment` labels in `motherduck.yml` match, so both targets keep the label `motherduck-production`. The real limit is that preview and prod use the same token. GitHub gives no environment secrets to `pull_request` runs from a fork.

## Retire a Dive

Deleting `dives/<name>/` does not delete the production Dive.

1. In a PR, set `deploy: false` on the Dive, or delete the package. Merge it.
2. In MotherDuck, delete the production Dive.
3. Check that no other Dive or link uses it.

## Where to start

Read section 10 of [the plan](../docs/00-plan.md#10-dashboards-as-code-dives-with-review-and-preview). Then read ADR 0017.
