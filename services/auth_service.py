"""
Service Autentikasi, Verifikasi Password Bcrypt, JWT Token, & Pemetaan RBAC 4 Aktor
PIC: Ahmad Dafa Salam (Dafa) — Day 1 (Sprint Selasa–Jumat)
Referensi Diagram: diagram_aset/mvc_1_auth_login.png (View -> Controller -> Model)
"""

import os
import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional, Dict, Any
import bcrypt
import jwt
from fastapi import HTTPException, status
import pymysql
from pymysql.cursors import DictCursor

# ==============================================================================
# KONFIGURASI KEAMANAN (WAJIB DARI ENVIRONMENT DI PRODUKSI)
# ==============================================================================
def is_production() -> bool:
    """True di deployment produksi Vercel (VERCEL_ENV=production) atau jika APP_ENV=production."""
    return os.getenv("VERCEL_ENV", "").lower() == "production" or os.getenv("APP_ENV", "").lower() == "production"


JWT_ALGORITHM = "HS256"
JWT_EXPIRE_HOURS = int(os.getenv("JWT_EXPIRE_HOURS", "12"))
_EPHEMERAL_DEV_SECRET = secrets.token_urlsafe(48)


def get_jwt_secret() -> str:
    """
    JWT secret WAJIB diambil dari env JWT_SECRET_KEY (min. 32 karakter) di produksi.
    Secret bawaan yang dulu tertulis di kode sudah dihapus karena siapa pun yang membaca repo
    bisa memalsukan token admin. Di laptop pengembang tanpa env, dipakai secret acak per proses.
    """
    secret = os.getenv("JWT_SECRET_KEY", "").strip()
    if secret:
        if is_production() and len(secret) < 32:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail={"status": "error", "error_code": "WEAK_JWT_SECRET",
                        "message": "Konfigurasi server belum aman: JWT_SECRET_KEY minimal 32 karakter."}
            )
        return secret
    if is_production():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"status": "error", "error_code": "JWT_SECRET_NOT_SET",
                    "message": "Konfigurasi server belum lengkap: environment variable JWT_SECRET_KEY belum di-set di Vercel."}
        )
    return _EPHEMERAL_DEV_SECRET


# Hash bcrypt riil untuk password default 'pln12345'
DEFAULT_BCRYPT_HASH = "$2b$12$gDPbjRc5CzPThL1s4zourOM9jrkqM1pTkpfI/o8nmd8PAl.VKY5DO"

# ==============================================================================
# MATRIKS HAK AKSES & ROUTING VIEW UNTUK 4 ROLE AKTOR (SESUAI ARAHAN MAS RISANTO)
# ==============================================================================
ROLE_ROUTING_AND_PERMISSIONS: Dict[str, Dict[str, Any]] = {
    "admin": {
        "role_label": "Admin TDC",
        "target_view": "AdminDashboardView",
        "can_manage_kode_jabatan": True,       # EKSKLUSIF HANYA ADMIN (Aturan Mas Risanto)
        "can_manage_users": True,
        "can_manage_master_sertifikasi": True, # Tabel Master 3/5 Tahun
        "can_crud_pegawai": True,
        "can_crud_sertifikasi_pelatihan": True,
        "can_renew_sertifikasi": True,         # Perpanjangan + Arsip ke riwayat_sertifikasi
        "can_bulk_import_excel": True,
        "can_trigger_email_reminder": True,
        "can_view_executive_chart": True,
        "hide_detail_table_by_default": False,
        "sidebar_menus": [
            "dashboard", "pegawai", "kode_jabatan", "master_sertifikasi",
            "sertifikasi", "pelatihan", "riwayat_sertifikasi",
            "bulk_import", "notifikasi_email", "kelola_user"
        ]
    },
    "staff": {
        "role_label": "Staff TDC",
        "target_view": "StaffDashboardView",
        "can_manage_kode_jabatan": False,      # DILARANG (Hanya Admin)
        "can_manage_users": False,
        "can_manage_master_sertifikasi": True,
        "can_crud_pegawai": True,
        "can_crud_sertifikasi_pelatihan": True,
        "can_renew_sertifikasi": True,
        "can_bulk_import_excel": True,
        "can_trigger_email_reminder": True,
        "can_view_executive_chart": True,
        "hide_detail_table_by_default": False,
        "sidebar_menus": [
            "dashboard", "pegawai", "master_sertifikasi",
            "sertifikasi", "pelatihan", "riwayat_sertifikasi",
            "bulk_import", "notifikasi_email"
        ]
    },
    "manajemen": {
        "role_label": "Manajemen (Executive View)",
        "target_view": "ManajemenDashboardView",
        "can_manage_kode_jabatan": False,
        "can_manage_users": False,
        "can_manage_master_sertifikasi": False,
        "can_crud_pegawai": False,
        "can_crud_sertifikasi_pelatihan": False,
        "can_renew_sertifikasi": False,
        "can_bulk_import_excel": False,
        "can_trigger_email_reminder": False,
        "can_view_executive_chart": True,      # Fokus Bar Chart & Oval/Donut Chart (Hijau-Kuning-Merah)
        "hide_detail_table_by_default": True,  # Tabel bawah disembunyikan di awal, dibuka via tombol 'Lihat Detail'
        "sidebar_menus": [
            "executive_dashboard", "rekap_analisa_tahunan", "export_laporan"
        ]
    },
    "viewer": {
        "role_label": "Viewer (Pegawai)",
        "target_view": "ViewerProfileView",
        "can_manage_kode_jabatan": False,
        "can_manage_users": False,
        "can_manage_master_sertifikasi": False,
        "can_crud_pegawai": False,
        "can_crud_sertifikasi_pelatihan": False,
        "can_renew_sertifikasi": False,
        "can_bulk_import_excel": False,
        "can_trigger_email_reminder": False,
        "can_view_executive_chart": False,
        "hide_detail_table_by_default": False,
        "sidebar_menus": [
            "profil_saya", "sertifikasi_saya", "pelatihan_saya", "riwayat_saya"
        ]
    }
}

def get_mysql_connection():
    """Membuka koneksi ke database MySQL 8.0 sesuai konfigurasi environment."""
    return pymysql.connect(
        host=os.getenv("DB_HOST", "127.0.0.1"),
        port=int(os.getenv("DB_PORT", "3306")),
        user=os.getenv("DB_USER", "root"),
        password=os.getenv("DB_PASSWORD", ""),
        database=os.getenv("DB_NAME", "db_monitoring_tdc_pln"),
        cursorclass=DictCursor,
        connect_timeout=2
    )


def fetch_user_by_nid(username_nid: str) -> Optional[Dict[str, Any]]:
    """
    [Layer Model: UserModel JOIN PegawaiModel JOIN JabatanModel]
    Mencari akun berdasarkan NID langsung di database aktif (Neon PostgreSQL di produksi).
    Tidak ada lagi fallback ke daftar akun seed di kode: akun yang dibuat di database
    sekarang benar-benar bisa login, dan akun yang tidak ada di database tidak bisa login.
    """
    normalized_nid = username_nid.strip().upper()
    from sqlalchemy import func
    from config.database import SessionLocal, ensure_tables_and_seed
    from models import User, Pegawai

    try:
        ensure_tables_and_seed()
        db = SessionLocal()
        try:
            user = (
                db.query(User)
                .join(Pegawai, User.id_pegawai == Pegawai.id_pegawai)
                .filter(func.upper(User.username_nid) == normalized_nid)
                .first()
            )
            if not user:
                return None
            peg = user.pegawai
            jab = peg.jabatan if peg else None
            record = {
                "id_user": user.id_user,
                "id_pegawai": user.id_pegawai,
                "username_nid": user.username_nid,
                "password_hash": user.password_hash,
                "role": user.role,
                "is_active": user.is_active,
                "nama_lengkap": peg.nama_lengkap if peg else user.username_nid,
                "email_korporat": peg.email_korporat if peg else None,
                "unit_kerja": peg.unit_kerja if peg else None,
                "id_jabatan": jab.id_jabatan if jab else None,
                "kode_jabatan": jab.kode_jabatan if jab else None,
                "nama_jabatan": jab.nama_jabatan if jab else None,
            }
            return record
        finally:
            db.close()
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "status": "error",
                "error_code": "DATABASE_UNAVAILABLE",
                "message": "Database sedang tidak dapat dihubungi. Silakan coba lagi beberapa saat.",
            }
        ) from exc


def mark_last_login(id_user: int) -> None:
    """Mencatat waktu login terakhir (best-effort, tidak menggagalkan login)."""
    try:
        from datetime import datetime as _dt
        from config.database import SessionLocal
        from models import User
        db = SessionLocal()
        try:
            u = db.query(User).filter(User.id_user == int(id_user)).first()
            if u:
                u.last_login = _dt.now()
                db.commit()
        finally:
            db.close()
    except Exception:
        pass


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Memverifikasi password input terhadap hash Bcrypt di database."""
    try:
        return bcrypt.checkpw(plain_password.encode("utf-8"), password_hash.encode("utf-8"))
    except Exception:
        return False


def hash_password(plain_password: str) -> str:
    """Meng-hash password baru menggunakan Bcrypt (cost factor 12)."""
    return bcrypt.hashpw(plain_password.encode("utf-8"), bcrypt.gensalt(12)).decode("utf-8")


def create_access_token(user_record: Dict[str, Any]) -> str:
    """Membuat JWT Token yang memuat identitas pegawai, role (4 aktor), dan kode jabatan."""
    now = datetime.now(timezone.utc)
    role = user_record["role"]
    role_meta = ROLE_ROUTING_AND_PERMISSIONS.get(role, ROLE_ROUTING_AND_PERMISSIONS["viewer"])

    payload = {
        "sub": str(user_record["username_nid"]),
        "id_user": user_record["id_user"],
        "id_pegawai": user_record["id_pegawai"],
        "nid": user_record["username_nid"],
        "nama_lengkap": user_record["nama_lengkap"],
        "email_korporat": user_record["email_korporat"],
        "unit_kerja": user_record["unit_kerja"],
        "kode_jabatan": user_record["kode_jabatan"],
        "nama_jabatan": user_record["nama_jabatan"],
        "role": role,
        "target_view": role_meta["target_view"],
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(hours=JWT_EXPIRE_HOURS)).timestamp())
    }
    return jwt.encode(payload, get_jwt_secret(), algorithm=JWT_ALGORITHM)


def decode_access_token(token: str) -> Dict[str, Any]:
    """Mendekode dan memvalidasi masa berlaku JWT Token."""
    return jwt.decode(token, get_jwt_secret(), algorithms=[JWT_ALGORITHM])
