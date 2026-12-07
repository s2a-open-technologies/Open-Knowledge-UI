"""Migration 0043: Knowledge-IDs in Grants und Modell-Konfigurationen werden UUIDs."""

import json
import os
import sqlite3
import subprocess
import sys

KNOWLEDGE_UUID = "11111111-1111-1111-1111-111111111111"


def _run(env, *args):
    return subprocess.run(
        [sys.executable, "-m", "alembic", *args],
        env=env,
        check=True,
        capture_output=True,
    )


def test_migration_0043_maps_grants_and_model_knowledge_to_uuids(tmp_path):
    database = tmp_path / "m.db"
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{database}"}
    _run(env, "upgrade", "0042")

    con = sqlite3.connect(database)
    con.execute("DELETE FROM model_configs")
    con.execute("DELETE FROM resource_grants")
    con.execute(
        "INSERT INTO knowledge "
        "(id, name, collection_name, is_default, is_public, kind, uuid) "
        "VALUES (7, 'Alt', 'kb_7', 0, 0, 'local', ?)",
        (KNOWLEDGE_UUID,),
    )
    con.execute(
        "INSERT INTO model_configs "
        "(id, connection_id, base_model, is_clone, visible, is_public, "
        "allow_extra_knowledge, knowledge_ids) "
        "VALUES (1, 1, 'm', 0, 1, 1, 1, '[7]')"
    )
    con.execute(
        "INSERT INTO resource_grants "
        "(id, resource_type, resource_id, principal_type, principal_id, access) "
        "VALUES (1, 'knowledge', 7, 'user', 1, 'read')"
    )
    con.execute(
        "INSERT INTO resource_grants "
        "(id, resource_type, resource_id, principal_type, principal_id, access) "
        "VALUES (2, 'model', 1, 'user', 1, 'read')"
    )
    con.commit()
    con.close()

    _run(env, "upgrade", "head")
    con = sqlite3.connect(database)
    assert (
        con.execute("SELECT resource_id FROM resource_grants WHERE id = 1").fetchone()[
            0
        ]
        == KNOWLEDGE_UUID
    )
    assert (
        con.execute("SELECT resource_id FROM resource_grants WHERE id = 2").fetchone()[
            0
        ]
        == "1"
    )
    assert json.loads(
        con.execute("SELECT knowledge_ids FROM model_configs WHERE id = 1").fetchone()[
            0
        ]
    ) == [KNOWLEDGE_UUID]
    con.close()

    _run(env, "downgrade", "0042")
    con = sqlite3.connect(database)
    assert (
        con.execute("SELECT resource_id FROM resource_grants WHERE id = 1").fetchone()[
            0
        ]
        == 7
    )
    assert (
        con.execute("SELECT resource_id FROM resource_grants WHERE id = 2").fetchone()[
            0
        ]
        == 1
    )
    assert json.loads(
        con.execute("SELECT knowledge_ids FROM model_configs WHERE id = 1").fetchone()[
            0
        ]
    ) == [7]
    con.close()

    _run(env, "upgrade", "head")
