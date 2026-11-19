import io
import os
import secrets
from datetime import datetime
from typing import Any, Dict, Optional
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File
from pydantic import BaseModel
from sqlalchemy.orm import Session

from config.database import get_db
from config.paths import PUBLIC_TDC_DIR
from models.tdc_reservasi import Slideshow, SlideshowMedia
from services.rbac_middleware import require_reservasi_admin
from services.reservasi.realtime import broadcast_event
from services.ttl_cache import cached_call, invalidate_cache


def _optimize_uploaded_image(raw_bytes: bytes, ext: str) -> bytes:
    """Kompresi ringan server-side agar unggahan slideshow besar (>1440px) tetap tajam & hemat kuota bandwidth."""
    if ext not in (".jpg", ".jpeg", ".png", ".webp") or len(raw_bytes) < 120 * 1024:
        return raw_bytes
    try:
        from PIL import Image, ImageOps

        im = ImageOps.exif_transpose(Image.open(io.BytesIO(raw_bytes)))
        max_w = 1440
        if im.width > max_w:
            new_h = max(1, round(im.height * (max_w / im.width)))
            im = im.resize((max_w, new_h), Image.Resampling.LANCZOS)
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
        return optimized if 0 < len(optimized) < len(raw_bytes) else raw_bytes
    except Exception:
        return raw_bytes

ALLOWED_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".gif", ".webp"}
MIME_BY_EXT = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".gif": "image/gif",
    ".webp": "image/webp",
}

router = APIRouter(tags=["Manajemen TDC - Slideshow"])


class SlideshowCreateRequest(BaseModel):
    title_slide: str
    deskripsi_slide: Optional[str] = ""
    image_slide: Optional[str] = ""
    status: Optional[int] = 1


class SlideshowUpdateRequest(BaseModel):
    title_slide: Optional[str] = None
    deskripsi_slide: Optional[str] = None
    image_slide: Optional[str] = None
    status: Optional[int] = None


class SlideshowStatusRequest(BaseModel):
    status: Optional[int] = None


@router.get("/api/home/slideshow", summary="Slideshow Aktif untuk Tampilan Depan")
@router.get("/api/display/slideshow", summary="Slideshow Aktif untuk Tampilan Depan (Display)")
def list_slideshow_home(db: Session = Depends(get_db)):
    def _load() -> Dict[str, Any]:
        slides = db.query(Slideshow).filter(Slideshow.status == 1).order_by(Slideshow.slideshow_id.asc()).all()
        data = []
        for s in slides:
            img_url = (s.image_slide or "").strip()
            if img_url and not img_url.startswith("http") and not img_url.startswith("/"):
                img_url = f"/{img_url}"
            data.append({
                "slideshow_id": s.slideshow_id,
                "title_slide": s.title_slide or "Manajemen TDC",
                "deskripsi_slide": s.deskripsi_slide or "",
                "image_slide": img_url,
                "status": s.status,
            })
        return {"status": True, "message": "Slideshow berhasil dimuat", "data": data}

    return cached_call("slideshow:home", _load, ttl_seconds=45.0)


@router.get("/api/slideshow", summary="Master Semua Slideshow (Admin)")
def list_slideshow_admin(db: Session = Depends(get_db), admin=Depends(require_reservasi_admin)):
    def _load() -> Dict[str, Any]:
        slides = db.query(Slideshow).order_by(Slideshow.slideshow_id.asc()).all()
        data = []
        for s in slides:
            img_url = (s.image_slide or "").strip()
            if img_url and not img_url.startswith("http") and not img_url.startswith("/"):
                img_url = f"/{img_url}"
            data.append({
                "slideshow_id": s.slideshow_id,
                "title_slide": s.title_slide or "",
                "deskripsi_slide": s.deskripsi_slide or "",
                "image_slide": img_url,
                "status": s.status,
            })
        return {"status": True, "message": "Semua slideshow berhasil dimuat", "data": data}

    return cached_call("slideshow:admin", _load, ttl_seconds=20.0)


@router.post("/api/slideshow/upload", summary="Unggah Gambar Slideshow (Disk + Neon BYTEA)")
def upload_slide_image(image: UploadFile = File(...), db: Session = Depends(get_db), admin=Depends(require_reservasi_admin)):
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
        raise HTTPException(status_code=400, detail="Format file tidak didukung. Gunakan JPG, PNG, GIF, atau WEBP.")

    raw_bytes = image.file.read(5 * 1024 * 1024 + 1)
    if len(raw_bytes) > 5 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="Ukuran gambar terlalu besar (maks. 5 MB).")
    raw_bytes = _optimize_uploaded_image(raw_bytes, ext)

    timestamp = int(datetime.utcnow().timestamp())
    filename = f"{timestamp}_{secrets.token_hex(8)}{ext}"

    # Simpan fisik ke frontend_tdc_public (bila filesystem tidak read-only)
    for rel_sub in (("images", "carousels"), ("assets", "images", "carousels")):
        try:
            target_dir = os.path.join(PUBLIC_TDC_DIR, *rel_sub)
            os.makedirs(target_dir, exist_ok=True)
            with open(os.path.join(target_dir, filename), "wb") as f:
                f.write(raw_bytes)
        except OSError:
            pass

    # Simpan juga ke DB (`reservasi.slideshow_media`) untuk ketahanan serverless
    mime = MIME_BY_EXT.get(ext, "image/jpeg")
    media = db.query(SlideshowMedia).filter(SlideshowMedia.filename == filename).first()
    if media:
        media.mime_type = mime
        media.isi = raw_bytes
        media.ukuran = len(raw_bytes)
    else:
        db.add(SlideshowMedia(filename=filename, mime_type=mime, isi=raw_bytes, ukuran=len(raw_bytes)))
    db.commit()

    url_path = f"/images/carousels/{filename}"
    return {"status": True, "message": "Gambar berhasil diunggah", "data": {"filename": filename, "url": url_path}}


@router.post("/api/slideshow/save", summary="Simpan Slideshow Baru (Admin)")
def save_slide(payload: SlideshowCreateRequest, db: Session = Depends(get_db), admin=Depends(require_reservasi_admin)):
    new_slide = Slideshow(
        title_slide=payload.title_slide,
        deskripsi_slide=payload.deskripsi_slide or "",
        image_slide=payload.image_slide or "",
        status=payload.status if payload.status is not None else 1,
    )
    db.add(new_slide)
    db.commit()
    db.refresh(new_slide)
    invalidate_cache("slideshow:")
    broadcast_event("slideshow_updated", {"slideshow_id": new_slide.slideshow_id})
    return {
        "status": True,
        "message": "Slideshow berhasil ditambahkan",
        "data": {
            "slideshow_id": new_slide.slideshow_id,
            "title_slide": new_slide.title_slide,
            "deskripsi_slide": new_slide.deskripsi_slide,
            "image_slide": new_slide.image_slide,
            "status": new_slide.status,
        },
    }


@router.put("/api/slideshow/update/{id}", summary="Perbarui Slideshow (Admin)")
def update_slide(id: int, payload: SlideshowUpdateRequest, db: Session = Depends(get_db), admin=Depends(require_reservasi_admin)):
    s = db.query(Slideshow).filter(Slideshow.slideshow_id == id).first()
    if not s:
        raise HTTPException(status_code=404, detail="Slideshow tidak ditemukan")
    if payload.title_slide is not None:
        s.title_slide = payload.title_slide
    if payload.deskripsi_slide is not None:
        s.deskripsi_slide = payload.deskripsi_slide
    if payload.image_slide:
        s.image_slide = payload.image_slide
    if payload.status is not None:
        s.status = payload.status
    db.commit()
    invalidate_cache("slideshow:")
    broadcast_event("slideshow_updated", {"slideshow_id": id})
    return {"status": True, "message": "Slideshow berhasil diperbarui"}


@router.put("/api/slideshow/setaktif/{id}", summary="Ubah Status Aktif Slideshow (Admin)")
def toggle_active(id: int, payload: Optional[SlideshowStatusRequest] = None, db: Session = Depends(get_db), admin=Depends(require_reservasi_admin)):
    s = db.query(Slideshow).filter(Slideshow.slideshow_id == id).first()
    if not s:
        raise HTTPException(status_code=404, detail="Slideshow tidak ditemukan")
    s.status = payload.status if (payload and payload.status is not None) else (1 if s.status == 0 else 0)
    db.commit()
    invalidate_cache("slideshow:")
    broadcast_event("slideshow_updated", {"slideshow_id": id, "status": s.status})
    return {"status": True, "message": "Status slideshow berhasil diperbarui", "new_status": s.status}


@router.delete("/api/slideshow/delete/{id}", summary="Hapus Slideshow (Admin)")
def delete_slide(id: int, db: Session = Depends(get_db), admin=Depends(require_reservasi_admin)):
    s = db.query(Slideshow).filter(Slideshow.slideshow_id == id).first()
    if not s:
        raise HTTPException(status_code=404, detail="Slideshow tidak ditemukan")
    db.delete(s)
    db.commit()
    invalidate_cache("slideshow:")
    broadcast_event("slideshow_updated", {"slideshow_id": id, "deleted": True})
    return {"status": True, "message": "Slideshow berhasil dihapus"}
