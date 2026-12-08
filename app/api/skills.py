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


"""Skills: auflisten, anlegen, aendern, loeschen, Dateien pflegen, freigeben, ZIP-Austausch."""

from urllib.parse import quote

from fastapi import APIRouter, File, UploadFile
from fastapi.responses import Response

from app.api.errors import fail
from app.api.schemas.common import Success
from app.api.schemas.skills import (
    SkillFileContent,
    SkillFileIn,
    SkillIn,
    SkillList,
    SkillOut,
)
from app.api.schemas.users import Access, AccessUpdate
from app.auth import access
from app.auth.auth import CurrentUser, SkillSharer
from app.auth.users import has_permission
from app.skills import skills as store

router = APIRouter(prefix="/api", tags=["skills"])

MAX_ZIP_BYTES = 4_000_000


def _require_enabled() -> None:
    if not store.enabled():
        raise fail("Skills sind von der Administration abgeschaltet", 404)


def _require_create(user: dict) -> None:
    if not has_permission(user, "skills.create"):
        raise fail("Dir fehlt das Recht, Skills anzulegen", 403)


def _run(call):
    try:
        return call()
    except store.SkillError as e:
        raise fail(str(e), 400)


@router.get("/skills", response_model=SkillList)
def skills_list(user: CurrentUser):
    if not store.enabled():
        return SkillList(enabled=False)
    return SkillList(
        enabled=True,
        can_create=has_permission(user, "skills.create"),
        can_share=has_permission(user, "skills.share"),
        can_scripts=has_permission(user, "skills.scripts"),
        scripts_enabled=store.scripts_enabled(),
        skills=store.list_skills(user),
    )


@router.post("/skills", response_model=SkillOut, status_code=201)
def skills_create(user: CurrentUser, body: SkillIn | None = None):
    _require_enabled()
    _require_create(user)
    body = body or SkillIn()
    return _run(lambda: store.create_skill(user, body.name, body.description, body.instructions))


@router.post("/skills/import", response_model=SkillOut, status_code=201)
async def skills_import(user: CurrentUser, file: UploadFile = File(...)):
    _require_enabled()
    _require_create(user)
    data = await file.read(MAX_ZIP_BYTES + 1)
    if len(data) > MAX_ZIP_BYTES:
        raise fail("Das ZIP ist zu groß", 400)
    return _run(lambda: store.import_zip(user, data))


@router.get("/skills/{skill_id}", response_model=SkillOut)
def skills_get(skill_id: int, user: CurrentUser):
    _require_enabled()
    out = store.get_skill(user, skill_id)
    if out is None:
        raise fail("Skill nicht gefunden", 404)
    return out


@router.put("/skills/{skill_id}", response_model=SkillOut)
def skills_update(skill_id: int, user: CurrentUser, body: SkillIn | None = None):
    _require_enabled()
    body = body or SkillIn()
    out = _run(lambda: store.update_skill(user, skill_id, body.name, body.description, body.instructions))
    if out is None:
        raise fail("Skill nicht gefunden", 404)
    return out


@router.delete("/skills/{skill_id}", response_model=Success)
def skills_delete(skill_id: int, user: CurrentUser):
    _require_enabled()
    if not store.delete_skill(user, skill_id):
        raise fail("Skill nicht gefunden", 404)
    return {"success": True}


@router.put("/skills/{skill_id}/files", response_model=SkillOut)
def skills_file_put(skill_id: int, user: CurrentUser, body: SkillFileIn | None = None):
    _require_enabled()
    body = body or SkillFileIn()
    out = _run(lambda: store.put_file(user, skill_id, body.path, body.content))
    if out is None:
        raise fail("Skill nicht gefunden", 404)
    return out


@router.get("/skills/{skill_id}/file", response_model=SkillFileContent)
def skills_file_get(skill_id: int, user: CurrentUser, path: str = ""):
    _require_enabled()
    content = store.read_file(user, skill_id, path)
    if content is None:
        raise fail("Datei nicht gefunden", 404)
    return {"path": path, "content": content}


@router.delete("/skills/{skill_id}/file", response_model=SkillOut)
def skills_file_delete(skill_id: int, user: CurrentUser, path: str = ""):
    _require_enabled()
    out = _run(lambda: store.delete_file(user, skill_id, path))
    if out is None:
        raise fail("Skill nicht gefunden", 404)
    return out


@router.get("/skills/{skill_id}/export")
def skills_export(skill_id: int, user: CurrentUser):
    _require_enabled()
    found = store.export_zip(user, skill_id)
    if found is None:
        raise fail("Skill nicht gefunden", 404)
    folder, data = found
    return Response(
        data,
        media_type="application/zip",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(folder)}.zip"},
    )


@router.get("/skills/{skill_id}/access", response_model=Access)
def skills_access_get(skill_id: int, user: SkillSharer):
    _require_enabled()
    if not store.is_owner(user, skill_id):
        raise fail("Skill nicht gefunden", 404)
    return access.get_access("skill", skill_id)


@router.put("/skills/{skill_id}/access", response_model=Access)
def skills_access_set(skill_id: int, user: SkillSharer, body: AccessUpdate | None = None):
    _require_enabled()
    if not store.is_owner(user, skill_id):
        raise fail("Skill nicht gefunden", 404)
    body = body or AccessUpdate()
    grants = [{**g.model_dump(), "access": "read"} for g in body.grants]
    try:
        access.set_access("skill", skill_id, body.is_public, grants)
    except ValueError as e:
        raise fail(str(e), 400)
    return access.get_access("skill", skill_id)
