from app.core import runtime
from app.core.runtime import MAX_PARALLEL_INGESTIONS, IngestionRegistry


def test_different_knowledges_run_in_parallel_same_one_is_refused():
    reg = IngestionRegistry()
    assert reg.start("a") is None
    assert reg.start("b") is None  # anderes Knowledge blockiert nicht
    assert reg.start("a")  # dasselbe Knowledge: Ablehnung mit Text
    assert reg.active() == ["a", "b"]
    assert reg.is_active("a") and reg.any_active(["x", "b"])
    reg.finish("a")
    assert not reg.is_active("a") and reg.start("a") is None


def test_limit_of_parallel_runs():
    reg = IngestionRegistry()
    for i in range(MAX_PARALLEL_INGESTIONS):
        assert reg.start(f"k{i}") is None
    assert "bereits" in reg.start("extra")
    reg.finish("k0")
    assert reg.start("extra") is None


def test_status_endpoint_lists_active_knowledges(db):
    from tests.test_access import add_user, client_for
    from tests.web import make_app

    runtime.state.ingestions = IngestionRegistry()
    runtime.state.ingestions.start("kb-1")
    runtime.state.ingestions.start("kb-2")
    admin = add_user(db, "adm", "admin")
    body = client_for(make_app(), admin).get("/api/ingestion-status").json()
    assert body["is_ingesting"] is True
    assert body["knowledge_ids"] == ["kb-1", "kb-2"]
    runtime.state.ingestions = IngestionRegistry()
