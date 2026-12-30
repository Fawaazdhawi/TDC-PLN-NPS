# ============================================================================
# KATEGORI        : BACKEND SERVICE - CONTROLLED DATABASE RESTORE
# FUNGSI          : Pemulihan snapshot .json.gz Monitoring (public) & Reservasi
#                   (reservasi) dengan 8 lapis pengaman: anti-gzip-bomb, preview
#                   token sekali-pakai, proteksi audit_log/secret, & atomic upsert.
# CARI            : [CARI: restore database, pulihkan snapshot, gzip bomb, preview_restore, execute_restore]
# TITIK UBAH UTAMA: decompress_gzip_safely, preview_restore, _upsert_table_rows, _apply_restore_tables, execute_restore
# ============================================================================

"""
Service Controlled Database Restore (Monitoring `public` & Reservasi `reservasi`) — Wave 10 Fase 6.

Menyediakan Application-Level Recovery dengan 8 lapis keamanan:
1. Feature flag terkendali `ALLOW_WEB_DB_RESTORE` (nonaktif default di staging/production).
2. Otorisasi admin + verifikasi step-up password + frasa konfirmasi "PULIHKAN DATABASE".
3. Validasi upload <= 4 MB + streaming anti-gzip-bomb (<= 32 MB web / <= 256 MB CLI, rasio <= 50x).
4. Alur 2-langkah wajib: Dry-Run Preview (token sekali-pakai terikat user + sha256 + scope) -> Execute.
5. Immutability log keamanan (`audit_log` & `login_attempt` tidak pernah dihapus/ditimpa).
6. Perlindungan kolom teredaksi/secret (`[REDACTED]`, `enc:v1:`, `settings` rahasia) & `[BINARY_OMITTED]`.
7. Auto Pre-Restore Safety Snapshot sebelum menulis + transaksi tunggal atomik + sinkronisasi sequence PG.
8. Sanitasi ulang CMS HTML (`_clean_page_body`) + jejak audit `RESTORE_DATABASE_*` + invalidasi cache/WS.
"""

from __future__ import annotations

import base64
import gzip
import hashlib
import io
import json
import logging
import secrets
import zlib
from datetime import date, datetime, timezone
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from fastapi import HTTPException, status
from sqlalchemy import Boolean, Date, DateTime, Integer, LargeBinary, MetaData, SmallInteger, Table, and_, func, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from config.database import is_sqlite, reset_sequence
from config.settings import settings
from config.timeutil import iso_utc, now_utc_naive, now_wib
from models.user import User
from services import backup_monitoring_service
from services.audit_service import record_audit
from services.auth_service import verify_password
from services.rbac_middleware import invalidate_account_cache
from services.reservasi.realtime import broadcast_event
from services.state_backend import get_state_backend
from services.ttl_cache import invalidate_cache
from services.upload_security import (
    UploadValidationError,
    detect_image_mime,
    validate_image_magic_and_decode,
    validate_pdf_magic,
)

logger = logging.getLogger("tdc.restore")

RESTORE_CONFIRMATION_PHRASE = "PULIHKAN DATABASE"
MAX_WEB_RESTORE_UPLOAD_BYTES = 4 * 1024 * 1024
MAX_GZIP_DECOMPRESSED_BYTES = 32 * 1024 * 1024
MAX_CLI_GZIP_DECOMPRESSED_BYTES = 256 * 1024 * 1024
MAX_GZIP_DECOMPRESSION_RATIO = 50.0
MIN_GZIP_RATIO_CHECK_BYTES = 64 * 1024
PREVIEW_TOKEN_TTL_SECONDS = 300
_GZIP_MAGIC = b"\x1f\x8b"
_CHUNK_BYTES = 64 * 1024

_OMIT_COL = object()

PROTECTED_MONITORING_TABLES = frozenset({"audit_log", "login_attempt"})

REDACTED_SETTING_VARS = frozenset({
    "smtp_password",
    "ai_api_key",
    "ai_omniroute_api_key",
    "ai_gemini_api_key",
    "google_oauth_refresh_token",
    "google_oauth_access_token",
    "google_oauth_client_secret",
})

# Urutan topologi ketat sesuai Foreign Key (`dokumen` sebelum `sertifikasi`).
MONITORING_RESTORE_ORDER: Tuple[str, ...] = (
    "kode_jabatan",
    "master_jenis_sertifikasi",
    "pegawai",
    "users",
    "account_requests",
    "ellipse_sync_config",
    "dokumen",
    "lampiran_kegiatan",
    "template_sertifikat_eksternal",
    "pelatihan",
    "sertifikasi",
    "riwayat_sertifikasi",
    "sertifikat_eksternal",
    "jadwal_pelatihan_mingguan",
    "dokumen_sertifikasi",
    "dokumen_pelatihan",
    "dokumen_riwayat",
    "log_notifikasi_email",
    "kpi_snapshot",
)

RESERVASI_RESTORE_MAP: Tuple[Tuple[str, str], ...] = (
    ("rooms", "room"),
    ("agendas", "agenda"),
    ("presensi_peserta", "presensi_peserta"),
    ("presensi_media", "presensi_media"),
    ("slideshows", "slideshow"),
    ("slideshow_media", "slideshow_media"),
    ("settings", "settings"),
    ("pages", "pages"),
    ("portal_access", "portal_user_access"),
    ("email_logs", "email_log_reservasi"),
)

RESERVASI_LABELS: Dict[str, str] = {
    "rooms": "Master Ruangan TDC",
    "agendas": "Agenda & Reservasi Ruangan",
    "presensi_peserta": "Daftar Hadir Presensi QR",
    "presensi_media": "Metadata Foto Presensi",
    "slideshows": "Banner Slideshow Portal",
    "slideshow_media": "Media Slideshow",
    "settings": "Pengaturan Sistem & Kontak",
    "pages": "Halaman CMS Portal",
    "portal_access": "Hak Akses Portal TDC",
    "email_logs": "Log Pengiriman Email Reservasi",
}

_NATURAL_KEY_COLS: Dict[str, Tuple[Tuple[str, ...], ...]] = {
    "kode_jabatan": (("kode_jabatan",),),
    "master_jenis_sertifikasi": (("kode_sertifikasi",),),
    "pegawai": (("nid",), ("email_korporat",)),
    "users": (("username_nid",), ("id_pegawai",)),
    "account_requests": (),
    "template_sertifikat_eksternal": (),
    "dokumen": (),
    "lampiran_kegiatan": (("subfolder_ftp", "sha256"),),
    "pelatihan": (("id_pegawai", "judul_pelatihan", "tahun_pelaksanaan"), ("qr_token",)),
    "sertifikasi": (("id_pegawai", "judul_sertifikasi", "tahun_sertifikasi"),),
    "riwayat_sertifikasi": (),
    "sertifikat_eksternal": (("nomor_sertifikat",), ("qr_token",)),
    "log_notifikasi_email": (("id_sertifikasi", "tipe_pengingat", "periode_key"),),
    "kpi_snapshot": (),
    "room": (),
    "agenda": (("agenda_kode",), ("id_jadwal_pelatihan",), ("presensi_token",)),
    "presensi_peserta": (("agenda_id", "tgl_presensi", "email_norm"), ("agenda_id", "tgl_presensi", "nid_norm")),
    "presensi_media": (("presensi_id", "jenis_media"),),
    "slideshow": (),
    "slideshow_media": (("filename",),),
    "settings": (("setting_variable",),),
    "pages": (("slug",),),
    "portal_user_access": (("id_user",), ("username_nid",)),
    "email_log_reservasi": (),
}


def decompress_gzip_safely(
    raw_gz: bytes,
    *,
    max_bytes: int = MAX_GZIP_DECOMPRESSED_BYTES,
    max_ratio: float = MAX_GZIP_DECOMPRESSION_RATIO,
) -> bytes:
    """Dekompresi .json.gz secara streaming per chunk dengan guard anti-gzip-bomb."""
    if not raw_gz or len(raw_gz) < 2 or not raw_gz.startswith(_GZIP_MAGIC):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Berkas tidak valid: magic bytes bukan arsip Gzip (.json.gz).",
        )

    compressed_len = max(1, len(raw_gz))
    out_chunks: List[bytes] = []
    total = 0

    try:
        with gzip.GzipFile(fileobj=io.BytesIO(raw_gz), mode="rb") as gz:
            while True:
                chunk = gz.read(_CHUNK_BYTES)
                if not chunk:
                    break
                total += len(chunk)
                if total > max_bytes:
                    raise HTTPException(
                        status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                        detail=f"Ukuran hasil dekompresi melebihi batas aman {max_bytes // (1024 * 1024)} MB.",
                    )
                if total >= MIN_GZIP_RATIO_CHECK_BYTES and (total / compressed_len) > max_ratio:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail="Berkas ditolak: rasio dekompresi mencurigakan (potensi gzip bomb).",
                    )
                out_chunks.append(chunk)
    except HTTPException:
        raise
    except (OSError, EOFError, zlib.error):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Berkas arsip .json.gz rusak atau tidak dapat didekompresi.",
        )

    return b"".join(out_chunks)


def parse_reservasi_snapshot_bytes(raw_bytes: bytes) -> Dict[str, Any]:
    """Memvalidasi struktur JSON snapshot Manajemen TDC (`schema == 'reservasi'`)."""
    if not raw_bytes:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Berkas snapshot kosong.")
    try:
        obj = json.loads(raw_bytes.decode("utf-8"))
    except UnicodeDecodeError:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Berkas snapshot harus ber-encoding UTF-8.")
    except json.JSONDecodeError:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Format JSON snapshot Reservasi tidak valid.")

    if not isinstance(obj, dict) or obj.get("schema") != "reservasi":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Snapshot ditolak: properti 'schema' wajib bernilai 'reservasi'.",
        )

    allowed_sections = {sec for sec, _ in RESERVASI_RESTORE_MAP}
    allowed_top = {"generated_at", "schema", *allowed_sections}
    unknown = set(obj.keys()) - allowed_top
    if unknown:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Snapshot mengandung kunci tidak dikenal: {', '.join(sorted(unknown))}.",
        )

    sections: Dict[str, List[Dict[str, Any]]] = {}
    for sec, _ in RESERVASI_RESTORE_MAP:
        rows = obj.get(sec, [])
        if rows is None:
            rows = []
        if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Seksi '{sec}' dalam snapshot wajib berupa daftar objek.",
            )
        sections[sec] = rows

    return {
        "schema": "reservasi",
        "generated_at": obj.get("generated_at"),
        "sections": sections,
    }


def parse_monitoring_snapshot_bytes(
    raw_bytes: bytes,
    *,
    max_decompressed_bytes: int = MAX_GZIP_DECOMPRESSED_BYTES,
    max_ratio: float = MAX_GZIP_DECOMPRESSION_RATIO,
) -> Dict[str, Any]:
    """Mendekompresi aman & memvalidasi struktur snapshot Monitoring (`.json.gz`)."""
    raw_json = decompress_gzip_safely(
        raw_bytes,
        max_bytes=max_decompressed_bytes,
        max_ratio=max_ratio,
    )
    try:
        obj = json.loads(raw_json.decode("utf-8"))
    except UnicodeDecodeError:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Isi JSON snapshot harus UTF-8.")
    except json.JSONDecodeError:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Format JSON di dalam .json.gz tidak valid.")

    meta = obj.get("meta") if isinstance(obj, dict) else None
    tables = obj.get("tables") if isinstance(obj, dict) else None
    if not isinstance(meta, dict) or meta.get("schema") != "public" or not isinstance(tables, dict):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Snapshot ditolak: metadata wajib memuat schema='public' dan objek 'tables'.",
        )

    allowed_tables = set(backup_monitoring_service.MONITORING_BACKUP_TABLES)
    unknown = set(tables.keys()) - allowed_tables
    if unknown:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Snapshot mengandung tabel di luar allowlist: {', '.join(sorted(unknown))}.",
        )

    clean_tables: Dict[str, List[Dict[str, Any]]] = {}
    for tbl, rows in tables.items():
        if rows is None:
            rows = []
        if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Tabel '{tbl}' dalam snapshot wajib berupa daftar objek.",
            )
        clean_tables[tbl] = rows

    return {
        "schema": "public",
        "meta": meta,
        "tables": clean_tables,
    }


def _effective_schema(db: Session, scope: str) -> Optional[str]:
    if is_sqlite(db):
        return None
    return "reservasi" if scope == "reservasi" else None


def _reflect_table(db: Session, table_name: str, schema: Optional[str]) -> Table:
    md = MetaData()
    bind = db.get_bind()
    return Table(table_name, md, autoload_with=bind, schema=schema)


def _decode_binary_payload(table_name: str, val: str, mime_hint: Optional[str] = None) -> bytes:
    b64_part = val[len("base64:"):]
    try:
        raw_bin = base64.b64decode(b64_part, validate=True)
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Data biner base64 pada tabel '{table_name}' tidak valid.",
        )

    if table_name == "template_sertifikat_eksternal":
        try:
            validate_image_magic_and_decode(raw_bin)
        except UploadValidationError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    elif table_name == "dokumen":
        hint = (mime_hint or "").lower()
        try:
            if hint.startswith("image/"):
                detect_image_mime(raw_bin)
            else:
                validate_pdf_magic(raw_bin)
        except UploadValidationError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    return raw_bin


def _coerce_column_value(col, raw_val: Any, table_name: str, row_ctx: Dict[str, Any]) -> Any:
    if isinstance(raw_val, str) and (
        raw_val == "[BINARY_OMITTED]" or raw_val.startswith("[BINARY_OMITTED:")
    ):
        return _OMIT_COL

    ctype = col.type
    if isinstance(ctype, LargeBinary):
        if raw_val is None:
            return None if col.nullable else _OMIT_COL
        if isinstance(raw_val, str) and raw_val.startswith("base64:"):
            return _decode_binary_payload(table_name, raw_val, mime_hint=row_ctx.get("mime_type"))
        if isinstance(raw_val, (bytes, bytearray)):
            return bytes(raw_val)
        return _OMIT_COL

    if isinstance(ctype, DateTime):
        if raw_val is None or raw_val == "":
            return None
        if isinstance(raw_val, datetime):
            return raw_val.astimezone(timezone.utc).replace(tzinfo=None) if raw_val.tzinfo else raw_val
        if isinstance(raw_val, str):
            try:
                parsed = datetime.fromisoformat(raw_val.strip().replace("Z", "+00:00"))
                return parsed.astimezone(timezone.utc).replace(tzinfo=None) if parsed.tzinfo else parsed
            except ValueError:
                try:
                    d = date.fromisoformat(raw_val.strip()[:10])
                    return datetime(d.year, d.month, d.day)
                except ValueError:
                    return None
        return None

    if isinstance(ctype, Date):
        if raw_val is None or raw_val == "":
            return None
        if isinstance(raw_val, datetime):
            return raw_val.date()
        if isinstance(raw_val, date):
            return raw_val
        if isinstance(raw_val, str):
            try:
                return date.fromisoformat(raw_val.strip()[:10])
            except ValueError:
                return None
        return None

    if isinstance(ctype, Boolean):
        if raw_val is None:
            return None
        if isinstance(raw_val, bool):
            return raw_val
        if isinstance(raw_val, (int, float)):
            return bool(raw_val)
        if isinstance(raw_val, str):
            return raw_val.strip().lower() in ("1", "true", "yes", "on")
        return bool(raw_val)

    if isinstance(ctype, (Integer, SmallInteger)):
        if raw_val is None or raw_val == "":
            return None
        if isinstance(raw_val, bool):
            return 1 if raw_val else 0
        try:
            return int(raw_val)
        except (TypeError, ValueError):
            return None

    if raw_val is None:
        return None
    if isinstance(raw_val, str):
        return raw_val
    return str(raw_val)


def _normalize_row_fields(table_name: str, row: Dict[str, Any]) -> Dict[str, Any]:
    out = dict(row)
    if table_name == "pegawai":
        if isinstance(out.get("nid"), str):
            out["nid"] = out["nid"].strip().upper()
        if isinstance(out.get("email_korporat"), str):
            from services.nid_utils import normalize_email_address
            out["email_korporat"] = normalize_email_address(out["email_korporat"], nid=out.get("nid"))
    elif table_name == "users":
        if isinstance(out.get("username_nid"), str):
            out["username_nid"] = out["username_nid"].strip().upper()
    elif table_name == "portal_user_access":
        if isinstance(out.get("username_nid"), str):
            out["username_nid"] = out["username_nid"].strip().upper()
    elif table_name == "agenda":
        if isinstance(out.get("agenda_kode"), str):
            out["agenda_kode"] = out["agenda_kode"].strip().upper()
        if isinstance(out.get("agenda_pic_nid"), str):
            out["agenda_pic_nid"] = out["agenda_pic_nid"].strip().upper()
        if isinstance(out.get("agenda_pic_email"), str):
            out["agenda_pic_email"] = out["agenda_pic_email"].strip().lower()
    elif table_name == "pages":
        from controllers.reservasi.setting_controller import _clean_page_body

        if "page_body" in out:
            out["page_body"] = _clean_page_body(out.get("page_body"))
        if "page_body_en" in out and out.get("page_body_en") is not None:
            out["page_body_en"] = _clean_page_body(out.get("page_body_en"))
    return out


def _find_existing_pk(
    db: Session,
    tbl: Table,
    pk_cols: Sequence[str],
    row_vals: Dict[str, Any],
    table_name: str,
) -> Optional[Tuple[Any, ...]]:
    if pk_cols and all(row_vals.get(c) is not None for c in pk_cols):
        conds = [tbl.c[c] == row_vals[c] for c in pk_cols]
        found = db.execute(select(*[tbl.c[c] for c in pk_cols]).where(and_(*conds))).first()
        if found is not None:
            return tuple(found)

    for nk_tuple in _NATURAL_KEY_COLS.get(table_name, ()):
        if all(c in tbl.c and row_vals.get(c) is not None for c in nk_tuple):
            conds = [tbl.c[c] == row_vals[c] for c in nk_tuple]
            found = db.execute(select(*[tbl.c[c] for c in pk_cols]).where(and_(*conds))).first()
            if found is not None:
                return tuple(found)

    return None


def _is_protected_setting_row(db: Session, tbl: Table, row_vals: Dict[str, Any]) -> bool:
    var_name = str(row_vals.get("setting_variable") or "").strip()
    incoming_val = row_vals.get("setting_value")
    is_blank_or_redacted = incoming_val in (None, "", "[REDACTED]")

    if var_name in REDACTED_SETTING_VARS and is_blank_or_redacted:
        return True

    if is_blank_or_redacted and var_name and "setting_value" in tbl.c:
        cur_val = db.execute(
            select(tbl.c.setting_value).where(tbl.c.setting_variable == var_name)
        ).scalar()
        if isinstance(cur_val, str) and cur_val.startswith("enc:v1:"):
            return True

    return False


def _fk_exists(db: Session, table_name: str, col_name: str, val: Any, schema: Optional[str]) -> bool:
    if val is None:
        return False
    tbl = _reflect_table(db, table_name, schema)
    return db.execute(select(tbl.c[col_name]).where(tbl.c[col_name] == val)).first() is not None


def _preview_table_stats(
    db: Session,
    table_name: str,
    label: str,
    rows: List[Dict[str, Any]],
    schema: Optional[str],
    warnings: List[str],
) -> Dict[str, Any]:
    tbl = _reflect_table(db, table_name, schema)
    pk_cols = [c.name for c in tbl.primary_key.columns]
    rows_in_db = int(db.execute(select(func.count()).select_from(tbl)).scalar() or 0)

    to_insert = 0
    to_update = 0
    skipped_protected = 0
    saw_binary_omitted = False
    saw_redacted_new_user = False

    for raw_row in rows:
        norm = _normalize_row_fields(table_name, raw_row)
        coerced: Dict[str, Any] = {}
        for col in tbl.columns:
            if col.name not in norm:
                continue
            val = _coerce_column_value(col, norm[col.name], table_name, norm)
            if val is _OMIT_COL:
                saw_binary_omitted = True
                continue
            coerced[col.name] = val

        if table_name == "settings" and _is_protected_setting_row(db, tbl, coerced):
            skipped_protected += 1
            continue

        matched = _find_existing_pk(db, tbl, pk_cols, coerced, table_name)
        if table_name == "slideshow_media" and matched is None and "isi" not in coerced:
            skipped_protected += 1
            continue

        if matched is not None:
            to_update += 1
        else:
            to_insert += 1
            if table_name == "users" and coerced.get("password_hash") in (None, "", "[REDACTED]"):
                saw_redacted_new_user = True

    if saw_binary_omitted:
        warnings.append(
            f"Tabel '{table_name}' memuat penanda [BINARY_OMITTED]; biner PDF/gambar yang masih ada di DB akan dipertahankan."
        )
    if saw_redacted_new_user:
        warnings.append(
            "Ada akun baru pada backup dengan password [REDACTED]; akun akan dibuat nonaktif (is_active=0) & terkunci hingga password direset Admin."
        )
    if table_name == "slideshow_media" and skipped_protected > 0:
        warnings.append(
            f"{skipped_protected} baris slideshow_media baru dilewati karena arsip JSON tidak menyertakan biner gambar."
        )

    return {
        "table": table_name,
        "label": label,
        "rows_in_file": len(rows),
        "rows_in_db": rows_in_db,
        "to_insert": to_insert,
        "to_update": to_update,
        "skipped_protected": skipped_protected,
        "protected": False,
    }


def preview_restore(
    db: Session,
    scope: str,
    raw_bytes: bytes,
    current_user: Optional[Dict[str, Any]] = None,
    *,
    max_decompressed_bytes: int = MAX_GZIP_DECOMPRESSED_BYTES,
) -> Dict[str, Any]:
    """Dry-run validasi & perbandingan snapshot terhadap DB tanpa melakukan mutasi."""
    if scope not in ("monitoring", "reservasi"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Scope restore tidak valid.")

    file_sha256 = hashlib.sha256(raw_bytes).hexdigest()
    warnings: List[str] = []
    schema = _effective_schema(db, scope)
    table_stats: List[Dict[str, Any]] = []

    if scope == "reservasi":
        parsed = parse_reservasi_snapshot_bytes(raw_bytes)
        sections = parsed["sections"]
        for sec, tbl_name in RESERVASI_RESTORE_MAP:
            stat = _preview_table_stats(
                db,
                tbl_name,
                RESERVASI_LABELS.get(sec, tbl_name),
                sections.get(sec, []),
                schema,
                warnings,
            )
            stat["section"] = sec
            table_stats.append(stat)
    else:
        parsed = parse_monitoring_snapshot_bytes(
            raw_bytes,
            max_decompressed_bytes=max_decompressed_bytes,
        )
        tables = parsed["tables"]
        for tbl_name in MONITORING_RESTORE_ORDER:
            if tbl_name not in tables:
                continue
            table_stats.append(
                _preview_table_stats(
                    db,
                    tbl_name,
                    backup_monitoring_service.TABLE_LABELS.get(tbl_name, tbl_name),
                    tables[tbl_name],
                    schema,
                    warnings,
                )
            )
        for prot_tbl in sorted(PROTECTED_MONITORING_TABLES):
            if prot_tbl in tables:
                tbl = _reflect_table(db, prot_tbl, schema)
                rows_in_db = int(db.execute(select(func.count()).select_from(tbl)).scalar() or 0)
                file_cnt = len(tables[prot_tbl])
                table_stats.append({
                    "table": prot_tbl,
                    "label": backup_monitoring_service.TABLE_LABELS.get(prot_tbl, prot_tbl),
                    "rows_in_file": file_cnt,
                    "rows_in_db": rows_in_db,
                    "to_insert": 0,
                    "to_update": 0,
                    "skipped_protected": file_cnt,
                    "protected": True,
                })
        warnings.append(
            "Tabel 'audit_log' dan 'login_attempt' dilindungi permanen (tidak dihapus/ditimpa oleh operasi restore)."
        )

    dedup_warnings = list(dict.fromkeys(warnings))
    preview_token = secrets.token_urlsafe(32)
    actor_id = int((current_user or {}).get("id_user") or 0)
    get_state_backend().set_json(
        f"restore_preview:{preview_token}",
        {
            "user_id": actor_id,
            "sha256": file_sha256,
            "scope": scope,
            "created_at": iso_utc(now_utc_naive()),
        },
        ttl_seconds=PREVIEW_TOKEN_TTL_SECONDS,
    )

    return {
        "scope": scope,
        "sha256": file_sha256,
        "preview_token": preview_token,
        "ttl_seconds": PREVIEW_TOKEN_TTL_SECONDS,
        "confirmation_phrase": RESTORE_CONFIRMATION_PHRASE,
        "tables": table_stats,
        "totals": {
            "rows_in_file": sum(t["rows_in_file"] for t in table_stats),
            "to_insert": sum(t["to_insert"] for t in table_stats),
            "to_update": sum(t["to_update"] for t in table_stats),
            "skipped_protected": sum(t["skipped_protected"] for t in table_stats),
        },
        "warnings": dedup_warnings,
    }


# Melakukan upsert baris snapshot per tabel dengan validasi foreign key, natural key, dan sequence
def _upsert_table_rows(
    db: Session,
    scope: str,
    table_name: str,
    rows: List[Dict[str, Any]],
    schema: Optional[str],
    actor_user_id: int,
    actor_nid: str,
    warnings: List[str],
) -> Dict[str, int]:
    tbl = _reflect_table(db, table_name, schema)
    pk_cols = [c.name for c in tbl.primary_key.columns]
    inserted = 0
    updated = 0
    skipped = 0

    for raw_row in rows:
        norm = _normalize_row_fields(table_name, raw_row)
        vals: Dict[str, Any] = {}
        for col in tbl.columns:
            if col.name not in norm:
                continue
            cval = _coerce_column_value(col, norm[col.name], table_name, norm)
            if cval is _OMIT_COL:
                continue
            vals[col.name] = cval

        if table_name == "settings" and _is_protected_setting_row(db, tbl, vals):
            skipped += 1
            continue

        # Validasi relasi nullable & guard proteksi baris penting
        if table_name == "sertifikasi" and vals.get("id_dokumen") is not None:
            if not _fk_exists(db, "dokumen", "id_dokumen", vals["id_dokumen"], schema):
                vals["id_dokumen"] = None
                warnings.append("Sebagian relasi id_dokumen pada sertifikasi dilepas karena dokumen belum tersedia.")
        elif table_name == "lampiran_kegiatan" and vals.get("id_dokumen") is not None:
            if not _fk_exists(db, "dokumen", "id_dokumen", vals["id_dokumen"], schema):
                vals["id_dokumen"] = None
                warnings.append("Sebagian relasi id_dokumen pada lampiran_kegiatan dilepas karena dokumen belum tersedia.")
        elif table_name == "sertifikat_eksternal" and vals.get("id_template") is not None:
            if not _fk_exists(db, "template_sertifikat_eksternal", "id_template", vals["id_template"], schema):
                vals["id_template"] = None
        elif table_name == "agenda" and vals.get("room_id") is not None:
            if not _fk_exists(db, "room", "room_id", vals["room_id"], schema):
                vals["room_id"] = None
        elif table_name == "email_log_reservasi" and vals.get("agenda_id") is not None:
            if not _fk_exists(db, "agenda", "agenda_id", vals["agenda_id"], schema):
                vals["agenda_id"] = None
        elif table_name == "portal_user_access":
            uid = vals.get("id_user")
            pub_schema = None if is_sqlite(db) else None
            if uid is None or not _fk_exists(db, "users", "id_user", uid, pub_schema):
                skipped += 1
                warnings.append("Baris portal_user_access tanpa user induk di tabel users dilewati.")
                continue

        matched_pk = _find_existing_pk(db, tbl, pk_cols, vals, table_name)

        if table_name == "slideshow_media" and matched_pk is None and "isi" not in vals:
            skipped += 1
            continue

        if table_name == "users":
            is_actor = (
                actor_user_id > 0
                and (
                    (matched_pk and len(matched_pk) == 1 and int(matched_pk[0]) == actor_user_id)
                    or (actor_nid and str(vals.get("username_nid") or "").upper() == actor_nid)
                )
            )
            if vals.get("password_hash") in (None, "", "[REDACTED]"):
                if matched_pk is not None:
                    vals.pop("password_hash", None)
                else:
                    vals["password_hash"] = f"!LOCKED_{secrets.token_hex(24)}"
                    vals["is_active"] = 0
            if is_actor:
                vals["role"] = "admin"
                vals["is_active"] = 1
                vals["deleted_at"] = None

        if table_name == "portal_user_access" and actor_user_id > 0:
            if int(vals.get("id_user") or 0) == actor_user_id:
                vals["reservasi_role"] = "admin"
                vals["can_manage_master"] = 1

        if matched_pk is not None:
            upd_vals = {k: v for k, v in vals.items() if k not in pk_cols}
            if upd_vals:
                conds = [tbl.c[c] == pv for c, pv in zip(pk_cols, matched_pk)]
                db.execute(update(tbl).where(and_(*conds)).values(**upd_vals))
            updated += 1
        else:
            db.execute(tbl.insert().values(**vals))
            inserted += 1

    db.flush()

    if len(pk_cols) == 1 and isinstance(tbl.c[pk_cols[0]].type, (Integer, SmallInteger)):
        reset_sequence(db, table_name, pk_cols[0], schema=schema)

    return {"inserted": inserted, "updated": updated, "skipped": skipped}


# Menjalankan penulisan seluruh tabel restore berurutan sesuai skema dalam satu transaksi atomik
def _apply_restore_tables(
    db: Session,
    scope: str,
    parsed: Dict[str, Any],
    schema: Optional[str],
    actor_user_id: int,
    actor_nid: str,
    warnings: List[str],
) -> Dict[str, Dict[str, int]]:
    summary: Dict[str, Dict[str, int]] = {}
    if scope == "reservasi":
        sections = parsed["sections"]
        for sec, tbl_name in RESERVASI_RESTORE_MAP:
            rows = sections.get(sec, [])
            if not rows:
                summary[tbl_name] = {"inserted": 0, "updated": 0, "skipped": 0}
                continue
            summary[tbl_name] = _upsert_table_rows(
                db, scope, tbl_name, rows, schema, actor_user_id, actor_nid, warnings
            )
    else:
        tables = parsed["tables"]
        for tbl_name in MONITORING_RESTORE_ORDER:
            rows = tables.get(tbl_name, [])
            if not rows:
                summary[tbl_name] = {"inserted": 0, "updated": 0, "skipped": 0}
                continue
            summary[tbl_name] = _upsert_table_rows(
                db, scope, tbl_name, rows, schema, actor_user_id, actor_nid, warnings
            )
    return summary


def _create_safety_snapshot_before_restore(
    db: Session,
    scope: str,
    actor_nid: str,
    warnings: List[str],
) -> Optional[str]:
    try:
        if scope == "reservasi":
            from controllers.reservasi.backup_controller import _build_snapshot_bytes, _persist_backup_artifact

            ts = now_wib().strftime("%Y%m%d_%H%M%S_%f")[:21]
            fname = f"pre_restore_reservasi_{ts}.json"
            snap_bytes, _ = _build_snapshot_bytes(db)
            _persist_backup_artifact(fname, snap_bytes)
            return fname

        info = backup_monitoring_service.create_monitoring_backup(
            db,
            created_by=f"{actor_nid or 'ADMIN'}_PRE_RESTORE",
            include_pdfs=False,
        )
        return info.get("filename")
    except OSError:
        warnings.append("Auto safety snapshot sebelum restore dilewati karena storage lokal read-only.")
        return None
    except Exception:
        logger.exception("Gagal membuat pre-restore safety snapshot (%s)", scope)
        warnings.append("Auto safety snapshot sebelum restore gagal dibuat; lanjut mengeksekusi transaksi atomik.")
        return None


def execute_restore(
    db: Session,
    scope: str,
    raw_bytes: bytes,
    *,
    current_user: Optional[Dict[str, Any]],
    request: Any = None,
    preview_token: str = "",
    password: str = "",
    konfirmasi: str = "",
    skip_web_guards: bool = False,
    max_decompressed_bytes: int = MAX_GZIP_DECOMPRESSED_BYTES,
) -> Dict[str, Any]:
    """Menjalankan restore atomik terkontrol setelah seluruh lapis keamanan terverifikasi."""
    if scope not in ("monitoring", "reservasi"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Scope restore tidak valid.")

    file_sha256 = hashlib.sha256(raw_bytes).hexdigest()
    actor_id = int((current_user or {}).get("id_user") or 0)
    actor_nid = str((current_user or {}).get("username_nid") or (current_user or {}).get("sub") or "ADMIN").strip().upper()

    if not skip_web_guards:
        if not settings.allow_web_db_restore:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Restore database melalui web dinonaktifkan di lingkungan ini (ALLOW_WEB_DB_RESTORE=0). Gunakan CLI scripts/restore_snapshot.py.",
            )
        if str(konfirmasi or "").strip().upper() != RESTORE_CONFIRMATION_PHRASE:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f'Ketik frasa konfirmasi persis "{RESTORE_CONFIRMATION_PHRASE}" untuk melanjutkan.',
            )
        user_row = (
            db.query(User)
            .filter(User.id_user == actor_id, User.deleted_at.is_(None), User.is_active == 1)
            .first()
        )
        if not user_row or not verify_password(str(password or ""), user_row.password_hash):
            # Gunakan 403 (bukan 401) agar sesi admin tidak otomatis logout pada frontend api.js
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Password Admin salah. Pemulihan database dibatalkan.",
            )
        token_clean = str(preview_token or "").strip()
        token_payload = get_state_backend().pop_json(f"restore_preview:{token_clean}") if token_clean else None
        if (
            not isinstance(token_payload, dict)
            or token_payload.get("scope") != scope
            or int(token_payload.get("user_id") or -1) != actor_id
            or token_payload.get("sha256") != file_sha256
        ):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Token pratinjau tidak valid, sudah kedaluwarsa, atau berkas berubah. Lakukan pratinjau ulang.",
            )

    parsed = (
        parse_reservasi_snapshot_bytes(raw_bytes)
        if scope == "reservasi"
        else parse_monitoring_snapshot_bytes(raw_bytes, max_decompressed_bytes=max_decompressed_bytes)
    )

    warnings: List[str] = []
    safety_snapshot = _create_safety_snapshot_before_restore(db, scope, actor_nid, warnings)
    schema = _effective_schema(db, scope)

    try:
        table_summary = _apply_restore_tables(
            db,
            scope,
            parsed,
            schema,
            actor_id,
            actor_nid,
            warnings,
        )
        total_inserted = sum(v["inserted"] for v in table_summary.values())
        total_updated = sum(v["updated"] for v in table_summary.values())
        total_skipped = sum(v["skipped"] for v in table_summary.values())

        aksi = "RESTORE_DATABASE_RESERVASI" if scope == "reservasi" else "RESTORE_DATABASE_MONITORING"
        entitas = "Database Reservasi" if scope == "reservasi" else "Database Monitoring"
        rincian = (
            f"Restore {scope} (sha256={file_sha256[:16]}...): "
            f"insert={total_inserted}, update={total_updated}, skipped={total_skipped}, "
            f"safety_backup={safety_snapshot or '-'}"
        )
        record_audit(
            aksi,
            entitas,
            file_sha256[:16],
            rincian,
            current_user,
            request=request,
            db=db,
            modul="reservasi" if scope == "reservasi" else "monitoring",
        )
        db.commit()
    except HTTPException:
        db.rollback()
        raise
    except SQLAlchemyError as exc:
        db.rollback()
        logger.exception("Restore database %s gagal (rollback penuh)", scope)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Pemulihan database gagal dan dibatalkan penuh (rollback): {exc.__class__.__name__}.",
        )
    except Exception:
        db.rollback()
        logger.exception("Restore database %s gagal tak terduga (rollback penuh)", scope)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Pemulihan database gagal tak terduga; seluruh perubahan telah dibatalkan (rollback).",
        )

    invalidate_cache()
    invalidate_account_cache()
    try:
        broadcast_event("backup_restored", {"scope": scope, "sha256": file_sha256[:16]})
    except Exception:
        pass

    return {
        "scope": scope,
        "sha256": file_sha256,
        "safety_snapshot": safety_snapshot,
        "totals": {
            "inserted": total_inserted,
            "updated": total_updated,
            "skipped": total_skipped,
        },
        "tables": table_summary,
        "warnings": list(dict.fromkeys(warnings)),
    }
