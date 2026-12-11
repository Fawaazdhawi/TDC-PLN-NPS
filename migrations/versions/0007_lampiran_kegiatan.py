"""Arsip Lampiran Kegiatan per subfolder_ftp.

Revision ID: 0007_lampiran_kegiatan
Revises: 0006_account_requests
Create Date: 2026-12-11
"""

from alembic import op
import sqlalchemy as sa

revision = "0007_lampiran_kegiatan"
down_revision = "0006_account_requests"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "lampiran_kegiatan" in inspector.get_table_names():
        return

    op.create_table(
        "lampiran_kegiatan",
        sa.Column("id_lampiran", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("nama_file_asli", sa.String(length=255), nullable=False),
        sa.Column("kategori_lampiran", sa.String(length=120), nullable=True),
        sa.Column("subfolder_ftp", sa.String(length=150), nullable=False),
        sa.Column("path_ftp_asli", sa.String(length=500), nullable=True),
        sa.Column("tahun", sa.Integer(), nullable=True),
        sa.Column("jumlah_halaman", sa.Integer(), nullable=True),
        sa.Column("keterangan", sa.Text(), nullable=True),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column(
            "id_dokumen",
            sa.Integer(),
            sa.ForeignKey("dokumen.id_dokumen", ondelete="SET NULL", name="fk_lampiran_kegiatan_id_dokumen"),
            nullable=True,
        ),
        sa.Column("deleted_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_lampiran_kegiatan_subfolder_ftp", "lampiran_kegiatan", ["subfolder_ftp"])
    op.create_index("ix_lampiran_kegiatan_tahun", "lampiran_kegiatan", ["tahun"])
    op.create_index("ix_lampiran_kegiatan_sha256", "lampiran_kegiatan", ["sha256"])
    op.create_index("ix_lampiran_kegiatan_id_dokumen", "lampiran_kegiatan", ["id_dokumen"])
    op.create_index("ix_lampiran_kegiatan_deleted_at", "lampiran_kegiatan", ["deleted_at"])
    op.create_index(
        "ix_lampiran_subfolder_deleted",
        "lampiran_kegiatan",
        ["subfolder_ftp", "deleted_at"],
    )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "lampiran_kegiatan" not in inspector.get_table_names():
        return

    existing_idx = {idx["name"] for idx in inspector.get_indexes("lampiran_kegiatan")}
    for idx_name in (
        "ix_lampiran_subfolder_deleted",
        "ix_lampiran_kegiatan_deleted_at",
        "ix_lampiran_kegiatan_id_dokumen",
        "ix_lampiran_kegiatan_sha256",
        "ix_lampiran_kegiatan_tahun",
        "ix_lampiran_kegiatan_subfolder_ftp",
    ):
        if idx_name in existing_idx:
            op.drop_index(idx_name, table_name="lampiran_kegiatan")
    op.drop_table("lampiran_kegiatan")
