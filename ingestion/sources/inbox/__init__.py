"""The inbox source: Gmail messages read over IMAP (ADR 0006, ADR 0007).

Adapted from dlt's verified inbox source. See ORIGIN.md for the upstream commit.

One instance reads one inbox. `inbox_id` is the instance name, never an address.
Config for an instance comes from `[sources.inbox.<instance>]`, with shared
defaults in `[sources.inbox]`.

The cursor is the highest loaded UID. It lives in resource state with the
folder, the query and the folder's UIDVALIDITY. A change to any of the three
resets the cursor, and the next run reads every match again. Merge on
`(inbox_id, message_id)` removes the duplicates.

dlt's own `incremental` drops rows below its last value, so it cannot reload
after a UIDVALIDITY change or backfill with `since`. The cursor is kept by hand.
"""

import logging
from collections.abc import Iterator
from datetime import date
from typing import Any

import dlt
from dlt.common.typing import TSecretStrValue
from dlt.extract import DltResource

from ingestion.sources.inbox import imap
from ingestion.sources.inbox.messages import to_row

log = logging.getLogger(__name__)

PRIMARY_KEY = ("inbox_id", "message_id")


# A cursor is only valid for the folder, query and UIDVALIDITY it was read with.
SCOPE_KEYS = ("uidvalidity", "folder", "query")


def changed_scope(state: dict[str, Any], scope: dict[str, Any]) -> list[str]:
    """Return the scope keys that differ from the stored cursor. Empty if none."""
    if "last_uid" not in state:
        return []
    return [key for key in SCOPE_KEYS if state.get(key) != scope[key]]


def start_uid(state: dict[str, Any], scope: dict[str, Any]) -> int:
    """Return the first UID to read. A new scope starts again from 1."""
    if "last_uid" not in state or changed_scope(state, scope):
        return 1
    return int(state["last_uid"]) + 1


def save_cursor(state: dict[str, Any], scope: dict[str, Any], last_uid: int) -> None:
    """Store the cursor. Call it only after the rows up to `last_uid` are yielded."""
    if "last_uid" not in state or changed_scope(state, scope):
        state.update(scope)
        state["last_uid"] = 0
    state["last_uid"] = max(int(state["last_uid"]), last_uid)


@dlt.source(name="inbox")
def inbox(  # noqa: PLR0913 - each argument is one config key
    instance: str | None = None,
    since: date | None = None,
    host: str = dlt.config.value,
    folder: str = dlt.config.value,
    query: str = dlt.config.value,
    batch_size: int = 100,
    timeout: float = 60.0,
    email_account: TSecretStrValue = dlt.secrets.value,
    password: TSecretStrValue = dlt.secrets.value,
) -> DltResource:
    """Return the `emails` resource for one inbox.

    With `since`, the run reads every match from that date and does not use or
    move the cursor. Merge removes the rows that are already loaded.
    """
    inbox_id = instance or "default"

    @dlt.resource(primary_key=PRIMARY_KEY, write_disposition="merge")
    def emails() -> Iterator[list[dict[str, Any]]]:
        state = dlt.current.resource_state()
        with imap.session(host, email_account, password, timeout) as client:
            scope = {
                "uidvalidity": imap.open_folder(client, folder),
                "folder": folder,
                "query": query,
            }
            first = start_uid(state, scope)
            if since is None and (changed := changed_scope(state, scope)):
                log.info(
                    "inbox %s: %s changed, reloading", inbox_id, ", ".join(changed)
                )
            uids = imap.search(client, query, start_uid=first, since=since)
            log.info("inbox %s: %d messages to read", inbox_id, len(uids))
            for batch in imap.fetch(client, uids, batch_size):
                uidvalidity = scope["uidvalidity"]
                yield [to_row(raw, inbox_id, uid, uidvalidity) for uid, raw in batch]
                if since is None and batch:
                    save_cursor(state, scope, batch[-1][0])

    return emails
