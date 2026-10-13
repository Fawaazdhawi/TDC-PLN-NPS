"""
Entrypoint Utama Backend MVC (Python FastAPI)
Sistem Informasi Monitoring Pelatihan & Sertifikasi Pegawai — PT PLN Nusantara Power Services (Divisi TDC)

Pembagian Router Controller (Agar Tidak Conflict di Git):
1. Dafa (dev-dafa):
   - controllers/auth_controller.py          -> /api/auth/*
   - controllers/sertifikasi_controller.py   -> /api/sertifikasi/* & /api/pelatihan/*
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

# Mount folder statis & storage PDF
if os.path.exists("public"):
    app.mount("/public", StaticFiles(directory="public"), name="public")
if os.path.exists("storage"):
    app.mount("/storage", StaticFiles(directory="storage"), name="storage")

# Include Router Bagian Theo (Master Data & Bulk Ingestion)
from controllers.master_controller import router as master_router
from controllers.bulk_import_controller import router as bulk_import_router
from config.database import get_db, test_db_connection
from models import Sertifikasi
from sqlalchemy.orm import Session
from sqlalchemy import func
from fastapi import Depends, Query

app.include_router(master_router)
app.include_router(bulk_import_router)


@app.get("/api/health")
def health_check():
    db_status = test_db_connection()
    return {
        "status": "ok",
        "service": "PLN NPS Divisi TDC Monitoring System (MVC)",
        "actors": ["admin", "staff", "manajemen", "viewer"],
        "database": db_status
    }


@app.get("/api/dashboard/summary")
def get_dashboard_summary(
    tahun: int = Query(default=2026, description="Tahun evaluasi rekap"),
    db: Session = Depends(get_db)
):
    """
    Format JSON Statistik Dashboard Manajemen (Kontrak Integrasi Theo/Dafa -> Fawwaz)
    Mengembalikan: { tahun, total_sertifikasi, status_counts, status_percentages, warna_standar }
    """
    counts_query = (
        db.query(Sertifikasi.status_masa_berlaku, func.count(Sertifikasi.id_sertifikasi))
        .filter(Sertifikasi.tahun_sertifikasi == tahun)
        .group_by(Sertifikasi.status_masa_berlaku)
        .all()
    )

    status_counts = {"AKTIF": 0, "WARNING": 0, "EXPIRED": 0}
    for st, count in counts_query:
        if st in status_counts:
            status_counts[st] = count

    total = sum(status_counts.values())

    return {
        "tahun": tahun,
        "total_sertifikasi": total,
        "status_counts": status_counts,
        "status_percentages": {
            "AKTIF": round((status_counts["AKTIF"] / total * 100), 1) if total > 0 else 0.0,
            "WARNING": round((status_counts["WARNING"] / total * 100), 1) if total > 0 else 0.0,
            "EXPIRED": round((status_counts["EXPIRED"] / total * 100), 1) if total > 0 else 0.0,
        },
        "warna_standar": {
            "AKTIF": "#16A34A",
            "WARNING": "#EAB308",
            "EXPIRED": "#DC2626"
        }
    }


@app.get("/")
def serve_frontend():
    # Menyajikan halaman utama (views/index.html jika sudah di-refactor Fawwaz, atau fallback ke Web_PLN NPS.html)
    if os.path.exists("views/index.html"):
        return FileResponse("views/index.html")
    return FileResponse("Web_PLN NPS.html")

