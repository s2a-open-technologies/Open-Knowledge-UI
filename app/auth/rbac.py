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

"""Wirksame Gruppen und Rechte eines Kontos (Gruppen samt Obergruppen, Rollen, Rechte)."""

from app.auth import permissions
from app.core.models import Group, GroupMember, GroupRole, Role, RolePermission


def ensure_builtin_roles(db) -> None:
    """Legt die eingebauten Rollen samt Rechten an (idempotent; auch ohne Migration, z. B. frische Datenbank)."""
    for name, perms in permissions.BUILTIN.items():
        role = db.query(Role).filter_by(name=name).first()
        if role is None:
            role = Role(
                name=name,
                description=permissions.BUILTIN_DESCRIPTIONS.get(name, ""),
                builtin=True,
            )
            db.add(role)
            db.flush()
        have = {p.permission for p in db.query(RolePermission).filter_by(role_id=role.id)}
        for permission in perms:
            if permission not in have:
                db.add(RolePermission(role_id=role.id, permission=permission))


def effective_group_ids(db, user_id: int) -> set[int]:
    """Direkte Gruppen des Kontos plus alle Obergruppen (Baum, mit Zyklenschutz)."""
    direct = {m.group_id for m in db.query(GroupMember).filter_by(user_id=user_id)}
    if not direct:
        return direct
    parents = dict(db.query(Group.id, Group.parent_id))
    result = set(direct)
    for gid in direct:
        seen = {gid}
        parent = parents.get(gid)
        while parent is not None and parent not in seen:
            result.add(parent)
            seen.add(parent)
            parent = parents.get(parent)
    return result


def _role_permissions(db, role_ids: set[int]) -> set[str]:
    if not role_ids:
        return set()
    return {
        p.permission
        for p in db.query(RolePermission).filter(RolePermission.role_id.in_(role_ids))
    }


def role_permission_set(db, role_names=(), role_ids=()) -> set[str]:
    """Rechte der genannten Rollen (nach Name und/oder ID); eingebaute Rollen auch ohne Tabellenzeile."""
    ids = set(role_ids)
    names = set(role_names)
    if names:
        ids |= {r.id for r in db.query(Role).filter(Role.name.in_(names))}
    found = _role_permissions(db, ids)
    for name in names:
        if name in permissions.BUILTIN:
            found |= set(permissions.BUILTIN[name])
    return found


def group_inherited_permissions(db, group_id: int | None) -> set[str]:
    """Rechte, die Mitglieder der Gruppe durch deren Rollen und die der Obergruppen bekommen."""
    if group_id is None:
        return set()
    parents = dict(db.query(Group.id, Group.parent_id))
    chain, node = [], group_id
    while node is not None and node not in chain:
        chain.append(node)
        node = parents.get(node)
    role_ids = {r.role_id for r in db.query(GroupRole).filter(GroupRole.group_id.in_(chain))}
    return _role_permissions(db, role_ids)


def effective_permissions(db, role_name: str, user_id: int) -> set[str]:
    """Rechte der direkten Rolle plus die der Rollen aller wirksamen Gruppen.

    Eine direkte Rolle, die es nicht (mehr) gibt, gibt keine Rechte; nur die eingebauten Rollen
    fallen auf ihre festen Rechte zurueck (z. B. vor der Migration).
    """
    role_ids: set[int] = set()
    direct = db.query(Role).filter_by(name=role_name).first()
    if direct is not None:
        role_ids.add(direct.id)
    groups = effective_group_ids(db, user_id)
    if groups:
        role_ids |= {
            r.role_id for r in db.query(GroupRole).filter(GroupRole.group_id.in_(groups))
        }
    found = _role_permissions(db, role_ids)
    if direct is None and role_name in permissions.BUILTIN:
        found |= set(permissions.BUILTIN[role_name])
    return found
