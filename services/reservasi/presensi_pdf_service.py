# ============================================================================
# KATEGORI        : BACKEND SERVICE - GENERATOR PDF DAFTAR HADIR RESMI
# FUNGSI          : Rendering dokumen Daftar Hadir A4 Portrait via PyMuPDF
#                   (header korporat, metadata auto-fit, tabel 6-kolom Internal
#                   vs 4-kolom Eksternal, TTD PNG transparan, & paginasi > 15).
# CARI            : [CARI: daftar hadir PDF, presensi PDF, generate_daftar_hadir_pdf_bytes, ROWS_PER_PAGE]
# TITIK UBAH UTAMA: _draw_metadata_table, _draw_participant_table_page, _load_ttd_map_batch, generate_daftar_hadir_pdf_bytes
# ============================================================================

"""
Engine Generator PDF Daftar Hadir Resmi — Divisi TDC PT PLN Nusantara Power Services.

Merender dokumen A4 Portrait (595.30 x 841.90 pt) secara murni menggunakan `pymupdf`
mengacu pada struktur `Template Daftar Hadir Pelatihan.docx`:
- Header korporat (image1.png + banner #00B0F0 DAFTAR HADIR + AGENDA)
- Tabel Metadata (HARI / TANGGAL, WAKTU, TEMPAT = TDC Power Service, RUANGAN auto-fit)
- Tabel Peserta (Varian 6 kolom Internal PLN vs 4 kolom Eksternal) + TTD PNG transparan
- Paginasi otomatis > 15 peserta + Footer korporat (image2.jpeg & image3.png)
"""

from __future__ import annotations

import math
import os
import zipfile
from datetime import date
from functools import lru_cache
from typing import Any, Dict, List, Optional, Sequence, Tuple

import pymupdf
from sqlalchemy.orm import Session, undefer

from models.tdc_reservasi import Agenda, PresensiMedia, PresensiPeserta
from services.reservasi.presensi_service import load_presensi_photo_bytes

PAGE_W = 595.30
PAGE_H = 841.90
MARGIN_L = 21.35
MARGIN_R = 21.35
TABLE_W = 552.60

CYAN_RGB = (0.0, 176.0 / 255.0, 240.0 / 255.0)  # #00B0F0
BORDER_RGB = (0.12, 0.16, 0.22)
TEXT_RGB = (0.06, 0.09, 0.14)
MUTED_RGB = (0.35, 0.40, 0.48)
WHITE_RGB = (1.0, 1.0, 1.0)
ZEBRA_RGB = (0.975, 0.985, 0.996)

META_COL_WIDTHS = [146.1, 148.7, 63.9, 193.9]  # sum = 552.60
INTERNAL_COL_WIDTHS = [26.3, 162.45, 80.35, 99.25, 85.8, 98.45]  # sum = 552.60
EXTERNAL_COL_WIDTHS = [30.0, 212.0, 190.0, 120.6]  # sum = 552.60
ROWS_PER_PAGE = 15

_BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_ASSETS_DIR = os.path.join(_BASE_DIR, "services", "assets", "daftar_hadir")
_FALLBACK_DOCX_PATHS = (
    os.path.join(_BASE_DIR, "Template Daftar Hadir Pelatihan.docx"),
    "/home/dapp/Projects/Program_1/Template Daftar Hadir Pelatihan.docx",
)

_HARI_ID = ("Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu")
_BULAN_ID = (
    "",
    "Januari",
    "Februari",
    "Maret",
    "April",
    "Mei",
    "Juni",
    "Juli",
    "Agustus",
    "September",
    "Oktober",
    "November",
    "Desember",
)


@lru_cache(maxsize=8)
def _load_asset_bytes(filename: str) -> Optional[bytes]:
    """Muat aset gambar header/footer dari `services/assets/daftar_hadir/`, fallback ke `.docx`."""
    local_path = os.path.join(_ASSETS_DIR, filename)
    if os.path.isfile(local_path):
        try:
            with open(local_path, "rb") as fh:
                data = fh.read()
            if data:
                return data
        except OSError:
            pass

    arc_name = f"word/media/{filename}"
    for docx_path in _FALLBACK_DOCX_PATHS:
        if os.path.isfile(docx_path):
            try:
                with zipfile.ZipFile(docx_path, "r") as zf:
                    if arc_name in zf.namelist():
                        return zf.read(arc_name)
            except Exception:
                pass
    return None


def _parse_iso_date(raw: Optional[str]) -> Optional[date]:
    s = str(raw or "").strip()[:10]
    if not s:
        return None
    try:
        return date.fromisoformat(s)
    except ValueError:
        return None


def _format_tanggal_id(start_str: Optional[str], end_str: Optional[str] = None) -> str:
    d1 = _parse_iso_date(start_str)
    if d1 is None:
        return str(start_str or "-")
    d2 = _parse_iso_date(end_str)
    if d2 is None or d2 == d1:
        hari = _HARI_ID[d1.weekday()]
        return f"{hari}, {d1.day} {_BULAN_ID[d1.month]} {d1.year}"
    if d1.year == d2.year and d1.month == d2.month:
        return f"{d1.day}–{d2.day} {_BULAN_ID[d1.month]} {d1.year}"
    if d1.year == d2.year:
        return f"{d1.day} {_BULAN_ID[d1.month]} – {d2.day} {_BULAN_ID[d2.month]} {d1.year}"
    return (
        f"{d1.day} {_BULAN_ID[d1.month]} {d1.year} – "
        f"{d2.day} {_BULAN_ID[d2.month]} {d2.year}"
    )


def _split_long_token(token: str, fontname: str, fontsize: float, max_width: float) -> List[str]:
    if not token or pymupdf.get_text_length(token, fontname=fontname, fontsize=fontsize) <= max_width:
        return [token]
    parts: List[str] = []
    cur = ""
    for ch in token:
        nxt = cur + ch
        if cur and pymupdf.get_text_length(nxt, fontname=fontname, fontsize=fontsize) > max_width:
            parts.append(cur)
            cur = ch
        else:
            cur = nxt
    if cur:
        parts.append(cur)
    return parts


def _wrap_text(text: str, fontname: str, fontsize: float, max_width: float) -> List[str]:
    cleaned = " ".join(str(text or "").split())
    if not cleaned:
        return [""]
    words = cleaned.split(" ")
    tokens: List[str] = []
    for w in words:
        tokens.extend(_split_long_token(w, fontname, fontsize, max_width))

    lines: List[str] = []
    cur = ""
    for tok in tokens:
        cand = f"{cur} {tok}".strip() if cur else tok
        if cur and pymupdf.get_text_length(cand, fontname=fontname, fontsize=fontsize) > max_width:
            lines.append(cur)
            cur = tok
        else:
            cur = cand
    if cur:
        lines.append(cur)
    return lines or [cleaned]


def _truncate_line(line: str, fontname: str, fontsize: float, max_width: float) -> str:
    ell = "..."
    s = line
    while len(s) > 1 and pymupdf.get_text_length(s + ell, fontname=fontname, fontsize=fontsize) > max_width:
        s = s[:-1].rstrip()
    return (s + ell) if s else ell


def _layout_fit_text(
    text: str,
    max_width: float,
    *,
    fontname: str = "helv",
    max_size: float = 9.5,
    min_size: float = 7.5,
    max_lines: int = 2,
    pad_y: float = 4.0,
) -> Tuple[List[str], float, float]:
    """
    Algoritma anti-meluber: coba 1 baris dari `max_size` turun bertahap ke `min_size`,
    lalu bungkus ke multi-baris (maks `max_lines`) di `min_size` dan hitung tinggi sel perlu.
    """
    cleaned = " ".join(str(text or "").split())
    if not cleaned:
        return [""], max_size, (max_size * 1.3) + pad_y * 2

    eff_w = max(12.0, float(max_width))
    size = float(max_size)
    while size >= float(min_size) - 1e-6:
        if pymupdf.get_text_length(cleaned, fontname=fontname, fontsize=size) <= eff_w:
            req_h = (size * 1.28) + pad_y * 2
            return [cleaned], round(size, 2), req_h
        size -= 0.5

    chosen_size = float(min_size)
    lines = _wrap_text(cleaned, fontname, chosen_size, eff_w)
    if len(lines) > max_lines:
        kept = lines[:max_lines]
        kept[-1] = _truncate_line(kept[-1], fontname, chosen_size, eff_w)
        lines = kept

    line_h = chosen_size * 1.25
    req_h = (len(lines) * line_h) + pad_y * 2
    return lines, chosen_size, req_h


def _draw_cell_box(
    page: pymupdf.Page,
    rect: pymupdf.Rect,
    *,
    fill: Optional[Tuple[float, float, float]] = None,
    border_width: float = 0.65,
) -> None:
    page.draw_rect(
        rect,
        color=BORDER_RGB,
        fill=fill,
        width=border_width,
    )


def _draw_fit_text(
    page: pymupdf.Page,
    rect: pymupdf.Rect,
    text: str,
    *,
    fontname: str = "helv",
    max_size: float = 9.5,
    min_size: float = 7.5,
    max_lines: int = 2,
    align: str = "left",
    color: Tuple[float, float, float] = TEXT_RGB,
    pad_x: float = 5.0,
    pad_y: float = 3.0,
) -> float:
    """Gambar teks terukur di dalam `rect` tanpa pernah melewati batas horizontal maupun vertikal."""
    lines, chosen_size, req_h = _layout_fit_text(
        text,
        rect.width - (2.0 * pad_x),
        fontname=fontname,
        max_size=max_size,
        min_size=min_size,
        max_lines=max_lines,
        pad_y=pad_y,
    )
    line_h = chosen_size * 1.25
    total_text_h = len(lines) * line_h
    start_y = rect.y0 + max(pad_y, (rect.height - total_text_h) / 2.0) + (chosen_size * 0.88)

    for idx, line in enumerate(lines):
        if not line:
            continue
        baseline_y = min(rect.y1 - 2.0, start_y + idx * line_h)
        tw = pymupdf.get_text_length(line, fontname=fontname, fontsize=chosen_size)
        if align == "center":
            x = rect.x0 + max(pad_x, (rect.width - tw) / 2.0)
        elif align == "right":
            x = max(rect.x0 + pad_x, rect.x1 - pad_x - tw)
        else:
            x = rect.x0 + pad_x
        page.insert_text(
            pymupdf.Point(x, baseline_y),
            line,
            fontname=fontname,
            fontsize=chosen_size,
            color=color,
        )
    return req_h


def _draw_page_header(page: pymupdf.Page, agenda_nama: str) -> float:
    """Gambar header resmi tiap halaman: logo PLN NPS (`image1.png`) + banner DAFTAR HADIR + AGENDA."""
    top_y = 22.0
    logo_w = 195.8
    gap = 2.4
    title_x = MARGIN_L + logo_w + gap
    title_w = TABLE_W - logo_w - gap  # 354.4 pt
    row0_h = 21.0
    row1_h = 37.0
    total_h = row0_h + row1_h

    logo_bytes = _load_asset_bytes("image1.png")
    if logo_bytes:
        logo_rect = pymupdf.Rect(MARGIN_L, top_y + 10.0, MARGIN_L + logo_w - 4.0, top_y + total_h - 10.0)
        page.insert_image(logo_rect, stream=logo_bytes, keep_proportion=True, overlay=True)

    r0 = pymupdf.Rect(title_x, top_y, title_x + title_w, top_y + row0_h)
    _draw_cell_box(page, r0, fill=CYAN_RGB)
    _draw_fit_text(
        page,
        r0,
        "DAFTAR HADIR",
        fontname="hebo",
        max_size=11.5,
        min_size=10.0,
        max_lines=1,
        align="center",
        color=TEXT_RGB,
    )

    r1 = pymupdf.Rect(title_x, top_y + row0_h, title_x + title_w, top_y + total_h)
    _draw_cell_box(page, r1, fill=WHITE_RGB)
    agenda_label = f"AGENDA : {str(agenda_nama or '-').strip()}"
    _draw_fit_text(
        page,
        r1,
        agenda_label,
        fontname="hebo",
        max_size=10.5,
        min_size=8.0,
        max_lines=2,
        align="left",
        color=TEXT_RGB,
        pad_x=7.0,
        pad_y=3.5,
    )
    return top_y + total_h + 10.0


def _draw_page_footer(page: pymupdf.Page, page_num: int, total_pages: int) -> None:
    """Gambar penomoran halaman + aset branding footer korporat (`image3.png` & `image2.jpeg`)."""
    page_label = f"Halaman {page_num} dari {total_pages}"
    tw = pymupdf.get_text_length(page_label, fontname="helv", fontsize=7.5)
    page.insert_text(
        pymupdf.Point(MARGIN_L + TABLE_W - tw, 746.0),
        page_label,
        fontname="helv",
        fontsize=7.5,
        color=MUTED_RGB,
    )

    footer_left_bytes = _load_asset_bytes("image3.png")
    if footer_left_bytes:
        r_left = pymupdf.Rect(MARGIN_L, 788.0, MARGIN_L + 360.0, 817.0)
        page.insert_image(r_left, stream=footer_left_bytes, keep_proportion=True, overlay=True)

    footer_right_bytes = _load_asset_bytes("image2.jpeg")
    if footer_right_bytes:
        r_right = pymupdf.Rect(MARGIN_L + TABLE_W - 115.0, 752.0, MARGIN_L + TABLE_W, 820.0)
        page.insert_image(r_right, stream=footer_right_bytes, keep_proportion=True, overlay=True)


def _draw_metadata_table(
    page: pymupdf.Page,
    y_start: float,
    *,
    tanggal_text: str,
    waktu_text: str,
    room_name: str,
) -> float:
    """Gambar Tabel 0 Metadata dengan tinggi dinamis pada baris `RUANGAN` agar tidak meluber."""
    w0, w1, w2, w3 = META_COL_WIDTHS
    x0 = MARGIN_L
    x1 = x0 + w0
    x2 = x1 + w1
    x3 = x2 + w2
    x4 = x3 + w3

    row0_h = 22.75
    _, _, room_req_h = _layout_fit_text(
        room_name,
        w3 - 10.0,
        fontname="hebo",
        max_size=9.5,
        min_size=7.5,
        max_lines=3,
        pad_y=4.0,
    )
    row1_h = max(21.5, room_req_h)

    # Baris 0: HARI / TANGGAL | ... | TEMPAT | TDC Power Service
    y1 = y_start + row0_h
    cells_r0 = [
        (pymupdf.Rect(x0, y_start, x1, y1), CYAN_RGB, "HARI / TANGGAL", "hebo"),
        (pymupdf.Rect(x1, y_start, x2, y1), WHITE_RGB, tanggal_text, "helv"),
        (pymupdf.Rect(x2, y_start, x3, y1), CYAN_RGB, "TEMPAT", "hebo"),
        (pymupdf.Rect(x3, y_start, x4, y1), WHITE_RGB, "TDC Power Service", "hebo"),
    ]
    for rect, fill, txt, fn in cells_r0:
        _draw_cell_box(page, rect, fill=fill)
        _draw_fit_text(page, rect, txt, fontname=fn, max_size=9.0, min_size=7.5, max_lines=1, align="left")

    # Baris 1: WAKTU | ... | RUANGAN | <room_name>
    y2 = y1 + row1_h
    cells_r1 = [
        (pymupdf.Rect(x0, y1, x1, y2), CYAN_RGB, "WAKTU", "hebo", 1),
        (pymupdf.Rect(x1, y1, x2, y2), WHITE_RGB, waktu_text, "helv", 1),
        (pymupdf.Rect(x2, y1, x3, y2), CYAN_RGB, "RUANGAN", "hebo", 1),
        (pymupdf.Rect(x3, y1, x4, y2), WHITE_RGB, room_name, "hebo", 3),
    ]
    for rect, fill, txt, fn, mlines in cells_r1:
        _draw_cell_box(page, rect, fill=fill)
        _draw_fit_text(page, rect, txt, fontname=fn, max_size=9.5, min_size=7.5, max_lines=mlines, align="left")

    return y2 + 8.0


def _draw_participant_table_page(
    page: pymupdf.Page,
    y_start: float,
    *,
    use_external_layout: bool,
    page_records: Sequence[Optional[PresensiPeserta]],
    start_num: int,
    ttd_map: Dict[int, bytes],
) -> None:
    """Gambar Tabel 1 Daftar Peserta (1 header #00B0F0 + 15 baris bernomor) beserta TTD PNG."""
    if use_external_layout:
        col_widths = EXTERNAL_COL_WIDTHS
        headers = ["NO", "NAMA", "ASAL INSTANSI", "TANDA TANGAN"]
    else:
        col_widths = INTERNAL_COL_WIDTHS
        headers = ["NO", "NAMA", "NID", "UNIT", "JABATAN", "TANDA TANGAN"]

    xs = [MARGIN_L]
    for cw in col_widths:
        xs.append(xs[-1] + cw)

    header_h = 23.2
    hy1 = y_start + header_h
    for ci, htext in enumerate(headers):
        rect = pymupdf.Rect(xs[ci], y_start, xs[ci + 1], hy1)
        _draw_cell_box(page, rect, fill=CYAN_RGB)
        _draw_fit_text(
            page,
            rect,
            htext,
            fontname="hebo",
            max_size=9.0,
            min_size=7.5,
            max_lines=1,
            align="center",
            color=TEXT_RGB,
        )

    avail_h = max(300.0, 736.0 - hy1)
    row_h = min(35.0, avail_h / float(ROWS_PER_PAGE))

    for idx in range(ROWS_PER_PAGE):
        ry0 = hy1 + idx * row_h
        ry1 = ry0 + row_h
        rec = page_records[idx] if idx < len(page_records) else None
        fill = ZEBRA_RGB if (idx % 2 == 1) else WHITE_RGB

        if use_external_layout:
            if rec is not None:
                asal_val = (
                    getattr(rec, "asal_instansi", None)
                    or getattr(rec, "unit_bidang", None)
                    or "-"
                )
                row_texts = [str(start_num + idx), rec.nama_lengkap or "-", str(asal_val), ""]
            else:
                row_texts = [str(start_num + idx), "", "", ""]
            aligns = ["center", "left", "left", "center"]
            ttd_col_idx = 3
        else:
            if rec is not None:
                is_eks_guest = int(getattr(rec, "is_eksternal", 0) or 0) == 1 and not getattr(rec, "nid_norm", None)
                nid_val = "-" if is_eks_guest else (rec.nid or "-")
                if is_eks_guest:
                    unit_val = getattr(rec, "asal_instansi", None) or getattr(rec, "unit_bidang", None) or "-"
                    jab_val = getattr(rec, "jabatan", None) or "-"
                else:
                    unit_val = getattr(rec, "unit_kerja", None) or getattr(rec, "unit_bidang", None) or "-"
                    jab_val = getattr(rec, "jabatan", None) or "-"
                row_texts = [
                    str(start_num + idx),
                    rec.nama_lengkap or "-",
                    str(nid_val),
                    str(unit_val),
                    str(jab_val),
                    "",
                ]
            else:
                row_texts = [str(start_num + idx), "", "", "", "", ""]
            aligns = ["center", "left", "center", "left", "left", "center"]
            ttd_col_idx = 5

        for ci, val in enumerate(row_texts):
            rect = pymupdf.Rect(xs[ci], ry0, xs[ci + 1], ry1)
            _draw_cell_box(page, rect, fill=fill)
            if ci == ttd_col_idx:
                if rec is not None:
                    ttd_bytes = ttd_map.get(int(rec.presensi_id))
                    if ttd_bytes:
                        ttd_rect = pymupdf.Rect(rect.x0 + 3.0, rect.y0 + 3.0, rect.x1 - 3.0, rect.y1 - 3.0)
                        try:
                            page.insert_image(ttd_rect, stream=ttd_bytes, keep_proportion=True, overlay=True)
                        except Exception:
                            pass
            elif val:
                _draw_fit_text(
                    page,
                    rect,
                    val,
                    fontname="helv",
                    max_size=8.8,
                    min_size=6.8,
                    max_lines=2,
                    align=aligns[ci],
                    color=TEXT_RGB,
                    pad_x=4.0,
                    pad_y=2.5,
                )


def _load_ttd_map_batch(db: Optional[Session], agenda_id: int) -> Dict[int, bytes]:
    """Muat seluruh TTD PNG peserta untuk satu agenda dalam 1 query batch (bebas N+1)."""
    if db is None:
        return {}
    media_rows = (
        db.query(PresensiMedia)
        .options(undefer(PresensiMedia.isi))
        .filter(
            PresensiMedia.agenda_id == agenda_id,
            PresensiMedia.jenis_media == "ttd",
        )
        .all()
    )
    out: Dict[int, bytes] = {}
    for m in media_rows:
        raw = load_presensi_photo_bytes(m)
        if raw:
            out[int(m.presensi_id)] = raw
    return out


def generate_daftar_hadir_pdf_bytes(
    db: Optional[Session],
    agenda: Agenda,
    room_name: str,
    records: Sequence[PresensiPeserta],
    filter_date: Optional[str] = None,
) -> bytes:
    """Bangun PDF Daftar Hadir resmi (A4 Portrait, multi-halaman >15 peserta, TTD embedded)."""
    kat = str(getattr(agenda, "kategori_pemohon", None) or "INTERNAL").strip().upper()
    rec_list = list(records)
    all_external = len(rec_list) > 0 and all(
        int(getattr(r, "is_eksternal", 0) or 0) == 1 and not getattr(r, "nid_norm", None)
        for r in rec_list
    )
    use_external_layout = (kat == "EKSTERNAL") or all_external

    if filter_date and filter_date.strip():
        tanggal_text = _format_tanggal_id(filter_date.strip()[:10], None)
    else:
        tanggal_text = _format_tanggal_id(agenda.tgl_agenda, agenda.tgl_selesai)
    waktu_text = f"{agenda.waktu or '08:00'} – {agenda.waktu_selesai or '17:00'} WIB"

    ttd_map = _load_ttd_map_batch(db, int(agenda.agenda_id))
    total_pages = max(1, math.ceil(len(rec_list) / ROWS_PER_PAGE))

    doc = pymupdf.open()
    try:
        for page_idx in range(total_pages):
            page = doc.new_page(width=PAGE_W, height=PAGE_H)
            y_cursor = _draw_page_header(page, agenda.agenda_nama or "-")
            if page_idx == 0:
                y_cursor = _draw_metadata_table(
                    page,
                    y_cursor,
                    tanggal_text=tanggal_text,
                    waktu_text=waktu_text,
                    room_name=room_name or "Ruang TDC",
                )
            start_i = page_idx * ROWS_PER_PAGE
            chunk = rec_list[start_i : start_i + ROWS_PER_PAGE]
            _draw_participant_table_page(
                page,
                y_cursor,
                use_external_layout=use_external_layout,
                page_records=chunk,
                start_num=start_i + 1,
                ttd_map=ttd_map,
            )
            _draw_page_footer(page, page_idx + 1, total_pages)

        return doc.tobytes(garbage=3, deflate=True)
    finally:
        doc.close()
