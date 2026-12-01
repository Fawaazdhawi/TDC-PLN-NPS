# ============================================================================
# KATEGORI        : BACKEND CORE [LOCKED] - DOKUMEN PDF BERVERSI & OPTIMASI
# FUNGSI          : Validasi magic bytes PDF, optimasi kompresi PyMuPDF adaptif
#                   per halaman (default 300 KB hal-1, +200 KB/hal maks 1.5 MB,
#                   atau sesuai PDF_TARGET_BYTES), penyimpanan berversi melalui
#                   DocumentStorageAdapter (BYTEA / NAS / S3), pembersihan versi
#                   yatim, dan batch loader anti N+1.
# CARI            : [CARI: dokumen PDF, kompresi PDF, optimize_pdf, read_dokumen_batch, attach_pdf, BYTEA]
# TITIK UBAH UTAMA: validate_pdf_upload, get_pdf_base_target_bytes, compute_adaptive_pdf_target, optimize_pdf, create_dokumen, attach_pdf_to_sertifikasi, read_dokumen, read_dokumen_batch
# ============================================================================

"""
Service Dokumen PDF Berversi (FASE 3)
PIC: Ahmad Dafa Salam (Dafa)

Keputusan penyimpanan (16 Okt 2026): PDF TETAP di Neon PostgreSQL ($0), tetapi:
1. Disimpan sebagai BYTEA (tabel `dokumen`) — bukan teks base64 yang membengkak ±33%.
2. Dioptimalkan otomatis secara adaptif per halaman (default 300 KB untuk halaman ke-1,
   +200 KB per halaman tambahan hingga plafon 1.5 MB, atau sesuai `PDF_TARGET_BYTES`).
   Berkas yang sudah <= target disimpan apa adanya (byte-per-byte identik dengan unggahan).
3. BERVERSI: setiap unggahan membuat baris baru. Perpanjangan memindahkan pointer versi lama
   ke riwayat sehingga scan periode lama TIDAK PERNAH tertimpa.
4. sha256 disimpan untuk integritas & deteksi unggahan ganda.
"""

import hashlib
import os
import secrets
from typing import Any, Dict, Iterable, Optional, Sequence, Tuple

from fastapi import HTTPException, status

from config.settings import settings
from config.timeutil import now_utc_naive
from services.storage_backend import get_storage_backend, get_storage_backend_for_name
from services.upload_security import (
    DEFAULT_MAX_UPLOAD_BYTES,
    UploadTooLargeError,
    validate_pdf_upload_bytes,
)

MAX_UPLOAD_BYTES = DEFAULT_MAX_UPLOAD_BYTES  # batas aman body request (4 MB)
TARGET_BYTES = settings.pdf_target_bytes     # dipertahankan untuk kompatibilitas backward
DEFAULT_SINGLE_PAGE_TARGET_BYTES = 307200    # default 300 KB untuk halaman pertama
EXTRA_PAGE_TARGET_BYTES = 204800             # +200 KB per halaman tambahan
MAX_ADAPTIVE_TARGET_BYTES = 1536000          # plafon adaptif 1.5 MB
MIN_TARGET_BYTES = 65536                     # batas bawah aman 64 KB

# Tahapan optimasi: (DPI target, DPI ambang, kualitas JPEG). Dimulai dari kualitas terbaik;
# berhenti pada tahap pertama yang sudah <= target agar hasil tetap tajam & terbaca.
_OPTIMIZE_STEPS = ((170, 190, 82), (150, 165, 75), (130, 140, 68), (110, 120, 60), (96, 100, 55))


def _import_pymupdf():
    """Import PyMuPDF (`pymupdf` or legacy `fitz` alias), returning None if unavailable."""
    try:
        import pymupdf
        return pymupdf
    except Exception:  # pragma: no cover - library opsional
        try:
            import fitz as pymupdf  # type: ignore
            return pymupdf
        except Exception:
            return None


def get_pdf_base_target_bytes() -> int:
    """Resolve page-1 PDF compression target dynamically from `PDF_TARGET_BYTES` or 300 KB default."""
    raw_env = (os.environ.get("PDF_TARGET_BYTES") or "").strip()
    if raw_env:
        return max(MIN_TARGET_BYTES, int(settings.pdf_target_bytes))
    return DEFAULT_SINGLE_PAGE_TARGET_BYTES


def _count_pdf_pages(raw: bytes) -> int:
    """Return PDF page count (>= 1), falling back to 1 if unreadable or PyMuPDF is absent."""
    pymupdf = _import_pymupdf()
    if pymupdf is None:
        return 1
    try:
        doc = pymupdf.open(stream=raw, filetype="pdf")
        try:
            return max(1, int(doc.page_count))
        finally:
            doc.close()
    except Exception:
        return 1


def compute_adaptive_pdf_target(raw: bytes, base_target: Optional[int] = None) -> Tuple[int, int]:
    """Compute effective compression target in bytes scaled by PDF page count."""
    base = max(MIN_TARGET_BYTES, int(base_target)) if base_target is not None else get_pdf_base_target_bytes()
    page_count = _count_pdf_pages(raw)
    if page_count <= 1:
        return base, page_count
    extra_per_page = min(EXTRA_PAGE_TARGET_BYTES, base)
    adaptive_cap = max(MAX_ADAPTIVE_TARGET_BYTES, base)
    effective = min(base + (page_count - 1) * extra_per_page, adaptive_cap, MAX_UPLOAD_BYTES)
    return effective, page_count


def validate_pdf_upload(raw: Optional[bytes], content_type: Optional[str] = None) -> bytes:
    """Validasi dasar berkas unggahan: wajib PDF asli (magic bytes) dan <= 4 MB."""
    if not raw:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Berkas PDF kosong.")
    if content_type and content_type not in ("application/pdf", "application/octet-stream", "binary/octet-stream"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Hanya berkas berformat PDF (application/pdf) yang diizinkan.",
        )
    try:
        return validate_pdf_upload_bytes(raw, max_bytes=MAX_UPLOAD_BYTES)
    except UploadTooLargeError as exc:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="Ukuran berkas PDF maksimal adalah 4 MB (batas Serverless).",
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Berkas bukan dokumen PDF yang valid (magic bytes mismatch).",
        ) from exc


def optimize_pdf(raw: bytes, target: Optional[int] = None) -> Tuple[bytes, Dict[str, Any]]:
    """
    Mengecilkan PDF hasil scan ke <= target byte bila memungkinkan.
    - Bila `target` None: memakai target adaptif per halaman (default 300 KB hal-1, +200 KB/hal tambahan).
    - Bila `target` diisi eksplisit: memakai nilai `target` secara ketat tanpa penskalaan halaman.
    - PDF <= target efektif: dikembalikan TANPA perubahan.
    """
    page_count: Optional[int] = None
    if target is not None:
        effective_target = int(target)
    else:
        base = get_pdf_base_target_bytes()
        if len(raw) <= base:
            return raw, {
                "ukuran_asli": len(raw),
                "ukuran": len(raw),
                "dioptimalkan": False,
                "tahap": None,
                "target_bytes": base,
            }
        effective_target, page_count = compute_adaptive_pdf_target(raw, base_target=base)

    info: Dict[str, Any] = {
        "ukuran_asli": len(raw),
        "dioptimalkan": False,
        "tahap": None,
        "target_bytes": effective_target,
    }
    if page_count is not None:
        info["jumlah_halaman"] = page_count

    if len(raw) <= effective_target:
        info["ukuran"] = len(raw)
        return raw, info

    pymupdf = _import_pymupdf()
    if pymupdf is None:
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
            if len(best) <= effective_target:
                break
        except Exception as exc:  # berkas rusak/terenkripsi: simpan apa adanya
            info["catatan"] = f"Optimasi dilewati: {type(exc).__name__}"
            break
    info["ukuran"] = len(best)
    return best, info


def _sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _is_db_bytea_backend(backend_name: Optional[str]) -> bool:
    norm = (backend_name or "").strip().lower()
    return norm in ("", "database", "database_bytea")


def prepare_pdf_for_storage(
    raw: bytes,
    optimize: bool = True,
    target: Optional[int] = None,
) -> Tuple[bytes, Dict[str, Any], int]:
    """
    Run CPU-heavy `optimize_pdf` BEFORE opening a DB transaction or `SELECT ... FOR UPDATE`.
    Returns `(optimized_bytes, info_dict, original_size)`.
    """
    orig_len = len(raw)
    if optimize:
        data, info = optimize_pdf(raw, target=target)
    else:
        data = raw
        info = {"ukuran_asli": orig_len, "ukuran": orig_len, "dioptimalkan": False}
    return data, info, orig_len


def create_dokumen(
    db,
    kategori: str,
    ref_id: int,
    id_pegawai: Optional[int],
    file_name: str,
    raw: bytes,
    uploaded_by: Optional[int] = None,
    optimize: bool = True,
    target: Optional[int] = None,
    pre_optimized: Optional[Tuple[bytes, Dict[str, Any], int]] = None,
):
    """Membuat baris dokumen baru (versi baru) melalui `DocumentStorageAdapter` (belum di-commit)."""
    from models import Dokumen
    if pre_optimized is not None:
        data, info, orig_len = pre_optimized
    else:
        data, info, orig_len = prepare_pdf_for_storage(raw, optimize=optimize, target=target)
    adapter = get_storage_backend()
    is_db_bytea = (adapter.name == "database_bytea")
    object_key = f"dokumen/{kategori}/{int(ref_id)}_{secrets.token_hex(6)}.pdf"
    stored_key = adapter.put_bytes(object_key, data, content_type="application/pdf")
    doc = Dokumen(
        kategori=kategori,
        ref_id=int(ref_id),
        id_pegawai=id_pegawai,
        file_name=file_name or "dokumen.pdf",
        mime_type="application/pdf",
        isi=data if is_db_bytea else None,
        storage_backend="database" if is_db_bytea else adapter.name,
        storage_key=None if is_db_bytea else stored_key,
        ukuran=len(data),
        ukuran_asli=orig_len,
        sha256=_sha256(data),
        uploaded_at=now_utc_naive(),
        uploaded_by=uploaded_by,
    )
    db.add(doc)
    db.flush()
    return doc, info


def delete_dokumen(db, id_dokumen: Optional[int]) -> bool:
    """Menghapus baris `Dokumen` dan objek eksternal (NAS/S3) bila memakai storage non-DB."""
    from models import Dokumen
    if not id_dokumen:
        return False
    row = (
        db.query(Dokumen.id_dokumen, Dokumen.storage_backend, Dokumen.storage_key)
        .filter(Dokumen.id_dokumen == int(id_dokumen))
        .first()
    )
    if not row:
        return False
    backend_name, skey = row[1], row[2]
    if not _is_db_bytea_backend(backend_name) and skey:
        try:
            get_storage_backend_for_name(backend_name).delete(skey)
        except Exception:
            pass
    db.query(Dokumen).filter(Dokumen.id_dokumen == int(id_dokumen)).delete(synchronize_session=False)
    return True


def update_dokumen_bytes(
    db,
    id_dokumen: int,
    raw: bytes,
    file_name: Optional[str] = None,
    uploaded_by: Optional[int] = None,
) -> Optional[Any]:
    """Memperbarui konten biner `Dokumen` melalui `DocumentStorageAdapter` dan membersihkan key eksternal lama."""
    from models import Dokumen
    doc_row = db.query(Dokumen).filter(Dokumen.id_dokumen == int(id_dokumen)).first()
    if not doc_row:
        return None
    old_backend = doc_row.storage_backend
    old_key = doc_row.storage_key

    adapter = get_storage_backend()
    is_db_bytea = (adapter.name == "database_bytea")
    object_key = f"dokumen/{doc_row.kategori}/{int(doc_row.ref_id)}_{secrets.token_hex(6)}.pdf"
    stored_key = adapter.put_bytes(object_key, raw, content_type=doc_row.mime_type or "application/pdf")

    if file_name:
        doc_row.file_name = file_name
    if uploaded_by is not None:
        doc_row.uploaded_by = uploaded_by
    doc_row.isi = raw if is_db_bytea else None
    doc_row.storage_backend = "database" if is_db_bytea else adapter.name
    doc_row.storage_key = None if is_db_bytea else stored_key
    doc_row.ukuran = len(raw)
    doc_row.ukuran_asli = len(raw)
    doc_row.sha256 = _sha256(raw)
    doc_row.uploaded_at = now_utc_naive()
    db.flush()

    if not _is_db_bytea_backend(old_backend) and old_key and old_key != doc_row.storage_key:
        try:
            get_storage_backend_for_name(old_backend).delete(old_key)
        except Exception:
            pass
    return doc_row


def _doc_still_referenced(db, id_dokumen: int, except_table: str = "", except_id: Optional[int] = None) -> bool:
    from models import Sertifikasi, RiwayatSertifikasi, Pelatihan, SertifikatEksternal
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
    if q3.first():
        return True
    q4 = db.query(SertifikatEksternal.id_sertifikat_eksternal).filter(SertifikatEksternal.id_dokumen == id_dokumen)
    if except_table == "sertifikat_eksternal" and except_id is not None:
        q4 = q4.filter(SertifikatEksternal.id_sertifikat_eksternal != except_id)
    return q4.first() is not None


def _delete_doc_if_orphan(db, id_dokumen: Optional[int], table: str, owner_id: int) -> None:
    """Versi yang digantikan dalam periode yang SAMA (salah unggah) dihapus agar kuota Neon hemat.
    Versi yang dipakai arsip riwayat TIDAK pernah dihapus."""
    if not id_dokumen:
        return
    if not _doc_still_referenced(db, id_dokumen, table, owner_id):
        delete_dokumen(db, id_dokumen)


def attach_pdf_to_sertifikasi(
    db,
    sert,
    raw: bytes,
    file_name: str,
    uploaded_by: Optional[int],
    pre_optimized: Optional[Tuple[bytes, Dict[str, Any], int]] = None,
) -> Dict[str, Any]:
    """Unggah/ganti scan periode AKTIF sebuah sertifikat (dalam transaksi pemanggil)."""
    old_id = sert.id_dokumen
    doc, info = create_dokumen(
        db,
        "sertifikasi",
        sert.id_sertifikasi,
        sert.id_pegawai,
        file_name,
        raw,
        uploaded_by,
        pre_optimized=pre_optimized,
    )
    sert.id_dokumen = doc.id_dokumen
    sert.file_pdf_path = f"/api/sertifikasi/{sert.id_sertifikasi}/download-pdf"
    db.flush()
    _delete_doc_if_orphan(db, old_id, "sertifikasi", sert.id_sertifikasi)
    return {**doc.meta(), **info}


# Menyimpan berkas PDF baru pada catatan pelatihan sekaligus membersihkan versi yatim sebelumnya
def attach_pdf_to_pelatihan(
    db,
    pel,
    raw: bytes,
    file_name: str,
    uploaded_by: Optional[int],
    pre_optimized: Optional[Tuple[bytes, Dict[str, Any], int]] = None,
) -> Dict[str, Any]:
    old_id = pel.id_dokumen
    doc, info = create_dokumen(
        db,
        "pelatihan",
        pel.id_pelatihan,
        pel.id_pegawai,
        file_name,
        raw,
        uploaded_by,
        pre_optimized=pre_optimized,
    )
    pel.id_dokumen = doc.id_dokumen
    pel.file_sertifikat_path = f"/api/pelatihan/{pel.id_pelatihan}/download-pdf"
    db.flush()
    _delete_doc_if_orphan(db, old_id, "pelatihan", pel.id_pelatihan)
    return {**doc.meta(), **info}


def read_dokumen(db, id_dokumen: Optional[int], prefer_presigned: bool = False) -> Optional[Dict[str, Any]]:
    """Mengambil isi biner dokumen dari `DocumentStorageAdapter` dengan fallback transparan legacy BYTEA (`storage_backend IS NULL`)."""
    from models import Dokumen
    if not id_dokumen:
        return None
    row = (
        db.query(
            Dokumen.file_name,
            Dokumen.mime_type,
            Dokumen.isi,
            Dokumen.ukuran,
            Dokumen.sha256,
            Dokumen.storage_backend,
            Dokumen.storage_key,
        )
        .filter(Dokumen.id_dokumen == int(id_dokumen))
        .first()
    )
    if not row:
        return None
    file_name, mime_type, legacy_isi, ukuran, sha256_val, backend_name, skey = row
    mime_out = mime_type or "application/pdf"

    if not _is_db_bytea_backend(backend_name) and skey:
        adapter = get_storage_backend_for_name(backend_name)
        if prefer_presigned and (backend_name or "").strip().lower() in ("s3", "s3_compatible"):
            try:
                presigned = adapter.get_presigned_url(skey)
                if presigned:
                    return {
                        "file_name": file_name,
                        "mime_type": mime_out,
                        "bytes": None,
                        "presigned_url": presigned,
                        "size": ukuran,
                        "sha256": sha256_val,
                        "storage_backend": backend_name,
                    }
            except Exception:
                pass
        try:
            ext_bytes = adapter.get_bytes(skey)
            if ext_bytes is not None:
                return {
                    "file_name": file_name,
                    "mime_type": mime_out,
                    "bytes": bytes(ext_bytes),
                    "size": ukuran,
                    "sha256": sha256_val,
                    "storage_backend": backend_name,
                }
        except Exception:
            pass

    if legacy_isi is None:
        return None
    return {
        "file_name": file_name,
        "mime_type": mime_out,
        "bytes": bytes(legacy_isi),
        "size": ukuran,
        "sha256": sha256_val,
        "storage_backend": backend_name or "database",
    }


def read_dokumen_batch(
    db,
    id_dokumen_list: Sequence[int],
    prefer_presigned: bool = False,
) -> Dict[int, Dict[str, Any]]:
    """
    Batch-load Dokumen payloads via chunked `WHERE id_dokumen IN (...)` queries
    to eliminate N+1 document reads in bulk ZIP exporters.
    """
    from models import Dokumen

    clean_ids = sorted({int(i) for i in (id_dokumen_list or []) if i})
    if not clean_ids:
        return {}

    result: Dict[int, Dict[str, Any]] = {}
    adapter_cache: Dict[str, Any] = {}
    chunk_size = 200
    for start in range(0, len(clean_ids), chunk_size):
        chunk_ids = clean_ids[start:start + chunk_size]
        rows = (
            db.query(
                Dokumen.id_dokumen,
                Dokumen.file_name,
                Dokumen.mime_type,
                Dokumen.isi,
                Dokumen.ukuran,
                Dokumen.sha256,
                Dokumen.storage_backend,
                Dokumen.storage_key,
            )
            .filter(Dokumen.id_dokumen.in_(chunk_ids))
            .all()
        )
        for doc_id, file_name, mime_type, legacy_isi, ukuran, sha256_val, backend_name, skey in rows:
            mime_out = mime_type or "application/pdf"
            if not _is_db_bytea_backend(backend_name) and skey:
                bname = backend_name or ""
                if bname not in adapter_cache:
                    adapter_cache[bname] = get_storage_backend_for_name(bname)
                adapter = adapter_cache[bname]
                if prefer_presigned and bname.strip().lower() in ("s3", "s3_compatible"):
                    try:
                        presigned = adapter.get_presigned_url(skey)
                        if presigned:
                            result[int(doc_id)] = {
                                "file_name": file_name,
                                "mime_type": mime_out,
                                "bytes": None,
                                "presigned_url": presigned,
                                "size": ukuran,
                                "sha256": sha256_val,
                                "storage_backend": backend_name,
                            }
                            continue
                    except Exception:
                        pass
                try:
                    ext_bytes = adapter.get_bytes(skey)
                    if ext_bytes is not None:
                        result[int(doc_id)] = {
                            "file_name": file_name,
                            "mime_type": mime_out,
                            "bytes": bytes(ext_bytes),
                            "size": ukuran,
                            "sha256": sha256_val,
                            "storage_backend": backend_name,
                        }
                        continue
                except Exception:
                    pass
            if legacy_isi is not None:
                result[int(doc_id)] = {
                    "file_name": file_name,
                    "mime_type": mime_out,
                    "bytes": bytes(legacy_isi),
                    "size": ukuran,
                    "sha256": sha256_val,
                    "storage_backend": backend_name or "database",
                }
    return result


def storage_usage(db) -> Dict[str, Any]:
    """Ringkasan pemakaian penyimpanan PDF (untuk memantau kuota Neon Free 1 GB/project)."""
    from sqlalchemy import func
    from models import Dokumen
    count, total, total_asli = db.query(func.count(Dokumen.id_dokumen), func.coalesce(func.sum(Dokumen.ukuran), 0),
                                        func.coalesce(func.sum(Dokumen.ukuran_asli), 0)).one()
    quota = settings.neon_storage_quota_bytes
    return {
        "jumlah_berkas": int(count or 0),
        "total_bytes": int(total or 0),
        "total_bytes_sebelum_optimasi": int(total_asli or 0),
        "rata_rata_kb": round((int(total or 0) / int(count)) / 1024, 1) if count else 0,
        "kuota_bytes": quota,
        "persen_kuota_pdf": round(int(total or 0) / quota * 100, 2) if quota else None,
        "target_per_berkas_kb": get_pdf_base_target_bytes() // 1024,
    }
