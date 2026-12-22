"""The source registry validates each entry (ADR 0020)."""

import pytest

from ingestion.sources.registry import SOURCES, SourceSpec


def _build(profile, since):
    raise NotImplementedError


def test_registry_holds_the_inbox_source():
    assert set(SOURCES) == {"inbox", "csv_demo", "fx_rates", "receipts"}
    spec = SOURCES["inbox"]
    assert (spec.name, spec.kind, spec.profiles) == ("inbox", "verified", True)
    assert "sources/inbox" in spec.upstream
    assert "77333016a2037bc9a95d54942cdf46ed2a117133" in spec.upstream


def test_custom_source_needs_no_upstream():
    spec = SourceSpec(name="x", kind="custom", build=_build)
    assert spec.upstream is None
    assert spec.profiles is False


@pytest.mark.parametrize("kind", ["core", "verified"])
def test_core_and_verified_need_upstream(kind):
    with pytest.raises(ValueError, match="upstream"):
        SourceSpec(name="x", kind=kind, build=_build)
    assert SourceSpec(name="x", kind=kind, build=_build, upstream="dlt.x").upstream


def test_invalid_kind_is_rejected():
    with pytest.raises(ValueError, match="kind"):
        SourceSpec(name="x", kind="other", build=_build)
