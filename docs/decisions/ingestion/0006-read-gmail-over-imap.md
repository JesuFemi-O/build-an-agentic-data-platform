---
id: "0006"
title: Read Gmail over IMAP with app passwords
status: accepted
date: 2026-12-20
domain: ingestion
supersedes: null
plan_ref: D1
---

# 0006. Read Gmail over IMAP with app passwords

## Context

All 2 to 3 inboxes are personal Gmail accounts. Google prefers OAuth, and Workspace accounts no longer accept basic passwords, but personal accounts still allow app passwords.

## Decision

Connect with IMAP over SSL using one Gmail app password per inbox (requires 2-step verification). Credentials live in `.dlt/secrets.toml` or environment variables, never in git or chat. The login code sits behind one small function so it can be swapped for the Gmail API with OAuth later.

## Consequences

- Readers can set it up in minutes, and it works for any IMAP provider.
- If Google removes app passwords for personal accounts, we switch the login function, not the pipeline.

## Alternatives considered

- Gmail API + OAuth: more robust, but a Google Cloud project and consent screen is heavy for a first lesson.
