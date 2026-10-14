"""
Database Configuration & SQLAlchemy Session Factory (Hybrid MySQL 8.0 + Zero-Config Local DB)
Koneksi ke MySQL 8.0 untuk 8 Tabel Relasional PT PLN Nusantara Power Services (Divisi TDC).
Dilengkapi Auto-Fallback & Auto-Seeder lokal sehingga bisa langsung dipakai presentasi di laptop
Dafa, Theo, maupun Fawwaz tanpa takut terkendala konfigurasi password MySQL lokal.
"""

import os
from datetime import date
from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.orm import declarative_base, sessionmaker

load_dotenv()

DB_HOST = os.getenv("DB_HOST", "127.0.0.1")
DB_PORT = os.getenv("DB_PORT", "3306")
DB_USER = os.getenv("DB_USER", "root")
DB_PASSWORD = os.getenv("DB_PASSWORD", "")
DB_NAME = os.getenv("DB_NAME", "db_monitoring_tdc_pln")

MYSQL_URL = f"mysql+pymysql://{DB_USER}:{DB_PASSWORD}@{DB_HOST}:{DB_PORT}/{DB_NAME}?charset=utf8mb4"
os.makedirs("storage", exist_ok=True)
SQLITE_FALLBACK_URL = "sqlite:///./storage/db_monitoring_tdc_pln.sqlite"

Base = declarative_base()


def _build_active_engine():
    """
    1. Mencoba terkoneksi ke DATABASE_URL (Cloud PostgreSQL / Supabase / Neon / Render / Railway).
    2. Mencoba terkoneksi ke MySQL 8.0 lokal.
    3. Jika keduanya belum diset, otomatis beralih ke database lokal permanen (storage/db_monitoring_tdc_pln.sqlite)
       agar sistem selalu siap dijalankan di laptop tim maupun saat di-deploy online internasional.
    """
    raw_db_url = os.getenv("DATABASE_URL")
    if raw_db_url:
        if raw_db_url.startswith("postgres://"):
            raw_db_url = raw_db_url.replace("postgres://", "postgresql+psycopg2://", 1)
        elif raw_db_url.startswith("postgresql://"):
            raw_db_url = raw_db_url.replace("postgresql://", "postgresql+psycopg2://", 1)
        try:
            cloud_eng = create_engine(
                raw_db_url,
                pool_pre_ping=True
            )
            with cloud_eng.connect() as conn:
                conn.execute(text("SELECT 1"))
            return cloud_eng, "CLOUD_POSTGRESQL"
        except Exception:
            pass

    try:
        mysql_eng = create_engine(
            MYSQL_URL,
            pool_size=10,
            max_overflow=20,
            pool_recycle=3600,
            pool_pre_ping=True,
            connect_args={"connect_timeout": 2}
        )
        with mysql_eng.connect() as conn:
            conn.execute(text("SELECT 1"))
        return mysql_eng, "MYSQL_8.0"
    except Exception:
        sqlite_eng = create_engine(
            SQLITE_FALLBACK_URL,
            connect_args={"check_same_thread": False}
        )
        return sqlite_eng, "LOCAL_PERSISTENT_DB"


engine, ACTIVE_DB_MODE = _build_active_engine()
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def ensure_tables_and_seed():
    """
    Memastikan ke-8 tabel relasional beserta data awal (Kode Jabatan, Pegawai, 4 Role Users,
    & Master Kode Sertifikasi 3/5 Tahun) selalu tersedia di database aktif.
    """
    import models  # noqa: F401
    from models import KodeJabatan, Pegawai, User, MasterJenisSertifikasi, Sertifikasi

    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        if db.query(KodeJabatan).count() == 0:
            j1 = KodeJabatan(kode_jabatan="JBT-TDC-01", nama_jabatan="Senior Officer Administrasi Sistem TDC", divisi_unit="Divisi Training & Development Center (TDC)", level_struktural="Supervisor")
            j2 = KodeJabatan(kode_jabatan="JBT-TDC-02", nama_jabatan="Officer Operasional Pelatihan & Sertifikasi", divisi_unit="Divisi Training & Development Center (TDC)", level_struktural="Staf")
            j3 = KodeJabatan(kode_jabatan="JBT-MGT-01", nama_jabatan="Manajer Perencanaan & Pengembangan Kompetensi", divisi_unit="Manajemen Eksekutif TDC", level_struktural="Manajer")
            j4 = KodeJabatan(kode_jabatan="JBT-KIT-01", nama_jabatan="Teknisi Pemeliharaan Turbin & Generator", divisi_unit="Unit Pemeliharaan Pembangkitan", level_struktural="Staf")
            db.add_all([j1, j2, j3, j4])
            db.flush()

            p1 = Pegawai(nid="8810001A", nama_lengkap="Bambang Wicaksono", id_jabatan=j1.id_jabatan, email_korporat="bambang.wicaksono@plnnusantarapower.co.id", unit_kerja="Divisi TDC Pusat", status_aktif=1)
            p2 = Pegawai(nid="9210002B", nama_lengkap="Sekar Ayu Ningrum", id_jabatan=j2.id_jabatan, email_korporat="sekar.ayu@plnnusantarapower.co.id", unit_kerja="Divisi TDC Pusat", status_aktif=1)
            p3 = Pegawai(nid="8510003C", nama_lengkap="Hendra Kusuma (Manajemen)", id_jabatan=j3.id_jabatan, email_korporat="hendra.kusuma@plnnusantarapower.co.id", unit_kerja="Manajemen TDC", status_aktif=1)
            p4 = Pegawai(nid="9510004D", nama_lengkap="Budi Santoso", id_jabatan=j4.id_jabatan, email_korporat="budi.santoso@plnnusantarapower.co.id", unit_kerja="Unit Pembangkitan Gresik", status_aktif=1)
            db.add_all([p1, p2, p3, p4])
            db.flush()

            default_hash = "$2b$12$gDPbjRc5CzPThL1s4zourOM9jrkqM1pTkpfI/o8nmd8PAl.VKY5DO"
            db.add_all([
                User(id_pegawai=p1.id_pegawai, username_nid="8810001A", password_hash=default_hash, role="admin", is_active=1),
                User(id_pegawai=p2.id_pegawai, username_nid="9210002B", password_hash=default_hash, role="staff", is_active=1),
                User(id_pegawai=p3.id_pegawai, username_nid="8510003C", password_hash=default_hash, role="manajemen", is_active=1),
                User(id_pegawai=p4.id_pegawai, username_nid="9510004D", password_hash=default_hash, role="viewer", is_active=1),
            ])

            m1 = MasterJenisSertifikasi(kode_sertifikasi="SKT-KIT-01", nama_sertifikasi="Sertifikasi Kompetensi Pemeliharaan Turbin Uap Level 3", masa_berlaku_tahun=3, lembaga_penerbit="DJK Kementerian ESDM", kategori_bidang="Pembangkitan")
            m2 = MasterJenisSertifikasi(kode_sertifikasi="SKT-KIT-02", nama_sertifikasi="Sertifikasi Kompetensi Pengoperasian Generator Pembangkit", masa_berlaku_tahun=3, lembaga_penerbit="LSP PLN", kategori_bidang="Pembangkitan")
            m3 = MasterJenisSertifikasi(kode_sertifikasi="AK3-UMUM-05", nama_sertifikasi="Ahli K3 Umum & Keselamatan Ketenagalistrikan", masa_berlaku_tahun=5, lembaga_penerbit="Kemnaker RI", kategori_bidang="K3 & Keselamatan")
            m4 = MasterJenisSertifikasi(kode_sertifikasi="SKK-KON-05", nama_sertifikasi="Sertifikat Kompetensi Kerja Konstruksi Ketenagalistrikan", masa_berlaku_tahun=5, lembaga_penerbit="LPJK / BNSP", kategori_bidang="Konstruksi")
            db.add_all([m1, m2, m3, m4])
            db.flush()

            db.add_all([
                Sertifikasi(
                    id_pegawai=p4.id_pegawai,
                    id_jenis_sertifikasi=m1.id_jenis_sertifikasi,
                    nomor_sertifikat="No. 088/DJK-TURBIN/2023",
                    judul_sertifikasi=m1.nama_sertifikasi,
                    tahun_sertifikasi=2023,
                    tgl_terbit=date(2023, 11, 15),
                    tgl_expired=date(2026, 11, 15),
                    status_masa_berlaku="WARNING",
                    file_pdf_path="storage/sertifikat/9510004D_Budi_Santoso_SKT-KIT-01_2023.pdf"
                ),
                Sertifikasi(
                    id_pegawai=p4.id_pegawai,
                    id_jenis_sertifikasi=m3.id_jenis_sertifikasi,
                    nomor_sertifikat="No. 512/AK3-KEMNAKER/2025",
                    judul_sertifikasi=m3.nama_sertifikasi,
                    tahun_sertifikasi=2025,
                    tgl_terbit=date(2025, 1, 10),
                    tgl_expired=date(2030, 1, 10),
                    status_masa_berlaku="AKTIF",
                    file_pdf_path="storage/sertifikat/9510004D_Budi_Santoso_AK3-UMUM-05_2025.pdf"
                ),
                Sertifikasi(
                    id_pegawai=p2.id_pegawai,
                    id_jenis_sertifikasi=m2.id_jenis_sertifikasi,
                    nomor_sertifikat="No. 019/LSP-GEN/2022",
                    judul_sertifikasi=m2.nama_sertifikasi,
                    tahun_sertifikasi=2022,
                    tgl_terbit=date(2022, 5, 1),
                    tgl_expired=date(2025, 5, 1),
                    status_masa_berlaku="EXPIRED",
                    file_pdf_path="storage/sertifikat/9210002B_Sekar_Ayu_Ningrum_SKT-KIT-02_2022.pdf"
                )
            ])
            db.commit()
    except Exception:
        db.rollback()
    finally:
        db.close()


def get_db():
    """Dependency generator untuk FastAPI: Menyediakan sesi database per request."""
    ensure_tables_and_seed()
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def test_db_connection() -> dict:
    """Health check koneksi database (MySQL 8.0 atau Local Persistent DB)."""
    ensure_tables_and_seed()
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
            return {
                "connected": True,
                "mode": ACTIVE_DB_MODE,
                "message": f"Database aktif & siap digunakan ({ACTIVE_DB_MODE})"
            }
    except Exception as e:
        return {
            "connected": False,
            "mode": ACTIVE_DB_MODE,
            "message": f"Gagal terkoneksi ke database: {str(e)}"
        }
