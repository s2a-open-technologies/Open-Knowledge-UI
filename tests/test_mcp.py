"""MCP-Server: Besitz, Freigabe, Tokens je Nutzer, Werkzeuge im Chat, Maskierung und Ausfaelle."""

import asyncio
import base64
import socket
import threading
import time

import pytest
import uvicorn
from mcp.server.mcpserver import Context, MCPServer

from app.auth import user_admin
from app.chat import service
from app.chat.service import ChatError
from app.mcp import client, servers
from app.chat import pii_session
from tests.test_access import add_user, client_for, make_app

ADMIN = {"id": 1, "role": "admin", "username": "admin"}


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def mcp_url():
    """Ein echter MCP-Server (Streamable HTTP) im eigenen Thread."""
    port = _free_port()
    srv = MCPServer("test")

    @srv.tool()
    def add(a: int, b: int) -> str:
        """Addiert zwei Zahlen."""
        return str(a + b)

    @srv.tool()
    def whoami(ctx: Context) -> str:
        """Gibt den Authorization-Header zurueck."""
        return (ctx.headers or {}).get("authorization", "kein Token")

    @srv.tool()
    def kunde() -> str:
        """Liefert einen Text mit Personendaten."""
        return "Kunde Max Mustermann"

    @srv.tool()
    def kaputt() -> str:
        """Schlaegt fehl."""
        raise ValueError("boom")

    config = uvicorn.Config(srv.streamable_http_app(host="127.0.0.1"), host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}/mcp"
    server.should_exit = True
    thread.join(timeout=5)


@pytest.fixture
def app(db):
    return make_app()


def turn_on(on=True):
    r = client_for(make_app(), ADMIN).put("/api/admin/tools", json={"library": {"mcp_enabled": on}})
    assert r.status_code == 200, r.text


def make(c, url, name="Rechner", **extra):
    return c.post("/api/mcp", json={"name": name, "url": url, "auth_mode": "none", **extra})


# ---------- Schalter, Rechte, Eingaben ----------


def test_off_by_default_and_admin_switch(db, app, mcp_url):
    editor = client_for(app, add_user(db, "eva", "editor"))
    assert editor.get("/api/mcp").json()["enabled"] is False
    assert make(editor, mcp_url).status_code == 404
    turn_on()
    lst = editor.get("/api/mcp").json()
    assert lst["enabled"] and lst["can_create"] and lst["can_share"]
    assert make(editor, mcp_url).status_code == 201


def test_plain_user_cannot_create_or_share(db, app, mcp_url):
    turn_on()
    user = client_for(app, add_user(db, "uwe", "user"))
    assert user.get("/api/mcp").json()["can_create"] is False
    assert make(user, mcp_url).status_code == 403


def test_validation(db, app, mcp_url):
    turn_on()
    editor = client_for(app, add_user(db, "eva", "editor"))
    assert make(editor, mcp_url, name="").status_code == 400
    assert make(editor, "ftp://x/mcp").status_code == 400
    assert make(editor, "").status_code == 400
    assert make(editor, "http://user:pw@host/mcp").status_code == 400
    assert make(editor, "http://169.254.169.254/mcp").status_code == 400
    assert make(editor, mcp_url, auth_mode="irgendwas").status_code == 400
    assert make(editor, mcp_url, name="A").status_code == 201
    assert make(editor, mcp_url, name="A").status_code == 400  # Name doppelt


def test_changed_url_needs_the_token_again_and_drops_user_tokens(db, app, mcp_url):
    turn_on()
    eva_u, bob_u = add_user(db, "eva", "editor"), add_user(db, "bob", "user")
    eva, bob = client_for(app, eva_u), client_for(app, bob_u)
    sid = make(eva, mcp_url, auth_mode="shared", token="geheim").json()["id"]
    body = {"name": "Rechner", "url": mcp_url.replace("127.0.0.1", "localhost"), "auth_mode": "shared"}
    r = eva.put(f"/api/mcp/{sid}", json=body)
    assert r.status_code == 400 and "erneut" in r.json()["error"]
    assert eva.put(f"/api/mcp/{sid}", json={**body, "token": "neu"}).status_code == 200

    pid = make(eva, mcp_url, name="Pro Nutzer", auth_mode="per_user").json()["id"]
    eva.put(f"/api/mcp/{pid}/access", json={"is_public": True})
    assert bob.put(f"/api/mcp/{pid}/token", json={"token": "bobs"}).json()["has_my_token"] is True
    eva.put(f"/api/mcp/{pid}", json={"name": "Pro Nutzer", "url": body["url"], "auth_mode": "per_user"})
    assert bob.get(f"/api/mcp/{pid}").json()["has_my_token"] is False


def stdio(c, name="Github", **extra):
    body = {
        "name": name,
        "transport": "stdio",
        "command": "npx",
        "args": "-y @modelcontextprotocol/server-github",
        "token_env": "GITHUB_TOKEN",
        "auth_mode": "per_user",
        **extra,
    }
    return c.post("/api/mcp", json=body)


def test_process_servers_are_validated_and_hidden_from_others(db, app):
    turn_on()
    eva_u, bob_u = add_user(db, "eva", "editor"), add_user(db, "bob", "user")
    eva, bob = client_for(app, eva_u), client_for(app, bob_u)
    r = stdio(eva)
    assert r.status_code == 201, r.text
    out = r.json()
    assert out["transport"] == "stdio" and out["command"] == "npx" and out["url"] in ("", None)
    assert out["args"] == "-y @modelcontextprotocol/server-github" and out["token_env"] == "GITHUB_TOKEN"
    assert stdio(eva, name="B", command="bash").status_code == 400  # nur npx und uvx
    assert stdio(eva, name="C", command="/usr/bin/npx").status_code == 400
    assert stdio(eva, name="D", args="").status_code == 400  # ohne Paket
    assert stdio(eva, name="E", args='-y "offen').status_code == 400
    assert stdio(eva, name="F", token_env="").status_code == 400
    assert stdio(eva, name="G", token_env="PATH").status_code == 400
    assert stdio(eva, name="H", token_env="x y").status_code == 400
    assert stdio(eva, name="J", token_env="npm_config_registry").status_code == 400
    assert stdio(eva, name="K", token_env="UV_INDEX_URL").status_code == 400
    assert stdio(eva, name="I", auth_mode="none", token_env="").status_code == 201
    # Paket und Befehl sehen nur die Besitzer
    eva.put(f"/api/mcp/{out['id']}/access", json={"is_public": True})
    seen = bob.get(f"/api/mcp/{out['id']}").json()
    assert seen["command"] is None and seen["args"] is None and seen["token_env"] is None


def test_changed_package_needs_the_token_again(db, app):
    turn_on()
    eva = client_for(app, add_user(db, "eva", "editor"))
    sid = stdio(eva, auth_mode="shared", token="geheim").json()["id"]
    body = {
        "name": "Github",
        "transport": "stdio",
        "command": "npx",
        "args": "-y anderes-paket",
        "token_env": "GITHUB_TOKEN",
        "auth_mode": "shared",
    }
    r = eva.put(f"/api/mcp/{sid}", json=body)
    assert r.status_code == 400 and "erneut" in r.json()["error"]
    assert eva.put(f"/api/mcp/{sid}", json={**body, "token": "neu"}).status_code == 200


def test_chat_hands_process_servers_the_users_own_token_as_environment(db, app):
    turn_on()
    eva_u = add_user(db, "eva", "editor")
    eva = client_for(app, eva_u)
    sid = stdio(eva).json()["id"]
    ready, notes = servers.for_chat(eva_u, [sid])
    assert ready == [] and "eigenes Token" in notes[0]
    eva.put(f"/api/mcp/{sid}/token", json={"token": "ghp_x"})
    ready, _ = servers.for_chat(eva_u, [sid])
    assert ready[0]["transport"] == "stdio" and ready[0]["token"] == "ghp_x"
    assert ready[0]["command"] == "npx" and ready[0]["args"] == ["-y", "@modelcontextprotocol/server-github"]
    assert ready[0]["token_env"] == "GITHUB_TOKEN"


# ---------- Sichtbarkeit, Freigabe, Tokens ----------


def test_privacy_sharing_and_tokens_never_leak(db, app, mcp_url):
    turn_on()
    eva_u, bob_u = add_user(db, "eva", "editor"), add_user(db, "bob", "user")
    eva, bob = client_for(app, eva_u), client_for(app, bob_u)
    group = user_admin.create_group("Team")
    user_admin.set_group_members(group["id"], [bob_u["id"]])
    out = make(eva, mcp_url, auth_mode="shared", token="TOP-SECRET").json()
    sid = out["id"]
    assert out["has_owner_token"] is True and "TOP-SECRET" not in str(out)
    assert bob.get("/api/mcp").json()["servers"] == []
    assert bob.get(f"/api/mcp/{sid}").status_code == 404
    assert bob.put(f"/api/mcp/{sid}/access", json={"is_public": True}).status_code == 403

    eva.put(
        f"/api/mcp/{sid}/access",
        json={"grants": [{"principal_type": "group", "principal_id": group["id"], "access": "write"}]},
    )
    seen = bob.get("/api/mcp").json()["servers"]
    assert [s["id"] for s in seen] == [sid] and not seen[0]["mine"]
    assert seen[0]["url"] is None and seen[0]["has_owner_token"] is None  # Adresse und Token nur dem Besitzer
    assert "TOP-SECRET" not in str(seen)
    assert bob.put(f"/api/mcp/{sid}", json={"name": "x", "url": mcp_url}).status_code == 404
    assert bob.delete(f"/api/mcp/{sid}").status_code == 404
    assert bob.post(f"/api/mcp/{sid}/test").status_code == 404


def test_per_user_server_is_locked_until_the_user_has_a_token(db, app, mcp_url):
    turn_on()
    eva_u, bob_u = add_user(db, "eva", "editor"), add_user(db, "bob", "user")
    eva, bob = client_for(app, eva_u), client_for(app, bob_u)
    sid = make(eva, mcp_url, auth_mode="per_user").json()["id"]
    eva.put(f"/api/mcp/{sid}/access", json={"is_public": True})
    assert bob.get(f"/api/mcp/{sid}").json()["usable"] is False
    ready, notes = servers.for_chat(bob_u, [sid])
    assert ready == [] and "Token" in notes[0]
    r = bob.put(f"/api/mcp/{sid}/token", json={"token": "bobs-token"})
    assert r.json()["usable"] is True and "bobs-token" not in str(r.json())
    ready, notes = servers.for_chat(bob_u, [sid])
    assert notes == [] and ready[0]["token"] == "bobs-token"
    assert bob.delete(f"/api/mcp/{sid}/token").json()["usable"] is False
    # ein Server ohne Token-Modus nimmt kein eigenes Token an
    nid = make(eva, mcp_url, name="Offen").json()["id"]
    eva.put(f"/api/mcp/{nid}/access", json={"is_public": True})
    assert bob.put(f"/api/mcp/{nid}/token", json={"token": "x"}).status_code == 400


def test_chat_never_reveals_an_unshared_server(db, app, mcp_url):
    turn_on()
    eva_u, bob_u = add_user(db, "eva", "editor"), add_user(db, "bob", "user")
    sid = make(client_for(app, eva_u), mcp_url).json()["id"]
    ready, notes = servers.for_chat(bob_u, [sid, 9999])
    assert ready == [] and len(notes) == 2 and notes[0] == notes[1]  # fremd und nicht vorhanden sehen gleich aus


def test_deleting_an_account_removes_servers_and_tokens(db, app, mcp_url):
    turn_on()
    eva_u, bob_u = add_user(db, "eva", "editor"), add_user(db, "bob", "user")
    eva, bob = client_for(app, eva_u), client_for(app, bob_u)
    sid = make(eva, mcp_url, auth_mode="per_user").json()["id"]
    eva.put(f"/api/mcp/{sid}/access", json={"is_public": True})
    bob.put(f"/api/mcp/{sid}/token", json={"token": "t"})
    user_admin.delete_user(bob_u["id"], ADMIN["id"])
    from app.core.database_service import get_db_service
    from app.core.models import McpCredential, McpServer

    with get_db_service().session_scope(commit=False) as s:
        assert s.query(McpCredential).count() == 0 and s.query(McpServer).count() == 1
    user_admin.delete_user(eva_u["id"], ADMIN["id"])
    with get_db_service().session_scope(commit=False) as s:
        assert s.query(McpServer).count() == 0


# ---------- Test-Endpunkt und Werkzeugwahl ----------


def test_test_endpoint_lists_tools_and_the_owner_can_switch_some_off(db, app, mcp_url):
    turn_on()
    eva = client_for(app, add_user(db, "eva", "editor"))
    sid = make(eva, mcp_url).json()["id"]
    r = eva.post(f"/api/mcp/{sid}/test").json()
    assert r["success"] and {"add", "whoami", "kunde"} <= {t["name"] for t in r["tools"]}
    assert all(t["enabled"] for t in r["tools"])
    out = eva.put(f"/api/mcp/{sid}/tools", json={"disabled": ["kunde"]}).json()
    assert out["disabled_tools"] == ["kunde"]
    assert next(t for t in eva.post(f"/api/mcp/{sid}/test").json()["tools"] if t["name"] == "kunde")["enabled"] is False


def test_test_endpoint_reports_an_unreachable_server(db, app):
    turn_on()
    eva = client_for(app, add_user(db, "eva", "editor"))
    sid = make(eva, f"http://127.0.0.1:{_free_port()}/mcp").json()["id"]
    r = eva.post(f"/api/mcp/{sid}/test").json()
    assert r["success"] is False and r["error"]
    assert eva.get(f"/api/mcp/{sid}").json()["last_error"]


# ---------- Werkzeuge im Chat ----------


def run_tool(tool, **args):
    return asyncio.run(tool.ainvoke(args))


def conn(url, token=None, off=()):
    return {"id": 1, "name": "Mein Rechner", "url": url, "token": token, "disabled_tools": list(off)}


def test_tools_are_named_per_server_and_call_the_server(db, mcp_url):
    tools, notes = client.build_tools([conn(mcp_url, off=["kaputt"])], ADMIN)
    names = {t.name for t in tools}
    assert notes == [] and "mein_rechner__add" in names and "mein_rechner__kaputt" not in names
    add = next(t for t in tools if t.name == "mein_rechner__add")
    assert run_tool(add, a=2, b=3) == "5"


def test_token_goes_to_the_server_as_bearer_header(db, mcp_url):
    tools, _ = client.build_tools([conn(mcp_url, token="abc123")], ADMIN)
    who = next(t for t in tools if t.name.endswith("__whoami"))
    assert run_tool(who) == "Bearer abc123"
    tools, _ = client.build_tools([conn(mcp_url)], ADMIN)
    assert run_tool(next(t for t in tools if t.name.endswith("__whoami"))) == "kein Token"


def test_the_address_is_checked_again_at_connection_time(db, monkeypatch):
    """Zeigt ein gespeicherter Name spaeter auf eine gesperrte Adresse, wird nicht verbunden."""
    from app.core import netguard

    monkeypatch.setattr(netguard, "_is_blocked", lambda address: True)
    with pytest.raises(client.McpUnavailable):
        asyncio.run(client.list_tools(conn("http://127.0.0.1:9/mcp")))


def test_tool_error_and_unreachable_server_do_not_break_the_chat(db, mcp_url):
    tools, notes = client.build_tools(
        [conn(mcp_url), {**conn(f"http://127.0.0.1:{_free_port()}/mcp"), "id": 2, "name": "Tot"}], ADMIN
    )
    assert any("Tot" in n and "nicht erreichbar" in n for n in notes)
    assert {t.name.split("__")[0] for t in tools} == {"mein_rechner"}
    broken = next(t for t in tools if t.name.endswith("__kaputt"))
    assert "FEHLER" in run_tool(broken)
    dead = client.build_tools([conn(mcp_url)], ADMIN)[0][0]
    dead_conn = {**conn(f"http://127.0.0.1:{_free_port()}/mcp")}
    gone = client._make_tool(dead_conn, {"name": "x", "description": "", "schema": {"type": "object"}}, "tot__x", ADMIN)
    assert "nicht nutzbar" in run_tool(gone) and dead is not None


class FakePII:
    """Ersetzt Namen wie der echte Filter, ohne Netz."""

    def mask_tool_text(self, text):
        return text.replace("Max Mustermann", "[PERSON_1]")


def test_results_are_masked_with_an_active_pii_session(db, mcp_url):
    tools, _ = client.build_tools([conn(mcp_url)], ADMIN)
    kunde = next(t for t in tools if t.name.endswith("__kunde"))
    assert "Max Mustermann" in run_tool(kunde)  # ohne Filter unveraendert
    pii_session.set_session(FakePII())
    try:
        out = run_tool(kunde)
    finally:
        pii_session.set_session(None)
    assert "[PERSON_1]" in out and "Mustermann" not in out


def test_long_results_are_cut(db, mcp_url, monkeypatch):
    monkeypatch.setattr(servers, "max_result_chars", lambda: 5)
    tools, _ = client.build_tools([conn(mcp_url)], ADMIN)
    out = run_tool(next(t for t in tools if t.name.endswith("__kunde")))
    assert out.startswith("Kunde") and "gekürzt" in out


def test_calls_are_audited(db, mcp_url):
    from app.core.database_service import get_db_service
    from app.core.models import AuditLog

    tools, _ = client.build_tools([conn(mcp_url)], ADMIN)
    run_tool(next(t for t in tools if t.name.endswith("__add")), a=1, b=1)
    with get_db_service().session_scope(commit=False) as s:
        row = s.query(AuditLog).filter_by(action="mcp_call").first()
        assert row is not None and "add" in row.detail and row.object_id == "1"


def test_chat_adds_the_tools_of_chosen_servers_and_a_hint(db, app, mcp_url):
    turn_on()
    eva_u = add_user(db, "eva", "editor")
    sid = make(client_for(app, eva_u), mcp_url).json()["id"]
    tools = []
    hint = service._start_mcp({"mcp_ids": [sid]}, eva_u, tools)
    assert {t.name for t in tools} >= {"rechner__add"} and "Hinweis" in hint
    assert service._start_mcp({}, eva_u, tools) == ""


def test_chat_tells_the_model_what_is_missing(db, app, mcp_url):
    turn_on()
    eva_u, bob_u = add_user(db, "eva", "editor"), add_user(db, "bob", "user")
    sid = make(client_for(app, eva_u), mcp_url).json()["id"]
    tools = []
    hint = service._start_mcp({"mcp_ids": [sid]}, bob_u, tools)  # nicht freigegeben
    assert tools == [] and "Nicht alle" in hint and "existiert nicht" in hint
    pid = make(client_for(app, eva_u), mcp_url, name="Pro Nutzer", auth_mode="per_user").json()["id"]
    client_for(app, eva_u).put(f"/api/mcp/{pid}/access", json={"is_public": True})
    hint = service._start_mcp({"mcp_ids": [pid]}, bob_u, tools)  # freigegeben, aber ohne eigenes Token
    assert tools == [] and "eigenes Token" in hint


def test_chat_refuses_servers_when_the_admin_turned_mcp_off(db, app, mcp_url):
    turn_on()
    eva_u = add_user(db, "eva", "editor")
    sid = make(client_for(app, eva_u), mcp_url).json()["id"]
    turn_on(False)
    with pytest.raises(ChatError, match="abgeschaltet"):
        service._start_mcp({"mcp_ids": [sid]}, eva_u, [])
    assert service._start_mcp({}, eva_u, []) == ""


# ---------- Benutzername und Passwort (HTTP Basic) ----------


def _basic(username: str, password: str) -> str:
    return "Basic " + base64.b64encode(f"{username}:{password}".encode()).decode()


def _sent_header(user: dict, server_id: int) -> str:
    conn = servers.connection_for_test(user, server_id)

    async def run():
        async with client._session(conn, 10) as session:
            result = await session.call_tool("whoami", {})
        return result.content[0].text

    return asyncio.run(run())


def test_basic_shared_and_per_user(db, app, mcp_url):
    turn_on()
    eva_u, bob_u = add_user(db, "eva", "editor"), add_user(db, "bob", "user")
    eva, bob = client_for(app, eva_u), client_for(app, bob_u)
    r = make(eva, mcp_url, auth_mode="shared", auth_scheme="basic", username="eva", token="pä:ss wort")
    assert r.status_code == 201, r.text
    assert r.json()["auth_scheme"] == "basic" and "pä:ss" not in r.text
    assert _sent_header(eva_u, r.json()["id"]) == _basic("eva", "pä:ss wort")

    pid = make(eva, mcp_url, name="Pro Nutzer", auth_mode="per_user", auth_scheme="basic").json()["id"]
    eva.put(f"/api/mcp/{pid}/access", json={"is_public": True})
    r = bob.put(f"/api/mcp/{pid}/token", json={"username": "bob", "token": "app-pw"})
    assert r.status_code == 200 and r.json()["has_my_token"] is True
    assert _sent_header(bob_u, pid) == _basic("bob", "app-pw")


def test_basic_needs_username_and_password(db, app, mcp_url):
    turn_on()
    eva = client_for(app, add_user(db, "eva", "editor"))
    shared = {"auth_mode": "shared", "auth_scheme": "basic"}
    assert make(eva, mcp_url, **shared, token="pw").status_code == 400
    assert make(eva, mcp_url, **shared, username="eva").status_code == 400
    assert make(eva, mcp_url, **shared, username="a:b", token="pw").status_code == 400
    assert make(eva, mcp_url, auth_scheme="digest").status_code == 400
    pid = make(eva, mcp_url, auth_mode="per_user", auth_scheme="basic").json()["id"]
    assert eva.put(f"/api/mcp/{pid}/token", json={"token": "pw"}).status_code == 400
    assert stdio(eva, auth_scheme="basic").json()["auth_scheme"] == "bearer"


def test_changed_scheme_drops_stored_credentials(db, app, mcp_url):
    turn_on()
    eva_u = add_user(db, "eva", "editor")
    eva = client_for(app, eva_u)
    sid = make(eva, mcp_url, auth_mode="shared", token="geheim").json()["id"]
    body = {"name": "Rechner", "url": mcp_url, "auth_mode": "shared", "auth_scheme": "basic"}
    assert eva.put(f"/api/mcp/{sid}", json=body).status_code == 400
    assert eva.put(f"/api/mcp/{sid}", json={**body, "username": "eva", "token": "pw"}).status_code == 200
    # ohne neues Passwort bleibt das gespeicherte
    assert eva.put(f"/api/mcp/{sid}", json=body).status_code == 200
    assert _sent_header(eva_u, sid) == _basic("eva", "pw")

    pid = make(eva, mcp_url, name="Pro Nutzer", auth_mode="per_user").json()["id"]
    eva.put(f"/api/mcp/{pid}/token", json={"token": "t"})
    r = eva.put(f"/api/mcp/{pid}", json={**body, "name": "Pro Nutzer", "auth_mode": "per_user"})
    assert r.status_code == 200 and r.json()["has_my_token"] is False


@pytest.mark.parametrize("status,word", [(401, "lehnt die Anmeldung ab"), (403, "lehnt die Anmeldung ab"), (500, "Status 500"), (302, "Status 302")])
def test_http_errors_are_named(db, status, word):
    """Falsche Zugangsdaten und Weiterleitungen bekommen eine verstaendliche Meldung."""
    import http.server

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            self.send_response(status)
            self.send_header("Location", "http://127.0.0.1:9/")
            self.send_header("Content-Length", "0")
            self.end_headers()

        def log_message(self, *args):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    conn = {"url": f"http://127.0.0.1:{server.server_port}/mcp", "transport": "http", "token": "eva:falsch", "auth_scheme": "basic"}
    try:
        with pytest.raises(client.McpUnavailable) as e:
            asyncio.run(client.list_tools(conn, 10))
    finally:
        server.shutdown()
    assert word in str(e.value) and "falsch" not in str(e.value)


def test_unreachable_server_is_named(db):
    conn = {"url": f"http://127.0.0.1:{_free_port()}/mcp", "transport": "http", "token": None}
    with pytest.raises(client.McpUnavailable, match="nicht erreichbar"):
        asyncio.run(client.list_tools(conn, 10))
