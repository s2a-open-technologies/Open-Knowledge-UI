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
MCP-Server eines Nutzers verwalten (wie Skills): Besitz, Sichtbarkeit, Freigabe, Zugangsdaten.

Ein Server gehoert seinem Ersteller. Andere sehen und nutzen ihn, wenn er oeffentlich ist oder ihnen bzw. einer ihrer
Gruppen freigegeben wurde (``ResourceGrant`` Typ ``mcp``, nur lesen); bearbeiten und loeschen darf nur der Besitzer.

Anmeldung am Zielserver (``auth_mode``):

- ``none``: der Server braucht kein Token.
- ``shared``: das Token des Besitzers gilt fuer alle, die den Server nutzen.
- ``per_user``: jeder hinterlegt sein eigenes Token (``mcp_credentials``); ohne eigenes Token bleibt der Server fuer
  diesen Nutzer gesperrt. So entscheidet der Zielserver ueber die Rechte des echten Nutzers.

Verfahren (``auth_scheme``): ``bearer`` sendet ein Token, ``basic`` Benutzername und Passwort (HTTP Basic, nur bei
einer Adresse). Bei ``basic`` steht ``benutzer:passwort`` dort, wo sonst das Token steht.

Tokens liegen verschluesselt und verlassen die Datenbank nur Richtung Zielserver, nie Richtung Oberflaeche.
"""

import json
import re
import shlex
from urllib.parse import urlparse

from app.auth import access
from app.auth import audit
from app.core.database_service import get_db_service
from app.core.models import McpCredential, McpServer, ResourceGrant, User
from app.core.netguard import BlockedTargetError, reject_link_local

NAME_MAX = 40
DESCRIPTION_MAX = 300
URL_MAX = 500
TOKEN_MAX = 4000
PER_USER_MAX = 20
AUTH_MODES = ("none", "shared", "per_user")
TRANSPORTS = ("http", "stdio")
AUTH_SCHEMES = ("bearer", "basic")
# muss zu tool_worker/mcp_stdio.py passen
RESERVED_ENV = frozenset({"PATH", "HOME", "USER", "SHELL", "TMPDIR", "XDG_CACHE_HOME", "XDG_DATA_HOME", "ALL_PROXY", "NO_PROXY"})
RESERVED_PREFIXES = ("NPM_", "UV_", "NODE", "PYTHON", "BASH", "LD_", "DYLD_", "SSL_", "REQUESTS_", "HTTP", "PIP_")
COMMANDS = ("npx", "uvx")  # muss zu tool_worker/mcp_stdio.py:COMMANDS passen
ARGS_MAX = 30
ARG_MAX = 500
DEFAULT_TIMEOUT_S = 30
DEFAULT_MAX_RESULT_CHARS = 20000

_NAME = re.compile(r"^[\w][\w .-]*$", re.UNICODE)
_ENV_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,99}$")


class McpError(ValueError):
    """Eingabefehler (Meldung auf Deutsch, geht so an den Nutzer)."""


def _setting(key: str, default: str) -> str:
    from app.core.settings_service import SettingsService

    with get_db_service().session_scope(commit=False) as db:
        return SettingsService(db).get(key, default)


def enabled() -> bool:
    from app.core.settings_service import SettingsService

    with get_db_service().session_scope(commit=False) as db:
        return SettingsService(db).get_bool("MCP_ENABLED", False)


def timeout_s() -> int:
    try:
        return max(1, min(int(_setting("MCP_TIMEOUT_S", str(DEFAULT_TIMEOUT_S))), 300))
    except ValueError:
        return DEFAULT_TIMEOUT_S


def max_result_chars() -> int:
    try:
        return max(500, int(_setting("MCP_MAX_RESULT_CHARS", str(DEFAULT_MAX_RESULT_CHARS))))
    except ValueError:
        return DEFAULT_MAX_RESULT_CHARS


def _clean_args(args) -> list[str]:
    """Argumente als Liste; ein Text wird wie in der Shell zerlegt (Anfuehrungszeichen moeglich)."""
    if isinstance(args, str):
        try:
            args = shlex.split(args)
        except ValueError:
            raise McpError("Die Argumente sind ungültig (Anführungszeichen prüfen)") from None
    args = [str(a) for a in (args or [])]
    if len(args) > ARGS_MAX or any(len(a) > ARG_MAX or "\x00" in a for a in args):
        raise McpError(f"Höchstens {ARGS_MAX} Argumente mit je {ARG_MAX} Zeichen")
    return args


def _clean(name, description, url, auth_mode, *, transport="http", command="", args=None, token_env="", auth_scheme="bearer") -> dict:
    name = (name or "").strip()
    description = (description or "").strip()
    url = (url or "").strip()
    auth_mode = (auth_mode or "per_user").strip()
    transport = (transport or "http").strip()
    command = (command or "").strip()
    token_env = (token_env or "").strip()
    auth_scheme = (auth_scheme or "bearer").strip()
    if not name:
        raise McpError("Der Name fehlt")
    if len(name) > NAME_MAX or not _NAME.match(name):
        raise McpError(f"Der Name darf höchstens {NAME_MAX} Zeichen haben (Buchstaben, Ziffern, Leerzeichen, . _ -)")
    if len(description) > DESCRIPTION_MAX:
        raise McpError(f"Die Beschreibung darf höchstens {DESCRIPTION_MAX} Zeichen haben")
    if transport not in TRANSPORTS:
        raise McpError("Unbekannte Art des Servers")
    if auth_mode not in AUTH_MODES:
        raise McpError("Unbekannter Anmeldemodus")
    if auth_scheme not in AUTH_SCHEMES:
        raise McpError("Unbekanntes Anmeldeverfahren")
    if transport == "stdio" or auth_mode == "none":
        auth_scheme = "bearer"
    arg_list: list[str] = []
    if transport == "stdio":
        # Prozess im Netz-Worker: keine Adresse, nur npx/uvx mit Paket und Argumenten
        url = ""
        if command not in COMMANDS:
            raise McpError("Als Befehl sind nur npx und uvx erlaubt")
        arg_list = _clean_args(args)
        if not arg_list:
            raise McpError("Das Paket fehlt (z. B. -y @modelcontextprotocol/server-github)")
        if auth_mode == "none":
            token_env = ""
        elif not _ENV_NAME.match(token_env):
            raise McpError("Name der Umgebungsvariable für das Token fehlt oder ist ungültig (z. B. GITHUB_TOKEN)")
        elif token_env.upper() in RESERVED_ENV or token_env.upper().startswith(RESERVED_PREFIXES):
            raise McpError("Diese Umgebungsvariable ist nicht erlaubt")
    else:
        command, token_env = "", ""
        if not url or len(url) > URL_MAX:
            raise McpError("Die Adresse fehlt oder ist zu lang")
        parts = urlparse(url)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise McpError("Die Adresse muss mit http:// oder https:// beginnen")
        if parts.username or parts.password:
            raise McpError("Zugangsdaten gehören nicht in die Adresse, sondern ins Token-Feld")
        try:
            reject_link_local(url)
        except BlockedTargetError as e:
            raise McpError(str(e)) from None
    return {
        "name": name,
        "description": description,
        "url": url,
        "auth_mode": auth_mode,
        "transport": transport,
        "command": command,
        "args": json.dumps(arg_list, ensure_ascii=False),
        "token_env": token_env,
        "auth_scheme": auth_scheme,
    }


def _clean_token(token) -> str:
    token = (token or "").strip()
    if len(token) > TOKEN_MAX:
        raise McpError("Das Token ist zu lang")
    if any(c in token for c in "\r\n"):
        raise McpError("Das Token darf keine Zeilenumbrüche enthalten")
    return token


def _secret(scheme: str, username, token) -> str:
    """Was gespeichert wird: das Token, bei ``basic`` ``benutzer:passwort``. Leer = nichts angegeben."""
    token = _clean_token(token)
    if scheme != "basic":
        return token
    username = _clean_token(username)
    if not username and not token:
        return ""
    if not username or not token:
        raise McpError("Benutzername und Passwort angeben")
    if ":" in username:
        raise McpError("Der Benutzername darf keinen Doppelpunkt enthalten")
    return _clean_token(f"{username}:{token}")


def _tools_off(s: McpServer) -> list[str]:
    try:
        value = json.loads(s.disabled_tools or "[]")
    except ValueError:
        return []
    return [str(x) for x in value] if isinstance(value, list) else []


def _args(s: McpServer) -> list[str]:
    try:
        value = json.loads(s.args or "[]")
    except ValueError:
        return []
    return [str(x) for x in value] if isinstance(value, list) else []


def _owner_names(db, servers) -> dict[int, str]:
    ids = {s.owner_id for s in servers}
    if not ids:
        return {}
    return {u.id: (u.display_name or u.username) for u in db.query(User).filter(User.id.in_(ids))}


def _has_credential(db, server_id: int, user_id: int) -> bool:
    return db.query(McpCredential).filter_by(server_id=server_id, user_id=user_id).first() is not None


def _usable(db, s: McpServer, user: dict) -> bool:
    """Hat der Nutzer alles, was er zum Aufruf braucht (bei per_user: ein eigenes Token)?"""
    if s.auth_mode == "per_user":
        return _has_credential(db, s.id, user["id"])
    return True


def _view(db, s: McpServer, user: dict, owner: str | None) -> dict:
    mine = s.owner_id == user["id"]
    return {
        "id": s.id,
        "name": s.name,
        "description": s.description or "",
        # die Adresse sieht nur der Besitzer (kann ein internes Netz verraten)
        "url": s.url if mine else None,
        "transport": s.transport,
        "command": s.command if mine else None,
        "args": shlex.join(_args(s)) if mine else None,
        "token_env": s.token_env if mine else None,
        "auth_mode": s.auth_mode,
        "auth_scheme": s.auth_scheme,
        "has_owner_token": bool(s.owner_token) if mine else None,
        "has_my_token": _has_credential(db, s.id, user["id"]),
        "usable": _usable(db, s, user),
        "is_public": bool(s.is_public),
        "owner_id": s.owner_id,
        "owner": owner,
        "mine": mine,
        "disabled_tools": _tools_off(s),
        "last_error": s.last_error if mine else None,
        "updated_at": s.updated_at.isoformat() if s.updated_at else None,
    }


def _can_read(db, user: dict, s: McpServer) -> bool:
    return s.owner_id == user["id"] or bool(s.is_public) or access._granted(db, user, "mcp", s.id, "read")


def list_servers(user: dict) -> list[dict]:
    with get_db_service().session_scope(commit=False) as db:
        rows = [s for s in db.query(McpServer) if _can_read(db, user, s)]
        names = _owner_names(db, rows)
        rows.sort(key=lambda s: (s.owner_id != user["id"], s.name.lower()))
        return [_view(db, s, user, names.get(s.owner_id)) for s in rows]


def get_server(user: dict, server_id: int) -> dict | None:
    with get_db_service().session_scope(commit=False) as db:
        s = db.query(McpServer).filter_by(id=server_id).first()
        if s is None or not _can_read(db, user, s):
            return None
        return _view(db, s, user, _owner_names(db, [s]).get(s.owner_id))


def is_owner(user: dict, server_id: int) -> bool:
    with get_db_service().session_scope(commit=False) as db:
        return db.query(McpServer).filter_by(id=server_id, owner_id=user["id"]).first() is not None


def create_server(user: dict, name, description, url, auth_mode, token="", username="", **target) -> dict:
    """``target``: ``transport``, ``command``, ``args``, ``token_env`` (Server als Prozess) und ``auth_scheme``."""
    c = _clean(name, description, url, auth_mode, **target)
    name, auth_mode = c["name"], c["auth_mode"]
    token = _secret(c["auth_scheme"], username, token) if auth_mode == "shared" else ""
    with get_db_service().session_scope() as db:
        if db.query(McpServer).filter_by(owner_id=user["id"]).count() >= PER_USER_MAX:
            raise McpError(f"Es sind höchstens {PER_USER_MAX} eigene MCP-Server möglich")
        if db.query(McpServer).filter_by(owner_id=user["id"], name=name).first():
            raise McpError("Du hast schon einen MCP-Server mit diesem Namen")
        s = McpServer(owner_id=user["id"], owner_token=token or None, **c)
        db.add(s)
        db.commit()
        audit.record(
            audit.MCP_SERVER_CHANGE, object_type="mcp", object_id=s.id, detail={"aktion": "angelegt", "name": name}
        )
        return _view(db, s, user, None)


def update_server(
    user: dict, server_id: int, name, description, url, auth_mode, token=None, username="", **target
) -> dict | None:
    """``token=None`` laesst die Zugangsdaten unveraendert, ``""`` loescht sie."""
    c = _clean(name, description, url, auth_mode, **target)
    name, auth_mode = c["name"], c["auth_mode"]
    with get_db_service().session_scope() as db:
        s = db.query(McpServer).filter_by(id=server_id, owner_id=user["id"]).first()
        if s is None:
            return None
        clash = db.query(McpServer).filter_by(owner_id=user["id"], name=name).first()
        if clash is not None and clash.id != s.id:
            raise McpError("Du hast schon einen MCP-Server mit diesem Namen")
        if (c["transport"], c["url"], c["command"], c["args"]) != (s.transport, s.url, s.command, s.args):
            # Anderes Ziel: das Token des Besitzers darf nicht mit zum neuen Ziel wandern
            if token is None and s.owner_token:
                raise McpError("Bei geändertem Ziel (Adresse oder Paket) bitte das Token erneut eingeben")
            # Eigene Tokens der Nutzer galten fuer das alte Ziel
            db.query(McpCredential).filter_by(server_id=s.id).delete()
        if c["auth_scheme"] != s.auth_scheme:
            # Gespeichertes passt nicht zum neuen Verfahren
            if auth_mode == "shared" and token is None and s.owner_token:
                raise McpError("Bei geändertem Verfahren bitte die Zugangsdaten erneut eingeben")
            db.query(McpCredential).filter_by(server_id=s.id).delete()
        for key, value in c.items():
            setattr(s, key, value)
        if auth_mode != "shared":
            s.owner_token = None
        elif token is not None:
            s.owner_token = _secret(c["auth_scheme"], username, token) or None
        if auth_mode != "per_user":
            db.query(McpCredential).filter_by(server_id=s.id).delete()
        db.commit()
        audit.record(
            audit.MCP_SERVER_CHANGE, object_type="mcp", object_id=s.id, detail={"aktion": "geändert", "name": name}
        )
        return _view(db, s, user, None)


def set_disabled_tools(user: dict, server_id: int, disabled: list[str]) -> dict | None:
    with get_db_service().session_scope() as db:
        s = db.query(McpServer).filter_by(id=server_id, owner_id=user["id"]).first()
        if s is None:
            return None
        s.disabled_tools = json.dumps(sorted({str(x)[:200] for x in disabled})[:500], ensure_ascii=False)
        db.commit()
        return _view(db, s, user, None)


def note_result(server_id: int, error: str | None) -> None:
    """Vermerkt den Ausgang des letzten Tests (Fehlertext oder leer)."""
    with get_db_service().session_scope() as db:
        s = db.query(McpServer).filter_by(id=server_id).first()
        if s is not None:
            s.last_error = (error or "")[:300] or None
            db.commit()


def delete_server(user: dict, server_id: int) -> bool:
    with get_db_service().session_scope() as db:
        s = db.query(McpServer).filter_by(id=server_id, owner_id=user["id"]).first()
        if s is None:
            return False
        name = s.name
        _drop(db, s)
        db.commit()
        audit.record(
            audit.MCP_SERVER_CHANGE, object_type="mcp", object_id=server_id, detail={"aktion": "gelöscht", "name": name}
        )
        return True


def _drop(db, s: McpServer) -> None:
    db.query(McpCredential).filter_by(server_id=s.id).delete()
    db.query(ResourceGrant).filter_by(resource_type="mcp", resource_id=str(s.id)).delete()
    db.delete(s)


def delete_user_mcp(db, user_id: int) -> None:
    """Beim Loeschen eines Kontos: seine Server samt Freigaben und Tokens, dazu seine Tokens an fremden Servern."""
    for s in db.query(McpServer).filter_by(owner_id=user_id).all():
        _drop(db, s)
    db.query(McpCredential).filter_by(user_id=user_id).delete()


def set_credential(user: dict, server_id: int, token: str, username: str = "") -> dict | None:
    """Eigene Zugangsdaten des Nutzers fuer einen Server, den er lesen darf (Modus per_user)."""
    with get_db_service().session_scope() as db:
        s = db.query(McpServer).filter_by(id=server_id).first()
        if s is None or not _can_read(db, user, s):
            return None
        if s.auth_mode != "per_user":
            raise McpError("Dieser Server braucht kein eigenes Token")
        token = _secret(s.auth_scheme, username, token)
        if not token:
            raise McpError("Benutzername und Passwort fehlen" if s.auth_scheme == "basic" else "Das Token fehlt")
        row = db.query(McpCredential).filter_by(server_id=s.id, user_id=user["id"]).first()
        if row is None:
            db.add(McpCredential(server_id=s.id, user_id=user["id"], token=token))
        else:
            row.token = token
        db.commit()
        return _view(db, s, user, _owner_names(db, [s]).get(s.owner_id))


def clear_credential(user: dict, server_id: int) -> dict | None:
    with get_db_service().session_scope() as db:
        s = db.query(McpServer).filter_by(id=server_id).first()
        if s is None or not _can_read(db, user, s):
            return None
        db.query(McpCredential).filter_by(server_id=s.id, user_id=user["id"]).delete()
        db.commit()
        return _view(db, s, user, _owner_names(db, [s]).get(s.owner_id))


def _connection(s: McpServer, token: str | None) -> dict:
    return {
        "id": s.id,
        "name": s.name,
        "url": s.url,
        "transport": s.transport,
        "command": s.command,
        "args": _args(s),
        "token_env": s.token_env,
        "token": token,
        "auth_scheme": s.auth_scheme,
        "disabled_tools": _tools_off(s),
    }


def for_chat(user: dict, server_ids: list[int]) -> tuple[list[dict], list[str]]:
    """Verbindungsdaten der gewaehlten Server fuer diesen Nutzer.

    Ergebnis: (nutzbare Server mit Token, Meldungen zu Servern, die nicht genutzt werden koennen). Ein Server, den
    der Nutzer nicht lesen darf, wird nicht verraten (gleiche Meldung wie "gibt es nicht").
    """
    ready: list[dict] = []
    notes: list[str] = []
    with get_db_service().session_scope(commit=False) as db:
        for sid in dict.fromkeys(server_ids):
            s = db.query(McpServer).filter_by(id=sid).first()
            if s is None or not _can_read(db, user, s):
                notes.append("Ein gewählter MCP-Server existiert nicht oder ist dir nicht freigegeben.")
                continue
            if s.auth_mode == "per_user":
                cred = db.query(McpCredential).filter_by(server_id=s.id, user_id=user["id"]).first()
                if cred is None:
                    was = "eine eigene Anmeldung" if s.auth_scheme == "basic" else "ein eigenes Token"
                    notes.append(f"MCP-Server „{s.name}“: Dir fehlt {was} (Bereich MCP-Server).")
                    continue
                token = cred.token
            elif s.auth_mode == "shared":
                token = s.owner_token
            else:
                token = None
            ready.append(_connection(s, token))
    return ready, notes


def connection_for_test(user: dict, server_id: int) -> dict | None:
    """Verbindungsdaten zum Testen: Besitzer mit seinem Token (shared) oder seinem eigenen (per_user)."""
    with get_db_service().session_scope(commit=False) as db:
        s = db.query(McpServer).filter_by(id=server_id).first()
        if s is None or not _can_read(db, user, s):
            return None
        if s.auth_mode == "per_user":
            cred = db.query(McpCredential).filter_by(server_id=s.id, user_id=user["id"]).first()
            token = cred.token if cred else None
        else:
            token = s.owner_token if s.auth_mode == "shared" else None
        return _connection(s, token)
