# ============================================================================
# KATEGORI        : BACKEND CORE - KONEKSI & SESSION DATABASE
# FUNGSI          : Pabrik SQLAlchemy engine & SessionLocal (PostgreSQL/SQLite
#                   parity), guard database uji, advisory lock, helper read-only,
#                   eksekusi migrasi Alembic, dan seeder data contoh dev/test.
# CARI            : [CARI: koneksi database, engine SQLAlchemy, advisory lock, reset_sequence, run_migrations, seed_demo_data, get_db]
# TITIK UBAH UTAMA: _build_engine, _guard_test_database, acquire_advisory_lock, reset_sequence, run_migrations, init_database, get_db
# ============================================================================

"""
Konfigurasi Database & Session Factory SQLAlchemy (satu-satunya jalur akses data)
Sistem Monitoring Pelatihan & Sertifikasi Pegawai — PT PLN Nusantara Power Services (Divisi TDC)

Wave 3 (Enterprise Consolidation):
- Skema 100% dikelola oleh migrasi Alembic (`migrations/versions/0001..0004`); zero runtime DDL
  dan zero cold-start `ALTER TABLE` / `__table__.create()` di `init_database()`.
- `AUTO_MIGRATE_ON_STARTUP`: default `0` di `staging`/`production` (migrasi dijalankan eksplisit via
  `alembic upgrade head` di CI/CD), default `1` di `development`/`test`.
- Parity SQLite/PostgreSQL:
  - `connect_args` libpq hanya dipakai saat `url.startswith("postgresql")`.
  - SQLite listener memasang `PRAGMA foreign_keys=ON`, `PRAGMA journal_mode=WAL`,
    `PRAGMA busy_timeout=5000`, `PRAGMA synchronous=NORMAL`.
  - PostgreSQL listener menyetel session timezone `UTC`.
- Helper abstraksi dialek (`acquire_advisory_lock`, `reset_sequence`, `set_transaction_read_only`).
"""

import os
import socket
import threading
import urllib.parse
from datetime import date, timedelta
from typing import Optional

from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import declarative_base, sessionmaker

from config.settings import is_strict_env, settings

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SQLITE_DEV_URL = "sqlite:///" + os.path.join(ROOT_DIR, "storage", "dev_monitoring_tdc.sqlite")

Base = declarative_base()


def _is_production_env() -> bool:
    return is_strict_env()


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
    if not settings.pln_testing:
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


def _register_engine_listeners(eng) -> None:
    """Mendaftarkan listener koneksi per dialek (SQLite PRAGMA & PostgreSQL UTC)."""
    if eng.dialect.name == "sqlite":
        @event.listens_for(eng, "connect")
        def _on_sqlite_connect(dbapi_connection, _connection_record):
            cursor = dbapi_connection.cursor()
            try:
                cursor.execute("PRAGMA foreign_keys=ON")
                cursor.execute("PRAGMA journal_mode=WAL")
                cursor.execute("PRAGMA busy_timeout=5000")
                cursor.execute("PRAGMA synchronous=NORMAL")
            finally:
                cursor.close()
    elif eng.dialect.name == "postgresql":
        @event.listens_for(eng, "connect")
        def _on_pg_connect(dbapi_connection, _connection_record):
            cursor = dbapi_connection.cursor()
            try:
                cursor.execute("SET TIME ZONE 'UTC'")
            finally:
                cursor.close()


# Membangun engine SQLAlchemy sesuai dialek (PostgreSQL/SQLite/eksternal) serta guard strict env & test DB
def _build_engine():
    raw_db_url = settings.database_url
    if raw_db_url:
        url = _normalize_db_url(raw_db_url)
        _guard_test_database(url)
        if url.startswith("sqlite"):
            if _is_production_env():
                raise RuntimeError("DATABASE_URL tidak boleh memakai SQLite di staging/production.")
            eng = create_engine(url, connect_args={"check_same_thread": False})
            _register_engine_listeners(eng)
            return eng, "LOCAL_SQLITE"

        if url.startswith("postgresql"):
            connect_args = {
                "connect_timeout": settings.db_connect_timeout,
                "application_name": "pln-tdc-monitoring",
                "keepalives": 1,
                "keepalives_idle": 30,
                "options": "-c timezone=UTC",
            }
            # Hindari hang IPv6 pada jaringan Linux/WSL lokal sambil mempertahankan SNI hostname untuk TLS Neon
            if not settings.is_vercel and settings.db_force_ipv4 and "hostaddr" not in url:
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
            eng = create_engine(
                url,
                pool_size=settings.db_pool_size,
                max_overflow=settings.db_max_overflow,
                pool_pre_ping=True,
                pool_recycle=240,
                connect_args=connect_args,
            )
            _register_engine_listeners(eng)
            return eng, "CLOUD_POSTGRESQL"

        # Dialek lain (mis. MSSQL / MySQL enterprise) tanpa mencampur libpq connect_args
        eng = create_engine(
            url,
            pool_size=settings.db_pool_size,
            max_overflow=settings.db_max_overflow,
            pool_pre_ping=True,
            pool_recycle=240,
        )
        _register_engine_listeners(eng)
        return eng, f"EXTERNAL_{eng.dialect.name.upper()}"

    if _is_production_env():
        raise RuntimeError(
            "DATABASE_URL belum di-set di environment staging/produksi. Aplikasi tidak akan memakai database cadangan "
            "agar data tidak 'kembali ke default'. Set DATABASE_URL PostgreSQL."
        )
    if not settings.allow_sqlite_dev:
        raise RuntimeError("DATABASE_URL kosong dan ALLOW_SQLITE_DEV=0: tidak ada database yang boleh dipakai.")
    os.makedirs(os.path.join(ROOT_DIR, "storage"), exist_ok=True)
    eng = create_engine(SQLITE_DEV_URL, connect_args={"check_same_thread": False})
    _register_engine_listeners(eng)
    return eng, "LOCAL_SQLITE_DEV"


engine, ACTIVE_DB_MODE = _build_engine()
if engine.dialect.name == "sqlite":
    engine = engine.execution_options(schema_translate_map={"reservasi": None})
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine, expire_on_commit=False)

_SCHEMA_READY = False
_SCHEMA_LOCK = threading.Lock()
_MIGRATION_LOCK_KEY = 772026  # kunci advisory PostgreSQL khusus migrasi aplikasi ini


# ==============================================================================
# HELPER ABSTRAKSI DIALEK (POSTGRESQL / SQLITE / ENTERPRISE)
# ==============================================================================

def dialect_name(bind=None) -> str:
    target = bind if bind is not None else engine
    dialect = getattr(target, "dialect", None)
    if dialect is None and hasattr(target, "get_bind"):
        dialect = getattr(target.get_bind(), "dialect", None)
    return getattr(dialect, "name", "") or ""


def is_postgres(bind=None) -> bool:
    return dialect_name(bind) == "postgresql"


def is_sqlite(bind=None) -> bool:
    return dialect_name(bind) == "sqlite"


def acquire_advisory_lock(conn, key: int, timeout_seconds: int = 5) -> bool:
    """Memperoleh transaction-level advisory lock di PostgreSQL (no-op True pada SQLite)."""
    if not is_postgres(conn):
        return True
    try:
        conn.execute(text(f"SET LOCAL lock_timeout = '{int(max(1, timeout_seconds))}s'"))
        conn.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": int(key)})
        return True
    except Exception:
        return False


def try_advisory_lock(conn, key: int) -> bool:
    """Non-blocking session advisory lock di PostgreSQL (no-op True pada SQLite)."""
    if not is_postgres(conn):
        return True
    try:
        return bool(conn.execute(text("SELECT pg_try_advisory_lock(:k)"), {"k": int(key)}).scalar())
    except Exception:
        return False


def release_advisory_lock(conn, key: int) -> None:
    """Melepaskan session advisory lock di PostgreSQL (no-op pada SQLite)."""
    if not is_postgres(conn):
        return
    try:
        conn.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": int(key)})
    except Exception:
        pass


def reset_sequence(conn, table: str, pk_col: str, schema: Optional[str] = None) -> None:
    """Menyelaraskan serial/identity sequence PostgreSQL setelah bulk insert/restore (no-op di SQLite)."""
    if not is_postgres(conn):
        return
    q_table = f"{schema}.{table}" if schema else table
    try:
        conn.execute(
            text(
                f"SELECT setval(pg_get_serial_sequence('{q_table}', '{pk_col}'), "
                f"COALESCE((SELECT MAX({pk_col}) FROM {q_table}), 1), true)"
            )
        )
    except Exception:
        pass


def set_transaction_read_only(conn, statement_timeout_ms: int = 5000) -> None:
    """Mengaktifkan mode transaksi READ ONLY lintas dialek (PostgreSQL & SQLite)."""
    d = dialect_name(conn)
    if d == "postgresql":
        conn.execute(text("SET TRANSACTION READ ONLY"))
        conn.execute(text(f"SET LOCAL statement_timeout = {int(max(500, statement_timeout_ms))}"))
    elif d == "sqlite":
        conn.execute(text("PRAGMA query_only = ON"))


def reset_transaction_read_only(conn) -> None:
    """Mengembalikan koneksi SQLite ke mode read-write aman di blok `finally`."""
    if dialect_name(conn) == "sqlite":
        try:
            conn.execute(text("PRAGMA query_only = OFF"))
        except Exception:
            pass


# ==============================================================================
# BASELINE DATA & MIGRASI ALEMBIC MURNI
# ==============================================================================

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


def run_migrations() -> None:
    """
    Menjalankan `alembic upgrade head` murni (tanpa fast-path hardcode versi lama & tanpa raw DDL).
    Di PostgreSQL dilindungi advisory lock agar dua instance serverless tidak bermigrasi bersamaan.
    """
    from alembic import command
    from alembic.config import Config

    cfg = Config()
    cfg.set_main_option("script_location", os.path.join(ROOT_DIR, "migrations"))

    with engine.connect() as conn:
        if is_postgres(conn):
            if not acquire_advisory_lock(conn, _MIGRATION_LOCK_KEY, timeout_seconds=5):
                return
        try:
            cfg.attributes["connection"] = conn
            command.upgrade(cfg, "head")
            if conn.in_transaction():
                conn.commit()
        except Exception:
            if conn.in_transaction():
                conn.rollback()
            raise


def _seed_allowed() -> bool:
    if _is_production_env():
        return False
    flag = settings.seed_demo_data
    if flag:
        return flag == "1"
    return settings.pln_testing or ACTIVE_DB_MODE.startswith("LOCAL_SQLITE")


def seed_demo_data(db) -> None:
    """
    Data contoh untuk test & pengembangan lokal (4 akun peran, 4 jabatan, 5 master, 3 sertifikat, 12 ruang).
    Password akun contoh 'pln12345' — diblokir di produksi oleh AuthController.
    """
    from models import KodeJabatan, Pegawai, User, MasterJenisSertifikasi, Sertifikasi
    from models.tdc_reservasi import Room, PortalUserAccess
    from config.timeutil import today_wib

    if db.query(Room).count() == 0:
        from services.reservasi.room_meta import infer_room_defaults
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
        for idx, (rid, rname, rcap) in enumerate(baseline_rooms):
            meta = infer_room_defaults(rid, rname, idx=idx)
            db.add(Room(room_id=rid, room_nama=rname, room_kapasitas=rcap, **meta))

    def _sync_portal_access_mirrors():
        existing_uids = {x[0] for x in db.query(PortalUserAccess.id_user).all()}
        for u_row in db.query(User).filter(User.deleted_at.is_(None)).all():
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
        for kode, nama, masa, lembaga, kat in _BASELINE_MASTER_SERTIFIKASI:
            if not db.query(MasterJenisSertifikasi).filter_by(kode_sertifikasi=kode).first():
                db.add(MasterJenisSertifikasi(
                    kode_sertifikasi=kode, nama_sertifikasi=nama, masa_berlaku_tahun=masa,
                    lembaga_penerbit=lembaga, kategori_bidang=kat,
                ))
        for kj, nj, div, lvl in _BASELINE_KODE_JABATAN:
            if not db.query(KodeJabatan).filter_by(kode_jabatan=kj).first():
                db.add(KodeJabatan(kode_jabatan=kj, nama_jabatan=nj, divisi_unit=div, level_struktural=lvl))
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

    j1 = _get_or_add_jabatan(*_BASELINE_KODE_JABATAN[0])
    j2 = _get_or_add_jabatan(*_BASELINE_KODE_JABATAN[1])
    j3 = _get_or_add_jabatan(*_BASELINE_KODE_JABATAN[2])
    j4 = _get_or_add_jabatan(*_BASELINE_KODE_JABATAN[3])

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

    m1 = _get_or_add_master(*_BASELINE_MASTER_SERTIFIKASI[0])
    m2 = _get_or_add_master(*_BASELINE_MASTER_SERTIFIKASI[1])
    m3 = _get_or_add_master(*_BASELINE_MASTER_SERTIFIKASI[2])
    _get_or_add_master(*_BASELINE_MASTER_SERTIFIKASI[3])
    _get_or_add_master(*_BASELINE_MASTER_SERTIFIKASI[4])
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


def init_database(force: bool = False) -> None:
    """
    Menyiapkan skema & data contoh sekali per proses (ZERO runtime DDL / ALTER TABLE):
    - Jika `settings.auto_migrate_on_startup` aktif (dev/test), menjalankan `alembic upgrade head`.
    - Jika nonaktif (default staging/production atau `AUTO_MIGRATE_ON_STARTUP=0`), melewati migrasi
      sehingga tidak ada `ACCESS EXCLUSIVE` lock saat cold-start.
    - Jika `_seed_allowed()` aktif (dev/test), menyemai data contoh awal bila database masih kosong.
    """
    global _SCHEMA_READY
    if _SCHEMA_READY and not force:
        return
    with _SCHEMA_LOCK:
        if _SCHEMA_READY and not force:
            return
        import models  # noqa: F401 — registrasi metadata

        if settings.auto_migrate_on_startup:
            run_migrations()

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
