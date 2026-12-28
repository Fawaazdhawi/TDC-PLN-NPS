# ============================================================================
# KATEGORI        : BACKEND SERVICE - PEMBACA FILE EXCEL LAWAS (.XLS) MURNI PYTHON
# FUNGSI          : Parser in-memory untuk berkas .xls (OLE2 BIFF8, HTML-as-.xls,
#                   dan SpreadsheetML XML-as-.xls) tanpa ketergantungan C/xlrd
#                   maupun penulisan file sementara ke disk.
# CARI            : [CARI: xls reader, biff8, ole2, read_xls_sheets_bytes, pegawai.xls]
# TITIK UBAH UTAMA: read_xls_sheets_bytes, _parse_ole2_biff8, _read_ole2_workbook_stream
# ============================================================================

"""
Pure-Python in-memory reader for legacy Excel (.xls) payloads.

Supports:
1. Genuine OLE2 BIFF8 `.xls` (Excel 97-2003, e.g., `pegawai.xls`).
2. HTML-table-as-`.xls` exports (`<table` / `<html`).
3. SpreadsheetML XML-as-`.xls` exports (`<?xml` / `<workbook`).

Stateless & zero disk writes. Raises `ValueError` on corrupted/truncated input
so callers can return HTTP 400 cleanly.
"""

from __future__ import annotations

import html as _html_mod
import re
import struct
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from typing import Any, List, Tuple

_OLE2_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"

_CODEPAGE_MAP = {
    1200: "utf-16le",
    1250: "cp1250",
    1251: "cp1251",
    1252: "cp1252",
    1253: "cp1253",
    1254: "cp1254",
    1255: "cp1255",
    1256: "cp1256",
    1257: "cp1257",
    1258: "cp1258",
    10000: "mac_roman",
    65001: "utf-8",
}

_BIFF_EOF = 0x000A
_BIFF_CONTINUE = 0x003C
_BIFF_CODEPAGE = 0x0042
_BIFF_BOUNDSHEET = 0x0085
_BIFF_MULRK = 0x00BD
_BIFF_RSTRING = 0x00D6
_BIFF_SST = 0x00FC
_BIFF_LABELSST = 0x00FD
_BIFF_FORMULA = 0x0006
_BIFF_NUMBER = 0x0203
_BIFF_LABEL = 0x0204
_BIFF_BOOLERR = 0x0205
_BIFF_STRING = 0x0207
_BIFF_RK = 0x027E

_MAX_FAT_SECTORS = 65_536
_MAX_SST_STRINGS = 500_000


def _decode_rk(rk: int) -> float | int:
    is_div100 = bool(rk & 1)
    is_int = bool(rk & 2)
    if is_int:
        val: float | int = struct.unpack("<i", struct.pack("<I", rk))[0] >> 2
    else:
        val = struct.unpack("<d", struct.pack("<II", 0, rk & 0xFFFFFFFC))[0]
    if is_div100:
        val = val / 100.0
    if isinstance(val, float) and val.is_integer():
        return int(val)
    return val


def _decode_xl_unicode_string(
    buf: bytes,
    offset: int,
    *,
    len_bytes: int = 2,
    sbcs_encoding: str = "cp1252",
) -> Tuple[str, int]:
    if len_bytes == 1:
        if offset + 2 > len(buf):
            return "", len(buf)
        cch = buf[offset]
        flags = buf[offset + 1]
        pos = offset + 2
    else:
        if offset + 3 > len(buf):
            return "", len(buf)
        cch, flags = struct.unpack_from("<HB", buf, offset)
        pos = offset + 3

    is_u16 = bool(flags & 0x01)
    has_ext = bool(flags & 0x04)
    has_rt = bool(flags & 0x08)

    rt_runs = 0
    if has_rt and pos + 2 <= len(buf):
        rt_runs = struct.unpack_from("<H", buf, pos)[0]
        pos += 2
    ext_len = 0
    if has_ext and pos + 4 <= len(buf):
        ext_len = struct.unpack_from("<I", buf, pos)[0]
        pos += 4

    bpc = 2 if is_u16 else 1
    byte_len = cch * bpc
    if pos + byte_len > len(buf):
        raw = buf[pos:]
        pos = len(buf)
    else:
        raw = buf[pos : pos + byte_len]
        pos += byte_len
    text = raw.decode("utf-16le" if is_u16 else sbcs_encoding, errors="replace")
    pos = min(len(buf), pos + rt_runs * 4 + ext_len)
    return text, pos


def _read_ole2_workbook_stream(data: bytes) -> bytes:
    if len(data) < 512 or data[:8] != _OLE2_MAGIC:
        raise ValueError("Berkas bukan dokumen OLE2 (.xls) yang valid.")

    sector_shift, mini_sector_shift = struct.unpack_from("<HH", data, 30)
    if not (7 <= sector_shift <= 12) or not (4 <= mini_sector_shift <= sector_shift):
        raise ValueError("Header ukuran sektor OLE2 tidak valid atau rusak.")

    sector_size = 1 << sector_shift
    mini_sector_size = 1 << mini_sector_shift
    num_fat, first_dir = struct.unpack_from("<II", data, 44)
    if num_fat > _MAX_FAT_SECTORS:
        raise ValueError("Jumlah sektor FAT OLE2 melebihi batas aman.")

    mini_cutoff, first_minifat, num_minifat, first_difat, num_difat = struct.unpack_from("<IIIII", data, 56)

    difat_sectors = list(struct.unpack_from("<109I", data, 76))
    cur_difat = first_difat
    seen_difat: set[int] = set()
    ints_per_sec = sector_size // 4
    for _ in range(min(num_difat, _MAX_FAT_SECTORS)):
        if cur_difat >= 0xFFFFFFFA or cur_difat in seen_difat:
            break
        seen_difat.add(cur_difat)
        off = 512 + cur_difat * sector_size
        if off < 512 or off + sector_size > len(data):
            break
        entries = struct.unpack_from(f"<{ints_per_sec}I", data, off)
        difat_sectors.extend(entries[:-1])
        cur_difat = entries[-1]

    fat: List[int] = []
    for sec in difat_sectors[:num_fat]:
        if sec >= 0xFFFFFFFA:
            continue
        off = 512 + sec * sector_size
        if off < 512 or off + sector_size > len(data):
            break
        fat.extend(struct.unpack_from(f"<{ints_per_sec}I", data, off))

    if not fat:
        raise ValueError("Tabel FAT pada berkas .xls kosong atau rusak.")

    max_chain_len = max(len(data) // max(1, sector_size) + 4, 16)

    def read_chain(start_sec: int, exact_size: int | None = None) -> bytes:
        out = bytearray()
        cur = start_sec
        seen: set[int] = set()
        steps = 0
        while cur < 0xFFFFFFFA and cur not in seen and cur < len(fat) and steps < max_chain_len:
            seen.add(cur)
            steps += 1
            off = 512 + cur * sector_size
            if off < 512 or off >= len(data):
                break
            out.extend(data[off : min(len(data), off + sector_size)])
            if exact_size is not None and len(out) >= exact_size:
                break
            cur = fat[cur]
        return bytes(out[:exact_size]) if exact_size is not None else bytes(out)

    dir_bytes = read_chain(first_dir)
    if not dir_bytes:
        raise ValueError("Direktori stream OLE2 tidak ditemukan.")

    minifat: List[int] = []
    if num_minifat > 0 and first_minifat < 0xFFFFFFFA:
        mf_bytes = read_chain(first_minifat)
        if mf_bytes:
            count_mf = len(mf_bytes) // 4
            minifat = list(struct.unpack_from(f"<{count_mf}I", mf_bytes, 0))

    root_mini_stream = b""
    wb_entry: Tuple[int, int] | None = None
    for i in range(0, len(dir_bytes), 128):
        ent = dir_bytes[i : i + 128]
        if len(ent) < 128:
            break
        etype = ent[66]
        if etype == 0:
            continue
        nlen = struct.unpack_from("<H", ent, 64)[0]
        if nlen < 2:
            continue
        name = ent[: min(64, nlen - 2)].decode("utf-16le", errors="replace")
        s_sec, sz = struct.unpack_from("<II", ent, 116)
        if etype == 5 and root_mini_stream == b"" and s_sec < 0xFFFFFFFA and sz > 0:
            root_mini_stream = read_chain(s_sec, min(sz, len(data)))
        elif etype == 2 and name.lower() in ("workbook", "book"):
            wb_entry = (s_sec, min(sz, len(data) * 2))

    if wb_entry is None:
        raise ValueError("Berkas OLE2 (.xls) tidak memiliki stream Workbook Excel.")

    wb_start, wb_size = wb_entry
    if wb_size <= 0:
        raise ValueError("Stream Workbook pada berkas .xls kosong.")

    if wb_size < mini_cutoff and root_mini_stream and minifat:
        out = bytearray()
        cur = wb_start
        seen_m: set[int] = set()
        max_mini_steps = max(len(root_mini_stream) // max(1, mini_sector_size) + 4, 16)
        steps = 0
        while cur < 0xFFFFFFFA and cur not in seen_m and cur < len(minifat) and steps < max_mini_steps:
            seen_m.add(cur)
            steps += 1
            off = cur * mini_sector_size
            if off >= len(root_mini_stream):
                break
            out.extend(root_mini_stream[off : min(len(root_mini_stream), off + mini_sector_size)])
            if len(out) >= wb_size:
                break
            cur = minifat[cur]
        return bytes(out[:wb_size])

    return read_chain(wb_start, wb_size)


def _iter_biff_records(buf: bytes, start: int = 0):
    p = max(0, start)
    n = len(buf)
    while p + 4 <= n:
        rt, rl = struct.unpack_from("<HH", buf, p)
        end = min(n, p + 4 + rl)
        yield p, rt, buf[p + 4 : end]
        if end <= p:
            break
        p = end


def _parse_sst(
    records: List[Tuple[int, int, bytes]],
    sst_idx: int,
    sbcs_encoding: str,
) -> List[str]:
    chunks = [records[sst_idx][2]]
    j = sst_idx + 1
    while j < len(records) and records[j][1] == _BIFF_CONTINUE:
        chunks.append(records[j][2])
        j += 1

    if len(chunks[0]) < 8:
        return []
    _, unique_cnt = struct.unpack_from("<II", chunks[0], 0)
    unique_cnt = min(unique_cnt, _MAX_SST_STRINGS)
    ci = 0
    cp = 8

    def read_bytes(k: int) -> bytes:
        nonlocal ci, cp
        out = bytearray()
        while len(out) < k:
            while ci < len(chunks) and cp >= len(chunks[ci]):
                ci += 1
                cp = 0
            if ci >= len(chunks):
                break
            take = min(k - len(out), len(chunks[ci]) - cp)
            out.extend(chunks[ci][cp : cp + take])
            cp += take
        return bytes(out)

    strings: List[str] = []
    for _ in range(unique_cnt):
        hdr = read_bytes(3)
        if len(hdr) < 3:
            break
        cch, flags = struct.unpack("<HB", hdr)
        is_u16 = bool(flags & 0x01)
        has_ext = bool(flags & 0x04)
        has_rt = bool(flags & 0x08)

        rt_bytes = read_bytes(2) if has_rt else b""
        ext_bytes = read_bytes(4) if has_ext else b""
        rt_runs = struct.unpack("<H", rt_bytes)[0] if len(rt_bytes) == 2 else 0
        ext_len = struct.unpack("<I", ext_bytes)[0] if len(ext_bytes) == 4 else 0

        chars: List[str] = []
        rem = cch
        while rem > 0:
            while ci < len(chunks) and cp >= len(chunks[ci]):
                ci += 1
                if ci >= len(chunks):
                    break
                is_u16 = bool(chunks[ci][0] & 0x01) if chunks[ci] else is_u16
                cp = 1
            if ci >= len(chunks):
                break
            bpc = 2 if is_u16 else 1
            avail_chars = (len(chunks[ci]) - cp) // bpc
            if avail_chars <= 0:
                ci += 1
                if ci >= len(chunks):
                    break
                is_u16 = bool(chunks[ci][0] & 0x01) if chunks[ci] else is_u16
                cp = 1
                continue
            take = min(rem, avail_chars)
            raw = chunks[ci][cp : cp + take * bpc]
            cp += take * bpc
            chars.append(raw.decode("utf-16le" if is_u16 else sbcs_encoding, errors="replace"))
            rem -= take

        if rt_runs:
            read_bytes(rt_runs * 4)
        if ext_len:
            read_bytes(ext_len)
        strings.append("".join(chars))
    return strings


def _parse_ole2_biff8(
    data: bytes,
    *,
    max_rows: int = 30_000,
    max_cols: int = 128,
) -> List[Tuple[str, str, List[List[Any]]]]:
    wb_bytes = _read_ole2_workbook_stream(data)
    records = list(_iter_biff_records(wb_bytes, 0))
    if not records:
        raise ValueError("Stream Workbook .xls tidak memuat record BIFF yang valid.")

    sbcs_encoding = "cp1252"
    sheets_meta: List[Tuple[str, str, int]] = []
    sst: List[str] = []

    for idx, (_, rt, payload) in enumerate(records):
        if rt == _BIFF_EOF and idx > 0:
            break
        if rt == _BIFF_CODEPAGE and len(payload) >= 2:
            cp_id = struct.unpack_from("<H", payload, 0)[0]
            sbcs_encoding = _CODEPAGE_MAP.get(cp_id, "cp1252")
        elif rt == _BIFF_BOUNDSHEET and len(payload) >= 8:
            bof_off, grbit = struct.unpack_from("<IH", payload, 0)
            if 0 <= bof_off < len(wb_bytes):
                vis_state = "visible" if (grbit & 0x03) == 0 else "hidden"
                sname, _ = _decode_xl_unicode_string(payload, 6, len_bytes=1, sbcs_encoding=sbcs_encoding)
                sheets_meta.append((sname or f"Sheet{len(sheets_meta) + 1}", vis_state, bof_off))
        elif rt == _BIFF_SST and not sst:
            sst = _parse_sst(records, idx, sbcs_encoding)

    if not sheets_meta:
        raise ValueError("Berkas .xls tidak memiliki sheet (BOUNDSHEET) yang dapat dibaca.")

    parsed_sheets: List[Tuple[str, str, List[List[Any]]]] = []
    for sname, vis_state, bof_off in sheets_meta:
        sheet_rows: dict[int, dict[int, Any]] = {}
        max_r = -1
        max_c = -1
        pending_formula_cell: Tuple[int, int] | None = None

        for _, rt, payload in _iter_biff_records(wb_bytes, bof_off):
            if rt == _BIFF_EOF:
                break
            if rt == _BIFF_STRING and pending_formula_cell is not None:
                r, c = pending_formula_cell
                pending_formula_cell = None
                if r < max_rows and c < max_cols:
                    sval, _ = _decode_xl_unicode_string(payload, 0, len_bytes=2, sbcs_encoding=sbcs_encoding)
                    sheet_rows.setdefault(r, {})[c] = sval
                    max_r = max(max_r, r)
                    max_c = max(max_c, c)
                continue
            pending_formula_cell = None

            if rt == _BIFF_LABELSST and len(payload) >= 10:
                r, c, _xf, sidx = struct.unpack_from("<HHHI", payload, 0)
                if r >= max_rows or c >= max_cols:
                    continue
                val: Any = sst[sidx] if sidx < len(sst) else ""
            elif rt in (_BIFF_LABEL, _BIFF_RSTRING) and len(payload) >= 8:
                r, c, _xf = struct.unpack_from("<HHH", payload, 0)
                if r >= max_rows or c >= max_cols:
                    continue
                val, _ = _decode_xl_unicode_string(payload, 6, len_bytes=2, sbcs_encoding=sbcs_encoding)
            elif rt == _BIFF_NUMBER and len(payload) >= 14:
                r, c, _xf, fval = struct.unpack_from("<HHHd", payload, 0)
                if r >= max_rows or c >= max_cols:
                    continue
                val = int(fval) if fval.is_integer() else fval
            elif rt == _BIFF_RK and len(payload) >= 10:
                r, c, _xf, rk = struct.unpack_from("<HHHI", payload, 0)
                if r >= max_rows or c >= max_cols:
                    continue
                val = _decode_rk(rk)
            elif rt == _BIFF_MULRK and len(payload) >= 12:
                r, c_first = struct.unpack_from("<HH", payload, 0)
                if r >= max_rows:
                    continue
                c_last = struct.unpack_from("<H", payload, len(payload) - 2)[0]
                row_d = sheet_rows.setdefault(r, {})
                for j in range(max(0, c_last - c_first + 1)):
                    col = c_first + j
                    if col >= max_cols:
                        break
                    off = 4 + j * 6
                    if off + 6 > len(payload) - 2:
                        break
                    _xf, rk = struct.unpack_from("<HI", payload, off)
                    row_d[col] = _decode_rk(rk)
                    max_r = max(max_r, r)
                    max_c = max(max_c, col)
                continue
            elif rt == _BIFF_FORMULA and len(payload) >= 20:
                r, c, _xf = struct.unpack_from("<HHH", payload, 0)
                if r >= max_rows or c >= max_cols:
                    continue
                res_bytes = payload[6:14]
                if res_bytes[6:8] == b"\xff\xff":
                    kind = res_bytes[0]
                    if kind == 0:
                        pending_formula_cell = (r, c)
                        continue
                    if kind == 1:
                        val = bool(res_bytes[2])
                    else:
                        continue
                else:
                    fval = struct.unpack_from("<d", res_bytes, 0)[0]
                    val = int(fval) if fval.is_integer() else fval
            elif rt == _BIFF_BOOLERR and len(payload) >= 8:
                r, c, _xf, bval, is_err = struct.unpack_from("<HHHBB", payload, 0)
                if is_err or r >= max_rows or c >= max_cols:
                    continue
                val = bool(bval)
            else:
                continue

            sheet_rows.setdefault(r, {})[c] = val
            max_r = max(max_r, r)
            max_c = max(max_c, c)

        if max_r < 0 or max_c < 0:
            parsed_sheets.append((sname, vis_state, []))
            continue

        width = min(max_c + 1, max_cols)
        dense: List[List[Any]] = []
        for r in range(min(max_r + 1, max_rows)):
            rmap = sheet_rows.get(r)
            if not rmap:
                dense.append([None] * width)
            else:
                dense.append([rmap.get(c) for c in range(width)])
        parsed_sheets.append((sname, vis_state, dense))

    return parsed_sheets


def _parse_html_xls(
    text: str,
    *,
    max_rows: int = 30_000,
    max_cols: int = 128,
) -> List[Tuple[str, str, List[List[Any]]]]:
    class _HtmlTableParser(HTMLParser):
        def __init__(self) -> None:
            super().__init__()
            self.rows: List[List[str]] = []
            self._in_row = False
            self._in_cell = False
            self._cur_row: List[str] = []
            self._cur_cell: List[str] = []

        def handle_starttag(self, tag: str, attrs: list) -> None:
            t = tag.lower()
            if t == "tr" and len(self.rows) < max_rows:
                self._in_row = True
                self._cur_row = []
            elif t in ("td", "th") and self._in_row and len(self._cur_row) < max_cols:
                self._in_cell = True
                self._cur_cell = []

        def handle_data(self, data: str) -> None:
            if self._in_cell:
                self._cur_cell.append(data)

        def handle_endtag(self, tag: str) -> None:
            t = tag.lower()
            if t in ("td", "th") and self._in_cell:
                self._cur_row.append(_html_mod.unescape("".join(self._cur_cell)).strip())
                self._in_cell = False
            elif t == "tr" and self._in_row:
                if any(c for c in self._cur_row):
                    self.rows.append(self._cur_row)
                self._in_row = False

    parser = _HtmlTableParser()
    parser.feed(text)
    parser.close()
    return [("Sheet1", "visible", [list(r) for r in parser.rows])]


def _parse_spreadsheetml_xls(
    text: str,
    *,
    max_rows: int = 30_000,
    max_cols: int = 128,
) -> List[Tuple[str, str, List[List[Any]]]]:
    # Tolak deklarasi DTD/ENTITY agar kebal XML entity expansion
    if re.search(r"<!\s*(DOCTYPE|ENTITY)\b", text[:4096], flags=re.IGNORECASE):
        raise ValueError("Berkas XML .xls mengandung deklarasi DOCTYPE/ENTITY yang tidak diizinkan.")
    root = ET.fromstring(text)
    out: List[Tuple[str, str, List[List[Any]]]] = []

    def local(tag: str) -> str:
        return tag.rsplit("}", 1)[-1].lower()

    for ws in root.iter():
        if local(ws.tag) != "worksheet":
            continue
        sname = next((v for k, v in ws.attrib.items() if local(k) == "name"), f"Sheet{len(out) + 1}")
        rows: List[List[Any]] = []
        for row_el in ws.iter():
            if len(rows) >= max_rows:
                break
            if local(row_el.tag) != "row":
                continue
            r_vals: List[Any] = []
            for cell_el in list(row_el):
                if len(r_vals) >= max_cols:
                    break
                if local(cell_el.tag) != "cell":
                    continue
                idx_attr = next((v for k, v in cell_el.attrib.items() if local(k) == "index"), None)
                if idx_attr and idx_attr.isdigit():
                    target_idx = min(max_cols - 1, int(idx_attr) - 1)
                    while len(r_vals) < target_idx:
                        r_vals.append(None)
                val_text = ""
                for child in cell_el.iter():
                    if local(child.tag) == "data":
                        val_text = "".join(child.itertext()).strip()
                        break
                r_vals.append(val_text)
            if any(v is not None and str(v).strip() for v in r_vals):
                rows.append(r_vals)
        out.append((sname, "visible", rows))
    return out


def read_xls_sheets_bytes(
    data: bytes,
    *,
    max_rows: int = 30_000,
    max_cols: int = 128,
) -> List[Tuple[str, str, List[List[Any]]]]:
    """
    Membaca payload `.xls` secara in-memory menjadi daftar tuple
    `(sheet_name, sheet_state, rows)`.
    Mendukung OLE2 BIFF8, HTML-table-as-.xls, dan SpreadsheetML XML-as-.xls.
    """
    if not data:
        raise ValueError("Berkas .xls kosong.")

    if data.startswith(_OLE2_MAGIC):
        return _parse_ole2_biff8(data, max_rows=max_rows, max_cols=max_cols)

    head = data[:4096].lstrip(b"\xef\xbb\xbf \t\r\n").lower()
    text = data.decode("utf-8-sig", errors="replace")
    if head.startswith((b"<html", b"<!doctype", b"<table")) or b"<table" in head:
        sheets = _parse_html_xls(text, max_rows=max_rows, max_cols=max_cols)
        if sheets and sheets[0][2]:
            return sheets

    if head.startswith(b"<?xml") or b"<workbook" in head:
        try:
            sheets = _parse_spreadsheetml_xls(text, max_rows=max_rows, max_cols=max_cols)
            if sheets:
                return sheets
        except ET.ParseError as exc:
            raise ValueError(f"Struktur XML pada berkas .xls tidak valid: {exc}") from exc

    raise ValueError("Format berkas .xls tidak dikenali atau rusak. Gunakan .xls BIFF8, .xlsx, atau .csv.")
