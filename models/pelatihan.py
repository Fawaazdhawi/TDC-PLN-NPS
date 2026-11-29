# ============================================================================
# KATEGORI        : DATABASE ORM - PELATIHAN INTERNAL PEGAWAI
# FUNGSI          : Model SQLAlchemy tabel pelatihan non-expired dengan anti-duplikat
#                   unik, QR verifikasi sertifikat pelatihan, TTD digital, & soft-delete.
# CARI            : [CARI: tabel pelatihan, sertifikat pelatihan internal, qr_token pelatihan, Pelatihan]
# TITIK UBAH UTAMA: Pelatihan, to_dict
# ============================================================================

"""
Model SQLAlchemy: Tabel 'pelatihan'
Aturan Bisnis: Pelatihan biasa TIDAK MEMILIKI EXPIRED (is_non_expired = 1).
Unique Constraint: (id_pegawai, judul_pelatihan, tahun_pelaksanaan)

Author: Theo Kawalisa Pinem (Database Engineer)
"""

from sqlalchemy import Column, Integer, String, Date, DateTime, SmallInteger, Boolean, ForeignKey, Index, UniqueConstraint, func
from sqlalchemy.orm import relationship
from config.database import Base
from config.timeutil import iso_utc
from services.pdf_storage_service import build_download_filename


# Catatan pelatihan internal non-expired lengkap dengan atribut penerbitan sertifikat QR & TTD
class Pelatihan(Base):
    __tablename__ = "pelatihan"
    __table_args__ = (
        UniqueConstraint("id_pegawai", "judul_pelatihan", "tahun_pelaksanaan", name="uq_pelatihan_anti_duplikat"),
        Index("ix_pelatihan_tahun_pelaksanaan", "tahun_pelaksanaan"),
    )

    id_pelatihan = Column(Integer, primary_key=True, autoincrement=True)
    id_pegawai = Column(Integer, ForeignKey("pegawai.id_pegawai", ondelete="CASCADE"), nullable=False)
    judul_pelatihan = Column(String(200), nullable=False)
    penyelenggara = Column(String(150), nullable=True)
    tahun_pelaksanaan = Column(Integer, nullable=False)
    tgl_mulai = Column(Date, nullable=True)
    tgl_selesai = Column(Date, nullable=True)
    file_sertifikat_path = Column(String(255), nullable=True)
    id_dokumen = Column(Integer, nullable=True, index=True)  # FASE 3: PDF bukti di tabel `dokumen`
    is_non_expired = Column(SmallInteger, default=1, nullable=False)  # Selalu 1
    qr_token = Column(String(100), unique=True, nullable=True)
    nomor_sertifikat = Column(String(100), nullable=True, index=True)
    kota_terbit = Column(String(100), nullable=True)
    predikat = Column(String(100), nullable=True)
    nama_penandatangan = Column(String(150), nullable=True)
    jabatan_penandatangan = Column(String(150), nullable=True)
    unit_penandatangan = Column(String(150), nullable=True)
    id_template = Column(Integer, nullable=True)
    id_dokumen_ttd = Column(Integer, nullable=True, index=True)
    is_revoked = Column(Boolean, default=False)
    deleted_at = Column(DateTime, nullable=True, index=True)
    created_at = Column(DateTime, server_default=func.now())

    pegawai = relationship("Pegawai", back_populates="pelatihan")

    def to_dict(self):
        return {
            "id_pelatihan": self.id_pelatihan,
            "id_pegawai": self.id_pegawai,
            "nid": self.pegawai.nid if self.pegawai else None,
            "nama_lengkap": self.pegawai.nama_lengkap if self.pegawai else None,
            "unit_kerja": self.pegawai.unit_kerja if self.pegawai else None,
            "jabatan": (
                self.pegawai.jabatan.nama_jabatan
                if (self.pegawai and self.pegawai.jabatan) else None
            ),
            "judul_pelatihan": self.judul_pelatihan,
            "penyelenggara": self.penyelenggara,
            "tahun_pelaksanaan": self.tahun_pelaksanaan,
            "tgl_mulai": self.tgl_mulai.isoformat() if self.tgl_mulai else None,
            "tgl_selesai": self.tgl_selesai.isoformat() if self.tgl_selesai else None,
            "file_sertifikat_path": self.file_sertifikat_path,
            "file_pdf_path": self.file_sertifikat_path,
            "file_name": (
                build_download_filename(self.pegawai.nid, self.pegawai.nama_lengkap, self.judul_pelatihan)
                if self.file_sertifikat_path and self.pegawai else None
            ),
            "id_dokumen": self.id_dokumen,
            "has_pdf": bool(self.id_dokumen),
            "is_non_expired": self.is_non_expired,
            "status_masa_berlaku": "NON-EXPIRED",
            "qr_token": self.qr_token,
            "verify_url": f"/verify/cert/{self.qr_token}" if self.qr_token else None,
            "nomor_sertifikat": self.nomor_sertifikat,
            "kota_terbit": self.kota_terbit or "Surabaya",
            "predikat": self.predikat or "Lulus Kompeten",
            "nama_penandatangan": self.nama_penandatangan or "WILLY SISKA",
            "jabatan_penandatangan": self.jabatan_penandatangan or "Director Human Capital",
            "unit_penandatangan": self.unit_penandatangan or "PT PLN Nusantara Power Services",
            "id_template": self.id_template,
            "id_dokumen_ttd": self.id_dokumen_ttd,
            "is_revoked": bool(self.is_revoked),
            "created_at": iso_utc(self.created_at),
        }
