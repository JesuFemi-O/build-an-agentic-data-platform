---
id: "0016"
title: GitHub Actions for the schedule, Flights on demand
status: accepted
date: 2026-12-20
domain: orchestration
supersedes: null
plan_ref: D6
---

# 0016. GitHub Actions for the schedule, Flights on demand

## Context

We want a daily refresh on free tiers. MotherDuck Flights (public preview) gives free plans 30 minutes of compute a day and on-demand runs only; scheduling needs a card on file.

## Decision

A GitHub Actions cron job runs the pipeline factory and `dbt build` against prod daily (free for public repos). We package the same entry point as a Flight and trigger it on demand to teach running pipelines inside MotherDuck.

## Consequences

- Nobody needs a credit card to copy the project.
- If Flights scheduling becomes free, switching is a deployment change, not a code change.

## Alternatives considered

- Flights scheduling: needs a card.
- Laptop cron: stops when the laptop sleeps.
