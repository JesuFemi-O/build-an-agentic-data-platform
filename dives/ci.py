"""CI checks for Dives (ADR 0017, ADR 0033). Standard library only.

The workflows in `.github/workflows/dives.yml` run this with the runner's
Python. The secret values come from the environment. No command prints them.

    python3 dives/ci.py check-render FILE...   only Dives that read marts_share
    python3 dives/ci.py fill-placeholders      put the secrets in blueprint.yml
    python3 dives/ci.py report FILE            the deploy report, secrets removed
"""

import json
import os
import re
import sys
import uuid
from pathlib import Path

SHARE_PREFIX = "md:_share/marts_share/"
SHARE_PLACEHOLDER = f"{SHARE_PREFIX}00000000-0000-0000-0000-000000000000"
OWNER_PLACEHOLDER = "adp-owner-placeholder"
SECRETS = ("MARTS_SHARE_URL", "ADP_OWNER_USER")

# Every resource kind that `md-blueprints render` prints, except Dives.
# The token can write raw and analytics, so none of these may deploy with it.
NOT_DIVES = ("shares", "flights", "guides", "roles", "contexts", "inputs", "outputs")
# The suffix check also stops a value that could break the YAML.
SHARE_URL = re.compile(re.escape(SHARE_PREFIX) + r"[A-Za-z0-9._-]+")
OWNER_BAD = re.compile(r"[\"',:\[\]{}\r\n]")
REPORT_LIMIT = 60000
NOT_MARTS = "reads a resource that is not marts_share"


def render_errors(packages: list[dict]) -> list[str]:
    """Return one error for each thing in a render that is not a marts Dive."""
    errors = []
    for package in packages:
        name = package.get("name", "?")
        errors += [f"{name} declares {kind}" for kind in NOT_DIVES if package.get(kind)]
        for key, dive in (package.get("dives") or {}).items():
            for item in dive.get("requiredResources") or []:
                url = item.get("url", "") if isinstance(item, dict) else ""
                if not url.startswith(SHARE_PREFIX):
                    errors.append(f"{name}.{key} {NOT_MARTS}")
    return sorted(set(errors))


def secret_errors(env: dict[str, str]) -> list[str]:
    """Return one error for each placeholder secret that is unsafe. No values."""
    errors = []
    if not SHARE_URL.fullmatch(env.get("MARTS_SHARE_URL", "")):
        errors.append("MARTS_SHARE_URL is empty or does not start with " + SHARE_PREFIX)
    user = env.get("ADP_OWNER_USER", "")
    if not user.strip() or OWNER_BAD.search(user):
        errors.append(
            "ADP_OWNER_USER is empty or holds a quote, comma, bracket, colon or newline"
        )
    return errors


def fill_text(text: str, env: dict[str, str]) -> str:
    """Replace both placeholders. Call it only after `secret_errors` is empty."""
    text = text.replace(SHARE_PLACEHOLDER, env["MARTS_SHARE_URL"])
    return text.replace(OWNER_PLACEHOLDER, env["ADP_OWNER_USER"].strip())


def redact(text: str, env: dict[str, str]) -> str:
    """Remove the secret values from text that goes to a public PR comment."""
    for name in SECRETS:
        if value := env.get(name, "").strip():
            text = text.replace(value, f"<{name}>")
    return text


def _fail(errors: list[str], hint: str) -> int:
    for error in errors:
        print(f"::error::{error}. {hint}")
    return 1 if errors else 0


def check_render(paths: list[str]) -> int:
    errors = []
    for path in paths:
        errors += render_errors(json.loads(Path(path).read_text(encoding="utf-8")))
    return _fail(errors, "Only Dives that read marts_share deploy from dives/.")


def fill_placeholders(root: Path) -> int:
    env = dict(os.environ)
    if errors := secret_errors(env):
        return _fail(errors, "Set it in the GitHub Environment. See dives/README.md.")
    for path in sorted(root.glob("**/blueprint.yml")):
        text = path.read_text(encoding="utf-8")
        filled = fill_text(text, env)
        if filled != text:
            path.write_text(filled, encoding="utf-8")
            print(f"Set the placeholders in {path}")
    return 0


def report(path: str) -> int:
    text = redact(Path(path).read_text(encoding="utf-8"), dict(os.environ))
    delimiter = f"REPORT_{uuid.uuid4().hex}"
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as out:
        out.write(f"report<<{delimiter}\n{text[:REPORT_LIMIT]}\n{delimiter}\n")
    return 0


def main(argv: list[str]) -> int:
    command, args = (argv[0], argv[1:]) if argv else ("", [])
    if command == "check-render" and args:
        return check_render(args)
    if command == "fill-placeholders" and not args:
        return fill_placeholders(Path("dives"))
    if command == "report" and len(args) == 1:
        return report(args[0])
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
