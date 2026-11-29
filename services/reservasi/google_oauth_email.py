# ============================================================================
# KATEGORI        : BACKEND SERVICE - GOOGLE OAUTH 2.0 & GMAIL API
# FUNGSI          : Alur PKCE S256 dan state single-use, pertukaran & refresh
#                   token terenkripsi Fernet di DB, pengiriman MIME via Gmail
#                   REST API, serta pemutusan koneksi OAuth pengirim email.
# CARI            : [CARI: google oauth email, gmail API, PKCE state, send_via_google_oauth, disconnect_google_oauth]
# TITIK UBAH UTAMA: get_google_oauth_status, start_google_oauth_flow, complete_google_oauth_callback, send_via_google_oauth, disconnect_google_oauth
# ============================================================================

"""
Layanan Koneksi Pengirim Email via Google OAuth 2.0 + Gmail REST API
Divisi TDC PT PLN Nusantara Power Services.

Fitur Keamanan:
- Least-privilege scope: hanya `gmail.send`, `userinfo.email`, dan `openid` (TIDAK membaca kotak masuk).
- PKCE (S256) + `state` kriptografis 256-bit single-use di `StateBackend` terikat pada `admin_user_id`.
- `refresh_token` & `access_token` terenkripsi Fernet (`enc:v1:`) di `reservasi.settings`.
- Zero dependensi baru: memakai `httpx` + `email.mime` stdlib.
"""

from __future__ import annotations

import base64
import hashlib
import logging
import os
import secrets
import threading
import time
import urllib.parse
from email.message import Message
from email.utils import formataddr, parseaddr
from typing import Any, Dict, Optional, Sequence, Tuple

import httpx
from fastapi import Request
from sqlalchemy.orm import Session

from config.timeutil import now_wib
from models.tdc_reservasi import Setting
from services.audit_service import record_audit
from services.crypto_service import decrypt_secret, encrypt_secret
from services.state_backend import get_state_backend
from services.ttl_cache import invalidate_cache

logger = logging.getLogger("TDCGoogleOAuthEmail")

GOOGLE_AUTH_ENDPOINT = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_ENDPOINT = "https://oauth2.googleapis.com/token"
GOOGLE_USERINFO_ENDPOINT = "https://www.googleapis.com/oauth2/v2/userinfo"
GOOGLE_REVOKE_ENDPOINT = "https://oauth2.googleapis.com/revoke"
GMAIL_SEND_ENDPOINT = "https://gmail.googleapis.com/gmail/v1/users/me/messages/send"

GOOGLE_OAUTH_SCOPES: Tuple[str, ...] = (
    "https://www.googleapis.com/auth/gmail.send",
    "https://www.googleapis.com/auth/userinfo.email",
    "openid",
)

_STATE_PREFIX = "google_oauth_email:"
_SHARED_TOKEN_CACHE_KEY = "oauth:gmail_access_token"
_ACCESS_TOKEN_CACHE_TTL_MAX = 2800  # < 50 menit

_TOKEN_LOCK = threading.Lock()
_ACCESS_TOKEN_CACHE: Dict[str, Any] = {}

GOOGLE_OAUTH_SETTING_KEYS: Tuple[str, ...] = (
    "google_oauth_email",
    "google_oauth_refresh_token",
    "google_oauth_access_token",
    "google_oauth_connected_by",
    "google_oauth_connected_at",
    "google_oauth_last_error",
)

GOOGLE_OAUTH_APP_KEYS: Tuple[str, ...] = (
    "google_oauth_client_id",
    "google_oauth_client_secret",
)


class GoogleOAuthEmailError(RuntimeError):
    """Kesalahan terkontrol pada alur Google OAuth 2.0 / Gmail API."""


def clear_google_oauth_token_cache() -> None:
    with _TOKEN_LOCK:
        _ACCESS_TOKEN_CACHE.clear()
    try:
        from config.settings import settings

        if settings.redis_url:
            get_state_backend().delete(_SHARED_TOKEN_CACHE_KEY)
    except Exception:
        pass


def _get_cached_access_token() -> Optional[Tuple[str, str]]:
    try:
        from config.settings import settings

        if settings.redis_url:
            shared = get_state_backend().get_json(_SHARED_TOKEN_CACHE_KEY)
            if isinstance(shared, dict):
                c_email = str(shared.get("email") or "").strip()
                c_tok = decrypt_secret(str(shared.get("access_token_enc") or "")).strip()
                if c_email and c_tok:
                    return c_email, c_tok
            return None
    except Exception:
        pass
    with _TOKEN_LOCK:
        cached_tok = _ACCESS_TOKEN_CACHE.get("access_token")
        cached_email = _ACCESS_TOKEN_CACHE.get("email")
        exp_at = float(_ACCESS_TOKEN_CACHE.get("expires_at") or 0)
        if cached_tok and cached_email and time.monotonic() < exp_at:
            return str(cached_email), str(cached_tok)
    return None


def _set_cached_access_token(email: str, access_token: str, ttl_seconds: int) -> None:
    ttl_clean = max(60, int(ttl_seconds))
    try:
        from config.settings import settings

        if settings.redis_url:
            get_state_backend().set_json(
                _SHARED_TOKEN_CACHE_KEY,
                {"email": email, "access_token_enc": encrypt_secret(access_token)},
                ttl_seconds=ttl_clean,
            )
            return
    except Exception:
        pass
    with _TOKEN_LOCK:
        _ACCESS_TOKEN_CACHE.clear()
        _ACCESS_TOKEN_CACHE.update({
            "email": email,
            "access_token": access_token,
            "expires_at": time.monotonic() + ttl_clean,
        })


def get_google_oauth_app_config(db: Optional[Session] = None) -> Tuple[str, str]:
    """Ambil Client ID & Client Secret: prioritas DB `reservasi.settings` -> fallback `.env`."""
    from config.settings import settings

    rows = _read_oauth_db_rows(db=db)
    db_cid = rows.get("google_oauth_client_id", "").strip()
    db_csec = decrypt_secret(rows.get("google_oauth_client_secret", "")).strip()
    env_cid = settings.google_oauth_client_id
    env_csec = settings.google_oauth_client_secret
    return (db_cid or env_cid), (db_csec or env_csec)


def is_google_oauth_app_configured(db: Optional[Session] = None) -> bool:
    cid, csec = get_google_oauth_app_config(db=db)
    return bool(cid and csec)


def save_google_oauth_app_config(
    db: Session,
    client_id: str,
    client_secret: Optional[str],
    admin: Dict[str, Any],
    request: Optional[Request] = None,
) -> Dict[str, Any]:
    """Simpan Client ID & Client Secret (terenkripsi Fernet) ke `reservasi.settings`."""
    clean_cid = (client_id or "").strip()
    if not clean_cid or any(ch.isspace() for ch in clean_cid):
        raise GoogleOAuthEmailError("Client ID Google OAuth wajib diisi dan tidak boleh mengandung spasi.")

    clean_secret = (client_secret or "").strip()
    if not clean_secret or clean_secret == "********":
        from config.settings import settings
        rows = _read_oauth_db_rows(db=db)
        existing_secret = decrypt_secret(rows.get("google_oauth_client_secret", "")).strip()
        clean_secret = existing_secret or settings.google_oauth_client_secret

    if not clean_secret:
        raise GoogleOAuthEmailError("Client Secret Google OAuth wajib diisi.")

    _upsert_setting(db, "google_oauth_client_id", clean_cid, group="email_oauth")
    _upsert_setting(db, "google_oauth_client_secret", encrypt_secret(clean_secret), group="email_oauth")

    actor = _admin_actor_label(admin)
    record_audit(
        "UPDATE_EMAIL_SETTINGS",
        "Pengaturan",
        None,
        f"Memperbarui kredensial aplikasi Google OAuth (Client ID: {clean_cid[:18]}...) oleh {actor}",
        admin,
        request=request,
        db=db,
    )
    db.commit()
    invalidate_cache("setting:")
    clear_google_oauth_token_cache()
    return {"configured_app": True, "client_id": clean_cid, "has_client_secret": True}


def resolve_redirect_uri(request: Optional[Request] = None) -> str:
    """
    Resolusi Redirect URI OAuth 2.0 kanonik (F-47):
    1. `GOOGLE_OAUTH_REDIRECT_URI` eksplisit
    2. `PUBLIC_BASE_URL` / `APP_BASE_URL` eksplisit (atau wajib di `is_strict_env()` — anti-Host spoofing)
    3. Fallback localhost/127.0.0.1 dari request hanya di dev/test tanpa `PUBLIC_BASE_URL`
    """
    from config.settings import is_strict_env, settings

    env_redir = settings.google_oauth_redirect_uri
    if env_redir:
        return env_redir
    explicit_base = (os.getenv("PUBLIC_BASE_URL") or os.getenv("APP_BASE_URL") or "").strip().rstrip("/")
    if explicit_base and explicit_base.startswith(("http://", "https://")) and "<" not in explicit_base and ">" not in explicit_base:
        return f"{explicit_base}/api/settings/email-oauth/callback"
    if is_strict_env():
        strict_base = settings.public_base_url
        if strict_base and strict_base.startswith(("http://", "https://")):
            return f"{strict_base}/api/settings/email-oauth/callback"
    if request is not None:
        host_lower = (request.url.hostname or "").lower()
        if host_lower in ("127.0.0.1", "localhost", "testserver"):
            req_base = str(request.base_url).rstrip("/")
            return f"{req_base}/api/settings/email-oauth/callback"
    app_base = settings.public_base_url
    if app_base and "<" not in app_base and ">" not in app_base:
        return f"{app_base}/api/settings/email-oauth/callback"
    return "http://127.0.0.1:8000/api/settings/email-oauth/callback"


def _upsert_setting(db: Session, var_name: str, val: str, group: str = "email_oauth") -> None:
    row = db.query(Setting).filter(Setting.setting_variable == var_name).first()
    if row:
        row.setting_value = val
    else:
        db.add(Setting(setting_group=group, setting_variable=var_name, setting_value=val))


def _delete_settings(db: Session, keys: Sequence[str]) -> None:
    if not keys:
        return
    db.query(Setting).filter(Setting.setting_variable.in_(list(keys))).delete(synchronize_session=False)


def _read_oauth_db_rows(db: Optional[Session] = None) -> Dict[str, str]:
    result: Dict[str, str] = {}
    own_session = db is None
    try:
        if own_session:
            from config.database import SessionLocal
            db = SessionLocal()
        target_keys = ("email_transport_mode",) + GOOGLE_OAUTH_SETTING_KEYS + GOOGLE_OAUTH_APP_KEYS
        rows = db.query(Setting).filter(Setting.setting_variable.in_(list(target_keys))).all()
        for r in rows:
            if r.setting_variable and r.setting_value is not None:
                result[str(r.setting_variable).strip()] = str(r.setting_value).strip()
    except Exception as exc:
        logger.debug("Gagal membaca setting Google OAuth: %s", exc)
    finally:
        if own_session and db is not None:
            db.close()
    return result


# Menentukan mode transport email aktif (google_oauth atau smtp) dari status token DB
def get_email_transport_mode(db: Optional[Session] = None) -> str:
    rows = _read_oauth_db_rows(db=db)
    mode = rows.get("email_transport_mode", "").strip().lower()
    has_refresh = bool(rows.get("google_oauth_refresh_token", "").strip())
    has_email = bool(rows.get("google_oauth_email", "").strip())
    if mode == "google_oauth" and has_refresh and has_email:
        return "google_oauth"
    return "smtp"


def is_google_oauth_active(db: Optional[Session] = None) -> bool:
    return get_email_transport_mode(db=db) == "google_oauth"


# Mengembalikan status koneksi Google OAuth 2.0, sumber konfigurasi app, dan redirect URI
def get_google_oauth_status(db: Optional[Session] = None, request: Optional[Request] = None) -> Dict[str, Any]:
    rows = _read_oauth_db_rows(db=db)
    email = rows.get("google_oauth_email", "").strip()
    has_refresh = bool(rows.get("google_oauth_refresh_token", "").strip())
    connected = bool(email and has_refresh)
    raw_mode = rows.get("email_transport_mode", "").strip().lower()
    transport_mode = "google_oauth" if (raw_mode == "google_oauth" and connected) else "smtp"

    from config.settings import settings
    db_cid = rows.get("google_oauth_client_id", "").strip()
    db_csec = decrypt_secret(rows.get("google_oauth_client_secret", "")).strip()
    env_cid = settings.google_oauth_client_id
    env_csec = settings.google_oauth_client_secret
    eff_cid = db_cid or env_cid
    eff_csec = db_csec or env_csec
    app_source = "db_settings" if (db_cid and db_csec) else ("env" if (env_cid and env_csec) else "unconfigured")

    return {
        "configured_app": bool(eff_cid and eff_csec),
        "app_config_source": app_source,
        "client_id": eff_cid,
        "has_client_secret": bool(eff_csec),
        "connected": connected,
        "active": transport_mode == "google_oauth",
        "transport_mode": transport_mode,
        "email": email,
        "connected_by": rows.get("google_oauth_connected_by", "").strip(),
        "connected_at": rows.get("google_oauth_connected_at", "").strip(),
        "last_error": rows.get("google_oauth_last_error", "").strip(),
        "redirect_uri": resolve_redirect_uri(request),
        "scopes": ["gmail.send", "userinfo.email", "openid"],
    }


# Memulai alur otorisasi Google OAuth 2.0 + PKCE dan menyimpan state single-use di StateBackend
def start_google_oauth_flow(
    admin: Dict[str, Any],
    request: Optional[Request] = None,
    popup: bool = False,
    db: Optional[Session] = None,
) -> Dict[str, str]:
    client_id, client_secret = get_google_oauth_app_config(db=db)
    if not client_id or not client_secret:
        raise GoogleOAuthEmailError(
            "Client ID & Client Secret Google OAuth belum diisi. Tempelkan pada Pengaturan Sistem terlebih dahulu."
        )
    admin_user_id = int(admin.get("id_user") or admin.get("user_id") or 0)
    if admin_user_id <= 0:
        raise GoogleOAuthEmailError("Identitas Administrator tidak valid untuk memulai otorisasi OAuth.")

    state = secrets.token_urlsafe(32)
    code_verifier = secrets.token_urlsafe(64)
    digest = hashlib.sha256(code_verifier.encode("ascii")).digest()
    code_challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    redirect_uri = resolve_redirect_uri(request)

    get_state_backend().set_json(
        f"{_STATE_PREFIX}{state}",
        {
            "admin_user_id": admin_user_id,
            "admin_nid": str(admin.get("nid") or admin.get("username") or ""),
            "code_verifier": code_verifier,
            "redirect_uri": redirect_uri,
            "popup": bool(popup),
            "created_at": now_wib().isoformat(),
        },
        ttl_seconds=600,
    )

    params = {
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": " ".join(GOOGLE_OAUTH_SCOPES),
        "state": state,
        "code_challenge": code_challenge,
        "code_challenge_method": "S256",
        "access_type": "offline",
        "prompt": "consent select_account",
        "include_granted_scopes": "true",
    }
    auth_url = f"{GOOGLE_AUTH_ENDPOINT}?{urllib.parse.urlencode(params)}"
    return {"auth_url": auth_url, "redirect_uri": redirect_uri, "state": state}


# Memvalidasi serta mengonsumsi state single-use PKCE milik admin pemulai otorisasi
def consume_and_validate_state(state: str, admin: Dict[str, Any]) -> Dict[str, Any]:
    clean_state = (state or "").strip()
    if not clean_state:
        raise GoogleOAuthEmailError("Parameter state OAuth tidak ditemukan.")
    saved = get_state_backend().pop_json(f"{_STATE_PREFIX}{clean_state}")
    if not saved:
        raise GoogleOAuthEmailError("State OAuth tidak valid atau sudah kedaluwarsa. Silakan ulangi koneksi.")
    expected_uid = int(saved.get("admin_user_id") or -1)
    current_uid = int(admin.get("id_user") or admin.get("user_id") or 0)
    if expected_uid <= 0 or current_uid != expected_uid:
        raise GoogleOAuthEmailError("Sesi Administrator tidak cocok dengan pemulai otorisasi Google OAuth.")
    return saved


def _admin_actor_label(admin: Dict[str, Any]) -> str:
    nid = str(admin.get("nid") or admin.get("username") or "").strip()
    nama = str(admin.get("nama_lengkap") or admin.get("fullname") or "").strip()
    if nid and nama and nid.lower() != nama.lower():
        return f"{nid} ({nama})"[:120]
    return (nid or nama or "ADMIN")[:120]


# Menukar kode otorisasi Google dengan token OAuth dan menyimpannya terenkripsi Fernet
def complete_google_oauth_callback(
    db: Session,
    code: str,
    state_data: Dict[str, Any],
    admin: Dict[str, Any],
    request: Optional[Request] = None,
) -> Dict[str, Any]:
    client_id, client_secret = get_google_oauth_app_config(db=db)
    if not client_id or not client_secret:
        raise GoogleOAuthEmailError("Konfigurasi Client ID / Client Secret Google OAuth tidak lengkap.")
    clean_code = (code or "").strip()
    if not clean_code:
        raise GoogleOAuthEmailError("Kode otorisasi Google tidak ditemukan.")

    try:
        with httpx.Client(timeout=15.0) as client:
            tok_resp = client.post(
                GOOGLE_TOKEN_ENDPOINT,
                data={
                    "code": clean_code,
                    "client_id": client_id,
                    "client_secret": client_secret,
                    "redirect_uri": state_data["redirect_uri"],
                    "code_verifier": state_data["code_verifier"],
                    "grant_type": "authorization_code",
                },
                headers={"Accept": "application/json"},
            )
            if tok_resp.status_code >= 400:
                try:
                    err_body = tok_resp.json()
                    desc = err_body.get("error_description") or err_body.get("error") or tok_resp.text[:200]
                except Exception:
                    desc = tok_resp.text[:200]
                raise GoogleOAuthEmailError(f"Penukaran kode OAuth gagal: {desc}")

            tok_json = tok_resp.json()
            access_token = str(tok_json.get("access_token") or "").strip()
            refresh_token = str(tok_json.get("refresh_token") or "").strip()
            expires_in = int(tok_json.get("expires_in") or 3600)
            if not access_token:
                raise GoogleOAuthEmailError("Google tidak mengembalikan access_token yang valid.")

            ui_resp = client.get(
                GOOGLE_USERINFO_ENDPOINT,
                headers={"Authorization": f"Bearer {access_token}", "Accept": "application/json"},
            )
            if ui_resp.status_code >= 400:
                raise GoogleOAuthEmailError("Gagal mengambil profil email akun Google terhubung.")
            ui_json = ui_resp.json()
            email = str(ui_json.get("email") or "").strip()
            if not email or "@" not in email:
                raise GoogleOAuthEmailError("Akun Google tidak memiliki alamat email yang valid.")
            if ui_json.get("verified_email") is False:
                raise GoogleOAuthEmailError("Email akun Google belum terverifikasi.")
    except GoogleOAuthEmailError:
        raise
    except Exception as exc:
        raise GoogleOAuthEmailError(f"Gagal menghubungi layanan Google OAuth: {exc}") from exc

    if not refresh_token:
        existing_rows = _read_oauth_db_rows(db=db)
        if existing_rows.get("google_oauth_email", "").strip().lower() == email.lower():
            existing_dec = decrypt_secret(existing_rows.get("google_oauth_refresh_token", ""))
            if existing_dec:
                refresh_token = existing_dec
    if not refresh_token:
        raise GoogleOAuthEmailError(
            "Google tidak mengembalikan refresh_token (offline access). Cabut akses aplikasi di akun Google lalu coba lagi."
        )

    connected_by = _admin_actor_label(admin)
    connected_at = now_wib().strftime("%Y-%m-%d %H:%M:%S WIB")

    _upsert_setting(db, "email_transport_mode", "google_oauth")
    _upsert_setting(db, "google_oauth_email", email)
    _upsert_setting(db, "google_oauth_refresh_token", encrypt_secret(refresh_token))
    _upsert_setting(db, "google_oauth_access_token", encrypt_secret(access_token))
    _upsert_setting(db, "google_oauth_connected_by", connected_by)
    _upsert_setting(db, "google_oauth_connected_at", connected_at)
    _upsert_setting(db, "google_oauth_last_error", "")

    record_audit(
        "CONNECT_GOOGLE_EMAIL_OAUTH",
        "Pengaturan",
        None,
        f"Menghubungkan akun pengirim email Google OAuth ({email}) oleh {connected_by}",
        admin,
        request=request,
        db=db,
    )
    db.commit()
    invalidate_cache("setting:")

    ttl_cache = min(max(60, expires_in - 120), _ACCESS_TOKEN_CACHE_TTL_MAX)
    _set_cached_access_token(email, access_token, ttl_cache)

    return {
        "email": email,
        "connected_by": connected_by,
        "connected_at": connected_at,
    }


def _persist_oauth_error(msg: str) -> None:
    try:
        from config.database import SessionLocal
        db = SessionLocal()
        try:
            _upsert_setting(db, "google_oauth_last_error", msg[:240])
            db.commit()
            invalidate_cache("setting:")
        finally:
            db.close()
    except Exception:
        pass


def _refresh_access_token(db: Optional[Session] = None, force_refresh: bool = False) -> Tuple[str, str]:
    if not force_refresh:
        hit = _get_cached_access_token()
        if hit is not None:
            return hit

    rows = _read_oauth_db_rows(db=db)
    email = rows.get("google_oauth_email", "").strip()
    enc_refresh = rows.get("google_oauth_refresh_token", "").strip()
    refresh_token = decrypt_secret(enc_refresh).strip()
    if not email or not refresh_token:
        raise GoogleOAuthEmailError("Akun Google OAuth belum terhubung.")

    client_id, client_secret = get_google_oauth_app_config(db=db)
    if not client_id or not client_secret:
        raise GoogleOAuthEmailError(
            "Client ID / Client Secret Google OAuth belum tersedia di database maupun server."
        )

    try:
        with httpx.Client(timeout=15.0) as client:
            resp = client.post(
                GOOGLE_TOKEN_ENDPOINT,
                data={
                    "client_id": client_id,
                    "client_secret": client_secret,
                    "refresh_token": refresh_token,
                    "grant_type": "refresh_token",
                },
                headers={"Accept": "application/json"},
            )
    except Exception as exc:
        raise GoogleOAuthEmailError(f"Gagal menyegarkan token Google OAuth: {exc}") from exc

    if resp.status_code >= 400:
        err_code = ""
        err_desc = ""
        try:
            j = resp.json()
            err_code = str(j.get("error") or "").strip().lower()
            err_desc = str(j.get("error_description") or "").strip()
        except Exception:
            err_desc = resp.text[:200]
        if err_code == "invalid_grant":
            revoked_msg = "Izin Google dicabut/kedaluwarsa — klik Hubungkan Ulang Akun Google"
            clear_google_oauth_token_cache()
            _persist_oauth_error(revoked_msg)
            raise GoogleOAuthEmailError(revoked_msg)
        raise GoogleOAuthEmailError(f"Refresh token Google gagal: {err_desc or err_code or resp.status_code}")

    tok_json = resp.json()
    new_access = str(tok_json.get("access_token") or "").strip()
    expires_in = int(tok_json.get("expires_in") or 3600)
    if not new_access:
        raise GoogleOAuthEmailError("Respons refresh token Google tidak menyertakan access_token.")

    ttl_cache = min(max(60, expires_in - 120), _ACCESS_TOKEN_CACHE_TTL_MAX)
    _set_cached_access_token(email, new_access, ttl_cache)
    return email, new_access


def _apply_oauth_sender_header(mime_msg: Message, oauth_email: str) -> None:
    current_from = str(mime_msg.get("From") or "").strip()
    display_name, _ = parseaddr(current_from)
    formatted = formataddr((display_name, oauth_email)) if display_name else oauth_email
    if "From" in mime_msg:
        mime_msg.replace_header("From", formatted)
    else:
        mime_msg["From"] = formatted


def send_via_google_oauth(mime_msg: Message, db: Optional[Session] = None) -> Tuple[bool, str]:
    """Kirim pesan MIME lengkap (HTML, inline CID, attachment, CC, Reply-To) melalui Gmail API."""
    try:
        oauth_email, access_token = _refresh_access_token(db=db, force_refresh=False)
    except GoogleOAuthEmailError as exc:
        return False, str(exc)

    _apply_oauth_sender_header(mime_msg, oauth_email)
    raw_b64 = base64.urlsafe_b64encode(mime_msg.as_bytes()).decode("ascii")
    to_display = str(mime_msg.get("To") or "-")

    try:
        with httpx.Client(timeout=20.0) as client:
            resp = client.post(
                GMAIL_SEND_ENDPOINT,
                headers={
                    "Authorization": f"Bearer {access_token}",
                    "Content-Type": "application/json",
                },
                json={"raw": raw_b64},
            )
            if resp.status_code == 401:
                clear_google_oauth_token_cache()
                oauth_email, access_token = _refresh_access_token(db=db, force_refresh=True)
                _apply_oauth_sender_header(mime_msg, oauth_email)
                raw_b64 = base64.urlsafe_b64encode(mime_msg.as_bytes()).decode("ascii")
                resp = client.post(
                    GMAIL_SEND_ENDPOINT,
                    headers={
                        "Authorization": f"Bearer {access_token}",
                        "Content-Type": "application/json",
                    },
                    json={"raw": raw_b64},
                )
    except GoogleOAuthEmailError as exc:
        return False, str(exc)
    except Exception as exc:
        return False, f"Gagal mengirim email via Gmail API: {exc}"

    if resp.status_code >= 400:
        err_msg = ""
        try:
            j = resp.json()
            err_obj = j.get("error") if isinstance(j.get("error"), dict) else {}
            err_msg = str(err_obj.get("message") or j.get("error_description") or j.get("error") or resp.text[:200])
        except Exception:
            err_msg = resp.text[:200]
        return False, f"Gmail API menolak pengiriman ({resp.status_code}): {err_msg}"

    return True, f"Email berhasil dikirim ke {to_display} via Gmail API (Google OAuth: {oauth_email})"


# Mencabut token Google OAuth aktif, menghapus kredensial dari DB, dan mengembalikan transport ke SMTP
def disconnect_google_oauth(db: Session, admin: Dict[str, Any], request: Optional[Request] = None) -> Dict[str, Any]:
    rows = _read_oauth_db_rows(db=db)
    old_email = rows.get("google_oauth_email", "").strip()
    token_to_revoke = (
        decrypt_secret(rows.get("google_oauth_refresh_token", "")).strip()
        or decrypt_secret(rows.get("google_oauth_access_token", "")).strip()
    )
    if token_to_revoke:
        try:
            with httpx.Client(timeout=6.0) as client:
                client.post(GOOGLE_REVOKE_ENDPOINT, data={"token": token_to_revoke})
        except Exception:
            pass

    _delete_settings(db, GOOGLE_OAUTH_SETTING_KEYS)
    _upsert_setting(db, "email_transport_mode", "smtp")
    clear_google_oauth_token_cache()

    actor = _admin_actor_label(admin)
    record_audit(
        "DISCONNECT_GOOGLE_EMAIL_OAUTH",
        "Pengaturan",
        None,
        f"Memutuskan koneksi akun Google OAuth ({old_email or '-'}) dan kembali ke mode SMTP oleh {actor}",
        admin,
        request=request,
        db=db,
    )
    db.commit()
    invalidate_cache("setting:")
    return {"disconnected_email": old_email, "transport_mode": "smtp"}
