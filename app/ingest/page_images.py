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
Seitenbilder fuer die Dokument-Vorschau.

Das Original wird nach dem Einlesen verworfen (gewollt). Davor wird jede Seite als Bild gerendert und
**verschluesselt in der Datenbank** abgelegt (``document_pages``, Schluessel des Knowledge, ``keys.seal``).
Es gibt keine Bilddatei im Datenordner; ausgeliefert wird nur ueber die API mit Zugriffspruefung. Wird der
Schluessel des Knowledge geloescht (Crypto-Shredding), sind die Bilder unlesbar.

Formate: PDF (pypdfium2), Bilddateien und Word/ODT (``.docx``, ``.doc``, ``.odt``): diese werden mit
LibreOffice **im Tool-Worker** (``POST /v1/office/to-pdf``, nicht im App-Image) erst nach PDF umgewandelt. Ist
der Worker nicht erreichbar oder scheitert die Umwandlung, gibt es fuer die Datei keine Seitenbilder (Markdown-Ansicht bleibt). Die Seitenzahlen stammen
aus dem PDF und koennen von den Seiten im Chunk-Payload abweichen (dort liefert Docling bei Word keine).
"""

import io
import tempfile
from logging import getLogger
from pathlib import Path

from app.core import keys
from app.core.database_service import get_db_service
from app.core.models import DocumentPage

logger = getLogger(__name__)

SCALE = 1.5  # PDF-Punkte -> Pixel (ca. 108 dpi): Text bleibt lesbar, Bilder bleiben klein
MAX_PAGES = 200
QUALITY = 80
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}
OFFICE_SUFFIXES = {".docx", ".doc", ".odt"}
CONVERT_TIMEOUT_S = 120


def _encode(image) -> tuple[bytes, str]:
    """Bild als WebP (sonst JPEG) kodieren."""
    image = image.convert("RGB")
    buffer = io.BytesIO()
    try:
        image.save(buffer, format="WEBP", quality=QUALITY)
        return buffer.getvalue(), "image/webp"
    except Exception:
        buffer = io.BytesIO()
        image.save(buffer, format="JPEG", quality=QUALITY)
        return buffer.getvalue(), "image/jpeg"


def _render_pdf(path: Path):
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(str(path))
    try:
        for index in range(min(len(pdf), MAX_PAGES)):
            image = pdf[index].render(scale=SCALE).to_pil()
            data, mime = _encode(image)
            yield index + 1, data, mime, image.width, image.height
    finally:
        pdf.close()


def _convert_to_pdf(path: Path, workdir: Path) -> Path | None:
    """Word/ODT als PDF (im Arbeitsordner) ueber den Tool-Worker; ``None``, wenn das nicht klappt.

    LibreOffice liegt im Worker (Pandas-Rolle: ohne Netz, nicht als root), nicht im App-Image.
    """
    from app.agent.toolworker.client import ToolWorkerUnavailable, get_client

    try:
        pdf = get_client().office_to_pdf(
            path.read_bytes(), path.suffix.lower(), timeout_s=CONVERT_TIMEOUT_S
        )
    except ToolWorkerUnavailable as e:
        logger.warning(f"Seitenvorschau von {path.name} nicht moeglich: {e}")
        return None
    target = workdir / "dokument.pdf"
    target.write_bytes(pdf)
    return target


def render_pages(path: str | Path):
    """Erzeugt ``(Seitennummer, Bytes, MIME, Breite, Hoehe)`` je Seite; hoechstens eine Seite im Speicher.

    Formate ohne Seitenbilder liefern nichts.
    """
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        yield from _render_pdf(path)
    elif suffix in OFFICE_SUFFIXES:
        with tempfile.TemporaryDirectory(prefix="ok-pages-") as tmp:
            pdf = _convert_to_pdf(path, Path(tmp))
            if pdf is not None:
                yield from _render_pdf(pdf)
    elif suffix in IMAGE_SUFFIXES:
        from PIL import Image

        with Image.open(path) as image:
            image.load()
            data, mime = _encode(image)
            yield 1, data, mime, image.width, image.height


def store_pages(knowledge: dict, document_id: str, path: str | Path) -> int:
    """Rendert das Dokument und speichert die Seiten verschluesselt (ersetzt vorhandene).

    Fehler sind nicht fatal: das Dokument wird trotzdem eingelesen. Liefert die Anzahl Seiten.
    """
    try:
        rendered = list(render_pages(path))
        if not rendered:
            return 0
        with get_db_service().session_scope() as db:
            db.query(DocumentPage).filter_by(document_id=document_id).delete()
            for number, data, mime, width, height in rendered:
                db.add(
                    DocumentPage(
                        knowledge_id=knowledge["row_id"],
                        document_id=document_id,
                        page_no=number,
                        mime=mime,
                        width=width,
                        height=height,
                        data=keys.seal(keys.KNOWLEDGE, knowledge["id"], data, conn=db.connection()),
                    )
                )
        return len(rendered)
    except Exception as e:
        logger.warning(f"Seitenbilder von {Path(path).name} nicht gespeichert: {type(e).__name__}: {e}")
        return 0


def list_pages(document_id: str) -> list[dict]:
    with get_db_service().session_scope(commit=False) as db:
        rows = (
            db.query(DocumentPage.page_no, DocumentPage.width, DocumentPage.height)
            .filter_by(document_id=document_id)
            .order_by(DocumentPage.page_no)
            .all()
        )
    return [{"page_no": n, "width": w, "height": h} for n, w, h in rows]


def load_page(knowledge: dict, document_id: str, page_no: int) -> tuple[bytes, str] | None:
    """Entschluesseltes Seitenbild ``(Bytes, MIME)`` oder ``None``."""
    with get_db_service().session_scope(commit=False) as db:
        row = (
            db.query(DocumentPage)
            .filter_by(document_id=document_id, knowledge_id=knowledge["row_id"], page_no=page_no)
            .first()
        )
        if row is None:
            return None
        sealed, mime = bytes(row.data), row.mime
    return keys.unseal(keys.KNOWLEDGE, knowledge["id"], sealed), mime


def delete_pages(document_id: str) -> None:
    with get_db_service().session_scope() as db:
        db.query(DocumentPage).filter_by(document_id=document_id).delete()
