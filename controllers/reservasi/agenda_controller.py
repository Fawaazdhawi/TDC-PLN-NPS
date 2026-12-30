# ============================================================================
# KATEGORI        : BACKEND CONTROLLER - AGENDA, RESERVASI & LAYAR TV SIGNAGE
# FUNGSI          : Kalender/matriks ruangan, pengajuan & approval reservasi
#                   anti-bentrok, lacak tiket, bridge pelatihan, ekspor Excel
#                   3-sheet dinamis, dan API jadwal lobi TV Signage tanpa PII.
# CARI            : [CARI: agenda reservasi, bentrok ruangan, approval agenda, ekspor ruangan excel, layar TV, signage today]
# TITIK UBAH UTAMA: check_room_conflict, save_agenda, approve_agenda, _build_room_management_excel_workbook, _resolve_room_report_range_suffix, export_rooms_excel, get_signage_today
# ============================================================================

import io
import os
import json
import re
import secrets
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from typing import Dict, Any, List, Optional, Sequence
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
from controllers.reservasi.dashboard_controller import (
    FULL_DAYS_ID,
    compute_room_and_period_analytics,
    resolve_agenda_room_key,
)
from models import User, Pegawai, JadwalPelatihanMingguan
from models.tdc_reservasi import Agenda, PresensiPeserta, Room
from services.crypto_service import mask_email, mask_name_partial, mask_nid, mask_phone
from services.export_security import (
    MAX_EXPORT_ROWS,
    build_content_disposition,
    make_write_only_cell,
    sanitize_spreadsheet_cell,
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
    kategori_pemohon: Optional[str] = "INTERNAL"
    agenda_pic_instansi: Optional[str] = ""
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
    kategori_pemohon: Optional[str] = None
    agenda_pic_instansi: Optional[str] = None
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
    kategori_pemohon: Optional[str] = None
    agenda_pic_instansi: Optional[str] = None


def _normalize_kategori_pemohon(raw_val: Optional[str]) -> str:
    if isinstance(raw_val, str) and raw_val.strip().upper() == "EKSTERNAL":
        return "EKSTERNAL"
    return "INTERNAL"


def _normalize_pic_instansi(raw_val: Optional[str]) -> Optional[str]:
    cleaned = str(raw_val or "").strip()
    return cleaned[:150] if cleaned else None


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


def _check_start_in_past(tgl_start: str, waktu_start: str) -> Optional[str]:
    """Kembalikan pesan error Bahasa Indonesia jika tanggal/jam mulai sudah lewat (WIB), atau None jika masih valid."""
    tgl_clean = (tgl_start or "").strip()
    w_clean = (waktu_start or "08:00").strip()
    d_start = datetime.strptime(tgl_clean, "%Y-%m-%d").date()
    ws_min = _parse_hhmm_to_minutes(w_clean, "waktu mulai")

    now_dt = now_wib()
    now_date = now_dt.date()
    now_min = now_dt.hour * 60 + now_dt.minute
    if d_start < now_date:
        return (
            f"Tanggal mulai ({tgl_clean}) sudah berlalu. "
            "Reservasi hanya dapat diajukan untuk waktu yang akan datang (WIB)."
        )
    if d_start == now_date and ws_min <= now_min:
        return (
            f"Jam mulai ({w_clean} WIB) pada hari ini sudah lewat "
            f"(saat ini pukul {now_dt.strftime('%H:%M')} WIB). "
            "Silakan pilih jam yang lebih akhir atau tanggal berikutnya."
        )
    return None


def _validate_not_in_past(tgl_start: str, waktu_start: str) -> None:
    msg = _check_start_in_past(tgl_start, waktu_start)
    if msg:
        raise HTTPException(status_code=400, detail=msg)


# Memeriksa tumpang tindih tanggal dan jam pemakaian ruangan terhadap agenda aktif/pending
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
    current_user: Optional[Dict[str, Any]] = Depends(get_tdc_user_optional),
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
        elif item.jenis_agenda == 3:
            status_text = "Dibatalkan"
            color = "#64748B"
        else:
            status_text = "Selesai"
            color = "#475569"

        try:
            d_start = datetime.strptime(start_date, "%Y-%m-%d").strftime("%d/%m/%Y")
            d_end = datetime.strptime(end_date, "%Y-%m-%d").strftime("%d/%m/%Y")
            date_range_str = f"{d_start} - {d_end} {start_time} - {end_time}"
        except Exception:
            date_range_str = f"{start_date} - {end_date} {start_time} - {end_time}"

        can_view_pic = _can_operate(current_user)
        ev_item: Dict[str, Any] = {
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
            "status": status_text,
            "jenis_agenda": item.jenis_agenda,
        }
        # PIC & kontak WhatsApp khusus admin/staff pengelola (disimpan utuh di DB)
        if can_view_pic:
            ev_item["pic_nama"] = item.agenda_pic_nama or "-"
            ev_item["pic_kontak"] = item.agenda_pic_kontak or "-"
        event_list.append(ev_item)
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
            "kategori_pemohon": (item.kategori_pemohon or "INTERNAL").upper(),
            "agenda_pic_instansi": item.agenda_pic_instansi or "",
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


def _agenda_status_label(jenis: Any) -> str:
    val = int(jenis or 0)
    if val == 1:
        return "Disetujui"
    if val == 2:
        return "Ditolak"
    if val == 3:
        return "Dibatalkan"
    return "Menunggu Persetujuan"


_AUDIT_CREATE_RE = re.compile(
    r"Pengajuan reservasi '(.+?)' di (.+?) \((\d{4}-\d{2}-\d{2})(?:\s+s/d\s+(\d{4}-\d{2}-\d{2}))?\)",
    re.IGNORECASE,
)


def _recover_deleted_bookings_from_audit(
    db: Session,
    *,
    uid: int,
    nid: str,
    existing_codes: set,
) -> List[Dict[str, Any]]:
    """
    Memulihkan riwayat reservasi milik pengguna yang pernah ter-hard-delete sebelum
    fitur soft-cancel (`jenis_agenda=3`) aktif, langsung dari `public.audit_log`.
    """
    from models import AuditLog

    conds = []
    if uid > 0:
        conds.append(AuditLog.id_user == uid)
    if nid:
        conds.append(func.upper(AuditLog.nid) == nid.upper())
    if not conds:
        return []

    create_logs = (
        db.query(AuditLog)
        .filter(
            AuditLog.entitas == "Agenda",
            AuditLog.aksi == "BUAT_RESERVASI",
            or_(*conds),
        )
        .order_by(AuditLog.waktu.desc(), AuditLog.id_audit.desc())
        .limit(100)
        .all()
    )
    missing_by_code: Dict[str, Any] = {}
    for lg in create_logs:
        kode = str(lg.entitas_id or "").strip().upper()
        if not kode or kode in existing_codes or kode in missing_by_code:
            continue
        missing_by_code[kode] = lg

    if not missing_by_code:
        return []

    lifecycle_logs = (
        db.query(AuditLog)
        .filter(
            AuditLog.entitas == "Agenda",
            AuditLog.entitas_id.in_(list(missing_by_code.keys())),
        )
        .order_by(AuditLog.waktu.asc(), AuditLog.id_audit.asc())
        .all()
    )
    events_by_code: Dict[str, List[Any]] = defaultdict(list)
    for ev in lifecycle_logs:
        events_by_code[str(ev.entitas_id or "").strip().upper()].append(ev)

    recovered: List[Dict[str, Any]] = []
    for idx, (kode, cr) in enumerate(missing_by_code.items(), start=1):
        detail_txt = str(cr.rincian or "")
        m = _AUDIT_CREATE_RE.search(detail_txt)
        nama_ag = m.group(1).strip() if m else f"Reservasi {kode}"
        room_nm = m.group(2).strip() if m else "-"
        tgl_s = m.group(3) if m else (cr.waktu.strftime("%Y-%m-%d") if cr.waktu else "-")
        tgl_e = m.group(4) if (m and m.group(4)) else tgl_s

        evs = events_by_code.get(kode, [])
        status_code = 3
        status_label = "Dibatalkan"
        notes: List[str] = []
        for ev in evs:
            aksi = str(ev.aksi or "").upper()
            aktor = str(ev.nid or "Admin").strip()
            if aksi == "APPROVE_RESERVASI":
                status_code = 1
                status_label = "Disetujui"
                notes.append(f"Sempat disetujui ({aktor})")
            elif aksi == "REJECT_RESERVASI":
                status_code = 2
                status_label = "Ditolak"
                notes.append(f"Ditolak ({aktor})")
            elif aksi in ("BATAL_RESERVASI", "COPILOT_BATAL_RESERVASI", "HAPUS_RESERVASI"):
                status_code = 3
                status_label = "Dibatalkan"
                notes.append(f"Dibatalkan ({aktor})")
        if not notes:
            notes.append("Dibatalkan / Diarsipkan dari riwayat")

        recovered.append({
            "agenda_id": -idx,
            "agenda_kode": kode,
            "agenda_nama": nama_ag,
            "agenda_detail": "",
            "room_id": "",
            "room_nama": room_nm,
            "tgl_agenda": tgl_s,
            "tgl_selesai": tgl_e,
            "waktu": "-",
            "waktu_selesai": "-",
            "agenda_pic_nama": cr.nama or "-",
            "agenda_pic_kontak": "-",
            "agenda_pic_email": "-",
            "agenda_pic_nid": cr.nid or nid or "-",
            "kategori_pemohon": "INTERNAL",
            "agenda_pic_instansi": "",
            "jenis_agenda": status_code,
            "estimasi_peserta": None,
            "status_label": status_label,
            "status_note": " · ".join(notes),
            "is_archived_history": True,
            "can_cancel": False,
            "presensi_token": None,
            "presensi_url": None,
            "presensi_wajib_foto": False,
            "presensi_count": 0,
            "created_at": cr.waktu.strftime("%Y-%m-%d %H:%M:%S") if cr.waktu else None,
        })
    return recovered


@router.get("/api/agenda/my", summary="Daftar & Riwayat Lengkap Reservasi Milik Pengguna Aktif")
def list_my_agendas(request: Request, current_user: Dict[str, Any] = Depends(require_tdc_auth), db: Session = Depends(get_db)):
    from services.nid_utils import is_placeholder_email

    uid = int(current_user.get("id_user") or current_user.get("user_id") or 0)
    nid = str(current_user.get("nid") or current_user.get("username") or "").strip()
    email = str(current_user.get("email_korporat") or current_user.get("email") or "").strip().lower()

    conditions = []
    if uid > 0:
        conditions.append(Agenda.user_id == uid)
    if nid:
        conditions.append(func.upper(Agenda.agenda_pic_nid) == nid.upper())
    if email and not is_placeholder_email(email):
        conditions.append(func.lower(Agenda.agenda_pic_email) == email)

    items = (
        db.query(Agenda).filter(or_(*conditions)).order_by(Agenda.created_at.desc(), Agenda.agenda_id.desc()).all()
        if conditions
        else []
    )
    rooms = {str(r.room_id): r.room_nama for r in db.query(Room).all()}
    presensi_counts = get_batch_presensi_counts(db, [it.agenda_id for it in items])
    base_url = str(request.base_url).rstrip("/")
    results = []
    existing_codes = set()
    for item in items:
        kode_val = item.agenda_kode or f"REV-{item.agenda_id}"
        existing_codes.add(kode_val.upper())
        status_label = _agenda_status_label(item.jenis_agenda)
        has_active_token = item.jenis_agenda == 1 and bool(item.presensi_token)
        p_meta = presensi_counts.get(item.agenda_id, {})
        results.append({
            "agenda_id": item.agenda_id,
            "agenda_kode": kode_val,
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
            "kategori_pemohon": (item.kategori_pemohon or "INTERNAL").upper(),
            "agenda_pic_instansi": item.agenda_pic_instansi or "",
            "jenis_agenda": item.jenis_agenda,
            "estimasi_peserta": item.estimasi_peserta,
            "status_label": status_label,
            "status_note": "",
            "is_archived_history": False,
            "can_cancel": item.jenis_agenda == 0,
            "presensi_token": item.presensi_token if has_active_token else None,
            "presensi_url": get_presensi_url(item.presensi_token, base_url=base_url) if has_active_token else None,
            "presensi_wajib_foto": bool(item.presensi_wajib_foto),
            "presensi_count": int(p_meta.get("presensi_count", 0)),
            "created_at": item.created_at.strftime("%Y-%m-%d %H:%M:%S") if item.created_at else None,
        })

    # Pulihkan reservasi historis yang sebelumnya sempat ter-hard-delete dari audit_log
    recovered = _recover_deleted_bookings_from_audit(db, uid=uid, nid=nid, existing_codes=existing_codes)
    if recovered:
        results.extend(recovered)
        results.sort(key=lambda r: (r.get("created_at") or "", r.get("agenda_id") or 0), reverse=True)

    counts = {
        "all": len(results),
        "pending": sum(1 for r in results if int(r.get("jenis_agenda") or 0) == 0),
        "approved": sum(1 for r in results if int(r.get("jenis_agenda") or 0) == 1),
        "rejected": sum(1 for r in results if int(r.get("jenis_agenda") or 0) == 2),
        "cancelled": sum(1 for r in results if int(r.get("jenis_agenda") or 0) == 3),
    }
    return {
        "status": True,
        "message": "Daftar & riwayat reservasi Anda berhasil dimuat",
        "counts": counts,
        "data": results,
    }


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
    w_start_clean = waktu or "08:00"
    w_end_clean = waktu_selesai or "17:00"
    tgl_end_clean = tgl_selesai or tgl_agenda
    _validate_datetime_range(tgl_agenda, tgl_end_clean, w_start_clean, w_end_clean)
    past_msg = _check_start_in_past(tgl_agenda, w_start_clean)
    if past_msg:
        return {
            "status": True,
            "available": False,
            "is_past": True,
            "message": past_msg,
        }
    conflict = check_room_conflict(
        db=db,
        room_id=room_id,
        tgl_start=tgl_agenda,
        tgl_end=tgl_end_clean,
        waktu_start=w_start_clean,
        waktu_end=w_end_clean,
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
        elif item.jenis_agenda == 3:
            st, sb, sd, sa = "Dibatalkan", "default", "Reservasi ini telah dibatalkan dan tersimpan sebagai riwayat.", 3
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
            "kategori_pemohon": (item.kategori_pemohon or "INTERNAL").upper(),
            "agenda_pic_instansi": item.agenda_pic_instansi or "",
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
    can_view_pic = _can_operate(current_user)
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
                        (matched.agenda_pic_nama or "-") if can_view_pic else None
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


# Menyimpan pengajuan reservasi baru (publik maupun terautentikasi) dengan rate limit tamu & cek bentrok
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
    is_public_portal_route = request.url.path.rstrip("/").endswith("/home/agenda/save")
    if is_public_portal_route or not _can_operate(current_user):
        _validate_not_in_past(tgl_awal, w_start)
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
    kat_val = _normalize_kategori_pemohon(payload.kategori_pemohon)
    instansi_val = _normalize_pic_instansi(payload.agenda_pic_instansi)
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
            kategori_pemohon=kat_val,
            agenda_pic_instansi=instansi_val,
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
        "kategori_pemohon": (new_agenda.kategori_pemohon or "INTERNAL").upper(),
        "agenda_pic_instansi": new_agenda.agenda_pic_instansi or "",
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
def update_agenda(id: int, payload: AgendaUpdateRequest, request: Request, db: Session = Depends(get_db), current_user: Dict[str, Any] = Depends(require_tdc_auth)):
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
    if not is_op:
        _validate_not_in_past(target_tgl_start, target_w_start)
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
    if payload.kategori_pemohon is not None:
        agenda.kategori_pemohon = _normalize_kategori_pemohon(payload.kategori_pemohon)
    if payload.agenda_pic_instansi is not None:
        agenda.agenda_pic_instansi = _normalize_pic_instansi(payload.agenda_pic_instansi)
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
        request=request,
        db=db,
    )
    db.commit()
    db.refresh(agenda)
    broadcast_event("agenda_updated", {"agenda_id": agenda.agenda_id, "agenda_nama": agenda.agenda_nama, "agenda_tempat": str(agenda.agenda_tempat)})
    return {
        "status": True,
        "message": "Agenda berhasil diperbarui",
        "kategori_pemohon": (agenda.kategori_pemohon or "INTERNAL").upper(),
        "agenda_pic_instansi": agenda.agenda_pic_instansi or "",
        "estimasi_peserta": agenda.estimasi_peserta,
        "presensi_token": agenda.presensi_token if agenda.jenis_agenda == 1 else None,
        "presensi_url": get_presensi_url(agenda.presensi_token) if (agenda.jenis_agenda == 1 and agenda.presensi_token) else None,
    }


@router.put("/api/agenda/cancel/{id}", summary="Batalkan Reservasi (Tersimpan di Riwayat)")
def cancel_agenda(
    id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_tdc_auth),
):
    """Membatalkan reservasi dengan mengubah status ke `jenis_agenda=3` (Dibatalkan) agar riwayat tetap utuh."""
    agenda = db.query(Agenda).filter(Agenda.agenda_id == id).first()
    if not agenda:
        raise HTTPException(status_code=404, detail="Agenda tidak ditemukan")
    is_op = _can_operate(current_user)
    if not is_op:
        if not _is_agenda_owner(agenda, current_user):
            raise HTTPException(status_code=403, detail="Anda tidak memiliki izin membatalkan reservasi milik pengguna lain")
        if agenda.jenis_agenda != 0:
            raise HTTPException(status_code=403, detail="Hanya reservasi berstatus Menunggu yang dapat dibatalkan sendiri")
    elif agenda.jenis_agenda == 3:
        return {"status": True, "message": "Reservasi ini sudah berstatus Dibatalkan."}

    presensi_cnt = db.query(PresensiPeserta).filter(PresensiPeserta.agenda_id == id).count()
    if presensi_cnt > 0:
        raise HTTPException(
            status_code=409,
            detail=f"Agenda ini memiliki {presensi_cnt} data presensi peserta dan tidak dapat dibatalkan langsung.",
        )

    room_id = str(agenda.agenda_tempat)
    agenda.jenis_agenda = 3
    record_audit(
        "BATAL_RESERVASI",
        "Agenda",
        agenda.agenda_kode or str(agenda.agenda_id),
        f"Membatalkan reservasi '{agenda.agenda_nama}' di ruang ID {room_id}",
        current_user,
        request=request,
        db=db,
    )
    db.commit()
    broadcast_event("agenda_updated", {"agenda_id": id, "room_id": room_id, "cancelled": True, "jenis_agenda": 3})
    return {"status": True, "message": "Pengajuan reservasi berhasil dibatalkan dan tercatat di riwayat."}


@router.delete("/api/agenda/delete/{id}", summary="Hapus / Batalkan Agenda")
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
        # Non-operator cancellation: soft-cancel ke jenis_agenda=3 agar riwayat tetap tampil di Daftar Reservasi Saya
        room_id = str(agenda.agenda_tempat)
        agenda.jenis_agenda = 3
        record_audit(
            "BATAL_RESERVASI",
            "Agenda",
            agenda.agenda_kode or str(agenda.agenda_id),
            f"Membatalkan reservasi '{agenda.agenda_nama}' di ruang ID {room_id}",
            current_user,
            db=db,
        )
        db.commit()
        broadcast_event("agenda_updated", {"agenda_id": id, "room_id": room_id, "cancelled": True, "jenis_agenda": 3})
        return {"status": True, "message": "Pengajuan reservasi berhasil dibatalkan dan tercatat di riwayat."}

    presensi_cnt = db.query(PresensiPeserta).filter(PresensiPeserta.agenda_id == id).count()
    cascade_note = ""
    if presensi_cnt > 0:
        if not force:
            raise HTTPException(
                status_code=409,
                detail=f"Agenda ini memiliki {presensi_cnt} data presensi peserta. Unduh paket handoff terlebih dahulu atau konfirmasi hapus paksa (force=1).",
            )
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


# Menyetujui reservasi dengan advisory/row lock ruangan, token presensi QR, dan notifikasi email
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
        if payload.kategori_pemohon is not None:
            agenda.kategori_pemohon = _normalize_kategori_pemohon(payload.kategori_pemohon)
        if payload.agenda_pic_instansi is not None:
            agenda.agenda_pic_instansi = _normalize_pic_instansi(payload.agenda_pic_instansi)
    ensure_agenda_presensi_token(agenda, db)
    record_audit("APPROVE_RESERVASI", "Agenda", agenda.agenda_kode or str(agenda.agenda_id), f"Disetujui ruang {target_room}", current_user, request=request, db=db)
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
        "kategori_pemohon": (agenda.kategori_pemohon or "INTERNAL").upper(),
        "agenda_pic_instansi": agenda.agenda_pic_instansi or "",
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
        "kategori_pemohon": (agenda.kategori_pemohon or "INTERNAL").upper(),
        "agenda_pic_instansi": agenda.agenda_pic_instansi or "",
        "presensi_token": agenda.presensi_token,
        "presensi_url": presensi_url,
        "presensi_wajib_foto": bool(agenda.presensi_wajib_foto),
        "estimasi_peserta": agenda.estimasi_peserta,
    }


@router.put("/api/agenda/setreject/{id}", summary="Tolak Reservasi (Admin / Staff Operator)")
def reject_agenda(id: int, request: Request, background_tasks: BackgroundTasks, payload: Optional[AgendaStatusUpdateRequest] = None, db: Session = Depends(get_db), current_user: Dict[str, Any] = Depends(require_reservasi_operator)):
    agenda = db.query(Agenda).filter(Agenda.agenda_id == id).first()
    if not agenda:
        raise HTTPException(status_code=404, detail="Agenda tidak ditemukan")
    agenda.jenis_agenda = 2
    reason = (payload.reason or "") if payload else ""
    record_audit("REJECT_RESERVASI", "Agenda", agenda.agenda_kode or str(agenda.agenda_id), f"Ditolak. {reason}".strip(), current_user, request=request, db=db)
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
        st = "Menunggu" if j == 0 else ("Disetujui" if j == 1 else ("Dibatalkan" if j == 3 else "Ditolak"))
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


def _ag_get(item: Any, key: str, default: Any = None) -> Any:
    if isinstance(item, dict):
        return item.get(key, default)
    return getattr(item, key, default)


def _fetch_presensi_counts_batch(db: Session, agenda_ids: Sequence[int]) -> Dict[int, int]:
    """Ambil agregasi jumlah hadir per agenda dalam 1 query batch (bebas N+1 & batas parameter SQLite)."""
    clean_ids = sorted({int(aid) for aid in agenda_ids if aid is not None})
    if not clean_ids:
        return {}
    q = db.query(PresensiPeserta.agenda_id, func.count(PresensiPeserta.presensi_id))
    if len(clean_ids) <= 500:
        q = q.filter(PresensiPeserta.agenda_id.in_(clean_ids))
    rows = q.group_by(PresensiPeserta.agenda_id).all()
    return {int(aid): int(cnt or 0) for aid, cnt in rows if aid is not None}


def _parse_iso_date_safe(raw: Optional[str]) -> Optional[date]:
    s = str(raw or "").strip()[:10]
    if not s:
        return None
    try:
        return datetime.strptime(s, "%Y-%m-%d").date()
    except ValueError:
        return None


def _compute_agenda_hours_and_day(item: Any) -> tuple[str, float]:
    s_str = str(_ag_get(item, "tgl_agenda", "") or "").strip()[:10]
    e_str = str(_ag_get(item, "tgl_selesai", "") or s_str).strip()[:10]
    d_start = _parse_iso_date_safe(s_str)
    d_end = _parse_iso_date_safe(e_str) or d_start
    day_name = FULL_DAYS_ID[d_start.weekday()] if d_start else ""

    w_start = str(_ag_get(item, "waktu", "08:00") or "08:00").strip()
    w_end = str(_ag_get(item, "waktu_selesai", "17:00") or "17:00").strip()
    try:
        sh = int(w_start.split(":")[0])
        sm = int(w_start.split(":")[1]) if ":" in w_start else 0
        eh = int(w_end.split(":")[0]) if ":" in w_end else sh + 2
        em = int(w_end.split(":")[1]) if ":" in w_end else 0
        daily_dur = min(8.0, max(0.5, (eh * 60 + em - (sh * 60 + sm)) / 60.0))
    except Exception:
        daily_dur = 3.0

    span_days = 1
    if d_start and d_end and d_end >= d_start:
        span_days = min(366, (d_end - d_start).days + 1)
    return day_name, round(daily_dur * span_days, 1)


def _append_styled_row(
    ws,
    values: Sequence[Any],
    *,
    font: Font,
    border: Border,
    fill: Optional[PatternFill] = None,
    center_cols: tuple[int, ...] = (),
) -> None:
    ws.append([
        make_write_only_cell(
            ws,
            val,
            font=font,
            fill=fill,
            border=border,
            alignment=Alignment(horizontal="center", vertical="center") if idx in center_cols else Alignment(vertical="center"),
        )
        for idx, val in enumerate(values, start=1)
    ])


def _build_room_management_excel_workbook(
    db: Session,
    agendas: Sequence[Any],
    rooms_list: Sequence[Room],
    *,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
):
    """Bangun workbook Excel korporat 3 sheet (`Summary Analitik`, `Manajemen Ruangan`, `Log Lengkap Reservasi`)."""
    wb = openpyxl.Workbook(write_only=True)

    navy_fill = PatternFill(start_color="072440", end_color="072440", fill_type="solid")
    sub_fill = PatternFill(start_color="E2E8F0", end_color="E2E8F0", fill_type="solid")
    zebra_fill = PatternFill(start_color="F8FAFC", end_color="F8FAFC", fill_type="solid")
    title_font = Font(name="IBM Plex Sans", size=13, bold=True, color="072440")
    section_font = Font(name="IBM Plex Sans", size=11, bold=True, color="072440")
    header_font = Font(name="IBM Plex Sans", size=10, bold=True, color="FFFFFF")
    data_font = Font(name="IBM Plex Sans", size=10, color="0F172A")
    bold_font = Font(name="IBM Plex Sans", size=10, bold=True, color="0F172A")
    thin_border = Border(
        left=Side(style="thin", color="D8E0EA"),
        right=Side(style="thin", color="D8E0EA"),
        top=Side(style="thin", color="D8E0EA"),
        bottom=Side(style="thin", color="D8E0EA"),
    )

    capped_agendas = list(agendas)[:MAX_EXPORT_ROWS]
    rooms = list(rooms_list)
    rooms_serialized = {str(r.room_id): serialize_room(r, idx=i) for i, r in enumerate(rooms)}
    room_ids_set = set(rooms_serialized.keys())
    room_name_to_id = {
        str(r.room_nama or "").strip().lower(): str(r.room_id)
        for r in rooms
        if getattr(r, "room_nama", None)
    }

    agenda_ids = [_ag_get(it, "agenda_id") for it in capped_agendas if _ag_get(it, "agenda_id") is not None]
    pres_by_agenda = _fetch_presensi_counts_batch(db, agenda_ids)

    status_counts_by_room: Dict[str, Dict[str, int]] = defaultdict(lambda: {"approved": 0, "pending": 0, "rejected": 0})
    active_agendas: List[Any] = []
    cnt_pending = 0
    cnt_approved = 0
    cnt_rejected = 0

    for item in capped_agendas:
        st_code = int(_ag_get(item, "jenis_agenda", 0) or 0)
        r_key = resolve_agenda_room_key(item, room_ids_set, room_name_to_id)
        if st_code == 1:
            cnt_approved += 1
            status_counts_by_room[r_key]["approved"] += 1
            active_agendas.append(item)
        elif st_code in (2, 3):
            cnt_rejected += 1
            status_counts_by_room[r_key]["rejected"] += 1
        else:
            cnt_pending += 1
            status_counts_by_room[r_key]["pending"] += 1
            active_agendas.append(item)

    today_d = today_wib()
    d_start_parsed = _parse_iso_date_safe(start_date)
    d_end_parsed = _parse_iso_date_safe(end_date)
    has_explicit_range = bool(d_start_parsed or d_end_parsed)
    win_start_d = d_start_parsed or (today_d - timedelta(days=3650))
    win_end_d = d_end_parsed or (today_d + timedelta(days=3650))
    if win_end_d < win_start_d:
        win_start_d, win_end_d = win_end_d, win_start_d

    analytics = compute_room_and_period_analytics(
        agendas=active_agendas,
        rooms=rooms,
        pres_by_agenda=pres_by_agenda,
        status_counts_by_room=status_counts_by_room,
        win_start_d=win_start_d,
        win_end_d=win_end_d,
        today_d=today_d,
        has_explicit_range=has_explicit_range,
    )
    insights = analytics["insights"]
    rooms_util = analytics["rooms_utilization"]

    # ------------------------------------------------------------------
    # SHEET 1: Summary Analitik
    # ------------------------------------------------------------------
    ws1 = wb.create_sheet(title="Summary Analitik")
    s1_widths = [12, 28, 12, 14, 15, 18, 14, 18, 16, 26, 18]
    for ci, w in enumerate(s1_widths, start=1):
        ws1.column_dimensions[get_column_letter(ci)].width = w

    periode_label = (
        f"{start_date or analytics['period']['start_date']} s/d {end_date or analytics['period']['end_date']}"
        if has_explicit_range
        else f"Seluruh Periode ({analytics['period']['start_date']} s/d {analytics['period']['end_date']})"
    )
    ws1.append([make_write_only_cell(ws1, "LAPORAN ANALITIK & MANAJEMEN RUANGAN TDC PT PLN NPS", font=title_font)])
    ws1.append([make_write_only_cell(ws1, f"Periode: {periode_label} | Dicetak: {now_wib().strftime('%Y-%m-%d %H:%M:%S WIB')}", font=data_font)])
    ws1.append([])

    ws1.append([make_write_only_cell(ws1, "RINGKASAN KPI UTAMA", font=section_font)])
    _append_styled_row(ws1, ["Metrik", "Nilai", "Keterangan"], font=header_font, fill=navy_fill, border=thin_border, center_cols=(2,))
    kpi_rows = [
        ("Total Ruangan Master", len(rooms), "Fasilitas ruang aktif pada katalog TDC"),
        ("Total Reservasi (Laporan)", len(capped_agendas), f"Disetujui: {cnt_approved} | Menunggu: {cnt_pending} | Ditolak: {cnt_rejected}"),
        ("Total Peserta Hadir (Presensi)", int(insights.get("total_presensi_peserta", 0)), "Akumulasi kehadiran tercatat di modul Presensi QR"),
        ("Ruangan Terpopuler", insights.get("top_room", "-"), "Frekuensi pemesanan aktif tertinggi"),
        ("Jam Puncak Nasional", insights.get("peak_hour", "-"), "Slot jam dengan kepadatan reservasi tertinggi"),
        ("Hari Tersibuk (Senin-Minggu)", insights.get("busiest_day_all", "-"), "Hari dengan intensitas pemakaian tertinggi (7 hari)"),
        ("Keperluan Terbanyak", insights.get("top_purpose", "-"), "Kategori pemakaian ruangan dominan"),
        ("Rata-rata Durasi / Sesi", insights.get("avg_duration", "-"), "Rata-rata durasi pemakaian harian per reservasi"),
    ]
    for idx, krow in enumerate(kpi_rows):
        _append_styled_row(ws1, krow, font=bold_font if idx < 3 else data_font, fill=zebra_fill if idx % 2 == 1 else None, border=thin_border, center_cols=(2,))

    ws1.append([])
    ws1.append([make_write_only_cell(ws1, "STATISTIK UTILISASI PER RUANGAN", font=section_font)])
    s1_room_headers = [
        "Peringkat", "Nama Ruangan", "Lantai", "Kapasitas", "Total Booking",
        "Total Jam Terpakai", "Okupansi (%)", "Jam Tersering Dipakai",
        "Hari Tersering Dipakai", "Keperluan Terbanyak", "Total Peserta Hadir",
    ]
    _append_styled_row(ws1, s1_room_headers, font=header_font, fill=navy_fill, border=thin_border, center_cols=tuple(range(1, 12)))
    for rank, ru in enumerate(rooms_util, start=1):
        _append_styled_row(
            ws1,
            [
                rank,
                ru["room_nama"],
                f"Lt. {ru.get('room_lantai', '1')}",
                ru["room_kapasitas"],
                ru["booking_count"],
                ru["total_hours"],
                ru["occupancy_rate"],
                ru["peak_hour_room"],
                ru["busiest_day_room"],
                ru["top_purpose"],
                ru["total_presensi_peserta"],
            ],
            font=data_font,
            fill=zebra_fill if rank % 2 == 0 else None,
            border=thin_border,
            center_cols=(1, 3, 4, 5, 6, 7, 8, 9, 11),
        )

    ws1.append([])
    ws1.append([make_write_only_cell(ws1, "DISTRIBUSI JAM PEMAKAIAN (07:00 - 21:00 WIB)", font=section_font)])
    _append_styled_row(ws1, ["Jam (WIB)", "Jumlah Sesi", "Persentase (%)"], font=header_font, fill=navy_fill, border=thin_border, center_cols=(1, 2, 3))
    for idx, hd in enumerate(analytics["hour_distribution"]):
        _append_styled_row(
            ws1,
            [hd["hour_label"], hd["session_count"], hd["pct"]],
            font=data_font,
            fill=zebra_fill if idx % 2 == 1 else None,
            border=thin_border,
            center_cols=(1, 2, 3),
        )

    ws1.append([])
    ws1.append([make_write_only_cell(ws1, "DISTRIBUSI HARI PEMAKAIAN (SENIN - MINGGU)", font=section_font)])
    _append_styled_row(ws1, ["Hari", "Jumlah Booking", "Total Jam Terpakai", "Slot Jam"], font=header_font, fill=navy_fill, border=thin_border, center_cols=(1, 2, 3, 4))
    for idx, dd in enumerate(analytics["day_distribution"]):
        _append_styled_row(
            ws1,
            [dd["day_name"], dd["booking_count"], dd["total_hours"], dd["session_hours_count"]],
            font=data_font,
            fill=zebra_fill if idx % 2 == 1 else None,
            border=thin_border,
            center_cols=(2, 3, 4),
        )

    ws1.append([])
    ws1.append([make_write_only_cell(ws1, "RINGKASAN KEPERLUAN PEMAKAIAN RUANGAN", font=section_font)])
    _append_styled_row(ws1, ["Keperluan Pemakaian", "Jumlah Reservasi", "Total Jam", "Persentase (%)"], font=header_font, fill=navy_fill, border=thin_border, center_cols=(2, 3, 4))
    for idx, pb in enumerate(analytics["purpose_breakdown"]):
        _append_styled_row(
            ws1,
            [pb["purpose"], pb["count"], pb["total_hours"], pb["pct"]],
            font=data_font,
            fill=zebra_fill if idx % 2 == 1 else None,
            border=thin_border,
            center_cols=(2, 3, 4),
        )

    # ------------------------------------------------------------------
    # SHEET 2: Manajemen Ruangan
    # ------------------------------------------------------------------
    ws2 = wb.create_sheet(title="Manajemen Ruangan")
    s2_headers = [
        "No", "ID Ruangan", "Nama Ruangan", "Lantai", "Kategori", "Lokasi",
        "Kapasitas", "Fasilitas", "Warna Kalender", "Frekuensi Booking",
        "Disetujui", "Menunggu", "Ditolak", "Total Jam Terpakai", "Status Ketersediaan Historis",
    ]
    s2_widths = [6, 12, 28, 10, 20, 26, 12, 38, 14, 16, 12, 12, 12, 18, 24]
    for ci, w in enumerate(s2_widths, start=1):
        ws2.column_dimensions[get_column_letter(ci)].width = w
    _append_styled_row(ws2, s2_headers, font=header_font, fill=navy_fill, border=thin_border, center_cols=tuple(range(1, len(s2_headers) + 1)))

    util_by_room_id = {str(ru["room_id"]): ru for ru in rooms_util}
    for idx, r in enumerate(rooms, start=1):
        rid_str = str(r.room_id)
        meta = rooms_serialized[rid_str]
        ru = util_by_room_id.get(rid_str, {})
        bk_cnt = int(ru.get("booking_count", 0))
        occ = float(ru.get("occupancy_rate", 0.0))
        hist_status = (
            "Aktif · Padat" if occ >= 60.0
            else ("Aktif · Reguler" if bk_cnt > 0 else "Aktif · Siaga")
        )
        _append_styled_row(
            ws2,
            [
                idx,
                r.room_id,
                meta["room_nama"],
                f"Lt. {meta['room_lantai']}",
                meta["room_kategori"],
                meta["room_lokasi"],
                meta["room_kapasitas"],
                meta["room_fasilitas"],
                meta["room_warna"],
                bk_cnt,
                int(ru.get("approved_count", 0)),
                int(ru.get("pending_count", 0)),
                int(ru.get("rejected_count", 0)),
                float(ru.get("total_hours", 0.0)),
                hist_status,
            ],
            font=data_font,
            fill=zebra_fill if idx % 2 == 0 else None,
            border=thin_border,
            center_cols=(1, 2, 4, 7, 9, 10, 11, 12, 13, 14, 15),
        )

    # ------------------------------------------------------------------
    # SHEET 3: Log Lengkap Reservasi (21 Kolom)
    # ------------------------------------------------------------------
    ws3 = wb.create_sheet(title="Log Lengkap Reservasi")
    s3_headers = [
        "No", "Kode Booking", "Waktu Pengajuan", "Nama Kegiatan", "Keperluan / Detail",
        "Kategori Pemohon", "Ruangan", "Lantai", "Tgl Mulai", "Tgl Selesai",
        "Hari", "Jam", "Durasi (Jam)", "Nama PIC", "NID",
        "Unit/Instansi", "Kontak WA", "Email", "Estimasi Peserta", "Realisasi Hadir", "Status",
    ]
    s3_widths = [6, 18, 22, 34, 34, 16, 26, 10, 13, 13, 12, 16, 13, 24, 14, 24, 16, 26, 16, 16, 14]
    for ci, w in enumerate(s3_widths, start=1):
        ws3.column_dimensions[get_column_letter(ci)].width = w
    _append_styled_row(ws3, s3_headers, font=header_font, fill=navy_fill, border=thin_border, center_cols=tuple(range(1, len(s3_headers) + 1)))

    for idx, item in enumerate(capped_agendas, start=1):
        aid = _ag_get(item, "agenda_id", "")
        kode = _ag_get(item, "agenda_kode") or (f"REV-{aid}" if aid != "" else f"REV-{idx}")
        created_raw = _ag_get(item, "created_at")
        if isinstance(created_raw, datetime):
            created_txt = _format_created_wib(created_raw)
        else:
            created_txt = str(created_raw or "")
        nama = _ag_get(item, "agenda_nama", "") or ""
        detail = _ag_get(item, "agenda_detail", "") or ""
        kat_pemohon = str(_ag_get(item, "kategori_pemohon", "INTERNAL") or "INTERNAL").strip().upper()
        if kat_pemohon != "EKSTERNAL":
            kat_pemohon = "INTERNAL"

        r_key = resolve_agenda_room_key(item, room_ids_set, room_name_to_id)
        rm_meta = rooms_serialized.get(r_key)
        rname = rm_meta["room_nama"] if rm_meta else str(_ag_get(item, "agenda_tempat", "") or "")
        rlantai = f"Lt. {rm_meta['room_lantai']}" if rm_meta else ""

        tm = str(_ag_get(item, "tgl_agenda", "") or "")
        ts = str(_ag_get(item, "tgl_selesai", "") or tm)
        day_name, dur_hours = _compute_agenda_hours_and_day(item)
        wkt = f"{_ag_get(item, 'waktu') or '08:00'} - {_ag_get(item, 'waktu_selesai') or '17:00'}"

        pic = _ag_get(item, "agenda_pic_nama") or _ag_get(item, "pic_nama") or ""
        nid = _ag_get(item, "agenda_pic_nid") or ""
        instansi = str(_ag_get(item, "agenda_pic_instansi", "") or "").strip()
        if not instansi:
            instansi = "Internal PLN" if kat_pemohon == "INTERNAL" else "Eksternal"
        knt = _ag_get(item, "agenda_pic_kontak") or _ag_get(item, "pic_kontak") or ""
        eml = _ag_get(item, "agenda_pic_email") or ""
        est_raw = _ag_get(item, "estimasi_peserta")
        est_val = int(est_raw) if isinstance(est_raw, (int, float)) and int(est_raw) > 0 else ""
        hadir_cnt = int(pres_by_agenda.get(int(aid), 0)) if str(aid).isdigit() else 0

        j = int(_ag_get(item, "jenis_agenda", 0) or 0)
        st = "Menunggu" if j == 0 else ("Disetujui" if j == 1 else ("Dibatalkan" if j == 3 else "Ditolak"))

        row_vals = [
            idx, kode, created_txt, nama, detail,
            kat_pemohon, rname, rlantai, tm, ts,
            day_name, wkt, dur_hours, pic, nid,
            instansi, knt, eml, est_val, hadir_cnt, st,
        ]
        _append_styled_row(
            ws3,
            row_vals,
            font=data_font,
            fill=zebra_fill if idx % 2 == 0 else None,
            border=thin_border,
            center_cols=(1, 2, 6, 8, 9, 10, 11, 12, 13, 15, 19, 20, 21),
        )

    return wb


def _stream_workbook_response(wb, filename: str) -> StreamingResponse:
    buf = io.BytesIO()
    wb.save(buf)
    wb.close()
    buf.seek(0)
    return StreamingResponse(
        buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": build_content_disposition(filename),
            "Cache-Control": "no-store",
        },
    )


def _query_filtered_agendas_for_export(
    db: Session,
    *,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    room_id: Optional[str] = None,
    status: Optional[str] = None,
) -> List[Agenda]:
    query = db.query(Agenda)
    effective_end_date = case(
        ((Agenda.tgl_selesai.isnot(None)) & (Agenda.tgl_selesai != ""), Agenda.tgl_selesai),
        else_=Agenda.tgl_agenda,
    )
    if start_date and start_date.strip() not in ("null", "undefined", ""):
        query = query.filter(effective_end_date >= start_date.strip()[:10])
    if end_date and end_date.strip() not in ("null", "undefined", ""):
        query = query.filter(Agenda.tgl_agenda <= end_date.strip()[:10])
    if room_id not in (None, "", "all", "null", "undefined"):
        rid_str = str(room_id).strip()
        if rid_str.isdigit():
            query = query.filter((Agenda.agenda_tempat == rid_str) | (Agenda.room_id == int(rid_str)))
        else:
            query = query.filter(Agenda.agenda_tempat == rid_str)
    if status not in (None, "", "all", "null", "undefined"):
        st_map = {
            "pending": 0, "menunggu": 0,
            "approved": 1, "disetujui": 1,
            "rejected": 2, "ditolak": 2,
            "cancelled": 3, "canceled": 3, "dibatalkan": 3,
        }
        st_clean = str(status).strip().lower()
        if st_clean in st_map:
            query = query.filter(Agenda.jenis_agenda == st_map[st_clean])
        else:
            try:
                query = query.filter(Agenda.jenis_agenda == int(st_clean))
            except ValueError:
                pass
    return query.order_by(Agenda.tgl_agenda.desc(), Agenda.agenda_id.desc()).limit(MAX_EXPORT_ROWS).all()


def _resolve_room_report_range_suffix(
    period: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
) -> str:
    """Bangun akhiran nama berkas laporan ruangan yang konsisten sesuai rentang waktu filter."""
    p = (period or "").strip().lower()
    sd = (start_date or "").strip()
    ed = (end_date or "").strip()

    if p == "30d":
        return "30_Hari_Terakhir"
    if p == "90d":
        return "90_Hari_Terakhir"
    if p == "all" or (not p and not sd and not ed):
        return "Semua"
    if p == "year":
        if len(sd) >= 4 and sd[:4].isdigit():
            return f"Tahun_{sd[:4]}"
        return "Tahun_Ini"

    if sd and ed:
        try:
            d_start = date.fromisoformat(sd[:10])
            d_end = date.fromisoformat(ed[:10])
            diff = (d_end - d_start).days
            if not p:
                if 28 <= diff <= 30 and d_end == today_wib():
                    return "30_Hari_Terakhir"
                if 88 <= diff <= 90 and d_end == today_wib():
                    return "90_Hari_Terakhir"
            return f"{d_start.strftime('%Y%m%d')}_sd_{d_end.strftime('%Y%m%d')}"
        except ValueError:
            s_safe = re.sub(r"[^A-Za-z0-9_-]+", "", sd) or "Mulai"
            e_safe = re.sub(r"[^A-Za-z0-9_-]+", "", ed) or "Selesai"
            return f"{s_safe}_sd_{e_safe}"
    if sd:
        s_safe = re.sub(r"[^A-Za-z0-9_-]+", "", sd) or "Kustom"
        return f"Mulai_{s_safe}"
    if ed:
        e_safe = re.sub(r"[^A-Za-z0-9_-]+", "", ed) or "Kustom"
        return f"Sampai_{e_safe}"
    return "Semua"


# Mengekspor laporan manajemen ruangan 3-sheet dengan nama berkas dinamis sesuai periode
@router.get("/api/reservasi/rooms/export-excel", summary="Ekspor Laporan Manajemen & Analitik Ruangan 3-Sheet (.xlsx)")
def export_rooms_excel(
    request: Request,
    period: Optional[str] = Query(None, description="Preset rentang waktu: 30d, 90d, year, all"),
    start_date: Optional[str] = Query(None, description="Filter tanggal mulai YYYY-MM-DD"),
    end_date: Optional[str] = Query(None, description="Filter tanggal selesai YYYY-MM-DD"),
    room_id: Optional[str] = Query(None, description="Filter ID ruangan opsional"),
    status: Optional[str] = Query(None, description="Filter status (0/1/2 atau pending/approved/rejected)"),
    db: Session = Depends(get_db),
    current_user=Depends(require_reservasi_analytics),
):
    agendas = _query_filtered_agendas_for_export(
        db,
        start_date=start_date,
        end_date=end_date,
        room_id=room_id,
        status=status,
    )
    rooms_list = db.query(Room).order_by(Room.room_id.asc()).all()
    wb = _build_room_management_excel_workbook(
        db,
        agendas,
        rooms_list,
        start_date=start_date,
        end_date=end_date,
    )
    record_audit(
        "EXPORT_LAPORAN_RUANGAN_XLSX",
        "Room",
        str(room_id or "all"),
        f"Ekspor laporan manajemen ruangan (.xlsx) sebanyak {len(agendas)} agenda",
        current_user,
        request=request,
        db=db,
    )
    db.commit()
    range_suffix = _resolve_room_report_range_suffix(
        period=period,
        start_date=start_date,
        end_date=end_date,
    )
    filename = f"Laporan Manajemen Ruangan TDC_{range_suffix}.xlsx"
    return _stream_workbook_response(wb, filename)


@router.post("/api/excel/exporttoexcel", summary="Ekspor Laporan Reservasi 3-Sheet (.xlsx)")
def export_excel_ajax(
    request: Request,
    payload: Optional[ExcelExportRequest] = None,
    db: Session = Depends(get_db),
    current_user=Depends(require_reservasi_analytics),
):
    rooms_list = db.query(Room).order_by(Room.room_id.asc()).all()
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
    agendas = (
        selected_data[:MAX_EXPORT_ROWS]
        if selected_data
        else db.query(Agenda).order_by(Agenda.tgl_agenda.desc(), Agenda.agenda_id.desc()).limit(MAX_EXPORT_ROWS).all()
    )
    wb = _build_room_management_excel_workbook(db, agendas, rooms_list)
    record_audit(
        "EXPORT_RESERVASI_XLSX",
        "Agenda",
        "all",
        f"Ekspor laporan reservasi 3-sheet (.xlsx) sebanyak {len(agendas)} agenda",
        current_user,
        request=request,
        db=db,
    )
    db.commit()
    filename = f"Laporan_Reservasi_TDC_{now_wib().strftime('%Y%m%d_%H%M%S')}.xlsx"
    return _stream_workbook_response(wb, filename)


@router.get("/api/excel/exporttoexcel", summary="Unduh Langsung Laporan Reservasi 3-Sheet (.xlsx)")
def export_to_excel_direct(
    request: Request,
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    room_id: Optional[str] = Query(None),
    status: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user=Depends(require_reservasi_analytics),
):
    agendas = _query_filtered_agendas_for_export(
        db,
        start_date=start_date,
        end_date=end_date,
        room_id=room_id,
        status=status,
    )
    rooms_list = db.query(Room).order_by(Room.room_id.asc()).all()
    wb = _build_room_management_excel_workbook(
        db,
        agendas,
        rooms_list,
        start_date=start_date,
        end_date=end_date,
    )
    record_audit(
        "EXPORT_RESERVASI_XLSX",
        "Agenda",
        str(room_id or "all"),
        f"Unduh laporan reservasi 3-sheet (.xlsx) sebanyak {len(agendas)} agenda",
        current_user,
        request=request,
        db=db,
    )
    db.commit()
    filename = f"Laporan_Reservasi_Ruangan_TDC_{now_wib().strftime('%Y%m%d_%H%M%S')}.xlsx"
    return _stream_workbook_response(wb, filename)


_SIGNAGE_DAYS_ID = ("Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu")
_SIGNAGE_MONTHS_ID = (
    "", "Januari", "Februari", "Maret", "April", "Mei", "Juni",
    "Juli", "Agustus", "September", "Oktober", "November", "Desember",
)
_SIGNAGE_MONTHS_SHORT_ID = (
    "", "Jan", "Feb", "Mar", "Apr", "Mei", "Jun",
    "Jul", "Agu", "Sep", "Okt", "Nov", "Des",
)
_SIGNAGE_PREVIEW_DAYS = 7
_SIGNAGE_MAX_FUTURE_DAYS = 30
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


def _format_signage_long_date(dt_obj: date) -> str:
    return f"{_SIGNAGE_DAYS_ID[dt_obj.weekday()]}, {dt_obj.day} {_SIGNAGE_MONTHS_ID[dt_obj.month]} {dt_obj.year}"


def _parse_signage_target_date(raw_date: Optional[str], today_dt: date) -> date:
    s = str(raw_date or "").strip()
    if not s:
        return today_dt
    try:
        parsed = date.fromisoformat(s[:10])
    except ValueError:
        raise HTTPException(status_code=400, detail="Format tanggal tidak valid. Gunakan YYYY-MM-DD.")
    if len(s) != 10:
        raise HTTPException(status_code=400, detail="Format tanggal tidak valid. Gunakan YYYY-MM-DD.")
    delta_days = (parsed - today_dt).days
    if delta_days < 0 or delta_days > _SIGNAGE_MAX_FUTURE_DAYS:
        raise HTTPException(
            status_code=400,
            detail=f"Tanggal hanya dapat dilihat mulai hari ini hingga {_SIGNAGE_MAX_FUTURE_DAYS} hari ke depan.",
        )
    return parsed


# Menyusun payload jadwal agenda (default hari ini WIB, opsional ?date=YYYY-MM-DD) untuk layar TV lobi tanpa PII sensitif
def _build_signage_today_payload(
    db: Session,
    *,
    public_mode: bool = False,
    target_date_str: Optional[str] = None,
) -> Dict[str, Any]:
    now_dt = now_wib()
    today_dt = now_dt.date()
    today_str = today_dt.isoformat()
    target_dt = _parse_signage_target_date(target_date_str, today_dt)
    target_str = target_dt.isoformat()
    day_offset = (target_dt - today_dt).days
    is_today = day_offset == 0

    now_minutes = now_dt.hour * 60 + now_dt.minute
    today_label = _format_signage_long_date(today_dt)
    target_label = _format_signage_long_date(target_dt)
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
                func.sum(case((PresensiPeserta.tgl_presensi == target_str, 1), else_=0)),
                0,
            ).label("hadir_hari_ini"),
        )
        .group_by(PresensiPeserta.agenda_id)
        .subquery()
    )

    target_rows = (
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
            Agenda.tgl_agenda <= target_str,
            effective_end_date >= target_str,
        )
        .order_by(Agenda.waktu.asc(), Agenda.agenda_id.asc())
        .limit(100)
        .all()
    )

    items = []
    summary = {"total": 0, "ongoing": 0, "upcoming_soon": 0, "upcoming": 0, "finished": 0}
    priority_order = {"ongoing": 0, "upcoming_soon": 1, "upcoming": 2, "finished": 3}

    for ag, rm_obj, total_hadir, hadir_hari_ini in target_rows:
        time_status = _classify_signage_time_status(ag.waktu, ag.waktu_selesai, now_minutes) if is_today else "upcoming"
        summary["total"] += 1
        summary[time_status] += 1

        token = (ag.presensi_token or "").strip()
        has_token = bool(token)
        gate = evaluate_presensi_gate(ag, ref_date=today_dt)
        gate_status = gate.get("gate_status", "open")
        pic_name = str(ag.agenda_pic_nama or "").strip()
        if not pic_name or pic_name == "-":
            pic_name = "Sekretariat TDC"

        qr_image_url = (
            (f"/api/presensi/{token}/qr.png" if public_mode else f"/api/reservasi/presensi/{ag.agenda_id}/qr.png")
            if has_token
            else ""
        )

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
            "kategori_pemohon": (ag.kategori_pemohon or "INTERNAL").upper(),
            "agenda_pic_instansi": ag.agenda_pic_instansi or "",
            "estimasi_peserta": ag.estimasi_peserta,
            "room": _serialize_signage_room(rm_obj, ag),
            "presensi": {
                "has_token": has_token,
                "gate_status": gate_status,
                "gate_label": _SIGNAGE_GATE_LABELS.get(gate_status, "Tidak Aktif"),
                "wajib_foto": bool(int(ag.presensi_wajib_foto or 0)),
                "qr_image_url": qr_image_url,
                "presensi_path": f"/presensi/{token}" if has_token else "",
                "hadir_hari_ini": int(hadir_hari_ini or 0),
                "total_hadir": int(total_hadir or 0),
            },
            "time_status": time_status,
        })

    items.sort(key=lambda it: (priority_order.get(it["time_status"], 9), _safe_hhmm_minutes(it["waktu"], 480), it["agenda_id"]))

    # Satu query ringan untuk menghitung badge jumlah kegiatan 7 hari ke depan (Hari Ini, Besok, Rabu, ...)
    window_end_dt = today_dt + timedelta(days=_SIGNAGE_PREVIEW_DAYS - 1)
    window_end_str = window_end_dt.isoformat()
    window_rows = (
        db.query(Agenda.tgl_agenda, effective_end_date.label("eff_end"))
        .filter(
            Agenda.jenis_agenda == 1,
            Agenda.tgl_agenda <= window_end_str,
            effective_end_date >= today_str,
        )
        .limit(500)
        .all()
    )
    day_counts = {i: 0 for i in range(_SIGNAGE_PREVIEW_DAYS)}
    day_iso_list = [(today_dt + timedelta(days=i)).isoformat() for i in range(_SIGNAGE_PREVIEW_DAYS)]
    for row_start, row_end in window_rows:
        s_str = str(row_start or "")[:10]
        e_str = str(row_end or row_start or "")[:10]
        if not s_str:
            continue
        for i, d_iso in enumerate(day_iso_list):
            if s_str <= d_iso <= e_str:
                day_counts[i] += 1

    upcoming_days = []
    for i in range(_SIGNAGE_PREVIEW_DAYS):
        d_obj = today_dt + timedelta(days=i)
        day_name = _SIGNAGE_DAYS_ID[d_obj.weekday()]
        short_date = f"{d_obj.day} {_SIGNAGE_MONTHS_SHORT_ID[d_obj.month]}"
        if i == 0:
            label = "Hari Ini"
        elif i == 1:
            label = "Besok"
        else:
            label = day_name
        upcoming_days.append({
            "date": day_iso_list[i],
            "offset": i,
            "label": label,
            "day_name": day_name,
            "short_date": short_date,
            "full_label": _format_signage_long_date(d_obj),
            "count": day_counts[i],
        })

    # Query agenda terdekat berikutnya hanya saat tanggal terpilih kosong (menjaga budget SQL <= 4)
    next_upcoming = []
    if len(items) == 0:
        next_rows = (
            db.query(Agenda, Room)
            .outerjoin(
                Room,
                (Room.room_id == Agenda.room_id) | (func.cast(Room.room_id, String) == Agenda.agenda_tempat),
            )
            .filter(
                Agenda.jenis_agenda == 1,
                Agenda.tgl_agenda > target_str,
            )
            .order_by(Agenda.tgl_agenda.asc(), Agenda.waktu.asc(), Agenda.agenda_id.asc())
            .limit(3)
            .all()
        )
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
        "target_date": target_str,
        "target_label": target_label,
        "is_today": is_today,
        "day_offset": day_offset,
        "server_time_wib": server_time_wib,
        "summary": summary,
        "items": items,
        "next_upcoming": next_upcoming,
        "upcoming_days": upcoming_days,
    }


# Menyediakan jadwal agenda hari ini / hari mendatang (WIB) untuk layar TV lobi tanpa membocorkan data kontak/PII sensitif
@router.get("/api/reservasi/signage/today", summary="Jadwal Kegiatan Hari Ini & Mendatang untuk Layar TV Lobi (Tanpa PII Sensitif)")
def get_signage_today(
    date: Optional[str] = Query(None, description="Tanggal target YYYY-MM-DD (default hari ini WIB, maks +30 hari)"),
    db: Session = Depends(get_db),
    current_user=Depends(require_reservasi_analytics),
):
    return _build_signage_today_payload(db, public_mode=False, target_date_str=date)


# Endpoint publik tanpa login untuk Layar TV Digital Signage lobi (anti-PII + rate-limit 120/menit/IP)
@router.get("/api/public/signage/today", summary="Jadwal Kegiatan Hari Ini & Mendatang Publik untuk Layar TV Lobi (Tanpa Login & Tanpa PII)")
def get_public_signage_today(
    request: Request,
    date: Optional[str] = Query(None, description="Tanggal target YYYY-MM-DD (default hari ini WIB, maks +30 hari)"),
    db: Session = Depends(get_db),
):
    from fastapi.responses import JSONResponse

    ip = _safe_client_ip(request) or (request.client.host if request.client else "unknown") or "unknown"
    if ip != "testclient":
        allowed, _, _ = get_state_backend().check_and_increment_rate_limit(
            f"rl:public_signage:{ip}",
            limit=120,
            window_seconds=60,
        )
        if not allowed:
            raise HTTPException(
                status_code=429,
                detail="Terlalu banyak permintaan jadwal TV publik. Silakan coba lagi sebentar.",
            )

    payload = _build_signage_today_payload(db, public_mode=True, target_date_str=date)
    return JSONResponse(content=payload, headers={"Cache-Control": "no-store"})


_TV_SIGNAGE_BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_TV_SIGNAGE_TEMPLATE_PATH = os.path.join(_TV_SIGNAGE_BASE_DIR, "views", "reservasi", "tv_signage.html")
_TV_ASSET_VER_CACHE: Dict[str, str] = {"ver": ""}
_TV_TEMPLATE_CACHE: Dict[str, Any] = {}


def _get_tv_asset_version() -> str:
    if _TV_ASSET_VER_CACHE["ver"]:
        return _TV_ASSET_VER_CACHE["ver"]
    import hashlib

    h = hashlib.sha256()
    pub_tdc = os.path.join(_TV_SIGNAGE_BASE_DIR, "frontend_tdc_public")
    for sub in ("assets/css", "assets/js", "assets/vendor"):
        root = os.path.join(pub_tdc, sub)
        if not os.path.exists(root):
            continue
        for dirpath, _dirs, files in sorted(os.walk(root)):
            for name in sorted(files):
                fpath = os.path.join(dirpath, name)
                try:
                    st = os.stat(fpath)
                    h.update(f"{fpath}:{st.st_mtime_ns}:{st.st_size}".encode("utf-8"))
                except OSError:
                    pass
    ver = h.hexdigest()[:10] or "v1"
    _TV_ASSET_VER_CACHE["ver"] = ver
    return ver


def _resolve_tv_base_path(request: Optional[Request]) -> str:
    from config.settings import settings

    bp = settings.app_root_path
    if not bp and request is not None:
        bp = str(request.scope.get("root_path") or "").rstrip("/")
    if not bp or bp == "/":
        return ""
    return bp if bp.startswith("/") else f"/{bp}"


def _render_tv_signage_html(request: Request) -> str:
    from config.settings import is_strict_env

    ver = _get_tv_asset_version()
    bp = _resolve_tv_base_path(request)
    cache_key = f"tv_signage:{bp}"
    cached = _TV_TEMPLATE_CACHE.get(cache_key)
    if cached and is_strict_env() and cached[1] == ver and cached[2] == bp:
        return cached[3]
    try:
        mtime_ns = os.stat(_TV_SIGNAGE_TEMPLATE_PATH).st_mtime_ns
    except OSError:
        mtime_ns = 0
    if cached and cached[0] == mtime_ns and cached[1] == ver and cached[2] == bp:
        return cached[3]
    with open(_TV_SIGNAGE_TEMPLATE_PATH, "r", encoding="utf-8") as fh:
        rendered = fh.read().replace("__ASSET_VERSION__", ver)
    rendered = re.sub(r"(?<!\.)(?<!')__BASE_PATH__(?!')", lambda _m: bp, rendered)
    _TV_TEMPLATE_CACHE[cache_key] = (mtime_ns, ver, bp, rendered)
    return rendered


@router.get("/tv", include_in_schema=False)
@router.get("/tv-jadwal", include_in_schema=False)
@router.get("/signage", include_in_schema=False)
def serve_public_tv_signage_page(request: Request):
    """Halaman publik mandiri Layar TV Jadwal Kegiatan Hari Ini (tanpa login & ramah subpath)."""
    from fastapi.responses import HTMLResponse

    return HTMLResponse(
        content=_render_tv_signage_html(request),
        headers={"Cache-Control": "no-cache"},
    )
