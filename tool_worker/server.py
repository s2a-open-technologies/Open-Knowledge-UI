"""HTTP-Schnittstelle des Tool-Workers (siehe docs/tool-worker-api.md)."""

import base64
import hmac
import logging
import os
from collections.abc import Callable
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, StrictStr

from tool_worker import __version__, fetch, office, sandbox
from tool_worker.frames import SUFFIXES

log = logging.getLogger("tool_worker")
MAX_CODE_CHARS = 20_000
MAX_FILE_CHARS = 512
MAX_BODY_BYTES = 1024 * 1024
MAX_OFFICE_BYTES = 64 * 1024 * 1024  # Word/ODT als Base64 (gilt nur fuer /v1/office/)


MAX_EXTRA_FILES = 4


class PandasRequest(BaseModel):
    file: StrictStr
    code: StrictStr
    extra_files: list[StrictStr] | None = None  # weitere Tabellen: dfs / duckdb_sql (t2, t3, ...)
    limits: Any = None


class OfficeRequest(BaseModel):
    suffix: StrictStr
    data: StrictStr  # Base64


class FetchRequest(BaseModel):
    url: StrictStr
    limits: Any = None


class SqlRequest(BaseModel):
    connection: dict[str, Any]
    sql: Any = None
    table: Any = None
    column: Any = None
    allowed_tables: Any = None
    blocked_columns: Any = None
    limits: Any = None
    max_distinct: Any = None


def _error(message: str, status: int) -> JSONResponse:
    return JSONResponse({"error": message}, status_code=status)


class _Guard:
    """Rolle, Token und Groesse pruefen, bevor eine Anfrage einen Handler erreicht (ASGI)."""

    def __init__(self, app, role: str, expected: bytes):
        self.app, self.role, self.expected = app, role, expected

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not scope["path"].startswith("/v1/"):
            return await self.app(scope, receive, send)
        path = scope["path"]
        headers = {
            k.decode("latin-1").lower(): v.decode("latin-1")
            for k, v in scope["headers"]
        }
        # pandas-Rolle: /v1/pandas und /v1/office/*; sql-Rolle: nur /v1/sql/*; fetch-Rolle: nur /v1/fetch
        wanted = "sql" if path.startswith("/v1/sql/") else "fetch" if path == "/v1/fetch" else "pandas"
        if self.role != wanted:
            return await _error("Nicht gefunden", 404)(scope, receive, send)
        limit = MAX_OFFICE_BYTES if path.startswith("/v1/office/") else MAX_BODY_BYTES
        sent = headers.get("authorization", "")
        given = sent[7:].encode() if sent.startswith("Bearer ") else b""
        if not hmac.compare_digest(given, self.expected):
            return await _error("Nicht autorisiert", 401)(scope, receive, send)
        try:
            declared = int(headers.get("content-length") or 0)
        except ValueError:
            declared = 0
        if declared > limit:
            return await _error("Anfrage zu groß", 413)(scope, receive, send)

        received = 0

        async def limited_receive():
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    raise ValueError("Anfrage zu groß")
            return message

        await self.app(scope, limited_receive, send)


def create_app(
    token: str,
    data_dir: "str | Callable[[], str]",
    *,
    runner=sandbox.run_job,
    max_timeout_s: float = 120,
    max_memory_mb: int = 4096,
    max_output_chars: int = 200_000,
    role: str = "pandas",
    sqlite_dir: str = "/sqlite",
    max_rows: int = 1000,
    max_sql_timeout_s: float = 60,
    max_distinct: int = 100_000,
    office_timeout_s: float = 120,
    fetcher_factory: Callable[..., "fetch.Fetcher"] = fetch.Fetcher,
    max_fetch_timeout_s: float = 30,
    max_fetch_bytes: int = 5 * 1024 * 1024,
) -> FastAPI:
    if role not in ("pandas", "sql", "fetch"):
        raise ValueError("TOOL_WORKER_ROLE muss pandas, sql oder fetch sein")
    if not token:
        raise ValueError("TOOL_WORKER_TOKEN ist nicht gesetzt")
    app = FastAPI(
        title="Open Knowledge UI Tool-Worker",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.add_middleware(_Guard, role=role, expected=token.encode())

    @app.exception_handler(RequestValidationError)
    async def invalid(_request, _exc):
        # Das Protokoll kennt nur diese eine Meldung (der App-Client wertet sie aus)
        return _error("Ungültige Anfrage", 400)

    def root() -> Path:
        return Path(data_dir() if callable(data_dir) else data_dir).resolve()

    @app.get("/health")
    def health():
        return {"status": "ok", "version": __version__, "role": role}

    def resolve(file: str) -> Path | None:
        if (
            not file
            or "\x00" in file
            or len(file) > MAX_FILE_CHARS
            or file.startswith("/")
        ):
            return None
        base = os.path.realpath(root())
        full = os.path.realpath(os.path.join(base, file))
        if not full.startswith(base + os.sep):
            return None
        target = Path(full)
        if target.suffix.lower() not in SUFFIXES or not target.is_file():
            return None
        return target

    def capper(limits):
        limits = limits if isinstance(limits, dict) else {}

        def cap(name, default, ceiling):
            try:
                value = float(limits.get(name, default))
            except (TypeError, ValueError):
                value = default
            return min(max(value, 1), ceiling)

        return cap

    @app.post("/v1/pandas")
    def pandas_run(data: PandasRequest):
        if len(data.code) > MAX_CODE_CHARS:
            return _error("Code zu lang", 413)
        cap = capper(data.limits)
        extras = data.extra_files or []
        if len(extras) > MAX_EXTRA_FILES:
            return _error("Ungültige Anfrage", 400)
        target = resolve(data.file)
        extra_targets = [resolve(name) for name in extras]
        if target is None or any(t is None for t in extra_targets):
            return _error("Datei nicht verfügbar", 404)
        more = (
            {
                "extra_paths": tuple(str(t) for t in extra_targets),
                "names": (data.file, *extras),
            }
            if extras
            else {}
        )
        try:
            out = runner(
                str(target),
                data.code,
                timeout_s=cap("timeout_s", 30, max_timeout_s),
                memory_mb=int(cap("memory_mb", 1024, max_memory_mb)),
                max_output_chars=int(cap("max_output_chars", 20_000, max_output_chars)),
                **more,
            )
        except Exception:
            log.exception("pandas-Lauf fehlgeschlagen")
            return _error("Interner Fehler", 500)
        return out

    @app.post("/v1/fetch")
    def fetch_page(data: FetchRequest):
        cap = capper(data.limits)
        fetcher = fetcher_factory(
            timeout_s=cap("timeout_s", 15, max_fetch_timeout_s),
            max_bytes=int(cap("max_bytes", max_fetch_bytes, max_fetch_bytes)),
        )
        try:
            page = fetch.fetch_page(
                data.url,
                fetcher=fetcher,
                max_chars=int(cap("max_chars", 200_000, 500_000)),
            )
        except fetch.FetchError as e:
            return {"ok": False, "error": str(e)}
        except Exception:
            log.exception("Seitenabruf fehlgeschlagen")
            return _error("Interner Fehler", 500)
        finally:
            fetcher.close()
        return {"ok": True, **page}

    @app.post("/v1/office/to-pdf")
    def office_to_pdf(data: OfficeRequest):
        try:
            raw = base64.b64decode(data.data, validate=True)
        except ValueError:
            return _error("Ungültige Anfrage", 400)
        try:
            pdf = office.to_pdf(raw, data.suffix.lower(), timeout_s=office_timeout_s)
        except office.OfficeError as e:
            return {"ok": False, "error": str(e)}
        except Exception:
            log.exception("Office-Umwandlung fehlgeschlagen")
            return _error("Interner Fehler", 500)
        return {"ok": True, "pdf": base64.b64encode(pdf).decode("ascii")}

    def sql_caps(data: SqlRequest):
        cap = capper(data.limits)
        return {
            "row_limit": int(cap("row_limit", 50, max_rows)),
            "timeout_s": cap("timeout_s", 15, max_sql_timeout_s),
            "max_cell_chars": int(cap("max_cell_chars", 500, 5000)),
        }

    def sql_filters(data: SqlRequest):
        tables = data.allowed_tables
        blocked = data.blocked_columns if isinstance(data.blocked_columns, dict) else {}
        return (
            {str(t) for t in tables} if isinstance(tables, list) else None,
            {
                str(t): {str(c) for c in (cols or [])}
                for t, cols in blocked.items()
                if isinstance(cols, list)
            },
        )

    # Je Aktion: (data, Zugriffsangaben, caps) -> Ergebnis-Dict. ``base`` bringt Verbindung,
    # SQLite-Ordner und die Freigaben mit.
    def _do_query(sqlengine, data, base, caps):
        return sqlengine.run_query(data.connection, data.sql, **base, **caps)

    def _do_schema(sqlengine, data, base, caps):
        return {
            "tables": sqlengine.read_schema(
                data.connection, **base, timeout_s=caps["timeout_s"]
            )
        }

    def _do_distinct(sqlengine, data, base, caps):
        try:
            wanted = int(data.max_distinct or 5000)
        except (TypeError, ValueError):
            wanted = 5000
        return sqlengine.distinct_values(
            data.connection,
            **base,
            table=data.table,
            column=data.column,
            max_distinct=min(max(wanted, 1), max_distinct),
            timeout_s=caps["timeout_s"],
            max_cell_chars=caps["max_cell_chars"],
        )

    def _do_profile(sqlengine, data, base, caps):
        return {
            "columns": sqlengine.profile_columns(
                data.connection, **base, timeout_s=caps["timeout_s"]
            )
        }

    def _do_test(sqlengine, data, base, caps):
        return sqlengine.check_connection(
            data.connection,
            sqlite_dir=sqlite_dir,
            timeout_s=min(caps["timeout_s"], 15),
        )

    sql_actions = {
        "query": _do_query,
        "schema": _do_schema,
        "distinct": _do_distinct,
        "profile": _do_profile,
        "test": _do_test,
    }

    def sql_run(action: str, data: SqlRequest):
        from tool_worker import sqlengine
        from tool_worker.sqlcheck import SqlRejected

        if action == "query" and not isinstance(data.sql, str):
            return _error("Ungültige Anfrage", 400)
        if action == "distinct" and not all(
            isinstance(v, str) and v for v in (data.table, data.column)
        ):
            return _error("Ungültige Anfrage", 400)
        allowed, blocked = sql_filters(data)
        base = {
            "sqlite_dir": sqlite_dir,
            "allowed_tables": allowed,
            "blocked_columns": blocked,
        }
        try:
            result = sql_actions[action](sqlengine, data, base, sql_caps(data))
        except (SqlRejected, sqlengine.SqlError) as e:
            return {"ok": False, "error": str(e)}
        except Exception:
            log.exception("SQL-Lauf fehlgeschlagen")
            return _error("Interner Fehler", 500)
        return {
            "ok": True,
            **result,
        }  # Zellwerte sind schon JSON-tauglich (sqlengine._cell)

    @app.post("/v1/sql/query")
    def sql_query_route(data: SqlRequest):
        return sql_run("query", data)

    @app.post("/v1/sql/schema")
    def sql_schema_route(data: SqlRequest):
        return sql_run("schema", data)

    @app.post("/v1/sql/distinct")
    def sql_distinct_route(data: SqlRequest):
        return sql_run("distinct", data)

    @app.post("/v1/sql/profile")
    def sql_profile_route(data: SqlRequest):
        return sql_run("profile", data)

    @app.post("/v1/sql/test")
    def sql_test_route(data: SqlRequest):
        return sql_run("test", data)

    return app
