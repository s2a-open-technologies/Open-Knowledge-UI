"""MCP-Server als Prozess (stdio) im Netz-Worker: Befehlsliste, Umgebung, Rollen, Weg von der App bis zum Prozess."""

import asyncio
import sys
import textwrap

import pytest
from fastapi.testclient import TestClient

from app.agent.toolworker import client as wc
from app.mcp import client
from tool_worker import mcp_stdio
from tool_worker.server import create_app

TOKEN = "t" * 32
ADMIN = {"id": 1, "username": "admin"}

SERVER = textwrap.dedent(
    """
    import os
    from mcp.server.mcpserver import MCPServer

    srv = MCPServer("prozess")

    @srv.tool()
    def add(a: int, b: int) -> str:
        \"\"\"Addiert zwei Zahlen.\"\"\"
        return str(a + b)

    @srv.tool()
    def geheim() -> str:
        \"\"\"Zeigt die Umgebung des Prozesses.\"\"\"
        return "token=" + os.environ.get("MY_TOKEN", "-") + " fremd=" + os.environ.get("TOOL_WORKER_TOKEN", "-")

    @srv.tool()
    def kaputt() -> str:
        \"\"\"Schlaegt fehl.\"\"\"
        raise ValueError("boom")

    srv.run("stdio")
    """
)


@pytest.fixture
def script(tmp_path, monkeypatch):
    path = tmp_path / "server.py"
    path.write_text(SERVER)
    # Nur npx/uvx sind erlaubt; der Test nimmt den Python-Interpreter dazu, damit nichts aus dem Netz geladen wird
    monkeypatch.setattr(mcp_stdio, "COMMANDS", ("npx", "uvx", sys.executable))
    monkeypatch.setenv("TOOL_WORKER_TOKEN", "darf-nicht-ankommen")
    return str(path)


@pytest.fixture
def worker():
    return TestClient(create_app(TOKEN, ".", role="fetch"))


def post(c, payload, token=TOKEN):
    return c.post("/v1/mcp", json=payload, headers={"Authorization": f"Bearer {token}"})


def test_only_the_network_role_serves_mcp(script):
    for role in ("pandas", "sql"):
        c = TestClient(create_app(TOKEN, ".", role=role))
        assert post(c, {"command": "npx"}).status_code == 404


def test_token_is_required(worker):
    assert post(worker, {"command": "npx"}, token="falsch").status_code == 401


@pytest.mark.parametrize(
    "payload",
    [
        {"command": "bash", "args": ["-c", "id"]},
        {"command": "/usr/bin/npx"},
        {"command": "npx", "env": {"PATH": "/tmp"}},
        {"command": "npx", "env": {"LD_PRELOAD": "x"}},
        {"command": "npx", "env": {"a b": "x"}},
        {"command": "npx", "env": {"npm_config_registry": "http://böse"}},
        {"command": "uvx", "env": {"UV_INDEX_URL": "http://böse"}},
        {"command": "npx", "env": {"NODE_OPTIONS": "--require x"}},
        {"command": "npx", "args": ["x"] * 31},
    ],
)
def test_only_npx_and_uvx_with_safe_environment(worker, payload):
    r = post(worker, payload)
    assert r.status_code == 200 and r.json()["ok"] is False


def test_lists_and_calls_tools_of_a_process(worker, script):
    base = {"command": sys.executable, "args": [script]}
    tools = post(worker, base).json()
    assert tools["ok"] and {t["name"] for t in tools["tools"]} == {"add", "geheim", "kaputt"}
    r = post(worker, {**base, "tool": "add", "arguments": {"a": 2, "b": 3}}).json()
    assert r == {"ok": True, "text": "5", "is_error": False}


def test_process_only_sees_the_given_environment(worker, script):
    r = post(worker, {"command": sys.executable, "args": [script], "env": {"MY_TOKEN": "xyz"}, "tool": "geheim"})
    assert r.json()["text"] == "token=xyz fremd=-"


def test_tool_error_is_reported_and_a_broken_process_is_not_leaked(worker, script):
    r = post(worker, {"command": sys.executable, "args": [script], "tool": "kaputt"}).json()
    assert r["ok"] and r["is_error"] is True
    r = post(worker, {"command": sys.executable, "args": ["-c", "raise SystemExit(3)"]}).json()
    assert r["ok"] is False and "Prozess" in r["error"]


def test_a_process_that_hangs_runs_into_the_timeout(worker, script):
    r = post(
        worker,
        {"command": sys.executable, "args": ["-c", "import time; time.sleep(30)"], "limits": {"timeout_s": 1}},
    ).json()
    assert r["ok"] is False and "Zeitüberschreitung" in r["error"]


# ---------- von der App bis zum Prozess ----------


def conn(script, **extra):
    return {
        "id": 7,
        "name": "Prozess",
        "url": "",
        "transport": "stdio",
        "command": sys.executable,
        "args": [script],
        "token_env": "MY_TOKEN",
        "token": None,
        "disabled_tools": [],
        **extra,
    }


@pytest.fixture
def via_worker(worker):
    def transport(method, path, payload, timeout):
        r = worker.request(method, path, json=payload, headers={"Authorization": f"Bearer {TOKEN}"})
        return r.status_code, r.json()

    wc.set_override(wc.ToolWorkerClient("http://x", TOKEN, transport), "fetch")
    yield
    wc.set_override(None, "fetch")


def test_app_lists_and_calls_tools_through_the_worker(db, script, via_worker):
    found = asyncio.run(client.list_tools(conn(script)))
    assert {t["name"] for t in found} == {"add", "geheim", "kaputt"}
    assert asyncio.run(client.call_tool(conn(script), "add", {"a": 1, "b": 2})) == "3"


def test_the_users_token_arrives_as_environment_variable(db, script, via_worker):
    out = asyncio.run(client.call_tool(conn(script, token="abc"), "geheim", {}))
    assert out == "token=abc fremd=-"


def test_worker_down_is_a_clean_message(db, script):
    def down(*a):
        raise ConnectionError

    wc.set_override(wc.ToolWorkerClient("http://x", TOKEN, down), "fetch")
    try:
        with pytest.raises(client.McpUnavailable, match="nicht erreichbar"):
            asyncio.run(client.list_tools(conn(script)))
    finally:
        wc.set_override(None, "fetch")


def test_chat_tools_of_a_process_server_are_named_and_masked_like_http_ones(db, script, via_worker):
    tools, notes = client.build_tools([conn(script, disabled_tools=["kaputt"])], ADMIN)
    assert notes == [] and {t.name for t in tools} == {"prozess__add", "prozess__geheim"}
