"""The `adp` command line (ADR 0027): a thin layer over the factory and the ledger.

It never prints credentials. Errors show the exception text only.
"""

import json
from collections.abc import Mapping
from datetime import date
from typing import Annotated, Any

import typer
from dlt.common.configuration.container import Container
from dlt.common.configuration.specs.pluggable_run_context import PluggableRunContext

from ingestion import factory, ledger
from ingestion.sources.registry import SOURCES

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
    return f"{type(exc).__name__}: {exc}"


@app.command()
def run(
    source: Annotated[str, typer.Argument(help="Source name. See `adp sources`.")],
    dest: Annotated[
        str,
        typer.Option(
            help="Named destination from `[destination.*]` in config.",
            callback=_check_dest,
        ),
    ] = "raw_dev",
    instance: Annotated[
        str | None, typer.Option(help="Instance name, or `all` for every instance.")
    ] = None,
    resources: Annotated[
        str | None, typer.Option(help="Comma-separated resources.")
    ] = None,
    since: Annotated[
        str | None, typer.Option(help="Load items from this date, YYYY-MM-DD.")
    ] = None,
) -> None:
    """Run a source into a destination. Writes one ledger row per instance."""
    try:
        factory.get_spec(source)
        since_date = date.fromisoformat(since) if since else None
        names = (
            [r.strip() for r in resources.split(",") if r.strip()]
            if resources
            else None
        )
        infos = factory.run_all(
            source, instance, dest, resources=names, since=since_date
        )
    except factory.RunsFailed as exc:
        causes = "; ".join(f"{n}: {_cause(e)}" for n, e in exc.errors.items())
        raise _fail(f"{exc} ({causes})") from exc
    except ValueError as exc:
        raise _fail(str(exc)) from exc
    except Exception as exc:
        raise _fail(_cause(exc)) from exc
    typer.echo(f"ok: {len(infos)} run(s) of {source} into {dest}")


@app.command()
def sources() -> None:
    """List registered sources."""
    for spec in sorted(SOURCES.values(), key=lambda s: s.name):
        typer.echo(f"{spec.name}\t{spec.kind}\tinstances={str(spec.instances).lower()}")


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
