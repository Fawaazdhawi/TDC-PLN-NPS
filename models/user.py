# ============================================================================
# KATEGORI        : DATABASE ORM - AKUN LOGIN & RBAC 4-AKTOR
# FUNGSI          : Model SQLAlchemy tabel users untuk autentikasi SSO berbasis NID,
#                   hashing password bcrypt, soft-delete, dan role RBAC 4-tier.
# CARI            : [CARI: tabel users, verify_password, hash_password, role RBAC, User]
# TITIK UBAH UTAMA: User, verify_password, hash_password, to_dict
# ============================================================================

"""
Model SQLAlchemy: Tabel 'users' (RBAC 5 Aktor)
Aktor: 'admin', 'staff', 'manajemen', 'viewer', 'viewer_all'

Author: Theo Kawalisa Pinem (Database Engineer)
"""

import bcrypt
from sqlalchemy import Column, Integer, String, SmallInteger, DateTime, Enum, ForeignKey, func
from sqlalchemy.orm import relationship, validates
from config.database import Base
from config.timeutil import iso_utc


# Akun login pegawai berbasis username_nid dengan hash bcrypt dan dukungan soft-delete
class User(Base):
    __tablename__ = "users"

    id_user = Column(Integer, primary_key=True, autoincrement=True)
    id_pegawai = Column(Integer, ForeignKey("pegawai.id_pegawai", ondelete="CASCADE"), unique=True, nullable=False)
    username_nid = Column(String(30), unique=True, nullable=False, index=True)
    password_hash = Column(String(255), nullable=False)
    role = Column(Enum("admin", "staff", "manajemen", "viewer", "viewer_all", name="user_role_enum"), default="viewer", nullable=False)
    is_active = Column(SmallInteger, default=1, nullable=False)
    last_login = Column(DateTime, nullable=True)
    deleted_at = Column(DateTime, nullable=True, index=True)
    created_at = Column(DateTime, server_default=func.now())

    pegawai = relationship("Pegawai", back_populates="user")

    @validates("username_nid")
    def _normalize_username_nid(self, _key, value):
        return value.strip().upper() if isinstance(value, str) else value

    def verify_password(self, plain_password: str) -> bool:
        try:
            return bcrypt.checkpw(plain_password.encode("utf-8"), self.password_hash.encode("utf-8"))
        except Exception:
            return False

    @staticmethod
    def hash_password(plain_password: str) -> str:
        return bcrypt.hashpw(plain_password.encode("utf-8"), bcrypt.gensalt(12)).decode("utf-8")

    def to_dict(self):
        return {
            "id_user": self.id_user,
            "id_pegawai": self.id_pegawai,
            "username_nid": self.username_nid,
            "role": self.role,
            "is_active": self.is_active,
            "last_login": iso_utc(self.last_login),
            "nama_lengkap": self.pegawai.nama_lengkap if self.pegawai else None,
            "email_korporat": self.pegawai.email_korporat if self.pegawai else None,
        }
