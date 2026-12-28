"""Add kategori_sertifikat column to sertifikat_eksternal.

Revision ID: 0011_ext_kategori_sertifikat
Revises: 0010_ellipse_and_viewer_all
Create Date: 2026-12-28
"""

from alembic import op
import sqlalchemy as sa

revision = "0011_ext_kategori_sertifikat"
down_revision = "0010_ellipse_and_viewer_all"
branch_labels = None
depends_on = None


def _col_names(inspector, table_name):
    try:
        return {c["name"] for c in inspector.get_columns(table_name)}
    except Exception:
        return set()


def _idx_names(inspector, table_name):
    try:
        return {i["name"] for i in inspector.get_indexes(table_name) if i.get("name")}
    except Exception:
        return set()


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    cols = _col_names(inspector, "sertifikat_eksternal")
    if "kategori_sertifikat" not in cols:
        with op.batch_alter_table("sertifikat_eksternal") as batch_op:
            batch_op.add_column(
                sa.Column(
                    "kategori_sertifikat",
                    sa.String(length=20),
                    nullable=False,
                    server_default="PELATIHAN",
                )
            )
    inspector = sa.inspect(bind)
    idxs = _idx_names(inspector, "sertifikat_eksternal")
    if "ix_sertifikat_eksternal_kategori_sertifikat" not in idxs:
        op.create_index(
            "ix_sertifikat_eksternal_kategori_sertifikat",
            "sertifikat_eksternal",
            ["kategori_sertifikat"],
        )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    idxs = _idx_names(inspector, "sertifikat_eksternal")
    if "ix_sertifikat_eksternal_kategori_sertifikat" in idxs:
        op.drop_index(
            "ix_sertifikat_eksternal_kategori_sertifikat",
            table_name="sertifikat_eksternal",
        )
    cols = _col_names(inspector, "sertifikat_eksternal")
    if "kategori_sertifikat" in cols:
        with op.batch_alter_table("sertifikat_eksternal") as batch_op:
            batch_op.drop_column("kategori_sertifikat")
