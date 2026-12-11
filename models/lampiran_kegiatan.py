# ============================================================================
# KATEGORI        : DATABASE ORM - ARSIP LAMPIRAN KEGIATAN (SUBFOLDER FTP)
# FUNGSI          : Model SQLAlchemy untuk dokumen lampiran kegiatan (absensi,
#                   berita acara, rundown, materi, dsb.) yang dikelompokkan per
#                   subfolder_ftp beserta soft-delete dan tautan ke dokumen PDF.
# CARI            : [CARI: lampiran_kegiatan, LampiranKegiatan, subfolder_ftp, id_lampiran]
# TITIK UBAH UTAMA: LampiranKegiatan, to_dict
# ============================================================================

from sqlalchemy import Column, DateTime, ForeignKey, Index, Integer, String, Text, func

from config.database import Base
from config.timeutil import iso_utc


class LampiranKegiatan(Base):
    """Metadata arsip lampiran kegiatan per subfolder_ftp (non-pegawai)."""

    __tablename__ = "lampiran_kegiatan"
    __table_args__ = (
        Index("ix_lampiran_subfolder_deleted", "subfolder_ftp", "deleted_at"),
    )

    id_lampiran = Column(Integer, primary_key=True, autoincrement=True)
    nama_file_asli = Column(String(255), nullable=False)
    kategori_lampiran = Column(String(120), nullable=True)
    subfolder_ftp = Column(String(150), nullable=False, index=True)
    path_ftp_asli = Column(String(500), nullable=True)
    tahun = Column(Integer, nullable=True, index=True)
    jumlah_halaman = Column(Integer, nullable=True)
    keterangan = Column(Text, nullable=True)
    sha256 = Column(String(64), nullable=False, index=True)
    id_dokumen = Column(
        Integer,
        ForeignKey("dokumen.id_dokumen", ondelete="SET NULL", name="fk_lampiran_kegiatan_id_dokumen"),
        nullable=True,
        index=True,
    )
    deleted_at = Column(DateTime, nullable=True, index=True)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now(), nullable=False)

    def to_dict(self):
        return {
            "id_lampiran": self.id_lampiran,
            "nama_file_asli": self.nama_file_asli,
            "kategori_lampiran": self.kategori_lampiran or "",
            "subfolder_ftp": self.subfolder_ftp,
            "path_ftp_asli": self.path_ftp_asli or "",
            "tahun": self.tahun,
            "jumlah_halaman": self.jumlah_halaman,
            "keterangan": self.keterangan or "",
            "sha256": self.sha256,
            "id_dokumen": self.id_dokumen,
            "has_pdf": bool(self.id_dokumen),
            "pdf_url": f"/api/lampiran/{self.id_lampiran}/pdf" if self.id_dokumen else None,
            "deleted_at": iso_utc(self.deleted_at) if self.deleted_at else None,
            "created_at": iso_utc(self.created_at),
            "updated_at": iso_utc(self.updated_at),
        }
