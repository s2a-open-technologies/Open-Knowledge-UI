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

"""Laufzeit-Zustand der App (frueher ``app.extensions``): ein Objekt pro Prozess.

``create_app`` und das Laden der Ressourcen (``app/agent/resources.py``) fuellen es; Router und
Dienste lesen es, ohne einen Request zu brauchen. Tests setzen die Felder direkt.
"""

import threading
from dataclasses import dataclass, field
from typing import Any


MAX_PARALLEL_INGESTIONS = 3


def _new_docling_pool():
    from app.ingest.loaders.docling_runtime import DoclingPool

    return DoclingPool()


class IngestionRegistry:
    """Laufende Verarbeitungen je Knowledge (ein Lauf je Knowledge, höchstens
    ``MAX_PARALLEL_INGESTIONS`` gleichzeitig). Ein Prozess, daher reicht ein Lock."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._active: set[str] = set()

    def start(self, knowledge_id: str) -> str | None:
        """``None`` bei Erfolg, sonst der Grund der Ablehnung (deutscher Text)."""
        with self._lock:
            if knowledge_id in self._active:
                return "Für dieses Knowledge läuft bereits eine Verarbeitung"
            if len(self._active) >= MAX_PARALLEL_INGESTIONS:
                return (
                    f"Es laufen bereits {MAX_PARALLEL_INGESTIONS} Verarbeitungen, "
                    "bitte später erneut versuchen"
                )
            self._active.add(knowledge_id)
            return None

    def finish(self, knowledge_id: str) -> None:
        with self._lock:
            self._active.discard(knowledge_id)

    def is_active(self, knowledge_id: str) -> bool:
        with self._lock:
            return knowledge_id in self._active

    def any_active(self, knowledge_ids: list[str]) -> bool:
        with self._lock:
            return any(k in self._active for k in knowledge_ids)

    def active(self) -> list[str]:
        with self._lock:
            return sorted(self._active)


@dataclass
class RuntimeState:
    client: Any = None  # Qdrant-Client
    settings: Any = None  # LiveSettingsService
    db: Any = None  # DatabaseService
    sparse_embeddings: Any = None
    llm: Any = None
    agent_tools: list = field(default_factory=list)
    # Geteilter Ingestion-Status fuer den Navbar-Indikator (/api/ingestion-status)
    ingestions: "IngestionRegistry" = field(default_factory=lambda: IngestionRegistry())
    # Gemeinsame Docling-Converter (Modelle nur einmal geladen), siehe app/ingest/loaders/docling_runtime.py
    docling: Any = field(default_factory=lambda: _new_docling_pool())


state = RuntimeState()


def reset() -> None:
    """Zustand leeren (Tests, neuer App-Aufbau)."""
    global state
    fresh = RuntimeState()
    for name in fresh.__dataclass_fields__:
        setattr(state, name, getattr(fresh, name))
