# ============================================================================
# KATEGORI        : BACKEND CONTROLLER - SERTIFIKASI, PELATIHAN, RIWAYAT & AUDIT MASSAL
# FUNGSI          : CRUD sertifikasi (0/3/5 thn), perpanjangan & riwayat ACID,
#                   pelatihan & sertifikat QR internal, dokumen PDF, bulk ZIP,
#                   katalog FTP Synology, bulk audit WA/Excel, & jadwal mingguan.
# CARI            : [CARI: sertifikasi controller, bootstrap, perpanjangan sertifikat, riwayat, pelatihan, bulk audit, jadwal mingguan]
# TITIK UBAH UTAMA: get_dashboard_summary_endpoint, get_bootstrap_data, create_sertifikasi_endpoint, renew_sertifikasi_endpoint, bulk_audit_check_endpoint, list_jadwal_pelatihan_mingguan
# ============================================================================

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

from fastapi import APIRouter, BackgroundTasks, Depends, UploadFile, File, Form, HTTPException, Query, Request, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import RedirectResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from config.database import get_db
from services.export_security import build_content_disposition
from services.rbac_middleware import (
    require_any_authenticated,
    require_admin_or_staff,
    require_manajemen_access,
    require_report_access,
    require_admin,
    assert_viewer_self_access,
)
from services import sertifikasi_service as svc
from services.sertifikasi_service import _db_error  # noqa: F401 — dipakai modul lain
from services.task_queue_backend import get_task_queue_backend
from services.upload_security import (
    DEFAULT_MAX_UPLOAD_BYTES,
    read_upload_bytes_async,
    read_upload_bytes_sync,
)

router = APIRouter(prefix="/api", tags=["2. Sertifikasi 3/5 Thn, History ACID, & Dashboard Manajemen (Dafa - Day 2)"])

MAX_PDF_BYTES = 4 * 1024 * 1024  # dipertahankan untuk kompatibilitas impor modul lain


class CreateSertifikasiRequest(BaseModel):
    id_pegawai: int = Field(..., description="ID Pegawai pemilik sertifikat")
    id_jenis_sertifikasi: int = Field(..., description="ID Master Jenis Sertifikasi (penentu masa berlaku 0=Selamanya, 3, atau 5 tahun)")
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
    masa_berlaku_tahun: Optional[int] = Field(default=None, description="Opsional override masa berlaku: 0 (Selamanya / Always Active), 3, atau 5")
    is_permanent: Optional[bool] = Field(default=None, description="True jika sertifikat berlaku selamanya (Always Active)")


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


class PegawaiZipDownloadRequest(BaseModel):
    scope: str = Field(default="all", description="all | sertifikasi | pelatihan")
    include_history: bool = Field(default=True, description="Sertakan riwayat perpanjangan & arsip > 3 tahun")
    include_excel: bool = Field(default=True, description="Sertakan rekap Excel ringkasan dokumen pegawai")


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
    clean_fn = (filename or "dokumen.pdf").strip()
    if not clean_fn.lower().endswith(".pdf"):
        clean_fn += ".pdf"
    disp_mode = "attachment" if download else "inline"
    return Response(
        content=content,
        media_type=mime or "application/pdf",
        headers={
            "Content-Disposition": build_content_disposition(clean_fn, disposition=disp_mode, fallback="dokumen.pdf"),
            "Cache-Control": "private, no-store",
        },
    )


def _read_upload_sync(file: Optional[UploadFile]) -> Optional[bytes]:
    if file is None:
        return None
    from services.dokumen_service import validate_pdf_upload
    raw = read_upload_bytes_sync(file, max_bytes=DEFAULT_MAX_UPLOAD_BYTES)
    if not raw:
        return None
    return validate_pdf_upload(raw, file.content_type)


async def _read_upload(file: Optional[UploadFile]) -> Optional[bytes]:
    if file is None:
        return None
    from services.dokumen_service import validate_pdf_upload
    raw = await read_upload_bytes_async(file, max_bytes=DEFAULT_MAX_UPLOAD_BYTES)
    if not raw:
        return None
    return validate_pdf_upload(raw, file.content_type)


# ==============================================================================
# 1. DASHBOARD EKSEKUTIF
# ==============================================================================
# Ringkasan statistik kepatuhan (Hijau-Kuning-Merah), per unit kerja, dan antrian tindakan
@router.get("/dashboard/summary", summary="Statistik Bar/Oval Chart (Hijau-Kuning-Merah), per unit, antrian tindakan & tren")
def get_dashboard_summary_endpoint(
    tahun: Optional[int] = None,
    tahun_mulai: Optional[int] = None,
    tahun_selesai: Optional[int] = None,
    unit_kerja: Optional[List[str]] = Query(None),
    include_archived: bool = Query(False),
    include_detail: bool = True,
    current_user: Dict[str, Any] = Depends(require_manajemen_access),
) -> Dict[str, Any]:
    summary = svc.get_executive_dashboard_summary(
        tahun=tahun,
        include_detail=include_detail,
        tahun_mulai=tahun_mulai,
        tahun_selesai=tahun_selesai,
        unit_kerja=unit_kerja,
        include_archived=include_archived,
    )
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
    from models import MasterJenisSertifikasi, Pegawai, KodeJabatan, Sertifikasi
    from config.database import SessionLocal, init_database
    from sqlalchemy import func
    from sqlalchemy.orm import joinedload

    init_database()
    role = current_user.get("role")
    is_viewer = (role == "viewer")
    viewer_peg_id = int(current_user["id_pegawai"]) if is_viewer and current_user.get("id_pegawai") else None

    # Eksekusi query bootstrap ringan (KPI + master + initial page) pada SATU sesi DB tunggal
    with SessionLocal() as db:
        sert_res = svc.query_sertifikasi(
            id_pegawai=viewer_peg_id,
            page=1,
            limit=50,
            sort="aktif_dulu",
            include_archived=is_viewer,
            db=db,
        )
        lat_res = svc.list_pelatihan(id_pegawai=viewer_peg_id, page=1, limit=50, db=db)
        riw_res = svc.query_riwayat(id_pegawai=viewer_peg_id, page=1, limit=50, db=db)
        dash_res = svc.get_executive_dashboard_summary(include_detail=False, db=db) if role in ("admin", "staff", "manajemen") else None
        if dash_res is not None:
            archived_expired_count = int(dash_res.get("archived_expired_count", 0))
        elif viewer_peg_id is not None:
            archived_expired_count = int(
                db.query(func.count(Sertifikasi.id_sertifikasi))
                .join(Pegawai, Sertifikasi.id_pegawai == Pegawai.id_pegawai)
                .filter(
                    Pegawai.deleted_at.is_(None),
                    Sertifikasi.deleted_at.is_(None),
                    Sertifikasi.id_pegawai == viewer_peg_id,
                    svc._archived_expired_filter(Sertifikasi, svc.today_wib()),
                )
                .scalar()
                or 0
            )
        else:
            archived_expired_count = 0
        master_rows = [m.to_dict() for m in db.query(MasterJenisSertifikasi).order_by(MasterJenisSertifikasi.kode_sertifikasi.asc()).all()]
        peg_q = db.query(Pegawai).options(joinedload(Pegawai.jabatan)).filter(Pegawai.deleted_at.is_(None))
        if is_viewer and viewer_peg_id:
            peg_q = peg_q.filter(Pegawai.id_pegawai == viewer_peg_id)
        peg_total = peg_q.count()
        peg_rows = [p.to_dict() for p in peg_q.order_by(Pegawai.nama_lengkap.asc()).limit(200).all()]
        jab_rows = [j.to_dict() for j in db.query(KodeJabatan).order_by(KodeJabatan.kode_jabatan.asc()).all()] if role in ("admin", "staff", "manajemen") else []

    return {
        "status": "success",
        "data": {
            "master": master_rows,
            "pegawai": peg_rows,
            "sertifikasi": sert_res.get("data", []),
            "pelatihan": lat_res.get("data", []),
            "riwayat": riw_res.get("data", []),
            "dashboard": dash_res,
            "jabatan": jab_rows,
            "pagination": {
                "sertifikasi": {
                    "total": sert_res.get("total", 0),
                    "page": 1,
                    "limit": 50,
                    "has_more": sert_res.get("has_more", False),
                    "archived_expired_count": archived_expired_count,
                },
                "pelatihan": {"total": lat_res.get("total", 0), "page": 1, "limit": 50, "has_more": lat_res.get("has_more", False)},
                "riwayat": {"total": riw_res.get("total", 0), "page": 1, "limit": 50, "has_more": riw_res.get("has_more", False)},
                "pegawai": {"total": peg_total, "page": 1, "limit": 200, "has_more": len(peg_rows) < peg_total},
            },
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
    status_masa_berlaku: Optional[str] = Query(None, description="BERLAKU / AKTIF / ALWAYS_ACTIVE / WARNING / EXPIRED"),
    q: Optional[str] = Query(None, description="Cari nama / NID / judul / nomor sertifikat / Resource Code"),
    tahun: Optional[int] = None,
    tahun_mulai: Optional[int] = None,
    tahun_selesai: Optional[int] = None,
    kode_sertifikasi: Optional[str] = None,
    resource_code: Optional[str] = None,
    unit_kerja: Optional[List[str]] = Query(None),
    sisa_min: Optional[int] = Query(None, description="Sisa hari minimum (mis. 0)"),
    sisa_max: Optional[int] = Query(None, description="Sisa hari maksimum (mis. 30)"),
    include_archived: bool = Query(False, description="Sertakan sertifikat kedaluwarsa > 3 tahun"),
    archived_only: bool = Query(False, description="Hanya tampilkan arsip kedaluwarsa > 3 tahun"),
    sort: str = Query("aktif_dulu", description="aktif_dulu | tgl_expired | tgl_terbit | tahun | judul | nama | nid | unit | nomor"),
    order: str = Query("asc", pattern="^(asc|desc)$"),
    page: int = Query(1, ge=1, description="Nomor halaman (default 1)"),
    limit: Optional[int] = Query(None, ge=1, description="Batas baris per halaman (default 50, max 200)"),
    page_size: int = Query(50, ge=1),
    current_user: Dict[str, Any] = Depends(require_any_authenticated),
) -> Dict[str, Any]:
    if current_user.get("role") == "viewer":
        id_pegawai = int(current_user["id_pegawai"])
    eff_limit = min(200, max(1, int(limit if limit is not None else page_size)))
    res = svc.query_sertifikasi(
        id_pegawai=id_pegawai,
        status_value=status_masa_berlaku,
        q=nid or q,
        tahun=tahun,
        tahun_mulai=tahun_mulai,
        tahun_selesai=tahun_selesai,
        kode_sertifikasi=kode_sertifikasi,
        resource_code=resource_code,
        unit_kerja=unit_kerja,
        sisa_min=sisa_min,
        sisa_max=sisa_max,
        include_archived=include_archived,
        archived_only=archived_only,
        sort=sort,
        order=order,
        page=page,
        page_size=eff_limit,
        limit=eff_limit,
    )
    return {"status": "success", **res}


@router.post("/sertifikasi", summary="Input Sertifikasi Baru + Hitung Otomatis 0(Selamanya)/3/5 Tahun (MVC 2)")
def create_sertifikasi_endpoint(
    payload: CreateSertifikasiRequest,
    current_user: Dict[str, Any] = Depends(require_admin_or_staff),
) -> Dict[str, Any]:
    masa_override = 0 if payload.is_permanent else payload.masa_berlaku_tahun
    record = svc.create_new_sertifikasi(
        id_pegawai=payload.id_pegawai, id_jenis_sertifikasi=payload.id_jenis_sertifikasi,
        nomor_sertifikat=payload.nomor_sertifikat, judul_sertifikasi=payload.judul_sertifikasi or "",
        tahun_sertifikasi=payload.tahun_sertifikasi, tgl_terbit=payload.tgl_terbit,
        original_pdf_filename=payload.nama_file_pdf, user=current_user,
        resource_code=payload.resource_code, level_skp=payload.level_skp, peran_skp=payload.peran_skp,
        institute_code=payload.institute_code, subfolder_ftp=payload.subfolder_ftp,
        masa_berlaku_override=masa_override,
    )
    if record.get("is_permanent") or record.get("masa_berlaku_tahun") == 0:
        msg = "Sertifikasi berhasil disimpan dengan masa berlaku Selamanya (Status: Always Active)."
    else:
        msg = f"Sertifikasi berhasil disimpan dengan masa berlaku {record['masa_berlaku_tahun']} tahun (Expired: {record['tgl_expired']})."
    return {
        "status": "success",
        "message": msg,
        "data": record,
        "mvc_trace": {"view_origin": "SertifikasiModalView", "controller": "SertifikasiController.create",
                      "model_queried": "MasterSertifikasiModel -> SertifikasiModel", "next_view": "SertifikasiTableView"},
    }


@router.post("/sertifikasi/with-pdf", summary="Input Sertifikasi Baru + Scan PDF dalam SATU transaksi (multipart)")
def create_sertifikasi_with_pdf_endpoint(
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
    masa_berlaku_tahun: Optional[int] = Form(default=None),
    is_permanent: Optional[bool] = Form(default=None),
    file: Optional[UploadFile] = File(default=None),
    current_user: Dict[str, Any] = Depends(require_admin_or_staff),
) -> Dict[str, Any]:
    raw = _read_upload_sync(file)
    masa_override = 0 if is_permanent else masa_berlaku_tahun
    record = svc.create_new_sertifikasi(
        id_pegawai=id_pegawai, id_jenis_sertifikasi=id_jenis_sertifikasi, nomor_sertifikat=nomor_sertifikat,
        judul_sertifikasi=judul_sertifikasi or "", tahun_sertifikasi=tahun_sertifikasi, tgl_terbit=tgl_terbit,
        original_pdf_filename=(file.filename if file and file.filename else "scan_sertifikat.pdf"),
        pdf_bytes=raw, user=current_user, resource_code=resource_code, level_skp=level_skp,
        peran_skp=peran_skp, institute_code=institute_code, subfolder_ftp=subfolder_ftp,
        masa_berlaku_override=masa_override,
    )
    exp_txt = "Selamanya / Always Active" if (record.get("is_permanent") or not record.get("tgl_expired")) else f"berlaku s/d {record['tgl_expired']}"
    msg = f"Sertifikasi tersimpan ({exp_txt})"
    msg += " beserta scan PDF." if record["pdf_tersimpan"] else ". Scan PDF belum dilampirkan."
    return {"status": "success", "message": msg, "data": record}


@router.put("/sertifikasi/{id_sertifikasi}", summary="Ubah Data Sertifikasi")
def update_sertifikasi_endpoint(
    id_sertifikasi: int,
    payload: Dict[str, Any],
    current_user: Dict[str, Any] = Depends(require_admin_or_staff),
) -> Dict[str, Any]:
    is_perm = payload.get("is_permanent")
    masa_ov = 0 if is_perm is True else payload.get("masa_berlaku_tahun")
    updated = svc.update_existing_sertifikasi(
        id_sertifikasi=id_sertifikasi,
        id_pegawai=payload.get("id_pegawai"),
        id_jenis_sertifikasi=payload.get("id_jenis_sertifikasi"),
        nomor_sertifikat=payload.get("nomor_sertifikat"),
        judul_sertifikasi=payload.get("judul_sertifikasi"),
        tahun_sertifikasi=payload.get("tahun_sertifikasi"),
        tgl_terbit=payload.get("tgl_terbit"),
        resource_code=payload.get("resource_code"),
        level_skp=payload.get("level_skp"),
        peran_skp=payload.get("peran_skp"),
        institute_code=payload.get("institute_code"),
        subfolder_ftp=payload.get("subfolder_ftp"),
        masa_berlaku_override=masa_ov,
        user=current_user,
    )
    return {"status": "success", "message": "Data sertifikasi berhasil diperbarui.", "data": updated}


@router.put("/pelatihan/{id_pelatihan}", summary="Ubah Data Pelatihan")
def update_pelatihan_endpoint(
    id_pelatihan: int,
    payload: Dict[str, Any],
    current_user: Dict[str, Any] = Depends(require_admin_or_staff),
) -> Dict[str, Any]:
    updated = svc.update_existing_pelatihan(
        id_pelatihan=id_pelatihan,
        id_pegawai=payload.get("id_pegawai"),
        judul_pelatihan=payload.get("judul_pelatihan"),
        penyelenggara=payload.get("penyelenggara"),
        tahun_pelaksanaan=payload.get("tahun_pelaksanaan"),
        tgl_mulai=payload.get("tgl_mulai"),
        tgl_selesai=payload.get("tgl_selesai"),
        user=current_user,
    )
    return {"status": "success", "message": "Data pelatihan berhasil diperbarui.", "data": updated}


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
def renew_sertifikasi_with_pdf_endpoint(
    id_sertifikasi: int,
    nomor_sertifikat_baru: str = Form(...),
    tgl_terbit_baru: str = Form(...),
    tahun_sertifikasi_baru: Optional[int] = Form(default=None),
    require_old_pdf: bool = Form(default=True, description="Aturan TDC: wajib ada scan sertifikat lama sebelum diperpanjang"),
    file: UploadFile = File(...),
    file_lama: Optional[UploadFile] = File(default=None, description="Opsional: unggah scan sertifikat lama jika periode sebelumnya belum punya scan PDF"),
    current_user: Dict[str, Any] = Depends(require_admin_or_staff),
) -> Dict[str, Any]:
    raw = _read_upload_sync(file)
    if raw is None:
        raise HTTPException(status_code=400, detail="Scan PDF sertifikat baru wajib dilampirkan untuk perpanjangan.")
    raw_old = _read_upload_sync(file_lama)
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


@router.get("/riwayat", summary="Daftar Seluruh Riwayat / Arsip Sertifikasi (paginated)")
def get_all_riwayat_endpoint(
    id_pegawai: Optional[int] = None,
    q: Optional[str] = Query(None, description="Cari nama / NID / judul / nomor sertifikat"),
    page: int = Query(1, ge=1),
    limit: Optional[int] = Query(None, ge=1),
    page_size: int = Query(50, ge=1),
    current_user: Dict[str, Any] = Depends(require_any_authenticated),
) -> Dict[str, Any]:
    id_peg = int(current_user.get("id_pegawai", -1)) if current_user.get("role") == "viewer" else id_pegawai
    eff_limit = min(200, max(1, int(limit if limit is not None else page_size)))
    res = svc.query_riwayat(id_pegawai=id_peg, q=q, page=page, limit=eff_limit)
    return {"status": "success", **res}


# ==============================================================================
# 4. PELATIHAN (NON-EXPIRED)
# ==============================================================================
@router.get("/pelatihan", summary="Daftar Pelatihan Pegawai (Non-Expired, paginated)")
def get_pelatihan_list(
    q: Optional[str] = None,
    tahun: Optional[int] = None,
    unit_kerja: Optional[str] = None,
    id_pegawai: Optional[int] = None,
    page: int = Query(1, ge=1),
    limit: Optional[int] = Query(None, ge=1),
    page_size: int = Query(50, ge=1),
    current_user: Dict[str, Any] = Depends(require_any_authenticated),
) -> Dict[str, Any]:
    if current_user.get("role") == "viewer":
        id_pegawai = int(current_user.get("id_pegawai", -1))
    eff_limit = min(200, max(1, int(limit if limit is not None else page_size)))
    res = svc.list_pelatihan(
        id_pegawai=id_pegawai,
        q=q,
        tahun=tahun,
        unit_kerja=unit_kerja,
        page=page,
        page_size=eff_limit,
        limit=eff_limit,
    )
    return {"status": "success", "is_non_expired_rule": True, **res}


@router.post("/pelatihan/{id_pelatihan}/generate-certificate", summary="Generate PDF + QR Resmi untuk Data Pelatihan")
def generate_pelatihan_certificate_endpoint(
    id_pelatihan: int,
    request: Request,
    payload: Optional[Dict[str, Any]] = None,
    current_user: Dict[str, Any] = Depends(require_admin_or_staff),
) -> Dict[str, Any]:
    from services import sertifikat_eksternal_service as eksternal_svc
    from config.database import get_db

    data = dict(payload or {})
    if not data.get("base_url"):
        data["base_url"] = str(request.base_url).rstrip("/")

    db_gen = get_db()
    db = next(db_gen)
    try:
        updated = eksternal_svc.generate_certificate_for_pelatihan(db, id_pelatihan, data, current_user=current_user)
        return {
            "status": "success",
            "message": "Sertifikat pelatihan internal + QR Verifikasi Resmi berhasil diterbitkan.",
            "data": updated,
        }
    finally:
        try:
            next(db_gen)
        except StopIteration:
            pass


@router.post("/pelatihan/{id_pelatihan}/revoke-certificate", summary="Cabut / Pulihkan Status QR Sertifikat Pelatihan Internal")
def revoke_pelatihan_certificate_endpoint(
    id_pelatihan: int,
    payload: Optional[Dict[str, Any]] = None,
    current_user: Dict[str, Any] = Depends(require_admin_or_staff),
) -> Dict[str, Any]:
    from services import sertifikat_eksternal_service as eksternal_svc
    from config.database import get_db

    body = payload or {}
    revoked = bool(body.get("revoked", True))
    reason = str(body.get("reason") or "")

    db_gen = get_db()
    db = next(db_gen)
    try:
        updated = eksternal_svc.set_certificate_revocation(
            db, id_pelatihan, revoked=revoked, reason=reason, category="INTERNAL_PELATIHAN", current_user=current_user
        )
        return {
            "status": "success",
            "message": "Sertifikat pelatihan berhasil dicabut." if revoked else "Status sertifikat pelatihan dipulihkan.",
            "data": updated,
        }
    finally:
        try:
            next(db_gen)
        except StopIteration:
            pass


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
def upload_sertifikasi_pdf_endpoint(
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
    raw = _read_upload_sync(file)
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
    doc = svc.get_sertifikasi_pdf(id_sertifikasi, prefer_presigned=True)
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Scan PDF untuk sertifikat ini belum diunggah.")
    if doc.get("presigned_url"):
        return RedirectResponse(url=doc["presigned_url"], status_code=307, headers={"Cache-Control": "private, no-store"})
    if filename and filename.lower() in ("download-pdf", "download-pdf.pdf"):
        filename = None
    return _pdf_response(doc["bytes"], doc["mime_type"], filename or doc["file_name"], bool(download))


@router.post("/pelatihan/{id_pelatihan}/upload-pdf", summary="Unggah / Ganti Scan PDF Bukti Pelatihan")
def upload_pelatihan_pdf_endpoint(
    id_pelatihan: int,
    file: UploadFile = File(...),
    current_user: Dict[str, Any] = Depends(require_admin_or_staff),
) -> Dict[str, Any]:
    raw = _read_upload_sync(file)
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
    doc = svc.get_pelatihan_pdf(id_pelatihan, prefer_presigned=True)
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Bukti PDF untuk pelatihan ini belum diunggah.")
    if doc.get("presigned_url"):
        return RedirectResponse(url=doc["presigned_url"], status_code=307, headers={"Cache-Control": "private, no-store"})
    if filename and filename.lower() in ("download-pdf", "download-pdf.pdf"):
        filename = None
    return _pdf_response(doc["bytes"], doc["mime_type"], filename or doc["file_name"], bool(download))


@router.post("/riwayat/{id_riwayat}/upload-pdf", summary="Unggah / Ganti Scan PDF Arsip Riwayat Sertifikat")
def upload_riwayat_pdf_endpoint(
    id_riwayat: int,
    file: UploadFile = File(...),
    current_user: Dict[str, Any] = Depends(require_admin_or_staff),
) -> Dict[str, Any]:
    raw = _read_upload_sync(file)
    if raw is None:
        raise HTTPException(status_code=400, detail="Berkas PDF kosong.")
    res = svc.upload_riwayat_pdf(id_riwayat, raw, current_user)
    return {
        "status": "success",
        "message": f"Berkas PDF arsip tersimpan sebagai {res['file_name']} ({res['dokumen']['ukuran'] // 1024} KB).",
        "download_url": res["download_url"],
        "dokumen": res["dokumen"],
    }


@router.get("/riwayat/{id_riwayat}/download-pdf", summary="Unduh Scan PDF Sertifikat Periode Lama (Arsip)")
@router.get("/riwayat/{id_riwayat}/{filename}", summary="Unduh Scan PDF Arsip dengan Nama File Standar")
def download_riwayat_pdf_endpoint(
    id_riwayat: int,
    filename: Optional[str] = None,
    download: Optional[bool] = False,
    current_user: Dict[str, Any] = Depends(require_any_authenticated),
):
    doc = svc.get_riwayat_pdf(id_riwayat, prefer_presigned=True)
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Arsip riwayat tidak ditemukan.")
    assert_viewer_self_access(current_user, int(doc["id_pegawai"]))
    if doc.get("presigned_url"):
        return RedirectResponse(url=doc["presigned_url"], status_code=307, headers={"Cache-Control": "private, no-store"})
    if not doc["bytes"]:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Scan PDF untuk periode lama ini tidak tersedia.")
    if filename and filename.lower() in ("download-pdf", "download-pdf.pdf"):
        filename = None
    return _pdf_response(doc["bytes"], doc["mime_type"], filename or doc["file_name"] or f"riwayat_{id_riwayat}.pdf", bool(download))


@router.post("/dokumen/unggah-berdasarkan-nama", summary="Unggah 1 PDF bernama {NID}_{Nama}_{Judul}.pdf atau {Nama}_{Judul}.pdf → otomatis dicocokkan")
def upload_pdf_by_filename(
    file: UploadFile = File(...),
    timpa: bool = Query(False, description="true = ganti scan yang sudah ada"),
    mode: str = Query("auto", description="internal | external | auto"),
    tahun: Optional[int] = Query(None, ge=1980, le=2100, description="Opsional: kunci pencocokan PDF ke tahun tertentu (sertifikat aktif, arsip riwayat, atau pelatihan)"),
    current_user: Dict[str, Any] = Depends(require_admin_or_staff),
) -> Dict[str, Any]:
    """
    Untuk unggahan massal hasil aplikasi 'sertifikat manager': frontend mengirim berkas satu per satu
    (batas body Vercel 4,5 MB). Mendukung sertifikat Internal ({NID}_{Nama}_{Judul}.pdf) maupun
    Eksternal ({Nama}_{Judul}.pdf tanpa NID), serta arsip riwayat lintas tahun.
    """
    raw = _read_upload_sync(file)
    if raw is None:
        raise HTTPException(status_code=400, detail="Berkas PDF kosong.")
    m = svc.match_pdf_filename(file.filename or "", mode=mode, tahun=tahun, timpa=timpa)
    if not m["cocok"]:
        err_code = m.get("error_code") or "TIDAK_COCOK"
        http_code = 409 if err_code == "AMBIGU_TAHUN" else 404
        raise HTTPException(status_code=http_code, detail={"status": "error", "error_code": err_code, "message": m["pesan"],
                                                           "kandidat": m.get("kandidat", [])})
    if m["sudah_ada_pdf"] and not timpa:
        raise HTTPException(status_code=409, detail={"status": "error", "error_code": "SUDAH_ADA_PDF",
                                                     "message": f"{m['file_name']} sudah memiliki scan. Centang 'Timpa' untuk mengganti."})
    if m["jenis"] == "sertifikat_eksternal":
        res = svc.upload_sertifikat_eksternal_pdf(m["id"], raw, current_user)
    elif m["jenis"] == "sertifikasi":
        res = svc.upload_sertifikasi_pdf(m["id"], raw, current_user)
    elif m["jenis"] == "riwayat":
        res = svc.upload_riwayat_pdf(m["id"], raw, current_user)
    else:
        res = svc.upload_pelatihan_pdf(m["id"], raw, current_user)
    return {"status": "success", "jenis": m["jenis"], "id": m["id"], "pegawai": m["pegawai"],
            "tahun": m.get("tahun"), "file_name": res["file_name"], "dokumen": res["dokumen"],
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
    job_id, (zip_bytes, total_rows, pdf_count) = get_task_queue_backend().run_tracked(
        svc.build_sertifikasi_bulk_zip,
        ids=payload.ids,
        folder_mode=payload.folder_mode,
        include_manifest=payload.include_manifest,
        viewer_id_pegawai=viewer_id,
        task_name="bulk_download_sertifikasi_zip",
        owner_user_id=current_user.get("id_user"),
    )
    fname = "Paket_FTP_Synology_Sertifikasi_TDC.zip" if payload.folder_mode == "ftp_synology" else "Paket_Sertifikasi_TDC_PLN.zip"
    return Response(
        content=zip_bytes,
        media_type="application/zip",
        headers={
            "Content-Disposition": build_content_disposition(fname),
            "X-Total-Records": str(total_rows),
            "X-PDF-Included": str(pdf_count),
            "X-Task-Job-Id": job_id,
        },
    )


@router.post("/pegawai/{id_pegawai}/download-zip", summary="Unduh Paket Dokumen .ZIP Per Pegawai (Pelatihan / Sertifikasi / Semua)")
def download_pegawai_zip_endpoint(
    id_pegawai: int,
    request: Request,
    payload: PegawaiZipDownloadRequest = PegawaiZipDownloadRequest(),
    current_user: Dict[str, Any] = Depends(require_any_authenticated),
):
    assert_viewer_self_access(current_user, id_pegawai)
    if current_user.get("role") == "viewer_all" and int(current_user.get("id_pegawai", -1)) != int(id_pegawai):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Akses ditolak: Role Viewer Semua hanya dapat mengunduh arsip ZIP milik dirinya sendiri.",
        )
    from services.pegawai_zip_service import build_pegawai_zip

    job_id, (zip_bytes, fname, total_rows, pdf_count) = get_task_queue_backend().run_tracked(
        build_pegawai_zip,
        id_pegawai=id_pegawai,
        scope=payload.scope,
        include_history=payload.include_history,
        include_excel=payload.include_excel,
        actor_user=current_user,
        request=request,
        task_name="download_pegawai_zip",
        owner_user_id=current_user.get("id_user"),
    )
    return Response(
        content=zip_bytes,
        media_type="application/zip",
        headers={
            "Content-Disposition": build_content_disposition(fname),
            "X-Total-Records": str(total_rows),
            "X-PDF-Included": str(pdf_count),
            "X-Task-Job-Id": job_id,
            "Cache-Control": "private, no-store",
        },
    )


@router.post("/pelatihan/bulk-download-zip", summary="Unduh Massal Bukti Pelatihan Terpilih sebagai .ZIP Tunggal")
def bulk_download_pelatihan_zip_endpoint(
    payload: BulkDownloadZipRequest,
    current_user: Dict[str, Any] = Depends(require_any_authenticated),
):
    viewer_id = int(current_user["id_pegawai"]) if current_user.get("role") == "viewer" else None
    job_id, (zip_bytes, total_rows, pdf_count) = get_task_queue_backend().run_tracked(
        svc.build_pelatihan_bulk_zip,
        ids=payload.ids,
        folder_mode=payload.folder_mode,
        include_manifest=payload.include_manifest,
        viewer_id_pegawai=viewer_id,
        task_name="bulk_download_pelatihan_zip",
        owner_user_id=current_user.get("id_user"),
    )
    fname = "Paket_FTP_Synology_Pelatihan_TDC.zip" if payload.folder_mode == "ftp_synology" else "Paket_Pelatihan_TDC_PLN.zip"
    return Response(
        content=zip_bytes,
        media_type="application/zip",
        headers={
            "Content-Disposition": build_content_disposition(fname),
            "X-Total-Records": str(total_rows),
            "X-PDF-Included": str(pdf_count),
            "X-Task-Job-Id": job_id,
        },
    )


@router.post("/pegawai/{id_pegawai}/download-zip", summary="Unduh Paket Dokumen .ZIP Per Pegawai (Pelatihan / Sertifikasi / Semua)")
def download_pegawai_zip_endpoint(
    id_pegawai: int,
    request: Request,
    payload: PegawaiZipDownloadRequest = PegawaiZipDownloadRequest(),
    current_user: Dict[str, Any] = Depends(require_any_authenticated),
):
    assert_viewer_self_access(current_user, id_pegawai)
    if current_user.get("role") == "viewer_all" and int(current_user.get("id_pegawai", -1)) != int(id_pegawai):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Akses ditolak: Role Viewer Semua hanya dapat mengunduh arsip ZIP milik dirinya sendiri.",
        )
    from services.pegawai_zip_service import build_pegawai_zip

    job_id, (zip_bytes, fname, total_rows, pdf_count) = get_task_queue_backend().run_tracked(
        build_pegawai_zip,
        id_pegawai=id_pegawai,
        scope=payload.scope,
        include_history=payload.include_history,
        include_excel=payload.include_excel,
        actor_user=current_user,
        request=request,
        task_name="download_pegawai_zip",
        owner_user_id=current_user.get("id_user"),
    )
    return Response(
        content=zip_bytes,
        media_type="application/zip",
        headers={
            "Content-Disposition": build_content_disposition(fname),
            "X-Total-Records": str(total_rows),
            "X-PDF-Included": str(pdf_count),
            "X-Task-Job-Id": job_id,
            "Cache-Control": "private, no-store",
        },
    )


# ==============================================================================
# 8. PENCARIAN KATALOG ARSIP FTP SYNOLOGY (82.989 FILE — R-10) & ALIAS EMAIL (R-04)
# ==============================================================================
@router.get("/ftp-catalog/summary", summary="Ringkasan Katalog Arsip NAS/FTP Synology TDC (6.214 Folder, 82.989 File)")
def get_ftp_catalog_summary_endpoint(
    current_user: Dict[str, Any] = Depends(require_report_access),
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
    current_user: Dict[str, Any] = Depends(require_report_access),
) -> Dict[str, Any]:
    from services.ftp_catalog_service import search_ftp_catalog
    return search_ftp_catalog(q=q, nid=nid, year=year, category=category, limit=limit)


@router.get("/email/scan-candidates", summary="Alias R-04: Scan kandidat penerima email H-60 & H-30 tanpa mengirim")
def alias_scan_email_candidates(
    schedule_mode: str = "TDC_2X",
    current_user: Dict[str, Any] = Depends(require_admin_or_staff),
) -> Dict[str, Any]:
    from services import email_service as mail
    return mail.scan_reminder_candidates(schedule_mode=schedule_mode)


@router.post("/email/send-reminders", summary="Alias R-04: Kirim email notifikasi untuk kandidat H-60 & H-30")
def alias_send_email_reminders(
    background_tasks: BackgroundTasks,
    schedule_mode: str = "TDC_2X",
    force_resend: bool = False,
    async_job: bool = Query(False, description="true = jalankan di TaskQueue secara asinkron"),
    current_user: Dict[str, Any] = Depends(require_admin_or_staff),
) -> Dict[str, Any]:
    from services import email_service as mail
    if force_resend and current_user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Kirim ulang paksa hanya untuk Admin TDC.")
    queue = get_task_queue_backend()
    if async_job:
        job_id = queue.enqueue(
            mail.run_daily_email_reminder_scan,
            force_resend=force_resend,
            schedule_mode=schedule_mode,
            background_tasks=background_tasks,
            task_name="email_reminder_scan",
            owner_user_id=current_user.get("id_user"),
        )
        return {"status": "queued", "job_id": job_id}
    job_id, res = queue.run_tracked(
        mail.run_daily_email_reminder_scan,
        force_resend=force_resend,
        schedule_mode=schedule_mode,
        task_name="email_reminder_scan",
        owner_user_id=current_user.get("id_user"),
    )
    return {"status": "success", "job_id": job_id, "result": res}


# ==============================================================================
# 9. FASE 5 — BULK CERTIFICATE & FTP AUDIT CHECKER + TAGIHAN VO + EXCEL KUNING
# ==============================================================================
class BulkAuditExportRequest(BaseModel):
    items: Optional[List[Dict[str, Any]]] = Field(default=None, description="Daftar item hasil bulk-audit-check")
    raw_text: Optional[str] = Field(default=None, description="Opsional: langsung dari raw_text WA")
    filter_jenis: Optional[str] = Field(default=None, description="Filter kompetensi")
    group_by_vo: bool = Field(default=True, description="Kelompokkan folder ZIP per Judul Kegiatan VO")


@router.post("/sertifikasi/bulk-audit-check", summary="Cek Massal Daftar Nama WA / Excel Unit terhadap DB + 82.989 File FTP Synology")
async def bulk_audit_check_endpoint(
    request: Request,
    current_user: Dict[str, Any] = Depends(require_admin_or_staff),
) -> Dict[str, Any]:
    from services.bulk_audit_service import run_bulk_audit_check

    ctype = (request.headers.get("content-type") or "").lower()
    raw_text: Optional[str] = None
    filter_jenis: Optional[str] = None
    file_bytes: Optional[bytes] = None
    filename: Optional[str] = None

    if "application/json" in ctype:
        body = await request.json()
        raw_text = body.get("raw_text")
        filter_jenis = body.get("filter_jenis")
    else:
        form = await request.form()
        raw_text = str(form.get("raw_text") or "") or None
        filter_jenis = str(form.get("filter_jenis") or "") or None
        upload = form.get("file")
        if upload is not None and hasattr(upload, "read"):
            file_bytes = await read_upload_bytes_async(upload, max_bytes=DEFAULT_MAX_UPLOAD_BYTES)
            filename = getattr(upload, "filename", "audit.xlsx")

    return await run_in_threadpool(
        run_bulk_audit_check,
        raw_text=raw_text,
        file_bytes=file_bytes,
        filename=filename,
        filter_jenis=filter_jenis,
    )


@router.post("/sertifikasi/bulk-audit-export-excel", summary="Export Hasil Audit Massal ke Excel dengan Highlight Kuning Otomatis")
def bulk_audit_export_excel_endpoint(
    payload: BulkAuditExportRequest,
    current_user: Dict[str, Any] = Depends(require_admin_or_staff),
):
    from services.bulk_audit_service import run_bulk_audit_check, export_bulk_audit_excel

    items = payload.items
    if not items and payload.raw_text:
        res = run_bulk_audit_check(raw_text=payload.raw_text, filter_jenis=payload.filter_jenis)
        items = res.get("items", [])
    if not items:
        raise HTTPException(status_code=400, detail="Tidak ada data hasil audit untuk diekspor ke Excel.")

    xlsx_bytes = export_bulk_audit_excel(items, filter_jenis=payload.filter_jenis)
    fname = "Hasil_Audit_Sertifikasi_TDC_Highlight_Kuning.xlsx"
    return Response(
        content=xlsx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": build_content_disposition(fname),
            "X-Total-Audited": str(len(items)),
        },
    )


@router.post("/sertifikasi/bulk-audit-download-zip", summary="Unduh Semua PDF Hasil Audit Massal / Tagihan VO per Folder Kegiatan (.ZIP)")
def bulk_audit_download_zip_endpoint(
    payload: BulkAuditExportRequest,
    current_user: Dict[str, Any] = Depends(require_admin_or_staff),
):
    from services.bulk_audit_service import run_bulk_audit_check, build_bulk_audit_zip

    items = payload.items
    if not items and payload.raw_text:
        res = run_bulk_audit_check(raw_text=payload.raw_text, filter_jenis=payload.filter_jenis)
        items = res.get("items", [])
    if not items:
        raise HTTPException(status_code=400, detail="Tidak ada data hasil audit untuk dikemas ke dalam ZIP.")

    job_id, (zip_bytes, total_rows, pdf_count) = get_task_queue_backend().run_tracked(
        build_bulk_audit_zip,
        items=items,
        group_by_vo=payload.group_by_vo,
        filter_jenis=payload.filter_jenis,
        current_user=current_user,
        task_name="bulk_audit_download_zip",
        owner_user_id=current_user.get("id_user"),
    )
    fname = "Paket_Rekap_Tagihan_VO_dan_Audit_TDC.zip"
    return Response(
        content=zip_bytes,
        media_type="application/zip",
        headers={
            "Content-Disposition": build_content_disposition(fname),
            "X-Total-Records": str(total_rows),
            "X-PDF-Included": str(pdf_count),
            "X-Task-Job-Id": job_id,
        },
    )


@router.post("/pegawai/{id_pegawai}/download-zip", summary="Unduh Paket Dokumen .ZIP Per Pegawai (Pelatihan / Sertifikasi / Semua)")
def download_pegawai_zip_endpoint(
    id_pegawai: int,
    request: Request,
    payload: PegawaiZipDownloadRequest = PegawaiZipDownloadRequest(),
    current_user: Dict[str, Any] = Depends(require_any_authenticated),
):
    assert_viewer_self_access(current_user, id_pegawai)
    if current_user.get("role") == "viewer_all" and int(current_user.get("id_pegawai", -1)) != int(id_pegawai):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Akses ditolak: Role Viewer Semua hanya dapat mengunduh arsip ZIP milik dirinya sendiri.",
        )
    from services.pegawai_zip_service import build_pegawai_zip

    job_id, (zip_bytes, fname, total_rows, pdf_count) = get_task_queue_backend().run_tracked(
        build_pegawai_zip,
        id_pegawai=id_pegawai,
        scope=payload.scope,
        include_history=payload.include_history,
        include_excel=payload.include_excel,
        actor_user=current_user,
        request=request,
        task_name="download_pegawai_zip",
        owner_user_id=current_user.get("id_user"),
    )
    return Response(
        content=zip_bytes,
        media_type="application/zip",
        headers={
            "Content-Disposition": build_content_disposition(fname),
            "X-Total-Records": str(total_rows),
            "X-PDF-Included": str(pdf_count),
            "X-Task-Job-Id": job_id,
            "Cache-Control": "private, no-store",
        },
    )


# ==============================================================================
# 10. FASE 5 — JADWAL PELATIHAN MINGGUAN & KONFIRMASI PIC WA (FLYER GENERATOR)
# ==============================================================================
class JadwalPelatihanMingguanPayload(BaseModel):
    periode_minggu: str = Field(default="Minggu I November 2026 (2–6 Nov 2026)")
    judul_pelatihan: str = Field(..., description="Judul program pelatihan / sertifikasi")
    tanggal_pelaksanaan: str = Field(..., description="Rentang atau tanggal pelaksanaan (mis. 2–6 Nov 2026)")
    lokasi_metode: str = Field(default="Online Zoom", description="Lokasi / Metode (Online Zoom / Offline TDC R. 301)")
    pic_tdc: str = Field(default="Mas Risanto", description="PIC TDC (Mas Risanto / Mas Rahman / Pak Juned / Mbak Janne / Mas Oki)")
    estimasi_peserta: int = Field(default=20, ge=0)
    status_pelaksanaan: str = Field(default="Lanjut", description="Lanjut | Cancel | Menunggu Konfirmasi")
    catatan: Optional[str] = Field(default="")


def _ensure_jadwal_mingguan_table_and_seed(db) -> None:
    """
    Tabel `jadwal_pelatihan_mingguan` kini dikelola penuh oleh migrasi Alembic `0004`.
    Data demo contoh HANYA disemai pada lingkungan non-strict (dev/test) saat `_seed_allowed()` aktif;
    tidak pernah menyisipkan data dummy pada `staging`/`production` (F-14).
    """
    from config.database import _seed_allowed
    from config.settings import is_strict_env
    from models import JadwalPelatihanMingguan

    if is_strict_env() or not _seed_allowed():
        return
    if db.query(JadwalPelatihanMingguan).count() == 0:
        defaults = [
            JadwalPelatihanMingguan(
                periode_minggu="Minggu I November 2026 (2–6 Nov 2026)",
                judul_pelatihan="Pembinaan & Sertifikasi Ahli K3 Umum Kemnaker RI",
                tanggal_pelaksanaan="2 – 6 November 2026",
                lokasi_metode="Online Zoom Meeting",
                pic_tdc="Mas Risanto",
                estimasi_peserta=25,
                status_pelaksanaan="Lanjut",
                catatan="Kuota penuh, undangan Zoom sudah dikirim ke unit.",
            ),
            JadwalPelatihanMingguan(
                periode_minggu="Minggu I November 2026 (2–6 Nov 2026)",
                judul_pelatihan="In-House Training Pengoperasian & Pemeliharaan PLTD",
                tanggal_pelaksanaan="3 – 5 November 2026",
                lokasi_metode="Offline — Ruang 301 Divisi TDC Surabaya",
                pic_tdc="Mas Rahman",
                estimasi_peserta=18,
                status_pelaksanaan="Lanjut",
                catatan="Instruktur internal TDC & Pusertif.",
            ),
            JadwalPelatihanMingguan(
                periode_minggu="Minggu I November 2026 (2–6 Nov 2026)",
                judul_pelatihan="Sertifikasi Kompetensi Penanggulangan Bahaya Kebakaran (PMK D)",
                tanggal_pelaksanaan="4 – 6 November 2026",
                lokasi_metode="Offline — Hotel Alana Surabaya",
                pic_tdc="Pak Juned",
                estimasi_peserta=20,
                status_pelaksanaan="Menunggu Konfirmasi",
                catatan="Menunggu konfirmasi daftar final peserta dari unit.",
            ),
        ]
        db.add_all(defaults)
        db.commit()


# Endpoint daftar dan mutasi jadwal pelatihan mingguan serta konfirmasi PIC WhatsApp
@router.get("/pelatihan/jadwal-mingguan", summary="Daftar Jadwal Pelatihan Mingguan & Konfirmasi PIC WA")
def list_jadwal_pelatihan_mingguan(
    current_user: Dict[str, Any] = Depends(require_any_authenticated),
) -> Dict[str, Any]:
    from config.database import SessionLocal, init_database
    from models import JadwalPelatihanMingguan

    init_database()
    db = SessionLocal()
    try:
        _ensure_jadwal_mingguan_table_and_seed(db)
        rows = [r.to_dict() for r in db.query(JadwalPelatihanMingguan).order_by(JadwalPelatihanMingguan.id_jadwal.asc()).all()]
        return {"status": "success", "total": len(rows), "data": rows}
    finally:
        db.close()


@router.post("/pelatihan/jadwal-mingguan", summary="Tambah Jadwal Pelatihan Mingguan Baru")
def create_jadwal_pelatihan_mingguan(
    payload: JadwalPelatihanMingguanPayload,
    current_user: Dict[str, Any] = Depends(require_admin_or_staff),
) -> Dict[str, Any]:
    from config.database import SessionLocal, init_database
    from models import JadwalPelatihanMingguan

    init_database()
    db = SessionLocal()
    try:
        _ensure_jadwal_mingguan_table_and_seed(db)
        row = JadwalPelatihanMingguan(
            periode_minggu=payload.periode_minggu.strip() or "Minggu Ini",
            judul_pelatihan=payload.judul_pelatihan.strip(),
            tanggal_pelaksanaan=payload.tanggal_pelaksanaan.strip(),
            lokasi_metode=payload.lokasi_metode.strip() or "Online Zoom",
            pic_tdc=payload.pic_tdc.strip() or "Mas Risanto",
            estimasi_peserta=int(payload.estimasi_peserta or 0),
            status_pelaksanaan=payload.status_pelaksanaan.strip() or "Lanjut",
            catatan=(payload.catatan or "").strip(),
        )
        db.add(row)
        db.commit()
        db.refresh(row)
        return {"status": "success", "message": "Jadwal pelatihan mingguan berhasil ditambahkan.", "data": row.to_dict()}
    finally:
        db.close()


@router.put("/pelatihan/jadwal-mingguan/{id_jadwal}", summary="Perbarui Status / Detail Jadwal Pelatihan Mingguan")
def update_jadwal_pelatihan_mingguan(
    id_jadwal: int,
    payload: JadwalPelatihanMingguanPayload,
    current_user: Dict[str, Any] = Depends(require_admin_or_staff),
) -> Dict[str, Any]:
    from config.database import SessionLocal, init_database
    from models import JadwalPelatihanMingguan

    init_database()
    db = SessionLocal()
    try:
        _ensure_jadwal_mingguan_table_and_seed(db)
        row = db.query(JadwalPelatihanMingguan).filter(JadwalPelatihanMingguan.id_jadwal == int(id_jadwal)).first()
        if not row:
            raise HTTPException(status_code=404, detail="Jadwal pelatihan mingguan tidak ditemukan.")
        row.periode_minggu = payload.periode_minggu.strip() or row.periode_minggu
        row.judul_pelatihan = payload.judul_pelatihan.strip() or row.judul_pelatihan
        row.tanggal_pelaksanaan = payload.tanggal_pelaksanaan.strip() or row.tanggal_pelaksanaan
        row.lokasi_metode = payload.lokasi_metode.strip() or row.lokasi_metode
        row.pic_tdc = payload.pic_tdc.strip() or row.pic_tdc
        row.estimasi_peserta = int(payload.estimasi_peserta or 0)
        row.status_pelaksanaan = payload.status_pelaksanaan.strip() or row.status_pelaksanaan
        row.catatan = (payload.catatan or "").strip()
        db.commit()
        db.refresh(row)
        return {"status": "success", "message": "Jadwal pelatihan mingguan diperbarui.", "data": row.to_dict()}
    finally:
        db.close()


@router.delete("/pelatihan/jadwal-mingguan/{id_jadwal}", summary="Hapus Jadwal Pelatihan Mingguan")
def delete_jadwal_pelatihan_mingguan(
    id_jadwal: int,
    current_user: Dict[str, Any] = Depends(require_admin_or_staff),
) -> Dict[str, Any]:
    from config.database import SessionLocal, init_database
    from models import JadwalPelatihanMingguan

    init_database()
    db = SessionLocal()
    try:
        _ensure_jadwal_mingguan_table_and_seed(db)
        row = db.query(JadwalPelatihanMingguan).filter(JadwalPelatihanMingguan.id_jadwal == int(id_jadwal)).first()
        if not row:
            raise HTTPException(status_code=404, detail="Jadwal pelatihan mingguan tidak ditemukan.")
        db.delete(row)
        db.commit()
        return {"status": "success", "message": "Jadwal pelatihan mingguan dihapus.", "id_jadwal": id_jadwal}
    finally:
        db.close()


# ==============================================================================
# ARSIP LAMPIRAN KEGIATAN (SUBFOLDER FTP)
# ==============================================================================
@router.get("/lampiran", summary="Daftar Arsip Lampiran Kegiatan Terpaginasi")
def list_lampiran_endpoint(
    q: str = Query("", description="Pencarian nama file asli, folder, kategori, atau keterangan"),
    subfolder_ftp: str = Query("", description="Filter folder kegiatan (subfolder_ftp)"),
    kategori_lampiran: str = Query("", description="Filter kategori lampiran"),
    tahun: Optional[str] = Query(default=None, description="Filter tahun kegiatan"),
    page: int = Query(1, ge=1),
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_manajemen_access),
) -> Dict[str, Any]:
    from services import lampiran_service

    parsed_tahun = lampiran_service._parse_optional_year(tahun)
    return lampiran_service.list_lampiran(
        db,
        q=q,
        subfolder_ftp=subfolder_ftp,
        kategori_lampiran=kategori_lampiran,
        tahun=parsed_tahun,
        page=page,
        limit=limit,
    )


@router.get("/lampiran/by-subfolder", summary="Lookup Lampiran Berdasarkan subfolder_ftp atau Batch Count")
def lampiran_by_subfolder_endpoint(
    subfolder_ftp: str = Query("", description="Nama subfolder_ftp tunggal"),
    subfolders: str = Query("", description="Daftar subfolder_ftp dipisah koma untuk hitung batch"),
    limit: int = Query(100, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_manajemen_access),
) -> Dict[str, Any]:
    from services import lampiran_service

    return lampiran_service.get_lampiran_by_subfolder(
        db,
        subfolder_ftp=subfolder_ftp,
        subfolders=subfolders,
        limit=limit,
    )


@router.post("/lampiran/upload", summary="Unggah Dokumen PDF Lampiran Kegiatan")
async def upload_lampiran_endpoint(
    request: Request,
    file: UploadFile = File(...),
    subfolder_ftp: str = Form(...),
    kategori_lampiran: Optional[str] = Form(default=None),
    path_ftp_asli: Optional[str] = Form(default=None),
    tahun: Optional[str] = Form(default=None),
    keterangan: Optional[str] = Form(default=None),
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_admin_or_staff),
) -> Dict[str, Any]:
    from services import lampiran_service

    raw = await read_upload_bytes_async(file, max_bytes=DEFAULT_MAX_UPLOAD_BYTES)
    if not raw:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Berkas PDF lampiran tidak boleh kosong.")
    return await run_in_threadpool(
        lampiran_service.upload_lampiran,
        db,
        raw_bytes=raw,
        filename=file.filename or "lampiran.pdf",
        subfolder_ftp=subfolder_ftp,
        kategori_lampiran=kategori_lampiran,
        path_ftp_asli=path_ftp_asli,
        tahun=tahun,
        keterangan=keterangan,
        current_user=current_user,
        request=request,
    )


@router.get("/lampiran/{id_lampiran}/pdf", summary="Pratinjau / Unduh PDF Lampiran Kegiatan")
def download_lampiran_pdf_endpoint(
    id_lampiran: int,
    download: bool = Query(False, description="true untuk attachment, false untuk inline"),
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_manajemen_access),
):
    from services import lampiran_service

    content, mime, filename, presigned_url = lampiran_service.get_lampiran_pdf(db, id_lampiran)
    if presigned_url:
        return RedirectResponse(url=presigned_url, status_code=307, headers={"Cache-Control": "private, no-store"})
    if not content:
        raise HTTPException(status_code=404, detail="Berkas PDF lampiran tidak ditemukan.")
    return _pdf_response(content, mime, filename, download=download)


@router.delete("/lampiran/{id_lampiran}", summary="Soft-Delete Arsip Lampiran Kegiatan")
def delete_lampiran_endpoint(
    id_lampiran: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_admin_or_staff),
) -> Dict[str, Any]:
    from services import lampiran_service

    return lampiran_service.soft_delete_lampiran(
        db,
        id_lampiran,
        current_user=current_user,
        request=request,
    )


# ==============================================================================
# 12. KODE ELLIPSE (MSO765 / FOR NPS 0726) — KHUSUS ADMIN & STAFF TDC
# ==============================================================================
class MasterKodeEllipsePayload(BaseModel):
    resource_code: Optional[str] = Field(default=None, description="Kode Resource Ellipse (mis. PK21, K002, AP02)")
    bidang_kode: Optional[str] = Field(default=None, description="Kode Bidang A–Q")
    bidang_nama: Optional[str] = Field(default=None, description="Nama Bidang")
    judul_kompetensi: str = Field(..., description="Keterangan / Judul Kompetensi")
    level_referensi: Optional[int] = Field(default=None, description="Level SKP referensi 1–9")
    jabatan: Optional[str] = Field(default=None)
    kemungkinan_jabatan: Optional[str] = Field(default=None)
    kode_mso010: Optional[str] = Field(default=None)
    institute_code: Optional[str] = Field(default="D002", description="D001 atau D002")


class AssignKodeEllipseItem(BaseModel):
    id_sertifikasi: int
    resource_code: str
    institute_code: Optional[str] = None
    level_skp: Optional[str] = None


class AssignKodeEllipseBatchRequest(BaseModel):
    assignments: List[AssignKodeEllipseItem] = Field(..., description="Daftar assignment (maks. 200 item per batch)")


@router.get("/kode-ellipse/summary", summary="Ringkasan KPI & Filter Kode Ellipse (Admin/Staff)")
def get_kode_ellipse_summary_endpoint(
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_admin_or_staff),
) -> Dict[str, Any]:
    from services import kode_ellipse_service as ellipse_svc
    return ellipse_svc.get_ellipse_summary(db)


@router.get("/kode-ellipse/records", summary="Daftar Data Kode Ellipse Format 10 Kolom MSO765 (Admin/Staff)")
def list_kode_ellipse_records_endpoint(
    q: str = Query("", description="Pencarian NID, nama, kode, judul, nomor"),
    resource_code: str = Query("", description="Filter kode Ellipse spesifik (bisa multi pisah koma, mis. A100,A106)"),
    bidang_kode: str = Query("", description="Filter bidang kerja A–Q"),
    institute_code: str = Query("", description="Filter D001 / D002"),
    nid_type: str = Query("all", description="all | organic | non_organic | invalid"),
    status_filter: str = Query("all", alias="status", description="all | AKTIF | WARNING | EXPIRED | ALWAYS_ACTIVE | BERLAKU"),
    unit_kerja: Optional[List[str]] = Query(None, description="Filter unit kerja (bisa multi)"),
    tahun: Optional[int] = Query(None, description="Filter tahun sertifikasi"),
    include_riwayat: bool = Query(False, description="Sertakan riwayat perpanjangan yang memiliki Kode Ellipse"),
    page: int = Query(1, ge=1),
    limit: int = Query(50, ge=1),
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_admin_or_staff),
) -> Dict[str, Any]:
    from services import kode_ellipse_service as ellipse_svc
    return ellipse_svc.list_ellipse_records(
        db,
        q=q,
        resource_code=resource_code,
        bidang_kode=bidang_kode,
        institute_code=institute_code,
        nid_type=nid_type,
        status_filter=status_filter,
        unit_kerja=unit_kerja,
        tahun=tahun,
        include_riwayat=include_riwayat,
        page=page,
        limit=limit,
    )


@router.get("/kode-ellipse/export-for-nps", summary="Ekspor Excel Format MSO765 'For NPS 0726.xlsx' (Admin/Staff)")
def export_kode_ellipse_for_nps_endpoint(
    request: Request,
    q: str = Query(""),
    resource_code: str = Query(""),
    bidang_kode: str = Query(""),
    institute_code: str = Query(""),
    nid_type: str = Query("all"),
    status_filter: str = Query("all", alias="status"),
    unit_kerja: Optional[List[str]] = Query(None),
    tahun: Optional[int] = Query(None),
    include_riwayat: bool = Query(False),
    sheet_mode: str = Query("by_institute", description="by_institute | by_nid"),
    include_missing: bool = Query(True, description="Sertakan sheet 'Tidak ada Resource Code'"),
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_admin_or_staff),
) -> Response:
    from services import kode_ellipse_service as ellipse_svc
    xlsx_bytes, filename = ellipse_svc.export_for_nps_workbook(
        db,
        q=q,
        resource_code=resource_code,
        bidang_kode=bidang_kode,
        institute_code=institute_code,
        nid_type=nid_type,
        status_filter=status_filter,
        unit_kerja=unit_kerja,
        tahun=tahun,
        include_riwayat=include_riwayat,
        sheet_mode=sheet_mode,
        include_missing=include_missing,
        current_user=current_user,
        request=request,
    )
    return Response(
        content=xlsx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": build_content_disposition(filename),
            "Cache-Control": "private, no-store",
        },
    )


@router.get("/kode-ellipse/catalog", summary="Kamus Resmi 1.133 Kode Ellipse & Statistik Pemakaian (Admin/Staff)")
def list_kode_ellipse_catalog_endpoint(
    q: str = Query(""),
    bidang_kode: str = Query(""),
    institute_code: str = Query(""),
    usage: str = Query("all", description="all | used | unused"),
    sort: str = Query("usage_desc", description="usage_desc | code_asc | title_asc | bidang_asc"),
    page: int = Query(1, ge=1),
    limit: int = Query(50, ge=1),
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_admin_or_staff),
) -> Dict[str, Any]:
    from services import kode_ellipse_service as ellipse_svc
    return ellipse_svc.list_master_catalog(
        db,
        q=q,
        bidang_kode=bidang_kode,
        institute_code=institute_code,
        usage=usage,
        sort=sort,
        page=page,
        limit=limit,
    )


@router.post("/kode-ellipse/catalog", status_code=status.HTTP_201_CREATED, summary="Tambah / Upsert Kode Ellipse di Kamus (Admin/Staff)")
def create_kode_ellipse_catalog_endpoint(
    payload: MasterKodeEllipsePayload,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_admin_or_staff),
) -> Dict[str, Any]:
    from services import kode_ellipse_service as ellipse_svc
    return ellipse_svc.upsert_master_kode_ellipse(
        db, payload.model_dump(), current_user=current_user, request=request
    )


@router.put("/kode-ellipse/catalog/{resource_code}", summary="Perbarui Entri Kamus Kode Ellipse (Admin/Staff)")
def update_kode_ellipse_catalog_endpoint(
    resource_code: str,
    payload: MasterKodeEllipsePayload,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_admin_or_staff),
) -> Dict[str, Any]:
    from services import kode_ellipse_service as ellipse_svc
    return ellipse_svc.upsert_master_kode_ellipse(
        db, payload.model_dump(), current_user=current_user, request=request, target_code=resource_code
    )


@router.post("/kode-ellipse/catalog/import", summary="Impor / Sinkronisasi Kamus dari Excel Komparasi Kode Baru (.xlsx)")
async def import_kode_ellipse_catalog_endpoint(
    request: Request,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_admin_or_staff),
) -> Dict[str, Any]:
    from services import kode_ellipse_service as ellipse_svc
    raw = await read_upload_bytes_async(file, max_bytes=15 * 1024 * 1024)
    return ellipse_svc.import_komparasi_workbook(
        db, content=raw, filename=file.filename or "komparasi.xlsx", current_user=current_user, request=request
    )


@router.get("/kode-ellipse/missing", summary="Daftar Sertifikat yang Belum Memiliki Kode Ellipse + Saran Otomatis (Admin/Staff)")
def list_missing_kode_ellipse_endpoint(
    q: str = Query(""),
    unit_kerja: Optional[List[str]] = Query(None),
    tahun: Optional[int] = Query(None),
    status_filter: str = Query("all", alias="status"),
    has_level_only: bool = Query(False),
    page: int = Query(1, ge=1),
    limit: int = Query(50, ge=1),
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_admin_or_staff),
) -> Dict[str, Any]:
    from services import kode_ellipse_service as ellipse_svc
    return ellipse_svc.list_missing_resource_code(
        db,
        q=q,
        unit_kerja=unit_kerja,
        tahun=tahun,
        status_filter=status_filter,
        has_level_only=has_level_only,
        page=page,
        limit=limit,
    )


@router.post("/kode-ellipse/assign", summary="Tetapkan Kode Ellipse Satuan / Massal ke Sertifikat (Admin/Staff)")
def assign_kode_ellipse_endpoint(
    payload: AssignKodeEllipseBatchRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_admin_or_staff),
) -> Dict[str, Any]:
    from services import kode_ellipse_service as ellipse_svc
    return ellipse_svc.assign_resource_codes(
        db,
        assignments=[item.model_dump() for item in payload.assignments],
        current_user=current_user,
        request=request,
    )


