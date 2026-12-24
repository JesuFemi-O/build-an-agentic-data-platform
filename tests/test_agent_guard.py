"""Guard tests: agents get no prod write token, and settings deny prod commands.

ADR 0033 makes "no agent touches prod" a control. The write token stays out
of the repo folder. The deny rules in `.claude/settings.json` are a second layer.
"""

import json
import re
from fnmatch import fnmatchcase
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SETTINGS = ROOT / ".claude" / "settings.json"

REQUIRED_DENY = {
    "Read(//**/.env.prod)",
    "Read(~/.config/adp/**)",
    "Bash(source *.env.prod*)",
    "Bash(. *.env.prod*)",
    "Bash(source *.config/adp*)",
    "Bash(. *.config/adp*)",
    "Bash(make prod)",
    "Bash(make prod *)",
    "Bash(make prod-*)",
    "Bash(* ingestion.warehouse apply*)",
    "Bash(* --dest raw_prod*)",
    "Bash(* --dest=raw_prod*)",
    "Bash(* --target prod*)",
    "Bash(* --target=prod*)",
    "Bash(* -t prod*)",
}

# Commands an agent must not run. fnmatch only approximates the Claude Code
# matcher, but it catches a rule that no longer covers a common form.
PROD_COMMANDS = [
    "source .env.prod",
    "set -a; source ./.env.prod",
    ". .env.prod",
    "source ~/.config/adp/prod.env",
    ". ~/.config/adp/prod.env",
    "make prod",
    "make prod MOTHERDUCK_DB=raw",
    "make prod-load",
    "uv run python -m ingestion.warehouse apply",
    "uv run adp run inbox --profile main --dest raw_prod",
    "uv run adp run inbox --dest=raw_prod",
    "uv run dbt build --target prod",
    "dbt run --target=prod",
    "dbt build -t prod",
    "make check || dbt build -t prod",
    # The rules match quoted text too, so agents use --body-file and -F.
    "gh pr create --body 'run it with --target prod'",
]

DEV_COMMANDS = [
    "make check",
    "make product-docs",
    "uv run python -m ingestion.warehouse check",
    "uv run adp run inbox --profile main --dest raw_dev",
    "uv run dbt build --target dev",
    # Text that names a prod command goes in a file, not on the command line.
    "gh pr create --title 'chore: x' --body-file body.md",
    "git commit -F msg.txt",
]

# Claude Code splits a compound command on these separators (permissions docs).
SEPARATORS = re.compile(r"\|\||&&|[;|&\n]")


def _permissions() -> dict[str, list[str]]:
    return json.loads(SETTINGS.read_text()).get("permissions", {})


def _bash_patterns(rules: list[str]) -> list[str]:
    return [r[len("Bash(") : -1] for r in rules if r.startswith("Bash(")]


def _denied(command: str) -> bool:
    patterns = _bash_patterns(_permissions().get("deny", []))
    # Claude Code checks each part of a compound command on its own.
    parts = [p.strip() for p in SEPARATORS.split(command)]
    return any(fnmatchcase(p, pat) for p in parts for pat in patterns)


def test_settings_deny_prod_files_and_commands() -> None:
    deny = set(_permissions().get("deny", []))
    assert sorted(REQUIRED_DENY - deny) == []


def test_no_allow_or_ask_rule_names_prod() -> None:
    perms = _permissions()
    loose = [
        rule
        for key in ("allow", "ask")
        for rule in perms.get(key, [])
        if "prod" in rule
    ]
    assert loose == []


@pytest.mark.parametrize("command", PROD_COMMANDS)
def test_prod_command_is_denied(command: str) -> None:
    assert _denied(command), command


@pytest.mark.parametrize("command", DEV_COMMANDS)
def test_dev_command_is_not_denied(command: str) -> None:
    assert not _denied(command), command


def test_env_example_has_no_write_token() -> None:
    keys = {
        line.split("=", 1)[0].strip()
        for line in (ROOT / ".env.example").read_text().splitlines()
        if "=" in line and not line.lstrip().startswith("#")
    }
    assert "MOTHERDUCK_TOKEN" not in keys
