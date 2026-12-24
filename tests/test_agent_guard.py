"""Guard tests: agents get no prod write token, and settings deny prod commands.

ADR 0033 makes "no agent touches prod" a control. The write token stays out
of the repo folder. The deny rules in `.claude/settings.json` are a second layer.
Agents use the owner's `gh` login, so the rules also deny the GitHub commands
that let a job with the write token run without a human step (#166).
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

# Rules that stop agents from approving deploys or starting CI jobs (#166).
REQUIRED_GITHUB_DENY = {
    "Bash(*pending_deployments*)",
    "Bash(*gh api *environments*)",
    "Bash(*gh api *secrets*)",
    "Bash(*gh api *protection*)",
    "Bash(*gh api *rulesets*)",
    "Bash(*gh api *dispatches*)",
    "Bash(*gh api *rerun*)",
    "Bash(*approveDeployments*)",
    "Bash(*rejectDeployments*)",
    "Bash(*gh secret *)",
    "Bash(*gh workflow run*)",
    "Bash(*gh run rerun*)",
    "Bash(*gh auth token*)",
    "Bash(*gh api *Environment*)",
    "Bash(*gh api *Protection*)",
    "Bash(*gh api *Ruleset*)",
    "Bash(*gh api graphql*@*)",
    "Bash(*gh api graphql*--input*)",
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

# GitHub commands that approve a deploy, change its gate or start a CI job.
REPO = "gh api repos/o/r"
GITHUB_COMMANDS = [
    f"{REPO}/actions/runs/1/pending_deployments -X POST -f state=approved",
    f"{REPO}/actions/runs/1/pending_deployments",
    f"{REPO}/environments/motherduck-production",
    f"{REPO}/environments/motherduck-preview -X PUT --input env.json",
    f"{REPO}/environments/motherduck-production/secrets",
    f"{REPO}/actions/secrets",
    f"{REPO}/branches/main/protection -X DELETE",
    f"{REPO}/rulesets",
    f"{REPO}/actions/workflows/dives.yml/dispatches -f ref=main",
    f"{REPO}/actions/runs/1/rerun -X POST",
    f"{REPO}/actions/runs/1/rerun-failed-jobs -X POST",
    "gh api graphql -f query='mutation { approveDeployments(input: {}) }'",
    "gh api graphql -f query='mutation { rejectDeployments(input: {}) }'",
    "gh secret set MOTHERDUCK_TOKEN",
    "gh secret list",
    "gh secret delete ADP_OWNER_USER --env motherduck-production",
    "gh workflow run dives.yml --ref main",
    "gh workflow run",
    "gh run rerun 1",
    "gh run rerun 1 --failed",
    "gh run rerun",
    "make check && gh workflow run dives.yml",
    "GH_TOKEN=x gh run rerun 1",
    # `gh auth token` prints the owner's admin token. curl needs no `gh api`.
    "gh auth token",
    'curl -H "Authorization: Bearer $(gh auth token)" https://api.github.com',
    "curl -X POST https://api.github.com/repos/o/r/actions/runs/1/pending_deployments",
    # GraphQL mutations that change the gate. The names are case-sensitive.
    "gh api graphql -f query='mutation { updateEnvironment(input: {}) }'",
    "gh api graphql -f query='mutation { deleteEnvironment(input: {}) }'",
    "gh api graphql -f query='mutation { deleteBranchProtectionRule(input: {}) }'",
    "gh api graphql -f query='mutation { updateBranchProtectionRule(input: {}) }'",
    "gh api graphql -f query='mutation { updateRepositoryRuleset(input: {}) }'",
    "gh api graphql -f query='mutation { deleteRepositoryRuleset(input: {}) }'",
    # A query in a file hides the mutation from text rules.
    "gh api graphql -F query=@q.graphql",
    "gh api graphql --input q.json",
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
    # Agents still read CI results and open PRs with `gh`.
    "gh run list --branch fix/166-deny-deploy-approval",
    "gh run view 1 --log-failed",
    "gh run watch 1",
    "gh workflow list",
    "gh workflow view dives.yml",
    "gh pr checks 166",
    "gh api repos/o/r/pulls/1/comments",
    "gh api repos/o/r/actions/runs/1",
    "gh api graphql -f query='query { viewer { login } }'",
    "gh auth status",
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


def test_settings_deny_deploy_approval_and_ci_starts() -> None:
    deny = set(_permissions().get("deny", []))
    assert sorted(REQUIRED_GITHUB_DENY - deny) == []


def test_no_allow_or_ask_rule_names_github_gates() -> None:
    perms = _permissions()
    words = (
        "deployments",
        "Deployments",
        "nvironment",
        "secret",
        "rotection",
        "uleset",
        "auth token",
        "graphql",
        "dispatches",
        "rerun",
        "workflow run",
    )
    loose = [
        rule
        for key in ("allow", "ask")
        for rule in perms.get(key, [])
        if any(word in rule for word in words)
    ]
    assert loose == []


@pytest.mark.parametrize("command", GITHUB_COMMANDS)
def test_github_gate_command_is_denied(command: str) -> None:
    assert _denied(command), command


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
