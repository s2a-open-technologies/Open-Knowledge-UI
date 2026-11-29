"""Verschachtelte Gruppen: groups.parent_id

Revision ID: 0040
Revises: 0039

Idempotent und Postgres-sicher.
"""

import sqlalchemy as sa

from alembic import op

revision = "0040"
down_revision = "0039"
branch_labels = None
depends_on = None


def upgrade() -> None:
    insp = sa.inspect(op.get_bind())
    if "parent_id" not in {c["name"] for c in insp.get_columns("groups")}:
        with op.batch_alter_table("groups") as batch_op:
            batch_op.add_column(sa.Column("parent_id", sa.Integer, nullable=True))
            batch_op.create_foreign_key(
                "fk_groups_parent_id", "groups", ["parent_id"], ["id"], ondelete="SET NULL"
            )
    if "ix_groups_parent_id" not in {i["name"] for i in insp.get_indexes("groups")}:
        op.create_index("ix_groups_parent_id", "groups", ["parent_id"])


def downgrade() -> None:
    insp = sa.inspect(op.get_bind())
    if "ix_groups_parent_id" in {i["name"] for i in insp.get_indexes("groups")}:
        op.drop_index("ix_groups_parent_id", table_name="groups")
    if "parent_id" in {c["name"] for c in insp.get_columns("groups")}:
        with op.batch_alter_table("groups") as batch_op:
            batch_op.drop_constraint("fk_groups_parent_id", type_="foreignkey")
            batch_op.drop_column("parent_id")
