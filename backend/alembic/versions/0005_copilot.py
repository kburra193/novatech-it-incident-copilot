"""copilot history and permission

Revision ID: 0005
Revises: 0004
"""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

ROLES = ("incident_manager", "it_engineer")


def _text(name: str, value: str):
    return sa.bindparam(name, value, type_=sa.String())


def upgrade() -> None:
    op.create_table(
        "copilot_runs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("incident_number", sa.String(16), nullable=True),
        sa.Column("mode", sa.String(10), nullable=False),
        sa.Column("status", sa.String(30), nullable=False),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("response", sa.Text(), nullable=False),
        sa.Column("request_id", sa.String(128), nullable=True),
        sa.Column("correlation_id", sa.String(128), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_copilot_runs_user_id_users")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_copilot_runs")),
    )
    op.create_index(op.f("ix_copilot_runs_user_id"), "copilot_runs", ["user_id"])
    permissions = sa.table("permissions", sa.column("key", sa.String), sa.column("description", sa.String))
    op.bulk_insert(permissions, [{"key": "copilot.use", "description": "Use the AI troubleshooting copilot"}])
    for role in ROLES:
        op.execute(sa.text(
            "INSERT INTO role_permissions (role_id, permission_id) "
            "SELECT r.id, p.id FROM roles r, permissions p WHERE r.key = :role AND p.key = :permission"
        ).bindparams(_text("role", role), _text("permission", "copilot.use")))


def downgrade() -> None:
    op.execute(sa.text(
        "DELETE FROM role_permissions WHERE permission_id IN (SELECT id FROM permissions WHERE key = :key)"
    ).bindparams(_text("key", "copilot.use")))
    op.execute(sa.text("DELETE FROM permissions WHERE key = :key").bindparams(_text("key", "copilot.use")))
    op.drop_index(op.f("ix_copilot_runs_user_id"), table_name="copilot_runs")
    op.drop_table("copilot_runs")
