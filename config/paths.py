# ============================================================================
# KATEGORI        : BACKEND CORE - MANAJEMEN PATH DIREKTORI
# FUNGSI          : Resolusi path absolut root, views, folder statis, dan
#                   direktori tulis runtime dengan fallback aman ke /tmp.
# CARI            : [CARI: path direktori, WRITABLE_DIR, VIEWS_DIR, PUBLIC_TDC_DIR, fallback /tmp]
# TITIK UBAH UTAMA: ROOT_DIR, VIEWS_DIR, PUBLIC_TDC_DIR, _resolve_writable_dir, WRITABLE_DIR
# ============================================================================

"""
Manajemen Path Terpusat — Program 1 Terpadu (Monitoring Sertifikat & Manajemen TDC)
Mendukung penyimpanan lokal maupun fallback /tmp pada lingkungan serverless stateless (Vercel).
"""

import os
import tempfile

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VIEWS_DIR = os.path.join(ROOT_DIR, "views")
RESERVASI_VIEWS_DIR = os.path.join(VIEWS_DIR, "reservasi")

PUBLIC_MON_DIR = os.path.join(ROOT_DIR, "public")
PUBLIC_TDC_DIR = os.path.join(ROOT_DIR, "frontend_tdc_public")


# Memilih direktori tulis lokal atau fallback ke direktori temp saat filesystem read-only (mis. Vercel)
def _resolve_writable_dir() -> str:
    env_dir = os.getenv("WRITABLE_DIR", "").strip()
    candidate = os.path.abspath(env_dir) if env_dir else os.path.join(ROOT_DIR, "writable")
    try:
        os.makedirs(candidate, exist_ok=True)
        probe = os.path.join(candidate, ".write_test")
        with open(probe, "w") as fh:
            fh.write("1")
        os.remove(probe)
        return candidate
    except OSError:
        tmp_base = os.path.join(tempfile.gettempdir(), "pln_tdc_terpadu_writable")
        os.makedirs(tmp_base, exist_ok=True)
        return tmp_base


WRITABLE_DIR = _resolve_writable_dir()
BACKUP_DIR = os.path.join(WRITABLE_DIR, "backups")
LOG_DIR = os.path.join(WRITABLE_DIR, "logs")
UPLOAD_DIR = os.path.join(WRITABLE_DIR, "uploads")
EXPORT_DIR = os.path.join(WRITABLE_DIR, "exports")

for _d in (BACKUP_DIR, LOG_DIR, UPLOAD_DIR, EXPORT_DIR):
    os.makedirs(_d, exist_ok=True)
