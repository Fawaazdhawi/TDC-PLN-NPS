# ============================================================================
# KATEGORI        : BACKEND CONTROLLER - ADMIN MONITORING (RESET & BACKUP/RESTORE)
# FUNGSI          : Endpoint khusus Admin TDC untuk reset/restore baseline
#                   zona uji serta backup/restore snapshot Monitoring (.json.gz).
# CARI            : [CARI: reset data uji, restore baseline, backup monitoring, restore monitoring]
# TITIK UBAH UTAMA: preview_reset, execute_reset, execute_restore_baseline, create_monitoring_backup, preview_monitoring_restore, execute_monitoring_restore
# ============================================================================

"""
Controller Zona Uji (khusus Admin): Reset Data Uji.
Lihat services/reset_service.py untuk daftar data yang dihapus & pengamannya.
"""
import logging
import uuid
from typing import Any, Dict

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from config.database import SessionLocal, get_db
from config.settings import settings
from models import User
from services import reset_service
from services import backup_monitoring_service
from services.audit_service import record_audit
from services.auth_service import verify_password
from services.rbac_middleware import require_admin, invalidate_account_cache
from services.restore_service import (
    MAX_WEB_RESTORE_UPLOAD_BYTES,
    execute_restore,
    preview_restore,
)
from services.task_queue_backend import get_task_queue_backend
from services.upload_security import read_upload_bytes_sync

logger = logging.getLogger("tdc.admin")
router = APIRouter(prefix="/api/admin", tags=["Administrasi & Zona Uji (Admin)"])


class ResetRequest(BaseModel):
    konfirmasi: str = Field(..., description=f'Ketik persis: "{reset_service.KONFIRMASI}"')
    password: str = Field(..., description="Password akun Admin yang sedang login")


class BackupCreateRequest(BaseModel):
    include_pdfs: bool = Field(False, description="Sertakan biner PDF dalam arsip snapshot (lebih besar)")


# Dry-run reset zona uji serta eksekusi satu transaksi dengan verifikasi password Admin
@router.get("/reset-data", summary="Pratinjau Reset Data Uji (jumlah data yang akan dihapus / disimpan)")
def preview_reset(db: Session = Depends(get_db), _: Dict[str, Any] = Depends(require_admin)) -> Dict[str, Any]:
    return {"status": "success", **reset_service.preview(db)}


@router.post("/reset-data", summary="Jalankan Reset Data Uji (satu transaksi)")
def execute_reset(payload: ResetRequest, request: Request, db: Session = Depends(get_db),
                  current_user: Dict[str, Any] = Depends(require_admin)) -> Dict[str, Any]:
    if payload.konfirmasi.strip().upper() != reset_service.KONFIRMASI:
        raise HTTPException(status_code=400, detail=f'Ketik "{reset_service.KONFIRMASI}" persis untuk melanjutkan.')
    user = db.query(User).filter(User.id_user == int(current_user["id_user"])).first()
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Password Admin salah. Data tidak dihapus.")
    try:
        dihapus = reset_service.run_reset(db)
        rincian = ", ".join(f"{k}={v}" for k, v in dihapus.items())
        record_audit("RESET_DATA", "Zona Uji", None, f"Reset data uji: {rincian}", current_user, request, db=db)
        db.commit()
    except HTTPException:
        db.rollback()
        raise
    except Exception:  # satu transaksi: gagal = tidak ada yang terhapus
        db.rollback()
        err_id = uuid.uuid4().hex[:10]
        logger.exception("Reset data uji gagal [%s]", err_id)
        raise HTTPException(
            status_code=500,
            detail={"message": f"Reset gagal, tidak ada data yang dihapus (ref: {err_id}).", "error_id": err_id},
        )
    invalidate_account_cache()
    return {"status": "success", "message": "Data uji dihapus. Akun login, master jabatan & master sertifikasi tetap ada.",
            "dihapus": dihapus}


@router.post("/restore-baseline", summary="Pulihkan Data Standar (310 Sertifikat & Pegawai Lengkap)")
def execute_restore_baseline(payload: ResetRequest, request: Request, db: Session = Depends(get_db),
                             current_user: Dict[str, Any] = Depends(require_admin)) -> Dict[str, Any]:
    if payload.konfirmasi.strip().upper() != reset_service.KONFIRMASI:
        raise HTTPException(status_code=400, detail=f'Ketik "{reset_service.KONFIRMASI}" persis untuk melanjutkan.')
    user = db.query(User).filter(User.id_user == int(current_user["id_user"])).first()
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Password Admin salah. Data tidak dipulihkan.")
    try:
        dipulihkan = reset_service.run_restore_baseline(db)
        rincian = ", ".join(f"{k}={v}" for k, v in dipulihkan.items())
        record_audit("RESTORE_BASELINE", "Zona Uji", None, f"Pulihkan data uji standar: {rincian}", current_user, request, db=db)
        db.commit()
    except HTTPException:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        err_id = uuid.uuid4().hex[:10]
        logger.exception("Pemulihan baseline gagal [%s]", err_id)
        raise HTTPException(
            status_code=500,
            detail={"message": f"Pemulihan data gagal (ref: {err_id}).", "error_id": err_id},
        )
    invalidate_account_cache()
    return {
        "status": "success",
        "message": "Data uji standar (310 sertifikasi, 382 pegawai, 79 pelatihan) berhasil dipulihkan.",
        "dipulihkan": dipulihkan
    }


@router.get("/backups", summary="Ringkasan tabel Monitoring & daftar snapshot backup")
def list_monitoring_backups(
    db: Session = Depends(get_db),
    _: Dict[str, Any] = Depends(require_admin),
) -> Dict[str, Any]:
    return {
        "status": "success",
        "restore_enabled": settings.allow_web_db_restore,
        **backup_monitoring_service.get_monitoring_overview(db),
    }


def _run_monitoring_backup_job(created_by: str, include_pdfs: bool) -> Dict[str, Any]:
    with SessionLocal() as job_db:
        return backup_monitoring_service.create_monitoring_backup(
            job_db,
            created_by=created_by,
            include_pdfs=include_pdfs,
        )


# Membuat snapshot cadangan database Monitoring (.json.gz) via TaskQueue (opsional sinkron/asinkron)
@router.post("/backups", summary="Buat snapshot cadangan database Monitoring (.json.gz)")
def create_monitoring_backup(
    request: Request,
    background_tasks: BackgroundTasks,
    payload: BackupCreateRequest = BackupCreateRequest(),
    async_job: bool = Query(False, description="true = jalankan backup di TaskQueue secara asinkron"),
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_admin),
) -> Dict[str, Any]:
    created_by = current_user.get("username_nid") or current_user.get("sub") or "ADMIN"
    queue = get_task_queue_backend()
    if async_job:
        job_id = queue.enqueue(
            _run_monitoring_backup_job,
            created_by,
            bool(payload.include_pdfs),
            background_tasks=background_tasks,
            task_name="monitoring_backup_create",
            owner_user_id=current_user.get("id_user"),
        )
        return {"status": "queued", "job_id": job_id, "message": "Backup database Monitoring dijadwalkan di TaskQueue."}
    try:
        job_id, info = queue.run_tracked(
            backup_monitoring_service.create_monitoring_backup,
            db,
            created_by=created_by,
            include_pdfs=bool(payload.include_pdfs),
            task_name="monitoring_backup_create",
            owner_user_id=current_user.get("id_user"),
        )
        record_audit(
            "BACKUP_MONITORING",
            "Database Monitoring",
            None,
            f"Snapshot {info['filename']} ({info['total_rows']} baris, {info['size_kb']} KB)",
            current_user,
            request,
            db=db,
        )
        db.commit()
    except HTTPException:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        err_id = uuid.uuid4().hex[:10]
        logger.exception("Gagal membuat backup Monitoring [%s]", err_id)
        raise HTTPException(
            status_code=500,
            detail={"message": f"Gagal membuat backup database (ref: {err_id}).", "error_id": err_id},
        )
    return {
        "status": "success",
        "job_id": job_id,
        "message": f"Backup database Monitoring '{info['filename']}' ({info['total_rows']} baris) berhasil dibuat.",
        "data": info,
        "backups": backup_monitoring_service.list_monitoring_backups(),
    }


@router.get("/backups/download/{filename}", summary="Unduh berkas snapshot backup Monitoring")
def download_monitoring_backup(
    filename: str,
    _: Dict[str, Any] = Depends(require_admin),
):
    target = backup_monitoring_service.resolve_backup_path(filename)
    return FileResponse(
        path=target,
        filename=filename,
        media_type="application/gzip",
        headers={"Cache-Control": "no-store"},
    )


@router.delete("/backups/{filename}", summary="Hapus berkas snapshot backup Monitoring lama")
def remove_monitoring_backup(
    filename: str,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_admin),
) -> Dict[str, Any]:
    res = backup_monitoring_service.delete_monitoring_backup(filename)
    record_audit("HAPUS_BACKUP_MONITORING", "Database Monitoring", None, f"Menghapus {filename}", current_user, request, db=db)
    db.commit()
    return {"status": "success", "message": f"Berkas cadangan '{filename}' dihapus.", **res}


# Alur 2-langkah pemulihan database Monitoring: dry-run preview token lalu eksekusi atomik
@router.post("/backups/restore/preview", summary="Dry-Run Pratinjau Pemulihan Snapshot Monitoring (.json.gz)")
def preview_monitoring_restore(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_admin),
) -> Dict[str, Any]:
    if not settings.allow_web_db_restore:
        raise HTTPException(
            status_code=403,
            detail="Restore database melalui web dinonaktifkan di lingkungan ini (ALLOW_WEB_DB_RESTORE=0). Gunakan CLI scripts/restore_snapshot.py.",
        )
    raw_bytes = read_upload_bytes_sync(file, max_bytes=MAX_WEB_RESTORE_UPLOAD_BYTES)
    data = preview_restore(db, "monitoring", raw_bytes, current_user=current_user)
    return {"status": "success", **data}


@router.post("/backups/restore/execute", summary="Eksekusi Pemulihan Snapshot Monitoring Atomik (Admin + Step-Up)")
def execute_monitoring_restore(
    request: Request,
    file: UploadFile = File(...),
    preview_token: str = Form(...),
    password: str = Form(...),
    konfirmasi: str = Form(...),
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_admin),
) -> Dict[str, Any]:
    if not settings.allow_web_db_restore:
        raise HTTPException(
            status_code=403,
            detail="Restore database melalui web dinonaktifkan di lingkungan ini (ALLOW_WEB_DB_RESTORE=0). Gunakan CLI scripts/restore_snapshot.py.",
        )
    raw_bytes = read_upload_bytes_sync(file, max_bytes=MAX_WEB_RESTORE_UPLOAD_BYTES)
    res = execute_restore(
        db,
        "monitoring",
        raw_bytes,
        current_user=current_user,
        request=request,
        preview_token=preview_token,
        password=password,
        konfirmasi=konfirmasi,
    )
    return {
        "status": "success",
        "message": (
            f"Pemulihan database Monitoring selesai "
            f"(+{res['totals']['inserted']} baru, {res['totals']['updated']} diperbarui)."
        ),
        "data": res,
    }

