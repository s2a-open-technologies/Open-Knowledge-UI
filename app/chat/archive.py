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

"""Automatisches Archivieren von Chats.

``CHAT_ARCHIVE_DAYS`` = 0 (Standard) archiviert nie von selbst. Ein Wert > 0 legt Chats, die so
viele Tage nicht mehr benutzt wurden (``sessions.updated_at``), ins Archiv: sie verschwinden aus
der Seitenleiste, bleiben aber les- und wiederherstellbar. Inhalte, Verschluesselung und Export
aendern sich nicht. Der Lauf startet kurz nach dem Start und dann taeglich; er ist idempotent,
mehrere Prozesse schaden nicht. Die Loeschfrist (``retention``) zaehlt weiter nach ``updated_at``.
"""

import asyncio
from datetime import datetime, timedelta
from logging import getLogger

from app.core.database_service import get_db_service
from app.core.models import ChatSession
from app.core.settings_service import SettingsService
from app.core.validation import parse_number

logger = getLogger(__name__)

KEY = "CHAT_ARCHIVE_DAYS"
MAX_DAYS = 3650
INTERVAL_S = 24 * 3600
FIRST_RUN_DELAY_S = 90

SETTINGS = [
    (
        KEY,
        "0",
        "Chats nach so vielen Tagen ohne Nutzung automatisch archivieren (0 = nie)",
    ),
]


class ArchiveConfigError(ValueError):
    """Ungueltige Archivfrist."""


def load_settings() -> dict:
    with get_db_service().session_scope(commit=False) as session:
        return {"chat_archive_days": max(0, SettingsService(session).get_int(KEY, 0))}


def save_settings(data: dict) -> None:
    if "chat_archive_days" not in data:
        return
    try:
        days = parse_number(data["chat_archive_days"], "Archivfrist (Tage)", 0, MAX_DAYS)
    except ValueError as e:
        raise ArchiveConfigError(str(e)) from None
    from app.chat import retention

    delete_days = retention.load_settings()["chat_retention_days"]
    if days > 0 and 0 < delete_days <= days:
        raise ArchiveConfigError(
            f"Die Archivfrist ({days} Tage) muss kuerzer sein als die Loeschfrist ({delete_days} Tage)"
        )
    with get_db_service().session_scope(commit=False) as session:
        SettingsService(session).set_batch({KEY: str(days)})


def archive_stale(now: datetime | None = None) -> int:
    """Archiviert ungenutzte Chats; liefert die Anzahl. Ohne Frist (0) passiert nichts."""
    days = load_settings()["chat_archive_days"]
    if days <= 0:
        return 0
    cutoff = (now or datetime.utcnow()) - timedelta(days=days)
    with get_db_service().session_scope() as session:
        # archived_at ist unverschluesselt: Bulk-Update ist hier erlaubt. updated_at bleibt stehen.
        count = (
            session.query(ChatSession)
            .filter(ChatSession.archived_at.is_(None), ChatSession.updated_at < cutoff)
            .update(
                {ChatSession.archived_at: now or datetime.utcnow(),
                 ChatSession.updated_at: ChatSession.updated_at},
                synchronize_session=False,
            )
        )
    if count:
        logger.info(f"Archivfrist ({days} Tage): {count} Chat(s) archiviert")
    return count


async def run_periodically() -> None:
    """Hintergrund-Aufgabe fuer die Lebensdauer der App."""
    await asyncio.sleep(FIRST_RUN_DELAY_S)
    while True:
        try:
            await asyncio.to_thread(archive_stale)
        except Exception:
            logger.exception("Archivfrist: Lauf fehlgeschlagen")
        await asyncio.sleep(INTERVAL_S)
