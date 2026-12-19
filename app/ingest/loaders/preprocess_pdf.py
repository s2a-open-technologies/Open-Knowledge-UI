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
PDF-spezifisches Preprocessing via Docling.

Nutzt den gemeinsamen DocumentConverter (``docling_runtime``) mit waehlbarer OCR (OCR_ENGINE, siehe
``app/ingest/loaders/ocr.py``) und TableFormer (do_table_structure=True) fuer
saubere Tabellenextraktion. Bilder werden ueber generate_picture_images=True
als PIL-Bilder zur Verfuegung gestellt und in Lesereihenfolge via VisionLLM
beschrieben; Ergebnis ist Markdown.
"""

# Third party

# Custom imports
from app.core import runtime
from app.ingest.loaders.preprocess_base import PreprocessBase


class PreprocessPDF(PreprocessBase):
    """PDF-Preprocessing mit Docling (Layout, Tabellen, OCR, Bilder)."""

    def process_document(self, file_path: str, table_sink=None) -> str:
        """Verarbeitet die PDF und gibt Markdown (inkl. Bildbeschreibungen) zurueck."""
        document = runtime.state.docling.convert("pdf", file_path)
        return self.build_markdown_from_docling(document, file_path, table_sink)
