# ============================================================================
# KATEGORI        : DATABASE MIGRATION - ALEMBIC 0002 FASE 3
# FUNGSI          : Revisi penambahan tabel dokumen BYTEA berversi, audit_log,
#                   login_attempt, kpi_snapshot, soft-delete, & backfill email.
# CARI            : [CARI: migrasi 0002, tabel dokumen, audit_log, uq_email_periode, _migrate_legacy_pdfs]
# TITIK UBAH UTAMA: upgrade, _backfill_email_period_keys, _migrate_legacy_pdfs
# ============================================================================

"""Fase 3: dokumen berversi (BYTEA), perpanjangan_ke, soft delete, audit log, rate limit login,
snapshot KPI, kunci idempoten email, dan indeks performa.

Idempoten: setiap kolom/tabel/indeks hanya ditambahkan bila belum ada.
Data PDF lama (tabel dokumen_* berisi base64) disalin ke tabel `dokumen` (BYTEA) — tabel lama
TIDAK dihapus (cadangan), tetapi aplikasi Fase 3 hanya membaca/menulis tabel `dokumen`.

Revision ID: 0002_fase3
Revises: 0001_baseline
Create Date: 2026-10-16
"""
import base64
import hashlib

from alembic import op
import sqlalchemy as sa

revision = "0002_fase3"
down_revision = "0001_baseline"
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


# Menambah kolom id_dokumen/deleted_at/periode_key, 4 tabel Fase 3, indeks performa, dan migrasi PDF lama
def upgrade() -> None:
    bind = op.get_bind()
    tables = set(_insp().get_table_names())

    # ---------- 1. Kolom baru ----------
    _add_column("sertifikasi", sa.Column("id_dokumen", sa.Integer, nullable=True))
    _add_column("sertifikasi", sa.Column("perpanjangan_ke", sa.Integer, nullable=False, server_default="0"))
    _add_column("riwayat_sertifikasi", sa.Column("id_dokumen", sa.Integer, nullable=True))
    _add_column("riwayat_sertifikasi", sa.Column("perpanjangan_ke", sa.Integer, nullable=False, server_default="0"))
    _add_column("pelatihan", sa.Column("id_dokumen", sa.Integer, nullable=True))
    _add_column("pegawai", sa.Column("deleted_at", sa.DateTime, nullable=True))
    _add_column("log_notifikasi_email", sa.Column("periode_key", sa.String(80), nullable=True))

    # ---------- 2. Tabel baru ----------
    if "dokumen" not in tables:
        op.create_table(
            "dokumen",
            sa.Column("id_dokumen", sa.Integer, primary_key=True, autoincrement=True),
            sa.Column("kategori", sa.String(20), nullable=False),
            sa.Column("ref_id", sa.Integer, nullable=False),
            sa.Column("id_pegawai", sa.Integer, nullable=True),
            sa.Column("file_name", sa.String(255), nullable=False),
            sa.Column("mime_type", sa.String(100), nullable=False, server_default="application/pdf"),
            sa.Column("isi", sa.LargeBinary, nullable=False),
            sa.Column("ukuran", sa.Integer, nullable=False),
            sa.Column("ukuran_asli", sa.Integer, nullable=True),
            sa.Column("sha256", sa.String(64), nullable=False),
            sa.Column("uploaded_at", sa.DateTime, server_default=sa.func.now()),
            sa.Column("uploaded_by", sa.Integer, nullable=True),
        )
    if "audit_log" not in tables:
        op.create_table(
            "audit_log",
            sa.Column("id_audit", sa.Integer, primary_key=True, autoincrement=True),
            sa.Column("waktu", sa.DateTime, server_default=sa.func.now()),
            sa.Column("id_user", sa.Integer, nullable=True),
            sa.Column("nid", sa.String(30), nullable=True),
            sa.Column("nama", sa.String(150), nullable=True),
            sa.Column("role", sa.String(20), nullable=True),
            sa.Column("aksi", sa.String(40), nullable=False),
            sa.Column("entitas", sa.String(40), nullable=False),
            sa.Column("entitas_id", sa.String(40), nullable=True),
            sa.Column("rincian", sa.Text, nullable=True),
            sa.Column("ip", sa.String(64), nullable=True),
        )
    if "login_attempt" not in tables:
        op.create_table(
            "login_attempt",
            sa.Column("id_attempt", sa.Integer, primary_key=True, autoincrement=True),
            sa.Column("nid", sa.String(30), nullable=False),
            sa.Column("ip", sa.String(64), nullable=True),
            sa.Column("waktu", sa.DateTime, server_default=sa.func.now()),
            sa.Column("sukses", sa.SmallInteger, nullable=False, server_default="0"),
        )
    if "kpi_snapshot" not in tables:
        op.create_table(
            "kpi_snapshot",
            sa.Column("bulan", sa.String(7), primary_key=True),
            sa.Column("total_sertifikasi", sa.Integer, nullable=False, server_default="0"),
            sa.Column("aktif", sa.Integer, nullable=False, server_default="0"),
            sa.Column("warning", sa.Integer, nullable=False, server_default="0"),
            sa.Column("expired", sa.Integer, nullable=False, server_default="0"),
            sa.Column("pelatihan_tahun_ini", sa.Integer, nullable=False, server_default="0"),
            sa.Column("total_pegawai", sa.Integer, nullable=False, server_default="0"),
            sa.Column("updated_at", sa.DateTime, server_default=sa.func.now()),
        )

    # ---------- 3. Indeks (performa list, dashboard, cron, rate limit) ----------
    _create_index("ix_dokumen_ref", "dokumen", ["kategori", "ref_id"])
    _create_index("ix_dokumen_sha256", "dokumen", ["sha256"])
    _create_index("ix_audit_log_waktu", "audit_log", ["waktu"])
    _create_index("ix_audit_log_aksi", "audit_log", ["aksi"])
    _create_index("ix_login_attempt_nid_waktu", "login_attempt", ["nid", "waktu"])
    _create_index("ix_login_attempt_ip_waktu", "login_attempt", ["ip", "waktu"])
    _create_index("ix_sertifikasi_tgl_expired", "sertifikasi", ["tgl_expired"])
    _create_index("ix_sertifikasi_id_pegawai", "sertifikasi", ["id_pegawai"])
    _create_index("ix_sertifikasi_id_dokumen", "sertifikasi", ["id_dokumen"])
    _create_index("ix_riwayat_id_sertifikasi_asal", "riwayat_sertifikasi", ["id_sertifikasi_asal"])
    _create_index("ix_riwayat_id_dokumen", "riwayat_sertifikasi", ["id_dokumen"])
    _create_index("ix_pelatihan_id_pegawai", "pelatihan", ["id_pegawai"])
    _create_index("ix_pelatihan_id_dokumen", "pelatihan", ["id_dokumen"])
    _create_index("ix_pegawai_deleted_at", "pegawai", ["deleted_at"])
    # Idempotensi email: satu klaim (PENDING/SENT) per sertifikat + tipe + periode.
    # Status FAILED tidak termasuk, sehingga pengiriman gagal boleh dicoba ulang.
    _create_index(
        "uq_email_periode", "log_notifikasi_email", ["id_sertifikasi", "tipe_pengingat", "periode_key"],
        unique=True,
        postgresql_where=sa.text("status_kirim IN ('SENT','PENDING') AND periode_key IS NOT NULL"),
        sqlite_where=sa.text("status_kirim IN ('SENT','PENDING') AND periode_key IS NOT NULL"),
    )

    # ---------- 4. Salin PDF lama (base64) ke tabel dokumen (BYTEA) ----------
    _migrate_legacy_pdfs(bind)

    # ---------- 5. Isi periode_key untuk log email lama (agar cron pertama tidak mengirim ulang) ----------
    _backfill_email_period_keys(bind)


def _backfill_email_period_keys(bind) -> None:
    """Menghitung ulang kunci periode untuk log SENT lama memakai aturan yang sama dengan email_service."""
    from datetime import date, datetime, timedelta
    try:
        rows = bind.execute(sa.text(
            "SELECT l.id_notifikasi, l.id_sertifikasi, l.tipe_pengingat, l.waktu_kirim, s.tgl_expired "
            "FROM log_notifikasi_email l JOIN sertifikasi s ON s.id_sertifikasi = l.id_sertifikasi "
            "WHERE l.periode_key IS NULL AND l.status_kirim = 'SENT' ORDER BY l.waktu_kirim ASC")).fetchall()
    except Exception:
        return
    seen = set()
    for id_n, id_s, tipe, waktu, exp in rows:
        if waktu is None or exp is None:
            continue
        if isinstance(waktu, str):
            waktu = datetime.fromisoformat(waktu[:19])
        if isinstance(exp, str):
            exp = date.fromisoformat(exp[:10])
        hari = (waktu + timedelta(hours=7)).date()  # UTC -> tanggal WIB
        sisa = (exp - hari).days
        tipe = str(tipe)
        if tipe == "H-7":
            key = f"{exp.isoformat()}|H7|{hari.isoformat()}"
        elif tipe == "H-30":
            key = f"{exp.isoformat()}|H30|W{max(0, (30 - sisa) // 7)}"
        elif tipe == "H-60":
            key = f"{exp.isoformat()}|H60"
        elif tipe == "EXPIRED":
            key = f"{exp.isoformat()}|EXP|M{max(0, (-sisa - 1) // 30)}"
        else:
            continue
        if (id_s, tipe, key) in seen:
            continue
        seen.add((id_s, tipe, key))
        bind.execute(sa.text("UPDATE log_notifikasi_email SET periode_key=:k WHERE id_notifikasi=:i"), {"k": key, "i": id_n})


def _migrate_legacy_pdfs(bind) -> None:
    def rows(sql):
        try:
            return bind.execute(sa.text(sql)).fetchall()
        except Exception:
            return []

    def insert_doc(kategori, ref_id, id_pegawai, file_name, mime, b64, uploaded_at):
        raw = base64.b64decode(b64 or "")
        if not raw:
            return None
        res = bind.execute(sa.text("""
            INSERT INTO dokumen (kategori, ref_id, id_pegawai, file_name, mime_type, isi, ukuran, ukuran_asli, sha256, uploaded_at)
            VALUES (:k, :r, :p, :f, :m, :isi, :u, :u, :h, COALESCE(:t, CURRENT_TIMESTAMP))
        """), {"k": kategori, "r": ref_id, "p": id_pegawai, "f": file_name or "dokumen.pdf",
               "m": mime or "application/pdf", "isi": raw, "u": len(raw),
               "h": hashlib.sha256(raw).hexdigest(), "t": uploaded_at})
        new_id = getattr(res, "lastrowid", None)
        if not new_id:
            new_id = bind.execute(sa.text("SELECT MAX(id_dokumen) FROM dokumen WHERE kategori=:k AND ref_id=:r"),
                                  {"k": kategori, "r": ref_id}).scalar()
        return new_id

    for sid, fname, mime, b64, up in rows(
        "SELECT d.id_sertifikasi, d.file_name, d.mime_type, d.file_base64, d.uploaded_at FROM dokumen_sertifikasi d "
        "JOIN sertifikasi s ON s.id_sertifikasi = d.id_sertifikasi WHERE s.id_dokumen IS NULL"
    ):
        peg = bind.execute(sa.text("SELECT id_pegawai FROM sertifikasi WHERE id_sertifikasi=:i"), {"i": sid}).scalar()
        did = insert_doc("sertifikasi", sid, peg, fname, mime, b64, up)
        if did:
            bind.execute(sa.text("UPDATE sertifikasi SET id_dokumen=:d WHERE id_sertifikasi=:i"), {"d": did, "i": sid})

    for rid, fname, mime, b64, up in rows(
        "SELECT d.id_riwayat, d.file_name, d.mime_type, d.file_base64, d.uploaded_at FROM dokumen_riwayat d "
        "JOIN riwayat_sertifikasi r ON r.id_riwayat = d.id_riwayat WHERE r.id_dokumen IS NULL"
    ):
        r = bind.execute(sa.text("SELECT id_sertifikasi_asal, id_pegawai FROM riwayat_sertifikasi WHERE id_riwayat=:i"), {"i": rid}).first()
        did = insert_doc("sertifikasi", r[0], r[1], fname, mime, b64, up)
        if did:
            bind.execute(sa.text("UPDATE riwayat_sertifikasi SET id_dokumen=:d WHERE id_riwayat=:i"), {"d": did, "i": rid})

    for pid, fname, mime, b64, up in rows(
        "SELECT d.id_pelatihan, d.file_name, d.mime_type, d.file_base64, d.uploaded_at FROM dokumen_pelatihan d "
        "JOIN pelatihan p ON p.id_pelatihan = d.id_pelatihan WHERE p.id_dokumen IS NULL"
    ):
        peg = bind.execute(sa.text("SELECT id_pegawai FROM pelatihan WHERE id_pelatihan=:i"), {"i": pid}).scalar()
        did = insert_doc("pelatihan", pid, peg, fname, mime, b64, up)
        if did:
            bind.execute(sa.text("UPDATE pelatihan SET id_dokumen=:d WHERE id_pelatihan=:i"), {"d": did, "i": pid})


def downgrade() -> None:
    raise RuntimeError("Downgrade Fase 3 tidak didukung secara otomatis; pulihkan dari backup bila diperlukan.")
