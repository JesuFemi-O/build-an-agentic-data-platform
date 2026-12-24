# M1: Pipeline framework and inbox source

Milestone M1 builds the frame that every later phase uses. You get a registry of sources, named destinations, a pipeline factory, the `adp` command line and a run ledger. You also get the first real source: the inbox, which reads Uber and Glovo emails from Gmail into DuckDB. The plan in [`docs/00-plan.md`](00-plan.md) lists M1 after the M0 repo setup and before parsing and dbt. Those phases need raw emails in `raw`, so M1 comes first.

Before you start, you need Python 3.12, `uv` and the repo cloned. You also need a Gmail account with an app password. An app password is a separate password that lets one program read your mail. You do not need prior dlt knowledge.

The note has five sections:

1. **dlt in five minutes** explains sources, resources, merge and named destinations.
2. **The pipeline factory and adp** shows how one command builds a pipeline and writes the ledger.
3. **Adding a source: the contract** lists the rules that every source follows.
4. **The inbox source** explains sender groups, their cursors and the backfill cap.
5. **Your first real run** loads your own inbox, step by step.

## 1. dlt in five minutes

### What dlt is

**dlt** ("data load tool") is a Python library that loads data into a database. You write code that yields rows. dlt creates the tables, infers the columns and loads the rows. It also remembers where the last run stopped.

### Source and resource

A **resource** is a function that yields rows. One resource becomes one table. A **source** groups resources that belong together.

In this repo, the `inbox` source reads one mailbox. It has one resource, `emails`:

```python
@dlt.source(name="inbox")
def inbox(profile=None, host=dlt.config.value, password=dlt.secrets.value, ...):
    @dlt.resource(primary_key=PRIMARY_KEY, write_disposition="merge")
    def emails():
        ...
        yield rows
    return emails
```

A **profile** is one mailbox, such as `personal`. Each profile gets its own copy of the source ([ADR 0009](decisions/ingestion/0009-runtime-pipeline-factory.md)).

### Write dispositions

A **write disposition** tells dlt what to do when a table already has rows. `append` adds rows. `replace` rewrites the table. `merge` updates rows that match a key and inserts the rest.

The `emails` resource uses `merge` on a stable key: the inbox and the message ID. If you load the same email twice, you still get one row. That makes every run safe to repeat.

### Where tables land

A **dataset** is dlt's word for a schema. The pipeline factory names the dataset after the source. So the table is:

```
raw.inbox.emails
```

That reads as catalog `raw`, schema `inbox`, table `emails`. The catalog comes from the database file name. In DuckDB, a file called `raw.duckdb` gives a catalog called `raw`. dbt reads from that catalog ([ADR 0004](decisions/platform/0004-local-duckdb-dev-motherduck-prod.md)).

### Named destinations

A **destination** is where dlt writes. We use **named destinations**, so the code never says "DuckDB" or "MotherDuck". It says `raw_dev` or `raw_prod`. The names and types live in `.dlt/config.toml`:

```toml
[destination.raw_dev]
destination_type = "duckdb"

[destination.raw_prod]
destination_type = "motherduck"
```

`raw_dev` writes to a local DuckDB file. `raw_prod` writes to MotherDuck, a hosted DuckDB. You pick one when you run a pipeline. The code does not change.

### Where credentials go

`config.toml` is committed to git, so it holds no secrets. dlt enforces this idea with two markers in the source signature. `dlt.config.value` reads a plain setting. `dlt.secrets.value` reads a secret, and dlt looks for it only in environment variables or `.dlt/secrets.toml`. Neither place is committed.

You set the dev database path like this. The value here is fake. Export it in your shell, or put it in `.env`, because `adp` loads `.env` from the repo root:

```sh
export DESTINATION__RAW_DEV__CREDENTIALS=data/raw.duckdb
```

The prod token `MOTHERDUCK_TOKEN` goes only in a shell that does not start an agent ([ADR 0033](decisions/access/0033-agents-cannot-reach-prod.md)).

If you do not set the dev path, dlt writes `raw_dev.duckdb` in the current folder, and the catalog becomes `raw_dev`, not `raw`.

The double underscores map to toml sections. `.env.example` lists every variable.

## 2. The pipeline factory and adp

### Why we build pipelines at run time

A **pipeline** is a dlt object that extracts data from a source and loads it into a destination. You could write one script per pipeline. That gets messy fast: two inboxes and two destinations already make four scripts.

Instead, we assemble each pipeline when it runs ([ADR 0009](decisions/ingestion/0009-runtime-pipeline-factory.md)). One function, `factory.run()` in `ingestion/factory.py`, joins a source, a profile and a destination. No source names a destination, and no code calls `dlt.pipeline()` outside the factory and the ledger.

### The registry

The **registry** is one explicit dict, `SOURCES`, in `ingestion/sources/registry.py`. Each entry is a `SourceSpec` with a name, a kind (`core`, `verified` or `custom`), a build function and a `profiles` flag. To add a source, you add one entry. Nothing is found by magic.

### Profiles

A **profile** is one configured copy of a source. For example, the `inbox` source can have a `personal` profile and a `work` profile ([ADR 0029](decisions/ingestion/0029-rename-instance-to-profile.md)). You list them in config:

```toml
[sources.inbox]
profiles = ["personal", "work"]

[sources.inbox.personal]
# settings for this profile only
```

The profile `personal` reads `[sources.inbox.personal]` first. It falls back to `[sources.inbox]` for any key it does not set. A source without a `profiles` list has one profile, `default`. A profile name uses lowercase letters, digits and single underscores. `all` is reserved.

### The pipeline name

The factory names each pipeline `{source}__{profile}__{destination}`, for example `inbox__personal__raw_dev`.

The name matters because dlt stores **incremental state** under it. Incremental state is what the pipeline remembers between runs, such as "I already loaded mail up to this date". If you rename a pipeline, dlt sees a new pipeline with no memory. The next run then loads everything again. This is also why profile names cannot contain `__`: the name would become ambiguous.

All profiles of a source load into one dataset, named after the source. This keeps one schema, so column types cannot drift between profiles.

### Optional staging

Some destinations load through a **staging destination**, a place where files wait before the final load. You set it in config only:

```toml
[ingestion.destinations.raw_redshift]
staging = "s3_stage"
```

A destination without this key loads directly. The ledger uses the same staging.

### The run ledger

The **run ledger** is the table `_ops.runs` in each destination. Each run adds one row: pipeline name, source, profile, destination, start time, duration, status (`succeeded` or `failed`), the error text and the rows loaded per table.

Two rules keep it honest:

- The factory writes the row in a `finally` block. A failed run still leaves a row.
- A second pipeline writes the ledger. If that write fails, the factory logs an error and moves on. The ledger never changes the result of the run.

### The adp command

`adp` is the command line over the factory and the ledger ([ADR 0027](decisions/ingestion/0027-cli-name-and-packaging.md)). It has three commands.

```bash
uv run adp sources                      # list registered sources
uv run adp run inbox --profile all      # run every profile of a source
uv run adp runs --last 5                # newest ledger rows, as JSON lines
```

`adp sources` prints one line per source, such as `inbox`, its kind and `profiles=true`.

The options of `adp run <source>`:

| Option | Meaning |
|---|---|
| `--profile` | One profile name, or `all`. Default: `default`, which only exists for a source without a `profiles` list. |
| `--dest` | A named destination from config. Default: `raw_dev`. |
| `--resources` | Comma-separated resources to run. |
| `--since` | Load items from this date, `YYYY-MM-DD`. |
| `--progress` | `log`, `none`, `tqdm`, `enlighten` or `alive_progress`. Default: the source's `progress` config, else `log`. |
| `--json` | Print the full load info as JSON. |

`--log-level` (`warning`, `info` or `debug`) belongs to `adp` itself, so it comes before the command: `uv run adp --log-level debug run inbox`.

With `--profile all`, a failed profile does not stop the others. At the end, `adp` names each failed profile and exits with code 1.

### What the default log looks like

Our log lines go to stderr as `[tag] message`. Stdout stays free, so `--json` output can be piped. At the default `info` level, one run prints lines like these (values are examples):

```text
[factory] inbox__personal__raw_dev into raw_dev: incremental
[factory] inbox__personal__raw_dev loaded 120 rows in 8.4s
ok: inbox__personal__raw_dev load_id=1700000000.1 dataset=inbox
ok: 1 run(s) of inbox into raw_dev
```

Use `--log-level debug` to also see the ledger write and dlt's own messages.

## 3. Adding a source: the contract

### Why a contract

Email is our first source, not our last. We want a new source to be routine work. So every source follows one contract ([ADR 0020](decisions/ingestion/0020-source-contract.md)). The factory, the CLI and the run ledger never change when you add a source.

### Three kinds of source

- **Core**: ships inside `dlt`. Examples are `filesystem` (CSV, JSONL, Parquet), `rest_api` and `sql_database`. You copy no code. You wrap it with our config.
- **Verified**: a source from the `dlt-hub/verified-sources` repo, such as GitHub or HubSpot. You copy its code into this repo and own it from then on.
- **Custom**: your own `@dlt.source` function, written in this repo. The receipts source in M2 is the first one.

### The contract

Every source, of any kind, does four things:

1. It lives in one folder, `ingestion/sources/<name>/`.
2. It has one entry in the registry, `ingestion/sources/registry.py`. The entry is a `SourceSpec` with a `name`, a `kind`, a `build` function and an `upstream` (where the code came from).
3. It loads into its own dataset, `raw.<name>`.
4. It gets a dbt staging model, `stg_<name>__<entity>`, before anything downstream uses it.

The `build` function never names a destination. The factory joins source and destination at run time.

Keep each source small. A Python module has at most 300 lines and a test file at most 400 ([ADR 0026](decisions/platform/0026-file-length-limits.md)). `make check` fails on a longer file, so split it.

### Copying a verified source

Never run `dlt init` in this repo. It writes to `.dlt/config.toml` and `secrets.toml`, and our committed config holds the named destinations. [ADR 0028](decisions/ingestion/0028-copy-verified-sources-at-a-pinned-commit.md) gives the safe steps. Pick a commit SHA, not a branch. Fetch `sources/<name>/` at that SHA with `gh api`. Put the files in `ingestion/sources/<name>/`. Write an `ORIGIN.md` with the repo, path, SHA and date. Set `upstream` in the registry to the same SHA. Add config keys and fake secret names by hand.

### The proof: the CSV demo

`ingestion/sources/csv_demo/` is a core source with no custom parsing code. It reads CSV files from a folder. The whole source is short:

```python
files = filesystem(bucket_url=bucket_url, file_glob=file_glob)
rows = (files | read_csv_duckdb(filename=True)).with_name("rows")
rows.add_map(_name_file)
rows.apply_hints(primary_key=("file_name", "id"), write_disposition="merge")
```

`filesystem` lists the files. `read_csv_duckdb` reads each one. The `|` pipe sends the file list into the reader. The resource is named `rows`, a noun, as our rules ask. `_name_file` renames the `filename` column to `file_name`.

The settings live in `config.toml`, not in code:

```toml
[sources.csv_demo]
bucket_url = "tests/fixtures/csv_demo"
file_glob = "*.csv"
```

The registry entry says `kind="core"` and `upstream="dlt.sources.filesystem"`.

### Why merge on `(file_name, id)`

`merge` means a re-run updates existing rows instead of adding copies. dlt needs a **primary key** to know which rows match. If the key were only `id`, two files that both contain `id = 1` would overwrite each other. Adding `file_name` makes each row unique per file. The rule is that `id` must be unique inside one file. The same `id` in two files loads as two rows.

### Run it

```bash
uv run adp run csv_demo --dest raw_dev
```

With `DESTINATION__RAW_DEV__CREDENTIALS=data/raw.duckdb` exported, the data lands in `raw.csv_demo`, in the local dev database. It never touches prod.

### Sketch: adding GitHub or HubSpot

You touch these files:

1. `ingestion/sources/github/`: the copied code, plus `ORIGIN.md` with the pinned SHA.
2. `ingestion/sources/registry.py`: one `SourceSpec` with `kind="verified"` and the `upstream` SHA.
3. `.dlt/config.toml`: the non-secret settings, for example the repo name.
4. `.env.example`: fake names for the secrets, such as a token.
5. `transform/`: a `sources.yml` entry and a `stg_github__<entity>` model.
6. `tests/`: at least a smoke run against `raw_dev`.

You do not touch the factory, the CLI or the destinations.

## 4. The inbox source

The inbox source reads emails from Gmail and turns each one into a row. It lives in `ingestion/sources/inbox/`.

### Why IMAP and an app password

**IMAP** is the standard protocol that mail clients use to read a mailbox. We log in over SSL with a Gmail **app password**: a 16-character password that works for one app and that you can revoke alone. This avoids a Google Cloud project and OAuth setup for a learning repo. [ADR 0006](decisions/ingestion/0006-read-gmail-over-imap.md) has the full reasoning. The login is one small function, `login()` in `imap.py`, so we can swap it later.

The password never appears in a file we commit. It comes from `.dlt/secrets.toml` or an environment variable.

### Why we own the source

dlt ships a verified `inbox` source. We copied it at a pinned commit and then changed it. [ADR 0007](decisions/ingestion/0007-own-the-inbox-source.md) gives the reasons. `ingestion/sources/inbox/ORIGIN.md` lists the upstream commit and a table of every change. The main changes:

- One resource, `emails`, instead of three.
- A merge key of `(inbox_id, message_id)`, because UIDs repeat across inboxes.
- One cursor per sender group instead of one cursor for the whole inbox.
- The raw message plus decoded HTML and plain text.

### Reading safely

We read the folder `[Gmail]/All Mail`. It holds every message, including archived receipts. We open it **read-only**, and we fetch with `BODY.PEEK[]`. A normal fetch marks a message as read. `PEEK` returns the same bytes and leaves the Seen flag alone. Your inbox looks the same after a run.

Gmail adds its own search syntax to IMAP: **X-GM-RAW**. You can write the same query you type in the Gmail search box. For a group with sender `example.com` and subject `receipt`, the query looks like `(from:"example.com") (subject:"receipt")`.

### UIDs and UIDVALIDITY

A **UID** is a number that IMAP gives each message in a folder. New messages get higher UIDs. So "the highest UID I have read" is a good cursor.

**UIDVALIDITY** is a second number for the folder. If the server ever renumbers the folder, it changes UIDVALIDITY. Old UIDs then mean nothing. We store it on every row. If it changes, every cursor resets and the source reloads. Merge removes the duplicates.

### The decoder

`messages.py` has one pure function, `to_row(raw, inbox_id, uid, uidvalidity)`. Pure means no network and no dlt, so tests are easy. The row has these columns:

| Column | Meaning |
| --- | --- |
| `inbox_id`, `message_id` | The merge key |
| `uid`, `uidvalidity` | The IMAP position |
| `raw` | The full message, unchanged |
| `sender`, `subject`, `date` | Decoded headers |
| `text_html`, `text_plain` | First part of each type, decoded with its own charset |
| `sender_group` | Added by the source (see below) |

We drop every other header. In particular, To and Cc never reach the database.

**Message-ID cleanup:** the `Message-ID` header is the natural key, but real ones vary. We trim spaces, remove the `<>`, and lowercase it. If the header is missing, the key is `sha256:` plus a hash of the raw bytes. The same message then always gets the same key.

### Sender groups

You name the senders you care about in `.dlt/config.toml`:

```toml
[sources.inbox.senders.uber]
from = ["uber.com"]

[sources.inbox.senders.glovo]
from = ["glovoapp.com"]
subject = ["your order"]   # optional
```

`from` holds addresses or domains. `subject` is optional and narrows the group. Each group becomes one Gmail query. Each row gets a `sender_group` column. It holds the first group, in config order, whose filter matches the headers. If Gmail finds a message but no local filter matches, the value is `unmatched`. A parser then never receives the wrong sender's email.

### One cursor per group

```text
 group      cursor (last UID read)
 uber       4120   -> next run reads UID 4121 and up
 glovo      3987   -> next run reads UID 3988 and up
 newshop    none   -> starts at UID 1, backfills only itself
```

Each group keeps its own cursor in resource state, with a fingerprint of its filter. A new group, or a group whose filter changed, starts at UID 1. The other groups keep their cursors. So adding a sender does not re-read the senders you already loaded.

### The `max_messages` cap

`max_messages` (default 2000, `0` for no cap) limits each group in one run. A group reads its oldest new UIDs, and its cursor moves only as far as it read. A large backfill then takes several runs. If a run fails, dlt keeps no rows and no state from it, so you lose one run at most. The log says how many messages are left. Run again until it stops saying so.

### Backfills with `--since`

`--since 2026-01-01` reads every group from that date. It moves no cursor. You can load old mail without touching the normal flow. The cap applies here too, but a `since` run does not continue where it stopped. A repeat run reads the same messages again. Use a later date, or set `SOURCES__INBOX__MAX_MESSAGES=0` for that run.

### Why not dlt's `incremental`?

dlt's `incremental` drops rows below its last value. That breaks two things we need: reloading one group from UID 1, and a `since` backfill of older mail. So we keep the cursors by hand in resource state, and we save them only after every row of the run is yielded.

## 5. Your first real run

All values below are fake. Use your own.

1. Put the Gmail login in `.dlt/secrets.toml`. This file is never committed. The profile name `personal` must match the name in `profiles`:

   ```toml
   [sources.inbox.personal]
   email_account = "someone@example.com"
   password = "fake-app-password"
   ```

2. Set the destination. `raw_dev` is a local DuckDB file. The file name sets the catalog name `raw`:

   ```sh
   export DESTINATION__RAW_DEV__CREDENTIALS=data/raw.duckdb
   ```

3. Optional: list the local profiles. This variable overrides `profiles` in `.dlt/config.toml`:

   ```sh
   export SOURCES__INBOX__PROFILES='["personal"]'
   ```

4. Run every profile:

   ```sh
   uv run adp run inbox --profile all --dest raw_dev
   ```

5. Run the same command again. Each run reads at most `max_messages` per sender group. Repeat until no `messages left` line appears in the log.

6. Read the ledger:

   ```sh
   uv run adp runs --last 5
   ```

   Each run is one row. The ledger also lives in `_ops.runs` in the destination.

### Two common mistakes

- **A misspelt profile in the secrets header.** If the header names a profile that is not in `profiles`, dlt cannot find `email_account` and raises `ConfigFieldMissingException`. Check that the two names match.
- **Setting a value in two places.** `adp` loads `.env` from the repo root. A shell value wins over `.env`, and `.env` wins over `.dlt/secrets.toml`. `adp` skips `MOTHERDUCK_TOKEN` in `.env` and logs a warning.

## What you learned

- A source is a function that yields resources. A profile is one configured copy of it.
- The factory joins a source profile to a named destination. It names the pipeline and writes one ledger row per run.
- Every source follows one contract: one folder, one registry entry, its own `raw.<name>` dataset.
- The inbox keeps one cursor per sender group. A cap per run lets a large backfill finish over several runs.
- The CSV demo proves the contract: a core dlt source loads through the same CLI with no custom code.

## Try it yourself

1. Add a sender group, for example `[sources.inbox.senders.bolt]` with `from = ["bolt.eu"]`. Run again. Only the new group backfills.
2. Run the CSV demo with your own file. Set `bucket_url` in `[sources.csv_demo]` to your folder. Run `uv run adp run csv_demo --dest raw_dev`. Keep an `id` column that is unique in each file.
3. Open `data/raw.duckdb` with DuckDB. Run `select * from _ops.runs order by started_at desc limit 5`. Compare the result with `adp runs`.
4. Lower `max_messages` to 50. Count how many runs a backfill needs.

