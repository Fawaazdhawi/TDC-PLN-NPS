# ============================================================================
# KATEGORI        : BACKEND SERVICE - INGESTION & PENAMAAN PDF TUNGGAL
# FUNGSI          : Normalisasi token nama berkas PDF, pembentukan nama baku
#                   {NID}_{Nama}_{Kode}_{Tahun}.pdf, serta validasi & parsing
#                   nama berkas PDF hasil auto-slicer atau unggahan tunggal.
# CARI            : [CARI: ingest PDF, nama file PDF, sanitize_token, validate_and_store_single_pdf]
# TITIK UBAH UTAMA: sanitize_token, build_standard_pdf_filename, validate_and_store_single_pdf, parse_standardized_pdf_filename
# ============================================================================

"""
Service Standarisasi Nama Berkas PDF & Hook Modular Batch Ingestion (FileIngestService)
PIC: Ahmad Dafa Salam (Dafa) — Day 2 (Sprint Selasa–Jumat)
Referensi Diagram: diagram_aset/mvc_2_sertifikasi_perpanjangan.png & Blueprint Bab 6

Fungsi Ganda:
1. Mode Standar Web Utama (Saat Ini):
   Menerima upload 1 berkas PDF sertifikat dari form web, memvalidasi ekstensi .pdf,
   dan otomatis me-rename serta menyimpannya ke storage/sertifikat/ dengan format baku:
   {NID}_{NamaPegawai}_{KodeSertifikasi}_{Tahun}.pdf
2. Mode Plug-and-Play (Siap untuk Proyek Pribadi Python Auto-Slicer PDF Dafa Nanti):
   Menyediakan method ingest_batch_standardized_pdfs() yang bisa langsung menerima
   potongan file PDF hasil auto-slice & OCR tanpa perlu mengubah kode controller/database.
"""

import os
import re
from typing import Dict, Any, List, Optional
from fastapi import HTTPException, status

STORAGE_DIR = os.path.join("storage", "sertifikat")


def sanitize_token(text: str) -> str:
    """Membersihkan spasi dan karakter khusus agar aman dijadikan nama file di server."""
    cleaned = re.sub(r"[^A-Za-z0-9\-]", "_", (text or "").strip())
    cleaned = re.sub(r"_+", "_", cleaned).strip("_")
    return cleaned or "UNKNOWN"


def build_standard_pdf_filename(
    nid: str,
    nama_pegawai: str,
    kode_sertifikasi: str,
    tahun: int
) -> str:
    """
    Membentuk nama file PDF standar sesuai arahan Mas Risanto:
    {NID}_{NamaPegawai}_{KodeSertifikasi}_{Tahun}.pdf
    Contoh: 9510004D_Budi_Santoso_SKT-KIT-01_2026.pdf
    """
    nid_part = sanitize_token(nid).upper()
    nama_part = sanitize_token(nama_pegawai)
    kode_part = sanitize_token(kode_sertifikasi).upper()
    tahun_part = str(int(tahun))
    return f"{nid_part}_{nama_part}_{kode_part}_{tahun_part}.pdf"


def validate_and_store_single_pdf(
    original_filename: str,
    file_bytes: Optional[bytes],
    nid: str,
    nama_pegawai: str,
    kode_sertifikasi: str,
    tahun: int,
    write_placeholder: bool = False,
) -> Dict[str, Any]:
    """
    Memvalidasi bahwa nama berkas berformat .pdf (jika gagal -> loop-back ke SertifikasiModalView)
    dan menghitung nama standar. FASE 3: berkas TIDAK lagi ditulis ke disk lokal (Vercel read-only;
    PDF disimpan di tabel `dokumen`), dan tidak ada lagi berkas "placeholder" palsu.
    """
    if not original_filename or not original_filename.lower().endswith(".pdf"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "status": "error",
                "error_code": "INVALID_FILE_FORMAT",
                "message": "Format berkas tidak valid! Hanya file dokumen .PDF yang diizinkan.",
                "mvc_trace": {
                    "view_origin": "SertifikasiModalView",
                    "controller": "FileIngestService.validate_and_store_single_pdf",
                    "loop_back_view": "SertifikasiModalView"
                }
            }
        )

    standard_name = build_standard_pdf_filename(nid, nama_pegawai, kode_sertifikasi, tahun)
    relative_path = f"storage/sertifikat/{standard_name}"
    full_disk_path = os.path.join(STORAGE_DIR, standard_name)

    if write_placeholder and file_bytes is not None:  # hanya untuk alat bantu lokal (bukan web)
        try:
            os.makedirs(STORAGE_DIR, exist_ok=True)
            with open(full_disk_path, "wb") as fp:
                fp.write(file_bytes)
        except OSError:
            pass

    return {
        "original_filename": original_filename,
        "standardized_filename": standard_name,
        "file_pdf_path": relative_path
    }


def parse_standardized_pdf_filename(filename: str) -> Optional[Dict[str, Any]]:
    """
    [Hook untuk Proyek Pribadi Auto-Slicer PDF Dafa]
    Mengekstrak metadata {nid, nama_pegawai, kode_sertifikasi, tahun} dari file PDF
    yang sudah dipotong dan diberi nama standar oleh script Auto-Slicer.
    """
    if not filename.lower().endswith(".pdf"):
        return None
    stem = filename[:-4]
    parts = stem.split("_")
    if len(parts) < 4:
        return None
    nid = parts[0].upper()
    tahun_str = parts[-1]
    kode_sertifikasi = parts[-2].upper()
    nama_pegawai = " ".join(parts[1:-2])
    if not tahun_str.isdigit():
        return None
    return {
        "nid": nid,
        "nama_pegawai": nama_pegawai,
        "kode_sertifikasi": kode_sertifikasi,
        "tahun": int(tahun_str),
        "file_pdf_path": f"storage/sertifikat/{filename}"
    }
