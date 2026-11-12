"""
Controller Sertifikat Pelatihan Eksternal (Non-NID)
PT PLN Nusantara Power Services (Divisi TDC)

PIC: Ahmad Dafa Salam (Lead Backend) & Theo Kawalisa Pinem (Database Engineer)
"""

import io
import urllib.parse
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Body, Depends, File, Form, HTTPException, Query, Response, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from config.database import get_db
from models.sertifikat_eksternal import SertifikatEksternal
from services.dokumen_service import read_dokumen
from services.rbac_middleware import require_admin_or_staff, require_any_authenticated
from services import sertifikat_eksternal_service as svc

router = APIRouter(prefix="/api/sertifikat-eksternal", tags=["Sertifikat Pelatihan Eksternal (Non-NID)"])


class SingleGenerateRequest(BaseModel):
    nomor_sertifikat: Optional[str] = Field(default="", description="Nomor sertifikat (kosongkan untuk otomatis)")
    nama_peserta: str = Field(..., description="Nama lengkap peserta eksternal")
    nid: Optional[str] = Field(default="", description="NID peserta jika ada")
    instansi: str = Field(..., description="Instansi / Perusahaan / Lembaga asal")
    email: Optional[str] = Field(default="", description="Email peserta")
    no_telepon: Optional[str] = Field(default="", description="Nomor telepon/HP")
    judul_pelatihan: str = Field(..., description="Judul program pelatihan")
    tgl_pelaksanaan: Optional[str] = Field(default="", description="Rentang tanggal pelaksanaan, mis. 4–7 Mei 2026")
    tgl_terbit: Optional[str] = Field(default="", description="Tanggal terbit YYYY-MM-DD")
    kota_terbit: Optional[str] = Field(default="Surabaya", description="Kota penerbitan")
    masa_berlaku_tahun: Optional[int] = Field(default=0, description="Masa berlaku dalam tahun (0 = Selamanya)")
    predikat: Optional[str] = Field(default="Lulus Kompeten", description="Predikat kelulusan")
    nama_penandatangan: Optional[str] = Field(default="WILLY SISKA", description="Nama atasan penandatangan")
    jabatan_penandatangan: Optional[str] = Field(default="Director Human Capital", description="Jabatan atasan")
    unit_penandatangan: Optional[str] = Field(default="PT PLN Nusantara Power Services", description="Unit penandatangan")
    id_template: Optional[int] = Field(default=None, description="ID template desain yang dipilih")
    layout_override: Optional[Dict[str, Any]] = Field(default=None, description="Override tata letak teks untuk uji coba")
    base_url: Optional[str] = Field(default="", description="Base URL aplikasi untuk link QR Code")


class TemplateLayoutPreviewRequest(BaseModel):
    layout: Optional[Dict[str, Any]] = Field(default=None, description="Konfigurasi tata letak teks untuk uji coba")


class UpdateCertificateRequest(BaseModel):
    nomor_sertifikat: Optional[str] = Field(default="", description="Nomor sertifikat")
    nama_peserta: str = Field(..., description="Nama lengkap peserta")
    nid: Optional[str] = Field(default="", description="NID peserta jika ada")
    instansi: str = Field(..., description="Instansi / Perusahaan")
    email: Optional[str] = Field(default="", description="Email peserta")
    no_telepon: Optional[str] = Field(default="", description="Nomor telepon/HP")
    judul_pelatihan: str = Field(..., description="Judul program pelatihan")
    tgl_pelaksanaan: Optional[str] = Field(default="", description="Rentang tanggal pelaksanaan")
    tgl_terbit: Optional[str] = Field(default="", description="Tanggal terbit YYYY-MM-DD")
    kota_terbit: Optional[str] = Field(default="Surabaya", description="Kota penerbitan")
    masa_berlaku_tahun: Optional[int] = Field(default=0, description="Masa berlaku dalam tahun (0 = Selamanya)")
    predikat: Optional[str] = Field(default="Lulus Kompeten", description="Predikat kelulusan")
    nama_penandatangan: Optional[str] = Field(default="WILLY SISKA", description="Nama atasan penandatangan")
    jabatan_penandatangan: Optional[str] = Field(default="Director Human Capital", description="Jabatan atasan")
    unit_penandatangan: Optional[str] = Field(default="PT PLN Nusantara Power Services", description="Unit penandatangan")
    id_template: Optional[int] = Field(default=None, description="ID template desain yang dipilih")
    base_url: Optional[str] = Field(default="", description="Base URL aplikasi untuk link QR Code")


class BulkGenerateRequest(BaseModel):
    rows: List[Dict[str, Any]] = Field(..., description="Daftar baris peserta hasil parse CSV/Excel")
    default_meta: Optional[Dict[str, Any]] = Field(default={}, description="Pengaturan default (judul, tanggal, dll)")


@router.get("", summary="Daftar Sertifikat Eksternal (Filter, Pencarian, & KPI)")
def get_external_certificates(
    q: str = Query("", description="Pencarian nama, nomor, instansi, atau judul"),
    judul: str = Query("", description="Filter judul pelatihan"),
    instansi: str = Query("", description="Filter instansi/perusahaan"),
    status: str = Query("", description="Filter status (AKTIF, ALWAYS_ACTIVE, EXPIRED)"),
    tahun: str = Query("", description="Filter tahun terbit"),
    page: int = Query(1, ge=1),
    per_page: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_any_authenticated),
):
    return svc.list_certificates(
        db=db,
        q=q,
        judul=judul,
        instansi=instansi,
        status_filter=status,
        tahun=tahun,
        page=page,
        per_page=per_page,
    )


@router.post("/generate", summary="Generate Sertifikat Eksternal Satuan")
def generate_single_certificate(
    payload: SingleGenerateRequest,
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_admin_or_staff),
):
    res = svc.create_single_certificate(db, payload.model_dump(), current_user)
    return {"status": "ok", "message": "Sertifikat berhasil digenerate.", "data": res}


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
async def parse_external_csv(
    file: UploadFile = File(...),
    current_user: Dict[str, Any] = Depends(require_admin_or_staff),
):
    raw = await file.read()
    if not raw:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Berkas kosong.")
    rows = svc.parse_participant_file(raw, file.filename or "data.csv")
    return {"status": "ok", "total_rows": len(rows), "rows": rows}


@router.post("/bulk-generate", summary="Generate Massal Sertifikat Eksternal dari Data CSV/Excel")
def bulk_generate_certificates(
    payload: BulkGenerateRequest,
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_admin_or_staff),
):
    res = svc.bulk_create_certificates(
        db=db,
        rows=payload.rows,
        default_meta=payload.default_meta or {},
        current_user=current_user,
    )
    return {"status": "ok", "message": f"Berhasil membuat {res['total_berhasil']} sertifikat.", "result": res}


@router.get("/template-csv", summary="Unduh Template CSV Baku Peserta Eksternal")
def download_csv_template():
    csv_text = svc.generate_csv_template()
    filename = "template_peserta_eksternal_pln_tdc.csv"
    return Response(
        content=csv_text.encode("utf-8-sig"),
        media_type="text/csv",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
        }
    )


@router.get("/export-excel", summary="Export Data Sertifikat Eksternal ke Excel")
def export_certificates_to_excel(
    q: str = Query("", description="Pencarian"),
    judul: str = Query("", description="Filter judul"),
    instansi: str = Query("", description="Filter instansi"),
    status: str = Query("", description="Filter status"),
    tahun: str = Query("", description="Filter tahun"),
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_any_authenticated),
):
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side

    res = svc.list_certificates(db, q=q, judul=judul, instansi=instansi, status_filter=status, tahun=tahun, page=1, per_page=1000)
    items = res["items"]

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Sertifikat Eksternal TDC"

    headers = [
        "No", "Nomor Sertifikat", "Nama Peserta", "Instansi / Perusahaan",
        "Email", "No. Telepon", "Judul Pelatihan", "Pelaksanaan",
        "Tanggal Terbit", "Masa Berlaku", "Status", "Predikat"
    ]
    ws.append(headers)

    header_fill = PatternFill(start_color="072440", end_color="072440", fill_type="solid")
    header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    for col_idx in range(1, len(headers) + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")

    for i, item in enumerate(items, start=1):
        ws.append([
            i,
            item["nomor_sertifikat"],
            item["nama_peserta"],
            item["instansi"],
            item["email"],
            item["no_telepon"],
            item["judul_pelatihan"],
            item["tgl_pelaksanaan"],
            item["tgl_terbit"],
            f"{item['masa_berlaku_tahun']} Tahun" if item['masa_berlaku_tahun'] > 0 else "Selamanya",
            item["status_masa_berlaku"],
            item["predikat"],
        ])

    # Auto-adjust column widths
    for col in ws.columns:
        max_len = max(len(str(cell.value or "")) for cell in col)
        col_letter = openpyxl.utils.get_column_letter(col[0].column)
        ws.column_dimensions[col_letter].width = max(max_len + 3, 12)

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)

    filename = "rekap_sertifikat_eksternal_pln_tdc.xlsx"
    return Response(
        content=buf.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
        }
    )


@router.get("/{id_sertifikat}/download-pdf", summary="Unduh File PDF Sertifikat Eksternal")
def download_external_certificate_pdf(
    id_sertifikat: int,
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_any_authenticated),
):
    cert = db.query(SertifikatEksternal).filter_by(id_sertifikat_eksternal=id_sertifikat).first()
    if not cert:
        raise HTTPException(status_code=404, detail="Sertifikat tidak ditemukan.")

    raw_bytes = None
    try:
        raw_bytes = svc.generate_certificate_pdf({
            "nomor_sertifikat": cert.nomor_sertifikat,
            "nama_peserta": cert.nama_peserta,
            "nid": cert.nid,
            "instansi": cert.instansi,
            "judul_pelatihan": cert.judul_pelatihan,
            "tgl_pelaksanaan": cert.tgl_pelaksanaan,
            "tgl_terbit": cert.tgl_terbit,
            "kota_terbit": cert.kota_terbit,
            "nama_penandatangan": cert.nama_penandatangan,
            "jabatan_penandatangan": cert.jabatan_penandatangan,
            "unit_penandatangan": cert.unit_penandatangan,
            "id_template": cert.id_template,
            "qr_token": cert.qr_token,
        }, db=db)
    except Exception:
        if cert.id_dokumen:
            doc = read_dokumen(db, cert.id_dokumen)
            if doc:
                raw_bytes = doc["bytes"]

    if not raw_bytes:
        raise HTTPException(status_code=404, detail="Berkas PDF sertifikat tidak ditemukan.")

    clean_fn = f"Sertifikat_{cert.nomor_sertifikat.replace('/', '_')}_{cert.nama_peserta.replace(' ', '_')}.pdf"
    return Response(
        content=raw_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{clean_fn}"; filename*=UTF-8\'\'{urllib.parse.quote(clean_fn)}',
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
):
    """
    Mengembalikan data biner gambar template aktif.
    Dapat diakses langsung oleh tag <img> pada peramban web tanpa Bearer header.
    """
    img_bytes, mime_type = svc.get_active_template_image(db)
    return Response(
        content=img_bytes,
        media_type=mime_type,
        headers={
            "Content-Disposition": 'inline; filename="template_preview.jpg"',
            "Cache-Control": "no-cache, no-store, must-revalidate",
            "Pragma": "no-cache",
            "Expires": "0",
        }
    )


@router.post("/template-desain/upload", summary="Unggah Desain Template Sertifikat Baru")
async def upload_template_design(
    file: UploadFile = File(...),
    sample_file: Optional[UploadFile] = File(None),
    catatan: str = Form(""),
    nama_template: str = Form(""),
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_admin_or_staff),
):
    raw_bytes = await file.read()
    if not raw_bytes:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Berkas gambar template tidak boleh kosong.")

    sample_bytes = None
    sample_fn = None
    if sample_file and sample_file.filename:
        sample_bytes = await sample_file.read()
        sample_fn = sample_file.filename

    res = svc.upload_custom_template(
        db=db,
        file_bytes=raw_bytes,
        filename=file.filename or "template.png",
        content_type=file.content_type or "image/png",
        catatan=catatan,
        nama_template=nama_template,
        sample_bytes=sample_bytes,
        sample_filename=sample_fn,
        current_user=current_user,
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
    return {"status": "ok", "data": templates}


@router.get("/template-desain/{id_template}/preview-image", summary="Pratinjau Gambar Spesifik Template Desain")
def preview_specific_template_image(
    id_template: int,
    db: Session = Depends(get_db),
):
    """Mengembalikan data biner gambar template kustom tertentu berdasarkan ID."""
    img_bytes, mime_type = svc.get_template_bytes_by_id(db, id_template)
    return Response(
        content=img_bytes,
        media_type=mime_type,
        headers={
            "Content-Disposition": f'inline; filename="template_{id_template}.png"',
            "Cache-Control": "public, max-age=3600",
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
    return {"status": "ok", "id_template": id_template, "data": layout}


@router.put("/template-desain/{id_template}/layout", summary="Perbarui Konfigurasi Tata Letak Template")
def update_template_layout_config(
    id_template: int,
    payload: Dict[str, Any] = Body(...),
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_admin_or_staff),
):
    res = svc.update_template_layout(db, id_template, payload, current_user)
    return {"status": "ok", "message": "Konfigurasi tata letak template berhasil diperbarui.", "data": res}


@router.post("/template-desain/{id_template}/auto-layout", summary="Deteksi Otomatis Tata Letak Teks untuk Template")
async def auto_detect_template_layout_config(
    id_template: int,
    sample_file: Optional[UploadFile] = File(None),
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_admin_or_staff),
):
    sample_bytes = None
    sample_fn = None
    if sample_file and sample_file.filename:
        sample_bytes = await sample_file.read()
        sample_fn = sample_file.filename
    res = svc.recalculate_template_layout(
        db=db,
        id_template=id_template,
        sample_bytes=sample_bytes,
        sample_filename=sample_fn,
        current_user=current_user,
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
    pdf_bytes = svc.generate_preview_for_template(db, id_template, layout_override=layout_override)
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
    current_user: Dict[str, Any] = Depends(require_any_authenticated),
):
    return svc.get_certificate(db, id_sertifikat)


@router.put("/{id_sertifikat}", summary="Perbarui Data & Atasan Sertifikat Eksternal (Regenerate PDF)")
def update_certificate_endpoint(
    id_sertifikat: int,
    payload: UpdateCertificateRequest,
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_admin_or_staff),
):
    res = svc.update_certificate(db, id_sertifikat, payload.model_dump(), current_user)
    return {"status": "ok", "message": "Data sertifikat dan dokumen PDF berhasil diperbarui.", "data": res}


@router.get("/{id_sertifikat}/preview-pdf", summary="Preview PDF Sertifikat Eksternal (Inline Browser)")
def preview_external_certificate_pdf(
    id_sertifikat: int,
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_any_authenticated),
):
    cert = db.query(SertifikatEksternal).filter_by(id_sertifikat_eksternal=id_sertifikat).first()
    if not cert:
        raise HTTPException(status_code=404, detail="Sertifikat tidak ditemukan.")

    raw_bytes = None
    try:
        raw_bytes = svc.generate_certificate_pdf({
            "nomor_sertifikat": cert.nomor_sertifikat,
            "nama_peserta": cert.nama_peserta,
            "nid": cert.nid,
            "instansi": cert.instansi,
            "judul_pelatihan": cert.judul_pelatihan,
            "tgl_pelaksanaan": cert.tgl_pelaksanaan,
            "tgl_terbit": cert.tgl_terbit,
            "kota_terbit": cert.kota_terbit,
            "nama_penandatangan": cert.nama_penandatangan,
            "jabatan_penandatangan": cert.jabatan_penandatangan,
            "unit_penandatangan": cert.unit_penandatangan,
            "id_template": cert.id_template,
            "qr_token": cert.qr_token,
        }, db=db)
    except Exception:
        if cert.id_dokumen:
            doc = read_dokumen(db, cert.id_dokumen)
            if doc:
                raw_bytes = doc["bytes"]

    if not raw_bytes:
        raise HTTPException(status_code=404, detail="Berkas PDF sertifikat tidak ditemukan.")

    clean_fn = f"Sertifikat_{cert.nomor_sertifikat.replace('/', '_')}.pdf"
    return Response(
        content=raw_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'inline; filename="{clean_fn}"',
            "Cache-Control": "private, no-store",
        }
    )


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
    db: Session = Depends(get_db),
):
    data = svc.get_certificate_verification_data(db, token)
    if not data:
        raise HTTPException(status_code=404, detail="Sertifikat tidak ditemukan atau kode verifikasi tidak valid.")
    return {"status": "ok", "valid": True, "data": data}


@router.get("/verify/{token}/download", summary="Unduh PDF Resmi dari QR Code Publik")
def download_verified_certificate_pdf(
    token: str,
    db: Session = Depends(get_db),
):
    res = svc.get_certificate_pdf_by_token(db, token)
    if not res:
        raise HTTPException(status_code=404, detail="Berkas PDF sertifikat tidak ditemukan.")
    pdf_bytes, filename = res
    quoted_fn = urllib.parse.quote(filename)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{quoted_fn}"; filename*=UTF-8\'\'{quoted_fn}',
            "Cache-Control": "public, max-age=3600",
        }
    )


@router.get("/verify/{token}/pdf", summary="Inline PDF dari QR Code Publik")
def inline_verified_certificate_pdf(
    token: str,
    db: Session = Depends(get_db),
):
    res = svc.get_certificate_pdf_by_token(db, token)
    if not res:
        raise HTTPException(status_code=404, detail="Berkas PDF sertifikat tidak ditemukan.")
    pdf_bytes, filename = res
    quoted_fn = urllib.parse.quote(filename)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'inline; filename="{quoted_fn}"',
            "Cache-Control": "public, max-age=3600",
        }
    )


@router.get("/verify/{token}/preview.png", summary="Pratinjau Gambar PNG Tajam dari QR Code Publik")
def preview_verified_certificate_png(
    token: str,
    db: Session = Depends(get_db),
):
    png_bytes = svc.render_certificate_preview_image_by_token(db, token)
    if not png_bytes:
        raise HTTPException(status_code=404, detail="Pratinjau gambar sertifikat tidak ditemukan.")
    return Response(
        content=png_bytes,
        media_type="image/png",
        headers={
            "Cache-Control": "public, max-age=3600",
        }
    )


