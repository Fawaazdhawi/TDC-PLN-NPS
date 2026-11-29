# ============================================================================
# KATEGORI        : BACKEND SERVICE - MEDIA PORTAL, RUANGAN & SLIDESHOW
# FUNGSI          : Validasi Pillow verify(), kompresi & strip EXIF gambar,
#                   penyimpanan pointer/biner via DocumentStorageAdapter (DB /
#                   NAS / S3), serta pembacaan dan pembersihan media portal.
# CARI            : [CARI: media portal, upload gambar ruangan, slideshow media, save_uploaded_media, optimize_uploaded_image]
# TITIK UBAH UTAMA: optimize_uploaded_image, save_uploaded_media, read_uploaded_media, cleanup_media_file
# ============================================================================

"""Helper bersama unggah, validasi Pillow verify(), kompresi, penyimpanan DocumentStorageAdapter, & pembersihan media portal."""

import io
import json
import os
import secrets
from typing import Optional, Tuple
from fastapi import HTTPException, UploadFile
from PIL import Image, ImageOps
from sqlalchemy.orm import Session

from config.paths import PUBLIC_TDC_DIR
from config.timeutil import now_utc_naive
from models.tdc_reservasi import SlideshowMedia
from services.storage_backend import get_storage_backend, get_storage_backend_for_name
from services.upload_security import (
    MAX_IMAGE_UPLOAD_BYTES,
    detect_image_mime,
    read_upload_bytes_sync,
)

ALLOWED_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".gif", ".webp"}
ALLOWED_PILLOW_FORMATS = {"JPEG", "PNG", "GIF", "WEBP"}
MAX_IMAGE_PIXELS_GUARD = 25_000_000
Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS_GUARD

_STORAGE_POINTER_PREFIX = b'{"__storage_adapter__":'

MIME_BY_EXT = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".gif": "image/gif",
    ".webp": "image/webp",
}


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


def optimize_uploaded_image(raw_bytes: bytes, ext: str, max_width: int = 1440) -> bytes:
    """Validasi Pillow `verify()` untuk semua ukuran + kompresi ringan aman (strip metadata/polyglot)."""
    _verify_uploaded_image(raw_bytes)
    if ext not in (".jpg", ".jpeg", ".png", ".webp"):
        return raw_bytes
    try:
        im = ImageOps.exif_transpose(Image.open(io.BytesIO(raw_bytes)))
        if im.width > max_width:
            new_h = max(1, round(im.height * (max_width / im.width)))
            im = im.resize((max_width, new_h), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        if ext in (".jpg", ".jpeg"):
            if im.mode not in ("RGB", "L"):
                im = im.convert("RGB")
            im.save(buf, format="JPEG", quality=84, optimize=True, progressive=True)
        elif ext == ".png":
            im.save(buf, format="PNG", optimize=True)
        elif ext == ".webp":
            im.save(buf, format="WEBP", quality=84, method=4)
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


def save_uploaded_media(
    image: UploadFile,
    db: Session,
    folder: str = "carousels",
    max_width: int = 1440,
) -> Tuple[str, str]:
    """Validasi (`Image.verify()`), kompres, & simpan ke `DocumentStorageAdapter` + `reservasi.slideshow_media`."""
    ext = ".jpg"
    if image.filename and "." in image.filename and not image.filename.startswith("blob"):
        ext = os.path.splitext(image.filename)[1].lower()
    elif image.content_type:
        if "png" in image.content_type:
            ext = ".png"
        elif "gif" in image.content_type:
            ext = ".gif"
        elif "webp" in image.content_type:
            ext = ".webp"
    if ext not in ALLOWED_IMAGE_EXTS:
        raise HTTPException(
            status_code=400,
            detail="Format file tidak didukung. Gunakan JPG, PNG, GIF, atau WEBP.",
        )

    raw_bytes = read_upload_bytes_sync(image, max_bytes=MAX_IMAGE_UPLOAD_BYTES)
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="Berkas gambar kosong.")
    if not raw_bytes.startswith((b"GIF87a", b"GIF89a")):
        try:
            detect_image_mime(raw_bytes)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    raw_bytes = optimize_uploaded_image(raw_bytes, ext, max_width=max_width)
    timestamp = int(now_utc_naive().timestamp())
    filename = f"{timestamp}_{secrets.token_hex(8)}{ext}"
    db_key = filename if folder == "carousels" else f"{folder}/{filename}"
    mime = MIME_BY_EXT.get(ext, "image/jpeg")

    adapter = get_storage_backend()
    if adapter.name == "database_bytea":
        isi_payload = raw_bytes
    else:
        stored_key = adapter.put_bytes(f"media/{folder}/{filename}", raw_bytes, content_type=mime)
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
        media.mime_type = mime
        media.isi = isi_payload
        media.ukuran = len(raw_bytes)
    else:
        db.add(SlideshowMedia(filename=db_key, mime_type=mime, isi=isi_payload, ukuran=len(raw_bytes)))
    db.commit()

    url_path = f"/images/{folder}/{filename}"
    return filename, url_path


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


def cleanup_media_file(db: Session, image_url: Optional[str], folder: str = "carousels") -> None:
    """Hapus objek `DocumentStorageAdapter`, baris `SlideshowMedia`, & sisa file disk legacy bila aman."""
    url = str(image_url or "").strip().lstrip("/")
    prefix = f"images/{folder}/"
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
    for rel_sub in (("images", folder), ("assets", "images", folder)):
        try:
            fpath = os.path.join(PUBLIC_TDC_DIR, *rel_sub, filename)
            if os.path.isfile(fpath):
                os.remove(fpath)
        except OSError:
            pass
