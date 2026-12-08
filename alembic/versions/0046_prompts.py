"""Gespeicherte Prompts (Textvorlagen fuer den Chat) und ihr Schalter

Revision ID: 0046
Revises: 0045
Create Date: 2026-12-08

Tabelle ``prompts`` und die Einstellung PROMPTS_ENABLED (Administration > Tools).

Idempotent (siehe Migration 0008).
"""

import sqlalchemy as sa

from alembic import op

revision = "0046"
down_revision = "0045"
branch_labels = None
depends_on = None

SETTINGS = [
    (
        "PROMPTS_ENABLED",
        "true",
        "Gespeicherte Prompts im Chat anbieten (Eingabe mit /)",
    ),
]


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "prompts" not in inspector.get_table_names():
        op.create_table(
            "prompts",
            sa.Column("id", sa.Integer, primary_key=True),
            sa.Column(
                "owner_id",
                sa.Integer,
                sa.ForeignKey("users.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("name", sa.String(60), nullable=False),
            sa.Column("description", sa.String(300), nullable=False, server_default=""),
            sa.Column("body", sa.Text, nullable=False),
            sa.Column("is_public", sa.Boolean, nullable=False, server_default=sa.false()),
            sa.Column("created_at", sa.DateTime),
            sa.Column("updated_at", sa.DateTime),
            sa.UniqueConstraint("owner_id", "name", name="uq_prompt_owner_name"),
        )
        op.create_index("ix_prompts_owner_id", "prompts", ["owner_id"])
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
    if "prompts" in sa.inspect(bind).get_table_names():
        op.drop_table("prompts")
    for key, _value, _description in SETTINGS:
        bind.execute(sa.text("DELETE FROM settings WHERE key = :key"), {"key": key})
