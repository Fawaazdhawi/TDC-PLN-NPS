"""
Entrypoint Utama Backend MVC (Python FastAPI)
Sistem Informasi Monitoring Pelatihan & Sertifikasi Pegawai — PT PLN Nusantara Power Services (Divisi TDC)

Pembagian Router Controller (Agar Tidak Conflict di Git):
1. Dafa (dev-dafa):
   - controllers/auth_controller.py          -> /api/auth/*
   - controllers/sertifikasi_controller.py   -> /api/sertifikasi/*, /api/pelatihan/*, /api/dashboard/summary
   - controllers/email_controller.py         -> /api/notifications/email/*
   - services/file_ingest_service.py         -> Auto-rename PDF & Hook Auto-Slicer
2. Theo (dev-theo):
   - config/database.py & models/*           -> Koneksi MySQL 8.0 & 8 Model Tabel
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

from controllers.auth_controller import router as auth_router
from controllers.sertifikasi_controller import router as sertifikasi_router
from controllers.email_controller import router as email_router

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
# REGISTRASI ROUTER CONTROLLER MVC
# ==============================================================================
app.include_router(auth_router)
app.include_router(sertifikasi_router)
app.include_router(email_router)

# Mount folder statis & storage PDF
if os.path.exists("public"):
    app.mount("/public", StaticFiles(directory="public"), name="public")
if os.path.exists("storage"):
    app.mount("/storage", StaticFiles(directory="storage"), name="storage")


@app.get("/api/health")
def health_check():
    return {
        "status": "ok",
        "service": "PLN NPS Divisi TDC Monitoring System (MVC)",
        "actors": ["admin", "staff", "manajemen", "viewer"]
    }


@app.get("/")
def serve_frontend():
    # Menyajikan halaman utama (views/index.html jika sudah di-refactor Fawwaz, atau fallback ke Web_PLN NPS.html)
    if os.path.exists("views/index.html"):
        return FileResponse("views/index.html")
    return FileResponse("Web_PLN NPS.html")
