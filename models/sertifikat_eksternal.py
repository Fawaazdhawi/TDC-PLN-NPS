# ============================================================================
# KATEGORI        : DATABASE ORM - SERTIFIKAT EKSTERNAL & TEMPLATE DESAIN
# FUNGSI          : Model SQLAlchemy untuk sertifikat peserta eksternal (QR token,
#                   status revoke, TTD digital) dan template layout studio v1/v2.
# CARI            : [CARI: sertifikat_eksternal, template_sertifikat_eksternal, layout_config, id_dokumen_ttd, SertifikatEksternal]
# TITIK UBAH UTAMA: SertifikatEksternal, TemplateSertifikatEksternal, to_dict
# ============================================================================

"""
Model SQLAlchemy: Tabel 'sertifikat_eksternal'
Sertifikasi & Pelatihan Peserta Eksternal (Pihak Luar Perusahaan / Non-NID)
PT PLN Nusantara Power Services (Divisi Training & Development Center - TDC)

PIC: Ahmad Dafa Salam (Lead Backend) & Theo Kawalisa Pinem (Database Engineer)
"""

from datetime import date, datetime
import json
from typing import Any, Dict, Optional, Tuple

from sqlalchemy import Column, Integer, String, Date, DateTime, Boolean, Text, ForeignKey, LargeBinary, func
from sqlalchemy.orm import deferred
from config.database import Base
from config.timeutil import iso_utc, today_wib


def compute_eksternal_status(
    tgl_expired: Optional[date],
    masa_berlaku_tahun: Optional[int],
    today: Optional[date] = None,
) -> Tuple[str, Optional[int]]:
    """Hitung status masa berlaku & sisa hari sertifikat eksternal berbasis WIB."""
    if int(masa_berlaku_tahun or 0) == 0 or tgl_expired is None:
        return "ALWAYS_ACTIVE", None
    exp_date = tgl_expired.date() if isinstance(tgl_expired, datetime) else tgl_expired
    ref = today or today_wib()
    sisa = (exp_date - ref).days
    if sisa < 0:
        return "EXPIRED", sisa
    if sisa <= 60:
        return "WARNING", sisa
    return "AKTIF", sisa


# Data sertifikat eksternal beserta token verifikasi QR publik dan status pencabutan
class SertifikatEksternal(Base):
    __tablename__ = "sertifikat_eksternal"

    id_sertifikat_eksternal = Column(Integer, primary_key=True, autoincrement=True)
    nomor_sertifikat = Column(String(100), unique=True, nullable=False)
    nama_peserta = Column(String(200), nullable=False, index=True)
    nid = Column(String(50), nullable=True, index=True)  # NID jika peserta internal / BUMN / ber-NID
    instansi = Column(String(200), nullable=False, index=True)  # Perusahaan / Instansi Asal
    email = Column(String(150), nullable=True)
    no_telepon = Column(String(50), nullable=True)
    judul_pelatihan = Column(String(255), nullable=False, index=True)
    penyelenggara = Column(String(200), default="PT PLN Nusantara Power Services")
    divisi_penyelenggara = Column(String(200), default="Training & Development Centre (TDC)")
    tgl_pelaksanaan = Column(String(100), nullable=True)  # Contoh: "4–7 Mei 2026"
    tgl_terbit = Column(Date, nullable=False)
    kota_terbit = Column(String(100), default="Surabaya")
    masa_berlaku_tahun = Column(Integer, default=0, nullable=False)  # 0 = Selamanya (Always Active), 1, 2, 3, 5
    tgl_expired = Column(Date, nullable=True)
    status_masa_berlaku = Column(String(20), default="AKTIF", nullable=False)  # AKTIF, ALWAYS_ACTIVE, EXPIRED
    predikat = Column(String(100), default="Lulus Kompeten")
    nama_penandatangan = Column(String(150), default="WILLY SISKA")
    jabatan_penandatangan = Column(String(150), default="Director Human Capital")
    unit_penandatangan = Column(String(150), default="PT PLN Nusantara Power Services")
    include_competencies = Column(Boolean, default=True)
    id_template = Column(
        Integer,
        ForeignKey("template_sertifikat_eksternal.id_template", ondelete="SET NULL", name="fk_sertifikat_eksternal_id_template"),
        nullable=True,
        index=True,
    )
    id_dokumen = Column(Integer, nullable=True, index=True)
    id_dokumen_ttd = Column(Integer, nullable=True, index=True)
    qr_token = Column(String(100), unique=True, nullable=True)  # Token acak unik untuk link QR Code verifikasi
    file_pdf_path = Column(String(255), nullable=True)
    catatan = Column(Text, nullable=True)
    is_revoked = Column(Boolean, default=False, index=True)
    revoked_at = Column(DateTime, nullable=True)
    revoked_reason = Column(String(255), nullable=True)
    source_origin = Column(String(40), nullable=True, index=True)
    kategori_sertifikat = Column(String(20), nullable=False, default="PELATIHAN", server_default="PELATIHAN", index=True)
    source_meta_json = Column(Text, nullable=True)
    deleted_at = Column(DateTime, nullable=True, index=True)
    created_by = Column(Integer, nullable=True)
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    def _safe_source_meta(self) -> Optional[Dict[str, Any]]:
        if not self.source_meta_json:
            return None
        try:
            raw = json.loads(self.source_meta_json)
        except Exception:
            return None
        if not isinstance(raw, dict):
            return None
        safe_keys = (
            "batch_id",
            "migrated_at",
            "source_table",
            "source_id",
            "id_pegawai",
            "nid_sintetis",
            "id_jenis_sertifikasi",
            "nomor_sertifikat_asli",
            "tahun_asli",
            "tgl_expired_asli",
            "perpanjangan_ke",
            "resource_code",
            "level_skp",
            "peran_skp",
            "institute_code",
            "subfolder_ftp",
            "id_sertifikasi_asal",
        )
        return {k: raw[k] for k in safe_keys if k in raw and raw[k] is not None}

    def to_dict(self):
        dyn_status, sisa_hari = compute_eksternal_status(self.tgl_expired, self.masa_berlaku_tahun)
        return {
            "id_sertifikat_eksternal": self.id_sertifikat_eksternal,
            "nomor_sertifikat": self.nomor_sertifikat,
            "nama_peserta": self.nama_peserta,
            "nid": self.nid or "",
            "instansi": self.instansi,
            "email": self.email or "",
            "no_telepon": self.no_telepon or "",
            "judul_pelatihan": self.judul_pelatihan,
            "penyelenggara": self.penyelenggara,
            "divisi_penyelenggara": self.divisi_penyelenggara,
            "tgl_pelaksanaan": self.tgl_pelaksanaan or "",
            "tgl_terbit": self.tgl_terbit.isoformat() if self.tgl_terbit else None,
            "kota_terbit": self.kota_terbit or "Surabaya",
            "masa_berlaku_tahun": self.masa_berlaku_tahun,
            "tgl_expired": self.tgl_expired.isoformat() if self.tgl_expired else None,
            "status_masa_berlaku": dyn_status,
            "sisa_hari": sisa_hari,
            "predikat": self.predikat or "Lulus Kompeten",
            "nama_penandatangan": self.nama_penandatangan,
            "jabatan_penandatangan": self.jabatan_penandatangan,
            "unit_penandatangan": self.unit_penandatangan,
            "include_competencies": bool(self.include_competencies),
            "id_template": self.id_template,
            "id_dokumen": self.id_dokumen,
            "id_dokumen_ttd": self.id_dokumen_ttd,
            "qr_token": self.qr_token,
            "verify_url": f"/verify/cert/{self.qr_token}" if self.qr_token else None,
            "is_revoked": bool(self.is_revoked),
            "revoked_at": iso_utc(self.revoked_at) if self.revoked_at else None,
            "revoked_reason": self.revoked_reason or "",
            "source_origin": self.source_origin or "STUDIO_EKSTERNAL",
            "kategori_sertifikat": (self.kategori_sertifikat or "PELATIHAN").strip().upper(),
            "source_meta": self._safe_source_meta(),
            "has_pdf": bool(self.id_dokumen or self.file_pdf_path),
            "file_pdf_path": (
                f"/api/sertifikat-eksternal/{self.id_sertifikat_eksternal}/download-pdf"
                if (self.id_dokumen or self.file_pdf_path)
                else None
            ),
            "created_at": iso_utc(self.created_at),
            "updated_at": iso_utc(self.updated_at),
        }


# Template latar sertifikat, konfigurasi koordinat JSON layout studio, dan TTD digital bawaan
class TemplateSertifikatEksternal(Base):
    __tablename__ = "template_sertifikat_eksternal"

    id_template = Column(Integer, primary_key=True, autoincrement=True)
    nama_template = Column(String(200), nullable=False, default="Template Desain Sertifikat Eksternal")
    kategori_template = Column(String(80), nullable=False, default="Umum / Korporat")
    file_name = Column(String(255), nullable=False)
    mime_type = Column(String(100), nullable=False, default="image/jpeg")
    ukuran_bytes = Column(Integer, nullable=False)
    isi_bytes = deferred(Column(LargeBinary, nullable=True))
    storage_backend = Column(String(40), nullable=False, default="database", server_default="database")
    storage_key = Column(String(500), nullable=True)
    lebar_px = Column(Integer, nullable=True)
    tinggi_px = Column(Integer, nullable=True)
    is_active = Column(Boolean, default=True, index=True)
    catatan = Column(Text, nullable=True)
    layout_config = Column(Text, nullable=True)  # JSON konfigurasi koordinat tata letak teks hasil analisis sampel
    id_dokumen_ttd = Column(
        Integer,
        ForeignKey("dokumen.id_dokumen", ondelete="SET NULL", name="fk_tpl_sert_eks_id_dokumen_ttd"),
        nullable=True,
    )
    uploaded_by = Column(Integer, nullable=True)
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    def to_dict(self):
        return {
            "id_template": self.id_template,
            "nama_template": self.nama_template,
            "kategori_template": (self.kategori_template or "Umum / Korporat").strip() or "Umum / Korporat",
            "file_name": self.file_name,
            "mime_type": self.mime_type,
            "ukuran_bytes": self.ukuran_bytes,
            "lebar_px": self.lebar_px,
            "tinggi_px": self.tinggi_px,
            "is_active": bool(self.is_active),
            "catatan": self.catatan or "",
            "has_custom_layout": bool(self.layout_config),
            "id_dokumen_ttd": self.id_dokumen_ttd,
            "has_signature": bool(self.id_dokumen_ttd),
            "uploaded_by": self.uploaded_by,
            "created_at": iso_utc(self.created_at),
            "updated_at": iso_utc(self.updated_at),
        }


