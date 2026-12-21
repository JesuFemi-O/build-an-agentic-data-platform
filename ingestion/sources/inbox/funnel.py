"""Log lines for the inbox source: one funnel line per sender group.

Every line starts with a tag, `[inbox <profile>/<group>]` or `[inbox <profile>]`.
No line holds a credential, an address or a message header.
"""

import logging
from datetime import date
from typing import Any

from ingestion.sources.inbox import imap

log = logging.getLogger(__name__)


def tag(inbox_id: str, group: str | None = None) -> str:
    """Return the log tag for a profile, or for one of its sender groups."""
    return f"[inbox {inbox_id}/{group}]" if group else f"[inbox {inbox_id}]"


def search_groups(
    client: Any,
    groups: list,
    first: dict[str, int],
    since: date | None,
    inbox_id: str,
) -> dict[str, list[int]]:
    """Search each group for new UIDs and log its funnel line.

    `found` counts every match in the folder. `new` counts the matches past the
    group's cursor. The cursor is the highest UID read in earlier runs. The
    count of all matches costs one more search, so it runs only at info level
    or lower, and only when a cursor exists.
    """
    new = {}
    for group in groups:
        start = first[group.name]
        extra = start > 1 and since is None and log.isEnabledFor(logging.INFO)
        total = len(imap.search(client, group.query, 1)) if extra else None
        new[group.name] = imap.search(client, group.query, start, since)
        if not log.isEnabledFor(logging.INFO):
            continue
        found = len(new[group.name]) if total is None else total
        if since is not None:
            line = "%s %s found since %s (cursor not used)"
            log.info(line, tag(inbox_id, group.name), f"{found:,}", since)
            continue
        cursor = f"cursor UID {start - 1}" if start > 1 else "no cursor yet"
        log.info(
            "%s %s found, %s new (%s)",
            tag(inbox_id, group.name),
            f"{found:,}",
            f"{len(new[group.name]):,}",
            cursor,
        )
    return new


def windows(
    found: dict[str, list[int]],
    cap: int,
    inbox_id: str,
    since: date | None,
) -> dict[str, list[int]]:
    """Cap each group's UIDs, and log one line for each group that hit the cap."""
    then = (
        "A since run moves no cursor: use a later date or max_messages = 0"
        if since
        else "Run again to read them"
    )
    read = {}
    for name, uids in found.items():
        read[name] = uids[:cap] if cap else uids
        left = len(uids) - len(read[name])
        if left:
            msg = "%s stopped at max_messages=%d, messages left: %d. %s."
            log.info(msg, tag(inbox_id, name), cap, left, then)
    return read
