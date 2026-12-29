# ============================================================================
# KATEGORI        : BACKEND SERVICE - BULK IMPORT & TEMPLATE DATA PEGAWAI
# FUNGSI          : Generator template Excel baku berbasis pegawai.xls,
#                   pembaca multi-format (.xls BIFF8 / .xlsx / .csv), upsert
#                   duplikat in-place (menjaga FK sertifikat & pelatihan),
#                   serta auto-merge aman 1-to-1 untuk pegawai Tanpa NID.
# CARI            : [CARI: bulk import pegawai, template pegawai, pegawai.xls, timpa duplikat, non-nid merge]
# TITIK UBAH UTAMA: generate_pegawai_import_template, read_pegawai_import_rows, run_pegawai_bulk_import
# ============================================================================

"""
Service Bulk Import Data Pegawai (Master SDM) berbasis template `pegawai.xls`.

Aturan Bisnis:
1. Mendukung langsung file `.xls` (BIFF8 OLE2, mis. `pegawai.xls`), `.xlsx`, `.xlsm`, dan `.csv`
   hingga 10 MB / 25.000 baris tanpa menulis file sementara ke disk.
2. Template baku memuat 16 kolom dasar `pegawai.xls` (kolom duplikat kedua `JABATAN` diperjelas
   menjadi `KODE JABATAN`) ditambah kolom opsional `EMAIL` di kolom ke-17.
3. Anti-duplikat / Timpa In-Place: jika `NID` sudah ada di database, data pegawai diperbarui
   in-place (bukan hapus+buat ulang) sehingga seluruh foreign key `Sertifikasi`, `Pelatihan`,
   `RiwayatSertifikasi`, dan `User` tetap utuh dan otomatis mengikuti data pegawai terbaru.
4. Email korporat eksisting DIPERTAHANKAN jika file import tidak menyediakan kolom/nilai `EMAIL`
   (seperti `pegawai.xls`). Pegawai baru tanpa email mendapat placeholder unik
   `nid.<nid>@no-email.invalid` (otomatis tampil `-` dan dilewati pengingat SMTP).
5. Opsional `merge_non_nid=True`: menggabungkan otomatis pegawai `NON-NID-*` (tanpa akun login
   aktif) ke pegawai ber-NID resmi bila namanya cocok 100% unik (1-to-1 homonym guard).
"""

from __future__ import annotations

import csv
import hashlib
import io
import re
from collections import Counter
from datetime import date, datetime
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from sqlalchemy import func
from sqlalchemy.orm import joinedload

from config.database import SessionLocal, init_database
from config.timeutil import now_utc_naive, today_wib
from services.audit_service import record_audit
from services.export_security import (
    make_write_only_cell,
    sanitize_spreadsheet_row,
)
from services.nid_utils import (
    SYNTHETIC_EMAIL_DOMAIN,
    is_invalid_pegawai_nid,
    is_missing_nid_token,
    is_placeholder_email,
    is_synthetic_nid,
    normalize_person_name,
    validate_person_name,
)
from services.upload_security import (
    raise_http_for_upload_error,
    validate_spreadsheet_bytes,
)
from services.xls_biff_reader import read_xls_sheets_bytes

MAX_PEGAWAI_IMPORT_BYTES = 10 * 1024 * 1024  # 10 MB
MAX_PEGAWAI_IMPORT_ROWS = 25_000
MAX_PREVIEW_ROWS_RETURNED = 1_000
BATCH_FLUSH_SIZE = 500

PLACEHOLDER_JABATAN_KODE = "BELUM-DITENTUKAN"
DEFAULT_UNIT_FALLBACK = "Belum Ditentukan"

PEGAWAI_TEMPLATE_HEADERS: Tuple[str, ...] = (
    "NID",
    "NAMA",
    "DIREKTORAT",
    "UNIT",
    "SUBDIREKTORAT",
    "JABATAN",
    "TANGGAL LAHIR",
    "JENIS KELAMIN",
    "JENJANG PENDIDIKAN",
    "JURUSAN",
    "STATUS KARYAWAN",
    "KODE JABATAN",
    "AKHIR KONTRAK",
    "LOKASI UNIT",
    "BIDANG",
    "ALAMAT",
    "EMAIL",
)

PEGAWAI_HEADER_ALIASES: Dict[str, str] = {
    "nid": "nid",
    "nip": "nid",
    "nomorinduk": "nid",
    "nomorindukpegawai": "nid",
    "employeeid": "nid",
    "empid": "nid",
    "nama": "nama",
    "namalengkap": "nama",
    "namapegawai": "nama",
    "employeename": "nama",
    "fullname": "nama",
    "direktorat": "direktorat",
    "direktoratket": "direktorat",
    "unit": "unit",
    "unitkerja": "unit",
    "cabang": "unit",
    "unitket": "unitket",
    "lokasiunit": "lokasi_unit",
    "lokasi": "lokasi_unit",
    "subdirektorat": "subdit",
    "subdit": "subdit",
    "subditket": "subdit",
    "jabatan": "jabatan",
    "namajabatan": "jabatan",
    "posisi": "jabatan",
    "position": "jabatan",
    "positiondesc": "jabatan",
    "kodejabatan": "kode_jabatan",
    "kodeposisi": "kode_jabatan",
    "kdjabatan": "kode_jabatan",
    "poscode": "kode_jabatan",
    "bidang": "fungsi",
    "fungsi": "fungsi",
    "fungsiket": "fungsi",
    "jenjang": "jenjang",
    "jenjangpendidikan": "jenjang",
    "grade": "jenjang",
    "level": "jenjang",
    "statuskaryawan": "status",
    "status": "status",
    "statusaktif": "status",
    "statuspegawai": "status",
    "email": "email",
    "emailkorporat": "email",
    "corporateemail": "email",
    "tglmutasi": "tgl_mutasi",
    "tanggalmutasi": "tgl_mutasi",
    "effectivedate": "tgl_mutasi",
}

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_FORBIDDEN_NID_CHARS_RE = re.compile(r"[;<>\"'\\\r\n\t\x00-\x1f]")
_INACTIVE_STATUS_TOKENS = {
    "0",
    "NONAKTIF",
    "NON-AKTIF",
    "PENSIUN",
    "BERHENTI",
    "RESIGN",
    "INACTIVE",
    "MUNDUR",
    "PHK",
    "TERMINATED",
}


def _norm_h(h: Any) -> str:
    return re.sub(r"[^a-z0-9]", "", str(h or "").strip().lower())


def _cell(v: Any) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return str(v).strip()


def _clean_text(v: Any) -> str:
    return re.sub(r"\s+", " ", _cell(v)).strip()


def _parse_date_opt(v: Any) -> Optional[date]:
    if v is None:
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    s = _cell(v)
    if not s or s.upper() in ("-", "NONE", "NULL"):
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


def _validate_nid(raw_nid: str) -> Optional[str]:
    """Mengembalikan pesan error bila NID tidak valid, atau None bila valid."""
    if not raw_nid or is_missing_nid_token(raw_nid):
        return "NID kosong atau tidak diisi."
    if is_synthetic_nid(raw_nid):
        return f"NID sintetis '{raw_nid}' tidak boleh di-import sebagai NID resmi."
    if len(raw_nid) > 30:
        return f"Panjang NID melebihi 30 karakter ('{raw_nid[:30]}...')."
    if _FORBIDDEN_NID_CHARS_RE.search(raw_nid):
        return f"Format NID tidak valid karena mengandung karakter terlarang ('{raw_nid}')."
    return is_invalid_pegawai_nid(raw_nid)


def _make_unique_placeholder_email(nid: str, email_owners: Dict[str, str]) -> str:
    safe = re.sub(r"[^a-z0-9]+", "", nid.lower()) or "emp"
    cand = f"nid.{safe}@{SYNTHETIC_EMAIL_DOMAIN}"[:150]
    owner = email_owners.get(cand)
    if owner is None or owner == nid:
        return cand
    digest = hashlib.sha256(nid.encode("utf-8")).hexdigest()[:8]
    cand2 = f"nid.{safe[:100]}.{digest}@{SYNTHETIC_EMAIL_DOMAIN}"[:150]
    counter = 1
    while email_owners.get(cand2) not in (None, nid):
        counter += 1
        cand2 = f"nid.{safe[:90]}.{digest}{counter}@{SYNTHETIC_EMAIL_DOMAIN}"[:150]
    return cand2


def generate_pegawai_import_template() -> bytes:
    """
    Menghasilkan Template Excel Baku (.xlsx) Bulk Import Data Pegawai berbasis
    struktur `pegawai.xls` (16 kolom + kolom opsional `EMAIL`) via `write_only=True`.
    """
    wb = Workbook(write_only=True)
    header_fill = PatternFill(start_color="035B71", end_color="035B71", fill_type="solid")
    header_font = Font(name="Segoe UI", size=11, bold=True, color="FFFFFF")
    center_align = Alignment(horizontal="center", vertical="center")

    ws = wb.create_sheet(title="Data_Pegawai")
    col_widths = [16, 28, 26, 30, 28, 34, 15, 14, 20, 20, 18, 18, 15, 24, 22, 36, 34]
    for idx, width in enumerate(col_widths, start=1):
        ws.column_dimensions[get_column_letter(idx)].width = width
    ws.row_dimensions[1].height = 26

    ws.append([
        make_write_only_cell(ws, h, font=header_font, fill=header_fill, alignment=center_align)
        for h in PEGAWAI_TEMPLATE_HEADERS
    ])

    samples = [
        [
            "9510004D",
            "Budi Santoso",
            "PEMASARAN DAN OPERASI",
            "PT PLN NPS PLTU PAITON",
            "O&M (PEMELIHARAAN) PEMBANGKITAN",
            "TEKNISI PEMELIHARAAN TURBIN (N)",
            "1995-04-12",
            "MALE",
            "D3",
            "Teknik Mesin",
            "ORGANIK",
            "JBT-KIT-01",
            "",
            "PAITON",
            "PEMELIHARAAN",
            "Jl. Raya Surabaya-Situbondo Km 141",
            "budi.santoso@plnnusantarapower.co.id",
        ],
        [
            "9612008K",
            "Siti Rahmawati",
            "SDM DAN KEUANGAN",
            "KANTOR PUSAT",
            "HUMAN CAPITAL SERVICES",
            "OFFICER PENGEMBANGAN KOMPETENSI (N)",
            "1996-08-21",
            "FEMALE",
            "S1",
            "Psikologi",
            "ORGANIK",
            "",
            "",
            "SURABAYA",
            "HUMAN CAPITAL",
            "Jl. Ketintang Baru No. 11, Surabaya",
            "",
        ],
    ]
    for row in samples:
        ws.append(sanitize_spreadsheet_row(row))

    ws2 = wb.create_sheet(title="Petunjuk")
    ws2.column_dimensions["A"].width = 24
    ws2.column_dimensions["B"].width = 16
    ws2.column_dimensions["C"].width = 96
    ws2.row_dimensions[1].height = 26

    petunjuk_header = ["Kolom", "Wajib?", "Keterangan"]
    ws2.append([
        make_write_only_cell(ws2, h, font=header_font, fill=header_fill, alignment=center_align)
        for h in petunjuk_header
    ])
    petunjuk_rows = [
        ["NID", "Ya", "Nomor Induk Pegawai resmi (huruf/angka, maks 30 karakter). Menjadi kunci pencocokan & timpa duplikat."],
        ["NAMA", "Ya", "Nama lengkap pegawai (maks 150 karakter)."],
        ["DIREKTORAT", "Tidak", "Direktorat tempat pegawai bernaung (opsional)."],
        ["UNIT", "Tidak", "Unit kerja pegawai (mis. PT PLN NPS PLTU PAITON). Jika kosong pada pegawai baru diisi 'Belum Ditentukan'. Nilai 'KARYAWAN RESIGN' otomatis menonaktifkan status pegawai."],
        ["SUBDIREKTORAT", "Tidak", "Subdirektorat / Subdit (opsional)."],
        ["JABATAN", "Tidak", "Nama jabatan / posisi pegawai. Jika belum ada di Master Kode Jabatan akan dibuatkan otomatis."],
        ["TANGGAL LAHIR", "Tidak", "Format YYYY-MM-DD (referensi arsip SDM)."],
        ["JENIS KELAMIN", "Tidak", "MALE / FEMALE (referensi arsip SDM)."],
        ["JENJANG PENDIDIKAN", "Tidak", "Pendidikan / jenjang pegawai (mis. D3, S1, SMK)."],
        ["JURUSAN", "Tidak", "Jurusan pendidikan (referensi arsip SDM)."],
        ["STATUS KARYAWAN", "Tidak", "Isi NONAKTIF / RESIGN / PENSIUN / 0 untuk menandai pegawai tidak aktif."],
        ["KODE JABATAN", "Tidak", "Kode jabatan resmi bila tersedia (pada pegawai.xls asli kolom ke-12 berupa JABATAN duplikat kosong — tetap diterima)."],
        ["AKHIR KONTRAK", "Tidak", "Tanggal akhir kontrak jika ada (referensi arsip SDM)."],
        ["LOKASI UNIT", "Tidak", "Lokasi unit kerja (dipakai sebagai fallback bila kolom UNIT kosong)."],
        ["BIDANG", "Tidak", "Bidang / fungsi pegawai."],
        ["ALAMAT", "Tidak", "Alamat domisili (referensi arsip SDM)."],
        ["EMAIL", "Tidak", "Email korporat pegawai. Jika dikosongkan pada pegawai yang SUDAH ADA di database, email lama TETAP dipertahankan. Jika kosong pada pegawai BARU, dibuatkan placeholder aman (tampil '-' & tidak dikirimi pengingat SMTP)."],
        ["", "", ""],
        ["Format File", "", "Mendukung unggah langsung file pegawai.xls asli (.xls BIFF8), file template ini (.xlsx/.xlsm), format Ellipse SDM, maupun .csv hingga 10 MB / 25.000 baris."],
        ["Aturan Duplikat", "", "Jika NID sudah ada di database, data pegawai DITIMPA (diperbarui in-place) — ID pegawai tidak berubah sehingga seluruh sertifikat, pelatihan, riwayat, & akun login tetap terhubung dan langsung mengikuti Unit/Jabatan terbaru."],
        ["Pencocokan Sertifikat", "", "Seluruh sertifikat & pelatihan yang sudah terdaftar di database otomatis dicocokkan berdasarkan NID. Jumlah sertifikat & pelatihan cocok ditampilkan di tabel pratinjau."],
        ["Penggabungan NON-NID", "", "Jika opsi gabung otomatis aktif, pegawai Tanpa NID (NON-NID-*) yang namanya 100% cocok secara unik (1-to-1) akan digabungkan otomatis beserta seluruh sertifikat, pelatihan, & dokumennya. Nama kembar tidak digabung otomatis."],
    ]
    for r in petunjuk_rows:
        ws2.append(sanitize_spreadsheet_row(r))

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def _detect_and_read_matrix(content: bytes, filename: str) -> Tuple[List[List[Any]], str]:
    try:
        detected_kind = validate_spreadsheet_bytes(
            content,
            filename=filename or "pegawai.xlsx",
            allowed_kinds=("xlsx", "xls", "csv"),
            max_bytes=MAX_PEGAWAI_IMPORT_BYTES,
        )
    except Exception as exc:
        raise_http_for_upload_error(exc)

    if detected_kind == "xls":
        try:
            sheets = read_xls_sheets_bytes(content, max_rows=MAX_PEGAWAI_IMPORT_ROWS + 15)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=f"Gagal membaca berkas .xls: {exc}")
        if not sheets:
            raise HTTPException(status_code=400, detail="Berkas .xls tidak memiliki sheet data.")
        selected_rows: List[List[Any]] = []
        for _sname, state, srows in sheets:
            if state == "visible" and srows:
                selected_rows = srows
                break
        if not selected_rows:
            selected_rows = next((srows for _sn, _st, srows in sheets if srows), [])
        return selected_rows, "xls"

    if detected_kind == "csv":
        text = content.decode("utf-8-sig", errors="replace")
        sample = text[:4096]
        if sample.count("\t") >= max(sample.count(";"), sample.count(",")):
            delim = "\t"
        elif sample.count(";") > sample.count(","):
            delim = ";"
        else:
            delim = ","
        matrix = [list(r) for r in csv.reader(io.StringIO(text), delimiter=delim)][: MAX_PEGAWAI_IMPORT_ROWS + 15]
        return matrix, "csv"

    # xlsx / xlsm
    wb = None
    try:
        wb = load_workbook(filename=io.BytesIO(content), data_only=True, read_only=True)
        ws = wb.active
        matrix = []
        for r in ws.iter_rows(values_only=True):
            matrix.append(list(r))
            if len(matrix) >= MAX_PEGAWAI_IMPORT_ROWS + 15:
                break
        return matrix, "xlsx"
    except Exception as exc:
        raise HTTPException(
            status_code=400,
            detail=f"Gagal membaca berkas Excel (.xlsx): {type(exc).__name__}. Pastikan berkas tidak rusak.",
        )
    finally:
        if wb is not None:
            wb.close()


def read_pegawai_import_rows(
    content: bytes,
    filename: str = "pegawai.xlsx",
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """
    Membaca baris data pegawai dari berkas `.xls`, `.xlsx`, atau `.csv`.
    Mengembalikan `(rows, meta)` dengan `meta` memuat `detected_format`, `header_row`, dan `columns_mapped`.
    """
    matrix, detected_format = _detect_and_read_matrix(content, filename)
    if not matrix:
        raise HTTPException(status_code=400, detail="Berkas data pegawai kosong.")

    header_row_idx = -1
    mapped_header: List[Optional[str]] = []
    for i, candidate in enumerate(matrix[:10]):
        mapped = [PEGAWAI_HEADER_ALIASES.get(_norm_h(c)) for c in candidate]
        if "nid" in mapped and "nama" in mapped:
            header_row_idx = i
            mapped_header = mapped
            break

    if header_row_idx < 0:
        raise HTTPException(
            status_code=400,
            detail=(
                "Header kolom tidak dikenali. Berkas wajib memuat minimal kolom 'NID' dan 'NAMA'. "
                "Unduh template resmi di menu Bulk Import Pegawai bila diperlukan."
            ),
        )

    rows: List[Dict[str, Any]] = []
    for idx, raw in enumerate(matrix[header_row_idx + 1 :], start=header_row_idx + 2):
        if raw is None or not any(_cell(c) for c in raw):
            continue
        rec: Dict[str, Any] = {"_row": idx}
        for col, key in enumerate(mapped_header):
            if not key or col >= len(raw):
                continue
            val = raw[col]
            val_str = _cell(val)
            # Jangan timpa kolom duplikat yang sudah terisi (mis. JABATAN ke-5 vs ke-12 kosong di pegawai.xls)
            if key not in rec or (not _cell(rec.get(key)) and val_str):
                rec[key] = val

        # Prioritas unit kerja: UNITKET > UNIT > LOKASI UNIT
        unit_ket = _clean_text(rec.get("unitket"))
        unit_val = _clean_text(rec.get("unit"))
        lokasi_val = _clean_text(rec.get("lokasi_unit"))
        rec["unit_kerja"] = unit_ket or unit_val or lokasi_val

        # Skip baris header terulang di tengah berkas
        nid_peek = _clean_text(rec.get("nid")).upper()
        nama_peek = _clean_text(rec.get("nama")).upper()
        if nid_peek in ("NID", "NIP") and nama_peek in ("NAMA", "NAMA LENGKAP", "NAMA PEGAWAI"):
            continue

        rows.append(rec)
        if len(rows) >= MAX_PEGAWAI_IMPORT_ROWS:
            break

    meta = {
        "detected_format": detected_format,
        "header_row": header_row_idx + 1,
        "columns_mapped": sorted({k for k in mapped_header if k}),
    }
    return rows, meta


def _resolve_or_create_jabatan(
    db,
    jab_by_kode: Dict[str, Any],
    jab_by_nama: Dict[str, Any],
    nama_jab: str,
    kode_jab: str,
    divisi: str,
):
    from models import KodeJabatan

    kj = (kode_jab or "").strip().upper()[:30]
    nj = re.sub(r"\s+", " ", (nama_jab or "").strip())

    if kj and kj in jab_by_kode:
        return jab_by_kode[kj]
    if nj and nj.lower() in jab_by_nama:
        return jab_by_nama[nj.lower()]
    if nj:
        slug = re.sub(r"[^A-Z0-9]+", "-", nj.upper()).strip("-")[:18] or "JAB"
        new_kode = kj or f"IMP-{slug}"[:30]
        counter = 1
        while new_kode in jab_by_kode:
            counter += 1
            new_kode = f"IMP-{slug[:14]}-{counter}"[:30]
        j = KodeJabatan(
            kode_jabatan=new_kode,
            nama_jabatan=nj[:120],
            divisi_unit=(divisi or DEFAULT_UNIT_FALLBACK)[:100],
            level_struktural=None,
        )
        db.add(j)
        db.flush()
        jab_by_kode[new_kode] = j
        jab_by_nama[nj.lower()] = j
        return j

    placeholder = jab_by_kode.get(PLACEHOLDER_JABATAN_KODE)
    if not placeholder:
        placeholder = KodeJabatan(
            kode_jabatan=PLACEHOLDER_JABATAN_KODE,
            nama_jabatan="Jabatan Belum Ditentukan (hasil import)",
            divisi_unit="Belum Ditentukan",
            level_struktural=None,
        )
        db.add(placeholder)
        db.flush()
        jab_by_kode[PLACEHOLDER_JABATAN_KODE] = placeholder
    return placeholder


def _merge_non_nid_records_into_target(
    db,
    sumber,
    target,
    *,
    actor_user_id: Optional[int],
    now: datetime,
) -> Dict[str, int]:
    """
    Memindahkan seluruh sertifikasi, riwayat, pelatihan, log notifikasi, dan dokumen
    dari pegawai `NON-NID-*` ke pegawai ber-NID resmi secara ACID (tanpa hard-delete),
    mengikuti semantik `master_controller.merge_pegawai_non_nid`.
    """
    from models import Dokumen, LogNotifikasiEmail, Pelatihan, RiwayatSertifikasi, Sertifikasi

    moved_sert = 0
    dedup_sert = 0
    archived_sert = 0
    moved_riw = 0
    moved_pel = 0
    dedup_pel = 0

    def _recompute_target_riwayat_chain(cert_obj) -> None:
        riw_all = (
            db.query(RiwayatSertifikasi)
            .filter(RiwayatSertifikasi.id_sertifikasi_asal == cert_obj.id_sertifikasi)
            .order_by(
                RiwayatSertifikasi.tgl_terbit_lama.asc(),
                RiwayatSertifikasi.tahun_sertifikasi_lama.asc(),
                RiwayatSertifikasi.id_riwayat.asc(),
            )
            .all()
        )
        for idx, r_item in enumerate(riw_all):
            r_item.perpanjangan_ke = idx
        cert_obj.perpanjangan_ke = len(riw_all)

    def _update_doc_owner(doc_id: Optional[int], new_ref_id: Optional[int] = None) -> None:
        if not doc_id:
            return
        d_obj = db.query(Dokumen).filter(Dokumen.id_dokumen == int(doc_id)).first()
        if d_obj:
            d_obj.id_pegawai = target.id_pegawai
            if new_ref_id is not None:
                d_obj.ref_id = int(new_ref_id)

    tgt_all_serts = db.query(Sertifikasi).filter(Sertifikasi.id_pegawai == target.id_pegawai).all()
    tgt_sert_by_key = {(s.judul_sertifikasi.strip().lower(), int(s.tahun_sertifikasi)): s for s in tgt_all_serts}
    tgt_active_by_title: Dict[str, List[Any]] = {}
    for ts in tgt_all_serts:
        if ts.deleted_at is None:
            tgt_active_by_title.setdefault(ts.judul_sertifikasi.strip().lower(), []).append(ts)

    sumber_serts = (
        db.query(Sertifikasi)
        .filter(Sertifikasi.id_pegawai == sumber.id_pegawai, Sertifikasi.deleted_at.is_(None))
        .order_by(Sertifikasi.tgl_terbit.asc(), Sertifikasi.tahun_sertifikasi.asc(), Sertifikasi.id_sertifikasi.asc())
        .all()
    )

    for s in sumber_serts:
        judul_l = s.judul_sertifikasi.strip().lower()
        yr = int(s.tahun_sertifikasi)
        child_riws = db.query(RiwayatSertifikasi).filter(RiwayatSertifikasi.id_sertifikasi_asal == s.id_sertifikasi).all()
        db.query(LogNotifikasiEmail).filter(LogNotifikasiEmail.id_sertifikasi == s.id_sertifikasi).update(
            {"id_pegawai": target.id_pegawai}, synchronize_session=False
        )

        slot = tgt_sert_by_key.get((judul_l, yr))
        active_same_title = tgt_active_by_title.get(judul_l, [])

        if slot is not None and slot.deleted_at is None:
            if not slot.id_dokumen and s.id_dokumen:
                slot.id_dokumen = s.id_dokumen
                slot.file_pdf_path = f"/api/sertifikasi/{slot.id_sertifikasi}/download-pdf"
                _update_doc_owner(s.id_dokumen, new_ref_id=slot.id_sertifikasi)
            for field in ("resource_code", "level_skp", "peran_skp", "institute_code", "subfolder_ftp"):
                if getattr(s, field, None) and not getattr(slot, field, None):
                    setattr(slot, field, getattr(s, field))
            for cr in child_riws:
                cr.id_sertifikasi_asal = slot.id_sertifikasi
                cr.id_pegawai = target.id_pegawai
                _update_doc_owner(cr.id_dokumen)
                moved_riw += 1
            s.deleted_at = now
            s.id_dokumen = None
            s.file_pdf_path = None
            db.flush()
            _recompute_target_riwayat_chain(slot)
            dedup_sert += 1
            continue

        if active_same_title:
            tgt_cur = max(active_same_title, key=lambda x: (x.tgl_terbit, int(x.tahun_sertifikasi)))
            if (s.tgl_terbit, yr) > (tgt_cur.tgl_terbit, int(tgt_cur.tahun_sertifikasi)):
                archived_old = RiwayatSertifikasi(
                    id_sertifikasi_asal=tgt_cur.id_sertifikasi,
                    id_pegawai=target.id_pegawai,
                    id_jenis_sertifikasi=tgt_cur.id_jenis_sertifikasi,
                    nomor_sertifikat_lama=tgt_cur.nomor_sertifikat,
                    judul_sertifikasi_lama=tgt_cur.judul_sertifikasi,
                    tahun_sertifikasi_lama=tgt_cur.tahun_sertifikasi,
                    tgl_terbit_lama=tgt_cur.tgl_terbit,
                    tgl_expired_lama=tgt_cur.tgl_expired,
                    file_pdf_lama_path=tgt_cur.file_pdf_path,
                    id_dokumen=tgt_cur.id_dokumen,
                    perpanjangan_ke=int(tgt_cur.perpanjangan_ke or 0),
                    resource_code=tgt_cur.resource_code,
                    level_skp=tgt_cur.level_skp,
                    peran_skp=tgt_cur.peran_skp,
                    institute_code=tgt_cur.institute_code,
                    subfolder_ftp=tgt_cur.subfolder_ftp,
                    archived_by_user=actor_user_id,
                )
                db.add(archived_old)
                db.flush()
                if archived_old.id_dokumen:
                    archived_old.file_pdf_lama_path = f"/api/riwayat/{archived_old.id_riwayat}/download-pdf"

                tgt_sert_by_key.pop((tgt_cur.judul_sertifikasi.strip().lower(), int(tgt_cur.tahun_sertifikasi)), None)
                if slot is not None and slot.deleted_at is not None:
                    slot.judul_sertifikasi = f"{slot.judul_sertifikasi[:165]} [ARSIP-MERGE-{slot.id_sertifikasi}]"
                    db.flush()

                tgt_cur.id_jenis_sertifikasi = s.id_jenis_sertifikasi
                tgt_cur.nomor_sertifikat = s.nomor_sertifikat
                tgt_cur.judul_sertifikasi = s.judul_sertifikasi
                tgt_cur.tahun_sertifikasi = s.tahun_sertifikasi
                tgt_cur.tgl_terbit = s.tgl_terbit
                tgt_cur.tgl_expired = s.tgl_expired
                tgt_cur.status_masa_berlaku = s.status_masa_berlaku
                tgt_cur.id_dokumen = s.id_dokumen
                tgt_cur.file_pdf_path = f"/api/sertifikasi/{tgt_cur.id_sertifikasi}/download-pdf" if s.id_dokumen else None
                for field in ("resource_code", "level_skp", "peran_skp", "institute_code", "subfolder_ftp"):
                    if getattr(s, field, None):
                        setattr(tgt_cur, field, getattr(s, field))
                _update_doc_owner(s.id_dokumen, new_ref_id=tgt_cur.id_sertifikasi)
                tgt_sert_by_key[(judul_l, yr)] = tgt_cur
            else:
                archived_src = RiwayatSertifikasi(
                    id_sertifikasi_asal=tgt_cur.id_sertifikasi,
                    id_pegawai=target.id_pegawai,
                    id_jenis_sertifikasi=s.id_jenis_sertifikasi,
                    nomor_sertifikat_lama=s.nomor_sertifikat,
                    judul_sertifikasi_lama=s.judul_sertifikasi,
                    tahun_sertifikasi_lama=s.tahun_sertifikasi,
                    tgl_terbit_lama=s.tgl_terbit,
                    tgl_expired_lama=s.tgl_expired,
                    file_pdf_lama_path=None,
                    id_dokumen=s.id_dokumen,
                    perpanjangan_ke=0,
                    resource_code=s.resource_code,
                    level_skp=s.level_skp,
                    peran_skp=s.peran_skp,
                    institute_code=s.institute_code,
                    subfolder_ftp=s.subfolder_ftp,
                    archived_by_user=actor_user_id,
                )
                db.add(archived_src)
                db.flush()
                if archived_src.id_dokumen:
                    archived_src.file_pdf_lama_path = f"/api/riwayat/{archived_src.id_riwayat}/download-pdf"
                _update_doc_owner(s.id_dokumen)

            for cr in child_riws:
                cr.id_sertifikasi_asal = tgt_cur.id_sertifikasi
                cr.id_pegawai = target.id_pegawai
                _update_doc_owner(cr.id_dokumen)
                moved_riw += 1
            s.deleted_at = now
            s.id_dokumen = None
            s.file_pdf_path = None
            db.flush()
            _recompute_target_riwayat_chain(tgt_cur)
            archived_sert += 1
            continue

        if slot is not None and slot.deleted_at is not None:
            slot.deleted_at = None
            slot.id_jenis_sertifikasi = s.id_jenis_sertifikasi
            slot.nomor_sertifikat = s.nomor_sertifikat
            slot.judul_sertifikasi = s.judul_sertifikasi
            slot.tgl_terbit = s.tgl_terbit
            slot.tgl_expired = s.tgl_expired
            slot.status_masa_berlaku = s.status_masa_berlaku
            slot.id_dokumen = s.id_dokumen
            slot.file_pdf_path = f"/api/sertifikasi/{slot.id_sertifikasi}/download-pdf" if s.id_dokumen else None
            slot.resource_code = s.resource_code
            slot.level_skp = s.level_skp
            slot.peran_skp = s.peran_skp
            slot.institute_code = s.institute_code
            slot.subfolder_ftp = s.subfolder_ftp
            _update_doc_owner(s.id_dokumen, new_ref_id=slot.id_sertifikasi)
            for cr in child_riws:
                cr.id_sertifikasi_asal = slot.id_sertifikasi
                cr.id_pegawai = target.id_pegawai
                _update_doc_owner(cr.id_dokumen)
                moved_riw += 1
            s.deleted_at = now
            s.id_dokumen = None
            s.file_pdf_path = None
            db.flush()
            _recompute_target_riwayat_chain(slot)
            tgt_active_by_title.setdefault(judul_l, []).append(slot)
        else:
            s.id_pegawai = target.id_pegawai
            _update_doc_owner(s.id_dokumen)
            for cr in child_riws:
                cr.id_pegawai = target.id_pegawai
                _update_doc_owner(cr.id_dokumen)
                moved_riw += 1
            tgt_sert_by_key[(judul_l, yr)] = s
            tgt_active_by_title.setdefault(judul_l, []).append(s)
        moved_sert += 1

    tgt_all_pel = db.query(Pelatihan).filter(Pelatihan.id_pegawai == target.id_pegawai).all()
    tgt_pel_by_key = {(p.judul_pelatihan.strip().lower(), int(p.tahun_pelaksanaan)): p for p in tgt_all_pel}
    sumber_pel = (
        db.query(Pelatihan)
        .filter(Pelatihan.id_pegawai == sumber.id_pegawai, Pelatihan.deleted_at.is_(None))
        .all()
    )
    for p in sumber_pel:
        p_key = (p.judul_pelatihan.strip().lower(), int(p.tahun_pelaksanaan))
        tgt_p = tgt_pel_by_key.get(p_key)
        if tgt_p is not None and tgt_p.deleted_at is None:
            if not tgt_p.id_dokumen and p.id_dokumen:
                tgt_p.id_dokumen = p.id_dokumen
                tgt_p.file_sertifikat_path = f"/api/pelatihan/{tgt_p.id_pelatihan}/download-pdf"
                _update_doc_owner(p.id_dokumen, new_ref_id=tgt_p.id_pelatihan)
            p.deleted_at = now
            p.id_dokumen = None
            p.file_sertifikat_path = None
            dedup_pel += 1
        elif tgt_p is not None and tgt_p.deleted_at is not None:
            tgt_p.deleted_at = None
            tgt_p.penyelenggara = p.penyelenggara
            tgt_p.tgl_mulai = p.tgl_mulai
            tgt_p.tgl_selesai = p.tgl_selesai
            tgt_p.id_dokumen = p.id_dokumen
            tgt_p.file_sertifikat_path = f"/api/pelatihan/{tgt_p.id_pelatihan}/download-pdf" if p.id_dokumen else None
            _update_doc_owner(p.id_dokumen, new_ref_id=tgt_p.id_pelatihan)
            p.deleted_at = now
            p.id_dokumen = None
            p.file_sertifikat_path = None
            moved_pel += 1
        else:
            p.id_pegawai = target.id_pegawai
            _update_doc_owner(p.id_dokumen)
            tgt_pel_by_key[p_key] = p
            moved_pel += 1

    db.query(Dokumen).filter(Dokumen.id_pegawai == sumber.id_pegawai).update(
        {"id_pegawai": target.id_pegawai}, synchronize_session=False
    )

    sumber.deleted_at = now
    sumber.status_aktif = 0

    return {
        "moved_sert": moved_sert,
        "dedup_sert": dedup_sert,
        "archived_sert": archived_sert,
        "moved_riw": moved_riw,
        "moved_pel": moved_pel,
        "dedup_pel": dedup_pel,
    }


def _select_preview_rows(rows: List[Dict[str, Any]], cap: int = MAX_PREVIEW_ROWS_RETURNED) -> Tuple[List[Dict[str, Any]], bool]:
    """Memprioritaskan baris ERROR, GABUNG_NON_NID, TIMPA, BARU, lalu TIDAK_BERUBAH agar JSON tetap ringkas."""
    if len(rows) <= cap:
        return rows, False
    priority = {"ERROR": 0, "GABUNG_NON_NID": 1, "TIMPA": 2, "BARU": 3, "TIDAK_BERUBAH": 4}
    ranked = sorted(enumerate(rows), key=lambda pair: (priority.get(pair[1].get("aksi", ""), 9), pair[0]))
    chosen_indices = sorted(idx for idx, _ in ranked[:cap])
    return [rows[i] for i in chosen_indices], True


def run_pegawai_bulk_import(
    content: bytes,
    filename: str = "pegawai.xlsx",
    *,
    user: Optional[Dict[str, Any]] = None,
    dry_run: bool = False,
    merge_non_nid: bool = True,
    request: Any = None,
) -> Dict[str, Any]:
    """
    Menjalankan Bulk Import Data Pegawai (Master SDM) dengan dukungan dry-run,
    timpa duplikat in-place (menjaga FK sertifikat & pelatihan), dan optional
    1-to-1 auto-merge pegawai `NON-NID-*`.
    """
    from models import KodeJabatan, Pegawai, Pelatihan, Sertifikasi, User

    raw_rows, meta = read_pegawai_import_rows(content, filename)
    init_database()
    db = SessionLocal()

    now = now_utc_naive()
    actor_user_id = user.get("id_user") if isinstance(user, dict) else None

    row_results: List[Dict[str, Any]] = []
    inserted_count = 0
    overwritten_count = 0
    unchanged_count = 0
    merged_non_nid_count = 0
    error_count = 0
    intra_file_duplicates_count = 0
    deactivated_count = 0
    matched_pegawai_ids: set[int] = set()
    matched_certificates_count = 0
    matched_trainings_count = 0
    homonym_non_nid_warnings: List[str] = []
    homonym_warned_names: set[str] = set()
    pending_flush_count = 0

    try:
        # Pre-load seluruh master referensi dalam O(1) (nol N+1)
        all_jab = db.query(KodeJabatan).all()
        jab_by_kode = {j.kode_jabatan.upper(): j for j in all_jab}
        jab_by_nama = {j.nama_jabatan.strip().lower(): j for j in all_jab}

        all_peg = db.query(Pegawai).options(joinedload(Pegawai.jabatan)).all()
        peg_by_nid = {p.nid.upper(): p for p in all_peg}
        email_owners = {p.email_korporat.lower(): p.nid.upper() for p in all_peg if p.email_korporat}

        active_users = db.query(User).filter(User.deleted_at.is_(None)).all()
        active_user_peg_ids = {u.id_pegawai for u in active_users if u.id_pegawai is not None}

        sert_counts: Dict[int, int] = dict(
            db.query(Sertifikasi.id_pegawai, func.count(Sertifikasi.id_sertifikasi))
            .filter(Sertifikasi.deleted_at.is_(None))
            .group_by(Sertifikasi.id_pegawai)
            .all()
        )
        pel_counts: Dict[int, int] = dict(
            db.query(Pelatihan.id_pegawai, func.count(Pelatihan.id_pelatihan))
            .filter(Pelatihan.deleted_at.is_(None))
            .group_by(Pelatihan.id_pegawai)
            .all()
        )

        non_nid_by_norm_name: Dict[str, List[Any]] = {}
        if merge_non_nid:
            for p in all_peg:
                if p.deleted_at is not None:
                    continue
                if not is_synthetic_nid(p.nid):
                    continue
                if p.id_pegawai in active_user_peg_ids:
                    continue
                norm_n = normalize_person_name(p.nama_lengkap)
                if norm_n:
                    non_nid_by_norm_name.setdefault(norm_n, []).append(p)

        # Pre-pass: validasi NID/nama + deduplikasi intra-file (baris terakhir menang)
        valid_by_nid: Dict[str, Dict[str, Any]] = {}
        ordered_entries: List[Dict[str, Any]] = []
        error_entries: List[Dict[str, Any]] = []

        for r in raw_rows:
            row_no = int(r.get("_row", 0))
            nid = _clean_text(r.get("nid")).upper()
            nama = _clean_text(r.get("nama"))
            unit_raw = _clean_text(r.get("unit_kerja"))
            jabatan_raw = _clean_text(r.get("jabatan"))

            nid_err = _validate_nid(nid)
            if nid_err:
                error_count += 1
                error_entries.append({
                    "baris": row_no,
                    "aksi": "ERROR",
                    "nid": nid or "-",
                    "nama": nama or "-",
                    "unit_kerja": unit_raw or "-",
                    "jabatan": jabatan_raw or "-",
                    "sertifikat_cocok": 0,
                    "pelatihan_cocok": 0,
                    "perubahan": "",
                    "pesan": nid_err,
                })
                continue

            if not nama:
                error_count += 1
                error_entries.append({
                    "baris": row_no,
                    "aksi": "ERROR",
                    "nid": nid,
                    "nama": "-",
                    "unit_kerja": unit_raw or "-",
                    "jabatan": jabatan_raw or "-",
                    "sertifikat_cocok": 0,
                    "pelatihan_cocok": 0,
                    "perubahan": "",
                    "pesan": "Nama pegawai wajib diisi.",
                })
                continue

            nama_clean_val, nama_err = validate_person_name(
                nama,
                nid=nid,
                allow_hr_disambiguator=True,
                strict_digits=True,
            )
            if nama_err:
                error_count += 1
                error_entries.append({
                    "baris": row_no,
                    "aksi": "ERROR",
                    "nid": nid,
                    "nama": nama[:150],
                    "unit_kerja": unit_raw or "-",
                    "jabatan": jabatan_raw or "-",
                    "sertifikat_cocok": 0,
                    "pelatihan_cocok": 0,
                    "perubahan": "",
                    "pesan": nama_err,
                })
                continue
            nama = nama_clean_val or nama

            parsed = {
                "_row": row_no,
                "nid": nid,
                "nama": nama[:150],
                "unit_raw": unit_raw[:100],
                "jabatan_raw": jabatan_raw[:120],
                "kode_jab_raw": _clean_text(r.get("kode_jabatan")).upper()[:30],
                "direktorat": _clean_text(r.get("direktorat"))[:150] or None,
                "subdit": _clean_text(r.get("subdit"))[:150] or None,
                "fungsi": _clean_text(r.get("fungsi"))[:150] or None,
                "jenjang": _clean_text(r.get("jenjang"))[:80] or None,
                "status_raw": _clean_text(r.get("status")).upper(),
                "email_raw": _clean_text(r.get("email")).lower(),
                "tgl_mutasi_in": _parse_date_opt(r.get("tgl_mutasi")),
            }

            if nid in valid_by_nid:
                intra_file_duplicates_count += 1
            valid_by_nid[nid] = parsed

        ordered_entries = sorted(valid_by_nid.values(), key=lambda x: x["_row"])
        file_name_counts = Counter(
            normalize_person_name(e["nama"]) for e in ordered_entries if normalize_person_name(e["nama"])
        )

        # Proses setiap pegawai unik berdasarkan NID
        merged_source_ids: set[int] = set()

        for entry in ordered_entries:
            row_no = entry["_row"]
            nid = entry["nid"]
            nama = entry["nama"]
            unit_raw = entry["unit_raw"]
            jabatan_raw = entry["jabatan_raw"]
            kode_jab_raw = entry["kode_jab_raw"]
            direktorat = entry["direktorat"]
            subdit = entry["subdit"]
            fungsi = entry["fungsi"]
            jenjang = entry["jenjang"]
            status_raw = entry["status_raw"]
            email_raw = entry["email_raw"]
            tgl_mutasi_in = entry["tgl_mutasi_in"]

            is_resign_unit = "RESIGN" in unit_raw.upper()
            is_inactive = (status_raw in _INACTIVE_STATUS_TOKENS) or is_resign_unit
            status_aktif_val = 0 if is_inactive else 1
            norm_name = normalize_person_name(nama)

            email_valid = bool(
                email_raw
                and _EMAIL_RE.match(email_raw)
                and not is_placeholder_email(email_raw)
            )
            email_note = ""
            if email_raw and not email_valid:
                email_note = f" (format email '{email_raw}' diabaikan)"

            # Cek kelayakan merge 1-to-1 NON-NID
            eligible_non_nid = None
            if merge_non_nid and norm_name:
                candidates = [c for c in non_nid_by_norm_name.get(norm_name, []) if c.id_pegawai not in merged_source_ids]
                if candidates:
                    if len(candidates) == 1 and file_name_counts.get(norm_name, 0) == 1:
                        eligible_non_nid = candidates[0]
                    elif norm_name not in homonym_warned_names:
                        homonym_warned_names.add(norm_name)
                        homonym_non_nid_warnings.append(
                            f"{nama} ({len(candidates)} entri NON-NID, {file_name_counts.get(norm_name, 0)} NID di berkas)"
                        )

            peg = peg_by_nid.get(nid)
            if peg is None:
                jab_obj = _resolve_or_create_jabatan(
                    db,
                    jab_by_kode,
                    jab_by_nama,
                    jabatan_raw,
                    kode_jab_raw,
                    unit_raw or direktorat or "",
                )
                unit_final = (unit_raw or DEFAULT_UNIT_FALLBACK)[:100]

                if email_valid and email_owners.get(email_raw) in (None, nid):
                    email_final = email_raw[:150]
                else:
                    if email_valid and email_owners.get(email_raw) not in (None, nid):
                        email_note = f" (email '{email_raw}' sudah dipakai NID lain, pakai placeholder)"
                    email_final = _make_unique_placeholder_email(nid, email_owners)
                email_owners[email_final] = nid

                new_p = Pegawai(
                    nid=nid,
                    nama_lengkap=nama,
                    id_jabatan=jab_obj.id_jabatan,
                    email_korporat=email_final,
                    unit_kerja=unit_final,
                    status_aktif=status_aktif_val,
                    tgl_mutasi=tgl_mutasi_in,
                    direktorat=direktorat,
                    subdit=subdit,
                    fungsi=fungsi,
                    jenjang=jenjang,
                )
                db.add(new_p)
                pending_flush_count += 1
                peg_by_nid[nid] = new_p
                if status_aktif_val == 0:
                    deactivated_count += 1

                merged_sert = 0
                merged_pel = 0
                aksi = "BARU"
                pesan_parts = [f"Pegawai baru ditambahkan ({unit_final}).{email_note}"]

                if eligible_non_nid is not None:
                    db.flush()
                    pending_flush_count = 0
                    merged_sert = int(sert_counts.get(eligible_non_nid.id_pegawai, 0))
                    merged_pel = int(pel_counts.get(eligible_non_nid.id_pegawai, 0))
                    if not dry_run:
                        _merge_non_nid_records_into_target(
                            db,
                            eligible_non_nid,
                            new_p,
                            actor_user_id=actor_user_id,
                            now=now,
                        )
                    merged_source_ids.add(eligible_non_nid.id_pegawai)
                    merged_non_nid_count += 1
                    matched_certificates_count += merged_sert
                    matched_trainings_count += merged_pel
                    matched_pegawai_ids.add(int(new_p.id_pegawai or 0) or -row_no)
                    aksi = "GABUNG_NON_NID"
                    pesan_parts.append(
                        f"Digabung dari {eligible_non_nid.nid} ({merged_sert} sertifikat, {merged_pel} pelatihan)."
                    )
                else:
                    inserted_count += 1
                    if pending_flush_count >= BATCH_FLUSH_SIZE:
                        db.flush()
                        pending_flush_count = 0

                row_results.append({
                    "baris": row_no,
                    "aksi": aksi,
                    "nid": nid,
                    "nama": nama,
                    "unit_kerja": unit_final,
                    "jabatan": jab_obj.nama_jabatan,
                    "sertifikat_cocok": merged_sert,
                    "pelatihan_cocok": merged_pel,
                    "perubahan": "",
                    "pesan": " ".join(pesan_parts).strip(),
                })
                continue

            # Pegawai sudah ada -> timpa/perbarui in-place (FK sertifikat/pelatihan tetap utuh)
            changes: List[str] = []
            unit_lama = peg.unit_kerja or ""
            jab_lama_obj = peg.jabatan
            jab_lama_nama = jab_lama_obj.nama_jabatan if jab_lama_obj else ""
            unit_or_jab_changed = False

            if nama and nama != peg.nama_lengkap:
                changes.append(f"Nama: '{peg.nama_lengkap}' → '{nama}'")
                peg.nama_lengkap = nama

            if unit_raw and unit_raw != unit_lama:
                changes.append(f"Unit: '{unit_lama}' → '{unit_raw}'")
                peg.unit_kerja = unit_raw
                unit_or_jab_changed = True

            eff_jab_nama = jab_lama_nama
            if jabatan_raw or kode_jab_raw:
                cand_jab = _resolve_or_create_jabatan(
                    db,
                    jab_by_kode,
                    jab_by_nama,
                    jabatan_raw,
                    kode_jab_raw,
                    unit_raw or unit_lama,
                )
                if cand_jab and cand_jab.id_jabatan != peg.id_jabatan:
                    changes.append(f"Jabatan: '{jab_lama_nama}' → '{cand_jab.nama_jabatan}'")
                    peg.id_jabatan = cand_jab.id_jabatan
                    eff_jab_nama = cand_jab.nama_jabatan
                    unit_or_jab_changed = True

            if direktorat is not None and direktorat != peg.direktorat:
                changes.append(f"Direktorat: '{direktorat}'")
                peg.direktorat = direktorat
            if subdit is not None and subdit != peg.subdit:
                changes.append(f"Subdit: '{subdit}'")
                peg.subdit = subdit
            if fungsi is not None and fungsi != peg.fungsi:
                changes.append(f"Bidang: '{fungsi}'")
                peg.fungsi = fungsi
            if jenjang is not None and jenjang != peg.jenjang:
                changes.append(f"Jenjang: '{jenjang}'")
                peg.jenjang = jenjang

            if email_valid and email_raw != (peg.email_korporat or "").lower():
                owner = email_owners.get(email_raw)
                if owner is None or owner == nid:
                    old_email = (peg.email_korporat or "").lower()
                    if old_email:
                        email_owners.pop(old_email, None)
                    peg.email_korporat = email_raw[:150]
                    email_owners[email_raw] = nid
                    changes.append("Email diperbarui")
                else:
                    email_note = f" (email '{email_raw}' sudah dipakai NID lain, email lama dipertahankan)"

            if status_raw or is_resign_unit or (peg.status_aktif == 0 and unit_raw and not is_resign_unit):
                if peg.status_aktif != status_aktif_val:
                    peg.status_aktif = status_aktif_val
                    if status_aktif_val == 0:
                        deactivated_count += 1
                        changes.append("Status → Nonaktif")
                    else:
                        changes.append("Status → Aktif")

            if peg.deleted_at is not None and status_aktif_val == 1:
                peg.deleted_at = None
                changes.append("Dipulihkan dari nonaktif")

            if unit_or_jab_changed:
                peg.tgl_mutasi = tgl_mutasi_in or today_wib()

            base_sert = int(sert_counts.get(peg.id_pegawai, 0))
            base_pel = int(pel_counts.get(peg.id_pegawai, 0))
            merged_sert = 0
            merged_pel = 0

            if eligible_non_nid is not None:
                merged_sert = int(sert_counts.get(eligible_non_nid.id_pegawai, 0))
                merged_pel = int(pel_counts.get(eligible_non_nid.id_pegawai, 0))
                if not dry_run:
                    _merge_non_nid_records_into_target(
                        db,
                        eligible_non_nid,
                        peg,
                        actor_user_id=actor_user_id,
                        now=now,
                    )
                merged_source_ids.add(eligible_non_nid.id_pegawai)
                merged_non_nid_count += 1

            total_sert = base_sert + merged_sert
            total_pel = base_pel + merged_pel

            if peg.id_pegawai not in matched_pegawai_ids:
                matched_pegawai_ids.add(peg.id_pegawai)
                matched_certificates_count += total_sert
                matched_trainings_count += total_pel

            if eligible_non_nid is not None:
                aksi = "GABUNG_NON_NID"
                pesan = (
                    f"Ditimpa & digabung dari {eligible_non_nid.nid}; "
                    f"{total_sert} sertifikat & {total_pel} pelatihan terhubung.{email_note}"
                )
            elif changes:
                aksi = "TIMPA"
                overwritten_count += 1
                pesan = (
                    f"Data diperbarui in-place; {total_sert} sertifikat & "
                    f"{total_pel} pelatihan tetap terhubung.{email_note}"
                )
            else:
                aksi = "TIDAK_BERUBAH"
                unchanged_count += 1
                pesan = f"Identik dengan database ({total_sert} sertifikat, {total_pel} pelatihan terhubung).{email_note}"

            row_results.append({
                "baris": row_no,
                "aksi": aksi,
                "nid": nid,
                "nama": peg.nama_lengkap,
                "unit_kerja": peg.unit_kerja,
                "jabatan": eff_jab_nama,
                "sertifikat_cocok": total_sert,
                "pelatihan_cocok": total_pel,
                "perubahan": "; ".join(changes),
                "pesan": pesan,
            })

        if pending_flush_count > 0:
            db.flush()

        all_rows = error_entries + row_results
        all_rows.sort(key=lambda x: x["baris"])
        preview_rows, rows_truncated = _select_preview_rows(all_rows, cap=MAX_PREVIEW_ROWS_RETURNED)

        mode_prefix = "PRATINJAU BULK IMPORT PEGAWAI" if dry_run else "BULK IMPORT PEGAWAI BERHASIL"
        msg = (
            f"{mode_prefix}: {inserted_count} baru, {overwritten_count} duplikat ditimpa, "
            f"{merged_non_nid_count} NON-NID digabung, {unchanged_count} tetap, {error_count} error. "
            f"Cocok dengan {matched_certificates_count} sertifikat & {matched_trainings_count} pelatihan eksisting."
        )

        if dry_run:
            db.rollback()
        else:
            record_audit(
                "BULK_IMPORT_PEGAWAI",
                "Pegawai",
                (filename or "pegawai.xlsx")[:60],
                msg,
                user,
                request=request,
                db=db,
            )
            db.commit()
    except HTTPException:
        db.rollback()
        raise
    except Exception as exc:
        db.rollback()
        from services.sertifikasi_service import _db_error
        raise _db_error(exc, "PegawaiBulkImport")
    finally:
        db.close()

    return {
        "status": "success",
        "dry_run": dry_run,
        "file_name": filename,
        "detected_format": meta["detected_format"],
        "total_rows_read": len(raw_rows),
        "inserted_count": inserted_count,
        "overwritten_count": overwritten_count,
        "unchanged_count": unchanged_count,
        "merged_non_nid_count": merged_non_nid_count,
        "error_count": error_count,
        "intra_file_duplicates_count": intra_file_duplicates_count,
        "deactivated_count": deactivated_count,
        "matched_pegawai_count": len(matched_pegawai_ids),
        "matched_certificates_count": matched_certificates_count,
        "matched_trainings_count": matched_trainings_count,
        "homonym_non_nid_warnings": homonym_non_nid_warnings[:50],
        "rows": preview_rows,
        "rows_total": len(all_rows),
        "rows_truncated": rows_truncated,
        "message": msg,
    }
