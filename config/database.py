"""
Database Configuration & SQLAlchemy Session Factory
Koneksi ke MySQL 8.0 untuk 8 Tabel Relasional PT PLN Nusantara Power Services (Divisi TDC)

Author: Theo Kawalisa Pinem (Database Engineer)
"""

import os
from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.orm import declarative_base, sessionmaker

load_dotenv()

DB_HOST = os.getenv("DB_HOST", "127.0.0.1")
DB_PORT = os.getenv("DB_PORT", "3306")
DB_USER = os.getenv("DB_USER", "root")
DB_PASSWORD = os.getenv("DB_PASSWORD", "")
DB_NAME = os.getenv("DB_NAME", "db_monitoring_tdc_pln")

# URL Koneksi PyMySQL ke MySQL 8.0
DATABASE_URL = f"mysql+pymysql://{DB_USER}:{DB_PASSWORD}@{DB_HOST}:{DB_PORT}/{DB_NAME}?charset=utf8mb4"

engine = create_engine(
    DATABASE_URL,
    pool_size=10,
    max_overflow=20,
    pool_recycle=3600,
    pool_pre_ping=True
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def get_db():
    """
    Dependency generator untuk FastAPI: Menyediakan sesi database per request
    """
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def test_db_connection() -> dict:
    """
    Health check koneksi database MySQL 8.0
    """
    try:
        with engine.connect() as conn:
            result = conn.execute(text("SELECT 1 AS ok, VERSION() AS version"))
            row = result.fetchone()
            return {
                "connected": True,
                "message": f"Terkoneksi ke MySQL Server versi {row.version}",
                "version": row.version
            }
    except Exception as e:
        return {
            "connected": False,
            "message": f"Gagal terkoneksi ke MySQL ({DB_HOST}:{DB_PORT}/{DB_NAME}): {str(e)}"
        }
