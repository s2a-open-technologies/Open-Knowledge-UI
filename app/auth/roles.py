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

"""Rollen verwalten: anlegen, aendern, loeschen und Gruppen zuordnen (``roles.manage``/``groups.manage``)."""

from app.auth import audit, permissions
from app.auth import rbac
from app.auth.user_admin import AdminError, ensure_can_grant
from app.core.database_service import get_db_service
from app.core.models import Group, GroupRole, Role, RolePermission, User


def role_names() -> set[str]:
    """Namen aller Rollen (gueltige Werte von ``users.role``)."""
    with get_db_service().session_scope(commit=False) as db:
        return {r.name for r in db.query(Role)} | set(permissions.BUILTIN)


def _row(db, role: Role) -> dict:
    perms = sorted(p.permission for p in db.query(RolePermission).filter_by(role_id=role.id))
    return {
        "id": role.id,
        "name": role.name,
        "description": role.description or "",
        "builtin": bool(role.builtin),
        "permissions": perms,
        "user_count": db.query(User).filter_by(role=role.name).count(),
        "group_ids": sorted(
            g.group_id for g in db.query(GroupRole).filter_by(role_id=role.id)
        ),
    }


def list_roles() -> list[dict]:
    with get_db_service().session_scope(commit=False) as db:
        order = {name: i for i, name in enumerate(permissions.BUILTIN)}
        roles = sorted(
            db.query(Role), key=lambda r: (order.get(r.name, 99), r.name.lower())
        )
        return [_row(db, r) for r in roles]


def _check_name(db, name: str, exclude_id: int | None = None) -> str:
    name = (name or "").strip()
    if not name or len(name) > 60:
        raise AdminError("Rollenname: 1–60 Zeichen")
    q = db.query(Role).filter(Role.name.ilike(name))
    if exclude_id is not None:
        q = q.filter(Role.id != exclude_id)
    if q.first() or name.lower() in permissions.BUILTIN:
        raise AdminError("Rollenname ist bereits vergeben", 409)
    return name


def _check_permissions(values) -> list[str]:
    wanted = sorted({str(v) for v in values or []})
    unknown = [p for p in wanted if p not in permissions.KEYS]
    if unknown:
        raise AdminError(f"Unbekanntes Recht: {unknown[0]}")
    return wanted


def create_role(
    name: str, description: str = "", perms=None, actor: dict | None = None
) -> dict:
    with get_db_service().session_scope() as db:
        ensure_can_grant(actor, set(_check_permissions(perms)), "diese Rechte")
        role = Role(
            name=_check_name(db, name), description=(description or "").strip(), builtin=False
        )
        db.add(role)
        db.flush()
        for p in _check_permissions(perms):
            db.add(RolePermission(role_id=role.id, permission=p))
        db.commit()
        audit.record(
            audit.ROLE_CREATE, object_type="role", object_id=role.id, detail={"name": role.name}
        )
        return _row(db, role)


def update_role(role_id: int, data: dict, actor: dict | None = None) -> dict:
    with get_db_service().session_scope() as db:
        role = db.query(Role).filter_by(id=role_id).first()
        if not role:
            raise AdminError("Rolle nicht gefunden", 404)
        if role.builtin:
            raise AdminError("Eingebaute Rollen lassen sich nicht ändern", 409)
        # Eine Rolle mit mehr Rechten, als der Handelnde hat, laesst er nicht anfassen
        ensure_can_grant(
            actor, rbac.role_permission_set(db, role_ids=[role_id]), "die Rechte dieser Rolle"
        )
        if "name" in data:
            new = _check_name(db, data["name"], exclude_id=role_id)
            if new != role.name:
                db.query(User).filter_by(role=role.name).update(
                    {"role": new}, synchronize_session=False
                )
                role.name = new
        if "description" in data:
            role.description = (data["description"] or "").strip()
        if "permissions" in data:
            wanted = _check_permissions(data["permissions"])
            ensure_can_grant(actor, set(wanted), "diese Rechte")
            db.query(RolePermission).filter_by(role_id=role_id).delete()
            for p in wanted:
                db.add(RolePermission(role_id=role_id, permission=p))
        db.commit()
        audit.record(
            audit.ROLE_UPDATE, object_type="role", object_id=role_id, detail={"name": role.name}
        )
        return _row(db, role)


def delete_role(role_id: int) -> None:
    with get_db_service().session_scope() as db:
        role = db.query(Role).filter_by(id=role_id).first()
        if not role:
            raise AdminError("Rolle nicht gefunden", 404)
        if role.builtin:
            raise AdminError("Eingebaute Rollen lassen sich nicht löschen", 409)
        users = db.query(User).filter_by(role=role.name).count()
        groups = db.query(GroupRole).filter_by(role_id=role_id).count()
        if users or groups:
            raise AdminError(
                f"Die Rolle wird noch verwendet ({users} Benutzer, {groups} Gruppen)", 409
            )
        name = role.name
        db.delete(role)
        db.commit()
        audit.record(
            audit.ROLE_DELETE, object_type="role", object_id=role_id, detail={"name": name}
        )


def set_group_roles(group_id: int, role_ids: list[int], actor: dict | None = None) -> dict:
    """Ersetzt die Rollen einer Gruppe; liefert die Gruppenzeile (``user_admin.list_groups``-Form)."""
    from app.auth import user_admin

    with get_db_service().session_scope() as db:
        if not db.query(Group).filter_by(id=group_id).first():
            raise AdminError("Gruppe nicht gefunden", 404)
        try:
            wanted = {int(i) for i in role_ids or []}
        except (TypeError, ValueError):
            raise AdminError("Ungültige Rollen-IDs") from None
        if {r.id for r in db.query(Role).filter(Role.id.in_(wanted))} != wanted:
            raise AdminError("Mindestens eine Rolle existiert nicht")
        # Nur neu hinzukommende Rollen muessen zu den eigenen Rechten passen
        present = {r.role_id for r in db.query(GroupRole).filter_by(group_id=group_id)}
        ensure_can_grant(
            actor, rbac.role_permission_set(db, role_ids=wanted - present), "diese Rollen"
        )
        db.query(GroupRole).filter_by(group_id=group_id).delete()
        for rid in sorted(wanted):
            db.add(GroupRole(group_id=group_id, role_id=rid))
        db.commit()
        audit.record(
            audit.GROUP_ROLES_SET,
            object_type="group",
            object_id=group_id,
            detail={"rollen": sorted(wanted)},
        )
    return next(g for g in user_admin.list_groups() if g["id"] == group_id)
