"""
Controller Zona Uji (khusus Admin): Reset Data Uji.
Lihat services/reset_service.py untuk daftar data yang dihapus & pengamannya.
"""
from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from config.database import get_db
from models import User
from services import reset_service
from services import backup_monitoring_service
from services.audit_service import record_audit
from services.auth_service import verify_password
from services.rbac_middleware import require_admin, invalidate_account_cache

router = APIRouter(prefix="/api/admin", tags=["Administrasi & Zona Uji (Admin)"])


class ResetRequest(BaseModel):
    konfirmasi: str = Field(..., description=f'Ketik persis: "{reset_service.KONFIRMASI}"')
    password: str = Field(..., description="Password akun Admin yang sedang login")


class BackupCreateRequest(BaseModel):
    include_pdfs: bool = Field(False, description="Sertakan biner PDF dalam arsip snapshot (lebih besar)")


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
    except Exception as exc:  # satu transaksi: gagal = tidak ada yang terhapus
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Reset gagal, tidak ada data yang dihapus ({type(exc).__name__}).")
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
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Pemulihan data gagal ({type(exc).__name__}: {exc}).")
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
    return {"status": "success", **backup_monitoring_service.get_monitoring_overview(db)}


@router.post("/backups", summary="Buat snapshot cadangan database Monitoring (.json.gz)")
def create_monitoring_backup(
    request: Request,
    payload: BackupCreateRequest = BackupCreateRequest(),
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_admin),
) -> Dict[str, Any]:
    created_by = current_user.get("username_nid") or current_user.get("sub") or "ADMIN"
    try:
        info = backup_monitoring_service.create_monitoring_backup(
            db,
            created_by=created_by,
            include_pdfs=bool(payload.include_pdfs),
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
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Gagal membuat backup database: {type(exc).__name__}: {exc}")
    return {
        "status": "success",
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

