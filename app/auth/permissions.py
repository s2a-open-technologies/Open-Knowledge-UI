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
Rechtekatalog. Rollen sind Mengen dieser Rechte (Tabellen ``roles``/``role_permissions``).

Eine Rolle gilt fuer ein Konto direkt (``users.role``) und ueber die Gruppen des Kontos samt Obergruppen
(``group_roles``). Der Platzhalter ``*`` der Rolle ``admin`` steht fuer alle Rechte, auch kuenftige.
Rechte steuern globale Faehigkeiten; der Zugriff auf einzelnes Knowledge oder Modelle bleibt bei den
Freigaben (``access.py``).
"""

ALL = "*"

# (Schluessel, Beschriftung, Bereich); die Reihenfolge ist die der Oberflaeche
CATALOG: tuple[tuple[str, str, str], ...] = (
    ("admin.panel", "Administration öffnen", "Allgemein"),
    ("knowledge.create", "Eigenes Knowledge anlegen", "Knowledge"),
    ("knowledge.share", "Knowledge freigeben", "Knowledge"),
    ("knowledge.group_write", "Knowledge der eigenen Gruppen bearbeiten", "Knowledge"),
    ("knowledge.external", "Externe Quellen verwalten", "Knowledge"),
    ("knowledge.sql", "SQL-Quellen verwalten", "Knowledge"),
    ("knowledge.reindex_all", "Alles neu indexieren", "Knowledge"),
    ("prompts.create", "Eigene Prompts anlegen", "Prompts"),
    ("prompts.share", "Prompts freigeben", "Prompts"),
    ("skills.create", "Eigene Skills anlegen", "Skills"),
    ("skills.share", "Skills freigeben", "Skills"),
    ("skills.scripts", "Skripte in Skills pflegen", "Skills"),
    ("mcp.create", "Eigene MCP-Server anlegen", "MCP"),
    ("mcp.share", "MCP-Server freigeben", "MCP"),
    ("retrieval.profiles", "Retrieval-Profile verwalten", "Retrieval"),
    ("models.manage", "Verbindungen und Modelle verwalten", "Modelle"),
    ("models.use_all", "Alle Modelle nutzen", "Modelle"),
    ("models.access", "Modell-Freigaben verwalten", "Modelle"),
    ("users.manage", "Benutzer verwalten", "Benutzer"),
    ("groups.manage", "Gruppen verwalten", "Benutzer"),
    ("roles.manage", "Rollen verwalten", "Benutzer"),
    ("settings.manage", "Einstellungen ändern (Einlesen, Tools, Anmeldung, Aufbewahrung, Archiv, Verhalten)", "System"),
    ("audit.view", "Protokoll einsehen", "System"),
)
KEYS = tuple(k for k, _label, _group in CATALOG)

# Eingebaute Rollen (Name = Wert von users.role); die Rechte sind fest
BUILTIN: dict[str, tuple[str, ...]] = {
    "user": ("knowledge.create", "prompts.create", "skills.create"),
    "editor": (
        "knowledge.create",
        "knowledge.share",
        "knowledge.group_write",
        "prompts.create",
        "prompts.share",
        "skills.create",
        "skills.share",
        "skills.scripts",
        "mcp.create",
        "mcp.share",
    ),
    "admin": (ALL,),
}
BUILTIN_DESCRIPTIONS = {
    "user": "Chatten und eigenes Knowledge anlegen",
    "editor": "Zusätzlich Knowledge freigeben und das der eigenen Gruppen bearbeiten",
    "admin": "Alle Rechte",
}


def allows(permissions, permission: str) -> bool:
    """Enthaelt die Rechtemenge ``permission`` (oder den Platzhalter fuer alle)?"""
    return ALL in permissions or permission in permissions
