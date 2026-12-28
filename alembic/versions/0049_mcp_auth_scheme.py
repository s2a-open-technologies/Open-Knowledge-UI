"""MCP-Server: Verfahren der Anmeldung (Token oder Benutzername und Passwort)

Revision ID: 0049
Revises: 0048
Create Date: 2026-12-28

Idempotent (siehe Migration 0008).
"""

import sqlalchemy as sa

from alembic import op

revision = "0049"
down_revision = "0048"
branch_labels = None
depends_on = None


def _has_column() -> bool:
    return any(c["name"] == "auth_scheme" for c in sa.inspect(op.get_bind()).get_columns("mcp_servers"))


def upgrade() -> None:
    if not _has_column():
        op.add_column("mcp_servers", sa.Column("auth_scheme", sa.String(10), nullable=False, server_default="bearer"))


def downgrade() -> None:
    if _has_column():
        op.drop_column("mcp_servers", "auth_scheme")
