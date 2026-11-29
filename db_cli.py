# ============================================================================
# KATEGORI        : CLI - DATABASE EXPLORER (READ-ONLY)
# FUNGSI          : Alat terminal read-only berbasis whitelist tabel dan kolom
#                   teredaksi untuk inspeksi data di dev/test maupun produksi.
# CARI            : [CARI: db cli, inspeksi database, query read-only, whitelist tabel, redaksi kolom]
# TITIK UBAH UTAMA: ALLOWED_TABLES, HIDDEN_COLUMNS, _validate_readonly_sql, show_tables, show_table_data, run_sql
# ============================================================================

"""
CLI Database Explorer (Read-Only & Whitelist-Hardened): Alat Terminal Pemeriksaan Database
Sistem Informasi Monitoring Pelatihan & Sertifikasi Pegawai — PT PLN Nusantara Power Services (Divisi TDC)

Penggunaan:
  python db_cli.py tables               -> Melihat daftar tabel yang diizinkan & jumlah barisnya
  python db_cli.py show <nama_tabel>    -> Melihat isi baris tabel (terbatas whitelist & kolom aman)
  python db_cli.py sql "<kueri SELECT>" -> Kueri SELECT read-only (hanya dev/test, ditolak di staging/production)

Author: Theo Kawalisa Pinem (Database Engineer)
"""

import re
import sys
from sqlalchemy import text

from config.database import (
    ACTIVE_DB_MODE,
    engine,
    ensure_tables_and_seed,
    reset_transaction_read_only,
    set_transaction_read_only,
)
from config.settings import is_strict_env, settings

ALLOWED_TABLES = (
    "kode_jabatan",
    "pegawai",
    "users",
    "master_jenis_sertifikasi",
    "sertifikasi",
    "riwayat_sertifikasi",
    "pelatihan",
    "log_notifikasi_email",
    "dokumen",
    "audit_log",
    "kpi_snapshot",
)
_ALLOWED_TABLES_SET = frozenset(ALLOWED_TABLES)
HIDDEN_COLUMNS = frozenset({"password_hash", "file_base64", "isi", "isi_bytes"})

_FORBIDDEN_SQL_TOKENS_RE = re.compile(
    r"(--|/\*|\*/|\b(?:insert|update|delete|drop|alter|truncate|create|replace|grant|revoke|"
    r"password_hash|file_base64|isi|isi_bytes|settings|sys_security_state|sys_rate_limit|sys_cache|"
    r"sqlite_master|sqlite_schema|sqlite_temp_master|information_schema|pg_catalog|pg_shadow|pg_authid|"
    r"pg_roles|pg_stat_activity|pragma|attach|detach|load_extension|copy|call|exec)\b)",
    re.IGNORECASE,
)
_TABLE_REF_RE = re.compile(
    r"\b(?:FROM|JOIN)\s+([`\"'\[]?[A-Za-z_][A-Za-z0-9_.\"`'\]]*)",
    re.IGNORECASE,
)


# Menyaring kolom sensitif (hash password / binary dokumen) sebelum hasil query dicetak ke terminal
def _redact_rows(columns, raw_rows):
    visible_cols = [c for c in columns if str(c).lower() not in HIDDEN_COLUMNS]
    rows = []
    for row in raw_rows:
        row_dict = dict(zip(columns, row))
        rows.append({c: row_dict.get(c) for c in visible_cols})
    return visible_cols, rows


def print_table(columns, rows):
    if not rows:
        print("    (Tabel kosong / tidak ada data)")
        return

    col_widths = {c: len(c) for c in columns}
    for r in rows:
        for c in columns:
            val_str = str(r.get(c, "")) if r.get(c) is not None else "NULL"
            col_widths[c] = max(col_widths[c], min(len(val_str), 35))

    header = " | ".join(f"{c:<{col_widths[c]}}" for c in columns)
    separator = "-+-".join("-" * col_widths[c] for c in columns)
    print("    " + header)
    print("    " + separator)

    for r in rows:
        line = []
        for c in columns:
            val = r.get(c)
            val_str = str(val) if val is not None else "NULL"
            if len(val_str) > 35:
                val_str = val_str[:32] + "..."
            line.append(f"{val_str:<{col_widths[c]}}")
        print("    " + " | ".join(line))


# Menampilkan daftar tabel whitelist beserta jumlah baris dalam mode transaksi READ ONLY
def show_tables():
    if not is_strict_env():
        ensure_tables_and_seed()
    print(f"\nMODE DATABASE AKTIF: {ACTIVE_DB_MODE}\n")
    print(f"    {'-' * 45}")
    print(f"    {'No. Nama Tabel':<30} | {'Jumlah Baris'}")
    print(f"    {'-' * 45}")

    with engine.connect() as conn:
        set_transaction_read_only(conn)
        try:
            for idx, t in enumerate(ALLOWED_TABLES, 1):
                try:
                    res = conn.execute(text(f"SELECT COUNT(*) FROM {t}")).scalar() or 0
                    print(f"    {idx:>2}. {t:<26} | {res:>6} baris")
                except Exception:
                    print(f"    {idx:>2}. {t:<26} |      0 baris")
        finally:
            if conn.in_transaction():
                conn.rollback()
            reset_transaction_read_only(conn)
    print(f"    {'-' * 45}\n")


def show_table_data(table_name: str):
    clean_name = (table_name or "").strip().lower()
    if clean_name not in _ALLOWED_TABLES_SET:
        print(
            f"DITOLAK: Tabel '{table_name}' tidak termasuk whitelist aman ({', '.join(ALLOWED_TABLES)}).",
            file=sys.stderr,
        )
        sys.exit(1)

    if not is_strict_env():
        ensure_tables_and_seed()
    print(f"\nISI TABEL (READ-ONLY): '{clean_name}' ({ACTIVE_DB_MODE})\n")
    with engine.connect() as conn:
        set_transaction_read_only(conn)
        try:
            result = conn.execute(text(f"SELECT * FROM {clean_name} LIMIT 50"))
            columns, rows = _redact_rows(list(result.keys()), result.fetchall())
            print_table(columns, rows)
            print(f"\n    Total: {len(rows)} baris ditampilkan.\n")
        except Exception as e:
            print(f"Error: {str(e)}\n", file=sys.stderr)
            sys.exit(1)
        finally:
            if conn.in_transaction():
                conn.rollback()
            reset_transaction_read_only(conn)


# Validasi ketat query SELECT/WITH ad-hoc: tolak mutasi, komentar SQL, dan tabel di luar whitelist
def _validate_readonly_sql(query_str: str) -> None:
    q = (query_str or "").strip()
    upper = q.upper()
    if not (upper.startswith("SELECT") or upper.startswith("WITH")):
        raise ValueError("Hanya kueri SELECT (Read-Only) yang diizinkan pada db_cli.py.")
    if ";" in q:
        raise ValueError("Hanya satu pernyataan SQL yang diizinkan (tanpa ';').")
    if _FORBIDDEN_SQL_TOKENS_RE.search(q):
        raise ValueError("Kueri ditolak: kata kunci mutasi, komentar SQL, atau tabel/kolom sensitif tidak diizinkan.")
    refs = _TABLE_REF_RE.findall(q)
    if not refs:
        raise ValueError("Kueri wajib merujuk minimal satu tabel pada whitelist ALLOWED_TABLES.")
    for raw_ref in refs:
        cleaned = raw_ref.strip("`\"'[]").lower()
        if "." in cleaned:
            schema_name, tbl_name = cleaned.split(".", 1)
            schema_name = schema_name.strip("`\"'[]")
            tbl_name = tbl_name.strip("`\"'[]")
            if schema_name != "public" or tbl_name not in _ALLOWED_TABLES_SET:
                raise ValueError(f"Tabel '{raw_ref}' tidak ada dalam whitelist ALLOWED_TABLES.")
        elif cleaned not in _ALLOWED_TABLES_SET:
            raise ValueError(f"Tabel '{raw_ref}' tidak ada dalam whitelist ALLOWED_TABLES.")


def run_sql(query_str: str):
    if is_strict_env():
        print(
            f"DITOLAK: Eksekusi SQL ad-hoc melalui db_cli.py diblokir saat APP_ENV={settings.app_env}.",
            file=sys.stderr,
        )
        sys.exit(1)

    try:
        _validate_readonly_sql(query_str)
    except ValueError as err:
        print(f"DITOLAK: {err}", file=sys.stderr)
        sys.exit(1)

    ensure_tables_and_seed()
    print(f"\nMENJALANKAN SQL READ-ONLY: {query_str} ({ACTIVE_DB_MODE})\n")
    with engine.connect() as conn:
        set_transaction_read_only(conn)
        try:
            result = conn.execute(text(query_str))
            columns, rows = _redact_rows(list(result.keys()), result.fetchall()[:200])
            print_table(columns, rows)
            print(f"\n    Total: {len(rows)} baris diperoleh.\n")
        except Exception as e:
            print(f"Error SQL: {str(e)}\n", file=sys.stderr)
            sys.exit(1)
        finally:
            if conn.in_transaction():
                conn.rollback()
            reset_transaction_read_only(conn)


def main():
    args = sys.argv[1:]
    if not args or args[0] in ("tables", "list"):
        show_tables()
    elif args[0] == "show" and len(args) > 1:
        show_table_data(args[1])
    elif args[0] == "sql" and len(args) > 1:
        run_sql(args[1])
    else:
        print("\nPerintah tidak dikenal. Pilihan perintah:")
        print("  python db_cli.py tables")
        print("  python db_cli.py show pegawai")
        print("  python db_cli.py show sertifikasi")
        print("  python db_cli.py sql \"SELECT id_pegawai, nid, nama_lengkap FROM pegawai LIMIT 20\"\n")
        sys.exit(1)


if __name__ == "__main__":
    main()
