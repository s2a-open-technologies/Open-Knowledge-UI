# ruff: noqa: F811  (pytest-Fixtures werden importiert und als Argument genutzt)
"""DeepResearch: Werkzeuge, Metadaten, Rechte, Grenzen, Worker-Ausfall."""

import json

import pytest

from app.agent.document_agent import RESEARCH_TOOLS, WORKER_TOOLS, select_tools
from app.agent.tools import research
from app.agent.toolworker import availability
from app.agent.toolworker import client as wc
from app.auth import access
from app.core import runtime
from app.core.database_service import get_db_service
from app.knowledge import service as knowledge
from app.rag import models_runtime as mr
from app.rag.retrieval import RetrievalScope, set_scope
from tests.test_access import add_user
from tests.test_ingest import (  # noqa: F401  (Fixtures)
    FakeDense,
    FakeSparse,
    no_enrichment,
    qd,
    scroll_all,
)

ARTICLE = "Die Förderung beträgt bis zu 40 Prozent der Kosten. " * 20


def page_for(url, **over):
    base = {
        "ok": True,
        "url": url,
        "final_url": url,
        "domain": "example.org",
        "title": "Förderung Wärmepumpe 2026",
        "author": "Eva Muster",
        "published": "2026-03-01",
        "language": "de",
        "http_status": 200,
        "content_type": "text/html",
        "markdown": ARTICLE,
        "truncated": False,
        "content_hash": "h" + str(abs(hash(url)) % 10**8),
    }
    return {**base, **over}


@pytest.fixture(autouse=True)
def fake_models(monkeypatch):
    mr.reset_for_tests()
    monkeypatch.setattr(mr, "get_embedder", lambda spec: FakeDense())
    yield
    mr.reset_for_tests()
    set_scope(None)
    wc.set_override(None, "fetch")


@pytest.fixture
def env(db, qd, no_enrichment, monkeypatch):
    """Recherche-Umgebung: Fake-Qdrant, ein Nutzer, ein Abruf-Worker mit festen Seiten."""
    runtime.state.client = qd
    runtime.state.sparse_embeddings = FakeSparse()
    user = add_user(db, "eva", "user")
    uid = user["id"]
    pages: dict = {}
    calls: list = []

    def transport(method, path, payload, timeout):
        if path == "/health":
            return 200, {"status": "ok", "version": "t", "role": "fetch"}
        calls.append(payload["url"])
        answer = pages.get(payload["url"])
        if isinstance(answer, Exception):
            raise answer
        return 200, answer or {"ok": False, "error": "Die Seite ist nicht erreichbar."}

    wc.set_override(wc.ToolWorkerClient("http://x", "t", transport), "fetch")
    state = research.start_state(user, "sess-1")
    scope = RetrievalScope(user_id=uid, research=state)
    set_scope(scope)
    availability.reset()
    return type("Env", (), {"user": user, "scope": scope, "pages": pages, "calls": calls, "state": state, "qd": qd})


def allow(env, *urls, query="wärmepumpe förderung"):
    for u in urls:
        env.scope.web_urls[u] = query


def test_create_makes_a_private_knowledge_owned_by_the_user(env):
    out = research.research_create("Wärmepumpen-Förderung", "Überblick")
    assert "angelegt" in out
    kb = knowledge.get_knowledge(env.state["kb_id"])
    assert kb["name"] == "Wärmepumpen-Förderung" and kb["kind"] == "local" and not kb["is_public"]
    assert env.qd.collection_exists(kb["collection_name"])
    assert env.state["kb_id"] in access.accessible_knowledge_ids(env.user, "write")
    other = add_user(get_db_service(), "paul", "user")
    assert env.state["kb_id"] not in access.accessible_knowledge_ids(other, "read")
    assert env.scope.created_knowledge == [{"id": kb["id"], "name": "Wärmepumpen-Förderung"}]


def test_create_twice_keeps_one_knowledge(env):
    research.research_create("A")
    again = research.research_create("B")
    assert "existiert bereits" in again
    assert len(knowledge.list_knowledge()) == 2  # Standard + eins


def test_create_needs_the_permission(env, monkeypatch):
    monkeypatch.setattr(research, "has_permission", lambda user, perm: False)
    assert research.research_create("A").startswith("FEHLER")
    assert env.state["kb_id"] is None and len(knowledge.list_knowledge()) == 1


def test_create_rejects_empty_name(env):
    assert research.research_create("   ").startswith("FEHLER")


def test_tools_refuse_without_research_mode(db):
    set_scope(RetrievalScope())
    assert "nicht eingeschaltet" in research.research_create("A")
    assert "nicht eingeschaltet" in research.research_add("https://example.org/")


def test_add_before_create_is_refused(env):
    allow(env, "https://example.org/a")
    assert "research_create" in research.research_add("https://example.org/a")
    assert env.calls == []


def test_add_only_accepts_urls_from_the_search(env):
    research.research_create("A")
    out = research.research_add("https://evil.example/exfil")
    assert "nicht aus den Suchergebnissen" in out
    assert env.calls == []  # nicht einmal der Worker wurde gefragt


def test_add_indexes_the_page_with_full_provenance(env):
    url = "https://example.org/foerderung"
    env.pages[url] = page_for(url)
    allow(env, url)
    research.research_create("Förderung")
    out = research.research_add(url)
    assert "Übernommen (1/15)" in out and "Förderung Wärmepumpe 2026" in out and "Auszug" in out

    kb = knowledge.get_knowledge(env.state["kb_id"])
    chunks = scroll_all(env.qd, kb["collection_name"])
    assert chunks
    for p in chunks:
        meta = p.payload
        assert meta["source_type"] == "web"
        assert meta["web_url"] == url and meta["web_final_url"] == url
        assert meta["web_domain"] == "example.org"
        assert meta["web_title"] == "Förderung Wärmepumpe 2026"
        assert meta["web_author"] == "Eva Muster" and meta["web_published"] == "2026-03-01"
        assert meta["web_language"] == "de" and meta["web_http_status"] == 200
        assert meta["web_content_hash"] and meta["web_fetched_at"]
        assert meta["web_search_query"] == "wärmepumpe förderung"
        assert meta["research_session"] == "sess-1" and meta["fetched_by"] == env.user["id"]
        assert meta["filename"].endswith(".md") and meta["uploaded_by"] == env.user["id"]
        assert "title" in meta  # der Chunk-Titel bleibt ein eigenes Feld

    docs = get_db_service().get_all_documents(kb["row_id"])
    assert len(docs) == 1 and docs[0].uploaded_by == env.user["id"]
    stored = json.loads(docs[0].source_meta)
    assert stored["web_url"] == url and stored["web_content_hash"] == env.pages[url]["content_hash"]
    assert docs[0].markdown_path and "Quelle: " + url in open(docs[0].markdown_path, encoding="utf-8").read()


def test_provenance_survives_a_reindex(env):
    from app.ingest import reindex
    from app.rag import model_settings

    url = "https://example.org/foerderung"
    env.pages[url] = page_for(url)
    allow(env, url)
    research.research_create("Förderung")
    research.research_add(url)
    kb = knowledge.get_knowledge(env.state["kb_id"])
    model_settings.save_specs(mr.ModelSpec("hf", "neues/modell"))
    reindex.reindex_knowledge(kb, env.qd, FakeSparse())
    kb = knowledge.get_knowledge(kb["id"])
    after = scroll_all(env.qd, kb["collection_name"])
    assert after and all(p.payload["web_url"] == url and p.payload["source_type"] == "web" for p in after)


def test_same_url_twice_and_same_content_are_skipped(env):
    a, b = "https://example.org/a", "https://example.org/b"
    env.pages[a] = page_for(a, content_hash="gleich")
    env.pages[b] = page_for(b, content_hash="gleich")
    allow(env, a, b)
    research.research_create("A")
    assert "Übernommen" in research.research_add(a)
    assert "bereits im Recherche-Knowledge" in research.research_add(a)
    assert "denselben Inhalt" in research.research_add(b)
    assert env.calls == [a, b]  # die erste URL wurde nicht noch einmal abgerufen
    kb = knowledge.get_knowledge(env.state["kb_id"])
    assert len(get_db_service().get_all_documents(kb["row_id"])) == 1


def test_page_limit(env):
    env.state["max_pages"] = 2
    urls = [f"https://example.org/{i}" for i in range(3)]
    for u in urls:
        env.pages[u] = page_for(u)
    allow(env, *urls)
    research.research_create("A")
    assert "Übernommen" in research.research_add(urls[0])
    assert "Übernommen (2/2)" in research.research_add(urls[1])
    assert "Limit von 2 Seiten" in research.research_add(urls[2])


def test_refused_page_is_reported_to_the_model(env):
    url = "https://example.org/privat"
    env.pages[url] = {"ok": False, "error": "Diese Adresse ist nicht öffentlich erreichbar und wird nicht abgerufen."}
    allow(env, url)
    research.research_create("A")
    out = research.research_add(url)
    assert out.startswith("FEHLER") and "nicht öffentlich" in out
    kb = knowledge.get_knowledge(env.state["kb_id"])
    assert get_db_service().get_all_documents(kb["row_id"]) == []


def test_worker_down_stops_with_a_clear_message_and_keeps_earlier_pages(env):
    ok, bad = "https://example.org/ok", "https://example.org/bad"
    env.pages[ok] = page_for(ok)
    env.pages[bad] = ConnectionError("weg")
    allow(env, ok, bad)
    research.research_create("A")
    assert "Übernommen" in research.research_add(ok)
    out = research.research_add(bad)
    assert out.startswith("FEHLER") and "Abruf-Worker" in out and "weg" not in out
    kb = knowledge.get_knowledge(env.state["kb_id"])
    assert len(get_db_service().get_all_documents(kb["row_id"])) == 1  # bereits Indexiertes bleibt


def test_excerpt_is_masked_when_a_pii_session_is_active(env, monkeypatch):
    class Session:
        def mask_tool_text(self, text):
            return text.replace("Förderung", "[X]")

    monkeypatch.setattr(research, "get_session", lambda: Session())
    url = "https://example.org/a"
    env.pages[url] = page_for(url)
    allow(env, url)
    research.research_create("A")
    out = research.research_add(url)
    assert "[X]" in out.split("Auszug")[1]


def test_excerpt_is_withheld_when_the_pii_filter_fails(env, monkeypatch):
    from app.chat.pii_session import PIIFilterUnavailable

    class Session:
        def mask_tool_text(self, text):
            raise PIIFilterUnavailable("nicht erreichbar")

    monkeypatch.setattr(research, "get_session", lambda: Session())
    url = "https://example.org/a"
    env.pages[url] = page_for(url)
    allow(env, url)
    research.research_create("A")
    out = research.research_add(url)
    assert "Auszug nicht übergeben" in out and "Förderung beträgt" not in out


def test_slug():
    assert research.slug("Förderung: Wärmepumpe 2026!") == "forderung-warmepumpe-2026.md"
    assert research.slug("") == "seite.md"
    assert research.slug("日本語", "example.org") == "example.org.md"


# ---------- Werkzeugauswahl ----------


class T:
    def __init__(self, name):
        self.name = name


def names(tools):
    return {t.name for t in tools}


ALL = [T(n) for n in ("web_search_tool", "run_pandas", "document_search_tool", "sql_query", "sql_schema",
                      "sql_find_values", "research_create", "research_add", "write_summary")]


def test_research_tools_only_in_research_mode():
    assert not names(select_tools(ALL, True)) & RESEARCH_TOOLS
    assert RESEARCH_TOOLS <= names(select_tools(ALL, True, research=True))


@pytest.mark.parametrize("role", ["pandas", "sql", "fetch"])
def test_tools_of_a_down_worker_are_not_offered(role):
    out = names(select_tools(ALL, True, True, research=True, workers_down=frozenset({role})))
    assert not out & WORKER_TOOLS[role]
    rest = names(select_tools(ALL, True, True, research=True)) - WORKER_TOOLS[role]
    assert rest <= out  # alles andere bleibt


def test_availability_reflects_ping_and_caches(db, monkeypatch):
    availability.reset()
    n = {"pings": 0}

    def transport(method, path, payload, timeout):
        n["pings"] += 1
        return 200, {"status": "ok", "version": "1"}

    wc.set_override(wc.ToolWorkerClient("http://x", "t", transport), "fetch")
    assert availability.available("fetch") and availability.available("fetch")
    assert n["pings"] == 1

    def down(method, path, payload, timeout):
        raise ConnectionError

    availability.reset()
    wc.set_override(wc.ToolWorkerClient("http://x", "t", down), "fetch")
    assert availability.available("fetch") is False


# ---------- Chat-Anbindung ----------


def start(env, payload=None, *, tools=("web_search_tool",), web_blocked=False, user=None):
    from app.chat import service

    scope = RetrievalScope(user_id=env.user["id"])
    out = service._start_research(
        {"research": True, "message": "Recherchiere", **(payload or {})},
        user or env.user,
        "sess-1",
        scope,
        [T(n) for n in tools],
        web_blocked,
    )
    return out, scope


def test_research_off_changes_nothing(env):
    out, scope = start(env, {"research": False})
    assert out is False and scope.research == {}


def test_research_start_sets_state_and_takes_user_urls(env):
    out, scope = start(env, {"message": "Schau auch auf https://example.org/a. und (https://example.org/b)"})
    assert out is True and scope.research["enabled"] and scope.research["max_pages"] == 15
    assert set(scope.web_urls) == {"https://example.org/a", "https://example.org/b"}
    assert set(scope.web_urls.values()) == {"(vom Nutzer genannt)"}


@pytest.mark.parametrize(
    "kwargs,fragment",
    [
        ({"tools": ()}, "Websuche"),
        ({"web_blocked": True}, "SQL- oder externem"),
    ],
)
def test_research_start_refusals(env, kwargs, fragment):
    from app.chat.service import ChatError

    with pytest.raises(ChatError, match=fragment):
        start(env, **kwargs)


def test_research_start_needs_the_permission(env, monkeypatch):
    from app.chat import service
    from app.chat.service import ChatError

    monkeypatch.setattr(service, "has_permission", lambda user, perm: False)
    with pytest.raises(ChatError, match="eigenes Knowledge"):
        start(env)


def test_research_start_refused_when_fetch_worker_is_down(env):
    from app.chat.service import ChatError

    def down(method, path, payload, timeout):
        raise ConnectionError

    wc.set_override(wc.ToolWorkerClient("http://x", "t", down), "fetch")
    availability.reset()
    with pytest.raises(ChatError, match="Abruf-Worker"):
        start(env)


def test_workers_down_only_names_workers_that_are_needed(env):
    from app.chat import service

    def down(method, path, payload, timeout):
        raise ConnectionError

    for role in ("pandas", "sql", "fetch"):
        wc.set_override(wc.ToolWorkerClient("http://x", "t", down), role)
    availability.reset()
    try:
        assert service._workers_down(False, False, False) == frozenset()
        assert service._workers_down(True, False, False) == {"pandas"}
        assert service._workers_down(True, True, True) == {"pandas", "sql", "fetch"}
    finally:
        for role in ("pandas", "sql"):
            wc.set_override(None, role)


def test_search_results_register_their_urls_for_research(env):
    from app.agent.tools.web_search import _format_results

    results = [
        {"title": "A", "url": "https://example.org/a", "content": "x"},
        {"title": "B", "url": "javascript:alert(1)", "content": "y"},
        {"title": "E", "url": "http:///go/v1/abc", "content": "z"},
        {"title": "C", "url": "https://example.org/c"},
        {"title": "D", "url": "https://example.org/d"},
    ]
    _format_results("heizung", results, 4)
    assert env.scope.web_urls == {"https://example.org/a": "heizung", "https://example.org/c": "heizung"}


def test_tool_end_announces_the_new_knowledge_once(env):
    from types import SimpleNamespace

    from app.chat.service import _StreamState

    state = _StreamState.__new__(_StreamState)
    state.scope = env.scope
    env.scope.created_knowledge.append({"id": "k-1", "name": "Thema"})
    fake = SimpleNamespace(
        _close_reasoning=lambda: iter(()), sources_sent=0, tool_calls=[], figures=[],
        unmasking=False, pii_session=SimpleNamespace(pairs=lambda: []),
    )
    events = list(_StreamState._tool_end(SimpleNamespace(**{**fake.__dict__, "scope": env.scope}), {"name": "research_create", "data": {"output": "ok"}}))
    assert {"knowledge_created": {"id": "k-1", "name": "Thema"}} in events
    assert env.scope.created_knowledge == []


# ---------- Quellenanzeige ----------


def test_web_sources_carry_url_and_provenance():
    from langchain_core.documents import Document

    from app.rag.format import format_hits, source_entry

    web = Document(
        page_content="Text",
        metadata={
            "filename": "foerderung.md",
            "web_url": "https://example.org/a",
            "web_title": "Förderung",
            "web_domain": "example.org",
            "web_fetched_at": "2026-12-07T10:00:00+00:00",
        },
    )
    entry = source_entry(web)
    assert entry["url"] == "https://example.org/a" and entry["web_title"] == "Förderung"
    assert entry["domain"] == "example.org" and entry["fetched_at"].startswith("2026-12-07")
    assert "Quelle: Förderung (https://example.org/a, abgerufen 2026-12-07)" in format_hits([web])
    plain = source_entry(Document(page_content="x", metadata={"filename": "a.pdf"}))
    assert "url" not in plain
    assert "Quelle: a.pdf" in format_hits([Document(page_content="x", metadata={"filename": "a.pdf"})])


def test_trailing_slash_does_not_make_another_url(env):
    url = "https://example.org/artikel"
    env.pages["https://example.org/artikel/"] = page_for(url)
    allow(env, url)
    research.research_create("A")
    assert "Übernommen" in research.research_add(url + "/")
    assert "nicht aus den Suchergebnissen" in research.research_add("https://example.org/artikel/x")


def test_search_count_is_capped_in_research_mode(env):
    from app.agent.tools import web_search

    for _ in range(web_search.MAX_RESEARCH_SEARCHES):
        assert web_search._research_search_limit() is None
    stop = web_search._research_search_limit()
    assert "Suchlimit" in stop and "ohne weitere Werkzeuge" in stop


def test_search_count_is_not_capped_outside_research_mode(db):
    from app.agent.tools import web_search

    set_scope(RetrievalScope())
    assert all(web_search._research_search_limit() is None for _ in range(20))


def test_source_of_a_chat_attachment_offers_no_page_preview():
    from langchain_core.documents import Document

    from app.rag.format import source_entry

    meta = {"filename": "a.docx", "file_group_id": "g1"}
    assert source_entry(Document(page_content="x", metadata=meta))["file_group_id"] == "g1"
    assert source_entry(Document(page_content="x", metadata={**meta, "attachment_id": "z"}))["file_group_id"] is None


def test_follow_up_in_the_same_chat_reuses_the_knowledge(env):
    url, url2 = "https://example.org/a", "https://example.org/b"
    env.pages[url], env.pages[url2] = page_for(url), page_for(url2, content_hash="h2")
    allow(env, url, url2)
    research.research_create("Förderung")
    research.research_add(url)
    first = env.state["kb_id"]

    # Folgefrage: neuer Request, derselbe Chat
    state = research.start_state(env.user, "sess-1")
    assert state["kb_id"] == first and state["kb_name"] == "Förderung" and url in state["pages"]
    env.scope.research.clear()
    env.scope.research.update(state)
    assert "existiert bereits" in research.research_create("Anderer Name")
    assert "Übernommen (1/15)" in research.research_add(url2)  # zaehlt je Anfrage neu
    assert "bereits" in research.research_add(url)  # alte Seite wird nicht doppelt abgelegt
    assert len(knowledge.list_knowledge()) == 2


def test_other_chat_or_user_starts_a_new_knowledge(env):
    url = "https://example.org/a"
    env.pages[url] = page_for(url)
    allow(env, url)
    research.research_create("Förderung")
    research.research_add(url)
    assert research.start_state(env.user, "sess-2")["kb_id"] is None
    other = add_user(get_db_service(), "paul", "user")
    assert research.start_state(other, "sess-1")["kb_id"] is None


def test_deleted_knowledge_is_not_resumed(env):
    url = "https://example.org/a"
    env.pages[url] = page_for(url)
    allow(env, url)
    research.research_create("Förderung")
    research.research_add(url)
    knowledge.delete_knowledge(env.state["kb_id"])
    assert research.start_state(env.user, "sess-1")["kb_id"] is None


def pdf_page(url, data=b"%PDF-1.7 fake", **over):
    import base64
    import hashlib

    return page_for(
        url,
        title="Foerderrichtlinie",
        content_type="application/pdf",
        markdown="",
        pdf=base64.b64encode(data).decode("ascii"),
        content_hash=hashlib.sha256(data).hexdigest(),
        **over,
    )


def test_pdf_goes_through_the_upload_pipeline_with_provenance(env, monkeypatch):
    from app.ingest.pipeline import DocumentIngestion
    from app.core.models import UserDocument

    seen = {}

    def fake_load(self, file_path, extension, table_sink=None):
        seen["ext"], seen["name"] = extension, file_path.rsplit("/", 1)[-1]
        return "# Richtlinie\n\nFoerderung von Waermepumpen bis zu 70 Prozent."

    monkeypatch.setattr(DocumentIngestion, "_load_markdown", fake_load)
    url = "https://example.org/foerderung.pdf"
    env.pages[url] = pdf_page(url)
    allow(env, url)
    research.research_create("Förderung")
    out = research.research_add(url)
    assert out.startswith("PDF übernommen (1/15)") and "Foerderrichtlinie" in out
    assert seen == {"ext": ".pdf", "name": "foerderrichtlinie.pdf"}

    kb = knowledge.get_knowledge(env.state["kb_id"])
    chunks = scroll_all(env.qd, kb["collection_name"])
    assert chunks and all(c.payload["web_url"] == url and c.payload["web_content_hash"] for c in chunks)
    with get_db_service().session_scope(commit=False) as db:
        doc = db.query(UserDocument).filter_by(knowledge_id=kb["row_id"]).one()
        assert doc.filename == "foerderrichtlinie.pdf" and doc.uploaded_by == env.user["id"]
        assert json.loads(doc.source_meta)["research_session"] == "sess-1"
    # Folgefrage findet das Knowledge ueber den PDF-Eintrag und kennt die Seite
    again = research.start_state(env.user, "sess-1")
    assert again["kb_id"] == kb["id"] and url in again["pages"]


def test_unreadable_pdf_is_reported_and_nothing_is_marked_done(env, monkeypatch):
    from app.ingest.pipeline import DocumentIngestion

    monkeypatch.setattr(DocumentIngestion, "_load_markdown", lambda *a, **k: "")
    url = "https://example.org/leer.pdf"
    env.pages[url] = pdf_page(url)
    allow(env, url)
    research.research_create("A")
    assert research.research_add(url).startswith("FEHLER")
    assert url not in env.state["pages"]


def test_taken_pages_become_numbered_sources_so_citations_are_clickable(env):
    url, url2 = "https://example.org/a", "https://example.org/b"
    env.pages[url], env.pages[url2] = page_for(url), page_for(url2, content_hash="h2", title="Zweite Seite")
    allow(env, url, url2)
    research.research_create("Förderung")
    first = research.research_add(url)
    second = research.research_add(url2)
    assert "als Quelle [1]" in first and "als Quelle [2]" in second

    sources = env.scope.sources
    assert [s["n"] for s in sources] == [1, 2]
    one = sources[0]
    assert one["url"] == url and one["domain"] == "example.org" and one["web_title"] == "Förderung Wärmepumpe 2026"
    assert one["knowledge"] == "Förderung" and one["snippet"]
    assert one["file_group_id"] is None  # eine Webseite hat keine Seitenvorschau


def test_pdf_source_is_numbered_too(env, monkeypatch):
    from app.ingest.pipeline import DocumentIngestion

    monkeypatch.setattr(DocumentIngestion, "_load_markdown", lambda *a, **k: "# R\n\nText genug zum Indexieren.")
    url = "https://example.org/r.pdf"
    env.pages[url] = pdf_page(url)
    allow(env, url)
    research.research_create("A")
    assert "als Quelle [1]" in research.research_add(url)
    assert env.scope.sources[0]["filename"].endswith(".pdf") and env.scope.sources[0]["url"] == url
