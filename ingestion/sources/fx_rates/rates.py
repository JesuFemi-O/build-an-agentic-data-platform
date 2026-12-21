"""The `rates` resource: daily NGN rates from Frankfurter v2 (ADR 0031).

dlt's core `rest_api` source calls `GET /v2/rates` once per currency. The
response is a JSON list of `{date, base, quote, rate}` rows with no paging.
"""

from datetime import date, timedelta

import dlt
from dlt.extract import DltResource
from dlt.sources.rest_api import rest_api_resources

SOURCE_NAME = "frankfurter"
QUOTE = "NGN"
# Each run loads this many days before the newest loaded date again.
LOOKBACK_DAYS = 7


def _rename(row: dict) -> dict:
    """Rename `date` to `rate_date` and tag the row with its source."""
    row["rate_date"] = date.fromisoformat(row.pop("date"))
    row["source"] = SOURCE_NAME
    return row


def _currencies(codes: list[str]) -> DltResource:
    """A parent resource with one row per currency. It is not loaded."""

    @dlt.resource(name="currencies", selected=False)
    def currencies():
        yield [{"code": code} for code in codes]

    return currencies


def _cursor(start_date: str, since: date | None) -> dict:
    """The `from` parameter.

    A normal run reloads the last `LOOKBACK_DAYS` days before the newest date
    already loaded. The first run starts at `start_date`. A `since` run starts
    at `since` and ignores loaded state.
    """
    if since is not None:
        return {"from": since.isoformat()}
    return {
        "from": {
            "convert": lambda day: day.isoformat(),
            "type": "incremental",
            "cursor_path": "rate_date",
            "initial_value": date.fromisoformat(start_date),
            "lag": LOOKBACK_DAYS,
        }
    }


def rates(
    base_url: str,
    currencies: list[str],
    start_date: str,
    since: date | None,
) -> DltResource:
    """Return the `rates` resource. It merges on `(rate_date, base, quote)`."""
    params = {
        "base": "{resources.currencies.code}",
        "quotes": QUOTE,
        "to": (date.today() + timedelta(days=1)).isoformat(),
        **_cursor(start_date, since),
    }
    config = {
        "client": {"base_url": base_url},
        "resources": [
            _currencies(currencies),
            {
                "name": "rates",
                "endpoint": {
                    "path": "v2/rates",
                    "params": params,
                    "paginator": "single_page",
                },
                "write_disposition": "merge",
                "primary_key": ["rate_date", "base", "quote"],
            },
        ],
    }
    resource = rest_api_resources(config)[1]
    resource.add_map(_rename)
    return resource
