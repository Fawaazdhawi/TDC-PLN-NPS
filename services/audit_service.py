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


RESERVASI_ENTITAS = ("Agenda", "Reservasi", "Ruangan", "Room", "JadwalPelatihan")
RESERVASI_AKSI = (
    "BUAT_RESERVASI", "CREATE_RESERVASI", "APPROVE_RESERVASI", "REJECT_RESERVASI",
    "BATAL_RESERVASI", "UPDATE_RESERVASI", "HAPUS_RESERVASI", "RESCHEDULE_RESERVASI",
    "BRIDGE_JADWAL_RUANGAN", "COPILOT_APPROVE", "COPILOT_REJECT", "COPILOT_BATAL_RESERVASI",
    "ALOKASI_RUANG", "SIMPAN_RUANG", "UBAH_RUANG"
)


def _apply_modul_filter(query, AuditLog, modul: Optional[str] = None):
    from sqlalchemy import or_, not_
    if not modul:
        return query
    m = str(modul).strip().lower()
    res_cond = or_(
        AuditLog.entitas.in_(RESERVASI_ENTITAS),
        AuditLog.aksi.in_(RESERVASI_AKSI),
        AuditLog.aksi.ilike("%RESERVASI%"),
        AuditLog.aksi.ilike("%AGENDA%"),
        AuditLog.aksi.ilike("%RUANG%")
    )
    if m in ("reservasi", "ruangan", "ruang", "agenda"):
        return query.filter(res_cond)
    elif m in ("sertifikasi", "sertifikat", "pelatihan", "monitoring"):
        return query.filter(not_(res_cond))
    return query


def list_audit(db, page: int = 1, page_size: int = 50, aksi: Optional[str] = None,
               nid: Optional[str] = None, q: Optional[str] = None,
               modul: Optional[str] = None) -> Dict[str, Any]:
    from sqlalchemy import or_
    from models import AuditLog
    page = max(1, int(page or 1))
    page_size = min(200, max(1, int(page_size or 50)))
    query = db.query(AuditLog)
    query = _apply_modul_filter(query, AuditLog, modul)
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


def get_audit_actors(db, modul: Optional[str] = None) -> list:
    """Mengembalikan daftar unik operator/user yang memiliki catatan aktivitas di sistem."""
    from sqlalchemy import func
    from models import AuditLog
    query = (
        db.query(AuditLog.nid, AuditLog.nama, AuditLog.role, func.count(AuditLog.id_audit).label("total_aksi"))
        .filter(AuditLog.nid.isnot(None))
    )
    query = _apply_modul_filter(query, AuditLog, modul)
    rows = (
        query.group_by(AuditLog.nid, AuditLog.nama, AuditLog.role)
        .order_by(func.count(AuditLog.id_audit).desc())
        .all()
    )
    return [{"nid": r.nid, "nama": r.nama or r.nid, "role": r.role, "total_aksi": r.total_aksi} for r in rows]


def get_audit_telemetry(db, modul: Optional[str] = None) -> Dict[str, Any]:
    """Ringkasan statistik telemetri aktivitas sistem untuk ribbon dan dashboard."""
    from sqlalchemy import func
    from models import AuditLog

    m = str(modul or "").strip().lower()
    if m in ("reservasi", "ruangan", "ruang", "agenda"):
        base_q = _apply_modul_filter(db.query(AuditLog), AuditLog, "reservasi")
        total = base_q.count()
        approve_count = _apply_modul_filter(
            db.query(func.count(AuditLog.id_audit)), AuditLog, "reservasi"
        ).filter(AuditLog.aksi.in_(["APPROVE_RESERVASI", "COPILOT_APPROVE"])).scalar() or 0
        reject_count = _apply_modul_filter(
            db.query(func.count(AuditLog.id_audit)), AuditLog, "reservasi"
        ).filter(AuditLog.aksi.in_(["REJECT_RESERVASI", "COPILOT_REJECT"])).scalar() or 0
        create_count = _apply_modul_filter(
            db.query(func.count(AuditLog.id_audit)), AuditLog, "reservasi"
        ).filter(AuditLog.aksi.in_(["BUAT_RESERVASI", "CREATE_RESERVASI", "BRIDGE_JADWAL_RUANGAN"])).scalar() or 0

        top_row = (
            _apply_modul_filter(db.query(AuditLog.nama, AuditLog.nid, AuditLog.role, func.count(AuditLog.id_audit).label("cnt")), AuditLog, "reservasi")
            .filter(AuditLog.nid.isnot(None))
            .group_by(AuditLog.nama, AuditLog.nid, AuditLog.role)
            .order_by(func.count(AuditLog.id_audit).desc())
            .first()
        )
        return {
            "modul": "reservasi",
            "total_aktivitas": total,
            "total_disetujui": approve_count,
            "total_ditolak": reject_count,
            "total_pengajuan": create_count,
            "top_actor": {
                "nama": top_row.nama or top_row.nid if top_row else "-",
                "nid": top_row.nid if top_row else "-",
                "role": top_row.role if top_row else "-",
                "total": top_row.cnt if top_row else 0
            } if top_row else None
        }

    # Modul sertifikasi / default
    base_q = _apply_modul_filter(db.query(AuditLog), AuditLog, "sertifikasi")
    total = base_q.count()
    sert_count = _apply_modul_filter(db.query(func.count(AuditLog.id_audit)), AuditLog, "sertifikasi").filter(
        AuditLog.aksi.in_(["TAMBAH_SERTIFIKASI", "PERPANJANGAN", "UBAH_SERTIFIKASI", "HAPUS_SERTIFIKASI"])
    ).scalar() or 0
    pel_count = _apply_modul_filter(db.query(func.count(AuditLog.id_audit)), AuditLog, "sertifikasi").filter(
        AuditLog.aksi.in_(["TAMBAH_PELATIHAN", "UBAH_PELATIHAN", "HAPUS_PELATIHAN"])
    ).scalar() or 0
    doc_count = _apply_modul_filter(db.query(func.count(AuditLog.id_audit)), AuditLog, "sertifikasi").filter(
        AuditLog.aksi.in_(["UNGGAH_PDF", "IMPORT_EXCEL"])
    ).scalar() or 0
    top_row = (
        _apply_modul_filter(db.query(AuditLog.nama, AuditLog.nid, AuditLog.role, func.count(AuditLog.id_audit).label("cnt")), AuditLog, "sertifikasi")
        .filter(AuditLog.nid.isnot(None))
        .group_by(AuditLog.nama, AuditLog.nid, AuditLog.role)
        .order_by(func.count(AuditLog.id_audit).desc())
        .first()
    )
    return {
        "modul": "sertifikasi",
        "total_aktivitas": total,
        "total_sertifikasi": sert_count,
        "total_pelatihan": pel_count,
        "total_dokumen": doc_count,
        "top_actor": {
            "nama": top_row.nama or top_row.nid if top_row else "-",
            "nid": top_row.nid if top_row else "-",
            "role": top_row.role if top_row else "-",
            "total": top_row.cnt if top_row else 0
        } if top_row else None
    }


def _escape_like(s: str) -> str:
    return s.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
