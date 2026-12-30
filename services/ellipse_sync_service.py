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
import hashlib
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
from services.nid_utils import SYNTHETIC_EMAIL_DOMAIN, is_placeholder_email
from services.upload_security import (
    UploadTooLargeError,
    raise_http_for_upload_error,
    validate_spreadsheet_bytes,
    validate_xlsx_zip_bomb,
)

MAX_ELLIPSE_ROWS = 25_000
MAX_SDM_SYNC_BYTES = 15 * 1024 * 1024  # 15 MB (mendukung .xlsm multi-sheet korporat & pegawai.xls)
MAX_SDM_XLSX_UNCOMPRESSED_BYTES = 48 * 1024 * 1024
MAX_SDM_XLSX_ENTRIES = 1200

_SDM_PRIORITY_SHEET_TOKENS = (
    "database",
    "datapegawai",
    "pegawai",
    "masterpegawai",
    "mastersdm",
    "master",
    "sdm",
    "ellipse",
    "report",
    "karyawan",
    "employee",
    "staff",
    "personil",
    "sheet1",
)
_SDM_SKIP_SHEET_TOKENS = (
    "dashboard",
    "summary",
    "enablemacro",
    "macro",
    "config",
    "mapping",
    "log",
    "petunjuk",
    "panduan",
    "readme",
    "auditdatabase",
)

ELLIPSE_HEADER_ALIASES = {
    "nid": "nid", "nip": "nid", "nomorinduk": "nid", "nomorindukpegawai": "nid",
    "noinduk": "nid", "noindukpegawai": "nid", "nopegawai": "nid", "nopeg": "nid",
    "nomorpegawai": "nid", "idpegawai": "nid", "employeeid": "nid", "empid": "nid",
    "employeeno": "nid", "empno": "nid", "badge": "nid", "nik": "nid", "nipp": "nid",
    "nama": "nama", "namalengkap": "nama", "namapegawai": "nama", "namakaryawan": "nama",
    "employeename": "nama", "fullname": "nama", "empname": "nama", "personname": "nama",
    "jabatan": "jabatan", "namajabatan": "jabatan", "sebutanjabatan": "jabatan",
    "posisi": "jabatan", "namaposisi": "jabatan", "position": "jabatan",
    "positiondesc": "jabatan", "positiontitle": "jabatan", "jobtitle": "jabatan",
    "jobname": "jabatan", "rolejabatan": "jabatan",
    "kodejabatan": "kode_jabatan", "kdjabatan": "kode_jabatan", "kdjab": "kode_jabatan",
    "kodeposisi": "kode_jabatan", "kdposisi": "kode_jabatan", "poscode": "kode_jabatan",
    "positioncode": "kode_jabatan", "jobcode": "kode_jabatan",
    "unit": "unit_kerja", "unitkerja": "unit_kerja", "unitorganisasi": "unit_kerja",
    "unitbisnis": "unit_kerja", "unitpelaksana": "unit_kerja", "cabang": "unit_kerja",
    "site": "unit_kerja", "plant": "unit_kerja", "kantor": "unit_kerja",
    "unitket": "unitket", "unitellipse": "unitket", "namaunit": "unitket",
    "lokasiunit": "lokasi_unit", "lokasi": "lokasi_unit", "lokasikerja": "lokasi_unit",
    "email": "email", "emailkorporat": "email", "corporateemail": "email",
    "workemail": "email", "emailpribadi": "email", "alamatemail": "email",
    "emailaddress": "email", "surel": "email", "mail": "email",
    "direktorat": "direktorat", "direktoratket": "direktorat", "direktoratsatuan": "direktorat",
    "satuan": "direktorat",
    "subdit": "subdit", "subditket": "subdit", "subdirektorat": "subdit",
    "fungsi": "fungsi", "fungsiket": "fungsi", "bidang": "fungsi",
    "divisi": "fungsi", "departemen": "fungsi", "bagian": "fungsi", "seksi": "fungsi",
    "jenjang": "jenjang", "jenjangjabatan": "jenjang", "jenjangpendidikan": "jenjang",
    "grade": "jenjang", "level": "jenjang", "peg": "jenjang", "golongan": "jenjang",
    "status": "status", "statusaktif": "status", "statuspegawai": "status",
    "statuskaryawan": "status", "employmentstatus": "status",
    "tglmutasi": "tgl_mutasi", "tanggalmutasi": "tgl_mutasi", "effectivedate": "tgl_mutasi",
    "tmtmutasi": "tgl_mutasi", "tmtjabatan": "tgl_mutasi",
}

_EXCLUDED_NAMA_TOKENS = (
    "jabatan", "posisi", "unit", "perusahaan", "instansi", "atasan",
    "ayah", "ibu", "pasangan", "suami", "istri", "anak", "keluarga",
    "bank", "kontak", "darurat", "pelatihan", "sertifikat", "file",
    "lembaga", "vendor", "cabang", "divisi", "direktorat", "subdit",
)
_EXCLUDED_UNIT_TOKENS = ("subdit", "subdirektorat", "kodeunit", "unitcode", "idunit", "email", "tgl", "tanggal")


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


def map_sdm_header_token(
    raw_header: Any,
    column_overrides: Optional[Dict[str, str]] = None,
) -> Optional[str]:
    """
    Memetakan nama kolom Excel/CSV secara versatile ke field kanonis SDM:
    1) override eksplisit (jika ada),
    2) alias normalisasi eksak,
    3) heuristik token/substring yang aman dari false-positive.
    """
    n = _norm_h(raw_header)
    if not n:
        return None
    if column_overrides:
        for k, v in column_overrides.items():
            if _norm_h(k) == n and v:
                return str(v).strip().lower()
    exact = ELLIPSE_HEADER_ALIASES.get(n)
    if exact:
        return exact

    # Heuristik urutan ketat (spesifik dulu)
    if ("kode" in n or n.startswith("kd") or n.endswith("code")) and (
        "jab" in n or "pos" in n or "job" in n
    ):
        return "kode_jabatan"
    if any(tok in n for tok in ("subdit", "subdirektorat")):
        return "subdit"
    if "direktorat" in n:
        return "direktorat"
    if any(tok in n for tok in ("email", "surel")) or (n.endswith("mail") and "nama" not in n):
        return "email"
    if any(tok in n for tok in ("tglmutasi", "tanggalmutasi", "effectivedate", "tmtmutasi", "tmtjabatan")):
        return "tgl_mutasi"
    if any(tok in n for tok in ("unitellipse", "unitket")):
        return "unitket"
    if "lokasi" in n and "alamat" not in n:
        return "lokasi_unit"
    if any(tok in n for tok in ("jabatan", "posisi", "position", "jobtitle", "jobdesc")):
        return "jabatan"
    if any(tok in n for tok in ("employeeid", "empid", "noinduk", "nomorinduk", "nopegawai", "nomorpegawai", "badge")) or n in ("nid", "nip", "nipp", "nik"):
        return "nid"
    if ("nid" in n or "nip" in n) and not any(tok in n for tok in ("tgl", "nama", "email", "unit", "file", "lama", "atasan")):
        if len(n) <= 14:
            return "nid"
    if ("nama" in n or "name" in n) and not any(tok in n for tok in _EXCLUDED_NAMA_TOKENS):
        return "nama"
    if any(tok in n for tok in ("unitkerja", "unitorganisasi", "unitbisnis", "unitpelaksana", "cabang", "plant", "site")) or (
        "unit" in n and not any(tok in n for tok in _EXCLUDED_UNIT_TOKENS)
    ):
        return "unit_kerja"
    if any(tok in n for tok in ("fungsi", "bidang", "departemen", "divisi", "bagian")):
        return "fungsi"
    if any(tok in n for tok in ("jenjang", "grade", "leveljabatan", "pendidikan")):
        return "jenjang"
    if "status" in n and not any(tok in n for tok in ("nikah", "kawin", "perkawinan", "sertifikat", "validasi", "pajak", "ptkp")):
        return "status"
    return None


def validate_sdm_spreadsheet_bytes(
    content: bytes,
    filename: str = "",
    max_bytes: int = MAX_SDM_SYNC_BYTES,
    allowed_kinds: Tuple[str, ...] = ("xlsx", "xls", "csv"),
) -> str:
    """
    Validasi ukuran & magic bytes file SDM (.xlsx, .xlsm, .xls, .csv) dengan batas ZIP
    aman untuk workbook korporat multi-sheet (seperti Data Master .xlsm 99 sheet).
    """
    if not content:
        raise ValueError("File spreadsheet kosong.")
    if len(content) > max_bytes:
        mb = max_bytes / (1024 * 1024)
        mb_str = f"{int(mb)} MB" if mb.is_integer() else f"{mb:.1f} MB"
        raise UploadTooLargeError(f"Ukuran file melebihi batas maksimal {mb_str}.")
    if content.startswith(b"PK\x03\x04"):
        if "xlsx" not in {k.lower().lstrip(".") for k in allowed_kinds}:
            raise ValueError("Format XLSX/XLSM tidak diizinkan pada endpoint ini.")
        validate_xlsx_zip_bomb(
            content,
            max_uncompressed_bytes=MAX_SDM_XLSX_UNCOMPRESSED_BYTES,
            max_entry_bytes=20 * 1024 * 1024,
            max_entries=MAX_SDM_XLSX_ENTRIES,
            max_ratio=100.0,
        )
        return "xlsx"
    return validate_spreadsheet_bytes(
        content,
        filename=filename,
        allowed_kinds=allowed_kinds,
        max_bytes=max_bytes,
    )


def _make_unique_sdm_placeholder_email(nid: str, email_owners: Dict[str, str]) -> str:
    """Membuat email placeholder unik internal (`nid.<safe>@no-email.invalid`) agar email tampil kosong di UI."""
    safe = re.sub(r"[^a-z0-9]+", "", (nid or "").lower()) or "emp"
    cand = f"nid.{safe}@{SYNTHETIC_EMAIL_DOMAIN}"[:150]
    if email_owners.get(cand) in (None, nid):
        return cand
    digest = hashlib.sha256((nid or "").encode("utf-8")).hexdigest()[:8]
    cand2 = f"nid.{safe[:100]}.{digest}@{SYNTHETIC_EMAIL_DOMAIN}"[:150]
    counter = 1
    while email_owners.get(cand2) not in (None, nid):
        counter += 1
        cand2 = f"nid.{safe[:90]}.{digest}{counter}@{SYNTHETIC_EMAIL_DOMAIN}"[:150]
    return cand2


def _score_header_candidate(
    candidate: List[Any],
    sheet_name: str,
    column_overrides: Optional[Dict[str, str]] = None,
) -> Tuple[int, List[Optional[str]], List[str]]:
    mapped = [map_sdm_header_token(c, column_overrides=column_overrides) for c in candidate]
    present = {k for k in mapped if k}
    if "nid" not in present:
        return (-1, mapped, [])
    if not (present & {"nama", "unit_kerja", "unitket", "lokasi_unit", "jabatan"}):
        return (-1, mapped, [])
    snorm = _norm_h(sheet_name)
    score = len(present) * 10
    if "nama" in present:
        score += 15
    if "unit_kerja" in present or "unitket" in present:
        score += 10
    if "jabatan" in present:
        score += 10
    if snorm in ("database", "datapegawai", "masterpegawai", "mastersdm", "pegawai"):
        score += 50
    elif any(tok in snorm for tok in _SDM_PRIORITY_SHEET_TOKENS):
        score += 20
    if snorm in _SDM_SKIP_SHEET_TOKENS or snorm.startswith("dash"):
        score -= 40
    unmapped = [
        str(raw).strip()
        for raw, key in zip(candidate, mapped)
        if not key and str(raw or "").strip()
    ]
    return (score, mapped, unmapped)


def _sheet_sort_key(sheet_name: str, idx: int) -> Tuple[int, int]:
    snorm = _norm_h(sheet_name)
    if snorm in ("database", "datapegawai", "masterpegawai", "mastersdm", "pegawai"):
        return (0, idx)
    if any(tok in snorm for tok in _SDM_PRIORITY_SHEET_TOKENS):
        return (1, idx)
    if snorm in _SDM_SKIP_SHEET_TOKENS or snorm.startswith("dash"):
        return (3, idx)
    return (2, idx)


def read_sdm_best_sheet_rows(
    content: bytes,
    filename: str = "sdm.xlsx",
    *,
    max_bytes: int = MAX_SDM_SYNC_BYTES,
    max_rows: int = MAX_ELLIPSE_ROWS,
    column_overrides: Optional[Dict[str, str]] = None,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """
    Pembaca universal multi-format (.xlsx/.xlsm/.xls/.csv) dan multi-sheet untuk
    Data Master SDM: otomatis mendeteksi sheet terbaik, baris header, serta parameter
    kolom (NID, Nama, Jabatan, Unit, Email, dsb.) tanpa terpaku pada 1 template.
    """
    try:
        detected_kind = validate_sdm_spreadsheet_bytes(
            content,
            filename=filename or "sdm.xlsx",
            max_bytes=max_bytes,
            allowed_kinds=("xlsx", "xls", "csv"),
        )
    except Exception as exc:
        raise_http_for_upload_error(exc)

    ext = filename.rsplit(".", 1)[-1].lower() if "." in (filename or "") else ""
    detected_format = "xlsm" if (detected_kind == "xlsx" and ext == "xlsm") else detected_kind

    best_score = -1
    best_sheet_name = ""
    best_header_idx = -1
    best_mapped: List[Optional[str]] = []
    best_unmapped: List[str] = []
    best_matrix: List[List[Any]] = []
    best_non_empty_rows = 0

    def _consider_sheet(sname: str, matrix: List[List[Any]]) -> None:
        nonlocal best_score, best_sheet_name, best_header_idx, best_mapped, best_unmapped, best_matrix, best_non_empty_rows
        if not matrix:
            return
        local_best_score = -1
        local_idx = -1
        local_mapped: List[Optional[str]] = []
        local_unmapped: List[str] = []
        for i, cand in enumerate(matrix[:25]):
            if not cand:
                continue
            sc, mapped, unmapped = _score_header_candidate(cand, sname, column_overrides=column_overrides)
            if sc > local_best_score:
                local_best_score = sc
                local_idx = i
                local_mapped = mapped
                local_unmapped = unmapped
        if local_best_score < 0:
            return
        non_empty = sum(1 for r in matrix[local_idx + 1 :] if r and any(_cell(c) for c in r))
        if non_empty == 0:
            return
        # Tambah bobot kecil untuk sheet yang lebih banyak baris data (mis. DATABASE vs sheet 1 unit)
        total_score = local_best_score * 100 + min(non_empty, 99)
        if total_score > best_score or (total_score == best_score and non_empty > best_non_empty_rows):
            best_score = total_score
            best_sheet_name = sname
            best_header_idx = local_idx
            best_mapped = local_mapped
            best_unmapped = local_unmapped
            best_matrix = matrix
            best_non_empty_rows = non_empty

    if detected_kind == "csv":
        text = content.decode("utf-8-sig", errors="replace")
        sample = text[:4096]
        if sample.count("\t") >= max(sample.count(";"), sample.count(",")):
            delim = "\t"
        elif sample.count(";") > sample.count(","):
            delim = ";"
        else:
            delim = ","
        matrix = [list(r) for r in csv.reader(io.StringIO(text), delimiter=delim)][: max_rows + 30]
        _consider_sheet("CSV", matrix)
    elif detected_kind == "xls":
        from services.xls_biff_reader import read_xls_sheets_bytes
        try:
            sheets = read_xls_sheets_bytes(content, max_rows=max_rows + 30)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=f"Gagal membaca berkas .xls: {exc}")
        ordered_sheets = sorted(
            enumerate(sheets),
            key=lambda pair: _sheet_sort_key(pair[1][0], pair[0]),
        )
        for _i, (sname, state, srows) in ordered_sheets:
            if state != "visible" and best_score >= 0:
                continue
            _consider_sheet(sname, srows)
    else:
        from openpyxl import load_workbook
        wb = None
        try:
            wb = load_workbook(filename=io.BytesIO(content), data_only=True, read_only=True)
            names = list(wb.sheetnames)
            ordered = sorted(enumerate(names), key=lambda pair: _sheet_sort_key(pair[1], pair[0]))
            for _i, sname in ordered:
                ws = wb[sname]
                if getattr(ws, "sheet_state", "visible") != "visible" and best_score >= 0:
                    continue
                snorm = _norm_h(sname)
                # Jika sudah menemukan sheet utama berkualitas tinggi, lewati sheet dashboard/summary
                if best_score >= 8000 and (snorm in _SDM_SKIP_SHEET_TOKENS or snorm.startswith("dash")):
                    continue
                # Cepat: baca 25 baris pertama dulu untuk cek header sebelum menarik seluruh sheet
                preview_rows: List[List[Any]] = []
                for r in ws.iter_rows(max_row=25, values_only=True):
                    preview_rows.append(list(r))
                if not preview_rows:
                    continue
                has_header = any(
                    _score_header_candidate(c, sname, column_overrides=column_overrides)[0] >= 0
                    for c in preview_rows
                    if c
                )
                if not has_header:
                    continue
                full_rows: List[List[Any]] = []
                for r in ws.iter_rows(values_only=True):
                    full_rows.append(list(r))
                    if len(full_rows) >= max_rows + 30:
                        break
                _consider_sheet(sname, full_rows)
                # Early exit jika sudah ketemu sheet DATABASE / DATA_PEGAWAI / MASTER dengan >= 50 baris
                if best_non_empty_rows >= 50 and _norm_h(best_sheet_name) in (
                    "database", "datapegawai", "masterpegawai", "mastersdm", "pegawai"
                ):
                    break
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=400,
                detail=f"Gagal membaca berkas Data Master SDM: {type(exc).__name__}. Pastikan berformat .xlsx, .xlsm, .xls, atau .csv.",
            )
        finally:
            if wb is not None:
                wb.close()

    if best_header_idx < 0 or not best_mapped:
        raise HTTPException(
            status_code=400,
            detail=(
                "Header kolom Data Master SDM tidak dikenali di sheet mana pun. "
                "Berkas wajib memuat minimal kolom 'NID' (atau NIP/No Induk/Employee ID) "
                "dan salah satu dari 'NAMA', 'UNIT KERJA', atau 'JABATAN'."
            ),
        )

    rows: List[Dict[str, Any]] = []
    for idx, raw in enumerate(best_matrix[best_header_idx + 1 :], start=best_header_idx + 2):
        if raw is None or not any(_cell(c) for c in raw):
            continue
        rec: Dict[str, Any] = {"_row": idx}
        for col, key in enumerate(best_mapped):
            if not key or col >= len(raw):
                continue
            val = raw[col]
            val_str = _cell(val)
            # Pertahankan nilai non-kosong pertama saat ada kolom duplikat (mis. JABATAN ke-6 vs ke-12 di pegawai.xls)
            if key not in rec or (not _cell(rec.get(key)) and val_str):
                rec[key] = val
        # Prioritas unit kerja: UNITKET/UNIT ELLIPSE > UNIT KERJA/UNIT > LOKASI UNIT
        unit_ket = _cell(rec.get("unitket"))
        unit_val = _cell(rec.get("unit_kerja"))
        lokasi_val = _cell(rec.get("lokasi_unit"))
        if unit_ket:
            rec["unit_kerja"] = unit_ket
        elif unit_val:
            rec["unit_kerja"] = unit_val
        elif lokasi_val:
            rec["unit_kerja"] = lokasi_val

        nid = _cell(rec.get("nid")).upper()
        nama_peek = _cell(rec.get("nama")).upper()
        if not nid or nid in ("NID", "NIP", "-"):
            continue
        if nid in ("NID", "NIP") and nama_peek in ("NAMA", "NAMA LENGKAP", "NAMA PEGAWAI"):
            continue
        rows.append(rec)
        if len(rows) >= max_rows:
            break

    meta = {
        "detected_format": detected_format,
        "detected_sheet": best_sheet_name,
        "header_row": best_header_idx + 1,
        "columns_mapped": sorted({k for k in best_mapped if k}),
        "unmapped_headers": best_unmapped[:30],
    }
    return rows, meta


def read_ellipse_rows(
    content: bytes,
    filename: str = "ellipse.xlsx",
    *,
    max_bytes: int = MAX_SDM_SYNC_BYTES,
    return_meta: bool = False,
):
    """Membaca baris Data Master SDM (versatile .xlsx/.xlsm/.xls/.csv, multi-sheet & auto-deteksi kolom)."""
    rows, meta = read_sdm_best_sheet_rows(content, filename=filename, max_bytes=max_bytes)
    if return_meta:
        return rows, meta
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
    max_bytes: int = MAX_SDM_SYNC_BYTES,
) -> Dict[str, Any]:
    """
    Menjalankan sinkronisasi Data Master SDM (versatile .xlsx/.xlsm/.xls/.csv) terhadap tabel `pegawai`.
    Mendukung `dry_run=True` (pratinjau mutasi tanpa menyimpan) dan `dry_run=False` (commit + audit log).
    Email kosong pada pegawai baru disimpan sebagai placeholder internal `@no-email.invalid` (tampil kosong/'-')
    agar wajib diisi manual — TIDAK pernah membuat email fiktif korporat.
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

    rows, parse_meta = read_ellipse_rows(content, filename, max_bytes=max_bytes, return_meta=True)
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

            is_resign_unit = "RESIGN" in unit_baru.upper()
            is_inactive_status = (
                status_raw in ("0", "NONAKTIF", "NON-AKTIF", "PENSIUN", "BERHENTI", "RESIGN", "INACTIVE", "MUNDUR")
                or is_resign_unit
            )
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
                email_valid = bool(
                    email_in
                    and re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email_in)
                    and not is_placeholder_email(email_in)
                )
                if email_valid and email_owners.get(email_in) in (None, nid):
                    email_final = email_in[:150]
                else:
                    # JANGAN pernah fabrikasi email fiktif @plnnusantarapower.co.id — biarkan kosong ('-') di UI
                    email_final = _make_unique_sdm_placeholder_email(nid, email_owners)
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
                    "email_korporat": "" if is_placeholder_email(new_p.email_korporat) else new_p.email_korporat,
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
            if email_in and not is_placeholder_email(email_in) and re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email_in) and email_in != (peg.email_korporat or "").lower():
                owner = email_owners.get(email_in)
                if not owner or owner == nid:
                    email_owners.pop((peg.email_korporat or "").lower(), None)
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
            "detected_format": parse_meta["detected_format"],
            "detected_sheet": parse_meta["detected_sheet"],
            "header_row": parse_meta["header_row"],
            "columns_mapped": parse_meta["columns_mapped"],
            "unmapped_headers": parse_meta["unmapped_headers"],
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
