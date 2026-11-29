# ============================================================================
# KATEGORI        : BACKEND SERVICE - AI COPILOT & KUOTA LLM
# FUNGSI          : Orkestrator chat/agent multi-provider (Gemini REST & Omniroute),
#                   resolusi kunci bertingkat (BYOK -> DB Fernet -> Env), proteksi
#                   SSRF, rate limit peran, klasifikasi intent, & circuit breaker.
# CARI            : [CARI: akses AI, global AI key, BYOK, resolve_ai_config, kuota AI, circuit breaker, omniroute, gemini]
# TITIK UBAH UTAMA: resolve_ai_config, get_quota_status, check_and_consume_quota, classify_auto_intent, test_ai_connection, run_copilot_chat
# ============================================================================

"""
Layanan Adapter Multi-Provider (Omniroute + Google Gemini Direct) & Quota Optimizer
untuk TDC Copilot (Dual-Mode Chat + Agent).

Fitur Utama:
- Multi-Provider Async Adapter via `httpx.AsyncClient` (Omniroute OpenAI-compat & Gemini REST v1beta).
- Adaptive `thinkingConfig`: `minimal` + 768 token (Chat) vs `medium` + 1536 token (Agent).
- Resolusi Konfigurasi Bertingkat: Header BYOK Klien -> DB `reservasi.settings` -> Server `.env`.
- Proteksi Anti-SSRF & Non-Leakage: Tidak pernah mengekspos API key plaintext atau hash password.
- Optimizer Kuota Agresif: sliding history trim, tool JSON pruning, loop cap (2 Chat / 3 Agent),
  rate limiter per-tier + kuota Guest harian, dan handler `429` ramah pengguna.
"""

from __future__ import annotations

import asyncio
import ipaddress
import json
import os
import re
import threading
import time
from collections import deque
from typing import Any, Deque, Dict, List, Optional, Tuple
from urllib.parse import urlparse

import httpx
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.orm import Session

from config.database import SessionLocal
from config.settings import is_strict_env, settings
from config.timeutil import today_wib
from models.tdc_reservasi import Setting
from services.ttl_cache import cached_call, invalidate_cache
from services.ai_tools_registry import (
    build_gemini_tools_schema,
    build_openai_tools_schema,
    execute_tool_call,
    get_allowed_tools,
    get_allowed_tools_for_intent,
    prune_tool_output_for_llm,
)

OMNIROUTE_MODELS = ["Agent", "Agentic-main", "Agentic-hard"]
GEMINI_MODELS = [
    "gemini-3.5-flash-lite",
    "gemini-flash-lite-latest",
    "gemini-4-hydrogen",
    "gemini-4-argon",
]

RATE_LIMITS_PER_MIN = {
    "guest": 8,
    "viewer": 15,
    "manajemen": 25,
    "staff": 25,
    "admin": 40,
}
GUEST_DAILY_LIMIT = 25
MAX_USER_MESSAGE_CHARS = 1000

_QUOTA_LOCK = threading.Lock()
_MINUTE_WINDOWS: Dict[str, Deque[float]] = {}
_GUEST_DAILY_COUNTS: Dict[str, Tuple[str, int]] = {}


class AICopilotUpstreamError(Exception):
    """Error terstruktur untuk kegagalan upstream AI provider atau rate limit."""

    def __init__(self, status_code: int, message: str, code: str = "ai_error") -> None:
        super().__init__(message)
        self.status_code = status_code
        self.message = message
        self.code = code


def reset_rate_limits_for_tests() -> None:
    """Membersihkan state rate limiter memori + StateBackend & circuit breaker untuk pengujian terisolasi."""
    with _QUOTA_LOCK:
        _MINUTE_WINDOWS.clear()
        _GUEST_DAILY_COUNTS.clear()
    try:
        from services.state_backend import get_state_backend
        get_state_backend().delete_prefix("rl:ai_")
    except Exception:
        pass
    try:
        _reset_llm_breakers()
    except Exception:
        pass


def invalidate_ai_settings_cache() -> None:
    invalidate_cache("ai_settings:")


def _load_db_ai_settings(db: Session) -> Dict[str, str]:
    def _fetch() -> Dict[str, str]:
        from services.crypto_service import decrypt_secret
        rows = db.query(Setting).all()
        out: Dict[str, str] = {}
        for r in rows:
            k = str(r.setting_variable or "").strip()
            if k.startswith("ai_"):
                val = str(r.setting_value or "").strip()
                if k in {"ai_api_key", "ai_omniroute_api_key", "ai_gemini_api_key"}:
                    val = decrypt_secret(val)
                out[k] = val
        return out

    return cached_call("ai_settings:db", _fetch, ttl_seconds=60.0)


_MODEL_NAME_RE = re.compile(r"^[A-Za-z0-9._-]{1,80}$")


def _validate_model_name(model: str) -> str:
    cleaned = (model or "").strip()
    if not cleaned or not _MODEL_NAME_RE.fullmatch(cleaned):
        raise AICopilotUpstreamError(
            400,
            "Nama model AI tidak valid (hanya huruf, angka, titik, underscore, strip; maksimal 80 karakter).",
            "invalid_model",
        )
    return cleaned


def _validate_omniroute_base_url(raw_url: str) -> str:
    import socket
    url = (raw_url or "").strip().rstrip("/")
    if not url:
        return ""
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise AICopilotUpstreamError(400, "Format Base URL Omniroute tidak valid (harus http/https).", "invalid_url")
    host = (parsed.hostname or "").strip().lower()
    if host in ("169.254.169.254", "metadata.google.internal", "metadata"):
        raise AICopilotUpstreamError(400, "Host URL tidak diizinkan untuk keamanan server.", "ssrf_blocked")
    strict = is_strict_env()
    if strict and host in ("localhost", "127.0.0.1", "::1", "0.0.0.0"):
        raise AICopilotUpstreamError(400, "Host loopback tidak diizinkan di staging/produksi.", "ssrf_blocked")
    allowed_hosts = set() if strict else set(settings.omniroute_allowed_hosts)
    if parsed.port and parsed.port in (22, 25, 445, 3306, 5432, 6379, 27017):
        raise AICopilotUpstreamError(400, "Port internal sistem tidak diizinkan.", "ssrf_blocked")

    def _is_forbidden_ip(ip_obj) -> bool:
        if ip_obj.is_link_local or ip_obj.is_multicast or ip_obj.is_unspecified or ip_obj.is_reserved:
            return True
        if strict and (ip_obj.is_private or ip_obj.is_loopback):
            return True
        if host not in allowed_hosts and (ip_obj.is_private or ip_obj.is_loopback):
            return True
        return False

    try:
        ip = ipaddress.ip_address(host)
        if _is_forbidden_ip(ip):
            raise AICopilotUpstreamError(400, "Alamat IP internal/terbatas tidak diizinkan.", "ssrf_blocked")
    except ValueError:
        if host not in allowed_hosts:
            try:
                infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80), proto=socket.IPPROTO_TCP)
                if not infos:
                    raise AICopilotUpstreamError(400, "Host URL Omniroute tidak memiliki alamat IP valid.", "ssrf_blocked")
                for info in infos:
                    resolved_ip = info[4][0].split("%")[0]
                    ip_obj = ipaddress.ip_address(resolved_ip)
                    if _is_forbidden_ip(ip_obj):
                        raise AICopilotUpstreamError(400, "Resolusi host mengarah ke IP internal terlarang.", "ssrf_blocked")
            except AICopilotUpstreamError:
                raise
            except Exception:
                raise AICopilotUpstreamError(
                    400,
                    "Host URL Omniroute tidak dapat diresolusi DNS atau tidak diizinkan.",
                    "dns_resolution_failed",
                )
    return url


def resolve_ai_config(
    db: Session,
    caps: Dict[str, Any],
    header_provider: Optional[str] = None,
    header_api_key: Optional[str] = None,
    header_model: Optional[str] = None,
    header_base_url: Optional[str] = None,
    allow_provider_override_without_key: bool = False,
) -> Dict[str, Any]:
    """Menyusun konfigurasi AI aktif tanpa membocorkan plaintext key ke luar backend."""
    db_cfg = _load_db_ai_settings(db)

    # API Key resolution first (strict priority: BYOK Header -> DB Settings -> .env)
    byok_key = (header_api_key or "").strip()
    if byok_key in ("********",):
        byok_key = ""

    env_provider = settings.ai_provider or "gemini"
    db_provider = (db_cfg.get("ai_provider") or "").strip().lower()
    req_provider = (header_provider or "").strip().lower()

    # Saat byok_key kosong, abaikan header_provider/header_model klien agar user & tamu
    # mewarisi penuh konfigurasi global Admin dari DB (kecuali mode uji Admin eksplisit).
    allow_client_override = bool(byok_key) or bool(allow_provider_override_without_key)
    if allow_client_override:
        if byok_key and not req_provider and byok_key.startswith("AIza"):
            provider = "gemini"
        else:
            provider = req_provider or db_provider or env_provider
    else:
        provider = db_provider or env_provider
    if provider not in ("omniroute", "gemini"):
        provider = "gemini"

    # Base URL Omniroute (hanya Admin Monitoring atau kecocokan preset env lokal di dev/test saat override aktif)
    env_base = settings.omniroute_base_url
    db_base = (db_cfg.get("ai_omniroute_base_url") or "").strip()
    raw_base = db_base or env_base
    if allow_client_override and header_base_url and header_base_url.strip():
        cand = _validate_omniroute_base_url(header_base_url)
        is_env_match = bool(env_base and cand == env_base.rstrip("/"))
        if caps.get("can_user_admin") or (not is_strict_env() and is_env_match):
            raw_base = cand
    omniroute_base_url = _validate_omniroute_base_url(raw_base) if raw_base else ""

    # Model aktif (wajib lolos regex ketat)
    env_omni_model = settings.omniroute_model or "Agent"
    db_omni_model = (db_cfg.get("ai_omniroute_model") or "").strip()
    env_gem_model = settings.gemini_model_default or "gemini-3.5-flash-lite"
    db_gem_model = (db_cfg.get("ai_gemini_model") or "").strip()
    eff_req_model = (header_model or "").strip() if allow_client_override else ""

    if provider == "gemini":
        raw_model = eff_req_model or db_gem_model or env_gem_model or "gemini-3.5-flash-lite"
    else:
        raw_model = eff_req_model or db_omni_model or env_omni_model or "Agent"
    model = _validate_model_name(raw_model)

    db_generic_key = (db_cfg.get("ai_api_key") or "").strip()
    db_omni_key = (db_cfg.get("ai_omniroute_api_key") or "").strip()
    db_gem_key = (db_cfg.get("ai_gemini_api_key") or "").strip()
    env_omni_key = settings.omniroute_api_key
    env_gem_key = settings.gemini_api_key

    if provider == "gemini":
        if not db_gem_key and db_generic_key and not db_generic_key.startswith("sk-"):
            db_gem_key = db_generic_key
        if byok_key:
            api_key = byok_key
            key_source = "byok"
        elif db_gem_key:
            api_key = db_gem_key
            key_source = "database"
        elif env_gem_key:
            api_key = env_gem_key
            key_source = "env"
        else:
            api_key = ""
            key_source = "none"
    else:
        if not db_omni_key and db_generic_key and (db_generic_key.startswith("sk-") or (db_provider == "omniroute" and not db_generic_key.startswith("AIza"))):
            db_omni_key = db_generic_key
        if byok_key:
            api_key = byok_key
            key_source = "byok"
        elif db_omni_key:
            api_key = db_omni_key
            key_source = "database"
        elif env_omni_key:
            api_key = env_omni_key
            key_source = "env"
        else:
            api_key = ""
            key_source = "none"

    has_db_key = bool(db_omni_key or db_gem_key or db_generic_key)
    return {
        "provider": provider,
        "model": model,
        "omniroute_base_url": omniroute_base_url,
        "api_key": api_key,
        "key_source": key_source,
        "has_api_key": bool(api_key),
        "has_db_key": has_db_key,
        "default_omniroute_model": db_omni_model or env_omni_model or "Agent",
        "default_gemini_model": db_gem_model or env_gem_model or "gemini-3.5-flash-lite",
    }


# Membaca sisa kuota permintaan per menit dan harian tamu tanpa menaikkan penghitung
def get_quota_status(caps: Dict[str, Any], client_ip: str = "127.0.0.1") -> Dict[str, Any]:
    tier = caps["tier"]
    limit_min = RATE_LIMITS_PER_MIN.get(tier, 8)
    rate_key = f"{tier}:{caps['owner_key'] if caps['is_authenticated'] else client_ip}"
    today_key = today_wib().isoformat()
    from services.state_backend import get_state_backend
    backend = get_state_backend()

    with _QUOTA_LOCK:
        used_min = backend.get_rate_limit_count(f"rl:ai_min:{rate_key}")
        daily_used = None
        daily_limit = None
        if tier == "guest":
            daily_used = backend.get_rate_limit_count(f"rl:ai_day:guest:{client_ip}:{today_key}")
            daily_limit = GUEST_DAILY_LIMIT

    return {
        "tier": tier,
        "tier_label": caps["tier_label"],
        "per_minute_limit": limit_min,
        "per_minute_remaining": max(0, limit_min - used_min),
        "daily_limit": daily_limit,
        "daily_remaining": max(0, daily_limit - (daily_used or 0)) if daily_limit is not None else None,
    }


# Memeriksa dan mencatat pemakaian kuota rate-limit Copilot secara atomik via StateBackend
def check_and_consume_quota(caps: Dict[str, Any], client_ip: str = "127.0.0.1") -> Dict[str, Any]:
    tier = caps["tier"]
    limit_min = RATE_LIMITS_PER_MIN.get(tier, 8)
    rate_key = f"{tier}:{caps['owner_key'] if caps['is_authenticated'] else client_ip}"
    today_key = today_wib().isoformat()
    from services.state_backend import get_state_backend
    backend = get_state_backend()

    with _QUOTA_LOCK:
        allowed_min, _, _ = backend.check_and_increment_rate_limit(
            f"rl:ai_min:{rate_key}", limit=limit_min, window_seconds=60
        )
        if not allowed_min:
            raise AICopilotUpstreamError(
                429,
                f"Batas kecepatan ({limit_min} permintaan/menit) untuk peran {caps['tier_label']} tercapai. Tunggu sebentar lalu coba lagi.",
                "rate_limit_minute",
            )

        if tier == "guest":
            d_key = f"rl:ai_day:guest:{client_ip}:{today_key}"
            allowed_day, _, _ = backend.check_and_increment_rate_limit(
                d_key, limit=GUEST_DAILY_LIMIT, window_seconds=86400
            )
            if not allowed_day:
                raise AICopilotUpstreamError(
                    429,
                    f"Kuota tamu harian ({GUEST_DAILY_LIMIT} pertanyaan/hari) habis. Silakan Login SSO PLN NPS atau gunakan API Key BYOK Anda di Pengaturan Copilot.",
                    "guest_daily_limit",
                )

    return get_quota_status(caps, client_ip)


_ACTION_INTENT_RE = re.compile(
    r"\b(buat|buatkan|bikin|pesan|pesankan|ajukan|booking|book|daftarkan|daftar|submit|batalkan|cancel|hapus|setujui|acc|approve|tolak|reject|reset\s+password|jadwal\s+bridge)\b",
    re.IGNORECASE,
)
_GUIDANCE_INTENT_RE = re.compile(
    r"\b(cara|bagaimana|gimana|langkah|panduan|tutorial|klik|tombol|menu\s+mana|lewati\s+mana|alur)\b",
    re.IGNORECASE,
)
_ADMIN_OPS_RE = re.compile(
    r"\b(password|reset\s+password|akun|user|pengguna|audit|log\s+email|log\s+aktivitas|smtp)\b",
    re.IGNORECASE,
)
_MONITORING_READ_RE = re.compile(
    r"\b(sertifikat|sertifikasi|kritis|expired|kadaluarsa|eksternal|internal|pegawai|skp|diklat|kpi|monitoring)\b",
    re.IGNORECASE,
)
_RESERVASI_READ_RE = re.compile(
    r"\b(kosong|tersedia|availability|slot|ruangan|ruang|jadwal|agenda|lacak|tracking|kode\s+booking|reservasi\s+saya|status\s+pengajuan|jam\s+operasional|kapasitas|fasilitas)\b",
    re.IGNORECASE,
)


def classify_auto_intent(
    message: str,
    history: List[Dict[str, Any]],
    portal: str,
    caps: Dict[str, Any],
) -> Tuple[str, str]:
    """Unified Smart Copilot intent router: memilih (chat|agent, intent_group) agar cepat dan hemat token."""
    msg = (message or "").strip()
    is_how_to = bool(_GUIDANCE_INTENT_RE.search(msg))
    is_action_verb = bool(_ACTION_INTENT_RE.search(msg))

    # Cek kelanjutan percakapan draft reservasi/reset jika user membalas slot yang ditanyakan (email/jam/tanggal/ruang)
    prev_assistant_asking_draft = False
    if history:
        for h in reversed(history[-4:]):
            if str(h.get("role") or "").lower() == "assistant":
                prev_txt = str(h.get("content") or "").lower()
                if any(kw in prev_txt for kw in ("draf reservasi", "draft reservasi", "email pemohon", "lengkapi data reservasi", "reset password")):
                    prev_assistant_asking_draft = True
                break

    if (is_action_verb and not is_how_to) or (
        prev_assistant_asking_draft and ("@" in msg or bool(re.search(r"\b\d{1,2}[:.]\d{2}\b|\bruang|\bworkshop|\b20\d{2}-\d{2}-\d{2}", msg, re.IGNORECASE)))
    ):
        if _ADMIN_OPS_RE.search(msg) and caps.get("is_super_admin"):
            return "agent", "admin_ops"
        if "approve" in msg.lower() or "setujui" in msg.lower() or "acc" in msg.lower() or "tolak" in msg.lower():
            return "agent", "reservasi_action"
        return "agent", "reservasi_action"

    if is_how_to and not _RESERVASI_READ_RE.search(msg) and not _MONITORING_READ_RE.search(msg):
        return "chat", "guidance"
    if _ADMIN_OPS_RE.search(msg) and caps.get("can_view_audit"):
        return "chat", "admin_ops"
    if _MONITORING_READ_RE.search(msg) or (portal == "monitoring" and not _RESERVASI_READ_RE.search(msg)):
        return "chat", "monitoring_read"
    if _RESERVASI_READ_RE.search(msg):
        return "chat", "reservasi_read"
    if is_how_to:
        return "chat", "guidance"
    return "chat", "monitoring_read" if portal == "monitoring" else "reservasi_read"


def _build_system_prompt(portal: str, mode: str, caps: Dict[str, Any], has_tools: bool) -> str:
    today_str = today_wib().isoformat()
    portal_label = {
        "reservasi": "Portal Manajemen TDC (/)",
        "dashboard": "Control Room Console (/dashboard)",
        "monitoring": "Monitoring Sertifikat & Pelatihan (/monitoring)",
    }.get(portal, "Portal Terpadu Divisi TDC")

    mode_rule = (
        "MODE READ & GUIDANCE: Jawab ringkas, akurat dari data tool, dan pandu langkah UI secara tepat. Jangan mengubah database."
        if mode == "chat"
        else (
            "MODE EKSEKUSI AGENT: Bantu buatkan draf reservasi/approval/bridge/administrasi via tool preview untuk memunculkan Kartu Konfirmasi HitL. "
            "Draft reservasi Tamu/Pegawai/Manajemen otomatis masuk status MENUNGGU PERSETUJUAN Admin/Staff di Control Room."
        )
    )
    return (
        f"Anda adalah TDC Copilot, asisten AI terpadu Divisi TDC PT PLN Nusantara Power Services. "
        f"Hari ini (WIB): {today_str}. Halaman aktif: {portal_label}. "
        f"Peran tervalidasi server: {caps['tier_label']} (NID: {caps['nid'] or 'Tamu'}).\n"
        f"{mode_rule}\n"
        f"Panduan navigasi UI resmi (sebutkan jika user ingin langkah manual + panggil `generate_ui_navigation_action` untuk tombol pintas):\n"
        f"- Portal /: klik tombol 'Ajukan Reservasi' (view='book') untuk 4-langkah stepper form mandiri, 'Lacak Status Pengajuan' (view='track') untuk cek kode booking, atau menu drawer 'Matriks Slot Harian' (view='matrix') & 'Katalog Ruangan' (view='services').\n"
        f"- /dashboard: tab 'Persetujuan & Antrean' (view='approvals') untuk ACC/Tolak pengajuan Pending, 'Kelola Agenda' (view='agenda'), 'Jadwal Bridge' (view='bridge').\n"
        f"- /monitoring: 'Ringkasan Eksekutif' (dashboard), 'Sertifikat Internal' (sertifikasi), 'Sertifikat Eksternal' (sertifikatEksternal), 'Direktori Pegawai' (pegawai).\n"
        f"Aturan wajib: 1) Bahasa Indonesia padat & terstruktur Markdown; 2) Jangan mengarang data ruangan/agenda/sertifikat; "
        f"3) Untuk buat draf reservasi otomatis, wajib pastikan nama ruangan valid, tanggal/jam, nama kegiatan, nama pemohon, email pemohon, serta kategori pemohon (`INTERNAL` untuk pegawai PLN vs `EKSTERNAL` + `agenda_pic_instansi` asal instansi bila eksternal/mitra/umum) lengkap (jika kurang, tanyakan yang kurang atau tawarkan tombol 'Ajukan Reservasi' mandiri); "
        f"4) Password tidak pernah dibaca plaintext (hanya Admin dapat reset via kartu konfirmasi)."
        + ("" if has_tools else "\nCatatan: Tidak ada tool aktif untuk permintaan ini.")
    )


def _trim_history(history: List[Dict[str, Any]], mode: str) -> List[Dict[str, str]]:
    max_turns = 8 if mode == "agent" else 6
    cleaned: List[Dict[str, str]] = []
    for item in history[-max_turns:]:
        if not isinstance(item, dict):
            continue
        role = str(item.get("role") or "").strip().lower()
        if role not in ("user", "assistant"):
            continue
        content = str(item.get("content") or "").strip()
        if not content:
            continue
        if len(content) > 800:
            content = content[:780] + "…"
        cleaned.append({"role": role, "content": content})
    return cleaned


_POOLED_HTTP_CLIENTS: Dict[Tuple[int, bool], Tuple[Any, httpx.AsyncClient]] = {}


def _get_pooled_async_client(ipv4_only: bool, timeout: float) -> httpx.AsyncClient:
    """Reuses TCP+TLS keep-alive client per event loop to skip repeated handshake overhead."""
    loop = asyncio.get_running_loop()
    key = (id(loop), ipv4_only)
    entry = _POOLED_HTTP_CLIENTS.get(key)
    if entry is not None:
        cached_loop, client = entry
        if cached_loop is loop and not client.is_closed:
            return client
        try:
            _POOLED_HTTP_CLIENTS.pop(key, None)
        except Exception:
            pass
    limits = httpx.Limits(max_connections=20, max_keepalive_connections=10, keepalive_expiry=45.0)
    if ipv4_only:
        transport = httpx.AsyncHTTPTransport(local_address="0.0.0.0")
        client = httpx.AsyncClient(transport=transport, timeout=timeout, limits=limits)
    else:
        client = httpx.AsyncClient(timeout=timeout, limits=limits)
    _POOLED_HTTP_CLIENTS[key] = (loop, client)
    return client


async def _post_json_with_ipv4_fallback(
    url: str,
    payload: Dict[str, Any],
    headers: Dict[str, str],
    timeout: float = 35.0,
) -> httpx.Response:
    parsed = urlparse(url)
    is_local = (parsed.hostname or "").lower() in ("127.0.0.1", "localhost", "::1")

    async def _send_once() -> httpx.Response:
        if not is_local:
            try:
                client = _get_pooled_async_client(True, timeout)
                return await client.post(url, json=payload, headers=headers, timeout=timeout)
            except OSError:
                pass
        client = _get_pooled_async_client(False, timeout)
        return await client.post(url, json=payload, headers=headers, timeout=timeout)

    retry_delays = (0.6, 1.2)
    resp: Optional[httpx.Response] = None
    for attempt in range(len(retry_delays) + 1):
        resp = await _send_once()
        if resp.status_code not in (502, 503, 504) or attempt >= len(retry_delays):
            return resp
        await asyncio.sleep(retry_delays[attempt])
    return resp  # pragma: no cover


def _translate_upstream_error(provider: str, status_code: int, body_text: str) -> AICopilotUpstreamError:
    low = (body_text or "").lower()
    if status_code == 429 or "rate limit" in low or "quota" in low or "resource_exhausted" in low:
        return AICopilotUpstreamError(
            429,
            f"Kuota/Rate Limit {provider.title()} sementara tercapai (HTTP 429). Coba lagi beberapa detik atau masukkan API Key BYOK Anda di Pengaturan Copilot.",
            "upstream_429",
        )
    if status_code in (401, 403):
        return AICopilotUpstreamError(
            status_code,
            f"Autentikasi {provider.title()} ditolak (HTTP {status_code}). Periksa API Key pada Pengaturan Copilot.",
            "upstream_auth",
        )
    if status_code in (502, 503, 504):
        return AICopilotUpstreamError(
            503 if status_code == 503 else 502,
            f"Layanan AI ({provider.title()}) sedang padat sementara (HTTP {status_code}). Silakan coba kirim ulang beberapa detik lagi.",
            "upstream_busy",
        )
    snippet = body_text.strip()[:220] if body_text else f"HTTP {status_code}"
    return AICopilotUpstreamError(
        502 if status_code >= 500 else 400,
        f"Provider AI ({provider}) mengembalikan error HTTP {status_code}: {snippet}",
        "upstream_error",
    )


def _get_llm_breaker(provider: str):
    from services.task_queue_backend import CircuitBreaker
    global _LLM_BREAKERS
    if "_LLM_BREAKERS" not in globals():
        _LLM_BREAKERS = {}
    key = (provider or "gemini").lower()
    if key not in _LLM_BREAKERS:
        _LLM_BREAKERS[key] = CircuitBreaker(failure_threshold=5, recovery_seconds=30.0)
    return _LLM_BREAKERS[key]


def _reset_llm_breakers() -> None:
    breakers = globals().get("_LLM_BREAKERS") or {}
    for b in breakers.values():
        b.reset()


async def _guarded_post_json(
    provider: str,
    url: str,
    payload: Dict[str, Any],
    headers: Dict[str, str],
    timeout: float = 35.0,
):
    breaker = _get_llm_breaker(provider)
    if not breaker.allow_request():
        raise AICopilotUpstreamError(
            503,
            f"Sirkuit proteksi provider AI ({provider.title()}) sedang cooldown sementara setelah kegagalan berulang. Coba lagi 30 detik lagi.",
            "circuit_open",
        )
    try:
        resp = await _post_json_with_ipv4_fallback(url, payload, headers, timeout=timeout)
    except Exception:
        breaker.record_failure()
        raise
    if resp.status_code >= 500:
        breaker.record_failure()
    elif resp.status_code < 400:
        breaker.record_success()
    return resp


async def test_ai_connection(cfg: Dict[str, Any]) -> Dict[str, Any]:
    """Uji koneksi cepat ke Omniroute atau Google Gemini API dengan biaya token minimal."""
    provider = cfg["provider"]
    model = _validate_model_name(cfg["model"])
    api_key = cfg["api_key"]
    if not api_key:
        return {
            "ok": False,
            "provider": provider,
            "model": model,
            "key_source": cfg["key_source"],
            "message": f"API Key untuk {provider.title()} belum dikonfigurasi.",
        }
    if provider == "omniroute" and not cfg.get("omniroute_base_url"):
        return {
            "ok": False,
            "provider": provider,
            "model": model,
            "key_source": cfg["key_source"],
            "message": "Base URL Omniroute belum dikonfigurasi.",
        }

    t0 = time.monotonic()
    try:
        if provider == "gemini":
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
            headers = {"Content-Type": "application/json", "x-goog-api-key": api_key}
            payload = {
                "contents": [{"role": "user", "parts": [{"text": "Balas tepat satu kata: OK"}]}],
                "generationConfig": {
                    "temperature": 0.0,
                    "maxOutputTokens": 12,
                    "thinkingConfig": {"thinkingLevel": "minimal"},
                },
            }
            resp = await _post_json_with_ipv4_fallback(url, payload, headers, timeout=15.0)
            if resp.status_code == 400 and "thinking" in (resp.text or "").lower():
                payload["generationConfig"].pop("thinkingConfig", None)
                resp = await _post_json_with_ipv4_fallback(url, payload, headers, timeout=15.0)
            if resp.status_code != 200:
                err = _translate_upstream_error("gemini", resp.status_code, resp.text)
                return {"ok": False, "provider": provider, "model": model, "key_source": cfg["key_source"], "message": err.message}
            data = resp.json()
            usage = data.get("usageMetadata", {})
            latency_ms = int((time.monotonic() - t0) * 1000)
            return {
                "ok": True,
                "provider": provider,
                "model": data.get("modelVersion") or model,
                "key_source": cfg["key_source"],
                "latency_ms": latency_ms,
                "total_tokens": usage.get("totalTokenCount", 0),
                "message": f"Terhubung ke Google Gemini ({model}) dalam {latency_ms} ms.",
            }

        # Omniroute OpenAI-compatible
        url = f"{cfg['omniroute_base_url']}/chat/completions"
        headers = {"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"}
        payload = {
            "model": model,
            "messages": [{"role": "user", "content": "Reply with one word: OK"}],
            "max_tokens": 8,
            "temperature": 0.0,
        }
        resp = await _post_json_with_ipv4_fallback(url, payload, headers, timeout=15.0)
        if resp.status_code != 200:
            err = _translate_upstream_error("omniroute", resp.status_code, resp.text)
            return {"ok": False, "provider": provider, "model": model, "key_source": cfg["key_source"], "message": err.message}
        data = resp.json()
        usage = data.get("usage") or {}
        latency_ms = int((time.monotonic() - t0) * 1000)
        return {
            "ok": True,
            "provider": provider,
            "model": data.get("model") or model,
            "key_source": cfg["key_source"],
            "latency_ms": latency_ms,
            "total_tokens": usage.get("total_tokens", 0),
            "message": f"Terhubung ke Omniroute ({model}) dalam {latency_ms} ms.",
        }
    except Exception as exc:
        return {
            "ok": False,
            "provider": provider,
            "model": model,
            "key_source": cfg["key_source"],
            "message": f"Gagal menghubungi {provider.title()}: {str(exc)[:180]}",
        }


def _execute_tool_with_scoped_db(
    tool_name: str,
    tool_args: Dict[str, Any],
    db: Optional[Session],
    caps: Dict[str, Any],
    current_user: Optional[Dict[str, Any]],
    mode: str,
) -> Any:
    """Buka sesi DB singkat hanya saat eksekusi tool dan langsung tutup sebelum await LLM berikutnya."""
    if db is not None:
        return execute_tool_call(tool_name, tool_args, db, caps, current_user, mode)
    tool_db = SessionLocal()
    try:
        return execute_tool_call(tool_name, tool_args, tool_db, caps, current_user, mode)
    finally:
        tool_db.close()


# Menjalankan loop percakapan tool-calling ke endpoint Omniroute (OpenAI-compatible)
async def _run_omniroute_turn(
    cfg: Dict[str, Any],
    mode: str,
    system_prompt: str,
    trimmed_history: List[Dict[str, str]],
    user_message: str,
    db: Optional[Session],
    caps: Dict[str, Any],
    current_user: Optional[Dict[str, Any]],
    intent_group: Optional[str] = None,
) -> Dict[str, Any]:
    tools_schema = build_openai_tools_schema(caps, mode, intent_group)
    messages: List[Dict[str, Any]] = [{"role": "system", "content": system_prompt}]
    messages.extend(trimmed_history)
    messages.append({"role": "user", "content": user_message})

    url = f"{cfg['omniroute_base_url']}/chat/completions"
    headers = {"Content-Type": "application/json", "Authorization": f"Bearer {cfg['api_key']}"}
    max_iters = 3 if mode == "agent" else 2
    max_tokens = 1536 if mode == "agent" else 768

    tools_used: List[str] = []
    pending_actions: List[Dict[str, Any]] = []
    ui_actions: List[Dict[str, Any]] = []
    total_tokens = 0
    reply_text = ""

    for step in range(max_iters):
        allow_tools_now = bool(tools_schema) and (step < max_iters - 1)
        payload: Dict[str, Any] = {
            "model": cfg["model"],
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": 0.15 if mode == "agent" else 0.25,
        }
        if allow_tools_now:
            payload["tools"] = tools_schema
            payload["tool_choice"] = "auto"

        resp = await _guarded_post_json("omniroute", url, payload, headers, timeout=40.0)
        if resp.status_code != 200:
            raise _translate_upstream_error("omniroute", resp.status_code, resp.text)

        data = resp.json()
        usage = data.get("usage") or {}
        total_tokens += int(usage.get("total_tokens") or 0)
        choices = data.get("choices") or []
        if not choices:
            break
        msg = choices[0].get("message") or {}
        tool_calls = msg.get("tool_calls") or []
        content = (msg.get("content") or "").strip()

        if not tool_calls:
            reply_text = content
            break

        messages.append({"role": "assistant", "content": msg.get("content") or "", "tool_calls": tool_calls})
        for tc in tool_calls[:4]:
            fn = tc.get("function") or {}
            tname = str(fn.get("name") or "")
            try:
                targs = json.loads(fn.get("arguments") or "{}")
            except Exception:
                targs = {}
            res = await run_in_threadpool(
                _execute_tool_with_scoped_db, tname, targs, db, caps, current_user, mode
            )
            tools_used.append(tname)
            if isinstance(res, dict):
                if res.get("pending_action"):
                    pending_actions.append(res["pending_action"])
                if res.get("ui_action"):
                    ui_actions.append(res["ui_action"])
            messages.append({
                "role": "tool",
                "tool_call_id": tc.get("id") or f"call_{len(tools_used)}",
                "content": prune_tool_output_for_llm(res),
            })

    if not reply_text:
        if pending_actions:
            reply_text = "Silakan tinjau detail pada kartu konfirmasi di bawah ini sebelum eksekusi."
        else:
            reply_text = "Permintaan telah diproses berdasarkan data sistem TDC."

    return {
        "reply": reply_text,
        "tools_used": tools_used,
        "pending_actions": pending_actions,
        "ui_actions": ui_actions,
        "tokens_used": total_tokens,
    }


# Menjalankan loop percakapan function-calling ke Google Gemini REST API v1beta
async def _run_gemini_turn(
    cfg: Dict[str, Any],
    mode: str,
    system_prompt: str,
    trimmed_history: List[Dict[str, str]],
    user_message: str,
    db: Optional[Session],
    caps: Dict[str, Any],
    current_user: Optional[Dict[str, Any]],
    intent_group: Optional[str] = None,
) -> Dict[str, Any]:
    model_name = _validate_model_name(cfg["model"])
    tools_schema = build_gemini_tools_schema(caps, mode, intent_group)
    contents: List[Dict[str, Any]] = []
    for h in trimmed_history:
        g_role = "model" if h["role"] == "assistant" else "user"
        contents.append({"role": g_role, "parts": [{"text": h["content"]}]})
    contents.append({"role": "user", "parts": [{"text": user_message}]})

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent"
    headers = {"Content-Type": "application/json", "x-goog-api-key": cfg["api_key"]}
    max_iters = 3 if mode == "agent" else 2
    thinking_level = "medium" if mode == "agent" else "minimal"
    max_tokens = 1536 if mode == "agent" else 768

    tools_used: List[str] = []
    pending_actions: List[Dict[str, Any]] = []
    ui_actions: List[Dict[str, Any]] = []
    total_tokens = 0
    reply_text = ""

    for step in range(max_iters):
        allow_tools_now = bool(tools_schema) and (step < max_iters - 1)
        payload: Dict[str, Any] = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": contents,
            "generationConfig": {
                "temperature": 0.15 if mode == "agent" else 0.25,
                "maxOutputTokens": max_tokens,
                "thinkingConfig": {"thinkingLevel": thinking_level},
            },
        }
        if allow_tools_now:
            payload["tools"] = tools_schema

        resp = await _guarded_post_json("gemini", url, payload, headers, timeout=40.0)
        if resp.status_code == 400 and "thinking" in (resp.text or "").lower():
            payload["generationConfig"].pop("thinkingConfig", None)
            resp = await _guarded_post_json("gemini", url, payload, headers, timeout=40.0)
        if resp.status_code != 200:
            raise _translate_upstream_error("gemini", resp.status_code, resp.text)

        data = resp.json()
        usage = data.get("usageMetadata") or {}
        total_tokens += int(usage.get("totalTokenCount") or 0)
        candidates = data.get("candidates") or []
        if not candidates:
            break
        parts = ((candidates[0].get("content") or {}).get("parts")) or []
        fn_calls = [p["functionCall"] for p in parts if isinstance(p, dict) and p.get("functionCall")]
        texts = [p.get("text", "") for p in parts if isinstance(p, dict) and "text" in p and not p.get("thought")]

        if not fn_calls:
            reply_text = "\n".join(t for t in texts if t).strip()
            break

        contents.append({"role": "model", "parts": parts})
        resp_parts: List[Dict[str, Any]] = []
        for fc in fn_calls[:4]:
            tname = str(fc.get("name") or "")
            targs = fc.get("args") or {}
            res = await run_in_threadpool(
                _execute_tool_with_scoped_db, tname, targs, db, caps, current_user, mode
            )
            tools_used.append(tname)
            if isinstance(res, dict):
                if res.get("pending_action"):
                    pending_actions.append(res["pending_action"])
                if res.get("ui_action"):
                    ui_actions.append(res["ui_action"])
            trimmed_json = json.loads(prune_tool_output_for_llm(res))
            resp_parts.append({"functionResponse": {"name": tname, "response": {"result": trimmed_json}}})
        contents.append({"role": "user", "parts": resp_parts})

    if not reply_text:
        if pending_actions:
            reply_text = "Silakan tinjau detail pada kartu konfirmasi di bawah ini sebelum eksekusi."
        else:
            reply_text = "Permintaan telah diproses berdasarkan data sistem TDC."

    return {
        "reply": reply_text,
        "tools_used": tools_used,
        "pending_actions": pending_actions,
        "ui_actions": ui_actions,
        "tokens_used": total_tokens,
    }


async def run_copilot_chat(
    message: str,
    mode: str,
    portal: str,
    history: List[Dict[str, Any]],
    db: Optional[Session],
    caps: Dict[str, Any],
    current_user: Optional[Dict[str, Any]],
    cfg: Dict[str, Any],
    client_ip: str = "127.0.0.1",
) -> Dict[str, Any]:
    """Orkestrator utama satu giliran percakapan TDC Copilot (bebas menahan DB session saat await LLM)."""
    cleaned_msg = (message or "").strip()
    if not cleaned_msg:
        raise AICopilotUpstreamError(400, "Pesan tidak boleh kosong.", "empty_message")
    if len(cleaned_msg) > MAX_USER_MESSAGE_CHARS:
        raise AICopilotUpstreamError(
            400,
            f"Pesan maksimal {MAX_USER_MESSAGE_CHARS} karakter agar kuota API tetap hemat.",
            "message_too_long",
        )
    _validate_model_name(cfg.get("model") or "")
    if not cfg.get("api_key"):
        raise AICopilotUpstreamError(
            400,
            f"API Key untuk provider {cfg['provider'].title()} belum tersedia. Isi melalui Pengaturan Copilot (BYOK) atau Control Room.",
            "missing_api_key",
        )
    if cfg.get("provider") == "omniroute" and not cfg.get("omniroute_base_url"):
        raise AICopilotUpstreamError(
            400,
            "Base URL Omniroute belum dikonfigurasi.",
            "missing_base_url",
        )

    quota_info = check_and_consume_quota(caps, client_ip)
    req_mode = str(mode or "auto").strip().lower()
    norm_portal = portal if portal in ("reservasi", "dashboard", "monitoring") else "reservasi"
    if req_mode == "auto":
        norm_mode, intent_group = classify_auto_intent(cleaned_msg, history or [], norm_portal, caps)
    elif req_mode == "agent":
        norm_mode, intent_group = "agent", None
    else:
        norm_mode, intent_group = "chat", None

    has_tools = bool(get_allowed_tools_for_intent(caps, norm_mode, intent_group))
    system_prompt = _build_system_prompt(norm_portal, norm_mode, caps, has_tools)
    trimmed_hist = _trim_history(history or [], norm_mode)

    try:
        if cfg["provider"] == "gemini":
            result = await _run_gemini_turn(
                cfg,
                norm_mode,
                system_prompt,
                trimmed_hist,
                cleaned_msg,
                db,
                caps,
                current_user,
                intent_group=intent_group,
            )
        else:
            result = await _run_omniroute_turn(
                cfg,
                norm_mode,
                system_prompt,
                trimmed_hist,
                cleaned_msg,
                db,
                caps,
                current_user,
                intent_group=intent_group,
            )
    except AICopilotUpstreamError:
        raise
    except httpx.TimeoutException:
        raise AICopilotUpstreamError(
            504,
            f"Waktu tunggu provider {cfg['provider'].title()} habis. Silakan coba lagi.",
            "upstream_timeout",
        )
    except httpx.ConnectError:
        raise AICopilotUpstreamError(
            502,
            f"Tidak dapat menjangkau server {cfg['provider'].title()}. Pastikan layanan AI aktif atau beralih ke provider lain.",
            "upstream_offline",
        )

    return {
        "status": "success",
        "mode": norm_mode,
        "requested_mode": req_mode,
        "intent_group": intent_group or "full",
        "provider": cfg["provider"],
        "model": cfg["model"],
        "thinking_level": "medium" if (cfg["provider"] == "gemini" and norm_mode == "agent") else ("minimal" if cfg["provider"] == "gemini" else None),
        "reply": result["reply"],
        "tools_used": result["tools_used"],
        "pending_actions": result["pending_actions"],
        "ui_actions": result["ui_actions"],
        "tokens_used": result["tokens_used"],
        "quota": quota_info,
    }
