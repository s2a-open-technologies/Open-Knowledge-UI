"""Verknuepfte Klone: erben vom Original, was sie nicht selbst ueberschreiben."""

import pytest

from app.llm import connections as store
from app.llm import registry
from tests.test_access import add_user, client_for, make_app

ADMIN = {"id": 1, "role": "admin", "username": "admin"}


@pytest.fixture(autouse=True)
def fresh_registry():
    registry.clear_caches()
    yield
    registry.clear_caches()


@pytest.fixture
def conn(db):
    return store.create_connection("LiteLLM", "http://litellm:4000/v1", "sk-1")


@pytest.fixture
def base(conn):
    return store.make_base_ref(conn["id"], "qwen")


def test_a_linked_clone_follows_changes_of_the_original(base):
    store.save_model_config(base, {"system_prompt": "Alt", "params": {"top_k": 5}})
    clone = store.clone_model(base, "Fachbereich", linked=True)
    assert clone["linked"] and clone["overrides"] == [] and clone["parent_ref"] == base
    assert registry.resolve_model(clone["ref"]).system_prompt == "Alt"

    store.save_model_config(base, {"system_prompt": "Neu", "web_search": True})
    r = registry.resolve_model(clone["ref"])
    assert r.system_prompt == "Neu" and r.web_search and r.params == {"top_k": 5}
    assert (r.model_id, r.display_name) == ("qwen", "Fachbereich")


def test_overridden_fields_stay_and_the_rest_keeps_inheriting(base):
    store.save_model_config(base, {"system_prompt": "Original", "params": {"top_k": 5}})
    clone = store.clone_model(base, "Recht", linked=True)
    saved = store.save_model_config(
        clone["ref"], {"overrides": ["system_prompt"], "system_prompt": "Juristisch", "params": {"top_k": 99}}
    )
    # params ist nicht ueberschrieben: der gesendete Wert wird ignoriert
    assert saved["overrides"] == ["system_prompt"]
    assert saved["system_prompt"] == "Juristisch" and saved["params"] == {"top_k": 5}
    assert saved["inherited_from"] == {
        "web_search": "qwen",
        "vision": "qwen",
        "allow_extra_knowledge": "qwen",
        "params": "qwen",
        "knowledge_ids": "qwen",
    }
    store.save_model_config(base, {"system_prompt": "Geaendert", "params": {"top_k": 7}})
    r = registry.resolve_model(clone["ref"])
    assert r.system_prompt == "Juristisch" and r.params == {"top_k": 7}


def test_removing_an_override_returns_to_inheriting(base):
    store.save_model_config(base, {"vision": True})
    clone = store.clone_model(base, "K", linked=True)
    store.save_model_config(clone["ref"], {"overrides": ["vision"], "vision": False})
    assert store.get_model_config(clone["ref"])["vision"] is False
    store.save_model_config(clone["ref"], {"overrides": []})
    assert store.get_model_config(clone["ref"])["vision"] is True


def test_chains_of_clones_resolve_through_every_level(base):
    store.save_model_config(base, {"system_prompt": "Wurzel", "params": {"top_k": 1}})
    mid = store.clone_model(base, "Mitte", linked=True)
    store.save_model_config(mid["ref"], {"overrides": ["params"], "params": {"top_k": 2}})
    leaf = store.clone_model(mid["ref"], "Blatt", linked=True)
    cfg = store.get_model_config(leaf["ref"])
    assert cfg["system_prompt"] == "Wurzel" and cfg["params"] == {"top_k": 2}
    assert cfg["inherited_from"]["params"] == "Mitte" and cfg["inherited_from"]["system_prompt"] == "qwen"
    store.save_model_config(base, {"system_prompt": "Wurzel 2"})
    assert registry.resolve_model(leaf["ref"]).system_prompt == "Wurzel 2"


def test_the_chain_length_is_limited(base):
    ref = base
    with pytest.raises(ValueError):
        for i in range(store.MAX_CHAIN + 2):
            ref = store.clone_model(ref, f"K{i}", linked=True)["ref"]


def test_a_copy_clone_is_still_independent(base):
    store.save_model_config(base, {"system_prompt": "Alt"})
    copy = store.clone_model(base, "Kopie")
    assert copy["linked"] is False
    store.save_model_config(base, {"system_prompt": "Neu"})
    assert registry.resolve_model(copy["ref"]).system_prompt == "Alt"


def test_copying_a_linked_clone_snapshots_its_effective_values(base):
    store.save_model_config(base, {"system_prompt": "Basis"})
    linked = store.clone_model(base, "L", linked=True)
    copy = store.clone_model(linked["ref"], "Kopie von L")
    store.save_model_config(base, {"system_prompt": "Spaeter"})
    assert not copy["linked"] and registry.resolve_model(copy["ref"]).system_prompt == "Basis"


def test_unlinking_materializes_the_effective_values(base):
    store.save_model_config(base, {"system_prompt": "Basis", "web_search": True})
    clone = store.clone_model(base, "L", linked=True)
    store.save_model_config(clone["ref"], {"overrides": ["system_prompt"], "system_prompt": "Eigen"})
    free = store.unlink_clone(clone["ref"])
    assert free["linked"] is False and free["system_prompt"] == "Eigen" and free["web_search"] is True
    store.save_model_config(base, {"system_prompt": "Anders", "web_search": False})
    r = registry.resolve_model(clone["ref"])
    assert r.system_prompt == "Eigen" and r.web_search is True


def test_listing_shows_effective_values(base):
    store.save_model_config(base, {"vision": True, "system_prompt": "P"})
    clone = store.clone_model(base, "L", linked=True)
    cfg = store.list_model_configs()
    mine = next(c for c in cfg if c["ref"] == clone["ref"])
    assert mine["vision"] is True and mine["system_prompt"] == "P"
    assert registry._is_customized(mine)


def test_api_clone_kind_delete_guard_and_unlink(db):
    app = make_app()
    c = client_for(app, ADMIN)
    connection = store.create_connection("C", "http://x/v1", "k")
    base = store.make_base_ref(connection["id"], "m")
    made = c.post("/api/models/clone", json={"ref": base, "name": "V", "linked": True})
    assert made.status_code == 201 and made.json()["linked"] is True
    ref = made.json()["ref"]
    # Das Original mit erbendem Klon laesst sich nicht zuruecksetzen
    denied = c.delete("/api/models/config", params={"ref": base})
    assert denied.status_code == 409 and "V" in denied.json()["error"]
    saved = c.put("/api/models/config", json={"ref": ref, "overrides": ["system_prompt"], "system_prompt": "Eigen"})
    assert saved.status_code == 200 and saved.json()["overrides"] == ["system_prompt"]
    free = c.post("/api/models/unlink", json={"ref": ref})
    assert free.json()["linked"] is False
    assert c.delete("/api/models/config", params={"ref": base}).status_code == 200
    copy = c.post("/api/models/clone", json={"ref": base, "name": "K"})
    assert copy.json()["linked"] is False


def test_linked_clones_keep_their_own_access(db):
    from app.auth import access

    connection = store.create_connection("C", "http://x/v1", "k")
    base = store.make_base_ref(connection["id"], "m")
    clone = store.clone_model(base, "V", linked=True)
    alice = add_user(db, "alice", "user")
    assert not access.can_use_model(alice, clone["ref"])  # privat, bis freigegeben
    store.save_model_config(clone["ref"], {"is_public": True})
    assert access.can_use_model(alice, clone["ref"])
