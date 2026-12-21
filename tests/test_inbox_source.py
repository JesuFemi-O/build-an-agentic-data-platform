"""The inbox source runs offline: real dlt and DuckDB, a fake IMAP server.

Only `imap.login` is replaced. The fake client answers the IMAP commands that
`imap.py` sends. Every message is synthetic: example.com addresses only.
"""

import logging
import re
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from email.message import EmailMessage
from email.utils import format_datetime
from pathlib import Path

import duckdb
import pytest
from dlt.common.configuration.container import Container
from dlt.common.configuration.providers import EnvironProvider, StringTomlProvider
from dlt.common.configuration.specs.config_providers_context import (
    ConfigProvidersContainer,
)
from dlt.common.configuration.specs.pluggable_run_context import PluggableRunContext

from ingestion import factory, ledger
from ingestion.sources.inbox import imap

DEST = "raw_dev"
QUERY = "from:uber.com OR from:glovoapp.com"
NARROW = "from:uber.com"
PASSWORDS = {"personal": "fake-pw-Q7zXk2", "work": "fake-pw-M4vRt9"}
ACCOUNTS = {"personal": "inbox-one@example.com", "work": "inbox-two@example.com"}

CONFIG = f"""
[destination.raw_dev]
destination_type = "duckdb"

[sources.inbox]
instances = ["personal", "work"]
host = "imap.example.com"
folder = "[Gmail]/All Mail"
query = "from:uber.com OR from:glovoapp.com"
batch_size = 2
timeout = 5

[sources.inbox.personal]
email_account = "{ACCOUNTS["personal"]}"
password = "{PASSWORDS["personal"]}"

[sources.inbox.work]
email_account = "{ACCOUNTS["work"]}"
password = "{PASSWORDS["work"]}"
"""


def make_email(n: int, day: date) -> bytes:
    msg = EmailMessage()
    msg["From"] = "receipts@example.com"
    msg["Subject"] = f"Receipt {n}"
    msg["Date"] = format_datetime(datetime(day.year, day.month, day.day, tzinfo=UTC))
    msg["Message-ID"] = f"<receipt-{n}@example.com>"
    msg.set_content(f"Total {n}")
    msg.add_alternative(f"<p>Total {n}</p>", subtype="html")
    return msg.as_bytes()


@dataclass
class Mailbox:
    """One fake Gmail folder: uid -> (internal date, raw message)."""

    uidvalidity: int = 1
    messages: dict[int, tuple[date, bytes]] = field(default_factory=dict)
    searches: list[tuple] = field(default_factory=list)
    fetches: int = 0
    # UIDs that only the broad QUERY matches, not NARROW.
    broad_only: set[int] = field(default_factory=set)
    uid_after_body: bool = False
    # (fetch number, status): answer that FETCH with a NO or BAD status.
    fail_fetch: tuple[int, str] | None = None

    def add(self, uid: int, n: int, day: date = date(2024, 6, 1)) -> None:
        self.messages[uid] = (day, make_email(n, day))


class FakeImap:
    """Answers EXAMINE, UID SEARCH and UID FETCH like Gmail does."""

    def __init__(self, box: Mailbox) -> None:
        self.box = box
        self.logged_out = False

    def select(self, mailbox: str, readonly: bool = False):
        assert readonly is True
        assert mailbox == '"[Gmail]/All Mail"'
        return "OK", [str(len(self.box.messages)).encode()]

    def response(self, code: str):
        assert code == "UIDVALIDITY"
        return code, [str(self.box.uidvalidity).encode()]

    def uid(self, command: str, *args: str):
        return getattr(self, f"_{command.lower()}")(*args)

    def _search(self, *args: str):
        self.box.searches.append(args)
        assert args[0] == "X-GM-RAW"
        assert args[1] in (f'"{QUERY}"', f'"{NARROW}"')
        uids = sorted(self.box.messages)
        if args[1] == f'"{NARROW}"':
            uids = [u for u in uids if u not in self.box.broad_only]
        if args[2] == "SINCE":
            since = _parse(args[3])
            uids = [u for u in uids if self.box.messages[u][0] >= since]
        else:
            low = int(args[3].split(":")[0])
            # Real IMAP: `n:*` always includes the highest UID.
            uids = [u for u in uids if u >= low] or uids[-1:]
        return "OK", [" ".join(str(u) for u in uids).encode()]

    def _fetch(self, uid_set: str, items: str):
        assert items == "(UID BODY.PEEK[])"
        self.box.fetches += 1
        if self.box.fail_fetch and self.box.fail_fetch[0] == self.box.fetches:
            return self.box.fail_fetch[1], [b"server error"]
        data: list = []
        for i, uid in enumerate(int(u) for u in uid_set.split(",")):
            raw = self.box.messages[uid][1]
            if self.box.uid_after_body:
                head, tail = f"{i + 1} (BODY[] {{{len(raw)}}}", f" UID {uid})"
            else:
                head, tail = f"{i + 1} (UID {uid} BODY[] {{{len(raw)}}}", ")"
            data += [(head.encode(), raw), tail.encode()]
        return "OK", data

    def logout(self) -> None:
        self.logged_out = True


def _parse(text: str) -> date:
    d, mon, y = text.split("-")
    return date(int(y), imap.MONTHS.index(mon) + 1, int(d))


@pytest.fixture
def boxes(tmp_path, monkeypatch) -> dict[str, Mailbox]:
    """Run with a tmp DuckDB, test config and one fake mailbox per instance."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("DLT_DATA_DIR", str(tmp_path / "dlt_data"))
    monkeypatch.setenv(
        "DESTINATION__RAW_DEV__CREDENTIALS", str(tmp_path / "data" / "raw.duckdb")
    )
    mailboxes = {name: Mailbox() for name in ACCOUNTS}
    by_account = {ACCOUNTS[n]: (PASSWORDS[n], box) for n, box in mailboxes.items()}

    def fake_login(host: str, email_account: str, password: str, timeout: float):
        assert (host, timeout) == ("imap.example.com", 5)
        expected, box = by_account[email_account]
        assert password == expected
        return FakeImap(box)

    monkeypatch.setattr(imap, "login", fake_login)
    providers = ConfigProvidersContainer(
        [EnvironProvider(), StringTomlProvider(CONFIG)]
    )
    with Container()[PluggableRunContext].use_providers(providers):
        yield mailboxes


def _rows(tmp_path: Path, where: str = "true") -> list[tuple]:
    sql = (
        "select inbox_id, message_id, uid, uidvalidity from inbox.emails "
        f"where {where} order by inbox_id, uid"
    )
    with duckdb.connect(str(tmp_path / "data" / "raw.duckdb")) as con:
        return con.execute(sql).fetchall()


def _loaded(n: int = 1) -> list[int]:
    """Rows of `emails` in the last n runs, oldest first."""
    runs = reversed(ledger.read_runs(DEST, last=n))
    return [r["rows_by_table"].get("emails", 0) for r in runs]


def test_first_run_loads_every_match(boxes, tmp_path):
    for uid in (1, 2, 3):
        boxes["personal"].add(uid, uid)
    factory.run("inbox", "personal", DEST)
    rows = _rows(tmp_path)
    assert [r[2] for r in rows] == [1, 2, 3]
    assert {r[0] for r in rows} == {"personal"}
    assert rows[0][1] == "<receipt-1@example.com>"
    assert boxes["personal"].fetches == 2  # batch_size is 2
    assert boxes["personal"].searches[0][2:] == ("UID", "1:*")


def test_row_has_decoded_columns(boxes, tmp_path):
    boxes["personal"].add(1, 1)
    factory.run("inbox", "personal", DEST)
    sql = "select subject, text_plain, text_html from inbox.emails"
    with duckdb.connect(str(tmp_path / "data" / "raw.duckdb")) as con:
        subject, plain, html = con.execute(sql).fetchone()
    assert subject == "Receipt 1"
    assert plain.strip() == "Total 1"
    assert html.strip() == "<p>Total 1</p>"


def test_second_run_loads_only_new_uids(boxes, tmp_path):
    box = boxes["personal"]
    for uid in (1, 2, 3):
        box.add(uid, uid)
    factory.run("inbox", "personal", DEST)
    box.add(4, 4)
    factory.run("inbox", "personal", DEST)
    factory.run("inbox", "personal", DEST)
    assert _loaded(3) == [3, 1, 0]
    assert [s[3] for s in box.searches] == ["1:*", "4:*", "5:*"]
    assert len(_rows(tmp_path)) == 4


def test_instances_with_the_same_uids_do_not_collide(boxes, tmp_path):
    # Same UIDs and the same Message-IDs in two inboxes.
    for name in ("personal", "work"):
        for uid in (1, 2):
            boxes[name].add(uid, uid)
    factory.run_all("inbox", "all", DEST)
    rows = _rows(tmp_path)
    assert len(rows) == 4
    assert sorted({r[0] for r in rows}) == ["personal", "work"]


def test_uidvalidity_change_reloads_the_instance(boxes, tmp_path):
    box = boxes["personal"]
    for uid in (1, 2):
        box.add(uid, uid)
    factory.run("inbox", "personal", DEST)
    # The server renumbers the folder: same messages, new UIDs.
    box.uidvalidity = 2
    box.messages = {uid + 100: msg for uid, msg in box.messages.items()}
    factory.run("inbox", "personal", DEST)
    assert _loaded(2) == [2, 2]
    assert box.searches[-1][3] == "1:*"
    rows = _rows(tmp_path)
    assert [(r[2], r[3]) for r in rows] == [(101, 2), (102, 2)]
    box.add(103, 3)
    factory.run("inbox", "personal", DEST)
    assert _loaded() == [1]


def test_since_backfills_without_duplicates_or_cursor_change(boxes, tmp_path):
    box = boxes["personal"]
    box.add(1, 1, date(2023, 1, 10))
    box.add(2, 2, date(2024, 3, 5))
    box.add(3, 3, date(2024, 6, 1))
    factory.run("inbox", "personal", DEST)
    factory.run("inbox", "personal", DEST, since=date(2024, 1, 1))
    assert box.searches[-1][2:] == ("SINCE", "01-Jan-2024")
    assert _loaded() == [2]
    assert len(_rows(tmp_path)) == 3
    # The backfill did not move the cursor.
    factory.run("inbox", "personal", DEST)
    assert box.searches[-1][3] == "4:*"


def test_folder_and_query_are_quoted():
    assert imap.quote("[Gmail]/All Mail") == '"[Gmail]/All Mail"'
    assert imap.quote('a "b" \\c') == '"a \\"b\\" \\\\c"'
    assert imap.imap_date(date(2024, 2, 3)) == "03-Feb-2024"


def test_session_logs_out_after_an_error(monkeypatch):
    client = FakeImap(Mailbox())
    monkeypatch.setattr(imap, "login", lambda *args: client)
    with pytest.raises(RuntimeError), imap.session("h", "a", "p"):
        raise RuntimeError("boom")
    assert client.logged_out


def test_no_credential_in_logs_rows_or_files(boxes, tmp_path, caplog):
    for uid in (1, 2):
        boxes["personal"].add(uid, uid)
        boxes["work"].add(uid, uid)
    with caplog.at_level(logging.DEBUG):
        infos = factory.run_all("inbox", "all", DEST)
    secrets = [*PASSWORDS.values(), *ACCOUNTS.values()]
    text = caplog.text + "".join(str(i) for i in infos)
    text += str(ledger.read_runs(DEST))
    assert [s for s in secrets if s in text] == []
    # Rows, dlt state, the trace and the DuckDB file are all on disk here.
    leaks = [
        str(path.relative_to(tmp_path))
        for path in tmp_path.rglob("*")
        if path.is_file()
        and re.search("|".join(map(re.escape, secrets)).encode(), path.read_bytes())
    ]
    assert leaks == []


def test_query_change_reloads_older_matches(boxes, tmp_path, monkeypatch, caplog):
    box = boxes["personal"]
    for uid in (1, 2, 3):
        box.add(uid, uid)
    box.broad_only = {1}
    monkeypatch.setenv("SOURCES__INBOX__PERSONAL__QUERY", NARROW)
    factory.run("inbox", "personal", DEST)
    assert [r[2] for r in _rows(tmp_path)] == [2, 3]
    # A broader query must find UID 1, which is below the cursor.
    monkeypatch.delenv("SOURCES__INBOX__PERSONAL__QUERY")
    with caplog.at_level(logging.INFO):
        factory.run("inbox", "personal", DEST)
    assert "query changed, reloading" in caplog.text
    assert box.searches[-1][2:] == ("UID", "1:*")
    assert [r[2] for r in _rows(tmp_path)] == [1, 2, 3]


def test_uid_after_the_body_is_read(boxes, tmp_path):
    boxes["personal"].uid_after_body = True
    for uid in (5, 7):
        boxes["personal"].add(uid, uid)
    factory.run("inbox", "personal", DEST)
    assert [r[2] for r in _rows(tmp_path)] == [5, 7]


def test_fetch_without_uid_fails():
    with pytest.raises(imap.ImapError, match="no UID"):
        imap._parse_fetch([(b"1 (BODY[] {1}", b"x"), b")"])


@pytest.mark.parametrize("status", ["NO", "BAD"])
def test_failed_run_keeps_the_cursor(boxes, tmp_path, status):
    box = boxes["personal"]
    for uid in (1, 2):
        box.add(uid, uid)
    factory.run("inbox", "personal", DEST)
    for uid in (3, 4, 5):
        box.add(uid, uid)
    # The first batch (3, 4) is read, then the second FETCH fails.
    box.fail_fetch = (box.fetches + 2, status)
    with pytest.raises(Exception, match="IMAP FETCH failed"):
        factory.run("inbox", "personal", DEST)
    assert ledger.read_runs(DEST, last=1)[0]["status"] == "failed"
    box.fail_fetch = None
    factory.run("inbox", "personal", DEST)
    assert box.searches[-1][3] == "3:*"
    assert [r[2] for r in _rows(tmp_path)] == [1, 2, 3, 4, 5]
