"""Verknuepfte Klone: model_configs.parent_id und overrides

Revision ID: 0042
Revises: 0041

Idempotent und Postgres-sicher. Bestehende Klone bleiben eigenstaendige Kopien (parent_id NULL).
"""

import sqlalchemy as sa

from alembic import op

revision = "0042"
down_revision = "0041"
branch_labels = None
depends_on = None


def upgrade() -> None:
    insp = sa.inspect(op.get_bind())
    columns = {c["name"] for c in insp.get_columns("model_configs")}
    with op.batch_alter_table("model_configs") as batch_op:
        if "parent_id" not in columns:
            batch_op.add_column(sa.Column("parent_id", sa.Integer, nullable=True))
            batch_op.create_foreign_key(
                "fk_model_configs_parent_id",
                "model_configs",
                ["parent_id"],
                ["id"],
                ondelete="SET NULL",
            )
        if "overrides" not in columns:
            batch_op.add_column(sa.Column("overrides", sa.Text, nullable=True))
    if "ix_model_configs_parent_id" not in {i["name"] for i in insp.get_indexes("model_configs")}:
        op.create_index("ix_model_configs_parent_id", "model_configs", ["parent_id"])


def downgrade() -> None:
    insp = sa.inspect(op.get_bind())
    if "ix_model_configs_parent_id" in {i["name"] for i in insp.get_indexes("model_configs")}:
        op.drop_index("ix_model_configs_parent_id", table_name="model_configs")
    columns = {c["name"] for c in insp.get_columns("model_configs")}
    with op.batch_alter_table("model_configs") as batch_op:
        if "parent_id" in columns:
            batch_op.drop_constraint("fk_model_configs_parent_id", type_="foreignkey")
            batch_op.drop_column("parent_id")
        if "overrides" in columns:
            batch_op.drop_column("overrides")
