# Basis-Images auf Manifest-Digest gepinnt (multi-arch, amd64+arm64); Dependabot aktualisiert den Digest zusammen mit dem Tag.
# --- Stage 1: React-Frontend bauen -------------------------------------------
# Separater Node-Build-Layer; das Ergebnis (statische Assets) wird in das
# Runtime-Image kopiert. Node ist zur Laufzeit nicht noetig.
FROM node:26-slim@sha256:0d1e33586362bb9e608c4e751e7a9e7edb55c9ac11461ed5666af696cc461dd4 AS frontend

WORKDIR /build
COPY frontend/package.json frontend/package-lock.json ./frontend/
RUN cd frontend && npm ci

COPY frontend ./frontend
# vite schreibt direkt nach ../app/static (relativ zu frontend/) => /build/app/static
RUN cd frontend && npm run build


# --- Stage 2: Python-Runtime -------------------------------------------------
FROM python:3.14-slim-bookworm@sha256:48b13b003dda20b16f9442b8475aa05fe21bf6579a8c881db92ffb4d8fd20f83

LABEL maintainer="open-knowledge-ui"

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV PIP_NO_CACHE_DIR=1
ENV PIP_DISABLE_PIP_VERSION_CHECK=1
# Modell-Caches im Datenbereich? Nein: eigene Ordnung unter /app/.cache (Volume-Volumes
# drehen sich in docker-compose.yml um diese Pfade). HF_HOME deckt HuggingFace-Modelle
# (Embedding-/Reranking-Gewichte, Docling-Layout/TableFormer) ab, FASTEMBED_CACHE_PATH
# die ONNX-Caches von fastembed.
ENV HF_HOME=/app/.cache/huggingface
ENV FASTEMBED_CACHE_PATH=/app/.cache/fastembed

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    gosu \
    tesseract-ocr \
    tesseract-ocr-deu \
    poppler-utils \
    libgl1-mesa-glx \
    libglib2.0-0 \
    curl \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/*

# Install uv via pip (system-wide, direkt verfügbar)
RUN pip install --no-cache-dir uv

# Copy project files
COPY pyproject.toml ./
COPY README.md ./
# Overrides fuer das pip-Interface (liest [tool.uv] nicht), z. B. pillow>=13.
COPY uv-overrides.txt ./

# Install dependencies system-wide (no .venv!)
RUN uv pip install --system -e . --override uv-overrides.txt

# PyTorch mit CUDA: pyproject.toml pinnt torch fuer lokale Entwicklung auf das CPU-Wheel.
# Im Image ersetzen wir es durch das CUDA-Build von PyPI (bringt die CUDA-Runtime mit, auf
# dem Host genuegt der NVIDIA-Treiber + Container Toolkit). Beschleunigt Docling, das
# Embedding (HuggingFace-Modelle wie bge-m3) und den Reranker. Ohne GPU:
#   docker compose build --build-arg TORCH_BACKEND=cpu
ARG TORCH_BACKEND=cuda
RUN if [ "$TORCH_BACKEND" = "cuda" ]; then \
      uv pip install --system --reinstall-package torch --reinstall-package torchvision torch torchvision ; \
    fi

# Modelle (Embedding, Reranker, Docling, fastembed) werden standardmaessig NICHT ins Image gebacken:
# Sie laden beim ersten Gebrauch in die Volumes hf-cache / fastembed-cache (Download einmalig, danach
# im Volume). Das spart rund 2,2 GB im Image, und wer Embedding/Reranking ueber TEI oder Infinity
# betreibt, laedt nie etwas. Fuer Installationen ohne Internet beim ersten Start:
#   docker compose build --build-arg PRELOAD_MODELS=true
# (dann stecken die Standardmodelle im Image und befuellen frische Volumes beim ersten Start).
ARG PRELOAD_MODELS=false

# fastembed (ONNX): Embedding- und Sparse-Modell. Der Name muss zum EMBEDDING_MODEL der Laufzeit passen;
# fastembed erwartet den HF-Org-Prefix (z. B. sentence-transformers/...).
ARG EMBEDDING_MODEL=sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2
RUN if [ "$PRELOAD_MODELS" = "true" ]; then \
      python -c "from fastembed import TextEmbedding; TextEmbedding(model_name='${EMBEDDING_MODEL}', max_length=512)" \
      && python -c "from langchain_qdrant import FastEmbedSparse; FastEmbedSparse(model_name='Qdrant/bm25')"; \
    fi

# Docling-Modelle (Layout/DocLayNet + TableFormer): Docling laedt die Gewichte erst beim convert(),
# deshalb wird eine Minimal-PDF konvertiert. Die OCR-Engine ist zur Laufzeit waehlbar (OCR_ENGINE,
# siehe app/components/ocr.py); die Tesseract-Binary bleibt immer installiert.
RUN if [ "$PRELOAD_MODELS" = "true" ]; then python -c "\
from PIL import Image; \
Image.new('RGB',(100,100),'white').save('/tmp/_warm.pdf'); \
from docling.document_converter import DocumentConverter, PdfFormatOption; \
from docling.datamodel.base_models import InputFormat; \
from docling.datamodel.pipeline_options import PdfPipelineOptions, TesseractCliOcrOptions; \
conv = DocumentConverter(format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=PdfPipelineOptions(do_ocr=True, do_table_structure=True, ocr_options=TesseractCliOcrOptions(lang=['deu','eng'])))}); \
conv.convert('/tmp/_warm.pdf'); \
import os; os.remove('/tmp/_warm.pdf')"; fi

# Standardmodelle fuer Embedding und Reranking (HuggingFace). Andere Modelle waehlt man unter
# Administration > Einlesen & Modelle (Download beim ersten Mal, Cache im Volume hf-cache).
ARG HF_EMBEDDING_MODEL=sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2
ARG HF_RERANKER_MODEL=BAAI/bge-reranker-base
RUN if [ "$PRELOAD_MODELS" = "true" ]; then python -c "\
from sentence_transformers import SentenceTransformer, CrossEncoder; \
SentenceTransformer('${HF_EMBEDDING_MODEL}'); \
CrossEncoder('${HF_RERANKER_MODEL}')"; fi

# Copy rest of application
COPY . .

# Gebaute React-SPA aus dem Frontend-Stage uebernehmen. Die App serviert
# app/static/ und der 404-Catch-all liefert app/static/index.html.
COPY --from=frontend /build/app/static ./app/static

# Create directories. Die Daten-Subdirs (files/processed_files/images/
# summaries) legt ensure_directories zur Laufzeit unter /app/data an (das
# app-data-Volume ueberlagert /app/data leer).
RUN mkdir -p /app/data

# Copy entrypoint
COPY entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh

# Laeuft nicht als root (uid 1000, gid 0 fuer Docker-Volume-Kompatibilitaet). Der
# entrypoint wechselt beim Start mit gosu auf dieses Konto und gibt vorher die
# Daten-/Cache-Verzeichnisse frei (bestehende Volumes sind root-gehoert).
ARG APP_UID=1000
# Nicht rekursiv: ein chown -R ueber den Modell-Cache wuerde jede Datei als zweiten Layer ins Image
# kopieren (bei vorgeladenen Modellen +2 GB). Der entrypoint uebergibt Inhalte beim Start.
RUN mkdir -p /app/data /app/.cache \
    && useradd --uid "${APP_UID}" --gid 0 --no-create-home --system --shell /usr/sbin/nologin app \
    && chown "${APP_UID}:0" /app/data /app/.cache \
    && chmod g+rwX /app/data /app/.cache

EXPOSE 5000

ENTRYPOINT ["/entrypoint.sh"]
CMD ["python", "run_linux.py"]
