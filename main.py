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
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse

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

# ==============================================================================
# REGISTRASI ROUTER CONTROLLER MVC (DAFA & THEO)
# ==============================================================================
app.include_router(auth_router)
app.include_router(sertifikasi_router)
app.include_router(email_router)
app.include_router(master_router)
app.include_router(bulk_import_router)
app.include_router(db_viewer_router)

# Mount folder statis & storage PDF
if os.path.exists("public"):
    app.mount("/public", StaticFiles(directory="public"), name="public")
if os.path.exists("storage"):
    app.mount("/storage", StaticFiles(directory="storage"), name="storage")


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
    if os.path.exists("bg_login.jpg"):
        return FileResponse("bg_login.jpg")
    elif os.path.exists("public/bg_login.jpg"):
        return FileResponse("public/bg_login.jpg")
    return FileResponse("BG login page.jpg")


@app.get("/")
def serve_frontend():
    # Menyajikan halaman utama (views/index.html jika sudah di-refactor Fawwaz, atau fallback ke Web_PLN NPS.html)
    if os.path.exists("views/index.html"):
        return FileResponse("views/index.html")
    return FileResponse("Web_PLN NPS.html")

