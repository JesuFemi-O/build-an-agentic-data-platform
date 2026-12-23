"""The `adp` command line (ADR 0027): a thin layer over the factory and the ledger.

It never prints credentials. Errors show the exception text only.
"""

import json
import logging
import os
from collections.abc import Mapping
from datetime import date
from typing import Annotated, Any

import typer
from dlt.common.configuration.container import Container
from dlt.common.configuration.specs.pluggable_run_context import PluggableRunContext
from dotenv import dotenv_values

from ingestion import config_errors, factory, ledger, logs
from ingestion.sources.registry import SOURCES

# The folder of the `.env` file that `adp` loads: the repo root.
ENV_DIR = ledger.ROOT
# The prod write token. `adp` takes it from the shell only (ADR 0033).
SHELL_ONLY = "MOTHERDUCK_TOKEN"

log = logging.getLogger(__name__)

app = typer.Typer(
    help="Run and inspect the data platform pipelines.", no_args_is_help=True
)


def _config_tables(key: str, *sections: str) -> list[Mapping[str, Any]]:
    """Return the `key` table from each config provider that has one."""
    providers = Container()[PluggableRunContext].providers.providers
    values = (p.get_value(key, Any, None, *sections)[0] for p in providers)
    return [v for v in values if isinstance(v, Mapping)]


def destinations() -> list[str]:
    """Return the names of `[destination.<name>]` tables that set `destination_type`.

    A name used as a `staging` value under `[ingestion.destinations.*]` is not
    a target. Only the names are kept. Destinations set only in environment
    variables are not found.
    """
    named: set[str] = set()
    for table in _config_tables("destination"):
        named.update(
            k
            for k, v in table.items()
            if isinstance(v, Mapping) and "destination_type" in v
        )
    staging: set[str] = set()
    for table in _config_tables("destinations", "ingestion"):
        staging.update(
            str(v["staging"])
            for v in table.values()
            if isinstance(v, Mapping) and "staging" in v
        )
    return sorted(named - staging)


def _check_dest(dest: str) -> str:
    known = destinations()
    if dest not in known:
        raise typer.BadParameter(f"unknown destination {dest!r}. Configured: {known}")
    return dest


def _fail(message: str) -> typer.Exit:
    typer.echo(f"error: {message}", err=True)
    return typer.Exit(code=1)


def _cause(exc: BaseException) -> str:
    return config_errors.short_message(exc) or f"{type(exc).__name__}: {exc}"


def _load_env() -> None:
    """Load `.env` only, never `.env.prod`. A variable already set wins."""
    for name, value in dotenv_values(ENV_DIR / ".env", interpolate=False).items():
        if name.upper() == SHELL_ONLY:
            log.warning("skipped %s in .env: it must not be there (ADR 0033)", name)
        elif value is not None:
            os.environ.setdefault(name, value)


@app.callback()
def main(
    log_level: Annotated[
        logs.Level, typer.Option(help="How much to log: warning, info or debug.")
    ] = logs.Level.info,
) -> None:
    """Run and inspect the data platform pipelines."""
    logs.configure(log_level)
    _load_env()


def _summary(info: Any) -> str:
    """One line for a finished pipeline. It holds names and ids only."""
    name = info.pipeline.pipeline_name
    ids = ",".join(info.loads_ids) or "none"
    return f"ok: {name} load_id={ids} dataset={info.dataset_name}"


@app.command()
def run(  # noqa: PLR0913 - each argument is one CLI option
    source: Annotated[str, typer.Argument(help="Source name. See `adp sources`.")],
    dest: Annotated[
        str,
        typer.Option(
            help="Named destination from `[destination.*]` in config.",
            callback=_check_dest,
        ),
    ] = "raw_dev",
    profile: Annotated[
        str | None, typer.Option(help="Profile name, or `all` for every profile.")
    ] = None,
    resources: Annotated[
        str | None, typer.Option(help="Comma-separated resources.")
    ] = None,
    since: Annotated[
        str | None, typer.Option(help="Load items from this date, YYYY-MM-DD.")
    ] = None,
    progress: Annotated[
        logs.Progress | None,
        typer.Option(help="Progress output. Default: the source's config, else log."),
    ] = None,
    as_json: Annotated[
        bool, typer.Option("--json", help="Print the full load info as JSON.")
    ] = False,
) -> None:
    """Run a source into a destination. Writes one ledger row per profile."""
    try:
        factory.get_spec(source)
        since_date = date.fromisoformat(since) if since else None
        names = (
            [r.strip() for r in resources.split(",") if r.strip()]
            if resources
            else None
        )
        infos = factory.run_all(
            source,
            profile,
            dest,
            resources=names,
            since=since_date,
            progress=progress.value if progress else None,
        )
    except factory.RunsFailed as exc:
        causes = "".join(f"\n{n}: {_cause(e)}" for n, e in exc.errors.items())
        raise _fail(f"{exc}{causes}") from exc
    except ValueError as exc:
        raise _fail(str(exc)) from exc
    except Exception as exc:
        raise _fail(_cause(exc)) from exc
    if as_json:
        typer.echo(json.dumps([i.asdict() for i in infos], default=str, indent=2))
        return
    for info in infos:
        typer.echo(_summary(info))
    typer.echo(f"ok: {len(infos)} run(s) of {source} into {dest}")


@app.command()
def sources() -> None:
    """List registered sources."""
    for spec in sorted(SOURCES.values(), key=lambda s: s.name):
        typer.echo(f"{spec.name}\t{spec.kind}\tprofiles={str(spec.profiles).lower()}")


@app.command()
def runs(
    last: Annotated[int, typer.Option(min=1, help="How many runs to show.")] = 10,
    dest: Annotated[
        str,
        typer.Option(
            help="Named destination from `[destination.*]` in config.",
            callback=_check_dest,
        ),
    ] = "raw_dev",
) -> None:
    """Show the newest runs from the run ledger, newest first."""
    try:
        rows = ledger.read_runs(dest, last=last)
    except Exception as exc:
        raise _fail(f"cannot read the run ledger: {_cause(exc)}") from exc
    for row in rows:
        typer.echo(json.dumps(row, default=str))
