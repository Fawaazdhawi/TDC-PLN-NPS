"""
Model SQLAlchemy: Tabel 'pelatihan'
Aturan Bisnis: Pelatihan biasa TIDAK MEMILIKI EXPIRED (is_non_expired = 1).
Unique Constraint: (id_pegawai, judul_pelatihan, tahun_pelaksanaan)

Author: Theo Kawalisa Pinem (Database Engineer)
"""

from sqlalchemy import Column, Integer, String, Date, DateTime, SmallInteger, ForeignKey, UniqueConstraint, func
from sqlalchemy.orm import relationship
from config.database import Base
from config.timeutil import iso_utc
from services.pdf_storage_service import build_download_filename


class Pelatihan(Base):
    __tablename__ = "pelatihan"
    __table_args__ = (
        UniqueConstraint("id_pegawai", "judul_pelatihan", "tahun_pelaksanaan", name="uq_pelatihan_anti_duplikat"),
    )

    id_pelatihan = Column(Integer, primary_key=True, index=True, autoincrement=True)
    id_pegawai = Column(Integer, ForeignKey("pegawai.id_pegawai", ondelete="CASCADE"), nullable=False)
    judul_pelatihan = Column(String(200), nullable=False)
    penyelenggara = Column(String(150), nullable=True)
    tahun_pelaksanaan = Column(Integer, nullable=False)
    tgl_mulai = Column(Date, nullable=True)
    tgl_selesai = Column(Date, nullable=True)
    file_sertifikat_path = Column(String(255), nullable=True)
    id_dokumen = Column(Integer, nullable=True, index=True)  # FASE 3: PDF bukti di tabel `dokumen`
    is_non_expired = Column(SmallInteger, default=1, nullable=False)  # Selalu 1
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
            "created_at": iso_utc(self.created_at),
        }
