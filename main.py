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

import os
from typing import Any, Dict
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, HTMLResponse, Response
from sqlalchemy.orm import Session

from config.database import get_db, test_db_connection
from controllers.auth_controller import router as auth_router
from controllers.sertifikasi_controller import router as sertifikasi_router
from controllers.email_controller import router as email_router
from controllers.master_controller import router as master_router
from controllers.bulk_import_controller import router as bulk_import_router
from controllers.db_viewer_controller import router as db_viewer_router
from controllers.user_controller import router as user_router
from controllers.audit_controller import router as audit_router
from controllers.admin_controller import router as admin_router
from controllers.sertifikat_eksternal_controller import router as sertifikat_eksternal_router
from services.rbac_middleware import require_any_authenticated

app = FastAPI(
    title="Sistem Monitoring Pelatihan & Sertifikasi — PT PLN Nusantara Power Services (Divisi TDC)",
    version="2.0.0-MVC",
    description="Backend MVC (View -> Controller -> Model) untuk 4 Role Aktor: Admin TDC, Staff TDC, Manajemen, & Viewer."
)

app.add_middleware(GZipMiddleware, minimum_size=1024)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,  # Autentikasi memakai header Bearer, bukan cookie
    allow_methods=["*"],
    allow_headers=["*"],
)

# ==============================================================================
# REGISTRASI ROUTER CONTROLLER MVC (DAFA & THEO)
# ==============================================================================
app.include_router(auth_router)
app.include_router(sertifikasi_router)
app.include_router(email_router)
app.include_router(master_router)
app.include_router(bulk_import_router)
app.include_router(db_viewer_router)
app.include_router(user_router)
app.include_router(audit_router)
app.include_router(admin_router)
app.include_router(sertifikat_eksternal_router)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# Mount folder statis & storage PDF
pub_dir = os.path.join(BASE_DIR, "public")
if os.path.exists(pub_dir):
    app.mount("/public", StaticFiles(directory=pub_dir), name="public")
storage_dir = os.path.join(BASE_DIR, "storage")


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "same-origin")
    response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    if request.url.path.startswith("/verify/cert/") or request.url.path.startswith("/sertifikat/verifikasi/"):
        response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
        response.headers["Pragma"] = "no-cache"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; frame-ancestors 'self'"
        )
    elif request.url.path.startswith("/api/"):
        # Data API bersifat pribadi: jangan pernah di-cache oleh CDN/browser bersama
        response.headers.setdefault("Cache-Control", "no-store")
    elif request.url.path.startswith("/public/js/"):
        # Modul ES di-import tanpa query versi → selalu revalidasi (ETag) agar tidak campur versi setelah deploy
        response.headers["Cache-Control"] = "public, max-age=0, must-revalidate"
    elif request.url.path.startswith("/public/"):
        response.headers["Cache-Control"] = "public, max-age=86400"
    elif request.url.path in ("/", "/index.html"):
        response.headers["Cache-Control"] = "no-cache"
    return response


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
        "service": "PLN NPS Divisi TDC Monitoring System (MVC)",
        "actors": ["admin", "staff", "manajemen", "viewer"],
        "database": db_status
    }


def _asset_version() -> str:
    """Versi aset untuk cache-busting: commit Vercel bila ada, jika tidak hash isi CSS/JS."""
    sha = os.getenv("VERCEL_GIT_COMMIT_SHA", "")
    if sha:
        return sha[:10]
    import hashlib
    h = hashlib.sha1()
    for sub in ("css", "js"):
        root = os.path.join(pub_dir, sub)
        for dirpath, _dirs, files in sorted(os.walk(root)):
            for name in sorted(files):
                try:
                    with open(os.path.join(dirpath, name), "rb") as fh:
                        h.update(fh.read())
                except OSError:
                    pass
    return h.hexdigest()[:10]


ASSET_VERSION = _asset_version()
_INDEX_CACHE: Dict[str, str] = {}


def _render_index() -> str:
    is_prod = os.getenv("VERCEL_ENV", "").lower() == "production" or os.getenv("APP_ENV", "").lower() == "production"
    if is_prod and "html" in _INDEX_CACHE:
        return _INDEX_CACHE["html"]
    with open(os.path.join(BASE_DIR, "views", "index.html"), "r", encoding="utf-8") as f:
        rendered = f.read().replace("__ASSET_VERSION__", _asset_version())
    if is_prod:
        _INDEX_CACHE["html"] = rendered
    return rendered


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


@app.get("/", include_in_schema=False)
@app.get("/index.html", include_in_schema=False)
def serve_frontend():
    """Satu-satunya halaman aplikasi (views/index.html) — aset modular di /public dengan versi cache-busting."""
    try:
        return HTMLResponse(content=_render_index())
    except FileNotFoundError:
        return HTMLResponse("<h1>PLN NPS TDC Monitoring System</h1><p>views/index.html tidak ditemukan.</p>", status_code=500)


# ==============================================================================
# PORTAL PUBLIK VERIFIKASI QR CODE SERTIFIKAT PELATIHAN EKSTERNAL (TANPA LOGIN)
# ==============================================================================
_VERIFY_RATE_BUCKET: dict = {}


def _check_verify_rate_limit(request: Request, limit: int = 90, window_sec: int = 60) -> None:
    import time
    client_host = (request.client.host if request.client else "unknown") or "unknown"
    if client_host == "testclient":
        return
    now = time.time()
    hits = [ts for ts in _VERIFY_RATE_BUCKET.get(client_host, []) if now - ts < window_sec]
    if len(hits) >= limit:
        raise HTTPException(status_code=429, detail="Terlalu banyak permintaan verifikasi. Coba lagi sebentar.")
    hits.append(now)
    if len(_VERIFY_RATE_BUCKET) > 2048:
        _VERIFY_RATE_BUCKET.clear()
    _VERIFY_RATE_BUCKET[client_host] = hits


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

