# ============================================================================
# KATEGORI        : BACKEND SERVICE - UTILITAS KUNCI SINTETIS NON-NID (SSOT)
# FUNGSI          : Sumber kebenaran tunggal untuk normalisasi nama, pembuatan
#                   synthetic key NON-NID-<12-hex> dan email placeholder
#                   non-nid.<12-hex>@no-email.invalid, serta detektor & formatter.
# CARI            : [CARI: non-nid, synthetic nid, normalize_person_name, is_synthetic_nid, is_placeholder_email]
# TITIK UBAH UTAMA: normalize_person_name, compute_non_nid_hex, make_synthetic_nid, make_synthetic_email, is_synthetic_nid, is_placeholder_email
# ============================================================================

"""
Single Source of Truth (SSOT) untuk dukungan pegawai & sertifikat/pelatihan
INTERNAL tanpa NID (Opsi 1: Synthetic Key `NON-NID-<12-hex>` + email
placeholder `non-nid.<12-hex>@no-email.invalid`).
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from typing import Any, Optional

SYNTHETIC_NID_PREFIX = "NON-NID-"
SYNTHETIC_EMAIL_DOMAIN = "no-email.invalid"
SYNTHETIC_EMAIL_PREFIX = "non-nid."

MISSING_NID_TOKENS = {
    "",
    "-",
    "--",
    "NONE",
    "NULL",
    "N/A",
    "NA",
    "TIDAK ADA",
    "NON-NID",
    "NON_NID",
    "NONNID",
    "TANPA NID",
    "TANPA-NID",
    "TANPA_NID",
    "NO NID",
    "NO-NID",
    "NO_NID",
}

MISSING_EMAIL_TOKENS = {
    "",
    "-",
    "--",
    "NONE",
    "NULL",
    "N/A",
    "NA",
    "TIDAK ADA",
}


def _clean_token(val: Any) -> str:
    """Normalisasi token string sel/input: trim, buang apostrof Excel '-', rapikan spasi, uppercase."""
    if val is None:
        return ""
    s = str(val).strip()
    if s == "'-":
        s = "-"
    s = re.sub(r"\s+", " ", s)
    return s.upper()


def normalize_person_name(nama: Optional[str]) -> str:
    """
    Menormalkan nama pegawai untuk hashing deterministik lintas sumber:
    NFKD -> ASCII tanpa diakritik -> huruf kecil -> karakter non-alfanumerik jadi spasi tunggal.
    """
    text = unicodedata.normalize("NFKD", str(nama or ""))
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = text.encode("ascii", "ignore").decode("ascii").lower()
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return text.strip()


def compute_non_nid_hex(nama: str) -> str:
    """Menghitung 12-hex SHA-256 uppercase deterministik dari nama pegawai yang ternormalisasi."""
    norm = normalize_person_name(nama)
    if not norm:
        raise ValueError("Nama pegawai tidak valid untuk pembuatan kunci NON-NID.")
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()[:12].upper()


def make_synthetic_nid(nama: str) -> str:
    """Membentuk synthetic key baku `NON-NID-<12-hex>` dari nama pegawai."""
    return f"{SYNTHETIC_NID_PREFIX}{compute_non_nid_hex(nama)}"


def make_synthetic_email(nid_or_nama: str) -> str:
    """Membentuk email placeholder deterministik `non-nid.<12-hex>@no-email.invalid`."""
    raw = str(nid_or_nama or "").strip()
    cleaned = _clean_token(raw)
    if is_synthetic_nid(cleaned) and cleaned.startswith(SYNTHETIC_NID_PREFIX):
        suffix = cleaned[len(SYNTHETIC_NID_PREFIX):].lower()
        hex12 = re.sub(r"[^a-z0-9]", "", suffix)
        if not hex12:
            hex12 = compute_non_nid_hex(raw).lower()
    else:
        hex12 = compute_non_nid_hex(raw).lower()
    return f"{SYNTHETIC_EMAIL_PREFIX}{hex12}@{SYNTHETIC_EMAIL_DOMAIN}"


def is_missing_nid_token(raw_nid: Any) -> bool:
    """True bila input NID bermakna kosong / tanpa NID resmi."""
    return _clean_token(raw_nid) in MISSING_NID_TOKENS


def is_synthetic_nid(nid: Any) -> bool:
    """True bila NID merupakan kunci sintetis `NON-NID-*` atau penanda `NON-NID`."""
    s = _clean_token(nid)
    return bool(s and (s.startswith(SYNTHETIC_NID_PREFIX) or s in ("NON-NID", "NON_NID", "NONNID")))


def is_placeholder_email(email: Any) -> bool:
    """True bila email memakai domain placeholder `.invalid` / `@no-email.invalid`."""
    s = str(email or "").strip().lower()
    return bool(s and (s.endswith(f"@{SYNTHETIC_EMAIL_DOMAIN}") or s.endswith(".invalid")))


def format_nid_display(nid: Any, fallback: str = "-") -> str:
    """Menampilkan `-` (atau fallback) untuk synthetic/missing NID, dan NID asli uppercase bila resmi."""
    if is_missing_nid_token(nid) or is_synthetic_nid(nid):
        return fallback
    s = _clean_token(nid)
    return s or fallback


def format_email_display(email: Any, fallback: str = "-") -> str:
    """Menampilkan `-` (atau fallback) untuk email placeholder `.invalid` atau token kosong."""
    raw = str(email or "").strip()
    if not raw:
        return fallback
    if raw.upper() in MISSING_EMAIL_TOKENS or is_placeholder_email(raw):
        return fallback
    return raw.lower()


# Re-export SSOT validator nama & NID pegawai untuk kompatibilitas lintas modul
from services.name_validation import (  # noqa: E402,F401
    extract_compound_nid_name,
    is_invalid_pegawai_nid,
    is_junk_pegawai_name,
    validate_person_name,
)

