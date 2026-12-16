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

"""HTTP-Client zum Tool-Worker. Meldet Ausfaelle ohne interne Adressen."""

import base64
import threading

import requests

from app.agent.toolworker import config

NETWORK_MARGIN_S = 15


class ToolWorkerUnavailable(Exception):
    """Der Worker ist nicht erreichbar oder lehnt die Zugangsdaten ab (Text ist fuer Nutzer gedacht)."""


class FetchRefused(Exception):
    """Die Seite wurde nicht uebernommen (gesperrtes Ziel, zu gross, kein Text ...); Text fuer das Modell."""


def _http_transport(base_url: str, token: str):
    def send(method: str, path: str, payload: dict | None, timeout: float):
        r = requests.request(
            method,
            base_url + path,
            json=payload,
            headers={"Authorization": f"Bearer {token}"} if token else {},
            timeout=timeout,
        )
        try:
            body = r.json()
        except ValueError:
            body = {}
        return r.status_code, body

    return send


class ToolWorkerClient:
    def __init__(self, url: str, token: str, transport=None):
        self._send = transport or _http_transport(url.rstrip("/"), token)

    def _call(self, method, path, payload, timeout):
        try:
            return self._send(method, path, payload, timeout)
        except Exception:  # noqa: BLE001 - Verbindung, Timeout, DNS: nie Details nach aussen
            raise ToolWorkerUnavailable(
                "Der Tool-Worker ist nicht erreichbar."
            ) from None

    def run_pandas(
        self,
        file: str | None,
        code: str,
        *,
        timeout_s: float,
        memory_mb: int,
        max_output_chars: int,
        extra_files: list[str] | None = None,
        figures_out: list | None = None,
        table: dict | None = None,
    ) -> str:
        """Auswertung einer Datei im Datenordner oder (``table``: columns + rows) einer mitgeschickten Tabelle."""
        status, body = self._call(
            "POST",
            "/v1/pandas",
            {
                **({"table": table} if table is not None else {"file": file}),
                "code": code,
                **({"extra_files": extra_files} if extra_files else {}),
                "limits": {
                    "timeout_s": timeout_s,
                    "memory_mb": memory_mb,
                    "max_output_chars": max_output_chars,
                },
            },
            timeout_s + NETWORK_MARGIN_S,
        )
        if status == 401:
            raise ToolWorkerUnavailable(
                "Der Tool-Worker lehnt die Zugangsdaten ab (TOOL_WORKER_TOKEN prüfen)."
            )
        if status == 404:
            return f"FEHLER: Datei '{file}' ist für die Auswertung nicht verfügbar."
        if status != 200 or not isinstance(body, dict):
            raise ToolWorkerUnavailable("Der Tool-Worker meldet einen Fehler.")
        if body.get("ok") and figures_out is not None and isinstance(body.get("figures"), list):
            figures_out.extend(f for f in body["figures"] if isinstance(f, dict))
        return (
            body.get("output")
            if body.get("ok")
            else (body.get("error") or "FEHLER: unbekannt")
        )

    def run_skill(
        self,
        code: str,
        files: dict[str, str],
        args: dict,
        *,
        timeout_s: float,
        memory_mb: int,
        max_output_chars: int,
    ) -> dict:
        """Skript eines Skills ausfuehren: ``{"ok", "output", "files": [{name, content}]}`` oder ``{"ok": False, "error"}``."""
        status, body = self._call(
            "POST",
            "/v1/skill/run",
            {
                "code": code,
                "files": files,
                "args": args,
                "limits": {
                    "timeout_s": timeout_s,
                    "memory_mb": memory_mb,
                    "max_output_chars": max_output_chars,
                },
            },
            timeout_s + NETWORK_MARGIN_S,
        )
        if status == 401:
            raise ToolWorkerUnavailable(
                "Der Tool-Worker lehnt die Zugangsdaten ab (TOOL_WORKER_TOKEN prüfen)."
            )
        if status in (400, 413) or not isinstance(body, dict):
            return {"ok": False, "error": "FEHLER: Der Worker hat das Skript abgelehnt (zu groß oder ungültig)."}
        if status != 200:
            raise ToolWorkerUnavailable("Der Tool-Worker meldet einen Fehler.")
        return body

    def sql(self, action: str, payload: dict, timeout: float) -> dict:
        status, body = self._call("POST", f"/v1/sql/{action}", payload, timeout)
        if status == 401:
            raise ToolWorkerUnavailable(
                "Der SQL-Dienst lehnt die Zugangsdaten ab (TOOL_WORKER_TOKEN prüfen)."
            )
        if status != 200 or not isinstance(body, dict):
            raise ToolWorkerUnavailable("Der SQL-Dienst ist nicht verfügbar.")
        return body

    def fetch_page(self, url: str, *, timeout_s: float, max_chars: int) -> dict:
        """Eine Webseite als Markdown mit Herkunftsangaben. ``ToolWorkerUnavailable`` bei Ausfall des Workers,
        ``FetchRefused`` (Text fuer das Modell), wenn die Seite nicht uebernommen werden darf oder kann."""
        status, body = self._call(
            "POST",
            "/v1/fetch",
            {"url": url, "limits": {"timeout_s": timeout_s, "max_chars": max_chars}},
            timeout_s + NETWORK_MARGIN_S,
        )
        if status == 401:
            raise ToolWorkerUnavailable(
                "Der Abruf-Worker lehnt die Zugangsdaten ab (TOOL_WORKER_TOKEN prüfen)."
            )
        if status != 200 or not isinstance(body, dict):
            raise ToolWorkerUnavailable("Der Abruf-Worker ist nicht verfügbar.")
        if not body.get("ok"):
            raise FetchRefused(str(body.get("error") or "Die Seite lässt sich nicht abrufen."))
        return body

    def mcp(self, payload: dict, *, timeout_s: float, max_chars: int) -> dict:
        """MCP-Server als Prozess im Netz-Worker: ``{"ok", "tools"}`` bzw. ``{"ok", "text", "is_error"}`` oder
        ``{"ok": False, "error"}``. ``ToolWorkerUnavailable`` bei Ausfall des Workers."""
        status, body = self._call(
            "POST",
            "/v1/mcp",
            {**payload, "limits": {"timeout_s": timeout_s, "max_chars": max_chars}},
            timeout_s + NETWORK_MARGIN_S,
        )
        if status == 401:
            raise ToolWorkerUnavailable("Der Netz-Worker lehnt die Zugangsdaten ab (TOOL_WORKER_TOKEN prüfen).")
        if status in (400, 413) or not isinstance(body, dict):
            return {"ok": False, "error": "Der Worker hat die Anfrage abgelehnt."}
        if status != 200:
            raise ToolWorkerUnavailable("Der Netz-Worker ist nicht verfügbar.")
        return body

    def office_to_pdf(self, data: bytes, suffix: str, timeout_s: float = 120) -> bytes:
        """Word/ODT als PDF (LibreOffice im Worker). Raises ``ToolWorkerUnavailable``, wenn das nicht klappt."""
        status, body = self._call(
            "POST",
            "/v1/office/to-pdf",
            {"suffix": suffix, "data": base64.b64encode(data).decode("ascii")},
            timeout_s + NETWORK_MARGIN_S,
        )
        if status == 401:
            raise ToolWorkerUnavailable(
                "Der Tool-Worker lehnt die Zugangsdaten ab (TOOL_WORKER_TOKEN prüfen)."
            )
        if status != 200 or not isinstance(body, dict) or not body.get("ok"):
            message = body.get("error") if isinstance(body, dict) else None
            raise ToolWorkerUnavailable(str(message or "Umwandlung im Tool-Worker nicht möglich."))
        try:
            return base64.b64decode(body["pdf"], validate=True)
        except (KeyError, ValueError, TypeError):
            raise ToolWorkerUnavailable("Ungültige Antwort des Tool-Workers.") from None

    def ping(self) -> dict:
        try:
            status, body = self._send("GET", "/health", None, 3)
        except Exception:  # noqa: BLE001
            return {"reachable": False, "version": "", "error": "nicht erreichbar"}
        if status == 200 and isinstance(body, dict):
            return {
                "reachable": True,
                "version": str(body.get("version", "")),
                "error": "",
            }
        return {"reachable": False, "version": "", "error": f"HTTP {status}"}


_overrides: dict[str, ToolWorkerClient] = {}
_lock = threading.Lock()


def set_override(client: ToolWorkerClient | None, role: str = "pandas") -> None:
    with _lock:
        if client is None:
            _overrides.pop(role, None)
        else:
            _overrides[role] = client


def get_client(role: str = "pandas") -> ToolWorkerClient:
    with _lock:
        if role in _overrides:
            return _overrides[role]
    url = {"sql": lambda: config.load_sql().url, "fetch": lambda: config.load_fetch().url}.get(
        role, lambda: config.load().url
    )()
    return ToolWorkerClient(url, config.token())
