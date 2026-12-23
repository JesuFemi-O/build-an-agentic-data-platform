"""The fx_rates source runs through the factory with a fake HTTP API and a fake CSV."""

import json
from datetime import date, timedelta
from urllib.parse import parse_qs, urlparse

import duckdb
import pytest
import requests
from typer.testing import CliRunner

from ingestion.cli import app

runner = CliRunner()
HEADER = "rate_date,base,quote,rate\n"
CSV = HEADER + "2024-01-02,GBP,NGN,1500.5\n2024-01-03,USD,NGN,1200\n"
LAST_DAY = date(2024, 1, 10)


class FakeFrankfurter:
    """Answers `GET /v2/rates` with one row a day up to LAST_DAY. Keeps each query."""

    def __init__(self):
        self.queries: list[dict[str, str]] = []

    def send(self, request, **kwargs):
        url = urlparse(request.url)
        assert url.path == "/v2/rates"
        query = {k: v[0] for k, v in parse_qs(url.query).items()}
        self.queries.append(query)
        day = date.fromisoformat(query["from"])
        rows = []
        while day <= LAST_DAY:
            rate = 100.0 + day.day
            rows.append(
                {
                    "date": day.isoformat(),
                    "base": query["base"],
                    "quote": "NGN",
                    "rate": rate,
                }
            )
            day += timedelta(days=1)
        response = requests.Response()
        response.status_code = 200
        response._content = json.dumps(rows).encode()
        response.request = request
        return response


@pytest.fixture
def api(monkeypatch):
    fake = FakeFrankfurter()
    monkeypatch.setattr(
        requests.Session, "send", lambda _self, req, **kw: fake.send(req)
    )
    return fake


@pytest.fixture
def fx_env(pipeline_env, monkeypatch):
    """Config in env vars and a fake CSV in a tmp folder."""
    folder = pipeline_env / "manual"
    folder.mkdir()
    (folder / "manual_rates.csv").write_text(CSV)
    prefix = "SOURCES__FX_RATES__"
    monkeypatch.setenv(prefix + "BASE_URL", "https://fx.example")
    monkeypatch.setenv(prefix + "CURRENCIES", '["GBP", "USD"]')
    monkeypatch.setenv(prefix + "MANUAL_BUCKET_URL", folder.as_uri())
    monkeypatch.setenv(prefix + "START_DATE", "2024-01-01")
    return pipeline_env


def _query(env, sql):
    con = duckdb.connect(str(env / "data" / "raw_dev.duckdb"), read_only=True)
    try:
        return con.execute(sql).fetchall()
    finally:
        con.close()


def _run(*extra):
    result = runner.invoke(app, ["run", "fx_rates", "--dest", "raw_dev", *extra])
    assert result.exit_code == 0, result.output


def test_run_loads_rates_for_every_currency_with_source(fx_env, api):
    _run()
    rows = _query(
        fx_env, "select base, rate_date, rate, source from fx_rates.rates order by 1, 2"
    )
    assert [r[0] for r in rows] == ["GBP"] * 10 + ["USD"] * 10
    assert rows[0] == ("GBP", date(2024, 1, 1), 101.0, "frankfurter")
    assert {r["quotes"] for r in api.queries} == {"NGN"}
    assert {r["from"] for r in api.queries} == {"2024-01-01"}


def test_second_run_reloads_the_last_7_days_and_adds_no_duplicates(fx_env, api):
    _run()
    api.queries.clear()
    _run()
    assert {r["from"] for r in api.queries} == {"2024-01-03"}
    keys = _query(
        fx_env,
        "select count(*), count(distinct (rate_date, base, quote)) from fx_rates.rates",
    )
    assert keys == [(20, 20)]


def test_since_starts_earlier_than_the_start_date(fx_env, api):
    _run("--since", "2024-01-05")
    assert {r["from"] for r in api.queries} == {"2024-01-05"}
    assert _query(fx_env, "select count(*) from fx_rates.rates") == [(12,)]


def test_manual_rates_load_and_a_deleted_row_leaves_raw(fx_env, api):
    _run()
    rows = _query(
        fx_env, "select base, rate, source from fx_rates.manual_rates order by 1"
    )
    assert rows == [("GBP", 1500.5, "manual"), ("USD", 1200, "manual")]
    (fx_env / "manual" / "manual_rates.csv").write_text(
        HEADER + "2024-01-02,GBP,NGN,1500.5\n"
    )
    _run()
    assert _query(fx_env, "select base from fx_rates.manual_rates") == [("GBP",)]


def test_sources_lists_fx_rates_as_core(fx_env):
    result = runner.invoke(app, ["sources"])
    assert "fx_rates\tcore\tprofiles=false" in result.output


def test_manual_rate_stays_double_when_csv_changes_from_integers_to_decimals(
    fx_env, api
):
    csv = fx_env / "manual" / "manual_rates.csv"
    csv.write_text(HEADER + "2024-01-02,GBP,NGN,1500\n")
    _run()
    csv.write_text(HEADER + "2024-01-02,GBP,NGN,1500.75\n")
    _run()
    assert _query(fx_env, "select rate from fx_rates.manual_rates") == [(1500.75,)]
    columns = _query(
        fx_env,
        "select column_name, data_type from information_schema.columns "
        "where table_schema = 'fx_rates' and table_name = 'manual_rates' "
        "and column_name like 'rate%'",
    )
    assert sorted(columns) == [("rate", "DOUBLE"), ("rate_date", "DATE")]


def test_manual_rates_table_exists_when_the_csv_has_no_rows(fx_env, api):
    (fx_env / "manual" / "manual_rates.csv").write_text(HEADER)
    _run()
    assert _query(fx_env, "select count(*) from fx_rates.manual_rates") == [(0,)]


def test_manual_rates_table_empties_when_every_row_leaves_the_csv(fx_env, api):
    _run()
    (fx_env / "manual" / "manual_rates.csv").write_text(HEADER)
    _run()
    assert _query(fx_env, "select count(*) from fx_rates.manual_rates") == [(0,)]
