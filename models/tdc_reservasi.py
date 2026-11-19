"""
Model SQLAlchemy Terpadu: Domain Manajemen TDC (Schema `reservasi` di PostgreSQL)
Menghindari bentrok tabel `users` milik Monitoring Sertifikat (`public.users`)
dan menyediakan jembatan RBAC lintas-modul (`PortalUserAccess`).
"""

from datetime import datetime
from sqlalchemy import Column, Integer, SmallInteger, String, Text, DateTime, LargeBinary, func
from sqlalchemy.orm import deferred
from config.database import Base

_RESERVASI_TABLE_ARGS = {"schema": "reservasi"}


class Room(Base):
    __tablename__ = "room"
    __table_args__ = _RESERVASI_TABLE_ARGS

    room_id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    room_nama = Column(String(255), nullable=False)
    room_kapasitas = Column(String(100), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class Agenda(Base):
    __tablename__ = "agenda"
    __table_args__ = _RESERVASI_TABLE_ARGS

    agenda_id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    agenda_kode = Column(String(50), nullable=True, index=True)
    agenda_nama = Column(String(255), nullable=False)
    agenda_detail = Column(Text, nullable=True)
    agenda_tempat = Column(String(100), nullable=False)  # ID room (str) atau nama room
    tgl_agenda = Column(String(50), nullable=False, index=True)
    tgl_selesai = Column(String(50), nullable=True)
    waktu = Column(String(20), nullable=True)
    waktu_selesai = Column(String(20), nullable=True)
    jenis_agenda = Column(Integer, default=0, index=True)  # 0=Pending, 1=Approved, 2=Rejected
    agenda_pic_nama = Column(String(255), nullable=True)
    agenda_pic_kontak = Column(String(100), nullable=True)
    agenda_pic_email = Column(String(255), nullable=True)
    agenda_pic_nid = Column(String(50), nullable=True, index=True)
    user_id = Column(Integer, default=1, nullable=False, index=True)  # Mengacu ke public.users.id_user
    id_jadwal_pelatihan = Column(Integer, nullable=True, index=True)  # Jembatan opsional -> public.jadwal_pelatihan_mingguan.id_jadwal
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class Slideshow(Base):
    __tablename__ = "slideshow"
    __table_args__ = _RESERVASI_TABLE_ARGS

    slideshow_id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    title_slide = Column(String(255), nullable=True)
    deskripsi_slide = Column(Text, nullable=True)
    image_slide = Column(String(255), nullable=True)
    status = Column(Integer, default=1)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class SlideshowMedia(Base):
    """Penyimpanan gambar carousel di PostgreSQL (stateless cloud-safe fallback untuk Vercel)."""
    __tablename__ = "slideshow_media"
    __table_args__ = _RESERVASI_TABLE_ARGS

    media_id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    filename = Column(String(255), unique=True, nullable=False, index=True)
    mime_type = Column(String(100), nullable=False, default="image/jpeg")
    isi = deferred(Column(LargeBinary, nullable=False))
    ukuran = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime, default=datetime.utcnow)


class Setting(Base):
    __tablename__ = "settings"
    __table_args__ = _RESERVASI_TABLE_ARGS

    setting_id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    setting_group = Column(String(100), nullable=True)
    setting_variable = Column(String(100), nullable=False, index=True)
    setting_value = Column(Text, nullable=True)
    setting_description = Column(String(255), nullable=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class Page(Base):
    __tablename__ = "pages"
    __table_args__ = _RESERVASI_TABLE_ARGS

    page_id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    page_title = Column(String(255), nullable=False)
    page_title_en = Column(String(255), nullable=True)
    page_body = Column(Text, nullable=True)
    page_body_en = Column(Text, nullable=True)
    active = Column(Integer, default=1)
    slug = Column(String(100), unique=True, index=True, nullable=False)
    user_id = Column(Integer, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class PortalUserAccess(Base):
    """
    Pemetaan hak akses lintas-modul antara Website Monitoring (`public.users.role`)
    dan Portal Manajemen TDC (`reservasi_role`).
    Mendukung skenario peran fleksibel: Admin di semua modul, Admin di salah satu,
    Staff operasional approval reservasi, Manajemen analitik read-only, atau Viewer.
    """
    __tablename__ = "portal_user_access"
    __table_args__ = _RESERVASI_TABLE_ARGS

    id_access = Column(Integer, primary_key=True, index=True, autoincrement=True)
    id_user = Column(Integer, unique=True, nullable=False, index=True)
    username_nid = Column(String(30), unique=True, nullable=False, index=True)
    reservasi_role = Column(String(20), nullable=False, default="viewer")  # admin | staff | manajemen | viewer
    can_approve_reservasi = Column(SmallInteger, nullable=False, default=0)
    can_manage_master = Column(SmallInteger, nullable=False, default=0)
    catatan_skenario = Column(String(200), nullable=True)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())
