import json
import os
from datetime import datetime
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from config.database import get_db
from config.paths import BACKUP_DIR
from models.tdc_reservasi import Room, Agenda, Slideshow, Setting, Page, PortalUserAccess
from services.rbac_middleware import require_reservasi_admin
from services.reservasi.realtime import broadcast_event

router = APIRouter(tags=["Manajemen TDC - Backup DB"])


@router.get("/api/backup", summary="Daftar Berkas Snapshot Database Reservasi (Admin)")
def list_backups(admin=Depends(require_reservasi_admin)):
    os.makedirs(BACKUP_DIR, exist_ok=True)
    files = []
    for f in sorted(os.listdir(BACKUP_DIR), reverse=True):
        if f.startswith(".") or not (f.endswith(".json") or f.endswith(".db")):
            continue
        fpath = os.path.join(BACKUP_DIR, f)
        if os.path.isfile(fpath):
            stat = os.stat(fpath)
            files.append({
                "file_name": f,
                "file_size": f"{stat.st_size / 1024:.1f} KB",
                "created_at": datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
                "download_url": f"/api/backup/download/{f}",
            })
    return {"status": True, "message": "Daftar cadangan berhasil dimuat", "data": files}


@router.post("/api/backup/create", summary="Buat Snapshot JSON Schema Reservasi (Cloud-Safe)")
@router.get("/api/backup/run", summary="Jalankan Proses Backup (Admin)")
def create_backup(db: Session = Depends(get_db), admin=Depends(require_reservasi_admin)):
    os.makedirs(BACKUP_DIR, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_filename = f"tdc_reservasi_snapshot_{timestamp}.json"
    dest_path = os.path.join(BACKUP_DIR, backup_filename)

    snapshot = {
        "generated_at": datetime.now().isoformat(),
        "schema": "reservasi",
        "rooms": [
            {"room_id": r.room_id, "room_nama": r.room_nama, "room_kapasitas": r.room_kapasitas}
            for r in db.query(Room).order_by(Room.room_id.asc()).all()
        ],
        "agendas": [
            {
                "agenda_id": a.agenda_id,
                "agenda_kode": a.agenda_kode,
                "agenda_nama": a.agenda_nama,
                "agenda_detail": a.agenda_detail,
                "agenda_tempat": a.agenda_tempat,
                "tgl_agenda": a.tgl_agenda,
                "tgl_selesai": a.tgl_selesai,
                "waktu": a.waktu,
                "waktu_selesai": a.waktu_selesai,
                "jenis_agenda": a.jenis_agenda,
                "agenda_pic_nama": a.agenda_pic_nama,
                "agenda_pic_kontak": a.agenda_pic_kontak,
                "agenda_pic_email": a.agenda_pic_email,
                "agenda_pic_nid": a.agenda_pic_nid,
                "user_id": a.user_id,
                "id_jadwal_pelatihan": a.id_jadwal_pelatihan,
            }
            for a in db.query(Agenda).order_by(Agenda.agenda_id.asc()).all()
        ],
        "slideshows": [
            {"slideshow_id": s.slideshow_id, "title_slide": s.title_slide, "deskripsi_slide": s.deskripsi_slide, "image_slide": s.image_slide, "status": s.status}
            for s in db.query(Slideshow).order_by(Slideshow.slideshow_id.asc()).all()
        ],
        "settings": [
            {
                "setting_variable": s.setting_variable,
                "setting_value": "" if (
                    s.setting_variable in {"smtp_password", "ai_api_key", "ai_omniroute_api_key", "ai_gemini_api_key"}
                    or (isinstance(s.setting_value, str) and s.setting_value.startswith("enc:v1:"))
                ) else s.setting_value,
            }
            for s in db.query(Setting).all()
        ],
        "pages": [
            {"page_id": p.page_id, "slug": p.slug, "page_title": p.page_title, "active": p.active}
            for p in db.query(Page).all()
        ],
        "portal_access": [
            {"id_user": p.id_user, "username_nid": p.username_nid, "reservasi_role": p.reservasi_role, "catatan_skenario": p.catatan_skenario}
            for p in db.query(PortalUserAccess).all()
        ],
    }

    with open(dest_path, "w", encoding="utf-8") as fh:
        json.dump(snapshot, fh, ensure_ascii=False, indent=2)

    stat = os.stat(dest_path)
    broadcast_event("backup_updated", {"file_name": backup_filename})
    return {
        "status": True,
        "message": f"Snapshot database '{backup_filename}' berhasil dibuat ({len(snapshot['agendas'])} agenda)",
        "data": {
            "file_name": backup_filename,
            "file_size": f"{stat.st_size / 1024:.1f} KB",
            "download_url": f"/api/backup/download/{backup_filename}",
        },
    }


@router.get("/api/backup/download/{filename}", summary="Unduh Berkas Cadangan (Admin)")
@router.get("/backup/download", summary="Unduh Berkas Cadangan Langsung (Admin)")
def download_backup(filename: Optional[str] = None, db: Session = Depends(get_db), admin=Depends(require_reservasi_admin)):
    os.makedirs(BACKUP_DIR, exist_ok=True)
    if not filename:
        res = create_backup(db=db, admin=admin)
        filename = res["data"]["file_name"]

    safe_name = os.path.basename(filename)
    if safe_name.startswith(".") or not (safe_name.endswith(".json") or safe_name.endswith(".db")):
        raise HTTPException(status_code=400, detail="Nama berkas cadangan tidak valid")

    base_real = os.path.realpath(BACKUP_DIR)
    filepath = os.path.realpath(os.path.join(base_real, safe_name))
    if not filepath.startswith(base_real + os.sep) or not os.path.isfile(filepath):
        raise HTTPException(status_code=404, detail="Berkas cadangan tidak ditemukan")

    return FileResponse(filepath, media_type="application/octet-stream", filename=safe_name)
