"""The run ledger (ADR 0009): one row per run in `_ops.runs` of each destination.

A second pipeline writes the ledger, so the ledger never shares state with a
data pipeline.
"""

import json
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

import dlt
from dlt.destinations.exceptions import DatabaseUndefinedRelation

ROOT = Path(__file__).resolve().parents[1]
DATASET = "_ops"
TABLE = "runs"
COLUMNS = (
    "pipeline_name",
    "source",
    "profile",
    "destination",
    "started_at",
    "duration_s",
    "status",
    "error",
    "rows_by_table",
    "load_id",
)
# Hints keep nullable columns in the table from the first row, and keep
# rows_by_table as one JSON column instead of a nested table.
HINTS: dict[str, Any] = {
    "started_at": {"data_type": "timestamp", "nullable": False},
    "duration_s": {"data_type": "double", "nullable": False},
    "error": {"data_type": "text", "nullable": True},
    "rows_by_table": {"data_type": "json", "nullable": True},
    "load_id": {"data_type": "text", "nullable": True},
}

Status = Literal["succeeded", "failed"]


@dataclass(frozen=True)
class RunRecord:
    """One ledger row."""

    pipeline_name: str
    source: str
    profile: str
    destination: str
    started_at: datetime
    duration_s: float
    status: Status
    error: str | None = None
    rows_by_table: dict[str, int] = field(default_factory=dict)
    load_id: str | None = None


def ensure_duckdb_folder(pipeline: dlt.Pipeline) -> None:
    """Create the parent folder of a DuckDB file. DuckDB does not create it."""
    if not pipeline.destination.destination_type.endswith(".duckdb"):
        return
    config = pipeline.destination.configuration(None, accept_partial=True)
    database = getattr(config.credentials, "database", None)
    if isinstance(database, str) and database != ":memory:":
        Path(database).parent.mkdir(parents=True, exist_ok=True)


def staging_for(dest: str) -> str | None:
    """Return the staging destination of `dest`, or None if it loads directly.

    The key is `[ingestion.destinations.<dest>] staging = "<named destination>"`.
    It is a project section because dlt does not read a `staging` key inside
    `[destination.<dest>]`.
    """
    return dlt.config.get(f"ingestion.destinations.{dest}.staging", str)


def pipelines_dir() -> str:
    """Return the repo's folder for dlt pipeline state: `<repo>/data/pipelines/`.

    It follows the repo, not the current folder. dlt defaults to
    `~/.dlt/pipelines/`, which every checkout shares. dlt also records the
    folder of the first run, and resolves a relative database path against it.
    With an empty folder dlt restores the state (cursors) from the destination.
    """
    return str(ROOT / "data" / "pipelines")


def ledger_pipeline(dest: str) -> dlt.Pipeline:
    """Return the ledger pipeline for a destination. It uses the same staging."""
    pipeline = dlt.pipeline(
        f"_ops__runs__{dest}",
        pipelines_dir=pipelines_dir(),
        destination=dest,
        staging=staging_for(dest),
        dataset_name=DATASET,
    )
    ensure_duckdb_folder(pipeline)
    return pipeline


def write_run(dest: str, record: RunRecord) -> None:
    """Append one row to `_ops.runs` in the destination."""
    ledger_pipeline(dest).run(
        [asdict(record)],
        table_name=TABLE,
        write_disposition="append",
        columns=HINTS,
    )


def read_runs(dest: str, last: int = 10) -> list[dict[str, Any]]:
    """Return the newest `last` runs, newest first. No runs gives an empty list."""
    pipeline = ledger_pipeline(dest)
    query = (
        f"select {', '.join(COLUMNS)} from {TABLE} "
        f"order by started_at desc limit {int(last)}"
    )
    try:
        with pipeline.sql_client() as client:
            rows = client.execute_sql(query)
    except DatabaseUndefinedRelation:
        return []
    return [_to_dict(row) for row in rows or []]


def _to_dict(row: tuple[Any, ...]) -> dict[str, Any]:
    record = dict(zip(COLUMNS, row, strict=True))
    if isinstance(record["rows_by_table"], str):
        record["rows_by_table"] = json.loads(record["rows_by_table"])
    return record
