# ============================================================================
# KATEGORI        : CLI FORENSIK READ-ONLY - AUDIT KLASIFIKASI LAMPIRAN KEGIATAN
# FUNGSI          : Memindai seluruh baris aktif lampiran_kegiatan (beserta teks
#                   PDF / hasil OCR lokal), mendeteksi sertifikat nyasar, duplikat
#                   PDF yang sudah ada di DB, PDF yang hilang di pelatihan/eksternal,
#                   kartu kompetensi PPPA, bundel DJK multi-halaman, dan noise
#                   non-dokumen (KTP/foto/TTD/CV/ijazah), lalu menghasilkan manifest
#                   klasifikasi deterministik (0 mutasi DB).
# CARI            : [CARI: audit_lampiran_misclassification, lampiran manifest, OCR audit]
# TITIK UBAH UTAMA: build_manifest, _analyze_djk_bundle, _analyze_multi_person_bundle, main
# ============================================================================

"""
Skrip Forensik Read-Only (0 mutasi DB) untuk mengaudit salah klasifikasi
pada tabel `lampiran_kegiatan` dan memetakannya ke aksi target yang presisi.

Penggunaan:
    python scripts/audit_lampiran_misclassification.py --output /tmp/lampiran_manifest.json
    python scripts/audit_lampiran_misclassification.py --local-dir /path/to/lampiran_audit --output /tmp/manifest.json
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config.timeutil import now_utc_naive  # noqa: E402
from services.import_service import (  # noqa: E402
    is_boilerplate_or_junk_title,
    sanitize_cert_title,
    sanitize_penyelenggara,
)
from services.lampiran_service import is_disallowed_lampiran_kategori  # noqa: E402

# ---------------------------------------------------------------------------
# Pola Regex & Konstanta Normalisasi
# ---------------------------------------------------------------------------

_TITLE_DEGREE_RX = re.compile(
    r",?\s*\b(S\.?\s*T\.?|S\.?\s*Pd\.?|S\.?\s*Si\.?|S\.?\s*Kom\.?|S\.?\s*H\.?|S\.?\s*E\.?|"
    r"S\.?\s*Tr\.?\s*T\.?|M\.?\s*T\.?|M\.?\s*M\.?|M\.?\s*Sc\.?|Ir\.?|Dr\.?|A\.?\s*Md\.?)\b\.?",
    re.IGNORECASE,
)
_NOISE_RX = re.compile(
    r"(?:^|[\s_\-.])(pas\s*foto|pass\s*foto|tanda\s*tangan|ttd|ijazah|ktp|npwp|skck|"
    r"curriculum\s*vitae|kartu\s*keluarga|foto\s*peserta|qr\s*code)(?:$|[\s_\-.])",
    re.IGNORECASE,
)
_PURE_LAMPIRAN_FN_RX = re.compile(
    r"(?:^|[\s_\-.])(daftar\s*hadir|attendance|absensi|daftar\s*materi|daftar\s*nilai|"
    r"laporan\s*keberhasilan|laporan\s*pengelolaan|instruksi\s*kerja|job\s*desk|"
    r"job\s*deskripsi|uraian\s*jabatan|kurikulum|syllabus|materi\s*pembinaan|"
    r"pengiriman\s*sertifikasi|surat\s*keterangan\s*pengiriman|tps\s*lb3|ash\s*yard|"
    r"bagian\s*belakang)(?:$|[\s_\-.])",
    re.IGNORECASE,
)
_SERTIFIKASI_KW_RX = re.compile(
    r"(lisensi\s*k3|kartu\s*kompetensi|kartu\s*tanda\s*kewenangan|ahli\s*k3|petugas\s*k3|"
    r"operator\s*(?:dump\s*truck|bulldozer|loader|forklift|crane|boiler|k3|alat\s*berat|alat\s*besar)|"
    r"pembinaan\s*(?:dan|&)\s*sertifikasi|pembinaan\s*teknik\s*k3|pembinaan\s*teknik\s*keselamatan|"
    r"sertifikat\s*kompetensi|certificate\s*of\s*competency|certificate\s*of\s*competence|"
    r"kementerian\s*ketenagakerjaan|kemnaker|bnsp|lembaga\s*sertifikasi\s*profesi|"
    r"\blsp\b|skp\s*k3|penunjukan|penanggung\s*jawab\s*pengendalian|"
    r"pelaksana\s*(?:muda|madya|utama)|analis\s*(?:muda|madya|utama)|kualifikasi\.\d\.kitltu|"
    r"gada\s*utama|tenaga\s*kerja\s*(?:pada\s*ketinggian|bangunan\s*tinggi)|tkbt|tkpk|rigger|scaffolder|"
    r"juru\s*las|corrosion\s*inspector|ultrasonic\s*testing|asme|certified\s+i(?:n)?ternational\s+auditor)",
    re.IGNORECASE,
)
_PELATIHAN_KW_RX = re.compile(
    r"(\bpelatihan\b|\btraining\b|\bin[\s\-]*house\s*training\b|\binclass\s*training\b|"
    r"\bworkshop\b|\bseminar\b|\bwebinar\b|\bcoaching\b|\bbootcamp\b|\bdiklat\b|"
    r"\bsurat\s*tanda\s*tamat\s*pelatihan\b|certificate\s*of\s*(?:attendance|completion|accomplishment)|"
    r"penyusunan\s*hps|metrologi|hot\s*work\s*permit|iso\s*22301|three\s*lines\s*of\s*defense|"
    r"key\s*account\s*marketing|qa[\s\-]*qc\s*overhaul)",
    re.IGNORECASE,
)
_MITRA_ORG_RX = re.compile(
    r"(mitra\s*karya\s*pri(?:ma)?|\bpt\.?\s*mkp\b|prima\s*mandiri|truba|cogindo|reka\s*daya|haleyora)",
    re.IGNORECASE,
)
_MONTH_MAP = {
    "januari": 1, "january": 1, "jan": 1,
    "februari": 2, "february": 2, "feb": 2, "februar": 2, "februan": 2,
    "maret": 3, "march": 3, "mar": 3,
    "april": 4, "apr": 4,
    "mei": 5, "may": 5,
    "juni": 6, "june": 6, "jun": 6,
    "juli": 7, "july": 7, "jul": 7,
    "agustus": 8, "august": 8, "aug": 8, "agt": 8,
    "september": 9, "sep": 9, "sept": 9,
    "oktober": 10, "october": 10, "oct": 10, "okt": 10,
    "november": 11, "nov": 11, "nopember": 11,
    "desember": 12, "december": 12, "dec": 12, "des": 12,
}
_DATE_TEXT_RX = re.compile(
    r"\b(\d{1,2})\s+(januari|january|jan|februari|february|februar|februan|feb|maret|march|mar|april|apr|"
    r"mei|may|juni|june|jun|juli|july|jul|agustus|august|aug|agt|september|sep|sept|"
    r"oktober|october|oct|okt|november|nov|nopember|desember|december|dec|des)\s+(20\d{2})\b",
    re.IGNORECASE,
)
_DATE_EN_RX = re.compile(
    r"\b(january|february|march|april|may|june|july|august|september|october|november|december)\s+"
    r"(\d{1,2})(?:st|nd|rd|th)?(?:\s*[-–]\s*\d{1,2}(?:st|nd|rd|th)?)?,?\s+(20\d{2})\b",
    re.IGNORECASE,
)
_DATE_SLASH_RX = re.compile(r"\b(\d{2})/(\d{2})/(20\d{2})\b")

_DJK_NUM_RX = re.compile(
    r"\b(\d{3,5}[\.\s]\d[\.\s]\d{2}[\.\s][A-Z0-9.\s]{4,18}[\.\s]20[12]\d|\d{4,6}[\.\s]\d[\.\s]20[12]\d)\b",
    re.IGNORECASE,
)
_CERT_NUM_CAND_RX = re.compile(
    r"\b([0-9]{1,6}/[A-Z0-9.\-]{2,}(?:/[A-Z0-9.\-]{1,})+|[A-Z]{2,5}/[A-Z0-9.\-]+(?:/[A-Z0-9.\-]+){2,}|"
    r"[A-Z0-9]{5,6}\s+\d{4}(?:\.\d+)?\s+\d\s+\d{5,9}\s+20[12]\d|"
    r"Ser\.?\s*[0-9]+/[A-Z0-9\-]+/[IVX]+/20\d{2})\b",
    re.IGNORECASE,
)
_REGULATION_NUM_RX = re.compile(
    r"^(?:0?9/MEN|186/MEN|PER\.?\s*\d+/MEN|\d+/MEN/|LT/PAA/[IVX]+/\d{4}$|\d{2}/\d{2}/20\d{2}$)",
    re.IGNORECASE,
)
_NID_PREFIX_RX = re.compile(r"^([0-9]{6,}[A-Z]{1,4})_", re.IGNORECASE)
_PS_NUM_RX = re.compile(r"(P[S5]\s*/\s*\d+\s*/\s*SKP\s*/\s*\d{4})", re.IGNORECASE)

# Alias nama khusus yang terverifikasi 100% dari OCR/typo filename -> nama kanonik pegawai
_VERIFIED_NAME_ALIASES: Dict[str, str] = {
    "tony lrawan": "tony irawan",
    "yulianto nur andika": "yuliyanto nur andika",
    "i gede deny agatstya sakti": "i gede deny agastya sakti",
    "muharmansyah a n": "muharmansyah adi nugroho",
    "m zemmy isnugroho": "muhammad zemmy isnugroho",
    "tumpal pangihutan s": "tumpal pangihutan sianturi",
}


def norm_ws(s: Any) -> str:
    return re.sub(r"\s+", " ", str(s or "")).strip()


def norm_text(s: Any) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(s or "").lower()).strip()


def norm_name(s: Any) -> str:
    cleaned = _TITLE_DEGREE_RX.sub("", str(s or ""))
    nn = re.sub(r"[^a-z0-9]+", " ", cleaned.lower()).strip()
    return _VERIFIED_NAME_ALIASES.get(nn, nn)


def ocr_num_norm(s: Any) -> str:
    up = re.sub(r"[^A-Z0-9]+", "", str(s or "").upper())
    return up.translate(str.maketrans({"O": "0", "I": "1", "L": "1", "S": "5", "Z": "2", "B": "8"}))


def _title_similar(a: str, b: str) -> bool:
    stop = {"dan", "di", "ke", "dari", "pada", "the", "of", "and", "in", "for", "bagian", "2", "3", "4", "pt", "ri"}
    wa = set(norm_text(a).split()) - stop
    wb = set(norm_text(b).split()) - stop
    if not wa or not wb:
        return False
    inter = len(wa & wb)
    return inter >= min(2, len(wa), len(wb)) and (inter / max(1, min(len(wa), len(wb)))) >= 0.45


def _parse_dates_from_text(
    text: str,
    fallback_year: Optional[int],
    *,
    cert_numbers: Sequence[str] = (),
) -> Tuple[Optional[date], Optional[date], int]:
    """Ekstrak (tgl_terbit, tgl_expired, tahun) dari teks OCR/PDF dengan fallback tahun aman."""
    found: List[date] = []
    for m in _DATE_TEXT_RX.finditer(text or ""):
        try:
            d, mo, y = int(m.group(1)), _MONTH_MAP[m.group(2).lower()], int(m.group(3))
            found.append(date(y, mo, d))
        except ValueError:
            pass
    for m in _DATE_EN_RX.finditer(text or ""):
        try:
            mo, d, y = _MONTH_MAP[m.group(1).lower()], int(m.group(2)), int(m.group(3))
            found.append(date(y, mo, d))
        except ValueError:
            pass
    for m in _DATE_SLASH_RX.finditer(text or ""):
        try:
            d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
            found.append(date(y, mo, d))
        except ValueError:
            pass

    cur_yr = now_utc_naive().year
    # Cek tahun dari nomor sertifikat DJK/BNSP (akhiran .2022 / /2024)
    num_years: List[int] = []
    for cn in cert_numbers:
        m_ny = re.search(r"(?:^|[.\s/])(20[12]\d)$", cn.strip())
        if m_ny:
            ny = int(m_ny.group(1))
            if 2005 <= ny <= cur_yr + 1:
                num_years.append(ny)

    # Buang tanggal akreditasi menteri lama (2017/2022) jika baris teksnya mengandung 'akreditasi'
    non_accred_dates: List[date] = []
    for dt in found:
        if dt in (date(2017, 8, 22), date(2022, 9, 8)) and "akreditasi" in (text or "").lower():
            continue
        non_accred_dates.append(dt)
    cand_dates = non_accred_dates or found

    issue_candidates = sorted({dt for dt in cand_dates if 2005 <= dt.year <= cur_yr + 1})
    future_candidates = sorted({dt for dt in cand_dates if dt.year > cur_yr + 1})

    tgl_terbit: Optional[date] = issue_candidates[-1] if issue_candidates else None
    tgl_expired: Optional[date] = future_candidates[-1] if future_candidates else None

    if tgl_terbit and len(issue_candidates) >= 2:
        for i, dt_a in enumerate(issue_candidates):
            for dt_b in issue_candidates[i + 1 :]:
                diff_yr = (dt_b - dt_a).days / 365.25
                if 2.8 <= diff_yr <= 5.2 and dt_a.year >= 2015:
                    tgl_terbit = dt_a
                    tgl_expired = dt_b
                    break

    if tgl_terbit is None and tgl_expired is not None:
        try:
            tgl_terbit = tgl_expired.replace(year=tgl_expired.year - 3)
        except ValueError:
            tgl_terbit = date(tgl_expired.year - 3, tgl_expired.month, min(28, tgl_expired.day))

    yr = tgl_terbit.year if tgl_terbit else None
    if num_years and (yr is None or yr not in num_years):
        yr = max(num_years)
        if tgl_terbit is None or tgl_terbit.year != yr:
            tgl_terbit = date(yr, 1, 1)
    if yr is None and fallback_year and 1995 <= int(fallback_year) <= cur_yr + 1:
        yr = int(fallback_year)
    if yr is None:
        m_yr = re.findall(r"\b(20[012]\d)\b", text or "")
        valid_yrs = [int(y) for y in m_yr if 2005 <= int(y) <= cur_yr + 1]
        if valid_yrs:
            yr = max(valid_yrs)
    if yr is None:
        yr = cur_yr
    if tgl_terbit is None:
        tgl_terbit = date(yr, 1, 1)
    return tgl_terbit, tgl_expired, yr


def _detect_penyelenggara(text: str, *, fallback_doc_kind: str) -> str:
    tl = (text or "").lower()
    if "kementerian ketenagakerjaan" in tl or "binwasnaker" in tl or "kemnaker" in tl:
        return "Kementerian Ketenagakerjaan RI"
    if "sertifikasi kompetensi pembangkitan tenaga listrik" in tl or "pt skp" in tl or "pt. skp" in tl or "ptskp.id" in tl:
        return "PT. SKP Tenaga Listrik"
    if "lingkungan kehutanan" in tl:
        return "BNSP / LSP Lingkungan Kehutanan"
    if "bnsp" in tl or "badan nasional sertifikasi profesi" in tl:
        return "BNSP"
    if "sinergi solusi indonesia" in tl:
        return "PT Sinergi Solusi Indonesia"
    if "samudra karya mustika" in tl:
        return "PT Samudra Karya Mustika"
    if "patrarijaya" in tl:
        return "PT Patrarijaya Utama"
    if "bsi training academy" in tl or "british standards institution" in tl:
        return "BSI Training Academy"
    if "crms" in tl:
        return "CRMS Indonesia"
    if "pearson" in tl or "pjb academy" in tl:
        return "PT PJB Academy"
    if "primaindo" in tl:
        return "Primaindo"
    if "empu agung sakti" in tl:
        return "Empu Agung Sakti Academy"
    if "intan cahaya mandiri" in tl:
        return "PT Intan Cahaya Mandiri"
    if fallback_doc_kind == "SERTIFIKASI":
        return "Kementerian Ketenagakerjaan RI"
    return "PT PLN Nusantara Power Services"


def _extract_cert_numbers(text: str) -> List[str]:
    nums: List[str] = []
    for rx in (_DJK_NUM_RX, _CERT_NUM_CAND_RX):
        for m in rx.findall(text or ""):
            val = norm_ws(m)
            if _REGULATION_NUM_RX.match(val):
                continue
            if len(ocr_num_norm(val)) >= 6 and val not in nums:
                nums.append(val)
    return nums


def _detect_doc_kind(filename: str, text: str, raw_kategori: str) -> str:
    combined = f"{filename}\n{text}"
    if _SERTIFIKASI_KW_RX.search(combined):
        if re.search(r"(certificate\s+of\s+(attendance|accomplishment)|\bseminar\b|\bwebinar\b|\bworkshop\b)", combined, re.I):
            if not re.search(r"(lisensi|kemnaker|ketenagakerjaan|bnsp|kualifikasi\.\d|gada\s+utama|asme)", combined, re.I):
                return "PELATIHAN"
        return "SERTIFIKASI"
    if _PELATIHAN_KW_RX.search(combined):
        return "PELATIHAN"
    if "SERTIFIKASI" in (raw_kategori or "").upper():
        return "SERTIFIKASI"
    return "PELATIHAN"


def _clean_title_from_filename(
    filename: str,
    holder_name: str,
    *,
    doc_kind: str,
    text: str,
) -> str:
    stem = re.sub(r"(?i)\.pdf$", "", filename or "").strip()
    stem = re.sub(
        r"\s*[-_]\s*bagian\s*(\d+)$",
        lambda m: f" Bagian {m.group(1)}",
        stem,
        flags=re.I,
    )

    m_nid = _NID_PREFIX_RX.match(stem)
    if m_nid:
        parts = stem.split("_", 2)
        cand = parts[2] if len(parts) >= 3 else stem
    elif "_" in stem:
        cand = stem.split("_", 1)[1]
    elif " - " in stem:
        cand = stem.split(" - ", 1)[1]
    else:
        cand = stem
        if holder_name:
            hn_rx = re.compile(r"^\s*" + re.escape(holder_name) + r"[\s\-_:]+", re.I)
            cand = hn_rx.sub("", cand).strip() or cand

    cand = cand.replace("_", " ").strip()
    m_djk = re.match(
        r"^(PELAKSANA\s+(?:MUDA|MADYA|UTAMA)|ANALIS\s+(?:MUDA|MADYA|UTAMA)|TEKNISI\s+\w+)\s+(.+)$",
        cand,
        re.I,
    )
    if m_djk:
        cand = f"{m_djk.group(1).upper()} - {m_djk.group(2).strip()}"

    sanitized, err = sanitize_cert_title(cand, file_asal=filename, nama_pegawai=holder_name)
    if not err and not is_boilerplate_or_junk_title(sanitized, nama_pegawai=holder_name):
        return sanitized[:200]

    tl = (text or "").lower()
    if "operator dump truck" in tl:
        return "Lisensi K3 Operator Dump Truck"
    if "operator loader" in tl:
        return "Lisensi K3 Operator Loader"
    if "operator bulldozer" in tl:
        return "Lisensi K3 Operator Bulldozer"
    if "petugas peran kebakaran" in tl:
        return "Lisensi K3 Petugas Peran Kebakaran"
    return (cand or ("Sertifikasi Kompetensi" if doc_kind == "SERTIFIKASI" else "Pelatihan Teknis"))[:200]


def _extract_holder_from_filename(
    filename: str,
    *,
    sorted_peg_names: Sequence[Tuple[str, Any]],
    text: str,
) -> Tuple[Optional[str], str]:
    stem = re.sub(r"(?i)\.pdf$", "", filename or "").strip()
    m_nid = _NID_PREFIX_RX.match(stem)
    if m_nid:
        parts = stem.split("_", 2)
        return m_nid.group(1).upper(), norm_ws(parts[1] if len(parts) >= 2 else "")

    if "_" in stem:
        left = norm_ws(stem.split("_", 1)[0])
        if left and not re.match(r"^\d{6,}$", left):
            return None, left
    if " - " in stem:
        left = norm_ws(stem.split(" - ", 1)[0])
        if left:
            return None, left

    stem_norm = norm_name(stem)
    for pn, p in sorted_peg_names:
        if stem_norm == pn or stem_norm.startswith(pn + " "):
            return None, p[2]

    m_split = re.split(r"\s+(?:TEKNIK\s+DAN\s+METODE|GADA\s+UTAMA|ASMEPTC|CERTIFIED)\b", stem, maxsplit=1, flags=re.I)
    if len(m_split) >= 2 and len(m_split[0].strip()) >= 4:
        return None, norm_ws(m_split[0])

    for rx in (
        re.compile(r"\b1\.\s+([A-Z][A-Za-z.\'\s]{2,40})"),
        re.compile(r"(?:Diberikan\s+[Kk]epada|Given\s+[Tt]o)\s*[:\n\r]+\s*([A-Z][A-Za-z.\'\s]{2,40})"),
        re.compile(r"certify\s+that\s+([A-Z][A-Za-z.\'\s]{2,40})\s+has\s+", re.I),
    ):
        m = rx.search(text or "")
        if m:
            return None, norm_ws(m.group(1).splitlines()[0])

    return None, norm_ws(stem[:60])


# ---------------------------------------------------------------------------
# Engine Audit & Pembuatan Manifest
# ---------------------------------------------------------------------------

def _load_db_snapshot_from_session(db) -> Dict[str, Any]:
    from sqlalchemy import text

    rows = db.execute(
        text(
            """
            SELECT l.id_lampiran, l.kategori_lampiran, l.tahun, l.jumlah_halaman, l.nama_file_asli,
                   l.subfolder_ftp, l.path_ftp_asli, l.keterangan, l.sha256, l.id_dokumen, l.created_at
            FROM lampiran_kegiatan l
            WHERE l.deleted_at IS NULL
            ORDER BY l.id_lampiran
            """
        )
    ).fetchall()
    meta = [
        {
            "id_lampiran": r[0], "kategori_lampiran": r[1], "tahun": r[2],
            "jumlah_halaman": r[3], "nama_file_asli": r[4], "subfolder_ftp": r[5],
            "path_ftp_asli": r[6], "keterangan": r[7], "sha256": r[8],
            "id_dokumen": r[9], "created_at": str(r[10]) if r[10] else None,
        }
        for r in rows
    ]
    is_sqlite = db.bind.dialect.name == "sqlite"
    db_idx = {
        "pegawai": [list(r) for r in db.execute(text("SELECT id_pegawai, nid, nama_lengkap, unit_kerja, direktorat, deleted_at IS NOT NULL FROM pegawai")).fetchall()],
        "sertifikasi": [list(r) for r in db.execute(text("SELECT s.id_sertifikasi, s.id_pegawai, s.nomor_sertifikat, s.judul_sertifikasi, s.tahun_sertifikasi, s.tgl_terbit, s.tgl_expired, s.id_dokumen, m.lembaga_penerbit FROM sertifikasi s LEFT JOIN master_jenis_sertifikasi m ON m.id_jenis_sertifikasi=s.id_jenis_sertifikasi WHERE s.deleted_at IS NULL")).fetchall()],
        "pelatihan": [list(r) for r in db.execute(text("SELECT id_pelatihan, id_pegawai, judul_pelatihan, penyelenggara, tahun_pelaksanaan, nomor_sertifikat, id_dokumen FROM pelatihan WHERE deleted_at IS NULL")).fetchall()],
        "sertifikat_eksternal": [list(r) for r in db.execute(text("SELECT id_sertifikat_eksternal, nomor_sertifikat, nama_peserta, nid, instansi, judul_pelatihan, penyelenggara, COALESCE(CAST(strftime('%Y', tgl_terbit) AS INTEGER), 0), tgl_terbit, tgl_expired, masa_berlaku_tahun, id_dokumen, source_origin FROM sertifikat_eksternal WHERE deleted_at IS NULL")).fetchall()]
        if is_sqlite
        else [list(r) for r in db.execute(text("SELECT id_sertifikat_eksternal, nomor_sertifikat, nama_peserta, nid, instansi, judul_pelatihan, penyelenggara, EXTRACT(YEAR FROM tgl_terbit)::int, tgl_terbit::text, tgl_expired::text, masa_berlaku_tahun, id_dokumen, source_origin FROM sertifikat_eksternal WHERE deleted_at IS NULL")).fetchall()],
        "dokumen_sha": [list(r) for r in db.execute(text("SELECT id_dokumen, kategori, ref_id, sha256 FROM dokumen")).fetchall()],
    }
    riwayat = [list(r) for r in db.execute(text("SELECT id_riwayat, id_sertifikasi_asal, id_pegawai, nomor_sertifikat_lama, judul_sertifikasi_lama, tahun_sertifikasi_lama, id_dokumen FROM riwayat_sertifikasi")).fetchall()]
    return {"meta": meta, "db_idx": db_idx, "riwayat": riwayat}


def _extract_pages_from_session(db, id_dokumen: Optional[int], max_pages: Optional[int] = None) -> List[Dict[str, Any]]:
    if not id_dokumen:
        return []
    from services.dokumen_service import _import_pymupdf, read_dokumen

    pymupdf = _import_pymupdf()
    if pymupdf is None:
        return []
    res = read_dokumen(db, id_dokumen, prefer_presigned=False)
    raw = res.get("bytes") if res else None
    if not raw:
        return []
    doc = pymupdf.open(stream=raw, filetype="pdf")
    try:
        limit = doc.page_count if max_pages is None else min(max_pages, doc.page_count)
        return [{"page": i + 1, "source": "text", "text": (doc[i].get_text("text") or "").strip()} for i in range(limit)]
    finally:
        doc.close()


def _build_indexes(db_idx: Dict[str, Any], riwayat: List[Any]) -> Dict[str, Any]:
    peg_by_id = {int(p[0]): p for p in db_idx["pegawai"]}
    peg_active_by_nid = {
        str(p[1]).strip().upper(): p
        for p in db_idx["pegawai"]
        if not p[5] and p[1] and not str(p[1]).upper().startswith("NON-NID")
    }
    peg_active_by_name = defaultdict(list)
    peg_active_list = []
    for p in db_idx["pegawai"]:
        if not p[5] and not str(p[1] or "").upper().startswith("NON-NID"):
            peg_active_by_name[norm_name(p[2])].append(p)
            peg_active_list.append(p)
    sorted_peg_names = sorted(
        [(norm_name(p[2]), p) for p in peg_active_list if len(norm_name(p[2]).split()) >= 2],
        key=lambda x: -len(x[0]),
    )

    doc_sha = defaultdict(list)
    for did, kat, ref_id, sha in db_idx["dokumen_sha"]:
        if kat != "lampiran_kegiatan" and sha:
            doc_sha[sha].append({"id_dokumen": int(did), "kategori": kat, "ref_id": int(ref_id)})

    sert_by_num, sert_by_pid, sert_by_name = defaultdict(list), defaultdict(list), defaultdict(list)
    for s in db_idx["sertifikasi"]:
        p = peg_by_id.get(int(s[1]))
        if not p or p[5]:
            continue
        nn = ocr_num_norm(s[2])
        if len(nn) >= 6:
            sert_by_num[nn].append((s, p))
        sert_by_pid[int(s[1])].append((s, p))
        sert_by_name[norm_name(p[2])].append((s, p))

    riw_by_num, riw_by_name = defaultdict(list), defaultdict(list)
    for r in riwayat:
        p = peg_by_id.get(int(r[2]))
        if not p or p[5]:
            continue
        nn = ocr_num_norm(r[3])
        if len(nn) >= 6:
            riw_by_num[nn].append((r, p))
        riw_by_name[norm_name(p[2])].append((r, p))

    pel_by_pid, pel_by_name = defaultdict(list), defaultdict(list)
    for pl in db_idx["pelatihan"]:
        p = peg_by_id.get(int(pl[1]))
        if not p or p[5]:
            continue
        pel_by_pid[int(pl[1])].append((pl, p))
        pel_by_name[norm_name(p[2])].append((pl, p))

    ext_by_num, ext_by_name = defaultdict(list), defaultdict(list)
    for e in db_idx["sertifikat_eksternal"]:
        nn = ocr_num_norm(e[1])
        if len(nn) >= 6:
            ext_by_num[nn].append(e)
        ext_by_name[norm_name(e[2])].append(e)

    djk_prefix_year = defaultdict(list)
    for k in list(sert_by_num.keys()) + list(riw_by_num.keys()) + list(ext_by_num.keys()):
        if len(k) >= 10 and k[-4:].isdigit():
            djk_prefix_year[(k[:4], k[-4:])].append(k)

    return {
        "peg_by_id": peg_by_id,
        "peg_active_by_nid": peg_active_by_nid,
        "peg_active_by_name": peg_active_by_name,
        "sorted_peg_names": sorted_peg_names,
        "doc_sha": doc_sha,
        "sert_by_num": sert_by_num,
        "sert_by_pid": sert_by_pid,
        "sert_by_name": sert_by_name,
        "riw_by_num": riw_by_num,
        "riw_by_name": riw_by_name,
        "pel_by_pid": pel_by_pid,
        "pel_by_name": pel_by_name,
        "ext_by_num": ext_by_num,
        "ext_by_name": ext_by_name,
        "djk_prefix_year": djk_prefix_year,
    }


def _find_djk_bundle_cover_end(pages: List[Dict[str, Any]]) -> Optional[int]:
    """Kembalikan jumlah halaman cover+rekap di awal bundel DJK (1-indexed end), atau None jika bukan bundel DJK."""
    if len(pages) < 10:
        return None
    full_head = "\n".join(p["text"].lower() for p in pages[:4])
    has_djk_back = any(
        any(w in p["text"].lower() for w in ("rincian unit kompetensi", "units of competency", "details for units", "kompetensi inti"))
        for p in pages
    )
    if not has_djk_back:
        return None
    first_back = next(
        (i for i, p in enumerate(pages) if any(w in p["text"].lower() for w in ("rincian unit kompetensi", "units of competency", "details for units", "kompetensi inti"))),
        None,
    )
    if first_back is None or first_back < 2:
        return None
    if not re.search(r"(surat\s+pengantar|penerb[ri]tan\s+sertifika|lampiran\s+surat|checklist|skp\s+tenaga\s+listrik)", full_head):
        return None
    return max(1, first_back - 1)


def _match_existing_record(
    *,
    nid: Optional[str],
    holder_name: str,
    judul: str,
    tahun: Optional[int],
    cert_numbers: Sequence[str],
    idx: Dict[str, Any],
) -> Optional[Dict[str, Any]]:
    for raw_num in cert_numbers:
        nn = ocr_num_norm(raw_num)
        if not nn:
            continue
        if nn in idx["sert_by_num"]:
            s, _ = idx["sert_by_num"][nn][0]
            return {"table": "sertifikasi", "record_id": int(s[0]), "id_dokumen": s[7], "reason": f"NUMBER_MATCH:{raw_num}"}
        if nn in idx["ext_by_num"]:
            cands = sorted(idx["ext_by_num"][nn], key=lambda x: (0 if x[11] is None else 1, int(x[0])))
            e = cands[0]
            return {"table": "sertifikat_eksternal", "record_id": int(e[0]), "id_dokumen": e[11], "reason": f"NUMBER_MATCH:{raw_num}"}
        if nn in idx["riw_by_num"]:
            r, _ = idx["riw_by_num"][nn][0]
            return {"table": "riwayat_sertifikasi", "record_id": int(r[0]), "id_dokumen": r[6], "reason": f"NUMBER_MATCH:{raw_num}"}

    nm = norm_name(holder_name)
    if nid and nid.upper() in idx["peg_active_by_nid"]:
        pid = int(idx["peg_active_by_nid"][nid.upper()][0])
        for pl, _ in idx["pel_by_pid"].get(pid, []):
            if (tahun is None or int(pl[4]) == int(tahun)) and _title_similar(judul, pl[2]):
                return {"table": "pelatihan", "record_id": int(pl[0]), "id_dokumen": pl[6], "reason": "NID_PELATIHAN_MATCH"}
        for s, _ in idx["sert_by_pid"].get(pid, []):
            if (tahun is None or int(s[4]) == int(tahun)) and _title_similar(judul, s[3]):
                return {"table": "sertifikasi", "record_id": int(s[0]), "id_dokumen": s[7], "reason": "NID_SERTIFIKASI_MATCH"}

    ext_cands = idx["ext_by_name"].get(nm, [])
    if ext_cands:
        same_yr = [e for e in ext_cands if tahun is None or int(e[7] or 0) == int(tahun)]
        sim_same = [e for e in same_yr if _title_similar(judul, e[5])]
        if sim_same:
            best = sorted(sim_same, key=lambda x: (0 if x[11] is None else 1, int(x[0])))[0]
            return {"table": "sertifikat_eksternal", "record_id": int(best[0]), "id_dokumen": best[11], "reason": "EXT_NAME_YEAR_TITLE_MATCH"}
        no_pdf_same = [e for e in same_yr if e[11] is None]
        if len(no_pdf_same) == 1 and len(same_yr) == 1:
            e = no_pdf_same[0]
            return {"table": "sertifikat_eksternal", "record_id": int(e[0]), "id_dokumen": None, "reason": "EXT_SINGLE_YEAR_NO_PDF_MATCH"}

    for s, _ in idx["sert_by_name"].get(nm, []):
        if (tahun is None or int(s[4]) == int(tahun)) and _title_similar(judul, s[3]):
            return {"table": "sertifikasi", "record_id": int(s[0]), "id_dokumen": s[7], "reason": "INTERNAL_SERT_NAME_YEAR_TITLE"}
    for pl, _ in idx["pel_by_name"].get(nm, []):
        if (tahun is None or int(pl[4]) == int(tahun)) and _title_similar(judul, pl[2]):
            return {"table": "pelatihan", "record_id": int(pl[0]), "id_dokumen": pl[6], "reason": "INTERNAL_PEL_NAME_YEAR_TITLE"}

    return None


def _resolve_target_pegawai(
    *,
    nid: Optional[str],
    holder_name: str,
    ocr_text: str,
    idx: Dict[str, Any],
) -> Optional[Dict[str, Any]]:
    if nid and nid.upper() in idx["peg_active_by_nid"]:
        p = idx["peg_active_by_nid"][nid.upper()]
        return {"id_pegawai": int(p[0]), "nid": p[1], "nama_lengkap": p[2], "unit_kerja": p[3]}

    if _MITRA_ORG_RX.search(ocr_text or ""):
        return None

    nm = norm_name(holder_name)
    if not nm or len(nm.split()) < 2:
        return None
    hits = idx["peg_active_by_name"].get(nm, [])
    if len(hits) == 1:
        p = hits[0]
        return {"id_pegawai": int(p[0]), "nid": p[1], "nama_lengkap": p[2], "unit_kerja": p[3]}
    return None


def _clean_lampiran_category(filename: str, text: str, orig_cat: str) -> str:
    fnl = (filename or "").lower()
    tl = (text or "").lower()
    if "daftar hadir" in tl or "attendance" in tl or "absensi" in fnl or fnl.startswith("27082019"):
        return "Lampiran (Daftar Hadir)"
    if (
        "surat pengantar" in tl
        or "penerbitan sertifikat" in tl
        or "penerb" in tl and "sertifika" in tl
        or "pengiriman sertifikat" in tl
        or "surat keterangan pengiriman" in tl
        or fnl in ("pjb.pdf", "skp.pdf", "skp_dup2.pdf", "skp_dup3.pdf")
        or "pengiriman sertifikasi" in fnl
    ):
        return "Surat Pengantar / Daftar Rekap"
    if "daftar nilai" in tl or "daftar nilati" in tl or ("lampiran" in fnl and "brevet" in fnl):
        return "Lampiran (Daftar Nilai / Transkrip)"
    if "instruksi kerja" in tl or fnl.startswith("ik") or "tps lb3" in fnl:
        return "Lampiran (Instruksi Kerja / SOP)"
    if "uraian jabatan" in tl or "job desk" in fnl:
        return "Lampiran (Job Deskripsi)"
    if "laporan keberhasilan" in tl or "laporan pengelolaan" in tl or "ash yard" in tl or fnl.startswith("laporan "):
        return "Lampiran (Laporan & Dokumentasi)"
    if "kurikulum" in tl or "kurikulum" in fnl or "daftar materi" in tl or "daftar materi" in fnl:
        return "Lampiran (Kurikulum / Materi)"
    if "capacity building" in tl:
        return "Lampiran (Materi Presentasi)"
    if "pengujian kwalifikasi juru las" in tl or "welder qualification test report" in tl or "bagian belakang" in fnl:
        return "Halaman Belakang / Materi"
    if not is_disallowed_lampiran_kategori(orig_cat) and orig_cat not in ("Lampiran Kegiatan", ""):
        return orig_cat
    return "Lampiran Kegiatan"


def _analyze_djk_bundle(
    it: Dict[str, Any],
    pages: List[Dict[str, Any]],
    cover_end: int,
    idx: Dict[str, Any],
    seen_ps_covers: Set[str],
) -> Dict[str, Any]:
    lid = int(it["id_lampiran"])
    cover_txt = "\n".join(p["text"] for p in pages[:cover_end])
    m_ps = _PS_NUM_RX.search(cover_txt)
    ps_key = re.sub(r"\s+", "", m_ps.group(1).upper()).replace("P5/", "PS/") if m_ps else ""
    _, _, cover_year = _parse_dates_from_text(cover_txt, it.get("tahun"))

    cert_pairs: List[Dict[str, Any]] = []
    for pi in range(cover_end, len(pages), 2):
        f_txt = pages[pi]["text"]
        b_txt = pages[pi + 1]["text"] if pi + 1 < len(pages) else ""
        comb = f_txt + "\n" + b_txt
        nums = _extract_cert_numbers(comb)
        matched_db = False
        for num in nums:
            nn = ocr_num_norm(num)
            if nn in idx["sert_by_num"] or nn in idx["riw_by_num"] or nn in idx["ext_by_num"]:
                matched_db = True
                break
            if len(nn) >= 10 and (nn[:4], nn[-4:]) in idx["djk_prefix_year"]:
                matched_db = True
                break

        m_name = re.search(r"Nama\s*(?:\(Name\))?\s*[:\-+]+\s*([A-Z][A-Za-z.\'\s]{2,45})", f_txt)
        if not m_name:
            m_name = re.search(r"(?:Diberikan\s+kepada|Given\s+to)\s*[:\n\r]+\s*([A-Z][A-Za-z.\'\s]{2,45})", f_txt, re.I)
        holder = norm_ws(m_name.group(1).splitlines()[0]) if m_name else ""
        m_desc = re.search(r"Deskripsi\s+Jabatan[^\n:]*[:\-]+\s*(.+)", f_txt, re.I)
        m_jab = re.search(r"Jabatan/Profesi[^\n:]*[:\-+*]+\s*(.+)", f_txt, re.I)
        m_lvl = re.search(r"KUALIFIKASI\.?\s*(\d)", f_txt, re.I)
        lvl_int = int(m_lvl.group(1)) if m_lvl else 1
        lvl_map = {1: "PELAKSANA MUDA", 2: "PELAKSANA MADYA", 3: "PELAKSANA UTAMA", 4: "ANALIS MUDA", 5: "ANALIS MADYA", 6: "ANALIS UTAMA"}
        lvl_name = lvl_map.get(lvl_int, "PELAKSANA")
        desc = norm_ws(m_desc.group(1)) if m_desc else (norm_ws(m_jab.group(1)) if m_jab else "Kompetensi Ketenagalistrikan")
        judul = f"{lvl_name} - {desc} (Level {lvl_int})"[:200]
        tgl_terbit, tgl_expired, yr = _parse_dates_from_text(comb, cover_year, cert_numbers=nums)
        if not tgl_expired:
            try:
                tgl_expired = tgl_terbit.replace(year=tgl_terbit.year + 3)
            except ValueError:
                tgl_expired = date(tgl_terbit.year + 3, tgl_terbit.month, 28)

        if not matched_db and holder:
            hn = norm_name(holder)
            for s, _ in idx["sert_by_name"].get(hn, []):
                if abs(int(s[4]) - int(yr)) <= 1 and _title_similar(judul, s[3]):
                    matched_db = True
                    break
            if not matched_db:
                for r, _ in idx["riw_by_name"].get(hn, []):
                    if abs(int(r[5]) - int(yr)) <= 1 and _title_similar(judul, r[4]):
                        matched_db = True
                        break
            if not matched_db:
                for e in idx["ext_by_name"].get(hn, []):
                    if abs(int(e[7] or 0) - int(yr)) <= 1 and _title_similar(judul, e[5]):
                        matched_db = True
                        break

        pair_entry: Dict[str, Any] = {
            "front_page": pi + 1,
            "back_page": (pi + 2) if pi + 1 < len(pages) else (pi + 1),
            "already_in_db": bool(matched_db),
        }
        if not matched_db:
            peg = _resolve_target_pegawai(nid=None, holder_name=holder, ocr_text=comb, idx=idx)
            pair_entry.update({
                "holder_name": holder,
                "nomor_sertifikat": nums[0] if nums else f"DJK-{lid}-P{pi+1}",
                "judul": judul,
                "penyelenggara": "PT. SKP Tenaga Listrik",
                "tgl_terbit": tgl_terbit.isoformat(),
                "tgl_expired": tgl_expired.isoformat(),
                "tahun": yr,
                "target_scope": "INTERNAL" if peg else "EKSTERNAL",
                "target_pegawai": peg,
            })
        cert_pairs.append(pair_entry)

    dup_cover = bool(ps_key and ps_key in seen_ps_covers)
    if ps_key:
        seen_ps_covers.add(ps_key)

    return {
        "id_lampiran": lid,
        "bucket": "TRIM_DJK_BUNDLE",
        "orig_kategori": it["kategori_lampiran"],
        "nama_file_asli": it["nama_file_asli"],
        "jumlah_halaman": len(pages),
        "keep_pages": list(range(1, cover_end + 1)),
        "ps_number": ps_key or None,
        "duplicate_cover_of_existing": dup_cover,
        "new_kategori": "Surat Pengantar / Daftar Rekap",
        "new_tahun": cover_year,
        "new_subfolder_ftp": f"{cover_year}/!DJK {cover_year}/{Path(it['nama_file_asli']).stem[:60]}" if cover_year else it["subfolder_ftp"],
        "cert_pairs_total": len(cert_pairs),
        "cert_pairs_in_db": sum(1 for c in cert_pairs if c["already_in_db"]),
        "cert_pairs_missing": [c for c in cert_pairs if not c["already_in_db"]],
    }


def build_manifest(
    *,
    meta: List[Dict[str, Any]],
    ocr_map: Dict[str, Any],
    db_idx: Dict[str, Any],
    riwayat: List[Any],
) -> Dict[str, Any]:
    idx = _build_indexes(db_idx, riwayat)
    actions: List[Dict[str, Any]] = []
    bucket_counts = Counter()

    seen_ps_covers: Set[str] = set()
    for it in meta:
        if it["kategori_lampiran"] == "Lampiran Kegiatan" and (it.get("jumlah_halaman") or 0) < 10:
            lid = str(it["id_lampiran"])
            txt = "\n".join(p["text"] for p in (ocr_map.get(lid, {}).get("pages") or []))
            m_ps = _PS_NUM_RX.search(txt)
            if m_ps:
                seen_ps_covers.add(re.sub(r"\s+", "", m_ps.group(1).upper()).replace("P5/", "PS/"))

    multi_person_ids = {745, 923, 932, 994, 1000, 1219}
    promoted_pppa_adi_2026 = False

    for it in meta:
        lid = int(it["id_lampiran"])
        kat = it["kategori_lampiran"] or ""
        fn = it["nama_file_asli"] or ""
        thn = it.get("tahun")
        pages = (ocr_map.get(str(lid), {}).get("pages") or [])
        full_txt = "\n".join(p["text"] for p in pages)
        n_pages = ocr_map.get(str(lid), {}).get("page_count") or it.get("jumlah_halaman") or 1

        # 1. Wave 1-4 bersih -> biarkan utuh
        if not is_disallowed_lampiran_kategori(kat) and kat != "Lampiran Kegiatan":
            bucket_counts["KEEP_AS_IS"] += 1
            continue

        # 2. Noise eksplisit (pas foto, KTP, CV, ijazah, TTD)
        if (_NOISE_RX.search(fn) or (len(full_txt.strip()) < 150 and _NOISE_RX.search(full_txt)) or lid == 1212) and "lower cv coal" not in fn.lower():
            bucket_counts["SOFT_DELETE_NOISE"] += 1
            actions.append({
                "id_lampiran": lid,
                "bucket": "SOFT_DELETE_NOISE",
                "orig_kategori": kat,
                "nama_file_asli": fn,
                "reason": "Dokumen pribadi/media non-sertifikat (KTP/Pas Foto/TTD/CV/Ijazah)",
            })
            continue

        # 3. DJK Multi-page bundles di Lampiran Kegiatan
        if kat == "Lampiran Kegiatan":
            cover_end = _find_djk_bundle_cover_end(pages)
            if cover_end is not None:
                entry = _analyze_djk_bundle(it, pages, cover_end, idx, seen_ps_covers)
                bucket_counts["TRIM_DJK_BUNDLE"] += 1
                actions.append(entry)
                continue

        # 4. Pure lampiran terverifikasi (daftar hadir, IK, job desk, laporan, kurikulum, halaman belakang, SKP cover, surat pengiriman)
        is_pure_lamp = (
            bool(_PURE_LAMPIRAN_FN_RX.search(fn))
            or lid in (1203, 1206, 1330, 1344, 1349, 1350, 1353, 1354, 843, 848)
            or (kat == "Lampiran Kegiatan" and (fn.startswith("27082019") or "lampiran" in fn.lower()))
            or (
                "tugas & wewenang" in full_txt.lower()
                and "sertifikat" not in full_txt.lower()
                and "diberikan kepada" not in full_txt.lower()
            )
            or "surat keterangan pengiriman sertifikat" in full_txt.lower()
        )
        if is_pure_lamp:
            new_kat = _clean_lampiran_category(fn, full_txt, kat)
            _, _, parsed_yr = _parse_dates_from_text(full_txt, thn)
            new_yr = thn if (thn and 1995 <= int(thn) <= now_utc_naive().year + 1) else parsed_yr
            bucket_counts["KEEP_AND_CLEAN_LAMPIRAN"] += 1
            actions.append({
                "id_lampiran": lid,
                "bucket": "KEEP_AND_CLEAN_LAMPIRAN",
                "orig_kategori": kat,
                "nama_file_asli": fn,
                "new_kategori": new_kat,
                "new_tahun": new_yr,
                "new_subfolder_ftp": it["subfolder_ftp"] if it["subfolder_ftp"] != "LAMPIRAN" else f"{new_yr}/LAMPIRAN",
            })
            continue

        # 5. Kartu Kompetensi BNSP PPPA 2026 (salah tahun 2029 di Dokumen Eksternal/Arsip)
        if kat == "Dokumen Eksternal/Arsip" and "pengendalian pencemaran air" in fn.lower():
            nid_m = _NID_PREFIX_RX.match(fn)
            nid_val = nid_m.group(1).upper() if nid_m else None
            if nid_val and nid_val in idx["peg_active_by_nid"]:
                pid = int(idx["peg_active_by_nid"][nid_val][0])
                pppa_2026 = [
                    s for s, _ in idx["sert_by_pid"].get(pid, [])
                    if int(s[4]) == 2026 and "pencemaran air" in (s[3] or "").lower()
                ]
                if pppa_2026:
                    target_s = pppa_2026[0]
                    bucket_counts["MERGE_COMPETENCY_CARD"] += 1
                    actions.append({
                        "id_lampiran": lid,
                        "bucket": "MERGE_COMPETENCY_CARD",
                        "orig_kategori": kat,
                        "nama_file_asli": fn,
                        "target_sertifikasi_id": int(target_s[0]),
                        "target_id_dokumen": int(target_s[7]) if target_s[7] else None,
                        "nid": nid_val,
                    })
                    continue
            if "adi purnomo" in fn.lower() and promoted_pppa_adi_2026:
                bucket_counts["MERGE_COMPETENCY_CARD"] += 1
                actions.append({
                    "id_lampiran": lid,
                    "bucket": "MERGE_COMPETENCY_CARD",
                    "orig_kategori": kat,
                    "nama_file_asli": fn,
                    "target_sertifikasi_id": None,
                    "target_from_lampiran_id": 1262,
                    "nid": "9415029TD",
                })
                continue

        # 6. Multi-person certificate bundles di Error Excel / Tanpa Master
        if lid in multi_person_ids:
            bucket_counts["MULTI_PERSON_CERT_BUNDLE"] += 1
            actions.append({
                "id_lampiran": lid,
                "bucket": "MULTI_PERSON_CERT_BUNDLE",
                "orig_kategori": kat,
                "nama_file_asli": fn,
                "jumlah_halaman": n_pages,
                "reason": "Bundel sertifikat multi-peserta pada Error Excel / Tanpa Master",
            })
            continue

        # 7. Sertifikat individual nyasar
        nid_val, holder = _extract_holder_from_filename(
            fn, sorted_peg_names=idx["sorted_peg_names"], text=full_txt
        )
        doc_kind = _detect_doc_kind(fn, full_txt, kat)
        judul = _clean_title_from_filename(fn, holder, doc_kind=doc_kind, text=full_txt)
        cert_nums = _extract_cert_numbers(full_txt)
        tgl_terbit, tgl_expired, yr = _parse_dates_from_text(full_txt, thn, cert_numbers=cert_nums)
        penyelenggara = sanitize_penyelenggara(_detect_penyelenggara(full_txt, fallback_doc_kind=doc_kind)) or "PT PLN Nusantara Power Services"

        sha = it.get("sha256")
        if sha and sha in idx["doc_sha"]:
            bucket_counts["DEDUP_ALREADY_HAS_PDF"] += 1
            actions.append({
                "id_lampiran": lid,
                "bucket": "DEDUP_ALREADY_HAS_PDF",
                "orig_kategori": kat,
                "nama_file_asli": fn,
                "match_reason": "EXACT_SHA256",
                "existing_docs": idx["doc_sha"][sha][:3],
            })
            continue

        matched = _match_existing_record(
            nid=nid_val,
            holder_name=holder,
            judul=judul,
            tahun=yr,
            cert_numbers=cert_nums,
            idx=idx,
        )
        if matched:
            bname = "LINK_EXISTING_NO_PDF" if matched["id_dokumen"] is None else "DEDUP_ALREADY_HAS_PDF"
            bucket_counts[bname] += 1
            actions.append({
                "id_lampiran": lid,
                "bucket": bname,
                "orig_kategori": kat,
                "nama_file_asli": fn,
                "target_table": matched["table"],
                "target_record_id": matched["record_id"],
                "match_reason": matched["reason"],
            })
            continue

        peg = _resolve_target_pegawai(nid=nid_val, holder_name=holder, ocr_text=full_txt, idx=idx)
        instansi = "PT PLN Nusantara Power Services"
        if _MITRA_ORG_RX.search(full_txt):
            m_co = _MITRA_ORG_RX.search(full_txt)
            instansi = "PT Mitra Karya Prima" if "mitra" in m_co.group(0).lower() else norm_ws(m_co.group(0))
        elif peg and peg.get("unit_kerja"):
            instansi = peg["unit_kerja"]

        if doc_kind == "SERTIFIKASI" and tgl_expired is None:
            try:
                tgl_expired = tgl_terbit.replace(year=tgl_terbit.year + 3)
            except ValueError:
                tgl_expired = date(tgl_terbit.year + 3, tgl_terbit.month, 28)

        if lid == 1262:
            promoted_pppa_adi_2026 = True

        bucket = "PROMOTE_TO_INTERNAL" if peg else "PROMOTE_TO_EKSTERNAL"
        bucket_counts[bucket] += 1
        actions.append({
            "id_lampiran": lid,
            "bucket": bucket,
            "orig_kategori": kat,
            "nama_file_asli": fn,
            "doc_kind": doc_kind,
            "holder_name": holder,
            "nid": peg["nid"] if peg else nid_val,
            "id_pegawai": peg["id_pegawai"] if peg else None,
            "instansi": instansi,
            "judul": judul,
            "penyelenggara": penyelenggara,
            "nomor_sertifikat": cert_nums[0] if cert_nums else None,
            "tgl_terbit": tgl_terbit.isoformat(),
            "tgl_expired": tgl_expired.isoformat() if tgl_expired else None,
            "tahun": yr,
            "subfolder_ftp": it.get("subfolder_ftp") or "",
        })

    return {
        "generated_at": now_utc_naive().isoformat() + "Z",
        "total_lampiran_scanned": len(meta),
        "bucket_counts": dict(bucket_counts),
        "actions": actions,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit Forensik Salah Klasifikasi Lampiran Kegiatan (Read-Only)")
    parser.add_argument("--local-dir", help="Direktori snapshot lokal (meta.json, ocr_cache.json, db_index.json, riwayat.json)")
    parser.add_argument("--output", required=True, help="Path file JSON output manifest")
    parser.add_argument("--csv-summary", help="Opsional: path CSV ringkasan aksi")
    args = parser.parse_args()

    if args.local_dir:
        ld = Path(args.local_dir)
        meta = json.loads((ld / "meta.json").read_text(encoding="utf-8"))
        ocr_map = json.loads((ld / "ocr_cache.json").read_text(encoding="utf-8"))
        db_idx = json.loads((ld / "db_index.json").read_text(encoding="utf-8"))
        riwayat = json.loads((ld / "riwayat.json").read_text(encoding="utf-8")) if (ld / "riwayat.json").exists() else []
    else:
        from config.database import SessionLocal

        with SessionLocal() as db:
            snap = _load_db_snapshot_from_session(db)
            meta = snap["meta"]
            db_idx = snap["db_idx"]
            riwayat = snap["riwayat"]
            ocr_map = {}
            for it in meta:
                if is_disallowed_lampiran_kategori(it["kategori_lampiran"]) or it["kategori_lampiran"] == "Lampiran Kegiatan":
                    pages = _extract_pages_from_session(
                        db,
                        it.get("id_dokumen"),
                        max_pages=None if (it["kategori_lampiran"] == "Lampiran Kegiatan" and (it.get("jumlah_halaman") or 0) >= 10) else 3,
                    )
                    ocr_map[str(it["id_lampiran"])] = {"page_count": len(pages), "pages": pages}

    manifest = build_manifest(meta=meta, ocr_map=ocr_map, db_idx=db_idx, riwayat=riwayat)
    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    if args.csv_summary:
        csv_path = Path(args.csv_summary)
        csv_path.parent.mkdir(parents=True, exist_ok=True)
        with csv_path.open("w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow(["id_lampiran", "bucket", "orig_kategori", "nama_file_asli", "doc_kind", "holder_name", "nid", "judul", "tahun", "target_table", "target_record_id"])
            for a in manifest["actions"]:
                w.writerow([
                    a.get("id_lampiran"),
                    a.get("bucket"),
                    a.get("orig_kategori"),
                    a.get("nama_file_asli"),
                    a.get("doc_kind", ""),
                    a.get("holder_name", ""),
                    a.get("nid", ""),
                    a.get("judul", ""),
                    a.get("tahun", ""),
                    a.get("target_table", ""),
                    a.get("target_record_id", ""),
                ])

    print(json.dumps({"total_scanned": manifest["total_lampiran_scanned"], "bucket_counts": manifest["bucket_counts"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
