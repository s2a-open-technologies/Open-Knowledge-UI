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


"""MCP-Server: auflisten, anlegen, aendern, loeschen, testen, eigenes Token, freigeben."""

from fastapi import APIRouter

from app.api.errors import fail
from app.api.schemas.common import Success
from app.api.schemas.mcp import (
    McpIn,
    McpList,
    McpOut,
    McpTestOut,
    McpToolInfo,
    McpToolsIn,
    McpTokenIn,
)
from app.api.schemas.users import Access, AccessUpdate
from app.auth import access
from app.auth.auth import CurrentUser, McpSharer
from app.auth.users import has_permission
from app.mcp import client
from app.mcp import servers as store

router = APIRouter(prefix="/api", tags=["mcp"])


def _require_enabled() -> None:
    if not store.enabled():
        raise fail("MCP ist von der Administration abgeschaltet", 404)


def _require_create(user: dict) -> None:
    if not has_permission(user, "mcp.create"):
        raise fail("Dir fehlt das Recht, MCP-Server anzulegen", 403)


def _target(body: McpIn) -> dict:
    return {
        "transport": body.transport,
        "command": body.command,
        "args": body.args,
        "token_env": body.token_env,
        "auth_scheme": body.auth_scheme,
    }


def _run(call):
    try:
        return call()
    except store.McpError as e:
        raise fail(str(e), 400)


@router.get("/mcp", response_model=McpList)
def mcp_list(user: CurrentUser):
    if not store.enabled():
        return McpList(enabled=False)
    return McpList(
        enabled=True,
        can_create=has_permission(user, "mcp.create"),
        can_share=has_permission(user, "mcp.share"),
        servers=store.list_servers(user),
    )


@router.post("/mcp", response_model=McpOut, status_code=201)
def mcp_create(user: CurrentUser, body: McpIn | None = None):
    _require_enabled()
    _require_create(user)
    body = body or McpIn()
    return _run(
        lambda: store.create_server(
            user, body.name, body.description, body.url, body.auth_mode, body.token or "", body.username, **_target(body)
        )
    )


@router.get("/mcp/{server_id}", response_model=McpOut)
def mcp_get(server_id: int, user: CurrentUser):
    _require_enabled()
    out = store.get_server(user, server_id)
    if out is None:
        raise fail("MCP-Server nicht gefunden", 404)
    return out


@router.put("/mcp/{server_id}", response_model=McpOut)
def mcp_update(server_id: int, user: CurrentUser, body: McpIn | None = None):
    _require_enabled()
    body = body or McpIn()
    out = _run(
        lambda: store.update_server(
            user, server_id, body.name, body.description, body.url, body.auth_mode, body.token, body.username, **_target(body)
        )
    )
    if out is None:
        raise fail("MCP-Server nicht gefunden", 404)
    return out


@router.delete("/mcp/{server_id}", response_model=Success)
def mcp_delete(server_id: int, user: CurrentUser):
    _require_enabled()
    if not store.delete_server(user, server_id):
        raise fail("MCP-Server nicht gefunden", 404)
    return Success(success=True)


@router.put("/mcp/{server_id}/token", response_model=McpOut)
def mcp_token_set(server_id: int, user: CurrentUser, body: McpTokenIn | None = None):
    """Eigenes Token des Nutzers fuer diesen Server (Modus per_user)."""
    _require_enabled()
    body = body or McpTokenIn()
    out = _run(lambda: store.set_credential(user, server_id, body.token, body.username))
    if out is None:
        raise fail("MCP-Server nicht gefunden", 404)
    return out


@router.delete("/mcp/{server_id}/token", response_model=McpOut)
def mcp_token_clear(server_id: int, user: CurrentUser):
    _require_enabled()
    out = store.clear_credential(user, server_id)
    if out is None:
        raise fail("MCP-Server nicht gefunden", 404)
    return out


@router.post("/mcp/{server_id}/test", response_model=McpTestOut)
async def mcp_test(server_id: int, user: CurrentUser):
    """Verbindet sich und listet die Werkzeuge (nur der Besitzer; bei per_user mit seinem eigenen Token)."""
    _require_enabled()
    if not store.is_owner(user, server_id):
        raise fail("MCP-Server nicht gefunden", 404)
    conn = store.connection_for_test(user, server_id)
    if conn is None:
        raise fail("MCP-Server nicht gefunden", 404)
    try:
        found = await client.list_tools(conn)
    except client.McpUnavailable as e:
        store.note_result(server_id, str(e))
        return McpTestOut(success=False, error=str(e))
    store.note_result(server_id, None)
    off = set(conn["disabled_tools"])
    return McpTestOut(
        success=True,
        tools=[
            McpToolInfo(name=t["name"], description=t["description"][:300], enabled=t["name"] not in off)
            for t in found
        ],
    )


@router.put("/mcp/{server_id}/tools", response_model=McpOut)
def mcp_tools_set(server_id: int, user: CurrentUser, body: McpToolsIn | None = None):
    """Abgeschaltete Werkzeuge des Servers (nur der Besitzer)."""
    _require_enabled()
    body = body or McpToolsIn()
    out = store.set_disabled_tools(user, server_id, body.disabled)
    if out is None:
        raise fail("MCP-Server nicht gefunden", 404)
    return out


@router.get("/mcp/{server_id}/access", response_model=Access)
def mcp_access_get(server_id: int, user: McpSharer):
    _require_enabled()
    if not store.is_owner(user, server_id):
        raise fail("MCP-Server nicht gefunden", 404)
    return access.get_access("mcp", server_id)


@router.put("/mcp/{server_id}/access", response_model=Access)
def mcp_access_set(server_id: int, user: McpSharer, body: AccessUpdate | None = None):
    _require_enabled()
    if not store.is_owner(user, server_id):
        raise fail("MCP-Server nicht gefunden", 404)
    body = body or AccessUpdate()
    grants = [{**g.model_dump(), "access": "read"} for g in body.grants]
    try:
        access.set_access("mcp", server_id, body.is_public, grants)
    except ValueError as e:
        raise fail(str(e), 400)
    return access.get_access("mcp", server_id)
