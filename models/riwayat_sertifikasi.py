# ============================================================================
# KATEGORI        : DATABASE ORM - ARSIP RIWAYAT SERTIFIKASI
# FUNGSI          : Model SQLAlchemy tabel riwayat_sertifikasi untuk menyimpan
#                   periode sertifikat lama dan tautan dokumen saat perpanjangan.
# CARI            : [CARI: riwayat_sertifikasi, arsip sertifikat lama, perpanjangan_ke, RiwayatSertifikasi]
# TITIK UBAH UTAMA: RiwayatSertifikasi, to_dict
# ============================================================================

"""
Model SQLAlchemy: Tabel 'riwayat_sertifikasi'
Aturan Bisnis: Menyimpan arsip sertifikat & PDF lama saat perpanjangan agar histori TIDAK HILANG (stay).

Author: Theo Kawalisa Pinem (Database Engineer)
"""

from sqlalchemy import Column, Integer, String, Date, DateTime, ForeignKey, Index, func
from sqlalchemy.orm import relationship
from config.database import Base
from config.timeutil import iso_utc


# Arsip sertifikat periode terdahulu agar jejak audit dan dokumen PDF lama tetap utuh
class RiwayatSertifikasi(Base):
    __tablename__ = "riwayat_sertifikasi"
    __table_args__ = (
        Index("ix_riwayat_id_pegawai", "id_pegawai"),
    )

    id_riwayat = Column(Integer, primary_key=True, autoincrement=True)
    id_sertifikasi_asal = Column(Integer, ForeignKey("sertifikasi.id_sertifikasi", ondelete="CASCADE"), nullable=False)
    id_pegawai = Column(Integer, ForeignKey("pegawai.id_pegawai", ondelete="CASCADE"), nullable=False)
    id_jenis_sertifikasi = Column(
        Integer,
        ForeignKey("master_jenis_sertifikasi.id_jenis_sertifikasi", ondelete="RESTRICT", name="fk_riwayat_id_jenis_sertifikasi"),
        nullable=False,
    )
    nomor_sertifikat_lama = Column(String(100), nullable=False)
    judul_sertifikasi_lama = Column(String(200), nullable=False)
    tahun_sertifikasi_lama = Column(Integer, nullable=False)
    tgl_terbit_lama = Column(Date, nullable=False)
    tgl_expired_lama = Column(Date, nullable=False)
    file_pdf_lama_path = Column(String(255), nullable=True)
    # FASE 3: PDF periode lama menunjuk ke versi dokumen yang TIDAK pernah ditimpa
    id_dokumen = Column(Integer, nullable=True, index=True)
    perpanjangan_ke = Column(Integer, nullable=False, default=0, server_default="0")
    # FASE 4: Metadata Certificate Manager v3.0 periode lama
    resource_code = Column(String(20), nullable=True, index=True)
    level_skp = Column(String(40), nullable=True)
    peran_skp = Column(String(200), nullable=True)
    institute_code = Column(String(10), nullable=True)
    subfolder_ftp = Column(String(150), nullable=True)
    archived_at = Column(DateTime, server_default=func.now())
    archived_by_user = Column(Integer, nullable=True)

    sertifikasi_asal = relationship("Sertifikasi", back_populates="riwayat")

    def to_dict(self):
        return {
            "id_riwayat": self.id_riwayat,
            "id_sertifikasi_asal": self.id_sertifikasi_asal,
            "id_pegawai": self.id_pegawai,
            "id_jenis_sertifikasi": self.id_jenis_sertifikasi,
            "nomor_sertifikat_lama": self.nomor_sertifikat_lama,
            "judul_sertifikasi_lama": self.judul_sertifikasi_lama,
            "tahun_sertifikasi_lama": self.tahun_sertifikasi_lama,
            "tgl_terbit_lama": self.tgl_terbit_lama.isoformat() if self.tgl_terbit_lama else None,
            "tgl_expired_lama": self.tgl_expired_lama.isoformat() if self.tgl_expired_lama else None,
            "file_pdf_lama_path": self.file_pdf_lama_path,
            "id_dokumen": self.id_dokumen,
            "has_pdf": bool(self.id_dokumen),
            "perpanjangan_ke": int(self.perpanjangan_ke or 0),
            "resource_code": self.resource_code,
            "level_skp": self.level_skp,
            "peran_skp": self.peran_skp,
            "institute_code": self.institute_code,
            "subfolder_ftp": self.subfolder_ftp,
            "archived_at": iso_utc(self.archived_at),
        }
