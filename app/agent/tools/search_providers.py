# SPDX-FileCopyrightText: 2026 S2A Open Technologies gGmbH
# SPDX-License-Identifier: AGPL-3.0-or-later

"""
Anbieter der Websuche: SearXNG (selbst betrieben), Brave und Tavily (mit API-Key).

Jeder liefert Treffer in derselben Form (``title``, ``url``, ``content``, ``publishedDate``). Die Anfrage ist hier
schon maskiert. Bei Anbietern mit Key steht die Adresse fest und Weiterleitungen werden nicht verfolgt, damit der
Key nirgends sonst ankommt. Fehlermeldungen nennen nie den Key.
"""

import random

import requests

PROVIDERS = ("searxng", "brave", "tavily")
LABELS = {"searxng": "SearXNG", "brave": "Brave", "tavily": "Tavily"}
BRAVE_URL = "https://api.search.brave.com/res/v1/web/search"
TAVILY_URL = "https://api.tavily.com/search"
TIMEOUT_S = 10.0
MAX_KEYED_RESULTS = 20
MAX_QUERY_CHARS = 400
MAX_QUERY_WORDS = 50

# Realistische Browser User-Agent Rotation (nur SearXNG: dessen Bot-Schutz verlangt Browser-Header)
_BROWSER_UAS = [
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Safari/605.1.15",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
]


class SearchError(Exception):
    """Meldung im Klartext fuer Modell und Oberflaeche."""


def _browser_headers() -> dict:
    return {
        "User-Agent": random.choice(_BROWSER_UAS),
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
        "Accept-Language": "de-DE,de;q=0.9,en-US;q=0.8,en;q=0.7",
        "Accept-Encoding": "gzip, deflate, br",
        "Connection": "keep-alive",
        "Upgrade-Insecure-Requests": "1",
        "Sec-Fetch-Dest": "document",
        "Sec-Fetch-Mode": "navigate",
        "Sec-Fetch-Site": "none",
        "Sec-Fetch-User": "?1",
        "Cache-Control": "max-age=0",
    }


def is_configured(cfg: dict) -> bool:
    """SearXNG braucht eine Adresse, die anderen einen Key."""
    return bool(cfg.get("url") if cfg.get("provider") == "searxng" else cfg.get("key"))


def _shorten(query: str) -> str:
    return " ".join(query.split()[:MAX_QUERY_WORDS])[:MAX_QUERY_CHARS]


def _json(label: str, response) -> dict:
    status = response.status_code
    if status in (401, 403) and label != "SearXNG":
        raise SearchError(f"{label} hat den API-Key abgelehnt (HTTP {status}).")
    if status in (429, 432, 433) and label != "SearXNG":
        raise SearchError(f"{label}: Kontingent oder Anfragelimit erreicht (HTTP {status}).")
    if status != 200:
        raise SearchError(f"{label} antwortet mit HTTP {status}.")
    try:
        data = response.json()
    except ValueError:
        raise SearchError(f"{label}: Die Antwort ist kein gültiges JSON.") from None
    return data if isinstance(data, dict) else {}


def _result(item: dict, content: str, date: str) -> dict:
    return {
        "title": item.get("title") or "Ohne Titel",
        "url": item.get("url") or "",
        "content": item.get(content) or "",
        "publishedDate": item.get(date),
    }


def _searxng(cfg: dict, query: str, count: int, categories: str | None) -> list[dict]:
    data = _json(
        "SearXNG",
        requests.get(
            f"{cfg['url'].rstrip('/')}/search",
            params={"q": query, "format": "json", "categories": categories or cfg.get("categories") or "general", "pageno": 1},
            headers=_browser_headers(),
            timeout=TIMEOUT_S,
        ),
    )
    return data.get("results") or []


def _brave(cfg: dict, query: str, count: int, categories: str | None) -> list[dict]:
    data = _json(
        "Brave",
        requests.get(
            BRAVE_URL,
            # Land, aber keine Sprache: englische Suchen sollen auch Treffer liefern
            params={"q": _shorten(query), "count": min(count, MAX_KEYED_RESULTS), "country": "DE", "text_decorations": "false"},
            headers={"Accept": "application/json", "X-Subscription-Token": cfg["key"]},
            timeout=TIMEOUT_S,
            allow_redirects=False,
        ),
    )
    return [_result(r, "description", "page_age") for r in (data.get("web") or {}).get("results") or []]


def _tavily(cfg: dict, query: str, count: int, categories: str | None) -> list[dict]:
    data = _json(
        "Tavily",
        requests.post(
            TAVILY_URL,
            json={"query": _shorten(query), "max_results": min(count, MAX_KEYED_RESULTS), "include_published_date": True},
            headers={"Authorization": f"Bearer {cfg['key']}"},
            timeout=TIMEOUT_S,
            allow_redirects=False,
        ),
    )
    return [_result(r, "content", "published_date") for r in data.get("results") or []]


def search(cfg: dict, query: str, count: int, categories: str | None) -> list[dict]:
    """Sucht beim Anbieter ``cfg['provider']``; wirft ``SearchError``."""
    provider = cfg.get("provider") or "searxng"
    label = LABELS.get(provider, provider)
    run = {"searxng": _searxng, "brave": _brave, "tavily": _tavily}.get(provider)
    if run is None or not is_configured(cfg):
        raise SearchError(f"Die Websuche ({label}) ist nicht eingerichtet (Administration › Tools).")
    try:
        return run(cfg, query, count, categories)
    except requests.exceptions.Timeout:
        raise SearchError(f"{label} hat nicht rechtzeitig geantwortet ({int(TIMEOUT_S)} Sekunden).") from None
    except requests.exceptions.RequestException as e:
        raise SearchError(f"Verbindung zu {label} fehlgeschlagen ({type(e).__name__}).") from None
