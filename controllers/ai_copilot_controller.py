# ============================================================================
# KATEGORI        : BACKEND CONTROLLER - AI COPILOT
# FUNGSI          : Endpoint HTTP status RBAC 4-tier, uji konektivitas provider,
#                   konfigurasi Global Admin AI Key, orkestrasi chat, & konfirmasi HitL.
# CARI            : [CARI: akses AI, endpoint AI copilot, BYOK, global AI key, konfirmasi HitL]
# TITIK UBAH UTAMA: ai_status, ai_test_connection, get_admin_ai_settings, save_admin_ai_settings, ai_chat, ai_confirm_action
# ============================================================================

"""
Controller FastAPI untuk TDC Copilot (Dual-Mode Chat + Agent).

Menyediakan endpoint status, test koneksi multi-provider (Omniroute & Google Gemini BYOK),
konfigurasi default Control Room (Admin masked), orkestrator chat/agent, dan eksekutor
konfirmasi aksi Human-in-the-Loop.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from config.database import SessionLocal, get_db
from models.tdc_reservasi import Setting
from services.ai_copilot_service import (
    GEMINI_MODELS,
    OMNIROUTE_MODELS,
    AICopilotUpstreamError,
    _validate_model_name,
    _validate_omniroute_base_url,
    get_quota_status,
    invalidate_ai_settings_cache,
    resolve_ai_config,
    run_copilot_chat,
    test_ai_connection,
)
from services.ai_tools_registry import (
    execute_confirmed_action,
    get_allowed_tools,
    resolve_copilot_caps,
)
from services.audit_service import _client_ip as _safe_client_ip, record_audit
from services.crypto_service import decrypt_secret, encrypt_secret
from services.rbac_middleware import get_tdc_user_optional, require_reservasi_admin
from services.reservasi.realtime import broadcast_event
from services.state_backend import get_state_backend

router = APIRouter(prefix="/api/ai", tags=["TDC Copilot AI"])


def _client_ip(request: Request) -> str:
    return _safe_client_ip(request) or "127.0.0.1"


class ChatMessageItem(BaseModel):
    role: str
    content: str


class CopilotChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000)
    mode: str = Field("auto")
    portal: str = Field("reservasi")
    history: List[ChatMessageItem] = Field(default_factory=list)


class CopilotConfirmRequest(BaseModel):
    action_id: str = Field(..., min_length=4, max_length=80)
    decision: str = Field("confirm")


class TestConnectionRequest(BaseModel):
    provider: Optional[str] = None
    model: Optional[str] = None
    base_url: Optional[str] = None
    api_key: Optional[str] = None


class AdminAiSettingsRequest(BaseModel):
    ai_provider: Optional[str] = None
    ai_omniroute_base_url: Optional[str] = None
    ai_omniroute_model: Optional[str] = None
    ai_gemini_model: Optional[str] = None
    ai_api_key: Optional[str] = None
    ai_omniroute_api_key: Optional[str] = None
    ai_gemini_api_key: Optional[str] = None
    clear_ai_api_key: Optional[bool] = False


# Mengembalikan konfigurasi AI aktif, kapabilitas RBAC 4-tier, daftar tool yang diizinkan, dan kuota
@router.get("/status", summary="Status & kapabilitas RBAC TDC Copilot")
def ai_status(
    request: Request,
    db: Session = Depends(get_db),
    current_user: Optional[Dict[str, Any]] = Depends(get_tdc_user_optional),
    x_ai_provider: Optional[str] = Header(default=None),
    x_ai_api_key: Optional[str] = Header(default=None),
    x_ai_model: Optional[str] = Header(default=None),
    x_ai_base_url: Optional[str] = Header(default=None),
):
    ip = _client_ip(request)
    caps = resolve_copilot_caps(current_user, client_key=ip)
    cfg = resolve_ai_config(
        db=db,
        caps=caps,
        header_provider=x_ai_provider,
        header_api_key=x_ai_api_key,
        header_model=x_ai_model,
        header_base_url=x_ai_base_url,
    )
    return {
        "status": "success",
        "configured": cfg["has_api_key"],
        "provider": cfg["provider"],
        "model": cfg["model"],
        "key_source": cfg["key_source"],
        "default_omniroute_model": cfg["default_omniroute_model"],
        "default_gemini_model": cfg["default_gemini_model"],
        "available_providers": ["omniroute", "gemini"],
        "omniroute_models": OMNIROUTE_MODELS,
        "gemini_models": GEMINI_MODELS,
        "tier": caps["tier"],
        "tier_label": caps["tier_label"],
        "is_authenticated": caps["is_authenticated"],
        "nid": caps["nid"],
        "fullname": caps["fullname"],
        "can_access_dashboard": caps["can_access_dashboard"],
        "can_mon_all": caps["can_mon_all"],
        "can_res_approve": caps["can_res_approve"],
        "can_user_admin": caps["can_user_admin"],
        "unified": True,
        "default_mode": "auto",
        "tools_chat": sorted(get_allowed_tools(caps, "chat").keys()),
        "tools_agent": sorted(get_allowed_tools(caps, "agent").keys()),
        "tools_unified": sorted(
            set(get_allowed_tools(caps, "chat").keys())
            | set(get_allowed_tools(caps, "agent").keys())
        ),
        "quota": get_quota_status(caps, ip),
    }


def _resolve_ai_config_sync(
    caps: Dict[str, Any],
    header_provider: Optional[str],
    header_api_key: Optional[str],
    header_model: Optional[str],
    header_base_url: Optional[str],
    allow_provider_override_without_key: bool = False,
) -> Dict[str, Any]:
    db = SessionLocal()
    try:
        return resolve_ai_config(
            db=db,
            caps=caps,
            header_provider=header_provider,
            header_api_key=header_api_key,
            header_model=header_model,
            header_base_url=header_base_url,
            allow_provider_override_without_key=allow_provider_override_without_key,
        )
    finally:
        db.close()


@router.post("/test-connection", summary="Uji konektivitas provider AI (Omniroute atau Gemini BYOK)")
async def ai_test_connection(
    request: Request,
    payload: Optional[TestConnectionRequest] = None,
    current_user: Optional[Dict[str, Any]] = Depends(get_tdc_user_optional),
    x_ai_provider: Optional[str] = Header(default=None),
    x_ai_api_key: Optional[str] = Header(default=None),
    x_ai_model: Optional[str] = Header(default=None),
    x_ai_base_url: Optional[str] = Header(default=None),
):
    ip = _client_ip(request)
    eff_key = (payload.api_key if payload and payload.api_key else x_ai_api_key) or ""
    has_byok = bool(eff_key.strip() and eff_key.strip() != "********")
    if current_user is None and not has_byok:
        raise HTTPException(
            status_code=401,
            detail="Autentikasi atau BYOK API Key diperlukan untuk menguji koneksi AI.",
        )

    limit_per_min = 25 if current_user is not None else 10
    allowed, _, _ = get_state_backend().check_and_increment_rate_limit(
        f"rl:ai_test:{ip}", limit=limit_per_min, window_seconds=60
    )
    if not allowed:
        raise HTTPException(status_code=429, detail="Terlalu banyak permintaan uji koneksi AI. Coba lagi sebentar.")

    caps = resolve_copilot_caps(current_user, client_key=ip)
    allow_admin_test_override = bool(
        caps.get("can_user_admin") and payload and (payload.provider or payload.model or payload.base_url)
    )
    try:
        cfg = await run_in_threadpool(
            _resolve_ai_config_sync,
            caps=caps,
            header_provider=(payload.provider if payload and payload.provider else x_ai_provider),
            header_api_key=(payload.api_key if payload and payload.api_key else x_ai_api_key),
            header_model=(payload.model if payload and payload.model else x_ai_model),
            header_base_url=(payload.base_url if payload and payload.base_url else x_ai_base_url),
            allow_provider_override_without_key=allow_admin_test_override,
        )
    except AICopilotUpstreamError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)

    try:
        res = await test_ai_connection(cfg)
    except AICopilotUpstreamError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
    return {"status": "success" if res["ok"] else "error", **res}


@router.get("/settings", summary="Konfigurasi default AI Copilot (Admin TDC, ter-masking)")
def get_admin_ai_settings(
    db: Session = Depends(get_db),
    admin: Dict[str, Any] = Depends(require_reservasi_admin),
):
    caps = resolve_copilot_caps(admin)
    cfg = resolve_ai_config(db=db, caps=caps)
    rows = {
        str(r.setting_variable): str(r.setting_value or "")
        for r in db.query(Setting).all()
        if str(r.setting_variable or "").startswith("ai_")
    }
    return {
        "status": "success",
        "data": {
            "ai_provider": rows.get("ai_provider") or cfg["provider"],
            "ai_omniroute_base_url": rows.get("ai_omniroute_base_url") or cfg["omniroute_base_url"],
            "ai_omniroute_model": rows.get("ai_omniroute_model") or cfg["default_omniroute_model"],
            "ai_gemini_model": rows.get("ai_gemini_model") or cfg["default_gemini_model"],
            "has_ai_api_key": bool(decrypt_secret(rows.get("ai_api_key"))),
            "has_omniroute_api_key": bool(decrypt_secret(rows.get("ai_omniroute_api_key"))),
            "has_gemini_api_key": bool(decrypt_secret(rows.get("ai_gemini_api_key"))),
            "effective_key_source": cfg["key_source"],
            "effective_configured": cfg["has_api_key"],
            "omniroute_models": OMNIROUTE_MODELS,
            "gemini_models": GEMINI_MODELS,
        },
    }


# Menyimpan pengaturan provider & kunci AI global terenkripsi Fernet (khusus Admin TDC)
@router.post("/settings", summary="Simpan konfigurasi default AI Copilot (Admin TDC)")
def save_admin_ai_settings(
    request: Request,
    payload: AdminAiSettingsRequest,
    db: Session = Depends(get_db),
    admin: Dict[str, Any] = Depends(require_reservasi_admin),
):
    secret_vars = {"ai_api_key", "ai_omniroute_api_key", "ai_gemini_api_key"}
    if payload.clear_ai_api_key:
        db.query(Setting).filter(Setting.setting_variable.in_(list(secret_vars))).delete(synchronize_session=False)

    raw_generic_key = (payload.ai_api_key or "").strip()
    raw_provider = (payload.ai_provider or "").strip().lower()
    existing_base_row = db.query(Setting).filter(Setting.setting_variable == "ai_omniroute_base_url").first()
    existing_base = str(existing_base_row.setting_value or "").strip().rstrip("/") if existing_base_row else ""
    req_base = (payload.ai_omniroute_base_url or "").strip().rstrip("/")
    has_new_custom_base = bool(req_base) and req_base not in ("http://127.0.0.1:20129/v1", existing_base)

    eff_provider = payload.ai_provider
    eff_gemini_key = payload.ai_gemini_api_key
    eff_omni_key = payload.ai_omniroute_api_key
    if raw_generic_key.startswith("AIza") and (not raw_provider or (raw_provider == "omniroute" and not has_new_custom_base)):
        eff_provider = "gemini"
        if not (eff_gemini_key or "").strip():
            eff_gemini_key = raw_generic_key
    elif raw_generic_key.startswith("AIza") and raw_provider == "gemini" and not (eff_gemini_key or "").strip():
        eff_gemini_key = raw_generic_key
    elif raw_generic_key.startswith("sk-") and (not raw_provider or raw_provider == "omniroute") and not (eff_omni_key or "").strip():
        eff_omni_key = raw_generic_key

    if (eff_gemini_key or "").strip() and (eff_gemini_key or "").strip() != "********" and not (eff_provider or "").strip():
        eff_provider = "gemini"

    updates: Dict[str, Optional[str]] = {
        "ai_provider": eff_provider,
        "ai_omniroute_base_url": payload.ai_omniroute_base_url,
        "ai_omniroute_model": payload.ai_omniroute_model,
        "ai_gemini_model": payload.ai_gemini_model,
        "ai_api_key": payload.ai_api_key,
        "ai_omniroute_api_key": eff_omni_key,
        "ai_gemini_api_key": eff_gemini_key,
    }

    for var_name, raw_val in updates.items():
        if raw_val is None:
            continue
        val_str = raw_val.strip()
        if var_name in secret_vars and val_str in ("", "********"):
            continue
        if var_name == "ai_provider" and val_str.lower() not in ("omniroute", "gemini"):
            raise HTTPException(status_code=400, detail="ai_provider harus 'omniroute' atau 'gemini'.")
        if var_name == "ai_provider":
            val_str = val_str.lower()
        if var_name == "ai_omniroute_base_url" and val_str:
            try:
                val_str = _validate_omniroute_base_url(val_str)
            except AICopilotUpstreamError as exc:
                raise HTTPException(status_code=exc.status_code, detail=exc.message)
        if var_name in ("ai_omniroute_model", "ai_gemini_model") and val_str:
            try:
                val_str = _validate_model_name(val_str)
            except AICopilotUpstreamError as exc:
                raise HTTPException(status_code=exc.status_code, detail=exc.message)
        if var_name in secret_vars:
            val_str = encrypt_secret(val_str)
        row = db.query(Setting).filter(Setting.setting_variable == var_name).first()
        if row:
            row.setting_value = val_str
            if not row.setting_group:
                row.setting_group = "ai"
        else:
            db.add(Setting(setting_group="ai", setting_variable=var_name, setting_value=val_str))

    audit_desc = (
        "Menghapus override API Key default AI Copilot"
        if payload.clear_ai_api_key and not any((payload.ai_api_key, payload.ai_omniroute_api_key, payload.ai_gemini_api_key))
        else "Memperbarui konfigurasi default AI Copilot"
    )
    record_audit("SIMPAN_AI_CONFIG", "Settings", "ai", audit_desc, admin, request=request, db=db)
    db.commit()
    invalidate_ai_settings_cache()
    broadcast_event("settings_updated", {"group": "ai"})
    return {"status": "success", "message": "Konfigurasi AI Copilot berhasil disimpan."}


# Endpoint utama chat/agent Copilot dengan resolusi kunci BYOK -> DB -> Env serta konfirmasi mutasi HitL
@router.post("/chat", summary="Kirim pesan ke TDC Copilot (Chat atau Agent mode)")
async def ai_chat(
    request: Request,
    payload: CopilotChatRequest,
    current_user: Optional[Dict[str, Any]] = Depends(get_tdc_user_optional),
    x_ai_provider: Optional[str] = Header(default=None),
    x_ai_api_key: Optional[str] = Header(default=None),
    x_ai_model: Optional[str] = Header(default=None),
    x_ai_base_url: Optional[str] = Header(default=None),
):
    ip = _client_ip(request)
    caps = resolve_copilot_caps(current_user, client_key=ip)
    try:
        cfg = await run_in_threadpool(
            _resolve_ai_config_sync,
            caps=caps,
            header_provider=x_ai_provider,
            header_api_key=x_ai_api_key,
            header_model=x_ai_model,
            header_base_url=x_ai_base_url,
        )
    except AICopilotUpstreamError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)

    history_list = [{"role": h.role, "content": h.content} for h in payload.history]
    try:
        return await run_copilot_chat(
            message=payload.message,
            mode=payload.mode,
            portal=payload.portal,
            history=history_list,
            db=None,
            caps=caps,
            current_user=current_user,
            cfg=cfg,
            client_ip=ip,
        )
    except AICopilotUpstreamError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)


@router.post("/agent/confirm", summary="Konfirmasi atau batalkan aksi mutasi Agent Copilot")
def ai_confirm_action(
    request: Request,
    payload: CopilotConfirmRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: Optional[Dict[str, Any]] = Depends(get_tdc_user_optional),
):
    ip = _client_ip(request)
    caps = resolve_copilot_caps(current_user, client_key=ip)
    try:
        res = execute_confirmed_action(
            action_id=payload.action_id,
            decision=payload.decision,
            db=db,
            caps=caps,
            current_user=current_user,
            background_tasks=background_tasks,
            request=request,
        )
        return res
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
