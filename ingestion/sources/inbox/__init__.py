"""The inbox source: Gmail messages read over IMAP (ADR 0006, ADR 0007).

Adapted from dlt's verified inbox source. See ORIGIN.md for the upstream commit.

One profile reads one inbox. `inbox_id` is the profile name, never an address.
Config for a profile comes from `[sources.inbox.<profile>]`, with shared
defaults in `[sources.inbox]`. A profile with its own `senders` table uses
only that table.

Sender groups: `[sources.inbox.senders.<group>]` has `from` (addresses or
domains) and an optional `subject` list. Each group has its own cursor, the
highest UID it has read. A new group, or a group whose filter changed, starts
at UID 1. The other groups keep their cursors. A removed group is no longer
read. Its state stays and its rows stay. A new UIDVALIDITY or folder resets
every group.

Run size: `max_messages` (default 2000, 0 for no cap) applies per group per
run. Each group reads the lowest N of its own new UIDs, and its cursor moves to
the highest UID it read. So a backfilling group does not hold back new mail of
the other groups. The run fetches the union of the groups' windows once. dlt
keeps rows and state only when a run succeeds. A large backfill therefore makes
progress over several runs, and a failure loses only the current run. A group
that stops at the cap logs how many messages are left. A normal run continues
where the last one stopped.

With `since`, every group reads from that date and no cursor moves. A `since`
run on a new inbox therefore sets no cursors. The next normal run reads the
whole history once, and merge removes the duplicates. The cap applies to a
`since` run too. Each group reads its oldest N UIDs. A `since` run does not
continue where the last one stopped: a repeat run with the same date reads the
same N again. Use a later date, or set `max_messages = 0` for
that run (for example `SOURCES__INBOX__MAX_MESSAGES=0`).

Each message loads once, merged on `(inbox_id, message_id)`. `sender_group` is
the first group, in config order, whose filter matches the From and Subject
headers. Gmail search is broader than this local match (it also reads display
names, for example). A message that Gmail finds but no local filter matches
gets `sender_group = "unmatched"`, so a parser never gets the wrong sender.

dlt's own `incremental` drops rows below its last value, so it cannot reload
a group or backfill with `since`. The cursors are kept by hand in resource state.
"""

import hashlib
import json
import logging
import re
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date
from email.utils import parseaddr
from typing import Any

import dlt
from dlt.common.typing import TSecretStrValue
from dlt.extract import DltResource

from ingestion.sources.inbox import imap
from ingestion.sources.inbox.messages import to_row

log = logging.getLogger(__name__)

PRIMARY_KEY = ("inbox_id", "message_id")
GROUP_NAME = re.compile(r"^[a-z][a-z0-9_]*$")
UNMATCHED = "unmatched"


@dataclass(frozen=True)
class SenderGroup:
    """One named filter: any `senders` value, and any `subjects` value if set."""

    name: str
    senders: tuple[str, ...]
    subjects: tuple[str, ...] = ()

    @property
    def query(self) -> str:
        return imap.gmail_query(self.senders, self.subjects)

    @property
    def fingerprint(self) -> str:
        """A short hash of the filter. Order and case do not change it."""
        spec = [
            sorted(v.lower() for v in self.senders),
            sorted(v.lower() for v in self.subjects),
        ]
        return hashlib.sha256(json.dumps(spec).encode()).hexdigest()[:16]

    def matches(self, sender: str | None, subject: str | None) -> bool:
        """Apply the filter to decoded headers, like Gmail does in most cases."""
        address = parseaddr(sender or "")[1].lower()
        from_ok = any(_address_matches(address, v.lower()) for v in self.senders)
        text = (subject or "").lower()
        return from_ok and (
            not self.subjects or any(s.lower() in text for s in self.subjects)
        )


def _address_matches(address: str, value: str) -> bool:
    if "@" in value:
        return address == value
    return address.endswith(("@" + value, "." + value))


def parse_groups(senders: dict[str, Any]) -> list[SenderGroup]:
    """Check the `senders` config and return the groups in config order."""
    if not senders:
        raise ValueError("inbox: configure at least one [sources.inbox.senders.*]")
    groups = []
    for name, spec in senders.items():
        if not GROUP_NAME.match(name) or name == UNMATCHED:
            raise ValueError(f"inbox: bad sender group name {name!r}")
        extra = set(spec) - {"from", "subject"}
        if extra:
            raise ValueError(f"inbox: group {name!r} has unknown keys {sorted(extra)}")
        group = SenderGroup(
            name, tuple(spec.get("from", ())), tuple(spec.get("subject", ()))
        )
        group.query  # noqa: B018 - raises ValueError for a bad value now, not mid-run
        groups.append(group)
    return groups


def mailbox_changed(state: dict[str, Any], uidvalidity: int, folder: str) -> bool:
    """True if the stored cursors belong to another UIDVALIDITY or folder."""
    if "uidvalidity" not in state:
        return False
    return (state["uidvalidity"], state["folder"]) != (uidvalidity, folder)


def group_reset(state: dict[str, Any], group: SenderGroup) -> str | None:
    """Return why a group starts at UID 1, or None if its cursor is valid."""
    saved = state.get("groups", {}).get(group.name)
    if saved is None:
        return "new group"
    if saved["fingerprint"] != group.fingerprint:
        return "filter changed"
    return None


def start_uid(state: dict[str, Any], group: SenderGroup) -> int:
    """Return the first UID the group reads. Call after a mailbox reset check."""
    if group_reset(state, group):
        return 1
    return int(state["groups"][group.name]["last_uid"]) + 1


def window(uids: list[int], max_messages: int) -> list[int]:
    """Return the lowest `max_messages` UIDs of a sorted list. 0 means all."""
    return uids[:max_messages] if max_messages else uids


def save_cursors(
    state: dict[str, Any],
    mailbox: tuple[int, str],
    groups: list[SenderGroup],
    read: dict[str, list[int]],
) -> None:
    """Store each group's cursor after every row of the run is yielded.

    `read` holds each group's window. A window is the lowest UIDs of the
    group's own search, so the cursor never passes a UID the group did not read.
    """
    if "uidvalidity" not in state or mailbox_changed(state, *mailbox):
        state.update(uidvalidity=mailbox[0], folder=mailbox[1], groups={})
    for group in groups:
        last = max([start_uid(state, group) - 1, *read[group.name]])
        state["groups"][group.name] = {
            "fingerprint": group.fingerprint,
            "last_uid": last,
        }


def first_group(row: dict[str, Any], groups: list[SenderGroup]) -> str:
    """Return the first group whose filter matches the row's headers."""
    for group in groups:
        if group.matches(row["sender"], row["subject"]):
            return group.name
    return UNMATCHED


def _starts(
    state: dict[str, Any], groups: list[SenderGroup], inbox_id: str
) -> dict[str, int]:
    starts = {}
    for group in groups:
        reason = group_reset(state, group)
        if reason and state.get("groups"):
            log.info(
                "inbox %s: group %s: %s, reading from UID 1",
                inbox_id,
                group.name,
                reason,
            )
        starts[group.name] = start_uid(state, group)
    return starts


def _windows(
    found: dict[str, list[int]], max_messages: int, inbox_id: str, since: date | None
) -> dict[str, list[int]]:
    """Cap each group's UIDs, and log one line for each group that hit the cap."""
    then = (
        "A since run moves no cursor: use a later date or max_messages = 0"
        if since
        else "Run again to read them"
    )
    read = {}
    for name, uids in found.items():
        read[name] = window(uids, max_messages)
        left = len(uids) - len(read[name])
        if left:
            msg = "inbox %s: [%s] stopped at max_messages=%d, messages left: %d. %s."
            log.info(msg, inbox_id, name, max_messages, left, then)
    return read


@dlt.source(name="inbox")
def inbox(  # noqa: PLR0913 - each argument is one config key
    profile: str | None = None,
    since: date | None = None,
    host: str = dlt.config.value,
    folder: str = dlt.config.value,
    senders: dict[str, Any] = dlt.config.value,
    batch_size: int = 100,
    timeout: float = 60.0,
    max_messages: int = 2000,
    email_account: TSecretStrValue = dlt.secrets.value,
    password: TSecretStrValue = dlt.secrets.value,
) -> DltResource:
    """Return the `emails` resource for one inbox."""
    inbox_id = profile or "default"
    groups = parse_groups(senders)
    if max_messages < 0:
        raise ValueError("inbox: max_messages must be 0 (no cap) or more")

    @dlt.resource(primary_key=PRIMARY_KEY, write_disposition="merge")
    def emails() -> Iterator[list[dict[str, Any]]]:
        state = dlt.current.resource_state()
        with imap.session(host, email_account, password, timeout) as client:
            mailbox = (imap.open_folder(client, folder), folder)
            current = state
            if mailbox_changed(state, *mailbox):
                log.info("inbox %s: UIDVALIDITY or folder changed, reloading", inbox_id)
                current = {}
            starts = _starts(current, groups, inbox_id)
            found = {
                g.name: imap.search(client, g.query, starts[g.name], since)
                for g in groups
            }
            read = _windows(found, max_messages, inbox_id, since)
            uids = sorted(set().union(*read.values()))
            log.info("inbox %s: %d messages to read", inbox_id, len(uids))
            for batch in imap.fetch(client, uids, batch_size):
                rows = [to_row(raw, inbox_id, uid, mailbox[0]) for uid, raw in batch]
                for row in rows:
                    row["sender_group"] = first_group(row, groups)
                yield rows
            if since is None:
                save_cursors(state, mailbox, groups, read)

    return emails
