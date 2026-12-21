"""The pipeline factory (ADR 0009): join a source instance to a named destination.

Only this module and ledger.py call `dlt.pipeline()`.

Instances are explicit: `[sources.<source>] instances = ["personal", "work"]`.
Without that key the only instance is `default`.

Each instance reads its config from `[sources.<source>.<instance>]` and falls
back to `[sources.<source>]`. All instances load into one dataset, `<source>`,
with one dlt schema, also named `<source>`. A schema per instance would give
several schemas for the same tables, so their column types could drift apart.
The pipeline name holds the instance, so incremental state stays separate.

A destination can load through a staging destination, set in config only:

    [destination.raw_redshift]
    destination_type = "redshift"

    [destination.s3_stage]
    destination_type = "filesystem"

    [ingestion.destinations.raw_redshift]
    staging = "s3_stage"

Without the `ingestion.destinations` key a destination loads directly.
"""

import logging
import re
import time
from collections.abc import Sequence
from datetime import UTC, date, datetime

import dlt
from dlt.common.pipeline import LoadInfo
from dlt.extract import DltSource
from dlt.extract.decorators import DltSourceFactoryWrapper

from ingestion import ledger
from ingestion.sources.registry import SOURCES, SourceSpec

ALL = "all"
DEFAULT_INSTANCE = "default"
# Instance names go into pipeline names, so `__` would make a name ambiguous.
INSTANCE_NAME = re.compile(r"^[a-z][a-z0-9_]*$")

log = logging.getLogger(__name__)


class RunsFailed(RuntimeError):
    """One or more instances failed in `run_all`. `errors` maps instance to error."""

    def __init__(self, source: str, errors: dict[str, Exception]) -> None:
        self.errors = errors
        super().__init__(f"source {source!r}: instances failed: {', '.join(errors)}")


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
    """Return the instances listed in `sources.<source>.instances`, else `default`."""
    if not get_spec(source).instances:
        return [DEFAULT_INSTANCE]
    names = dlt.config.get(f"sources.{source}.instances", list)
    if not names:
        return [DEFAULT_INSTANCE]
    return _check_names(source, [str(n) for n in names])


def _check_names(source: str, names: list[str]) -> list[str]:
    """Raise `ValueError` for a bad or repeated instance name."""
    for name in names:
        if not INSTANCE_NAME.match(name) or "__" in name or name == ALL:
            raise ValueError(
                f"source {source!r}: bad instance name {name!r}. Use lowercase "
                "letters, digits and single underscores, start with a letter, "
                "and do not use 'all'."
            )
    if len(set(names)) != len(names):
        raise ValueError(f"source {source!r}: instance names repeat: {names}")
    return names


def resolve_instances(source: str, instance: str | None) -> list[str]:
    """Expand `all` to every instance. `None` means `default`.

    An instance name that is not configured raises `ValueError`.
    """
    known = list_instances(source)
    if instance == ALL:
        return known
    name = instance or DEFAULT_INSTANCE
    if name not in known:
        raise ValueError(f"source {source!r} has no instance {name!r}. Known: {known}")
    return [name]


def build_source(spec: SourceSpec, instance: str, since: date | None) -> DltSource:
    """Build one source instance.

    A `@dlt.source` function is cloned so it reads `[sources.<source>.<instance>]`
    first and falls back to `[sources.<source>]`. Its schema keeps the source
    name. A plain function gets the instance name and handles it itself.
    """
    build = spec.build
    if isinstance(build, DltSourceFactoryWrapper):
        build = build.clone(name=instance, section=spec.name)
        # clone() rejects a schema whose name differs from `name`, so the
        # schema is set after the clone. dlt reads it when the source is built.
        build.schema = dlt.Schema(spec.name)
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


def _write_ledger(dest: str, record: ledger.RunRecord) -> None:
    """Write the ledger row. A ledger failure never changes the run result."""
    try:
        ledger.write_run(dest, record)
    except Exception as exc:
        log.error(
            "LEDGER WRITE FAILED for %s (run status %s): %s",
            record.pipeline_name,
            record.status,
            _error_text(exc),
        )


def run(
    source: str,
    instance: str | None,
    dest: str,
    resources: Sequence[str] | None = None,
    since: date | None = None,
) -> LoadInfo:
    """Run one pipeline and write one ledger row, also when the run fails."""
    spec = get_spec(source)
    if instance == ALL:
        raise ValueError("run() takes one instance. Use run_all() for 'all'.")
    (instance,) = resolve_instances(source, instance or DEFAULT_INSTANCE)
    name = pipeline_name(source, instance, dest)
    started_at = datetime.now(UTC)
    clock = time.monotonic()
    pipeline = info = error = None
    succeeded = False
    try:
        pipeline = dlt.pipeline(
            name,
            destination=dest,
            staging=ledger.staging_for(dest),
            dataset_name=source,
        )
        ledger.ensure_duckdb_folder(pipeline)
        data = build_source(spec, instance, since)
        if resources:
            data = data.with_resources(*resources)
        info = pipeline.run(data)
        succeeded = True
        return info
    except BaseException as exc:
        error = _error_text(exc)
        raise
    finally:
        record = ledger.RunRecord(
            pipeline_name=name,
            source=source,
            instance=instance,
            destination=dest,
            started_at=started_at,
            duration_s=round(time.monotonic() - clock, 3),
            status="succeeded" if succeeded else "failed",
            error=error,
            rows_by_table=_row_counts(pipeline, started_at),
            load_id=_load_id(info),
        )
        _write_ledger(dest, record)


def run_all(
    source: str,
    instance: str | None,
    dest: str,
    resources: Sequence[str] | None = None,
    since: date | None = None,
) -> list[LoadInfo]:
    """Run each instance that `instance` names. `all` runs every instance.

    A failed instance does not stop the others. At the end, `RunsFailed` names
    every failed instance.
    """
    infos: list[LoadInfo] = []
    errors: dict[str, Exception] = {}
    for name in resolve_instances(source, instance):
        try:
            infos.append(run(source, name, dest, resources=resources, since=since))
        except Exception as exc:
            errors[name] = exc
    if errors:
        raise RunsFailed(source, errors) from next(iter(errors.values()))
    return infos
