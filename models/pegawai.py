"""
Model SQLAlchemy: Tabel 'pegawai'
Aturan Bisnis: email_korporat WAJIB (NOT NULL UNIQUE) untuk notifikasi email SMTP.

Author: Theo Kawalisa Pinem (Database Engineer)
"""

from sqlalchemy import Column, Integer, String, SmallInteger, DateTime, ForeignKey, func
from sqlalchemy.orm import relationship
from config.database import Base


class Pegawai(Base):
    __tablename__ = "pegawai"

    id_pegawai = Column(Integer, primary_key=True, index=True, autoincrement=True)
    nid = Column(String(30), unique=True, nullable=False, index=True)
    nama_lengkap = Column(String(150), nullable=False)
    id_jabatan = Column(Integer, ForeignKey("kode_jabatan.id_jabatan"), nullable=False)
    email_korporat = Column(String(150), unique=True, nullable=False, index=True)
    unit_kerja = Column(String(100), nullable=False)
    status_aktif = Column(SmallInteger, default=1, nullable=False)
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    jabatan = relationship("KodeJabatan", back_populates="pegawai")
    user = relationship("User", back_populates="pegawai", uselist=False, cascade="all, delete-orphan")
    sertifikasi = relationship("Sertifikasi", back_populates="pegawai", cascade="all, delete-orphan")
    pelatihan = relationship("Pelatihan", back_populates="pegawai", cascade="all, delete-orphan")

    def to_dict(self):
        return {
            "id_pegawai": self.id_pegawai,
            "nid": self.nid,
            "nama_lengkap": self.nama_lengkap,
            "id_jabatan": self.id_jabatan,
            "kode_jabatan": self.jabatan.kode_jabatan if self.jabatan else None,
            "nama_jabatan": self.jabatan.nama_jabatan if self.jabatan else None,
            "divisi_unit": self.jabatan.divisi_unit if self.jabatan else None,
            "email_korporat": self.email_korporat,
            "unit_kerja": self.unit_kerja,
            "status_aktif": self.status_aktif,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }
