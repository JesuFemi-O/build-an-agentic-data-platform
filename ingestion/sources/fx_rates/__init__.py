"""The fx_rates source: daily rates to NGN (ADR 0031, ADR 0020).

Two resources load into `raw.fx_rates`:

- `rates` calls Frankfurter v2 with dlt's core `rest_api` source.
- `manual_rates` reads `manual_rates.csv` with dlt's core `filesystem` source.

All keys come from `[sources.fx_rates]`. No key or secret is needed.
"""

from collections.abc import Iterator
from datetime import date
from typing import Any

import dlt
from dlt.extract import DltResource, DltSource
from dlt.sources.filesystem import filesystem, read_csv_duckdb

from ingestion.sources.fx_rates.rates import rates

MANUAL_GLOB = "manual_rates.csv"
# A CSV with whole-number rates must not make `rate` a bigint, then a variant.
COLUMNS = {
    "rate_date": {"data_type": "date"},
    "base": {"data_type": "text"},
    "quote": {"data_type": "text"},
    "rate": {"data_type": "double"},
    "source": {"data_type": "text"},
}


def manual_rates(bucket_url: str) -> DltResource:
    """Return the `manual_rates` resource.

    A human adds rows to the CSV for rates that the API misses or gets wrong.
    Columns are `rate_date`, `base`, `quote` and `rate`. The resource replaces
    its table on every run, so a row deleted from the CSV also leaves `raw`.
    """
    files = filesystem(bucket_url=bucket_url, file_glob=MANUAL_GLOB)
    rows = files | read_csv_duckdb()

    @dlt.resource(name="manual_rates", write_disposition="replace", columns=COLUMNS)
    def _manual_rates() -> Iterator[Any]:
        # dlt creates and empties the table even when the CSV has no rows,
        # so dbt can always read `fx_rates.manual_rates`.
        yield dlt.mark.materialize_table_schema()
        for row in rows:
            yield {**row, "source": "manual"}

    return _manual_rates()


@dlt.source(name="fx_rates")
def fx_rates(
    profile: str | None = None,
    since: date | None = None,
    base_url: str = dlt.config.value,
    currencies: list[str] = dlt.config.value,
    start_date: str = "2021-01-01",
    manual_bucket_url: str = dlt.config.value,
) -> DltSource:
    """Load `rates` and `manual_rates`.

    `profile` is part of the registry contract. This source has one profile.
    `since` starts `rates` at that date and ignores the loaded state.
    """
    api = rates(base_url, currencies, start_date, since)
    api.apply_hints(columns=COLUMNS)
    return api, manual_rates(manual_bucket_url)
