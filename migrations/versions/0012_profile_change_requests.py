"""Add profile_change_requests table for self-service profile edit approval.

Revision ID: 0012_profile_change_requests
Revises: 0011_ext_kategori_sertifikat
Create Date: 2026-12-30
"""

from alembic import op
import sqlalchemy as sa

revision = "0012_profile_change_requests"
down_revision = "0011_ext_kategori_sertifikat"
branch_labels = None
depends_on = None


def _table_names(inspector):
    try:
        return set(inspector.get_table_names())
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
    if "profile_change_requests" not in _table_names(inspector):
        op.create_table(
            "profile_change_requests",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column(
                "id_user",
                sa.Integer(),
                sa.ForeignKey("users.id_user", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "id_pegawai",
                sa.Integer(),
                sa.ForeignKey("pegawai.id_pegawai", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("current_nid", sa.String(length=30), nullable=False),
            sa.Column("current_nama", sa.String(length=150), nullable=False),
            sa.Column("current_email", sa.String(length=150), nullable=True),
            sa.Column("requested_nid", sa.String(length=30), nullable=True),
            sa.Column("requested_nama", sa.String(length=150), nullable=True),
            sa.Column("requested_email", sa.String(length=150), nullable=True),
            sa.Column("alasan", sa.Text(), nullable=True),
            sa.Column("status", sa.String(length=20), nullable=False, server_default="pending"),
            sa.Column("catatan_admin", sa.Text(), nullable=True),
            sa.Column("reviewed_by", sa.String(length=50), nullable=True),
            sa.Column("reviewed_at", sa.DateTime(), nullable=True),
            sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        )
    inspector = sa.inspect(bind)
    idxs = _idx_names(inspector, "profile_change_requests")
    for idx_name, col_name in (
        ("ix_profile_change_requests_id_user", "id_user"),
        ("ix_profile_change_requests_id_pegawai", "id_pegawai"),
        ("ix_profile_change_requests_status", "status"),
    ):
        if idx_name not in idxs:
            op.create_index(idx_name, "profile_change_requests", [col_name])


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "profile_change_requests" not in _table_names(inspector):
        return
    idxs = _idx_names(inspector, "profile_change_requests")
    for idx_name in (
        "ix_profile_change_requests_status",
        "ix_profile_change_requests_id_pegawai",
        "ix_profile_change_requests_id_user",
    ):
        if idx_name in idxs:
            op.drop_index(idx_name, table_name="profile_change_requests")
    op.drop_table("profile_change_requests")
