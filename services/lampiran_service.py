# ============================================================================
# KATEGORI        : BACKEND SERVICE - ARSIP LAMPIRAN KEGIATAN (SUBFOLDER FTP)
# FUNGSI          : CRUD terpaginasi, unggah PDF aman + kompresi adaptif via
#                   dokumen_service, deduplikasi per subfolder_ftp, lookup
#                   kontekstual by-subfolder, soft-delete kepatuhan, & audit log.
# CARI            : [CARI: lampiran kegiatan, subfolder_ftp, upload_lampiran, list_lampiran, get_lampiran_by_subfolder]
# TITIK UBAH UTAMA: list_lampiran, get_lampiran_by_subfolder, upload_lampiran, get_lampiran_pdf, soft_delete_lampiran
# ============================================================================

from __future__ import annotations

import hashlib
import os
import re
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException, status
from sqlalchemy import and_, func, or_
from sqlalchemy.orm import Session

from config.timeutil import now_utc_naive, today_wib
from models.lampiran_kegiatan import LampiranKegiatan
from services.audit_service import record_audit
from services.dokumen_service import (
    _import_pymupdf,
    create_dokumen,
    prepare_pdf_for_storage,
    read_dokumen,
)
from services.upload_security import (
    DEFAULT_MAX_UPLOAD_BYTES,
    UploadTooLargeError,
    UploadValidationError,
    raise_http_for_upload_error,
    validate_pdf_upload_bytes,
)


_DISALLOWED_LAMPIRAN_KATEGORI_EXACT = {
    "pelatihan",
    "pelatihan (tanpa master)",
    "sertifikasi",
    "sertifikasi (tanpa master)",
    "dokumen eksternal",
    "dokumen eksternal/arsip",
    "dokumen eksternal / arsip",
    "sertifikat",
    "sertifikat eksternal",
    "riwayat sertifikasi",
}


def is_disallowed_lampiran_kategori(kategori_lampiran: Optional[str]) -> bool:
    """Deteksi kategori sertifikat/error impor yang tidak boleh masuk ke arsip lampiran."""
    norm = re.sub(r"\s+", " ", str(kategori_lampiran or "")).strip().lower()
    if not norm:
        return False
    if norm in _DISALLOWED_LAMPIRAN_KATEGORI_EXACT:
        return True
    if norm.startswith("error excel"):
        return True
    return False


def validate_lampiran_upload_metadata(
    *,
    kategori_lampiran: Optional[str],
    tahun: Optional[int],
) -> None:
    """Tolak kategori sertifikat/error-impor serta tahun masa berlaku masa depan yang nyasar."""
    if is_disallowed_lampiran_kategori(kategori_lampiran):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=(
                f"Kategori '{kategori_lampiran}' merupakan kategori sertifikat/error impor "
                "dan tidak boleh dimasukkan ke arsip lampiran kegiatan."
            ),
        )
    if tahun is not None:
        max_year = today_wib().year + 1
        if int(tahun) > max_year:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=(
                    f"Tahun lampiran ({tahun}) melebihi batas wajar ({max_year}); "
                    "pastikan tidak salah membaca tanggal kedaluwarsa sertifikat."
                ),
            )


def _clean_filename(raw_name: Optional[str]) -> str:
    base = os.path.basename(str(raw_name or "").replace("\\", "/")).strip()
    if not base:
        base = "lampiran.pdf"
    if len(base) > 255:
        stem, ext = os.path.splitext(base)
        base = stem[: max(1, 255 - len(ext))] + ext
    return base


def _count_pdf_pages(raw: bytes) -> Optional[int]:
    pymupdf = _import_pymupdf()
    if pymupdf is None:
        return None
    try:
        doc = pymupdf.open(stream=raw, filetype="pdf")
        pages = int(doc.page_count or 0)
        doc.close()
        return pages if pages > 0 else None
    except Exception:
        return None


def _parse_optional_year(val: Any) -> Optional[int]:
    if val is None or str(val).strip() == "":
        return None
    try:
        yr = int(str(val).strip())
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Tahun harus berupa angka 4 digit.") from exc
    if yr < 1980 or yr > 2100:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Rentang tahun lampiran harus 1980–2100.")
    return yr


def list_lampiran(
    db: Session,
    *,
    q: str = "",
    subfolder_ftp: str = "",
    kategori_lampiran: str = "",
    tahun: Optional[int] = None,
    page: int = 1,
    limit: int = 50,
) -> Dict[str, Any]:
    """Daftar arsip lampiran kegiatan aktif (soft-delete aware) berpaginasi."""
    base_query = db.query(LampiranKegiatan).filter(LampiranKegiatan.deleted_at.is_(None))
    query = base_query

    if q and q.strip():
        term = f"%{q.strip()}%"
        query = query.filter(
            or_(
                LampiranKegiatan.nama_file_asli.ilike(term),
                LampiranKegiatan.subfolder_ftp.ilike(term),
                LampiranKegiatan.kategori_lampiran.ilike(term),
                LampiranKegiatan.keterangan.ilike(term),
                LampiranKegiatan.path_ftp_asli.ilike(term),
            )
        )

    if subfolder_ftp and subfolder_ftp.strip():
        query = query.filter(func.lower(LampiranKegiatan.subfolder_ftp) == subfolder_ftp.strip().lower())

    if kategori_lampiran and kategori_lampiran.strip():
        query = query.filter(func.lower(LampiranKegiatan.kategori_lampiran) == kategori_lampiran.strip().lower())

    if tahun is not None:
        query = query.filter(LampiranKegiatan.tahun == int(tahun))

    total = query.count()
    eff_limit = max(1, min(200, int(limit or 50)))
    eff_page = max(1, int(page or 1))
    total_pages = max(1, (total + eff_limit - 1) // eff_limit) if total else 1
    if eff_page > total_pages:
        eff_page = total_pages
    offset = (eff_page - 1) * eff_limit

    rows = (
        query.order_by(LampiranKegiatan.tahun.desc().nullslast(), LampiranKegiatan.id_lampiran.desc())
        .offset(offset)
        .limit(eff_limit)
        .all()
    )
    items = [r.to_dict() for r in rows]

    kpi_row = (
        db.query(
            func.count(LampiranKegiatan.id_lampiran),
            func.count(func.distinct(LampiranKegiatan.subfolder_ftp)),
            func.count(func.distinct(LampiranKegiatan.kategori_lampiran)),
        )
        .filter(LampiranKegiatan.deleted_at.is_(None))
        .one()
    )
    opt_rows = (
        db.query(
            LampiranKegiatan.subfolder_ftp,
            LampiranKegiatan.kategori_lampiran,
            LampiranKegiatan.tahun,
        )
        .filter(LampiranKegiatan.deleted_at.is_(None))
        .distinct()
        .all()
    )

    return {
        "status": "ok",
        "items": items,
        "data": items,
        "total": total,
        "page": eff_page,
        "limit": eff_limit,
        "pages": total_pages,
        "kpi": {
            "total_lampiran": int(kpi_row[0] or 0),
            "total_subfolder": int(kpi_row[1] or 0),
            "total_kategori": int(kpi_row[2] or 0),
        },
        "filter_options": {
            "subfolder_ftp": sorted({r[0] for r in opt_rows if r[0]}),
            "kategori_lampiran": sorted({r[1] for r in opt_rows if r[1]}),
            "tahun": sorted({int(r[2]) for r in opt_rows if r[2] is not None}, reverse=True),
        },
    }


def get_lampiran_by_subfolder(
    db: Session,
    *,
    subfolder_ftp: str = "",
    subfolders: str = "",
    limit: int = 100,
) -> Dict[str, Any]:
    """Lookup lampiran berdasarkan satu subfolder_ftp atau batch hitungan koma-separated."""
    if subfolders and subfolders.strip():
        requested = []
        seen = set()
        for part in subfolders.split(","):
            clean = part.strip()
            if clean and clean.lower() not in seen:
                seen.add(clean.lower())
                requested.append(clean)
            if len(requested) >= 200:
                break
        if not requested:
            return {"status": "ok", "counts": {}}
        lower_keys = [s.lower() for s in requested]
        grouped = (
            db.query(
                func.lower(LampiranKegiatan.subfolder_ftp),
                func.count(LampiranKegiatan.id_lampiran),
            )
            .filter(
                LampiranKegiatan.deleted_at.is_(None),
                func.lower(LampiranKegiatan.subfolder_ftp).in_(lower_keys),
            )
            .group_by(func.lower(LampiranKegiatan.subfolder_ftp))
            .all()
        )
        count_map = {str(k): int(cnt or 0) for k, cnt in grouped if k}
        return {
            "status": "ok",
            "counts": {orig: count_map.get(orig.lower(), 0) for orig in requested},
        }

    clean_sub = (subfolder_ftp or "").strip()
    if not clean_sub:
        return {"status": "ok", "subfolder_ftp": "", "total": 0, "data": []}

    eff_limit = max(1, min(200, int(limit or 100)))
    base_q = db.query(LampiranKegiatan).filter(
        LampiranKegiatan.deleted_at.is_(None),
        func.lower(LampiranKegiatan.subfolder_ftp) == clean_sub.lower(),
    )
    total = base_q.count()
    rows = base_q.order_by(LampiranKegiatan.tahun.desc().nullslast(), LampiranKegiatan.id_lampiran.asc()).limit(eff_limit).all()
    return {
        "status": "ok",
        "subfolder_ftp": clean_sub,
        "total": total,
        "data": [r.to_dict() for r in rows],
    }


def upload_lampiran(
    db: Session,
    *,
    raw_bytes: bytes,
    filename: str,
    subfolder_ftp: str,
    kategori_lampiran: Optional[str] = None,
    path_ftp_asli: Optional[str] = None,
    tahun: Any = None,
    keterangan: Optional[str] = None,
    jumlah_halaman: Optional[int] = None,
    current_user: Optional[Dict[str, Any]] = None,
    request: Any = None,
    pre_optimized: Optional[Tuple[bytes, Dict[str, Any], int]] = None,
    source_sha256: Optional[str] = None,
    max_raw_bytes: int = DEFAULT_MAX_UPLOAD_BYTES,
    on_duplicate: str = "error",
) -> Dict[str, Any]:
    """Validasi, deduplikasi, simpan PDF via dokumen_service, & catat AuditLog."""
    clean_sub = (subfolder_ftp or "").strip()
    if not clean_sub:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="subfolder_ftp wajib diisi.")
    clean_sub = clean_sub[:150]

    clean_fn = _clean_filename(filename)
    clean_kat = (kategori_lampiran or "").strip()[:120] or None
    clean_path = (path_ftp_asli or "").strip()[:500] or None
    clean_ket = (keterangan or "").strip() or None
    parsed_tahun = _parse_optional_year(tahun)
    validate_lampiran_upload_metadata(kategori_lampiran=clean_kat, tahun=parsed_tahun)

    if not raw_bytes:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Berkas PDF lampiran tidak boleh kosong.")

    if pre_optimized is None:
        try:
            raw_bytes = validate_pdf_upload_bytes(raw_bytes, max_bytes=max_raw_bytes)
        except (UploadTooLargeError, UploadValidationError) as exc:
            raise_http_for_upload_error(exc)

    file_sha = (source_sha256 or "").strip().lower() or hashlib.sha256(raw_bytes).hexdigest()

    existing = (
        db.query(LampiranKegiatan)
        .filter(
            LampiranKegiatan.deleted_at.is_(None),
            func.lower(LampiranKegiatan.subfolder_ftp) == clean_sub.lower(),
            or_(
                LampiranKegiatan.sha256 == file_sha,
                func.lower(LampiranKegiatan.nama_file_asli) == clean_fn.lower(),
            ),
        )
        .first()
    )
    if existing is not None:
        if on_duplicate == "skip":
            return {"status": "skipped_duplicate", "duplicate": True, "data": existing.to_dict()}
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Lampiran '{clean_fn}' atau berkas identik sudah terdaftar di folder '{clean_sub}'.",
        )

    pages = int(jumlah_halaman) if jumlah_halaman is not None else _count_pdf_pages(raw_bytes)
    # Jalankan optimasi CPU-heavy di luar penulisan DB / lock transaksi.
    pre_opt = pre_optimized if pre_optimized is not None else prepare_pdf_for_storage(raw_bytes, optimize=True)

    actor_id = current_user.get("id_user") if isinstance(current_user, dict) else None
    row = LampiranKegiatan(
        nama_file_asli=clean_fn,
        kategori_lampiran=clean_kat,
        subfolder_ftp=clean_sub,
        path_ftp_asli=clean_path,
        tahun=parsed_tahun,
        jumlah_halaman=pages,
        keterangan=clean_ket,
        sha256=file_sha,
        created_at=now_utc_naive(),
        updated_at=now_utc_naive(),
    )
    db.add(row)
    db.flush()

    doc, _ = create_dokumen(
        db=db,
        kategori="lampiran_kegiatan",
        ref_id=row.id_lampiran,
        id_pegawai=None,
        file_name=clean_fn,
        raw=pre_opt[0],
        uploaded_by=actor_id,
        optimize=False,
        pre_optimized=pre_opt,
    )
    row.id_dokumen = doc.id_dokumen
    db.flush()

    record_audit(
        aksi="UNGGAH_LAMPIRAN_KEGIATAN",
        entitas="lampiran_kegiatan",
        entitas_id=str(row.id_lampiran),
        rincian=f"Unggah lampiran '{clean_fn}' pada folder '{clean_sub}' (dokumen #{doc.id_dokumen})",
        user=current_user,
        request=request,
        db=db,
    )
    db.commit()
    db.refresh(row)
    return {
        "status": "ok",
        "duplicate": False,
        "data": row.to_dict(),
        "dokumen": doc.meta(),
    }


def get_lampiran_pdf(db: Session, id_lampiran: int) -> Tuple[Optional[bytes], str, str, Optional[str]]:
    """Ambil payload biner (atau presigned URL) PDF lampiran kegiatan."""
    row = (
        db.query(LampiranKegiatan)
        .filter(
            LampiranKegiatan.id_lampiran == int(id_lampiran),
            LampiranKegiatan.deleted_at.is_(None),
        )
        .first()
    )
    if not row or not row.id_dokumen:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Berkas lampiran kegiatan tidak ditemukan.")

    doc_res = read_dokumen(db, row.id_dokumen, prefer_presigned=True)
    if not doc_res:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Konten PDF lampiran tidak ditemukan di storage.")

    return (
        doc_res.get("bytes"),
        doc_res.get("mime_type") or "application/pdf",
        row.nama_file_asli or doc_res.get("file_name") or f"lampiran_{row.id_lampiran}.pdf",
        doc_res.get("presigned_url"),
    )


def soft_delete_lampiran(
    db: Session,
    id_lampiran: int,
    *,
    current_user: Optional[Dict[str, Any]] = None,
    request: Any = None,
) -> Dict[str, Any]:
    """Soft-delete kepatuhan untuk arsip lampiran kegiatan beserta audit log."""
    row = (
        db.query(LampiranKegiatan)
        .filter(
            LampiranKegiatan.id_lampiran == int(id_lampiran),
            LampiranKegiatan.deleted_at.is_(None),
        )
        .first()
    )
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Lampiran kegiatan tidak ditemukan.")

    row.deleted_at = now_utc_naive()
    row.updated_at = now_utc_naive()
    record_audit(
        aksi="HAPUS_LAMPIRAN_KEGIATAN",
        entitas="lampiran_kegiatan",
        entitas_id=str(row.id_lampiran),
        rincian=f"Soft-delete lampiran '{row.nama_file_asli}' pada folder '{row.subfolder_ftp}'",
        user=current_user,
        request=request,
        db=db,
    )
    db.commit()
    return {"status": "ok", "id_lampiran": int(id_lampiran), "deleted": True}
