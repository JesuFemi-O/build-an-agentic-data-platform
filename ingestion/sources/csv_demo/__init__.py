"""The csv_demo source: CSV files read with dlt's core filesystem source (ADR 0020).

It proves the source contract with no custom code. `filesystem` lists the
files, `read_csv_duckdb` reads each one, and rows merge on `(file_name, id)`.
`id` must be unique within one file. The same `id` in two files loads as two rows.
`bucket_url` and `file_glob` come from `[sources.csv_demo]`. The bucket can be
a local folder or a cloud bucket.
"""

from datetime import date

import dlt
from dlt.extract import DltSource
from dlt.sources.filesystem import filesystem, read_csv_duckdb


def _name_file(row: dict) -> dict:
    """Rename the `filename` column that `read_csv_duckdb` adds to `file_name`."""
    row["file_name"] = row.pop("filename")
    return row


@dlt.source(name="csv_demo")
def csv_demo(
    profile: str | None = None,
    since: date | None = None,
    bucket_url: str = dlt.config.value,
    file_glob: str = "*.csv",
) -> DltSource:
    """Load every CSV file that matches `file_glob` under `bucket_url`.

    `profile` and `since` are part of the registry contract. This source has
    one profile and reads whole files, so it ignores both.
    """
    files = filesystem(bucket_url=bucket_url, file_glob=file_glob)
    rows = (files | read_csv_duckdb(filename=True)).with_name("rows")
    rows.add_map(_name_file)
    rows.apply_hints(primary_key=("file_name", "id"), write_disposition="merge")
    return rows
