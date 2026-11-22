from datetime import datetime, date, timedelta
from typing import Any, Dict, Optional
from collections import defaultdict
from fastapi import APIRouter, Depends, Query
from sqlalchemy import and_, case, func
from sqlalchemy.orm import Session

from config.database import get_db
from config.timeutil import today_wib
from models import User
from models.tdc_reservasi import Room, Agenda
from services.rbac_middleware import require_reservasi_analytics

router = APIRouter(tags=["Manajemen TDC - Dashboard & Analitik"])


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
    rooms = db.query(Room).all()

    days_labels = ["Senin", "Selasa", "Rabu", "Kamis", "Jumat"]
    hours_labels = ["07:00", "08:00", "09:00", "10:00", "11:00", "12:00", "13:00", "14:00", "15:00", "16:00", "17:00"]
    heatmap_matrix = [[0] * 11 for _ in range(5)]
    day_totals = [0] * 5
    hour_totals = [0] * 11

    room_hours = defaultdict(float)
    room_counts = defaultdict(int)
    total_session_durations = 0.0
    valid_duration_count = 0
    observed_dates: list = []

    for ag in agendas:
        s_date = str(ag.tgl_agenda or "").strip()
        e_date = str(ag.tgl_selesai or s_date).strip()
        s_time = str(ag.waktu or "08:00").strip()
        e_time = str(ag.waktu_selesai or "17:00").strip()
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
            sh_val, eh_val, daily_dur = 8, 10, 3.0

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

        for day_off in range(span_days):
            cur_day = eff_start + timedelta(days=day_off)
            dow = cur_day.weekday()
            if 0 <= dow <= 4:
                for h in range(max(7, sh), min(18, max(sh + 1, eh))):
                    col = h - 7
                    if 0 <= col < 11:
                        heatmap_matrix[dow][col] += 1
                        day_totals[dow] += 1
                        hour_totals[col] += 1

        r_id = str(ag.agenda_tempat)
        room_hours[r_id] += dur
        room_counts[r_id] += 1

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
    for r in rooms:
        rid_str = str(r.room_id)
        hrs = round(room_hours.get(rid_str, 0.0), 1)
        cnt = room_counts.get(rid_str, 0)
        occupancy = min(100.0, round((hrs / capacity_hours) * 100.0, 1))
        rooms_utilization.append({
            "room_id": r.room_id,
            "room_nama": r.room_nama,
            "room_kapasitas": r.room_kapasitas or 0,
            "booking_count": cnt,
            "total_hours": hrs,
            "occupancy_rate": occupancy,
        })

    rooms_utilization.sort(key=lambda x: x["booking_count"], reverse=True)
    busiest_day = days_labels[day_totals.index(max(day_totals))] if day_totals else "Senin"
    peak_idx = hour_totals.index(max(hour_totals)) if hour_totals else 1
    peak_hour = f"{hours_labels[peak_idx]} - {int(hours_labels[peak_idx].split(':')[0]) + 1:02d}:00"
    avg_duration = round(total_session_durations / max(1, valid_duration_count), 1)
    top_room_name = rooms_utilization[0]["room_nama"] if rooms_utilization else "-"

    return {
        "status": True,
        "message": "Data analitik berhasil dimuat",
        "data": {
            "period": {
                "start_date": period_start.isoformat(),
                "end_date": period_end.isoformat(),
                "workdays": workdays,
                "capacity_hours": capacity_hours,
            },
            "heatmap": {"days": days_labels, "hours": hours_labels, "matrix": heatmap_matrix, "max_value": max_density},
            "rooms_utilization": rooms_utilization,
            "insights": {
                "busiest_day": busiest_day,
                "peak_hour": peak_hour,
                "top_room": top_room_name,
                "avg_duration": f"{avg_duration} Jam / Sesi",
                "total_active_agendas": len(agendas),
            },
        },
    }
