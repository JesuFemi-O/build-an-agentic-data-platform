---
id: "0007"
title: Own the inbox source, starting from dlt's copy
status: accepted
date: 2026-12-20
domain: ingestion
supersedes: null
plan_ref: D14
---

# 0007. Own the inbox source, starting from dlt's copy

## Context

dlt's verified inbox source keeps only `text/plain` parts (receipts are HTML), keys rows on the per-mailbox IMAP UID (collides across inboxes), decodes everything as UTF-8 ignoring errors, builds invalid `OR` filters for 3+ senders, reads only `INBOX` by default, and stores every header as a column.

## Decision

Run `dlt init inbox` to copy the source into the repo, then change it: store the raw RFC 822 message plus decoded `text_html` and `text_plain` using each part's charset; key rows on `(inbox_id, message_id)` using the `Message-ID` header, keeping `uid` and `uidvalidity` for incremental loads; search with Gmail's `X-GM-RAW` syntax; read `[Gmail]/All Mail`; keep only `From`, `Subject`, `Date`, `Message-ID`.

## Consequences

- We own and test the code. Upstream fixes don't arrive automatically.
- Raw keeps everything needed to re-parse later (supports C3).

## Alternatives considered

- Use it as is: loses HTML and overwrites rows across inboxes.
- Write from scratch: throws away working plumbing (incremental UIDs, transformer chain).
