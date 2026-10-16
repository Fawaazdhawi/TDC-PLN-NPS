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
SQLITE_FALLBACK_URL = "sqlite:///./storage/db_monitoring_tdc_pln.sqlite"

Base = declarative_base()


def _normalize_db_url(raw: str) -> str:
    raw = raw.strip()
    if raw.startswith("postgres://"):
        return raw.replace("postgres://", "postgresql+psycopg2://", 1)
    if raw.startswith("postgresql://"):
        return raw.replace("postgresql://", "postgresql+psycopg2://", 1)
    return raw


def _guard_test_database(url: str) -> None:
    """
    Pagar pengaman test: saat PLN_TESTING=1, test DILARANG memakai DATABASE_URL produksi
    yang tertulis di file .env (mencegah test menulis ke Neon produksi).
    """
    if os.getenv("PLN_TESTING") != "1":
        return
    try:
        from dotenv import dotenv_values
        env_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env")
        prod_url = (dotenv_values(env_path).get("DATABASE_URL") or "").strip()
    except Exception:
        prod_url = ""
    if prod_url and _normalize_db_url(prod_url) == url:
        raise RuntimeError(
            "DITOLAK: Test mencoba memakai DATABASE_URL produksi dari .env. "
            "Set TEST_DATABASE_URL ke database test terpisah (mis. branch Neon) atau kosongkan agar memakai SQLite sementara."
        )


def _build_active_engine():
    """
    1. Jika DATABASE_URL di-set (Neon PostgreSQL di Vercel), SELALU gunakan database tersebut.
       TIDAK ADA lagi fallback diam-diam ke SQLite/MySQL saat Neon lambat bangun (cold start),
       karena fallback diam-diam itulah penyebab data "kembali ke default". Jika Neon sedang
       tidak bisa dihubungi, request akan gagal dengan jelas dan sukses lagi begitu Neon aktif.
    2. Tanpa DATABASE_URL (pengembangan lokal): coba MySQL 8.0 lokal, lalu SQLite lokal.
    """
    raw_db_url = os.getenv("DATABASE_URL", "").strip()
    if raw_db_url:
        url = _normalize_db_url(raw_db_url)
        _guard_test_database(url)
        if url.startswith("sqlite"):
            return create_engine(url, connect_args={"check_same_thread": False}), "LOCAL_PERSISTENT_DB"
        cloud_eng = create_engine(
            url,
            pool_pre_ping=True,
            pool_recycle=300,
            connect_args={"connect_timeout": 10}
        )
        return cloud_eng, "CLOUD_POSTGRESQL"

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
        os.makedirs("storage", exist_ok=True)
        sqlite_eng = create_engine(
            SQLITE_FALLBACK_URL,
            connect_args={"check_same_thread": False}
        )
        return sqlite_eng, "LOCAL_PERSISTENT_DB"


engine, ACTIVE_DB_MODE = _build_active_engine()
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


_SCHEMA_READY = False


def _apply_lightweight_migrations() -> None:
    """Migrasi kecil idempoten yang dibutuhkan kode saat ini (dijalankan sekali per proses)."""
    # Tabel penyimpanan scan PDF (sebelumnya dibuat manual di Neon dan tidak tercatat di kode).
    # CREATE TABLE IF NOT EXISTS tidak mengubah tabel yang sudah ada di produksi.
    try:
        with engine.begin() as conn:
            for tbl, key in (("dokumen_sertifikasi", "id_sertifikasi"), ("dokumen_pelatihan", "id_pelatihan"), ("dokumen_riwayat", "id_riwayat")):
                conn.execute(text(f"""
                    CREATE TABLE IF NOT EXISTS {tbl} (
                        {key} INTEGER PRIMARY KEY,
                        file_name VARCHAR(255),
                        mime_type VARCHAR(100),
                        file_base64 TEXT,
                        file_size INTEGER,
                        uploaded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                """))
    except Exception as exc:  # pragma: no cover
        print(f"[DB] Pembuatan tabel dokumen dilewati: {exc}")

    if engine.dialect.name != "postgresql":
        return
    try:
        # Tipe pengingat H-7 sudah dipakai email engine tetapi belum ada di enum Postgres.
        with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
            exists = conn.execute(text("SELECT 1 FROM pg_type WHERE typname = 'tipe_pengingat_enum'")).first()
            if exists:
                conn.execute(text("ALTER TYPE tipe_pengingat_enum ADD VALUE IF NOT EXISTS 'H-7'"))
    except Exception as exc:  # pragma: no cover - dicatat, tidak menghentikan aplikasi
        print(f"[DB] Migrasi ringan dilewati: {exc}")


def ensure_tables_and_seed(force: bool = False):
    """
    Memastikan ke-8 tabel relasional beserta data awal (Kode Jabatan, Pegawai, 4 Role Users,
    & Master Kode Sertifikasi 3/5 Tahun) selalu tersedia di database aktif.
    """
    global _SCHEMA_READY
    if _SCHEMA_READY and not force:
        return
    import models  # noqa: F401
    from models import KodeJabatan, Pegawai, User, MasterJenisSertifikasi, Sertifikasi

    Base.metadata.create_all(bind=engine)
    _apply_lightweight_migrations()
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
        _SCHEMA_READY = True
    except Exception as exc:
        db.rollback()
        print(f"[DB] ensure_tables_and_seed gagal: {exc}")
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
            "message": "Gagal terkoneksi ke database." + ("" if os.getenv("VERCEL_ENV") == "production" else f" ({type(e).__name__})")
        }
