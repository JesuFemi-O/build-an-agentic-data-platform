# Ingestion

## What lives here

The code that reads receipt emails from Gmail and loads them into the `raw` database. It holds dlt sources, the Python parsers, the pipeline factory and the CLI.

## How it is organised

- `sources/<name>/`: one folder per dlt source. A registry dict lists every source ([ADR 0020](../docs/decisions/ingestion/0020-source-contract.md)).
- `parsers/`: pure functions, one per sender template ([ADR 0008](../docs/decisions/ingestion/0008-parse-receipts-in-python.md)).
- The factory assembles each pipeline at run time from a source profile and a named destination ([ADR 0009](../docs/decisions/ingestion/0009-runtime-pipeline-factory.md)).
- `.dlt/config.toml` holds settings. Secrets never enter the repo.

The inbox source is our own, not dlt's verified source ([ADR 0007](../docs/decisions/ingestion/0007-own-the-inbox-source.md)).

## How to run

The CLI is `adp` ([ADR 0027](../docs/decisions/ingestion/0027-cli-name-and-packaging.md)). Run `uv sync` once, then:

```bash
uv run adp sources                                        # registered sources
uv run adp run inbox --profile personal --dest raw_dev   # one inbox, local
uv run adp run inbox --profile all --dest raw_dev        # every configured inbox
uv run adp run inbox --profile personal --resources emails --since 2024-01-01
uv run adp runs --last 10                                 # the run ledger
```

In one inbox run, each sender group reads at most `max_messages` emails (2000 by default, in `[sources.inbox]`). A group that backfills does not hold back new mail of the other groups. If the log says "messages left", run again. A normal run continues where the last one stopped. A `since` run does not: it reads the same emails again.

`adp` loads `.env` from the repo root, and never `.env.prod`. It skips `MOTHERDUCK_TOKEN` in `.env` with a warning. A variable that your shell already sets wins. A value in `.env` wins over `.dlt/secrets.toml`, so set each credential in one of them only. If a credential is missing, `adp` prints one line per profile. `--log-level debug` shows dlt's full text.

`--dest` is any `[destination.*]` name in dlt config. It defaults to `raw_dev`. An unknown source or destination exits with a non-zero code. Use `raw_prod` only when a task says so.

## FX rates

The `fx_rates` source loads daily rates to NGN into `raw.fx_rates` ([ADR 0031](../docs/decisions/modelling/0031-fx-rate-source.md)). It needs no key.

- `rates` calls Frankfurter v2 for each currency in `[sources.fx_rates]`. It merges on `(rate_date, base, quote)`. Each run loads the last 7 days again.
- `manual_rates` reads `ingestion/sources/fx_rates/manual_rates.csv`. Add a row there for a missing or wrong API rate. Columns are `rate_date`, `base`, `quote` and `rate`. The table is replaced on every run. dlt creates it only when the CSV has at least one row.

```bash
uv run adp run fx_rates --dest raw_dev                    # first run starts at start_date
uv run adp run fx_rates --dest raw_dev --since 2020-01-01 # start earlier, for a new currency
```

## Receipts

The `receipts` source parses every email in `raw.inbox.emails` again ([ADR 0030](../docs/decisions/ingestion/0030-receipt-schema-and-parse-path.md)). It reads the `inbox` dataset on the run destination, so run `inbox` first.

- `parsed_receipts` gets one row per parsed email, keyed on `(inbox_id, message_id)`. Line items go to `parsed_receipts__line_items`. That table appears only after the first receipt with line items loads.
- `parse_failures` gets one row per email that did not parse, with a reason code.
- Both tables are replaced on every run, so a fixed parser clears its old failures.

The source has no profiles and ignores `--since`. With `raw_dev`, set `DESTINATION__RAW_DEV__CREDENTIALS`, or the run fails.

```bash
uv run adp run receipts --dest raw_dev   # logs "parsed N of M (P%), K failures"
```

Emails with the reason `skipped` are not receipts. They do not count toward M.

## Template report

The template report groups the loaded emails by sender group and HTML template. Use it to pick emails to redact into parser fixtures ([ADR 0008](../docs/decisions/ingestion/0008-parse-receipts-in-python.md)).

```bash
uv run python -m ingestion.templates                         # $DESTINATION__RAW_DEV__CREDENTIALS or data/raw.duckdb
uv run python -m ingestion.templates --db data/raw.duckdb
```

The tool opens the local DuckDB file in read-only mode. It refuses an `md:` path. The report prints no email text, names, addresses or amounts. Each row shows:

- a structure fingerprint: a hash of the tag tree and sorted class names. A run of identical sibling elements counts once, so the number of line items does not split a template. HTML that does not parse gets `unparsed`,
- the message count, the first and last month, and the most common HTML size bucket,
- the most common subject shape: allowlisted generic words, other words as `*`,
- the allowlisted markers in the visible text (for example `Total`, `₦`, `£`). Words match as whole words,
- one `(inbox_id, uidvalidity, uid)` sample.

An error prints its exception type only, never its message.

Only the maintainer runs the report on real data. Agents never run it against the maintainer's database.

## Export samples

The export tool writes chosen emails as HTML files, so you can redact them into fixtures without a Gmail search. Take the samples from the template report. A sample is `inbox_id:uidvalidity:uid`.

```bash
uv run python -m ingestion.export_samples --db data/raw.duckdb personal:12:52793 secondary:12:2744
```

It writes one `<inbox>_<uidvalidity>_<uid>.html` per sample (the `text_html` column) into `data/redact/`, which git ignores. The folder is fixed. The tool refuses to overwrite a file unless you pass `--force`, and it never writes through a symlink. The tool opens the DuckDB file in read-only mode and refuses an `md:` path. It prints file paths and a count, never email content. An error prints its exception type only. It exits with a non-zero code if a sample is not found.

Only the maintainer runs it on real data. Agents never run it against the maintainer's database.

## Mask samples

The mask tool reads every `.html` file in `data/redact/` and writes a masked copy to `data/masked/`. Git ignores both folders. Agents read only the masked files. The rules are in `ingestion/masking.py`.

```bash
uv run python -m ingestion.mask_samples --db data/raw.duckdb --deny Firstname Lastname
```

A masked file is a draft, not a fixture. Fixtures stay hand-redacted and human-approved ([ADR 0005](../docs/decisions/platform/0005-defer-synthetic-dataset.md)). Before you commit a masked file as a fixture:

1. Read the whole file.
2. Hand-redact any personal data that the tool kept.
3. Commit it only when you approve it.

The tool keeps a word only if all these are true:

- the word has letters only,
- it is in at least 5% of the emails of that sender group in `raw.inbox.emails`, and in at least 3 of them,
- it is not a `--deny` word, does not hold one, and is not a piece of one. The tool compares without case, accents or compatibility forms, so `Jose` matches `José`, `Strasse` matches `Straße` and `Ilkay` matches `İlkay`.

The tool removes soft hyphens and zero-width characters and normalises text to NFC first, so a split name still matches `--deny`.

Every other word keeps its shape only. Letters become `x` or `X` and digits become `9`, so `₦12,345.50` becomes `₦99,999.99`. Email addresses, phone numbers, URLs and runs of 5 or more digits are always masked, also inside attributes.

- A tag or attribute name that is not on the HTML, SVG and Outlook allowlist in `ingestion/html_names.py` is removed. The tag text stays, masked.
- Every attribute value gets the word rule, `style` and `width` included. Frequent CSS words stay, and digits become `9`.
- In `style`, the contents of `url(...)` and of quoted strings are always masked.
- In `class`, a class name stays only if it is in 5% of the group's emails and holds no `--deny` word.

A word that is in many emails stays, even if it is personal. Pass `--deny` for your own name and for your home and work street names.

The tool opens the DuckDB file in read-only mode and refuses an `md:` path. It refuses to overwrite a file unless you pass `--force`, and it never writes through a symlink. It prints file paths and counts, never email content. A file whose name is not an exported sample in the database is skipped, and the tool exits with a non-zero code.

Only the maintainer runs it on real data. Agents never run it against the maintainer's database.

## Where to start

Read section 4 of [the plan](../docs/00-plan.md#4-ingestion-getting-the-emails-out). Then read the `dlt-pipelines` skill in `.claude/skills/dlt-pipelines/`.
