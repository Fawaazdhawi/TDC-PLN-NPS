# ============================================================================
# KATEGORI        : BACKEND CONTROLLER - BACKUP & RESTORE RESERVASI
# FUNGSI          : Pembuatan snapshot JSON skema reservasi via StateBackend/Storage
#                   (tanpa tulis /tmp), streaming unduh POST-only, dan restore 2-langkah.
# CARI            : [CARI: backup reservasi, snapshot reservasi, restore reservasi, streaming snapshot]
# TITIK UBAH UTAMA: _snapshot_section_rows, _persist_backup_artifact, list_backups, create_backup, stream_backup_post, preview_reservasi_restore, execute_reservasi_restore
# ============================================================================

import io
import json
import os
from typing import Any, Dict, Iterator, List, Optional
from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import RedirectResponse, StreamingResponse
from sqlalchemy.orm import Session

from config.database import get_db
from config.paths import BACKUP_DIR
from config.settings import settings
from config.timeutil import iso_utc, now_wib
from models.tdc_reservasi import (
    Agenda,
    EmailLogReservasi,
    Page,
    PortalUserAccess,
    PresensiMedia,
    PresensiPeserta,
    Room,
    Setting,
    Slideshow,
    SlideshowMedia,
)
from services.audit_service import record_audit
from services.export_security import build_content_disposition
from services.rbac_middleware import require_reservasi_admin
from services.reservasi.realtime import broadcast_event
from services.restore_service import (
    MAX_WEB_RESTORE_UPLOAD_BYTES,
    execute_restore,
    preview_restore,
)
from services.state_backend import get_state_backend
from services.storage_backend import get_storage_backend, get_storage_backend_for_name
from services.task_queue_backend import get_task_queue_backend
from services.upload_security import read_upload_bytes_sync

router = APIRouter(tags=["Manajemen TDC - Backup DB"])

_BACKUP_INDEX_KEY = "reservasi:backup_index"
_BACKUP_BLOB_PREFIX = "reservasi:backup_blob:"
_BACKUP_RETENTION_SECONDS = 7 * 86400
_MAX_RETAINED_BACKUPS = 10

_REDACTED_SETTING_VARS = frozenset({
    "smtp_password",
    "ai_api_key",
    "ai_omniroute_api_key",
    "ai_gemini_api_key",
    "google_oauth_refresh_token",
    "google_oauth_access_token",
    "google_oauth_client_secret",
})


# Menyaring variabel sensitif (password SMTP, token OAuth, kunci AI, nilai terenkripsi) dari snapshot ekspor
def _mask_setting_value(var_name: str, val: Any) -> Any:
    if var_name in _REDACTED_SETTING_VARS or (isinstance(val, str) and val.startswith("enc:v1:")):
        return ""
    return val


# Mengambil baris snapshot per tabel skema reservasi tanpa memuat kolom biner LargeBinary
def _snapshot_section_rows(db: Session, section: str) -> List[Dict[str, Any]]:
    if section == "rooms":
        return [
            {
                "room_id": r.room_id,
                "room_nama": r.room_nama,
                "room_kapasitas": r.room_kapasitas,
                "room_lantai": r.room_lantai,
                "room_kategori": r.room_kategori,
                "room_lokasi": r.room_lokasi,
                "room_gambar": r.room_gambar,
                "room_warna": r.room_warna,
                "room_fasilitas": r.room_fasilitas,
                "created_at": iso_utc(r.created_at),
                "updated_at": iso_utc(r.updated_at),
            }
            for r in db.query(Room).order_by(Room.room_id.asc()).all()
        ]
    if section == "agendas":
        return [
            {
                "agenda_id": a.agenda_id,
                "agenda_kode": a.agenda_kode,
                "agenda_nama": a.agenda_nama,
                "agenda_detail": a.agenda_detail,
                "agenda_tempat": a.agenda_tempat,
                "room_id": a.room_id,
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
                "presensi_token": a.presensi_token,
                "presensi_wajib_foto": a.presensi_wajib_foto,
                "presensi_token_created_at": iso_utc(a.presensi_token_created_at),
                "estimasi_peserta": a.estimasi_peserta,
                "created_at": iso_utc(a.created_at),
                "updated_at": iso_utc(a.updated_at),
            }
            for a in db.query(Agenda).order_by(Agenda.agenda_id.asc()).all()
        ]
    if section == "presensi_peserta":
        return [
            {
                "presensi_id": p.presensi_id,
                "agenda_id": p.agenda_id,
                "tgl_presensi": p.tgl_presensi,
                "nama_lengkap": p.nama_lengkap,
                "nid": p.nid,
                "nid_norm": p.nid_norm,
                "is_eksternal": p.is_eksternal,
                "unit_bidang": p.unit_bidang,
                "email": p.email,
                "email_norm": p.email_norm,
                "no_hp": p.no_hp,
                "has_foto": p.has_foto,
                "foto_mime": p.foto_mime,
                "foto_size_bytes": p.foto_size_bytes,
                "foto_purged_at": iso_utc(p.foto_purged_at),
                "foto_purged_by": p.foto_purged_by,
                "submitted_ip": p.submitted_ip,
                "user_agent": p.user_agent,
                "submitted_at": iso_utc(p.submitted_at),
            }
            for p in db.query(PresensiPeserta).order_by(PresensiPeserta.presensi_id.asc()).all()
        ]
    if section == "presensi_media":
        rows = (
            db.query(
                PresensiMedia.media_id,
                PresensiMedia.presensi_id,
                PresensiMedia.agenda_id,
                PresensiMedia.storage_backend,
                PresensiMedia.storage_key,
                PresensiMedia.mime_type,
                PresensiMedia.ukuran_bytes,
                PresensiMedia.created_at,
            )
            .order_by(PresensiMedia.media_id.asc())
            .all()
        )
        return [
            {
                "media_id": r[0],
                "presensi_id": r[1],
                "agenda_id": r[2],
                "storage_backend": r[3],
                "storage_key": r[4],
                "mime_type": r[5],
                "ukuran_bytes": r[6],
                "created_at": iso_utc(r[7]),
            }
            for r in rows
        ]
    if section == "slideshows":
        return [
            {
                "slideshow_id": s.slideshow_id,
                "title_slide": s.title_slide,
                "deskripsi_slide": s.deskripsi_slide,
                "image_slide": s.image_slide,
                "status": s.status,
                "created_at": iso_utc(s.created_at),
                "updated_at": iso_utc(s.updated_at),
            }
            for s in db.query(Slideshow).order_by(Slideshow.slideshow_id.asc()).all()
        ]
    if section == "slideshow_media":
        rows = (
            db.query(
                SlideshowMedia.media_id,
                SlideshowMedia.filename,
                SlideshowMedia.mime_type,
                SlideshowMedia.ukuran,
                SlideshowMedia.created_at,
            )
            .order_by(SlideshowMedia.media_id.asc())
            .all()
        )
        return [
            {
                "media_id": r[0],
                "filename": r[1],
                "mime_type": r[2],
                "ukuran": r[3],
                "created_at": iso_utc(r[4]),
            }
            for r in rows
        ]
    if section == "settings":
        return [
            {
                "setting_id": s.setting_id,
                "setting_group": s.setting_group,
                "setting_variable": s.setting_variable,
                "setting_value": _mask_setting_value(s.setting_variable, s.setting_value),
                "setting_description": s.setting_description,
                "updated_at": iso_utc(s.updated_at),
            }
            for s in db.query(Setting).order_by(Setting.setting_id.asc()).all()
        ]
    if section == "pages":
        return [
            {
                "page_id": p.page_id,
                "slug": p.slug,
                "page_title": p.page_title,
                "page_title_en": p.page_title_en,
                "page_body": p.page_body,
                "page_body_en": p.page_body_en,
                "active": p.active,
                "user_id": p.user_id,
                "created_at": iso_utc(p.created_at),
                "updated_at": iso_utc(p.updated_at),
            }
            for p in db.query(Page).order_by(Page.page_id.asc()).all()
        ]
    if section == "portal_access":
        return [
            {
                "id_access": p.id_access,
                "id_user": p.id_user,
                "username_nid": p.username_nid,
                "reservasi_role": p.reservasi_role,
                "can_approve_reservasi": p.can_approve_reservasi,
                "can_manage_master": p.can_manage_master,
                "catatan_skenario": p.catatan_skenario,
                "updated_at": iso_utc(p.updated_at),
            }
            for p in db.query(PortalUserAccess).order_by(PortalUserAccess.id_access.asc()).all()
        ]
    if section == "email_logs":
        return [
            {
                "id_log": e.id_log,
                "agenda_id": e.agenda_id,
                "jenis_email": e.jenis_email,
                "email_tujuan": e.email_tujuan,
                "subjek": e.subjek,
                "transport": e.transport,
                "status_kirim": e.status_kirim,
                "retry_count": e.retry_count,
                "pesan_error": e.pesan_error,
                "created_at": iso_utc(e.created_at),
                "sent_at": iso_utc(e.sent_at),
            }
            for e in db.query(EmailLogReservasi).order_by(EmailLogReservasi.id_log.asc()).all()
        ]
    return []


_SNAPSHOT_SECTIONS = (
    "rooms",
    "agendas",
    "presensi_peserta",
    "presensi_media",
    "slideshows",
    "slideshow_media",
    "settings",
    "pages",
    "portal_access",
    "email_logs",
)


def _iter_snapshot_json_chunks(db: Session) -> Iterator[bytes]:
    """Generator streaming snapshot JSON lengkap per tabel tanpa menyentuh disk/tmp."""
    generated_at = now_wib().isoformat()
    yield f'{{"generated_at":{json.dumps(generated_at)},"schema":"reservasi"'.encode("utf-8")
    for sec in _SNAPSHOT_SECTIONS:
        rows = _snapshot_section_rows(db, sec)
        yield f',"{sec}":['.encode("utf-8")
        for idx, row in enumerate(rows):
            prefix = "," if idx > 0 else ""
            yield (prefix + json.dumps(row, ensure_ascii=False, separators=(",", ":"))).encode("utf-8")
        yield b"]"
    yield b"}"


def _build_snapshot_bytes(db: Session) -> tuple[bytes, int]:
    snapshot = {"generated_at": now_wib().isoformat(), "schema": "reservasi"}
    for sec in _SNAPSHOT_SECTIONS:
        snapshot[sec] = _snapshot_section_rows(db, sec)
    raw_bytes = json.dumps(snapshot, ensure_ascii=False, indent=2).encode("utf-8")
    return raw_bytes, len(snapshot["agendas"])


def _read_backup_index() -> List[Dict[str, Any]]:
    state = get_state_backend()
    raw = state.get_json(_BACKUP_INDEX_KEY)
    if isinstance(raw, dict) and isinstance(raw.get("items"), list):
        return [item for item in raw["items"] if isinstance(item, dict)]
    return []


def _write_backup_index(items: List[Dict[str, Any]]) -> None:
    get_state_backend().set_json(
        _BACKUP_INDEX_KEY,
        {"items": items[:_MAX_RETAINED_BACKUPS]},
        ttl_seconds=_BACKUP_RETENTION_SECONDS,
    )


def _persist_backup_artifact(backup_filename: str, raw_bytes: bytes) -> Dict[str, Any]:
    """Menyimpan snapshot via `DocumentStorageAdapter` atau `StateBackend` (nol `/tmp`)."""
    adapter = get_storage_backend()
    state = get_state_backend()
    created_at_str = now_wib().strftime("%Y-%m-%d %H:%M:%S")
    size_bytes = len(raw_bytes)
    entry: Dict[str, Any] = {
        "file_name": backup_filename,
        "size_bytes": size_bytes,
        "file_size": f"{size_bytes / 1024:.1f} KB",
        "created_at": created_at_str,
        "download_url": f"/api/backup/download/{backup_filename}",
        "storage_backend": adapter.name,
        "storage_key": None,
    }
    if adapter.name != "database_bytea":
        skey = adapter.put_bytes(
            f"backups/reservasi/{backup_filename}",
            raw_bytes,
            content_type="application/json",
        )
        entry["storage_key"] = skey
    else:
        state.set_json(
            f"{_BACKUP_BLOB_PREFIX}{backup_filename}",
            {"content": raw_bytes.decode("utf-8")},
            ttl_seconds=_BACKUP_RETENTION_SECONDS,
        )

    existing = [it for it in _read_backup_index() if it.get("file_name") != backup_filename]
    updated = [entry] + existing
    for evicted in updated[_MAX_RETAINED_BACKUPS:]:
        ev_name = evicted.get("file_name")
        ev_backend = evicted.get("storage_backend")
        ev_key = evicted.get("storage_key")
        if ev_backend and ev_backend != "database_bytea" and ev_key:
            try:
                get_storage_backend_for_name(ev_backend).delete(ev_key)
            except Exception:
                pass
        elif ev_name:
            try:
                state.delete(f"{_BACKUP_BLOB_PREFIX}{ev_name}")
            except Exception:
                pass
    _write_backup_index(updated[:_MAX_RETAINED_BACKUPS])
    return entry


@router.get("/api/backup", summary="Daftar Berkas Snapshot Database Reservasi (Admin)")
def list_backups(admin=Depends(require_reservasi_admin)):
    items = _read_backup_index()
    seen_names = {it.get("file_name") for it in items}
    files: List[Dict[str, Any]] = [
        {
            "file_name": it["file_name"],
            "file_size": it.get("file_size", "0.0 KB"),
            "created_at": it.get("created_at", ""),
            "download_url": it.get("download_url") or f"/api/backup/download/{it['file_name']}",
        }
        for it in items
        if it.get("file_name")
    ]
    if os.path.isdir(BACKUP_DIR):
        for f in sorted(os.listdir(BACKUP_DIR), reverse=True):
            if f in seen_names or f.startswith(".") or not (f.endswith(".json") or f.endswith(".db")):
                continue
            fpath = os.path.join(BACKUP_DIR, f)
            if os.path.isfile(fpath):
                stat = os.stat(fpath)
                files.append({
                    "file_name": f,
                    "file_size": f"{stat.st_size / 1024:.1f} KB",
                    "created_at": now_wib().fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
                    "download_url": f"/api/backup/download/{f}",
                })
    return {
        "status": True,
        "message": "Daftar cadangan berhasil dimuat",
        "restore_enabled": settings.allow_web_db_restore,
        "data": files,
    }


@router.post("/api/backup/create", summary="Buat Snapshot JSON Schema Reservasi (Cloud-Safe)")
def create_backup(
    request: Request,
    db: Session = Depends(get_db),
    admin=Depends(require_reservasi_admin),
):
    timestamp = now_wib().strftime("%Y%m%d_%H%M%S_%f")[:21]
    backup_filename = f"tdc_reservasi_snapshot_{timestamp}.json"

    def _run_snapshot():
        raw_bytes, agenda_count = _build_snapshot_bytes(db)
        entry = _persist_backup_artifact(backup_filename, raw_bytes)
        return entry, agenda_count

    job_id, (entry, agenda_count) = get_task_queue_backend().run_tracked(
        _run_snapshot,
        task_name="reservasi_backup_create",
        owner_user_id=admin.get("id_user"),
    )
    record_audit(
        "BACKUP_RESERVASI",
        "Backup",
        backup_filename,
        f"Snapshot reservasi '{backup_filename}' ({agenda_count} agenda, {entry['file_size']})",
        admin,
        request=request,
        db=db,
        modul="reservasi",
    )
    db.commit()
    broadcast_event("backup_updated", {"file_name": backup_filename})
    return {
        "status": True,
        "job_id": job_id,
        "message": f"Snapshot database '{backup_filename}' berhasil dibuat ({agenda_count} agenda)",
        "data": {
            "file_name": backup_filename,
            "file_size": entry["file_size"],
            "download_url": entry["download_url"],
        },
    }


@router.post("/api/backup/run", summary="Jalankan & Stream Snapshot Backup Reservasi (POST-Only + CSRF + Audit)")
@router.post("/backup/download", summary="Unduh Langsung Snapshot Backup Reservasi (POST-Only + CSRF + Audit)")
def stream_backup_post(
    request: Request,
    db: Session = Depends(get_db),
    admin=Depends(require_reservasi_admin),
):
    timestamp = now_wib().strftime("%Y%m%d_%H%M%S")
    backup_filename = f"tdc_reservasi_snapshot_{timestamp}.json"
    record_audit(
        "BACKUP_RESERVASI",
        "Backup",
        backup_filename,
        f"Streaming snapshot reservasi '{backup_filename}'",
        admin,
        request=request,
        db=db,
        modul="reservasi",
    )
    db.commit()
    return StreamingResponse(
        _iter_snapshot_json_chunks(db),
        media_type="application/json",
        headers={
            "Content-Disposition": build_content_disposition(backup_filename),
            "Cache-Control": "no-store",
        },
    )


@router.get("/api/backup/download/{filename}", summary="Unduh Berkas Cadangan Tersimpan (Read-Only, Admin)")
def download_backup(
    filename: str,
    admin=Depends(require_reservasi_admin),
):
    safe_name = os.path.basename(filename or "")
    if not safe_name or safe_name != filename or safe_name.startswith(".") or not (safe_name.endswith(".json") or safe_name.endswith(".db")):
        raise HTTPException(status_code=400, detail="Nama berkas cadangan tidak valid")

    state = get_state_backend()
    index_items = _read_backup_index()
    meta = next((it for it in index_items if it.get("file_name") == safe_name), None)
    if meta:
        bname = str(meta.get("storage_backend") or "")
        skey = meta.get("storage_key")
        if bname and bname != "database_bytea" and skey:
            adapter = get_storage_backend_for_name(bname)
            if bname in ("s3", "s3_compatible"):
                try:
                    url = adapter.get_presigned_url(skey)
                    if url:
                        return RedirectResponse(url=url, status_code=307, headers={"Cache-Control": "no-store"})
                except Exception:
                    pass
            content = adapter.get_bytes(skey)
            if content is not None:
                return StreamingResponse(
                    io.BytesIO(content),
                    media_type="application/json",
                    headers={"Content-Disposition": build_content_disposition(safe_name), "Cache-Control": "no-store"},
                )
        blob = state.get_json(f"{_BACKUP_BLOB_PREFIX}{safe_name}")
        if isinstance(blob, dict) and isinstance(blob.get("content"), str):
            raw_bytes = blob["content"].encode("utf-8")
            return StreamingResponse(
                io.BytesIO(raw_bytes),
                media_type="application/json",
                headers={"Content-Disposition": build_content_disposition(safe_name), "Cache-Control": "no-store"},
            )

    base_real = os.path.realpath(BACKUP_DIR)
    filepath = os.path.realpath(os.path.join(base_real, safe_name))
    if filepath.startswith(base_real + os.sep) and os.path.isfile(filepath):
        def _file_iter(path: str) -> Iterator[bytes]:
            with open(path, "rb") as fh:
                while True:
                    chunk = fh.read(65536)
                    if not chunk:
                        break
                    yield chunk

        return StreamingResponse(
            _file_iter(filepath),
            media_type="application/octet-stream",
            headers={"Content-Disposition": build_content_disposition(safe_name), "Cache-Control": "no-store"},
        )

    raise HTTPException(status_code=404, detail="Berkas cadangan tidak ditemukan")


@router.post("/api/backup/restore/preview", summary="Dry-Run Pratinjau Pemulihan Snapshot Reservasi (.json)")
def preview_reservasi_restore(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    admin=Depends(require_reservasi_admin),
):
    if not settings.allow_web_db_restore:
        raise HTTPException(
            status_code=403,
            detail="Restore database melalui web dinonaktifkan di lingkungan ini (ALLOW_WEB_DB_RESTORE=0). Gunakan CLI scripts/restore_snapshot.py.",
        )
    raw_bytes = read_upload_bytes_sync(file, max_bytes=MAX_WEB_RESTORE_UPLOAD_BYTES)
    data = preview_restore(db, "reservasi", raw_bytes, current_user=admin)
    return {"status": True, "message": "Pratinjau pemulihan berhasil dianalisis (dry-run).", "data": data}


@router.post("/api/backup/restore/execute", summary="Eksekusi Pemulihan Snapshot Reservasi Atomik (Admin + Step-Up)")
def execute_reservasi_restore(
    request: Request,
    file: UploadFile = File(...),
    preview_token: str = Form(...),
    password: str = Form(...),
    konfirmasi: str = Form(...),
    db: Session = Depends(get_db),
    admin=Depends(require_reservasi_admin),
):
    if not settings.allow_web_db_restore:
        raise HTTPException(
            status_code=403,
            detail="Restore database melalui web dinonaktifkan di lingkungan ini (ALLOW_WEB_DB_RESTORE=0). Gunakan CLI scripts/restore_snapshot.py.",
        )
    raw_bytes = read_upload_bytes_sync(file, max_bytes=MAX_WEB_RESTORE_UPLOAD_BYTES)
    res = execute_restore(
        db,
        "reservasi",
        raw_bytes,
        current_user=admin,
        request=request,
        preview_token=preview_token,
        password=password,
        konfirmasi=konfirmasi,
    )
    return {
        "status": True,
        "message": (
            f"Pemulihan database Reservasi selesai "
            f"(+{res['totals']['inserted']} baru, {res['totals']['updated']} diperbarui)."
        ),
        "data": res,
    }
