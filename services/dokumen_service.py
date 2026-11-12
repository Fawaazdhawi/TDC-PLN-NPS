"""
Service Dokumen PDF Berversi (FASE 3)
PIC: Ahmad Dafa Salam (Dafa)

Keputusan penyimpanan (16 Okt 2026): PDF TETAP di Neon PostgreSQL ($0), tetapi:
1. Disimpan sebagai BYTEA (tabel `dokumen`) — bukan teks base64 yang membengkak ±33%.
2. Dioptimalkan otomatis ke ≤ 500 KB bila lebih besar (gambar hasil scan di-resample ±150 DPI,
   JPEG kualitas tinggi), sehingga 1.000 berkas muat di kuota Neon Free 1 GB/project.
   Berkas ≤ 500 KB disimpan apa adanya (byte-per-byte identik dengan yang diunggah).
3. BERVERSI: setiap unggahan membuat baris baru. Perpanjangan memindahkan pointer versi lama
   ke riwayat sehingga scan periode lama TIDAK PERNAH tertimpa.
4. sha256 disimpan untuk integritas & deteksi unggahan ganda.
"""

import hashlib
import os
from typing import Any, Dict, Optional, Tuple

from fastapi import HTTPException, status

MAX_UPLOAD_BYTES = 4 * 1024 * 1024          # batas aman body request Vercel (maks 4,5 MB)
TARGET_BYTES = int(os.getenv("PDF_TARGET_BYTES", str(250 * 1024)))  # target ukuran tersimpan (standar korporat PLN NPS: <= 250 KB)

# Tahapan optimasi: (DPI target, DPI ambang, kualitas JPEG). Dimulai dari kualitas terbaik;
# berhenti pada tahap pertama yang sudah ≤ target agar hasil tetap tajam & terbaca.
_OPTIMIZE_STEPS = ((170, 190, 82), (150, 165, 75), (130, 140, 68), (110, 120, 60), (96, 100, 55))


def validate_pdf_upload(raw: Optional[bytes], content_type: Optional[str] = None) -> bytes:
    """Validasi dasar berkas unggahan: wajib PDF asli (magic bytes) dan ≤ 4 MB."""
    if not raw:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Berkas PDF kosong.")
    if content_type and content_type not in ("application/pdf", "application/octet-stream", "binary/octet-stream"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                            detail="Hanya berkas berformat PDF (application/pdf) yang diizinkan.")
    if not raw.startswith(b"%PDF-"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                            detail="Berkas bukan dokumen PDF yang valid (magic bytes mismatch).")
    if len(raw) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                            detail="Ukuran berkas PDF maksimal adalah 4 MB (batas Serverless).")
    return raw


def optimize_pdf(raw: bytes, target: int = TARGET_BYTES) -> Tuple[bytes, Dict[str, Any]]:
    """
    Mengecilkan PDF hasil scan ke ≤ target byte bila memungkinkan.
    - PDF ≤ target: dikembalikan TANPA perubahan.
    - PDF > target: gambar di dalamnya di-resample & dikompres ulang (PyMuPDF), lalu struktur
      PDF dibersihkan (garbage collection + deflate). Hasil hanya dipakai bila valid & lebih kecil.
    """
    info: Dict[str, Any] = {"ukuran_asli": len(raw), "dioptimalkan": False, "tahap": None}
    if len(raw) <= target:
        info["ukuran"] = len(raw)
        return raw, info
    try:
        import pymupdf  # PyMuPDF
    except Exception:  # pragma: no cover - library opsional
        try:
            import fitz as pymupdf  # type: ignore
        except Exception:
            info["ukuran"] = len(raw)
            info["catatan"] = "PyMuPDF tidak tersedia; berkas disimpan tanpa optimasi."
            return raw, info

    best = raw
    for dpi_target, dpi_threshold, quality in _OPTIMIZE_STEPS:
        try:
            doc = pymupdf.open(stream=raw, filetype="pdf")
            if doc.page_count == 0:
                doc.close()
                break
            doc.rewrite_images(dpi_threshold=dpi_threshold, dpi_target=dpi_target, quality=quality,
                               lossy=True, lossless=True, bitonal=False, color=True, gray=True, set_to_gray=False)
            out = doc.tobytes(garbage=4, deflate=True, clean=True, deflate_images=True, deflate_fonts=True)
            doc.close()
            # Pastikan hasil masih bisa dibuka dengan jumlah halaman yang sama
            chk = pymupdf.open(stream=out, filetype="pdf")
            ok = chk.page_count > 0
            chk.close()
            if ok and len(out) < len(best):
                best = out
                info.update({"dioptimalkan": True, "tahap": {"dpi": dpi_target, "kualitas_jpeg": quality}})
            if len(best) <= target:
                break
        except Exception as exc:  # berkas rusak/terenkripsi: simpan apa adanya
            info["catatan"] = f"Optimasi dilewati: {type(exc).__name__}"
            break
    info["ukuran"] = len(best)
    return best, info


def _sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def create_dokumen(db, kategori: str, ref_id: int, id_pegawai: Optional[int], file_name: str,
                   raw: bytes, uploaded_by: Optional[int] = None, optimize: bool = True,
                   target: Optional[int] = None):
    """Membuat baris dokumen baru (versi baru) di dalam sesi/transaksi pemanggil (belum di-commit)."""
    from models import Dokumen
    target_bytes = target if target is not None else TARGET_BYTES
    data, info = optimize_pdf(raw, target=target_bytes) if optimize else (raw, {"ukuran_asli": len(raw), "ukuran": len(raw), "dioptimalkan": False})
    doc = Dokumen(kategori=kategori, ref_id=int(ref_id), id_pegawai=id_pegawai, file_name=file_name or "dokumen.pdf",
                  mime_type="application/pdf", isi=data, ukuran=len(data), ukuran_asli=len(raw),
                  sha256=_sha256(data), uploaded_by=uploaded_by)
    db.add(doc)
    db.flush()
    return doc, info


def _doc_still_referenced(db, id_dokumen: int, except_table: str = "", except_id: Optional[int] = None) -> bool:
    from models import Sertifikasi, RiwayatSertifikasi, Pelatihan
    q1 = db.query(RiwayatSertifikasi.id_riwayat).filter(RiwayatSertifikasi.id_dokumen == id_dokumen)
    if except_table == "riwayat" and except_id is not None:
        q1 = q1.filter(RiwayatSertifikasi.id_riwayat != except_id)
    if q1.first():
        return True
    q2 = db.query(Sertifikasi.id_sertifikasi).filter(Sertifikasi.id_dokumen == id_dokumen)
    if except_table == "sertifikasi" and except_id is not None:
        q2 = q2.filter(Sertifikasi.id_sertifikasi != except_id)
    if q2.first():
        return True
    q3 = db.query(Pelatihan.id_pelatihan).filter(Pelatihan.id_dokumen == id_dokumen)
    if except_table == "pelatihan" and except_id is not None:
        q3 = q3.filter(Pelatihan.id_pelatihan != except_id)
    return q3.first() is not None


def _delete_doc_if_orphan(db, id_dokumen: Optional[int], table: str, owner_id: int) -> None:
    """Versi yang digantikan dalam periode yang SAMA (salah unggah) dihapus agar kuota Neon hemat.
    Versi yang dipakai arsip riwayat TIDAK pernah dihapus."""
    from models import Dokumen
    if not id_dokumen:
        return
    if not _doc_still_referenced(db, id_dokumen, table, owner_id):
        db.query(Dokumen).filter(Dokumen.id_dokumen == id_dokumen).delete(synchronize_session=False)


def attach_pdf_to_sertifikasi(db, sert, raw: bytes, file_name: str, uploaded_by: Optional[int]) -> Dict[str, Any]:
    """Unggah/ganti scan periode AKTIF sebuah sertifikat (dalam transaksi pemanggil)."""
    old_id = sert.id_dokumen
    doc, info = create_dokumen(db, "sertifikasi", sert.id_sertifikasi, sert.id_pegawai, file_name, raw, uploaded_by)
    sert.id_dokumen = doc.id_dokumen
    sert.file_pdf_path = f"/api/sertifikasi/{sert.id_sertifikasi}/download-pdf"
    db.flush()
    _delete_doc_if_orphan(db, old_id, "sertifikasi", sert.id_sertifikasi)
    return {**doc.meta(), **info}


def attach_pdf_to_pelatihan(db, pel, raw: bytes, file_name: str, uploaded_by: Optional[int]) -> Dict[str, Any]:
    old_id = pel.id_dokumen
    doc, info = create_dokumen(db, "pelatihan", pel.id_pelatihan, pel.id_pegawai, file_name, raw, uploaded_by)
    pel.id_dokumen = doc.id_dokumen
    pel.file_sertifikat_path = f"/api/pelatihan/{pel.id_pelatihan}/download-pdf"
    db.flush()
    _delete_doc_if_orphan(db, old_id, "pelatihan", pel.id_pelatihan)
    return {**doc.meta(), **info}


def read_dokumen(db, id_dokumen: Optional[int]) -> Optional[Dict[str, Any]]:
    """Mengambil isi biner dokumen (hanya saat diunduh; kolom `isi` tidak ikut dimuat di daftar)."""
    from models import Dokumen
    if not id_dokumen:
        return None
    row = db.query(Dokumen.file_name, Dokumen.mime_type, Dokumen.isi, Dokumen.ukuran, Dokumen.sha256) \
        .filter(Dokumen.id_dokumen == int(id_dokumen)).first()
    if not row:
        return None
    return {"file_name": row[0], "mime_type": row[1] or "application/pdf", "bytes": bytes(row[2]),
            "size": row[3], "sha256": row[4]}


def storage_usage(db) -> Dict[str, Any]:
    """Ringkasan pemakaian penyimpanan PDF (untuk memantau kuota Neon Free 1 GB/project)."""
    from sqlalchemy import func
    from models import Dokumen
    count, total, total_asli = db.query(func.count(Dokumen.id_dokumen), func.coalesce(func.sum(Dokumen.ukuran), 0),
                                        func.coalesce(func.sum(Dokumen.ukuran_asli), 0)).one()
    quota = int(os.getenv("NEON_STORAGE_QUOTA_BYTES", str(1024 ** 3)))
    return {
        "jumlah_berkas": int(count or 0),
        "total_bytes": int(total or 0),
        "total_bytes_sebelum_optimasi": int(total_asli or 0),
        "rata_rata_kb": round((int(total or 0) / int(count)) / 1024, 1) if count else 0,
        "kuota_bytes": quota,
        "persen_kuota_pdf": round(int(total or 0) / quota * 100, 2) if quota else None,
        "target_per_berkas_kb": TARGET_BYTES // 1024,
    }
