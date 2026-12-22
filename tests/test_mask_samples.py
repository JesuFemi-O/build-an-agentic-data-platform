"""Tests for the sample masker. Every test uses a temporary DuckDB file.

The data here is synthetic. The sentinel values are invented, not real people.
"""

from pathlib import Path

import duckdb
import pytest

from ingestion import mask_samples

OWNER = "Zebulonia Quarrington"
COURIER = "Thaddeusine"
STREET = "77 Sentinelpath Crescent"
EMAIL = "zeb.quarrington@sentinelmail.example"
PHONE = "+234 803 555 0142"
CARD = "4917"
ORDER_ID = "QX7Z9KPLMR"
TRACKING = "https://track.example.com/o/QX7Z9KPLMR?u=zebulonia&t=88123456"
AMOUNT = "₦12,345.50"

# A template line that every email of the group shares, card digits included.
TEMPLATE = (
    '<p class="note" style="color:#333;width:600px">Thanks for your order. '
    f"Paid with card ending {CARD}. Track it at {TRACKING}</p>"
)
LEAKY = f"""<!DOCTYPE html><html><head><title>Your order {ORDER_ID}</title>
<style>.note {{ color: #333; }}</style></head>
<body class="receipt" style="background:url(https://px.example.com/zebulonia.gif)">
<!-- order {ORDER_ID} for {OWNER} -->
<table class="items" width="600" align="center"><tr>
<td colspan="2">Hi {OWNER}, your courier {COURIER} is on the way.</td></tr>
<tr><td title="{STREET}">Deliver to {STREET}</td></tr>
<tr><td>Phone {PHONE}</td><td>Email {EMAIL}</td></tr>
<tr><td>Order {ORDER_ID}</td><td>Total {AMOUNT}</td></tr></table>
<a href="mailto:{EMAIL}">Contact</a> <a href="tel:{PHONE.replace(" ", "")}">Call</a>
<a href="https://glovo.example.com/u/{COURIER}">Rate {COURIER}</a>
<img src="https://cdn.example.com/{OWNER.split()[0]}.png" alt="{OWNER}">
{TEMPLATE}</body></html>"""
SENTINELS = (
    OWNER,
    *OWNER.split(),
    COURIER,
    STREET,
    "Sentinelpath",
    EMAIL,
    "sentinelmail",
    PHONE,
    "8035550142",
    "0142",
    CARD,
    ORDER_ID,
    TRACKING,
    "track.example",
    "88123456",
    "12,345.50",
    "345",
)
GREETING = "<p>Hi {}, your order is on the way. Total ₦100.</p>"


def filler(count: int, extra: str = "") -> list[str]:
    """Return `count` template emails of the group, with an owner greeting."""
    return [
        f"<html><body>{GREETING.format(OWNER)}{extra}{TEMPLATE}</body></html>"
        for _ in range(count)
    ]


def make_db(path: Path, groups: dict[str, list[str]]) -> str:
    """Create `inbox.emails`. The first email of each group is the sample."""
    with duckdb.connect(str(path)) as con:
        con.execute("create schema inbox")
        con.execute(
            "create table inbox.emails (sender_group text, inbox_id text, "
            "uidvalidity bigint, uid bigint, text_html text)"
        )
        rows = [
            (group, "personal", 12, 1000 * g + i, html)
            for g, (group, htmls) in enumerate(groups.items())
            for i, html in enumerate(htmls)
        ]
        con.executemany("insert into inbox.emails values (?, ?, ?, ?, ?)", rows)
    return str(path)


@pytest.fixture
def dirs(tmp_path, monkeypatch):
    """Move the fixed folders into the test folder. Return them."""
    src, out = tmp_path / "redact", tmp_path / "masked"
    src.mkdir()
    monkeypatch.setattr(mask_samples, "IN_DIR", src)
    monkeypatch.setattr(mask_samples, "OUT_DIR", out)
    return src, out


def export(src: Path, name: str, html: str) -> None:
    (src / name).write_text(html, encoding="utf-8")


def run(db: str, *flags: str) -> int:
    return mask_samples.main(["--db", db, *flags])


def leaky_db(tmp_path: Path, src: Path, count: int = 40) -> str:
    """A glovo group of `count` emails. The leaky email is the sample."""
    db = make_db(tmp_path / "raw.duckdb", {"glovo": [LEAKY, *filler(count - 1)]})
    export(src, "personal_12_0.html", LEAKY)
    return db


def masked(out: Path, name: str = "personal_12_0.html") -> str:
    return (out / name).read_text(encoding="utf-8")


def test_shape_keeps_symbols_and_separators():
    assert mask_samples.shape("₦12,345.50") == "₦99,999.99"
    assert mask_samples.shape("Zeb-Q 7a") == "Xxx-X 9x"


def test_no_sentinel_survives(tmp_path, dirs):
    src, out = dirs
    db = leaky_db(tmp_path, src)
    assert run(db, "--deny", OWNER) == 0
    text = masked(out)
    lowered = text.lower()
    for sentinel in SENTINELS:
        assert sentinel.lower() not in lowered, sentinel
    assert "₦99,999.99" in text


def test_template_words_and_layout_stay(tmp_path, dirs):
    src, out = dirs
    db = leaky_db(tmp_path, src)
    assert run(db, "--deny", OWNER) == 0
    text = masked(out)
    for kept in ("Thanks for your order", "Total", "Paid with card ending"):
        assert kept in text
    # bs4 writes attributes in sorted order.
    assert '<table align="center" class="items" width="600">' in text
    assert 'colspan="2"' in text
    assert 'style="color:#333;width:600px"' in text
    assert text.startswith("<!DOCTYPE ")


def test_frequent_owner_name_needs_deny(tmp_path, dirs):
    src, out = dirs
    db = leaky_db(tmp_path, src)
    assert run(db) == 0
    assert OWNER.split()[0] in masked(out)
    assert run(db, "--force", "--deny", "zebulonia", "QUARRINGTON") == 0
    assert "zebulonia" not in masked(out).lower()
    assert "quarrington" not in masked(out).lower()


def test_word_needs_five_percent_of_the_group(tmp_path, dirs):
    src, out = dirs
    common = '<p class="c">Bonusword</p>'
    rare = '<p class="r">Rareword</p>'
    htmls = filler(5, common) + filler(4, rare) + filler(91)
    db = make_db(tmp_path / "raw.duckdb", {"glovo": htmls})
    export(src, "personal_12_0.html", common + rare)
    assert run(db) == 0
    text = masked(out)
    assert "Bonusword" in text
    assert "Rareword" not in text
    assert "Xxxxxxx" in text


def test_small_group_keeps_no_word(tmp_path, dirs):
    src, out = dirs
    db = make_db(tmp_path / "raw.duckdb", {"uber": filler(2)})
    export(src, "personal_12_0.html", filler(1)[0])
    assert run(db) == 0
    assert "order" not in masked(out)
    assert "xxxxx" in masked(out)


def test_groups_do_not_share_words(tmp_path, dirs):
    src, out = dirs
    groups = {"glovo": filler(40, "<p>Glovoonly</p>"), "uber": filler(40)}
    db = make_db(tmp_path / "raw.duckdb", groups)
    export(src, "personal_12_0.html", "<p>Glovoonly</p>")
    export(src, "personal_12_1000.html", "<p>Glovoonly</p>")
    assert run(db) == 0
    assert "Glovoonly" in masked(out, "personal_12_0.html")
    assert "Glovoonly" not in masked(out, "personal_12_1000.html")


@pytest.mark.parametrize(
    "text",
    [
        "https://www.example.com/order/status",
        "www.example.com/order",
        "order@example.com",
        "+234 803 555 0142",
        "12345678",
    ],
)
def test_always_masked_even_when_frequent(tmp_path, dirs, text):
    src, out = dirs
    db = make_db(tmp_path / "raw.duckdb", {"glovo": filler(40, f"<p>{text}</p>")})
    export(src, "personal_12_0.html", f'<p title="{text}">{text}</p>')
    assert run(db) == 0
    result = masked(out)
    assert text not in result
    assert mask_samples.shape(text) in result


def test_words_with_digits_are_never_kept():
    keep = mask_samples.keep_words(filler(40, "<p>ab12 4917</p>"), frozenset())
    assert "ab12" not in keep
    assert "4917" not in keep
    assert {"thanks", "order", "card"} <= keep


def test_stdout_and_stderr_hold_no_email_text(tmp_path, dirs, capsys):
    src, out = dirs
    db = leaky_db(tmp_path, src)
    export(src, "notes.html", LEAKY)
    run(db, "--deny", OWNER)
    seen = capsys.readouterr()
    for text in (seen.out, seen.err):
        for sentinel in SENTINELS:
            assert sentinel not in text
        assert "Thanks" not in text


def test_unknown_file_is_skipped_and_exits_nonzero(tmp_path, dirs, capsys):
    src, out = dirs
    db = leaky_db(tmp_path, src)
    export(src, "notes.html", LEAKY)
    export(src, "personal_12_999.html", LEAKY)
    assert run(db) == 1
    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == str(out / "personal_12_0.html")
    assert lines[-1] == "masked 1 files, 2 skipped"
    assert sorted(p.name for p in out.iterdir()) == ["personal_12_0.html"]


def test_no_input_files_is_an_error(tmp_path, dirs, capsys):
    db = make_db(tmp_path / "raw.duckdb", {"glovo": filler(1)})
    assert run(db) == 1
    assert "no .html files" in capsys.readouterr().err


def test_refuses_motherduck_path(tmp_path, dirs, capsys):
    src, out = dirs
    export(src, "personal_12_0.html", LEAKY)
    assert run("md:raw_prod") == 1
    assert "MotherDuck" in capsys.readouterr().err
    assert not out.exists()


def test_database_is_read_only(tmp_path, dirs):
    src, _ = dirs
    db = leaky_db(tmp_path, src)
    run(db)
    with duckdb.connect(db, read_only=True) as con:
        assert con.execute("select count(*) from inbox.emails").fetchone() == (40,)


def test_error_prints_type_only(tmp_path, dirs, capsys):
    src, _ = dirs
    export(src, "personal_12_0.html", LEAKY)
    bad = tmp_path / "empty.duckdb"
    duckdb.connect(str(bad)).close()
    assert run(str(bad)) == 1
    assert capsys.readouterr().err.startswith("error: CatalogException masking")


def test_refuses_to_overwrite_without_force(tmp_path, dirs, capsys):
    src, out = dirs
    db = leaky_db(tmp_path, src)
    out.mkdir()
    (out / "personal_12_0.html").write_text("reviewed", encoding="utf-8")
    assert run(db) == 1
    assert "--force" in capsys.readouterr().err
    assert masked(out) == "reviewed"
    assert run(db, "--force") == 0
    assert masked(out) != "reviewed"


@pytest.mark.parametrize("force", [False, True])
def test_refuses_to_write_through_a_symlink(tmp_path, dirs, capsys, force):
    src, out = dirs
    db = leaky_db(tmp_path, src)
    out.mkdir()
    target = tmp_path / "elsewhere.txt"
    target.write_text("keep", encoding="utf-8")
    (out / "personal_12_0.html").symlink_to(target)
    assert run(db, *(["--force"] if force else [])) == 1
    assert "symlink" in capsys.readouterr().err
    assert target.read_text(encoding="utf-8") == "keep"


def test_refuses_a_symlinked_output_folder(tmp_path, dirs, capsys):
    src, out = dirs
    db = leaky_db(tmp_path, src)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    out.symlink_to(elsewhere)
    assert run(db, "--force") == 1
    assert "symlink" in capsys.readouterr().err
    assert list(elsewhere.iterdir()) == []
