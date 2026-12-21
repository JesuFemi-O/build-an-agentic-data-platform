"""The `adp` command line (ADR 0027): a thin layer over the factory and the ledger.

It never prints credentials. Errors show the exception text only.
"""

import json
from datetime import date
from typing import Annotated

import typer

from ingestion import factory, ledger
from ingestion.sources.registry import SOURCES

# Keep in step with the [destination.*] tables in .dlt/config.toml.
DESTINATIONS = ("raw_dev", "raw_prod")

app = typer.Typer(
    help="Run and inspect the data platform pipelines.", no_args_is_help=True
)


def _check_dest(dest: str) -> str:
    if dest not in DESTINATIONS:
        raise typer.BadParameter(
            f"unknown destination {dest!r}. Use one of {DESTINATIONS}"
        )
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
            help="Named destination: raw_dev or raw_prod.", callback=_check_dest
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
            help="Named destination: raw_dev or raw_prod.", callback=_check_dest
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
