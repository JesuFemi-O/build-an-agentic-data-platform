"""Tests for dives/ci.py, the checks that guard the svc_pipeline token in CI."""

import json
from pathlib import Path

import pytest

from dives import ci

FIXTURES = Path(__file__).parent / "fixtures" / "dives"
GOOD = {
    "MARTS_SHARE_URL": "md:_share/marts_share/11111111-2222-3333-4444-555555555555",
    "ADP_OWNER_USER": "fake_owner",
}


def load(name: str) -> list[dict]:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def test_a_marts_dive_passes():
    assert ci.render_errors(load("render_ok.json")) == []


@pytest.mark.parametrize(
    ("fixture", "error"),
    [
        ("render_share.json", "wrapped declares shares"),
        ("render_flight.json", "wrapped declares flights"),
        ("render_other_url.json", f"wrapped.wrapped {ci.NOT_MARTS}"),
        ("render_empty_url.json", f"wrapped.wrapped {ci.NOT_MARTS}"),
    ],
)
def test_anything_but_a_marts_dive_fails(fixture, error):
    assert ci.render_errors(load(fixture)) == [error]


@pytest.mark.parametrize("kind", ci.NOT_DIVES)
def test_every_other_resource_kind_fails(kind):
    package = load("render_ok.json")[0] | {kind: {"x": {}}}
    assert ci.render_errors([package]) == [f"wrapped declares {kind}"]


def test_check_render_exit_code(capsys):
    assert ci.main(["check-render", str(FIXTURES / "render_ok.json")]) == 0
    assert ci.main(["check-render", str(FIXTURES / "render_flight.json")]) == 1
    assert "::error::wrapped declares flights" in capsys.readouterr().out


def test_good_secrets_pass():
    assert ci.secret_errors(GOOD) == []


@pytest.mark.parametrize(
    "url",
    [
        "",
        "md:_share/other_share/abc",
        "md:_share/marts_share/",
        "md:_share/marts_share/abc\nalias: raw",
        "md:_share/marts_share/abc'",
    ],
)
def test_a_bad_share_url_fails(url):
    errors = ci.secret_errors(GOOD | {"MARTS_SHARE_URL": url})
    assert [e.split(" ")[0] for e in errors] == ["MARTS_SHARE_URL"]


BAD_USERS = ["", "  ", "a,b", "a:b", "a'b", 'a"b', "[a]", "{a}", "a\nb"]


@pytest.mark.parametrize("user", BAD_USERS)
def test_a_bad_owner_fails(user):
    errors = ci.secret_errors(GOOD | {"ADP_OWNER_USER": user})
    assert [e.split(" ")[0] for e in errors] == ["ADP_OWNER_USER"]


def test_errors_never_hold_the_values():
    bad = {"MARTS_SHARE_URL": "md:_share/x/secret1", "ADP_OWNER_USER": "secret2,"}
    text = " ".join(ci.secret_errors(bad))
    assert "secret1" not in text
    assert "secret2" not in text


def test_fill_placeholders_writes_both_values(tmp_path, monkeypatch, capsys):
    manifest = tmp_path / "dives" / "wrapped" / "blueprint.yml"
    manifest.parent.mkdir(parents=True)
    manifest.write_text(
        f"url: {ci.SHARE_PLACEHOLDER}\nusers: [{ci.OWNER_PLACEHOLDER}]\n",
        encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)
    for name, value in GOOD.items():
        monkeypatch.setenv(name, value)
    assert ci.main(["fill-placeholders"]) == 0
    assert manifest.read_text(encoding="utf-8") == (
        f"url: {GOOD['MARTS_SHARE_URL']}\nusers: [{GOOD['ADP_OWNER_USER']}]\n"
    )
    out = capsys.readouterr().out
    assert GOOD["MARTS_SHARE_URL"] not in out
    assert GOOD["ADP_OWNER_USER"] not in out


def test_fill_placeholders_stops_on_a_bad_secret(tmp_path, monkeypatch):
    manifest = tmp_path / "dives" / "blueprint.yml"
    manifest.parent.mkdir()
    manifest.write_text(f"url: {ci.SHARE_PLACEHOLDER}\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("MARTS_SHARE_URL", "")
    monkeypatch.setenv("ADP_OWNER_USER", "fake_owner")
    assert ci.main(["fill-placeholders"]) == 1
    assert ci.SHARE_PLACEHOLDER in manifest.read_text(encoding="utf-8")


def test_report_removes_the_values(tmp_path, monkeypatch):
    stdout = tmp_path / "stdout.txt"
    stdout.write_text(
        f"Mounted {GOOD['MARTS_SHARE_URL']} for {GOOD['ADP_OWNER_USER']}",
        encoding="utf-8",
    )
    output = tmp_path / "github_output"
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))
    for name, value in GOOD.items():
        monkeypatch.setenv(name, value)
    assert ci.main(["report", str(stdout)]) == 0
    text = output.read_text(encoding="utf-8")
    assert "Mounted <MARTS_SHARE_URL> for <ADP_OWNER_USER>" in text
    assert GOOD["ADP_OWNER_USER"] not in text


def test_an_unknown_command_is_a_usage_error():
    assert ci.main([]) == 2
    assert ci.main(["deploy"]) == 2
