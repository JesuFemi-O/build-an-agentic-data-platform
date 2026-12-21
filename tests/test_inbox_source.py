"""The inbox source runs offline: real dlt and DuckDB, a fake IMAP server.

Only `imap.login` is replaced. The fake applies each group's From and Subject
filter. Every message is synthetic, with `.example` addresses only.
"""

import email
import logging
import re
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from email.message import EmailMessage
from email.utils import format_datetime, parseaddr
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
from ingestion.sources.inbox import SenderGroup, imap, parse_groups

DEST = "raw_dev"
PASSWORDS = {"personal": "fake-pw-Q7zXk2", "work": "fake-pw-M4vRt9"}
ACCOUNTS = {"personal": "inbox-one@example.com", "work": "inbox-two@example.com"}
DAY = date(2024, 6, 1)

BASE = f"""
[destination.raw_dev]
destination_type = "duckdb"
[sources.inbox]
instances = ["personal", "work"]
host = "imap.example.com"
folder = "[Gmail]/All Mail"
batch_size = 2
timeout = 5
[sources.inbox.personal]
email_account = "{ACCOUNTS["personal"]}"
password = "{PASSWORDS["personal"]}"
[sources.inbox.work]
email_account = "{ACCOUNTS["work"]}"
password = "{PASSWORDS["work"]}"
"""
RIDE = '[sources.inbox.senders.ride]\nfrom = ["ride.example"]\n'
FOOD = '[sources.inbox.senders.food]\nfrom = ["food.example"]\n'
SHOP = '[sources.inbox.senders.shop]\nfrom = ["shop.example"]\n'


def use_config(senders: str):
    providers = [EnvironProvider(), StringTomlProvider(BASE + senders)]
    return Container()[PluggableRunContext].use_providers(
        ConfigProvidersContainer(providers)
    )


def make_email(n: int, sender: str, subject: str, day: date) -> bytes:
    msg = EmailMessage()
    msg["From"] = f"Receipts <noreply@{sender}>"
    msg["Subject"] = subject or f"Receipt {n}"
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
    uid_after_body: bool = False
    # (fetch number, status): answer that FETCH with a NO or BAD status.
    fail_fetch: tuple[int, str] | None = None

    def add(self, uid: int, sender: str = "ride.example", subject: str = "", day=DAY):
        self.messages[uid] = (day, make_email(uid, sender, subject, day))

    def fill(self, *names: str) -> None:
        """Add one message per name, from `<name>.example`, at the next UIDs."""
        for name in names:
            self.add(max(self.messages, default=0) + 1, f"{name}.example")

    def starts(self) -> dict[str, int]:
        """The last start UID of each group, keyed by its first `from` name."""
        found = [(s[0][0], s[1][1]) for s in self.searches if s[1][0] == "UID"]
        return {f.split(".")[0]: int(r.split(":")[0]) for f, r in found}


def _gmail_match(raw: bytes, query: str) -> bool:
    """A small Gmail: any `from:` value in the address, any `subject:` value."""
    msg = email.message_from_bytes(raw)
    address = parseaddr(msg["From"])[1]
    senders = re.findall(r'from:"([^"]+)"', query)
    subjects = re.findall(r'subject:"([^"]+)"', query)
    return any(s in address for s in senders) and (
        not subjects or any(s in msg["Subject"] for s in subjects)
    )


class FakeImap:
    """Answers EXAMINE, UID SEARCH and UID FETCH like Gmail does."""

    def __init__(self, box: Mailbox) -> None:
        self.box = box
        self.logged_out = False

    def select(self, mailbox: str, readonly: bool = False):
        assert (mailbox, readonly) == ('"[Gmail]/All Mail"', True)
        return "OK", [str(len(self.box.messages)).encode()]

    def response(self, code: str):
        assert code == "UIDVALIDITY"
        return code, [str(self.box.uidvalidity).encode()]

    def uid(self, command: str, *args: str):
        return getattr(self, f"_{command.lower()}")(*args)

    def _search(self, gm_raw: str, query: str, key: str, value: str):
        assert gm_raw == "X-GM-RAW" and query.startswith('"(from:')
        self.box.searches.append(
            (re.findall(r'from:\\"([^"\\]+)', query), (key, value))
        )
        query = query[1:-1].replace('\\"', '"')
        uids = [
            u for u, m in sorted(self.box.messages.items()) if _gmail_match(m[1], query)
        ]
        if key == "SINCE":
            uids = [
                u
                for u in uids
                if self.box.messages[u][0]
                >= datetime.strptime(value, "%d-%b-%Y").date()
            ]
        else:
            low = int(value.split(":")[0])
            # Real IMAP: `n:*` always includes the highest UID in the folder.
            top = max(self.box.messages, default=0)
            uids = [u for u in uids if u >= low] + ([top] if top < low else [])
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


@pytest.fixture
def boxes(tmp_path, monkeypatch) -> dict[str, Mailbox]:
    """Run with a tmp DuckDB, test config and one fake mailbox per instance."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("DLT_DATA_DIR", str(tmp_path / "dlt_data"))
    db = str(tmp_path / "data" / "raw.duckdb")
    monkeypatch.setenv("DESTINATION__RAW_DEV__CREDENTIALS", db)
    mailboxes = {name: Mailbox() for name in ACCOUNTS}
    by_account = {ACCOUNTS[n]: (PASSWORDS[n], box) for n, box in mailboxes.items()}

    def fake_login(host: str, email_account: str, password: str, timeout: float):
        assert (host, timeout) == ("imap.example.com", 5)
        expected, box = by_account[email_account]
        assert password == expected
        return FakeImap(box)

    monkeypatch.setattr(imap, "login", fake_login)
    with use_config(RIDE + FOOD):
        yield mailboxes


def _rows(tmp_path: Path) -> list[tuple]:
    cols = "inbox_id, message_id, uid, uidvalidity, sender_group"
    sql = f"select {cols} from inbox.emails order by inbox_id, uid"
    with duckdb.connect(str(tmp_path / "data" / "raw.duckdb")) as con:
        return con.execute(sql).fetchall()


def _groups(tmp_path: Path) -> list[tuple[int, str]]:
    return [(r[2], r[4]) for r in _rows(tmp_path)]


def _loaded(n: int = 1) -> list[int]:
    runs = reversed(ledger.read_runs(DEST, last=n))
    return [r["rows_by_table"].get("emails", 0) for r in runs]


def _run() -> None:
    factory.run("inbox", "personal", DEST)


def test_first_run_loads_every_match(boxes, tmp_path):
    box = boxes["personal"]
    box.fill("ride", "food", "ride", "ride.example")  # Gmail finds 4, no filter does
    _run()
    assert [g for _, g in _groups(tmp_path)] == ["ride", "food", "ride", "unmatched"]
    assert _rows(tmp_path)[0][:2] == ("personal", "<receipt-1@example.com>")
    assert box.fetches == 2  # batch_size is 2
    assert box.starts() == {"ride": 1, "food": 1}


def test_each_group_reads_only_new_uids(boxes, tmp_path):
    box = boxes["personal"]
    box.fill("ride", "ride", "food")
    _run()
    box.add(4)
    _run()
    assert box.starts() == {"ride": 3, "food": 4}
    _run()
    assert box.starts() == {"ride": 5, "food": 4}
    assert _loaded(3) == [3, 1, 0]
    assert len(_rows(tmp_path)) == 4


def test_instances_with_the_same_uids_do_not_collide(boxes, tmp_path):
    # Same UIDs and the same Message-IDs in two inboxes.
    for name in ("personal", "work"):
        boxes[name].fill("ride", "ride")
    factory.run_all("inbox", "all", DEST)
    assert sorted({r[0] for r in _rows(tmp_path)}) == ["personal", "work"]
    assert len(_rows(tmp_path)) == 4


def test_a_new_group_backfills_only_itself(boxes, tmp_path, caplog):
    box = boxes["personal"]
    box.fill("ride", "food", "shop")
    _run()
    assert len(_rows(tmp_path)) == 2
    with use_config(RIDE + FOOD + SHOP), caplog.at_level(logging.INFO):
        _run()
    assert "group shop: new group, reading from UID 1" in caplog.text
    assert box.starts() == {"ride": 2, "food": 3, "shop": 1}
    assert _loaded() == [1]
    assert _rows(tmp_path)[-1][2:] == (3, 1, "shop")


def test_a_changed_filter_restarts_only_that_group(boxes, tmp_path, caplog):
    box = boxes["personal"]
    box.fill("ride", "food", "alt")
    _run()
    wider = RIDE.replace('["ride.example"]', '["ride.example", "alt.example"]')
    with use_config(wider + FOOD), caplog.at_level(logging.INFO):
        _run()
    assert "group ride: filter changed, reading from UID 1" in caplog.text
    assert box.starts() == {"ride": 1, "food": 3}
    assert _groups(tmp_path) == [(1, "ride"), (2, "food"), (3, "ride")]


def test_uidvalidity_change_resets_every_group(boxes, tmp_path):
    box = boxes["personal"]
    box.fill("ride", "food")
    _run()
    # The server renumbers the folder: same messages, new UIDs.
    box.uidvalidity = 2
    box.messages = {uid + 100: msg for uid, msg in box.messages.items()}
    _run()
    assert box.starts() == {"ride": 1, "food": 1}
    assert _loaded(2) == [2, 2]
    assert [(r[2], r[3]) for r in _rows(tmp_path)] == [(101, 2), (102, 2)]
    box.add(103)
    _run()
    assert _loaded() == [1]


def test_since_backfills_without_duplicates_or_cursor_change(boxes, tmp_path):
    box = boxes["personal"]
    box.add(1, day=date(2023, 1, 10))
    box.add(2, "food.example", day=date(2024, 3, 5))
    box.add(3)
    _run()
    factory.run("inbox", "personal", DEST, since=date(2024, 1, 1))
    assert [s[1] for s in box.searches[-2:]] == [("SINCE", "01-Jan-2024")] * 2
    assert _loaded() == [2]
    assert len(_rows(tmp_path)) == 3
    _run()
    assert box.starts() == {"ride": 4, "food": 3}


def test_a_message_in_two_groups_loads_once_with_the_first(boxes, tmp_path):
    alerts = RIDE.replace("ride]", "alerts]") + 'subject = ["Alert"]\n'
    box = boxes["personal"]
    box.add(1, subject="Alert 1")
    box.add(2)
    with use_config(alerts + RIDE):
        _run()
    assert _groups(tmp_path) == [(1, "alerts"), (2, "ride")]
    # Only ride reads UID 1 again. The name still follows config order.
    with use_config(alerts + RIDE.replace('e"]', 'e", "alt.example"]')):
        _run()
    assert _loaded() == [2]
    assert _groups(tmp_path) == [(1, "alerts"), (2, "ride")]


def test_senders_is_not_an_instance_but_an_instance_can_set_it(boxes, tmp_path):
    assert factory.list_instances("inbox") == ["personal", "work"]
    with pytest.raises(ValueError, match="has no instance"):
        factory.resolve_instances("inbox", "senders")
    boxes["work"].fill("shop")
    with use_config(RIDE + SHOP.replace("inbox.senders", "inbox.work.senders")):
        factory.run("inbox", "work", DEST)
    assert boxes["work"].starts() == {"shop": 1}
    assert _rows(tmp_path)[0][4] == "shop"


def test_imap_helpers_format_and_log_out(monkeypatch):
    client = FakeImap(Mailbox())
    monkeypatch.setattr(imap, "login", lambda *args: client)
    with pytest.raises(RuntimeError), imap.session("h", "a", "p"):
        raise RuntimeError("boom")
    assert client.logged_out
    assert imap.quote("[Gmail]/All Mail") == '"[Gmail]/All Mail"'
    assert imap.quote('a "b" \\c') == '"a \\"b\\" \\\\c"'
    assert imap.imap_date(date(2024, 2, 3)) == "03-Feb-2024"
    query = imap.gmail_query(["a.example", "b@c.example"], ["Credit Alert"])
    assert query == '(from:"a.example" OR from:"b@c.example") (subject:"Credit Alert")'
    for bad in ['a"b', "a\\b", " ", "a\nb"]:
        with pytest.raises(ValueError, match="bad from"):
            imap.gmail_query([bad])
    with pytest.raises(ValueError, match="at least one"):
        imap.gmail_query([])


def test_groups_are_checked_and_fingerprinted():
    with pytest.raises(ValueError, match="unknown keys"):
        parse_groups({"ride": {"from": ["x.example"], "to": ["y"]}})
    for name in ("Ride", "unmatched"):
        with pytest.raises(ValueError, match="group name"):
            parse_groups({name: {"from": ["x.example"]}})
    with pytest.raises(ValueError, match="at least one"):
        parse_groups({})
    a = SenderGroup("g", ("A.example", "b.example"))
    assert a.fingerprint == SenderGroup("g", ("b.example", "a.example")).fingerprint
    assert a.fingerprint != SenderGroup("g", ("a.example",)).fingerprint
    b, c = (SenderGroup("g", ("a.example",), (s,)) for s in ("Alert", "ALERT"))
    assert b.fingerprint == c.fingerprint
    assert a.matches("X <bill@mail.a.example>", None)
    assert not a.matches("X <bill@nota.example>", None)


def test_uid_after_the_body_is_read(boxes, tmp_path):
    boxes["personal"].uid_after_body = True
    boxes["personal"].add(5)
    boxes["personal"].add(7)
    _run()
    assert [r[2] for r in _rows(tmp_path)] == [5, 7]
    with pytest.raises(imap.ImapError, match="no UID"):
        imap._parse_fetch([(b"1 (BODY[] {1}", b"x"), b")"])


@pytest.mark.parametrize("status", ["NO", "BAD"])
def test_failed_run_keeps_the_cursors(boxes, tmp_path, status):
    box = boxes["personal"]
    box.fill("ride", "ride")
    _run()
    box.fill("ride", "ride", "ride")
    # The first batch (3, 4) is read, then the second FETCH fails.
    box.fail_fetch = (box.fetches + 2, status)
    with pytest.raises(Exception, match="IMAP FETCH failed"):
        _run()
    assert ledger.read_runs(DEST, last=1)[0]["status"] == "failed"
    box.fail_fetch = None
    _run()
    assert box.starts()["ride"] == 3
    assert [r[2] for r in _rows(tmp_path)] == [1, 2, 3, 4, 5]


def test_no_credential_in_logs_rows_or_files(boxes, tmp_path, caplog):
    for name in ("personal", "work"):
        boxes[name].fill("ride", "food")
    with caplog.at_level(logging.DEBUG):
        infos = factory.run_all("inbox", "all", DEST)
    secrets = [*PASSWORDS.values(), *ACCOUNTS.values()]
    text = caplog.text + "".join(str(i) for i in infos) + str(ledger.read_runs(DEST))
    assert [s for s in secrets if s in text] == []
    # Rows, dlt state, the trace and the DuckDB file are all on disk here.
    pattern = "|".join(map(re.escape, secrets)).encode()
    leaks = [
        str(path.relative_to(tmp_path))
        for path in tmp_path.rglob("*")
        if path.is_file() and re.search(pattern, path.read_bytes())
    ]
    assert leaks == []
