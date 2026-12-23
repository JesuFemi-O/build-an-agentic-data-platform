# M2: Parsing receipts

Milestone M2 turns raw emails into receipts. M1 loaded Uber and Glovo emails into `raw.inbox.emails`. An email is HTML meant for people. A **receipt** here is a row with a service, a time, an amount, a currency and line items. M2 adds the parsers that read the HTML, and a source that runs them over every loaded email. dbt models in M3 build on these tables.

Before you start, finish [the M1 note](01-pipeline-framework.md). You need emails in your local `raw.duckdb`. You need Python and a little HTML. You do not need to know BeautifulSoup.

The note has five sections:

1. **The receipts source** explains why parsing is a separate source.
2. **The parser contract** shows what a parser returns and how mail is routed.
3. **Safety nets** covers the total check, removed items and the date fallback.
4. **Masking samples** explains how we built parsers without real emails in git.
5. **The journey in numbers** and **Finding a failed email** show the parse rate and how to debug one failure.

## 1. The receipts source

### Why a second source

M1 loads mail. M2 reads it. You could parse each email while you fetch it. We do not, for two reasons ([ADR 0030](decisions/ingestion/0030-receipt-schema-and-parse-path.md)).

- A parser has bugs, and we fix them. A fixed parser must read the mail we loaded last month. If parsing is part of fetching, the only way to replay is to download everything again.
- A fetch step sees only new mail. Old mail never reaches a new parser.

So the `receipts` source reads `inbox.emails` from the database on every run. Replay is one command, and the inbox source does not change.

### What it writes

One run of `uv run adp run receipts --dest raw_dev` writes three tables in the `receipts` dataset:

| Table | One row per |
| --- | --- |
| `parsed_receipts` | email that parsed |
| `parsed_receipts__line_items` | item on a receipt (dlt makes this child table from the `line_items` list) |
| `parse_failures` | email that did not parse |

Both main tables use the `replace` write disposition. M1 explained dispositions: `replace` rewrites the whole table on each run. That is what we want here. If you fix a parser, its old failure rows must disappear. With `merge`, they would stay.

`replace` has a cost. It is not atomic. A failed load can leave a table empty until the next good run. Parsing is cheap to repeat, so we accept this.

### How the source reads emails

The source never names a destination. The factory passes it a **dataset**, which is the `inbox` dataset on the destination of this run. The registry entry has `reads="inbox"` for this. The source selects six columns (`inbox_id`, `message_id`, `sender_group`, `subject`, `date`, `text_html`) and reads them in chunks of 500. It has no profiles and ignores `--since`. Each run parses all emails.

If `inbox.emails` does not exist, the source stops with an error. The error ends with "Run `adp run inbox` first."

## 2. The parser contract

A **parser** is a function that takes an email's HTML and returns a `Receipt`. The rules are in `ingestion/parsers/receipt.py`.

### Pure functions, one per template

A pure function has no network, no database and no side effects. The same HTML always gives the same answer. Tests are then easy: give it HTML, check the result.

A **template** is a layout that a sender uses. Uber and Glovo change their layouts over time. So we write one parser per template version, for example `parse_receipt_2023` and `parse_delivered_2024` for Glovo. Each one has a `parser_version` string that goes into the row. Later you can ask which parser read which receipt.

### Three outcomes

A parser has exactly three ways to finish:

```python
return Receipt(...)  # I read this email
return None  # this is another template, ask the next parser
raise ParseError("no_total")  # right template, but a field is missing
```

`None` means "not mine". `ParseError(reason)` means "mine, but broken". The one exception is the reason `skipped`: it means "this is not a receipt". The reason is a short code, such as `no_total`. It never holds email text, so a failure row is safe to read and share.

A parser that raises any other exception is a bug. The router catches it, logs the parser name and the exception type, and records the reason `error`. One bad parser never stops the run.

### Routing by sender group

M1 gave every email a `sender_group`, such as `uber` or `glovo`. The router in `ingestion/parsers/routing.py` keeps one ordered list of parsers per group:

```python
ROUTES = {"uber": uber.PARSERS, "glovo": glovo.PARSERS}
```

`parse_email` tries the parsers of the group in order. The first one that returns a `Receipt` wins. If one raises `ParseError`, the router stops and records that reason. If every parser returns `None`, the reason is `no_parser`. Mail in the `unmatched` group gets `skipped` at once, and mail with no HTML gets `no_html`.

The router never drops a row. Each email becomes a receipt row or a failure row. The router adds the key `(inbox_id, message_id)`, so a parser never handles it.

### Skipped mail and the subject filter

Not every email is a receipt. Glovo also sends promos. The reason `skipped` marks mail that is not a receipt. It has three sources: the `unmatched` group, the subject filter below, and parsers that raise `ParseError("skipped")` when they know the mail is not a receipt. Three parsers do this: `glovo.parse_cancelled` (a cancelled or refunded order), `glovo.skip_non_receipt` (Glovo mail with no total and no amount) and `uber.parse_other` (Uber mail with no `Total` label). Skipped mail goes to `parse_failures` so nothing vanishes, but it does not count against the parse rate.

For Glovo, the router uses a second filter, the subject. `RECEIPT_SUBJECTS` in `glovo.py` lists patterns such as `receipt`, `refund` and `cancel`. The rule has an order:

1. The parsers run first. If one parses the email, it is a receipt, whatever the subject says.
2. If no parser claims it (`no_parser`) and the subject matches none of the patterns, the reason becomes `skipped`.
3. A blank subject keeps `no_parser`. Uber has no subject filter.

Parsers run first so that a subject filter can never hide a real receipt. It only changes the label of mail that was going to fail anyway.

## 3. Safety nets

### The total check

A parser can read a page wrong and still return numbers. We need a check that catches this. Every receipt shows a total, and the lines on the page should add up to it:

```text
items + fees = total
```

The Glovo parser does this check. It reads the line items, then every fee row before the total (delivery, service and so on). If the sums differ, it raises `ParseError("total_mismatch")`. A receipt with wrong numbers becomes a visible failure instead of a bad row.

Some Glovo layouts show a **Products** subtotal. When it exists, the check uses the subtotal plus fees. That is the number the page itself printed, so it is a stronger reference than our own sum of lines. Every Glovo receipt gets a column `line_items_match`:

- `True`: the lines plus the fees equal the total.
- `False`: a subtotal exists and the subtotal check passed, but the lines we read do not add up. Keep the receipt and let dbt flag it.
- `None`: the parser does not run this check. This is the case for every Uber receipt.

Without a subtotal, the check uses the line totals. It either passes, so the value is `True`, or it raises `total_mismatch`.

### Removed and discounted items

Two details made the check fail on real mail.

- **Removed items.** When a shop does not have an item, the email shows it struck through. The customer was not charged. The parser leaves it out. If it stayed, the lines would not add up.
- **Discounted items.** A discounted line shows the price paid and the original price next to it. The parser reads only the price paid.

Both rules live in `ingestion/parsers/glovo_rows.py`.

### The date fallback

Some layouts have no order date in the HTML. Then `ordered_at` would be missing. The router reads the email `Date` header and passes it as `sent_at` to any parser that has a `sent_at` parameter. The parser uses it only when the HTML has no date.

The receipt records where the time came from, in `ordered_at_source`: `body` or `email_header`. The header is the send time, which can be a little later than the order. A column lets dbt flag these rows. We never hide a guess.

## 4. Masking samples

To write a parser, you must see real HTML. Real HTML has names, addresses and phone numbers. AGENTS.md forbids them in git, chat and docs.

The first plan was to redact each sample by hand. That is slow, and a human can miss a name. So we deferred hand redaction and built a **masking** tool, `ingestion/mask_samples.py`, with the rules in `ingestion/masking.py`.

How it works:

1. `export_samples` writes chosen emails as HTML files into `data/redact/`.
2. The masker finds the **template words** of the sender group: words made of letters only. A word must appear in at least 5% of the group's emails, and in at least three emails. Labels such as `Total` are template words. A name is not.
3. Every other word keeps only its shape. URLs, email addresses, phone numbers and long digit runs are always masked.
4. The result goes to `data/masked/`. Git ignores both folders.

The tool prints file paths and counts, never content. A masked file is a draft. A human still reviews it before it becomes a fixture in `tests/`.

Run it:

```bash
uv run python -m ingestion.mask_samples
```

## 5. The journey in numbers

Run the source:

```bash
DESTINATION__RAW_DEV__CREDENTIALS=data/raw.duckdb uv run adp run receipts --dest raw_dev
```

When the extract ends, it logs one summary line. This is from a real run on the author's own mailbox:

```text
[receipts] parsed 471 of 472 (99.8%), 1 failures (skipped=613, unknown_layout=1)
```

Read it like this: 472 emails count toward the rate, 471 parsed, and one failed with the reason `unknown_layout`. A further 613 emails were `skipped`. The target in ADR 0030 is 95%.

The rate moved in three steps:

| Step | Parsed | Rate |
| --- | --- | --- |
| First real run | 419 of 557 | 75.2% |
| After the subject filter and template fixes | 467 of 472 | 98.9% |
| After the removed-item fix, the subtotal check and the date fallback | 471 of 472 | 99.8% |

The count dropped from 557 to 472. The subject filter did that. It moved promos from `no_parser` to `skipped`, and `skipped` is outside the rate. The mail was never a receipt, so counting it as a failure would give a false picture. The 613 skipped rows are still in `parse_failures` for anyone who wants to look.

The last failure is an Uber cancellation fee. It has a `Total` label but it is not a trip receipt. The Uber fallback parser fails mail with a `Total` and no known layout as `unknown_layout`, so a new Uber receipt layout is never hidden. This one is a real exception. We left it as a failure on purpose.

## Finding a failed email

A failure row holds the key and a reason, but no email text. To read the email, join to `inbox.emails` and search Gmail. This query lists the failures by reason. It needs no email text:

```sql
select reason, count(*) as n
from receipts.parse_failures
where reason <> 'skipped'
group by reason;
```

Now get the message ID of one failure:

```sql
select f.message_id, e.date
from receipts.parse_failures f
join inbox.emails e
  on e.inbox_id = f.inbox_id and e.message_id = f.message_id
where f.reason = 'unknown_layout';
```

Paste the ID into the Gmail search box with the `rfc822msgid:` operator. The stored ID is lowercase and has no angle brackets. Gmail search is usually not case-sensitive, but try it and see. Use a fake ID like this one as the shape:

```text
rfc822msgid:abc123@example.com
```

An email with no Message-ID header gets an ID that starts with `sha256:`, followed by a hash. Gmail cannot find that ID. For those emails, search by the `date` column from the query instead, for example `after:2026/01/01 before:2026/01/03`.

Gmail shows the email. Do not paste its content into an issue or a PR. Describe the layout in words, then build a masked sample as in section 4.

## What you learned

- Parsing is a separate source, so a fixed parser can replay every loaded email with one command and no download.
- A parser is a pure function with three outcomes: a `Receipt`, `None` for another template, or `ParseError(reason)`.
- The total check turns a misread page into a visible failure. `ordered_at_source` and `line_items_match` record every guess.
- `skipped` mail is not a receipt, so it is outside the parse rate.
- A masking tool lets us write parsers from real HTML without real personal data in git.

## Try it yourself

1. Run `uv run adp run receipts --dest raw_dev` twice. Check that the counts in the summary line stay the same.
2. Query `receipts.parsed_receipts` and count rows by `ordered_at_source`. How many receipts use the email header date?
3. Pick one failure that is not `skipped`. Find it in Gmail with `rfc822msgid:`. Write one sentence about why it failed, with no email text in it.
