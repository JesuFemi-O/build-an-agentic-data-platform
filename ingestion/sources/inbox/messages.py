"""Decode one raw RFC 822 email into one row. Pure: no dlt, no I/O.

Row shape (the column names are a contract for the inbox source and dbt staging):

- ``inbox_id`` (str): the inbox the message came from.
- ``message_id`` (str): the Message-ID header, trimmed, without ``<>`` and in
  lowercase, or ``sha256:<hex of raw bytes>`` when the header is missing or
  empty. With ``inbox_id`` it is the merge key.
- ``uid`` (int) and ``uidvalidity`` (int): the IMAP position of the message.
- ``raw`` (bytes): the full message, unchanged.
- ``sender``, ``subject``, ``date`` (str | None): the From, Subject and Date
  headers, decoded to text. ``date`` stays as the header text.
- ``text_html`` and ``text_plain`` (str | None): the first part of each type,
  decoded with that part's own charset. ``None`` when the part is absent.
  A missing, us-ascii or unknown charset is read as utf-8, with replacement
  characters for bytes that are not valid utf-8. Attached messages are skipped.

No other header is kept. In particular, To and Cc are dropped.
"""

import email
import hashlib
from collections.abc import Iterator
from email.message import EmailMessage
from email.policy import default
from typing import Any

FALLBACK_PREFIX = "sha256:"


def fallback_key(raw: bytes) -> str:
    """Return a stable key for a message with no Message-ID."""
    return FALLBACK_PREFIX + hashlib.sha256(raw).hexdigest()


def _header(msg: EmailMessage, name: str) -> str | None:
    value = msg.get(name)
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _message_id(msg: EmailMessage) -> str | None:
    """Return the Message-ID without spaces and ``<>``, in lowercase.

    The key ignores case on purpose, so ids that differ only in case match.
    With ``<id> (comment)`` only the text between the brackets is kept.
    """
    value = _header(msg, "Message-ID")
    if value is None:
        return None
    start = value.find("<")
    end = value.find(">", start + 1) if start != -1 else -1
    if end != -1:
        value = value[start + 1 : end]
    return value.strip("<> \t\r\n").lower() or None


def _decode(payload: bytes, charset: str | None) -> str:
    """Decode with the declared charset, else utf-8, else utf-8 with replacement."""
    if charset and charset.lower() not in ("us-ascii", "ascii"):
        try:
            return payload.decode(charset)
        except (LookupError, UnicodeDecodeError):
            pass
    try:
        return payload.decode("utf-8")
    except UnicodeDecodeError:
        return payload.decode("utf-8", errors="replace")


def _text_parts(msg: EmailMessage) -> Iterator[EmailMessage]:
    """Yield leaf parts, without entering attached messages."""
    if msg.get_content_type() == "message/rfc822":
        return
    if msg.is_multipart():
        for child in msg.iter_parts():
            yield from _text_parts(child)
    else:
        yield msg


def _part_text(msg: EmailMessage, subtype: str) -> str | None:
    """Return the first text part of a subtype, decoded with its own charset."""
    for part in _text_parts(msg):
        if part.get_content_type() != f"text/{subtype}":
            continue
        if part.get_content_disposition() == "attachment":
            continue
        payload = part.get_payload(decode=True) or b""
        return _decode(payload, part.get_content_charset())
    return None


def to_row(raw: bytes, inbox_id: str, uid: int, uidvalidity: int) -> dict[str, Any]:
    """Decode raw message bytes into one row."""
    msg = email.message_from_bytes(raw, policy=default)
    return {
        "inbox_id": inbox_id,
        "message_id": _message_id(msg) or fallback_key(raw),
        "uid": uid,
        "uidvalidity": uidvalidity,
        "raw": raw,
        "sender": _header(msg, "From"),
        "subject": _header(msg, "Subject"),
        "date": _header(msg, "Date"),
        "text_html": _part_text(msg, "html"),
        "text_plain": _part_text(msg, "plain"),
    }
