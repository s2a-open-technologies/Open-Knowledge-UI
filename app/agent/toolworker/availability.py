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

"""Ist ein Worker (pandas, sql, fetch) gerade erreichbar? Kurz zwischengespeichert.

Alles, was einen Worker braucht (Auswertungen, SQL-Knowledge, DeepResearch), wird ohne ihn nicht
angeboten: die Werkzeuge fehlen dem Agenten, die Oberflaeche zeigt es an. Es gibt keinen Rueckfall in
der App.
"""

import threading
import time

from app.agent.toolworker.client import get_client

ROLES = ("pandas", "sql", "fetch")
TTL_S = 5.0

_lock = threading.Lock()
_cache: dict[str, tuple[float, bool]] = {}


def available(role: str) -> bool:
    now = time.monotonic()
    with _lock:
        hit = _cache.get(role)
        if hit and now - hit[0] < TTL_S:
            return hit[1]
    try:
        ok = bool(get_client(role).ping()["reachable"])
    except Exception:  # noqa: BLE001 - jede Stoerung heisst: nicht verfuegbar
        ok = False
    with _lock:
        _cache[role] = (now, ok)
    return ok


def status() -> dict[str, bool]:
    return {role: available(role) for role in ROLES}


def reset() -> None:
    with _lock:
        _cache.clear()
