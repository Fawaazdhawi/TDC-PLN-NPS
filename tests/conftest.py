# ============================================================================
# KATEGORI        : TESTING - SESSION RESET POSTGRESQL 16 & SEQUENCE SYNC
# FUNGSI          : Mereset skema DB test PostgreSQL 16 lokal sebelum sesi pytest
#                   dan menyinkronkan sequence reservasi.room agar Step 13 CI bersih.
# CARI            : [CARI: conftest pytest, reset schema PG16, sync sequence room_id]
# TITIK UBAH UTAMA: pytest_configure, _sync_pg_room_sequence
# ============================================================================

import os
import urllib.parse
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text

ROOT = Path(__file__).resolve().parent.parent


def _is_safe_local_pg_test_url(url: str) -> bool:
    if not url or not url.lower().startswith("postgresql"):
        return False
    parsed = urllib.parse.urlparse(url)
    if parsed.hostname not in ("localhost", "127.0.0.1", "::1"):
        return False
    dbname = (parsed.path or "").lstrip("/").lower()
    if not dbname or dbname in ("tdc_db", "tdc_dev_db"):
        return False
    return "test" in dbname


def _normalize_pg_url(url: str) -> str:
    raw = url.strip()
    if raw.startswith("postgres://"):
        return raw.replace("postgres://", "postgresql+psycopg2://", 1)
    if raw.startswith("postgresql://"):
        return raw.replace("postgresql://", "postgresql+psycopg2://", 1)
    return raw


def pytest_configure(config):
    """Reset skema PostgreSQL test lokal sebelum sesi pytest (aman di SQLite = no-op)."""
    url = os.getenv("TEST_DATABASE_URL", "").strip()
    if not _is_safe_local_pg_test_url(url):
        return

    sa_url = _normalize_pg_url(url)
    eng = create_engine(sa_url, isolation_level="AUTOCOMMIT")
    try:
        with eng.connect() as conn:
            conn.execute(text("DROP SCHEMA IF EXISTS reservasi CASCADE"))
            conn.execute(text("DROP SCHEMA IF EXISTS public CASCADE"))
            conn.execute(text("CREATE SCHEMA public"))
    finally:
        eng.dispose()

    from alembic import command
    from alembic.config import Config

    env_keys = ("DATABASE_URL", "APP_ENV", "JWT_SECRET_KEY", "APP_ENCRYPTION_KEY", "CRON_SECRET")
    prev_env = {k: os.environ.get(k) for k in env_keys}
    try:
        os.environ["DATABASE_URL"] = sa_url
        os.environ["APP_ENV"] = "test"
        os.environ.setdefault("JWT_SECRET_KEY", "ci-test-only-jwt-secret-key-0123456789abcdef")
        os.environ.setdefault("APP_ENCRYPTION_KEY", "ci-test-only-encryption-key-0123456789abcdef")
        os.environ.setdefault("CRON_SECRET", "ci-test-only-cron-secret")

        cfg = Config(str(ROOT / "alembic.ini"))
        cfg.set_main_option("script_location", str(ROOT / "migrations"))
        cfg.set_main_option("sqlalchemy.url", sa_url)
        command.upgrade(cfg, "head")
    finally:
        for k, v in prev_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


@pytest.fixture(scope="session", autouse=True)
def _sync_pg_room_sequence():
    """Sinkronkan sequence reservasi.room_room_id_seq setelah seed_demo_data() pada PG16."""
    url = os.getenv("TEST_DATABASE_URL", "").strip()
    if _is_safe_local_pg_test_url(url):
        from config.database import SessionLocal, engine

        if engine.dialect.name == "postgresql":
            db = SessionLocal()
            try:
                db.execute(
                    text(
                        "SELECT setval("
                        "pg_get_serial_sequence('reservasi.room', 'room_id'), "
                        "COALESCE((SELECT MAX(room_id) FROM reservasi.room), 1), "
                        "true)"
                    )
                )
                db.commit()
            finally:
                db.close()
    yield
