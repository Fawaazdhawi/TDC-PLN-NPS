# ============================================================================
# KATEGORI        : DATABASE ORM - SERTIFIKASI KOMPETENSI PEGAWAI
# FUNGSI          : Model SQLAlchemy tabel sertifikasi beserta kalkulasi status
#                   berlaku berbasis WIB (AKTIF/WARNING/EXPIRED/ALWAYS_ACTIVE).
# CARI            : [CARI: tabel sertifikasi, hitung_status, is_permanent, sisa_hari, Sertifikasi]
# TITIK UBAH UTAMA: Sertifikasi, hitung_status, is_permanent, to_dict
# ============================================================================

"""
Model SQLAlchemy: Tabel 'sertifikasi'
Aturan Bisnis:
- Masa berlaku dinamis (3 atau 5 Tahun)
- Status: AKTIF (> 60 hari), WARNING (<= 60 hari), EXPIRED (< 0 hari)
- Unique Constraint: (id_pegawai, judul_sertifikasi, tahun_sertifikasi)

Author: Theo Kawalisa Pinem (Database Engineer)
"""

from datetime import date, datetime
from sqlalchemy import Column, Integer, String, Date, DateTime, Enum, ForeignKey, Index, UniqueConstraint, func
from sqlalchemy.orm import relationship
from config.database import Base
from config.timeutil import iso_utc
from services.pdf_storage_service import build_download_filename


# Sertifikat kompetensi aktif pegawai dengan pelacakan masa berlaku, SKP, FTP, & soft-delete
class Sertifikasi(Base):
    __tablename__ = "sertifikasi"
    __table_args__ = (
        UniqueConstraint("id_pegawai", "judul_sertifikasi", "tahun_sertifikasi", name="uq_sertifikasi_anti_duplikat"),
        Index("ix_sertifikasi_jenis_pegawai_exp", "id_jenis_sertifikasi", "id_pegawai", "tgl_expired"),
    )

    id_sertifikasi = Column(Integer, primary_key=True, autoincrement=True)
    id_pegawai = Column(Integer, ForeignKey("pegawai.id_pegawai", ondelete="CASCADE"), nullable=False)
    id_jenis_sertifikasi = Column(Integer, ForeignKey("master_jenis_sertifikasi.id_jenis_sertifikasi"), nullable=False)
    nomor_sertifikat = Column(String(100), nullable=False)
    judul_sertifikasi = Column(String(200), nullable=False)
    tahun_sertifikasi = Column(Integer, nullable=False)
    tgl_terbit = Column(Date, nullable=False)
    tgl_expired = Column(Date, nullable=False)
    status_masa_berlaku = Column(Enum("AKTIF", "WARNING", "EXPIRED", name="status_sertifikasi_enum"), default="AKTIF", nullable=False)
    file_pdf_path = Column(String(255), nullable=True)
    # FASE 3: versi PDF aktif (tabel `dokumen`, BYTEA) & jumlah perpanjangan yang sudah terjadi
    id_dokumen = Column(
        Integer,
        ForeignKey("dokumen.id_dokumen", ondelete="SET NULL", name="fk_sertifikasi_id_dokumen"),
        nullable=True,
        index=True,
    )
    perpanjangan_ke = Column(Integer, nullable=False, default=0, server_default="0")
    # FASE 4 (Diskusi 2 TDC & Certificate Manager v3.0): Resource Code, Level SKP 1-9, Peran SKP, Institute Code, Subfolder FTP
    resource_code = Column(String(20), nullable=True, index=True)
    level_skp = Column(String(40), nullable=True)
    peran_skp = Column(String(200), nullable=True)
    institute_code = Column(String(10), nullable=True)
    subfolder_ftp = Column(String(150), nullable=True)
    deleted_at = Column(DateTime, nullable=True, index=True)
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    pegawai = relationship("Pegawai", back_populates="sertifikasi")
    master_jenis = relationship("MasterJenisSertifikasi", back_populates="sertifikasi")
    riwayat = relationship("RiwayatSertifikasi", back_populates="sertifikasi_asal", cascade="all, delete-orphan")

    @staticmethod
    def hitung_status(tgl_exp: date) -> str:
        """
        Hitung status masa berlaku berdasarkan sisa hari terhadap hari ini
        """
        if not tgl_exp or tgl_exp.year >= 9999:
            return "ALWAYS_ACTIVE"
        from config.timeutil import today_wib
        today = today_wib()
        diff_days = (tgl_exp - today).days

        if diff_days < 0:
            return "EXPIRED"
        elif diff_days <= 60:
            return "WARNING"
        else:
            return "AKTIF"

    def is_permanent(self) -> bool:
        if self.master_jenis is not None and int(self.master_jenis.masa_berlaku_tahun) == 0:
            return True
        if self.tgl_expired is not None and self.tgl_expired.year >= 9999:
            return True
        return False

    def hitung_sisa_hari(self):
        if self.is_permanent() or not self.tgl_expired:
            return None
        from config.timeutil import today_wib
        return (self.tgl_expired - today_wib()).days

    def to_dict(self):
        perm = self.is_permanent()
        sisa = None if perm else self.hitung_sisa_hari()
        return {
            "id_sertifikasi": self.id_sertifikasi,
            "id_pegawai": self.id_pegawai,
            "nid": self.pegawai.nid if self.pegawai else None,
            "nama_lengkap": self.pegawai.nama_lengkap if self.pegawai else None,
            "email_korporat": self.pegawai.email_korporat if self.pegawai else None,
            "unit_kerja": self.pegawai.unit_kerja if self.pegawai else None,
            "jabatan": (
                self.pegawai.jabatan.nama_jabatan
                if (self.pegawai and self.pegawai.jabatan) else None
            ),
            "id_jenis_sertifikasi": self.id_jenis_sertifikasi,
            "kode_sertifikasi": self.master_jenis.kode_sertifikasi if self.master_jenis else None,
            "nama_sertifikasi": self.master_jenis.nama_sertifikasi if self.master_jenis else None,
            "masa_berlaku_tahun": 0 if perm else (self.master_jenis.masa_berlaku_tahun if self.master_jenis else None),
            "is_permanent": perm,
            "nomor_sertifikat": self.nomor_sertifikat,
            "judul_sertifikasi": self.judul_sertifikasi,
            "tahun_sertifikasi": self.tahun_sertifikasi,
            "tgl_terbit": self.tgl_terbit.isoformat() if self.tgl_terbit else None,
            "tgl_expired": None if perm else (self.tgl_expired.isoformat() if self.tgl_expired else None),
            "status_masa_berlaku": "ALWAYS_ACTIVE" if perm else self.status_masa_berlaku,
            "sisa_hari": sisa,
            "perpanjangan_ke": int(self.perpanjangan_ke or 0),
            "resource_code": self.resource_code,
            "level_skp": self.level_skp,
            "peran_skp": self.peran_skp,
            "institute_code": self.institute_code,
            "subfolder_ftp": self.subfolder_ftp,
            "id_dokumen": self.id_dokumen,
            "has_pdf": bool(self.id_dokumen),
            "file_pdf_path": self.file_pdf_path,
            "file_name": (
                build_download_filename(self.pegawai.nid, self.pegawai.nama_lengkap, self.judul_sertifikasi or "Sertifikasi")
                if self.file_pdf_path and self.pegawai else None
            ),
            "created_at": iso_utc(self.created_at),
            "updated_at": iso_utc(self.updated_at),
        }
