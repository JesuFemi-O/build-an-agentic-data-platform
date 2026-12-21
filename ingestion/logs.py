"""Log levels and progress output for `adp` runs (ADR 0027).

Our loggers write plain `[tag] message` lines to stderr, so stdout stays free
for `--json`. The level also goes to dlt through `RUNTIME__LOG_LEVEL`.
"""

import importlib.util
import logging
import os
import sys
from enum import StrEnum

import dlt
from dlt.common.runtime.collector import Collector

LOGGER = "ingestion"
# dlt logs a lot at INFO, so it runs one step quieter than we do.
DLT_LEVEL = {"warning": "WARNING", "info": "WARNING", "debug": "INFO"}
DEFAULT_PROGRESS = "log"
# Progress name -> the package it needs. `log` and `none` need none.
PACKAGES = {
    "tqdm": "tqdm",
    "enlighten": "enlighten",
    "alive_progress": "alive_progress",
}


class _StderrHandler(logging.StreamHandler):
    """Write to the current `sys.stderr`, also after a test runner swaps it."""

    def __init__(self) -> None:
        super().__init__(sys.stderr)

    @property
    def stream(self):  # type: ignore[override]
        return sys.stderr

    @stream.setter
    def stream(self, value) -> None:
        pass


class Progress(StrEnum):
    log = "log"
    tqdm = "tqdm"
    enlighten = "enlighten"
    alive_progress = "alive_progress"
    none = "none"


PROGRESS = tuple(p.value for p in Progress)


class Level(StrEnum):
    warning = "warning"
    info = "info"
    debug = "debug"


def configure(level: Level | str = Level.info) -> None:
    """Send our loggers to stderr at `level`, and set dlt's level one step quieter.

    Safe to call again: it replaces the handler it added before. dlt reads
    `RUNTIME__LOG_LEVEL` when a pipeline starts.
    """
    name = Level(level).value
    logger = logging.getLogger(LOGGER)
    for old in [h for h in logger.handlers if getattr(h, "_adp", False)]:
        logger.removeHandler(old)
    handler = _StderrHandler()
    handler.setFormatter(logging.Formatter("%(message)s"))
    handler._adp = True  # type: ignore[attr-defined]
    logger.addHandler(handler)
    logger.setLevel(name.upper())
    os.environ["RUNTIME__LOG_LEVEL"] = DLT_LEVEL[name]


def progress_name(requested: str | None, source: str) -> str:
    """Return the flag, else `[sources.<source>] progress`, else `log`."""
    name = requested or dlt.config.get(f"sources.{source}.progress", str)
    name = name or DEFAULT_PROGRESS
    if name not in PROGRESS:
        raise ValueError(f"unknown progress {name!r}. Choose one of {list(PROGRESS)}")
    return name


def collector(name: str) -> Collector | str | None:
    """Return the value for `dlt.pipeline(progress=...)`. `none` returns None.

    `log` writes through our `ingestion.progress` logger. The other names
    need their package, which this project does not install. A missing
    package is a clear error.
    """
    if name == "none":
        return None
    if name == "log":
        return dlt.progress.log(
            logger=logging.getLogger(f"{LOGGER}.progress"), dump_system_stats=False
        )
    package = PACKAGES[name]
    if importlib.util.find_spec(package) is None:
        raise ValueError(
            f"progress {name!r} needs the {package!r} package. Install it "
            f"(`uv add {package}`) or use --progress log."
        )
    return name
