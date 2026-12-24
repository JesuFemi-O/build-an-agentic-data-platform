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
- CI is to deploy both targets as `svc_pipeline`, with the GitHub Environment secret `MOTHERDUCK_TOKEN` (ADR 0017). No token is stored in the repo.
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

The marts share comes from `warehouse/`, not from a package here. Blueprints mounts a share that it does not manage with a literal URL: `- url: md:_share/...` and `alias: marts` ([Dives reference](https://github.com/motherduckdb/motherduck-blueprints/blob/v0.14.0/docs/blueprint-yml-reference.md#dives)). The repo is public, so the manifest holds a placeholder URL with a fake id, and the deploy replaces it with the real URL from a secret.

## Develop a Dive

1. Work on a branch with an agent. See the Dive live on your machine:

   ```bash
   set -a; . ~/.config/adp/reader.env; set +a; make dives-preview NAME=<name>
   ```

   The first run copies the preview app from the CLI to `dives/.dive-preview/` (ignored by git) and runs `npm ci`. It needs Node.js 22.12 or later. The dev server reads data as `svc_reader`, with `MOTHERDUCK_READ_SCALING_TOKEN`. It never gets the write token.
2. Open a PR. CI deploys a preview Dive for a teammate to review.
3. Merge to `main`. CI updates the production Dive.

The Blueprints template asks for a read/write token in the local preview, because a read scaling token cannot attach a share. `svc_reader` attaches `marts` once ([warehouse/README.md](../warehouse/README.md)). It is not yet confirmed that the preview then works with the read scaling token.

After you upgrade `md-blueprints`, delete `dives/.dive-preview/`. The next `make dives-preview` copies the new preview app and runs `npm ci` again.

## Where to start

Read section 10 of [the plan](../docs/00-plan.md#10-dashboards-as-code-dives-with-review-and-preview). Then read ADR 0017.
