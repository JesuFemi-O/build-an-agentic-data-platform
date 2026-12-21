"""Tests for the safe template report. Every test uses a temporary DuckDB file.

The data here is synthetic. The sentinel values are invented, not real people.
"""

from pathlib import Path

import duckdb
import pytest

from ingestion import templates

SENTINEL_NAME = "Zebulonia Quarrington"
SENTINEL_ADDRESS = "77 Sentinelpath Crescent"
SENTINEL_AMOUNT = "98,765.43"
SENTINELS = (
    SENTINEL_NAME,
    "Zebulonia",
    "Quarrington",
    SENTINEL_ADDRESS,
    "Sentinelpath",
    SENTINEL_AMOUNT,
    "98765",
    "765.43",
)

LEAKY_HTML = f"""<html><body class="receipt {SENTINEL_NAME.split()[0]}">
<table class="items"><tr><td>Hi {SENTINEL_NAME}</td></tr>
<tr><td title="{SENTINEL_ADDRESS}">Deliver to {SENTINEL_ADDRESS}</td></tr>
<tr><td>Subtotal</td><td>₦{SENTINEL_AMOUNT}</td></tr>
<tr><td>Total</td><td>₦{SENTINEL_AMOUNT}</td></tr></table>
<img src="https://example.com/{SENTINEL_NAME}.png" alt="{SENTINEL_NAME}"><br>
</body></html>"""
LEAKY_SUBJECT = f"Your Glovo order for {SENTINEL_NAME}, ₦{SENTINEL_AMOUNT}"

PLAIN_HTML = '<html><body><div class="a b"><p>Total £1.00</p></div></body></html>'


def markers(html: str | None) -> frozenset[str]:
    return templates.scan(html)[1]


def make_db(path: Path, rows: list[tuple]) -> str:
    """Create `inbox.emails` with the columns the report reads."""
    with duckdb.connect(str(path)) as con:
        con.execute("create schema inbox")
        con.execute(
            "create table inbox.emails (sender_group text, inbox_id text, "
            "uidvalidity bigint, uid bigint, subject text, date text, "
            "text_html text)"
        )
        if rows:
            insert = "insert into inbox.emails values (?, ?, ?, ?, ?, ?, ?)"
            con.executemany(insert, rows)
    return str(path)


def email(**overrides: object) -> templates.Email:
    values: dict[object, object] = {
        "sender_group": "glovo",
        "inbox_id": "personal",
        "uidvalidity": 11,
        "uid": 1,
        "subject": "Your order",
        "date": "Tue, 02 Jan 2024 10:00:00 +0000",
        "text_html": PLAIN_HTML,
    }
    values.update(overrides)
    return templates.Email(**values)  # type: ignore[arg-type]


def leaky_db(tmp_path: Path) -> str:
    """Return a temporary DuckDB file whose emails hold every sentinel."""
    return make_db(
        tmp_path / "raw.duckdb",
        [
            (
                "glovo",
                "personal",
                11,
                7,
                LEAKY_SUBJECT,
                "Mon, 05 Feb 2024 09:00:00 +0100",
                LEAKY_HTML,
            ),
            ("uber", "personal", 11, 9, SENTINEL_ADDRESS, "not a date", None),
            # A malformed marked section. Some Python 3.12 releases raise here.
            ("uber", "personal", 11, 10, None, None, f"<![ {SENTINEL_NAME}"),
        ],
    )


def assert_no_sentinel(out: str, err: str) -> None:
    for sentinel in SENTINELS:
        assert sentinel.lower() not in out.lower()
        assert sentinel.lower() not in err.lower()


def test_no_sentinel_reaches_the_output(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert templates.main(["--db", leaky_db(tmp_path)]) == 0
    out, err = capsys.readouterr()
    assert_no_sentinel(out, err)
    # The report still says something useful about the leaky email.
    assert "your glovo order for *" in out
    assert "Total,Subtotal,₦" in out
    assert "2024-02" in out
    assert "(personal, 11, 7)" in out


def test_a_parser_error_gives_a_fixed_label(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def broken_feed(self: object, data: str) -> None:
        raise AssertionError(f"expected name token at {SENTINEL_NAME}")

    monkeypatch.setattr(templates._Structure, "feed", broken_feed)
    assert templates.main(["--db", leaky_db(tmp_path)]) == 0
    out, err = capsys.readouterr()
    assert_no_sentinel(out, err)
    assert templates.UNPARSED in out


def test_any_error_prints_only_its_type(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def broken_add(self: object, email: object, found: object) -> None:
        raise ValueError(f"cannot read {SENTINEL_NAME} at {SENTINEL_ADDRESS}")

    monkeypatch.setattr(templates.Template, "add", broken_add)
    assert templates.main(["--db", leaky_db(tmp_path)]) == 1
    out, err = capsys.readouterr()
    assert_no_sentinel(out, err)
    assert "ValueError" in err


def test_refuses_a_motherduck_path(capsys: pytest.CaptureFixture[str]) -> None:
    assert templates.main(["--db", "md:raw"]) == 1
    assert templates.main(["--db", " MotherDuck:raw"]) == 1
    assert "refusing a MotherDuck path" in capsys.readouterr().err


def test_default_path_comes_from_the_dev_destination(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    db = make_db(tmp_path / "raw.duckdb", [])
    monkeypatch.setenv(templates.DB_ENV, db)
    assert templates.main([]) == 0
    assert capsys.readouterr().out.strip() == "\t".join(templates.COLUMNS)


def test_opens_the_file_read_only(tmp_path: Path) -> None:
    db = make_db(tmp_path / "raw.duckdb", [])
    before = Path(db).read_bytes()
    with duckdb.connect(db, read_only=True) as other:
        # A second read-only reader can open the file while the report reads it.
        assert list(templates.read_emails(db)) == []
        other.execute("select 1")
    assert Path(db).read_bytes() == before


def test_a_database_error_prints_no_message_text(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = tmp_path / "empty.duckdb"
    duckdb.connect(str(db)).close()
    assert templates.main(["--db", str(db)]) == 1
    err = capsys.readouterr().err
    assert "CatalogException" in err
    assert "inbox" not in err.replace(str(db), "")


def test_fingerprint_ignores_text_and_attributes_other_than_class() -> None:
    a = '<div class="x y"><a href="https://a.example">Alpha</a></div>'
    b = '<div class="y x"><a href="https://b.example" title="t">Beta gamma</a></div>'
    assert templates.fingerprint(a) == templates.fingerprint(b)


def test_fingerprint_changes_with_structure() -> None:
    base = templates.fingerprint('<div class="x"><p>a</p></div>')
    assert templates.fingerprint('<div class="z"><p>a</p></div>') != base
    assert templates.fingerprint('<div class="x"></div><p>a</p>') != base
    assert templates.fingerprint('<div class="x"><span>a</span></div>') != base


def test_fingerprint_of_missing_html() -> None:
    assert templates.fingerprint(None) == templates.NO_HTML
    assert templates.fingerprint("") == templates.NO_HTML


def test_repeated_identical_siblings_give_one_fingerprint() -> None:
    row = "<tr><td>item</td><td>1</td></tr>"
    tip = '<tr class="tip"><td>Tip</td></tr>'
    two = templates.fingerprint(f"<table>{row * 2}{tip}</table>")
    assert templates.fingerprint(f"<table>{row * 3}{tip}</table>") == two
    assert templates.fingerprint(f"<table>{row}{tip}</table>") == two
    assert templates.fingerprint(f"<table>{row}{tip}{row}</table>") != two


def test_void_and_stray_tags_keep_the_depth_stable() -> None:
    clean = templates.fingerprint("<div><br><p>a</p></div>")
    assert templates.fingerprint("<div><br/><p>a</p></span></div>") == clean


@pytest.mark.parametrize(
    ("subject", "shape"),
    [
        ("Your Uber Eats order with Acme Grill", "your uber eats order with *"),
        ("Thanks for ordering, Some Person!", "thanks for ordering *"),
        ("Receipt 12345 ₦5,000", "receipt *"),
        ("", "-"),
        (None, "-"),
    ],
)
def test_subject_shape(subject: str | None, shape: str) -> None:
    assert templates.subject_shape(subject) == shape


@pytest.mark.parametrize(
    ("header", "expected"),
    [
        ("Tue, 02 Jan 2024 10:00:00 +0000", "2024-01"),
        ("garbage", None),
        (None, None),
    ],
)
def test_month(header: str | None, expected: str | None) -> None:
    assert templates.month(header) == expected


@pytest.mark.parametrize(
    ("size", "bucket"),
    [(10, "<10KB"), (20_000, "10-50KB"), (60_000, "50-100KB"), (200_000, ">=100KB")],
)
def test_size_bucket(size: int, bucket: str) -> None:
    assert templates.size_bucket("x" * size) == bucket


def test_markers_are_allowlisted_names_only() -> None:
    assert markers("<p>Subtotal ₦5 Total</p>") == {"Total", "Subtotal", "₦"}
    assert markers(None) == set()


def test_markers_match_whole_words_in_text_nodes_only() -> None:
    html = (
        "<html><head><style>.Total { color: red }</style></head>"
        '<body class="VAT"><p title="Tip">PRIVATE ToolTip Totals</p></body></html>'
    )
    assert markers(html) == set()
    assert markers("<p>VAT: £2</p><p>Tip</p>") == {"VAT", "£", "Tip"}


def test_report_groups_by_sender_group_and_fingerprint() -> None:
    rows = [
        email(uid=3, date="Fri, 01 Mar 2024 10:00:00 +0000"),
        email(uid=2, date="Tue, 02 Jan 2024 10:00:00 +0000"),
        email(uid=4, text_html="<table><tr><td>x</td></tr></table>"),
        email(sender_group="uber", uid=1),
    ]
    report = templates.build_report(rows)
    cells = [t.cells() for t in report]
    assert [c[0] for c in cells] == ["glovo", "glovo", "uber"]
    first = dict(zip(templates.COLUMNS, cells[0], strict=True))
    assert first["messages"] == "2"
    assert (first["first_month"], first["last_month"]) == ("2024-01", "2024-03")
    assert first["size"] == "<10KB"
    assert first["subject_shape"] == "your order"
    assert first["markers"] == "Total,£"
    assert first["sample"] == "(personal, 11, 2)"
    assert cells[1][2] == "1"
