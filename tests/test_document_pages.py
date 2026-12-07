# ruff: noqa: F811  (pytest-Fixtures werden importiert und als Argument genutzt)
"""Seitenbilder eingelesener Dokumente: verschluesselt in der DB, Auslieferung nur ueber die API."""

from pathlib import Path

import pytest

from app.core import keys
from app.core.database_service import get_db_service
from app.core.models import DocumentPage
from app.ingest import page_images
from app.knowledge import service as knowledge
from tests.test_access import add_user, client_for
from tests.test_ingest import make_ingestion, no_enrichment, qd  # noqa: F401
from tests.test_my_uploads import app, fake_models  # noqa: F401

ADMIN = {"id": 1, "role": "admin", "username": "admin"}


def make_pdf(tmp_path, pages=2):
    pdfium = pytest.importorskip("pypdfium2")
    pdf = pdfium.PdfDocument.new()
    for _ in range(pages):
        pdf.new_page(300, 400)
    path = tmp_path / "vertrag.pdf"
    pdf.save(str(path))
    return path


def add_doc(kn, document_id="grp-1", name="vertrag.pdf", uploaded_by=None):
    get_db_service().add_document(
        document_id=document_id, filename=name, knowledge_id=kn["row_id"], uploaded_by=uploaded_by
    )
    with get_db_service().session_scope(commit=False) as db:
        from app.core.models import UserDocument

        return db.query(UserDocument).filter_by(document_id=document_id).one().id


def test_pdf_pages_are_stored_sealed_and_load_back_as_an_image(db, tmp_path):
    kn = knowledge.get_knowledge(None)
    assert page_images.store_pages(kn, "grp-1", make_pdf(tmp_path)) == 2
    assert [p["page_no"] for p in page_images.list_pages("grp-1")] == [1, 2]
    with get_db_service().session_scope(commit=False) as s:
        raw = bytes(s.query(DocumentPage).filter_by(page_no=1).one().data)
    assert keys.is_sealed(raw)  # in der DB steht nie das Klartext-Bild
    assert b"RIFF" not in raw[:64] and b"\xff\xd8" not in raw[:64]
    data, mime = page_images.load_page(kn, "grp-1", 1)
    assert mime in ("image/webp", "image/jpeg") and (data[:4] == b"RIFF" or data[:2] == b"\xff\xd8")
    assert page_images.store_pages(kn, "grp-1", make_pdf(tmp_path, pages=1)) == 1  # ersetzt
    assert len(page_images.list_pages("grp-1")) == 1


def test_word_and_odt_become_pages_through_the_pdf_conversion(db, tmp_path, monkeypatch):
    kn = knowledge.get_knowledge(None)
    pdf = make_pdf(tmp_path, pages=3)
    seen = []

    def fake_convert(path, workdir):  # LibreOffice ist im Test nicht noetig: die PDF kommt fertig
        seen.append(path.suffix)
        target = workdir / "dokument.pdf"
        target.write_bytes(pdf.read_bytes())
        return target

    monkeypatch.setattr(page_images, "_convert_to_pdf", fake_convert)
    for name in ("brief.docx", "alt.doc", "text.odt"):
        (tmp_path / name).write_bytes(b"x")
        assert page_images.store_pages(kn, name, tmp_path / name) == 3
    assert seen == [".docx", ".doc", ".odt"]


def test_when_the_worker_cannot_convert_word_has_no_pages(db, tmp_path, monkeypatch):
    from app.agent.toolworker import client as worker

    class Down:
        def office_to_pdf(self, data, suffix, timeout_s=120):
            raise worker.ToolWorkerUnavailable("Der Tool-Worker ist nicht erreichbar.")

    kn = knowledge.get_knowledge(None)
    (tmp_path / "a.docx").write_bytes(b"x")
    monkeypatch.setattr(worker, "get_client", lambda role="pandas": Down())
    assert page_images.store_pages(kn, "a", tmp_path / "a.docx") == 0


def test_the_conversion_goes_through_the_tool_worker_client(db, tmp_path, monkeypatch):
    from app.agent.toolworker import client as worker

    pdf = make_pdf(tmp_path, pages=2)
    calls = []

    class Fake:
        def office_to_pdf(self, data, suffix, timeout_s=120):
            calls.append((data, suffix))
            return pdf.read_bytes()

    monkeypatch.setattr(worker, "get_client", lambda role="pandas": Fake())
    kn = knowledge.get_knowledge(None)
    (tmp_path / "brief.docx").write_bytes(b"inhalt")
    assert page_images.store_pages(kn, "w", tmp_path / "brief.docx") == 2
    assert calls == [(b"inhalt", ".docx")]


def test_other_formats_and_broken_files_have_no_pages_and_do_not_raise(db, tmp_path):
    kn = knowledge.get_knowledge(None)
    (tmp_path / "a.xlsx").write_bytes(b"x")
    (tmp_path / "kaputt.pdf").write_bytes(b"kein pdf")
    assert page_images.store_pages(kn, "g", tmp_path / "a.xlsx") == 0
    assert page_images.store_pages(kn, "g", tmp_path / "kaputt.pdf") == 0
    assert page_images.list_pages("g") == []


def test_the_api_serves_pages_only_to_users_who_may_read_the_knowledge(app, db, tmp_path):
    kn = knowledge.create_knowledge("Privat")
    page_images.store_pages(kn, "grp-1", make_pdf(tmp_path))
    add_doc(kn)
    from app.auth import access

    owner_user = add_user(db, "owner", "editor")
    access.add_grant("knowledge", kn["id"], "user", owner_user["id"], "read")
    reader = client_for(app, owner_user)
    stranger = client_for(app, add_user(db, "fremd", "editor"))

    info = reader.get("/api/documents/group/grp-1/pages")
    assert info.status_code == 200 and info.json()["count"] == 2
    img = reader.get("/api/documents/group/grp-1/pages/1")
    assert img.status_code == 200 and img.headers["cache-control"] == "private, no-store"
    assert img.headers["content-type"] in ("image/webp", "image/jpeg") and len(img.content) > 50
    assert reader.get("/api/documents/group/grp-1/pages/9").status_code == 404
    assert stranger.get("/api/documents/group/grp-1/pages").status_code == 404
    assert stranger.get("/api/documents/group/grp-1/pages/1").status_code == 404


def test_without_the_knowledge_key_the_pages_are_unreadable(app, db, tmp_path):
    kn = knowledge.create_knowledge("Weg")
    page_images.store_pages(kn, "grp-1", make_pdf(tmp_path, pages=1))
    add_doc(kn)
    user = add_user(db, "leser", "editor")
    from app.auth import access

    access.add_grant("knowledge", kn["id"], "user", user["id"], "read")
    c = client_for(app, user)
    assert c.get("/api/documents/group/grp-1/pages/1").status_code == 200
    keys.shred(keys.KNOWLEDGE, kn["id"])
    keys.forget(keys.KNOWLEDGE, kn["id"])
    assert c.get("/api/documents/group/grp-1/pages/1").status_code == 404


def test_deleting_the_document_or_the_knowledge_removes_the_pages(app, db, qd, tmp_path):
    from app.rag.collections import ensure_collection

    kn = knowledge.create_knowledge("Loeschen")
    ensure_collection(qd, kn["collection_name"], 7)
    page_images.store_pages(kn, "grp-1", make_pdf(tmp_path))
    doc_id = add_doc(kn)
    from app.auth import access

    editor = add_user(db, "schreiber", "editor")
    access.add_grant("knowledge", kn["id"], "user", editor["id"], "write")
    deleted = client_for(app, editor).delete(f"/api/documents/{doc_id}")
    assert deleted.status_code == 200, deleted.text
    assert page_images.list_pages("grp-1") == []

    page_images.store_pages(kn, "grp-2", make_pdf(tmp_path))
    knowledge.delete_knowledge(kn["id"])
    assert page_images.list_pages("grp-2") == []


def test_ingesting_a_pdf_keeps_its_pages_but_not_the_original(db, qd, no_enrichment, tmp_path, monkeypatch):
    from app.core.models import UserDocument
    from app.ingest.pipeline import DocumentIngestion

    # Docling ist hier nicht Thema: das Markdown kommt fest, die PDF selbst bleibt echt
    monkeypatch.setattr(DocumentIngestion, "_load_markdown", lambda self, *a, **k: "# Vertrag\n\nMiete 950 Euro.\n")
    source = make_pdf(tmp_path)
    target = Path("data/files") / source.name
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(source.read_bytes())
    with make_ingestion(qd) as ing:
        ing.ingest_documents()
    assert not target.exists()  # Original verworfen
    with get_db_service().session_scope(commit=False) as s:
        group = s.query(UserDocument).filter_by(filename="vertrag.pdf").one().document_id
    assert [p["page_no"] for p in page_images.list_pages(group)] == [1, 2]
    assert not list(Path("data").rglob("*.webp")) and not list(Path("data").rglob("*.jpg"))  # nirgends eine Bilddatei
