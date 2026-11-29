# ============================================================================
# KATEGORI        : BACKEND CORE [LOCKED] - KRIPTOGRAFI FERNET & MASKING PII
# FUNGSI          : Derivasi kunci HKDF-SHA256, enkripsi/dekripsi secret dan
#                   payload biner Fernet (enc:v1: / ENCv1:), serta masking PII
#                   (email, telepon, NID, nama) dan redaksi dict sensitif.
# CARI            : [CARI: enkripsi secret, Fernet, enc:v1, mask PII, redact_sensitive_dict, decrypt_secret]
# TITIK UBAH UTAMA: encrypt_secret, decrypt_secret, encrypt_blob, decrypt_blob, mask_email, mask_nid, redact_sensitive_dict
# ============================================================================

"""
Layanan Kriptografi At-Rest (Fernet AES-128-CBC + HMAC-SHA256) & PII Masking.
Mengamankan secret di database (`smtp_password`, `ai_*_api_key`) serta menyediakan
helper penyamaran PII untuk endpoint pelacakan publik.
"""

from __future__ import annotations

import base64
import hashlib
import logging
import os
import threading
from typing import Any, Dict, Optional

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

logger = logging.getLogger("tdc.crypto")

SECRET_PREFIX = "enc:v1:"
BLOB_PREFIX = b"ENCv1:"
_KEY_LOCK = threading.Lock()
_CACHED_FERNET: Optional[tuple[str, Fernet]] = None


from config.settings import is_strict_env, settings


def _is_production() -> bool:
    return is_strict_env()


def _derive_master_material() -> str:
    env_key = settings.app_encryption_key
    if env_key:
        return "app:" + env_key
    if _is_production():
        raise RuntimeError(
            "APP_ENCRYPTION_KEY wajib diset di environment staging/produksi."
        )
    jwt_key = settings.jwt_secret_key
    if jwt_key:
        return "jwt:" + jwt_key
    root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    key_path = os.path.join(root_dir, "storage", ".local_dev_crypto.key")
    try:
        if os.path.isfile(key_path):
            with open(key_path, "r", encoding="utf-8") as fh:
                existing = fh.read().strip()
                if len(existing) >= 32:
                    return "dev:" + existing
        os.makedirs(os.path.dirname(key_path), exist_ok=True)
        generated = base64.urlsafe_b64encode(os.urandom(32)).decode("ascii")
        fd = os.open(key_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(generated)
        return "dev:" + generated
    except Exception:
        return "dev:ephemeral-" + hashlib.sha256(str(os.getpid()).encode("utf-8")).hexdigest()


def _get_fernet() -> Fernet:
    global _CACHED_FERNET
    raw_material = _derive_master_material()
    with _KEY_LOCK:
        if _CACHED_FERNET is not None and _CACHED_FERNET[0] == raw_material:
            return _CACHED_FERNET[1]
        hkdf = HKDF(
            algorithm=hashes.SHA256(),
            length=32,
            salt=b"pln-nps-tdc-at-rest-salt-v1",
            info=b"pln-nps-tdc-secret-settings-v1",
        )
        derived = hkdf.derive(raw_material.encode("utf-8"))
        fernet = Fernet(base64.urlsafe_b64encode(derived))
        _CACHED_FERNET = (raw_material, fernet)
        return fernet


def is_encrypted_secret(value: Optional[str]) -> bool:
    return bool(value and str(value).startswith(SECRET_PREFIX))


# Mengenkripsi nilai secret konfigurasi menggunakan Fernet dengan prefix enc:v1:
def encrypt_secret(plaintext: Optional[str]) -> str:
    val = (plaintext or "").strip()
    if not val:
        return ""
    if is_encrypted_secret(val):
        return val
    token = _get_fernet().encrypt(val.encode("utf-8")).decode("ascii")
    return SECRET_PREFIX + token


# Mendekripsi nilai secret berawalan enc:v1: atau mengembalikan nilai plaintext legacy
def decrypt_secret(stored: Optional[str]) -> str:
    val = (stored or "").strip()
    if not val:
        return ""
    if not is_encrypted_secret(val):
        # Kompatibilitas mundur: nilai plaintext lama sebelum migrasi enkripsi
        return val
    token_part = val[len(SECRET_PREFIX):].encode("ascii")
    try:
        return _get_fernet().decrypt(token_part).decode("utf-8")
    except InvalidToken:
        logger.warning("[CRYPTO] Gagal mendekripsi secret setting (kunci berubah atau korup).")
        return ""


# Mengenkripsi payload biner menggunakan Fernet dengan awalan header ENCv1:
def encrypt_blob(raw: bytes) -> bytes:
    if not raw:
        return raw
    if raw.startswith(BLOB_PREFIX):
        return raw
    return BLOB_PREFIX + _get_fernet().encrypt(raw)


# Mendekripsi payload biner berawalan ENCv1: kembali ke byte asli
def decrypt_blob(raw: bytes) -> bytes:
    if not raw or not raw.startswith(BLOB_PREFIX):
        return raw
    return _get_fernet().decrypt(raw[len(BLOB_PREFIX):])


def mask_email(email: Optional[str]) -> str:
    val = (email or "").strip()
    if not val or "@" not in val:
        return "-"
    local, domain = val.split("@", 1)
    if len(local) <= 2:
        masked_local = local[:1] + "***"
    else:
        masked_local = local[:2] + ("*" * min(5, max(2, len(local) - 2)))
    return f"{masked_local}@{domain}"


def mask_phone(phone: Optional[str]) -> str:
    val = (phone or "").strip()
    if not val or val == "-":
        return "-"
    if len(val) <= 4:
        return "****"
    return val[:4] + ("*" * max(3, len(val) - 6)) + val[-2:]


def mask_nid(nid: Optional[str]) -> str:
    val = (nid or "").strip()
    if not val or val == "-":
        return "-"
    if len(val) <= 3:
        return val[:1] + "**"
    return val[:2] + ("*" * max(2, len(val) - 4)) + val[-2:]


def mask_name_partial(name: Optional[str]) -> str:
    val = (name or "").strip()
    if not val or val == "-":
        return "-"
    parts = [p for p in val.split() if p]
    masked = []
    for p in parts:
        if len(p) <= 2:
            masked.append(p[:1] + "*")
        else:
            masked.append(p[:2] + ("*" * min(4, len(p) - 2)))
    return " ".join(masked)


# Mengosongkan nilai field sensitif pada dictionary sebelum pencatatan log atau respon API
def redact_sensitive_dict(data: Dict[str, Any], secret_keys: set[str]) -> Dict[str, Any]:
    out = dict(data)
    for k in secret_keys:
        if k in out and out[k]:
            out[k] = ""
    return out
