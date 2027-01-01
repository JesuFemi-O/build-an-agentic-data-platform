"""Guard tests for the MCP servers that read data (ADR 0011, ADR 0033, ADR 0034).

`motherduck-reader` starts through `scripts/mcp-reader.sh`. The tests run the
launcher with fake token files and a fake server, never with a real token.
`duckdb-dev` reads the dev marts too, and must not write any file.
"""

import json
import os
import subprocess
from pathlib import Path

import duckdb
import pytest

ROOT = Path(__file__).resolve().parent.parent
LAUNCHER = ROOT / "scripts" / "mcp-reader.sh"
FAKE_READER = "md_fake_reader_token"
FAKE_WRITER = "md_fake_write_token"

# The fake server prints its arguments, checks the token and prints the names
# of its variables. It never prints a value.
FAKE_SERVER = f"""#!/bin/sh
echo "args: $*"
[ "${{motherduck_token:-}}" = "{FAKE_READER}" ] && echo token-ok
env | sed -n 's/^\\([A-Za-z_][A-Za-z0-9_]*\\)=.*/name: \\1/p'
"""
# The launcher passes these and LC_*. The fake server's own shell adds SHELL_NAMES.
SERVER_NAMES = {"HOME", "PATH", "TMPDIR", "USER", "LOGNAME", "LANG", "motherduck_token"}
SHELL_NAMES = {"PWD", "SHLVL", "_"}


def _servers() -> dict:
    return json.loads((ROOT / ".mcp.json").read_text())["mcpServers"]


@pytest.fixture
def launch(tmp_path: Path):
    server = tmp_path / "fake-server.sh"
    server.write_text(FAKE_SERVER)
    server.chmod(0o755)

    def run(env_file: Path, **extra: str) -> subprocess.CompletedProcess:
        env = {
            k: v
            for k, v in os.environ.items()
            if k.upper() not in {"MOTHERDUCK_TOKEN", "MOTHERDUCK_READ_SCALING_TOKEN"}
        }
        env |= {"ADP_READER_SERVER": str(server), "ADP_READER_ENV": str(env_file)}
        env |= extra
        return subprocess.run(
            [str(LAUNCHER)], env=env, capture_output=True, text=True, check=False
        )

    return run


def _env_file(tmp_path: Path, name: str, text: str) -> Path:
    path = tmp_path / name
    path.write_text(text)
    return path


def _assert_no_token(result: subprocess.CompletedProcess) -> None:
    for token in (FAKE_READER, FAKE_WRITER):
        assert token not in result.stdout + result.stderr


def _lines(result: subprocess.CompletedProcess) -> list[str]:
    return [line for line in result.stdout.splitlines() if not line.startswith("name:")]


def _names(result: subprocess.CompletedProcess) -> set[str]:
    return {
        line.removeprefix("name: ")
        for line in result.stdout.splitlines()
        if line.startswith("name:")
    }


def test_launcher_loads_the_reader_file(launch, tmp_path: Path) -> None:
    reader = _env_file(
        tmp_path, "reader.env", f"MOTHERDUCK_READ_SCALING_TOKEN={FAKE_READER}\n"
    )
    result = launch(reader)
    assert result.returncode == 0, result.stderr
    assert _lines(result) == [
        "args: --db-path md: --motherduck-saas-mode --read-write",
        "token-ok",
    ]
    _assert_no_token(result)


def test_launcher_prefers_the_environment(launch, tmp_path: Path) -> None:
    result = launch(tmp_path / "missing.env", MOTHERDUCK_READ_SCALING_TOKEN=FAKE_READER)
    assert result.returncode == 0, result.stderr
    assert "token-ok" in result.stdout
    assert "MOTHERDUCK_READ_SCALING_TOKEN" not in _names(result)
    _assert_no_token(result)


def test_launcher_gives_the_server_a_clean_environment(launch, tmp_path: Path) -> None:
    """The server reads MCP_* flags, such as MCP_INIT_SQL, from the shell."""
    shell = {
        "MCP_READ_WRITE": "true",
        "MCP_ALLOW_SWITCH_DATABASES": "true",
        "MCP_INIT_SQL": "select 1",
        "SOME_OTHER_SECRET": "fake",
    }
    result = launch(
        tmp_path / "missing.env", MOTHERDUCK_READ_SCALING_TOKEN=FAKE_READER, **shell
    )
    assert result.returncode == 0, result.stderr
    names = _names(result)
    assert "motherduck_token" in names
    extra = {n for n in names - SERVER_NAMES - SHELL_NAMES if not n.startswith("LC_")}
    assert extra == set()


@pytest.mark.parametrize("name", ["MOTHERDUCK_TOKEN", "motherduck_token"])
def test_launcher_refuses_the_write_token_in_env(
    launch, tmp_path: Path, name: str
) -> None:
    reader = _env_file(
        tmp_path, "reader.env", f"MOTHERDUCK_READ_SCALING_TOKEN={FAKE_READER}\n"
    )
    result = launch(reader, **{name: FAKE_WRITER})
    assert result.returncode != 0
    assert "args:" not in result.stdout
    _assert_no_token(result)


@pytest.mark.parametrize("name", ["MOTHERDUCK_TOKEN", "motherduck_token"])
def test_launcher_refuses_a_file_with_the_write_token(
    launch, tmp_path: Path, name: str
) -> None:
    text = f"{name}={FAKE_WRITER}\nMOTHERDUCK_READ_SCALING_TOKEN={FAKE_READER}\n"
    result = launch(_env_file(tmp_path, "reader.env", text))
    assert result.returncode != 0
    assert "args:" not in result.stdout
    _assert_no_token(result)


@pytest.mark.parametrize("name", ["prod.env", ".env.prod", "Prod.env", "PROD.ENV"])
def test_launcher_refuses_prod_files(launch, tmp_path: Path, name: str) -> None:
    prod = _env_file(tmp_path, name, f"MOTHERDUCK_READ_SCALING_TOKEN={FAKE_READER}\n")
    link = tmp_path / "reader.env"
    link.symlink_to(prod)
    for path in (prod, link):
        result = launch(path)
        assert result.returncode != 0, path
        assert "args:" not in result.stdout
        _assert_no_token(result)


def test_launcher_fails_without_a_token(launch, tmp_path: Path) -> None:
    result = launch(tmp_path / "missing.env")
    assert result.returncode != 0
    assert "MOTHERDUCK_READ_SCALING_TOKEN" in result.stderr
    assert "args:" not in result.stdout


def test_launcher_pins_a_saas_mode_server() -> None:
    """The free plan has no read scaling, so the reader runs read/write (#176).

    Grants keep svc_reader to marts_share. SaaS mode keeps it off local files.
    """
    text = LAUNCHER.read_text()
    assert "uvx mcp-server-motherduck@1.1.1" in text
    line = "exec $SERVER --db-path md: --motherduck-saas-mode --read-write\n"
    assert line in text
    assert os.access(LAUNCHER, os.X_OK)


def test_reader_server_gets_no_token_from_mcp_json() -> None:
    reader = _servers()["motherduck-reader"]
    assert reader == {"command": "${PWD}/scripts/mcp-reader.sh"}
    text = (ROOT / ".mcp.json").read_text()
    for word in ("MOTHERDUCK_TOKEN", "prod.env", ".env.prod", "--read-write"):
        assert word not in text


def test_duckdb_dev_stays_read_only() -> None:
    args = _servers()["duckdb-dev"]["args"]
    assert "--read-write" not in args


def test_duckdb_dev_sets_the_mcp_flags_off() -> None:
    """The server reads MCP_* flags from the shell. The env block wins."""
    assert _servers()["duckdb-dev"]["env"] == {
        "MCP_READ_WRITE": "false",
        "MCP_ALLOW_SWITCH_DATABASES": "false",
        "MCP_TRANSPORT": "stdio",
    }


def _dev_init_sql(data_dir: Path) -> str:
    args = _servers()["duckdb-dev"]["args"]
    assert args[:3] == [
        "mcp-server-motherduck@1.1.1",
        "--db-path",
        "${PWD}/data/analytics.duckdb",
    ]
    init = args[args.index("--init-sql") + 1]
    return init.replace("${PWD}/data", str(data_dir))


def test_duckdb_dev_reads_marts_and_writes_nothing(tmp_path: Path) -> None:
    """Run the init SQL the way the server does: one read-only connection."""
    for name in ("analytics", "marts", "other"):
        with duckdb.connect(str(tmp_path / f"{name}.duckdb")) as con:
            con.execute("create table t as select 1 as x")
    con = duckdb.connect(str(tmp_path / "analytics.duckdb"), read_only=True)
    con.execute(_dev_init_sql(tmp_path))
    assert con.execute("select x from marts.main.t").fetchall() == [(1,)]
    writes = [
        "create table marts.main.y as select 1",
        f"attach '{tmp_path}/other.duckdb' as o (read_only false)",
        f"copy (select 1) to '{tmp_path}/out.csv'",
        "set enable_external_access = true",
    ]
    for sql in writes:
        with pytest.raises(duckdb.Error):
            con.execute(sql)
    con.close()
    assert not (tmp_path / "out.csv").exists()


def test_duckdb_dev_init_sql_runs_on_parallel_connections(tmp_path: Path) -> None:
    """Parallel tool calls open connections that share one DuckDB instance."""
    for name in ("analytics", "marts"):
        with duckdb.connect(str(tmp_path / f"{name}.duckdb")) as con:
            con.execute("create table t as select 1 as x")
    path = str(tmp_path / "analytics.duckdb")
    cons = [duckdb.connect(path, read_only=True) for _ in range(3)]
    for con in cons:
        con.execute(_dev_init_sql(tmp_path))
    for con in cons:
        assert con.execute("select x from marts.main.t").fetchall() == [(1,)]
        con.close()
