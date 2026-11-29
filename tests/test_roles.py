"""Rollen und Rechte: eigene Rollen, Zuordnung an Gruppen (samt Obergruppen), Pruefung der Routen."""

import pytest

from app.auth import access, permissions, roles, user_admin
from app.auth.user_admin import AdminError
from app.auth.users import get_user, has_permission
from app.knowledge import service as knowledge
from tests.test_access import add_user, client_for, make_app

ADMIN = {"id": 1, "role": "admin", "username": "admin"}


@pytest.fixture
def app(db):
    return make_app()


def test_builtin_roles_exist_with_fixed_permissions(db):
    rows = {r["name"]: r for r in roles.list_roles()}
    assert set(rows) >= {"user", "editor", "admin"}
    assert rows["admin"]["permissions"] == ["*"]
    assert "knowledge.share" in rows["editor"]["permissions"]
    assert "knowledge.share" not in rows["user"]["permissions"]
    assert all(rows[n]["builtin"] for n in ("user", "editor", "admin"))


def test_user_dict_carries_permissions_from_the_direct_role(db):
    alice = add_user(db, "alice", "editor")
    perms = get_user(alice["id"])["permissions"]
    assert "knowledge.share" in perms and "users.manage" not in perms
    assert has_permission(get_user(1), "anything.at.all")  # Administrator: alle Rechte


def test_a_custom_role_grants_only_its_permissions(db):
    roles.create_role("Auditor", "liest das Protokoll", ["audit.view", "admin.panel"])
    bob = add_user(db, "bob", "Auditor")
    perms = get_user(bob["id"])["permissions"]
    assert sorted(perms) == ["admin.panel", "audit.view"]


def test_permissions_come_from_group_roles_and_parent_groups(db):
    role = roles.create_role("Nutzerverwalter", "", ["users.manage"])
    top = user_admin.create_group("Firma")
    sub = user_admin.create_group("Vertrieb", parent_id=top["id"])
    carol = add_user(db, "carol", "user")
    user_admin.set_group_members(sub["id"], [carol["id"]])
    assert "users.manage" not in get_user(carol["id"])["permissions"]
    roles.set_group_roles(top["id"], [role["id"]])  # Obergruppe -> gilt fuer Mitglieder der Untergruppe
    perms = get_user(carol["id"])["permissions"]
    assert "users.manage" in perms and "knowledge.create" in perms  # Vereinigung mit der direkten Rolle


def test_role_validation_and_protection(db):
    with pytest.raises(AdminError):
        roles.create_role("user")  # Name eingebaut
    with pytest.raises(AdminError):
        roles.create_role("X", perms=["gibt.es.nicht"])
    role = roles.create_role("Temp", "", ["audit.view"])
    with pytest.raises(AdminError):
        roles.create_role("temp")  # Gross-/Kleinschreibung
    builtin = next(r for r in roles.list_roles() if r["name"] == "editor")
    with pytest.raises(AdminError):
        roles.update_role(builtin["id"], {"permissions": []})
    with pytest.raises(AdminError):
        roles.delete_role(builtin["id"])
    group = user_admin.create_group("G")
    roles.set_group_roles(group["id"], [role["id"]])
    with pytest.raises(AdminError):
        roles.delete_role(role["id"])  # in Benutzung
    roles.set_group_roles(group["id"], [])
    roles.delete_role(role["id"])


def test_renaming_a_role_moves_its_users(db):
    role = roles.create_role("Alt", "", ["audit.view"])
    dave = add_user(db, "dave", "Alt")
    roles.update_role(role["id"], {"name": "Neu"})
    assert get_user(dave["id"])["role"] == "Neu"
    assert get_user(dave["id"])["permissions"] == ["audit.view"]


def test_users_can_get_custom_roles_and_unknown_ones_are_rejected(db):
    roles.create_role("Prüfer", "", [])
    created = user_admin.create_user("erika", "Erika", "Passwort123!", "Prüfer")
    assert created["role"] == "Prüfer"
    with pytest.raises(AdminError):
        user_admin.create_user("frank", "Frank", "Passwort123!", "Phantasie")


def test_routes_check_the_specific_permission(app, db):
    roles.create_role("Nur Benutzer", "", ["users.manage", "admin.panel"])
    gina = add_user(db, "gina", "Nur Benutzer")
    c = client_for(app, get_user(gina["id"]))
    assert c.get("/api/users").status_code == 200
    assert c.get("/api/groups").status_code == 403  # kein groups.manage
    assert c.get("/api/admin/audit").status_code == 403
    assert c.get("/api/roles").status_code == 200  # admin.panel
    assert c.post("/api/roles", json={"name": "X"}).status_code == 403  # kein roles.manage
    assert c.get("/api/auth/me").json()["user"]["permissions"] == ["admin.panel", "users.manage"]


def test_role_api_roundtrip_is_admin_only(app, db):
    admin = client_for(app, ADMIN)
    made = admin.post("/api/roles", json={"name": "Leser", "permissions": ["audit.view"]})
    assert made.status_code == 201 and made.json()["permissions"] == ["audit.view"]
    rid = made.json()["id"]
    assert admin.patch(f"/api/roles/{rid}", json={"description": "x"}).json()["description"] == "x"
    catalog = admin.get("/api/permissions").json()["permissions"]
    assert [p["key"] for p in catalog] == list(permissions.KEYS)
    group = admin.post("/api/groups", json={"name": "Team"}).json()
    put = admin.put(f"/api/groups/{group['id']}/roles", json={"role_ids": [rid]})
    assert put.json()["role_ids"] == [rid]
    assert admin.delete(f"/api/roles/{rid}").status_code == 409
    user = add_user(db, "hans", "user")
    assert client_for(app, get_user(user["id"])).post("/api/roles", json={"name": "Z"}).status_code == 403


def test_group_write_rule_follows_the_permission(db):
    kb = knowledge.create_knowledge("Team")
    role = roles.create_role("Schreiber", "", ["knowledge.group_write"])
    group = user_admin.create_group("Redaktion")
    access.set_access(
        "knowledge",
        kb["id"],
        False,
        [{"principal_type": "group", "principal_id": group["id"], "access": "read"}],
    )
    ina = add_user(db, "ina", "user")
    user_admin.set_group_members(group["id"], [ina["id"]])
    assert not access.can_access_knowledge(get_user(ina["id"]), kb["id"], "write")
    roles.set_group_roles(group["id"], [role["id"]])
    assert access.can_access_knowledge(get_user(ina["id"]), kb["id"], "write")


# --- Rechteausweitung: vergeben darf nur, was man selbst hat ----------------------------------


def _limited(db, name, perms):
    roles.create_role(name, "", perms)
    user = add_user(db, name.lower().replace(" ", ""), name)
    return get_user(user["id"])


def test_group_admin_cannot_hand_out_roles_beyond_own_rights(app, db):
    gina = _limited(db, "Gruppenwart", ["groups.manage", "admin.panel"])
    admin_role = next(r for r in roles.list_roles() if r["name"] == "admin")
    group = user_admin.create_group("Zielgruppe")
    c = client_for(app, gina)
    denied = c.put(f"/api/groups/{group['id']}/roles", json={"role_ids": [admin_role["id"]]})
    assert denied.status_code == 403
    assert get_user(gina["id"])["permissions"] == ["admin.panel", "groups.manage"]


def test_group_admin_cannot_join_a_group_with_more_rights_or_hang_under_one(app, db):
    gina = _limited(db, "Gruppenwart", ["groups.manage", "admin.panel"])
    admin_role = next(r for r in roles.list_roles() if r["name"] == "admin")
    boss = user_admin.create_group("Chefs")
    roles.set_group_roles(boss["id"], [admin_role["id"]])  # intern, ohne Handelnden
    c = client_for(app, gina)
    assert c.put(f"/api/groups/{boss['id']}/members", json={"user_ids": [gina["id"]]}).status_code == 403
    mine = user_admin.create_group("Meine")
    assert c.patch(f"/api/groups/{mine['id']}", json={"parent_id": boss["id"]}).status_code == 403
    assert c.post("/api/groups", json={"name": "Unter Chefs", "parent_id": boss["id"]}).status_code == 403


def test_user_admin_cannot_promote_or_take_over_stronger_accounts(app, db):
    uwe = _limited(db, "Kontowart", ["users.manage", "admin.panel"])
    c = client_for(app, uwe)
    victim = add_user(db, "opfer", "user")
    assert c.patch(f"/api/users/{victim['id']}", json={"role": "admin"}).status_code == 403
    assert c.post(
        "/api/users",
        json={"username": "neuer", "password": "Passwort123!", "role": "admin"},
    ).status_code == 403
    assert c.patch("/api/users/1", json={"password": "Neues-Passwort1!"}).status_code == 403  # Admin-Konto
    assert c.delete("/api/users/1").status_code == 403
    ok = c.patch(f"/api/users/{victim['id']}", json={"role": "editor"})  # Rolle mit Rechten, die er hat? nein
    assert ok.status_code == 403  # editor hat knowledge.share, das Kontowart nicht besitzt


def test_role_admin_cannot_craft_roles_beyond_own_rights(app, db):
    rita = _limited(db, "Rollenwart", ["roles.manage", "admin.panel"])
    c = client_for(app, rita)
    assert c.post("/api/roles", json={"name": "Super", "permissions": ["users.manage"]}).status_code == 403
    mine = c.post("/api/roles", json={"name": "Klein", "permissions": ["admin.panel"]})
    assert mine.status_code == 201
    assert c.patch(f"/api/roles/{mine.json()['id']}", json={"permissions": ["settings.manage"]}).status_code == 403
    other = roles.create_role("Mächtig", "", ["users.manage"])
    assert c.patch(f"/api/roles/{other['id']}", json={"description": "x"}).status_code == 403


def test_a_full_admin_may_grant_everything(app, db):
    admin = client_for(app, get_user(1))
    admin_role = next(r for r in roles.list_roles() if r["name"] == "admin")
    group = admin.post("/api/groups", json={"name": "Alle"}).json()
    assert admin.put(f"/api/groups/{group['id']}/roles", json={"role_ids": [admin_role["id"]]}).status_code == 200
    made = admin.post("/api/users", json={"username": "zweiter", "password": "Passwort123!", "role": "admin"})
    assert made.status_code == 201
