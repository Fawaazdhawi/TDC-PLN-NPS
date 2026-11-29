# ============================================================================
# KATEGORI        : BACKEND CORE [LOCKED] - KEAMANAN EKSPOR EXCEL & HEADER
# FUNGSI          : Sanitasi formula injection sel CSV/Excel (=, +, -, @),
#                   helper openpyxl WriteOnlyCell write-only hemat RAM, batas
#                   ekspor massal, & pembangun header Content-Disposition RFC-6266.
# CARI            : [CARI: ekspor aman, formula injection, sanitize_spreadsheet_cell, content disposition, write_only]
# TITIK UBAH UTAMA: sanitize_spreadsheet_cell, make_write_only_cell, sanitize_content_disposition_filename, build_content_disposition
# ============================================================================

"""
Centralized Export Security & Safe Streaming Helpers (Wave 5).
Provides:
- Spreadsheet formula injection sanitization (`sanitize_spreadsheet_cell`) preserving numbers/booleans/dates.
- Safe `Content-Disposition` header builder stripping quotes, CR/LF, and control chars.
- Shared `openpyxl` `WriteOnlyCell` styling helper and bulk ZIP export bounds.
"""
from __future__ import annotations

import re
from typing import Any, Iterable, List, Optional
from urllib.parse import quote

from openpyxl.cell import WriteOnlyCell
from openpyxl.styles import Alignment, Border, Font, PatternFill

FORMULA_TRIGGER_CHARS = ("=", "+", "-", "@", "\t", "\r")
MAX_EXPORT_ROWS = 20_000
MAX_BULK_ZIP_ITEMS = 250
MAX_BULK_ZIP_BYTES = 80 * 1024 * 1024

_CONTROL_OR_QUOTE_RE = re.compile(r'[\x00-\x1f\x7f"\\]')
_UNSAFE_FILENAME_RE = re.compile(r'[^A-Za-z0-9._ -]+')


def sanitize_spreadsheet_cell(val: Any) -> Any:
    """
    Guard strings starting with Excel/CSV formula triggers (`=`, `+`, `-`, `@`, `\\t`, `\\r`)
    by prefixing a single quote `'`.
    Numeric (`int`, `float`), `bool`, `None`, and date/datetime values are returned untouched
    so spreadsheet formulas/numeric columns retain native Excel types.
    """
    if isinstance(val, str):
        if val and val[0] in FORMULA_TRIGGER_CHARS:
            return "'" + val
        # Also catch leading spaces right before a formula trigger (e.g., " =cmd|...")
        stripped = val.lstrip(" ")
        if stripped and stripped[0] in FORMULA_TRIGGER_CHARS:
            return "'" + val
        return val
    return val


def sanitize_spreadsheet_row(values: Iterable[Any]) -> List[Any]:
    """Apply `sanitize_spreadsheet_cell` across every cell in an export row."""
    return [sanitize_spreadsheet_cell(v) for v in values]


def make_write_only_cell(
    ws,
    value: Any,
    *,
    font: Optional[Font] = None,
    fill: Optional[PatternFill] = None,
    alignment: Optional[Alignment] = None,
    border: Optional[Border] = None,
    number_format: Optional[str] = None,
    sanitize: bool = True,
) -> WriteOnlyCell:
    """Build a styled `openpyxl.cell.WriteOnlyCell` with formula sanitization enabled by default."""
    safe_val = sanitize_spreadsheet_cell(value) if sanitize else value
    cell = WriteOnlyCell(ws, value=safe_val)
    if font is not None:
        cell.font = font
    if fill is not None:
        cell.fill = fill
    if alignment is not None:
        cell.alignment = alignment
    if border is not None:
        cell.border = border
    if number_format is not None:
        cell.number_format = number_format
    return cell


def sanitize_content_disposition_filename(filename: str, fallback: str = "download.bin") -> str:
    """
    Strip CR/LF, NUL, quotes, backslashes, and path separators from an exported filename
    before interpolating it into a `Content-Disposition` header.
    """
    base = str(filename or "").replace("/", "_").replace("\\", "_")
    base = _CONTROL_OR_QUOTE_RE.sub("", base).strip(" .")
    if not base:
        base = fallback
    ascii_safe = _UNSAFE_FILENAME_RE.sub("_", base).strip(" ._") or fallback
    return ascii_safe[:180]


def build_content_disposition(
    filename: str,
    disposition: str = "attachment",
    fallback: str = "download.bin",
) -> str:
    """
    Construct a strictly RFC-6266 / header-injection-safe `Content-Disposition` string
    with both quoted ASCII fallback `filename="..."` and UTF-8 `filename*=UTF-8''...`.
    """
    disp = "inline" if str(disposition).lower() == "inline" else "attachment"
    clean_raw = _CONTROL_OR_QUOTE_RE.sub("", str(filename or "").replace("/", "_").replace("\\", "_")).strip(" .")
    if not clean_raw:
        clean_raw = fallback
    ascii_safe = sanitize_content_disposition_filename(clean_raw, fallback=fallback)
    utf8_quoted = quote(clean_raw[:180])
    return f'{disp}; filename="{ascii_safe}"; filename*=UTF-8\'\'{utf8_quoted}'
