# CLAUDE.md

The shared rules for all coding agents are in AGENTS.md. Follow them:

@AGENTS.md

## Claude Code specifics

- Project plugins (dbt and MotherDuck skills) are enabled in `.claude/settings.json`. Accept the workspace trust prompt to load them.
- MCP servers are in `.mcp.json`. Most of them read tokens from environment variables; if a server fails to start, tell the human which variable is missing instead of asking for its value.
- `motherduck-reader` starts with `scripts/mcp-reader.sh`. It reads `MOTHERDUCK_READ_SCALING_TOKEN` from the shell or from `~/.config/adp/reader.env`. It reads the prod `marts` only, as `svc_reader`. Never read that file or print the token.
- `duckdb-dev` reads `data/analytics.duckdb` and attaches `data/marts.duckdb` as `marts`, read-only. It needs `make dbt-build` to have made `data/marts.duckdb`.
- Use the `dlt-pipelines` skill for anything under `ingestion/`.
- Prefer the read-only `duckdb-dev` and `motherduck-reader` MCP servers for exploring data.
