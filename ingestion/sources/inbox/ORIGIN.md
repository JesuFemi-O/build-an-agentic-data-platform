# Origin of the inbox source

- **Kind:** verified ([ADR 0020](../../../docs/decisions/ingestion/0020-source-contract.md)).
- **Upstream:** `dlt-hub/verified-sources`, path `sources/inbox`.
- **Commit:** `77333016a2037bc9a95d54942cdf46ed2a117133` (`master` on 2026-12-21). The last commit that changed `sources/inbox` is `039bbadab63982d12971abd8fff35e197367a6c3`.
- **Licence:** Apache 2.0.
- **How we copied it:** `gh api` read the files at that commit. We did not run `dlt init`, because it rewrites `.dlt/secrets.toml`. Issue #43 decides how to copy verified sources from now on.

## What we kept

- The IMAP plumbing: log in over SSL, select the folder read-only, `UID SEARCH`, then `UID FETCH` in batches.
- An incremental cursor on the IMAP UID, now one per sender group.

## What we changed ([ADR 0007](../../../docs/decisions/ingestion/0007-own-the-inbox-source.md))

| Upstream | Here |
| --- | --- |
| Three resources: `uids`, `messages`, `attachments` | One resource, `emails` |
| Key on `message_uid` | Merge on `(inbox_id, message_id)`. UIDs repeat across inboxes |
| `incremental("message_uid")` | One UID cursor per sender group in resource state. A new or changed group restarts at UID 1. A new `uidvalidity` or folder resets every group |
| No `uidvalidity` | Read after `EXAMINE`, stored on every row |
| `INBOX`, `FROM` filters, invalid `OR` for 3+ senders | `[Gmail]/All Mail`. One `X-GM-RAW` query per named sender group. Each row has `sender_group` |
| `start_date` always in the search | `since` only for a backfill. It does not move the cursor |
| Only `text/plain`, decoded as UTF-8, errors ignored | Raw message, plus `text_html` and `text_plain` with each part's charset (`messages.py`) |
| Every header as a column | `From`, `Subject`, `Date`, `Message-ID` only |
| Login code inside the source | One swappable `login()` in `imap.py` (ADR 0006) |
| Attachments to files | Dropped. Receipts are in the HTML body |

To compare with upstream later, fetch the same path at a newer commit and diff it against this table.
