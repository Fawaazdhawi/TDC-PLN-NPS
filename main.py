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
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, HTMLResponse

from config.database import test_db_connection
from controllers.auth_controller import router as auth_router
from controllers.sertifikasi_controller import router as sertifikasi_router
from controllers.email_controller import router as email_router
from controllers.master_controller import router as master_router
from controllers.bulk_import_controller import router as bulk_import_router
from controllers.db_viewer_controller import router as db_viewer_router
from controllers.user_controller import router as user_router
from services.rbac_middleware import require_any_authenticated

app = FastAPI(
    title="Sistem Monitoring Pelatihan & Sertifikasi — PT PLN Nusantara Power Services (Divisi TDC)",
    version="2.0.0-MVC",
    description="Backend MVC (View -> Controller -> Model) untuk 4 Role Aktor: Admin TDC, Staff TDC, Manajemen, & Viewer."
)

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
    return {
        "status": "ok",
        "service": "PLN NPS Divisi TDC Monitoring System (MVC)",
        "actors": ["admin", "staff", "manajemen", "viewer"],
        "database": db_status
    }


@app.get("/pln_logo.png")
@app.get("/public/pln_logo.png")
@app.get("/favicon.ico")
def serve_pln_logo():
    for p in ["pln_logo.png", "public/pln_logo.png"]:
        full = os.path.join(BASE_DIR, p)
        if os.path.exists(full):
            return FileResponse(full, media_type="image/png")
    return HTMLResponse("", status_code=404)


@app.get("/bg_login.jpg")
@app.get("/public/bg_login.jpg")
def serve_bg_login():
    for p in ["bg_login.jpg", "public/bg_login.jpg", "BG login page.jpg"]:
        full = os.path.join(BASE_DIR, p)
        if os.path.exists(full):
            return FileResponse(full, media_type="image/jpeg")
    return HTMLResponse("", status_code=404)


@app.get("/")
def serve_frontend():
    # Menyajikan halaman utama
    for fname in ["index.html", "views/index.html", "Web_PLN NPS.html"]:
        fpath = os.path.join(BASE_DIR, fname)
        if os.path.exists(fpath):
            with open(fpath, "r", encoding="utf-8") as f:
                return HTMLResponse(content=f.read())
    return HTMLResponse("<h1>PLN NPS TDC Monitoring System</h1>")


