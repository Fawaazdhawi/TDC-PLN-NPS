# ============================================================================
# KATEGORI        : BACKEND CONTROLLER - DASHBOARD & ANALITIK RUANGAN TDC
# FUNGSI          : Agregasi metrik KPI Control Room, heatmap kepadatan 5x11,
#                   distribusi 7 hari/15 jam, klasifikasi keperluan, & utilisasi ruang.
# CARI            : [CARI: dashboard reservasi, analitik ruangan, heatmap kepadatan, day_distribution, hour_distribution, purpose_breakdown]
# TITIK UBAH UTAMA: classify_agenda_purpose, resolve_agenda_room_key, compute_room_and_period_analytics, get_dashboard, get_analytics
# ============================================================================

from datetime import datetime, date, timedelta
import re
from typing import Any, Dict, List, Optional, Sequence
from collections import Counter, defaultdict
from fastapi import APIRouter, Depends, Query
from sqlalchemy import and_, case, func
from sqlalchemy.orm import Session

from config.database import get_db
from config.timeutil import today_wib
from models import User
from models.tdc_reservasi import Room, Agenda, PresensiPeserta
from services.rbac_middleware import require_reservasi_analytics
from services.reservasi.room_meta import serialize_room

router = APIRouter(tags=["Manajemen TDC - Dashboard & Analitik"])

FULL_DAYS_ID = ("Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu")
HOURS_15_LABELS = tuple(f"{h:02d}:00" for h in range(7, 22))
PURPOSE_CATEGORIES = (
    "Pelatihan / Diklat",
    "Sertifikasi / Asesmen",
    "Rapat / Koordinasi",
    "Workshop / Praktikum",
    "Kegiatan Eksternal / Lainnya",
)

_SERTIFIKASI_KEYWORDS = (
    "sertifikasi", "asesmen", "assessment", "ujian", "kompetensi",
    "bnsp", "skk", "lsp", "sertifikat",
)
_WORKSHOP_KEYWORDS = (
    "workshop", "praktikum", "praktik", "praktek", "simulasi",
    "simulator", "bengkel", "hands-on", "hands on", "drill",
)
_PELATIHAN_KEYWORDS = (
    "diklat", "pelatihan", "training", "onboarding", "sosialisasi",
    "pembekalan", "kursus", "bimtek", "coaching", "mentoring",
    "inhouse", "in-house", "sharing session", "kuliah",
)
_RAPAT_KEYWORDS = (
    "rapat", "meeting", "koordinasi", "briefing", "evaluasi",
    "review", "konsinyering", "audiensi", "pembahasan", "diskusi",
    "rakor", "rapim", "kickoff", "kick-off",
)
_LAB_WORD_RE = re.compile(r"\blab\b")


def _ag_attr(ag: Any, key: str, default: Any = None) -> Any:
    if isinstance(ag, dict):
        return ag.get(key, default)
    return getattr(ag, key, default)


def classify_agenda_purpose(agenda: Any) -> str:
    """Klasifikasikan keperluan/tujuan pemakaian ruangan secara deterministik ke 5 kategori standar."""
    nama = str(_ag_attr(agenda, "agenda_nama", "") or "").lower()
    detail = str(_ag_attr(agenda, "agenda_detail", "") or "").lower()
    text = f"{nama} {detail}".strip()
    has_bridge = _ag_attr(agenda, "id_jadwal_pelatihan", None) is not None

    if any(kw in text for kw in _SERTIFIKASI_KEYWORDS):
        return "Sertifikasi / Asesmen"
    if any(kw in text for kw in _WORKSHOP_KEYWORDS) or _LAB_WORD_RE.search(text):
        return "Workshop / Praktikum"
    if has_bridge or any(kw in text for kw in _PELATIHAN_KEYWORDS):
        return "Pelatihan / Diklat"
    if any(kw in text for kw in _RAPAT_KEYWORDS):
        return "Rapat / Koordinasi"
    return "Kegiatan Eksternal / Lainnya"


def resolve_agenda_room_key(
    agenda: Any,
    room_ids_set: set,
    room_name_to_id: Dict[str, str],
) -> str:
    """Cocokkan `room_id` atau `agenda_tempat` ke string `room_id` kanonik bila tersedia."""
    rid_fk = _ag_attr(agenda, "room_id", None)
    if rid_fk is not None and str(rid_fk).strip() in room_ids_set:
        return str(rid_fk).strip()
    raw_tempat = str(_ag_attr(agenda, "agenda_tempat", "") or "").strip()
    if raw_tempat in room_ids_set:
        return raw_tempat
    lowered = raw_tempat.lower()
    if lowered in room_name_to_id:
        return room_name_to_id[lowered]
    return raw_tempat


def compute_room_and_period_analytics(
    *,
    agendas: Sequence[Any],
    rooms: Sequence[Room],
    pres_by_agenda: Dict[int, int],
    status_counts_by_room: Dict[str, Dict[str, int]],
    win_start_d: date,
    win_end_d: date,
    today_d: date,
    has_explicit_range: bool,
) -> Dict[str, Any]:
    """Hitung metrik analitik lengkap (heatmap 5x11, 7-hari, 15-jam, keperluan, & utilisasi per ruangan)."""
    days_labels = ["Senin", "Selasa", "Rabu", "Kamis", "Jumat"]
    hours_labels = ["07:00", "08:00", "09:00", "10:00", "11:00", "12:00", "13:00", "14:00", "15:00", "16:00", "17:00"]
    heatmap_matrix = [[0] * 11 for _ in range(5)]
    day_totals = [0] * 5
    hour_totals = [0] * 11

    day7_bookings = [0] * 7
    day7_hours = [0.0] * 7
    day7_slot_counts = [0] * 7
    hour15_counts = [0] * 15
    purpose_counts: Counter = Counter()
    purpose_hours: Dict[str, float] = defaultdict(float)

    room_ids_set = {str(r.room_id) for r in rooms}
    room_name_to_id = {
        str(r.room_nama or "").strip().lower(): str(r.room_id)
        for r in rooms
        if getattr(r, "room_nama", None)
    }

    room_hours: Dict[str, float] = defaultdict(float)
    room_counts: Dict[str, int] = defaultdict(int)
    room_presensi_totals: Dict[str, int] = defaultdict(int)
    room_day_counts: Dict[str, List[int]] = defaultdict(lambda: [0] * 7)
    room_hour_counts: Dict[str, List[int]] = defaultdict(lambda: [0] * 15)
    room_purpose_counts: Dict[str, Counter] = defaultdict(Counter)

    total_session_durations = 0.0
    valid_duration_count = 0
    observed_dates: List[date] = []

    for ag in agendas:
        s_date = str(_ag_attr(ag, "tgl_agenda", "") or "").strip()[:10]
        e_date = str(_ag_attr(ag, "tgl_selesai", "") or s_date).strip()[:10]
        s_time = str(_ag_attr(ag, "waktu", "08:00") or "08:00").strip()
        e_time = str(_ag_attr(ag, "waktu_selesai", "17:00") or "17:00").strip()
        try:
            d_start = datetime.strptime(s_date, "%Y-%m-%d").date()
            d_end = datetime.strptime(e_date, "%Y-%m-%d").date()
        except Exception:
            continue
        if d_end < d_start:
            d_end = d_start

        try:
            sh_val = int(s_time.split(":")[0])
            sm_val = int(s_time.split(":")[1]) if ":" in s_time else 0
            eh_val = int(e_time.split(":")[0]) if ":" in e_time else sh_val + 2
            em_val = int(e_time.split(":")[1]) if ":" in e_time else 0
            daily_dur = min(8.0, max(0.5, (eh_val * 60 + em_val - (sh_val * 60 + sm_val)) / 60.0))
        except Exception:
            sh_val, eh_val, em_val, daily_dur = 8, 10, 0, 3.0

        # Iris dengan jendela periode analitik agar multi-hari tercatat pada hari ke-1 s/d ke-N
        eff_start = max(d_start, win_start_d)
        eff_end = min(d_end, win_end_d)
        if eff_end < eff_start:
            continue
        span_days = min(366, (eff_end - eff_start).days + 1)
        dur = daily_dur * span_days

        total_session_durations += daily_dur
        valid_duration_count += 1
        observed_dates.append(eff_start)
        observed_dates.append(eff_end)

        try:
            sh = int(s_time.split(":")[0])
            eh = int(e_time.split(":")[0]) if ":" in e_time else sh + 2
        except Exception:
            sh, eh = 8, 10

        r_id = resolve_agenda_room_key(ag, room_ids_set, room_name_to_id)
        eh_15_excl = eh + (1 if em_val > 0 else 0)

        for day_off in range(span_days):
            cur_day = eff_start + timedelta(days=day_off)
            dow = cur_day.weekday()
            day7_bookings[dow] += 1
            day7_hours[dow] += daily_dur
            room_day_counts[r_id][dow] += 1
            if 0 <= dow <= 4:
                for h in range(max(7, sh), min(18, max(sh + 1, eh))):
                    col = h - 7
                    if 0 <= col < 11:
                        heatmap_matrix[dow][col] += 1
                        day_totals[dow] += 1
                        hour_totals[col] += 1
            for h in range(max(7, sh), min(22, max(sh + 1, eh_15_excl))):
                col15 = h - 7
                if 0 <= col15 < 15:
                    hour15_counts[col15] += 1
                    day7_slot_counts[dow] += 1
                    room_hour_counts[r_id][col15] += 1

        purpose_label = classify_agenda_purpose(ag)
        purpose_counts[purpose_label] += 1
        purpose_hours[purpose_label] += dur
        room_purpose_counts[r_id][purpose_label] += 1

        room_hours[r_id] += dur
        room_counts[r_id] += 1
        ag_id_val = _ag_attr(ag, "agenda_id", None)
        if ag_id_val is not None:
            room_presensi_totals[r_id] += int(pres_by_agenda.get(int(ag_id_val), 0))

    # Hitung kapasitas jam kerja periode aktual (10 jam kerja/hari, min 1 hari kerja)
    if has_explicit_range:
        period_start, period_end = win_start_d, win_end_d
        workdays = max(1, _count_workdays(period_start, period_end))
    elif observed_dates:
        period_start, period_end = min(observed_dates), max(observed_dates)
        workdays = max(22, _count_workdays(period_start, period_end))
    else:
        period_start, period_end = today_d - timedelta(days=30), today_d
        workdays = max(1, _count_workdays(period_start, period_end))
    capacity_hours = max(10.0, float(workdays) * 10.0)

    max_density = max(max(row) for row in heatmap_matrix) if heatmap_matrix else 1
    if max_density == 0:
        max_density = 1

    rooms_utilization = []
    for idx, r in enumerate(rooms):
        rid_str = str(r.room_id)
        meta = serialize_room(r, idx=idx)
        hrs = round(room_hours.get(rid_str, 0.0), 1)
        cnt = room_counts.get(rid_str, 0)
        occupancy = min(100.0, round((hrs / capacity_hours) * 100.0, 1))
        st_counts = status_counts_by_room.get(rid_str, {})
        rm_hours_vec = room_hour_counts.get(rid_str)
        if rm_hours_vec and sum(rm_hours_vec) > 0:
            p_idx = rm_hours_vec.index(max(rm_hours_vec))
            peak_hour_room = f"{7 + p_idx:02d}:00 - {7 + p_idx + 1:02d}:00"
        else:
            peak_hour_room = "-"
        rm_days_vec = room_day_counts.get(rid_str)
        if rm_days_vec and sum(rm_days_vec) > 0:
            d_idx = rm_days_vec.index(max(rm_days_vec))
            busiest_day_room = FULL_DAYS_ID[d_idx]
        else:
            busiest_day_room = "-"
        rm_purp_cnt = room_purpose_counts.get(rid_str)
        top_purpose_room = rm_purp_cnt.most_common(1)[0][0] if rm_purp_cnt else "-"

        rooms_utilization.append({
            "room_id": r.room_id,
            "room_nama": r.room_nama,
            "room_kapasitas": r.room_kapasitas or 0,
            "room_lantai": meta["room_lantai"],
            "room_kategori": meta["room_kategori"],
            "booking_count": cnt,
            "approved_count": int(st_counts.get("approved", 0)),
            "pending_count": int(st_counts.get("pending", 0)),
            "rejected_count": int(st_counts.get("rejected", 0)),
            "total_hours": hrs,
            "occupancy_rate": occupancy,
            "peak_hour_room": peak_hour_room,
            "busiest_day_room": busiest_day_room,
            "top_purpose": top_purpose_room,
            "total_presensi_peserta": int(room_presensi_totals.get(rid_str, 0)),
        })

    rooms_utilization.sort(key=lambda x: (x["booking_count"], x["total_hours"]), reverse=True)

    day_distribution = [
        {
            "day_index": idx,
            "day_name": FULL_DAYS_ID[idx],
            "session_hours_count": day7_slot_counts[idx],
            "total_hours": round(day7_hours[idx], 1),
            "booking_count": day7_bookings[idx],
        }
        for idx in range(7)
    ]

    total_h15 = sum(hour15_counts)
    hour_distribution = [
        {
            "hour_label": HOURS_15_LABELS[idx],
            "session_count": hour15_counts[idx],
            "pct": round((hour15_counts[idx] / total_h15) * 100.0, 1) if total_h15 > 0 else 0.0,
        }
        for idx in range(15)
    ]

    total_purp = sum(purpose_counts.values())
    purpose_breakdown = [
        {
            "purpose": cat,
            "count": int(purpose_counts.get(cat, 0)),
            "total_hours": round(purpose_hours.get(cat, 0.0), 1),
            "pct": round((purpose_counts.get(cat, 0) / total_purp) * 100.0, 1) if total_purp > 0 else 0.0,
        }
        for cat in PURPOSE_CATEGORIES
    ]
    purpose_breakdown.sort(key=lambda x: (x["count"], x["total_hours"]), reverse=True)

    busiest_day = days_labels[day_totals.index(max(day_totals))] if day_totals else "Senin"
    if any(day7_bookings):
        best_d7 = max(range(7), key=lambda i: (day7_bookings[i], day7_hours[i], day7_slot_counts[i]))
        busiest_day_all = FULL_DAYS_ID[best_d7]
    else:
        busiest_day_all = "Senin"

    peak_idx = hour_totals.index(max(hour_totals)) if hour_totals else 1
    peak_hour = f"{hours_labels[peak_idx]} - {int(hours_labels[peak_idx].split(':')[0]) + 1:02d}:00"
    avg_duration = round(total_session_durations / max(1, valid_duration_count), 1)
    top_room_name = rooms_utilization[0]["room_nama"] if rooms_utilization else "-"
    top_purpose_name = purpose_breakdown[0]["purpose"] if total_purp > 0 else "-"

    return {
        "period": {
            "start_date": period_start.isoformat(),
            "end_date": period_end.isoformat(),
            "workdays": workdays,
            "capacity_hours": capacity_hours,
        },
        "heatmap": {"days": days_labels, "hours": hours_labels, "matrix": heatmap_matrix, "max_value": max_density},
        "day_distribution": day_distribution,
        "hour_distribution": hour_distribution,
        "purpose_breakdown": purpose_breakdown,
        "rooms_utilization": rooms_utilization,
        "insights": {
            "busiest_day": busiest_day,
            "busiest_day_all": busiest_day_all,
            "peak_hour": peak_hour,
            "top_room": top_room_name,
            "top_purpose": top_purpose_name,
            "avg_duration": f"{avg_duration} Jam / Sesi",
            "total_active_agendas": len(agendas),
            "total_presensi_peserta": sum(u["total_presensi_peserta"] for u in rooms_utilization),
            "total_hours_all": round(sum(u["total_hours"] for u in rooms_utilization), 1),
        },
    }


def _count_workdays(d_start: date, d_end: date) -> int:
    """Hitung jumlah hari kerja (Senin–Jumat) inklusif dalam rentang [d_start, d_end]."""
    if d_end < d_start:
        return 0
    total_days = (d_end - d_start).days + 1
    full_weeks, remainder = divmod(total_days, 7)
    workdays = full_weeks * 5
    start_wd = d_start.weekday()
    for offset in range(remainder):
        if (start_wd + offset) % 7 < 5:
            workdays += 1
    return workdays


# Mengembalikan ringkasan KPI Control Room TDC (total ruang, status agenda, dan sebaran jam mulai)
@router.get("/api/dashboard", summary="Ringkasan Metrik Control Room TDC")
def get_dashboard(db: Session = Depends(get_db), user=Depends(require_reservasi_analytics)) -> Dict[str, Any]:
    today_str = today_wib().isoformat()
    effective_end_date = case(
        ((Agenda.tgl_selesai.isnot(None)) & (Agenda.tgl_selesai != ""), Agenda.tgl_selesai),
        else_=Agenda.tgl_agenda,
    )
    room_cnt_sq = db.query(func.count(Room.room_id)).scalar_subquery()
    user_cnt_sq = db.query(func.count(User.id_user)).filter(User.deleted_at.is_(None)).scalar_subquery()

    kpi = db.query(
        room_cnt_sq.label("total_rooms"),
        user_cnt_sq.label("total_users"),
        func.count(Agenda.agenda_id).label("total_agendas"),
        func.coalesce(func.sum(case((Agenda.jenis_agenda == 0, 1), else_=0)), 0).label("pending"),
        func.coalesce(func.sum(case((Agenda.jenis_agenda == 1, 1), else_=0)), 0).label("approved"),
        func.coalesce(func.sum(case((Agenda.jenis_agenda == 2, 1), else_=0)), 0).label("rejected"),
        func.coalesce(
            func.sum(
                case(
                    (and_(Agenda.tgl_agenda <= today_str, effective_end_date >= today_str), 1),
                    else_=0,
                )
            ),
            0,
        ).label("today_agendas"),
    ).one()

    total_rooms = int(kpi.total_rooms or 0)
    total_users = int(kpi.total_users or 0)
    total_agendas = int(kpi.total_agendas or 0)
    pending = int(kpi.pending or 0)
    approved = int(kpi.approved or 0)
    rejected = int(kpi.rejected or 0)
    today_agendas = int(kpi.today_agendas or 0)

    c_harian = [0] * 24
    for (waktu_val,) in db.query(Agenda.waktu).all():
        if waktu_val:
            try:
                hour = int(str(waktu_val).split(":")[0].strip())
                if 1 <= hour <= 23:
                    c_harian[hour - 1] += 1
                elif hour == 0:
                    c_harian[23] += 1
            except Exception:
                pass

    return {
        "status": True,
        "message": "Data dashboard berhasil dimuat",
        "data": {
            "total_ruangan": total_rooms,
            "total_agenda": total_agendas,
            "countPending": pending,
            "countApproved": approved,
            "countRejected": rejected,
            "countRoom": total_rooms,
            "total_users": total_users,
            "agenda_hari_ini": today_agendas,
            "cHarian": c_harian,
            "cjJenis": ["Baru", "Disetujui", "Ditolak"],
            "cjJumlah": [pending, approved, rejected],
        },
    }


@router.get("/api/dashboard/count_new_order", summary="Jumlah Pesanan Baru yang Belum Diproses")
def count_new_order(db: Session = Depends(get_db), user=Depends(require_reservasi_analytics)):
    pending = db.query(func.count(Agenda.agenda_id)).filter(Agenda.jenis_agenda == 0).scalar() or 0
    return {"status": True, "data": int(pending)}


# Menghitung analitik pemanfaatan ruang & periode dengan query batch tanpa N+1
@router.get("/api/dashboard/analytics", summary="Analitik Utilisasi & Heatmap Kepadatan Ruangan")
def get_analytics(
    start_date: Optional[str] = Query(None, description="Batas awal periode YYYY-MM-DD (default -365 hari WIB)"),
    end_date: Optional[str] = Query(None, description="Batas akhir periode YYYY-MM-DD (default +365 hari WIB)"),
    db: Session = Depends(get_db),
    user=Depends(require_reservasi_analytics),
) -> Dict[str, Any]:
    today_d = today_wib()
    has_explicit_range = bool(start_date or end_date)
    try:
        win_start_d = datetime.strptime(start_date.strip(), "%Y-%m-%d").date() if start_date else (today_d - timedelta(days=365))
    except ValueError:
        win_start_d = today_d - timedelta(days=365)
    try:
        win_end_d = datetime.strptime(end_date.strip(), "%Y-%m-%d").date() if end_date else (today_d + timedelta(days=365))
    except ValueError:
        win_end_d = today_d + timedelta(days=365)
    if win_end_d < win_start_d:
        win_start_d, win_end_d = win_end_d, win_start_d

    win_start_s = win_start_d.isoformat()
    win_end_s = win_end_d.isoformat()
    effective_end_date = case(
        ((Agenda.tgl_selesai.isnot(None)) & (Agenda.tgl_selesai != ""), Agenda.tgl_selesai),
        else_=Agenda.tgl_agenda,
    )

    agendas = (
        db.query(Agenda)
        .filter(
            Agenda.jenis_agenda.in_([0, 1]),
            Agenda.tgl_agenda <= win_end_s,
            effective_end_date >= win_start_s,
        )
        .limit(5000)
        .all()
    )
    rooms = db.query(Room).order_by(Room.room_id.asc()).all()

    room_ids_set = {str(r.room_id) for r in rooms}
    room_name_to_id = {
        str(r.room_nama or "").strip().lower(): str(r.room_id)
        for r in rooms
        if r.room_nama
    }

    # 1 query agregasi status (disetujui/pending/ditolak) per ruangan dalam jendela periode
    status_rows = (
        db.query(
            Agenda.room_id,
            Agenda.agenda_tempat,
            func.coalesce(func.sum(case((Agenda.jenis_agenda == 1, 1), else_=0)), 0).label("approved_cnt"),
            func.coalesce(func.sum(case((Agenda.jenis_agenda == 0, 1), else_=0)), 0).label("pending_cnt"),
            func.coalesce(func.sum(case((Agenda.jenis_agenda == 2, 1), else_=0)), 0).label("rejected_cnt"),
        )
        .filter(
            Agenda.tgl_agenda <= win_end_s,
            effective_end_date >= win_start_s,
        )
        .group_by(Agenda.room_id, Agenda.agenda_tempat)
        .all()
    )
    status_counts_by_room: Dict[str, Dict[str, int]] = defaultdict(lambda: {"approved": 0, "pending": 0, "rejected": 0})
    for r_fk, r_tempat, app_c, pen_c, rej_c in status_rows:
        key = resolve_agenda_room_key({"room_id": r_fk, "agenda_tempat": r_tempat}, room_ids_set, room_name_to_id)
        status_counts_by_room[key]["approved"] += int(app_c or 0)
        status_counts_by_room[key]["pending"] += int(pen_c or 0)
        status_counts_by_room[key]["rejected"] += int(rej_c or 0)

    # 1 batch query agregasi PresensiPeserta per agenda_id dalam jendela periode (0 N+1)
    pres_rows = (
        db.query(
            PresensiPeserta.agenda_id,
            func.count(PresensiPeserta.presensi_id).label("cnt"),
        )
        .join(Agenda, Agenda.agenda_id == PresensiPeserta.agenda_id)
        .filter(
            Agenda.jenis_agenda.in_([0, 1]),
            Agenda.tgl_agenda <= win_end_s,
            effective_end_date >= win_start_s,
        )
        .group_by(PresensiPeserta.agenda_id)
        .all()
    )
    pres_by_agenda = {int(aid): int(cnt or 0) for aid, cnt in pres_rows if aid is not None}

    data = compute_room_and_period_analytics(
        agendas=agendas,
        rooms=rooms,
        pres_by_agenda=pres_by_agenda,
        status_counts_by_room=status_counts_by_room,
        win_start_d=win_start_d,
        win_end_d=win_end_d,
        today_d=today_d,
        has_explicit_range=has_explicit_range,
    )

    return {
        "status": True,
        "message": "Data analitik berhasil dimuat",
        "data": data,
    }
