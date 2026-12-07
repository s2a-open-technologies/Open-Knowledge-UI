"""Migration 0044: Tabelle document_pages (idempotent, mit Rueckweg)."""

import os
import sqlite3
import subprocess
import sys


def _run(env, *args):
    return subprocess.run([sys.executable, "-m", "alembic", *args], env=env, check=True, capture_output=True)


def _tables(database):
    con = sqlite3.connect(database)
    names = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    con.close()
    return names


def test_migration_0044_creates_the_pages_table_and_can_be_repeated(tmp_path):
    database = tmp_path / "m.db"
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{database}"}
    _run(env, "upgrade", "0043")
    assert "document_pages" not in _tables(database)
    _run(env, "upgrade", "0044")
    assert "document_pages" in _tables(database)
    _run(env, "downgrade", "0043")
    assert "document_pages" not in _tables(database)
    _run(env, "upgrade", "head")
    assert "document_pages" in _tables(database)
