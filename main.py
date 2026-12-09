# ============================================================================
# KATEGORI        : BACKEND - APP ENTRYPOINT & MIDDLEWARE
# FUNGSI          : Entrypoint FastAPI terpadu, registrasi 20 router, urutan
#                   middleware ASGI, header CSP per rute, health probe, WebSocket
#                   /ws, serta portal HTML Monitoring, Reservasi, & Verifikasi QR.
# CARI            : [CARI: entrypoint FastAPI, middleware ASGI, CSP, APP_ROOT_PATH, /api/v1/, /livez, /readyz, /ws, verify sertifikat]
# TITIK UBAH UTAMA: lifespan, _SubpathRootMiddleware, security_headers, websocket_endpoint, readiness_probe, _render_cached_template, serve_tdc_control_room
# ============================================================================

"""
Entrypoint Utama Backend MVC (Python FastAPI)
Sistem Informasi Monitoring Pelatihan & Sertifikasi Pegawai — PT PLN Nusantara Power Services (Divisi TDC)

Pembagian Router Controller (Terintegrasi Dafa & Theo):
1. Dafa (dev-dafa):
   - controllers/auth_controller.py          -> /api/auth/* (Login, Loop-Back, & RBAC 4 Aktor)
   - controllers/sertifikasi_controller.py   -> /api/sertifikasi/*, /api/pelatihan/*, /api/dashboard/summary
   - controllers/email_controller.py         -> /api/notifications/email/* (SMTP H-60 & H-30 + CC Tim Perencanaan TDC)
   - services/file_ingest_service.py         -> Auto-rename PDF & Hook Auto-Slicer
2. Theo (dev-theo):
   - config/database.py & models/*           -> Koneksi MySQL 8.0 & 8 Model Tabel SQLAlchemy
   - controllers/master_controller.py        -> /api/jabatan/*, /api/pegawai/*, /api/master-sertifikasi/*
   - controllers/bulk_import_controller.py   -> /api/import/* (Template Baku & Anti-Duplikat 4 Parameter) & /api/export/*
3. Fawwaz (dev-fawwaz):
   - views/* & public/*                      -> Frontend UI, Sticky Header, Dashboard Manajemen (Bar/Oval Chart + Toggle Lihat Detail)
"""

import asyncio
from contextlib import asynccontextmanager
import json
import logging
import os
import re
import secrets
from typing import Any, Dict, Optional, Tuple
from urllib.parse import urlparse
from fastapi import Depends, FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from sqlalchemy.orm import Session
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

from config.database import engine, get_db, test_db_connection
from config.observability import (
    RequestIdMiddleware,
    configure_logging,
    init_sentry,
    mount_prometheus_metrics,
)
from config.paths import PUBLIC_TDC_DIR
from config.settings import is_strict_env, settings, validate_startup_settings
from controllers.auth_controller import router as auth_router, tdc_auth_router
from controllers.sertifikasi_controller import router as sertifikasi_router
from controllers.email_controller import router as email_router
from controllers.master_controller import router as master_router
from controllers.bulk_import_controller import router as bulk_import_router
from controllers.db_viewer_controller import router as db_viewer_router
from controllers.user_controller import router as user_router
from controllers.audit_controller import router as audit_router
from controllers.admin_controller import router as admin_router
from controllers.sertifikat_eksternal_controller import router as sertifikat_eksternal_router
from controllers.reservasi.room_controller import router as tdc_room_router
from controllers.reservasi.agenda_controller import router as tdc_agenda_router
from controllers.reservasi.presensi_controller import router as tdc_presensi_router
from controllers.reservasi.dashboard_controller import router as tdc_dashboard_router
from controllers.reservasi.slideshow_controller import router as tdc_slideshow_router
from controllers.reservasi.setting_controller import router as tdc_setting_router
from controllers.reservasi.tdc_user_controller import router as tdc_user_router
from controllers.reservasi.backup_controller import router as tdc_backup_router
from controllers.ai_copilot_controller import router as ai_copilot_router
from services.rbac_middleware import require_any_authenticated
from services.reservasi.realtime import realtime_manager

configure_logging()


# Siklus hidup startup/shutdown modern: inisialisasi logging, validasi config strict, dan pembersihan koneksi/WS
@asynccontextmanager
async def lifespan(_app: FastAPI):
    configure_logging()
    validate_startup_settings()
    init_sentry()
    try:
        realtime_manager.set_loop(asyncio.get_running_loop())
    except Exception:
        pass
    logging.getLogger("tdc.app").info("Portal Terpadu TDC siap melayani (APP_ENV=%s)", settings.app_env)
    try:
        yield
    finally:
        try:
            await realtime_manager.shutdown()
        except Exception:
            pass
        try:
            engine.dispose()
        except Exception:
            pass


app = FastAPI(
    title="Portal Terpadu Divisi TDC — PT PLN Nusantara Power Services",
    version="3.0.0-TERPADU",
    root_path=settings.app_root_path,
    lifespan=lifespan,
    description="Gateway Terpadu Manajemen TDC (Reservasi Ruangan) & Sistem Monitoring Sertifikat/Pelatihan dengan SSO & Dual-Role RBAC."
)

def _allowed_cors_origins() -> list[str]:
    env_origins = settings.allowed_origins
    if env_origins:
        return env_origins
    origins: list[str] = []
    pub_url = settings.public_base_url
    if pub_url.startswith(("http://", "https://")):
        origins.append(pub_url)
    vercel_url = settings.vercel_url
    if vercel_url:
        origins.append(f"https://{vercel_url}")
    if not is_strict_env():
        origins.extend([
            "http://127.0.0.1:8602",
            "http://localhost:8602",
            "http://127.0.0.1:8000",
            "http://localhost:8000",
            "http://testserver",
        ])
    return list(dict.fromkeys(origins))


class _ConditionalProxyHeadersMiddleware:
    """
    Wrapper ASGI untuk `uvicorn.middleware.proxy_headers.ProxyHeadersMiddleware`:
    hanya mempercayai `X-Forwarded-For` / `X-Forwarded-Proto` saat `TRUST_PROXY_HEADERS=1`
    dan hanya dari daftar proxy tepercaya `FORWARDED_ALLOW_IPS` (F-15, ENT-18).
    """

    def __init__(self, app_asgi):
        self.app = app_asgi
        self._cached_hosts: str = ""
        self._proxy_mw = None

    async def __call__(self, scope, receive, send):
        if settings.trust_proxy_headers:
            allow_ips = settings.forwarded_allow_ips or "127.0.0.1"
            if self._proxy_mw is None or self._cached_hosts != allow_ips:
                trusted = [h.strip() for h in allow_ips.split(",") if h.strip()] or ["127.0.0.1"]
                self._proxy_mw = ProxyHeadersMiddleware(self.app, trusted_hosts=trusted)
                self._cached_hosts = allow_ips
            await self._proxy_mw(scope, receive, send)
            return
        await self.app(scope, receive, send)


class _SubpathRootMiddleware:
    """
    ASGI wrapper untuk `APP_ROOT_PATH` (mis. `/tdc` di intranet PLN) dan alias `/api/v1/` (ENT-24):
    - Jika request masuk membawa prefix `APP_ROOT_PATH`, strip prefix dari `scope['path']`
      dan set `scope['root_path']` agar HTML, aset statis, API, dan WebSocket `/ws` identik.
    - Alias `/api/v1/*` di-rewrite secara transparan ke `/api/*` di level ASGI.
    """

    def __init__(self, app_asgi):
        self.app = app_asgi

    async def __call__(self, scope, receive, send):
        if scope.get("type") in ("http", "websocket"):
            path = scope.get("path") or ""
            raw_path = scope.get("raw_path")
            new_scope = None
            prefix = settings.app_root_path
            if prefix and (path == prefix or path.startswith(prefix + "/")):
                new_scope = dict(scope)
                path = path[len(prefix):] or "/"
                new_scope["path"] = path
                # Strip prefix sudah dilakukan di path; reset root_path agar Starlette Mount(StaticFiles) tidak mismatch.
                new_scope["root_path"] = ""
                if isinstance(raw_path, (bytes, bytearray)):
                    b_prefix = prefix.encode("utf-8")
                    if raw_path == b_prefix or raw_path.startswith(b_prefix + b"/"):
                        raw_path = raw_path[len(b_prefix):] or b"/"
                        new_scope["raw_path"] = raw_path
            if path.startswith("/api/v1/"):
                if new_scope is None:
                    new_scope = dict(scope)
                new_scope["path"] = "/api/" + path[len("/api/v1/"):]
                if isinstance(raw_path, (bytes, bytearray)) and raw_path.startswith(b"/api/v1/"):
                    new_scope["raw_path"] = b"/api/" + raw_path[len(b"/api/v1/"):]
            if new_scope is not None:
                await self.app(new_scope, receive, send)
                return
        await self.app(scope, receive, send)


app.add_middleware(GZipMiddleware, minimum_size=1024)
app.add_middleware(
    CORSMiddleware,
    allow_origins=_allowed_cors_origins(),
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-CSRF-Token", "X-AI-Provider", "X-AI-API-Key", "X-AI-Model", "X-AI-Base-URL"],
)
app.add_middleware(_ConditionalProxyHeadersMiddleware)
app.add_middleware(_SubpathRootMiddleware)

# ==============================================================================
# REGISTRASI ROUTER TERPADU (MONITORING + MANAJEMEN TDC)
# ==============================================================================
app.include_router(auth_router)
app.include_router(tdc_auth_router)
app.include_router(sertifikasi_router)
app.include_router(email_router)
app.include_router(master_router)
app.include_router(bulk_import_router)
app.include_router(db_viewer_router)
app.include_router(user_router)
app.include_router(audit_router)
app.include_router(admin_router)
app.include_router(sertifikat_eksternal_router)
app.include_router(tdc_room_router)
app.include_router(tdc_agenda_router)
app.include_router(tdc_presensi_router)
app.include_router(tdc_dashboard_router)
app.include_router(tdc_slideshow_router)
app.include_router(tdc_setting_router)
app.include_router(tdc_user_router)
app.include_router(tdc_backup_router)
app.include_router(ai_copilot_router)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def _serve_uploaded_media(folder: str, filename: str, db: Session):
    """Sajikan media unggahan dari `DocumentStorageAdapter`/`SlideshowMedia` terlebih dahulu (anti-stale pod disk), lalu fallback aset statis."""
    safe_name = os.path.basename(filename or "")
    if not safe_name:
        raise HTTPException(status_code=404, detail="Gambar media tidak ditemukan.")
    try:
        from services.reservasi.media_helper import read_uploaded_media

        loaded = read_uploaded_media(folder, safe_name, db, prefer_presigned=True)
        if loaded is not None:
            content, mime_type, presigned_url = loaded
            if presigned_url:
                return RedirectResponse(
                    url=presigned_url,
                    status_code=307,
                    headers={"Cache-Control": "public, max-age=300"},
                )
            if content:
                return Response(
                    content=content,
                    media_type=mime_type,
                    headers={"Cache-Control": "public, max-age=604800, stale-while-revalidate=86400"},
                )
    except Exception:
        pass
    for sub in (("images", folder), ("assets", "images", folder)):
        candidate = os.path.join(PUBLIC_TDC_DIR, *sub, safe_name)
        if os.path.isfile(candidate):
            return FileResponse(candidate, headers={"Cache-Control": "public, max-age=604800, stale-while-revalidate=86400"})
    raise HTTPException(status_code=404, detail="Gambar media tidak ditemukan.")


@app.get("/api/jobs/{job_id}", summary="Status Eksekusi Background Job (TaskQueueAdapter)")
def get_task_job_status(job_id: str, current_user: Dict[str, Any] = Depends(require_any_authenticated)):
    from services.task_queue_backend import get_job_status

    job = get_job_status(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Status job tidak ditemukan atau sudah kedaluwarsa.")
    role = str(current_user.get("role") or "").lower()
    owner_id = job.get("owner_user_id")
    if role not in ("admin", "staff") and owner_id != current_user.get("id_user"):
        raise HTTPException(status_code=403, detail="Akses ditolak untuk melihat job pengguna lain.")
    return {"status": True, "data": job}


@app.get("/images/carousels/{filename}", include_in_schema=False)
def serve_carousel_image(filename: str, db: Session = Depends(get_db)):
    return _serve_uploaded_media("carousels", filename, db)


@app.get("/images/rooms/{filename}", include_in_schema=False)
def serve_room_image(filename: str, db: Session = Depends(get_db)):
    return _serve_uploaded_media("rooms", filename, db)


# Mount folder statis Monitoring & Manajemen TDC (hanya mount aktif: /public & /assets)
pub_dir = os.path.join(BASE_DIR, "public")
if os.path.exists(pub_dir):
    app.mount("/public", StaticFiles(directory=pub_dir), name="public")
_tdc_assets_path = os.path.join(PUBLIC_TDC_DIR, "assets")
if os.path.exists(_tdc_assets_path):
    app.mount("/assets", StaticFiles(directory=_tdc_assets_path), name="tdc_assets")
storage_dir = os.path.join(BASE_DIR, "storage")


# Kebijakan keamanan HTTP, Cache-Control, dan Content-Security-Policy terpisah antara rute strict vs portal Vue 2
@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "same-origin")
    response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    path = request.url.path
    prefix = settings.app_root_path
    if prefix and (path == prefix or path.startswith(prefix + "/")):
        path = path[len(prefix):] or "/"
    if path.startswith("/api/v1/"):
        path = "/api/" + path[len("/api/v1/"):]
    if path.startswith("/presensi/"):
        response.headers.setdefault("Permissions-Policy", "camera=(self), microphone=(), geolocation=()")
    else:
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    if path in ("/dashboard", "/oauth-popup-result"):
        response.headers["Cross-Origin-Opener-Policy"] = "same-origin-allow-popups"
    else:
        response.headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")
    response.headers.setdefault("Cross-Origin-Resource-Policy", "same-origin")
    response.headers.setdefault("X-Permitted-Cross-Domain-Policies", "none")
    if request.url.scheme == "https" or request.headers.get("x-forwarded-proto", "").lower() == "https":
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")

    if path.startswith("/verify/cert/") or path.startswith("/sertifikat/verifikasi/"):
        response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
        response.headers["Pragma"] = "no-cache"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' data: blob:; font-src 'self' data:; style-src 'self' 'unsafe-inline'; script-src 'self'; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'self'"
        )
    elif path.startswith("/presensi/"):
        response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
        response.headers["Pragma"] = "no-cache"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; "
            "img-src 'self' data: blob:; "
            "font-src 'self' data:; "
            "style-src 'self' 'unsafe-inline'; "
            "script-src 'self'; "
            "connect-src 'self'; "
            "object-src 'none'; "
            "base-uri 'self'; "
            "form-action 'self'; "
            "frame-ancestors 'self'"
        )
    elif path == "/oauth-popup-result":
        response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
        response.headers["Pragma"] = "no-cache"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
            "object-src 'none'; base-uri 'self'; frame-ancestors 'self'"
        )
    elif path.startswith("/api/") or path in ("/livez", "/readyz", "/metrics"):
        # Data API & probes bersifat dinamis/pribadi: jangan pernah di-cache oleh CDN/browser bersama
        response.headers.setdefault("Cache-Control", "no-store")
        response.headers.setdefault("Content-Security-Policy", "default-src 'none'; frame-ancestors 'self'")
    elif path.startswith("/public/js/"):
        if request.query_params.get("v"):
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        else:
            # Modul ES di-import tanpa query versi → selalu revalidasi (ETag) agar tidak campur versi setelah deploy
            response.headers["Cache-Control"] = "public, max-age=0, must-revalidate"
    elif path.startswith("/assets/"):
        if request.query_params.get("v"):
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        elif "/images/" in path or "/fonts/" in path or "/webfonts/" in path or "/vendor/" in path:
            response.headers["Cache-Control"] = "public, max-age=604800, stale-while-revalidate=86400"
        else:
            response.headers["Cache-Control"] = "public, max-age=0, must-revalidate"
    elif path.startswith("/images/"):
        response.headers.setdefault("Cache-Control", "public, max-age=604800, stale-while-revalidate=86400")
    elif path.startswith("/public/"):
        if request.query_params.get("v"):
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        else:
            response.headers["Cache-Control"] = "public, max-age=86400"
    elif path in ("/", "/index.html", "/monitoring", "/monitoring/", "/monitoring/index.html", "/reservasi", "/about", "/services", "/contact", "/today"):
        response.headers.setdefault("Cache-Control", "no-cache")

    if "Content-Security-Policy" not in response.headers and not path.startswith(("/api/", "/public/", "/assets/", "/images/", "/storage/")):
        if path in ("/monitoring", "/monitoring/", "/monitoring/index.html", "/index.html"):
            response.headers["Content-Security-Policy"] = (
                "default-src 'self'; "
                "img-src 'self' data: blob:; "
                "font-src 'self' data:; "
                "style-src 'self' 'unsafe-inline'; "
                "script-src 'self'; "
                "worker-src 'self' blob:; "
                "connect-src 'self' ws: wss:; "
                "frame-src 'self' blob:; "
                "object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'self'"
            )
        elif path.startswith("/db-viewer"):
            response.headers["Content-Security-Policy"] = (
                "default-src 'self'; "
                "img-src 'self' data: blob:; "
                "font-src 'self' https://fonts.gstatic.com https://cdnjs.cloudflare.com data:; "
                "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com https://cdnjs.cloudflare.com; "
                "script-src 'self' 'unsafe-inline' 'unsafe-eval' https://cdn.jsdelivr.net https://cdnjs.cloudflare.com; "
                "connect-src 'self'; "
                "object-src 'none'; base-uri 'self'; frame-ancestors 'self'"
            )
        else:
            # Portal Manajemen TDC / Dashboard Control Room memakai Vue 2 runtime compiler ('unsafe-eval') + Google Maps iframe
            response.headers["Content-Security-Policy"] = (
                "default-src 'self'; "
                "img-src 'self' data: blob:; "
                "font-src 'self' data:; "
                "style-src 'self' 'unsafe-inline'; "
                "script-src 'self' 'unsafe-inline' 'unsafe-eval'; "
                "worker-src 'self' blob:; "
                "connect-src 'self' ws: wss:; "
                "frame-src 'self' blob: https://maps.google.com https://www.google.com; "
                "object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'self'"
            )
    return response


app.add_middleware(RequestIdMiddleware)
mount_prometheus_metrics(app)


@app.exception_handler(Exception)
async def global_unhandled_exception_handler(request: Request, exc: Exception):
    import uuid
    err_id = uuid.uuid4().hex[:10]
    logging.getLogger("tdc.app").exception("Unhandled error [%s] on %s %s", err_id, request.method, request.url.path)
    is_prod = is_strict_env()
    msg = (
        f"Terjadi kesalahan internal server (ref: {err_id})."
        if is_prod
        else f"Terjadi kesalahan internal server ({type(exc).__name__}, ref: {err_id})."
    )
    req_id = getattr(getattr(request, "state", None), "request_id", None)
    headers = {"X-Request-ID": req_id} if req_id else None
    return JSONResponse(status_code=500, content={"detail": msg, "error_id": err_id}, headers=headers)


@app.get("/storage/sertifikat/{file_path:path}")
def serve_local_certificate(file_path: str, current_user: Dict[str, Any] = Depends(require_any_authenticated)):
    """
    Berkas PDF lokal (mode pengembangan) kini hanya bisa diunduh setelah login.
    Dahulu folder storage/ dipublikasikan tanpa autentikasi.
    Viewer hanya boleh mengunduh berkas yang diawali NID miliknya.
    """
    base = os.path.realpath(os.path.join(storage_dir, "sertifikat"))
    full = os.path.realpath(os.path.join(base, file_path))
    if not full.startswith(base + os.sep) or not os.path.isfile(full) or not full.lower().endswith(".pdf"):
        raise HTTPException(status_code=404, detail="Berkas tidak ditemukan.")
    if current_user.get("role") == "viewer":
        own_nid = str(current_user.get("nid") or current_user.get("sub") or "").upper()
        if not own_nid or not os.path.basename(full).upper().startswith(own_nid + "_"):
            raise HTTPException(status_code=403, detail="Akses ditolak.")
    return FileResponse(full, media_type="application/pdf", headers={"Cache-Control": "private, no-store"})


def _is_ws_origin_allowed(websocket: WebSocket) -> bool:
    origin = (websocket.headers.get("origin") or "").strip()
    if not origin:
        # Di staging/production wajib menyertakan Origin yang sah; di dev/test client non-browser boleh kosong
        return not is_strict_env()
    if origin.lower() == "null":
        return False
    norm_origin = origin.rstrip("/")
    allowed = {o.rstrip("/").lower() for o in _allowed_cors_origins()}
    if norm_origin.lower() in allowed:
        return True
    orig_host = (urlparse(norm_origin).hostname or "").lower()
    if not orig_host:
        return False
    host_candidates = set()
    raw_host = (websocket.headers.get("host") or "").split(":")[0].strip().lower()
    if raw_host:
        host_candidates.add(raw_host)
    if settings.trust_proxy_headers:
        xfh = (websocket.headers.get("x-forwarded-host") or "").strip()
        if xfh:
            first_xfh = xfh.split(",")[0].strip().split(":")[0].lower()
            if first_xfh:
                host_candidates.add(first_xfh)
    return orig_host in host_candidates


# Penerbitan tiket WebSocket sekali pakai (30 detik) dan endpoint /ws bertier (public/viewer/privileged)
@app.post("/api/ws-ticket", summary="Terbitkan Tiket WebSocket Sekali Pakai (30 Detik)")
def issue_ws_ticket(current_user: Dict[str, Any] = Depends(require_any_authenticated)):
    from services.state_backend import get_state_backend

    ticket = secrets.token_urlsafe(24)
    get_state_backend().set_json(
        f"ws_ticket:{ticket}",
        {
            "id_user": int(current_user.get("id_user") or 0),
            "role": str(current_user.get("role") or "viewer"),
            "reservasi_role": str(current_user.get("reservasi_role") or current_user.get("role") or "viewer"),
            "can_access_dashboard": bool(current_user.get("can_access_dashboard")),
        },
        ttl_seconds=30,
    )
    return {"status": True, "ticket": ticket, "expires_in": 30}


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    from services.auth_service import decode_access_token, is_token_jti_revoked
    from services.audit_service import _client_ip as _safe_client_ip
    from services.rbac_middleware import resolve_live_account_and_reservasi
    from services.state_backend import get_state_backend

    # F-23 / F-54: tolak total `?token=` di query string agar JWT tidak bocor ke log proxy/browser
    if "token" in websocket.query_params:
        await websocket.close(code=1008)
        return

    # Validasi Origin terhadap ALLOWED_ORIGINS / same-host
    if not _is_ws_origin_allowed(websocket):
        await websocket.close(code=1008)
        return

    tier = "public"
    ticket_param = (websocket.query_params.get("ticket") or "").strip()
    if ticket_param:
        ticket_data = get_state_backend().pop_json(f"ws_ticket:{ticket_param}")
        if not ticket_data:
            await websocket.close(code=1008)
            return
        try:
            live = resolve_live_account_and_reservasi({"id_user": ticket_data.get("id_user")})
        except Exception:
            live = None
        if live is not None and not live.get("is_active"):
            await websocket.close(code=1008)
            return
        r_role = str((live or ticket_data).get("reservasi_role") or "").strip().lower()
        can_dash = bool((live or ticket_data).get("can_access_dashboard"))
        if r_role in ("admin", "staff", "manajemen") or can_dash:
            tier = "privileged"
        else:
            tier = "viewer"
    else:
        raw_cookie = (websocket.cookies.get("access_token") or "").strip()
        if raw_cookie:
            try:
                payload = decode_access_token(raw_cookie)
            except Exception:
                payload = None
            if payload and payload.get("pv") and not is_token_jti_revoked(payload.get("jti")):
                try:
                    live = resolve_live_account_and_reservasi(payload)
                except Exception:
                    live = None
                if live is not None:
                    live_pv = live.get("pv") or ""
                    if live.get("is_active") and (not live_pv or payload.get("pv") == live_pv):
                        r_role = str(live.get("reservasi_role") or "").strip().lower()
                        if r_role in ("admin", "staff", "manajemen") or bool(live.get("can_access_dashboard")):
                            tier = "privileged"
                        else:
                            tier = "viewer"

    ip = _safe_client_ip(websocket) or (websocket.client.host if websocket.client else "127.0.0.1") or "127.0.0.1"
    accepted = await realtime_manager.connect(websocket, tier=tier, client_ip=ip)
    if not accepted:
        return
    try:
        while True:
            msg = await websocket.receive_text()
            if len(msg) > 4096:
                await websocket.close(code=1009)
                await realtime_manager.disconnect(websocket)
                break
            if msg == "ping":
                await websocket.send_text('{"event":"pong","data":{}}')
    except WebSocketDisconnect:
        await realtime_manager.disconnect(websocket)
    except Exception:
        await realtime_manager.disconnect(websocket)


def _check_redis_readiness() -> Optional[bool]:
    if not settings.redis_url:
        return None
    try:
        import redis  # type: ignore

        client = redis.from_url(settings.redis_url, socket_timeout=1.5, socket_connect_timeout=1.5)
        try:
            return bool(client.ping())
        finally:
            client.close()
    except Exception:
        return False


def _check_storage_readiness() -> Optional[bool]:
    mode = settings.storage_backend
    if mode in ("", "database", "database_bytea"):
        return None
    try:
        from services.storage_backend import get_storage_backend

        if mode in ("local_fs", "local_filesystem_nas"):
            nas_dir = settings.storage_nas_dir
            if not nas_dir or not os.path.isdir(nas_dir):
                return False
            return os.access(nas_dir, os.R_OK | os.W_OK)
        adapter = get_storage_backend()
        if mode in ("s3", "s3_compatible"):
            if adapter.name != "s3_compatible":
                return False
            adapter._s3.head_bucket(Bucket=adapter.bucket)
            return True
        return adapter.name != "database_bytea"
    except Exception:
        return False


# Probe Kubernetes/Docker liveness ringan (tanpa query DB) dan readiness check (DB, Redis, Storage -> 503 bila gagal)
@app.get("/livez", tags=["Health"], summary="Liveness Probe (Ringan Tanpa I/O)")
def liveness_probe():
    return JSONResponse(
        status_code=200,
        content={"status": "alive"},
        headers={"Cache-Control": "no-store"},
    )


@app.get("/readyz", tags=["Health"], summary="Readiness Probe (DB, Redis & Storage — HTTP 503 bila Unhealthy)")
def readiness_probe():
    db_status = test_db_connection()
    db_ok = bool(db_status.get("connected"))
    checks: Dict[str, Any] = {"database": db_ok}

    redis_ok = _check_redis_readiness()
    if redis_ok is not None:
        checks["redis"] = redis_ok

    storage_ok = _check_storage_readiness()
    if storage_ok is not None:
        checks["storage"] = storage_ok

    all_ok = db_ok and (redis_ok is not False) and (storage_ok is not False)
    return JSONResponse(
        status_code=200 if all_ok else 503,
        content={"status": "ready" if all_ok else "not_ready", "checks": checks},
        headers={"Cache-Control": "no-store"},
    )


@app.get("/api/health")
def health_check():
    db_status = test_db_connection()
    connected = bool(db_status.get("connected"))
    payload = {
        "status": "ok" if connected else "degraded",
        "service": "Portal Terpadu PLN NPS Divisi TDC",
        "actors": ["admin", "staff", "manajemen", "viewer"],
        "database": {"connected": connected},
    }
    return JSONResponse(
        status_code=200 if connected else 503,
        content=payload,
        headers={"Cache-Control": "no-store"},
    )


_ASSET_VER_CACHE: Dict[str, Any] = {"ver": ""}


def _compute_asset_version() -> str:
    """Hitung versi aset sekali saat startup (hentikan os.walk+os.stat per request)."""
    sha = settings.vercel_git_commit_sha
    if sha:
        return sha[:10]
    import hashlib

    h = hashlib.sha1()
    for base, sub in (
        (pub_dir, "css"),
        (pub_dir, "js"),
        (PUBLIC_TDC_DIR, "assets/css"),
        (PUBLIC_TDC_DIR, "assets/js"),
        (PUBLIC_TDC_DIR, "assets/vendor"),
    ):
        root = os.path.join(base, sub)
        if not os.path.exists(root):
            continue
        for dirpath, _dirs, files in sorted(os.walk(root)):
            for name in sorted(files):
                fpath = os.path.join(dirpath, name)
                try:
                    st = os.stat(fpath)
                    h.update(f"{fpath}:{st.st_mtime_ns}:{st.st_size}".encode("utf-8"))
                except OSError:
                    pass
    return h.hexdigest()[:10] or "v1"


def _asset_version() -> str:
    """Mengembalikan versi aset yang di-cache sekali saat startup."""
    if not _ASSET_VER_CACHE["ver"]:
        _ASSET_VER_CACHE["ver"] = _compute_asset_version()
    return _ASSET_VER_CACHE["ver"]


def _base_path(request: Optional[Request] = None) -> str:
    bp = settings.app_root_path
    if not bp and request is not None:
        bp = str(request.scope.get("root_path") or "").rstrip("/")
    if not bp or bp == "/":
        return ""
    return bp if bp.startswith("/") else f"/{bp}"


ASSET_VERSION = _asset_version()
_INDEX_CACHE: Dict[str, Tuple[int, str, str, str]] = {}


# Cache template HTML per subpath & versi aset untuk injeksi base path dan cache-busting statis
def _render_cached_template(cache_key: str, fpath: str, base_path: str = "") -> str:
    ver = _asset_version()
    bp = (base_path or "").rstrip("/")
    full_key = f"{cache_key}:{bp}"
    cached = _INDEX_CACHE.get(full_key)
    if cached and is_strict_env() and cached[1] == ver and cached[2] == bp:
        return cached[3]
    try:
        mtime_ns = os.stat(fpath).st_mtime_ns
    except OSError:
        mtime_ns = 0
    if cached and cached[0] == mtime_ns and cached[1] == ver and cached[2] == bp:
        return cached[3]
    with open(fpath, "r", encoding="utf-8") as f:
        rendered = f.read().replace("__ASSET_VERSION__", ver)
    # Hindari menimpa referensi JS `window.__BASE_PATH__` maupun literal pembanding `'__BASE_PATH__'`
    rendered = re.sub(r"(?<!\.)(?<!')__BASE_PATH__(?!')", lambda _m: bp, rendered)
    _INDEX_CACHE[full_key] = (mtime_ns, ver, bp, rendered)
    return rendered


def _render_index(base_path: str = "") -> str:
    return _render_cached_template("monitoring_index", os.path.join(BASE_DIR, "views", "index.html"), base_path=base_path)


def _image(*names: str, media: str = "image/png"):
    for p in names:
        full = os.path.join(BASE_DIR, p)
        if os.path.exists(full):
            return FileResponse(full, media_type=media, headers={"Cache-Control": "public, max-age=86400"})
    raise HTTPException(status_code=404, detail="Berkas tidak ditemukan.")


@app.get("/pln_logo.png", include_in_schema=False)
def serve_pln_logo():
    return _image("public/img/pln_logo.png")


@app.get("/favicon.ico", include_in_schema=False)
def serve_favicon():
    return _image("public/img/favicon.png", "public/img/pln_logo.png")


@app.get("/bg_login.jpg", include_in_schema=False)
def serve_bg_login():
    return _image("public/img/bg_login.jpg", media="image/jpeg")


def _read_tdc_view(name: str, base_path: str = "") -> str:
    return _render_cached_template(f"reservasi:{name}", os.path.join(BASE_DIR, "views", "reservasi", name), base_path=base_path)


@app.get("/", include_in_schema=False)
@app.get("/reservasi", include_in_schema=False)
@app.get("/about", include_in_schema=False)
@app.get("/services", include_in_schema=False)
@app.get("/contact", include_in_schema=False)
@app.get("/today", include_in_schema=False)
def serve_tdc_public_portal(request: Request):
    """Halaman utama terpadu: Portal Manajemen TDC (Hallmark UI)."""
    try:
        return HTMLResponse(content=_read_tdc_view("index.html", base_path=_base_path(request)))
    except FileNotFoundError:
        return HTMLResponse("<h1>Portal Manajemen TDC</h1><p>views/reservasi/index.html tidak ditemukan.</p>", status_code=500)


_JINJA_VIEWS_DIR = os.path.join(BASE_DIR, "views")
_JINJA_ENV = None


def _get_jinja_env():
    global _JINJA_ENV
    if _JINJA_ENV is None:
        import jinja2
        _JINJA_ENV = jinja2.Environment(
            loader=jinja2.FileSystemLoader(_JINJA_VIEWS_DIR),
            autoescape=jinja2.select_autoescape(["html", "xml"]),
            auto_reload=not is_strict_env(),
        )
    return _JINJA_ENV


def _has_dashboard_page_access(request: Request) -> bool:
    """Server-side guard untuk /dashboard: wajib terautentikasi & punya kapabilitas dashboard."""
    from services.auth_service import decode_access_token, is_token_jti_revoked
    from services.rbac_middleware import resolve_live_account_and_reservasi

    tok = ""
    auth_hdr = (request.headers.get("authorization") or "").strip()
    if auth_hdr.lower().startswith("bearer "):
        tok = auth_hdr[7:].strip()
    if not tok:
        tok = (request.cookies.get("access_token") or "").strip()
    if not tok:
        return False
    try:
        payload = decode_access_token(tok)
    except Exception:
        return False
    if not payload or not payload.get("pv") or is_token_jti_revoked(payload.get("jti")):
        return False
    try:
        live = resolve_live_account_and_reservasi(payload)
    except Exception:
        return False
    if not live or not live.get("is_active"):
        return False
    live_pv = live.get("pv") or ""
    if live_pv and payload.get("pv") != live_pv:
        return False
    return bool(live.get("can_access_dashboard"))


@app.get("/dashboard", include_in_schema=False)
@app.get("/approvals", include_in_schema=False)
@app.get("/agenda", include_in_schema=False)
@app.get("/ruangan", include_in_schema=False)
@app.get("/slideshow", include_in_schema=False)
@app.get("/pages", include_in_schema=False)
@app.get("/settings", include_in_schema=False)
@app.get("/backup", include_in_schema=False)
def serve_tdc_control_room(request: Request):
    """Dashboard Operasional & Control Room Manajemen TDC (dilindungi guard auth server-side)."""
    bp = _base_path(request)
    if not _has_dashboard_page_access(request):
        return RedirectResponse(url=f"{bp}/?login=1", status_code=302, headers={"Cache-Control": "no-store"})
    try:
        return HTMLResponse(content=_read_tdc_view("dashboard.html", base_path=bp), headers={"Cache-Control": "no-store"})
    except FileNotFoundError:
        return HTMLResponse("<h1>Control Room TDC</h1><p>views/reservasi/dashboard.html tidak ditemukan.</p>", status_code=500)


@app.get("/oauth-popup-result", include_in_schema=False)
def serve_oauth_popup_result(nonce: str = ""):
    """
    Halaman penutup pop-up Google OAuth 2.0 (F-56):
    Wajib memvalidasi nonce sekali pakai di StateBackend agar URL tidak dapat dipalsukan/spoofed.
    """
    import html as _html
    from services.state_backend import get_state_backend

    clean_nonce = (nonce or "").strip()
    verified = get_state_backend().pop_json(f"oauth_popup:{clean_nonce}") if clean_nonce else None
    if not isinstance(verified, dict):
        err_doc = """<!DOCTYPE html>
<html lang="id"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Sesi OAuth Tidak Valid</title>
<style>
  body { margin:0; font-family:system-ui,-apple-system,sans-serif; background:#F8FAFC; color:#0F172A; display:flex; align-items:center; justify-content:center; min-height:100vh; padding:20px; }
  .card { max-width:420px; width:100%; background:#FFFFFF; border:1px solid #CBD5E1; border-radius:8px; padding:24px; text-align:center; }
  .pill { display:inline-block; background:#C81E1E; color:#FFFFFF; font-size:12px; font-weight:700; padding:4px 12px; border-radius:99px; margin-bottom:12px; }
  h1 { font-size:17px; margin:0 0 8px; color:#072440; }
  p { font-size:13px; line-height:1.5; color:#475569; margin:0; }
</style></head>
<body><div class="card"><div class="pill">TIDAK VALID</div><h1>Sesi OAuth Kedaluwarsa</h1>
<p>Tautan hasil otorisasi tidak valid atau sudah digunakan. Silakan ulangi dari Control Room.</p></div></body></html>"""
        return HTMLResponse(content=err_doc, status_code=400)

    status_val = str(verified.get("status") or "error").strip().lower()
    email_val = str(verified.get("email") or "").strip()
    reason_val = str(verified.get("reason") or "").strip()
    is_ok = status_val == "connected"
    title = "Akun Google Terhubung" if is_ok else "Koneksi Google OAuth Gagal"
    badge_bg = "#0D7A52" if is_ok else "#C81E1E"
    body_msg = (
        f"Akun <strong>{_html.escape(email_val or 'Google')}</strong> berhasil terhubung sebagai pengirim email. Jendela ini akan tertutup otomatis."
        if is_ok
        else _html.escape(reason_val or "Otorisasi dibatalkan atau gagal.")
    )
    js_payload = json.dumps(
        {
            "type": "tdc_google_oauth_done",
            "status": "connected" if is_ok else "error",
            "email": email_val,
            "reason": reason_val,
        },
        ensure_ascii=False,
    ).replace("</", "<\\/")
    html_doc = f"""<!DOCTYPE html>
<html lang="id"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{_html.escape(title)}</title>
<style>
  body {{ margin:0; font-family:system-ui,-apple-system,sans-serif; background:#F8FAFC; color:#0F172A; display:flex; align-items:center; justify-content:center; min-height:100vh; padding:20px; }}
  .card {{ max-width:420px; width:100%; background:#FFFFFF; border:1px solid #CBD5E1; border-radius:8px; padding:24px; text-align:center; }}
  .pill {{ display:inline-block; background:{badge_bg}; color:#FFFFFF; font-size:12px; font-weight:700; padding:4px 12px; border-radius:99px; margin-bottom:12px; }}
  h1 {{ font-size:17px; margin:0 0 8px; color:#072440; }}
  p {{ font-size:13px; line-height:1.5; color:#475569; margin:0 0 18px; }}
  button {{ background:#005A9C; color:#FFFFFF; border:none; border-radius:6px; padding:9px 16px; font-size:13px; font-weight:600; cursor:pointer; }}
</style></head>
<body>
  <div class="card">
    <div class="pill">{'BERHASIL' if is_ok else 'PERHATIAN'}</div>
    <h1>{_html.escape(title)}</h1>
    <p>{body_msg}</p>
    <button type="button" id="btnClose">Tutup Jendela</button>
  </div>
  <script>
    (function () {{
      var payload = {js_payload};
      payload.ts = Date.now();
      try {{ localStorage.setItem('tdc_google_oauth_event', JSON.stringify(payload)); }} catch (e) {{}}
      try {{
        if (window.opener && !window.opener.closed) {{
          window.opener.postMessage(payload, window.location.origin);
        }}
      }} catch (e) {{}}
      document.getElementById('btnClose').addEventListener('click', function () {{ window.close(); }});
      setTimeout(function () {{ try {{ window.close(); }} catch (e) {{}} }}, 450);
    }})();
  </script>
</body></html>"""
    return HTMLResponse(content=html_doc)


@app.get("/monitoring", include_in_schema=False)
@app.get("/monitoring/index.html", include_in_schema=False)
@app.get("/index.html", include_in_schema=False)
def serve_frontend(request: Request):
    """Website Monitoring Sertifikat & Pelatihan (UI Asli Utuh) — aset modular di /public."""
    try:
        return HTMLResponse(content=_render_index(base_path=_base_path(request)))
    except FileNotFoundError:
        return HTMLResponse("<h1>PLN NPS TDC Monitoring System</h1><p>views/index.html tidak ditemukan.</p>", status_code=500)


# ==============================================================================
# PORTAL PUBLIK VERIFIKASI QR CODE SERTIFIKAT PELATIHAN EKSTERNAL (TANPA LOGIN)
# ==============================================================================


def _check_verify_rate_limit(request: Request, limit: int = 90, window_sec: int = 60) -> None:
    from services.audit_service import _client_ip as _safe_client_ip
    from services.state_backend import get_state_backend
    client_host = _safe_client_ip(request) or (request.client.host if request.client else "unknown") or "unknown"
    if client_host == "testclient":
        return
    allowed, _, _ = get_state_backend().check_and_increment_rate_limit(
        f"rl:pub_verify:{client_host}", limit=limit, window_seconds=window_sec
    )
    if not allowed:
        raise HTTPException(status_code=429, detail="Terlalu banyak permintaan verifikasi. Coba lagi sebentar.")


@app.get("/verify/cert/{token}", response_class=HTMLResponse, include_in_schema=False)
@app.get("/sertifikat/verifikasi/{token}", response_class=HTMLResponse, include_in_schema=False)
def serve_verify_certificate_page(token: str, request: Request, db: Session = Depends(get_db)):
    """Halaman publik verifikasi keaslian sertifikat resmi PT PLN Nusantara Power Services."""
    from services import sertifikat_eksternal_service as svc

    _check_verify_rate_limit(request)
    data = svc.get_certificate_verification_data(db, token)
    tpl = _get_jinja_env().get_template("verify_certificate.html")

    bp = _base_path(request)
    if data:
        html = tpl.render(
            is_valid=True,
            is_revoked=bool(data.get("is_revoked")),
            cert=data,
            base_path=bp,
            page_title=f"Verifikasi Sertifikat - {data.get('nama_peserta', '')}",
        )
    else:
        html = tpl.render(
            is_valid=False,
            is_revoked=False,
            cert={},
            base_path=bp,
            page_title="Sertifikat Tidak Ditemukan",
        )
    return HTMLResponse(content=html)


@app.get("/verify/cert/{token}/download", include_in_schema=False)
def serve_verify_certificate_download(token: str, request: Request, db: Session = Depends(get_db)):
    """Unduh PDF resmi dari hasil pindai QR Code tanpa perlu autentikasi login."""
    import urllib.parse
    from services import sertifikat_eksternal_service as svc

    _check_verify_rate_limit(request)
    res = svc.get_certificate_pdf_by_token(db, token)
    if not res:
        raise HTTPException(status_code=404, detail="Berkas PDF sertifikat tidak ditemukan.")
    pdf_bytes, filename = res
    quoted_fn = urllib.parse.quote(filename)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{quoted_fn}"; filename*=UTF-8\'\'{quoted_fn}',
            "Cache-Control": "no-cache, no-store, must-revalidate",
        }
    )


@app.get("/verify/cert/{token}/pdf", include_in_schema=False)
def serve_verify_certificate_inline_pdf(token: str, request: Request, db: Session = Depends(get_db)):
    """Tampilkan PDF secara inline di tab browser dari hasil pindai QR Code."""
    import urllib.parse
    from services import sertifikat_eksternal_service as svc

    _check_verify_rate_limit(request)
    res = svc.get_certificate_pdf_by_token(db, token)
    if not res:
        raise HTTPException(status_code=404, detail="Berkas PDF sertifikat tidak ditemukan.")
    pdf_bytes, filename = res
    quoted_fn = urllib.parse.quote(filename)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'inline; filename="{quoted_fn}"',
            "Cache-Control": "no-cache, no-store, must-revalidate",
        }
    )


@app.get("/verify/cert/{token}/preview.png", include_in_schema=False)
def serve_verify_certificate_preview_png(token: str, request: Request, db: Session = Depends(get_db)):
    """Render pratinjau halaman sertifikat dalam format PNG tajam (DPI 150) untuk browser mobile/desktop."""
    from services import sertifikat_eksternal_service as svc

    _check_verify_rate_limit(request)
    png_bytes = svc.render_certificate_preview_image_by_token(db, token)
    if not png_bytes:
        raise HTTPException(status_code=404, detail="Pratinjau gambar sertifikat tidak ditemukan.")
    return Response(
        content=png_bytes,
        media_type="image/png",
        headers={
            "Cache-Control": "no-cache, no-store, must-revalidate",
        }
    )


# End of route & middleware setup — /api/v1/* dan APP_ROOT_PATH ditangani _SubpathRootMiddleware.

