# Tests

## What lives here

Automated tests for the Python code, run with pytest. dbt tests live in `transform/`.

## How it is organised

- `test_*.py`: unit tests. Each parser has a fixture test for every template version.
- `fixtures/`: sample receipt emails. Each fixture is hand-redacted. It holds no real name, address, phone number or other personal data.
- Add a new fixture only after you remove all personal data by hand.
- A test never reads a real inbox and never touches prod.

Run the tests with `uv run pytest`.

## Where to start

Read the parser rules in [`AGENTS.md`](../AGENTS.md). Then read [ADR 0008](../docs/decisions/ingestion/0008-parse-receipts-in-python.md).
