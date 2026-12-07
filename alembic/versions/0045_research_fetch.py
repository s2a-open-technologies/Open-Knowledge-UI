"""DeepResearch: Adresse und Limits des Abruf-Workers, Herkunft von Webseiten

Revision ID: 0045
Revises: 0044
Create Date: 2026-12-07

FETCH_WORKER_URL, FETCH_TIMEOUT_S, FETCH_MAX_PAGES, FETCH_MAX_CHARS und die Spalte
``user_documents.source_meta`` (JSON mit url, title, fetched_at ... einer abgerufenen Webseite).

Idempotent (siehe Migration 0008).
"""

import sqlalchemy as sa

from alembic import op

revision = "0045"
down_revision = "0044"
branch_labels = None
depends_on = None

SETTINGS = [
    (
        "FETCH_WORKER_URL",
        "http://tool-worker-fetch:8090",
        "Adresse des Abruf-Workers (holt Webseiten fuer DeepResearch)",
    ),
    ("FETCH_TIMEOUT_S", "15", "Zeitlimit beim Abruf einer Webseite in Sekunden"),
    (
        "FETCH_MAX_PAGES",
        "15",
        "Hoechstens so viele Seiten uebernimmt DeepResearch in einer Recherche",
    ),
    (
        "FETCH_MAX_CHARS",
        "200000",
        "Hoechstens so viele Zeichen je Webseite werden uebernommen",
    ),
]


def upgrade() -> None:
    bind = op.get_bind()
    columns = {c["name"] for c in sa.inspect(bind).get_columns("user_documents")}
    if "source_meta" not in columns:
        op.add_column("user_documents", sa.Column("source_meta", sa.Text, nullable=True))
    for key, value, description in SETTINGS:
        bind.execute(
            sa.text(
                "INSERT INTO settings (key, value, default_value, category, is_sensitive, description) "
                "VALUES (:key, :value, :value, 'tools', :sensitive, :description) "
                "ON CONFLICT (key) DO NOTHING"
            ),
            {"key": key, "value": value, "sensitive": False, "description": description},
        )


def downgrade() -> None:
    bind = op.get_bind()
    columns = {c["name"] for c in sa.inspect(bind).get_columns("user_documents")}
    if "source_meta" in columns:
        with op.batch_alter_table("user_documents") as batch:
            batch.drop_column("source_meta")
    for key, _value, _description in SETTINGS:
        bind.execute(sa.text("DELETE FROM settings WHERE key = :key"), {"key": key})
