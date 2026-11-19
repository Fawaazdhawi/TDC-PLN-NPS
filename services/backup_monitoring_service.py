"""
Service Backup Database Monitoring Sertifikat (Khusus Admin)
Mendukung Cloud PostgreSQL (Neon) maupun SQLite lokal melalui snapshot JSON terkompresi (.json.gz)
yang portabel, deterministik, dan aman (hash kata sandi disamarkan).
"""

import base64
import gzip
import hashlib
import json
import os
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any, Dict, List

from fastapi import HTTPException
from sqlalchemy import inspect, text
from sqlalchemy.orm import Session

from config.database import ACTIVE_DB_MODE, engine
from config.paths import BACKUP_DIR

MONITORING_BACKUP_TABLES: tuple[str, ...] = (
    "kode_jabatan",
    "master_jenis_sertifikasi",
    "pegawai",
    "users",
    "ellipse_sync_config",
    "template_sertifikat_eksternal",
    "pelatihan",
    "sertifikasi",
    "riwayat_sertifikasi",
    "sertifikat_eksternal",
    "jadwal_pelatihan_mingguan",
    "dokumen",
    "dokumen_sertifikasi",
    "dokumen_pelatihan",
    "dokumen_riwayat",
    "log_notifikasi_email",
    "audit_log",
    "kpi_snapshot",
    "login_attempt",
)

TABLE_LABELS: Dict[str, str] = {
    "kode_jabatan": "Master Kode Jabatan",
    "master_jenis_sertifikasi": "Master Jenis Sertifikasi",
    "pegawai": "Data Pegawai",
    "users": "Akun Login & Role (hash disamarkan)",
    "ellipse_sync_config": "Konfigurasi Sync Ellipse",
    "template_sertifikat_eksternal": "Template Sertifikat Eksternal",
    "pelatihan": "Data Pelatihan",
    "sertifikasi": "Sertifikasi Internal Aktif",
    "riwayat_sertifikasi": "Riwayat / Arsip Sertifikasi",
    "sertifikat_eksternal": "Sertifikat Eksternal",
    "jadwal_pelatihan_mingguan": "Jadwal Pelatihan Mingguan (Bridge)",
    "dokumen": "Metadata Berkas PDF (Dokumen)",
    "dokumen_sertifikasi": "Berkas PDF Sertifikasi (Legacy)",
    "dokumen_pelatihan": "Berkas PDF Pelatihan (Legacy)",
    "dokumen_riwayat": "Berkas PDF Riwayat (Legacy)",
    "log_notifikasi_email": "Log Notifikasi Email",
    "audit_log": "Jejak Audit Sistem",
    "kpi_snapshot": "Snapshot KPI",
    "login_attempt": "Catatan Percobaan Login",
}

_REDACTED_COLUMNS = {
    "password_hash",
    "smtp_password",
    "ai_api_key",
    "ai_omniroute_api_key",
    "ai_gemini_api_key",
}
_BINARY_TABLES = {"dokumen", "dokumen_sertifikasi", "dokumen_pelatihan", "dokumen_riwayat"}


def get_backup_dir() -> str:
    custom = os.getenv("MONITORING_BACKUP_DIR", "").strip()
    target = custom or os.path.join(BACKUP_DIR, "monitoring")
    os.makedirs(target, exist_ok=True)
    return target


def _serialize_cell(col_name: str, val: Any, include_pdfs: bool) -> Any:
    if col_name in _REDACTED_COLUMNS and val is not None:
        return "[REDACTED]"
    if val is None or isinstance(val, (bool, int, float, str)):
        return val
    if isinstance(val, Decimal):
        return float(val)
    if isinstance(val, (datetime, date)):
        return val.isoformat()
    if isinstance(val, (bytes, bytearray, memoryview)):
        raw = bytes(val)
        if include_pdfs:
            return "base64:" + base64.b64encode(raw).decode("ascii")
        return f"[BINARY_OMITTED:{len(raw)}_bytes]"
    return str(val)


def _quote_ident(ident: str) -> str:
    return '"' + ident.replace('"', '""') + '"'


def list_monitoring_backups() -> List[Dict[str, Any]]:
    backup_dir = get_backup_dir()
    items: List[Dict[str, Any]] = []
    for fname in sorted(os.listdir(backup_dir), reverse=True):
        if not fname.endswith(".json.gz") or not fname.startswith("monitoring_backup_"):
            continue
        fpath = os.path.join(backup_dir, fname)
        if not os.path.isfile(fpath):
            continue
        stat = os.stat(fpath)
        items.append({
            "filename": fname,
            "size_bytes": stat.st_size,
            "size_kb": round(stat.st_size / 1024, 1),
            "created_at": datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
            "format": "Snapshot JSON Terkompresi (.json.gz)",
        })
    return items


def get_monitoring_overview(db: Session) -> Dict[str, Any]:
    existing_tables = set(inspect(db.get_bind()).get_table_names())
    counts: Dict[str, int] = {}
    for tbl in MONITORING_BACKUP_TABLES:
        if tbl not in existing_tables:
            continue
        cnt = int(db.execute(text(f"SELECT COUNT(*) FROM {_quote_ident(tbl)}")).scalar() or 0)
        counts[tbl] = cnt
    return {
        "db_mode": ACTIVE_DB_MODE,
        "dialect": engine.dialect.name,
        "tables": counts,
        "labels": TABLE_LABELS,
        "total_rows": sum(counts.values()),
        "backups": list_monitoring_backups(),
    }


def create_monitoring_backup(
    db: Session,
    *,
    created_by: str,
    include_pdfs: bool = False,
) -> Dict[str, Any]:
    backup_dir = get_backup_dir()
    existing_tables = set(inspect(db.get_bind()).get_table_names())
    ts = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:19]
    suffix = "full" if include_pdfs else "meta"
    filename = f"monitoring_backup_{suffix}_{ts}.json.gz"
    dest_path = os.path.join(backup_dir, filename)
    tmp_path = dest_path + ".tmp"

    snapshot_tables: Dict[str, List[Dict[str, Any]]] = {}
    row_counts: Dict[str, int] = {}

    for tbl in MONITORING_BACKUP_TABLES:
        if tbl not in existing_tables:
            continue
        rows_out: List[Dict[str, Any]] = []
        result = db.execute(text(f"SELECT * FROM {_quote_ident(tbl)}")).mappings()
        skip_blob_col = (tbl in _BINARY_TABLES) and (not include_pdfs)
        for row in result:
            clean_row: Dict[str, Any] = {}
            for k, v in row.items():
                if skip_blob_col and k == "isi" and isinstance(v, (bytes, bytearray, memoryview)):
                    clean_row[k] = f"[PDF_BINARY_OMITTED:{len(bytes(v))}_bytes]"
                else:
                    clean_row[k] = _serialize_cell(k, v, include_pdfs)
            rows_out.append(clean_row)
        snapshot_tables[tbl] = rows_out
        row_counts[tbl] = len(rows_out)

    payload = {
        "meta": {
            "application": "Sistem Monitoring Pelatihan & Sertifikasi TDC — PT PLN Nusantara Power Services",
            "schema": "public",
            "db_mode": ACTIVE_DB_MODE,
            "dialect": engine.dialect.name,
            "created_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "created_by": created_by,
            "include_pdfs": bool(include_pdfs),
            "tables_count": len(snapshot_tables),
            "total_rows": sum(row_counts.values()),
            "row_counts": row_counts,
        },
        "tables": snapshot_tables,
    }

    raw_json = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    with gzip.open(tmp_path, "wb", compresslevel=6) as gz:
        gz.write(raw_json)
    os.replace(tmp_path, dest_path)

    sha256 = hashlib.sha256()
    with open(dest_path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            sha256.update(chunk)

    stat = os.stat(dest_path)
    return {
        "filename": filename,
        "size_bytes": stat.st_size,
        "size_kb": round(stat.st_size / 1024, 1),
        "tables_count": len(snapshot_tables),
        "total_rows": sum(row_counts.values()),
        "include_pdfs": bool(include_pdfs),
        "sha256": sha256.hexdigest(),
        "created_at": datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
    }


def resolve_backup_path(filename: str) -> str:
    safe_name = os.path.basename(filename or "")
    if not safe_name or safe_name != filename or not safe_name.startswith("monitoring_backup_") or not safe_name.endswith(".json.gz"):
        raise HTTPException(status_code=400, detail="Nama berkas backup tidak valid.")
    backup_dir = os.path.realpath(get_backup_dir())
    target = os.path.realpath(os.path.join(backup_dir, safe_name))
    if not target.startswith(backup_dir + os.sep) or not os.path.isfile(target):
        raise HTTPException(status_code=404, detail="Berkas backup tidak ditemukan.")
    return target


def delete_monitoring_backup(filename: str) -> Dict[str, Any]:
    target = resolve_backup_path(filename)
    os.remove(target)
    return {"filename": os.path.basename(target), "deleted": True}
