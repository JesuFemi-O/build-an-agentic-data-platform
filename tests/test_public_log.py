"""The public log filter (#169). Every data value here is fake."""

import sys
from pathlib import Path

import pytest
import yaml

from ingestion import public_log

SAFE = [
    "[factory] inbox__personal__raw_prod into raw_prod: incremental",
    "[factory] fx_rates__default__raw_prod into raw_prod: backfill since 2026-12-01",
    "[factory] receipts__default__raw_prod into raw_prod: full",
    "[factory] inbox__personal__raw_prod loaded 1,204 rows in 12.5s",
    "[inbox personal/uber] 1,200 found, 4 new (cursor UID 5120)",
    "[inbox personal/glovo] stopped at max_messages=2000, messages left: 10. "
    "Run again to read them.",
    "[inbox personal] read 4 messages",
    "[receipts] parsed 90 of 100 (90.0%), 10 failures (no_total=4, skipped=6)",
    "[receipts] parsed 0 of 0 (0.0%), 0 failures",
    "parser parse_uber raised ParseError",
    "ok: inbox__personal__raw_prod load_id=1798803741.973854 dataset=inbox",
    "ok: 1 run(s) of inbox into raw_prod",
    "error: source 'inbox': profiles failed: personal, secondary",
    "personal: missing email_account, password in [sources.inbox.personal] "
    "(secrets.toml) or SOURCES__INBOX__PERSONAL__*",
    "set MOTHERDUCK_TOKEN in your shell: see warehouse/README.md",
    "databases: 3 statement(s)",
    "marts.fct_orders: 812 rows",
    "ok: the reader sees 5 marts table(s) and no `raw` or `analytics`",
    "Running with dbt=1.10.2",
    "Registered adapter: duckdb=1.9.1",
    "Found 25 models, 102 data tests, 1 seed, 540 macros",
    "12 of 195 OK created sql table model marts.main.mart_wrapped ... [OK in 0.01s]",
    "13 of 195 FAIL 3 not_null_fct_orders_order_id ... [FAIL 3 in 0.02s]",
    "Finished running 7 table models, 102 data tests in 0 hours 0 minutes and "
    "1.91 seconds (1.91s).",
    "Completed successfully",
    "Completed with 1 error, 0 partial successes, and 0 warnings:",
    "Done. PASS=135 WARN=0 ERROR=1 SKIP=0 NO-OP=0 TOTAL=136",
    "Failure in test not_null_fct_orders_order_id (models/marts/_marts.yml)",
    "Got 3 results, configured to fail if != 0",
    "make: *** [prod-ingest] Error 1",
    "make: *** [Makefile:108: prod-ingest] Error 1",
    "make[1]: *** [Makefile:108: prod-ingest] Error 2",
    "[inbox personal/uber] 12 found since 2024-01-01 (cursor not used)",
    "[inbox personal/uber] new group, reading from UID 1",
    "[inbox personal] batch 1/3: 100 messages",
    "[inbox personal] UIDVALIDITY or folder changed, reloading",
    "Found 17 models, 1 analysis, 102 data tests, 1 seed, 7 sources, 606 macros, "
    "15 unit tests",
    "5 of 195 PASS stg_ops__runs::a_failed_run ... [PASS in 0.15s]",
    "1 of 1 OK loaded seed file main.currencies ... [INSERT 12 in 0.10s]",
    "2 of 9 ERROR creating sql table model main.fct_orders ... [ERROR in 0.10s]",
    "3 of 9 SKIP relation main.mart_wrapped ... [SKIP]",
]

# Lines that quote data. None of them may print, in whole or in part.
DATA = [
    "Conversion Error: Could not convert string 'Sample Street' to INT32",
    "  | order_id | merchant_name | amount  |",
    "  | abc123   | Example Shop  | 4500.00 |",
    "Subject: Your Tuesday trip with Example Rides",
    "emails: 120  | Time: 0.50s | Rate: 240.00/s",
    "Runtime Error in model stg_x (models/stg_x.sql)   Binder Error: Sample Lane",
    "Found value 'Sample Street' in column city",
    "CannotCoerceColumnException: value 'Example Shop' cannot become double",
    "Traceback (most recent call last):",
    "    password = 'fake-app-password'",
    "compiled code at target/run/analytics/models/x.sql",
    # Each safe prefix, followed by data. None may print.
    "[inbox personal] Example Shop order 4500.00 Sample Street",
    "[inbox personal] read 4 messages Sample Street",
    "[factory] inbox__personal__raw_prod loaded 4 rows in 1.0s Sample Street",
    "[receipts] parsed 1 of 2 (50.0%), 1 failures Example Shop",
    "Found 2 duplicate values for key example shop",
    "Found 2 items in your basket",
    "12 of 195 OK created sql table model marts.main.x ... [OK in 0.01s] Sample Street",
    "12 of 195 OK Example Shop 4500.00 ... [OK in 0.01s]",
    "Finished running 7 table models (Sample Street, Example Shop 4500.00)",
    "Finished running 2 items for Example Shop",
    "Done. PASS=1 SAMPLE STREET",
    "Completed with 1 error, Example Shop 4500.00:",
    "Got 3 results, configured to fail if != 0 Sample Street",
    "ok: the reader sees 5 marts table(s) and no Sample Street",
    "ok: 1 run(s) of inbox into raw_prod Sample Street",
    "marts.fct_orders: 812 rows Sample Street",
    "make: *** [Sample Street] Error 1 Example Shop",
]

REDACTED = {
    "[factory] inbox__personal__raw_prod failed: PipelineStepFailed: "
    "'Sample Street' not a number": "[factory] inbox__personal__raw_prod failed",
    "[ledger] LEDGER WRITE FAILED for inbox__personal__raw_prod (run status "
    "failed): Example Shop": "[ledger] LEDGER WRITE FAILED for "
    "inbox__personal__raw_prod (run status failed)",
    "error: Binder Error: Sample Lane": "error:",
    "apply failed: Catalog Error: grant to Example User": "apply failed:",
    "check failed: the reader can see the databases ['raw']": "check failed:",
}


@pytest.mark.parametrize("line", SAFE)
def test_safe_lines_print_as_they_are(line):
    assert public_line(line) == line


def test_dbt_time_and_colour_codes_are_removed():
    line = "\x1b[0m05:01:02  Done. PASS=1 WARN=0 ERROR=0 SKIP=0 NO-OP=0 TOTAL=1"
    assert public_line(line) == "Done. PASS=1 WARN=0 ERROR=0 SKIP=0 NO-OP=0 TOTAL=1"


@pytest.mark.parametrize("line", DATA)
def test_data_lines_are_hidden(line):
    assert public_line(line) is None


@pytest.mark.parametrize(("line", "prefix"), REDACTED.items())
def test_error_lines_keep_the_prefix_only(line, prefix):
    assert public_line(line) == prefix + public_log.HIDDEN


def test_filter_counts_hidden_lines_and_skips_blank_lines():
    out = list(public_log.filter_lines([SAFE[0], "", DATA[0], DATA[1]]))
    assert out == [SAFE[0], "[public-log] hid 2 line(s) that can hold data"]


def test_run_keeps_the_exit_code_and_filters_stderr(capsys):
    script = (
        "import sys; print('ok: 1 run(s) of inbox into raw_prod'); "
        "print('Example Shop 4500.00', file=sys.stderr); sys.exit(3)"
    )
    assert public_log.main(["--", sys.executable, "-c", script]) == 3
    out = capsys.readouterr().out
    assert "ok: 1 run(s) of inbox into raw_prod" in out
    assert "Example Shop" not in out
    assert "hid 1 line(s)" in out


def test_no_command_is_a_usage_error():
    assert public_log.main([]) == 2


WORKFLOW = Path(__file__).resolve().parent.parent / ".github/workflows/refresh.yml"


def refresh_steps() -> list[dict]:
    return yaml.safe_load(WORKFLOW.read_text())["jobs"]["refresh"]["steps"]


def test_refresh_runs_every_make_step_through_the_filter():
    runs = [s["run"] for s in refresh_steps() if "make" in s.get("run", "")]
    assert len(runs) == 6
    for run in runs:
        assert run.startswith("uv run --no-sync python -m ingestion.public_log -- make")


def test_refresh_uploads_nothing_and_keeps_the_write_token_from_the_check():
    steps = refresh_steps()
    assert not any("artifact" in s.get("uses", "") for s in steps)
    (check,) = [s for s in steps if s.get("run", "").endswith("prod-check")]
    assert set(check["env"]) == {"MOTHERDUCK_READ_SCALING_TOKEN"}


def public_line(line: str) -> str | None:
    return public_log.public_line(line)
