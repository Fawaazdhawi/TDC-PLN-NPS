# ============================================================================
# KATEGORI        : DATABASE ORM - PORTAL MANAJEMEN TDC (SCHEMA RESERVASI)
# FUNGSI          : Definisi 10 model tabel skema reservasi (Room, Agenda,
#                   PresensiPeserta/Media, Slideshow/Media, Setting, Page,
#                   PortalUserAccess, dan EmailLogReservasi).
# CARI            : [CARI: schema reservasi, Room, Agenda, PresensiPeserta, PresensiMedia, PortalUserAccess, EmailLogReservasi]
# TITIK UBAH UTAMA: Room, Agenda, PresensiPeserta, PresensiMedia, Setting, Page, PortalUserAccess, EmailLogReservasi
# ============================================================================

"""
Model SQLAlchemy Terpadu: Domain Manajemen TDC (Schema `reservasi` di PostgreSQL)
Menghindari bentrok tabel `users` milik Monitoring Sertifikat (`public.users`)
dan menyediakan jembatan RBAC lintas-modul (`PortalUserAccess`).
"""

from sqlalchemy import (
    Column,
    Integer,
    SmallInteger,
    String,
    Text,
    DateTime,
    LargeBinary,
    ForeignKey,
    Index,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import deferred, validates
from config.database import Base
from config.timeutil import now_utc_naive

_RESERVASI_TABLE_ARGS = {"schema": "reservasi"}


# Master ruangan TDC beserta kapasitas, lantai, kategori, dan fasilitas
class Room(Base):
    __tablename__ = "room"
    __table_args__ = _RESERVASI_TABLE_ARGS

    room_id = Column(Integer, primary_key=True, autoincrement=True)
    room_nama = Column(String(255), nullable=False)
    room_kapasitas = Column(String(100), nullable=True)
    room_lantai = Column(String(20), nullable=True, default="1")
    room_kategori = Column(String(100), nullable=True, default="Kelas & Auditorium")
    room_lokasi = Column(String(255), nullable=True)
    room_gambar = Column(String(500), nullable=True)
    room_warna = Column(String(20), nullable=True)
    room_fasilitas = Column(Text, nullable=True)
    created_at = Column(DateTime, default=now_utc_naive)
    updated_at = Column(DateTime, default=now_utc_naive, onupdate=now_utc_naive)


# Agenda reservasi ruangan, status persetujuan (0/1/2), bridge pelatihan, & token presensi QR
class Agenda(Base):
    __tablename__ = "agenda"
    __table_args__ = (
        Index("ix_agenda_tempat_status_tgl", "agenda_tempat", "jenis_agenda", "tgl_agenda", "tgl_selesai"),
        Index("ix_agenda_pic_email_created", "agenda_pic_email", "created_at"),
        _RESERVASI_TABLE_ARGS,
    )

    agenda_id = Column(Integer, primary_key=True, autoincrement=True)
    agenda_kode = Column(String(50), unique=True, nullable=True)
    agenda_nama = Column(String(255), nullable=False)
    agenda_detail = Column(Text, nullable=True)
    agenda_tempat = Column(String(100), nullable=False)  # ID room (str) atau nama room (legacy-compatible)
    room_id = Column(
        Integer,
        ForeignKey("reservasi.room.room_id", ondelete="SET NULL", name="fk_agenda_room_id"),
        nullable=True,
        index=True,
    )
    tgl_agenda = Column(String(50), nullable=False, index=True)
    tgl_selesai = Column(String(50), nullable=True)
    waktu = Column(String(20), nullable=True)
    waktu_selesai = Column(String(20), nullable=True)
    jenis_agenda = Column(Integer, default=0, index=True)  # 0=Pending, 1=Approved, 2=Rejected
    agenda_pic_nama = Column(String(255), nullable=True)
    agenda_pic_kontak = Column(String(100), nullable=True)
    agenda_pic_email = Column(String(255), nullable=True)
    agenda_pic_nid = Column(String(50), nullable=True, index=True)
    kategori_pemohon = Column(String(20), nullable=False, default="INTERNAL", server_default="INTERNAL", index=True)
    agenda_pic_instansi = Column(String(150), nullable=True)
    user_id = Column(Integer, default=1, nullable=False, index=True)  # Mengacu ke public.users.id_user
    id_jadwal_pelatihan = Column(Integer, unique=True, nullable=True)  # Jembatan 1:1 -> public.jadwal_pelatihan_mingguan.id_jadwal
    presensi_token = Column(String(64), unique=True, nullable=True)
    presensi_wajib_foto = Column(SmallInteger, default=0, nullable=False)  # 0=Opsional, 1=Wajib
    presensi_token_created_at = Column(DateTime, nullable=True)
    estimasi_peserta = Column(Integer, nullable=True)
    created_at = Column(DateTime, default=now_utc_naive)
    updated_at = Column(DateTime, default=now_utc_naive, onupdate=now_utc_naive)

    @validates("agenda_kode", "agenda_pic_nid")
    def _normalize_upper_keys(self, _key, value):
        return value.strip().upper() if isinstance(value, str) else value

    @validates("agenda_pic_email")
    def _normalize_pic_email(self, _key, value):
        return value.strip().lower() if isinstance(value, str) else value

    @validates("kategori_pemohon")
    def _normalize_kategori_pemohon(self, _key, value):
        if isinstance(value, str) and value.strip().upper() == "EKSTERNAL":
            return "EKSTERNAL"
        return "INTERNAL"


class PresensiPeserta(Base):
    """Daftar hadir peserta per agenda & tanggal pelaksanaan (WIB)."""
    __tablename__ = "presensi_peserta"
    __table_args__ = (
        UniqueConstraint("agenda_id", "tgl_presensi", "email_norm", name="uq_presensi_agenda_tgl_email"),
        UniqueConstraint("agenda_id", "tgl_presensi", "nid_norm", name="uq_presensi_agenda_tgl_nid"),
        Index("ix_presensi_agenda_tgl", "agenda_id", "tgl_presensi"),
        _RESERVASI_TABLE_ARGS,
    )

    presensi_id = Column(Integer, primary_key=True, autoincrement=True)
    agenda_id = Column(Integer, ForeignKey("reservasi.agenda.agenda_id", ondelete="CASCADE"), nullable=False, index=True)
    tgl_presensi = Column(String(20), nullable=False, index=True)  # YYYY-MM-DD (WIB)
    nama_lengkap = Column(String(255), nullable=False)
    nid = Column(String(50), nullable=False)                       # "EKSTERNAL" bila eksternal kosong
    nid_norm = Column(String(50), nullable=True, index=True)       # UPPER(nid) jika PLN; NULL jika eksternal
    is_eksternal = Column(SmallInteger, default=0, nullable=False) # 0=PLN, 1=Eksternal/Non-PLN
    unit_bidang = Column(String(255), nullable=False)
    unit_kerja = Column(String(150), nullable=True)
    jabatan = Column(String(150), nullable=True)
    asal_instansi = Column(String(200), nullable=True)
    email = Column(String(255), nullable=False)
    email_norm = Column(String(255), nullable=False, index=True)   # lower(strip(email))
    no_hp = Column(String(50), nullable=False)
    has_foto = Column(SmallInteger, default=0, nullable=False)     # 1 jika foto aktif tersedia
    foto_mime = Column(String(60), nullable=True)
    foto_size_bytes = Column(Integer, default=0, nullable=False)
    foto_purged_at = Column(DateTime, nullable=True)
    foto_purged_by = Column(String(100), nullable=True)            # NID/nama operator atau "CRON_RETENTION"
    has_ttd = Column(SmallInteger, default=0, server_default="0", nullable=False)
    ttd_mime = Column(String(60), nullable=True)
    ttd_size_bytes = Column(Integer, default=0, server_default="0", nullable=False)
    submitted_ip = Column(String(64), nullable=True)
    user_agent = Column(String(255), nullable=True)
    submitted_at = Column(DateTime, default=now_utc_naive, nullable=False, index=True)


class PresensiMedia(Base):
    """Penyimpanan biner foto & tanda tangan presensi (terpisah, deferred, pluggable storage_backend)."""
    __tablename__ = "presensi_media"
    __table_args__ = (
        UniqueConstraint("presensi_id", "jenis_media", name="uq_presensi_media_peserta_jenis"),
        _RESERVASI_TABLE_ARGS,
    )

    media_id = Column(Integer, primary_key=True, autoincrement=True)
    presensi_id = Column(
        Integer,
        ForeignKey("reservasi.presensi_peserta.presensi_id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    agenda_id = Column(
        Integer,
        ForeignKey("reservasi.agenda.agenda_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    jenis_media = Column(String(20), nullable=False, default="foto", server_default="foto")
    storage_backend = Column(String(40), nullable=False, default="database_bytea")
    storage_key = Column(String(500), nullable=False)
    mime_type = Column(String(60), nullable=False, default="image/webp")
    ukuran_bytes = Column(Integer, nullable=False, default=0)
    isi = deferred(Column(LargeBinary, nullable=True))  # Diisi saat storage_backend == "database_bytea"
    created_at = Column(DateTime, default=now_utc_naive, nullable=False)


class Slideshow(Base):
    __tablename__ = "slideshow"
    __table_args__ = _RESERVASI_TABLE_ARGS

    slideshow_id = Column(Integer, primary_key=True, autoincrement=True)
    title_slide = Column(String(255), nullable=True)
    deskripsi_slide = Column(Text, nullable=True)
    image_slide = Column(String(255), nullable=True)
    status = Column(Integer, default=1)
    created_at = Column(DateTime, default=now_utc_naive)
    updated_at = Column(DateTime, default=now_utc_naive, onupdate=now_utc_naive)


class SlideshowMedia(Base):
    """Penyimpanan gambar carousel di PostgreSQL (stateless cloud-safe fallback untuk Vercel)."""
    __tablename__ = "slideshow_media"
    __table_args__ = _RESERVASI_TABLE_ARGS

    media_id = Column(Integer, primary_key=True, autoincrement=True)
    filename = Column(String(255), unique=True, nullable=False)
    mime_type = Column(String(100), nullable=False, default="image/jpeg")
    isi = deferred(Column(LargeBinary, nullable=False))
    ukuran = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime, default=now_utc_naive)


# Pengaturan CMS key-value portal TDC (kontak 01-04, SMTP/OAuth terenkripsi, & info publik)
class Setting(Base):
    __tablename__ = "settings"
    __table_args__ = _RESERVASI_TABLE_ARGS

    setting_id = Column(Integer, primary_key=True, autoincrement=True)
    setting_group = Column(String(100), nullable=True)
    setting_variable = Column(String(100), unique=True, nullable=False)
    setting_value = Column(Text, nullable=True)
    setting_description = Column(String(255), nullable=True)
    updated_at = Column(DateTime, default=now_utc_naive, onupdate=now_utc_naive)


# Halaman konten statis/dinamis CMS (dibersihkan nh3/DOMPurify)
class Page(Base):
    __tablename__ = "pages"
    __table_args__ = _RESERVASI_TABLE_ARGS

    page_id = Column(Integer, primary_key=True, autoincrement=True)
    page_title = Column(String(255), nullable=False)
    page_title_en = Column(String(255), nullable=True)
    page_body = Column(Text, nullable=True)
    page_body_en = Column(Text, nullable=True)
    active = Column(Integer, default=1)
    slug = Column(String(100), unique=True, nullable=False)
    user_id = Column(Integer, nullable=True)
    created_at = Column(DateTime, default=now_utc_naive)
    updated_at = Column(DateTime, default=now_utc_naive, onupdate=now_utc_naive)


class PortalUserAccess(Base):
    """
    Pemetaan hak akses lintas-modul antara Website Monitoring (`public.users.role`)
    dan Portal Manajemen TDC (`reservasi_role`).
    Mendukung skenario peran fleksibel: Admin di semua modul, Admin di salah satu,
    Staff operasional approval reservasi, Manajemen analitik read-only, atau Viewer.
    """
    __tablename__ = "portal_user_access"
    __table_args__ = _RESERVASI_TABLE_ARGS

    id_access = Column(Integer, primary_key=True, autoincrement=True)
    id_user = Column(
        Integer,
        ForeignKey("users.id_user", ondelete="CASCADE", name="fk_portal_user_access_id_user"),
        unique=True,
        nullable=False,
    )
    username_nid = Column(String(30), unique=True, nullable=False)
    reservasi_role = Column(String(20), nullable=False, default="viewer")  # admin | staff | manajemen | viewer
    can_approve_reservasi = Column(SmallInteger, nullable=False, default=0)
    can_manage_master = Column(SmallInteger, nullable=False, default=0)
    catatan_skenario = Column(String(200), nullable=True)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    @validates("username_nid")
    def _normalize_portal_nid(self, _key, value):
        return value.strip().upper() if isinstance(value, str) else value


class EmailLogReservasi(Base):
    """Audit trail & DLQ pengiriman email notifikasi modul Manajemen TDC / Reservasi."""
    __tablename__ = "email_log_reservasi"
    __table_args__ = (
        Index("ix_email_log_reservasi_status_created", "status_kirim", "created_at"),
        _RESERVASI_TABLE_ARGS,
    )

    id_log = Column(Integer, primary_key=True, autoincrement=True)
    agenda_id = Column(
        Integer,
        ForeignKey("reservasi.agenda.agenda_id", ondelete="SET NULL", name="fk_email_log_reservasi_agenda_id"),
        nullable=True,
        index=True,
    )
    jenis_email = Column(String(50), nullable=False)  # booking_created | booking_approved | booking_rejected | contact | test
    email_tujuan = Column(String(255), nullable=False)
    subjek = Column(String(255), nullable=False)
    transport = Column(String(30), nullable=False, default="smtp", server_default="smtp")
    status_kirim = Column(String(20), nullable=False, default="PENDING", server_default="PENDING")  # SENT | FAILED | PENDING
    retry_count = Column(Integer, nullable=False, default=0, server_default="0")
    pesan_error = Column(Text, nullable=True)
    created_at = Column(DateTime, default=now_utc_naive, nullable=False)
    sent_at = Column(DateTime, nullable=True)


class TdcTrainingCatalog(Base):
    """Katalog resmi program pelatihan TDC (durasi, materi/silabus, & catatan per kategori)."""
    __tablename__ = "tdc_training_catalog"
    __table_args__ = (
        Index("ix_tdc_training_catalog_kategori_active", "kategori", "is_active"),
        _RESERVASI_TABLE_ARGS,
    )

    catalog_id = Column(Integer, primary_key=True, autoincrement=True)
    kategori = Column(String(80), nullable=False, index=True)
    kategori_fokus = Column(String(255), nullable=True)
    kategori_durasi_ringkas = Column(String(60), nullable=True)
    kategori_deskripsi = Column(Text, nullable=True)
    nama_pelatihan = Column(String(255), nullable=False, index=True)
    durasi = Column(String(60), nullable=False)
    durasi_hari = Column(Integer, nullable=True)
    materi = Column(Text, nullable=True)
    catatan = Column(Text, nullable=True)
    urutan = Column(Integer, nullable=False, default=0, server_default="0")
    is_active = Column(SmallInteger, nullable=False, default=1, server_default="1")
    created_at = Column(DateTime, default=now_utc_naive)
    updated_at = Column(DateTime, default=now_utc_naive, onupdate=now_utc_naive)
