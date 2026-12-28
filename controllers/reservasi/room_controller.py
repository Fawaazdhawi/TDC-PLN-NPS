# ============================================================================
# KATEGORI        : BACKEND CONTROLLER - MASTER RUANGAN TDC
# FUNGSI          : Endpoint daftar ruangan publik & admin, taksonomi lantai/
#                   kategori, unggah foto ruangan, dan CRUD master ruangan.
# CARI            : [CARI: ruangan TDC, master room, kapasitas ruangan, upload foto room]
# TITIK UBAH UTAMA: _collect_room_taxonomy, list_rooms, create_room, update_room, delete_room
# ============================================================================

import re
from typing import Dict, Any, Optional, List
from fastapi import APIRouter, Depends, HTTPException, Request, UploadFile, File
from pydantic import BaseModel
from sqlalchemy.orm import Session

from config.database import get_db
from models.tdc_reservasi import Room, Agenda
from services.audit_service import record_audit
from services.rbac_middleware import require_reservasi_admin
from services.reservasi.media_helper import save_uploaded_media, cleanup_media_file
from services.reservasi.realtime import broadcast_event
from services.reservasi.room_meta import (
    DEFAULT_ROOM_CATEGORIES,
    DEFAULT_ROOM_FLOORS,
    infer_room_defaults,
    normalize_hex_color,
    serialize_room,
)
from services.ttl_cache import cached_call, invalidate_cache

router = APIRouter(tags=["Manajemen TDC - Ruangan"])


class RoomCreateRequest(BaseModel):
    room_nama: str
    room_kapasitas: Optional[Any] = "20"
    room_lantai: Optional[str] = None
    room_kategori: Optional[str] = None
    room_lokasi: Optional[str] = None
    room_gambar: Optional[str] = None
    room_warna: Optional[str] = None
    room_fasilitas: Optional[str] = None


class RoomUpdateRequest(BaseModel):
    room_nama: Optional[str] = None
    room_kapasitas: Optional[Any] = None
    room_lantai: Optional[str] = None
    room_kategori: Optional[str] = None
    room_lokasi: Optional[str] = None
    room_gambar: Optional[str] = None
    room_warna: Optional[str] = None
    room_fasilitas: Optional[str] = None


_DEFAULT_LOC_RE = re.compile(r"^Lantai\s+[^\s·•-]+\s*[·•-]\s*Gedung TDC$", re.IGNORECASE)


def _normalize_room_kapasitas(raw_val: Any, fallback: str = "20") -> str:
    if raw_val in (None, ""):
        return fallback
    text = str(raw_val).strip()
    if not text:
        return fallback
    m = re.match(r"^(-?\d+)", text)
    if not m:
        raise HTTPException(status_code=400, detail="Kapasitas ruangan harus berupa angka positif.")
    num = int(m.group(1))
    if num < 1:
        raise HTTPException(status_code=400, detail="Kapasitas ruangan minimal 1 orang.")
    return text


def _collect_room_taxonomy(room_list: List[Dict[str, Any]]) -> Dict[str, List[str]]:
    seen_cats: Dict[str, str] = {}
    for c in DEFAULT_ROOM_CATEGORIES:
        seen_cats[c.lower()] = c
    for rm in room_list:
        cat = str(rm.get("room_kategori") or "").strip()
        if cat and cat.lower() not in seen_cats:
            seen_cats[cat.lower()] = cat

    floors_set = set(DEFAULT_ROOM_FLOORS)
    for rm in room_list:
        fl = str(rm.get("room_lantai") or "").strip()
        if fl:
            floors_set.add(fl)
    floors_sorted = sorted(
        floors_set,
        key=lambda x: (0, int(x)) if x.isdigit() else (1, x),
    )
    return {
        "categories": list(seen_cats.values()),
        "floors": floors_sorted,
    }


# Mengembalikan daftar seluruh ruangan terurut beserta taksonomi kategori/lantai (cached 45 detik)
@router.get("/api/home/room", summary="Daftar Ruangan untuk Tampilan Publik")
@router.get("/api/room", summary="Daftar Ruangan Master")
def list_rooms(db: Session = Depends(get_db)) -> Dict[str, Any]:
    def _load() -> Dict[str, Any]:
        rooms = db.query(Room).order_by(Room.room_id.asc()).all()
        room_list = [serialize_room(r, idx=i) for i, r in enumerate(rooms)]
        taxonomy = _collect_room_taxonomy(room_list)
        return {
            "status": True,
            "message": "Data ruangan berhasil dimuat",
            "data": room_list,
            "categories": taxonomy["categories"],
            "floors": taxonomy["floors"],
        }

    return cached_call("room:list", _load, ttl_seconds=45.0)


@router.get("/api/room/{id}")
def get_room(id: int, db: Session = Depends(get_db)):
    r = db.query(Room).filter(Room.room_id == id).first()
    if not r:
        raise HTTPException(status_code=404, detail="Ruangan tidak ditemukan")
    return {"status": True, "data": serialize_room(r)}


@router.post("/api/room/upload-image", summary="Unggah Gambar Ruangan Kustom (Disk + Neon BYTEA)")
def upload_room_image(
    image: UploadFile = File(...),
    db: Session = Depends(get_db),
    admin=Depends(require_reservasi_admin),
):
    filename, url_path = save_uploaded_media(image, db, folder="rooms", max_width=1200)
    return {
        "status": True,
        "message": "Gambar ruangan berhasil diunggah",
        "data": {"filename": filename, "url": url_path},
    }


# Menyimpan ruangan baru dengan inferensi default warna/lantai serta pembaruan cache & event WS
@router.post("/api/room/save", summary="Simpan Ruangan Baru (Admin)")
@router.post("/api/room/create", summary="Buat Ruangan Baru (Admin)")
def create_room(payload: RoomCreateRequest, request: Request, db: Session = Depends(get_db), admin=Depends(require_reservasi_admin)):
    nama = (payload.room_nama or "").strip()
    if not nama:
        raise HTTPException(status_code=400, detail="Nama ruangan wajib diisi")
    kapasitas = _normalize_room_kapasitas(payload.room_kapasitas, fallback="20")

    defaults = infer_room_defaults(None, nama, idx=db.query(Room).count())
    lantai = (payload.room_lantai or "").strip() or defaults["room_lantai"]
    kategori = (payload.room_kategori or "").strip() or defaults["room_kategori"]
    lokasi = (payload.room_lokasi or "").strip() or f"Lantai {lantai} · Gedung TDC"
    gambar = (payload.room_gambar or "").strip() or defaults["room_gambar"]
    warna = normalize_hex_color(payload.room_warna, fallback=defaults["room_warna"])
    fasilitas = (payload.room_fasilitas or "").strip() or defaults["room_fasilitas"]

    new_room = Room(
        room_nama=nama,
        room_kapasitas=kapasitas,
        room_lantai=lantai,
        room_kategori=kategori,
        room_lokasi=lokasi,
        room_gambar=gambar,
        room_warna=warna,
        room_fasilitas=fasilitas,
    )
    db.add(new_room)
    db.flush()
    record_audit(
        "SIMPAN_RUANG",
        "Room",
        new_room.room_id,
        f"Tambah ruangan '{new_room.room_nama}' (kapasitas {new_room.room_kapasitas})",
        admin,
        request=request,
        db=db,
        modul="reservasi",
    )
    db.commit()
    db.refresh(new_room)
    invalidate_cache("room:")
    invalidate_cache("agenda:")
    broadcast_event("rooms_updated", {"room_id": new_room.room_id})
    return {
        "status": True,
        "message": f"Ruangan {new_room.room_nama} berhasil ditambahkan",
        "data": serialize_room(new_room),
    }


@router.put("/api/room/update/{id}")
def update_room(id: int, payload: RoomUpdateRequest, request: Request, db: Session = Depends(get_db), admin=Depends(require_reservasi_admin)):
    r = db.query(Room).filter(Room.room_id == id).first()
    if not r:
        raise HTTPException(status_code=404, detail="Ruangan tidak ditemukan")

    if payload.room_nama is not None:
        nama = payload.room_nama.strip()
        if not nama:
            raise HTTPException(status_code=400, detail="Nama ruangan wajib diisi")
        r.room_nama = nama
    if payload.room_kapasitas is not None:
        r.room_kapasitas = _normalize_room_kapasitas(payload.room_kapasitas, fallback=r.room_kapasitas or "20")

    old_floor = (r.room_lantai or "").strip()
    old_lokasi = (r.room_lokasi or "").strip()
    floor_changed = False
    if payload.room_lantai is not None:
        lantai = payload.room_lantai.strip()
        if lantai:
            floor_changed = lantai != old_floor
            r.room_lantai = lantai
    if payload.room_lokasi is not None:
        lok = payload.room_lokasi.strip()
        if not lok:
            r.room_lokasi = f"Lantai {r.room_lantai or '1'} · Gedung TDC"
        elif floor_changed and lok == old_lokasi and _DEFAULT_LOC_RE.match(lok):
            r.room_lokasi = f"Lantai {r.room_lantai} · Gedung TDC"
        else:
            r.room_lokasi = lok
    elif floor_changed and (not old_lokasi or old_lokasi == f"Lantai {old_floor} · Gedung TDC" or _DEFAULT_LOC_RE.match(old_lokasi)):
        r.room_lokasi = f"Lantai {r.room_lantai} · Gedung TDC"
    if payload.room_kategori is not None:
        kat = payload.room_kategori.strip()
        if kat:
            r.room_kategori = kat
    if payload.room_gambar is not None:
        new_img = payload.room_gambar.strip()
        old_img = (r.room_gambar or "").strip()
        if new_img:
            r.room_gambar = new_img
        else:
            r.room_gambar = infer_room_defaults(r.room_id, r.room_nama)["room_gambar"]
        if old_img and old_img != r.room_gambar and old_img.lstrip("/").startswith("images/rooms/"):
            still_used = db.query(Room).filter(Room.room_id != id, Room.room_gambar == old_img).count() > 0
            if not still_used:
                cleanup_media_file(db, old_img, folder="rooms")
    if payload.room_warna is not None and payload.room_warna.strip():
        r.room_warna = normalize_hex_color(payload.room_warna, fallback=r.room_warna or "#005A9C")
    if payload.room_fasilitas is not None:
        r.room_fasilitas = payload.room_fasilitas.strip()

    record_audit(
        "UBAH_RUANG",
        "Room",
        r.room_id,
        f"Perbarui ruangan '{r.room_nama}' (kapasitas {r.room_kapasitas})",
        admin,
        request=request,
        db=db,
        modul="reservasi",
    )
    db.commit()
    db.refresh(r)
    invalidate_cache("room:")
    invalidate_cache("agenda:")
    broadcast_event("rooms_updated", {"room_id": id})
    broadcast_event("agenda_updated", {"room_id": id})
    return {"status": True, "message": "Ruangan berhasil diperbarui", "data": serialize_room(r)}


@router.delete("/api/room/delete/{id}")
def delete_room(id: int, request: Request, db: Session = Depends(get_db), admin=Depends(require_reservasi_admin)):
    r = db.query(Room).filter(Room.room_id == id).first()
    if not r:
        raise HTTPException(status_code=404, detail="Ruangan tidak ditemukan")
    active_count = db.query(Agenda).filter(
        Agenda.agenda_tempat == str(id),
        Agenda.jenis_agenda.in_([0, 1]),
    ).count()
    if active_count > 0:
        raise HTTPException(
            status_code=400,
            detail=f"Ruangan '{r.room_nama}' tidak dapat dihapus karena masih memiliki {active_count} reservasi terjadwal/aktif.",
        )
    room_nama_del = r.room_nama
    old_img = (r.room_gambar or "").strip()
    db.delete(r)
    db.flush()
    if old_img and old_img.lstrip("/").startswith("images/rooms/"):
        still_used = db.query(Room).filter(Room.room_gambar == old_img).count() > 0
        if not still_used:
            cleanup_media_file(db, old_img, folder="rooms")
    record_audit(
        "HAPUS_RUANG",
        "Room",
        id,
        f"Hapus ruangan '{room_nama_del}'",
        admin,
        request=request,
        db=db,
        modul="reservasi",
    )
    db.commit()
    invalidate_cache("room:")
    invalidate_cache("agenda:")
    broadcast_event("rooms_updated", {"room_id": id, "deleted": True})
    return {"status": True, "message": f"Ruangan '{room_nama_del}' berhasil dihapus"}
