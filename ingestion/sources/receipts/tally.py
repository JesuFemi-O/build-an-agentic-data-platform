"""Count the outcome of a receipts run and log one summary line (ADR 0030).

The line holds counts and reason codes only, never email text.
"""

import logging
from collections import Counter
from typing import Any

from ingestion.parsers import SKIPPED

log = logging.getLogger(__name__)


class Tally:
    """Count receipt rows and failure rows by reason.

    `skipped` rows are not receipts, so they do not count toward the total.
    """

    def __init__(self) -> None:
        self.parsed = 0
        self.reasons: Counter[str] = Counter()

    def add(self, row: dict[str, Any]) -> None:
        """Count one output row of `parse_email`."""
        reason = row.get("reason")
        if reason is None:
            self.parsed += 1
        else:
            self.reasons[reason] += 1

    @property
    def failures(self) -> int:
        """Return the failures that count against the parse rate."""
        return sum(n for r, n in self.reasons.items() if r != SKIPPED)

    @property
    def total(self) -> int:
        """Return the emails that count toward the parse rate."""
        return self.parsed + self.failures

    def summary(self) -> str:
        """Return `parsed N of M (P%), K failures`, then the count per reason."""
        rate = 100 * self.parsed / self.total if self.total else 0.0
        line = (
            f"parsed {self.parsed} of {self.total} ({rate:.1f}%), "
            f"{self.failures} failures"
        )
        if self.reasons:
            counts = ", ".join(f"{r}={n}" for r, n in sorted(self.reasons.items()))
            line += f" ({counts})"
        return line

    def log(self) -> None:
        log.info("[receipts] %s", self.summary())
