# ============================================================================
# KATEGORI        : DATABASE ORM - LOG NOTIFIKASI EMAIL MONITORING
# FUNGSI          : Definisi model LogNotifikasiEmail dan index idempoten per
#                   periode (uq_email_periode) untuk pengiriman pengingat H-60/H-30/H-7.
# CARI            : [CARI: log email monitoring, uq_email_periode, LogNotifikasiEmail, tipe_pengingat]
# TITIK UBAH UTAMA: LogNotifikasiEmail, to_dict
# ============================================================================

"""
Model SQLAlchemy: Tabel 'log_notifikasi_email'
Aturan Bisnis: Mencatat audit trail pengiriman email pengingat H-60 & H-30 ke email pegawai
dan CC ke Tim Perencanaan TDC untuk penganggaran pelatihan ulang.

Author: Theo Kawalisa Pinem (Database Engineer)
"""

from sqlalchemy import Column, Integer, String, Text, DateTime, Enum, ForeignKey, Index, func, text
from config.database import Base
from config.timeutil import iso_utc


# Audit pengiriman email pengingat sertifikasi dengan partial unique index idempoten per periode
class LogNotifikasiEmail(Base):
    __tablename__ = "log_notifikasi_email"
    __table_args__ = (
        Index(
            "uq_email_periode",
            "id_sertifikasi",
            "tipe_pengingat",
            "periode_key",
            unique=True,
            postgresql_where=text("status_kirim IN ('SENT','PENDING') AND periode_key IS NOT NULL"),
            sqlite_where=text("status_kirim IN ('SENT','PENDING') AND periode_key IS NOT NULL"),
            mssql_where=text("status_kirim IN ('SENT','PENDING') AND periode_key IS NOT NULL"),
        ),
        Index("ix_log_email_pegawai_waktu_status", "id_pegawai", "waktu_kirim", "status_kirim"),
    )

    id_notifikasi = Column(Integer, primary_key=True, autoincrement=True)
    id_sertifikasi = Column(Integer, ForeignKey("sertifikasi.id_sertifikasi", ondelete="CASCADE"), nullable=False)
    id_pegawai = Column(Integer, ForeignKey("pegawai.id_pegawai", ondelete="CASCADE"), nullable=False)
    email_tujuan = Column(String(150), nullable=False)
    cc_tim_perencanaan = Column(String(150), default="perencanaan.tdc@plnnusantarapower.co.id", nullable=False)
    tipe_pengingat = Column(Enum("H-60", "H-30", "H-20", "H-7", "EXPIRED", name="tipe_pengingat_enum"), nullable=False)
    status_kirim = Column(Enum("SENT", "FAILED", "PENDING", name="status_kirim_enum"), default="PENDING", nullable=False)
    waktu_kirim = Column(DateTime, server_default=func.now())
    pesan_error = Column(Text, nullable=True)
    # FASE 3: kunci idempoten pengingat per periode (lihat services/email_service.reminder_period_key)
    periode_key = Column(String(80), nullable=True)

    def to_dict(self):
        return {
            "id_notifikasi": self.id_notifikasi,
            "id_sertifikasi": self.id_sertifikasi,
            "id_pegawai": self.id_pegawai,
            "email_tujuan": self.email_tujuan,
            "cc_tim_perencanaan": self.cc_tim_perencanaan,
            "tipe_pengingat": self.tipe_pengingat,
            "status_kirim": self.status_kirim,
            "waktu_kirim": iso_utc(self.waktu_kirim),
            "pesan_error": self.pesan_error,
            "periode_key": self.periode_key,
        }
