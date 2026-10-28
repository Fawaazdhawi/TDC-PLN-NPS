"""
Controller Sertifikasi (3/5 Tahun), Perpanjangan & History ACID, Pelatihan Non-Expired,
serta Dashboard Eksekutif Manajemen (Bar/Oval Chart + Toggle 'Lihat Detail')
PIC: Ahmad Dafa Salam (Dafa)

FASE 3:
- Daftar mendukung filter/sort/pagination di server (opsional; tanpa `page` = seluruh data).
- Endpoint multipart baru: simpan sertifikat + PDF (`/sertifikasi/with-pdf`) dan perpanjangan + PDF
  (`/sertifikasi/{id}/renew-with-pdf`) dalam SATU transaksi.
- PDF berversi di tabel `dokumen` (BYTEA, dioptimalkan ≤ 500 KB).
"""

import urllib.parse
from typing import Optional, Dict, Any, List

from fastapi import APIRouter, Depends, UploadFile, File, Form, HTTPException, Query, status
from fastapi.responses import Response
from pydantic import BaseModel, Field

from services.rbac_middleware import (
    require_any_authenticated,
    require_admin_or_staff,
    require_manajemen_access,
    require_admin,
    assert_viewer_self_access,
)
from services import sertifikasi_service as svc
from services.sertifikasi_service import _db_error  # noqa: F401 — dipakai modul lain

router = APIRouter(prefix="/api", tags=["2. Sertifikasi 3/5 Thn, History ACID, & Dashboard Manajemen (Dafa - Day 2)"])

MAX_PDF_BYTES = 4 * 1024 * 1024  # dipertahankan untuk kompatibilitas impor modul lain


class CreateSertifikasiRequest(BaseModel):
    id_pegawai: int = Field(..., description="ID Pegawai pemilik sertifikat")
    id_jenis_sertifikasi: int = Field(..., description="ID Master Jenis Sertifikasi (penentu masa berlaku 3 atau 5 tahun)")
    nomor_sertifikat: str = Field(..., description="Nomor resmi sertifikat")
    judul_sertifikasi: Optional[str] = Field(default="", description="Judul sertifikasi (kosongkan untuk otomatis dari Master)")
    tahun_sertifikasi: int = Field(..., description="Tahun sertifikasi (4 digit)")
    tgl_terbit: str = Field(..., description="Tanggal terbit format YYYY-MM-DD")
    nama_file_pdf: str = Field(default="scan_sertifikat.pdf", description="Nama file PDF yang diunggah")
    resource_code: Optional[str] = Field(default=None, description="Kode Resource 4 karakter korporat (mis. B6P5, N010)")
    level_skp: Optional[str] = Field(default=None, description="Jenjang Level SKP 1-9 (mis. Level 2 - PELAKSANA MADYA)")
    peran_skp: Optional[str] = Field(default=None, description="Peran kompetensi khusus SKP")
    institute_code: Optional[str] = Field(default=None, description="Kode institusi D001 / D002")
    subfolder_ftp: Optional[str] = Field(default=None, description="Subfolder kategori arsip FTP Synology")


class RenewSertifikasiRequest(BaseModel):
    nomor_sertifikat_baru: str = Field(..., description="Nomor sertifikat periode perpanjangan baru")
    tahun_sertifikasi_baru: int = Field(..., description="Tahun perpanjangan baru (4 digit)")
    tgl_terbit_baru: str = Field(..., description="Tanggal terbit baru format YYYY-MM-DD")
    nama_file_pdf_baru: str = Field(default="scan_perpanjangan.pdf", description="Nama file PDF sertifikat baru")
    require_old_pdf: bool = Field(default=False, description="Wajibkan sertifikat lama sudah punya scan PDF sebelum diperpanjang")
    enforce_old_scan: bool = Field(default=False, description="Alias require_old_pdf")


class BulkDownloadZipRequest(BaseModel):
    ids: Optional[List[int]] = Field(default=None, description="Daftar ID yang akan diunduh ke dalam .ZIP (kosong = semua)")
    folder_mode: str = Field(default="flat", description="flat | ftp_synology")
    include_manifest: bool = Field(default=True, description="Sertakan manifest_export.xlsx format 17 kolom Cert Manager v3.0")


class CreatePelatihanRequest(BaseModel):
    id_pegawai: int = Field(..., description="ID Pegawai peserta pelatihan")
    judul_pelatihan: str = Field(..., description="Judul pelatihan (Non-Expired)")
    penyelenggara: str = Field(default="PLN Corporate University", description="Lembaga penyelenggara")
    tahun_pelaksanaan: int = Field(..., description="Tahun pelaksanaan")
    tgl_mulai: Optional[str] = Field(default=None, description="Tanggal mulai YYYY-MM-DD")
    tgl_selesai: Optional[str] = Field(default=None, description="Tanggal selesai YYYY-MM-DD")


class BulkDeleteRequest(BaseModel):
    ids: List[int] = Field(..., description="Daftar ID yang akan dihapus secara massal")


def _pdf_response(content: bytes, mime: str, filename: str, download: bool) -> Response:
    clean_fn = (filename or "dokumen.pdf").replace('"', '').replace('\n', '').replace('\r', '')
    if not clean_fn.lower().endswith(".pdf"):
        clean_fn += ".pdf"
    disp_mode = "attachment" if download else "inline"
    return Response(
        content=content,
        media_type=mime or "application/pdf",
        headers={
            "Content-Disposition": f'{disp_mode}; filename="{clean_fn}"; filename*=UTF-8\'\'{urllib.parse.quote(clean_fn)}',
            "Cache-Control": "private, no-store",
        },
    )


async def _read_upload(file: Optional[UploadFile]) -> Optional[bytes]:
    if file is None:
        return None
    from services.dokumen_service import validate_pdf_upload
    raw = await file.read()
    if not raw:
        return None
    return validate_pdf_upload(raw, file.content_type)


# ==============================================================================
# 1. DASHBOARD EKSEKUTIF
# ==============================================================================
@router.get("/dashboard/summary", summary="Statistik Bar/Oval Chart (Hijau-Kuning-Merah), per unit, antrian tindakan & tren")
def get_dashboard_summary_endpoint(
    tahun: Optional[int] = None,
    include_detail: bool = True,
    current_user: Dict[str, Any] = Depends(require_manajemen_access),
) -> Dict[str, Any]:
    summary = svc.get_executive_dashboard_summary(tahun=tahun, include_detail=include_detail)
    summary["mvc_trace"] = {
        "view_target": "ManajemenDashboardView (ChartComponent + TabelRincianView)",
        "controller": "DashboardController.get_dashboard_summary",
        "model_queried": "SertifikasiModel GROUP BY status/unit",
        "actor_role": current_user.get("role"),
    }
    return summary


# ==============================================================================
# 1.5. BOOTSTRAP TERPADU (ANTI COLD-START LAG & POOL STARVATION)
# ==============================================================================
@router.get("/bootstrap", summary="Kompilasi Data Awal Sistem (1 Koneksi DB Tunggal, Anti Cold-Start Lag)")
def get_bootstrap_data(
    current_user: Dict[str, Any] = Depends(require_any_authenticated),
) -> Dict[str, Any]:
    """
    Menyajikan seluruh dataset inisial dasbor & tabel dalam SATU round-trip HTTP dan SATU sesi DB:
    - Mengeliminasi connection pool starvation pada serverless / Neon PostgreSQL cold start.
    - Menghindari 7 request paralel bersamaan yang membuat indikator status DB sempat merah.
    """
    from models import MasterJenisSertifikasi, Pegawai, KodeJabatan
    from config.database import SessionLocal, init_database
    from sqlalchemy.orm import joinedload

    init_database()
    role = current_user.get("role")
    is_viewer = (role == "viewer")
    viewer_peg_id = int(current_user["id_pegawai"]) if is_viewer and current_user.get("id_pegawai") else None

    # Sertifikasi, Pelatihan, Riwayat
    sert_res = svc.query_sertifikasi(id_pegawai=viewer_peg_id)
    lat_res = svc.list_pelatihan(id_pegawai=viewer_peg_id)
    riw_rows = svc.list_all_riwayat(id_pegawai=viewer_peg_id)
    dash_res = svc.get_executive_dashboard_summary(include_detail=False) if not is_viewer else None

    with SessionLocal() as db:
        master_rows = [m.to_dict() for m in db.query(MasterJenisSertifikasi).order_by(MasterJenisSertifikasi.kode_sertifikasi.asc()).all()]
        peg_q = db.query(Pegawai).options(joinedload(Pegawai.jabatan)).filter(Pegawai.deleted_at.is_(None))
        if is_viewer and viewer_peg_id:
            peg_q = peg_q.filter(Pegawai.id_pegawai == viewer_peg_id)
        peg_rows = [p.to_dict() for p in peg_q.order_by(Pegawai.nama_lengkap.asc()).all()]
        jab_rows = [j.to_dict() for j in db.query(KodeJabatan).order_by(KodeJabatan.kode_jabatan.asc()).all()] if role in ("admin", "staff", "manajemen") else []

    return {
        "status": "success",
        "data": {
            "master": master_rows,
            "pegawai": peg_rows,
            "sertifikasi": sert_res.get("data", []),
            "pelatihan": lat_res.get("data", []),
            "riwayat": riw_rows,
            "dashboard": dash_res,
            "jabatan": jab_rows,
        },
    }


# ==============================================================================
# 2. DAFTAR & INPUT SERTIFIKASI
# ==============================================================================
@router.get("/master-sertifikasi-options", summary="Daftar Referensi Kode Sertifikasi & Durasi 3/5 Tahun")
def get_master_sertifikasi_options(current_user: Dict[str, Any] = Depends(require_any_authenticated)) -> Dict[str, Any]:
    return {"status": "success", "data": svc.list_master_sertifikasi_options()}


@router.get("/sertifikasi", summary="Daftar Sertifikasi (filter/sort/pagination di server; Viewer otomatis hanya miliknya)")
def get_sertifikasi_list(
    id_pegawai: Optional[int] = None,
    nid: Optional[str] = Query(None, description="Filter berdasarkan NID pegawai"),
    status_masa_berlaku: Optional[str] = Query(None, description="AKTIF / WARNING / EXPIRED"),
    q: Optional[str] = Query(None, description="Cari nama / NID / judul / nomor sertifikat / Resource Code"),
    tahun: Optional[int] = None,
    kode_sertifikasi: Optional[str] = None,
    resource_code: Optional[str] = None,
    unit_kerja: Optional[str] = None,
    sisa_min: Optional[int] = Query(None, description="Sisa hari minimum (mis. 0)"),
    sisa_max: Optional[int] = Query(None, description="Sisa hari maksimum (mis. 30)"),
    sort: str = Query("tgl_expired", description="tgl_expired | tgl_terbit | tahun | judul | nama | nid | unit | nomor"),
    order: str = Query("asc", pattern="^(asc|desc)$"),
    page: Optional[int] = Query(None, ge=1, description="Isi untuk mengaktifkan pagination"),
    page_size: int = Query(50, ge=1, le=500),
    current_user: Dict[str, Any] = Depends(require_any_authenticated),
) -> Dict[str, Any]:
    if current_user.get("role") == "viewer":
        id_pegawai = int(current_user["id_pegawai"])
    res = svc.query_sertifikasi(id_pegawai=id_pegawai, status_value=status_masa_berlaku, q=nid or q, tahun=tahun,
                                kode_sertifikasi=kode_sertifikasi, resource_code=resource_code, unit_kerja=unit_kerja,
                                sisa_min=sisa_min, sisa_max=sisa_max, sort=sort, order=order, page=page, page_size=page_size)
    return {"status": "success", **res}


@router.post("/sertifikasi", summary="Input Sertifikasi Baru + Hitung Otomatis 3/5 Tahun (MVC 2)")
def create_sertifikasi_endpoint(
    payload: CreateSertifikasiRequest,
    current_user: Dict[str, Any] = Depends(require_admin_or_staff),
) -> Dict[str, Any]:
    record = svc.create_new_sertifikasi(
        id_pegawai=payload.id_pegawai, id_jenis_sertifikasi=payload.id_jenis_sertifikasi,
        nomor_sertifikat=payload.nomor_sertifikat, judul_sertifikasi=payload.judul_sertifikasi or "",
        tahun_sertifikasi=payload.tahun_sertifikasi, tgl_terbit=payload.tgl_terbit,
        original_pdf_filename=payload.nama_file_pdf, user=current_user,
        resource_code=payload.resource_code, level_skp=payload.level_skp, peran_skp=payload.peran_skp,
        institute_code=payload.institute_code, subfolder_ftp=payload.subfolder_ftp,
    )
    return {
        "status": "success",
        "message": f"Sertifikasi berhasil disimpan dengan masa berlaku {record['masa_berlaku_tahun']} tahun (Expired: {record['tgl_expired']}).",
        "data": record,
        "mvc_trace": {"view_origin": "SertifikasiModalView", "controller": "SertifikasiController.create",
                      "model_queried": "MasterSertifikasiModel -> SertifikasiModel", "next_view": "SertifikasiTableView"},
    }


@router.post("/sertifikasi/with-pdf", summary="Input Sertifikasi Baru + Scan PDF dalam SATU transaksi (multipart)")
async def create_sertifikasi_with_pdf_endpoint(
    id_pegawai: int = Form(...),
    id_jenis_sertifikasi: int = Form(...),
    nomor_sertifikat: str = Form(...),
    tahun_sertifikasi: int = Form(...),
    tgl_terbit: str = Form(...),
    judul_sertifikasi: Optional[str] = Form(default=""),
    resource_code: Optional[str] = Form(default=None),
    level_skp: Optional[str] = Form(default=None),
    peran_skp: Optional[str] = Form(default=None),
    institute_code: Optional[str] = Form(default=None),
    subfolder_ftp: Optional[str] = Form(default=None),
    file: Optional[UploadFile] = File(default=None),
    current_user: Dict[str, Any] = Depends(require_admin_or_staff),
) -> Dict[str, Any]:
    raw = await _read_upload(file)
    record = svc.create_new_sertifikasi(
        id_pegawai=id_pegawai, id_jenis_sertifikasi=id_jenis_sertifikasi, nomor_sertifikat=nomor_sertifikat,
        judul_sertifikasi=judul_sertifikasi or "", tahun_sertifikasi=tahun_sertifikasi, tgl_terbit=tgl_terbit,
        original_pdf_filename=(file.filename if file and file.filename else "scan_sertifikat.pdf"),
        pdf_bytes=raw, user=current_user, resource_code=resource_code, level_skp=level_skp,
        peran_skp=peran_skp, institute_code=institute_code, subfolder_ftp=subfolder_ftp,
    )
    msg = f"Sertifikasi tersimpan (berlaku s/d {record['tgl_expired']})"
    msg += " beserta scan PDF." if record["pdf_tersimpan"] else ". Scan PDF belum dilampirkan."
    return {"status": "success", "message": msg, "data": record}


# ==============================================================================
# 3. PERPANJANGAN & RIWAYAT
# ==============================================================================
@router.post("/sertifikasi/{id_sertifikasi}/renew", summary="Perpanjang Sertifikat & Arsipkan Periode Lama (MVC 2)")
def renew_sertifikasi_endpoint(
    id_sertifikasi: int,
    payload: RenewSertifikasiRequest,
    require_old_pdf: bool = Query(False, description="Set true untuk menolak perpanjangan jika scan PDF lama belum ada"),
    current_user: Dict[str, Any] = Depends(require_admin_or_staff),
) -> Dict[str, Any]:
    enforce_old = bool(require_old_pdf or payload.require_old_pdf or payload.enforce_old_scan)
    result = svc.renew_existing_sertifikasi(
        id_sertifikasi=id_sertifikasi, nomor_sertifikat_baru=payload.nomor_sertifikat_baru,
        tahun_sertifikasi_baru=payload.tahun_sertifikasi_baru, tgl_terbit_baru=payload.tgl_terbit_baru,
        archived_by_user_id=int(current_user["id_user"]), original_pdf_filename=payload.nama_file_pdf_baru,
        user=current_user, require_old_pdf=enforce_old,
    )
    return {
        "status": "success",
        "message": "Perpanjangan sertifikat berhasil! Data & berkas PDF lama diarsipkan ke riwayat dan tetap tersimpan utuh.",
        "updated_sertifikasi": result["updated_sertifikasi"],
        "archived_history": result["archived_history"],
        "mvc_trace": {"view_origin": "SertifikasiModalView (Mode: Perpanjangan)",
                      "controller": "SertifikasiController.renew (ACID Transaction)",
                      "model_queried": "SertifikasiModel -> INSERT RiwayatSertifikasiModel -> UPDATE SertifikasiModel",
                      "next_view": "RiwayatModalView / SertifikasiTableView"},
    }


@router.post("/sertifikasi/{id_sertifikasi}/renew-with-pdf", summary="Perpanjangan + Scan PDF Baru dalam SATU transaksi (multipart)")
async def renew_sertifikasi_with_pdf_endpoint(
    id_sertifikasi: int,
    nomor_sertifikat_baru: str = Form(...),
    tgl_terbit_baru: str = Form(...),
    tahun_sertifikasi_baru: Optional[int] = Form(default=None),
    require_old_pdf: bool = Form(default=True, description="Aturan TDC: wajib ada scan sertifikat lama sebelum diperpanjang"),
    file: UploadFile = File(...),
    file_lama: Optional[UploadFile] = File(default=None, description="Opsional: unggah scan sertifikat lama jika periode sebelumnya belum punya scan PDF"),
    current_user: Dict[str, Any] = Depends(require_admin_or_staff),
) -> Dict[str, Any]:
    raw = await _read_upload(file)
    if raw is None:
        raise HTTPException(status_code=400, detail="Scan PDF sertifikat baru wajib dilampirkan untuk perpanjangan.")
    raw_old = await _read_upload(file_lama)
    tahun = tahun_sertifikasi_baru or int(str(tgl_terbit_baru)[:4])
    result = svc.renew_existing_sertifikasi(
        id_sertifikasi=id_sertifikasi, nomor_sertifikat_baru=nomor_sertifikat_baru, tahun_sertifikasi_baru=tahun,
        tgl_terbit_baru=tgl_terbit_baru, archived_by_user_id=int(current_user["id_user"]),
        original_pdf_filename=file.filename or "scan_perpanjangan.pdf", pdf_bytes=raw, user=current_user,
        old_pdf_bytes=raw_old, old_pdf_filename=(file_lama.filename if file_lama and file_lama.filename else "scan_sertifikat_lama.pdf"),
        require_old_pdf=require_old_pdf,
    )
    return {"status": "success",
            "message": "Perpanjangan & scan PDF baru tersimpan. Data dan scan periode lama tersimpan di riwayat.",
            **result}


@router.get("/sertifikasi/{id_sertifikasi}/riwayat", summary="Lihat Daftar History Sertifikat Lama yang Diarsipkan")
def get_riwayat_sertifikasi_endpoint(
    id_sertifikasi: int,
    current_user: Dict[str, Any] = Depends(require_any_authenticated),
) -> Dict[str, Any]:
    if current_user.get("role") == "viewer":
        owner = svc.get_sertifikasi_owner_id(id_sertifikasi)
        if owner is None:
            raise HTTPException(status_code=404, detail="Sertifikasi tidak ditemukan.")
        assert_viewer_self_access(current_user, owner)
    history_rows = svc.list_riwayat_by_sertifikasi(id_sertifikasi)
    return {
        "status": "success", "id_sertifikasi_asal": id_sertifikasi, "total_history": len(history_rows),
        "history": history_rows,
        "mvc_trace": {"view_target": "RiwayatModalView", "controller": "SertifikasiController.get_riwayat",
                      "model_queried": "RiwayatSertifikasiModel (riwayat_sertifikasi)"},
    }


@router.get("/riwayat", summary="Daftar Seluruh Riwayat / Arsip Sertifikasi")
def get_all_riwayat_endpoint(current_user: Dict[str, Any] = Depends(require_any_authenticated)) -> Dict[str, Any]:
    id_peg = int(current_user.get("id_pegawai", -1)) if current_user.get("role") == "viewer" else None
    rows = svc.list_all_riwayat(id_pegawai=id_peg)
    return {"status": "success", "total": len(rows), "data": rows}


# ==============================================================================
# 4. PELATIHAN (NON-EXPIRED)
# ==============================================================================
@router.get("/pelatihan", summary="Daftar Pelatihan Pegawai (Non-Expired)")
def get_pelatihan_list(
    q: Optional[str] = None,
    tahun: Optional[int] = None,
    unit_kerja: Optional[str] = None,
    id_pegawai: Optional[int] = None,
    page: Optional[int] = Query(None, ge=1),
    page_size: int = Query(50, ge=1, le=500),
    current_user: Dict[str, Any] = Depends(require_any_authenticated),
) -> Dict[str, Any]:
    if current_user.get("role") == "viewer":
        id_pegawai = int(current_user.get("id_pegawai", -1))
    res = svc.list_pelatihan(id_pegawai=id_pegawai, q=q, tahun=tahun, unit_kerja=unit_kerja, page=page, page_size=page_size)
    return {"status": "success", "is_non_expired_rule": True, **res}


@router.post("/pelatihan", summary="Input Pelatihan Baru (Tanpa Masa Expired)")
def create_pelatihan_endpoint(
    payload: CreatePelatihanRequest,
    current_user: Dict[str, Any] = Depends(require_admin_or_staff),
) -> Dict[str, Any]:
    record = svc.create_new_pelatihan(
        id_pegawai=payload.id_pegawai, judul_pelatihan=payload.judul_pelatihan, penyelenggara=payload.penyelenggara,
        tahun_pelaksanaan=payload.tahun_pelaksanaan, tgl_mulai=payload.tgl_mulai, tgl_selesai=payload.tgl_selesai,
        user=current_user,
    )
    return {"status": "success",
            "message": "Data pelatihan berhasil disimpan (Kategori: Non-Expired / Tanpa Masa Kadaluarsa).",
            "data": record}


# ==============================================================================
# 5. HAPUS (ADMIN ONLY)
# ==============================================================================
@router.delete("/sertifikasi/{id_sertifikasi}", summary="Hapus Data Sertifikasi (Admin Only)")
def delete_sertifikasi_endpoint(id_sertifikasi: int, current_user: Dict[str, Any] = Depends(require_admin)) -> Dict[str, Any]:
    if not svc.delete_sertifikasi(id_sertifikasi, current_user):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Sertifikasi ID {id_sertifikasi} tidak ditemukan.")
    return {"status": "success", "message": f"Data sertifikasi ID {id_sertifikasi} dan riwayat terkait berhasil dihapus.",
            "id_sertifikasi": id_sertifikasi}


@router.post("/sertifikasi/bulk-delete", summary="Hapus Massal Sertifikasi (Admin Only)")
def bulk_delete_sertifikasi_endpoint(payload: BulkDeleteRequest, current_user: Dict[str, Any] = Depends(require_admin)) -> Dict[str, Any]:
    n = svc.delete_sertifikasi_bulk(payload.ids, current_user)
    return {"status": "success", "message": f"{n} data sertifikasi berhasil dihapus.", "deleted_count": n}


@router.delete("/pelatihan/{id_pelatihan}", summary="Hapus Data Pelatihan (Admin Only)")
def delete_pelatihan_endpoint(id_pelatihan: int, current_user: Dict[str, Any] = Depends(require_admin)) -> Dict[str, Any]:
    if not svc.delete_pelatihan(id_pelatihan, current_user):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Pelatihan ID {id_pelatihan} tidak ditemukan.")
    return {"status": "success", "message": f"Data pelatihan ID {id_pelatihan} berhasil dihapus.", "id_pelatihan": id_pelatihan}


@router.post("/pelatihan/bulk-delete", summary="Hapus Massal Pelatihan (Admin Only)")
def bulk_delete_pelatihan_endpoint(payload: BulkDeleteRequest, current_user: Dict[str, Any] = Depends(require_admin)) -> Dict[str, Any]:
    n = svc.delete_pelatihan_bulk(payload.ids, current_user)
    return {"status": "success", "message": f"{n} data pelatihan berhasil dihapus.", "deleted_count": n}


# ==============================================================================
# 6. UNGGAH & UNDUH PDF (TABEL `dokumen`, BERVERSI)
# ==============================================================================
@router.post("/sertifikasi/{id_sertifikasi}/upload-pdf", summary="Unggah / Ganti Scan PDF Sertifikat (periode aktif)")
async def upload_sertifikasi_pdf_endpoint(
    id_sertifikasi: int,
    file: UploadFile = File(...),
    nid: Optional[str] = Form(default=None),
    nama: Optional[str] = Form(default=None),
    kode_sertifikasi: Optional[str] = Form(default=None),
    tahun: Optional[int] = Form(default=None),
    judul: Optional[str] = Form(default=None),
    current_user: Dict[str, Any] = Depends(require_admin_or_staff),
) -> Dict[str, Any]:
    """Field nid/nama/kode/tahun/judul tidak lagi dipakai (nama baku dihitung dari database) — tetap diterima demi kompatibilitas."""
    raw = await _read_upload(file)
    if raw is None:
        raise HTTPException(status_code=400, detail="Berkas PDF kosong.")
    res = svc.upload_sertifikasi_pdf(id_sertifikasi, raw, current_user)
    meta = res["dokumen"]
    return {
        "status": "success",
        "message": f"Berkas PDF tersimpan sebagai {res['file_name']} ({meta['ukuran'] // 1024} KB).",
        "storage": {"provider": "neon_postgresql", "file_pdf_path": res["download_url"], **meta},
        "download_url": res["download_url"],
    }


@router.get("/sertifikasi/{id_sertifikasi}/download-pdf", summary="Unduh / Pratinjau Scan PDF Sertifikat")
@router.get("/sertifikasi/{id_sertifikasi}/{filename}", summary="Unduh Berkas dengan URL Berakhiran Nama File Standar")
def download_sertifikasi_pdf_endpoint(
    id_sertifikasi: int,
    filename: Optional[str] = None,
    download: Optional[bool] = False,
    current_user: Dict[str, Any] = Depends(require_any_authenticated),
):
    owner = svc.get_sertifikasi_owner_id(id_sertifikasi)
    if owner is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Sertifikasi tidak ditemukan.")
    assert_viewer_self_access(current_user, owner)
    doc = svc.get_sertifikasi_pdf(id_sertifikasi)
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Scan PDF untuk sertifikat ini belum diunggah.")
    if filename and filename.lower() in ("download-pdf", "download-pdf.pdf"):
        filename = None
    return _pdf_response(doc["bytes"], doc["mime_type"], filename or doc["file_name"], bool(download))


@router.post("/pelatihan/{id_pelatihan}/upload-pdf", summary="Unggah / Ganti Scan PDF Bukti Pelatihan")
async def upload_pelatihan_pdf_endpoint(
    id_pelatihan: int,
    file: UploadFile = File(...),
    current_user: Dict[str, Any] = Depends(require_admin_or_staff),
) -> Dict[str, Any]:
    raw = await _read_upload(file)
    if raw is None:
        raise HTTPException(status_code=400, detail="Berkas PDF kosong.")
    res = svc.upload_pelatihan_pdf(id_pelatihan, raw, current_user)
    return {"status": "success",
            "message": f"Berkas PDF pelatihan tersimpan sebagai {res['file_name']} ({res['dokumen']['ukuran'] // 1024} KB).",
            "download_url": res["download_url"], "dokumen": res["dokumen"]}


@router.get("/pelatihan/{id_pelatihan}/download-pdf", summary="Unduh / Pratinjau Scan PDF Pelatihan")
@router.get("/pelatihan/{id_pelatihan}/{filename}", summary="Unduh Berkas Pelatihan dengan URL Berakhiran Nama File Standar")
def download_pelatihan_pdf_endpoint(
    id_pelatihan: int,
    filename: Optional[str] = None,
    download: Optional[bool] = False,
    current_user: Dict[str, Any] = Depends(require_any_authenticated),
):
    owner = svc.get_pelatihan_owner_id(id_pelatihan)
    if owner is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Data pelatihan tidak ditemukan.")
    assert_viewer_self_access(current_user, owner)
    doc = svc.get_pelatihan_pdf(id_pelatihan)
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Bukti PDF untuk pelatihan ini belum diunggah.")
    if filename and filename.lower() in ("download-pdf", "download-pdf.pdf"):
        filename = None
    return _pdf_response(doc["bytes"], doc["mime_type"], filename or doc["file_name"], bool(download))


@router.get("/riwayat/{id_riwayat}/download-pdf", summary="Unduh Scan PDF Sertifikat Periode Lama (Arsip)")
@router.get("/riwayat/{id_riwayat}/{filename}", summary="Unduh Scan PDF Arsip dengan Nama File Standar")
def download_riwayat_pdf_endpoint(
    id_riwayat: int,
    filename: Optional[str] = None,
    download: Optional[bool] = False,
    current_user: Dict[str, Any] = Depends(require_any_authenticated),
):
    doc = svc.get_riwayat_pdf(id_riwayat)
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Arsip riwayat tidak ditemukan.")
    assert_viewer_self_access(current_user, int(doc["id_pegawai"]))
    if not doc["bytes"]:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Scan PDF untuk periode lama ini tidak tersedia.")
    if filename and filename.lower() in ("download-pdf", "download-pdf.pdf"):
        filename = None
    return _pdf_response(doc["bytes"], doc["mime_type"], filename or doc["file_name"] or f"riwayat_{id_riwayat}.pdf", bool(download))


@router.post("/dokumen/unggah-berdasarkan-nama", summary="Unggah 1 PDF bernama {NID}_{Nama}_{Judul}.pdf → otomatis dicocokkan")
async def upload_pdf_by_filename(
    file: UploadFile = File(...),
    timpa: bool = Query(False, description="true = ganti scan yang sudah ada"),
    current_user: Dict[str, Any] = Depends(require_admin_or_staff),
) -> Dict[str, Any]:
    """
    Untuk unggahan massal hasil aplikasi 'sertifikat manager': frontend mengirim berkas satu per satu
    (batas body Vercel 4,5 MB). Nama berkas dicocokkan PERSIS dengan nama baku di database.
    """
    raw = await _read_upload(file)
    if raw is None:
        raise HTTPException(status_code=400, detail="Berkas PDF kosong.")
    m = svc.match_pdf_filename(file.filename or "")
    if not m["cocok"]:
        raise HTTPException(status_code=404, detail={"status": "error", "error_code": "TIDAK_COCOK", "message": m["pesan"],
                                                     "kandidat": m.get("kandidat", [])})
    if m["sudah_ada_pdf"] and not timpa:
        raise HTTPException(status_code=409, detail={"status": "error", "error_code": "SUDAH_ADA_PDF",
                                                     "message": f"{m['file_name']} sudah memiliki scan. Centang 'Timpa' untuk mengganti."})
    res = (svc.upload_sertifikasi_pdf(m["id"], raw, current_user) if m["jenis"] == "sertifikasi"
           else svc.upload_pelatihan_pdf(m["id"], raw, current_user))
    return {"status": "success", "jenis": m["jenis"], "id": m["id"], "pegawai": m["pegawai"],
            "file_name": res["file_name"], "dokumen": res["dokumen"],
            "message": f"{res['file_name']} tersimpan ({res['dokumen']['ukuran'] // 1024} KB)."}


@router.get("/dokumen/statistik", summary="Pemakaian penyimpanan PDF di Neon (Admin)")
def dokumen_statistik(current_user: Dict[str, Any] = Depends(require_admin)) -> Dict[str, Any]:
    from config.database import SessionLocal
    from services.dokumen_service import storage_usage
    db = SessionLocal()
    try:
        return {"status": "success", "data": storage_usage(db)}
    finally:
        db.close()


# ==============================================================================
# 7. BULK DOWNLOAD .ZIP (SERTIFIKASI & PELATIHAN) + STRUKTUR FTP SYNOLOGY (R-08)
# ==============================================================================
@router.post("/sertifikasi/bulk-download-zip", summary="Unduh Massal Sertifikasi Terpilih sebagai .ZIP Tunggal")
def bulk_download_sertifikasi_zip_endpoint(
    payload: BulkDownloadZipRequest,
    current_user: Dict[str, Any] = Depends(require_any_authenticated),
):
    viewer_id = int(current_user["id_pegawai"]) if current_user.get("role") == "viewer" else None
    zip_bytes, total_rows, pdf_count = svc.build_sertifikasi_bulk_zip(
        ids=payload.ids,
        folder_mode=payload.folder_mode,
        include_manifest=payload.include_manifest,
        viewer_id_pegawai=viewer_id,
    )
    fname = "Paket_FTP_Synology_Sertifikasi_TDC.zip" if payload.folder_mode == "ftp_synology" else "Paket_Sertifikasi_TDC_PLN.zip"
    return Response(
        content=zip_bytes,
        media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="{fname}"',
            "X-Total-Records": str(total_rows),
            "X-PDF-Included": str(pdf_count),
        },
    )


@router.post("/pelatihan/bulk-download-zip", summary="Unduh Massal Bukti Pelatihan Terpilih sebagai .ZIP Tunggal")
def bulk_download_pelatihan_zip_endpoint(
    payload: BulkDownloadZipRequest,
    current_user: Dict[str, Any] = Depends(require_any_authenticated),
):
    viewer_id = int(current_user["id_pegawai"]) if current_user.get("role") == "viewer" else None
    zip_bytes, total_rows, pdf_count = svc.build_pelatihan_bulk_zip(
        ids=payload.ids,
        folder_mode=payload.folder_mode,
        include_manifest=payload.include_manifest,
        viewer_id_pegawai=viewer_id,
    )
    fname = "Paket_FTP_Synology_Pelatihan_TDC.zip" if payload.folder_mode == "ftp_synology" else "Paket_Pelatihan_TDC_PLN.zip"
    return Response(
        content=zip_bytes,
        media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="{fname}"',
            "X-Total-Records": str(total_rows),
            "X-PDF-Included": str(pdf_count),
        },
    )


# ==============================================================================
# 8. PENCARIAN KATALOG ARSIP FTP SYNOLOGY (82.989 FILE — R-10) & ALIAS EMAIL (R-04)
# ==============================================================================
@router.get("/ftp-catalog/summary", summary="Ringkasan Katalog Arsip NAS/FTP Synology TDC (6.214 Folder, 82.989 File)")
def get_ftp_catalog_summary_endpoint(
    current_user: Dict[str, Any] = Depends(require_any_authenticated),
) -> Dict[str, Any]:
    from services.ftp_catalog_service import get_ftp_catalog_summary
    return get_ftp_catalog_summary()


@router.get("/ftp-catalog/search", summary="Cari Lokasi Berkas Scan di Katalog Arsip NAS/FTP Synology TDC")
def search_ftp_catalog_endpoint(
    q: Optional[str] = Query(None, description="Kata kunci nama pegawai / NID / judul sertifikat"),
    nid: Optional[str] = Query(None, description="Filter NID pegawai"),
    year: Optional[int] = Query(None, description="Filter tahun (mis. 2021..2026)"),
    category: Optional[str] = Query(None, description="Filter kategori folder FTP"),
    limit: int = Query(50, ge=1, le=200),
    current_user: Dict[str, Any] = Depends(require_any_authenticated),
) -> Dict[str, Any]:
    from services.ftp_catalog_service import search_ftp_catalog
    return search_ftp_catalog(q=q, nid=nid, year=year, category=category, limit=limit)


@router.get("/email/scan-candidates", summary="Alias R-04: Scan kandidat penerima email H-30 & H-20 tanpa mengirim")
def alias_scan_email_candidates(
    schedule_mode: str = "TDC_2X",
    current_user: Dict[str, Any] = Depends(require_admin_or_staff),
) -> Dict[str, Any]:
    from services import email_service as mail
    return mail.scan_reminder_candidates(schedule_mode=schedule_mode)


@router.post("/email/send-reminders", summary="Alias R-04: Kirim email notifikasi untuk kandidat H-30 & H-20")
def alias_send_email_reminders(
    schedule_mode: str = "TDC_2X",
    force_resend: bool = False,
    current_user: Dict[str, Any] = Depends(require_admin_or_staff),
) -> Dict[str, Any]:
    from services import email_service as mail
    if force_resend and current_user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Kirim ulang paksa hanya untuk Admin TDC.")
    res = mail.run_daily_email_reminder_scan(force_resend=force_resend, schedule_mode=schedule_mode)
    return {"status": "success", "result": res}
