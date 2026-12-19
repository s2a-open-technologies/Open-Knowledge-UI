import threading
import time

from app.ingest.loaders.docling_runtime import DoclingPool


class FakeDoc:
    document = "doc"


def make_pool(concurrency=1, idle=0):
    built, state = [], {"now": 0, "max": 0}

    class Conv:
        def convert(self, path):
            state["now"] += 1
            state["max"] = max(state["max"], state["now"])
            time.sleep(0.05)
            state["now"] -= 1
            return FakeDoc()

    def build(kind):
        built.append(kind)
        return Conv()

    pool = DoclingPool(
        concurrency=lambda: concurrency,
        idle_minutes=lambda: idle,
        build_pdf=lambda: build("pdf"),
        build_office=build,
    )
    return pool, built, state


def run_threads(pool, n):
    threads = [threading.Thread(target=pool.convert, args=("pdf", "a.pdf")) for _ in range(n)]
    [t.start() for t in threads]
    [t.join() for t in threads]


def test_one_converter_shared_and_serialised():
    pool, built, state = make_pool()
    run_threads(pool, 3)
    assert built == ["pdf"]  # Modelle nur einmal geladen
    assert state["max"] == 1  # nie mehr als eine Konvertierung gleichzeitig


def test_concurrency_setting_allows_parallel():
    pool, built, state = make_pool(concurrency=2)
    run_threads(pool, 4)
    assert built == ["pdf"] and state["max"] == 2


def test_rebuilt_after_ocr_change_and_per_kind(monkeypatch):
    pool, built, _ = make_pool()
    monkeypatch.setenv("OCR_ENGINE", "tesseract")
    pool.convert("pdf", "a.pdf")
    pool.convert("docx", "a.docx")
    pool.convert("odt", "a.odt")
    monkeypatch.setenv("OCR_ENGINE", "rapidocr")
    pool.convert("pdf", "a.pdf")
    assert built == ["pdf", "docx", "odt", "pdf"]


def test_unload_after_idle():
    pool, built, _ = make_pool()
    pool.convert("pdf", "a.pdf")
    pool._last_used = time.time() - 1000
    pool.unload_if_idle(600)
    pool.convert("pdf", "a.pdf")
    assert built == ["pdf", "pdf"]


def test_pools_do_not_share_state():
    a, built_a, _ = make_pool()
    b, built_b, _ = make_pool()
    a.convert("pdf", "x.pdf")
    b.convert("pdf", "x.pdf")
    assert built_a == ["pdf"] and built_b == ["pdf"]
