"""manual intake, workflow runs and permission

Revision ID: 0006
Revises: 0005
"""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

ROLES = ("incident_manager", "it_engineer")
PERMISSION = "workflow.use"


def _text(name: str, value: str):
    return sa.bindparam(name, value, type_=sa.String())


def _fk(table: str, column: str, target: str):
    return sa.ForeignKeyConstraint([column], [f"{target}.id"], name=op.f(f"fk_{table}_{column}_{target}"))


def upgrade() -> None:
    op.create_table(
        "intake_incidents",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("service_id", sa.Integer(), nullable=True),
        sa.Column("team_id", sa.Integer(), nullable=True),
        sa.Column("impact", sa.String(6), nullable=True),
        sa.Column("urgency", sa.String(6), nullable=True),
        sa.Column("redactions", sa.Integer(), nullable=False),
        _fk("intake_incidents", "created_by", "users"),
        _fk("intake_incidents", "service_id", "services"),
        _fk("intake_incidents", "team_id", "teams"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_intake_incidents")),
    )
    op.create_index(op.f("ix_intake_incidents_created_by"), "intake_incidents", ["created_by"])
    op.create_index(op.f("ix_intake_incidents_team_id"), "intake_incidents", ["team_id"])
    op.create_table(
        "workflow_runs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("intake_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.String(30), nullable=False),
        sa.Column("state", sa.Text(), nullable=False),
        sa.Column("trace", sa.Text(), nullable=False),
        sa.Column("request_id", sa.String(128), nullable=True),
        sa.Column("correlation_id", sa.String(128), nullable=True),
        _fk("workflow_runs", "intake_id", "intake_incidents"),
        _fk("workflow_runs", "user_id", "users"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_workflow_runs")),
    )
    op.create_index(op.f("ix_workflow_runs_intake_id"), "workflow_runs", ["intake_id"])
    permissions = sa.table("permissions", sa.column("key", sa.String), sa.column("description", sa.String))
    op.bulk_insert(permissions, [{"key": PERMISSION, "description": "Report incidents and run investigations"}])
    for role in ROLES:
        op.execute(sa.text(
            "INSERT INTO role_permissions (role_id, permission_id) "
            "SELECT r.id, p.id FROM roles r, permissions p WHERE r.key = :role AND p.key = :permission"
        ).bindparams(_text("role", role), _text("permission", PERMISSION)))


def downgrade() -> None:
    op.execute(sa.text(
        "DELETE FROM role_permissions WHERE permission_id IN (SELECT id FROM permissions WHERE key = :key)"
    ).bindparams(_text("key", PERMISSION)))
    op.execute(sa.text("DELETE FROM permissions WHERE key = :key").bindparams(_text("key", PERMISSION)))
    op.drop_table("workflow_runs")
    op.drop_table("intake_incidents")
