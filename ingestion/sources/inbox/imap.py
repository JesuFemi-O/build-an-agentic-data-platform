"""IMAP access for the inbox source (ADR 0006). No dlt here.

`login()` is the only function that knows how to authenticate. Swap it to move
to the Gmail API with OAuth. Tests replace it with a fake client.

The folder is opened read-only (EXAMINE), so a run never changes flags.
"""

import imaplib
import re
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from datetime import date

MONTHS = ("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec").split()
UID_IN_FETCH = re.compile(rb"\bUID (\d+)")


class ImapError(RuntimeError):
    """The IMAP server answered a command with a status other than OK."""


def login(
    host: str, email_account: str, password: str, timeout: float
) -> imaplib.IMAP4:
    """Open an SSL connection and log in with an app password.

    `timeout` (seconds) applies to the connection and to every later read.
    """
    client = imaplib.IMAP4_SSL(host, timeout=timeout)
    client.login(email_account, password)
    return client


@contextmanager
def session(
    host: str, email_account: str, password: str, timeout: float = 60.0
) -> Iterator[imaplib.IMAP4]:
    """Log in, yield the client, and always log out."""
    client = login(host, email_account, password, timeout)
    try:
        yield client
    finally:
        try:
            client.logout()
        except Exception:  # a failed logout must not hide the run result
            pass


def quote(text: str) -> str:
    """Return an IMAP quoted string. imaplib sends arguments unquoted."""
    escaped = text.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def imap_date(day: date) -> str:
    """Format a date as IMAP wants it (`01-Jan-2024`), without the locale."""
    return f"{day.day:02d}-{MONTHS[day.month - 1]}-{day.year}"


def _term(field: str, values: Sequence[str]) -> str:
    """Return `(field:"a" OR field:"b")`. Gmail has no escape inside a phrase."""
    for value in values:
        if (
            not value.strip()
            or any(c in value for c in '"\\')
            or not value.isprintable()
        ):
            raise ValueError(f"bad {field} value {value!r}: no quotes or backslashes")
    return "(" + " OR ".join(f'{field}:"{v}"' for v in values) + ")"


def gmail_query(senders: Sequence[str], subjects: Sequence[str] = ()) -> str:
    """Build an X-GM-RAW query: any sender, and any subject when given."""
    if not senders:
        raise ValueError("a sender group needs at least one `from` value")
    query = _term("from", senders)
    return f"{query} {_term('subject', subjects)}" if subjects else query


def _check(status: str, data: list, command: str) -> None:
    if status != "OK":
        raise ImapError(f"IMAP {command} failed: {data[-1]!r}")


def open_folder(client: imaplib.IMAP4, folder: str) -> int:
    """Select `folder` read-only and return its UIDVALIDITY."""
    status, data = client.select(quote(folder), readonly=True)
    _check(status, data, "EXAMINE")
    _, values = client.response("UIDVALIDITY")
    if not values or values[0] is None:
        raise ImapError(f"no UIDVALIDITY for folder {folder!r}")
    return int(values[0])


def search(
    client: imaplib.IMAP4, query: str, start_uid: int = 1, since: date | None = None
) -> list[int]:
    """Return matching UIDs in ascending order.

    `query` uses Gmail search syntax (X-GM-RAW). With `since`, the search uses
    the date and ignores `start_uid`. Without it, the search asks for UIDs from
    `start_uid` up.
    """
    criteria = ["X-GM-RAW", quote(query)]
    if since is not None:
        criteria += ["SINCE", imap_date(since)]
    else:
        criteria += ["UID", f"{start_uid}:*"]
    status, data = client.uid("SEARCH", *criteria)
    _check(status, data, "SEARCH")
    uids = sorted(int(u) for u in (data[0] or b"").split())
    # For `n:*`, IMAP returns the highest UID even when it is below n.
    return uids if since is not None else [u for u in uids if u >= start_uid]


def _uid_near(data: Sequence, i: int) -> int:
    """Return the UID for the message at `data[i]`.

    Servers may send `UID n` before the body (in the tuple header) or after it
    (in the bytes item that closes the message).
    """
    texts = [data[i][0]]
    if i + 1 < len(data) and isinstance(data[i + 1], bytes):
        texts.append(data[i + 1])
    for text in texts:
        match = UID_IN_FETCH.search(text)
        if match is not None:
            return int(match.group(1))
    raise ImapError("FETCH response has no UID")


def _parse_fetch(data: Sequence) -> list[tuple[int, bytes]]:
    """Return (uid, raw message) pairs from a UID FETCH response."""
    return [
        (_uid_near(data, i), part[1])
        for i, part in enumerate(data)
        if isinstance(part, tuple)
    ]


def fetch(
    client: imaplib.IMAP4, uids: Sequence[int], batch_size: int
) -> Iterator[list[tuple[int, bytes]]]:
    """Yield batches of (uid, raw message) pairs, in UID order.

    BODY.PEEK[] returns the full RFC 822 message without setting the Seen flag.
    """
    for i in range(0, len(uids), batch_size):
        batch = uids[i : i + batch_size]
        status, data = client.uid(
            "FETCH", ",".join(str(u) for u in batch), "(UID BODY.PEEK[])"
        )
        _check(status, data, "FETCH")
        yield sorted(_parse_fetch(data))
