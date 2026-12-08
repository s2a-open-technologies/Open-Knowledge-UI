import pytest

from app.llm import connections as store


@pytest.fixture
def conn(db):
    return store.create_connection("LiteLLM", "http://litellm:4000/v1/", "sk-geheim")


def test_default_connection_seeded_from_legacy_settings(db):
    items = store.list_connections()
    assert [c["name"] for c in items] == ["Standard"]
    assert items[0]["base_url"] == "http://localhost:11434/v1"


def test_base_url_is_normalized_and_key_is_never_listed(conn):
    assert conn["base_url"] == "http://litellm:4000/v1"
    assert conn["has_key"] is True
    assert "api_key" not in conn
    assert all("api_key" not in c for c in store.list_connections())
    assert store.get_connection(conn["id"], with_key=True)["api_key"] == "sk-geheim"


def test_update_keeps_key_when_blank(conn):
    store.update_connection(conn["id"], name="Neu", api_key="")
    full = store.get_connection(conn["id"], with_key=True)
    assert (full["name"], full["api_key"]) == ("Neu", "sk-geheim")
    store.update_connection(conn["id"], api_key="sk-neu")
    assert store.get_connection(conn["id"], with_key=True)["api_key"] == "sk-neu"


@pytest.mark.parametrize(
    "ref,expected",
    [
        ("base:3:org/model:tag", ("base", 3, "org/model:tag")),
        ("clone:7", ("clone", 7, None)),
    ],
)
def test_parse_ref(ref, expected):
    assert store.parse_ref(ref) == expected


@pytest.mark.parametrize("ref", ["", "base:x:m", "base:1:", "clone:abc", "foo:1"])
def test_parse_ref_rejects_garbage(ref):
    with pytest.raises(ValueError):
        store.parse_ref(ref)


def test_sanitize_params_drops_empty_and_validates():
    assert store.sanitize_params(
        {"temperature": "0.7", "top_k": "", "max_tokens": None, "thinking": "high"}
    ) == {"temperature": 0.7, "thinking": "high"}
    for bad in (
        {"temperature": 5},
        {"top_p": "x"},
        {"thinking": "irgendwie"},
        {"foo": 1},
    ):
        with pytest.raises(ValueError):
            store.sanitize_params(bad)


def test_base_model_config_is_created_on_save_and_reset_by_delete(conn):
    ref = store.make_base_ref(conn["id"], "qwen")
    assert store.get_model_config(ref) is None

    saved = store.save_model_config(
        ref,
        {
            "system_prompt": " Antworte knapp. ",
            "params": {"temperature": 0.3},
            "knowledge_ids": ["kb-2", "kb-1", "kb-2"],
            "visible": False,
        },
    )
    assert saved["system_prompt"] == "Antworte knapp."
    assert saved["params"] == {"temperature": 0.3}
    assert saved["knowledge_ids"] == ["kb-1", "kb-2"]
    assert saved["visible"] is False and saved["is_clone"] is False

    # zweites Speichern aktualisiert dieselbe Zeile
    store.save_model_config(ref, {"system_prompt": "Anders"})
    assert len(store.list_model_configs()) == 1
    assert store.get_model_config(ref)["system_prompt"] == "Anders"

    assert store.delete_model_config(ref) is True
    assert store.get_model_config(ref) is None


def test_clone_copies_config_and_is_independent(conn):
    base = store.make_base_ref(conn["id"], "qwen")
    store.save_model_config(
        base,
        {"system_prompt": "Juristisch", "params": {"top_p": 0.5}, "knowledge_ids": ["kb-3"]},
    )
    clone = store.clone_model(base, "Qwen Recht")

    assert clone["is_clone"] and clone["ref"] == f"clone:{clone['id']}"
    assert (clone["name"], clone["base_model"]) == ("Qwen Recht", "qwen")
    assert (clone["system_prompt"], clone["params"], clone["knowledge_ids"]) == (
        "Juristisch",
        {"top_p": 0.5},
        ["kb-3"],
    )

    store.save_model_config(
        clone["ref"], {"system_prompt": "Nur Klon", "name": "Umbenannt"}
    )
    assert store.get_model_config(base)["system_prompt"] == "Juristisch"
    assert store.get_model_config(clone["ref"])["name"] == "Umbenannt"


def test_clone_of_clone_keeps_original_base_model(conn):
    first = store.clone_model(store.make_base_ref(conn["id"], "qwen"), "A")
    second = store.clone_model(first["ref"], "B")
    assert second["base_model"] == "qwen" and second["connection_id"] == conn["id"]


def test_delete_connection_removes_configs_and_clears_default(conn):
    ref = store.make_base_ref(conn["id"], "qwen")
    store.save_model_config(ref, {"system_prompt": "x"})
    store.clone_model(ref, "Klon")
    store.set_default_model(ref)

    assert store.delete_connection(conn["id"]) is True
    assert store.list_model_configs() == []
    assert store.get_default_model() == ""
    assert store.delete_connection(conn["id"]) is False


def test_remove_knowledge_from_models(conn):
    ref = store.make_base_ref(conn["id"], "qwen")
    store.save_model_config(ref, {"knowledge_ids": ["kb-1", "kb-2"]})
    other = store.make_base_ref(conn["id"], "llama")
    store.save_model_config(other, {"knowledge_ids": ["kb-2"]})

    store.remove_knowledge_from_models("kb-2")

    assert store.get_model_config(ref)["knowledge_ids"] == ["kb-1"]
    assert store.get_model_config(other)["knowledge_ids"] is None


def test_base_model_alias_is_saved_shown_and_clearable(conn, monkeypatch):
    from app.llm import registry

    monkeypatch.setattr(
        registry, "fetch_remote_models", lambda c, force=False: ["qwen-122b"]
    )
    ref = store.make_base_ref(conn["id"], "qwen-122b")

    store.save_model_config(ref, {"name": "  Hausmodell  "})
    listed = {m["ref"]: m for m in registry.list_models()["models"]}
    assert (
        listed[ref]["name"] == "Hausmodell" and listed[ref]["model_id"] == "qwen-122b"
    )
    assert listed[ref]["customized"] is True
    assert registry.resolve_model(ref).display_name == "Hausmodell"
    assert (
        registry.resolve_model(ref).model_id == "qwen-122b"
    )  # an den Endpoint geht die Original-ID

    store.save_model_config(ref, {"name": ""})  # Alias entfernen
    assert registry.list_models()["models"][0]["name"] == "qwen-122b"


def test_clone_keeps_a_name_even_if_cleared(conn):
    clone = store.clone_model(store.make_base_ref(conn["id"], "m"), "Eigener")
    store.save_model_config(clone["ref"], {"name": " "})
    assert store.get_model_config(clone["ref"])["name"] == "Eigener"


# --- Kontextfenster aus dem Modell -------------------------------------------------------------
@pytest.mark.parametrize(
    "entry,expected",
    [
        ({"id": "a", "max_model_len": 131072}, 131072),  # vLLM
        ({"id": "a", "context_length": 32000}, 32000),  # OpenRouter, LiteLLM
        ({"id": "a", "max_context_length": 8192}, 8192),  # LM Studio
        ({"id": "a", "context_window": 4096.0}, 4096),
        ({"id": "a"}, None),
        ({"id": "a", "max_model_len": 0}, None),
        ({"id": "a", "max_model_len": True}, None),
        ({"id": "a", "max_model_len": "gross"}, None),
    ],
)
def test_context_is_read_from_the_models_entry(entry, expected):
    from app.llm import registry

    assert registry.context_from_entry(entry) == expected


class _Resp:
    status_code = 200

    def __init__(self, data):
        self._data = data

    def json(self):
        return {"data": self._data}


def _endpoint(monkeypatch, data):
    from app.llm import registry

    monkeypatch.setattr(registry, "reject_link_local", lambda *a, **k: None)
    monkeypatch.setattr(registry.requests, "get", lambda *a, **k: _Resp(data))
    registry.clear_caches()


def test_new_connection_stores_the_reported_context_as_num_ctx(db, monkeypatch):
    from app.llm import registry

    _endpoint(
        monkeypatch,
        [
            {"id": "gross", "max_model_len": 131072},
            {"id": "klein", "context_length": 8192},
            {"id": "unbekannt"},
        ],
    )
    c = store.create_connection("vLLM", "http://vllm.lan/v1", "k")
    assert registry.apply_discovered_contexts(c["id"]) == 2
    params = lambda m: (store.get_model_config(store.make_base_ref(c["id"], m)) or {}).get("params")  # noqa: E731
    assert params("gross") == {"num_ctx": 131072}
    assert params("klein") == {"num_ctx": 8192}
    assert params("unbekannt") in (None, {})  # nichts gemeldet: globaler Default bleibt


def test_own_num_ctx_and_other_params_are_kept(db, monkeypatch):
    from app.llm import registry

    _endpoint(monkeypatch, [{"id": "m1", "max_model_len": 1000}, {"id": "m2", "max_model_len": 2000}])
    c = store.create_connection("vLLM", "http://vllm.lan/v1", "k")
    store.save_model_config(store.make_base_ref(c["id"], "m1"), {"params": {"num_ctx": 777}})
    store.save_model_config(store.make_base_ref(c["id"], "m2"), {"params": {"temperature": 0.3}})
    assert registry.apply_discovered_contexts(c["id"]) == 1
    assert store.get_model_config(store.make_base_ref(c["id"], "m1"))["params"] == {"num_ctx": 777}
    assert store.get_model_config(store.make_base_ref(c["id"], "m2"))["params"] == {
        "temperature": 0.3,
        "num_ctx": 2000,
    }


def test_unreachable_or_non_llm_connections_are_no_error(db, monkeypatch):
    from app.llm import registry

    monkeypatch.setattr(registry, "reject_link_local", lambda *a, **k: None)

    def boom(*a, **k):
        raise registry.requests.exceptions.ConnectionError("weg")

    monkeypatch.setattr(registry.requests, "get", boom)
    registry.clear_caches()
    c = store.create_connection("weg", "http://weg.lan/v1", "k")
    assert registry.apply_discovered_contexts(c["id"]) == 0
    tei = store.create_connection("TEI", "http://tei.lan", "", kind="tei")
    assert registry.apply_discovered_contexts(tei["id"]) == 0
    assert registry.apply_discovered_contexts(99999) == 0


def test_a_switched_off_model_cannot_be_resolved_and_is_no_default(conn):
    from app.llm import registry

    ref = store.make_base_ref(conn["id"], "qwen")
    assert registry.resolve_model(ref).model_id == "qwen"
    store.save_model_config(ref, {"visible": False})
    with pytest.raises(registry.ModelUnavailableError, match="deaktiviert"):
        registry.resolve_model(ref)
    store.set_default_model(ref)
    assert registry.default_model_ref() != ref  # abgeschaltetes Standardmodell gilt als nicht gesetzt
    store.save_model_config(ref, {"visible": True})
    assert registry.resolve_model(ref).model_id == "qwen"
