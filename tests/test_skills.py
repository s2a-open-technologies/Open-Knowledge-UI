"""Skills: Besitz, Sichtbarkeit, Dateien, ZIP-Austausch, Freigabe, Schalter und Chat-Anbindung."""

import io
import zipfile

import pytest

from app.agent.document_agent import select_tools
from app.agent.tools import skills as skill_tools
from app.auth import user_admin
from app.chat import service
from app.chat.service import ChatError
from app.rag.retrieval import RetrievalScope, set_scope
from app.skills import skills as store
from tests.test_access import add_user, client_for, make_app

ADMIN = {"id": 1, "role": "admin", "username": "admin"}


@pytest.fixture
def app(db):
    return make_app()


@pytest.fixture(autouse=True)
def _scope_reset():
    yield
    set_scope(None)


def make(client, name="Vertrag prüfen", instructions="Prüfe den Vertrag Schritt für Schritt.", **extra):
    return client.post("/api/skills", json={"name": name, "instructions": instructions, **extra})


def turn(admin, key, value):
    r = admin.put("/api/admin/tools", json={"library": {key: value}})
    assert r.status_code == 200, r.text


def test_create_read_update_delete(db, app):
    alice = client_for(app, add_user(db, "alice", "user"))
    r = make(alice, description="Für Verträge")
    assert r.status_code == 201, r.text
    s = r.json()
    assert s["mine"] and s["version"] == 1 and s["instructions"].startswith("Prüfe")
    lst = alice.get("/api/skills").json()
    assert lst["enabled"] and lst["can_create"] and not lst["can_share"] and not lst["can_scripts"]
    assert [x["id"] for x in lst["skills"]] == [s["id"]] and "instructions" not in (lst["skills"][0]["instructions"] or "")
    r = alice.put(f"/api/skills/{s['id']}", json={"name": "Neu", "instructions": "Anders"})
    assert r.json()["version"] == 2
    assert alice.put(f"/api/skills/{s['id']}", json={"name": "Neu", "instructions": "Anders"}).json()["version"] == 2
    assert alice.delete(f"/api/skills/{s['id']}").status_code == 200
    assert alice.get(f"/api/skills/{s['id']}").status_code == 404


def test_validation(db, app):
    alice = client_for(app, add_user(db, "alice", "user"))
    assert make(alice, name="").status_code == 400
    assert make(alice, name="a/b").status_code == 400
    assert make(alice, instructions=" ").status_code == 400
    assert make(alice).status_code == 201
    assert "schon einen Skill" in make(alice).json()["error"]


def test_files_limits_and_path_rules(db, app):
    alice = client_for(app, add_user(db, "alice", "user"))
    sid = make(alice).json()["id"]

    def put(path, content="x"):
        return alice.put(f"/api/skills/{sid}/files", json={"path": path, "content": content})

    ok = put("vorlage.md", "# Vorlage")
    assert ok.status_code == 200 and ok.json()["files"] == [{"path": "vorlage.md", "kind": "doc", "size": 9}]
    assert alice.get(f"/api/skills/{sid}/file", params={"path": "vorlage.md"}).json()["content"] == "# Vorlage"
    for bad in ("../x.md", "/etc/passwd", "a/b/c/d.md", "SKILL.md", "x.exe", "", "a b/../c.md"):
        assert put(bad).status_code == 400, bad
    assert put("gross.txt", "x" * (store.FILE_MAX_BYTES + 1)).status_code == 400
    for i in range(store.FILES_MAX - 1):
        assert put(f"f{i}.txt").status_code == 200
    assert put("zuviel.txt").status_code == 400
    assert put("vorlage.md", "neu").status_code == 200  # ersetzen geht weiter
    assert alice.delete(f"/api/skills/{sid}/file", params={"path": "vorlage.md"}).status_code == 200
    assert alice.delete(f"/api/skills/{sid}/file", params={"path": "nix.md"}).status_code == 400


def test_scripts_need_the_right_and_the_switch(db, app):
    admin = client_for(app, ADMIN)
    user = client_for(app, add_user(db, "alice", "user"))
    editor = client_for(app, add_user(db, "ed", "editor"))
    uid, eid = make(user).json()["id"], make(editor).json()["id"]
    code = {"path": "tool.py", "content": "result = 1"}
    # Standard: Skripte aus
    assert "abgeschaltet" in editor.put(f"/api/skills/{eid}/files", json=code).json()["error"]
    turn(admin, "skill_scripts_enabled", True)
    assert "Recht" in user.put(f"/api/skills/{uid}/files", json=code).json()["error"]
    out = editor.put(f"/api/skills/{eid}/files", json=code).json()
    assert out["has_scripts"] and out["files"][0]["kind"] == "script"


def test_privacy_sharing_and_readonly(db, app):
    alice_u, bob_u = add_user(db, "alice", "editor"), add_user(db, "bob", "user")
    alice, bob = client_for(app, alice_u), client_for(app, bob_u)
    group = user_admin.create_group("Team")
    user_admin.set_group_members(group["id"], [bob_u["id"]])
    sid = make(alice).json()["id"]
    alice.put(f"/api/skills/{sid}/files", json={"path": "a.md", "content": "Geheimnis"})
    assert bob.get("/api/skills").json()["skills"] == []
    assert bob.get(f"/api/skills/{sid}").status_code == 404
    assert bob.get(f"/api/skills/{sid}/file", params={"path": "a.md"}).status_code == 404
    assert bob.put(f"/api/skills/{sid}/access", json={"is_public": True}).status_code == 403  # Recht fehlt

    r = alice.put(
        f"/api/skills/{sid}/access",
        json={"grants": [{"principal_type": "group", "principal_id": group["id"], "access": "write"}]},
    )
    assert r.json()["grants"][0]["access"] == "read"
    seen = bob.get("/api/skills").json()["skills"]
    assert [s["id"] for s in seen] == [sid] and not seen[0]["mine"]
    assert bob.get(f"/api/skills/{sid}/file", params={"path": "a.md"}).json()["content"] == "Geheimnis"
    assert bob.put(f"/api/skills/{sid}", json={"name": "x", "instructions": "y"}).status_code == 404
    assert bob.put(f"/api/skills/{sid}/files", json={"path": "b.md", "content": "x"}).status_code == 404
    assert bob.delete(f"/api/skills/{sid}").status_code == 404


def test_zip_round_trip_and_rejections(db, app):
    alice = client_for(app, add_user(db, "alice", "user"))
    sid = make(alice, description="Beschreibung").json()["id"]
    alice.put(f"/api/skills/{sid}/files", json={"path": "ordner/vorlage.md", "content": "Inhalt"})
    r = alice.get(f"/api/skills/{sid}/export")
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    names = zipfile.ZipFile(io.BytesIO(r.content)).namelist()
    assert any(n.endswith("/SKILL.md") for n in names) and any(n.endswith("ordner/vorlage.md") for n in names)

    alice.delete(f"/api/skills/{sid}")
    r = alice.post("/api/skills/import", files={"file": ("s.zip", r.content, "application/zip")})
    assert r.status_code == 201, r.text
    got = r.json()
    assert got["name"] == "Vertrag prüfen" and got["description"] == "Beschreibung"
    assert got["files"][0]["path"] == "ordner/vorlage.md" and got["instructions"].startswith("Prüfe")

    def zipped(files):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            for n, c in files.items():
                z.writestr(n, c)
        return buf.getvalue()

    bad = {
        "kein SKILL.md": zipped({"x/a.md": "a"}),
        "Pfad": zipped({"x/SKILL.md": "---\nname: B\n---\ntext", "x/../../evil.md": "e"}),
        "Dateiart": zipped({"x/SKILL.md": "---\nname: C\n---\ntext", "x/run.exe": "e"}),
    }
    for label, data in bad.items():
        r = alice.post("/api/skills/import", files={"file": ("s.zip", data, "application/zip")})
        assert r.status_code == 400, label
    names = [s["name"] for s in alice.get("/api/skills").json()["skills"]]
    assert names == ["Vertrag prüfen"]  # fehlgeschlagene Importe hinterlassen nichts
    assert alice.post("/api/skills/import", files={"file": ("s.zip", b"kein zip", "application/zip")}).status_code == 400


def test_switch_turns_skills_off_for_everyone(db, app):
    admin, alice = client_for(app, ADMIN), client_for(app, add_user(db, "alice", "user"))
    sid = make(alice).json()["id"]
    turn(admin, "skills_enabled", False)
    assert alice.get("/api/skills").json()["enabled"] is False
    assert make(alice, name="Neu").status_code == 404
    assert alice.get(f"/api/skills/{sid}").status_code == 404
    turn(admin, "skills_enabled", True)
    assert len(alice.get("/api/skills").json()["skills"]) == 1  # Daten bleiben


def test_deleting_a_user_removes_skills(db, app):
    carol = add_user(db, "carol", "editor")
    c = client_for(app, carol)
    sid = make(c).json()["id"]
    c.put(f"/api/skills/{sid}/files", json={"path": "a.md", "content": "x"})
    c.put(f"/api/skills/{sid}/access", json={"is_public": True})
    user_admin.delete_user(carol["id"], ADMIN["id"], ADMIN)
    assert client_for(app, ADMIN).get("/api/skills").json()["skills"] == []


# ---------- Chat ----------


def start(user, payload):
    scope = RetrievalScope(user_id=user["id"])
    out = service._start_skill(payload, user, "sess-1", scope)
    return out, scope


def test_chat_uses_only_readable_skills_and_puts_instructions_in_the_prompt(db, app):
    alice_u, bob_u = add_user(db, "alice", "user"), add_user(db, "bob", "user")
    alice = client_for(app, alice_u)
    sid = make(alice, instructions="Antworte nur mit Ja oder Nein.").json()["id"]
    alice.put(f"/api/skills/{sid}/files", json={"path": "regeln.md", "content": "R"})

    (hint, chosen, author, runnable), scope = start(alice_u, {"skill": sid, "message": "Frage"})
    assert chosen and not author and not runnable
    assert "Antworte nur mit Ja oder Nein." in hint and "regeln.md" in hint
    assert scope.skill["id"] == sid
    with pytest.raises(ChatError, match="nicht freigegeben"):
        start(bob_u, {"skill": sid, "message": "Frage"})
    with pytest.raises(ChatError, match="nicht freigegeben"):
        start(alice_u, {"skill": 9999, "message": "Frage"})
    assert start(alice_u, {"message": "Frage"})[0] == ("", False, False, False)


def test_chat_refuses_a_skill_when_the_admin_turned_skills_off(db, app):
    alice_u = add_user(db, "alice", "user")
    sid = make(client_for(app, alice_u)).json()["id"]
    turn(client_for(app, ADMIN), "skills_enabled", False)
    with pytest.raises(ChatError, match="abgeschaltet"):
        start(alice_u, {"skill": sid, "message": "x"})
    assert start(alice_u, {"message": "mach einen skill"})[0] == ("", False, False, False)


def test_creation_tools_only_when_the_user_talks_about_a_skill(db, app):
    alice_u = add_user(db, "alice", "user")
    assert start(alice_u, {"message": "Fasse das zusammen"})[0][2] is False
    out, scope = start(alice_u, {"message": "Mach daraus bitte einen Skill"})
    assert out[2] is True and scope.skill_author["enabled"]


def names(**kw):
    tools = skill_tools.build_skill_tools()
    return {t.name for t in select_tools(tools, True, **kw)}


def test_select_tools_gates_the_skill_tools():
    assert names() == set()
    assert names(skill=True) == {"skill_read_file"}
    assert names(skill_scripts=True) == set()  # ohne gewaehlten Skill gibt es kein skill_run
    assert names(skill=True, skill_scripts=True) == {"skill_read_file", "skill_run"}
    assert names(skill_author=True) == {"skill_create", "skill_add_file"}
    assert names(skill=True, skill_author=True) == {"skill_read_file", "skill_create", "skill_add_file"}


def test_model_creates_one_private_skill_per_chat_and_adds_files(db, app):
    alice_u = add_user(db, "alice", "user")
    (_, _, _, _), scope = start(alice_u, {"message": "erstelle einen Skill"})
    set_scope(scope)
    assert "angelegt" in skill_tools.skill_create("Kurzfassung", "Fasst kurz", "1. Lies\n2. Fasse zusammen")
    assert scope.created_skills == [{"id": scope.skill_author["skill_id"], "name": "Kurzfassung"}]
    assert "existiert bereits" in skill_tools.skill_create("Zweiter", "", "x")
    assert "gespeichert" in skill_tools.skill_add_file("vorlage.md", "# V")
    assert skill_tools.skill_add_file("run.py", "result = 1").startswith("FEHLER")  # Skripte: Recht und Schalter
    assert skill_tools.skill_add_file("../x.md", "x").startswith("FEHLER")

    mine = client_for(app, alice_u).get("/api/skills").json()["skills"]
    assert len(mine) == 1 and mine[0]["name"] == "Kurzfassung" and mine[0]["is_public"] is False
    assert mine[0]["files"][0]["path"] == "vorlage.md" and mine[0]["mine"]
    assert client_for(app, add_user(db, "bob", "user")).get("/api/skills").json()["skills"] == []

    # Folgefrage im selben Chat setzt denselben Skill fort
    set_scope(None)
    (_, _, _, _), again = start(alice_u, {"message": "ergänze den skill"})
    set_scope(again)
    assert "existiert bereits" in skill_tools.skill_create("Dritter", "", "x")
    assert "gespeichert" in skill_tools.skill_add_file("beispiel.md", "b")
    assert len(client_for(app, alice_u).get("/api/skills").json()["skills"]) == 1


def test_read_file_tool_only_reads_the_chosen_skill_and_masks_nothing_else(db, app):
    alice_u, bob_u = add_user(db, "alice", "user"), add_user(db, "bob", "user")
    alice = client_for(app, alice_u)
    a = make(alice, name="A").json()["id"]
    alice.put(f"/api/skills/{a}/files", json={"path": "regeln.md", "content": "Regel 1"})
    b = make(client_for(app, bob_u), name="B").json()["id"]
    client_for(app, bob_u).put(f"/api/skills/{b}/files", json={"path": "privat.md", "content": "Bobs Geheimnis"})

    (_, _, _, _), scope = start(alice_u, {"skill": a, "message": "x"})
    set_scope(scope)
    assert "Regel 1" in skill_tools.skill_read_file("regeln.md")
    miss = skill_tools.skill_read_file("privat.md")
    assert miss.startswith("FEHLER") and "Bobs Geheimnis" not in miss
    assert skill_tools.skill_read_file("../privat.md").startswith("FEHLER")
    set_scope(RetrievalScope(user_id=alice_u["id"]))
    assert skill_tools.skill_read_file("regeln.md").startswith("FEHLER: Es ist kein Skill")


# ---------- Skripte ----------

from app.agent.toolworker import availability  # noqa: E402
from app.agent.toolworker import client as wc  # noqa: E402
from app.core.models import AuditLog  # noqa: E402
from tool_worker import sandbox  # noqa: E402


@pytest.fixture
def worker(db, monkeypatch, tmp_path):
    """Pandas-Worker, der das Skript wirklich im Kindprozess ausfuehrt (ohne HTTP)."""
    availability.reset()
    monkeypatch.setenv("SUMMARIES_DIR", str(tmp_path / "ablagen"))

    def transport(method, path, payload, timeout):
        if path == "/health":
            return 200, {"status": "ok", "version": "1"}
        assert path == "/v1/skill/run"
        limits = payload["limits"]
        return 200, sandbox.run_skill(
            payload["code"], payload["files"], payload["args"],
            timeout_s=limits["timeout_s"], memory_mb=limits["memory_mb"], max_output_chars=limits["max_output_chars"],
        )

    wc.set_override(wc.ToolWorkerClient("http://x", "t", transport), "pandas")
    yield
    wc.set_override(None, "pandas")
    availability.reset()


def skill_with_script(app, db, code, name="Rechner"):
    editor_u = add_user(db, f"ed{name}", "editor")
    editor = client_for(app, editor_u)
    sid = make(editor, name=name).json()["id"]
    editor.put(f"/api/skills/{sid}/files", json={"path": "daten.json", "content": '{"faktor": 3}'})
    r = editor.put(f"/api/skills/{sid}/files", json={"path": "rechne.py", "content": code})
    assert r.status_code == 200, r.text
    return editor_u, sid


SCRIPT = (
    "import json\n"
    "faktor = json.loads(skill_files['daten.json'])['faktor']\n"
    "outputs['ergebnis.md'] = '# Ergebnis\\n' + str(args['n'] * faktor)\n"
    "result = args['n'] * faktor\n"
)


def test_a_chosen_skill_with_scripts_gets_the_run_tool_and_a_hint(app, db, worker):
    turn(client_for(app, ADMIN), "skill_scripts_enabled", True)
    editor_u, sid = skill_with_script(app, db, SCRIPT)
    (hint, chosen, _, runnable), _scope = start(editor_u, {"skill": sid, "message": "x"})
    assert chosen and runnable and "skill_run" in hint and "rechne.py" in hint


def test_scripts_are_not_offered_when_the_switch_is_off_or_the_worker_is_down(app, db, worker):
    admin = client_for(app, ADMIN)
    turn(admin, "skill_scripts_enabled", True)
    editor_u, sid = skill_with_script(app, db, SCRIPT)
    turn(admin, "skill_scripts_enabled", False)
    (_, _, _, runnable), scope = start(editor_u, {"skill": sid, "message": "x"})
    assert runnable is False
    set_scope(scope)
    assert "abgeschaltet" in skill_tools.skill_run("rechne.py", {"n": 2})  # auch ein bereits gewaehlter Skill laeuft nicht

    turn(admin, "skill_scripts_enabled", True)
    wc.set_override(wc.ToolWorkerClient("http://x", "t", lambda *a: (_ for _ in ()).throw(ConnectionError())), "pandas")
    availability.reset()
    (hint, _, _, runnable), _scope = start(editor_u, {"skill": sid, "message": "x"})
    assert runnable is False and "nicht ausgeführt werden" in hint


def test_skill_run_executes_in_the_worker_saves_output_files_and_audits(app, db, worker):
    turn(client_for(app, ADMIN), "skill_scripts_enabled", True)
    editor_u, sid = skill_with_script(app, db, SCRIPT)
    (_, _, _, runnable), scope = start(editor_u, {"skill": sid, "message": "x"})
    set_scope(scope)
    out = skill_tools.skill_run("rechne.py", {"n": 7})
    assert "21" in out and "ergebnis.md" in out
    again = skill_tools.skill_run("rechne.py", {"n": 8})
    assert "ergebnis-2.md" in again  # nichts wird ueberschrieben
    files = client_for(app, editor_u).get("/api/summaries").json()
    names = [f["filename"] if isinstance(f, dict) else f for f in (files if isinstance(files, list) else files.get("files", []))]
    assert "ergebnis.md" in names and "ergebnis-2.md" in names
    with db.session_scope(commit=False) as session:
        actions = [(a.action, a.object_type) for a in session.query(AuditLog)]
    assert ("skill_run", "skill") in actions and ("config_change", "skill_script") in actions


def test_skill_run_rejects_other_files_and_reports_script_errors(app, db, worker):
    turn(client_for(app, ADMIN), "skill_scripts_enabled", True)
    editor_u, sid = skill_with_script(app, db, "result = 1 / 0")
    (_, _, _, _), scope = start(editor_u, {"skill": sid, "message": "x"})
    set_scope(scope)
    assert "kein Skript" in skill_tools.skill_run("daten.json", {})
    assert "kein Skript" in skill_tools.skill_run("../rechne.py", {})
    assert "ZeroDivisionError" in skill_tools.skill_run("rechne.py", {})


def test_a_reader_may_run_a_shared_script_but_not_change_it(app, db, worker):
    turn(client_for(app, ADMIN), "skill_scripts_enabled", True)
    editor_u, sid = skill_with_script(app, db, SCRIPT)
    client_for(app, editor_u).put(f"/api/skills/{sid}/access", json={"is_public": True})
    bob_u = add_user(db, "bob", "user")
    (_, chosen, _, runnable), scope = start(bob_u, {"skill": sid, "message": "x"})
    assert chosen and runnable
    set_scope(scope)
    assert "21" in skill_tools.skill_run("rechne.py", {"n": 7})
    bob = client_for(app, bob_u)
    changed = bob.put(f"/api/skills/{sid}/files", json={"path": "rechne.py", "content": "result = 1"})
    assert changed.status_code in (400, 404)  # fehlendes Skript-Recht bzw. nicht der Besitzer
    assert "faktor" in client_for(app, editor_u).get(f"/api/skills/{sid}/file", params={"path": "rechne.py"}).json()["content"]


def test_output_names_are_sanitised(db, tmp_path, monkeypatch):
    monkeypatch.setenv("SUMMARIES_DIR", str(tmp_path / "a"))
    saved = skill_tools.save_outputs(1, [
        {"name": "../../etc/passwd", "content": "x"},   # nur der Dateiname zaehlt, ohne Endung wird .md
        {"name": "bericht.md", "content": "ok"},
        {"name": ".versteckt.md", "content": "x"},
        {"name": "leer.md", "content": "  "},
        {"name": "a" * 200, "content": "x"},
    ])
    assert saved == ["passwd.md", "bericht.md"]
    assert not (tmp_path / "etc").exists()
