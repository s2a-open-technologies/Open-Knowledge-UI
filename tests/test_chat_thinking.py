"""Denkstufe im Chat: Auswahl gilt nur fuer die Frage, ohne Auswahl bleibt es beim Modell."""

import pytest
from pydantic import ValidationError

from app.api.schemas.chat import ChatMessage
from app.chat import service
from app.llm import connections as store
from app.llm import registry
from tests.test_access import client_for
from tests.web import make_app

ADMIN = {"id": 1, "role": "admin", "username": "admin"}


@pytest.fixture
def ref(db, monkeypatch):
    monkeypatch.setattr(registry, "fetch_remote_models", lambda c, force=False: ["m1"])
    conn = store.create_connection("C", "http://127.0.0.1:9/v1", "k")
    return store.make_base_ref(conn["id"], "m1")


def thinking(ref, chosen=None):
    resolved, *_ = service._resolve_chat_model(ADMIN, ref, chosen)
    return resolved.params.get("thinking")


def test_without_a_choice_the_model_setting_stays(ref):
    assert thinking(ref) is None  # nichts gesetzt: globaler Standard greift spaeter in build_chat_llm
    store.save_model_config(ref, {"params": {"thinking": "low"}})
    assert thinking(ref) == "low"
    assert thinking(ref, "") == "low"


def test_the_chat_choice_wins_for_this_question_only(ref):
    store.save_model_config(ref, {"params": {"thinking": "low"}})
    assert thinking(ref, "high") == "high"
    assert thinking(ref, "none") == "none"
    assert thinking(ref) == "low"  # nichts wurde gespeichert
    assert registry.resolve_model(ref).params["thinking"] == "low"


def test_message_schema_normalises_and_rejects_levels():
    assert ChatMessage(stream_id="s", thinking=" High ").thinking == "high"
    assert ChatMessage(stream_id="s", thinking="").thinking is None
    assert ChatMessage(stream_id="s").thinking is None
    with pytest.raises(ValidationError):
        ChatMessage(stream_id="s", thinking="extrem")


def test_model_list_tells_the_chat_what_the_model_uses(ref, db):
    app = make_app()
    user = client_for(app, ADMIN)
    entry = next(m for m in user.get("/api/models").json()["models"] if m["ref"] == ref)
    assert entry["thinking"] == "none"  # globaler Standard
    store.save_model_config(ref, {"params": {"thinking": "medium"}})
    entry = next(m for m in user.get("/api/models").json()["models"] if m["ref"] == ref)
    assert entry["thinking"] == "medium"
