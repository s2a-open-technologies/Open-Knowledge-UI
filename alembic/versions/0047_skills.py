"""Skills (Arbeitsanleitungen mit Dateien und Skripten) und ihre Schalter

Revision ID: 0047
Revises: 0046
Create Date: 2026-12-08

Tabellen ``skills`` und ``skill_files``; Einstellungen SKILLS_ENABLED (Standard an) und
SKILL_SCRIPTS_ENABLED (Standard aus, weil Skripte im Worker laufen).

Idempotent (siehe Migration 0008).
"""

import sqlalchemy as sa

from alembic import op

revision = "0047"
down_revision = "0046"
branch_labels = None
depends_on = None

SETTINGS = [
    ("SKILLS_ENABLED", "true", "Skills im Chat anbieten (Auswahl mit /)"),
    (
        "SKILL_SCRIPTS_ENABLED",
        "false",
        "Skripte in Skills ausfuehren (laufen im Pandas-Worker ohne Netz)",
    ),
]


def upgrade() -> None:
    bind = op.get_bind()
    tables = sa.inspect(bind).get_table_names()
    if "skills" not in tables:
        op.create_table(
            "skills",
            sa.Column("id", sa.Integer, primary_key=True),
            sa.Column(
                "owner_id",
                sa.Integer,
                sa.ForeignKey("users.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("name", sa.String(60), nullable=False),
            sa.Column("description", sa.String(300), nullable=False, server_default=""),
            sa.Column("instructions", sa.Text, nullable=False),
            sa.Column("is_public", sa.Boolean, nullable=False, server_default=sa.false()),
            sa.Column("version", sa.Integer, nullable=False, server_default="1"),
            sa.Column("source_session", sa.String(36), nullable=True),
            sa.Column("created_at", sa.DateTime),
            sa.Column("updated_at", sa.DateTime),
            sa.UniqueConstraint("owner_id", "name", name="uq_skill_owner_name"),
        )
        op.create_index("ix_skills_owner_id", "skills", ["owner_id"])
        op.create_index("ix_skills_source_session", "skills", ["source_session"])
    if "skill_files" not in tables:
        op.create_table(
            "skill_files",
            sa.Column("id", sa.Integer, primary_key=True),
            sa.Column(
                "skill_id",
                sa.Integer,
                sa.ForeignKey("skills.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("path", sa.String(200), nullable=False),
            sa.Column("kind", sa.String(10), nullable=False, server_default="doc"),
            sa.Column("content", sa.Text, nullable=False, server_default=""),
            sa.Column("size", sa.Integer, nullable=False, server_default="0"),
            sa.UniqueConstraint("skill_id", "path", name="uq_skill_file_path"),
        )
        op.create_index("ix_skill_files_skill_id", "skill_files", ["skill_id"])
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
    for table in ("skill_files", "skills"):
        if table in tables:
            op.drop_table(table)
    for key, _value, _description in SETTINGS:
        bind.execute(sa.text("DELETE FROM settings WHERE key = :key"), {"key": key})
