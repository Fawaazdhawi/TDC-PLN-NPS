# ============================================================================
# KATEGORI        : BACKEND SERVICE - PRESENSI QR, MEDIA & HANDOFF ZIP
# FUNGSI          : Manajemen token presensi, gate hari-H WIB, resolusi URL
#                   lokal/produksi, kompresi selfie strip EXIF & sanitasi TTD
#                   PNG, ekspor Excel/CSV, auto-batching ZIP handoff, & purge.
# CARI            : [CARI: presensi QR, foto selfie, tanda tangan presensi, handoff zip, get_presensi_url, evaluate_presensi_gate]
# TITIK UBAH UTAMA: get_presensi_url, evaluate_presensi_gate, validate_and_normalize_submission, sanitize_and_compress_photo_bytes, sanitize_signature_png_bytes, build_presensi_handoff_zip_bytes
# ============================================================================

"""
Layanan Inti Modul Presensi Ruangan via QR Code — Divisi TDC PT PLN Nusantara Power Services.

Mencakup:
- Manajemen token kriptografis 192-bit & URL publik `/presensi/{token}`
- Gerbang Hari-H berbasis WIB (`config/timeutil.py`)
- Validasi 5 field wajib + checkbox peserta eksternal + honeypot
- Sanitasi & kompresi foto Pillow (cap 2 MB, magic bytes, anti-decompression bomb,
  strip EXIF/GPS 100%, kompresi adaptif 30-50 KB WebP/JPEG)
- Integrasi `services/storage_backend.py` (database_bytea / local_fs / s3)
- Export Excel korporat (.xlsx), CSV (UTF-8 BOM), & Auto-Batching ZIP Handoff (<= 3,5 MB/part)
- Purge foto pasca-handoff, auto-purge retensi H+30, & cascade cleanup saat hapus agenda
"""

from __future__ import annotations

import csv
import io
import ipaddress
import math
import os
import re
import secrets
import threading
import urllib.parse
import zipfile
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Sequence, Tuple

import openpyxl
from fastapi import HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from PIL import Image, ImageOps, UnidentifiedImageError, features as pil_features
from sqlalchemy import func, text
from sqlalchemy.orm import Session, undefer

from config.timeutil import WIB, now_utc_naive, today_wib
from services.export_security import (
    MAX_EXPORT_ROWS,
    make_write_only_cell,
    sanitize_spreadsheet_row,
)
from services.upload_security import (
    read_upload_bytes_async,
    read_upload_bytes_sync,
)
from models.tdc_reservasi import Agenda, PresensiMedia, PresensiPeserta, Room
from services.sertifikat_eksternal_service import generate_qr_token
from services.storage_backend import get_storage_backend, get_storage_backend_for_name

MAX_RAW_PHOTO_BYTES = 2 * 1024 * 1024  # Hard cap upload mentah: 2 MB
MAX_RAW_SIGNATURE_BYTES = 512 * 1024   # Hard cap tanda tangan PNG: 512 KB
TARGET_PHOTO_MAX_BYTES = 52 * 1024     # Target kompresi backend: <= 52 KB (~30-50 KB)
MAX_IMAGE_PIXELS_GUARD = 25_000_000    # Anti-decompression bomb guard (statis, thread-safe F-46)
Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS_GUARD
_PURGE_ADVISORY_LOCK_KEY = 78421031
_PURGE_LOCAL_LOCK = threading.Lock()
HANDOFF_ZIP_MAX_BYTES = int(3.5 * 1024 * 1024)  # 3,670,016 bytes (aman < 4,5 MB Vercel)
HANDOFF_DOC_OVERHEAD_BYTES = 260 * 1024         # Estimasi headroom PDF + Excel + CSV + README
HANDOFF_JPEG_CONVERSION_FACTOR = 1.35           # Headroom aman konversi WebP/non-JPG -> JPEG q=78

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
NID_PLN_RE = re.compile(r"^[A-Z0-9._/-]+$")
SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._-]+")
ZIP_ILLEGAL_NAME_RE = re.compile(r'[\\/:*?"<>|\x00-\x1f]+')


def parse_bool_flag(val: Any) -> bool:
    if isinstance(val, bool):
        return val
    if isinstance(val, (int, float)):
        return int(val) != 0
    return str(val or "").strip().lower() in ("1", "true", "yes", "on", "ya")


def parse_room_capacity(cap_str: Optional[str]) -> Optional[int]:
    """Ekstrak kapasitas numerik ruangan secara aman dari teks seperti '20 Orang' atau '58'."""
    if cap_str is None:
        return None
    m = re.search(r"\d+", str(cap_str))
    if not m:
        return None
    try:
        val = int(m.group(0))
        return val if val > 0 else None
    except ValueError:
        return None


def format_wib_timestamp(dt: Optional[datetime]) -> str:
    """Konversi datetime UTC naive dari database menjadi string terbaca dalam WIB."""
    if dt is None:
        return "-"
    if dt.tzinfo is None:
        aware = dt.replace(tzinfo=timezone.utc).astimezone(WIB)
    else:
        aware = dt.astimezone(WIB)
    return aware.strftime("%Y-%m-%d %H:%M:%S WIB")


def _is_local_or_private_origin(url: str) -> bool:
    """Kembalikan True hanya jika URL menunjuk localhost/loopback, .local, atau IP privat LAN."""
    try:
        parsed = urllib.parse.urlparse((url or "").strip())
    except Exception:
        return False
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return False
    host = parsed.hostname.strip().lower().rstrip(".")
    if host in {"localhost", "127.0.0.1", "::1", "0.0.0.0"} or host.endswith(".local"):
        return True
    try:
        ip_obj = ipaddress.ip_address(host)
        return bool(ip_obj.is_private or ip_obj.is_loopback or ip_obj.is_link_local)
    except ValueError:
        return False


def get_presensi_url(token: str, base_url: Optional[str] = None) -> str:
    """Bangun URL publik `/presensi/{token}` dengan proteksi F-47 di strict env dan auto-lokal/LAN di non-strict."""
    from config.settings import is_strict_env, settings

    public_env = (os.getenv("PUBLIC_BASE_URL") or "").strip().rstrip("/")
    app_env = (os.getenv("APP_BASE_URL") or "").strip().rstrip("/")
    req_url = (base_url or "").strip().rstrip("/")

    if public_env.startswith(("http://", "https://")):
        resolved = public_env
    elif is_strict_env():
        if app_env.startswith(("http://", "https://")):
            resolved = app_env
        elif settings.public_base_url:
            resolved = settings.public_base_url
        else:
            resolved = req_url or "http://127.0.0.1:8000"
    else:
        if req_url.startswith(("http://", "https://")) and _is_local_or_private_origin(req_url):
            resolved = req_url
        elif app_env.startswith(("http://", "https://")):
            resolved = app_env
        elif req_url.startswith(("http://", "https://")):
            resolved = req_url
        else:
            resolved = settings.public_base_url or "http://127.0.0.1:8000"
    return f"{resolved}/presensi/{token}"


def _generate_unique_token(db: Optional[Session] = None) -> str:
    for _ in range(10):
        candidate = generate_qr_token()
        if db is None:
            return candidate
        exists = db.query(Agenda.agenda_id).filter(Agenda.presensi_token == candidate).first()
        if not exists:
            return candidate
    return secrets.token_urlsafe(28)


def ensure_agenda_presensi_token(agenda: Agenda, db: Optional[Session] = None) -> str:
    """
    Helper tunggal idempoten untuk memastikan agenda Approved memiliki token presensi 192-bit.
    Jika token sudah ada (mis. saat reschedule/pindah ruangan), token lama dipertahankan.
    """
    existing = (agenda.presensi_token or "").strip()
    if existing:
        if agenda.presensi_token_created_at is None:
            agenda.presensi_token_created_at = now_utc_naive()
        return existing
    token = _generate_unique_token(db)
    agenda.presensi_token = token
    agenda.presensi_token_created_at = now_utc_naive()
    return token


def regenerate_agenda_presensi_token(agenda: Agenda, db: Optional[Session] = None) -> str:
    """Rotasi token QR presensi ke nilai kriptografis baru; data hadir lama tetap utuh."""
    token = _generate_unique_token(db)
    agenda.presensi_token = token
    agenda.presensi_token_created_at = now_utc_naive()
    return token


def evaluate_presensi_gate(agenda: Agenda, ref_date: Optional[date] = None) -> Dict[str, Any]:
    """Evaluasi status gerbang Hari-H berbasis WIB (`today_wib()`)."""
    today_str = (ref_date or today_wib()).isoformat()
    start_str = str(agenda.tgl_agenda or "").strip()[:10]
    end_str = str(agenda.tgl_selesai or agenda.tgl_agenda or "").strip()[:10]

    if int(agenda.jenis_agenda or 0) != 1:
        return {
            "gate_status": "inactive",
            "gate_message": "Presensi tidak aktif karena reservasi belum disetujui atau telah dibatalkan.",
            "today_wib": today_str,
            "start_date": start_str,
            "end_date": end_str,
            "is_open": False,
        }
    if start_str and today_str < start_str:
        return {
            "gate_status": "upcoming",
            "gate_message": f"Presensi baru dibuka pada hari pelaksanaan ({start_str} WIB).",
            "today_wib": today_str,
            "start_date": start_str,
            "end_date": end_str,
            "is_open": False,
        }
    if end_str and today_str > end_str:
        return {
            "gate_status": "closed",
            "gate_message": f"Periode presensi telah ditutup (berakhir {end_str} WIB).",
            "today_wib": today_str,
            "start_date": start_str,
            "end_date": end_str,
            "is_open": False,
        }
    return {
        "gate_status": "open",
        "gate_message": f"Presensi dibuka untuk pelaksanaan hari ini ({today_str} WIB).",
        "today_wib": today_str,
        "start_date": start_str,
        "end_date": end_str,
        "is_open": True,
    }


def _collapse_spaces(val: Optional[str]) -> str:
    return re.sub(r"\s+", " ", str(val or "").strip())


def validate_and_normalize_submission(
    *,
    nama_lengkap: str,
    is_eksternal: Any,
    nid: Optional[str],
    unit_bidang: str = "",
    email: str,
    no_hp: str,
    website: Optional[str] = "",
    agenda_kategori: str = "INTERNAL",
    unit_kerja: str = "",
    jabatan: str = "",
    asal_instansi: str = "",
) -> Dict[str, Any]:
    """
    Validasi & normalisasi field presensi adaptif (Internal PLN terpisah NID/Unit/Jabatan vs
    Eksternal Asal Instansi), tetap kompatibel mundur dengan parameter `unit_bidang` legacy.
    """
    if str(website or "").strip() != "":
        raise HTTPException(status_code=400, detail="Permintaan tidak valid.")

    nama_clean = _collapse_spaces(nama_lengkap)
    if len(nama_clean) < 2 or len(nama_clean) > 120:
        raise HTTPException(status_code=400, detail="Nama lengkap wajib diisi (2–120 karakter).")

    kat = "EKSTERNAL" if str(agenda_kategori or "").strip().upper() == "EKSTERNAL" else "INTERNAL"
    eks_flag = 1 if (kat == "EKSTERNAL" or parse_bool_flag(is_eksternal)) else 0
    nid_raw = _collapse_spaces(nid).upper()

    uk_clean = _collapse_spaces(unit_kerja)
    jb_clean = _collapse_spaces(jabatan)
    ub_legacy = _collapse_spaces(unit_bidang)

    if eks_flag == 0:
        if not nid_raw:
            raise HTTPException(
                status_code=400,
                detail="NID pegawai wajib diisi. Jika Anda tamu/peserta non-PLN, centang opsi Peserta Eksternal.",
            )
        if len(nid_raw) < 4 or len(nid_raw) > 32:
            raise HTTPException(status_code=400, detail="NID pegawai PLN harus terdiri dari 4–32 karakter.")
        if not NID_PLN_RE.match(nid_raw):
            raise HTTPException(status_code=400, detail="Format NID tidak valid (hanya huruf, angka, titik, garis miring, atau strip).")
        if nid_raw in ("-", "0", "0000", "EKSTERNAL") or not any(ch.isalnum() for ch in nid_raw) or set(nid_raw) <= {"-", "0", ".", "/"}:
            raise HTTPException(
                status_code=400,
                detail="NID tidak valid untuk pegawai PLN. Centang 'Peserta Eksternal (Non-PLN)' jika tidak memiliki NID.",
            )
        nid_clean = nid_raw
        nid_norm: Optional[str] = nid_raw

        if uk_clean or jb_clean or not ub_legacy:
            if len(uk_clean) < 2 or len(uk_clean) > 150:
                raise HTTPException(status_code=400, detail="Unit / Divisi wajib diisi (2–150 karakter).")
            if len(jb_clean) < 2 or len(jb_clean) > 150:
                raise HTTPException(status_code=400, detail="Jabatan wajib diisi (2–150 karakter).")
            unit_kerja_val: Optional[str] = uk_clean
            jabatan_val: Optional[str] = jb_clean
            asal_instansi_val: Optional[str] = None
            unit_clean = f"{uk_clean} — {jb_clean}"[:255]
        else:
            if len(ub_legacy) < 2 or len(ub_legacy) > 150:
                raise HTTPException(status_code=400, detail="Unit / Bidang / Instansi wajib diisi (2–150 karakter).")
            unit_kerja_val = ub_legacy[:150]
            jabatan_val = None
            asal_instansi_val = None
            unit_clean = ub_legacy
    else:
        if not nid_raw or nid_raw == "-":
            nid_clean = "EKSTERNAL"
        else:
            nid_clean = nid_raw[:32]
        nid_norm = None

        asal_clean = _collapse_spaces(asal_instansi) or ub_legacy
        if len(asal_clean) < 2 or len(asal_clean) > 200:
            raise HTTPException(status_code=400, detail="Asal instansi / perusahaan wajib diisi (2–200 karakter).")
        unit_kerja_val = None
        jabatan_val = None
        asal_instansi_val = asal_clean
        unit_clean = asal_clean[:255]

    email_clean = str(email or "").strip()
    if not email_clean or len(email_clean) > 180 or not EMAIL_RE.match(email_clean):
        raise HTTPException(status_code=400, detail="Alamat email tidak valid.")
    email_norm = email_clean.lower()

    hp_raw = str(no_hp or "").strip()
    if any(ch.isalpha() for ch in hp_raw):
        raise HTTPException(status_code=400, detail="Nomor HP / WhatsApp tidak boleh mengandung huruf.")
    hp_stripped = re.sub(r"[\s\-().]", "", hp_raw)
    if hp_stripped.startswith("+"):
        digits = hp_stripped[1:]
        hp_clean = "+" + digits
    else:
        digits = hp_stripped
        hp_clean = digits
    if not digits.isdigit() or len(digits) < 8 or len(digits) > 16:
        raise HTTPException(status_code=400, detail="Nomor HP / WhatsApp wajib terdiri dari 8–16 digit angka.")

    return {
        "nama_lengkap": nama_clean,
        "is_eksternal": eks_flag,
        "nid": nid_clean,
        "nid_norm": nid_norm,
        "unit_bidang": unit_clean,
        "unit_kerja": unit_kerja_val,
        "jabatan": jabatan_val,
        "asal_instansi": asal_instansi_val,
        "email": email_clean,
        "email_norm": email_norm,
        "no_hp": hp_clean[:50],
    }


def _has_valid_image_magic(raw: bytes) -> bool:
    if raw.startswith(b"\xff\xd8\xff"):
        return True
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        return True
    if len(raw) >= 12 and raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return True
    return False


def _resize_max_side(im: Image.Image, max_side: int) -> Image.Image:
    w, h = im.size
    if max(w, h) <= max_side:
        return im.copy()
    scale = max_side / float(max(w, h))
    new_w = max(1, int(round(w * scale)))
    new_h = max(1, int(round(h * scale)))
    return im.resize((new_w, new_h), Image.Resampling.LANCZOS)


def _encode_clean_image(im: Image.Image, fmt: str, quality: int) -> bytes:
    buf = io.BytesIO()
    if fmt == "WEBP":
        im.save(buf, format="WEBP", quality=quality, method=4)
    else:
        im.save(buf, format="JPEG", quality=quality, optimize=True, progressive=True)
    return buf.getvalue()


def sanitize_and_compress_photo_bytes(raw: bytes) -> Tuple[bytes, str, str]:
    """
    Pipeline sanitasi & kompresi foto bukti kehadiran (target 30-50 KB, strip EXIF 100%).
    Mengembalikan `(img_bytes, mime_type, ext)`.
    """
    if not raw:
        raise HTTPException(status_code=400, detail="File foto kosong.")
    if len(raw) > MAX_RAW_PHOTO_BYTES:
        raise HTTPException(status_code=413, detail="Ukuran foto melebihi batas maksimal 2 MB.")
    if not _has_valid_image_magic(raw):
        raise HTTPException(status_code=415, detail="Format gambar tidak didukung. Gunakan JPG, PNG, atau WEBP.")

    try:
        with Image.open(io.BytesIO(raw)) as probe:
            fmt = (probe.format or "").upper()
            if fmt not in ("JPEG", "PNG", "WEBP"):
                raise HTTPException(status_code=415, detail="Format gambar tidak didukung. Gunakan JPG, PNG, atau WEBP.")
            probe.verify()

        with Image.open(io.BytesIO(raw)) as opened:
            opened.load()
            transposed = ImageOps.exif_transpose(opened)
            if transposed.mode in ("RGBA", "LA") or (transposed.mode == "P" and "transparency" in transposed.info):
                rgba = transposed.convert("RGBA")
                clean_canvas = Image.new("RGB", rgba.size, (255, 255, 255))
                clean_canvas.paste(rgba, mask=rgba.split()[-1])
            else:
                rgb = transposed.convert("RGB")
                # Buat salinan biner pixel murni agar tidak membawa kamus info/exif/icc_profile apa pun
                clean_canvas = Image.frombytes("RGB", rgb.size, rgb.tobytes())
    except HTTPException:
        raise
    except (Image.DecompressionBombError, UnidentifiedImageError, OSError, ValueError):
        raise HTTPException(status_code=415, detail="File foto rusak atau bukan gambar yang valid.")

    use_webp = bool(pil_features.check("webp"))
    target_fmt = "WEBP" if use_webp else "JPEG"
    mime_type = "image/webp" if use_webp else "image/jpeg"
    ext = "webp" if use_webp else "jpg"

    img_800 = _resize_max_side(clean_canvas, 800)
    best_bytes = b""
    for q in (72, 60, 50, 42, 34):
        best_bytes = _encode_clean_image(img_800, target_fmt, q)
        if len(best_bytes) <= TARGET_PHOTO_MAX_BYTES:
            return best_bytes, mime_type, ext

    img_600 = _resize_max_side(clean_canvas, 600)
    for q in (48, 42, 36):
        best_bytes = _encode_clean_image(img_600, target_fmt, q)
        if len(best_bytes) <= TARGET_PHOTO_MAX_BYTES:
            return best_bytes, mime_type, ext

    return best_bytes, mime_type, ext


def sanitize_and_compress_presensi_photo_sync(upload: UploadFile) -> Tuple[bytes, str, str]:
    """Streaming 64 KB chunked read (maks 2 MB) lalu sanitasi & kompresi Pillow untuk sync handler."""
    raw = read_upload_bytes_sync(upload, max_bytes=MAX_RAW_PHOTO_BYTES)
    return sanitize_and_compress_photo_bytes(raw)


async def sanitize_and_compress_presensi_photo(upload: UploadFile) -> Tuple[bytes, str, str]:
    """Streaming 64 KB chunked read terbatas (maks 2 MB) lalu sanitasi & kompresi non-blocking via threadpool."""
    raw = await read_upload_bytes_async(upload, max_bytes=MAX_RAW_PHOTO_BYTES)
    return await run_in_threadpool(sanitize_and_compress_photo_bytes, raw)


def sanitize_signature_png_bytes(raw: bytes) -> Tuple[bytes, int]:
    """
    Validasi & sanitasi PNG tanda tangan digital (`<= 512 KB`, magic PNG, anti-bomb,
    trim margin transparan + padding 6px, maks 600x240, RGBA transparan).
    """
    if not raw:
        raise HTTPException(status_code=400, detail="File tanda tangan kosong.")
    if len(raw) > MAX_RAW_SIGNATURE_BYTES:
        raise HTTPException(status_code=413, detail="Ukuran tanda tangan melebihi batas maksimal 512 KB.")
    if not raw.startswith(b"\x89PNG\r\n\x1a\n"):
        raise HTTPException(status_code=400, detail="Format tanda tangan tidak valid (wajib PNG).")

    try:
        with Image.open(io.BytesIO(raw)) as probe:
            if (probe.format or "").upper() != "PNG":
                raise HTTPException(status_code=400, detail="Format tanda tangan tidak valid (wajib PNG).")
            probe.verify()

        with Image.open(io.BytesIO(raw)) as opened:
            opened.load()
            rgba = opened.convert("RGBA")
    except HTTPException:
        raise
    except (Image.DecompressionBombError, UnidentifiedImageError, OSError, ValueError):
        raise HTTPException(status_code=400, detail="Berkas tanda tangan PNG rusak atau tidak valid.")

    bbox = rgba.getchannel("A").getbbox()
    if bbox is None:
        raise HTTPException(status_code=400, detail="Tanda tangan kosong. Silakan bubuhkan tanda tangan Anda.")

    cropped = rgba.crop(bbox)
    pad = 6
    padded = Image.new("RGBA", (cropped.width + pad * 2, cropped.height + pad * 2), (0, 0, 0, 0))
    padded.paste(cropped, (pad, pad))

    if padded.width > 600 or padded.height > 240:
        scale = min(600.0 / float(padded.width), 240.0 / float(padded.height))
        new_w = max(1, int(round(padded.width * scale)))
        new_h = max(1, int(round(padded.height * scale)))
        padded = padded.resize((new_w, new_h), Image.Resampling.LANCZOS)

    clean = Image.frombytes("RGBA", padded.size, padded.tobytes())
    out = io.BytesIO()
    clean.save(out, format="PNG", optimize=True)
    png_bytes = out.getvalue()
    return png_bytes, len(png_bytes)


def sanitize_signature_upload_sync(upload: UploadFile) -> Tuple[bytes, int]:
    """Streaming read (maks 512 KB) lalu sanitasi PNG tanda tangan untuk sync handler."""
    raw = read_upload_bytes_sync(upload, max_bytes=MAX_RAW_SIGNATURE_BYTES)
    return sanitize_signature_png_bytes(raw)


def save_presensi_media(
    db: Session,
    agenda_id: int,
    presensi_id: int,
    raw_bytes: bytes,
    mime_type: str,
    ext: str,
    jenis_media: str = "foto",
) -> PresensiMedia:
    """Simpan media presensi (`foto` atau `ttd`) via `storage_backend` dan buat baris `PresensiMedia`."""
    jmedia = "ttd" if str(jenis_media or "").strip().lower() == "ttd" else "foto"
    prefix = "ttd" if jmedia == "ttd" else "p"
    adapter = get_storage_backend()
    object_key = f"presensi/agenda_{agenda_id}/{prefix}_{presensi_id}_{secrets.token_hex(4)}.{ext}"
    stored_key = adapter.put_bytes(object_key, raw_bytes, content_type=mime_type)
    isi_val = raw_bytes if adapter.name == "database_bytea" else None

    media = PresensiMedia(
        presensi_id=presensi_id,
        agenda_id=agenda_id,
        jenis_media=jmedia,
        storage_backend=adapter.name,
        storage_key=stored_key,
        mime_type=mime_type,
        ukuran_bytes=len(raw_bytes),
        isi=isi_val,
        created_at=now_utc_naive(),
    )
    db.add(media)
    return media


def save_presensi_photo(
    db: Session,
    agenda_id: int,
    presensi_id: int,
    img_bytes: bytes,
    mime_type: str,
    ext: str,
) -> PresensiMedia:
    """Wrapper backward-compatible untuk menyimpan foto bukti kehadiran (`jenis_media='foto'`)."""
    return save_presensi_media(
        db=db,
        agenda_id=agenda_id,
        presensi_id=presensi_id,
        raw_bytes=img_bytes,
        mime_type=mime_type,
        ext=ext,
        jenis_media="foto",
    )


def load_presensi_photo_bytes(media: PresensiMedia) -> Optional[bytes]:
    """Baca biner foto dari DB BYTEA atau adapter storage eksternal (NAS/S3)."""
    if media is None:
        return None
    if media.storage_backend == "database_bytea":
        return bytes(media.isi) if media.isi else None
    try:
        return get_storage_backend_for_name(media.storage_backend).get_bytes(media.storage_key)
    except Exception:
        return None


def _safe_delete_external_media(media_rows: Sequence[PresensiMedia]) -> None:
    for m in media_rows:
        if m.storage_backend and m.storage_backend != "database_bytea":
            try:
                get_storage_backend_for_name(m.storage_backend).delete(m.storage_key)
            except Exception:
                pass


def purge_agenda_photos(db: Session, agenda_id: int, actor_label: str) -> Dict[str, Any]:
    """
    Hapus seluruh biner foto bukti kehadiran (`jenis_media == 'foto'`) untuk satu agenda (DB + NAS/S3),
    sambil mempertahankan 100% data teks daftar hadir & tanda tangan peserta (`jenis_media == 'ttd'`).
    """
    media_rows = (
        db.query(PresensiMedia)
        .filter(
            PresensiMedia.agenda_id == agenda_id,
            PresensiMedia.jenis_media == "foto",
        )
        .all()
    )
    if not media_rows:
        return {"purged_count": 0, "freed_bytes": 0}

    freed_bytes = sum(int(m.ukuran_bytes or 0) for m in media_rows)
    purged_count = len(media_rows)
    _safe_delete_external_media(media_rows)

    (
        db.query(PresensiMedia)
        .filter(
            PresensiMedia.agenda_id == agenda_id,
            PresensiMedia.jenis_media == "foto",
        )
        .delete(synchronize_session=False)
    )
    now_dt = now_utc_naive()
    actor_clean = str(actor_label or "OPERATOR").strip()[:100]
    (
        db.query(PresensiPeserta)
        .filter(PresensiPeserta.agenda_id == agenda_id, PresensiPeserta.has_foto == 1)
        .update(
            {
                PresensiPeserta.has_foto: 0,
                PresensiPeserta.foto_size_bytes: 0,
                PresensiPeserta.foto_purged_at: now_dt,
                PresensiPeserta.foto_purged_by: actor_clean,
            },
            synchronize_session=False,
        )
    )
    return {"purged_count": purged_count, "freed_bytes": freed_bytes}


def purge_expired_photos(
    db: Session,
    older_than_days: int = 30,
    agenda_ids: Optional[List[int]] = None,
    actor_label: str = "CRON_RETENTION",
    ref_date: Optional[date] = None,
) -> Dict[str, Any]:
    """
    Purge massal foto presensi untuk daftar agenda tertentu atau agenda selesai
    yang `tgl_selesai < (today_wib - older_than_days)`. Teks hadir & TTD tetap utuh.
    """
    days = max(0, int(older_than_days))
    cutoff_date = ((ref_date or today_wib()) - timedelta(days=days)).isoformat()

    if agenda_ids:
        target_ids = [int(aid) for aid in agenda_ids]
    else:
        media_agenda_ids = [
            row[0]
            for row in (
                db.query(PresensiMedia.agenda_id)
                .filter(PresensiMedia.jenis_media == "foto")
                .distinct()
                .all()
            )
        ]
        if not media_agenda_ids:
            return {
                "purged_agendas": 0,
                "purged_photos": 0,
                "freed_bytes": 0,
                "cutoff_date": cutoff_date,
                "retention_days": days,
            }
        agendas = db.query(Agenda).filter(Agenda.agenda_id.in_(media_agenda_ids)).all()
        target_ids = []
        for ag in agendas:
            end_str = str(ag.tgl_selesai or ag.tgl_agenda or "").strip()[:10]
            if end_str and end_str < cutoff_date:
                target_ids.append(ag.agenda_id)

    purged_agendas = 0
    purged_photos = 0
    freed_bytes = 0
    for aid in target_ids:
        res = purge_agenda_photos(db, aid, actor_label=actor_label)
        if res["purged_count"] > 0:
            purged_agendas += 1
            purged_photos += res["purged_count"]
            freed_bytes += res["freed_bytes"]

    return {
        "purged_agendas": purged_agendas,
        "purged_photos": purged_photos,
        "freed_bytes": freed_bytes,
        "cutoff_date": cutoff_date,
        "retention_days": days,
    }


def run_presensi_photo_retention_purge(retention_days: int = 30) -> Dict[str, Any]:
    """
    Hook retensi foto harian terisolasi (dipanggil dari `/api/notifications/email/cron-daily`).
    Dilindungi distributed lock (`Redis` SET NX EX / PostgreSQL `pg_try_advisory_lock` / local lock)
    agar eksekusi cron paralel di beberapa pod tidak berjalan bersamaan (ENT-27).
    """
    from config.database import SessionLocal
    from config.settings import settings

    skipped_resp = {
        "skipped": True,
        "reason": "purge_already_running",
        "purged_agendas": 0,
        "purged_photos": 0,
        "freed_bytes": 0,
        "retention_days": max(0, int(retention_days)),
    }

    redis_lock_token: Optional[str] = None
    redis_backend: Optional[Any] = None
    if settings.redis_url:
        try:
            from services.state_backend import get_state_backend

            sb = get_state_backend()
            if sb.name == "redis_enterprise":
                redis_backend = sb
                redis_lock_token = sb.acquire_lock("lock:presensi_photo_purge", ttl_seconds=300)
                if not redis_lock_token:
                    return skipped_resp
        except Exception:
            redis_backend = None
            redis_lock_token = None

    local_acquired = False
    db = SessionLocal()
    try:
        is_pg = db.bind is not None and getattr(db.bind.dialect, "name", "") == "postgresql"
        if redis_lock_token is None:
            if is_pg:
                got = db.execute(
                    text("SELECT pg_try_advisory_xact_lock(:k)"),
                    {"k": _PURGE_ADVISORY_LOCK_KEY},
                ).scalar()
                if not got:
                    return skipped_resp
            else:
                if not _PURGE_LOCAL_LOCK.acquire(blocking=False):
                    return skipped_resp
                local_acquired = True

        res = purge_expired_photos(
            db,
            older_than_days=retention_days,
            actor_label="CRON_RETENTION",
        )
        db.commit()
        return res
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
        if local_acquired:
            _PURGE_LOCAL_LOCK.release()
        if redis_backend is not None and redis_lock_token is not None:
            redis_backend.release_lock("lock:presensi_photo_purge", redis_lock_token)


def delete_single_presensi_record(db: Session, record: PresensiPeserta) -> None:
    """Hapus satu baris presensi peserta beserta biner fotonya (DB + storage eksternal)."""
    media_rows = db.query(PresensiMedia).filter(PresensiMedia.presensi_id == record.presensi_id).all()
    if media_rows:
        _safe_delete_external_media(media_rows)
        db.query(PresensiMedia).filter(PresensiMedia.presensi_id == record.presensi_id).delete(synchronize_session=False)
    db.delete(record)


def delete_agenda_presensi_cascade(db: Session, agenda_id: int) -> Dict[str, int]:
    """
    Cascade delete eksplisit untuk SQLite & PostgreSQL saat agenda dihapus dengan `?force=1`.
    Menghapus objek storage eksternal, `PresensiMedia`, dan `PresensiPeserta` milik `agenda_id`.
    """
    media_rows = db.query(PresensiMedia).filter(PresensiMedia.agenda_id == agenda_id).all()
    media_count = len(media_rows)
    if media_rows:
        _safe_delete_external_media(media_rows)
        db.query(PresensiMedia).filter(PresensiMedia.agenda_id == agenda_id).delete(synchronize_session=False)
    rec_count = (
        db.query(PresensiPeserta)
        .filter(PresensiPeserta.agenda_id == agenda_id)
        .delete(synchronize_session=False)
    )
    return {"deleted_records": int(rec_count or 0), "deleted_media": media_count}


def _safe_slug(val: str, max_len: int = 36) -> str:
    cleaned = SAFE_FILENAME_RE.sub("_", str(val or "").strip()).strip("._-")
    return (cleaned or "ITEM")[:max_len]


def _sanitize_zip_person_name(nama: Optional[str], max_len: int = 64) -> str:
    """
    Sanitasi nama peserta untuk nama berkas ZIP yang mudah dibaca manusia:
    menjaga huruf, angka, spasi, titik, dan strip; membuang karakter ilegal path (`\\ / : * ? " < > |`).
    """
    raw = ZIP_ILLEGAL_NAME_RE.sub(" ", str(nama or ""))
    collapsed = re.sub(r"\s+", " ", raw).strip(" ._-")
    if len(collapsed) > max_len:
        collapsed = collapsed[:max_len].rstrip(" ._-")
    return collapsed or "Peserta"


def _convert_photo_to_jpeg_bytes(raw_bytes: bytes, mime_type: str = "") -> bytes:
    """
    Konversi ringan foto bukti kehadiran (mis. WebP/PNG) ke JPEG (`.jpg`, quality=78, optimize=True)
    agar 100% langsung terbuka di Windows Photo Viewer / MS Office tanpa codec tambahan.
    Jika sudah berupa JPEG valid, kembalikan langsung tanpa re-encode.
    """
    if not raw_bytes:
        return b""
    mt = (mime_type or "").lower()
    if raw_bytes.startswith(b"\xff\xd8\xff") and ("jpeg" in mt or "jpg" in mt or not mt):
        return raw_bytes
    try:
        with Image.open(io.BytesIO(raw_bytes)) as opened:
            opened.load()
            if opened.mode in ("RGBA", "LA") or (opened.mode == "P" and "transparency" in opened.info):
                rgba = opened.convert("RGBA")
                canvas = Image.new("RGB", rgba.size, (255, 255, 255))
                canvas.paste(rgba, mask=rgba.split()[-1])
            else:
                canvas = opened.convert("RGB")
            out = io.BytesIO()
            canvas.save(out, format="JPEG", quality=78, optimize=True)
            return out.getvalue()
    except Exception:
        return raw_bytes


def _estimate_handoff_photo_bytes(rec: PresensiPeserta) -> int:
    raw_sz = int(rec.foto_size_bytes or 0)
    if raw_sz <= 0:
        return 0
    mt = (rec.foto_mime or "").lower()
    if "jpeg" in mt or "jpg" in mt:
        return raw_sz
    return int(math.ceil(raw_sz * HANDOFF_JPEG_CONVERSION_FACTOR))


def _build_handoff_media_arcnames(
    records: Sequence[PresensiPeserta],
    *,
    folder: str,
    ext: str,
    has_attr: str,
) -> Dict[int, str]:
    """
    Bangun pemetaan deterministik `presensi_id -> <folder>/<Nama Peserta>.<ext>`
    dengan resolusi tabrakan nama (multi-hari maupun nama sama pada hari yang sama).
    """
    ordered = sorted(records, key=lambda r: int(r.presensi_id or 0))
    media_records = [r for r in ordered if int(getattr(r, has_attr, 0) or 0) == 1]

    name_totals: Dict[str, int] = {}
    sanitized_names: Dict[int, str] = {}
    for rec in media_records:
        pid = int(rec.presensi_id)
        base = _sanitize_zip_person_name(rec.nama_lengkap)
        sanitized_names[pid] = base
        key = base.lower()
        name_totals[key] = name_totals.get(key, 0) + 1

    date_seq: Dict[Tuple[str, str], int] = {}
    used_lower: set = set()
    arcnames: Dict[int, str] = {}
    suffix_ext = f".{ext}"

    for rec in media_records:
        pid = int(rec.presensi_id)
        base = sanitized_names[pid]
        base_key = base.lower()
        tgl = _safe_slug(str(rec.tgl_presensi or "tgl")[:10], max_len=16)

        if name_totals.get(base_key, 0) == 1:
            candidate = f"{folder}/{base}{suffix_ext}"
        else:
            dk = (base_key, tgl)
            seq = date_seq.get(dk, 0) + 1
            date_seq[dk] = seq
            if seq == 1:
                candidate = f"{folder}/{base} ({tgl}){suffix_ext}"
            else:
                candidate = f"{folder}/{base} ({tgl}) - {seq}{suffix_ext}"

        suffix = 2
        final_candidate = candidate
        while final_candidate.lower() in used_lower:
            stem = candidate[: -len(suffix_ext)]
            final_candidate = f"{stem} - {suffix}{suffix_ext}"
            suffix += 1
        used_lower.add(final_candidate.lower())
        arcnames[pid] = final_candidate

    return arcnames


def _build_handoff_photo_arcnames(records: Sequence[PresensiPeserta]) -> Dict[int, str]:
    """Pemetaan deterministik `presensi_id -> foto kehadiran/<Nama Peserta>.jpg`."""
    return _build_handoff_media_arcnames(records, folder="foto kehadiran", ext="jpg", has_attr="has_foto")


def _build_handoff_ttd_arcnames(records: Sequence[PresensiPeserta]) -> Dict[int, str]:
    """Pemetaan deterministik `presensi_id -> tanda tangan/<Nama Peserta>.png`."""
    return _build_handoff_media_arcnames(records, folder="tanda tangan", ext="png", has_attr="has_ttd")


def build_presensi_excel_bytes(
    agenda: Agenda,
    room_name: str,
    records: Sequence[PresensiPeserta],
    kapasitas: Optional[int] = None,
    estimasi: Optional[int] = None,
    photo_arcnames: Optional[Dict[int, str]] = None,
    ttd_arcnames: Optional[Dict[int, str]] = None,
) -> bytes:
    """Bangun workbook Excel `.xlsx` korporat PLN NPS via `write_only=True` + sanitasi formula (2 sheet)."""
    from openpyxl.utils import get_column_letter

    limited_records = list(records)[:MAX_EXPORT_ROWS]
    wb = openpyxl.Workbook(write_only=True)
    header_fill = PatternFill(start_color="072440", end_color="072440", fill_type="solid")
    sub_fill = PatternFill(start_color="EFF4FA", end_color="EFF4FA", fill_type="solid")
    header_font = Font(name="IBM Plex Sans", size=11, bold=True, color="FFFFFF")
    bold_font = Font(name="IBM Plex Sans", size=10, bold=True, color="072440")
    data_font = Font(name="IBM Plex Sans", size=10, color="0F172A")
    left_align = Alignment(horizontal="left", vertical="center")
    center_align = Alignment(horizontal="center", vertical="center")
    thin_border = Border(
        left=Side(style="thin", color="D8E0EA"),
        right=Side(style="thin", color="D8E0EA"),
        top=Side(style="thin", color="D8E0EA"),
        bottom=Side(style="thin", color="D8E0EA"),
    )

    kode = agenda.agenda_kode or f"REV-{agenda.agenda_id}"
    tgl_range = f"{agenda.tgl_agenda} s/d {agenda.tgl_selesai or agenda.tgl_agenda}"
    waktu_range = f"{agenda.waktu or '08:00'} - {agenda.waktu_selesai or '17:00'} WIB"
    unik_peserta = len({r.email_norm for r in limited_records})
    foto_aktif = sum(1 for r in limited_records if int(getattr(r, "has_foto", 0) or 0) == 1)
    foto_purged = sum(
        1
        for r in limited_records
        if getattr(r, "foto_purged_at", None) is not None and int(getattr(r, "has_foto", 0) or 0) == 0
    )
    ttd_aktif = sum(1 for r in limited_records if int(getattr(r, "has_ttd", 0) or 0) == 1)

    # Sheet 1: Ringkasan
    ws_sum = wb.create_sheet(title="Ringkasan")
    ws_sum.column_dimensions["A"].width = 34
    ws_sum.column_dimensions["B"].width = 56
    ws_sum.row_dimensions[1].height = 28
    ws_sum.append([
        make_write_only_cell(
            ws_sum,
            "RINGKASAN PRESENSI KEGIATAN — DIVISI TDC PT PLN NUSANTARA POWER SERVICES",
            font=header_font,
            fill=header_fill,
            alignment=left_align,
        ),
        make_write_only_cell(ws_sum, "", font=header_font, fill=header_fill),
    ])
    ws_sum.merged_cells.add("A1:B1")

    summary_rows = [
        ("Kode Reservasi", kode),
        ("Nama Kegiatan", agenda.agenda_nama or "-"),
        ("Kategori Kegiatan", (getattr(agenda, "kategori_pemohon", None) or "INTERNAL").upper()),
        ("Ruangan", room_name or "-"),
        ("Tanggal Pelaksanaan", tgl_range),
        ("Waktu Pelaksanaan", waktu_range),
        ("PIC / Penanggung Jawab", agenda.agenda_pic_nama or "-"),
        ("Total Kehadiran Tercatat", len(limited_records)),
        ("Peserta Unik (berdasarkan Email)", unik_peserta),
        ("Kapasitas Ruangan", kapasitas if kapasitas is not None else "-"),
        ("Target / Estimasi Peserta", estimasi if estimasi is not None else "-"),
        ("Foto Bukti Aktif", foto_aktif),
        ("Foto Bukti Sudah Dipurge", foto_purged),
        ("Tanda Tangan Digital Aktif", ttd_aktif),
        ("Waktu Ekspor (WIB)", format_wib_timestamp(now_utc_naive())),
    ]
    for label, val in summary_rows:
        ws_sum.append([
            make_write_only_cell(ws_sum, label, font=bold_font, fill=sub_fill, border=thin_border),
            make_write_only_cell(ws_sum, val, font=data_font, border=thin_border),
        ])

    # Sheet 2: Daftar Hadir (Pertahankan kolom 4 = "Nama Lengkap"!)
    ws = wb.create_sheet(title="Daftar Hadir")
    headers = [
        "No",
        "Tanggal Presensi",
        "Waktu Tercatat (WIB)",
        "Nama Lengkap",
        "NID / Identitas",
        "Status Peserta",
        "Unit / Bidang / Instansi",
        "Unit / Divisi",
        "Jabatan",
        "Asal Instansi",
        "Email",
        "No. HP / WhatsApp",
        "Status Foto",
        "Status Tanda Tangan",
    ]
    col_widths = [6, 16, 22, 28, 16, 20, 26, 22, 20, 24, 28, 18, 18, 20]
    if photo_arcnames is not None:
        headers.append("File Foto (ZIP)")
        col_widths.append(30)
    if ttd_arcnames is not None:
        headers.append("File Tanda Tangan (ZIP)")
        col_widths.append(30)

    for col_num, width in enumerate(col_widths, start=1):
        ws.column_dimensions[get_column_letter(col_num)].width = width

    ws.row_dimensions[1].height = 24
    ws.append([
        make_write_only_cell(ws, h, font=header_font, fill=header_fill, alignment=center_align)
        for h in headers
    ])

    for idx, rec in enumerate(limited_records, start=1):
        status_peserta = "Eksternal (Non-PLN)" if int(getattr(rec, "is_eksternal", 0) or 0) == 1 else "Pegawai PLN"
        if int(getattr(rec, "has_foto", 0) or 0) == 1:
            status_foto = f"Ada ({max(1, int(getattr(rec, 'foto_size_bytes', 0) or 0) // 1024)} KB)"
        elif getattr(rec, "foto_purged_at", None) is not None:
            status_foto = "Dipurge"
        else:
            status_foto = "-"

        if int(getattr(rec, "has_ttd", 0) or 0) == 1:
            ttd_sz = int(getattr(rec, "ttd_size_bytes", 0) or 0)
            status_ttd = f"Ada ({max(1, ttd_sz // 1024)} KB)" if ttd_sz > 0 else "Ada"
        else:
            status_ttd = "-"

        row_vals: List[Any] = [
            idx,
            rec.tgl_presensi,
            format_wib_timestamp(rec.submitted_at),
            rec.nama_lengkap,
            rec.nid,
            status_peserta,
            rec.unit_bidang,
            getattr(rec, "unit_kerja", None) or "-",
            getattr(rec, "jabatan", None) or "-",
            getattr(rec, "asal_instansi", None) or "-",
            rec.email,
            rec.no_hp,
            status_foto,
            status_ttd,
        ]
        if photo_arcnames is not None:
            row_vals.append(photo_arcnames.get(int(rec.presensi_id), "-"))
        if ttd_arcnames is not None:
            row_vals.append(ttd_arcnames.get(int(rec.presensi_id), "-"))
        ws.append([
            make_write_only_cell(
                ws,
                val,
                font=data_font,
                border=thin_border,
                alignment=center_align if ci in (1, 2, 3, 5, 6, 12, 13, 14) else None,
            )
            for ci, val in enumerate(row_vals, start=1)
        ])

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def build_presensi_csv_bytes(records: Sequence[PresensiPeserta]) -> bytes:
    """Bangun berkas CSV (UTF-8 with BOM agar rapi dibuka di Microsoft Excel) dengan sanitasi formula."""
    sio = io.StringIO()
    writer = csv.writer(sio)
    writer.writerow([
        "No",
        "Tanggal Presensi",
        "Waktu Tercatat (WIB)",
        "Nama Lengkap",
        "NID / Identitas",
        "Status Peserta",
        "Unit / Bidang / Instansi",
        "Unit / Divisi",
        "Jabatan",
        "Asal Instansi",
        "Email",
        "No. HP / WhatsApp",
        "Status Foto",
        "Status Tanda Tangan",
    ])
    for idx, rec in enumerate(list(records)[:MAX_EXPORT_ROWS], start=1):
        status_peserta = "Eksternal (Non-PLN)" if int(getattr(rec, "is_eksternal", 0) or 0) == 1 else "Pegawai PLN"
        if int(getattr(rec, "has_foto", 0) or 0) == 1:
            status_foto = "Ada"
        elif getattr(rec, "foto_purged_at", None) is not None:
            status_foto = "Dipurge"
        else:
            status_foto = "-"
        status_ttd = "Ada" if int(getattr(rec, "has_ttd", 0) or 0) == 1 else "-"
        writer.writerow(sanitize_spreadsheet_row([
            idx,
            rec.tgl_presensi,
            format_wib_timestamp(rec.submitted_at),
            rec.nama_lengkap,
            rec.nid,
            status_peserta,
            rec.unit_bidang,
            getattr(rec, "unit_kerja", None) or "-",
            getattr(rec, "jabatan", None) or "-",
            getattr(rec, "asal_instansi", None) or "-",
            rec.email,
            rec.no_hp,
            status_foto,
            status_ttd,
        ]))
    return sio.getvalue().encode("utf-8-sig")


def _estimate_handoff_record_media_bytes(rec: PresensiPeserta) -> int:
    foto_est = _estimate_handoff_photo_bytes(rec) if int(getattr(rec, "has_foto", 0) or 0) == 1 else 0
    ttd_est = int(getattr(rec, "ttd_size_bytes", 0) or 0) if int(getattr(rec, "has_ttd", 0) or 0) == 1 else 0
    return foto_est + ttd_est


def compute_handoff_parts(
    records: Sequence[PresensiPeserta],
    max_part_bytes: Optional[int] = None,
) -> Dict[str, Any]:
    """
    Kelompokkan media aktif (foto & tanda tangan) secara deterministik (`presensi_id ASC`) ke dalam
    part ZIP agar setiap part aman di bawah `HANDOFF_ZIP_MAX_BYTES` (3,5 MB < batas 4,5 MB Vercel).
    """
    limit = int(max_part_bytes if max_part_bytes is not None else HANDOFF_ZIP_MAX_BYTES)
    limit = max(4096, limit)
    doc_overhead = HANDOFF_DOC_OVERHEAD_BYTES if limit >= 500_000 else min(16 * 1024, limit // 4)
    photo_budget = max(1, limit - doc_overhead)

    ordered = sorted(records, key=lambda r: int(r.presensi_id or 0))
    photo_records = [
        r for r in ordered
        if int(getattr(r, "has_foto", 0) or 0) == 1 and int(getattr(r, "foto_size_bytes", 0) or 0) > 0
    ]
    ttd_records = [
        r for r in ordered
        if int(getattr(r, "has_ttd", 0) or 0) == 1 and int(getattr(r, "ttd_size_bytes", 0) or 0) > 0
    ]
    media_records = [
        r for r in ordered
        if (int(getattr(r, "has_foto", 0) or 0) == 1 and int(getattr(r, "foto_size_bytes", 0) or 0) > 0)
        or (int(getattr(r, "has_ttd", 0) or 0) == 1 and int(getattr(r, "ttd_size_bytes", 0) or 0) > 0)
    ]
    total_photo_bytes = sum(int(getattr(r, "foto_size_bytes", 0) or 0) for r in photo_records)
    total_ttd_bytes = sum(int(getattr(r, "ttd_size_bytes", 0) or 0) for r in ttd_records)

    batches: List[List[PresensiPeserta]] = []
    if not media_records:
        batches.append([])
    else:
        cur_batch: List[PresensiPeserta] = []
        cur_bytes = 0
        for rec in media_records:
            est_sz = _estimate_handoff_record_media_bytes(rec)
            if cur_batch and (cur_bytes + est_sz > photo_budget):
                batches.append(cur_batch)
                cur_batch = [rec]
                cur_bytes = est_sz
            else:
                cur_batch.append(rec)
                cur_bytes += est_sz
        if cur_batch:
            batches.append(cur_batch)

    total_parts = len(batches)
    parts_meta: List[Dict[str, Any]] = []
    for idx, batch in enumerate(batches, start=1):
        b_foto_bytes = sum(
            _estimate_handoff_photo_bytes(r)
            for r in batch
            if int(getattr(r, "has_foto", 0) or 0) == 1 and int(getattr(r, "foto_size_bytes", 0) or 0) > 0
        )
        b_ttd_bytes = sum(
            int(getattr(r, "ttd_size_bytes", 0) or 0)
            for r in batch
            if int(getattr(r, "has_ttd", 0) or 0) == 1 and int(getattr(r, "ttd_size_bytes", 0) or 0) > 0
        )
        b_bytes = b_foto_bytes + b_ttd_bytes
        p_cnt = sum(
            1 for r in batch
            if int(getattr(r, "has_foto", 0) or 0) == 1 and int(getattr(r, "foto_size_bytes", 0) or 0) > 0
        )
        t_cnt = sum(
            1 for r in batch
            if int(getattr(r, "has_ttd", 0) or 0) == 1 and int(getattr(r, "ttd_size_bytes", 0) or 0) > 0
        )
        est_bytes = b_bytes + (doc_overhead if (idx == 1 or b_bytes > 0) else 25 * 1024)
        mb_text = f"{est_bytes / (1024 * 1024):.2f} MB"
        label = (
            f"Paket Handoff ({p_cnt} foto, {t_cnt} TTD · ~{mb_text})"
            if total_parts == 1
            else f"ZIP Part {idx}/{total_parts} ({p_cnt} foto, {t_cnt} TTD · ~{mb_text})"
        )
        parts_meta.append({
            "part": idx,
            "photo_count": p_cnt,
            "ttd_count": t_cnt,
            "photo_bytes": b_foto_bytes,
            "ttd_bytes": b_ttd_bytes,
            "estimated_bytes": est_bytes,
            "presensi_ids": [int(r.presensi_id) for r in batch],
            "label": label,
        })

    return {
        "total_records": len(ordered),
        "active_photos": len(photo_records),
        "active_ttds": len(ttd_records),
        "total_photo_bytes": total_photo_bytes,
        "total_ttd_bytes": total_ttd_bytes,
        "max_part_bytes": limit,
        "total_parts": total_parts,
        "parts": parts_meta,
    }


def build_presensi_handoff_zip_bytes(
    db: Session,
    agenda: Agenda,
    room_name: str,
    part: int = 1,
    kapasitas: Optional[int] = None,
    estimasi: Optional[int] = None,
) -> Tuple[bytes, str, Dict[str, Any]]:
    """
    Bangun paket handoff `.zip` in-memory untuk part tertentu:
    - `Daftar_Hadir_<kode>.pdf` (Part 1), `Daftar_Hadir_<kode>.xlsx`, `.csv`, `README_HANDOFF.txt` -> `ZIP_DEFLATED`
    - `foto kehadiran/<Nama Peserta>.jpg` -> konversi JPEG ringan (`q=78`) + `ZIP_STORED`
    - `tanda tangan/<Nama Peserta>.png` -> PNG transparan + `ZIP_STORED`
    """
    from services.reservasi.presensi_pdf_service import generate_daftar_hadir_pdf_bytes

    records = (
        db.query(PresensiPeserta)
        .filter(PresensiPeserta.agenda_id == agenda.agenda_id)
        .order_by(PresensiPeserta.presensi_id.asc())
        .all()
    )
    info = compute_handoff_parts(records)
    total_parts = info["total_parts"]
    if part < 1 or part > total_parts:
        raise HTTPException(
            status_code=400,
            detail=f"Nomor part ZIP tidak valid (tersedia 1 s/d {total_parts}).",
        )

    part_meta = info["parts"][part - 1]
    target_ids = set(part_meta["presensi_ids"])
    kode_raw = agenda.agenda_kode or f"REV-{agenda.agenda_id}"
    safe_kode = _safe_slug(kode_raw, max_len=40)
    photo_arcnames_all = _build_handoff_photo_arcnames(records)
    ttd_arcnames_all = _build_handoff_ttd_arcnames(records)

    excel_bytes = build_presensi_excel_bytes(
        agenda=agenda,
        room_name=room_name,
        records=records,
        kapasitas=kapasitas,
        estimasi=estimasi,
        photo_arcnames=photo_arcnames_all,
        ttd_arcnames=ttd_arcnames_all,
    )
    csv_bytes = build_presensi_csv_bytes(records)
    pdf_bytes = (
        generate_daftar_hadir_pdf_bytes(db=db, agenda=agenda, room_name=room_name, records=records)
        if part == 1
        else None
    )

    foto_by_pid: Dict[int, PresensiMedia] = {}
    ttd_by_pid: Dict[int, PresensiMedia] = {}
    if target_ids:
        media_rows = (
            db.query(PresensiMedia)
            .options(undefer(PresensiMedia.isi))
            .filter(PresensiMedia.presensi_id.in_(list(target_ids)))
            .all()
        )
        for m in media_rows:
            jmedia = str(getattr(m, "jenis_media", "foto") or "foto").strip().lower()
            if jmedia == "ttd":
                ttd_by_pid[int(m.presensi_id)] = m
            else:
                foto_by_pid[int(m.presensi_id)] = m

    photo_entries: List[Tuple[str, bytes, PresensiPeserta]] = []
    ttd_entries: List[Tuple[str, bytes, PresensiPeserta]] = []
    for rec in records:
        pid = int(rec.presensi_id)
        if pid not in target_ids:
            continue
        f_media = foto_by_pid.get(pid)
        if f_media:
            photo_data = load_presensi_photo_bytes(f_media)
            if photo_data:
                jpeg_bytes = _convert_photo_to_jpeg_bytes(photo_data, f_media.mime_type or "")
                arcname = photo_arcnames_all.get(pid) or f"foto kehadiran/{_sanitize_zip_person_name(rec.nama_lengkap)}.jpg"
                photo_entries.append((arcname, jpeg_bytes, rec))

        t_media = ttd_by_pid.get(pid)
        if t_media:
            ttd_data = load_presensi_photo_bytes(t_media)
            if ttd_data:
                t_arc = ttd_arcnames_all.get(pid) or f"tanda tangan/{_sanitize_zip_person_name(rec.nama_lengkap)}.png"
                ttd_entries.append((t_arc, ttd_data, rec))

    readme_lines = [
        "PAKET HANDOFF PRESENSI DIGITAL — DIVISI TDC PT PLN NUSANTARA POWER SERVICES",
        "=" * 74,
        f"Kode Reservasi : {kode_raw}",
        f"Kegiatan       : {agenda.agenda_nama}",
        f"Kategori       : {(getattr(agenda, 'kategori_pemohon', None) or 'INTERNAL').upper()}",
        f"Ruangan        : {room_name}",
        f"Tanggal        : {agenda.tgl_agenda} s/d {agenda.tgl_selesai or agenda.tgl_agenda}",
        f"Waktu          : {agenda.waktu or '08:00'} - {agenda.waktu_selesai or '17:00'} WIB",
        f"Target Peserta : {estimasi} orang" if estimasi else "Target Peserta : - (mengikuti kapasitas ruangan)",
        f"Kapasitas Ruang: {kapasitas} orang" if kapasitas else "Kapasitas Ruang: -",
        f"Total Hadir    : {len(records)} peserta",
        f"Bagian Paket   : Part {part} dari {total_parts} ({len(photo_entries)} foto, {len(ttd_entries)} tanda tangan pada bagian ini)",
        f"Waktu Unduh    : {format_wib_timestamp(now_utc_naive())}",
        "",
        "Isi Berkas:",
        f"1. Daftar_Hadir_{safe_kode}.pdf   (PDF Daftar Hadir Resmi dengan tanda tangan peserta)",
        f"2. Daftar_Hadir_{safe_kode}.xlsx  (Ringkasan, Daftar Hadir, & Referensi File Media)",
        f"3. Daftar_Hadir_{safe_kode}.csv   (Format CSV UTF-8 BOM)",
        "4. foto kehadiran/                (Foto bukti kehadiran format .jpg sesuai nama peserta)",
        "5. tanda tangan/                  (Tanda tangan digital peserta format .png transparan)",
    ]
    if photo_entries:
        readme_lines.extend(["", "Daftar Pemetaan Foto Kehadiran (Bagian Ini):"])
        for idx_p, (arcname, jpeg_bytes, rec) in enumerate(photo_entries, start=1):
            kb = max(1, len(jpeg_bytes) // 1024)
            readme_lines.append(
                f"  {idx_p:02d}. {arcname}  |  {rec.nama_lengkap} ({rec.nid})  |  {rec.tgl_presensi}  |  {kb} KB"
            )
    if ttd_entries:
        readme_lines.extend(["", "Daftar Pemetaan Tanda Tangan Digital (Bagian Ini):"])
        for idx_t, (arcname, ttd_bytes, rec) in enumerate(ttd_entries, start=1):
            kb = max(1, len(ttd_bytes) // 1024)
            readme_lines.append(
                f"  {idx_t:02d}. {arcname}  |  {rec.nama_lengkap} ({rec.nid})  |  {rec.tgl_presensi}  |  {kb} KB"
            )
    readme_lines.extend([
        "",
        "Catatan Retensi:",
        "- Setelah paket handoff diarsipkan ke penyimpanan internal / Google Drive TDC,",
        "  operator dapat menekan 'Purge Foto Pasca-Handoff' untuk menghemat kuota cloud.",
        "- Data teks daftar hadir & tanda tangan resmi tetap tersimpan permanen di sistem.",
    ])
    readme_bytes = "\n".join(readme_lines).encode("utf-8")

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        if pdf_bytes is not None:
            zf.writestr(f"Daftar_Hadir_{safe_kode}.pdf", pdf_bytes, compress_type=zipfile.ZIP_DEFLATED)
        zf.writestr(f"Daftar_Hadir_{safe_kode}.xlsx", excel_bytes, compress_type=zipfile.ZIP_DEFLATED)
        zf.writestr(f"Daftar_Hadir_{safe_kode}.csv", csv_bytes, compress_type=zipfile.ZIP_DEFLATED)
        zf.writestr("README_HANDOFF.txt", readme_bytes, compress_type=zipfile.ZIP_DEFLATED)

        for arcname, jpeg_bytes, _ in photo_entries:
            zf.writestr(arcname, jpeg_bytes, compress_type=zipfile.ZIP_STORED)
        for arcname, ttd_bytes, _ in ttd_entries:
            zf.writestr(arcname, ttd_bytes, compress_type=zipfile.ZIP_STORED)

    filename = (
        f"Handoff_Presensi_{safe_kode}.zip"
        if total_parts == 1
        else f"Handoff_Presensi_{safe_kode}_Part{part}of{total_parts}.zip"
    )
    return buf.getvalue(), filename, info


def get_batch_presensi_counts(db: Session, agenda_ids: Sequence[int]) -> Dict[int, Dict[str, int]]:
    """Agregasi batch `presensi_count` dan `presensi_foto_count` tanpa N+1 query."""
    ids = [int(a) for a in agenda_ids if a is not None]
    if not ids:
        return {}
    rows = (
        db.query(
            PresensiPeserta.agenda_id,
            func.count(PresensiPeserta.presensi_id).label("cnt"),
            func.coalesce(func.sum(PresensiPeserta.has_foto), 0).label("foto_cnt"),
        )
        .filter(PresensiPeserta.agenda_id.in_(ids))
        .group_by(PresensiPeserta.agenda_id)
        .all()
    )
    return {
        int(r.agenda_id): {
            "presensi_count": int(r.cnt or 0),
            "presensi_foto_count": int(r.foto_cnt or 0),
        }
        for r in rows
    }


def resolve_room_info(db: Session, agenda_tempat: Any) -> Tuple[str, Optional[int]]:
    """Mengembalikan `(room_name, kapasitas_num)` untuk satu agenda."""
    detail = resolve_room_detail(db, agenda_tempat)
    return detail["room_nama"], detail["kapasitas"]


def resolve_room_detail(db: Session, agenda_tempat: Any) -> Dict[str, Any]:
    """Mengembalikan metadata ruangan lengkap (`room_nama`, `kapasitas`, `room_lantai`, `room_lokasi`)."""
    raw = str(agenda_tempat or "").strip()
    if raw.isdigit():
        rm = db.query(Room).filter(Room.room_id == int(raw)).first()
        if rm:
            return {
                "room_nama": rm.room_nama,
                "kapasitas": parse_room_capacity(rm.room_kapasitas),
                "room_lantai": str(rm.room_lantai).strip() if rm.room_lantai is not None else "",
                "room_lokasi": str(rm.room_lokasi).strip() if rm.room_lokasi is not None else "",
            }
    return {
        "room_nama": raw or "Ruang TDC",
        "kapasitas": None,
        "room_lantai": "",
        "room_lokasi": "",
    }
