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

"""LLM-Connections und Modell-Konfigurationen (Admin)."""

from logging import getLogger

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from app.api.errors import fail
from app.api.schemas.common import Loose, Success
from app.api.schemas.models import (
    CloneRequest,
    UnlinkRequest,
    ConfigDeleted,
    Connection,
    ConnectionCreate,
    ConnectionTest,
    ConnectionUpdate,
    DefaultModel,
    DefaultSet,
    ModelConfig,
    ModelConfigSave,
    ModelList,
)
from app.auth.access import accessible_knowledge_ids, can_use_model
from app.auth.auth import CurrentUser, ModelAdmin
from app.auth.users import has_permission
from app.llm import connections as store
from app.llm import registry
from app.core.netguard import BlockedTargetError, reject_link_local

router = APIRouter(prefix="/api", tags=["models"])
logger = getLogger(__name__)


@router.get("/connections", response_model=list[Connection])
def connections_list(_user: ModelAdmin):
    return store.list_connections()


@router.post("/connections", response_model=Connection, status_code=201)
def connections_create(_user: ModelAdmin, body: ConnectionCreate | None = None):
    body = body or ConnectionCreate()
    name = (body.name or "").strip()
    base_url = store.normalize_base_url(body.base_url or "")
    if not name or not base_url:
        raise fail("Name und Base-URL sind erforderlich", 400)
    if not base_url.startswith(("http://", "https://")):
        raise fail("Base-URL muss mit http:// oder https:// beginnen", 400)

    try:
        reject_link_local(base_url)
    except BlockedTargetError as e:
        raise fail(str(e), 400)

    try:
        created = store.create_connection(
            name, base_url, body.api_key or "", body.enabled, kind=body.kind or "llm"
        )
    except ValueError as e:
        raise fail(str(e), 400)
    registry.clear_caches()
    if created.get("kind", "llm") == "llm":
        try:  # Kontextfenster des Modells als num_ctx in die Modell-Einstellungen (best effort)
            registry.apply_discovered_contexts(created["id"])
        except Exception:
            logger.warning("Kontextfenster der neuen Connection nicht übernommen", exc_info=True)
    return created


@router.patch("/connections/{connection_id:int}", response_model=Connection)
def connections_update(connection_id: int, _user: ModelAdmin, body: ConnectionUpdate | None = None):
    body = body or ConnectionUpdate()
    base_url = body.base_url
    if base_url and not store.normalize_base_url(base_url).startswith(("http://", "https://")):
        raise fail("Base-URL muss mit http:// oder https:// beginnen", 400)
    if base_url:
        try:
            reject_link_local(store.normalize_base_url(base_url))
        except BlockedTargetError as e:
            raise fail(str(e), 400)

    # Wird die URL geaendert, muss der Key neu eingegeben werden (siehe oben).
    current = store.get_connection(connection_id)
    if (
        current
        and base_url
        and store.normalize_base_url(base_url) != current["base_url"]
        and current["has_key"]
        and not (body.api_key or "").strip()
    ):
        raise fail("Bei geänderter Base-URL bitte den API-Key erneut eingeben.", 400)

    updated = store.update_connection(
        connection_id,
        name=body.name,
        base_url=base_url,
        api_key=body.api_key,
        enabled=body.enabled,
        kind=body.kind,
    )
    if not updated:
        raise fail("Connection nicht gefunden", 404)
    registry.clear_caches()
    return updated


@router.delete("/connections/{connection_id:int}", response_model=Success)
def connections_delete(connection_id: int, _user: ModelAdmin):
    if not store.delete_connection(connection_id):
        raise fail("Connection nicht gefunden", 404)
    registry.clear_caches()
    return Success()


@router.post("/connections/test", response_model=Loose)
def connections_test(_user: ModelAdmin, body: ConnectionTest | None = None):
    """Testet Base-URL + Key, auch fuer noch ungespeicherte Eingaben. Ein leerer
    Key bei vorhandener ``id`` verwendet den gespeicherten."""
    body = body or ConnectionTest()
    base_url = store.normalize_base_url(body.base_url or "")
    if not base_url:
        raise fail("Base-URL erforderlich", 400)

    api_key = (body.api_key or "").strip()
    connection_id = body.id
    if not api_key and connection_id:
        # Den gespeicherten Key nur an die gespeicherte URL senden, sonst liesse
        # er sich per geaenderter Base-URL an einen fremden Server ausleiten.
        stored = store.get_connection(int(connection_id), with_key=True)
        if stored and store.normalize_base_url(stored["base_url"]) == base_url:
            api_key = stored["api_key"]

    kind = body.kind or "llm"
    if kind not in store.CONNECTION_KINDS:
        raise fail("Unbekannter Typ", 400)
    connection = {
        "id": int(connection_id or 0),
        "kind": kind,
        "base_url": base_url,
        "api_key": api_key,
    }
    if kind == "llm":
        result = registry.test_connection(connection)
    else:  # TEI / Infinity: Erreichbarkeit und beide APIs wirklich pruefen
        from app.rag import endpoints

        result = endpoints.test_connection(connection)
    return JSONResponse(result, status_code=200 if result["success"] else 502)


@router.get("/models", response_model=ModelList)
def models_list(user: CurrentUser, visible: str | None = None, refresh: str | None = None):
    """Alle Modelle der aktiven Connections. ``visible=1`` filtert auf die im
    Chat sichtbaren (Modell-Dropdown), ``refresh=1`` umgeht den kurzen Cache."""
    is_admin = has_permission(user, "models.use_all")  # sieht alle Modelle
    can_configure = has_permission(user, "models.manage")
    result = registry.list_models(force=can_configure and refresh == "1")
    if visible == "1" or not is_admin:
        result["models"] = [m for m in result["models"] if m["visible"] and m["available"]]
    if not is_admin:
        result["models"] = [m for m in result["models"] if can_use_model(user, m["ref"])]
        if result["default"] and not can_use_model(user, result["default"]):
            result["default"] = ""
    # Das Modell-Knowledge ist immer die Basis und im Chat nicht abwaehlbar: ``knowledge_base`` und
    # ``knowledge_locked`` bekommen auch Admins, sonst sehen sie es als normale, abwaehlbare Auswahl.
    from app.knowledge.service import list_knowledge

    from app.agent.tools.web_access import web_search_available

    web_ready = web_search_available()
    from app.llm.factory import global_chat_defaults

    global_thinking = global_chat_defaults()["thinking"]
    readable = accessible_knowledge_ids(user, "read")
    names = {k["id"]: k["name"] for k in list_knowledge()}
    for m in result["models"]:
        cfg = m.get("config")
        ids = (cfg or {}).get("knowledge_ids") or []
        # Gesperrt ist die Auswahl nur, wenn der Admin zusaetzliches Knowledge nicht erlaubt hat.
        m["knowledge_locked"] = bool(ids) and not (cfg or {}).get("allow_extra_knowledge", True)
        # Die Modell-Zuordnung ist keine Freigabe: fremdes Knowledge bleibt unsichtbar.
        m["knowledge_base"] = [
            {"id": i, "name": names[i]} for i in ids if i in names and i in readable
        ]
        m["vision"] = bool((cfg or {}).get("vision"))
        # Denkstufe, mit der das Modell ohne Auswahl im Chat laeuft (Modell-Einstellung, sonst global)
        m["thinking"] = ((cfg or {}).get("params") or {}).get("thinking") or global_thinking
        # Wirksame Websuche (am Modell zugeschaltet und betriebsbereit): Globus im Chat
        m["web_search"] = bool((cfg or {}).get("web_search")) and web_ready
        if not can_configure:
            # Prompts, Parameter und Knowledge-Zuordnung sind Admin-Sache
            m.pop("config", None)
            m["customized"] = False
    if not can_configure:
        result["errors"] = []
    # DeepResearch: Websuche, Recht zum Anlegen und erreichbarer Abruf-Worker (sonst Schalter aus)
    from app.agent.toolworker.availability import available

    from app.skills import prompts as prompt_store

    result["prompts_enabled"] = prompt_store.enabled()
    result["research_available"] = bool(
        web_ready and has_permission(user, "knowledge.create") and available("fetch")
    )
    return result


@router.put("/models/config", response_model=ModelConfig)
def models_config_save(_user: ModelAdmin, body: ModelConfigSave | None = None):
    data = body.model_dump(exclude_unset=True) if body else {}
    ref = data.pop("ref", "")
    if data.get("web_search"):
        from app.agent.tools.web_access import web_search_available

        if not web_search_available():
            raise fail(
                "Die Websuche braucht einen eingerichteten Anbieter (Administration › Tools) und entweder einen aktiven "
                "PII-Filter oder die ausdrückliche Freigabe „Auch ohne PII-Filter erlauben“. "
                "Suchanfragen verlassen das System.",
                400,
            )
    try:
        saved = store.save_model_config(ref, data)
    except ValueError as e:
        raise fail(str(e), 400)
    if not saved:
        raise fail("Modell oder Connection nicht gefunden", 404)
    return saved


@router.delete("/models/config", response_model=ConfigDeleted)
def models_config_delete(_user: ModelAdmin, ref: str = ""):
    try:
        children = store.linked_children(ref)
    except ValueError as e:
        raise fail(str(e), 400)
    if children:
        raise fail(
            "Von diesem Modell erben verknüpfte Klone: "
            + ", ".join(f"„{c}“" for c in children)
            + ". Löse zuerst deren Verknüpfung oder lösche sie.",
            409,
        )
    try:
        deleted = store.delete_model_config(ref)
    except ValueError as e:
        raise fail(str(e), 400)
    # Ein nie angepasstes Basismodell hat nichts zurueckzusetzen: auch ok.
    return {"success": True, "deleted": deleted}


@router.post("/models/clone", response_model=ModelConfig, status_code=201)
def models_clone(_user: ModelAdmin, body: CloneRequest | None = None):
    body = body or CloneRequest()
    name = (body.name or "").strip()
    if not name:
        raise fail("Name erforderlich", 400)
    try:
        clone = store.clone_model(body.ref, name, linked=body.linked)
    except ValueError as e:
        raise fail(str(e), 400)
    if not clone:
        raise fail("Modell oder Connection nicht gefunden", 404)
    return clone


@router.post("/models/unlink", response_model=ModelConfig)
def models_unlink(_user: ModelAdmin, body: UnlinkRequest | None = None):
    """Macht einen verknüpften Klon eigenständig (die geerbten Werte werden zu eigenen)."""
    try:
        cfg = store.unlink_clone((body or UnlinkRequest()).ref)
    except ValueError as e:
        raise fail(str(e), 400)
    if not cfg:
        raise fail("Klon nicht gefunden", 404)
    return cfg


@router.put("/models/default", response_model=DefaultSet)
def models_set_default(_user: ModelAdmin, body: DefaultModel | None = None):
    ref = (body or DefaultModel()).ref
    try:
        store.parse_ref(ref)
    except ValueError as e:
        raise fail(str(e), 400)
    store.set_default_model(ref)
    return {"success": True, "default": ref}
