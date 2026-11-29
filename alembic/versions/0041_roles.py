"""Rollen und Rechte: roles, role_permissions, group_roles; users.role auf 60 Zeichen

Revision ID: 0041
Revises: 0040

Legt die eingebauten Rollen user, editor und admin an (users.role bleibt der Rollenname).
Idempotent und Postgres-sicher.
"""

import sqlalchemy as sa

from alembic import op

revision = "0041"
down_revision = "0040"
branch_labels = None
depends_on = None

BUILTIN = {
    "user": ("Chatten und eigenes Knowledge anlegen", ["knowledge.create"]),
    "editor": (
        "Zusätzlich Knowledge freigeben und das der eigenen Gruppen bearbeiten",
        ["knowledge.create", "knowledge.share", "knowledge.group_write"],
    ),
    "admin": ("Alle Rechte", ["*"]),
}


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    tables = set(insp.get_table_names())
    if "roles" not in tables:
        op.create_table(
            "roles",
            sa.Column("id", sa.Integer, primary_key=True),
            sa.Column("name", sa.String(60), nullable=False, unique=True),
            sa.Column("description", sa.Text),
            sa.Column("builtin", sa.Boolean, nullable=False, server_default=sa.false()),
        )
    if "role_permissions" not in tables:
        op.create_table(
            "role_permissions",
            sa.Column(
                "role_id",
                sa.Integer,
                sa.ForeignKey("roles.id", ondelete="CASCADE"),
                primary_key=True,
            ),
            sa.Column("permission", sa.String(60), primary_key=True),
        )
    if "group_roles" not in tables:
        op.create_table(
            "group_roles",
            sa.Column(
                "group_id",
                sa.Integer,
                sa.ForeignKey("groups.id", ondelete="CASCADE"),
                primary_key=True,
            ),
            sa.Column(
                "role_id",
                sa.Integer,
                sa.ForeignKey("roles.id", ondelete="CASCADE"),
                primary_key=True,
            ),
        )
    users_role = next(c for c in insp.get_columns("users") if c["name"] == "role")
    if (getattr(users_role["type"], "length", 0) or 0) < 60:
        with op.batch_alter_table("users") as batch_op:
            batch_op.alter_column(
                "role", existing_type=sa.String(20), type_=sa.String(60), existing_nullable=False
            )
    for name, (description, permissions) in BUILTIN.items():
        bind.execute(
            sa.text(
                "INSERT INTO roles (name, description, builtin) VALUES (:n, :d, :b) "
                "ON CONFLICT (name) DO NOTHING"
            ),
            {"n": name, "d": description, "b": True},
        )
        role_id = bind.execute(
            sa.text("SELECT id FROM roles WHERE name = :n"), {"n": name}
        ).scalar()
        for permission in permissions:
            bind.execute(
                sa.text(
                    "INSERT INTO role_permissions (role_id, permission) VALUES (:r, :p) "
                    "ON CONFLICT (role_id, permission) DO NOTHING"
                ),
                {"r": role_id, "p": permission},
            )


def downgrade() -> None:
    insp = sa.inspect(op.get_bind())
    tables = set(insp.get_table_names())
    for table in ("group_roles", "role_permissions", "roles"):
        if table in tables:
            op.drop_table(table)
