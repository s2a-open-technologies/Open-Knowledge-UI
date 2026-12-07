"""Migration 0045: Einstellungen des Abruf-Workers und user_documents.source_meta (idempotent, mit Rueckweg)."""

import os
import sqlite3
import subprocess
import sys


def _run(env, *args):
    return subprocess.run([sys.executable, "-m", "alembic", *args], env=env, check=True, capture_output=True)


def _state(database):
    con = sqlite3.connect(database)
    columns = {r[1] for r in con.execute("PRAGMA table_info(user_documents)")}
    keys = {r[0] for r in con.execute("SELECT key FROM settings WHERE key LIKE 'FETCH_%'")}
    con.close()
    return columns, keys


def test_migration_0045_adds_column_and_settings_and_can_be_repeated(tmp_path):
    database = tmp_path / "m.db"
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{database}"}
    _run(env, "upgrade", "0044")
    columns, keys = _state(database)
    assert "source_meta" not in columns and not keys
    _run(env, "upgrade", "0045")
    columns, keys = _state(database)
    assert "source_meta" in columns
    assert keys == {"FETCH_WORKER_URL", "FETCH_TIMEOUT_S", "FETCH_MAX_PAGES", "FETCH_MAX_CHARS"}
    _run(env, "downgrade", "0044")
    columns, keys = _state(database)
    assert "source_meta" not in columns and not keys
    _run(env, "upgrade", "head")
    assert "source_meta" in _state(database)[0]
