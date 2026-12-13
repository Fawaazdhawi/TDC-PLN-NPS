"""Safety memory & soft-delete columns on sertifikat_eksternal.

Revision ID: 0008_eksternal_source_memory
Revises: 0007_lampiran_kegiatan
Create Date: 2026-12-13
"""

from alembic import op
import sqlalchemy as sa

revision = "0008_eksternal_source_memory"
down_revision = "0007_lampiran_kegiatan"
branch_labels = None
depends_on = None


def _col_names(inspector, table: str) -> set:
    try:
        return {c["name"] for c in inspector.get_columns(table)}
    except Exception:
        return set()


def _idx_names(inspector, table: str) -> set:
    try:
        return {i["name"] for i in inspector.get_indexes(table) if i.get("name")}
    except Exception:
        return set()


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "sertifikat_eksternal" not in inspector.get_table_names():
        return

    existing_cols = _col_names(inspector, "sertifikat_eksternal")
    with op.batch_alter_table("sertifikat_eksternal") as batch_op:
        if "source_origin" not in existing_cols:
            batch_op.add_column(sa.Column("source_origin", sa.String(length=40), nullable=True))
        if "source_meta_json" not in existing_cols:
            batch_op.add_column(sa.Column("source_meta_json", sa.Text(), nullable=True))
        if "deleted_at" not in existing_cols:
            batch_op.add_column(sa.Column("deleted_at", sa.DateTime(), nullable=True))

    inspector = sa.inspect(bind)
    existing_idx = _idx_names(inspector, "sertifikat_eksternal")
    if "ix_sertifikat_eksternal_source_origin" not in existing_idx:
        op.create_index(
            "ix_sertifikat_eksternal_source_origin",
            "sertifikat_eksternal",
            ["source_origin"],
        )
    if "ix_sertifikat_eksternal_deleted_at" not in existing_idx:
        op.create_index(
            "ix_sertifikat_eksternal_deleted_at",
            "sertifikat_eksternal",
            ["deleted_at"],
        )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "sertifikat_eksternal" not in inspector.get_table_names():
        return

    existing_idx = _idx_names(inspector, "sertifikat_eksternal")
    if "ix_sertifikat_eksternal_deleted_at" in existing_idx:
        op.drop_index("ix_sertifikat_eksternal_deleted_at", table_name="sertifikat_eksternal")
    if "ix_sertifikat_eksternal_source_origin" in existing_idx:
        op.drop_index("ix_sertifikat_eksternal_source_origin", table_name="sertifikat_eksternal")

    existing_cols = _col_names(inspector, "sertifikat_eksternal")
    drop_cols = [c for c in ("deleted_at", "source_meta_json", "source_origin") if c in existing_cols]
    if drop_cols:
        with op.batch_alter_table("sertifikat_eksternal") as batch_op:
            for col_name in drop_cols:
                batch_op.drop_column(col_name)
