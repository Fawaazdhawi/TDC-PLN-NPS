# ============================================================================
# KATEGORI        : BACKEND CONTROLLER - SETTINGS, CMS PAGES, OAUTH & KONTAK
# FUNGSI          : Endpoint pengaturan publik/admin (kontak 01-04 & SMTP terenkripsi),
#                   alur Google OAuth 2.0 pengirim email, CMS halaman bersanitasi nh3,
#                   serta formulir pesan kontak sekretariat TDC.
# CARI            : [CARI: pengaturan sistem, kontak 01-04, google oauth email, CMS pages, nh3 sanitasi, contact send]
# TITIK UBAH UTAMA: _clean_page_body, get_public_settings, get_settings, save_settings, start_email_oauth, email_oauth_callback, list_pages, send_contact_message
# ============================================================================

import os
import re
import html
import secrets
import urllib.parse
from datetime import timedelta
from typing import Any, Dict, Optional
import nh3
from fastapi import APIRouter, BackgroundTasks, Body, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from config.database import get_db
from config.paths import PUBLIC_TDC_DIR
from config.timeutil import iso_utc
from models.tdc_reservasi import EmailLogReservasi, Page, Setting
from services.ai_copilot_service import invalidate_ai_settings_cache
from services.audit_service import _client_ip as _safe_client_ip, record_audit
from services.crypto_service import encrypt_secret
from services.export_security import build_content_disposition
from services.rbac_middleware import get_tdc_user_optional, require_reservasi_admin
from services.reservasi.email_service import (
    get_smtp_config,
    get_email_routing_config,
    smtp_override_matches_stored,
    validate_email_list_input,
    validate_smtp_target,
    parse_email_list,
    test_smtp_connection,
    test_google_oauth_connection,
    send_email_message,
    _log_email_record,
)
from services.reservasi.google_oauth_email import (
    GoogleOAuthEmailError,
    complete_google_oauth_callback,
    consume_and_validate_state,
    disconnect_google_oauth,
    get_google_oauth_status,
    is_google_oauth_active,
    save_google_oauth_app_config,
    start_google_oauth_flow,
)
from services.reservasi.media_helper import (
    PORTAL_DOC_FOLDER,
    build_range_media_response,
    persist_prepared_portal_document,
    persist_prepared_portal_media,
    prepare_uploaded_portal_document,
    prepare_uploaded_portal_media,
    read_uploaded_media,
)
from services.reservasi.portal_cms_service import (
    ensure_default_pages_seeded,
    get_portal_cms,
    reset_portal_cms,
    save_portal_cms,
)
from services.reservasi.training_catalog_service import get_training_catalog_public
from services.reservasi.realtime import broadcast_event
from services.state_backend import get_state_backend
from services.task_queue_backend import get_task_queue_backend
from services.ttl_cache import cached_call, invalidate_cache

router = APIRouter(tags=["Manajemen TDC - Settings & Pages"])


class PageCreateRequest(BaseModel):
    page_title: str
    page_title_en: Optional[str] = None
    page_body: Optional[str] = ""
    page_body_en: Optional[str] = ""
    slug: str
    active: Optional[int] = 1


class PageUpdateRequest(BaseModel):
    page_title: Optional[str] = None
    page_title_en: Optional[str] = None
    page_body: Optional[str] = None
    page_body_en: Optional[str] = None
    active: Optional[int] = None


_HTML_TAG_RE = re.compile(r"<[^>]+>")
_NH3_ALLOWED_TAGS = {
    "p", "br", "strong", "b", "em", "i", "u", "s", "del",
    "h1", "h2", "h3", "h4", "h5", "h6",
    "ul", "ol", "li", "blockquote", "pre", "code",
    "a", "img", "table", "thead", "tbody", "tr", "th", "td",
    "hr", "span", "div", "figure", "figcaption", "sub", "sup",
}
_NH3_ALLOWED_ATTRS = {
    "a": {"href", "title", "target"},
    "img": {"src", "alt", "title", "width", "height"},
    "th": {"colspan", "rowspan"},
    "td": {"colspan", "rowspan"},
}
_NH3_ALLOWED_URL_SCHEMES = {"http", "https", "mailto"}


def _clean_page_body(raw_html: Optional[str]) -> str:
    """Sanitasi HTML CMS berbasis Rust `nh3` allowlist tag/atribut/skema (tahan XSS & membuang data: base64)."""
    txt = str(raw_html or "")
    if not txt:
        return ""
    cleaned = nh3.clean(
        txt,
        tags=_NH3_ALLOWED_TAGS,
        attributes=_NH3_ALLOWED_ATTRS,
        url_schemes=_NH3_ALLOWED_URL_SCHEMES,
        link_rel="noopener noreferrer",
        strip_comments=True,
    )
    # Buang tag <img> kosong sisa strip src="data:..." serta paragraf kosong
    cleaned = re.sub(r"<img(?![^>]*\bsrc=)[^>]*>", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"<p>\s*(?:&nbsp;|\s|<br\s*/?>)*\s*</p>", "", cleaned, flags=re.IGNORECASE)
    return cleaned.strip()


def _plain_summary(raw_html: Optional[str], max_len: int = 180) -> str:
    cleaned = _clean_page_body(raw_html)
    plain = html.unescape(_HTML_TAG_RE.sub(" ", cleaned))
    plain = re.sub(r"\s+", " ", plain).strip()
    if len(plain) > max_len:
        return plain[: max_len - 1].rstrip() + "…"
    return plain


class TestEmailRequest(BaseModel):
    to_email: str = Field(..., min_length=3, max_length=254)
    mode: Optional[str] = Field(None, max_length=32)
    host: Optional[str] = Field(None, max_length=255)
    port: Optional[int] = None
    user: Optional[str] = Field(None, max_length=255)
    password: Optional[str] = Field(None, max_length=255)
    use_tls: Optional[bool] = None
    use_ssl: Optional[bool] = None
    from_email: Optional[str] = Field(None, max_length=255)
    from_name: Optional[str] = Field(None, max_length=255)


class ContactMessageRequest(BaseModel):
    nama: str = Field(..., min_length=1, max_length=120)
    email: Optional[str] = Field("", max_length=180)
    kontak: str = Field(..., min_length=1, max_length=50)
    unit: Optional[str] = Field("", max_length=150)
    subjek: Optional[str] = Field("Pertanyaan Reservasi Ruangan", max_length=150)
    pesan: str = Field(..., min_length=1, max_length=2000)
    website: Optional[str] = Field("", max_length=200)  # Honeypot anti-bot


# Allowlist eksplisit kunci pengaturan publik (F-43: ganti denylist menjadi allowlist)
_PUBLIC_SETTING_ALLOWLIST = frozenset({
    "app_name",
    "company_name",
    "company_address",
    "company_telp",
    "company_email",
    "company_website",
    "company_whatsapp",
    "portal_tagline",
    "portal_footer",
    "operational_hours",
    "contact_pic_name",
    "contact_pic_role",
    "contact_whatsapp_number",
    "contact_whatsapp_display",
    "contact_email_primary",
    "contact_email_marketing",
    "contact_email_general",
    "contact_fax",
    "contact_jakarta_address",
})

_SAVEABLE_SETTING_ALLOWLIST = _PUBLIC_SETTING_ALLOWLIST | frozenset({
    "email_transport_mode",
    "smtp_host",
    "smtp_port",
    "smtp_user",
    "smtp_password",
    "smtp_from_email",
    "smtp_from_name",
    "smtp_use_tls",
    "smtp_use_ssl",
    "smtp_mock",
    "email_routing_contact_to",
    "email_routing_booking_notify_to",
    "email_routing_cert_cc",
})


# Mengembalikan pengaturan publik non-sensitif berdasarkan allowlist ketat (termasuk kontak 01-04)
@router.get("/api/setting", summary="Daftar Pengaturan Publik (Non-Sensitif)")
def get_public_settings(db: Session = Depends(get_db)):
    def _load() -> Dict[str, Any]:
        rows = (
            db.query(Setting)
            .filter(Setting.setting_variable.in_(list(_PUBLIC_SETTING_ALLOWLIST)))
            .all()
        )
        data_dict = {
            r.setting_variable: r.setting_value
            for r in rows
            if r.setting_variable in _PUBLIC_SETTING_ALLOWLIST
        }
        return {"status": True, "message": "Pengaturan publik berhasil dimuat", "data": data_dict}

    return cached_call("setting:public", _load, ttl_seconds=45.0)


_MASKED_SECRET_VARS = {
    "smtp_password",
    "ai_api_key",
    "ai_omniroute_api_key",
    "ai_gemini_api_key",
    "google_oauth_refresh_token",
    "google_oauth_access_token",
    "google_oauth_client_secret",
}


@router.get("/api/settings", summary="Daftar Pengaturan Aplikasi Lengkap (Admin)")
def get_settings(db: Session = Depends(get_db), admin=Depends(require_reservasi_admin)):
    def _load() -> Dict[str, Any]:
        rows = db.query(Setting).all()
        data_dict: Dict[str, Any] = {
            "has_smtp_password": False,
            "has_ai_api_key": False,
            "has_google_oauth_token": False,
            "has_google_oauth_client_secret": False,
        }
        data_list = []
        for r in rows:
            is_secret = r.setting_variable in _MASKED_SECRET_VARS
            val = "" if is_secret else r.setting_value
            if r.setting_variable == "smtp_password":
                data_dict["has_smtp_password"] = bool(r.setting_value)
            elif r.setting_variable == "google_oauth_refresh_token":
                data_dict["has_google_oauth_token"] = bool(r.setting_value)
            elif r.setting_variable == "google_oauth_client_secret":
                data_dict["has_google_oauth_client_secret"] = bool(r.setting_value)
            elif r.setting_variable in ("ai_api_key", "ai_omniroute_api_key", "ai_gemini_api_key") and r.setting_value:
                data_dict["has_ai_api_key"] = True
            data_dict[r.setting_variable] = val
            data_list.append({
                "setting_id": r.setting_id,
                "setting_group": r.setting_group,
                "setting_variable": r.setting_variable,
                "setting_value": val,
                "setting_description": r.setting_description,
            })
        return {"status": True, "message": "Pengaturan berhasil dimuat", "data": data_dict, "items": data_list}

    return cached_call("setting:admin", _load, ttl_seconds=20.0)


_LONG_TEXT_SETTINGS = frozenset({"company_address", "contact_jakarta_address", "portal_footer"})
_MEDIUM_TEXT_SETTINGS = frozenset({
    "app_name",
    "company_name",
    "company_telp",
    "company_email",
    "portal_tagline",
    "operational_hours",
    "contact_pic_name",
    "contact_pic_role",
    "contact_whatsapp_display",
    "contact_email_primary",
    "contact_email_marketing",
    "contact_email_general",
    "contact_fax",
})


def _normalize_website_url(raw_val: str) -> str:
    val = str(raw_val or "").strip()
    if not val:
        return ""
    low = val.lower()
    if low.startswith(("javascript:", "data:", "vbscript:", "file:")):
        raise HTTPException(status_code=400, detail="Skema URL website tidak diizinkan.")
    if "://" in val:
        if not low.startswith(("http://", "https://")):
            raise HTTPException(status_code=400, detail="URL website wajib diawali http:// atau https://.")
    else:
        if re.match(r"^[a-z][a-z0-9+.-]*:", low):
            raise HTTPException(status_code=400, detail="Skema URL website tidak valid.")
        val = "https://" + val.lstrip("/")
    if len(val) > 300:
        raise HTTPException(status_code=400, detail="URL website maksimal 300 karakter.")
    return val


def _normalize_wa_digits(raw_val: str) -> str:
    digits = re.sub(r"\D+", "", str(raw_val or ""))
    if not digits:
        return ""
    if digits.startswith("0"):
        digits = "62" + digits[1:]
    if len(digits) > 24:
        raise HTTPException(status_code=400, detail="Nomor WhatsApp maksimal 24 digit.")
    return digits


# Menyimpan pengaturan aplikasi dengan validasi allowlist, normalisasi WA/URL, & enkripsi secret Fernet
@router.post("/api/settings/save", summary="Simpan Pengaturan Aplikasi (Admin)")
def save_settings(
    request: Request,
    body: Dict[str, Any] = Body(default={}),
    db: Session = Depends(get_db),
    admin=Depends(require_reservasi_admin),
):
    settings_dict = body.get("settings", body) if isinstance(body, dict) else {}
    if not isinstance(settings_dict, dict):
        settings_dict = {}

    touched_email_keys = []
    touched_general_keys = []
    for var_name, var_val in settings_dict.items():
        v_key = str(var_name or "").strip()
        if not v_key:
            continue
        if (
            v_key in ("settings", "has_smtp_password", "has_ai_api_key", "has_google_oauth_token", "has_google_oauth_client_secret")
            or v_key.startswith(("google_oauth_", "ai_"))
        ):
            continue
        if v_key not in _SAVEABLE_SETTING_ALLOWLIST:
            raise HTTPException(
                status_code=400,
                detail=f"Kunci pengaturan tidak diizinkan: {v_key}",
            )
        val_str = str(var_val) if var_val is not None else ""
        if v_key in _LONG_TEXT_SETTINGS:
            val_str = val_str.strip()
            if len(val_str) > 300:
                raise HTTPException(status_code=400, detail=f"Panjang {v_key} maksimal 300 karakter.")
        elif v_key in _MEDIUM_TEXT_SETTINGS:
            val_str = val_str.strip()
            if len(val_str) > 160:
                raise HTTPException(status_code=400, detail=f"Panjang {v_key} maksimal 160 karakter.")
        elif v_key == "company_website":
            val_str = _normalize_website_url(val_str)
        elif v_key in ("contact_whatsapp_number", "company_whatsapp"):
            val_str = _normalize_wa_digits(val_str)

        if v_key == "email_transport_mode":
            mode_norm = val_str.strip().lower()
            if mode_norm not in ("smtp", "google_oauth"):
                raise HTTPException(status_code=400, detail="Mode transport email hanya boleh 'smtp' atau 'google_oauth'.")
            if mode_norm == "google_oauth":
                oauth_st = get_google_oauth_status(db=db, request=request)
                if not oauth_st.get("connected"):
                    raise HTTPException(
                        status_code=400,
                        detail="Akun Google belum terhubung. Klik 'Hubungkan Akun Google' terlebih dahulu.",
                    )
            val_str = mode_norm
            touched_email_keys.append("email_transport_mode")
        elif v_key.startswith("email_routing_"):
            normalized, invalid_tokens = validate_email_list_input(val_str)
            if invalid_tokens:
                raise HTTPException(
                    status_code=400,
                    detail=f"Format alamat email tidak valid pada {v_key}: {', '.join(invalid_tokens)}",
                )
            val_str = normalized
            touched_email_keys.append(v_key)
        elif v_key in _MASKED_SECRET_VARS:
            if val_str in ("", "********"):
                continue
            val_str = encrypt_secret(val_str)
            if v_key.startswith("smtp_"):
                touched_email_keys.append(f"{v_key}(updated)")
        elif v_key.startswith("smtp_"):
            touched_email_keys.append(v_key)
        else:
            touched_general_keys.append(v_key)

        s = db.query(Setting).filter(Setting.setting_variable == v_key).first()
        if s:
            s.setting_value = val_str
        else:
            db.add(Setting(setting_variable=v_key, setting_value=val_str))
    if touched_email_keys:
        record_audit(
            "UPDATE_EMAIL_SETTINGS",
            "Pengaturan",
            None,
            f"Memperbarui konfigurasi Pengirim / Routing Email ({', '.join(sorted(set(touched_email_keys)))})",
            admin,
            request,
            db=db,
        )
    if touched_general_keys:
        record_audit(
            "UPDATE_SYSTEM_SETTINGS",
            "Pengaturan",
            None,
            f"Memperbarui profil instansi & direktori kontak ({', '.join(sorted(set(touched_general_keys)))})",
            admin,
            request,
            db=db,
        )
    db.commit()
    invalidate_cache("setting:")
    invalidate_ai_settings_cache()
    try:
        from services.ai_tools_registry import invalidate_copilot_cache

        invalidate_copilot_cache()
    except Exception:
        pass
    broadcast_event("settings_updated", {})
    return {"status": True, "message": "Pengaturan aplikasi berhasil disimpan"}


@router.post("/api/settings/test-email", summary="Kirim Email Uji Coba (Google OAuth / SMTP) (Admin)")
def test_email(payload: TestEmailRequest, db: Session = Depends(get_db), admin=Depends(require_reservasi_admin)):
    req_mode = (payload.mode or "").strip().lower()
    if req_mode == "google_oauth" or (not req_mode and not payload.host and is_google_oauth_active(db=db)):
        ok, msg = test_google_oauth_connection(payload.to_email)
        return {"status": bool(ok), "message": msg, "mode": "google_oauth"}

    override = None
    if payload.host:
        target_port = payload.port or 587
        try:
            validate_smtp_target(payload.host, target_port)
        except ValueError as ssrf_err:
            raise HTTPException(status_code=400, detail=str(ssrf_err))

        pw_val = (payload.password or "").strip()
        explicit_pw = pw_val if (pw_val and pw_val != "********") else None
        override = {
            "host": payload.host.strip(),
            "port": target_port,
            "user": (payload.user or "").strip(),
            "password": explicit_pw,
            "use_tls": payload.use_tls if payload.use_tls is not None else True,
            "use_ssl": payload.use_ssl if payload.use_ssl is not None else False,
            "from_email": payload.from_email or payload.user or "tdc.reservasi@pln-npservices.com",
            "from_name": payload.from_name or "Training Development Center (TDC) PT PLN NPS",
        }
        # F-17 Anti-Exfiltration: tolak uji SMTP tanpa password eksplisit bila host/port/user berbeda dari config tersimpan
        if explicit_pw is None and not smtp_override_matches_stored(override):
            raise HTTPException(
                status_code=400,
                detail="Demi keamanan, masukkan password SMTP secara eksplisit saat mengubah host, port, atau akun SMTP.",
            )
    ok, msg = test_smtp_connection(payload.to_email, custom_config=override)
    return {"status": bool(ok), "message": msg, "mode": "smtp"}


@router.get("/api/settings/email-status", summary="Status Layanan Email (Google OAuth & SMTP) + Audit Log (Admin)")
def get_email_status(request: Request, db: Session = Depends(get_db), admin=Depends(require_reservasi_admin)):
    config = get_smtp_config()
    routing = get_email_routing_config(db=db)
    oauth = get_google_oauth_status(db=db, request=request)
    masked = {
        "host": config["host"],
        "port": config["port"],
        "user": config["user"],
        "has_password": bool(config["password"]),
        "has_db_password": bool(config.get("has_db_password")),
        "has_env_password": bool(config.get("has_env_password")),
        "use_tls": config["use_tls"],
        "use_ssl": config["use_ssl"],
        "from_email": config["from_email"],
        "from_name": config["from_name"],
        "mock_mode": config["mock_mode"],
        "source": config.get("source", "env"),
    }
    logs = []
    logs_items = []
    try:
        db_logs = (
            db.query(EmailLogReservasi)
            .order_by(EmailLogReservasi.id_log.desc())
            .limit(15)
            .all()
        )
        for row in db_logs:
            ts_str = (row.created_at + timedelta(hours=7)).strftime("%Y-%m-%d %H:%M:%S") if row.created_at else "-"
            detail_part = row.pesan_error or row.transport or "smtp"
            logs.append(f"[{ts_str}] [{row.status_kirim}] TO: {row.email_tujuan} | SUBJECT: {row.subjek} | {detail_part}")
            logs_items.append({
                "id_log": row.id_log,
                "agenda_id": row.agenda_id,
                "jenis_email": row.jenis_email,
                "email_tujuan": row.email_tujuan,
                "subjek": row.subjek,
                "transport": row.transport,
                "status_kirim": row.status_kirim,
                "pesan_error": row.pesan_error,
                "created_at": iso_utc(row.created_at),
                "sent_at": iso_utc(row.sent_at),
            })
    except Exception as exc:
        logs = [f"Gagal membaca log DB: {exc}"]
    return {
        "status": True,
        "transport_mode": oauth["transport_mode"],
        "oauth": oauth,
        "config": masked,
        "routing": routing,
        "logs": logs,
        "logs_items": logs_items,
    }


class GoogleOAuthAppConfigRequest(BaseModel):
    client_id: str
    client_secret: Optional[str] = None


class GoogleOAuthStartRequest(BaseModel):
    popup: bool = False


@router.post("/api/settings/email-oauth/app-config", summary="Simpan Client ID & Client Secret Google OAuth (Khusus Admin)")
def save_email_oauth_app_config(
    payload: GoogleOAuthAppConfigRequest,
    request: Request,
    db: Session = Depends(get_db),
    admin=Depends(require_reservasi_admin),
):
    try:
        res = save_google_oauth_app_config(
            db=db,
            client_id=payload.client_id,
            client_secret=payload.client_secret,
            admin=admin,
            request=request,
        )
        broadcast_event("settings_updated", {})
        return {
            "status": True,
            "message": "Kredensial aplikasi Google OAuth tersimpan terenkripsi. Klik 'Hubungkan Akun Google' untuk login via pop-up.",
            "data": res,
        }
    except GoogleOAuthEmailError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


# Alur otorisasi Google OAuth 2.0 (start -> callback -> nonce popup -> disconnect) untuk pengirim email TDC
@router.post("/api/settings/email-oauth/start", summary="Mulai Otorisasi Google OAuth 2.0 Pengirim Email (Khusus Admin)")
def start_email_oauth(
    request: Request,
    payload: Optional[GoogleOAuthStartRequest] = None,
    db: Session = Depends(get_db),
    admin=Depends(require_reservasi_admin),
):
    try:
        res = start_google_oauth_flow(
            admin=admin,
            request=request,
            popup=bool(payload and payload.popup),
            db=db,
        )
        return {"status": True, "auth_url": res["auth_url"], "redirect_uri": res["redirect_uri"]}
    except GoogleOAuthEmailError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/api/settings/email-oauth/callback", include_in_schema=False)
def email_oauth_callback(
    request: Request,
    code: Optional[str] = Query(None),
    state: Optional[str] = Query(None),
    error: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    admin=Depends(require_reservasi_admin),
):
    try:
        state_data = consume_and_validate_state(state or "", admin=admin)
    except GoogleOAuthEmailError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    def _mint_popup_nonce(status_val: str, email_val: str = "", reason_val: str = "") -> str:
        nonce = secrets.token_urlsafe(24)
        get_state_backend().set_json(
            f"oauth_popup:{nonce}",
            {"status": status_val, "email": email_val, "reason": reason_val},
            ttl_seconds=120,
        )
        return nonce

    is_popup = bool(state_data.get("popup"))
    if error:
        if error.strip().lower() == "access_denied":
            reason_raw = (
                "Otorisasi Google dibatalkan atau ditolak (access_denied). "
                "Jika memakai email Google Workspace perusahaan, pastikan aplikasi diizinkan oleh Admin IT atau gunakan tab SMTP Manual."
            )
        else:
            reason_raw = f"Otorisasi Google dibatalkan atau ditolak ({error})."
        if is_popup:
            nonce = _mint_popup_nonce("error", reason_val=reason_raw)
            return RedirectResponse(url=f"/oauth-popup-result?oauth=error&nonce={nonce}", status_code=302)
        reason = urllib.parse.quote(reason_raw)
        return RedirectResponse(url=f"/dashboard?view=settings&oauth=error&reason={reason}#settings", status_code=302)

    try:
        res = complete_google_oauth_callback(db=db, code=code or "", state_data=state_data, admin=admin, request=request)
        broadcast_event("settings_updated", {})
        if is_popup:
            nonce = _mint_popup_nonce("connected", email_val=str(res.get("email") or ""))
            return RedirectResponse(url=f"/oauth-popup-result?oauth=connected&nonce={nonce}", status_code=302)
        return RedirectResponse(url="/dashboard?view=settings&oauth=connected#settings", status_code=302)
    except GoogleOAuthEmailError as exc:
        reason_raw = str(exc)[:220]
        if is_popup:
            nonce = _mint_popup_nonce("error", reason_val=reason_raw)
            return RedirectResponse(url=f"/oauth-popup-result?oauth=error&nonce={nonce}", status_code=302)
        reason = urllib.parse.quote(reason_raw)
        return RedirectResponse(url=f"/dashboard?view=settings&oauth=error&reason={reason}#settings", status_code=302)


@router.post("/api/settings/email-oauth/disconnect", summary="Putuskan Koneksi Akun Google Pengirim Email (Khusus Admin)")
def disconnect_email_oauth(request: Request, db: Session = Depends(get_db), admin=Depends(require_reservasi_admin)):
    res = disconnect_google_oauth(db=db, admin=admin, request=request)
    broadcast_event("settings_updated", {})
    return {
        "status": True,
        "message": "Koneksi akun Google pengirim email berhasil diputuskan dan token dicabut.",
        "data": res,
    }


def _is_cms_admin(user: Optional[Dict[str, Any]]) -> bool:
    if not user:
        return False
    return user.get("reservasi_role") == "admin" or bool(user.get("can_manage_master"))


# Daftar halaman CMS dengan sanitasi HTML server-side via nh3
@router.get("/api/pages", summary="Daftar Halaman Konten")
@router.get("/api/page", summary="Daftar Halaman")
def list_pages(
    db: Session = Depends(get_db),
    current_user: Optional[Dict[str, Any]] = Depends(get_tdc_user_optional),
):
    is_admin = _is_cms_admin(current_user)
    cache_key = "setting:pages:admin" if is_admin else "setting:pages:public"

    def _load() -> Dict[str, Any]:
        ensure_default_pages_seeded(db)
        q = db.query(Page)
        if not is_admin:
            q = q.filter(Page.active == 1)
        pages = q.order_by(Page.page_id.asc()).all()
        result = []
        for p in pages:
            clean_id = _clean_page_body(p.page_body)
            clean_en = _clean_page_body(p.page_body_en)
            result.append({
                "page_id": p.page_id,
                "page_title": p.page_title,
                "page_title_en": p.page_title_en or p.page_title,
                "page_body": clean_id,
                "page_body_en": clean_en,
                "summary": _plain_summary(clean_id, 140),
                "slug": p.slug,
                "active": 1 if p.active is None else int(p.active),
                "updated_at": p.updated_at.strftime("%Y-%m-%d %H:%M:%S") if p.updated_at else None,
            })
        return {"status": True, "message": "Daftar halaman berhasil dimuat", "data": result}

    return cached_call(cache_key, _load, ttl_seconds=45.0)


@router.get("/api/home/pages", summary="Konten Halaman Publik Aktif Terindeks Slug")
def list_public_pages_map(db: Session = Depends(get_db)):
    def _load() -> Dict[str, Any]:
        ensure_default_pages_seeded(db)
        pages = db.query(Page).filter(Page.active == 1).order_by(Page.page_id.asc()).all()
        by_slug: Dict[str, Any] = {}
        custom_list = []
        core_slugs = {"terms", "privacy", "about", "contact", "today", "home"}
        for p in pages:
            clean_body = _clean_page_body(p.page_body)
            item = {
                "page_id": p.page_id,
                "slug": p.slug,
                "title": p.page_title,
                "body": clean_body,
                "summary": _plain_summary(clean_body, 220),
                "updated_at": p.updated_at.strftime("%Y-%m-%d %H:%M:%S") if p.updated_at else None,
            }
            by_slug[p.slug] = item
            if p.slug not in core_slugs and clean_body:
                custom_list.append(item)
        return {"status": True, "data": by_slug, "custom_pages": custom_list}

    return cached_call("setting:home_pages", _load, ttl_seconds=45.0)


@router.post("/api/pages/seed-defaults", summary="Muat Ulang Halaman Legal & Info Bawaan (Admin)")
def seed_default_pages_endpoint(request: Request, db: Session = Depends(get_db), admin=Depends(require_reservasi_admin)):
    inserted = ensure_default_pages_seeded(db, force=True, admin=admin, request=request)
    msg = (
        f"{inserted} halaman bawaan portal berhasil dimuat."
        if inserted > 0
        else "Seluruh halaman legal dan informasi bawaan sudah tersedia."
    )
    return {"status": True, "message": msg, "inserted": inserted}


@router.get("/api/page/{slug}", summary="Ambil Konten Halaman berdasarkan Slug")
def get_page_by_slug(
    slug: str,
    db: Session = Depends(get_db),
    current_user: Optional[Dict[str, Any]] = Depends(get_tdc_user_optional),
):
    is_admin = _is_cms_admin(current_user)
    cache_key = f"setting:page:{'admin' if is_admin else 'public'}:{slug}"

    def _load() -> Dict[str, Any]:
        ensure_default_pages_seeded(db)
        q = db.query(Page).filter(Page.slug == slug)
        if not is_admin:
            q = q.filter(Page.active == 1)
        page = q.first()
        if not page:
            raise HTTPException(status_code=404, detail="Halaman tidak ditemukan")
        return {
            "status": True,
            "data": {
                "page_id": page.page_id,
                "title": page.page_title,
                "title_en": page.page_title_en or page.page_title,
                "body": _clean_page_body(page.page_body),
                "body_en": _clean_page_body(page.page_body_en),
                "active": 1 if page.active is None else int(page.active),
            },
        }

    return cached_call(cache_key, _load, ttl_seconds=45.0)


@router.post("/api/page/save", summary="Buat Halaman Konten Baru (Admin)")
def create_page(payload: PageCreateRequest, db: Session = Depends(get_db), admin=Depends(require_reservasi_admin)):
    title = (payload.page_title or "").strip()
    slug = re.sub(r"[^a-z0-9\-_]+", "-", (payload.slug or "").strip().lower()).strip("-")
    if not title or not slug:
        raise HTTPException(status_code=400, detail="Judul halaman dan slug URL wajib diisi.")
    if db.query(Page).filter(Page.slug == slug).first():
        raise HTTPException(status_code=409, detail=f"Slug '/{slug}' sudah terdaftar.")
    new_page = Page(
        page_title=title,
        page_title_en=(payload.page_title_en or title).strip(),
        page_body=_clean_page_body(payload.page_body),
        page_body_en=_clean_page_body(payload.page_body_en),
        slug=slug,
        active=1 if payload.active in (1, True, "1") else 0,
    )
    db.add(new_page)
    db.commit()
    db.refresh(new_page)
    invalidate_cache("setting:page")
    invalidate_cache("setting:home_pages")
    try:
        from services.ai_tools_registry import invalidate_copilot_cache

        invalidate_copilot_cache()
    except Exception:
        pass
    broadcast_event("pages_updated", {"page_id": new_page.page_id, "slug": new_page.slug})
    return {"status": True, "message": f"Halaman '/{new_page.slug}' berhasil ditambahkan", "data": {"page_id": new_page.page_id, "slug": new_page.slug}}


@router.put("/api/page/update/{id}", summary="Perbarui Konten Halaman (Admin)")
def update_page(id: int, payload: PageUpdateRequest, db: Session = Depends(get_db), admin=Depends(require_reservasi_admin)):
    p = db.query(Page).filter(Page.page_id == id).first()
    if not p:
        raise HTTPException(status_code=404, detail="Halaman tidak ditemukan")
    if payload.page_title is not None:
        p.page_title = payload.page_title.strip() or p.page_title
    if payload.page_title_en is not None:
        p.page_title_en = payload.page_title_en.strip()
    if payload.page_body is not None:
        p.page_body = _clean_page_body(payload.page_body)
    if payload.page_body_en is not None:
        p.page_body_en = _clean_page_body(payload.page_body_en)
    if payload.active is not None:
        p.active = 1 if payload.active in (1, True, "1") else 0
    db.commit()
    invalidate_cache("setting:page")
    invalidate_cache("setting:home_pages")
    try:
        from services.ai_tools_registry import invalidate_copilot_cache

        invalidate_copilot_cache()
    except Exception:
        pass
    broadcast_event("pages_updated", {"page_id": p.page_id, "slug": p.slug})
    return {"status": True, "message": "Halaman berhasil diperbarui"}


@router.delete("/api/page/delete/{id}", summary="Hapus Halaman Konten Kustom (Admin)")
def delete_page(id: int, db: Session = Depends(get_db), admin=Depends(require_reservasi_admin)):
    p = db.query(Page).filter(Page.page_id == id).first()
    if not p:
        raise HTTPException(status_code=404, detail="Halaman tidak ditemukan")
    if p.slug in ("terms", "privacy", "about", "contact", "today"):
        raise HTTPException(status_code=400, detail=f"Halaman sistem '/{p.slug}' tidak dapat dihapus (nonaktifkan saja bila perlu).")
    slug = p.slug
    db.delete(p)
    db.commit()
    invalidate_cache("setting:page")
    invalidate_cache("setting:home_pages")
    try:
        from services.ai_tools_registry import invalidate_copilot_cache

        invalidate_copilot_cache()
    except Exception:
        pass
    broadcast_event("pages_updated", {"page_id": id, "slug": slug, "deleted": True})
    return {"status": True, "message": f"Halaman '/{slug}' berhasil dihapus"}


def _strip_crlf(val: Optional[str]) -> str:
    return re.sub(r"[\r\n]+", " ", str(val or "")).strip()


@router.post("/api/contact/send", summary="Kirim Pesan / Pertanyaan ke Sekretariat TDC")
def send_contact_message(
    payload: ContactMessageRequest,
    background_tasks: BackgroundTasks,
    request: Request,
    db: Session = Depends(get_db),
):
    # Honeypot anti-bot
    if (payload.website or "").strip():
        raise HTTPException(status_code=400, detail="Permintaan tidak valid.")

    # Rate-limit IP ketat via StateBackend (tahan spoofing XFF melalui _safe_client_ip)
    ip = _safe_client_ip(request) or (request.client.host if request.client else "unknown") or "unknown"
    allowed, _, _ = get_state_backend().check_and_increment_rate_limit(
        f"rl:contact_send:{ip}", limit=5, window_seconds=300
    )
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail="Terlalu banyak pengiriman pesan kontak dari alamat IP ini. Silakan coba lagi dalam 5 menit.",
        )

    nama = _strip_crlf(payload.nama)
    kontak = _strip_crlf(payload.kontak)
    pesan_raw = (payload.pesan or "").strip()
    if not nama or not kontak or not pesan_raw:
        raise HTTPException(status_code=400, detail="Nama, nomor WhatsApp, dan pesan wajib diisi.")

    subjek = _strip_crlf(payload.subjek or "Pertanyaan Reservasi Ruangan")
    email_from = _strip_crlf(payload.email or "-")
    unit = _strip_crlf(payload.unit or "-")
    pesan_log = _strip_crlf(pesan_raw)[:200]
    routing = get_email_routing_config(db=db)
    target_emails = routing.get("contact_to") or ["tdc@pln-npservices.com"]
    target_display = ", ".join(target_emails)
    _log_email_record(
        target_display,
        f"[Kontak Portal] {subjek}",
        "CONTACT_INQUIRY",
        f"Dari: {nama} | WA: {kontak} | Email: {email_from} | Unit: {unit} | Pesan: {pesan_log}",
        jenis_email="contact",
        db=db,
    )
    db.commit()

    html_body = (
        f"<h3>Pesan Baru dari Portal TDC PLN NPS</h3>"
        f"<p><strong>Nama:</strong> {html.escape(nama)}<br>"
        f"<strong>Unit/Instansi:</strong> {html.escape(unit)}<br>"
        f"<strong>WhatsApp:</strong> {html.escape(kontak)}<br>"
        f"<strong>Email:</strong> {html.escape(email_from)}<br>"
        f"<strong>Kategori:</strong> {html.escape(subjek)}</p>"
        f"<p><strong>Pesan:</strong><br>{html.escape(pesan_raw)}</p>"
    )
    reply_candidates = parse_email_list(email_from)
    get_task_queue_backend().enqueue(
        send_email_message,
        target_emails,
        f"[Kontak Portal TDC] {subjek} - {nama}",
        html_body,
        reply_to=reply_candidates[0] if reply_candidates else None,
        jenis_email="contact",
        background_tasks=background_tasks,
        task_name="contact_email",
    )
    return {"status": True, "message": "Terima kasih! Pesan Anda berhasil tercatat dan diteruskan ke Sekretariat TDC PT PLN NPS."}


# ============================================================================
# CMS TERPADU BERANDA & TENTANG KAMI + MEDIA PORTAL (FOTO / VIDEO RANGE 206)
# ============================================================================
@router.get("/api/home/portal-cms", summary="Konten CMS Terpadu Beranda & Tentang Kami (Publik)")
def get_public_portal_cms(db: Session = Depends(get_db)):
    data = get_portal_cms(db)
    return {"status": True, "message": "Konten CMS portal berhasil dimuat", "data": data}


@router.get("/api/home/training-catalog", summary="Katalog Program Pelatihan TDC dari Database (Publik)")
def get_public_training_catalog(
    category: Optional[str] = Query(default=""),
    q: Optional[str] = Query(default=""),
    db: Session = Depends(get_db),
):
    data = get_training_catalog_public(db, category=category or "", query=q or "")
    return {"status": True, "message": "Katalog program pelatihan TDC berhasil dimuat", "data": data}


@router.get("/api/admin/portal-cms", summary="Konten CMS Terpadu Beranda & Tentang Kami (Admin)")
def get_admin_portal_cms(db: Session = Depends(get_db), admin=Depends(require_reservasi_admin)):
    data = get_portal_cms(db)
    return {"status": True, "message": "Konten CMS portal berhasil dimuat", "data": data}


@router.put("/api/admin/portal-cms", summary="Simpan Konten CMS Terpadu Beranda & Tentang Kami (Admin)")
def update_admin_portal_cms(
    request: Request,
    body: Dict[str, Any] = Body(default={}),
    db: Session = Depends(get_db),
    admin=Depends(require_reservasi_admin),
):
    updated = save_portal_cms(db, body, admin=admin, request=request)
    return {
        "status": True,
        "message": "Konten Beranda & Tentang Kami berhasil disimpan dan disinkronkan ke portal publik.",
        "data": updated,
    }


@router.post("/api/admin/portal-cms/reset", summary="Reset Konten CMS Beranda & Tentang Kami ke Default (Admin)")
def reset_admin_portal_cms(
    request: Request,
    db: Session = Depends(get_db),
    admin=Depends(require_reservasi_admin),
):
    data = reset_portal_cms(db, admin=admin, request=request)
    return {
        "status": True,
        "message": "Konten Beranda & Tentang Kami berhasil dikembalikan ke bawaan sistem.",
        "data": data,
    }


@router.post("/api/admin/portal-cms/upload-media", summary="Unggah & Optimasi Foto/Video CMS Portal (Admin)")
async def upload_portal_cms_media(
    request: Request,
    file: Optional[UploadFile] = File(None),
    image: Optional[UploadFile] = File(None),
    media: Optional[UploadFile] = File(None),
    db: Session = Depends(get_db),
    admin=Depends(require_reservasi_admin),
):
    upload = file or image or media
    if upload is None:
        raise HTTPException(status_code=400, detail="Berkas foto atau video wajib diunggah.")
    prepared = await run_in_threadpool(
        prepare_uploaded_portal_media,
        upload,
        max_width=1600,
        allow_video=True,
    )
    result = persist_prepared_portal_media(prepared, db, folder="portal")
    record_audit(
        "UPLOAD_PORTAL_MEDIA",
        "PortalCMS",
        None,
        f"Mengunggah media {result['media_type']} portal ({result['filename']}, {result['original_bytes']} -> {result['optimized_bytes']} bytes)",
        admin,
        request,
        db=db,
    )
    db.commit()
    return {
        "status": True,
        "message": "Media berhasil diunggah & dioptimasi.",
        "data": result,
    }


_SAFE_PORTAL_DOC_RE = re.compile(r"^[A-Za-z0-9._-]+\.(?:pdf|docx)$", re.IGNORECASE)


@router.post("/api/admin/portal-cms/upload-document", summary="Unggah Dokumen Katalog Pelatihan PDF/DOCX (Admin)")
async def upload_portal_cms_document(
    request: Request,
    file: Optional[UploadFile] = File(None),
    doc_kind: Optional[str] = Form(None),
    db: Session = Depends(get_db),
    admin=Depends(require_reservasi_admin),
):
    if file is None:
        raise HTTPException(status_code=400, detail="Berkas dokumen katalog (.pdf atau .docx) wajib diunggah.")
    prepared = await run_in_threadpool(
        prepare_uploaded_portal_document,
        file,
        doc_kind=doc_kind,
    )
    result = persist_prepared_portal_document(
        prepared,
        db,
        original_filename=str(file.filename or prepared.filename),
    )
    record_audit(
        "UPLOAD_PORTAL_DOCUMENT",
        "PortalCMS",
        None,
        f"Mengunggah dokumen katalog {result['doc_type'].upper()} ({result['filename']}, {result['original_bytes']} bytes)",
        admin,
        request,
        db=db,
    )
    db.commit()
    return {
        "status": True,
        "message": f"Dokumen katalog {result['doc_type'].upper()} berhasil diunggah. Klik 'Simpan Perubahan' untuk menerapkan.",
        "data": result,
    }


@router.get("/docs/portal/{filename}", include_in_schema=False)
def serve_portal_document(filename: str, request: Request, db: Session = Depends(get_db)):
    """Sajikan dokumen katalog PDF/DOCX dari `DocumentStorageAdapter`/`SlideshowMedia` dengan header aman & Range 206."""
    safe_name = os.path.basename(filename or "")
    if (
        not safe_name
        or safe_name != filename
        or not _SAFE_PORTAL_DOC_RE.fullmatch(safe_name)
    ):
        raise HTTPException(status_code=404, detail="Dokumen portal tidak ditemukan.")
    loaded = read_uploaded_media(PORTAL_DOC_FOLDER, safe_name, db, prefer_presigned=True)
    if loaded is None:
        raise HTTPException(status_code=404, detail="Dokumen portal tidak ditemukan.")
    content, mime_type, presigned_url = loaded
    resp = build_range_media_response(request, content, mime_type, presigned_url)
    if presigned_url is None:
        is_pdf = safe_name.lower().endswith(".pdf")
        disp = "inline" if is_pdf else "attachment"
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["Content-Disposition"] = build_content_disposition(
            safe_name,
            disposition=disp,
            fallback="katalog.pdf" if is_pdf else "katalog.docx",
        )
    return resp


@router.get("/images/portal/{filename}", include_in_schema=False)
def serve_portal_media(filename: str, request: Request, db: Session = Depends(get_db)):
    """Sajikan foto/video portal dari `DocumentStorageAdapter`/`SlideshowMedia` dengan dukungan HTTP Range 206."""
    safe_name = os.path.basename(filename or "")
    if not safe_name:
        raise HTTPException(status_code=404, detail="Media portal tidak ditemukan.")
    loaded = read_uploaded_media("portal", safe_name, db, prefer_presigned=True)
    if loaded is not None:
        content, mime_type, presigned_url = loaded
        return build_range_media_response(request, content, mime_type, presigned_url)

    for sub in (("images", "portal"), ("assets", "images", "portal")):
        candidate = os.path.join(PUBLIC_TDC_DIR, *sub, safe_name)
        if os.path.isfile(candidate):
            ext = os.path.splitext(safe_name)[1].lower()
            mime_map = {
                ".mp4": "video/mp4",
                ".mov": "video/quicktime",
                ".webm": "video/webm",
                ".png": "image/png",
                ".webp": "image/webp",
                ".gif": "image/gif",
            }
            with open(candidate, "rb") as fh:
                raw_disk = fh.read()
            return build_range_media_response(request, raw_disk, mime_map.get(ext, "image/jpeg"))
    raise HTTPException(status_code=404, detail="Media portal tidak ditemukan.")
