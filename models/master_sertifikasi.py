# ============================================================================
# KATEGORI        : DATABASE ORM - MASTER JENIS SERTIFIKASI
# FUNGSI          : Model SQLAlchemy tabel master_jenis_sertifikasi yang mengatur
#                   kode sertifikasi dan masa berlaku dinamis (0/1/2/3/4/5 tahun).
# CARI            : [CARI: master_jenis_sertifikasi, masa_berlaku_tahun, chk_masa_berlaku, MasterJenisSertifikasi]
# TITIK UBAH UTAMA: MasterJenisSertifikasi, to_dict
# ============================================================================

"""
Model SQLAlchemy: Tabel 'master_jenis_sertifikasi'
Aturan Bisnis: Menyimpan Kode Sertifikasi dan Masa Berlaku Dinamis (3 atau 5 Tahun).

Author: Theo Kawalisa Pinem (Database Engineer)
"""

from sqlalchemy import Column, Integer, String, SmallInteger, DateTime, func, CheckConstraint
from sqlalchemy.orm import relationship
from config.database import Base
from config.timeutil import iso_utc


# Master kode sertifikasi kompetensi beserta durasi berlaku (0 = selamanya/always active)
class MasterJenisSertifikasi(Base):
    __tablename__ = "master_jenis_sertifikasi"
    __table_args__ = (
        CheckConstraint("masa_berlaku_tahun IN (0, 1, 2, 3, 4, 5)", name="chk_masa_berlaku"),
    )

    id_jenis_sertifikasi = Column(Integer, primary_key=True, autoincrement=True)
    kode_sertifikasi = Column(String(50), unique=True, nullable=False, index=True)
    nama_sertifikasi = Column(String(200), nullable=False)
    masa_berlaku_tahun = Column(SmallInteger, nullable=False)  # 0 (Selamanya / Always Active), 3, atau 5 Tahun
    lembaga_penerbit = Column(String(150), nullable=True)
    kategori_bidang = Column(String(100), nullable=True)
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    sertifikasi = relationship("Sertifikasi", back_populates="master_jenis")

    def to_dict(self):
        return {
            "id_jenis_sertifikasi": self.id_jenis_sertifikasi,
            "kode_sertifikasi": self.kode_sertifikasi,
            "nama_sertifikasi": self.nama_sertifikasi,
            "masa_berlaku_tahun": self.masa_berlaku_tahun,
            "lembaga_penerbit": self.lembaga_penerbit,
            "kategori_bidang": self.kategori_bidang,
            "created_at": iso_utc(self.created_at),
            "updated_at": iso_utc(self.updated_at),
        }
