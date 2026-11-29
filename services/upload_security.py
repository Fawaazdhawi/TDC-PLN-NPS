# ============================================================================
# KATEGORI        : BACKEND CORE [LOCKED] - KEAMANAN UNGGAHAN STREAM & MEDIA
# FUNGSI          : Pembacaan upload chunk 64 KB (cap HTTP 413), validasi magic
#                   bytes PDF/gambar/spreadsheet, guard anti-ZIP-bomb XLSX,
#                   validasi dekode Pillow, serta guard MediaBox/DPI PyMuPDF.
# CARI            : [CARI: batas upload, validasi upload, magic bytes, zip bomb, mediabox PDF, 413]
# TITIK UBAH UTAMA: read_upload_bytes_sync, read_upload_bytes_async, validate_pdf_upload_bytes, validate_image_magic_and_decode, validate_spreadsheet_bytes, validate_pdf_mediabox_for_render
# ============================================================================

"""
Centralized Upload Security Guards (Wave 5).
Provides:
- 64 KB chunked upload reading rejecting oversized payloads BEFORE full RAM load (HTTP 413).
- Magic-byte verification for PDF, images (JPEG/PNG/WEBP), and spreadsheets (XLSX/XLS/CSV).
- Anti-ZIP-bomb decompression size, entry count, and ratio validation for XLSX uploads.
- PDF MediaBox / rendered pixel-budget guards before high-DPI PyMuPDF rendering.
"""
from __future__ import annotations

import io
import zipfile
from typing import Iterable, Optional, Sequence, Tuple

from fastapi import HTTPException, UploadFile
from PIL import Image, UnidentifiedImageError

CHUNK_SIZE_BYTES = 64 * 1024
DEFAULT_MAX_UPLOAD_BYTES = 4 * 1024 * 1024
MAX_IMAGE_UPLOAD_BYTES = 5 * 1024 * 1024
MAX_IMAGE_PIXELS = 25_000_000
MAX_IMAGE_DIMENSION = 10_000

MAX_XLSX_UNCOMPRESSED_BYTES = 32 * 1024 * 1024
MAX_XLSX_ENTRY_UNCOMPRESSED_BYTES = 20 * 1024 * 1024
MAX_XLSX_ENTRIES = 200
MAX_XLSX_DECOMPRESSION_RATIO = 100.0
MIN_RATIO_CHECK_UNCOMPRESSED_BYTES = 128 * 1024

MAX_PDF_MEDIABOX_PT = 5_000.0
MAX_PDF_RENDER_DIM_PX = 10_000
MAX_PDF_RENDER_PIXELS = 25_000_000
MAX_PDF_RENDER_PAGES = 30

# Align Pillow process-wide decompression bomb limit
Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS

_ZIP_MAGIC = b"PK\x03\x04"
_XLS_OLE_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
_JPEG_MAGIC = b"\xff\xd8\xff"
_PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


class UploadTooLargeError(ValueError):
    """Raised when an upload or decompressed payload exceeds allowed size limits."""


class UploadValidationError(ValueError):
    """Raised when uploaded bytes fail magic-byte or structural validation."""


def _human_mb(num_bytes: int) -> str:
    mb = num_bytes / (1024 * 1024)
    if mb.is_integer():
        return f"{int(mb)} MB"
    return f"{mb:.1f} MB"


def _read_stream_chunked_sync(
    file_obj,
    max_bytes: int,
    chunk_size: int = CHUNK_SIZE_BYTES,
) -> bytes:
    """Read a synchronous binary stream in fixed 64 KB chunks without buffering > max_bytes."""
    if hasattr(file_obj, "seekable"):
        try:
            if file_obj.seekable():
                file_obj.seek(0)
        except Exception:
            pass
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = file_obj.read(chunk_size)
        if not chunk:
            break
        if isinstance(chunk, str):
            chunk = chunk.encode("utf-8")
        total += len(chunk)
        if total > max_bytes:
            raise HTTPException(
                status_code=413,
                detail=f"Ukuran file melebihi batas maksimal {_human_mb(max_bytes)}.",
            )
        chunks.append(chunk)
    return b"".join(chunks)


def read_upload_bytes_sync(
    upload_file: UploadFile,
    max_bytes: int = DEFAULT_MAX_UPLOAD_BYTES,
    chunk_size: int = CHUNK_SIZE_BYTES,
) -> bytes:
    """
    Read a FastAPI UploadFile synchronously in 64 KB chunks inside a `def` endpoint
    or threadpool worker, immediately aborting with HTTP 413 if `max_bytes` is exceeded.
    """
    if upload_file is None or not hasattr(upload_file, "file"):
        raise HTTPException(status_code=400, detail="File upload tidak ditemukan.")
    return _read_stream_chunked_sync(upload_file.file, max_bytes=max_bytes, chunk_size=chunk_size)


async def read_upload_bytes_async(
    upload_file: UploadFile,
    max_bytes: int = DEFAULT_MAX_UPLOAD_BYTES,
    chunk_size: int = CHUNK_SIZE_BYTES,
) -> bytes:
    """
    Read a FastAPI UploadFile asynchronously in 64 KB chunks, immediately aborting
    with HTTP 413 before buffering oversized payloads into RAM.
    """
    if upload_file is None:
        raise HTTPException(status_code=400, detail="File upload tidak ditemukan.")
    try:
        await upload_file.seek(0)
    except Exception:
        pass
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await upload_file.read(chunk_size)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise HTTPException(
                status_code=413,
                detail=f"Ukuran file melebihi batas maksimal {_human_mb(max_bytes)}.",
            )
        chunks.append(chunk)
    return b"".join(chunks)


def validate_pdf_magic(raw: bytes) -> None:
    """Verify PDF magic header `%PDF-` (allowing optional UTF-8 BOM / leading ASCII whitespace)."""
    if not raw:
        raise UploadValidationError("File PDF kosong.")
    head = raw[:128].lstrip(b"\xef\xbb\xbf \t\r\n")
    if not head.startswith(b"%PDF-"):
        raise UploadValidationError("File tidak valid: magic bytes bukan PDF (%PDF-).")


def validate_pdf_upload_bytes(
    raw: bytes,
    max_bytes: int = DEFAULT_MAX_UPLOAD_BYTES,
) -> bytes:
    """Validate non-empty PDF payload size and `%PDF-` magic header."""
    if not raw:
        raise UploadValidationError("File PDF kosong.")
    if len(raw) > max_bytes:
        raise UploadTooLargeError(
            f"Ukuran file PDF ({len(raw)} bytes) melebihi batas {_human_mb(max_bytes)}."
        )
    validate_pdf_magic(raw)
    return raw


def detect_image_mime(raw: bytes) -> str:
    """Verify magic bytes for JPEG, PNG, or WEBP and return canonical MIME type."""
    if not raw or len(raw) < 12:
        raise UploadValidationError("File gambar kosong atau rusak.")
    if raw.startswith(_JPEG_MAGIC):
        return "image/jpeg"
    if raw.startswith(_PNG_MAGIC):
        return "image/png"
    if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return "image/webp"
    raise UploadValidationError("Format gambar tidak valid (hanya JPEG, PNG, atau WEBP).")


def validate_image_magic_and_decode(
    raw: bytes,
    allowed_mimes: Sequence[str] = ("image/jpeg", "image/png", "image/webp"),
    max_bytes: int = MAX_IMAGE_UPLOAD_BYTES,
    max_pixels: int = MAX_IMAGE_PIXELS,
    max_dimension: int = MAX_IMAGE_DIMENSION,
) -> Tuple[str, Tuple[int, int]]:
    """
    Validate magic bytes, byte size, pixel bomb bounds, and decode integrity via Pillow.
    Returns (mime_type, (width, height)).
    """
    if not raw:
        raise UploadValidationError("File gambar kosong.")
    if len(raw) > max_bytes:
        raise UploadTooLargeError(
            f"Ukuran gambar melebihi batas maksimal {_human_mb(max_bytes)}."
        )
    mime = detect_image_mime(raw)
    if allowed_mimes and mime not in allowed_mimes:
        raise UploadValidationError(f"Format gambar {mime} tidak diizinkan.")
    try:
        with Image.open(io.BytesIO(raw)) as img:
            w, h = img.size
            if w <= 0 or h <= 0:
                raise UploadValidationError("Dimensi gambar tidak valid.")
            if w > max_dimension or h > max_dimension or (w * h) > max_pixels:
                raise UploadValidationError(
                    f"Resolusi gambar ({w}x{h}) terlalu besar; batas aman {max_dimension}px / {max_pixels:,} piksel."
                )
            img.verify()
        with Image.open(io.BytesIO(raw)) as img_dec:
            img_dec.load()
            w, h = img_dec.size
        return mime, (w, h)
    except Image.DecompressionBombError as exc:
        raise UploadTooLargeError("Gambar terdeteksi sebagai decompression bomb.") from exc
    except (UnidentifiedImageError, OSError) as exc:
        raise UploadValidationError("File gambar korup atau tidak dapat dibaca.") from exc


def validate_xlsx_zip_bomb(
    raw: bytes,
    max_uncompressed_bytes: int = MAX_XLSX_UNCOMPRESSED_BYTES,
    max_entry_bytes: int = MAX_XLSX_ENTRY_UNCOMPRESSED_BYTES,
    max_entries: int = MAX_XLSX_ENTRIES,
    max_ratio: float = MAX_XLSX_DECOMPRESSION_RATIO,
) -> None:
    """
    Inspect ZIP headers of an `.xlsx` payload without extracting to memory,
    rejecting zip-bombs by entry count, uncompressed bytes, and compression ratio.
    """
    if not raw.startswith(_ZIP_MAGIC):
        raise UploadValidationError("File Excel (.xlsx) tidak valid (magic bytes bukan ZIP/OOXML).")
    try:
        with zipfile.ZipFile(io.BytesIO(raw), "r") as zf:
            infos = zf.infolist()
            if not infos:
                raise UploadValidationError("Arsip XLSX kosong.")
            if len(infos) > max_entries:
                raise UploadTooLargeError(
                    f"Jumlah entry dalam XLSX ({len(infos)}) melebihi batas {max_entries}."
                )
            total_uncompressed = 0
            for info in infos:
                if info.file_size > max_entry_bytes:
                    raise UploadTooLargeError(
                        f"Ukuran entry XLSX melebihi batas aman ({info.file_size} bytes)."
                    )
                total_uncompressed += max(0, int(info.file_size))
                if total_uncompressed > max_uncompressed_bytes:
                    raise UploadTooLargeError(
                        f"Total ukuran dekompresi XLSX melebihi batas aman {_human_mb(max_uncompressed_bytes)}."
                    )
            compressed_size = max(1, len(raw))
            if total_uncompressed > MIN_RATIO_CHECK_UNCOMPRESSED_BYTES:
                ratio = total_uncompressed / float(compressed_size)
                if ratio > max_ratio:
                    raise UploadTooLargeError(
                        f"Rasio kompresi XLSX tidak wajar ({ratio:.1f}x > {max_ratio:.0f}x)."
                    )
    except zipfile.BadZipFile as exc:
        raise UploadValidationError("File Excel (.xlsx) korup atau bukan arsip OOXML yang valid.") from exc


def validate_spreadsheet_bytes(
    raw: bytes,
    filename: str = "",
    allowed_kinds: Iterable[str] = ("xlsx", "xls", "csv"),
    max_bytes: int = DEFAULT_MAX_UPLOAD_BYTES,
) -> str:
    """
    Validate spreadsheet upload magic bytes and anti-ZIP-bomb invariants.
    Returns detected canonical type: `'xlsx'`, `'xls'`, or `'csv'`.
    """
    if not raw:
        raise UploadValidationError("File spreadsheet kosong.")
    if len(raw) > max_bytes:
        raise UploadTooLargeError(
            f"Ukuran file melebihi batas maksimal {_human_mb(max_bytes)}."
        )

    allowed = {k.lower().lstrip(".") for k in allowed_kinds}
    ext = filename.rsplit(".", 1)[-1].lower() if "." in (filename or "") else ""

    if raw.startswith(_ZIP_MAGIC):
        if "xlsx" not in allowed:
            raise UploadValidationError("Format XLSX tidak diizinkan pada endpoint ini.")
        validate_xlsx_zip_bomb(raw)
        return "xlsx"

    if raw.startswith(_XLS_OLE_MAGIC):
        if "xls" not in allowed:
            raise UploadValidationError("Format XLS lawas tidak diizinkan; gunakan XLSX atau CSV.")
        return "xls"

    # Non-ZIP / non-OLE binary headers must never silently masquerade as CSV
    head_l = raw[:64].lstrip(b"\xef\xbb\xbf \t\r\n")
    if head_l.startswith(b"%PDF-") or raw.startswith(_PNG_MAGIC) or raw.startswith(_JPEG_MAGIC):
        raise UploadValidationError("File bukan spreadsheet (terdeteksi PDF/gambar).")
    if b"\x00" in raw[:4096]:
        raise UploadValidationError("File mengandung byte biner dan bukan spreadsheet CSV/XLSX yang valid.")

    if "csv" in allowed and (ext in ("", "csv", "txt") or ext not in ("xlsx", "xls")):
        if ext in ("xlsx", "xlsm") and "xlsx" in allowed:
            raise UploadValidationError("Ekstensi .xlsx tidak cocok dengan magic bytes file.")
        return "csv"

    raise UploadValidationError("Format file tidak valid. Gunakan .xlsx, .xls, atau .csv yang valid.")


def validate_pdf_mediabox_for_render(
    doc,
    dpi: int = 300,
    page_index: int = 0,
    max_pages: int = MAX_PDF_RENDER_PAGES,
    max_mediabox_pt: float = MAX_PDF_MEDIABOX_PT,
    max_dim_px: int = MAX_PDF_RENDER_DIM_PX,
    max_pixels: int = MAX_PDF_RENDER_PIXELS,
) -> Tuple[int, int]:
    """
    Validate PyMuPDF document page count, MediaBox dimensions, and projected pixel count
    BEFORE invoking `page.get_pixmap(dpi=...)` so huge PDF canvases cannot exhaust RAM.
    Returns projected `(width_px, height_px)`.
    """
    page_count = len(doc)
    if page_count <= 0:
        raise UploadValidationError("Dokumen PDF tidak memiliki halaman.")
    if page_count > max_pages:
        raise UploadTooLargeError(
            f"Jumlah halaman PDF ({page_count}) melebihi batas maksimal ({max_pages})."
        )
    if page_index < 0 or page_index >= page_count:
        raise UploadValidationError("Indeks halaman PDF tidak ditemukan.")

    page = doc[page_index]
    rect = page.mediabox if hasattr(page, "mediabox") and page.mediabox else page.rect
    w_pt = float(abs(rect.width))
    h_pt = float(abs(rect.height))
    if w_pt <= 0 or h_pt <= 0:
        raise UploadValidationError("Ukuran MediaBox halaman PDF tidak valid.")
    if w_pt > max_mediabox_pt or h_pt > max_mediabox_pt:
        raise UploadTooLargeError(
            f"Ukuran halaman PDF ({w_pt:.0f}x{h_pt:.0f} pt) melebihi batas aman {max_mediabox_pt:.0f} pt."
        )

    scale = max(1, int(dpi)) / 72.0
    px_w = int(round(w_pt * scale))
    px_h = int(round(h_pt * scale))
    if px_w > max_dim_px or px_h > max_dim_px or (px_w * px_h) > max_pixels:
        raise UploadTooLargeError(
            f"Proyeksi render PDF pada {dpi} DPI ({px_w}x{px_h} px) melebihi batas memori aman."
        )
    return px_w, px_h


def raise_http_for_upload_error(exc: Exception) -> None:
    """Convert internal upload validation/size errors into proper HTTP status codes."""
    if isinstance(exc, HTTPException):
        raise exc
    if isinstance(exc, UploadTooLargeError):
        raise HTTPException(status_code=413, detail=str(exc))
    if isinstance(exc, ValueError):
        raise HTTPException(status_code=400, detail=str(exc))
    raise HTTPException(status_code=400, detail=f"Gagal memvalidasi file upload: {exc}")
