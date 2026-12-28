# ============================================================================
# KATEGORI        : BACKEND CONTROLLER - SERTIFIKAT EKSTERNAL & STUDIO TATA LETAK
# FUNGSI          : Penerbitan sertifikat satuan/massal (eksternal & pelatihan),
#                   template Excel/CSV, unggah/ambil TTD HD, konfigurasi layout
#                   studio, manajemen desain template, & verifikasi QR publik.
# CARI            : [CARI: sertifikat eksternal, template-excel, upload-signature, studio sertifikat, layout template, verifikasi QR]
# TITIK UBAH UTAMA: generate_single_certificate, download_excel_template, upload_digital_signature, get_digital_signature_image, attach_template_signature, update_template_layout_config, verify_certificate_api
# ============================================================================

"""
Controller Sertifikat Pelatihan Eksternal (Non-NID)
PT PLN Nusantara Power Services (Divisi TDC)

PIC: Ahmad Dafa Salam (Lead Backend) & Theo Kawalisa Pinem (Database Engineer)
"""

import hashlib
import io
import time
import urllib.parse
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, BackgroundTasks, Body, Depends, File, Form, HTTPException, Query, Request, Response, UploadFile, status
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from config.database import SessionLocal, get_db
from models.sertifikat_eksternal import SertifikatEksternal
from services.dokumen_service import read_dokumen
from services.export_security import (
    MAX_EXPORT_ROWS,
    build_content_disposition,
    make_write_only_cell,
    sanitize_spreadsheet_row,
)
from services.rbac_middleware import require_admin, require_admin_or_staff, require_any_authenticated, require_cert_read_access, require_manajemen_access
from services.state_backend import get_state_backend
from services.task_queue_backend import get_task_queue_backend
from services.upload_security import (
    DEFAULT_MAX_UPLOAD_BYTES,
    MAX_IMAGE_UPLOAD_BYTES,
    read_upload_bytes_sync,
)
from services import sertifikat_eksternal_service as svc

router = APIRouter(prefix="/api/sertifikat-eksternal", tags=["Sertifikat Pelatihan Eksternal (Non-NID)"])


# Rate limiter publik untuk endpoint verifikasi keaslian sertifikat via QR
def _check_api_verify_rate(request: Request, limit: int = 90, window_sec: int = 60) -> None:
    client_host = (request.client.host if request.client else "unknown") or "unknown"
    if client_host == "testclient":
        return
    try:
        from services.audit_service import _client_ip
        client_host = _client_ip(request) or client_host
    except Exception:
        pass
    allowed, _, _ = get_state_backend().check_and_increment_rate_limit(
        f"rl:ext_verify:{client_host}", limit=limit, window_seconds=window_sec
    )
    if not allowed:
        raise HTTPException(status_code=429, detail="Terlalu banyak permintaan verifikasi. Coba lagi sebentar.")


class SingleGenerateRequest(BaseModel):
    nomor_sertifikat: Optional[str] = Field(default="", description="Nomor sertifikat (kosongkan untuk otomatis)")
    kategori_sertifikat: Optional[str] = Field(default="PELATIHAN", description="Kategori sertifikat (SERTIFIKASI | PELATIHAN)")
    nama_peserta: str = Field(..., description="Nama lengkap peserta eksternal")
    nid: Optional[str] = Field(default="", description="NID peserta jika ada")
    instansi: Optional[str] = Field(default="", description="Instansi / Perusahaan / Lembaga asal (opsional)")
    email: Optional[str] = Field(default="", description="Email peserta")
    no_telepon: Optional[str] = Field(default="", description="Nomor telepon/HP")
    judul_pelatihan: str = Field(..., description="Judul program pelatihan")
    tgl_pelaksanaan: Optional[str] = Field(default="", description="Rentang tanggal pelaksanaan, mis. 4–7 Mei 2026")
    tgl_terbit: Optional[str] = Field(default="", description="Tanggal terbit YYYY-MM-DD")
    kota_terbit: Optional[str] = Field(default_factory=lambda: __import__("config.settings", fromlist=["settings"]).settings.corp_city, description="Kota penerbitan")
    masa_berlaku_tahun: Optional[int] = Field(default=0, description="Masa berlaku dalam tahun (0 = Selamanya)")
    predikat: Optional[str] = Field(default="Lulus Kompeten", description="Predikat kelulusan")
    nama_penandatangan: Optional[str] = Field(default_factory=lambda: __import__("config.settings", fromlist=["settings"]).settings.corp_signer_name, description="Nama atasan penandatangan")
    jabatan_penandatangan: Optional[str] = Field(default_factory=lambda: __import__("config.settings", fromlist=["settings"]).settings.corp_signer_title, description="Jabatan atasan")
    unit_penandatangan: Optional[str] = Field(default="PT PLN Nusantara Power Services", description="Unit penandatangan")
    id_template: Optional[int] = Field(default=None, description="ID template desain yang dipilih")
    id_dokumen_ttd: Optional[int] = Field(default=None, description="ID dokumen tanda tangan digital (opsional)")
    layout_override: Optional[Dict[str, Any]] = Field(default=None, description="Override tata letak teks untuk uji coba")
    base_url: Optional[str] = Field(default="", description="Base URL aplikasi untuk link QR Code")


class TemplateLayoutPreviewRequest(BaseModel):
    layout: Optional[Dict[str, Any]] = Field(default=None, description="Konfigurasi tata letak teks untuk uji coba")
    id_dokumen_ttd: Optional[int] = Field(default=None, description="Override ID tanda tangan digital untuk pratinjau PDF")


class TemplateMetadataUpdateRequest(BaseModel):
    nama_template: Optional[str] = Field(default=None, description="Nama template desain")
    kategori_template: Optional[str] = Field(default=None, description="Kategori katalog template")
    catatan: Optional[str] = Field(default=None, description="Catatan perubahan template")


class UpdateCertificateRequest(BaseModel):
    nomor_sertifikat: Optional[str] = Field(default="", description="Nomor sertifikat")
    kategori_sertifikat: Optional[str] = Field(default=None, description="Kategori sertifikat (SERTIFIKASI | PELATIHAN)")
    nama_peserta: str = Field(..., description="Nama lengkap peserta")
    nid: Optional[str] = Field(default="", description="NID peserta jika ada")
    instansi: Optional[str] = Field(default="", description="Instansi / Perusahaan (opsional)")
    email: Optional[str] = Field(default="", description="Email peserta")
    no_telepon: Optional[str] = Field(default="", description="Nomor telepon/HP")
    judul_pelatihan: str = Field(..., description="Judul program pelatihan")
    penyelenggara: Optional[str] = Field(default=None, description="Lembaga/instansi penyelenggara")
    tgl_pelaksanaan: Optional[str] = Field(default="", description="Rentang tanggal pelaksanaan")
    tgl_terbit: Optional[str] = Field(default="", description="Tanggal terbit YYYY-MM-DD")
    kota_terbit: Optional[str] = Field(default_factory=lambda: __import__("config.settings", fromlist=["settings"]).settings.corp_city, description="Kota penerbitan")
    masa_berlaku_tahun: Optional[int] = Field(default=0, description="Masa berlaku dalam tahun (0 = Selamanya)")
    predikat: Optional[str] = Field(default="Lulus Kompeten", description="Predikat kelulusan")
    nama_penandatangan: Optional[str] = Field(default_factory=lambda: __import__("config.settings", fromlist=["settings"]).settings.corp_signer_name, description="Nama atasan penandatangan")
    jabatan_penandatangan: Optional[str] = Field(default_factory=lambda: __import__("config.settings", fromlist=["settings"]).settings.corp_signer_title, description="Jabatan atasan")
    unit_penandatangan: Optional[str] = Field(default="PT PLN Nusantara Power Services", description="Unit penandatangan")
    id_template: Optional[int] = Field(default=None, description="ID template desain yang dipilih")
    id_dokumen_ttd: Optional[int] = Field(default=None, description="ID dokumen tanda tangan digital (opsional)")
    regenerate_pdf: Optional[bool] = Field(default=None, description="True = regenerate PDF Studio; False = simpan metadata saja; None = otomatis")
    base_url: Optional[str] = Field(default="", description="Base URL aplikasi untuk link QR Code")


class BulkGenerateRequest(BaseModel):
    rows: List[Dict[str, Any]] = Field(..., description="Daftar baris peserta hasil parse CSV/Excel")
    default_meta: Optional[Dict[str, Any]] = Field(default={}, description="Pengaturan default (judul, tanggal, dll)")


class ReclassifyToInternalRequest(BaseModel):
    ids: Optional[List[int]] = Field(default=None, description="Daftar ID sertifikat eksternal yang akan dipindahkan")
    match_all_for_person: bool = Field(default=False, description="True = pindahkan seluruh sertifikat aktif milik orang ini")
    source_id: Optional[int] = Field(default=None, description="ID sertifikat acuan untuk match_all_for_person")
    person_name: Optional[str] = Field(default=None, description="Nama peserta acuan untuk match_all_for_person")
    nid: str = Field(..., description="NID resmi pegawai PLN NPS (menolak NON-NID-*)")
    target_type: str = Field(default="auto", description="auto | sertifikasi | pelatihan")
    id_jenis_sertifikasi: Optional[int] = Field(default=None, description="Opsional ID Master Jenis Sertifikasi")
    create_pegawai_if_missing: bool = Field(default=False, description="True = buat data Pegawai baru bila NID belum ada")
    nama_lengkap: Optional[str] = Field(default=None, description="Nama lengkap pegawai baru (jika create_pegawai_if_missing=true)")
    unit_kerja: Optional[str] = Field(default=None, description="Unit kerja pegawai baru")
    email_korporat: Optional[str] = Field(default=None, description="Email korporat pegawai baru")
    id_jabatan: Optional[int] = Field(default=None, description="ID Kode Jabatan pegawai baru")


class BulkUpdateExternalRequest(BaseModel):
    ids: Optional[List[int]] = Field(default=None, description="Daftar ID sertifikat eksternal")
    match_all_for_person: bool = Field(default=False, description="True = terapkan ke seluruh sertifikat milik orang ini")
    source_id: Optional[int] = Field(default=None, description="ID sertifikat acuan untuk match_all_for_person")
    person_name: Optional[str] = Field(default=None, description="Nama peserta acuan untuk match_all_for_person")
    nid: Optional[str] = Field(default=None, description="NID baru (kosongkan '' untuk hapus NID)")
    nama_peserta: Optional[str] = Field(default=None, description="Nama peserta baru")
    instansi: Optional[str] = Field(default=None, description="Instansi / perusahaan asal baru")
    penyelenggara: Optional[str] = Field(default=None, description="Penyelenggara baru")
    masa_berlaku_tahun: Optional[int] = Field(default=None, description="Masa berlaku tahun (0 = Selamanya)")
    kategori_sertifikat: Optional[str] = Field(default=None, description="Kategori sertifikat (SERTIFIKASI | PELATIHAN)")
    nama_penandatangan: Optional[str] = Field(default=None, description="Nama atasan / penandatangan baru")
    jabatan_penandatangan: Optional[str] = Field(default=None, description="Jabatan penandatangan baru")
    regenerate_studio_pdf: bool = Field(default=False, description="Regenerate PDF khusus sertifikat hasil Studio Eksternal")
    base_url: Optional[str] = Field(default=None, description="Base URL aplikasi untuk link QR Code")


class BulkDeleteExternalRequest(BaseModel):
    ids: List[int] = Field(..., min_length=1, description="Daftar ID sertifikat eksternal")


class BulkRevokeExternalRequest(BaseModel):
    ids: List[int] = Field(..., min_length=1, description="Daftar ID sertifikat eksternal")
    reason: Optional[str] = Field(default="Dicabut massal oleh administrator TDC", description="Alasan pencabutan")


class DemoteFromInternalRequest(BaseModel):
    items: Optional[List[Dict[str, Any]]] = Field(default=None, description="Daftar objek {source_table, source_id}")
    source_table: Optional[str] = Field(default=None, description="sertifikasi | pelatihan")
    source_id: Optional[int] = Field(default=None, description="ID record internal tunggal")
    ids: Optional[List[int]] = Field(default=None, description="Daftar ID record internal pada source_table")
    instansi: Optional[str] = Field(default=None, description="Override instansi tujuan")
    penyelenggara: Optional[str] = Field(default=None, description="Override penyelenggara tujuan")
    clear_nid: bool = Field(default=False, description="True = kosongkan NID di sertifikat_eksternal (tetap simpan di source_meta_json)")


@router.get("", summary="Daftar Sertifikat Eksternal (Filter, Pencarian, & KPI)")
def get_external_certificates(
    q: str = Query("", description="Pencarian nama, nomor, instansi, atau judul"),
    judul: str = Query("", description="Filter judul pelatihan"),
    instansi: str = Query("", description="Filter instansi/perusahaan"),
    status: str = Query("", description="Filter status (AKTIF, ALWAYS_ACTIVE, WARNING, EXPIRED)"),
    tahun: str = Query("", description="Filter tahun terbit"),
    source_origin: str = Query("", description="Filter sumber asal sertifikat"),
    kategori: str = Query("", description="Filter kategori sertifikat (SERTIFIKASI | PELATIHAN)"),
    page: int = Query(1, ge=1),
    per_page: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_cert_read_access),
):
    return svc.list_certificates(
        db=db,
        q=q,
        judul=judul,
        instansi=instansi,
        status_filter=status,
        tahun=tahun,
        source_origin=source_origin,
        kategori=kategori,
        page=page,
        per_page=per_page,
    )


@router.get("/person", summary="Profil Peserta Eksternal, Daftar Sertifikatnya & Pencocokan Pegawai Ber-NID")
def get_external_person_profile(
    id_sertifikat: Optional[int] = Query(None, description="ID sertifikat eksternal acuan"),
    nama: Optional[str] = Query(None, description="Nama peserta"),
    nid: Optional[str] = Query(None, description="NID peserta"),
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_cert_read_access),
):
    return svc.get_person_certificates_and_match(
        db,
        id_sertifikat=id_sertifikat,
        nama=nama,
        nid=nid,
    )


@router.post("/reclassify-to-internal", summary="Reklasifikasi Sertifikat Eksternal ke Internal (Satuan/Massal)")
def reclassify_external_to_internal_endpoint(
    payload: ReclassifyToInternalRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_admin_or_staff),
):
    return svc.reclassify_external_to_internal(
        db=db,
        payload=payload.model_dump(),
        current_user=current_user,
        request=request,
    )


@router.patch("/bulk-update", summary="Ubah Massal Metadata Sertifikat Eksternal")
def bulk_update_external_certificates(
    payload: BulkUpdateExternalRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_admin_or_staff),
):
    data = payload.model_dump(exclude_unset=True)
    if not data.get("base_url"):
        data["base_url"] = str(request.base_url).rstrip("/")
    return svc.bulk_update_certificates(
        db=db,
        payload=data,
        current_user=current_user,
        request=request,
    )


@router.post("/bulk-revoke", summary="Revoke Massal Sertifikat Eksternal (Admin Only)")
def bulk_revoke_external_certificates(
    payload: BulkRevokeExternalRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_admin),
):
    return svc.bulk_revoke_certificates(
        db=db,
        ids=payload.ids,
        reason=payload.reason or "",
        current_user=current_user,
        request=request,
    )


@router.post("/bulk-delete", summary="Hapus Massal Sertifikat Eksternal (Admin Only)")
def bulk_delete_external_certificates(
    payload: BulkDeleteExternalRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_admin),
):
    return svc.bulk_delete_certificates(
        db=db,
        ids=payload.ids,
        current_user=current_user,
        request=request,
    )


@router.post("/demote-from-internal", summary="Pindahkan Sertifikasi/Pelatihan Internal ke Sertifikat Eksternal")
def demote_from_internal_endpoint(
    payload: DemoteFromInternalRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_admin_or_staff),
):
    return svc.demote_from_internal(
        db=db,
        payload=payload.model_dump(),
        current_user=current_user,
        request=request,
    )


@router.post("/generate", summary="Generate Sertifikat Eksternal Satuan")
def generate_single_certificate(
    payload: SingleGenerateRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_admin_or_staff),
):
    data = payload.model_dump()
    if not data.get("base_url"):
        data["base_url"] = str(request.base_url).rstrip("/")
    res = svc.create_single_certificate(db, data, current_user)
    return {"status": "ok", "message": "Sertifikat berhasil digenerate.", "data": res}


@router.post("/generate-pelatihan", summary="Generate Sertifikat Pelatihan Internal Pegawai + PDF + QR")
def generate_internal_pelatihan_certificate(
    payload: Dict[str, Any],
    request: Request,
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_admin_or_staff),
):
    data = dict(payload or {})
    if not data.get("base_url"):
        data["base_url"] = str(request.base_url).rstrip("/")
    res = svc.create_internal_pelatihan_with_certificate(db, data, current_user)
    return {"status": "ok", "message": "Sertifikat pelatihan internal pegawai berhasil diterbitkan.", "data": res}


def _run_bulk_pelatihan_cert_job(rows: List[Dict[str, Any]], meta: Dict[str, Any], current_user: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    with SessionLocal() as job_db:
        return svc.bulk_create_internal_pelatihan_certificates(job_db, rows, meta, current_user=current_user)


def _run_bulk_external_cert_job(rows: List[Dict[str, Any]], meta: Dict[str, Any], current_user: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    with SessionLocal() as job_db:
        return svc.bulk_create_certificates(db=job_db, rows=rows, default_meta=meta, current_user=current_user)


@router.post("/bulk-generate-pelatihan", summary="Generate Massal Sertifikat Pelatihan Internal dari CSV/Excel")
def bulk_generate_internal_pelatihan_certificates(
    payload: BulkGenerateRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    async_job: bool = Query(False, description="true = jalankan di TaskQueue secara asinkron"),
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_admin_or_staff),
):
    meta = dict(payload.default_meta or {})
    if not meta.get("base_url"):
        meta["base_url"] = str(request.base_url).rstrip("/")
    queue = get_task_queue_backend()
    if async_job:
        job_id = queue.enqueue(
            _run_bulk_pelatihan_cert_job,
            payload.rows,
            meta,
            current_user,
            background_tasks=background_tasks,
            task_name="bulk_generate_pelatihan_cert",
            owner_user_id=current_user.get("id_user"),
        )
        return {"status": "queued", "job_id": job_id, "message": "Penerbitan massal sertifikat pelatihan dijadwalkan."}
    job_id, res = queue.run_tracked(
        svc.bulk_create_internal_pelatihan_certificates,
        db,
        payload.rows,
        meta,
        current_user=current_user,
        task_name="bulk_generate_pelatihan_cert",
        owner_user_id=current_user.get("id_user"),
    )
    return {
        "status": "ok",
        "job_id": job_id,
        "message": f"Berhasil menerbitkan {res['total_berhasil']} sertifikat pelatihan internal.",
        "result": res,
    }


@router.post("/test-gemini-key", summary="Uji Konektivitas API Key Google Gemini (Flash-Lite Latest)")
def test_gemini_connection(
    payload: Optional[Dict[str, Any]] = Body(default=None),
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_admin_or_staff),
):
    key = str((payload or {}).get("gemini_api_key") or "").strip()
    return svc.test_gemini_api_key(key, db=db)


@router.post("/backfill-qr", summary="Generate Token QR untuk Seluruh Sertifikat yang Belum Punya / Masih Localhost")
def trigger_qr_backfill(
    request: Request,
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_admin_or_staff),
):
    updated = svc.ensure_all_certificates_have_qr_tokens(db, base_url=str(request.base_url).rstrip("/"))
    return {
        "status": "ok",
        "updated_count": updated,
        "message": f"{updated} sertifikat berhasil diperbarui token & QR verifikasinya.",
    }


@router.post("/preview-sample", summary="Pratinjau Langsung PDF Sertifikat (Tanpa Simpan)")
def preview_sample_certificate(
    payload: SingleGenerateRequest,
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_admin_or_staff),
):
    data = payload.model_dump()
    if not data.get("qr_token"):
        data["qr_token"] = "MOCK_SAMPLE_PREVIEW"
    pdf_bytes = svc.generate_certificate_pdf(data, db=db)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": 'inline; filename="preview_sertifikat.pdf"', "Cache-Control": "no-store"}
    )


@router.post("/parse-csv", summary="Parse Berkas CSV/Excel Peserta Eksternal")
def parse_external_csv(
    file: UploadFile = File(...),
    current_user: Dict[str, Any] = Depends(require_admin_or_staff),
):
    raw = read_upload_bytes_sync(file, max_bytes=DEFAULT_MAX_UPLOAD_BYTES)
    if not raw:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Berkas kosong.")
    parsed = svc.parse_participant_file_detailed(raw, file.filename or "data.csv")
    rows = parsed["rows"]
    return {
        "status": "ok",
        "total_rows": len(rows),
        "rows": rows,
        "headers": parsed["headers"],
        "raw_rows": parsed["raw_rows"],
        "suggested_mapping": parsed["suggested_mapping"],
    }


@router.post("/bulk-generate", summary="Generate Massal Sertifikat Eksternal dari Data CSV/Excel")
def bulk_generate_certificates(
    payload: BulkGenerateRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    async_job: bool = Query(False, description="true = jalankan di TaskQueue secara asinkron"),
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_admin_or_staff),
):
    meta = dict(payload.default_meta or {})
    if not meta.get("base_url"):
        meta["base_url"] = str(request.base_url).rstrip("/")
    queue = get_task_queue_backend()
    if async_job:
        job_id = queue.enqueue(
            _run_bulk_external_cert_job,
            payload.rows,
            meta,
            current_user,
            background_tasks=background_tasks,
            task_name="bulk_generate_external_cert",
            owner_user_id=current_user.get("id_user"),
        )
        return {"status": "queued", "job_id": job_id, "message": "Penerbitan massal sertifikat eksternal dijadwalkan."}
    job_id, res = queue.run_tracked(
        svc.bulk_create_certificates,
        db=db,
        rows=payload.rows,
        default_meta=meta,
        current_user=current_user,
        task_name="bulk_generate_external_cert",
        owner_user_id=current_user.get("id_user"),
    )
    return {"status": "ok", "job_id": job_id, "message": f"Berhasil membuat {res['total_berhasil']} sertifikat.", "result": res}


@router.get("/template-csv", summary="Unduh Template CSV Baku Peserta Eksternal")
def download_csv_template():
    csv_text = svc.generate_csv_template()
    filename = "template_peserta_eksternal_pln_tdc.csv"
    return Response(
        content=csv_text.encode("utf-8-sig"),
        media_type="text/csv",
        headers={
            "Content-Disposition": build_content_disposition(filename),
            "Cache-Control": "no-store",
        }
    )


@router.get("/template-excel", summary="Unduh Template Excel (.xlsx) Peserta dengan Penanda Wajib vs Opsional")
def download_excel_template(
    kategori: str = Query("EKSTERNAL", description="EKSTERNAL atau INTERNAL_PELATIHAN"),
    current_user: Dict[str, Any] = Depends(require_any_authenticated),
):
    kat = str(kategori or "EKSTERNAL").strip().upper()
    xlsx_bytes = svc.generate_participant_excel_template(kat)
    filename = (
        "template_pelatihan_internal_pln_tdc.xlsx"
        if kat == "INTERNAL_PELATIHAN"
        else "template_peserta_eksternal_pln_tdc.xlsx"
    )
    return Response(
        content=xlsx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": build_content_disposition(filename),
            "Cache-Control": "no-store",
        },
    )


# Mengunggah TTD digital terkompresi HD (<= 45 KB) dan menyajikan citra TTD dengan dukungan ETag
@router.post("/upload-signature", summary="Unggah Gambar Tanda Tangan Digital PNG/JPG/WebP")
def upload_digital_signature(
    request: Request,
    file: UploadFile = File(...),
    remove_white_bg: bool = Form(True),
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_admin_or_staff),
):
    raw_bytes = read_upload_bytes_sync(file, max_bytes=svc.MAX_SIGNATURE_UPLOAD_BYTES)
    if not raw_bytes:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Berkas gambar tanda tangan tidak boleh kosong.")
    res = svc.upload_signature_image(
        db=db,
        raw_bytes=raw_bytes,
        filename=file.filename or "ttd.png",
        remove_white_bg=remove_white_bg,
        current_user=current_user,
        request=request,
    )
    return {"status": "ok", "message": "Tanda tangan digital berhasil diunggah.", "data": res}


@router.get("/signature/{id_dokumen_ttd}/image", summary="Ambil Gambar Tanda Tangan Digital")
def get_digital_signature_image(
    id_dokumen_ttd: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_any_authenticated),
):
    raw_bytes, presigned_url, mime_type = svc.get_signature_image_bytes(db, id_dokumen_ttd, prefer_presigned=True)
    if presigned_url:
        return RedirectResponse(url=presigned_url, status_code=307, headers={"Cache-Control": "private, no-store"})
    if not raw_bytes:
        raise HTTPException(status_code=404, detail="Tanda tangan digital tidak ditemukan.")
    digest = hashlib.sha256(raw_bytes).hexdigest()[:16]
    etag = f'"sig-{id_dokumen_ttd}-{digest}"'
    cache_headers = {
        "ETag": etag,
        "Cache-Control": "private, max-age=3600",
    }
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=status.HTTP_304_NOT_MODIFIED, headers=cache_headers)
    return Response(
        content=raw_bytes,
        media_type=mime_type or "image/png",
        headers={
            "Content-Disposition": build_content_disposition(f"ttd_{id_dokumen_ttd}.png", disposition="inline", fallback="ttd.png"),
            **cache_headers,
        },
    )


@router.get("/export-excel", summary="Export Data Sertifikat Eksternal ke Excel")
def export_certificates_to_excel(
    q: str = Query("", description="Pencarian"),
    judul: str = Query("", description="Filter judul"),
    instansi: str = Query("", description="Filter instansi"),
    status: str = Query("", description="Filter status"),
    tahun: str = Query("", description="Filter tahun"),
    source_origin: str = Query("", description="Filter sumber asal"),
    kategori: str = Query("", description="Filter kategori sertifikat (SERTIFIKASI | PELATIHAN)"),
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_manajemen_access),
):
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment
    from openpyxl.utils import get_column_letter

    items: List[Dict[str, Any]] = []
    curr_page = 1
    while len(items) < MAX_EXPORT_ROWS:
        res = svc.list_certificates(
            db,
            q=q,
            judul=judul,
            instansi=instansi,
            status_filter=status,
            tahun=tahun,
            source_origin=source_origin,
            kategori=kategori,
            page=curr_page,
            per_page=200,
        )
        batch = res.get("items") or []
        if not batch:
            break
        items.extend(batch)
        if curr_page >= int(res.get("total_pages") or 1):
            break
        curr_page += 1
    items = items[:MAX_EXPORT_ROWS]

    wb = openpyxl.Workbook(write_only=True)
    ws = wb.create_sheet(title="Sertifikat Eksternal TDC")

    headers = [
        "No", "Kategori", "Nomor Sertifikat", "Nama Peserta", "Instansi / Perusahaan",
        "Email", "No. Telepon", "Judul Pelatihan", "Pelaksanaan",
        "Tanggal Terbit", "Masa Berlaku", "Status", "Predikat",
    ]
    widths = [6, 15, 24, 28, 28, 28, 18, 36, 22, 16, 16, 16, 22]
    for col_idx, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(col_idx)].width = w

    header_fill = PatternFill(start_color="072440", end_color="072440", fill_type="solid")
    header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    header_align = Alignment(horizontal="center", vertical="center")
    ws.append([
        make_write_only_cell(ws, h, font=header_font, fill=header_fill, alignment=header_align)
        for h in headers
    ])

    for i, item in enumerate(items, start=1):
        ws.append(sanitize_spreadsheet_row([
            i,
            item.get("kategori_sertifikat") or "PELATIHAN",
            item["nomor_sertifikat"],
            item["nama_peserta"],
            item["instansi"],
            item["email"],
            item["no_telepon"],
            item["judul_pelatihan"],
            item["tgl_pelaksanaan"],
            item["tgl_terbit"],
            f"{item['masa_berlaku_tahun']} Tahun" if item["masa_berlaku_tahun"] > 0 else "Selamanya",
            item["status_masa_berlaku"],
            item["predikat"],
        ]))

    buf = io.BytesIO()
    wb.save(buf)

    filename = "rekap_sertifikat_eksternal_pln_tdc.xlsx"
    return Response(
        content=buf.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": build_content_disposition(filename),
            "Cache-Control": "no-store",
        }
    )


@router.get("/{id_sertifikat}/download-pdf", summary="Unduh File PDF Sertifikat Eksternal")
def download_external_certificate_pdf(
    id_sertifikat: int,
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_cert_read_access),
):
    cert = (
        db.query(SertifikatEksternal)
        .filter(
            SertifikatEksternal.id_sertifikat_eksternal == id_sertifikat,
            SertifikatEksternal.deleted_at.is_(None),
        )
        .first()
    )
    if not cert:
        raise HTTPException(status_code=404, detail="Sertifikat tidak ditemukan.")

    raw_bytes, presigned_url, dl_name = svc.get_or_generate_certificate_pdf(db, cert, prefer_presigned=True)
    if presigned_url:
        return RedirectResponse(url=presigned_url, status_code=307, headers={"Cache-Control": "private, no-store"})
    if not raw_bytes:
        raise HTTPException(status_code=404, detail="Berkas PDF sertifikat tidak ditemukan.")

    clean_fn = f"Sertifikat_{cert.nomor_sertifikat.replace('/', '_')}_{cert.nama_peserta.replace(' ', '_')}.pdf"
    return Response(
        content=raw_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": build_content_disposition(clean_fn or dl_name, disposition="attachment", fallback="sertifikat.pdf"),
            "Cache-Control": "private, no-store",
        }
    )


# ==============================================================================
# MANAJEMEN TEMPLATE DESAIN SERTIFIKAT (KUSTOM / PERGANTIAN KEPEMIMPINAN)
# ==============================================================================

@router.get("/template-desain", summary="Informasi Metadata Template Desain Aktif")
def get_template_design_info(
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_any_authenticated),
):
    info = svc.get_active_template_info(db)
    return {"status": "ok", "data": info}


@router.get("/template-desain/preview-image", summary="Pratinjau Gambar Template Desain Aktif")
def preview_template_design_image(
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_any_authenticated),
):
    """Mengembalikan data biner gambar template aktif (wajib login)."""
    img_bytes, mime_type = svc.get_active_template_image(db)
    return Response(
        content=img_bytes,
        media_type=mime_type,
        headers={
            "Content-Disposition": 'inline; filename="template_preview.jpg"',
            "Cache-Control": "private, no-cache, no-store, must-revalidate",
            "Pragma": "no-cache",
            "Expires": "0",
        }
    )


@router.post("/template-desain/upload", summary="Unggah Desain Template Sertifikat Baru")
def upload_template_design(
    file: UploadFile = File(...),
    sample_file: Optional[UploadFile] = File(None),
    catatan: str = Form(""),
    nama_template: str = Form(""),
    kategori_template: str = Form("Umum / Korporat"),
    gemini_api_key: str = Form(""),
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_admin_or_staff),
):
    raw_bytes = read_upload_bytes_sync(file, max_bytes=MAX_IMAGE_UPLOAD_BYTES)
    if not raw_bytes:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Berkas gambar template tidak boleh kosong.")

    sample_bytes = None
    sample_fn = None
    if sample_file and sample_file.filename:
        sample_bytes = read_upload_bytes_sync(sample_file, max_bytes=MAX_IMAGE_UPLOAD_BYTES)
        sample_fn = sample_file.filename

    res = svc.upload_custom_template(
        db=db,
        file_bytes=raw_bytes,
        filename=file.filename or "template.png",
        content_type=file.content_type or "image/png",
        catatan=catatan,
        nama_template=nama_template,
        kategori_template=kategori_template,
        sample_bytes=sample_bytes,
        sample_filename=sample_fn,
        current_user=current_user,
        gemini_api_key=gemini_api_key,
    )
    return {"status": "ok", "message": "Template desain sertifikat berhasil diperbarui dan diterapkan.", "data": res}


@router.post("/template-desain/reset-default", summary="Reset Template ke Standar Resmi Bawaan")
def reset_template_design_to_default(
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_admin_or_staff),
):
    res = svc.reset_to_default_template(db, current_user)
    return {"status": "ok", "message": "Template desain berhasil di-reset ke standar resmi korporat bawaan.", "data": res}


@router.get("/template-desain/list", summary="Daftar Semua Template Desain Tersedia")
def list_template_designs(
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_any_authenticated),
):
    """Mengembalikan daftar semua template desain: default resmi dan template kustom tersimpan."""
    templates = svc.list_available_templates(db)
    categories = svc.collect_template_categories(templates)
    return {"status": "ok", "data": templates, "categories": categories}


@router.patch("/template-desain/{id_template}/meta", summary="Perbarui Metadata & Kategori Template Kustom")
def update_template_design_metadata(
    id_template: int,
    payload: TemplateMetadataUpdateRequest,
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_admin_or_staff),
):
    """Memperbarui nama, kategori katalog, dan catatan template kustom tanpa mengunggah ulang gambar."""
    res = svc.update_template_metadata(
        db=db,
        id_template=id_template,
        nama_template=payload.nama_template,
        kategori_template=payload.kategori_template,
        catatan=payload.catatan,
        current_user=current_user,
    )
    return {"status": "ok", "message": "Metadata & kategori template berhasil diperbarui.", "data": res}


@router.get("/template-desain/{id_template}/preview-image", summary="Pratinjau Gambar Spesifik Template Desain")
def preview_specific_template_image(
    id_template: int,
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_any_authenticated),
):
    """Mengembalikan data biner gambar template kustom tertentu berdasarkan ID (wajib login)."""
    img_bytes, mime_type = svc.get_template_bytes_by_id(db, id_template)
    return Response(
        content=img_bytes,
        media_type=mime_type,
        headers={
            "Content-Disposition": f'inline; filename="template_{id_template}.png"',
            "Cache-Control": "private, no-cache, no-store, must-revalidate",
        }
    )


@router.put("/template-desain/{id_template}/activate", summary="Jadikan Template Sebagai Template Aktif/Default")
def activate_template_design(
    id_template: int,
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_admin_or_staff),
):
    """Menetapkan salah satu template kustom yang sudah terunggah menjadi template aktif sistem."""
    res = svc.set_active_template(db, id_template, current_user)
    return {"status": "ok", "message": "Template berhasil ditetapkan sebagai template aktif.", "data": res}


@router.delete("/template-desain/{id_template}", summary="Hapus Template Kustom")
def delete_template_design(
    id_template: int,
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_admin_or_staff),
):
    """Menghapus template kustom dari sistem (tidak menghapus template standar resmi bawaan)."""
    res = svc.delete_custom_template(db, id_template, current_user)
    return {"status": "ok", "message": "Template kustom berhasil dihapus.", "data": res}


@router.get("/template-desain/{id_template}/layout", summary="Ambil Konfigurasi Tata Letak Template")
def get_template_layout_config(
    id_template: int,
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_any_authenticated),
):
    layout = svc.get_template_layout(db, id_template)
    id_dokumen_ttd = svc.get_template_signature_id(db, id_template)
    return {"status": "ok", "id_template": id_template, "id_dokumen_ttd": id_dokumen_ttd, "data": layout}


# Menautkan TTD digital default ke template sertifikat dan memperbarui konfigurasi tata letak 15 layer
@router.post("/template-desain/{id_template}/signature", summary="Tautkan / Unggah TTD Digital Default untuk Template")
def attach_template_signature(
    id_template: int,
    request: Request,
    file: Optional[UploadFile] = File(None),
    id_dokumen_ttd: Optional[int] = Form(None),
    remove_white_bg: bool = Form(True),
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_admin_or_staff),
):
    raw_bytes = None
    fn = "ttd.png"
    if file and file.filename:
        raw_bytes = read_upload_bytes_sync(file, max_bytes=svc.MAX_SIGNATURE_UPLOAD_BYTES)
        fn = file.filename
    res = svc.attach_signature_to_template(
        db=db,
        id_template=id_template,
        raw_bytes=raw_bytes,
        filename=fn,
        remove_white_bg=remove_white_bg,
        id_dokumen_ttd=id_dokumen_ttd,
        current_user=current_user,
        request=request,
    )
    return {"status": "ok", "message": "Tanda tangan digital template berhasil diperbarui.", "data": res}


@router.delete("/template-desain/{id_template}/signature", summary="Hapus TTD Digital Default dari Template")
def delete_template_signature(
    id_template: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_admin_or_staff),
):
    res = svc.detach_signature_from_template(
        db=db,
        id_template=id_template,
        current_user=current_user,
        request=request,
    )
    return {"status": "ok", "message": "Tanda tangan digital dilepaskan dari template.", "data": res}


@router.put("/template-desain/{id_template}/layout", summary="Perbarui Konfigurasi Tata Letak Template")
def update_template_layout_config(
    id_template: int,
    request: Request,
    payload: Dict[str, Any] = Body(...),
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_admin_or_staff),
):
    res = svc.update_template_layout(db, id_template, payload, current_user, request=request)
    return {"status": "ok", "message": "Konfigurasi tata letak template berhasil diperbarui.", "data": res}


@router.post("/template-desain/{id_template}/auto-layout", summary="Deteksi Otomatis Tata Letak Teks untuk Template")
def auto_detect_template_layout_config(
    id_template: int,
    sample_file: Optional[UploadFile] = File(None),
    gemini_api_key: str = Form(""),
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_admin_or_staff),
):
    sample_bytes = None
    sample_fn = None
    if sample_file and sample_file.filename:
        sample_bytes = read_upload_bytes_sync(sample_file, max_bytes=MAX_IMAGE_UPLOAD_BYTES)
        sample_fn = sample_file.filename
    res = svc.recalculate_template_layout(
        db=db,
        id_template=id_template,
        sample_bytes=sample_bytes,
        sample_filename=sample_fn,
        current_user=current_user,
        gemini_api_key=gemini_api_key,
    )
    return {"status": "ok", "message": "Tata letak teks berhasil dideteksi dan disesuaikan secara otomatis.", "data": res}


@router.get("/template-desain/{id_template}/preview-pdf", summary="Pratinjau PDF Template dengan Dummy Data")
def get_template_layout_preview_pdf(
    id_template: int,
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_any_authenticated),
):
    pdf_bytes = svc.generate_preview_for_template(db, id_template, layout_override=None)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'inline; filename="preview_template_{id_template}.pdf"',
            "Cache-Control": "no-store, no-cache, must-revalidate",
        }
    )


@router.post("/template-desain/{id_template}/preview-pdf", summary="Pratinjau PDF Template dengan Override Tata Letak")
def post_template_layout_preview_pdf(
    id_template: int,
    payload: Optional[TemplateLayoutPreviewRequest] = None,
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_any_authenticated),
):
    layout_override = payload.layout if payload else None
    sig_id = payload.id_dokumen_ttd if payload else None
    pdf_bytes = svc.generate_preview_for_template(
        db,
        id_template,
        layout_override=layout_override,
        id_dokumen_ttd=sig_id,
    )
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'inline; filename="preview_template_{id_template}.pdf"',
            "Cache-Control": "no-store, no-cache, must-revalidate",
        }
    )


@router.get("/{id_sertifikat}", summary="Detail Sertifikat Eksternal")
def get_single_certificate(
    id_sertifikat: int,
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_cert_read_access),
):
    return svc.get_certificate(db, id_sertifikat)


@router.put("/{id_sertifikat}", summary="Perbarui Metadata & PDF Sertifikat Eksternal")
def update_certificate_endpoint(
    id_sertifikat: int,
    payload: UpdateCertificateRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_admin_or_staff),
):
    res = svc.update_certificate(db, id_sertifikat, payload.model_dump(), current_user, request=request)
    return {"status": "ok", "message": "Data sertifikat berhasil diperbarui.", "data": res}


@router.get("/{id_sertifikat}/preview-pdf", summary="Preview PDF Sertifikat Eksternal (Inline Browser)")
def preview_external_certificate_pdf(
    id_sertifikat: int,
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_cert_read_access),
):
    cert = (
        db.query(SertifikatEksternal)
        .filter(
            SertifikatEksternal.id_sertifikat_eksternal == id_sertifikat,
            SertifikatEksternal.deleted_at.is_(None),
        )
        .first()
    )
    if not cert:
        raise HTTPException(status_code=404, detail="Sertifikat tidak ditemukan.")

    raw_bytes, presigned_url, _ = svc.get_or_generate_certificate_pdf(db, cert, prefer_presigned=True)
    if presigned_url:
        return RedirectResponse(url=presigned_url, status_code=307, headers={"Cache-Control": "private, no-store"})
    if not raw_bytes:
        raise HTTPException(status_code=404, detail="Berkas PDF sertifikat tidak ditemukan.")

    clean_fn = f"Sertifikat_{cert.nomor_sertifikat.replace('/', '_')}.pdf"
    return Response(
        content=raw_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": build_content_disposition(clean_fn, disposition="inline", fallback="preview.pdf"),
            "Cache-Control": "private, no-store",
        }
    )


@router.post("/{id_sertifikat}/revoke", summary="Cabut Status Keaslian Sertifikat Eksternal")
def revoke_external_certificate(
    id_sertifikat: int,
    payload: Optional[Dict[str, Any]] = Body(default=None),
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_admin_or_staff),
):
    reason = str((payload or {}).get("reason") or "Dicabut oleh administrator TDC").strip()
    data = svc.set_certificate_revocation(
        db, id_sertifikat, revoked=True, reason=reason, category="EKSTERNAL", current_user=current_user
    )
    return {"status": "ok", "message": "Sertifikat berhasil dicabut dan ditandai tidak berlaku.", "data": data}


@router.post("/{id_sertifikat}/restore", summary="Pulihkan Status Sertifikat Eksternal")
def restore_external_certificate(
    id_sertifikat: int,
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_admin_or_staff),
):
    data = svc.set_certificate_revocation(
        db, id_sertifikat, revoked=False, reason="", category="EKSTERNAL", current_user=current_user
    )
    return {"status": "ok", "message": "Status keaslian sertifikat berhasil dipulihkan.", "data": data}


@router.delete("/{id_sertifikat}", summary="Hapus Sertifikat Eksternal")
def delete_external_certificate(
    id_sertifikat: int,
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_admin_or_staff),
):
    svc.delete_certificate(db, id_sertifikat, current_user)
    return {"status": "ok", "message": "Sertifikat eksternal berhasil dihapus."}


# ==============================================================================
# ENDPOINT PUBLIK VERIFIKASI QR CODE SERTIFIKAT (TANPA BUTUH LOGIN)
# ==============================================================================
@router.get("/verify/{token}", summary="Data Publik Verifikasi Sertifikat Eksternal")
def verify_certificate_api(
    token: str,
    request: Request,
    db: Session = Depends(get_db),
):
    _check_api_verify_rate(request)
    data = svc.get_certificate_verification_data(db, token)
    if not data:
        raise HTTPException(status_code=404, detail="Sertifikat tidak ditemukan atau kode verifikasi tidak valid.")
    return {"status": "ok", "valid": not bool(data.get("is_revoked")), "data": data}


@router.get("/verify/{token}/download", summary="Unduh PDF Resmi dari QR Code Publik")
def download_verified_certificate_pdf(
    token: str,
    request: Request,
    db: Session = Depends(get_db),
):
    _check_api_verify_rate(request)
    res = svc.get_certificate_pdf_by_token(db, token)
    if not res:
        raise HTTPException(status_code=404, detail="Berkas PDF sertifikat tidak ditemukan.")
    pdf_bytes, filename = res
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": build_content_disposition(filename, disposition="attachment", fallback="sertifikat.pdf"),
            "Cache-Control": "no-cache, no-store, must-revalidate",
        }
    )


@router.get("/verify/{token}/pdf", summary="Inline PDF dari QR Code Publik")
def inline_verified_certificate_pdf(
    token: str,
    request: Request,
    db: Session = Depends(get_db),
):
    _check_api_verify_rate(request)
    res = svc.get_certificate_pdf_by_token(db, token)
    if not res:
        raise HTTPException(status_code=404, detail="Berkas PDF sertifikat tidak ditemukan.")
    pdf_bytes, filename = res
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": build_content_disposition(filename, disposition="inline", fallback="sertifikat.pdf"),
            "Cache-Control": "no-cache, no-store, must-revalidate",
        }
    )


@router.get("/verify/{token}/preview.png", summary="Pratinjau Gambar PNG Tajam dari QR Code Publik")
def preview_verified_certificate_png(
    token: str,
    request: Request,
    db: Session = Depends(get_db),
):
    _check_api_verify_rate(request)
    etag = svc.compute_certificate_preview_etag(db, token)
    if not etag:
        raise HTTPException(status_code=404, detail="Pratinjau gambar sertifikat tidak ditemukan.")
    if request.headers.get("if-none-match") == etag:
        return Response(
            status_code=status.HTTP_304_NOT_MODIFIED,
            headers={
                "ETag": etag,
                "Cache-Control": "public, max-age=3600",
            },
        )
    png_bytes = svc.render_certificate_preview_image_by_token(db, token)
    if not png_bytes:
        raise HTTPException(status_code=404, detail="Pratinjau gambar sertifikat tidak ditemukan.")
    return Response(
        content=png_bytes,
        media_type="image/png",
        headers={
            "ETag": etag,
            "Cache-Control": "public, max-age=3600",
        }
    )


