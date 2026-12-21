"""A fake Gmail IMAP server for the inbox source tests. It holds no tests.

The fake answers EXAMINE, UID SEARCH and UID FETCH, and applies each group's
From and Subject filter. Every message is synthetic, with `.example` addresses.
"""

import email
import re
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from email.message import EmailMessage
from email.utils import format_datetime, parseaddr

DAY = date(2024, 6, 1)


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
    # Every UID that a successful FETCH returned, in order, over all runs.
    fetched: list[int] = field(default_factory=list)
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


def gmail_match(raw: bytes, query: str) -> bool:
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
            u for u, m in sorted(self.box.messages.items()) if gmail_match(m[1], query)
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
            self.box.fetched.append(uid)
        return "OK", data

    def logout(self) -> None:
        self.logged_out = True
