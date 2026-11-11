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

import csv
import copy
import io
import json
import os
import re
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

import pymupdf
from fastapi import HTTPException, status
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from config.database import ROOT_DIR
from config.timeutil import iso_utc, today_wib
from models.sertifikat_eksternal import SertifikatEksternal, TemplateSertifikatEksternal
from models.user import User
from services.dokumen_service import create_dokumen, read_dokumen, _delete_doc_if_orphan

BASE_DIR = ROOT_DIR
_CACHED_DEFAULT_TEMPLATE_BYTES: Optional[bytes] = None
_CACHED_CUSTOM_TEMPLATE_BYTES: Optional[bytes] = None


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
                    # Target 2400 x 1697 (~300 DPI A4 Landscape 841.92 x 595.32 pt)
                    target_w = 2400
                    target_h = int(target_w * 595.32 / 841.92)
                    img_hq = img.resize((target_w, target_h), Image.Resampling.LANCZOS)
                    buf = io.BytesIO()
                    img_hq.save(buf, format="JPEG", quality=93, optimize=True)
                    _CACHED_DEFAULT_TEMPLATE_BYTES = buf.getvalue()
                    return _CACHED_DEFAULT_TEMPLATE_BYTES
                else:
                    with open(p, "rb") as fh:
                        _CACHED_DEFAULT_TEMPLATE_BYTES = fh.read()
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


def get_template_bytes_by_id(db: Optional[Session], id_template: Optional[int]) -> Tuple[bytes, str]:
    """Mengembalikan bytes dan mime_type template berdasarkan id_template spesifik (0 atau None = default)."""
    if not id_template or id_template <= 0:
        return _get_default_template_image_bytes(), "image/jpeg"

    try:
        if db is not None:
            tpl = db.query(TemplateSertifikatEksternal).filter_by(id_template=id_template).first()
            if tpl and tpl.isi_bytes:
                return tpl.isi_bytes, tpl.mime_type or "image/jpeg"
        else:
            from config.database import SessionLocal
            with SessionLocal() as session:
                tpl = session.query(TemplateSertifikatEksternal).filter_by(id_template=id_template).first()
                if tpl and tpl.isi_bytes:
                    return tpl.isi_bytes, tpl.mime_type or "image/jpeg"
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
            if active_tpl and active_tpl.isi_bytes:
                return active_tpl.isi_bytes
        else:
            from config.database import SessionLocal
            with SessionLocal() as session:
                active_tpl = (
                    session.query(TemplateSertifikatEksternal)
                    .filter_by(is_active=True)
                    .order_by(TemplateSertifikatEksternal.id_template.desc())
                    .first()
                )
                if active_tpl and active_tpl.isi_bytes:
                    return active_tpl.isi_bytes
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
            "file_name": active_tpl.file_name,
            "mime_type": active_tpl.mime_type or "image/jpeg",
            "ukuran_bytes": active_tpl.ukuran_bytes,
            "ukuran_formatted": f"{active_tpl.ukuran_bytes / 1024:.1f} KB",
            "lebar_px": active_tpl.lebar_px or 2400,
            "tinggi_px": active_tpl.tinggi_px or 1697,
            "catatan": active_tpl.catatan or "",
            "has_custom_layout": bool(active_tpl.layout_config),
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
        "file_name": "Template desain sertifikat.png",
        "mime_type": "image/jpeg",
        "ukuran_bytes": len(default_bytes),
        "ukuran_formatted": f"{len(default_bytes) / 1024:.1f} KB",
        "lebar_px": 2400,
        "tinggi_px": 1697,
        "catatan": "Template standar resmi PT PLN Nusantara Power Services & Danantara Indonesia",
        "has_custom_layout": False,
        "uploaded_by_name": "Sistem (Default)",
        "created_at": None,
        "updated_at": None,
        "preview_url": "/api/sertifikat-eksternal/template-desain/preview-image",
    }


def get_active_template_image(db: Session) -> Tuple[bytes, str]:
    """Mengembalikan bytes gambar dan mime_type template aktif untuk pratinjau browser."""
    active_tpl = (
        db.query(TemplateSertifikatEksternal)
        .filter_by(is_active=True)
        .order_by(TemplateSertifikatEksternal.id_template.desc())
        .first()
    )
    if active_tpl and active_tpl.isi_bytes:
        return active_tpl.isi_bytes, active_tpl.mime_type or "image/jpeg"
    return _get_default_template_image_bytes(), "image/jpeg"


DEFAULT_CERTIFICATE_LAYOUT: Dict[str, Any] = {
    "nomor": {"x": 420.96, "y": 155.0, "size": 11.5, "align": "center"},
    "cover_nomor_box": False,
    "cover_nomor_rect": {"x1": 330.0, "y1": 144.0, "x2": 512.0, "y2": 159.0},
    "show_subtitle": False,
    "subtitle": {"y": 219.6, "size": 15.0},
    "nama": {"y": 252.0, "size": 28.0},
    "nid": {"y": 273.0, "size": 13.5},
    "instansi": {"y": 285.0, "size": 13.0},
    "recognition": {"y": 300.0, "size": 13.5},
    "judul": {"y": 330.0, "size": 21.0},
    "penyelenggara_div": {"y": 352.0, "size": 13.5},
    "penyelenggara_corp": {"y": 368.0, "size": 13.5},
    "pelaksanaan": {"y": 385.0, "size": 13.5},
    "kota_tgl": {"x": 710.0, "y": 445.0, "size": 11.0, "align": "right"},
    "signer": {
        "y_nama": 455.0,
        "y_jabatan": 472.0,
        "y_unit": 485.0,
        "size_nama": 13.0,
        "size_jabatan": 10.5,
        "size_unit": 10.5,
        "align": "center",
    },
    "cover_signer_box": False,
    "cover_rect": {"x1": 320.0, "y1": 435.0, "x2": 560.0, "y2": 495.0},
}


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


def parse_certificate_layout(sample_bytes: bytes, filename: str = "") -> Dict[str, Any]:
    """
    Menganalisis berkas sampel sertifikat berteks (PDF atau gambar) untuk mengekstrak
    koordinat tata letak teks presisi (nomor, nama, NID, instansi, judul pelatihan, atasan, tanggal).
    Blok kompetensi ('competencies acquired') secara eksplisit diabaikan sesuai spesifikasi.
    """
    layout = copy.deepcopy(DEFAULT_CERTIFICATE_LAYOUT)
    if not sample_bytes:
        return layout

    is_pdf = filename.lower().endswith(".pdf") or sample_bytes.startswith(b"%PDF-")
    if not is_pdf:
        return layout

    try:
        doc = pymupdf.open(stream=sample_bytes, filetype="pdf")
        if len(doc) == 0:
            return layout
        page = doc[0]
        d = page.get_text("dict")
        doc.close()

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
                            spans.append({
                                "text": txt,
                                "x": round(s["origin"][0], 1),
                                "y": round(s["origin"][1], 1),
                                "size": round(s["size"], 1),
                                "font": s.get("font", ""),
                                "flags": s.get("flags", 0),
                            })

        found_subtitle = None
        found_name = None
        found_recognition = None

        # 1. Nomor sertifikat
        for s in spans:
            if (re.search(r"\d+/[A-Z0-9\-_/]+", s["text"]) or s["text"].lower().startswith("no")) and s["y"] < 200.0:
                if 260.0 <= s["x"] <= 580.0:
                    layout["nomor"] = {"x": 420.96, "y": s["y"], "size": s["size"], "align": "center"}
                    layout["cover_nomor_box"] = False
                    layout["cover_nomor_rect"] = {"x1": 330.0, "y1": 144.0, "x2": 512.0, "y2": 159.0}
                else:
                    layout["nomor"] = {"x": 420.96, "y": 155.0, "size": 11.5, "align": "center"}
                    layout["cover_nomor_box"] = False
                    layout["cover_nomor_rect"] = {"x1": 330.0, "y1": 144.0, "x2": 512.0, "y2": 159.0}
                break

        # 2. Subtitle ("This certificate is proudly presented to" / "Sertifikat ini diberikan kepada")
        sub_keywords = [
            "presented to", "proudly", "certificate is", "diberikan kepada",
            "sertifikat ini", "dianugerahkan", "diberikan sebagai", "dengan bangga"
        ]
        for s in spans:
            lower = s["text"].lower()
            if any(k in lower for k in sub_keywords):
                layout["subtitle"] = {"y": s["y"], "size": s["size"]}
                found_subtitle = s
                break
        layout["show_subtitle"] = False

        # 3. Nama Peserta (span setelah subtitle dengan font size besar / bold)
        sub_y = found_subtitle["y"] if found_subtitle else 219.6
        cand_names = [s for s in spans if sub_y < s["y"] < sub_y + 80.0]
        if cand_names:
            best_name = max(cand_names, key=lambda s: s["size"])
            layout["nama"] = {"y": best_name["y"], "size": best_name["size"]}
            found_name = best_name

        # 4. Recognition ("In recognition of..." / "Atas partisipasi...")
        rec_keywords = [
            "recognition of", "completion of", "atas partisipasi", "dalam rangka",
            "telah menyelesaikan", "atas kelulusan", "telah mengikuti", "atas keberhasilan"
        ]
        for s in spans:
            lower = s["text"].lower()
            if any(k in lower for k in rec_keywords):
                layout["recognition"] = {"y": s["y"], "size": s["size"]}
                found_recognition = s
                break

        rec_y = found_recognition["y"] if found_recognition else 300.5
        name_y = found_name["y"] if found_name else 257.5

        # 5. NID & Instansi (spans antara nama dan recognition)
        middle_spans = [s for s in spans if name_y < s["y"] < rec_y]
        for s in middle_spans:
            if re.search(r"^\d{4,}[A-Z0-9]*$", s["text"]) or "nid" in s["text"].lower():
                layout["nid"] = {"y": s["y"], "size": s["size"]}
            else:
                layout["instansi"] = {"y": s["y"], "size": s["size"]}

        # 6. Judul Pelatihan (span setelah recognition)
        cand_titles = [s for s in spans if rec_y < s["y"] < rec_y + 80.0]
        if cand_titles:
            best_title = max(cand_titles, key=lambda s: s["size"])
            layout["judul"] = {"y": best_title["y"], "size": best_title["size"]}

        # 7. Penyelenggara & Tanggal Pelaksanaan
        peny_div_keywords = ["conducted by", "training development", "diselenggarakan oleh", "divisi", "tdc"]
        peny_corp_keywords = ["pt pln", "nusantara power", "pln np", "persero"]
        pelaksanaan_keywords = ["held on", "pelaksanaan", "tanggal pelaksanaan", "pada tanggal", "berlangsung"]

        for s in spans:
            lower = s["text"].lower()
            if any(k in lower for k in peny_div_keywords):
                layout["penyelenggara_div"] = {"y": s["y"], "size": s["size"]}
            elif any(k in lower for k in peny_corp_keywords):
                layout["penyelenggara_corp"] = {"y": s["y"], "size": s["size"]}
            elif any(k in lower for k in pelaksanaan_keywords):
                layout["pelaksanaan"] = {"y": s["y"], "size": s["size"]}

        # 8. Kota & Tanggal Terbit (kanan bawah)
        for s in spans:
            if s["x"] > 450.0 and s["y"] >= 400.0 and any(m.lower() in s["text"].lower() for m in INDONESIA_MONTHS if m):
                safe_y = min(s["y"], 450.0) if s["y"] > 500.0 else s["y"]
                layout["kota_tgl"] = {"x": 710.0, "y": safe_y, "size": s["size"], "align": "right"}
                break

        # 9. Penandatangan (Atasan) di bagian bawah
        bottom_spans = [
            s for s in spans
            if 400.0 <= s["y"] <= 530.0
            and not (s["x"] > 550.0 and any(m.lower() in s["text"].lower() for m in INDONESIA_MONTHS if m))
        ]
        title_keywords = ["director", "direktur", "manager", "kepala", "general manager", "vice president", "human capital"]
        found_signer_title = None
        for s in bottom_spans:
            lower = s["text"].lower()
            if any(k in lower for k in title_keywords):
                found_signer_title = s
                break

        if found_signer_title:
            y_title = min(found_signer_title["y"], 475.0)
            names_above = [s for s in bottom_spans if y_title - 35.0 <= s["y"] < y_title]
            if names_above:
                best_signer_name = max(names_above, key=lambda s: s["size"])
                layout["signer"]["y_nama"] = min(best_signer_name["y"], 455.0)
                layout["signer"]["size_nama"] = best_signer_name["size"]
            else:
                layout["signer"]["y_nama"] = y_title - 17.0
            layout["signer"]["y_jabatan"] = y_title
            layout["signer"]["size_jabatan"] = found_signer_title["size"]

            units_below = [s for s in bottom_spans if y_title < s["y"] <= y_title + 25.0]
            if units_below:
                best_unit = units_below[0]
                layout["signer"]["y_unit"] = min(best_unit["y"], 488.0)
                layout["signer"]["size_unit"] = best_unit["size"]
            else:
                layout["signer"]["y_unit"] = min(y_title + 13.0, 488.0)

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
    sample_bytes: Optional[bytes] = None,
    sample_filename: Optional[str] = None,
    current_user: Optional[Dict[str, Any]] = None,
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
            doc = pymupdf.open(stream=file_bytes, filetype="pdf")
            if len(doc) == 0:
                raise ValueError("Berkas PDF template kosong atau tidak memiliki halaman.")
            page = doc[0]
            rect = page.rect
            if rect.width < rect.height:
                doc.close()
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Template PDF harus berorientasi mendatar (Landscape). Dimensi halaman yang diunggah: {rect.width:.1f}x{rect.height:.1f} pt."
                )
            # Render halaman 1 PDF ke gambar resolusi tinggi 300 DPI
            pix = page.get_pixmap(dpi=300, alpha=False)
            img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
            doc.close()
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Berkas PDF template tidak valid atau rusak: {str(exc)}"
            )
    else:
        try:
            img = Image.open(io.BytesIO(file_bytes))
            img.verify()
            # Buka kembali untuk processing
            img = Image.open(io.BytesIO(file_bytes))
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

    # Target 2400 x 1697 (~300 DPI A4 Landscape 841.92 x 595.32 pt)
    target_w = 2400
    target_h = int(target_w * 595.32 / 841.92)  # 1697 px
    img_opt = img_rgb.resize((target_w, target_h), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    img_opt.save(buf, format="JPEG", quality=94, optimize=True)
    processed_bytes = buf.getvalue()

    # Ekstrak tata letak dari berkas sampel berteks atau gunakan tata letak baku
    if sample_bytes:
        layout_dict = parse_certificate_layout(sample_bytes, sample_filename or "sample.pdf")
    else:
        # Gunakan tata letak baseline standar untuk template baru yang belum disesuaikan
        layout_dict = copy.deepcopy(DEFAULT_CERTIFICATE_LAYOUT)

    if not layout_dict:
        layout_dict = copy.deepcopy(DEFAULT_CERTIFICATE_LAYOUT)

    # Pastikan kotak penutup tanda tangan dan nomor nonaktif secara default pada template kustom baru
    if "cover_signer_box" not in layout_dict:
        layout_dict["cover_signer_box"] = False
    if "cover_nomor_box" not in layout_dict:
        layout_dict["cover_nomor_box"] = False
    if "cover_nomor_rect" not in layout_dict:
        layout_dict["cover_nomor_rect"] = {"x1": 330.0, "y1": 144.0, "x2": 512.0, "y2": 159.0}
    if "show_subtitle" not in layout_dict:
        layout_dict["show_subtitle"] = False

    layout_cfg_json = json.dumps(layout_dict)

    # Nonaktifkan template sebelumnya
    db.query(TemplateSertifikatEksternal).filter_by(is_active=True).update({"is_active": False})

    nama = nama_template.strip() or f"Desain Template ({filename})"
    new_tpl = TemplateSertifikatEksternal(
        nama_template=nama,
        file_name=filename,
        mime_type="image/jpeg",
        ukuran_bytes=len(processed_bytes),
        isi_bytes=processed_bytes,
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
    try:
        from services.audit_service import log_audit
        log_audit(
            db,
            current_user,
            "UPLOAD_TEMPLATE",
            "template_sertifikat_eksternal",
            str(new_tpl.id_template),
            f"Upload template desain sertifikat baru: '{nama}' ({filename}, {len(processed_bytes)} bytes)"
        )
    except Exception:
        pass

    return get_active_template_info(db)


def reset_to_default_template(db: Session, current_user: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Mereset template desain kembali ke template standar resmi korporat bawaan sistem."""
    db.query(TemplateSertifikatEksternal).filter_by(is_active=True).update({"is_active": False})
    db.commit()
    clear_template_cache()

    try:
        from services.audit_service import log_audit
        log_audit(
            db,
            current_user,
            "RESET_TEMPLATE",
            "template_sertifikat_eksternal",
            "default",
            "Reset template desain sertifikat kembali ke template resmi korporat bawaan sistem"
        )
    except Exception:
        pass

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
            "uploaded_by_name": "Sistem (Default)",
            "created_at": None,
            "preview_url": "/api/sertifikat-eksternal/template-desain/0/preview-image",
        }
    ]

    custom_templates = db.query(TemplateSertifikatEksternal).order_by(TemplateSertifikatEksternal.id_template.desc()).all()
    user_ids = {t.uploaded_by for t in custom_templates if t.uploaded_by}
    user_map = {}
    if user_ids:
        users = db.query(User).filter(User.id_user.in_(user_ids)).all()
        for u in users:
            name = (u.pegawai.nama_lengkap if u.pegawai and u.pegawai.nama_lengkap else u.username_nid) or "Pengguna"
            user_map[u.id_user] = name

    for tpl in custom_templates:
        items.append({
            "id_template": tpl.id_template,
            "nama_template": tpl.nama_template,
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
            "uploaded_by_name": user_map.get(tpl.uploaded_by, "Administrator"),
            "created_at": iso_utc(tpl.created_at),
            "updated_at": iso_utc(tpl.updated_at),
            "preview_url": f"/api/sertifikat-eksternal/template-desain/{tpl.id_template}/preview-image",
        })

    return items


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

    try:
        from services.audit_service import log_audit
        log_audit(
            db,
            current_user,
            "ACTIVATE_TEMPLATE",
            "template_sertifikat_eksternal",
            str(id_template),
            f"Mengaktifkan template desain: '{tpl.nama_template}' (ID {id_template})"
        )
    except Exception:
        pass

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
    db.delete(tpl)
    db.commit()

    if was_active:
        clear_template_cache()
        # Jika template aktif yang dihapus, otomatis aktifkan template tersimpan terbaru berikutnya jika ada
        remaining = db.query(TemplateSertifikatEksternal).order_by(TemplateSertifikatEksternal.id_template.desc()).first()
        if remaining:
            remaining.is_active = True
            db.commit()

    try:
        from services.audit_service import log_audit
        log_audit(
            db,
            current_user,
            "DELETE_TEMPLATE",
            "template_sertifikat_eksternal",
            str(id_template),
            f"Menghapus template desain: '{nama}' (ID {id_template})"
        )
    except Exception:
        pass

    return {"message": f"Template '{nama}' berhasil dihapus."}


def get_template_layout(db: Session, id_template: int) -> Dict[str, Any]:
    """Mengambil konfigurasi tata letak teks untuk template tertentu (0 = bawaan resmi)."""
    base_layout = copy.deepcopy(DEFAULT_CERTIFICATE_LAYOUT)
    if id_template <= 0:
        # Template bawaan korporat legacy memiliki teks dummy nomor '273/TDC...', tutupi secara default
        base_layout["cover_nomor_box"] = True
        return base_layout

    tpl = db.query(TemplateSertifikatEksternal).filter_by(id_template=id_template).first()
    if not tpl:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Template tidak ditemukan.")

    if tpl.layout_config:
        try:
            stored = json.loads(tpl.layout_config)
            _merge_layout_dicts(base_layout, stored)
            return base_layout
        except Exception:
            pass

    return base_layout


def update_template_layout(
    db: Session,
    id_template: int,
    layout_data: Dict[str, Any],
    current_user: Optional[Dict[str, Any]] = None,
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

    base_layout = copy.deepcopy(DEFAULT_CERTIFICATE_LAYOUT)
    _merge_layout_dicts(base_layout, layout_data)

    tpl.layout_config = json.dumps(base_layout)
    db.commit()

    try:
        from services.audit_service import log_audit
        log_audit(
            db,
            current_user,
            "UPDATE_TEMPLATE_LAYOUT",
            "template_sertifikat_eksternal",
            str(id_template),
            f"Memperbarui tata letak teks untuk template: '{tpl.nama_template}' (ID {id_template})"
        )
    except Exception:
        pass

    return {
        "id_template": tpl.id_template,
        "nama_template": tpl.nama_template,
        "layout_config": base_layout,
    }


def generate_preview_for_template(
    db: Session,
    id_template: int,
    layout_override: Optional[Dict[str, Any]] = None,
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
        "kota_terbit": "Surabaya",
        "nama_penandatangan": "WILLY SISKA",
        "jabatan_penandatangan": "Director Human Capital",
        "unit_penandatangan": "PT PLN Nusantara Power Services",
        "id_template": id_template,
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


def generate_certificate_pdf(data: Dict[str, Any], db: Optional[Session] = None) -> bytes:
    """
    Menghasilkan file PDF Sertifikat A4 Landscape (841.92 x 595.32 pt)
    berdasarkan background template desain aktif (kustom di DB atau bawaan korporat)
    dan koordinat tata letak presisi yang dapat dipelajari secara dinamis dari sampel
    atau disesuaikan melalui editor tata letak per template.
    Blok kompetensi ('competencies acquired') secara eksplisit ditiadakan.
    """
    doc = pymupdf.open()
    page = doc.new_page(width=841.92, height=595.32)

    # 1. Background Image (Presisi A4 Landscape murni tanpa margin)
    id_tpl = data.get("id_template")
    bg_bytes = _get_template_image_bytes(db=db, id_template=id_tpl)
    page.insert_image(pymupdf.Rect(0, 0, 841.92, 595.32), stream=bg_bytes)

    # 2. Muat konfigurasi tata letak dinamis per template
    cfg = copy.deepcopy(DEFAULT_CERTIFICATE_LAYOUT)
    override = data.get("layout_override")
    if override and isinstance(override, dict):
        _merge_layout_dicts(cfg, override)
    elif db:
        if id_tpl is not None and str(id_tpl).strip() != "":
            try:
                id_int = int(id_tpl)
                if id_int == 0:
                    cfg = get_default_layout_config()
                    cfg["cover_nomor_box"] = True  # template legacy bawaan memiliki teks dummy nomor
                else:
                    tpl_obj = db.query(TemplateSertifikatEksternal).filter_by(id_template=id_int).first()
                    if tpl_obj and tpl_obj.layout_config:
                        stored = json.loads(tpl_obj.layout_config)
                        _merge_layout_dicts(cfg, stored)
            except Exception:
                pass
        else:
            active_tpl = db.query(TemplateSertifikatEksternal).filter_by(is_active=True).first()
            if active_tpl and active_tpl.layout_config:
                try:
                    stored = json.loads(active_tpl.layout_config)
                    _merge_layout_dicts(cfg, stored)
                except Exception:
                    pass

    # Ambil koordinat & parameter teks
    cfg_nomor = cfg.get("nomor", {})
    pos_nomor_x = float(cfg_nomor.get("x", 420.96))
    pos_nomor_y = float(cfg_nomor.get("y", 155.0))
    pos_nomor_size = float(cfg_nomor.get("size", 11.5))
    pos_nomor_align = cfg_nomor.get("align", "center")

    cfg_sub = cfg.get("subtitle", {})
    pos_sub_y = float(cfg_sub.get("y", 219.6))
    pos_sub_size = float(cfg_sub.get("size", 15.0))
    show_subtitle = bool(cfg.get("show_subtitle", False))

    cfg_nama = cfg.get("nama", {})
    pos_nama_y = float(cfg_nama.get("y", 252.0))
    pos_nama_size = float(cfg_nama.get("size", 28.0))

    cfg_nid = cfg.get("nid", {})
    pos_nid_y = float(cfg_nid.get("y", 273.0))
    pos_nid_size = float(cfg_nid.get("size", 13.5))

    cfg_instansi = cfg.get("instansi", {})
    pos_instansi_y = float(cfg_instansi.get("y", 285.0))
    pos_instansi_size = float(cfg_instansi.get("size", 13.0))

    cfg_rec = cfg.get("recognition", {})
    pos_rec_y = float(cfg_rec.get("y", 300.0))
    pos_rec_size = float(cfg_rec.get("size", 13.5))

    cfg_judul = cfg.get("judul", {})
    pos_judul_y = float(cfg_judul.get("y", 330.0))
    pos_judul_size = float(cfg_judul.get("size", 21.0))

    cfg_peny_div = cfg.get("penyelenggara_div", {})
    pos_penyelenggara_div_y = float(cfg_peny_div.get("y", 352.0))
    pos_penyelenggara_div_size = float(cfg_peny_div.get("size", 13.5))

    cfg_peny_corp = cfg.get("penyelenggara_corp", {})
    pos_penyelenggara_corp_y = float(cfg_peny_corp.get("y", 368.0))
    pos_penyelenggara_corp_size = float(cfg_peny_corp.get("size", 13.5))

    cfg_pelaksanaan = cfg.get("pelaksanaan", {})
    pos_pelaksanaan_y = float(cfg_pelaksanaan.get("y", 385.0))
    pos_pelaksanaan_size = float(cfg_pelaksanaan.get("size", 13.5))

    cfg_kota = cfg.get("kota_tgl", {})
    pos_kota_x = float(cfg_kota.get("x", 710.0))
    pos_kota_y = float(cfg_kota.get("y", 445.0))
    pos_kota_size = float(cfg_kota.get("size", 11.0))
    pos_kota_align = cfg_kota.get("align", "right")

    cfg_signer = cfg.get("signer", {})
    pos_signer_nama_y = float(cfg_signer.get("y_nama", 455.0))
    pos_signer_jabatan_y = float(cfg_signer.get("y_jabatan", 472.0))
    pos_signer_unit_y = float(cfg_signer.get("y_unit", 485.0))
    pos_signer_nama_size = float(cfg_signer.get("size_nama", 13.0))
    pos_signer_jabatan_size = float(cfg_signer.get("size_jabatan", 10.5))
    pos_signer_unit_size = float(cfg_signer.get("size_unit", 10.5))
    pos_signer_align = cfg_signer.get("align", "center")
    pos_signer_x = float(cfg_signer.get("x", 420.96)) if "x" in cfg_signer else None

    # Helper untuk teks rata tengah presisi
    def draw_centered(y: float, text: str, fontsize: float, fontname: str = "helv",
                      color: Tuple[float, float, float] = (0.1, 0.1, 0.1)):
        if not text:
            return
        font = pymupdf.Font(fontname=fontname)
        w = font.text_length(text, fontsize=fontsize)
        x = (841.92 - w) / 2
        page.insert_text((x, y), text, fontsize=fontsize, fontname=fontname, color=color)

    font_bold = pymupdf.Font(fontname="hebo")

    # 3. Nomor Sertifikat
    # Tutupi area nomor dummy jika cover_nomor_box aktif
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
        if pos_nomor_align == "right":
            w_nom = font_bold.text_length(nomor, fontsize=pos_nomor_size)
            page.insert_text((pos_nomor_x - w_nom, pos_nomor_y), nomor, fontsize=pos_nomor_size, fontname="hebo", color=(0.05, 0.05, 0.05))
        elif pos_nomor_align == "center":
            draw_centered(pos_nomor_y, nomor, pos_nomor_size, "hebo", (0.05, 0.05, 0.05))
        else:
            page.insert_text((pos_nomor_x, pos_nomor_y), nomor, fontsize=pos_nomor_size, fontname="hebo", color=(0.05, 0.05, 0.05))

    # 4. Subtitle / Pengantar (Hanya dicetak jika diaktifkan di konfigurasi layout)
    if show_subtitle:
        draw_centered(pos_sub_y, "This certificate is proudly presented to", pos_sub_size, "helv", (0.05, 0.05, 0.05))

    # 5. Nama Peserta (Navy PLN NPS)
    nama = str(data.get("nama_peserta") or "NAMA PESERTA").strip().upper()
    name_size = pos_nama_size
    w_name = font_bold.text_length(nama, fontsize=name_size)
    if w_name > 520.0:
        name_size = max(pos_nama_size - 7.0, 16.0)
    elif w_name > 420.0:
        name_size = max(pos_nama_size - 4.0, 18.0)
    draw_centered(pos_nama_y, nama, name_size, "hebo", (0.04, 0.15, 0.32))

    # 6. NID & Instansi Peserta
    nid = str(data.get("nid") or "").strip()
    instansi = str(data.get("instansi") or "").strip()

    if nid and instansi:
        draw_centered(pos_nid_y - 2.0, nid, pos_nid_size, "hebo", (0.15, 0.15, 0.15))
        inst_y = pos_instansi_y if pos_instansi_y != 285.0 else (pos_nid_y + 11.5)
        draw_centered(inst_y, instansi.upper(), pos_instansi_size, "helv", (0.25, 0.25, 0.25))
    elif nid:
        draw_centered(pos_nid_y, nid, pos_nid_size, "hebo", (0.15, 0.15, 0.15))
    elif instansi:
        draw_centered(pos_nid_y, instansi.upper(), pos_instansi_size, "hebo", (0.2, 0.2, 0.2))

    # 7. Recognition Statement
    draw_centered(pos_rec_y, "In recognition of the successful completion of the:", pos_rec_size, "helv", (0.05, 0.05, 0.05))

    # 8. Judul Program Pelatihan (Navy PLN)
    judul = str(data.get("judul_pelatihan") or "PELATIHAN KOMPETENSI").strip().upper()
    w_judul = font_bold.text_length(judul, fontsize=pos_judul_size)
    if w_judul > 620.0:
        words = judul.split(" ")
        mid = len(words) // 2
        line1 = " ".join(words[:mid])
        line2 = " ".join(words[mid:])
        draw_centered(pos_judul_y - (pos_judul_size * 0.4), line1, max(pos_judul_size * 0.82, 14.0), "hebo", (0.04, 0.15, 0.32))
        draw_centered(pos_judul_y + (pos_judul_size * 0.5), line2, max(pos_judul_size * 0.82, 14.0), "hebo", (0.04, 0.15, 0.32))
    else:
        title_size = pos_judul_size if w_judul <= 540.0 else max(pos_judul_size - 3.0, 16.0)
        draw_centered(pos_judul_y, judul, title_size, "hebo", (0.04, 0.15, 0.32))

    # 9. Penyelenggara
    penyelenggara_div = str(data.get("divisi_penyelenggara") or "Training Development Centre").strip()
    penyelenggara_corp = str(data.get("penyelenggara") or "PT PLN Nusantara Power Services").strip()
    draw_centered(pos_penyelenggara_div_y, f"Conducted by the {penyelenggara_div}", pos_penyelenggara_div_size, "helv", (0.05, 0.05, 0.05))
    draw_centered(pos_penyelenggara_corp_y, penyelenggara_corp, pos_penyelenggara_corp_size, "helv", (0.05, 0.05, 0.05))

    # 10. Tanggal Pelaksanaan
    tgl_pelaksanaan = str(data.get("tgl_pelaksanaan") or "").strip()
    if tgl_pelaksanaan:
        draw_centered(pos_pelaksanaan_y, f"Held on : {tgl_pelaksanaan}", pos_pelaksanaan_size, "helv", (0.05, 0.05, 0.05))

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
    if pos_kota_align == "center":
        draw_centered(pos_kota_y, city_date_text, pos_kota_size, "hebo", (0.05, 0.05, 0.05))
    elif pos_kota_align == "left":
        page.insert_text((pos_kota_x, pos_kota_y), city_date_text, fontsize=pos_kota_size, fontname="hebo", color=(0.05, 0.05, 0.05))
    else:
        w_cd = font_bold.text_length(city_date_text, fontsize=pos_kota_size)
        page.insert_text((pos_kota_x - w_cd, pos_kota_y), city_date_text, fontsize=pos_kota_size, fontname="hebo", color=(0.05, 0.05, 0.05))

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

    if pos_signer_align == "center":
        draw_centered(pos_signer_nama_y, nama_signer, pos_signer_nama_size, "hebo", (0.04, 0.15, 0.32))
        w_signer = font_bold.text_length(nama_signer, fontsize=pos_signer_nama_size)
        line_w = max(w_signer * 0.9, 120.0)
        line_x1 = (841.92 - line_w) / 2
        line_x2 = (841.92 + line_w) / 2
        page.draw_line(pymupdf.Point(line_x1, pos_signer_nama_y + 6.0), pymupdf.Point(line_x2, pos_signer_nama_y + 6.0), color=(0.85, 0.65, 0.15), width=1.2)
        draw_centered(pos_signer_jabatan_y, jabatan_signer, pos_signer_jabatan_size, "helv", (0.2, 0.2, 0.2))
        draw_centered(pos_signer_unit_y, unit_signer, pos_signer_unit_size, "helv", (0.04, 0.15, 0.32))
    else:
        sx = pos_signer_x or 600.0
        page.insert_text((sx, pos_signer_nama_y), nama_signer, fontsize=pos_signer_nama_size, fontname="hebo", color=(0.04, 0.15, 0.32))
        w_signer = font_bold.text_length(nama_signer, fontsize=pos_signer_nama_size)
        page.draw_line(pymupdf.Point(sx, pos_signer_nama_y + 6.0), pymupdf.Point(sx + max(w_signer, 100.0), pos_signer_nama_y + 6.0), color=(0.85, 0.65, 0.15), width=1.2)
        page.insert_text((sx, pos_signer_jabatan_y), jabatan_signer, fontsize=pos_signer_jabatan_size, fontname="helv", color=(0.2, 0.2, 0.2))
        page.insert_text((sx, pos_signer_unit_y), unit_signer, fontsize=pos_signer_unit_size, fontname="helv", color=(0.04, 0.15, 0.32))

    pdf_bytes = doc.tobytes(garbage=4, deflate=True, clean=True)
    doc.close()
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


def add_years_safe(d: date, years: int) -> date:
    """Menambahkan sejumlah tahun ke tanggal dengan penanganan tahun kabisat (leap year)."""
    try:
        return d.replace(year=d.year + years)
    except ValueError:
        # 29 Februari ke tahun non-kabisat dialihkan ke 28 Februari
        return d.replace(year=d.year + years, day=28)


add_years_safely = add_years_safe


def create_single_certificate(db: Session, payload: Dict[str, Any], current_user: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Membuat 1 sertifikat eksternal, meng-generate PDF, dan menyimpannya di DB."""
    nama_peserta = (payload.get("nama_peserta") or "").strip()
    if not nama_peserta:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Nama peserta wajib diisi.")

    instansi = (payload.get("instansi") or "").strip()
    if not instansi:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Instansi / Perusahaan asal peserta wajib diisi.")

    judul_pelatihan = (payload.get("judul_pelatihan") or "").strip()
    if not judul_pelatihan:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Judul pelatihan wajib diisi.")

    tgl_terbit = _parse_date(payload.get("tgl_terbit")) or today_wib()
    masa_berlaku_tahun = int(payload.get("masa_berlaku_tahun") or 0)

    # Hitung expired & status
    if masa_berlaku_tahun > 0:
        tgl_expired = add_years_safe(tgl_terbit, masa_berlaku_tahun)
        today = today_wib()
        status_masa = "EXPIRED" if tgl_expired < today else "AKTIF"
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
    id_template_val = int(id_tpl) if id_tpl and str(id_tpl).isdigit() and int(id_tpl) > 0 else None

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
        nama_penandatangan=(payload.get("nama_penandatangan") or "WILLY SISKA").strip(),
        jabatan_penandatangan=(payload.get("jabatan_penandatangan") or "Director Human Capital").strip(),
        unit_penandatangan=(payload.get("unit_penandatangan") or "PT PLN Nusantara Power Services").strip(),
        include_competencies=False,
        id_template=id_template_val,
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
        "id_template": cert_record.id_template,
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
    try:
        from services.audit_service import log_audit
        log_audit(db, current_user, "CREATE", "sertifikat_eksternal", str(cert_record.id_sertifikat_eksternal),
                  f"Generate sertifikat eksternal {nomor} ({nama_peserta} - {instansi})")
    except Exception:
        pass

    return cert_record.to_dict()


def get_certificate(db: Session, id_cert: int) -> Dict[str, Any]:
    """Mengambil 1 objek sertifikat eksternal berdasarkan ID."""
    cert = db.query(SertifikatEksternal).filter_by(id_sertifikat_eksternal=id_cert).first()
    if not cert:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Sertifikat eksternal tidak ditemukan.")
    return cert.to_dict()


def update_certificate(
    db: Session,
    id_cert: int,
    data: Dict[str, Any],
    current_user: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Memperbarui data peserta/sertifikat/atasan dan meregenerasi PDF secara konsisten."""
    import hashlib
    from models import Dokumen

    cert = db.query(SertifikatEksternal).filter_by(id_sertifikat_eksternal=id_cert).first()
    if not cert:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Sertifikat eksternal tidak ditemukan.")

    nama_peserta = (data.get("nama_peserta") or cert.nama_peserta).strip()
    instansi = (data.get("instansi") or cert.instansi).strip()
    judul_pelatihan = (data.get("judul_pelatihan") or cert.judul_pelatihan).strip()
    if not nama_peserta:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Nama lengkap peserta wajib diisi.")
    if not instansi:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Instansi / Perusahaan asal wajib diisi.")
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
        cert.nomor_sertifikat = nomor

    # Tanggal terbit & masa berlaku
    tgl_terbit_raw = data.get("tgl_terbit")
    tgl_terbit = _parse_date(tgl_terbit_raw) if tgl_terbit_raw else cert.tgl_terbit
    if not tgl_terbit:
        tgl_terbit = cert.tgl_terbit

    masa_berlaku_tahun = int(data.get("masa_berlaku_tahun", cert.masa_berlaku_tahun) or 0)
    if masa_berlaku_tahun > 0:
        tgl_expired = add_years_safe(tgl_terbit, masa_berlaku_tahun)
        status_masa = "EXPIRED" if tgl_expired < today_wib() else "AKTIF"
    else:
        tgl_expired = None
        status_masa = "ALWAYS_ACTIVE"

    cert.nama_peserta = nama_peserta
    cert.instansi = instansi
    cert.judul_pelatihan = judul_pelatihan
    if "nid" in data:
        cert.nid = (data.get("nid") or "").strip() or None
    cert.email = (data.get("email") or "").strip() or None
    cert.no_telepon = (data.get("no_telepon") or "").strip() or None
    cert.tgl_pelaksanaan = (data.get("tgl_pelaksanaan") or "").strip()
    cert.tgl_terbit = tgl_terbit
    cert.kota_terbit = (data.get("kota_terbit") or cert.kota_terbit or "Surabaya").strip()
    cert.masa_berlaku_tahun = masa_berlaku_tahun
    cert.tgl_expired = tgl_expired
    cert.status_masa_berlaku = status_masa
    cert.predikat = (data.get("predikat") or cert.predikat or "Lulus Kompeten").strip()
    cert.nama_penandatangan = (data.get("nama_penandatangan") or cert.nama_penandatangan or "WILLY SISKA").strip()
    cert.jabatan_penandatangan = (data.get("jabatan_penandatangan") or cert.jabatan_penandatangan or "Director Human Capital").strip()
    cert.unit_penandatangan = (data.get("unit_penandatangan") or cert.unit_penandatangan or "PT PLN Nusantara Power Services").strip()

    if "id_template" in data:
        id_tpl = data.get("id_template")
        cert.id_template = int(id_tpl) if id_tpl and str(id_tpl).isdigit() and int(id_tpl) > 0 else None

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
        "id_template": cert.id_template,
    }
    raw_pdf = generate_certificate_pdf(pdf_data, db=db)

    clean_nama = re.sub(r'[^a-zA-Z0-9]', '_', cert.nama_peserta)
    clean_nomor = re.sub(r'[^a-zA-Z0-9]', '_', cert.nomor_sertifikat)
    file_name = f"SERT_EKS_{clean_nama}_{clean_nomor}.pdf"
    uploader_id = current_user.get("id_user") if current_user else None
    sha_hash = hashlib.sha256(raw_pdf).hexdigest()

    if cert.id_dokumen:
        doc_row = db.query(Dokumen).filter_by(id_dokumen=cert.id_dokumen).first()
        if doc_row:
            doc_row.file_name = file_name
            doc_row.isi = raw_pdf
            doc_row.ukuran = len(raw_pdf)
            doc_row.ukuran_asli = len(raw_pdf)
            doc_row.sha256 = sha_hash
            doc_row.uploaded_by = uploader_id
        else:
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
    else:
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
    db.commit()
    db.refresh(cert)

    try:
        from services.audit_service import log_audit
        log_audit(db, current_user, "UPDATE", "sertifikat_eksternal", str(cert.id_sertifikat_eksternal),
                  f"Koreksi sertifikat eksternal {cert.nomor_sertifikat} ({cert.nama_peserta} - Atasan: {cert.nama_penandatangan})")
    except Exception:
        pass

    return cert.to_dict()


def bulk_create_certificates(
    db: Session,
    rows: List[Dict[str, Any]],
    default_meta: Dict[str, Any],
    current_user: Optional[Dict[str, Any]] = None
) -> Dict[str, Any]:
    """Memproses banyak peserta eksternal dari CSV/Excel sekaligus."""
    if not rows:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Tidak ada baris data peserta yang valid.")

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
            nama_signer = row.get("nama_penandatangan") or default_meta.get("nama_penandatangan") or "WILLY SISKA"
            jabatan_signer = row.get("jabatan_penandatangan") or default_meta.get("jabatan_penandatangan") or "Director Human Capital"
            unit_signer = row.get("unit_penandatangan") or default_meta.get("unit_penandatangan") or "PT PLN Nusantara Power Services"
            id_tpl = row.get("id_template") or default_meta.get("id_template")

            if not nama or not str(nama).strip():
                errors.append(f"Baris #{idx}: Nama peserta kosong.")
                continue
            if not instansi or not str(instansi).strip():
                instansi = default_meta.get("instansi") or "Eksternal"
            if not judul or not str(judul).strip():
                errors.append(f"Baris #{idx} ({nama}): Judul pelatihan kosong.")
                continue

            item_payload = {
                "nama_peserta": str(nama).strip(),
                "nid": str(row.get("nid") or row.get("nip") or "").strip() or None,
                "instansi": str(instansi).strip(),
                "email": str(row.get("email") or "").strip() or None,
                "no_telepon": str(row.get("no_telepon") or row.get("telepon") or "").strip() or None,
                "judul_pelatihan": str(judul).strip(),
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
            }
            res = create_single_certificate(db, item_payload, current_user)
            created_items.append(res)
        except Exception as e:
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
    page: int = 1,
    per_page: int = 20,
) -> Dict[str, Any]:
    """Mengambil daftar sertifikat eksternal dengan filter lengkap dan ringkasan statistik KPI."""
    query = db.query(SertifikatEksternal)

    if q and q.strip():
        term = f"%{q.strip()}%"
        query = query.filter(
            or_(
                SertifikatEksternal.nama_peserta.ilike(term),
                SertifikatEksternal.nomor_sertifikat.ilike(term),
                SertifikatEksternal.instansi.ilike(term),
                SertifikatEksternal.judul_pelatihan.ilike(term),
            )
        )

    if judul and judul.strip():
        query = query.filter(SertifikatEksternal.judul_pelatihan == judul.strip())

    if instansi and instansi.strip():
        query = query.filter(SertifikatEksternal.instansi == instansi.strip())

    if status_filter and status_filter.strip():
        sf = status_filter.strip().upper()
        if sf == "AKTIF":
            query = query.filter(SertifikatEksternal.status_masa_berlaku.in_(["AKTIF", "ALWAYS_ACTIVE"]))
        elif sf in ("EXPIRED", "ALWAYS_ACTIVE"):
            query = query.filter(SertifikatEksternal.status_masa_berlaku == sf)

    if tahun and tahun.strip() and tahun.isdigit():
        yr = int(tahun.strip())
        query = query.filter(func.extract("year", SertifikatEksternal.tgl_terbit) == yr)

    total_records = query.count()

    # Pagination
    page = max(1, page)
    per_page = max(1, min(100, per_page))
    offset = (page - 1) * per_page

    items = query.order_by(SertifikatEksternal.id_sertifikat_eksternal.desc()).offset(offset).limit(per_page).all()

    # Hitung KPI keseluruhan (tanpa limit pagination)
    total_all = db.query(func.count(SertifikatEksternal.id_sertifikat_eksternal)).scalar() or 0
    total_peserta = db.query(func.count(func.distinct(SertifikatEksternal.nama_peserta))).scalar() or 0
    total_mitra = db.query(func.count(func.distinct(SertifikatEksternal.instansi))).scalar() or 0
    total_aktif = db.query(func.count(SertifikatEksternal.id_sertifikat_eksternal)).filter(
        SertifikatEksternal.status_masa_berlaku.in_(["AKTIF", "ALWAYS_ACTIVE"])
    ).scalar() or 0

    # Daftar opsi unik untuk dropdown filter
    all_judul = [r[0] for r in db.query(func.distinct(SertifikatEksternal.judul_pelatihan)).all() if r[0]]
    all_instansi = [r[0] for r in db.query(func.distinct(SertifikatEksternal.instansi)).all() if r[0]]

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
        },
        "filter_options": {
            "judul": sorted(all_judul),
            "instansi": sorted(all_instansi),
        }
    }


def delete_certificate(db: Session, id_sertifikat: int, current_user: Optional[Dict[str, Any]] = None) -> bool:
    """Menghapus sertifikat eksternal dan dokumen terkait."""
    cert = db.query(SertifikatEksternal).filter_by(id_sertifikat_eksternal=id_sertifikat).first()
    if not cert:
        raise HTTPException(status_code=404, detail="Sertifikat tidak ditemukan.")

    doc_id = cert.id_dokumen
    nomor = cert.nomor_sertifikat
    nama = cert.nama_peserta

    db.delete(cert)
    db.flush()

    if doc_id:
        _delete_doc_if_orphan(db, doc_id, "sertifikat_eksternal", id_sertifikat)

    db.commit()

    try:
        from services.audit_service import log_audit
        log_audit(db, current_user, "DELETE", "sertifikat_eksternal", str(id_sertifikat),
                  f"Hapus sertifikat eksternal {nomor} ({nama})")
    except Exception:
        pass

    return True


def parse_participant_file(file_bytes: bytes, filename: str) -> List[Dict[str, Any]]:
    """Parse CSV atau Excel (tanpa NID) menjadi daftar baris objek."""
    fn_lower = filename.lower()
    rows = []

    if fn_lower.endswith(".csv"):
        text = file_bytes.decode("utf-8-sig", errors="ignore")
        # Deteksi delimiter (, atau ;)
        first_line = text.split("\n")[0] if text else ""
        delim = ";" if ";" in first_line and first_line.count(";") > first_line.count(",") else ","
        reader = csv.DictReader(io.StringIO(text), delimiter=delim)
        for r in reader:
            clean_row = {k.strip().lower().replace(" ", "_"): (v.strip() if v else "") for k, v in r.items() if k}
            if any(clean_row.values()):
                rows.append(clean_row)
    elif fn_lower.endswith((".xlsx", ".xls")):
        import openpyxl
        wb = openpyxl.load_workbook(io.BytesIO(file_bytes), data_only=True)
        sheet = wb.active
        all_rows = list(sheet.iter_rows(values_only=True))
        if not all_rows:
            return []
        headers = [str(h).strip().lower().replace(" ", "_") if h else f"col_{i}" for i, h in enumerate(all_rows[0])]
        for val_row in all_rows[1:]:
            if not any(val_row):
                continue
            r_dict = {}
            for i, h in enumerate(headers):
                val = val_row[i] if i < len(val_row) else None
                r_dict[h] = str(val).strip() if val is not None else ""
            if any(r_dict.values()):
                rows.append(r_dict)
    else:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                            detail="Hanya format file .CSV atau .XLSX yang didukung.")

    # Normalisasi nama field
    normalized = []
    for r in rows:
        nama = (
            r.get("nama_peserta") or r.get("nama_lengkap") or r.get("nama") or
            r.get("peserta") or r.get("nama_pegawai") or r.get("participant_name") or ""
        )
        nid = r.get("nid") or r.get("nip") or ""
        instansi = (
            r.get("instansi") or r.get("perusahaan") or r.get("institusi") or
            r.get("lembaga") or r.get("company") or r.get("organization") or ""
        )
        email = r.get("email") or r.get("email_peserta") or ""
        no_telp = r.get("no_telepon") or r.get("telepon") or r.get("hp") or r.get("no_hp") or ""
        judul = r.get("judul_pelatihan") or r.get("pelatihan") or r.get("training_title") or ""
        tgl_pelaksanaan = r.get("tgl_pelaksanaan") or r.get("pelaksanaan") or r.get("held_on") or ""
        tgl_terbit = r.get("tgl_terbit") or r.get("tanggal_terbit") or r.get("date") or ""
        nomor = r.get("nomor_sertifikat") or r.get("no_sertifikat") or r.get("nomor") or ""
        predikat = r.get("predikat") or r.get("grade") or "Lulus Kompeten"
        masa = r.get("masa_berlaku_tahun") or r.get("masa_berlaku") or 0

        if nama:
            normalized.append({
                "nama_peserta": nama,
                "nid": str(nid).strip() or "",
                "instansi": instansi,
                "email": email,
                "no_telepon": no_telp,
                "judul_pelatihan": judul,
                "tgl_pelaksanaan": tgl_pelaksanaan,
                "tgl_terbit": tgl_terbit,
                "nomor_sertifikat": nomor,
                "predikat": predikat,
                "masa_berlaku_tahun": int(masa) if str(masa).isdigit() else 0,
            })

    return normalized


def generate_csv_template() -> str:
    """Menghasilkan teks CSV template baku peserta eksternal (termasuk kolom NID opsional)."""
    output = io.StringIO()
    writer = csv.writer(output, delimiter=",")
    writer.writerow([
        "nama_peserta", "nid", "instansi", "email", "no_telepon",
        "judul_pelatihan", "tgl_pelaksanaan", "tgl_terbit", "masa_berlaku_tahun", "predikat"
    ])
    writer.writerow([
        "AGUSLIM PUTRA", "12345678", "PT Petrokimia Gresik", "aguslim@petrokimia.co.id", "081234567890",
        "ULTRA-SUPERCRITICAL (USC)BOILER SIMULATOR TRAINING", "4–7 Mei 2026", "2026-05-07", "0", "Lulus Kompeten"
    ])
    writer.writerow([
        "DWI HANDOKO", "", "Universitas Indonesia", "dwi.handoko@ui.ac.id", "081398765432",
        "ULTRA-SUPERCRITICAL (USC)BOILER SIMULATOR TRAINING", "4–7 Mei 2026", "2026-05-07", "0", "Sangat Baik (Distinction)"
    ])
    writer.writerow([
        "SITI NURHALIZA", "87654321", "PT Pupuk Indonesia", "siti.n@pupuk-indonesia.co.id", "081288889999",
        "Sertifikasi Pengoperasian Generator & Turbin", "10–14 Mei 2026", "2026-05-14", "3", "Lulus Kompeten"
    ])
    return output.getvalue()

