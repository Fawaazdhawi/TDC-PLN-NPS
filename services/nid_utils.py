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
from typing import Any, Dict, Optional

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


def get_corp_tdc_email_domain() -> str:
    """Domain korporat baku TDC (`pln-npservices.com` default dari settings)."""
    try:
        from config.settings import settings
        dom = (settings.corp_tdc_email_domain or "").strip().lower()
    except Exception:
        dom = ""
    return dom or "pln-npservices.com"


def normalize_email_address(email: Optional[str], *, nid: Optional[str] = None) -> str:
    """
    Menormalkan alamat email korporat/pribadi:
    - Domain selalu lowercase.
    - Jika domain adalah `corp_tdc_email_domain` (`pln-npservices.com`) dan bagian lokal
      berupa NID (cocok `nid` resmi atau mengandung digit tanpa spasi/titik bebas non-NID),
      bagian lokal dipertahankan UPPERCASE (`<UPPERCASE_NID>@pln-npservices.com`).
    - Email lain dinormalkan lowercase penuh.
    """
    raw = str(email or "").strip()
    if not raw:
        return ""
    if "@" not in raw:
        return raw.lower()
    local, _, domain = raw.partition("@")
    local_c = local.strip()
    dom_l = domain.strip().lower()
    corp_dom = get_corp_tdc_email_domain()
    if dom_l == corp_dom and local_c:
        nid_u = _clean_token(nid) if nid is not None else ""
        if nid_u and not is_synthetic_nid(nid_u) and local_c.upper() == nid_u:
            return f"{nid_u}@{dom_l}"
        if re.fullmatch(r"[A-Za-z0-9_-]+", local_c) and any(ch.isdigit() for ch in local_c):
            return f"{local_c.upper()}@{dom_l}"
    return f"{local_c.lower()}@{dom_l}"


def make_default_corp_email(
    nid: str,
    email_owners: Optional[Dict[str, str]] = None,
    *,
    domain: Optional[str] = None,
) -> str:
    """
    Membentuk email bawaan pegawai:
    - Untuk pegawai tanpa NID / `NON-NID-*`: tetap placeholder `@no-email.invalid`.
    - Untuk pegawai ber-NID resmi: `<UPPERCASE_NID>@pln-npservices.com` (domain dari settings),
      dengan suffix deterministik bila ada benturan ekstrem pada `email_owners` (key lowercase).
    """
    clean_nid = _clean_token(nid)
    if is_missing_nid_token(clean_nid) or is_synthetic_nid(clean_nid):
        return make_synthetic_email(clean_nid or str(nid or ""))
    safe = re.sub(r"[^A-Z0-9._-]+", "", clean_nid) or "PEGAWAI"
    dom = (domain or get_corp_tdc_email_domain()).strip().lower()
    cand = f"{safe}@{dom}"[:150]
    if email_owners is None:
        return cand
    owner_l = email_owners.get(cand.lower())
    if owner_l is None or str(owner_l).strip().upper() == clean_nid:
        return cand
    digest = hashlib.sha256(clean_nid.encode("utf-8")).hexdigest()[:6].upper()
    max_local = max(1, 150 - len(dom) - 1)
    cand2 = f"{safe[:max(1, max_local - len(digest) - 1)]}.{digest}@{dom}"[:150]
    counter = 1
    while True:
        owner2 = email_owners.get(cand2.lower())
        if owner2 is None or str(owner2).strip().upper() == clean_nid:
            return cand2
        counter += 1
        suffix = f"{digest}{counter}"
        cand2 = f"{safe[:max(1, max_local - len(suffix) - 1)]}.{suffix}@{dom}"[:150]


def format_email_display(email: Any, fallback: str = "-") -> str:
    """Menampilkan `-` (atau fallback) untuk email placeholder `.invalid` atau token kosong."""
    raw = str(email or "").strip()
    if not raw:
        return fallback
    if raw.upper() in MISSING_EMAIL_TOKENS or is_placeholder_email(raw):
        return fallback
    return normalize_email_address(raw)


# Re-export SSOT validator nama & NID pegawai untuk kompatibilitas lintas modul
from services.name_validation import (  # noqa: E402,F401
    extract_compound_nid_name,
    is_invalid_pegawai_nid,
    is_junk_pegawai_name,
    validate_person_name,
)

