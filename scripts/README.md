# Scripts

## What lives here

Small shell scripts that start tools for agents. A script here never holds a secret and never prints one.

## How it is organised

| File | What it does |
| --- | --- |
| `mcp-reader.sh` | Starts the `motherduck-reader` MCP server from `.mcp.json` as `svc_reader`, read-only ([ADR 0011](../docs/decisions/access/0011-least-privilege-service-accounts-and-shares.md)). |

`mcp-reader.sh` takes the read scaling token from `MOTHERDUCK_READ_SCALING_TOKEN` if it is set. Otherwise it reads that variable from `~/.config/adp/reader.env`. Set `ADP_READER_ENV` to use another file. The script refuses to start in these cases ([ADR 0033](../docs/decisions/access/0033-agents-cannot-reach-prod.md)):

- `MOTHERDUCK_TOKEN` or `motherduck_token`, in any case, is set in the shell.
- The token file name contains `prod` in any case, for example `Prod.env`, or the file links to one.
- The token file sets `MOTHERDUCK_TOKEN`.

The server gets only `HOME`, `PATH`, `TMPDIR`, `USER`, `LOGNAME`, the locale and the token. So an `MCP_*` flag in the shell, such as `MCP_READ_WRITE`, does not reach it. The server runs read-only, its default. In that mode it refuses a read/write token. `svc_reader` sees only `marts_share` ([ADR 0034](../docs/decisions/warehouse/0034-marts-database.md)).

## Where to start

Put `MOTHERDUCK_READ_SCALING_TOKEN=...` in `~/.config/adp/reader.env`. Run `chmod 600` on it. Then restart Claude Code. `/mcp` shows the server as connected before it uses the token, so run a query, for example `select 1`, to check the token. `tests/test_mcp_reader.py` tests the script with fake tokens.
