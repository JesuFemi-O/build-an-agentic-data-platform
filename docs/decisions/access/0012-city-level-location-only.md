---
id: "0012"
title: Keep only city-level location in marts
status: accepted
date: 2026-12-20
domain: access
supersedes: null
plan_ref: D3
---

# 0012. Keep only city-level location in marts

## Context

Receipts contain pickup and drop-off addresses, often including home. The repo and marts are public-facing.

## Decision

Staging drops street addresses, driver names and phone numbers. Marts keep city (and country) only.

## Consequences

- Wrapped stats can't show neighbourhood-level maps.
- If we want more detail later, it needs a new ADR and a privacy review.

## Alternatives considered

- Hashed full addresses: still leaks patterns (home vs work).
