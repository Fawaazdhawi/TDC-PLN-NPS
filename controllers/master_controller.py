# ============================================================================
# KATEGORI        : BACKEND CONTROLLER - MASTER JABATAN, PEGAWAI & SERTIFIKASI
# FUNGSI          : Endpoint CRUD Master Kode Jabatan (Admin), Pegawai dengan
#                   soft-delete/restore & sync Ellipse/Sheets, serta Master Sertifikasi.
# CARI            : [CARI: master jabatan, data pegawai, soft-delete pegawai, sync ellipse, master sertifikasi]
# TITIK UBAH UTAMA: create_jabatan, list_pegawai, sync_ellipse_endpoint, update_pegawai, _soft_delete_pegawai, create_master_sertifikasi
# ============================================================================

"""
Controller: Master Data Management (Kode Jabatan, Pegawai, Master Kode Sertifikasi)
Sistem Informasi Monitoring Pelatihan & Sertifikasi Pegawai — PT PLN Nusantara Power Services (Divisi TDC)

Aturan Bisnis Standar Divisi TDC:
1. CRUD Kode Jabatan HANYA boleh diakses oleh Role 'admin' (Admin TDC).
2. email_korporat pada Pegawai bersifat WAJIB (NOT NULL UNIQUE) untuk notifikasi email.
3. masa_berlaku_tahun pada Master Jenis Sertifikasi WAJIB bernilai 3 atau 5 Tahun.

Author: Theo Kawalisa Pinem (Database Engineer)
"""

import re
from typing import Optional, List
from typing import Any, Dict
from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, Query, Request, UploadFile, status
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from config.database import get_db
from models import KodeJabatan, Pegawai, MasterJenisSertifikasi
from services.rbac_middleware import require_admin, require_admin_or_staff, require_any_authenticated, invalidate_account_cache
from services.audit_service import record_audit
from services.nid_utils import (
    is_invalid_pegawai_nid,
    is_junk_pegawai_name,
    is_missing_nid_token,
    is_placeholder_email,
    is_synthetic_nid,
)
from services.upload_security import DEFAULT_MAX_UPLOAD_BYTES, read_upload_bytes_sync
from config.timeutil import now_utc_naive

router = APIRouter(tags=["Master Data (Theo)"])

EMAIL_REGEX = r"^[\w.+-]+@[\w.-]+\.\w+$"


# ==============================================================================
# SCHEMAS (PYDANTIC REQUEST/RESPONSE)
# ==============================================================================

class JabatanCreateSchema(BaseModel):
    kode_jabatan: str = Field(..., example="JBT-TDC-03")
    nama_jabatan: str = Field(..., example="Junior Officer Pelatihan")
    divisi_unit: str = Field(..., example="Divisi Training & Development Center (TDC)")
    level_struktural: Optional[str] = Field(None, example="Staf")


class JabatanUpdateSchema(BaseModel):
    kode_jabatan: Optional[str] = None
    nama_jabatan: Optional[str] = None
    divisi_unit: Optional[str] = None
    level_struktural: Optional[str] = None


class PegawaiCreateSchema(BaseModel):
    nid: str = Field(..., example="9710005E")
    nama_lengkap: str = Field(..., example="Ahmad Pratama")
    id_jabatan: int = Field(..., example=1)
    email_korporat: Optional[str] = Field(None, example="ahmad.pratama@plnnusantarapower.co.id")
    unit_kerja: str = Field(..., example="Unit Pembangkitan Paiton")
    status_aktif: Optional[int] = Field(1, example=1)


class PegawaiUpdateSchema(BaseModel):
    nid: Optional[str] = None
    nama_lengkap: Optional[str] = None
    id_jabatan: Optional[int] = None
    email_korporat: Optional[str] = None
    unit_kerja: Optional[str] = None
    status_aktif: Optional[int] = None


class BulkDeletePegawaiSchema(BaseModel):
    ids: List[int] = Field(..., description="Daftar ID Pegawai yang akan dihapus")


class GoogleSheetSyncSchema(BaseModel):
    google_sheet_url: Optional[str] = Field(None, description="URL Google Spreadsheet Data Master SDM Ellipse")
    sheet_url: Optional[str] = Field(None, description="Alias URL Google Spreadsheet Data Master SDM Ellipse")
    dry_run: bool = Field(False, description="true = pratinjau mutasi tanpa menyimpan")
    auto_sync_enabled: bool = Field(True, description="Aktifkan sinkronisasi terjadwal dari link ini")


class EllipseSyncConfigSchema(BaseModel):
    google_sheet_url: Optional[str] = Field(None, description="URL Google Spreadsheet Data Master SDM Ellipse")
    sheet_url: Optional[str] = Field(None, description="Alias URL Google Spreadsheet Data Master SDM Ellipse")
    auto_sync_enabled: bool = Field(True, description="Status auto-sync")



class MasterSertifikasiCreateSchema(BaseModel):
    kode_sertifikasi: str = Field(..., example="SKT-K3-03")
    nama_sertifikasi: str = Field(..., example="Sertifikasi Ahli K3 Listrik Tingkat 1")
    masa_berlaku_tahun: int = Field(..., example=3, description="Wajib bernilai 3 atau 5 tahun")
    lembaga_penerbit: Optional[str] = Field(None, example="Kemnaker RI")
    kategori_bidang: Optional[str] = Field(None, example="K3 & Keselamatan")


class MasterSertifikasiUpdateSchema(BaseModel):
    kode_sertifikasi: Optional[str] = None
    nama_sertifikasi: Optional[str] = None
    masa_berlaku_tahun: Optional[int] = None
    lembaga_penerbit: Optional[str] = None
    kategori_bidang: Optional[str] = None


# Guard RBAC berbasis token JWT (dahulu memakai header X-User-Role yang bisa diisi siapa saja)
verify_admin_role = require_admin


def _assert_can_read_pegawai(current_user: Dict[str, Any], id_pegawai: int) -> None:
    if current_user.get("role") == "viewer" and int(current_user.get("id_pegawai", -1)) != int(id_pegawai):
        raise HTTPException(status_code=403, detail="Akses ditolak: Viewer hanya dapat melihat data pribadinya sendiri.")


# ==============================================================================
# 1. ENDPOINT KODE JABATAN (CRUD KHUSUS ADMIN)
# ==============================================================================

@router.get("/api/jabatan")
def list_jabatan(
    db: Session = Depends(get_db),
    _user: Dict[str, Any] = Depends(require_any_authenticated),
):
    items = db.query(KodeJabatan).order_by(KodeJabatan.kode_jabatan.asc()).all()
    return {"status": "success", "total": len(items), "data": [item.to_dict() for item in items]}


@router.get("/api/jabatan/{id_jabatan}")
def get_jabatan(
    id_jabatan: int,
    db: Session = Depends(get_db),
    _user: Dict[str, Any] = Depends(require_any_authenticated),
):
    item = db.query(KodeJabatan).filter(KodeJabatan.id_jabatan == id_jabatan).first()
    if not item:
        raise HTTPException(status_code=404, detail=f"Kode jabatan dengan ID {id_jabatan} tidak ditemukan.")
    return {"status": "success", "data": item.to_dict()}


@router.post("/api/jabatan", status_code=status.HTTP_201_CREATED)
def create_jabatan(
    payload: JabatanCreateSchema,
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(verify_admin_role)
):
    clean_kode = payload.kode_jabatan.strip().upper()
    existing = db.query(KodeJabatan).filter(KodeJabatan.kode_jabatan == clean_kode).first()
    if existing:
        raise HTTPException(status_code=409, detail=f"Kode jabatan '{clean_kode}' sudah terdaftar.")

    new_jabatan = KodeJabatan(
        kode_jabatan=clean_kode,
        nama_jabatan=payload.nama_jabatan.strip(),
        divisi_unit=payload.divisi_unit.strip(),
        level_struktural=payload.level_struktural.strip() if payload.level_struktural else None
    )
    db.add(new_jabatan)
    record_audit("TAMBAH_JABATAN", "Kode Jabatan", clean_kode, new_jabatan.nama_jabatan, current_user, db=db)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail=f"Kode jabatan '{clean_kode}' sudah terdaftar.")
    db.refresh(new_jabatan)
    return {"status": "success", "message": "Kode jabatan berhasil ditambahkan.", "data": new_jabatan.to_dict()}


@router.put("/api/jabatan/{id_jabatan}")
def update_jabatan(
    id_jabatan: int,
    payload: JabatanUpdateSchema,
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(verify_admin_role)
):
    item = db.query(KodeJabatan).filter(KodeJabatan.id_jabatan == id_jabatan).first()
    if not item:
        raise HTTPException(status_code=404, detail=f"Kode jabatan dengan ID {id_jabatan} tidak ditemukan.")

    if payload.kode_jabatan:
        clean_kode = payload.kode_jabatan.strip().upper()
        if clean_kode != item.kode_jabatan:
            dup = db.query(KodeJabatan).filter(KodeJabatan.kode_jabatan == clean_kode).first()
            if dup:
                raise HTTPException(status_code=409, detail=f"Kode jabatan '{clean_kode}' sudah digunakan ID lain.")
            item.kode_jabatan = clean_kode

    if payload.nama_jabatan:
        item.nama_jabatan = payload.nama_jabatan.strip()
    if payload.divisi_unit:
        item.divisi_unit = payload.divisi_unit.strip()
    if payload.level_struktural is not None:
        item.level_struktural = payload.level_struktural.strip()

    record_audit("UBAH_JABATAN", "Kode Jabatan", item.kode_jabatan, item.nama_jabatan, current_user, db=db)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail=f"Kode jabatan '{item.kode_jabatan}' sudah digunakan ID lain.")
    db.refresh(item)
    return {"status": "success", "message": "Kode jabatan berhasil diperbarui.", "data": item.to_dict()}


@router.delete("/api/jabatan/{id_jabatan}")
def delete_jabatan(
    id_jabatan: int,
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(verify_admin_role)
):
    item = db.query(KodeJabatan).filter(KodeJabatan.id_jabatan == id_jabatan).first()
    if not item:
        raise HTTPException(status_code=404, detail=f"Kode jabatan dengan ID {id_jabatan} tidak ditemukan.")

    # Cek relasi ke pegawai aktif (RESTRICT)
    has_pegawai = db.query(Pegawai).filter(Pegawai.id_jabatan == id_jabatan).first()
    if has_pegawai:
        raise HTTPException(
            status_code=400,
            detail="Gagal menghapus: Kode jabatan ini masih berelasi dengan data pegawai aktif."
        )

    db.delete(item)
    record_audit("HAPUS_JABATAN", "Kode Jabatan", item.kode_jabatan, item.nama_jabatan, current_user, db=db)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=400, detail="Gagal menghapus: Kode jabatan masih direferensikan oleh data lain.")
    return {"status": "success", "message": f"Kode jabatan '{item.kode_jabatan}' berhasil dihapus."}


# ==============================================================================
# 2. ENDPOINT PEGAWAI (CRUD MASTER PEGAWAI DENGAN EMAIL WAJIB NOT NULL)
# ==============================================================================

# Daftar pegawai terpaginasi dengan pencarian SQL aman (LIKE escape) dan isolasi akses Viewer
@router.get("/api/pegawai")
def list_pegawai(
    unit_kerja: Optional[str] = Query(None),
    status_aktif: Optional[int] = Query(None),
    search: Optional[str] = Query(None),
    q: Optional[str] = Query(None),
    include_deleted: bool = Query(False, description="Admin: tampilkan juga pegawai yang sudah dihapus (soft delete)"),
    page: int = Query(1, ge=1),
    limit: Optional[int] = Query(None, ge=1),
    page_size: Optional[int] = Query(None, ge=1),
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_any_authenticated)
):
    from sqlalchemy.orm import joinedload
    query = db.query(Pegawai)
    if not (include_deleted and current_user.get("role") == "admin"):
        query = query.filter(Pegawai.deleted_at.is_(None))
    if current_user.get("role") == "viewer":
        query = query.filter(Pegawai.id_pegawai == int(current_user.get("id_pegawai", -1)))
    if unit_kerja:
        query = query.filter(Pegawai.unit_kerja == unit_kerja)
    if status_aktif is not None:
        query = query.filter(Pegawai.status_aktif == status_aktif)
    eff_search = (search or q or "").strip()
    if eff_search:
        from services.sertifikasi_service import escape_like
        s = f"%{escape_like(eff_search)}%"
        query = query.filter(
            (Pegawai.nama_lengkap.ilike(s, escape="\\")) |
            (Pegawai.nid.ilike(s, escape="\\")) |
            (Pegawai.email_korporat.ilike(s, escape="\\"))
        )

    eff_limit = min(200, max(1, int(limit if limit is not None else (page_size if page_size is not None else 50))))
    total = query.count()
    items = (
        query.options(joinedload(Pegawai.jabatan))
        .order_by(Pegawai.nama_lengkap.asc())
        .offset((page - 1) * eff_limit)
        .limit(eff_limit)
        .all()
    )
    # Hitung agregat sertifikasi, pelatihan & riwayat per pegawai dalam 1 batch query (zero N+1)
    peg_ids = [int(it.id_pegawai) for it in items]
    sert_counts: Dict[int, int] = {}
    pel_counts: Dict[int, int] = {}
    riw_counts: Dict[int, int] = {}
    if peg_ids:
        from sqlalchemy import func as sa_func
        from models import Pelatihan, RiwayatSertifikasi, Sertifikasi
        for pid, cnt in (
            db.query(Sertifikasi.id_pegawai, sa_func.count(Sertifikasi.id_sertifikasi))
            .filter(Sertifikasi.id_pegawai.in_(peg_ids), Sertifikasi.deleted_at.is_(None))
            .group_by(Sertifikasi.id_pegawai)
            .all()
        ):
            sert_counts[int(pid)] = int(cnt or 0)
        for pid, cnt in (
            db.query(Pelatihan.id_pegawai, sa_func.count(Pelatihan.id_pelatihan))
            .filter(Pelatihan.id_pegawai.in_(peg_ids), Pelatihan.deleted_at.is_(None))
            .group_by(Pelatihan.id_pegawai)
            .all()
        ):
            pel_counts[int(pid)] = int(cnt or 0)
        for pid, cnt in (
            db.query(RiwayatSertifikasi.id_pegawai, sa_func.count(RiwayatSertifikasi.id_riwayat))
            .filter(RiwayatSertifikasi.id_pegawai.in_(peg_ids))
            .group_by(RiwayatSertifikasi.id_pegawai)
            .all()
        ):
            riw_counts[int(pid)] = int(cnt or 0)

    data_out = []
    for item in items:
        d = item.to_dict()
        pid = int(item.id_pegawai)
        sc = sert_counts.get(pid, 0)
        pc = pel_counts.get(pid, 0)
        rc = riw_counts.get(pid, 0)
        d["jumlah_sertifikasi"] = sc
        d["jumlah_pelatihan"] = pc
        d["jumlah_riwayat"] = rc
        if is_synthetic_nid(item.nid):
            d["sumber_info"] = "Tanpa NID Resmi (Eksternal / Sertifikat Pemerintah)"
        elif (sc + pc + rc) == 0:
            d["sumber_info"] = "Data Master SDM (belum ada file sertifikat)"
        else:
            d["sumber_info"] = "Data Master & Arsip Sertifikat"
        data_out.append(d)

    pages = (total + eff_limit - 1) // eff_limit if total else 1
    return {
        "status": "success",
        "total": total,
        "page": page,
        "limit": eff_limit,
        "page_size": eff_limit,
        "pages": pages,
        "has_more": (page * eff_limit) < total,
        "data": data_out,
    }


@router.get("/api/pegawai/unit-kerja-list")
def list_unit_kerja(
    db: Session = Depends(get_db),
    _user: Dict[str, Any] = Depends(require_any_authenticated),
):
    """Daftar unik Unit Kerja (`UNITKET`) dari pegawai aktif untuk dropdown filter Unit Kerja."""
    rows = (
        db.query(Pegawai.unit_kerja)
        .filter(Pegawai.deleted_at.is_(None), Pegawai.unit_kerja.isnot(None))
        .distinct()
        .all()
    )
    units = sorted({r[0].strip() for r in rows if r[0] and r[0].strip()})
    return {"status": "success", "total": len(units), "data": units}


@router.get("/api/pegawai/sync-config")
def get_sync_config_endpoint(
    _user: Dict[str, Any] = Depends(require_admin_or_staff),
):
    """Mengambil konfigurasi & status terakhir sinkronisasi Data Master SDM (Ellipse / Google Sheets)."""
    from services.ellipse_sync_service import get_ellipse_sync_config
    cfg = get_ellipse_sync_config()
    return {"status": "success", "data": cfg, "config": cfg}


@router.put("/api/pegawai/sync-config")
def save_sync_config_endpoint(
    payload: EllipseSyncConfigSchema,
    current_user: Dict[str, Any] = Depends(require_admin_or_staff),
):
    """Menyimpan URL Google Spreadsheet untuk sinkronisasi otomatis Data Master SDM (Ellipse)."""
    from services.ellipse_sync_service import save_ellipse_sync_config
    url = (payload.google_sheet_url or payload.sheet_url or "").strip()
    cfg = save_ellipse_sync_config(
        google_sheet_url=url,
        auto_sync_enabled=payload.auto_sync_enabled,
        user=current_user,
    )
    return {"status": "success", "message": "Konfigurasi sinkronisasi Google Spreadsheet berhasil disimpan.", "data": cfg, "config": cfg}


@router.post("/api/pegawai/sync-ellipse")
def sync_ellipse_endpoint(
    file: UploadFile = File(...),
    dry_run: bool = Query(False, description="true = pratinjau daftar pegawai baru & mutasi unit tanpa menyimpan"),
    current_user: Dict[str, Any] = Depends(require_admin_or_staff),
):
    """
    Sinkronisasi Data Master SDM Bulanan (`Ellipse` .xlsx / .xlsm / .xls / .csv) via chunked streaming reader (4 MB).
    """
    from services.ellipse_sync_service import sync_ellipse_master_sdm
    content = read_upload_bytes_sync(file, max_bytes=DEFAULT_MAX_UPLOAD_BYTES)
    return sync_ellipse_master_sdm(
        content=content,
        filename=file.filename or "Data_Master_SDM_Ellipse.xlsx",
        user=current_user,
        dry_run=dry_run,
        source_label="EXCEL_UPLOAD",
        max_bytes=DEFAULT_MAX_UPLOAD_BYTES,
    )


@router.post("/api/pegawai/sync-sdm")
def sync_sdm_endpoint(
    file: UploadFile = File(...),
    dry_run: bool = Query(False, description="true = pratinjau daftar pegawai baru & mutasi unit tanpa menyimpan"),
    current_user: Dict[str, Any] = Depends(require_admin_or_staff),
):
    """
    Sinkronisasi Data Master SDM Versatile (`.xlsx`, `.xlsm` multi-sheet, `.xls` BIFF8, `.csv`, maks. 15 MB).
    Otomatis mendeteksi sheet terbaik dan parameter kolom (NID, Nama, Jabatan, Unit, Email, dll.).
    """
    from services.ellipse_sync_service import MAX_SDM_SYNC_BYTES, sync_ellipse_master_sdm
    content = read_upload_bytes_sync(file, max_bytes=MAX_SDM_SYNC_BYTES)
    return sync_ellipse_master_sdm(
        content=content,
        filename=file.filename or "Data_Master_SDM.xlsx",
        user=current_user,
        dry_run=dry_run,
        source_label="EXCEL_UPLOAD",
        max_bytes=MAX_SDM_SYNC_BYTES,
    )


@router.post("/api/pegawai/sync-google-sheet")
def sync_google_sheet_endpoint(
    payload: GoogleSheetSyncSchema,
    current_user: Dict[str, Any] = Depends(require_admin_or_staff),
):
    """
    Sinkronisasi langsung Data Master SDM (`Ellipse`) dari link Google Spreadsheet.
    """
    from services.ellipse_sync_service import sync_ellipse_from_google_sheet
    url = (payload.google_sheet_url or payload.sheet_url or "").strip()
    return sync_ellipse_from_google_sheet(
        sheet_url=url,
        user=current_user,
        dry_run=payload.dry_run,
    )


@router.get("/api/pegawai/import/template", summary="Unduh Template Excel Baku Bulk Import Pegawai (berbasis pegawai.xls)")
def download_pegawai_import_template(
    _user: Dict[str, Any] = Depends(require_admin_or_staff),
):
    """Mengunduh Template Excel (.xlsx) Bulk Import Data Pegawai berbasis struktur `pegawai.xls`."""
    from services.export_security import build_content_disposition
    from services.pegawai_import_service import generate_pegawai_import_template

    content = generate_pegawai_import_template()
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": build_content_disposition("Template_Bulk_Import_Pegawai_TDC.xlsx"),
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.post("/api/pegawai/import/preview", summary="Pratinjau Dry-Run Bulk Import Data Pegawai (.xls/.xlsx/.csv)")
def preview_pegawai_bulk_import(
    request: Request,
    file: UploadFile = File(...),
    merge_non_nid: bool = Query(True, description="Cocokkan & gabungkan otomatis pegawai NON-NID yang namanya unik (1-to-1)"),
    current_user: Dict[str, Any] = Depends(require_admin_or_staff),
):
    """Pratinjau dry-run Bulk Import Data Pegawai (maks. 10 MB, tanpa mengubah database)."""
    from services.pegawai_import_service import MAX_PEGAWAI_IMPORT_BYTES, run_pegawai_bulk_import

    content = read_upload_bytes_sync(file, max_bytes=MAX_PEGAWAI_IMPORT_BYTES)
    return run_pegawai_bulk_import(
        content,
        file.filename or "pegawai.xlsx",
        user=current_user,
        dry_run=True,
        merge_non_nid=merge_non_nid,
        request=request,
    )


@router.post("/api/pegawai/import", summary="Eksekusi Bulk Import Data Pegawai (.xls/.xlsx/.csv) & Timpa Duplikat")
def execute_pegawai_bulk_import(
    request: Request,
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    dry_run: bool = Query(False, description="true = pratinjau saja tanpa menyimpan"),
    merge_non_nid: bool = Query(True, description="Cocokkan & gabungkan otomatis pegawai NON-NID yang namanya unik (1-to-1)"),
    async_job: bool = Query(False, description="true = jalankan import di TaskQueue secara asinkron"),
    current_user: Dict[str, Any] = Depends(require_admin_or_staff),
):
    """
    Bulk Import Data Pegawai (Master SDM) hingga 10 MB / 25.000 baris.
    Duplikat NID ditimpa in-place sehingga relasi sertifikat & pelatihan tetap utuh.
    """
    from services.pegawai_import_service import MAX_PEGAWAI_IMPORT_BYTES, run_pegawai_bulk_import
    from services.task_queue_backend import get_task_queue_backend

    content = read_upload_bytes_sync(file, max_bytes=MAX_PEGAWAI_IMPORT_BYTES)
    fname = file.filename or "pegawai.xlsx"
    queue = get_task_queue_backend()
    if async_job and not dry_run:
        job_id = queue.enqueue(
            run_pegawai_bulk_import,
            content,
            fname,
            user=current_user,
            dry_run=False,
            merge_non_nid=merge_non_nid,
            background_tasks=background_tasks,
            task_name="bulk_import_pegawai",
            owner_user_id=current_user.get("id_user"),
        )
        return {"status": "queued", "job_id": job_id, "message": "Bulk Import Pegawai dijadwalkan di TaskQueue."}

    _, res = queue.run_tracked(
        run_pegawai_bulk_import,
        content,
        fname,
        user=current_user,
        dry_run=dry_run,
        merge_non_nid=merge_non_nid,
        request=request,
        task_name="bulk_import_pegawai_preview" if dry_run else "bulk_import_pegawai",
        owner_user_id=current_user.get("id_user"),
    )
    return res


@router.get("/api/pegawai/{id_pegawai}")
def get_pegawai(id_pegawai: int, db: Session = Depends(get_db),
                current_user: Dict[str, Any] = Depends(require_any_authenticated)):
    _assert_can_read_pegawai(current_user, id_pegawai)
    item = db.query(Pegawai).filter(Pegawai.id_pegawai == id_pegawai).first()
    if not item:
        raise HTTPException(status_code=404, detail=f"Pegawai dengan ID {id_pegawai} tidak ditemukan.")
    return {"status": "success", "data": item.to_dict()}


@router.post("/api/pegawai", status_code=status.HTTP_201_CREATED)
def create_pegawai(payload: PegawaiCreateSchema, db: Session = Depends(get_db),
                _user: Dict[str, Any] = Depends(require_admin_or_staff)):
    from services.nid_utils import make_default_corp_email, normalize_email_address

    if not payload.nid.strip() or not payload.nama_lengkap.strip():
        raise HTTPException(status_code=400, detail="NID dan nama lengkap wajib diisi.")
    clean_nid = payload.nid.strip().upper()
    clean_email = normalize_email_address(payload.email_korporat or "", nid=clean_nid)

    if is_missing_nid_token(clean_nid) or is_synthetic_nid(clean_nid):
        raise HTTPException(status_code=400, detail="NID tidak valid: tidak boleh memakai status tanpa NID / NON-NID.")
    nid_err = is_invalid_pegawai_nid(clean_nid)
    if nid_err:
        raise HTTPException(status_code=400, detail=nid_err)
    nama_err = is_junk_pegawai_name(
        payload.nama_lengkap,
        clean_nid,
        allow_hr_disambiguator=True,
        strict_digits=False,
    )
    if nama_err:
        raise HTTPException(status_code=400, detail=nama_err)

    # Validasi format email korporat jika diisi manual (kosong -> <UPPERCASE_NID>@pln-npservices.com)
    if clean_email:
        if is_placeholder_email(clean_email):
            raise HTTPException(status_code=400, detail="Email placeholder (.invalid) tidak dapat digunakan.")
        if not re.match(EMAIL_REGEX, clean_email):
            raise HTTPException(status_code=400, detail="Format email_korporat tidak valid.")
    else:
        existing_emails = {
            (r[0] or "").lower(): r[1].upper()
            for r in db.query(Pegawai.email_korporat, Pegawai.nid).all()
            if r[0]
        }
        clean_email = make_default_corp_email(clean_nid, existing_emails)

    # Validasi keberadaan Jabatan
    jabatan = db.query(KodeJabatan).filter(KodeJabatan.id_jabatan == payload.id_jabatan).first()
    if not jabatan:
        raise HTTPException(status_code=400, detail=f"ID Jabatan {payload.id_jabatan} tidak ditemukan.")

    # Validasi NID Unik (termasuk pegawai yang pernah dihapus — bisa dipulihkan Admin)
    existing_nid = db.query(Pegawai).filter(Pegawai.nid == clean_nid).first()
    if existing_nid:
        hint = " (data pegawai ini pernah dihapus — Admin dapat memulihkannya)" if existing_nid.deleted_at else ""
        raise HTTPException(status_code=409, detail=f"NID '{clean_nid}' sudah terdaftar{hint}.")

    # Validasi Email Korporat Unik (case-insensitive)
    if not is_placeholder_email(clean_email) and db.query(Pegawai).filter(func.lower(Pegawai.email_korporat) == clean_email.lower()).first():
        raise HTTPException(status_code=409, detail=f"Email korporat '{clean_email}' sudah terdaftar.")

    new_pegawai = Pegawai(
        nid=clean_nid,
        nama_lengkap=payload.nama_lengkap.strip(),
        id_jabatan=payload.id_jabatan,
        email_korporat=clean_email,
        unit_kerja=payload.unit_kerja.strip(),
        status_aktif=payload.status_aktif if payload.status_aktif is not None else 1
    )
    db.add(new_pegawai)
    try:
        db.flush()
        record_audit("TAMBAH_PEGAWAI", "Pegawai", clean_nid, f"{new_pegawai.nama_lengkap} — {new_pegawai.unit_kerja}", _user, db=db)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail=f"NID '{clean_nid}' atau email '{clean_email}' sudah terdaftar.")
    db.refresh(new_pegawai)
    return {"status": "success", "message": "Data pegawai berhasil disimpan.", "data": new_pegawai.to_dict()}


# Pembaruan profil pegawai (termasuk promosi NON-NID -> NID resmi) & sinkronisasi tabel User
@router.put("/api/pegawai/{id_pegawai}")
def update_pegawai(
    id_pegawai: int,
    payload: PegawaiUpdateSchema,
    request: Request,
    db: Session = Depends(get_db),
    _user: Dict[str, Any] = Depends(require_admin_or_staff),
):
    from models import User
    from models.tdc_reservasi import PortalUserAccess

    item = db.query(Pegawai).filter(Pegawai.id_pegawai == id_pegawai, Pegawai.deleted_at.is_(None)).first()
    if not item:
        raise HTTPException(status_code=404, detail=f"Pegawai dengan ID {id_pegawai} tidak ditemukan.")

    if payload.id_jabatan:
        jabatan = db.query(KodeJabatan).filter(KodeJabatan.id_jabatan == payload.id_jabatan).first()
        if not jabatan:
            raise HTTPException(status_code=400, detail=f"ID Jabatan {payload.id_jabatan} tidak ditemukan.")
        item.id_jabatan = payload.id_jabatan

    if payload.email_korporat is not None:
        from services.nid_utils import make_default_corp_email, normalize_email_address
        raw_email_in = payload.email_korporat.strip()
        if not raw_email_in:
            # Kosong -> email bawaan <UPPERCASE_NID>@pln-npservices.com (NON-NID tetap @no-email.invalid)
            existing_emails = {
                (r[0] or "").lower(): r[1].upper()
                for r in db.query(Pegawai.email_korporat, Pegawai.nid).all()
                if r[0]
            }
            item.email_korporat = make_default_corp_email(item.nid, existing_emails)
        else:
            clean_email = normalize_email_address(raw_email_in, nid=item.nid)
            if clean_email != (item.email_korporat or ""):
                if is_placeholder_email(clean_email):
                    raise HTTPException(status_code=400, detail="Email placeholder (.invalid) tidak dapat digunakan.")
                if not re.match(EMAIL_REGEX, clean_email):
                    raise HTTPException(status_code=400, detail="Format email_korporat tidak valid.")
                if db.query(Pegawai).filter(func.lower(Pegawai.email_korporat) == clean_email.lower(), Pegawai.id_pegawai != item.id_pegawai).first():
                    raise HTTPException(status_code=409, detail=f"Email '{clean_email}' sudah dipakai pegawai lain.")
                item.email_korporat = clean_email

    synced_user_id = None
    promoted_from_nid: Optional[str] = None
    if payload.nid is not None and payload.nid.strip():
        clean_nid = payload.nid.strip().upper()
        if clean_nid != item.nid:
            if is_missing_nid_token(clean_nid) or is_synthetic_nid(clean_nid):
                raise HTTPException(status_code=400, detail="NID tidak valid: tidak boleh mengubah ke status tanpa NID / NON-NID.")
            if not re.fullmatch(r"[A-Z0-9][A-Z0-9.\-]{2,29}", clean_nid):
                raise HTTPException(status_code=400, detail=f"Format NID '{clean_nid}' tidak valid (huruf/angka, 3-30 karakter).")
            dup_peg = db.query(Pegawai).filter(Pegawai.nid == clean_nid, Pegawai.id_pegawai != item.id_pegawai).first()
            if dup_peg:
                raise HTTPException(
                    status_code=409,
                    detail=(
                        f"NID '{clean_nid}' sudah terdaftar atas nama '{dup_peg.nama_lengkap}' (ID {dup_peg.id_pegawai}). "
                        f"Gunakan fitur Gabung Pegawai (POST /api/pegawai/{item.id_pegawai}/merge-to/{dup_peg.id_pegawai}) untuk menggabungkan data."
                    ),
                )
            acct = db.query(User).filter(User.id_pegawai == item.id_pegawai).first()
            if acct:
                dup_u = db.query(User).filter(User.username_nid == clean_nid, User.id_user != acct.id_user).first()
                if dup_u:
                    raise HTTPException(status_code=409, detail=f"NID '{clean_nid}' sudah digunakan oleh akun lain.")
                acct.username_nid = clean_nid
                pua = db.query(PortalUserAccess).filter(PortalUserAccess.id_user == acct.id_user).first()
                if pua:
                    pua.username_nid = clean_nid
                synced_user_id = acct.id_user
            if is_synthetic_nid(item.nid):
                promoted_from_nid = item.nid
            item.nid = clean_nid

    if payload.nama_lengkap:
        clean_nama_upd = payload.nama_lengkap.strip()
        if clean_nama_upd:
            nama_upd_err = is_junk_pegawai_name(
                clean_nama_upd,
                item.nid,
                allow_hr_disambiguator=True,
                strict_digits=False,
            )
            if nama_upd_err:
                raise HTTPException(status_code=400, detail=nama_upd_err)
            item.nama_lengkap = clean_nama_upd
    if payload.unit_kerja:
        item.unit_kerja = payload.unit_kerja.strip()
    if payload.status_aktif is not None:
        item.status_aktif = payload.status_aktif

    if promoted_from_nid:
        record_audit(
            "PROMOSI_NID_PEGAWAI",
            "Pegawai",
            item.nid,
            f"Promosi pegawai tanpa NID ({promoted_from_nid}) menjadi NID resmi {item.nid} ({item.nama_lengkap})",
            _user,
            request=request,
            db=db,
        )
    else:
        record_audit("UBAH_PEGAWAI", "Pegawai", item.nid, f"Data pegawai {item.nama_lengkap} diperbarui", _user, request=request, db=db)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="NID atau email korporat bentrok dengan data pegawai/akun lain.")
    if synced_user_id is not None:
        invalidate_account_cache(synced_user_id)
    db.refresh(item)
    return {"status": "success", "message": "Data pegawai berhasil diperbarui.", "data": item.to_dict()}


@router.post("/api/pegawai/{id_sumber}/merge-to/{id_target}", summary="Gabung Pegawai Tanpa NID ke Pegawai Ber-NID Resmi (ACID)")
def merge_pegawai_non_nid(
    id_sumber: int,
    id_target: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_admin_or_staff),
):
    """
    Menggabungkan seluruh sertifikat, riwayat, pelatihan, dan dokumen milik pegawai
    tanpa NID (`NON-NID-*`) ke pegawai ber-NID resmi secara ACID, lalu melakukan
    soft-delete pada pegawai sumber + mencatat audit `MERGE_PEGAWAI`.
    """
    from models import Dokumen, LogNotifikasiEmail, Pelatihan, RiwayatSertifikasi, Sertifikasi, User
    from services.sertifikasi_service import _enrich

    if int(id_sumber) == int(id_target):
        raise HTTPException(status_code=400, detail="Pegawai sumber dan target tidak boleh sama.")

    lo, hi = min(int(id_sumber), int(id_target)), max(int(id_sumber), int(id_target))
    q_lock = db.query(Pegawai).filter(Pegawai.id_pegawai.in_([lo, hi])).order_by(Pegawai.id_pegawai.asc())
    if db.bind is not None and db.bind.dialect.name == "postgresql":
        q_lock = q_lock.with_for_update()
    locked = {p.id_pegawai: p for p in q_lock.all()}
    sumber = locked.get(int(id_sumber))
    target = locked.get(int(id_target))

    if not sumber or sumber.deleted_at is not None:
        raise HTTPException(status_code=404, detail="Pegawai sumber tidak ditemukan atau sudah dihapus.")
    if not target or target.deleted_at is not None:
        raise HTTPException(status_code=404, detail="Pegawai target tidak ditemukan atau sudah dihapus.")
    if not is_synthetic_nid(sumber.nid):
        raise HTTPException(status_code=400, detail="Hanya pegawai tanpa NID resmi (NON-NID) yang dapat digabungkan sebagai sumber.")
    if is_synthetic_nid(target.nid):
        raise HTTPException(status_code=400, detail="Pegawai target harus memiliki NID resmi.")
    if db.query(User).filter(User.id_pegawai == sumber.id_pegawai, User.deleted_at.is_(None)).first():
        raise HTTPException(status_code=400, detail="Pegawai sumber memiliki akun login aktif dan tidak dapat digabungkan.")

    now = now_utc_naive()
    moved_sert = 0
    dedup_sert = 0
    archived_sert = 0
    moved_riw = 0
    moved_pel = 0
    dedup_pel = 0

    def _recompute_target_riwayat_chain(cert_obj: Sertifikasi) -> None:
        riw_all = (
            db.query(RiwayatSertifikasi)
            .filter(RiwayatSertifikasi.id_sertifikasi_asal == cert_obj.id_sertifikasi)
            .order_by(RiwayatSertifikasi.tgl_terbit_lama.asc(), RiwayatSertifikasi.tahun_sertifikasi_lama.asc(), RiwayatSertifikasi.id_riwayat.asc())
            .all()
        )
        for idx, r_item in enumerate(riw_all):
            r_item.perpanjangan_ke = idx
        cert_obj.perpanjangan_ke = len(riw_all)

    def _update_doc_owner(doc_id: Optional[int], new_ref_id: Optional[int] = None) -> None:
        if not doc_id:
            return
        d_obj = db.query(Dokumen).filter(Dokumen.id_dokumen == int(doc_id)).first()
        if d_obj:
            d_obj.id_pegawai = target.id_pegawai
            if new_ref_id is not None:
                d_obj.ref_id = int(new_ref_id)

    tgt_all_serts = db.query(Sertifikasi).filter(Sertifikasi.id_pegawai == target.id_pegawai).all()
    tgt_sert_by_key = {(s.judul_sertifikasi.strip().lower(), int(s.tahun_sertifikasi)): s for s in tgt_all_serts}
    tgt_active_by_title: Dict[str, List[Sertifikasi]] = {}
    for ts in tgt_all_serts:
        if ts.deleted_at is None:
            tgt_active_by_title.setdefault(ts.judul_sertifikasi.strip().lower(), []).append(ts)

    sumber_serts = (
        db.query(Sertifikasi)
        .filter(Sertifikasi.id_pegawai == sumber.id_pegawai, Sertifikasi.deleted_at.is_(None))
        .order_by(Sertifikasi.tgl_terbit.asc(), Sertifikasi.tahun_sertifikasi.asc(), Sertifikasi.id_sertifikasi.asc())
        .all()
    )

    for s in sumber_serts:
        judul_l = s.judul_sertifikasi.strip().lower()
        yr = int(s.tahun_sertifikasi)
        child_riws = db.query(RiwayatSertifikasi).filter(RiwayatSertifikasi.id_sertifikasi_asal == s.id_sertifikasi).all()
        db.query(LogNotifikasiEmail).filter(LogNotifikasiEmail.id_sertifikasi == s.id_sertifikasi).update(
            {"id_pegawai": target.id_pegawai}, synchronize_session=False
        )

        slot = tgt_sert_by_key.get((judul_l, yr))
        active_same_title = tgt_active_by_title.get(judul_l, [])

        if slot is not None and slot.deleted_at is None:
            # Duplikat aktif di tahun yang sama: perkaya PDF & metadata, lalu soft-delete sumber
            if not slot.id_dokumen and s.id_dokumen:
                slot.id_dokumen = s.id_dokumen
                slot.file_pdf_path = f"/api/sertifikasi/{slot.id_sertifikasi}/download-pdf"
                _update_doc_owner(s.id_dokumen, new_ref_id=slot.id_sertifikasi)
            for field in ("resource_code", "level_skp", "peran_skp", "institute_code", "subfolder_ftp"):
                if getattr(s, field, None) and not getattr(slot, field, None):
                    setattr(slot, field, getattr(s, field))
            for cr in child_riws:
                cr.id_sertifikasi_asal = slot.id_sertifikasi
                cr.id_pegawai = target.id_pegawai
                _update_doc_owner(cr.id_dokumen)
                moved_riw += 1
            s.deleted_at = now
            s.id_dokumen = None
            s.file_pdf_path = None
            db.flush()
            _recompute_target_riwayat_chain(slot)
            dedup_sert += 1
            continue

        if active_same_title:
            tgt_cur = max(active_same_title, key=lambda x: (x.tgl_terbit, int(x.tahun_sertifikasi)))
            if (s.tgl_terbit, yr) > (tgt_cur.tgl_terbit, int(tgt_cur.tahun_sertifikasi)):
                # Sertifikat sumber lebih baru -> arsipkan periode lama target, promosikan periode baru ke tgt_cur
                archived_old = RiwayatSertifikasi(
                    id_sertifikasi_asal=tgt_cur.id_sertifikasi,
                    id_pegawai=target.id_pegawai,
                    id_jenis_sertifikasi=tgt_cur.id_jenis_sertifikasi,
                    nomor_sertifikat_lama=tgt_cur.nomor_sertifikat,
                    judul_sertifikasi_lama=tgt_cur.judul_sertifikasi,
                    tahun_sertifikasi_lama=tgt_cur.tahun_sertifikasi,
                    tgl_terbit_lama=tgt_cur.tgl_terbit,
                    tgl_expired_lama=tgt_cur.tgl_expired,
                    file_pdf_lama_path=tgt_cur.file_pdf_path,
                    id_dokumen=tgt_cur.id_dokumen,
                    perpanjangan_ke=int(tgt_cur.perpanjangan_ke or 0),
                    resource_code=tgt_cur.resource_code,
                    level_skp=tgt_cur.level_skp,
                    peran_skp=tgt_cur.peran_skp,
                    institute_code=tgt_cur.institute_code,
                    subfolder_ftp=tgt_cur.subfolder_ftp,
                    archived_by_user=current_user.get("id_user"),
                )
                db.add(archived_old)
                db.flush()
                if archived_old.id_dokumen:
                    archived_old.file_pdf_lama_path = f"/api/riwayat/{archived_old.id_riwayat}/download-pdf"

                tgt_sert_by_key.pop((tgt_cur.judul_sertifikasi.strip().lower(), int(tgt_cur.tahun_sertifikasi)), None)
                if slot is not None and slot.deleted_at is not None:
                    slot.judul_sertifikasi = f"{slot.judul_sertifikasi[:165]} [ARSIP-MERGE-{slot.id_sertifikasi}]"
                    db.flush()

                tgt_cur.id_jenis_sertifikasi = s.id_jenis_sertifikasi
                tgt_cur.nomor_sertifikat = s.nomor_sertifikat
                tgt_cur.judul_sertifikasi = s.judul_sertifikasi
                tgt_cur.tahun_sertifikasi = s.tahun_sertifikasi
                tgt_cur.tgl_terbit = s.tgl_terbit
                tgt_cur.tgl_expired = s.tgl_expired
                tgt_cur.status_masa_berlaku = s.status_masa_berlaku
                tgt_cur.id_dokumen = s.id_dokumen
                tgt_cur.file_pdf_path = f"/api/sertifikasi/{tgt_cur.id_sertifikasi}/download-pdf" if s.id_dokumen else None
                for field in ("resource_code", "level_skp", "peran_skp", "institute_code", "subfolder_ftp"):
                    if getattr(s, field, None):
                        setattr(tgt_cur, field, getattr(s, field))
                _update_doc_owner(s.id_dokumen, new_ref_id=tgt_cur.id_sertifikasi)
                tgt_sert_by_key[(judul_l, yr)] = tgt_cur
            else:
                # Sertifikat sumber lebih lama -> arsipkan ke riwayat milik tgt_cur
                archived_src = RiwayatSertifikasi(
                    id_sertifikasi_asal=tgt_cur.id_sertifikasi,
                    id_pegawai=target.id_pegawai,
                    id_jenis_sertifikasi=s.id_jenis_sertifikasi,
                    nomor_sertifikat_lama=s.nomor_sertifikat,
                    judul_sertifikasi_lama=s.judul_sertifikasi,
                    tahun_sertifikasi_lama=s.tahun_sertifikasi,
                    tgl_terbit_lama=s.tgl_terbit,
                    tgl_expired_lama=s.tgl_expired,
                    file_pdf_lama_path=None,
                    id_dokumen=s.id_dokumen,
                    perpanjangan_ke=0,
                    resource_code=s.resource_code,
                    level_skp=s.level_skp,
                    peran_skp=s.peran_skp,
                    institute_code=s.institute_code,
                    subfolder_ftp=s.subfolder_ftp,
                    archived_by_user=current_user.get("id_user"),
                )
                db.add(archived_src)
                db.flush()
                if archived_src.id_dokumen:
                    archived_src.file_pdf_lama_path = f"/api/riwayat/{archived_src.id_riwayat}/download-pdf"
                _update_doc_owner(s.id_dokumen)

            for cr in child_riws:
                cr.id_sertifikasi_asal = tgt_cur.id_sertifikasi
                cr.id_pegawai = target.id_pegawai
                _update_doc_owner(cr.id_dokumen)
                moved_riw += 1
            s.deleted_at = now
            s.id_dokumen = None
            s.file_pdf_path = None
            db.flush()
            _recompute_target_riwayat_chain(tgt_cur)
            archived_sert += 1
            continue

        # Tidak ada sertifikat aktif dengan judul yang sama di target
        if slot is not None and slot.deleted_at is not None:
            slot.deleted_at = None
            slot.id_jenis_sertifikasi = s.id_jenis_sertifikasi
            slot.nomor_sertifikat = s.nomor_sertifikat
            slot.judul_sertifikasi = s.judul_sertifikasi
            slot.tgl_terbit = s.tgl_terbit
            slot.tgl_expired = s.tgl_expired
            slot.status_masa_berlaku = s.status_masa_berlaku
            slot.id_dokumen = s.id_dokumen
            slot.file_pdf_path = f"/api/sertifikasi/{slot.id_sertifikasi}/download-pdf" if s.id_dokumen else None
            slot.resource_code = s.resource_code
            slot.level_skp = s.level_skp
            slot.peran_skp = s.peran_skp
            slot.institute_code = s.institute_code
            slot.subfolder_ftp = s.subfolder_ftp
            _update_doc_owner(s.id_dokumen, new_ref_id=slot.id_sertifikasi)
            for cr in child_riws:
                cr.id_sertifikasi_asal = slot.id_sertifikasi
                cr.id_pegawai = target.id_pegawai
                _update_doc_owner(cr.id_dokumen)
                moved_riw += 1
            s.deleted_at = now
            s.id_dokumen = None
            s.file_pdf_path = None
            db.flush()
            _recompute_target_riwayat_chain(slot)
            tgt_active_by_title.setdefault(judul_l, []).append(slot)
        else:
            s.id_pegawai = target.id_pegawai
            _update_doc_owner(s.id_dokumen)
            for cr in child_riws:
                cr.id_pegawai = target.id_pegawai
                _update_doc_owner(cr.id_dokumen)
                moved_riw += 1
            tgt_sert_by_key[(judul_l, yr)] = s
            tgt_active_by_title.setdefault(judul_l, []).append(s)
        moved_sert += 1

    tgt_all_pel = db.query(Pelatihan).filter(Pelatihan.id_pegawai == target.id_pegawai).all()
    tgt_pel_by_key = {(p.judul_pelatihan.strip().lower(), int(p.tahun_pelaksanaan)): p for p in tgt_all_pel}
    sumber_pel = (
        db.query(Pelatihan)
        .filter(Pelatihan.id_pegawai == sumber.id_pegawai, Pelatihan.deleted_at.is_(None))
        .all()
    )
    for p in sumber_pel:
        p_key = (p.judul_pelatihan.strip().lower(), int(p.tahun_pelaksanaan))
        tgt_p = tgt_pel_by_key.get(p_key)
        if tgt_p is not None and tgt_p.deleted_at is None:
            if not tgt_p.id_dokumen and p.id_dokumen:
                tgt_p.id_dokumen = p.id_dokumen
                tgt_p.file_sertifikat_path = f"/api/pelatihan/{tgt_p.id_pelatihan}/download-pdf"
                _update_doc_owner(p.id_dokumen, new_ref_id=tgt_p.id_pelatihan)
            p.deleted_at = now
            p.id_dokumen = None
            p.file_sertifikat_path = None
            dedup_pel += 1
        elif tgt_p is not None and tgt_p.deleted_at is not None:
            tgt_p.deleted_at = None
            tgt_p.penyelenggara = p.penyelenggara
            tgt_p.tgl_mulai = p.tgl_mulai
            tgt_p.tgl_selesai = p.tgl_selesai
            tgt_p.id_dokumen = p.id_dokumen
            tgt_p.file_sertifikat_path = f"/api/pelatihan/{tgt_p.id_pelatihan}/download-pdf" if p.id_dokumen else None
            _update_doc_owner(p.id_dokumen, new_ref_id=tgt_p.id_pelatihan)
            p.deleted_at = now
            p.id_dokumen = None
            p.file_sertifikat_path = None
            moved_pel += 1
        else:
            p.id_pegawai = target.id_pegawai
            _update_doc_owner(p.id_dokumen)
            tgt_pel_by_key[p_key] = p
            moved_pel += 1

    # Pastikan tidak ada Dokumen milik record yang berpindah masih menunjuk id_pegawai sumber
    db.query(Dokumen).filter(Dokumen.id_pegawai == sumber.id_pegawai).update(
        {"id_pegawai": target.id_pegawai}, synchronize_session=False
    )

    # Soft-delete pegawai sumber & catat jejak penggabungan (lineage)
    sumber.deleted_at = now
    sumber.status_aktif = 0
    sumber.merged_into_pegawai_id = target.id_pegawai

    record_audit(
        "MERGE_PEGAWAI",
        "Pegawai",
        target.nid,
        (
            f"Gabung {sumber.nama_lengkap} ({sumber.nid}, ID {sumber.id_pegawai}) -> "
            f"{target.nama_lengkap} ({target.nid}, ID {target.id_pegawai}): "
            f"{moved_sert} sertifikat dipindah, {archived_sert} masuk riwayat, {dedup_sert} duplikat, "
            f"{moved_riw} riwayat anak, {moved_pel} pelatihan dipindah ({dedup_pel} duplikat)"
        ),
        current_user,
        request=request,
        db=db,
    )
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail=f"Gagal menggabungkan pegawai karena bentrok data unik: {type(exc).__name__}.")
    db.refresh(target)
    return {
        "status": "success",
        "message": (
            f"Data '{sumber.nama_lengkap}' (Tanpa NID) berhasil digabungkan ke '{target.nama_lengkap}' ({target.nid})."
        ),
        "data": target.to_dict(),
        "summary": {
            "id_sumber": int(id_sumber),
            "id_target": int(id_target),
            "target_nid": target.nid,
            "moved_sertifikasi": moved_sert,
            "archived_sertifikasi": archived_sert,
            "dedup_sertifikasi": dedup_sert,
            "moved_riwayat": moved_riw,
            "moved_pelatihan": moved_pel,
            "dedup_pelatihan": dedup_pel,
            "sumber_soft_deleted": True,
        },
    }


def _assert_can_delete_pegawai_target(db: Session, item: Pegawai, actor: Dict[str, Any]) -> None:
    """Staff tidak boleh menghapus (soft-delete) pegawai yang memiliki akun role 'admin'."""
    from models import User
    acct = db.query(User).filter(User.id_pegawai == item.id_pegawai, User.deleted_at.is_(None)).first()
    if acct and acct.role == "admin":
        if actor.get("role") != "admin":
            raise HTTPException(
                status_code=403,
                detail="Akses ditolak: Staff tidak diperbolehkan menghapus pegawai yang memiliki akun Admin TDC.",
            )
        active_admins = db.query(User).filter(User.role == "admin", User.is_active == 1, User.deleted_at.is_(None)).count()
        if acct.is_active and active_admins <= 1:
            raise HTTPException(
                status_code=400,
                detail="Tidak dapat menghapus pegawai yang merupakan satu-satunya Admin TDC aktif.",
            )


def _soft_delete_pegawai(db: Session, item: Pegawai, user: Dict[str, Any]) -> None:
    """FASE 3: hapus = soft delete. Data sertifikat, riwayat, PDF & log tetap tersimpan untuk audit,
    pegawai disembunyikan dari daftar & pengingat, dan akun loginnya dinonaktifkan."""
    from models import User
    _assert_can_delete_pegawai_target(db, item, user)
    item.deleted_at = now_utc_naive()
    item.status_aktif = 0
    acct = db.query(User).filter(User.id_pegawai == item.id_pegawai).first()
    if acct:
        acct.is_active = 0
        invalidate_account_cache(acct.id_user)
    record_audit("HAPUS_PEGAWAI", "Pegawai", item.nid, f"{item.nama_lengkap} dihapus (soft delete, dapat dipulihkan)", user, db=db)


@router.delete("/api/pegawai/{id_pegawai}")
def delete_pegawai(id_pegawai: int, db: Session = Depends(get_db),
                _user: Dict[str, Any] = Depends(require_admin_or_staff)):
    item = db.query(Pegawai).filter(Pegawai.id_pegawai == id_pegawai, Pegawai.deleted_at.is_(None)).first()
    if not item:
        raise HTTPException(status_code=404, detail=f"Pegawai dengan ID {id_pegawai} tidak ditemukan.")
    if int(_user.get("id_pegawai", -1)) == item.id_pegawai:
        raise HTTPException(status_code=400, detail="Anda tidak dapat menghapus data pegawai milik akun Anda sendiri.")
    _soft_delete_pegawai(db, item, _user)
    db.commit()
    return {"status": "success", "soft_delete": True,
            "message": f"Pegawai '{item.nama_lengkap}' ({item.nid}) dihapus dari daftar. Data sertifikat & riwayat tetap diarsipkan."}


@router.post("/api/pegawai/bulk-delete")
def bulk_delete_pegawai(payload: BulkDeletePegawaiSchema, db: Session = Depends(get_db),
                _user: Dict[str, Any] = Depends(require_admin_or_staff)):
    if not payload.ids:
        raise HTTPException(status_code=400, detail="Daftar ID pegawai tidak boleh kosong.")
    own = int(_user.get("id_pegawai", -1))
    items = db.query(Pegawai).filter(Pegawai.id_pegawai.in_(payload.ids), Pegawai.deleted_at.is_(None),
                                     Pegawai.id_pegawai != own).all()
    for item in items:
        _assert_can_delete_pegawai_target(db, item, _user)
    for item in items:
        _soft_delete_pegawai(db, item, _user)
    db.commit()
    return {"status": "success", "soft_delete": True, "message": f"{len(items)} data pegawai berhasil dihapus (soft delete).",
            "deleted_count": len(items)}


@router.post("/api/pegawai/{id_pegawai}/restore")
def restore_pegawai(id_pegawai: int, db: Session = Depends(get_db),
                    _user: Dict[str, Any] = Depends(require_admin)):
    item = db.query(Pegawai).filter(Pegawai.id_pegawai == id_pegawai, Pegawai.deleted_at.isnot(None)).first()
    if not item:
        raise HTTPException(status_code=404, detail="Pegawai terhapus dengan ID tersebut tidak ditemukan.")
    item.deleted_at = None
    item.status_aktif = 1
    item.merged_into_pegawai_id = None
    record_audit("PULIHKAN_PEGAWAI", "Pegawai", item.nid, f"{item.nama_lengkap} dipulihkan (akun login tetap nonaktif)", _user, db=db)
    db.commit()
    return {"status": "success", "message": f"Pegawai '{item.nama_lengkap}' dipulihkan. Aktifkan akunnya lewat Kelola User bila perlu.",
            "data": item.to_dict()}



# ==============================================================================
# 3. ENDPOINT MASTER JENIS SERTIFIKASI (3 ATAU 5 TAHUN)
# ==============================================================================

@router.get("/api/master-sertifikasi")
def list_master_sertifikasi(db: Session = Depends(get_db),
                            _user: Dict[str, Any] = Depends(require_any_authenticated)):
    items = db.query(MasterJenisSertifikasi).order_by(MasterJenisSertifikasi.kode_sertifikasi.asc()).all()
    return {"status": "success", "total": len(items), "data": [item.to_dict() for item in items]}


@router.get("/api/master-sertifikasi/{id_jenis}")
def get_master_sertifikasi(id_jenis: int, db: Session = Depends(get_db),
                           _user: Dict[str, Any] = Depends(require_any_authenticated)):
    item = db.query(MasterJenisSertifikasi).filter(MasterJenisSertifikasi.id_jenis_sertifikasi == id_jenis).first()
    if not item:
        raise HTTPException(status_code=404, detail=f"Master sertifikasi dengan ID {id_jenis} tidak ditemukan.")
    return {"status": "success", "data": item.to_dict()}


@router.post("/api/master-sertifikasi", status_code=status.HTTP_201_CREATED)
def create_master_sertifikasi(payload: MasterSertifikasiCreateSchema, db: Session = Depends(get_db),
                _user: Dict[str, Any] = Depends(require_admin_or_staff)):
    if not payload.kode_sertifikasi.strip() or not payload.nama_sertifikasi.strip():
        raise HTTPException(status_code=400, detail="Kode dan nama sertifikasi wajib diisi.")
    clean_kode = payload.kode_sertifikasi.strip().upper()

    # Validasi durasi: 0 (Selamanya / Always Active), 3, atau 5 tahun
    if payload.masa_berlaku_tahun not in (0, 3, 5):
        raise HTTPException(
            status_code=400,
            detail=f"Validasi Gagal: masa_berlaku_tahun harus bernilai 0 (Selamanya), 3, atau 5 tahun (input: {payload.masa_berlaku_tahun})."
        )

    if db.query(MasterJenisSertifikasi).filter(MasterJenisSertifikasi.kode_sertifikasi == clean_kode).first():
        raise HTTPException(status_code=409, detail=f"Kode sertifikasi '{clean_kode}' sudah terdaftar.")

    new_master = MasterJenisSertifikasi(
        kode_sertifikasi=clean_kode,
        nama_sertifikasi=payload.nama_sertifikasi.strip(),
        masa_berlaku_tahun=payload.masa_berlaku_tahun,
        lembaga_penerbit=payload.lembaga_penerbit.strip() if payload.lembaga_penerbit else None,
        kategori_bidang=payload.kategori_bidang.strip() if payload.kategori_bidang else None
    )
    db.add(new_master)
    record_audit("TAMBAH_MASTER", "Master Sertifikasi", clean_kode, f"{new_master.nama_sertifikasi} ({new_master.masa_berlaku_tahun} tahun)", _user, db=db)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail=f"Kode sertifikasi '{clean_kode}' sudah terdaftar.")
    db.refresh(new_master)
    return {"status": "success", "message": "Master jenis sertifikasi berhasil ditambahkan.", "data": new_master.to_dict()}


@router.put("/api/master-sertifikasi/{id_jenis}")
def update_master_sertifikasi(
    id_jenis: int,
    payload: MasterSertifikasiUpdateSchema,
    db: Session = Depends(get_db),
    _user: Dict[str, Any] = Depends(require_admin_or_staff)
):
    item = db.query(MasterJenisSertifikasi).filter(MasterJenisSertifikasi.id_jenis_sertifikasi == id_jenis).first()
    if not item:
        raise HTTPException(status_code=404, detail=f"Master sertifikasi dengan ID {id_jenis} tidak ditemukan.")

    if payload.masa_berlaku_tahun is not None:
        if payload.masa_berlaku_tahun not in (0, 3, 5):
            raise HTTPException(
                status_code=400,
                detail=f"Validasi Gagal: masa_berlaku_tahun harus bernilai 0 (Selamanya), 3, atau 5 tahun (input: {payload.masa_berlaku_tahun})."
            )
        item.masa_berlaku_tahun = payload.masa_berlaku_tahun

    if payload.kode_sertifikasi:
        clean_kode = payload.kode_sertifikasi.strip().upper()
        if clean_kode != item.kode_sertifikasi:
            if db.query(MasterJenisSertifikasi).filter(MasterJenisSertifikasi.kode_sertifikasi == clean_kode).first():
                raise HTTPException(status_code=409, detail=f"Kode sertifikasi '{clean_kode}' sudah terdaftar.")
            item.kode_sertifikasi = clean_kode

    if payload.nama_sertifikasi:
        item.nama_sertifikasi = payload.nama_sertifikasi.strip()
    if payload.lembaga_penerbit is not None:
        item.lembaga_penerbit = payload.lembaga_penerbit.strip()
    if payload.kategori_bidang is not None:
        item.kategori_bidang = payload.kategori_bidang.strip()

    record_audit("UBAH_MASTER", "Master Sertifikasi", item.kode_sertifikasi,
                 f"{item.nama_sertifikasi} ({item.masa_berlaku_tahun} tahun). Tanggal expired sertifikat yang sudah terbit tidak berubah.",
                 _user, db=db)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail=f"Kode sertifikasi '{item.kode_sertifikasi}' sudah terdaftar.")
    db.refresh(item)
    return {"status": "success", "message": "Master jenis sertifikasi berhasil diperbarui.", "data": item.to_dict()}


@router.delete("/api/master-sertifikasi/{id_jenis}")
def delete_master_sertifikasi(id_jenis: int, db: Session = Depends(get_db),
                _user: Dict[str, Any] = Depends(require_admin_or_staff)):
    item = db.query(MasterJenisSertifikasi).filter(MasterJenisSertifikasi.id_jenis_sertifikasi == id_jenis).first()
    if not item:
        raise HTTPException(status_code=404, detail=f"Master sertifikasi dengan ID {id_jenis} tidak ditemukan.")
    from models import Sertifikasi, RiwayatSertifikasi
    used = db.query(Sertifikasi.id_sertifikasi).filter(Sertifikasi.id_jenis_sertifikasi == id_jenis).count()
    used_riw = db.query(RiwayatSertifikasi.id_riwayat).filter(RiwayatSertifikasi.id_jenis_sertifikasi == id_jenis).count()
    if used or used_riw:
        raise HTTPException(
            status_code=400,
            detail=f"Gagal menghapus: master ini masih dipakai {used} data sertifikat dan {used_riw} arsip riwayat.",
        )
    db.delete(item)
    record_audit("HAPUS_MASTER", "Master Sertifikasi", item.kode_sertifikasi, item.nama_sertifikasi, _user, db=db)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=400, detail="Gagal menghapus: master sertifikasi masih direferensikan oleh data lain.")
    return {"status": "success", "message": f"Master jenis sertifikasi '{item.kode_sertifikasi}' berhasil dihapus."}
