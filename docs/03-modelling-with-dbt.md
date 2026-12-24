# M3: Modelling with dbt

Milestone M3 turns receipts into tables that answer questions. M2 wrote `raw.receipts.parsed_receipts`, where one row is one email. M3 adds a **dbt** project. dbt is a tool that builds tables from SQL files and tests them. Each SQL file is a **model**: one `select` that dbt turns into a view or a table.

Before you start, finish [the M2 note](02-parsing-receipts.md). You need Python and SQL. You do not need to know dbt. We chose dbt-core with DuckDB ([ADR 0013](decisions/modelling/0013-dbt-core-with-dbt-duckdb.md)).

The note has these sections:

1. **The problem** says who reads the results.
2. **Layers** explains staging, intermediate and marts, and where personal data stops.
3. **Reading dlt's tables** covers sources and the child table.
4. **The hard parts**: local time, duplicate orders and money.
5. **The marts** describes the star schema, data quality and Wrapped.
6. **Tests** shows how we test with no real data.
7. **How to defend each decision** answers the likely questions.

## 1. The problem

Why not query `parsed_receipts` directly? One row there is an email, not an order. Some orders send two emails, so a sum counts them twice. Amounts are in several currencies. Times are stored in UTC, so "late at night" is wrong.

Three readers need the same clean answers:

| Reader | Example question |
| --- | --- |
| Wrapped, a yearly summary | How much did I spend this year? |
| A Dive, a MotherDuck dashboard | What is my spend per month and service? |
| An agent over MCP (a protocol that gives agents tools) | What was my top restaurant? |

All three read only the **marts**: the final tables, made for readers ([ADR 0010](decisions/warehouse/0010-raw-and-analytics-databases.md)). If each reader cleaned the data alone, they would show different totals.

## 2. Layers

A **layer** is a group of models with one job. When a number looks wrong, you check one layer at a time.

| Layer | Built as | Its job |
| --- | --- | --- |
| Staging (`stg_`) | view | Rename, type and clean the raw tables of one source. |
| Intermediate (`int_`) | view | Combine rows: remove duplicates, convert money. |
| Marts (`fct_`, `dim_`, `mart_`) | table | Answer business questions. |

A **view** stores only the SQL and reads its input at query time. A **table** stores the rows. Staging views copy no data, so they always match `raw` after a replay. A replay is a new parse run over loaded mail.

dbt reads the `raw` database and writes two databases. Staging, intermediate and the seeds go to `analytics`, and the marts go to `marts` ([M4](04-prod-and-access.md) says why). You can delete both and build them again from `raw`, with no email download. The settings live in `transform/dbt_project.yml`.

These are the models:

```bash
cd transform
uv run dbt ls --resource-type model --output name --quiet
```

```text
dim_city
dim_date
dim_merchant
fct_email_parses
fct_order_items
fct_orders
int_line_items__flagged
int_order_days__streaked
int_orders__converted
int_orders__deduplicated
mart_wrapped
stg_fx_rates__rates
stg_inbox__emails
stg_ops__runs
stg_receipts__line_items
stg_receipts__parse_failures
stg_receipts__parsed_receipts
```

### Where personal data stops

Raw emails hold names and addresses. **PII** (personally identifiable information) is data that can identify a person. It stops at staging.

- `stg_inbox__emails` selects only the key, the sender group and the send time. It never selects the body, sender or subject.
- `stg_ops__runs` keeps a flag that says a run failed, not the error text.
- `message_id` is the ID of an email. It can contain a computer name. It stops in intermediate. Marts use a hash instead.
- Location stays at city level ([ADR 0012](decisions/access/0012-city-level-location-only.md)).

## 3. Reading dlt's tables

dbt calls a table that it did not build a **source**. A YAML file next to the staging models declares each one. This one is `_receipts__sources.yml`, shortened:

```yaml
sources:
  - name: receipts
    database: raw
    schema: receipts
    tables:
      - name: parsed_receipts
      - name: parsed_receipts__line_items
      - name: parse_failures
```

A model then writes `{{ source('receipts', 'parsed_receipts') }}`, not a fixed table name. dbt can draw the path from raw table to mart. The same code works on your laptop and in MotherDuck ([ADR 0004](decisions/platform/0004-local-duckdb-dev-motherduck-prod.md)). `profiles.yml` attaches the `raw` database read-only in dev.

### The child table

A receipt has a list of line items. dlt writes that list to a separate **child table**, `parsed_receipts__line_items`. Each child row points at its parent with `_dlt_parent_id`, which equals the parent's `_dlt_id`.

The `receipts` source replaces its tables on every run, so `_dlt_id` changes each time. `stg_receipts__line_items` therefore joins the two once:

```sql
from line_items
inner join receipts
    on line_items._dlt_parent_id = receipts._dlt_id
```

Each line now has the stable key `(inbox_id, message_id, line_number)`. After staging, no model uses a `_dlt_` column.

Most staging models read one raw table. This join is an exception, because it must happen before the `_dlt_` columns go. `stg_fx_rates__rates` is the other one: it reads two tables of one source to apply one rule.

## 4. The hard parts

### Local time

DuckDB stores a `timestamp with time zone` as an instant, a point on the timeline. It does not keep the local offset. A ride just after midnight would then fall on the previous day.

The receipt has no time zone, but it has a currency. The **seed** `currency_time_zones.csv` maps one to the other. A seed is a small CSV file that dbt loads as a table.

```text
currency,time_zone
NGN,Africa/Lagos
GBP,Europe/London
CAD,America/Toronto
MXN,America/Mexico_City
```

`stg_receipts__parsed_receipts` uses it to rebuild `ordered_at_local`, `order_date` and `order_hour_local`. Here is the idea with a fake time:

```sql
set TimeZone = 'UTC';

select t as ordered_at_utc, timezone('Africa/Lagos', t) as ordered_at_local,
  cast(timezone('Africa/Lagos', t) as date) as order_date
from (select timestamptz '2024-03-01 23:30:00+00' as t)
```

```text
┌──────────────────────────┬─────────────────────┬────────────┐
│      ordered_at_utc      │  ordered_at_local   │ order_date │
│ timestamp with time zone │      timestamp      │    date    │
├──────────────────────────┼─────────────────────┼────────────┤
│ 2024-03-01 23:30:00+00   │ 2024-03-02 00:30:00 │ 2024-03-02 │
└──────────────────────────┴─────────────────────┴────────────┘
```

This has a limit. A country can have several time zones, and we pick one per currency. It is a good estimate, not a fact.

### One order, two emails

To **dedupe** is to keep one row per real order. The receipts have no order number, so `int_orders__deduplicated` infers it. It has two rules.

**Glovo, 2023.** Some orders sent a confirmation and a receipt. The model drops a confirmation only when a receipt has the same inbox, merchant, amount and currency, and a time within 3 hours. The match is one to one, so one receipt absorbs only the nearest confirmation. A missing merchant never matches. A confirmation with no receipt stays, because it is the only record of that order.

A second confirmation can stay next to the same receipt. It can be a real second order, so a warning test asks a human to check it.

**Uber.** Emails with the same inbox, service and exact order time are one order. A tip or a payment notice can send another email. We keep the latest by send time, because it shows the final amount.

Neither rule joins orders across the two inboxes. `duplicate_count` records how many emails each order absorbed, so you can see what was merged.

On the author's data, Glovo dedupe drops 40 confirmations. The Uber rule merges 11 trips and removes 31 extra emails. 400 orders remain. These counts come from the author's inbox, so your own counts will differ.

The order's key is `order_id`, a **surrogate key**: a hash that we make from `inbox_id` and `message_id`. It stays the same when you rebuild on the same raw data. It can change when a new email arrives for the same Uber order, or when a change in staging changes the send time.

This is the model's **grain**, the meaning of one row: one row per order.

### Money: convert once

We report in NGN ([ADR 0014](decisions/modelling/0014-ngn-reporting-currency.md)). An **FX rate** is the price of one unit of a currency in another. The rates come from the `fx_rates` source ([ADR 0031](decisions/modelling/0031-fx-rate-source.md)). `stg_fx_rates__rates` combines the API rates with rates a person adds by hand, and the hand row wins.

`int_orders__converted` does the conversion, and nothing else does. It applies these rules:

- It converts the money you paid. That is the charged amount when the receipt shows one, else the fare.
- It uses the rate on the local order date. Today's rate would misstate an old order.
- NGN gets a rate of 1.
- It keeps the original amount and currency beside `amount_ngn`.

A rate feed can miss a day. An **asof join** takes the latest row on or before a value. Fake rates show it:

```sql
with rates(rate_date, rate) as (
  values (date '2024-01-05', 600), (date '2024-01-08', 700)),
orders(order_id, order_date, amount) as (
  values ('o1', date '2024-01-07', 10), ('o2', date '2024-01-08', 10))
select order_id, order_date, rate_date, rate, amount * rate as amount_ngn
from orders asof join rates on orders.order_date >= rates.rate_date
order by order_id
```

```text
┌──────────┬────────────┬────────────┬───────┬────────────┐
│ order_id │ order_date │ rate_date  │ rate  │ amount_ngn │
│ varchar  │    date    │    date    │ int32 │   int32    │
├──────────┼────────────┼────────────┼───────┼────────────┤
│ o1       │ 2024-01-07 │ 2024-01-05 │   600 │       6000 │
│ o2       │ 2024-01-08 │ 2024-01-08 │   700 │       7000 │
└──────────┴────────────┴────────────┴───────┴────────────┘
```

Order `o1` has no rate on its own date, so it takes the one from two days before. A test fails the build when a rate is more than 7 days old, or missing.

## 5. The marts

### A star schema

A **fact** table holds events with numbers. A **dimension** table describes them: who, where, when. Facts in the middle with dimensions around them make a **star schema**. You fix a merchant's name in one place, and every query sees it.

| Model | One row per |
| --- | --- |
| `fct_orders` | order |
| `fct_order_items` | item line on a food order |
| `dim_merchant` | merchant in a city on a service |
| `dim_city` | city |
| `dim_date` | calendar day |

Three choices may surprise you:

- A ride has no merchant, so `merchant_id` is null. A fake "Uber" merchant would top every list.
- `dim_city.country_guess` comes from the currency of the city's orders. The data holds no country, so the column name says it is a guess.
- `dim_date` has a row for days with no orders. A query over orders alone cannot show a gap.

Some Glovo lines do not add up to the receipt's subtotal. `line_items_match_subtotal` flags them. `item_spend_ngn` is null for a flagged order, so item spend does not trust those lines. Counts can still use them. `transform/analyses/flagged_line_items.sql` lists the flagged orders.

### Data quality is a mart too

A total is only useful if you know what it leaves out. `fct_email_parses` has one row per loaded email, with the outcome `parsed`, `failed`, `skipped` or `pending`. `skipped` mail is not a receipt. `pending` mail has not been parsed yet. The table holds keys, groups and reason codes, and no email text.

### The Wrapped mart

`mart_wrapped` is a **tall** table: one row per year, metric and rank. A new metric adds rows, not columns, so no reader has to change its schema.

| Column | Holds |
| --- | --- |
| `year` | the year |
| `metric_name` | for example `total_spent_ngn` or `top_merchants` |
| `metric_value` | a number |
| `rank` | the position, for lists |
| `detail` | a name, a month or a note |

The metrics are:

- total spend
- orders by service
- top 5 merchants by order count
- top city
- longest run of days with an order
- late-night orders
- busiest month

Late night is 22:00 to 04:00 local time. Some receipts took their date from the email header ([ADR 0032](decisions/ingestion/0032-parser-sent-at-and-receipt-flags.md)). That is the send time, so these orders stay out of the late-night count.

## 6. Tests

dbt has two kinds of test.

A **data test** runs a query against built models and fails when it finds bad rows. Every model key has `unique` and `not_null`, because the grain is a promise. Other data tests check allowed values and links from facts to dimensions. Three custom ones live in `transform/tests/`:

- No Uber order counts twice.
- At least 95% of receipt emails parse.
- A warning lists Glovo confirmations that stay next to a matching receipt.

A failing test stops the build. A **warning** reports rows and lets the build go on, so a human can check them.

A **unit test** gives a model small, made-up input rows and checks the output. It pins a rule, such as "keep the latest Uber email". It needs no real data.

CI (the checks that run on every pull request) has no mailbox. So `tests/fixtures/dbt/empty_raw.sql` creates the raw tables with no rows. `make dbt-check` then builds every model on them:

```bash
make dbt-check
```

Two lines near the end show that it passed. The `...` marks text that we cut:

```text
Completed successfully
... ERROR=0 ...
```

`make check` runs it too. The data tests pass on empty tables, so they prove that the SQL builds. The unit tests prove the rules. To test your real data, run `make dbt-build`. It reads `data/raw.duckdb`, so load the inbox, receipts and FX rates first. [The M1 note](01-pipeline-framework.md) sets up the inbox:

```bash
uv run adp run inbox --dest raw_dev
uv run adp run receipts --dest raw_dev
uv run adp run fx_rates --dest raw_dev
make dbt-build
```

## 7. How to defend each decision

**Why three layers?** Each one answers one question: what a field means, how rows combine, and what the business asks.

**Why dedupe in intermediate, not staging?** [ADR 0010](decisions/warehouse/0010-raw-and-analytics-databases.md) keeps staging close to the raw tables. Dedupe compares rows, so it is business logic.

**Why not drop every Glovo confirmation?** Some have no receipt. Dropping them loses real orders.

**Why convert to NGN only once?** Two conversions can give two totals for one month.

**Why the order-date rate?** It is what the money was worth when you spent it.

**Why keep the original amount?** If a rate is wrong, you fix the rate and rebuild.

**Why a star schema, not one wide table?** Each name has one home, and tools slice facts by dimensions well.

**Why a tall Wrapped table?** Three readers share it, and a new metric changes no schema.

**What can still be wrong?** The dedupe rules infer orders from matching fields. Time zones come from currency. Country is a guess. Say so when you present a number.

## What you learned

- Each dbt layer has one job, and personal data stops at staging.
- State the grain first. One email is not one order, so dedupe comes before any total.
- Convert money once, at the order-date rate, and keep the original.
- A star schema and a tall Wrapped table give every reader the same numbers.
- Unit tests with made-up rows and an empty `raw` let CI test dbt with no real data.

## Try it yourself

1. Run `make dbt-check`. Then open `transform/models/intermediate/_intermediate__unit_tests.yml`. Change the expected `duplicate_count` in one test, run it again and read the failure. Undo your change.
2. Run `make dbt-build` on your own data. Open `data/marts.duckdb` and count the orders in `marts.main.fct_orders` where `duplicate_count > 0`, grouped by `service`. Keep the result on your laptop.
3. In the first Glovo unit test, change the time of `c1` to `08:01`. That is 2 hours 59 minutes before `r1`.
   - Run `make dbt-check`. The test still passes.
   - Change the time to `07:59`. Predict the new expected rows, edit them and run it again.
