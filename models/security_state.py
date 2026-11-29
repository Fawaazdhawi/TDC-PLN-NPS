# ============================================================================
# KATEGORI        : DATABASE ORM - STATE KEAMANAN & RATE LIMIT
# FUNGSI          : Model tabel sys_security_state dan sys_rate_limit untuk
#                   penyimpanan JWT JTI revocation, token HitL, dan rate limit DB.
# CARI            : [CARI: sys_security_state, sys_rate_limit, SecurityState, SecurityRateLimit, JTI revoke]
# TITIK UBAH UTAMA: SecurityState, SecurityRateLimit
# ============================================================================

"""
Model SQLAlchemy untuk Persistent Security State & Distributed Rate Limiting (Free-Tier Ready).
Berfungsi di Neon PostgreSQL maupun SQLite tanpa biaya eksternal Redis,
dengan abstraksi plug-in agar tinggal beralih ke Redis saat skala enterprise.
"""

from datetime import datetime
from sqlalchemy import Column, DateTime, Integer, String, Text, func
from config.database import Base


class SecurityState(Base):
    """Penyimpanan key-value bertipe TTL untuk JWT revoked JTI & token HitL single-use."""

    __tablename__ = "sys_security_state"

    state_key = Column(String(160), primary_key=True)
    state_value = Column(Text, nullable=False)
    expires_at = Column(DateTime, nullable=False, index=True)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())


class SecurityRateLimit(Base):
    """Counter sliding/fixed window lintas worker & serverless instance."""

    __tablename__ = "sys_rate_limit"

    bucket_key = Column(String(160), primary_key=True)
    hit_count = Column(Integer, nullable=False, default=0)
    window_reset_at = Column(DateTime, nullable=False, index=True)
