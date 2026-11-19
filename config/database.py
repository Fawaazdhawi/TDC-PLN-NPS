"""
Konfigurasi Database & Session Factory SQLAlchemy (satu-satunya jalur akses data)
Sistem Monitoring Pelatihan & Sertifikasi Pegawai — PT PLN Nusantara Power Services (Divisi TDC)

FASE 3 (hardening):
- Hanya ada SATU jalur akses data: SQLAlchemy. Jalur PyMySQL & list cadangan di memori dihapus.
- Produksi (Vercel) WAJIB memakai DATABASE_URL (Neon PostgreSQL). Tidak ada fallback diam-diam.
- SQLite hanya untuk pengembangan lokal/test, dan hanya bila diizinkan secara eksplisit
  (otomatis diizinkan di luar produksi; bisa dimatikan dengan ALLOW_SQLITE_DEV=0).
- Skema dikelola migrasi Alembic (folder migrations/), dijalankan otomatis SEKALI per proses
  dengan advisory lock PostgreSQL sehingga dua instance serverless tidak bermigrasi bersamaan.
- Data contoh (seed) hanya dibuat di lingkungan test/pengembangan, TIDAK PERNAH di produksi.
"""

import os
import socket
import threading
import urllib.parse
from datetime import date, timedelta
from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.orm import declarative_base, sessionmaker

load_dotenv()

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SQLITE_DEV_URL = "sqlite:///" + os.path.join(ROOT_DIR, "storage", "dev_monitoring_tdc.sqlite")

Base = declarative_base()


def _is_production_env() -> bool:
    return os.getenv("VERCEL_ENV", "").lower() == "production" or os.getenv("APP_ENV", "").lower() == "production"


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
        prod_url = (dotenv_values(os.path.join(ROOT_DIR, ".env")).get("DATABASE_URL") or "").strip()
    except Exception:
        prod_url = ""
    if prod_url and _normalize_db_url(prod_url) == url:
        raise RuntimeError(
            "DITOLAK: Test mencoba memakai DATABASE_URL produksi dari .env. "
            "Set TEST_DATABASE_URL ke database test terpisah (mis. branch Neon) atau kosongkan agar memakai SQLite sementara."
        )


def _build_engine():
    raw_db_url = os.getenv("DATABASE_URL", "").strip()
    if raw_db_url:
        url = _normalize_db_url(raw_db_url)
        _guard_test_database(url)
        if url.startswith("sqlite"):
            return create_engine(url, connect_args={"check_same_thread": False}), "LOCAL_SQLITE"
        connect_args = {
            "connect_timeout": int(os.getenv("DB_CONNECT_TIMEOUT", "15")),
            "application_name": "pln-tdc-monitoring",
            "keepalives": 1,
            "keepalives_idle": 30,
        }
        # Hindari hang IPv6 pada jaringan Linux/WSL lokal sambil mempertahankan SNI hostname untuk TLS Neon
        if not os.getenv("VERCEL") and os.getenv("DB_FORCE_IPV4", "1") == "1" and "hostaddr" not in url:
            try:
                parsed = urllib.parse.urlparse(url)
                if parsed.hostname:
                    ipv4_infos = socket.getaddrinfo(
                        parsed.hostname, parsed.port or 5432, socket.AF_INET, socket.SOCK_STREAM
                    )
                    if ipv4_infos:
                        connect_args["hostaddr"] = ipv4_infos[0][4][0]
            except Exception:
                pass
        _is_vercel = bool(os.getenv("VERCEL") or os.getenv("AWS_LAMBDA_FUNCTION_NAME"))
        engine_ = create_engine(
            url,
            # Pool disesuaikan runtime: lebih longgar untuk Uvicorn persistent agar query burst antre minimal,
            # tetap hemat koneksi ketika berjalan di serverless Vercel.
            pool_size=int(os.getenv("DB_POOL_SIZE", "3" if _is_vercel else "5")),
            max_overflow=int(os.getenv("DB_MAX_OVERFLOW", "5" if _is_vercel else "8")),
            pool_pre_ping=True,
            pool_recycle=240,
            connect_args=connect_args,
        )
        return engine_, "CLOUD_POSTGRESQL"

    if _is_production_env():
        raise RuntimeError(
            "DATABASE_URL belum di-set di environment produksi. Aplikasi tidak akan memakai database cadangan "
            "agar data tidak 'kembali ke default'. Set DATABASE_URL (Neon) di Vercel."
        )
    if os.getenv("ALLOW_SQLITE_DEV", "1") != "1":
        raise RuntimeError("DATABASE_URL kosong dan ALLOW_SQLITE_DEV=0: tidak ada database yang boleh dipakai.")
    os.makedirs(os.path.join(ROOT_DIR, "storage"), exist_ok=True)
    return create_engine(SQLITE_DEV_URL, connect_args={"check_same_thread": False}), "LOCAL_SQLITE_DEV"


engine, ACTIVE_DB_MODE = _build_engine()
if engine.dialect.name == "sqlite":
    engine = engine.execution_options(schema_translate_map={"reservasi": None})
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine, expire_on_commit=False)

_SCHEMA_READY = False
_SCHEMA_LOCK = threading.Lock()
_MIGRATION_LOCK_KEY = 772026  # kunci advisory PostgreSQL khusus migrasi aplikasi ini


_BASELINE_MASTER_SERTIFIKASI = (
    ("SKT-KIT-01", "Sertifikasi Kompetensi Pemeliharaan Turbin Uap Level 3", 3, "DJK Kementerian ESDM", "Pembangkitan"),
    ("SKT-KIT-02", "Sertifikasi Kompetensi Pengoperasian Generator Pembangkit", 3, "LSP PLN", "Pembangkitan"),
    ("AK3-UMUM-05", "Ahli K3 Umum & Keselamatan Ketenagalistrikan", 5, "Kemnaker RI", "K3 & Keselamatan"),
    ("SKK-KON-05", "Sertifikat Kompetensi Kerja Konstruksi Ketenagalistrikan", 5, "LPJK / BNSP", "Konstruksi"),
    ("SKK-TETAP-00", "Sertifikasi Kompetensi Profesi Tetap (Tanpa Masa Akhir)", 0, "BNSP / LSP PLN", "Kompetensi Permanen"),
)

_BASELINE_KODE_JABATAN = (
    ("JBT-TDC-01", "Senior Officer Administrasi Sistem TDC", "Divisi Training & Development Center (TDC)", "Supervisor"),
    ("JBT-TDC-02", "Officer Operasional Pelatihan & Sertifikasi", "Divisi Training & Development Center (TDC)", "Staf"),
    ("JBT-MGT-01", "Manajer Perencanaan & Pengembangan Kompetensi", "Manajemen Eksekutif TDC", "Manajer"),
    ("JBT-KIT-01", "Teknisi Pemeliharaan Turbin & Generator", "Unit Pemeliharaan Pembangkitan", "Staf"),
)


def _ensure_permanent_cert_constraint(conn) -> None:
    """
    Memastikan:
    1. Constraint chk_masa_berlaku pada master_jenis_sertifikasi mengizinkan nilai 0 (Selamanya / Always Active).
    2. Master Sertifikasi & Master Kode Jabatan standar korporat (termasuk SKK-TETAP-00) selalu terdaftar
       meskipun di lingkungan produksi (Neon Vercel) di mana seed_demo_data tidak dijalankan.
    """
    try:
        if engine.dialect.name == "postgresql":
            conn.execute(text("ALTER TABLE master_jenis_sertifikasi DROP CONSTRAINT IF EXISTS chk_masa_berlaku"))
            conn.execute(text(
                "ALTER TABLE master_jenis_sertifikasi "
                "ADD CONSTRAINT chk_masa_berlaku CHECK (masa_berlaku_tahun IN (0, 1, 2, 3, 4, 5))"
            ))
            conn.commit()
        elif engine.dialect.name == "sqlite":
            ddl = conn.execute(
                text("SELECT sql FROM sqlite_master WHERE type='table' AND name='master_jenis_sertifikasi'")
            ).scalar()
            if ddl and "masa_berlaku_tahun IN (1, 2, 3, 4, 5)" in ddl:
                conn.execute(text("PRAGMA foreign_keys=OFF"))
                conn.execute(text("""
                    CREATE TABLE master_jenis_sertifikasi__new (
                        id_jenis_sertifikasi INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT,
                        kode_sertifikasi VARCHAR(50) NOT NULL UNIQUE,
                        nama_sertifikasi VARCHAR(200) NOT NULL,
                        masa_berlaku_tahun SMALLINT NOT NULL,
                        lembaga_penerbit VARCHAR(150),
                        kategori_bidang VARCHAR(100),
                        created_at DATETIME DEFAULT (CURRENT_TIMESTAMP),
                        updated_at DATETIME DEFAULT (CURRENT_TIMESTAMP),
                        CONSTRAINT chk_masa_berlaku CHECK (masa_berlaku_tahun IN (0, 1, 2, 3, 4, 5))
                    )
                """))
                conn.execute(text("""
                    INSERT INTO master_jenis_sertifikasi__new (
                        id_jenis_sertifikasi, kode_sertifikasi, nama_sertifikasi,
                        masa_berlaku_tahun, lembaga_penerbit, kategori_bidang, created_at, updated_at
                    )
                    SELECT
                        id_jenis_sertifikasi, kode_sertifikasi, nama_sertifikasi,
                        masa_berlaku_tahun, lembaga_penerbit, kategori_bidang, created_at, updated_at
                    FROM master_jenis_sertifikasi
                """))
                conn.execute(text("DROP TABLE master_jenis_sertifikasi"))
                conn.execute(text("ALTER TABLE master_jenis_sertifikasi__new RENAME TO master_jenis_sertifikasi"))
                conn.execute(text(
                    "CREATE UNIQUE INDEX IF NOT EXISTS ix_master_jenis_sertifikasi_kode_sertifikasi "
                    "ON master_jenis_sertifikasi (kode_sertifikasi)"
                ))
                conn.execute(text("PRAGMA foreign_keys=ON"))
                conn.commit()

        # Pastikan kode master sertifikasi & kode jabatan standar selalu tersedia (idempoten di SQLite & PostgreSQL)
        for kode, nama, masa, lembaga, kat in _BASELINE_MASTER_SERTIFIKASI:
            exists = conn.execute(
                text("SELECT 1 FROM master_jenis_sertifikasi WHERE kode_sertifikasi = :k LIMIT 1"),
                {"k": kode},
            ).scalar()
            if not exists:
                conn.execute(
                    text(
                        "INSERT INTO master_jenis_sertifikasi "
                        "(kode_sertifikasi, nama_sertifikasi, masa_berlaku_tahun, lembaga_penerbit, kategori_bidang) "
                        "VALUES (:k, :n, :m, :l, :c)"
                    ),
                    {"k": kode, "n": nama, "m": masa, "l": lembaga, "c": kat},
                )
        for kj, nj, div, lvl in _BASELINE_KODE_JABATAN:
            exists_j = conn.execute(
                text("SELECT 1 FROM kode_jabatan WHERE kode_jabatan = :k LIMIT 1"),
                {"k": kj},
            ).scalar()
            if not exists_j:
                conn.execute(
                    text(
                        "INSERT INTO kode_jabatan "
                        "(kode_jabatan, nama_jabatan, divisi_unit, level_struktural) "
                        "VALUES (:k, :n, :d, :l)"
                    ),
                    {"k": kj, "n": nj, "d": div, "l": lvl},
                )
        conn.commit()
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass


def run_migrations() -> None:
    """Menjalankan `alembic upgrade head` secara programatik (idempoten & tahan deadlock)."""
    # Fast path: bila skema sudah berada di head ('0003_fase4'), tidak perlu Alembic atau lock
    try:
        with engine.connect() as check_conn:
            res = check_conn.execute(text("SELECT version_num FROM alembic_version LIMIT 1")).scalar()
            if res == "0003_fase4":
                _ensure_permanent_cert_constraint(check_conn)
                return
    except Exception:
        # Tabel alembic_version belum ada atau database baru dibuat -> lanjut migrasi
        pass

    from alembic import command
    from alembic.config import Config

    cfg = Config()
    cfg.set_main_option("script_location", os.path.join(ROOT_DIR, "migrations"))
    with engine.connect() as conn:
        if engine.dialect.name == "postgresql":
            try:
                conn.execute(text("SET LOCAL lock_timeout = '5s'"))
                conn.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": _MIGRATION_LOCK_KEY})
            except Exception:
                # Bila instance lain sedang memegang lock migrasi, lanjutkan agar request tidak hang
                return
        try:
            cfg.attributes["connection"] = conn
            command.upgrade(cfg, "head")
            conn.commit()
            _ensure_permanent_cert_constraint(conn)
        except Exception:
            conn.rollback()
            raise


def _seed_allowed() -> bool:
    if _is_production_env():
        return False
    flag = os.getenv("SEED_DEMO_DATA", "").strip()
    if flag:
        return flag == "1"
    return os.getenv("PLN_TESTING") == "1" or ACTIVE_DB_MODE.startswith("LOCAL_SQLITE")


def seed_demo_data(db) -> None:
    """
    Data contoh untuk test & pengembangan lokal (4 akun peran, 4 jabatan, 4 master, 3 sertifikat).
    Password akun contoh 'pln12345' — diblokir di produksi oleh AuthController.
    Tanggal sertifikat #1 dibuat RELATIF terhadap hari ini (H-25) agar pengujian pengingat
    tidak "kedaluwarsa" seiring waktu.
    """
    from models import KodeJabatan, Pegawai, User, MasterJenisSertifikasi, Sertifikasi
    from models.tdc_reservasi import Room, PortalUserAccess
    from config.timeutil import today_wib

    if db.query(Room).count() == 0:
        baseline_rooms = [
            (9, "Workshop Instrument - Lantai 1", "15"),
            (10, "Workshop Listrik - Lantai 1", "20"),
            (11, "Workshop Mekanik - Lantai 2", "20"),
            (12, "Ruang 202 - Lantai 2", "12"),
            (13, "Ruang Auditorium - Lantai 2", "58"),
            (14, "Simulator PLTU - Lantai 2", "15"),
            (15, "Ruang 301 - Lantai 3", "40"),
            (16, "Ruang 302 - Lantai 3", "35"),
            (17, "Simulator PLTMG - Lantai 3", "16"),
            (18, "Ruang 201 - Lantai 2", "10"),
            (19, "Ruang 203 - Lantai 2", "15"),
            (20, "Ruang Lab Bahasa - Lantai 2", "15"),
        ]
        for rid, rname, rcap in baseline_rooms:
            db.add(Room(room_id=rid, room_nama=rname, room_kapasitas=rcap))

    def _sync_portal_access_mirrors():
        existing_uids = {x[0] for x in db.query(PortalUserAccess.id_user).all()}
        for u_row in db.query(User).all():
            if u_row.id_user in existing_uids:
                continue
            r_role = u_row.role or "viewer"
            db.add(PortalUserAccess(
                id_user=u_row.id_user,
                username_nid=u_row.username_nid,
                reservasi_role=r_role,
                can_approve_reservasi=1 if r_role in ("admin", "staff") else 0,
                can_manage_master=1 if r_role == "admin" else 0,
                catatan_skenario=f"Default mirror ({r_role})",
            ))

    if db.query(User).count() > 0:
        if not db.query(MasterJenisSertifikasi).filter_by(kode_sertifikasi="SKK-TETAP-00").first():
            db.add(MasterJenisSertifikasi(
                kode_sertifikasi="SKK-TETAP-00",
                nama_sertifikasi="Sertifikasi Kompetensi Profesi Tetap (Tanpa Masa Akhir)",
                masa_berlaku_tahun=0,
                lembaga_penerbit="BNSP / LSP PLN",
                kategori_bidang="Kompetensi Permanen",
            ))
        _sync_portal_access_mirrors()
        return

    def _get_or_add_jabatan(kode, nama, divisi, level):
        obj = db.query(KodeJabatan).filter_by(kode_jabatan=kode).first()
        if not obj:
            obj = KodeJabatan(kode_jabatan=kode, nama_jabatan=nama, divisi_unit=divisi, level_struktural=level)
            db.add(obj)
            db.flush()
        return obj

    def _get_or_add_master(kode, nama, masa, lembaga, kat):
        obj = db.query(MasterJenisSertifikasi).filter_by(kode_sertifikasi=kode).first()
        if not obj:
            obj = MasterJenisSertifikasi(
                kode_sertifikasi=kode, nama_sertifikasi=nama, masa_berlaku_tahun=masa,
                lembaga_penerbit=lembaga, kategori_bidang=kat,
            )
            db.add(obj)
            db.flush()
        return obj

    j1 = _get_or_add_jabatan("JBT-TDC-01", "Senior Officer Administrasi Sistem TDC", "Divisi Training & Development Center (TDC)", "Supervisor")
    j2 = _get_or_add_jabatan("JBT-TDC-02", "Officer Operasional Pelatihan & Sertifikasi", "Divisi Training & Development Center (TDC)", "Staf")
    j3 = _get_or_add_jabatan("JBT-MGT-01", "Manajer Perencanaan & Pengembangan Kompetensi", "Manajemen Eksekutif TDC", "Manajer")
    j4 = _get_or_add_jabatan("JBT-KIT-01", "Teknisi Pemeliharaan Turbin & Generator", "Unit Pemeliharaan Pembangkitan", "Staf")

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

    m1 = _get_or_add_master("SKT-KIT-01", "Sertifikasi Kompetensi Pemeliharaan Turbin Uap Level 3", 3, "DJK Kementerian ESDM", "Pembangkitan")
    m2 = _get_or_add_master("SKT-KIT-02", "Sertifikasi Kompetensi Pengoperasian Generator Pembangkit", 3, "LSP PLN", "Pembangkitan")
    m3 = _get_or_add_master("AK3-UMUM-05", "Ahli K3 Umum & Keselamatan Ketenagalistrikan", 5, "Kemnaker RI", "K3 & Keselamatan")
    m4 = _get_or_add_master("SKK-KON-05", "Sertifikat Kompetensi Kerja Konstruksi Ketenagalistrikan", 5, "LPJK / BNSP", "Konstruksi")
    m5 = _get_or_add_master("SKK-TETAP-00", "Sertifikasi Kompetensi Profesi Tetap (Tanpa Masa Akhir)", 0, "BNSP / LSP PLN", "Kompetensi Permanen")
    db.flush()

    exp1 = today_wib() + timedelta(days=25)
    try:
        terbit1 = exp1.replace(year=exp1.year - 3)
    except ValueError:
        terbit1 = exp1.replace(year=exp1.year - 3, day=28)
    db.add_all([
        Sertifikasi(id_pegawai=p4.id_pegawai, id_jenis_sertifikasi=m1.id_jenis_sertifikasi,
                    nomor_sertifikat=f"No. 088/DJK-TURBIN/{terbit1.year}", judul_sertifikasi=m1.nama_sertifikasi,
                    tahun_sertifikasi=terbit1.year, tgl_terbit=terbit1, tgl_expired=exp1, status_masa_berlaku="WARNING",
                    file_pdf_path=None),
        Sertifikasi(id_pegawai=p4.id_pegawai, id_jenis_sertifikasi=m3.id_jenis_sertifikasi,
                    nomor_sertifikat="No. 512/AK3-KEMNAKER/2025", judul_sertifikasi=m3.nama_sertifikasi,
                    tahun_sertifikasi=2025, tgl_terbit=date(2025, 1, 10),
                    tgl_expired=date(2030, 1, 10), status_masa_berlaku="AKTIF", file_pdf_path=None),
        Sertifikasi(id_pegawai=p2.id_pegawai, id_jenis_sertifikasi=m2.id_jenis_sertifikasi,
                    nomor_sertifikat="No. 019/LSP-GEN/2022", judul_sertifikasi=m2.nama_sertifikasi,
                    tahun_sertifikasi=2022, tgl_terbit=date(2022, 5, 1),
                    tgl_expired=date(2025, 5, 1), status_masa_berlaku="EXPIRED",
                    file_pdf_path="storage/sertifikat/9210002B_Sekar_Ayu_Ningrum_SKT-KIT-02_2022.pdf"),
    ])
    db.flush()
    _sync_portal_access_mirrors()


def _ensure_extended_certificate_columns() -> None:
    """Menambahkan kolom ekstensi sertifikat (revokasi & QR pelatihan internal) secara idempoten."""
    from sqlalchemy import inspect as sa_inspect

    dialect = engine.dialect.name
    bool_type = "BOOLEAN DEFAULT FALSE" if dialect == "postgresql" else "BOOLEAN DEFAULT 0"
    dt_type = "TIMESTAMP" if dialect == "postgresql" else "DATETIME"
    add_prefix = "IF NOT EXISTS " if dialect == "postgresql" else ""

    specs = {
        "sertifikat_eksternal": [
            ("is_revoked", bool_type),
            ("revoked_at", dt_type),
            ("revoked_reason", "VARCHAR(255)"),
        ],
        "pelatihan": [
            ("qr_token", "VARCHAR(100)"),
            ("nomor_sertifikat", "VARCHAR(100)"),
            ("kota_terbit", "VARCHAR(100)"),
            ("predikat", "VARCHAR(100)"),
            ("nama_penandatangan", "VARCHAR(150)"),
            ("jabatan_penandatangan", "VARCHAR(150)"),
            ("unit_penandatangan", "VARCHAR(150)"),
            ("id_template", "INTEGER"),
            ("is_revoked", bool_type),
        ],
    }

    try:
        inspector = sa_inspect(engine)
        existing_tables = set(inspector.get_table_names())
        with engine.connect() as conn:
            for table, cols in specs.items():
                if table not in existing_tables:
                    continue
                existing_cols = {c["name"] for c in inspector.get_columns(table)}
                for col_name, col_type in cols:
                    if col_name in existing_cols:
                        continue
                    try:
                        conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {add_prefix}{col_name} {col_type}"))
                    except Exception:
                        pass
            if "pelatihan" in existing_tables:
                try:
                    conn.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS ix_pelatihan_qr_token ON pelatihan (qr_token)"))
                except Exception:
                    pass
            conn.commit()
    except Exception:
        pass


def _ensure_reservasi_schema(models_mod) -> None:
    """Menyiapkan namespace schema `reservasi` (PostgreSQL) & tabel Manajemen TDC secara idempoten."""
    if engine.dialect.name == "postgresql":
        try:
            with engine.connect() as conn:
                conn.execute(text("CREATE SCHEMA IF NOT EXISTS reservasi"))
                conn.commit()
        except Exception:
            pass
    for mdl in (
        models_mod.Room,
        models_mod.Agenda,
        models_mod.Slideshow,
        models_mod.SlideshowMedia,
        models_mod.Setting,
        models_mod.Page,
        models_mod.PortalUserAccess,
    ):
        try:
            mdl.__table__.create(bind=engine, checkfirst=True)
        except Exception:
            pass
    try:
        with engine.connect() as col_conn:
            if engine.dialect.name == "postgresql":
                col_conn.execute(text(
                    "ALTER TABLE reservasi.agenda ADD COLUMN IF NOT EXISTS id_jadwal_pelatihan INTEGER NULL"
                ))
            else:
                from sqlalchemy import inspect as sa_inspect
                cols = [c["name"] for c in sa_inspect(engine).get_columns("agenda")]
                if cols and "id_jadwal_pelatihan" not in cols:
                    col_conn.execute(text("ALTER TABLE agenda ADD COLUMN id_jadwal_pelatihan INTEGER NULL"))
            col_conn.commit()
    except Exception:
        pass


def init_database(force: bool = False) -> None:
    """
    Menyiapkan skema (migrasi Alembic) + data contoh bila diizinkan. Berjalan SEKALI per proses;
    panggilan berikutnya hanya memeriksa satu flag di memori (tanpa round-trip ke Neon).
    """
    global _SCHEMA_READY
    if _SCHEMA_READY and not force:
        return
    with _SCHEMA_LOCK:
        if _SCHEMA_READY and not force:
            return
        import models  # noqa: F401 — registrasi metadata
        run_migrations()
        _ensure_extended_certificate_columns()
        if engine.dialect.name == "sqlite":
            try:
                models.JadwalPelatihanMingguan.__table__.create(bind=engine, checkfirst=True)
            except Exception:
                pass
            try:
                models.SertifikatEksternal.__table__.create(bind=engine, checkfirst=True)
            except Exception:
                pass
            try:
                models.TemplateSertifikatEksternal.__table__.create(bind=engine, checkfirst=True)
            except Exception:
                pass
        else:
            try:
                models.SertifikatEksternal.__table__.create(bind=engine, checkfirst=True)
            except Exception:
                pass
            try:
                models.TemplateSertifikatEksternal.__table__.create(bind=engine, checkfirst=True)
            except Exception:
                pass
        _ensure_reservasi_schema(models)
        for sec_mdl in (models.SecurityState, models.SecurityRateLimit):
            try:
                sec_mdl.__table__.create(bind=engine, checkfirst=True)
            except Exception:
                pass
        try:
            from models.tdc_reservasi import Setting
            from services.crypto_service import encrypt_secret, is_encrypted_secret
            _sec_vars = ("smtp_password", "ai_api_key", "ai_omniroute_api_key", "ai_gemini_api_key")
            _sec_db = SessionLocal()
            try:
                rows = _sec_db.query(Setting).filter(Setting.setting_variable.in_(_sec_vars)).all()
                dirty = False
                for _r in rows:
                    _val = (_r.setting_value or "").strip()
                    if _val and _val != "********" and not is_encrypted_secret(_val):
                        _r.setting_value = encrypt_secret(_val)
                        dirty = True
                if dirty:
                    _sec_db.commit()
            finally:
                _sec_db.close()
        except Exception:
            pass
        with engine.connect() as col_conn:
            try:
                if engine.dialect.name == "sqlite":
                    cols = [r[1] for r in col_conn.execute(text("PRAGMA table_info(sertifikat_eksternal)")).fetchall()]
                    if cols and "id_template" not in cols:
                        col_conn.execute(text("ALTER TABLE sertifikat_eksternal ADD COLUMN id_template INTEGER NULL"))
                        col_conn.commit()
                    if cols and "nid" not in cols:
                        col_conn.execute(text("ALTER TABLE sertifikat_eksternal ADD COLUMN nid VARCHAR(50) NULL"))
                        col_conn.commit()
                    if cols and "qr_token" not in cols:
                        col_conn.execute(text("ALTER TABLE sertifikat_eksternal ADD COLUMN qr_token VARCHAR(100) NULL"))
                        col_conn.commit()
                    t_cols = [r[1] for r in col_conn.execute(text("PRAGMA table_info(template_sertifikat_eksternal)")).fetchall()]
                    if t_cols and "layout_config" not in t_cols:
                        col_conn.execute(text("ALTER TABLE template_sertifikat_eksternal ADD COLUMN layout_config TEXT NULL"))
                        col_conn.commit()
                else:
                    col_conn.execute(text("ALTER TABLE sertifikat_eksternal ADD COLUMN IF NOT EXISTS id_template INTEGER NULL"))
                    col_conn.execute(text("ALTER TABLE sertifikat_eksternal ADD COLUMN IF NOT EXISTS nid VARCHAR(50) NULL"))
                    col_conn.execute(text("ALTER TABLE sertifikat_eksternal ADD COLUMN IF NOT EXISTS qr_token VARCHAR(100) NULL"))
                    col_conn.execute(text("ALTER TABLE template_sertifikat_eksternal ADD COLUMN IF NOT EXISTS layout_config TEXT NULL"))
                    col_conn.commit()
            except Exception:
                pass
        if _seed_allowed():
            db = SessionLocal()
            try:
                seed_demo_data(db)
                db.commit()
            except Exception:
                db.rollback()
                raise
            finally:
                db.close()
        _SCHEMA_READY = True


# Nama lama dipertahankan agar skrip tim (manage_users.py, db_cli.py, dsb.) tetap berjalan.
def ensure_tables_and_seed(force: bool = False) -> None:
    init_database(force=force)


def get_db():
    """Dependency FastAPI: satu sesi database per request (skema disiapkan sekali per proses)."""
    init_database()
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def test_db_connection() -> dict:
    """Health check koneksi database."""
    try:
        init_database()
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return {"connected": True, "mode": ACTIVE_DB_MODE, "message": f"Database aktif & siap digunakan ({ACTIVE_DB_MODE})"}
    except Exception as e:
        return {
            "connected": False,
            "mode": ACTIVE_DB_MODE,
            "message": "Gagal terkoneksi ke database." + ("" if _is_production_env() else f" ({type(e).__name__}: {e})"),
        }
