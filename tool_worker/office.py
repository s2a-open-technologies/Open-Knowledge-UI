"""Word/ODT per LibreOffice nach PDF (fuer die Seitenvorschau der App)."""

import os
import shutil
import subprocess
import tempfile
from pathlib import Path

SUFFIXES = {".docx", ".doc", ".odt"}


class OfficeError(Exception):
    """Umwandlung nicht moeglich (Text ist fuer die Antwort an die App gedacht)."""


def available() -> bool:
    return bool(shutil.which("soffice") or shutil.which("libreoffice"))


def to_pdf(data: bytes, suffix: str, timeout_s: float = 120) -> bytes:
    if suffix not in SUFFIXES:
        raise OfficeError("Dateityp nicht unterstützt")
    binary = shutil.which("soffice") or shutil.which("libreoffice")
    if not binary:
        raise OfficeError("LibreOffice ist im Worker nicht installiert")
    with tempfile.TemporaryDirectory(prefix="office-") as tmp:
        work = Path(tmp)
        source = work / f"dokument{suffix}"
        source.write_bytes(data)
        try:
            subprocess.run(
                [
                    binary,
                    f"-env:UserInstallation={(work / 'profil').as_uri()}",
                    "--headless",
                    "--norestore",
                    "--convert-to",
                    "pdf",
                    "--outdir",
                    str(work),
                    str(source),
                ],
                capture_output=True,
                timeout=timeout_s,
                check=False,
                env={**os.environ, "HOME": str(work)},
            )
        except subprocess.TimeoutExpired:
            raise OfficeError("Zeitlimit bei der Umwandlung überschritten") from None
        pdf = work / "dokument.pdf"
        if not pdf.exists():
            raise OfficeError("Die Datei ließ sich nicht umwandeln")
        return pdf.read_bytes()
