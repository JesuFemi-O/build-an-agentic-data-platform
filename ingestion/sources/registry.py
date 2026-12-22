"""The source registry (ADR 0020): one explicit dict, one SourceSpec per source."""

from dataclasses import dataclass
from datetime import date
from typing import Any, Literal, Protocol, get_args

from dlt.extract import DltSource

from ingestion.sources.csv_demo import csv_demo
from ingestion.sources.fx_rates import fx_rates
from ingestion.sources.inbox import inbox
from ingestion.sources.receipts import receipts

Kind = Literal["core", "verified", "custom"]
KINDS: tuple[str, ...] = get_args(Kind)


class BuildFn(Protocol):
    """`build(profile, since)` returns a source. It never names a destination.

    A spec with `reads` also gets `dataset=`, a dlt dataset on the run destination.
    """

    def __call__(
        self, profile: str | None, since: date | None, /, **kwargs: Any
    ) -> DltSource: ...


@dataclass(frozen=True)
class SourceSpec:
    """How to build one source, and where it came from."""

    name: str
    kind: Kind
    build: BuildFn
    profiles: bool = False
    upstream: str | None = None
    # A dataset that this source reads on the run destination (ADR 0030).
    reads: str | None = None
    # False for a source that always reads everything. The factory ignores `since`.
    uses_since: bool = True

    def __post_init__(self) -> None:
        if self.kind not in KINDS:
            raise ValueError(f"source {self.name!r}: kind must be one of {KINDS}")
        if self.kind in ("core", "verified") and not self.upstream:
            raise ValueError(f"source {self.name!r}: {self.kind} sources need upstream")


INBOX_UPSTREAM = (
    "dlt-hub/verified-sources sources/inbox @ 77333016a2037bc9a95d54942cdf46ed2a117133"
)

SOURCES: dict[str, SourceSpec] = {
    "inbox": SourceSpec(
        name="inbox",
        kind="verified",
        build=inbox,
        profiles=True,
        upstream=INBOX_UPSTREAM,
    ),
    "csv_demo": SourceSpec(
        name="csv_demo",
        kind="core",
        build=csv_demo,
        upstream="dlt.sources.filesystem",
    ),
    "fx_rates": SourceSpec(
        name="fx_rates",
        kind="core",
        build=fx_rates,
        upstream="dlt.sources.rest_api + dlt.sources.filesystem",
    ),
    "receipts": SourceSpec(
        name="receipts",
        kind="custom",
        build=receipts,
        reads="inbox",
        uses_since=False,
    ),
}
