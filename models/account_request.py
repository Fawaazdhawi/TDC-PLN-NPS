"""
Model SQLAlchemy: Tabel 'account_requests'
Antrean permintaan pembuatan akun baru (menunggu persetujuan Admin TDC).
"""

from sqlalchemy import Column, DateTime, Integer, String, Text, func
from sqlalchemy.orm import validates

from config.database import Base
from config.timeutil import iso_utc


class AccountRequest(Base):
    """Permintaan pembuatan akun baru sebelum disetujui atau ditolak Admin."""

    __tablename__ = "account_requests"

    id = Column(Integer, primary_key=True, autoincrement=True)
    nid = Column(String(30), nullable=False, index=True)
    fullname = Column(String(120), nullable=False)
    email = Column(String(150), nullable=False, index=True)
    unit_kerja = Column(String(120), nullable=True)
    password_hash = Column(String(255), nullable=False)
    requested_role = Column(String(20), nullable=False, default="viewer")
    status = Column(String(20), nullable=False, default="pending", index=True)
    catatan_admin = Column(Text, nullable=True)
    reviewed_by = Column(String(50), nullable=True)
    reviewed_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now(), nullable=False)

    @validates("nid")
    def _normalize_nid(self, _key, value):
        return value.strip().upper() if isinstance(value, str) else value

    def to_dict(self):
        return {
            "id": self.id,
            "nid": self.nid,
            "fullname": self.fullname,
            "email": self.email,
            "unit_kerja": self.unit_kerja or "",
            "requested_role": self.requested_role,
            "status": self.status,
            "catatan_admin": self.catatan_admin or "",
            "reviewed_by": self.reviewed_by or "",
            "reviewed_at": iso_utc(self.reviewed_at),
            "created_at": iso_utc(self.created_at),
        }
