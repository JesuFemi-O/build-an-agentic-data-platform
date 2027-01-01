"""Run a command and print only log lines that are safe in a public log (#169).

The repo is public, so its Actions logs are public. An error from dlt, DuckDB
or dbt can quote a row value, for example a street or an amount. This filter
is an allowlist: a line prints only if it matches a known format of names,
counts and dates. A known error line prints its prefix and hides the details.
Every other line is hidden and counted. The exit code is the command's code.

    uv run python -m ingestion.public_log -- make <target>

The full error of a failed pipeline run is in `_ops.runs` on the destination.
"""

import re
import subprocess
import sys
from collections.abc import Iterable, Iterator

ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
# dbt starts each line with a time.
CLOCK = re.compile(r"^\d\d:\d\d:\d\d\s+")
NAME = r"[A-Za-z0-9_.-]+"
HIDDEN = " (details hidden)"

TAG = r"\[inbox [a-z0-9_]+(/[a-z0-9_]+)?\]"
COUNT = r"[\d,]+"
# dbt resource nouns in the `Found` and `Finished running` lines.
NOUN = (
    r"((table |view |incremental |python )?models?|data tests?|seeds?|macros?"
    r"|sql operations?|unit tests?|sources?|exposures?|metrics?"
    r"|semantic models?|saved quer(y|ies)|snapshots?|analys(is|es)|groups?)"
)
NOUNS = rf"\d+ {NOUN}(, \d+ {NOUN})*"
# A dbt node: `main.stg_x`, a test name, or `model::unit_test`.
NODE = r"[\w.]+(::\w+)?"
MATERIAL = r"((sql|python) (view|table|incremental) model|seed file)"
DBT_STEP = (
    rf"(OK (created {MATERIAL}|loaded {MATERIAL}) {NODE}"
    rf"|PASS {NODE}|(FAIL|WARN) \d+ {NODE}"
    rf"|ERROR (creating {MATERIAL} )?{NODE}"
    rf"|SKIP (relation |test )?{NODE}( due to ephemeral model error)?"
    rf"|NO-OP {NODE})"
)
DBT_RESULT = (
    r"\[(OK|PASS|ERROR|SKIP|ERROR SKIP|NO-OP|(FAIL|WARN|INSERT) \d+)"
    r"( in [\d.]+s)?\]"
)

# Lines that print as they are. Each rule is the exact format of one log line,
# with names, counts and dates only.
SAFE = [
    # adp and the factory
    rf"\[factory\] {NAME} into {NAME}: "
    r"(incremental|full|backfill since \d{4}-\d{2}-\d{2})",
    rf"\[factory\] {NAME} loaded {COUNT} rows in [\d.]+s",
    # the inbox source: funnel.py and inbox/__init__.py
    rf"{TAG} {COUNT} found, {COUNT} new \((cursor UID \d+|no cursor yet)\)",
    rf"{TAG} {COUNT} found since \d{{4}}-\d{{2}}-\d{{2}} \(cursor not used\)",
    rf"{TAG} stopped at max_messages=\d+, messages left: \d+\. "
    r"(Run again to read them|A since run moves no cursor: use a later date "
    r"or max_messages = 0)\.",
    rf"{TAG} (new group|filter changed), reading from UID 1",
    rf"{TAG} batch \d+/\d+: \d+ messages",
    rf"{TAG} read {COUNT} messages",
    rf"{TAG} UIDVALIDITY or folder changed, reloading",
    r"\[receipts\] parsed \d+ of \d+ \([\d.]+%\), \d+ failures"
    r"( \([a-z_]+=\d+(, [a-z_]+=\d+)*\))?",
    r"parser \w+ (raised|returned) \w+",
    rf"ok: {NAME} load_id=[\w.,]+ dataset=\w+",
    r"ok: \d+ run\(s\) of \w+ into \w+",
    r"error: source '\w+': profiles failed: \w+(, \w+)*",
    r"\w+: missing \w+(, \w+)* in \[[\w.]+\] \(secrets\.toml\) or [A-Z0-9_]+\*",
    r"set [A-Z_]+ in your shell: see warehouse/README\.md",
    # ingestion.warehouse
    r"\w+: \d+ statement\(s\)",
    r"marts\.\w+: \d+ rows",
    r"ok: the reader sees \d+ marts table\(s\) and no `\w+`( or `\w+`)*",
    # dbt
    r"Running with dbt=[\w.-]+",
    r"Registered adapter: [\w=.-]+",
    rf"Found {NOUNS}",
    rf"\d+ of \d+ {DBT_STEP}\s+(\.+\s+)?{DBT_RESULT}",
    rf"Finished running {NOUNS} in \d+ hours \d+ minutes and [\d.]+ seconds "
    r"\([\d.]+s\)\.",
    r"Completed successfully",
    r"Completed with \d+ errors?, \d+ partial success(es)?, and \d+ warnings?:",
    r"Done\. PASS=\d+ WARN=\d+ ERROR=\d+ SKIP=\d+( NO-OP=\d+)? TOTAL=\d+",
    rf"(Failure|Warning|Runtime Error|Database Error|Compilation Error) in "
    rf"(test|model|unit_test|seed|snapshot) \w+ \({NAME}(/{NAME})*\)",
    r"Got \d+ results?, configured to (fail|warn) if (!=|>|<|>=|<=|=) \d+",
    # make: 3.81 (macOS) and 4.3 (ubuntu-latest) formats
    r"make(\[\d+\])?: \*\*\* \[([\w.]+:\d+: )?[\w-]+\] Error \d+",
]
# Error lines that print their prefix only. The rest can quote data.
REDACT = [
    rf"(\[factory\] {NAME} failed)\b.*",
    rf"(\[ledger\] LEDGER WRITE FAILED for {NAME} \(run status \w+\)).*",
    r"(error:).*",
    r"(apply failed:).*",
    r"(check failed:).*",
]
SAFE_RULES = [re.compile(p) for p in SAFE]
REDACT_RULES = [re.compile(p) for p in REDACT]


def clean(line: str) -> str:
    """Remove colour codes, the dbt time and outer spaces."""
    return CLOCK.sub("", ANSI.sub("", line)).strip()


def public_line(line: str) -> str | None:
    """Return the line as it may print, or None to hide it."""
    text = clean(line)
    if any(rule.fullmatch(text) for rule in SAFE_RULES):
        return text
    for rule in REDACT_RULES:
        match = rule.fullmatch(text)
        if match:
            return match.group(1) + HIDDEN
    return None


def filter_lines(lines: Iterable[str]) -> Iterator[str]:
    """Yield the public lines, then one line with the count of hidden lines."""
    hidden = 0
    for line in lines:
        if not line.strip():
            continue
        shown = public_line(line)
        if shown is None:
            hidden += 1
        else:
            yield shown
    if hidden:
        yield f"[public-log] hid {hidden} line(s) that can hold data"


def run(command: list[str]) -> int:
    """Run `command`, print its public lines, and return its exit code."""
    with subprocess.Popen(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        errors="replace",
    ) as proc:
        assert proc.stdout is not None
        for line in filter_lines(proc.stdout):
            print(line, flush=True)
    return proc.returncode


def main(argv: list[str]) -> int:
    command = argv[1:] if argv[:1] == ["--"] else argv
    if not command:
        print("usage: python -m ingestion.public_log -- <command>", file=sys.stderr)
        return 2
    return run(command)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
