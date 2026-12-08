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


"""Gespeicherte Prompts: auflisten, anlegen, aendern, loeschen und freigeben."""

from fastapi import APIRouter

from app.api.errors import fail
from app.api.schemas.common import Success
from app.api.schemas.prompts import PromptIn, PromptList, PromptOut
from app.api.schemas.users import Access, AccessUpdate
from app.auth import access
from app.auth.auth import CurrentUser, PromptSharer
from app.auth.users import has_permission
from app.skills import prompts as store

router = APIRouter(prefix="/api", tags=["prompts"])


def _require_enabled() -> None:
    if not store.enabled():
        raise fail("Prompts sind von der Administration abgeschaltet", 404)


def _require_create(user: dict) -> None:
    if not has_permission(user, "prompts.create"):
        raise fail("Dir fehlt das Recht, Prompts anzulegen", 403)


@router.get("/prompts", response_model=PromptList)
def prompts_list(user: CurrentUser):
    if not store.enabled():
        return PromptList(enabled=False)
    return PromptList(
        enabled=True,
        can_create=has_permission(user, "prompts.create"),
        can_share=has_permission(user, "prompts.share"),
        prompts=store.list_prompts(user),
    )


@router.post("/prompts", response_model=PromptOut, status_code=201)
def prompts_create(user: CurrentUser, body: PromptIn | None = None):
    _require_enabled()
    _require_create(user)
    body = body or PromptIn()
    try:
        return store.create_prompt(user, body.name, body.description, body.body)
    except store.PromptError as e:
        raise fail(str(e), 400)


@router.put("/prompts/{prompt_id}", response_model=PromptOut)
def prompts_update(prompt_id: int, user: CurrentUser, body: PromptIn | None = None):
    _require_enabled()
    body = body or PromptIn()
    try:
        out = store.update_prompt(user, prompt_id, body.name, body.description, body.body)
    except store.PromptError as e:
        raise fail(str(e), 400)
    if out is None:
        raise fail("Prompt nicht gefunden", 404)
    return out


@router.delete("/prompts/{prompt_id}", response_model=Success)
def prompts_delete(prompt_id: int, user: CurrentUser):
    _require_enabled()
    if not store.delete_prompt(user, prompt_id):
        raise fail("Prompt nicht gefunden", 404)
    return {"success": True}


@router.get("/prompts/{prompt_id}/access", response_model=Access)
def prompts_access_get(prompt_id: int, user: PromptSharer):
    _require_enabled()
    if not store.is_owner(user, prompt_id):
        raise fail("Prompt nicht gefunden", 404)
    return access.get_access("prompt", prompt_id)


@router.put("/prompts/{prompt_id}/access", response_model=Access)
def prompts_access_set(prompt_id: int, user: PromptSharer, body: AccessUpdate | None = None):
    _require_enabled()
    if not store.is_owner(user, prompt_id):
        raise fail("Prompt nicht gefunden", 404)
    body = body or AccessUpdate()
    # Prompts werden nur gelesen: Schreibfreigaben gibt es nicht
    grants = [{**g.model_dump(), "access": "read"} for g in body.grants]
    try:
        access.set_access("prompt", prompt_id, body.is_public, grants)
    except ValueError as e:
        raise fail(str(e), 400)
    return access.get_access("prompt", prompt_id)
