"""Add reservasi.tdc_training_catalog table for official TDC training catalog.

Revision ID: 0009_tdc_training_catalog
Revises: 0008_eksternal_source_memory
Create Date: 2026-12-22
"""

from alembic import op
import sqlalchemy as sa

revision = "0009_tdc_training_catalog"
down_revision = "0008_eksternal_source_memory"
branch_labels = None
depends_on = None


def _table_names(inspector, schema):
    try:
        return set(inspector.get_table_names(schema=schema))
    except Exception:
        return set()


def _idx_names(inspector, table_name, schema):
    try:
        return {i["name"] for i in inspector.get_indexes(table_name, schema=schema) if i.get("name")}
    except Exception:
        return set()


def upgrade() -> None:
    bind = op.get_bind()
    is_pg = bind.dialect.name == "postgresql"
    rs = "reservasi" if is_pg else None
    inspector = sa.inspect(bind)
    existing_tables = _table_names(inspector, rs)

    if "tdc_training_catalog" not in existing_tables:
        op.create_table(
            "tdc_training_catalog",
            sa.Column("catalog_id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("kategori", sa.String(length=80), nullable=False),
            sa.Column("kategori_fokus", sa.String(length=255), nullable=True),
            sa.Column("kategori_durasi_ringkas", sa.String(length=60), nullable=True),
            sa.Column("kategori_deskripsi", sa.Text(), nullable=True),
            sa.Column("nama_pelatihan", sa.String(length=255), nullable=False),
            sa.Column("durasi", sa.String(length=60), nullable=False),
            sa.Column("durasi_hari", sa.Integer(), nullable=True),
            sa.Column("materi", sa.Text(), nullable=True),
            sa.Column("catatan", sa.Text(), nullable=True),
            sa.Column("urutan", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("is_active", sa.SmallInteger(), nullable=False, server_default="1"),
            sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=True),
            sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=True),
            schema=rs,
        )

    inspector = sa.inspect(bind)
    existing_idx = _idx_names(inspector, "tdc_training_catalog", rs)
    if "ix_tdc_training_catalog_kategori" not in existing_idx:
        op.create_index(
            "ix_tdc_training_catalog_kategori",
            "tdc_training_catalog",
            ["kategori"],
            schema=rs,
        )
    if "ix_tdc_training_catalog_nama_pelatihan" not in existing_idx:
        op.create_index(
            "ix_tdc_training_catalog_nama_pelatihan",
            "tdc_training_catalog",
            ["nama_pelatihan"],
            schema=rs,
        )
    if "ix_tdc_training_catalog_kategori_active" not in existing_idx:
        op.create_index(
            "ix_tdc_training_catalog_kategori_active",
            "tdc_training_catalog",
            ["kategori", "is_active"],
            schema=rs,
        )


def downgrade() -> None:
    bind = op.get_bind()
    is_pg = bind.dialect.name == "postgresql"
    rs = "reservasi" if is_pg else None
    inspector = sa.inspect(bind)
    existing_tables = _table_names(inspector, rs)
    if "tdc_training_catalog" not in existing_tables:
        return

    existing_idx = _idx_names(inspector, "tdc_training_catalog", rs)
    for idx_name in (
        "ix_tdc_training_catalog_kategori_active",
        "ix_tdc_training_catalog_nama_pelatihan",
        "ix_tdc_training_catalog_kategori",
    ):
        if idx_name in existing_idx:
            op.drop_index(idx_name, table_name="tdc_training_catalog", schema=rs)

    op.drop_table("tdc_training_catalog", schema=rs)
