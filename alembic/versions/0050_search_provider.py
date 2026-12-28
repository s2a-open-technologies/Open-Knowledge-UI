"""Websuche: waehlbarer Anbieter (SearXNG, Brave, Tavily)

Revision ID: 0050
Revises: 0049
Create Date: 2026-12-28

Idempotent (siehe Migration 0008).
"""

import sqlalchemy as sa

from alembic import op

revision = "0050"
down_revision = "0049"
branch_labels = None
depends_on = None

SETTINGS = [
    ("SEARCH_PROVIDER", "searxng", False, "Anbieter der Websuche: searxng, brave oder tavily"),
    ("SEARCH_BRAVE_API_KEY", "", True, "API-Key der Brave Search API"),
    ("SEARCH_TAVILY_API_KEY", "", True, "API-Key von Tavily"),
]


def upgrade() -> None:
    bind = op.get_bind()
    for key, value, sensitive, description in SETTINGS:
        bind.execute(
            sa.text(
                "INSERT INTO settings (key, value, default_value, category, is_sensitive, description) "
                "VALUES (:key, :value, :value, 'search', :sensitive, :description) "
                "ON CONFLICT (key) DO NOTHING"
            ),
            {"key": key, "value": value, "sensitive": sensitive, "description": description},
        )


def downgrade() -> None:
    bind = op.get_bind()
    for key, *_rest in SETTINGS:
        bind.execute(sa.text("DELETE FROM settings WHERE key = :key"), {"key": key})
