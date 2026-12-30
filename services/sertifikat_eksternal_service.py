# ============================================================================
# KATEGORI        : BACKEND SERVICE - SERTIFIKAT EKSTERNAL, STUDIO & QR
# FUNGSI          : Generator PDF sertifikat resmi 15 layer (PyMuPDF), tata
#                   letak Studio v2, kompresi HD TTD <= 45 KB, kalibrasi Gemini
#                   AI, template peserta .xlsx/.csv, serta verifikasi token QR.
# CARI            : [CARI: studio sertifikat, sertifikat eksternal, kompresi TTD, layout v2, verifikasi QR, generate_certificate_pdf]
# TITIK UBAH UTAMA: _sanitize_layout_config, _process_and_compress_signature, upload_custom_template, generate_certificate_pdf, create_single_certificate, get_certificate_verification_data
# ============================================================================

"""
Service Sertifikat Pelatihan Eksternal (Non-NID)
PT PLN Nusantara Power Services (Divisi TDC)

PIC: Ahmad Dafa Salam (Lead Backend)
Fokus:
- Generator PDF resmi berbasis template PLN NPS & Danantara Indonesia (PyMuPDF)
- Peletakan presisi sesuai spesifikasi template korporat
- Pembuatan satuan & massal (CSV/Excel tanpa NID)
- Filter, pencarian, dan integrasi penyimpanan dokumen BYTEA
"""

import base64
import csv
import copy
import hashlib
import io
import json
import logging
import os
import re
import secrets
import threading
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pymupdf
from fastapi import HTTPException, status
from sqlalchemy import and_, case, func, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from config.database import ROOT_DIR
from config.timeutil import iso_utc, now_utc_naive, today_wib
from models.sertifikat_eksternal import (
    SertifikatEksternal,
    TemplateSertifikatEksternal,
    compute_eksternal_status,
)
from services.export_security import MAX_EXPORT_ROWS, make_write_only_cell, sanitize_spreadsheet_row
from services.upload_security import (
    MAX_IMAGE_UPLOAD_BYTES,
    UploadTooLargeError,
    raise_http_for_upload_error,
    validate_image_magic_and_decode,
    validate_pdf_magic,
    validate_pdf_mediabox_for_render,
    validate_spreadsheet_bytes,
)
from models.fase3 import Dokumen
from models.jabatan import KodeJabatan
from models.master_sertifikasi import MasterJenisSertifikasi
from models.pelatihan import Pelatihan
from models.pegawai import Pegawai
from models.sertifikasi import Sertifikasi
from models.user import User
from services.audit_service import record_audit
from services.nid_utils import (
    is_missing_nid_token,
    is_placeholder_email,
    is_synthetic_nid,
    normalize_person_name,
)
from services.dokumen_service import (
    create_dokumen,
    read_dokumen,
    update_dokumen_bytes,
    _delete_doc_if_orphan,
    optimize_pdf,
    attach_pdf_to_pelatihan,
)
from services.storage_backend import get_storage_backend, get_storage_backend_for_name

logger = logging.getLogger("tdc.sertifikat_eksternal")


def _record_ext_audit(
    db: Session,
    current_user: Optional[Dict[str, Any]],
    aksi: str,
    entitas: str,
    entitas_id: Any,
    rincian: str,
    request: Any = None,
) -> None:
    """Catat baris audit nyata ke `audit_log` menggunakan `record_audit` dan commit atomik."""
    try:
        record_audit(
            aksi=aksi,
            entitas=entitas,
            entitas_id=str(entitas_id) if entitas_id is not None else None,
            rincian=rincian,
            user=current_user,
            request=request,
            db=db,
        )
        db.commit()
    except Exception:
        logger.exception("Gagal mencatat audit log [%s %s/%s]", aksi, entitas, entitas_id)

BASE_DIR = ROOT_DIR
MAX_CERTIFICATE_PDF_BYTES = 250 * 1024  # Standar korporat PLN NPS: Maksimal 250 KB per berkas sertifikat
MAX_SIGNATURE_UPLOAD_BYTES = 2 * 1024 * 1024  # Batas upload gambar TTD digital: 2 MB
TARGET_SIGNATURE_MAX_BYTES = 45 * 1024  # Target ukuran file TTD HD pasca-kompresi: <= 45 KB
SIGNATURE_MAX_DIM = (640, 280)          # HD (~300+ DPI pada slot TTD sertifikat A4)
_WHITE_BG_ALPHA_LUT = [
    0 if v >= 238 else (255 if v <= 205 else int(round((238 - v) * 255 / 33)))
    for v in range(256)
]
GEMINI_FLASH_LITE_MODEL = "gemini-flash-lite-latest"
_CACHED_DEFAULT_TEMPLATE_BYTES: Optional[bytes] = None
_CACHED_CUSTOM_TEMPLATE_BYTES: Optional[bytes] = None
_GEMINI_LAYOUT_CACHE: Dict[str, Dict[str, Any]] = {}
_GEMINI_CACHE_LOCK = threading.Lock()


def _resolve_gemini_api_key_with_source(
    provided_key: Optional[str] = None,
    db: Optional[Session] = None,
) -> Tuple[str, str]:
    """Resolusi API Key Gemini dengan prioritas: input pengguna -> DB global Admin -> server env."""
    from config.settings import settings

    cleaned = (provided_key or "").strip()
    if cleaned:
        return cleaned, "user_input"

    def _read_from_session(sess: Session) -> str:
        from models.tdc_reservasi import Setting
        from services.crypto_service import decrypt_secret

        rows = (
            sess.query(Setting.setting_variable, Setting.setting_value)
            .filter(Setting.setting_variable.in_(("ai_gemini_api_key", "ai_api_key")))
            .all()
        )
        by_var = {str(var): raw for var, raw in rows}
        for key_name in ("ai_gemini_api_key", "ai_api_key"):
            raw_val = by_var.get(key_name)
            if not raw_val:
                continue
            dec = decrypt_secret(raw_val).strip()
            if dec and not dec.lower().startswith("sk-"):
                return dec
        return ""

    db_key = ""
    try:
        if db is not None:
            db_key = _read_from_session(db)
        else:
            from config.database import SessionLocal

            with SessionLocal() as sess:
                db_key = _read_from_session(sess)
    except Exception:
        db_key = ""

    if db_key:
        return db_key, "database"

    env_key = (settings.gemini_api_key or "").strip()
    if env_key:
        return env_key, "server_env"
    return "", "none"


def _resolve_gemini_api_key(provided_key: Optional[str] = None, db: Optional[Session] = None) -> str:
    """Memprioritaskan API key input pengguna, lalu override DB Admin, lalu fallback ke server env GEMINI_API_KEY."""
    resolved, _ = _resolve_gemini_api_key_with_source(provided_key, db=db)
    return resolved


def _post_gemini_flash_lite(api_key: str, payload: Dict[str, Any], timeout: float = 15.0) -> Dict[str, Any]:
    """Mengirim request ke Gemini Latest Flash-Lite via header x-goog-api-key dengan fallback IPv4."""
    import httpx

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_FLASH_LITE_MODEL}:generateContent"
    headers = {
        "Content-Type": "application/json",
        "x-goog-api-key": api_key,
    }
    resp = None
    try:
        transport = httpx.HTTPTransport(local_address="0.0.0.0")
        with httpx.Client(transport=transport, timeout=timeout) as client:
            resp = client.post(url, json=payload, headers=headers)
    except OSError:
        with httpx.Client(timeout=timeout) as client:
            resp = client.post(url, json=payload, headers=headers)

    if resp.status_code != 200:
        err_msg = f"HTTP {resp.status_code}"
        try:
            err_body = resp.json()
            err_msg = err_body.get("error", {}).get("message") or err_msg
        except Exception:
            pass
        raise RuntimeError(err_msg)
    return resp.json()


def test_gemini_api_key(provided_key: Optional[str] = None, db: Optional[Session] = None) -> Dict[str, Any]:
    """Uji konektivitas API Key Google Gemini ke alias model gemini-flash-lite-latest."""
    resolved, source = _resolve_gemini_api_key_with_source(provided_key, db=db)
    if not resolved:
        return {
            "ok": False,
            "source": "none",
            "model": GEMINI_FLASH_LITE_MODEL,
            "message": "API Key Gemini belum diisi pada browser, pengaturan global Admin, maupun environment server (.env).",
        }

    payload = {
        "contents": [{"parts": [{"text": "Balas tepat satu kata: OK"}]}],
        "generationConfig": {
            "temperature": 0.0,
            "maxOutputTokens": 12,
            "thinkingConfig": {"thinkingLevel": "minimal"},
        },
    }
    try:
        res_json = _post_gemini_flash_lite(resolved, payload, timeout=12.0)
        model_version = res_json.get("modelVersion") or GEMINI_FLASH_LITE_MODEL
        usage = res_json.get("usageMetadata", {})
        masked = f"{resolved[:5]}...{resolved[-4:]}" if len(resolved) > 12 else "***"
        return {
            "ok": True,
            "source": source,
            "key_masked": masked,
            "model": GEMINI_FLASH_LITE_MODEL,
            "model_version": model_version,
            "total_tokens": usage.get("totalTokenCount", 0),
            "message": f"Koneksi berhasil! Model aktif: {GEMINI_FLASH_LITE_MODEL} ({model_version}).",
        }
    except Exception as exc:
        return {
            "ok": False,
            "source": source,
            "model": GEMINI_FLASH_LITE_MODEL,
            "message": f"Gagal terhubung ke Gemini API ({GEMINI_FLASH_LITE_MODEL}): {str(exc)}",
        }


def _compress_template_background_image(raw_bytes: bytes, max_width: int = 1920, quality: int = 82) -> bytes:
    """Mengompresi dan mengoptimalkan gambar latar belakang template ke rasio A4 Landscape (~150-180 DPI)
    sehingga ukuran file sangat hemat (~90-160 KB) dengan teks dan elemen desain yang tetap jernih."""
    if not raw_bytes:
        return raw_bytes
    try:
        from PIL import Image
        img = Image.open(io.BytesIO(raw_bytes))
        # Tangani transparansi bila ada
        if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
            rgba = img.convert("RGBA")
            bg = Image.new("RGB", rgba.size, (255, 255, 255))
            bg.paste(rgba, mask=rgba.split()[3])
            img_rgb = bg
        else:
            img_rgb = img.convert("RGB")

        w, h = img_rgb.size
        # Jika gambar sudah hemat (<= 150 KB) dan dimensinya tidak berlebihan, pertahankan
        if len(raw_bytes) <= 150 * 1024 and w <= max_width:
            return raw_bytes

        target_w = min(w, max_width)
        target_h = int(target_w * 595.32 / 841.92)
        resized = img_rgb.resize((target_w, target_h), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        resized.save(buf, format="JPEG", quality=quality, optimize=True)
        compressed = buf.getvalue()
        if len(compressed) < len(raw_bytes):
            return compressed
        return raw_bytes
    except Exception:
        return raw_bytes


def clear_template_cache():
    """Mengosongkan cache in-memory untuk memuat ulang template terbaru."""
    global _CACHED_DEFAULT_TEMPLATE_BYTES, _CACHED_CUSTOM_TEMPLATE_BYTES
    _CACHED_DEFAULT_TEMPLATE_BYTES = None
    _CACHED_CUSTOM_TEMPLATE_BYTES = None


def _get_default_template_image_bytes() -> bytes:
    """Mendapatkan bytes gambar template latar belakang sertifikat resmi bawaan korporat PLN NPS & Danantara.
    Mendukung multi-path fallback (services/assets, root, public/img) dan cache in-memory
    agar 100% tahan uji di Vercel Serverless Lambda."""
    global _CACHED_DEFAULT_TEMPLATE_BYTES
    if _CACHED_DEFAULT_TEMPLATE_BYTES:
        return _CACHED_DEFAULT_TEMPLATE_BYTES

    candidates = [
        # 1. Lokasi internal modul services/assets (100% dipaketkan runtime Vercel Python)
        os.path.join(os.path.dirname(__file__), "assets", "certificate_template_base.jpg"),
        # 2. Lokasi root file resmi dari user ('Template desain sertifikat.png')
        os.path.join(ROOT_DIR, "Template desain sertifikat.png"),
        # 3. Lokasi assets absolut
        os.path.join(ROOT_DIR, "services", "assets", "certificate_template_base.jpg"),
        # 4. Lokasi public static
        os.path.join(ROOT_DIR, "public", "img", "certificate_template_base.jpg"),
    ]

    for p in candidates:
        if os.path.isfile(p):
            try:
                # Bila file PNG resolusi besar (~6MB), resize & kompres optimal untuk PDF
                if p.lower().endswith(".png"):
                    from PIL import Image
                    img = Image.open(p).convert("RGB")
                    # Target optimal A4 Landscape 1920x1358 (165 DPI, jernih dan hemat <= 160 KB)
                    target_w = 1920
                    target_h = int(target_w * 595.32 / 841.92)
                    img_hq = img.resize((target_w, target_h), Image.Resampling.LANCZOS)
                    buf = io.BytesIO()
                    img_hq.save(buf, format="JPEG", quality=80, optimize=True)
                    _CACHED_DEFAULT_TEMPLATE_BYTES = buf.getvalue()
                    return _CACHED_DEFAULT_TEMPLATE_BYTES
                else:
                    with open(p, "rb") as fh:
                        raw_b = fh.read()
                        _CACHED_DEFAULT_TEMPLATE_BYTES = _compress_template_background_image(raw_b, max_width=1920, quality=80)
                        return _CACHED_DEFAULT_TEMPLATE_BYTES
            except Exception:
                pass

    # 5. Fallback ke modul Python terkompilasi (100% tahan uji di Vercel Serverless tanpa dependensi filesystem)
    try:
        import base64
        from services.assets.template_embedded import TEMPLATE_JPEG_B64
        _CACHED_DEFAULT_TEMPLATE_BYTES = base64.b64decode(TEMPLATE_JPEG_B64)
        return _CACHED_DEFAULT_TEMPLATE_BYTES
    except Exception:
        pass

    raise RuntimeError("Berkas template sertifikat tidak ditemukan di runtime server.")


def _load_template_bytes(tpl: Optional[TemplateSertifikatEksternal]) -> Optional[bytes]:
    """Memuat biner gambar template via `DocumentStorageAdapter` dengan fallback legacy BYTEA."""
    if tpl is None:
        return None
    backend_name = (getattr(tpl, "storage_backend", None) or "").strip().lower()
    skey = getattr(tpl, "storage_key", None)
    if backend_name not in ("", "database", "database_bytea") and skey:
        try:
            ext_bytes = get_storage_backend_for_name(backend_name).get_bytes(skey)
            if ext_bytes:
                return bytes(ext_bytes)
        except Exception:
            pass
    if tpl.isi_bytes:
        return bytes(tpl.isi_bytes)
    return None


def get_template_bytes_by_id(db: Optional[Session], id_template: Optional[int]) -> Tuple[bytes, str]:
    """Mengembalikan bytes dan mime_type template berdasarkan id_template spesifik (0 atau None = default)."""
    if not id_template or id_template <= 0:
        return _get_default_template_image_bytes(), "image/jpeg"

    try:
        if db is not None:
            tpl = db.query(TemplateSertifikatEksternal).filter_by(id_template=id_template).first()
            raw_tpl = _load_template_bytes(tpl)
            if tpl and raw_tpl:
                return raw_tpl, tpl.mime_type or "image/jpeg"
        else:
            from config.database import SessionLocal
            with SessionLocal() as session:
                tpl = session.query(TemplateSertifikatEksternal).filter_by(id_template=id_template).first()
                raw_tpl = _load_template_bytes(tpl)
                if tpl and raw_tpl:
                    return raw_tpl, tpl.mime_type or "image/jpeg"
    except Exception:
        pass

    return _get_default_template_image_bytes(), "image/jpeg"


def _get_template_image_bytes(db: Optional[Session] = None, id_template: Optional[Any] = None) -> bytes:
    """Mendapatkan bytes gambar template latar belakang sertifikat.
    Prioritas:
    1. Bila id_template spesifik diberikan:
       - id_template == 0: Template standar resmi korporat bawaan (PLN NPS & Danantara).
       - id_template > 0: Template kustom spesifik dari DB.
    2. Bila id_template is None atau kosong (""):
       - Gunakan template kustom yang sedang aktif (is_active=True).
       - Bila tidak ada template kustom aktif, fallback ke template standar resmi korporat bawaan.
    """
    if id_template is not None and str(id_template).strip() != "":
        try:
            id_int = int(id_template)
            if id_int == 0:
                return _get_default_template_image_bytes()
            if id_int > 0:
                return get_template_bytes_by_id(db, id_int)[0]
        except (ValueError, TypeError):
            pass

    try:
        if db is not None:
            active_tpl = (
                db.query(TemplateSertifikatEksternal)
                .filter_by(is_active=True)
                .order_by(TemplateSertifikatEksternal.id_template.desc())
                .first()
            )
            raw_tpl = _load_template_bytes(active_tpl)
            if raw_tpl:
                return raw_tpl
        else:
            from config.database import SessionLocal
            with SessionLocal() as session:
                active_tpl = (
                    session.query(TemplateSertifikatEksternal)
                    .filter_by(is_active=True)
                    .order_by(TemplateSertifikatEksternal.id_template.desc())
                    .first()
                )
                raw_tpl = _load_template_bytes(active_tpl)
                if raw_tpl:
                    return raw_tpl
    except Exception:
        pass

    return _get_default_template_image_bytes()


def get_active_template_info(db: Session) -> Dict[str, Any]:
    """Mengambil informasi metadata template desain sertifikat yang sedang aktif."""
    active_tpl = (
        db.query(TemplateSertifikatEksternal)
        .filter_by(is_active=True)
        .order_by(TemplateSertifikatEksternal.id_template.desc())
        .first()
    )
    if active_tpl:
        uploader_name = "Administrator"
        if active_tpl.uploaded_by:
            user_obj = db.query(User).filter_by(id_user=active_tpl.uploaded_by).first()
            if user_obj:
                if user_obj.pegawai and user_obj.pegawai.nama_lengkap:
                    uploader_name = user_obj.pegawai.nama_lengkap
                else:
                    uploader_name = user_obj.username_nid

        return {
            "is_custom": True,
            "status_label": "Template Kustom Aktif",
            "id_template": active_tpl.id_template,
            "nama_template": active_tpl.nama_template,
            "kategori_template": _normalize_template_category(getattr(active_tpl, "kategori_template", None)),
            "file_name": active_tpl.file_name,
            "mime_type": active_tpl.mime_type or "image/jpeg",
            "ukuran_bytes": active_tpl.ukuran_bytes,
            "ukuran_formatted": f"{active_tpl.ukuran_bytes / 1024:.1f} KB",
            "lebar_px": active_tpl.lebar_px or 2400,
            "tinggi_px": active_tpl.tinggi_px or 1697,
            "catatan": active_tpl.catatan or "",
            "has_custom_layout": bool(active_tpl.layout_config),
            "id_dokumen_ttd": getattr(active_tpl, "id_dokumen_ttd", None),
            "has_signature": bool(getattr(active_tpl, "id_dokumen_ttd", None)),
            "uploaded_by_name": uploader_name,
            "created_at": iso_utc(active_tpl.created_at),
            "updated_at": iso_utc(active_tpl.updated_at),
            "preview_url": "/api/sertifikat-eksternal/template-desain/preview-image",
        }

    default_bytes = _get_default_template_image_bytes()
    return {
        "is_custom": False,
        "status_label": "Template Standar Korporat (PLN NPS & Danantara)",
        "id_template": None,
        "nama_template": "Desain Resmi Korporat (Default)",
        "kategori_template": DEFAULT_TEMPLATE_CATEGORY,
        "file_name": "Template desain sertifikat.png",
        "mime_type": "image/jpeg",
        "ukuran_bytes": len(default_bytes),
        "ukuran_formatted": f"{len(default_bytes) / 1024:.1f} KB",
        "lebar_px": 2400,
        "tinggi_px": 1697,
        "catatan": "Template standar resmi PT PLN Nusantara Power Services & Danantara Indonesia",
        "has_custom_layout": False,
        "id_dokumen_ttd": None,
        "has_signature": False,
        "uploaded_by_name": "Sistem (Default)",
        "created_at": None,
        "updated_at": None,
        "preview_url": "/api/sertifikat-eksternal/template-desain/preview-image",
    }


DEFAULT_TEMPLATE_CATEGORY = "Umum / Korporat"
TEMPLATE_CATEGORIES_PRESET: List[str] = [
    "Umum / Korporat",
    "K3 & Keselamatan",
    "Pelatihan Teknis",
    "Kompetensi & Sertifikasi",
    "Kepemimpinan",
]


def _normalize_template_category(raw: Optional[str]) -> str:
    val = " ".join(str(raw or "").strip().split())
    if not val:
        return DEFAULT_TEMPLATE_CATEGORY
    return val[:80]


def get_active_template_image(db: Session) -> Tuple[bytes, str]:
    """Mengembalikan bytes gambar dan mime_type template aktif untuk pratinjau browser."""
    active_tpl = (
        db.query(TemplateSertifikatEksternal)
        .filter_by(is_active=True)
        .order_by(TemplateSertifikatEksternal.id_template.desc())
        .first()
    )
    raw_tpl = _load_template_bytes(active_tpl)
    if active_tpl and raw_tpl:
        return raw_tpl, active_tpl.mime_type or "image/jpeg"
    return _get_default_template_image_bytes(), "image/jpeg"


DEFAULT_CERTIFICATE_LAYOUT: Dict[str, Any] = {
    "nomor": {"x": 420.96, "y": 154.0, "size": 11.5, "align": "center"},
    "cover_nomor_box": False,
    "cover_nomor_rect": {"x1": 330.0, "y1": 144.0, "x2": 512.0, "y2": 159.0},
    "show_subtitle": False,
    "subtitle": {
        "x": 420.96,
        "y": 214.0,
        "size": 14.0,
        "align": "center",
        "text": "This certificate is proudly presented to",
    },
    "nama": {"x": 420.96, "y": 244.0, "size": 26.0, "align": "center"},
    "nid": {"x": 420.96, "y": 266.0, "size": 12.5, "align": "center"},
    "instansi": {"x": 420.96, "y": 284.0, "size": 12.5, "align": "center"},
    "recognition": {
        "x": 420.96,
        "y": 304.0,
        "size": 12.5,
        "align": "center",
        "text": "In recognition of the successful completion of the:",
    },
    "judul": {"x": 420.96, "y": 332.0, "size": 20.0, "align": "center"},
    "penyelenggara_div": {"x": 420.96, "y": 362.0, "size": 12.5, "align": "center"},
    "penyelenggara_corp": {"x": 420.96, "y": 379.0, "size": 12.5, "align": "center"},
    "pelaksanaan": {"x": 420.96, "y": 396.0, "size": 12.5, "align": "center"},
    "signature_image": {
        "x": 365.96,
        "y": 412.0,
        "width": 110.0,
        "height": 48.0,
        "keep_aspect": True,
        "visible": True,
    },
    "kota_tgl": {"x": 745.0, "y": 442.0, "size": 11.0, "align": "right"},
    "show_signer": True,
    "signer": {
        "x": 420.96,
        "y_nama": 476.0,
        "y_jabatan": 496.0,
        "y_unit": 511.0,
        "size_nama": 13.0,
        "size_jabatan": 10.5,
        "size_unit": 10.5,
        "align": "center",
    },
    "cover_signer_box": False,
    "cover_rect": {"x1": 320.0, "y1": 460.0, "x2": 560.0, "y2": 522.0},
    "show_qr": True,
    "qr_with_logo": True,
    "qr_code": {
        "x": 72.0,
        "y": 470.0,
        "size": 62.0,
        "show_caption": True,
        "caption": "Scan Verifikasi",
        "caption_size": 6.8,
        "with_logo": True,
    },
}


_HEX_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
_VALID_LAYOUT_ALIGNS = frozenset({"left", "center", "right"})
_LAYOUT_TEXT_FIELDS = (
    "nomor",
    "subtitle",
    "nama",
    "nid",
    "instansi",
    "recognition",
    "judul",
    "penyelenggara_div",
    "penyelenggara_corp",
    "pelaksanaan",
    "kota_tgl",
)
_LAYOUT_EDITABLE_TEXT_FIELDS = frozenset({"subtitle", "recognition"})


def _resolve_pdf_font(base_font: str, field_cfg: Optional[Dict[str, Any]]) -> str:
    """Memetakan kombinasi bold/italic pada konfigurasi field ke font built-in PyMuPDF."""
    default_bold = base_font in ("hebo", "hebi")
    default_italic = base_font in ("heit", "hebi")
    cfg = field_cfg if isinstance(field_cfg, dict) else {}
    bold = bool(cfg["bold"]) if isinstance(cfg.get("bold"), bool) else default_bold
    italic = bool(cfg["italic"]) if isinstance(cfg.get("italic"), bool) else default_italic
    if bold and italic:
        return "hebi"
    if bold:
        return "hebo"
    if italic:
        return "heit"
    return "helv"


def _parse_hex_color(hex_str: Any, fallback: Tuple[float, float, float]) -> Tuple[float, float, float]:
    """Mengonversi warna #RRGGBB tervalidasi menjadi tuple RGB skala 0..1 untuk PyMuPDF."""
    if isinstance(hex_str, str):
        cleaned = hex_str.strip()
        if _HEX_COLOR_RE.match(cleaned):
            r = int(cleaned[1:3], 16) / 255.0
            g = int(cleaned[3:5], 16) / 255.0
            b = int(cleaned[5:7], 16) / 255.0
            return (round(r, 4), round(g, 4), round(b, 4))
    return fallback


def _clamp_layout_float(val: Any, min_v: float, max_v: float) -> Optional[float]:
    if isinstance(val, bool):
        return None
    try:
        num = float(val)
    except (TypeError, ValueError):
        return None
    if num != num:  # NaN guard
        return None
    return round(max(min_v, min(max_v, num)), 2)


def _sanitize_layout_config(raw: Any) -> Dict[str, Any]:
    """Menyaring dan membatasi konfigurasi tata letak ke batas kanvas A4 Landscape (841.92 x 595.32 pt)."""
    if not isinstance(raw, dict):
        return {}
    clean: Dict[str, Any] = {}

    if "layout_version" in raw:
        try:
            ver = int(raw["layout_version"])
            clean["layout_version"] = 2 if ver >= 2 else 1
        except (TypeError, ValueError):
            pass

    for bkey in ("cover_nomor_box", "show_subtitle", "show_signer", "cover_signer_box", "show_qr", "qr_with_logo"):
        if bkey in raw and isinstance(raw[bkey], bool):
            clean[bkey] = raw[bkey]

    for rkey in ("cover_nomor_rect", "cover_rect"):
        rval = raw.get(rkey)
        if isinstance(rval, dict):
            rclean: Dict[str, Any] = {}
            x1 = _clamp_layout_float(rval.get("x1"), 0.0, 841.92)
            x2 = _clamp_layout_float(rval.get("x2"), 0.0, 841.92)
            y1 = _clamp_layout_float(rval.get("y1"), 0.0, 595.32)
            y2 = _clamp_layout_float(rval.get("y2"), 0.0, 595.32)
            if x1 is not None:
                rclean["x1"] = x1
            if x2 is not None:
                rclean["x2"] = round(max(x2, (x1 if x1 is not None else 0.0) + 4.0), 2)
                if rclean["x2"] > 841.92:
                    rclean["x2"] = 841.92
            if y1 is not None:
                rclean["y1"] = y1
            if y2 is not None:
                rclean["y2"] = round(max(y2, (y1 if y1 is not None else 0.0) + 4.0), 2)
                if rclean["y2"] > 595.32:
                    rclean["y2"] = 595.32
            if isinstance(rval.get("visible"), bool):
                rclean["visible"] = rval["visible"]
            if rclean:
                clean[rkey] = rclean

    for fkey in _LAYOUT_TEXT_FIELDS:
        fval = raw.get(fkey)
        if not isinstance(fval, dict):
            continue
        fclean: Dict[str, Any] = {}
        xv = _clamp_layout_float(fval.get("x"), 0.0, 841.92)
        yv = _clamp_layout_float(fval.get("y"), 0.0, 595.32)
        sv = _clamp_layout_float(fval.get("size"), 6.0, 72.0)
        if xv is not None:
            fclean["x"] = xv
        if yv is not None:
            fclean["y"] = yv
        if sv is not None:
            fclean["size"] = sv
        align = fval.get("align")
        if isinstance(align, str) and align.strip().lower() in _VALID_LAYOUT_ALIGNS:
            fclean["align"] = align.strip().lower()
        color = fval.get("color")
        if isinstance(color, str) and _HEX_COLOR_RE.match(color.strip()):
            fclean["color"] = color.strip().upper()
        for bk in ("bold", "italic", "visible"):
            if isinstance(fval.get(bk), bool):
                fclean[bk] = fval[bk]
        if fkey in _LAYOUT_EDITABLE_TEXT_FIELDS and isinstance(fval.get("text"), str):
            fclean["text"] = fval["text"].strip()[:200]
        if fclean:
            clean[fkey] = fclean

    sval = raw.get("signer")
    if isinstance(sval, dict):
        sclean: Dict[str, Any] = {}
        sx = _clamp_layout_float(sval.get("x"), 0.0, 841.92)
        if sx is not None:
            sclean["x"] = sx
        for yk in ("y_nama", "y_jabatan", "y_unit"):
            yv = _clamp_layout_float(sval.get(yk), 0.0, 595.32)
            if yv is not None:
                sclean[yk] = yv
        for sk in ("size_nama", "size_jabatan", "size_unit"):
            sv = _clamp_layout_float(sval.get(sk), 6.0, 72.0)
            if sv is not None:
                sclean[sk] = sv
        lg = _clamp_layout_float(sval.get("line_gap"), 6.0, 48.0)
        if lg is not None:
            sclean["line_gap"] = lg
        align = sval.get("align")
        if isinstance(align, str) and align.strip().lower() in _VALID_LAYOUT_ALIGNS:
            sclean["align"] = align.strip().lower()
        color = sval.get("color")
        if isinstance(color, str) and _HEX_COLOR_RE.match(color.strip()):
            sclean["color"] = color.strip().upper()
        for bk in ("bold", "italic", "visible"):
            if isinstance(sval.get(bk), bool):
                sclean[bk] = sval[bk]
        if sclean:
            clean["signer"] = sclean

    sig_img_val = raw.get("signature_image")
    if isinstance(sig_img_val, dict):
        sig_clean: Dict[str, Any] = {}
        sx = _clamp_layout_float(sig_img_val.get("x"), 0.0, 841.92)
        sy = _clamp_layout_float(sig_img_val.get("y"), 0.0, 595.32)
        sw = _clamp_layout_float(sig_img_val.get("width"), 20.0, 420.0)
        sh = _clamp_layout_float(sig_img_val.get("height"), 12.0, 240.0)
        if sx is not None:
            sig_clean["x"] = sx
        if sy is not None:
            sig_clean["y"] = sy
        if sw is not None:
            sig_clean["width"] = sw
        if sh is not None:
            sig_clean["height"] = sh
        for bk in ("keep_aspect", "visible"):
            if isinstance(sig_img_val.get(bk), bool):
                sig_clean[bk] = sig_img_val[bk]
        if sig_clean:
            clean["signature_image"] = sig_clean

    qval = raw.get("qr_code")
    if isinstance(qval, dict):
        qclean: Dict[str, Any] = {}
        qx = _clamp_layout_float(qval.get("x"), 0.0, 817.92)
        qy = _clamp_layout_float(qval.get("y"), 0.0, 571.32)
        qs = _clamp_layout_float(qval.get("size"), 24.0, 220.0)
        qcs = _clamp_layout_float(qval.get("caption_size"), 5.0, 18.0)
        if qx is not None:
            qclean["x"] = qx
        if qy is not None:
            qclean["y"] = qy
        if qs is not None:
            qclean["size"] = qs
        if qcs is not None:
            qclean["caption_size"] = qcs
        for bk in ("show_caption", "with_logo", "visible"):
            if isinstance(qval.get(bk), bool):
                qclean[bk] = qval[bk]
        if isinstance(qval.get("caption"), str):
            qclean["caption"] = qval["caption"].strip()[:200]
        if qclean:
            clean["qr_code"] = qclean

    return clean


def _merge_layout_dicts(target: Dict[str, Any], source: Dict[str, Any]):
    """Menggabungkan dictionary konfigurasi tata letak secara rekursif."""
    if not isinstance(source, dict):
        return
    for k, v in source.items():
        if isinstance(v, dict) and k in target and isinstance(target[k], dict):
            _merge_layout_dicts(target[k], v)
        else:
            target[k] = v


def get_default_layout_config() -> Dict[str, Any]:
    """Mengembalikan salinan independen konfigurasi tata letak standar resmi korporat."""
    return copy.deepcopy(DEFAULT_CERTIFICATE_LAYOUT)


def _rect_ink_ratio_pt(
    img_gray: Any,
    x0_pt: float,
    y0_pt: float,
    x1_pt: float,
    y1_pt: float,
    thresh: int = 185,
) -> float:
    """Menghitung rasio piksel gelap (< thresh) pada area koordinat PDF (841.92 x 595.32 pt)."""
    w, h = img_gray.size
    px0 = max(0, int(x0_pt * w / 841.92))
    py0 = max(0, int(y0_pt * h / 595.32))
    px1 = min(w, int(x1_pt * w / 841.92))
    py1 = min(h, int(y1_pt * h / 595.32))
    if px1 <= px0 or py1 <= py0:
        return 0.0
    crop = img_gray.crop((px0, py0, px1, py1))
    hist = crop.histogram()
    total = sum(hist)
    if not total:
        return 0.0
    dark = sum(hist[:thresh])
    return dark / total


def adapt_layout_to_design_image(
    base_layout: Optional[Dict[str, Any]] = None,
    design_bytes: Optional[bytes] = None,
) -> Dict[str, Any]:
    """
    Menganalisis gambar latar template desain untuk menyesuaikan tata letak secara cerdas:
    1. Mendeteksi apakah area tengah di bawah medali (y=142..163) kosong atau tertutup medali.
       Jika tertutup medali, nomor sertifikat ditempatkan di kiri atas (x=72, y=108.3, align='left').
    2. Mendeteksi apakah kalimat pengantar ('This certificate is proudly presented to')
       sudah tercetak pada gambar latar (y=208..226). Jika belum ada, show_subtitle=True.
    3. Mendeteksi apakah blok penandatangan (WILLY SISKA / jabatan) sudah tercetak di bagian
       bawah tengah gambar latar (y=515..565). Jika sudah tercetak, show_signer=False dan
       kota_tgl disejajarkan di kanan bawah (y=541.7). Jika belum, show_signer=True.
    """
    layout = copy.deepcopy(base_layout if isinstance(base_layout, dict) else DEFAULT_CERTIFICATE_LAYOUT)
    if not design_bytes:
        return layout

    try:
        from PIL import Image
        img_gray = Image.open(io.BytesIO(design_bytes)).convert("L")
    except Exception:
        return layout

    # 1. Cek apakah ruang nomor di tengah bawah medali (y=142..163) kosong atau terhalang medali/ornamen
    medal_gap_ink = _rect_ink_ratio_pt(img_gray, 350.0, 142.0, 490.0, 163.0)
    if medal_gap_ink > 0.05:
        # Area tengah bawah medali penuh oleh grafik medali -> gunakan posisi kiri atas di bawah logo
        layout["nomor"] = {"x": 72.0, "y": 108.3, "size": 12.0, "align": "left"}
    else:
        layout["nomor"] = {"x": 420.96, "y": 154.0, "size": 11.5, "align": "center"}
    layout["cover_nomor_box"] = False

    # 2. Cek apakah subtitle ('This certificate is proudly presented to') sudah tercetak pada background
    subtitle_ink = _rect_ink_ratio_pt(img_gray, 280.0, 208.0, 560.0, 226.0)
    if subtitle_ink > 0.03:
        layout["show_subtitle"] = False
    else:
        layout["show_subtitle"] = True

    layout["subtitle"] = {
        "x": 420.96,
        "y": 214.0,
        "size": 14.0,
        "align": "center",
        "text": layout.get("subtitle", {}).get("text", "This certificate is proudly presented to"),
    }
    layout["nama"] = {"x": 420.96, "y": 244.0, "size": 26.0, "align": "center"}
    layout["nid"] = {"x": 420.96, "y": 266.0, "size": 12.5, "align": "center"}
    layout["instansi"] = {"x": 420.96, "y": 284.0, "size": 12.5, "align": "center"}
    layout["recognition"] = {
        "x": 420.96,
        "y": 304.0,
        "size": 12.5,
        "align": "center",
        "text": layout.get("recognition", {}).get("text", "In recognition of the successful completion of the:"),
    }
    layout["judul"] = {"x": 420.96, "y": 332.0, "size": 20.0, "align": "center"}
    layout["penyelenggara_div"] = {"x": 420.96, "y": 362.0, "size": 12.5, "align": "center"}
    layout["penyelenggara_corp"] = {"x": 420.96, "y": 379.0, "size": 12.5, "align": "center"}
    layout["pelaksanaan"] = {"x": 420.96, "y": 396.0, "size": 12.5, "align": "center"}
    if not isinstance(layout.get("signature_image"), dict):
        layout["signature_image"] = copy.deepcopy(DEFAULT_CERTIFICATE_LAYOUT["signature_image"])

    # 3. Cek apakah blok penandatangan (WILLY SISKA) sudah tercetak di bagian bawah tengah gambar
    signer_lo_center = _rect_ink_ratio_pt(img_gray, 330.0, 515.0, 510.0, 565.0)
    signer_lo_left = _rect_ink_ratio_pt(img_gray, 200.0, 515.0, 290.0, 555.0)
    signer_hi_center = _rect_ink_ratio_pt(img_gray, 330.0, 445.0, 510.0, 492.0)
    signer_hi_left = _rect_ink_ratio_pt(img_gray, 200.0, 445.0, 290.0, 492.0)

    has_preprinted_signer_lo = (0.03 <= signer_lo_center <= 0.40) and (signer_lo_left < 0.025)
    has_preprinted_signer_hi = (0.03 <= signer_hi_center <= 0.40) and (signer_hi_left < 0.025)

    if has_preprinted_signer_lo or has_preprinted_signer_hi:
        layout["show_signer"] = False
        _, det_cx, det_y_nm, det_y_jb, det_y_un = _detect_and_erase_prebuilt_signer(
            design_bytes,
            erase_name=False,
            erase_jabatan=False,
        )
        layout["kota_tgl"] = {"x": 745.0, "y": round(det_y_jb, 1) if has_preprinted_signer_lo else 472.0, "size": 11.0, "align": "right"}
        if has_preprinted_signer_lo:
            layout["signer"] = {
                "x": round(det_cx, 1),
                "y_nama": round(det_y_nm, 1),
                "y_jabatan": round(det_y_jb, 1),
                "y_unit": round(det_y_un, 1),
                "size_nama": 12.5,
                "size_jabatan": 10.5,
                "size_unit": 10.5,
                "align": "center",
            }
    else:
        layout["show_signer"] = True
        layout["kota_tgl"] = {"x": 745.0, "y": 442.0, "size": 11.0, "align": "right"}
        layout["signer"] = {
            "x": 420.96,
            "y_nama": 476.0,
            "y_jabatan": 496.0,
            "y_unit": 511.0,
            "size_nama": 13.0,
            "size_jabatan": 10.5,
            "size_unit": 10.5,
            "align": "center",
        }

    return layout


def _detect_and_erase_prebuilt_signer(
    tpl_bytes: Optional[bytes],
    erase_name: bool = False,
    erase_jabatan: bool = False,
) -> Tuple[bytes, float, float, float, float]:
    """
    Mendeteksi posisi presisi baris nama & jabatan penandatangan bawaan (di atas & di bawah garis emas)
    pada gambar template, serta menghapus piksel teks lama baris-demi-baris menggunakan warna latar asli
    pada baris tersebut (inpainting tanpa kotak putih / tanpa memutus garis latar).
    Mengembalikan: (image_bytes, center_x_pt, y_nama_pt, y_jabatan_pt, y_unit_pt).
    """
    if not tpl_bytes:
        return b"", 418.0, 534.5, 554.0, 568.0

    try:
        from PIL import Image
        img = Image.open(io.BytesIO(tpl_bytes)).convert("RGB")
        w, h = img.size
        sx, sy = w / 841.92, h / 595.32
        pix = img.load()

        y_start = int(440 * sy)
        y_end = min(h - 1, int(580 * sy))
        x_scan1 = int(332 * sx)
        x_scan2 = int(508 * sx)

        row_bg: Dict[int, Tuple[int, int, int]] = {}
        gold_rows: List[int] = []
        dark_rows: List[int] = []

        for py in range(y_start, y_end):
            samples = (
                [pix[int(x * sx), py] for x in range(298, 328, 2)]
                + [pix[int(x * sx), py] for x in range(512, 542, 2)]
            )
            bg_r = sorted(p[0] for p in samples)[len(samples) // 2]
            bg_g = sorted(p[1] for p in samples)[len(samples) // 2]
            bg_b = sorted(p[2] for p in samples)[len(samples) // 2]
            row_bg[py] = (bg_r, bg_g, bg_b)

            g_cnt = 0
            d_cnt = 0
            for px in range(x_scan1, x_scan2, 2):
                r, g, b = pix[px, py]
                diff = max(abs(r - bg_r), abs(g - bg_g), abs(b - bg_b))
                if diff > 22:
                    if r > b + 20 and r > 110:
                        g_cnt += 1
                    else:
                        d_cnt += 1
            if g_cnt > int((x_scan2 - x_scan1) * 0.16):
                gold_rows.append(py)
            elif d_cnt >= 3:
                dark_rows.append(py)

        if not gold_rows:
            return tpl_bytes, 418.0, 534.5, 554.0, 568.0

        # Ambil kelompok garis emas paling bawah (area penandatangan)
        gold_clusters: List[List[int]] = []
        for py in gold_rows:
            if not gold_clusters or py - gold_clusters[-1][-1] > int(8 * sy):
                gold_clusters.append([py])
            else:
                gold_clusters[-1].append(py)
        target_gold = gold_clusters[-1]
        py_gold_top = min(target_gold)
        py_gold_bot = max(target_gold)

        # Baris teks Nama Penandatangan berada tepat di atas py_gold_top (dalam jarak <= 28 pt)
        name_rows = [py for py in dark_rows if (py_gold_top - int(28 * sy)) <= py < (py_gold_top - 1)]
        if name_rows:
            py_name_top = min(name_rows)
            py_name_bot = max(name_rows)
        else:
            py_name_bot = py_gold_top - int(3.5 * sy)
            py_name_top = py_name_bot - int(12 * sy)

        # Cari titik tengah horizontal garis emas
        gold_xs: List[int] = []
        py_mid_gold = (py_gold_top + py_gold_bot) // 2
        bg_r, bg_g, bg_b = row_bg.get(py_mid_gold, (255, 255, 255))
        for px in range(int(310 * sx), int(530 * sx)):
            r, g, b = pix[px, py_mid_gold]
            if r > b + 18 and max(abs(r - bg_r), abs(g - bg_g), abs(b - bg_b)) > 16:
                gold_xs.append(px)
        center_x_pt = ((min(gold_xs) + max(gold_xs)) / 2.0) / sx if gold_xs else 418.0

        # Baris teks Jabatan & Unit di bawah py_gold_bot
        below_rows = [py for py in dark_rows if (py_gold_bot + 2) < py <= min(y_end - 1, py_gold_bot + int(36 * sy))]
        below_clusters: List[List[int]] = []
        for py in below_rows:
            if not below_clusters or py - below_clusters[-1][-1] > int(3.2 * sy):
                below_clusters.append([py])
            else:
                below_clusters[-1].append(py)

        if below_clusters:
            py_jab_top = min(below_clusters[0])
            py_jab_bot = max(below_clusters[0])
        else:
            py_jab_top = py_gold_bot + int(5 * sy)
            py_jab_bot = py_gold_bot + int(14 * sy)

        if len(below_clusters) >= 2:
            py_unit_bot = max(below_clusters[1])
        else:
            py_unit_bot = py_jab_bot + int(13 * sy)

        if not erase_name and not erase_jabatan:
            return tpl_bytes, center_x_pt, (py_name_bot / sy), (py_jab_bot / sy), (py_unit_bot / sy)

        if erase_name:
            for py in range(max(y_start, py_name_top - 3), min(py_gold_top - 2, py_name_bot + 4)):
                bg = row_bg.get(py, (255, 255, 255))
                for px in range(x_scan1, x_scan2):
                    pix[px, py] = bg

        if erase_jabatan:
            for py in range(max(py_gold_bot + 2, py_jab_top - 2), min(y_end, py_jab_bot + 3)):
                bg = row_bg.get(py, (255, 255, 255))
                for px in range(x_scan1, x_scan2):
                    pix[px, py] = bg

        out = io.BytesIO()
        img.save(out, format="JPEG", quality=96)
        return out.getvalue(), center_x_pt, (py_name_bot / sy), (py_jab_bot / sy), (py_unit_bot / sy)
    except Exception:
        return tpl_bytes, 418.0, 534.5, 554.0, 568.0


def _build_annotated_grid_image_bytes(design_bytes: bytes) -> bytes:
    """
    Membuat gambar pratinjau ber-grid koordinat (842 x 595 pt) di memori
    untuk membantu Gemini Vision AI membaca titik koordinat Y dan X secara presisi.
    """
    try:
        from PIL import Image, ImageDraw
        w_pt, h_pt = 842, 595
        img = Image.open(io.BytesIO(design_bytes)).convert("RGB").resize((w_pt, h_pt), Image.Resampling.LANCZOS)
        draw = ImageDraw.Draw(img, "RGBA")

        for y in range(50, h_pt, 25):
            is_major = (y % 50 == 0)
            color = (220, 38, 38, 110 if is_major else 55)
            draw.line([(0, y), (w_pt, y)], fill=color, width=1)
            if is_major:
                draw.rectangle([(2, y - 9), (42, y + 2)], fill=(255, 255, 255, 200))
                draw.text((4, y - 9), f"Y={y}", fill=(185, 28, 28, 255))
                draw.rectangle([(w_pt - 44, y - 9), (w_pt - 2, y + 2)], fill=(255, 255, 255, 200))
                draw.text((w_pt - 42, y - 9), f"Y={y}", fill=(185, 28, 28, 255))

        for x in range(50, w_pt, 50):
            is_center = (x == 400 or x == 450)
            color = (2, 132, 199, 100 if is_center else 50)
            draw.line([(x, 0), (x, h_pt)], fill=color, width=1)
            if x % 100 == 0:
                draw.rectangle([(x - 18, 2), (x + 22, 14)], fill=(255, 255, 255, 200))
                draw.text((x - 16, 2), f"X={x}", fill=(3, 105, 161, 255))

        draw.line([(421, 0), (421, h_pt)], fill=(22, 163, 74, 130), width=1)
        out = io.BytesIO()
        img.save(out, format="JPEG", quality=88)
        return out.getvalue()
    except Exception:
        return design_bytes


def analyze_layout_with_gemini_ai(
    design_bytes: bytes,
    gemini_api_key: Optional[str] = None,
    sample_bytes: Optional[bytes] = None,
    base_layout: Optional[Dict[str, Any]] = None,
    db: Optional[Session] = None,
) -> Tuple[Dict[str, Any], bool, str]:
    """
    Menganalisis tata letak sertifikat secara cerdas menggunakan Gemini Latest Flash-Lite
    (alias gemini-flash-lite-latest) dengan API Key pengguna, DB global Admin, atau server env GEMINI_API_KEY,
    dilengkapi caching SHA-256 hemat kuota dan verifikasi piksel anti-tabrakan lokal.
    Mengembalikan tuple: (layout_dict, ai_used_bool, ai_status_message).
    """
    smart_base = adapt_layout_to_design_image(
        copy.deepcopy(base_layout if isinstance(base_layout, dict) else DEFAULT_CERTIFICATE_LAYOUT),
        design_bytes=design_bytes,
    )
    api_key = _resolve_gemini_api_key(gemini_api_key, db=db)
    if not api_key:
        return smart_base, False, "Deteksi piksel lokal digunakan (API Key Gemini tidak diisi)."

    cache_h = hashlib.sha256(design_bytes + (sample_bytes or b"")).hexdigest()
    with _GEMINI_CACHE_LOCK:
        cached = _GEMINI_LAYOUT_CACHE.get(cache_h)
        if cached:
            return copy.deepcopy(cached), True, f"Tata letak dimuat dari cache cerdas ({GEMINI_FLASH_LITE_MODEL}, 0 kuota tambahan)."

    try:
        import base64

        grid_bytes = _build_annotated_grid_image_bytes(design_bytes)
        sample_img_bytes = None
        if sample_bytes and not sample_bytes.startswith(b"%PDF-"):
            try:
                from PIL import Image
                s_img = Image.open(io.BytesIO(sample_bytes)).convert("RGB")
                s_w, s_h = s_img.size
                if s_w > 842:
                    s_img = s_img.resize((842, max(1, int(842 * s_h / max(s_w, 1)))), Image.Resampling.LANCZOS)
                s_buf = io.BytesIO()
                s_img.save(s_buf, format="JPEG", quality=75, optimize=True)
                sample_img_bytes = s_buf.getvalue()
            except Exception:
                sample_img_bytes = None

        sample_hint = (
            " Gambar kedua adalah CONTOH sertifikat terisi untuk meniru posisi dan gaya tata letaknya secara tepat."
            if sample_img_bytes
            else ""
        )
        prompt_text = (
            "Anda mesin tata letak sertifikat presisi A4 Landscape (841.92x595.32 pt, origin kiri-atas 0,0). "
            "Gambar 1 memiliki grid koordinat X/Y (pt)." + sample_hint + "\n"
            "Aturan: 1) 'nomor' di bawah medali tengah (X~421,Y~155) bila celah putih cukup; bila sempit pindah ke kiri atas di bawah logo (align='left',x=72,y=108). "
            "2) 'show_subtitle': false jika kalimat pengantar sudah tercetak di gambar, true jika kosong. "
            "3) 'show_signer': false jika nama/jabatan penandatangan sudah tercetak di gambar, true jika kosong. "
            "4) Tentukan 'qr_code' (x,y pojok kiri-atas kotak QR & size 60..72 pt) di ruang kosong paling aman agar tidak menimpa logo/tanda tangan/border (default pojok kiri bawah x=62,y=476,size=68). "
            'Kembalikan JSON valid saja: {"nomor":{"x":float,"y":float,"size":float,"align":"left"|"center"|"right"},'
            '"show_subtitle":bool,"subtitle":{"y":float,"size":float},'
            '"nama":{"y":float,"size":float},"nid":{"y":float,"size":float},'
            '"instansi":{"y":float,"size":float},"recognition":{"y":float,"size":float},'
            '"judul":{"y":float,"size":float},"penyelenggara_div":{"y":float,"size":float},'
            '"penyelenggara_corp":{"y":float,"size":float},"pelaksanaan":{"y":float,"size":float},'
            '"kota_tgl":{"x":float,"y":float,"size":float,"align":"left"|"center"|"right"},'
            '"show_signer":bool,"signer":{"x":float,"y_nama":float,"y_jabatan":float,"y_unit":float,"align":"center"},'
            '"qr_code":{"x":float,"y":float,"size":float}}'
        )

        parts: List[Dict[str, Any]] = [
            {"text": prompt_text},
            {"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(grid_bytes).decode("ascii")}},
        ]
        if sample_img_bytes:
            parts.append({"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(sample_img_bytes).decode("ascii")}})

        payload = {
            "contents": [{"parts": parts}],
            "generationConfig": {
                "temperature": 0.05,
                "maxOutputTokens": 700,
                "responseMimeType": "application/json",
                "thinkingConfig": {"thinkingLevel": "minimal"},
            },
        }
        try:
            resp_data = _post_gemini_flash_lite(api_key, payload, timeout=15.0)
        except Exception as api_exc:
            msg_low = str(api_exc).lower()
            if any(k in msg_low for k in ("401", "403", "api_key_invalid", "api key not valid", "permission")):
                return smart_base, False, "API Key Gemini tidak valid atau ditolak. Menggunakan deteksi visual lokal."
            return smart_base, False, f"Gagal menghubungi Gemini API ({GEMINI_FLASH_LITE_MODEL}: {api_exc}). Menggunakan deteksi visual lokal."

        text_out = (
            resp_data.get("candidates", [{}])[0]
            .get("content", {})
            .get("parts", [{}])[0]
            .get("text", "")
        ).strip()
        if text_out.startswith("```"):
            text_out = re.sub(r"^```(?:json)?|```$", "", text_out, flags=re.MULTILINE).strip()

        ai_cfg = json.loads(text_out)
        if not isinstance(ai_cfg, dict):
            return smart_base, False, "Respons Gemini AI tidak berformat JSON objek."

        merged = copy.deepcopy(smart_base)
        _merge_layout_dicts(merged, ai_cfg)
        if isinstance(ai_cfg.get("qr_code"), dict):
            qc = ai_cfg["qr_code"]
            merged["qr_code"] = {
                "x": max(28.0, min(745.0, float(qc.get("x", 62.0)))),
                "y": max(28.0, min(508.0, float(qc.get("y", 476.0)))),
                "size": max(54.0, min(84.0, float(qc.get("size", 68.0)))),
            }

        # Verifikasi keamanan anti-tabrakan menggunakan pemeriksaan piksel aktual gambar template
        try:
            from PIL import Image
            img_gray = Image.open(io.BytesIO(design_bytes)).convert("L")
            medal_gap_ink = _rect_ink_ratio_pt(img_gray, 350.0, 142.0, 490.0, 163.0)
            if medal_gap_ink > 0.05 and merged["nomor"].get("align") == "center" and 115.0 <= float(merged["nomor"].get("y", 155.0)) <= 170.0:
                merged["nomor"] = {"x": 72.0, "y": 108.3, "size": 12.0, "align": "left"}

            subtitle_ink = _rect_ink_ratio_pt(img_gray, 280.0, 208.0, 560.0, 226.0)
            if subtitle_ink > 0.03:
                merged["show_subtitle"] = False

            signer_lo_center = _rect_ink_ratio_pt(img_gray, 330.0, 515.0, 510.0, 565.0)
            signer_lo_left = _rect_ink_ratio_pt(img_gray, 200.0, 515.0, 290.0, 555.0)
            if (0.03 <= signer_lo_center <= 0.40) and (signer_lo_left < 0.025):
                _, det_cx, det_y_nm, det_y_jb, det_y_un = _detect_and_erase_prebuilt_signer(
                    design_bytes,
                    erase_name=False,
                    erase_jabatan=False,
                )
                merged["show_signer"] = False
                merged["signer"]["x"] = round(det_cx, 1)
                merged["signer"]["y_nama"] = round(det_y_nm, 1)
                merged["signer"]["y_jabatan"] = round(det_y_jb, 1)
                merged["signer"]["y_unit"] = round(det_y_un, 1)
                if float(merged["kota_tgl"].get("y", 0)) < 515.0:
                    merged["kota_tgl"] = {"x": 708.0, "y": round(det_y_jb, 1), "size": 11.0, "align": "right"}
        except Exception:
            pass

        merged["cover_nomor_box"] = False
        merged["cover_signer_box"] = False
        model_ver = resp_data.get("modelVersion") or GEMINI_FLASH_LITE_MODEL
        with _GEMINI_CACHE_LOCK:
            if len(_GEMINI_LAYOUT_CACHE) > 64:
                _GEMINI_LAYOUT_CACHE.clear()
            _GEMINI_LAYOUT_CACHE[cache_h] = copy.deepcopy(merged)
        return merged, True, f"Tata letak dianalisis dengan {model_ver} + Verifikasi Piksel."
    except Exception as exc:
        return smart_base, False, f"Fallback ke deteksi visual lokal ({str(exc)})."


def _learn_layout_from_sample_image(
    sample_bytes: bytes,
    design_bytes: Optional[bytes],
    base_layout: Dict[str, Any],
) -> Dict[str, Any]:
    """
    Mempelajari posisi tata letak teks dari berkas sampel berupa gambar (PNG/JPG/WebP)
    dengan membandingkan piksel gambar sampel terhadap gambar template desain bersih.
    """
    layout = copy.deepcopy(base_layout)
    if not sample_bytes or not design_bytes:
        return layout

    try:
        from PIL import Image, ImageChops
        w_pt, h_pt = 842, 595
        img_design = Image.open(io.BytesIO(design_bytes)).convert("L").resize((w_pt, h_pt))
        img_sample = Image.open(io.BytesIO(sample_bytes)).convert("L").resize((w_pt, h_pt))
        diff = ImageChops.difference(img_sample, img_design)

        # Verifikasi bahwa kedua gambar memiliki bingkai dasar yang sejenis
        top_strip = diff.crop((60, 10, 780, 45))
        top_hist = top_strip.histogram()
        mean_diff = sum(i * c for i, c in enumerate(top_hist)) / max(sum(top_hist), 1)
        if mean_diff > 35.0:
            # Sampel foto eksternal tidak sejajar piksel-per-piksel, gunakan adaptasi pintar desain
            return layout

        px = diff.load()
        thresh = 42

        def find_bands(x_start: int, x_end: int, y_start: int, y_end: int, min_pixels: int = 6) -> List[Dict[str, float]]:
            bands: List[Dict[str, float]] = []
            in_b = False
            by0 = 0
            bx0, bx1 = x_end, x_start
            for y in range(y_start, y_end):
                xs = [x for x in range(x_start, x_end) if px[x, y] > thresh]
                if len(xs) >= min_pixels:
                    if not in_b:
                        in_b = True
                        by0 = y
                        bx0, bx1 = min(xs), max(xs)
                    else:
                        bx0 = min(bx0, min(xs))
                        bx1 = max(bx1, max(xs))
                elif in_b:
                    in_b = False
                    if y - by0 >= 4:
                        bands.append({
                            "y0": float(by0),
                            "y1": float(y - 1),
                            "h": float(y - by0),
                            "x0": float(bx0),
                            "x1": float(bx1),
                            "cx": float(bx0 + bx1) / 2.0,
                        })
            if in_b and y_end - by0 >= 4:
                bands.append({
                    "y0": float(by0),
                    "y1": float(y_end - 1),
                    "h": float(y_end - by0),
                    "x0": float(bx0),
                    "x1": float(bx1),
                    "cx": float(bx0 + bx1) / 2.0,
                })
            return bands

        # 1. Nomor sertifikat di area atas (y = 55..172)
        top_bands = find_bands(45, 795, 55, 172, min_pixels=5)
        if top_bands:
            nb = top_bands[0]
            if abs(nb["cx"] - 420.96) <= 55.0:
                layout["nomor"] = {"x": 420.96, "y": round(nb["y1"], 1), "size": 11.5, "align": "center"}
            elif nb["cx"] < 420.96:
                layout["nomor"] = {"x": round(nb["x0"], 1), "y": round(nb["y1"], 1), "size": 12.0, "align": "left"}
            else:
                layout["nomor"] = {"x": round(nb["x1"], 1), "y": round(nb["y1"], 1), "size": 12.0, "align": "right"}

        # 2. Area isi tengah (y = 198..425)
        body_bands = find_bands(90, 750, 198, 425, min_pixels=8)
        if len(body_bands) >= 3:
            upper_cands = [b for b in body_bands if 215 <= b["y1"] <= 305]
            if upper_cands:
                nama_b = max(upper_cands, key=lambda b: b["h"])
                layout["nama"]["y"] = round(nama_b["y1"], 1)
                above_nama = [b for b in body_bands if b["y1"] < nama_b["y0"] - 4]
                if above_nama:
                    sub_b = above_nama[-1]
                    layout["subtitle"]["y"] = round(sub_b["y1"], 1)
                    layout["show_subtitle"] = True

                lower_cands = [b for b in body_bands if nama_b["y1"] + 20 <= b["y1"] <= 375]
                if lower_cands:
                    judul_b = max(lower_cands, key=lambda b: b["h"])
                    layout["judul"]["y"] = round(judul_b["y1"], 1)
                    between = [b for b in body_bands if nama_b["y1"] + 4 < b["y1"] < judul_b["y0"] - 4]
                    if between:
                        rec_b = between[-1]
                        layout["recognition"]["y"] = round(rec_b["y1"], 1)
                        for mb in between[:-1]:
                            layout["nid"]["y"] = round(mb["y1"], 1)
                            layout["instansi"]["y"] = round(mb["y1"] + 12.0, 1)
                    after_judul = [b for b in body_bands if b["y0"] > judul_b["y1"] + 4]
                    if len(after_judul) >= 1:
                        layout["penyelenggara_div"]["y"] = round(after_judul[0]["y1"], 1)
                    if len(after_judul) >= 2:
                        layout["penyelenggara_corp"]["y"] = round(after_judul[1]["y1"], 1)
                    if len(after_judul) >= 3:
                        layout["pelaksanaan"]["y"] = round(after_judul[2]["y1"], 1)

        # 3. Area kanan bawah (Kota & Tanggal, x = 490..795, y = 425..575)
        kota_bands = find_bands(490, 795, 425, 575, min_pixels=5)
        if kota_bands:
            kb = kota_bands[-1]
            layout["kota_tgl"] = {"x": round(kb["x1"], 1), "y": round(kb["y1"], 1), "size": 11.0, "align": "right"}

        # 4. Area tengah bawah (Penandatangan, x = 270..570, y = 430..570)
        signer_bands = [b for b in find_bands(270, 570, 430, 570, min_pixels=6) if b["h"] >= 5]
        if len(signer_bands) >= 2:
            layout["show_signer"] = True
            layout["signer"]["y_nama"] = round(signer_bands[0]["y1"], 1)
            layout["signer"]["y_jabatan"] = round(signer_bands[1]["y1"], 1)
            if len(signer_bands) >= 3:
                layout["signer"]["y_unit"] = round(signer_bands[2]["y1"], 1)
            else:
                layout["signer"]["y_unit"] = round(signer_bands[1]["y1"] + 13.0, 1)

        return layout
    except Exception:
        return layout


def parse_certificate_layout(
    sample_bytes: bytes,
    filename: str = "",
    design_bytes: Optional[bytes] = None,
) -> Dict[str, Any]:
    """
    Menganalisis berkas sampel sertifikat berteks (PDF atau gambar) serta gambar desain latar
    untuk mengekstrak koordinat tata letak teks presisi (nomor, subtitle, nama, NID, instansi,
    recognition, judul pelatihan, penyelenggara, pelaksanaan, kota/tanggal, dan penandatangan).
    Blok kompetensi ('competencies acquired') secara eksplisit diabaikan sesuai spesifikasi.
    """
    layout = adapt_layout_to_design_image(DEFAULT_CERTIFICATE_LAYOUT, design_bytes)
    if not sample_bytes:
        return layout

    is_pdf = (filename or "").lower().endswith(".pdf") or sample_bytes.startswith(b"%PDF-")
    if not is_pdf:
        return _learn_layout_from_sample_image(sample_bytes, design_bytes, layout)

    try:
        doc = pymupdf.open(stream=sample_bytes, filetype="pdf")
        if len(doc) == 0:
            doc.close()
            return layout
        page = doc[0]
        pw = float(page.rect.width or 841.92)
        ph = float(page.rect.height or 595.32)
        sx = 841.92 / pw
        sy = 595.32 / ph
        d = page.get_text("dict")

        spans = []
        for b in d.get("blocks", []):
            if "lines" in b:
                for line in b["lines"]:
                    for s in line.get("spans", []):
                        txt = (s.get("text") or "").strip()
                        if txt:
                            # Abaikan secara tegas blok kompetensi ("competencies acquired")
                            if "competenc" in txt.lower():
                                continue
                            bbox = s.get("bbox") or (s["origin"][0], s["origin"][1] - s["size"], s["origin"][0] + len(txt) * s["size"] * 0.5, s["origin"][1])
                            x0 = round(float(bbox[0]) * sx, 1)
                            x1 = round(float(bbox[2]) * sx, 1)
                            spans.append({
                                "text": txt,
                                "x": round(float(s["origin"][0]) * sx, 1),
                                "x0": x0,
                                "x1": x1,
                                "cx": round((x0 + x1) / 2.0, 1),
                                "y": round(float(s["origin"][1]) * sy, 1),
                                "size": round(float(s["size"]) * sy, 1),
                                "font": s.get("font", ""),
                                "flags": s.get("flags", 0),
                            })

        if not spans:
            # PDF berupa hasil scan gambar tanpa teks vektor -> guard MediaBox dulu sebelum render 150 DPI
            validate_pdf_mediabox_for_render(doc, dpi=150, page_index=0)
            pix = page.get_pixmap(dpi=150, alpha=False)
            from PIL import Image
            img_s = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
            buf_s = io.BytesIO()
            img_s.save(buf_s, format="JPEG", quality=92)
            doc.close()
            return _learn_layout_from_sample_image(buf_s.getvalue(), design_bytes, layout)

        doc.close()

        def _span_pos(sp: Dict[str, Any]) -> Tuple[str, float]:
            if abs(sp["cx"] - 420.96) <= 48.0:
                return "center", 420.96
            if sp["cx"] < 420.96:
                return "left", sp["x"]
            return "right", max(sp["x1"], sp["x"])

        found_subtitle = None
        found_name = None
        found_recognition = None
        found_kota = None

        # 1. Nomor sertifikat (mendukung posisi kiri, tengah, maupun kanan sesuai sampel)
        for s in spans:
            if (re.search(r"\d+\s*/\s*[A-Za-z0-9\-_/.]+", s["text"]) or re.match(r"^(?:no|nomor|cert)\b", s["text"].lower())) and s["y"] < 230.0:
                align_n, x_n = _span_pos(s)
                layout["nomor"] = {"x": x_n, "y": s["y"], "size": s["size"], "align": align_n}
                layout["cover_nomor_box"] = False
                layout["cover_nomor_rect"] = {"x1": 330.0, "y1": 144.0, "x2": 512.0, "y2": 159.0}
                break

        # 2. Subtitle ("This certificate is proudly presented to" / "Sertifikat ini diberikan kepada")
        sub_keywords = [
            "presented to", "proudly", "certificate is", "diberikan kepada",
            "sertifikat ini", "dianugerahkan", "diberikan sebagai", "dengan bangga", "awarded to"
        ]
        for s in spans:
            lower = s["text"].lower()
            if any(k in lower for k in sub_keywords):
                align_sub, x_sub = _span_pos(s)
                layout["subtitle"] = {
                    "x": x_sub,
                    "y": s["y"],
                    "size": s["size"],
                    "align": align_sub,
                    "text": s["text"],
                }
                found_subtitle = s
                break

        if found_subtitle:
            # Tampilkan subtitle dari PDF kecuali bila sudah tercetak pada gambar background
            already_on_bg = False
            if design_bytes:
                try:
                    from PIL import Image
                    img_g = Image.open(io.BytesIO(design_bytes)).convert("L")
                    already_on_bg = _rect_ink_ratio_pt(
                        img_g,
                        280.0,
                        found_subtitle["y"] - found_subtitle["size"],
                        560.0,
                        found_subtitle["y"] + 4.0,
                    ) > 0.035
                except Exception:
                    pass
            layout["show_subtitle"] = not already_on_bg

        # 3. Nama Peserta (span setelah subtitle dengan font size besar / bold)
        sub_y = found_subtitle["y"] if found_subtitle else 205.0
        cand_names = [
            s for s in spans
            if sub_y < s["y"] < sub_y + 90.0
            and not any(k in s["text"].lower() for k in sub_keywords)
        ]
        if cand_names:
            best_name = max(cand_names, key=lambda s: s["size"])
            align_nm, x_nm = _span_pos(best_name)
            layout["nama"] = {"x": x_nm, "y": best_name["y"], "size": best_name["size"], "align": align_nm}
            found_name = best_name

        # 4. Recognition ("In recognition of..." / "Atas partisipasi...")
        rec_keywords = [
            "recognition of", "completion of", "atas partisipasi", "dalam rangka",
            "telah menyelesaikan", "atas kelulusan", "telah mengikuti", "atas keberhasilan",
            "has successfully", "for successfully"
        ]
        for s in spans:
            lower = s["text"].lower()
            if any(k in lower for k in rec_keywords):
                align_rc, x_rc = _span_pos(s)
                layout["recognition"] = {
                    "x": x_rc,
                    "y": s["y"],
                    "size": s["size"],
                    "align": align_rc,
                    "text": s["text"],
                }
                found_recognition = s
                break

        rec_y = found_recognition["y"] if found_recognition else 300.5
        name_y = found_name["y"] if found_name else 257.5

        # 5. NID & Instansi (spans antara nama dan recognition)
        middle_spans = [s for s in spans if name_y < s["y"] < rec_y]
        found_nid_span = False
        found_inst_span = False
        for s in middle_spans:
            align_m, x_m = _span_pos(s)
            if re.search(r"^\d{4,}[A-Z0-9]*$", s["text"]) or "nid" in s["text"].lower() or "nip" in s["text"].lower():
                layout["nid"] = {"x": x_m, "y": s["y"], "size": s["size"], "align": align_m}
                found_nid_span = True
            else:
                layout["instansi"] = {"x": x_m, "y": s["y"], "size": s["size"], "align": align_m}
                found_inst_span = True

        if found_nid_span and not found_inst_span:
            # Sampel PDF hanya memiliki 1 baris (NID) di antara Nama dan Recognition;
            # beri ruang vertikal proporsional agar saat Instansi juga diisi tidak saling berhimpitan.
            adjusted_nid_y = round(min(layout["nid"]["y"], rec_y - 26.0), 1)
            layout["nid"]["y"] = adjusted_nid_y
            layout["instansi"] = {
                "x": layout["nid"].get("x", 420.96),
                "y": round(adjusted_nid_y + 12.5, 1),
                "size": max(round(layout["nid"]["size"] - 1.0, 1), 11.5),
                "align": layout["nid"].get("align", "center"),
            }
        elif found_inst_span and not found_nid_span:
            layout["nid"] = copy.deepcopy(layout["instansi"])

        # 6. Judul Pelatihan (span setelah recognition)
        peny_div_keywords = ["conducted by", "training development", "diselenggarakan oleh", "divisi", "tdc"]
        peny_corp_keywords = ["pt pln", "nusantara power", "pln np", "persero"]
        pelaksanaan_keywords = ["held on", "pelaksanaan", "tanggal pelaksanaan", "pada tanggal", "berlangsung"]

        cand_titles = [
            s for s in spans
            if rec_y < s["y"] < rec_y + 80.0
            and not any(k in s["text"].lower() for k in peny_div_keywords + pelaksanaan_keywords)
        ]
        if cand_titles:
            best_title = max(cand_titles, key=lambda s: s["size"])
            align_jt, x_jt = _span_pos(best_title)
            layout["judul"] = {"x": x_jt, "y": best_title["y"], "size": best_title["size"], "align": align_jt}

        # 7. Penyelenggara & Tanggal Pelaksanaan
        for s in spans:
            if s["y"] <= rec_y or s["y"] >= 445.0:
                continue
            lower = s["text"].lower()
            align_p, x_p = _span_pos(s)
            if any(k in lower for k in peny_div_keywords):
                layout["penyelenggara_div"] = {"x": x_p, "y": s["y"], "size": s["size"], "align": align_p}
            elif any(k in lower for k in peny_corp_keywords):
                layout["penyelenggara_corp"] = {"x": x_p, "y": s["y"], "size": s["size"], "align": align_p}
            elif any(k in lower for k in pelaksanaan_keywords):
                layout["pelaksanaan"] = {"x": x_p, "y": s["y"], "size": s["size"], "align": align_p}

        # 8. Kota & Tanggal Terbit (di bagian bawah, mendukung semua posisi Y tanpa pemotongan paksa)
        month_keywords = [m.lower() for m in INDONESIA_MONTHS if m] + [
            "january", "february", "march", "april", "may", "june",
            "july", "august", "september", "october", "november", "december"
        ]
        for s in spans:
            lower = s["text"].lower()
            if (
                s["y"] >= 395.0
                and not any(k in lower for k in pelaksanaan_keywords)
                and (any(m in lower for m in month_keywords) or ("," in s["text"] and any(ch.isdigit() for ch in s["text"])))
            ):
                align_kt, x_kt = _span_pos(s)
                if align_kt == "right":
                    # Gunakan batas kanan wajar (~708 pt bila span sekitar 610..708)
                    x_kt = round(max(s["x1"], min(s["x"] + 98.0, 725.0)), 1)
                layout["kota_tgl"] = {"x": x_kt, "y": s["y"], "size": s["size"], "align": align_kt}
                found_kota = s
                break

        # 9. Penandatangan (Atasan) di bagian bawah
        bottom_spans = [
            s for s in spans
            if 400.0 <= s["y"] <= 585.0 and s is not found_kota
        ]
        title_keywords = [
            "director", "direktur", "manager", "manajer", "kepala",
            "general manager", "vice president", "human capital", "ketua", "pimpinan"
        ]
        found_signer_title = None
        for s in bottom_spans:
            lower = s["text"].lower()
            if any(k in lower for k in title_keywords):
                found_signer_title = s
                break

        if found_signer_title:
            align_sg, x_sg = _span_pos(found_signer_title)
            y_title = found_signer_title["y"]
            names_above = [s for s in bottom_spans if y_title - 45.0 <= s["y"] < y_title]
            if names_above:
                best_signer_name = max(names_above, key=lambda s: s["size"])
                layout["signer"]["y_nama"] = best_signer_name["y"]
                layout["signer"]["size_nama"] = best_signer_name["size"]
            else:
                layout["signer"]["y_nama"] = round(y_title - 17.0, 1)
            layout["signer"]["y_jabatan"] = y_title
            layout["signer"]["size_jabatan"] = found_signer_title["size"]

            units_below = [s for s in bottom_spans if y_title < s["y"] <= y_title + 30.0]
            if units_below:
                best_unit = units_below[0]
                layout["signer"]["y_unit"] = best_unit["y"]
                layout["signer"]["size_unit"] = best_unit["size"]
            else:
                layout["signer"]["y_unit"] = round(y_title + 13.0, 1)
            layout["signer"]["align"] = align_sg
            layout["signer"]["x"] = x_sg
            layout["show_signer"] = True
        else:
            # Sampel PDF tidak menyertakan teks penandatangan (karena sudah tercetak pada background template)
            if len(spans) >= 4:
                layout["show_signer"] = False

        return layout
    except Exception:
        return layout


def upload_custom_template(
    db: Session,
    file_bytes: bytes,
    filename: str,
    content_type: str,
    catatan: str = "",
    nama_template: str = "",
    kategori_template: str = DEFAULT_TEMPLATE_CATEGORY,
    sample_bytes: Optional[bytes] = None,
    sample_filename: Optional[str] = None,
    current_user: Optional[Dict[str, Any]] = None,
    gemini_api_key: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Mengunggah berkas template desain sertifikat baru (PNG / JPG / JPEG / WebP).
    Memvalidasi format lanskap & integritas gambar, mengoptimasi ke 300 DPI A4 Landscape,
    mempelajari tata letak teks dari sampel (bila disertakan),
    dan mengaktifkannya sebagai template aktif di database.
    """
    if not file_bytes:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Berkas template desain tidak boleh kosong.")

    lower_fn = filename.lower()
    allowed_exts = (".png", ".jpg", ".jpeg", ".webp", ".pdf")
    is_pdf = lower_fn.endswith(".pdf") or file_bytes.startswith(b"%PDF-") or "pdf" in (content_type or "").lower()

    if not any(lower_fn.endswith(ext) for ext in allowed_exts) and not is_pdf:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Format berkas harus berupa dokumen PDF atau gambar PNG, JPG, JPEG, WebP."
        )

    from PIL import Image

    if is_pdf:
        try:
            validate_pdf_magic(file_bytes)
            doc = pymupdf.open(stream=file_bytes, filetype="pdf")
            try:
                if len(doc) == 0:
                    raise ValueError("Berkas PDF template kosong atau tidak memiliki halaman.")
                page = doc[0]
                rect = page.rect
                if rect.width < rect.height:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=f"Template PDF harus berorientasi mendatar (Landscape). Dimensi halaman yang diunggah: {rect.width:.1f}x{rect.height:.1f} pt."
                    )
                # Guard MediaBox & anggaran piksel BEFORE 300 DPI render
                validate_pdf_mediabox_for_render(doc, dpi=300, page_index=0)
                pix = page.get_pixmap(dpi=300, alpha=False)
                img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
            finally:
                doc.close()
        except HTTPException:
            raise
        except UploadTooLargeError as exc:
            raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Berkas PDF template tidak valid atau rusak: {str(exc)}"
            )
    else:
        try:
            validate_image_magic_and_decode(file_bytes, max_bytes=MAX_IMAGE_UPLOAD_BYTES)
            img = Image.open(io.BytesIO(file_bytes))
            img.load()
        except UploadTooLargeError as exc:
            raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Berkas gambar tidak valid atau rusak: {str(exc)}"
            )

    width, height = img.size
    if width < height:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Template harus berorientasi mendatar (Landscape / mendatar). Dimensi gambar yang diunggah: {width}x{height} px."
        )

    if width < 400 or height < 300:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Resolusi gambar terlalu rendah ({width}x{height} px). Disarankan minimal 2400x1697 px untuk hasil cetak tajam 300 DPI."
        )

    # Tangani transparansi jika gambar berupa PNG ber-alpha (RGBA/LA/P)
    if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
        rgba = img.convert("RGBA")
        background = Image.new("RGB", rgba.size, (255, 255, 255))
        background.paste(rgba, mask=rgba.split()[3])
        img_rgb = background
    else:
        img_rgb = img.convert("RGB")

    # Target optimal A4 Landscape (~165 DPI 1920x1358 pt, tajam dan sangat hemat <= 150 KB)
    target_w = 1920
    target_h = int(target_w * 595.32 / 841.92)  # 1358 px
    img_opt = img_rgb.resize((target_w, target_h), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    img_opt.save(buf, format="JPEG", quality=82, optimize=True)
    processed_bytes = buf.getvalue()

    # Ekstrak tata letak dari berkas sampel berteks atau analisis otomatis (Gemini Vision AI + Pixel Analysis)
    ai_used = False
    ai_message = ""
    if sample_bytes:
        base_parsed = parse_certificate_layout(
            sample_bytes,
            sample_filename or "sample.pdf",
            design_bytes=processed_bytes,
        )
        is_pdf_sample = (sample_filename or "").lower().endswith(".pdf") or sample_bytes.startswith(b"%PDF-")
        if _resolve_gemini_api_key(gemini_api_key, db=db) and not is_pdf_sample:
            layout_dict, ai_used, ai_message = analyze_layout_with_gemini_ai(
                processed_bytes,
                gemini_api_key=gemini_api_key,
                sample_bytes=sample_bytes,
                base_layout=base_parsed,
                db=db,
            )
        else:
            layout_dict = base_parsed
            ai_message = "Tata letak dipelajari dari berkas sampel sertifikat berteks."
    else:
        layout_dict, ai_used, ai_message = analyze_layout_with_gemini_ai(
            processed_bytes,
            gemini_api_key=gemini_api_key,
            db=db,
        )

    if not layout_dict:
        layout_dict = adapt_layout_to_design_image(
            copy.deepcopy(DEFAULT_CERTIFICATE_LAYOUT),
            design_bytes=processed_bytes,
        )

    # Pastikan kotak penutup tanda tangan dan nomor nonaktif secara default pada template kustom baru
    if "cover_signer_box" not in layout_dict:
        layout_dict["cover_signer_box"] = False
    if "cover_nomor_box" not in layout_dict:
        layout_dict["cover_nomor_box"] = False
    if "cover_nomor_rect" not in layout_dict:
        layout_dict["cover_nomor_rect"] = {"x1": 330.0, "y1": 144.0, "x2": 512.0, "y2": 159.0}
    if "show_subtitle" not in layout_dict:
        layout_dict["show_subtitle"] = False
    if "show_signer" not in layout_dict:
        layout_dict["show_signer"] = True

    layout_cfg_json = json.dumps(layout_dict)

    # Nonaktifkan template sebelumnya
    db.query(TemplateSertifikatEksternal).filter_by(is_active=True).update({"is_active": False})

    nama = nama_template.strip() or f"Desain Template ({filename})"
    kategori_clean = _normalize_template_category(kategori_template)
    adapter = get_storage_backend()
    is_db_bytea = (adapter.name == "database_bytea")
    tpl_key = f"templates/sertifikat_eksternal/{int(now_utc_naive().timestamp())}_{secrets.token_hex(6)}.jpg"
    stored_key = adapter.put_bytes(tpl_key, processed_bytes, content_type="image/jpeg")
    new_tpl = TemplateSertifikatEksternal(
        nama_template=nama,
        kategori_template=kategori_clean,
        file_name=filename,
        mime_type="image/jpeg",
        ukuran_bytes=len(processed_bytes),
        isi_bytes=processed_bytes if is_db_bytea else None,
        storage_backend="database" if is_db_bytea else adapter.name,
        storage_key=None if is_db_bytea else stored_key,
        lebar_px=target_w,
        tinggi_px=target_h,
        is_active=True,
        catatan=catatan.strip(),
        layout_config=layout_cfg_json,
        uploaded_by=current_user.get("id_user") if current_user else None,
    )
    db.add(new_tpl)
    db.commit()
    db.refresh(new_tpl)

    # Segarkan in-memory cache
    global _CACHED_CUSTOM_TEMPLATE_BYTES
    _CACHED_CUSTOM_TEMPLATE_BYTES = processed_bytes

    # Catat audit log
    _record_ext_audit(
        db,
        current_user,
        "UPLOAD_TEMPLATE",
        "template_sertifikat_eksternal",
        str(new_tpl.id_template),
        f"Upload template desain sertifikat baru: '{nama}' ({filename}, {len(processed_bytes)} bytes)",
    )

    info = get_active_template_info(db)
    info["ai_used"] = ai_used
    info["ai_message"] = ai_message
    info["layout_config"] = layout_dict
    return info


def reset_to_default_template(db: Session, current_user: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Mereset template desain kembali ke template standar resmi korporat bawaan sistem."""
    db.query(TemplateSertifikatEksternal).filter_by(is_active=True).update({"is_active": False})
    db.commit()
    clear_template_cache()

    _record_ext_audit(
        db,
        current_user,
        "RESET_TEMPLATE",
        "template_sertifikat_eksternal",
        "default",
        "Reset template desain sertifikat kembali ke template resmi korporat bawaan sistem",
    )

    return get_active_template_info(db)


def list_available_templates(db: Session) -> List[Dict[str, Any]]:
    """Daftar seluruh template desain sertifikat (bawaan resmi + seluruh template kustom yang terunggah)."""
    active_custom = (
        db.query(TemplateSertifikatEksternal)
        .filter_by(is_active=True)
        .order_by(TemplateSertifikatEksternal.id_template.desc())
        .first()
    )
    default_bytes = _get_default_template_image_bytes()
    is_default_active = (active_custom is None)

    items: List[Dict[str, Any]] = [
        {
            "id_template": 0,
            "nama_template": "Standar Resmi Korporat (Default)",
            "kategori_template": DEFAULT_TEMPLATE_CATEGORY,
            "file_name": "Template desain sertifikat.png",
            "mime_type": "image/jpeg",
            "ukuran_bytes": len(default_bytes),
            "ukuran_formatted": f"{len(default_bytes) / 1024:.1f} KB",
            "lebar_px": 2400,
            "tinggi_px": 1697,
            "is_default": True,
            "is_custom": False,
            "is_active": is_default_active,
            "status_label": "Aktif Digunakan" if is_default_active else "Standar Bawaan",
            "catatan": "Desain resmi PT PLN Nusantara Power Services & Danantara Indonesia",
            "has_custom_layout": False,
            "id_dokumen_ttd": None,
            "has_signature": False,
            "uploaded_by_name": "Sistem (Default)",
            "created_at": None,
            "preview_url": "/api/sertifikat-eksternal/template-desain/0/preview-image",
        }
    ]

    custom_templates = db.query(TemplateSertifikatEksternal).order_by(TemplateSertifikatEksternal.id_template.desc()).all()
    user_ids = {t.uploaded_by for t in custom_templates if t.uploaded_by}
    user_map = {}
    if user_ids:
        users = db.query(User).options(joinedload(User.pegawai)).filter(User.id_user.in_(user_ids)).all()
        for u in users:
            name = (u.pegawai.nama_lengkap if u.pegawai and u.pegawai.nama_lengkap else u.username_nid) or "Pengguna"
            user_map[u.id_user] = name

    for tpl in custom_templates:
        items.append({
            "id_template": tpl.id_template,
            "nama_template": tpl.nama_template,
            "kategori_template": _normalize_template_category(getattr(tpl, "kategori_template", None)),
            "file_name": tpl.file_name,
            "mime_type": tpl.mime_type or "image/jpeg",
            "ukuran_bytes": tpl.ukuran_bytes,
            "ukuran_formatted": f"{tpl.ukuran_bytes / 1024:.1f} KB",
            "lebar_px": tpl.lebar_px or 2400,
            "tinggi_px": tpl.tinggi_px or 1697,
            "is_default": False,
            "is_custom": True,
            "is_active": bool(tpl.is_active),
            "status_label": "Aktif Digunakan" if tpl.is_active else "Tersimpan",
            "catatan": tpl.catatan or "",
            "has_custom_layout": bool(tpl.layout_config),
            "layout_config": json.loads(tpl.layout_config) if tpl.layout_config else None,
            "id_dokumen_ttd": getattr(tpl, "id_dokumen_ttd", None),
            "has_signature": bool(getattr(tpl, "id_dokumen_ttd", None)),
            "uploaded_by_name": user_map.get(tpl.uploaded_by, "Administrator"),
            "created_at": iso_utc(tpl.created_at),
            "updated_at": iso_utc(tpl.updated_at),
            "preview_url": f"/api/sertifikat-eksternal/template-desain/{tpl.id_template}/preview-image",
        })

    return items


def collect_template_categories(templates: List[Dict[str, Any]]) -> List[str]:
    """Mengembalikan daftar kategori template terurut (preset + kategori kustom yang dipakai)."""
    seen = set()
    ordered: List[str] = []
    for cat in TEMPLATE_CATEGORIES_PRESET:
        norm = _normalize_template_category(cat)
        if norm.lower() not in seen:
            seen.add(norm.lower())
            ordered.append(norm)
    for tpl in templates or []:
        norm = _normalize_template_category(tpl.get("kategori_template"))
        if norm.lower() not in seen:
            seen.add(norm.lower())
            ordered.append(norm)
    return ordered


def update_template_metadata(
    db: Session,
    id_template: int,
    nama_template: Optional[str] = None,
    kategori_template: Optional[str] = None,
    catatan: Optional[str] = None,
    current_user: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Memperbarui nama, kategori katalog, dan catatan template kustom tanpa unggah ulang."""
    if id_template <= 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Template standar bawaan sistem tidak dapat diubah metadatanya.",
        )

    tpl = db.query(TemplateSertifikatEksternal).filter_by(id_template=id_template).first()
    if not tpl:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Template desain tidak ditemukan.")

    if nama_template is not None:
        cleaned_name = nama_template.strip()
        if not cleaned_name:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Nama template tidak boleh kosong.")
        tpl.nama_template = cleaned_name[:200]
    if kategori_template is not None:
        tpl.kategori_template = _normalize_template_category(kategori_template)
    if catatan is not None:
        tpl.catatan = catatan.strip()

    db.commit()
    db.refresh(tpl)

    _record_ext_audit(
        db,
        current_user,
        "UPDATE_TEMPLATE_META",
        "template_sertifikat_eksternal",
        str(tpl.id_template),
        f"Memperbarui metadata template '{tpl.nama_template}' (kategori: {tpl.kategori_template})",
    )

    return tpl.to_dict()


def set_active_template(db: Session, id_template: int, current_user: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Mengubah template yang aktif digunakan sebagai basis penerbitan sertifikat baru."""
    if id_template <= 0:
        db.query(TemplateSertifikatEksternal).filter_by(is_active=True).update({"is_active": False})
        db.commit()
        clear_template_cache()
        return get_active_template_info(db)

    tpl = db.query(TemplateSertifikatEksternal).filter_by(id_template=id_template).first()
    if not tpl:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Template desain tidak ditemukan.")

    db.query(TemplateSertifikatEksternal).filter_by(is_active=True).update({"is_active": False})
    tpl.is_active = True
    db.commit()
    clear_template_cache()

    _record_ext_audit(
        db,
        current_user,
        "ACTIVATE_TEMPLATE",
        "template_sertifikat_eksternal",
        str(id_template),
        f"Mengaktifkan template desain: '{tpl.nama_template}' (ID {id_template})",
    )

    return get_active_template_info(db)


def delete_custom_template(db: Session, id_template: int, current_user: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Menghapus salah satu template desain kustom yang tersimpan."""
    if id_template <= 0:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Template standar resmi korporat bawaan tidak dapat dihapus.")

    tpl = db.query(TemplateSertifikatEksternal).filter_by(id_template=id_template).first()
    if not tpl:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Template desain tidak ditemukan.")

    nama = tpl.nama_template
    was_active = tpl.is_active
    old_backend = getattr(tpl, "storage_backend", None)
    old_key = getattr(tpl, "storage_key", None)
    db.delete(tpl)
    db.commit()
    if old_backend and old_backend.strip().lower() not in ("", "database", "database_bytea") and old_key:
        try:
            get_storage_backend_for_name(old_backend).delete(old_key)
        except Exception:
            pass

    if was_active:
        clear_template_cache()
        # Jika template aktif yang dihapus, otomatis aktifkan template tersimpan terbaru berikutnya jika ada
        remaining = db.query(TemplateSertifikatEksternal).order_by(TemplateSertifikatEksternal.id_template.desc()).first()
        if remaining:
            remaining.is_active = True
            db.commit()

    _record_ext_audit(
        db,
        current_user,
        "DELETE_TEMPLATE",
        "template_sertifikat_eksternal",
        str(id_template),
        f"Menghapus template desain: '{nama}' (ID {id_template})",
    )

    return {"message": f"Template '{nama}' berhasil dihapus."}


def _resolve_template_id(db: Optional[Session], id_tpl: Any) -> int:
    """Menentukan id_template aktual (0 = standar korporat, >0 = template kustom).
    Bila id_tpl adalah None, kosong, atau merujuk pada template kustom yang sudah dihapus,
    otomatis mengambil id_template dari template aktif saat ini (atau 0)."""
    if id_tpl is not None and str(id_tpl).strip() not in ("", "null", "None"):
        try:
            val = int(id_tpl)
            if val == 0:
                return 0
            if val > 0:
                if db is not None:
                    exists = (
                        db.query(TemplateSertifikatEksternal.id_template)
                        .filter_by(id_template=val)
                        .first()
                    )
                    if exists:
                        return val
                else:
                    return val
        except (ValueError, TypeError):
            pass

    if db is not None:
        active_tpl = (
            db.query(TemplateSertifikatEksternal)
            .filter_by(is_active=True)
            .order_by(TemplateSertifikatEksternal.id_template.desc())
            .first()
        )
        if active_tpl:
            return active_tpl.id_template
    return 0


def get_template_layout(db: Session, id_template: int) -> Dict[str, Any]:
    """Mengambil konfigurasi tata letak teks untuk template tertentu (0 = bawaan resmi)."""
    if id_template <= 0:
        return adapt_layout_to_design_image(
            copy.deepcopy(DEFAULT_CERTIFICATE_LAYOUT),
            design_bytes=_get_default_template_image_bytes(),
        )

    tpl = db.query(TemplateSertifikatEksternal).filter_by(id_template=id_template).first()
    if not tpl:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Template tidak ditemukan.")

    tpl_bytes = _load_template_bytes(tpl) or _get_default_template_image_bytes()
    base_layout = adapt_layout_to_design_image(
        copy.deepcopy(DEFAULT_CERTIFICATE_LAYOUT),
        design_bytes=tpl_bytes,
    )
    if tpl.layout_config:
        try:
            stored = json.loads(tpl.layout_config)
            _merge_layout_dicts(base_layout, stored)
            return base_layout
        except Exception:
            pass

    return base_layout


def _refresh_certificates_for_template(db: Session, id_template: int) -> None:
    """Meregenerasi dokumen PDF untuk sertifikat yang menggunakan template ini agar selalu sinkron."""
    certs = (
        db.query(SertifikatEksternal)
        .filter(
            SertifikatEksternal.id_template == id_template,
            SertifikatEksternal.deleted_at.is_(None),
            or_(
                SertifikatEksternal.source_origin.is_(None),
                SertifikatEksternal.source_origin == "STUDIO_EKSTERNAL",
            ),
        )
        .all()
    )
    for cert in certs:
        try:
            if not cert.qr_token:
                cert.qr_token = generate_qr_token()
            pdf_data = {
                "nomor_sertifikat": cert.nomor_sertifikat,
                "nama_peserta": cert.nama_peserta,
                "nid": cert.nid,
                "instansi": cert.instansi,
                "judul_pelatihan": cert.judul_pelatihan,
                "tgl_pelaksanaan": cert.tgl_pelaksanaan,
                "tgl_terbit": cert.tgl_terbit,
                "kota_terbit": cert.kota_terbit,
                "nama_penandatangan": cert.nama_penandatangan,
                "jabatan_penandatangan": cert.jabatan_penandatangan,
                "unit_penandatangan": cert.unit_penandatangan,
                "id_template": cert.id_template,
                "id_dokumen_ttd": getattr(cert, "id_dokumen_ttd", None),
                "qr_token": cert.qr_token,
            }
            raw_pdf = generate_certificate_pdf(pdf_data, db=db)
            if cert.id_dokumen:
                update_dokumen_bytes(db, cert.id_dokumen, raw_pdf)
        except Exception:
            pass
    db.commit()


def _validate_signature_doc_id(db: Session, raw_id: Any) -> Optional[int]:
    """Memvalidasi id_dokumen_ttd opsional agar merujuk ke baris Dokumen kategori 'ttd_sertifikat'."""
    if raw_id is None or str(raw_id).strip() in ("", "null", "None"):
        return None
    try:
        sig_id = int(raw_id)
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="ID tanda tangan digital tidak valid.") from exc
    if sig_id <= 0:
        return None
    exists = (
        db.query(Dokumen.id_dokumen)
        .filter(Dokumen.id_dokumen == sig_id, Dokumen.kategori == "ttd_sertifikat")
        .first()
    )
    if not exists:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Berkas tanda tangan digital tidak ditemukan.")
    return sig_id


def get_template_signature_id(db: Session, id_template: int) -> Optional[int]:
    """Mengambil id_dokumen_ttd yang melekat pada template desain."""
    if not id_template or int(id_template) <= 0:
        return None
    row = (
        db.query(TemplateSertifikatEksternal.id_dokumen_ttd)
        .filter(TemplateSertifikatEksternal.id_template == int(id_template))
        .first()
    )
    return int(row[0]) if row and row[0] else None


def _encode_compact_hd_signature_png(rgba: Any) -> Tuple[bytes, int, int]:
    """Mengompres gambar TTD RGBA menjadi paletted RGBA PNG HD <= TARGET_SIGNATURE_MAX_BYTES."""
    from PIL import Image

    def _quantize_png(im_rgba: Any, colors: int, compress_level: int) -> bytes:
        q = im_rgba.quantize(colors=colors, method=Image.Quantize.FASTOCTREE, dither=Image.Dither.NONE)
        buf = io.BytesIO()
        q.save(buf, format="PNG", compress_level=compress_level)
        return buf.getvalue()

    png_bytes = _quantize_png(rgba, colors=64, compress_level=6)
    if len(png_bytes) > TARGET_SIGNATURE_MAX_BYTES:
        png_bytes = _quantize_png(rgba, colors=32, compress_level=9)
    if len(png_bytes) > TARGET_SIGNATURE_MAX_BYTES:
        shrunk = rgba.copy()
        shrunk.thumbnail((480, 220), Image.Resampling.LANCZOS)
        png_bytes = _quantize_png(shrunk, colors=32, compress_level=9)
        return png_bytes, shrunk.width, shrunk.height
    return png_bytes, rgba.width, rgba.height


def _process_and_compress_signature(raw_bytes: bytes, remove_white_bg: bool = True) -> Tuple[bytes, int, int]:
    """Validasi, pre-downscale, hapus latar putih via C-level LUT, crop, & kompres HD TTD PNG."""
    if not raw_bytes:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Berkas tanda tangan tidak boleh kosong.")
    if len(raw_bytes) > MAX_SIGNATURE_UPLOAD_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="Ukuran gambar tanda tangan melebihi batas maksimal 2 MB.",
        )

    try:
        validate_image_magic_and_decode(
            raw_bytes,
            allowed_mimes=("image/png", "image/jpeg", "image/webp"),
            max_bytes=MAX_SIGNATURE_UPLOAD_BYTES,
        )
    except UploadTooLargeError as exc:
        raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    from PIL import Image, ImageChops, ImageOps

    with Image.open(io.BytesIO(raw_bytes)) as raw_im:
        src_im = ImageOps.exif_transpose(raw_im)
        if max(src_im.size) > 1000:
            if src_im.mode in ("P", "PA", "1"):
                src_im = src_im.convert("RGBA")
            src_im.thumbnail((1000, 1000), Image.Resampling.BILINEAR)
        rgba = src_im.convert("RGBA")
        orig_rgba = rgba.copy()

    if remove_white_bg:
        r, g, b, a = rgba.split()
        min_rgb = ImageChops.darker(ImageChops.darker(r, g), b)
        new_alpha = ImageChops.darker(a, min_rgb.point(_WHITE_BG_ALPHA_LUT))
        rgba.putalpha(new_alpha)

    bbox = rgba.getbbox()
    if bbox is None:
        rgba = orig_rgba
        bbox = rgba.getbbox()
    if bbox:
        cropped = rgba.crop(bbox)
        pad = 6
        padded = Image.new("RGBA", (cropped.width + pad * 2, cropped.height + pad * 2), (0, 0, 0, 0))
        padded.paste(cropped, (pad, pad), cropped)
        rgba = padded

    if rgba.width > SIGNATURE_MAX_DIM[0] or rgba.height > SIGNATURE_MAX_DIM[1]:
        rgba.thumbnail(SIGNATURE_MAX_DIM, Image.Resampling.LANCZOS)

    return _encode_compact_hd_signature_png(rgba)


def upload_signature_image(
    db: Session,
    raw_bytes: bytes,
    filename: str = "ttd.png",
    remove_white_bg: bool = True,
    current_user: Optional[Dict[str, Any]] = None,
    request: Any = None,
) -> Dict[str, Any]:
    """Memvalidasi, membersihkan latar putih (opsional), auto-crop, resize HD, dan menyimpan TTD paletted RGBA PNG."""
    png_bytes, w, h = _process_and_compress_signature(raw_bytes, remove_white_bg=remove_white_bg)

    base_name = re.sub(r"[^A-Za-z0-9._-]+", "_", Path(filename or "ttd.png").stem).strip("._") or "ttd_digital"
    safe_png_name = f"{base_name[:120]}.png"

    adapter = get_storage_backend()
    is_db_bytea = (adapter.name == "database_bytea")
    object_key = f"dokumen/ttd_sertifikat/{int(now_utc_naive().timestamp())}_{secrets.token_hex(6)}.png"
    stored_key = adapter.put_bytes(object_key, png_bytes, content_type="image/png")

    doc_row = Dokumen(
        kategori="ttd_sertifikat",
        ref_id=0,
        id_pegawai=None,
        file_name=safe_png_name,
        mime_type="image/png",
        isi=png_bytes if is_db_bytea else None,
        storage_backend="database" if is_db_bytea else adapter.name,
        storage_key=None if is_db_bytea else stored_key,
        ukuran=len(png_bytes),
        ukuran_asli=len(raw_bytes),
        sha256=hashlib.sha256(png_bytes).hexdigest(),
        uploaded_at=now_utc_naive(),
        uploaded_by=current_user.get("id_user") if current_user else None,
    )
    db.add(doc_row)
    db.commit()
    db.refresh(doc_row)

    _record_ext_audit(
        db,
        current_user,
        "UPLOAD_SIGNATURE",
        "dokumen",
        str(doc_row.id_dokumen),
        f"Unggah tanda tangan digital '{safe_png_name}' ({w}x{h} px, {len(png_bytes)} bytes)",
        request=request,
    )

    preview_data_url = f"data:image/png;base64,{base64.b64encode(png_bytes).decode('ascii')}"
    return {
        "id_dokumen_ttd": doc_row.id_dokumen,
        "file_name": safe_png_name,
        "ukuran_bytes": len(png_bytes),
        "width": w,
        "height": h,
        "preview_url": f"/api/sertifikat-eksternal/signature/{doc_row.id_dokumen}/image",
        "preview_data_url": preview_data_url,
    }


def get_signature_image_bytes(
    db: Session,
    id_dokumen_ttd: int,
    prefer_presigned: bool = False,
) -> Tuple[Optional[bytes], Optional[str], str]:
    """Mengambil biner gambar TTD digital tervalidasi kategori 'ttd_sertifikat'."""
    row = (
        db.query(Dokumen.id_dokumen, Dokumen.mime_type)
        .filter(Dokumen.id_dokumen == int(id_dokumen_ttd), Dokumen.kategori == "ttd_sertifikat")
        .first()
    )
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tanda tangan digital tidak ditemukan.")
    doc = read_dokumen(db, int(id_dokumen_ttd), prefer_presigned=prefer_presigned)
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Berkas tanda tangan digital tidak ditemukan.")
    return doc.get("bytes"), doc.get("presigned_url"), doc.get("mime_type") or "image/png"


def attach_signature_to_template(
    db: Session,
    id_template: int,
    raw_bytes: Optional[bytes] = None,
    filename: str = "ttd.png",
    remove_white_bg: bool = True,
    id_dokumen_ttd: Optional[int] = None,
    current_user: Optional[Dict[str, Any]] = None,
    request: Any = None,
) -> Dict[str, Any]:
    """Menautkan atau mengunggah gambar TTD digital default untuk template desain kustom."""
    if id_template <= 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Template standar bawaan sistem tidak dapat diubah tanda tangannya.",
        )
    tpl = db.query(TemplateSertifikatEksternal).filter_by(id_template=id_template).first()
    if not tpl:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Template tidak ditemukan.")

    uploaded: Optional[Dict[str, Any]] = None
    if raw_bytes:
        uploaded = upload_signature_image(
            db,
            raw_bytes,
            filename=filename or "ttd.png",
            remove_white_bg=remove_white_bg,
            current_user=current_user,
            request=request,
        )
        sig_id = int(uploaded["id_dokumen_ttd"])
    elif id_dokumen_ttd is not None:
        sig_id = _validate_signature_doc_id(db, id_dokumen_ttd)
        if not sig_id:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="ID tanda tangan digital wajib valid.")
    else:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Sertakan berkas gambar TTD atau id_dokumen_ttd.")

    tpl.id_dokumen_ttd = sig_id
    db.commit()
    db.refresh(tpl)
    _refresh_certificates_for_template(db, id_template)

    _record_ext_audit(
        db,
        current_user,
        "ATTACH_TEMPLATE_SIGNATURE",
        "template_sertifikat_eksternal",
        str(id_template),
        f"Menautkan TTD digital (dokumen #{sig_id}) ke template '{tpl.nama_template}'",
        request=request,
    )

    out = tpl.to_dict()
    out["signature_preview_url"] = f"/api/sertifikat-eksternal/signature/{sig_id}/image"
    if uploaded is not None:
        out["id_dokumen_ttd"] = sig_id
        out["width"] = uploaded["width"]
        out["height"] = uploaded["height"]
        out["ukuran_bytes"] = uploaded["ukuran_bytes"]
        out["preview_data_url"] = uploaded["preview_data_url"]
    return out


def detach_signature_from_template(
    db: Session,
    id_template: int,
    current_user: Optional[Dict[str, Any]] = None,
    request: Any = None,
) -> Dict[str, Any]:
    """Melepaskan tanda tangan digital default dari template desain kustom."""
    if id_template <= 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Template standar bawaan sistem tidak dapat diubah tanda tangannya.",
        )
    tpl = db.query(TemplateSertifikatEksternal).filter_by(id_template=id_template).first()
    if not tpl:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Template tidak ditemukan.")

    old_sig = tpl.id_dokumen_ttd
    tpl.id_dokumen_ttd = None
    db.commit()
    db.refresh(tpl)
    _refresh_certificates_for_template(db, id_template)

    _record_ext_audit(
        db,
        current_user,
        "REMOVE_TEMPLATE_SIGNATURE",
        "template_sertifikat_eksternal",
        str(id_template),
        f"Menghapus tautan TTD digital (sebelumnya #{old_sig}) dari template '{tpl.nama_template}'",
        request=request,
    )
    return tpl.to_dict()


def update_template_layout(
    db: Session,
    id_template: int,
    layout_data: Dict[str, Any],
    current_user: Optional[Dict[str, Any]] = None,
    request: Any = None,
) -> Dict[str, Any]:
    """Menyimpan konfigurasi tata letak kustom untuk template tertentu."""
    if id_template <= 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Template standar bawaan sistem tidak dapat diubah tata letak dasarnya."
        )

    tpl = db.query(TemplateSertifikatEksternal).filter_by(id_template=id_template).first()
    if not tpl:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Template tidak ditemukan.")

    base_layout = get_template_layout(db, id_template)
    clean_layout = _sanitize_layout_config(layout_data)
    _merge_layout_dicts(base_layout, clean_layout)

    tpl.layout_config = json.dumps(base_layout)
    db.commit()

    _refresh_certificates_for_template(db, id_template)

    _record_ext_audit(
        db,
        current_user,
        "UPDATE_TEMPLATE_LAYOUT",
        "template_sertifikat_eksternal",
        str(id_template),
        f"Memperbarui tata letak teks untuk template: '{tpl.nama_template}' (ID {id_template})",
        request=request,
    )

    return {
        "id_template": tpl.id_template,
        "nama_template": tpl.nama_template,
        "layout_config": base_layout,
    }


def recalculate_template_layout(
    db: Session,
    id_template: int,
    sample_bytes: Optional[bytes] = None,
    sample_filename: Optional[str] = None,
    current_user: Optional[Dict[str, Any]] = None,
    gemini_api_key: Optional[str] = None,
) -> Dict[str, Any]:
    """Mendeteksi ulang tata letak teks secara otomatis berdasarkan gambar desain template (Gemini Vision AI + Pixel Analysis) dan opsional berkas sampel."""
    if id_template <= 0:
        return {
            "id_template": 0,
            "nama_template": "Standar Resmi Korporat (Default)",
            "layout_config": get_template_layout(db, 0),
            "ai_used": False,
            "ai_message": "Template bawaan menggunakan tata letak standar korporat.",
        }

    tpl = db.query(TemplateSertifikatEksternal).filter_by(id_template=id_template).first()
    if not tpl:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Template tidak ditemukan.")

    tpl_bytes = _load_template_bytes(tpl) or _get_default_template_image_bytes()
    ai_used = False
    ai_message = ""
    if sample_bytes:
        base_parsed = parse_certificate_layout(
            sample_bytes,
            sample_filename or "sample.pdf",
            design_bytes=tpl_bytes,
        )
        is_pdf_sample = (sample_filename or "").lower().endswith(".pdf") or sample_bytes.startswith(b"%PDF-")
        if _resolve_gemini_api_key(gemini_api_key, db=db) and not is_pdf_sample:
            new_layout, ai_used, ai_message = analyze_layout_with_gemini_ai(
                tpl_bytes,
                gemini_api_key=gemini_api_key,
                sample_bytes=sample_bytes,
                base_layout=base_parsed,
                db=db,
            )
        else:
            new_layout = base_parsed
            ai_message = "Tata letak dipelajari dari berkas sampel sertifikat berteks."
    else:
        new_layout, ai_used, ai_message = analyze_layout_with_gemini_ai(
            tpl_bytes,
            gemini_api_key=gemini_api_key,
            db=db,
        )

    tpl.layout_config = json.dumps(new_layout)
    db.commit()

    _refresh_certificates_for_template(db, id_template)

    _record_ext_audit(
        db,
        current_user,
        "AUTO_DETECT_TEMPLATE_LAYOUT",
        "template_sertifikat_eksternal",
        str(id_template),
        f"Deteksi otomatis tata letak teks ({'Gemini AI' if ai_used else 'Visual Pixel'}) untuk template: '{tpl.nama_template}' (ID {id_template})",
    )

    return {
        "id_template": tpl.id_template,
        "nama_template": tpl.nama_template,
        "layout_config": new_layout,
        "ai_used": ai_used,
        "ai_message": ai_message,
    }


def generate_preview_for_template(
    db: Session,
    id_template: int,
    layout_override: Optional[Dict[str, Any]] = None,
    id_dokumen_ttd: Optional[int] = None,
) -> bytes:
    """Menghasilkan file PDF Sertifikat sampel untuk uji pratinjau tata letak template."""
    sample_data = {
        "nomor_sertifikat": "273/TDC/PLN-NPS/V/2026",
        "nama_peserta": "AGUSLIM PUTRA",
        "nid": "8816073TN",
        "instansi": "PT PLN NUSANTARA POWER SERVICES",
        "judul_pelatihan": "ULTRA-SUPERCRITICAL (USC) BOILER SIMULATOR TRAINING",
        "divisi_penyelenggara": "Training Development Centre",
        "penyelenggara": "PT PLN Nusantara Power Services",
        "tgl_pelaksanaan": "4–7 Mei 2026",
        "tgl_terbit": date(2026, 5, 7),
        "kota_terbit": __import__("config.settings", fromlist=["settings"]).settings.corp_city,
        "nama_penandatangan": __import__("config.settings", fromlist=["settings"]).settings.corp_signer_name,
        "jabatan_penandatangan": __import__("config.settings", fromlist=["settings"]).settings.corp_signer_title,
        "unit_penandatangan": "PT PLN Nusantara Power Services",
        "id_template": id_template,
        "id_dokumen_ttd": id_dokumen_ttd,
        "layout_override": layout_override,
    }
    return generate_certificate_pdf(sample_data, db=db)


ROMAN_MONTHS = ["", "I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", "XI", "XII"]
INDONESIA_MONTHS = [
    "", "Januari", "Februari", "Maret", "April", "Mei", "Juni",
    "Juli", "Agustus", "September", "Oktober", "November", "Desember"
]


def _format_date_indonesia(d: date) -> str:
    if not d:
        return ""
    m = INDONESIA_MONTHS[d.month] if 1 <= d.month <= 12 else str(d.month)
    return f"{d.day} {m} {d.year}"


def auto_generate_nomor_sertifikat(db: Session, tgl: Optional[date] = None) -> str:
    """Format: {counter}/TDC/PLN-NPS/{ROMAN_MONTH}/{YEAR}"""
    tgl = tgl or today_wib()
    year = tgl.year
    month_roman = ROMAN_MONTHS[tgl.month] if 1 <= tgl.month <= 12 else "I"
    count = db.query(func.count(SertifikatEksternal.id_sertifikat_eksternal)).scalar() or 0
    next_num = count + 1

    # Pastikan nomor unik
    while True:
        candidate = f"{next_num}/TDC/PLN-NPS/{month_roman}/{year}"
        exists = db.query(SertifikatEksternal.id_sertifikat_eksternal).filter_by(nomor_sertifikat=candidate).first()
        if not exists:
            return candidate
        next_num += 1


def generate_qr_token() -> str:
    """Menghasilkan token acak kriptografis 192-bit (32 karakter urlsafe) untuk verifikasi QR."""
    import secrets
    return secrets.token_urlsafe(24)


_TDC_QR_LOGO_PATH = Path(__file__).resolve().parent.parent / "frontend_tdc_public" / "assets" / "images" / "tdc_logo.png"
_CACHED_TDC_QR_LOGO: Optional[Any] = None
_CACHED_TDC_QR_LOGO_MTIME: Optional[float] = None


def _load_tdc_qr_logo_rgba() -> Optional[Any]:
    """Memuat & memangkas margin transparan logo TDC PLN untuk overlay tengah QR Code."""
    global _CACHED_TDC_QR_LOGO, _CACHED_TDC_QR_LOGO_MTIME
    try:
        if not _TDC_QR_LOGO_PATH.is_file():
            return None
        mtime = _TDC_QR_LOGO_PATH.stat().st_mtime
        if _CACHED_TDC_QR_LOGO is not None and _CACHED_TDC_QR_LOGO_MTIME == mtime:
            return _CACHED_TDC_QR_LOGO
        from PIL import Image
        with Image.open(_TDC_QR_LOGO_PATH) as raw_im:
            rgba = raw_im.convert("RGBA")
            bbox = rgba.getbbox()
            if bbox:
                rgba = rgba.crop(bbox)
            rgba.load()
        _CACHED_TDC_QR_LOGO = rgba
        _CACHED_TDC_QR_LOGO_MTIME = mtime
        return rgba
    except Exception:
        return None


def generate_qr_code_image_bytes(url: str, with_logo: bool = True) -> bytes:
    """Menghasilkan biner gambar PNG QR Code kontras tinggi (ERROR_CORRECT_H) dengan opsi logo TDC PLN di tengah."""
    import qrcode
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_H,
        box_size=10,
        border=2,
    )
    qr.add_data(url)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white").convert("RGB")

    if with_logo:
        logo_rgba = _load_tdc_qr_logo_rgba()
        if logo_rgba is not None:
            try:
                from PIL import Image, ImageDraw
                qr_w, qr_h = img.size
                # Backing putih ~21-22% lebar QR agar 100% aman dalam toleransi 30% ERROR_CORRECT_H
                max_box_w = max(24, int(round(qr_w * 0.22)))
                max_box_h = max(24, int(round(qr_h * 0.22)))
                pad = max(4, int(round(max_box_w * 0.11)))
                inner_max_w = max(12, max_box_w - 2 * pad)
                inner_max_h = max(12, max_box_h - 2 * pad)

                lw, lh = logo_rgba.size
                scale = min(inner_max_w / max(1, lw), inner_max_h / max(1, lh))
                target_w = max(12, int(round(lw * scale)))
                target_h = max(12, int(round(lh * scale)))
                logo_resized = logo_rgba.resize((target_w, target_h), Image.Resampling.LANCZOS)

                bg_w = target_w + 2 * pad
                bg_h = target_h + 2 * pad
                bg_x0 = (qr_w - bg_w) // 2
                bg_y0 = (qr_h - bg_h) // 2
                bg_x1 = bg_x0 + bg_w
                bg_y1 = bg_y0 + bg_h

                draw = ImageDraw.Draw(img)
                radius = max(4, int(round(min(bg_w, bg_h) * 0.14)))
                draw.rounded_rectangle(
                    [bg_x0, bg_y0, bg_x1, bg_y1],
                    radius=radius,
                    fill=(255, 255, 255),
                    outline=(226, 232, 240),
                    width=1,
                )

                paste_x = bg_x0 + pad
                paste_y = bg_y0 + pad
                img.paste(logo_resized, (paste_x, paste_y), logo_resized)
            except Exception:
                # Fallback aman ke QR polos jika terjadi kendala rendering Pillow
                pass

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def get_verification_url(token: str, base_url: Optional[str] = None) -> str:
    """Menghasilkan URL publik verifikasi sertifikat, memprioritaskan kanonik PUBLIC_BASE_URL / APP_BASE_URL (F-47)."""
    from config.settings import is_strict_env, settings

    env_url = (os.getenv("PUBLIC_BASE_URL") or os.getenv("APP_BASE_URL") or "").strip().rstrip("/")
    if env_url and env_url.startswith(("http://", "https://")):
        resolved = env_url
    elif is_strict_env():
        resolved = settings.public_base_url or (base_url or "").strip().rstrip("/")
    else:
        req_url = (base_url or "").strip().rstrip("/")
        resolved = req_url if req_url.startswith(("http://", "https://")) else (settings.public_base_url or "http://127.0.0.1:8000")
    return f"{resolved}/verify/cert/{token}"


def generate_certificate_pdf(data: Dict[str, Any], db: Optional[Session] = None) -> bytes:
    """
    Menghasilkan file PDF Sertifikat A4 Landscape (841.92 x 595.32 pt)
    berdasarkan background template desain spesifik (id_template) atau aktif saat ini
    dan koordinat tata letak presisi yang terikat pada template tersebut.
    Blok kompetensi ('competencies acquired') secara eksplisit ditiadakan.
    """
    doc = pymupdf.open()
    page = doc.new_page(width=841.92, height=595.32)

    # 1. Tentukan id_template yang digunakan dan muat Background Image
    resolved_id_tpl = _resolve_template_id(db, data.get("id_template"))
    bg_bytes = _get_template_image_bytes(db=db, id_template=resolved_id_tpl)
    if len(bg_bytes) > 165 * 1024:
        bg_bytes = _compress_template_background_image(bg_bytes, max_width=1920, quality=80)

    # 2. Muat konfigurasi tata letak dinamis yang spesifik milik template tersebut
    cfg = copy.deepcopy(DEFAULT_CERTIFICATE_LAYOUT)
    if db is not None:
        try:
            cfg = get_template_layout(db, resolved_id_tpl)
        except Exception:
            cfg = adapt_layout_to_design_image(copy.deepcopy(DEFAULT_CERTIFICATE_LAYOUT), design_bytes=bg_bytes)
    else:
        cfg = adapt_layout_to_design_image(copy.deepcopy(DEFAULT_CERTIFICATE_LAYOUT), design_bytes=bg_bytes)

    override = data.get("layout_override")
    if override and isinstance(override, dict):
        _merge_layout_dicts(cfg, _sanitize_layout_config(override))

    is_v2 = int(cfg.get("layout_version") or 1) >= 2

    nama_signer = str(data.get("nama_penandatangan") or "WILLY SISKA").strip().upper()
    jabatan_signer = str(data.get("jabatan_penandatangan") or "Director Human Capital").strip()
    unit_signer = str(data.get("unit_penandatangan") or "PT PLN Nusantara Power Services").strip()
    cfg_signer_early = cfg.get("signer", {}) if isinstance(cfg.get("signer"), dict) else {}
    show_signer = bool(cfg.get("show_signer", True)) and (cfg_signer_early.get("visible") is not False)

    det_signer_cx = 418.0
    det_signer_y_nama = 534.5
    det_signer_y_jab = 554.0
    if not show_signer and not cfg.get("cover_signer_box"):
        need_erase_name = (nama_signer != "WILLY SISKA")
        need_erase_jab = (jabatan_signer.lower() != "director human capital")
        bg_bytes, det_signer_cx, det_signer_y_nama, det_signer_y_jab, _ = _detect_and_erase_prebuilt_signer(
            bg_bytes,
            erase_name=need_erase_name,
            erase_jabatan=need_erase_jab,
        )

    page.insert_image(pymupdf.Rect(0, 0, 841.92, 595.32), stream=bg_bytes)

    # Ambil koordinat & parameter teks
    cfg_nomor = cfg.get("nomor", {})
    pos_nomor_y = float(cfg_nomor.get("y", 154.0))
    pos_nomor_size = float(cfg_nomor.get("size", 11.5))

    cfg_sub = cfg.get("subtitle", {})
    pos_sub_y = float(cfg_sub.get("y", 214.0))
    pos_sub_size = float(cfg_sub.get("size", 14.0))
    sub_text = str(cfg_sub.get("text") or "This certificate is proudly presented to").strip()
    show_subtitle = bool(cfg.get("show_subtitle", False))

    cfg_nama = cfg.get("nama", {})
    pos_nama_y = float(cfg_nama.get("y", 244.0))
    pos_nama_size = float(cfg_nama.get("size", 26.0))

    cfg_nid = cfg.get("nid", {})
    pos_nid_y = float(cfg_nid.get("y", 266.0))
    pos_nid_size = float(cfg_nid.get("size", 12.5))

    cfg_instansi = cfg.get("instansi", {})
    pos_instansi_y = float(cfg_instansi.get("y", 284.0))
    pos_instansi_size = float(cfg_instansi.get("size", 12.5))

    cfg_rec = cfg.get("recognition", {})
    pos_rec_y = float(cfg_rec.get("y", 304.0))
    pos_rec_size = float(cfg_rec.get("size", 12.5))
    rec_text = str(cfg_rec.get("text") or "In recognition of the successful completion of the:").strip()

    cfg_judul = cfg.get("judul", {})
    pos_judul_y = float(cfg_judul.get("y", 332.0))
    pos_judul_size = float(cfg_judul.get("size", 20.0))

    cfg_peny_div = cfg.get("penyelenggara_div", {})
    pos_penyelenggara_div_y = float(cfg_peny_div.get("y", 362.0))
    pos_penyelenggara_div_size = float(cfg_peny_div.get("size", 12.5))

    cfg_peny_corp = cfg.get("penyelenggara_corp", {})
    pos_penyelenggara_corp_y = float(cfg_peny_corp.get("y", 379.0))
    pos_penyelenggara_corp_size = float(cfg_peny_corp.get("size", 12.5))

    cfg_pelaksanaan = cfg.get("pelaksanaan", {})
    pos_pelaksanaan_y = float(cfg_pelaksanaan.get("y", 396.0))
    pos_pelaksanaan_size = float(cfg_pelaksanaan.get("size", 12.5))

    cfg_kota = cfg.get("kota_tgl", {})
    pos_kota_y = float(cfg_kota.get("y", 442.0))
    pos_kota_size = float(cfg_kota.get("size", 11.0))

    cfg_signer = cfg.get("signer", {})
    pos_signer_nama_y = float(cfg_signer.get("y_nama", 476.0))
    pos_signer_jabatan_y = float(cfg_signer.get("y_jabatan", 496.0))
    pos_signer_unit_y = float(cfg_signer.get("y_unit", 511.0))
    pos_signer_nama_size = float(cfg_signer.get("size_nama", 13.0))
    pos_signer_jabatan_size = float(cfg_signer.get("size_jabatan", 10.5))
    pos_signer_unit_size = float(cfg_signer.get("size_unit", 10.5))
    pos_signer_align = str(cfg_signer.get("align", "center") or "center").lower()
    pos_signer_x = float(cfg_signer.get("x", 420.96)) if "x" in cfg_signer else (420.96 if is_v2 else None)
    show_signer = bool(cfg.get("show_signer", True)) and (cfg_signer.get("visible") is not False)

    font_bold = pymupdf.Font(fontname="hebo")

    # Helper universal untuk menggambar teks sesuai align (left / center / right) & koordinat X per elemen
    def draw_field(
        field_cfg: Dict[str, Any],
        y: float,
        text: str,
        fontsize: float,
        fontname: str = "helv",
        color: Tuple[float, float, float] = (0.1, 0.1, 0.1),
        default_align: str = "center",
        default_x: float = 420.96,
    ):
        if not text:
            return
        if isinstance(field_cfg, dict) and field_cfg.get("visible") is False:
            return
        resolved_font = _resolve_pdf_font(fontname, field_cfg)
        resolved_color = _parse_hex_color(field_cfg.get("color") if isinstance(field_cfg, dict) else None, color)
        align = str((field_cfg.get("align") if isinstance(field_cfg, dict) else None) or default_align).lower()
        x_cfg = float(field_cfg.get("x", default_x)) if isinstance(field_cfg, dict) else float(default_x)
        font = pymupdf.Font(fontname=resolved_font)
        w = font.text_length(text, fontsize=fontsize)
        if align == "left":
            x = x_cfg
        elif align == "right":
            x = max(20.0, x_cfg - w)
        else:
            center_x = x_cfg if is_v2 else (x_cfg if abs(x_cfg - 420.96) > 45.0 else 420.96)
            x = center_x - (w / 2.0)
        page.insert_text((x, y), text, fontsize=fontsize, fontname=resolved_font, color=resolved_color)

    # 3. Nomor Sertifikat
    if cfg.get("cover_nomor_box", False):
        cnr = cfg.get("cover_nomor_rect", {})
        rect_nom = pymupdf.Rect(
            float(cnr.get("x1", 330.0)),
            float(cnr.get("y1", 144.0)),
            float(cnr.get("x2", 512.0)),
            float(cnr.get("y2", 159.0)),
        )
        page.draw_rect(rect_nom, color=(1, 1, 1), fill=(1, 1, 1))

    nomor = str(data.get("nomor_sertifikat") or "").strip()
    if nomor:
        draw_field(cfg_nomor, pos_nomor_y, nomor, pos_nomor_size, "hebo", (0.05, 0.05, 0.05), default_align="center", default_x=420.96)

    # 4. Subtitle / Pengantar
    if show_subtitle and cfg_sub.get("visible") is not False:
        draw_field(cfg_sub, pos_sub_y, sub_text, pos_sub_size, "helv", (0.05, 0.05, 0.05))

    # 5. Nama Peserta (Navy PLN NPS)
    nama = str(data.get("nama_peserta") or "NAMA PESERTA").strip().upper()
    nama_font = pymupdf.Font(fontname=_resolve_pdf_font("hebo", cfg_nama))
    name_size = pos_nama_size
    w_name = nama_font.text_length(nama, fontsize=name_size)
    if w_name > 520.0:
        name_size = max(pos_nama_size - 7.0, 16.0)
    elif w_name > 420.0:
        name_size = max(pos_nama_size - 4.0, 18.0)
    draw_field(cfg_nama, pos_nama_y, nama, name_size, "hebo", (0.04, 0.15, 0.32))

    # 6. NID & Instansi Peserta
    nid = str(data.get("nid") or "").strip()
    instansi = str(data.get("instansi") or "").strip()

    if is_v2:
        if nid:
            draw_field(cfg_nid, pos_nid_y, nid, pos_nid_size, "hebo", (0.15, 0.15, 0.15))
        if instansi:
            draw_field(cfg_instansi, pos_instansi_y, instansi.upper(), pos_instansi_size, "helv", (0.25, 0.25, 0.25))
    elif nid and instansi:
        nid_draw_y = min(pos_nid_y - 1.5, pos_rec_y - 26.5)
        inst_draw_y = min(max(pos_instansi_y, nid_draw_y + 12.0), pos_rec_y - 14.0)
        draw_field(cfg_nid, nid_draw_y, nid, pos_nid_size, "hebo", (0.15, 0.15, 0.15))
        draw_field(cfg_instansi, inst_draw_y, instansi.upper(), pos_instansi_size, "helv", (0.25, 0.25, 0.25))
    elif nid:
        draw_field(cfg_nid, pos_nid_y, nid, pos_nid_size, "hebo", (0.15, 0.15, 0.15))
    elif instansi:
        draw_field(cfg_instansi, pos_nid_y, instansi.upper(), pos_instansi_size, "hebo", (0.2, 0.2, 0.2))

    # 7. Recognition Statement
    draw_field(cfg_rec, pos_rec_y, rec_text, pos_rec_size, "helv", (0.05, 0.05, 0.05))

    # 8. Judul Program Pelatihan (Navy PLN)
    judul = str(data.get("judul_pelatihan") or "PELATIHAN KOMPETENSI").strip().upper()
    if cfg_judul.get("visible") is not False:
        judul_font = pymupdf.Font(fontname=_resolve_pdf_font("hebo", cfg_judul))
        w_judul = judul_font.text_length(judul, fontsize=pos_judul_size)
        if w_judul > 620.0:
            words = judul.split(" ")
            mid = len(words) // 2
            line1 = " ".join(words[:mid])
            line2 = " ".join(words[mid:])
            draw_field(cfg_judul, pos_judul_y - 8.0, line1, max(pos_judul_size * 0.82, 14.0), "hebo", (0.04, 0.15, 0.32))
            draw_field(cfg_judul, pos_judul_y + 10.0, line2, max(pos_judul_size * 0.82, 14.0), "hebo", (0.04, 0.15, 0.32))
        else:
            title_size = pos_judul_size if w_judul <= 540.0 else max(pos_judul_size - 3.0, 16.0)
            draw_field(cfg_judul, pos_judul_y, judul, title_size, "hebo", (0.04, 0.15, 0.32))

    # 9. Penyelenggara
    penyelenggara_div = str(data.get("divisi_penyelenggara") or "Training Development Centre").strip()
    penyelenggara_corp = str(data.get("penyelenggara") or "PT PLN Nusantara Power Services").strip()
    div_line = penyelenggara_div if penyelenggara_div.lower().startswith("conducted by") else f"Conducted by the {penyelenggara_div}"
    draw_field(cfg_peny_div, pos_penyelenggara_div_y, div_line, pos_penyelenggara_div_size, "helv", (0.05, 0.05, 0.05))
    draw_field(cfg_peny_corp, pos_penyelenggara_corp_y, penyelenggara_corp, pos_penyelenggara_corp_size, "helv", (0.05, 0.05, 0.05))

    # 10. Tanggal Pelaksanaan
    tgl_pelaksanaan = str(data.get("tgl_pelaksanaan") or "").strip()
    if tgl_pelaksanaan:
        pel_line = tgl_pelaksanaan if tgl_pelaksanaan.lower().startswith("held on") else f"Held on : {tgl_pelaksanaan}"
        draw_field(cfg_pelaksanaan, pos_pelaksanaan_y, pel_line, pos_pelaksanaan_size, "helv", (0.05, 0.05, 0.05))

    # 11. Kota & Tanggal Terbit
    kota = str(data.get("kota_terbit") or "Surabaya").strip()
    tgl_terbit_val = data.get("tgl_terbit")
    if isinstance(tgl_terbit_val, str):
        try:
            tgl_dt = datetime.strptime(tgl_terbit_val, "%Y-%m-%d").date()
            tgl_str = _format_date_indonesia(tgl_dt)
        except Exception:
            tgl_str = tgl_terbit_val
    elif isinstance(tgl_terbit_val, (date, datetime)):
        tgl_str = _format_date_indonesia(tgl_terbit_val)
    else:
        tgl_str = _format_date_indonesia(today_wib())

    city_date_text = f"{kota}, {tgl_str}"
    draw_field(cfg_kota, pos_kota_y, city_date_text, pos_kota_size, "hebo", (0.05, 0.05, 0.05), default_align="right", default_x=745.0)

    # 11B. Tanda Tangan Digital (Layer Ke-15 — signature_image)
    cfg_sig_img = cfg.get("signature_image", {}) if isinstance(cfg.get("signature_image"), dict) else {}
    raw_sig_id = data.get("id_dokumen_ttd")
    eff_sig_id: Optional[int] = None
    if raw_sig_id is not None and str(raw_sig_id).strip() not in ("", "null", "None"):
        try:
            cand_sig = int(raw_sig_id)
            if cand_sig > 0:
                eff_sig_id = cand_sig
        except (TypeError, ValueError):
            eff_sig_id = None
    elif db is not None and resolved_id_tpl > 0:
        eff_sig_id = get_template_signature_id(db, resolved_id_tpl)

    if eff_sig_id and db is not None and cfg_sig_img.get("visible") is not False:
        try:
            sig_doc_row = (
                db.query(Dokumen.id_dokumen)
                .filter(Dokumen.id_dokumen == int(eff_sig_id), Dokumen.kategori == "ttd_sertifikat")
                .first()
            )
            if sig_doc_row:
                sig_loaded = read_dokumen(db, int(eff_sig_id))
                sig_bytes = (sig_loaded or {}).get("bytes")
                if sig_bytes:
                    sx = float(cfg_sig_img.get("x", 365.96))
                    sy = float(cfg_sig_img.get("y", 412.0))
                    sw = float(cfg_sig_img.get("width", 110.0))
                    sh = float(cfg_sig_img.get("height", 48.0))
                    keep_prop = bool(cfg_sig_img.get("keep_aspect", True))
                    page.insert_image(
                        pymupdf.Rect(sx, sy, sx + sw, sy + sh),
                        stream=sig_bytes,
                        keep_proportion=keep_prop,
                        overlay=True,
                    )
        except Exception:
            pass

    # 12. Signer / Penandatangan
    nama_signer = str(data.get("nama_penandatangan") or "WILLY SISKA").strip().upper()
    jabatan_signer = str(data.get("jabatan_penandatangan") or "Director Human Capital").strip()
    unit_signer = str(data.get("unit_penandatangan") or "PT PLN Nusantara Power Services").strip()

    # Tutupi area penandatangan hanya bila dikonfigurasi (cover_signer_box)
    if cfg.get("cover_signer_box"):
        cr = cfg.get("cover_rect", {})
        cover_rect = pymupdf.Rect(
            float(cr.get("x1", 320.0)),
            float(cr.get("y1", 435.0)),
            float(cr.get("x2", 560.0)),
            float(cr.get("y2", 495.0)),
        )
        page.draw_rect(cover_rect, color=(1, 1, 1), fill=(1, 1, 1))

    if show_signer or (not is_v2 and cfg.get("cover_signer_box")):
        if is_v2 or pos_signer_align in ("center", "left", "right"):
            sx = pos_signer_x if pos_signer_x is not None else (420.96 if pos_signer_align == "center" else 600.0)
            signer_color = cfg_signer.get("color") if isinstance(cfg_signer.get("color"), str) else None
            nama_cfg = {"align": pos_signer_align, "x": sx}
            if signer_color:
                nama_cfg["color"] = signer_color
            if isinstance(cfg_signer.get("bold"), bool):
                nama_cfg["bold"] = cfg_signer["bold"]
            if isinstance(cfg_signer.get("italic"), bool):
                nama_cfg["italic"] = cfg_signer["italic"]
            sub_cfg = {"align": pos_signer_align, "x": sx}
            if signer_color:
                sub_cfg["color"] = signer_color

            draw_field(nama_cfg, pos_signer_nama_y, nama_signer, pos_signer_nama_size, "hebo", (0.04, 0.15, 0.32), default_align=pos_signer_align, default_x=sx)
            signer_nama_font = pymupdf.Font(fontname=_resolve_pdf_font("hebo", nama_cfg))
            w_signer = signer_nama_font.text_length(nama_signer, fontsize=pos_signer_nama_size)
            line_w = max(w_signer * 0.9, 120.0) if pos_signer_align == "center" else max(w_signer, 100.0)
            if pos_signer_align == "center":
                center_sx = sx if is_v2 else (sx if abs(sx - 420.96) > 45.0 else 420.96)
                line_x1 = center_sx - (line_w / 2.0)
                line_x2 = center_sx + (line_w / 2.0)
            elif pos_signer_align == "right":
                line_x2 = sx
                line_x1 = max(20.0, sx - line_w)
            else:
                line_x1 = sx
                line_x2 = sx + line_w
            page.draw_line(
                pymupdf.Point(line_x1, pos_signer_nama_y + 6.0),
                pymupdf.Point(line_x2, pos_signer_nama_y + 6.0),
                color=(0.85, 0.65, 0.15),
                width=1.2,
            )
            draw_field(sub_cfg, pos_signer_jabatan_y, jabatan_signer, pos_signer_jabatan_size, "helv", (0.2, 0.2, 0.2), default_align=pos_signer_align, default_x=sx)
            draw_field(sub_cfg, pos_signer_unit_y, unit_signer, pos_signer_unit_size, "helv", (0.04, 0.15, 0.32), default_align=pos_signer_align, default_x=sx)
    elif not is_v2:
        # Template sudah memiliki blok TTD bawaan (WILLY SISKA) di bagian bawah gambar:
        # Piksel teks lama sudah dihapus secara mulus baris-demi-baris dengan warna latar asli (_detect_and_erase_prebuilt_signer)
        # tanpa menggambar kotak putih (white box). Sekarang tulis nama/jabatan baru tepat di baseline garis emas template ini.
        y_nom_line = det_signer_y_nama
        y_jab_line = det_signer_y_jab
        center_x = det_signer_cx

        if nama_signer != "WILLY SISKA":
            w_nm = font_bold.text_length(nama_signer, fontsize=pos_signer_nama_size)
            page.insert_text(
                (center_x - (w_nm / 2.0), y_nom_line),
                nama_signer,
                fontsize=pos_signer_nama_size,
                fontname="hebo",
                color=(0.04, 0.15, 0.32),
            )

        if jabatan_signer.lower() != "director human capital":
            font_reg = pymupdf.Font(fontname="helv")
            w_jb = font_reg.text_length(jabatan_signer, fontsize=pos_signer_jabatan_size)
            page.insert_text(
                (center_x - (w_jb / 2.0), y_jab_line),
                jabatan_signer,
                fontsize=pos_signer_jabatan_size,
                fontname="helv",
                color=(0.2, 0.2, 0.2),
            )

    # 13. QR Code Verifikasi Keaslian Sertifikat Digital
    cfg_qr = cfg.get("qr_code", {}) if isinstance(cfg.get("qr_code"), dict) else {}
    show_qr = bool(cfg.get("show_qr", True)) and (cfg_qr.get("visible") is not False)
    if show_qr:
        pos_qr_x = float(cfg_qr.get("x", 72.0))
        pos_qr_y = float(cfg_qr.get("y", 470.0))
        pos_qr_size = float(cfg_qr.get("size", 62.0))
        show_caption = bool(cfg_qr.get("show_caption", True))
        caption_text = str(cfg_qr.get("caption") or "Scan Verifikasi").strip()

        qr_token = str(data.get("qr_token") or "").strip()
        display_token = qr_token or "PLN_NPS_SAMPLE_VERIFY"
        verify_url = get_verification_url(display_token, base_url=data.get("base_url"))
        qr_with_logo = bool(cfg.get("qr_with_logo", cfg_qr.get("with_logo", True)))

        try:
            qr_bytes = generate_qr_code_image_bytes(verify_url, with_logo=qr_with_logo)
            pad = 3.0
            qr_box = pymupdf.Rect(
                pos_qr_x - pad,
                pos_qr_y - pad,
                pos_qr_x + pos_qr_size + pad,
                pos_qr_y + pos_qr_size + pad,
            )
            page.draw_rect(qr_box, fill=(1, 1, 1), color=(0.88, 0.88, 0.88), width=0.6)
            page.insert_image(
                pymupdf.Rect(pos_qr_x, pos_qr_y, pos_qr_x + pos_qr_size, pos_qr_y + pos_qr_size),
                stream=qr_bytes,
            )

            if show_caption and caption_text:
                font_cap = pymupdf.Font(fontname="hebo")
                cap_size = float(cfg_qr.get("caption_size", 6.8))
                cap_w = font_cap.text_length(caption_text, fontsize=cap_size)
                cap_x = pos_qr_x + (pos_qr_size - cap_w) / 2.0
                cap_y = pos_qr_y + pos_qr_size + 9.5
                page.insert_text((cap_x, cap_y), caption_text, fontsize=cap_size, fontname="hebo", color=(0.15, 0.15, 0.15))

            # Hyperlink klik langsung dalam PDF
            page.insert_link({"kind": pymupdf.LINK_URI, "from": qr_box, "uri": verify_url})
        except Exception:
            pass

    pdf_bytes = doc.tobytes(garbage=4, deflate=True, clean=True, deflate_images=True, deflate_fonts=True)
    doc.close()

    # Pastikan ukuran berkas PDF sertifikat selalu memenuhi standar korporat (maksimal 250 KB)
    if len(pdf_bytes) > MAX_CERTIFICATE_PDF_BYTES:
        try:
            opt_bytes, _ = optimize_pdf(pdf_bytes, target=MAX_CERTIFICATE_PDF_BYTES)
            if opt_bytes and len(opt_bytes) < len(pdf_bytes):
                pdf_bytes = opt_bytes
        except Exception:
            pass

    return pdf_bytes


def _parse_date(val: Any) -> Optional[date]:
    if not val:
        return None
    if isinstance(val, date):
        return val
    if isinstance(val, datetime):
        return val.date()
    val_str = str(val).strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(val_str, fmt).date()
        except ValueError:
            pass
    return None


_MONTH_NAME_MAP: Dict[str, int] = {
    "januari": 1, "january": 1, "jan": 1,
    "februari": 2, "february": 2, "feb": 2, "pebruari": 2,
    "maret": 3, "march": 3, "mar": 3,
    "april": 4, "apr": 4,
    "mei": 5, "may": 5,
    "juni": 6, "june": 6, "jun": 6,
    "juli": 7, "july": 7, "jul": 7,
    "agustus": 8, "august": 8, "agu": 8, "agt": 8, "aug": 8,
    "september": 9, "sep": 9, "sept": 9,
    "oktober": 10, "october": 10, "okt": 10, "oct": 10,
    "november": 11, "nov": 11,
    "desember": 12, "december": 12, "des": 12, "dec": 12,
}

_MONTH_ALT_PATTERN = "|".join(sorted(_MONTH_NAME_MAP.keys(), key=len, reverse=True))
_SEP_PATTERN = r"(?:-|s/d|s\.d\.?|sampai(?:\s+dengan)?|to|&|,)"


def _safe_date(year: int, month: int, day: int) -> Optional[date]:
    try:
        return date(int(year), int(month), int(day))
    except (TypeError, ValueError):
        return None


def _parse_date_range_text(text: Any) -> Tuple[Optional[date], Optional[date]]:
    """Mem-parsing rentang/tanggal tunggal pelaksanaan (ISO, numerik, Bahasa Indonesia & Inggris)."""
    if not text:
        return None, None
    raw = str(text).strip()
    if not raw:
        return None, None
    # Normalisasi dash & spasi, serta buang prefix label umum
    norm = raw.replace("\u2013", "-").replace("\u2014", "-").replace("\u2212", "-")
    norm = re.sub(r"^(?:held\s+on|tanggal|tgl\.?|pelaksanaan)\s*:?\s*", "", norm, flags=re.IGNORECASE)
    norm = re.sub(r"\s+", " ", norm).strip()
    if not norm:
        return None, None

    # (a) ISO YYYY-MM-DD
    iso_matches = re.findall(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b", norm)
    if iso_matches:
        parsed = [d for y, m, dy in iso_matches if (d := _safe_date(int(y), int(m), int(dy))) is not None]
        if parsed:
            t_m, t_s = parsed[0], parsed[-1]
            return (t_m, t_m if t_s < t_m else t_s)

    # (b) Numerik DD/MM/YYYY atau DD-MM-YYYY
    num_matches = re.findall(r"\b(\d{1,2})[/-](\d{1,2})[/-](\d{4})\b", norm)
    if num_matches:
        parsed = [d for dy, m, y in num_matches if (d := _safe_date(int(y), int(m), int(dy))) is not None]
        if parsed:
            t_m, t_s = parsed[0], parsed[-1]
            return (t_m, t_m if t_s < t_m else t_s)

    low = norm.lower()

    # (c) Rentang penuh dua bulan + dua tahun: "29 Desember 2026 - 2 Januari 2027"
    m_full = re.search(
        rf"\b(\d{{1,2}})\s+({_MONTH_ALT_PATTERN})\.?\s+(\d{{4}})\s*{_SEP_PATTERN}\s*(\d{{1,2}})\s+({_MONTH_ALT_PATTERN})\.?\s+(\d{{4}})\b",
        low,
    )
    if m_full:
        d1, mo1, y1, d2, mo2, y2 = m_full.groups()
        t_m = _safe_date(int(y1), _MONTH_NAME_MAP[mo1], int(d1))
        t_s = _safe_date(int(y2), _MONTH_NAME_MAP[mo2], int(d2))
        if t_m and t_s:
            return (t_m, t_m if t_s < t_m else t_s)

    # (d) Rentang lintas bulan dalam tahun yang sama: "30 November - 2 Desember 2026"
    m_cross = re.search(
        rf"\b(\d{{1,2}})\s+({_MONTH_ALT_PATTERN})\.?\s*{_SEP_PATTERN}\s*(\d{{1,2}})\s+({_MONTH_ALT_PATTERN})\.?\s+(\d{{4}})\b",
        low,
    )
    if m_cross:
        d1, mo1, d2, mo2, y = m_cross.groups()
        t_m = _safe_date(int(y), _MONTH_NAME_MAP[mo1], int(d1))
        t_s = _safe_date(int(y), _MONTH_NAME_MAP[mo2], int(d2))
        if t_m and t_s:
            return (t_m, t_m if t_s < t_m else t_s)

    # (e) Rentang dalam bulan & tahun yang sama: "15-16 Desember 2026", "4 - 7 Mei 2026", "15 s.d. 16 Des 2026"
    m_same = re.search(
        rf"\b(\d{{1,2}})\s*{_SEP_PATTERN}\s*(\d{{1,2}})\s+({_MONTH_ALT_PATTERN})\.?\s+(\d{{4}})\b",
        low,
    )
    if m_same:
        d1, d2, mo, y = m_same.groups()
        t_m = _safe_date(int(y), _MONTH_NAME_MAP[mo], int(d1))
        t_s = _safe_date(int(y), _MONTH_NAME_MAP[mo], int(d2))
        if t_m and t_s:
            return (t_m, t_m if t_s < t_m else t_s)

    # (f) Tanggal tunggal: "21 Desember 2026", "4 Mei 2026"
    m_single = re.search(
        rf"\b(\d{{1,2}})\s+({_MONTH_ALT_PATTERN})\.?\s+(\d{{4}})\b",
        low,
    )
    if m_single:
        d1, mo, y = m_single.groups()
        t_m = _safe_date(int(y), _MONTH_NAME_MAP[mo], int(d1))
        if t_m:
            return (t_m, t_m)

    return None, None


def add_years_safe(d: date, years: int) -> date:
    """Menambahkan sejumlah tahun ke tanggal dengan penanganan tahun kabisat (leap year)."""
    try:
        return d.replace(year=d.year + years)
    except ValueError:
        # 29 Februari ke tahun non-kabisat dialihkan ke 28 Februari
        return d.replace(year=d.year + years, day=28)


add_years_safely = add_years_safe


def normalize_kategori_sertifikat(raw: Optional[str], default: str = "PELATIHAN") -> str:
    """Normalisasi kategori sertifikat eksternal ke nilai kanonis SERTIFIKASI atau PELATIHAN."""
    val = str(raw or "").strip().upper()
    if val in ("SERTIFIKASI", "SERTIFIKAT_SERTIFIKASI", "CERT", "CERTIFICATION", "KOMPETENSI", "LISENSI"):
        return "SERTIFIKASI"
    if val in ("PELATIHAN", "SERTIFIKAT_PELATIHAN", "TRAINING", "DIKLAT"):
        return "PELATIHAN"
    return default


def create_single_certificate(db: Session, payload: Dict[str, Any], current_user: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Membuat 1 sertifikat eksternal, meng-generate PDF, dan menyimpannya di DB."""
    nama_peserta = (payload.get("nama_peserta") or "").strip()
    if not nama_peserta:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Nama peserta wajib diisi.")

    instansi = (payload.get("instansi") or "").strip()

    judul_pelatihan = (payload.get("judul_pelatihan") or "").strip()
    if not judul_pelatihan:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Judul pelatihan wajib diisi.")

    tgl_terbit = _parse_date(payload.get("tgl_terbit")) or today_wib()
    masa_berlaku_tahun = int(payload.get("masa_berlaku_tahun") or 0)

    # Hitung expired & status
    if masa_berlaku_tahun > 0:
        tgl_expired = add_years_safe(tgl_terbit, masa_berlaku_tahun)
        status_masa, _ = compute_eksternal_status(tgl_expired, masa_berlaku_tahun, today=today_wib())
    else:
        tgl_expired = None
        status_masa = "ALWAYS_ACTIVE"

    nomor = (payload.get("nomor_sertifikat") or "").strip()
    if not nomor:
        nomor = auto_generate_nomor_sertifikat(db, tgl_terbit)
    else:
        exists = db.query(SertifikatEksternal.id_sertifikat_eksternal).filter_by(nomor_sertifikat=nomor).first()
        if exists:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                                detail=f"Nomor sertifikat '{nomor}' sudah digunakan. Harap gunakan nomor lain.")

    tgl_pelaksanaan = (payload.get("tgl_pelaksanaan") or "").strip()
    kota_terbit = (payload.get("kota_terbit") or "Surabaya").strip()
    predikat = (payload.get("predikat") or "Lulus Kompeten").strip()
    email = (payload.get("email") or "").strip() or None
    no_telepon = (payload.get("no_telepon") or "").strip() or None
    nid = (payload.get("nid") or "").strip() or None

    id_tpl = payload.get("id_template")
    id_template_val = _resolve_template_id(db, id_tpl)
    id_template_fk = id_template_val if (id_template_val and id_template_val > 0) else None
    id_dokumen_ttd = _validate_signature_doc_id(db, payload.get("id_dokumen_ttd"))

    if "nama_penandatangan" in payload:
        nama_signer_val = str(payload.get("nama_penandatangan") or "").strip()
        if not nama_signer_val:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Nama penandatangan wajib diisi.",
            )
    else:
        nama_signer_val = "WILLY SISKA"
    if "jabatan_penandatangan" in payload:
        jabatan_signer_val = str(payload.get("jabatan_penandatangan") or "").strip()
        if not jabatan_signer_val:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Jabatan penandatangan wajib diisi.",
            )
    else:
        jabatan_signer_val = "Director Human Capital"

    cert_record = SertifikatEksternal(
        nomor_sertifikat=nomor,
        nama_peserta=nama_peserta,
        nid=nid,
        instansi=instansi,
        email=email,
        no_telepon=no_telepon,
        judul_pelatihan=judul_pelatihan,
        penyelenggara="PT PLN Nusantara Power Services",
        divisi_penyelenggara="Training Development Centre",
        tgl_pelaksanaan=tgl_pelaksanaan,
        tgl_terbit=tgl_terbit,
        kota_terbit=kota_terbit,
        masa_berlaku_tahun=masa_berlaku_tahun,
        tgl_expired=tgl_expired,
        status_masa_berlaku=status_masa,
        predikat=predikat,
        nama_penandatangan=nama_signer_val[:150],
        jabatan_penandatangan=jabatan_signer_val[:150],
        unit_penandatangan=(payload.get("unit_penandatangan") or "PT PLN Nusantara Power Services").strip(),
        include_competencies=False,
        id_template=id_template_fk,
        id_dokumen_ttd=id_dokumen_ttd,
        qr_token=generate_qr_token(),
        kategori_sertifikat=normalize_kategori_sertifikat(payload.get("kategori_sertifikat"), default="PELATIHAN"),
        created_by=current_user.get("id_user") if current_user else None,
    )
    db.add(cert_record)
    db.flush()

    # Generate PDF
    pdf_data = {
        "nomor_sertifikat": nomor,
        "nama_peserta": nama_peserta,
        "nid": nid,
        "instansi": instansi,
        "judul_pelatihan": judul_pelatihan,
        "tgl_pelaksanaan": tgl_pelaksanaan,
        "tgl_terbit": tgl_terbit,
        "kota_terbit": kota_terbit,
        "nama_penandatangan": cert_record.nama_penandatangan,
        "jabatan_penandatangan": cert_record.jabatan_penandatangan,
        "unit_penandatangan": cert_record.unit_penandatangan,
        "id_template": id_template_val,
        "id_dokumen_ttd": id_dokumen_ttd,
        "qr_token": cert_record.qr_token,
        "base_url": payload.get("base_url"),
    }
    raw_pdf = generate_certificate_pdf(pdf_data, db=db)

    # Simpan ke tabel dokumen
    clean_nama = re.sub(r'[^a-zA-Z0-9]', '_', nama_peserta)
    clean_nomor = re.sub(r'[^a-zA-Z0-9]', '_', nomor)
    file_name = f"SERT_EKS_{clean_nama}_{clean_nomor}.pdf"

    uploader_id = current_user.get("id_user") if current_user else None
    doc_row, _ = create_dokumen(
        db=db,
        kategori="sertifikat_eksternal",
        ref_id=cert_record.id_sertifikat_eksternal,
        id_pegawai=None,
        file_name=file_name,
        raw=raw_pdf,
        uploaded_by=uploader_id,
        optimize=False  # Simpan kualitas tinggi murni vector/high-res
    )
    cert_record.id_dokumen = doc_row.id_dokumen
    cert_record.file_pdf_path = f"/api/sertifikat-eksternal/{cert_record.id_sertifikat_eksternal}/download-pdf"
    db.commit()
    db.refresh(cert_record)

    # Audit log
    _record_ext_audit(
        db,
        current_user,
        "CREATE",
        "sertifikat_eksternal",
        str(cert_record.id_sertifikat_eksternal),
        f"Generate sertifikat eksternal {nomor} ({nama_peserta} - {instansi})",
    )

    return cert_record.to_dict()


def get_certificate(db: Session, id_cert: int) -> Dict[str, Any]:
    """Mengambil 1 objek sertifikat eksternal berdasarkan ID."""
    cert = (
        db.query(SertifikatEksternal)
        .filter(
            SertifikatEksternal.id_sertifikat_eksternal == id_cert,
            SertifikatEksternal.deleted_at.is_(None),
        )
        .first()
    )
    if not cert:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Sertifikat eksternal tidak ditemukan.")
    return cert.to_dict()


def update_certificate(
    db: Session,
    id_cert: int,
    data: Dict[str, Any],
    current_user: Optional[Dict[str, Any]] = None,
    request: Any = None,
) -> Dict[str, Any]:
    """Memperbarui metadata sertifikat eksternal dan meregenerasi PDF Studio secara selektif.

    Untuk arsip migrasi/non-Studio yang sudah memiliki scan PDF asli (`id_dokumen`),
    `regenerate_pdf` default False agar koreksi metadata tidak menimpa scan asli.
    """
    cert = (
        db.query(SertifikatEksternal)
        .filter(
            SertifikatEksternal.id_sertifikat_eksternal == id_cert,
            SertifikatEksternal.deleted_at.is_(None),
        )
        .first()
    )
    if not cert:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Sertifikat eksternal tidak ditemukan.")

    nama_peserta = (data.get("nama_peserta") or cert.nama_peserta).strip()
    instansi = (data.get("instansi") if "instansi" in data else cert.instansi) or ""
    instansi = str(instansi).strip()
    judul_pelatihan = (data.get("judul_pelatihan") or cert.judul_pelatihan).strip()
    if not nama_peserta:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Nama lengkap peserta wajib diisi.")
    if not judul_pelatihan:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Judul pelatihan wajib diisi.")

    # Nomor sertifikat
    nomor = (data.get("nomor_sertifikat") or cert.nomor_sertifikat).strip()
    if nomor != cert.nomor_sertifikat:
        dup = db.query(SertifikatEksternal.id_sertifikat_eksternal)\
            .filter(SertifikatEksternal.nomor_sertifikat == nomor, SertifikatEksternal.id_sertifikat_eksternal != id_cert)\
            .first()
        if dup:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Nomor sertifikat '{nomor}' sudah dipakai oleh peserta lain.")
        cert.nomor_sertifikat = nomor[:100]

    # Tanggal terbit & masa berlaku
    tgl_terbit_raw = data.get("tgl_terbit")
    tgl_terbit = _parse_date(tgl_terbit_raw) if tgl_terbit_raw else cert.tgl_terbit
    if not tgl_terbit:
        tgl_terbit = cert.tgl_terbit

    if "masa_berlaku_tahun" in data and data.get("masa_berlaku_tahun") is not None:
        masa_berlaku_tahun = max(0, int(data.get("masa_berlaku_tahun") or 0))
    else:
        masa_berlaku_tahun = max(0, int(cert.masa_berlaku_tahun or 0))
    if masa_berlaku_tahun > 0:
        tgl_expired = add_years_safe(tgl_terbit, masa_berlaku_tahun)
        status_masa, _ = compute_eksternal_status(tgl_expired, masa_berlaku_tahun, today=today_wib())
    else:
        tgl_expired = None
        status_masa = "ALWAYS_ACTIVE"

    cert.nama_peserta = nama_peserta[:200]
    cert.instansi = instansi[:200]
    cert.judul_pelatihan = judul_pelatihan[:255]
    if "nid" in data:
        raw_nid = (data.get("nid") or "").strip().upper()
        if raw_nid:
            if is_synthetic_nid(raw_nid) or is_missing_nid_token(raw_nid):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="NID tidak valid: tidak boleh memakai format NON-NID-*.",
                )
            cert.nid = raw_nid[:50]
        else:
            cert.nid = None
    if "penyelenggara" in data and data.get("penyelenggara") is not None:
        clean_peny = str(data.get("penyelenggara") or "").strip()
        if clean_peny:
            cert.penyelenggara = clean_peny[:200]
    if "email" in data and data.get("email") is not None:
        cert.email = str(data.get("email") or "").strip()[:150] or None
    if "no_telepon" in data and data.get("no_telepon") is not None:
        cert.no_telepon = str(data.get("no_telepon") or "").strip()[:50] or None
    if "tgl_pelaksanaan" in data and data.get("tgl_pelaksanaan") is not None:
        cert.tgl_pelaksanaan = str(data.get("tgl_pelaksanaan") or "").strip()[:100]
    cert.tgl_terbit = tgl_terbit
    cert.kota_terbit = (data.get("kota_terbit") or cert.kota_terbit or "Surabaya").strip()[:100]
    cert.masa_berlaku_tahun = masa_berlaku_tahun
    cert.tgl_expired = tgl_expired
    cert.status_masa_berlaku = status_masa
    cert.predikat = (data.get("predikat") or cert.predikat or "Lulus Kompeten").strip()[:100]
    cert.nama_penandatangan = (data.get("nama_penandatangan") or cert.nama_penandatangan or "WILLY SISKA").strip()[:150]
    cert.jabatan_penandatangan = (data.get("jabatan_penandatangan") or cert.jabatan_penandatangan or "Director Human Capital").strip()[:150]
    cert.unit_penandatangan = (data.get("unit_penandatangan") or cert.unit_penandatangan or "PT PLN Nusantara Power Services").strip()[:150]
    if "kategori_sertifikat" in data and data.get("kategori_sertifikat") is not None:
        raw_kat = str(data.get("kategori_sertifikat") or "").strip().upper()
        if raw_kat in ("SERTIFIKASI", "PELATIHAN"):
            cert.kategori_sertifikat = raw_kat
        elif raw_kat:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="kategori_sertifikat harus bernilai 'SERTIFIKASI' atau 'PELATIHAN'.",
            )

    resolved_tpl_render = cert.id_template
    if "id_template" in data:
        id_tpl = data.get("id_template")
        resolved_tpl_render = _resolve_template_id(db, id_tpl)
        cert.id_template = resolved_tpl_render if (resolved_tpl_render and resolved_tpl_render > 0) else None
    if "id_dokumen_ttd" in data:
        cert.id_dokumen_ttd = _validate_signature_doc_id(db, data.get("id_dokumen_ttd"))

    regen_flag = data.get("regenerate_pdf")
    if regen_flag is not None:
        do_regen = bool(regen_flag)
    else:
        eff_origin = (cert.source_origin or "STUDIO_EKSTERNAL").strip().upper()
        do_regen = (eff_origin == "STUDIO_EKSTERNAL") or (cert.id_dokumen is None)

    if do_regen:
        if not cert.qr_token:
            cert.qr_token = generate_qr_token()

        # Regenerate PDF dengan data terbaru & nama atasan yang baru
        pdf_data = {
            "nomor_sertifikat": cert.nomor_sertifikat,
            "nama_peserta": cert.nama_peserta,
            "nid": cert.nid,
            "instansi": cert.instansi,
            "judul_pelatihan": cert.judul_pelatihan,
            "tgl_pelaksanaan": cert.tgl_pelaksanaan,
            "tgl_terbit": cert.tgl_terbit,
            "kota_terbit": cert.kota_terbit,
            "nama_penandatangan": cert.nama_penandatangan,
            "jabatan_penandatangan": cert.jabatan_penandatangan,
            "unit_penandatangan": cert.unit_penandatangan,
            "id_template": resolved_tpl_render,
            "id_dokumen_ttd": getattr(cert, "id_dokumen_ttd", None),
            "qr_token": cert.qr_token,
            "base_url": data.get("base_url"),
        }
        raw_pdf = generate_certificate_pdf(pdf_data, db=db)

        clean_nama = re.sub(r'[^a-zA-Z0-9]', '_', cert.nama_peserta)
        clean_nomor = re.sub(r'[^a-zA-Z0-9]', '_', cert.nomor_sertifikat)
        file_name = f"SERT_EKS_{clean_nama}_{clean_nomor}.pdf"
        uploader_id = current_user.get("id_user") if current_user else None

        updated_doc = (
            update_dokumen_bytes(db, cert.id_dokumen, raw_pdf, file_name=file_name, uploaded_by=uploader_id)
            if cert.id_dokumen
            else None
        )
        if updated_doc is None:
            doc_row, _ = create_dokumen(
                db=db,
                kategori="sertifikat_eksternal",
                ref_id=cert.id_sertifikat_eksternal,
                id_pegawai=None,
                file_name=file_name,
                raw=raw_pdf,
                uploaded_by=uploader_id,
                optimize=False,
            )
            cert.id_dokumen = doc_row.id_dokumen

        cert.file_pdf_path = f"/api/sertifikat-eksternal/{cert.id_sertifikat_eksternal}/download-pdf"
    elif cert.id_dokumen and not cert.file_pdf_path:
        cert.file_pdf_path = f"/api/sertifikat-eksternal/{cert.id_sertifikat_eksternal}/download-pdf"

    record_audit(
        aksi="UPDATE",
        entitas="sertifikat_eksternal",
        entitas_id=str(cert.id_sertifikat_eksternal),
        rincian=(
            f"Koreksi sertifikat eksternal {cert.nomor_sertifikat} "
            f"({cert.nama_peserta} - Penyelenggara: {cert.penyelenggara}, "
            f"Regenerate PDF: {'Ya' if do_regen else 'Tidak'})"
        ),
        user=current_user,
        request=request,
        db=db,
    )
    db.commit()
    db.refresh(cert)

    return cert.to_dict()


def bulk_create_certificates(
    db: Session,
    rows: List[Dict[str, Any]],
    default_meta: Dict[str, Any],
    current_user: Optional[Dict[str, Any]] = None
) -> Dict[str, Any]:
    """Memproses banyak peserta eksternal dari CSV/Excel sekaligus dengan guard anti-duplikat."""
    if not rows:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Tidak ada baris data peserta yang valid.")

    def _norm_key(val: Any) -> str:
        return re.sub(r"\s+", " ", str(val or "").strip()).upper()

    def _norm_nid_val(val: Any) -> str:
        return str(val or "").strip().upper()

    allow_duplicate = bool(default_meta.get("allow_duplicate"))
    # Cache peserta aktif per (norm_judul, tgl_terbit_date) -> list[(norm_nama, norm_nid)]
    seen_cache: Dict[Tuple[str, date], List[Tuple[str, str]]] = {}

    def _get_existing_entries(norm_judul: str, tgl_terbit_dt: date) -> List[Tuple[str, str]]:
        ckey = (norm_judul, tgl_terbit_dt)
        if ckey not in seen_cache:
            existing_rows = (
                db.query(SertifikatEksternal.nama_peserta, SertifikatEksternal.nid)
                .filter(
                    SertifikatEksternal.deleted_at.is_(None),
                    func.lower(func.trim(SertifikatEksternal.judul_pelatihan)) == norm_judul.lower(),
                    SertifikatEksternal.tgl_terbit == tgl_terbit_dt,
                )
                .all()
            )
            seen_cache[ckey] = [(_norm_key(nm), _norm_nid_val(nd)) for nm, nd in existing_rows]
        return seen_cache[ckey]

    def _is_duplicate(entries: List[Tuple[str, str]], row_norm_nama: str, row_norm_nid: str) -> bool:
        for other_nama, other_nid in entries:
            if row_norm_nid and other_nid and row_norm_nid == other_nid:
                return True
            if row_norm_nama and row_norm_nama == other_nama and (not row_norm_nid or not other_nid or row_norm_nid == other_nid):
                return True
        return False

    created_items = []
    errors = []

    for idx, row in enumerate(rows, start=1):
        try:
            nama = row.get("nama_peserta") or row.get("nama_lengkap") or row.get("nama") or row.get("name")
            instansi = row.get("instansi") or row.get("perusahaan") or row.get("institusi") or row.get("company")
            judul = row.get("judul_pelatihan") or default_meta.get("judul_pelatihan")
            tgl_terbit = row.get("tgl_terbit") or default_meta.get("tgl_terbit")
            tgl_pelaksanaan = row.get("tgl_pelaksanaan") or default_meta.get("tgl_pelaksanaan")
            kota = row.get("kota_terbit") or default_meta.get("kota_terbit") or "Surabaya"
            masa = row.get("masa_berlaku_tahun") if row.get("masa_berlaku_tahun") is not None else default_meta.get("masa_berlaku_tahun", 0)
            predikat = row.get("predikat") or default_meta.get("predikat") or "Lulus Kompeten"
            nomor = row.get("nomor_sertifikat") or ""
            signer_nama_explicit = ("nama_penandatangan" in row) or ("nama_penandatangan" in default_meta)
            signer_jab_explicit = ("jabatan_penandatangan" in row) or ("jabatan_penandatangan" in default_meta)
            raw_nama_signer = str(row.get("nama_penandatangan") or "").strip() or str(default_meta.get("nama_penandatangan") or "").strip()
            raw_jab_signer = str(row.get("jabatan_penandatangan") or "").strip() or str(default_meta.get("jabatan_penandatangan") or "").strip()
            if signer_nama_explicit and not raw_nama_signer:
                errors.append(f"Baris #{idx} ({nama}): Nama penandatangan wajib diisi.")
                continue
            if signer_jab_explicit and not raw_jab_signer:
                errors.append(f"Baris #{idx} ({nama}): Jabatan penandatangan wajib diisi.")
                continue
            nama_signer = raw_nama_signer or "WILLY SISKA"
            jabatan_signer = raw_jab_signer or "Director Human Capital"
            unit_signer = row.get("unit_penandatangan") or default_meta.get("unit_penandatangan") or "PT PLN Nusantara Power Services"
            id_tpl = row.get("id_template") if row.get("id_template") not in (None, "") else default_meta.get("id_template")
            id_sig = row.get("id_dokumen_ttd") if row.get("id_dokumen_ttd") not in (None, "") else default_meta.get("id_dokumen_ttd")
            base_url = default_meta.get("base_url")

            if not nama or not str(nama).strip():
                errors.append(f"Baris #{idx}: Nama peserta kosong.")
                continue
            if not instansi or not str(instansi).strip():
                instansi = str(default_meta.get("instansi") or "").strip()
            if not judul or not str(judul).strip():
                errors.append(f"Baris #{idx} ({nama}): Judul pelatihan kosong.")
                continue

            clean_nama_str = str(nama).strip()
            clean_nid_str = str(row.get("nid") or row.get("nip") or "").strip() or None
            clean_judul_str = str(judul).strip()
            tgl_terbit_date = _parse_date(tgl_terbit) or today_wib()

            row_norm_nama = _norm_key(clean_nama_str)
            row_norm_nid = _norm_nid_val(clean_nid_str)
            row_norm_judul = _norm_key(clean_judul_str)

            if not allow_duplicate:
                entries = _get_existing_entries(row_norm_judul, tgl_terbit_date)
                if _is_duplicate(entries, row_norm_nama, row_norm_nid):
                    errors.append(
                        f"Baris #{idx} ({clean_nama_str}): Duplikat sertifikat terdeteksi untuk peserta & pelatihan yang sama pada tanggal terbit {tgl_terbit_date.isoformat()} — dilewati."
                    )
                    continue

            item_payload = {
                "nama_peserta": clean_nama_str,
                "nid": clean_nid_str,
                "instansi": str(instansi).strip(),
                "email": str(row.get("email") or "").strip() or None,
                "no_telepon": str(row.get("no_telepon") or row.get("telepon") or "").strip() or None,
                "judul_pelatihan": clean_judul_str,
                "tgl_pelaksanaan": str(tgl_pelaksanaan or "").strip(),
                "tgl_terbit": tgl_terbit,
                "kota_terbit": kota,
                "masa_berlaku_tahun": int(masa or 0),
                "predikat": str(predikat).strip(),
                "nomor_sertifikat": str(nomor).strip(),
                "nama_penandatangan": str(nama_signer).strip(),
                "jabatan_penandatangan": str(jabatan_signer).strip(),
                "unit_penandatangan": str(unit_signer).strip(),
                "id_template": int(id_tpl) if id_tpl not in (None, "", "null") else None,
                "id_dokumen_ttd": int(id_sig) if id_sig not in (None, "", "null") else None,
                "base_url": base_url,
            }
            res = create_single_certificate(db, item_payload, current_user)
            created_items.append(res)
            if not allow_duplicate:
                _get_existing_entries(row_norm_judul, tgl_terbit_date).append((row_norm_nama, row_norm_nid))
        except IntegrityError:
            db.rollback()
            errors.append(f"Baris #{idx}: Data duplikat atau pelanggaran integritas (nomor sertifikat/referensi bentrok).")
        except Exception as e:
            db.rollback()
            errors.append(f"Baris #{idx}: {str(e)}")

    return {
        "total_diproses": len(rows),
        "total_berhasil": len(created_items),
        "total_gagal": len(errors),
        "errors": errors,
        "items": created_items,
    }


def list_certificates(
    db: Session,
    q: str = "",
    judul: str = "",
    instansi: str = "",
    status_filter: str = "",
    tahun: str = "",
    source_origin: str = "",
    kategori: str = "",
    page: int = 1,
    per_page: int = 20,
) -> Dict[str, Any]:
    """Mengambil daftar sertifikat eksternal dengan filter lengkap dan ringkasan statistik KPI."""
    active_filter = SertifikatEksternal.deleted_at.is_(None)
    query = db.query(SertifikatEksternal).filter(active_filter)
    today = today_wib()
    warn_cutoff = today + timedelta(days=60)
    kat_filter = ""
    if kategori and kategori.strip():
        rk = kategori.strip().upper()
        if rk in ("SERTIFIKASI", "PELATIHAN"):
            kat_filter = rk
    scope_filter = (
        and_(active_filter, SertifikatEksternal.kategori_sertifikat == kat_filter)
        if kat_filter
        else active_filter
    )

    cond_always = or_(
        SertifikatEksternal.masa_berlaku_tahun == 0,
        SertifikatEksternal.tgl_expired.is_(None),
    )
    cond_expired = and_(
        SertifikatEksternal.masa_berlaku_tahun > 0,
        SertifikatEksternal.tgl_expired.isnot(None),
        SertifikatEksternal.tgl_expired < today,
    )
    cond_warning = and_(
        SertifikatEksternal.masa_berlaku_tahun > 0,
        SertifikatEksternal.tgl_expired.isnot(None),
        SertifikatEksternal.tgl_expired >= today,
        SertifikatEksternal.tgl_expired <= warn_cutoff,
    )
    cond_aktif_strict = and_(
        SertifikatEksternal.masa_berlaku_tahun > 0,
        SertifikatEksternal.tgl_expired.isnot(None),
        SertifikatEksternal.tgl_expired > warn_cutoff,
    )
    cond_aktif_all = or_(cond_always, cond_aktif_strict)
    cond_no_pdf = and_(
        SertifikatEksternal.id_dokumen.is_(None),
        or_(SertifikatEksternal.file_pdf_path.is_(None), SertifikatEksternal.file_pdf_path == ""),
    )

    if q and q.strip():
        term = f"%{q.strip()}%"
        query = query.filter(
            or_(
                SertifikatEksternal.nama_peserta.ilike(term),
                SertifikatEksternal.nid.ilike(term),
                SertifikatEksternal.nomor_sertifikat.ilike(term),
                SertifikatEksternal.instansi.ilike(term),
                SertifikatEksternal.judul_pelatihan.ilike(term),
                SertifikatEksternal.penyelenggara.ilike(term),
            )
        )

    if judul and judul.strip():
        query = query.filter(SertifikatEksternal.judul_pelatihan == judul.strip())

    if instansi and instansi.strip():
        query = query.filter(SertifikatEksternal.instansi == instansi.strip())

    if status_filter and status_filter.strip():
        sf = status_filter.strip().upper()
        if sf == "AKTIF":
            query = query.filter(cond_aktif_all)
        elif sf == "ALWAYS_ACTIVE":
            query = query.filter(cond_always)
        elif sf == "WARNING":
            query = query.filter(cond_warning)
        elif sf == "EXPIRED":
            query = query.filter(cond_expired)

    if tahun and tahun.strip() and tahun.isdigit():
        yr = int(tahun.strip())
        query = query.filter(
            and_(
                SertifikatEksternal.tgl_terbit >= date(yr, 1, 1),
                SertifikatEksternal.tgl_terbit < date(yr + 1, 1, 1),
            )
        )

    so = (source_origin or "").strip().upper()
    if so:
        if so == "STUDIO_EKSTERNAL":
            query = query.filter(
                or_(
                    SertifikatEksternal.source_origin.is_(None),
                    SertifikatEksternal.source_origin == "STUDIO_EKSTERNAL",
                )
            )
        elif so == "MIGRATED_NON_NID":
            query = query.filter(SertifikatEksternal.source_origin.like("MIGRATED_NON_NID%"))
        elif so == "DEMOTED_INTERNAL":
            query = query.filter(SertifikatEksternal.source_origin.like("DEMOTED_INTERNAL%"))
        else:
            query = query.filter(SertifikatEksternal.source_origin == so)

    if kat_filter:
        query = query.filter(SertifikatEksternal.kategori_sertifikat == kat_filter)

    total_records = query.count()

    # Pagination
    page = max(1, page)
    per_page = max(1, min(200, per_page))
    offset = (page - 1) * per_page

    items = query.order_by(SertifikatEksternal.id_sertifikat_eksternal.desc()).offset(offset).limit(per_page).all()

    # Konsolidasi agregat KPI dinamis berbasis WIB ke dalam 1 query tunggal CASE WHEN (sesuai kategori aktif)
    kpi_row = db.query(
        func.count(SertifikatEksternal.id_sertifikat_eksternal),
        func.count(func.distinct(SertifikatEksternal.nama_peserta)),
        func.count(func.distinct(SertifikatEksternal.instansi)),
        func.coalesce(func.sum(case((cond_aktif_all, 1), else_=0)), 0),
        func.coalesce(func.sum(case((cond_always, 1), else_=0)), 0),
        func.coalesce(func.sum(case((cond_warning, 1), else_=0)), 0),
        func.coalesce(func.sum(case((cond_expired, 1), else_=0)), 0),
        func.coalesce(func.sum(case((cond_no_pdf, 1), else_=0)), 0),
    ).filter(scope_filter).one()
    cat_row = db.query(
        func.count(SertifikatEksternal.id_sertifikat_eksternal),
        func.coalesce(func.sum(case((SertifikatEksternal.kategori_sertifikat == "SERTIFIKASI", 1), else_=0)), 0),
        func.coalesce(func.sum(case((SertifikatEksternal.kategori_sertifikat == "PELATIHAN", 1), else_=0)), 0),
    ).filter(active_filter).one()
    total_all_eksternal = int(cat_row[0] or 0)
    total_sertifikasi = int(cat_row[1] or 0)
    total_pelatihan = int(cat_row[2] or 0)
    total_all = int(kpi_row[0] or 0)
    total_peserta = int(kpi_row[1] or 0)
    total_mitra = int(kpi_row[2] or 0)
    total_aktif = int(kpi_row[3] or 0)
    total_always = int(kpi_row[4] or 0)
    total_warning = int(kpi_row[5] or 0)
    total_expired = int(kpi_row[6] or 0)
    total_no_pdf = int(kpi_row[7] or 0)

    # Daftar opsi unik untuk dropdown filter (judul, instansi, dan tahun terbit dinamis)
    opt_rows = db.query(
        SertifikatEksternal.judul_pelatihan,
        SertifikatEksternal.instansi,
        SertifikatEksternal.tgl_terbit,
    ).filter(scope_filter).distinct().all()
    all_judul = {r[0] for r in opt_rows if r[0]}
    all_instansi = {r[1] for r in opt_rows if r[1]}
    all_tahun = sorted({r[2].year for r in opt_rows if r[2] is not None}, reverse=True)

    return {
        "items": [it.to_dict() for it in items],
        "total": total_records,
        "page": page,
        "per_page": per_page,
        "total_pages": (total_records + per_page - 1) // per_page if total_records else 1,
        "kpi": {
            "total_sertifikat": total_all,
            "total_peserta": total_peserta,
            "total_instansi": total_mitra,
            "total_aktif": total_aktif,
            "total_always_active": total_always,
            "total_warning": total_warning,
            "total_expired": total_expired,
            "total_no_pdf": total_no_pdf,
            "total_all_eksternal": total_all_eksternal,
            "total_sertifikasi": total_sertifikasi,
            "total_pelatihan": total_pelatihan,
        },
        "filter_options": {
            "judul": sorted(all_judul),
            "instansi": sorted(all_instansi),
            "tahun": all_tahun,
        },
    }


def delete_certificate(db: Session, id_sertifikat: int, current_user: Optional[Dict[str, Any]] = None) -> bool:
    """Soft-delete sertifikat eksternal untuk menjaga kepatuhan audit & dokumen."""
    cert = (
        db.query(SertifikatEksternal)
        .filter(
            SertifikatEksternal.id_sertifikat_eksternal == id_sertifikat,
            SertifikatEksternal.deleted_at.is_(None),
        )
        .first()
    )
    if not cert:
        raise HTTPException(status_code=404, detail="Sertifikat tidak ditemukan.")

    nomor = cert.nomor_sertifikat
    nama = cert.nama_peserta

    cert.deleted_at = now_utc_naive()
    db.commit()

    _record_ext_audit(
        db,
        current_user,
        "DELETE",
        "sertifikat_eksternal",
        str(id_sertifikat),
        f"Hapus sertifikat eksternal {nomor} ({nama})",
    )

    return True


def _mask_nid(nid: Optional[str]) -> str:
    """Menyamarkan sebagian NID pada portal verifikasi publik demi privasi data pegawai."""
    val = str(nid or "").strip()
    if not val:
        return "—"
    if len(val) <= 4:
        return val[0] + ("*" * max(len(val) - 2, 1)) + (val[-1] if len(val) > 1 else "")
    return f"{val[:2]}{'*' * (len(val) - 4)}{val[-2:]}"


def _format_pelatihan_period(
    tgl_mulai: Optional[date],
    tgl_selesai: Optional[date],
    fallback_tahun: Optional[int] = None,
) -> str:
    """Memformat rentang tanggal pelaksanaan pelatihan menjadi teks rapi untuk sertifikat."""
    if tgl_mulai and tgl_selesai:
        if tgl_mulai == tgl_selesai:
            return _format_date_indonesia(tgl_mulai)
        if tgl_mulai.year == tgl_selesai.year and tgl_mulai.month == tgl_selesai.month:
            m_name = INDONESIA_MONTHS[tgl_mulai.month] if 1 <= tgl_mulai.month <= 12 else str(tgl_mulai.month)
            return f"{tgl_mulai.day}-{tgl_selesai.day} {m_name} {tgl_mulai.year}"
        return f"{_format_date_indonesia(tgl_mulai)} - {_format_date_indonesia(tgl_selesai)}"
    if tgl_mulai:
        return _format_date_indonesia(tgl_mulai)
    if tgl_selesai:
        return _format_date_indonesia(tgl_selesai)
    return f"Tahun {fallback_tahun}" if fallback_tahun else ""


def _ensure_unique_nomor_sertifikat(db: Session, candidate: str, exclude_pelatihan_id: Optional[int] = None) -> bool:
    """Memastikan nomor sertifikat unik di tabel eksternal maupun pelatihan internal."""
    if db.query(SertifikatEksternal.id_sertifikat_eksternal).filter_by(nomor_sertifikat=candidate).first():
        return False
    q_pel = db.query(Pelatihan.id_pelatihan).filter(Pelatihan.nomor_sertifikat == candidate)
    if exclude_pelatihan_id is not None:
        q_pel = q_pel.filter(Pelatihan.id_pelatihan != exclude_pelatihan_id)
    return q_pel.first() is None


def auto_generate_nomor_pelatihan(db: Session, tgl: Optional[date] = None) -> str:
    """Format nomor sertifikat pelatihan internal: {counter}/TDC-LAT/PLN-NPS/{ROMAN_MONTH}/{YEAR}."""
    tgl = tgl or today_wib()
    year = tgl.year
    month_roman = ROMAN_MONTHS[tgl.month] if 1 <= tgl.month <= 12 else "I"
    count = db.query(func.count(Pelatihan.id_pelatihan)).filter(Pelatihan.nomor_sertifikat.isnot(None)).scalar() or 0
    next_num = count + 1
    while True:
        candidate = f"{next_num}/TDC-LAT/PLN-NPS/{month_roman}/{year}"
        if _ensure_unique_nomor_sertifikat(db, candidate):
            return candidate
        next_num += 1


def generate_certificate_for_pelatihan(
    db: Session,
    id_pelatihan: int,
    payload: Optional[Dict[str, Any]] = None,
    current_user: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Menghasilkan PDF + QR Verifikasi Resmi untuk record Pelatihan Internal (Non-Expired)."""
    from models import Dokumen

    data = payload or {}
    pel = db.query(Pelatihan).filter(Pelatihan.id_pelatihan == int(id_pelatihan), Pelatihan.deleted_at.is_(None)).first()
    if not pel:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Data pelatihan tidak ditemukan.")
    peg = pel.pegawai or db.query(Pegawai).filter_by(id_pegawai=pel.id_pegawai).first()
    if not peg:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pegawai pemilik pelatihan tidak ditemukan.")

    tgl_terbit = _parse_date(data.get("tgl_terbit")) or pel.tgl_selesai or pel.tgl_mulai or today_wib()
    nomor = (data.get("nomor_sertifikat") or pel.nomor_sertifikat or "").strip()
    if not nomor:
        nomor = auto_generate_nomor_pelatihan(db, tgl_terbit)
    elif not _ensure_unique_nomor_sertifikat(db, nomor, exclude_pelatihan_id=pel.id_pelatihan):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Nomor sertifikat '{nomor}' sudah dipakai pada data sertifikat lain.",
        )

    qr_token = pel.qr_token or generate_qr_token()
    id_template_val = _resolve_template_id(db, data.get("id_template") if "id_template" in data else pel.id_template)
    eff_ttd_id = (
        _validate_signature_doc_id(db, data.get("id_dokumen_ttd"))
        if "id_dokumen_ttd" in data
        else getattr(pel, "id_dokumen_ttd", None)
    )
    kota_terbit = (data.get("kota_terbit") or pel.kota_terbit or "Surabaya").strip()
    predikat = (data.get("predikat") or pel.predikat or "Lulus Kompeten").strip()
    if "nama_penandatangan" in data:
        nama_signer = str(data.get("nama_penandatangan") or "").strip()
        if not nama_signer:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Nama penandatangan wajib diisi.",
            )
    else:
        nama_signer = (pel.nama_penandatangan or "WILLY SISKA").strip()
    if "jabatan_penandatangan" in data:
        jabatan_signer = str(data.get("jabatan_penandatangan") or "").strip()
        if not jabatan_signer:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Jabatan penandatangan wajib diisi.",
            )
    else:
        jabatan_signer = (pel.jabatan_penandatangan or "Director Human Capital").strip()
    unit_signer = (data.get("unit_penandatangan") or pel.unit_penandatangan or "PT PLN Nusantara Power Services").strip()
    tgl_pelaksanaan = (
        (data.get("tgl_pelaksanaan") or "").strip()
        or _format_pelatihan_period(pel.tgl_mulai, pel.tgl_selesai, pel.tahun_pelaksanaan)
    )
    include_instansi = bool(data.get("include_instansi", False))
    raw_instansi = str(data.get("instansi") or "").strip()
    if include_instansi:
        instansi_label = raw_instansi or (
            f"PT PLN Nusantara Power Services · {peg.unit_kerja}" if peg.unit_kerja else "PT PLN Nusantara Power Services"
        )
    else:
        instansi_label = ""

    pdf_data = {
        "nomor_sertifikat": nomor,
        "nama_peserta": peg.nama_lengkap,
        "nid": peg.nid,
        "instansi": instansi_label,
        "judul_pelatihan": pel.judul_pelatihan,
        "divisi_penyelenggara": "Training & Development Centre (TDC)",
        "penyelenggara": pel.penyelenggara or "PT PLN Nusantara Power Services",
        "tgl_pelaksanaan": tgl_pelaksanaan,
        "tgl_terbit": tgl_terbit,
        "kota_terbit": kota_terbit,
        "nama_penandatangan": nama_signer,
        "jabatan_penandatangan": jabatan_signer,
        "unit_penandatangan": unit_signer,
        "id_template": id_template_val,
        "id_dokumen_ttd": eff_ttd_id,
        "qr_token": qr_token,
        "base_url": data.get("base_url"),
        "include_competencies": bool(data.get("include_competencies", True)),
    }
    raw_pdf = generate_certificate_pdf(pdf_data, db=db)

    from services.pdf_storage_service import build_download_filename
    file_name = build_download_filename(peg.nid, peg.nama_lengkap, pel.judul_pelatihan)
    uploader_id = current_user.get("id_user") if current_user else None

    updated_doc = (
        update_dokumen_bytes(db, pel.id_dokumen, raw_pdf, file_name=file_name, uploaded_by=uploader_id)
        if pel.id_dokumen
        else None
    )
    if updated_doc is None:
        doc_row, _ = create_dokumen(
            db=db, kategori="pelatihan", ref_id=pel.id_pelatihan, id_pegawai=peg.id_pegawai,
            file_name=file_name, raw=raw_pdf, uploaded_by=uploader_id, optimize=False,
        )
        pel.id_dokumen = doc_row.id_dokumen

    pel.qr_token = qr_token
    pel.nomor_sertifikat = nomor
    pel.kota_terbit = kota_terbit
    pel.predikat = predikat
    pel.nama_penandatangan = nama_signer
    pel.jabatan_penandatangan = jabatan_signer
    pel.unit_penandatangan = unit_signer
    pel.id_template = id_template_val if (id_template_val and id_template_val > 0) else None
    pel.id_dokumen_ttd = eff_ttd_id
    pel.is_non_expired = 1
    pel.file_sertifikat_path = f"/api/pelatihan/{pel.id_pelatihan}/download-pdf"

    db.commit()
    db.refresh(pel)

    _record_ext_audit(
        db,
        current_user,
        "GENERATE_CERT_PELATIHAN",
        "pelatihan",
        str(pel.id_pelatihan),
        f"Generate sertifikat pelatihan internal {nomor} ({peg.nid} - {peg.nama_lengkap})",
    )

    return pel.to_dict()


def create_internal_pelatihan_with_certificate(
    db: Session,
    payload: Dict[str, Any],
    current_user: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Membuat atau memperbarui record Pelatihan Pegawai PLN NPS + Generate PDF & QR sekaligus."""
    peg = None
    if payload.get("id_pegawai"):
        peg = db.query(Pegawai).filter_by(id_pegawai=int(payload["id_pegawai"])).first()
    if not peg and payload.get("nid"):
        peg = db.query(Pegawai).filter(Pegawai.nid == str(payload["nid"]).strip().upper()).first()
    if not peg:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Pegawai tidak ditemukan. Pilih pegawai berdasarkan NID atau Nama yang terdaftar.",
        )

    judul = (payload.get("judul_pelatihan") or "").strip()
    if not judul:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Judul pelatihan wajib diisi.")

    tgl_mulai = _parse_date(payload.get("tgl_mulai"))
    tgl_selesai = _parse_date(payload.get("tgl_selesai"))
    if not tgl_mulai and not tgl_selesai and payload.get("tgl_pelaksanaan"):
        parsed_m, parsed_s = _parse_date_range_text(payload.get("tgl_pelaksanaan"))
        tgl_mulai = parsed_m or tgl_mulai
        tgl_selesai = parsed_s or tgl_selesai
    tgl_terbit = _parse_date(payload.get("tgl_terbit")) or tgl_selesai or tgl_mulai or today_wib()
    tahun_val = payload.get("tahun_pelaksanaan")
    tahun = int(tahun_val) if tahun_val and str(tahun_val).isdigit() else (tgl_selesai or tgl_mulai or tgl_terbit).year
    penyelenggara = (payload.get("penyelenggara") or "PT PLN Nusantara Power Services (TDC)").strip()

    existing = (
        db.query(Pelatihan)
        .filter_by(id_pegawai=peg.id_pegawai, judul_pelatihan=judul, tahun_pelaksanaan=tahun)
        .first()
    )
    if existing:
        if tgl_mulai:
            existing.tgl_mulai = tgl_mulai
        if tgl_selesai:
            existing.tgl_selesai = tgl_selesai
        if penyelenggara:
            existing.penyelenggara = penyelenggara
        db.flush()
        pel = existing
    else:
        pel = Pelatihan(
            id_pegawai=peg.id_pegawai,
            judul_pelatihan=judul,
            penyelenggara=penyelenggara,
            tahun_pelaksanaan=tahun,
            tgl_mulai=tgl_mulai or tgl_terbit,
            tgl_selesai=tgl_selesai or tgl_terbit,
            is_non_expired=1,
        )
        db.add(pel)
        db.flush()

    return generate_certificate_for_pelatihan(db, pel.id_pelatihan, payload, current_user=current_user)


def bulk_create_internal_pelatihan_certificates(
    db: Session,
    rows: List[Dict[str, Any]],
    default_meta: Dict[str, Any],
    current_user: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Memproses pembuatan sertifikat pelatihan internal massal berbasis NID pegawai."""
    if not rows:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Tidak ada baris data peserta pelatihan.")

    created_items = []
    errors = []
    for idx, row in enumerate(rows, start=1):
        try:
            nid = (row.get("nid") or "").strip()
            id_peg = row.get("id_pegawai")
            if not nid and not id_peg:
                errors.append(f"Baris #{idx}: NID pegawai wajib diisi untuk mode Pelatihan Internal.")
                continue
            judul = (row.get("judul_pelatihan") or default_meta.get("judul_pelatihan") or "").strip()
            if not judul:
                errors.append(f"Baris #{idx}: Judul pelatihan kosong.")
                continue

            signer_nama_explicit = ("nama_penandatangan" in row) or ("nama_penandatangan" in default_meta)
            signer_jab_explicit = ("jabatan_penandatangan" in row) or ("jabatan_penandatangan" in default_meta)
            raw_nama_signer = str(row.get("nama_penandatangan") or "").strip() or str(default_meta.get("nama_penandatangan") or "").strip()
            raw_jab_signer = str(row.get("jabatan_penandatangan") or "").strip() or str(default_meta.get("jabatan_penandatangan") or "").strip()
            if signer_nama_explicit and not raw_nama_signer:
                errors.append(f"Baris #{idx}: Nama penandatangan wajib diisi.")
                continue
            if signer_jab_explicit and not raw_jab_signer:
                errors.append(f"Baris #{idx}: Jabatan penandatangan wajib diisi.")
                continue
            item_payload = {
                "id_pegawai": id_peg,
                "nid": nid,
                "judul_pelatihan": judul,
                "penyelenggara": row.get("penyelenggara") or default_meta.get("penyelenggara") or "PT PLN Nusantara Power Services (TDC)",
                "tgl_mulai": row.get("tgl_mulai") or default_meta.get("tgl_mulai"),
                "tgl_selesai": row.get("tgl_selesai") or default_meta.get("tgl_selesai"),
                "tgl_pelaksanaan": row.get("tgl_pelaksanaan") or default_meta.get("tgl_pelaksanaan") or "",
                "tgl_terbit": row.get("tgl_terbit") or default_meta.get("tgl_terbit"),
                "tahun_pelaksanaan": row.get("tahun_pelaksanaan") or default_meta.get("tahun_pelaksanaan"),
                "kota_terbit": row.get("kota_terbit") or default_meta.get("kota_terbit") or "Surabaya",
                "predikat": row.get("predikat") or default_meta.get("predikat") or "Lulus Kompeten",
                "nomor_sertifikat": row.get("nomor_sertifikat") or "",
                "nama_penandatangan": raw_nama_signer or "WILLY SISKA",
                "jabatan_penandatangan": raw_jab_signer or "Director Human Capital",
                "unit_penandatangan": row.get("unit_penandatangan") or default_meta.get("unit_penandatangan") or "PT PLN Nusantara Power Services",
                "id_template": row.get("id_template") if row.get("id_template") not in (None, "") else default_meta.get("id_template"),
                "id_dokumen_ttd": row.get("id_dokumen_ttd") if row.get("id_dokumen_ttd") not in (None, "") else default_meta.get("id_dokumen_ttd"),
                "include_instansi": bool(row.get("include_instansi", default_meta.get("include_instansi", False))),
                "instansi": str(row.get("instansi") or default_meta.get("instansi") or "").strip(),
                "base_url": default_meta.get("base_url"),
            }
            created_items.append(create_internal_pelatihan_with_certificate(db, item_payload, current_user=current_user))
        except HTTPException as he:
            db.rollback()
            errors.append(f"Baris #{idx}: {he.detail}")
        except IntegrityError:
            db.rollback()
            errors.append(f"Baris #{idx}: Data duplikat atau pelanggaran integritas pelatihan.")
        except Exception as exc:
            db.rollback()
            errors.append(f"Baris #{idx}: {str(exc)}")

    return {
        "total_diproses": len(rows),
        "total_berhasil": len(created_items),
        "total_gagal": len(errors),
        "items": created_items,
        "errors": errors,
    }


def set_certificate_revocation(
    db: Session,
    item_id: int,
    revoked: bool,
    reason: str = "",
    category: str = "EKSTERNAL",
    current_user: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Mencabut atau memulihkan status keaslian sertifikat pada portal QR (soft-revocation)."""
    cat = (category or "EKSTERNAL").upper()
    if cat == "INTERNAL_PELATIHAN":
        row = db.query(Pelatihan).filter_by(id_pelatihan=int(item_id)).first()
        if not row:
            raise HTTPException(status_code=404, detail="Sertifikat pelatihan internal tidak ditemukan.")
        row.is_revoked = bool(revoked)
        db.commit()
        db.refresh(row)
        return row.to_dict()

    cert = (
        db.query(SertifikatEksternal)
        .filter(
            SertifikatEksternal.id_sertifikat_eksternal == int(item_id),
            SertifikatEksternal.deleted_at.is_(None),
        )
        .first()
    )
    if not cert:
        raise HTTPException(status_code=404, detail="Sertifikat eksternal tidak ditemukan.")
    cert.is_revoked = bool(revoked)
    cert.revoked_at = now_utc_naive() if revoked else None
    cert.revoked_reason = (reason or "").strip() if revoked else None
    db.commit()
    db.refresh(cert)
    action = "REVOKE" if revoked else "RESTORE"
    _record_ext_audit(
        db,
        current_user,
        action,
        "sertifikat_eksternal",
        str(item_id),
        f"{'Cabut' if revoked else 'Pulihkan'} sertifikat {cert.nomor_sertifikat}: {reason or '-'}",
    )
    return cert.to_dict()


def bulk_revoke_certificates(
    db: Session,
    ids: List[int],
    reason: str = "",
    current_user: Optional[Dict[str, Any]] = None,
    request: Any = None,
) -> Dict[str, Any]:
    """Cabut status keaslian (soft-revocation) banyak sertifikat eksternal sekaligus (Admin Only)."""
    clean_ids = sorted({int(x) for x in (ids or []) if isinstance(x, (int, str)) and str(x).isdigit() and int(x) > 0})
    if not clean_ids:
        raise HTTPException(status_code=400, detail="Pilih minimal satu sertifikat eksternal untuk di-revoke.")
    if len(clean_ids) > 200:
        raise HTTPException(status_code=400, detail="Maksimal 200 sertifikat per aksi massal.")

    clean_reason = (reason or "").strip() or "Dicabut massal oleh administrator TDC"
    certs = (
        db.query(SertifikatEksternal)
        .filter(
            SertifikatEksternal.id_sertifikat_eksternal.in_(clean_ids),
            SertifikatEksternal.deleted_at.is_(None),
        )
        .all()
    )
    now_ts = now_utc_naive()
    revoked_count = 0
    skipped_count = 0
    for cert in certs:
        if cert.is_revoked:
            skipped_count += 1
            continue
        cert.is_revoked = True
        cert.revoked_at = now_ts
        cert.revoked_reason = clean_reason
        revoked_count += 1

    not_found_count = max(0, len(clean_ids) - len(certs))
    record_audit(
        aksi="BULK_REVOKE_EXTERNAL",
        entitas="sertifikat_eksternal",
        entitas_id=",".join(str(x) for x in clean_ids[:20]),
        rincian=(
            f"Revoke massal sertifikat eksternal: {revoked_count} dicabut, "
            f"{skipped_count} sudah berstatus dicabut, {not_found_count} tidak ditemukan. Alasan: {clean_reason}"
        ),
        user=current_user,
        request=request,
        db=db,
    )
    db.commit()
    return {
        "status": "ok",
        "revoked_count": revoked_count,
        "skipped_count": skipped_count,
        "not_found_count": not_found_count,
        "message": f"{revoked_count} sertifikat eksternal berhasil dicabut"
        + (f" ({skipped_count} sudah dicabut sebelumnya)." if skipped_count else "."),
    }


def bulk_delete_certificates(
    db: Session,
    ids: List[int],
    current_user: Optional[Dict[str, Any]] = None,
    request: Any = None,
) -> Dict[str, Any]:
    """Soft-delete banyak sertifikat eksternal sekaligus (Admin Only, menjaga jejak audit)."""
    clean_ids = sorted({int(x) for x in (ids or []) if isinstance(x, (int, str)) and str(x).isdigit() and int(x) > 0})
    if not clean_ids:
        raise HTTPException(status_code=400, detail="Pilih minimal satu sertifikat eksternal untuk dihapus.")
    if len(clean_ids) > 200:
        raise HTTPException(status_code=400, detail="Maksimal 200 sertifikat per aksi massal.")

    certs = (
        db.query(SertifikatEksternal)
        .filter(
            SertifikatEksternal.id_sertifikat_eksternal.in_(clean_ids),
            SertifikatEksternal.deleted_at.is_(None),
        )
        .all()
    )
    now_ts = now_utc_naive()
    for cert in certs:
        cert.deleted_at = now_ts

    deleted_count = len(certs)
    not_found_count = max(0, len(clean_ids) - deleted_count)
    record_audit(
        aksi="BULK_DELETE_EXTERNAL",
        entitas="sertifikat_eksternal",
        entitas_id=",".join(str(x) for x in clean_ids[:20]),
        rincian=(
            f"Hapus massal (soft-delete) sertifikat eksternal: {deleted_count} dihapus, "
            f"{not_found_count} tidak ditemukan."
        ),
        user=current_user,
        request=request,
        db=db,
    )
    db.commit()
    return {
        "status": "ok",
        "deleted_count": deleted_count,
        "not_found_count": not_found_count,
        "message": f"{deleted_count} sertifikat eksternal berhasil dihapus.",
    }


_SPREADSHEET_FIELD_ALIASES: Dict[str, Tuple[str, ...]] = {
    "nama_peserta": ("nama_peserta", "nama_lengkap", "nama", "peserta", "nama_pegawai", "participant_name", "full_name"),
    "nid": ("nid", "nip", "id_pegawai", "nomor_induk"),
    "instansi": ("instansi", "perusahaan", "institusi", "lembaga", "company", "organization", "asal_instansi", "unit_kerja"),
    "email": ("email", "email_peserta", "surel"),
    "no_telepon": ("no_telepon", "telepon", "hp", "no_hp", "no_telp", "phone"),
    "judul_pelatihan": ("judul_pelatihan", "pelatihan", "training_title", "nama_pelatihan", "program_pelatihan"),
    "tgl_pelaksanaan": ("tgl_pelaksanaan", "pelaksanaan", "held_on", "tanggal_pelaksanaan", "tanggal_pelatihan", "jadwal_pelaksanaan"),
    "tgl_terbit": ("tgl_terbit", "tanggal_terbit", "date", "issued_date"),
    "tgl_mulai": ("tgl_mulai", "tanggal_mulai", "start_date"),
    "tgl_selesai": ("tgl_selesai", "tanggal_selesai", "end_date"),
    "tahun_pelaksanaan": ("tahun_pelaksanaan", "tahun"),
    "nomor_sertifikat": ("nomor_sertifikat", "no_sertifikat", "nomor", "certificate_number"),
    "predikat": ("predikat", "grade", "kelulusan"),
    "masa_berlaku_tahun": ("masa_berlaku_tahun", "masa_berlaku", "validity_years"),
    "kota_terbit": ("kota_terbit", "kota"),
}


def _clean_spreadsheet_header_key(raw_header: Any) -> str:
    """Membersihkan suffix [WAJIB]/[OPSIONAL...]/(*) pada header spreadsheet menjadi kunci snake_case."""
    txt = str(raw_header or "").strip()
    txt = re.sub(r"\[[^\]]*\]", " ", txt)
    txt = re.sub(r"\([^)]*\b(?:wajib|opsional|optional|required)\b[^)]*\)", " ", txt, flags=re.IGNORECASE)
    txt = txt.replace("*", " ")
    txt = re.sub(r"[^a-zA-Z0-9]+", "_", txt).strip("_").lower()
    return txt


def parse_participant_file_detailed(file_bytes: bytes, filename: str) -> Dict[str, Any]:
    """Parse CSV atau XLSX peserta beserta header asli, raw_rows, dan suggested_mapping untuk pemetaan kolom kustom."""
    try:
        detected_kind = validate_spreadsheet_bytes(
            file_bytes,
            filename=filename,
            allowed_kinds=("xlsx", "xls", "csv"),
        )
    except Exception as exc:
        raise_http_for_upload_error(exc)

    if detected_kind == "xls":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Format Excel biner lawas (.xls / Excel 97–2003) tidak didukung demi keamanan. Silakan simpan ulang sebagai .xlsx (Excel Workbook) atau unduh Template Excel (.xlsx) resmi.",
        )

    orig_headers: List[str] = []
    raw_rows: List[Dict[str, str]] = []
    clean_rows: List[Dict[str, str]] = []
    max_rows = 5000

    def _dedup_headers(raw_hdrs: List[str]) -> List[str]:
        seen: Dict[str, int] = {}
        out_hdrs: List[str] = []
        for idx, h in enumerate(raw_hdrs):
            base = str(h or "").strip() or f"Kolom_{idx + 1}"
            cnt = seen.get(base, 0)
            seen[base] = cnt + 1
            out_hdrs.append(base if cnt == 0 else f"{base} ({cnt + 1})")
        return out_hdrs

    if detected_kind == "csv":
        text = file_bytes.decode("utf-8-sig", errors="ignore")
        lines = text.splitlines()
        first_line = lines[0] if lines else ""
        delim = ";" if ";" in first_line and first_line.count(";") > first_line.count(",") else ","
        csv_reader = csv.reader(io.StringIO(text), delimiter=delim)
        all_csv_rows = list(csv_reader)
        if not all_csv_rows:
            return {"headers": [], "raw_rows": [], "suggested_mapping": {}, "rows": []}
        orig_headers = _dedup_headers([str(h or "").strip() for h in all_csv_rows[0]])
        clean_keys = [_clean_spreadsheet_header_key(h) or f"col_{i}" for i, h in enumerate(orig_headers)]
        for val_row in all_csv_rows[1:]:
            if not any(str(v or "").strip() for v in val_row):
                continue
            r_raw: Dict[str, str] = {}
            r_clean: Dict[str, str] = {}
            for i, orig_h in enumerate(orig_headers):
                val = val_row[i] if i < len(val_row) else ""
                sval = str(val).strip() if val is not None else ""
                r_raw[orig_h] = sval
                ck = clean_keys[i]
                if ck and (ck not in r_clean or not r_clean[ck]):
                    r_clean[ck] = sval
            if any(r_raw.values()):
                raw_rows.append(r_raw)
                clean_rows.append(r_clean)
            if len(raw_rows) >= max_rows:
                break
    elif detected_kind == "xlsx":
        import openpyxl

        wb = openpyxl.load_workbook(io.BytesIO(file_bytes), data_only=True, read_only=True)
        try:
            sheet = wb["Template Peserta"] if "Template Peserta" in wb.sheetnames else wb.active
            all_rows = []
            for val_row in sheet.iter_rows(values_only=True):
                all_rows.append(val_row)
                if len(all_rows) >= max_rows + 5:
                    break
        finally:
            wb.close()
        if not all_rows:
            return {"headers": [], "raw_rows": [], "suggested_mapping": {}, "rows": []}
        orig_headers = _dedup_headers([str(h).strip() if h is not None else "" for h in all_rows[0]])
        clean_keys = [_clean_spreadsheet_header_key(h) or f"col_{i}" for i, h in enumerate(orig_headers)]
        for val_row in all_rows[1:]:
            if not any(v is not None and str(v).strip() != "" for v in val_row):
                continue
            r_raw = {}
            r_clean = {}
            for i, orig_h in enumerate(orig_headers):
                val = val_row[i] if i < len(val_row) else None
                if isinstance(val, datetime):
                    sval = val.date().isoformat()
                elif isinstance(val, date):
                    sval = val.isoformat()
                else:
                    sval = str(val).strip() if val is not None else ""
                r_raw[orig_h] = sval
                ck = clean_keys[i]
                if ck and (ck not in r_clean or not r_clean[ck]):
                    r_clean[ck] = sval
            if any(r_raw.values()):
                raw_rows.append(r_raw)
                clean_rows.append(r_clean)
            if len(raw_rows) >= max_rows:
                break
    else:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Hanya format file .CSV atau .XLSX yang didukung.",
        )

    # Susun suggested_mapping dari header asli file ke field sistem
    header_clean_pairs = [(h, _clean_spreadsheet_header_key(h)) for h in orig_headers]
    suggested_mapping: Dict[str, str] = {}
    for target_field, aliases in _SPREADSHEET_FIELD_ALIASES.items():
        matched_header = ""
        for orig_h, ck in header_clean_pairs:
            if ck in aliases:
                matched_header = orig_h
                break
        suggested_mapping[target_field] = matched_header

    # Normalisasi baris untuk kompatibilitas langsung
    normalized = []
    for r in clean_rows:
        def _pick(field_name: str, default_val: str = "") -> str:
            for alias in _SPREADSHEET_FIELD_ALIASES.get(field_name, (field_name,)):
                val = r.get(alias)
                if val is not None and str(val).strip() != "":
                    return str(val).strip()
            return default_val

        nama = _pick("nama_peserta")
        nid = _pick("nid")
        instansi = _pick("instansi")
        email = _pick("email")
        no_telp = _pick("no_telepon")
        judul = _pick("judul_pelatihan")
        tgl_pelaksanaan = _pick("tgl_pelaksanaan")
        tgl_terbit = _pick("tgl_terbit")
        tgl_mulai = _pick("tgl_mulai")
        tgl_selesai = _pick("tgl_selesai")
        tahun_pel = _pick("tahun_pelaksanaan")
        nomor = _pick("nomor_sertifikat")
        predikat = _pick("predikat", "Lulus Kompeten")
        masa = _pick("masa_berlaku_tahun", "0")
        kota_terbit = _pick("kota_terbit")

        if nama or nid:
            row_out: Dict[str, Any] = {
                "nama_peserta": nama,
                "nid": str(nid).strip(),
                "instansi": instansi,
                "email": email,
                "no_telepon": no_telp,
                "judul_pelatihan": judul,
                "tgl_pelaksanaan": tgl_pelaksanaan,
                "tgl_terbit": tgl_terbit,
                "nomor_sertifikat": nomor,
                "predikat": predikat,
                "masa_berlaku_tahun": int(masa) if str(masa).isdigit() else 0,
            }
            if tgl_mulai:
                row_out["tgl_mulai"] = tgl_mulai
            if tgl_selesai:
                row_out["tgl_selesai"] = tgl_selesai
            if tahun_pel:
                row_out["tahun_pelaksanaan"] = tahun_pel
            if kota_terbit:
                row_out["kota_terbit"] = kota_terbit
            normalized.append(row_out)

    return {
        "headers": orig_headers,
        "raw_rows": raw_rows,
        "suggested_mapping": suggested_mapping,
        "rows": normalized,
    }


def parse_participant_file(file_bytes: bytes, filename: str) -> List[Dict[str, Any]]:
    """Parse CSV atau Excel (backward-compatible wrapper mengembalikan list rows ternormalisasi)."""
    return parse_participant_file_detailed(file_bytes, filename)["rows"]


def generate_participant_excel_template(kategori: str = "EKSTERNAL") -> bytes:
    """Menghasilkan template Excel (.xlsx) 2 sheet dengan penanda kolom [WAJIB] vs [OPSIONAL] & Panduan Pengisian."""
    import openpyxl
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    kat = str(kategori or "EKSTERNAL").strip().upper()
    is_internal = kat == "INTERNAL_PELATIHAN"

    wb = openpyxl.Workbook(write_only=True)
    ws = wb.create_sheet(title="Template Peserta")
    ws_guide = wb.create_sheet(title="Panduan Pengisian")

    fill_req = PatternFill(start_color="072440", end_color="072440", fill_type="solid")
    font_req = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    fill_opt = PatternFill(start_color="DBEAFE", end_color="DBEAFE", fill_type="solid")
    font_opt = Font(name="Calibri", size=11, bold=True, color="0F172A")
    align_hdr = Alignment(horizontal="center", vertical="center", wrap_text=True)

    if is_internal:
        cols = [
            ("nid [WAJIB]", True, 18),
            ("nama_peserta [OPSIONAL - otomatis dari master pegawai]", False, 30),
            ("judul_pelatihan [OPSIONAL - wajib jika Default Form kosong]", False, 42),
            ("tgl_mulai [OPSIONAL]", False, 16),
            ("tgl_selesai [OPSIONAL]", False, 16),
            ("tgl_pelaksanaan [OPSIONAL]", False, 22),
            ("tgl_terbit [OPSIONAL]", False, 16),
            ("tahun_pelaksanaan [OPSIONAL]", False, 18),
            ("nomor_sertifikat [OPSIONAL]", False, 24),
            ("predikat [OPSIONAL]", False, 22),
        ]
        sample_rows = [
            ["8810001A", "Contoh Pegawai Pertama", "Boiler Operations Optimization", "2026-05-04", "2026-05-07", "4–7 Mei 2026", "2026-05-07", "2026", "", "Lulus Kompeten"],
            ["9510004D", "", "Sertifikasi K3 Listrik Tegangan Tinggi", "2026-06-10", "2026-06-12", "10–12 Juni 2026", "2026-06-12", "2026", "", "Sangat Baik (Distinction)"],
            ["8816073TN", "Aguslim Putra", "", "", "", "14–16 Juli 2026", "2026-07-16", "2026", "", "Lulus Kompeten"],
        ]
        guide_rows = [
            ["nid", "WAJIB", "8810001A", "NID pegawai PLN NPS terdaftar di Data Pegawai."],
            ["nama_peserta", "OPSIONAL", "Contoh Pegawai", "Boleh dikosongkan; sistem otomatis memakai nama dari master pegawai berdasarkan NID."],
            ["judul_pelatihan", "OPSIONAL*", "Boiler Operations", "Wajib diisi di file ATAU pada kolom Judul Pelatihan (Default) di form web."],
            ["tgl_mulai / tgl_selesai", "OPSIONAL", "2026-05-04", "Format tanggal ISO YYYY-MM-DD."],
            ["tgl_pelaksanaan", "OPSIONAL", "4–7 Mei 2026", "Teks rentang pelaksanaan yang tercetak di sertifikat (Held on : ...)."],
            ["tgl_terbit", "OPSIONAL", "2026-05-07", "Format YYYY-MM-DD; bila kosong mengikuti Default Form."],
            ["tahun_pelaksanaan", "OPSIONAL", "2026", "Tahun angka 4 digit; otomatis diturunkan dari tanggal jika kosong."],
            ["nomor_sertifikat", "OPSIONAL", "001/TDC-LAT/PLN-NPS/V/2026", "Kosongkan untuk penomoran otomatis unik oleh sistem."],
            ["predikat", "OPSIONAL", "Lulus Kompeten", "Default: Lulus Kompeten."],
        ]
    else:
        cols = [
            ("nama_peserta [WAJIB]", True, 28),
            ("judul_pelatihan [OPSIONAL - wajib jika Default Form kosong]", False, 42),
            ("instansi [OPSIONAL]", False, 28),
            ("nid [OPSIONAL]", False, 16),
            ("nomor_sertifikat [OPSIONAL]", False, 24),
            ("tgl_pelaksanaan [OPSIONAL]", False, 22),
            ("tgl_terbit [OPSIONAL]", False, 16),
            ("masa_berlaku_tahun [OPSIONAL]", False, 20),
            ("predikat [OPSIONAL]", False, 22),
            ("email [OPSIONAL]", False, 28),
            ("no_telepon [OPSIONAL]", False, 18),
        ]
        sample_rows = [
            ["AGUSLIM PUTRA", "ULTRA-SUPERCRITICAL (USC) BOILER SIMULATOR TRAINING", "PT Petrokimia Gresik", "12345678", "", "4–7 Mei 2026", "2026-05-07", "0", "Lulus Kompeten", "aguslim@petrokimia.co.id", "081234567890"],
            ["DWI HANDOKO", "ULTRA-SUPERCRITICAL (USC) BOILER SIMULATOR TRAINING", "", "", "", "4–7 Mei 2026", "2026-05-07", "0", "Sangat Baik (Distinction)", "dwi.handoko@ui.ac.id", "081398765432"],
            ["SITI NURHALIZA", "Sertifikasi Pengoperasian Generator & Turbin", "PT Pupuk Indonesia", "87654321", "", "10–14 Mei 2026", "2026-05-14", "3", "Lulus Kompeten", "siti.n@pupuk-indonesia.co.id", "081288889999"],
        ]
        guide_rows = [
            ["nama_peserta", "WAJIB", "AGUSLIM PUTRA", "Nama lengkap peserta yang tercetak besar pada sertifikat."],
            ["judul_pelatihan", "OPSIONAL*", "USC Boiler Training", "Wajib diisi di file ATAU pada kolom Judul Pelatihan (Default) di form web."],
            ["instansi", "OPSIONAL", "PT Petrokimia Gresik", "Nama instansi/perusahaan peserta. Jika kosong dan Default Form kosong, baris instansi tidak dicetak di PDF."],
            ["nid", "OPSIONAL", "12345678", "Nomor Induk jika peserta memiliki NID/NIP; kosongkan untuk peserta umum."],
            ["nomor_sertifikat", "OPSIONAL", "273/TDC/PLN-NPS/V/2026", "Kosongkan agar sistem men-generate nomor unik otomatis."],
            ["tgl_pelaksanaan", "OPSIONAL", "4–7 Mei 2026", "Teks rentang pelaksanaan yang tercetak pada baris Held on : ..."],
            ["tgl_terbit", "OPSIONAL", "2026-05-07", "Format wajib YYYY-MM-DD (Tahun-Bulan-Tanggal). Kosong = mengikuti Default Form."],
            ["masa_berlaku_tahun", "OPSIONAL", "0", "Isi angka 0 (Selamanya), 1, 2, 3, atau 5 tahun."],
            ["predikat", "OPSIONAL", "Lulus Kompeten", "Predikat kelulusan peserta."],
            ["email / no_telepon", "OPSIONAL", "nama@domain.co.id", "Kontak peserta untuk arsip administrasi."],
        ]

    for col_idx, (_, _, width) in enumerate(cols, start=1):
        ws.column_dimensions[get_column_letter(col_idx)].width = width

    ws.append([
        make_write_only_cell(
            ws,
            title,
            font=font_req if is_req else font_opt,
            fill=fill_req if is_req else fill_opt,
            alignment=align_hdr,
        )
        for title, is_req, _ in cols
    ])

    for srow in sample_rows:
        ws.append(sanitize_spreadsheet_row(srow))

    guide_widths = [24, 14, 28, 68]
    for col_idx, w in enumerate(guide_widths, start=1):
        ws_guide.column_dimensions[get_column_letter(col_idx)].width = w

    ws_guide.append([
        make_write_only_cell(ws_guide, h, font=font_req, fill=fill_req, alignment=align_hdr)
        for h in ("Nama Kolom", "Status", "Format & Contoh", "Aturan & Keterangan Pengisian")
    ])
    for grow in guide_rows:
        ws_guide.append(sanitize_spreadsheet_row(grow))
    ws_guide.append(sanitize_spreadsheet_row([
        "Catatan Mapping Kustom",
        "INFO",
        "Upload Massal Web",
        "Anda tetap dapat mengunggah file Excel (.xlsx) atau CSV dengan urutan/nama kolom berbeda lalu memetakannya lewat panel Pemetaan Kolom.",
    ]))

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def generate_csv_template() -> str:
    """Menghasilkan teks CSV template baku peserta eksternal (termasuk kolom NID opsional)."""
    output = io.StringIO()
    writer = csv.writer(output, delimiter=",")
    writer.writerow([
        "nama_peserta", "nid", "instansi", "email", "no_telepon",
        "judul_pelatihan", "tgl_pelaksanaan", "tgl_terbit", "masa_berlaku_tahun", "predikat"
    ])
    writer.writerow(sanitize_spreadsheet_row([
        "AGUSLIM PUTRA", "12345678", "PT Petrokimia Gresik", "aguslim@petrokimia.co.id", "081234567890",
        "ULTRA-SUPERCRITICAL (USC)BOILER SIMULATOR TRAINING", "4–7 Mei 2026", "2026-05-07", "0", "Lulus Kompeten"
    ]))
    writer.writerow(sanitize_spreadsheet_row([
        "DWI HANDOKO", "", "Universitas Indonesia", "dwi.handoko@ui.ac.id", "081398765432",
        "ULTRA-SUPERCRITICAL (USC)BOILER SIMULATOR TRAINING", "4–7 Mei 2026", "2026-05-07", "0", "Sangat Baik (Distinction)"
    ]))
    writer.writerow(sanitize_spreadsheet_row([
        "SITI NURHALIZA", "87654321", "PT Pupuk Indonesia", "siti.n@pupuk-indonesia.co.id", "081288889999",
        "Sertifikasi Pengoperasian Generator & Turbin", "10–14 Mei 2026", "2026-05-14", "3", "Lulus Kompeten"
    ]))
    return output.getvalue()


def _pdf_has_mismatched_qr_origin(raw_pdf: bytes, canon_url: str) -> bool:
    """True bila link QR verifikasi di dalam PDF masih mengarah ke origin lama/lokal."""
    from urllib.parse import urlparse

    canon = urlparse((canon_url or "").strip())
    canon_host = (canon.hostname or "").lower()
    if canon.scheme not in ("http", "https") or not canon.netloc:
        return False
    if canon_host in ("localhost", "127.0.0.1", "::1", "0.0.0.0"):
        return False
    canon_origin = f"{canon.scheme.lower()}://{canon.netloc.lower()}"

    d_tmp = pymupdf.open(stream=raw_pdf, filetype="pdf")
    try:
        for page in d_tmp:
            for lnk in page.get_links():
                uri = str(lnk.get("uri") or "").strip()
                if not uri:
                    continue
                uri_low = uri.lower()
                if "localhost" in uri_low or "127.0.0.1" in uri_low:
                    return True
                if "/verify/cert/" in uri_low:
                    parsed = urlparse(uri)
                    uri_origin = f"{parsed.scheme.lower()}://{parsed.netloc.lower()}"
                    if uri_origin != canon_origin:
                        return True
    finally:
        d_tmp.close()
    return False


def ensure_all_certificates_have_qr_tokens(db: Session, base_url: Optional[str] = None) -> int:
    """
    Memastikan seluruh sertifikat eksternal yang sudah tersimpan di database
    memiliki qr_token acak dan PDF telah diregenerasi dengan menyertakan QR Code verifikasi
    pada origin kanonik (`PUBLIC_BASE_URL` / `APP_BASE_URL`).
    """
    import hashlib
    from models import Dokumen

    certs = (
        db.query(SertifikatEksternal)
        .filter(
            SertifikatEksternal.deleted_at.is_(None),
            or_(
                SertifikatEksternal.source_origin.is_(None),
                SertifikatEksternal.source_origin == "STUDIO_EKSTERNAL",
            ),
        )
        .all()
    )
    canon_url = get_verification_url("check", base_url=base_url)
    count = 0
    for cert in certs:
        needs_update = False
        if not cert.qr_token:
            cert.qr_token = generate_qr_token()
            needs_update = True

        doc_large = False
        doc_has_stale_qr = False
        if cert.id_dokumen:
            doc_check = db.query(Dokumen).filter_by(id_dokumen=cert.id_dokumen).first()
            if doc_check:
                if doc_check.ukuran and doc_check.ukuran > MAX_CERTIFICATE_PDF_BYTES:
                    doc_large = True
                try:
                    loaded_doc = read_dokumen(db, cert.id_dokumen)
                    raw_existing = (loaded_doc or {}).get("bytes")
                    if raw_existing and _pdf_has_mismatched_qr_origin(raw_existing, canon_url):
                        doc_has_stale_qr = True
                except Exception:
                    pass

        if needs_update or not cert.id_dokumen or doc_large or doc_has_stale_qr:
            try:
                pdf_data = {
                    "nomor_sertifikat": cert.nomor_sertifikat,
                    "nama_peserta": cert.nama_peserta,
                    "nid": cert.nid,
                    "instansi": cert.instansi,
                    "judul_pelatihan": cert.judul_pelatihan,
                    "tgl_pelaksanaan": cert.tgl_pelaksanaan,
                    "tgl_terbit": cert.tgl_terbit,
                    "kota_terbit": cert.kota_terbit,
                    "nama_penandatangan": cert.nama_penandatangan,
                    "jabatan_penandatangan": cert.jabatan_penandatangan,
                    "unit_penandatangan": cert.unit_penandatangan,
                    "id_template": cert.id_template,
                    "id_dokumen_ttd": getattr(cert, "id_dokumen_ttd", None),
                    "qr_token": cert.qr_token,
                    "base_url": base_url,
                }
                raw_pdf = generate_certificate_pdf(pdf_data, db=db)
                if cert.id_dokumen and update_dokumen_bytes(db, cert.id_dokumen, raw_pdf) is not None:
                    pass
                else:
                    clean_nama = re.sub(r'[^a-zA-Z0-9]', '_', cert.nama_peserta)
                    clean_nomor = re.sub(r'[^a-zA-Z0-9]', '_', cert.nomor_sertifikat)
                    file_name = f"SERT_EKS_{clean_nama}_{clean_nomor}.pdf"
                    doc_row, _ = create_dokumen(
                        db=db,
                        kategori="sertifikat_eksternal",
                        ref_id=cert.id_sertifikat_eksternal,
                        id_pegawai=None,
                        file_name=file_name,
                        raw=raw_pdf,
                        uploaded_by=None,
                        optimize=False
                    )
                    cert.id_dokumen = doc_row.id_dokumen
                    cert.file_pdf_path = f"/api/sertifikat-eksternal/{cert.id_sertifikat_eksternal}/download-pdf"
                count += 1
            except Exception:
                pass
    db.commit()
    return count


def _find_cert_or_pelatihan_by_token(db: Session, token: str) -> Tuple[Optional[str], Optional[Any]]:
    """Mencari sertifikat publik berdasarkan qr_token pada SertifikatEksternal maupun Pelatihan internal."""
    clean_tok = str(token or "").strip()
    if not clean_tok:
        return None, None
    cert = (
        db.query(SertifikatEksternal)
        .filter(
            SertifikatEksternal.qr_token == clean_tok,
            SertifikatEksternal.deleted_at.is_(None),
        )
        .first()
    )
    if cert:
        return "EKSTERNAL", cert
    pel = db.query(Pelatihan).filter(Pelatihan.qr_token == clean_tok, Pelatihan.deleted_at.is_(None)).first()
    if pel:
        return "INTERNAL_PELATIHAN", pel
    return None, None


def get_certificate_verification_data(db: Session, token: str) -> Optional[Dict[str, Any]]:
    """Mengambil data sertifikat (Eksternal atau Pelatihan Internal) berdasarkan token QR untuk portal publik."""
    kind, obj = _find_cert_or_pelatihan_by_token(db, token)
    if not obj:
        return None

    today = today_wib()

    if kind == "INTERNAL_PELATIHAN":
        pel: Pelatihan = obj
        peg = pel.pegawai or db.query(Pegawai).filter_by(id_pegawai=pel.id_pegawai).first()
        is_rev = bool(pel.is_revoked)
        tgl_terbit_dt = pel.tgl_selesai or pel.tgl_mulai or (pel.created_at.date() if pel.created_at else today)
        tgl_terbit_str = _format_date_indonesia(tgl_terbit_dt) if tgl_terbit_dt else "-"
        tgl_pelaksanaan = _format_pelatihan_period(pel.tgl_mulai, pel.tgl_selesai, pel.tahun_pelaksanaan)
        unit_kerja = peg.unit_kerja if peg and peg.unit_kerja else ""
        instansi_lbl = f"PT PLN Nusantara Power Services · {unit_kerja}" if unit_kerja else "PT PLN Nusantara Power Services"

        if is_rev:
            masa_label, masa_class, masa_desc = "DICABUT / TIDAK BERLAKU", "expired", "Sertifikat ini telah dicabut oleh otoritas TDC."
        else:
            masa_label, masa_class, masa_desc = "NON-EXPIRED (INTERNAL)", "active", "Sertifikat pelatihan internal berlaku seumur hidup"

        return {
            "category": "INTERNAL_PELATIHAN",
            "category_label": "Sertifikat Pelatihan Internal · PLN NPS",
            "id_sertifikat_eksternal": None,
            "id_pelatihan": pel.id_pelatihan,
            "nomor_sertifikat": pel.nomor_sertifikat or f"PEL-{pel.id_pelatihan}",
            "nama_peserta": peg.nama_lengkap if peg else "Pegawai PLN NPS",
            "nid": "",
            "nid_masked": _mask_nid(peg.nid if peg else ""),
            "instansi": instansi_lbl,
            "judul_pelatihan": pel.judul_pelatihan,
            "penyelenggara": pel.penyelenggara or "PT PLN Nusantara Power Services",
            "divisi_penyelenggara": "Training & Development Centre (TDC)",
            "tgl_pelaksanaan": tgl_pelaksanaan,
            "tgl_terbit_str": tgl_terbit_str,
            "tgl_expired_str": "Berlaku Selamanya (Non-Expired)",
            "kota_terbit": pel.kota_terbit or "Surabaya",
            "durasi_tahun_str": "Pelatihan Internal (Non-Expired)",
            "masa_berlaku_label": masa_label,
            "masa_berlaku_class": masa_class,
            "masa_berlaku_desc": masa_desc,
            "predikat": pel.predikat or "Lulus Kompeten",
            "nama_penandatangan": pel.nama_penandatangan or "WILLY SISKA",
            "jabatan_penandatangan": pel.jabatan_penandatangan or "Director Human Capital",
            "unit_penandatangan": pel.unit_penandatangan or "PT PLN Nusantara Power Services",
            "qr_token": pel.qr_token,
            "has_pdf": bool(pel.id_dokumen or pel.file_sertifikat_path),
            "is_revoked": is_rev,
            "revoked_at": None,
            "revoked_reason": "Dicabut oleh administrator TDC." if is_rev else "",
        }

    cert: SertifikatEksternal = obj
    is_rev = bool(cert.is_revoked)
    masa_thn = int(cert.masa_berlaku_tahun or 0)
    if is_rev:
        masa_label = "DICABUT / TIDAK BERLAKU"
        masa_class = "expired"
        masa_desc = f"Sertifikat dicabut: {cert.revoked_reason}" if cert.revoked_reason else "Sertifikat ini telah dicabut oleh otoritas TDC."
        durasi_str = "Dicabut"
        tgl_exp_str = "Tidak Berlaku"
    elif masa_thn == 0 or cert.status_masa_berlaku == "ALWAYS_ACTIVE":
        masa_label = "BERLAKU SELAMANYA"
        masa_class = "active"
        masa_desc = "Sertifikat berlaku seumur hidup"
        durasi_str = "Berlaku Seumur Hidup"
        tgl_exp_str = "Berlaku Selamanya"
    else:
        if cert.tgl_expired:
            delta = (cert.tgl_expired - today).days
            tgl_exp_str = _format_date_indonesia(cert.tgl_expired)
            durasi_str = f"Masa Berlaku: {masa_thn} Tahun"
            if delta < 0:
                masa_label = "KEDALUWARSA"
                masa_class = "expired"
                masa_desc = f"Kedaluwarsa sejak {abs(delta)} hari yang lalu"
            elif delta <= 30:
                masa_label = "SEGERA BERAKHIR"
                masa_class = "warning"
                masa_desc = f"Masa berlaku tersisa {delta} hari"
            else:
                masa_label = "MASIH BERLAKU"
                masa_class = "active"
                masa_desc = f"Tersisa {delta} hari ({tgl_exp_str})"
        else:
            masa_label = "AKTIF"
            masa_class = "active"
            masa_desc = "Status sertifikat aktif"
            durasi_str = f"{masa_thn} Tahun"
            tgl_exp_str = "-"

    tgl_terbit_str = _format_date_indonesia(cert.tgl_terbit) if cert.tgl_terbit else "-"

    return {
        "category": "EKSTERNAL",
        "category_label": "Sertifikat Eksternal & Mitra · PLN NPS",
        "id_sertifikat_eksternal": cert.id_sertifikat_eksternal,
        "id_pelatihan": None,
        "nomor_sertifikat": cert.nomor_sertifikat,
        "nama_peserta": cert.nama_peserta,
        "nid": "",
        "nid_masked": _mask_nid(cert.nid),
        "instansi": cert.instansi,
        "judul_pelatihan": cert.judul_pelatihan,
        "penyelenggara": cert.penyelenggara or "PT PLN Nusantara Power Services",
        "divisi_penyelenggara": cert.divisi_penyelenggara or "Training Development Centre (TDC)",
        "tgl_pelaksanaan": cert.tgl_pelaksanaan or "",
        "tgl_terbit_str": tgl_terbit_str,
        "tgl_expired_str": tgl_exp_str,
        "kota_terbit": cert.kota_terbit or "Surabaya",
        "durasi_tahun_str": durasi_str,
        "masa_berlaku_label": masa_label,
        "masa_berlaku_class": masa_class,
        "masa_berlaku_desc": masa_desc,
        "predikat": cert.predikat or "Lulus Kompeten",
        "nama_penandatangan": cert.nama_penandatangan or "WILLY SISKA",
        "jabatan_penandatangan": cert.jabatan_penandatangan or "Director Human Capital",
        "unit_penandatangan": cert.unit_penandatangan or "PT PLN Nusantara Power Services",
        "qr_token": cert.qr_token,
        "has_pdf": bool(cert.id_dokumen or cert.file_pdf_path),
        "is_revoked": is_rev,
        "revoked_at": iso_utc(cert.revoked_at) if cert.revoked_at else None,
        "revoked_reason": cert.revoked_reason or "",
    }


def get_or_generate_certificate_pdf(
    db: Session,
    cert: SertifikatEksternal,
    prefer_presigned: bool = False,
) -> Tuple[Optional[bytes], Optional[str], str]:
    """
    Ambil PDF cache dari `cert.id_dokumen` bila ada & tidak stale terhadap perubahan template.
    Hanya memanggil `generate_certificate_pdf()` apabila cache belum ada / korup / template lebih baru,
    lalu menyimpannya ke `dokumen` untuk permintaan berikutnya.
    Mengembalikan `(pdf_bytes_or_none, presigned_url_or_none, download_filename)`.
    """
    clean_nama = re.sub(r"[^a-zA-Z0-9]", "_", cert.nama_peserta)
    clean_nomor = re.sub(r"[^a-zA-Z0-9]", "_", cert.nomor_sertifikat)
    filename = f"Sertifikat_PLN_NPS_{clean_nama}_{clean_nomor}.pdf"

    is_stale = False
    if cert.id_dokumen and cert.id_template:
        doc_uploaded = db.query(Dokumen.uploaded_at).filter(Dokumen.id_dokumen == int(cert.id_dokumen)).scalar()
        tpl_updated = db.query(TemplateSertifikatEksternal.updated_at).filter(
            TemplateSertifikatEksternal.id_template == int(cert.id_template)
        ).scalar()
        if tpl_updated is not None and doc_uploaded is not None and tpl_updated > doc_uploaded + timedelta(seconds=2):
            is_stale = True

    if cert.id_dokumen and not is_stale:
        doc = read_dokumen(db, cert.id_dokumen, prefer_presigned=prefer_presigned)
        if doc:
            if doc.get("presigned_url"):
                return None, doc["presigned_url"], filename
            if doc.get("bytes"):
                return doc["bytes"], None, filename

    if not cert.id_dokumen and (cert.source_origin or "").startswith(("MIGRATED_NON_NID_", "DEMOTED_INTERNAL_")):
        return None, None, filename

    raw_pdf = generate_certificate_pdf({
        "nomor_sertifikat": cert.nomor_sertifikat,
        "nama_peserta": cert.nama_peserta,
        "nid": cert.nid,
        "instansi": cert.instansi,
        "judul_pelatihan": cert.judul_pelatihan,
        "tgl_pelaksanaan": cert.tgl_pelaksanaan,
        "tgl_terbit": cert.tgl_terbit,
        "kota_terbit": cert.kota_terbit,
        "nama_penandatangan": cert.nama_penandatangan,
        "jabatan_penandatangan": cert.jabatan_penandatangan,
        "unit_penandatangan": cert.unit_penandatangan,
        "id_template": cert.id_template,
        "id_dokumen_ttd": getattr(cert, "id_dokumen_ttd", None),
        "qr_token": cert.qr_token,
    }, db=db)

    try:
        storage_name = f"SERT_EKS_{clean_nama}_{clean_nomor}.pdf"
        if cert.id_dokumen:
            updated = update_dokumen_bytes(db, cert.id_dokumen, raw_pdf, file_name=storage_name)
            if updated is None:
                doc_row, _ = create_dokumen(
                    db, "sertifikat_eksternal", cert.id_sertifikat_eksternal, None, storage_name, raw_pdf, optimize=False
                )
                cert.id_dokumen = doc_row.id_dokumen
        else:
            doc_row, _ = create_dokumen(
                db, "sertifikat_eksternal", cert.id_sertifikat_eksternal, None, storage_name, raw_pdf, optimize=False
            )
            cert.id_dokumen = doc_row.id_dokumen
        cert.file_pdf_path = f"/api/sertifikat-eksternal/{cert.id_sertifikat_eksternal}/download-pdf"
        db.commit()
    except Exception:
        db.rollback()

    return raw_pdf, None, filename


def compute_certificate_preview_etag(db: Session, token: str) -> Optional[str]:
    """Menghitung ETag stabil berbasis metadata token tanpa membuka PyMuPDF."""
    resolved = _find_cert_or_pelatihan_by_token(db, token)
    if not resolved:
        return None
    kind, obj = resolved
    upd = getattr(obj, "updated_at", None) or getattr(obj, "created_at", None)
    tpl_id = getattr(obj, "id_template", None)
    tpl_upd = None
    if tpl_id:
        tpl_upd = db.query(TemplateSertifikatEksternal.updated_at).filter(
            TemplateSertifikatEksternal.id_template == int(tpl_id)
        ).scalar()
    sig = f"{kind}|{token}|{getattr(obj, 'id_dokumen', None)}|{getattr(obj, 'id_dokumen_ttd', None)}|{upd}|{tpl_upd}|{bool(getattr(obj, 'is_revoked', False))}"
    return f'"{hashlib.sha256(sig.encode("utf-8")).hexdigest()[:24]}"'


def _resolve_raw_pdf_for_token(db: Session, token: str) -> Optional[Tuple[str, Any, bytes, str]]:
    """Mengambil bytes PDF & filename untuk token Eksternal atau Pelatihan Internal (mengutamakan cache `id_dokumen`)."""
    kind, obj = _find_cert_or_pelatihan_by_token(db, token)
    if not obj:
        return None

    if kind == "INTERNAL_PELATIHAN":
        pel: Pelatihan = obj
        peg = pel.pegawai or db.query(Pegawai).filter_by(id_pegawai=pel.id_pegawai).first()
        nama_p = peg.nama_lengkap if peg else "Pegawai"
        clean_nama = re.sub(r'[^a-zA-Z0-9]', '_', nama_p)
        clean_nomor = re.sub(r'[^a-zA-Z0-9]', '_', pel.nomor_sertifikat or f"PEL_{pel.id_pelatihan}")
        filename = f"Sertifikat_Pelatihan_PLN_NPS_{clean_nama}_{clean_nomor}.pdf"
        raw_pdf = None
        if pel.id_dokumen:
            doc = read_dokumen(db, pel.id_dokumen)
            if doc and doc.get("bytes"):
                raw_pdf = doc["bytes"]
        if not raw_pdf:
            tgl_t = pel.tgl_selesai or pel.tgl_mulai or today_wib()
            raw_pdf = generate_certificate_pdf({
                "nomor_sertifikat": pel.nomor_sertifikat or f"PEL-{pel.id_pelatihan}",
                "nama_peserta": nama_p,
                "nid": peg.nid if peg else "",
                "instansi": "",
                "judul_pelatihan": pel.judul_pelatihan,
                "divisi_penyelenggara": "Training & Development Centre (TDC)",
                "penyelenggara": pel.penyelenggara or "PT PLN Nusantara Power Services",
                "tgl_pelaksanaan": _format_pelatihan_period(pel.tgl_mulai, pel.tgl_selesai, pel.tahun_pelaksanaan),
                "tgl_terbit": tgl_t,
                "kota_terbit": pel.kota_terbit or "Surabaya",
                "nama_penandatangan": pel.nama_penandatangan or "WILLY SISKA",
                "jabatan_penandatangan": pel.jabatan_penandatangan or "Director Human Capital",
                "unit_penandatangan": pel.unit_penandatangan or "PT PLN Nusantara Power Services",
                "id_template": pel.id_template,
                "id_dokumen_ttd": getattr(pel, "id_dokumen_ttd", None),
                "qr_token": pel.qr_token,
            }, db=db)
        return kind, pel, raw_pdf, filename

    cert: SertifikatEksternal = obj
    raw_pdf, _, filename = get_or_generate_certificate_pdf(db, cert, prefer_presigned=False)
    return kind, cert, raw_pdf or b"", filename


def render_certificate_preview_image_by_token(db: Session, token: str) -> Optional[bytes]:
    """Menghasilkan gambar PNG halaman 1 berwatermark verifikasi digital untuk pratinjau publik."""
    resolved = _resolve_raw_pdf_for_token(db, token)
    if not resolved:
        return None
    _, obj, raw_pdf, _ = resolved
    is_rev = bool(getattr(obj, "is_revoked", False))

    try:
        doc = pymupdf.open(stream=raw_pdf, filetype="pdf")
        try:
            if len(doc) > 0:
                validate_pdf_mediabox_for_render(doc, dpi=150, page_index=0)
                page = doc[0]
                try:
                    from PIL import Image, ImageDraw
                    pix = page.get_pixmap(dpi=150)
                    img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples).convert("RGBA")
                    overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
                    draw = ImageDraw.Draw(overlay)
                    wm_text = "DICABUT / TIDAK BERLAKU" if is_rev else "VERIFIKASI DIGITAL · PLN NPS"
                    wm_color = (220, 38, 38, 95) if is_rev else (15, 42, 74, 34)
                    for y_off in (int(img.height * 0.25), int(img.height * 0.52), int(img.height * 0.78)):
                        draw.text((int(img.width * 0.14), y_off), f"{wm_text}   ·   {wm_text}", fill=wm_color)
                    watermarked = Image.alpha_composite(img, overlay).convert("RGB")
                    buf = io.BytesIO()
                    watermarked.save(buf, format="PNG")
                    return buf.getvalue()
                except Exception:
                    pix = page.get_pixmap(dpi=150)
                    return pix.tobytes(output="png")
        finally:
            doc.close()
    except Exception:
        pass
    return None


def get_certificate_pdf_by_token(db: Session, token: str) -> Optional[Tuple[bytes, str]]:
    """Mengambil biner PDF sertifikat asli berdasarkan token QR (menyajikan cache + optimasi tersimpan 1 kali)."""
    resolved = _resolve_raw_pdf_for_token(db, token)
    if not resolved:
        return None
    _, obj, raw_b, filename = resolved
    if bool(getattr(obj, "is_revoked", False)):
        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail="Sertifikat ini telah dicabut dan berkas aslinya tidak dapat diunduh.",
        )

    if len(raw_b) > MAX_CERTIFICATE_PDF_BYTES:
        try:
            opt, _ = optimize_pdf(raw_b, target=MAX_CERTIFICATE_PDF_BYTES)
            if opt and len(opt) < len(raw_b):
                raw_b = opt
                if getattr(obj, "id_dokumen", None):
                    try:
                        update_dokumen_bytes(db, int(obj.id_dokumen), opt)
                        db.commit()
                    except Exception:
                        db.rollback()
        except Exception:
            pass
    return raw_b, filename


# ==============================================================================
# PROFIL PESERTA EKSTERNAL, UBAH MASSAL, & REKLASIFIKASI DUA ARAH (EKSTERNAL <-> INTERNAL)
# ==============================================================================

_EMAIL_RE_EXT = re.compile(r"^[\w.+-]+@[\w.-]+\.\w+$")
_VALID_NID_RE = re.compile(r"^[A-Z0-9][A-Z0-9._\-]{1,29}$")


def _escape_like_term(val: str) -> str:
    return val.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _parse_source_meta(raw_meta: Optional[str]) -> Dict[str, Any]:
    if not raw_meta:
        return {}
    try:
        parsed = json.loads(raw_meta)
        return parsed if isinstance(parsed, dict) else {}
    except Exception:
        return {}


def _restore_clean_nomor(nomor_eksternal: Optional[str], meta: Dict[str, Any]) -> str:
    cur = (nomor_eksternal or "").strip()
    orig = str(meta.get("nomor_sertifikat_asli") or "").strip()
    src_id = meta.get("source_id")
    if orig and orig not in ("-", "--") and src_id is not None:
        if cur.endswith(f" [S{src_id}]") or cur.endswith(f" [R{src_id}]") or cur.endswith(f" [P{src_id}]"):
            return orig[:100]
    return (cur or orig or "INTERNAL-RECLASS")[:100]


def _allocate_unique_eksternal_nomor(
    db: Session,
    raw_nomor: Optional[str],
    prefix_char: str,
    source_id: int,
) -> str:
    clean = " ".join(str(raw_nomor or "").split()).strip()
    empty_tokens = {"", "-", "--", "n/a", "na", "none", "tidak ada", "kosong"}
    used_rows = db.query(SertifikatEksternal.nomor_sertifikat).all()
    used_numbers = {str(r[0]) for r in used_rows if r[0] is not None}

    if clean.lower() in empty_tokens:
        base = f"EXT-{prefix_char}{int(source_id)}"[:100]
        candidate = base
        counter = 2
        while candidate in used_numbers:
            suffix = f"-{counter}"
            candidate = f"{base[: 100 - len(suffix)]}{suffix}"
            counter += 1
        return candidate

    direct = clean[:100]
    if direct not in used_numbers:
        return direct

    tag = f" [{prefix_char}{int(source_id)}]"
    candidate = f"{clean[: 100 - len(tag)]}{tag}"
    counter = 2
    while candidate in used_numbers:
        tag_n = f" [{prefix_char}{int(source_id)}-{counter}]"
        candidate = f"{clean[: 100 - len(tag_n)]}{tag_n}"
        counter += 1
    return candidate


def _parse_pelatihan_dates_from_ext(cert: SertifikatEksternal, meta: Dict[str, Any]) -> Tuple[date, date]:
    t_mulai = _parse_date(meta.get("tgl_mulai_asli"))
    t_selesai = _parse_date(meta.get("tgl_selesai_asli"))
    if not t_mulai and not t_selesai and cert.tgl_pelaksanaan:
        parsed_m, parsed_s = _parse_date_range_text(cert.tgl_pelaksanaan)
        t_mulai = parsed_m
        t_selesai = parsed_s
    fallback = cert.tgl_terbit or today_wib()
    t_mulai = t_mulai or t_selesai or fallback
    t_selesai = t_selesai or t_mulai or fallback
    if t_selesai < t_mulai:
        t_selesai = t_mulai
    return t_mulai, t_selesai


def _find_person_external_certificates(
    db: Session,
    *,
    id_sertifikat: Optional[int] = None,
    nama: Optional[str] = None,
    nid: Optional[str] = None,
) -> Tuple[Optional[SertifikatEksternal], List[SertifikatEksternal], str, str, Dict[str, Any]]:
    """Menemukan seluruh sertifikat eksternal aktif milik satu peserta berdasarkan acuan ID, nama, dan/atau NID."""
    ref_cert: Optional[SertifikatEksternal] = None
    ref_meta: Dict[str, Any] = {}
    if id_sertifikat is not None:
        ref_cert = (
            db.query(SertifikatEksternal)
            .filter(
                SertifikatEksternal.id_sertifikat_eksternal == int(id_sertifikat),
                SertifikatEksternal.deleted_at.is_(None),
            )
            .first()
        )
        if not ref_cert:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Sertifikat eksternal acuan tidak ditemukan.")
        ref_meta = _parse_source_meta(ref_cert.source_meta_json)

    raw_nama = (nama or "").strip() or (ref_cert.nama_peserta if ref_cert else "")
    raw_nid = (nid or "").strip().upper() or ((ref_cert.nid or "").strip().upper() if ref_cert else "")
    if is_synthetic_nid(raw_nid) or is_missing_nid_token(raw_nid):
        raw_nid = ""

    if not raw_nama and not raw_nid and not ref_cert:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Parameter id_sertifikat, nama, atau nid wajib diisi.",
        )

    norm_target = normalize_person_name(raw_nama) if raw_nama else ""
    ref_nid_sintetis = str(ref_meta.get("nid_sintetis") or "").strip()

    clauses = []
    if raw_nid:
        clauses.append(func.upper(func.trim(SertifikatEksternal.nid)) == raw_nid)
    if norm_target:
        tokens = [t for t in norm_target.split() if len(t) >= 2]
        if tokens:
            clauses.append(
                and_(*[SertifikatEksternal.nama_peserta.ilike(f"%{_escape_like_term(t)}%", escape="\\") for t in tokens])
            )
        else:
            clauses.append(func.lower(func.trim(SertifikatEksternal.nama_peserta)) == raw_nama.lower())
    if ref_nid_sintetis:
        clauses.append(SertifikatEksternal.source_meta_json.ilike(f"%{_escape_like_term(ref_nid_sintetis)}%", escape="\\"))
    if ref_cert:
        clauses.append(SertifikatEksternal.id_sertifikat_eksternal == ref_cert.id_sertifikat_eksternal)

    candidates = (
        db.query(SertifikatEksternal)
        .filter(SertifikatEksternal.deleted_at.is_(None), or_(*clauses))
        .order_by(SertifikatEksternal.tgl_terbit.desc(), SertifikatEksternal.id_sertifikat_eksternal.desc())
        .all()
    )

    matched: List[SertifikatEksternal] = []
    seen_ids = set()
    for row in candidates:
        row_nid = (row.nid or "").strip().upper()
        if is_synthetic_nid(row_nid) or is_missing_nid_token(row_nid):
            row_nid = ""
        row_norm = normalize_person_name(row.nama_peserta)
        row_meta = _parse_source_meta(row.source_meta_json)

        nid_match = bool(raw_nid and row_nid and row_nid == raw_nid)
        # Hindari menggabungkan dua pegawai berbeda yang bernama sama namun NID resminya berlainan
        nid_conflict = bool(raw_nid and row_nid and row_nid != raw_nid)
        name_match = bool(norm_target and row_norm == norm_target and not nid_conflict)
        synth_match = bool(ref_nid_sintetis and str(row_meta.get("nid_sintetis") or "") == ref_nid_sintetis)
        ref_match = bool(ref_cert and row.id_sertifikat_eksternal == ref_cert.id_sertifikat_eksternal)

        if nid_match or name_match or synth_match or ref_match:
            if row.id_sertifikat_eksternal not in seen_ids:
                seen_ids.add(row.id_sertifikat_eksternal)
                matched.append(row)

    # Bila query hanya memberi NID, perluas dengan sertifikat lain bernama sama yang belum ber-NID
    if raw_nid and not norm_target and matched:
        inferred_norm = normalize_person_name(matched[0].nama_peserta)
        if inferred_norm:
            raw_nama = matched[0].nama_peserta
            norm_target = inferred_norm
            tokens = [t for t in inferred_norm.split() if len(t) >= 2]
            if tokens:
                extra_rows = (
                    db.query(SertifikatEksternal)
                    .filter(
                        SertifikatEksternal.deleted_at.is_(None),
                        or_(SertifikatEksternal.nid.is_(None), func.trim(SertifikatEksternal.nid) == ""),
                        and_(*[SertifikatEksternal.nama_peserta.ilike(f"%{_escape_like_term(t)}%", escape="\\") for t in tokens]),
                    )
                    .all()
                )
                for row in extra_rows:
                    if row.id_sertifikat_eksternal not in seen_ids and normalize_person_name(row.nama_peserta) == inferred_norm:
                        seen_ids.add(row.id_sertifikat_eksternal)
                        matched.append(row)

    matched.sort(key=lambda it: (it.tgl_terbit or date.min, it.id_sertifikat_eksternal), reverse=True)
    return ref_cert, matched, raw_nama, raw_nid, ref_meta


def get_person_certificates_and_match(
    db: Session,
    *,
    id_sertifikat: Optional[int] = None,
    nama: Optional[str] = None,
    nid: Optional[str] = None,
) -> Dict[str, Any]:
    """Mengembalikan profil peserta eksternal, seluruh sertifikat aktifnya, dan kandidat Pegawai ber-NID resmi."""
    ref_cert, matched_items, eff_nama, eff_nid, ref_meta = _find_person_external_certificates(
        db, id_sertifikat=id_sertifikat, nama=nama, nid=nid
    )

    if not eff_nama and matched_items:
        eff_nama = matched_items[0].nama_peserta
    if not eff_nid:
        for it in matched_items:
            cand_nid = (it.nid or "").strip().upper()
            if cand_nid and not is_synthetic_nid(cand_nid) and not is_missing_nid_token(cand_nid):
                eff_nid = cand_nid
                break

    eff_instansi = ref_cert.instansi if ref_cert and ref_cert.instansi else next((it.instansi for it in matched_items if it.instansi), "")
    eff_email = ref_cert.email if ref_cert and ref_cert.email else next((it.email for it in matched_items if it.email), "")
    eff_telp = ref_cert.no_telepon if ref_cert and ref_cert.no_telepon else next((it.no_telepon for it in matched_items if it.no_telepon), "")

    norm_target = normalize_person_name(eff_nama) if eff_nama else ""
    target_tokens = [t for t in norm_target.split() if len(t) >= 2]

    peg_clauses = []
    if eff_nid:
        peg_clauses.append(func.upper(Pegawai.nid) == eff_nid)
    if target_tokens:
        peg_clauses.append(
            or_(*[Pegawai.nama_lengkap.ilike(f"%{_escape_like_term(t)}%", escape="\\") for t in target_tokens[:3]])
        )

    matched_pegawai_list: List[Dict[str, Any]] = []
    if peg_clauses:
        peg_candidates = (
            db.query(Pegawai)
            .options(joinedload(Pegawai.jabatan))
            .filter(
                Pegawai.deleted_at.is_(None),
                ~func.upper(Pegawai.nid).like("NON-NID-%"),
                or_(*peg_clauses),
            )
            .limit(60)
            .all()
        )
        scored: List[Tuple[int, str, Dict[str, Any]]] = []
        target_tok_set = set(target_tokens)
        for p in peg_candidates:
            p_nid = (p.nid or "").strip().upper()
            if not p_nid or is_synthetic_nid(p_nid) or is_missing_nid_token(p_nid):
                continue
            p_norm = normalize_person_name(p.nama_lengkap)
            p_tok_set = {t for t in p_norm.split() if len(t) >= 2}
            if eff_nid and p_nid == eff_nid:
                score, reason = 100, "nid_exact"
            elif norm_target and p_norm == norm_target:
                score, reason = 90, "nama_exact"
            elif target_tok_set and (target_tok_set.issubset(p_tok_set) or p_tok_set.issubset(target_tok_set)):
                score, reason = 70, "nama_mirip"
            elif target_tok_set and len(target_tok_set & p_tok_set) >= max(1, min(2, len(target_tok_set))):
                score, reason = 55, "nama_parsial"
            else:
                continue
            d = p.to_dict()
            d["match_reason"] = reason
            d["match_score"] = score
            scored.append((score, p.nama_lengkap or "", d))
        scored.sort(key=lambda tup: (-tup[0], tup[1]))
        matched_pegawai_list = [tup[2] for tup in scored[:15]]

    items_dicts = [it.to_dict() for it in matched_items]
    person_info = {
        "id_sertifikat_acuan": ref_cert.id_sertifikat_eksternal if ref_cert else (items_dicts[0]["id_sertifikat_eksternal"] if items_dicts else None),
        "nama_peserta": eff_nama,
        "nama_normalized": norm_target,
        "nid": eff_nid,
        "instansi": eff_instansi or "",
        "email": eff_email or "",
        "no_telepon": eff_telp or "",
        "total_sertifikat": len(items_dicts),
        "source_origins": sorted({it["source_origin"] for it in items_dicts}),
        "nid_sintetis": ref_meta.get("nid_sintetis"),
        "id_pegawai_asal": ref_meta.get("id_pegawai"),
    }
    return {
        "status": "ok",
        "person": person_info,
        "items": items_dicts,
        "total": len(items_dicts),
        "matched_pegawai": matched_pegawai_list,
    }


def _resolve_or_create_official_pegawai(
    db: Session,
    clean_nid: str,
    *,
    create_if_missing: bool,
    nama_lengkap: Optional[str],
    unit_kerja: Optional[str],
    email_korporat: Optional[str],
    id_jabatan: Optional[int],
    fallback_cert: SertifikatEksternal,
    current_user: Optional[Dict[str, Any]],
    request: Any,
) -> Tuple[Pegawai, bool]:
    from config.settings import settings

    peg = db.query(Pegawai).filter(func.upper(Pegawai.nid) == clean_nid).first()
    if peg is not None:
        if peg.deleted_at is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Pegawai dengan NID '{clean_nid}' berstatus terhapus. Pulihkan di menu Data Pegawai terlebih dahulu.",
            )
        return peg, False

    if not create_if_missing:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Pegawai dengan NID '{clean_nid}' tidak ditemukan. Centang opsi buat Pegawai baru atau pilih NID terdaftar.",
        )

    eff_nama = (nama_lengkap or "").strip() or (fallback_cert.nama_peserta or "").strip()
    if not eff_nama:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Nama lengkap pegawai baru wajib diisi.")
    from services.nid_utils import is_junk_pegawai_name

    nama_err = is_junk_pegawai_name(
        eff_nama,
        clean_nid,
        allow_hr_disambiguator=True,
        strict_digits=False,
    )
    if nama_err:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=nama_err)

    eff_unit = ((unit_kerja or "").strip() or (fallback_cert.instansi or "").strip() or "PT PLN Nusantara Power Services")[:100]

    if id_jabatan is not None:
        jab = db.query(KodeJabatan).filter(KodeJabatan.id_jabatan == int(id_jabatan)).first()
        if not jab:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"ID Jabatan {id_jabatan} tidak ditemukan.")
    else:
        jab = db.query(KodeJabatan).filter(func.upper(KodeJabatan.kode_jabatan) == "BELUM-DITENTUKAN").first()
        if not jab:
            jab = db.query(KodeJabatan).order_by(KodeJabatan.id_jabatan.asc()).first()
        if not jab:
            jab = KodeJabatan(
                kode_jabatan="BELUM-DITENTUKAN",
                nama_jabatan="Jabatan Belum Ditentukan",
                divisi_unit="Belum Ditentukan",
                level_struktural=None,
            )
            db.add(jab)
            db.flush()

    raw_email = (email_korporat or "").strip().lower()
    if raw_email:
        if is_placeholder_email(raw_email) or not _EMAIL_RE_EXT.match(raw_email):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Format email korporat pegawai tidak valid.")
        dup_email = db.query(Pegawai.id_pegawai).filter(func.lower(Pegawai.email_korporat) == raw_email).first()
        if dup_email:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"Email korporat '{raw_email}' sudah digunakan pegawai lain.")
        eff_email = raw_email[:150]
    else:
        cert_email = (fallback_cert.email or "").strip().lower()
        if (
            cert_email
            and not is_placeholder_email(cert_email)
            and _EMAIL_RE_EXT.match(cert_email)
            and not db.query(Pegawai.id_pegawai).filter(func.lower(Pegawai.email_korporat) == cert_email).first()
        ):
            eff_email = cert_email[:150]
        else:
            from services.nid_utils import make_default_corp_email
            eff_email = make_default_corp_email(clean_nid)
            domain = settings.corp_tdc_email_domain
            local_part = eff_email.partition("@")[0]
            while db.query(Pegawai.id_pegawai).filter(func.lower(Pegawai.email_korporat) == eff_email.lower()).first():
                eff_email = f"{local_part}.{secrets.token_hex(2).upper()}@{domain}"[:150]

    peg = Pegawai(
        nid=clean_nid[:30],
        nama_lengkap=eff_nama[:150],
        id_jabatan=jab.id_jabatan,
        email_korporat=eff_email,
        unit_kerja=eff_unit,
        status_aktif=1,
    )
    db.add(peg)
    db.flush()
    record_audit(
        aksi="TAMBAH_PEGAWAI",
        entitas="Pegawai",
        entitas_id=peg.nid,
        rincian=f"Buat pegawai baru dari reklasifikasi sertifikat eksternal: {peg.nama_lengkap} ({peg.nid}) — {peg.unit_kerja}",
        user=current_user,
        request=request,
        db=db,
    )
    return peg, True


def _resolve_reclassify_target_type(
    cert: SertifikatEksternal,
    meta: Dict[str, Any],
    requested_type: str,
    explicit_id_jenis: Optional[int] = None,
) -> str:
    if requested_type in ("sertifikasi", "pelatihan"):
        return requested_type
    origin = (cert.source_origin or "").strip().upper()
    src_tbl = str(meta.get("source_table") or "").strip().lower()
    if origin == "MIGRATED_NON_NID_PELATIHAN" or origin == "DEMOTED_INTERNAL_PELATIHAN" or src_tbl == "pelatihan":
        return "pelatihan"
    if (
        origin in ("MIGRATED_NON_NID_SERTIFIKASI", "MIGRATED_NON_NID_RIWAYAT", "DEMOTED_INTERNAL_SERTIFIKASI")
        or src_tbl in ("sertifikasi", "riwayat_sertifikasi")
        or meta.get("id_jenis_sertifikasi") is not None
    ):
        return "sertifikasi"
    if int(cert.masa_berlaku_tahun or 0) > 0 or cert.tgl_expired is not None:
        return "sertifikasi"
    return "pelatihan"


def _resolve_master_jenis_for_reclassify(
    db: Session,
    cert: SertifikatEksternal,
    meta: Dict[str, Any],
    explicit_id_jenis: Optional[int],
) -> MasterJenisSertifikasi:
    if explicit_id_jenis is not None:
        mj = db.query(MasterJenisSertifikasi).filter(MasterJenisSertifikasi.id_jenis_sertifikasi == int(explicit_id_jenis)).first()
        if not mj:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Master jenis sertifikasi tidak ditemukan.")
        return mj

    meta_jenis_id = meta.get("id_jenis_sertifikasi")
    if meta_jenis_id is not None:
        mj = db.query(MasterJenisSertifikasi).filter(MasterJenisSertifikasi.id_jenis_sertifikasi == int(meta_jenis_id)).first()
        if mj:
            return mj

    raw_masa = int(cert.masa_berlaku_tahun or 0)
    eff_masa = raw_masa if raw_masa in (0, 1, 2, 3, 4, 5) else (5 if raw_masa > 5 else 3)
    judul_clean = (cert.judul_pelatihan or "Sertifikasi Kompetensi").strip()

    existing = (
        db.query(MasterJenisSertifikasi)
        .filter(
            func.lower(MasterJenisSertifikasi.nama_sertifikasi) == judul_clean.lower(),
            MasterJenisSertifikasi.masa_berlaku_tahun == eff_masa,
        )
        .first()
    )
    if existing:
        return existing

    slug = re.sub(r"[^A-Z0-9]", "", judul_clean.upper())[:24] or "GEN"
    rc = str(meta.get("resource_code") or "").strip().upper()
    prefix = f"RC-{rc}-" if rc else ("SKK-TETAP-" if eff_masa == 0 else "SKT-")
    base_kode = f"{prefix}{slug}"[:50]
    kode = base_kode
    idx = 2
    while db.query(MasterJenisSertifikasi.id_jenis_sertifikasi).filter(
        func.upper(MasterJenisSertifikasi.kode_sertifikasi) == kode.upper()
    ).first():
        sfx = f"-{idx}"
        kode = f"{base_kode[: 50 - len(sfx)]}{sfx}"
        idx += 1

    mj = MasterJenisSertifikasi(
        kode_sertifikasi=kode,
        nama_sertifikasi=judul_clean[:200],
        masa_berlaku_tahun=eff_masa,
        lembaga_penerbit=(cert.penyelenggara or "PT PLN Nusantara Power Services")[:150],
        kategori_bidang="Kompetensi Permanen" if eff_masa == 0 else "Umum",
    )
    db.add(mj)
    db.flush()
    return mj


def _transfer_dokumen_to_internal(
    db: Session,
    cert: SertifikatEksternal,
    *,
    target_obj: Any,
    kategori: str,
    ref_id: int,
    id_pegawai: int,
    download_url: str,
) -> Optional[int]:
    """Memindahkan kepemilikan baris `Dokumen` ke entitas internal tanpa duplikasi maupun orphan."""
    doc_id = cert.id_dokumen
    if not doc_id:
        return None
    target_existing_doc = getattr(target_obj, "id_dokumen", None)
    if target_existing_doc and int(target_existing_doc) != int(doc_id):
        return None
    doc = db.query(Dokumen).filter(Dokumen.id_dokumen == int(doc_id)).first()
    if doc is not None:
        doc.id_pegawai = int(id_pegawai)
        doc.kategori = kategori
        doc.ref_id = int(ref_id)
    target_obj.id_dokumen = int(doc_id)
    if hasattr(target_obj, "file_pdf_path"):
        target_obj.file_pdf_path = download_url
    if hasattr(target_obj, "file_sertifikat_path"):
        target_obj.file_sertifikat_path = download_url
    cert.id_dokumen = None
    cert.file_pdf_path = None
    return int(doc_id)


def reclassify_external_to_internal(
    db: Session,
    payload: Dict[str, Any],
    current_user: Optional[Dict[str, Any]] = None,
    request: Any = None,
) -> Dict[str, Any]:
    """Mempromosikan sertifikat eksternal (satuan/massal) ke tabel internal `sertifikasi` atau `pelatihan`."""
    clean_nid = (payload.get("nid") or "").strip().upper()
    if not clean_nid or is_missing_nid_token(clean_nid) or is_synthetic_nid(clean_nid):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="NID resmi wajib diisi dan tidak boleh berformat NON-NID-*.",
        )
    if not _VALID_NID_RE.match(clean_nid):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Format NID '{clean_nid}' tidak valid.",
        )

    req_type = (payload.get("target_type") or "auto").strip().lower()
    if req_type not in ("auto", "sertifikasi", "pelatihan"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="target_type harus bernilai 'auto', 'sertifikasi', atau 'pelatihan'.",
        )

    explicit_id_jenis = payload.get("id_jenis_sertifikasi")
    if explicit_id_jenis is not None:
        mj_chk = db.query(MasterJenisSertifikasi.id_jenis_sertifikasi).filter(
            MasterJenisSertifikasi.id_jenis_sertifikasi == int(explicit_id_jenis)
        ).first()
        if not mj_chk:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Master jenis sertifikasi tidak ditemukan.")

    raw_ids = [int(x) for x in (payload.get("ids") or []) if x is not None and str(x).strip().isdigit()]
    ordered_certs: List[SertifikatEksternal] = []
    seen_cert_ids = set()

    if raw_ids:
        found_rows = (
            db.query(SertifikatEksternal)
            .filter(
                SertifikatEksternal.id_sertifikat_eksternal.in_(raw_ids),
                SertifikatEksternal.deleted_at.is_(None),
            )
            .all()
        )
        by_id = {int(c.id_sertifikat_eksternal): c for c in found_rows}
        for cid in raw_ids:
            if cid in by_id and cid not in seen_cert_ids:
                seen_cert_ids.add(cid)
                ordered_certs.append(by_id[cid])

    if payload.get("match_all_for_person"):
        src_id = payload.get("source_id") or (raw_ids[0] if raw_ids else None)
        p_name = (payload.get("person_name") or "").strip() or None
        if not src_id and not p_name:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="source_id atau person_name wajib diisi ketika match_all_for_person=true.",
            )
        _, person_certs, _, _, _ = _find_person_external_certificates(db, id_sertifikat=src_id, nama=p_name)
        for c in person_certs:
            if c.id_sertifikat_eksternal not in seen_cert_ids:
                seen_cert_ids.add(c.id_sertifikat_eksternal)
                ordered_certs.append(c)

    if not ordered_certs:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Tidak ada sertifikat eksternal aktif yang ditemukan untuk direklasifikasi.",
        )

    peg, pegawai_created = _resolve_or_create_official_pegawai(
        db,
        clean_nid,
        create_if_missing=bool(payload.get("create_pegawai_if_missing")),
        nama_lengkap=payload.get("nama_lengkap"),
        unit_kerja=payload.get("unit_kerja"),
        email_korporat=payload.get("email_korporat"),
        id_jabatan=payload.get("id_jabatan"),
        fallback_cert=ordered_certs[0],
        current_user=current_user,
        request=request,
    )

    ts = now_utc_naive()
    actor_nid = str((current_user or {}).get("nid") or (current_user or {}).get("username_nid") or "SYSTEM")
    succeeded: List[Dict[str, Any]] = []
    failed: List[Dict[str, Any]] = []
    single_http_exc: Optional[HTTPException] = None

    for cert in ordered_certs:
        try:
            with db.begin_nested():
                meta = _parse_source_meta(cert.source_meta_json)
                eff_target = _resolve_reclassify_target_type(cert, meta, req_type, explicit_id_jenis)
                moved_doc_id: Optional[int] = None
                orig_qr = cert.qr_token

                if eff_target == "sertifikasi":
                    mj = _resolve_master_jenis_for_reclassify(db, cert, meta, explicit_id_jenis)
                    judul_s = (cert.judul_pelatihan or "Sertifikasi Kompetensi").strip()[:200]
                    tgl_t = cert.tgl_terbit or today_wib()
                    tahun_s = int(meta["tahun_asli"]) if meta.get("tahun_asli") else tgl_t.year
                    masa_s = int(cert.masa_berlaku_tahun or 0)
                    if masa_s == 0 and cert.tgl_expired is None:
                        tgl_exp_s = date(9999, 12, 31)
                        status_db = "AKTIF"
                    else:
                        eff_years = masa_s if masa_s > 0 else (int(mj.masa_berlaku_tahun) or 3)
                        tgl_exp_s = cert.tgl_expired or add_years_safe(tgl_t, eff_years)
                        calc_st = Sertifikasi.hitung_status(tgl_exp_s)
                        status_db = "AKTIF" if calc_st == "ALWAYS_ACTIVE" else calc_st
                    nomor_s = _restore_clean_nomor(cert.nomor_sertifikat, meta)[:100]

                    existing_s = (
                        db.query(Sertifikasi)
                        .filter(
                            Sertifikasi.id_pegawai == peg.id_pegawai,
                            func.lower(Sertifikasi.judul_sertifikasi) == judul_s.lower(),
                            Sertifikasi.tahun_sertifikasi == tahun_s,
                        )
                        .first()
                    )
                    if existing_s is not None:
                        sert_obj = existing_s
                        if sert_obj.deleted_at is not None:
                            sert_obj.deleted_at = None
                            sert_obj.id_jenis_sertifikasi = mj.id_jenis_sertifikasi
                            sert_obj.nomor_sertifikat = nomor_s
                            sert_obj.judul_sertifikasi = judul_s
                            sert_obj.tgl_terbit = tgl_t
                            sert_obj.tgl_expired = tgl_exp_s
                            sert_obj.status_masa_berlaku = status_db
                            sert_obj.perpanjangan_ke = int(meta.get("perpanjangan_ke") or 0)
                        for fld in ("resource_code", "level_skp", "peran_skp", "institute_code", "subfolder_ftp"):
                            if meta.get(fld) and not getattr(sert_obj, fld, None):
                                setattr(sert_obj, fld, meta.get(fld))
                        db.flush()
                    else:
                        sert_obj = Sertifikasi(
                            id_pegawai=peg.id_pegawai,
                            id_jenis_sertifikasi=mj.id_jenis_sertifikasi,
                            nomor_sertifikat=nomor_s,
                            judul_sertifikasi=judul_s,
                            tahun_sertifikasi=tahun_s,
                            tgl_terbit=tgl_t,
                            tgl_expired=tgl_exp_s,
                            status_masa_berlaku=status_db,
                            perpanjangan_ke=int(meta.get("perpanjangan_ke") or 0),
                            resource_code=meta.get("resource_code"),
                            level_skp=meta.get("level_skp"),
                            peran_skp=meta.get("peran_skp"),
                            institute_code=meta.get("institute_code"),
                            subfolder_ftp=meta.get("subfolder_ftp"),
                        )
                        db.add(sert_obj)
                        db.flush()

                    moved_doc_id = _transfer_dokumen_to_internal(
                        db,
                        cert,
                        target_obj=sert_obj,
                        kategori="sertifikasi",
                        ref_id=int(sert_obj.id_sertifikasi),
                        id_pegawai=int(peg.id_pegawai),
                        download_url=f"/api/sertifikasi/{sert_obj.id_sertifikasi}/download-pdf",
                    )
                    target_id = int(sert_obj.id_sertifikasi)
                else:
                    judul_p = (cert.judul_pelatihan or "Pelatihan Kompetensi").strip()[:200]
                    tgl_m, tgl_s = _parse_pelatihan_dates_from_ext(cert, meta)
                    tahun_p = int(meta["tahun_asli"]) if meta.get("tahun_asli") else (tgl_s or tgl_m).year
                    peny_p = (cert.penyelenggara or "PT PLN Nusantara Power Services").strip()[:150]
                    nomor_p = _restore_clean_nomor(cert.nomor_sertifikat, meta)[:100]

                    if orig_qr:
                        # Kosongkan slot unique qr_token pada baris eksternal sebelum dipindah ke pelatihan
                        cert.qr_token = None
                        db.flush()

                    existing_p = (
                        db.query(Pelatihan)
                        .filter(
                            Pelatihan.id_pegawai == peg.id_pegawai,
                            func.lower(Pelatihan.judul_pelatihan) == judul_p.lower(),
                            Pelatihan.tahun_pelaksanaan == tahun_p,
                        )
                        .first()
                    )
                    if existing_p is not None:
                        pel_obj = existing_p
                        if pel_obj.deleted_at is not None:
                            pel_obj.deleted_at = None
                            pel_obj.penyelenggara = peny_p
                            pel_obj.tgl_mulai = tgl_m
                            pel_obj.tgl_selesai = tgl_s
                            pel_obj.nomor_sertifikat = nomor_p
                            pel_obj.kota_terbit = (cert.kota_terbit or "Surabaya")[:100]
                            pel_obj.predikat = (cert.predikat or "Lulus Kompeten")[:100]
                            pel_obj.nama_penandatangan = cert.nama_penandatangan
                            pel_obj.jabatan_penandatangan = cert.jabatan_penandatangan
                            pel_obj.unit_penandatangan = cert.unit_penandatangan
                            pel_obj.id_template = cert.id_template
                            pel_obj.id_dokumen_ttd = cert.id_dokumen_ttd
                            pel_obj.is_revoked = bool(cert.is_revoked)
                        if orig_qr and not pel_obj.qr_token:
                            conflict_qr = (
                                db.query(Pelatihan.id_pelatihan)
                                .filter(Pelatihan.qr_token == orig_qr, Pelatihan.id_pelatihan != pel_obj.id_pelatihan)
                                .first()
                            )
                            if not conflict_qr:
                                pel_obj.qr_token = orig_qr
                        db.flush()
                    else:
                        eff_qr = orig_qr
                        if eff_qr and db.query(Pelatihan.id_pelatihan).filter(Pelatihan.qr_token == eff_qr).first():
                            eff_qr = None
                        pel_obj = Pelatihan(
                            id_pegawai=peg.id_pegawai,
                            judul_pelatihan=judul_p,
                            penyelenggara=peny_p,
                            tahun_pelaksanaan=tahun_p,
                            tgl_mulai=tgl_m,
                            tgl_selesai=tgl_s,
                            is_non_expired=1,
                            qr_token=eff_qr,
                            nomor_sertifikat=nomor_p,
                            kota_terbit=(cert.kota_terbit or "Surabaya")[:100],
                            predikat=(cert.predikat or "Lulus Kompeten")[:100],
                            nama_penandatangan=cert.nama_penandatangan,
                            jabatan_penandatangan=cert.jabatan_penandatangan,
                            unit_penandatangan=cert.unit_penandatangan,
                            id_template=cert.id_template,
                            id_dokumen_ttd=cert.id_dokumen_ttd,
                            is_revoked=bool(cert.is_revoked),
                        )
                        db.add(pel_obj)
                        db.flush()

                    moved_doc_id = _transfer_dokumen_to_internal(
                        db,
                        cert,
                        target_obj=pel_obj,
                        kategori="pelatihan",
                        ref_id=int(pel_obj.id_pelatihan),
                        id_pegawai=int(peg.id_pegawai),
                        download_url=f"/api/pelatihan/{pel_obj.id_pelatihan}/download-pdf",
                    )
                    target_id = int(pel_obj.id_pelatihan)

                meta.update({
                    "promoted_to_table": eff_target,
                    "promoted_to_id": target_id,
                    "promoted_to_id_pegawai": int(peg.id_pegawai),
                    "promoted_to_nid": peg.nid,
                    "promoted_at": iso_utc(ts),
                    "promoted_by": actor_nid,
                })
                if moved_doc_id is not None:
                    meta["id_dokumen_dipindah"] = moved_doc_id
                if orig_qr:
                    meta["qr_token_asal"] = orig_qr
                cert.source_meta_json = json.dumps(meta, ensure_ascii=False, sort_keys=True)
                cert.nid = peg.nid
                cert.deleted_at = ts

                record_audit(
                    aksi="REKLASIFIKASI_EKSTERNAL_KE_INTERNAL",
                    entitas="sertifikat_eksternal",
                    entitas_id=str(cert.id_sertifikat_eksternal),
                    rincian=(
                        f"Reklasifikasi sertifikat eksternal #{cert.id_sertifikat_eksternal} "
                        f"('{cert.judul_pelatihan}') ke {eff_target} #{target_id} "
                        f"milik {peg.nama_lengkap} ({peg.nid})"
                    ),
                    user=current_user,
                    request=request,
                    db=db,
                    changes={
                        "source_id": int(cert.id_sertifikat_eksternal),
                        "target_table": eff_target,
                        "target_id": target_id,
                        "id_pegawai": int(peg.id_pegawai),
                        "nid": peg.nid,
                        "id_dokumen": moved_doc_id,
                    },
                )

            succeeded.append({
                "id_sertifikat_eksternal": int(cert.id_sertifikat_eksternal),
                "target_table": eff_target,
                "target_id": target_id,
                "id_pegawai": int(peg.id_pegawai),
                "nid": peg.nid,
                "id_dokumen": moved_doc_id,
                "judul": cert.judul_pelatihan,
            })
        except HTTPException as he:
            if len(ordered_certs) == 1:
                single_http_exc = he
            failed.append({
                "id_sertifikat_eksternal": int(cert.id_sertifikat_eksternal),
                "error": str(he.detail),
            })
        except IntegrityError as ie:
            failed.append({
                "id_sertifikat_eksternal": int(cert.id_sertifikat_eksternal),
                "error": f"Bentrok integritas data: {type(ie).__name__}",
            })
        except Exception as exc:
            failed.append({
                "id_sertifikat_eksternal": int(cert.id_sertifikat_eksternal),
                "error": str(exc),
            })

    if not succeeded:
        db.rollback()
        if single_http_exc is not None:
            raise single_http_exc
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=failed[0]["error"] if failed else "Gagal mereklasifikasi sertifikat.",
        )

    db.commit()
    db.refresh(peg)

    return {
        "status": "ok",
        "message": f"{len(succeeded)} sertifikat berhasil dipindahkan ke data internal pegawai {peg.nama_lengkap} ({peg.nid}).",
        "total_diproses": len(ordered_certs),
        "total_berhasil": len(succeeded),
        "total_gagal": len(failed),
        "pegawai": peg.to_dict(),
        "pegawai_created": pegawai_created,
        "items": succeeded,
        "errors": failed,
    }


def bulk_update_certificates(
    db: Session,
    payload: Dict[str, Any],
    current_user: Optional[Dict[str, Any]] = None,
    request: Any = None,
) -> Dict[str, Any]:
    """Memperbarui metadata massal sertifikat eksternal tanpa menimpa PDF scan asli."""
    has_nid = "nid" in payload and payload.get("nid") is not None
    has_nama = "nama_peserta" in payload and payload.get("nama_peserta") is not None
    has_instansi = "instansi" in payload and payload.get("instansi") is not None
    has_peny = "penyelenggara" in payload and payload.get("penyelenggara") is not None
    has_masa = "masa_berlaku_tahun" in payload and payload.get("masa_berlaku_tahun") is not None
    has_kategori = "kategori_sertifikat" in payload and payload.get("kategori_sertifikat") is not None
    has_signer_nama = "nama_penandatangan" in payload and payload.get("nama_penandatangan") is not None
    has_signer_jab = "jabatan_penandatangan" in payload and payload.get("jabatan_penandatangan") is not None
    regen_studio_pdf = bool(payload.get("regenerate_studio_pdf"))

    if not any((has_nid, has_nama, has_instansi, has_peny, has_masa, has_kategori, has_signer_nama, has_signer_jab)):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Minimal satu field metadata (nid, nama_peserta, instansi, penyelenggara, masa_berlaku_tahun, kategori_sertifikat, nama_penandatangan, atau jabatan_penandatangan) wajib diisi.",
        )

    clean_nid_val: Optional[str] = None
    if has_nid:
        raw_nid = str(payload.get("nid") or "").strip().upper()
        if raw_nid:
            if is_synthetic_nid(raw_nid) or is_missing_nid_token(raw_nid):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="NID tidak valid: tidak boleh memakai format NON-NID-*.",
                )
            clean_nid_val = raw_nid[:50]
        else:
            clean_nid_val = None

    clean_nama_val: Optional[str] = None
    if has_nama:
        clean_nama_val = str(payload.get("nama_peserta") or "").strip()[:200]
        if not clean_nama_val:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Nama peserta tidak boleh kosong.")

    clean_instansi_val: Optional[str] = None
    if has_instansi:
        clean_instansi_val = str(payload.get("instansi") or "").strip()[:200]

    clean_peny_val: Optional[str] = None
    if has_peny:
        clean_peny_val = str(payload.get("penyelenggara") or "").strip()[:200]
        if not clean_peny_val:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Penyelenggara tidak boleh kosong.")

    masa_val: Optional[int] = None
    if has_masa:
        masa_val = int(payload.get("masa_berlaku_tahun"))
        if masa_val < 0 or masa_val > 100:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Masa berlaku tahun harus di antara 0 sampai 100.")

    clean_kategori_val: Optional[str] = None
    if has_kategori:
        rk = str(payload.get("kategori_sertifikat") or "").strip().upper()
        if rk not in ("SERTIFIKASI", "PELATIHAN"):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="kategori_sertifikat harus bernilai 'SERTIFIKASI' atau 'PELATIHAN'.")
        clean_kategori_val = rk

    clean_signer_nama_val: Optional[str] = None
    if has_signer_nama:
        clean_signer_nama_val = str(payload.get("nama_penandatangan") or "").strip()[:150]
        if not clean_signer_nama_val:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Nama penandatangan tidak boleh kosong.")

    clean_signer_jab_val: Optional[str] = None
    if has_signer_jab:
        clean_signer_jab_val = str(payload.get("jabatan_penandatangan") or "").strip()[:150]
        if not clean_signer_jab_val:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Jabatan penandatangan tidak boleh kosong.")

    raw_ids = [int(x) for x in (payload.get("ids") or []) if x is not None and str(x).strip().isdigit()]
    certs: List[SertifikatEksternal] = []
    seen_ids = set()

    if raw_ids:
        rows = (
            db.query(SertifikatEksternal)
            .filter(
                SertifikatEksternal.id_sertifikat_eksternal.in_(raw_ids),
                SertifikatEksternal.deleted_at.is_(None),
            )
            .all()
        )
        by_id = {int(r.id_sertifikat_eksternal): r for r in rows}
        for cid in raw_ids:
            if cid in by_id and cid not in seen_ids:
                seen_ids.add(cid)
                certs.append(by_id[cid])

    if payload.get("match_all_for_person"):
        src_id = payload.get("source_id") or (raw_ids[0] if raw_ids else None)
        p_name = (payload.get("person_name") or "").strip() or None
        if not src_id and not p_name:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="source_id atau person_name wajib diisi ketika match_all_for_person=true.",
            )
        _, p_certs, _, _, _ = _find_person_external_certificates(db, id_sertifikat=src_id, nama=p_name)
        for c in p_certs:
            if c.id_sertifikat_eksternal not in seen_ids:
                seen_ids.add(c.id_sertifikat_eksternal)
                certs.append(c)

    if not certs:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Tidak ada sertifikat eksternal aktif yang ditemukan untuk diperbarui.",
        )

    today = today_wib()
    updated_ids: List[int] = []
    regenerated_pdf_count = 0
    preserved_scan_count = 0
    uploader_id = current_user.get("id_user") if current_user else None
    base_url = payload.get("base_url")
    for cert in certs:
        if has_nid:
            cert.nid = clean_nid_val
        if has_nama and clean_nama_val is not None:
            cert.nama_peserta = clean_nama_val
        if has_instansi and clean_instansi_val is not None:
            cert.instansi = clean_instansi_val
        if has_peny and clean_peny_val is not None:
            cert.penyelenggara = clean_peny_val
        if has_signer_nama and clean_signer_nama_val is not None:
            cert.nama_penandatangan = clean_signer_nama_val
        if has_signer_jab and clean_signer_jab_val is not None:
            cert.jabatan_penandatangan = clean_signer_jab_val
        if has_kategori and clean_kategori_val is not None:
            cert.kategori_sertifikat = clean_kategori_val
        if has_masa and masa_val is not None:
            cert.masa_berlaku_tahun = masa_val
            if masa_val > 0:
                base_tgl = cert.tgl_terbit or today
                cert.tgl_expired = add_years_safe(base_tgl, masa_val)
                cert.status_masa_berlaku, _ = compute_eksternal_status(cert.tgl_expired, masa_val, today=today)
            else:
                cert.tgl_expired = None
                cert.status_masa_berlaku = "ALWAYS_ACTIVE"
        if regen_studio_pdf:
            eff_origin = (cert.source_origin or "STUDIO_EKSTERNAL").strip().upper()
            if eff_origin == "STUDIO_EKSTERNAL":
                if not cert.qr_token:
                    cert.qr_token = generate_qr_token()
                pdf_data = {
                    "nomor_sertifikat": cert.nomor_sertifikat,
                    "nama_peserta": cert.nama_peserta,
                    "nid": cert.nid,
                    "instansi": cert.instansi,
                    "judul_pelatihan": cert.judul_pelatihan,
                    "tgl_pelaksanaan": cert.tgl_pelaksanaan,
                    "tgl_terbit": cert.tgl_terbit,
                    "kota_terbit": cert.kota_terbit,
                    "nama_penandatangan": cert.nama_penandatangan,
                    "jabatan_penandatangan": cert.jabatan_penandatangan,
                    "unit_penandatangan": cert.unit_penandatangan,
                    "id_template": cert.id_template,
                    "id_dokumen_ttd": getattr(cert, "id_dokumen_ttd", None),
                    "qr_token": cert.qr_token,
                    "base_url": base_url,
                }
                raw_pdf = generate_certificate_pdf(pdf_data, db=db)
                clean_nama = re.sub(r"[^a-zA-Z0-9]", "_", cert.nama_peserta or "PESERTA")
                clean_nomor = re.sub(r"[^a-zA-Z0-9]", "_", cert.nomor_sertifikat or str(cert.id_sertifikat_eksternal))
                file_name = f"SERT_EKS_{clean_nama}_{clean_nomor}.pdf"
                updated_doc = (
                    update_dokumen_bytes(db, cert.id_dokumen, raw_pdf, file_name=file_name, uploaded_by=uploader_id)
                    if cert.id_dokumen
                    else None
                )
                if updated_doc is None:
                    doc_row, _ = create_dokumen(
                        db=db,
                        kategori="sertifikat_eksternal",
                        ref_id=cert.id_sertifikat_eksternal,
                        id_pegawai=None,
                        file_name=file_name,
                        raw=raw_pdf,
                        uploaded_by=uploader_id,
                        optimize=False,
                    )
                    cert.id_dokumen = doc_row.id_dokumen
                regenerated_pdf_count += 1
            else:
                preserved_scan_count += 1
        updated_ids.append(int(cert.id_sertifikat_eksternal))

    changed_fields = {
        k: v
        for k, v in (
            ("nid", clean_nid_val if has_nid else None),
            ("nama_peserta", clean_nama_val if has_nama else None),
            ("instansi", clean_instansi_val if has_instansi else None),
            ("penyelenggara", clean_peny_val if has_peny else None),
            ("nama_penandatangan", clean_signer_nama_val if has_signer_nama else None),
            ("jabatan_penandatangan", clean_signer_jab_val if has_signer_jab else None),
            ("masa_berlaku_tahun", masa_val if has_masa else None),
        )
        if (k == "nid" and has_nid) or v is not None
    }
    audit_extra = ""
    if regen_studio_pdf:
        audit_extra = f"; PDF Studio diregenerasi: {regenerated_pdf_count}, scan asli dipertahankan: {preserved_scan_count}"
    record_audit(
        aksi="BULK_UPDATE_EKSTERNAL",
        entitas="sertifikat_eksternal",
        entitas_id=",".join(str(x) for x in updated_ids[:10]),
        rincian=f"Ubah massal {len(updated_ids)} sertifikat eksternal ({', '.join(changed_fields.keys())}){audit_extra}",
        user=current_user,
        request=request,
        db=db,
        changes={
            "ids": updated_ids,
            "fields": changed_fields,
            "regenerate_studio_pdf": regen_studio_pdf,
            "regenerated_pdf_count": regenerated_pdf_count,
            "preserved_scan_count": preserved_scan_count,
        },
    )
    db.commit()
    for cert in certs:
        db.refresh(cert)

    msg = f"{len(certs)} sertifikat eksternal berhasil diperbarui."
    if regen_studio_pdf:
        msg = (
            f"{len(certs)} sertifikat eksternal berhasil diperbarui "
            f"({regenerated_pdf_count} PDF Studio diregenerasi, {preserved_scan_count} scan asli tidak ditimpa)."
        )
    return {
        "status": "ok",
        "message": msg,
        "updated_count": len(certs),
        "regenerated_pdf_count": regenerated_pdf_count,
        "preserved_scan_count": preserved_scan_count,
        "items": [c.to_dict() for c in certs],
    }


def demote_from_internal(
    db: Session,
    payload: Dict[str, Any],
    current_user: Optional[Dict[str, Any]] = None,
    request: Any = None,
) -> Dict[str, Any]:
    """Memindahkan data `sertifikasi`/`pelatihan` internal ke `sertifikat_eksternal` dengan Safety Memory penuh."""
    targets: List[Tuple[str, int]] = []
    seen_targets = set()

    raw_items = payload.get("items")
    if isinstance(raw_items, list):
        for entry in raw_items:
            if not isinstance(entry, dict):
                continue
            tbl = str(entry.get("source_table") or "").strip().lower()
            sid = entry.get("source_id") if entry.get("source_id") is not None else entry.get("id")
            if tbl and sid is not None and str(sid).strip().isdigit():
                pair = (tbl, int(sid))
                if pair not in seen_targets:
                    seen_targets.add(pair)
                    targets.append(pair)

    if payload.get("source_table"):
        tbl = str(payload.get("source_table")).strip().lower()
        single_sid = payload.get("source_id")
        if single_sid is not None and str(single_sid).strip().isdigit():
            pair = (tbl, int(single_sid))
            if pair not in seen_targets:
                seen_targets.add(pair)
                targets.append(pair)
        for sid in (payload.get("ids") or []):
            if sid is not None and str(sid).strip().isdigit():
                pair = (tbl, int(sid))
                if pair not in seen_targets:
                    seen_targets.add(pair)
                    targets.append(pair)

    if not targets:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Daftar target internal (items atau source_table + source_id/ids) wajib diisi.",
        )

    for tbl, _ in targets:
        if tbl not in ("sertifikasi", "pelatihan"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"source_table '{tbl}' tidak valid; hanya mendukung 'sertifikasi' atau 'pelatihan'.",
            )

    override_instansi = (payload.get("instansi") or "").strip() or None
    override_peny = (payload.get("penyelenggara") or "").strip() or None
    clear_nid = bool(payload.get("clear_nid", False))
    ts = now_utc_naive()
    actor_nid = str((current_user or {}).get("nid") or (current_user or {}).get("username_nid") or "SYSTEM")
    actor_user_id = (current_user or {}).get("id_user")

    created_items: List[Dict[str, Any]] = []
    errors: List[Dict[str, Any]] = []
    single_http_exc: Optional[HTTPException] = None

    for tbl, sid in targets:
        try:
            with db.begin_nested():
                if tbl == "sertifikasi":
                    src = (
                        db.query(Sertifikasi)
                        .options(joinedload(Sertifikasi.pegawai), joinedload(Sertifikasi.master_jenis))
                        .filter(Sertifikasi.id_sertifikasi == sid, Sertifikasi.deleted_at.is_(None))
                        .first()
                    )
                    if not src:
                        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Sertifikasi #{sid} tidak ditemukan.")
                    peg = src.pegawai or db.query(Pegawai).filter(Pegawai.id_pegawai == src.id_pegawai).first()
                    mj = src.master_jenis

                    nama_peserta = ((peg.nama_lengkap if peg else None) or "Peserta Tanpa Nama").strip()[:200]
                    instansi = (override_instansi or (peg.unit_kerja if peg else "") or "PT PLN Nusantara Power Services").strip()[:200]
                    raw_email = (peg.email_korporat if peg else "") or ""
                    email = None if (not raw_email or is_placeholder_email(raw_email)) else raw_email.strip()[:150]

                    peg_nid = (peg.nid or "").strip().upper() if peg else ""
                    if clear_nid or is_synthetic_nid(peg_nid) or is_missing_nid_token(peg_nid):
                        ext_nid = None
                    else:
                        ext_nid = peg_nid[:50]

                    peny = override_peny or (
                        (mj.lembaga_penerbit or "").strip() if mj and mj.lembaga_penerbit else ""
                    ) or "PT PLN Nusantara Power Services"
                    tgl_t = src.tgl_terbit or date(int(src.tahun_sertifikasi or ts.year), 1, 1)
                    is_perm = src.is_permanent()
                    if is_perm:
                        masa_tahun, tgl_exp, status_masa = 0, None, "ALWAYS_ACTIVE"
                    else:
                        raw_exp = src.tgl_expired
                        days = max(0, (raw_exp - tgl_t).days) if raw_exp else 0
                        masa_tahun = int(mj.masa_berlaku_tahun) if (mj and int(mj.masa_berlaku_tahun) > 0) else max(1, round(days / 365.25))
                        tgl_exp = raw_exp
                        status_masa, _ = compute_eksternal_status(tgl_exp, masa_tahun, today=today_wib())

                    nomor_baru = _allocate_unique_eksternal_nomor(db, src.nomor_sertifikat, "S", int(src.id_sertifikasi))
                    orig_doc_id = src.id_dokumen
                    meta = {
                        "demoted_at": iso_utc(ts),
                        "demoted_by": actor_nid,
                        "source_table": "sertifikasi",
                        "source_id": int(src.id_sertifikasi),
                        "id_pegawai": int(src.id_pegawai),
                        "nid_asal": peg.nid if peg else None,
                        "email_asli": peg.email_korporat if peg else None,
                        "id_jenis_sertifikasi": int(src.id_jenis_sertifikasi) if src.id_jenis_sertifikasi is not None else None,
                        "nomor_sertifikat_asli": src.nomor_sertifikat,
                        "tahun_asli": int(src.tahun_sertifikasi) if src.tahun_sertifikasi is not None else None,
                        "tgl_expired_asli": src.tgl_expired.isoformat() if src.tgl_expired else None,
                        "perpanjangan_ke": int(src.perpanjangan_ke or 0),
                        "resource_code": src.resource_code,
                        "level_skp": src.level_skp,
                        "peran_skp": src.peran_skp,
                        "institute_code": src.institute_code,
                        "subfolder_ftp": src.subfolder_ftp,
                        "file_path_asli": src.file_pdf_path,
                        "id_dokumen_asal": int(orig_doc_id) if orig_doc_id else None,
                    }
                    ext = SertifikatEksternal(
                        nomor_sertifikat=nomor_baru,
                        nama_peserta=nama_peserta,
                        nid=ext_nid,
                        instansi=instansi,
                        email=email,
                        no_telepon=None,
                        judul_pelatihan=(src.judul_sertifikasi or "Sertifikasi Kompetensi").strip()[:255],
                        penyelenggara=peny[:200],
                        divisi_penyelenggara="Training & Development Centre (TDC)",
                        tgl_pelaksanaan=str(src.tahun_sertifikasi) if src.tahun_sertifikasi else None,
                        tgl_terbit=tgl_t,
                        kota_terbit="Surabaya",
                        masa_berlaku_tahun=masa_tahun,
                        tgl_expired=tgl_exp,
                        status_masa_berlaku=status_masa,
                        predikat="Lulus Kompeten",
                        nama_penandatangan=None,
                        jabatan_penandatangan=None,
                        unit_penandatangan=None,
                        include_competencies=False,
                        id_template=None,
                        id_dokumen=orig_doc_id,
                        id_dokumen_ttd=None,
                        qr_token=None,
                        file_pdf_path=None,
                        catatan=f"[Demote dari Internal] Sumber: Sertifikasi #{src.id_sertifikasi}",
                        is_revoked=False,
                        source_origin="DEMOTED_INTERNAL_SERTIFIKASI",
                        kategori_sertifikat="SERTIFIKASI",
                        source_meta_json=json.dumps(meta, ensure_ascii=False, sort_keys=True),
                        created_by=actor_user_id,
                    )
                    db.add(ext)
                    db.flush()

                    if orig_doc_id:
                        doc_row = db.query(Dokumen).filter(Dokumen.id_dokumen == int(orig_doc_id)).first()
                        if doc_row is not None:
                            doc_row.kategori = "sertifikat_eksternal"
                            doc_row.ref_id = int(ext.id_sertifikat_eksternal)
                            doc_row.id_pegawai = None
                        ext.file_pdf_path = f"/api/sertifikat-eksternal/{ext.id_sertifikat_eksternal}/download-pdf"
                        src.id_dokumen = None
                        src.file_pdf_path = None
                    src.deleted_at = ts

                else:
                    src = (
                        db.query(Pelatihan)
                        .options(joinedload(Pelatihan.pegawai))
                        .filter(Pelatihan.id_pelatihan == sid, Pelatihan.deleted_at.is_(None))
                        .first()
                    )
                    if not src:
                        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Pelatihan #{sid} tidak ditemukan.")
                    peg = src.pegawai or db.query(Pegawai).filter(Pegawai.id_pegawai == src.id_pegawai).first()

                    nama_peserta = ((peg.nama_lengkap if peg else None) or "Peserta Tanpa Nama").strip()[:200]
                    instansi = (override_instansi or (peg.unit_kerja if peg else "") or "PT PLN Nusantara Power Services").strip()[:200]
                    raw_email = (peg.email_korporat if peg else "") or ""
                    email = None if (not raw_email or is_placeholder_email(raw_email)) else raw_email.strip()[:150]

                    peg_nid = (peg.nid or "").strip().upper() if peg else ""
                    if clear_nid or is_synthetic_nid(peg_nid) or is_missing_nid_token(peg_nid):
                        ext_nid = None
                    else:
                        ext_nid = peg_nid[:50]

                    peny = (override_peny or src.penyelenggara or "PT PLN Nusantara Power Services").strip()[:200]
                    tgl_t = src.tgl_selesai or src.tgl_mulai or date(int(src.tahun_pelaksanaan or ts.year), 1, 1)
                    tgl_pel_str = _format_pelatihan_period(src.tgl_mulai, src.tgl_selesai, src.tahun_pelaksanaan)
                    nomor_baru = _allocate_unique_eksternal_nomor(db, src.nomor_sertifikat, "P", int(src.id_pelatihan))

                    orig_doc_id = src.id_dokumen
                    orig_qr = src.qr_token
                    if orig_qr:
                        src.qr_token = None
                        db.flush()
                        if db.query(SertifikatEksternal.id_sertifikat_eksternal).filter(
                            SertifikatEksternal.qr_token == orig_qr
                        ).first():
                            orig_qr_assign = None
                        else:
                            orig_qr_assign = orig_qr
                    else:
                        orig_qr_assign = None

                    meta = {
                        "demoted_at": iso_utc(ts),
                        "demoted_by": actor_nid,
                        "source_table": "pelatihan",
                        "source_id": int(src.id_pelatihan),
                        "id_pegawai": int(src.id_pegawai),
                        "nid_asal": peg.nid if peg else None,
                        "email_asli": peg.email_korporat if peg else None,
                        "id_jenis_sertifikasi": None,
                        "nomor_sertifikat_asli": src.nomor_sertifikat,
                        "tahun_asli": int(src.tahun_pelaksanaan) if src.tahun_pelaksanaan is not None else None,
                        "tgl_mulai_asli": src.tgl_mulai.isoformat() if src.tgl_mulai else None,
                        "tgl_selesai_asli": src.tgl_selesai.isoformat() if src.tgl_selesai else None,
                        "qr_token_asal": orig_qr,
                        "file_path_asli": src.file_sertifikat_path,
                        "id_dokumen_asal": int(orig_doc_id) if orig_doc_id else None,
                    }
                    ext = SertifikatEksternal(
                        nomor_sertifikat=nomor_baru,
                        nama_peserta=nama_peserta,
                        nid=ext_nid,
                        instansi=instansi,
                        email=email,
                        no_telepon=None,
                        judul_pelatihan=(src.judul_pelatihan or "Pelatihan Kompetensi").strip()[:255],
                        penyelenggara=peny,
                        divisi_penyelenggara="Training & Development Centre (TDC)",
                        tgl_pelaksanaan=tgl_pel_str[:100] if tgl_pel_str else None,
                        tgl_terbit=tgl_t,
                        kota_terbit=(src.kota_terbit or "Surabaya")[:100],
                        masa_berlaku_tahun=0,
                        tgl_expired=None,
                        status_masa_berlaku="ALWAYS_ACTIVE",
                        predikat=(src.predikat or "Lulus Kompeten")[:100],
                        nama_penandatangan=(src.nama_penandatangan or "").strip()[:150] or None,
                        jabatan_penandatangan=(src.jabatan_penandatangan or "").strip()[:150] or None,
                        unit_penandatangan=(src.unit_penandatangan or "").strip()[:150] or None,
                        include_competencies=False,
                        id_template=src.id_template,
                        id_dokumen=orig_doc_id,
                        id_dokumen_ttd=src.id_dokumen_ttd,
                        qr_token=orig_qr_assign,
                        file_pdf_path=None,
                        catatan=f"[Demote dari Internal] Sumber: Pelatihan #{src.id_pelatihan}",
                        is_revoked=bool(src.is_revoked),
                        source_origin="DEMOTED_INTERNAL_PELATIHAN",
                        kategori_sertifikat="PELATIHAN",
                        source_meta_json=json.dumps(meta, ensure_ascii=False, sort_keys=True),
                        created_by=actor_user_id,
                    )
                    db.add(ext)
                    db.flush()

                    if orig_doc_id:
                        doc_row = db.query(Dokumen).filter(Dokumen.id_dokumen == int(orig_doc_id)).first()
                        if doc_row is not None:
                            doc_row.kategori = "sertifikat_eksternal"
                            doc_row.ref_id = int(ext.id_sertifikat_eksternal)
                            doc_row.id_pegawai = None
                        ext.file_pdf_path = f"/api/sertifikat-eksternal/{ext.id_sertifikat_eksternal}/download-pdf"
                        src.id_dokumen = None
                        src.file_sertifikat_path = None
                    src.deleted_at = ts

                record_audit(
                    aksi="DEMOTE_INTERNAL_KE_EKSTERNAL",
                    entitas="sertifikat_eksternal",
                    entitas_id=str(ext.id_sertifikat_eksternal),
                    rincian=(
                        f"Pindahkan {tbl} #{sid} ('{ext.judul_pelatihan}') ke sertifikat_eksternal "
                        f"#{ext.id_sertifikat_eksternal} ({ext.nama_peserta})"
                    ),
                    user=current_user,
                    request=request,
                    db=db,
                    changes={
                        "source_table": tbl,
                        "source_id": sid,
                        "target_id": int(ext.id_sertifikat_eksternal),
                        "id_dokumen": ext.id_dokumen,
                    },
                )
            db.refresh(ext)
            created_items.append(ext.to_dict())
        except HTTPException as he:
            if len(targets) == 1:
                single_http_exc = he
            errors.append({"source_table": tbl, "source_id": sid, "error": str(he.detail)})
        except IntegrityError as ie:
            errors.append({"source_table": tbl, "source_id": sid, "error": f"Bentrok integritas data: {type(ie).__name__}"})
        except Exception as exc:
            errors.append({"source_table": tbl, "source_id": sid, "error": str(exc)})

    if not created_items:
        db.rollback()
        if single_http_exc is not None:
            raise single_http_exc
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=errors[0]["error"] if errors else "Gagal memindahkan data internal ke eksternal.",
        )

    db.commit()
    return {
        "status": "ok",
        "message": f"{len(created_items)} data internal berhasil dipindahkan ke Sertifikat Eksternal.",
        "total_diproses": len(targets),
        "total_berhasil": len(created_items),
        "total_gagal": len(errors),
        "items": created_items,
        "errors": errors,
    }


