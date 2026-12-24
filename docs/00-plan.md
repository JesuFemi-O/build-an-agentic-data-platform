# 00 · The plan: building an agentic data platform from your food and ride receipts

> **Status:** planning agreed on 2026-12-20. We agreed on three things before building: the agent toolkit ([section 12](#12-the-agent-toolkit-official-skills-plugins-and-mcp-servers)), the coding conventions ([section 13](#13-coding-conventions)), and the capabilities the platform must support ([section 2.1](#21-the-capabilities-our-platform-must-support)). Decisions are in [section 14](#14-decisions) and milestones in [section 15](#15-milestones).
> **Audience:** beginners, and anyone who has never owned a data platform from end to end.
> **Time budget:** 8 to 12 hours to a working platform, then careful extensions.

---

## 1. What we are building, in one paragraph

Every Uber ride and every Glovo order sends you a receipt email. Those emails are data: when, where, how much, from which restaurant, with which driver, in which city. We will pull those emails from two or three inboxes, turn them into clean tables, store them in a warehouse, and build things on top: a version-controlled dashboard (a MotherDuck **Dive**), a "Wrapped" style animated video like Spotify Wrapped, and a data app that Claude designs and builds on its own. Along the way, AI agents will talk to the data through **MCP** (Model Context Protocol), which is the "agentic" part.

Everything runs on free tiers, so anyone can copy the repo and try it with their own inbox.

## 2. What "owning a data platform" actually means

A lot of people have used a data warehouse. Far fewer have *owned* one. Owning it means you are responsible for every one of these questions:

| Question | Where we answer it |
| --- | --- |
| Where does the data come from, and how do we get it? | Ingestion with **dlt** ([section 4](#4-ingestion-getting-the-emails-out)) |
| Where does it live, and how is it organised? | **DuckDB** locally, **MotherDuck** in the cloud ([section 5](#5-storage-and-layers)) |
| How does raw data become something trustworthy? | Modelling and tests with **dbt** ([section 6](#6-modelling-with-dbt)) |
| Who and what is allowed to read or change it? | Roles and tokens ([section 8](#8-access-control-rbac)) |
| How does it run without me pressing buttons? | Orchestration ([section 9](#9-where-pipelines-run)) |
| How do changes get reviewed before they reach people? | Git, CI, and previews ([section 10](#10-dashboards-as-code-dives-with-review-and-preview)) |
| How do humans and agents use it? | Dives, MCP, and apps ([section 11](#11-agents-and-mcp)) |

The tools are the easy part. The habit of answering those questions on purpose is the skill.

### 2.1 The capabilities our platform must support

A *capability* is something the platform can do for you, stated without naming a tool. We agree on these first, then pick tools and milestones that deliver them. **Agreed on 2026-12-20:** C1 to C15 are must-haves for the first build. The rest come later, in the order shown.

| # | Capability | What it means in practice | Status |
| --- | --- | --- | --- |
| C1 | **Multi-inbox ingestion** | Pull receipts from 2 to 3 inboxes, tagged by inbox alias | Must |
| C2 | **Incremental loads and backfill** | Daily runs fetch only new mail; one command re-fetches a date range | Must |
| C3 | **Replay without re-ingest** | Fix a parser, re-run transforms, history is corrected. Raw is never edited | Must |
| C4 | **Dev and prod environments** | Same code, one switch between local DuckDB and MotherDuck | Must |
| C5 | **Tested, documented models** | Every model has a description, a grain, and key tests; docs and lineage are generated | Must |
| C6 | **Data quality that fails loudly** | Freshness checks, parser failure table, a red CI run when tests break | Must |
| C7 | **PII stays private** | Raw email bodies and personal details never reach marts, shares, git, or chat | Must |
| C8 | **Least-privilege access per tool** | Each tool and agent has its own identity and the smallest scope it needs, defined as code | Must |
| C9 | **Dashboards as code** | Dives live in git, PRs get a preview link, merge publishes | Must |
| C10 | **Agent access through MCP** | Agents can explore and answer questions from marts, read-only | Must |
| C11 | **Runs on a schedule, on free tiers** | Something refreshes the data daily without a laptop being open | Must |
| C12 | **One-command run, anyone can try it** | `make all` or `docker compose up` runs the whole platform end to end. (The synthetic dataset moved to C21.) | Must |
| C13 | **Run observability** | A ledger of every run: when, how long, rows loaded, failures. The fuller observability stack comes later (C19) | Must |
| C14 | **CI on every pull request** | Lint, parser unit tests on small redacted fixtures, dbt unit tests (which mock their inputs, so they need no dataset) | Must |
| C15 | **Easy to add any new source** | A CSV, spreadsheet, bucket, API, dlt verified source or custom source is one module plus one registry line (ADR 0020). A new email sender is one parser | Must |
| C16 | **Metric definitions agents can trust** | "Total spent" is defined once in a semantic layer (see 11.1), so agents and dashboards agree | Later (1st) |
| C17 | **Open table format** | Store marts in DuckLake | Later |
| C18 | **LLM-assisted parsing** | An agent drafts parsers for new templates, tested against fixtures | Later |
| C19 | **Usage and cost guardrails** | Track MotherDuck compute so we stay inside the free tier. Part of a future observability stack | Later |
| C20 | **Agent evals** | A small set of questions with known answers, re-run whenever models or agent setup change. Only useful once C16 defines the metrics | Later (right after C16) |
| C21 | **Synthetic public dataset** | Fake receipts so readers can run the platform without their own inbox. Built once we know the real data's quirks | Later |

## 3. The architecture at a glance

```mermaid
flowchart LR
    subgraph Sources
        A1[Inbox 1]
        A2[Inbox 2]
        A3[Inbox 3]
    end

    subgraph Ingestion["Ingestion (dlt, Python)"]
        B[IMAP reader<br/>filter Uber + Glovo senders]
    end

    subgraph Warehouse["Warehouse (DuckDB dev / MotherDuck prod)"]
        R[(raw<br/>emails as loaded)]
        S[(staging<br/>parsed + typed)]
        I[(intermediate<br/>joined + cleaned)]
        M[(marts<br/>facts, dims, wrapped)]
    end

    subgraph Consumers
        D[Dives dashboard<br/>as code]
        W[Wrapped video]
        APP[Claude-built data app]
        AG[Agents via MCP]
    end

    A1 & A2 & A3 --> B --> R
    R -- dbt --> S -- dbt --> I -- dbt --> M
    M --> D & W & APP & AG
```

Read it left to right: emails come in, dlt lands them untouched in `raw`, dbt refines them step by step, and everything people or agents see reads only from `marts`.

## 4. Ingestion: getting the emails out

### 4.1 How we read an inbox

There are two ways to read Gmail from code:

1. **IMAP with an app password.** IMAP is the old, universal "read my mailbox" protocol. dlt ships a ready-made **inbox source** for it (`sources/inbox` in `dlt-hub/verified-sources`), built on Python's `imaplib`, with filters for sender and date. A Gmail *app password* is a 16-character password that only works for this one purpose. It needs 2-step verification switched on.
2. **The Gmail API with OAuth.** More modern and more locked down, but it means creating a Google Cloud project and a consent screen, which is a lot of setup for a beginner.

**Recommendation:** IMAP first. It works with any provider (Gmail, Outlook, iCloud), and readers can follow along in ten minutes. Google is pushing people toward OAuth, and Workspace accounts have already lost basic passwords, so we will write the code so the "how do I log in" part can be swapped later. All of our inboxes are personal Gmail accounts, so each one needs 2-step verification and its own app password. ✅ *Decision D1, see section 14.*

### 4.1.1 Can we use dlt's ready-made inbox source? Not as it is

We read the source code (`dlt-hub/verified-sources`, `sources/inbox`, last changed November 2026) to check whether it does what we need. It gets the plumbing right but falls short in the places that matter most for us:

| What we need | What the source does | Impact |
| --- | --- | --- |
| The **HTML body**, because receipts are HTML | Keeps only `text/plain` parts of multipart emails. HTML is dropped | 🔴 Blocker. Uber and Glovo put the details (totals, items, fees) in HTML |
| Correct text in any charset (₦, £, accents) | Decodes every part as UTF-8 and silently ignores errors | 🟠 Garbled characters in some emails |
| A unique key across 2 to 3 inboxes | Primary key is the IMAP `message_uid`, which is only unique *inside one mailbox* | 🔴 Blocker. Loading two inboxes into one table would overwrite rows |
| Filter on several senders (Uber has a few addresses, plus Glovo) | Builds `OR FROM a FROM b FROM c`, but IMAP's `OR` takes exactly two terms | 🟠 Breaks with 3+ senders |
| Find archived receipts | Reads `INBOX` by default. In Gmail, archived mail only lives in `[Gmail]/All Mail` | 🟡 Configurable, but easy to miss |
| A tidy raw table | Stores every email header as a column (To, From, Received, …) | 🟡 Wide, noisy, and carries personal data |

What it does well, and what we keep: incremental loading on UID, a `since` date, a `uids → messages` transformer chain, and opening the mailbox read-only.

**Plan:** we copy the source's code *into our repo*. That's how dlt verified sources work: they're a starting point you own, not a black box. We fetch the code at a pinned commit and never run `dlt init` here, because it writes into `.dlt/config.toml` and `.dlt/secrets.toml` ([ADR 0028](decisions/ingestion/0028-copy-verified-sources-at-a-pinned-commit.md)). We'll start from that copy and change it:

- Store the **raw RFC 822 message** (the full original email) plus decoded `text_html` and `text_plain`, each with its own charset.
- Key every row on `(inbox_id, message_id)`, where `message_id` is the email's own `Message-ID` header. Also keep `uid` and the mailbox's `UIDVALIDITY` for incremental loading.
- Search with Gmail's own syntax over IMAP (`X-GM-RAW "from:uber.com OR from:glovoapp.com"`) and read `[Gmail]/All Mail`.
- Keep a short list of headers (`From`, `Subject`, `Date`, `Message-ID`) and drop the rest.

That's a good first lesson too: *always read the connector's code before trusting it with your data.* ✅ *Decision D14, see section 14.*

### 4.2 Two or three inboxes

Each inbox becomes its own named config block. The pipeline loops over them and tags every row with an `inbox_id` (a short alias like `personal`, `work`, never the email address). Same code, different credentials:

```toml
# .dlt/secrets.toml  (never committed)
[sources.inboxes.personal]
host = "imap.gmail.com"
email_account = "..."
password = "app-password-here"

[sources.inboxes.old]
host = "imap.gmail.com"
email_account = "..."
password = "..."
```

### 4.3 What dlt gives us for free

- **Incremental loading.** dlt remembers the last message it saw (by date or UID), so the second run only fetches new emails.
- **Schema inference and evolution.** If a new field appears, dlt adds a column instead of crashing.
- **Load metadata.** Every row gets a `_dlt_load_id`, so we can always trace a number back to the run that produced it.
- **Destinations.** The same pipeline writes to a local DuckDB file or to MotherDuck by changing one setting.

### 4.4 Extract now, parse later

The pipeline does **not** try to understand the emails. It saves sender, subject, date, message id, inbox alias, and the raw HTML or text body. Parsing happens later, which means:

- When a parser has a bug, we fix it and re-run dbt. We never have to re-download years of email.
- When Uber changes its receipt template (it will), old and new formats sit side by side in `raw`, and we handle both.

Parsing itself can happen in two places. Simple fields (total, currency, date) are easy with SQL and regex in dbt. Messy HTML (line items in a Glovo order) is easier in Python. **Plan:** a small Python parser package, run as a dlt *transformer* right after extraction, writing to `raw.parsed_receipts`, with unit tests against a few small, hand-redacted sample emails stored in the repo (fixtures, not a full synthetic dataset). dbt then takes over for typing, cleaning, and modelling. ✅ *Decision D2, see section 14.*

### 4.5 Currencies

Most receipts are in Nigerian naira (NGN), with some Uber trips in GBP, MXN and CAD. Three rules keep this honest:

1. **Never overwrite the original.** Every order keeps `amount` and `currency` exactly as the receipt said.
2. **Convert once, in one place.** An `intermediate` model joins each order to the exchange rate *on the day of the order* and adds `amount_reporting`. Using today's rate for a 2023 order would be wrong, especially for NGN, which has moved a lot.
3. **The reporting currency is NGN**, since most spending is in naira. Some foreign Uber trips may have been charged in NGN rather than GBP, MXN or CAD, so parsers record the currency the receipt actually shows (and both, if it shows a local fare and a charged amount). Only amounts not already in NGN get converted.
4. **Rates are data too.** They go in a dated `fx_rates` table with their source, loaded by a small dlt pipeline (or a dbt seed to start). Free rate feeds often don't cover NGN, so the source is part of decision D8.

### 4.6 Privacy, because this repo is public

| What | Where it lives | Public? |
| --- | --- | --- |
| Code, dbt models, docs, Dive source | GitHub | Yes |
| Synthetic sample emails for tests | GitHub (`tests/fixtures/`) | Yes |
| Credentials | `.dlt/secrets.toml`, `.env`, GitHub secrets | Never |
| Raw email bodies | Your private DuckDB file and MotherDuck `raw` database | Never |
| Aggregated marts used by the Dive, video, app | MotherDuck `analytics`, shared read-only | Only what you choose |

We also strip or hash personal bits (driver names, exact home address, phone numbers) in staging, so even the marts don't hold them. ✅ *Decision D3, see section 14.* covers how much location detail you are happy to keep.

## 5. Storage and layers

### 5.1 DuckDB vs MotherDuck, and dev vs prod

**DuckDB** is a database that runs inside your Python process and stores everything in one file. No server, nothing to install beyond `pip`. **MotherDuck** is DuckDB in the cloud: the same SQL, but your data is reachable from anywhere, shareable, and comes with Dives, Flights, roles, and an MCP server.

The usual pattern, and the one we recommend:

| Environment | Where | Why |
| --- | --- | --- |
| **dev** | `data/dev.duckdb` on your laptop | Free, fast, offline, can be deleted and rebuilt in seconds |
| **prod** | MotherDuck databases `raw` and `analytics` | Always on, shareable, what the Dive and agents read |

Both dlt and dbt switch between them with one setting (dlt: `destination`, dbt: `--target dev|prod`). The cost of this split is that a few MotherDuck-only features (shares, Dives, Flights) can only be tested in prod. The alternative is a MotherDuck `analytics_dev` database, which is closer to prod but uses your 10 free compute hours. ✅ *Decision D4, see section 14.*

### 5.2 Databases and schemas

A *database* is a top-level container. A *schema* is a folder of tables inside it. We split by **who is allowed to touch it**, because that's what makes access control simple later:

```
raw                       ← written only by dlt
  ├─ inbox_emails           one row per email, untouched
  ├─ parsed_receipts        output of the Python parsers
  └─ _dlt_loads, ...        dlt's own bookkeeping

analytics                 ← written only by dbt
  ├─ staging                1:1 with raw tables, renamed, typed, PII removed
  └─ intermediate           business logic: dedupe, currency, joins

marts                     ← written only by dbt (ADR 0034)
  └─ main                   what humans and agents are allowed to read
```

So `raw`, `analytics` and `marts` are **databases**, and `staging` and `intermediate` are **schemas** inside `analytics`. The marts live in `marts.main`, so a reader writes `marts.main.fct_orders`. Why separate databases?

- **Different writers.** dlt owns `raw`, dbt owns `analytics` and `marts`. Each can be dropped and rebuilt on its own (rebuilding `analytics` from `raw` is exactly what C3 "replay without re-ingest" means).
- **Sharing is per database.** A MotherDuck share is created `FROM` one database. A pattern can narrow it, but only on a Business plan. So the marts get their own database, and the reader gets `CREATE SHARE marts_share FROM marts (ACCESS RESTRICTED, ...)`. `raw` and `analytics` are never in any share (ADR 0034).

Locally we mirror this with **three files**, `data/raw.duckdb`, `data/analytics.duckdb` and `data/marts.duckdb`, attached under the same names. A dbt model then says `raw.inbox.emails` in dev and in prod, so nothing changes between environments except the connection.

### 5.3 Why layers at all?

Each layer has a single job, so when a number looks wrong you know where to look:

- **raw** answers "what did the source say?" It is never edited.
- **staging** answers "what does each field mean?" (names, types, units).
- **intermediate** answers "how do we combine things?" (one order across several emails, refunds, currency).
- **marts** answer business questions ("how much did I spend on food in March?").

This is often called a *medallion* (bronze, silver, gold) architecture. The names differ, the idea is the same.

## 6. Modelling with dbt

### 6.1 Choosing a schema shape

We use a **star schema**: a few *fact* tables (things that happened, with numbers) surrounded by *dimension* tables (the who, what, where, used to slice the facts). It is the most taught and most tool-friendly shape, and it maps cleanly to the questions a Wrapped asks.

**The grain** is the single most important modelling decision: "what does one row mean?" Ours:

| Model | Grain (one row is…) | Key columns |
| --- | --- | --- |
| `fct_orders` | one Uber trip, Uber Eats order, or Glovo order | `order_id`, `service` (ride / eats / glovo), `ordered_at_local`, `order_date`, `amount`, `currency`, `amount_ngn`, `fx_rate`, `merchant_id`, `city_id`, `inbox_id` |
| `fct_order_items` | one item line in a food order | `order_id`, `line_number`, `item_name`, `quantity`, `line_total`, `item_spend_ngn` |
| `dim_merchant` | one restaurant or shop in one city on one service | `merchant_id`, `merchant_name`, `city_id` (no `cuisine` yet: no data gives it) |
| `dim_city` | one city | `city_id`, `city_name`, `country_guess` (from the currency) |
| `dim_date` | one calendar day | `date_day`, `day_name`, `is_weekend`, `month`, `year` |
| `mart_wrapped` | one row per year, metric and rank | top merchant, total spent, longest streak, late-night orders, … |

The Wrapped mart is deliberately simple: a tall table of `year, metric_name, metric_value, rank, detail`, so the video, the Dive, and the app all read the same numbers.

### 6.2 Tests that pay for themselves

- `unique` and `not_null` on every primary key.
- `accepted_values` on `service` and `currency`.
- `relationships` from facts to dimensions.
- A custom test: no order with `amount <= 0` unless it is flagged as a refund.
- **Source freshness** on `raw.inbox_emails`, so we notice when ingestion silently stops.

### 6.3 Which dbt

`dbt-core` with the `dbt-duckdb` adapter is the mature, well-documented path, and it talks to MotherDuck by setting `path: "md:analytics"`. dbt v2 (Fusion) now ships with a built-in DuckDB adapter, which is newer and faster but has fewer tutorials. **Recommendation:** dbt-core + dbt-duckdb for this course, with a later note on v2. ✅ *Decision D5, see section 14.*

## 7. Repo layout

```
build-an-agentic-data-platform/
├─ docs/                     ← this plan and the teaching notes, one file per phase
│  └─ decisions/<domain>/     ← ADRs, grouped by domain
├─ ingestion/                ← dlt pipelines
│  ├─ inbox_pipeline.py
│  ├─ parsers/               ← uber.py, glovo.py (+ tests)
│  └─ .dlt/config.toml
├─ transform/                ← dbt project
│  ├─ models/staging|intermediate|marts
│  └─ profiles.yml           ← dev = local file, prod = md:
├─ dives/                    ← Dive source, deployed by CI (Blueprints layout)
├─ flights/                  ← later: pipelines packaged to run on MotherDuck
├─ warehouse/                ← SQL for roles, shares, grants (RBAC as code)
├─ tests/fixtures/           ← a few hand-redacted receipt emails for parser tests
├─ .github/workflows/        ← CI: lint, dbt build on sample data, Dive previews
├─ docker-compose.yml        ← "run everything" in one command
├─ Makefile                  ← make ingest / make transform / make all
└─ pyproject.toml            ← managed with uv
```

## 8. Access control (RBAC)

**RBAC** (role-based access control) means you give permissions to *roles*, then give roles to *identities* (people or programs). The rule we follow is **least privilege**: each tool gets only what it needs to do its job.

### 8.1 Who touches the data

| Identity | What it does | Needs |
| --- | --- | --- |
| **You** (human, admin) | Everything, by hand, while building | Admin |
| **svc_pipeline** (service account) | dlt writes `raw`, dbt reads `raw` and writes `analytics` | Read/write token |
| **svc_reader** (service account) | Dives, MCP for agents, the data app, the video script | Read-only *read scaling* token, and access to `marts` only |

### 8.2 How it maps to MotherDuck

- A **service account** is a non-human user. The free Lite plan allows **two**, which is exactly why we have two. In a bigger setup we would split `svc_ingest` from `svc_transform`.
- Tokens come in two kinds: **read/write**, and **read scaling** (read-only, routed to separate compute). Agents and apps only ever get read scaling tokens.
- A token can reach every database its account can reach. So the real boundary is the account: `svc_pipeline` *owns* `raw`, `analytics` and `marts`, and `svc_reader` only receives a **share** of the whole `marts` database (see 5.2, ADR 0034). A whole-database share needs no pattern, so it works on the free plan and on DuckLake. It can't see raw email bodies even if someone asks an agent nicely.
- **Shares are the only way to give another identity access to data.** MotherDuck has no `GRANT ... ON DATABASE`. A role's data permissions are literally "which shares can it read", and shares are read-only. Only a database's owner can write to it, which is why dlt and dbt both run as `svc_pipeline`.
- **Restricted shares plus a grant** is the documented pattern: `CREATE SHARE ... (ACCESS RESTRICTED)`, then `GRANT READ ON SHARE marts_share TO USER svc_reader`, then the reader runs `ATTACH`. (`ACCESS ORGANIZATION` would open it to everyone in the org, and `UNRESTRICTED` to anyone with the link.)
- **Free plan catch:** custom roles (`CREATE ROLE`, `GRANT ... TO ROLE`) are Business and Enterprise features. On the free plan we grant shares straight to users. We'll still write the SQL so that moving to roles later is a one-line change, and teach the role-based version as "what you'd do in a team".
- Grants and shares live as SQL in `warehouse/` so they are reviewed in pull requests like everything else.

### 8.3 Locally

A DuckDB file has no users or roles: whoever can open the file can do anything. That's fine for dev, and it's a useful teaching moment: *access control is a property of the server, not of SQL*. We still mimic it by opening the file **read-only** for the MCP server and app in dev.

## 9. Where pipelines run

We go in the order you asked for:

**Stage 1: laptop and Docker.** `make all` runs dlt then dbt. `docker compose up` does the same in a container, which proves the pipeline doesn't depend on anything on your machine.

**Stage 2: MotherDuck Flights.** A Flight is a Python program MotherDuck stores, versions, and runs for you, with secrets and run history. dlt pipelines and dbt builds are both documented Flight recipes. Two catches on the free plan, which matter because we promised "free tiers only":

- Flights get **30 minutes of compute per day** and run **on demand** only.
- **Scheduling needs a credit card on file**, even on the free Lite plan. Flights are also still in *public preview*.

So for a free *schedule* we suggest **GitHub Actions cron** (free for public repos) as the "something runs every morning" layer, and Flights as the "run it inside MotherDuck" layer that we demo by triggering it by hand or from CI. ✅ *Decision D6, see section 14.*

## 10. Dashboards as code: Dives with review and preview

A **Dive** is an interactive dashboard in MotherDuck, written as code (React plus SQL), often drafted by an agent. MotherDuck's open-source **Blueprints** template gives us the exact team workflow you described:

1. Edit the Dive on a branch, run `make validate` locally.
2. Open a pull request. CI deploys a **preview Dive** tagged with the branch name and comments the link on the PR.
3. A reviewer reads the code *and* clicks the live preview.
4. Merge to `main`. CI creates or updates the **production Dive**.
5. Delete the branch. CI removes the preview.

Two gotchas worth teaching: deleting a Dive's files from git does **not** delete the production Dive, and CI needs a `MOTHERDUCK_TOKEN` secret, which should be the `svc_pipeline` token, not your personal one.

## 11. Agents and MCP

**MCP** is a standard plug that lets an AI assistant call tools, such as "run this SQL" or "list tables". We use it in three places:

| Where | Server | Access |
| --- | --- | --- |
| Building (you and Claude in your editor) | MotherDuck remote MCP | Your account, read/write while building |
| Exploring in dev | `mcp-server-motherduck` pointed at `dev.duckdb` | Read-only file |
| Anything public or automated | `mcp-server-motherduck` with `svc_reader`'s read scaling token, in SaaS mode | Read-only, marts only |

The interesting lesson: **the agent is just another identity**. It gets a role, a token, and a scope, like any other tool in section 8. The dbt MCP server (which lets an agent read model docs and lineage) is a nice stretch goal.

### 11.1 A semantic layer, so agents and dashboards agree on numbers

If an agent computes "total spent on food" one way and the Dive computes it another way, people stop trusting both. A **semantic layer** solves this. You define each metric once (what it sums, how it filters, what you can slice it by), and every consumer asks for the metric by name instead of writing its own SQL.

MotherDuck does not have a built-in semantic layer, so we have to pick one (this is capability C16):

| Option | What it is | Fits us because | Watch out for |
| --- | --- | --- | --- |
| **dbt MetricFlow** (open source, with dbt Core) | Metrics and semantic models defined in YAML next to our dbt models. MotherDuck has a [cookbook](https://motherduck.com/docs/cookbook/dbt-metricflow/) for it | It sits in the dbt project we already have, and the dbt skills cover it | Needs a time spine model and the `DBT_TARGET` setting |
| **MotherDuck Guides** | Written context MotherDuck's agents and Dives read ("what each table means, how to compute X") | Zero new tools, and it improves agent answers straight away | It's guidance in prose, not enforced definitions |
| **Boring Semantic Layer** | A small Python library built on Ibis, with an optional MCP server | Agents query governed metrics over MCP, which fits the "agentic" story | Another tool to learn. Better as a phase 2 experiment |
| Cube, Rill, Malloy, Wren | Fuller semantic layer or BI tools | Mature | None of them works with Dives, and they add servers to run |

**Proposal:** MetricFlow plus Guides when we reach the marts. Boring Semantic Layer is an optional phase 2 for agent queries. ✅ *Decision D12, see section 14.*

**Evals from day one.** We should also write a small file of **question and answer evals** early, for example "How much did I spend on Glovo in March 2026?" with the answer checked by hand. Every time we change models, metrics or agent setup, we run the agent against these and see if it still gets them right. That's how you know the agentic part works, instead of hoping it does. ✅ *Decision D13, see section 14.*

## 12. The agent toolkit: official skills, plugins and MCP servers

We build this *with* coding agents, so the agents need to know the tools as well as we do. Two kinds of help exist, and they work together:

- **Skills** are instructions and know-how an agent loads when a task needs it ("how to write a dbt staging model the dbt Labs way").
- **MCP servers** are tools an agent can call ("run this query", "list my pipelines").

dbt and MotherDuck publish official, open-source sets. dlt's official set is tied to its paid platform, so for dlt we write our own. We only use official or our own skills, pin their versions, and read the skill files before trusting them, because a skill is effectively code that steers the agent.

| Tool | Official kit | What's in it | How to install (Claude Code) | We use it for |
| --- | --- | --- | --- | --- |
| **dlt** | ~~dltHub AI Harness~~ ❌ not usable here (see below) | — | — | — |
| **dlt** | Our own project skill + the [dlt docs for LLMs](https://dlthub.com/docs/llms.txt) | A `skills/dlt-pipelines` skill we write: our conventions, the inbox source changes, how to run and inspect pipelines | Lives in the repo | Writing and debugging the inbox pipeline |
| **dbt** | [dbt Agent Skills](https://docs.getdbt.com/blog/dbt-agent-skills) | Skills for building models, writing tests, exploring sources, semantic layer, configuring the dbt MCP server | `/plugin marketplace add dbt-labs/dbt-agent-skills` then `/plugin install dbt@dbt-agent-marketplace` | Modelling, tests, docs |
| **dbt** | [dbt MCP server](https://github.com/dbt-labs/dbt-mcp) | Tools to run dbt commands, read lineage and model docs | Configured via the skill above, local mode works with dbt Core | Letting agents read lineage and docs |
| **MotherDuck** | [MotherDuck Skills](https://motherduck.com/docs/key-tasks/ai-and-motherduck/agent-skills/) | Skills for querying, Dives (`motherduck-create-dive`), Flights, Blueprints deploys, the CLI | `/plugin marketplace add motherduckdb/agent-skills` then `/plugin install motherduck-skills@motherduck-skills` | Dives, Flights, RBAC, deploys |
| **MotherDuck** | Remote MCP server, and local [`mcp-server-motherduck`](https://github.com/motherduckdb/mcp-server-motherduck) | SQL tools, catalog search, Dive tools | Remote: add the hosted server. Local: `uvx mcp-server-motherduck` | Exploring data while building; scoped read-only access for agents |

Checks done during planning:

- ~~Which dltHub toolkits are free.~~ **Checked: none are, for us.** dlt itself is open source (Apache 2.0), but **dltHub** is the paid platform on top of it. The AI Harness ships under the "dltHub License", which only allows use *in connection with dltHub Services* and explicitly not for code that runs on another runtime. That rules it out for a free, public course that runs on a laptop and MotherDuck. The `dlthub` CLI comes from the `dlt[hub]` extra and fetches those toolkits, so we skip it too. Instead we write our own small dlt skill, which is also a good lesson in how skills work.
- The dbt kits (`dbt-agent-skills`, `dbt-mcp`) are Apache 2.0, MotherDuck's `agent-skills` is MIT and `mcp-server-motherduck` is MIT. All fine for a public repo.
- The exact versions to pin, and whether any skill asks for credentials in chat. dltHub's own guide recommends a `CLAUDE.md` rule that the agent never asks for secrets in chat; we'll adopt it.
- Whether to commit a project-level `.mcp.json` and plugin list so readers get the same setup with one command. ✅ *Decision D9, see section 14.*

## 13. Coding conventions

Conventions are agreements that make the repo feel like one person wrote it. They matter even more with agents, because agents copy whatever patterns they see. **Agreed on 2026-12-20:**

**Python and dlt**
- ✅ *Agreed 2026-12-20:* Python 3.12, managed with **uv** (`pyproject.toml`, `uv.lock` committed).
- ✅ *Agreed 2026-12-20:* **ruff** for linting and formatting, **pytest** for tests, type hints on public functions.
- Sources, destinations and pipelines are separate objects, put together at run time by a CLI. Resources are named as nouns (`emails`, `parsed_receipts`) and use `write_disposition="merge"` on a stable key, so re-runs never duplicate.
- ✅ *Agreed 2026-12-20:* `config.toml` is committed, `secrets.toml` and `.env` never are. A `.env.example` lists every variable with a fake value.
- ✅ *Agreed 2026-12-20:* Parsers are pure functions (`html -> Receipt`) with a fixture test for every template version we meet.

**dbt and SQL**
- Model names: `stg_<source>__<entity>`, `int_<entity>__<verb>`, `fct_<event>`, `dim_<thing>`, `mart_<use>`.
- Every model has a `.yml` entry with a description, its grain, and `unique` + `not_null` on the key.
- Staging models are views, marts are tables. No `select *` after staging.
- CTE style: import CTEs at the top, one logical step per CTE, a `final` CTE at the end.
- Lowercase SQL, trailing commas, formatted with **sqlfluff** (DuckDB dialect).

**Git and reviews**
- `main` is always deployable. Short-lived branches named `feat/`, `fix/`, `docs/`, `chore/`.
- [Conventional Commits](https://www.conventionalcommits.org/) (`feat(dbt): add fct_orders`), small PRs, squash merge, CI must pass.
- Decisions get a short record (an **ADR**, architecture decision record: context, decision, consequences), so the "why" survives. ADRs are grouped in **domain folders**:

  ```
  docs/decisions/
  ├─ README.md          ← index of every ADR: number, title, domain, status
  ├─ platform/          ← repo, tooling, conventions, environments
  ├─ ingestion/         ← sources, parsers, dlt, the pipeline factory
  ├─ warehouse/         ← databases, schemas, layers, storage formats
  ├─ modelling/         ← dbt, grain, metrics, semantic layer
  ├─ access/            ← RBAC, service accounts, shares, secrets, PII
  ├─ orchestration/     ← scheduling, CI, Flights, run ledger
  ├─ serving/           ← Dives, the data app, the Wrapped video
  └─ agents/            ← skills, MCP servers, evals
  ```

  Numbers stay **global** (`ingestion/0007-own-the-inbox-source.md`), so every ADR has one unique id even if it moves folder, and the index still shows the order decisions were made. Each ADR starts with a small header: `status` (proposed, accepted, superseded), `date`, `domain`, and `supersedes` when it replaces an older one. ✅ *Decision D16:* global numbers.

**Agents**
- A root `CLAUDE.md` (and `AGENTS.md` for other assistants) holding the rules above plus: never ask for or print secrets, never paste raw email bodies into chat, use read-only tokens unless the task is a write, run `make check` before saying a task is done.

**Docs**
- One file per phase, `docs/NN-topic.md`, each ending with "What you learned" and "Try it yourself", so they can become video scripts later.

### 13.1 Pipeline design: sources, destinations and pipelines assembled at run time

dlt already has the three objects we want. We keep them apart in the code and only join them when a run starts:

| Object | What it is in dlt | Where it lives | Example |
| --- | --- | --- | --- |
| **Source** | A `@dlt.source` function that returns resources | `ingestion/sources/<name>/` | `inbox` |
| **Resource** | One stream of rows inside a source | Same module as its source | `emails`, `parsed_receipts` |
| **Source profile** | The same source with its own config section (dlt's `source.clone(section=...)`) | `config.toml` | `inbox.personal`, `inbox.old` |
| **Destination** | A *named destination* whose type and credentials come from config, not code | `config.toml` + `secrets.toml` | `raw_dev` (DuckDB file), `raw_prod` (MotherDuck) |
| **Pipeline** | `dlt.pipeline(...)`: runs a source into a destination and keeps the state | Built by the factory, never written by hand | `inbox__personal__raw_prod` |

**The factory** is one small module (about 100 lines) that:

1. Looks the source up in a **registry** (a plain dict: `{"inbox": inbox_source}`, so a beginner can read it in one glance).
2. Clones it for the profile (`--profile personal`) and picks resources (`--resources emails`).
3. Resolves the named destination (`--dest raw_prod`).
4. Builds the pipeline with a **derived, stable name**: `{source}__{profile}__{destination}`.
5. Runs it and writes a row to the **run ledger** (C13): when, how long, rows per table, status.

Why the name matters: dlt stores incremental state (like "last email UID seen") under the pipeline name. If the name changes between runs, dlt thinks it's a new pipeline and reloads everything. Deriving it from the three parts makes that impossible to get wrong, and it keeps dev and prod state apart.

**The CLI** is a thin layer over the factory:

```bash
dp sources                                   # list registered sources and resources
dp run inbox --profile personal --dest raw_dev
dp run inbox --profile all --dest raw_prod  # every configured inbox
dp run inbox --profile personal --dest raw_dev --resources emails --since 2024-01-01   # backfill (C2)
dp runs --last 10                            # read the run ledger
```

**Any kind of source fits the same slot** ([ADR 0020](decisions/ingestion/0020-source-contract.md)). dlt has three kinds, all open source: *core* sources built into dlt (`filesystem` for CSV, JSONL or Parquet on a laptop or in an S3, GCS or Azure bucket; `rest_api` for any REST API; `sql_database`), *verified* sources we copy in at a pinned commit (Google Sheets, Stripe, Notion, …), and *custom* sources we write. Each gets a folder in `ingestion/sources/`, one registry entry saying its kind and where it came from, its own `raw.<name>` dataset, and a dbt staging model.

The same factory function is what GitHub Actions calls on a schedule and what a MotherDuck Flight calls later, so there is only one way to run a pipeline. Adding a new source (C15) means writing one module and adding one line to the registry.

Settled in *Decision D15*: Typer, an explicit dict registry, and a `_ops.runs` ledger in each destination. The options we weighed:
- CLI name (`dp` is a placeholder) and library: **Typer** (type hints become CLI options, good for teaching) or plain `argparse` (no dependency).
- Registry as an explicit dict (simplest, recommended) or auto-discovered via Python entry points (more "plugin-like", more magic).
- Where the ledger lives: a `_ops.runs` table next to the data in each destination (recommended), or one central place.

## 14. Decisions

All agreed on 2026-12-20 unless marked. Each one becomes an ADR in `docs/decisions/<domain>/` during P0.

| # | Decision | Agreed | ADR domain |
| --- | --- | --- | --- |
| D1 | Inbox login | IMAP + Gmail app passwords, login code kept swappable for OAuth later | ingestion |
| D2 | Where parsing happens | Python parsers right after extract, tested on fixtures. LLM extraction is a later experiment (C18) | ingestion |
| D3 | Location detail | City only in marts | access |
| D4 | Dev target | Local DuckDB files (`raw.duckdb`, `analytics.duckdb`), MotherDuck for prod | platform |
| D5 | dbt flavour | dbt-core + dbt-duckdb | modelling |
| D6 | Scheduling | GitHub Actions cron; a Flight run on demand as the MotherDuck demo | orchestration |
| D7 | Public sample data | Later (C21). CI uses redacted fixtures and dbt unit tests | platform |
| D8 | Currencies | Keep the original amount on every row, convert once in `intermediate` at the order-day rate, rates in a dated `fx_rates` table. Reporting currency is **NGN**. Parsers record the currency each receipt actually shows, because some foreign trips may have been charged in NGN. 🟡 **Still to check:** which free FX source covers NGN (during M2) | modelling |
| D9 | Agent setup in the repo | Commit `.mcp.json`, plugin list and `CLAUDE.md`, versions pinned, no secrets | agents |
| D10 | Capabilities | C1 to C15 must; C16 to C21 later | platform |
| D11 | Conventions | Section 13 as written | platform |
| D12 | Semantic layer | dbt MetricFlow + MotherDuck Guides when we reach C16; Boring Semantic Layer as a phase 2 option | modelling |
| D13 | Agent evals | About 10 hand-checked questions, written once metrics exist (C20 follows C16) | agents |
| D14 | Inbox connector | Start from dlt's inbox source, copied at a pinned commit (ADR 0028), and fix it: HTML bodies, `(inbox_id, message_id)` keys, Gmail search, All Mail, fewer headers | ingestion |
| D15 | Pipeline factory and CLI | Typer CLI, explicit dict registry, `_ops.runs` ledger in each destination | ingestion |
| D16 | ADR numbering | Global numbers across domain folders, with an index README | platform |

## 15. Milestones

Each milestone ends with something you can show, a teaching note in `docs/`, and its ADRs updated. Capabilities delivered are in brackets.

| # | Milestone | Done when | Est. |
| --- | --- | --- | --- |
| P0 ✅ | **Finish planning** (done 2026-12-20, ADRs 0001 to 0023): write ADRs for D1 to D16, `CLAUDE.md` and `AGENTS.md`, our dlt skill (first draft), pin dbt and MotherDuck plugin versions, `.mcp.json` | Every decision has an accepted ADR | outside the build budget |
| M0 | **Foundations**: uv project, ruff, pytest, Makefile, Dockerfile, CI skeleton (lint + tests), `.env.example`, MotherDuck account and 2 service accounts, Gmail app passwords | `make check` passes locally and in CI, `.gitignore` blocks secrets [C14] | 1h |
| M1 | **Pipeline framework + inbox source**: registry, named destinations, factory with derived pipeline names, Typer CLI, run ledger; inbox source reworked per D14, one profile per inbox, incremental + `--since` backfill | `dp run inbox --profile all --dest raw_dev` loads every Uber and Glovo email; a second run loads only new ones; `dp runs` shows both; a small CSV loads through the same CLI with the core `filesystem` source, proving the source contract [C1, C2, C13, C15] | 2.5h |
| M2 | **Parsers + FX**: pure parser per template, fixtures, `parsed_receipts` transformer, parser failure table, sender-to-parser routing; `fx_rates` loaded | 95%+ of emails parse, failures listed, adding a sender is one module + one line [C6, C15] | 2h |
| M3 | **Model**: dbt staging, intermediate (dedupe, FX), marts, tests, unit tests in CI, source freshness, docs | `dbt build` green on dev, `mart_wrapped` has real numbers for each year, rebuilding from raw needs no re-ingest [C3, C5, C6] | 2h |
| M4 | **Prod + access**: `raw`, `analytics` and `marts` on MotherDuck owned by `svc_pipeline`; restricted share of the `marts` database granted to `svc_reader`; SQL in `warehouse/` | Same commands with `--dest raw_prod` / `--target prod`; `svc_reader` reads marts and can't see `raw` [C4, C7, C8] | 1h |
| M5 | **Dive as code**: Blueprints layout, first Dive, PR preview, merge to prod | A PR shows a preview link, merging updates the Dive [C9] | 1.5h |
| M6 | **Agents + schedule**: MCP with the reader token, GitHub Actions cron running `dp run` + `dbt build` against prod, one Flight run on demand | An agent answers "what was my top restaurant in 2026?" from marts only; the data refreshes daily with the laptop closed [C10, C11, C12] | 1h |
| | | **Total** | **~11h** |

That's near the top of the 12 hour budget. If we run over, the Flight demo in M6 and Dive polish in M5 are the first things to move later, because neither blocks anything else.

**After the core, in this order:**

1. **Semantic layer** (C16): MetricFlow metrics + MotherDuck Guides.
2. **Agent evals** (C20): about 10 questions with hand-checked answers.
3. **Wrapped video**: animate the Wrapped mart (Remotion, Manim or similar, researched when we get there).
4. **Claude-built data app**: compare MotherDuck's app options first, then give Claude the reader token and free rein.
5. **Observability stack**, including usage and cost guardrails (C19).
6. **Synthetic public dataset** (C21), DuckLake (C17), LLM-assisted parsing (C18), more sources.

## 16. Glossary

- **Pipeline**: code that moves data from A to B, usually on a schedule.
- **dlt**: a Python library for writing pipelines. It handles schemas, incremental loads, and destinations.
- **dbt**: a tool that turns SQL `SELECT` statements into tables and views, with tests and docs.
- **DuckDB**: a fast analytical database that lives in a single file.
- **MotherDuck**: DuckDB as a cloud service, with sharing, dashboards (Dives), jobs (Flights), and roles.
- **DuckLake**: an open table format where data sits in Parquet files and a small database tracks the metadata. Optional for us.
- **Grain**: what one row of a table represents.
- **Fact / dimension**: tables of events with numbers / tables of things you slice events by.
- **Service account**: a non-human user for tools and automation.
- **Token**: a password for a program. Treat it like one.
- **MCP**: a standard for letting AI assistants call tools, such as running SQL.
- **Least privilege**: give every identity the smallest set of permissions that lets it do its job.

## Sources

- MotherDuck: [Manage Dives as code](https://motherduck.com/docs/key-tasks/dives/managing-dives-as-code/), [Dashboards as code blog](https://motherduck.com/blog/dashboards-as-code-dives/), [Blueprints repo](https://github.com/motherduckdb/motherduck-blueprints)
- MotherDuck: [RBAC](https://motherduck.com/docs/concepts/security-and-access/roles-and-access-control/), [GRANT READ ON SHARE](https://motherduck.com/docs/sql-reference/motherduck-sql-reference/grant-access/), [CREATE SHARE](https://motherduck.com/docs/sql-reference/motherduck-sql-reference/create-share/), [Service accounts](https://motherduck.com/docs/key-tasks/service-accounts-guide/create-and-configure-service-accounts/), [Read scaling](https://motherduck.com/docs/key-tasks/authenticating-and-connecting-to-motherduck/read-scaling/), [Read-only access for AI](https://motherduck.com/docs/key-tasks/ai-and-motherduck/securing-read-only-access/)
- MotherDuck: [Flights](https://motherduck.com/docs/key-tasks/flights/), [Run a dlt pipeline as a Flight](https://motherduck.com/docs/cookbook/flight-dlt-ingest/), [Pricing](https://motherduck.com/product/pricing/)
- MotherDuck: [dbt integration](https://motherduck.com/docs/integrations/transformation/dbt), [dbt dual execution](https://motherduck.com/docs/cookbook/dbt-dual-execution/), [DuckLake](https://motherduck.com/docs/concepts/database-and-storage/ducklake.md)
- MCP: [mcp-server-motherduck](https://github.com/motherduckdb/mcp-server-motherduck)
- Semantic layer: [dbt MetricFlow on MotherDuck](https://motherduck.com/docs/cookbook/dbt-metricflow/)
- Agent kits: [dltHub AI Harness licence](https://github.com/dlt-hub/dlthub-ai-harness/blob/master/LICENSE), [dltHub pricing](https://dlthub.com/pricing), [dbt Agent Skills](https://docs.getdbt.com/blog/dbt-agent-skills), [MotherDuck Skills](https://motherduck.com/docs/key-tasks/ai-and-motherduck/agent-skills/), [MotherDuck Skills blog](https://motherduck.com/blog/motherduck-agent-skills/)
- dlt: [Inbox verified source](https://dlthub.com/docs/dlt-ecosystem/verified-sources/inbox)
- dbt: [DuckDB setup](https://docs.getdbt.com/docs/core/connect-data-platform/duckdb-setup), [dbt-duckdb](https://github.com/duckdb/dbt-duckdb), [DuckDB ships inside dbt v2](https://duckdb.org/2026/09/22/dbt-fusion)
- Google: [Transition from less secure apps to OAuth](https://knowledge.workspace.google.com/admin/sync/transition-from-less-secure-apps-to-oauth)

Free-tier figures (10 GB storage, 10 compute hours a month, 2 service accounts, Flights 30 min/day and scheduling with a card on file) were read from MotherDuck's pricing and billing pages in December 2026. Re-check them before recording.
