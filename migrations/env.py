# ============================================================================
# KATEGORI        : DATABASE MIGRATION - KONFIGURASI ALEMBIC
# FUNGSI          : Runner online migrasi Alembic dengan paritas SQLite
#                   (schema_translate_map + render_as_batch) & PostgreSQL.
# CARI            : [CARI: alembic env, schema_translate_map, render_as_batch, run_migrations_online]
# TITIK UBAH UTAMA: _set_sqlite_fk, _run_on_connection, run_migrations_online
# ============================================================================

"""
Lingkungan Alembic — Sistem Monitoring Sertifikasi PLN NPS TDC.

Dipakai dua cara:
1. Otomatis oleh aplikasi (config.database.run_migrations) saat proses pertama kali menyentuh DB.
2. Manual dari terminal:  alembic upgrade head   (memakai DATABASE_URL dari environment/.env)
"""
from alembic import context
from sqlalchemy import text

import models  # noqa: F401 — registrasi metadata semua tabel
from config.database import Base, engine

target_metadata = Base.metadata


def _set_sqlite_fk(conn, enabled: bool) -> None:
    """Set PRAGMA foreign_keys di luar transaksi SQLite pada koneksi DBAPI mentah."""
    raw = conn.connection.dbapi_connection
    cur = raw.cursor()
    try:
        cur.execute(f"PRAGMA foreign_keys={'ON' if enabled else 'OFF'}")
    finally:
        cur.close()


# Konfigurasi konteks migrasi lintas dialek (batch mode di SQLite, multi-schema di PostgreSQL)
def _run_on_connection(conn) -> None:
    is_sqlite = conn.dialect.name == "sqlite"
    if is_sqlite:
        conn = conn.execution_options(schema_translate_map={"reservasi": None})
        if conn.in_transaction():
            conn.commit()
        _set_sqlite_fk(conn, False)
    failed = False
    try:
        context.configure(
            connection=conn,
            target_metadata=target_metadata,
            render_as_batch=is_sqlite,
            include_schemas=not is_sqlite,
        )
        with context.begin_transaction():
            context.run_migrations()
    except Exception:
        failed = True
        if conn.in_transaction():
            conn.rollback()
        raise
    finally:
        if is_sqlite:
            if not failed and conn.in_transaction():
                conn.commit()
            _set_sqlite_fk(conn, True)


def run_migrations_online() -> None:
    connection = context.config.attributes.get("connection")
    if connection is not None:
        _run_on_connection(connection)
        return
    with engine.connect() as conn:
        _run_on_connection(conn)
        if conn.in_transaction():
            conn.commit()


if context.is_offline_mode():
    raise SystemExit("Mode offline Alembic tidak didukung; jalankan 'alembic upgrade head' dengan DATABASE_URL.")
run_migrations_online()
