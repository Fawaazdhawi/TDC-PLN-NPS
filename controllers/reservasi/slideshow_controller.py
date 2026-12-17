# ============================================================================
# KATEGORI        : BACKEND CONTROLLER - SLIDESHOW BERANDA TDC
# FUNGSI          : Pengelolaan banner slideshow beranda (daftar publik/admin,
#                   unggah media foto/video carousel ke DocumentStorageAdapter /
#                   SlideshowMedia, & pembersihan orphan).
# CARI            : [CARI: slideshow beranda, carousel media, banner TDC, video slideshow]
# TITIK UBAH UTAMA: list_slideshow_home, list_slideshow_admin, upload_slide_image, save_slide, _cleanup_orphan_slide_media, update_slide
# ============================================================================

import os
from typing import Any, Dict, Optional
from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel
from sqlalchemy.orm import Session

from config.database import get_db
from models.tdc_reservasi import Slideshow, Room
from services.audit_service import record_audit
from services.rbac_middleware import require_reservasi_admin
from services.reservasi.media_helper import (
    cleanup_media_file,
    is_video_url,
    persist_prepared_portal_media,
    prepare_uploaded_portal_media,
)
from services.reservasi.portal_cms_service import (
    collect_portal_cms_media_refs,
    ensure_default_slideshow_seeded,
)
from services.reservasi.realtime import broadcast_event
from services.sertifikasi_service import escape_like
from services.ttl_cache import cached_call, invalidate_cache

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


def _normalize_slide_url(raw_url: Optional[str]) -> str:
    img_url = (raw_url or "").strip()
    if img_url and not img_url.startswith("http") and not img_url.startswith("/"):
        img_url = f"/{img_url}"
    return img_url


# Menyajikan daftar slide berstatus aktif untuk beranda & layar display (cached 45 detik)
@router.get("/api/home/slideshow", summary="Slideshow Aktif untuk Tampilan Depan")
@router.get("/api/display/slideshow", summary="Slideshow Aktif untuk Tampilan Depan (Display)")
def list_slideshow_home(db: Session = Depends(get_db)):
    def _load() -> Dict[str, Any]:
        ensure_default_slideshow_seeded(db)
        slides = db.query(Slideshow).filter(Slideshow.status == 1).order_by(Slideshow.slideshow_id.asc()).all()
        data = []
        for s in slides:
            img_url = _normalize_slide_url(s.image_slide)
            data.append({
                "slideshow_id": s.slideshow_id,
                "title_slide": s.title_slide or "Manajemen TDC",
                "deskripsi_slide": s.deskripsi_slide or "",
                "image_slide": img_url,
                "media_type": "video" if is_video_url(img_url) else "image",
                "status": s.status,
            })
        return {"status": True, "message": "Slideshow berhasil dimuat", "data": data}

    return cached_call("slideshow:home", _load, ttl_seconds=45.0)


@router.get("/api/slideshow", summary="Master Semua Slideshow (Admin)")
def list_slideshow_admin(db: Session = Depends(get_db), admin=Depends(require_reservasi_admin)):
    def _load() -> Dict[str, Any]:
        ensure_default_slideshow_seeded(db)
        slides = db.query(Slideshow).order_by(Slideshow.slideshow_id.asc()).all()
        data = []
        for s in slides:
            img_url = _normalize_slide_url(s.image_slide)
            data.append({
                "slideshow_id": s.slideshow_id,
                "title_slide": s.title_slide or "",
                "deskripsi_slide": s.deskripsi_slide or "",
                "image_slide": img_url,
                "media_type": "video" if is_video_url(img_url) else "image",
                "status": s.status,
            })
        return {"status": True, "message": "Semua slideshow berhasil dimuat", "data": data}

    return cached_call("slideshow:admin", _load, ttl_seconds=20.0)


@router.post("/api/slideshow/seed-defaults", summary="Muat Ulang 4 Slide Bawaan Beranda (Admin)")
def seed_default_slideshows(request: Request, db: Session = Depends(get_db), admin=Depends(require_reservasi_admin)):
    inserted = ensure_default_slideshow_seeded(db, force=True, admin=admin, request=request)
    msg = (
        f"{inserted} slide bawaan portal beranda berhasil dimuat."
        if inserted > 0
        else "Seluruh slide bawaan portal beranda sudah tersedia."
    )
    return {"status": True, "message": msg, "inserted": inserted}


@router.post("/api/slideshow/upload", summary="Unggah Gambar atau Video Slideshow (DocumentStorageAdapter)")
async def upload_slide_image(
    request: Request,
    image: Optional[UploadFile] = File(None),
    file: Optional[UploadFile] = File(None),
    media: Optional[UploadFile] = File(None),
    db: Session = Depends(get_db),
    admin=Depends(require_reservasi_admin),
):
    upload = image or file or media
    if upload is None:
        raise HTTPException(status_code=400, detail="Berkas gambar atau video slide wajib dipilih.")
    prepared = await run_in_threadpool(
        prepare_uploaded_portal_media,
        upload,
        max_width=1440,
        allow_video=True,
    )
    # Video slideshow disimpan ke folder="portal" (/images/portal/...) agar mendukung HTTP Range 206
    target_folder = "portal" if prepared.media_type == "video" else "carousels"
    result = persist_prepared_portal_media(prepared, db, folder=target_folder)
    record_audit(
        "UPLOAD_SLIDESHOW_MEDIA",
        "Slideshow",
        None,
        f"Mengunggah media {result['media_type']} slideshow ({result['filename']})",
        admin,
        request,
        db=db,
    )
    db.commit()
    msg = "Video slide berhasil diunggah & dioptimasi" if result["media_type"] == "video" else "Gambar berhasil diunggah"
    return {"status": True, "message": msg, "data": result}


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
    norm_url = _normalize_slide_url(new_slide.image_slide)
    return {
        "status": True,
        "message": "Slideshow berhasil ditambahkan",
        "data": {
            "slideshow_id": new_slide.slideshow_id,
            "title_slide": new_slide.title_slide,
            "deskripsi_slide": new_slide.deskripsi_slide,
            "image_slide": new_slide.image_slide,
            "media_type": "video" if is_video_url(norm_url) else "image",
            "status": new_slide.status,
        },
    }


# Menghapus media carousel/portal orphan apabila media tidak lagi dirujuk oleh slideshow, ruangan, maupun CMS portal
def _cleanup_orphan_slide_media(db: Session, old_img: str) -> None:
    norm = (old_img or "").strip().lstrip("/")
    if not norm:
        return
    leaf = norm.split("/")[-1]
    if not leaf:
        return
    folder = "portal" if norm.startswith("images/portal/") else "carousels"
    pattern = f"%{escape_like(leaf)}"
    still_used_slide = db.query(Slideshow).filter(Slideshow.image_slide.ilike(pattern, escape="\\")).count() > 0
    still_used_room = db.query(Room).filter(Room.room_gambar.ilike(pattern, escape="\\")).count() > 0
    still_used_cms = leaf in collect_portal_cms_media_refs(db) if folder == "portal" else False
    if not still_used_slide and not still_used_room and not still_used_cms:
        cleanup_media_file(db, old_img, folder=folder)
        if folder == "portal" and is_video_url(old_img):
            stem = os.path.splitext(leaf)[0]
            poster_leaf = f"{stem}_poster.jpg"
            if poster_leaf not in collect_portal_cms_media_refs(db):
                cleanup_media_file(db, f"/images/portal/{poster_leaf}", folder="portal")


@router.put("/api/slideshow/update/{id}", summary="Perbarui Slideshow (Admin)")
def update_slide(id: int, payload: SlideshowUpdateRequest, db: Session = Depends(get_db), admin=Depends(require_reservasi_admin)):
    s = db.query(Slideshow).filter(Slideshow.slideshow_id == id).first()
    if not s:
        raise HTTPException(status_code=404, detail="Slideshow tidak ditemukan")
    old_img = (s.image_slide or "").strip()
    if payload.title_slide is not None:
        s.title_slide = payload.title_slide
    if payload.deskripsi_slide is not None:
        s.deskripsi_slide = payload.deskripsi_slide
    if payload.image_slide is not None:
        new_img = payload.image_slide.strip()
        if new_img:
            s.image_slide = new_img
    if payload.status is not None:
        s.status = payload.status
    db.flush()
    if old_img and old_img != (s.image_slide or "").strip():
        _cleanup_orphan_slide_media(db, old_img)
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
    old_img = (s.image_slide or "").strip()
    db.delete(s)
    db.flush()
    if old_img:
        _cleanup_orphan_slide_media(db, old_img)
    db.commit()
    invalidate_cache("slideshow:")
    broadcast_event("slideshow_updated", {"slideshow_id": id, "deleted": True})
    return {"status": True, "message": "Slideshow berhasil dihapus"}
