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
DOCX/DOC/ODT-spezifisches Preprocessing via Docling.

Frueher wurde DOCX per python-docx + ZIP-Bildextraktion verarbeitet, damit
Bilder an der richtigen Textfluss-Position landen. Docling loest das ueber
die einheitliche DoclingDocument-Repraesentation (Markdown-Export in
Lesereihenfolge, Bilder an ihrer Stelle). Damit entfaellt der
komplette python-docx-Sonderweg.

DOCX/DOC nutzen den Word-Backend (WordFormatOption), ODT den ODT-Backend
(OdtFormatOption). Tabellen kommen direkt aus dem Dokumentmodell (kein
TableFormer noetig).
"""

# Standard library
import os


# Custom imports
from app.core import runtime
from app.ingest.loaders.preprocess_base import PreprocessBase


class PreprocessDOCX(PreprocessBase):
    """DOCX/DOC/ODT-Preprocessing mit Docling."""

    def process_document(self, file_path: str, table_sink=None) -> str:
        """Verarbeitet DOCX/DOC/ODT und gibt Markdown (inkl. Bildbeschreibungen) zurueck."""
        kind = "odt" if os.path.splitext(file_path)[1].lower() == ".odt" else "docx"
        document = runtime.state.docling.convert(kind, file_path)
        return self.build_markdown_from_docling(document, file_path, table_sink)
