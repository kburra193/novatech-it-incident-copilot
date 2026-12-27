"""incident classification

Revision ID: 0003
Revises: 0002
"""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

PERMISSION = ("classification.use", "Run incident classification and view model evaluation")
ROLES = ("incident_manager", "it_engineer")


def _text(name: str, value: str):
    """Typed, so that the statement can also be rendered as SQL offline."""
    return sa.bindparam(name, value, type_=sa.String())


def upgrade() -> None:
    op.create_table(
        "classification_records",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("incident_number", sa.String(length=16), nullable=True),
        sa.Column("input_chars", sa.Integer(), nullable=False),
        sa.Column("impact", sa.String(length=6), nullable=True),
        sa.Column("urgency", sa.String(length=6), nullable=True),
        sa.Column("priority", sa.String(length=2), nullable=True),
        sa.Column("needs_review", sa.Boolean(), nullable=False),
        sa.Column("results", sa.Text(), nullable=False),
        sa.Column("request_id", sa.String(length=128), nullable=True),
        sa.Column("correlation_id", sa.String(length=128), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_classification_records_user_id_users")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_classification_records")),
    )
    op.create_index("ix_classification_records_user_id", "classification_records", ["user_id"])

    permissions = sa.table("permissions", sa.column("key", sa.String), sa.column("description", sa.String))
    op.bulk_insert(permissions, [{"key": PERMISSION[0], "description": PERMISSION[1]}])
    for role in ROLES:
        op.execute(
            sa.text(
                "INSERT INTO role_permissions (role_id, permission_id) "
                "SELECT r.id, p.id FROM roles r, permissions p WHERE r.key = :role AND p.key = :permission"
            ).bindparams(_text("role", role), _text("permission", PERMISSION[0]))
        )


def downgrade() -> None:
    op.execute(sa.text(
        "DELETE FROM role_permissions WHERE permission_id IN (SELECT id FROM permissions WHERE key = :key)"
    ).bindparams(_text("key", PERMISSION[0])))
    op.execute(sa.text("DELETE FROM permissions WHERE key = :key").bindparams(_text("key", PERMISSION[0])))
    op.drop_index("ix_classification_records_user_id", table_name="classification_records")
    op.drop_table("classification_records")
