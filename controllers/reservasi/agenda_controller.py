import io
import os
import json
from datetime import datetime
from typing import Dict, Any, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, BackgroundTasks, Request
from fastapi.responses import StreamingResponse, FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import case, func, or_
from sqlalchemy.orm import Session
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side

from config.database import get_db
from config.paths import EXPORT_DIR
from models import User, Pegawai
from models.tdc_reservasi import Agenda, Room
from services.crypto_service import mask_email, mask_name_partial, mask_nid, mask_phone
from services.state_backend import get_state_backend
from services.audit_service import _client_ip as _safe_client_ip, record_audit
from services.rbac_middleware import (
    get_tdc_user_optional,
    require_tdc_auth,
    require_reservasi_operator,
    require_reservasi_analytics,
)
from services.reservasi.email_service import (
    send_reservation_received_notification,
    send_reservation_approved_notification,
    send_reservation_rejected_notification,
)
from services.reservasi.realtime import broadcast_event
from services.reservasi.bridge_service import (
    get_pegawai_autofill,
    list_jadwal_mingguan_with_room_status,
    sync_jadwal_mingguan_to_agenda,
)

router = APIRouter(tags=["Manajemen TDC - Agenda & Reservasi"])


class AgendaSaveRequest(BaseModel):
    agenda_nama: str = Field(..., description="Nama Agenda atau Kegiatan")
    agenda_detail: Optional[str] = ""
    agenda_tempat: Optional[Any] = None
    room_id: Optional[Any] = None
    tgl_agenda: Any = Field(..., description="Tanggal Mulai (YYYY-MM-DD)")
    tgl_selesai: Optional[Any] = ""
    waktu: Optional[str] = "08:00"
    waktu_selesai: Optional[str] = "17:00"
    agenda_pic_nama: Optional[str] = ""
    agenda_pic_kontak: Optional[str] = ""
    agenda_pic_email: Optional[str] = ""
    agenda_pic_nid: Optional[str] = ""
    jenis_agenda: Optional[int] = None


class AgendaUpdateRequest(BaseModel):
    agenda_nama: Optional[str] = None
    agenda_detail: Optional[str] = None
    agenda_tempat: Optional[Any] = None
    tgl_agenda: Optional[Any] = None
    tgl_selesai: Optional[Any] = None
    waktu: Optional[str] = None
    waktu_selesai: Optional[str] = None
    agenda_pic_nama: Optional[str] = None
    agenda_pic_kontak: Optional[str] = None
    agenda_pic_email: Optional[str] = None
    agenda_pic_nid: Optional[str] = None
    jenis_agenda: Optional[int] = None


class AgendaStatusUpdateRequest(BaseModel):
    jenis_agenda: Optional[int] = None
    agenda_tempat: Optional[Any] = None
    tgl_agenda: Optional[Any] = None
    tgl_selesai: Optional[Any] = None
    waktu: Optional[str] = None
    waktu_selesai: Optional[str] = None
    reason: Optional[str] = ""


class ExcelExportRequest(BaseModel):
    data: Optional[Any] = None


class JadwalBridgeSyncRequest(BaseModel):
    id_jadwal: int
    room_id: int
    waktu: Optional[str] = "08:00"
    waktu_selesai: Optional[str] = "16:30"
    tgl_agenda: Optional[str] = None
    tgl_selesai: Optional[str] = None


COLOR_PALETTE = [
    "#005A9C", "#072440", "#0369A1", "#0284C7",
    "#1D4ED8", "#0F766E", "#0E7490", "#1E3A8A",
    "#0D7A52", "#2563EB",
]

# Pemetaan warna tematik unik per ruangan (Kontras tinggi, elegan & terbaca di kalender)
ROOM_COLOR_MAP = {
    "9":  "#005A9C",  # Workshop Instrument - Lantai 1 (Biru PLN)
    "10": "#0D7A52",  # Workshop Listrik - Lantai 1 (Emerald Hijau)
    "11": "#C05621",  # Workshop Mekanik - Lantai 2 (Amber / Oranye Pekat)
    "12": "#4C51BF",  # Ruang 202 - Lantai 2 (Indigo)
    "13": "#B83280",  # Ruang Auditorium - Lantai 2 (Magenta / Rose)
    "14": "#0E7490",  # Simulator PLTU - Lantai 2 (Teal)
    "15": "#1D4ED8",  # Ruang 301 - Lantai 3 (Royal Blue)
    "16": "#7C3AED",  # Ruang 302 - Lantai 3 (Violet / Ungu)
    "17": "#B91C1C",  # Simulator PLTMG - Lantai 3 (Crimson)
    "18": "#475569",  # Ruang 201 - Lantai 2 (Slate Steel)
    "19": "#2563EB",  # Ruang 203 - Lantai 2 (Azure Blue)
    "20": "#047857",  # Ruang Lab Bahasa - Lantai 2 (Forest Green)
}


def _can_operate(user: Optional[Dict[str, Any]]) -> bool:
    if not user:
        return False
    return user.get("reservasi_role") in ("admin", "staff") or bool(user.get("can_approve_reservasi"))


def _is_agenda_owner(agenda: Agenda, user: Optional[Dict[str, Any]]) -> bool:
    if not user:
        return False
    uid = user.get("id_user") or user.get("user_id")
    if uid is not None and agenda.user_id == int(uid):
        return True
    uname = str(user.get("nid") or user.get("username") or "").strip().lower()
    if uname and agenda.agenda_pic_nid and str(agenda.agenda_pic_nid).strip().lower() == uname:
        return True
    email = str(user.get("email_korporat") or user.get("email") or "").strip().lower()
    if email and agenda.agenda_pic_email and agenda.agenda_pic_email.strip().lower() == email:
        return True
    return False


def _extract_date(val: Any) -> str:
    if isinstance(val, list):
        return str(val[0]) if val else ""
    return str(val or "").strip()


def _validate_datetime_range(tgl_start: str, tgl_end: str, waktu_start: str, waktu_end: str) -> None:
    tgl_start = (tgl_start or "").strip()
    tgl_end = (tgl_end or tgl_start).strip()
    w_start = (waktu_start or "08:00").strip()
    w_end = (waktu_end or "17:00").strip()

    try:
        d_start = datetime.strptime(tgl_start, "%Y-%m-%d").date()
    except Exception:
        raise HTTPException(status_code=400, detail="Format tanggal mulai tidak valid (wajib YYYY-MM-DD)")
    try:
        d_end = datetime.strptime(tgl_end, "%Y-%m-%d").date()
    except Exception:
        raise HTTPException(status_code=400, detail="Format tanggal selesai tidak valid (wajib YYYY-MM-DD)")

    if d_end < d_start:
        raise HTTPException(status_code=400, detail="Tanggal selesai tidak boleh lebih awal dari tanggal mulai")

    if d_start == d_end:
        try:
            ws = [int(p) for p in w_start.split(":")[:2]]
            we = [int(p) for p in w_end.split(":")[:2]]
            if (we[0] * 60 + we[1]) <= (ws[0] * 60 + ws[1]):
                raise HTTPException(status_code=400, detail="Waktu selesai kegiatan harus lebih besar dari waktu mulai")
        except HTTPException:
            raise
        except Exception:
            raise HTTPException(status_code=400, detail="Format waktu kegiatan tidak valid (wajib format HH:MM)")


def check_room_conflict(
    db: Session,
    room_id: str,
    tgl_start: str,
    tgl_end: str,
    waktu_start: str,
    waktu_end: str,
    exclude_id: Optional[int] = None,
    only_approved: bool = False,
) -> Optional[Agenda]:
    tgl_start = (tgl_start or "").strip()
    tgl_end = (tgl_end or tgl_start).strip()
    w_start = (waktu_start or "08:00").strip()
    w_end = (waktu_end or "17:00").strip()
    if not tgl_start or not room_id:
        return None
    if len(w_start) == 4 and w_start[1] == ":":
        w_start = "0" + w_start
    if len(w_end) == 4 and w_end[1] == ":":
        w_end = "0" + w_end
    try:
        d_start_req = datetime.strptime(tgl_start, "%Y-%m-%d").date()
        d_end_req = datetime.strptime(tgl_end, "%Y-%m-%d").date()
        t_start_p = [int(p) for p in w_start[:5].split(":")]
        t_end_p = [int(p) for p in w_end[:5].split(":")]
        t_start_req = t_start_p[0] * 60 + t_start_p[1]
        t_end_req = t_end_p[0] * 60 + t_end_p[1]
    except Exception:
        return None

    effective_end_date = case(
        ((Agenda.tgl_selesai.isnot(None)) & (Agenda.tgl_selesai != ""), Agenda.tgl_selesai),
        else_=Agenda.tgl_agenda,
    )
    status_candidates = [1] if only_approved else [0, 1]
    query = db.query(Agenda).filter(
        Agenda.agenda_tempat == str(room_id),
        Agenda.jenis_agenda.in_(status_candidates),
        Agenda.tgl_agenda <= tgl_end,
        effective_end_date >= tgl_start,
    )
    if exclude_id:
        query = query.filter(Agenda.agenda_id != exclude_id)

    for item in query.all():
        try:
            it_s_date = str(item.tgl_agenda).strip()
            it_e_date = str(item.tgl_selesai or item.tgl_agenda).strip()
            it_ws = (item.waktu or "08:00").strip()
            it_we = (item.waktu_selesai or "17:00").strip()
            if len(it_ws) == 4 and it_ws[1] == ":":
                it_ws = "0" + it_ws
            if len(it_we) == 4 and it_we[1] == ":":
                it_we = "0" + it_we
            d_s_it = datetime.strptime(it_s_date, "%Y-%m-%d").date()
            d_e_it = datetime.strptime(it_e_date, "%Y-%m-%d").date()
            sp = [int(p) for p in it_ws[:5].split(":")]
            ep = [int(p) for p in it_we[:5].split(":")]
            t_s_it = sp[0] * 60 + sp[1]
            t_e_it = max(t_s_it + 1, ep[0] * 60 + ep[1])
            if d_start_req <= d_e_it and d_end_req >= d_s_it:
                if t_start_req < t_e_it and t_end_req > t_s_it:
                    return item
        except Exception:
            continue
    return None


@router.get("/api/display/agenda", summary="Data Kalender Interaktif")
def display_agenda(db: Session = Depends(get_db)):
    agendas = db.query(Agenda).order_by(Agenda.tgl_agenda.asc()).all()
    rooms = {str(r.room_id): r.room_nama for r in db.query(Room).all()}
    event_list = []
    for idx, item in enumerate(agendas):
        room_name = rooms.get(str(item.agenda_tempat), str(item.agenda_tempat))
        start_date = str(item.tgl_agenda).strip()
        end_date = str(item.tgl_selesai).strip() if item.tgl_selesai else start_date
        start_time = str(item.waktu or "08:00").strip()
        end_time = str(item.waktu_selesai or "17:00").strip()

        # Warna berbasis ruangan (jika disetujui), atau warna status untuk pending/rejected
        room_key = str(item.agenda_tempat)
        room_color = ROOM_COLOR_MAP.get(room_key, COLOR_PALETTE[idx % len(COLOR_PALETTE)])

        if item.jenis_agenda == 0:
            status_text = "Menunggu Persetujuan"
            color = "#D97706"
        elif item.jenis_agenda == 1:
            status_text = "Disetujui"
            color = room_color
        elif item.jenis_agenda == 2:
            status_text = "Ditolak"
            color = "#C81E1E"
        else:
            status_text = "Selesai"
            color = "#475569"

        try:
            d_start = datetime.strptime(start_date, "%Y-%m-%d").strftime("%d/%m/%Y")
            d_end = datetime.strptime(end_date, "%Y-%m-%d").strftime("%d/%m/%Y")
            date_range_str = f"{d_start} - {d_end} {start_time} - {end_time}"
        except Exception:
            date_range_str = f"{start_date} - {end_date} {start_time} - {end_time}"

        pic = item.agenda_pic_nama or "-"
        kontak = item.agenda_pic_kontak or ""
        event_list.append({
            "id": str(item.agenda_id),
            "name": item.agenda_nama,
            "start": f"{start_date} {start_time}" if len(start_time) >= 4 else start_date,
            "end": f"{end_date} {end_time}" if len(end_time) >= 4 else end_date,
            "tgl_agenda": start_date,
            "tgl_selesai": end_date,
            "waktu": start_time,
            "waktu_selesai": end_time,
            "color": color,
            "timed": True,
            "details": item.agenda_detail or "",
            "places": room_name,
            "room": room_name,
            "date_range": date_range_str,
            "person": f"{pic} /{kontak}" if kontak else pic,
            "pic_nama": pic,
            "pic_kontak": kontak or "-",
            "status": status_text,
            "jenis_agenda": item.jenis_agenda,
            "id_jadwal_pelatihan": item.id_jadwal_pelatihan,
        })
    return {"status": True, "message": "Agenda berhasil dimuat", "data": event_list}


@router.get("/api/agenda", summary="Daftar Agenda untuk Control Room (Admin / Staff / Manajemen)")
def list_agenda(
    page: Optional[int] = 1,
    limit: Optional[int] = 500,
    search: Optional[str] = None,
    tgl_start: Optional[str] = None,
    tgl_end: Optional[str] = None,
    room_id: Optional[str] = None,
    jenis_id: Optional[str] = None,
    jenis_agenda: Optional[str] = None,
    status_filter: Optional[str] = None,
    db: Session = Depends(get_db),
    user=Depends(require_reservasi_analytics),
):
    query = db.query(Agenda)
    if search:
        query = query.filter(Agenda.agenda_nama.ilike(f"%{search}%"))
    status_val = jenis_id or jenis_agenda or status_filter
    if status_val not in (None, "", "null", "undefined"):
        try:
            query = query.filter(Agenda.jenis_agenda == int(status_val))
        except ValueError:
            pass
    if room_id not in (None, "", "null", "undefined"):
        query = query.filter(Agenda.agenda_tempat == str(room_id))

    effective_end_date = case(
        ((Agenda.tgl_selesai.isnot(None)) & (Agenda.tgl_selesai != ""), Agenda.tgl_selesai),
        else_=Agenda.tgl_agenda,
    )
    if tgl_start and tgl_start not in ("null", "undefined", ""):
        query = query.filter(effective_end_date >= tgl_start)
    if tgl_end and tgl_end not in ("null", "undefined", ""):
        query = query.filter(Agenda.tgl_agenda <= tgl_end)

    total = query.count()
    page_num = max(1, page or 1)
    limit_num = max(1, min(limit or 500, 5000))
    items = (
        query.order_by(Agenda.tgl_agenda.desc(), Agenda.agenda_id.desc())
        .offset((page_num - 1) * limit_num)
        .limit(limit_num)
        .all()
    )

    rooms = {str(r.room_id): r.room_nama for r in db.query(Room).all()}
    user_rows = db.query(User).join(Pegawai, User.id_pegawai == Pegawai.id_pegawai).all()
    users_by_id = {u.id_user: u.pegawai.nama_lengkap for u in user_rows if u.pegawai}
    users_by_nid = {str(u.username_nid): u.pegawai.nama_lengkap for u in user_rows if u.pegawai}

    data = []
    for item in items:
        raw_tempat = str(item.agenda_tempat or "").strip()
        if raw_tempat in rooms:
            room_name = rooms[raw_tempat]
        elif raw_tempat.isdigit():
            room_name = "Ruang Serbaguna TDC"
        else:
            room_name = raw_tempat or "-"

        pic_name = (item.agenda_pic_nama or "").strip()
        if not pic_name or pic_name == "-":
            pic_name = users_by_id.get(item.user_id, "-")
        elif pic_name in users_by_nid:
            pic_name = users_by_nid[pic_name]

        data.append({
            "agenda_id": item.agenda_id,
            "agenda_kode": item.agenda_kode or f"REV-{item.agenda_id}",
            "agenda_nama": item.agenda_nama,
            "agenda_detail": item.agenda_detail or "",
            "agenda_tempat": room_name,
            "room_id": str(item.agenda_tempat),
            "tgl_agenda": str(item.tgl_agenda),
            "tgl_selesai": str(item.tgl_selesai or item.tgl_agenda),
            "waktu": item.waktu or "08:00",
            "waktu_selesai": item.waktu_selesai or "17:00",
            "agenda_pic_nama": pic_name,
            "agenda_pic_kontak": item.agenda_pic_kontak or "-",
            "agenda_pic_email": item.agenda_pic_email or "-",
            "agenda_pic_nid": item.agenda_pic_nid or "-",
            "jenis_agenda": item.jenis_agenda,
            "id_jadwal_pelatihan": item.id_jadwal_pelatihan,
            "created_at": item.created_at.strftime("%Y-%m-%d %H:%M:%S") if item.created_at else None,
        })
    return {"status": True, "message": "Agenda berhasil dimuat", "data": data, "total": total, "page": page_num, "limit": limit_num}


@router.get("/api/agenda/my", summary="Daftar Reservasi Milik Pengguna Aktif")
def list_my_agendas(current_user: Dict[str, Any] = Depends(require_tdc_auth), db: Session = Depends(get_db)):
    uid = int(current_user.get("id_user") or current_user.get("user_id") or 0)
    nid = str(current_user.get("nid") or current_user.get("username") or "").strip()
    email = str(current_user.get("email_korporat") or current_user.get("email") or "").strip().lower()

    conditions = [Agenda.user_id == uid]
    if nid:
        conditions.append(func.upper(Agenda.agenda_pic_nid) == nid.upper())
    if email:
        conditions.append(func.lower(Agenda.agenda_pic_email) == email)

    items = db.query(Agenda).filter(or_(*conditions)).order_by(Agenda.created_at.desc(), Agenda.agenda_id.desc()).all()
    rooms = {str(r.room_id): r.room_nama for r in db.query(Room).all()}
    results = []
    for item in items:
        status_label = "Disetujui" if item.jenis_agenda == 1 else ("Ditolak" if item.jenis_agenda == 2 else "Menunggu Persetujuan")
        results.append({
            "agenda_id": item.agenda_id,
            "agenda_kode": item.agenda_kode or f"REV-{item.agenda_id}",
            "agenda_nama": item.agenda_nama,
            "agenda_detail": item.agenda_detail or "",
            "room_id": str(item.agenda_tempat),
            "room_nama": rooms.get(str(item.agenda_tempat), str(item.agenda_tempat)),
            "tgl_agenda": str(item.tgl_agenda),
            "tgl_selesai": str(item.tgl_selesai or item.tgl_agenda),
            "waktu": item.waktu or "08:00",
            "waktu_selesai": item.waktu_selesai or "17:00",
            "agenda_pic_nama": item.agenda_pic_nama or "-",
            "agenda_pic_kontak": item.agenda_pic_kontak or "-",
            "agenda_pic_email": item.agenda_pic_email or "-",
            "agenda_pic_nid": item.agenda_pic_nid or "-",
            "jenis_agenda": item.jenis_agenda,
            "status_label": status_label,
            "can_cancel": item.jenis_agenda == 0,
            "created_at": item.created_at.strftime("%Y-%m-%d %H:%M:%S") if item.created_at else None,
        })
    return {"status": True, "message": "Daftar reservasi Anda berhasil dimuat", "data": results}


@router.get("/api/reservasi/autofill", summary="Auto-Fill Identitas Pegawai dari SSO Monitoring")
def get_autofill_profile(current_user: Dict[str, Any] = Depends(require_tdc_auth), db: Session = Depends(get_db)):
    return {"status": True, "data": get_pegawai_autofill(db, current_user)}


@router.get("/api/reservasi/jadwal-bridge", summary="Daftar Jadwal Pelatihan Monitoring untuk Dialokasikan Ruangan TDC")
def get_jadwal_bridge(db: Session = Depends(get_db), user=Depends(require_reservasi_analytics)):
    return {"status": True, "data": list_jadwal_mingguan_with_room_status(db)}


@router.post("/api/reservasi/jadwal-bridge/sync", summary="Alokasikan & Sinkronkan Ruang TDC untuk Jadwal Pelatihan Monitoring")
def sync_jadwal_bridge(payload: JadwalBridgeSyncRequest, db: Session = Depends(get_db), user=Depends(require_reservasi_operator)):
    try:
        res = sync_jadwal_mingguan_to_agenda(
            db=db,
            id_jadwal=payload.id_jadwal,
            room_id=payload.room_id,
            waktu=payload.waktu or "08:00",
            waktu_selesai=payload.waktu_selesai or "16:30",
            current_user=user,
            tgl_agenda=payload.tgl_agenda,
            tgl_selesai=payload.tgl_selesai,
        )
        record_audit(
            "BRIDGE_JADWAL_RUANGAN",
            "JadwalPelatihan",
            str(payload.id_jadwal),
            f"Alokasi ruang ID {payload.room_id} ({res['agenda_kode']})",
            user,
            db=db,
        )
        db.commit()
        broadcast_event("agenda_updated", {"agenda_id": res["agenda_id"], "room_id": str(res["room_id"])})
        return {"status": True, "message": f"Jadwal pelatihan tersinkron ke {res['room_nama']} ({res['agenda_kode']}).", "data": res}
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err))


@router.get("/api/agenda/check-availability", summary="Periksa Ketersediaan & Bentrok Jadwal Ruangan")
def check_availability(
    room_id: str = Query(...),
    tgl_agenda: str = Query(...),
    tgl_selesai: Optional[str] = Query(None),
    waktu: Optional[str] = Query("08:00"),
    waktu_selesai: Optional[str] = Query("17:00"),
    exclude_id: Optional[int] = Query(None),
    db: Session = Depends(get_db),
):
    conflict = check_room_conflict(
        db=db,
        room_id=room_id,
        tgl_start=tgl_agenda,
        tgl_end=tgl_selesai or tgl_agenda,
        waktu_start=waktu or "08:00",
        waktu_end=waktu_selesai or "17:00",
        exclude_id=exclude_id,
    )
    if conflict:
        status_label = "Disetujui" if conflict.jenis_agenda == 1 else "Menunggu Persetujuan"
        return {
            "status": True,
            "available": False,
            "message": f"Bentrok jadwal! Ruangan ini sudah dipesan untuk '{conflict.agenda_nama}' ({conflict.waktu} - {conflict.waktu_selesai}) [Status: {status_label}].",
            "conflict": {
                "agenda_id": conflict.agenda_id,
                "agenda_nama": conflict.agenda_nama,
                "tgl_agenda": conflict.tgl_agenda,
                "tgl_selesai": conflict.tgl_selesai,
                "waktu": conflict.waktu,
                "waktu_selesai": conflict.waktu_selesai,
                "jenis_agenda": conflict.jenis_agenda,
                "pic_nama": conflict.agenda_pic_nama,
            },
        }
    return {"status": True, "available": True, "message": "Ruangan tersedia pada tanggal dan jam tersebut."}


def _lock_room_row(db: Session, room_id: str) -> None:
    if db.bind is not None and getattr(db.bind.dialect, "name", "") == "postgresql" and str(room_id or "").isdigit():
        db.query(Room).filter(Room.room_id == int(room_id)).with_for_update().first()


@router.get("/api/agenda/track", summary="Lacak Status Pengajuan Reservasi Publik")
def track_agenda(
    request: Request,
    query: str = Query(..., min_length=2),
    db: Session = Depends(get_db),
    current_user: Optional[Dict[str, Any]] = Depends(get_tdc_user_optional),
):
    ip = _safe_client_ip(request) or (request.client.host if request.client else "unknown") or "unknown"
    if ip != "testclient":
        allowed, _, _ = get_state_backend().check_and_increment_rate_limit(
            f"rl:track_agenda:{ip}", limit=30, window_seconds=60
        )
        if not allowed:
            raise HTTPException(status_code=429, detail="Terlalu banyak permintaan pelacakan. Coba lagi sebentar.")
    q = query.strip()
    if not q:
        raise HTTPException(status_code=400, detail="Kata kunci pencarian tidak boleh kosong")
    agendas = db.query(Agenda).filter(
        (Agenda.agenda_kode.ilike(f"%{q}%"))
        | (Agenda.agenda_pic_kontak.ilike(f"%{q}%"))
        | (Agenda.agenda_nama.ilike(f"%{q}%"))
        | (Agenda.agenda_pic_nama.ilike(f"%{q}%"))
    ).order_by(Agenda.created_at.desc(), Agenda.agenda_id.desc()).limit(10).all()
    rooms = {str(r.room_id): r.room_nama for r in db.query(Room).all()}
    role_lower = str((current_user or {}).get("role") or "").strip().lower()
    uid = (current_user or {}).get("id_user") or (current_user or {}).get("user_id")
    can_view_all_pii = role_lower in ("admin", "staff", "manajemen")
    results = []
    for item in agendas:
        if item.jenis_agenda == 1:
            st, sb, sd, sa = "Disetujui", "success", "Reservasi telah disetujui oleh tim TDC. Ruangan siap digunakan sesuai jadwal.", 3
        elif item.jenis_agenda == 2:
            st, sb, sd, sa = "Ditolak", "error", "Reservasi ditolak oleh pengelola TDC (bentrok jadwal atau pemeliharaan ruangan).", 3
        else:
            st, sb, sd, sa = "Menunggu Persetujuan", "warning", "Pengajuan reservasi telah diterima dan sedang menunggu verifikasi pengelola TDC.", 1
        is_owner = uid is not None and item.user_id == int(uid)
        reveal_pii = can_view_all_pii or is_owner
        results.append({
            "agenda_id": item.agenda_id,
            "agenda_kode": item.agenda_kode or f"REV-{item.agenda_id}",
            "agenda_nama": item.agenda_nama,
            "agenda_detail": item.agenda_detail or "",
            "room_nama": rooms.get(str(item.agenda_tempat), str(item.agenda_tempat)),
            "tgl_agenda": str(item.tgl_agenda),
            "tgl_selesai": str(item.tgl_selesai or item.tgl_agenda),
            "waktu": item.waktu or "08:00",
            "waktu_selesai": item.waktu_selesai or "17:00",
            "agenda_pic_nama": (item.agenda_pic_nama or "-") if reveal_pii else mask_name_partial(item.agenda_pic_nama),
            "agenda_pic_kontak": (item.agenda_pic_kontak or "-") if reveal_pii else mask_phone(item.agenda_pic_kontak),
            "agenda_pic_email": (item.agenda_pic_email or "-") if reveal_pii else mask_email(item.agenda_pic_email),
            "agenda_pic_nid": (item.agenda_pic_nid or "-") if reveal_pii else mask_nid(item.agenda_pic_nid),
            "jenis_agenda": item.jenis_agenda,
            "status_text": st,
            "status_badge": sb,
            "status_desc": sd,
            "step_active": sa,
            "created_at": item.created_at.strftime("%d %B %Y %H:%M WIB") if item.created_at else "-",
        })
    return {"status": True, "message": f"Ditemukan {len(results)} data reservasi" if results else "Data reservasi tidak ditemukan", "data": results}


@router.get("/api/agenda/matrix", summary="Matriks Ketersediaan Seluruh Ruangan per Jam")
def get_room_matrix(
    target_date: Optional[str] = Query(None),
    tgl: Optional[str] = Query(None),
    db: Session = Depends(get_db),
):
    effective_date = target_date if target_date and target_date not in ("null", "undefined", "") else tgl
    if not effective_date or effective_date in ("null", "undefined", ""):
        effective_date = datetime.now().strftime("%Y-%m-%d")
    target_date = effective_date
    operating_hours = ["08:00", "09:00", "10:00", "11:00", "12:00", "13:00", "14:00", "15:00", "16:00"]
    rooms = db.query(Room).order_by(Room.room_id.asc()).all()
    effective_end_date = case(
        ((Agenda.tgl_selesai.isnot(None)) & (Agenda.tgl_selesai != ""), Agenda.tgl_selesai),
        else_=Agenda.tgl_agenda,
    )
    agendas = db.query(Agenda).filter(
        Agenda.jenis_agenda.in_([0, 1]),
        Agenda.tgl_agenda <= target_date,
        effective_end_date >= target_date,
    ).all()

    matrix = []
    for r in rooms:
        room_agendas = [a for a in agendas if str(a.agenda_tempat) == str(r.room_id)]
        slots = []
        for h in operating_hours:
            h_int = int(h.split(":")[0])
            s_slot, e_slot = h_int * 60, (h_int + 1) * 60
            matched = None
            for ag in room_agendas:
                try:
                    sp = [int(p) for p in (ag.waktu or "08:00").strip()[:5].split(":")]
                    ep = [int(p) for p in (ag.waktu_selesai or "17:00").strip()[:5].split(":")]
                    sm = sp[0] * 60 + (sp[1] if len(sp) > 1 else 0)
                    em = max(sm + 1, ep[0] * 60 + (ep[1] if len(ep) > 1 else 0))
                    if sm < e_slot and em > s_slot:
                        matched = ag
                        break
                except Exception:
                    pass
            if matched:
                slots.append({
                    "hour": h,
                    "available": False,
                    "status_label": "Terisi" if matched.jenis_agenda == 1 else "Pending",
                    "agenda_id": matched.agenda_id,
                    "agenda_kode": matched.agenda_kode,
                    "agenda_nama": matched.agenda_nama,
                    "pic_nama": matched.agenda_pic_nama or "-",
                    "waktu_range": f"{matched.waktu} - {matched.waktu_selesai}",
                    "is_pending": matched.jenis_agenda == 0,
                })
            else:
                slots.append({
                    "hour": h,
                    "available": True,
                    "status_label": "Tersedia",
                    "agenda_nama": None,
                    "pic_nama": None,
                    "waktu_range": f"{h} - {h_int + 1:02d}:00",
                    "is_pending": False,
                })
        matrix.append({"room_id": r.room_id, "room_nama": r.room_nama, "room_kapasitas": r.room_kapasitas or "20 Orang", "slots": slots})
    return {"status": True, "date": target_date, "operating_hours": operating_hours, "data": matrix}


@router.post("/api/agenda/save", summary="Simpan Reservasi Baru")
@router.post("/api/home/agenda/save", summary="Simpan Pengajuan Reservasi Ruangan")
def save_agenda(
    payload: AgendaSaveRequest,
    background_tasks: BackgroundTasks,
    request: Request,
    db: Session = Depends(get_db),
    current_user=Depends(get_tdc_user_optional),
):
    if not current_user:
        ip = _safe_client_ip(request) or (request.client.host if request.client else "unknown") or "unknown"
        if ip != "testclient":
            allowed, _, _ = get_state_backend().check_and_increment_rate_limit(
                f"rl:guest_agenda:{ip}", limit=10, window_seconds=300
            )
            if not allowed:
                raise HTTPException(
                    status_code=429,
                    detail="Terlalu banyak pengajuan reservasi dari alamat IP ini. Silakan login atau tunggu 5 menit.",
                )
    tgl_awal = _extract_date(payload.tgl_agenda)
    if isinstance(payload.tgl_agenda, list) and len(payload.tgl_agenda) > 1 and not payload.tgl_selesai:
        tgl_akhir = str(payload.tgl_agenda[1])
    else:
        tgl_akhir = _extract_date(payload.tgl_selesai) or tgl_awal

    w_start = payload.waktu or "08:00"
    w_end = payload.waktu_selesai or "17:00"

    autofill = get_pegawai_autofill(db, current_user) if current_user else {}
    pic_nama_val = (payload.agenda_pic_nama or "").strip() or autofill.get("nama_lengkap", "")
    email_val = (payload.agenda_pic_email or "").strip() or autofill.get("email_korporat", "")
    pic_nid_val = (payload.agenda_pic_nid or "").strip() or (autofill.get("nid", "") if autofill.get("nid") != "ADMIN" else "")

    if not email_val:
        return {"status": False, "message": "Alamat email pemohon wajib diisi.", "data": {"agenda_pic_email": "Alamat email pemohon wajib diisi"}}
    if "@" not in email_val or "." not in email_val:
        return {"status": False, "message": "Format alamat email pemohon tidak valid.", "data": {"agenda_pic_email": "Format email tidak valid"}}

    _validate_datetime_range(tgl_awal, tgl_akhir, w_start, w_end)
    tempat_val = payload.agenda_tempat if payload.agenda_tempat is not None else (payload.room_id or "9")

    _lock_room_row(db, str(tempat_val))
    conflict = check_room_conflict(db=db, room_id=str(tempat_val), tgl_start=tgl_awal, tgl_end=tgl_akhir, waktu_start=w_start, waktu_end=w_end)
    if conflict:
        status_str = "Disetujui" if conflict.jenis_agenda == 1 else "Menunggu Persetujuan"
        return {
            "status": False,
            "message": f"Jadwal bentrok! Ruangan sudah terisi oleh kegiatan '{conflict.agenda_nama}' ({conflict.waktu} - {conflict.waktu_selesai}, {status_str}). Silakan pilih jam atau ruangan lain.",
            "conflict": {"agenda_id": conflict.agenda_id, "agenda_nama": conflict.agenda_nama},
        }

    today_str = datetime.now().strftime("%Y%m%d")
    max_id = db.query(func.max(Agenda.agenda_id)).scalar() or 0
    seq_num = max_id + 1
    agenda_kode = f"REV-{today_str}-{seq_num:04d}"
    while db.query(Agenda).filter(Agenda.agenda_kode == agenda_kode).first():
        seq_num += 1
        agenda_kode = f"REV-{today_str}-{seq_num:04d}"

    user_id = int(current_user.get("id_user") or current_user.get("user_id") or 0) if current_user else 0
    final_status = payload.jenis_agenda if (_can_operate(current_user) and payload.jenis_agenda is not None) else 0

    new_agenda = Agenda(
        agenda_kode=agenda_kode,
        agenda_nama=payload.agenda_nama.strip(),
        agenda_detail=(payload.agenda_detail or "").strip(),
        agenda_tempat=str(tempat_val),
        tgl_agenda=tgl_awal,
        tgl_selesai=tgl_akhir,
        waktu=w_start,
        waktu_selesai=w_end,
        agenda_pic_nama=pic_nama_val,
        agenda_pic_kontak=(payload.agenda_pic_kontak or "").strip(),
        agenda_pic_email=email_val,
        agenda_pic_nid=pic_nid_val,
        jenis_agenda=final_status,
        user_id=user_id,
    )
    db.add(new_agenda)
    db.commit()
    db.refresh(new_agenda)

    rooms = {str(r.room_id): r.room_nama for r in db.query(Room).all()}
    room_name = rooms.get(str(new_agenda.agenda_tempat), str(new_agenda.agenda_tempat))
    record_audit(
        "BUAT_RESERVASI",
        "Agenda",
        new_agenda.agenda_kode,
        f"Pengajuan reservasi '{new_agenda.agenda_nama}' di {room_name} ({new_agenda.tgl_agenda} s/d {new_agenda.tgl_selesai})",
        current_user or {"nama": pic_nama_val, "nid": pic_nid_val, "role": "pemohon"},
        db=db,
    )
    agenda_dict = {
        "agenda_id": new_agenda.agenda_id,
        "agenda_kode": new_agenda.agenda_kode,
        "agenda_nama": new_agenda.agenda_nama,
        "agenda_detail": new_agenda.agenda_detail,
        "agenda_tempat": new_agenda.agenda_tempat,
        "tgl_agenda": str(new_agenda.tgl_agenda),
        "tgl_selesai": str(new_agenda.tgl_selesai),
        "waktu": new_agenda.waktu,
        "waktu_selesai": new_agenda.waktu_selesai,
        "agenda_pic_nama": new_agenda.agenda_pic_nama,
        "agenda_pic_kontak": new_agenda.agenda_pic_kontak,
        "agenda_pic_email": new_agenda.agenda_pic_email,
        "agenda_pic_nid": new_agenda.agenda_pic_nid,
        "jenis_agenda": new_agenda.jenis_agenda,
    }
    if final_status == 0:
        background_tasks.add_task(send_reservation_received_notification, agenda_dict, room_name)
    elif final_status == 1:
        background_tasks.add_task(send_reservation_approved_notification, agenda_dict, room_name)

    broadcast_event("reservation_created", {
        "agenda_id": new_agenda.agenda_id,
        "agenda_kode": new_agenda.agenda_kode,
        "agenda_nama": new_agenda.agenda_nama,
        "agenda_tempat": str(new_agenda.agenda_tempat),
        "room_nama": room_name,
        "tgl_agenda": str(new_agenda.tgl_agenda),
        "tgl_selesai": str(new_agenda.tgl_selesai or new_agenda.tgl_agenda),
        "waktu": new_agenda.waktu,
        "waktu_selesai": new_agenda.waktu_selesai,
        "agenda_pic_nama": new_agenda.agenda_pic_nama,
        "jenis_agenda": new_agenda.jenis_agenda,
    })

    return {
        "status": True,
        "message": "Reservasi berhasil disimpan!" if final_status == 1 else "Reservasi berhasil diajukan! Menunggu persetujuan tim TDC.",
        "data": {**agenda_dict, "room_nama": room_name, "pic_nama": new_agenda.agenda_pic_nama, "pic_kontak": new_agenda.agenda_pic_kontak},
    }


@router.put("/api/agenda/update/{id}", summary="Perbarui Data Agenda")
def update_agenda(id: int, payload: AgendaUpdateRequest, db: Session = Depends(get_db), current_user: Dict[str, Any] = Depends(require_tdc_auth)):
    agenda = db.query(Agenda).filter(Agenda.agenda_id == id).first()
    if not agenda:
        raise HTTPException(status_code=404, detail="Agenda tidak ditemukan")

    is_op = _can_operate(current_user)
    if not is_op:
        if not _is_agenda_owner(agenda, current_user):
            raise HTTPException(status_code=403, detail="Anda tidak memiliki izin mengubah reservasi milik pengguna lain")
        if agenda.jenis_agenda != 0:
            raise HTTPException(status_code=403, detail="Reservasi yang sudah diproses hanya dapat diubah oleh Admin/Staff TDC")
        if payload.jenis_agenda is not None and payload.jenis_agenda != agenda.jenis_agenda:
            raise HTTPException(status_code=403, detail="Hanya Admin/Staff TDC yang dapat mengubah status persetujuan")

    target_room = str(payload.agenda_tempat) if payload.agenda_tempat is not None else agenda.agenda_tempat
    target_tgl_start = _extract_date(payload.tgl_agenda) if payload.tgl_agenda is not None else agenda.tgl_agenda
    target_tgl_end = _extract_date(payload.tgl_selesai) if payload.tgl_selesai is not None else (agenda.tgl_selesai or target_tgl_start)
    target_w_start = payload.waktu if payload.waktu is not None else (agenda.waktu or "08:00")
    target_w_end = payload.waktu_selesai if payload.waktu_selesai is not None else (agenda.waktu_selesai or "17:00")

    _validate_datetime_range(target_tgl_start, target_tgl_end, target_w_start, target_w_end)
    conflict = check_room_conflict(db=db, room_id=target_room, tgl_start=target_tgl_start, tgl_end=target_tgl_end, waktu_start=target_w_start, waktu_end=target_w_end, exclude_id=id)
    if conflict:
        return {"status": False, "message": f"Jadwal bentrok dengan '{conflict.agenda_nama}' ({conflict.waktu} - {conflict.waktu_selesai}).", "conflict": {"agenda_id": conflict.agenda_id, "agenda_nama": conflict.agenda_nama}}

    if payload.agenda_nama is not None:
        agenda.agenda_nama = payload.agenda_nama.strip()
    if payload.agenda_detail is not None:
        agenda.agenda_detail = payload.agenda_detail.strip()
    if payload.agenda_tempat is not None:
        agenda.agenda_tempat = str(payload.agenda_tempat)
    if payload.tgl_agenda is not None:
        agenda.tgl_agenda = target_tgl_start
    if payload.tgl_selesai is not None:
        agenda.tgl_selesai = target_tgl_end
    if payload.waktu is not None:
        agenda.waktu = target_w_start
    if payload.waktu_selesai is not None:
        agenda.waktu_selesai = target_w_end
    if payload.agenda_pic_nama is not None:
        agenda.agenda_pic_nama = payload.agenda_pic_nama.strip()
    if payload.agenda_pic_kontak is not None:
        agenda.agenda_pic_kontak = payload.agenda_pic_kontak.strip()
    if payload.agenda_pic_email is not None:
        agenda.agenda_pic_email = payload.agenda_pic_email.strip()
    if payload.agenda_pic_nid is not None:
        agenda.agenda_pic_nid = payload.agenda_pic_nid.strip()
    if is_op and payload.jenis_agenda is not None:
        agenda.jenis_agenda = payload.jenis_agenda

    record_audit(
        "UPDATE_RESERVASI",
        "Agenda",
        agenda.agenda_kode or str(agenda.agenda_id),
        f"Memperbarui agenda '{agenda.agenda_nama}'",
        current_user,
        db=db,
    )
    db.commit()
    broadcast_event("agenda_updated", {"agenda_id": agenda.agenda_id, "agenda_nama": agenda.agenda_nama, "agenda_tempat": str(agenda.agenda_tempat)})
    return {"status": True, "message": "Agenda berhasil diperbarui"}


@router.delete("/api/agenda/delete/{id}", summary="Hapus Agenda")
def delete_agenda(id: int, db: Session = Depends(get_db), current_user: Dict[str, Any] = Depends(require_tdc_auth)):
    agenda = db.query(Agenda).filter(Agenda.agenda_id == id).first()
    if not agenda:
        raise HTTPException(status_code=404, detail="Agenda tidak ditemukan")
    if not _can_operate(current_user):
        if not _is_agenda_owner(agenda, current_user):
            raise HTTPException(status_code=403, detail="Anda tidak memiliki izin membatalkan reservasi milik pengguna lain")
        if agenda.jenis_agenda != 0:
            raise HTTPException(status_code=403, detail="Hanya reservasi berstatus Menunggu yang dapat dibatalkan sendiri")
    room_id = str(agenda.agenda_tempat)
    record_audit(
        "BATAL_RESERVASI",
        "Agenda",
        agenda.agenda_kode or str(agenda.agenda_id),
        f"Membatalkan reservasi '{agenda.agenda_nama}' di ruang ID {room_id}",
        current_user,
        db=db,
    )
    db.delete(agenda)
    db.commit()
    broadcast_event("agenda_updated", {"agenda_id": id, "room_id": room_id, "deleted": True})
    return {"status": True, "message": "Agenda berhasil dihapus"}


@router.put("/api/agenda/setapprove/{id}", summary="Setujui Reservasi (Admin / Staff Operator)")
def approve_agenda(id: int, background_tasks: BackgroundTasks, payload: Optional[AgendaStatusUpdateRequest] = None, db: Session = Depends(get_db), current_user: Dict[str, Any] = Depends(require_reservasi_operator)):
    agenda = db.query(Agenda).filter(Agenda.agenda_id == id).first()
    if not agenda:
        raise HTTPException(status_code=404, detail="Agenda tidak ditemukan")

    target_room = str(payload.agenda_tempat) if (payload and payload.agenda_tempat is not None) else agenda.agenda_tempat
    target_tgl_start = _extract_date(payload.tgl_agenda) if (payload and payload.tgl_agenda is not None) else str(agenda.tgl_agenda)
    target_tgl_end = _extract_date(payload.tgl_selesai) if (payload and payload.tgl_selesai is not None) else str(agenda.tgl_selesai or target_tgl_start)
    target_w_start = payload.waktu if (payload and payload.waktu is not None) else (agenda.waktu or "08:00")
    target_w_end = payload.waktu_selesai if (payload and payload.waktu_selesai is not None) else (agenda.waktu_selesai or "17:00")

    _validate_datetime_range(target_tgl_start, target_tgl_end, target_w_start, target_w_end)
    _lock_room_row(db, str(target_room))
    conflict = check_room_conflict(db=db, room_id=target_room, tgl_start=target_tgl_start, tgl_end=target_tgl_end, waktu_start=target_w_start, waktu_end=target_w_end, exclude_id=id, only_approved=True)
    if conflict:
        return {"status": False, "message": f"Tidak dapat disetujui! Bentrok dengan '{conflict.agenda_nama}' ({conflict.waktu} - {conflict.waktu_selesai}).", "conflict": {"agenda_id": conflict.agenda_id, "agenda_nama": conflict.agenda_nama}}

    agenda.jenis_agenda = 1
    agenda.agenda_tempat = target_room
    agenda.tgl_agenda = target_tgl_start
    agenda.tgl_selesai = target_tgl_end
    agenda.waktu = target_w_start
    agenda.waktu_selesai = target_w_end
    record_audit("APPROVE_RESERVASI", "Agenda", agenda.agenda_kode or str(agenda.agenda_id), f"Disetujui ruang {target_room}", current_user, db=db)
    db.commit()
    db.refresh(agenda)

    rooms = {str(r.room_id): r.room_nama for r in db.query(Room).all()}
    room_name = rooms.get(str(agenda.agenda_tempat), str(agenda.agenda_tempat))
    agenda_dict = {
        "agenda_id": agenda.agenda_id, "agenda_kode": agenda.agenda_kode, "agenda_nama": agenda.agenda_nama,
        "tgl_agenda": str(agenda.tgl_agenda), "tgl_selesai": str(agenda.tgl_selesai),
        "waktu": agenda.waktu, "waktu_selesai": agenda.waktu_selesai,
        "agenda_pic_nama": agenda.agenda_pic_nama, "agenda_pic_email": agenda.agenda_pic_email,
    }
    background_tasks.add_task(send_reservation_approved_notification, agenda_dict, room_name)
    broadcast_event("reservation_approved", {"agenda_id": agenda.agenda_id, "agenda_kode": agenda.agenda_kode, "agenda_nama": agenda.agenda_nama, "agenda_tempat": str(agenda.agenda_tempat), "room_nama": room_name, "tgl_agenda": str(agenda.tgl_agenda), "waktu": agenda.waktu, "waktu_selesai": agenda.waktu_selesai, "jenis_agenda": 1})
    return {"status": True, "message": f"Reservasi '{agenda.agenda_nama}' berhasil disetujui dan notifikasi email telah dikirim."}


@router.put("/api/agenda/setreject/{id}", summary="Tolak Reservasi (Admin / Staff Operator)")
def reject_agenda(id: int, background_tasks: BackgroundTasks, payload: Optional[AgendaStatusUpdateRequest] = None, db: Session = Depends(get_db), current_user: Dict[str, Any] = Depends(require_reservasi_operator)):
    agenda = db.query(Agenda).filter(Agenda.agenda_id == id).first()
    if not agenda:
        raise HTTPException(status_code=404, detail="Agenda tidak ditemukan")
    agenda.jenis_agenda = 2
    reason = (payload.reason or "") if payload else ""
    record_audit("REJECT_RESERVASI", "Agenda", agenda.agenda_kode or str(agenda.agenda_id), f"Ditolak. {reason}".strip(), current_user, db=db)
    db.commit()
    db.refresh(agenda)

    rooms = {str(r.room_id): r.room_nama for r in db.query(Room).all()}
    room_name = rooms.get(str(agenda.agenda_tempat), str(agenda.agenda_tempat))
    agenda_dict = {"agenda_id": agenda.agenda_id, "agenda_kode": agenda.agenda_kode, "agenda_nama": agenda.agenda_nama, "agenda_pic_nama": agenda.agenda_pic_nama, "agenda_pic_email": agenda.agenda_pic_email}
    background_tasks.add_task(send_reservation_rejected_notification, agenda_dict, room_name, reason)
    broadcast_event("reservation_rejected", {"agenda_id": agenda.agenda_id, "agenda_kode": agenda.agenda_kode, "agenda_nama": agenda.agenda_nama, "agenda_tempat": str(agenda.agenda_tempat), "room_nama": room_name, "jenis_agenda": 2})
    return {"status": True, "message": f"Reservasi '{agenda.agenda_nama}' telah ditolak dan email pemberitahuan telah dikirim."}


def _build_excel_workbook(agendas, rooms):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Daftar Reservasi TDC"
    header_fill = PatternFill(start_color="072440", end_color="072440", fill_type="solid")
    header_font = Font(name="IBM Plex Sans", size=11, bold=True, color="FFFFFF")
    data_font = Font(name="IBM Plex Sans", size=10)
    thin_border = Border(left=Side(style="thin", color="D8E0EA"), right=Side(style="thin", color="D8E0EA"), top=Side(style="thin", color="D8E0EA"), bottom=Side(style="thin", color="D8E0EA"))

    headers = ["No", "Kode Agenda", "Nama Agenda / Kegiatan", "Ruangan", "Tgl Mulai", "Tgl Selesai", "Waktu", "PIC", "Kontak", "Status"]
    ws.append(headers)
    for col_num in range(1, len(headers) + 1):
        c = ws.cell(row=1, column=col_num)
        c.fill, c.font, c.alignment = header_fill, header_font, Alignment(horizontal="center", vertical="center")

    for idx, item in enumerate(agendas, 1):
        if isinstance(item, dict):
            aid = item.get("agenda_id", "")
            kode = item.get("agenda_kode") or f"REV-{aid}"
            nama = item.get("agenda_nama", "")
            tempat = str(item.get("agenda_tempat") or item.get("room_id") or "")
            rname = rooms.get(tempat, tempat)
            tm, ts = str(item.get("tgl_agenda") or ""), str(item.get("tgl_selesai") or item.get("tgl_agenda") or "")
            wkt = f"{item.get('waktu') or '08:00'} - {item.get('waktu_selesai') or '17:00'}"
            pic = item.get("agenda_pic_nama") or item.get("pic_nama") or "-"
            knt = item.get("agenda_pic_kontak") or item.get("pic_kontak") or "-"
            j = item.get("jenis_agenda", 0)
        else:
            kode, nama = item.agenda_kode or f"REV-{item.agenda_id}", item.agenda_nama
            rname = rooms.get(str(item.agenda_tempat), str(item.agenda_tempat))
            tm, ts = str(item.tgl_agenda), str(item.tgl_selesai or item.tgl_agenda)
            wkt = f"{item.waktu or '08:00'} - {item.waktu_selesai or '17:00'}"
            pic, knt, j = item.agenda_pic_nama or "-", item.agenda_pic_kontak or "-", item.jenis_agenda
        st = "Menunggu" if j == 0 else ("Disetujui" if j == 1 else "Ditolak")
        row = [idx, kode, nama, rname, tm, ts, wkt, pic, knt, st]
        ws.append(row)
        for ci in range(1, len(row) + 1):
            c = ws.cell(row=idx + 1, column=ci)
            c.font, c.border = data_font, thin_border
            if ci in [1, 2, 5, 6, 7, 9, 10]:
                c.alignment = Alignment(horizontal="center")

    for col in ws.columns:
        max_len = max(len(str(cell.value or "")) for cell in col)
        ws.column_dimensions[col[0].column_letter].width = max(max_len + 3, 12)
    return wb


@router.post("/api/excel/exporttoexcel")
def export_excel_ajax(payload: Optional[ExcelExportRequest] = None, db: Session = Depends(get_db), current_user=Depends(require_reservasi_analytics)):
    rooms = {str(r.room_id): r.room_nama for r in db.query(Room).all()}
    selected_data = []
    if payload and payload.data:
        raw = payload.data
        if isinstance(raw, str):
            try:
                selected_data = json.loads(raw)
            except Exception:
                selected_data = []
        elif isinstance(raw, list):
            selected_data = raw
    agendas = selected_data if selected_data else db.query(Agenda).order_by(Agenda.tgl_agenda.desc()).all()
    wb = _build_excel_workbook(agendas, rooms)
    os.makedirs(EXPORT_DIR, exist_ok=True)
    filename = f"Laporan_Reservasi_TDC_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
    wb.save(os.path.join(EXPORT_DIR, filename))
    return {"status": True, "message": "File excel berhasil diexport", "data": {"url": f"/api/excel/download/{filename}", "filename": filename}}


@router.get("/api/excel/download/{filename}")
def download_excel(filename: str, current_user=Depends(require_reservasi_analytics)):
    safe_name = os.path.basename(filename or "")
    if not safe_name or safe_name != filename or not safe_name.lower().endswith(".xlsx"):
        raise HTTPException(status_code=400, detail="Nama berkas Excel tidak valid")
    export_root = os.path.realpath(EXPORT_DIR)
    filepath = os.path.realpath(os.path.join(export_root, safe_name))
    if not filepath.startswith(export_root + os.sep) or not os.path.exists(filepath):
        raise HTTPException(status_code=404, detail="Berkas tidak ditemukan")
    return FileResponse(filepath, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", filename=safe_name)


@router.get("/api/excel/exporttoexcel")
def export_to_excel_direct(db: Session = Depends(get_db), current_user=Depends(require_reservasi_analytics)):
    agendas = db.query(Agenda).order_by(Agenda.tgl_agenda.desc()).all()
    rooms = {str(r.room_id): r.room_nama for r in db.query(Room).all()}
    wb = _build_excel_workbook(agendas, rooms)
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    filename = f"Laporan_Reservasi_Ruangan_TDC_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
    return StreamingResponse(buf, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", headers={"Content-Disposition": f"attachment; filename={filename}"})
