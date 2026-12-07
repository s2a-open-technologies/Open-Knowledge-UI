"""Knowledge oeffentlich ueber UUID ansprechen

Revision ID: 0043
Revises: 0042

- ``resource_grants.resource_id`` wird Text. Knowledge-Grants speichern die UUID aus
  ``knowledge.uuid``; Modell-Grants die numerische ``model_configs.id`` als Text.
- ``model_configs.knowledge_ids`` (JSON) speichert UUID-Strings statt Integer.

Die interne Zeilen-ID ``knowledge.id`` bleibt unveraendert (Fremdschluessel, Ordnernamen).
Idempotent und SQLite-/Postgres-tauglich.
"""

import json

import sqlalchemy as sa

from alembic import op

revision = "0043"
down_revision = "0042"
branch_labels = None
depends_on = None


def _knowledge_map(conn) -> dict[int, str]:
    return {
        int(row_id): str(uuid)
        for row_id, uuid in conn.execute(
            sa.text("SELECT id, uuid FROM knowledge")
        ).all()
    }


def _rewrite_model_knowledge(
    conn, mapping: dict[int, str], reverse: bool = False
) -> None:
    back = {uuid: old for old, uuid in mapping.items()}
    rows = conn.execute(
        sa.text(
            "SELECT id, knowledge_ids FROM model_configs WHERE knowledge_ids IS NOT NULL"
        )
    ).all()
    for row_id, raw in rows:
        try:
            ids = json.loads(raw)
        except (TypeError, ValueError):
            continue
        if not isinstance(ids, list):
            continue
        rewritten = []
        for item in ids:
            try:
                if reverse:
                    rewritten.append(back[str(item)])
                else:
                    rewritten.append(mapping.get(int(item), str(item)))
            except (TypeError, ValueError, KeyError):
                rewritten.append(str(item))
        conn.execute(
            sa.text("UPDATE model_configs SET knowledge_ids = :value WHERE id = :id"),
            {"value": json.dumps(rewritten) if rewritten else None, "id": row_id},
        )


def _rebuild_grants(conn, id_type, convert) -> None:
    """resource_grants mit neuem Typ von resource_id neu aufbauen (SQLite und Postgres gleich).

    Erst die Zeilen lesen und die alte Tabelle loeschen, dann die Tabelle unter ihrem endgueltigen
    Namen anlegen: Constraint- und Indexnamen sind unter Postgres schemaweit eindeutig, ein Aufbau
    unter Hilfsnamen neben der alten Tabelle scheitert dort mit "relation already exists".
    """
    rows = conn.execute(
        sa.text(
            "SELECT resource_type, resource_id, principal_type, principal_id, access "
            "FROM resource_grants"
        )
    ).all()
    op.drop_table("resource_grants")
    op.create_table(
        "resource_grants",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("resource_type", sa.String(20), nullable=False),
        sa.Column("resource_id", id_type, nullable=False),
        sa.Column("principal_type", sa.String(10), nullable=False),
        sa.Column("principal_id", sa.Integer, nullable=False),
        sa.Column("access", sa.String(10), nullable=False),
        sa.UniqueConstraint(
            "resource_type",
            "resource_id",
            "principal_type",
            "principal_id",
            name="uq_resource_grant",
        ),
    )
    for resource_type, resource_id, principal_type, principal_id, access in rows:
        conn.execute(
            sa.text(
                "INSERT INTO resource_grants "
                "(resource_type, resource_id, principal_type, principal_id, access) "
                "VALUES (:rt, :rid, :pt, :pid, :access)"
            ),
            {
                "rt": resource_type,
                "rid": convert(resource_type, resource_id),
                "pt": principal_type,
                "pid": principal_id,
                "access": access,
            },
        )
    op.create_index(
        "ix_resource_grants_resource_id", "resource_grants", ["resource_id"]
    )
    op.create_index(
        "ix_resource_grants_resource_type", "resource_grants", ["resource_type"]
    )


def upgrade() -> None:
    conn = op.get_bind()
    mapping = _knowledge_map(conn)
    _rewrite_model_knowledge(conn, mapping)

    def to_text(resource_type, resource_id):
        if resource_type == "knowledge":
            try:
                return mapping.get(int(resource_id), str(resource_id))
            except (TypeError, ValueError):
                return str(resource_id)
        return str(resource_id)

    _rebuild_grants(conn, sa.String(36), to_text)


def downgrade() -> None:
    conn = op.get_bind()
    mapping = _knowledge_map(conn)
    back = {uuid: old for old, uuid in mapping.items()}
    _rewrite_model_knowledge(conn, mapping, reverse=True)

    def to_int(resource_type, resource_id):
        if resource_type == "knowledge":
            return back.get(str(resource_id), 0)
        try:
            return int(resource_id)
        except (TypeError, ValueError):
            return 0

    _rebuild_grants(conn, sa.Integer, to_int)
