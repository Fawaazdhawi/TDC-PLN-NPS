"""
Service Autentikasi, Verifikasi Password Bcrypt, JWT Token, & Pemetaan RBAC 4 Aktor
PIC: Ahmad Dafa Salam (Dafa) — Day 1 (Sprint Selasa–Jumat)
Referensi Diagram: diagram_aset/mvc_1_auth_login.png (View -> Controller -> Model)
"""

import os
from datetime import datetime, timedelta, timezone
from typing import Optional, Dict, Any
import bcrypt
import jwt
import pymysql
from pymysql.cursors import DictCursor

# Konfigurasi JWT
JWT_SECRET_KEY = os.getenv(
    "JWT_SECRET_KEY",
    "pln-nps-divisi-tdc-enterprise-jwt-secret-key-2026-mvc-secure"
)
JWT_ALGORITHM = "HS256"
JWT_EXPIRE_HOURS = int(os.getenv("JWT_EXPIRE_HOURS", "12"))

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

# ==============================================================================
# DATA SEEDER CADANGAN (SINKRON 100% DENGAN database_schema.sql)
# Dipakai otomatis jika service MySQL lokal belum dinyalakan saat pengembangan/testing
# ==============================================================================
FALLBACK_SEED_USERS: Dict[str, Dict[str, Any]] = {
    "8810001A": {
        "id_user": 1,
        "id_pegawai": 1,
        "username_nid": "8810001A",
        "password_hash": DEFAULT_BCRYPT_HASH,
        "role": "admin",
        "is_active": 1,
        "nama_lengkap": "Risanto Wibowo",
        "email_korporat": "risanto.wibowo@plnnusantarapower.co.id",
        "unit_kerja": "Divisi TDC Pusat",
        "id_jabatan": 1,
        "kode_jabatan": "JBT-TDC-01",
        "nama_jabatan": "Senior Officer Administrasi Sistem TDC"
    },
    "9210002B": {
        "id_user": 2,
        "id_pegawai": 2,
        "username_nid": "9210002B",
        "password_hash": DEFAULT_BCRYPT_HASH,
        "role": "staff",
        "is_active": 1,
        "nama_lengkap": "Sekar Ayu Ningrum",
        "email_korporat": "sekar.ayu@plnnusantarapower.co.id",
        "unit_kerja": "Divisi TDC Pusat",
        "id_jabatan": 2,
        "kode_jabatan": "JBT-TDC-02",
        "nama_jabatan": "Officer Operasional Pelatihan & Sertifikasi"
    },
    "8510003C": {
        "id_user": 3,
        "id_pegawai": 3,
        "username_nid": "8510003C",
        "password_hash": DEFAULT_BCRYPT_HASH,
        "role": "manajemen",
        "is_active": 1,
        "nama_lengkap": "Hendra Kusuma (Manajemen)",
        "email_korporat": "hendra.kusuma@plnnusantarapower.co.id",
        "unit_kerja": "Manajemen TDC",
        "id_jabatan": 3,
        "kode_jabatan": "JBT-MGT-01",
        "nama_jabatan": "Manajer Perencanaan & Pengembangan Kompetensi"
    },
    "9510004D": {
        "id_user": 4,
        "id_pegawai": 4,
        "username_nid": "9510004D",
        "password_hash": DEFAULT_BCRYPT_HASH,
        "role": "viewer",
        "is_active": 1,
        "nama_lengkap": "Budi Santoso",
        "email_korporat": "budi.santoso@plnnusantarapower.co.id",
        "unit_kerja": "Unit Pembangkitan Gresik",
        "id_jabatan": 4,
        "kode_jabatan": "JBT-KIT-01",
        "nama_jabatan": "Teknisi Pemeliharaan Turbin & Generator"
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
    Mencari data akun berdasarkan NID di MySQL 8.0.
    Jika MySQL lokal belum aktif, otomatis menggunakan data seeder standar.
    """
    normalized_nid = username_nid.strip().upper()
    try:
        conn = get_mysql_connection()
        with conn:
            with conn.cursor() as cur:
                sql = """
                    SELECT
                        u.id_user,
                        u.id_pegawai,
                        u.username_nid,
                        u.password_hash,
                        u.role,
                        u.is_active,
                        p.nama_lengkap,
                        p.email_korporat,
                        p.unit_kerja,
                        j.id_jabatan,
                        j.kode_jabatan,
                        j.nama_jabatan
                    FROM users u
                    INNER JOIN pegawai p ON u.id_pegawai = p.id_pegawai
                    INNER JOIN kode_jabatan j ON p.id_jabatan = j.id_jabatan
                    WHERE UPPER(u.username_nid) = %s
                    LIMIT 1
                """
                cur.execute(sql, (normalized_nid,))
                row = cur.fetchone()
                if row:
                    # Update waktu last_login
                    cur.execute("UPDATE users SET last_login = NOW() WHERE id_user = %s", (row["id_user"],))
                    conn.commit()
                return row
    except Exception:
        # Fallback ke seeder jika MySQL belum dinyalakan di laptop lokal
        return FALLBACK_SEED_USERS.get(normalized_nid)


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
    return jwt.encode(payload, JWT_SECRET_KEY, algorithm=JWT_ALGORITHM)


def decode_access_token(token: str) -> Dict[str, Any]:
    """Mendekode dan memvalidasi masa berlaku JWT Token."""
    return jwt.decode(token, JWT_SECRET_KEY, algorithms=[JWT_ALGORITHM])
