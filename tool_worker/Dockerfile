# Basis-Images auf Manifest-Digest gepinnt (multi-arch, amd64+arm64); Dependabot aktualisiert den Digest zusammen mit dem Tag.
# Node fuer MCP-Server per npx: das nodejs aus bookworm (18) ist fuer aktuelle Pakete zu alt
FROM node:26-bookworm-slim@sha256:91800df00693b328158b9ed5ed77eb28d63afdba500fed37789eed57dc17e214 AS node

FROM python:3.14-slim-bookworm@sha256:48b13b003dda20b16f9442b8475aa05fe21bf6579a8c881db92ffb4d8fd20f83

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /srv

# Ein Image fuer beide Rollen (TOOL_WORKER_ROLE=pandas|sql). MSSQL ueber pymssql (FreeTDS im Wheel):
# kein Microsoft-ODBC-Treiber noetig.
# LibreOffice nur fuer die Seitenvorschau von Word/ODT (POST /v1/office/to-pdf, Pandas-Rolle: ohne Netz,
# nicht als root). Schriften mit gleichen Metriken wie Arial/Times/Calibri, damit Umbrueche halten.
RUN apt-get update && apt-get install -y --no-install-recommends \
    libatomic1 libreoffice-writer fonts-liberation fonts-crosextra-carlito fonts-crosextra-caladea fonts-dejavu-core \
    && apt-get clean && rm -rf /var/lib/apt/lists/* \
    && rm -rf /usr/lib/libreoffice/share/gallery /usr/lib/libreoffice/share/template

COPY --from=node /usr/local/bin/node /usr/local/bin/node
COPY --from=node /usr/local/lib/node_modules/npm /usr/local/lib/node_modules/npm
RUN ln -s ../lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm \
    && ln -s ../lib/node_modules/npm/bin/npx-cli.js /usr/local/bin/npx

RUN pip install "pandas>=2.2" "numpy>=1.26" "openpyxl>=3.1.5" "charset-normalizer>=3.3" "duckdb>=1.4" "scipy>=1.14" "statsmodels>=0.14" "plotly>=6" "httpx>=0.28" "trafilatura>=2.1" "fastapi>=0.162" "uvicorn>=0.54" "pydantic>=2.12" "mcp>=2.4,<3" "uv>=0.5" \
    "sqlalchemy>=2.0" "psycopg[binary]>=3.2" "pymysql>=1.1" "pymssql>=2.3" "sqlglot>=25.0" \
    && find /usr/local/lib/python3.14/site-packages -type d \( -name tests -o -name test \) -prune -exec rm -rf {} +

COPY tool_worker /srv/tool_worker
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin worker \
    && mkdir -p /cache && chown 10001:10001 /cache
USER 10001

EXPOSE 8090
HEALTHCHECK --interval=30s --timeout=5s --retries=3 CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8090/health')"
CMD ["uvicorn", "tool_worker.wsgi:app", "--host", "0.0.0.0", "--port", "8090", "--workers", "2", "--timeout-keep-alive", "180"]
