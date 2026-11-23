import io
import os
import json
import secrets
from datetime import datetime, timedelta, timezone
from typing import Dict, Any, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, BackgroundTasks, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import String, case, func, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

from config.database import get_db
from config.timeutil import WIB, now_wib, today_wib
from models import User, Pegawai, JadwalPelatihanMingguan
from models.tdc_reservasi import Agenda, PresensiPeserta, Room
from services.crypto_service import mask_email, mask_name_partial, mask_nid, mask_phone
from services.export_security import (
    MAX_EXPORT_ROWS,
    build_content_disposition,
    make_write_only_cell,
)
from services.state_backend import get_state_backend
from services.task_queue_backend import get_task_queue_backend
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
    send_reservation_admin_new_booking_notification,
)
from services.reservasi.realtime import broadcast_event
from services.reservasi.bridge_service import (
    get_pegawai_autofill,
    list_jadwal_mingguan_with_room_status,
    sync_jadwal_mingguan_to_agenda,
)
from services.reservasi.presensi_service import (
    delete_agenda_presensi_cascade,
    ensure_agenda_presensi_token,
    evaluate_presensi_gate,
    get_batch_presensi_counts,
    get_presensi_url,
    parse_room_capacity,
)
from services.reservasi.room_meta import COLOR_PALETTE, ROOM_COLOR_MAP, infer_room_defaults, serialize_room

router = APIRouter(tags=["Manajemen TDC - Agenda & Reservasi"])


def generate_agenda_kode(prefix: str = "REV") -> str:
    """Generator kode agenda tahan balapan (UUID hex pendek 6-digit harian, bebas `max(id)+1`)."""
    return f"{prefix}-{today_wib().strftime('%Y%m%d')}-{secrets.token_hex(3).upper()}"


def _resolve_room_id_fk(db: Session, tempat_val: Any) -> Optional[int]:
    raw = str(tempat_val or "").strip()
    if raw.isdigit():
        rid = int(raw)
        if db.query(Room.room_id).filter(Room.room_id == rid).first():
            return rid
    return None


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
    presensi_wajib_foto: Optional[bool] = None
    estimasi_peserta: Optional[Any] = None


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
    presensi_wajib_foto: Optional[bool] = None
    estimasi_peserta: Optional[Any] = None


class AgendaStatusUpdateRequest(BaseModel):
    jenis_agenda: Optional[int] = None
    agenda_tempat: Optional[Any] = None
    tgl_agenda: Optional[Any] = None
    tgl_selesai: Optional[Any] = None
    waktu: Optional[str] = None
    waktu_selesai: Optional[str] = None
    reason: Optional[str] = ""
    presensi_wajib_foto: Optional[bool] = None
    estimasi_peserta: Optional[Any] = None


def _normalize_estimasi_peserta(raw_val: Any) -> Optional[int]:
    """Validasi opsional estimasi jumlah peserta (1..2000); tolak <= 0 atau > 2000 dengan HTTP 400."""
    if raw_val is None:
        return None
    if isinstance(raw_val, str):
        stripped = raw_val.strip()
        if not stripped:
            return None
        raw_val = stripped
    if isinstance(raw_val, bool):
        raise HTTPException(status_code=400, detail="Estimasi jumlah peserta harus berupa angka bulat antara 1 hingga 2000.")
    try:
        val = int(raw_val)
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="Estimasi jumlah peserta harus berupa angka bulat antara 1 hingga 2000.")
    if val < 1 or val > 2000:
        raise HTTPException(status_code=400, detail="Estimasi jumlah peserta harus antara 1 hingga 2000 orang.")
    return val


class ExcelExportRequest(BaseModel):
    data: Optional[Any] = None


class JadwalBridgeSyncRequest(BaseModel):
    id_jadwal: int
    room_id: int
    waktu: Optional[str] = "08:00"
    waktu_selesai: Optional[str] = "16:30"
    tgl_agenda: Optional[str] = None
    tgl_selesai: Optional[str] = None


# Pemetaan warna fallback disimpan di services/reservasi/room_meta.py (`ROOM_COLOR_MAP`, `COLOR_PALETTE`)


def _can_operate(user: Optional[Dict[str, Any]]) -> bool:
    if not user:
        return False
    if "can_approve_reservasi" in user and user["can_approve_reservasi"] is not None:
        return bool(user["can_approve_reservasi"])
    return user.get("reservasi_role") in ("admin", "staff")


def _can_view_internal_agenda(user: Optional[Dict[str, Any]]) -> bool:
    if not user:
        return False
    res_role = str(user.get("reservasi_role") or "").strip().lower()
    if res_role in ("admin", "staff", "manajemen"):
        return True
    return bool(user.get("can_approve_reservasi") or user.get("can_access_dashboard"))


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


def _parse_hhmm_to_minutes(raw: str, label: str = "waktu") -> int:
    s = (raw or "").strip()
    if not s or ":" not in s:
        raise HTTPException(status_code=400, detail=f"Format {label} tidak valid (wajib HH:MM)")
    parts = s.split(":")
    if len(parts) < 2:
        raise HTTPException(status_code=400, detail=f"Format {label} tidak valid (wajib HH:MM)")
    try:
        hh = int(parts[0])
        mm = int(parts[1])
    except ValueError:
        raise HTTPException(status_code=400, detail=f"Format {label} tidak valid (wajib HH:MM)")
    if not (0 <= hh <= 23 and 0 <= mm <= 59):
        raise HTTPException(status_code=400, detail=f"Nilai {label} di luar rentang 00:00–23:59")
    return hh * 60 + mm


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

    ws_min = _parse_hhmm_to_minutes(w_start, "waktu mulai")
    we_min = _parse_hhmm_to_minutes(w_end, "waktu selesai")
    if we_min <= ws_min:
        raise HTTPException(status_code=400, detail="Waktu selesai kegiatan harus lebih besar dari waktu mulai")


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
    if not room_id or not str(room_id).strip():
        raise HTTPException(status_code=400, detail="ID ruangan wajib diisi.")
    if not tgl_start:
        raise HTTPException(status_code=400, detail="Tanggal mulai kegiatan wajib diisi.")

    _validate_datetime_range(tgl_start, tgl_end, w_start, w_end)
    d_start_req = datetime.strptime(tgl_start, "%Y-%m-%d").date()
    d_end_req = datetime.strptime(tgl_end, "%Y-%m-%d").date()
    t_start_req = _parse_hhmm_to_minutes(w_start, "waktu mulai")
    t_end_req = _parse_hhmm_to_minutes(w_end, "waktu selesai")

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
            d_s_it = datetime.strptime(it_s_date, "%Y-%m-%d").date()
            d_e_it = datetime.strptime(it_e_date, "%Y-%m-%d").date()
            sp = [int(p) for p in it_ws.split(":")[:2]]
            ep = [int(p) for p in it_we.split(":")[:2]]
            t_s_it = sp[0] * 60 + sp[1]
            t_e_it = max(t_s_it + 1, ep[0] * 60 + ep[1])
            if d_start_req <= d_e_it and d_end_req >= d_s_it:
                if t_start_req < t_e_it and t_end_req > t_s_it:
                    return item
        except Exception:
            continue
    return None


@router.get("/api/display/agenda", summary="Data Kalender Interaktif")
def display_agenda(
    tgl_start: Optional[str] = Query(None, description="Batas awal kalender YYYY-MM-DD (default -180 hari WIB)"),
    tgl_end: Optional[str] = Query(None, description="Batas akhir kalender YYYY-MM-DD (default +10 tahun WIB)"),
    db: Session = Depends(get_db),
):
    # Portal jadwal publik hanya menampilkan agenda yang sudah disetujui (jenis_agenda == 1) dalam rentang bounded
    today_d = today_wib()
    eff_start = (tgl_start or "").strip() or (today_d - timedelta(days=180)).isoformat()
    eff_end = (tgl_end or "").strip() or (today_d + timedelta(days=365 * 10)).isoformat()
    effective_end_date = case(
        ((Agenda.tgl_selesai.isnot(None)) & (Agenda.tgl_selesai != ""), Agenda.tgl_selesai),
        else_=Agenda.tgl_agenda,
    )
    agendas = (
        db.query(Agenda)
        .filter(
            Agenda.jenis_agenda == 1,
            Agenda.tgl_agenda <= eff_end,
            effective_end_date >= eff_start,
        )
        .order_by(Agenda.tgl_agenda.asc())
        .limit(1000)
        .all()
    )
    room_rows = db.query(Room).order_by(Room.room_id.asc()).all()
    rooms_meta = {str(r.room_id): serialize_room(r, idx=i) for i, r in enumerate(room_rows)}
    event_list = []
    for idx, item in enumerate(agendas):
        room_key = str(item.agenda_tempat)
        rm_meta = rooms_meta.get(room_key)
        room_name = rm_meta["room_nama"] if rm_meta else room_key
        start_date = str(item.tgl_agenda).strip()
        end_date = str(item.tgl_selesai).strip() if item.tgl_selesai else start_date
        start_time = str(item.waktu or "08:00").strip()
        end_time = str(item.waktu_selesai or "17:00").strip()

        # Warna berbasis ruangan dari DB (jika disetujui), atau warna status untuk pending/rejected
        room_color = (
            rm_meta["room_warna"]
            if rm_meta and rm_meta.get("room_warna")
            else ROOM_COLOR_MAP.get(room_key, COLOR_PALETTE[idx % len(COLOR_PALETTE)])
        )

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
            "places": room_name,
            "room": room_name,
            "room_id": rm_meta["room_id"] if rm_meta else None,
            "room_warna": room_color,
            "date_range": date_range_str,
            "pic_nama": pic,
            "status": status_text,
            "jenis_agenda": item.jenis_agenda,
        })
    return {"status": True, "message": "Agenda berhasil dimuat", "data": event_list}


@router.get("/api/agenda", summary="Daftar Agenda untuk Control Room (Admin / Staff / Manajemen)")
def list_agenda(
    request: Request,
    page: int = Query(1, ge=1),
    limit: Optional[int] = Query(50, ge=1),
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
    # Clamp diam-diam ke [1, 200] agar pemanggil legacy (?limit=1000) tidak menerima 422
    limit_num = min(200, max(1, int(limit or 50)))

    pres_subq = (
        db.query(
            PresensiPeserta.agenda_id.label("p_aid"),
            func.count(PresensiPeserta.presensi_id).label("p_cnt"),
            func.coalesce(func.sum(case((PresensiPeserta.has_foto == 1, 1), else_=0)), 0).label("p_foto"),
        )
        .group_by(PresensiPeserta.agenda_id)
        .subquery()
    )

    joined_rows = (
        query.outerjoin(
            Room,
            (Room.room_id == Agenda.room_id) | (func.cast(Room.room_id, String) == Agenda.agenda_tempat),
        )
        .outerjoin(
            JadwalPelatihanMingguan,
            JadwalPelatihanMingguan.id_jadwal == Agenda.id_jadwal_pelatihan,
        )
        .outerjoin(pres_subq, pres_subq.c.p_aid == Agenda.agenda_id)
        .outerjoin(User, User.id_user == Agenda.user_id)
        .outerjoin(Pegawai, Pegawai.id_pegawai == User.id_pegawai)
        .with_entities(
            Agenda,
            Room.room_nama,
            Room.room_kapasitas,
            JadwalPelatihanMingguan.estimasi_peserta,
            pres_subq.c.p_cnt,
            pres_subq.c.p_foto,
            Pegawai.nama_lengkap,
        )
        .order_by(Agenda.tgl_agenda.desc(), Agenda.agenda_id.desc())
        .offset((page_num - 1) * limit_num)
        .limit(limit_num)
        .all()
    )

    # Resolusi nama PIC hanya jika ada agenda legacy yang menulis NID di kolom agenda_pic_nama
    nid_cands = {
        (row[0].agenda_pic_nama or "").strip().upper()
        for row in joined_rows
        if (row[0].agenda_pic_nama or "").strip() not in ("", "-")
        and len((row[0].agenda_pic_nama or "").strip()) <= 20
        and " " not in (row[0].agenda_pic_nama or "").strip()
    }
    users_by_nid: Dict[str, str] = {}
    if nid_cands:
        for unid, pname in (
            db.query(User.username_nid, Pegawai.nama_lengkap)
            .join(Pegawai, User.id_pegawai == Pegawai.id_pegawai)
            .filter(User.username_nid.in_(list(nid_cands)))
            .all()
        ):
            if unid and pname:
                users_by_nid[str(unid).upper()] = pname

    base_url = str(request.base_url).rstrip("/")
    today_ref = today_wib()

    data = []
    for item, rm_nama, rm_kap, bridge_est, p_cnt, p_foto, user_peg_nama in joined_rows:
        raw_tempat = str(item.agenda_tempat or "").strip()
        if rm_nama:
            room_name = rm_nama
        elif raw_tempat.isdigit():
            room_name = "Ruang Serbaguna TDC"
        else:
            room_name = raw_tempat or "-"

        pic_name = (item.agenda_pic_nama or "").strip()
        if not pic_name or pic_name == "-":
            pic_name = user_peg_nama or "-"
        elif pic_name.upper() in users_by_nid:
            pic_name = users_by_nid[pic_name.upper()]

        has_active_token = item.jenis_agenda == 1 and bool(item.presensi_token)
        gate_info = evaluate_presensi_gate(item, ref_date=today_ref)
        direct_est = getattr(item, "estimasi_peserta", None)
        eff_estimasi = (
            int(direct_est)
            if (direct_est is not None and int(direct_est) > 0)
            else (int(bridge_est) if (bridge_est is not None and int(bridge_est) > 0) else None)
        )
        data.append({
            "agenda_id": item.agenda_id,
            "agenda_kode": item.agenda_kode or f"REV-{item.agenda_id}",
            "agenda_nama": item.agenda_nama,
            "agenda_detail": item.agenda_detail or "",
            "agenda_tempat": room_name,
            "room_id": str(item.agenda_tempat),
            "room_kapasitas_num": parse_room_capacity(rm_kap) if rm_kap else None,
            "estimasi_peserta": eff_estimasi,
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
            "presensi_token": item.presensi_token if has_active_token else None,
            "presensi_url": get_presensi_url(item.presensi_token, base_url=base_url) if has_active_token else None,
            "presensi_wajib_foto": bool(item.presensi_wajib_foto),
            "presensi_count": int(p_cnt or 0),
            "presensi_foto_count": int(p_foto or 0),
            "gate_status": gate_info["gate_status"],
            "gate_message": gate_info["gate_message"],
            "created_at": item.created_at.strftime("%Y-%m-%d %H:%M:%S") if item.created_at else None,
        })
    pages = (total + limit_num - 1) // limit_num if total else 1
    return {
        "status": True,
        "message": "Agenda berhasil dimuat",
        "data": data,
        "total": total,
        "page": page_num,
        "limit": limit_num,
        "pages": pages,
        "has_more": (page_num * limit_num) < total,
    }


@router.get("/api/agenda/my", summary="Daftar Reservasi Milik Pengguna Aktif")
def list_my_agendas(request: Request, current_user: Dict[str, Any] = Depends(require_tdc_auth), db: Session = Depends(get_db)):
    uid = int(current_user.get("id_user") or current_user.get("user_id") or 0)
    nid = str(current_user.get("nid") or current_user.get("username") or "").strip()
    email = str(current_user.get("email_korporat") or current_user.get("email") or "").strip().lower()

    conditions = [Agenda.user_id == uid]
    if nid:
        conditions.append(Agenda.agenda_pic_nid == nid.upper())
    if email:
        conditions.append(Agenda.agenda_pic_email == email)

    items = db.query(Agenda).filter(or_(*conditions)).order_by(Agenda.created_at.desc(), Agenda.agenda_id.desc()).all()
    rooms = {str(r.room_id): r.room_nama for r in db.query(Room).all()}
    presensi_counts = get_batch_presensi_counts(db, [it.agenda_id for it in items])
    base_url = str(request.base_url).rstrip("/")
    results = []
    for item in items:
        status_label = "Disetujui" if item.jenis_agenda == 1 else ("Ditolak" if item.jenis_agenda == 2 else "Menunggu Persetujuan")
        has_active_token = item.jenis_agenda == 1 and bool(item.presensi_token)
        p_meta = presensi_counts.get(item.agenda_id, {})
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
            "estimasi_peserta": item.estimasi_peserta,
            "status_label": status_label,
            "can_cancel": item.jenis_agenda == 0,
            "presensi_token": item.presensi_token if has_active_token else None,
            "presensi_url": get_presensi_url(item.presensi_token, base_url=base_url) if has_active_token else None,
            "presensi_wajib_foto": bool(item.presensi_wajib_foto),
            "presensi_count": int(p_meta.get("presensi_count", 0)),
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
    current_user: Optional[Dict[str, Any]] = Depends(get_tdc_user_optional),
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
        can_see_pending_detail = _can_view_internal_agenda(current_user) or _is_agenda_owner(conflict, current_user)
        if conflict.jenis_agenda == 0 and not can_see_pending_detail:
            safe_nama = "Kegiatan dalam antrian persetujuan"
            safe_pic = mask_name_partial(conflict.agenda_pic_nama)
        else:
            safe_nama = conflict.agenda_nama
            safe_pic = conflict.agenda_pic_nama
        return {
            "status": True,
            "available": False,
            "message": f"Bentrok jadwal! Ruangan ini sudah dipesan untuk '{safe_nama}' ({conflict.waktu} - {conflict.waktu_selesai}) [Status: {status_label}].",
            "conflict": {
                "agenda_id": conflict.agenda_id,
                "agenda_nama": safe_nama,
                "tgl_agenda": conflict.tgl_agenda,
                "tgl_selesai": conflict.tgl_selesai,
                "waktu": conflict.waktu,
                "waktu_selesai": conflict.waktu_selesai,
                "jenis_agenda": conflict.jenis_agenda,
                "pic_nama": safe_pic,
            },
        }
    return {"status": True, "available": True, "message": "Ruangan tersedia pada tanggal dan jam tersebut."}


def _lock_room_row(db: Session, room_id: str) -> None:
    if db.bind is not None and getattr(db.bind.dialect, "name", "") == "postgresql" and str(room_id or "").isdigit():
        db.query(Room).filter(Room.room_id == int(room_id)).with_for_update().first()


def _format_created_wib(dt: Optional[datetime]) -> str:
    if dt is None:
        return "-"
    if dt.tzinfo is None:
        aware = dt.replace(tzinfo=timezone.utc).astimezone(WIB)
    else:
        aware = dt.astimezone(WIB)
    return aware.strftime("%d %B %Y %H:%M WIB")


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

    can_view_all_pii = _can_view_internal_agenda(current_user)
    if can_view_all_pii:
        agendas = (
            db.query(Agenda)
            .filter(
                (Agenda.agenda_kode.ilike(f"%{q}%"))
                | (Agenda.agenda_pic_kontak.ilike(f"%{q}%"))
                | (Agenda.agenda_nama.ilike(f"%{q}%"))
                | (Agenda.agenda_pic_nama.ilike(f"%{q}%"))
            )
            .order_by(Agenda.created_at.desc(), Agenda.agenda_id.desc())
            .limit(10)
            .all()
        )
    elif current_user:
        # Pengguna terautentikasi non-operator: cocok kode persis ATAU pencarian milik sendiri saja
        uid = int(current_user.get("id_user") or current_user.get("user_id") or 0)
        nid = str(current_user.get("nid") or current_user.get("username") or "").strip()
        email = str(current_user.get("email_korporat") or current_user.get("email") or "").strip().lower()
        owner_conds = [Agenda.user_id == uid]
        if nid:
            owner_conds.append(Agenda.agenda_pic_nid == nid.upper())
        if email:
            owner_conds.append(Agenda.agenda_pic_email == email)
        q_upper = q.upper()
        agendas = (
            db.query(Agenda)
            .filter(
                (Agenda.agenda_kode == q_upper)
                | (
                    or_(*owner_conds)
                    & (
                        (Agenda.agenda_kode.ilike(f"%{q}%"))
                        | (Agenda.agenda_nama.ilike(f"%{q}%"))
                    )
                )
            )
            .order_by(Agenda.created_at.desc(), Agenda.agenda_id.desc())
            .limit(10)
            .all()
        )
    else:
        # Anonim (F-19): wajib kode reservasi persis — nonaktifkan wildcard ilike HP/PIC/judul
        agendas = (
            db.query(Agenda)
            .filter(Agenda.agenda_kode == q.upper())
            .order_by(Agenda.created_at.desc(), Agenda.agenda_id.desc())
            .limit(10)
            .all()
        )

    rooms = {str(r.room_id): r.room_nama for r in db.query(Room).all()}
    base_url = str(request.base_url).rstrip("/")
    results = []
    for item in agendas:
        if item.jenis_agenda == 1:
            st, sb, sd, sa = "Disetujui", "success", "Reservasi telah disetujui oleh tim TDC. Ruangan siap digunakan sesuai jadwal.", 3
        elif item.jenis_agenda == 2:
            st, sb, sd, sa = "Ditolak", "error", "Reservasi ditolak oleh pengelola TDC (bentrok jadwal atau pemeliharaan ruangan).", 3
        else:
            st, sb, sd, sa = "Menunggu Persetujuan", "warning", "Pengajuan reservasi telah diterima dan sedang menunggu verifikasi pengelola TDC.", 1
        is_owner = _is_agenda_owner(item, current_user)
        reveal_pii = bool(can_view_all_pii or is_owner)
        item_kode = item.agenda_kode or f"REV-{item.agenda_id}"
        # F-05: presensi_token & presensi_url TIDAK PERNAH diekspos ke anonim (hanya pemilik/operator terautentikasi)
        can_expose_presensi = (item.jenis_agenda == 1) and bool(item.presensi_token) and reveal_pii
        results.append({
            "agenda_id": item.agenda_id,
            "agenda_kode": item_kode,
            "agenda_nama": item.agenda_nama,
            "agenda_detail": (item.agenda_detail or "") if reveal_pii else "",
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
            "estimasi_peserta": item.estimasi_peserta,
            "status_text": st,
            "status_badge": sb,
            "status_desc": sd,
            "step_active": sa,
            "presensi_token": item.presensi_token if can_expose_presensi else None,
            "presensi_url": get_presensi_url(item.presensi_token, base_url=base_url) if can_expose_presensi else None,
            "presensi_locked_hint": bool(item.jenis_agenda == 1 and not can_expose_presensi),
            "created_at": _format_created_wib(item.created_at),
        })
    return {"status": True, "message": f"Ditemukan {len(results)} data reservasi" if results else "Data reservasi tidak ditemukan", "data": results}


@router.get("/api/agenda/matrix", summary="Matriks Ketersediaan Seluruh Ruangan per Jam")
def get_room_matrix(
    target_date: Optional[str] = Query(None),
    tgl: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: Optional[Dict[str, Any]] = Depends(get_tdc_user_optional),
):
    effective_date = target_date if target_date and target_date not in ("null", "undefined", "") else tgl
    if not effective_date or effective_date in ("null", "undefined", ""):
        effective_date = today_wib().isoformat()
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

    is_internal = _can_view_internal_agenda(current_user)
    matrix = []
    for idx, r in enumerate(rooms):
        rm_meta = serialize_room(r, idx=idx)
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
                can_see_code = is_internal or _is_agenda_owner(matched, current_user)
                is_pending = matched.jenis_agenda == 0
                slot_obj: Dict[str, Any] = {
                    "hour": h,
                    "available": False,
                    "status_label": "Terisi" if matched.jenis_agenda == 1 else "Pending",
                    "agenda_id": matched.agenda_id,
                    "agenda_nama": (
                        "Kegiatan dalam antrian persetujuan"
                        if (is_pending and not can_see_code)
                        else matched.agenda_nama
                    ),
                    "pic_nama": (
                        mask_name_partial(matched.agenda_pic_nama)
                        if (is_pending and not can_see_code)
                        else (matched.agenda_pic_nama or "-")
                    ),
                    "waktu_range": f"{matched.waktu} - {matched.waktu_selesai}",
                    "is_pending": is_pending,
                }
                if can_see_code:
                    slot_obj["agenda_kode"] = matched.agenda_kode
                slots.append(slot_obj)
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
        matrix.append({
            "room_id": r.room_id,
            "room_nama": r.room_nama,
            "room_kapasitas": r.room_kapasitas or "20 Orang",
            "room_lantai": rm_meta["room_lantai"],
            "room_kategori": rm_meta["room_kategori"],
            "room_lokasi": rm_meta["room_lokasi"],
            "room_gambar": rm_meta["room_gambar"],
            "room_warna": rm_meta["room_warna"],
            "slots": slots,
        })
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

    user_id = int(current_user.get("id_user") or current_user.get("user_id") or 0) if current_user else 0
    final_status = payload.jenis_agenda if (_can_operate(current_user) and payload.jenis_agenda is not None) else 0
    wajib_foto_flag = 1 if (_can_operate(current_user) and payload.presensi_wajib_foto) else 0
    estimasi_val = _normalize_estimasi_peserta(payload.estimasi_peserta)
    room_fk_id = _resolve_room_id_fk(db, tempat_val)

    new_agenda = None
    for _attempt in range(5):
        agenda_kode = generate_agenda_kode("REV")
        cand = Agenda(
            agenda_kode=agenda_kode,
            agenda_nama=payload.agenda_nama.strip(),
            agenda_detail=(payload.agenda_detail or "").strip(),
            agenda_tempat=str(tempat_val),
            room_id=room_fk_id,
            tgl_agenda=tgl_awal,
            tgl_selesai=tgl_akhir,
            waktu=w_start,
            waktu_selesai=w_end,
            agenda_pic_nama=pic_nama_val,
            agenda_pic_kontak=(payload.agenda_pic_kontak or "").strip(),
            agenda_pic_email=email_val,
            agenda_pic_nid=pic_nid_val,
            jenis_agenda=final_status,
            presensi_wajib_foto=wajib_foto_flag,
            estimasi_peserta=estimasi_val,
            user_id=user_id,
        )
        if final_status == 1:
            ensure_agenda_presensi_token(cand, db)
        try:
            with db.begin_nested():
                db.add(cand)
                db.flush()
            new_agenda = cand
            break
        except IntegrityError:
            if _attempt == 4:
                raise HTTPException(status_code=409, detail="Gagal menghasilkan kode reservasi unik. Silakan coba kembali.")

    rooms = {str(r.room_id): r.room_nama for r in db.query(Room).all()}
    room_name = rooms.get(str(new_agenda.agenda_tempat), str(new_agenda.agenda_tempat))
    record_audit(
        "BUAT_RESERVASI",
        "Agenda",
        new_agenda.agenda_kode,
        f"Pengajuan reservasi '{new_agenda.agenda_nama}' di {room_name} ({new_agenda.tgl_agenda} s/d {new_agenda.tgl_selesai})",
        current_user or {"nama": pic_nama_val, "nid": pic_nid_val, "role": "pemohon"},
        request=request,
        db=db,
    )
    db.commit()
    db.refresh(new_agenda)
    base_url = str(request.base_url).rstrip("/")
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
        "estimasi_peserta": new_agenda.estimasi_peserta,
        "presensi_token": new_agenda.presensi_token if final_status == 1 else None,
        "presensi_url": get_presensi_url(new_agenda.presensi_token, base_url=base_url) if (final_status == 1 and new_agenda.presensi_token) else None,
        "presensi_wajib_foto": bool(new_agenda.presensi_wajib_foto),
    }
    queue = get_task_queue_backend()
    owner_uid = current_user.get("id_user") if current_user else None
    if final_status == 0:
        queue.enqueue(
            send_reservation_received_notification,
            agenda_dict,
            room_name,
            background_tasks=background_tasks,
            task_name="email_reservation_received",
            owner_user_id=owner_uid,
        )
        queue.enqueue(
            send_reservation_admin_new_booking_notification,
            agenda_dict,
            room_name,
            background_tasks=background_tasks,
            task_name="email_reservation_admin_notify",
            owner_user_id=owner_uid,
        )
    elif final_status == 1:
        queue.enqueue(
            send_reservation_approved_notification,
            agenda_dict,
            room_name,
            background_tasks=background_tasks,
            task_name="email_reservation_approved",
            owner_user_id=owner_uid,
        )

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
    target_status = payload.jenis_agenda if (is_op and payload.jenis_agenda is not None) else agenda.jenis_agenda
    if target_status != 2:
        _lock_room_row(db, str(target_room))
        conflict = check_room_conflict(
            db=db,
            room_id=target_room,
            tgl_start=target_tgl_start,
            tgl_end=target_tgl_end,
            waktu_start=target_w_start,
            waktu_end=target_w_end,
            exclude_id=id,
        )
        if conflict:
            return {"status": False, "message": f"Jadwal bentrok dengan '{conflict.agenda_nama}' ({conflict.waktu} - {conflict.waktu_selesai}).", "conflict": {"agenda_id": conflict.agenda_id, "agenda_nama": conflict.agenda_nama}}

    if payload.agenda_nama is not None:
        agenda.agenda_nama = payload.agenda_nama.strip()
    if payload.agenda_detail is not None:
        agenda.agenda_detail = payload.agenda_detail.strip()
    if payload.agenda_tempat is not None:
        agenda.agenda_tempat = str(payload.agenda_tempat)
        agenda.room_id = _resolve_room_id_fk(db, payload.agenda_tempat)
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
    if is_op and payload.presensi_wajib_foto is not None:
        agenda.presensi_wajib_foto = 1 if payload.presensi_wajib_foto else 0
    fields_set = payload.model_fields_set
    if "estimasi_peserta" in fields_set or payload.estimasi_peserta is not None:
        agenda.estimasi_peserta = _normalize_estimasi_peserta(payload.estimasi_peserta)
    if is_op and agenda.jenis_agenda == 1:
        ensure_agenda_presensi_token(agenda, db)

    record_audit(
        "UPDATE_RESERVASI",
        "Agenda",
        agenda.agenda_kode or str(agenda.agenda_id),
        f"Memperbarui agenda '{agenda.agenda_nama}'",
        current_user,
        db=db,
    )
    db.commit()
    db.refresh(agenda)
    broadcast_event("agenda_updated", {"agenda_id": agenda.agenda_id, "agenda_nama": agenda.agenda_nama, "agenda_tempat": str(agenda.agenda_tempat)})
    return {
        "status": True,
        "message": "Agenda berhasil diperbarui",
        "estimasi_peserta": agenda.estimasi_peserta,
        "presensi_token": agenda.presensi_token if agenda.jenis_agenda == 1 else None,
        "presensi_url": get_presensi_url(agenda.presensi_token) if (agenda.jenis_agenda == 1 and agenda.presensi_token) else None,
    }


@router.delete("/api/agenda/delete/{id}", summary="Hapus Agenda")
def delete_agenda(
    id: int,
    force: bool = Query(False),
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_tdc_auth),
):
    agenda = db.query(Agenda).filter(Agenda.agenda_id == id).first()
    if not agenda:
        raise HTTPException(status_code=404, detail="Agenda tidak ditemukan")
    is_op = _can_operate(current_user)
    if not is_op:
        if not _is_agenda_owner(agenda, current_user):
            raise HTTPException(status_code=403, detail="Anda tidak memiliki izin membatalkan reservasi milik pengguna lain")
        if agenda.jenis_agenda != 0:
            raise HTTPException(status_code=403, detail="Hanya reservasi berstatus Menunggu yang dapat dibatalkan sendiri")

    presensi_cnt = db.query(PresensiPeserta).filter(PresensiPeserta.agenda_id == id).count()
    cascade_note = ""
    if presensi_cnt > 0:
        if not force:
            raise HTTPException(
                status_code=409,
                detail=f"Agenda ini memiliki {presensi_cnt} data presensi peserta. Unduh paket handoff terlebih dahulu atau konfirmasi hapus paksa (force=1).",
            )
        if not is_op:
            raise HTTPException(status_code=403, detail="Hanya Admin/Staff TDC yang dapat melakukan hapus paksa agenda ber-presensi.")
        cas = delete_agenda_presensi_cascade(db, id)
        cascade_note = f" (hapus paksa: {cas['deleted_records']} presensi & {cas['deleted_media']} foto turut dibersihkan)"

    room_id = str(agenda.agenda_tempat)
    record_audit(
        "BATAL_RESERVASI",
        "Agenda",
        agenda.agenda_kode or str(agenda.agenda_id),
        f"Membatalkan reservasi '{agenda.agenda_nama}' di ruang ID {room_id}{cascade_note}",
        current_user,
        db=db,
    )
    db.delete(agenda)
    db.commit()
    broadcast_event("agenda_updated", {"agenda_id": id, "room_id": room_id, "deleted": True})
    return {"status": True, "message": "Agenda berhasil dihapus"}


@router.put("/api/agenda/setapprove/{id}", summary="Setujui Reservasi (Admin / Staff Operator)")
def approve_agenda(id: int, request: Request, background_tasks: BackgroundTasks, payload: Optional[AgendaStatusUpdateRequest] = None, db: Session = Depends(get_db), current_user: Dict[str, Any] = Depends(require_reservasi_operator)):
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
    agenda.room_id = _resolve_room_id_fk(db, target_room)
    agenda.tgl_agenda = target_tgl_start
    agenda.tgl_selesai = target_tgl_end
    agenda.waktu = target_w_start
    agenda.waktu_selesai = target_w_end
    if payload and payload.presensi_wajib_foto is not None:
        agenda.presensi_wajib_foto = 1 if payload.presensi_wajib_foto else 0
    if payload is not None:
        ap_fields = payload.model_fields_set
        if "estimasi_peserta" in ap_fields or payload.estimasi_peserta is not None:
            agenda.estimasi_peserta = _normalize_estimasi_peserta(payload.estimasi_peserta)
    ensure_agenda_presensi_token(agenda, db)
    record_audit("APPROVE_RESERVASI", "Agenda", agenda.agenda_kode or str(agenda.agenda_id), f"Disetujui ruang {target_room}", current_user, db=db)
    db.commit()
    db.refresh(agenda)

    rooms = {str(r.room_id): r.room_nama for r in db.query(Room).all()}
    room_name = rooms.get(str(agenda.agenda_tempat), str(agenda.agenda_tempat))
    base_url = str(request.base_url).rstrip("/")
    presensi_url = get_presensi_url(agenda.presensi_token, base_url=base_url)
    agenda_dict = {
        "agenda_id": agenda.agenda_id, "agenda_kode": agenda.agenda_kode, "agenda_nama": agenda.agenda_nama,
        "tgl_agenda": str(agenda.tgl_agenda), "tgl_selesai": str(agenda.tgl_selesai),
        "waktu": agenda.waktu, "waktu_selesai": agenda.waktu_selesai,
        "agenda_pic_nama": agenda.agenda_pic_nama, "agenda_pic_email": agenda.agenda_pic_email,
        "presensi_token": agenda.presensi_token,
        "presensi_wajib_foto": bool(agenda.presensi_wajib_foto),
        "estimasi_peserta": agenda.estimasi_peserta,
    }
    get_task_queue_backend().enqueue(
        send_reservation_approved_notification,
        agenda_dict,
        room_name,
        background_tasks=background_tasks,
        task_name="email_reservation_approved",
        owner_user_id=current_user.get("id_user"),
    )
    broadcast_event("reservation_approved", {"agenda_id": agenda.agenda_id, "agenda_kode": agenda.agenda_kode, "agenda_nama": agenda.agenda_nama, "agenda_tempat": str(agenda.agenda_tempat), "room_nama": room_name, "tgl_agenda": str(agenda.tgl_agenda), "waktu": agenda.waktu, "waktu_selesai": agenda.waktu_selesai, "jenis_agenda": 1, "presensi_token": agenda.presensi_token})
    return {
        "status": True,
        "message": f"Reservasi '{agenda.agenda_nama}' berhasil disetujui dan notifikasi email telah dikirim.",
        "presensi_token": agenda.presensi_token,
        "presensi_url": presensi_url,
        "presensi_wajib_foto": bool(agenda.presensi_wajib_foto),
        "estimasi_peserta": agenda.estimasi_peserta,
    }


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
    get_task_queue_backend().enqueue(
        send_reservation_rejected_notification,
        agenda_dict,
        room_name,
        reason,
        background_tasks=background_tasks,
        task_name="email_reservation_rejected",
        owner_user_id=current_user.get("id_user"),
    )
    broadcast_event("reservation_rejected", {"agenda_id": agenda.agenda_id, "agenda_kode": agenda.agenda_kode, "agenda_nama": agenda.agenda_nama, "agenda_tempat": str(agenda.agenda_tempat), "room_nama": room_name, "jenis_agenda": 2})
    return {"status": True, "message": f"Reservasi '{agenda.agenda_nama}' telah ditolak dan email pemberitahuan telah dikirim."}


def _build_excel_workbook(agendas, rooms):
    wb = openpyxl.Workbook(write_only=True)
    ws = wb.create_sheet(title="Daftar Reservasi TDC")
    header_fill = PatternFill(start_color="072440", end_color="072440", fill_type="solid")
    header_font = Font(name="IBM Plex Sans", size=11, bold=True, color="FFFFFF")
    data_font = Font(name="IBM Plex Sans", size=10)
    center_align = Alignment(horizontal="center", vertical="center")
    thin_border = Border(
        left=Side(style="thin", color="D8E0EA"),
        right=Side(style="thin", color="D8E0EA"),
        top=Side(style="thin", color="D8E0EA"),
        bottom=Side(style="thin", color="D8E0EA"),
    )

    headers = ["No", "Kode Agenda", "Nama Agenda / Kegiatan", "Ruangan", "Tgl Mulai", "Tgl Selesai", "Waktu", "PIC", "Kontak", "Status"]
    widths = [6, 18, 36, 24, 14, 14, 18, 24, 18, 16]
    for col_num, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(col_num)].width = w

    ws.append([
        make_write_only_cell(ws, h, font=header_font, fill=header_fill, alignment=center_align)
        for h in headers
    ])

    for idx, item in enumerate(list(agendas)[:MAX_EXPORT_ROWS], 1):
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
        ws.append([
            make_write_only_cell(
                ws,
                val,
                font=data_font,
                border=thin_border,
                alignment=center_align if ci in (1, 2, 5, 6, 7, 9, 10) else None,
            )
            for ci, val in enumerate(row, start=1)
        ])

    return wb


def _stream_excel_response(agendas, rooms, filename: str) -> StreamingResponse:
    wb = _build_excel_workbook(agendas, rooms)
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return StreamingResponse(
        buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": build_content_disposition(filename),
            "Cache-Control": "no-store",
        },
    )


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
    agendas = selected_data if selected_data else db.query(Agenda).order_by(Agenda.tgl_agenda.desc()).limit(MAX_EXPORT_ROWS).all()
    filename = f"Laporan_Reservasi_TDC_{now_wib().strftime('%Y%m%d_%H%M%S')}.xlsx"
    return _stream_excel_response(agendas, rooms, filename)


@router.get("/api/excel/exporttoexcel")
def export_to_excel_direct(db: Session = Depends(get_db), current_user=Depends(require_reservasi_analytics)):
    agendas = db.query(Agenda).order_by(Agenda.tgl_agenda.desc()).limit(MAX_EXPORT_ROWS).all()
    rooms = {str(r.room_id): r.room_nama for r in db.query(Room).all()}
    filename = f"Laporan_Reservasi_Ruangan_TDC_{now_wib().strftime('%Y%m%d_%H%M%S')}.xlsx"
    return _stream_excel_response(agendas, rooms, filename)


_SIGNAGE_DAYS_ID = ("Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu")
_SIGNAGE_MONTHS_ID = (
    "", "Januari", "Februari", "Maret", "April", "Mei", "Juni",
    "Juli", "Agustus", "September", "Oktober", "November", "Desember",
)
_SIGNAGE_GATE_LABELS = {
    "open": "Dibuka Hari Ini",
    "upcoming": "Belum Dibuka",
    "closed": "Ditutup",
    "inactive": "Tidak Aktif",
}


def _safe_hhmm_minutes(raw: Optional[str], default_min: int) -> int:
    s = str(raw or "").strip()
    if ":" not in s:
        return default_min
    try:
        parts = s.split(":")
        hh = int(parts[0])
        mm = int(parts[1])
        if 0 <= hh <= 23 and 0 <= mm <= 59:
            return hh * 60 + mm
    except (ValueError, IndexError):
        pass
    return default_min


def _classify_signage_time_status(waktu_start: Optional[str], waktu_end: Optional[str], now_minutes: int) -> str:
    start_min = _safe_hhmm_minutes(waktu_start, 8 * 60)
    end_min = max(start_min + 1, _safe_hhmm_minutes(waktu_end, 17 * 60))
    if start_min <= now_minutes < end_min:
        return "ongoing"
    if now_minutes < start_min:
        if (start_min - now_minutes) <= 60:
            return "upcoming_soon"
        return "upcoming"
    return "finished"


def _serialize_signage_room(room_obj: Optional[Room], agenda: Agenda) -> Dict[str, Any]:
    if room_obj is not None:
        rm = serialize_room(room_obj)
        return {
            "room_id": rm["room_id"],
            "room_nama": rm["room_nama"],
            "room_lantai": rm["room_lantai"],
            "room_lokasi": rm["room_lokasi"],
            "room_kapasitas": rm["room_kapasitas"],
            "room_kategori": rm["room_kategori"],
            "room_warna": rm["room_warna"],
            "room_fasilitas": rm["room_fasilitas"],
        }
    raw_tempat = str(agenda.agenda_tempat or "").strip()
    fallback_name = "Ruang Serbaguna TDC" if (not raw_tempat or raw_tempat.isdigit()) else raw_tempat
    defaults = infer_room_defaults(None, fallback_name)
    return {
        "room_id": agenda.room_id,
        "room_nama": fallback_name,
        "room_lantai": defaults["room_lantai"],
        "room_lokasi": defaults["room_lokasi"],
        "room_kapasitas": "20",
        "room_kategori": defaults["room_kategori"],
        "room_warna": defaults["room_warna"],
        "room_fasilitas": defaults["room_fasilitas"],
    }


@router.get("/api/reservasi/signage/today", summary="Jadwal Kegiatan Hari Ini untuk Layar TV Lobi (Tanpa PII Sensitif)")
def get_signage_today(
    db: Session = Depends(get_db),
    current_user=Depends(require_reservasi_analytics),
):
    now_dt = now_wib()
    today_dt = now_dt.date()
    today_str = today_dt.isoformat()
    now_minutes = now_dt.hour * 60 + now_dt.minute
    today_label = f"{_SIGNAGE_DAYS_ID[today_dt.weekday()]}, {today_dt.day} {_SIGNAGE_MONTHS_ID[today_dt.month]} {today_dt.year}"
    server_time_wib = now_dt.strftime("%H:%M:%S WIB")

    effective_end_date = case(
        ((Agenda.tgl_selesai.isnot(None)) & (Agenda.tgl_selesai != ""), Agenda.tgl_selesai),
        else_=Agenda.tgl_agenda,
    )

    pres_agg = (
        db.query(
            PresensiPeserta.agenda_id.label("agenda_id"),
            func.count(PresensiPeserta.presensi_id).label("total_hadir"),
            func.coalesce(
                func.sum(case((PresensiPeserta.tgl_presensi == today_str, 1), else_=0)),
                0,
            ).label("hadir_hari_ini"),
        )
        .group_by(PresensiPeserta.agenda_id)
        .subquery()
    )

    today_rows = (
        db.query(
            Agenda,
            Room,
            pres_agg.c.total_hadir,
            pres_agg.c.hadir_hari_ini,
        )
        .outerjoin(
            Room,
            (Room.room_id == Agenda.room_id) | (func.cast(Room.room_id, String) == Agenda.agenda_tempat),
        )
        .outerjoin(pres_agg, pres_agg.c.agenda_id == Agenda.agenda_id)
        .filter(
            Agenda.jenis_agenda == 1,
            Agenda.tgl_agenda <= today_str,
            effective_end_date >= today_str,
        )
        .order_by(Agenda.waktu.asc(), Agenda.agenda_id.asc())
        .limit(100)
        .all()
    )

    items = []
    summary = {"total": 0, "ongoing": 0, "upcoming_soon": 0, "upcoming": 0, "finished": 0}
    priority_order = {"ongoing": 0, "upcoming_soon": 1, "upcoming": 2, "finished": 3}

    for ag, rm_obj, total_hadir, hadir_hari_ini in today_rows:
        time_status = _classify_signage_time_status(ag.waktu, ag.waktu_selesai, now_minutes)
        summary["total"] += 1
        summary[time_status] += 1

        token = (ag.presensi_token or "").strip()
        has_token = bool(token)
        gate = evaluate_presensi_gate(ag, ref_date=today_dt)
        gate_status = gate.get("gate_status", "open")
        pic_name = str(ag.agenda_pic_nama or "").strip()
        if not pic_name or pic_name == "-":
            pic_name = "Sekretariat TDC"

        items.append({
            "agenda_id": ag.agenda_id,
            "agenda_kode": ag.agenda_kode or f"REV-{ag.agenda_id}",
            "agenda_nama": ag.agenda_nama,
            "agenda_detail": ag.agenda_detail or "",
            "tgl_agenda": str(ag.tgl_agenda or ""),
            "tgl_selesai": str(ag.tgl_selesai or ag.tgl_agenda or ""),
            "waktu": (ag.waktu or "08:00")[:5],
            "waktu_selesai": (ag.waktu_selesai or "17:00")[:5],
            "agenda_pic_nama": pic_name,
            "estimasi_peserta": ag.estimasi_peserta,
            "room": _serialize_signage_room(rm_obj, ag),
            "presensi": {
                "has_token": has_token,
                "gate_status": gate_status,
                "gate_label": _SIGNAGE_GATE_LABELS.get(gate_status, "Tidak Aktif"),
                "wajib_foto": bool(int(ag.presensi_wajib_foto or 0)),
                "qr_image_url": f"/api/reservasi/presensi/{ag.agenda_id}/qr.png" if has_token else "",
                "presensi_path": f"/presensi/{token}" if has_token else "",
                "hadir_hari_ini": int(hadir_hari_ini or 0),
                "total_hadir": int(total_hadir or 0),
            },
            "time_status": time_status,
        })

    items.sort(key=lambda it: (priority_order.get(it["time_status"], 9), _safe_hhmm_minutes(it["waktu"], 480), it["agenda_id"]))

    next_rows = (
        db.query(Agenda, Room)
        .outerjoin(
            Room,
            (Room.room_id == Agenda.room_id) | (func.cast(Room.room_id, String) == Agenda.agenda_tempat),
        )
        .filter(
            Agenda.jenis_agenda == 1,
            Agenda.tgl_agenda > today_str,
        )
        .order_by(Agenda.tgl_agenda.asc(), Agenda.waktu.asc(), Agenda.agenda_id.asc())
        .limit(3)
        .all()
    )
    next_upcoming = []
    for ag, rm_obj in next_rows:
        pic_name = str(ag.agenda_pic_nama or "").strip() or "Sekretariat TDC"
        next_upcoming.append({
            "agenda_id": ag.agenda_id,
            "agenda_kode": ag.agenda_kode or f"REV-{ag.agenda_id}",
            "agenda_nama": ag.agenda_nama,
            "tgl_agenda": str(ag.tgl_agenda or ""),
            "tgl_selesai": str(ag.tgl_selesai or ag.tgl_agenda or ""),
            "waktu": (ag.waktu or "08:00")[:5],
            "waktu_selesai": (ag.waktu_selesai or "17:00")[:5],
            "agenda_pic_nama": pic_name,
            "room": _serialize_signage_room(rm_obj, ag),
        })

    return {
        "status": True,
        "today_wib": today_str,
        "today_label": today_label,
        "server_time_wib": server_time_wib,
        "summary": summary,
        "items": items,
        "next_upcoming": next_upcoming,
    }
