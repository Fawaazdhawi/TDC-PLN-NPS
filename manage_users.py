# ============================================================================
# KATEGORI        : CLI - MANAJEMEN AKUN LOGIN
# FUNGSI          : Alat terminal Admin TDC untuk melihat daftar akun, rotasi
#                   password bawaan, bootstrap akun standar, dan ubah role/status.
# CARI            : [CARI: kelola akun CLI, reset password CLI, akun standar, rotasi password bawaan]
# TITIK UBAH UTAMA: _guard_mutation, cmd_list, cmd_secure_all, cmd_bootstrap_accounts, cmd_set_password, main
# ============================================================================

"""
CLI Manajemen Akun Login (Admin TDC)
Sistem Informasi Monitoring Pelatihan & Sertifikasi Pegawai — PT PLN Nusantara Power Services (Divisi TDC)

Dijalankan di laptop yang memiliki file .env berisi DATABASE_URL (Neon produksi).

Penggunaan:
  python manage_users.py amankan-semua                -> Ganti password SEMUA akun yang masih memakai password bawaan (dipandu)
  python manage_users.py amankan-semua --otomatis     -> Sama, tetapi password acak kuat dibuat otomatis & ditampilkan SEKALI
  python manage_users.py akun-awal --otomatis         -> Buat 4 akun standar (admin/staff/manajemen/viewer) bila belum ada,
                                                         dengan password acak kuat yang ditampilkan SEKALI
  python manage_users.py list                         -> Daftar akun + tanda akun yang masih memakai password bawaan
  python manage_users.py set-password <NID>           -> Ganti password akun (diketik tersembunyi)
  python manage_users.py create <NID> <role>          -> Buat akun login untuk pegawai yang sudah ada (role: admin/staff/manajemen/viewer)
  python manage_users.py set-role <NID> <role>        -> Ubah role akun
  python manage_users.py deactivate <NID>             -> Nonaktifkan akun
  python manage_users.py activate <NID>               -> Aktifkan kembali akun

Catatan keamanan: password bawaan 'pln12345' tercantum di dokumentasi publik dan DIBLOKIR di produksi.
"""

import getpass
import sys

from sqlalchemy import func

from config.database import SessionLocal, ACTIVE_DB_MODE, engine, ensure_tables_and_seed
from config.settings import is_strict_env, settings
from models import User, Pegawai
from services.auth_service import DEFAULT_BCRYPT_HASH, hash_password, verify_password

ROLES = ("admin", "staff", "manajemen", "viewer")
MUTATING_COMMANDS = frozenset(
    {"akun-awal", "amankan-semua", "set-password", "create", "set-role", "deactivate", "activate"}
)


def _redact_password(pw: str) -> str:
    if not pw or len(pw) <= 4:
        return "****"
    return f"{pw[:2]}{'*' * max(4, len(pw) - 4)}{pw[-2:]}"


# Memblokir seluruh perintah mutasi akun di lingkungan strict (staging/production)
def _guard_mutation(cmd: str) -> None:
    if cmd in MUTATING_COMMANDS and is_strict_env():
        print(
            f"DITOLAK: Perintah mutasi '{cmd}' melalui manage_users.py diblokir saat APP_ENV={settings.app_env}.",
            file=sys.stderr,
        )
        sys.exit(1)


def _db_label() -> str:
    url = engine.url
    host = url.host or url.database or "lokal"
    return f"{ACTIVE_DB_MODE} ({host})"


def _confirm_write() -> None:
    if is_strict_env():
        print(f"DITOLAK: Penulisan diblokir saat APP_ENV={settings.app_env}.", file=sys.stderr)
        sys.exit(1)
    if ACTIVE_DB_MODE == "CLOUD_POSTGRESQL" or engine.dialect.name != "sqlite":
        ans = input(f"Perubahan akan ditulis ke database {_db_label()}. Ketik 'YA' untuk lanjut: ").strip()
        if ans != "YA":
            print("Dibatalkan.")
            sys.exit(1)


def _ask_new_password() -> str:
    while True:
        p1 = getpass.getpass("Password baru (min. 8 karakter): ")
        p2 = getpass.getpass("Ulangi password baru: ")
        if p1 != p2:
            print("  Password tidak sama, ulangi.")
        elif len(p1) < 8:
            print("  Password minimal 8 karakter.")
        elif p1 == "pln12345":
            print("  Password bawaan tidak boleh dipakai.")
        else:
            return p1


def _get_user(db, nid: str) -> User:
    user = db.query(User).filter(func.upper(User.username_nid) == nid.strip().upper()).first()
    if not user:
        print(f"Akun dengan NID '{nid}' tidak ditemukan. Gunakan perintah 'create' terlebih dahulu.")
        sys.exit(1)
    return user


# Menampilkan daftar user beserta status aktif dan deteksi password bawaan
def cmd_list() -> None:
    db = SessionLocal()
    try:
        users = db.query(User).order_by(User.role.asc(), User.username_nid.asc()).all()
        print(f"\nDatabase: {_db_label()}  |  Total akun: {len(users)}\n")
        print(f"  {'NID':<14} {'ROLE':<10} {'AKTIF':<6} {'PASSWORD':<22} NAMA")
        for u in users:
            default_pw = _uses_default_password(u)
            flag = "!! BAWAAN (pln12345)" if default_pw else "ok"
            nama = u.pegawai.nama_lengkap if u.pegawai else "-"
            print(f"  {u.username_nid:<14} {u.role:<10} {('ya' if u.is_active else 'tidak'):<6} {flag:<22} {nama}")
        print()
    finally:
        db.close()


def _uses_default_password(u: User) -> bool:
    return u.password_hash == DEFAULT_BCRYPT_HASH or verify_password("pln12345", u.password_hash)


def _generate_password() -> str:
    import secrets
    import string
    alphabet = string.ascii_letters + string.digits
    while True:
        pw = "".join(secrets.choice(alphabet) for _ in range(14))
        if any(c.isdigit() for c in pw) and any(c.isupper() for c in pw) and any(c.islower() for c in pw):
            return pw


def cmd_secure_all(auto: bool = False) -> None:
    """Memandu penggantian password untuk setiap akun yang masih memakai password bawaan."""
    db = SessionLocal()
    try:
        targets = [u for u in db.query(User).order_by(User.role.asc()).all() if _uses_default_password(u)]
        if not targets:
            print("Semua akun sudah memakai password sendiri. Tidak ada yang perlu diganti.")
            return
        print(f"\nDatabase: {_db_label()}")
        print(f"{len(targets)} akun masih memakai password bawaan 'pln12345' dan akan DIBLOKIR di produksi:\n")
        for u in targets:
            nama = u.pegawai.nama_lengkap if u.pegawai else "-"
            print(f"  - {u.username_nid:<12} {u.role:<10} {nama}")
        print()
        if auto:
            _confirm_write()
            generated = []
            for u in targets:
                pw = _generate_password()
                u.password_hash = hash_password(pw)
                generated.append((u.username_nid, u.role, u.pegawai.nama_lengkap if u.pegawai else "-", pw))
            db.commit()
            print("Password baru berhasil dirotasi (nilai penuh disembunyikan dari stdout demi keamanan log):\n")
            print(f"  {'NID':<12} {'ROLE':<10} {'PASSWORD BARU':<16} NAMA")
            for nid, role, nama, pw in generated:
                print(f"  {nid:<12} {role:<10} {_redact_password(pw):<16} {nama}")
            print("\nGunakan `manage_users.py set-password <NID>` secara interaktif untuk menetapkan password spesifik.")
            return
        _confirm_write()
        for u in targets:
            nama = u.pegawai.nama_lengkap if u.pegawai else "-"
            print(f"\n>> Akun {u.username_nid} ({u.role}, {nama})")
            pw = _ask_new_password()
            u.password_hash = hash_password(pw)
            db.commit()
            print("   Password tersimpan.")
        print("\nSelesai. Catat password baru di tempat aman dan bagikan ke pemilik akun secara pribadi.")
    finally:
        db.close()


# Akun standar sistem (sama dengan seeder di database_schema.sql), tanpa password bawaan
STANDARD_ACCOUNTS = [
    # (nid, nama, kode_jabatan, email, unit, role)
    ("8810001A", "Bambang Wicaksono", "JBT-TDC-01", "bambang.wicaksono@plnnusantarapower.co.id", "Divisi TDC Pusat", "admin"),
    ("9210002B", "Sekar Ayu Ningrum", "JBT-TDC-02", "sekar.ayu@plnnusantarapower.co.id", "Divisi TDC Pusat", "staff"),
    ("8510003C", "Hendra Kusuma (Manajemen)", "JBT-MGT-01", "hendra.kusuma@plnnusantarapower.co.id", "Manajemen TDC", "manajemen"),
    ("9510004D", "Budi Santoso", "JBT-KIT-01", "budi.santoso@plnnusantarapower.co.id", "Unit Pembangkitan Gresik", "viewer"),
]


def cmd_bootstrap_accounts(auto: bool) -> None:
    """
    Membuat akun login standar yang belum ada (pegawai + users) dengan password acak.
    Akun/pegawai yang sudah ada TIDAK diubah. Password ditampilkan sekali di layar.
    """
    from models import KodeJabatan
    if not auto:
        print("Gunakan: python manage_users.py akun-awal --otomatis")
        sys.exit(1)
    _confirm_write()
    db = SessionLocal()
    try:
        created, skipped = [], []
        for nid, nama, kode_jab, email, unit, role in STANDARD_ACCOUNTS:
            if db.query(User).filter(func.upper(User.username_nid) == nid).first():
                skipped.append(f"{nid} (akun sudah ada)")
                continue
            peg = db.query(Pegawai).filter(func.upper(Pegawai.nid) == nid).first()
            if not peg:
                jab = db.query(KodeJabatan).filter(KodeJabatan.kode_jabatan == kode_jab).first() \
                    or db.query(KodeJabatan).order_by(KodeJabatan.id_jabatan.asc()).first()
                if not jab:
                    print("Tabel kode_jabatan kosong. Tambahkan minimal satu kode jabatan terlebih dahulu.")
                    sys.exit(1)
                if db.query(Pegawai).filter(func.lower(Pegawai.email_korporat) == email.lower()).first():
                    skipped.append(f"{nid} (email {email} sudah dipakai pegawai lain)")
                    continue
                peg = Pegawai(nid=nid, nama_lengkap=nama, id_jabatan=jab.id_jabatan,
                              email_korporat=email, unit_kerja=unit, status_aktif=1)
                db.add(peg)
                db.flush()
            pw = _generate_password()
            db.add(User(id_pegawai=peg.id_pegawai, username_nid=nid, password_hash=hash_password(pw), role=role, is_active=1))
            created.append((nid, role, peg.nama_lengkap, pw))
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()

    print(f"\nDatabase: {_db_label()}")
    if created:
        print("\nAkun dibuat dengan password acak kuat (nilai penuh disembunyikan dari stdout demi keamanan log):\n")
        print(f"  {'NID':<12} {'ROLE':<10} {'PASSWORD':<16} NAMA")
        for nid, role, nama, pw in created:
            print(f"  {nid:<12} {role:<10} {_redact_password(pw):<16} {nama}")
        print("\nTetapkan password final tiap akun secara interaktif dengan `manage_users.py set-password <NID>`.")
    else:
        print("\nTidak ada akun baru yang dibuat.")
    for msg in skipped:
        print(f"  - dilewati: {msg}")
    print()


def cmd_set_password(nid: str) -> None:
    db = SessionLocal()
    try:
        user = _get_user(db, nid)
        print(f"Mengganti password akun {user.username_nid} ({user.role}) di {_db_label()}")
        pw = _ask_new_password()
        _confirm_write()
        user.password_hash = hash_password(pw)
        db.commit()
        print("Password berhasil diganti.")
    finally:
        db.close()


def cmd_create(nid: str, role: str) -> None:
    if role not in ROLES:
        print(f"Role harus salah satu dari: {', '.join(ROLES)}")
        sys.exit(1)
    db = SessionLocal()
    try:
        peg = db.query(Pegawai).filter(func.upper(Pegawai.nid) == nid.strip().upper()).first()
        if not peg:
            print(f"Pegawai dengan NID '{nid}' belum ada di tabel pegawai. Tambahkan pegawainya dulu (web / import Excel).")
            sys.exit(1)
        if db.query(User).filter(User.id_pegawai == peg.id_pegawai).first():
            print("Pegawai ini sudah memiliki akun. Gunakan set-password / set-role.")
            sys.exit(1)
        print(f"Membuat akun {role} untuk {peg.nama_lengkap} ({peg.nid}) di {_db_label()}")
        pw = _ask_new_password()
        _confirm_write()
        db.add(User(id_pegawai=peg.id_pegawai, username_nid=peg.nid, password_hash=hash_password(pw), role=role, is_active=1))
        db.commit()
        print("Akun berhasil dibuat.")
    finally:
        db.close()


def cmd_set_role(nid: str, role: str) -> None:
    if role not in ROLES:
        print(f"Role harus salah satu dari: {', '.join(ROLES)}")
        sys.exit(1)
    db = SessionLocal()
    try:
        user = _get_user(db, nid)
        _confirm_write()
        user.role = role
        db.commit()
        print(f"Role {user.username_nid} sekarang: {role}")
    finally:
        db.close()


def cmd_set_active(nid: str, active: bool) -> None:
    db = SessionLocal()
    try:
        user = _get_user(db, nid)
        _confirm_write()
        user.is_active = 1 if active else 0
        db.commit()
        print(f"Akun {user.username_nid} sekarang {'aktif' if active else 'nonaktif'}.")
    finally:
        db.close()


# Entrypoint dispatcher subcommand CLI manajemen user
def main(argv) -> None:
    if len(argv) < 2 or argv[1] in ("-h", "--help", "help"):
        print(__doc__)
        return
    cmd = argv[1]
    _guard_mutation(cmd)
    if not is_strict_env():
        ensure_tables_and_seed()
    if cmd == "akun-awal":
        cmd_bootstrap_accounts(auto="--otomatis" in argv)
    elif cmd == "amankan-semua":
        cmd_secure_all(auto="--otomatis" in argv)
    elif cmd == "list":
        cmd_list()
    elif cmd == "set-password" and len(argv) == 3:
        cmd_set_password(argv[2])
    elif cmd == "create" and len(argv) == 4:
        cmd_create(argv[2], argv[3].lower())
    elif cmd == "set-role" and len(argv) == 4:
        cmd_set_role(argv[2], argv[3].lower())
    elif cmd == "deactivate" and len(argv) == 3:
        cmd_set_active(argv[2], False)
    elif cmd == "activate" and len(argv) == 3:
        cmd_set_active(argv[2], True)
    else:
        print(__doc__)
        sys.exit(1)


if __name__ == "__main__":
    main(sys.argv)
