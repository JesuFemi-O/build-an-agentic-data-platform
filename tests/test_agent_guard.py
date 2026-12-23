"""Guard tests: the committed agent settings deny prod files and prod commands.

ADR 0033 makes "no agent touches prod" a control. These tests fail if a
change removes a deny rule from `.claude/settings.json`.
"""

import json
from fnmatch import fnmatchcase
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SETTINGS = ROOT / ".claude" / "settings.json"

REQUIRED_DENY = {
    "Read(./.env.prod)",
    "Read(**/.env.prod)",
    "Bash(source *.env.prod*)",
    "Bash(. *.env.prod*)",
    "Bash(make prod-*)",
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
    "make prod-load",
    "uv run adp run inbox --profile main --dest raw_prod",
    "uv run adp run inbox --dest=raw_prod",
    "uv run dbt build --target prod",
    "dbt run --target=prod",
    "dbt build -t prod",
]

DEV_COMMANDS = [
    "make check",
    "uv run adp run inbox --profile main --dest raw_dev",
    "uv run dbt build --target dev",
]


def _permissions() -> dict[str, list[str]]:
    return json.loads(SETTINGS.read_text()).get("permissions", {})


def _bash_patterns(rules: list[str]) -> list[str]:
    return [r[len("Bash(") : -1] for r in rules if r.startswith("Bash(")]


def _denied(command: str) -> bool:
    patterns = _bash_patterns(_permissions().get("deny", []))
    # Claude Code checks each part of a compound command on its own.
    parts = [p.strip() for p in command.replace("&&", ";").split(";")]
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
