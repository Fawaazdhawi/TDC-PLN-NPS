# ============================================================================
# KATEGORI        : CLI - DIAGNOSTIK KESEHATAN DATABASE
# FUNGSI          : Pemeriksaan read-only konektivitas DB, revisi Alembic aktif,
#                   jumlah record 16 tabel inti public/reservasi, & akun aktif.
# CARI            : [CARI: verifikasi database, cek koneksi DB, audit tabel, revisi alembic]
# TITIK UBAH UTAMA: verify_database_health
# ============================================================================

"""
Script Verifikasi & Diagnostik Database (Read-Only, Parity SQLite & PostgreSQL)
Sistem Informasi Monitoring Pelatihan & Sertifikasi Pegawai — PT PLN Nusantara Power Services (Divisi TDC)

Author: Theo Kawalisa Pinem (Database Engineer)
"""

import sys
from sqlalchemy import text

from config.database import (
    ACTIVE_DB_MODE,
    SessionLocal,
    engine,
    reset_transaction_read_only,
    set_transaction_read_only,
    test_db_connection,
)
from models import (
    AuditLog,
    Dokumen,
    JadwalPelatihanMingguan,
    KodeJabatan,
    LogNotifikasiEmail,
    MasterJenisSertifikasi,
    Pegawai,
    Pelatihan,
    RiwayatSertifikasi,
    Sertifikasi,
    SertifikatEksternal,
    User,
)
from models.tdc_reservasi import Agenda, PortalUserAccess, Room, Slideshow


# Mengecek konektivitas, versi Alembic, jumlah baris per tabel dalam transaksi READ ONLY, dan ringkasan akun
def verify_database_health() -> None:
    print("\n" + "=" * 80)
    print("DIAGNOSTIK KESEHATAN & STATUS DATABASE — DIVISI TDC PT PLN NPS")
    print("=" * 80)

    status = test_db_connection()
    print("\n[1] STATUS KONEKSI:")
    print(f"    - Mode Database : {status.get('mode', ACTIVE_DB_MODE)}")
    print(f"    - Terhubung     : {'YA' if status['connected'] else 'GAGAL'}")
    print(f"    - Pesan         : {status['message']}")

    if not status["connected"]:
        print("\nGagal mengakses database. Periksa DATABASE_URL / storage database.", file=sys.stderr)
        sys.exit(1)

    with engine.connect() as conn:
        set_transaction_read_only(conn)
        try:
            alembic_ver = conn.execute(text("SELECT version_num FROM alembic_version")).scalar()
            print(f"    - Revisi Alembic: {alembic_ver}")
        except Exception as exc:
            print(f"    - Revisi Alembic: TIDAK TERDETEKSI ({type(exc).__name__})")
        finally:
            if conn.in_transaction():
                conn.rollback()
            reset_transaction_read_only(conn)

    print("\n[2] AUDIT TABEL INTI MONITORING & RESERVASI (READ-ONLY):")
    db = SessionLocal()
    try:
        tables_audit = [
            ("kode_jabatan", KodeJabatan),
            ("pegawai", Pegawai),
            ("users (aktif)", User),
            ("portal_user_access", PortalUserAccess),
            ("master_jenis_sertifikasi", MasterJenisSertifikasi),
            ("sertifikasi", Sertifikasi),
            ("riwayat_sertifikasi", RiwayatSertifikasi),
            ("pelatihan", Pelatihan),
            ("dokumen", Dokumen),
            ("log_notifikasi_email", LogNotifikasiEmail),
            ("audit_log", AuditLog),
            ("jadwal_pelatihan_mingguan", JadwalPelatihanMingguan),
            ("sertifikat_eksternal", SertifikatEksternal),
            ("reservasi.room", Room),
            ("reservasi.agenda", Agenda),
            ("reservasi.slideshow", Slideshow),
        ]

        print(f"    {'-' * 64}")
        print(f"    {'Nama Tabel':<32} | {'Model':<24} | {'Baris'}")
        print(f"    {'-' * 64}")
        total_rows = 0
        for name, model_cls in tables_audit:
            q = db.query(model_cls)
            if hasattr(model_cls, "deleted_at"):
                q = q.filter(model_cls.deleted_at.is_(None))
            count = q.count()
            print(f"    {name:<32} | {model_cls.__name__:<24} | {count:>5}")
            total_rows += count
        print(f"    {'-' * 64}")
        print(f"    TOTAL RECORD TERHITUNG: {total_rows}")

        print("\n[3] RINGKASAN AKUN AKTIF:")
        users = db.query(User).filter(User.deleted_at.is_(None)).order_by(User.role.asc(), User.username_nid.asc()).all()
        for u in users[:20]:
            peg = u.pegawai
            nama = peg.nama_lengkap if peg else "-"
            print(f"    - Role {str(u.role or '-').upper():<10} | NID: {u.username_nid:<12} | Nama: {nama}")
        if len(users) > 20:
            print(f"    ... dan {len(users) - 20} akun aktif lainnya.")

        print("\n" + "=" * 80)
        print("DIAGNOSTIK SELESAI: DATABASE SEHAT & SIAP DIGUNAKAN.")
        print("=" * 80 + "\n")
    finally:
        db.close()


if __name__ == "__main__":
    verify_database_health()
