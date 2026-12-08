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
Skills: Arbeitsanleitungen (Markdown) mit Textdateien und optionalen Python-Skripten.

Ein Skill gehoert seinem Ersteller. Andere sehen und nutzen ihn, wenn er oeffentlich ist oder ihnen bzw.
einer ihrer Gruppen freigegeben wurde (``ResourceGrant`` Typ ``skill``, nur lesen); bearbeiten und loeschen
darf nur der Besitzer. Das Austauschformat ist ein ZIP mit ``SKILL.md`` (Kopf ``name``/``description``, darunter
die Anweisungen) und den Dateien daneben, so wie Claude-Skills aufgebaut sind.

Dateien sind Text (Hoechstgroessen unten). Skripte (``.py``) darf nur pflegen, wer ``skills.scripts`` hat und
solange ``SKILL_SCRIPTS_ENABLED`` an ist; ausgefuehrt werden sie ausschliesslich im Worker.
"""

import io
import posixpath
import re
import zipfile

from app.auth import access
from app.auth.users import has_permission
from app.core.database_service import get_db_service
from app.core.models import ResourceGrant, Skill, SkillFile, User

NAME_MAX = 60
DESCRIPTION_MAX = 300
INSTRUCTIONS_MAX = 20000
FILE_MAX_BYTES = 200_000
TOTAL_MAX_BYTES = 2_000_000
FILES_MAX = 20
PER_USER_MAX = 100
DOC_SUFFIXES = (".md", ".txt", ".csv", ".json", ".yaml", ".yml")
SCRIPT_SUFFIX = ".py"

_NAME = re.compile(r"^[\w][\w .-]*$", re.UNICODE)
_PATH = re.compile(r"^[\w][\w .-]*(/[\w][\w .-]*){0,2}$", re.UNICODE)


class SkillError(ValueError):
    """Eingabefehler (Meldung auf Deutsch, geht so an den Nutzer)."""


def _setting_on(key: str, default: bool) -> bool:
    from app.core.settings_service import SettingsService

    with get_db_service().session_scope(commit=False) as db:
        return SettingsService(db).get_bool(key, default)


def enabled() -> bool:
    return _setting_on("SKILLS_ENABLED", True)


def scripts_enabled() -> bool:
    return enabled() and _setting_on("SKILL_SCRIPTS_ENABLED", False)


def file_kind(path: str) -> str:
    return "script" if path.lower().endswith(SCRIPT_SUFFIX) else "doc"


def clean_path(path: str) -> str:
    path = (path or "").strip().replace("\\", "/").lstrip("/")
    if (
        not path
        or path.upper() == "SKILL.MD"
        or ".." in path.split("/")
        or not _PATH.match(path)
        or len(path) > 200
    ):
        raise SkillError(
            "Ungültiger Dateiname: erlaubt sind Buchstaben, Ziffern, Leerzeichen, Punkt, Bindestrich und höchstens zwei Ordner"
        )
    if not path.lower().endswith(DOC_SUFFIXES + (SCRIPT_SUFFIX,)):
        raise SkillError(
            f"Erlaubte Dateiarten: {', '.join(DOC_SUFFIXES)} und {SCRIPT_SUFFIX} (Skript)"
        )
    return path


def _clean(name, description, instructions) -> tuple[str, str, str]:
    name = (name or "").strip()
    description = (description or "").strip()
    instructions = (instructions or "").strip()
    if not name:
        raise SkillError("Bitte einen Namen angeben")
    if len(name) > NAME_MAX or not _NAME.match(name):
        raise SkillError(
            f"Der Name darf höchstens {NAME_MAX} Zeichen haben und nur Buchstaben, Ziffern, Leerzeichen, Punkt und Bindestrich enthalten"
        )
    if len(description) > DESCRIPTION_MAX:
        raise SkillError(f"Die Beschreibung darf höchstens {DESCRIPTION_MAX} Zeichen haben")
    if not instructions:
        raise SkillError("Die Anweisungen dürfen nicht leer sein")
    if len(instructions) > INSTRUCTIONS_MAX:
        raise SkillError(f"Die Anweisungen dürfen höchstens {INSTRUCTIONS_MAX} Zeichen haben")
    return name, description, instructions


def _owner_names(db, skills) -> dict[int, str]:
    ids = {s.owner_id for s in skills}
    if not ids:
        return {}
    return {
        u.id: (u.display_name or u.username)
        for u in db.query(User).filter(User.id.in_(ids))
    }


def _files(db, skill_id: int) -> list[SkillFile]:
    return db.query(SkillFile).filter_by(skill_id=skill_id).order_by(SkillFile.path).all()


def _view(db, s: Skill, user: dict, owner: str | None, detail: bool) -> dict:
    files = _files(db, s.id)
    out = {
        "id": s.id,
        "name": s.name,
        "description": s.description or "",
        "is_public": bool(s.is_public),
        "owner_id": s.owner_id,
        "owner": owner,
        "mine": s.owner_id == user["id"],
        "version": s.version,
        "has_scripts": any(f.kind == "script" for f in files),
        "files": [{"path": f.path, "kind": f.kind, "size": f.size} for f in files],
        "updated_at": s.updated_at.isoformat() if s.updated_at else None,
    }
    if detail:
        out["instructions"] = s.instructions
    return out


def _can_read(db, user: dict, s: Skill) -> bool:
    return (
        s.owner_id == user["id"]
        or bool(s.is_public)
        or access._granted(db, user, "skill", s.id, "read")
    )


def list_skills(user: dict) -> list[dict]:
    with get_db_service().session_scope(commit=False) as db:
        rows = [s for s in db.query(Skill) if _can_read(db, user, s)]
        names = _owner_names(db, rows)
        rows.sort(key=lambda s: (s.owner_id != user["id"], s.name.lower()))
        return [_view(db, s, user, names.get(s.owner_id), False) for s in rows]


def get_skill(user: dict, skill_id: int) -> dict | None:
    with get_db_service().session_scope(commit=False) as db:
        s = db.query(Skill).filter_by(id=skill_id).first()
        if s is None or not _can_read(db, user, s):
            return None
        return _view(db, s, user, _owner_names(db, [s]).get(s.owner_id), True)


def is_owner(user: dict, skill_id: int) -> bool:
    with get_db_service().session_scope(commit=False) as db:
        return db.query(Skill).filter_by(id=skill_id, owner_id=user["id"]).first() is not None


def create_skill(user: dict, name, description, instructions, source_session: str | None = None) -> dict:
    name, description, instructions = _clean(name, description, instructions)
    with get_db_service().session_scope() as db:
        if db.query(Skill).filter_by(owner_id=user["id"]).count() >= PER_USER_MAX:
            raise SkillError(f"Es sind höchstens {PER_USER_MAX} eigene Skills möglich")
        if db.query(Skill).filter_by(owner_id=user["id"], name=name).first():
            raise SkillError("Du hast schon einen Skill mit diesem Namen")
        s = Skill(
            owner_id=user["id"],
            name=name,
            description=description,
            instructions=instructions,
            source_session=source_session,
        )
        db.add(s)
        db.commit()
        return _view(db, s, user, None, True)


def update_skill(user: dict, skill_id: int, name, description, instructions) -> dict | None:
    name, description, instructions = _clean(name, description, instructions)
    with get_db_service().session_scope() as db:
        s = db.query(Skill).filter_by(id=skill_id, owner_id=user["id"]).first()
        if s is None:
            return None
        clash = db.query(Skill).filter_by(owner_id=user["id"], name=name).first()
        if clash is not None and clash.id != s.id:
            raise SkillError("Du hast schon einen Skill mit diesem Namen")
        if (s.name, s.description, s.instructions) != (name, description, instructions):
            s.version += 1
        s.name, s.description, s.instructions = name, description, instructions
        db.commit()
        return _view(db, s, user, None, True)


def delete_skill(user: dict, skill_id: int) -> bool:
    with get_db_service().session_scope() as db:
        s = db.query(Skill).filter_by(id=skill_id, owner_id=user["id"]).first()
        if s is None:
            return False
        _drop(db, s)
        db.commit()
        return True


def _drop(db, s: Skill) -> None:
    db.query(SkillFile).filter_by(skill_id=s.id).delete()
    db.query(ResourceGrant).filter_by(resource_type="skill", resource_id=str(s.id)).delete()
    db.delete(s)


def delete_user_skills(db, user_id: int) -> None:
    """Beim Loeschen eines Kontos: seine Skills samt Dateien und Freigaben entfernen."""
    for s in db.query(Skill).filter_by(owner_id=user_id).all():
        _drop(db, s)


def put_file(user: dict, skill_id: int, path: str, content: str) -> dict | None:
    """Datei anlegen oder ersetzen (nur Besitzer; ``None`` = Skill nicht gefunden)."""
    path = clean_path(path)
    content = content or ""
    size = len(content.encode("utf-8"))
    kind = file_kind(path)
    if size > FILE_MAX_BYTES:
        raise SkillError(f"Eine Datei darf höchstens {FILE_MAX_BYTES // 1000} KB groß sein")
    if kind == "script":
        if not has_permission(user, "skills.scripts"):
            raise SkillError("Dir fehlt das Recht, Skripte in Skills zu pflegen")
        if not scripts_enabled():
            raise SkillError("Skripte sind von der Administration abgeschaltet")
    with get_db_service().session_scope() as db:
        s = db.query(Skill).filter_by(id=skill_id, owner_id=user["id"]).first()
        if s is None:
            return None
        files = _files(db, s.id)
        row = next((f for f in files if f.path == path), None)
        if row is None and len(files) >= FILES_MAX:
            raise SkillError(f"Ein Skill darf höchstens {FILES_MAX} Dateien haben")
        total = sum(f.size for f in files if f is not row) + size
        if total > TOTAL_MAX_BYTES:
            raise SkillError(f"Alle Dateien zusammen dürfen höchstens {TOTAL_MAX_BYTES // 1_000_000} MB groß sein")
        if row is None:
            db.add(SkillFile(skill_id=s.id, path=path, kind=kind, content=content, size=size))
        else:
            row.content, row.size, row.kind = content, size, kind
        s.version += 1
        db.commit()
        out = _view(db, s, user, None, True)
    if kind == "script":
        _audit_script(user, skill_id, path, "gespeichert", out["version"], content)
    return out


def _audit_script(user: dict, skill_id: int, path: str, what: str, version: int, content: str = "") -> None:
    """Skripte fuehren Code im Worker aus: jede Aenderung ist nachweisbar (wer, welcher Skill, welche Fassung)."""
    import hashlib

    from app.auth import audit

    audit.record(
        audit.CONFIG_CHANGE,
        actor_user_id=user["id"],
        object_type="skill_script",
        object_id=skill_id,
        detail={
            "datei": path,
            "aktion": what,
            "version": version,
            "sha256": hashlib.sha256(content.encode("utf-8")).hexdigest()[:16] if content else None,
        },
    )


def delete_file(user: dict, skill_id: int, path: str) -> dict | None:
    with get_db_service().session_scope() as db:
        s = db.query(Skill).filter_by(id=skill_id, owner_id=user["id"]).first()
        if s is None:
            return None
        row = db.query(SkillFile).filter_by(skill_id=s.id, path=path).first()
        if row is None:
            raise SkillError("Datei nicht gefunden")
        was_script = row.kind == "script"
        db.delete(row)
        s.version += 1
        db.commit()
        out = _view(db, s, user, None, True)
    if was_script:
        _audit_script(user, skill_id, path, "gelöscht", out["version"])
    return out


def read_file(user: dict, skill_id: int, path: str) -> str | None:
    """Inhalt einer Datei fuer den, der den Skill lesen darf; ``None`` wenn es sie nicht gibt."""
    with get_db_service().session_scope(commit=False) as db:
        s = db.query(Skill).filter_by(id=skill_id).first()
        if s is None or not _can_read(db, user, s):
            return None
        row = db.query(SkillFile).filter_by(skill_id=s.id, path=path).first()
        return row.content if row else None


def files_for_run(user: dict, skill_id: int) -> tuple[dict[str, str], set[str]] | None:
    """Alle Dateien eines lesbaren Skills fuer einen Skriptlauf: (Pfad -> Inhalt, Pfade der Skripte)."""
    with get_db_service().session_scope(commit=False) as db:
        s = db.query(Skill).filter_by(id=skill_id).first()
        if s is None or not _can_read(db, user, s):
            return None
        rows = _files(db, s.id)
        return {f.path: f.content for f in rows}, {f.path for f in rows if f.kind == "script"}


def for_chat(user: dict, skill_id: int) -> dict | None:
    """Fuer den Chat: Anweisungen und Dateiliste, nur wenn der Nutzer den Skill lesen darf."""
    return get_skill(user, skill_id)


def session_skill(user: dict, session_id: str | None) -> dict | None:
    """Der Skill, den das Modell in diesem Chat fuer den Nutzer angelegt hat (``None`` = noch keiner)."""
    if not session_id:
        return None
    with get_db_service().session_scope(commit=False) as db:
        s = db.query(Skill).filter_by(owner_id=user["id"], source_session=session_id).first()
        return _view(db, s, user, None, True) if s else None


# --------------------------------------------------------------------------
# Austausch (ZIP mit SKILL.md)
# --------------------------------------------------------------------------


def _frontmatter(text: str) -> tuple[dict, str]:
    m = re.match(r"^---\s*\n(.*?)\n---\s*\n?(.*)$", text, re.DOTALL)
    if not m:
        return {}, text
    meta = {}
    for line in m.group(1).splitlines():
        key, sep, value = line.partition(":")
        if sep:
            meta[key.strip().lower()] = value.strip().strip("\"'")
    return meta, m.group(2)


def export_zip(user: dict, skill_id: int) -> tuple[str, bytes] | None:
    with get_db_service().session_scope(commit=False) as db:
        s = db.query(Skill).filter_by(id=skill_id).first()
        if s is None or not _can_read(db, user, s):
            return None
        folder = re.sub(r"[^\w.-]+", "-", s.name).strip("-") or "skill"
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            head = f"---\nname: {s.name}\ndescription: {s.description or ''}\n---\n\n"
            z.writestr(f"{folder}/SKILL.md", head + s.instructions + "\n")
            for f in _files(db, s.id):
                z.writestr(f"{folder}/{f.path}", f.content)
        return folder, buf.getvalue()


def import_zip(user: dict, data: bytes) -> dict:
    """Skill aus einem ZIP anlegen. Hoechstens 2 MB entpackt, nur Textdateien erlaubter Arten."""
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise SkillError("Das ist keine ZIP-Datei") from None
    infos = [i for i in z.infolist() if not i.is_dir()]
    if sum(i.file_size for i in infos) > TOTAL_MAX_BYTES * 2 or len(infos) > FILES_MAX + 1:
        raise SkillError("Das ZIP ist zu groß oder enthält zu viele Dateien")
    skill_md = next(
        (i for i in infos if posixpath.basename(i.filename).upper() == "SKILL.MD" and i.filename.count("/") <= 1),
        None,
    )
    if skill_md is None:
        raise SkillError("Im ZIP fehlt die Datei SKILL.md")
    base = posixpath.dirname(skill_md.filename)
    try:
        text = z.read(skill_md).decode("utf-8")
    except UnicodeDecodeError:
        raise SkillError("SKILL.md muss UTF-8-Text sein") from None
    meta, body = _frontmatter(text)
    name = meta.get("name") or (posixpath.basename(base) if base else "")
    skill = create_skill(user, name, meta.get("description", ""), body)
    try:
        for i in infos:
            if i is skill_md or (base and not i.filename.startswith(base + "/")):
                continue
            rel = i.filename[len(base) + 1 :] if base else i.filename
            try:
                content = z.read(i).decode("utf-8")
            except UnicodeDecodeError:
                raise SkillError(f"{rel}: nur Textdateien (UTF-8) sind erlaubt") from None
            put_file(user, skill["id"], rel, content)
    except SkillError:
        delete_skill(user, skill["id"])  # alles oder nichts
        raise
    return get_skill(user, skill["id"])
