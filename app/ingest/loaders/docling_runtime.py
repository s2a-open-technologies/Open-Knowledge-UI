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
Gemeinsamer Docling-Converter fuer alle Verarbeitungen.

Ein ``DocumentConverter`` laedt Layout-, Tabellen- und OCR-Modelle. Frueher entstand
er je Datei neu; bei parallelen Verarbeitungen lagen so mehrere Modellsaetze im Speicher.
``DoclingPool`` haelt je Art (PDF mit OCR-Einstellung, Word, ODT) genau einen. Die Instanz
gehoert dem Prozesszustand (``app.core.runtime.state.docling``); das Modul selbst hat keinen
veraenderlichen Zustand.

* ``DOCLING_CONCURRENCY`` (mindestens 1) begrenzt, wie viele Konvertierungen gleichzeitig
  laufen. Alles andere der Verarbeitung (Vision-Modell, Embedding, Qdrant) bleibt parallel.
* ``DOCLING_IDLE_UNLOAD_MINUTES`` (0 = nie) gibt die Modelle nach Leerlauf
  wieder frei, damit der Chat-Betrieb nicht dauerhaft den Speicher haelt.
"""

import gc
import os
import threading
import time
from collections.abc import Callable
from logging import getLogger

logger = getLogger(__name__)

def setting_int(key: str) -> int:
    """Ganzzahl-Einstellung (DB, dann Umgebung); nie unter 0. Die Standardwerte stehen nur in
    der Einstellungsliste (``app/core/database_service.py``) und in ``docker-compose.yml``;
    fehlt der Wert ganz, ergibt das 0 (ein Dokument zur Zeit, keine Freigabe)."""
    try:
        from app.core.database_service import get_db_service
        from app.core.settings_service import SettingsService

        with get_db_service().session_scope(commit=False) as session:
            return max(0, SettingsService(session).get_int(key, 0))
    except Exception:
        return 0


def build_pdf_converter():
    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.pipeline_options import PdfPipelineOptions
    from docling.document_converter import DocumentConverter, PdfFormatOption

    from app.ingest.loaders.ocr import build_ocr_options

    do_ocr, ocr_options = build_ocr_options()
    kwargs = {
        "do_ocr": do_ocr,
        "do_table_structure": True,
        "generate_picture_images": True,
        "images_scale": 2,
    }
    if ocr_options is not None:
        kwargs["ocr_options"] = ocr_options
    return DocumentConverter(
        format_options={
            InputFormat.PDF: PdfFormatOption(pipeline_options=PdfPipelineOptions(**kwargs))
        }
    )


def build_office_converter(kind: str):
    from docling.datamodel.base_models import InputFormat
    from docling.document_converter import (
        DocumentConverter,
        OdtFormatOption,
        WordFormatOption,
    )

    if kind == "odt":
        return DocumentConverter(format_options={InputFormat.ODT: OdtFormatOption()})
    return DocumentConverter(format_options={InputFormat.DOCX: WordFormatOption()})


class DoclingPool:
    """Ein Converter je Dateiart, begrenzt gleichzeitige Konvertierungen, gibt im Leerlauf frei."""

    def __init__(
        self,
        concurrency: Callable[[], int] | None = None,
        idle_minutes: Callable[[], int] | None = None,
        build_pdf: Callable[[], object] = build_pdf_converter,
        build_office: Callable[[str], object] = build_office_converter,
    ) -> None:
        self._concurrency = concurrency or (lambda: setting_int("DOCLING_CONCURRENCY"))
        self._idle_minutes = idle_minutes or (
            lambda: setting_int("DOCLING_IDLE_UNLOAD_MINUTES")
        )
        self._build_pdf = build_pdf
        self._build_office = build_office
        self._lock = threading.Lock()
        self._converters: dict[tuple, object] = {}
        self._active = 0
        self._last_used = 0.0
        self._slots: threading.BoundedSemaphore | None = None
        self._slots_size = 0
        self._reaper: threading.Timer | None = None

    @staticmethod
    def _key(kind: str) -> tuple:
        if kind == "pdf":  # Aenderung der OCR-Einstellung ergibt einen neuen Converter
            return (
                "pdf",
                os.getenv("OCR_ENGINE"),
                os.getenv("OCR_LANGUAGES"),
                os.getenv("OCR_TESSERACT_CMD"),
            )
        return (kind,)

    def _converter(self, kind: str):
        """Aufruf nur mit gehaltenem ``_lock``."""
        key = self._key(kind)
        conv = self._converters.get(key)
        if conv is None:
            for old in [k for k in self._converters if k[0] == kind and k != key]:
                self._converters.pop(old)
            started = time.time()
            conv = self._build_pdf() if kind == "pdf" else self._build_office(kind)
            self._converters[key] = conv
            logger.info(
                f"Docling-Converter ({kind}) bereit ({time.time() - started:.1f} s)"
            )
        return conv

    def _semaphore(self) -> threading.BoundedSemaphore:
        """Passend zur Einstellung; neu gebaut, wenn der Wert wechselt und nichts laeuft."""
        size = max(1, self._concurrency())
        with self._lock:
            if self._slots is None or (size != self._slots_size and self._active == 0):
                self._slots, self._slots_size = threading.BoundedSemaphore(size), size
            return self._slots

    def convert(self, kind: str, file_path: str):
        """Konvertiert eine Datei; ``kind``: ``pdf``, ``docx`` oder ``odt``. Gibt das DoclingDocument zurueck."""
        slots = self._semaphore()
        with slots:
            with self._lock:
                self._active += 1
                conv = self._converter(kind)
            try:
                return conv.convert(file_path).document
            finally:
                with self._lock:
                    self._active -= 1
                    self._last_used = time.time()
                self._schedule_unload()

    def _schedule_unload(self) -> None:
        minutes = self._idle_minutes()
        with self._lock:
            if self._reaper is not None:
                self._reaper.cancel()
                self._reaper = None
            if minutes <= 0:
                return
            self._reaper = threading.Timer(
                minutes * 60, self.unload_if_idle, args=(minutes * 60,)
            )
            self._reaper.daemon = True
            self._reaper.start()

    def unload_if_idle(self, idle_seconds: float) -> None:
        with self._lock:
            if (
                self._active
                or not self._converters
                or time.time() - self._last_used < idle_seconds - 1
            ):
                return
            self._converters.clear()
        gc.collect()
        logger.info("Docling-Modelle nach Leerlauf freigegeben")

    def close(self) -> None:
        """Stoppt den Leerlauf-Timer und gibt die Converter frei (Tests, Beenden)."""
        with self._lock:
            if self._reaper is not None:
                self._reaper.cancel()
                self._reaper = None
            self._converters.clear()
