# ============================================================================
# KATEGORI        : BACKEND SERVICE - IMPOR MASSAL EXCEL/CSV SERTIFIKASI
# FUNGSI          : Pembacaan & pemetaan kolom Excel/CSV (template TDC, cert
#                   manager, dan ERP MSO765), normalisasi SKP 1-9, deduplikasi,
#                   dry-run preview, & penulisan batch sertifikasi/eksternal.
# CARI            : [CARI: import excel, bulk import, level SKP, run_import, run_external_import, read_rows]
# TITIK UBAH UTAMA: normalize_level_skp, resolve_resource_and_institute, read_rows, _validate, _apply_row, run_external_import, run_import
# ============================================================================

"""
Service Bulk Import Excel/CSV (FASE 3 & FASE 4 — Certificate Manager v3.0 + MSO765 + Standar TDC)
PIC: Theo Kawalisa Pinem (Database) & Ahmad Dafa Salam (Backend)

Mendukung penuh:
1. Template Baku 10 Kolom Standar TDC (`Template_Baku_Monitoring_TDC_PLN.xlsx`).
2. Empat (4) Format Output Excel Certificate Manager v3.0 (`cert-slicer`):
   - Format A: `data.xlsx` & `manifest_slice.xlsx` (Single Folder Mode — 17 Kolom)
   - Format B: `rekap_seluruh_sertifikat.xlsx` (Multi-Folder / Subfolder Mode — 18 Kolom)
   - Format C: `data.xlsx` / `rekap_seluruh_sertifikat.xlsx` (Pre-Formatted / FTP Scan Mode — 14/16 Kolom)
   - Format D: `For NPS 0726.xlsx` (MSO765 ERP Export — 10 Kolom: NID, RESOURCE CLASS, RESOURCE CODE, COMPETENCY LEVEL, EFFECTIVE DATE, GAINED DATE, EXP DATE, REQ TYPE, INSTITUTE CODE, PRIMARY)
3. Pemetaan Jenjang Level SKP 1–9 (`LEVEL_NAMES`) & `Resource Code` + `Institute Code` (`D001`/`D002`).
"""

import csv
import io
import re
import secrets
from datetime import date, datetime
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException
from sqlalchemy.orm import joinedload

from config.timeutil import today_wib
from services.nid_utils import (
    extract_compound_nid_name,
    format_email_display,
    format_nid_display,
    is_invalid_pegawai_nid,
    is_junk_pegawai_name,
    is_missing_nid_token,
    is_placeholder_email,
    is_synthetic_nid,
    make_default_corp_email,
    make_synthetic_email,
    make_synthetic_nid,
    normalize_email_address,
    normalize_person_name,
    validate_person_name,
)
from services.upload_security import (
    raise_http_for_upload_error,
    validate_spreadsheet_bytes,
)

TEMPLATE_HEADERS = [
    "NID", "Nama_Pegawai", "Email_Korporat", "Kode_Jabatan", "Kategori_Data", "Kode_Sertifikasi",
    "Nomor_Sertifikat", "Judul_Sertifikasi_Atau_Pelatihan", "Tahun", "Tanggal_Terbit_Atau_Mulai",
]
EXTERNAL_TEMPLATE_HEADERS = [
    "Nama_Peserta", "Instansi", "Email", "No_Telepon", "Nomor_Sertifikat",
    "Judul_Pelatihan", "Tanggal_Pelaksanaan", "Tanggal_Terbit",
    "Masa_Berlaku_Tahun", "Predikat",
]
CERT_MANAGER_17_HEADERS = [
    "No", "File Asal", "Nama File Baru", "NID", "Nama Pegawai", "Jabatan", "Unit Kerja",
    "Tipe Dokumen", "Judul Sertifikat / Pelatihan", "Level (Khusus SKP)", "Peran Kompetensi (Khusus SKP)",
    "Resource Code", "Nomor Sertifikat", "Tanggal Terbit", "Tanggal Expired",
    "Status Validasi", "Keterangan / Alasan Review",
]
CERT_MANAGER_EXTERNAL_HEADERS = [
    "No", "File Asal", "Nama File Baru", "Nama Peserta", "Instansi / Perusahaan",
    "Email", "No Telepon", "Tipe Dokumen", "Judul Sertifikat / Pelatihan",
    "Penyelenggara", "Nomor Sertifikat", "Tanggal Terbit", "Tanggal Expired",
    "Masa Berlaku (Tahun)", "Predikat", "Status Validasi", "Keterangan / Alasan Review",
]
OPTIONAL_HEADERS = [
    "Masa_Berlaku_Tahun", "Unit_Kerja", "Tanggal_Selesai", "Penyelenggara",
    "Resource_Code", "Level_SKP", "Peran_SKP", "Institute_Code", "Subfolder_FTP",
]
MAX_ROWS = 5000
PLACEHOLDER_JABATAN = "BELUM-DITENTUKAN"
EMAIL_RE = re.compile(r"^[\w.+-]+@[\w-]+(\.[\w-]+)+$")

# Pemetaan Baku Level SKP 1–9 (identik dengan src/certslice/levels.py di Certificate Manager v3.0)
SKP_LEVEL_NAMES: Dict[int, str] = {
    1: "Pelaksana Muda",
    2: "Pelaksana Madya",
    3: "Pelaksana Utama",
    4: "Teknisi / Analis Muda",
    5: "Teknisi / Analis Madya",
    6: "Teknisi / Analis Utama",
    7: "Ahli Muda",
    8: "Ahli Madya",
    9: "Ahli Utama",
}

# Katalog Resource Code Prioritas Korporat PLN NPS (SSOT: Komparasi Kode Baru Sertifikasi NPS 0726.xlsx)
import json as _json
from pathlib import Path as _Path

_ELLIPSE_CATALOG_JSON = _Path(__file__).resolve().parent / "assets" / "ellipse_code_catalog.json"


def _load_official_ellipse_titles() -> Dict[str, Tuple[str, str]]:
    try:
        raw = _json.loads(_ELLIPSE_CATALOG_JSON.read_text(encoding="utf-8"))
        out: Dict[str, Tuple[str, str]] = {}
        for item in raw:
            code = str(item.get("resource_code") or "").strip().upper()
            title = str(item.get("judul_kompetensi") or "").strip()
            inst = str(item.get("institute_code") or "D002").strip().upper()
            if code and title:
                out[code] = (title, inst if inst in ("D001", "D002") else "D002")
        return out
    except Exception:
        return {}


RESOURCE_CODE_CATALOG: List[Tuple[Tuple[str, ...], str, str, str]] = [
    (("penanggung jawab k2", "penanggung jawab smk2", "smk2 pembangkit"), "PK21", "D001", "Penanggung jawab SMK2"),
    (("teknisi pengawas k2", "teknisi pengawas smk2"), "PK22", "D001", "Teknisi Pengawas SMK2"),
    (("auditor k2", "auditor muda smk2", "auditor smk2"), "PK23", "D001", "Auditor Muda SMK2"),
    (("analis k2", "analisi k2", "analis muda smk2", "analisi muda smk2", "analis smk2"), "PK24", "D001", "Analisi Muda SMK2"),
    (("petugas peran kebakaran", "pemadam kebakaran level d", "pmk kelas d", "damkar level d"), "E028", "D001", "PMK Kelas D - Petugas Peran Kebakaran"),
    (("regu penanggulangan kebakaran", "pmk kelas c"), "E029", "D001", "Regu Penanggulangan Kebakaran"),
    (("ahli k3 umum", "ak3 umum", "ak3u", "calon ahli keselamatan dan kesehatan kerja", "pengawasan norma keselamatan dan kesehatan kerja"), "E009", "D001", "Ahli K3 Umum"),
    (("supervisor k3 perancah", "supervisor perancah", "scaffolding"), "E081", "D001", "Supervisor K3 Perancah"),
    (("penanggung jawab operasional pengolahan air limbah", "popal"), "EA04", "D001", "Penanggung Jawab Operasional Pengolahan Air Limbah"),
    (("pengendalian pencemaran udara", "pppu"), "EA05", "D001", "Pengendalian Pencemaran Udara"),
    (("gada utama",), "K002", "D002", "Gada Utama"),
    (("engineer operation planner", "operation planner"), "AP02", "D002", "ENGINEER OPERATION PLANNER"),
    (("reliability management",), "N010", "D002", "Assistant Engineer Reliability Management"),
    (("work planning & control", "work planning and control"), "B6P5", "D002", "Engineer Work Planning & Control"),
    (("outage management", "outage planner"), "N012", "D002", "Assistant Engineer Outage Management (Outage Planner)"),
    (("pemeliharaan coal handling", "ash handling"), "BAMT", "D002", "Analisis Muda Pemeliharaan Coal Handling & Ash Handling"),
    (("performance and efficiency", "performance & efficiency"), "BAO1", "D002", "Assistant Engineer Performance and Efficiency"),
    (("pemeliharaan peralatan kontrol dan instrumen",), "BAML", "D002", "Analis Muda Pemeliharaan Peralatan Kontrol dan Instrumen"),
    (("mensupervisi pengoperasian pembangkit",), "AA02", "D002", "Mensupervisi Pengoperasian Pembangkit Tenaga Listrik"),
    (("supervisor senior pengoperasian",), "AA03", "D002", "Supervisor Senior Pengoperasian Unit"),
    (("supervisor pengoperasian plts",), "BAN8", "D002", "Supervisor Pengoperasian PLTS"),
    (("supervisor senior pemeliharaan peralatan boiler",), "BAM9", "D002", "Supervisor Senior Pemeliharaan Peralatan Boiler"),
    (("supervisor kimia",), "AK06", "D002", "Supervisor Kimia"),
    (("supervisor senior pengoperasian unit mesin diesel",), "A6A4", "D002", "Supervisor Senior Pengoperasian Unit Mesin Diesel"),
    (("pelaksana senior pemeliharaan generator",), "BAKK", "D002", "Pelaksana Senior Pemeliharaan Generator"),
]

RESOURCE_CODE_TITLES: Dict[str, Tuple[str, str]] = _load_official_ellipse_titles()
for _kw, _code, _inst, _title in RESOURCE_CODE_CATALOG:
    RESOURCE_CODE_TITLES.setdefault(_code, (_title, _inst))

# Sinonim header (huruf kecil, tanpa spasi/underscore) -> nama kolom baku
_HEADER_ALIASES = {
    "nid": "NID", "nip": "NID", "nomorindukpegawai": "NID", "employeeid": "NID", "empid": "NID",
    "namapegawai": "Nama_Pegawai", "nama": "Nama_Pegawai", "namalengkap": "Nama_Pegawai", "employeename": "Nama_Pegawai",
    "namapeserta": "Nama_Pegawai", "peserta": "Nama_Pegawai", "namapenerima": "Nama_Pegawai",
    "instansi": "Instansi", "instansiperusahaan": "Instansi", "perusahaan": "Instansi",
    "asalinstansi": "Instansi", "lembagaasal": "Instansi", "organisasi": "Instansi", "asal": "Instansi",
    "notelepon": "No_Telepon", "telepon": "No_Telepon", "nohp": "No_Telepon", "hp": "No_Telepon", "nomorhp": "No_Telepon",
    "tglpelaksanaan": "Tanggal_Pelaksanaan", "tanggalpelaksanaan": "Tanggal_Pelaksanaan",
    "predikat": "Predikat", "kotaterbit": "Kota_Terbit",
    "emailkorporat": "Email_Korporat", "email": "Email_Korporat",
    "kodejabatan": "Kode_Jabatan", "jabatan": "Kode_Jabatan",
    "kategoridata": "Kategori_Data", "kategori": "Kategori_Data", "tipedokumen": "Kategori_Data",
    "jenisdokumensertifikasipelatihan": "Kategori_Data", "jenisdokumen": "Kategori_Data",
    "kodesertifikasi": "Kode_Sertifikasi", "kodesertifikat": "Kode_Sertifikasi",
    "nomorsertifikat": "Nomor_Sertifikat", "nosertifikat": "Nomor_Sertifikat", "documentno": "Nomor_Sertifikat",
    "judulsertifikasiataupelatihan": "Judul_Sertifikasi_Atau_Pelatihan", "judul": "Judul_Sertifikasi_Atau_Pelatihan",
    "judulsertifikasipelatihan": "Judul_Sertifikasi_Atau_Pelatihan",
    "judulsertifikatpelatihan": "Judul_Sertifikasi_Atau_Pelatihan", "judulsertifikat": "Judul_Sertifikasi_Atau_Pelatihan",
    "judulsertifikasi": "Judul_Sertifikasi_Atau_Pelatihan", "judulpelatihan": "Judul_Sertifikasi_Atau_Pelatihan",
    "judulsertifikatditemukan": "Judul_Sertifikasi_Atau_Pelatihan", "kompetensidicari": "Judul_Sertifikasi_Atau_Pelatihan",
    "resourcedescription": "Judul_Sertifikasi_Atau_Pelatihan",
    "tahun": "Tahun", "tahunsertifikasi": "Tahun", "tahunpelaksanaan": "Tahun",
    "tanggalterbitataumulai": "Tanggal_Terbit_Atau_Mulai", "tanggalterbit": "Tanggal_Terbit_Atau_Mulai",
    "tanggal": "Tanggal_Terbit_Atau_Mulai", "tglterbit": "Tanggal_Terbit_Atau_Mulai",
    "tanggalmulai": "Tanggal_Terbit_Atau_Mulai", "tglmulai": "Tanggal_Terbit_Atau_Mulai",
    "effectivedate": "Tanggal_Terbit_Atau_Mulai", "issueddate": "Tanggal_Terbit_Atau_Mulai", "gaineddate": "Tanggal_Gained",
    "masaberlakutahun": "Masa_Berlaku_Tahun", "masaberlaku": "Masa_Berlaku_Tahun",
    "unitkerja": "Unit_Kerja", "unit": "Unit_Kerja", "unitket": "Unit_Kerja",
    "tanggalselesai": "Tanggal_Selesai", "tanggalexpired": "Tanggal_Selesai", "tglexpired": "Tanggal_Selesai",
    "berlakusampai": "Tanggal_Selesai", "berlakusd": "Tanggal_Selesai",
    "expdate": "Tanggal_Selesai", "expirydate": "Tanggal_Selesai",
    "penyelenggara": "Penyelenggara", "lembagapenyelenggara": "Penyelenggara", "lembaga": "Penyelenggara",
    "lembagasertifikasi": "Penyelenggara", "institutedescription": "Penyelenggara",
    "namafilebaru": "Nama_File_PDF", "namafilepdf": "Nama_File_PDF", "namafile": "Nama_File_PDF",
    "scanfile": "Nama_File_PDF", "namafilediftp": "Nama_File_PDF", "documentsaved": "Document_Saved",
    "levelkhususskp": "Level_SKP", "levelskp": "Level_SKP", "competencylevel": "Level_SKP", "level": "Level_SKP",
    "perankompetensikhususskp": "Peran_SKP", "peranbidang": "Peran_SKP", "peran": "Peran_SKP", "perankompetensi": "Peran_SKP",
    "subbidang": "Sub_Bidang",
    "resourcecode": "Resource_Code", "kodebaru": "Resource_Code", "koderesource": "Resource_Code",
    "institutecode": "Institute_Code",
    "subfolderkategori": "Subfolder_FTP", "subfolder": "Subfolder_FTP",
    "fileasal": "File_Asal", "namafileasal": "File_Asal",
    "statusvalidasi": "Status_Validasi", "statussertifikat": "Status_Validasi", "keteranganalasanreview": "Catatan",
    "ukuranberkas": "Ukuran_Berkas", "pathlengkap": "Path_Lengkap",
    "resourceclass": "Resource_Class", "reqtype": "Req_Type", "primary": "Primary_Flag",
}

_CERT_MANAGER_SIGNATURE_COLS = {
    "Nama_File_PDF", "File_Asal", "Level_SKP", "Peran_SKP", "Resource_Code",
    "Institute_Code", "Subfolder_FTP", "Ukuran_Berkas", "Path_Lengkap", "Resource_Class", "Document_Saved",
}


def normalize_level_skp(raw_level: Any) -> Optional[str]:
    """
    Menormalkan input level SKP dari berbagai format Cert Manager v3.0 / MSO765:
    - "2", "2.0", "Level 2", "Level 2 - Pelaksana Madya" -> "Level 2"
    - "-" atau kosong -> None
    """
    s = _cell_str(raw_level)
    if not s or s in ("-", "NONE", "NULL", "N/A"):
        return None
    m_num = re.search(r"\b([1-9])(?:\.0+)?\b", s)
    if m_num:
        return f"Level {int(m_num.group(1))}"
    return s[:40]


def extract_level_number(raw_level: Any) -> Optional[int]:
    s = _cell_str(raw_level)
    if not s or s == "-":
        return None
    m = re.search(r"\b([1-9])(?:\.0+)?\b", s)
    return int(m.group(1)) if m else None


def resolve_resource_and_institute(
    judul: str,
    peran_skp: Optional[str] = None,
    level_skp: Optional[str] = None,
    resource_code_in: Optional[str] = None,
    institute_code_in: Optional[str] = None,
    kategori_raw: Optional[str] = None,
) -> Tuple[Optional[str], Optional[str]]:
    """
    Memetakan (Judul, Peran SKP, Level SKP, Tipe Dokumen) menjadi (resource_code, institute_code)
    sesuai aturan `ResourceCodeCatalog` di Certificate Manager v3.0 (`src/certslice/resource_codes.py`).
    """
    rc = _cell_str(resource_code_in).upper()
    if rc in ("-", "NONE", "NULL", "N/A"):
        rc = ""
    ic = _cell_str(institute_code_in).upper()
    if ic in ("-", "NONE", "NULL", "N/A"):
        ic = ""

    combined = f"{judul or ''} {peran_skp or ''} {kategori_raw or ''}".lower()
    if not rc:
        for keywords, code, default_inst, _title in RESOURCE_CODE_CATALOG:
            if any(k in combined for k in keywords):
                rc = code
                if not ic:
                    ic = default_inst
                break

    if not ic:
        if rc and rc in RESOURCE_CODE_TITLES:
            ic = RESOURCE_CODE_TITLES[rc][1]
        elif level_skp or "skp" in combined or "ketenagalistrikan" in combined or "djk" in combined:
            ic = "D002"
        elif any(k in combined for k in ("k3", "kemnaker", "bnsp", "lingkungan", "kebakaran", "smk2")):
            ic = "D001"

    return (rc[:20] if rc else None), (ic[:10] if ic else None)


def _normalize_category(
    kategori_raw: str,
    level_skp: Optional[str] = None,
    peran_skp: Optional[str] = None,
    resource_code: Optional[str] = None,
    institute_code: Optional[str] = None,
    nama_file_pdf: Optional[str] = None,
    is_cert_manager: bool = False,
) -> Optional[str]:
    """
    Menormalkan nilai kolom `Kategori_Data` / `Tipe Dokumen`:
    - Mendukung nilai v3.0: `"SKP Ketenagalistrikan"`, `"Sertifikat Standar"`, `"Sertifikasi"`, `"Pelatihan"`.
    - Mempertahankan validasi ketat untuk template 10 kolom standar (mis. `"SEMINAR"` ditolak jika bukan mode Cert Manager).
    """
    kr = (kategori_raw or "").strip().upper()
    if (
        kr.startswith("SERT")
        or "SERTIFIKAT" in kr
        or "SKP" in kr
        or "KETENAGALISTRIKAN" in kr
        or "STANDAR" in kr
        or "LISENSI" in kr
        or "BNSP" in kr
        or "KOMPETENSI" in kr
    ):
        return "SERTIFIKASI"
    if kr.startswith("PEL") or "LATIH" in kr or "COURSE" in kr or "DIKLAT" in kr or "IHT" in kr or "OJT" in kr:
        return "PELATIHAN"
    if is_cert_manager:
        if kr in ("WORKSHOP", "SEMINAR", "WEBINAR", "SOSIALISASI", "ONBOARDING", "AKADEMI"):
            return "PELATIHAN"
        if level_skp or peran_skp or resource_code or institute_code or nama_file_pdf:
            return "SERTIFIKASI"
    return None


def _norm_header(h: Any) -> str:
    return re.sub(r"[^a-z0-9]", "", str(h or "").strip().lower())


def _cell_str(v: Any) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    s = str(v).strip()
    if s == "'-":
        return "-"
    return s


_PERMANENT_TOKENS = {
    "0", "-", "SELAMANYA", "ALWAYS ACTIVE", "ALWAYS_ACTIVE", "ALWAYS-ACTIVE",
    "PERMANEN", "PERMANENT", "SEUMUR HIDUP", "TANPA MASA AKHIR", "TIDAK ADA",
    "NON-EXPIRED", "NON EXPIRED",
}

MIN_FTP_CATALOG_YEAR = 2008  # Di-pin ke folder tahun tertua pada katalog FTP Synology TDC (2008)
MIN_IMPORT_YEAR = 1980  # Batas tahun historis sertifikat lama sebelum katalog FTP 2008
DEFAULT_INTERNAL_UNIT_FALLBACK = "PT PLN Nusantara Power Services"

_KEMNAKER_NUMBER_DATE_RE = re.compile(r"^\s*5/\d{4}(\d{2})(\d{2})(\d{2})/.*/(20\d{2})\s*$")
_FTP_FOLDER_YEAR_RE = re.compile(r"(?:^|[/\\])(20\d{2})(?:[/\\]|$)")


def sanitize_birth_date_issue_date(
    tgl: Optional[date],
    tgl_selesai: Optional[date],
    tahun: Optional[int],
    nomor: str = "",
    judul: str = "",
    masa_raw: str = "",
    institute_code: Optional[str] = None,
    subfolder_ftp: str = "",
    is_cert_manager: bool = False,
) -> Tuple[Optional[date], Optional[int], Optional[Tuple[str, str]]]:
    """
    Mendeteksi & memperbaiki pola OCR 'Tanggal Lahir masuk sebagai Tanggal Terbit'
    pada sertifikat Kemnaker (span > 10 tahun) serta memblokir fragmen sisi
    belakang kartu LSP Migas (`nomor='ister'` atau `tgl.year < 2005` yang jauh
    terpaut dari tahun folder FTP).
    """
    if tgl is not None and tgl_selesai is not None and tgl_selesai.year < 9000:
        if (tgl_selesai - tgl).days > 3680:
            m_kemnaker = _KEMNAKER_NUMBER_DATE_RE.match(nomor or "")
            if m_kemnaker:
                dd_s, mm_s, yy_s, yyyy_s = m_kemnaker.groups()
                if yy_s == yyyy_s[-2:]:
                    try:
                        derived = date(int(yyyy_s), int(mm_s), int(dd_s))
                        if 1 <= (tgl_selesai.year - derived.year) <= 5:
                            return derived, derived.year, None
                    except ValueError:
                        pass

            span_years: Optional[int] = None
            if masa_raw:
                try:
                    mv = int(float(masa_raw))
                    if 1 <= mv <= 5:
                        span_years = mv
                except ValueError:
                    pass
            if span_years is None:
                if institute_code == "D001" or "lisensi" in (judul or "").lower():
                    span_years = 5
                else:
                    span_years = 3

            cand_year = tgl_selesai.year - span_years
            cand_day = 28 if (tgl_selesai.month == 2 and tgl_selesai.day == 29) else tgl_selesai.day
            try:
                cand_date = date(cand_year, tgl_selesai.month, cand_day)
            except ValueError:
                cand_date = None

            if cand_date is not None:
                hint_years = set(re.findall(r"(20\d{2})", nomor or "")) | set(
                    re.findall(r"(20\d{2})", subfolder_ftp or "")
                )
                if str(cand_date.year) in hint_years:
                    return cand_date, cand_date.year, None

            return (
                tgl,
                tahun,
                (
                    "Tanggal_Terbit_Atau_Mulai",
                    f"Selisih tanggal terbit ({tgl.isoformat()}) dan expired ({tgl_selesai.isoformat()}) "
                    "melebihi 10 tahun (terindikasi tanggal lahir pada kartu)",
                ),
            )

    if is_cert_manager and tgl is not None and tgl.year < 2005:
        if (nomor or "").strip().lower() == "ister":
            return (
                tgl,
                tahun,
                (
                    "Nomor_Sertifikat",
                    "Nomor sertifikat 'ister' terindikasi fragmen OCR sisi belakang kartu; gunakan halaman depan sertifikat",
                ),
            )
        m_folder = _FTP_FOLDER_YEAR_RE.search(subfolder_ftp or "")
        if m_folder:
            folder_year = int(m_folder.group(1))
            if folder_year - tgl.year >= 15:
                return (
                    tgl,
                    tahun,
                    (
                        "Tanggal_Terbit_Atau_Mulai",
                        f"Tanggal terbit {tgl.isoformat()} terpaut {folder_year - tgl.year} tahun dari folder FTP {folder_year} "
                        "(terindikasi tanggal lahir pada sisi belakang kartu)",
                    ),
                )

    return tgl, tahun, None

_UNIT_PLACEHOLDERS = {
    "-", "--", "none", "null", "n/a", "na", "tidak ada", "belum ditentukan",
}
_UNIT_ALIASES: Dict[str, str] = {
    "pt pjb services": DEFAULT_INTERNAL_UNIT_FALLBACK,
    "pt. pjb services": DEFAULT_INTERNAL_UNIT_FALLBACK,
    "pt. pembangkitan jawa bali services": DEFAULT_INTERNAL_UNIT_FALLBACK,
    "pt pembangkitan jawa bali services": DEFAULT_INTERNAL_UNIT_FALLBACK,
    "ubjom pltu rembang": "PLTU REMBANG",
    "ubjom pltu indramayu": "PLTU INDRAMAYU",
    "pltu 3x330 mw indramayu": "PLTU INDRAMAYU",
    "ubjom kaltim teluk": "PLTU KALTIM TELUK",
    "ubjom pulang pisau": "PLTU PULANG PISAU",
    "ubjom tanjung awar-awar": "PLTU TANJUNG AWAR-AWAR",
    "pltmg arun eksisting": "PLTMG ARUN",
    "pltmg sumbawa batch 1": "PLTMG SUMBAWA",
    "pltmg sumbawa batch 2": "PLTMG SUMBAWA",
    "pltu paiton baru": "PLTU PAITON",
    "pltu batu bara": "PLTU BATUBARA",
    "pltu batubara": "PLTU BATUBARA",
    "pltmg sumbagut": "PLTMG SUMBAGUT",
}
_NOISE_UNITS = {
    "ftp", "plan", "sertifikasi", "services", "place, date of birth", "place date of birth",
    "ujlj", "pltd besar", "pltd kecil", "pltu 600 mw",
}
_OCR_PROVIDER_RE = re.compile(
    r"^(?:pjb\s*a?[a-z]{2,10}|pjb\s*sem|fj3\s*acao?emy|pjr\s*an)$",
    re.I,
)
_ORG_UNIT_HINT_RE = re.compile(
    r"\b(?:pltu|pltmg|pltmgu|plta|pltd|pltg|pltgu|pltm|pltp|plts|ubjom|up|upk|uik|uip|uid|uiw|ulp|"
    r"dit|divisi|workshop|kantor|kilang|cng|biomassa|tugas\s+karya|koordinator|sekper|scm|spi|rms|"
    r"eng|cps|unit|pt|umum|eksternal|non\s+bso|cabang|bidang|subdit|tdc|perusahaan|instansi|dinas|kementerian)\b",
    re.I,
)


def normalize_unit_kerja(
    raw_unit: Any,
    nama_pegawai: Optional[str] = None,
    known_units_ci: Optional[Dict[str, str]] = None,
    *,
    strict_ocr: bool = False,
    fallback: str = "",
) -> str:
    """
    Membersihkan & menormalkan nilai `unit_kerja` dari Excel/OCR atau DB:
    - Memetakan alias resmi/lama (`UBJOM ...`, `PT. PJB Services`, variasi kapitalisasi) ke unit kanonik.
    - Menolak nilai sampah (angka murni, nomor surat/sertifikat, nama orang, label OCR, typo PJB Academy).
    """
    s = re.sub(r"\s+", " ", _cell_str(raw_unit)).strip(" \"'\u2018\u2019\u201c\u201d")
    if not s or s.lower() in _UNIT_PLACEHOLDERS:
        return fallback

    low = s.lower()
    if low in _UNIT_ALIASES:
        return _UNIT_ALIASES[low][:100]

    known = known_units_ci or {}
    if low in known:
        return known[low][:100]

    stripped = re.sub(r"(?i)^ubjom\s+", "", s).strip()
    stripped = re.sub(r"(?i)\s+(?:batch\s*\d+|eksisting)$", "", stripped).strip()
    if stripped and stripped.lower() != low:
        for cand in (stripped.lower(), f"pltu {stripped.lower()}"):
            if cand in _UNIT_ALIASES:
                return _UNIT_ALIASES[cand][:100]
            if cand in known:
                return known[cand][:100]

    # Tolak angka murni / tanda baca tanpa huruf memadai
    if re.fullmatch(r"[\d\W_]+", s) or len(re.sub(r"[^A-Za-z]", "", s)) < 2:
        return fallback

    # Tolak pola nomor sertifikat / surat
    if re.match(r"^no[\s.:/]", s, re.I) or s.count("/") >= 2:
        return fallback

    # Tolak label noise & variasi typo OCR lembaga penyelenggara (PJB Academy)
    if low in _NOISE_UNITS or _OCR_PROVIDER_RE.match(s):
        return fallback

    # Tolak jika nilai Unit Kerja identik dengan nama pegawai
    if nama_pegawai:
        norm_u = normalize_person_name(s)
        norm_p = normalize_person_name(nama_pegawai)
        if norm_u and norm_p and norm_u == norm_p:
            return fallback

    if strict_ocr and (low not in known) and (not _ORG_UNIT_HINT_RE.search(s)):
        return fallback

    return s[:100]


_BOILERPLATE_TITLE_SUBSTRINGS = (
    "has successfully",
    "successfully followed",
    "successfully attended",
    "successfully completed",
    "completed succesfully",
    "this is to certify",
    "certify that",
    "hereby certifies",
    "hereby certify",
    "awarded to",
    "presented to",
    "menerangkan bahwa",
    "diberikan kepada",
    "menyatakan bahwa",
    "telah mengikuti",
    "telah menyelesaikan",
    "sebagai peserta pelatihan",
    "sebagai peserta in house",
    "sebagai peserta in-house",
    "yang diselenggarakan",
    "this ems paramitra certificate",
    "blank page",
    "reverse of certificate",
)

_GENERIC_EXACT_TITLES = {
    "sertifikat",
    "certificate",
    "sertifikasi",
    "certification",
    "training",
    "pelatihan",
    "diklat",
    "unknown",
    "untitled",
    "-",
    "--",
    "n/a",
    "na",
    "none",
    "null",
    "skp",
    "lisensi",
    "lisensi k3",
    "license",
    "listrik",
    "pubt",
    "compliance (ccp)",
    "certificate of",
    "certificate of competence",
    "certificate af competence",
    "certificate ok competence",
    "certificate ak competence",
    "certificate of competency",
    "certificate of completion",
    "certificate of achievement",
    "certificate of appreciation",
    "certificate of accomplishment",
    "certificate of attendance",
    "certificate of participation",
    "certificate of training",
    "the training on",
    "a course of",
    "training of",
    "& training",
}


def is_boilerplate_or_junk_title(judul: Optional[str], *, nama_pegawai: Optional[str] = None) -> bool:
    """Deteksi apakah judul sertifikat/pelatihan merupakan boilerplate OCR/generik/sampah."""
    t = re.sub(r"\s+", " ", _cell_str(judul)).strip()
    if len(t) < 4:
        return True
    tl = t.lower()
    tl_base = re.sub(r"\s+bagian\s+\d+$", "", tl).strip()
    if tl in _GENERIC_EXACT_TITLES or tl_base in _GENERIC_EXACT_TITLES:
        return True
    if any(p in tl for p in _BOILERPLATE_TITLE_SUBSTRINGS):
        return True
    if re.match(r"^(?:online\s+training\.?\s+on|training\.?\s+on)\s+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec|\d)", tl_base):
        return True
    if not re.search(r"[A-Za-z]", t):
        return True
    if nama_pegawai:
        if normalize_person_name(t) and normalize_person_name(t) == normalize_person_name(nama_pegawai):
            return True
    return False


def sanitize_penyelenggara(raw_penyelenggara: Any) -> str:
    """Membersihkan nilai penyelenggara/lembaga dari paragraf OCR atau pemotongan batas karakter."""
    s = re.sub(r"\s+", " ", _cell_str(raw_penyelenggara)).strip()
    if not s:
        return ""
    sl = s.lower()
    if "sertifikasi kompetensi pembangkitan tenaga listrik" in sl and ("dengan ini" in sl or "sebagai lembaga" in sl):
        return "PT. Sertifikasi Kompetensi Pembangkitan Tenaga Listrik"
    if s.upper().startswith("DIREKTORAT JENDERAL PEMBINAAN PENGAWASAN KETENAGAKERJAAN") and s.upper().endswith("DAN"):
        return "Kementerian Ketenagakerjaan RI"
    if "dasindo media" in sl:
        return "Dale Carnegie Indonesia / PT. Dasindo Media"
    if "pjb academy" in sl and ("dilaksanakan di" in sl or "campus" in sl):
        return "PT PJB Academy"
    if "pusat studi energi universitas gadjah mada" in sl and "sebagai peserta" in sl:
        return "Pusat Studi Energi Universitas Gadjah Mada"
    if sl.startswith("judul project:"):
        return "PLN Corporate University"
    if sl in ("cash/bank receipt", "-", "none", "null", "n/a"):
        return ""
    return s[:200]


def sanitize_cert_title(
    raw_judul: Any,
    *,
    file_asal: str = "",
    nama_file_pdf: str = "",
    resource_code: Optional[str] = None,
    level_skp: str = "",
    peran_skp: str = "",
    nama_pegawai: str = "",
) -> Tuple[str, Optional[str]]:
    """
    Membersihkan dan memvalidasi judul sertifikat/pelatihan saat impor:
    - Menghapus tanda baca nyasar di tepi (`:`, `|`).
    - Jika terdeteksi boilerplate/generik (mis. 'Has successfully followed'), coba pulihkan
      dari `file_asal` / `nama_file_pdf` atau `resource_code`+`peran_skp`; bila tetap sampah,
      kembalikan pesan error validasi agar tidak masuk ke DB / `master_jenis_sertifikasi`.
    """
    s = re.sub(r"\s+", " ", _cell_str(raw_judul)).strip()
    s = re.sub(r"^[|:\-;.\s]+", "", s).strip()
    # Bersihkan prefix boilerplate jika langsung diikuti judul asli (mis. "Sebagai Peserta ...: Nama Judul")
    m_pref = re.match(
        r"^(?:Sebagai\s+Peserta\s+(?:Pelatihan\s*&\s*Sertifikasi|In[\s\-]*House\s+Training|Pelatihan))\s*[:;]\s*(.+)$",
        s,
        re.I,
    )
    if m_pref and len(m_pref.group(1).strip()) >= 6:
        s = m_pref.group(1).strip()

    if not is_boilerplate_or_junk_title(s, nama_pegawai=nama_pegawai):
        return s[:200], None

    # 1. Coba pulihkan dari File_Asal / Nama_File_PDF
    for fname in (file_asal, nama_file_pdf):
        if not fname:
            continue
        clean_asal = re.sub(r"(?i)\.pdf$", "", _cell_str(fname)).strip()
        clean_asal = re.sub(r"(?i)\s*fp-\d+$", "", clean_asal).strip()
        # Buang prefix NID_Nama_ jika berbentuk NID_Nama_Judul
        parts = clean_asal.split("_")
        if len(parts) >= 3 and re.match(r"^[A-Z0-9]{5,12}$", parts[0].strip(), re.I):
            clean_asal = "_".join(parts[2:]).replace("_", " ").strip()
        clean_asal = re.sub(
            r"(?i)^sertifikat\s*(peserta\s*pelatihan\s*|peseserta\s*pelatihan\s*|peserta\s*|pelatihan\s*)?",
            "",
            clean_asal,
        ).strip()
        if clean_asal and not is_boilerplate_or_junk_title(clean_asal, nama_pegawai=nama_pegawai):
            return clean_asal[:200], None

    # 2. Coba pulihkan dari Resource Code / Peran SKP
    if resource_code and resource_code in RESOURCE_CODE_TITLES:
        base_t = RESOURCE_CODE_TITLES[resource_code][0]
        cand = f"{base_t} ({level_skp})" if level_skp else base_t
        if not is_boilerplate_or_junk_title(cand, nama_pegawai=nama_pegawai):
            return cand[:200], None
    if peran_skp and not is_boilerplate_or_junk_title(peran_skp, nama_pegawai=nama_pegawai):
        cand = f"{peran_skp} ({level_skp})" if level_skp else peran_skp
        return cand[:200], None

    return s[:200], (
        f"Judul sertifikat/pelatihan terdeteksi sebagai frasa boilerplate/sampah ('{s[:60]}') "
        f"dan wajib diisi judul kompetensi yang valid"
    )


def _is_permanent_token(v: Any) -> bool:
    s = _cell_str(v).upper()
    return s in _PERMANENT_TOKENS


def _parse_date_cell(v: Any) -> Tuple[Optional[date], Optional[str]]:
    if v is None or (isinstance(v, str) and not v.strip()):
        return None, None
    if isinstance(v, datetime):
        return v.date(), None
    if isinstance(v, date):
        return v, None
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    s = str(v).strip()
    if s == "'-":
        s = "-"
    if s.upper() in ("-", "NONE", "NULL", "N/A") or s.upper() in _PERMANENT_TOKENS:
        return None, None
    # Dukungan format 8 digit angka murni YYYYMMDD dari MSO765 (`For NPS 0726.xlsx`, mis. 20240514)
    if re.fullmatch(r"\d{8}", s):
        try:
            return datetime.strptime(s, "%Y%m%d").date(), None
        except ValueError:
            return None, f"Tanggal '{s}' tidak dikenali (gunakan YYYY-MM-DD)"
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%Y/%m/%d", "%d.%m.%Y"):
        try:
            return datetime.strptime(s[:10], fmt).date(), None
        except ValueError:
            continue
    return None, f"Tanggal '{s}' tidak dikenali (gunakan YYYY-MM-DD)"


def read_rows(content: bytes, filename: str, mode: str = "auto") -> List[Dict[str, Any]]:
    """Membaca .xlsx/.xlsm/.xls/.csv menjadi list dict {kolom_baku: nilai, '_row': nomor_baris}."""
    name = (filename or "").lower()
    if not name.endswith((".xlsx", ".xlsm", ".xls", ".csv")):
        raise HTTPException(status_code=400, detail="Berkas tidak valid. Unggah Excel (.xlsx/.xls) atau CSV (.csv) sesuai template baku.")
    try:
        detected_kind = validate_spreadsheet_bytes(
            content,
            filename=filename,
            allowed_kinds=("xlsx", "xls", "csv"),
        )
    except Exception as exc:
        raise_http_for_upload_error(exc)

    mode_norm = (mode or "auto").strip().lower()
    if detected_kind == "csv":
        text = content.decode("utf-8-sig", errors="replace")
        sample = text[:2048]
        delim = ";" if sample.count(";") > sample.count(",") else ","
        matrix = [list(r) for r in csv.reader(io.StringIO(text), delimiter=delim)]
    else:
        from openpyxl import load_workbook
        try:
            wb = load_workbook(filename=io.BytesIO(content), data_only=True, read_only=True)
            ws = wb.active
            matrix = []
            for r in ws.iter_rows(values_only=True):
                matrix.append(list(r))
                if len(matrix) > MAX_ROWS + 50:
                    break
            # Jika sheet pertama adalah Ringkasan_Unit (tidak punya kolom NID/Nama_Pegawai), cari sheet lain yang punya kolom NID atau Nama_Pegawai
            first_mapped = {_HEADER_ALIASES.get(_norm_header(h)) for h in matrix[0]} if matrix else set()
            if matrix and "NID" not in first_mapped and "Nama_Pegawai" not in first_mapped and len(wb.sheetnames) > 1:
                for sname in wb.sheetnames:
                    ws_cand = wb[sname]
                    cand_rows = []
                    for r in ws_cand.iter_rows(values_only=True):
                        cand_rows.append(list(r))
                        if len(cand_rows) > MAX_ROWS + 50:
                            break
                    cand_mapped = {_HEADER_ALIASES.get(_norm_header(h)) for h in cand_rows[0]} if cand_rows else set()
                    if cand_rows and ("NID" in cand_mapped or "Nama_Pegawai" in cand_mapped):
                        matrix = cand_rows
                        break
            wb.close()
        except Exception as exc:
            # Fallback jika file .xls berbasis teks/TSV/CSV
            if name.endswith(".xls"):
                try:
                    text = content.decode("utf-8-sig", errors="replace")
                    delim = "\t" if "\t" in text[:2048] else (";" if text[:2048].count(";") > text[:2048].count(",") else ",")
                    matrix = [list(r) for r in csv.reader(io.StringIO(text), delimiter=delim)]
                except Exception:
                    raise HTTPException(status_code=400, detail=f"Gagal membaca file Excel: {type(exc).__name__}. Pastikan berkas .xlsx/.xls tidak rusak.")
            else:
                raise HTTPException(status_code=400, detail=f"Gagal membaca file Excel: {type(exc).__name__}. Pastikan berkas .xlsx tidak rusak.")
    if not matrix:
        raise HTTPException(status_code=400, detail="Sheet Excel kosong.")
    raw_first_headers = [_norm_header(h) for h in matrix[0]]
    header = [_HEADER_ALIASES.get(nh) for nh in raw_first_headers]
    header_set = {h for h in header if h}

    # Deteksi apakah file berasal dari MSO765 (`For NPS 0726.xlsx`), Certificate Manager v3.0, Export Website Monitoring, atau Sertifikat Eksternal
    is_mso765 = "NID" in header_set and "Resource_Code" in header_set and (
        "Resource_Class" in header_set or "Institute_Code" in header_set or "Tanggal_Gained" in header_set or "Document_Saved" in header_set
    )
    is_web_export = "NID" in header_set and "Nama_Pegawai" in header_set and (
        "judulsertifikasi" in raw_first_headers or "judulpelatihan" in raw_first_headers or "berlakusampai" in raw_first_headers
    )
    inferred_default_kategori = "PELATIHAN" if "judulpelatihan" in raw_first_headers else ("SERTIFIKASI" if is_web_export else None)
    is_cert_manager_sheet = is_mso765 or is_web_export or bool(header_set & _CERT_MANAGER_SIGNATURE_COLS)

    is_external_sheet = (
        mode_norm in ("external", "eksternal")
        or (
            mode_norm == "auto"
            and "NID" not in header_set
            and ("Instansi" in header_set or "namapeserta" in raw_first_headers or "Tanggal_Pelaksanaan" in header_set)
        )
    )

    has_date = (
        "Tanggal_Terbit_Atau_Mulai" in header_set
        or "Tanggal_Selesai" in header_set
        or "Tanggal_Gained" in header_set
        or "Tanggal_Pelaksanaan" in header_set
    )
    if is_external_sheet:
        required_ext = ["Nama_Pegawai", "Judul_Sertifikasi_Atau_Pelatihan"]
        missing = [
            h for h in required_ext
            if h not in header_set and not (h == "Judul_Sertifikasi_Atau_Pelatihan" and "File_Asal" in header_set)
        ]
        if missing:
            raise HTTPException(status_code=400, detail=(
                "Format header kolom sertifikat eksternal tidak sesuai (kolom tidak ditemukan: " + ", ".join(missing) +
                "). Minimal wajib memuat Nama_Peserta dan Judul_Pelatihan."))
    elif not is_mso765:
        required = (
            ["NID", "Nama_Pegawai", "Judul_Sertifikasi_Atau_Pelatihan", "Tahun"]
            if is_cert_manager_sheet
            else ["NID", "Nama_Pegawai", "Kategori_Data", "Judul_Sertifikasi_Atau_Pelatihan", "Tahun"]
        )
        if mode_norm == "internal":
            required = [h for h in required if h != "NID"]
        missing = [h for h in required if h not in header_set and not (h == "Tahun" and has_date)]
        if missing:
            raise HTTPException(status_code=400, detail=(
                "Format header kolom tidak sesuai template baku TDC (kolom tidak ditemukan: " + ", ".join(missing) +
                "). Harap gunakan tombol Download Template."))

    rows: List[Dict[str, Any]] = []
    for idx, raw in enumerate(matrix[1:], start=2):
        if raw is None or not any(_cell_str(c) for c in raw):
            continue
        rec: Dict[str, Any] = {
            "_row": idx,
            "_is_cert_manager": is_cert_manager_sheet,
            "_is_mso765": is_mso765,
            "_is_external": is_external_sheet,
        }
        for col, key in enumerate(header):
            if key and col < len(raw) and key not in rec:
                rec[key] = raw[col]
        if inferred_default_kategori and not _cell_str(rec.get("Kategori_Data")):
            rec["Kategori_Data"] = inferred_default_kategori
        # Jika Tanggal_Terbit_Atau_Mulai kosong tetapi Tanggal_Gained ada (MSO765), gunakan Tanggal_Gained
        if not _cell_str(rec.get("Tanggal_Terbit_Atau_Mulai")) and _cell_str(rec.get("Tanggal_Gained")):
            rec["Tanggal_Terbit_Atau_Mulai"] = rec["Tanggal_Gained"]
        # Otomatis derive Tahun jika kolom Tahun tidak ada tetapi ada Tanggal Terbit / Selesai
        if ("Tahun" not in rec or not _cell_str(rec.get("Tahun"))) and rec.get("Tanggal_Terbit_Atau_Mulai"):
            t_val, _ = _parse_date_cell(rec.get("Tanggal_Terbit_Atau_Mulai"))
            if t_val:
                rec["Tahun"] = t_val.year
        elif ("Tahun" not in rec or not _cell_str(rec.get("Tahun"))) and rec.get("Tanggal_Selesai"):
            t_val, _ = _parse_date_cell(rec.get("Tanggal_Selesai"))
            if t_val:
                rec["Tahun"] = t_val.year
        # Kompatibilitas: kolom ke-11 tanpa header dulu dibaca sebagai masa berlaku (3/5)
        if "Masa_Berlaku_Tahun" not in rec and len(raw) > 10 and len(matrix[0]) <= 10 and not is_mso765 and not is_external_sheet and _cell_str(raw[10]):
            rec["Masa_Berlaku_Tahun"] = raw[10]
        rows.append(rec)
    if len(rows) > MAX_ROWS:
        raise HTTPException(status_code=400, detail=f"Maksimal {MAX_ROWS} baris per berkas (berkas ini {len(rows)} baris). Pecah menjadi beberapa berkas.")
    return rows


def _resolve_row_nid(raw_nid: Any, raw_nama: Any) -> Tuple[str, bool]:
    """Menentukan NID efektif baris internal serta flag apakah pegawai berstatus tanpa NID resmi."""
    raw_nid_u = _cell_str(raw_nid).upper()
    nama_clean = re.sub(r"\s+", " ", _cell_str(raw_nama))
    if is_missing_nid_token(raw_nid_u):
        compound = extract_compound_nid_name(nama_clean)
        if compound is not None:
            nid_cand, nama_cand, _ = compound
            if (
                not is_invalid_pegawai_nid(nid_cand)
                and is_junk_pegawai_name(nama_cand, nid_cand, allow_hr_disambiguator=False, strict_digits=True) is None
            ):
                return nid_cand, False
            return "", False
        if nama_clean and is_junk_pegawai_name(nama_clean, allow_hr_disambiguator=False, strict_digits=True) is not None:
            return "", False
        if nama_clean and normalize_person_name(nama_clean):
            return make_synthetic_nid(nama_clean), True
        return "", False
    if is_synthetic_nid(raw_nid_u):
        return raw_nid_u, True
    return raw_nid_u, False


class _Ctx:
    """Peta data yang dimuat sekali di awal & diperbarui seiring baris diproses."""

    def __init__(self, db, rows, row_overrides: Optional[Dict[str, str]] = None):
        from models import Pegawai, KodeJabatan, MasterJenisSertifikasi, Sertifikasi, Pelatihan, RiwayatSertifikasi
        self.db = db
        self.row_overrides: Dict[str, str] = {
            str(k).strip(): str(v).strip().upper()
            for k, v in (row_overrides or {}).items()
            if str(k).strip() and str(v or "").strip()
        }
        nids = set()
        non_nid_norm_names = set()
        for r in rows:
            eff_nid, eff_is_non = _resolve_row_nid(r.get("NID"), r.get("Nama_Pegawai"))
            if eff_nid:
                nids.add(eff_nid)
            if eff_is_non:
                nn = normalize_person_name(_cell_str(r.get("Nama_Pegawai")))
                if nn:
                    non_nid_norm_names.add(nn)
        for ov_val in self.row_overrides.values():
            if ov_val != "__RESTORE_NON_NID__" and not is_synthetic_nid(ov_val):
                nids.add(ov_val)

        self.pegawai = {
            p.nid.upper(): p
            for p in db.query(Pegawai).options(joinedload(Pegawai.jabatan)).filter(Pegawai.nid.in_(nids)).all()
        } if nids else {}

        # Peta pegawai aktif ber-NID resmi untuk lineage merge & pencocokan nama unik (zero N+1)
        self.active_official_by_norm_name: Dict[str, List[Any]] = {}
        self.active_by_id: Dict[int, Any] = {}
        lineage_ids = {
            int(p.merged_into_pegawai_id)
            for p in self.pegawai.values()
            if p.deleted_at is not None and p.merged_into_pegawai_id is not None
        }
        if non_nid_norm_names or lineage_ids:
            official_rows = (
                db.query(Pegawai)
                .options(joinedload(Pegawai.jabatan))
                .filter(Pegawai.deleted_at.is_(None), ~Pegawai.nid.ilike("NON-NID-%"))
                .order_by(Pegawai.nid.asc())
                .all()
            )
            for op in official_rows:
                self.active_by_id[int(op.id_pegawai)] = op
                if non_nid_norm_names:
                    onorm = normalize_person_name(op.nama_lengkap)
                    if onorm in non_nid_norm_names:
                        self.active_official_by_norm_name.setdefault(onorm, []).append(op)
            # Pastikan target lineage & match unik ikut dimuat agar anti-duplikat/riwayat akurat
            for mid in lineage_ids:
                tgt = self.active_by_id.get(mid)
                if tgt is not None:
                    self.pegawai.setdefault(tgt.nid.upper(), tgt)
            for onorm in non_nid_norm_names:
                matches = self.active_official_by_norm_name.get(onorm, [])
                if len(matches) == 1:
                    self.pegawai.setdefault(matches[0].nid.upper(), matches[0])

        self.ellipse_pegawai_ids = {
            p.id_pegawai for p in self.pegawai.values() if p.direktorat and p.direktorat.strip()
        }
        self.known_units_ci: Dict[str, str] = {}
        for (u_name,) in (
            db.query(Pegawai.unit_kerja)
            .filter(Pegawai.deleted_at.is_(None), Pegawai.direktorat.isnot(None), Pegawai.direktorat != "")
            .distinct()
            .all()
        ):
            u_clean = re.sub(r"\s+", " ", str(u_name or "")).strip()
            if u_clean:
                self.known_units_ci[u_clean.lower()] = u_clean
        self.email_owner = {
            e.lower(): owner_nid.upper()
            for e, owner_nid in db.query(Pegawai.email_korporat, Pegawai.nid).all()
            if e and owner_nid
        }
        self.jabatan = {j.kode_jabatan.upper(): j for j in db.query(KodeJabatan).all()}
        self.master = {m.kode_sertifikasi.upper(): m for m in db.query(MasterJenisSertifikasi).all()}
        ids = [p.id_pegawai for p in self.pegawai.values()]
        self.sert: Dict[Tuple[int, str], List[Any]] = {}
        self.riw_keys = set()
        self.riw_by_sert: Dict[int, List[Any]] = {}
        self.riw_by_key: Dict[Tuple[int, str, int], Any] = {}
        self.pel_keys = set()
        self.pegawai_max_year: Dict[int, int] = {}
        if ids:
            for s in db.query(Sertifikasi).filter(Sertifikasi.id_pegawai.in_(ids), Sertifikasi.deleted_at.is_(None)).all():
                self.sert.setdefault((s.id_pegawai, s.judul_sertifikasi.strip().lower()), []).append(s)
                if s.tahun_sertifikasi:
                    self.pegawai_max_year[s.id_pegawai] = max(
                        self.pegawai_max_year.get(s.id_pegawai, 0), int(s.tahun_sertifikasi)
                    )
            for r in db.query(RiwayatSertifikasi).filter(RiwayatSertifikasi.id_pegawai.in_(ids)).all():
                r_key = (r.id_pegawai, r.judul_sertifikasi_lama.strip().lower(), int(r.tahun_sertifikasi_lama))
                self.riw_keys.add(r_key)
                self.riw_by_key[r_key] = r
                self.riw_by_sert.setdefault(r.id_sertifikasi_asal, []).append(r)
                if r.tahun_sertifikasi_lama:
                    self.pegawai_max_year[r.id_pegawai] = max(
                        self.pegawai_max_year.get(r.id_pegawai, 0), int(r.tahun_sertifikasi_lama)
                    )
            for p in db.query(Pelatihan.id_pegawai, Pelatihan.judul_pelatihan, Pelatihan.tahun_pelaksanaan) \
                    .filter(Pelatihan.id_pegawai.in_(ids), Pelatihan.deleted_at.is_(None)).all():
                self.pel_keys.add((p[0], p[1].strip().lower(), int(p[2])))
                if p[2]:
                    self.pegawai_max_year[p[0]] = max(self.pegawai_max_year.get(p[0], 0), int(p[2]))
        self.preexisting_sdm_only_ids = {
            p.id_pegawai for p in self.pegawai.values() if p.id_pegawai not in self.pegawai_max_year
        }
        self.batch_keys = set()
        self.new_nids = set()


def _precreate_pegawai(db, validated, ctx: "_Ctx") -> None:
    """Membuat SEMUA pegawai baru sekaligus lalu satu kali flush (INSERT batch)."""
    from models import Pegawai
    fresh = []
    for _row, v in validated:
        if v["nid"] in ctx.pegawai or v["nid"] in ctx.new_nids:
            continue
        jab = ctx.jabatan[v["kode_jab"]] if v["kode_jab"] else _ensure_placeholder_jabatan(db, ctx)
        default_unit = DEFAULT_INTERNAL_UNIT_FALLBACK if v.get("is_cert_manager") else "Belum ditentukan"
        peg = Pegawai(nid=v["nid"], nama_lengkap=v["nama"], id_jabatan=jab.id_jabatan, email_korporat=v["email"],
                      unit_kerja=v["unit"] or default_unit, status_aktif=1)
        fresh.append(peg)
        ctx.pegawai[v["nid"]] = peg
        ctx.email_owner[v["email"].lower()] = v["nid"]
        ctx.new_nids.add(v["nid"])
    if fresh:
        db.add_all(fresh)
        db.flush()


def _validate(row: Dict[str, Any], ctx: _Ctx) -> Tuple[Optional[Dict[str, Any]], List[Dict[str, str]], Dict[str, Any]]:
    errs: List[Dict[str, str]] = []
    row_meta: Dict[str, Any] = {}

    def err(kolom, pesan):
        errs.append({"kolom": kolom, "pesan": pesan})

    nid, is_non_nid = _resolve_row_nid(row.get("NID"), row.get("Nama_Pegawai"))
    nama = re.sub(r"\s+", " ", _cell_str(row.get("Nama_Pegawai")))
    raw_nid_missing = is_missing_nid_token(row.get("NID"))
    compound_tail = ""
    if raw_nid_missing and not is_non_nid and nid:
        compound = extract_compound_nid_name(nama)
        if compound is not None:
            _cnid, cnama, ctail = compound
            if _cnid == nid:
                nama = cnama
                compound_tail = ctail
    raw_email_cell = _cell_str(row.get("Email_Korporat"))
    if raw_email_cell.lower() in ("-", "--", "none", "null", "n/a", "na", "tidak ada"):
        raw_email_cell = ""
    email = normalize_email_address(raw_email_cell, nid=nid) if raw_email_cell else ""
    kode_jab = _cell_str(row.get("Kode_Jabatan")).upper()
    if kode_jab in ("-", "NONE", "NULL"):
        kode_jab = ""
    kategori_raw = _cell_str(row.get("Kategori_Data")).upper()
    kode_sert = _cell_str(row.get("Kode_Sertifikasi")).upper()
    nomor = _cell_str(row.get("Nomor_Sertifikat"))
    if nomor.upper() in ("-", "NONE", "NULL", "ISTER", "NO", "NO.", "NOMOR"):
        nomor = ""
    judul = re.sub(r"\s+", " ", _cell_str(row.get("Judul_Sertifikasi_Atau_Pelatihan")))
    penyelenggara = sanitize_penyelenggara(row.get("Penyelenggara"))

    nama_file_pdf = _cell_str(row.get("Nama_File_PDF"))
    raw_level_skp = _cell_str(row.get("Level_SKP"))
    level_skp = normalize_level_skp(raw_level_skp) or ""
    lvl_num = extract_level_number(raw_level_skp)
    peran_skp = _cell_str(row.get("Peran_SKP"))
    if peran_skp in ("-", "NONE", "NULL"):
        peran_skp = ""
    if not peran_skp and lvl_num and lvl_num in SKP_LEVEL_NAMES:
        peran_skp = SKP_LEVEL_NAMES[lvl_num]
    file_asal = _cell_str(row.get("File_Asal"))
    resource_code_raw = _cell_str(row.get("Resource_Code"))
    institute_code_raw = _cell_str(row.get("Institute_Code"))
    subfolder_ftp = _cell_str(row.get("Subfolder_FTP"))
    if subfolder_ftp in ("-", "NONE", "NULL"):
        subfolder_ftp = ""

    is_mso765 = bool(row.get("_is_mso765"))
    is_cert_manager = bool(
        row.get("_is_cert_manager")
        or nama_file_pdf
        or file_asal
        or level_skp
        or peran_skp
        or resource_code_raw
        or institute_code_raw
        or subfolder_ftp
        or kategori_raw in ("SKP KETENAGALISTRIKAN", "SERTIFIKAT STANDAR")
    )
    unit = normalize_unit_kerja(
        row.get("Unit_Kerja"),
        nama_pegawai=nama,
        known_units_ci=ctx.known_units_ci,
        strict_ocr=is_cert_manager,
        fallback=(DEFAULT_INTERNAL_UNIT_FALLBACK if is_cert_manager else ""),
    )

    peg = ctx.pegawai.get(nid) if nid else None
    override_val = ctx.row_overrides.get(str(row["_row"]))
    restore_non_nid = False
    redirected_from_non_nid = False
    resolution_note = ""
    handled_deleted_non_nid = False

    if is_non_nid or override_val:
        if override_val == "__RESTORE_NON_NID__":
            if not is_non_nid or peg is None or peg.deleted_at is None or peg.merged_into_pegawai_id is not None:
                err("NID", "Aksi pemulihan __RESTORE_NON_NID__ hanya berlaku untuk data NON-NID yang dihapus manual.")
                handled_deleted_non_nid = True
            else:
                restore_non_nid = True
                resolution_note = f"Data sementara {nid} dipulihkan atas pilihan manual"
        elif override_val:
            target_peg = ctx.pegawai.get(override_val)
            if target_peg is None or target_peg.deleted_at is not None or is_synthetic_nid(target_peg.nid):
                err("NID", f"NID tujuan pilihan manual '{override_val}' tidak ditemukan atau tidak aktif.")
                handled_deleted_non_nid = True
            else:
                nid = target_peg.nid
                is_non_nid = False
                peg = target_peg
                redirected_from_non_nid = True
                resolution_note = f"Dipilih manual ke NID {target_peg.nid}"
        elif is_non_nid:
            # 2. Exact Merge Lineage
            if peg is not None and peg.deleted_at is not None and peg.merged_into_pegawai_id is not None:
                target_peg = ctx.active_by_id.get(int(peg.merged_into_pegawai_id))
                if target_peg is not None and not is_synthetic_nid(target_peg.nid):
                    nid = target_peg.nid
                    is_non_nid = False
                    peg = target_peg
                    redirected_from_non_nid = True
                    resolution_note = f"Diarahkan otomatis ke NID resmi {target_peg.nid} (riwayat penggabungan)"
            # 3. Auto-Match Nama Unik 1-to-1
            if is_non_nid and not redirected_from_non_nid:
                norm_nama_res = normalize_person_name(nama)
                matches = ctx.active_official_by_norm_name.get(norm_nama_res, []) if norm_nama_res else []
                if len(matches) == 1:
                    target_peg = matches[0]
                    nid = target_peg.nid
                    is_non_nid = False
                    peg = target_peg
                    redirected_from_non_nid = True
                    resolution_note = f"Diarahkan otomatis ke NID resmi {target_peg.nid} (cocok nama unik)"
                elif len(matches) >= 2:
                    # 4. Nama Kembar / Ambigu
                    err("NID", f"Ditemukan {len(matches)} pegawai aktif bernama sama ('{nama}'); pilih pegawai tujuan secara manual.")
                    row_meta["needs_resolution"] = "AMBIGUOUS_NAME"
                    row_meta["candidates"] = [
                        {
                            "nid": m.nid,
                            "nama_lengkap": m.nama_lengkap,
                            "unit_kerja": m.unit_kerja or "-",
                            "nama_jabatan": m.jabatan.nama_jabatan if m.jabatan else "-",
                            "email_korporat": format_email_display(m.email_korporat, "-"),
                        }
                        for m in matches
                    ]
                    handled_deleted_non_nid = True
            # 5. NON-NID-* terhapus manual tanpa lineage & tanpa kandidat aktif ber-NID resmi
            if is_non_nid and peg is not None and peg.deleted_at is not None and not row_meta.get("needs_resolution"):
                err("NID", f"Pegawai tanpa NID ({nid}) sebelumnya dihapus manual; pilih pulihkan secara eksplisit jika ingin mengaktifkan kembali datanya.")
                row_meta["needs_resolution"] = "DELETED_NON_NID"
                row_meta["candidates"] = []
                handled_deleted_non_nid = True

    if is_mso765 and not nama:
        nama = peg.nama_lengkap if peg else f"Pegawai {nid}"
    if is_mso765 and not kategori_raw:
        kategori_raw = "SERTIFIKASI"

    if not nid:
        err("NID", "NID wajib diisi")
    elif not re.fullmatch(r"[A-Z0-9][A-Z0-9.\-]{2,29}", nid):
        err("NID", f"NID '{nid}' tidak valid (huruf/angka, 3–30 karakter)")
    elif not is_non_nid:
        nid_guard_err = is_invalid_pegawai_nid(nid)
        if nid_guard_err:
            err("NID", nid_guard_err)
    if not nama:
        err("Nama_Pegawai", "Nama pegawai wajib diisi")
    else:
        nama_clean_val, nama_guard_err = validate_person_name(
            nama,
            nid=nid if not is_non_nid else None,
            allow_hr_disambiguator=False,
            allow_placeholder_prefix=is_mso765,
            strict_digits=True,
        )
        if nama_guard_err:
            err("Nama_Pegawai", nama_guard_err)
        elif nama_clean_val:
            nama = nama_clean_val

    if compound_tail and (not judul or judul.upper() in ("CERTIFICATE", "SERTIFIKAT", "SKP", "", "NONE", "-")):
        judul = compound_tail

    # Resolusi Resource Code & Institute Code
    resource_code, institute_code = resolve_resource_and_institute(
        judul=judul,
        peran_skp=peran_skp,
        level_skp=level_skp,
        resource_code_in=resource_code_raw,
        institute_code_in=institute_code_raw,
        kategori_raw=kategori_raw,
    )

    # Jika dari MSO765 (`For NPS 0726.xlsx`) dan judul belum ada, turunkan dari Resource Code + Level SKP
    if is_mso765 and not judul and resource_code:
        base_title = RESOURCE_CODE_TITLES.get(resource_code, (f"Sertifikasi Kompetensi {resource_code}", "D002"))[0]
        judul = f"{base_title} ({level_skp})" if level_skp else base_title

    # Penyesuaian judul jika ada parameter Level / Peran SKP atau nama file asal
    if level_skp or peran_skp:
        if judul.upper() in ("CERTIFICATE", "SERTIFIKAT", "SKP", "", "NONE", "-"):
            parts = [p for p in ["SKP", peran_skp, f"({level_skp})" if level_skp else ""] if p]
            judul = " ".join(parts)
        elif level_skp and level_skp.lower() not in judul.lower():
            lvl_num = extract_level_number(level_skp)
            if not (lvl_num and f"level {lvl_num}" in judul.lower()):
                judul = f"{judul} ({level_skp})"
    elif judul.upper() in ("CERTIFICATE", "SERTIFIKAT", "", "NONE", "-") and file_asal:
        clean_asal = re.sub(r"(?i)\.pdf$", "", file_asal)
        clean_asal = re.sub(r"(?i)\s*fp-\d+$", "", clean_asal)
        clean_asal = re.sub(r"(?i)^sertifikat\s*(peserta\s*pelatihan\s*|peseserta\s*pelatihan\s*|peserta\s*|pelatihan\s*)?", "", clean_asal).strip()
        if clean_asal:
            judul = clean_asal

    if not judul:
        err("Judul_Sertifikasi_Atau_Pelatihan", "Judul wajib diisi")
    else:
        judul, title_guard_err = sanitize_cert_title(
            judul,
            file_asal=file_asal,
            nama_file_pdf=nama_file_pdf,
            resource_code=resource_code,
            level_skp=level_skp,
            peran_skp=peran_skp,
            nama_pegawai=nama,
        )
        if title_guard_err:
            err("Judul_Sertifikasi_Atau_Pelatihan", title_guard_err)

    kategori = _normalize_category(
        kategori_raw=kategori_raw,
        level_skp=level_skp,
        peran_skp=peran_skp,
        resource_code=resource_code,
        institute_code=institute_code,
        nama_file_pdf=nama_file_pdf,
        is_cert_manager=is_cert_manager,
    )
    if not kategori:
        err("Kategori_Data", f"Kategori '{kategori_raw or '(kosong)'}' tidak dikenal (isi SERTIFIKASI atau PELATIHAN)")

    tgl, tgl_err = _parse_date_cell(row.get("Tanggal_Terbit_Atau_Mulai"))
    if tgl_err:
        err("Tanggal_Terbit_Atau_Mulai", tgl_err)
    tgl_selesai, tgl_s_err = _parse_date_cell(row.get("Tanggal_Selesai"))
    if tgl_s_err:
        err("Tanggal_Selesai", tgl_s_err)

    tahun_raw = _cell_str(row.get("Tahun"))
    tahun: Optional[int] = None
    if tahun_raw:
        try:
            tahun = int(float(tahun_raw))
        except ValueError:
            err("Tahun", f"Tahun '{tahun_raw}' bukan angka")
    elif tgl:
        tahun = tgl.year
    else:
        err("Tahun", "Tahun wajib diisi")

    masa_raw = _cell_str(row.get("Masa_Berlaku_Tahun"))
    if kategori == "SERTIFIKASI" and not tgl_err and not tgl_s_err:
        tgl, tahun, dob_err = sanitize_birth_date_issue_date(
            tgl=tgl,
            tgl_selesai=tgl_selesai,
            tahun=tahun,
            nomor=nomor,
            judul=judul,
            masa_raw=masa_raw,
            institute_code=institute_code,
            subfolder_ftp=subfolder_ftp,
            is_cert_manager=is_cert_manager,
        )
        if dob_err:
            err(dob_err[0], dob_err[1])

    this_year = today_wib().year
    max_year = max(this_year + 1, 2027)
    if tahun is not None and not (MIN_IMPORT_YEAR <= tahun <= max_year):
        err("Tahun", f"Tahun {tahun} di luar rentang wajar ({MIN_IMPORT_YEAR}–{max_year})")
    if tgl and tgl.year > this_year:
        err("Tanggal_Terbit_Atau_Mulai", f"Tanggal {tgl.isoformat()} masih di masa depan (melewati tahun berjalan {this_year})")

    if email and not EMAIL_RE.match(email):
        err("Email_Korporat", f"Format email '{email}' tidak valid")
    elif email:
        owner = ctx.email_owner.get(email.lower())
        if owner and owner != nid:
            if is_cert_manager:
                local_p, _, dom_p = email.partition("@")
                base_local = local_p.split("+")[0]
                email = normalize_email_address(f"{base_local}+{nid}@{dom_p}", nid=nid)
                ctx.email_owner[email.lower()] = nid
            else:
                err("Email_Korporat", f"Email '{email}' sudah dipakai pegawai lain (NID {owner})")
    if peg is None and not email and nid:
        if is_non_nid:
            email = make_synthetic_email(nid)
            ctx.email_owner[email.lower()] = nid
        elif is_cert_manager:
            email = make_default_corp_email(nid, ctx.email_owner)
            ctx.email_owner[email.lower()] = nid
        else:
            err("Email_Korporat", "Email korporat wajib diisi untuk pegawai baru (tujuan pengingat masa berlaku)")
    if kode_jab and kode_jab not in ctx.jabatan:
        if is_cert_manager:
            matched_jab = next((j for j in ctx.jabatan.values() if j.nama_jabatan.strip().lower() == kode_jab.strip().lower()), None)
            if matched_jab:
                kode_jab = matched_jab.kode_jabatan
            else:
                kode_jab = ""  # fallback ke PLACEHOLDER_JABATAN
        else:
            err("Kode_Jabatan", f"Kode jabatan '{kode_jab}' belum terdaftar di Master Kode Jabatan")
    if peg is not None and peg.deleted_at is not None and not restore_non_nid and not handled_deleted_non_nid:
        err("NID", f"Pegawai {nid} sudah dihapus dari sistem; pulihkan terlebih dahulu sebelum mengimpor datanya")

    masa = None
    master = None
    if kategori == "SERTIFIKASI":
        masa_raw = _cell_str(row.get("Masa_Berlaku_Tahun"))
        tgl_selesai_raw = _cell_str(row.get("Tanggal_Selesai"))
        wants_permanent = (
            _is_permanent_token(masa_raw)
            or (bool(tgl_selesai_raw) and _is_permanent_token(tgl_selesai_raw))
            or kode_sert in ("SKK-TETAP-00", "SELAMANYA", "ALWAYS_ACTIVE", "ALWAYS-ACTIVE", "PERMANEN")
            or "TETAP" in kode_sert
            or "PERMANEN" in kode_sert
            or "SELAMANYA" in kode_sert
            or "ALWAYS" in kode_sert
        )
        if kode_sert in ("SELAMANYA", "ALWAYS_ACTIVE", "ALWAYS-ACTIVE", "PERMANEN") and kode_sert not in ctx.master:
            kode_sert = "SKK-TETAP-00"
        if not kode_sert:
            if wants_permanent:
                master = ctx.master.get("SKK-TETAP-00")
                if master is None and not errs:
                    master = _ensure_dynamic_master(
                        ctx,
                        judul or "Sertifikasi Kompetensi Profesi Tetap (Tanpa Masa Akhir)",
                        0,
                        resource_code=resource_code,
                        institute_code=institute_code,
                        explicit_kode="SKK-TETAP-00",
                        penyelenggara=penyelenggara,
                    )
                if master is not None:
                    kode_sert = master.kode_sertifikasi
                masa = 0
            else:
                # 1. Coba auto-match judul dengan master_jenis_sertifikasi yang sudah terdaftar
                norm_j = judul.strip().lower()
                matched_m = None
                for m in ctx.master.values():
                    mj_norm = m.nama_sertifikasi.strip().lower()
                    if mj_norm == norm_j or mj_norm in norm_j or norm_j in mj_norm:
                        matched_m = m
                        break
                if matched_m:
                    kode_sert = matched_m.kode_sertifikasi
                    master = matched_m
                    masa = 0 if wants_permanent else int(master.masa_berlaku_tahun)
                else:
                    # 2. Cek durasi dari Masa_Berlaku_Tahun, selisih tanggal terbit & selesai, atau Institute Code (D001=5 thn, D002=3 thn)
                    calc_masa = 0 if wants_permanent else None
                    if calc_masa is None and masa_raw:
                        try:
                            mv = int(float(masa_raw))
                            if mv in (0, 1, 2, 3, 4, 5):
                                calc_masa = mv
                        except ValueError:
                            pass
                    if calc_masa is None and tgl and tgl_selesai:
                        calc_masa = 5 if (tgl_selesai - tgl).days > 365 * 3.5 else 3
                    if calc_masa is None and institute_code == "D001":
                        calc_masa = 5
                    if calc_masa is None and (is_cert_manager or not kode_sert):
                        calc_masa = 3  # Standar default masa berlaku sertifikasi PLN (3 tahun)

                    if calc_masa is not None:
                        if not errs:
                            master = _ensure_dynamic_master(
                                ctx, judul, calc_masa,
                                resource_code=resource_code, institute_code=institute_code,
                                penyelenggara=penyelenggara,
                            )
                            kode_sert = master.kode_sertifikasi
                        masa = calc_masa
                    else:
                        err("Kode_Sertifikasi", "Kode sertifikasi wajib diisi untuk kategori SERTIFIKASI")
        else:
            master = ctx.master.get(kode_sert)
            if master is None:
                # Template dasar non-Cert-Manager menolak kode sertifikasi tak dikenal kecuali disertai durasi/permanen eksplisit
                if not is_cert_manager and not wants_permanent and not masa_raw:
                    err("Kode_Sertifikasi", f"Kode sertifikasi '{kode_sert}' belum terdaftar di Master Sertifikasi")
                else:
                    calc_masa = 0 if wants_permanent else None
                    if calc_masa is None and masa_raw:
                        try:
                            mv = int(float(masa_raw))
                            if mv in (0, 1, 2, 3, 4, 5):
                                calc_masa = mv
                        except ValueError:
                            pass
                    if calc_masa is None and tgl and tgl_selesai:
                        calc_masa = 5 if (tgl_selesai - tgl).days > 365 * 3.5 else 3
                    if calc_masa is None and (institute_code == "D001" or kode_sert.endswith("-05")):
                        calc_masa = 5
                    if calc_masa is None:
                        calc_masa = 3
                    if not errs:
                        master = _ensure_dynamic_master(
                            ctx,
                            judul or f"Sertifikasi {kode_sert}",
                            calc_masa,
                            resource_code=resource_code,
                            institute_code=institute_code,
                            explicit_kode=kode_sert,
                            penyelenggara=penyelenggara,
                        )
                    masa = calc_masa
            else:
                masa = 0 if wants_permanent else int(master.masa_berlaku_tahun)
        if masa_raw:
            if _is_permanent_token(masa_raw):
                masa = 0
            else:
                try:
                    mv = int(float(masa_raw))
                    if mv not in (0, 1, 2, 3, 4, 5):
                        raise ValueError
                    masa = mv
                except ValueError:
                    err("Masa_Berlaku_Tahun", f"Masa berlaku '{masa_raw}' harus 0 (Selamanya / Always Active) atau antara 1 sampai 5 tahun")
        elif wants_permanent:
            masa = 0
        if not nomor:
            if is_cert_manager:
                rc_part = f"-{resource_code}" if resource_code else ""
                nomor = f"REG-{nid}{rc_part}-{tahun}"
            else:
                err("Nomor_Sertifikat", "Nomor sertifikat wajib diisi sesuai dokumen")
        if not tgl:
            err("Tanggal_Terbit_Atau_Mulai", "Tanggal terbit wajib diisi untuk menghitung masa berlaku")
        if tgl and tahun and tgl.year != tahun:
            err("Tahun", f"Tahun ({tahun}) tidak sama dengan tahun tanggal terbit ({tgl.year})")
    if tgl and tgl_selesai and tgl_selesai < tgl:
        err("Tanggal_Selesai", "Tanggal selesai sebelum tanggal mulai")

    if errs:
        return None, errs, row_meta
    return {
        "row": row["_row"], "nid": nid, "is_non_nid": is_non_nid, "nama": nama, "email": email, "kode_jab": kode_jab, "kategori": kategori,
        "kode_sert": kode_sert, "nomor": nomor, "judul": judul, "tahun": tahun, "tgl": tgl, "tgl_selesai": tgl_selesai,
        "masa": masa, "master": master, "unit": unit, "penyelenggara": penyelenggara, "nama_file_pdf": nama_file_pdf,
        "resource_code": resource_code, "level_skp": level_skp or None, "peran_skp": peran_skp or None,
        "institute_code": institute_code, "subfolder_ftp": subfolder_ftp or None,
        "is_cert_manager": is_cert_manager,
        "restore_non_nid": restore_non_nid,
        "redirected_from_non_nid": redirected_from_non_nid,
        "resolution_note": resolution_note,
    }, [], row_meta


def _ensure_dynamic_master(
    ctx: _Ctx,
    judul: str,
    masa: int,
    resource_code: Optional[str] = None,
    institute_code: Optional[str] = None,
    explicit_kode: Optional[str] = None,
    penyelenggara: Optional[str] = None,
):
    from models import MasterJenisSertifikasi
    if explicit_kode:
        kode = explicit_kode.strip().upper()[:50]
    else:
        slug = re.sub(r"[^A-Za-z0-9]", "", judul.upper())[:24]
        prefix = f"RC-{resource_code}-" if resource_code else ("SKK-TETAP-" if masa == 0 else "SKT-")
        kode = f"{prefix}{slug}"[:50] if slug else (f"RC-{resource_code}" if resource_code else ("SKK-TETAP-00" if masa == 0 else "SKT-GEN-01"))
    existing = ctx.master.get(kode)
    if existing:
        return existing
    if kode == "SKK-TETAP-00":
        nama_m = "Sertifikasi Kompetensi Profesi Tetap (Tanpa Masa Akhir)"
        lembaga = penyelenggara or "BNSP / LSP PLN"
        kat_bidang = "Kompetensi Permanen"
        masa_val = 0
    else:
        nama_m = (judul or f"Sertifikasi {kode}")[:200]
        lembaga = penyelenggara or (
            "DJK Kementerian ESDM" if institute_code == "D002" else (
                "Kemnaker / BNSP" if institute_code == "D001" else ("BNSP / LSP PLN" if masa == 0 else "Auto-Slicer Ingest")
            )
        )
        kat_bidang = (
            "Kompetensi Permanen" if masa == 0 else (
                "Ketenagalistrikan" if institute_code == "D002" else ("K3 & Lingkungan" if institute_code == "D001" else "Umum")
            )
        )
        masa_val = masa if masa in (0, 1, 2, 3, 4, 5) else 3
    new_m = MasterJenisSertifikasi(
        kode_sertifikasi=kode,
        nama_sertifikasi=nama_m,
        masa_berlaku_tahun=masa_val,
        lembaga_penerbit=lembaga[:150],
        kategori_bidang=kat_bidang[:100],
    )
    if ctx.db:
        ctx.db.add(new_m)
        ctx.db.flush()
    ctx.master[kode] = new_m
    return new_m


def _ensure_placeholder_jabatan(db, ctx: _Ctx):
    from models import KodeJabatan
    j = ctx.jabatan.get(PLACEHOLDER_JABATAN)
    if j is None:
        j = KodeJabatan(kode_jabatan=PLACEHOLDER_JABATAN, nama_jabatan="Jabatan Belum Ditentukan (hasil import)",
                        divisi_unit="Belum Ditentukan", level_struktural=None)
        db.add(j)
        db.flush()
        ctx.jabatan[PLACEHOLDER_JABATAN] = j
    return j


def _recompute_renewal_chain(current, ctx: _Ctx) -> None:
    """Menyelaraskan `perpanjangan_ke` seluruh arsip & sertifikat aktif secara kronologis (0, 1, 2, ...)."""
    if current is None or current.id_sertifikasi is None:
        return
    riw_list = ctx.riw_by_sert.get(current.id_sertifikasi, [])
    riw_list.sort(key=lambda r: (r.tgl_terbit_lama or date.min, int(r.tahun_sertifikasi_lama or 0), r.id_riwayat or 0))
    for idx, r in enumerate(riw_list):
        r.perpanjangan_ke = idx
    current.perpanjangan_ke = len(riw_list)


def _enrich_cert_metadata(target, v: Dict[str, Any]) -> None:
    """Mengisi metadata SKP/FTP yang masih kosong tanpa menimpa nilai yang sudah ada."""
    for field in ("resource_code", "level_skp", "peran_skp", "institute_code", "subfolder_ftp"):
        if v.get(field) and not getattr(target, field, None):
            setattr(target, field, v[field])


def _apply_row(db, v: Dict[str, Any], ctx: _Ctx, user: Optional[Dict[str, Any]], dry_run: bool = False) -> Dict[str, Any]:
    """Menerapkan satu baris valid. Mengembalikan {aksi, pesan}."""
    from models import Pegawai, Sertifikasi, Pelatihan, RiwayatSertifikasi
    from services.audit_service import record_audit
    from services.sertifikasi_service import add_years_safely, status_from_days

    created_peg = v["nid"] in ctx.new_nids
    ctx.new_nids.discard(v["nid"])
    peg = ctx.pegawai.get(v["nid"])
    row_yr = int(v["tahun"]) if v.get("tahun") else 0
    if peg is None:
        jab = ctx.jabatan[v["kode_jab"]] if v["kode_jab"] else _ensure_placeholder_jabatan(db, ctx)
        default_unit = DEFAULT_INTERNAL_UNIT_FALLBACK if v.get("is_cert_manager") else "Belum ditentukan"
        peg = Pegawai(nid=v["nid"], nama_lengkap=v["nama"], id_jabatan=jab.id_jabatan, email_korporat=v["email"],
                      unit_kerja=v["unit"] or default_unit, status_aktif=1)
        db.add(peg)
        db.flush()
        ctx.pegawai[v["nid"]] = peg
        ctx.email_owner[v["email"].lower()] = v["nid"]
        ctx.pegawai_max_year[peg.id_pegawai] = row_yr
        created_peg = True
    else:
        if v.get("restore_non_nid") and peg.deleted_at is not None:
            peg.deleted_at = None
            peg.status_aktif = 1
            peg.merged_into_pegawai_id = None
            if not dry_run:
                record_audit(
                    "PULIHKAN_PEGAWAI",
                    "Pegawai",
                    peg.nid,
                    f"{peg.nama_lengkap} dipulihkan melalui Bulk Import Excel",
                    user,
                    db=db,
                )

        if not v.get("redirected_from_non_nid"):
            latest_yr = ctx.pegawai_max_year.get(peg.id_pegawai)
            if peg.id_pegawai in ctx.preexisting_sdm_only_ids and v.get("is_cert_manager") and row_yr < today_wib().year:
                allow_overwrite = False
            else:
                allow_overwrite = (latest_yr is None) or (row_yr >= latest_yr)

            is_placeholder_nama = (not peg.nama_lengkap) or peg.nama_lengkap.startswith("Pegawai ")
            is_placeholder_unit = (not peg.unit_kerja) or (peg.unit_kerja.strip().lower() in ("belum ditentukan", "-", "n/a"))
            is_placeholder_jab = (not peg.jabatan) or (peg.jabatan.kode_jabatan.upper() == PLACEHOLDER_JABATAN)
            is_ellipse_peg = (peg.id_pegawai in ctx.ellipse_pegawai_ids) or bool(peg.direktorat and peg.direktorat.strip())

            if v["nama"] and peg.nama_lengkap != v["nama"] and not v["nama"].startswith("Pegawai "):
                if is_placeholder_nama or allow_overwrite:
                    peg.nama_lengkap = v["nama"]
            is_placeholder_email_cur = (not peg.email_korporat) or is_placeholder_email(peg.email_korporat)
            if v["email"] and (not peg.email_korporat or peg.email_korporat.lower() != v["email"].lower()):
                if (not is_placeholder_email(v["email"])) and (is_placeholder_email_cur or allow_overwrite):
                    if peg.email_korporat:
                        ctx.email_owner.pop(peg.email_korporat.lower(), None)
                    peg.email_korporat = v["email"]
                    ctx.email_owner[v["email"].lower()] = v["nid"]
            if v["kode_jab"] and (not peg.jabatan or peg.jabatan.kode_jabatan.upper() != v["kode_jab"]):
                if is_placeholder_jab or allow_overwrite:
                    peg.id_jabatan = ctx.jabatan[v["kode_jab"]].id_jabatan
            if v["unit"] and peg.unit_kerja != v["unit"]:
                if is_ellipse_peg and v.get("is_cert_manager") and not is_placeholder_unit:
                    pass  # Lindungi unit kerja resmi Master SDM Ellipse agar tidak tertimpa cert-manager Excel
                elif is_placeholder_unit or (allow_overwrite and not (v.get("is_cert_manager") and v["unit"] == DEFAULT_INTERNAL_UNIT_FALLBACK)):
                    peg.unit_kerja = v["unit"]
            if row_yr:
                ctx.pegawai_max_year[peg.id_pegawai] = max(latest_yr or 0, row_yr)

    judul_l = v["judul"].lower()
    dedup_key = (v["nid"], judul_l, v["tahun"], v["kategori"])
    if dedup_key in ctx.batch_keys:
        return {"aksi": "DUPLIKAT", "pesan": "Duplikat dalam berkas [Nama + NID + Judul + Tahun]", "pegawai_baru": created_peg}

    if v["kategori"] == "PELATIHAN":
        if (peg.id_pegawai, judul_l, v["tahun"]) in ctx.pel_keys:
            return {"aksi": "DUPLIKAT", "pesan": "Duplikat [Nama + NID + Judul + Tahun] — data sudah ada", "pegawai_baru": created_peg}
        pdf_path = None
        db.add(Pelatihan(id_pegawai=peg.id_pegawai, judul_pelatihan=v["judul"],
                         penyelenggara=v["penyelenggara"] or "Divisi TDC PT PLN NPS", tahun_pelaksanaan=v["tahun"],
                         tgl_mulai=v["tgl"], tgl_selesai=v["tgl_selesai"] or v["tgl"], file_sertifikat_path=pdf_path, is_non_expired=1))
        ctx.pel_keys.add((peg.id_pegawai, judul_l, v["tahun"]))
        ctx.batch_keys.add(dedup_key)
        return {"aksi": "BARU", "pesan": "Pelatihan baru (non-expired)", "pegawai_baru": created_peg}

    # ---------------- SERTIFIKASI ----------------
    if v.get("master") is None or v["master"].kode_sertifikasi not in ctx.master or getattr(v["master"], "id_jenis_sertifikasi", None) is None:
        v["master"] = _ensure_dynamic_master(
            ctx,
            v["judul"],
            v["masa"] if v.get("masa") is not None else 3,
            resource_code=v.get("resource_code"),
            institute_code=v.get("institute_code"),
            explicit_kode=v.get("kode_sert") or None,
            penyelenggara=v.get("penyelenggara"),
        )
    else:
        v["master"] = ctx.master[v["master"].kode_sertifikasi]
    today = today_wib()
    is_perm_cert = (v["masa"] == 0) or bool(v.get("tgl_selesai") and v["tgl_selesai"].year >= 9999)
    if is_perm_cert:
        tgl_exp = date(9999, 12, 31)
        status_now = "AKTIF"
    elif v.get("is_cert_manager") and v.get("tgl_selesai") and v["tgl_selesai"] > v["tgl"]:
        tgl_exp = v["tgl_selesai"]
        status_now, _ = status_from_days((tgl_exp - today).days)
    else:
        tgl_exp = add_years_safely(v["tgl"], v["masa"])
        status_now, _ = status_from_days((tgl_exp - today).days)
    existing = ctx.sert.get((peg.id_pegawai, judul_l), [])
    same_year = next((s for s in existing if int(s.tahun_sertifikasi) == v["tahun"]), None)
    if same_year is not None or (peg.id_pegawai, judul_l, v["tahun"]) in ctx.riw_keys:
        # Jika baris sama tahun sudah ada tapi belum punya resource_code/level_skp, perkaya metadata tanpa duplikasi
        if same_year is not None:
            _enrich_cert_metadata(same_year, v)
        else:
            existing_riw = ctx.riw_by_key.get((peg.id_pegawai, judul_l, v["tahun"]))
            if existing_riw is not None:
                _enrich_cert_metadata(existing_riw, v)
        return {"aksi": "DUPLIKAT", "pesan": "Duplikat [Nama + NID + Judul + Tahun] — data sudah ada", "pegawai_baru": created_peg}
    current = max(existing, key=lambda s: s.tgl_terbit) if existing else None

    if current is not None and v["tgl"] > current.tgl_terbit:
        # PERPANJANGAN: arsipkan periode aktif lama (beserta pointer PDF & Resource Code-nya), perbarui ke periode baru
        if current.id_sertifikasi is None:
            db.flush()
        riw = RiwayatSertifikasi(
            id_sertifikasi_asal=current.id_sertifikasi, id_pegawai=current.id_pegawai,
            id_jenis_sertifikasi=current.id_jenis_sertifikasi, nomor_sertifikat_lama=current.nomor_sertifikat,
            judul_sertifikasi_lama=current.judul_sertifikasi, tahun_sertifikasi_lama=current.tahun_sertifikasi,
            tgl_terbit_lama=current.tgl_terbit, tgl_expired_lama=current.tgl_expired,
            file_pdf_lama_path=current.file_pdf_path, id_dokumen=current.id_dokumen,
            perpanjangan_ke=int(current.perpanjangan_ke or 0),
            resource_code=current.resource_code, level_skp=current.level_skp,
            peran_skp=current.peran_skp, institute_code=current.institute_code,
            subfolder_ftp=current.subfolder_ftp,
            archived_by_user=(user or {}).get("id_user"))
        db.add(riw)
        db.flush()
        if riw.id_dokumen:
            riw.file_pdf_lama_path = f"/api/riwayat/{riw.id_riwayat}/download-pdf"
        old_tahun_int = int(current.tahun_sertifikasi)
        ctx.riw_keys.add((current.id_pegawai, judul_l, old_tahun_int))
        ctx.riw_by_key[(current.id_pegawai, judul_l, old_tahun_int)] = riw
        ctx.riw_by_sert.setdefault(current.id_sertifikasi, []).append(riw)
        old_nomor = current.nomor_sertifikat
        current.nomor_sertifikat = v["nomor"]
        current.id_jenis_sertifikasi = v["master"].id_jenis_sertifikasi
        current.tahun_sertifikasi = v["tahun"]
        current.tgl_terbit = v["tgl"]
        current.tgl_expired = tgl_exp
        current.status_masa_berlaku = status_now
        current.id_dokumen = None
        current.file_pdf_path = None
        if v.get("resource_code"):
            current.resource_code = v["resource_code"]
        if v.get("level_skp"):
            current.level_skp = v["level_skp"]
        if v.get("peran_skp"):
            current.peran_skp = v["peran_skp"]
        if v.get("institute_code"):
            current.institute_code = v["institute_code"]
        if v.get("subfolder_ftp"):
            current.subfolder_ftp = v["subfolder_ftp"]
        _recompute_renewal_chain(current, ctx)
        ctx.batch_keys.add(dedup_key)
        return {"aksi": "PERPANJANGAN", "pesan": f"Perpanjangan ke-{current.perpanjangan_ke} ({old_nomor} → {v['nomor']}); periode lama diarsipkan",
                "pegawai_baru": created_peg}

    if current is not None and v["tgl"] < current.tgl_terbit:
        # Data periode LAMA: simpan sebagai arsip riwayat dari sertifikat aktif (bebas urutan tahun impor)
        if current.id_sertifikasi is None:
            db.flush()
        riw = RiwayatSertifikasi(
            id_sertifikasi_asal=current.id_sertifikasi, id_pegawai=peg.id_pegawai,
            id_jenis_sertifikasi=v["master"].id_jenis_sertifikasi, nomor_sertifikat_lama=v["nomor"],
            judul_sertifikasi_lama=v["judul"], tahun_sertifikasi_lama=v["tahun"], tgl_terbit_lama=v["tgl"],
            tgl_expired_lama=tgl_exp, file_pdf_lama_path=None, id_dokumen=None, perpanjangan_ke=0,
            resource_code=v.get("resource_code"), level_skp=v.get("level_skp"),
            peran_skp=v.get("peran_skp"), institute_code=v.get("institute_code"),
            subfolder_ftp=v.get("subfolder_ftp"),
            archived_by_user=(user or {}).get("id_user"))
        db.add(riw)
        ctx.riw_keys.add((peg.id_pegawai, judul_l, v["tahun"]))
        ctx.riw_by_key[(peg.id_pegawai, judul_l, v["tahun"])] = riw
        ctx.riw_by_sert.setdefault(current.id_sertifikasi, []).append(riw)
        _recompute_renewal_chain(current, ctx)
        ctx.batch_keys.add(dedup_key)
        return {"aksi": "ARSIP", "pesan": "Periode lebih lama dari data aktif — disimpan sebagai arsip riwayat (urutan perpanjangan disinkronkan)",
                "pegawai_baru": created_peg}

    pdf_path = None
    s = Sertifikasi(id_pegawai=peg.id_pegawai, id_jenis_sertifikasi=v["master"].id_jenis_sertifikasi,
                    nomor_sertifikat=v["nomor"], judul_sertifikasi=v["judul"], tahun_sertifikasi=v["tahun"],
                    tgl_terbit=v["tgl"], tgl_expired=tgl_exp, status_masa_berlaku=status_now, file_pdf_path=pdf_path,
                    perpanjangan_ke=0, resource_code=v.get("resource_code"), level_skp=v.get("level_skp"),
                    peran_skp=v.get("peran_skp"), institute_code=v.get("institute_code"),
                    subfolder_ftp=v.get("subfolder_ftp"))
    db.add(s)
    ctx.sert.setdefault((peg.id_pegawai, judul_l), []).append(s)
    ctx.batch_keys.add(dedup_key)
    pesan_baru = (
        "Sertifikasi baru (Selamanya — Berlaku s/d: -, Status: Always Active)"
        if is_perm_cert
        else f"Sertifikasi baru ({v['masa']} tahun, berlaku s/d {tgl_exp.isoformat()})"
    )
    return {"aksi": "BARU", "pesan": pesan_baru, "pegawai_baru": created_peg}


def run_external_import(
    content: bytes,
    filename: str,
    user: Optional[Dict[str, Any]] = None,
    dry_run: bool = False,
    rows: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """
    Bulk Import khusus Sertifikat Eksternal (Non-NID / Mitra / Umum):
    - TIDAK mewajibkan NID, Unit Kerja, atau Kode Jabatan.
    - Parameter utama: Nama_Peserta, Instansi (opsional, default 'Umum / Eksternal'), Judul_Pelatihan,
      Nomor_Sertifikat (opsional, otomatis digenerate bila kosong), Tanggal_Terbit / Tahun,
      Tanggal_Expired / Masa_Berlaku_Tahun, Email, No_Telepon, Predikat.
    """
    from config.database import SessionLocal, init_database
    from models.sertifikat_eksternal import SertifikatEksternal
    from services.audit_service import record_audit
    from services.sertifikasi_service import add_years_safely

    if rows is None:
        rows = read_rows(content, filename, mode="external")
    init_database()
    db = SessionLocal()
    details: List[Dict[str, Any]] = []
    errors: List[Dict[str, Any]] = []
    counts = {"BARU": 0, "DUPLIKAT": 0, "PERPANJANGAN": 0, "ARSIP": 0}
    today = today_wib()

    try:
        existing_all = db.query(SertifikatEksternal).filter(SertifikatEksternal.is_revoked.is_(False)).all()
        by_nomor: Dict[str, SertifikatEksternal] = {
            (e.nomor_sertifikat or "").strip().upper(): e for e in existing_all if (e.nomor_sertifikat or "").strip()
        }
        by_holder_title: Dict[Tuple[str, str], List[SertifikatEksternal]] = {}
        for e in existing_all:
            key = ((e.nama_peserta or "").strip().lower(), (e.judul_pelatihan or "").strip().lower())
            by_holder_title.setdefault(key, []).append(e)

        batch_keys = set()
        validated: List[Dict[str, Any]] = []

        for row in rows:
            errs: List[Dict[str, str]] = []

            def err(kolom: str, pesan: str) -> None:
                errs.append({"kolom": kolom, "pesan": pesan})

            nama = re.sub(r"\s+", " ", _cell_str(row.get("Nama_Pegawai")))
            nid = _cell_str(row.get("NID")).upper()
            if nid in ("-", "NONE", "NULL", "N/A"):
                nid = ""
            instansi = re.sub(r"\s+", " ", _cell_str(row.get("Instansi")) or _cell_str(row.get("Unit_Kerja")))
            if not instansi or instansi.upper() in ("-", "NONE", "NULL", "N/A"):
                instansi = "Umum / Eksternal"
            email = _cell_str(row.get("Email_Korporat")).lower()
            if email in ("-", "none", "null", "n/a"):
                email = ""
            no_telepon = _cell_str(row.get("No_Telepon"))
            if no_telepon.upper() in ("-", "NONE", "NULL", "N/A"):
                no_telepon = ""
            nomor = _cell_str(row.get("Nomor_Sertifikat"))
            if nomor.upper() in ("-", "NONE", "NULL", "N/A", "ISTER", "NO", "NO.", "NOMOR"):
                nomor = ""
            judul = re.sub(r"\s+", " ", _cell_str(row.get("Judul_Sertifikasi_Atau_Pelatihan")))
            file_asal = _cell_str(row.get("File_Asal"))
            nama_file_pdf = _cell_str(row.get("Nama_File_PDF"))
            penyelenggara = sanitize_penyelenggara(row.get("Penyelenggara")) or "PT PLN Nusantara Power Services"
            tgl_pelaksanaan = _cell_str(row.get("Tanggal_Pelaksanaan"))
            predikat = _cell_str(row.get("Predikat")) or "Lulus Kompeten"
            kota_terbit = _cell_str(row.get("Kota_Terbit")) or "Surabaya"

            if not nama or nama == "-":
                err("Nama_Peserta", "Nama peserta eksternal wajib diisi")
            else:
                ext_nama_clean, ext_nama_err = validate_person_name(
                    nama,
                    nid=nid or None,
                    allow_hr_disambiguator=False,
                    strict_digits=True,
                )
                if ext_nama_err:
                    err("Nama_Peserta", ext_nama_err)
                elif ext_nama_clean:
                    nama = ext_nama_clean
            if not judul or judul == "-":
                err("Judul_Pelatihan", "Judul sertifikat / pelatihan wajib diisi")
            else:
                judul, ext_title_err = sanitize_cert_title(
                    judul,
                    file_asal=file_asal,
                    nama_file_pdf=nama_file_pdf,
                    nama_pegawai=nama,
                )
                if ext_title_err:
                    err("Judul_Pelatihan", ext_title_err)
            if email and not EMAIL_RE.match(email):
                err("Email", f"Format email '{email}' tidak valid")

            tgl, tgl_err = _parse_date_cell(row.get("Tanggal_Terbit_Atau_Mulai"))
            if tgl_err:
                err("Tanggal_Terbit", tgl_err)
            tgl_selesai, tgl_s_err = _parse_date_cell(row.get("Tanggal_Selesai"))
            if tgl_s_err:
                err("Tanggal_Expired", tgl_s_err)

            tahun_raw = _cell_str(row.get("Tahun"))
            tahun: Optional[int] = None
            if tahun_raw and tahun_raw not in ("-", "NONE"):
                try:
                    tahun = int(float(tahun_raw))
                except ValueError:
                    err("Tahun", f"Tahun '{tahun_raw}' bukan angka")
            elif tgl:
                tahun = tgl.year
            else:
                tahun = today.year

            if tgl is None and tahun:
                tgl = date(min(max(tahun, MIN_IMPORT_YEAR), today.year), 1, 1)

            masa_raw = _cell_str(row.get("Masa_Berlaku_Tahun"))
            masa = 0
            if masa_raw and not _is_permanent_token(masa_raw):
                try:
                    mv = int(float(masa_raw))
                    if mv in (0, 1, 2, 3, 4, 5):
                        masa = mv
                    else:
                        err("Masa_Berlaku_Tahun", f"Masa berlaku '{masa_raw}' harus 0 (Selamanya) atau 1–5 tahun")
                except ValueError:
                    err("Masa_Berlaku_Tahun", f"Masa berlaku '{masa_raw}' tidak valid")
            elif tgl and tgl_selesai and tgl_selesai > tgl:
                diff_years = round((tgl_selesai - tgl).days / 365.25)
                masa = min(5, max(1, diff_years))

            if errs:
                for e in errs:
                    errors.append({"baris": row["_row"], "nid": nid or "-", "instansi": instansi, "judul": judul, **e})
                details.append({
                    "baris": row["_row"], "nid": nid or "-", "instansi": instansi, "nama": nama,
                    "judul": judul, "tahun": tahun, "kategori": "EKSTERNAL", "aksi": "ERROR",
                    "pesan": "; ".join(e["pesan"] for e in errs),
                })
            else:
                validated.append({
                    "row": row["_row"],
                    "nid": nid,
                    "nama": nama,
                    "instansi": instansi,
                    "email": email,
                    "no_telepon": no_telepon,
                    "nomor": nomor,
                    "explicit_nomor": bool(nomor),
                    "judul": judul,
                    "tahun": tahun or today.year,
                    "tgl": tgl or today,
                    "tgl_selesai": tgl_selesai,
                    "tgl_pelaksanaan": tgl_pelaksanaan,
                    "masa": masa,
                    "predikat": predikat,
                    "kota_terbit": kota_terbit,
                    "penyelenggara": penyelenggara,
                    "nama_file_pdf": nama_file_pdf,
                })

        # Urutkan baris valid secara kronologis agar hasil akhir bebas urutan input (tetap dilaporkan sesuai nomor baris asal)
        validated.sort(key=lambda item: (item["tgl"] or date.min, item["tahun"] or 0, item["row"]))

        for v in validated:
            nama_l = v["nama"].lower()
            judul_l = v["judul"].lower()
            dedup_key = (nama_l, judul_l, v["tahun"])
            nomor_val = v["nomor"]
            if not nomor_val:
                slug_n = re.sub(r"[^A-Z0-9]", "", v["nama"].upper())[:6] or "EXT"
                slug_j = re.sub(r"[^A-Z0-9]", "", v["judul"].upper())[:4] or "SRT"
                base_no = f"EXT/{v['tahun']}/{slug_n}-{slug_j}-{v['row']:03d}"
                nomor_val = base_no
                seq = 2
                while nomor_val.upper() in by_nomor:
                    nomor_val = f"{base_no}-{seq}"
                    seq += 1

            if dedup_key in batch_keys or (v["explicit_nomor"] and nomor_val.upper() in by_nomor):
                counts["DUPLIKAT"] += 1
                details.append({
                    "baris": v["row"], "nid": v["nid"] or "-", "instansi": v["instansi"],
                    "nama": v["nama"], "nomor_sertifikat": nomor_val, "judul": v["judul"],
                    "tahun": v["tahun"], "kategori": "EKSTERNAL", "aksi": "DUPLIKAT",
                    "pesan": f"Duplikat sertifikat eksternal [{v['nama']} · {v['judul']} · {v['tahun']}]",
                })
                continue

            existing_list = by_holder_title.get((nama_l, judul_l), [])
            same_year = next((e for e in existing_list if e.tgl_terbit and e.tgl_terbit.year == v["tahun"]), None)
            if same_year is not None:
                counts["DUPLIKAT"] += 1
                details.append({
                    "baris": v["row"], "nid": v["nid"] or "-", "instansi": v["instansi"],
                    "nama": v["nama"], "nomor_sertifikat": same_year.nomor_sertifikat, "judul": v["judul"],
                    "tahun": v["tahun"], "kategori": "EKSTERNAL", "aksi": "DUPLIKAT",
                    "pesan": f"Duplikat [Nama + Judul + Tahun] ({ v['instansi'] }) — data sudah ada",
                })
                continue

            if v["masa"] == 0 and not v["tgl_selesai"]:
                tgl_exp = None
                status_mb = "ALWAYS_ACTIVE"
            else:
                tgl_exp = v["tgl_selesai"] if (v["tgl_selesai"] and v["tgl_selesai"] > v["tgl"]) else add_years_safely(v["tgl"], max(1, v["masa"]))
                status_mb = "EXPIRED" if tgl_exp < today else "AKTIF"

            latest_existing = max(existing_list, key=lambda x: x.tgl_terbit or date.min) if existing_list else None
            if latest_existing is not None and latest_existing.tgl_terbit:
                if v["tgl"] > latest_existing.tgl_terbit:
                    old_no = latest_existing.nomor_sertifikat
                    latest_existing.nomor_sertifikat = nomor_val
                    latest_existing.instansi = v["instansi"]
                    latest_existing.tgl_terbit = v["tgl"]
                    latest_existing.masa_berlaku_tahun = v["masa"]
                    latest_existing.tgl_expired = tgl_exp
                    latest_existing.status_masa_berlaku = status_mb
                    if v["email"]:
                        latest_existing.email = v["email"]
                    if v["no_telepon"]:
                        latest_existing.no_telepon = v["no_telepon"]
                    by_nomor[nomor_val.upper()] = latest_existing
                    batch_keys.add(dedup_key)
                    counts["PERPANJANGAN"] += 1
                    details.append({
                        "baris": v["row"], "nid": v["nid"] or "-", "instansi": v["instansi"],
                        "nama": v["nama"], "nomor_sertifikat": nomor_val, "judul": v["judul"],
                        "tahun": v["tahun"], "kategori": "EKSTERNAL", "aksi": "PERPANJANGAN",
                        "pesan": f"Perpanjangan sertifikat eksternal ({old_no} -> {nomor_val}) · Instansi: {v['instansi']}",
                    })
                    continue
                if v["tgl"] < latest_existing.tgl_terbit:
                    batch_keys.add(dedup_key)
                    counts["DUPLIKAT"] += 1
                    details.append({
                        "baris": v["row"], "nid": v["nid"] or "-", "instansi": v["instansi"],
                        "nama": v["nama"], "nomor_sertifikat": latest_existing.nomor_sertifikat, "judul": v["judul"],
                        "tahun": v["tahun"], "kategori": "EKSTERNAL", "aksi": "DUPLIKAT",
                        "pesan": (
                            f"Periode lebih lama ({v['tahun']}) dari sertifikat eksternal aktif "
                            f"({latest_existing.tgl_terbit.year}); data terbaru tetap dipertahankan"
                        ),
                    })
                    continue

            qr_tok = secrets.token_urlsafe(24)
            pdf_path = None
            new_ext = SertifikatEksternal(
                nomor_sertifikat=nomor_val,
                nama_peserta=v["nama"],
                nid=v["nid"] or None,
                instansi=v["instansi"],
                email=v["email"] or None,
                no_telepon=v["no_telepon"] or None,
                judul_pelatihan=v["judul"],
                penyelenggara=v["penyelenggara"],
                tgl_pelaksanaan=v["tgl_pelaksanaan"] or None,
                tgl_terbit=v["tgl"],
                kota_terbit=v["kota_terbit"],
                masa_berlaku_tahun=v["masa"],
                tgl_expired=tgl_exp,
                status_masa_berlaku=status_mb,
                predikat=v["predikat"],
                qr_token=qr_tok,
                file_pdf_path=pdf_path,
                created_by=(user or {}).get("id_user"),
            )
            db.add(new_ext)
            by_nomor[nomor_val.upper()] = new_ext
            by_holder_title.setdefault((nama_l, judul_l), []).append(new_ext)
            batch_keys.add(dedup_key)
            counts["BARU"] += 1
            masa_desc = "Selamanya (Always Active)" if status_mb == "ALWAYS_ACTIVE" else f"{v['masa']} thn (s/d {tgl_exp.isoformat() if tgl_exp else '-'})"
            details.append({
                "baris": v["row"], "nid": v["nid"] or "-", "instansi": v["instansi"],
                "nama": v["nama"], "nomor_sertifikat": nomor_val, "judul": v["judul"],
                "tahun": v["tahun"], "kategori": "EKSTERNAL", "aksi": "BARU",
                "pesan": f"Sertifikat Eksternal baru · Instansi: {v['instansi']} · {masa_desc}",
            })

        details.sort(key=lambda d: d["baris"])
        if dry_run:
            db.rollback()
        else:
            db.flush()
            record_audit(
                "IMPORT_EXCEL_EXTERNAL",
                "Bulk Import Eksternal",
                filename,
                f"[EKSTERNAL] {filename}: {counts['BARU']} baru, {counts['PERPANJANGAN']} perpanjangan, "
                f"{counts['DUPLIKAT']} duplikat di-skip, {len({e['baris'] for e in errors})} baris error",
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
        raise _db_error(exc, "BulkImportExternalView")
    finally:
        db.close()

    skipped = [
        {"baris": d["baris"], "row": d["baris"], "nid": d.get("nid") or "-", "instansi": d.get("instansi") or "-",
         "nama": d["nama"], "judul": d["judul"], "tahun": d["tahun"], "reason": d["pesan"]}
        for d in details if d["aksi"] == "DUPLIKAT"
    ]
    error_rows = sorted({e["baris"] for e in errors})
    return {
        "status": "success",
        "import_mode": "external",
        "dry_run": dry_run,
        "file_name": filename,
        "total_rows_read": len(rows),
        "inserted_count": counts["BARU"],
        "renewed_count": counts["PERPANJANGAN"],
        "archived_count": counts["ARSIP"],
        "skipped_duplicates_count": counts["DUPLIKAT"],
        "skipped_details": skipped,
        "error_count": len(error_rows),
        "errors": errors,
        "pegawai_baru_count": 0,
        "rows": details,
        "message": ("PRATINJAU EKSTERNAL (belum disimpan): " if dry_run else "IMPORT EKSTERNAL: ") +
                   f"{counts['BARU']} sertifikat eksternal baru, {counts['PERPANJANGAN']} perpanjangan, "
                   f"{counts['DUPLIKAT']} duplikat di-skip, {len(error_rows)} baris error.",
    }


# Entrypoint utama impor Excel/CSV (mendeteksi template internal, eksternal, atau ERP)
def run_import(
    content: bytes,
    filename: str,
    user: Optional[Dict[str, Any]] = None,
    dry_run: bool = False,
    mode: str = "auto",
    row_overrides: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    from config.database import SessionLocal, init_database
    from services.audit_service import record_audit

    mode_norm = (mode or "auto").strip().lower()
    if mode_norm in ("external", "eksternal"):
        return run_external_import(content, filename, user=user, dry_run=dry_run)

    rows = read_rows(content, filename, mode=mode_norm)
    if rows and rows[0].get("_is_external"):
        return run_external_import(content, filename, user=user, dry_run=dry_run, rows=rows)
    init_database()
    db = SessionLocal()
    details: List[Dict[str, Any]] = []
    errors: List[Dict[str, Any]] = []
    counts = {"BARU": 0, "DUPLIKAT": 0, "PERPANJANGAN": 0, "ARSIP": 0}
    pegawai_baru = 0
    try:
        ctx = _Ctx(db, rows, row_overrides=row_overrides)
        validated: List[Tuple[Dict[str, Any], Dict[str, Any]]] = []
        for row in rows:
            v, errs, row_meta = _validate(row, ctx)
            if errs:
                for e in errs:
                    err_item = {"baris": row["_row"], "nid": _cell_str(row.get("NID")).upper(),
                                "judul": _cell_str(row.get("Judul_Sertifikasi_Atau_Pelatihan")), **e}
                    if row_meta.get("needs_resolution"):
                        err_item["needs_resolution"] = row_meta["needs_resolution"]
                    errors.append(err_item)
                det_item = {"baris": row["_row"], "nid": _cell_str(row.get("NID")).upper(),
                            "nama": _cell_str(row.get("Nama_Pegawai")),
                            "judul": _cell_str(row.get("Judul_Sertifikasi_Atau_Pelatihan")),
                            "tahun": _cell_str(row.get("Tahun")), "aksi": "ERROR",
                            "pesan": "; ".join(e["pesan"] for e in errs)}
                if row_meta.get("needs_resolution"):
                    det_item["needs_resolution"] = row_meta["needs_resolution"]
                    det_item["candidates"] = row_meta.get("candidates", [])
                details.append(det_item)
            else:
                validated.append((row, v))

        # Urutkan baris valid secara kronologis agar hasil akhir bebas urutan (pratinjau/hasil tetap urut nomor baris Excel)
        validated.sort(key=lambda item: (item[1]["tgl"] or date.min, item[1]["tahun"] or 0, item[1]["row"]))

        def apply_all(safe: bool):
            nonlocal pegawai_baru, ctx
            out = []
            if not safe:
                _precreate_pegawai(db, validated, ctx)
            for row, v in validated:
                if safe:
                    sp = db.begin_nested()
                    try:
                        res = _apply_row(db, v, ctx, user, dry_run=dry_run)
                        db.flush()
                        sp.commit()
                    except Exception as exc:
                        sp.rollback()
                        prev_batch = set(ctx.batch_keys)
                        ctx = _Ctx(db, rows, row_overrides=row_overrides)
                        ctx.batch_keys = prev_batch
                        res = {"aksi": "ERROR", "pesan": f"Gagal disimpan: {type(exc).__name__}", "pegawai_baru": False}
                        errors.append({"baris": v["row"], "nid": v["nid"], "judul": v["judul"], "kolom": "-",
                                       "pesan": res["pesan"]})
                else:
                    res = _apply_row(db, v, ctx, user, dry_run=dry_run)
                out.append((v, res))
            if not safe:
                db.flush()
            return out

        try:
            applied = apply_all(safe=False)          # jalur cepat
        except Exception:
            db.rollback()                            # jalur aman: muat ulang peta & SAVEPOINT per baris
            ctx = _Ctx(db, rows, row_overrides=row_overrides)
            applied = apply_all(safe=True)

        for v, res in applied:
            if res["aksi"] in counts:
                counts[res["aksi"]] += 1
            if res.get("pegawai_baru"):
                pegawai_baru += 1
            msg = res["pesan"]
            if v.get("resolution_note"):
                note_txt = v["resolution_note"]
                if dry_run and v.get("restore_non_nid"):
                    note_txt = f"{note_txt} (akan dipulihkan saat disimpan)"
                msg = f"{msg} — {note_txt}"
            details.append({
                "baris": v["row"], "nid": v["nid"], "nid_display": format_nid_display(v["nid"]),
                "is_non_nid": bool(v.get("is_non_nid")), "nama": v["nama"], "judul": v["judul"],
                "tahun": v["tahun"], "kategori": v["kategori"], "resource_code": v.get("resource_code"),
                "level_skp": v.get("level_skp"), "aksi": res["aksi"], "pesan": msg,
            })
        details.sort(key=lambda d: d["baris"])
        if dry_run:
            db.rollback()
        else:
            record_audit("IMPORT_EXCEL", "Bulk Import", filename,
                         f"{filename}: {counts['BARU']} baru, {counts['PERPANJANGAN']} perpanjangan, {counts['ARSIP']} arsip, "
                         f"{counts['DUPLIKAT']} duplikat di-skip, {len({e['baris'] for e in errors})} baris error",
                         user, db=db)
            db.commit()
    except HTTPException:
        db.rollback()
        raise
    except Exception as exc:
        db.rollback()
        from services.sertifikasi_service import _db_error
        raise _db_error(exc, "BulkImportView")
    finally:
        db.close()

    skipped = [{"baris": d["baris"], "row": d["baris"], "nid": d["nid"], "nama": d["nama"], "judul": d["judul"],
                "tahun": d["tahun"], "reason": d["pesan"]} for d in details if d["aksi"] == "DUPLIKAT"]
    error_rows = sorted({e["baris"] for e in errors})
    return {
        "status": "success",
        "import_mode": "internal",
        "dry_run": dry_run,
        "file_name": filename,
        "total_rows_read": len(rows),
        "inserted_count": counts["BARU"],
        "renewed_count": counts["PERPANJANGAN"],
        "archived_count": counts["ARSIP"],
        "skipped_duplicates_count": counts["DUPLIKAT"],
        "skipped_details": skipped,
        "error_count": len(error_rows),
        "errors": errors,
        "pegawai_baru_count": pegawai_baru,
        "rows": details,
        "message": ("PRATINJAU (belum disimpan): " if dry_run else "") +
                   f"{counts['BARU']} baru, {counts['PERPANJANGAN']} perpanjangan, {counts['ARSIP']} arsip, "
                   f"{counts['DUPLIKAT']} duplikat di-skip, {len(error_rows)} baris error.",
    }
