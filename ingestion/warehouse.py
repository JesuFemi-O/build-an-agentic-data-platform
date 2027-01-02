"""Apply the warehouse SQL as svc_pipeline and check it as svc_reader (ADR 0011, 0034).

From the repo root, in a shell that holds the prod tokens:

    uv run python -m ingestion.warehouse apply [--only databases]
    uv run python -m ingestion.warehouse check

Only a human runs these, against MotherDuck. The commands never print a
token or a share URL. `check` prints table names and row counts only.
"""

import os
from pathlib import Path
from typing import Annotated, Any

import duckdb
import typer

SQL_DIR = Path(__file__).resolve().parent.parent / "warehouse"
WRITE_TOKEN = "MOTHERDUCK_TOKEN"
READ_TOKEN = "MOTHERDUCK_READ_SCALING_TOKEN"
SHARE = "marts_share"
# The reader attaches the share under the name of its source database, so
# `marts.main.fct_orders` reads the same for the reader as for dbt.
SHARE_ALIAS = "marts"
# A share URL holds the share name: md:_share/<share>/<id>. It does not name
# the source database, so check_boundary checks what the share holds.
SHARE_URL_PREFIX = f"md:_share/{SHARE}/"
# dbt writes every marts model to the `main` schema of `marts`.
MARTS_SCHEMA = "main"
MARTS_PREFIXES = ("fct_", "dim_", "mart_")
# The reader must never see these databases.
PRIVATE_DATABASES = ("raw", "analytics")
# MotherDuck gives every account the public `sample_data` share. It holds no
# project data, so the reader may see it.
SAMPLE_SHARE = "sample_data"
# The org owner's MotherDuck username. It stays out of the public repo, so
# `apply` reads it from the environment and grants the share to it as well.
OWNER_USER = "ADP_OWNER_USER"
# DuckDB's and MotherDuck's own catalogs. They hold no project data.
BUILTIN_DATABASES = ("memory", "system", "temp", "md_information_schema")

app = typer.Typer(help="Apply and check the MotherDuck access SQL.")


class CheckFailed(Exception):
    """The reader sees too much, or too little."""


def sql_files(only: str | None = None) -> list[Path]:
    """Return the SQL files in run order. `only` keeps one, by name without prefix."""
    files = sorted(SQL_DIR.glob("*.sql"))
    if only is None:
        return files
    picked = [f for f in files if f.stem.split("_", 1)[-1] == only]
    if not picked:
        names = [f.stem.split("_", 1)[-1] for f in files]
        raise typer.BadParameter(f"no SQL file {only!r}. Known: {names}")
    return picked


def split_statements(text: str) -> list[str]:
    """Split a SQL file into statements. Full-line `--` comments are removed."""
    lines = [ln for ln in text.splitlines() if not ln.lstrip().startswith("--")]
    parts = "\n".join(lines).split(";")
    return [p.strip() for p in parts if p.strip()]


def owner_grant() -> str | None:
    """Return the grant of the share to ADP_OWNER_USER, or None if it is unset.

    The name is double-quoted, because usernames can hold `@` or `.`.
    """
    user = os.environ.get(OWNER_USER, "").strip()
    if not user:
        return None
    if '"' in user or ";" in user:
        raise CheckFailed(f"{OWNER_USER} holds a quote or `;`, so it is not a username")
    return f'grant read on share {SHARE} to user "{user}"'


def read_token(name: str) -> str:
    """Return the token in env var `name`. The error names the variable only."""
    token = os.environ.get(name, "").strip()
    if not token:
        raise CheckFailed(f"set {name} in your shell (see warehouse/README.md)")
    if "'" in token:
        raise CheckFailed(f"{name} holds a quote character, so it is not a token")
    return token


def connect(token: str) -> Any:
    """Open the MotherDuck workspace with `token`.

    The token goes in a setting, not in the connection string. The setting
    must be set after the extension loads and before `md:` is attached.
    """
    con = duckdb.connect()
    con.execute("install motherduck")
    con.execute("load motherduck")
    try:
        con.execute(f"set motherduck_token = '{token}'")
    except duckdb.Error:
        # The error text can repeat the statement, so it is not shown.
        raise CheckFailed("MotherDuck did not accept the token setting") from None
    con.execute("attach 'md:'")
    return con


def apply_sql(con: Any, files: list[Path]) -> list[tuple[str, int]]:
    """Run each statement of each file in order. Return (file, statements run)."""
    done = []
    for path in files:
        statements = split_statements(path.read_text())
        for statement in statements:
            con.execute(statement)
        done.append((path.name, len(statements)))
    return done


def share_url(con: Any) -> str:
    """Return the URL of the reader's only share. Fail on any other share.

    A second share, for example of `analytics`, could expose staging data,
    so the reader must hold `marts_share` of `marts` and nothing else. Only
    the public `sample_data` share is allowed too.
    """
    rows = con.execute(
        "select name, url from md_information_schema.shared_with_me order by all"
    ).fetchall()
    others = [name for name, _ in rows if name not in (SHARE, SAMPLE_SHARE)]
    if others:
        raise CheckFailed(f"the reader has other shares: {others}")
    urls = [url for name, url in rows if name == SHARE]
    if not urls:
        raise CheckFailed(f"the reader has no grant on {SHARE}. Run `apply` first")
    url = urls[0]
    if not url.startswith(SHARE_URL_PREFIX):
        raise CheckFailed(
            f"{SHARE} has an unexpected URL. Expected {SHARE_URL_PREFIX}<id>"
        )
    return url


def _databases(con: Any) -> dict[str, str | None]:
    rows = con.execute("select database_name, path from duckdb_databases()")
    return dict(rows.fetchall())


def attach_share(con: Any) -> None:
    """Attach the share as `marts` if the reader has not attached it yet.

    A read/write reader token attaches it here. A read scaling token cannot
    attach, so it needs a read/write attach once (see warehouse/README.md).
    """
    url = share_url(con)
    attached = _databases(con)
    if SHARE_ALIAS in attached:
        path = attached[SHARE_ALIAS] or ""
        # An old URL stops working after the owner recreates the share.
        if path.startswith("md:_share/") and path != url:
            raise CheckFailed(
                f"`{SHARE_ALIAS}` is attached from an old URL of {SHARE}. "
                "Detach it, then attach the new URL with a read/write token "
                "of svc_reader"
            )
        return
    try:
        con.execute(f"attach '{url}' as {SHARE_ALIAS}")
    except duckdb.Error as error:
        raise CheckFailed(
            f"could not attach {SHARE} as {SHARE_ALIAS}: {type(error).__name__}. "
            "Attach it once with a read/write token of svc_reader"
        ) from None


def visible_tables(con: Any, database: str) -> list[tuple[str, str]]:
    """Return (schema, table) for every table and view in `database`."""
    query = """
        select schema_name, table_name from duckdb_tables() where database_name = ?
        union
        select schema_name, view_name from duckdb_views()
        where database_name = ? and not internal
        order by all
    """
    return con.execute(query, [database, database]).fetchall()


def _non_empty_databases(con: Any, names: set[str]) -> list[str]:
    """Return the databases in `names` that hold a table or a view."""
    return sorted(name for name in names if visible_tables(con, name))


def check_databases(con: Any) -> None:
    """Fail if the reader sees `raw`, `analytics` or another database with data.

    The account's own default database (for example `my_db`) is allowed only
    while it is empty. `marts` and `sample_data` are allowed.
    """
    attached = set(_databases(con))
    seen = sorted(set(PRIVATE_DATABASES) & attached)
    if seen:
        raise CheckFailed(f"the reader can see the databases {seen}")
    allowed = {SHARE_ALIAS, SAMPLE_SHARE, *BUILTIN_DATABASES}
    filled = _non_empty_databases(con, attached - allowed)
    if filled:
        raise CheckFailed(f"the reader can see other databases with data: {filled}")


def check_boundary(con: Any) -> list[str]:
    """Return the marts tables. Fail if the reader sees more than the marts."""
    check_databases(con)
    tables = visible_tables(con, SHARE_ALIAS)
    leaked = sorted(
        f"{schema}.{table}"
        for schema, table in tables
        if schema != MARTS_SCHEMA or not table.startswith(MARTS_PREFIXES)
    )
    if leaked:
        raise CheckFailed(f"the share holds tables that are not marts: {leaked}")
    if not tables:
        raise CheckFailed(f"the share holds no tables in {SHARE_ALIAS}")
    return [table for _, table in tables]


def count_rows(con: Any, tables: list[str]) -> list[tuple[str, int]]:
    """Return (table, row count) for each marts table in the share."""
    counts = []
    for table in tables:
        name = f'{SHARE_ALIAS}.{MARTS_SCHEMA}."{table}"'
        (count,) = con.execute(f"select count(*) from {name}").fetchone()
        counts.append((table, count))
    return counts


@app.command()
def apply(
    only: Annotated[
        str | None, typer.Option(help="Run one file, for example `databases`.")
    ] = None,
) -> None:
    """Run the warehouse SQL as svc_pipeline (token in MOTHERDUCK_TOKEN)."""
    files = sql_files(only)
    try:
        grant = owner_grant() if only is None else None
        con = connect(read_token(WRITE_TOKEN))
        done = apply_sql(con, files)
        if grant:
            con.execute(grant)
            done.append((OWNER_USER, 1))
    except (CheckFailed, duckdb.Error) as error:
        typer.echo(f"apply failed: {error}", err=True)
        raise typer.Exit(1) from None
    for name, count in done:
        typer.echo(f"{name}: {count} statement(s)")


@app.command()
def check() -> None:
    """Read the share as svc_reader (its token is in MOTHERDUCK_READ_SCALING_TOKEN)."""
    # Never fall back to the write token: only the reader token may connect.
    os.environ.pop(WRITE_TOKEN, None)
    os.environ.pop(WRITE_TOKEN.lower(), None)
    try:
        con = connect(read_token(READ_TOKEN))
        attach_share(con)
        counts = count_rows(con, check_boundary(con))
    except (CheckFailed, duckdb.Error) as error:
        typer.echo(f"check failed: {error}", err=True)
        raise typer.Exit(1) from None
    for table, count in counts:
        typer.echo(f"{SHARE_ALIAS}.{table}: {count} rows")
    hidden = " or ".join(f"`{d}`" for d in PRIVATE_DATABASES)
    typer.echo(f"ok: the reader sees {len(counts)} marts table(s) and no {hidden}")


if __name__ == "__main__":
    app()
