"""The prod make targets, read with `make -n`. Nothing runs and nothing connects."""

import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STEPS = [
    "ingestion.warehouse apply --only databases",
    "adp run inbox --profile all --dest raw_prod",
    "adp run receipts --dest raw_prod",
    "adp run fx_rates --dest raw_prod",
    "dbt build --target prod",
    "ingestion.warehouse apply",
    "ingestion.warehouse check",
]


def dry_run(target: str) -> list[str]:
    """Return the commands that `make -n <target>` prints. It runs none of them."""
    out = subprocess.run(
        ["make", "-n", target], cwd=ROOT, capture_output=True, text=True, check=True
    )
    return [line for line in out.stdout.splitlines() if line.strip()]


def test_prod_runs_the_steps_in_order():
    lines = [line for line in dry_run("prod") if "dbt deps" not in line]
    assert len(lines) == len(STEPS)
    for line, step in zip(lines, STEPS, strict=True):
        assert line.endswith(step), line


def test_every_prod_step_loads_env_prod_and_never_env():
    for line in dry_run("prod"):
        if "dbt deps" in line:
            continue
        assert '/.env.prod" && set +a' in line
        assert '/.env"' not in line
        assert "DESTINATION__RAW_PROD__CREDENTIALS__DATABASE=raw" in line


def test_each_prod_target_runs_its_own_step():
    assert dry_run("prod-check")[-1].endswith("ingestion.warehouse check")
    assert dry_run("prod-warehouse")[-1].endswith("ingestion.warehouse apply")
    assert dry_run("prod-build")[-1].endswith("dbt build --target prod")
