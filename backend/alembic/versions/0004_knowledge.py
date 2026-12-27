"""knowledge base and retrieval index

Revision ID: 0004
Revises: 0003
"""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

PERMISSIONS = {
    "knowledge.read": ("Search and read the knowledge base",
                       ("incident_manager", "it_engineer", "viewer")),
    "knowledge.read_restricted": ("Read restricted documents of permitted teams",
                                  ("incident_manager", "it_engineer")),
}


def _text(name: str, value: str):
    return sa.bindparam(name, value, type_=sa.String())


def upgrade() -> None:
    op.create_table(
        "knowledge_documents",
        sa.Column("key", sa.String(30), nullable=False),
        sa.Column("document_id", sa.String(16), nullable=False),
        sa.Column("version", sa.String(10), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("category", sa.String(60), nullable=False),
        sa.Column("service", sa.String(80), nullable=False),
        sa.Column("team", sa.String(60), nullable=False),
        sa.Column("access", sa.String(10), nullable=False),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("effective_date", sa.Date(), nullable=False),
        sa.Column("last_reviewed", sa.Date(), nullable=False),
        sa.Column("source", sa.String(120), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.CheckConstraint("access IN ('internal', 'team', 'restricted')", name=op.f("ck_knowledge_documents_access")),
        sa.CheckConstraint("status IN ('current', 'superseded')", name=op.f("ck_knowledge_documents_status")),
        sa.PrimaryKeyConstraint("key", name=op.f("pk_knowledge_documents")),
        sa.UniqueConstraint("document_id", "version", name=op.f("uq_knowledge_documents_document_id_version")),
    )
    op.create_table(
        "knowledge_chunks",
        sa.Column("document_key", sa.String(30), nullable=False),
        sa.Column("ordinal", sa.Integer(), nullable=False),
        sa.Column("heading", sa.String(120), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("text_sha256", sa.String(64), nullable=False),
        sa.ForeignKeyConstraint(
            ["document_key"], ["knowledge_documents.key"], ondelete="CASCADE",
            name=op.f("fk_knowledge_chunks_document_key_knowledge_documents"),
        ),
        sa.PrimaryKeyConstraint("document_key", "ordinal", name=op.f("pk_knowledge_chunks")),
    )
    op.create_table(
        "text_embeddings",
        sa.Column("model_version", sa.String(20), nullable=False),
        sa.Column("text_sha256", sa.String(64), nullable=False),
        sa.Column("vector", sa.LargeBinary(), nullable=False),
        sa.PrimaryKeyConstraint("model_version", "text_sha256", name=op.f("pk_text_embeddings")),
    )
    op.create_table(
        "knowledge_index",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("index_version", sa.String(20), nullable=False),
        sa.Column("embed_model", sa.String(60), nullable=False),
        sa.Column("model_version", sa.String(20), nullable=True),
        sa.Column("dimension", sa.Integer(), nullable=True),
        sa.Column("documents", sa.Integer(), nullable=False),
        sa.Column("chunks", sa.Integer(), nullable=False),
        sa.Column("built_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_knowledge_index")),
    )
    permissions = sa.table("permissions", sa.column("key", sa.String), sa.column("description", sa.String))
    for key, (description, roles) in PERMISSIONS.items():
        op.bulk_insert(permissions, [{"key": key, "description": description}])
        for role in roles:
            op.execute(sa.text(
                "INSERT INTO role_permissions (role_id, permission_id) "
                "SELECT r.id, p.id FROM roles r, permissions p WHERE r.key = :role AND p.key = :permission"
            ).bindparams(_text("role", role), _text("permission", key)))


def downgrade() -> None:
    for key in PERMISSIONS:
        op.execute(sa.text(
            "DELETE FROM role_permissions WHERE permission_id IN (SELECT id FROM permissions WHERE key = :key)"
        ).bindparams(_text("key", key)))
        op.execute(sa.text("DELETE FROM permissions WHERE key = :key").bindparams(_text("key", key)))
    for table in ("knowledge_index", "text_embeddings", "knowledge_chunks", "knowledge_documents"):
        op.drop_table(table)
