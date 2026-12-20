# CLAUDE.md

The shared rules for all coding agents are in AGENTS.md. Follow them:

@AGENTS.md

## Claude Code specifics

- Project plugins (dbt and MotherDuck skills) are enabled in `.claude/settings.json`. Accept the workspace trust prompt to load them.
- MCP servers are in `.mcp.json`. They read tokens from environment variables; if a server fails to start, tell the human which variable is missing instead of asking for its value.
- Use the `dlt-pipelines` skill for anything under `ingestion/`.
- Prefer the read-only `duckdb-dev` and `motherduck-reader` MCP servers for exploring data.
