"""The pipeline factory (ADR 0009): join a source instance to a named destination.

Only this module and ledger.py call `dlt.pipeline()`.
"""

import time
from collections.abc import Mapping, Sequence
from datetime import UTC, date, datetime
from typing import Any

import dlt
from dlt.common.configuration.container import Container
from dlt.common.configuration.specs.pluggable_run_context import PluggableRunContext
from dlt.common.pipeline import LoadInfo
from dlt.extract import DltSource
from dlt.extract.decorators import DltSourceFactoryWrapper

from ingestion import ledger
from ingestion.sources.registry import SOURCES, SourceSpec

ALL = "all"
DEFAULT_INSTANCE = "default"


def pipeline_name(source: str, instance: str, dest: str) -> str:
    """Return the pipeline name. dlt keeps incremental state under this name."""
    return f"{source}__{instance}__{dest}"


def get_spec(source: str) -> SourceSpec:
    """Return the registered spec for a source, or raise a clear error."""
    try:
        return SOURCES[source]
    except KeyError:
        raise ValueError(
            f"unknown source {source!r}. Registered: {sorted(SOURCES)}"
        ) from None


def list_instances(source: str) -> list[str]:
    """Return the instance names configured under `[sources.<source>]`.

    An instance is a sub-table. Scalar keys are defaults that all instances share.
    Instances set only in environment variables are not found.
    """
    if not get_spec(source).instances:
        return [DEFAULT_INSTANCE]
    providers = Container()[PluggableRunContext].providers.providers
    found: set[str] = set()
    for provider in providers:
        value, _ = provider.get_value(source, Any, None, "sources")
        if isinstance(value, Mapping):
            found.update(k for k, v in value.items() if isinstance(v, Mapping))
    return sorted(found)


def resolve_instances(source: str, instance: str | None) -> list[str]:
    """Expand `all` to every configured instance. `None` means the default."""
    if instance == ALL:
        names = list_instances(source)
        if not names:
            raise ValueError(f"source {source!r} has no instances in config")
        return names
    return [instance or DEFAULT_INSTANCE]


def build_source(spec: SourceSpec, instance: str, since: date | None) -> DltSource:
    """Build one source instance.

    A `@dlt.source` function is cloned so it reads `[sources.<source>.<instance>]`
    first and falls back to `[sources.<source>]`. A plain function gets the
    instance name and handles it itself.
    """
    build = spec.build
    if isinstance(build, DltSourceFactoryWrapper):
        build = build.clone(name=instance, section=spec.name)
    return build(instance, since)


def _row_counts(pipeline: dlt.Pipeline | None, since: datetime) -> dict[str, int]:
    """Return rows per data table from this run's normalize step.

    `last_trace` survives from earlier runs, so a trace older than `since` is ignored.
    """
    trace = pipeline.last_trace if pipeline else None
    if trace is None or trace.started_at < since:
        return {}
    info = trace.last_normalize_info
    counts = info.row_counts if info else {}
    return {t: n for t, n in counts.items() if not t.startswith("_dlt")}


def _load_id(info: LoadInfo | None) -> str | None:
    return info.loads_ids[0] if info and info.loads_ids else None


def _error_text(exc: BaseException) -> str:
    return f"{type(exc).__name__}: {exc}"[:2000]


def run(
    source: str,
    instance: str | None,
    dest: str,
    resources: Sequence[str] | None = None,
    since: date | None = None,
) -> LoadInfo:
    """Run one pipeline and write one ledger row, also when the run fails."""
    spec = get_spec(source)
    instance = instance or DEFAULT_INSTANCE
    name = pipeline_name(source, instance, dest)
    started_at = datetime.now(UTC)
    clock = time.monotonic()
    pipeline = None
    info = None
    error = None
    try:
        pipeline = dlt.pipeline(name, destination=dest, dataset_name=source)
        ledger.ensure_duckdb_folder(pipeline)
        data = build_source(spec, instance, since)
        if resources:
            data = data.with_resources(*resources)
        info = pipeline.run(data)
        return info
    except Exception as exc:
        error = _error_text(exc)
        raise
    finally:
        ledger.write_run(
            dest,
            ledger.RunRecord(
                pipeline_name=name,
                source=source,
                instance=instance,
                destination=dest,
                started_at=started_at,
                duration_s=round(time.monotonic() - clock, 3),
                status="failed" if error else "succeeded",
                error=error,
                rows_by_table=_row_counts(pipeline, started_at),
                load_id=_load_id(info),
            ),
        )


def run_all(
    source: str,
    instance: str | None,
    dest: str,
    resources: Sequence[str] | None = None,
    since: date | None = None,
) -> list[LoadInfo]:
    """Run each instance that `instance` names. `all` runs every instance."""
    return [
        run(source, name, dest, resources=resources, since=since)
        for name in resolve_instances(source, instance)
    ]
