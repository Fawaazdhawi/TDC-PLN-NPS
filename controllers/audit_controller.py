"""
Controller Audit Log Persisten (Khusus Admin TDC) — FASE 3
Menggantikan jejak audit lama yang hanya tersimpan di memori browser.
"""
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from config.database import get_db
from services.audit_service import list_audit
from services.rbac_middleware import require_admin

router = APIRouter(prefix="/api/audit-log", tags=["Audit Log (Admin)"])


@router.get("", summary="Daftar jejak audit (terbaru di atas, dengan pagination)")
def get_audit_log(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    aksi: Optional[str] = None,
    nid: Optional[str] = None,
    q: Optional[str] = None,
    db: Session = Depends(get_db),
    _: Dict[str, Any] = Depends(require_admin),
) -> Dict[str, Any]:
    return {"status": "success", **list_audit(db, page=page, page_size=page_size, aksi=aksi, nid=nid, q=q)}
