"""
Service Audit Log Persisten (FASE 3)

Setiap perubahan data penting (tambah/ubah/hapus, perpanjangan, unggah PDF, import, kelola akun,
login gagal beruntun, kirim email manual) dicatat ke tabel `audit_log`. Dulu jejak audit hanya
tersimpan di memori browser dan hilang saat halaman dimuat ulang.
"""

from typing import Any, Dict, Optional

MAX_RINCIAN = 2000


def _client_ip(request) -> Optional[str]:
    if request is None:
        return None
    try:
        import os as _os
        trust_proxy = bool(_os.getenv("VERCEL") or _os.getenv("TRUST_PROXY_HEADERS") == "1")
        if trust_proxy:
            fwd = request.headers.get("x-forwarded-for") or request.headers.get("x-real-ip")
            if fwd:
                return fwd.split(",")[0].strip()[:64]
        return (request.client.host if request.client else None)
    except Exception:
        return None


def record_audit(aksi: str, entitas: str, entitas_id: Any = None, rincian: str = "",
                 user: Optional[Dict[str, Any]] = None, request=None, db=None) -> None:
    """
    Mencatat satu baris audit.
    - Jika `db` diberikan, baris ikut transaksi pemanggil (atomik dengan perubahan datanya).
    - Jika tidak, dicatat di sesi terpisah secara best-effort (kegagalan audit tidak menggagalkan aksi).
    """
    from models import AuditLog
    user = user or {}
    row = AuditLog(
        id_user=user.get("id_user"),
        nid=str(user.get("nid") or user.get("sub") or "")[:30] or None,
        nama=(user.get("nama_lengkap") or user.get("nama") or None),
        role=user.get("role"),
        aksi=str(aksi)[:40],
        entitas=str(entitas)[:40],
        entitas_id=str(entitas_id)[:40] if entitas_id is not None else None,
        rincian=(rincian or "")[:MAX_RINCIAN],
        ip=_client_ip(request),
    )
    if db is not None:
        db.add(row)
        return
    try:
        from config.database import SessionLocal
        s = SessionLocal()
        try:
            s.add(row)
            s.commit()
        finally:
            s.close()
    except Exception as exc:  # pragma: no cover
        print(f"[AUDIT] Gagal mencatat audit {aksi}: {exc!r}")


def list_audit(db, page: int = 1, page_size: int = 50, aksi: Optional[str] = None,
               nid: Optional[str] = None, q: Optional[str] = None) -> Dict[str, Any]:
    from sqlalchemy import or_
    from models import AuditLog
    page = max(1, int(page or 1))
    page_size = min(200, max(1, int(page_size or 50)))
    query = db.query(AuditLog)
    if aksi:
        query = query.filter(AuditLog.aksi == aksi)
    if nid:
        query = query.filter(AuditLog.nid == nid.strip().upper())
    if q:
        like = f"%{_escape_like(q.strip())}%"
        query = query.filter(or_(AuditLog.rincian.ilike(like, escape="\\"), AuditLog.nama.ilike(like, escape="\\"),
                                 AuditLog.nid.ilike(like, escape="\\")))
    total = query.count()
    rows = query.order_by(AuditLog.waktu.desc(), AuditLog.id_audit.desc()).offset((page - 1) * page_size).limit(page_size).all()
    return {"total": total, "page": page, "page_size": page_size,
            "pages": (total + page_size - 1) // page_size, "data": [r.to_dict() for r in rows]}


def _escape_like(s: str) -> str:
    return s.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
