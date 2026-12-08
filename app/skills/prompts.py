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


"""
Gespeicherte Prompts: Textvorlagen mit Platzhaltern ``{{name}}``, die der Chat per ``/`` einfuegt.

Ein Prompt gehoert seinem Ersteller (``owner_id``). Andere sehen ihn, wenn er oeffentlich ist oder ihnen bzw.
einer ihrer Gruppen freigegeben wurde (``ResourceGrant`` mit Typ ``prompt``, nur lesen). Bearbeiten und
loeschen darf nur der Besitzer.
"""

import re

from app.auth import access
from app.core.database_service import get_db_service
from app.core.models import Prompt, ResourceGrant, User

NAME_MAX = 60
DESCRIPTION_MAX = 300
BODY_MAX = 20000
PER_USER_MAX = 200

_NAME = re.compile(r"^[\w][\w .-]*$", re.UNICODE)
PLACEHOLDER = re.compile(r"\{\{\s*([\w .-]{1,40}?)\s*\}\}", re.UNICODE)


class PromptError(ValueError):
    """Eingabefehler (Meldung auf Deutsch, geht so an den Nutzer)."""


def enabled() -> bool:
    from app.core.settings_service import SettingsService

    with get_db_service().session_scope(commit=False) as db:
        return SettingsService(db).get_bool("PROMPTS_ENABLED", True)


def placeholders(body: str) -> list[str]:
    """Namen der Platzhalter in der Reihenfolge des ersten Vorkommens."""
    seen: list[str] = []
    for m in PLACEHOLDER.finditer(body or ""):
        if m.group(1) not in seen:
            seen.append(m.group(1))
    return seen


def _clean(name, description, body) -> tuple[str, str, str]:
    name = (name or "").strip().lstrip("/").strip()
    description = (description or "").strip()
    body = (body or "").strip()
    if not name:
        raise PromptError("Bitte einen Namen angeben")
    if len(name) > NAME_MAX or not _NAME.match(name):
        raise PromptError(
            f"Der Name darf höchstens {NAME_MAX} Zeichen haben und nur Buchstaben, Ziffern, Leerzeichen, Punkt und Bindestrich enthalten"
        )
    if len(description) > DESCRIPTION_MAX:
        raise PromptError(f"Die Beschreibung darf höchstens {DESCRIPTION_MAX} Zeichen haben")
    if not body:
        raise PromptError("Der Prompt-Text darf nicht leer sein")
    if len(body) > BODY_MAX:
        raise PromptError(f"Der Prompt-Text darf höchstens {BODY_MAX} Zeichen haben")
    return name, description, body


def _view(p: Prompt, user: dict, owner_name: str | None = None) -> dict:
    return {
        "id": p.id,
        "name": p.name,
        "description": p.description or "",
        "body": p.body,
        "placeholders": placeholders(p.body),
        "is_public": bool(p.is_public),
        "owner_id": p.owner_id,
        "owner": owner_name,
        "mine": p.owner_id == user["id"],
        "updated_at": p.updated_at.isoformat() if p.updated_at else None,
    }


def _owner_names(db, prompts) -> dict[int, str]:
    ids = {p.owner_id for p in prompts}
    if not ids:
        return {}
    return {
        u.id: (u.display_name or u.username)
        for u in db.query(User).filter(User.id.in_(ids))
    }


def _can_read(db, user: dict, p: Prompt) -> bool:
    return (
        p.owner_id == user["id"]
        or bool(p.is_public)
        or access._granted(db, user, "prompt", p.id, "read")
    )


def list_prompts(user: dict) -> list[dict]:
    """Eigene und fuer den Nutzer sichtbare Prompts, eigene zuerst, dann nach Name."""
    with get_db_service().session_scope(commit=False) as db:
        rows = [p for p in db.query(Prompt) if _can_read(db, user, p)]
        names = _owner_names(db, rows)
        rows.sort(key=lambda p: (p.owner_id != user["id"], p.name.lower()))
        return [_view(p, user, names.get(p.owner_id)) for p in rows]


def get_prompt(user: dict, prompt_id: int) -> dict | None:
    with get_db_service().session_scope(commit=False) as db:
        p = db.query(Prompt).filter_by(id=prompt_id).first()
        if p is None or not _can_read(db, user, p):
            return None
        return _view(p, user, _owner_names(db, [p]).get(p.owner_id))


def create_prompt(user: dict, name, description, body) -> dict:
    name, description, body = _clean(name, description, body)
    with get_db_service().session_scope() as db:
        if db.query(Prompt).filter_by(owner_id=user["id"]).count() >= PER_USER_MAX:
            raise PromptError(f"Es sind höchstens {PER_USER_MAX} eigene Prompts möglich")
        if db.query(Prompt).filter_by(owner_id=user["id"], name=name).first():
            raise PromptError("Du hast schon einen Prompt mit diesem Namen")
        p = Prompt(owner_id=user["id"], name=name, description=description, body=body)
        db.add(p)
        db.commit()
        return _view(p, user)


def update_prompt(user: dict, prompt_id: int, name, description, body) -> dict | None:
    """Nur der Besitzer; ``None`` wenn es den Prompt nicht gibt oder er nicht gehoert."""
    name, description, body = _clean(name, description, body)
    with get_db_service().session_scope() as db:
        p = db.query(Prompt).filter_by(id=prompt_id, owner_id=user["id"]).first()
        if p is None:
            return None
        clash = db.query(Prompt).filter_by(owner_id=user["id"], name=name).first()
        if clash is not None and clash.id != p.id:
            raise PromptError("Du hast schon einen Prompt mit diesem Namen")
        p.name, p.description, p.body = name, description, body
        db.commit()
        return _view(p, user)


def delete_prompt(user: dict, prompt_id: int) -> bool:
    with get_db_service().session_scope() as db:
        p = db.query(Prompt).filter_by(id=prompt_id, owner_id=user["id"]).first()
        if p is None:
            return False
        db.query(ResourceGrant).filter_by(
            resource_type="prompt", resource_id=str(p.id)
        ).delete()
        db.delete(p)
        db.commit()
        return True


def is_owner(user: dict, prompt_id: int) -> bool:
    with get_db_service().session_scope(commit=False) as db:
        return (
            db.query(Prompt).filter_by(id=prompt_id, owner_id=user["id"]).first()
            is not None
        )


def delete_user_prompts(db, user_id: int) -> None:
    """Beim Loeschen eines Kontos: seine Prompts samt Freigaben entfernen."""
    for p in db.query(Prompt).filter_by(owner_id=user_id).all():
        db.query(ResourceGrant).filter_by(
            resource_type="prompt", resource_id=str(p.id)
        ).delete()
        db.delete(p)
