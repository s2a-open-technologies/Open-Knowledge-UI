"""Chatarchiv: sessions.archived_at und Einstellung CHAT_ARCHIVE_DAYS

Revision ID: 0039
Revises: 0038

Idempotent und Postgres-sicher.
"""

import sqlalchemy as sa

from alembic import op

revision = "0039"
down_revision = "0038"
branch_labels = None
depends_on = None

DESCRIPTION = "Chats nach so vielen Tagen ohne Nutzung automatisch archivieren (0 = nie)"


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if "archived_at" not in {c["name"] for c in insp.get_columns("sessions")}:
        with op.batch_alter_table("sessions") as batch_op:
            batch_op.add_column(sa.Column("archived_at", sa.DateTime, nullable=True))
    if "ix_sessions_archived_at" not in {i["name"] for i in insp.get_indexes("sessions")}:
        op.create_index("ix_sessions_archived_at", "sessions", ["archived_at"])
    bind.execute(
        sa.text(
            "INSERT INTO settings (key, value, default_value, category, is_sensitive, description) "
            "VALUES ('CHAT_ARCHIVE_DAYS', '0', '0', 'privacy', :sensitive, :description) "
            "ON CONFLICT (key) DO NOTHING"
        ),
        {"sensitive": False, "description": DESCRIPTION},
    )


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(sa.text("DELETE FROM settings WHERE key = 'CHAT_ARCHIVE_DAYS'"))
    insp = sa.inspect(bind)
    if "ix_sessions_archived_at" in {i["name"] for i in insp.get_indexes("sessions")}:
        op.drop_index("ix_sessions_archived_at", table_name="sessions")
    if "archived_at" in {c["name"] for c in insp.get_columns("sessions")}:
        with op.batch_alter_table("sessions") as batch_op:
            batch_op.drop_column("archived_at")
