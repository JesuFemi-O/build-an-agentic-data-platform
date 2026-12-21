"""The `emails` resource declares its text columns, so an empty one still exists."""

from datetime import date
from email.message import EmailMessage

import duckdb
from test_inbox_source import DEST, boxes  # noqa: F401 - boxes is a fixture

from ingestion import factory


def test_text_columns_exist_when_a_load_has_no_plain_text(boxes, tmp_path):  # noqa: F811
    msg = EmailMessage()
    msg["From"] = "Receipts <noreply@ride.example>"
    msg["Subject"] = "Html only"
    msg["Message-ID"] = "<html-only@example.com>"
    msg.set_content("<p>Total 1</p>", subtype="html")
    boxes["personal"].messages[1] = (date(2026, 1, 1), msg.as_bytes())
    factory.run("inbox", "personal", DEST)
    sql = "select text_plain, text_html from inbox.emails"
    with duckdb.connect(str(tmp_path / "data" / "raw.duckdb")) as con:
        plain, html = con.execute(sql).fetchone()
    assert plain is None
    assert html
