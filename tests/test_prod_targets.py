"""The prod make targets, read with `make -n`. Nothing runs and nothing connects."""

import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STEPS = [
    "true",
    "ingestion.warehouse apply --only databases",
    "adp run inbox --profile all --dest raw_prod",
    "adp run receipts --dest raw_prod",
    "adp run fx_rates --dest raw_prod",
    "dbt build --target prod",
    "ingestion.warehouse apply",
    "ingestion.warehouse check",
]
NEEDS_WRITE = 'test -n "$MOTHERDUCK_TOKEN" ||'
NEEDS_READ = 'test -n "$MOTHERDUCK_READ_SCALING_TOKEN" ||'


def dry_run(target: str) -> list[str]:
    """Return the commands that `make -n <target>` prints. It runs none of them.

    `make check` runs pytest, so this make is nested. GNU make then prints
    "Entering directory" lines, so the test turns them off and drops them.
    """
    env = {
        k: v
        for k, v in os.environ.items()
        if k not in ("MAKEFLAGS", "MAKELEVEL", "MFLAGS")
    }
    out = subprocess.run(
        ["make", "-n", "--no-print-directory", target],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    lines = out.stdout.splitlines()
    return [x for x in lines if x.strip() and not x.startswith("make")]


def prod_steps() -> list[str]:
    return [line for line in dry_run("prod") if "dbt deps" not in line]


def test_prod_runs_the_steps_in_order():
    lines = prod_steps()
    assert len(lines) == len(STEPS)
    for line, step in zip(lines, STEPS, strict=True):
        assert line.endswith(step), line


def test_prod_steps_never_load_a_file():
    for line in dry_run("prod"):
        assert ".env" not in line
        assert "set -a" not in line
        assert " . " not in line and "source " not in line


def test_prod_checks_both_tokens_before_any_step():
    first = prod_steps()[0]
    assert first.startswith(NEEDS_WRITE)
    assert NEEDS_READ in first
    assert first.endswith("true")


def test_each_step_stops_first_if_its_token_is_missing():
    _, *writers, reader = prod_steps()
    assert all(line.startswith(NEEDS_WRITE) for line in writers)
    assert reader.startswith(NEEDS_READ)


def test_ingest_loads_the_raw_database():
    ingest = [line for line in prod_steps() if "--dest raw_prod" in line]
    assert len(ingest) == 3
    assert all("DESTINATION__RAW_PROD__CREDENTIALS__DATABASE=raw " in x for x in ingest)


def test_each_prod_target_runs_its_own_step():
    assert dry_run("prod-check")[-1].endswith("ingestion.warehouse check")
    assert dry_run("prod-warehouse")[-1].endswith("ingestion.warehouse apply")
    assert dry_run("prod-build")[-1].endswith("dbt build --target prod")
