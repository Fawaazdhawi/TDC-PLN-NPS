import os
import html
from typing import Any, Dict, Optional
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from config.database import get_db
from models.tdc_reservasi import Setting, Page
from services.ai_copilot_service import invalidate_ai_settings_cache
from services.crypto_service import encrypt_secret
from services.rbac_middleware import require_reservasi_admin
from services.reservasi.email_service import (
    get_smtp_config,
    test_smtp_connection,
    send_email_message,
    _log_email_record,
    EMAIL_LOG_FILE,
)
from services.reservasi.realtime import broadcast_event
from services.ttl_cache import cached_call, invalidate_cache

router = APIRouter(tags=["Manajemen TDC - Settings & Pages"])


class PageUpdateRequest(BaseModel):
    page_title: Optional[str] = None
    page_title_en: Optional[str] = None
    page_body: Optional[str] = None
    page_body_en: Optional[str] = None
    active: Optional[int] = None


class TestEmailRequest(BaseModel):
    to_email: str
    host: Optional[str] = None
    port: Optional[int] = None
    user: Optional[str] = None
    password: Optional[str] = None
    use_tls: Optional[bool] = None
    use_ssl: Optional[bool] = None
    from_email: Optional[str] = None
    from_name: Optional[str] = None


class ContactMessageRequest(BaseModel):
    nama: str
    email: Optional[str] = ""
    kontak: str
    unit: Optional[str] = ""
    subjek: Optional[str] = "Pertanyaan Reservasi Ruangan"
    pesan: str


@router.get("/api/setting", summary="Daftar Pengaturan Publik (Non-Sensitif)")
def get_public_settings(db: Session = Depends(get_db)):
    def _load() -> Dict[str, Any]:
        rows = db.query(Setting).all()
        data_dict = {
            r.setting_variable: r.setting_value
            for r in rows
            if r.setting_variable
            and not str(r.setting_variable).startswith("smtp_")
            and not str(r.setting_variable).startswith("ai_")
        }
        return {"status": True, "message": "Pengaturan publik berhasil dimuat", "data": data_dict}

    return cached_call("setting:public", _load, ttl_seconds=45.0)


_MASKED_SECRET_VARS = {
    "smtp_password",
    "ai_api_key",
    "ai_omniroute_api_key",
    "ai_gemini_api_key",
}


@router.get("/api/settings", summary="Daftar Pengaturan Aplikasi Lengkap (Admin)")
def get_settings(db: Session = Depends(get_db), admin=Depends(require_reservasi_admin)):
    def _load() -> Dict[str, Any]:
        rows = db.query(Setting).all()
        data_dict: Dict[str, Any] = {"has_smtp_password": False, "has_ai_api_key": False}
        data_list = []
        for r in rows:
            is_secret = r.setting_variable in _MASKED_SECRET_VARS
            val = "" if is_secret else r.setting_value
            if r.setting_variable == "smtp_password":
                data_dict["has_smtp_password"] = bool(r.setting_value)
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


@router.post("/api/settings/save", summary="Simpan Pengaturan Aplikasi (Admin)")
async def save_settings(request: Request, db: Session = Depends(get_db), admin=Depends(require_reservasi_admin)):
    try:
        body = await request.json()
    except Exception:
        body = {}
    settings_dict = body.get("settings", body) if isinstance(body, dict) else {}
    if not isinstance(settings_dict, dict):
        settings_dict = {}

    for var_name, var_val in settings_dict.items():
        if var_name in ("settings", "has_smtp_password", "has_ai_api_key"):
            continue
        val_str = str(var_val) if var_val is not None else ""
        if var_name in _MASKED_SECRET_VARS:
            if val_str in ("", "********"):
                continue
            val_str = encrypt_secret(val_str)
        s = db.query(Setting).filter(Setting.setting_variable == var_name).first()
        if s:
            s.setting_value = val_str
        else:
            db.add(Setting(setting_variable=var_name, setting_value=val_str))
    db.commit()
    invalidate_cache("setting:")
    invalidate_ai_settings_cache()
    broadcast_event("settings_updated", {})
    return {"status": True, "message": "Pengaturan aplikasi berhasil disimpan"}


@router.post("/api/settings/test-email", summary="Kirim Email Uji Coba SMTP (Admin)")
def test_email(payload: TestEmailRequest, admin=Depends(require_reservasi_admin)):
    override = None
    if payload.host:
        override = {
            "host": payload.host,
            "port": payload.port or 587,
            "user": payload.user or "",
            "password": payload.password or "",
            "use_tls": payload.use_tls if payload.use_tls is not None else True,
            "use_ssl": payload.use_ssl if payload.use_ssl is not None else False,
            "from_email": payload.from_email or payload.user or "tdc.reservasi@pln-npservices.com",
            "from_name": payload.from_name or "Training Development Center (TDC) PT PLN NPS",
        }
    ok, msg = test_smtp_connection(payload.to_email, custom_config=override)
    return {"status": bool(ok), "message": msg}


@router.get("/api/settings/email-status", summary="Status Layanan Email & Audit Log (Admin)")
def get_email_status(admin=Depends(require_reservasi_admin)):
    config = get_smtp_config()
    masked = {
        "host": config["host"],
        "port": config["port"],
        "user": config["user"],
        "has_password": bool(config["password"]),
        "use_tls": config["use_tls"],
        "use_ssl": config["use_ssl"],
        "from_email": config["from_email"],
        "from_name": config["from_name"],
        "mock_mode": config["mock_mode"],
        "source": config.get("source", "env"),
    }
    logs = []
    if os.path.exists(EMAIL_LOG_FILE):
        try:
            with open(EMAIL_LOG_FILE, "r", encoding="utf-8") as f:
                logs = [line.strip() for line in f.readlines()[-15:] if line.strip()]
                logs.reverse()
        except Exception as exc:
            logs = [f"Gagal membaca log: {exc}"]
    return {"status": True, "config": masked, "logs": logs}


@router.get("/api/pages", summary="Daftar Halaman Konten")
@router.get("/api/page", summary="Daftar Halaman")
def list_pages(db: Session = Depends(get_db)):
    def _load() -> Dict[str, Any]:
        pages = db.query(Page).all()
        result = [
            {
                "page_id": p.page_id,
                "page_title": p.page_title,
                "page_title_en": p.page_title_en or p.page_title,
                "page_body": p.page_body or "",
                "page_body_en": p.page_body_en or "",
                "slug": p.slug,
                "active": p.active,
                "updated_at": p.updated_at.strftime("%Y-%m-%d %H:%M:%S") if p.updated_at else None,
            }
            for p in pages
        ]
        return {"status": True, "message": "Daftar halaman berhasil dimuat", "data": result}

    return cached_call("setting:pages", _load, ttl_seconds=45.0)


@router.get("/api/page/{slug}", summary="Ambil Konten Halaman berdasarkan Slug")
def get_page_by_slug(slug: str, db: Session = Depends(get_db)):
    def _load() -> Dict[str, Any]:
        page = db.query(Page).filter(Page.slug == slug).first()
        if not page:
            raise HTTPException(status_code=404, detail="Halaman tidak ditemukan")
        return {
            "status": True,
            "data": {
                "page_id": page.page_id,
                "title": page.page_title,
                "title_en": page.page_title_en or page.page_title,
                "body": page.page_body or "",
                "body_en": page.page_body_en or "",
            },
        }

    return cached_call(f"setting:page:{slug}", _load, ttl_seconds=45.0)


@router.put("/api/page/update/{id}", summary="Perbarui Konten Halaman (Admin)")
def update_page(id: int, payload: PageUpdateRequest, db: Session = Depends(get_db), admin=Depends(require_reservasi_admin)):
    p = db.query(Page).filter(Page.page_id == id).first()
    if not p:
        raise HTTPException(status_code=404, detail="Halaman tidak ditemukan")
    if payload.page_title is not None:
        p.page_title = payload.page_title
    if payload.page_title_en is not None:
        p.page_title_en = payload.page_title_en
    if payload.page_body is not None:
        p.page_body = payload.page_body
    if payload.page_body_en is not None:
        p.page_body_en = payload.page_body_en
    if payload.active is not None:
        p.active = payload.active
    db.commit()
    invalidate_cache("setting:page")
    return {"status": True, "message": "Halaman berhasil diperbarui"}


@router.post("/api/contact/send", summary="Kirim Pesan / Pertanyaan ke Sekretariat TDC")
def send_contact_message(payload: ContactMessageRequest, background_tasks: BackgroundTasks):
    nama = (payload.nama or "").strip()
    kontak = (payload.kontak or "").strip()
    pesan = (payload.pesan or "").strip()
    if not nama or not kontak or not pesan:
        raise HTTPException(status_code=400, detail="Nama, nomor WhatsApp, dan pesan wajib diisi.")

    subjek = (payload.subjek or "Pertanyaan Reservasi Ruangan").strip()
    email_from = (payload.email or "-").strip()
    unit = (payload.unit or "-").strip()
    _log_email_record(
        "tdc@pln-npservices.com",
        f"[Kontak Portal] {subjek}",
        "CONTACT_INQUIRY",
        f"Dari: {nama} | WA: {kontak} | Email: {email_from} | Unit: {unit} | Pesan: {pesan[:200]}",
    )

    html_body = (
        f"<h3>Pesan Baru dari Portal TDC PLN NPS</h3>"
        f"<p><strong>Nama:</strong> {html.escape(nama)}<br>"
        f"<strong>Unit/Instansi:</strong> {html.escape(unit)}<br>"
        f"<strong>WhatsApp:</strong> {html.escape(kontak)}<br>"
        f"<strong>Email:</strong> {html.escape(email_from)}<br>"
        f"<strong>Kategori:</strong> {html.escape(subjek)}</p>"
        f"<p><strong>Pesan:</strong><br>{html.escape(pesan)}</p>"
    )
    cfg = get_smtp_config()
    target_mail = cfg.get("from_email") or "tdc@pln-npservices.com"
    background_tasks.add_task(send_email_message, target_mail, f"[Kontak Portal TDC] {subjek} - {nama}", html_body)
    return {"status": True, "message": "Terima kasih! Pesan Anda berhasil tercatat dan diteruskan ke Sekretariat TDC PT PLN NPS."}
