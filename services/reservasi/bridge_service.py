# ============================================================================
# KATEGORI        : BACKEND SERVICE - JEMBATAN MONITORING KE RESERVASI
# FUNGSI          : Auto-fill identitas pegawai PLN NPS dari Monitoring saat
#                   booking ruangan serta sinkronisasi Jadwal Pelatihan Mingguan
#                   ke agenda reservasi ruangan TDC secara terkontrol.
# CARI            : [CARI: bridge jadwal, autofill pegawai, sinkronisasi agenda ruangan, sync_jadwal_mingguan_to_agenda]
# TITIK UBAH UTAMA: parse_jadwal_date_range, get_pegawai_autofill, list_jadwal_mingguan_with_room_status, sync_jadwal_mingguan_to_agenda
# ============================================================================

"""
Jembatan Data Lintas-Modul:
1. Auto-fill identitas Pegawai PLN NPS (`public.pegawai`) saat booking ruangan di Manajemen TDC
2. Sinkronisasi Jadwal Pelatihan Mingguan (`public.jadwal_pelatihan_mingguan`) -> Reservasi Ruangan (`reservasi.agenda`)
"""

import re
import secrets
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple
from sqlalchemy import func
from sqlalchemy.orm import Session

from config.timeutil import now_utc_naive, now_wib, today_wib
from models import User, Pegawai, KodeJabatan, JadwalPelatihanMingguan
from models.tdc_reservasi import Agenda, Room
from services.nid_utils import is_placeholder_email

_ID_MONTHS = {
    "jan": 1, "januari": 1, "january": 1,
    "feb": 2, "februari": 2, "february": 2,
    "mar": 3, "maret": 3, "march": 3,
    "apr": 4, "april": 4,
    "mei": 5, "may": 5,
    "jun": 6, "juni": 6, "june": 6,
    "jul": 7, "juli": 7, "july": 7,
    "agu": 8, "agt": 8, "agustus": 8, "aug": 8, "august": 8,
    "sep": 9, "sept": 9, "september": 9,
    "okt": 10, "oktober": 10, "oct": 10, "october": 10,
    "nov": 11, "november": 11,
    "des": 12, "desember": 12, "dec": 12, "december": 12,
}


def parse_jadwal_date_range(text: Optional[str]) -> Tuple[str, str]:
    """Mengurai teks tanggal jadwal pelatihan (ISO maupun format Indonesia) menjadi pasangan YYYY-MM-DD."""
    raw = str(text or "").strip()
    today_dt = today_wib()
    today = today_dt.isoformat()
    if not raw:
        return today, today

    iso_matches = re.findall(r"\b(\d{4}-\d{2}-\d{2})\b", raw)
    if iso_matches:
        return iso_matches[0], iso_matches[-1]

    # Contoh: "2 – 6 November 2026" atau "3 Nov - 5 Nov 2026"
    norm = raw.replace("–", "-").replace("—", "-")
    year_match = re.search(r"\b((?:19|20)\d{2})\b", norm)
    year = int(year_match.group(1)) if year_match else today_dt.year
    norm_no_year = re.sub(r"\b(?:19|20)\d{2}\b", "", norm)

    tokens = re.findall(r"(\d{1,2})\s*([a-zA-Z]+)?", norm_no_year)
    days_months: List[Tuple[int, Optional[int]]] = []
    for d_str, m_str in tokens:
        d_val = int(d_str)
        if not (1 <= d_val <= 31):
            continue
        m_val = _ID_MONTHS.get((m_str or "").lower())
        days_months.append((d_val, m_val))

    if days_months:
        # Infer month from last named month if earlier days omitted month
        named_months = [m for _, m in days_months if m is not None]
        default_m = named_months[-1] if named_months else today_dt.month
        d1, m1 = days_months[0]
        d2, m2 = days_months[-1]
        m1 = m1 or (named_months[0] if named_months else default_m)
        m2 = m2 or default_m
        try:
            s_date = f"{year:04d}-{m1:02d}-{d1:02d}"
            e_date = f"{year:04d}-{m2:02d}-{d2:02d}"
            datetime.strptime(s_date, "%Y-%m-%d")
            datetime.strptime(e_date, "%Y-%m-%d")
            return s_date, e_date
        except ValueError:
            pass

    return today, today


def get_pegawai_autofill(db: Session, current_user: Dict[str, Any]) -> Dict[str, Any]:
    """Mengambil data identitas pegawai terkini untuk auto-fill form pengajuan reservasi ruangan."""
    uid = int(current_user.get("id_user") or current_user.get("user_id") or 0)
    nid = str(current_user.get("nid") or current_user.get("username") or "").strip().upper()

    peg = None
    if uid:
        u = db.query(User).filter(User.id_user == uid).first()
        if u and u.pegawai:
            peg = u.pegawai
    if not peg and nid:
        peg = db.query(Pegawai).filter(func.upper(Pegawai.nid) == nid).first()

    if not peg:
        raw_em = current_user.get("email") or current_user.get("email_korporat") or ""
        return {
            "nid": nid,
            "nama_lengkap": current_user.get("fullname") or current_user.get("nama_lengkap") or nid,
            "email_korporat": "" if is_placeholder_email(raw_em) else raw_em,
            "unit_kerja": current_user.get("unit_kerja") or "Divisi TDC",
            "nama_jabatan": current_user.get("nama_jabatan") or "",
            "kode_jabatan": current_user.get("kode_jabatan") or "",
        }

    jab = peg.jabatan if getattr(peg, "id_jabatan", None) else None
    raw_peg_em = peg.email_korporat or ""
    return {
        "id_pegawai": peg.id_pegawai,
        "nid": peg.nid,
        "nama_lengkap": peg.nama_lengkap,
        "email_korporat": "" if is_placeholder_email(raw_peg_em) else raw_peg_em,
        "unit_kerja": peg.unit_kerja or "Divisi TDC",
        "nama_jabatan": jab.nama_jabatan if jab else "",
        "kode_jabatan": jab.kode_jabatan if jab else "",
    }


def list_jadwal_mingguan_with_room_status(db: Session) -> List[Dict[str, Any]]:
    """
    Membaca jadwal pelatihan dari Website Monitoring (`public.jadwal_pelatihan_mingguan`)
    dan mencocokkannya dengan agenda ruangan TDC (`reservasi.agenda.id_jadwal_pelatihan`).
    """
    rooms_map = {str(r.room_id): r.room_nama for r in db.query(Room).all()}
    linked_agendas = (
        db.query(Agenda)
        .filter(Agenda.id_jadwal_pelatihan.isnot(None))
        .all()
    )
    agenda_by_jadwal: Dict[int, Agenda] = {}
    for ag in linked_agendas:
        if ag.id_jadwal_pelatihan is not None:
            agenda_by_jadwal[int(ag.id_jadwal_pelatihan)] = ag

    jadwals = (
        db.query(JadwalPelatihanMingguan)
        .order_by(JadwalPelatihanMingguan.id_jadwal.desc())
        .all()
    )
    result: List[Dict[str, Any]] = []
    for j in jadwals:
        linked = agenda_by_jadwal.get(int(j.id_jadwal))
        tgl_start, tgl_end = parse_jadwal_date_range(j.tanggal_pelaksanaan)
        peserta_n = int(getattr(j, "estimasi_peserta", 0) or 0)
        pic_tdc = getattr(j, "pic_tdc", None) or "Divisi TDC PLN NPS"
        lokasi = getattr(j, "lokasi_metode", None) or "TDC / Online"
        status_j = getattr(j, "status_pelaksanaan", None) or "Terjadwal"
        judul = getattr(j, "judul_pelatihan", None) or "-"
        result.append({
            "id_jadwal": j.id_jadwal,
            "periode_minggu": getattr(j, "periode_minggu", "") or "",
            "judul_pelatihan": judul,
            "nama_pelatihan": judul,
            "lembaga_penyelenggara": f"PIC: {pic_tdc}",
            "pic_tdc": pic_tdc,
            "tanggal_pelaksanaan": getattr(j, "tanggal_pelaksanaan", "") or "",
            "tanggal_mulai": (linked.tgl_agenda if linked else tgl_start),
            "tanggal_selesai": ((linked.tgl_selesai or linked.tgl_agenda) if linked else tgl_end),
            "lokasi_mode": lokasi,
            "peserta_ringkas": f"{peserta_n} Peserta" if peserta_n > 0 else "-",
            "estimasi_peserta": peserta_n,
            "status_jadwal": status_j,
            "linked_agenda_id": linked.agenda_id if linked else None,
            "linked_agenda_kode": linked.agenda_kode if linked else None,
            "linked_room_id": linked.agenda_tempat if linked else None,
            "linked_room_nama": rooms_map.get(str(linked.agenda_tempat), linked.agenda_tempat) if linked else None,
            "linked_waktu": f"{linked.waktu} - {linked.waktu_selesai}" if linked else None,
            "linked_status": linked.jenis_agenda if linked else None,
        })
    return result


def _parse_hhmm_strict(raw: Optional[str], default_val: str) -> Tuple[str, int]:
    val = (raw or default_val).strip()
    if ":" not in val:
        raise ValueError(f"Format jam tidak valid: '{val}' (wajib HH:MM).")
    parts = val.split(":")
    try:
        hh = int(parts[0])
        mm = int(parts[1])
    except (ValueError, IndexError):
        raise ValueError(f"Format jam tidak valid: '{val}' (wajib HH:MM).")
    if not (0 <= hh <= 23 and 0 <= mm <= 59):
        raise ValueError(f"Nilai jam di luar rentang 00:00–23:59: '{val}'.")
    return f"{hh:02d}:{mm:02d}", hh * 60 + mm


def _parse_hhmm_safe(raw: Optional[str], fallback_min: int) -> int:
    try:
        _, mins = _parse_hhmm_strict(raw, "00:00")
        return mins
    except ValueError:
        return fallback_min


def sync_jadwal_mingguan_to_agenda(
    db: Session,
    id_jadwal: int,
    room_id: int,
    waktu: str,
    waktu_selesai: str,
    current_user: Dict[str, Any],
    tgl_agenda: Optional[str] = None,
    tgl_selesai: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Membuat atau memperbarui reservasi ruangan resmi (status Approved) yang terhubung
    langsung ke entri `JadwalPelatihanMingguan` di modul Monitoring.
    """
    jadwal = db.query(JadwalPelatihanMingguan).filter(JadwalPelatihanMingguan.id_jadwal == int(id_jadwal)).first()
    if not jadwal:
        raise ValueError(f"Jadwal pelatihan ID {id_jadwal} tidak ditemukan di modul Monitoring.")

    room_q = db.query(Room).filter(Room.room_id == int(room_id))
    if db.bind is not None and getattr(db.bind.dialect, "name", "") == "postgresql":
        room_q = room_q.with_for_update()
    room = room_q.first()
    if not room:
        raise ValueError(f"Ruangan TDC ID {room_id} tidak ditemukan.")

    parsed_start, parsed_end = parse_jadwal_date_range(getattr(jadwal, "tanggal_pelaksanaan", ""))
    tgl_start = (tgl_agenda or "").strip() or parsed_start
    tgl_end = (tgl_selesai or "").strip() or (tgl_agenda.strip() if tgl_agenda and tgl_agenda.strip() else parsed_end)
    try:
        d_start = datetime.strptime(tgl_start, "%Y-%m-%d").date()
        d_end = datetime.strptime(tgl_end, "%Y-%m-%d").date()
    except ValueError:
        raise ValueError("Format tanggal pelatihan tidak valid (wajib YYYY-MM-DD).")
    if d_end < d_start:
        raise ValueError("Tanggal selesai pelatihan tidak boleh lebih awal dari tanggal mulai.")

    w_start, req_s_min = _parse_hhmm_strict(waktu, "08:00")
    w_end, req_e_min = _parse_hhmm_strict(waktu_selesai, "16:30")
    if req_e_min <= req_s_min:
        raise ValueError("Jam selesai pelatihan harus lebih besar dari jam mulai.")

    existing = (
        db.query(Agenda)
        .filter(Agenda.id_jadwal_pelatihan == int(id_jadwal))
        .first()
    )
    # Cek bentrok dengan agenda Approved MAUPUN Pending di ruangan & rentang tanggal sama
    candidates = (
        db.query(Agenda)
        .filter(
            Agenda.agenda_tempat == str(room.room_id),
            Agenda.jenis_agenda.in_([0, 1]),
            Agenda.tgl_agenda <= tgl_end,
        )
        .all()
    )
    for c in candidates:
        if existing and c.agenda_id == existing.agenda_id:
            continue
        c_end = str(c.tgl_selesai or c.tgl_agenda or "").strip()
        if c_end < tgl_start:
            continue
        c_s_min = _parse_hhmm_safe(c.waktu, 0)
        c_e_min = max(c_s_min + 1, _parse_hhmm_safe(c.waktu_selesai, 23 * 60 + 59))
        if req_s_min < c_e_min and req_e_min > c_s_min:
            st_lbl = "Disetujui" if c.jenis_agenda == 1 else "Menunggu Persetujuan"
            raise ValueError(
                f"Jadwal bentrok di {room.room_nama} dengan agenda '{c.agenda_nama}' ({c.tgl_agenda} {c.waktu or '08:00'}-{c.waktu_selesai or '17:00'}, {st_lbl})."
            )

    autofill = get_pegawai_autofill(db, current_user)
    uid = int(current_user.get("id_user") or current_user.get("user_id") or 1)
    judul = getattr(jadwal, "judul_pelatihan", None) or f"Pelatihan #{id_jadwal}"
    pic_tdc = getattr(jadwal, "pic_tdc", None) or "Divisi TDC"
    lokasi = getattr(jadwal, "lokasi_metode", None) or "-"
    peserta_n = int(getattr(jadwal, "estimasi_peserta", 0) or 0)
    estimasi_val = peserta_n if peserta_n > 0 else None
    detail_text = (
        f"[Bridge Pelatihan Monitoring] PIC TDC: {pic_tdc}. "
        f"Mode: {lokasi}. Estimasi Peserta: {peserta_n} orang."
    )

    from sqlalchemy.exc import IntegrityError
    from services.reservasi.presensi_service import ensure_agenda_presensi_token

    if existing:
        existing.agenda_nama = judul[:250]
        existing.agenda_detail = detail_text
        existing.agenda_tempat = str(room.room_id)
        existing.room_id = room.room_id
        existing.tgl_agenda = tgl_start
        existing.tgl_selesai = tgl_end
        existing.waktu = w_start
        existing.waktu_selesai = w_end
        existing.jenis_agenda = 1
        if estimasi_val is not None:
            existing.estimasi_peserta = estimasi_val
        existing.updated_at = now_utc_naive()
        ensure_agenda_presensi_token(existing, db)
        db.commit()
        db.refresh(existing)
        agenda_row = existing
        action_mode = "updated"
    else:
        agenda_row = None
        for _attempt in range(5):
            kode = f"TRN-{today_wib().strftime('%Y%m%d')}-{secrets.token_hex(3).upper()}"
            cand = Agenda(
                agenda_kode=kode,
                agenda_nama=judul[:250],
                agenda_detail=detail_text,
                agenda_tempat=str(room.room_id),
                room_id=room.room_id,
                tgl_agenda=tgl_start,
                tgl_selesai=tgl_end,
                waktu=w_start,
                waktu_selesai=w_end,
                jenis_agenda=1,
                agenda_pic_nama=autofill["nama_lengkap"],
                agenda_pic_email=autofill["email_korporat"],
                agenda_pic_nid=autofill["nid"],
                agenda_pic_kontak="-",
                user_id=uid,
                id_jadwal_pelatihan=int(id_jadwal),
                estimasi_peserta=estimasi_val,
            )
            ensure_agenda_presensi_token(cand, db)
            try:
                with db.begin_nested():
                    db.add(cand)
                    db.flush()
                agenda_row = cand
                break
            except IntegrityError:
                if _attempt == 4:
                    raise
        db.commit()
        db.refresh(agenda_row)
        action_mode = "created"

    # Sinkronkan juga lokasi/mode pada record pelatihan
    if room.room_nama.lower() not in (lokasi or "").lower():
        jadwal.lokasi_metode = f"Offline — {room.room_nama}"
        db.commit()

    return {
        "action": action_mode,
        "agenda_id": agenda_row.agenda_id,
        "agenda_kode": agenda_row.agenda_kode,
        "presensi_token": agenda_row.presensi_token,
        "id_jadwal_pelatihan": int(id_jadwal),
        "room_id": room.room_id,
        "room_nama": room.room_nama,
        "tgl_agenda": tgl_start,
        "tgl_selesai": tgl_end,
        "waktu": w_start,
        "waktu_selesai": w_end,
    }
