# ============================================================================
# KATEGORI        : DATABASE MIGRATION - ALEMBIC 0003 FASE 4
# FUNGSI          : Revisi penambahan metadata SKP/FTP, mutasi Ellipse pada pegawai,
#                   tabel ellipse_sync_config, serta enum pengingat H-20 & masa 0 thn.
# CARI            : [CARI: migrasi 0003, resource_code, level_skp, ellipse_sync_config, H-20]
# TITIK UBAH UTAMA: upgrade, _upgrade_sqlite_email_enum_if_needed
# ============================================================================

"""Fase 4 (Diskusi Ke-2 TDC Mas Risanto & Integrasi Certificate Manager v3.0):
- Kolom Resource Code, Level SKP (1-9), Peran SKP, Institute Code, Subfolder FTP pada `sertifikasi` & `riwayat_sertifikasi`
- Kolom metadata Data Master SDM (Ellipse) pada `pegawai`: tgl_mutasi, direktorat, subdit, fungsi, jenjang
- Tabel `ellipse_sync_config` untuk konfigurasi sinkronisasi Excel Ellipse & Live Google Spreadsheet
- Penambahan tier pengingat 'H-20' pada `log_notifikasi_email.tipe_pengingat` (jadwal 2x kirim: H-30 & H-20)

Idempoten & kompatibel penuh dengan SQLite (test/dev) dan PostgreSQL (Neon production).

Revision ID: 0003_fase4
Revises: 0002_fase3
Create Date: 2026-10-28
"""

from alembic import op
import sqlalchemy as sa

revision = "0003_fase4"
down_revision = "0002_fase3"
branch_labels = None
depends_on = None


def _insp():
    return sa.inspect(op.get_bind())


def _has_column(table, column):
    return column in {c["name"] for c in _insp().get_columns(table)}


def _has_index(table, name):
    return name in {i["name"] for i in _insp().get_indexes(table)}


def _add_column(table, column):
    if not _has_column(table, column.name):
        op.add_column(table, column)


def _create_index(name, table, cols, **kw):
    if not _has_index(table, name):
        op.create_index(name, table, cols, **kw)


def _upgrade_sqlite_email_enum_if_needed(bind) -> None:
    """
    Di SQLite, tabel `log_notifikasi_email` yang dibuat oleh migrasi 0001 lama memiliki
    CHECK constraint `tipe_pengingat IN ('H-60', 'H-30', 'H-7', 'EXPIRED')`.
    Jika belum memuat `'H-20'`, bangun ulang tabel secara aman tanpa kehilangan baris.
    """
    try:
        ddl = bind.execute(
            sa.text("SELECT sql FROM sqlite_master WHERE type='table' AND name='log_notifikasi_email'")
        ).scalar()
    except Exception:
        return
    if not ddl or "'H-20'" in ddl or "tipe_pengingat_enum" not in ddl:
        return

    bind.execute(sa.text("DROP INDEX IF EXISTS uq_email_periode"))
    bind.execute(sa.text("""
        CREATE TABLE log_notifikasi_email__new (
            id_notifikasi INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT,
            id_sertifikasi INTEGER NOT NULL REFERENCES sertifikasi (id_sertifikasi) ON DELETE CASCADE,
            id_pegawai INTEGER NOT NULL REFERENCES pegawai (id_pegawai) ON DELETE CASCADE,
            email_tujuan VARCHAR(150) NOT NULL,
            cc_tim_perencanaan VARCHAR(150) DEFAULT 'perencanaan.tdc@plnnusantarapower.co.id' NOT NULL,
            tipe_pengingat VARCHAR(7) NOT NULL CONSTRAINT tipe_pengingat_enum CHECK (tipe_pengingat IN ('H-60', 'H-30', 'H-20', 'H-7', 'EXPIRED')),
            status_kirim VARCHAR(7) DEFAULT 'PENDING' NOT NULL CONSTRAINT status_kirim_enum CHECK (status_kirim IN ('SENT', 'FAILED', 'PENDING')),
            waktu_kirim DATETIME DEFAULT (CURRENT_TIMESTAMP),
            pesan_error TEXT,
            periode_key VARCHAR(80)
        )
    """))
    bind.execute(sa.text("""
        INSERT INTO log_notifikasi_email__new (
            id_notifikasi, id_sertifikasi, id_pegawai, email_tujuan, cc_tim_perencanaan,
            tipe_pengingat, status_kirim, waktu_kirim, pesan_error, periode_key
        )
        SELECT
            id_notifikasi, id_sertifikasi, id_pegawai, email_tujuan, cc_tim_perencanaan,
            tipe_pengingat, status_kirim, waktu_kirim, pesan_error, periode_key
        FROM log_notifikasi_email
    """))
    bind.execute(sa.text("DROP TABLE log_notifikasi_email"))
    bind.execute(sa.text("ALTER TABLE log_notifikasi_email__new RENAME TO log_notifikasi_email"))
    bind.execute(sa.text(
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_email_periode "
        "ON log_notifikasi_email (id_sertifikasi, tipe_pengingat, periode_key) "
        "WHERE status_kirim IN ('SENT','PENDING') AND periode_key IS NOT NULL"
    ))


# Menambah kolom SKP/mutasi, tabel sync Ellipse, dan pembaruan CHECK constraint SQLite/PostgreSQL
def upgrade() -> None:
    bind = op.get_bind()
    tables = set(_insp().get_table_names())

    # ---------- 1. Kolom baru pada `sertifikasi` ----------
    _add_column("sertifikasi", sa.Column("resource_code", sa.String(20), nullable=True))
    _add_column("sertifikasi", sa.Column("level_skp", sa.String(40), nullable=True))
    _add_column("sertifikasi", sa.Column("peran_skp", sa.String(200), nullable=True))
    _add_column("sertifikasi", sa.Column("institute_code", sa.String(10), nullable=True))
    _add_column("sertifikasi", sa.Column("subfolder_ftp", sa.String(150), nullable=True))

    # ---------- 2. Kolom baru pada `riwayat_sertifikasi` ----------
    _add_column("riwayat_sertifikasi", sa.Column("resource_code", sa.String(20), nullable=True))
    _add_column("riwayat_sertifikasi", sa.Column("level_skp", sa.String(40), nullable=True))
    _add_column("riwayat_sertifikasi", sa.Column("peran_skp", sa.String(200), nullable=True))
    _add_column("riwayat_sertifikasi", sa.Column("institute_code", sa.String(10), nullable=True))
    _add_column("riwayat_sertifikasi", sa.Column("subfolder_ftp", sa.String(150), nullable=True))

    # ---------- 3. Kolom baru pada `pegawai` (Data Master SDM / Ellipse) ----------
    _add_column("pegawai", sa.Column("tgl_mutasi", sa.Date, nullable=True))
    _add_column("pegawai", sa.Column("direktorat", sa.String(150), nullable=True))
    _add_column("pegawai", sa.Column("subdit", sa.String(150), nullable=True))
    _add_column("pegawai", sa.Column("fungsi", sa.String(150), nullable=True))
    _add_column("pegawai", sa.Column("jenjang", sa.String(80), nullable=True))

    # ---------- 4. Tabel baru `ellipse_sync_config` ----------
    if "ellipse_sync_config" not in tables:
        op.create_table(
            "ellipse_sync_config",
            sa.Column("id_config", sa.Integer, primary_key=True, autoincrement=True),
            sa.Column("google_sheet_url", sa.String(500), nullable=True),
            sa.Column("auto_sync_enabled", sa.SmallInteger, nullable=False, server_default="0"),
            sa.Column("last_sync_at", sa.DateTime, nullable=True),
            sa.Column("last_sync_source", sa.String(100), nullable=True),
            sa.Column("last_sync_summary", sa.Text, nullable=True),
            sa.Column("updated_at", sa.DateTime, server_default=sa.func.now()),
        )

    # ---------- 5. Indeks untuk Resource Code ----------
    _create_index("ix_sertifikasi_resource_code", "sertifikasi", ["resource_code"])
    _create_index("ix_riwayat_resource_code", "riwayat_sertifikasi", ["resource_code"])

    # ---------- 6. Dukungan nilai 'H-20' pada `log_notifikasi_email.tipe_pengingat` ----------
    if bind.dialect.name == "postgresql":
        op.execute("ALTER TYPE tipe_pengingat_enum ADD VALUE IF NOT EXISTS 'H-20'")
        op.execute("ALTER TABLE master_jenis_sertifikasi DROP CONSTRAINT IF EXISTS chk_masa_berlaku")
        op.execute(
            "ALTER TABLE master_jenis_sertifikasi "
            "ADD CONSTRAINT chk_masa_berlaku CHECK (masa_berlaku_tahun IN (0, 1, 2, 3, 4, 5))"
        )
    elif bind.dialect.name == "sqlite":
        _upgrade_sqlite_email_enum_if_needed(bind)
        try:
            ddl = bind.execute(
                sa.text("SELECT sql FROM sqlite_master WHERE type='table' AND name='master_jenis_sertifikasi'")
            ).scalar()
            if ddl and "masa_berlaku_tahun IN (1, 2, 3, 4, 5)" in ddl:
                bind.execute(sa.text("PRAGMA foreign_keys=OFF"))
                bind.execute(sa.text("""
                    CREATE TABLE master_jenis_sertifikasi__new (
                        id_jenis_sertifikasi INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT,
                        kode_sertifikasi VARCHAR(50) NOT NULL UNIQUE,
                        nama_sertifikasi VARCHAR(200) NOT NULL,
                        masa_berlaku_tahun SMALLINT NOT NULL,
                        lembaga_penerbit VARCHAR(150),
                        kategori_bidang VARCHAR(100),
                        created_at DATETIME DEFAULT (CURRENT_TIMESTAMP),
                        updated_at DATETIME DEFAULT (CURRENT_TIMESTAMP),
                        CONSTRAINT chk_masa_berlaku CHECK (masa_berlaku_tahun IN (0, 1, 2, 3, 4, 5))
                    )
                """))
                bind.execute(sa.text("""
                    INSERT INTO master_jenis_sertifikasi__new (
                        id_jenis_sertifikasi, kode_sertifikasi, nama_sertifikasi,
                        masa_berlaku_tahun, lembaga_penerbit, kategori_bidang, created_at, updated_at
                    )
                    SELECT
                        id_jenis_sertifikasi, kode_sertifikasi, nama_sertifikasi,
                        masa_berlaku_tahun, lembaga_penerbit, kategori_bidang, created_at, updated_at
                    FROM master_jenis_sertifikasi
                """))
                bind.execute(sa.text("DROP TABLE master_jenis_sertifikasi"))
                bind.execute(sa.text("ALTER TABLE master_jenis_sertifikasi__new RENAME TO master_jenis_sertifikasi"))
                bind.execute(sa.text(
                    "CREATE UNIQUE INDEX IF NOT EXISTS ix_master_jenis_sertifikasi_kode_sertifikasi "
                    "ON master_jenis_sertifikasi (kode_sertifikasi)"
                ))
                bind.execute(sa.text("PRAGMA foreign_keys=ON"))
        except Exception:
            pass


def downgrade() -> None:
    raise RuntimeError("Downgrade Fase 4 tidak didukung secara otomatis; pulihkan dari backup bila diperlukan.")
