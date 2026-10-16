"""
Lingkungan Alembic — Sistem Monitoring Sertifikasi PLN NPS TDC.

Dipakai dua cara:
1. Otomatis oleh aplikasi (config.database.run_migrations) saat proses pertama kali menyentuh DB.
2. Manual dari terminal:  alembic upgrade head   (memakai DATABASE_URL dari environment/.env)
"""
from alembic import context

import models  # noqa: F401 — registrasi metadata semua tabel
from config.database import Base, engine

target_metadata = Base.metadata


def run_migrations_online() -> None:
    connection = context.config.attributes.get("connection")
    if connection is not None:
        context.configure(connection=connection, target_metadata=target_metadata,
                          render_as_batch=connection.dialect.name == "sqlite")
        with context.begin_transaction():
            context.run_migrations()
        return
    with engine.connect() as conn:
        context.configure(connection=conn, target_metadata=target_metadata,
                          render_as_batch=conn.dialect.name == "sqlite")
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    raise SystemExit("Mode offline Alembic tidak didukung; jalankan 'alembic upgrade head' dengan DATABASE_URL.")
run_migrations_online()
