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
import os
from typing import Any, Dict, Tuple
from fastapi import Depends, FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, HTMLResponse, Response
from sqlalchemy.orm import Session

from config.database import get_db, test_db_connection
from config.paths import PUBLIC_TDC_DIR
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
from controllers.reservasi.dashboard_controller import router as tdc_dashboard_router
from controllers.reservasi.slideshow_controller import router as tdc_slideshow_router
from controllers.reservasi.setting_controller import router as tdc_setting_router
from controllers.reservasi.tdc_user_controller import router as tdc_user_router
from controllers.reservasi.backup_controller import router as tdc_backup_router
from controllers.ai_copilot_controller import router as ai_copilot_router
from services.rbac_middleware import require_any_authenticated
from services.reservasi.realtime import realtime_manager

app = FastAPI(
    title="Portal Terpadu Divisi TDC — PT PLN Nusantara Power Services",
    version="3.0.0-TERPADU",
    description="Gateway Terpadu Manajemen TDC (Reservasi Ruangan) & Sistem Monitoring Sertifikat/Pelatihan dengan SSO & Dual-Role RBAC."
)

def _allowed_cors_origins() -> list[str]:
    env_origins = [o.strip().rstrip("/") for o in (os.getenv("ALLOWED_ORIGINS") or "").split(",") if o.strip()]
    if env_origins:
        return env_origins
    origins: list[str] = []
    for key in ("PUBLIC_BASE_URL", "APP_BASE_URL"):
        val = (os.getenv(key) or "").strip().rstrip("/")
        if val.startswith(("http://", "https://")):
            origins.append(val)
    vercel_url = (os.getenv("VERCEL_URL") or "").strip()
    if vercel_url:
        origins.append(f"https://{vercel_url}")
    is_prod = os.getenv("VERCEL_ENV", "").lower() == "production" or os.getenv("APP_ENV", "").lower() == "production"
    if not is_prod:
        origins.extend([
            "http://127.0.0.1:8602",
            "http://localhost:8602",
            "http://127.0.0.1:8000",
            "http://localhost:8000",
            "http://testserver",
        ])
    return list(dict.fromkeys(origins))


app.add_middleware(GZipMiddleware, minimum_size=1024)
app.add_middleware(
    CORSMiddleware,
    allow_origins=_allowed_cors_origins(),
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-CSRF-Token", "X-AI-Provider", "X-AI-API-Key", "X-AI-Model", "X-AI-Base-URL"],
)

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
app.include_router(tdc_dashboard_router)
app.include_router(tdc_slideshow_router)
app.include_router(tdc_setting_router)
app.include_router(tdc_user_router)
app.include_router(tdc_backup_router)
app.include_router(ai_copilot_router)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))


@app.get("/images/carousels/{filename}", include_in_schema=False)
def serve_carousel_image(filename: str, db: Session = Depends(get_db)):
    """Sajikan gambar carousel dari disk, dengan fallback ke `reservasi.slideshow_media` BYTEA (Vercel-safe)."""
    safe_name = os.path.basename(filename or "")
    for sub in (("images", "carousels"), ("assets", "images", "carousels")):
        candidate = os.path.join(PUBLIC_TDC_DIR, *sub, safe_name)
        if os.path.isfile(candidate):
            return FileResponse(candidate, headers={"Cache-Control": "public, max-age=604800, stale-while-revalidate=86400"})
    try:
        from models.tdc_reservasi import SlideshowMedia
        media = db.query(SlideshowMedia).filter(SlideshowMedia.filename == safe_name).first()
        if media and media.isi:
            return Response(
                content=bytes(media.isi),
                media_type=media.mime_type or "image/jpeg",
                headers={"Cache-Control": "public, max-age=604800, stale-while-revalidate=86400"},
            )
    except Exception:
        pass
    raise HTTPException(status_code=404, detail="Gambar slideshow tidak ditemukan.")


# Mount folder statis Monitoring & Manajemen TDC
pub_dir = os.path.join(BASE_DIR, "public")
if os.path.exists(pub_dir):
    app.mount("/public", StaticFiles(directory=pub_dir), name="public")
for _tdc_sub in ("assets", "images", "img", "css", "exports"):
    _tdc_path = os.path.join(PUBLIC_TDC_DIR, _tdc_sub)
    if os.path.exists(_tdc_path):
        app.mount(f"/{_tdc_sub}", StaticFiles(directory=_tdc_path), name=f"tdc_{_tdc_sub}")
storage_dir = os.path.join(BASE_DIR, "storage")


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "same-origin")
    response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    response.headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")
    response.headers.setdefault("Cross-Origin-Resource-Policy", "same-origin")
    response.headers.setdefault("X-Permitted-Cross-Domain-Policies", "none")
    if request.url.scheme == "https" or request.headers.get("x-forwarded-proto", "").lower() == "https":
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")

    path = request.url.path
    if path.startswith("/verify/cert/") or path.startswith("/sertifikat/verifikasi/"):
        response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
        response.headers["Pragma"] = "no-cache"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' data: blob:; font-src 'self' https://fonts.gstatic.com data:; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; script-src 'self' 'unsafe-inline'; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'self'"
        )
    elif path.startswith("/api/"):
        # Data API bersifat pribadi: jangan pernah di-cache oleh CDN/browser bersama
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
        elif "/images/" in path or "/fonts/" in path or "/webfonts/" in path:
            response.headers["Cache-Control"] = "public, max-age=604800, stale-while-revalidate=86400"
        else:
            response.headers["Cache-Control"] = "public, max-age=0, must-revalidate"
    elif path.startswith("/images/"):
        response.headers.setdefault("Cache-Control", "public, max-age=604800, stale-while-revalidate=86400")
    elif path.startswith("/public/"):
        response.headers["Cache-Control"] = "public, max-age=86400"
    elif path in ("/", "/index.html", "/monitoring", "/monitoring/index.html", "/reservasi", "/dashboard"):
        response.headers["Cache-Control"] = "no-cache"

    if "Content-Security-Policy" not in response.headers and not path.startswith(("/api/", "/public/", "/assets/", "/images/", "/storage/")):
        if path in ("/monitoring", "/monitoring/", "/monitoring/index.html", "/index.html"):
            response.headers["Content-Security-Policy"] = (
                "default-src 'self'; "
                "img-src 'self' data: blob:; "
                "font-src 'self' https://fonts.gstatic.com https://cdnjs.cloudflare.com data:; "
                "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com https://cdnjs.cloudflare.com; "
                "script-src 'self' 'unsafe-inline' https://cdnjs.cloudflare.com; "
                "worker-src 'self' blob: https://cdnjs.cloudflare.com; "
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
                "font-src 'self' https://fonts.gstatic.com https://cdnjs.cloudflare.com data:; "
                "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com https://cdnjs.cloudflare.com; "
                "script-src 'self' 'unsafe-inline' 'unsafe-eval' https://cdnjs.cloudflare.com; "
                "worker-src 'self' blob: https://cdnjs.cloudflare.com; "
                "connect-src 'self' ws: wss:; "
                "frame-src 'self' blob: https://maps.google.com https://www.google.com; "
                "object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'self'"
            )
    return response


@app.exception_handler(Exception)
async def global_unhandled_exception_handler(request: Request, exc: Exception):
    import logging
    import uuid
    from fastapi.responses import JSONResponse
    err_id = uuid.uuid4().hex[:10]
    logging.getLogger("tdc.app").exception("Unhandled error [%s] on %s %s", err_id, request.method, request.url.path)
    is_prod = os.getenv("VERCEL_ENV", "").lower() == "production" or os.getenv("APP_ENV", "").lower() == "production"
    msg = (
        f"Terjadi kesalahan internal server (ref: {err_id})."
        if is_prod
        else f"Terjadi kesalahan internal server ({type(exc).__name__}, ref: {err_id})."
    )
    return JSONResponse(status_code=500, content={"detail": msg, "error_id": err_id})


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


@app.on_event("startup")
async def _bind_realtime_loop():
    try:
        realtime_manager.set_loop(asyncio.get_running_loop())
    except Exception:
        pass


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    from services.auth_service import decode_access_token, is_token_jti_revoked
    from services.audit_service import _client_ip as _safe_client_ip
    raw_token = websocket.cookies.get("access_token") or websocket.query_params.get("token")
    tier = "public"
    if raw_token:
        payload = decode_access_token(raw_token)
        if payload and not is_token_jti_revoked(payload.get("jti")):
            role = str(payload.get("role") or "").strip().lower()
            if role in ("admin", "staff", "manajemen"):
                tier = "privileged"
            elif role:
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


@app.get("/api/health")
def health_check():
    db_status = test_db_connection()
    try:
        from sqlalchemy import text as _t
        from config.database import engine as _eng
        with _eng.connect() as _c:
            db_status["schema_version"] = _c.execute(_t("SELECT version_num FROM alembic_version")).scalar()
    except Exception:
        db_status["schema_version"] = None
    return {
        "status": "ok",
        "service": "Portal Terpadu PLN NPS Divisi TDC (Manajemen TDC + Monitoring Sertifikat)",
        "actors": ["admin", "staff", "manajemen", "viewer"],
        "modules": ["manajemen_tdc", "monitoring_sertifikat", "sso_dual_rbac"],
        "database": db_status
    }


_ASSET_VER_CACHE: Dict[str, Any] = {"sig": None, "ver": ""}


def _asset_version() -> str:
    """Versi aset untuk cache-busting: commit Vercel bila ada, atau cache SHA1 berbasis mtime_ns+size."""
    sha = os.getenv("VERCEL_GIT_COMMIT_SHA", "")
    if sha:
        return sha[:10]
    import hashlib

    files_meta = []
    for base, sub in (
        (pub_dir, "css"),
        (pub_dir, "js"),
        (PUBLIC_TDC_DIR, "assets/css"),
        (PUBLIC_TDC_DIR, "assets/js"),
    ):
        root = os.path.join(base, sub)
        for dirpath, _dirs, files in sorted(os.walk(root)):
            for name in sorted(files):
                fpath = os.path.join(dirpath, name)
                try:
                    st = os.stat(fpath)
                    files_meta.append((fpath, st.st_mtime_ns, st.st_size))
                except OSError:
                    pass
    sig = tuple(files_meta)
    if _ASSET_VER_CACHE["sig"] == sig and _ASSET_VER_CACHE["ver"]:
        return _ASSET_VER_CACHE["ver"]
    h = hashlib.sha1()
    for fpath, _, _ in files_meta:
        try:
            with open(fpath, "rb") as fh:
                h.update(fh.read())
        except OSError:
            pass
    ver = h.hexdigest()[:10]
    _ASSET_VER_CACHE["sig"] = sig
    _ASSET_VER_CACHE["ver"] = ver
    return ver


ASSET_VERSION = _asset_version()
_INDEX_CACHE: Dict[str, Tuple[int, str, str]] = {}


def _render_cached_template(cache_key: str, fpath: str) -> str:
    ver = _asset_version()
    try:
        mtime_ns = os.stat(fpath).st_mtime_ns
    except OSError:
        mtime_ns = 0
    cached = _INDEX_CACHE.get(cache_key)
    if cached and cached[0] == mtime_ns and cached[1] == ver:
        return cached[2]
    with open(fpath, "r", encoding="utf-8") as f:
        rendered = f.read().replace("__ASSET_VERSION__", ver)
    _INDEX_CACHE[cache_key] = (mtime_ns, ver, rendered)
    return rendered


def _render_index() -> str:
    return _render_cached_template("monitoring_index", os.path.join(BASE_DIR, "views", "index.html"))


def _image(*names: str, media: str = "image/png"):
    for p in names:
        full = os.path.join(BASE_DIR, p)
        if os.path.exists(full):
            return FileResponse(full, media_type=media, headers={"Cache-Control": "public, max-age=86400"})
    raise HTTPException(status_code=404, detail="Berkas tidak ditemukan.")


@app.get("/pln_logo.png", include_in_schema=False)
def serve_pln_logo():
    return _image("public/img/pln_logo.png", "public/pln_logo.png", "pln_logo.png")


@app.get("/favicon.ico", include_in_schema=False)
def serve_favicon():
    return _image("public/img/favicon.png", "public/img/pln_logo.png")


@app.get("/bg_login.jpg", include_in_schema=False)
def serve_bg_login():
    return _image("public/img/bg_login.jpg", "public/bg_login.jpg", media="image/jpeg")


def _read_tdc_view(name: str) -> str:
    return _render_cached_template(f"reservasi:{name}", os.path.join(BASE_DIR, "views", "reservasi", name))


@app.get("/", include_in_schema=False)
@app.get("/reservasi", include_in_schema=False)
@app.get("/about", include_in_schema=False)
@app.get("/services", include_in_schema=False)
@app.get("/contact", include_in_schema=False)
@app.get("/today", include_in_schema=False)
def serve_tdc_public_portal():
    """Halaman utama terpadu: Portal Manajemen TDC (Hallmark UI)."""
    try:
        return HTMLResponse(content=_read_tdc_view("index.html"))
    except FileNotFoundError:
        return HTMLResponse("<h1>Portal Manajemen TDC</h1><p>views/reservasi/index.html tidak ditemukan.</p>", status_code=500)


@app.get("/dashboard", include_in_schema=False)
@app.get("/approvals", include_in_schema=False)
@app.get("/agenda", include_in_schema=False)
@app.get("/ruangan", include_in_schema=False)
@app.get("/slideshow", include_in_schema=False)
@app.get("/pages", include_in_schema=False)
@app.get("/settings", include_in_schema=False)
@app.get("/backup", include_in_schema=False)
def serve_tdc_control_room():
    """Dashboard Operasional & Control Room Manajemen TDC."""
    try:
        return HTMLResponse(content=_read_tdc_view("dashboard.html"))
    except FileNotFoundError:
        return HTMLResponse("<h1>Control Room TDC</h1><p>views/reservasi/dashboard.html tidak ditemukan.</p>", status_code=500)


@app.get("/monitoring", include_in_schema=False)
@app.get("/monitoring/index.html", include_in_schema=False)
@app.get("/index.html", include_in_schema=False)
def serve_frontend():
    """Website Monitoring Sertifikat & Pelatihan (UI Asli Utuh) — aset modular di /public."""
    try:
        return HTMLResponse(content=_render_index())
    except FileNotFoundError:
        return HTMLResponse("<h1>PLN NPS TDC Monitoring System</h1><p>views/index.html tidak ditemukan.</p>", status_code=500)


# ==============================================================================
# PORTAL PUBLIK VERIFIKASI QR CODE SERTIFIKAT PELATIHAN EKSTERNAL (TANPA LOGIN)
# ==============================================================================
_VERIFY_RATE_BUCKET: dict = {}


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
    import jinja2
    from services import sertifikat_eksternal_service as svc

    _check_verify_rate_limit(request)
    data = svc.get_certificate_verification_data(db, token)
    tpl_path = os.path.join(BASE_DIR, "views", "verify_certificate.html")
    jinja_env = jinja2.Environment(autoescape=jinja2.select_autoescape(["html", "xml"]))
    with open(tpl_path, "r", encoding="utf-8") as f:
        tpl = jinja_env.from_string(f.read())

    if data:
        html = tpl.render(
            is_valid=True,
            is_revoked=bool(data.get("is_revoked")),
            cert=data,
            page_title=f"Verifikasi Sertifikat - {data.get('nama_peserta', '')}",
        )
    else:
        html = tpl.render(
            is_valid=False,
            is_revoked=False,
            cert={},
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

