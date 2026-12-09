"""Permintaan Registrasi Akun Baru (Menunggu Persetujuan Admin).

Revision ID: 0006_account_requests
Revises: 0005_wave11_presensi_sertifikat
Create Date: 2026-12-07
"""

from alembic import op
import sqlalchemy as sa

revision = "0006_account_requests"
down_revision = "0005_wave11_presensi_sertifikat"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "account_requests" in inspector.get_table_names():
        return

    op.create_table(
        "account_requests",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("nid", sa.String(length=30), nullable=False),
        sa.Column("fullname", sa.String(length=120), nullable=False),
        sa.Column("email", sa.String(length=150), nullable=False),
        sa.Column("unit_kerja", sa.String(length=120), nullable=True),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("requested_role", sa.String(length=20), nullable=False, server_default="viewer"),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="pending"),
        sa.Column("catatan_admin", sa.Text(), nullable=True),
        sa.Column("reviewed_by", sa.String(length=50), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_account_requests_nid", "account_requests", ["nid"])
    op.create_index("ix_account_requests_email", "account_requests", ["email"])
    op.create_index("ix_account_requests_status", "account_requests", ["status"])


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "account_requests" not in inspector.get_table_names():
        return

    op.drop_index("ix_account_requests_status", table_name="account_requests")
    op.drop_index("ix_account_requests_email", table_name="account_requests")
    op.drop_index("ix_account_requests_nid", table_name="account_requests")
    op.drop_table("account_requests")
