---
id: "0001"
title: Record decisions as ADRs in domain folders
status: accepted
date: 2026-12-20
domain: platform
supersedes: null
plan_ref: D16
---

# 0001. Record decisions as ADRs in domain folders

## Context

Decisions made in chat or in a long plan get lost. Months later nobody remembers *why* the warehouse looks the way it does, and agents copy whatever they see without knowing the reason.

## Decision

Every significant decision gets an Architecture Decision Record (ADR) in `docs/decisions/<domain>/NNNN-slug.md`. Domains: platform, ingestion, warehouse, modelling, access, orchestration, serving, agents. Numbers are global across folders. `docs/decisions/README.md` indexes every ADR. Each ADR has a header with status (proposed, accepted, superseded), date, domain, and `supersedes` when it replaces another. ADRs are never edited after acceptance except to change status; a new ADR supersedes an old one.

## Consequences

- Finding decisions by area is quick, and the index still shows the order they were made.
- Changing your mind is cheap and visible: write a new ADR that supersedes the old one.
- Small overhead per decision. We keep ADRs short.

## Alternatives considered

- Per-folder numbering: ids collide across folders and break if an ADR moves.
- One flat folder: fine for 10 ADRs, hard to browse at 50.
