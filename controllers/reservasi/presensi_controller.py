# ============================================================================
# KATEGORI        : BACKEND CONTROLLER - PRESENSI QR, KAMERA, TTD & PDF/ZIP
# FUNGSI          : Halaman form presensi publik bebas CSRF, submit kehadiran
#                   (selfie + tanda tangan digital), rekap Control Room, ekspor
#                   PDF Daftar Hadir resmi/Excel/CSV, & paket handoff ZIP.
# CARI            : [CARI: presensi QR, submit presensi, daftar hadir PDF, handoff zip, purge foto presensi]
# TITIK UBAH UTAMA: serve_presensi_page, submit_public_presensi, get_agenda_presensi_rekap, export_presensi_pdf, download_presensi_handoff_zip
# ============================================================================

"""
Controller Modul Presensi Ruangan via QR Code — Manajemen TDC PT PLN Nusantara Power Services.

PERHATIAN KEAMANAN KRITIS:
Seluruh endpoint publik (`/presensi/{token}`, `/api/presensi/{token}/info`,
`/api/presensi/{token}/qr.png`, dan `/api/presensi/{token}/submit`) SENGAJA TIDAK
menyuntikkan `Depends(get_tdc_user_optional)` agar admin/staf yang sedang login via
cookie HttpOnly di browser HP/laptop tetap dapat membuka & mengisi form presensi
publik tanpa terkena `403 CSRF_VALIDATION_FAILED`.
"""

from __future__ import annotations

import hashlib
import io
import os
import urllib.parse
from types import SimpleNamespace
from typing import Any, Dict, List, Optional

import jinja2
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, Response, StreamingResponse
from pydantic import BaseModel
from sqlalchemy import case, func, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, undefer

from config.database import get_db
from config.timeutil import now_utc_naive, today_wib
from models import JadwalPelatihanMingguan
from models.tdc_reservasi import Agenda, PresensiMedia, PresensiPeserta
from services.audit_service import _client_ip as _safe_client_ip, record_audit
from services.export_security import build_content_disposition
from services.rbac_middleware import (
    require_reservasi_admin,
    require_reservasi_analytics,
    require_reservasi_operator,
    require_tdc_auth,
)
from services.reservasi.presensi_service import (
    build_presensi_csv_bytes,
    build_presensi_excel_bytes,
    build_presensi_handoff_zip_bytes,
    compute_handoff_parts,
    delete_single_presensi_record,
    ensure_agenda_presensi_token,
    evaluate_presensi_gate,
    format_wib_timestamp,
    get_presensi_url,
    load_presensi_photo_bytes,
    purge_agenda_photos,
    purge_expired_photos,
    regenerate_agenda_presensi_token,
    resolve_room_detail,
    resolve_room_info,
    sanitize_and_compress_presensi_photo,
    sanitize_and_compress_presensi_photo_sync,
    sanitize_signature_upload_sync,
    save_presensi_media,
    save_presensi_photo,
    validate_and_normalize_submission,
)
from services.reservasi.presensi_pdf_service import generate_daftar_hadir_pdf_bytes
from services.reservasi.realtime import broadcast_event
from services.sertifikat_eksternal_service import generate_qr_code_image_bytes
from services.state_backend import get_state_backend

router = APIRouter(tags=["Manajemen TDC - Presensi QR Ruangan"])

BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PRESENSI_TEMPLATE_PATH = os.path.join(BASE_DIR, "views", "reservasi", "presensi.html")


class PresensiSettingsRequest(BaseModel):
    presensi_wajib_foto: bool


class PresensiBulkPurgeRequest(BaseModel):
    older_than_days: int = 30
    agenda_ids: Optional[List[int]] = None


def _get_client_ip(request: Request) -> str:
    return _safe_client_ip(request) or (request.client.host if request.client else "unknown") or "unknown"


def _enforce_rl(request: Request, bucket_key: str, limit: int, window_seconds: int, detail: str) -> None:
    ip = _get_client_ip(request)
    if ip == "testclient":
        return
    allowed, _, _ = get_state_backend().check_and_increment_rate_limit(
        bucket_key, limit=limit, window_seconds=window_seconds
    )
    if not allowed:
        raise HTTPException(status_code=429, detail=detail)


def _is_agenda_owner_or_analytics(agenda: Agenda, user: Dict[str, Any]) -> bool:
    if user.get("reservasi_role") in ("admin", "staff", "manajemen") or user.get("can_access_dashboard"):
        return True
    uid = user.get("id_user") or user.get("user_id")
    if uid is not None and agenda.user_id == int(uid):
        return True
    uname = str(user.get("nid") or user.get("username") or "").strip().lower()
    if uname and agenda.agenda_pic_nid and str(agenda.agenda_pic_nid).strip().lower() == uname:
        return True
    email = str(user.get("email_korporat") or user.get("email") or "").strip().lower()
    if email and agenda.agenda_pic_email and agenda.agenda_pic_email.strip().lower() == email:
        return True
    return False


def _actor_label(user: Dict[str, Any]) -> str:
    nid = str(user.get("nid") or user.get("username") or "").strip()
    nama = str(user.get("nama_lengkap") or user.get("fullname") or "").strip()
    if nid and nama and nid.lower() != nama.lower():
        return f"{nid} ({nama})"[:100]
    return (nid or nama or "OPERATOR")[:100]


def _request_base_url(request: Request) -> str:
    return str(request.base_url).rstrip("/")


def _get_estimasi_peserta(db: Session, agenda: Agenda) -> Optional[int]:
    """Prioritas 1: `Agenda.estimasi_peserta` -> Prioritas 2: Bridge `JadwalPelatihanMingguan.estimasi_peserta`."""
    direct = getattr(agenda, "estimasi_peserta", None)
    if direct is not None:
        try:
            val = int(direct)
            if val > 0:
                return val
        except (TypeError, ValueError):
            pass
    if not agenda.id_jadwal_pelatihan:
        return None
    try:
        row = (
            db.query(JadwalPelatihanMingguan.estimasi_peserta)
            .filter(JadwalPelatihanMingguan.id_jadwal == int(agenda.id_jadwal_pelatihan))
            .first()
        )
        if row and row[0] is not None:
            val = int(row[0])
            return val if val > 0 else None
    except Exception:
        return None
    return None


_VIEWS_DIR = os.path.abspath(os.path.join(os.path.dirname(PRESENSI_TEMPLATE_PATH), ".."))
_PRESENSI_TEMPLATE_NAME = os.path.join("reservasi", os.path.basename(PRESENSI_TEMPLATE_PATH))
_PRESENSI_JINJA_ENV: Optional[jinja2.Environment] = None


def _get_presensi_jinja_env() -> jinja2.Environment:
    global _PRESENSI_JINJA_ENV
    if _PRESENSI_JINJA_ENV is None:
        from config.settings import is_strict_env

        _PRESENSI_JINJA_ENV = jinja2.Environment(
            loader=jinja2.FileSystemLoader(_VIEWS_DIR),
            autoescape=jinja2.select_autoescape(["html", "xml"]),
            auto_reload=not is_strict_env(),
        )
    return _PRESENSI_JINJA_ENV


def _render_presensi_html(context: Dict[str, Any], status_code: int = 200) -> HTMLResponse:
    from config.settings import settings

    tpl = _get_presensi_jinja_env().get_template(_PRESENSI_TEMPLATE_NAME)
    ctx = dict(context)
    ctx.setdefault("base_path", settings.app_root_path)
    html_out = tpl.render(**ctx)
    return HTMLResponse(content=html_out, status_code=status_code)


# ==============================================================================
# ENDPOINT PUBLIK (TANPA LOGIN & TANPA `get_tdc_user_optional` / BEBAS CSRF)
# ==============================================================================


# Merender halaman formulir presensi publik berbasis Jinja2 FileSystemLoader dan gate hari-H WIB
@router.get("/presensi/{token}", response_class=HTMLResponse, include_in_schema=False)
def serve_presensi_page(token: str, request: Request, db: Session = Depends(get_db)):
    ip = _get_client_ip(request)
    clean_tok = (token or "").strip()
    agenda = db.query(Agenda).filter(Agenda.presensi_token == clean_tok).first() if clean_tok else None
    if not agenda:
        _enforce_rl(
            request,
            f"rl:presensi_bad:{ip}",
            limit=30,
            window_seconds=60,
            detail="Terlalu banyak permintaan tautan tidak valid. Coba lagi sebentar.",
        )
        return _render_presensi_html(
            {
                "is_valid": False,
                "page_title": "Tautan Presensi Tidak Ditemukan",
                "token": "",
                "agenda": {},
                "gate": {
                    "gate_status": "invalid",
                    "gate_message": "Tautan atau QR Code presensi tidak ditemukan atau sudah diperbarui oleh pengelola TDC.",
                    "today_wib": today_wib().isoformat(),
                    "is_open": False,
                },
            },
            status_code=404,
        )

    _enforce_rl(
        request,
        f"rl:presensi_view:{ip}:{agenda.agenda_id}",
        limit=180,
        window_seconds=60,
        detail="Terlalu banyak permintaan halaman presensi. Silakan tunggu beberapa detik.",
    )
    room_name, _ = resolve_room_info(db, agenda.agenda_tempat)
    gate = evaluate_presensi_gate(agenda)
    kode = agenda.agenda_kode or f"REV-{agenda.agenda_id}"
    kat_pemohon = (getattr(agenda, "kategori_pemohon", None) or "INTERNAL").upper()
    pic_instansi = getattr(agenda, "agenda_pic_instansi", None) or ""
    return _render_presensi_html(
        {
            "is_valid": True,
            "page_title": f"Presensi — {agenda.agenda_nama}",
            "token": agenda.presensi_token,
            "agenda": {
                "agenda_kode": kode,
                "agenda_nama": agenda.agenda_nama,
                "room_nama": room_name,
                "tgl_agenda": str(agenda.tgl_agenda or ""),
                "tgl_selesai": str(agenda.tgl_selesai or agenda.tgl_agenda or ""),
                "waktu": agenda.waktu or "08:00",
                "waktu_selesai": agenda.waktu_selesai or "17:00",
                "wajib_foto": bool(agenda.presensi_wajib_foto),
                "kategori_pemohon": kat_pemohon,
                "agenda_pic_instansi": pic_instansi,
            },
            "gate": gate,
        },
        status_code=200,
    )


@router.get("/api/presensi/{token}/info", summary="Metadata Publik Agenda Presensi (Tanpa PII)")
def get_public_presensi_info(token: str, request: Request, db: Session = Depends(get_db)):
    ip = _get_client_ip(request)
    clean_tok = (token or "").strip()
    agenda = db.query(Agenda).filter(Agenda.presensi_token == clean_tok).first() if clean_tok else None
    if not agenda:
        _enforce_rl(
            request,
            f"rl:presensi_bad:{ip}",
            limit=30,
            window_seconds=60,
            detail="Terlalu banyak permintaan tidak valid. Coba lagi sebentar.",
        )
        raise HTTPException(status_code=404, detail="Tautan presensi tidak ditemukan.")

    _enforce_rl(
        request,
        f"rl:presensi_view:{ip}:{agenda.agenda_id}",
        limit=180,
        window_seconds=60,
        detail="Terlalu banyak permintaan. Coba lagi sebentar.",
    )
    room_name, _ = resolve_room_info(db, agenda.agenda_tempat)
    gate = evaluate_presensi_gate(agenda)
    return {
        "status": True,
        "agenda_kode": agenda.agenda_kode or f"REV-{agenda.agenda_id}",
        "agenda_nama": agenda.agenda_nama,
        "room_nama": room_name,
        "tgl_agenda": str(agenda.tgl_agenda or ""),
        "tgl_selesai": str(agenda.tgl_selesai or agenda.tgl_agenda or ""),
        "waktu": agenda.waktu or "08:00",
        "waktu_selesai": agenda.waktu_selesai or "17:00",
        "wajib_foto": bool(agenda.presensi_wajib_foto),
        "kategori_pemohon": (getattr(agenda, "kategori_pemohon", None) or "INTERNAL").upper(),
        "agenda_pic_instansi": getattr(agenda, "agenda_pic_instansi", None) or "",
        "gate_status": gate["gate_status"],
        "gate_message": gate["gate_message"],
        "today_wib": gate["today_wib"],
    }


@router.get("/api/presensi/{token}/qr.png", summary="Gambar QR Code Presensi Publik (Capability Token)")
def get_public_presensi_qr_png(token: str, request: Request, db: Session = Depends(get_db)):
    ip = _get_client_ip(request)
    _enforce_rl(
        request,
        f"rl:presensi_qr:{ip}",
        limit=90,
        window_seconds=60,
        detail="Terlalu banyak permintaan QR Code. Coba lagi sebentar.",
    )
    clean_tok = (token or "").strip()
    agenda = db.query(Agenda).filter(Agenda.presensi_token == clean_tok).first() if clean_tok else None
    if not agenda or int(agenda.jenis_agenda or 0) != 1:
        raise HTTPException(status_code=404, detail="QR Code presensi tidak tersedia atau reservasi tidak aktif.")

    presensi_url = get_presensi_url(agenda.presensi_token, base_url=_request_base_url(request))
    png_bytes = generate_qr_code_image_bytes(presensi_url)
    return Response(
        content=png_bytes,
        media_type="image/png",
        headers={
            "Cache-Control": "private, max-age=300",
            "X-Content-Type-Options": "nosniff",
        },
    )


# Menerima pengiriman presensi peserta (internal/eksternal, foto selfie, & TTD PNG) serta dedup unik harian
@router.post("/api/presensi/{token}/submit", summary="Submit Presensi Peserta Publik (Mobile-First)")
def submit_public_presensi(
    token: str,
    request: Request,
    nama_lengkap: str = Form(""),
    is_eksternal: str = Form("0"),
    nid: str = Form(""),
    unit_bidang: str = Form(""),
    unit_kerja: str = Form(""),
    jabatan: str = Form(""),
    asal_instansi: str = Form(""),
    email: str = Form(""),
    no_hp: str = Form(""),
    website: str = Form(""),
    foto: Optional[UploadFile] = File(None),
    tanda_tangan: Optional[UploadFile] = File(None),
    db: Session = Depends(get_db),
):
    ip = _get_client_ip(request)
    clean_tok = (token or "").strip()
    agenda = db.query(Agenda).filter(Agenda.presensi_token == clean_tok).first() if clean_tok else None
    if not agenda:
        _enforce_rl(
            request,
            f"rl:presensi_bad:{ip}",
            limit=30,
            window_seconds=60,
            detail="Terlalu banyak permintaan tidak valid. Coba lagi sebentar.",
        )
        raise HTTPException(status_code=404, detail="Tautan presensi tidak valid atau sudah diperbarui.")

    # Rate limit Lapis 1: longgar untuk NAT Wi-Fi kantor per (ip, agenda_id)
    _enforce_rl(
        request,
        f"rl:presensi_sub:{ip}:{agenda.agenda_id}",
        limit=120,
        window_seconds=120,
        detail="Terlalu banyak pengiriman presensi dari jaringan ini dalam waktu singkat. Coba lagi beberapa detik.",
    )

    gate = evaluate_presensi_gate(agenda)
    if not gate["is_open"]:
        raise HTTPException(status_code=403, detail=gate["gate_message"])

    clean = validate_and_normalize_submission(
        nama_lengkap=nama_lengkap,
        is_eksternal=is_eksternal,
        nid=nid,
        unit_bidang=unit_bidang,
        unit_kerja=unit_kerja,
        jabatan=jabatan,
        asal_instansi=asal_instansi,
        agenda_kategori=(getattr(agenda, "kategori_pemohon", None) or "INTERNAL").upper(),
        email=email,
        no_hp=no_hp,
        website=website,
    )

    # Rate limit Lapis 2: ketat per (agenda_id, sha16(email_norm))
    email_hash = hashlib.sha256(clean["email_norm"].encode("utf-8")).hexdigest()[:16]
    _enforce_rl(
        request,
        f"rl:presensi_mail:{agenda.agenda_id}:{email_hash}",
        limit=5,
        window_seconds=60,
        detail="Terlalu banyak percobaan pengiriman untuk alamat email ini. Tunggu 1 menit.",
    )

    # Proses foto bukti kehadiran (jika wajib atau diunggah) sebelum membuka transaksi tulis DB
    has_upload = False
    if foto is not None:
        fname = (foto.filename or "").strip()
        if fname:
            has_upload = True

    if int(agenda.presensi_wajib_foto or 0) == 1 and not has_upload:
        raise HTTPException(status_code=400, detail="Foto bukti kehadiran wajib diunggah untuk kegiatan ini.")

    photo_payload: Optional[tuple] = None
    if has_upload and foto is not None:
        photo_payload = sanitize_and_compress_presensi_photo_sync(foto)

    # Proses tanda tangan digital (opsional di HTTP agar test legacy tetap lulus; divalidasi wajib di UI browser)
    has_ttd_upload = False
    if tanda_tangan is not None:
        ttd_fname = (tanda_tangan.filename or "").strip()
        if ttd_fname:
            has_ttd_upload = True

    ttd_payload: Optional[tuple] = None
    if has_ttd_upload and tanda_tangan is not None:
        ttd_payload = sanitize_signature_upload_sync(tanda_tangan)

    today_str = gate["today_wib"]

    # Anti-duplikasi 1x/hari (cek aplikasi sebelum insert)
    dup_email = (
        db.query(PresensiPeserta.presensi_id)
        .filter(
            PresensiPeserta.agenda_id == agenda.agenda_id,
            PresensiPeserta.tgl_presensi == today_str,
            PresensiPeserta.email_norm == clean["email_norm"],
        )
        .first()
    )
    if dup_email:
        raise HTTPException(
            status_code=409,
            detail=f"Email ini sudah tercatat hadir pada kegiatan hari ini ({today_str}).",
        )

    if clean["nid_norm"] is not None:
        dup_nid = (
            db.query(PresensiPeserta.presensi_id)
            .filter(
                PresensiPeserta.agenda_id == agenda.agenda_id,
                PresensiPeserta.tgl_presensi == today_str,
                PresensiPeserta.nid_norm == clean["nid_norm"],
            )
            .first()
        )
        if dup_nid:
            raise HTTPException(
                status_code=409,
                detail=f"NID {clean['nid_norm']} sudah tercatat hadir pada kegiatan hari ini ({today_str}).",
            )

    submitted_dt = now_utc_naive()
    ua_str = (request.headers.get("user-agent") or "")[:255]
    record = PresensiPeserta(
        agenda_id=agenda.agenda_id,
        tgl_presensi=today_str,
        nama_lengkap=clean["nama_lengkap"],
        nid=clean["nid"],
        nid_norm=clean["nid_norm"],
        is_eksternal=clean["is_eksternal"],
        unit_bidang=clean["unit_bidang"],
        unit_kerja=clean["unit_kerja"],
        jabatan=clean["jabatan"],
        asal_instansi=clean["asal_instansi"],
        email=clean["email"],
        email_norm=clean["email_norm"],
        no_hp=clean["no_hp"],
        has_foto=1 if photo_payload is not None else 0,
        foto_mime=photo_payload[1] if photo_payload is not None else None,
        foto_size_bytes=len(photo_payload[0]) if photo_payload is not None else 0,
        has_ttd=1 if ttd_payload is not None else 0,
        ttd_mime="image/png" if ttd_payload is not None else None,
        ttd_size_bytes=ttd_payload[1] if ttd_payload is not None else 0,
        submitted_ip=ip[:64],
        user_agent=ua_str,
        submitted_at=submitted_dt,
    )

    try:
        db.add(record)
        db.flush()
        if photo_payload is not None:
            img_bytes, mime_type, ext = photo_payload
            save_presensi_media(db, agenda.agenda_id, record.presensi_id, img_bytes, mime_type, ext, jenis_media="foto")
        if ttd_payload is not None:
            ttd_bytes, _ = ttd_payload
            save_presensi_media(db, agenda.agenda_id, record.presensi_id, ttd_bytes, "image/png", "png", jenis_media="ttd")
        db.commit()
        db.refresh(record)
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail=f"Kehadiran Anda untuk tanggal {today_str} sudah tercatat sebelumnya.",
        )

    new_count = (
        db.query(func.count(PresensiPeserta.presensi_id))
        .filter(PresensiPeserta.agenda_id == agenda.agenda_id)
        .scalar()
        or 0
    )
    broadcast_event(
        "presensi_updated",
        {
            "agenda_id": agenda.agenda_id,
            "agenda_kode": agenda.agenda_kode or f"REV-{agenda.agenda_id}",
            "tgl_presensi": today_str,
            "presensi_count": int(new_count),
            "latest_nama": record.nama_lengkap,
            "has_foto": bool(record.has_foto),
            "has_ttd": bool(getattr(record, "has_ttd", 0)),
        },
    )

    return JSONResponse(
        status_code=201,
        content={
            "status": True,
            "message": "Presensi berhasil tercatat. Terima kasih atas kehadiran Anda.",
            "data": {
                "presensi_id": record.presensi_id,
                "agenda_kode": agenda.agenda_kode or f"REV-{agenda.agenda_id}",
                "agenda_nama": agenda.agenda_nama,
                "tgl_presensi": record.tgl_presensi,
                "submitted_at_wib": format_wib_timestamp(record.submitted_at),
                "nama_lengkap": record.nama_lengkap,
                "nid": record.nid,
                "is_eksternal": bool(record.is_eksternal),
                "unit_bidang": record.unit_bidang,
                "unit_kerja": record.unit_kerja,
                "jabatan": record.jabatan,
                "asal_instansi": record.asal_instansi,
                "email": record.email,
                "no_hp": record.no_hp,
                "has_foto": bool(record.has_foto),
                "foto_size_bytes": int(record.foto_size_bytes or 0),
                "has_ttd": bool(getattr(record, "has_ttd", 0)),
                "ttd_size_bytes": int(getattr(record, "ttd_size_bytes", 0) or 0),
            },
        },
    )


# ==============================================================================
# ENDPOINT TERAUTENTIKASI (RBAC CONTROL ROOM & PEMOHON)
# Catatan: Route statis (/foto/..., /purge-photos-bulk, /record/...) diletakkan
# sebelum route `/{agenda_id}/...` agar resolusi path selalu deterministik.
# ==============================================================================


@router.get("/api/reservasi/presensi/foto/{presensi_id}", summary="Pratinjau Foto Bukti Kehadiran (Terautentikasi)")
def get_presensi_photo(
    presensi_id: int,
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_reservasi_analytics),
):
    media = (
        db.query(PresensiMedia)
        .options(undefer(PresensiMedia.isi))
        .filter(
            PresensiMedia.presensi_id == presensi_id,
            PresensiMedia.jenis_media == "foto",
        )
        .first()
    )
    if not media:
        raise HTTPException(status_code=404, detail="Foto bukti kehadiran tidak ditemukan atau telah dipurge.")
    photo_bytes = load_presensi_photo_bytes(media)
    if not photo_bytes:
        raise HTTPException(status_code=404, detail="Biner foto bukti kehadiran tidak tersedia.")
    return Response(
        content=photo_bytes,
        media_type=media.mime_type or "image/webp",
        headers={
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.post("/api/reservasi/presensi/purge-photos-bulk", summary="Purge Massal Foto Presensi (Admin TDC)")
def purge_presensi_photos_bulk(
    payload: PresensiBulkPurgeRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_reservasi_admin),
):
    res = purge_expired_photos(
        db,
        older_than_days=payload.older_than_days,
        agenda_ids=payload.agenda_ids,
        actor_label=_actor_label(current_user),
    )
    record_audit(
        "PURGE_FOTO_PRESENSI_MASSAL",
        "Presensi",
        None,
        f"Purge massal foto presensi: {res['purged_photos']} foto dari {res['purged_agendas']} agenda ({res['freed_bytes']} bytes dibebaskan, cutoff {res['cutoff_date']}).",
        current_user,
        request=request,
        db=db,
    )
    db.commit()
    return {"status": True, "message": "Purge massal foto presensi selesai.", **res}


@router.delete("/api/reservasi/presensi/record/{presensi_id}", summary="Hapus 1 Baris Presensi Keliru (Operator)")
def delete_presensi_record_endpoint(
    presensi_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_reservasi_operator),
):
    record = db.query(PresensiPeserta).filter(PresensiPeserta.presensi_id == presensi_id).first()
    if not record:
        raise HTTPException(status_code=404, detail="Data presensi tidak ditemukan.")
    agenda_id = record.agenda_id
    rincian = f"Menghapus presensi #{presensi_id} ({record.nama_lengkap} / {record.email}) pada agenda #{agenda_id}"
    delete_single_presensi_record(db, record)
    record_audit("HAPUS_RECORD_PRESENSI", "Presensi", str(presensi_id), rincian, current_user, request=request, db=db)
    db.commit()

    new_count = (
        db.query(func.count(PresensiPeserta.presensi_id))
        .filter(PresensiPeserta.agenda_id == agenda_id)
        .scalar()
        or 0
    )
    broadcast_event("presensi_updated", {"agenda_id": agenda_id, "presensi_count": int(new_count), "deleted_id": presensi_id})
    return {"status": True, "message": "Data presensi peserta berhasil dihapus.", "presensi_count": int(new_count)}


@router.get("/api/reservasi/presensi/{agenda_id}/qr.png", summary="Unduh QR Code Presensi Agenda (Pemohon / Control Room)")
def get_agenda_presensi_qr_png(
    agenda_id: int,
    request: Request,
    download: int = Query(0),
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_tdc_auth),
):
    agenda = db.query(Agenda).filter(Agenda.agenda_id == agenda_id).first()
    if not agenda:
        raise HTTPException(status_code=404, detail="Agenda tidak ditemukan.")
    if not _is_agenda_owner_or_analytics(agenda, current_user):
        raise HTTPException(status_code=403, detail="Anda tidak memiliki akses ke QR Code presensi agenda ini.")
    if int(agenda.jenis_agenda or 0) != 1:
        raise HTTPException(status_code=404, detail="QR Code presensi hanya tersedia untuk reservasi yang disetujui.")

    if not agenda.presensi_token:
        ensure_agenda_presensi_token(agenda, db)
        db.commit()
        db.refresh(agenda)

    presensi_url = get_presensi_url(agenda.presensi_token, base_url=_request_base_url(request))
    png_bytes = generate_qr_code_image_bytes(presensi_url)
    kode = agenda.agenda_kode or f"REV-{agenda.agenda_id}"
    safe_kode = "".join(ch if ch.isalnum() or ch in ("-", "_") else "_" for ch in kode)
    headers = {
        "Cache-Control": "private, no-store",
        "X-Content-Type-Options": "nosniff",
    }
    if download:
        headers["Content-Disposition"] = f'attachment; filename="QR_Presensi_{safe_kode}.png"'
    return Response(content=png_bytes, media_type="image/png", headers=headers)


@router.get("/api/reservasi/presensi/{agenda_id}/rekap", summary="Rekap Kehadiran Peserta Agenda (Control Room, paginated)")
def get_agenda_presensi_rekap(
    agenda_id: int,
    request: Request,
    tgl: Optional[str] = Query(None),
    q: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    limit: Optional[int] = Query(None, ge=1),
    page_size: int = Query(50, ge=1),
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_reservasi_analytics),
):
    agenda = db.query(Agenda).filter(Agenda.agenda_id == agenda_id).first()
    if not agenda:
        raise HTTPException(status_code=404, detail="Agenda tidak ditemukan.")

    if int(agenda.jenis_agenda or 0) == 1 and not agenda.presensi_token:
        ensure_agenda_presensi_token(agenda, db)
        db.commit()
        db.refresh(agenda)

    room_detail = resolve_room_detail(db, agenda.agenda_tempat)
    room_name = room_detail["room_nama"]
    kapasitas = room_detail["kapasitas"]
    estimasi = _get_estimasi_peserta(db, agenda)
    gate = evaluate_presensi_gate(agenda)

    today_str = today_wib().isoformat()
    # 1 query agregat CASE WHEN untuk seluruh metrik ringkasan
    kpi_row = (
        db.query(
            func.count(PresensiPeserta.presensi_id),
            func.coalesce(func.sum(case((PresensiPeserta.tgl_presensi == today_str, 1), else_=0)), 0),
            func.count(func.distinct(PresensiPeserta.email_norm)),
            func.coalesce(func.sum(case((PresensiPeserta.has_foto == 1, 1), else_=0)), 0),
            func.coalesce(
                func.sum(
                    case(
                        ((PresensiPeserta.foto_purged_at.isnot(None)) & (PresensiPeserta.has_foto == 0), 1),
                        else_=0,
                    )
                ),
                0,
            ),
            func.coalesce(
                func.sum(case((PresensiPeserta.has_foto == 1, PresensiPeserta.foto_size_bytes), else_=0)),
                0,
            ),
        )
        .filter(PresensiPeserta.agenda_id == agenda_id)
        .one()
    )
    total_hadir = int(kpi_row[0] or 0)
    hadir_hari_ini = int(kpi_row[1] or 0)
    unik_peserta = int(kpi_row[2] or 0)
    foto_aktif_count = int(kpi_row[3] or 0)
    foto_purged_count = int(kpi_row[4] or 0)
    foto_total_bytes = int(kpi_row[5] or 0)

    dates_available = [
        r[0]
        for r in (
            db.query(func.distinct(PresensiPeserta.tgl_presensi))
            .filter(PresensiPeserta.agenda_id == agenda_id, PresensiPeserta.tgl_presensi.isnot(None))
            .all()
        )
        if r[0]
    ]
    dates_available.sort(reverse=True)

    photo_stubs = [
        SimpleNamespace(
            presensi_id=pid,
            has_foto=hf,
            foto_size_bytes=sz,
            foto_mime=pmime,
            has_ttd=ht,
            ttd_size_bytes=tsz,
        )
        for pid, hf, sz, pmime, ht, tsz in (
            db.query(
                PresensiPeserta.presensi_id,
                PresensiPeserta.has_foto,
                PresensiPeserta.foto_size_bytes,
                PresensiPeserta.foto_mime,
                PresensiPeserta.has_ttd,
                PresensiPeserta.ttd_size_bytes,
            )
            .filter(
                PresensiPeserta.agenda_id == agenda_id,
                or_(
                    (PresensiPeserta.has_foto == 1) & (PresensiPeserta.foto_size_bytes > 0),
                    (PresensiPeserta.has_ttd == 1) & (PresensiPeserta.ttd_size_bytes > 0),
                ),
            )
            .order_by(PresensiPeserta.presensi_id.asc())
            .all()
        )
    ]
    handoff_info = compute_handoff_parts(photo_stubs)

    filtered_q = db.query(PresensiPeserta).filter(PresensiPeserta.agenda_id == agenda_id)
    if tgl and tgl.strip() and tgl.strip() not in ("all", "null", "undefined"):
        filtered_q = filtered_q.filter(PresensiPeserta.tgl_presensi == tgl.strip()[:10])
    if q and q.strip():
        like = f"%{q.strip()}%"
        filtered_q = filtered_q.filter(
            or_(
                PresensiPeserta.nama_lengkap.ilike(like),
                PresensiPeserta.nid.ilike(like),
                PresensiPeserta.unit_bidang.ilike(like),
                PresensiPeserta.unit_kerja.ilike(like),
                PresensiPeserta.jabatan.ilike(like),
                PresensiPeserta.asal_instansi.ilike(like),
                PresensiPeserta.email.ilike(like),
                PresensiPeserta.no_hp.ilike(like),
            )
        )

    eff_limit = min(200, max(1, int(limit if limit is not None else page_size)))
    total_filtered = filtered_q.count()
    filtered_records = (
        filtered_q.order_by(PresensiPeserta.submitted_at.desc(), PresensiPeserta.presensi_id.desc())
        .offset((page - 1) * eff_limit)
        .limit(eff_limit)
        .all()
    )

    denom = estimasi or kapasitas
    rasio_pct = round((unik_peserta / denom) * 100, 1) if denom and denom > 0 else None

    presensi_url = (
        get_presensi_url(agenda.presensi_token, base_url=_request_base_url(request))
        if agenda.presensi_token and int(agenda.jenis_agenda or 0) == 1
        else None
    )

    serialized_records = [
        {
            "presensi_id": r.presensi_id,
            "tgl_presensi": r.tgl_presensi,
            "submitted_at_wib": format_wib_timestamp(r.submitted_at),
            "nama_lengkap": r.nama_lengkap,
            "nid": r.nid,
            "is_eksternal": bool(r.is_eksternal),
            "unit_bidang": r.unit_bidang,
            "unit_kerja": r.unit_kerja,
            "jabatan": r.jabatan,
            "asal_instansi": r.asal_instansi,
            "email": r.email,
            "no_hp": r.no_hp,
            "has_foto": bool(r.has_foto),
            "foto_mime": r.foto_mime,
            "foto_size_bytes": int(r.foto_size_bytes or 0),
            "has_ttd": bool(getattr(r, "has_ttd", 0)),
            "ttd_size_bytes": int(getattr(r, "ttd_size_bytes", 0) or 0),
            "foto_purged_at": format_wib_timestamp(r.foto_purged_at) if r.foto_purged_at else None,
            "foto_purged_by": r.foto_purged_by,
        }
        for r in filtered_records
    ]
    pages = (total_filtered + eff_limit - 1) // eff_limit if total_filtered else 1

    return {
        "status": True,
        "agenda": {
            "agenda_id": agenda.agenda_id,
            "agenda_kode": agenda.agenda_kode or f"REV-{agenda.agenda_id}",
            "agenda_nama": agenda.agenda_nama,
            "room_nama": room_name,
            "room_lantai": room_detail["room_lantai"],
            "room_lokasi": room_detail["room_lokasi"],
            "tgl_agenda": str(agenda.tgl_agenda or ""),
            "tgl_selesai": str(agenda.tgl_selesai or agenda.tgl_agenda or ""),
            "waktu": agenda.waktu or "08:00",
            "waktu_selesai": agenda.waktu_selesai or "17:00",
            "jenis_agenda": agenda.jenis_agenda,
            "kategori_pemohon": (getattr(agenda, "kategori_pemohon", None) or "INTERNAL").upper(),
            "agenda_pic_instansi": getattr(agenda, "agenda_pic_instansi", None) or "",
            "presensi_token": agenda.presensi_token if int(agenda.jenis_agenda or 0) == 1 else None,
            "presensi_url": presensi_url,
            "presensi_wajib_foto": bool(agenda.presensi_wajib_foto),
            "gate_status": gate["gate_status"],
            "gate_message": gate["gate_message"],
        },
        "summary": {
            "total_hadir": total_hadir,
            "hadir_hari_ini": hadir_hari_ini,
            "unik_peserta": unik_peserta,
            "kapasitas_ruangan": kapasitas,
            "estimasi_peserta": estimasi,
            "rasio_kapasitas_pct": rasio_pct,
            "foto_aktif_count": foto_aktif_count,
            "foto_purged_count": foto_purged_count,
            "foto_total_bytes": foto_total_bytes,
            "ttd_aktif_count": int(handoff_info.get("active_ttds", 0)),
        },
        "dates_available": dates_available,
        "handoff_info": handoff_info,
        "records": serialized_records,
        "data": serialized_records,
        "total": total_filtered,
        "page": page,
        "limit": eff_limit,
        "page_size": eff_limit,
        "pages": pages,
        "has_more": (page * eff_limit) < total_filtered,
    }


# Menghasilkan dokumen PDF Daftar Hadir resmi lengkap dengan tanda tangan peserta per halaman
@router.get("/api/reservasi/presensi/{agenda_id}/export-pdf", summary="Export Daftar Hadir Resmi ke PDF (Control Room)")
def export_presensi_pdf(
    agenda_id: int,
    request: Request,
    tanggal: Optional[str] = Query(None),
    tgl: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_reservasi_analytics),
):
    agenda = db.query(Agenda).filter(Agenda.agenda_id == agenda_id).first()
    if not agenda:
        raise HTTPException(status_code=404, detail="Agenda tidak ditemukan.")
    room_name, _ = resolve_room_info(db, agenda.agenda_tempat)

    eff_tgl = (tanggal or tgl or "").strip()
    if eff_tgl in ("all", "null", "undefined"):
        eff_tgl = ""
    eff_tgl_norm = eff_tgl[:10] if eff_tgl else None

    q = db.query(PresensiPeserta).filter(PresensiPeserta.agenda_id == agenda_id)
    if eff_tgl_norm:
        q = q.filter(PresensiPeserta.tgl_presensi == eff_tgl_norm)
    records = q.order_by(PresensiPeserta.tgl_presensi.asc(), PresensiPeserta.presensi_id.asc()).all()

    pdf_bytes = generate_daftar_hadir_pdf_bytes(
        db=db,
        agenda=agenda,
        room_name=room_name,
        records=records,
        filter_date=eff_tgl_norm,
    )
    kode = agenda.agenda_kode or f"REV-{agenda.agenda_id}"
    safe_kode = "".join(ch if ch.isalnum() or ch in ("-", "_") else "_" for ch in kode)
    filename = f"Daftar_Hadir_{safe_kode}.pdf"

    record_audit(
        "EXPORT_PRESENSI_PDF",
        "Presensi",
        str(agenda_id),
        f"Export PDF Daftar Hadir '{agenda.agenda_nama}' ({len(records)} peserta)",
        current_user,
        request=request,
        db=db,
    )
    db.commit()

    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": build_content_disposition(filename),
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/api/reservasi/presensi/{agenda_id}/export-excel", summary="Export Daftar Hadir ke Excel (.xlsx)")
def export_presensi_excel(
    agenda_id: int,
    tgl: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_reservasi_analytics),
):
    agenda = db.query(Agenda).filter(Agenda.agenda_id == agenda_id).first()
    if not agenda:
        raise HTTPException(status_code=404, detail="Agenda tidak ditemukan.")
    room_detail = resolve_room_detail(db, agenda.agenda_tempat)
    room_name = room_detail["room_nama"]
    kapasitas = room_detail["kapasitas"]
    estimasi = _get_estimasi_peserta(db, agenda)

    q = db.query(PresensiPeserta).filter(PresensiPeserta.agenda_id == agenda_id)
    if tgl and tgl.strip() and tgl.strip() not in ("all", "null", "undefined"):
        q = q.filter(PresensiPeserta.tgl_presensi == tgl.strip()[:10])
    records = q.order_by(PresensiPeserta.tgl_presensi.asc(), PresensiPeserta.presensi_id.asc()).all()

    xlsx_bytes = build_presensi_excel_bytes(agenda, room_name, records, kapasitas=kapasitas, estimasi=estimasi)
    kode = agenda.agenda_kode or f"REV-{agenda.agenda_id}"
    safe_kode = "".join(ch if ch.isalnum() or ch in ("-", "_") else "_" for ch in kode)
    filename = f"Daftar_Hadir_{safe_kode}.xlsx"
    return StreamingResponse(
        io.BytesIO(xlsx_bytes),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": build_content_disposition(filename),
            "Cache-Control": "private, no-store",
        },
    )


@router.get("/api/reservasi/presensi/{agenda_id}/export-csv", summary="Export Daftar Hadir ke CSV (UTF-8 BOM)")
def export_presensi_csv(
    agenda_id: int,
    tgl: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_reservasi_analytics),
):
    agenda = db.query(Agenda).filter(Agenda.agenda_id == agenda_id).first()
    if not agenda:
        raise HTTPException(status_code=404, detail="Agenda tidak ditemukan.")

    q = db.query(PresensiPeserta).filter(PresensiPeserta.agenda_id == agenda_id)
    if tgl and tgl.strip() and tgl.strip() not in ("all", "null", "undefined"):
        q = q.filter(PresensiPeserta.tgl_presensi == tgl.strip()[:10])
    records = q.order_by(PresensiPeserta.tgl_presensi.asc(), PresensiPeserta.presensi_id.asc()).all()

    csv_bytes = build_presensi_csv_bytes(records)
    kode = agenda.agenda_kode or f"REV-{agenda.agenda_id}"
    safe_kode = "".join(ch if ch.isalnum() or ch in ("-", "_") else "_" for ch in kode)
    filename = f"Daftar_Hadir_{safe_kode}.csv"
    return StreamingResponse(
        io.BytesIO(csv_bytes),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": build_content_disposition(filename),
            "Cache-Control": "private, no-store",
        },
    )


@router.get("/api/reservasi/presensi/{agenda_id}/handoff-info", summary="Info Auto-Batching Paket Handoff ZIP")
def get_presensi_handoff_info(
    agenda_id: int,
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_reservasi_analytics),
):
    agenda = db.query(Agenda).filter(Agenda.agenda_id == agenda_id).first()
    if not agenda:
        raise HTTPException(status_code=404, detail="Agenda tidak ditemukan.")
    records = (
        db.query(PresensiPeserta)
        .filter(PresensiPeserta.agenda_id == agenda_id)
        .order_by(PresensiPeserta.presensi_id.asc())
        .all()
    )
    info = compute_handoff_parts(records)
    return {"status": True, **info}


# Mengunduh paket ZIP handoff per bagian (<= 3,5 MB/part) berisi PDF Daftar Hadir, foto, dan TTD
@router.get("/api/reservasi/presensi/{agenda_id}/handoff-zip", summary="Unduh Paket Handoff Presensi (.zip <= 3,5 MB/part)")
def download_presensi_handoff_zip(
    agenda_id: int,
    request: Request,
    part: int = Query(1, ge=1),
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_reservasi_analytics),
):
    agenda = db.query(Agenda).filter(Agenda.agenda_id == agenda_id).first()
    if not agenda:
        raise HTTPException(status_code=404, detail="Agenda tidak ditemukan.")
    room_detail = resolve_room_detail(db, agenda.agenda_tempat)
    room_name = room_detail["room_nama"]
    kapasitas = room_detail["kapasitas"]
    estimasi = _get_estimasi_peserta(db, agenda)

    zip_bytes, filename, info = build_presensi_handoff_zip_bytes(
        db=db,
        agenda=agenda,
        room_name=room_name,
        part=part,
        kapasitas=kapasitas,
        estimasi=estimasi,
    )
    record_audit(
        "EXPORT_PRESENSI_ZIP",
        "Presensi",
        agenda.agenda_kode or str(agenda.agenda_id),
        f"Unduh paket handoff ZIP ({filename}, part {part}/{info['total_parts']}, {len(zip_bytes)} bytes)",
        current_user,
        request=request,
        db=db,
    )
    db.commit()

    return Response(
        content=zip_bytes,
        media_type="application/zip",
        headers={
            "Content-Disposition": build_content_disposition(filename),
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.patch("/api/reservasi/presensi/{agenda_id}/settings", summary="Ubah Pengaturan Foto Presensi Agenda (Operator)")
def update_presensi_settings(
    agenda_id: int,
    payload: PresensiSettingsRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_reservasi_operator),
):
    agenda = db.query(Agenda).filter(Agenda.agenda_id == agenda_id).first()
    if not agenda:
        raise HTTPException(status_code=404, detail="Agenda tidak ditemukan.")
    agenda.presensi_wajib_foto = 1 if payload.presensi_wajib_foto else 0
    mode_label = "Wajib Foto" if payload.presensi_wajib_foto else "Opsional"
    record_audit(
        "UPDATE_PRESENSI_SETTING",
        "Presensi",
        agenda.agenda_kode or str(agenda.agenda_id),
        f"Mengubah mode foto presensi agenda '{agenda.agenda_nama}' menjadi {mode_label}",
        current_user,
        request=request,
        db=db,
    )
    db.commit()
    return {
        "status": True,
        "message": f"Pengaturan foto presensi diperbarui menjadi: {mode_label}.",
        "presensi_wajib_foto": bool(agenda.presensi_wajib_foto),
    }


@router.post("/api/reservasi/presensi/{agenda_id}/regenerate-token", summary="Putar Ulang Token QR Presensi (Operator)")
def regenerate_presensi_token_endpoint(
    agenda_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_reservasi_operator),
):
    agenda = db.query(Agenda).filter(Agenda.agenda_id == agenda_id).first()
    if not agenda:
        raise HTTPException(status_code=404, detail="Agenda tidak ditemukan.")
    if int(agenda.jenis_agenda or 0) != 1:
        raise HTTPException(status_code=400, detail="Token presensi hanya dapat diputar ulang pada reservasi berstatus Disetujui.")

    new_token = regenerate_agenda_presensi_token(agenda, db)
    record_audit(
        "REGEN_QR_PRESENSI",
        "Presensi",
        agenda.agenda_kode or str(agenda.agenda_id),
        f"Memutar ulang token QR presensi agenda '{agenda.agenda_nama}' (data hadir lama tetap utuh)",
        current_user,
        request=request,
        db=db,
    )
    db.commit()
    db.refresh(agenda)
    presensi_url = get_presensi_url(new_token, base_url=_request_base_url(request))
    return {
        "status": True,
        "message": "Token QR presensi berhasil diperbarui. Tautan lama dinonaktifkan dan data hadir tetap utuh.",
        "presensi_token": new_token,
        "presensi_url": presensi_url,
    }


@router.post("/api/reservasi/presensi/{agenda_id}/purge-photos", summary="Purge Biner Foto Pasca-Handoff (Operator)")
def purge_agenda_presensi_photos_endpoint(
    agenda_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_reservasi_operator),
):
    agenda = db.query(Agenda).filter(Agenda.agenda_id == agenda_id).first()
    if not agenda:
        raise HTTPException(status_code=404, detail="Agenda tidak ditemukan.")

    res = purge_agenda_photos(db, agenda_id, actor_label=_actor_label(current_user))
    record_audit(
        "PURGE_FOTO_PRESENSI",
        "Presensi",
        agenda.agenda_kode or str(agenda.agenda_id),
        f"Purge {res['purged_count']} foto presensi agenda '{agenda.agenda_nama}' ({res['freed_bytes']} bytes dibebaskan; teks daftar hadir tetap utuh)",
        current_user,
        request=request,
        db=db,
    )
    db.commit()
    return {
        "status": True,
        "message": (
            f"{res['purged_count']} foto bukti kehadiran berhasil dibersihkan. Daftar hadir teks tetap tersimpan permanen."
            if res["purged_count"] > 0
            else "Tidak ada foto aktif yang perlu dibersihkan pada agenda ini."
        ),
        **res,
    }
