"""Tests for decoding synthetic inbox messages into rows."""

import hashlib
from pathlib import Path

import pytest

from ingestion.sources.inbox.messages import fallback_key, to_row

FIXTURES = Path(__file__).parent / "fixtures" / "inbox"


def row(name: str) -> dict:
    raw = (FIXTURES / name).read_bytes()
    return to_row(raw, inbox_id="inbox-a", uid=7, uidvalidity=99)


def test_multipart_has_both_parts_and_keeps_raw() -> None:
    raw = (FIXTURES / "multipart.eml").read_bytes()
    result = row("multipart.eml")
    assert result["raw"] == raw
    assert result["text_plain"].strip() == "Total: 1500 NGN"
    assert "<p>Total: 1500 NGN</p>" in result["text_html"]
    assert result["message_id"] == "ord-1001@example.com"


def test_position_columns_are_passed_through() -> None:
    result = row("multipart.eml")
    assert (result["inbox_id"], result["uid"], result["uidvalidity"]) == (
        "inbox-a",
        7,
        99,
    )


def test_only_four_headers_are_kept() -> None:
    result = row("multipart.eml")
    assert result["sender"] == "Shop Example <orders@example.com>"
    assert result["subject"] == "Your order ORD-1001"
    assert result["date"] == "Mon, 02 Mar 2026 10:15:00 +0000"
    assert "reader@example.org" not in {v for k, v in result.items() if k != "raw"}


def test_quoted_printable_utf8_naira() -> None:
    html = row("qp_naira.eml")["text_html"]
    assert "\u20a62,500 for order ORD-1002" in html
    assert 'style="color:red"' in html


def test_latin1_pound() -> None:
    assert row("latin1_pound.eml")["text_plain"].strip() == "Total: \u00a312.50"


def test_mixed_charsets_decode_per_part() -> None:
    result = row("mixed_charsets.eml")
    assert result["text_plain"].strip() == "Total: \u00a312.50 \u20ac 3"
    assert "\u20a6900" in result["text_html"]


def test_missing_message_id_uses_stable_hash() -> None:
    raw = (FIXTURES / "no_message_id.eml").read_bytes()
    expected = "sha256:" + hashlib.sha256(raw).hexdigest()
    assert row("no_message_id.eml")["message_id"] == expected
    assert row("no_message_id.eml")["message_id"] == expected


def test_html_only_has_no_plain_text() -> None:
    result = row("html_only.eml")
    assert result["text_plain"] is None
    assert "Only HTML here" in result["text_html"]


def test_plain_only_has_no_html() -> None:
    assert row("no_message_id.eml")["text_html"] is None


def test_unknown_charset_falls_back_to_utf8_with_replacement() -> None:
    assert row("bogus_charset.eml")["text_plain"].strip() == "Total: \ufffd12 ok"


def test_ascii_label_with_utf8_bytes_decodes_as_utf8() -> None:
    assert row("ascii_label_utf8.eml")["text_plain"].strip() == "Total: \u20a6700"


def test_attached_message_is_not_searched() -> None:
    result = row("attached_message.eml")
    assert result["text_plain"].strip() == "Outer body"
    assert result["text_html"] is None


def test_row_has_exactly_these_columns() -> None:
    assert set(row("multipart.eml")) == {
        "inbox_id",
        "message_id",
        "uid",
        "uidvalidity",
        "raw",
        "sender",
        "subject",
        "date",
        "text_html",
        "text_plain",
    }


def _id_of(header: str) -> tuple[bytes, str]:
    raw = f"Message-ID: {header}\r\nSubject: x\r\n\r\nbody\r\n".encode()
    return raw, to_row(raw, inbox_id="inbox-a", uid=1, uidvalidity=1)["message_id"]


@pytest.mark.parametrize(
    "header",
    [
        "<ABC@Example.com>",
        "abc@example.com",
        " <abc@example.com> ",
        "<abc@example.com> (comment)",
    ],
)
def test_message_id_is_normalised(header: str) -> None:
    assert _id_of(header)[1] == "abc@example.com"


def test_empty_brackets_use_the_fallback_key() -> None:
    raw, result = _id_of("<>")
    assert result == fallback_key(raw)
