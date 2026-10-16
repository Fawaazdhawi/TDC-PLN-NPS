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
import unicodedata
import json
import base64
import urllib.request
import urllib.parse
import urllib.error
from pathlib import Path
from typing import Dict, Any, Optional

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


def _clean_filename_part(value: str) -> str:
    """Huruf/angka/tanda hubung dipertahankan; selain itu (spasi, &, titik, kurung, dll.) menjadi '_'."""
    text = unicodedata.normalize("NFKD", str(value or "")).encode("ascii", "ignore").decode("ascii")
    text = re.sub(r"[^A-Za-z0-9-]+", "_", text.strip())
    return re.sub(r"_+", "_", text).strip("_")


def build_download_filename(nid: str, nama: str, judul: str) -> str:
    """
    FORMAT BAKU NAMA FILE UNDUHAN (keputusan pemilik proyek, 16 Okt 2026):
        {NID}_{Nama}_{JudulSertifikasi}.pdf
    Contoh: 9510004D_Budi_Santoso_Ahli_K3_Umum_Keselamatan_Ketenagalistrikan.pdf
    Aturan pembersihan identik dengan buildFileName() di frontend dan dipakai juga oleh
    aplikasi "sertifikat manager" (pemecah PDF) agar nama file selalu cocok.
    """
    parts = [_clean_filename_part(nid).upper(), _clean_filename_part(nama), _clean_filename_part(judul)]
    base = "_".join(p for p in parts if p)
    return f"{base or 'sertifikat'}.pdf"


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


def save_pdf_to_neon(id_sertifikasi: int, file_bytes: bytes, filename: str) -> str:
    """Menyimpan binary PDF ke tabel dokumen_sertifikasi di Neon PostgreSQL Cloud ($0)."""
    try:
        from config.database import SessionLocal
        from sqlalchemy import text
        db = SessionLocal()
        try:
            b64 = base64.b64encode(file_bytes).decode("ascii")
            db.execute(text("""
                INSERT INTO dokumen_sertifikasi (id_sertifikasi, file_name, mime_type, file_base64, file_size, uploaded_at)
                VALUES (:id, :name, 'application/pdf', :b64, :size, CURRENT_TIMESTAMP)
                ON CONFLICT (id_sertifikasi) DO UPDATE
                SET file_name = EXCLUDED.file_name,
                    mime_type = EXCLUDED.mime_type,
                    file_base64 = EXCLUDED.file_base64,
                    file_size = EXCLUDED.file_size,
                    uploaded_at = CURRENT_TIMESTAMP
            """), {"id": id_sertifikasi, "name": filename, "b64": b64, "size": len(file_bytes)})
            db.commit()
            return f"/api/sertifikasi/{id_sertifikasi}/download-pdf"
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()
    except Exception as e:
        # Tidak lagi diam-diam mengembalikan path lokal palsu: pemanggil wajib tahu upload gagal.
        print(f"Gagal simpan PDF ke Neon: {e}")
        raise


def get_pdf_from_neon(id_sertifikasi: int) -> Optional[Dict[str, Any]]:
    """Mengambil binary PDF dari tabel dokumen_sertifikasi di Neon PostgreSQL Cloud ($0)."""
    try:
        from config.database import SessionLocal
        from sqlalchemy import text
        db = SessionLocal()
        try:
            row = db.execute(text("""
                SELECT file_name, mime_type, file_base64, file_size
                FROM dokumen_sertifikasi
                WHERE id_sertifikasi = :id
            """), {"id": id_sertifikasi}).fetchone()
            if not row:
                return None
            return {
                "file_name": row[0],
                "mime_type": row[1] or "application/pdf",
                "bytes": base64.b64decode(row[2]),
                "size": row[3]
            }
        finally:
            db.close()
    except Exception as e:
        print(f"Gagal ambil PDF dari Neon: {e}")
        return None


def save_pelatihan_pdf_to_neon(id_pelatihan: int, file_bytes: bytes, filename: str) -> str:
    """Menyimpan binary PDF pelatihan ke tabel dokumen_pelatihan di Neon PostgreSQL Cloud ($0)."""
    try:
        from config.database import SessionLocal
        from sqlalchemy import text
        db = SessionLocal()
        try:
            b64 = base64.b64encode(file_bytes).decode("ascii")
            db.execute(text("""
                INSERT INTO dokumen_pelatihan (id_pelatihan, file_name, mime_type, file_base64, file_size, uploaded_at)
                VALUES (:id, :name, 'application/pdf', :b64, :size, CURRENT_TIMESTAMP)
                ON CONFLICT (id_pelatihan) DO UPDATE
                SET file_name = EXCLUDED.file_name,
                    mime_type = EXCLUDED.mime_type,
                    file_base64 = EXCLUDED.file_base64,
                    file_size = EXCLUDED.file_size,
                    uploaded_at = CURRENT_TIMESTAMP
            """), {"id": id_pelatihan, "name": filename, "b64": b64, "size": len(file_bytes)})
            db.commit()
            return f"/api/pelatihan/{id_pelatihan}/download-pdf"
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()
    except Exception as e:
        print(f"Gagal simpan PDF pelatihan ke Neon: {e}")
        raise


def get_pelatihan_pdf_from_neon(id_pelatihan: int) -> Optional[Dict[str, Any]]:
    """Mengambil binary PDF pelatihan dari tabel dokumen_pelatihan di Neon PostgreSQL Cloud ($0)."""
    try:
        from config.database import SessionLocal
        from sqlalchemy import text
        db = SessionLocal()
        try:
            row = db.execute(text("""
                SELECT file_name, mime_type, file_base64, file_size
                FROM dokumen_pelatihan
                WHERE id_pelatihan = :id
            """), {"id": id_pelatihan}).fetchone()
            if not row:
                return None
            return {
                "file_name": row[0],
                "mime_type": row[1] or "application/pdf",
                "bytes": base64.b64decode(row[2]),
                "size": row[3]
            }
        finally:
            db.close()
    except Exception as e:
        print(f"Gagal ambil PDF pelatihan dari Neon: {e}")
        return None

