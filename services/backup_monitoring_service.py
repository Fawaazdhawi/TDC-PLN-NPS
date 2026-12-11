# ============================================================================
# KATEGORI        : BACKEND SERVICE - BACKUP SNAPSHOT MONITORING
# FUNGSI          : Pembuatan snapshot JSON terkompresi (.json.gz) secara
#                   streaming (PostgreSQL/SQLite), redaksi kolom secret, daftar
#                   arsip, resolusi path anti-traversal, & penghapusan backup.
# CARI            : [CARI: backup monitoring, snapshot json.gz, create_monitoring_backup, list_monitoring_backups]
# TITIK UBAH UTAMA: get_monitoring_overview, create_monitoring_backup, list_monitoring_backups, resolve_backup_path, delete_monitoring_backup
# ============================================================================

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
    "account_requests",
    "ellipse_sync_config",
    "template_sertifikat_eksternal",
    "pelatihan",
    "sertifikasi",
    "riwayat_sertifikasi",
    "sertifikat_eksternal",
    "jadwal_pelatihan_mingguan",
    "dokumen",
    "lampiran_kegiatan",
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
    "account_requests": "Antrean Permintaan Akun (hash disamarkan)",
    "ellipse_sync_config": "Konfigurasi Sync Ellipse",
    "template_sertifikat_eksternal": "Template Sertifikat Eksternal",
    "pelatihan": "Data Pelatihan",
    "sertifikasi": "Sertifikasi Internal Aktif",
    "riwayat_sertifikasi": "Riwayat / Arsip Sertifikasi",
    "sertifikat_eksternal": "Sertifikat Eksternal",
    "jadwal_pelatihan_mingguan": "Jadwal Pelatihan Mingguan (Bridge)",
    "dokumen": "Metadata Berkas PDF (Dokumen)",
    "lampiran_kegiatan": "Arsip Lampiran Kegiatan (Subfolder FTP)",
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
    "google_oauth_refresh_token",
    "google_oauth_access_token",
    "google_oauth_client_secret",
}
_BINARY_COLUMNS_BY_TABLE: Dict[str, set[str]] = {
    "dokumen": {"isi"},
    "template_sertifikat_eksternal": {"isi_bytes"},
    "dokumen_sertifikasi": {"file_base64"},
    "dokumen_pelatihan": {"file_base64"},
    "dokumen_riwayat": {"file_base64"},
}
_BINARY_TABLES = set(_BINARY_COLUMNS_BY_TABLE.keys())


def get_backup_dir() -> str:
    from config.settings import settings

    custom = settings.monitoring_backup_dir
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


# Mendaftar seluruh berkas snapshot backup Monitoring (.json.gz) terurut terbaru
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


# Menghitung ringkasan jumlah baris tiap tabel Monitoring untuk halaman admin backup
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


# Menulis snapshot Monitoring terkompresi (.json.gz) secara streaming dengan redaksi kolom sensitif
def create_monitoring_backup(
    db: Session,
    *,
    created_by: str,
    include_pdfs: bool = False,
) -> Dict[str, Any]:
    backup_dir = get_backup_dir()
    insp = inspect(db.get_bind())
    existing_tables = set(insp.get_table_names())
    ts = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:19]
    suffix = "full" if include_pdfs else "meta"
    filename = f"monitoring_backup_{suffix}_{ts}.json.gz"
    dest_path = os.path.join(backup_dir, filename)
    tmp_path = dest_path + ".tmp"

    active_tables = [tbl for tbl in MONITORING_BACKUP_TABLES if tbl in existing_tables]
    table_columns: Dict[str, List[str]] = {}
    row_counts: Dict[str, int] = {}

    for tbl in active_tables:
        all_cols = [col["name"] for col in insp.get_columns(tbl)]
        omitted = set() if include_pdfs else _BINARY_COLUMNS_BY_TABLE.get(tbl, set())
        selected = [c for c in all_cols if c not in omitted]
        if not selected:
            selected = all_cols[:1]
        table_columns[tbl] = selected
        row_counts[tbl] = int(db.execute(text(f"SELECT COUNT(*) FROM {_quote_ident(tbl)}")).scalar() or 0)

    meta = {
        "application": "Sistem Monitoring Pelatihan & Sertifikasi TDC — PT PLN Nusantara Power Services",
        "schema": "public",
        "db_mode": ACTIVE_DB_MODE,
        "dialect": engine.dialect.name,
        "created_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "created_by": created_by,
        "include_pdfs": bool(include_pdfs),
        "tables_count": len(active_tables),
        "total_rows": sum(row_counts.values()),
        "row_counts": row_counts,
    }

    # Streaming gzip writer langsung per baris (chunk 200) -> bebas amplifikasi RAM 4-5x
    actual_total_rows = 0
    with gzip.open(tmp_path, "wt", encoding="utf-8", compresslevel=6) as gz:
        gz.write('{"meta":')
        gz.write(json.dumps(meta, ensure_ascii=False, separators=(",", ":")))
        gz.write(',"tables":{')
        for t_idx, tbl in enumerate(active_tables):
            if t_idx > 0:
                gz.write(",")
            gz.write(json.dumps(tbl, ensure_ascii=False))
            gz.write(":[")

            selected_cols = table_columns[tbl]
            omitted_cols = () if include_pdfs else tuple(sorted(_BINARY_COLUMNS_BY_TABLE.get(tbl, set())))
            cols_sql = ", ".join(_quote_ident(c) for c in selected_cols)
            result = db.execute(text(f"SELECT {cols_sql} FROM {_quote_ident(tbl)}")).mappings()

            first_row = True
            tbl_count = 0
            while True:
                batch = result.fetchmany(200)
                if not batch:
                    break
                for row in batch:
                    clean_row = {k: _serialize_cell(k, v, include_pdfs) for k, v in row.items()}
                    for ocol in omitted_cols:
                        clean_row[ocol] = "[BINARY_OMITTED]"
                    if not first_row:
                        gz.write(",")
                    else:
                        first_row = False
                    gz.write(json.dumps(clean_row, ensure_ascii=False, separators=(",", ":")))
                    tbl_count += 1
            actual_total_rows += tbl_count
            gz.write("]")
        gz.write("}}")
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
        "tables_count": len(active_tables),
        "total_rows": actual_total_rows,
        "include_pdfs": bool(include_pdfs),
        "sha256": sha256.hexdigest(),
        "created_at": datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
    }


# Memvalidasi nama berkas snapshot backup agar aman dari path traversal
def resolve_backup_path(filename: str) -> str:
    safe_name = os.path.basename(filename or "")
    if not safe_name or safe_name != filename or not safe_name.startswith("monitoring_backup_") or not safe_name.endswith(".json.gz"):
        raise HTTPException(status_code=400, detail="Nama berkas backup tidak valid.")
    backup_dir = os.path.realpath(get_backup_dir())
    target = os.path.realpath(os.path.join(backup_dir, safe_name))
    if not target.startswith(backup_dir + os.sep) or not os.path.isfile(target):
        raise HTTPException(status_code=404, detail="Berkas backup tidak ditemukan.")
    return target


# Menghapus satu berkas snapshot backup Monitoring setelah validasi path aman
def delete_monitoring_backup(filename: str) -> Dict[str, Any]:
    target = resolve_backup_path(filename)
    os.remove(target)
    return {"filename": os.path.basename(target), "deleted": True}
