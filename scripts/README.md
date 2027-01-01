# Scripts

## What lives here

Small shell scripts that start tools for agents. A script here never holds a secret and never prints one.

## How it is organised

| File | What it does |
| --- | --- |
| `mcp-reader.sh` | Starts the `motherduck-reader` MCP server from `.mcp.json` as `svc_reader`. It reads only `marts_share` ([ADR 0011](../docs/decisions/access/0011-least-privilege-service-accounts-and-shares.md)). |

The MotherDuck free plan has no read scaling, so `svc_reader` has a normal read/write token (#176). The variable keeps its old name, `MOTHERDUCK_READ_SCALING_TOKEN`.

`mcp-reader.sh` takes the reader token from `MOTHERDUCK_READ_SCALING_TOKEN` if it is set. Otherwise it reads that variable from `~/.config/adp/reader.env`. Set `ADP_READER_ENV` to use another file. The script refuses to start in these cases ([ADR 0033](../docs/decisions/access/0033-agents-cannot-reach-prod.md)):

- `MOTHERDUCK_TOKEN` or `motherduck_token`, in any case, is set in the shell.
- The token file name contains `prod` in any case, for example `Prod.env`, or the file links to one.
- The token file sets `MOTHERDUCK_TOKEN`.

The server gets only `HOME`, `PATH`, `TMPDIR`, `USER`, `LOGNAME`, the locale and the token. So an `MCP_*` flag in the shell, such as `MCP_READ_WRITE`, does not reach it. The server runs with `--read-write`, because in read-only mode 1.1.1 refuses any token that is not a read scaling token. Grants, not the token type, keep the agent to the marts. `svc_reader` sees only `marts_share`, and a share is read-only. It can write only to databases that it owns. A later `make prod-check` fails if one of them still holds data. SaaS mode keeps the server off local files ([ADR 0034](../docs/decisions/warehouse/0034-marts-database.md)).

**Known gap.** The launcher checks variable names, not whose token it is. Say a write token, for example of `svc_pipeline`, goes in `reader.env` under the name `MOTHERDUCK_READ_SCALING_TOKEN`. The server then starts read/write with that token, with write access to `raw`, `analytics` and `marts`. Before the free plan, the read-only server refused such a token. After each change to `reader.env`, run `make prod-check` with the same file. It fails if the token can see `raw` or `analytics`:

```bash
set -a; . ~/.config/adp/reader.env; set +a; make prod-check
```

## Where to start

Put `MOTHERDUCK_READ_SCALING_TOKEN=...` in `~/.config/adp/reader.env`. Run `chmod 600` on it. Then restart Claude Code. `/mcp` shows the server as connected before it uses the token, so run a query, for example `select 1`, to check the token. `tests/test_mcp_reader.py` tests the script with fake tokens.
