# ============================================================================
# KATEGORI        : BACKEND SERVICE - REGISTRI 20 TOOL AI COPILOT
# FUNGSI          : Definisi skema dan eksekutor 20 tool internal (Publik, Pegawai,
#                   Operator/Manajemen, & Admin), guard RBAC 4-tier dari JWT,
#                   serta alur konfirmasi mutasi HitL single-use di StateBackend.
# CARI            : [CARI: 20 tool AI, role admin AI, RBAC copilot, HitL konfirmasi, resolve_copilot_caps, execute_confirmed_action]
# TITIK UBAH UTAMA: resolve_copilot_caps, TOOL_SPECS, get_allowed_tools, get_allowed_tools_for_intent, execute_tool_call, execute_confirmed_action
# ============================================================================

"""
Registry & Eksekutor Tool Coarse-Grained untuk TDC Copilot (RBAC 4-Tier Keras).

Prinsip Keamanan & Efisiensi:
1. Tier RBAC ditentukan mutlak dari token JWT yang tervalidasi backend, BUKAN dari teks prompt.
2. Skema tool (OpenAI/Omniroute & Gemini Function Declarations) hanya mengirim tool yang
   diizinkan untuk (tier, mode) pengguna saat ini.
3. Eksekutor Python memvalidasi ulang izin sebelum mengeksekusi tool maupun action konfirmasi.
4. Keluaran JSON dipangkas kompak (`<= 20` item + `total_matched`) dan bacaan memakai TTL cache 30 detik.
"""

from __future__ import annotations

import json
import secrets
import threading
import time
from datetime import date, datetime, timedelta
from typing import Any, Callable, Dict, List, Optional, Tuple

from sqlalchemy import and_, case, func, or_
from sqlalchemy.orm import Session, joinedload

from config.timeutil import today_wib
from models import Pegawai, Pelatihan, Sertifikasi, SertifikatEksternal, User
from models.tdc_reservasi import Agenda, PortalUserAccess, Room
from services.audit_service import list_audit, record_audit
from services.auth_service import hash_password, validate_password_policy
from services.crypto_service import decrypt_secret, encrypt_secret
from services.rbac_middleware import invalidate_account_cache
from services.reservasi.bridge_service import (
    get_pegawai_autofill,
    list_jadwal_mingguan_with_room_status,
    sync_jadwal_mingguan_to_agenda,
)
from services.reservasi.email_service import (
    send_reservation_approved_notification,
    send_reservation_received_notification,
    send_reservation_rejected_notification,
)
from services.reservasi.realtime import broadcast_event
from services.reservasi.training_catalog_service import (
    get_website_knowledge_for_ai,
    search_training_catalog_for_ai,
)
from services.task_queue_backend import get_task_queue_backend

from controllers.reservasi.agenda_controller import (
    _extract_date,
    _is_agenda_owner,
    _validate_datetime_range,
    check_room_conflict,
)
from controllers.user_controller import _temp_password

MAX_ITEMS = 20
_READ_CACHE_TTL_SEC = 30.0
_CONFIRM_TTL_SEC = 300.0

_CACHE_LOCK = threading.Lock()
_READ_CACHE: Dict[str, Tuple[float, Dict[str, Any]]] = {}

_HITL_STATE_PREFIX = "hitl:"


def invalidate_copilot_cache() -> None:
    """Membersihkan cache bacaan Copilot setelah mutasi data."""
    with _CACHE_LOCK:
        _READ_CACHE.clear()


def _cache_get(key: str) -> Optional[Dict[str, Any]]:
    now = time.monotonic()
    with _CACHE_LOCK:
        entry = _READ_CACHE.get(key)
        if not entry:
            return None
        exp, payload = entry
        if now >= exp:
            _READ_CACHE.pop(key, None)
            return None
        return payload


def _cache_set(key: str, payload: Dict[str, Any], ttl: float = _READ_CACHE_TTL_SEC) -> Dict[str, Any]:
    now = time.monotonic()
    with _CACHE_LOCK:
        if len(_READ_CACHE) > 256:
            expired = [k for k, (e, _) in _READ_CACHE.items() if now >= e]
            for k in expired:
                _READ_CACHE.pop(k, None)
            if len(_READ_CACHE) > 256:
                _READ_CACHE.clear()
        _READ_CACHE[key] = (now + ttl, payload)
    return payload


def resolve_copilot_caps(user: Optional[Dict[str, Any]], client_key: str = "guest") -> Dict[str, Any]:
    """Menurunkan profil kapabilitas RBAC keras dari JWT tervalidasi backend."""
    if not user:
        return {
            "tier": "guest",
            "tier_label": "Publik / Tamu",
            "is_authenticated": False,
            "uid": 0,
            "nid": "",
            "fullname": "Tamu Publik",
            "owner_key": f"guest:{client_key}",
            "mon_role": "guest",
            "res_role": "guest",
            "is_super_admin": False,
            "can_user_admin": False,
            "can_view_audit": False,
            "can_access_dashboard": False,
            "can_mon_all": False,
            "can_mon_write": False,
            "can_res_all": False,
            "can_res_approve": False,
        }

    mon_role = str(user.get("monitoring_role") or user.get("role") or "viewer").strip().lower()
    res_role = str(user.get("reservasi_role") or "viewer").strip().lower()
    if "can_approve_reservasi" in user and user["can_approve_reservasi"] is not None:
        can_approve = bool(user["can_approve_reservasi"])
    else:
        can_approve = res_role in ("admin", "staff")
    can_manage_master = bool(user.get("can_manage_master")) or res_role == "admin"
    is_admin = bool(user.get("is_admin")) or mon_role == "admin" or res_role == "admin"
    can_dash = bool(user.get("can_access_dashboard")) or res_role in ("admin", "staff", "manajemen") or can_approve

    if is_admin:
        tier = "admin"
        tier_label = "Admin TDC"
    elif mon_role == "staff" or res_role == "staff" or can_approve:
        tier = "staff"
        tier_label = "Staff Operator TDC"
    elif mon_role == "manajemen" or res_role == "manajemen":
        tier = "manajemen"
        tier_label = "Manajemen (Read-Only)"
    else:
        tier = "viewer"
        tier_label = "Pegawai (Self-Service)"

    uid = int(user.get("id_user") or user.get("user_id") or 0)
    nid = str(user.get("nid") or user.get("username") or "").strip().upper()
    return {
        "tier": tier,
        "tier_label": tier_label,
        "is_authenticated": True,
        "uid": uid,
        "nid": nid,
        "fullname": str(user.get("fullname") or user.get("nama_lengkap") or nid or "Pengguna"),
        "owner_key": f"user:{uid or nid}",
        "mon_role": mon_role,
        "res_role": res_role,
        "is_super_admin": mon_role == "admin",
        "can_user_admin": mon_role == "admin",
        "can_view_audit": mon_role == "admin",
        "can_access_dashboard": can_dash,
        "can_mon_all": mon_role in ("admin", "staff", "manajemen"),
        "can_mon_write": mon_role in ("admin", "staff"),
        "can_res_all": res_role in ("admin", "staff", "manajemen") or can_approve,
        "can_res_approve": can_approve,
    }


def _create_pending_action(
    caps: Dict[str, Any],
    action_type: str,
    title: str,
    summary_lines: List[str],
    payload: Dict[str, Any],
    risk_level: str = "medium",
    warnings: Optional[List[str]] = None,
) -> Dict[str, Any]:
    now_wall = time.time()
    action_id = "act_" + secrets.token_urlsafe(12)
    clean_warnings = [str(w).strip() for w in (warnings or []) if str(w).strip()][:6]
    record = {
        "action_id": action_id,
        "owner_key": caps["owner_key"],
        "tier": caps["tier"],
        "action_type": action_type,
        "title": title,
        "summary_lines": summary_lines[:8],
        "payload": payload,
        "risk_level": risk_level,
        "warnings": clean_warnings,
        "created_at": now_wall,
        "wall_expires_at": now_wall + _CONFIRM_TTL_SEC,
    }
    from services.state_backend import get_state_backend

    get_state_backend().set_json(
        f"{_HITL_STATE_PREFIX}{action_id}",
        record,
        ttl_seconds=int(_CONFIRM_TTL_SEC),
    )
    out = {
        "action_id": action_id,
        "action_type": action_type,
        "title": title,
        "summary_lines": record["summary_lines"],
        "risk_level": risk_level,
        "expires_in_seconds": int(_CONFIRM_TTL_SEC),
    }
    if clean_warnings:
        out["warnings"] = clean_warnings
    return out


def _resolve_room(db: Session, room_id_or_name: Any) -> Optional[Room]:
    raw = str(room_id_or_name or "").strip()
    if not raw:
        return None
    if raw.isdigit():
        rm = db.query(Room).filter(Room.room_id == int(raw)).first()
        if rm:
            return rm
    low = raw.lower()
    rooms = db.query(Room).all()
    for rm in rooms:
        if rm.room_nama and rm.room_nama.lower() == low:
            return rm
    for rm in rooms:
        if rm.room_nama and low in rm.room_nama.lower():
            return rm
    return None


def _status_agenda_label(val: Optional[int]) -> str:
    return {0: "Menunggu", 1: "Disetujui", 2: "Ditolak", 3: "Dibatalkan"}.get(int(val or 0), "Menunggu")


# Tool AI (Publik): mengembalikan daftar ruangan TDC, jam operasional, dan alur reservasi
def _tool_get_facility_and_rules(db: Session, _caps: Dict[str, Any], _user: Any, args: Dict[str, Any]) -> Dict[str, Any]:
    cache_key = "facility_rules"
    cached = _cache_get(cache_key)
    if cached is not None:
        return cached
    rooms = db.query(Room).order_by(Room.room_id.asc()).all()
    room_rows = [
        {"room_id": r.room_id, "nama": r.room_nama, "kapasitas": r.room_kapasitas or "-"}
        for r in rooms[:MAX_ITEMS]
    ]
    data = {
        "total_rooms": len(rooms),
        "rooms": room_rows,
        "jam_operasional": "08:00 - 17:00 WIB (Senin-Jumat, interval slot 30 menit)",
        "alur_reservasi": [
            "1. Periksa slot kosong ruangan dan tanggal target.",
            "2. Ajukan reservasi ruangan (mengisi kegiatan, ruangan, tanggal, jam, & email pemohon).",
            "3. Status awal Menunggu Persetujuan (Pending) diverifikasi Staff/Admin TDC, notifikasi email terkirim.",
            "4. Lacak status pengajuan via kode REV-YYYYMMDD-XXXX atau NID.",
        ],
    }
    return _cache_set(cache_key, data, ttl=60.0)


# Tool AI (Publik): mencari katalog resmi program pelatihan TDC dari database
def _tool_search_tdc_training_catalog(db: Session, _caps: Dict[str, Any], _user: Any, args: Dict[str, Any]) -> Dict[str, Any]:
    q_val = str(args.get("query") or "").strip()
    cat_val = str(args.get("category") or "").strip()
    include_terms = bool(args.get("include_terms", True))
    cache_key = f"train_cat:{cat_val.lower()}:{q_val.lower()}:{1 if include_terms else 0}"
    cached = _cache_get(cache_key)
    if cached is not None:
        return cached
    data = search_training_catalog_for_ai(
        db,
        query=q_val,
        category=cat_val,
        include_terms=include_terms,
    )
    return _cache_set(cache_key, data, ttl=30.0)


# Tool AI (Publik): membaca informasi publik terkini langsung dari isi website Portal TDC
def _tool_get_tdc_website_info(db: Session, _caps: Dict[str, Any], _user: Any, args: Dict[str, Any]) -> Dict[str, Any]:
    section = str(args.get("section") or "all").strip().lower()
    q_val = str(args.get("query") or "").strip()
    cache_key = f"web_info:{section}:{q_val.lower()}"
    cached = _cache_get(cache_key)
    if cached is not None:
        return cached
    data = get_website_knowledge_for_ai(db, section=section, query=q_val)
    return _cache_set(cache_key, data, ttl=30.0)


# Tool AI (Publik): memeriksa ketersediaan slot dan bentrok ruangan pada tanggal target
def _tool_find_free_slots(db: Session, _caps: Dict[str, Any], _user: Any, args: Dict[str, Any]) -> Dict[str, Any]:
    target_date = _extract_date(args.get("date")) or today_wib().isoformat()
    start_time = str(args.get("start_time") or "").strip()[:5]
    end_time = str(args.get("end_time") or "").strip()[:5]
    floor_q = str(args.get("floor") or "").strip().lower()
    min_cap = int(args.get("min_capacity") or 0) if str(args.get("min_capacity") or "").isdigit() else 0

    cache_key = f"free_slots:{target_date}:{start_time}:{end_time}:{floor_q}:{min_cap}"
    cached = _cache_get(cache_key)
    if cached is not None:
        return cached

    rooms = db.query(Room).order_by(Room.room_id.asc()).all()
    agendas = (
        db.query(Agenda)
        .filter(Agenda.jenis_agenda.in_([0, 1]), Agenda.tgl_agenda <= target_date)
        .all()
    )
    active_agendas: List[Agenda] = []
    for ag in agendas:
        ag_end = str(ag.tgl_selesai or ag.tgl_agenda or "")[:10]
        if ag_end >= target_date:
            active_agendas.append(ag)

    items: List[Dict[str, Any]] = []
    for r in rooms:
        name = r.room_nama or ""
        if floor_q and floor_q not in name.lower():
            continue
        cap_digits = "".join(ch for ch in str(r.room_kapasitas or "") if ch.isdigit())
        cap_num = int(cap_digits) if cap_digits else 0
        if min_cap and cap_num and cap_num < min_cap:
            continue

        room_agendas = [a for a in active_agendas if str(a.agenda_tempat) in (str(r.room_id), name)]
        if start_time and end_time:
            conflicts = [
                f"{a.waktu or '08:00'}-{a.waktu_selesai or '17:00'} ({_status_agenda_label(a.jenis_agenda)})"
                for a in room_agendas
                if start_time < (a.waktu_selesai or "17:00")[:5] and end_time > (a.waktu or "08:00")[:5]
            ]
            items.append({
                "room_id": r.room_id,
                "nama": name,
                "kapasitas": r.room_kapasitas or "-",
                "tersedia": len(conflicts) == 0,
                "bentrok": conflicts[:3],
            })
        else:
            busy_windows = [
                f"{(a.waktu or '08:00')[:5]}-{(a.waktu_selesai or '17:00')[:5]} ({_status_agenda_label(a.jenis_agenda)})"
                for a in room_agendas[:4]
            ]
            items.append({
                "room_id": r.room_id,
                "nama": name,
                "kapasitas": r.room_kapasitas or "-",
                "jumlah_agenda": len(room_agendas),
                "jadwal_terpakai": busy_windows,
            })

    if start_time and end_time:
        items.sort(key=lambda x: (not x["tersedia"], x["room_id"]))
    res = {
        "date": target_date,
        "window": f"{start_time}-{end_time}" if (start_time and end_time) else "seharian",
        "total_matched": len(items),
        "rooms": items[:MAX_ITEMS],
    }
    return _cache_set(cache_key, res, ttl=25.0)


# Tool AI (Publik/Login): melacak status pengajuan reservasi berdasarkan kode REV atau NID
def _tool_track_reservation(db: Session, caps: Dict[str, Any], _user: Any, args: Dict[str, Any]) -> Dict[str, Any]:
    q = str(args.get("query") or "").strip()
    if len(q) < 3:
        return {"error": "Masukkan minimal 3 karakter kode reservasi (REV-...) atau NID untuk pelacakan."}
    rooms_map = {str(r.room_id): r.room_nama for r in db.query(Room).all()}
    rows = (
        db.query(Agenda)
        .filter(
            or_(
                Agenda.agenda_kode.ilike(f"%{q}%"),
                Agenda.agenda_pic_nid.ilike(f"%{q}%"),
            )
        )
        .order_by(Agenda.agenda_id.desc())
        .limit(MAX_ITEMS)
        .all()
    )
    items = []
    for a in rows:
        item: Dict[str, Any] = {
            "agenda_id": a.agenda_id,
            "kode": a.agenda_kode or f"ID-{a.agenda_id}",
            "kegiatan": a.agenda_nama,
            "ruangan": rooms_map.get(str(a.agenda_tempat), a.agenda_tempat),
            "tgl_mulai": str(a.tgl_agenda),
            "tgl_selesai": str(a.tgl_selesai or a.tgl_agenda),
            "waktu": f"{a.waktu or '08:00'} - {a.waktu_selesai or '17:00'}",
            "status": _status_agenda_label(a.jenis_agenda),
        }
        if caps["is_authenticated"]:
            item["pic_nama"] = a.agenda_pic_nama or "-"
            item["pic_nid"] = a.agenda_pic_nid or "-"
        items.append(item)
    return {"query": q, "total_matched": len(items), "items": items}


# Tool AI (Semua Peran): menghasilkan aksi navigasi UI aman sesuai izin peran pengguna
def _tool_generate_ui_navigation(db: Session, caps: Dict[str, Any], _user: Any, args: Dict[str, Any]) -> Dict[str, Any]:
    portal = str(args.get("target_portal") or "reservasi").strip().lower()
    view = str(args.get("view") or "").strip()
    search_q = str(args.get("search_query") or "").strip()
    date_q = str(args.get("date") or "").strip()
    status_q = str(args.get("filter_status") or "").strip()

    if portal == "dashboard" and not caps["can_access_dashboard"]:
        return {
            "allowed": False,
            "message": "Akses Control Room Console (/dashboard) memerlukan peran Operator, Manajemen, atau Admin TDC.",
        }
    if portal == "monitoring" and not caps["is_authenticated"]:
        return {
            "allowed": True,
            "ui_action": {
                "type": "navigate",
                "portal": "monitoring",
                "url": "/monitoring",
                "label": "Buka Portal Monitoring Sertifikat (Perlu Login SSO)",
            },
            "note": "Pengguna tamu diarahkan ke halaman login Portal Monitoring.",
        }
    if portal == "monitoring" and view in ("user", "backupDb", "zonaUji") and not caps["is_super_admin"]:
        view = "dataPribadi"
    if portal == "monitoring" and view in ("dashboard", "dashboardManajemen", "pegawai", "email", "import", "kode") and not caps["can_mon_all"]:
        view = "dataPribadi"

    from urllib.parse import urlencode

    norm_view = view.lower() if portal == "reservasi" else view
    params: Dict[str, str] = {}
    if portal == "reservasi" and norm_view == "book":
        params["open_add"] = "1"
    elif portal == "reservasi" and norm_view == "track":
        params["open_track"] = "1"
    elif portal == "reservasi" and norm_view in ("training_catalog", "katalog_pelatihan"):
        norm_view = "training_catalog"
        params["open_catalog"] = "1"
    elif view:
        params["view"] = view
    if search_q:
        params["search"] = search_q
    if date_q:
        params["date"] = date_q
    if status_q:
        params["status"] = status_q

    base_map = {"reservasi": "/", "dashboard": "/dashboard", "monitoring": "/monitoring"}
    base_path = base_map.get(portal, "/")
    qs = f"?{urlencode(params)}" if params else ""
    res_labels = {
        "book": "Buka Form Ajukan Reservasi",
        "track": "Lacak Status Pengajuan",
        "training_catalog": "Buka Dokumen Katalog Pelatihan TDC",
        "matrix": "Buka Matriks Slot Harian",
        "calendar": "Buka Kalender Agenda",
        "services": "Buka Katalog Ruangan",
        "about": "Buka Profil & Fasilitas TDC",
        "contact": "Buka Halaman Kontak Kami",
    }
    dash_labels = {
        "approvals": "Buka Antrean Persetujuan Admin",
        "agenda": "Buka Kelola Agenda & Histori",
        "bridge": "Buka Jadwal Bridge",
        "settings": "Buka Pengaturan Sistem & AI",
    }
    if portal == "reservasi" and norm_view in res_labels:
        lbl = res_labels[norm_view]
    elif portal == "dashboard" and view in dash_labels:
        lbl = dash_labels[view]
    else:
        label_map = {
            "reservasi": f"Buka Portal Manajemen TDC ({view or 'utama'})",
            "dashboard": f"Buka Control Room ({view or 'overview'})",
            "monitoring": f"Buka Monitoring Sertifikat ({view or 'utama'})",
        }
        lbl = label_map.get(portal, "Buka Halaman")
    action = {
        "type": "navigate",
        "portal": portal,
        "view": norm_view if portal == "reservasi" else view,
        "params": params,
        "url": f"{base_path}{qs}",
        "label": lbl,
    }
    return {"allowed": True, "ui_action": action}


# Tool AI (Publik/Login): menyiapkan kartu konfirmasi HitL pengajuan reservasi ruangan baru
def _tool_create_reservation_preview(
    db: Session, caps: Dict[str, Any], current_user: Optional[Dict[str, Any]], args: Dict[str, Any]
) -> Dict[str, Any]:
    room = _resolve_room(db, args.get("room_id_or_name"))
    if not room:
        return {"error": "Ruangan tidak ditemukan. Cek daftar ruangan terlebih dahulu menggunakan find_free_slots."}
    nama_kegiatan = str(args.get("agenda_nama") or "").strip()
    if len(nama_kegiatan) < 3:
        return {"error": "Nama kegiatan/reservasi minimal 3 karakter."}

    tgl_awal = _extract_date(args.get("tgl_agenda")) or today_wib().isoformat()
    tgl_akhir = _extract_date(args.get("tgl_selesai")) or tgl_awal
    w_start = str(args.get("waktu") or "08:00").strip()[:5]
    w_end = str(args.get("waktu_selesai") or "17:00").strip()[:5]
    try:
        _validate_datetime_range(tgl_awal, tgl_akhir, w_start, w_end)
    except Exception as exc:
        return {"error": str(getattr(exc, "detail", exc))}

    conflict = check_room_conflict(
        db=db, room_id=str(room.room_id), tgl_start=tgl_awal, tgl_end=tgl_akhir, waktu_start=w_start, waktu_end=w_end
    )
    if conflict:
        return {
            "error": (
                f"Jadwal bentrok di {room.room_nama} dengan '{conflict.agenda_nama}' "
                f"({conflict.waktu}-{conflict.waktu_selesai}, {_status_agenda_label(conflict.jenis_agenda)})."
            )
        }

    raw_kat = str(args.get("kategori_pemohon") or "").strip().upper()
    kategori_pemohon = "EKSTERNAL" if raw_kat == "EKSTERNAL" else "INTERNAL"
    pic_instansi = str(args.get("agenda_pic_instansi") or "").strip()[:150]
    if kategori_pemohon == "EKSTERNAL" and not pic_instansi:
        return {"error": "Asal instansi / perusahaan (agenda_pic_instansi) wajib diisi untuk pemohon kategori EKSTERNAL."}

    raw_peserta = args.get("jumlah_peserta")
    jumlah_peserta: Optional[int] = None
    if raw_peserta is not None and str(raw_peserta).strip() != "":
        try:
            parsed_peserta = int(str(raw_peserta).strip())
            if parsed_peserta > 0:
                jumlah_peserta = parsed_peserta
        except (ValueError, TypeError):
            jumlah_peserta = None

    warnings: List[str] = []
    if jumlah_peserta is not None and room.room_kapasitas is not None:
        cap_digits = "".join(ch for ch in str(room.room_kapasitas) if ch.isdigit())
        cap_num = int(cap_digits) if cap_digits else 0
        if cap_num > 0 and jumlah_peserta > cap_num:
            warnings.append(
                f"Perkiraan {jumlah_peserta} peserta melebihi kapasitas {room.room_nama} ({cap_num} orang)."
            )

    autofill = get_pegawai_autofill(db, current_user) if current_user else {}
    pic_nama = str(args.get("agenda_pic_nama") or autofill.get("nama_lengkap") or "").strip()
    raw_email = str(args.get("agenda_pic_email") or "").strip()
    autofill_email = str(autofill.get("email_korporat") or "").strip()
    pic_email = raw_email if "@" in raw_email else (autofill_email if "@" in autofill_email else raw_email)
    if kategori_pemohon == "EKSTERNAL":
        pic_nid = str(args.get("agenda_pic_nid") or "").strip()
    else:
        pic_nid = str(args.get("agenda_pic_nid") or autofill.get("nid") or "").strip()
    if pic_nid.upper() == "ADMIN" and not args.get("agenda_pic_nid"):
        pic_nid = "ADMIN"
    if not pic_email or "@" not in pic_email:
        return {"error": "Alamat email pemohon yang valid wajib diisi untuk notifikasi status reservasi."}
    if not pic_nama:
        pic_nama = pic_email.split("@")[0]

    detail_text = str(args.get("agenda_detail") or "").strip()
    if jumlah_peserta is not None and "peserta" not in detail_text.lower():
        detail_text = f"{detail_text} | Estimasi peserta: {jumlah_peserta} orang".lstrip(" |")

    payload = {
        "room_id": room.room_id,
        "room_nama": room.room_nama,
        "agenda_nama": nama_kegiatan,
        "agenda_detail": detail_text,
        "tgl_agenda": tgl_awal,
        "tgl_selesai": tgl_akhir,
        "waktu": w_start,
        "waktu_selesai": w_end,
        "agenda_pic_nama": pic_nama,
        "agenda_pic_email": pic_email,
        "agenda_pic_nid": pic_nid,
        "agenda_pic_kontak": str(args.get("agenda_pic_kontak") or "").strip(),
        "kategori_pemohon": kategori_pemohon,
        "agenda_pic_instansi": pic_instansi,
    }
    status_note = (
        "Status awal: Disetujui Otomatis (Operator/Admin TDC)"
        if caps.get("can_res_approve")
        else "Status awal: Menunggu Persetujuan Admin/Staff TDC (Antrean Pending)"
    )
    kat_label = f"EKSTERNAL ({pic_instansi})" if kategori_pemohon == "EKSTERNAL" else "INTERNAL (PLN Group)"
    summary_lines = [
        f"Kegiatan: {nama_kegiatan}",
        f"Ruangan: {room.room_nama} ({tgl_awal} s.d. {tgl_akhir}, {w_start}–{w_end} WIB)",
        f"Pemohon: {pic_nama} ({pic_email})",
        f"Kategori Pemohon: {kat_label}",
    ]
    if jumlah_peserta is not None:
        summary_lines.append(f"Peserta: {jumlah_peserta} orang")
    summary_lines.append(status_note)
    action = _create_pending_action(
        caps=caps,
        action_type="create_reservation",
        title=f"Ajukan Reservasi: {room.room_nama}",
        summary_lines=summary_lines,
        payload=payload,
        risk_level="medium",
        warnings=warnings or None,
    )
    return {"status": "awaiting_confirmation", "pending_action": action}


# Tool AI (Self-Service): mengambil daftar pengajuan reservasi milik akun atau NID pengguna
def _tool_get_my_reservations(db: Session, caps: Dict[str, Any], _user: Any, _args: Dict[str, Any]) -> Dict[str, Any]:
    uid = caps["uid"]
    nid = caps["nid"]
    rooms_map = {str(r.room_id): r.room_nama for r in db.query(Room).all()}
    cond = [Agenda.user_id == uid] if uid else []
    if nid:
        cond.append(Agenda.agenda_pic_nid == nid.strip().upper())
    if not cond:
        return {"total_matched": 0, "items": []}
    q = db.query(Agenda).filter(or_(*cond)).order_by(Agenda.agenda_id.desc())
    total = q.count()
    rows = q.limit(15).all()
    return {
        "total_matched": total,
        "items": [
            {
                "agenda_id": a.agenda_id,
                "kode": a.agenda_kode,
                "kegiatan": a.agenda_nama,
                "ruangan": rooms_map.get(str(a.agenda_tempat), a.agenda_tempat),
                "tanggal": f"{a.tgl_agenda}" + (f" s/d {a.tgl_selesai}" if a.tgl_selesai and a.tgl_selesai != a.tgl_agenda else ""),
                "waktu": f"{a.waktu}-{a.waktu_selesai}",
                "status": _status_agenda_label(a.jenis_agenda),
            }
            for a in rows
        ],
    }


# Tool AI (Self-Service): merangkum sertifikasi dan pelatihan aktif milik pegawai yang login
def _tool_get_my_certificates_summary(db: Session, caps: Dict[str, Any], _user: Any, _args: Dict[str, Any]) -> Dict[str, Any]:
    nid = caps["nid"]
    peg = db.query(Pegawai).filter(Pegawai.nid == nid.strip().upper()).first() if nid else None
    if not peg:
        return {"nid": nid, "message": "Data kepegawaian tidak ditemukan untuk NID akun Anda.", "sertifikasi": [], "pelatihan": []}
    serts = (
        db.query(Sertifikasi)
        .filter(Sertifikasi.id_pegawai == peg.id_pegawai)
        .order_by(Sertifikasi.tgl_expired.asc())
        .all()
    )
    lats = (
        db.query(Pelatihan)
        .filter(Pelatihan.id_pegawai == peg.id_pegawai)
        .order_by(Pelatihan.tahun_pelaksanaan.desc())
        .all()
    )
    return {
        "pegawai": {"nid": peg.nid, "nama": peg.nama_lengkap, "unit_kerja": peg.unit_kerja},
        "total_sertifikasi": len(serts),
        "sertifikasi": [
            {
                "judul": s.judul_sertifikasi,
                "nomor": s.nomor_sertifikat,
                "status": "ALWAYS_ACTIVE" if s.is_permanent() else s.status_masa_berlaku,
                "tgl_expired": None if s.is_permanent() else (s.tgl_expired.isoformat() if s.tgl_expired else None),
                "sisa_hari": s.hitung_sisa_hari(),
            }
            for s in serts[:MAX_ITEMS]
        ],
        "total_pelatihan": len(lats),
        "pelatihan": [
            {"judul": l.judul_pelatihan, "tahun": l.tahun_pelaksanaan, "penyelenggara": l.penyelenggara or "-"}
            for l in lats[:15]
        ],
    }


# Tool AI (Self-Service): menyiapkan konfirmasi HitL pembatalan reservasi Pending milik sendiri
def _tool_cancel_own_booking_preview(db: Session, caps: Dict[str, Any], current_user: Any, args: Dict[str, Any]) -> Dict[str, Any]:
    ident = str(args.get("agenda_id_or_kode") or "").strip()
    if not ident:
        return {"error": "Sebutkan ID atau kode reservasi (REV-...) yang ingin dibatalkan."}
    ag = None
    if ident.isdigit():
        ag = db.query(Agenda).filter(Agenda.agenda_id == int(ident)).first()
    if not ag:
        ag = db.query(Agenda).filter(Agenda.agenda_kode == ident.strip().upper()).first()
    if not ag:
        return {"error": f"Reservasi '{ident}' tidak ditemukan."}

    if not caps["can_res_approve"]:
        if not _is_agenda_owner(ag, current_user):
            return {"error": "Anda tidak diizinkan membatalkan reservasi milik pengguna lain."}
        if ag.jenis_agenda != 0:
            return {"error": "Hanya reservasi berstatus Menunggu Persetujuan (Pending) yang dapat dibatalkan sendiri."}

    action = _create_pending_action(
        caps=caps,
        action_type="cancel_own_booking",
        title=f"Batalkan Reservasi {ag.agenda_kode or ag.agenda_id}",
        summary_lines=[
            f"Kegiatan: {ag.agenda_nama}",
            f"Tanggal: {ag.tgl_agenda} ({ag.waktu}-{ag.waktu_selesai})",
            f"Status saat ini: {_status_agenda_label(ag.jenis_agenda)}",
        ],
        payload={"agenda_id": ag.agenda_id, "agenda_kode": ag.agenda_kode, "agenda_nama": ag.agenda_nama},
        risk_level="high",
    )
    return {"status": "awaiting_confirmation", "pending_action": action}


# Tool AI (Operator/Manajemen): mencari agenda dan histori reservasi lintas ruangan dengan filter
def _tool_search_agendas(db: Session, caps: Dict[str, Any], _user: Any, args: Dict[str, Any]) -> Dict[str, Any]:
    status_arg = str(args.get("status") or "").strip().lower()
    date_from = _extract_date(args.get("date_from")) or ""
    date_to = _extract_date(args.get("date_to")) or ""
    room_q = str(args.get("room_query") or "").strip().lower()
    q_str = str(args.get("search_query") or "").strip()

    cache_key = f"agendas:{status_arg}:{date_from}:{date_to}:{room_q}:{q_str}"
    cached = _cache_get(cache_key)
    if cached is not None:
        return cached

    rooms_map = {str(r.room_id): r.room_nama for r in db.query(Room).all()}
    qry = db.query(Agenda)
    status_map = {"pending": 0, "menunggu": 0, "0": 0, "approved": 1, "disetujui": 1, "1": 1, "rejected": 2, "ditolak": 2, "2": 2}
    if status_arg in status_map:
        qry = qry.filter(Agenda.jenis_agenda == status_map[status_arg])
    if date_from:
        qry = qry.filter(func.coalesce(Agenda.tgl_selesai, Agenda.tgl_agenda) >= date_from)
    if date_to:
        qry = qry.filter(Agenda.tgl_agenda <= date_to)
    if q_str:
        like = f"%{q_str}%"
        qry = qry.filter(
            or_(
                Agenda.agenda_nama.ilike(like),
                Agenda.agenda_kode.ilike(like),
                Agenda.agenda_pic_nama.ilike(like),
                Agenda.agenda_pic_nid.ilike(like),
            )
        )
    if room_q:
        matching_ids = [str(r.room_id) for r in db.query(Room).all() if r.room_nama and room_q in r.room_nama.lower()]
        if room_q.isdigit():
            matching_ids.append(room_q)
        if matching_ids:
            qry = qry.filter(Agenda.agenda_tempat.in_(matching_ids))
        else:
            qry = qry.filter(Agenda.agenda_tempat.ilike(f"%{room_q}%"))

    total = qry.count()
    rows = qry.order_by(Agenda.tgl_agenda.desc(), Agenda.agenda_id.desc()).limit(MAX_ITEMS).all()
    res = {
        "total_matched": total,
        "items": [
            {
                "agenda_id": a.agenda_id,
                "kode": a.agenda_kode,
                "kegiatan": a.agenda_nama,
                "ruangan": rooms_map.get(str(a.agenda_tempat), a.agenda_tempat),
                "tgl_agenda": str(a.tgl_agenda),
                "waktu": f"{a.waktu}-{a.waktu_selesai}",
                "pic": a.agenda_pic_nama or "-",
                "status": _status_agenda_label(a.jenis_agenda),
            }
            for a in rows
        ],
    }
    return _cache_set(cache_key, res, ttl=20.0)


# Tool AI (Operator/Manajemen): memfilter rekap kepatuhan sertifikasi pegawai per unit atau status
def _tool_search_monitoring_overview(db: Session, _caps: Dict[str, Any], _user: Any, args: Dict[str, Any]) -> Dict[str, Any]:
    unit_q = str(args.get("unit_kerja") or "").strip()
    status_q = str(args.get("status") or "").strip().upper()
    q_str = str(args.get("search_query") or "").strip()

    cache_key = f"mon_over:{unit_q}:{status_q}:{q_str}"
    cached = _cache_get(cache_key)
    if cached is not None:
        return cached

    qry = (
        db.query(Sertifikasi)
        .join(Pegawai, Sertifikasi.id_pegawai == Pegawai.id_pegawai)
        .options(joinedload(Sertifikasi.pegawai))
        .filter(Pegawai.deleted_at.is_(None), Sertifikasi.deleted_at.is_(None))
    )
    if unit_q:
        qry = qry.filter(Pegawai.unit_kerja.ilike(f"%{unit_q}%"))
    if q_str:
        like = f"%{q_str}%"
        qry = qry.filter(
            or_(
                Pegawai.nama_lengkap.ilike(like),
                Pegawai.nid.ilike(like),
                Sertifikasi.judul_sertifikasi.ilike(like),
                Sertifikasi.nomor_sertifikat.ilike(like),
                Sertifikasi.resource_code.ilike(like),
            )
        )
    all_rows = qry.all()
    filtered = []
    counts = {"AKTIF": 0, "WARNING": 0, "EXPIRED": 0, "ALWAYS_ACTIVE": 0}
    for s in all_rows:
        st = "ALWAYS_ACTIVE" if s.is_permanent() else (s.status_masa_berlaku or "AKTIF")
        counts[st] = counts.get(st, 0) + 1
        if not status_q or st == status_q:
            filtered.append((s, st))

    filtered.sort(key=lambda pair: (999999 if pair[0].hitung_sisa_hari() is None else pair[0].hitung_sisa_hari()))
    res = {
        "counts": counts,
        "total_matched": len(filtered),
        "items": [
            {
                "nid": s.pegawai.nid if s.pegawai else None,
                "nama": s.pegawai.nama_lengkap if s.pegawai else None,
                "unit_kerja": s.pegawai.unit_kerja if s.pegawai else None,
                "judul": s.judul_sertifikasi,
                "status": st,
                "sisa_hari": s.hitung_sisa_hari(),
                "resource_code": s.resource_code,
            }
            for s, st in filtered[:MAX_ITEMS]
        ],
    }
    return _cache_set(cache_key, res, ttl=30.0)


# Tool AI (Operator/Manajemen): mengambil rincian sertifikasi dan pelatihan milik pegawai target
def _tool_get_employee_certificates(db: Session, _caps: Dict[str, Any], _user: Any, args: Dict[str, Any]) -> Dict[str, Any]:
    q = str(args.get("nid_or_name") or "").strip()
    if len(q) < 2:
        return {"error": "Masukkan NID atau nama pegawai minimal 2 karakter."}
    pegs = (
        db.query(Pegawai)
        .filter(Pegawai.deleted_at.is_(None), or_(Pegawai.nid.ilike(f"%{q}%"), Pegawai.nama_lengkap.ilike(f"%{q}%")))
        .limit(5)
        .all()
    )
    if not pegs:
        return {"total_matched": 0, "employees": []}

    peg_ids = [p.id_pegawai for p in pegs]
    sert_rows = (
        db.query(Sertifikasi)
        .filter(Sertifikasi.id_pegawai.in_(peg_ids), Sertifikasi.deleted_at.is_(None))
        .order_by(Sertifikasi.tgl_expired.asc())
        .all()
    )
    lat_rows = (
        db.query(Pelatihan)
        .filter(Pelatihan.id_pegawai.in_(peg_ids), Pelatihan.deleted_at.is_(None))
        .order_by(Pelatihan.tahun_pelaksanaan.desc())
        .all()
    )
    sert_map: Dict[int, List[Sertifikasi]] = {}
    for s in sert_rows:
        bucket = sert_map.setdefault(int(s.id_pegawai), [])
        if len(bucket) < 10:
            bucket.append(s)
    lat_map: Dict[int, List[Pelatihan]] = {}
    for l in lat_rows:
        bucket = lat_map.setdefault(int(l.id_pegawai), [])
        if len(bucket) < 5:
            bucket.append(l)

    out = []
    for peg in pegs:
        serts = sert_map.get(int(peg.id_pegawai), [])
        lats = lat_map.get(int(peg.id_pegawai), [])
        out.append({
            "nid": peg.nid,
            "nama": peg.nama_lengkap,
            "unit_kerja": peg.unit_kerja,
            "email": peg.email_korporat,
            "sertifikasi": [
                {
                    "judul": s.judul_sertifikasi,
                    "nomor": s.nomor_sertifikat,
                    "status": "ALWAYS_ACTIVE" if s.is_permanent() else s.status_masa_berlaku,
                    "sisa_hari": s.hitung_sisa_hari(),
                }
                for s in serts
            ],
            "pelatihan_terbaru": [{"judul": l.judul_pelatihan, "tahun": l.tahun_pelaksanaan} for l in lats],
        })
    return {"total_matched": len(out), "employees": out}


# Tool AI (Operator/Manajemen): mencari data sertifikat pelatihan eksternal beserta URL verifikasi
def _tool_search_external_certificates(db: Session, _caps: Dict[str, Any], _user: Any, args: Dict[str, Any]) -> Dict[str, Any]:
    q = str(args.get("search_query") or "").strip()
    inst = str(args.get("instansi") or "").strip()
    status_q = str(args.get("status") or "").strip().upper()
    qry = db.query(SertifikatEksternal).filter(SertifikatEksternal.deleted_at.is_(None))
    if q:
        like = f"%{q}%"
        qry = qry.filter(
            or_(
                SertifikatEksternal.nama_peserta.ilike(like),
                SertifikatEksternal.nomor_sertifikat.ilike(like),
                SertifikatEksternal.judul_pelatihan.ilike(like),
                SertifikatEksternal.instansi.ilike(like),
            )
        )
    if inst:
        qry = qry.filter(SertifikatEksternal.instansi.ilike(f"%{inst}%"))
    if status_q:
        qry = qry.filter(SertifikatEksternal.status_masa_berlaku == status_q)
    total = qry.count()
    rows = qry.order_by(SertifikatEksternal.id_sertifikat_eksternal.desc()).limit(MAX_ITEMS).all()
    return {
        "total_matched": total,
        "items": [
            {
                "id": e.id_sertifikat_eksternal,
                "nomor": e.nomor_sertifikat,
                "peserta": e.nama_peserta,
                "instansi": e.instansi,
                "judul": e.judul_pelatihan,
                "status": "DICABUT" if e.is_revoked else e.status_masa_berlaku,
                "verify_url": f"/verify/cert/{e.qr_token}" if e.qr_token else None,
            }
            for e in rows
        ],
    }


# Tool AI (Operator/Manajemen): mengambil jadwal pelatihan mingguan beserta status alokasi ruangannya
def _tool_get_weekly_training_schedule(db: Session, _caps: Dict[str, Any], _user: Any, _args: Dict[str, Any]) -> Dict[str, Any]:
    cache_key = "weekly_schedule"
    cached = _cache_get(cache_key)
    if cached is not None:
        return cached
    items = list_jadwal_mingguan_with_room_status(db)
    res = {
        "total_matched": len(items),
        "items": [
            {
                "id_jadwal": x["id_jadwal"],
                "periode": x["periode_minggu"],
                "judul": x["judul_pelatihan"],
                "tanggal": x["tanggal_pelaksanaan"],
                "tgl_mulai": x["tanggal_mulai"],
                "tgl_selesai": x["tanggal_selesai"],
                "pic_tdc": x["pic_tdc"],
                "status": x["status_jadwal"],
                "ruang_terhubung": x["linked_room_nama"] or "Belum dialokasikan",
                "agenda_kode": x["linked_agenda_kode"],
            }
            for x in items[:MAX_ITEMS]
        ],
    }
    return _cache_set(cache_key, res, ttl=30.0)


# Tool AI (Operator/Manajemen): menghitung ringkasan KPI kepatuhan sertifikasi dan antrean reservasi
def _tool_get_compliance_kpi(db: Session, _caps: Dict[str, Any], _user: Any, _args: Dict[str, Any]) -> Dict[str, Any]:
    cache_key = "compliance_kpi"
    cached = _cache_get(cache_key)
    if cached is not None:
        return cached

    today = today_wib()
    today_str = today.isoformat()
    total_peg = db.query(func.count(Pegawai.id_pegawai)).filter(Pegawai.deleted_at.is_(None)).scalar() or 0
    sert_agg = (
        db.query(
            func.count(Sertifikasi.id_sertifikasi),
            func.coalesce(func.sum(case((Sertifikasi.tgl_expired >= date(9999, 1, 1), 1), else_=0)), 0),
            func.coalesce(func.sum(case((Sertifikasi.tgl_expired < today, 1), else_=0)), 0),
            func.coalesce(
                func.sum(
                    case(
                        (
                            and_(
                                Sertifikasi.tgl_expired >= today,
                                Sertifikasi.tgl_expired <= today + timedelta(days=60),
                            ),
                            1,
                        ),
                        else_=0,
                    )
                ),
                0,
            ),
        )
        .join(Pegawai, Sertifikasi.id_pegawai == Pegawai.id_pegawai)
        .filter(Pegawai.deleted_at.is_(None), Sertifikasi.deleted_at.is_(None))
        .one()
    )
    total_sert = int(sert_agg[0] or 0)
    always_active_cnt = int(sert_agg[1] or 0)
    expired_cnt = int(sert_agg[2] or 0)
    warning_cnt = int(sert_agg[3] or 0)
    aktif_cnt = max(0, total_sert - always_active_cnt - expired_cnt - warning_cnt)
    s_counts = {
        "AKTIF": aktif_cnt,
        "WARNING": warning_cnt,
        "EXPIRED": expired_cnt,
        "ALWAYS_ACTIVE": always_active_cnt,
    }
    compliant = aktif_cnt + always_active_cnt + warning_cnt

    agenda_agg = db.query(
        func.coalesce(func.sum(case((Agenda.jenis_agenda == 0, 1), else_=0)), 0),
        func.coalesce(
            func.sum(
                case(
                    (
                        and_(
                            Agenda.jenis_agenda == 1,
                            Agenda.tgl_agenda <= today_str,
                            func.coalesce(Agenda.tgl_selesai, Agenda.tgl_agenda) >= today_str,
                        ),
                        1,
                    ),
                    else_=0,
                )
            ),
            0,
        ),
    ).one()

    res = {
        "tanggal_wib": today_str,
        "total_pegawai": int(total_peg),
        "total_sertifikasi": total_sert,
        "sertifikasi_breakdown": s_counts,
        "kepatuhan_aktif_pct": round((compliant / total_sert) * 100, 1) if total_sert else 100.0,
        "total_pelatihan": db.query(func.count(Pelatihan.id_pelatihan)).filter(Pelatihan.deleted_at.is_(None)).scalar() or 0,
        "total_sertifikat_eksternal": (
            db.query(func.count(SertifikatEksternal.id_sertifikat_eksternal))
            .filter(SertifikatEksternal.deleted_at.is_(None))
            .scalar()
            or 0
        ),
        "reservasi_menunggu": int(agenda_agg[0] or 0),
        "reservasi_disetujui_hari_ini": int(agenda_agg[1] or 0),
    }
    return _cache_set(cache_key, res, ttl=45.0)


# Tool AI (Approval): mendeteksi bentrok ruangan dan menyiapkan konfirmasi HitL persetujuan massal
def _tool_preview_batch_approval(db: Session, caps: Dict[str, Any], _user: Any, args: Dict[str, Any]) -> Dict[str, Any]:
    raw_ids = args.get("agenda_ids_or_kodes") or []
    check_only = bool(args.get("check_conflicts_only"))
    if not raw_ids:
        pending_rows = db.query(Agenda).filter(Agenda.jenis_agenda == 0).order_by(Agenda.tgl_agenda.asc()).limit(10).all()
    else:
        pending_rows = []
        for ident in raw_ids[:15]:
            s_ident = str(ident).strip()
            row = None
            if s_ident.isdigit():
                row = db.query(Agenda).filter(Agenda.agenda_id == int(s_ident)).first()
            if not row:
                row = db.query(Agenda).filter(Agenda.agenda_kode == s_ident.strip().upper()).first()
            if row:
                pending_rows.append(row)

    rooms_map = {str(r.room_id): r.room_nama for r in db.query(Room).all()}
    clean_ids: List[int] = []
    clean_labels: List[str] = []
    conflicts: List[Dict[str, Any]] = []
    for ag in pending_rows:
        if ag.jenis_agenda != 0:
            continue
        conf = check_room_conflict(
            db=db,
            room_id=str(ag.agenda_tempat),
            tgl_start=str(ag.tgl_agenda),
            tgl_end=str(ag.tgl_selesai or ag.tgl_agenda),
            waktu_start=ag.waktu or "08:00",
            waktu_end=ag.waktu_selesai or "17:00",
            exclude_id=ag.agenda_id,
            only_approved=True,
        )
        r_name = rooms_map.get(str(ag.agenda_tempat), ag.agenda_tempat)
        if conf:
            conflicts.append({
                "agenda_id": ag.agenda_id,
                "kode": ag.agenda_kode,
                "kegiatan": ag.agenda_nama,
                "bentrok_dengan": f"{conf.agenda_nama} ({conf.waktu}-{conf.waktu_selesai})",
            })
        else:
            clean_ids.append(ag.agenda_id)
            clean_labels.append(f"{ag.agenda_kode or ag.agenda_id}: {ag.agenda_nama} ({r_name}, {ag.tgl_agenda} {ag.waktu}-{ag.waktu_selesai})")

    if check_only or not clean_ids:
        return {
            "ready_to_approve": len(clean_ids),
            "ready_items": clean_labels[:10],
            "conflicts": conflicts[:10],
            "message": "Tidak ada reservasi Pending bebas bentrok untuk disetujui." if not clean_ids else "Pemeriksaan bentrok selesai.",
        }

    action = _create_pending_action(
        caps=caps,
        action_type="batch_approve_agendas",
        title=f"Setujui {len(clean_ids)} Reservasi Menunggu",
        summary_lines=clean_labels[:5] + ([f"Catatan: {len(conflicts)} kandidat dilewati karena bentrok."] if conflicts else []),
        payload={"agenda_ids": clean_ids},
        risk_level="medium",
    )
    return {"status": "awaiting_confirmation", "conflicts_skipped": conflicts, "pending_action": action}


# Tool AI (Approval): menyiapkan kartu konfirmasi HitL penolakan pengajuan reservasi ruangan
def _tool_reject_agenda_preview(db: Session, caps: Dict[str, Any], _user: Any, args: Dict[str, Any]) -> Dict[str, Any]:
    ident = str(args.get("agenda_id_or_kode") or "").strip()
    reason = str(args.get("reason") or "Slot tidak tersedia / perlu penyesuaian jadwal").strip()[:250]
    if not ident:
        return {"error": "Sebutkan ID atau kode reservasi yang akan ditolak."}
    ag = db.query(Agenda).filter(Agenda.agenda_id == int(ident)).first() if ident.isdigit() else None
    if not ag:
        ag = db.query(Agenda).filter(Agenda.agenda_kode == ident.strip().upper()).first()
    if not ag:
        return {"error": f"Reservasi '{ident}' tidak ditemukan."}

    action = _create_pending_action(
        caps=caps,
        action_type="reject_agenda",
        title=f"Tolak Reservasi {ag.agenda_kode or ag.agenda_id}",
        summary_lines=[
            f"Kegiatan: {ag.agenda_nama} ({ag.tgl_agenda} {ag.waktu}-{ag.waktu_selesai})",
            f"Pemohon: {ag.agenda_pic_nama or '-'}",
            f"Alasan Penolakan: {reason}",
        ],
        payload={"agenda_id": ag.agenda_id, "reason": reason},
        risk_level="high",
    )
    return {"status": "awaiting_confirmation", "pending_action": action}


# Tool AI (Approval): menyiapkan konfirmasi HitL alokasi ruangan dari jadwal pelatihan mingguan
def _tool_bridge_jadwal_sync_preview(db: Session, caps: Dict[str, Any], _user: Any, args: Dict[str, Any]) -> Dict[str, Any]:
    id_jadwal = int(args.get("id_jadwal") or 0)
    room = _resolve_room(db, args.get("room_id_or_name"))
    if not id_jadwal or not room:
        return {"error": "ID jadwal pelatihan dan nama/ID ruangan valid wajib diberikan."}
    waktu = str(args.get("waktu") or "08:00").strip()[:5]
    waktu_selesai = str(args.get("waktu_selesai") or "16:30").strip()[:5]
    tgl_a = _extract_date(args.get("tgl_agenda")) or None
    tgl_s = _extract_date(args.get("tgl_selesai")) or None

    action = _create_pending_action(
        caps=caps,
        action_type="bridge_jadwal_sync",
        title=f"Alokasikan Ruang {room.room_nama} ke Jadwal #{id_jadwal}",
        summary_lines=[
            f"Jadwal Pelatihan ID: #{id_jadwal}",
            f"Ruangan TDC Target: {room.room_nama} (ID {room.room_id})",
            f"Jam: {waktu} - {waktu_selesai} WIB",
        ],
        payload={
            "id_jadwal": id_jadwal,
            "room_id": room.room_id,
            "waktu": waktu,
            "waktu_selesai": waktu_selesai,
            "tgl_agenda": tgl_a,
            "tgl_selesai": tgl_s,
        },
        risk_level="medium",
    )
    return {"status": "awaiting_confirmation", "pending_action": action}


# Tool AI (Admin): menampilkan daftar akun pengguna Monitoring beserta role Manajemen TDC
def _tool_list_user_accounts_admin(db: Session, _caps: Dict[str, Any], _user: Any, args: Dict[str, Any]) -> Dict[str, Any]:
    q = str(args.get("search_query") or "").strip().lower()
    role_f = str(args.get("role") or "").strip().lower()
    users = (
        db.query(User)
        .options(joinedload(User.pegawai))
        .filter(User.deleted_at.is_(None))
        .order_by(User.id_user.asc())
        .all()
    )
    acc_map = {a.id_user: a for a in db.query(PortalUserAccess).all()}
    items: List[Dict[str, Any]] = []
    for u in users:
        peg = u.pegawai
        nama = peg.nama_lengkap if peg else ""
        acc = acc_map.get(u.id_user)
        res_role = acc.reservasi_role if acc else u.role
        if role_f and role_f not in (u.role.lower(), str(res_role).lower()):
            continue
        if q and q not in u.username_nid.lower() and q not in nama.lower():
            continue
        items.append({
            "id_user": u.id_user,
            "nid": u.username_nid,
            "nama": nama or "-",
            "monitoring_role": u.role,
            "reservasi_role": res_role,
            "is_active": bool(u.is_active),
        })
    return {"total_matched": len(items), "items": items[:MAX_ITEMS]}


# Tool AI (Admin): mengambil catatan log audit terbaru sesuai filter kata kunci atau aksi
def _tool_get_audit_logs_admin(db: Session, _caps: Dict[str, Any], _user: Any, args: Dict[str, Any]) -> Dict[str, Any]:
    q = str(args.get("search_query") or "").strip() or None
    aksi = str(args.get("aksi") or "").strip() or None
    res = list_audit(db=db, page=1, page_size=15, aksi=aksi, q=q)
    return {"total_matched": int(res.get("total") or 0), "items": list(res.get("data") or [])}


# Tool AI (Admin): menyiapkan konfirmasi HitL reset kata sandi akun pengguna terenkripsi
def _tool_reset_user_password_admin_preview(db: Session, caps: Dict[str, Any], _user: Any, args: Dict[str, Any]) -> Dict[str, Any]:
    nid = str(args.get("nid") or "").strip().upper()
    custom_pw = str(args.get("custom_password") or "").strip()
    if not nid:
        return {"error": "Sebutkan NID pengguna target untuk reset password."}
    if custom_pw:
        pwd_err = validate_password_policy(custom_pw)
        if pwd_err:
            return {"error": pwd_err}
    target = db.query(User).filter(User.username_nid == nid.strip().upper(), User.deleted_at.is_(None)).first()
    if not target:
        return {"error": f"Akun dengan NID '{nid}' tidak ditemukan."}

    nama = target.pegawai.nama_lengkap if target.pegawai else target.username_nid
    action = _create_pending_action(
        caps=caps,
        action_type="reset_user_password",
        title=f"Reset Password Akun {target.username_nid}",
        summary_lines=[
            f"Target: {nama} ({target.username_nid})",
            "Catatan Keamanan: Password lama bersifat hash satu-arah (tidak dapat dibaca).",
            "Mode: " + ("Password kustom baru dari Admin" if custom_pw else "Generate password sementara acak (tampil 1x)"),
        ],
        payload={
            "nid": target.username_nid,
            "has_custom_password": bool(custom_pw),
            "custom_password_enc": encrypt_secret(custom_pw) if custom_pw else "",
        },
        risk_level="high",
    )
    return {"status": "awaiting_confirmation", "pending_action": action}


# ==============================================================================
# REGISTRASI DEKLARATIF TOOL + GUARD RBAC
# ==============================================================================
TOOL_SPECS: Dict[str, Dict[str, Any]] = {
    "get_tdc_facility_and_rules": {
        "modes": ("chat", "agent"),
        "guard": lambda _c: True,
        "description": "Daftar ruangan TDC, kapasitas, jam operasional, dan prosedur singkat reservasi.",
        "parameters": {"type": "object", "properties": {}, "required": []},
        "handler": _tool_get_facility_and_rules,
    },
    "search_tdc_training_catalog": {
        "modes": ("chat", "agent"),
        "guard": lambda _c: True,
        "description": (
            "Cari & baca Katalog Resmi Pelatihan TDC dari database (41 program dalam 7 kategori: "
            "Simulator, Workshop, Control, Maintenance, Operation, Operation & Maintenance, Training Lainnya — "
            "lengkap dengan durasi, materi/silabus, ketentuan pelaksanaan, dan opsi custom training). "
            "Tersedia untuk Tamu dan seluruh peran."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Kata kunci pelatihan, materi, topik, atau ketentuan (kosongkan untuk ringkasan seluruh 7 kategori)"},
                "category": {"type": "string", "description": "Filter kategori opsional (Simulator, Workshop, Control, Maintenance, Operation, Operation & Maintenance, Training Lainnya)"},
                "include_terms": {"type": "boolean", "description": "Sertakan ketentuan pelaksanaan pelatihan & opsi custom training (default true)"},
            },
            "required": [],
        },
        "handler": _tool_search_tdc_training_catalog,
    },
    "get_tdc_website_info": {
        "modes": ("chat", "agent"),
        "guard": lambda _c: True,
        "description": (
            "Baca informasi terkini langsung dari isi website Portal TDC (Beranda/Profil TDC, indikator, "
            "klaster fasilitas Simulator/Workshop/Auditorium/VIOLA VR/Perpustakaan, kurikulum, mitra industri, "
            "kontak/alamat/WhatsApp, dan halaman CMS aktif). Tersedia untuk Tamu dan seluruh peran."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "section": {
                    "type": "string",
                    "enum": ["all", "beranda", "fasilitas", "kurikulum", "mitra", "kontak", "halaman"],
                    "description": "Bagian website yang ingin dibaca (default all)",
                },
                "query": {"type": "string", "description": "Kata kunci saring opsional"},
            },
            "required": [],
        },
        "handler": _tool_get_tdc_website_info,
    },
    "find_free_slots": {
        "modes": ("chat", "agent"),
        "guard": lambda _c: True,
        "description": "Cari ruangan TDC kosong pada tanggal (YYYY-MM-DD) & rentang jam opsional.",
        "parameters": {
            "type": "object",
            "properties": {
                "date": {"type": "string", "description": "Tanggal YYYY-MM-DD (default hari ini WIB)"},
                "start_time": {"type": "string", "description": "Jam mulai HH:MM (opsional)"},
                "end_time": {"type": "string", "description": "Jam selesai HH:MM (opsional)"},
                "floor": {"type": "string", "description": "Filter lantai/nama ruangan (opsional)"},
                "min_capacity": {"type": "integer", "description": "Minimal kapasitas peserta (opsional)"},
            },
            "required": ["date"],
        },
        "handler": _tool_find_free_slots,
    },
    "track_reservation": {
        "modes": ("chat", "agent"),
        "guard": lambda _c: True,
        "description": "Lacak status pengajuan reservasi ruangan berdasarkan kode REV-... atau NID.",
        "parameters": {
            "type": "object",
            "properties": {"query": {"type": "string", "description": "Kode REV-YYYYMMDD-XXXX atau NID"}},
            "required": ["query"],
        },
        "handler": _tool_track_reservation,
    },
    "generate_ui_navigation_action": {
        "modes": ("chat", "agent"),
        "guard": lambda _c: True,
        "description": "Buat tombol navigasi langsung ke portal/tab spesifik (/, /dashboard, /monitoring).",
        "parameters": {
            "type": "object",
            "properties": {
                "target_portal": {"type": "string", "enum": ["reservasi", "dashboard", "monitoring"]},
                "view": {
                "type": "string",
                "description": "Nama view tujuan (portal /: book, track, training_catalog, services, matrix, agenda, about, contact; /dashboard: overview, approvals, agenda, bridge, settings; /monitoring: dashboard, sertifikasi, sertifikatEksternal, pegawai)",
            },
                "search_query": {"type": "string", "description": "Kata kunci filter awal (opsional)"},
                "date": {"type": "string", "description": "Tanggal target YYYY-MM-DD (opsional)"},
            },
            "required": ["target_portal"],
        },
        "handler": _tool_generate_ui_navigation,
    },
    "create_reservation_preview": {
        "modes": ("agent",),
        "guard": lambda _c: True,
        "description": "Siapkan draf reservasi ruangan TDC baru (cek bentrok & kapasitas dulu, lalu hasilkan kartu konfirmasi sebelum disimpan). Untuk 2+ ruangan, panggil 1x per ruangan.",
        "parameters": {
            "type": "object",
            "properties": {
                "room_id_or_name": {"type": "string", "description": "ID atau nama ruangan target"},
                "agenda_nama": {"type": "string", "description": "Nama kegiatan / rapat"},
                "tgl_agenda": {"type": "string", "description": "Tanggal mulai YYYY-MM-DD"},
                "tgl_selesai": {"type": "string", "description": "Tanggal selesai YYYY-MM-DD (opsional)"},
                "waktu": {"type": "string", "description": "Jam mulai HH:MM"},
                "waktu_selesai": {"type": "string", "description": "Jam selesai HH:MM"},
                "agenda_pic_nama": {"type": "string", "description": "Nama pemohon (auto-fill bila login)"},
                "agenda_pic_email": {"type": "string", "description": "Email pemohon untuk notifikasi (kosongkan agar auto-fill email akun login)"},
                "agenda_pic_nid": {"type": "string", "description": "NID pemohon (opsional)"},
                "kategori_pemohon": {
                    "type": "string",
                    "enum": ["INTERNAL", "EKSTERNAL"],
                    "description": "Kategori kegiatan/pemohon: INTERNAL (PLN Group) atau EKSTERNAL (Mitra/Umum; tetap boleh diajukan oleh akun ADMIN/Staff)",
                },
                "agenda_pic_instansi": {
                    "type": "string",
                    "description": "Asal instansi/perusahaan eksternal (WAJIB jika kategori_pemohon EKSTERNAL, mis. PT Pertamina, Universitas X)",
                },
                "jumlah_peserta": {
                    "type": "integer",
                    "description": "Perkiraan jumlah peserta/orang (opsional, dicatat ke detail & diperiksa terhadap kapasitas ruangan)",
                },
                "agenda_detail": {"type": "string", "description": "Catatan singkat kegiatan (opsional)"},
            },
            "required": ["room_id_or_name", "agenda_nama", "tgl_agenda", "waktu", "waktu_selesai"],
        },
        "handler": _tool_create_reservation_preview,
    },
    "get_my_reservations": {
        "modes": ("chat", "agent"),
        "guard": lambda c: c["is_authenticated"],
        "description": "Lihat daftar reservasi ruangan milik akun pengguna yang sedang login.",
        "parameters": {"type": "object", "properties": {}, "required": []},
        "handler": _tool_get_my_reservations,
    },
    "get_my_certificates_summary": {
        "modes": ("chat", "agent"),
        "guard": lambda c: c["is_authenticated"],
        "description": "Ringkasan sertifikat & pelatihan milik akun pengguna yang sedang login saja.",
        "parameters": {"type": "object", "properties": {}, "required": []},
        "handler": _tool_get_my_certificates_summary,
    },
    "cancel_own_booking": {
        "modes": ("agent",),
        "guard": lambda c: c["is_authenticated"],
        "description": "Ajukan pembatalan reservasi Pending milik pengguna aktif (butuh konfirmasi kartu).",
        "parameters": {
            "type": "object",
            "properties": {"agenda_id_or_kode": {"type": "string", "description": "ID atau kode REV-... reservasi"}},
            "required": ["agenda_id_or_kode"],
        },
        "handler": _tool_cancel_own_booking_preview,
    },
    "search_agendas_or_bookings": {
        "modes": ("chat", "agent"),
        "guard": lambda c: c["can_res_all"],
        "description": "Cari daftar reservasi/agenda ruangan lintas semua pemohon berdasarkan status, tanggal, atau kata kunci.",
        "parameters": {
            "type": "object",
            "properties": {
                "status": {"type": "string", "description": "pending | approved | rejected (opsional)"},
                "date_from": {"type": "string", "description": "Tanggal mulai YYYY-MM-DD (opsional)"},
                "date_to": {"type": "string", "description": "Tanggal akhir YYYY-MM-DD (opsional)"},
                "room_query": {"type": "string", "description": "Nama/ID ruangan (opsional)"},
                "search_query": {"type": "string", "description": "Nama kegiatan/PIC/kode (opsional)"},
            },
            "required": [],
        },
        "handler": _tool_search_agendas,
    },
    "search_monitoring_overview": {
        "modes": ("chat", "agent"),
        "guard": lambda c: c["can_mon_all"],
        "description": "Ringkasan & daftar sertifikat internal pegawai PLN NPS (filter unit kerja, status WARNING/EXPIRED/AKTIF, atau kata kunci).",
        "parameters": {
            "type": "object",
            "properties": {
                "unit_kerja": {"type": "string", "description": "Nama unit kerja (opsional)"},
                "status": {"type": "string", "description": "AKTIF | WARNING | EXPIRED | ALWAYS_ACTIVE (opsional)"},
                "search_query": {"type": "string", "description": "Nama/NID/judul/resource code (opsional)"},
            },
            "required": [],
        },
        "handler": _tool_search_monitoring_overview,
    },
    "get_employee_certificates": {
        "modes": ("chat", "agent"),
        "guard": lambda c: c["can_mon_all"],
        "description": "Cari detail sertifikasi & pelatihan pegawai PLN NPS berdasarkan NID atau nama.",
        "parameters": {
            "type": "object",
            "properties": {"nid_or_name": {"type": "string", "description": "NID atau nama pegawai"}},
            "required": ["nid_or_name"],
        },
        "handler": _tool_get_employee_certificates,
    },
    "search_external_certificates": {
        "modes": ("chat", "agent"),
        "guard": lambda c: c["can_mon_all"],
        "description": "Cari sertifikat peserta eksternal TDC beserta status & link verifikasi QR.",
        "parameters": {
            "type": "object",
            "properties": {
                "search_query": {"type": "string", "description": "Nama peserta, nomor, atau judul pelatihan (opsional)"},
                "instansi": {"type": "string", "description": "Nama instansi/perusahaan (opsional)"},
                "status": {"type": "string", "description": "AKTIF | ALWAYS_ACTIVE | EXPIRED (opsional)"},
            },
            "required": [],
        },
        "handler": _tool_search_external_certificates,
    },
    "get_weekly_training_schedule": {
        "modes": ("chat", "agent"),
        "guard": lambda c: c["can_mon_all"] or c["can_res_all"],
        "description": "Lihat jadwal pelatihan mingguan TDC beserta status alokasi ruangan (Bridge).",
        "parameters": {"type": "object", "properties": {}, "required": []},
        "handler": _tool_get_weekly_training_schedule,
    },
    "get_compliance_kpi": {
        "modes": ("chat", "agent"),
        "guard": lambda c: c["can_mon_all"] or c["can_res_all"],
        "description": "Ringkasan KPI eksekutif kepatuhan sertifikasi, jumlah pelatihan, dan antrean reservasi hari ini.",
        "parameters": {"type": "object", "properties": {}, "required": []},
        "handler": _tool_get_compliance_kpi,
    },
    "preview_batch_approval": {
        "modes": ("agent",),
        "guard": lambda c: c["can_res_approve"],
        "description": "Cek bentrok & siapkan persetujuan massal reservasi Pending (Staff/Admin Operator TDC).",
        "parameters": {
            "type": "object",
            "properties": {
                "agenda_ids_or_kodes": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Daftar ID/kode reservasi target (kosongkan untuk mengecek semua Pending terbaru)",
                },
                "check_conflicts_only": {"type": "boolean", "description": "True jika hanya memeriksa bentrok tanpa membuat tombol approve"},
            },
            "required": [],
        },
        "handler": _tool_preview_batch_approval,
    },
    "reject_agenda": {
        "modes": ("agent",),
        "guard": lambda c: c["can_res_approve"],
        "description": "Siapkan penolakan reservasi dengan alasan resmi (butuh konfirmasi kartu).",
        "parameters": {
            "type": "object",
            "properties": {
                "agenda_id_or_kode": {"type": "string", "description": "ID atau kode reservasi REV-..."},
                "reason": {"type": "string", "description": "Alasan penolakan yang akan dikirim ke pemohon"},
            },
            "required": ["agenda_id_or_kode", "reason"],
        },
        "handler": _tool_reject_agenda_preview,
    },
    "bridge_jadwal_sync": {
        "modes": ("agent",),
        "guard": lambda c: c["can_res_approve"],
        "description": "Sinkronkan jadwal pelatihan mingguan ke ruangan TDC (Status Disetujui, butuh konfirmasi kartu).",
        "parameters": {
            "type": "object",
            "properties": {
                "id_jadwal": {"type": "integer", "description": "ID jadwal pelatihan mingguan"},
                "room_id_or_name": {"type": "string", "description": "Nama/ID ruangan TDC"},
                "waktu": {"type": "string", "description": "Jam mulai HH:MM (default 08:00)"},
                "waktu_selesai": {"type": "string", "description": "Jam selesai HH:MM (default 16:30)"},
                "tgl_agenda": {"type": "string", "description": "Override tanggal mulai YYYY-MM-DD (opsional)"},
                "tgl_selesai": {"type": "string", "description": "Override tanggal selesai YYYY-MM-DD (opsional)"},
            },
            "required": ["id_jadwal", "room_id_or_name"],
        },
        "handler": _tool_bridge_jadwal_sync_preview,
    },
    "list_user_accounts_admin": {
        "modes": ("chat", "agent"),
        "guard": lambda c: c["can_user_admin"],
        "description": "Daftar akun pengguna & peran SSO tanpa pernah menampilkan hash password (Khusus Admin).",
        "parameters": {
            "type": "object",
            "properties": {
                "search_query": {"type": "string", "description": "NID atau nama pengguna (opsional)"},
                "role": {"type": "string", "description": "Filter role (admin/staff/manajemen/viewer)"},
            },
            "required": [],
        },
        "handler": _tool_list_user_accounts_admin,
    },
    "get_audit_logs_admin": {
        "modes": ("chat", "agent"),
        "guard": lambda c: c["can_user_admin"],
        "description": "Ambil 15 jejak audit sistem terbaru (Khusus Admin).",
        "parameters": {
            "type": "object",
            "properties": {
                "search_query": {"type": "string", "description": "Kata kunci rincian/NID (opsional)"},
                "aksi": {"type": "string", "description": "Filter nama aksi (opsional)"},
            },
            "required": [],
        },
        "handler": _tool_get_audit_logs_admin,
    },
    "reset_user_password_admin": {
        "modes": ("agent",),
        "guard": lambda c: c["can_user_admin"],
        "description": "Reset/atur ulang password akun via hash bcrypt baru + audit log (Khusus Admin, butuh konfirmasi kartu). Tidak bisa membaca password lama.",
        "parameters": {
            "type": "object",
            "properties": {
                "nid": {"type": "string", "description": "NID pengguna target"},
                "custom_password": {"type": "string", "description": "Password baru kustom (kosongkan = acak sementara 1x)"},
            },
            "required": ["nid"],
        },
        "handler": _tool_reset_user_password_admin_preview,
    },
}


def get_allowed_tools(caps: Dict[str, Any], mode: str) -> Dict[str, Dict[str, Any]]:
    """Mengembalikan map tool yang benar-benar diizinkan untuk (tier, mode)."""
    norm_mode = "agent" if str(mode).lower() == "agent" else "chat"
    return {
        name: spec
        for name, spec in TOOL_SPECS.items()
        if norm_mode in spec["modes"] and spec["guard"](caps)
    }


INTENT_TOOL_GROUPS: Dict[str, Set[str]] = {
    "guidance": {"get_tdc_facility_and_rules", "generate_ui_navigation_action"},
    "training_info": {
        "search_tdc_training_catalog",
        "get_tdc_website_info",
        "get_tdc_facility_and_rules",
        "generate_ui_navigation_action",
    },
    "reservasi_read": {
        "get_tdc_facility_and_rules",
        "search_tdc_training_catalog",
        "get_tdc_website_info",
        "find_free_slots",
        "search_agendas_or_bookings",
        "track_reservation",
        "get_my_reservations",
        "get_weekly_training_schedule",
        "generate_ui_navigation_action",
    },
    "reservasi_action": {
        "get_tdc_facility_and_rules",
        "search_tdc_training_catalog",
        "get_tdc_website_info",
        "find_free_slots",
        "search_agendas_or_bookings",
        "track_reservation",
        "get_my_reservations",
        "get_weekly_training_schedule",
        "generate_ui_navigation_action",
        "create_reservation_preview",
        "cancel_own_booking",
        "preview_batch_approval",
        "reject_agenda",
        "bridge_jadwal_sync",
    },
    "monitoring_read": {
        "get_tdc_facility_and_rules",
        "search_tdc_training_catalog",
        "get_tdc_website_info",
        "search_monitoring_overview",
        "get_compliance_kpi",
        "get_my_certificates_summary",
        "get_employee_certificates",
        "search_external_certificates",
        "get_weekly_training_schedule",
        "generate_ui_navigation_action",
    },
    "admin_ops": {
        "get_tdc_facility_and_rules",
        "list_user_accounts_admin",
        "reset_user_password_admin",
        "get_audit_logs_admin",
        "preview_batch_approval",
        "reject_agenda",
        "bridge_jadwal_sync",
        "search_agendas_or_bookings",
        "search_monitoring_overview",
        "get_compliance_kpi",
        "generate_ui_navigation_action",
    },
}


def get_allowed_tools_for_intent(
    caps: Dict[str, Any],
    mode: str,
    intent_group: Optional[str] = None,
) -> Dict[str, Dict[str, Any]]:
    """Memfilter tool berdasarkan RBAC, mode efektif, serta scope intent agar hemat kuota token LLM."""
    base = get_allowed_tools(caps, mode)
    if not intent_group or intent_group == "full":
        return base
    allow_set = INTENT_TOOL_GROUPS.get(intent_group)
    if not allow_set:
        return base
    scoped = {k: v for k, v in base.items() if k in allow_set}
    return scoped if scoped else base


# Menyusun daftar deklarasi function tools format OpenAI/Omniroute sesuai RBAC dan intent
def build_openai_tools_schema(
    caps: Dict[str, Any],
    mode: str,
    intent_group: Optional[str] = None,
) -> List[Dict[str, Any]]:
    allowed = get_allowed_tools_for_intent(caps, mode, intent_group)
    return [
        {
            "type": "function",
            "function": {
                "name": name,
                "description": spec["description"],
                "parameters": spec["parameters"],
            },
        }
        for name, spec in allowed.items()
    ]


# Menyusun deklarasi functionDeclarations format Gemini REST API sesuai RBAC dan intent
def build_gemini_tools_schema(
    caps: Dict[str, Any],
    mode: str,
    intent_group: Optional[str] = None,
) -> List[Dict[str, Any]]:
    allowed = get_allowed_tools_for_intent(caps, mode, intent_group)
    if not allowed:
        return []
    decls = []
    for name, spec in allowed.items():
        params = spec["parameters"]
        decl: Dict[str, Any] = {"name": name, "description": spec["description"]}
        if params.get("properties"):
            decl["parameters"] = params
        decls.append(decl)
    return [{"functionDeclarations": decls}]


def execute_tool_call(
    name: str,
    args: Dict[str, Any],
    db: Session,
    caps: Dict[str, Any],
    current_user: Optional[Dict[str, Any]],
    mode: str,
) -> Dict[str, Any]:
    """Eksekutor tool dengan verifikasi RBAC keras sebelum pemanggilan handler."""
    allowed = get_allowed_tools(caps, mode)
    if name not in allowed:
        return {
            "error": "Akses ditolak: tool ini tidak tersedia pada peran atau mode Anda saat ini.",
            "forbidden": True,
        }
    handler: Callable = allowed[name]["handler"]
    try:
        return handler(db, caps, current_user, args if isinstance(args, dict) else {})
    except Exception as exc:
        return {"error": f"Eksekusi tool '{name}' gagal: {str(exc)[:240]}"}


def _compact_json_node(val: Any, list_cap: int, str_cap: int) -> Any:
    """Memadatkan nilai JSON secara rekursif sambil menjaga struktur JSON tetap valid 100%."""
    if isinstance(val, list):
        items = [_compact_json_node(x, max(2, list_cap // 2), str_cap) for x in val[:list_cap]]
        if len(val) > list_cap:
            items.append({"_omitted_count": len(val) - list_cap})
        return items
    if isinstance(val, dict):
        return {k: _compact_json_node(v, list_cap, str_cap) for k, v in val.items()}
    if isinstance(val, str) and len(val) > str_cap:
        return val[:str_cap] + "…"
    return val


def prune_tool_output_for_llm(raw_result: Any, max_chars: int = 2400) -> str:
    """Memangkas hasil JSON tool secara bertahap agar hemat token dan SELALU menghasilkan JSON valid."""
    text = json.dumps(raw_result, ensure_ascii=False, separators=(",", ":"))
    if len(text) <= max_chars:
        return text
    for list_cap, str_cap in ((8, 320), (4, 180), (2, 120)):
        compact = _compact_json_node(raw_result, list_cap, str_cap)
        text = json.dumps(compact, ensure_ascii=False, separators=(",", ":"))
        if len(text) <= max_chars:
            return text
    excerpt_cap = max(80, max_chars - 80)
    return json.dumps(
        {
            "truncated": True,
            "summary": text[:excerpt_cap],
        },
        ensure_ascii=False,
        separators=(",", ":"),
    )


def execute_confirmed_action(
    action_id: str,
    decision: str,
    db: Session,
    caps: Dict[str, Any],
    current_user: Optional[Dict[str, Any]],
    background_tasks: Any = None,
    request: Any = None,
) -> Dict[str, Any]:
    """Memverifikasi pemilik & hak RBAC lalu mengeksekusi action single-use sekali saja (StateBackend SSOT tunggal)."""
    from services.state_backend import get_state_backend

    sb = get_state_backend()
    record = sb.pop_json(f"{_HITL_STATE_PREFIX}{action_id}")
    if not record:
        raise ValueError("Action ID tidak ditemukan atau sudah kedaluwarsa / diproses.")
    if record.get("owner_key") != caps["owner_key"]:
        # Kembalikan ke StateBackend jika salah pemilik agar pemilik asli masih bisa merespons
        rem_ttl = max(5, int(float(record.get("wall_expires_at", time.time() + 60)) - time.time()))
        sb.set_json(f"{_HITL_STATE_PREFIX}{action_id}", record, ttl_seconds=rem_ttl)
        raise PermissionError("Action ini hanya dapat dikonfirmasi oleh pemilik sesi pembuatnya.")
    if time.time() >= float(record.get("wall_expires_at") or 0):
        raise ValueError("Konfirmasi telah melewati batas waktu 5 menit. Silakan minta ulang di Copilot.")

    if decision.strip().lower() in ("cancel", "batal", "reject", "no"):
        return {"status": "cancelled", "action_id": action_id, "message": "Aksi dibatalkan oleh pengguna."}

    atype = record["action_type"]
    p = record["payload"]

    if atype == "create_reservation":
        if db.bind is not None and getattr(db.bind.dialect, "name", "") == "postgresql" and str(p["room_id"]).isdigit():
            db.query(Room).filter(Room.room_id == int(p["room_id"])).with_for_update().first()
        conflict = check_room_conflict(
            db=db,
            room_id=str(p["room_id"]),
            tgl_start=p["tgl_agenda"],
            tgl_end=p["tgl_selesai"],
            waktu_start=p["waktu"],
            waktu_end=p["waktu_selesai"],
        )
        if conflict:
            raise ValueError(f"Ruangan sudah terisi oleh '{conflict.agenda_nama}'.")

        from sqlalchemy.exc import IntegrityError
        from controllers.reservasi.agenda_controller import generate_agenda_kode, _resolve_room_id_fk

        uid = caps["uid"] or 0
        final_status = 1 if caps["can_res_approve"] else 0
        room_fk_id = _resolve_room_id_fk(db, p["room_id"])
        kat_pemohon = "EKSTERNAL" if str(p.get("kategori_pemohon") or "").strip().upper() == "EKSTERNAL" else "INTERNAL"
        pic_instansi = str(p.get("agenda_pic_instansi") or "").strip()[:150] or None

        ag = None
        kode = ""
        for _attempt in range(5):
            kode = generate_agenda_kode("REV")
            cand = Agenda(
                agenda_kode=kode,
                agenda_nama=p["agenda_nama"],
                agenda_detail=p["agenda_detail"],
                agenda_tempat=str(p["room_id"]),
                room_id=room_fk_id,
                tgl_agenda=p["tgl_agenda"],
                tgl_selesai=p["tgl_selesai"],
                waktu=p["waktu"],
                waktu_selesai=p["waktu_selesai"],
                agenda_pic_nama=p["agenda_pic_nama"],
                agenda_pic_kontak=p["agenda_pic_kontak"],
                agenda_pic_email=p["agenda_pic_email"],
                agenda_pic_nid=p["agenda_pic_nid"],
                kategori_pemohon=kat_pemohon,
                agenda_pic_instansi=pic_instansi,
                jenis_agenda=final_status,
                user_id=uid,
            )
            if final_status == 1:
                from services.reservasi.presensi_service import ensure_agenda_presensi_token
                ensure_agenda_presensi_token(cand, db)
            try:
                with db.begin_nested():
                    db.add(cand)
                    db.flush()
                ag = cand
                break
            except IntegrityError:
                if _attempt == 4:
                    raise ValueError("Gagal menghasilkan kode reservasi unik. Silakan coba kembali.")
        record_audit(
            "COPILOT_RESERVASI",
            "Agenda",
            kode,
            f"Pengajuan reservasi via TDC Copilot: {p['room_nama']} ({p['tgl_agenda']} {p['waktu']}-{p['waktu_selesai']})",
            current_user,
            request=request,
            db=db,
        )
        db.commit()
        db.refresh(ag)
        invalidate_copilot_cache()

        ag_dict = {
            "agenda_id": ag.agenda_id,
            "agenda_kode": ag.agenda_kode,
            "agenda_nama": ag.agenda_nama,
            "presensi_token": ag.presensi_token if final_status == 1 else None,
            "agenda_detail": ag.agenda_detail,
            "agenda_tempat": ag.agenda_tempat,
            "tgl_agenda": str(ag.tgl_agenda),
            "tgl_selesai": str(ag.tgl_selesai),
            "waktu": ag.waktu,
            "waktu_selesai": ag.waktu_selesai,
            "agenda_pic_nama": ag.agenda_pic_nama,
            "agenda_pic_email": ag.agenda_pic_email,
            "kategori_pemohon": ag.kategori_pemohon,
            "agenda_pic_instansi": ag.agenda_pic_instansi or "",
            "jenis_agenda": ag.jenis_agenda,
        }
        if background_tasks is not None:
            fn = send_reservation_approved_notification if final_status == 1 else send_reservation_received_notification
            get_task_queue_backend().enqueue(
                fn,
                ag_dict,
                p["room_nama"],
                background_tasks=background_tasks,
                task_name="copilot_email_reservation",
                owner_user_id=(current_user or {}).get("id_user"),
            )
        broadcast_event("reservation_created", {"agenda_id": ag.agenda_id, "agenda_kode": kode, "jenis_agenda": final_status})
        return {
            "status": "executed",
            "action_type": atype,
            "message": f"Reservasi {kode} berhasil dibuat ({_status_agenda_label(final_status)}).",
            "data": {
                "agenda_id": ag.agenda_id,
                "agenda_kode": kode,
                "kategori_pemohon": ag.kategori_pemohon,
                "agenda_pic_instansi": ag.agenda_pic_instansi or "",
                "status": _status_agenda_label(final_status),
            },
        }

    if atype == "cancel_own_booking":
        if not caps["is_authenticated"]:
            raise PermissionError("Autentikasi diperlukan untuk membatalkan reservasi.")
        ag = db.query(Agenda).filter(Agenda.agenda_id == int(p["agenda_id"])).first()
        if not ag:
            raise ValueError("Reservasi sudah tidak ada di database.")
        if not caps["can_res_approve"]:
            if not _is_agenda_owner(ag, current_user) or ag.jenis_agenda != 0:
                raise PermissionError("Anda tidak berhak membatalkan reservasi ini.")
        kode_label = ag.agenda_kode or str(ag.agenda_id)
        ag.jenis_agenda = 3
        record_audit("COPILOT_BATAL_RESERVASI", "Agenda", kode_label, f"Membatalkan reservasi {kode_label}", current_user, db=db)
        db.commit()
        invalidate_copilot_cache()
        broadcast_event("agenda_updated", {"agenda_id": int(p["agenda_id"]), "cancelled": True, "jenis_agenda": 3})
        return {"status": "executed", "action_type": atype, "message": f"Reservasi {kode_label} berhasil dibatalkan dan tercatat di riwayat."}

    if atype == "batch_approve_agendas":
        if not caps["can_res_approve"]:
            raise PermissionError("Hanya Staff/Admin Operator TDC yang boleh menyetujui reservasi.")
        rooms_map = {str(r.room_id): r.room_nama for r in db.query(Room).all()}
        approved_codes: List[str] = []
        skipped: List[str] = []
        for aid in p.get("agenda_ids") or []:
            ag = db.query(Agenda).filter(Agenda.agenda_id == int(aid)).first()
            if not ag or ag.jenis_agenda != 0:
                continue
            if db.bind is not None and getattr(db.bind.dialect, "name", "") == "postgresql" and str(ag.agenda_tempat or "").isdigit():
                db.query(Room).filter(Room.room_id == int(ag.agenda_tempat)).with_for_update().first()
            conf = check_room_conflict(
                db=db,
                room_id=str(ag.agenda_tempat),
                tgl_start=str(ag.tgl_agenda),
                tgl_end=str(ag.tgl_selesai or ag.tgl_agenda),
                waktu_start=ag.waktu or "08:00",
                waktu_end=ag.waktu_selesai or "17:00",
                exclude_id=ag.agenda_id,
                only_approved=True,
            )
            if conf:
                skipped.append(ag.agenda_kode or str(ag.agenda_id))
                continue
            ag.jenis_agenda = 1
            from services.reservasi.presensi_service import ensure_agenda_presensi_token
            ensure_agenda_presensi_token(ag, db)
            code = ag.agenda_kode or str(ag.agenda_id)
            approved_codes.append(code)
            record_audit("COPILOT_APPROVE", "Agenda", code, f"Approval massal via TDC Copilot ruang {ag.agenda_tempat}", current_user, db=db)
            if background_tasks is not None:
                room_name = rooms_map.get(str(ag.agenda_tempat), str(ag.agenda_tempat))
                get_task_queue_backend().enqueue(
                    send_reservation_approved_notification,
                    {
                        "agenda_id": ag.agenda_id,
                        "agenda_kode": ag.agenda_kode,
                        "agenda_nama": ag.agenda_nama,
                        "tgl_agenda": str(ag.tgl_agenda),
                        "tgl_selesai": str(ag.tgl_selesai or ag.tgl_agenda),
                        "waktu": ag.waktu,
                        "waktu_selesai": ag.waktu_selesai,
                        "agenda_pic_nama": ag.agenda_pic_nama,
                        "agenda_pic_email": ag.agenda_pic_email,
                        "presensi_token": ag.presensi_token,
                        "presensi_wajib_foto": bool(ag.presensi_wajib_foto),
                    },
                    room_name,
                    background_tasks=background_tasks,
                    task_name="copilot_batch_approve_email",
                    owner_user_id=(current_user or {}).get("id_user"),
                )
        db.commit()
        invalidate_copilot_cache()
        broadcast_event("agenda_updated", {"batch_approved": approved_codes})
        return {
            "status": "executed",
            "action_type": atype,
            "message": f"{len(approved_codes)} reservasi berhasil disetujui." + (f" ({len(skipped)} dilewati bentrok)" if skipped else ""),
            "data": {"approved": approved_codes, "skipped": skipped},
        }

    if atype == "reject_agenda":
        if not caps["can_res_approve"]:
            raise PermissionError("Hanya Staff/Admin Operator TDC yang boleh menolak reservasi.")
        ag = db.query(Agenda).filter(Agenda.agenda_id == int(p["agenda_id"])).first()
        if not ag:
            raise ValueError("Agenda tidak ditemukan.")
        ag.jenis_agenda = 2
        reason = p.get("reason") or ""
        code = ag.agenda_kode or str(ag.agenda_id)
        record_audit("COPILOT_REJECT", "Agenda", code, f"Penolakan via TDC Copilot. {reason}".strip(), current_user, db=db)
        db.commit()
        invalidate_copilot_cache()
        rooms_map = {str(r.room_id): r.room_nama for r in db.query(Room).all()}
        room_name = rooms_map.get(str(ag.agenda_tempat), str(ag.agenda_tempat))
        if background_tasks is not None:
            get_task_queue_backend().enqueue(
                send_reservation_rejected_notification,
                {"agenda_id": ag.agenda_id, "agenda_kode": ag.agenda_kode, "agenda_nama": ag.agenda_nama, "agenda_pic_nama": ag.agenda_pic_nama, "agenda_pic_email": ag.agenda_pic_email},
                room_name,
                reason,
                background_tasks=background_tasks,
                task_name="copilot_reject_email",
                owner_user_id=(current_user or {}).get("id_user"),
            )
        broadcast_event("reservation_rejected", {"agenda_id": ag.agenda_id, "jenis_agenda": 2})
        return {"status": "executed", "action_type": atype, "message": f"Reservasi {code} ditolak."}

    if atype == "bridge_jadwal_sync":
        if not caps["can_res_approve"]:
            raise PermissionError("Hanya Staff/Admin Operator TDC yang boleh menyinkronkan jadwal pelatihan ke ruangan.")
        res = sync_jadwal_mingguan_to_agenda(
            db=db,
            id_jadwal=int(p["id_jadwal"]),
            room_id=int(p["room_id"]),
            waktu=p["waktu"],
            waktu_selesai=p["waktu_selesai"],
            current_user=current_user or {},
            tgl_agenda=p.get("tgl_agenda"),
            tgl_selesai=p.get("tgl_selesai"),
        )
        record_audit(
            "COPILOT_BRIDGE_SYNC",
            "Agenda",
            res.get("agenda_kode"),
            f"Bridge Jadwal #{p['id_jadwal']} -> {res.get('room_nama')}",
            current_user,
            db=db,
        )
        db.commit()
        invalidate_copilot_cache()
        broadcast_event("agenda_updated", {"bridge_sync": res})
        return {"status": "executed", "action_type": atype, "message": f"Jadwal #{p['id_jadwal']} berhasil dialokasikan ke {res['room_nama']}.", "data": res}

    if atype == "reset_user_password":
        if not caps["can_user_admin"]:
            raise PermissionError("Hanya Admin TDC yang diizinkan mereset password pengguna.")
        target = db.query(User).filter(User.username_nid == str(p["nid"]).strip().upper()).first()
        if not target:
            raise ValueError("Akun target tidak ditemukan.")
        raw_custom_pw = decrypt_secret(p.get("custom_password_enc") or "") or str(p.get("custom_password") or "")
        is_custom = bool(p.get("has_custom_password") and raw_custom_pw)
        if is_custom:
            pwd_err = validate_password_policy(raw_custom_pw)
            if pwd_err:
                raise ValueError(pwd_err)
        new_pw = raw_custom_pw if is_custom else _temp_password()
        target.password_hash = hash_password(new_pw)
        record_audit(
            "RESET_PASSWORD_AI",
            "Akun",
            target.username_nid,
            "Reset password terkonfirmasi via TDC Copilot Admin (hash bcrypt baru)",
            current_user,
            db=db,
        )
        db.commit()
        invalidate_account_cache(target.id_user)
        invalidate_copilot_cache()
        result: Dict[str, Any] = {
            "status": "executed",
            "action_type": atype,
            "nid": target.username_nid,
            "message": f"Password baru untuk akun {target.username_nid} berhasil disimpan (terenkripsi bcrypt).",
        }
        if not is_custom:
            result["one_time_temp_password"] = new_pw
            result["message"] += " Salin password sementara sekali pakai ini dan segera serahkan ke pemilik akun."
        return result

    raise ValueError(f"Jenis aksi konfirmasi tidak dikenal: {atype}")
