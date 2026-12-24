"""Turn dlt's missing-config error into one short line.

The line holds field names and section names only, never a value.
"""

from collections.abc import Iterator

from dlt.common.configuration.exceptions import (
    ConfigFieldMissingException,
    LookupTrace,
    LookupTraces,
)


def _missing_error(exc: BaseException | None) -> ConfigFieldMissingException | None:
    """Find the error in the chain. A pipeline step wraps it."""
    seen: set[int] = set()
    while exc is not None and id(exc) not in seen:
        if isinstance(exc, ConfigFieldMissingException):
            return exc
        seen.add(id(exc))
        exc = exc.__cause__ or exc.__context__
    return None


def _leaves(traces: dict) -> Iterator[tuple[str, LookupTrace]]:
    """Yield each missing field with its first lookup, the most specific one.

    A nested config, such as destination credentials, yields its own fields.
    """
    for name, tried in traces.items():
        nested = [t for t in tried if isinstance(t, LookupTraces)]
        for child in nested:
            yield from _leaves(child.traces)
        if tried and not nested:
            yield name, tried[0]


def short_message(exc: BaseException) -> str | None:
    """Return `missing <fields> in [<section>] ...`, or None for other errors."""
    error = _missing_error(exc)
    if error is None:
        return None
    sections: dict[tuple[str, ...], dict[str, None]] = {}
    for name, trace in _leaves(error.traces):
        sections.setdefault(tuple(trace.sections), {})[name] = None
    parts = []
    for section, names in sections.items():
        env = "".join(f"{s.upper()}__" for s in section)
        parts.append(
            f"missing {', '.join(names)} in [{'.'.join(section)}] (secrets.toml)"
            f" or {env}*"
        )
    return "; ".join(parts) or None
