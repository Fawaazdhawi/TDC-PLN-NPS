# ============================================================================
# KATEGORI        : DATABASE MIGRATION - ALEMBIC 0004 KONSOLIDASI ENTERPRISE
# FUNGSI          : Konsolidasi penuh 5 tabel public & 10 tabel skema reservasi,
#                   storage seam, FK hilang, composite index, serta downgrade reversibel.
# CARI            : [CARI: migrasi 0004, konsolidasi skema, schema reservasi, storage_backend, email_log_reservasi]
# TITIK UBAH UTAMA: upgrade, downgrade
# ============================================================================

"""Wave 3 — Enterprise Consolidation:
1. Konsolidasi 5 tabel `public` yang sebelumnya dibuat di luar Alembic:
   `jadwal_pelatihan_mingguan`, `template_sertifikat_eksternal`, `sertifikat_eksternal`,
   `sys_security_state`, `sys_rate_limit`.
2. Konsolidasi 9 tabel skema `reservasi.*` + tabel baru `reservasi.email_log_reservasi`:
   `room`, `agenda`, `presensi_peserta`, `presensi_media`, `slideshow`, `slideshow_media`,
   `pages`, `settings`, `portal_user_access`, `email_log_reservasi`.
3. Kolom extended, storage seam (`storage_backend`, `storage_key`, nullable `isi`/`isi_bytes`),
   soft-delete (`deleted_at` pada `sertifikasi`, `pelatihan`, `users`), dan kolom audit
   (`modul`, `request_id`, `user_agent`, `changes_json`).
4. Constraints `UNIQUE` (`agenda_kode`, `id_jadwal_pelatihan`, `setting_variable`),
   partial index `uq_email_periode`, serta 5 Foreign Keys hilang (`sertifikasi.id_dokumen`,
   `sertifikat_eksternal.id_template`, `agenda.room_id` -> `room.room_id`,
   `portal_user_access.id_user`, `riwayat_sertifikasi.id_jenis_sertifikasi`).
5. 8 Composite/FK hot indexes, drop redundant PK/prefix indexes, serta `downgrade()` reversibel.

Idempoten: aman dijalankan pada fresh DB kosong (`0001 -> 0004`) maupun DB `0003` yang
sebagian tabel/kolomnya sudah pernah dibuat secara manual/runtime sebelumnya.

Revision ID: 0004_enterprise_consolidation
Revises: 0003_fase4
Create Date: 2026-11-22
"""

from typing import Optional
from alembic import op
import sqlalchemy as sa

revision = "0004_enterprise_consolidation"
down_revision = "0003_fase4"
branch_labels = None
depends_on = None


def _bind():
    return op.get_bind()


def _is_pg() -> bool:
    return _bind().dialect.name == "postgresql"


def _is_sqlite() -> bool:
    return _bind().dialect.name == "sqlite"


def _res_schema() -> Optional[str]:
    return "reservasi" if _is_pg() else None


def _fk_ref(table: str, col: str, is_reservasi: bool = False) -> str:
    if is_reservasi and _is_pg():
        return f"reservasi.{table}.{col}"
    return f"{table}.{col}"


def _qtable(table: str, schema: Optional[str] = None) -> str:
    return f"{schema}.{table}" if schema else table


def _insp():
    return sa.inspect(_bind())


def _tables(schema: Optional[str] = None) -> set:
    try:
        return set(_insp().get_table_names(schema=schema))
    except Exception:
        return set()


def _columns(table: str, schema: Optional[str] = None) -> dict:
    try:
        return {c["name"]: c for c in _insp().get_columns(table, schema=schema)}
    except Exception:
        return {}


def _indexes(table: str, schema: Optional[str] = None) -> set:
    try:
        return {i["name"] for i in _insp().get_indexes(table, schema=schema) if i.get("name")}
    except Exception:
        return set()


def _fks(table: str, schema: Optional[str] = None) -> list:
    try:
        return _insp().get_foreign_keys(table, schema=schema)
    except Exception:
        return []


def _has_fk_on_col(table: str, col: str, schema: Optional[str] = None) -> bool:
    for fk in _fks(table, schema=schema):
        if fk.get("constrained_columns") == [col]:
            return True
    return False


def _add_col(table: str, column: sa.Column, schema: Optional[str] = None) -> None:
    if column.name not in _columns(table, schema=schema):
        op.add_column(table, column, schema=schema)


def _create_idx(name: str, table: str, cols: list, schema: Optional[str] = None, **kw) -> None:
    if name not in _indexes(table, schema=schema):
        op.create_index(name, table, cols, schema=schema, **kw)


def _drop_idx(name: str, table: str, schema: Optional[str] = None) -> None:
    if name in _indexes(table, schema=schema):
        op.drop_index(name, table_name=table, schema=schema)


# Menyelaraskan seluruh 28 tabel public/reservasi, FK, constraint UNIQUE, dan indeks panas secara idempoten
def upgrade() -> None:
    bind = _bind()
    rs = _res_schema()

    if _is_pg():
        op.execute("CREATE SCHEMA IF NOT EXISTS reservasi")

    pub_tables = _tables(None)
    res_tables = _tables(rs)

    # ==========================================================================
    # 1. 5 TABEL `public` YANG SEBELUMNYA DI LUAR ALEMBIC
    # ==========================================================================
    if "jadwal_pelatihan_mingguan" not in pub_tables:
        op.create_table(
            "jadwal_pelatihan_mingguan",
            sa.Column("id_jadwal", sa.Integer, primary_key=True, autoincrement=True),
            sa.Column("periode_minggu", sa.String(100), nullable=False, server_default="Minggu Ini"),
            sa.Column("judul_pelatihan", sa.String(255), nullable=False),
            sa.Column("tanggal_pelaksanaan", sa.String(120), nullable=False),
            sa.Column("lokasi_metode", sa.String(150), nullable=False, server_default="Online Zoom"),
            sa.Column("pic_tdc", sa.String(100), nullable=False, server_default="Mas Risanto"),
            sa.Column("estimasi_peserta", sa.Integer, nullable=False, server_default="20"),
            sa.Column("status_pelaksanaan", sa.String(40), nullable=False, server_default="Lanjut"),
            sa.Column("catatan", sa.Text, nullable=True),
            sa.Column("created_at", sa.DateTime, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime, server_default=sa.func.now()),
        )

    if "template_sertifikat_eksternal" not in pub_tables:
        op.create_table(
            "template_sertifikat_eksternal",
            sa.Column("id_template", sa.Integer, primary_key=True, autoincrement=True),
            sa.Column("nama_template", sa.String(200), nullable=False, server_default="Template Desain Sertifikat Eksternal"),
            sa.Column("kategori_template", sa.String(80), nullable=False, server_default="Umum / Korporat"),
            sa.Column("file_name", sa.String(255), nullable=False),
            sa.Column("mime_type", sa.String(100), nullable=False, server_default="image/jpeg"),
            sa.Column("ukuran_bytes", sa.Integer, nullable=False),
            sa.Column("isi_bytes", sa.LargeBinary, nullable=True),
            sa.Column("storage_backend", sa.String(40), nullable=False, server_default="database"),
            sa.Column("storage_key", sa.String(500), nullable=True),
            sa.Column("lebar_px", sa.Integer, nullable=True),
            sa.Column("tinggi_px", sa.Integer, nullable=True),
            sa.Column("is_active", sa.Boolean, server_default=sa.true()),
            sa.Column("catatan", sa.Text, nullable=True),
            sa.Column("layout_config", sa.Text, nullable=True),
            sa.Column("uploaded_by", sa.Integer, nullable=True),
            sa.Column("created_at", sa.DateTime, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime, server_default=sa.func.now()),
        )
        _create_idx("ix_template_sertifikat_eksternal_is_active", "template_sertifikat_eksternal", ["is_active"])

    if "sertifikat_eksternal" not in pub_tables:
        op.create_table(
            "sertifikat_eksternal",
            sa.Column("id_sertifikat_eksternal", sa.Integer, primary_key=True, autoincrement=True),
            sa.Column("nomor_sertifikat", sa.String(100), nullable=False, unique=True),
            sa.Column("nama_peserta", sa.String(200), nullable=False),
            sa.Column("nid", sa.String(50), nullable=True),
            sa.Column("instansi", sa.String(200), nullable=False),
            sa.Column("email", sa.String(150), nullable=True),
            sa.Column("no_telepon", sa.String(50), nullable=True),
            sa.Column("judul_pelatihan", sa.String(255), nullable=False),
            sa.Column("penyelenggara", sa.String(200), server_default="PT PLN Nusantara Power Services"),
            sa.Column("divisi_penyelenggara", sa.String(200), server_default="Training & Development Centre (TDC)"),
            sa.Column("tgl_pelaksanaan", sa.String(100), nullable=True),
            sa.Column("tgl_terbit", sa.Date, nullable=False),
            sa.Column("kota_terbit", sa.String(100), server_default="Surabaya"),
            sa.Column("masa_berlaku_tahun", sa.Integer, nullable=False, server_default="0"),
            sa.Column("tgl_expired", sa.Date, nullable=True),
            sa.Column("status_masa_berlaku", sa.String(20), nullable=False, server_default="AKTIF"),
            sa.Column("predikat", sa.String(100), server_default="Lulus Kompeten"),
            sa.Column("nama_penandatangan", sa.String(150), server_default="WILLY SISKA"),
            sa.Column("jabatan_penandatangan", sa.String(150), server_default="Director Human Capital"),
            sa.Column("unit_penandatangan", sa.String(150), server_default="PT PLN Nusantara Power Services"),
            sa.Column("include_competencies", sa.Boolean, server_default=sa.true()),
            sa.Column(
                "id_template",
                sa.Integer,
                sa.ForeignKey("template_sertifikat_eksternal.id_template", ondelete="SET NULL", name="fk_sertifikat_eksternal_id_template"),
                nullable=True,
            ),
            sa.Column("id_dokumen", sa.Integer, nullable=True),
            sa.Column("qr_token", sa.String(100), nullable=True, unique=True),
            sa.Column("file_pdf_path", sa.String(255), nullable=True),
            sa.Column("catatan", sa.Text, nullable=True),
            sa.Column("is_revoked", sa.Boolean, server_default=sa.false()),
            sa.Column("revoked_at", sa.DateTime, nullable=True),
            sa.Column("revoked_reason", sa.String(255), nullable=True),
            sa.Column("created_by", sa.Integer, nullable=True),
            sa.Column("created_at", sa.DateTime, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime, server_default=sa.func.now()),
        )
        _create_idx("ix_sertifikat_eksternal_nama_peserta", "sertifikat_eksternal", ["nama_peserta"])
        _create_idx("ix_sertifikat_eksternal_nid", "sertifikat_eksternal", ["nid"])
        _create_idx("ix_sertifikat_eksternal_instansi", "sertifikat_eksternal", ["instansi"])
        _create_idx("ix_sertifikat_eksternal_judul_pelatihan", "sertifikat_eksternal", ["judul_pelatihan"])
        _create_idx("ix_sertifikat_eksternal_id_template", "sertifikat_eksternal", ["id_template"])
        _create_idx("ix_sertifikat_eksternal_id_dokumen", "sertifikat_eksternal", ["id_dokumen"])
        _create_idx("ix_sertifikat_eksternal_is_revoked", "sertifikat_eksternal", ["is_revoked"])

    if "sys_security_state" not in pub_tables:
        op.create_table(
            "sys_security_state",
            sa.Column("state_key", sa.String(160), primary_key=True),
            sa.Column("state_value", sa.Text, nullable=False),
            sa.Column("expires_at", sa.DateTime, nullable=False),
            sa.Column("updated_at", sa.DateTime, server_default=sa.func.now()),
        )
        _create_idx("ix_sys_security_state_expires_at", "sys_security_state", ["expires_at"])

    if "sys_rate_limit" not in pub_tables:
        op.create_table(
            "sys_rate_limit",
            sa.Column("bucket_key", sa.String(160), primary_key=True),
            sa.Column("hit_count", sa.Integer, nullable=False, server_default="0"),
            sa.Column("window_reset_at", sa.DateTime, nullable=False),
        )
        _create_idx("ix_sys_rate_limit_window_reset_at", "sys_rate_limit", ["window_reset_at"])

    # ==========================================================================
    # 2. 9 TABEL SKEMA `reservasi.*` + `reservasi.email_log_reservasi`
    # ==========================================================================
    if "room" not in res_tables:
        op.create_table(
            "room",
            sa.Column("room_id", sa.Integer, primary_key=True, autoincrement=True),
            sa.Column("room_nama", sa.String(255), nullable=False),
            sa.Column("room_kapasitas", sa.String(100), nullable=True),
            sa.Column("room_lantai", sa.String(20), nullable=True, server_default="1"),
            sa.Column("room_kategori", sa.String(100), nullable=True, server_default="Kelas & Auditorium"),
            sa.Column("room_lokasi", sa.String(255), nullable=True),
            sa.Column("room_gambar", sa.String(500), nullable=True),
            sa.Column("room_warna", sa.String(20), nullable=True),
            sa.Column("room_fasilitas", sa.Text, nullable=True),
            sa.Column("created_at", sa.DateTime, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime, server_default=sa.func.now()),
            schema=rs,
        )

    if "agenda" not in res_tables:
        op.create_table(
            "agenda",
            sa.Column("agenda_id", sa.Integer, primary_key=True, autoincrement=True),
            sa.Column("agenda_kode", sa.String(50), nullable=True),
            sa.Column("agenda_nama", sa.String(255), nullable=False),
            sa.Column("agenda_detail", sa.Text, nullable=True),
            sa.Column("agenda_tempat", sa.String(100), nullable=False),
            sa.Column(
                "room_id",
                sa.Integer,
                sa.ForeignKey(_fk_ref("room", "room_id", is_reservasi=True), ondelete="SET NULL", name="fk_agenda_room_id"),
                nullable=True,
            ),
            sa.Column("tgl_agenda", sa.String(50), nullable=False),
            sa.Column("tgl_selesai", sa.String(50), nullable=True),
            sa.Column("waktu", sa.String(20), nullable=True),
            sa.Column("waktu_selesai", sa.String(20), nullable=True),
            sa.Column("jenis_agenda", sa.Integer, server_default="0"),
            sa.Column("agenda_pic_nama", sa.String(255), nullable=True),
            sa.Column("agenda_pic_kontak", sa.String(100), nullable=True),
            sa.Column("agenda_pic_email", sa.String(255), nullable=True),
            sa.Column("agenda_pic_nid", sa.String(50), nullable=True),
            sa.Column("user_id", sa.Integer, nullable=False, server_default="1"),
            sa.Column("id_jadwal_pelatihan", sa.Integer, nullable=True),
            sa.Column("presensi_token", sa.String(64), nullable=True),
            sa.Column("presensi_wajib_foto", sa.SmallInteger, nullable=False, server_default="0"),
            sa.Column("presensi_token_created_at", sa.DateTime, nullable=True),
            sa.Column("estimasi_peserta", sa.Integer, nullable=True),
            sa.Column("created_at", sa.DateTime, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime, server_default=sa.func.now()),
            schema=rs,
        )
        _create_idx("ix_agenda_tgl_agenda", "agenda", ["tgl_agenda"], schema=rs)
        _create_idx("ix_agenda_jenis_agenda", "agenda", ["jenis_agenda"], schema=rs)
        _create_idx("ix_agenda_agenda_pic_nid", "agenda", ["agenda_pic_nid"], schema=rs)
        _create_idx("ix_agenda_user_id", "agenda", ["user_id"], schema=rs)
        _create_idx("ix_agenda_room_id", "agenda", ["room_id"], schema=rs)

    if "presensi_peserta" not in res_tables:
        op.create_table(
            "presensi_peserta",
            sa.Column("presensi_id", sa.Integer, primary_key=True, autoincrement=True),
            sa.Column(
                "agenda_id",
                sa.Integer,
                sa.ForeignKey(_fk_ref("agenda", "agenda_id", is_reservasi=True), ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("tgl_presensi", sa.String(20), nullable=False),
            sa.Column("nama_lengkap", sa.String(255), nullable=False),
            sa.Column("nid", sa.String(50), nullable=False),
            sa.Column("nid_norm", sa.String(50), nullable=True),
            sa.Column("is_eksternal", sa.SmallInteger, nullable=False, server_default="0"),
            sa.Column("unit_bidang", sa.String(255), nullable=False),
            sa.Column("email", sa.String(255), nullable=False),
            sa.Column("email_norm", sa.String(255), nullable=False),
            sa.Column("no_hp", sa.String(50), nullable=False),
            sa.Column("has_foto", sa.SmallInteger, nullable=False, server_default="0"),
            sa.Column("foto_mime", sa.String(60), nullable=True),
            sa.Column("foto_size_bytes", sa.Integer, nullable=False, server_default="0"),
            sa.Column("foto_purged_at", sa.DateTime, nullable=True),
            sa.Column("foto_purged_by", sa.String(100), nullable=True),
            sa.Column("submitted_ip", sa.String(64), nullable=True),
            sa.Column("user_agent", sa.String(255), nullable=True),
            sa.Column("submitted_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
            sa.UniqueConstraint("agenda_id", "tgl_presensi", "email_norm", name="uq_presensi_agenda_tgl_email"),
            sa.UniqueConstraint("agenda_id", "tgl_presensi", "nid_norm", name="uq_presensi_agenda_tgl_nid"),
            schema=rs,
        )
        _create_idx("ix_presensi_agenda_tgl", "presensi_peserta", ["agenda_id", "tgl_presensi"], schema=rs)
        _create_idx("ix_presensi_peserta_nid_norm", "presensi_peserta", ["nid_norm"], schema=rs)
        _create_idx("ix_presensi_peserta_email_norm", "presensi_peserta", ["email_norm"], schema=rs)
        _create_idx("ix_presensi_peserta_submitted_at", "presensi_peserta", ["submitted_at"], schema=rs)

    if "presensi_media" not in res_tables:
        op.create_table(
            "presensi_media",
            sa.Column("media_id", sa.Integer, primary_key=True, autoincrement=True),
            sa.Column(
                "presensi_id",
                sa.Integer,
                sa.ForeignKey(_fk_ref("presensi_peserta", "presensi_id", is_reservasi=True), ondelete="CASCADE"),
                nullable=False,
                unique=True,
            ),
            sa.Column(
                "agenda_id",
                sa.Integer,
                sa.ForeignKey(_fk_ref("agenda", "agenda_id", is_reservasi=True), ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("storage_backend", sa.String(40), nullable=False, server_default="database_bytea"),
            sa.Column("storage_key", sa.String(500), nullable=False),
            sa.Column("mime_type", sa.String(60), nullable=False, server_default="image/webp"),
            sa.Column("ukuran_bytes", sa.Integer, nullable=False, server_default="0"),
            sa.Column("isi", sa.LargeBinary, nullable=True),
            sa.Column("created_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
            schema=rs,
        )
        _create_idx("ix_presensi_media_agenda_id", "presensi_media", ["agenda_id"], schema=rs)

    if "slideshow" not in res_tables:
        op.create_table(
            "slideshow",
            sa.Column("slideshow_id", sa.Integer, primary_key=True, autoincrement=True),
            sa.Column("title_slide", sa.String(255), nullable=True),
            sa.Column("deskripsi_slide", sa.Text, nullable=True),
            sa.Column("image_slide", sa.String(255), nullable=True),
            sa.Column("status", sa.Integer, server_default="1"),
            sa.Column("created_at", sa.DateTime, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime, server_default=sa.func.now()),
            schema=rs,
        )

    if "slideshow_media" not in res_tables:
        op.create_table(
            "slideshow_media",
            sa.Column("media_id", sa.Integer, primary_key=True, autoincrement=True),
            sa.Column("filename", sa.String(255), nullable=False, unique=True),
            sa.Column("mime_type", sa.String(100), nullable=False, server_default="image/jpeg"),
            sa.Column("isi", sa.LargeBinary, nullable=False),
            sa.Column("ukuran", sa.Integer, nullable=False, server_default="0"),
            sa.Column("created_at", sa.DateTime, server_default=sa.func.now()),
            schema=rs,
        )

    if "pages" not in res_tables:
        op.create_table(
            "pages",
            sa.Column("page_id", sa.Integer, primary_key=True, autoincrement=True),
            sa.Column("page_title", sa.String(255), nullable=False),
            sa.Column("page_title_en", sa.String(255), nullable=True),
            sa.Column("page_body", sa.Text, nullable=True),
            sa.Column("page_body_en", sa.Text, nullable=True),
            sa.Column("active", sa.Integer, server_default="1"),
            sa.Column("slug", sa.String(100), nullable=False, unique=True),
            sa.Column("user_id", sa.Integer, nullable=True),
            sa.Column("created_at", sa.DateTime, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime, server_default=sa.func.now()),
            schema=rs,
        )

    if "settings" not in res_tables:
        op.create_table(
            "settings",
            sa.Column("setting_id", sa.Integer, primary_key=True, autoincrement=True),
            sa.Column("setting_group", sa.String(100), nullable=True),
            sa.Column("setting_variable", sa.String(100), nullable=False),
            sa.Column("setting_value", sa.Text, nullable=True),
            sa.Column("setting_description", sa.String(255), nullable=True),
            sa.Column("updated_at", sa.DateTime, server_default=sa.func.now()),
            schema=rs,
        )

    if "portal_user_access" not in res_tables:
        op.create_table(
            "portal_user_access",
            sa.Column("id_access", sa.Integer, primary_key=True, autoincrement=True),
            sa.Column(
                "id_user",
                sa.Integer,
                sa.ForeignKey(_fk_ref("users", "id_user", is_reservasi=False), ondelete="CASCADE", name="fk_portal_user_access_id_user"),
                nullable=False,
                unique=True,
            ),
            sa.Column("username_nid", sa.String(30), nullable=False, unique=True),
            sa.Column("reservasi_role", sa.String(20), nullable=False, server_default="viewer"),
            sa.Column("can_approve_reservasi", sa.SmallInteger, nullable=False, server_default="0"),
            sa.Column("can_manage_master", sa.SmallInteger, nullable=False, server_default="0"),
            sa.Column("catatan_skenario", sa.String(200), nullable=True),
            sa.Column("updated_at", sa.DateTime, server_default=sa.func.now()),
            schema=rs,
        )

    if "email_log_reservasi" not in res_tables:
        op.create_table(
            "email_log_reservasi",
            sa.Column("id_log", sa.Integer, primary_key=True, autoincrement=True),
            sa.Column(
                "agenda_id",
                sa.Integer,
                sa.ForeignKey(_fk_ref("agenda", "agenda_id", is_reservasi=True), ondelete="SET NULL", name="fk_email_log_reservasi_agenda_id"),
                nullable=True,
            ),
            sa.Column("jenis_email", sa.String(50), nullable=False),
            sa.Column("email_tujuan", sa.String(255), nullable=False),
            sa.Column("subjek", sa.String(255), nullable=False),
            sa.Column("transport", sa.String(30), nullable=False, server_default="smtp"),
            sa.Column("status_kirim", sa.String(20), nullable=False, server_default="PENDING"),
            sa.Column("retry_count", sa.Integer, nullable=False, server_default="0"),
            sa.Column("pesan_error", sa.Text, nullable=True),
            sa.Column("created_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
            sa.Column("sent_at", sa.DateTime, nullable=True),
            schema=rs,
        )
        _create_idx("ix_email_log_reservasi_agenda_id", "email_log_reservasi", ["agenda_id"], schema=rs)
        _create_idx("ix_email_log_reservasi_status_created", "email_log_reservasi", ["status_kirim", "created_at"], schema=rs)

    # ==========================================================================
    # 3. KOLOM EXTENDED, STORAGE SEAM, SOFT-DELETE & AUDIT (IDEMPOTEN)
    # ==========================================================================
    # Pelatihan extended + soft-delete
    _add_col("pelatihan", sa.Column("qr_token", sa.String(100), nullable=True))
    _add_col("pelatihan", sa.Column("nomor_sertifikat", sa.String(100), nullable=True))
    _add_col("pelatihan", sa.Column("kota_terbit", sa.String(100), nullable=True))
    _add_col("pelatihan", sa.Column("predikat", sa.String(100), nullable=True))
    _add_col("pelatihan", sa.Column("nama_penandatangan", sa.String(150), nullable=True))
    _add_col("pelatihan", sa.Column("jabatan_penandatangan", sa.String(150), nullable=True))
    _add_col("pelatihan", sa.Column("unit_penandatangan", sa.String(150), nullable=True))
    _add_col("pelatihan", sa.Column("id_template", sa.Integer, nullable=True))
    _add_col("pelatihan", sa.Column("is_revoked", sa.Boolean, nullable=True, server_default=sa.false()))
    _add_col("pelatihan", sa.Column("deleted_at", sa.DateTime, nullable=True))

    # Sertifikasi & Users soft-delete
    _add_col("sertifikasi", sa.Column("deleted_at", sa.DateTime, nullable=True))
    _add_col("users", sa.Column("deleted_at", sa.DateTime, nullable=True))

    # Dokumen extended + storage seam + nullable `isi`
    _add_col("dokumen", sa.Column("id_pegawai", sa.Integer, nullable=True))
    _add_col("dokumen", sa.Column("storage_backend", sa.String(40), nullable=False, server_default="database"))
    _add_col("dokumen", sa.Column("storage_key", sa.String(500), nullable=True))
    dok_cols = _columns("dokumen")
    if "isi" in dok_cols and not dok_cols["isi"].get("nullable", True):
        with op.batch_alter_table("dokumen") as batch_op:
            batch_op.alter_column("isi", existing_type=sa.LargeBinary(), nullable=True)

    # Template sertifikat eksternal extended + storage seam + nullable `isi_bytes`
    _add_col("template_sertifikat_eksternal", sa.Column("layout_config", sa.Text, nullable=True))
    _add_col("template_sertifikat_eksternal", sa.Column("kategori_template", sa.String(80), nullable=False, server_default="Umum / Korporat"))
    _add_col("template_sertifikat_eksternal", sa.Column("storage_backend", sa.String(40), nullable=False, server_default="database"))
    _add_col("template_sertifikat_eksternal", sa.Column("storage_key", sa.String(500), nullable=True))
    tpl_cols = _columns("template_sertifikat_eksternal")
    if "isi_bytes" in tpl_cols and not tpl_cols["isi_bytes"].get("nullable", True):
        with op.batch_alter_table("template_sertifikat_eksternal") as batch_op:
            batch_op.alter_column("isi_bytes", existing_type=sa.LargeBinary(), nullable=True)

    # Sertifikat eksternal extended (jika tabel sudah ada dari DB 0003 manual)
    _add_col("sertifikat_eksternal", sa.Column("id_template", sa.Integer, nullable=True))
    _add_col("sertifikat_eksternal", sa.Column("nid", sa.String(50), nullable=True))
    _add_col("sertifikat_eksternal", sa.Column("qr_token", sa.String(100), nullable=True))
    _add_col("sertifikat_eksternal", sa.Column("is_revoked", sa.Boolean, nullable=True, server_default=sa.false()))
    _add_col("sertifikat_eksternal", sa.Column("revoked_at", sa.DateTime, nullable=True))
    _add_col("sertifikat_eksternal", sa.Column("revoked_reason", sa.String(255), nullable=True))

    # Audit log extended + backfill modul
    _add_col("audit_log", sa.Column("nid", sa.String(30), nullable=True))
    _add_col("audit_log", sa.Column("modul", sa.String(40), nullable=False, server_default="sertifikasi"))
    _add_col("audit_log", sa.Column("request_id", sa.String(64), nullable=True))
    _add_col("audit_log", sa.Column("user_agent", sa.String(255), nullable=True))
    _add_col("audit_log", sa.Column("changes_json", sa.Text, nullable=True))
    bind.execute(sa.text("""
        UPDATE audit_log
        SET modul = 'reservasi'
        WHERE modul = 'sertifikasi' AND (
            entitas IN ('Agenda', 'Reservasi', 'Ruangan', 'Room', 'JadwalPelatihan', 'Presensi')
            OR UPPER(aksi) LIKE '%RESERVASI%'
            OR UPPER(aksi) LIKE '%AGENDA%'
            OR UPPER(aksi) LIKE '%RUANG%'
            OR UPPER(aksi) LIKE '%PRESENSI%'
        )
    """))

    # Reservasi.agenda & reservasi.room extended (jika tabel sudah ada dari DB 0003 manual)
    _add_col("agenda", sa.Column("id_jadwal_pelatihan", sa.Integer, nullable=True), schema=rs)
    _add_col("agenda", sa.Column("estimasi_peserta", sa.Integer, nullable=True), schema=rs)
    _add_col("agenda", sa.Column("presensi_token", sa.String(64), nullable=True), schema=rs)
    _add_col("agenda", sa.Column("presensi_wajib_foto", sa.SmallInteger, nullable=False, server_default="0"), schema=rs)
    _add_col("agenda", sa.Column("presensi_token_created_at", sa.DateTime, nullable=True), schema=rs)
    _add_col("agenda", sa.Column("room_id", sa.Integer, nullable=True), schema=rs)

    _add_col("room", sa.Column("room_lantai", sa.String(20), nullable=True), schema=rs)
    _add_col("room", sa.Column("room_kategori", sa.String(100), nullable=True), schema=rs)
    _add_col("room", sa.Column("room_lokasi", sa.String(255), nullable=True), schema=rs)
    _add_col("room", sa.Column("room_gambar", sa.String(500), nullable=True), schema=rs)
    _add_col("room", sa.Column("room_warna", sa.String(20), nullable=True), schema=rs)
    _add_col("room", sa.Column("room_fasilitas", sa.Text, nullable=True), schema=rs)

    # Backfill agenda.room_id dari agenda_tempat numerik yang valid pada room
    q_agenda = _qtable("agenda", rs)
    q_room = _qtable("room", rs)
    bind.execute(sa.text(f"""
        UPDATE {q_agenda}
        SET room_id = (
            SELECT r.room_id FROM {q_room} r
            WHERE CAST(r.room_id AS VARCHAR(50)) = {q_agenda}.agenda_tempat
            LIMIT 1
        )
        WHERE room_id IS NULL AND agenda_tempat IS NOT NULL
    """))

    # ==========================================================================
    # 4. SANITASI DUPLIKAT & ORPHAN SEBELUM UNIQUE + 5 MISSING FKs
    # ==========================================================================
    # Deduplikasi setting_variable (pertahankan setting_id terbaru)
    q_settings = _qtable("settings", rs)
    bind.execute(sa.text(f"""
        DELETE FROM {q_settings}
        WHERE setting_id NOT IN (
            SELECT MAX(setting_id) FROM {q_settings} GROUP BY setting_variable
        )
    """))

    # Deduplikasi agenda_kode jika pernah bentrok di DB lama
    dup_kodes = bind.execute(sa.text(f"""
        SELECT agenda_kode FROM {q_agenda}
        WHERE agenda_kode IS NOT NULL
        GROUP BY agenda_kode HAVING COUNT(*) > 1
    """)).fetchall()
    for (dk,) in dup_kodes:
        rows = bind.execute(
            sa.text(f"SELECT agenda_id FROM {q_agenda} WHERE agenda_kode = :k ORDER BY agenda_id ASC"),
            {"k": dk},
        ).fetchall()
        for (aid,) in rows[1:]:
            bind.execute(
                sa.text(f"UPDATE {q_agenda} SET agenda_kode = :nk WHERE agenda_id = :i"),
                {"nk": f"{dk}-D{aid}", "i": aid},
            )

    # Deduplikasi id_jadwal_pelatihan jika pernah bentrok di DB lama
    dup_jad = bind.execute(sa.text(f"""
        SELECT id_jadwal_pelatihan FROM {q_agenda}
        WHERE id_jadwal_pelatihan IS NOT NULL
        GROUP BY id_jadwal_pelatihan HAVING COUNT(*) > 1
    """)).fetchall()
    for (dj,) in dup_jad:
        rows = bind.execute(
            sa.text(f"SELECT agenda_id FROM {q_agenda} WHERE id_jadwal_pelatihan = :j ORDER BY agenda_id DESC"),
            {"j": dj},
        ).fetchall()
        for (aid,) in rows[1:]:
            bind.execute(
                sa.text(f"UPDATE {q_agenda} SET id_jadwal_pelatihan = NULL WHERE agenda_id = :i"),
                {"i": aid},
            )

    # Sanitasi orphan FK sebelum menambahkan constraint FK
    bind.execute(sa.text("""
        UPDATE sertifikasi SET id_dokumen = NULL
        WHERE id_dokumen IS NOT NULL AND id_dokumen NOT IN (SELECT id_dokumen FROM dokumen)
    """))
    bind.execute(sa.text("""
        UPDATE sertifikat_eksternal SET id_template = NULL
        WHERE id_template IS NOT NULL AND id_template NOT IN (SELECT id_template FROM template_sertifikat_eksternal)
    """))
    bind.execute(sa.text(f"""
        UPDATE {q_agenda} SET room_id = NULL
        WHERE room_id IS NOT NULL AND room_id NOT IN (SELECT room_id FROM {q_room})
    """))
    q_pua = _qtable("portal_user_access", rs)
    bind.execute(sa.text(f"""
        DELETE FROM {q_pua}
        WHERE id_user NOT IN (SELECT id_user FROM users)
    """))
    bind.execute(sa.text("""
        DELETE FROM riwayat_sertifikasi
        WHERE id_jenis_sertifikasi NOT IN (SELECT id_jenis_sertifikasi FROM master_jenis_sertifikasi)
    """))

    # Tambah 5 Missing FKs (idempoten, pakai batch_alter_table di SQLite)
    if not _has_fk_on_col("sertifikasi", "id_dokumen"):
        with op.batch_alter_table("sertifikasi") as batch_op:
            batch_op.create_foreign_key(
                "fk_sertifikasi_id_dokumen", "dokumen", ["id_dokumen"], ["id_dokumen"], ondelete="SET NULL"
            )

    if not _has_fk_on_col("sertifikat_eksternal", "id_template"):
        with op.batch_alter_table("sertifikat_eksternal") as batch_op:
            batch_op.create_foreign_key(
                "fk_sertifikat_eksternal_id_template",
                "template_sertifikat_eksternal",
                ["id_template"],
                ["id_template"],
                ondelete="SET NULL",
            )

    if not _has_fk_on_col("agenda", "room_id", schema=rs):
        with op.batch_alter_table("agenda", schema=rs) as batch_op:
            batch_op.create_foreign_key(
                "fk_agenda_room_id", "room", ["room_id"], ["room_id"], referent_schema=rs, ondelete="SET NULL"
            )

    if not _has_fk_on_col("portal_user_access", "id_user", schema=rs):
        with op.batch_alter_table("portal_user_access", schema=rs) as batch_op:
            batch_op.create_foreign_key(
                "fk_portal_user_access_id_user", "users", ["id_user"], ["id_user"], ondelete="CASCADE"
            )

    if not _has_fk_on_col("riwayat_sertifikasi", "id_jenis_sertifikasi"):
        with op.batch_alter_table("riwayat_sertifikasi") as batch_op:
            batch_op.create_foreign_key(
                "fk_riwayat_id_jenis_sertifikasi",
                "master_jenis_sertifikasi",
                ["id_jenis_sertifikasi"],
                ["id_jenis_sertifikasi"],
                ondelete="RESTRICT",
            )

    # ==========================================================================
    # 5. UNIQUE INDEXES, PARTIAL INDEX, 8 COMPOSITE/FK INDEXES & DROP DUP
    # ==========================================================================
    # Drop redundant PK & non-unique prefix indexes
    _drop_idx("ix_sertifikasi_id_sertifikasi", "sertifikasi")
    _drop_idx("ix_dokumen_kategori", "dokumen")
    _drop_idx("ix_agenda_agenda_kode", "agenda", schema=rs)
    _drop_idx("ix_reservasi_agenda_agenda_kode", "agenda", schema=rs)
    _drop_idx("ix_agenda_id_jadwal_pelatihan", "agenda", schema=rs)
    _drop_idx("ix_reservasi_agenda_id_jadwal_pelatihan", "agenda", schema=rs)
    _drop_idx("ix_settings_setting_variable", "settings", schema=rs)
    _drop_idx("ix_reservasi_settings_setting_variable", "settings", schema=rs)
    for tbl, idx_name in (
        ("kode_jabatan", "ix_kode_jabatan_id_jabatan"),
        ("pegawai", "ix_pegawai_id_pegawai"),
        ("users", "ix_users_id_user"),
        ("master_jenis_sertifikasi", "ix_master_jenis_sertifikasi_id_jenis_sertifikasi"),
        ("riwayat_sertifikasi", "ix_riwayat_sertifikasi_id_riwayat"),
        ("pelatihan", "ix_pelatihan_id_pelatihan"),
        ("log_notifikasi_email", "ix_log_notifikasi_email_id_notifikasi"),
        ("sertifikat_eksternal", "ix_sertifikat_eksternal_id_sertifikat_eksternal"),
        ("template_sertifikat_eksternal", "ix_template_sertifikat_eksternal_id_template"),
    ):
        _drop_idx(idx_name, tbl)
    for tbl, idx_name in (
        ("room", "ix_room_room_id"),
        ("room", "ix_reservasi_room_room_id"),
        ("agenda", "ix_agenda_agenda_id"),
        ("agenda", "ix_reservasi_agenda_agenda_id"),
        ("presensi_peserta", "ix_presensi_peserta_presensi_id"),
        ("presensi_media", "ix_presensi_media_media_id"),
        ("slideshow", "ix_slideshow_slideshow_id"),
        ("slideshow_media", "ix_slideshow_media_media_id"),
        ("settings", "ix_settings_setting_id"),
        ("pages", "ix_pages_page_id"),
        ("portal_user_access", "ix_portal_user_access_id_access"),
    ):
        _drop_idx(idx_name, tbl, schema=rs)

    # UNIQUE indexes pada agenda_kode, id_jadwal_pelatihan, setting_variable, qr_token, presensi_token
    _create_idx("uq_agenda_agenda_kode", "agenda", ["agenda_kode"], schema=rs, unique=True)
    _create_idx("uq_agenda_id_jadwal_pelatihan", "agenda", ["id_jadwal_pelatihan"], schema=rs, unique=True)
    _create_idx("uq_settings_setting_variable", "settings", ["setting_variable"], schema=rs, unique=True)
    _create_idx("ix_agenda_presensi_token", "agenda", ["presensi_token"], schema=rs, unique=True)
    _create_idx("ix_pelatihan_qr_token", "pelatihan", ["qr_token"], unique=True)
    _create_idx("ix_pelatihan_nomor_sertifikat", "pelatihan", ["nomor_sertifikat"])
    _create_idx("ix_sertifikat_eksternal_qr_token", "sertifikat_eksternal", ["qr_token"], unique=True)

    # Partial unique index uq_email_periode (idempoten, lintas PG/SQLite/MSSQL)
    _create_idx(
        "uq_email_periode",
        "log_notifikasi_email",
        ["id_sertifikasi", "tipe_pengingat", "periode_key"],
        unique=True,
        postgresql_where=sa.text("status_kirim IN ('SENT','PENDING') AND periode_key IS NOT NULL"),
        sqlite_where=sa.text("status_kirim IN ('SENT','PENDING') AND periode_key IS NOT NULL"),
        mssql_where=sa.text("status_kirim IN ('SENT','PENDING') AND periode_key IS NOT NULL"),
    )

    # 8 Composite / FK hot indexes
    _create_idx("ix_agenda_tempat_status_tgl", "agenda", ["agenda_tempat", "jenis_agenda", "tgl_agenda", "tgl_selesai"], schema=rs)
    _create_idx("ix_agenda_pic_email_created", "agenda", ["agenda_pic_email", "created_at"], schema=rs)
    _create_idx("ix_sertifikasi_jenis_pegawai_exp", "sertifikasi", ["id_jenis_sertifikasi", "id_pegawai", "tgl_expired"])
    _create_idx("ix_pegawai_unit_deleted_jabatan", "pegawai", ["unit_kerja", "deleted_at", "id_jabatan"])
    _create_idx("ix_log_email_pegawai_waktu_status", "log_notifikasi_email", ["id_pegawai", "waktu_kirim", "status_kirim"])
    _create_idx("ix_riwayat_id_pegawai", "riwayat_sertifikasi", ["id_pegawai"])
    _create_idx("ix_pelatihan_tahun_pelaksanaan", "pelatihan", ["tahun_pelaksanaan"])
    _create_idx("ix_audit_log_entitas_nid_modul", "audit_log", ["entitas", "nid", "modul"])

    # Soft-delete & audit/doc single-col indexes
    _create_idx("ix_sertifikasi_deleted_at", "sertifikasi", ["deleted_at"])
    _create_idx("ix_pelatihan_deleted_at", "pelatihan", ["deleted_at"])
    _create_idx("ix_users_deleted_at", "users", ["deleted_at"])
    _create_idx("ix_audit_log_modul", "audit_log", ["modul"])
    _create_idx("ix_audit_log_nid", "audit_log", ["nid"])
    _create_idx("ix_dokumen_id_pegawai", "dokumen", ["id_pegawai"])
    _create_idx("ix_agenda_room_id", "agenda", ["room_id"], schema=rs)


# Mengembalikan perubahan konsolidasi 0004 secara reversibel (SQLite batch-safe & PostgreSQL)
def downgrade() -> None:
    rs = _res_schema()
    pub_tables = _tables(None)
    res_tables = _tables(rs)

    # 1. Drop indexes tambahan pada tabel pra-0004
    _drop_idx("ix_sertifikasi_jenis_pegawai_exp", "sertifikasi")
    _drop_idx("ix_sertifikasi_deleted_at", "sertifikasi")
    _drop_idx("ix_pegawai_unit_deleted_jabatan", "pegawai")
    _drop_idx("ix_log_email_pegawai_waktu_status", "log_notifikasi_email")
    _drop_idx("ix_riwayat_id_pegawai", "riwayat_sertifikasi")
    _drop_idx("ix_pelatihan_tahun_pelaksanaan", "pelatihan")
    _drop_idx("ix_pelatihan_deleted_at", "pelatihan")
    _drop_idx("ix_pelatihan_qr_token", "pelatihan")
    _drop_idx("ix_pelatihan_nomor_sertifikat", "pelatihan")
    _drop_idx("ix_users_deleted_at", "users")
    _drop_idx("ix_audit_log_entitas_nid_modul", "audit_log")
    _drop_idx("ix_audit_log_modul", "audit_log")
    _drop_idx("ix_audit_log_nid", "audit_log")
    _drop_idx("ix_dokumen_id_pegawai", "dokumen")

    # 2. Drop FKs & kolom baru pada tabel pra-0004 (batch-safe di SQLite)
    if "sertifikasi" in pub_tables:
        with op.batch_alter_table("sertifikasi") as batch_op:
            if _has_fk_on_col("sertifikasi", "id_dokumen"):
                batch_op.drop_constraint("fk_sertifikasi_id_dokumen", type_="foreignkey")
            if "deleted_at" in _columns("sertifikasi"):
                batch_op.drop_column("deleted_at")
        _create_idx("ix_sertifikasi_id_sertifikasi", "sertifikasi", ["id_sertifikasi"])

    if "riwayat_sertifikasi" in pub_tables and _has_fk_on_col("riwayat_sertifikasi", "id_jenis_sertifikasi"):
        with op.batch_alter_table("riwayat_sertifikasi") as batch_op:
            batch_op.drop_constraint("fk_riwayat_id_jenis_sertifikasi", type_="foreignkey")

    if "pelatihan" in pub_tables:
        pel_cols = _columns("pelatihan")
        drop_pel = [
            c for c in (
                "deleted_at", "is_revoked", "id_template", "unit_penandatangan",
                "jabatan_penandatangan", "nama_penandatangan", "predikat",
                "kota_terbit", "nomor_sertifikat", "qr_token",
            )
            if c in pel_cols
        ]
        if drop_pel:
            with op.batch_alter_table("pelatihan") as batch_op:
                for col_name in drop_pel:
                    batch_op.drop_column(col_name)

    if "users" in pub_tables and "deleted_at" in _columns("users"):
        with op.batch_alter_table("users") as batch_op:
            batch_op.drop_column("deleted_at")

    if "dokumen" in pub_tables:
        dok_cols = _columns("dokumen")
        with op.batch_alter_table("dokumen") as batch_op:
            if "storage_key" in dok_cols:
                batch_op.drop_column("storage_key")
            if "storage_backend" in dok_cols:
                batch_op.drop_column("storage_backend")

    if "audit_log" in pub_tables:
        aud_cols = _columns("audit_log")
        drop_aud = [c for c in ("changes_json", "user_agent", "request_id", "modul") if c in aud_cols]
        if drop_aud:
            with op.batch_alter_table("audit_log") as batch_op:
                for col_name in drop_aud:
                    batch_op.drop_column(col_name)

    # 3. Drop 10 tabel `reservasi.*` dalam urutan terbalik dependensi FK
    for tbl in (
        "email_log_reservasi",
        "presensi_media",
        "presensi_peserta",
        "agenda",
        "room",
        "slideshow_media",
        "slideshow",
        "pages",
        "settings",
        "portal_user_access",
    ):
        if tbl in res_tables:
            op.drop_table(tbl, schema=rs)

    # 4. Drop 5 tabel `public` yang dibuat di 0004 dalam urutan terbalik dependensi FK
    for tbl in (
        "sertifikat_eksternal",
        "template_sertifikat_eksternal",
        "jadwal_pelatihan_mingguan",
        "sys_security_state",
        "sys_rate_limit",
    ):
        if tbl in pub_tables:
            op.drop_table(tbl)
