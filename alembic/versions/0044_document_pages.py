"""Seitenbilder eingelesener Dokumente (verschluesselt) fuer die Vorschau

Revision ID: 0044
Revises: 0043

``document_pages``: je Seite ein Bild (mit dem Schluessel des Knowledge verschluesselt). Das Original
wird nach dem Einlesen weiterhin verworfen. Idempotent und SQLite-/Postgres-tauglich.
"""

import sqlalchemy as sa

from alembic import op

revision = "0044"
down_revision = "0043"
branch_labels = None
depends_on = None


def upgrade() -> None:
    insp = sa.inspect(op.get_bind())
    if "document_pages" in insp.get_table_names():
        return
    op.create_table(
        "document_pages",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("knowledge_id", sa.Integer, sa.ForeignKey("knowledge.id"), nullable=False),
        sa.Column("document_id", sa.String(100), nullable=False),
        sa.Column("page_no", sa.Integer, nullable=False),
        sa.Column("mime", sa.String(40), nullable=False),
        sa.Column("width", sa.Integer, nullable=False),
        sa.Column("height", sa.Integer, nullable=False),
        sa.Column("data", sa.LargeBinary, nullable=False),
        sa.UniqueConstraint("document_id", "page_no", name="uq_document_pages"),
    )
    op.create_index("ix_document_pages_knowledge_id", "document_pages", ["knowledge_id"])
    op.create_index("ix_document_pages_document_id", "document_pages", ["document_id"])


def downgrade() -> None:
    insp = sa.inspect(op.get_bind())
    if "document_pages" in insp.get_table_names():
        op.drop_table("document_pages")
