"""Seitenabruf fuer DeepResearch (Rolle ``fetch``): nur oeffentliche Ziele, Text als Markdown.

Sicherheitsmodell (der Worker haengt in einem eigenen Netz ohne Zugriff auf Datenbanken, das ist die
zweite Schicht; diese Pruefung ist die erste):

- Das Ziel wird selbst aufgeloest. Jede Adresse muss oeffentlich sein (kein Loopback, privat,
  Link-Local, CGNAT, Multicast, Metadaten, keine IPv4-in-IPv6-Tricks). Verbunden wird auf die geprueften
  IP-Adresse (kein zweites DNS bei der Verbindung, damit kein Rebinding); Host-Header und SNI bleiben
  der Hostname, das Zertifikat wird also gegen den Hostnamen geprueft.
- Nur http/https auf Port 80/443, keine Zugangsdaten in der URL.
- Weiterleitungen folgt der Code selbst (hoechstens 3) und prueft jedes Ziel neu.
- Obergrenzen fuer Zeit (Gesamtfrist) und Groesse (waehrend des Lesens), nur Text-Inhalte und PDF
  (PDF: eigene, groessere Grenze, Inhalt muss mit ``%PDF-`` beginnen; der Worker liest es nicht selbst,
  die App liefert es an ihre Einlese-Pipeline).
- robots.txt wird beachtet (nicht erreichbar oder fehlend = erlaubt).
"""

import base64
import hashlib
import ipaddress
import re
import socket
import time
from collections.abc import Callable
from urllib.parse import unquote, urljoin, urlsplit
from urllib.robotparser import RobotFileParser

import httpx

USER_AGENT = "OpenKnowledgeUI-Research/1.0 (+https://github.com/s2a-open-technologies/Open-Knowledge-UI)"
MAX_REDIRECTS = 3
ALLOWED_PORTS = {80, 443}
TEXT_TYPES = ("text/html", "application/xhtml+xml", "text/plain", "text/markdown")
PDF_TYPE = "application/pdf"
MAX_PDF_BYTES = 25 * 1024 * 1024
_FRONT_MATTER = re.compile(r"\A---\n.*?\n---\n", re.S)

# Zusaetzlich zu ``is_global``: Bereiche, die Python je nach Version als global meldet
_EXTRA_BLOCKED = tuple(
    ipaddress.ip_network(n)
    for n in (
        "100.64.0.0/10",  # CGNAT
        "192.0.0.0/24",
        "198.18.0.0/15",
        "169.254.0.0/16",
        "224.0.0.0/4",
        "240.0.0.0/4",
        "fd00:ec2::/32",  # AWS IPv6-Metadaten
        "64:ff9b::/96",  # NAT64
        "2002::/16",  # 6to4
    )
)


class FetchError(Exception):
    """Abruf nicht moeglich; die Meldung ist fuer das Modell und den Nutzer gedacht (deutsch)."""


def is_public_ip(value: str) -> bool:
    try:
        ip = ipaddress.ip_address(value.split("%")[0])
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    if not ip.is_global or ip.is_multicast:
        return False
    return not any(ip in net for net in _EXTRA_BLOCKED)


def check_url(url: str) -> tuple[str, str, int]:
    """Gibt (Schema, Host, Port) zurueck oder wirft FetchError."""
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        raise FetchError("Ungültige Adresse.") from None
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise FetchError("Nur http- und https-Adressen sind erlaubt.")
    if parts.username or parts.password:
        raise FetchError("Adressen mit Zugangsdaten sind nicht erlaubt.")
    port = port or (443 if parts.scheme == "https" else 80)
    if port not in ALLOWED_PORTS:
        raise FetchError("Nur die Ports 80 und 443 sind erlaubt.")
    return parts.scheme, parts.hostname.rstrip(".").lower(), port


def resolve_public(host: str, port: int, resolver: Callable = socket.getaddrinfo) -> str:
    """Loest den Host auf und liefert eine oeffentliche Adresse. Jede Adresse muss oeffentlich sein."""
    try:
        ipaddress.ip_address(host)
        addresses = [host]
    except ValueError:
        try:
            infos = resolver(host, port, type=socket.SOCK_STREAM)
        except OSError:
            raise FetchError("Der Host ist nicht erreichbar.") from None
        addresses = [info[4][0] for info in infos]
    if not addresses:
        raise FetchError("Der Host ist nicht erreichbar.")
    if not all(is_public_ip(a) for a in addresses):
        raise FetchError("Diese Adresse ist nicht öffentlich erreichbar und wird nicht abgerufen.")
    return addresses[0]


class Fetcher:
    def __init__(
        self,
        *,
        timeout_s: float = 15,
        max_bytes: int = 5 * 1024 * 1024,
        max_pdf_bytes: int = MAX_PDF_BYTES,
        resolver: Callable = socket.getaddrinfo,
        transport: httpx.BaseTransport | None = None,
        respect_robots: bool = True,
    ):
        self.timeout_s = timeout_s
        self.max_bytes = max_bytes
        self.max_pdf_bytes = max_pdf_bytes
        self.resolver = resolver
        self.respect_robots = respect_robots
        # trust_env=False: keine Proxy-Umgebung, keine .netrc
        self.client = httpx.Client(
            transport=transport,
            trust_env=False,
            follow_redirects=False,
            timeout=httpx.Timeout(timeout_s),
            headers={"User-Agent": USER_AGENT, "Accept": "text/html,text/plain;q=0.9,application/pdf;q=0.8,*/*;q=0.1"},
        )

    def close(self) -> None:
        self.client.close()

    def _request(self, url: str, deadline: float, *, limit: int):
        """Ein GET ohne Weiterleitung auf die geprueften Adresse. Liefert (Antwort, Koerper)."""
        scheme, host, port = check_url(url)
        ip = resolve_public(host, port, self.resolver)
        target = urlsplit(url)
        ip_host = f"[{ip}]" if ":" in ip else ip
        default_port = 443 if scheme == "https" else 80
        netloc = ip_host if port == default_port else f"{ip_host}:{port}"
        pinned = target._replace(netloc=netloc).geturl()
        host_header = host if port == default_port else f"{host}:{port}"
        try:
            with self.client.stream(
                "GET",
                pinned,
                headers={"Host": host_header},
                extensions={"sni_hostname": host},
            ) as response:
                if response.is_redirect:
                    return response, b""
                kind = response.headers.get("content-type", "").split(";")[0].strip().lower()
                if response.status_code == 200 and kind and kind not in TEXT_TYPES and kind != PDF_TYPE:
                    raise FetchError(f"Inhaltstyp {kind} wird nicht übernommen (nur Text, HTML und PDF).")
                if kind == PDF_TYPE:
                    limit = self.max_pdf_bytes
                body = bytearray()
                for chunk in response.iter_bytes():
                    body += chunk
                    if len(body) > limit:
                        raise FetchError("Die Seite ist zu groß.")
                    if time.monotonic() > deadline:
                        raise FetchError("Zeitüberschreitung beim Abruf.")
                return response, bytes(body)
        except httpx.TimeoutException:
            raise FetchError("Zeitüberschreitung beim Abruf.") from None
        except httpx.HTTPError:
            raise FetchError("Die Seite ist nicht erreichbar.") from None

    def _allowed_by_robots(self, url: str, deadline: float) -> bool:
        parts = urlsplit(url)
        robots = f"{parts.scheme}://{parts.netloc}/robots.txt"
        try:
            response, body = self._request(robots, deadline, limit=512 * 1024)
        except FetchError:
            return True
        if response.status_code != 200:
            return True
        parser = RobotFileParser()
        parser.parse(body.decode("utf-8", "replace").splitlines())
        return parser.can_fetch(USER_AGENT, url)

    def get(self, url: str) -> dict:
        """Ruft die Seite ab (mit Weiterleitungen) und liefert Rohtext und Angaben zum Abruf."""
        deadline = time.monotonic() + self.timeout_s
        current = url
        for _ in range(MAX_REDIRECTS + 1):
            check_url(current)
            if self.respect_robots and not self._allowed_by_robots(current, deadline):
                raise FetchError("Die Seite darf laut robots.txt nicht automatisch abgerufen werden.")
            response, body = self._request(current, deadline, limit=self.max_bytes)
            if response.is_redirect:
                location = response.headers.get("location")
                if not location:
                    raise FetchError("Ungültige Weiterleitung.")
                current = urljoin(current, location)
                continue
            if response.status_code != 200:
                raise FetchError(f"Die Seite antwortet mit Status {response.status_code}.")
            kind = response.headers.get("content-type", "").split(";")[0].strip().lower()
            if kind == PDF_TYPE:
                if not body.startswith(b"%PDF-"):
                    raise FetchError("Die Datei ist kein gültiges PDF.")
                return {
                    "final_url": current,
                    "http_status": response.status_code,
                    "content_type": PDF_TYPE,
                    "pdf": body,
                }
            encoding = response.encoding or "utf-8"
            return {
                "final_url": current,
                "http_status": response.status_code,
                "content_type": response.headers.get("content-type", "").split(";")[0].strip().lower(),
                "html": body.decode(encoding, "replace"),
            }
        raise FetchError("Zu viele Weiterleitungen.")


def extract(raw: dict, url: str, max_chars: int) -> dict:
    """Hauptinhalt als Markdown plus Herkunftsangaben (trafilatura; kein JavaScript)."""
    if raw["content_type"] == PDF_TYPE:
        return _pdf_result(raw, url)
    html = raw["html"]
    if raw["content_type"] in ("text/plain", "text/markdown"):
        text, meta = html.strip(), {}
    else:
        import trafilatura

        doc = trafilatura.extract_with_metadata(
            html,
            url=raw["final_url"],
            output_format="markdown",
            include_tables=True,
            include_formatting=True,
            include_comments=False,
        )
        if doc is None or not (doc.text or "").strip():
            raise FetchError("Aus der Seite ließ sich kein Text gewinnen.")
        text = _FRONT_MATTER.sub("", doc.text, count=1).strip()
        meta = {
            "title": doc.title,
            "author": doc.author,
            "published": doc.date,
            "language": doc.language,
            "sitename": doc.sitename,
        }
    if not text:
        raise FetchError("Aus der Seite ließ sich kein Text gewinnen.")
    truncated = len(text) > max_chars
    if truncated:
        text = text[:max_chars]
    host = urlsplit(raw["final_url"]).hostname or ""
    return {
        "url": url,
        "final_url": raw["final_url"],
        "domain": host,
        "title": (meta.get("title") or host)[:300],
        "author": meta.get("author") or None,
        "published": meta.get("published") or None,
        "language": meta.get("language") or None,
        "http_status": raw["http_status"],
        "content_type": raw["content_type"],
        "markdown": text,
        "truncated": truncated,
        "content_hash": hashlib.sha256(text.encode("utf-8")).hexdigest(),
    }


def _pdf_result(raw: dict, url: str) -> dict:
    """PDF unveraendert (Base64) an die App; Titel vorlaeufig der Dateiname, die App liest den Inhalt."""
    host = urlsplit(raw["final_url"]).hostname or ""
    name = unquote(urlsplit(raw["final_url"]).path.rsplit("/", 1)[-1])
    stem = re.sub(r"\.pdf$", "", name, flags=re.I).replace("_", " ").strip()
    return {
        "url": url,
        "final_url": raw["final_url"],
        "domain": host,
        "title": (stem or host)[:300],
        "author": None,
        "published": None,
        "language": None,
        "http_status": raw["http_status"],
        "content_type": PDF_TYPE,
        "markdown": "",
        "pdf": base64.b64encode(raw["pdf"]).decode("ascii"),
        "truncated": False,
        "content_hash": hashlib.sha256(raw["pdf"]).hexdigest(),
    }


def fetch_page(url: str, *, fetcher: Fetcher, max_chars: int = 200_000) -> dict:
    return extract(fetcher.get(url), url, max_chars)
