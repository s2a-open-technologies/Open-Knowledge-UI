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

"""JSON-API: Benutzer, Gruppen, Freigaben und eigenes Passwort."""

from logging import getLogger

from fastapi import APIRouter

from app.api.errors import fail
from app.api.schemas.auth import ChangePasswordRequest
from app.api.schemas.common import Success
from app.api.schemas.users import (
    Access,
    AccessUpdate,
    AdminUser,
    Group,
    GroupCreate,
    GroupMembers,
    GroupRoles,
    GroupUpdate,
    ModelAccessUpdate,
    Permissions,
    Principals,
    Role,
    RoleCreate,
    RoleUpdate,
    UserCreate,
    UserUpdate,
)
from app.auth import access, permissions, roles, user_admin
from app.auth.auth import (
    AdminPanel,
    CurrentUser,
    GroupAdmin,
    KnowledgeSharer,
    ModelAccessAdmin,
    RoleAdmin,
    UserAdmin,
)
from app.chat.attachments import cleanup_session_attachments
from app.core import runtime
from app.llm import connections as models_store

router = APIRouter(prefix="/api", tags=["users"])

logger = getLogger(__name__)


# =============================================================================
# Eigenes Passwort
# =============================================================================


@router.post("/auth/change-password", response_model=Success)
def change_own_password(user: CurrentUser, body: ChangePasswordRequest | None = None):
    body = body or ChangePasswordRequest()
    user_admin.change_own_password(user["id"], body.old_password, body.new_password)
    return Success()


# =============================================================================
# Benutzer (Admin)
# =============================================================================


@router.get("/users", response_model=list[AdminUser])
def users_list(_user: UserAdmin):
    return user_admin.list_users()


@router.post("/users", response_model=AdminUser, status_code=201)
def users_create(_user: UserAdmin, body: UserCreate | None = None):
    body = body or UserCreate()
    return user_admin.create_user(
        body.username, body.display_name, body.password, body.role, actor=_user
    )


@router.patch("/users/{user_id}", response_model=AdminUser)
def users_update(user_id: int, user: UserAdmin, body: UserUpdate | None = None):
    data = body.model_dump(exclude_unset=True) if body else {}
    return user_admin.update_user(user_id, user["id"], data, actor=user)


@router.delete("/users/{user_id}", response_model=Success)
def users_delete(user_id: int, user: UserAdmin):
    session_ids = user_admin.delete_user(user_id, user["id"], actor=user)
    for sid in session_ids:
        cleanup_session_attachments(sid, runtime.state.client)
    return Success()


# =============================================================================
# Gruppen (Admin)
# =============================================================================


@router.get("/groups", response_model=list[Group])
def groups_list(_user: GroupAdmin):
    return user_admin.list_groups()


@router.post("/groups", response_model=Group, status_code=201)
def groups_create(_user: GroupAdmin, body: GroupCreate | None = None):
    body = body or GroupCreate()
    return user_admin.create_group(body.name, body.description, body.parent_id, actor=_user)


@router.patch("/groups/{group_id}", response_model=Group)
def groups_update(group_id: int, _user: GroupAdmin, body: GroupUpdate | None = None):
    return user_admin.update_group(
        group_id, body.model_dump(exclude_unset=True) if body else {}, actor=_user
    )


@router.delete("/groups/{group_id}", response_model=Success)
def groups_delete(group_id: int, _user: GroupAdmin):
    user_admin.delete_group(group_id)
    return Success()


@router.put("/groups/{group_id}/members", response_model=Group)
def groups_set_members(group_id: int, _user: GroupAdmin, body: GroupMembers | None = None):
    return user_admin.set_group_members(
        group_id, (body or GroupMembers()).user_ids, actor=_user
    )


# =============================================================================
# Freigaben
# =============================================================================


@router.put("/groups/{group_id}/roles", response_model=Group)
def groups_set_roles(group_id: int, _user: GroupAdmin, body: GroupRoles | None = None):
    return roles.set_group_roles(group_id, (body or GroupRoles()).role_ids, actor=_user)


# =============================================================================
# Rollen und Rechte
# =============================================================================


@router.get("/permissions", response_model=Permissions)
def permissions_list(_user: AdminPanel):
    """Rechtekatalog (Schluessel, Beschriftung, Bereich) fuer den Rollen-Dialog."""
    return {
        "permissions": [
            {"key": k, "label": label, "group": group}
            for k, label, group in permissions.CATALOG
        ]
    }


@router.get("/roles", response_model=list[Role])
def roles_list(_user: AdminPanel):
    return roles.list_roles()


@router.post("/roles", response_model=Role, status_code=201)
def roles_create(_user: RoleAdmin, body: RoleCreate | None = None):
    body = body or RoleCreate()
    return roles.create_role(body.name, body.description, body.permissions, actor=_user)


@router.patch("/roles/{role_id}", response_model=Role)
def roles_update(role_id: int, _user: RoleAdmin, body: RoleUpdate | None = None):
    return roles.update_role(
        role_id, body.model_dump(exclude_unset=True) if body else {}, actor=_user
    )


@router.delete("/roles/{role_id}", response_model=Success)
def roles_delete(role_id: int, _user: RoleAdmin):
    roles.delete_role(role_id)
    return Success()


@router.get("/principals", response_model=Principals)
def principals(_user: KnowledgeSharer):
    """Namen aller aktiven Nutzer und Gruppen fuer den Freigabe-Dialog."""
    return {
        "users": [
            {"id": u["id"], "name": u["display_name"], "username": u["username"]}
            for u in user_admin.list_users()
            if u["is_active"]
        ],
        "groups": [
            {"id": g["id"], "name": g["name"], "parent_id": g["parent_id"]}
            for g in user_admin.list_groups()
        ],
    }


def _grants(body: AccessUpdate) -> list[dict]:
    return [g.model_dump() for g in body.grants]


@router.get("/knowledge/{knowledge_id}/access", response_model=Access)
def knowledge_access_get(knowledge_id: int, user: KnowledgeSharer):
    if not access.can_access_knowledge(user, knowledge_id, "write"):
        raise fail("Knowledge nicht gefunden", 404)
    return access.get_access("knowledge", knowledge_id)


@router.put("/knowledge/{knowledge_id}/access", response_model=Access)
def knowledge_access_set(knowledge_id: int, user: KnowledgeSharer, body: AccessUpdate | None = None):
    if not access.can_access_knowledge(user, knowledge_id, "write"):
        raise fail("Knowledge nicht gefunden", 404)
    body = body or AccessUpdate()
    try:
        access.set_access("knowledge", knowledge_id, body.is_public, _grants(body))
    except ValueError as e:
        raise fail(str(e), 400)
    # Wer ein Knowledge verwaltet, soll sich beim Speichern nicht selbst
    # aussperren (z. B. Zeile in der Liste entfernt): Schreibrecht bleibt erhalten.
    if not access.can_access_knowledge(user, knowledge_id, "write"):
        access.add_grant("knowledge", knowledge_id, "user", user["id"], "write")
    return access.get_access("knowledge", knowledge_id)


@router.get("/models/access", response_model=Access)
def model_access_get(_user: ModelAccessAdmin, ref: str = ""):
    try:
        rid = access.model_resource_id(ref)
    except ValueError as e:
        raise fail(str(e), 400)
    if rid is None:
        # Nie angepasstes Basismodell: oeffentlich, ohne Grants.
        return {"is_public": True, "grants": []}
    return access.get_access("model", rid)


@router.put("/models/access", response_model=Access)
def model_access_set(_user: ModelAccessAdmin, body: ModelAccessUpdate | None = None):
    body = body or ModelAccessUpdate()
    try:
        rid = access.model_resource_id(body.ref)
        if rid is None:
            # Freigabe braucht eine Konfigurationszeile; sie entsteht hier.
            saved = models_store.save_model_config(body.ref, {"is_public": body.is_public})
            if not saved:
                raise fail("Modell oder Connection nicht gefunden", 404)
            rid = saved["id"]
        access.set_access("model", rid, body.is_public, _grants(body))
    except ValueError as e:
        raise fail(str(e), 400)
    return access.get_access("model", rid)
