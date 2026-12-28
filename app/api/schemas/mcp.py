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


"""Schemas fuer MCP-Server."""

from pydantic import BaseModel


class McpIn(BaseModel):
    name: str = ""
    description: str = ""
    url: str = ""
    # http: Adresse eines laufenden Servers; stdio: Prozess im Netz-Worker (npx/uvx)
    transport: str = "http"
    command: str = ""
    args: str = ""  # eine Zeile, wie in der Shell
    token_env: str = ""  # Name der Umgebungsvariablen, in der das Token beim Prozess ankommt
    auth_mode: str = "per_user"
    auth_scheme: str = "bearer"  # bearer: Token; basic: Benutzername und Passwort
    username: str = ""  # nur basic; das Passwort steht in token
    # None = unveraendert, "" = loeschen (nur Modus shared)
    token: str | None = None


class McpTokenIn(BaseModel):
    token: str = ""  # bei basic das Passwort
    username: str = ""


class McpToolsIn(BaseModel):
    disabled: list[str] = []


class McpOut(BaseModel):
    id: int
    name: str
    description: str = ""
    url: str | None = None
    transport: str = "http"
    command: str | None = None
    args: str | None = None
    token_env: str | None = None
    auth_mode: str = "per_user"
    auth_scheme: str = "bearer"
    has_owner_token: bool | None = None
    has_my_token: bool = False
    usable: bool = True
    is_public: bool = False
    owner_id: int
    owner: str | None = None
    mine: bool = False
    disabled_tools: list[str] = []
    last_error: str | None = None
    updated_at: str | None = None


class McpList(BaseModel):
    enabled: bool = True
    can_create: bool = False
    can_share: bool = False
    servers: list[McpOut] = []


class McpToolInfo(BaseModel):
    name: str
    description: str = ""
    enabled: bool = True


class McpTestOut(BaseModel):
    success: bool
    error: str | None = None
    tools: list[McpToolInfo] = []
