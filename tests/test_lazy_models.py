"""Modelle (Embedding, Reranking, BM25) laden erst beim Gebrauch, nie beim Start."""

import pytest

from app.rag import models_runtime, sparse


@pytest.fixture
def no_model_may_load(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("beim Start darf kein Modell geladen werden")

    monkeypatch.setattr(models_runtime, "_load", boom)
    monkeypatch.setattr(sparse.SparseRouter, "for_language", boom)


def test_load_resources_loads_no_model(db, no_model_may_load):
    from app.agent.resources import load_resources
    from app.core import runtime

    load_resources(
        qdrant_client=object(),
        collection_name="open_knowledge_ui",
        data_dir="data",
        summaries_dir="data/summaries",
    )
    assert isinstance(runtime.state.sparse_embeddings, sparse.SparseRouter)


def test_startup_has_no_model_preparation():
    import app
    from app.rag import model_settings

    assert not hasattr(app, "_prepare_models")
    assert not hasattr(model_settings, "prepare")


def test_sparse_encoder_is_created_on_first_use(monkeypatch):
    created = []

    class Fake:
        def __init__(self, model_name, language):
            created.append(language)

    import langchain_qdrant

    monkeypatch.setattr(langchain_qdrant, "FastEmbedSparse", Fake)
    router = sparse.SparseRouter()
    assert created == []
    router.for_language("german")
    router.for_language("german")
    assert created == ["german"]
