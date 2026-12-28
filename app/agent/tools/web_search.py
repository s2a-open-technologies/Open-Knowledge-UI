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
Web-Suche Tool (Anbieter: siehe search_providers.py)
"""

import logging
import time
from logging import getLogger
from urllib.parse import urlsplit

from langchain_core.tools.structured import StructuredTool
from pydantic import BaseModel, Field

from app.agent.tools import search_providers
from app.core.phase_logger import Phase, phase_logger

logger = getLogger(__name__)

class WebSearchInput(BaseModel):
    """Input model für web_search_tool."""

    query: str = Field(
        description="Die Suchanfrage in natürlicher Sprache (z.B. 'Was ist die Hauptstadt von Frankreich?')"
    )
    num_results: int = Field(
        default=10, description="Anzahl der Suchergebnisse (Standard: 10, Maximum: 50)"
    )
    categories: str = Field(
        default="general",
        description="Durchsuchbare Kategorien, Komma-getrennt (z.B. 'general,news,science')",
    )


WEB_SEARCH_DESCRIPTION = """
### Tool Name:
web_search_tool

### Tool Description:
Durchsucht das Web nach Informationen, die nicht in der lokalen
Vektordatenbank oder den hochgeladenen Dokumenten vorhanden sind. Dieses Tool dient als Ergänzung
zum RAG-System: Immer wenn eine Nutzerfrage Wissen erfordert, das weder in den Dokumenten noch
im internen Wissen des Modells abgebildet ist, kann dieses Tool externe Quellen abrufen.

### Wann dieses Tool verwenden:
1. Wenn die Nutzerfrage Themen betrifft, die **nicht in den hochgeladenen Dokumenten** enthalten sind.
2. Wenn die lokale Vektordatenbank (`document_search_tool`) **keine passenden Ergebnisse** liefert.
3. Wenn aktuelle, tagesaktuelle oder sehr spezifische Informationen benötigt werden, die das RAG-System nicht abdeckt.
4. Zur Ergänzung und Validierung von Fakten, bei denen die internen Quellen lückenhaft sein könnten.

### Workflow:
1. Prüfe zuerst, ob `document_search_tool` die Frage beantworten kann.
2. Nur wenn die lokalen Dokumente keine ausreichende Antwort liefern, formuliere eine präzise Suchanfrage.
3. Rufe `web_search_tool` mit der Query auf.
4. Analysiere die Suchergebnisse und extrahiere relevante Informationen.
5. Kombiniere die externen Ergebnisse mit dem Kontext aus den lokalen Dokumenten.

### Input:
- query: Die Suchanfrage (präzise, mit Keywords)
- num_results: Anzahl Ergebnisse (Standard: 10, Maximum: 50)
- categories: Kategorien (z.B. 'general,news,science,tech')

### Output:
Ein formatierter String mit:
- Titel der Suchergebnisse
- URL der Quelle
- Kurze Zusammenfassung/Content-Snippet
- Veröffentlichtes Datum (falls verfügbar)

### Beispiel-Output:
```
Ergebnisse für 'Hauptstadt Frankreich Einwohnerzahl':

1. **Frankreich – Wikipedia**
   URL: https://de.wikipedia.org/wiki/Frankreich
   Zusammenfassung: Frankreich ist ein Land in Westeuropa mit der Hauptstadt Paris...

2. **Paris: Bevölkerung, Fläche & Geschichte**
   URL: https://example.com/paris-daten
   Veröffentlicht: 2024-03-10
   Zusammenfassung: Paris hat rund 2,1 Millionen Einwohner im Stadtgebiet...
```

### Bei leeren Ergebnissen (WICHTIG!):
- Wenn die Rückmeldung "Keine Suchergebnisse für ..." lautet, **muss** du die Query ändern und erneut versuchen.
- Versuche bis zu 3 verschiedene Formulierungsansätze:
  1. **Breiter/formaler**: Statt "CEO von Apple reagiert auf Krise" → "Apple CEO Strategie"
  2. **Andere Keywords**: Statt Personennamen → Firmenname/Thema (z.B. "Apple Krisenmanagement")
  3. **Englisch versuchen**: "Apple CEO crisis management" → oft bessere Ergebnisse
- **Nie** eine leere Antwort zurückgeben — wenn alle 3 Versuche leer sind, antworte:
  "Für diese spezifische Anfrage wurden keine öffentlichen Informationen gefunden."

### WICHTIG:
- Nutze dieses Tool **nur dann**, wenn die lokalen Dokumente und das interne Wissen nicht ausreichen.
- Ergebnisse sind bereits nach Relevanz sortiert.
- Bei Zeitangaben immer das Veröffentlichungsdatum der Quelle nennen.
- Formuliere die Query neutral und faktenbasiert, nicht als Nachrichten-Suche.
"""


def _log(message: str, level=logging.INFO, duration: float = 0.0) -> None:
    phase_logger.log_phase(
        Phase.TOOL_EXECUTION, f"Tool: web_search | {message}", duration=duration, level=level
    )


def _mask_query(query: str, pii_filter_client) -> str:
    """Query vor dem Versand maskieren; wirft ``_SearchAbort`` mit der Meldung fuer das Modell.

    Schlaegt das fehl, wird NICHT unmaskiert gesucht: die Suche verlaesst das System, die
    Maskierung ist ihr Zweck.
    """
    import re

    from app.chat.pii_client import mapping_pairs

    try:
        filter_result = pii_filter_client.filter_text(query)
    except Exception as e:
        logger.warning(f"PII-Filter für Web-Suche fehlgeschlagen: {e}")
        filter_result = None
    if filter_result is None or filter_result.error:
        from app.chat.pii_session import unavailable_message

        raise _SearchAbort(
            "FEHLER: Die Suche wurde abgebrochen, weil die Suchanfrage nicht maskiert "
            f"werden konnte ({unavailable_message(filter_result.error if filter_result else 'nicht erreichbar')}). "
            "Beantworte die Frage ohne Websuche."
        )
    search_query = query
    pairs = mapping_pairs(filter_result.mapping)
    if pairs:
        # PII-Werte direkt aus der Query entfernen (nicht durch [NAME_1] ersetzen)
        for _placeholder, value in pairs:
            search_query = search_query.replace(value, "")
        search_query = re.sub(r"\s+", " ", search_query).strip()
        # Nie die Rohfassung loggen: sie enthaelt genau die entfernten personenbezogenen Angaben
        logger.info(f"Suchanfrage PII-bereinigt ({len(pairs)} Angabe(n) entfernt)")
    elif filter_result.filtered != query:
        # Einseitiger Dienst ohne Mapping: den maskierten Text suchen, nie das Original
        search_query = filter_result.filtered
    if not search_query.strip():
        raise _SearchAbort(
            "FEHLER: Die Suchanfrage bestand nur aus personenbezogenen Angaben und wurde nicht gesendet."
        )
    return search_query


class _SearchAbort(Exception):
    """Abbruch mit fertiger Meldung fuer das Modell."""


MAX_RESEARCH_SEARCHES = 6


def _research_search_limit() -> str | None:
    """Im DeepResearch-Modus ist die Zahl der Suchen begrenzt (sonst sucht ein Modell endlos weiter)."""
    from app.rag.retrieval import get_scope_or_none

    scope = get_scope_or_none()
    if scope is None or not scope.research.get("enabled"):
        return None
    scope.research["searches"] = scope.research.get("searches", 0) + 1
    if scope.research["searches"] > MAX_RESEARCH_SEARCHES:
        return (
            f"Das Suchlimit der Recherche ({MAX_RESEARCH_SEARCHES} Suchen) ist erreicht. Übernimm noch geeignete "
            "Seiten aus den bisherigen Ergebnissen mit research_add (falls noch nicht geschehen) und schreibe "
            "dann die Antwort, ohne weitere Werkzeuge aufzurufen."
        )
    return None


def _remember_urls(search_query: str, results: list) -> None:
    """Merkt die gelieferten Adressen im Scope: nur sie darf DeepResearch abrufen (research_add)."""
    from app.rag.retrieval import get_scope_or_none

    scope = get_scope_or_none()
    if scope is None:
        return
    for result in results:
        url = str(result.get("url") or "").strip()
        try:
            parts = urlsplit(url)
            usable = parts.scheme in ("http", "https") and bool(parts.hostname)
        except ValueError:
            usable = False
        if usable:
            scope.web_urls.setdefault(url, search_query)


def _format_results(search_query: str, results: list, limit: int) -> str:
    _remember_urls(search_query, results[:limit])
    formatted = [f"Ergebnisse für '{search_query}':\n"]
    for i, result in enumerate(results[:limit], 1):
        entry = f"{i}. **{result.get('title', 'Ohne Titel')}**\n"
        entry += f"   URL: {result.get('url', '')}\n"
        if result.get("publishedDate"):
            entry += f"   Veröffentlicht: {result['publishedDate']}\n"
        content = result.get("content", "")
        if content:
            entry += f"   Zusammenfassung: {content[:200]}{'...' if len(content) > 200 else ''}\n"
        formatted.append(entry)
    return "\n".join(formatted)


def create_web_search_tool(search_config: dict, pii_filter_client=None) -> callable:
    """
    Erstellt das web_search_tool für den eingerichteten Anbieter.

    Args:
        search_config: provider, url, categories, key (siehe search_providers)
        pii_filter_client: Optionaler PII-Filter-Client zum Filtern von Queries

    Returns:
        Strukturiertes Tool für LangChain
    """

    def _web_search(
        query: str, num_results: int = 10, categories: str | None = None
    ) -> str:
        """Führt die Web-Suche durch."""
        start_time = time.time()
        stop = _research_search_limit()
        if stop:
            return stop
        try:
            search_query = _mask_query(query, pii_filter_client) if pii_filter_client else query
        except _SearchAbort as e:
            return str(e)

        _log(f"{len(search_query)} Zeichen")
        limit = min(max(1, num_results), 50)
        try:
            results = search_providers.search(search_config, search_query, limit, categories)
            if not results:
                _log("Keine Ergebnisse gefunden", duration=time.time() - start_time)
                return f"Keine Suchergebnisse für '{search_query}' gefunden."
            _log(f"{len(results)} Ergebnisse gefunden", duration=time.time() - start_time)
            return _format_results(search_query, results, limit)
        except search_providers.SearchError as e:
            _log(str(e), logging.WARNING)
            return f"FEHLER: {e}"
        except Exception as e:
            _log(f"Unerwarteter Fehler: {type(e).__name__}", logging.ERROR)
            return f"FEHLER: {type(e).__name__}"

    return StructuredTool.from_function(
        func=_web_search,
        name="web_search_tool",
        description=WEB_SEARCH_DESCRIPTION,
        args_schema=WebSearchInput,
    )
