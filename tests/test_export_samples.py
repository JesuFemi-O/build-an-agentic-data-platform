"""Tests for the sample export. Every test uses a temporary DuckDB file.

The data here is synthetic. The sentinel values are invented, not real people.
"""

from pathlib import Path

import duckdb
import pytest

from ingestion import export_samples

SENTINEL = "Zebulonia Quarrington"
HTML_A = f"<html><body>Hi {SENTINEL}</body></html>"
HTML_B = "<html><body>Second email</body></html>"


@pytest.fixture(autouse=True)
def restore_out_dir(monkeypatch):
    monkeypatch.setattr(export_samples, "OUT_DIR", export_samples.OUT_DIR)


def make_db(path: Path) -> str:
    with duckdb.connect(str(path)) as con:
        con.execute("create schema inbox")
        con.execute(
            "create table inbox.emails (inbox_id text, uidvalidity bigint, "
            "uid bigint, text_html text)"
        )
        rows = [("personal", 12, 1, HTML_A), ("secondary", 12, 2, HTML_B)]
        con.executemany("insert into inbox.emails values (?, ?, ?, ?)", rows)
    return str(path)


def run(db: str, out: Path, *samples: str, force: bool = False) -> int:
    """Run the tool. The output folder is fixed, so move it into `out`."""
    export_samples.OUT_DIR = out
    flags = ["--force"] if force else []
    return export_samples.main(["--db", db, *flags, *samples])


def test_writes_one_file_per_sample(tmp_path, capsys):
    db, out = make_db(tmp_path / "raw.duckdb"), tmp_path / "redact"
    assert run(db, out, "personal:12:1", "secondary:12:2") == 0
    assert (out / "personal_12_1.html").read_text(encoding="utf-8") == HTML_A
    assert (out / "secondary_12_2.html").read_text(encoding="utf-8") == HTML_B
    lines = capsys.readouterr().out.splitlines()
    assert lines == [
        str(out / "personal_12_1.html"),
        str(out / "secondary_12_2.html"),
        "wrote 2 files, 0 not found",
    ]


def test_stdout_and_stderr_hold_no_email_text(tmp_path, capsys):
    db, out = make_db(tmp_path / "raw.duckdb"), tmp_path / "redact"
    run(db, out, "personal:12:1", "personal:12:99")
    seen = capsys.readouterr()
    for text in (seen.out, seen.err):
        assert SENTINEL not in text
        assert "Second email" not in text


def test_missing_sample_is_counted_and_exits_nonzero(tmp_path, capsys):
    db, out = make_db(tmp_path / "raw.duckdb"), tmp_path / "redact"
    assert run(db, out, "personal:12:1", "personal:12:99") == 1
    assert "wrote 1 files, 1 not found" in capsys.readouterr().out


def test_refuses_motherduck_path(tmp_path, capsys):
    assert run("md:raw_prod", tmp_path / "redact", "personal:12:1") == 1
    assert "MotherDuck" in capsys.readouterr().err
    assert not (tmp_path / "redact").exists()


def test_database_is_read_only(tmp_path):
    db = make_db(tmp_path / "raw.duckdb")
    run(db, tmp_path / "redact", "personal:12:1")
    with duckdb.connect(db, read_only=True) as con:
        assert con.execute("select count(*) from inbox.emails").fetchone() == (2,)


def test_error_prints_type_only(tmp_path, capsys):
    bad = tmp_path / "empty.duckdb"
    duckdb.connect(str(bad)).close()
    assert run(str(bad), tmp_path / "redact", "personal:12:1") == 1
    err = capsys.readouterr().err
    assert err.startswith("error: CatalogException reading")


@pytest.mark.parametrize(
    "text", ["personal", "personal:12", "personal:x:1", "../x:12:1", "a:1:2:3"]
)
def test_bad_sample_is_rejected(tmp_path, capsys, text):
    db = make_db(tmp_path / "raw.duckdb")
    assert run(db, tmp_path / "redact", text) == 1
    assert text not in capsys.readouterr().err


def test_same_uid_with_different_uidvalidity_keeps_both(tmp_path):
    db, out = make_db(tmp_path / "raw.duckdb"), tmp_path / "redact"
    with duckdb.connect(db) as con:
        con.execute("insert into inbox.emails values ('personal', 13, 1, ?)", [HTML_B])
    assert run(db, out, "personal:12:1", "personal:13:1") == 0
    assert (out / "personal_12_1.html").read_text(encoding="utf-8") == HTML_A
    assert (out / "personal_13_1.html").read_text(encoding="utf-8") == HTML_B


def test_refuses_to_overwrite_without_force(tmp_path, capsys):
    db, out = make_db(tmp_path / "raw.duckdb"), tmp_path / "redact"
    out.mkdir()
    (out / "personal_12_1.html").write_text("redacted", encoding="utf-8")
    assert run(db, out, "personal:12:1") == 1
    assert "--force" in capsys.readouterr().err
    assert (out / "personal_12_1.html").read_text(encoding="utf-8") == "redacted"
    assert run(db, out, "personal:12:1", force=True) == 0
    assert (out / "personal_12_1.html").read_text(encoding="utf-8") == HTML_A


@pytest.mark.parametrize("force", [False, True])
def test_refuses_to_write_through_a_symlink(tmp_path, capsys, force):
    db, out = make_db(tmp_path / "raw.duckdb"), tmp_path / "redact"
    out.mkdir()
    target = tmp_path / "elsewhere.txt"
    target.write_text("keep", encoding="utf-8")
    (out / "personal_12_1.html").symlink_to(target)
    assert run(db, out, "personal:12:1", force=force) == 1
    assert "symlink" in capsys.readouterr().err
    assert target.read_text(encoding="utf-8") == "keep"
