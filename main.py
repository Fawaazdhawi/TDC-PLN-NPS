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
from fastapi import FastAPI, Request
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

app = FastAPI(
    title="Sistem Monitoring Pelatihan & Sertifikasi — PT PLN Nusantara Power Services (Divisi TDC)",
    version="2.0.0-MVC",
    description="Backend MVC (View -> Controller -> Model) untuk 4 Role Aktor: Admin TDC, Staff TDC, Manajemen, & Viewer."
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.middleware("http")
async def vercel_path_rewrite_middleware(request: Request, call_next):
    # Prioritaskan query param __path dari vercel.json rewrite
    orig_path = request.query_params.get("__path")
    if orig_path:
        request.scope["path"] = orig_path
    else:
        matched_path = request.headers.get("x-matched-path") or request.headers.get("x-forwarded-uri")
        if matched_path and matched_path != "/":
            request.scope["path"] = matched_path.split("?")[0]
    return await call_next(request)



# ==============================================================================
# REGISTRASI ROUTER CONTROLLER MVC (DAFA & THEO)
# ==============================================================================
app.include_router(auth_router)
app.include_router(sertifikasi_router)
app.include_router(email_router)
app.include_router(master_router)
app.include_router(bulk_import_router)
app.include_router(db_viewer_router)

@app.api_route("/debug-headers", methods=["GET", "POST"])
def debug_headers(request: Request):
    return {
        "headers": dict(request.headers),
        "scope_path": request.scope.get("path"),
        "raw_path": request.scope.get("raw_path", b"").decode("latin1", errors="ignore")
    }

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# Mount folder statis & storage PDF
pub_dir = os.path.join(BASE_DIR, "public")
if os.path.exists(pub_dir):
    app.mount("/public", StaticFiles(directory=pub_dir), name="public")
storage_dir = os.path.join(BASE_DIR, "storage")
if os.path.exists(storage_dir):
    app.mount("/storage", StaticFiles(directory=storage_dir), name="storage")


@app.get("/api/health")
def health_check():
    db_status = test_db_connection()
    return {
        "status": "ok",
        "service": "PLN NPS Divisi TDC Monitoring System (MVC)",
        "actors": ["admin", "staff", "manajemen", "viewer"],
        "database": db_status
    }


@app.get("/bg_login.jpg")
def serve_bg_login():
    for p in ["bg_login.jpg", "public/bg_login.jpg", "BG login page.jpg"]:
        full = os.path.join(BASE_DIR, p)
        if os.path.exists(full):
            return FileResponse(full)
    return FileResponse(os.path.join(BASE_DIR, "public", "pln_logo.png"))


@app.get("/")
def serve_frontend():
    # Menyajikan halaman utama
    for fname in ["index.html", "views/index.html", "Web_PLN NPS.html"]:
        fpath = os.path.join(BASE_DIR, fname)
        if os.path.exists(fpath):
            with open(fpath, "r", encoding="utf-8") as f:
                return HTMLResponse(content=f.read())
    return HTMLResponse("<h1>PLN NPS TDC Monitoring System</h1>")


