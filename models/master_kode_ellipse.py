# ============================================================================
# KATEGORI        : DATABASE ORM - MASTER KODE ELLIPSE (MSO765 / FOR NPS)
# FUNGSI          : Model SQLAlchemy tabel master_kode_ellipse penyimpan kamus
#                   resmi 1.133 Resource Code PLN NPS beserta bidang kerja,
#                   level/jabatan referensi, kode MSO010, dan institute default.
# CARI            : [CARI: master_kode_ellipse, MasterKodeEllipse, kode ellipse, resource_code]
# TITIK UBAH UTAMA: MasterKodeEllipse, to_dict
# ============================================================================

from sqlalchemy import Column, DateTime, Integer, SmallInteger, String, func

from config.database import Base
from config.timeutil import iso_utc


class MasterKodeEllipse(Base):
    __tablename__ = "master_kode_ellipse"

    id_kode_ellipse = Column(Integer, primary_key=True, autoincrement=True)
    resource_code = Column(String(20), unique=True, nullable=False, index=True)
    bidang_kode = Column(String(5), nullable=False, index=True)
    bidang_nama = Column(String(100), nullable=False)
    judul_kompetensi = Column(String(255), nullable=False)
    level_referensi = Column(SmallInteger, nullable=True)
    jabatan = Column(String(200), nullable=True)
    kemungkinan_jabatan = Column(String(255), nullable=True)
    kode_mso010 = Column(String(30), nullable=True)
    institute_code = Column(String(10), nullable=False, default="D002", server_default="D002", index=True)
    sumber = Column(String(40), nullable=False, default="KOMPARASI_NPS_0726", server_default="KOMPARASI_NPS_0726")
    is_active = Column(SmallInteger, nullable=False, default=1, server_default="1")
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    def to_dict(self):
        return {
            "id_kode_ellipse": self.id_kode_ellipse,
            "resource_code": self.resource_code,
            "bidang_kode": self.bidang_kode,
            "bidang_nama": self.bidang_nama,
            "judul_kompetensi": self.judul_kompetensi,
            "level_referensi": self.level_referensi,
            "jabatan": self.jabatan or "",
            "kemungkinan_jabatan": self.kemungkinan_jabatan or "",
            "kode_mso010": self.kode_mso010 or "",
            "institute_code": self.institute_code,
            "sumber": self.sumber,
            "is_active": bool(self.is_active),
            "created_at": iso_utc(self.created_at),
            "updated_at": iso_utc(self.updated_at),
        }
