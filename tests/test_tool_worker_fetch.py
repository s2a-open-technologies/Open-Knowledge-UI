"""Seitenabruf des Fetch-Workers: SSRF-Schutz, Grenzen, Extraktion, Rollentrennung."""

import base64
import functools
import hashlib
import socket

import httpx
import pytest
from fastapi.testclient import TestClient

from tool_worker import fetch
from tool_worker.server import create_app

TOKEN = "t" * 32
ARTICLE = (
    '<html lang="de"><head><title>Titel - Seite</title><meta name="author" content="Eva Muster">'
    "</head><body><nav>Menü Menü</nav><article><h1>Überschrift</h1>"
    + "<p>" + ("Ein langer Absatz mit sinnvollem Inhalt über das Thema. " * 12) + "</p>"
    "<p>Zweiter Absatz mit weiteren Angaben und Zahlen 42.</p></article>"
    "<footer>Impressum</footer></body></html>"
)

HOSTS = {
    "example.org": "93.184.216.34",
    "other.example.org": "93.184.216.35",
    "internal.test": "10.0.0.5",
    "loop.test": "127.0.0.1",
    "meta.test": "169.254.169.254",
    "v6.test": "2606:2800:220:1:248:1893:25c8:1946",
}


def resolver(host, port, type=0):
    if host not in HOSTS:
        raise socket.gaierror("unbekannt")
    family = socket.AF_INET6 if ":" in HOSTS[host] else socket.AF_INET
    return [(family, socket.SOCK_STREAM, 6, "", (HOSTS[host], port))]


def make(handler, **kw):
    kw.setdefault("respect_robots", False)
    return fetch.Fetcher(resolver=resolver, transport=httpx.MockTransport(handler), **kw)


def page(request):
    return httpx.Response(200, headers={"content-type": "text/html; charset=utf-8"}, content=ARTICLE.encode())


@pytest.mark.parametrize(
    "ip,public",
    [
        ("93.184.216.34", True),
        ("2606:2800:220:1:248:1893:25c8:1946", True),
        ("127.0.0.1", False),
        ("10.1.2.3", False),
        ("172.16.0.1", False),
        ("192.168.1.1", False),
        ("169.254.169.254", False),
        ("100.64.0.1", False),
        ("100.100.100.200", False),
        ("0.0.0.0", False),
        ("224.0.0.1", False),
        ("::1", False),
        ("fe80::1", False),
        ("fd00:ec2::254", False),
        ("fc00::1", False),
        ("::ffff:127.0.0.1", False),
        ("::ffff:10.0.0.1", False),
        ("64:ff9b::7f00:1", False),
        ("kein-ip", False),
    ],
)
def test_is_public_ip(ip, public):
    assert fetch.is_public_ip(ip) is public


@pytest.mark.parametrize(
    "url",
    [
        "ftp://example.org/x",
        "file:///etc/passwd",
        "gopher://example.org",
        "http://user:pw@example.org/",
        "http://example.org:6333/",
        "http://example.org:22/",
        "https:///nohost",
        "javascript:alert(1)",
    ],
)
def test_check_url_rejects(url):
    with pytest.raises(fetch.FetchError):
        fetch.check_url(url)


def test_check_url_ok():
    assert fetch.check_url("https://Example.org./a?b=1") == ("https", "example.org", 443)
    assert fetch.check_url("http://example.org/") == ("http", "example.org", 80)


@pytest.mark.parametrize(
    "url",
    [
        "http://internal.test/",
        "http://loop.test/",
        "http://meta.test/latest/meta-data",
        "http://127.0.0.1/",
        "http://[::1]/",
        "http://10.0.0.5/",
        "http://localhost/",
        "http://qdrant/",
    ],
)
def test_private_targets_never_requested(url):
    calls = []

    def handler(request):
        calls.append(request)
        return page(request)

    with pytest.raises(fetch.FetchError):
        make(handler).get(url)
    assert calls == []


def test_one_private_address_among_several_blocks():
    def mixed(host, port, type=0):
        return [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port)),
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.5", port)),
        ]

    with pytest.raises(fetch.FetchError):
        fetch.resolve_public("example.org", 443, mixed)


def test_connects_to_checked_ip_with_host_and_sni():
    seen = {}

    def handler(request):
        seen["host"] = request.url.host
        seen["header"] = request.headers["host"]
        seen["sni"] = request.extensions.get("sni_hostname")
        return page(request)

    raw = make(handler).get("https://example.org/artikel?x=1")
    assert seen == {"host": "93.184.216.34", "header": "example.org", "sni": "example.org"}
    assert raw["final_url"] == "https://example.org/artikel?x=1"


def test_ipv6_target_is_bracketed():
    seen = {}

    def handler(request):
        seen["host"] = request.url.host
        return page(request)

    make(handler).get("https://v6.test/")
    assert seen["host"] == "2606:2800:220:1:248:1893:25c8:1946"


def test_redirect_to_private_target_is_blocked():
    def handler(request):
        if request.headers["host"] == "example.org":
            return httpx.Response(302, headers={"location": "http://internal.test/admin"})
        return page(request)

    with pytest.raises(fetch.FetchError, match="nicht öffentlich"):
        make(handler).get("https://example.org/")


def test_redirect_to_metadata_ip_literal_is_blocked():
    def handler(request):
        return httpx.Response(301, headers={"location": "http://169.254.169.254/latest/"})

    with pytest.raises(fetch.FetchError):
        make(handler).get("https://example.org/")


def test_relative_and_public_redirect_followed():
    def handler(request):
        if request.url.path == "/alt":
            return httpx.Response(301, headers={"location": "/neu"})
        return page(request)

    raw = make(handler).get("https://example.org/alt")
    assert raw["final_url"] == "https://example.org/neu"


def test_redirect_chain_limit():
    def handler(request):
        return httpx.Response(302, headers={"location": "/weiter"})

    with pytest.raises(fetch.FetchError, match="Weiterleitungen"):
        make(handler).get("https://example.org/")


def test_redirect_to_other_scheme_is_blocked():
    def handler(request):
        return httpx.Response(302, headers={"location": "file:///etc/passwd"})

    with pytest.raises(fetch.FetchError):
        make(handler).get("https://example.org/")


def test_size_limit_while_reading():
    def handler(request):
        return httpx.Response(200, headers={"content-type": "text/html"}, content=b"x" * 5000)

    with pytest.raises(fetch.FetchError, match="zu groß"):
        make(handler, max_bytes=1000).get("https://example.org/")


@pytest.mark.parametrize("kind", ["image/png", "application/octet-stream", "application/zip"])
def test_non_text_content_types_refused(kind):
    def handler(request):
        return httpx.Response(200, headers={"content-type": kind}, content=b"%PDF")

    with pytest.raises(fetch.FetchError, match="Inhaltstyp"):
        make(handler).get("https://example.org/datei")


def pdf_response(body=b"%PDF-1.7 inhalt"):
    return lambda request: httpx.Response(200, headers={"content-type": "application/pdf"}, content=body)


def test_pdf_is_returned_untouched_with_provenance():
    out = fetch.fetch_page(
        "https://example.org/dokumente/F%C3%B6rder_programm.pdf", fetcher=make(pdf_response())
    )
    assert base64.b64decode(out["pdf"]) == b"%PDF-1.7 inhalt"
    assert out["content_type"] == "application/pdf" and out["markdown"] == ""
    assert out["title"] == "Förder programm" and out["domain"] == "example.org"
    assert out["content_hash"] == hashlib.sha256(b"%PDF-1.7 inhalt").hexdigest()


def test_pdf_must_look_like_a_pdf():
    with pytest.raises(fetch.FetchError, match="kein gültiges PDF"):
        make(pdf_response(b"<html>nope</html>")).get("https://example.org/a.pdf")


def test_pdf_has_its_own_size_limit():
    with pytest.raises(fetch.FetchError, match="zu groß"):
        make(pdf_response(b"%PDF-" + b"x" * 5000), max_pdf_bytes=1000).get("https://example.org/a.pdf")
    # groesser als das Textlimit, aber unter dem PDF-Limit: erlaubt
    assert make(pdf_response(b"%PDF-" + b"x" * 5000), max_bytes=1000).get("https://example.org/a.pdf")["pdf"]


def test_pdf_over_private_address_is_still_refused():
    with pytest.raises(fetch.FetchError):
        make(pdf_response()).get("http://127.0.0.1/a.pdf")


def test_http_error_status():
    def handler(request):
        return httpx.Response(404, headers={"content-type": "text/html"}, content=b"weg")

    with pytest.raises(fetch.FetchError, match="404"):
        make(handler).get("https://example.org/")


def test_timeout_is_reported():
    def handler(request):
        raise httpx.ConnectTimeout("zu langsam")

    with pytest.raises(fetch.FetchError, match="Zeitüberschreitung"):
        make(handler).get("https://example.org/")


def test_connection_error_is_reported_without_details():
    def handler(request):
        raise httpx.ConnectError("[Errno 111] connect to 93.184.216.34 refused")

    with pytest.raises(fetch.FetchError) as e:
        make(handler).get("https://example.org/")
    assert "93.184" not in str(e.value)


def robots(text, article=page):
    def handler(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(200, headers={"content-type": "text/plain"}, content=text.encode())
        return article(request)

    return handler


def test_robots_disallow_is_respected():
    f = make(robots("User-agent: *\nDisallow: /privat\n"), respect_robots=True)
    with pytest.raises(fetch.FetchError, match="robots.txt"):
        f.get("https://example.org/privat/seite")
    assert f.get("https://example.org/offen")["http_status"] == 200


def test_missing_robots_means_allowed():
    def handler(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(404, content=b"")
        return page(request)

    assert make(handler, respect_robots=True).get("https://example.org/a")["http_status"] == 200


def test_extract_returns_main_text_and_metadata():
    raw = make(page).get("https://example.org/artikel")
    out = fetch.extract(raw, "https://example.org/artikel", 200_000)
    assert out["title"] and out["domain"] == "example.org"
    assert out["author"] == "Eva Muster"
    assert out["language"] == "de"
    assert "Überschrift" in out["markdown"] and "Zweiter Absatz" in out["markdown"]
    assert "Impressum" not in out["markdown"] and "Menü" not in out["markdown"]
    assert not out["markdown"].startswith("---")  # kein YAML-Kopf im Text
    assert len(out["content_hash"]) == 64 and out["truncated"] is False
    assert out["final_url"] == "https://example.org/artikel" and out["http_status"] == 200


def test_extract_truncates_and_hash_matches_text():
    raw = make(page).get("https://example.org/artikel")
    out = fetch.extract(raw, "https://example.org/artikel", 100)
    assert out["truncated"] is True and len(out["markdown"]) == 100


def test_extract_empty_page():
    raw = {"final_url": "https://example.org/", "http_status": 200, "content_type": "text/html", "html": "<html></html>"}
    with pytest.raises(fetch.FetchError, match="kein Text"):
        fetch.extract(raw, "https://example.org/", 1000)


def test_extract_plain_text():
    raw = {"final_url": "https://example.org/a.txt", "http_status": 200, "content_type": "text/plain", "html": " hallo welt \n"}
    out = fetch.extract(raw, "https://example.org/a.txt", 1000)
    assert out["markdown"] == "hallo welt" and out["title"] == "example.org"


# ---------- HTTP-Schnittstelle und Rollentrennung ----------


def fetch_app(handler, role="fetch"):
    factory = functools.partial(
        fetch.Fetcher, resolver=resolver, transport=httpx.MockTransport(handler), respect_robots=False
    )
    return TestClient(create_app(TOKEN, "/nonexistent", role=role, fetcher_factory=factory))


def post(client, path, body, token=TOKEN):
    return client.post(path, json=body, headers={"Authorization": f"Bearer {token}"})


def test_endpoint_returns_page_with_metadata():
    r = post(fetch_app(page), "/v1/fetch", {"url": "https://example.org/artikel"})
    body = r.json()
    assert r.status_code == 200 and body["ok"] is True
    assert body["domain"] == "example.org" and body["content_hash"] and "Überschrift" in body["markdown"]


def test_endpoint_reports_blocked_target_as_not_ok():
    r = post(fetch_app(page), "/v1/fetch", {"url": "http://10.0.0.5/"})
    assert r.status_code == 200 and r.json()["ok"] is False and "öffentlich" in r.json()["error"]


def test_endpoint_needs_token_and_valid_body():
    c = fetch_app(page)
    assert post(c, "/v1/fetch", {"url": "https://example.org/"}, token="falsch").status_code == 401
    assert post(c, "/v1/fetch", {"url": 5}).status_code == 400


def test_roles_are_separated():
    fetcher = fetch_app(page)
    assert post(fetcher, "/v1/pandas", {"file": "a.csv", "code": "result=1"}).status_code == 404
    assert post(fetcher, "/v1/office/to-pdf", {"suffix": ".docx", "data": ""}).status_code == 404
    assert post(fetcher, "/v1/sql/query", {"connection": {}}).status_code == 404
    pandas = fetch_app(page, role="pandas")
    assert post(pandas, "/v1/fetch", {"url": "https://example.org/"}).status_code == 404
    sql = fetch_app(page, role="sql")
    assert post(sql, "/v1/fetch", {"url": "https://example.org/"}).status_code == 404


def test_health_names_role():
    assert fetch_app(page).get("/health").json()["role"] == "fetch"
