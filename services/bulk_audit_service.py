# ============================================================================
# KATEGORI        : BACKEND SERVICE - BULK AUDIT PESERTA & REKONSILIASI VO
# FUNGSI          : Parser teks WhatsApp & Excel audit peserta, pencocokan hybrid
#                   ke DB + katalog FTP Synology (4 status), laporan WA, ekspor
#                   Excel berpewarnaan otomatis, & pengemasan ZIP tagihan VO.
# CARI            : [CARI: bulk audit, audit WA, tagihan VO, rekap audit excel, build_bulk_audit_zip]
# TITIK UBAH UTAMA: parse_wa_raw_text, parse_audit_excel_bytes, run_bulk_audit_check, build_wa_audit_report, export_bulk_audit_excel, build_bulk_audit_zip
# ============================================================================

"""
Service Bulk Audit Checker, Tagihan VO Reconciler & Excel Yellow-Highlighter (FASE 5)
PIC: Ahmad Dafa Salam (Dafa)

Menjawab kebutuhan operasional harian grup WhatsApp "Magang TDC PT PLN NPS" (`chat.md`):
1. Cek daftar nama / NID personil unit secara massal (via paste teks WA atau upload Excel eksternal
   seperti `DATA SERTIFIKASI PLTU TIDORE.xlsx`, `MONEV SKTTK.xlsx`, `DataVO_NPS2026.xlsx`).
2. Pencocokan hybrid dalam 1 detik ke Database Aktif (PostgreSQL) DAN 82.989 berkas Katalog FTP Synology.
3. Klasifikasi otomatis ke dalam 4 status standar pelaporan Magang TDC:
   - `ADA_AKTIF`: Sertifikat ditemukan dan masih berlaku.
   - `HANYA_LISENSI_ATAU_BEDA`: Hanya ditemukan Lisensi/SIO tanpa Sertifikat (`SER`), atau tanggal/kompetensi berbeda.
   - `EXPIRED`: Sertifikat ditemukan tetapi masa berlakunya sudah habis.
   - `TIDAK_ADA`: Tidak ditemukan di Database maupun di 82.989 berkas FTP Synology.
4. Generator teks laporan siap *copy-paste* ke WhatsApp (`wa_report_text`).
5. Eksportir Excel dengan pewarnaan baris otomatis:
   - Kuning (`#FEF08A`) untuk `TIDAK_ADA`
   - Merah Muda (`#FECACA`) untuk `EXPIRED`
   - Oranye Muda (`#FED7AA`) untuk `HANYA_LISENSI_ATAU_BEDA`
   - Hijau Muda (`#DCFCE7`) untuk `ADA_AKTIF`
6. Pengemasan `.ZIP` Reconcile Tagihan VO (struktur folder dikelompokkan per `Judul Kegiatan`).
"""

import csv
import io
import re
from datetime import date
from typing import Any, Dict, List, Optional, Tuple

from config.database import SessionLocal, init_database
from config.timeutil import today_wib
from services import ftp_catalog_service as ftp_svc
from services.export_security import (
    MAX_BULK_ZIP_BYTES,
    MAX_BULK_ZIP_ITEMS,
    MAX_EXPORT_ROWS,
    make_write_only_cell,
    sanitize_spreadsheet_row,
)
from services.upload_security import validate_spreadsheet_bytes

MAX_AUDIT_INPUT_ROWS = 5000


def _norm_text(s: Any) -> str:
    if s is None:
        return ""
    return re.sub(r"\s+", " ", str(s).strip())


def _clean_search_tokens(s: str) -> List[str]:
    cleaned = re.sub(r"[^a-zA-Z0-9\s]", " ", (s or "").lower())
    stop = {"dan", "di", "ke", "dari", "yang", "untuk", "pada", "pt", "pln", "nps", "persero", "unit", "pltu", "pltd", "pltg", "pltgu", "level"}
    return [t for t in cleaned.split() if len(t) >= 2 and t not in stop]


def parse_wa_raw_text(raw_text: str, default_jenis: Optional[str] = None) -> List[Dict[str, str]]:
    """
    Mem-parsing teks daftar nama yang di-paste dari chat WhatsApp, misalnya:
    - "1. Sahbudin Mahifa (Ahli K3 Kimia)"
    - "2. 9924001A - Ahmad Dafa Salam - Pengoperasian PLTD"
    - "Arif Eko Prasetyo\tAhli K3 Kimia\tPLTU Tidore"
    """
    items: List[Dict[str, str]] = []
    if not raw_text or not raw_text.strip():
        return items

    current_header_jenis = (default_jenis or "").strip()
    for raw_line in raw_text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        # Deteksi baris judul/header WA seperti "*Daftar Peserta Ahli K3 Umum:*"
        stripped_fmt = re.sub(r"[\*\_~`]+", "", line).strip()
        if stripped_fmt.endswith(":") and not re.match(r"^\d+[\.\)]\s*", stripped_fmt):
            hdr = re.sub(r"^[\*\-\_•\s]+|[:\*\s]+$", "", stripped_fmt)
            if len(hdr) >= 3 and not any(k in hdr.lower() for k in ("daftar", "list", "berikut", "mohon", "tolong")):
                current_header_jenis = hdr
            continue

        # Buang nomor urut di depan ("1. ", "02) ", "- ", "• ")
        line = re.sub(r"^\s*(?:\d+[\.\)\-]|[\•\-\*])\s*", "", line).strip()
        if not line:
            continue

        nid = ""
        nama = ""
        jenis = current_header_jenis
        unit = ""
        kegiatan_vo = ""

        # Jika dipisah tab (copy dari tabel Excel ke textarea)
        if "\t" in line:
            parts = [p.strip() for p in line.split("\t") if p.strip()]
            if parts:
                if re.fullmatch(r"[0-9]{5,10}[A-Za-z0-9]{0,3}", parts[0]):
                    nid = parts[0].upper()
                    nama = parts[1] if len(parts) > 1 else ""
                    if len(parts) > 2:
                        jenis = parts[2]
                    if len(parts) > 3:
                        unit = parts[3]
                else:
                    nama = parts[0]
                    if len(parts) > 1:
                        jenis = parts[1]
                    if len(parts) > 2:
                        unit = parts[2]
        else:
            # Cek pola kurung: "Sahbudin Mahifa (Ahli K3 Kimia)" atau "Ahmad Dafa Salam (9924001A)"
            paren_matches = re.findall(r"\(([^)]+)\)", line)
            base_line = re.sub(r"\([^)]+\)", " ", line).strip()
            for pm in paren_matches:
                pm_clean = pm.strip()
                if re.fullmatch(r"[0-9]{5,10}[A-Za-z0-9]{0,3}", pm_clean):
                    nid = pm_clean.upper()
                elif not jenis or jenis == default_jenis:
                    jenis = pm_clean
                else:
                    unit = pm_clean

            # Cek pemisah " - " atau " | " atau " / "
            dash_parts = [p.strip() for p in re.split(r"\s+(?:[\-\|\/]|—|–)\s+", base_line) if p.strip()]
            for dp in dash_parts:
                if re.fullmatch(r"[0-9]{5,10}[A-Za-z0-9]{0,3}", dp) and not nid:
                    nid = dp.upper()
                elif not nama:
                    # Cek apakah token pertama di dalam dp adalah NID
                    m_lead_nid = re.match(r"^([0-9]{5,10}[A-Za-z0-9]{0,3})\s+(.+)$", dp)
                    if m_lead_nid and not nid:
                        nid = m_lead_nid.group(1).upper()
                        nama = m_lead_nid.group(2).strip()
                    else:
                        nama = dp
                elif not jenis or jenis == default_jenis:
                    jenis = dp
                elif not unit:
                    unit = dp

        if not nama and not nid:
            continue
        items.append({
            "nid": nid,
            "nama": nama,
            "jenis": (jenis or default_jenis or "").strip(),
            "unit": unit,
            "kegiatan_vo": kegiatan_vo,
        })
    return items


def parse_audit_excel_bytes(file_bytes: bytes, filename: str = "audit.xlsx", default_jenis: Optional[str] = None) -> List[Dict[str, str]]:
    """
    Membaca file Excel/CSV daftar personil unit (PLTU Tidore, MONEV SKTTK, atau Tagihan VO `DataVO_NPS2026.xlsx`).
    Mendukung workbook multi-sheet (misal sheet 'Data VO' + sheet 'Peserta').
    """
    detected_kind = validate_spreadsheet_bytes(
        file_bytes,
        filename=filename,
        allowed_kinds=("xlsx", "csv"),
    )
    rows_out: List[Dict[str, str]] = []

    if detected_kind == "csv":
        text = file_bytes.decode("utf-8-sig", errors="replace")
        delim = ";" if text[:2048].count(";") > text[:2048].count(",") else ","
        matrix = [list(r) for r in csv.reader(io.StringIO(text), delimiter=delim)]
        return _extract_audit_rows_from_matrix(matrix, default_jenis=default_jenis)[:MAX_AUDIT_INPUT_ROWS]

    from openpyxl import load_workbook
    wb = load_workbook(filename=io.BytesIO(file_bytes), data_only=True, read_only=True)
    try:
        vo_map: Dict[str, str] = {}
        # Jika ada sheet "Data VO", petakan kode/nomor VO ke Judul Kegiatan
        for sname in wb.sheetnames:
            if "vo" in sname.lower() and "peserta" not in sname.lower():
                ws_vo = wb[sname]
                for idx_vo, r in enumerate(ws_vo.iter_rows(values_only=True)):
                    if idx_vo == 0 or not r:
                        continue
                    if idx_vo > MAX_AUDIT_INPUT_ROWS:
                        break
                    cells = [_norm_text(c) for c in r if _norm_text(c)]
                    if len(cells) >= 2:
                        vo_map[cells[0].upper()] = cells[1]

        # Prioritaskan sheet 'Peserta' jika ada, atau baca semua sheet data (abaikan sheet Keterangan/Petunjuk)
        ignore_sheets = {"keterangan", "petunjuk", "panduan", "info", "readme"}
        data_sheets = [s for s in wb.sheetnames if s.strip().lower() not in ignore_sheets]
        target_sheets = [s for s in data_sheets if "peserta" in s.lower()] or data_sheets
        for sname in target_sheets:
            ws = wb[sname]
            matrix = []
            for r in ws.iter_rows(values_only=True):
                matrix.append(list(r))
                if len(matrix) >= MAX_AUDIT_INPUT_ROWS + 20:
                    break
            extracted = _extract_audit_rows_from_matrix(matrix, default_jenis=default_jenis, sheet_title=sname, vo_map=vo_map)
            rows_out.extend(extracted)
            if len(rows_out) >= MAX_AUDIT_INPUT_ROWS:
                rows_out = rows_out[:MAX_AUDIT_INPUT_ROWS]
                break
    finally:
        wb.close()

    return rows_out


def _extract_audit_rows_from_matrix(
    matrix: List[List[Any]],
    default_jenis: Optional[str] = None,
    sheet_title: str = "",
    vo_map: Optional[Dict[str, str]] = None,
) -> List[Dict[str, str]]:
    if not matrix:
        return []

    header_idx = 0
    col_map: Dict[str, int] = {}

    for idx, row in enumerate(matrix[:15]):
        if not row:
            continue
        norm_cells = [re.sub(r"[^a-z0-9]", "", _norm_text(c).lower()) for c in row]
        if any(c in ("nama", "namapegawai", "namalengkap", "namapeserta", "peserta", "nid", "nip", "personil") for c in norm_cells):
            header_idx = idx
            for c_i, nc in enumerate(norm_cells):
                if nc in ("nid", "nip", "nomorinduk", "nomorindukpegawai", "employeeid") and "nid" not in col_map:
                    col_map["nid"] = c_i
                elif nc in ("nama", "namapegawai", "namalengkap", "namapeserta", "peserta", "personil", "employeename") and "nama" not in col_map:
                    col_map["nama"] = c_i
                elif any(k in nc for k in ("judul", "sertifikasi", "sertifikat", "kompetensi", "bidang", "materi", "pelatihan", "skttk")) and "jenis" not in col_map:
                    col_map["jenis"] = c_i
                elif any(k in nc for k in ("unit", "lokasi", "penempatan", "cabang", "pltu", "pltd")) and "unit" not in col_map:
                    col_map["unit"] = c_i
                elif any(k in nc for k in ("kegiatan", "vo", "judulvo", "namakegiatan", "program")) and "kegiatan_vo" not in col_map:
                    col_map["kegiatan_vo"] = c_i
            break

    results: List[Dict[str, str]] = []
    start_row = header_idx + 1 if col_map else 0

    for raw in matrix[start_row:]:
        if not raw or not any(_norm_text(c) for c in raw):
            continue
        if col_map:
            nid = _norm_text(raw[col_map["nid"]]) if "nid" in col_map and col_map["nid"] < len(raw) else ""
            nama = _norm_text(raw[col_map["nama"]]) if "nama" in col_map and col_map["nama"] < len(raw) else ""
            jenis = _norm_text(raw[col_map["jenis"]]) if "jenis" in col_map and col_map["jenis"] < len(raw) else ""
            unit = _norm_text(raw[col_map["unit"]]) if "unit" in col_map and col_map["unit"] < len(raw) else ""
            keg_vo = _norm_text(raw[col_map["kegiatan_vo"]]) if "kegiatan_vo" in col_map and col_map["kegiatan_vo"] < len(raw) else ""
        else:
            non_empty = [_norm_text(c) for c in raw if _norm_text(c)]
            if not non_empty:
                continue
            # Abaikan jika hanya angka urut tunggal
            if non_empty[0].isdigit() and len(non_empty) > 1:
                non_empty = non_empty[1:]
            if re.fullmatch(r"[0-9]{5,10}[A-Za-z0-9]{0,3}", non_empty[0]):
                nid = non_empty[0].upper()
                nama = non_empty[1] if len(non_empty) > 1 else ""
                jenis = non_empty[2] if len(non_empty) > 2 else ""
                unit = non_empty[3] if len(non_empty) > 3 else ""
            else:
                nid = ""
                nama = non_empty[0]
                jenis = non_empty[1] if len(non_empty) > 1 else ""
                unit = non_empty[2] if len(non_empty) > 2 else ""
            keg_vo = ""

        if nama.lower() in ("nama", "nama pegawai", "nama lengkap", "peserta", "no", "total"):
            continue
        if not nama and not nid:
            continue

        if vo_map and keg_vo and keg_vo.upper() in vo_map:
            keg_vo = vo_map[keg_vo.upper()]
        if not keg_vo and sheet_title and sheet_title.lower() not in ("sheet", "sheet1", "data", "peserta"):
            keg_vo = sheet_title

        results.append({
            "nid": nid.upper(),
            "nama": nama,
            "jenis": (jenis or default_jenis or "").strip(),
            "unit": unit,
            "kegiatan_vo": keg_vo or (jenis or default_jenis or "Umum"),
        })

    return results


def _is_license_only_filename(fname_or_path: str) -> bool:
    """
    Aturan Magang TDC (`chat.md` 14 Okt & 3 Nov):
    Membedakan berkas yang 'Hanya ada Lisensi / SIO / KJL' tanpa 'Sertifikat (SER)'.
    """
    low = (fname_or_path or "").lower()
    has_lisensi = any(k in low for k in ("lisensi", "sio", "kjl", "kartu"))
    has_sertifikat = any(k in low for k in ("sertifikat", "_ser_", " ser ", "-ser-"))
    return has_lisensi and not has_sertifikat


def run_bulk_audit_check(
    raw_text: Optional[str] = None,
    file_bytes: Optional[bytes] = None,
    filename: Optional[str] = None,
    filter_jenis: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Menjalankan pemeriksaan massal daftar peserta terhadap Database Aktif (PostgreSQL)
    dan 82.989 berkas Katalog Arsip FTP Synology.
    """
    init_database()
    ftp_repo = ftp_svc.get_ftp_catalog_repository()
    # Trigger lazy inverted-index build once up front
    ftp_repo.get_summary()
    today = today_wib()
    current_year = today.year

    candidates: List[Dict[str, str]] = []
    if file_bytes:
        candidates.extend(parse_audit_excel_bytes(file_bytes, filename or "audit.xlsx", default_jenis=filter_jenis))
    if raw_text and raw_text.strip():
        candidates.extend(parse_wa_raw_text(raw_text, default_jenis=filter_jenis))

    if not candidates:
        return {
            "status": "success",
            "total": 0,
            "summary": {"ADA_AKTIF": 0, "HANYA_LISENSI_ATAU_BEDA": 0, "EXPIRED": 0, "TIDAK_ADA": 0},
            "items": [],
            "wa_report_text": "Belum ada daftar nama atau file Excel yang dimasukkan untuk diperiksa.",
        }

    # Muat data Pegawai & Sertifikasi aktif dari DB sekali saja (batch in-memory join)
    from collections import defaultdict
    from sqlalchemy.orm import joinedload
    from models import Pegawai, Sertifikasi

    db = SessionLocal()
    try:
        all_pegawai = db.query(Pegawai).filter(Pegawai.deleted_at.is_(None)).all()
        all_sert = (
            db.query(Sertifikasi)
            .join(Pegawai, Sertifikasi.id_pegawai == Pegawai.id_pegawai)
            .options(joinedload(Sertifikasi.pegawai), joinedload(Sertifikasi.master_jenis))
            .filter(Pegawai.deleted_at.is_(None), Sertifikasi.deleted_at.is_(None))
            .all()
        )

        peg_by_nid: Dict[str, Any] = {p.nid.upper(): p for p in all_pegawai if p.nid}
        peg_exact_name: Dict[str, Any] = {}
        peg_token_index: Dict[str, List[Tuple[str, Any]]] = defaultdict(list)
        for p in all_pegawai:
            if not p.nama_lengkap:
                continue
            pname_low = p.nama_lengkap.lower()
            peg_exact_name.setdefault(pname_low, p)
            for tok in re.findall(r"[a-z0-9]{2,}", pname_low):
                peg_token_index[tok].append((pname_low, p))

        sert_by_peg: Dict[int, List[Any]] = {}
        for s in all_sert:
            sert_by_peg.setdefault(s.id_pegawai, []).append(s)

        audited_items: List[Dict[str, Any]] = []
        counts = {"ADA_AKTIF": 0, "HANYA_LISENSI_ATAU_BEDA": 0, "EXPIRED": 0, "TIDAK_ADA": 0}

        for idx, cand in enumerate(candidates, start=1):
            in_nid = (cand.get("nid") or "").strip().upper()
            in_nama = (cand.get("nama") or "").strip()
            in_jenis = (cand.get("jenis") or filter_jenis or "").strip()
            in_unit = (cand.get("unit") or "").strip()
            in_vo = (cand.get("kegiatan_vo") or in_jenis or "Rekap_Audit_TDC").strip()

            # 1. Cari Pegawai di DB via hash map NID / token index nama (menggantikan O(N) linear scan)
            matched_peg = peg_by_nid.get(in_nid) if in_nid else None
            if not matched_peg and in_nama:
                low_nama = in_nama.lower()
                matched_peg = peg_exact_name.get(low_nama)
                if not matched_peg and len(low_nama) >= 4:
                    q_toks = re.findall(r"[a-z0-9]{2,}", low_nama)
                    cand_buckets = [peg_token_index.get(t, []) for t in q_toks if t in peg_token_index]
                    if cand_buckets:
                        smallest = min(cand_buckets, key=len)
                        for pname, p_obj in smallest:
                            if low_nama in pname or pname in low_nama:
                                matched_peg = p_obj
                                break

            resolved_nid = matched_peg.nid if matched_peg else in_nid
            resolved_nama = matched_peg.nama_lengkap if matched_peg else in_nama
            resolved_unit = (matched_peg.unit_kerja if matched_peg and matched_peg.unit_kerja else in_unit) or "-"

            jenis_tokens = _clean_search_tokens(in_jenis)

            # 2. Cari Sertifikasi di DB untuk pegawai tersebut
            best_db_sert = None
            has_other_db_sert = None
            if matched_peg:
                peg_serts = sert_by_peg.get(matched_peg.id_pegawai, [])
                for s in peg_serts:
                    s_text = f"{s.judul_sertifikasi or ''} {s.resource_code or ''} {s.peran_skp or ''} {(s.master_jenis.kode_sertifikasi if s.master_jenis else '')}".lower()
                    if not jenis_tokens or all(t in s_text for t in jenis_tokens) or any(t in s_text for t in jenis_tokens if len(t) >= 4):
                        if best_db_sert is None or (s.tgl_expired and best_db_sert.tgl_expired and s.tgl_expired > best_db_sert.tgl_expired):
                            best_db_sert = s
                    elif has_other_db_sert is None:
                        has_other_db_sert = s

            # 3. Cari di 82.989 berkas Katalog FTP Synology via inverted index O(log N)
            name_tokens = _clean_search_tokens(resolved_nama)
            ftp_matches: List[Dict[str, Any]] = []
            seen_paths: set = set()
            if resolved_nid:
                for fm in ftp_repo.search(nid=resolved_nid, limit=25).get("results", []):
                    fp = fm["path"]
                    if fp not in seen_paths:
                        seen_paths.add(fp)
                        ftp_matches.append(fm)
            if len(ftp_matches) < 25 and (len(name_tokens) >= 2 or (len(name_tokens) == 1 and len(name_tokens[0]) >= 5)):
                q_str = " ".join(name_tokens)
                for fm in ftp_repo.search(q=q_str, limit=25).get("results", []):
                    fp = fm["path"]
                    if fp not in seen_paths:
                        seen_paths.add(fp)
                        ftp_matches.append(fm)
                        if len(ftp_matches) >= 25:
                            break

            # Filter FTP matches berdasarkan jenis_tokens jika ada
            ftp_exact_jenis = []
            for fm in ftp_matches:
                hay = f"{fm.get('name', '')} {fm.get('folder', '')}".lower()
                if not jenis_tokens or any(jt in hay for jt in jenis_tokens):
                    ftp_exact_jenis.append(fm)

            chosen_ftp = ftp_exact_jenis[0] if ftp_exact_jenis else (ftp_matches[0] if ftp_matches else None)

            # 4. Klasifikasi 4 Status Standar Magang TDC
            status_audit = "TIDAK_ADA"
            keterangan = "Sertifikat tidak ditemukan di Database maupun di 82.989 arsip FTP Synology."
            nomor_sert = "-"
            tgl_terbit_str = "-"
            tgl_expired_str = "-"
            judul_ditemukan = in_jenis or "-"
            id_sert_db = None
            has_local_pdf = False
            ftp_path_str = chosen_ftp["path"] if chosen_ftp else "-"
            resource_code = "-"
            level_skp = "-"

            if best_db_sert is not None:
                id_sert_db = best_db_sert.id_sertifikasi
                has_local_pdf = bool(best_db_sert.id_dokumen)
                nomor_sert = best_db_sert.nomor_sertifikat or "-"
                judul_ditemukan = best_db_sert.judul_sertifikasi or in_jenis or "-"
                tgl_terbit_str = best_db_sert.tgl_terbit.isoformat() if best_db_sert.tgl_terbit else "-"
                tgl_expired_str = best_db_sert.tgl_expired.isoformat() if best_db_sert.tgl_expired else "-"
                resource_code = best_db_sert.resource_code or "-"
                level_skp = best_db_sert.level_skp or "-"

                is_exp = bool(best_db_sert.tgl_expired and best_db_sert.tgl_expired < today)
                if _is_license_only_filename(judul_ditemukan) or _is_license_only_filename(best_db_sert.file_pdf_path or ""):
                    status_audit = "HANYA_LISENSI_ATAU_BEDA"
                    keterangan = f"Tercatat sebagai Lisensi/SIO ({judul_ditemukan}), belum ada file Sertifikat induk."
                elif is_exp:
                    status_audit = "EXPIRED"
                    keterangan = f"Sertifikat sudah kedaluwarsa sejak {tgl_expired_str}."
                else:
                    status_audit = "ADA_AKTIF"
                    keterangan = f"Sertifikat aktif di Database (berlaku s/d {tgl_expired_str})."
                    if not has_local_pdf and chosen_ftp:
                        keterangan += f" Berkas fisik tersedia di FTP ({chosen_ftp['name']})."
            elif chosen_ftp is not None:
                ftp_yr = chosen_ftp.get("year")
                judul_ditemukan = chosen_ftp.get("name") or in_jenis or "-"
                if ftp_yr:
                    tgl_terbit_str = f"{ftp_yr}-01-01"
                    tgl_expired_str = f"{ftp_yr + 3}-01-01"
                if _is_license_only_filename(chosen_ftp["path"]):
                    status_audit = "HANYA_LISENSI_ATAU_BEDA"
                    keterangan = f"Di FTP hanya ditemukan berkas Lisensi/SIO: {chosen_ftp['name']}."
                elif not ftp_exact_jenis and jenis_tokens:
                    status_audit = "HANYA_LISENSI_ATAU_BEDA"
                    keterangan = f"Di FTP ditemukan sertifikat bidang/tanggal berbeda: {chosen_ftp['name']}."
                elif ftp_yr and ftp_yr + 3 < current_year:
                    status_audit = "EXPIRED"
                    keterangan = f"Arsip FTP ditemukan ({chosen_ftp['name']}, tahun {ftp_yr}) namun masa berlaku sudah habis."
                else:
                    status_audit = "ADA_AKTIF"
                    keterangan = f"Ditemukan di Katalog FTP Synology ({chosen_ftp['name']})."
            elif has_other_db_sert is not None:
                status_audit = "HANYA_LISENSI_ATAU_BEDA"
                judul_ditemukan = has_other_db_sert.judul_sertifikasi
                nomor_sert = has_other_db_sert.nomor_sertifikat or "-"
                tgl_terbit_str = has_other_db_sert.tgl_terbit.isoformat() if has_other_db_sert.tgl_terbit else "-"
                tgl_expired_str = has_other_db_sert.tgl_expired.isoformat() if has_other_db_sert.tgl_expired else "-"
                id_sert_db = has_other_db_sert.id_sertifikasi
                has_local_pdf = bool(has_other_db_sert.id_dokumen)
                keterangan = f"Pegawai terdaftar namun hanya memiliki sertifikat bidang lain: '{has_other_db_sert.judul_sertifikasi}'."

            counts[status_audit] += 1
            audited_items.append({
                "no": idx,
                "nid": resolved_nid or "-",
                "nama": resolved_nama or "-",
                "unit": resolved_unit,
                "jenis_dicari": in_jenis or "Semua Kompetensi",
                "kegiatan_vo": in_vo,
                "judul_ditemukan": judul_ditemukan,
                "nomor_sertifikat": nomor_sert,
                "resource_code": resource_code,
                "level_skp": level_skp,
                "tgl_terbit": tgl_terbit_str,
                "tgl_expired": tgl_expired_str,
                "status_audit": status_audit,
                "keterangan": keterangan,
                "ftp_path": ftp_path_str,
                "id_sertifikasi": id_sert_db,
                "has_local_pdf": has_local_pdf,
            })

        wa_text = build_wa_audit_report(audited_items, counts, filter_jenis=filter_jenis)
        return {
            "status": "success",
            "total": len(audited_items),
            "summary": counts,
            "items": audited_items,
            "wa_report_text": wa_text,
        }
    finally:
        db.close()


def build_wa_audit_report(items: List[Dict[str, Any]], counts: Dict[str, int], filter_jenis: Optional[str] = None) -> str:
    """
    Menyusun format laporan WhatsApp persis gaya pelaporan anak magang TDC di grup WA (`chat.md`).
    """
    header_topic = f" ({filter_jenis})" if filter_jenis else ""
    lines = [
        f"*LAPORAN PENGECEKAN SERTIFIKAT & ARSIP FTP TDC{header_topic}*",
        f"Total Diperiksa: *{len(items)} Personil*",
        f"[ADA & AKTIF]: *{counts.get('ADA_AKTIF', 0)}* | [HANYA LISENSI/BEDA]: *{counts.get('HANYA_LISENSI_ATAU_BEDA', 0)}* | [EXPIRED]: *{counts.get('EXPIRED', 0)}* | [TIDAK ADA]: *{counts.get('TIDAK_ADA', 0)}*",
        "",
    ]

    groups = [
        ("TIDAK_ADA", "*1. TIDAK ADA SERTIFIKAT DI DB / FTP (Ditandai Kuning di Excel):*"),
        ("HANYA_LISENSI_ATAU_BEDA", "*2. HANYA ADA LISENSI (SIO) / TANGGAL & BIDANG BERBEDA:*"),
        ("EXPIRED", "*3. SERTIFIKAT SUDAH EXPIRED:*"),
        ("ADA_AKTIF", "*4. SERTIFIKAT ADA & MASIH AKTIF:*"),
    ]

    for key, title in groups:
        subset = [it for it in items if it.get("status_audit") == key]
        if not subset:
            continue
        lines.append(title)
        for idx, it in enumerate(subset, start=1):
            nid_part = f" ({it['nid']})" if it.get("nid") and it["nid"] != "-" else ""
            unit_part = f" [{it['unit']}]" if it.get("unit") and it["unit"] != "-" else ""
            lines.append(f"{idx}. {it['nama']}{nid_part}{unit_part} — _{it['keterangan']}_")
        lines.append("")

    lines.append("_Dicek otomatis melalui Sistem Monitoring Sertifikasi & Indeks 82.989 Arsip FTP TDC PT PLN NPS._")
    return "\n".join(lines)


def export_bulk_audit_excel(items: List[Dict[str, Any]], filter_jenis: Optional[str] = None) -> bytes:
    """
    Menghasilkan file Excel (`.xlsx`) hasil audit massal secara streaming (`write_only=True`) +
    sanitasi sel formula, dengan pewarnaan baris otomatis:
    - Baris `TIDAK_ADA` -> Kuning (`#FEF08A`) sesuai kebiasaan laporan Magang TDC
    - Baris `EXPIRED` -> Merah Muda (`#FECACA`)
    - Baris `HANYA_LISENSI_ATAU_BEDA` -> Oranye Muda (`#FED7AA`)
    - Baris `ADA_AKTIF` -> Hijau Muda (`#DCFCE7`)
    Serta menyertakan Sheet 2 `Siap_Import_Monitoring` yang 100% kompatibel untuk di-import ulang.
    """
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter
    from services.import_service import CERT_MANAGER_17_HEADERS

    limited_items = list(items or [])[:MAX_EXPORT_ROWS]
    wb = Workbook(write_only=True)
    ws = wb.create_sheet(title="Hasil_Audit_FTP_DB")

    headers = [
        "No",
        "NID",
        "Nama Pegawai",
        "Unit Kerja",
        "Kompetensi Dicari",
        "Judul Kegiatan / VO",
        "Status Pemeriksaan FTP/DB",
        "Judul Sertifikat Ditemukan",
        "Nomor Sertifikat",
        "Resource Code",
        "Level SKP",
        "Tanggal Terbit",
        "Tanggal Expired",
        "Lokasi Path FTP / DB",
        "Keterangan Detail",
    ]
    col_widths = [6, 14, 24, 20, 24, 24, 24, 30, 22, 16, 14, 14, 14, 36, 38]
    for c_idx, width in enumerate(col_widths, start=1):
        ws.column_dimensions[get_column_letter(c_idx)].width = width

    header_fill = PatternFill(start_color="003366", end_color="003366", fill_type="solid")
    header_font = Font(bold=True, color="FFFFFF")
    header_align = Alignment(horizontal="center", vertical="center", wrap_text=True)
    thin_border = Border(
        left=Side(style="thin", color="CBD5E1"),
        right=Side(style="thin", color="CBD5E1"),
        top=Side(style="thin", color="CBD5E1"),
        bottom=Side(style="thin", color="CBD5E1"),
    )

    ws.append([
        make_write_only_cell(ws, h, font=header_font, fill=header_fill, alignment=header_align)
        for h in headers
    ])

    fills = {
        "TIDAK_ADA": PatternFill(start_color="FEF08A", end_color="FEF08A", fill_type="solid"),              # Kuning terang (TDC convention)
        "EXPIRED": PatternFill(start_color="FECACA", end_color="FECACA", fill_type="solid"),                # Merah muda
        "HANYA_LISENSI_ATAU_BEDA": PatternFill(start_color="FED7AA", end_color="FED7AA", fill_type="solid"), # Oranye muda
        "ADA_AKTIF": PatternFill(start_color="DCFCE7", end_color="DCFCE7", fill_type="solid"),              # Hijau muda
    }

    status_labels = {
        "TIDAK_ADA": "TIDAK ADA DI DB/FTP (KUNING)",
        "EXPIRED": "SUDAH EXPIRED",
        "HANYA_LISENSI_ATAU_BEDA": "HANYA LISENSI / BEDA TANGGAL",
        "ADA_AKTIF": "ADA & AKTIF",
    }

    ws_import = wb.create_sheet(title="Siap_Import_Monitoring")
    for c_idx in range(1, len(CERT_MANAGER_17_HEADERS) + 1):
        ws_import.column_dimensions[get_column_letter(c_idx)].width = 20
    ws_import.append([
        make_write_only_cell(ws_import, h, font=header_font, fill=header_fill, alignment=header_align)
        for h in CERT_MANAGER_17_HEADERS
    ])

    today_iso = today_wib().isoformat()
    for r_idx, it in enumerate(limited_items, start=2):
        st = it.get("status_audit") or "TIDAK_ADA"
        row_vals = [
            it.get("no", r_idx - 1),
            it.get("nid") or "-",
            it.get("nama") or "-",
            it.get("unit") or "-",
            it.get("jenis_dicari") or filter_jenis or "-",
            it.get("kegiatan_vo") or "-",
            status_labels.get(st, st),
            it.get("judul_ditemukan") or "-",
            it.get("nomor_sertifikat") or "-",
            it.get("resource_code") or "-",
            it.get("level_skp") or "-",
            it.get("tgl_terbit") or "-",
            it.get("tgl_expired") or "-",
            it.get("ftp_path") or "-",
            it.get("keterangan") or "-",
        ]
        row_fill = fills.get(st)
        ws.append([
            make_write_only_cell(ws, v, fill=row_fill, border=thin_border)
            for v in row_vals
        ])

        fname_std = f"{it.get('nid') or 'NONID'}_{re.sub(r'[^a-zA-Z0-9]+', '_', it.get('nama') or 'Pegawai')}_{re.sub(r'[^a-zA-Z0-9]+', '_', it.get('judul_ditemukan') or 'Sertifikasi')}.pdf"
        import_row = [
            r_idx - 1,
            it.get("ftp_path") if it.get("ftp_path") != "-" else fname_std,
            fname_std,
            it.get("nid") if it.get("nid") != "-" else f"NID{r_idx - 1:04d}",
            it.get("nama") or "-",
            "Pelaksana Teknik",
            it.get("unit") or "Divisi TDC",
            "Sertifikasi",
            it.get("judul_ditemukan") if it.get("judul_ditemukan") != "-" else (it.get("jenis_dicari") or "Sertifikasi Kompetensi"),
            it.get("level_skp") or "-",
            "-",
            it.get("resource_code") or "-",
            it.get("nomor_sertifikat") if it.get("nomor_sertifikat") != "-" else f"AUDIT-{r_idx - 1:04d}",
            it.get("tgl_terbit") if it.get("tgl_terbit") != "-" else today_iso,
            it.get("tgl_expired") if it.get("tgl_expired") != "-" else "",
            "VALID" if st == "ADA_AKTIF" else st,
            it.get("keterangan") or "-",
        ]
        ws_import.append(sanitize_spreadsheet_row(import_row))

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def build_bulk_audit_zip(
    items: List[Dict[str, Any]],
    group_by_vo: bool = True,
    filter_jenis: Optional[str] = None,
    current_user: Optional[Dict[str, Any]] = None,
) -> Tuple[bytes, int, int]:
    """
    Mengemas seluruh PDF dari hasil Bulk Audit / Reconcile Tagihan VO ke dalam 1 arsip `.ZIP`:
    - Batch DB fetch (`Sertifikasi.id_sertifikasi.in_(...)` + `read_dokumen_batch`) — nol N+1 query.
    - Enforced max item & cumulative ZIP payload limits.
    """
    import zipfile
    from fastapi import HTTPException
    from openpyxl import Workbook
    from models import Pegawai, Sertifikasi
    from services.dokumen_service import read_dokumen_batch
    from services.pdf_storage_service import build_download_filename, _clean_filename_part
    from services.import_service import CERT_MANAGER_17_HEADERS

    if current_user is not None and str(current_user.get("role") or "").strip().lower() not in ("admin", "staff"):
        raise HTTPException(
            status_code=403,
            detail="Akses ditolak: Hanya Admin atau Staff TDC yang dapat mengunduh paket ZIP Bulk Audit.",
        )

    item_list = list(items or [])
    if len(item_list) > MAX_BULK_ZIP_ITEMS:
        raise HTTPException(
            status_code=400,
            detail=f"Maksimal {MAX_BULK_ZIP_ITEMS} item per paket unduhan ZIP Bulk Audit.",
        )

    init_database()
    db = SessionLocal()
    try:
        cert_ids = sorted({int(it["id_sertifikasi"]) for it in item_list if it.get("id_sertifikasi")})
        sert_doc_map: Dict[int, int] = {}
        if cert_ids:
            s_rows = (
                db.query(Sertifikasi.id_sertifikasi, Sertifikasi.id_dokumen)
                .join(Pegawai, Sertifikasi.id_pegawai == Pegawai.id_pegawai)
                .filter(
                    Sertifikasi.id_sertifikasi.in_(cert_ids),
                    Pegawai.deleted_at.is_(None),
                    Sertifikasi.deleted_at.is_(None),
                )
                .all()
            )
            sert_doc_map = {int(sid): int(did) for sid, did in s_rows if did}

        docs_by_id = read_dokumen_batch(db, list(sert_doc_map.values())) if sert_doc_map else {}

        buf = io.BytesIO()
        pdf_count = 0
        total_payload_bytes = 0
        used_paths = set()

        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            combined_xlsx = export_bulk_audit_excel(item_list, filter_jenis=filter_jenis)
            total_payload_bytes += len(combined_xlsx)
            zf.writestr("Hasil_Audit_Reconcile_Kuning.xlsx", combined_xlsx)

            for idx, it in enumerate(item_list, start=1):
                nid = it.get("nid") or f"NONID{idx}"
                nama = it.get("nama") or "Pegawai"
                judul = it.get("judul_ditemukan") if it.get("judul_ditemukan") and it.get("judul_ditemukan") != "-" else (it.get("jenis_dicari") or "Sertifikasi")
                vo_folder = _clean_filename_part(it.get("kegiatan_vo") or "Tagihan_VO_TDC")
                base_pdf_name = build_download_filename(nid, nama, judul)

                id_sert = it.get("id_sertifikasi")
                doc_id = sert_doc_map.get(int(id_sert)) if id_sert else None
                doc = docs_by_id.get(doc_id) if doc_id else None
                if doc and doc.get("bytes"):
                    raw_pdf = doc["bytes"]
                    if total_payload_bytes + len(raw_pdf) > MAX_BULK_ZIP_BYTES:
                        raise HTTPException(
                            status_code=413,
                            detail="Total ukuran paket ZIP Bulk Audit melebihi batas maksimal 80 MB.",
                        )
                    arc_path = f"{vo_folder}/{base_pdf_name}" if group_by_vo else base_pdf_name
                    if arc_path in used_paths:
                        arc_path = f"{arc_path[:-4]}_{idx}.pdf"
                    used_paths.add(arc_path)
                    zf.writestr(arc_path, raw_pdf)
                    total_payload_bytes += len(raw_pdf)
                    pdf_count += 1

                # Tulis Excel Individu per peserta dengan write_only + sanitasi sel formula
                wb_ind = Workbook(write_only=True)
                ws_ind = wb_ind.create_sheet(title="Data_Sertifikasi")
                ws_ind.append(list(CERT_MANAGER_17_HEADERS))
                ws_ind.append(sanitize_spreadsheet_row([
                    1,
                    it.get("ftp_path") if it.get("ftp_path") != "-" else base_pdf_name,
                    base_pdf_name,
                    nid,
                    nama,
                    "Pelaksana Teknik",
                    it.get("unit") or "Divisi TDC",
                    "Sertifikasi",
                    judul,
                    it.get("level_skp") or "-",
                    "-",
                    it.get("resource_code") or "-",
                    it.get("nomor_sertifikat") or "-",
                    it.get("tgl_terbit") if it.get("tgl_terbit") != "-" else "",
                    it.get("tgl_expired") if it.get("tgl_expired") != "-" else "",
                    it.get("status_audit") or "TIDAK_ADA",
                    it.get("keterangan") or "-",
                ]))
                ind_buf = io.BytesIO()
                wb_ind.save(ind_buf)
                ind_bytes = ind_buf.getvalue()
                if total_payload_bytes + len(ind_bytes) > MAX_BULK_ZIP_BYTES:
                    raise HTTPException(
                        status_code=413,
                        detail="Total ukuran paket ZIP Bulk Audit melebihi batas maksimal 80 MB.",
                    )
                stem_xlsx = base_pdf_name[:-4] if base_pdf_name.lower().endswith(".pdf") else base_pdf_name
                zf.writestr(f"Excel_Per_Peserta/{stem_xlsx}.xlsx", ind_bytes)
                total_payload_bytes += len(ind_bytes)

        return buf.getvalue(), len(item_list), pdf_count
    finally:
        db.close()
