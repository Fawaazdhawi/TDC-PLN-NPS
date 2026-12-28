# ============================================================================
# KATEGORI        : BACKEND SERVICE - KODE ELLIPSE (MSO765 / FOR NPS)
# FUNGSI          : Layanan pemetaan, ringkasan KPI, daftar paginasi 10-kolom
#                   MSO765, ekspor Excel 'For NPS 0726.xlsx', CRUD & impor kamus
#                   1.133 kode resmi, deteksi saran otomatis & assign massal.
# CARI            : [CARI: kode ellipse, MSO765, For NPS 0726, master_kode_ellipse, resource_code]
# TITIK UBAH UTAMA: ensure_ellipse_catalog_seeded, get_ellipse_summary, list_ellipse_records, export_for_nps_workbook, list_master_catalog, upsert_master_kode_ellipse, import_komparasi_workbook, list_missing_resource_code, assign_resource_codes
# ============================================================================

from __future__ import annotations

import io
import json
import re
from datetime import date
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

import openpyxl
from fastapi import HTTPException, Request, status
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from sqlalchemy import and_, case, func, or_
from sqlalchemy.orm import Session

from config.timeutil import today_wib
from services.audit_service import record_audit
from services.export_security import (
    make_write_only_cell,
    sanitize_spreadsheet_row,
)
from services.import_service import (
    RESOURCE_CODE_CATALOG,
    extract_level_number,
    normalize_level_skp,
)
from services.sertifikasi_service import escape_like
from services.upload_security import (
    raise_http_for_upload_error,
    validate_spreadsheet_bytes,
)

ELLIPSE_CATALOG_JSON_PATH = Path(__file__).resolve().parent / "assets" / "ellipse_code_catalog.json"

MSO765_HEADERS: List[str] = [
    "NID",
    "RESOURCE CLASS",
    "RESOURCE CODE",
    "COMPETENCY LEVEL",
    "EFFECTIVE DATE",
    "GAINED DATE",
    "EXP DATE",
    "REQ TYPE",
    "INSTITUTE CODE",
    "PRIMARY",
]

MISSING_RC_HEADERS: List[str] = [
    "JUDUL",
    "KODE",
    "COMP LEVEL",
    "NID",
    "Nama Pegawai",
    "Unit Kerja",
    "Nomor Sertifikat",
]

NO_NID_HEADERS: List[str] = [
    "Nama Pegawai",
    "NID Tercatat",
    "Unit Kerja",
    "Level",
    "Judul Sertifikat",
    "Resource Code",
    "Nomor Sertifikat",
]

MAX_ELLIPSE_EXPORT_ROWS = 50_000

BIDANG_LABELS: Dict[str, str] = {
    "A": "Operasi",
    "B": "Pemeliharaan",
    "C": "Bisnis & Niaga",
    "D": "Engineering",
    "E": "LK3",
    "F": "Human Capital",
    "G": "Sistem Manajemen",
    "H": "Keuangan & Akuntansi",
    "I": "Hukum & Kepatuhan",
    "J": "Informasi Teknologi",
    "K": "Umum & Kesekretariatan",
    "L": "Logistik",
    "M": "Konsultan",
    "N": "Perencanaan & Pengendalian",
    "O": "Komunikasi",
    "P": "SMK2 (Keselamatan Ketenagalistrikan)",
    "Q": "Sales & Marketing",
}

_KOMPARASI_BLOCK_DEFS = [
    ("A", 1, 2, 3, 4, 5, 6),
    ("B", 8, 9, 10, 11, 12, 13),
    ("C", 15, 16, None, None, None, None),
    ("D", 19, 20, None, None, None, None),
    ("E", 23, 24, None, None, None, None),
    ("F", 27, 28, None, None, None, None),
    ("G", 31, 32, None, None, None, None),
    ("H", 35, 36, None, None, None, None),
    ("I", 39, 40, None, None, None, None),
    ("J", 44, 45, None, None, None, None),
    ("K", 48, 49, None, None, None, None),
    ("L", 52, 53, None, None, None, None),
    ("M", 56, 57, None, None, None, None),
    ("N", 59, 60, None, None, None, None),
    ("P", 62, 63, None, None, None, None),
    ("Q", 65, 66, None, None, None, None),
]

_ORGANIC_2LETTER_RE = re.compile(r"^\d{5,10}[A-Za-z]{2}$")
_VALID_MSO_NID_DIGITS_RE = re.compile(r"\d{5,}")
_VALID_RC_RE = re.compile(r"^[A-Z0-9][A-Z0-9_-]{1,19}$")
_PLANT_TAG_RE = re.compile(r"\b(PLTGU|PLTMG|PLTU|PLTG|PLTA|PLTD|PLTP|PLTS|PLTM|PLTB|PLTN)\b", re.IGNORECASE)
_TOKEN_RE = re.compile(r"[a-z0-9]+")
_STOP_WORDS = frozenset({
    "dan", "atau", "yang", "di", "ke", "dari", "pada", "untuk", "dengan", "serta",
    "unit", "tenaga", "listrik", "sertifikasi", "sertifikat", "kompetensi", "pelatihan",
    "level", "tingkat", "kelas", "batch", "tahun", "the", "of", "and", "in", "for",
    "pembinaan", "penunjukan", "lisensi", "pekerjaan",
})

_SYNONYM_MAP: Dict[str, List[str]] = {
    "perancah": ["scaffolding"],
    "scaffolding": ["perancah"],
    "damkar": ["kebakaran", "pmk"],
    "pemadam": ["kebakaran", "pmk"],
    "dozer": ["bulldozer"],
    "ak3u": ["ahli", "k3", "umum"],
    "popal": ["pengolahan", "air", "limbah"],
    "pppu": ["pencemaran", "udara"],
    "pppa": ["pencemaran", "air"],
    "smk2": ["k2", "ketenagalistrikan"],
}

_STATIC_CATALOG_CACHE: Optional[List[Dict[str, Any]]] = None


def _load_static_catalog() -> List[Dict[str, Any]]:
    global _STATIC_CATALOG_CACHE
    if _STATIC_CATALOG_CACHE is None:
        raw = json.loads(ELLIPSE_CATALOG_JSON_PATH.read_text(encoding="utf-8"))
        _STATIC_CATALOG_CACHE = raw if isinstance(raw, list) else []
    return _STATIC_CATALOG_CACHE


def is_valid_mso_nid(nid: Optional[str]) -> bool:
    if not nid:
        return False
    s = str(nid).strip()
    if not s or s.upper() in ("-", "NONE", "NULL", "N/A"):
        return False
    if s.upper().startswith("NON-NID"):
        return False
    return bool(_VALID_MSO_NID_DIGITS_RE.search(s))


def is_organic_2letter_nid(nid: Optional[str]) -> bool:
    if not nid:
        return False
    return bool(_ORGANIC_2LETTER_RE.fullmatch(str(nid).strip()))


def date_to_yyyymmdd(d: Optional[date]) -> Optional[int]:
    if not d or getattr(d, "year", 0) >= 9999:
        return None
    return int(f"{d.year:04d}{d.month:02d}{d.day:02d}")


def extract_competency_level_int(level_skp: Optional[str]) -> Optional[int]:
    return extract_level_number(level_skp)


def _norm_code(val: Optional[str]) -> str:
    return (val or "").strip().upper()


def _parse_resource_codes(resource_code: Optional[str]) -> List[str]:
    if not resource_code:
        return []
    seen = set()
    out: List[str] = []
    for tok in re.split(r"[,;\s]+", str(resource_code)):
        code = _norm_code(tok)
        if code and code != "-" and code not in seen:
            seen.add(code)
            out.append(code)
    return out


def _sanitize_export_tag(val: str, max_len: int = 18) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9]+", "", str(val or "").strip())
    return cleaned[:max_len]


def _build_export_filename(
    today: date,
    *,
    rc_list: List[str],
    bidang_kode: str,
    institute_code: str,
    nid_type: str,
    status_filter: str,
    units: List[str],
    tahun: Optional[int],
    q: str,
    include_riwayat: bool,
) -> str:
    base = f"For_NPS_{today.strftime('%m%y')}"
    tags: List[str] = []
    if rc_list:
        if len(rc_list) <= 2:
            tags.extend(_sanitize_export_tag(c, 12) for c in rc_list)
        else:
            tags.append(f"{len(rc_list)}Kode")
    if bidang_kode and bidang_kode.strip():
        tags.append(f"Bid{_sanitize_export_tag(bidang_kode, 4)}")
    if institute_code and institute_code.strip().upper() in ("D001", "D002"):
        tags.append(institute_code.strip().upper())
    nt = (nid_type or "all").strip().lower()
    if nt not in ("", "all"):
        nt_map = {
            "organic": "Organik",
            "organik": "Organik",
            "2letter": "Organik",
            "non_organic": "Non2H",
            "non-organic": "Non2H",
            "bukan_2_huruf": "Non2H",
            "invalid": "TanpaNID",
            "non_nid": "TanpaNID",
            "tanpa_nid": "TanpaNID",
        }
        tags.append(nt_map.get(nt, "NID"))
    st = (status_filter or "all").strip().upper()
    if st not in ("", "ALL"):
        tags.append(_sanitize_export_tag(st, 12))
    if units:
        if len(units) == 1:
            tags.append(_sanitize_export_tag(units[0], 16))
        else:
            tags.append(f"{len(units)}Unit")
    if tahun is not None:
        tags.append(str(int(tahun)))
    if include_riwayat:
        tags.append("Riw")
    if q and q.strip() and not tags:
        tags.append("Filtered")
    elif q and q.strip():
        tags.append("Q")
    safe_tags = [t for t in tags if t]
    if not safe_tags:
        return f"{base}.xlsx"
    suffix = "_".join(safe_tags)[:48].rstrip("_")
    return f"{base}_{suffix}.xlsx" if suffix else f"{base}.xlsx"


def _has_rc_filter(col):
    norm = func.trim(col)
    return and_(col.isnot(None), norm != "", norm != "-")


def _missing_rc_filter(col):
    norm = func.trim(col)
    return or_(col.is_(None), norm == "", norm == "-")


def _compute_status(tgl_expired: Optional[date], today: date) -> Tuple[str, bool]:
    if not tgl_expired or tgl_expired.year >= 9999:
        return "ALWAYS_ACTIVE", True
    diff = (tgl_expired - today).days
    if diff < 0:
        return "EXPIRED", False
    if diff <= 60:
        return "WARNING", False
    return "AKTIF", False


def _resolve_effective_institute(
    rc_clean: str,
    stored_inst: Optional[str],
    master_inst: Optional[str] = None,
) -> str:
    return (
        _norm_code(master_inst)
        or _norm_code(stored_inst)
        or ("D001" if rc_clean.startswith(("E", "PK")) else "D002")
    )


def _effective_institute_expr(rc_expr, stored_col, master_col):
    return func.upper(
        func.trim(
            func.coalesce(
                master_col,
                stored_col,
                case(
                    (or_(rc_expr.like("E%"), rc_expr.like("PK%")), "D001"),
                    else_="D002",
                ),
            )
        )
    )


def _match_nid_type(nid: Optional[str], nid_type: str) -> bool:
    nt = (nid_type or "all").strip().lower()
    if nt in ("", "all"):
        return True
    valid = is_valid_mso_nid(nid)
    if nt in ("invalid", "non_nid", "tanpa_nid"):
        return not valid
    org = valid and is_organic_2letter_nid(nid)
    if nt in ("organic", "organik", "2letter"):
        return org
    if nt in ("non_organic", "non-organic", "bukan_2_huruf"):
        return valid and not is_organic_2letter_nid(nid)
    return True


def _apply_status_filter_sql(q, col_exp, status_val: str, today: date):
    from datetime import timedelta
    st = (status_val or "all").strip().upper()
    if st in ("", "ALL"):
        return q
    warn_end = today + timedelta(days=60)
    if st == "ALWAYS_ACTIVE":
        return q.filter(col_exp >= date(9999, 1, 1))
    if st == "AKTIF":
        return q.filter(or_(col_exp >= date(9999, 1, 1), col_exp > warn_end))
    if st == "BERLAKU":
        return q.filter(or_(col_exp >= date(9999, 1, 1), col_exp >= today))
    if st == "WARNING":
        return q.filter(and_(col_exp >= today, col_exp <= warn_end))
    if st == "EXPIRED":
        return q.filter(and_(col_exp < today, col_exp < date(9999, 1, 1)))
    return q


def _normalize_units_param(unit_kerja: Optional[Any]) -> List[str]:
    if not unit_kerja:
        return []
    if isinstance(unit_kerja, str):
        return [u.strip() for u in unit_kerja.split(",") if u.strip()]
    out: List[str] = []
    for item in unit_kerja:
        if item and str(item).strip():
            out.append(str(item).strip())
    return out


def ensure_ellipse_catalog_seeded(db: Session) -> int:
    """Idempotent seed of 1,133 official Ellipse codes from static JSON asset."""
    from models import MasterKodeEllipse

    existing = int(db.query(func.count(MasterKodeEllipse.id_kode_ellipse)).scalar() or 0)
    if existing > 0:
        return existing

    entries = _load_static_catalog()
    if not entries:
        return 0

    objs = [
        MasterKodeEllipse(
            resource_code=str(e["resource_code"]).strip().upper()[:20],
            bidang_kode=str(e.get("bidang_kode") or "A").strip().upper()[:5],
            bidang_nama=str(e.get("bidang_nama") or "Lainnya").strip()[:100],
            judul_kompetensi=str(e.get("judul_kompetensi") or e["resource_code"]).strip()[:255],
            level_referensi=int(e["level_referensi"]) if e.get("level_referensi") is not None else None,
            jabatan=str(e.get("jabatan") or "").strip()[:200] or None,
            kemungkinan_jabatan=str(e.get("kemungkinan_jabatan") or "").strip()[:255] or None,
            kode_mso010=str(e.get("kode_mso010") or "").strip()[:30] or None,
            institute_code="D001" if str(e.get("institute_code") or "").strip().upper() == "D001" else "D002",
            sumber="KOMPARASI_NPS_0726",
            is_active=1,
        )
        for e in entries
    ]
    db.bulk_save_objects(objs)
    db.commit()
    return len(objs)


def _format_record_row(
    *,
    source_table: str,
    record_id: int,
    id_pegawai: int,
    nid: str,
    nama_lengkap: str,
    unit_kerja: str,
    resource_code: str,
    level_skp: Optional[str],
    peran_skp: Optional[str],
    tgl_terbit: Optional[date],
    tgl_expired: Optional[date],
    institute_code: Optional[str],
    judul_sertifikasi: str,
    nomor_sertifikat: str,
    tahun_sertifikasi: int,
    has_pdf: bool,
    ellipse_desc: Optional[str],
    bidang_kode: Optional[str],
    bidang_nama: Optional[str],
    today: date,
    master_institute_code: Optional[str] = None,
) -> Dict[str, Any]:
    rc_clean = _norm_code(resource_code)
    ic_clean = _resolve_effective_institute(rc_clean, institute_code, master_institute_code)
    st, is_perm = _compute_status(tgl_expired, today)
    eff_int = date_to_yyyymmdd(tgl_terbit)
    exp_int = None if is_perm else date_to_yyyymmdd(tgl_expired)
    valid_nid = is_valid_mso_nid(nid)
    return {
        "source_table": source_table,
        "id_sertifikasi": record_id,
        "id_pegawai": id_pegawai,
        # 10 Kolom baku MSO765 (For NPS 0726.xlsx)
        "nid": nid,
        "resource_class": "C",
        "resource_code": rc_clean,
        "competency_level": extract_competency_level_int(level_skp),
        "effective_date": eff_int,
        "gained_date": eff_int,
        "exp_date": exp_int,
        "req_type": None,
        "institute_code": ic_clean,
        "primary": "N",
        # Kolom konteks UI Monitoring
        "nama_lengkap": nama_lengkap,
        "unit_kerja": unit_kerja or "",
        "judul_sertifikasi": judul_sertifikasi or "",
        "nomor_sertifikat": nomor_sertifikat or "",
        "tahun_sertifikasi": tahun_sertifikasi,
        "level_skp": level_skp or "",
        "peran_skp": peran_skp or "",
        "tgl_terbit": tgl_terbit.isoformat() if tgl_terbit else None,
        "tgl_expired": None if is_perm else (tgl_expired.isoformat() if tgl_expired else None),
        "status_masa_berlaku": st,
        "is_permanent": is_perm,
        "has_pdf": bool(has_pdf),
        "is_valid_mso_nid": valid_nid,
        "is_organic_nid": valid_nid and is_organic_2letter_nid(nid),
        "ellipse_desc": ellipse_desc or "",
        "bidang_kode": bidang_kode or "",
        "bidang_nama": bidang_nama or "",
    }


def get_ellipse_summary(db: Session) -> Dict[str, Any]:
    from models import MasterKodeEllipse, Pegawai, RiwayatSertifikasi, Sertifikasi

    total_master = ensure_ellipse_catalog_seeded(db)
    today = today_wib()

    # Load master catalog map first so institute_code uses canonical SSOT
    master_rows = (
        db.query(
            MasterKodeEllipse.resource_code,
            MasterKodeEllipse.bidang_kode,
            MasterKodeEllipse.bidang_nama,
            MasterKodeEllipse.judul_kompetensi,
            MasterKodeEllipse.institute_code,
        )
        .filter(MasterKodeEllipse.is_active == 1)
        .all()
    )
    master_map = {r[0]: r for r in master_rows}
    master_inst_map = {r[0].upper(): r[4] for r in master_rows if r[0]}

    # 1. Aggregated counts for active sertifikasi (1 SQL query)
    rows_agg = (
        db.query(
            Sertifikasi.resource_code,
            Sertifikasi.institute_code,
            Sertifikasi.tgl_expired,
            Pegawai.nid,
            Pegawai.unit_kerja,
            Sertifikasi.tahun_sertifikasi,
        )
        .join(Pegawai, Sertifikasi.id_pegawai == Pegawai.id_pegawai)
        .filter(
            Sertifikasi.deleted_at.is_(None),
            Pegawai.deleted_at.is_(None),
        )
        .all()
    )

    total_sert = len(rows_agg)
    with_code = 0
    missing_code = 0
    organic_cnt = 0
    non_organic_cnt = 0
    invalid_nid_cnt = 0
    d001_cnt = 0
    d002_cnt = 0
    aktif_warn_cnt = 0
    expired_cnt = 0
    permanent_cnt = 0
    rc_counts: Dict[str, int] = {}
    units_set = set()
    years_set = set()

    for rc, ic, tgl_exp, nid, unit, yr in rows_agg:
        if unit:
            units_set.add(unit)
        if yr:
            years_set.add(int(yr))
        rc_clean = _norm_code(rc)
        if not rc_clean or rc_clean == "-":
            missing_code += 1
            continue
        with_code += 1
        rc_counts[rc_clean] = rc_counts.get(rc_clean, 0) + 1
        if not is_valid_mso_nid(nid):
            invalid_nid_cnt += 1
        elif is_organic_2letter_nid(nid):
            organic_cnt += 1
        else:
            non_organic_cnt += 1
        ic_clean = _resolve_effective_institute(rc_clean, ic, master_inst_map.get(rc_clean))
        if ic_clean == "D001":
            d001_cnt += 1
        else:
            d002_cnt += 1
        st, is_perm = _compute_status(tgl_exp, today)
        if is_perm:
            permanent_cnt += 1
            aktif_warn_cnt += 1
        elif st in ("AKTIF", "WARNING"):
            aktif_warn_cnt += 1
        else:
            expired_cnt += 1

    # 2. Riwayat count with RC (exclude soft-deleted parent sertifikasi & pegawai)
    riwayat_with_code = int(
        db.query(func.count(RiwayatSertifikasi.id_riwayat))
        .join(Pegawai, RiwayatSertifikasi.id_pegawai == Pegawai.id_pegawai)
        .join(Sertifikasi, RiwayatSertifikasi.id_sertifikasi_asal == Sertifikasi.id_sertifikasi)
        .filter(
            Pegawai.deleted_at.is_(None),
            Sertifikasi.deleted_at.is_(None),
            _has_rc_filter(RiwayatSertifikasi.resource_code),
        )
        .scalar()
        or 0
    )

    bidang_counts: Dict[str, Dict[str, Any]] = {}
    for code, b_kode, b_nama, _judul, _ic in master_rows:
        entry = bidang_counts.setdefault(b_kode, {"kode": b_kode, "nama": b_nama, "catalog_count": 0, "used_records": 0})
        entry["catalog_count"] += 1
        entry["used_records"] += rc_counts.get(code, 0)

    top_codes = []
    for code, cnt in sorted(rc_counts.items(), key=lambda x: (-x[1], x[0]))[:50]:
        m = master_map.get(code)
        top_codes.append({
            "resource_code": code,
            "judul_kompetensi": m[3] if m else code,
            "bidang_kode": m[1] if m else "",
            "institute_code": m[4] if m else "",
            "count": cnt,
        })

    used_codes = []
    for code, cnt in sorted(rc_counts.items(), key=lambda x: x[0]):
        m = master_map.get(code)
        used_codes.append({
            "resource_code": code,
            "judul_kompetensi": m[3] if m else code,
            "bidang_kode": m[1] if m else "",
            "institute_code": m[4] if m else "",
            "count": cnt,
        })

    return {
        "status": "success",
        "kpi": {
            "total_sertifikasi": total_sert,
            "total_with_code": with_code,
            "total_missing_code": missing_code,
            "coverage_pct": round((with_code * 100.0 / total_sert), 2) if total_sert else 0.0,
            "distinct_codes_used": len(rc_counts),
            "total_master_codes": len(master_rows) or total_master,
            "organic_2letter_count": organic_cnt,
            "non_organic_count": non_organic_cnt,
            "invalid_nid_count": invalid_nid_cnt,
            "d001_count": d001_cnt,
            "d002_count": d002_cnt,
            "aktif_warning_count": aktif_warn_cnt,
            "expired_count": expired_cnt,
            "permanent_count": permanent_cnt,
            "riwayat_with_code": riwayat_with_code,
        },
        "filter_options": {
            "bidang": sorted(bidang_counts.values(), key=lambda x: x["kode"]),
            "units": sorted(units_set),
            "years": sorted(years_set, reverse=True),
            "top_codes": top_codes,
            "used_codes": used_codes,
        },
    }


def _query_ellipse_sertifikasi_rows(
    db: Session,
    *,
    q: str = "",
    resource_code: str = "",
    bidang_kode: str = "",
    institute_code: str = "",
    nid_type: str = "all",
    status_filter: str = "all",
    unit_kerja: Optional[Any] = None,
    tahun: Optional[int] = None,
    today: date,
):
    from models import MasterKodeEllipse, Pegawai, Sertifikasi

    rc_expr = func.upper(func.trim(Sertifikasi.resource_code))
    qry = (
        db.query(
            Sertifikasi.id_sertifikasi,
            Sertifikasi.id_pegawai,
            Pegawai.nid,
            Pegawai.nama_lengkap,
            Pegawai.unit_kerja,
            Sertifikasi.resource_code,
            Sertifikasi.level_skp,
            Sertifikasi.peran_skp,
            Sertifikasi.tgl_terbit,
            Sertifikasi.tgl_expired,
            Sertifikasi.institute_code,
            Sertifikasi.judul_sertifikasi,
            Sertifikasi.nomor_sertifikat,
            Sertifikasi.tahun_sertifikasi,
            Sertifikasi.id_dokumen,
            MasterKodeEllipse.judul_kompetensi,
            MasterKodeEllipse.bidang_kode,
            MasterKodeEllipse.bidang_nama,
            MasterKodeEllipse.institute_code,
        )
        .join(Pegawai, Sertifikasi.id_pegawai == Pegawai.id_pegawai)
        .outerjoin(MasterKodeEllipse, rc_expr == MasterKodeEllipse.resource_code)
        .filter(
            Sertifikasi.deleted_at.is_(None),
            Pegawai.deleted_at.is_(None),
            _has_rc_filter(Sertifikasi.resource_code),
        )
    )

    rc_list = _parse_resource_codes(resource_code)
    if len(rc_list) == 1:
        qry = qry.filter(rc_expr == rc_list[0])
    elif len(rc_list) > 1:
        qry = qry.filter(rc_expr.in_(rc_list))
    if bidang_kode and bidang_kode.strip():
        qry = qry.filter(MasterKodeEllipse.bidang_kode == bidang_kode.strip().upper())
    if institute_code and institute_code.strip().upper() in ("D001", "D002"):
        ic_up = institute_code.strip().upper()
        qry = qry.filter(
            _effective_institute_expr(rc_expr, Sertifikasi.institute_code, MasterKodeEllipse.institute_code) == ic_up
        )
    units = _normalize_units_param(unit_kerja)
    if units:
        qry = qry.filter(Pegawai.unit_kerja.in_(units))
    if tahun is not None:
        qry = qry.filter(Sertifikasi.tahun_sertifikasi == int(tahun))
    qry = _apply_status_filter_sql(qry, Sertifikasi.tgl_expired, status_filter, today)

    clean_q = (q or "").strip()
    if clean_q:
        like = f"%{escape_like(clean_q)}%"
        qry = qry.filter(
            or_(
                Pegawai.nid.ilike(like, escape="\\"),
                Pegawai.nama_lengkap.ilike(like, escape="\\"),
                Pegawai.unit_kerja.ilike(like, escape="\\"),
                Sertifikasi.resource_code.ilike(like, escape="\\"),
                Sertifikasi.judul_sertifikasi.ilike(like, escape="\\"),
                Sertifikasi.nomor_sertifikat.ilike(like, escape="\\"),
                MasterKodeEllipse.judul_kompetensi.ilike(like, escape="\\"),
            )
        )

    # Dialect-neutral nid_type filter (PG uses ~, SQLite falls back cleanly in Python)
    is_pg = db.bind is not None and db.bind.dialect.name == "postgresql"
    nt = (nid_type or "all").strip().lower()
    needs_py_nid_filter = False
    if nt in ("organic", "organik", "2letter"):
        if is_pg:
            qry = qry.filter(
                and_(
                    ~func.upper(func.trim(Pegawai.nid)).like("NON-NID%"),
                    Pegawai.nid.op("~")(r"^[0-9]{5,10}[A-Za-z]{2}$"),
                )
            )
        else:
            needs_py_nid_filter = True
    elif nt in ("non_organic", "non-organic", "bukan_2_huruf"):
        if is_pg:
            qry = qry.filter(
                and_(
                    ~func.upper(func.trim(Pegawai.nid)).like("NON-NID%"),
                    Pegawai.nid.op("~")(r"[0-9]{5,}"),
                    ~Pegawai.nid.op("~")(r"^[0-9]{5,10}[A-Za-z]{2}$"),
                )
            )
        else:
            needs_py_nid_filter = True
    elif nt in ("invalid", "non_nid", "tanpa_nid"):
        if is_pg:
            qry = qry.filter(
                or_(
                    Pegawai.nid.is_(None),
                    func.upper(func.trim(Pegawai.nid)).like("NON-NID%"),
                    ~Pegawai.nid.op("~")(r"[0-9]{5,}"),
                )
            )
        else:
            needs_py_nid_filter = True

    return qry, needs_py_nid_filter


def list_ellipse_records(
    db: Session,
    *,
    q: str = "",
    resource_code: str = "",
    bidang_kode: str = "",
    institute_code: str = "",
    nid_type: str = "all",
    status_filter: str = "all",
    unit_kerja: Optional[Any] = None,
    tahun: Optional[int] = None,
    include_riwayat: bool = False,
    page: int = 1,
    limit: int = 50,
) -> Dict[str, Any]:
    from models import MasterKodeEllipse, Pegawai, RiwayatSertifikasi

    ensure_ellipse_catalog_seeded(db)
    today = today_wib()
    eff_limit = min(200, max(1, int(limit or 50)))
    eff_page = max(1, int(page or 1))

    qry, needs_py_nid = _query_ellipse_sertifikasi_rows(
        db,
        q=q,
        resource_code=resource_code,
        bidang_kode=bidang_kode,
        institute_code=institute_code,
        nid_type=nid_type,
        status_filter=status_filter,
        unit_kerja=unit_kerja,
        tahun=tahun,
        today=today,
    )

    items: List[Dict[str, Any]] = []
    if not include_riwayat and not needs_py_nid:
        from models import Sertifikasi
        total = int(qry.count())
        pages = max(1, (total + eff_limit - 1) // eff_limit)
        if eff_page > pages:
            eff_page = pages
        rows = (
            qry.order_by(
                Sertifikasi.resource_code.asc(),
                Sertifikasi.tgl_terbit.desc(),
                Sertifikasi.id_sertifikasi.desc(),
            )
            .offset((eff_page - 1) * eff_limit)
            .limit(eff_limit)
            .all()
        )
        for r in rows:
            items.append(_format_record_row(
                source_table="sertifikasi",
                record_id=r[0],
                id_pegawai=r[1],
                nid=r[2] or "",
                nama_lengkap=r[3] or "",
                unit_kerja=r[4] or "",
                resource_code=r[5] or "",
                level_skp=r[6],
                peran_skp=r[7],
                tgl_terbit=r[8],
                tgl_expired=r[9],
                institute_code=r[10],
                judul_sertifikasi=r[11] or "",
                nomor_sertifikat=r[12] or "",
                tahun_sertifikasi=r[13] or 0,
                has_pdf=bool(r[14]),
                ellipse_desc=r[15],
                bidang_kode=r[16],
                bidang_nama=r[17],
                today=today,
                master_institute_code=r[18],
            ))
    else:
        from models import Sertifikasi
        all_rows = qry.order_by(
            Sertifikasi.resource_code.asc(),
            Sertifikasi.tgl_terbit.desc(),
            Sertifikasi.id_sertifikasi.desc(),
        ).all()
        for r in all_rows:
            if not _match_nid_type(r[2], nid_type):
                continue
            items.append(_format_record_row(
                source_table="sertifikasi",
                record_id=r[0],
                id_pegawai=r[1],
                nid=r[2] or "",
                nama_lengkap=r[3] or "",
                unit_kerja=r[4] or "",
                resource_code=r[5] or "",
                level_skp=r[6],
                peran_skp=r[7],
                tgl_terbit=r[8],
                tgl_expired=r[9],
                institute_code=r[10],
                judul_sertifikasi=r[11] or "",
                nomor_sertifikat=r[12] or "",
                tahun_sertifikasi=r[13] or 0,
                has_pdf=bool(r[14]),
                ellipse_desc=r[15],
                bidang_kode=r[16],
                bidang_nama=r[17],
                today=today,
                master_institute_code=r[18],
            ))

        if include_riwayat:
            rc_r_expr = func.upper(func.trim(RiwayatSertifikasi.resource_code))
            rq = (
                db.query(
                    RiwayatSertifikasi.id_riwayat,
                    RiwayatSertifikasi.id_pegawai,
                    Pegawai.nid,
                    Pegawai.nama_lengkap,
                    Pegawai.unit_kerja,
                    RiwayatSertifikasi.resource_code,
                    RiwayatSertifikasi.level_skp,
                    RiwayatSertifikasi.peran_skp,
                    RiwayatSertifikasi.tgl_terbit_lama,
                    RiwayatSertifikasi.tgl_expired_lama,
                    RiwayatSertifikasi.institute_code,
                    RiwayatSertifikasi.judul_sertifikasi_lama,
                    RiwayatSertifikasi.nomor_sertifikat_lama,
                    RiwayatSertifikasi.tahun_sertifikasi_lama,
                    RiwayatSertifikasi.id_dokumen,
                    MasterKodeEllipse.judul_kompetensi,
                    MasterKodeEllipse.bidang_kode,
                    MasterKodeEllipse.bidang_nama,
                    MasterKodeEllipse.institute_code,
                )
                .join(Pegawai, RiwayatSertifikasi.id_pegawai == Pegawai.id_pegawai)
                .join(Sertifikasi, RiwayatSertifikasi.id_sertifikasi_asal == Sertifikasi.id_sertifikasi)
                .outerjoin(MasterKodeEllipse, rc_r_expr == MasterKodeEllipse.resource_code)
                .filter(
                    Pegawai.deleted_at.is_(None),
                    Sertifikasi.deleted_at.is_(None),
                    _has_rc_filter(RiwayatSertifikasi.resource_code),
                )
            )
            rc_list = _parse_resource_codes(resource_code)
            if len(rc_list) == 1:
                rq = rq.filter(rc_r_expr == rc_list[0])
            elif len(rc_list) > 1:
                rq = rq.filter(rc_r_expr.in_(rc_list))
            if bidang_kode and bidang_kode.strip():
                rq = rq.filter(MasterKodeEllipse.bidang_kode == bidang_kode.strip().upper())
            if institute_code and institute_code.strip().upper() in ("D001", "D002"):
                ic_up = institute_code.strip().upper()
                rq = rq.filter(
                    _effective_institute_expr(rc_r_expr, RiwayatSertifikasi.institute_code, MasterKodeEllipse.institute_code) == ic_up
                )
            units = _normalize_units_param(unit_kerja)
            if units:
                rq = rq.filter(Pegawai.unit_kerja.in_(units))
            if tahun is not None:
                rq = rq.filter(RiwayatSertifikasi.tahun_sertifikasi_lama == int(tahun))
            rq = _apply_status_filter_sql(rq, RiwayatSertifikasi.tgl_expired_lama, status_filter, today)
            clean_q = (q or "").strip()
            if clean_q:
                like = f"%{escape_like(clean_q)}%"
                rq = rq.filter(
                    or_(
                        Pegawai.nid.ilike(like, escape="\\"),
                        Pegawai.nama_lengkap.ilike(like, escape="\\"),
                        RiwayatSertifikasi.resource_code.ilike(like, escape="\\"),
                        RiwayatSertifikasi.judul_sertifikasi_lama.ilike(like, escape="\\"),
                        RiwayatSertifikasi.nomor_sertifikat_lama.ilike(like, escape="\\"),
                        MasterKodeEllipse.judul_kompetensi.ilike(like, escape="\\"),
                    )
                )
            for r in rq.order_by(RiwayatSertifikasi.tgl_terbit_lama.desc()).all():
                if not _match_nid_type(r[2], nid_type):
                    continue
                items.append(_format_record_row(
                    source_table="riwayat",
                    record_id=r[0],
                    id_pegawai=r[1],
                    nid=r[2] or "",
                    nama_lengkap=r[3] or "",
                    unit_kerja=r[4] or "",
                    resource_code=r[5] or "",
                    level_skp=r[6],
                    peran_skp=r[7],
                    tgl_terbit=r[8],
                    tgl_expired=r[9],
                    institute_code=r[10],
                    judul_sertifikasi=r[11] or "",
                    nomor_sertifikat=r[12] or "",
                    tahun_sertifikasi=r[13] or 0,
                    has_pdf=bool(r[14]),
                    ellipse_desc=r[15],
                    bidang_kode=r[16],
                    bidang_nama=r[17],
                    today=today,
                    master_institute_code=r[18],
                ))

        total = len(items)
        pages = max(1, (total + eff_limit - 1) // eff_limit)
        if eff_page > pages:
            eff_page = pages
        start = (eff_page - 1) * eff_limit
        items = items[start:start + eff_limit]

    return {
        "status": "success",
        "data": items,
        "total": total,
        "page": eff_page,
        "limit": eff_limit,
        "pages": pages,
        "has_more": eff_page < pages,
    }


def _write_wo_sheet(
    wb: openpyxl.Workbook,
    title: str,
    headers: List[str],
    rows: Iterable[List[Any]],
    warn: bool = False,
    widths: Optional[List[int]] = None,
) -> None:
    safe_title = re.sub(r"[\\/*?:\[\]]", "_", title).strip()[:31] or "Sheet"
    ws = wb.create_sheet(title=safe_title)
    fill_color = "FFF2CC" if warn else "DCE6F1"
    header_fill = PatternFill(start_color=fill_color, end_color=fill_color, fill_type="solid")
    header_font = Font(name="Calibri", size=11, bold=True, color="000000")
    header_align = Alignment(horizontal="center", vertical="center", wrap_text=True)
    data_font = Font(name="Calibri", size=11, color="000000")
    data_align_center = Alignment(horizontal="center", vertical="center")
    data_align_left = Alignment(horizontal="left", vertical="center")
    thin = Side(style="thin", color="D9D9D9")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)

    col_widths = widths or ([16, 16, 16, 18, 15, 14, 14, 12, 16, 11] if not warn else [40, 12, 14, 16, 28, 28, 24])
    for idx, w in enumerate(col_widths, start=1):
        ws.column_dimensions[get_column_letter(idx)].width = w

    ws.append([
        make_write_only_cell(ws, h, font=header_font, fill=header_fill, alignment=header_align, border=border)
        for h in headers
    ])

    is_no_nid_sheet = warn and headers == NO_NID_HEADERS
    left_cols = (1, 2, 3, 5, 7) if is_no_nid_sheet else ((1, 5, 6, 7) if warn else ())
    for r in rows:
        safe_r = sanitize_spreadsheet_row(r)
        styled = []
        for c_idx, val in enumerate(safe_r, start=1):
            al = data_align_left if c_idx in left_cols else data_align_center
            styled.append(make_write_only_cell(ws, val, font=data_font, alignment=al, border=border, sanitize=False))
        ws.append(styled)


def export_for_nps_workbook(
    db: Session,
    *,
    q: str = "",
    resource_code: str = "",
    bidang_kode: str = "",
    institute_code: str = "",
    nid_type: str = "all",
    status_filter: str = "all",
    unit_kerja: Optional[Any] = None,
    tahun: Optional[int] = None,
    include_riwayat: bool = False,
    sheet_mode: str = "by_institute",
    include_missing: bool = True,
    current_user: Optional[Dict[str, Any]] = None,
    request: Optional[Request] = None,
) -> Tuple[bytes, str]:
    from models import Pegawai, RiwayatSertifikasi, Sertifikasi

    ensure_ellipse_catalog_seeded(db)
    today = today_wib()

    qry, _needs_py = _query_ellipse_sertifikasi_rows(
        db,
        q=q,
        resource_code=resource_code,
        bidang_kode=bidang_kode,
        institute_code=institute_code,
        nid_type=nid_type,
        status_filter=status_filter,
        unit_kerja=unit_kerja,
        tahun=tahun,
        today=today,
    )
    rows_q = qry.order_by(Sertifikasi.resource_code.asc(), Pegawai.nid.asc(), Sertifikasi.tgl_terbit.desc())
    rows = rows_q.all() if _needs_py else rows_q.limit(MAX_ELLIPSE_EXPORT_ROWS).all()

    records: List[Dict[str, Any]] = []
    for r in rows:
        if len(records) >= MAX_ELLIPSE_EXPORT_ROWS:
            break
        if not _match_nid_type(r[2], nid_type):
            continue
        records.append(_format_record_row(
            source_table="sertifikasi",
            record_id=r[0],
            id_pegawai=r[1],
            nid=r[2] or "",
            nama_lengkap=r[3] or "",
            unit_kerja=r[4] or "",
            resource_code=r[5] or "",
            level_skp=r[6],
            peran_skp=r[7],
            tgl_terbit=r[8],
            tgl_expired=r[9],
            institute_code=r[10],
            judul_sertifikasi=r[11] or "",
            nomor_sertifikat=r[12] or "",
            tahun_sertifikasi=r[13] or 0,
            has_pdf=bool(r[14]),
            ellipse_desc=r[15],
            bidang_kode=r[16],
            bidang_nama=r[17],
            today=today,
            master_institute_code=r[18],
        ))

    rc_list = _parse_resource_codes(resource_code)
    units_norm = _normalize_units_param(unit_kerja)

    if include_riwayat and len(records) < MAX_ELLIPSE_EXPORT_ROWS:
        remain = MAX_ELLIPSE_EXPORT_ROWS - len(records)
        from models import MasterKodeEllipse
        rc_r_expr = func.upper(func.trim(RiwayatSertifikasi.resource_code))
        rq = (
            db.query(
                RiwayatSertifikasi.id_riwayat,
                RiwayatSertifikasi.id_pegawai,
                Pegawai.nid,
                Pegawai.nama_lengkap,
                Pegawai.unit_kerja,
                RiwayatSertifikasi.resource_code,
                RiwayatSertifikasi.level_skp,
                RiwayatSertifikasi.peran_skp,
                RiwayatSertifikasi.tgl_terbit_lama,
                RiwayatSertifikasi.tgl_expired_lama,
                RiwayatSertifikasi.institute_code,
                RiwayatSertifikasi.judul_sertifikasi_lama,
                RiwayatSertifikasi.nomor_sertifikat_lama,
                RiwayatSertifikasi.tahun_sertifikasi_lama,
                RiwayatSertifikasi.id_dokumen,
                MasterKodeEllipse.judul_kompetensi,
                MasterKodeEllipse.bidang_kode,
                MasterKodeEllipse.bidang_nama,
                MasterKodeEllipse.institute_code,
            )
            .join(Pegawai, RiwayatSertifikasi.id_pegawai == Pegawai.id_pegawai)
            .join(Sertifikasi, RiwayatSertifikasi.id_sertifikasi_asal == Sertifikasi.id_sertifikasi)
            .outerjoin(MasterKodeEllipse, rc_r_expr == MasterKodeEllipse.resource_code)
            .filter(
                Pegawai.deleted_at.is_(None),
                Sertifikasi.deleted_at.is_(None),
                _has_rc_filter(RiwayatSertifikasi.resource_code),
            )
        )
        if len(rc_list) == 1:
            rq = rq.filter(rc_r_expr == rc_list[0])
        elif len(rc_list) > 1:
            rq = rq.filter(rc_r_expr.in_(rc_list))
        if bidang_kode and bidang_kode.strip():
            rq = rq.filter(MasterKodeEllipse.bidang_kode == bidang_kode.strip().upper())
        if institute_code and institute_code.strip().upper() in ("D001", "D002"):
            ic_up = institute_code.strip().upper()
            rq = rq.filter(
                _effective_institute_expr(rc_r_expr, RiwayatSertifikasi.institute_code, MasterKodeEllipse.institute_code) == ic_up
            )
        if units_norm:
            rq = rq.filter(Pegawai.unit_kerja.in_(units_norm))
        if tahun is not None:
            rq = rq.filter(RiwayatSertifikasi.tahun_sertifikasi_lama == int(tahun))
        rq = _apply_status_filter_sql(rq, RiwayatSertifikasi.tgl_expired_lama, status_filter, today)
        clean_q = (q or "").strip()
        if clean_q:
            like = f"%{escape_like(clean_q)}%"
            rq = rq.filter(
                or_(
                    Pegawai.nid.ilike(like, escape="\\"),
                    Pegawai.nama_lengkap.ilike(like, escape="\\"),
                    RiwayatSertifikasi.resource_code.ilike(like, escape="\\"),
                    RiwayatSertifikasi.judul_sertifikasi_lama.ilike(like, escape="\\"),
                    RiwayatSertifikasi.nomor_sertifikat_lama.ilike(like, escape="\\"),
                    MasterKodeEllipse.judul_kompetensi.ilike(like, escape="\\"),
                )
            )
        riw_rows = rq.all() if _needs_py else rq.limit(remain).all()
        for r in riw_rows:
            if len(records) >= MAX_ELLIPSE_EXPORT_ROWS:
                break
            if not _match_nid_type(r[2], nid_type):
                continue
            records.append(_format_record_row(
                source_table="riwayat",
                record_id=r[0],
                id_pegawai=r[1],
                nid=r[2] or "",
                nama_lengkap=r[3] or "",
                unit_kerja=r[4] or "",
                resource_code=r[5] or "",
                level_skp=r[6],
                peran_skp=r[7],
                tgl_terbit=r[8],
                tgl_expired=r[9],
                institute_code=r[10],
                judul_sertifikasi=r[11] or "",
                nomor_sertifikat=r[12] or "",
                tahun_sertifikasi=r[13] or 0,
                has_pdf=bool(r[14]),
                ellipse_desc=r[15],
                bidang_kode=r[16],
                bidang_nama=r[17],
                today=today,
                master_institute_code=r[18],
            ))

    wb = openpyxl.Workbook(write_only=True)
    buckets: Dict[str, List[List[Any]]] = {}
    no_nid_rows: List[List[Any]] = []
    seen_export_keys = set()
    deduped_count = 0
    mode = (sheet_mode or "by_institute").strip().lower()

    for rec in records:
        if not rec["is_valid_mso_nid"]:
            no_nid_rows.append([
                rec["nama_lengkap"],
                rec["nid"] or "-",
                rec["unit_kerja"] or "-",
                rec["level_skp"] or "-",
                rec["judul_sertifikasi"],
                rec["resource_code"],
                rec["nomor_sertifikat"],
            ])
            continue

        if mode == "by_nid":
            s_name = "Organik (2 Huruf)" if rec["is_organic_nid"] else "Bukan 2 Huruf"
        else:
            base = "K3 & BNSP" if rec["institute_code"] == "D001" else "DJK"
            s_name = base if rec["is_organic_nid"] else f"{base} (Bukan 2 Huruf)"

        dedup_key = (
            s_name,
            rec["nid"].strip().upper(),
            rec["resource_code"],
            rec["competency_level"],
            rec["effective_date"],
            rec["gained_date"],
            rec["exp_date"],
            rec["institute_code"],
        )
        if dedup_key in seen_export_keys:
            deduped_count += 1
            continue
        seen_export_keys.add(dedup_key)

        row_vals = [
            rec["nid"],
            "C",
            rec["resource_code"],
            rec["competency_level"],
            rec["effective_date"],
            rec["gained_date"],
            rec["exp_date"],
            None,
            rec["institute_code"],
            "N",
        ]
        buckets.setdefault(s_name, []).append(row_vals)

    sheet_order = (
        ["Organik (2 Huruf)", "Bukan 2 Huruf"]
        if mode == "by_nid"
        else ["DJK", "K3 & BNSP", "DJK (Bukan 2 Huruf)", "K3 & BNSP (Bukan 2 Huruf)"]
    )
    created = 0
    for s_name in sheet_order:
        if buckets.get(s_name):
            _write_wo_sheet(wb, s_name, MSO765_HEADERS, buckets[s_name], warn=False)
            created += 1

    if no_nid_rows:
        _write_wo_sheet(
            wb,
            "Tidak ada NID",
            NO_NID_HEADERS,
            no_nid_rows,
            warn=True,
            widths=[28, 22, 24, 14, 38, 16, 24],
        )
        created += 1

    missing_count = 0
    has_code_specific_filter = bool(
        rc_list
        or (bidang_kode and bidang_kode.strip())
        or (institute_code and institute_code.strip().upper() in ("D001", "D002"))
    )
    if include_missing and not has_code_specific_filter:
        mq = (
            db.query(
                Sertifikasi.judul_sertifikasi,
                Sertifikasi.level_skp,
                Pegawai.nid,
                Pegawai.nama_lengkap,
                Pegawai.unit_kerja,
                Sertifikasi.nomor_sertifikat,
            )
            .join(Pegawai, Sertifikasi.id_pegawai == Pegawai.id_pegawai)
            .filter(
                Sertifikasi.deleted_at.is_(None),
                Pegawai.deleted_at.is_(None),
                _missing_rc_filter(Sertifikasi.resource_code),
            )
        )
        if units_norm:
            mq = mq.filter(Pegawai.unit_kerja.in_(units_norm))
        if tahun is not None:
            mq = mq.filter(Sertifikasi.tahun_sertifikasi == int(tahun))
        mq = _apply_status_filter_sql(mq, Sertifikasi.tgl_expired, status_filter, today)
        clean_q = (q or "").strip()
        if clean_q:
            like = f"%{escape_like(clean_q)}%"
            mq = mq.filter(
                or_(
                    Pegawai.nid.ilike(like, escape="\\"),
                    Pegawai.nama_lengkap.ilike(like, escape="\\"),
                    Pegawai.unit_kerja.ilike(like, escape="\\"),
                    Sertifikasi.judul_sertifikasi.ilike(like, escape="\\"),
                    Sertifikasi.nomor_sertifikat.ilike(like, escape="\\"),
                    Sertifikasi.peran_skp.ilike(like, escape="\\"),
                )
            )
        m_rows = []
        for mr in mq.order_by(Sertifikasi.judul_sertifikasi.asc()).limit(MAX_ELLIPSE_EXPORT_ROWS).all():
            if not _match_nid_type(mr[2], nid_type):
                continue
            m_rows.append([
                mr[0] or "",
                "",
                mr[1] or "-",
                mr[2] or "",
                mr[3] or "",
                mr[4] or "",
                mr[5] or "",
            ])
        missing_count = len(m_rows)
        if m_rows:
            _write_wo_sheet(wb, "Tidak ada Resource Code", MISSING_RC_HEADERS, m_rows, warn=True)
            created += 1

    if created == 0:
        _write_wo_sheet(wb, "For NPS", MSO765_HEADERS, [], warn=False)

    buf = io.BytesIO()
    wb.save(buf)

    filename = _build_export_filename(
        today,
        rc_list=rc_list,
        bidang_kode=bidang_kode,
        institute_code=institute_code,
        nid_type=nid_type,
        status_filter=status_filter,
        units=units_norm,
        tahun=tahun,
        q=q,
        include_riwayat=include_riwayat,
    )
    if current_user is not None:
        filter_parts: List[str] = []
        if rc_list:
            filter_parts.append(f"kode={','.join(rc_list)}")
        if bidang_kode and bidang_kode.strip():
            filter_parts.append(f"bidang={bidang_kode.strip().upper()}")
        if institute_code and institute_code.strip().upper() in ("D001", "D002"):
            filter_parts.append(f"inst={institute_code.strip().upper()}")
        if (nid_type or "all").strip().lower() not in ("", "all"):
            filter_parts.append(f"nid={nid_type.strip().lower()}")
        if (status_filter or "all").strip().upper() not in ("", "ALL"):
            filter_parts.append(f"status={status_filter.strip().upper()}")
        if units_norm:
            filter_parts.append(f"unit={','.join(units_norm[:3])}{'...' if len(units_norm) > 3 else ''}")
        if tahun is not None:
            filter_parts.append(f"tahun={int(tahun)}")
        if include_riwayat:
            filter_parts.append("riwayat=ya")
        if q and q.strip():
            filter_parts.append(f"q='{q.strip()[:40]}'")
        filter_note = f" | filter: {'; '.join(filter_parts)}" if filter_parts else " | keseluruhan"
        record_audit(
            "EXPORT_ELLIPSE_FOR_NPS",
            "Kode Ellipse",
            filename[:40],
            (
                f"Ekspor MSO765 '{filename}': {len(records) - len(no_nid_rows) - deduped_count} baris unik, "
                f"{deduped_count} duplikat diringkas, {len(no_nid_rows)} tanpa NID valid, "
                f"{missing_count} belum ber-kode (mode={mode}{filter_note})."
            ),
            current_user,
            request=request,
            db=db,
        )
        db.commit()

    return buf.getvalue(), filename


def list_master_catalog(
    db: Session,
    *,
    q: str = "",
    bidang_kode: str = "",
    institute_code: str = "",
    usage: str = "all",
    sort: str = "usage_desc",
    page: int = 1,
    limit: int = 50,
) -> Dict[str, Any]:
    from models import MasterKodeEllipse, Pegawai, Sertifikasi

    ensure_ellipse_catalog_seeded(db)
    eff_limit = min(200, max(1, int(limit or 50)))
    eff_page = max(1, int(page or 1))

    # 1 aggregated usage query (zero N+1)
    usage_rows = (
        db.query(
            func.upper(func.trim(Sertifikasi.resource_code)),
            func.count(Sertifikasi.id_sertifikasi),
            func.count(func.distinct(Sertifikasi.id_pegawai)),
        )
        .join(Pegawai, Sertifikasi.id_pegawai == Pegawai.id_pegawai)
        .filter(
            Sertifikasi.deleted_at.is_(None),
            Pegawai.deleted_at.is_(None),
            _has_rc_filter(Sertifikasi.resource_code),
        )
        .group_by(func.upper(func.trim(Sertifikasi.resource_code)))
        .all()
    )
    usage_map = {r[0]: (int(r[1]), int(r[2])) for r in usage_rows}

    qry = db.query(MasterKodeEllipse).filter(MasterKodeEllipse.is_active == 1)
    if bidang_kode and bidang_kode.strip():
        qry = qry.filter(MasterKodeEllipse.bidang_kode == bidang_kode.strip().upper())
    if institute_code and institute_code.strip().upper() in ("D001", "D002"):
        qry = qry.filter(MasterKodeEllipse.institute_code == institute_code.strip().upper())
    clean_q = (q or "").strip()
    if clean_q:
        like = f"%{escape_like(clean_q)}%"
        qry = qry.filter(
            or_(
                MasterKodeEllipse.resource_code.ilike(like, escape="\\"),
                MasterKodeEllipse.judul_kompetensi.ilike(like, escape="\\"),
                MasterKodeEllipse.jabatan.ilike(like, escape="\\"),
                MasterKodeEllipse.kemungkinan_jabatan.ilike(like, escape="\\"),
                MasterKodeEllipse.kode_mso010.ilike(like, escape="\\"),
                MasterKodeEllipse.bidang_nama.ilike(like, escape="\\"),
            )
        )

    entries = qry.all()
    items: List[Dict[str, Any]] = []
    usg_filter = (usage or "all").strip().lower()
    for e in entries:
        sert_cnt, peg_cnt = usage_map.get(e.resource_code.upper(), (0, 0))
        if usg_filter == "used" and sert_cnt == 0:
            continue
        if usg_filter == "unused" and sert_cnt > 0:
            continue
        d = e.to_dict()
        d["sertifikat_count"] = sert_cnt
        d["pegawai_count"] = peg_cnt
        items.append(d)

    sort_key = (sort or "usage_desc").strip().lower()
    if sort_key == "code_asc":
        items.sort(key=lambda x: x["resource_code"])
    elif sort_key == "title_asc":
        items.sort(key=lambda x: (x["judul_kompetensi"] or "").lower())
    elif sort_key == "bidang_asc":
        items.sort(key=lambda x: (x["bidang_kode"], x["resource_code"]))
    else:
        items.sort(key=lambda x: (-x["sertifikat_count"], x["resource_code"]))

    total = len(items)
    pages = max(1, (total + eff_limit - 1) // eff_limit)
    if eff_page > pages:
        eff_page = pages
    start = (eff_page - 1) * eff_limit
    page_items = items[start:start + eff_limit]

    return {
        "status": "success",
        "data": page_items,
        "total": total,
        "page": eff_page,
        "limit": eff_limit,
        "pages": pages,
        "has_more": eff_page < pages,
    }


def upsert_master_kode_ellipse(
    db: Session,
    payload: Dict[str, Any],
    current_user: Dict[str, Any],
    request: Optional[Request] = None,
    target_code: Optional[str] = None,
) -> Dict[str, Any]:
    from models import MasterKodeEllipse

    ensure_ellipse_catalog_seeded(db)
    code = _norm_code(target_code or payload.get("resource_code"))
    if not code or not _VALID_RC_RE.fullmatch(code):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Resource Code wajib 2–20 karakter huruf/angka (mis. PK21, K002, AP02).",
        )
    judul = re.sub(r"\s+", " ", str(payload.get("judul_kompetensi") or "").strip())
    if not judul:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Judul / keterangan kompetensi wajib diisi.")

    bidang_kode = _norm_code(payload.get("bidang_kode")) or (code[0] if code[0].isalpha() else "A")
    bidang_kode = bidang_kode[:5]
    bidang_nama = re.sub(r"\s+", " ", str(payload.get("bidang_nama") or BIDANG_LABELS.get(bidang_kode, f"Bidang {bidang_kode}")).strip())[:100]
    inst = _norm_code(payload.get("institute_code")) or ("D001" if bidang_kode in ("E", "P") else "D002")
    if inst not in ("D001", "D002"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Institute Code harus 'D001' atau 'D002'.")

    lvl_raw = payload.get("level_referensi")
    lvl_val: Optional[int] = None
    if lvl_raw not in (None, "", "-"):
        try:
            lv = int(lvl_raw)
            if 1 <= lv <= 9:
                lvl_val = lv
            else:
                raise HTTPException(status_code=400, detail="Level referensi harus antara 1 dan 9.")
        except ValueError:
            raise HTTPException(status_code=400, detail="Level referensi harus berupa angka 1–9.")

    jab = str(payload.get("jabatan") or "").strip()[:200] or None
    kem = str(payload.get("kemungkinan_jabatan") or "").strip()[:255] or None
    mso = str(payload.get("kode_mso010") or "").strip()[:30] or None

    row = db.query(MasterKodeEllipse).filter(MasterKodeEllipse.resource_code == code).first()
    is_new = row is None
    if row is None:
        row = MasterKodeEllipse(resource_code=code, sumber="ADMIN_MANUAL", is_active=1)
        db.add(row)
    row.bidang_kode = bidang_kode
    row.bidang_nama = bidang_nama
    row.judul_kompetensi = judul[:255]
    row.level_referensi = lvl_val
    row.jabatan = jab
    row.kemungkinan_jabatan = kem
    row.kode_mso010 = mso
    row.institute_code = inst
    row.is_active = 1
    db.flush()

    record_audit(
        "CREATE_KODE_ELLIPSE" if is_new else "UPDATE_KODE_ELLIPSE",
        "Master Kode Ellipse",
        code,
        f"{'Menambah' if is_new else 'Memperbarui'} kode Ellipse {code}: {judul} (Bidang {bidang_kode}, {inst}).",
        current_user,
        request=request,
        db=db,
    )
    db.commit()
    db.refresh(row)
    return {"status": "success", "is_new": is_new, "data": row.to_dict()}


def import_komparasi_workbook(
    db: Session,
    content: bytes,
    filename: str,
    current_user: Dict[str, Any],
    request: Optional[Request] = None,
) -> Dict[str, Any]:
    from models import MasterKodeEllipse

    try:
        validate_spreadsheet_bytes(content, filename=filename or "komparasi.xlsx", allowed_kinds=("xlsx",))
    except Exception as exc:
        raise_http_for_upload_error(exc)

    try:
        wb = openpyxl.load_workbook(io.BytesIO(content), data_only=True, read_only=True)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Gagal membuka berkas Excel: {type(exc).__name__}")

    if "Kode Baru" not in wb.sheetnames:
        wb.close()
        raise HTTPException(status_code=400, detail="Sheet 'Kode Baru' tidak ditemukan pada file Komparasi Kode Ellipse.")

    parsed: Dict[str, Dict[str, Any]] = {}
    try:
        ws = wb["Kode Baru"]
        bidang_map = dict(BIDANG_LABELS)
        for r_idx, row in enumerate(ws.iter_rows(values_only=True), 1):
            if 3 <= r_idx <= 19 and len(row) > 2:
                k = str(row[1] or "").strip().upper()
                v = str(row[2] or "").strip()
                if re.fullmatch(r"[A-Z]", k) and v and k not in ("N", "P", "Q"):
                    bidang_map[k] = v
                continue
            if r_idx < 23:
                continue
            for bname, c_code, c_judul, c_lvl, c_jab, c_kem, c_mso in _KOMPARASI_BLOCK_DEFS:
                if len(row) > c_code and row[c_code]:
                    code = str(row[c_code]).strip().upper()
                    if not code or code in ("KODE", "NONE") or not _VALID_RC_RE.fullmatch(code):
                        continue
                    judul = re.sub(r"\s+", " ", str(row[c_judul]).strip()) if c_judul is not None and len(row) > c_judul and row[c_judul] else ""
                    judul = judul.replace("Kebakarn", "Kebakaran").replace("kebakarn", "kebakaran")
                    lvl = None
                    if c_lvl is not None and len(row) > c_lvl and row[c_lvl] is not None:
                        try:
                            lf = float(row[c_lvl])
                            if 1 <= lf <= 9:
                                lvl = int(round(lf))
                        except (ValueError, TypeError):
                            lvl = None
                    jab = re.sub(r"\s+", " ", str(row[c_jab]).strip()) if c_jab is not None and len(row) > c_jab and row[c_jab] else ""
                    kem = re.sub(r"\s+", " ", str(row[c_kem]).strip()) if c_kem is not None and len(row) > c_kem and row[c_kem] else ""
                    mso = re.sub(r"\s+", " ", str(row[c_mso]).strip()) if c_mso is not None and len(row) > c_mso and row[c_mso] else ""
                    inst = "D001" if bname in ("E", "P") or "K3" in judul.upper() or "SMK2" in judul.upper() or "BNSP" in judul.upper() else "D002"
                    if code not in parsed:
                        parsed[code] = {
                            "resource_code": code,
                            "bidang_kode": bname,
                            "bidang_nama": bidang_map.get(bname, f"Bidang {bname}")[:100],
                            "judul_kompetensi": (judul or code)[:255],
                            "level_referensi": lvl,
                            "jabatan": jab[:200] or None,
                            "kemungkinan_jabatan": kem[:255] or None,
                            "kode_mso010": mso[:30] or None,
                            "institute_code": inst,
                        }
    finally:
        wb.close()

    if not parsed:
        raise HTTPException(status_code=400, detail="Tidak ada entri kode Ellipse valid yang terbaca dari sheet 'Kode Baru'.")

    existing_map = {m.resource_code.upper(): m for m in db.query(MasterKodeEllipse).all()}
    added = 0
    updated = 0
    for code, data in parsed.items():
        row = existing_map.get(code)
        if row is None:
            db.add(MasterKodeEllipse(**data, sumber="IMPORT_KOMPARASI", is_active=1))
            added += 1
        else:
            changed = False
            for col in ("bidang_kode", "bidang_nama", "judul_kompetensi", "level_referensi", "jabatan", "kemungkinan_jabatan", "kode_mso010", "institute_code"):
                if getattr(row, col) != data[col]:
                    setattr(row, col, data[col])
                    changed = True
            if row.is_active != 1:
                row.is_active = 1
                changed = True
            if changed:
                updated += 1

    record_audit(
        "IMPORT_KOMPARASI_ELLIPSE",
        "Master Kode Ellipse",
        (filename or "komparasi.xlsx")[:40],
        f"Impor kamus Kode Ellipse '{filename}': {len(parsed)} terbaca ({added} baru, {updated} diperbarui).",
        current_user,
        request=request,
        db=db,
    )
    db.commit()

    return {
        "status": "success",
        "total_read": len(parsed),
        "added_count": added,
        "updated_count": updated,
        "message": f"Kamus Kode Ellipse berhasil diperbarui: {added} kode baru, {updated} kode diperbarui (total terbaca {len(parsed)}).",
    }


def _tokenize_title(text: str) -> set[str]:
    toks = _TOKEN_RE.findall((text or "").lower())
    out = set()
    for t in toks:
        if len(t) <= 1 or t in _STOP_WORDS:
            continue
        out.add(t)
        for syn in _SYNONYM_MAP.get(t, ()):
            out.add(syn)
    return out


def _build_suggestion_index(catalog_rows: List[Tuple[str, str, Optional[int], str]]) -> List[Dict[str, Any]]:
    idx = []
    for code, judul, lvl, inst in catalog_rows:
        m = _PLANT_TAG_RE.search(judul or "")
        idx.append({
            "code": code,
            "judul": judul,
            "level": lvl,
            "institute": inst,
            "tokens": _tokenize_title(judul),
            "plant": m.group(1).upper() if m else "",
        })
    return idx


def suggest_resource_code_for_title(
    judul: str,
    peran_skp: Optional[str] = None,
    level_skp: Optional[str] = None,
    index: Optional[List[Dict[str, Any]]] = None,
) -> Optional[Dict[str, Any]]:
    combined = f"{judul or ''} {peran_skp or ''}".strip()
    if not combined:
        return None
    low = combined.lower()
    catalog_map = {it["code"]: it for it in (index or [])}

    # 1. Explicit curated rules (high confidence)
    for keywords, code, default_inst, default_title in RESOURCE_CODE_CATALOG:
        if any(k in low for k in keywords):
            entry = catalog_map.get(code)
            return {
                "suggested_code": code,
                "suggested_desc": entry["judul"] if entry else default_title,
                "suggested_institute": entry["institute"] if entry else default_inst,
                "suggestion_score": 0.95,
            }

    if not index:
        return None

    # 2. Token-Jaccard + plant tag + level match
    q_tokens = _tokenize_title(combined)
    if not q_tokens:
        return None
    q_plant_m = _PLANT_TAG_RE.search(combined)
    q_plant = q_plant_m.group(1).upper() if q_plant_m else ""
    q_lvl = extract_competency_level_int(level_skp)

    best: Optional[Dict[str, Any]] = None
    best_score = 0.0
    for it in index:
        c_tokens = it["tokens"]
        if not c_tokens:
            continue
        inter = len(q_tokens & c_tokens)
        if inter == 0:
            continue
        union = len(q_tokens | c_tokens)
        score = inter / union
        if inter >= 2:
            score += 0.12
        if q_plant and it["plant"] == q_plant:
            score += 0.15
        elif q_plant and it["plant"] and it["plant"] != q_plant:
            score -= 0.18
        if q_lvl is not None and it["level"] == q_lvl:
            score += 0.10
        if score > best_score:
            best_score = score
            best = it

    if best and best_score >= 0.45:
        return {
            "suggested_code": best["code"],
            "suggested_desc": best["judul"],
            "suggested_institute": best["institute"],
            "suggestion_score": round(min(0.99, best_score), 2),
        }
    return None


def list_missing_resource_code(
    db: Session,
    *,
    q: str = "",
    unit_kerja: Optional[Any] = None,
    tahun: Optional[int] = None,
    status_filter: str = "all",
    has_level_only: bool = False,
    page: int = 1,
    limit: int = 50,
) -> Dict[str, Any]:
    from models import MasterKodeEllipse, Pegawai, Sertifikasi

    ensure_ellipse_catalog_seeded(db)
    today = today_wib()
    eff_limit = min(200, max(1, int(limit or 50)))
    eff_page = max(1, int(page or 1))

    qry = (
        db.query(
            Sertifikasi.id_sertifikasi,
            Sertifikasi.id_pegawai,
            Pegawai.nid,
            Pegawai.nama_lengkap,
            Pegawai.unit_kerja,
            Sertifikasi.judul_sertifikasi,
            Sertifikasi.nomor_sertifikat,
            Sertifikasi.level_skp,
            Sertifikasi.peran_skp,
            Sertifikasi.institute_code,
            Sertifikasi.tahun_sertifikasi,
            Sertifikasi.tgl_terbit,
            Sertifikasi.tgl_expired,
            Sertifikasi.id_dokumen,
        )
        .join(Pegawai, Sertifikasi.id_pegawai == Pegawai.id_pegawai)
        .filter(
            Sertifikasi.deleted_at.is_(None),
            Pegawai.deleted_at.is_(None),
            _missing_rc_filter(Sertifikasi.resource_code),
        )
    )

    units = _normalize_units_param(unit_kerja)
    if units:
        qry = qry.filter(Pegawai.unit_kerja.in_(units))
    if tahun is not None:
        qry = qry.filter(Sertifikasi.tahun_sertifikasi == int(tahun))
    if has_level_only:
        qry = qry.filter(
            Sertifikasi.level_skp.isnot(None),
            func.trim(Sertifikasi.level_skp) != "",
            func.trim(Sertifikasi.level_skp) != "-",
        )
    qry = _apply_status_filter_sql(qry, Sertifikasi.tgl_expired, status_filter, today)

    clean_q = (q or "").strip()
    if clean_q:
        like = f"%{escape_like(clean_q)}%"
        qry = qry.filter(
            or_(
                Pegawai.nid.ilike(like, escape="\\"),
                Pegawai.nama_lengkap.ilike(like, escape="\\"),
                Pegawai.unit_kerja.ilike(like, escape="\\"),
                Sertifikasi.judul_sertifikasi.ilike(like, escape="\\"),
                Sertifikasi.nomor_sertifikat.ilike(like, escape="\\"),
                Sertifikasi.peran_skp.ilike(like, escape="\\"),
            )
        )

    total = int(qry.count())
    pages = max(1, (total + eff_limit - 1) // eff_limit)
    if eff_page > pages:
        eff_page = pages

    rows = (
        qry.order_by(Sertifikasi.level_skp.desc().nullslast(), Sertifikasi.tgl_terbit.desc(), Sertifikasi.id_sertifikasi.desc())
        .offset((eff_page - 1) * eff_limit)
        .limit(eff_limit)
        .all()
    )

    # Load catalog index once for current page suggestions (<=200 items)
    cat_rows = (
        db.query(
            MasterKodeEllipse.resource_code,
            MasterKodeEllipse.judul_kompetensi,
            MasterKodeEllipse.level_referensi,
            MasterKodeEllipse.institute_code,
        )
        .filter(MasterKodeEllipse.is_active == 1)
        .all()
    )
    sug_index = _build_suggestion_index(cat_rows)

    data: List[Dict[str, Any]] = []
    for r in rows:
        st, is_perm = _compute_status(r[12], today)
        sug = suggest_resource_code_for_title(r[5] or "", r[8], r[7], index=sug_index)
        data.append({
            "id_sertifikasi": r[0],
            "id_pegawai": r[1],
            "nid": r[2] or "",
            "nama_lengkap": r[3] or "",
            "unit_kerja": r[4] or "",
            "judul_sertifikasi": r[5] or "",
            "nomor_sertifikat": r[6] or "",
            "level_skp": r[7] or "",
            "peran_skp": r[8] or "",
            "institute_code": r[9] or "",
            "tahun_sertifikasi": r[10] or 0,
            "tgl_terbit": r[11].isoformat() if r[11] else None,
            "tgl_expired": None if is_perm else (r[12].isoformat() if r[12] else None),
            "status_masa_berlaku": st,
            "is_permanent": is_perm,
            "has_pdf": bool(r[13]),
            "suggestion": sug,
        })

    return {
        "status": "success",
        "data": data,
        "total": total,
        "page": eff_page,
        "limit": eff_limit,
        "pages": pages,
        "has_more": eff_page < pages,
    }


def assign_resource_codes(
    db: Session,
    assignments: List[Dict[str, Any]],
    current_user: Dict[str, Any],
    request: Optional[Request] = None,
) -> Dict[str, Any]:
    from models import MasterKodeEllipse, Sertifikasi

    if not assignments:
        raise HTTPException(status_code=400, detail="Daftar assignment kode Ellipse tidak boleh kosong.")
    if len(assignments) > 200:
        raise HTTPException(status_code=400, detail="Maksimal 200 sertifikat per batch assignment.")

    ensure_ellipse_catalog_seeded(db)
    target_ids = [int(a["id_sertifikasi"]) for a in assignments if a.get("id_sertifikasi")]
    target_codes = {_norm_code(a.get("resource_code")) for a in assignments if _norm_code(a.get("resource_code"))}

    certs_map = {
        c.id_sertifikasi: c
        for c in db.query(Sertifikasi)
        .filter(Sertifikasi.id_sertifikasi.in_(target_ids), Sertifikasi.deleted_at.is_(None))
        .all()
    }
    catalog_map = {
        m.resource_code.upper(): m
        for m in db.query(MasterKodeEllipse)
        .filter(MasterKodeEllipse.resource_code.in_(target_codes))
        .all()
    }

    updated = 0
    errors: List[Dict[str, Any]] = []
    updated_summary: List[str] = []

    for item in assignments:
        cid = int(item.get("id_sertifikasi") or 0)
        rc = _norm_code(item.get("resource_code"))
        if not cid or cid not in certs_map:
            errors.append({"id_sertifikasi": cid, "error": "Sertifikat tidak ditemukan atau sudah dihapus."})
            continue
        if not rc or not _VALID_RC_RE.fullmatch(rc):
            errors.append({"id_sertifikasi": cid, "error": f"Resource Code '{rc}' tidak valid."})
            continue

        cert = certs_map[cid]
        master_entry = catalog_map.get(rc)
        ic_in = _norm_code(item.get("institute_code"))
        if ic_in and ic_in not in ("D001", "D002"):
            errors.append({"id_sertifikasi": cid, "error": f"Institute Code '{ic_in}' harus D001 atau D002."})
            continue
        ic_final = ic_in or (master_entry.institute_code if master_entry else None) or cert.institute_code or "D002"

        cert.resource_code = rc[:20]
        cert.institute_code = ic_final[:10]
        if item.get("level_skp") is not None and str(item.get("level_skp")).strip() != "":
            cert.level_skp = normalize_level_skp(item.get("level_skp"))
        updated += 1
        if len(updated_summary) < 10:
            updated_summary.append(f"#{cid}->{rc}({ic_final})")

    if updated > 0:
        record_audit(
            "ASSIGN_KODE_ELLIPSE",
            "Sertifikasi",
            f"batch:{updated}",
            f"Menetapkan Kode Ellipse pada {updated} sertifikat ({', '.join(updated_summary)}{'...' if updated > 10 else ''}).",
            current_user,
            request=request,
            db=db,
        )
        db.commit()

    return {
        "status": "success",
        "updated_count": updated,
        "error_count": len(errors),
        "errors": errors,
        "message": f"Berhasil menetapkan Kode Ellipse untuk {updated} sertifikat." + (f" ({len(errors)} gagal)" if errors else ""),
    }
