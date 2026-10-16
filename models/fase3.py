"""
Model tambahan FASE 3 (backend hardening)

1. Dokumen       : penyimpanan scan PDF ber-VERSI (BYTEA + sha256). Versi lama tidak pernah ditimpa;
                   riwayat perpanjangan menunjuk ke versi lama, sertifikat aktif ke versi terbaru.
2. AuditLog      : jejak audit persisten (siapa, kapan, aksi apa) — menggantikan log sesi di browser.
3. LoginAttempt  : pencatatan percobaan login untuk rate limit lintas instance serverless.
4. KpiSnapshot   : satu baris per bulan untuk tren KPI dashboard (diperbarui cron harian, gratis).
"""

from sqlalchemy import Column, Integer, String, Text, DateTime, SmallInteger, LargeBinary, func
from sqlalchemy.orm import deferred
from config.database import Base
from config.timeutil import iso_utc


class Dokumen(Base):
    __tablename__ = "dokumen"

    id_dokumen = Column(Integer, primary_key=True, autoincrement=True)
    kategori = Column(String(20), nullable=False, index=True)        # 'sertifikasi' | 'pelatihan'
    ref_id = Column(Integer, nullable=False, index=True)              # id_sertifikasi / id_pelatihan asal
    id_pegawai = Column(Integer, nullable=True, index=True)
    file_name = Column(String(255), nullable=False)
    mime_type = Column(String(100), nullable=False, default="application/pdf")
    isi = deferred(Column(LargeBinary, nullable=False))               # BYTEA di PostgreSQL (tanpa overhead base64)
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
            "ukuran": self.ukuran,
            "ukuran_asli": self.ukuran_asli,
            "sha256": self.sha256,
            "uploaded_at": iso_utc(self.uploaded_at),
        }


class AuditLog(Base):
    __tablename__ = "audit_log"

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

    def to_dict(self):
        return {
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
        }


class LoginAttempt(Base):
    __tablename__ = "login_attempt"

    id_attempt = Column(Integer, primary_key=True, autoincrement=True)
    nid = Column(String(30), nullable=False, index=True)
    ip = Column(String(64), nullable=True, index=True)
    waktu = Column(DateTime, server_default=func.now(), index=True)
    sukses = Column(SmallInteger, nullable=False, default=0)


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
