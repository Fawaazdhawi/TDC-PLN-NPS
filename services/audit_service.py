# ============================================================================
# KATEGORI        : BACKEND CORE [LOCKED] - AUDIT LOG & TELEMETRI
# FUNGSI          : Pencatatan jejak audit persisten atomik (aksi, entitas, IP
#                   proxy terpercaya, request_id, user_agent, & diff changes),
#                   kueri terindeks per modul, daftar aktor, dan telemetri KPI.
# CARI            : [CARI: audit log, record_audit, list_audit, telemetri aktivitas, get_audit_actors]
# TITIK UBAH UTAMA: record_audit, _infer_modul, _apply_modul_filter, list_audit, get_audit_actors, get_audit_telemetry
# ============================================================================

"""
Service Audit Log Persisten (FASE 3)

Setiap perubahan data penting (tambah/ubah/hapus, perpanjangan, unggah PDF, import, kelola akun,
login gagal beruntun, kirim email manual) dicatat ke tabel `audit_log`. Dulu jejak audit hanya
tersimpan di memori browser dan hilang saat halaman dimuat ulang.
"""

import ipaddress
import json
import logging
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger("tdc.audit")

MAX_RINCIAN = 2000
MAX_CHANGES_JSON = 4000


def _parse_trusted_proxy_networks(raw: str) -> Tuple[bool, List[Any]]:
    trust_all = False
    nets: List[Any] = []
    for part in (raw or "").split(","):
        tok = part.strip()
        if not tok:
            continue
        if tok == "*":
            trust_all = True
            continue
        try:
            if "/" in tok:
                nets.append(ipaddress.ip_network(tok, strict=False))
            else:
                ip_obj = ipaddress.ip_address(tok)
                nets.append(ipaddress.ip_network(f"{ip_obj}/{ip_obj.max_prefixlen}", strict=False))
        except ValueError:
            continue
    return trust_all, nets


def _is_trusted_proxy_ip(ip_str: Optional[str], trust_all: bool, nets: List[Any]) -> bool:
    if trust_all:
        return True
    if not ip_str:
        return False
    try:
        addr = ipaddress.ip_address(ip_str.strip())
    except ValueError:
        return False
    return any(addr in net for net in nets)


def _client_ip(request) -> Optional[str]:
    """
    Ambil IP klien secara tahan spoofing:
    - Bila `TRUST_PROXY_HEADERS=0` (default) atau peer langsung bukan proxy tepercaya
      (`FORWARDED_ALLOW_IPS`), seluruh header `X-Forwarded-For` / `X-Real-IP` diabaikan.
    - Bila dipercaya: prioritaskan `x-vercel-forwarded-for` (di Vercel), lalu hop paling kanan
      di `x-forwarded-for` yang berada di luar `FORWARDED_ALLOW_IPS`, lalu `x-real-ip`.
    """
    if request is None:
        return None
    try:
        from config.settings import settings

        peer_host = (request.client.host if request.client else None)
        if not settings.trust_proxy_headers:
            return peer_host[:64] if peer_host else None

        trust_all, trusted_nets = _parse_trusted_proxy_networks(settings.forwarded_allow_ips)
        peer_is_trusted = (
            settings.is_vercel
            or _is_trusted_proxy_ip(peer_host, trust_all, trusted_nets)
        )
        if not peer_is_trusted:
            return peer_host[:64] if peer_host else None

        if settings.is_vercel:
            v_fwd = (request.headers.get("x-vercel-forwarded-for") or "").strip()
            if v_fwd:
                parts = [p.strip() for p in v_fwd.split(",") if p.strip()]
                if parts:
                    return parts[-1][:64]

        xff = (request.headers.get("x-forwarded-for") or "").strip()
        if xff:
            hops = [h.strip() for h in xff.split(",") if h.strip()]
            # Ambil hop paling kanan yang bukan proxy tepercaya (anti-spoofing leftmost XFF)
            for hop in reversed(hops):
                if not _is_trusted_proxy_ip(hop, False, trusted_nets):
                    return hop[:64]
            if hops:
                return hops[-1][:64]

        x_real = (request.headers.get("x-real-ip") or "").strip()
        if x_real:
            return x_real[:64]

        return peer_host[:64] if peer_host else None
    except Exception:
        return None


def _extract_request_id(request) -> Optional[str]:
    try:
        if request is not None:
            state_rid = getattr(getattr(request, "state", None), "request_id", None)
            if state_rid:
                return str(state_rid)[:64]
            for hdr in ("x-request-id", "x-correlation-id"):
                val = (request.headers.get(hdr) or "").strip()
                if val:
                    return val[:64]
        from config.observability import get_request_id
        ctx_rid = get_request_id()
        if ctx_rid and ctx_rid != "-":
            return str(ctx_rid)[:64]
    except Exception:
        pass
    return None


def _extract_user_agent(request) -> Optional[str]:
    if request is None:
        return None
    try:
        ua = (request.headers.get("user-agent") or "").strip()
        return ua[:255] if ua else None
    except Exception:
        return None


RESERVASI_ENTITAS = ("Agenda", "Reservasi", "Ruangan", "Room", "JadwalPelatihan", "Presensi")
RESERVASI_AKSI = (
    "BUAT_RESERVASI", "CREATE_RESERVASI", "APPROVE_RESERVASI", "REJECT_RESERVASI",
    "BATAL_RESERVASI", "UPDATE_RESERVASI", "HAPUS_RESERVASI", "RESCHEDULE_RESERVASI",
    "BRIDGE_JADWAL_RUANGAN", "COPILOT_APPROVE", "COPILOT_REJECT", "COPILOT_BATAL_RESERVASI",
    "COPILOT_RESERVASI", "ALOKASI_RUANG", "SIMPAN_RUANG", "UBAH_RUANG", "HAPUS_RUANG",
    "EXPORT_PRESENSI_ZIP", "PURGE_FOTO_PRESENSI", "PURGE_FOTO_PRESENSI_MASSAL",
    "REGEN_QR_PRESENSI", "UPDATE_PRESENSI_SETTING", "HAPUS_RECORD_PRESENSI",
    "CRON_PURGE_FOTO_PRESENSI",
)


def _infer_modul(aksi: str, entitas: str, explicit_modul: Optional[str] = None) -> str:
    if explicit_modul:
        m = str(explicit_modul).strip().lower()
        if m in ("reservasi", "ruangan", "ruang", "agenda", "presensi"):
            return "reservasi"
        if m in ("sertifikasi", "sertifikat", "pelatihan", "monitoring"):
            return "sertifikasi"
        return m[:40] or "sertifikasi"
    aksi_u = str(aksi or "").upper()
    if (
        str(entitas or "") in RESERVASI_ENTITAS
        or aksi_u in RESERVASI_AKSI
        or any(tok in aksi_u for tok in ("RESERVASI", "AGENDA", "RUANG", "PRESENSI"))
    ):
        return "reservasi"
    return "sertifikasi"


def _serialize_changes(changes: Any) -> Optional[str]:
    if changes is None:
        return None
    if isinstance(changes, str):
        return changes[:MAX_CHANGES_JSON]
    try:
        return json.dumps(changes, ensure_ascii=False, default=str)[:MAX_CHANGES_JSON]
    except Exception:
        return str(changes)[:MAX_CHANGES_JSON]


def record_audit(
    aksi: str,
    entitas: str,
    entitas_id: Any = None,
    rincian: str = "",
    user: Optional[Dict[str, Any]] = None,
    request=None,
    db=None,
    *,
    modul: Optional[str] = None,
    request_id: Optional[str] = None,
    user_agent: Optional[str] = None,
    changes: Optional[Any] = None,
) -> None:
    """
    Mencatat satu baris audit persisten lengkap dengan `modul` terindeks, `ip`, `request_id`,
    `user_agent`, & `changes_json`.
    - Jika `db` diberikan, baris ikut transaksi pemanggil (atomik dengan perubahan datanya).
    - Jika tidak, dicatat di sesi terpisah secara best-effort (kegagalan audit tidak menggagalkan aksi).
    """
    from models import AuditLog
    user = user or {}
    row = AuditLog(
        id_user=user.get("id_user"),
        nid=str(user.get("nid") or user.get("username_nid") or user.get("sub") or "")[:30] or None,
        nama=(user.get("nama_lengkap") or user.get("nama") or None),
        role=user.get("role"),
        aksi=str(aksi)[:40],
        entitas=str(entitas)[:40],
        entitas_id=str(entitas_id)[:40] if entitas_id is not None else None,
        rincian=(rincian or "")[:MAX_RINCIAN],
        ip=_client_ip(request),
        modul=_infer_modul(aksi, entitas, modul),
        request_id=(str(request_id)[:64] if request_id else _extract_request_id(request)),
        user_agent=(str(user_agent)[:255] if user_agent else _extract_user_agent(request)),
        changes_json=_serialize_changes(changes),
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
        logger.warning("Gagal mencatat audit %s: %r", aksi, exc)


def _apply_modul_filter(query, AuditLog, modul: Optional[str] = None):
    """Filter modul menggunakan kolom terindeks `audit_log.modul` (0× ILIKE scan)."""
    if not modul:
        return query
    m = str(modul).strip().lower()
    if m in ("reservasi", "ruangan", "ruang", "agenda", "presensi"):
        return query.filter(AuditLog.modul == "reservasi")
    elif m in ("sertifikasi", "sertifikat", "pelatihan", "monitoring"):
        return query.filter(AuditLog.modul == "sertifikasi")
    return query.filter(AuditLog.modul == m)


# Mengambil daftar log audit terpaginasi dengan filter modul, aksi, NID, dan kata kunci
def list_audit(db, page: int = 1, page_size: int = 50, aksi: Optional[str] = None,
               nid: Optional[str] = None, q: Optional[str] = None,
               modul: Optional[str] = None, include_ip: bool = False) -> Dict[str, Any]:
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
            "pages": (total + page_size - 1) // page_size, "data": [r.to_dict(include_ip=include_ip) for r in rows]}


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
    """Ringkasan statistik telemetri aktivitas sistem via 1 query CASE WHEN + 1 top_actor query."""
    from sqlalchemy import case, func
    from models import AuditLog

    m = str(modul or "").strip().lower()
    if m in ("reservasi", "ruangan", "ruang", "agenda"):
        agg = _apply_modul_filter(
            db.query(
                func.count(AuditLog.id_audit),
                func.coalesce(func.sum(case((AuditLog.aksi.in_(["APPROVE_RESERVASI", "COPILOT_APPROVE"]), 1), else_=0)), 0),
                func.coalesce(func.sum(case((AuditLog.aksi.in_(["REJECT_RESERVASI", "COPILOT_REJECT"]), 1), else_=0)), 0),
                func.coalesce(func.sum(case((AuditLog.aksi.in_(["BUAT_RESERVASI", "CREATE_RESERVASI", "BRIDGE_JADWAL_RUANGAN"]), 1), else_=0)), 0),
            ),
            AuditLog,
            "reservasi",
        ).one()

        top_row = (
            _apply_modul_filter(db.query(AuditLog.nama, AuditLog.nid, AuditLog.role, func.count(AuditLog.id_audit).label("cnt")), AuditLog, "reservasi")
            .filter(AuditLog.nid.isnot(None))
            .group_by(AuditLog.nama, AuditLog.nid, AuditLog.role)
            .order_by(func.count(AuditLog.id_audit).desc())
            .first()
        )
        return {
            "modul": "reservasi",
            "total_aktivitas": int(agg[0] or 0),
            "total_disetujui": int(agg[1] or 0),
            "total_ditolak": int(agg[2] or 0),
            "total_pengajuan": int(agg[3] or 0),
            "top_actor": {
                "nama": top_row.nama or top_row.nid if top_row else "-",
                "nid": top_row.nid if top_row else "-",
                "role": top_row.role if top_row else "-",
                "total": top_row.cnt if top_row else 0
            } if top_row else None
        }

    # Modul sertifikasi / default
    agg = _apply_modul_filter(
        db.query(
            func.count(AuditLog.id_audit),
            func.coalesce(func.sum(case((AuditLog.aksi.in_(["TAMBAH_SERTIFIKASI", "PERPANJANGAN", "UBAH_SERTIFIKASI", "HAPUS_SERTIFIKASI"]), 1), else_=0)), 0),
            func.coalesce(func.sum(case((AuditLog.aksi.in_(["TAMBAH_PELATIHAN", "UBAH_PELATIHAN", "HAPUS_PELATIHAN"]), 1), else_=0)), 0),
            func.coalesce(func.sum(case((AuditLog.aksi.in_(["UNGGAH_PDF", "IMPORT_EXCEL"]), 1), else_=0)), 0),
        ),
        AuditLog,
        "sertifikasi",
    ).one()
    top_row = (
        _apply_modul_filter(db.query(AuditLog.nama, AuditLog.nid, AuditLog.role, func.count(AuditLog.id_audit).label("cnt")), AuditLog, "sertifikasi")
        .filter(AuditLog.nid.isnot(None))
        .group_by(AuditLog.nama, AuditLog.nid, AuditLog.role)
        .order_by(func.count(AuditLog.id_audit).desc())
        .first()
    )
    return {
        "modul": "sertifikasi",
        "total_aktivitas": int(agg[0] or 0),
        "total_sertifikasi": int(agg[1] or 0),
        "total_pelatihan": int(agg[2] or 0),
        "total_dokumen": int(agg[3] or 0),
        "top_actor": {
            "nama": top_row.nama or top_row.nid if top_row else "-",
            "nid": top_row.nid if top_row else "-",
            "role": top_row.role if top_row else "-",
            "total": top_row.cnt if top_row else 0
        } if top_row else None
    }


def _escape_like(s: str) -> str:
    return s.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
