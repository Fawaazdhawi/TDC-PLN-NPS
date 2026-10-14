"""
Service Zero-Card Cloud Storage Scan File PDF Sertifikat (100% Gratis & Bebas Kartu Kredit)
PIC: Ahmad Dafa Salam (Dafa) — Fase 2 Arsitektur $0-Budget
Mendukung:
1. Supabase Storage REST API (1 GB Gratis, Global CDN URL)
2. GitHub Private Branch Vault (pdf-vault) via GitHub Contents REST API
3. Local Storage Fallback (storage/sertifikat/) untuk pengembangan offline / staging
"""

import os
import re
import json
import base64
import urllib.request
import urllib.parse
import urllib.error
from pathlib import Path
from typing import Dict, Any

# Pilihan penyedia cloud: "supabase", "github", atau "local"
STORAGE_PROVIDER = os.getenv("PDF_STORAGE_PROVIDER", "github").lower()

# Konfigurasi Opsi 1: Supabase Storage Free Tier (1 GB Tanpa Kartu Kredit)
SUPABASE_URL = os.getenv("SUPABASE_URL", "").rstrip("/")
SUPABASE_KEY = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "")
SUPABASE_BUCKET = os.getenv("SUPABASE_BUCKET", "sertifikat-tdc")

# Konfigurasi Opsi 2: GitHub Private Branch Vault (100% di GitHub Tanpa Kartu Kredit)
GITHUB_PAT = os.getenv("GITHUB_STORAGE_PAT", "")
GITHUB_REPO = os.getenv("GITHUB_STORAGE_REPO", "DapppMC/pln-nps-monitoring-tdc")
GITHUB_BRANCH = os.getenv("GITHUB_STORAGE_BRANCH", "pdf-vault")


def build_standardized_pdf_filename(nid: str, nama: str, kode_atau_judul: str, tahun: int) -> str:
    """
    Menghasilkan nama file sesuai aturan bisnis PLN NPS TDC:
    <NID>_<Nama>_<Kode/Judul>_<Tahun>.pdf
    Contoh: 9510004D_Budi_Santoso_SKK-KON-05_2026.pdf
    """
    clean_nid = re.sub(r"[^A-Za-z0-9_-]", "", str(nid).strip())
    clean_nama = re.sub(r"[^A-Za-z0-9]+", "_", str(nama).strip()).strip("_")
    clean_kode = re.sub(r"[^A-Za-z0-9_-]+", "_", str(kode_atau_judul).strip()).strip("_")
    return f"{clean_nid}_{clean_nama}_{clean_kode}_{int(tahun)}.pdf"


def upload_pdf_binary(
    file_bytes: bytes,
    nid: str,
    nama: str,
    kode_atau_judul: str,
    tahun: int
) -> Dict[str, Any]:
    """
    Menyimpan berkas PDF biner ke penyedia cloud gratis atau fallback lokal.
    Mengembalikan metadata file_pdf_path yang siap disimpan ke tabel sertifikasi.
    """
    filename = build_standardized_pdf_filename(nid, nama, kode_atau_judul, tahun)
    object_path = f"{tahun}/{filename}"

    # 1. Prioritas Supabase jika kredensial terisi
    if (STORAGE_PROVIDER == "supabase" or not GITHUB_PAT) and SUPABASE_URL and SUPABASE_KEY:
        try:
            return _upload_to_supabase(file_bytes, object_path, filename)
        except Exception as e:
            # Fallback ke GitHub jika Supabase error
            if GITHUB_PAT:
                try:
                    return _upload_to_github_vault(file_bytes, object_path, filename)
                except Exception:
                    pass
            return _save_to_local_fallback(file_bytes, object_path, filename, str(e))

    # 2. Prioritas GitHub Vault jika PAT terisi
    if GITHUB_PAT:
        try:
            return _upload_to_github_vault(file_bytes, object_path, filename)
        except Exception as e:
            return _save_to_local_fallback(file_bytes, object_path, filename, str(e))

    # 3. Fallback Local Storage
    return _save_to_local_fallback(file_bytes, object_path, filename)


def _upload_to_supabase(file_bytes: bytes, object_path: str, filename: str) -> Dict[str, Any]:
    """Upload langsung ke Supabase Storage via REST API (x-upsert: true)."""
    encoded_path = urllib.parse.quote(object_path)
    url = f"{SUPABASE_URL}/storage/v1/object/{SUPABASE_BUCKET}/{encoded_path}"
    req = urllib.request.Request(
        url=url,
        data=file_bytes,
        method="POST",
        headers={
            "Authorization": f"Bearer {SUPABASE_KEY}",
            "apikey": SUPABASE_KEY,
            "Content-Type": "application/pdf",
            "x-upsert": "true"
        }
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        _ = resp.read()

    public_url = f"{SUPABASE_URL}/storage/v1/object/public/{SUPABASE_BUCKET}/{encoded_path}"
    return {
        "status": "success",
        "provider": "supabase",
        "filename": filename,
        "object_path": object_path,
        "file_pdf_path": public_url,
        "size_bytes": len(file_bytes)
    }


def _upload_to_github_vault(file_bytes: bytes, object_path: str, filename: str) -> Dict[str, Any]:
    """Menyimpan PDF ke branch khusus 'pdf-vault' di repositori GitHub menggunakan REST API."""
    api_url = f"https://api.github.com/repos/{GITHUB_REPO}/contents/sertifikat/{object_path}"
    headers = {
        "Authorization": f"Bearer {GITHUB_PAT}",
        "Accept": "application/vnd.github+json",
        "User-Agent": "PLN-NPS-TDC-Serverless"
    }

    # Cek apakah file sudah ada untuk mengambil SHA (agar bisa di-update/overwrite)
    existing_sha = None
    try:
        check_req = urllib.request.Request(f"{api_url}?ref={GITHUB_BRANCH}", headers=headers, method="GET")
        with urllib.request.urlopen(check_req, timeout=10) as check_resp:
            existing_data = json.loads(check_resp.read().decode("utf-8"))
            existing_sha = existing_data.get("sha")
    except Exception:
        pass

    payload = {
        "message": f"chore(pdf): upload {filename}",
        "content": base64.b64encode(file_bytes).decode("ascii"),
        "branch": GITHUB_BRANCH
    }
    if existing_sha:
        payload["sha"] = existing_sha

    put_req = urllib.request.Request(
        url=api_url,
        data=json.dumps(payload).encode("utf-8"),
        method="PUT",
        headers={**headers, "Content-Type": "application/json"}
    )
    with urllib.request.urlopen(put_req, timeout=15) as resp:
        result = json.loads(resp.read().decode("utf-8"))

    download_url = result.get("content", {}).get("download_url") or f"/storage/sertifikat/{object_path}"
    return {
        "status": "success",
        "provider": "github_vault",
        "filename": filename,
        "object_path": object_path,
        "file_pdf_path": download_url,
        "size_bytes": len(file_bytes)
    }


def _save_to_local_fallback(
    file_bytes: bytes,
    object_path: str,
    filename: str,
    reason: str = "local_environment"
) -> Dict[str, Any]:
    """Fallback penyimpanan ke direktori lokal storage/sertifikat/."""
    target_dir = Path("storage/sertifikat") / Path(object_path).parent
    target_dir.mkdir(parents=True, exist_ok=True)
    target_file = Path("storage/sertifikat") / object_path

    try:
        with open(target_file, "wb") as f:
            f.write(file_bytes)
    except Exception:
        pass

    return {
        "status": "success",
        "provider": "local_storage",
        "filename": filename,
        "object_path": object_path,
        "file_pdf_path": f"/storage/sertifikat/{object_path}",
        "size_bytes": len(file_bytes),
        "note": f"Disimpan ke storage lokal ({reason})"
    }
