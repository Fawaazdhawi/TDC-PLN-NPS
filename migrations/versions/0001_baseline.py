# ============================================================================
# KATEGORI        : DATABASE MIGRATION - ALEMBIC 0001 BASELINE
# FUNGSI          : Revisi baseline idempoten pembentuk 8 tabel inti Monitoring
#                   Sertifikasi beserta enum PostgreSQL dan tabel arsip lama.
# CARI            : [CARI: migrasi 0001, baseline schema, kode_jabatan, pegawai, sertifikasi]
# TITIK UBAH UTAMA: upgrade, downgrade
# ============================================================================

"""Baseline skema produksi (kondisi setelah Fase 0/1, 16 Okt 2026)

Migrasi ini IDEMPOTEN: setiap tabel hanya dibuat jika belum ada, sehingga aman dijalankan
di Neon produksi yang tabelnya sudah dibuat oleh versi aplikasi sebelumnya (create_all),
maupun di database kosong (test, branch Neon baru, laptop tim).

Revision ID: 0001_baseline
Revises:
Create Date: 2026-10-16
"""
from alembic import op
import sqlalchemy as sa

revision = "0001_baseline"
down_revision = None
branch_labels = None
depends_on = None


def _tables():
    return set(sa.inspect(op.get_bind()).get_table_names())


# Membangun tabel inti awal secara idempoten apabila belum ada di database
def upgrade() -> None:
    existing = _tables()
    bind = op.get_bind()

    if "kode_jabatan" not in existing:
        op.create_table(
            "kode_jabatan",
            sa.Column("id_jabatan", sa.Integer, primary_key=True, autoincrement=True),
            sa.Column("kode_jabatan", sa.String(30), nullable=False, unique=True, index=True),
            sa.Column("nama_jabatan", sa.String(120), nullable=False),
            sa.Column("divisi_unit", sa.String(100), nullable=False),
            sa.Column("level_struktural", sa.String(50)),
            sa.Column("created_at", sa.DateTime, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime, server_default=sa.func.now()),
        )

    if "pegawai" not in existing:
        op.create_table(
            "pegawai",
            sa.Column("id_pegawai", sa.Integer, primary_key=True, autoincrement=True),
            sa.Column("nid", sa.String(30), nullable=False, unique=True, index=True),
            sa.Column("nama_lengkap", sa.String(150), nullable=False),
            sa.Column("id_jabatan", sa.Integer, sa.ForeignKey("kode_jabatan.id_jabatan"), nullable=False),
            sa.Column("email_korporat", sa.String(150), nullable=False, unique=True, index=True),
            sa.Column("unit_kerja", sa.String(100), nullable=False),
            sa.Column("status_aktif", sa.SmallInteger, nullable=False, server_default="1"),
            sa.Column("created_at", sa.DateTime, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime, server_default=sa.func.now()),
        )

    if "users" not in existing:
        op.create_table(
            "users",
            sa.Column("id_user", sa.Integer, primary_key=True, autoincrement=True),
            sa.Column("id_pegawai", sa.Integer, sa.ForeignKey("pegawai.id_pegawai", ondelete="CASCADE"), nullable=False, unique=True),
            sa.Column("username_nid", sa.String(30), nullable=False, unique=True, index=True),
            sa.Column("password_hash", sa.String(255), nullable=False),
            sa.Column("role", sa.Enum("admin", "staff", "manajemen", "viewer", name="user_role_enum"), nullable=False, server_default="viewer"),
            sa.Column("is_active", sa.SmallInteger, nullable=False, server_default="1"),
            sa.Column("last_login", sa.DateTime),
            sa.Column("created_at", sa.DateTime, server_default=sa.func.now()),
        )

    if "master_jenis_sertifikasi" not in existing:
        op.create_table(
            "master_jenis_sertifikasi",
            sa.Column("id_jenis_sertifikasi", sa.Integer, primary_key=True, autoincrement=True),
            sa.Column("kode_sertifikasi", sa.String(50), nullable=False, unique=True, index=True),
            sa.Column("nama_sertifikasi", sa.String(200), nullable=False),
            sa.Column("masa_berlaku_tahun", sa.SmallInteger, nullable=False),
            sa.Column("lembaga_penerbit", sa.String(150)),
            sa.Column("kategori_bidang", sa.String(100)),
            sa.Column("created_at", sa.DateTime, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime, server_default=sa.func.now()),
            sa.CheckConstraint("masa_berlaku_tahun IN (0, 1, 2, 3, 4, 5)", name="chk_masa_berlaku"),
        )

    if "sertifikasi" not in existing:
        op.create_table(
            "sertifikasi",
            sa.Column("id_sertifikasi", sa.Integer, primary_key=True, autoincrement=True),
            sa.Column("id_pegawai", sa.Integer, sa.ForeignKey("pegawai.id_pegawai", ondelete="CASCADE"), nullable=False),
            sa.Column("id_jenis_sertifikasi", sa.Integer, sa.ForeignKey("master_jenis_sertifikasi.id_jenis_sertifikasi"), nullable=False),
            sa.Column("nomor_sertifikat", sa.String(100), nullable=False),
            sa.Column("judul_sertifikasi", sa.String(200), nullable=False),
            sa.Column("tahun_sertifikasi", sa.Integer, nullable=False),
            sa.Column("tgl_terbit", sa.Date, nullable=False),
            sa.Column("tgl_expired", sa.Date, nullable=False),
            sa.Column("status_masa_berlaku", sa.Enum("AKTIF", "WARNING", "EXPIRED", name="status_sertifikasi_enum"), nullable=False, server_default="AKTIF"),
            sa.Column("file_pdf_path", sa.String(255)),
            sa.Column("created_at", sa.DateTime, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime, server_default=sa.func.now()),
            sa.UniqueConstraint("id_pegawai", "judul_sertifikasi", "tahun_sertifikasi", name="uq_sertifikasi_anti_duplikat"),
        )
        op.create_index("ix_sertifikasi_id_sertifikasi", "sertifikasi", ["id_sertifikasi"])

    if "riwayat_sertifikasi" not in existing:
        op.create_table(
            "riwayat_sertifikasi",
            sa.Column("id_riwayat", sa.Integer, primary_key=True, autoincrement=True),
            sa.Column("id_sertifikasi_asal", sa.Integer, sa.ForeignKey("sertifikasi.id_sertifikasi", ondelete="CASCADE"), nullable=False),
            sa.Column("id_pegawai", sa.Integer, sa.ForeignKey("pegawai.id_pegawai", ondelete="CASCADE"), nullable=False),
            sa.Column("id_jenis_sertifikasi", sa.Integer, nullable=False),
            sa.Column("nomor_sertifikat_lama", sa.String(100), nullable=False),
            sa.Column("judul_sertifikasi_lama", sa.String(200), nullable=False),
            sa.Column("tahun_sertifikasi_lama", sa.Integer, nullable=False),
            sa.Column("tgl_terbit_lama", sa.Date, nullable=False),
            sa.Column("tgl_expired_lama", sa.Date, nullable=False),
            sa.Column("file_pdf_lama_path", sa.String(255)),
            sa.Column("archived_at", sa.DateTime, server_default=sa.func.now()),
            sa.Column("archived_by_user", sa.Integer),
        )

    if "pelatihan" not in existing:
        op.create_table(
            "pelatihan",
            sa.Column("id_pelatihan", sa.Integer, primary_key=True, autoincrement=True),
            sa.Column("id_pegawai", sa.Integer, sa.ForeignKey("pegawai.id_pegawai", ondelete="CASCADE"), nullable=False),
            sa.Column("judul_pelatihan", sa.String(200), nullable=False),
            sa.Column("penyelenggara", sa.String(150)),
            sa.Column("tahun_pelaksanaan", sa.Integer, nullable=False),
            sa.Column("tgl_mulai", sa.Date),
            sa.Column("tgl_selesai", sa.Date),
            sa.Column("file_sertifikat_path", sa.String(255)),
            sa.Column("is_non_expired", sa.SmallInteger, nullable=False, server_default="1"),
            sa.Column("created_at", sa.DateTime, server_default=sa.func.now()),
            sa.UniqueConstraint("id_pegawai", "judul_pelatihan", "tahun_pelaksanaan", name="uq_pelatihan_anti_duplikat"),
        )

    if "log_notifikasi_email" not in existing:
        op.create_table(
            "log_notifikasi_email",
            sa.Column("id_notifikasi", sa.Integer, primary_key=True, autoincrement=True),
            sa.Column("id_sertifikasi", sa.Integer, sa.ForeignKey("sertifikasi.id_sertifikasi", ondelete="CASCADE"), nullable=False),
            sa.Column("id_pegawai", sa.Integer, sa.ForeignKey("pegawai.id_pegawai", ondelete="CASCADE"), nullable=False),
            sa.Column("email_tujuan", sa.String(150), nullable=False),
            sa.Column("cc_tim_perencanaan", sa.String(150), nullable=False, server_default="perencanaan.tdc@plnnusantarapower.co.id"),
            sa.Column("tipe_pengingat", sa.Enum("H-60", "H-30", "H-20", "H-7", "EXPIRED", name="tipe_pengingat_enum"), nullable=False),
            sa.Column("status_kirim", sa.Enum("SENT", "FAILED", "PENDING", name="status_kirim_enum"), nullable=False, server_default="PENDING"),
            sa.Column("waktu_kirim", sa.DateTime, server_default=sa.func.now()),
            sa.Column("pesan_error", sa.Text),
        )
    elif bind.dialect.name == "postgresql":
        # Nilai 'H-7' dipakai mesin email tetapi dulu belum ada di enum Postgres produksi.
        op.execute("ALTER TYPE tipe_pengingat_enum ADD VALUE IF NOT EXISTS 'H-7'")

    # Tabel PDF lama (base64) — dipertahankan agar data lama bisa dimigrasikan ke tabel `dokumen` (0002).
    for tbl, key in (("dokumen_sertifikasi", "id_sertifikasi"), ("dokumen_pelatihan", "id_pelatihan"), ("dokumen_riwayat", "id_riwayat")):
        if tbl not in existing:
            op.create_table(
                tbl,
                sa.Column(key, sa.Integer, primary_key=True),
                sa.Column("file_name", sa.String(255)),
                sa.Column("mime_type", sa.String(100)),
                sa.Column("file_base64", sa.Text),
                sa.Column("file_size", sa.Integer),
                sa.Column("uploaded_at", sa.DateTime, server_default=sa.func.now()),
            )


def downgrade() -> None:
    raise RuntimeError("Downgrade baseline tidak didukung (akan menghapus data produksi).")
