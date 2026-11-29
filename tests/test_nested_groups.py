"""Verschachtelte Gruppen: Mitglieder einer Untergruppe gehoeren auch zu allen Obergruppen."""

import pytest

from app.auth import access, user_admin
from app.auth.user_admin import AdminError
from app.knowledge import service as knowledge
from tests.test_access import add_user, client_for, make_app

ADMIN = {"id": 1, "role": "admin", "username": "admin"}


def grant(kb, group, level="read"):
    access.set_access(
        "knowledge",
        kb["id"],
        False,
        [{"principal_type": "group", "principal_id": group["id"], "access": level}],
    )


def tree(db):
    sales = user_admin.create_group("Vertrieb")
    south = user_admin.create_group("Vertrieb Süd", parent_id=sales["id"])
    return sales, south


def test_a_grant_to_the_parent_group_reaches_members_of_the_subgroup(db):
    sales, south = tree(db)
    kb = knowledge.create_knowledge("Team")
    carol = add_user(db, "carol")
    user_admin.set_group_members(south["id"], [carol["id"]])
    grant(kb, sales)
    assert access.can_access_knowledge(carol, kb["id"])
    assert access.user_group_names(carol["id"]) == ["Vertrieb", "Vertrieb Süd"]


def test_a_grant_to_the_subgroup_does_not_reach_members_of_the_parent(db):
    sales, south = tree(db)
    kb = knowledge.create_knowledge("Team")
    dave = add_user(db, "dave")
    user_admin.set_group_members(sales["id"], [dave["id"]])
    grant(kb, south)
    assert not access.can_access_knowledge(dave, kb["id"])


def test_cycles_and_unknown_parents_are_rejected(db):
    sales, south = tree(db)
    with pytest.raises(AdminError):
        user_admin.update_group(sales["id"], {"parent_id": sales["id"]})
    with pytest.raises(AdminError):
        user_admin.update_group(sales["id"], {"parent_id": south["id"]})
    with pytest.raises(AdminError):
        user_admin.create_group("X", parent_id=999)
    assert user_admin.update_group(south["id"], {"parent_id": None})["parent_id"] is None


def test_deleting_a_group_moves_its_subgroups_up(db):
    top = user_admin.create_group("Firma")
    mid = user_admin.create_group("Vertrieb", parent_id=top["id"])
    low = user_admin.create_group("Süd", parent_id=mid["id"])
    user_admin.delete_group(mid["id"])
    rows = {g["name"]: g for g in user_admin.list_groups()}
    assert rows["Süd"]["parent_id"] == top["id"] and "Vertrieb" not in rows
    assert low["id"] == rows["Süd"]["id"]


def test_the_group_api_carries_parent_id(db):
    c = client_for(make_app(), ADMIN)
    parent = c.post("/api/groups", json={"name": "A"}).json()
    child = c.post("/api/groups", json={"name": "B", "parent_id": parent["id"]}).json()
    assert child["parent_id"] == parent["id"]
    bad = c.patch(f"/api/groups/{parent['id']}", json={"parent_id": child["id"]})
    assert bad.status_code == 400
    groups = c.get("/api/principals").json()["groups"]
    assert {g["name"]: g["parent_id"] for g in groups} == {"A": None, "B": parent["id"]}
