"""
Model SQLAlchemy: Tabel 'profile_change_requests'
Antrean pengajuan perubahan profil mandiri (email, nama lengkap, NID/username)
oleh pegawai/pengguna dari semua role sebelum disetujui Admin TDC.
"""

from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import validates

from config.database import Base
from config.timeutil import iso_utc
from services.nid_utils import is_placeholder_email


class ProfileChangeRequest(Base):
    """Pengajuan perubahan profil mandiri (menunggu persetujuan Admin TDC)."""

    __tablename__ = "profile_change_requests"

    id = Column(Integer, primary_key=True, autoincrement=True)
    id_user = Column(Integer, ForeignKey("users.id_user", ondelete="CASCADE"), nullable=False, index=True)
    id_pegawai = Column(Integer, ForeignKey("pegawai.id_pegawai", ondelete="CASCADE"), nullable=False, index=True)
    current_nid = Column(String(30), nullable=False)
    current_nama = Column(String(150), nullable=False)
    current_email = Column(String(150), nullable=True)
    requested_nid = Column(String(30), nullable=True)
    requested_nama = Column(String(150), nullable=True)
    requested_email = Column(String(150), nullable=True)
    alasan = Column(Text, nullable=True)
    status = Column(String(20), nullable=False, default="pending", index=True)
    catatan_admin = Column(Text, nullable=True)
    reviewed_by = Column(String(50), nullable=True)
    reviewed_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now(), nullable=False)

    @validates("current_nid", "requested_nid")
    def _normalize_nid(self, _key, value):
        if value is None:
            return None
        s = str(value).strip().upper()
        return s or None

    @validates("current_email", "requested_email")
    def _normalize_email(self, _key, value):
        if value is None:
            return None
        s = str(value).strip().lower()
        return s or None

    def to_dict(self):
        cur_em = self.current_email or ""
        return {
            "id": self.id,
            "id_user": self.id_user,
            "id_pegawai": self.id_pegawai,
            "current_nid": self.current_nid,
            "current_nama": self.current_nama,
            "current_email": "" if is_placeholder_email(cur_em) else cur_em,
            "requested_nid": self.requested_nid or "",
            "requested_nama": self.requested_nama or "",
            "requested_email": self.requested_email or "",
            "alasan": self.alasan or "",
            "status": self.status,
            "catatan_admin": self.catatan_admin or "",
            "reviewed_by": self.reviewed_by or "",
            "reviewed_at": iso_utc(self.reviewed_at),
            "created_at": iso_utc(self.created_at),
            "updated_at": iso_utc(self.updated_at),
        }
