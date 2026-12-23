# ============================================================================
# KATEGORI        : BACKEND SERVICE - MEDIA PORTAL, RUANGAN & SLIDESHOW
# FUNGSI          : Validasi Pillow verify() & video magic bytes, kompresi gambar
#                   (1600px) & optimasi video ffmpeg (+faststart + poster JPEG),
#                   penyimpanan pointer/biner via DocumentStorageAdapter (DB /
#                   NAS / S3), HTTP Range 206 Partial Content, & GC media orphan.
# CARI            : [CARI: media portal, upload video, range 206, slideshow media, save_uploaded_portal_media, optimize_uploaded_video]
# TITIK UBAH UTAMA: optimize_uploaded_image, optimize_uploaded_video, save_uploaded_media, save_uploaded_portal_media, build_range_media_response, cleanup_media_file
# ============================================================================

"""Helper bersama unggah, validasi Pillow/ffmpeg, kompresi, penyimpanan DocumentStorageAdapter, Range 206, & pembersihan media portal."""

import hashlib
import io
import json
import os
import re
import secrets
import shutil
import subprocess
import tempfile
import zipfile
from dataclasses import dataclass
from typing import Any, Dict, Optional, Tuple
from fastapi import HTTPException, Request, UploadFile
from fastapi.responses import RedirectResponse, Response
from PIL import Image, ImageOps
from sqlalchemy.orm import Session

from config.paths import PUBLIC_TDC_DIR
from config.timeutil import now_utc_naive
from models.tdc_reservasi import SlideshowMedia
from services.storage_backend import get_storage_backend, get_storage_backend_for_name
from services.upload_security import (
    MAX_IMAGE_UPLOAD_BYTES,
    detect_image_mime,
    raise_http_for_upload_error,
    read_upload_bytes_sync,
    validate_pdf_upload_bytes,
    validate_xlsx_zip_bomb,
)

ALLOWED_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".gif", ".webp"}
ALLOWED_VIDEO_EXTS = {".mp4", ".mov", ".webm"}
ALLOWED_DOC_EXTS = {".pdf", ".docx"}
ALLOWED_PILLOW_FORMATS = {"JPEG", "PNG", "GIF", "WEBP"}
MAX_IMAGE_PIXELS_GUARD = 25_000_000
MAX_VIDEO_UPLOAD_BYTES = 30 * 1024 * 1024
MAX_DOC_UPLOAD_BYTES = 15 * 1024 * 1024
PORTAL_DOC_FOLDER = "portal_docs"
VIDEO_FFMPEG_TIMEOUT_SECONDS = 90
Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS_GUARD

_STORAGE_POINTER_PREFIX = b'{"__storage_adapter__":'
_RANGE_HEADER_RE = re.compile(r"^bytes=(\d*)-(\d*)$", re.IGNORECASE)

MIME_BY_EXT = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".gif": "image/gif",
    ".webp": "image/webp",
    ".mp4": "video/mp4",
    ".mov": "video/quicktime",
    ".webm": "video/webm",
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}


def is_video_url(url: Optional[str]) -> bool:
    """Deteksi apakah URL/nama berkas merujuk ke media video berdasarkan ekstensi."""
    clean = str(url or "").strip().split("?", 1)[0].split("#", 1)[0].lower()
    return clean.endswith((".mp4", ".mov", ".webm"))


def _verify_uploaded_image(raw_bytes: bytes) -> str:
    """Validasi ketat dengan PIL.Image.verify() + load() untuk semua ukuran berkas."""
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="Berkas gambar kosong.")
    try:
        probe = Image.open(io.BytesIO(raw_bytes))
        fmt = str(probe.format or "").upper()
        probe.verify()
        if fmt not in ALLOWED_PILLOW_FORMATS:
            raise HTTPException(
                status_code=400,
                detail="Format gambar tidak dikenali. Gunakan JPG, PNG, GIF, atau WEBP.",
            )
        decoded = Image.open(io.BytesIO(raw_bytes))
        decoded.load()
        if decoded.width <= 0 or decoded.height <= 0:
            raise ValueError("Dimensi gambar tidak valid.")
        return fmt
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(
            status_code=400,
            detail="Berkas gambar tidak valid, korup, atau bukan gambar asli.",
        )


def detect_video_mime(raw_bytes: bytes) -> str:
    """Validasi magic bytes ketat untuk MP4/MOV (`ftyp`) dan WebM (`\\x1a\\x45\\xdf\\xa3`)."""
    if not raw_bytes or len(raw_bytes) < 12:
        raise HTTPException(status_code=400, detail="Berkas video kosong atau terlalu pendek.")
    if raw_bytes.startswith(b"\x1a\x45\xdf\xa3"):
        return "video/webm"
    if raw_bytes[4:8] == b"ftyp":
        major_brand = raw_bytes[8:12]
        if major_brand == b"qt  ":
            return "video/quicktime"
        return "video/mp4"
    raise HTTPException(
        status_code=400,
        detail="Magic bytes video tidak valid. Gunakan berkas MP4, MOV, atau WebM asli.",
    )


def optimize_uploaded_image(raw_bytes: bytes, ext: str, max_width: int = 1600) -> bytes:
    """Validasi Pillow `verify()`, `exif_transpose()`, resize proporsional, & kompresi hemat ukuran."""
    _verify_uploaded_image(raw_bytes)
    if ext not in (".jpg", ".jpeg", ".png", ".webp"):
        return raw_bytes
    try:
        with Image.open(io.BytesIO(raw_bytes)) as opened:
            im = ImageOps.exif_transpose(opened)
            if im.width > max_width:
                new_h = max(1, round(im.height * (max_width / im.width)))
                im = im.resize((max_width, new_h), Image.Resampling.LANCZOS)
            buf = io.BytesIO()
            if ext in (".jpg", ".jpeg"):
                if im.mode not in ("RGB", "L"):
                    im = im.convert("RGB")
                im.save(buf, format="JPEG", quality=82, optimize=True, progressive=True)
            elif ext == ".png":
                im.save(buf, format="PNG", optimize=True)
            elif ext == ".webp":
                im.save(buf, format="WEBP", quality=82, method=4)
            optimized = buf.getvalue()
        if len(raw_bytes) < 90 * 1024:
            return optimized if optimized else raw_bytes
        return optimized if 0 < len(optimized) < len(raw_bytes) else raw_bytes
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(
            status_code=400,
            detail="Gagal memproses gambar unggahan. Pastikan berkas gambar valid.",
        )


def optimize_uploaded_video(
    raw_bytes: bytes,
    ext: str,
    timeout_seconds: int = VIDEO_FFMPEG_TIMEOUT_SECONDS,
) -> Tuple[bytes, str, Optional[bytes]]:
    """
    Validasi magic bytes video lalu optimasi via `ffmpeg` di direktori temporer terisolasi:
    - `-threads 1 -vf "scale='min(1280,iw)':-2" -r 30 -c:v libx264 -preset veryfast -crf 27 -pix_fmt yuv420p -movflags +faststart`
    - Ekstrak frame poster JPEG pertama.
    Fallback aman (kembalikan payload tervalidasi tanpa crash) bila `ffmpeg` tidak tersedia
    atau input adalah video sintetik/dummy unit test yang tidak memiliki stream video penuh.
    """
    detected_mime = detect_video_mime(raw_bytes)
    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        return raw_bytes, detected_mime, None

    safe_ext = ext if ext in ALLOWED_VIDEO_EXTS else ".mp4"
    with tempfile.TemporaryDirectory(prefix="tdc_vid_opt_") as tmpdir:
        in_path = os.path.join(tmpdir, f"input{safe_ext}")
        out_path = os.path.join(tmpdir, "output.mp4")
        poster_path = os.path.join(tmpdir, "poster.jpg")
        with open(in_path, "wb") as fh:
            fh.write(raw_bytes)

        optimized_bytes = raw_bytes
        out_mime = detected_mime
        poster_bytes: Optional[bytes] = None

        encode_cmd = [
            ffmpeg_bin,
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            in_path,
            "-threads",
            "1",
            "-map",
            "0:v:0",
            "-map",
            "0:a?",
            "-vf",
            "scale='min(1280,iw)':-2",
            "-r",
            "30",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "27",
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
            "-c:a",
            "aac",
            "-b:a",
            "96k",
            out_path,
        ]
        try:
            proc = subprocess.run(
                encode_cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=timeout_seconds,
                check=False,
            )
            if proc.returncode == 0 and os.path.isfile(out_path):
                with open(out_path, "rb") as out_fh:
                    candidate = out_fh.read()
                if candidate and (len(candidate) < len(raw_bytes) or safe_ext != ".mp4"):
                    optimized_bytes = candidate
                    out_mime = "video/mp4"
        except Exception:
            optimized_bytes = raw_bytes
            out_mime = detected_mime

        poster_source = out_path if (out_mime == "video/mp4" and os.path.isfile(out_path)) else in_path
        poster_cmd = [
            ffmpeg_bin,
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            poster_source,
            "-threads",
            "1",
            "-vframes",
            "1",
            "-q:v",
            "3",
            "-vf",
            "scale='min(1280,iw)':-2",
            poster_path,
        ]
        try:
            p_proc = subprocess.run(
                poster_cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=20,
                check=False,
            )
            if p_proc.returncode == 0 and os.path.isfile(poster_path):
                with open(poster_path, "rb") as p_fh:
                    p_raw = p_fh.read()
                if p_raw:
                    poster_bytes = optimize_uploaded_image(p_raw, ".jpg", max_width=1280)
        except Exception:
            poster_bytes = None

    return optimized_bytes, out_mime, poster_bytes


@dataclass
class PreparedPortalMedia:
    """Hasil pra-proses media portal (CPU/ffmpeg) sebelum transaksi database dibuka."""

    filename: str
    ext: str
    media_type: str
    mime_type: str
    payload_bytes: bytes
    original_bytes: int
    optimized_bytes: int
    poster_filename: Optional[str] = None
    poster_bytes: Optional[bytes] = None


def _resolve_upload_kind_and_ext(upload_file: UploadFile, allow_video: bool = True) -> Tuple[str, str]:
    """Tentukan jenis media (`image` | `video`) & ekstensi dari filename/MIME."""
    fname = str(upload_file.filename or "").strip()
    ctype = str(upload_file.content_type or "").strip().lower()
    ext = ""
    if fname and "." in fname and not fname.startswith("blob"):
        ext = os.path.splitext(fname)[1].lower()
    elif ctype:
        if "mp4" in ctype:
            ext = ".mp4"
        elif "quicktime" in ctype:
            ext = ".mov"
        elif "webm" in ctype:
            ext = ".webm"
        elif "png" in ctype:
            ext = ".png"
        elif "gif" in ctype:
            ext = ".gif"
        elif "webp" in ctype:
            ext = ".webp"
        elif "jpeg" in ctype or "jpg" in ctype:
            ext = ".jpg"

    if not ext:
        ext = ".jpg"

    if ext in ALLOWED_VIDEO_EXTS or ctype.startswith("video/"):
        if not allow_video:
            raise HTTPException(
                status_code=400,
                detail="Endpoint ini hanya menerima gambar (JPG, PNG, GIF, WEBP).",
            )
        if ext not in ALLOWED_VIDEO_EXTS:
            raise HTTPException(
                status_code=400,
                detail="Format video tidak didukung. Gunakan MP4, MOV, atau WebM.",
            )
        return "video", ext

    if ext not in ALLOWED_IMAGE_EXTS:
        raise HTTPException(
            status_code=400,
            detail="Format berkas tidak didukung. Gunakan JPG/PNG/GIF/WEBP atau video MP4/MOV/WebM.",
        )
    return "image", ext


def prepare_uploaded_portal_media(
    upload_file: UploadFile,
    *,
    max_width: int = 1600,
    allow_video: bool = True,
) -> PreparedPortalMedia:
    """
    Baca stream upload 64 KB + validasi + optimasi Pillow/ffmpeg di memori/tempdir
    TANPA membuka koneksi/transaksi DB agar `with_for_update`/pool DB bebas dari beban CPU.
    """
    kind, ext = _resolve_upload_kind_and_ext(upload_file, allow_video=allow_video)
    max_bytes = MAX_VIDEO_UPLOAD_BYTES if kind == "video" else MAX_IMAGE_UPLOAD_BYTES
    raw_bytes = read_upload_bytes_sync(upload_file, max_bytes=max_bytes)
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="Berkas unggahan kosong.")

    orig_len = len(raw_bytes)
    timestamp = int(now_utc_naive().timestamp())
    token = secrets.token_hex(8)

    if kind == "video":
        opt_bytes, out_mime, poster_bytes = optimize_uploaded_video(raw_bytes, ext)
        final_ext = ".mp4" if out_mime == "video/mp4" else (".webm" if out_mime == "video/webm" else ".mov")
        filename = f"{timestamp}_{token}{final_ext}"
        poster_filename = f"{timestamp}_{token}_poster.jpg" if poster_bytes else None
        return PreparedPortalMedia(
            filename=filename,
            ext=final_ext,
            media_type="video",
            mime_type=out_mime,
            payload_bytes=opt_bytes,
            original_bytes=orig_len,
            optimized_bytes=len(opt_bytes),
            poster_filename=poster_filename,
            poster_bytes=poster_bytes,
        )

    if not raw_bytes.startswith((b"GIF87a", b"GIF89a")):
        try:
            detect_image_mime(raw_bytes)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    opt_bytes = optimize_uploaded_image(raw_bytes, ext, max_width=max_width)
    filename = f"{timestamp}_{token}{ext}"
    mime = MIME_BY_EXT.get(ext, "image/jpeg")
    return PreparedPortalMedia(
        filename=filename,
        ext=ext,
        media_type="image",
        mime_type=mime,
        payload_bytes=opt_bytes,
        original_bytes=orig_len,
        optimized_bytes=len(opt_bytes),
    )


def _decode_storage_pointer(raw_isi: Optional[bytes]) -> Optional[Tuple[str, str]]:
    if not raw_isi or not raw_isi.startswith(_STORAGE_POINTER_PREFIX):
        return None
    try:
        meta = json.loads(raw_isi.decode("utf-8"))
        bname = str(meta.get("__storage_adapter__") or "").strip()
        skey = str(meta.get("storage_key") or "").strip()
        if bname and skey:
            return bname, skey
    except Exception:
        pass
    return None


def _store_media_row(
    db: Session,
    *,
    folder: str,
    filename: str,
    mime_type: str,
    payload_bytes: bytes,
) -> None:
    db_key = filename if folder == "carousels" else f"{folder}/{filename}"
    adapter = get_storage_backend()
    if adapter.name == "database_bytea":
        isi_payload = payload_bytes
    else:
        stored_key = adapter.put_bytes(
            f"media/{folder}/{filename}",
            payload_bytes,
            content_type=mime_type,
        )
        isi_payload = json.dumps(
            {"__storage_adapter__": adapter.name, "storage_key": stored_key},
            separators=(",", ":"),
        ).encode("utf-8")

    media = db.query(SlideshowMedia).filter(SlideshowMedia.filename == db_key).first()
    if media:
        old_ptr = _decode_storage_pointer(bytes(media.isi) if media.isi else None)
        if old_ptr:
            try:
                get_storage_backend_for_name(old_ptr[0]).delete(old_ptr[1])
            except Exception:
                pass
        media.mime_type = mime_type
        media.isi = isi_payload
        media.ukuran = len(payload_bytes)
    else:
        db.add(
            SlideshowMedia(
                filename=db_key,
                mime_type=mime_type,
                isi=isi_payload,
                ukuran=len(payload_bytes),
            )
        )


def persist_prepared_portal_media(
    prepared: PreparedPortalMedia,
    db: Session,
    folder: str = "portal",
) -> Dict[str, Any]:
    """Simpan hasil optimasi gambar/video (+ poster opsional) ke `DocumentStorageAdapter` & `SlideshowMedia`."""
    _store_media_row(
        db,
        folder=folder,
        filename=prepared.filename,
        mime_type=prepared.mime_type,
        payload_bytes=prepared.payload_bytes,
    )
    poster_url: Optional[str] = None
    if prepared.poster_filename and prepared.poster_bytes:
        _store_media_row(
            db,
            folder=folder,
            filename=prepared.poster_filename,
            mime_type="image/jpeg",
            payload_bytes=prepared.poster_bytes,
        )
        poster_url = f"/images/{folder}/{prepared.poster_filename}"
    db.commit()

    orig_b = prepared.original_bytes
    opt_b = prepared.optimized_bytes
    saved_pct = round(((orig_b - opt_b) / orig_b) * 100.0, 1) if orig_b > 0 and opt_b < orig_b else 0.0
    return {
        "filename": prepared.filename,
        "url": f"/images/{folder}/{prepared.filename}",
        "poster_url": poster_url,
        "media_type": prepared.media_type,
        "mime_type": prepared.mime_type,
        "original_bytes": orig_b,
        "optimized_bytes": opt_b,
        "saved_pct": saved_pct,
    }


def save_uploaded_portal_media(
    upload_file: UploadFile,
    db: Session,
    folder: str = "portal",
    max_width: int = 1600,
    allow_video: bool = True,
) -> Dict[str, Any]:
    """Validasi + optimasi foto/video portal lalu simpan ke `DocumentStorageAdapter` + `SlideshowMedia`."""
    prepared = prepare_uploaded_portal_media(
        upload_file,
        max_width=max_width,
        allow_video=allow_video,
    )
    return persist_prepared_portal_media(prepared, db, folder=folder)


def save_uploaded_media(
    image: UploadFile,
    db: Session,
    folder: str = "carousels",
    max_width: int = 1440,
) -> Tuple[str, str]:
    """Validasi (`Image.verify()`), kompres, & simpan gambar ke `DocumentStorageAdapter` + `reservasi.slideshow_media`."""
    prepared = prepare_uploaded_portal_media(image, max_width=max_width, allow_video=False)
    res = persist_prepared_portal_media(prepared, db, folder=folder)
    return res["filename"], res["url"]


def _validate_docx_bytes(raw_bytes: bytes) -> None:
    """Validasi berkas DOCX: guard anti-ZIP-bomb + verifikasi struktur OOXML Word."""
    validate_xlsx_zip_bomb(raw_bytes)
    try:
        with zipfile.ZipFile(io.BytesIO(raw_bytes), "r") as zf:
            names = set(zf.namelist())
    except zipfile.BadZipFile as exc:
        raise HTTPException(status_code=400, detail="Berkas DOCX korup atau bukan arsip OOXML valid.") from exc
    if "[Content_Types].xml" not in names or not any(n.startswith("word/") for n in names):
        raise HTTPException(
            status_code=400,
            detail="Berkas tidak valid: struktur arsip bukan dokumen Microsoft Word (.docx).",
        )


def prepare_uploaded_portal_document(
    upload_file: UploadFile,
    *,
    doc_kind: Optional[str] = None,
) -> PreparedPortalMedia:
    """
    Baca stream upload dokumen katalog (64 KB chunk, cap 15 MB / HTTP 413),
    validasi magic bytes PDF / struktur OOXML DOCX tanpa membuka transaksi DB.
    """
    orig_name = os.path.basename(str(upload_file.filename or "").strip())
    ctype = str(upload_file.content_type or "").strip().lower()
    ext = os.path.splitext(orig_name)[1].lower() if orig_name else ""
    if not ext:
        if "pdf" in ctype:
            ext = ".pdf"
        elif "wordprocessingml" in ctype or "docx" in ctype:
            ext = ".docx"
    if ext not in ALLOWED_DOC_EXTS:
        raise HTTPException(
            status_code=400,
            detail="Format dokumen katalog tidak didukung. Gunakan berkas PDF (.pdf) atau Word (.docx).",
        )

    expected_kind = str(doc_kind or "").strip().lower()
    if expected_kind in ("pdf", "docx") and ext != f".{expected_kind}":
        raise HTTPException(
            status_code=400,
            detail=f"Ekstensi berkas tidak sesuai. Unggah berkas .{expected_kind} pada slot ini.",
        )

    raw_bytes = read_upload_bytes_sync(upload_file, max_bytes=MAX_DOC_UPLOAD_BYTES)
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="Berkas dokumen kosong.")

    if ext == ".pdf":
        try:
            validate_pdf_upload_bytes(raw_bytes, max_bytes=MAX_DOC_UPLOAD_BYTES)
        except Exception as exc:
            raise_http_for_upload_error(exc)
        media_kind = "pdf"
    else:
        try:
            _validate_docx_bytes(raw_bytes)
        except HTTPException:
            raise
        except Exception as exc:
            raise_http_for_upload_error(exc)
        media_kind = "docx"

    timestamp = int(now_utc_naive().timestamp())
    token = secrets.token_hex(8)
    filename = f"{timestamp}_{token}{ext}"
    mime = MIME_BY_EXT[ext]
    return PreparedPortalMedia(
        filename=filename,
        ext=ext,
        media_type=media_kind,
        mime_type=mime,
        payload_bytes=raw_bytes,
        original_bytes=len(raw_bytes),
        optimized_bytes=len(raw_bytes),
    )


def persist_prepared_portal_document(
    prepared: PreparedPortalMedia,
    db: Session,
    *,
    original_filename: str = "",
) -> Dict[str, Any]:
    """Simpan dokumen katalog PDF/DOCX tervalidasi ke `DocumentStorageAdapter` & `SlideshowMedia`."""
    _store_media_row(
        db,
        folder=PORTAL_DOC_FOLDER,
        filename=prepared.filename,
        mime_type=prepared.mime_type,
        payload_bytes=prepared.payload_bytes,
    )
    db.commit()
    safe_orig = re.sub(r"[^A-Za-z0-9._ -]+", "_", os.path.basename(original_filename or prepared.filename))[:120]
    return {
        "filename": prepared.filename,
        "original_filename": safe_orig or prepared.filename,
        "url": f"/docs/portal/{prepared.filename}",
        "doc_type": prepared.media_type,
        "mime_type": prepared.mime_type,
        "original_bytes": prepared.original_bytes,
        "optimized_bytes": prepared.optimized_bytes,
    }


def read_uploaded_media(
    folder: str,
    filename: str,
    db: Session,
    prefer_presigned: bool = False,
) -> Optional[Tuple[Optional[bytes], str, Optional[str]]]:
    """Membaca media unggahan dari `DocumentStorageAdapter` / `SlideshowMedia` (prioritas di atas disk lokal)."""
    safe_name = os.path.basename(filename or "")
    if not safe_name:
        return None
    keys = [safe_name] if folder == "carousels" else [f"{folder}/{safe_name}", safe_name]
    media = db.query(SlideshowMedia).filter(SlideshowMedia.filename.in_(keys)).first()
    if not media or not media.isi:
        return None
    raw = bytes(media.isi)
    mime = media.mime_type or "image/jpeg"
    ptr = _decode_storage_pointer(raw)
    if ptr:
        backend_name, skey = ptr
        adapter = get_storage_backend_for_name(backend_name)
        if prefer_presigned and backend_name in ("s3", "s3_compatible"):
            try:
                presigned = adapter.get_presigned_url(skey)
                if presigned:
                    return None, mime, presigned
            except Exception:
                pass
        try:
            ext_bytes = adapter.get_bytes(skey)
            if ext_bytes is not None:
                return bytes(ext_bytes), mime, None
        except Exception:
            return None
        return None
    return raw, mime, None


def build_range_media_response(
    request: Request,
    content: Optional[bytes],
    mime_type: str,
    presigned_url: Optional[str] = None,
) -> Response:
    """Bangun respons media mendukung HTTP `Range: bytes=...` (206 Partial Content), `Accept-Ranges`, `ETag`, & `Cache-Control`."""
    if presigned_url:
        return RedirectResponse(
            url=presigned_url,
            status_code=307,
            headers={"Cache-Control": "public, max-age=300"},
        )
    if content is None:
        raise HTTPException(status_code=404, detail="Media tidak ditemukan.")

    total_len = len(content)
    etag = f'"{hashlib.sha256(content).hexdigest()[:16]}"'
    base_headers = {
        "Accept-Ranges": "bytes",
        "ETag": etag,
        "Cache-Control": "public, max-age=604800, stale-while-revalidate=86400",
    }

    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers=base_headers)

    range_hdr = (request.headers.get("range") or "").strip()
    if not range_hdr:
        base_headers["Content-Length"] = str(total_len)
        return Response(content=content, media_type=mime_type, headers=base_headers)

    match = _RANGE_HEADER_RE.match(range_hdr)
    if not match or total_len == 0:
        return Response(
            status_code=416,
            headers={
                "Content-Range": f"bytes */{total_len}",
                "Accept-Ranges": "bytes",
            },
        )

    start_str, end_str = match.group(1), match.group(2)
    if not start_str and not end_str:
        return Response(
            status_code=416,
            headers={
                "Content-Range": f"bytes */{total_len}",
                "Accept-Ranges": "bytes",
            },
        )

    if start_str == "":
        suffix_len = int(end_str)
        if suffix_len <= 0:
            return Response(
                status_code=416,
                headers={"Content-Range": f"bytes */{total_len}", "Accept-Ranges": "bytes"},
            )
        start = max(0, total_len - suffix_len)
        end = total_len - 1
    else:
        start = int(start_str)
        end = int(end_str) if end_str != "" else total_len - 1
        end = min(end, total_len - 1)

    if start >= total_len or start > end:
        return Response(
            status_code=416,
            headers={
                "Content-Range": f"bytes */{total_len}",
                "Accept-Ranges": "bytes",
            },
        )

    chunk = content[start : end + 1]
    headers_206 = {
        **base_headers,
        "Content-Range": f"bytes {start}-{end}/{total_len}",
        "Content-Length": str(len(chunk)),
    }
    return Response(content=chunk, status_code=206, media_type=mime_type, headers=headers_206)


def cleanup_media_file(
    db: Session,
    image_url: Optional[str],
    folder: str = "carousels",
    url_path_prefix: Optional[str] = None,
) -> None:
    """Hapus objek `DocumentStorageAdapter`, baris `SlideshowMedia`, & sisa file disk legacy bila aman."""
    url = str(image_url or "").strip().lstrip("/")
    prefix = url_path_prefix if url_path_prefix is not None else f"images/{folder}/"
    if not url.startswith(prefix):
        return
    filename = os.path.basename(url)
    if not filename:
        return
    db_key = filename if folder == "carousels" else f"{folder}/{filename}"
    try:
        rows = db.query(SlideshowMedia).filter(SlideshowMedia.filename == db_key).all()
        for m in rows:
            ptr = _decode_storage_pointer(bytes(m.isi) if m.isi else None)
            if ptr:
                try:
                    get_storage_backend_for_name(ptr[0]).delete(ptr[1])
                except Exception:
                    pass
        db.query(SlideshowMedia).filter(SlideshowMedia.filename == db_key).delete(synchronize_session=False)
    except Exception:
        pass
    if url_path_prefix is not None:
        return
    for rel_sub in (("images", folder), ("assets", "images", folder)):
        try:
            fpath = os.path.join(PUBLIC_TDC_DIR, *rel_sub, filename)
            if os.path.isfile(fpath):
                os.remove(fpath)
        except OSError:
            pass
