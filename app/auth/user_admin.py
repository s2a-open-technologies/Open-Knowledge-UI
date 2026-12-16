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

"""Verwaltung von Benutzern und Gruppen (Admin)."""

import re
from logging import getLogger

from sqlalchemy import func
from werkzeug.security import generate_password_hash

from app.auth.users import ROLES  # noqa: F401  (eingebaute Rollen)
from app.core.database_service import get_db_service
from app.core.errors import DomainError
from app.core.models import (
    AuditLog,
    ChatAttachment,
    ChatSession,
    Group,
    GroupMember,
    Message,
    User,
    UserDocument,
    UserSummaryFile,
)

logger = getLogger(__name__)

MIN_PASSWORD_LENGTH = 4
_USERNAME_RE = re.compile(r"^[A-Za-z0-9._@-]{3,80}$")


class AdminError(DomainError):
    """Fachlicher Fehler mit HTTP-Status fuer die API."""


def _user_row(u: User, group_ids: list[int]) -> dict:
    return {
        "id": u.id,
        "username": u.username,
        "display_name": u.display_name or u.username,
        "role": u.role,
        "is_active": bool(u.is_active),
        "group_ids": sorted(group_ids),
        "auth_source": u.auth_source or "local",
        "created_at": u.created_at.isoformat() if u.created_at else None,
    }


def _validate_password(password: str) -> str:
    if len(password or "") < MIN_PASSWORD_LENGTH:
        raise AdminError(
            f"Passwort muss mindestens {MIN_PASSWORD_LENGTH} Zeichen haben"
        )
    return password


def change_own_password(user_id: int, old_password: str, new_password: str) -> None:
    """Eigenes Passwort aendern (Laenge, altes Passwort, Audit). Wirft ``AdminError``."""
    from app.auth import audit
    from app.auth.users import set_password, verify_password

    _validate_password(new_password)
    if not verify_password(user_id, old_password):
        raise AdminError("Altes Passwort ist falsch", 403)
    if not set_password(user_id, new_password):
        raise AdminError("Das Passwort dieses Kontos verwaltet der Anbieter")
    audit.record(
        audit.PASSWORD_CHANGE,
        actor_user_id=user_id,
        object_type="user",
        object_id=user_id,
    )


def _active_admin_count(db, excluding_id: int | None = None) -> int:
    q = db.query(User).filter_by(role="admin", is_active=True)
    if excluding_id is not None:
        q = q.filter(User.id != excluding_id)
    return q.count()


# --------------------------------------------------------------------------
# Benutzer
# --------------------------------------------------------------------------


def ensure_can_grant(actor: dict | None, wanted: set[str], what: str = "diese Rechte") -> None:
    """Wer Rechte vergibt, darf nur vergeben, was er selbst hat (Schutz vor Rechteausweitung).

    ``actor=None`` steht fuer interne Aufrufe ohne Anfrage und prueft nichts. Der Platzhalter ``*``
    (alle Rechte) darf nur vergeben, wer ihn selbst hat.
    """
    if actor is None or not wanted:
        return
    from app.auth import permissions
    from app.auth.users import permissions_of

    have = permissions_of(actor)
    missing = sorted(p for p in wanted if not permissions.allows(have, p))
    if missing:
        raise AdminError(
            f"Du kannst {what} nicht vergeben: sie gehen über deine eigenen Rechte hinaus", 403
        )


def _ensure_role_grantable(actor: dict | None, role: str, db=None) -> None:
    from app.auth import rbac

    if db is None:
        with get_db_service().session_scope(commit=False) as own:
            return _ensure_role_grantable(actor, role, own)
    ensure_can_grant(actor, rbac.role_permission_set(db, role_names=[role]), "diese Rolle")


def _ensure_can_manage(db, actor: dict | None, target: User) -> None:
    """Konten mit mehr Rechten als der Handelnde (direkt oder ueber Gruppen) sind tabu: Passwort,
    Rolle und Loeschen dieser Konten waeren sonst ein Weg zur Rechteausweitung."""
    if actor is None or target.id == actor.get("id"):
        return
    from app.auth import rbac

    ensure_can_grant(
        actor,
        rbac.effective_permissions(db, target.role, target.id),
        "Konten mit diesen Rechten zu ändern",
    )


def _check_role(role: str) -> None:
    from app.auth.roles import role_names

    if role not in role_names():
        raise AdminError("Ungültige Rolle")


def list_users() -> list[dict]:
    with get_db_service().session_scope(commit=False) as db:
        groups: dict[int, list[int]] = {}
        for m in db.query(GroupMember):
            groups.setdefault(m.user_id, []).append(m.group_id)
        return [
            _user_row(u, groups.get(u.id, [])) for u in db.query(User).order_by(User.id)
        ]


def create_user(
    username: str, display_name: str, password: str, role: str, actor: dict | None = None
) -> dict:
    username = (username or "").strip()
    if not _USERNAME_RE.match(username):
        raise AdminError(
            "Benutzername: 3–80 Zeichen aus Buchstaben, Ziffern und . _ @ -"
        )
    _check_role(role)
    _ensure_role_grantable(actor, role)
    _validate_password(password)

    with get_db_service().session_scope() as db:
        if db.query(User).filter(func.lower(User.username) == username.lower()).first():
            raise AdminError("Benutzername ist bereits vergeben", 409)
        u = User(
            username=username,
            display_name=(display_name or "").strip() or username,
            password_hash=generate_password_hash(password),
            role=role,
            is_active=True,
        )
        db.add(u)
        db.commit()
        from app.auth import audit

        audit.record(
            audit.USER_CREATE,
            actor_user_id=u.id,
            object_type="user",
            object_id=u.id,
            detail={"rolle": role},
        )
        return _user_row(u, [])


def update_user(user_id: int, actor_id: int, data: dict, actor: dict | None = None) -> dict:
    """Aktualisiert Name, Rolle, Aktiv-Status oder Passwort.

    Schutz vor Aussperren: Rolle und Aktiv-Status des eigenen Kontos sowie die
    letzte aktive Admin-Rolle sind nicht aenderbar.
    """
    with get_db_service().session_scope() as db:
        u = db.query(User).filter_by(id=user_id).first()
        if not u:
            raise AdminError("Benutzer nicht gefunden", 404)

        new_role = data.get("role", u.role)
        new_active = bool(data.get("is_active", u.is_active))
        _check_role(new_role)
        _ensure_can_manage(db, actor, u)
        if new_role != u.role:
            _ensure_role_grantable(actor, new_role, db)

        loses_admin = (
            u.role == "admin"
            and u.is_active
            and (new_role != "admin" or not new_active)
        )
        if user_id == actor_id and (new_role != u.role or new_active != u.is_active):
            raise AdminError(
                "Eigene Rolle und eigenen Status kannst du nicht ändern", 409
            )
        if loses_admin and _active_admin_count(db, excluding_id=user_id) == 0:
            raise AdminError("Der letzte aktive Admin kann nicht entfernt werden", 409)

        changes = {}
        if new_role != u.role:
            changes["rolle_alt"] = u.role
        if new_active != u.is_active:
            changes["aktiv_alt"] = u.is_active
        u.role, u.is_active = new_role, new_active
        if "display_name" in data:
            u.display_name = (data["display_name"] or "").strip() or u.username
        if data.get("password"):
            if (u.auth_source or "local") != "local":
                raise AdminError(
                    "Das Passwort externer Konten verwaltet der Anmeldedienst", 400
                )
            u.password_hash = generate_password_hash(
                _validate_password(data["password"])
            )
            changes["passwort"] = True
        db.commit()
        from app.auth import audit

        audit.record(
            audit.USER_UPDATE,
            actor_user_id=actor_id,
            actor_name=None,
            object_type="user",
            object_id=user_id,
            detail=changes,
        )
        if changes.get("passwort") and user_id != actor_id:
            audit.record(
                audit.PASSWORD_RESET_BY_ADMIN,
                actor_user_id=actor_id,
                object_type="user",
                object_id=user_id,
                detail={"name": u.username},
            )
        groups = [m.group_id for m in db.query(GroupMember).filter_by(user_id=user_id)]
        return _user_row(u, groups)


def delete_user(user_id: int, actor_id: int, actor: dict | None = None) -> list[str]:
    """Loescht den Benutzer samt Chats, Gruppenmitgliedschaften und Grants.

    Returns:
        Die IDs der geloeschten Chat-Sessions (fuer das Aufraeumen der Anhaenge).
    """
    with get_db_service().session_scope() as db:
        u = db.query(User).filter_by(id=user_id).first()
        if not u:
            raise AdminError("Benutzer nicht gefunden", 404)
        if user_id == actor_id:
            raise AdminError("Du kannst dich nicht selbst löschen", 409)
        _ensure_can_manage(db, actor, u)
        if u.role == "admin" and u.is_active and _active_admin_count(db, user_id) == 0:
            raise AdminError("Der letzte aktive Admin kann nicht gelöscht werden", 409)

        session_ids = [s.id for s in db.query(ChatSession).filter_by(user_id=user_id)]
        if session_ids:
            db.query(Message).filter(Message.session_id.in_(session_ids)).delete(
                synchronize_session=False
            )
            db.query(ChatSession).filter(ChatSession.id.in_(session_ids)).delete(
                synchronize_session=False
            )
        db.query(GroupMember).filter_by(user_id=user_id).delete()
        # Alle Verweise auf users.id loesen, sonst scheitert das Loeschen auf Postgres am
        # Fremdschluessel. Anhang-Dateien und -Vektoren raeumt der Aufrufer danach weg.
        db.query(ChatAttachment).filter_by(user_id=user_id).delete(
            synchronize_session=False
        )
        db.query(UserSummaryFile).filter_by(user_id=user_id).delete(
            synchronize_session=False
        )
        # Dokumente in gemeinsamen Knowledge-Bereichen bleiben, nur ohne Uploader
        db.query(UserDocument).filter_by(uploaded_by=user_id).update(
            {UserDocument.uploaded_by: None}, synchronize_session=False
        )
        # Audit-Eintraege bleiben, der Name steht in actor_name
        db.query(AuditLog).filter_by(actor_user_id=user_id).update(
            {AuditLog.actor_user_id: None}, synchronize_session=False
        )
        from app.skills.prompts import delete_user_prompts
        from app.mcp.servers import delete_user_mcp
        from app.skills.skills import delete_user_skills

        delete_user_prompts(db, user_id)
        delete_user_skills(db, user_id)
        delete_user_mcp(db, user_id)
        user_uuid = u.uuid
        db.delete(u)
        db.commit()
        from app.auth import audit

        audit.record(
            audit.USER_DELETE,
            actor_user_id=actor_id,
            object_type="user",
            object_id=user_id,
            detail={"name": u.username},
        )

    from app.auth.access import delete_grants_for_principal

    delete_grants_for_principal("user", user_id)
    # Eigene Ablagen (Analysen) des Nutzers
    import shutil

    from app.chat import summaries

    shutil.rmtree(summaries.user_dir(user_id), ignore_errors=True)
    # Crypto-Shredding: Chats, Anhaenge und Analysen sind ohne den Schluessel unlesbar, auch in Backups
    from app.core import keys

    keys.shred(keys.USER, user_uuid)
    keys.forget(keys.USER, user_id)
    return session_ids


# --------------------------------------------------------------------------
# Gruppen
# --------------------------------------------------------------------------


def _group_row(g: Group, member_ids: list[int]) -> dict:
    from sqlalchemy.orm import object_session

    from app.core.models import GroupRole

    db = object_session(g)
    role_ids = (
        [r.role_id for r in db.query(GroupRole).filter_by(group_id=g.id)] if db else []
    )
    return {
        "role_ids": sorted(role_ids),
        "id": g.id,
        "name": g.name,
        "description": g.description or "",
        "parent_id": g.parent_id,
        "member_ids": sorted(member_ids),
    }


def list_groups() -> list[dict]:
    with get_db_service().session_scope(commit=False) as db:
        members: dict[int, list[int]] = {}
        for m in db.query(GroupMember):
            members.setdefault(m.group_id, []).append(m.user_id)
        return [
            _group_row(g, members.get(g.id, []))
            for g in db.query(Group).order_by(func.lower(Group.name))
        ]


def _check_group_name(db, name: str, exclude_id: int | None = None) -> str:
    name = (name or "").strip()
    if not name or len(name) > 80:
        raise AdminError("Gruppenname: 1–80 Zeichen")
    q = db.query(Group).filter(func.lower(Group.name) == name.lower())
    if exclude_id is not None:
        q = q.filter(Group.id != exclude_id)
    if q.first():
        raise AdminError("Gruppenname ist bereits vergeben", 409)
    return name


def _ensure_parent_grantable(db, actor: dict | None, parent_id: int | None) -> None:
    """Unter eine Obergruppe zu haengen, gibt den Mitgliedern deren Rollen (und die der Vorfahren)."""
    from app.auth import rbac

    ensure_can_grant(
        actor, rbac.group_inherited_permissions(db, parent_id), "die Rechte der Obergruppe"
    )


def _check_parent(db, parent_id, group_id: int | None = None) -> int | None:
    """Obergruppe pruefen: existiert, nicht die Gruppe selbst oder eine ihrer Untergruppen (kein Zyklus)."""
    if parent_id is None:
        return None
    try:
        parent_id = int(parent_id)
    except (TypeError, ValueError):
        raise AdminError("Ungültige Obergruppe") from None
    if not db.query(Group).filter_by(id=parent_id).first():
        raise AdminError("Obergruppe nicht gefunden", 404)
    if group_id is not None:
        parents = dict(db.query(Group.id, Group.parent_id))
        node, seen = parent_id, set()
        while node is not None and node not in seen:
            if node == group_id:
                raise AdminError("Eine Gruppe kann nicht unter sich selbst oder ihrer Untergruppe liegen")
            seen.add(node)
            node = parents.get(node)
    return parent_id


def create_group(
    name: str, description: str = "", parent_id: int | None = None, actor: dict | None = None
) -> dict:
    with get_db_service().session_scope() as db:
        _ensure_parent_grantable(db, actor, parent_id)
        g = Group(
            name=_check_group_name(db, name),
            description=(description or "").strip(),
            parent_id=_check_parent(db, parent_id),
        )
        db.add(g)
        db.commit()
        from app.auth import audit

        audit.record(
            audit.GROUP_CREATE,
            object_type="group",
            object_id=g.id,
            detail={"name": g.name},
        )
        return _group_row(g, [])


def update_group(group_id: int, data: dict, actor: dict | None = None) -> dict:
    with get_db_service().session_scope() as db:
        g = db.query(Group).filter_by(id=group_id).first()
        if not g:
            raise AdminError("Gruppe nicht gefunden", 404)
        if "name" in data:
            g.name = _check_group_name(db, data["name"], exclude_id=group_id)
        if "description" in data:
            g.description = (data["description"] or "").strip()
        if "parent_id" in data:
            new_parent = _check_parent(db, data["parent_id"], group_id)
            if new_parent != g.parent_id:
                _ensure_parent_grantable(db, actor, new_parent)
            g.parent_id = new_parent
        db.commit()
        from app.auth import audit

        audit.record(
            audit.GROUP_UPDATE,
            object_type="group",
            object_id=g.id,
            detail={"name": g.name},
        )
        members = [
            m.user_id for m in db.query(GroupMember).filter_by(group_id=group_id)
        ]
        return _group_row(g, members)


def set_group_members(group_id: int, user_ids: list[int], actor: dict | None = None) -> dict:
    with get_db_service().session_scope() as db:
        g = db.query(Group).filter_by(id=group_id).first()
        if not g:
            raise AdminError("Gruppe nicht gefunden", 404)
        try:
            wanted = {int(i) for i in user_ids or []}
        except (TypeError, ValueError):
            raise AdminError("Ungültige Benutzer-IDs") from None
        existing = {u.id for u in db.query(User).filter(User.id.in_(wanted))}
        if existing != wanted:
            raise AdminError("Mindestens ein Benutzer existiert nicht")
        added = wanted - {m.user_id for m in db.query(GroupMember).filter_by(group_id=group_id)}
        if added:
            # Neue Mitglieder erben die Rechte der Gruppe und ihrer Obergruppen
            from app.auth import rbac

            ensure_can_grant(
                actor, rbac.group_inherited_permissions(db, group_id), "die Rechte dieser Gruppe"
            )
        db.query(GroupMember).filter_by(group_id=group_id).delete()
        for uid in sorted(wanted):
            db.add(GroupMember(group_id=group_id, user_id=uid))
        db.commit()
        from app.auth import audit

        audit.record(
            audit.GROUP_MEMBERS_SET,
            object_type="group",
            object_id=group_id,
            detail={"mitglieder": sorted(wanted)},
        )
        return _group_row(g, sorted(wanted))


def delete_group(group_id: int) -> None:
    with get_db_service().session_scope() as db:
        g = db.query(Group).filter_by(id=group_id).first()
        if not g:
            raise AdminError("Gruppe nicht gefunden", 404)
        db.query(GroupMember).filter_by(group_id=group_id).delete()
        # Untergruppen ruecken zur Obergruppe der geloeschten Gruppe auf
        db.query(Group).filter_by(parent_id=group_id).update(
            {"parent_id": g.parent_id}, synchronize_session=False
        )
        db.delete(g)
        db.commit()
        from app.auth import audit

        audit.record(
            audit.GROUP_DELETE,
            object_type="group",
            object_id=group_id,
            detail={"name": g.name},
        )

    from app.auth.access import delete_grants_for_principal

    delete_grants_for_principal("group", group_id)
