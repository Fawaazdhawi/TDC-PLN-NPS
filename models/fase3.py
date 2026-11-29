# ============================================================================
# KATEGORI        : DATABASE ORM - DOKUMEN, AUDIT, RATE LIMIT, KPI & JADWAL
# FUNGSI          : Model SQLAlchemy untuk penyimpanan dokumen berversi, jejak audit
#                   persisten, percobaan login, snapshot KPI, sync Ellipse, & jadwal.
# CARI            : [CARI: tabel dokumen, audit_log, login_attempt, kpi_snapshot, ellipse_sync_config, jadwal_pelatihan_mingguan]
# TITIK UBAH UTAMA: Dokumen, AuditLog, LoginAttempt, KpiSnapshot, EllipseSyncConfig, JadwalPelatihanMingguan
# ============================================================================

"""
Model tambahan FASE 3 (backend hardening)

1. Dokumen       : penyimpanan scan PDF ber-VERSI (BYTEA + sha256). Versi lama tidak pernah ditimpa;
                   riwayat perpanjangan menunjuk ke versi lama, sertifikat aktif ke versi terbaru.
2. AuditLog      : jejak audit persisten (siapa, kapan, aksi apa) — menggantikan log sesi di browser.
3. LoginAttempt  : pencatatan percobaan login untuk rate limit lintas instance serverless.
4. KpiSnapshot   : satu baris per bulan untuk tren KPI dashboard (diperbarui cron harian, gratis).
"""

from sqlalchemy import Column, Integer, String, Text, DateTime, SmallInteger, LargeBinary, Index, func
from sqlalchemy.orm import deferred
from config.database import Base
from config.timeutil import iso_utc


# Penyimpanan berkas PDF/TTD berversi (BYTEA deferred atau storage_key adapter S3/NAS)
class Dokumen(Base):
    __tablename__ = "dokumen"
    __table_args__ = (
        Index("ix_dokumen_ref", "kategori", "ref_id"),
    )

    id_dokumen = Column(Integer, primary_key=True, autoincrement=True)
    kategori = Column(String(20), nullable=False)                     # 'sertifikasi' | 'pelatihan' | 'sertifikat_eksternal'
    ref_id = Column(Integer, nullable=False, index=True)              # id_sertifikasi / id_pelatihan asal
    id_pegawai = Column(Integer, nullable=True, index=True)
    file_name = Column(String(255), nullable=False)
    mime_type = Column(String(100), nullable=False, default="application/pdf")
    isi = deferred(Column(LargeBinary, nullable=True))                # BYTEA di PostgreSQL (nullable untuk S3/NAS seam)
    storage_backend = Column(String(40), nullable=False, default="database", server_default="database")
    storage_key = Column(String(500), nullable=True)
    ukuran = Column(Integer, nullable=False)                          # ukuran tersimpan (byte)
    ukuran_asli = Column(Integer, nullable=True)                      # ukuran sebelum kompresi (byte)
    sha256 = Column(String(64), nullable=False, index=True)
    uploaded_at = Column(DateTime, server_default=func.now())
    uploaded_by = Column(Integer, nullable=True)

    def meta(self):
        return {
            "id_dokumen": self.id_dokumen,
            "kategori": self.kategori,
            "ref_id": self.ref_id,
            "file_name": self.file_name,
            "mime_type": self.mime_type,
            "storage_backend": self.storage_backend or "database",
            "storage_key": self.storage_key,
            "ukuran": self.ukuran,
            "ukuran_asli": self.ukuran_asli,
            "sha256": self.sha256,
            "uploaded_at": iso_utc(self.uploaded_at),
        }


# Jejak audit persisten lintas modul (ip hanya di-expose untuk Admin via include_ip=True)
class AuditLog(Base):
    __tablename__ = "audit_log"
    __table_args__ = (
        Index("ix_audit_log_entitas_nid_modul", "entitas", "nid", "modul"),
    )

    id_audit = Column(Integer, primary_key=True, autoincrement=True)
    waktu = Column(DateTime, server_default=func.now(), index=True)
    id_user = Column(Integer, nullable=True)
    nid = Column(String(30), nullable=True, index=True)
    nama = Column(String(150), nullable=True)
    role = Column(String(20), nullable=True)
    aksi = Column(String(40), nullable=False, index=True)
    entitas = Column(String(40), nullable=False)
    entitas_id = Column(String(40), nullable=True)
    rincian = Column(Text, nullable=True)
    ip = Column(String(64), nullable=True)
    modul = Column(String(40), nullable=False, default="sertifikasi", server_default="sertifikasi", index=True)
    request_id = Column(String(64), nullable=True)
    user_agent = Column(String(255), nullable=True)
    changes_json = Column(Text, nullable=True)

    def to_dict(self, include_ip: bool = False):
        data = {
            "id_audit": self.id_audit,
            "waktu": iso_utc(self.waktu),
            "id_user": self.id_user,
            "nid": self.nid,
            "nama": self.nama,
            "role": self.role,
            "aksi": self.aksi,
            "entitas": self.entitas,
            "entitas_id": self.entitas_id,
            "rincian": self.rincian,
            "modul": self.modul or "sertifikasi",
            "request_id": self.request_id,
            "user_agent": self.user_agent,
            "changes_json": self.changes_json,
        }
        if include_ip:
            data["ip"] = self.ip
        return data


# Pencatatan percobaan login gagal/sukses sebagai histori keamanan dan rate-limit fallback
class LoginAttempt(Base):
    __tablename__ = "login_attempt"

    id_attempt = Column(Integer, primary_key=True, autoincrement=True)
    nid = Column(String(30), nullable=False, index=True)
    ip = Column(String(64), nullable=True, index=True)
    waktu = Column(DateTime, server_default=func.now(), index=True)
    sukses = Column(SmallInteger, nullable=False, default=0)


# Snapshot KPI kepatuhan bulanan ('YYYY-MM') untuk tren dashboard
class KpiSnapshot(Base):
    __tablename__ = "kpi_snapshot"

    bulan = Column(String(7), primary_key=True)  # 'YYYY-MM'
    total_sertifikasi = Column(Integer, nullable=False, default=0)
    aktif = Column(Integer, nullable=False, default=0)
    warning = Column(Integer, nullable=False, default=0)
    expired = Column(Integer, nullable=False, default=0)
    pelatihan_tahun_ini = Column(Integer, nullable=False, default=0)
    total_pegawai = Column(Integer, nullable=False, default=0)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    def to_dict(self):
        total = self.total_sertifikasi or 0
        return {
            "bulan": self.bulan,
            "total_sertifikasi": total,
            "aktif": self.aktif,
            "warning": self.warning,
            "expired": self.expired,
            "kepatuhan_pct": round((self.aktif / total) * 100, 1) if total else None,
            "pelatihan_tahun_ini": self.pelatihan_tahun_ini,
            "total_pegawai": self.total_pegawai,
        }


class EllipseSyncConfig(Base):
    """Konfigurasi & status sinkronisasi Data Master SDM (Ellipse Excel & Live Google Spreadsheet)."""
    __tablename__ = "ellipse_sync_config"

    id_config = Column(Integer, primary_key=True, autoincrement=True)
    google_sheet_url = Column(String(500), nullable=True)
    auto_sync_enabled = Column(SmallInteger, nullable=False, default=0)
    last_sync_at = Column(DateTime, nullable=True)
    last_sync_source = Column(String(100), nullable=True)
    last_sync_summary = Column(Text, nullable=True)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    def to_dict(self):
        import json
        summary = None
        if self.last_sync_summary:
            try:
                summary = json.loads(self.last_sync_summary)
            except Exception:
                summary = {"raw": self.last_sync_summary}
        return {
            "id_config": self.id_config,
            "google_sheet_url": self.google_sheet_url or "",
            "auto_sync_enabled": bool(self.auto_sync_enabled),
            "last_sync_at": iso_utc(self.last_sync_at),
            "last_sync_source": self.last_sync_source,
            "last_sync_summary": summary,
            "updated_at": iso_utc(self.updated_at),
        }


class JadwalPelatihanMingguan(Base):
    """
    Rencana Jadwal Pelatihan Mingguan & Konfirmasi PIC TDC (FASE 5 — Otomasi Flyer WA Magang TDC).
    Menggantikan pembuatan flyer manual bolak-balik di Canva dan konfirmasi 5 PIC TDC di grup WA.
    """
    __tablename__ = "jadwal_pelatihan_mingguan"

    id_jadwal = Column(Integer, primary_key=True, autoincrement=True)
    periode_minggu = Column(String(100), nullable=False, default="Minggu Ini")
    judul_pelatihan = Column(String(255), nullable=False)
    tanggal_pelaksanaan = Column(String(120), nullable=False)
    lokasi_metode = Column(String(150), nullable=False, default="Online Zoom")
    pic_tdc = Column(String(100), nullable=False, default="Mas Risanto")
    estimasi_peserta = Column(Integer, nullable=False, default=20)
    status_pelaksanaan = Column(String(40), nullable=False, default="Lanjut")  # 'Lanjut' | 'Cancel' | 'Menunggu Konfirmasi'
    catatan = Column(Text, nullable=True)
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    def to_dict(self):
        return {
            "id_jadwal": self.id_jadwal,
            "periode_minggu": self.periode_minggu or "Minggu Ini",
            "judul_pelatihan": self.judul_pelatihan,
            "tanggal_pelaksanaan": self.tanggal_pelaksanaan,
            "lokasi_metode": self.lokasi_metode or "Online Zoom",
            "pic_tdc": self.pic_tdc or "Mas Risanto",
            "estimasi_peserta": int(self.estimasi_peserta or 0),
            "status_pelaksanaan": self.status_pelaksanaan or "Lanjut",
            "catatan": self.catatan or "",
            "created_at": iso_utc(self.created_at),
            "updated_at": iso_utc(self.updated_at),
        }

