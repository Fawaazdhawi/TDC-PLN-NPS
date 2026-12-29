# ============================================================================
# KATEGORI        : BACKEND SERVICE - VALIDASI NAMA & NID PEGAWAI (SSOT)
# FUNGSI          : Sumber kebenaran tunggal untuk mendeteksi nama pegawai
#                   non-orang (filename, hex hash, materi, diagram, fragmen OCR,
#                   placeholder, TTL, multi-orang), mengekstrak pola gabungan
#                   `NID - Nama - Judul`, serta memvalidasi format NID resmi.
# CARI            : [CARI: name_validation, validate_person_name, is_junk_pegawai_name, is_invalid_pegawai_nid, extract_compound_nid_name]
# TITIK UBAH UTAMA: extract_compound_nid_name, is_invalid_pegawai_nid, validate_person_name, is_junk_pegawai_name
# ============================================================================

from __future__ import annotations

import re
from typing import Any, Optional, Tuple

COMPOUND_NID_NAME_RE = re.compile(
    r"^([0-9]{5,10}[A-Z]{1,4}[0-9]?)\s*[-–—]\s*(.+?)(?:\s*[-–—]\s*(.+))?$",
    re.I,
)

PLACEHOLDER_PREFIX_RE = re.compile(r"^Pegawai\s+[A-Z0-9.\-]{3,30}$")

INVALID_NID_PLACEHOLDER_RE = re.compile(r"^(?:X+|0+|TEST\d*|DUMMY\d*|-+|N/?A|NONE|NULL)$", re.I)
INVALID_NID_DATE_RE = re.compile(r"^\d{1,2}-[A-Z]{3}-\d{2,4}$", re.I)
INVALID_NID_NIP_DIGITS_RE = re.compile(r"^\d{12,}$")
FORBIDDEN_NID_CHARS_RE = re.compile(r"[;<>\"'\\\r\n\t\x00-\x1f]")

EXACT_NON_PERSON_NAMES = frozenset({
    "tidak ada",
    "tidak diketahui",
    "tidak tercantum",
    "tidak terdeteksi",
    "tidak teridentifikasi",
    "untitled",
    "unknown",
    "none",
    "null",
    "n/a",
    "na",
    "kosong",
    "belum ditentukan",
    "belum ada",
    "tanpa nama",
    "peserta",
    "peserta djk",
    "peserta tanpa nama",
    "belakang",
    "bagian belakang",
    "halaman belakang",
    "sisi belakang",
    "depan",
    "cover",
    "sampul",
    "sertifikasi",
    "sertifikat",
    "certificate",
    "pelatihan",
    "training",
    "kartu",
    "siklus",
    "mei",
    "dari",
    "this",
    "ik",
    "dag",
    "fac",
    "nam a",
    "tanda tangani",
    "tanda tangan",
    "serah terima",
    "daftar pengantar",
    "class attandance",
    "class attendance",
    "equipment no",
    "safe operation",
    "saferrar aion",
    "format dan template",
    "format proses bisnis",
    "peralatan kerja",
    "solenoid actuator",
    "bearing sa fan",
    "urp forklift",
    "ujitetap",
    "test",
    "dummy",
    "sample",
    "npwp",
    "ktp",
    "sim",
    "pas foto",
    "dengan hormat",
    "dengan hormat,",
    "aesetes",
    "prosontet",
    "nosis",
    "h b",
    "suo o aar",
    "tioo o owo",
    "daa aani",
    "mag g ddi",
    "enh suat",
    "hemn sno",
})

FORBIDDEN_NAME_CHARS_RE = re.compile(r"[\\\x00-\x1f?;/:|=<>\{\}\[\]@#$%^*~+]")

TTL_RE = re.compile(
    r",\s*\d{1,2}\s*(?:"
    r"januari|februari|maret|april|mei|juni|juli|agustus|september|oktober|november|desember|"
    r"january|february|march|april|may|june|july|august|september|october|november|december|"
    r"[-/]\d{1,2}[-/]\d{2,4})",
    re.I,
)

ORG_PREFIX_RE = re.compile(
    r"^(?:PT\.?|CV\.?|UD\.?|KEMENTERIAN|DIREKTORAT|DINAS|BADAN|BALAI|UNIVERSITAS|POLITEKNIK|YAYASAN|LEMBAGA|KOMITE|PANITIA)\s+",
    re.I,
)

PHRASE_NON_PERSON_RE = re.compile(
    r"(?:\b(?:"
    r"materi|diagram|wiring|logic|chlorination|forklift|dumptruck|stacker|reclaimer|"
    r"solenoid|actuator|bearing|blower|boiler|camscanner|"
    r"berita\s+acara|serah\s+terima|daftar\s+pengantar|daftar\s+peserta|daftar\s+hadir|"
    r"absensi|attandance|attendance|"
    r"laporan|report\s+date|dokumen|lampiran|formulir|template|proses\s+bisnis|peralatan\s+kerja|equipment|"
    r"multiple\s+holders|multiple\s+participants|kolektif|webinar|presentation|"
    r"in\s+house\s+training|orientation|inventory\s+management|man\s+power\s+planning|"
    r"safe\s+control|operational\s+system|pressure\s+relief|lisensi|"
    r"sisi\s+belakang|halaman\s+belakang|belakang\s+sertifikat|"
    r"operator\s+k3|petugas\s+k3|teknisi\s+k3|ahli\s+k3|penunjukan|"
    r"jenis\s+kelamin|dengan\s+hormat|tanda\s+tangan\w*|terselesaikan|"
    r"mampu\s+membantu|mengevaluasi|this\s+is\s+to\s+certify|this\s+i\s+to\s+cetily|"
    r"menerangkan\s+bahwa|diberikan\s+kepada|for\s+comm|popal|urp|mcc|"
    r"pjb\s+services|pln\s+nusantara|academy"
    r")\b|swiss-?belhotel)",
    re.I,
)

FILE_EXT_RE = re.compile(r"\.(?:pdf|xlsx?|csv|docx?|pptx?|jpe?g|png|zip)\b", re.I)
FILE_TOKEN_RE = re.compile(r"(?:^|[\s\-])(?:scan|img|doc|page|part)\d+", re.I)
HEX_HASH_RE = re.compile(r"\b(?=[0-9a-f]*\d)(?=[0-9a-f]*[a-f])[0-9a-f]{7,}\b", re.I)
LEADING_NUM_RE = re.compile(r"^\d+[\s._\-]")
TRAILING_MMYY_RE = re.compile(r"\s+\d{4}(?:\(\d+\))?$")
SPACED_DASH_RE = re.compile(r"\s[-–—]\s")
STRAY_LOWER_SINGLE_RE = re.compile(r"(?:^|\s)[a-z](?:\s|$)")
WEIRD_HEAD_CASE_RE = re.compile(r"^[A-Z]{2}[a-z]")
WEIRD_MID_CAMEL_RE = re.compile(r"\b[a-z][A-Z]")
ALLOWED_CAMEL_PREFIX_RE = re.compile(r"\b(?:Mc|Mac|De|La|Le)[A-Z]")

DEGREE_TAIL_RE = re.compile(
    r"^(?:(?:S|M|A|D|B|C|Dr|Ir|Ph|H|SH|SE|ST|SP|MT|MM|MH|AK|CA|CPA|CFA|CIA|PMP|CSP|CSM|IPM|MMA|CRGP|BCMCP|CCMS|SM)\.?[\s./A-Za-z0-9,]{0,24})$",
    re.I,
)

HR_DISAMBIGUATOR_RE = re.compile(
    r"^([A-Za-z][A-Za-z\s.'\-]{2,})\s+(?:'\d{2}|\d{1,2}|K3|\([A-Za-z0-9.\s]{1,20}\)?)$",
    re.I,
)
COLLECTIVE_WORD_RE = re.compile(r"\b(?:peserta|kartu|batch|part|page|kelas|tingkat)\b", re.I)

EMBEDDED_DIGIT_RE = re.compile(r"(?:[A-Za-z]\d+[A-Za-z]|\d+[A-Za-z])")
LONG_DIGIT_RUN_RE = re.compile(r"\d{3,}")

_SYNTHETIC_NID_PREFIX = "NON-NID-"
_MISSING_NID_TOKENS = frozenset({
    "", "-", "--", "NONE", "NULL", "N/A", "NA", "TIDAK ADA",
    "NON-NID", "NON_NID", "NONNID", "TANPA NID", "TANPA-NID", "TANPA_NID",
    "NO NID", "NO-NID", "NO_NID",
})


def _norm_ws(raw: Any) -> str:
    return re.sub(r"\s+", " ", str(raw or "")).strip()


def _is_syn_or_missing_nid(raw_nid: Any) -> bool:
    u = _norm_ws(raw_nid).upper()
    return (not u) or (u in _MISSING_NID_TOKENS) or u.startswith(_SYNTHETIC_NID_PREFIX)


def extract_compound_nid_name(raw_name: Any) -> Optional[Tuple[str, str, str]]:
    """
    Mendeteksi string gabungan `<NID> - <Nama> - <Judul>` (atau `<NID> - <Nama>`).
    Mengembalikan `(nid_upper, clean_nama, tail_title)` atau `None`.
    """
    s = _norm_ws(raw_name)
    if not s:
        return None
    m = COMPOUND_NID_NAME_RE.match(s)
    if not m:
        return None
    nid_cand = m.group(1).strip().upper()
    nama_cand = _norm_ws(m.group(2))
    tail_title = _norm_ws(m.group(3) or "")
    if not nama_cand:
        return None
    return nid_cand, nama_cand, tail_title


def is_invalid_pegawai_nid(raw_nid: Any) -> Optional[str]:
    """
    Memvalidasi format NID resmi pegawai (mengembalikan pesan error atau None bila valid).
    NID kosong/missing ditangani oleh caller masing-masing.
    """
    s = _norm_ws(raw_nid)
    if not s:
        return None
    u = s.upper()
    if u in _MISSING_NID_TOKENS:
        return None
    if u.startswith(_SYNTHETIC_NID_PREFIX):
        return None
    if FORBIDDEN_NID_CHARS_RE.search(s):
        return f"NID '{s}' mengandung karakter terlarang."
    if INVALID_NID_PLACEHOLDER_RE.match(u):
        return f"NID '{s}' merupakan placeholder/dummy tidak valid."
    if INVALID_NID_DATE_RE.match(u):
        return f"NID '{s}' terlihat seperti tanggal, bukan NID pegawai."
    if INVALID_NID_NIP_DIGITS_RE.match(u):
        return f"NID '{s}' terlihat seperti NIP instansi luar/angka terlalu panjang, bukan NID resmi PLN NPS."
    if len(u) > 15:
        return f"NID '{s}' melebihi panjang wajar NID resmi (maks. 15 karakter)."
    return None


def validate_person_name(
    raw_name: Any,
    *,
    nid: Optional[str] = None,
    allow_hr_disambiguator: bool = False,
    allow_placeholder_prefix: bool = False,
    strict_digits: bool = True,
) -> Tuple[Optional[str], Optional[str]]:
    """
    Memvalidasi apakah string benar merupakan nama orang (bukan nama file, hash,
    materi, diagram, fragmen OCR, instansi, atau format gabungan).

    Mengembalikan `(nama_bersih, None)` bila valid, atau `(None, pesan_error)` bila ditolak.
    """
    s = _norm_ws(raw_name)
    if not s:
        return None, "Nama pegawai wajib diisi."

    if allow_placeholder_prefix and PLACEHOLDER_PREFIX_RE.match(s):
        return s, None

    if len(s) < 2 or len(re.findall(r"[A-Za-z]", s)) < 2:
        return None, f"Nama '{s}' terlalu pendek atau tidak mengandung huruf yang cukup."

    low = s.lower()

    if nid is not None and not _is_syn_or_missing_nid(nid):
        if s.upper() == _norm_ws(nid).upper():
            return None, f"Nama '{s}' sama persis dengan NID, bukan nama orang."

    if low in EXACT_NON_PERSON_NAMES:
        return None, f"'{s}' merupakan frasa/placeholder non-orang."

    compound = extract_compound_nid_name(s)
    if compound is not None:
        nid_c, nama_c, _ = compound
        return (
            None,
            f"Format gabungan '{nid_c} - {nama_c} - ...' terdeteksi di kolom Nama; pisahkan NID dan Nama ke kolom masing-masing.",
        )

    if FORBIDDEN_NAME_CHARS_RE.search(s):
        return None, f"Nama '{s}' mengandung karakter tidak valid untuk nama orang."

    if TTL_RE.search(s):
        return None, f"Nama '{s}' berisi tempat/tanggal lahir (TTL), bukan nama orang."

    if ORG_PREFIX_RE.search(s):
        return None, f"'{s}' terlihat seperti nama instansi/perusahaan, bukan nama orang."

    if PHRASE_NON_PERSON_RE.search(s):
        return None, f"'{s}' terdeteksi sebagai frasa dokumen/materi/teknis, bukan nama orang."

    if (
        "_" in s
        or LEADING_NUM_RE.search(s)
        or FILE_EXT_RE.search(s)
        or FILE_TOKEN_RE.search(s)
        or HEX_HASH_RE.search(s)
        or TRAILING_MMYY_RE.search(s)
    ):
        return None, f"'{s}' menyerupai pola nama file/kode/timestamp, bukan nama orang."

    if SPACED_DASH_RE.search(s):
        return None, f"'{s}' mengandung pemisah ' - ' (judul/keterangan tercampur ke nama)."

    if STRAY_LOWER_SINGLE_RE.search(s):
        return None, f"'{s}' mengandung pecahan huruf OCR tidak wajar."

    if WEIRD_HEAD_CASE_RE.match(s) or (
        WEIRD_MID_CAMEL_RE.search(s) and not ALLOWED_CAMEL_PREFIX_RE.search(s)
    ):
        return None, f"'{s}' memiliki pola kapitalisasi OCR/gabungan kata rusak."

    if "," in s:
        left, _, right = s.partition(",")
        right_s = right.strip()
        if (
            len(left.split()) >= 2
            and len(right_s.split()) >= 2
            and not DEGREE_TAIL_RE.match(right_s)
        ):
            return None, f"'{s}' terindikasi lebih dari satu nama orang dalam satu baris."

    if re.search(r"[\d()]", s):
        if (
            allow_hr_disambiguator
            and HR_DISAMBIGUATOR_RE.match(s)
            and not COLLECTIVE_WORD_RE.search(low)
        ):
            pass
        elif not strict_digits:
            if "(" in s or ")" in s or EMBEDDED_DIGIT_RE.search(s) or LONG_DIGIT_RUN_RE.search(s):
                return None, f"Nama '{s}' mengandung angka atau tanda kurung non-nama."
        else:
            return None, f"Nama '{s}' mengandung angka atau tanda kurung non-nama."

    if len(s) > 65 or len(s.split()) > 7:
        return None, f"'{s}' terlalu panjang seperti kalimat atau judul, bukan nama orang."

    return s, None


def is_junk_pegawai_name(
    raw_name: Any,
    raw_nid: Optional[str] = None,
    *,
    allow_hr_disambiguator: bool = False,
    strict_digits: bool = True,
) -> Optional[str]:
    """
    Wrapper ringkas yang mengembalikan pesan error bila `raw_name` bukan nama orang valid,
    atau `None` bila valid.
    """
    _, err = validate_person_name(
        raw_name,
        nid=raw_nid,
        allow_hr_disambiguator=allow_hr_disambiguator,
        strict_digits=strict_digits,
    )
    return err
