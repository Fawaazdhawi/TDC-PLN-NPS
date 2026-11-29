# ============================================================================
# KATEGORI        : BACKEND CONTROLLER - AUDIT LOG & TELEMETRI
# FUNGSI          : Menyajikan endpoint daftar jejak audit persisten (IP khusus
#                   Admin), aktivitas pengguna operasional, aktor, & telemetri.
# CARI            : [CARI: audit log, aktivitas pengguna, telemetri audit, ip redaksi]
# TITIK UBAH UTAMA: get_audit_log, get_user_activity_log, get_activity_actors, get_activity_telemetry
# ============================================================================

"""
Controller Audit Log Persisten (Khusus Admin & Operasional TDC) — FASE 3
Merekam jejak audit aktivitas user, input data sertifikasi, perpanjangan, dan eksekusi sistem.
"""
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from config.database import get_db
from services.audit_service import list_audit, get_audit_actors, get_audit_telemetry
from services.rbac_middleware import require_admin, require_roles

router = APIRouter(prefix="/api/audit-log", tags=["Audit Log & Aktivitas Pengguna"])

require_audit_reader = require_roles(["admin", "staff", "manajemen"], "Log Aktivitas Pengguna")


# Daftar jejak audit lengkap dengan kolom IP (khusus role Admin TDC)
@router.get("", summary="Daftar jejak audit persisten (Khusus Admin TDC)")
def get_audit_log(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    aksi: Optional[str] = None,
    nid: Optional[str] = None,
    q: Optional[str] = None,
    modul: Optional[str] = None,
    db: Session = Depends(get_db),
    _: Dict[str, Any] = Depends(require_admin),
) -> Dict[str, Any]:
    return {
        "status": "success",
        **list_audit(db, page=page, page_size=page_size, aksi=aksi, nid=nid, q=q, modul=modul, include_ip=True),
    }


# Log aktivitas operasional (Admin/Staff/Manajemen); field IP otomatis diredaksi untuk non-Admin
@router.get("/aktivitas-pengguna", summary="Log aktivitas per user untuk operasional (Admin, Staff, Manajemen)")
def get_user_activity_log(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    aksi: Optional[str] = None,
    nid: Optional[str] = None,
    q: Optional[str] = None,
    modul: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_audit_reader),
) -> Dict[str, Any]:
    is_admin = current_user.get("role") == "admin"
    res = list_audit(db, page=page, page_size=page_size, aksi=aksi, nid=nid, q=q, modul=modul, include_ip=is_admin)
    if not is_admin:
        for row in res.get("data", []):
            row["ip"] = None
    return {"status": "success", **res}


@router.get("/actors", summary="Daftar user/operator yang tercatat melakukan aktivitas")
def get_activity_actors(
    modul: Optional[str] = None,
    db: Session = Depends(get_db),
    _: Dict[str, Any] = Depends(require_audit_reader),
) -> Dict[str, Any]:
    return {"status": "success", "data": get_audit_actors(db, modul=modul)}


@router.get("/telemetry", summary="Statistik telemetri aktivitas sistem")
def get_activity_telemetry(
    modul: Optional[str] = None,
    db: Session = Depends(get_db),
    _: Dict[str, Any] = Depends(require_audit_reader),
) -> Dict[str, Any]:
    return {"status": "success", "data": get_audit_telemetry(db, modul=modul)}

