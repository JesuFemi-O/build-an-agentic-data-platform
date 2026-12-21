---
id: "0031"
title: Load FX rates from Frankfurter, with a hand-kept CSV fallback
status: proposed
date: 2026-12-21
domain: modelling
supersedes: ["0014"]  # only the dbt seed fallback
plan_ref: D8
---

# 0031. Load FX rates from Frankfurter, with a hand-kept CSV fallback

## Context

[ADR 0014](0014-ngn-reporting-currency.md) converts every non-NGN order to NGN at the order-date rate. It left the rate source open. We need daily NGN history for GBP, USD, MXN and CAD, from a free feed with no card. On 2026-12-21 we tested these feeds:

| Feed | NGN history | Problem |
| --- | --- | --- |
| [Frankfurter v2](https://frankfurter.dev/docs/) | Daily from 1999, all four currencies | None |
| [fawazahmed0 currency-api](https://github.com/fawazahmed0/exchange-api) | From 2024-03-02 only | Misses older orders |
| [open.er-api](https://www.exchangerate-api.com/docs/free) | Latest day only | No history, attribution required |
| exchangerate.host | Unknown | Returns `missing_access_key` without a sign-up |
| [CBN](https://www.cbn.gov.ng/rates/exchratebycurrency.asp) | Daily, official | Excel export only, no MXN or CAD |

## Decision

A new core source `fx_rates` ([ADR 0020](../ingestion/0020-source-contract.md)) loads `raw.fx_rates` with two resources:

1. `rates`: dlt's `rest_api` source calls Frankfurter ([dlt docs](https://dlthub.com/docs/dlt-ecosystem/verified-sources/rest_api/basic)) `GET /v2/rates?base=<cur>&quotes=NGN&from=&to=` for each currency in `[sources.fx_rates]`. It uses the blended rate, which includes CBN. Each run loads the last 7 days again, because blended rates can change.
2. `manual_rates`: dlt's `filesystem` source reads `ingestion/sources/fx_rates/manual_rates.csv`. A human adds rows here for missing or wrong API rates. It uses `write_disposition="replace"`, so a row deleted from the CSV also leaves `raw`.

`rates` merges on `(rate_date, base, quote)`. Both tables have `rate_date`, `base` (order currency), `quote` (`NGN`), `rate` (NGN per `base`) and `source` (`frankfurter` or `manual`).

`stg_fx_rates__rates` unions both tables, and a manual row wins. The intermediate model uses a DuckDB `asof join` for the latest rate on or before the order date. A dbt test fails when a non-NGN order has no rate, or a rate more than 7 days old.

## Consequences

- Old orders get historic rates, including the 2023 naira devaluation.
- No key, secret or card. Frankfurter is [MIT-licensed](https://github.com/lineofflight/frankfurter) with no quota. One request returns five years for one currency (about 1,800 rows). The cost on MotherDuck and GitHub Actions is near zero.
- Frankfurter has no SLA. If it stops, the 7-day test fails, and the CSV fills the gap.
- The CSV fallback replaces the dbt seed in ADR 0014, so all rates stay in `raw`.

## Alternatives considered

- **fawazahmed0:** CC0 and no rate limit, but history starts in March 2024.
- **CBN directly:** Excel exports only. Frankfurter already loads the CBN data.
- **Only the CSV:** a human must update it for every new order.
- **A custom `@dlt.source`:** the core `rest_api` source does the same with config only.
