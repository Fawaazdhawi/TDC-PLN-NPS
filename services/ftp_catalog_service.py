"""
Service Pencarian Katalog Arsip NAS/FTP Synology TDC (`synology_ftp_catalog.json` — 6.214 Folder, 82.989 File)
PIC: Ahmad Dafa Salam (Dafa)

Aturan Bisnis Diskusi Ke-2 Mas Risanto (`[05:30-07:20]` — R-10):
- Arsip historis sertifikasi & pelatihan TDC tersimpan di Synology File Station (`https://10.7.43.8:5001/`,
  root `/FTP-TDC_WDC/sertifikat`) dengan total 82.989 file (~90 GB).
- Agar database cloud Neon PostgreSQL (budget 0.5 GB) tetap ringan, file historis pre-2021 tidak diunggah mentah,
  melainkan diindeks lewat katalog `synology_ftp_catalog.json`.
- Jika sertifikat di tabel monitoring belum memiliki scan PDF (`!has_pdf`), admin dapat langsung menekan tombol
  "Cari di Arsip FTP" untuk menemukan *exact path* berkas tersebut di NAS Synology.
"""

import json
import os
import re
import threading
from typing import Any, Dict, List, Optional

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CATALOG_PATH = os.path.join(ROOT_DIR, "synology_ftp_catalog.json")

_INDEX_LOCK = threading.Lock()
_CACHED_META: Optional[Dict[str, Any]] = None
_CACHED_ENTRIES: Optional[List[Dict[str, Any]]] = None

# Kategori top-level resmi sesuai SYNOLOGY_FTP_CATALOG_SUMMARY.md
SYNOLOGY_CATEGORIES = [
    {"name": "Sertifikat Ketenagalistrikan", "folders": 2094, "files": 44366, "share_pct": 53.5, "resource_Focus": "D002 (SKP DJK ESDM)"},
    {"name": "Sertifikat K3", "folders": 1244, "files": 14337, "share_pct": 17.3, "resource_Focus": "D001 (Kemnaker Pembinaan & Lisensi SIO)"},
    {"name": "Sertifikat Akademi (Diklat & Pelatihan)", "folders": 913, "files": 8399, "share_pct": 10.1, "resource_Focus": "Pelatihan Internal/Eksternal"},
    {"name": "Sertifikat BNSP", "folders": 937, "files": 7648, "share_pct": 9.2, "resource_Focus": "D001 (LSP / BNSP)"},
    {"name": "Non Akademi (IHT & OJT)", "folders": 281, "files": 3749, "share_pct": 4.5, "resource_Focus": "In-House & On-Job Training"},
    {"name": "Workshop, Seminar, Sosialisasi, Webinar", "folders": 234, "files": 1976, "share_pct": 2.4, "resource_Focus": "Knowledge Sharing"},
    {"name": "Sertifikat Lingkungan", "folders": 288, "files": 964, "share_pct": 1.2, "resource_Focus": "D001 (PPA, PPU, PLB3, AMDAL)"},
    {"name": "Piagam Penghargaan", "folders": 100, "files": 825, "share_pct": 1.0, "resource_Focus": "Apresiasi"},
    {"name": "Onboarding", "folders": 25, "files": 540, "share_pct": 0.7, "resource_Focus": "Induksi Pegawai Baru"},
    {"name": "Sertifikasi Kompetensi Kerja (SKK)", "folders": 72, "files": 115, "share_pct": 0.1, "resource_Focus": "LPJK / Konstruksi"},
    {"name": "Sertifikat Kompetensi Asesor", "folders": 26, "files": 70, "share_pct": 0.1, "resource_Focus": "Asesor Kompetensi"},
]

ACTIVE_YEARS_DISTRIBUTION = {
    "2021": 3307,
    "2022": 3168,
    "2023": 3095,
    "2024": 4113,
    "2025": 3080,
    "2026": 174,
}


def _extract_year(path_str: str) -> Optional[int]:
    m = re.search(r"\b(201[5-9]|202[0-7])\b", path_str)
    return int(m.group(1)) if m else None


def _classify_folder_category(path_str: str) -> str:
    p = path_str.lower()
    if "ketenagalistrikan" in p or "djk" in p or "hake" in p or "lsk" in p or "skp" in p:
        return "Sertifikat Ketenagalistrikan"
    if "k3" in p or "kemnaker" in p or "kemenker" in p or "lisensi" in p or "sio" in p:
        return "Sertifikat K3"
    if "bnsp" in p or "lsp" in p:
        return "Sertifikat BNSP"
    if "lingkungan" in p or "plb3" in p or "ppa" in p or "ppu" in p or "amdal" in p:
        return "Sertifikat Lingkungan"
    if "iht" in p or "ojt" in p or "non akademi" in p:
        return "Non Akademi (IHT & OJT)"
    if "workshop" in p or "seminar" in p or "webinar" in p or "sosialisasi" in p:
        return "Workshop, Seminar, Sosialisasi, Webinar"
    if "pelatihan" in p or "diklat" in p or "akademi" in p:
        return "Sertifikat Akademi (Diklat & Pelatihan)"
    return "Arsip Sertifikat Umum"


def _ensure_index_loaded() -> None:
    global _CACHED_META, _CACHED_ENTRIES
    if _CACHED_ENTRIES is not None:
        return
    with _INDEX_LOCK:
        if _CACHED_ENTRIES is not None:
            return
        if not os.path.exists(CATALOG_PATH):
            _CACHED_META = {
                "available": False,
                "root": "/FTP-TDC_WDC/sertifikat",
                "total_folders": 6214,
                "total_files": 82989,
                "active_2021_2026_files": 16937,
            }
            _CACHED_ENTRIES = []
            return
        try:
            with open(CATALOG_PATH, "r", encoding="utf-8") as fp:
                raw = json.load(fp)
            tree = raw.get("tree") or {}
            entries: List[Dict[str, Any]] = []
            for folder_path, node in tree.items():
                files = node.get("files") or []
                if not files:
                    continue
                cat = _classify_folder_category(folder_path)
                folder_year = _extract_year(folder_path)
                for f in files:
                    fname = f.get("name") or ""
                    fpath = f.get("path") or f"{folder_path}/{fname}"
                    yr = _extract_year(fname) or folder_year
                    entries.append({
                        "name": fname,
                        "path": fpath,
                        "folder": folder_path,
                        "category": cat,
                        "year": yr,
                        "size": int(f.get("size") or 0),
                        "_search": f"{fname} {folder_path}".lower(),
                    })
            _CACHED_META = {
                "available": True,
                "root": raw.get("root", "/FTP-TDC_WDC/sertifikat"),
                "scanned_at": raw.get("scanned_at"),
                "total_folders": int(raw.get("total_folders", len(tree))),
                "total_files": int(raw.get("total_files", len(entries))),
                "active_2021_2026_files": 16937,
            }
            _CACHED_ENTRIES = entries
        except Exception:
            _CACHED_META = {
                "available": False,
                "root": "/FTP-TDC_WDC/sertifikat",
                "total_folders": 6214,
                "total_files": 82989,
                "active_2021_2026_files": 16937,
            }
            _CACHED_ENTRIES = []


def get_ftp_catalog_summary() -> Dict[str, Any]:
    _ensure_index_loaded()
    meta = _CACHED_META or {}
    return {
        "status": "success",
        "total_folders": meta.get("total_folders", 6214),
        "total_files": meta.get("total_files", 82989),
        "active_2021_2026_files": meta.get("active_2021_2026_files", 16937),
        "catalog": meta,
        "categories": SYNOLOGY_CATEGORIES,
        "active_years_2021_2026": ACTIVE_YEARS_DISTRIBUTION,
    }


def search_ftp_catalog(
    q: Optional[str] = None,
    nid: Optional[str] = None,
    year: Optional[int] = None,
    category: Optional[str] = None,
    limit: int = 50,
) -> Dict[str, Any]:
    """
    Mencari berkas sertifikat/pelatihan di dalam katalog 82.989 file Synology NAS (`/FTP-TDC_WDC/sertifikat`).
    Mendukung pencarian multi-token (mis. nama pegawai + judul atau NID).
    """
    _ensure_index_loaded()
    limit = min(max(1, int(limit or 50)), 200)
    combined_q = " ".join(x for x in [nid, q] if x).strip()
    tokens = [t for t in re.split(r"\s+", combined_q.lower()) if len(t) >= 2]
    cat_filter = (category or "").strip().lower()

    results: List[Dict[str, Any]] = []
    total_matched = 0

    for item in (_CACHED_ENTRIES or []):
        if year and item.get("year") != int(year):
            continue
        if cat_filter and cat_filter not in (item.get("category") or "").lower() and cat_filter not in item["_search"]:
            continue
        if tokens and not all(tok in item["_search"] for tok in tokens):
            continue
        total_matched += 1
        if len(results) < limit:
            results.append({
                "name": item["name"],
                "filename": item["name"],
                "path": item["path"],
                "ftp_path": item["path"],
                "folder": item["folder"],
                "subfolder": item["folder"],
                "category": item["category"],
                "year": item["year"],
                "size": item["size"],
            })

    return {
        "status": "success",
        "query": combined_q,
        "year": year,
        "category": category,
        "total_matched": total_matched,
        "returned_count": len(results),
        "catalog_meta": _CACHED_META,
        "results": results,
        "data": results,
    }
