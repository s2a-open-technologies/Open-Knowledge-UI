"""Websuche: Anbieter SearXNG, Brave und Tavily (nachgestellte Antworten, keine echten Aufrufe)."""

import pytest
import requests

from app.agent.tools import search_providers, web_access
from app.core.settings_service import SettingsService
from tests.test_access import add_user, client_for, make_app
from tests.test_web_and_vision import set_settings

ADMIN = {"id": 1, "role": "admin", "username": "admin"}
PII = "http://pii:9500/api/v1/sanitize"


class _Response:
    def __init__(self, status, payload):
        self.status_code, self._payload = status, payload

    def json(self):
        return self._payload


@pytest.fixture
def calls(monkeypatch):
    """Faengt die HTTP-Aufrufe ab; ``calls.answer`` legt Status und Antwort fest."""

    class Calls(list):
        answer = (200, {})

    seen = Calls()

    def fake(method):
        def call(url, **kwargs):
            seen.append((method, url, kwargs))
            return _Response(*seen.answer)

        return call

    monkeypatch.setattr(requests, "get", fake("GET"))
    monkeypatch.setattr(requests, "post", fake("POST"))
    return seen


def test_brave_request_and_results(calls):
    calls.answer = (200, {"web": {"results": [{"title": "T", "url": "https://a.de", "description": "D", "page_age": "2026-01-02"}]}})
    got = search_providers.search({"provider": "brave", "key": "bk"}, "frage " * 100, 50, None)
    method, url, kw = calls[0]
    assert method == "GET" and url == "https://api.search.brave.com/res/v1/web/search"
    assert kw["headers"]["X-Subscription-Token"] == "bk" and kw["allow_redirects"] is False
    assert kw["params"]["count"] == 20 and kw["params"]["country"] == "DE" and "search_lang" not in kw["params"]
    assert len(kw["params"]["q"]) <= 400 and len(kw["params"]["q"].split()) <= 50
    assert got == [{"title": "T", "url": "https://a.de", "content": "D", "publishedDate": "2026-01-02"}]


def test_tavily_request_and_results(calls):
    calls.answer = (200, {"results": [{"title": "T", "url": "https://a.de", "content": "C", "published_date": None}]})
    got = search_providers.search({"provider": "tavily", "key": "tk"}, "frage", 50, None)
    method, url, kw = calls[0]
    assert method == "POST" and url == "https://api.tavily.com/search"
    assert kw["headers"]["Authorization"] == "Bearer tk" and kw["allow_redirects"] is False
    assert kw["json"]["query"] == "frage" and kw["json"]["max_results"] == 20
    assert got == [{"title": "T", "url": "https://a.de", "content": "C", "publishedDate": None}]


@pytest.mark.parametrize("status,word", [(401, "Key"), (403, "Key"), (429, "Kontingent"), (500, "HTTP 500")])
def test_errors_are_plain_text_without_key(calls, status, word):
    calls.answer = (status, {"error": "bk"})
    with pytest.raises(search_providers.SearchError) as e:
        search_providers.search({"provider": "brave", "key": "geheimer-key"}, "x", 5, None)
    assert word in str(e.value) and "geheimer-key" not in str(e.value)


def test_availability_follows_the_active_provider(db):
    set_settings(db, PII_FILTER_URL=PII, SEARCH_SEARXNG_URL="http://sx:8080")
    assert web_access.web_search_available() is True
    set_settings(db, SEARCH_PROVIDER="brave")
    assert web_access.web_search_available() is False  # kein Key
    set_settings(db, SEARCH_BRAVE_API_KEY="bk")
    assert web_access.web_search_available() is True
    assert web_access.build_web_search_tool().name == "web_search_tool"
    set_settings(db, SEARCH_PROVIDER="tavily")
    assert web_access.web_search_available() is False


def test_tool_uses_the_active_provider(db, calls):
    set_settings(db, PII_FILTER_URL="", SEARCH_ALLOW_UNMASKED="true", SEARCH_PROVIDER="tavily", SEARCH_TAVILY_API_KEY="tk")
    calls.answer = (200, {"results": [{"title": "Treffer", "url": "https://a.de", "content": "C"}]})
    out = web_access.build_web_search_tool().invoke({"query": "frage"})
    assert "Treffer" in out and "   URL: https://a.de" in out.splitlines()
    calls.answer = (429, {})
    assert web_access.build_web_search_tool().invoke({"query": "frage"}).startswith("FEHLER:")


def test_admin_api_keeps_keys_secret(db, calls):
    app = make_app()
    admin = client_for(app, ADMIN)
    base = {"provider": "brave", "url": "http://sx:8080"}
    r = admin.put("/api/admin/tools", json={"search": {**base, "brave_api_key": "bk-geheim"}})
    assert r.status_code == 200, r.text
    got = r.json()["search"]
    assert got["provider"] == "brave" and got["has_brave_key"] is True and got["has_tavily_key"] is False
    assert "bk-geheim" not in r.text
    with db.session_scope(commit=False) as session:
        assert SettingsService(session).get("SEARCH_BRAVE_API_KEY") == "bk-geheim"

    # Wechsel und leeres Feld behalten den Key
    admin.put("/api/admin/tools", json={"search": {**base, "provider": "searxng", "brave_api_key": ""}})
    assert admin.get("/api/admin/tools").json()["search"]["has_brave_key"] is True
    # Testen nutzt den gespeicherten Key
    calls.answer = (200, {"web": {"results": []}})
    t = admin.post("/api/admin/tools/test", json={"kind": "search", "values": {**base, "brave_api_key": ""}})
    assert t.status_code == 200, t.text
    assert calls[-1][2]["headers"]["X-Subscription-Token"] == "bk-geheim"

    admin.put("/api/admin/tools", json={"search": {**base, "clear_brave_key": True}})
    assert admin.get("/api/admin/tools").json()["search"]["has_brave_key"] is False
    assert admin.put("/api/admin/tools", json={"search": {"provider": "bing"}}).status_code == 400
    editor = client_for(app, add_user(db, "ed", "editor"))
    assert editor.put("/api/admin/tools", json={"search": base}).status_code == 403
