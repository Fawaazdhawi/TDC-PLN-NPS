# ============================================================================
# KATEGORI        : BACKEND SERVICE - PENAMAAN UNDUHAN PDF SERTIFIKAT
# FUNGSI          : Sumber tunggal pembentuk dan parser nama berkas PDF unduhan
#                   terstandar (NID_NamaPegawai_JudulSertifikat.pdf) selaras
#                   dengan helper sanitasi filename di sisi frontend.
# CARI            : [CARI: nama download PDF, build_download_filename, parse_download_filename]
# TITIK UBAH UTAMA: _clean_filename_part, build_download_filename, build_standardized_pdf_filename, parse_download_filename
# ============================================================================

"""
Aturan Penamaan Berkas PDF Sertifikat (satu sumber kebenaran)
PIC: Ahmad Dafa Salam (Dafa)

Keputusan penyimpanan (16 Okt 2026): PDF disimpan di Neon PostgreSQL (tabel `dokumen`, BYTEA,
berversi, dioptimalkan ≤ 500 KB) — lihat services/dokumen_service.py.
Penyimpanan sekunder lama (Supabase / GitHub "pdf-vault" / folder lokal) dan tabel base64
`dokumen_*` sudah dipensiunkan; datanya dimigrasikan otomatis oleh migrations/0002.
"""

import re
import unicodedata

from services.nid_utils import is_missing_nid_token, is_synthetic_nid


def _clean_filename_part(value: str) -> str:
    """Huruf/angka/tanda hubung dipertahankan; selain itu (spasi, &, titik, kurung, dll.) menjadi '_'."""
    text = unicodedata.normalize("NFKD", str(value or "")).encode("ascii", "ignore").decode("ascii")
    text = re.sub(r"[^A-Za-z0-9-]+", "_", text.strip())
    return re.sub(r"_+", "_", text).strip("_")


clean_part = _clean_filename_part


def build_download_filename(nid: str, nama: str, judul: str) -> str:
    """
    FORMAT BAKU NAMA FILE UNDUHAN (keputusan pemilik proyek, 16 Okt 2026):
        {NID}_{Nama}_{JudulSertifikasi}.pdf
    Contoh: 9510004D_Budi_Santoso_Ahli_K3_Umum_Keselamatan_Ketenagalistrikan.pdf
    Aturan pembersihan identik dengan buildFileName() di frontend (public/js/utils/filename.js)
    dan dipakai juga oleh aplikasi "sertifikat manager" (pemecah PDF) agar nama file selalu cocok.
    """
    judul = re.sub(r"\.pdf$", "", str(judul or ""), flags=re.IGNORECASE)
    nid_part = "" if (is_synthetic_nid(nid) or is_missing_nid_token(nid)) else _clean_filename_part(nid).upper()
    parts = [nid_part, _clean_filename_part(nama), _clean_filename_part(judul)]
    base = "_".join(p for p in parts if p)
    return f"{base or 'sertifikat'}.pdf"


def build_standardized_pdf_filename(nid: str, nama: str, kode_atau_judul: str, tahun: int) -> str:
    """Format lama (dipertahankan untuk kompatibilitas): <NID>_<Nama>_<Kode/Judul>_<Tahun>.pdf (tanpa NID bila NON-NID)."""
    clean_nama = re.sub(r"[^A-Za-z0-9]+", "_", str(nama).strip()).strip("_")
    clean_kode = re.sub(r"[^A-Za-z0-9_-]+", "_", str(kode_atau_judul).strip()).strip("_")
    if is_synthetic_nid(nid) or is_missing_nid_token(nid):
        return f"{clean_nama}_{clean_kode}_{int(tahun)}.pdf"
    clean_nid = re.sub(r"[^A-Za-z0-9_-]", "", str(nid).strip())
    return f"{clean_nid}_{clean_nama}_{clean_kode}_{int(tahun)}.pdf"


def parse_download_filename(filename: str):
    """
    Membaca nama berkas baku {NID}_{Nama}_{Judul}.pdf (mis. hasil aplikasi 'sertifikat manager').
    NID = bagian pertama. Nama & judul tidak bisa dipisah secara pasti, sehingga yang dikembalikan
    hanya NID dan sisa nama (dipakai untuk mencocokkan unggahan massal PDF dengan data di sistem).
    """
    if not filename or not filename.lower().endswith(".pdf"):
        return None
    stem = filename[:-4]
    parts = stem.split("_", 1)
    if len(parts) < 2 or not parts[0]:
        return None
    return {"nid": parts[0].upper(), "sisa": parts[1]}
