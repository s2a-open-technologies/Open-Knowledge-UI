"""MCP-Server (eigener Bereich je Nutzer, freigebbar) und ihre Schalter

Revision ID: 0048
Revises: 0047
Create Date: 2026-12-16

Tabellen ``mcp_servers`` und ``mcp_credentials``; Einstellungen MCP_ENABLED (Standard aus),
MCP_TIMEOUT_S und MCP_MAX_RESULT_CHARS.

Idempotent (siehe Migration 0008).
"""

import sqlalchemy as sa

from alembic import op

revision = "0048"
down_revision = "0047"
branch_labels = None
depends_on = None

SETTINGS = [
    ("MCP_ENABLED", "false", "MCP-Server im Chat anbieten (eigener Bereich, Freigabe wie bei Skills)"),
    ("MCP_TIMEOUT_S", "30", "Zeitlimit eines MCP-Aufrufs in Sekunden"),
    (
        "MCP_MAX_RESULT_CHARS",
        "20000",
        "Maximale Laenge einer MCP-Antwort in Zeichen, die das Modell sieht",
    ),
]


def upgrade() -> None:
    bind = op.get_bind()
    tables = sa.inspect(bind).get_table_names()
    if "mcp_servers" not in tables:
        op.create_table(
            "mcp_servers",
            sa.Column("id", sa.Integer, primary_key=True),
            sa.Column(
                "owner_id",
                sa.Integer,
                sa.ForeignKey("users.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("name", sa.String(40), nullable=False),
            sa.Column("description", sa.String(300), nullable=False, server_default=""),
            sa.Column("url", sa.String(500), nullable=False, server_default=""),
            sa.Column("transport", sa.String(10), nullable=False, server_default="http"),
            sa.Column("command", sa.String(10), nullable=False, server_default=""),
            sa.Column("args", sa.Text, nullable=False, server_default="[]"),
            sa.Column("token_env", sa.String(100), nullable=False, server_default=""),
            sa.Column("auth_mode", sa.String(10), nullable=False, server_default="per_user"),
            sa.Column("owner_token", sa.Text, nullable=True),
            sa.Column("disabled_tools", sa.Text, nullable=False, server_default="[]"),
            sa.Column("is_public", sa.Boolean, nullable=False, server_default=sa.false()),
            sa.Column("last_error", sa.String(300), nullable=True),
            sa.Column("created_at", sa.DateTime),
            sa.Column("updated_at", sa.DateTime),
            sa.UniqueConstraint("owner_id", "name", name="uq_mcp_owner_name"),
        )
        op.create_index("ix_mcp_servers_owner_id", "mcp_servers", ["owner_id"])
    if "mcp_credentials" not in tables:
        op.create_table(
            "mcp_credentials",
            sa.Column("id", sa.Integer, primary_key=True),
            sa.Column(
                "server_id",
                sa.Integer,
                sa.ForeignKey("mcp_servers.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "user_id",
                sa.Integer,
                sa.ForeignKey("users.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("token", sa.Text, nullable=False),
            sa.UniqueConstraint("server_id", "user_id", name="uq_mcp_cred"),
        )
        op.create_index("ix_mcp_credentials_server_id", "mcp_credentials", ["server_id"])
        op.create_index("ix_mcp_credentials_user_id", "mcp_credentials", ["user_id"])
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
    tables = sa.inspect(bind).get_table_names()
    for table in ("mcp_credentials", "mcp_servers"):
        if table in tables:
            op.drop_table(table)
    for key, _value, _description in SETTINGS:
        bind.execute(sa.text("DELETE FROM settings WHERE key = :key"), {"key": key})
