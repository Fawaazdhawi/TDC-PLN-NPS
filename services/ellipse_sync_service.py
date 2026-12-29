# ============================================================================
# KATEGORI        : BACKEND SERVICE - SINKRONISASI DATA SDM ELLIPSE
# FUNGSI          : Impor master pegawai & mutasi unit/jabatan dari berkas
#                   Ellipse (.xlsx/.csv) maupun Google Spreadsheet dengan proteksi
#                   anti-SSRF host whitelist serta pencatatan mutasi ke audit_log.
# CARI            : [CARI: ellipse sync, mutasi pegawai, google sheet SDM, sync_ellipse_master_sdm]
# TITIK UBAH UTAMA: normalize_google_sheet_export_url, read_ellipse_rows, sync_ellipse_master_sdm, sync_ellipse_from_google_sheet, get_ellipse_sync_config, save_ellipse_sync_config
# ============================================================================

"""
Service Sinkronisasi Data Master SDM (Ellipse) Bulanan & Live Google Spreadsheet (FASE 4 — R-09)
PIC: Ahmad Dafa Salam (Dafa) & Theo Kawalisa Pinem (Database)

Aturan Bisnis Diskusi Ke-2 Mas Risanto (`[29:28-30:22]`):
1. Setiap bulan ada mutasi/perpindahan pegawai antar unit kerja (mis. Andi pindah dari PLTU A ke PLTU B).
2. Jika admin memperbarui Data Master SDM dari file `Ellipse` (`.xlsx` / `.csv`) atau dari link Google Spreadsheet,
   sistem secara otomatis:
   - Menambahkan pegawai baru yang belum terdaftar.
   - Memperbarui `unit_kerja`, `id_jabatan`, `direktorat`, `subdit`, `fungsi`, `jenjang`, dan `tgl_mutasi`
     bagi pegawai yang mengalami mutasi.
   - Karena `Sertifikasi` & `Pelatihan` berelasi via foreign key `id_pegawai` ke tabel `pegawai`, seluruh sertifikat
     dan pelatihan milik pegawai tersebut OTOMATIS ikut menampilkan Unit Kerja & Jabatan baru di Dashboard, Tabel,
     Filter Unit Kerja, maupun Export Excel tanpa perlu mengedit record sertifikat satu per satu!
   - Mencatat jejak mutasi (`unit_lama -> unit_baru`, `jabatan_lama -> jabatan_baru`) ke tabel `audit_log`.
"""

import csv
import io
import ipaddress
import json
import re
import socket
from datetime import date, datetime
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urljoin, urlparse

import httpx
from fastapi import HTTPException
from sqlalchemy.orm import joinedload

from config.settings import settings
from config.timeutil import now_utc_naive, today_wib
from services.upload_security import (
    raise_http_for_upload_error,
    validate_spreadsheet_bytes,
)

MAX_ELLIPSE_ROWS = 10_000

ELLIPSE_HEADER_ALIASES = {
    "nid": "nid", "nip": "nid", "nomorinduk": "nid", "nomorindukpegawai": "nid", "employeeid": "nid", "empid": "nid",
    "nama": "nama", "namalengkap": "nama", "namapegawai": "nama", "employeename": "nama", "fullname": "nama",
    "jabatan": "jabatan", "namajabatan": "jabatan", "posisi": "jabatan", "position": "jabatan", "positiondesc": "jabatan",
    "kodejabatan": "kode_jabatan", "kodeposisi": "kode_jabatan", "poscode": "kode_jabatan",
    "unit": "unit_kerja", "unitkerja": "unit_kerja", "unitket": "unitket", "lokasi": "unit_kerja", "cabang": "unit_kerja",
    "email": "email", "emailkorporat": "email", "corporateemail": "email",
    "direktorat": "direktorat", "direktoratket": "direktorat",
    "subdit": "subdit", "subditket": "subdit",
    "fungsi": "fungsi", "fungsiket": "fungsi", "bidang": "fungsi",
    "jenjang": "jenjang", "grade": "jenjang", "level": "jenjang",
    "status": "status", "statusaktif": "status", "statuspegawai": "status",
    "tglmutasi": "tgl_mutasi", "tanggalmutasi": "tgl_mutasi", "effectivedate": "tgl_mutasi",
}


def _norm_h(h: Any) -> str:
    return re.sub(r"[^a-z0-9]", "", str(h or "").strip().lower())


def _cell(v: Any) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return str(v).strip()


def _parse_date_opt(v: Any) -> Optional[date]:
    if v is None:
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    s = _cell(v)
    if not s or s in ("-", "NONE", "NULL"):
        return None
    if re.fullmatch(r"\d{8}", s):
        try:
            return datetime.strptime(s, "%Y%m%d").date()
        except ValueError:
            return None
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%Y/%m/%d", "%d.%m.%Y"):
        try:
            return datetime.strptime(s[:10], fmt).date()
        except ValueError:
            continue
    return None


_GOOGLE_SHEET_PATH_RE = re.compile(r"^/spreadsheets/d/([A-Za-z0-9_-]{10,128})(?:/.*)?$")
_ELLIPSE_MAX_DOWNLOAD_BYTES = 10 * 1024 * 1024  # 10 MB


def normalize_google_sheet_export_url(url: str, fmt: str = "xlsx") -> str:
    """
    Memvalidasi ketat URL Google Spreadsheet resmi (`https://docs.google.com/spreadsheets/d/{ID}/...`)
    dan mengonversinya menjadi URL unduhan langsung (`/export?format=xlsx|csv`).
    Menolak keras skema/host lain (anti-SSRF & anti-LFI seperti `file:///etc/passwd`).
    """
    raw = (url or "").strip()
    if not raw:
        raise HTTPException(status_code=400, detail="URL Google Spreadsheet tidak boleh kosong.")
    fmt_clean = (fmt or "xlsx").strip().lower()
    if fmt_clean not in ("xlsx", "csv"):
        raise HTTPException(status_code=400, detail="Format ekspor Google Spreadsheet tidak didukung.")
    parsed = urlparse(raw)
    if parsed.scheme.lower() != "https" or (parsed.hostname or "").lower() != "docs.google.com":
        raise HTTPException(
            status_code=400,
            detail="URL ditolak: Hanya tautan HTTPS resmi https://docs.google.com/spreadsheets/d/... yang diizinkan.",
        )
    m = _GOOGLE_SHEET_PATH_RE.match(parsed.path or "")
    if not m:
        raise HTTPException(
            status_code=400,
            detail="Format path Google Spreadsheet tidak valid. Gunakan tautan https://docs.google.com/spreadsheets/d/<ID>/...",
        )
    sheet_id = m.group(1)
    gid_m = re.search(r"(?:^|[?#&])gid=(\d+)", f"?{parsed.query}#{parsed.fragment}")
    gid_param = f"&gid={gid_m.group(1)}" if gid_m else ""
    return f"https://docs.google.com/spreadsheets/d/{sheet_id}/export?format={fmt_clean}{gid_param}"


def _is_allowed_google_download_host(host: str) -> bool:
    h = (host or "").strip().lower()
    return h in ("docs.google.com", "drive.google.com") or h.endswith(".googleusercontent.com")


def _assert_safe_google_sheet_target(url: str) -> None:
    parsed = urlparse(url)
    host = (parsed.hostname or "").strip().lower()
    if parsed.scheme.lower() != "https" or not _is_allowed_google_download_host(host):
        raise HTTPException(
            status_code=400,
            detail="Redirect/tujuan unduhan Google Spreadsheet mengarah ke host atau skema yang tidak diizinkan.",
        )
    try:
        infos = socket.getaddrinfo(host, parsed.port or 443, proto=socket.IPPROTO_TCP)
    except Exception:
        raise HTTPException(
            status_code=400,
            detail="Host Google Spreadsheet tidak dapat diresolusi DNS.",
        )
    if not infos:
        raise HTTPException(status_code=400, detail="Host Google Spreadsheet tidak memiliki alamat IP valid.")
    for info in infos:
        ip_str = info[4][0].split("%")[0]
        ip_obj = ipaddress.ip_address(ip_str)
        if (
            ip_obj.is_private
            or ip_obj.is_loopback
            or ip_obj.is_link_local
            or ip_obj.is_multicast
            or ip_obj.is_reserved
            or ip_obj.is_unspecified
        ):
            raise HTTPException(
                status_code=400,
                detail="Tujuan unduhan mengarah ke alamat IP internal/privat yang dilarang (proteksi SSRF).",
            )


def _download_google_sheet_safe(export_url: str, max_bytes: int = _ELLIPSE_MAX_DOWNLOAD_BYTES) -> Tuple[bytes, str]:
    current_url = export_url
    headers = {"User-Agent": "PLN-NPS-TDC-Monitoring/4.0"}
    with httpx.Client(follow_redirects=False, timeout=15.0) as client:
        for _hop in range(6):
            _assert_safe_google_sheet_target(current_url)
            with client.stream("GET", current_url, headers=headers) as resp:
                if resp.status_code in (301, 302, 303, 307, 308):
                    loc = (resp.headers.get("location") or "").strip()
                    if not loc:
                        raise HTTPException(status_code=400, detail="Redirect Google Spreadsheet tidak memiliki header Location.")
                    current_url = urljoin(current_url, loc)
                    continue
                if resp.status_code >= 400:
                    raise HTTPException(
                        status_code=400,
                        detail=(
                            f"Gagal mengunduh Google Spreadsheet (HTTP {resp.status_code}). "
                            "Pastikan link Google Sheet memiliki akses 'Anyone with the link can view'."
                        ),
                    )
                clen = resp.headers.get("content-length")
                if clen and clen.isdigit() and int(clen) > max_bytes:
                    raise HTTPException(
                        status_code=413,
                        detail=f"Ukuran berkas Google Spreadsheet melebihi batas maksimal {max_bytes // (1024 * 1024)} MB.",
                    )
                chunks: List[bytes] = []
                total = 0
                for chunk in resp.iter_bytes(chunk_size=65536):
                    total += len(chunk)
                    if total > max_bytes:
                        raise HTTPException(
                            status_code=413,
                            detail=f"Ukuran berkas Google Spreadsheet melebihi batas maksimal {max_bytes // (1024 * 1024)} MB.",
                        )
                    chunks.append(chunk)
                ctype = (resp.headers.get("content-type") or "").lower()
                return b"".join(chunks), ctype
    raise HTTPException(status_code=400, detail="Terlalu banyak redirect saat mengunduh Google Spreadsheet.")


def normalize_google_sheet_csv_url(url: str) -> str:
    return normalize_google_sheet_export_url(url, fmt="csv")


def read_ellipse_rows(content: bytes, filename: str = "ellipse.xlsx") -> List[Dict[str, Any]]:
    """Membaca baris Data Master SDM (Ellipse) dari file .xlsx atau .csv."""
    try:
        detected_kind = validate_spreadsheet_bytes(
            content,
            filename=filename or "ellipse.xlsx",
            allowed_kinds=("xlsx", "csv"),
        )
    except Exception as exc:
        raise_http_for_upload_error(exc)

    if detected_kind == "csv":
        text = content.decode("utf-8-sig", errors="replace")
        sample = text[:2048]
        delim = ";" if sample.count(";") > sample.count(",") else ","
        matrix = [list(r) for r in csv.reader(io.StringIO(text), delimiter=delim)][:MAX_ELLIPSE_ROWS + 15]
    else:
        from openpyxl import load_workbook
        try:
            wb = load_workbook(filename=io.BytesIO(content), data_only=True, read_only=True)
        except Exception as exc:
            raise HTTPException(
                status_code=400,
                detail=f"Gagal membaca berkas Data Master SDM (Ellipse): {type(exc).__name__}. Pastikan berformat .xlsx atau .csv.",
            )
        ws = wb.active
        matrix = []
        for r in ws.iter_rows(values_only=True):
            matrix.append(list(r))
            if len(matrix) >= MAX_ELLIPSE_ROWS + 15:
                break
        wb.close()

    if not matrix:
        raise HTTPException(status_code=400, detail="Berkas Data Master SDM (Ellipse) kosong.")

    # Cari baris header (kadang file Ellipse memiliki 1-3 baris judul di atas tabel)
    header_row_idx = 0
    mapped_header: List[Optional[str]] = []
    for i, candidate in enumerate(matrix[:10]):
        mapped = [ELLIPSE_HEADER_ALIASES.get(_norm_h(c)) for c in candidate]
        if "nid" in mapped and ("nama" in mapped or "unit_kerja" in mapped):
            header_row_idx = i
            mapped_header = mapped
            break

    if not mapped_header:
        raise HTTPException(
            status_code=400,
            detail="Header kolom Data Master SDM (Ellipse) tidak dikenali. Wajib memuat minimal kolom 'NID' dan 'NAMA' / 'UNIT KERJA'.",
        )

    rows: List[Dict[str, Any]] = []
    for idx, raw in enumerate(matrix[header_row_idx + 1:], start=header_row_idx + 2):
        if raw is None or not any(_cell(c) for c in raw):
            continue
        rec: Dict[str, Any] = {"_row": idx}
        for col, key in enumerate(mapped_header):
            if key and col < len(raw) and key not in rec:
                rec[key] = raw[col]
        if _cell(rec.get("unitket")):
            rec["unit_kerja"] = rec["unitket"]
        nid = _cell(rec.get("nid")).upper()
        if not nid or nid in ("NID", "NIP", "-"):
            continue
        rows.append(rec)
    return rows


def _resolve_or_create_jabatan(db, jab_by_kode: Dict[str, Any], jab_by_nama: Dict[str, Any],
                               nama_jab: str, kode_jab: str, divisi: str):
    from models import KodeJabatan
    from services.import_service import PLACEHOLDER_JABATAN

    kj = (kode_jab or "").strip().upper()
    nj = re.sub(r"\s+", " ", (nama_jab or "").strip())

    if kj and kj in jab_by_kode:
        return jab_by_kode[kj]
    if nj and nj.lower() in jab_by_nama:
        return jab_by_nama[nj.lower()]
    if nj:
        slug = re.sub(r"[^A-Z0-9]+", "-", nj.upper()).strip("-")[:18]
        new_kode = kj or f"ELL-{slug}"[:30]
        counter = 1
        while new_kode in jab_by_kode:
            counter += 1
            new_kode = f"ELL-{slug[:14]}-{counter}"[:30]
        j = KodeJabatan(
            kode_jabatan=new_kode,
            nama_jabatan=nj[:120],
            divisi_unit=(divisi or "Unit Operasional PLN NPS")[:100],
            level_struktural=None,
        )
        db.add(j)
        db.flush()
        jab_by_kode[new_kode] = j
        jab_by_nama[nj.lower()] = j
        return j

    placeholder = jab_by_kode.get(PLACEHOLDER_JABATAN)
    if not placeholder:
        placeholder = KodeJabatan(
            kode_jabatan=PLACEHOLDER_JABATAN,
            nama_jabatan="Jabatan Belum Ditentukan (hasil import)",
            divisi_unit="Belum Ditentukan",
            level_struktural=None,
        )
        db.add(placeholder)
        db.flush()
        jab_by_kode[PLACEHOLDER_JABATAN] = placeholder
    return placeholder


def sync_ellipse_master_sdm(
    content: bytes,
    filename: str = "Data_Master_SDM_Ellipse.xlsx",
    user: Optional[Dict[str, Any]] = None,
    dry_run: bool = False,
    source_label: str = "EXCEL_UPLOAD",
    google_sheet_url: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Menjalankan sinkronisasi Data Master SDM (Ellipse) terhadap tabel `pegawai`.
    Mendukung `dry_run=True` (pratinjau mutasi tanpa menyimpan) dan `dry_run=False` (commit + audit log).
    """
    from sqlalchemy import func
    from config.database import SessionLocal, init_database
    from models import Pegawai, KodeJabatan, Sertifikasi, Pelatihan, EllipseSyncConfig
    from services.audit_service import record_audit
    from services.nid_utils import (
        is_invalid_pegawai_nid,
        is_synthetic_nid,
        validate_person_name,
    )

    rows = read_ellipse_rows(content, filename)
    init_database()
    db = SessionLocal()

    added_list: List[Dict[str, Any]] = []
    mutated_list: List[Dict[str, Any]] = []
    deactivated_list: List[Dict[str, Any]] = []
    skipped_invalid: List[Dict[str, str]] = []
    unchanged_count = 0
    updated_unit_count = 0
    updated_jabatan_count = 0
    affected_sert_total = 0
    affected_pel_total = 0

    try:
        all_jab = db.query(KodeJabatan).all()
        jab_by_kode = {j.kode_jabatan.upper(): j for j in all_jab}
        jab_by_nama = {j.nama_jabatan.strip().lower(): j for j in all_jab}

        all_peg = db.query(Pegawai).options(joinedload(Pegawai.jabatan)).all()
        peg_by_nid = {p.nid.upper(): p for p in all_peg}
        email_owners = {p.email_korporat.lower(): p.nid.upper() for p in all_peg if p.email_korporat}

        # Hitung jumlah sertifikat & pelatihan per id_pegawai untuk laporan dampak mutasi
        sert_counts = dict(
            db.query(Sertifikasi.id_pegawai, func.count(Sertifikasi.id_sertifikasi))
            .filter(Sertifikasi.deleted_at.is_(None))
            .group_by(Sertifikasi.id_pegawai).all()
        )
        pel_counts = dict(
            db.query(Pelatihan.id_pegawai, func.count(Pelatihan.id_pelatihan))
            .filter(Pelatihan.deleted_at.is_(None))
            .group_by(Pelatihan.id_pegawai).all()
        )

        seen_nids = set()
        for row in rows:
            nid = _cell(row.get("nid")).upper()
            if not nid or nid in seen_nids:
                continue
            seen_nids.add(nid)

            nama = re.sub(r"\s+", " ", _cell(row.get("nama")))
            unit_baru = re.sub(r"\s+", " ", _cell(row.get("unit_kerja")))
            nama_jab_baru = re.sub(r"\s+", " ", _cell(row.get("jabatan")))
            kode_jab_baru = _cell(row.get("kode_jabatan")).upper()
            email_in = _cell(row.get("email")).lower()
            direktorat = _cell(row.get("direktorat")) or None
            subdit = _cell(row.get("subdit")) or None
            fungsi = _cell(row.get("fungsi")) or None
            jenjang = _cell(row.get("jenjang")) or None
            status_raw = _cell(row.get("status")).upper()
            tgl_mutasi_in = _parse_date_opt(row.get("tgl_mutasi"))

            is_inactive_status = status_raw in ("0", "NONAKTIF", "NON-AKTIF", "PENSIUN", "BERHENTI", "RESIGN", "INACTIVE", "MUNDUR")
            status_aktif_val = 0 if is_inactive_status else 1

            peg = peg_by_nid.get(nid)
            if peg is None:
                if is_synthetic_nid(nid):
                    skipped_invalid.append({"nid": nid, "nama": nama, "alasan": "NID sintetis NON-NID tidak diizinkan."})
                    continue
                nid_err = is_invalid_pegawai_nid(nid)
                if nid_err:
                    skipped_invalid.append({"nid": nid, "nama": nama, "alasan": nid_err})
                    continue
                if not nama:
                    continue
                nama_clean_val, nama_err = validate_person_name(
                    nama,
                    nid=nid,
                    allow_hr_disambiguator=True,
                    strict_digits=True,
                )
                if nama_err:
                    skipped_invalid.append({"nid": nid, "nama": nama, "alasan": nama_err})
                    continue
                nama = nama_clean_val or nama
                jab_obj = _resolve_or_create_jabatan(
                    db, jab_by_kode, jab_by_nama, nama_jab_baru, kode_jab_baru, unit_baru or direktorat or ""
                )
                email_final = email_in
                if not email_final or (email_owners.get(email_final) and email_owners.get(email_final) != nid):
                    clean_n = re.sub(r"[^a-z0-9]+", ".", nama.lower()).strip(".")
                    cand = f"{clean_n}@{settings.corp_email_domain}"
                    if email_owners.get(cand) and email_owners.get(cand) != nid:
                        email_final = f"{clean_n}.{nid.lower()}@{settings.corp_email_domain}"
                    else:
                        email_final = cand
                email_owners[email_final] = nid

                new_p = Pegawai(
                    nid=nid,
                    nama_lengkap=nama[:150],
                    id_jabatan=jab_obj.id_jabatan,
                    email_korporat=email_final[:150],
                    unit_kerja=(unit_baru or "Divisi TDC Pusat")[:100],
                    status_aktif=status_aktif_val,
                    tgl_mutasi=tgl_mutasi_in,
                    direktorat=direktorat[:150] if direktorat else None,
                    subdit=subdit[:150] if subdit else None,
                    fungsi=fungsi[:150] if fungsi else None,
                    jenjang=jenjang[:80] if jenjang else None,
                )
                db.add(new_p)
                db.flush()
                peg_by_nid[nid] = new_p
                added_list.append({
                    "nid": nid,
                    "nama_lengkap": new_p.nama_lengkap,
                    "unit_kerja": new_p.unit_kerja,
                    "jabatan": jab_obj.nama_jabatan,
                    "email_korporat": new_p.email_korporat,
                })
                continue

            # Pegawai sudah ada -> cek mutasi unit kerja, jabatan, status, atau metadata
            unit_lama = peg.unit_kerja or ""
            jab_lama_obj = peg.jabatan
            jab_lama_nama = jab_lama_obj.nama_jabatan if jab_lama_obj else ""

            changes = []
            unit_changed = bool(unit_baru and unit_baru != unit_lama)
            jab_changed = False
            new_jab_obj = jab_lama_obj

            if nama_jab_baru or kode_jab_baru:
                cand_jab = _resolve_or_create_jabatan(
                    db, jab_by_kode, jab_by_nama, nama_jab_baru, kode_jab_baru, unit_baru or unit_lama
                )
                if cand_jab and cand_jab.id_jabatan != peg.id_jabatan:
                    jab_changed = True
                    new_jab_obj = cand_jab

            if unit_changed:
                changes.append(f"Unit: '{unit_lama}' → '{unit_baru}'")
                peg.unit_kerja = unit_baru[:100]
                updated_unit_count += 1
            if jab_changed and new_jab_obj:
                changes.append(f"Jabatan: '{jab_lama_nama}' → '{new_jab_obj.nama_jabatan}'")
                peg.id_jabatan = new_jab_obj.id_jabatan
                updated_jabatan_count += 1
            if nama and nama != peg.nama_lengkap:
                nama_clean_upd, nama_upd_err = validate_person_name(
                    nama,
                    nid=nid,
                    allow_hr_disambiguator=True,
                    strict_digits=True,
                )
                if nama_upd_err:
                    skipped_invalid.append({"nid": nid, "nama": nama, "alasan": f"Perubahan nama dilewati: {nama_upd_err}"})
                else:
                    eff_nama_upd = nama_clean_upd or nama
                    changes.append(f"Nama: '{peg.nama_lengkap}' → '{eff_nama_upd}'")
                    peg.nama_lengkap = eff_nama_upd[:150]
            if email_in and email_in != peg.email_korporat.lower():
                owner = email_owners.get(email_in)
                if not owner or owner == nid:
                    email_owners.pop(peg.email_korporat.lower(), None)
                    peg.email_korporat = email_in[:150]
                    email_owners[email_in] = nid
            if direktorat and direktorat != peg.direktorat:
                peg.direktorat = direktorat[:150]
                if not unit_changed and not jab_changed:
                    changes.append(f"Direktorat: '{direktorat}'")
            if subdit and subdit != peg.subdit:
                peg.subdit = subdit[:150]
            if fungsi and fungsi != peg.fungsi:
                peg.fungsi = fungsi[:150]
            if jenjang and jenjang != peg.jenjang:
                peg.jenjang = jenjang[:80]
            if peg.deleted_at is not None and status_aktif_val == 1:
                peg.deleted_at = None
                changes.append("Dipulihkan dari soft-delete")

            if status_raw and peg.status_aktif != status_aktif_val:
                peg.status_aktif = status_aktif_val
                if status_aktif_val == 0:
                    deactivated_list.append({
                        "nid": nid,
                        "nama_lengkap": peg.nama_lengkap,
                        "unit_kerja": peg.unit_kerja,
                        "alasan": status_raw,
                    })

            if unit_changed or jab_changed or changes:
                peg.tgl_mutasi = tgl_mutasi_in or today_wib()
                n_sert = int(sert_counts.get(peg.id_pegawai, 0))
                n_pel = int(pel_counts.get(peg.id_pegawai, 0))
                affected_sert_total += n_sert
                affected_pel_total += n_pel
                mut_item = {
                    "nid": nid,
                    "nama": peg.nama_lengkap,
                    "nama_lengkap": peg.nama_lengkap,
                    "aksi": "MUTASI",
                    "old_unit": unit_lama,
                    "new_unit": peg.unit_kerja,
                    "unit_lama": unit_lama,
                    "unit_baru": peg.unit_kerja,
                    "old_jabatan": jab_lama_nama,
                    "new_jabatan": new_jab_obj.nama_jabatan if new_jab_obj else jab_lama_nama,
                    "jabatan_lama": jab_lama_nama,
                    "jabatan_baru": new_jab_obj.nama_jabatan if new_jab_obj else jab_lama_nama,
                    "perubahan": "; ".join(changes),
                    "certs_affected": n_sert,
                    "sertifikasi_terdampak": n_sert,
                    "pelatihan_terdampak": n_pel,
                    "tgl_mutasi": peg.tgl_mutasi.isoformat() if peg.tgl_mutasi else None,
                }
                mutated_list.append(mut_item)
                if not dry_run and (unit_changed or jab_changed):
                    record_audit(
                        "MUTASI_ELLIPSE",
                        "Pegawai",
                        nid,
                        f"{peg.nama_lengkap} ({nid}): {'; '.join(changes)} "
                        f"({n_sert} sertifikat & {n_pel} pelatihan otomatis terupdate)",
                        user,
                        db=db,
                    )
            else:
                unchanged_count += 1

        summary_payload = {
            "source": source_label,
            "file_name": filename,
            "total_rows_read": len(rows),
            "added_count": len(added_list),
            "inserted_count": len(added_list),
            "mutated_count": len(mutated_list),
            "updated_unit_count": updated_unit_count,
            "updated_jabatan_count": updated_jabatan_count,
            "deactivated_count": len(deactivated_list),
            "unchanged_count": unchanged_count,
            "affected_certificates_count": affected_sert_total,
            "affected_trainings_count": affected_pel_total,
            "skipped_invalid_count": len(skipped_invalid),
        }

        if dry_run:
            db.rollback()
        else:
            cfg = db.query(EllipseSyncConfig).order_by(EllipseSyncConfig.id_config.asc()).first()
            if not cfg:
                cfg = EllipseSyncConfig(auto_sync_enabled=1 if google_sheet_url else 0)
                db.add(cfg)
            if google_sheet_url:
                cfg.google_sheet_url = google_sheet_url.strip()
                cfg.auto_sync_enabled = 1
            cfg.last_sync_at = now_utc_naive()
            cfg.last_sync_source = source_label
            cfg.last_sync_summary = json.dumps(summary_payload)
            record_audit(
                "SYNC_ELLIPSE",
                "Data Master SDM",
                source_label,
                f"Sinkronisasi Ellipse ({filename}): {len(added_list)} pegawai baru, "
                f"{len(mutated_list)} mutasi ({affected_sert_total} sertifikat otomatis pindah unit), "
                f"{len(deactivated_list)} nonaktif.",
                user,
                db=db,
            )
            db.commit()
    except HTTPException:
        db.rollback()
        raise
    except Exception as exc:
        db.rollback()
        from services.sertifikasi_service import _db_error
        raise _db_error(exc, "EllipseSyncModalView")
    finally:
        db.close()

    return {
        "status": "success",
        "dry_run": dry_run,
        **summary_payload,
        "added": added_list,
        "mutations": mutated_list,
        "deactivated": deactivated_list,
        "skipped_invalid": skipped_invalid[:200],
        "message": (
            ("PRATINJAU SINKRONISASI ELLIPSE: " if dry_run else "SINKRONISASI ELLIPSE BERHASIL: ")
            + f"{len(added_list)} pegawai baru, {len(mutated_list)} pegawai mutasi "
            + f"({affected_sert_total} sertifikat & {affected_pel_total} pelatihan otomatis mengikuti unit baru), "
            + f"{len(deactivated_list)} nonaktif, {unchanged_count} tetap."
        ),
    }


def sync_ellipse_from_google_sheet(
    sheet_url: str,
    user: Optional[Dict[str, Any]] = None,
    dry_run: bool = False,
    mock_content: Optional[bytes] = None,
) -> Dict[str, Any]:
    """
    Mengunduh data live dari Google Spreadsheet (otomatis dikonversi ke `/export?format=xlsx` atau `.csv`)
    dan menjalankan sinkronisasi Data Master SDM (Ellipse).
    """
    export_url = normalize_google_sheet_export_url(sheet_url, fmt="xlsx")
    content = mock_content
    filename = "Google_Sheet_Ellipse_SDM.xlsx"
    if content is None:
        try:
            content, ctype = _download_google_sheet_safe(export_url, max_bytes=_ELLIPSE_MAX_DOWNLOAD_BYTES)
            if "csv" in ctype or export_url.endswith("=csv"):
                filename = "Google_Sheet_Ellipse_SDM.csv"
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Gagal mengunduh Google Spreadsheet: {type(exc).__name__}. "
                    "Pastikan link Google Sheet memiliki akses 'Anyone with the link can view'."
                ),
            )
    return sync_ellipse_master_sdm(
        content=content,
        filename=filename,
        user=user,
        dry_run=dry_run,
        source_label="GOOGLE_SHEET",
        google_sheet_url=sheet_url,
    )


def _enrich_cfg_dict(d: Dict[str, Any]) -> Dict[str, Any]:
    url = (d.get("google_sheet_url") or d.get("sheet_url") or "").strip()
    csv_url = ""
    if url:
        try:
            csv_url = normalize_google_sheet_csv_url(url)
        except HTTPException:
            csv_url = ""
    return {
        **d,
        "google_sheet_url": url,
        "sheet_url": url,
        "sheet_csv_url": csv_url,
        "last_synced_at": d.get("last_sync_at"),
    }


# Membaca konfigurasi URL Google Sheet dan status auto-sync Ellipse dari database
def get_ellipse_sync_config() -> Dict[str, Any]:
    from config.database import SessionLocal, init_database
    from models import EllipseSyncConfig
    init_database()
    db = SessionLocal()
    try:
        cfg = db.query(EllipseSyncConfig).order_by(EllipseSyncConfig.id_config.asc()).first()
        if not cfg:
            return _enrich_cfg_dict({
                "google_sheet_url": "",
                "auto_sync_enabled": False,
                "last_sync_at": None,
                "last_sync_source": None,
                "last_sync_summary": None,
            })
        return _enrich_cfg_dict(cfg.to_dict())
    finally:
        db.close()


# Menyimpan konfigurasi URL Google Sheet dan flag auto-sync Ellipse beserta jejak audit
def save_ellipse_sync_config(
    google_sheet_url: str,
    auto_sync_enabled: bool = True,
    user: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    from config.database import SessionLocal, init_database
    from models import EllipseSyncConfig
    from services.audit_service import record_audit
    clean_url = (google_sheet_url or "").strip()
    if clean_url:
        normalize_google_sheet_export_url(clean_url, fmt="xlsx")
    init_database()
    db = SessionLocal()
    try:
        cfg = db.query(EllipseSyncConfig).order_by(EllipseSyncConfig.id_config.asc()).first()
        if not cfg:
            cfg = EllipseSyncConfig()
            db.add(cfg)
        cfg.google_sheet_url = clean_url
        cfg.auto_sync_enabled = 1 if auto_sync_enabled else 0
        record_audit(
            "CONFIG_ELLIPSE_SHEET",
            "Data Master SDM",
            "GOOGLE_SHEET",
            f"Konfigurasi Google Sheet SDM: url='{cfg.google_sheet_url}', auto_sync={bool(cfg.auto_sync_enabled)}",
            user,
            db=db,
        )
        db.commit()
        db.refresh(cfg)
        return _enrich_cfg_dict(cfg.to_dict())
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
