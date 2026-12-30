# ============================================================================
# KATEGORI        : DATABASE ORM - DATA PEGAWAI & MUTASI ELLIPSE
# FUNGSI          : Model SQLAlchemy tabel pegawai dengan normalisasi NID/email,
#                   dukungan soft-delete (deleted_at), serta atribut mutasi SDM.
# CARI            : [CARI: tabel pegawai, soft delete pegawai, email_korporat, tgl_mutasi, Pegawai]
# TITIK UBAH UTAMA: Pegawai, _normalize_nid, _normalize_email, to_dict
# ============================================================================

"""
Model SQLAlchemy: Tabel 'pegawai'
Aturan Bisnis: email_korporat WAJIB (NOT NULL UNIQUE) untuk notifikasi email SMTP.

Author: Theo Kawalisa Pinem (Database Engineer)
"""

from sqlalchemy import Column, Integer, String, SmallInteger, Date, DateTime, ForeignKey, Index, func
from sqlalchemy.orm import relationship, validates
from config.database import Base
from config.timeutil import iso_utc


# Data induk pegawai PLN NPS beserta metadata mutasi SDM dan flag soft-delete kepatuhan
class Pegawai(Base):
    __tablename__ = "pegawai"
    __table_args__ = (
        Index("ix_pegawai_unit_deleted_jabatan", "unit_kerja", "deleted_at", "id_jabatan"),
    )

    id_pegawai = Column(Integer, primary_key=True, autoincrement=True)
    nid = Column(String(30), unique=True, nullable=False, index=True)
    nama_lengkap = Column(String(150), nullable=False)
    id_jabatan = Column(Integer, ForeignKey("kode_jabatan.id_jabatan"), nullable=False)
    email_korporat = Column(String(150), unique=True, nullable=False, index=True)
    unit_kerja = Column(String(100), nullable=False)
    status_aktif = Column(SmallInteger, default=1, nullable=False)
    # FASE 3: hapus pegawai = soft delete (data sertifikat & riwayat tetap ada untuk audit)
    deleted_at = Column(DateTime, nullable=True, index=True)
    # Lineage penggabungan NON-NID-* -> pegawai NID resmi (nullable, SET NULL bila target dihapus permanen)
    merged_into_pegawai_id = Column(
        Integer,
        ForeignKey("pegawai.id_pegawai", ondelete="SET NULL", name="fk_pegawai_merged_into_pegawai_id"),
        nullable=True,
        index=True,
    )
    # FASE 4: Metadata Data Master SDM (Ellipse) & Mutasi Pegawai
    tgl_mutasi = Column(Date, nullable=True)
    direktorat = Column(String(150), nullable=True)
    subdit = Column(String(150), nullable=True)
    fungsi = Column(String(150), nullable=True)
    jenjang = Column(String(80), nullable=True)
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    jabatan = relationship("KodeJabatan", back_populates="pegawai")
    user = relationship("User", back_populates="pegawai", uselist=False, cascade="all, delete-orphan")
    sertifikasi = relationship("Sertifikasi", back_populates="pegawai", cascade="all, delete-orphan")
    pelatihan = relationship("Pelatihan", back_populates="pegawai", cascade="all, delete-orphan")

    @validates("nid")
    def _normalize_nid(self, _key, value):
        return value.strip().upper() if isinstance(value, str) else value

    @validates("email_korporat")
    def _normalize_email(self, _key, value):
        if not isinstance(value, str):
            return value
        from services.nid_utils import normalize_email_address
        return normalize_email_address(value, nid=self.nid)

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
            "tgl_mutasi": self.tgl_mutasi.isoformat() if self.tgl_mutasi else None,
            "direktorat": self.direktorat,
            "subdit": self.subdit,
            "fungsi": self.fungsi,
            "jenjang": self.jenjang,
            "merged_into_pegawai_id": self.merged_into_pegawai_id,
            "is_deleted": self.deleted_at is not None,
            "created_at": iso_utc(self.created_at),
            "updated_at": iso_utc(self.updated_at),
        }
