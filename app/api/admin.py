# Open Knowledge UI - A privacy-focused, self-hosted RAG system
# SPDX-FileCopyrightText: 2026 S2A Open Technologies gGmbH
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 S2A Open Technologies gGmbH
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the
# GNU Affero General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# along with this program. If not, see <https://www.gnu.org/licenses/>.

"""Admin-Einstellungen: Embedding, Werkzeuge, Anmeldung, Compaction, Agent-Verhalten, Tool-Worker, Audit-Log."""

from logging import getLogger

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from app.agent.tools.search_providers import PROVIDERS
from app.api.common import as_int, public_base_url
from app.api.errors import fail, internal_error
from app.api.schemas.admin import (
    AuditEvents,
    AuthTest,
    EmbeddingSave,
    ModelTest,
    SettingsPatch,
    ToolsSave,
    ToolsTest,
)
from app.api.schemas.common import Loose
from app.auth.auth import AuditViewer, SettingsAdmin
from app.core.database_service import get_db_service
from app.core.device import torch_device
from app.core.settings_service import SettingsService
from app.core.validation import parse_number
from app.knowledge.service import list_knowledge
from app.llm import connections as store
from app.llm import registry
from app.rag import model_settings
from app.core.netguard import BlockedTargetError, reject_link_local

router = APIRouter(prefix="/api", tags=["admin"])
logger = getLogger(__name__)


@router.get("/admin/audit", response_model=AuditEvents)
def admin_audit(
    _user: AuditViewer,
    limit: str | None = None,
    offset: str | None = None,
    action: str | None = None,
):
    """Neueste Protokolleinträge (Anmeldungen, Verwaltung, Freigaben)."""
    from app.auth import audit

    return {
        "events": audit.list_events(
            limit=as_int(limit) or 100,
            offset=as_int(offset) or 0,
            action=action or None,
        )
    }


INGEST_FIELDS = {
    "chunk_size": ("INGEST_CHUNK_SIZE", int, (200, 4000)),
    "chunk_overlap": ("INGEST_CHUNK_OVERLAP", int, (0, 1000)),
    "keep_original": ("INGEST_KEEP_ORIGINAL", bool, None),
    "index_enabled": ("INGEST_INDEX_ENABLED", bool, None),
    "bm25_language": ("BM25_LANGUAGE", str, None),
    "docling_concurrency": ("DOCLING_CONCURRENCY", int, (1, 8)),
    "docling_idle_minutes": ("DOCLING_IDLE_UNLOAD_MINUTES", int, (0, 1440)),
}


MODEL_SUGGESTIONS = {
    "embedding": [
        "BAAI/bge-m3",
        "intfloat/multilingual-e5-large",
        "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
    ],
    "reranker": ["BAAI/bge-reranker-v2-m3", "BAAI/bge-reranker-base"],
}


def _ingest_values() -> dict:
    from app.rag import sparse as sparse_lang

    with get_db_service().session_scope(commit=False) as db:
        s = SettingsService(db)
        return {
            "chunk_size": s.get_int("INGEST_CHUNK_SIZE", 1000),
            "chunk_overlap": s.get_int("INGEST_CHUNK_OVERLAP", 150),
            "keep_original": s.get_bool("INGEST_KEEP_ORIGINAL", False),
            "index_enabled": s.get_bool("INGEST_INDEX_ENABLED", True),
            "bm25_language": sparse_lang.default_language(),
            "docling_concurrency": s.get_int("DOCLING_CONCURRENCY"),
            "docling_idle_minutes": s.get_int("DOCLING_IDLE_UNLOAD_MINUTES"),
        }


def _parse_spec(raw):
    from app.rag import models_runtime

    if not isinstance(raw, dict):
        raise ValueError("Modell fehlt")
    spec = models_runtime.ModelSpec.from_dict(raw)  # prueft Quelle, Modell, Connection
    if spec.source == "endpoint" and not store.get_connection(spec.connection_id):
        raise ValueError("Connection nicht gefunden")
    return spec


def _tasks_overview() -> dict:
    from app.ingest.tasks import TASKS, load_task

    out = {}
    for name in TASKS:
        cfg = load_task(name)
        out[name] = {
            "enabled": cfg["enabled"],
            "model_ref": cfg["model_ref"],
            "temperature": cfg["temperature"],
            "max_tokens": cfg["max_tokens"],
            "prompt": cfg["prompt"],
            "default_prompt": cfg["default_prompt"],
            **({"excerpt_chars": cfg["excerpt_chars"]} if name == "context" else {}),
            **(
                {"max_row_deviation": cfg["max_row_deviation"]}
                if name == "tables"
                else {}
            ),
        }
    return out


def _validate_tasks(data: dict) -> dict[str, str]:
    """Prueft die Einstellungen der Einlese-Aufgaben; wirft ``ValueError`` mit Meldung."""
    from app.ingest.tasks import TASKS, validate_prompt

    values: dict[str, str] = {}
    known = {m["ref"] for m in registry.list_models()["models"]}
    for name, cfg in (data or {}).items():
        if name not in TASKS:
            raise ValueError(f"Unbekannte Aufgabe: {name}")
        prefix = name.upper()
        if "enabled" in cfg:
            from app.ingest.tasks import ENABLED_KEY

            values[ENABLED_KEY[name]] = "true" if cfg["enabled"] else "false"
        if "model_ref" in cfg:
            ref = (cfg["model_ref"] or "").strip()
            if ref:
                try:
                    store.parse_ref(ref)
                except ValueError:
                    raise ValueError(f"{name}: ungültiges Modell")
                if ref not in known:
                    raise ValueError(f"{name}: das Modell existiert nicht (mehr)")
            values[f"{prefix}_MODEL_REF"] = ref
        if "temperature" in cfg:
            raw = cfg["temperature"]
            if raw in (None, ""):
                values[f"{prefix}_TEMPERATURE"] = ""
            else:
                t = parse_number(raw, f"{name}: Temperatur", 0, 2, float)
                values[f"{prefix}_TEMPERATURE"] = str(t)
        if "max_tokens" in cfg:
            raw = cfg["max_tokens"]
            if raw in (None, ""):
                values[f"{prefix}_MAX_TOKENS"] = ""
            else:
                n = parse_number(raw, f"{name}: Max-Tokens", 1, 10_000_000)
                values[f"{prefix}_MAX_TOKENS"] = str(n)
        if "prompt" in cfg:
            error = validate_prompt(name, cfg["prompt"])
            if error:
                raise ValueError(error)
            values[f"{prefix}_PROMPT"] = cfg["prompt"].strip()
        if name == "tables" and "max_row_deviation" in cfg:
            dev = parse_number(cfg["max_row_deviation"], "Zeilenabweichung (%)", 0, 100)
            values["TABLES_MAX_ROW_DEVIATION"] = str(dev)
        if name == "context" and "excerpt_chars" in cfg:
            chars = parse_number(cfg["excerpt_chars"], "Auszugslänge", 200, 20000)
            values["CONTEXT_EXCERPT_CHARS"] = str(chars)
    return values


def _embedding_overview() -> dict:
    from app.rag import models_runtime
    from app.rag import sparse as sparse_lang

    emb, rr = model_settings.embedding_spec(), model_settings.reranker_spec()
    stale = [k for k in list_knowledge() if model_settings.is_stale(k)]
    return {
        "embedding": {
            **emb.to_dict(),
            "status": models_runtime.status("embedding", emb),
        },
        "reranker": {**rr.to_dict(), "status": models_runtime.status("reranker", rr)},
        "ingest": _ingest_values(),
        "bm25_languages": sparse_lang.supported_languages(),
        "device": torch_device(),
        "tasks": _tasks_overview(),
        "stale": [
            {"id": k["id"], "name": k["name"], "error": k.get("last_reindex_error")}
            for k in stale
        ],
        "suggestions": MODEL_SUGGESTIONS,
    }


@router.get("/admin/embedding", response_model=Loose)
def embedding_overview(_user: SettingsAdmin):
    return _embedding_overview()


@router.put("/admin/embedding", response_model=Loose)
def embedding_save(_user: SettingsAdmin, body: EmbeddingSave | None = None):
    """Speichert Modelle und Einlese-Einstellungen; neue Modelle werden im Hintergrund geladen.

    Ein anderes Embedding-Modell macht bestehende Knowledge "veraltet" (Neu indexieren); bis
    dahin werden sie weiter mit ihrem bisherigen Modell abgefragt.
    """
    from app.rag import model_settings, models_runtime

    data = body.model_dump(exclude_unset=True) if body else {}
    try:
        emb = _parse_spec(data["embedding"]) if "embedding" in data else None
        rr = _parse_spec(data["reranker"]) if "reranker" in data else None
    except (ValueError, TypeError) as e:
        raise fail(str(e), 400)

    values: dict[str, str] = {}
    try:
        values.update(_validate_tasks(data.get("tasks") or {}))
    except ValueError as e:
        raise fail(str(e), 400)
    ingest = data.get("ingest") or {}
    for field, raw in ingest.items():
        if field not in INGEST_FIELDS:
            raise fail(f"Unbekannte Einstellung: {field}", 400)
        key, kind, bounds = INGEST_FIELDS[field]
        if kind is bool:
            values[key] = "true" if bool(raw) else "false"
        elif kind is str:
            from app.rag import sparse as sparse_lang

            if str(raw) not in sparse_lang.supported_languages():
                raise fail(f"{field}: unbekannte Sprache", 400)
            values[key] = str(raw)
        else:
            try:
                values[key] = str(parse_number(raw, field, *bounds))
            except ValueError as e:
                raise fail(str(e), 400)
    size = int(values.get("INGEST_CHUNK_SIZE") or _ingest_values()["chunk_size"])
    overlap = int(
        values.get("INGEST_CHUNK_OVERLAP") or _ingest_values()["chunk_overlap"]
    )
    if overlap >= size:
        raise fail("Die Überlappung muss kleiner als die Chunk-Größe sein", 400)

    with get_db_service().session_scope(commit=False) as db:
        SettingsService(db).set_batch(values)
    model_settings.save_specs(emb, rr)
    if emb:
        models_runtime.load_in_background("embedding", emb)
    if rr:
        models_runtime.load_in_background("reranker", rr)
    return _embedding_overview()


@router.post("/admin/embedding/test", response_model=Loose)
def embedding_test(_user: SettingsAdmin, body: ModelTest | None = None):
    """Laedt das Modell (beim ersten Mal mit Download) und meldet Dimension bzw. Fehler."""
    import time

    from app.rag import models_runtime

    body = body or ModelTest()
    kind = body.kind
    if kind not in ("embedding", "reranker"):
        raise fail("kind muss embedding oder reranker sein", 400)
    try:
        spec = _parse_spec(body.spec)
    except (ValueError, TypeError) as e:
        raise fail(str(e), 400)
    started = time.time()
    try:
        if kind == "embedding":
            model = models_runtime.get_embedder(spec)
            result = {"dimension": model.dimension}
        else:
            scores = models_runtime.get_reranker(spec).score(
                "Wie hoch ist die Miete?",
                ["Die Miete beträgt 800 Euro.", "Das Wetter ist schön."],
            )
            result = {"ranking_ok": scores[0] > scores[1]}
    except models_runtime.ModelLoadError as e:
        raise fail(str(e), 502)
    return {"success": True, "seconds": round(time.time() - started, 1), **result}


@router.get("/admin/embedding/remote-models", response_model=list[str])
def embedding_remote_models(
    _user: SettingsAdmin, connection_id: str | None = None, capability: str | None = None
):
    """Modell-IDs einer Connection (fuer die Auswahl bei Quelle "Endpoint")."""
    from app.rag import endpoints

    conn = store.get_connection(as_int(connection_id) or 0, with_key=True)
    if not conn:
        raise fail("Connection nicht gefunden", 404)
    try:
        if conn.get("kind", "llm") == "llm":
            return registry.fetch_remote_models(conn)
        wanted = capability  # embedding | reranker: nur passende Modelle
        return [
            m["id"]
            for m in endpoints.describe(conn)
            if not wanted or wanted in m["capabilities"]
        ]
    except (registry.RemoteModelsError, endpoints.EndpointError) as e:
        raise fail(str(e), 502)


class _FormSettings:
    """Stellt die Werte aus dem Formular wie Settings bereit (Test vor dem Speichern)."""

    def __init__(self, values: dict):
        self.values = values

    def get(self, key, default=None):
        value = self.values.get(key)
        return default if value is None else value

    def get_float(self, key, default=0.0):
        try:
            return float(self.values.get(key))
        except (TypeError, ValueError):
            return default


def _tools_overview() -> dict:
    from app.agent.tools.web_access import web_search_available, web_search_masked

    with get_db_service().session_scope(commit=False) as db:
        s = SettingsService(db)
        return {
            "stt": {
                "base_url": s.get("STT_BASEURL", "") or "",
                "model": s.get("STT_MODEL", "") or "",
                "mode": (s.get("STT_MODE", "auto") or "auto"),
                "enabled": s.get_bool("STT_ENABLED", True),
                "has_key": bool(s.get("STT_API_KEY")),
            },
            "search": {
                "provider": s.get("SEARCH_PROVIDER", "searxng") or "searxng",
                "has_brave_key": bool(s.get("SEARCH_BRAVE_API_KEY")),
                "has_tavily_key": bool(s.get("SEARCH_TAVILY_API_KEY")),
                "url": s.get("SEARCH_SEARXNG_URL", "") or "",
                "categories": s.get("SEARCH_SEARXNG_CATEGORIES", "general")
                or "general",
                "allow_unmasked": s.get_bool("SEARCH_ALLOW_UNMASKED", False),
            },
            "pii": {
                "url": s.get("PII_FILTER_URL", "") or "",
                "enabled": s.get_bool("PII_FILTER_ENABLED", True),
                "has_key": bool(s.get("PII_FILTER_API_KEY")),
                "timeout_s": s.get_float("PII_FILTER_TIMEOUT_S", 10.0),
                "max_chars": s.get_int("PII_FILTER_MAX_CHARS", 12000),
            },
            "library": {
                "prompts_enabled": s.get_bool("PROMPTS_ENABLED", True),
                "skills_enabled": s.get_bool("SKILLS_ENABLED", True),
                "skill_scripts_enabled": s.get_bool("SKILL_SCRIPTS_ENABLED", False),
                "mcp_enabled": s.get_bool("MCP_ENABLED", False),
            },
            # Die Websuche ist je Modell zuschaltbar, sobald SearXNG und der PII-Filter laufen
            "web_search_available": web_search_available(),
            "web_search_masked": web_search_masked(),
        }


def _clean_url(raw, label: str) -> str:
    url = store.normalize_base_url((raw or "").strip()) if raw else ""
    if url and not url.startswith(("http://", "https://")):
        raise ValueError(f"{label}: Adresse muss mit http:// oder https:// beginnen")
    if url:
        try:
            reject_link_local(url)
        except BlockedTargetError as e:
            raise ValueError(f"{label}: {e}") from None
    return url


@router.get("/admin/tools", response_model=Loose)
def tools_overview(_user: SettingsAdmin):
    return _tools_overview()


def _key_values(prefix: str, section: dict) -> dict[str, str]:
    """API-Key-Feld: ``clear_key`` loescht, ein leeres Feld behaelt den gespeicherten Key."""
    if section.get("clear_key"):
        return {f"{prefix}_API_KEY": ""}
    if (section.get("api_key") or "").strip():
        return {f"{prefix}_API_KEY": section["api_key"].strip()}
    return {}


def _stt_values(stt: dict) -> dict[str, str]:
    values = {
        "STT_BASEURL": _clean_url(stt.get("base_url"), "Spracheingabe"),
        "STT_MODEL": (stt.get("model") or "").strip(),
    }
    if "enabled" in stt:
        values["STT_ENABLED"] = "true" if stt.get("enabled") else "false"
    if "mode" in stt:
        from app.chat import stt as stt_config

        mode = str(stt.get("mode") or "auto").strip().lower()
        if mode not in stt_config.MODES:
            raise ValueError(
                "Spracheingabe: Betriebsart muss auto, stream oder upload sein"
            )
        values["STT_MODE"] = mode
    return {**values, **_key_values("STT", stt)}


def _search_values(search: dict) -> dict[str, str]:
    values = {
        "SEARCH_SEARXNG_URL": _clean_url(search.get("url"), "Websuche"),
        "SEARCH_SEARXNG_CATEGORIES": (search.get("categories") or "general").strip(),
    }
    if "provider" in search:
        if search["provider"] not in PROVIDERS:
            raise ValueError("Websuche: Anbieter muss searxng, brave oder tavily sein")
        values["SEARCH_PROVIDER"] = search["provider"]
    for name in ("brave", "tavily"):
        key = str(search.get(f"{name}_api_key") or "").strip()
        if search.get(f"clear_{name}_key"):
            values[f"SEARCH_{name.upper()}_API_KEY"] = ""
        elif key:
            values[f"SEARCH_{name.upper()}_API_KEY"] = key
    if "allow_unmasked" in search:
        values["SEARCH_ALLOW_UNMASKED"] = (
            "true" if search["allow_unmasked"] else "false"
        )
    return values


def _pii_values(pii: dict) -> dict[str, str]:
    values = {
        "PII_FILTER_URL": _clean_url(pii.get("url"), "PII-Filter"),
        "PII_FILTER_ENABLED": "true" if pii.get("enabled", True) else "false",
    }
    if "timeout_s" in pii:
        timeout_s = parse_number(
            pii["timeout_s"], "PII-Filter: Zeitlimit (s)", 2, 120, float
        )
        values["PII_FILTER_TIMEOUT_S"] = f"{timeout_s:g}"
    if "max_chars" in pii:
        chars = parse_number(pii["max_chars"], "PII-Filter: Höchstlänge", 2000, 100000)
        values["PII_FILTER_MAX_CHARS"] = str(chars)
    return {**values, **_key_values("PII_FILTER", pii)}


def _library_values(library: dict) -> dict[str, str]:
    values: dict[str, str] = {}
    if "prompts_enabled" in library:
        values["PROMPTS_ENABLED"] = "true" if library["prompts_enabled"] else "false"
    if "skills_enabled" in library:
        values["SKILLS_ENABLED"] = "true" if library["skills_enabled"] else "false"
    if "skill_scripts_enabled" in library:
        values["SKILL_SCRIPTS_ENABLED"] = "true" if library["skill_scripts_enabled"] else "false"
    if "mcp_enabled" in library:
        values["MCP_ENABLED"] = "true" if library["mcp_enabled"] else "false"
    return values


_TOOL_SECTIONS = {
    "stt": _stt_values,
    "search": _search_values,
    "pii": _pii_values,
    "library": _library_values,
}


@router.put("/admin/tools", response_model=Loose)
def tools_save(_user: SettingsAdmin, body: ToolsSave | None = None):
    """Speichert die Tool-Einstellungen. API-Keys werden nie ausgeliefert: ein leeres Feld
    behaelt den gespeicherten Key, ``clear_key`` loescht ihn."""

    data = body.model_dump(exclude_unset=True) if body else {}
    values: dict[str, str] = {}
    try:
        for name, section_values in _TOOL_SECTIONS.items():
            if name in data:
                values.update(section_values(data[name] or {}))
    except ValueError as e:
        raise fail(str(e), 400)

    if values:
        with get_db_service().session_scope(commit=False) as db:
            SettingsService(db).set_batch(values)
        if any(k.startswith("STT_") for k in values):
            from app.chat import stt as stt_config

            stt_config.clear_probe_cache()
    # Ohne PII-Filter darf keine Websuche an Modellen haengen (sie steht dann nicht mehr bereit)
    return _tools_overview()


@router.post("/admin/tools/test", response_model=Loose)
def tools_test(_user: SettingsAdmin, body: ToolsTest | None = None):
    """Testet die eingegebenen Werte (auch ungespeichert). Ein leeres Key-Feld nutzt den
    gespeicherten Key nur fuer die gespeicherte Adresse (sonst liesse er sich ausleiten)."""
    from app.api.tool_checks import check_pii_filter, check_search, check_stt

    body = body or ToolsTest()
    kind = body.kind
    values_in = body.values or {}
    if kind not in ("stt", "search", "pii"):
        raise fail("kind muss stt, search oder pii sein", 400)

    with get_db_service().session_scope(commit=False) as db:
        saved = SettingsService(db)
        if kind == "stt":
            url = (values_in.get("base_url") or "").strip()
            key = (values_in.get("api_key") or "").strip()
            if not key and store.normalize_base_url(url) == store.normalize_base_url(
                saved.get("STT_BASEURL", "") or ""
            ):
                key = saved.get("STT_API_KEY") or ""
            form = _FormSettings(
                {
                    "STT_BASEURL": url,
                    "STT_MODEL": values_in.get("model", ""),
                    "STT_API_KEY": key,
                }
            )
            test = check_stt
        elif kind == "search":
            # Die Adressen der Anbieter mit Key stehen fest: der gespeicherte Key kann nirgends sonst landen
            form = _FormSettings(
                {
                    "SEARCH_PROVIDER": values_in.get("provider") or "searxng",
                    "SEARCH_SEARXNG_URL": (values_in.get("url") or "").strip(),
                    **{
                        f"SEARCH_{n.upper()}_API_KEY": str(values_in.get(f"{n}_api_key") or "").strip()
                        or saved.get(f"SEARCH_{n.upper()}_API_KEY")
                        or ""
                        for n in ("brave", "tavily")
                    },
                }
            )
            test = check_search
        else:
            url = (values_in.get("url") or "").strip()
            key = (values_in.get("api_key") or "").strip()
            if not key and url == (saved.get("PII_FILTER_URL", "") or ""):
                key = saved.get("PII_FILTER_API_KEY") or ""
            form = _FormSettings(
                {
                    "PII_FILTER_URL": url,
                    "PII_FILTER_API_KEY": key,
                    "PII_FILTER_TIMEOUT_S": values_in.get("timeout_s"),
                }
            )
            test = check_pii_filter

    for field, label in (("base_url", "stt"), ("url", "search"), ("url", "pii")):
        raw = values_in.get(field) if kind == label else None
        if raw:
            try:
                reject_link_local(store.normalize_base_url(raw.strip()))
            except BlockedTargetError as e:
                raise fail(str(e), 400)
    try:
        result = test(form)
    except Exception as e:
        raise internal_error("Der Test ist unerwartet fehlgeschlagen", e)
    return JSONResponse(result, status_code=200 if result.get("success") else 502)


def _auth_view(request: Request) -> dict:
    from app.auth import external as auth_external

    cfg = auth_external.load_config()
    pub = auth_external.public_config(cfg)
    base = public_base_url(request, cfg["base_url"])
    pub["redirect_uri"] = f"{base}/api/auth/oidc/callback"
    return pub


@router.get("/admin/auth", response_model=Loose)
def auth_overview(request: Request, _user: SettingsAdmin):
    return _auth_view(request)


@router.put("/admin/auth", response_model=Loose)
def auth_save(request: Request, _user: SettingsAdmin, body: SettingsPatch | None = None):
    """Speichert die Einstellungen. Leere Geheimnis-Felder behalten den gespeicherten Wert."""
    from app.auth import external as auth_external

    try:
        auth_external.save_config(body.model_dump() if body else {})
    except auth_external.AuthConfigError as e:
        raise fail(str(e), 400)
    return _auth_view(request)


@router.post("/admin/auth/test", response_model=Loose)
def auth_test(request: Request, _user: SettingsAdmin, body: AuthTest | None = None):
    """Testet LDAP bzw. OIDC mit den eingegebenen Werten (ohne zu speichern, ohne Sitzung).

    Ein leeres Geheimnis-Feld nutzt das gespeicherte, aber nur bei unveraenderter Adresse."""
    from app.auth import external as auth_external
    from app.auth import ldap as auth_ldap
    from app.auth import oidc as auth_oidc

    body = body or AuthTest()
    kind = body.kind
    if kind not in ("ldap", "oidc"):
        raise fail("kind muss ldap oder oidc sein", 400)
    saved = auth_external.load_config()
    current = saved[kind]
    incoming = dict(body.values or {})
    target_key = "url" if kind == "ldap" else "issuer"
    same_target = (incoming.get(target_key) or "").strip() == current.get(target_key)
    merged = {**current}
    try:
        merged = auth_external._clean_block(
            kind,
            incoming,
            current
            if same_target
            else {**current, **{s: "" for s in auth_external.SECRET_FIELDS[kind]}},
        )
    except auth_external.AuthConfigError as e:
        raise fail(str(e), 400)
    try:
        if kind == "ldap":
            result = auth_ldap.probe_ldap(
                merged,
                str(body.test_user or ""),
                str(body.test_password or ""),
            )
        else:
            result = auth_oidc.probe_oidc(
                merged, public_base_url(request, saved["base_url"])
            )
    except (auth_ldap.LdapError, auth_oidc.OidcError) as e:
        raise fail(str(e), 502)
    return {"success": True, **result}


@router.get("/admin/retention", response_model=Loose)
def retention_overview(_user: SettingsAdmin):
    from app.chat import retention

    return retention.load_settings()


@router.put("/admin/retention", response_model=Loose)
def retention_save(_user: SettingsAdmin, body: SettingsPatch | None = None):
    """Aufbewahrungsfrist fuer Chats (0 = unbegrenzt)."""
    from app.chat import retention

    try:
        retention.save_settings(body.model_dump() if body else {})
    except retention.RetentionConfigError as e:
        raise fail(str(e), 400)
    return retention.load_settings()


@router.get("/admin/archive", response_model=Loose)
def archive_overview(_user: SettingsAdmin):
    from app.chat import archive

    return archive.load_settings()


@router.put("/admin/archive", response_model=Loose)
def archive_save(_user: SettingsAdmin, body: SettingsPatch | None = None):
    """Archivfrist fuer Chats (0 = nie automatisch archivieren)."""
    from app.chat import archive

    try:
        archive.save_settings(body.model_dump() if body else {})
    except archive.ArchiveConfigError as e:
        raise fail(str(e), 400)
    return archive.load_settings()


@router.get("/admin/compaction", response_model=Loose)
def compaction_overview(_user: SettingsAdmin):
    from app.chat import compaction

    return compaction.load_settings()


@router.put("/admin/compaction", response_model=Loose)
def compaction_save(_user: SettingsAdmin, body: SettingsPatch | None = None):
    """Speichert die Compaction-Einstellungen (nur genannte Felder)."""
    from app.chat import compaction
    from app.llm import registry

    try:
        compaction.save_settings(body.model_dump() if body else {})
    except compaction.CompactionConfigError as e:
        raise fail(str(e), 400)
    registry.clear_caches()  # laufende Agenten tragen das alte Budget
    return compaction.load_settings()


@router.get("/admin/agent-behavior", response_model=Loose)
def agent_behavior_overview(_user: SettingsAdmin):
    from app.agent import behavior

    return behavior.load()


@router.put("/admin/agent-behavior", response_model=Loose)
def agent_behavior_save(_user: SettingsAdmin, body: SettingsPatch | None = None):
    """Speichert die Standard-Anweisungen; ein leerer Text heisst: nur Basis-Prompt und Modell-Zusatz."""
    from app.agent import behavior
    from app.llm import registry

    try:
        behavior.save(body.model_dump() if body else {})
    except behavior.BehaviorConfigError as e:
        raise fail(str(e), 400)
    registry.clear_caches()  # laufende Agenten tragen den alten Prompt
    return behavior.load()


def _tool_worker_view():
    from app.agent.toolworker import config as worker_config
    from app.agent.toolworker.client import get_client

    sql = get_client("sql").ping()
    fetch = get_client("fetch").ping()
    return {
        **worker_config.view(),
        **get_client().ping(),
        "sql_reachable": sql["reachable"],
        "sql_version": sql["version"],
        "fetch_reachable": fetch["reachable"],
        "fetch_version": fetch["version"],
    }


@router.get("/admin/tool-worker", response_model=Loose)
def tool_worker_overview(_user: SettingsAdmin):
    return _tool_worker_view()


@router.put("/admin/tool-worker", response_model=Loose)
def tool_worker_save(_user: SettingsAdmin, body: SettingsPatch | None = None):
    """Speichert Adresse und Limits des Tool-Workers (nur genannte Felder)."""
    from app.agent.toolworker import config as worker_config

    try:
        worker_config.save(body.model_dump() if body else {})
    except worker_config.ConfigError as e:
        raise fail(str(e), 400)
    return _tool_worker_view()
