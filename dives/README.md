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
- `.github/workflows/dives.yml` deploys both targets as `svc_pipeline`, from the GitHub Environment `motherduck-production` (ADR 0017). No token is stored in the repo.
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

A deployed Dive is private to `svc_pipeline` unless `grants` names readers. The manifest grants the placeholder user `adp-owner-placeholder`. CI replaces it with the secret `ADP_OWNER_USER`, so the owner can open the Dives. CI removes both values from the PR comment.

CI deploys a package only if it holds Dives and nothing else, and every Dive reads `marts_share` only. The token can write `raw` and `analytics`, so this check keeps Flights, shares and grants out of these workflows.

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
2. In **Settings > Environments**, create `motherduck-production`. The name must match `environment` in `motherduck.yml`.
3. Add three environment secrets:
   - `MOTHERDUCK_TOKEN`: the `svc_pipeline` token.
   - `MARTS_SHARE_URL`: the URL from step 1.
   - `ADP_OWNER_USER`: your MotherDuck username, the same value as in `~/.config/adp/prod.env`. It already has read access to `marts_share`. It cannot hold a quote, comma, bracket, colon or newline.
4. For the first prod deploy, open **Actions > dives > Run workflow** on `main`. Later merges to `main` deploy without this step.

Preview and prod use the same environment, because CLI 0.14.0 needs that when there is no `staging` target. So the environment cannot be limited to `main`. The prod job runs only on `main`. GitHub gives no environment secrets to `pull_request` runs from a fork. Every collaborator with write access can still run a preview with the write token, so give write access only to people you trust.

## Retire a Dive

Deleting `dives/<name>/` does not delete the production Dive.

1. In a PR, set `deploy: false` on the Dive, or delete the package. Merge it.
2. In MotherDuck, delete the production Dive.
3. Check that no other Dive or link uses it.

## Where to start

Read section 10 of [the plan](../docs/00-plan.md#10-dashboards-as-code-dives-with-review-and-preview). Then read ADR 0017.
