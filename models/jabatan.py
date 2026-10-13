"""
Model SQLAlchemy: Tabel 'kode_jabatan'
Aturan Bisnis: Hanya Role 'admin' (Admin TDC) yang memiliki hak akses CRUD.

Author: Theo Kawalisa Pinem (Database Engineer)
"""

from sqlalchemy import Column, Integer, String, DateTime, func
from sqlalchemy.orm import relationship
from config.database import Base


class KodeJabatan(Base):
    __tablename__ = "kode_jabatan"

    id_jabatan = Column(Integer, primary_key=True, index=True, autoincrement=True)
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
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }
