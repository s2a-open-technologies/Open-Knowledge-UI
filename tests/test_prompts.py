"""Gespeicherte Prompts: Besitz, Sichtbarkeit, Freigabe, Schalter in der Administration."""

import pytest

from app.auth import user_admin
from app.skills import prompts as store
from tests.test_access import add_user, client_for, make_app

ADMIN = {"id": 1, "role": "admin", "username": "admin"}


@pytest.fixture
def app(db):
    return make_app()


def _create(client, name="Zusammenfassung", body="Fasse {{thema}} für {{ zielgruppe }} zusammen. {{thema}}", **extra):
    return client.post("/api/prompts", json={"name": name, "body": body, **extra})


def test_create_list_update_delete_own_prompt(db, app):
    alice = client_for(app, add_user(db, "alice", "user"))
    r = _create(alice, description="Kurz")
    assert r.status_code == 201, r.text
    p = r.json()
    assert p["name"] == "Zusammenfassung" and p["mine"] is True
    assert p["placeholders"] == ["thema", "zielgruppe"]  # Reihenfolge, ohne Dubletten

    lst = alice.get("/api/prompts").json()
    assert lst["enabled"] and lst["can_create"] and not lst["can_share"]
    assert [x["id"] for x in lst["prompts"]] == [p["id"]]

    r = alice.put(f"/api/prompts/{p['id']}", json={"name": "/Kurz", "body": "Text"})
    assert r.status_code == 200 and r.json()["name"] == "Kurz"  # fuehrender Schraegstrich faellt weg
    assert alice.delete(f"/api/prompts/{p['id']}").status_code == 200
    assert alice.get("/api/prompts").json()["prompts"] == []


def test_validation_messages(db, app):
    alice = client_for(app, add_user(db, "alice", "user"))
    assert _create(alice, name="").status_code == 400
    assert _create(alice, name="a/b").status_code == 400
    assert _create(alice, body="  ").status_code == 400
    assert _create(alice, body="x" * (store.BODY_MAX + 1)).status_code == 400
    assert _create(alice).status_code == 201
    dup = _create(alice)
    assert dup.status_code == 400 and "schon einen Prompt" in dup.json()["error"]


def test_other_users_do_not_see_or_change_a_private_prompt(db, app):
    alice = client_for(app, add_user(db, "alice", "user"))
    bob = client_for(app, add_user(db, "bob", "user"))
    pid = _create(alice).json()["id"]
    assert bob.get("/api/prompts").json()["prompts"] == []
    assert bob.put(f"/api/prompts/{pid}", json={"name": "x", "body": "y"}).status_code == 404
    assert bob.delete(f"/api/prompts/{pid}").status_code == 404
    assert len(alice.get("/api/prompts").json()["prompts"]) == 1


def test_share_with_a_group_is_read_only_and_needs_the_right(db, app):
    alice_u = add_user(db, "alice", "editor")
    bob_u = add_user(db, "bob", "user")
    carol_u = add_user(db, "carol", "user")
    group = user_admin.create_group("Team")
    user_admin.set_group_members(group["id"], [bob_u["id"]])
    alice, bob, carol = (client_for(app, u) for u in (alice_u, bob_u, carol_u))
    pid = _create(alice).json()["id"]

    # ohne Recht "prompts.share" geht es nicht
    assert bob.put(f"/api/prompts/{pid}/access", json={"is_public": True}).status_code == 403

    r = alice.put(
        f"/api/prompts/{pid}/access",
        json={"grants": [{"principal_type": "group", "principal_id": group["id"], "access": "write"}]},
    )
    assert r.status_code == 200 and r.json()["grants"][0]["access"] == "read"  # write wird zu read
    seen = bob.get("/api/prompts").json()["prompts"]
    assert [p["id"] for p in seen] == [pid] and seen[0]["mine"] is False and seen[0]["owner"]
    assert bob.put(f"/api/prompts/{pid}", json={"name": "x", "body": "y"}).status_code == 404
    assert carol.get("/api/prompts").json()["prompts"] == []

    alice.put(f"/api/prompts/{pid}/access", json={"is_public": True})
    assert len(carol.get("/api/prompts").json()["prompts"]) == 1


def test_switch_in_the_admin_turns_prompts_off_for_everyone(db, app):
    admin, alice = client_for(app, ADMIN), client_for(app, add_user(db, "alice", "user"))
    pid = _create(alice).json()["id"]
    r = admin.put("/api/admin/tools", json={"library": {"prompts_enabled": False}})
    assert r.status_code == 200 and r.json()["library"]["prompts_enabled"] is False
    assert alice.get("/api/prompts").json() == {
        "enabled": False, "can_create": False, "can_share": False, "prompts": [],
    }
    assert _create(alice, name="Neu").status_code == 404
    assert alice.delete(f"/api/prompts/{pid}").status_code == 404
    # die gespeicherten Daten bleiben
    admin.put("/api/admin/tools", json={"library": {"prompts_enabled": True}})
    assert len(alice.get("/api/prompts").json()["prompts"]) == 1


def test_deleting_a_user_removes_prompts_and_grants(db, app):
    carol = add_user(db, "carol", "editor")
    pid = _create(client_for(app, carol)).json()["id"]
    client_for(app, carol).put(f"/api/prompts/{pid}/access", json={"is_public": True})
    user_admin.delete_user(carol["id"], ADMIN["id"], ADMIN)
    assert client_for(app, ADMIN).get("/api/prompts").json()["prompts"] == []
