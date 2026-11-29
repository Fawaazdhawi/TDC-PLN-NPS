# ============================================================================
# KATEGORI        : DATABASE ORM - MASTER KODE JABATAN
# FUNGSI          : Model SQLAlchemy tabel kode_jabatan sebagai referensi jabatan
#                   struktural dan divisi/unit pegawai pada modul Monitoring.
# CARI            : [CARI: kode_jabatan, master jabatan, KodeJabatan]
# TITIK UBAH UTAMA: KodeJabatan, to_dict
# ============================================================================

"""
Model SQLAlchemy: Tabel 'kode_jabatan'
Aturan Bisnis: Hanya Role 'admin' (Admin TDC) yang memiliki hak akses CRUD.

Author: Theo Kawalisa Pinem (Database Engineer)
"""

from sqlalchemy import Column, Integer, String, DateTime, func
from sqlalchemy.orm import relationship
from config.database import Base
from config.timeutil import iso_utc


# Master referensi kode jabatan dan unit struktural pegawai (dikelola Admin TDC)
class KodeJabatan(Base):
    __tablename__ = "kode_jabatan"

    id_jabatan = Column(Integer, primary_key=True, autoincrement=True)
    kode_jabatan = Column(String(30), unique=True, nullable=False, index=True)
    nama_jabatan = Column(String(120), nullable=False)
    divisi_unit = Column(String(100), nullable=False)
    level_struktural = Column(String(50), nullable=True)
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    pegawai = relationship("Pegawai", back_populates="jabatan")

    def to_dict(self):
        return {
            "id_jabatan": self.id_jabatan,
            "kode_jabatan": self.kode_jabatan,
            "nama_jabatan": self.nama_jabatan,
            "divisi_unit": self.divisi_unit,
            "level_struktural": self.level_struktural,
            "created_at": iso_utc(self.created_at),
            "updated_at": iso_utc(self.updated_at),
        }
