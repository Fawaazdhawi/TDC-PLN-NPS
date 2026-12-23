# ============================================================================
# KATEGORI        : BACKEND CORE [LOCKED] - AUTENTIKASI, JWT & RATE LIMIT LOGIN
# FUNGSI          : Verifikasi Bcrypt, kebijakan kata sandi, penerbitan & dekode
#                   JWT dengan JTI revocation via StateBackend, proteksi lockout
#                   rate limit login, dan resolusi hak akses dual-portal TDC.
# CARI            : [CARI: autentikasi JWT, JTI revoke, login rate limit, policy password, bcrypt, dual-role]
# TITIK UBAH UTAMA: resolve_reservasi_access, fetch_user_by_nid, validate_password_policy, create_access_token, check_login_rate_limit, revoke_token_jti
# ============================================================================

"""
Service Autentikasi, Verifikasi Password Bcrypt, JWT Token, & Pemetaan RBAC 4 Aktor
PIC: Ahmad Dafa Salam (Dafa) — Day 1 (Sprint Selasa–Jumat)
Referensi Diagram: diagram_aset/mvc_1_auth_login.png (View -> Controller -> Model)
"""

import hashlib
import logging
import os
import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional, Dict, Any
import bcrypt
import jwt
from fastapi import HTTPException, status

from config.settings import is_strict_env, settings

logger = logging.getLogger("tdc.auth")

# ==============================================================================
# KONFIGURASI KEAMANAN (WAJIB DARI ENVIRONMENT DI STAGING / PRODUKSI)
# ==============================================================================
def is_production() -> bool:
    """True di deployment strict (APP_ENV=staging|production atau VERCEL_ENV=production)."""
    return is_strict_env()


JWT_ALGORITHM = "HS256"
JWT_EXPIRE_HOURS = settings.jwt_expire_hours
_EPHEMERAL_DEV_SECRET = secrets.token_urlsafe(48)


def get_jwt_secret() -> str:
    """
    JWT secret WAJIB diambil dari env JWT_SECRET_KEY (min. 32 karakter) di staging/produksi.
    Secret bawaan yang dulu tertulis di kode sudah dihapus karena siapa pun yang membaca repo
    bisa memalsukan token admin. Di laptop pengembang tanpa env, dipakai secret acak per proses.
    """
    secret = settings.jwt_secret_key
    if secret:
        if is_strict_env() and len(secret) < 32:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail={"status": "error", "error_code": "WEAK_JWT_SECRET",
                        "message": "Konfigurasi server belum aman: JWT_SECRET_KEY minimal 32 karakter."}
            )
        return secret
    if is_strict_env():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"status": "error", "error_code": "JWT_SECRET_NOT_SET",
                    "message": "Konfigurasi server belum lengkap: environment variable JWT_SECRET_KEY belum di-set."}
        )
    return _EPHEMERAL_DEV_SECRET


# Hash bcrypt riil untuk password default 'pln12345'
DEFAULT_BCRYPT_HASH = "$2b$12$gDPbjRc5CzPThL1s4zourOM9jrkqM1pTkpfI/o8nmd8PAl.VKY5DO"

RESERVASI_ROLE_LABELS: Dict[str, str] = {
    "admin": "Administrator TDC",
    "staff": "Staff Operator TDC",
    "manajemen": "Manajemen (Read-Only)",
    "viewer": "Pengguna / Pegawai",
}


def resolve_reservasi_access(
    db,
    id_user: int,
    username_nid: str,
    monitoring_role: str,
) -> Dict[str, Any]:
    """
    Memetakan hak akses Portal Manajemen TDC dari `reservasi.portal_user_access`.
    Jika belum ada entri eksplisit, fallback aman mengikuti role Monitoring (`monitoring_role`).
    """
    r_role = monitoring_role if monitoring_role in RESERVASI_ROLE_LABELS else "viewer"
    catatan = "Default sinkron dari role Monitoring"
    try:
        from models.tdc_reservasi import PortalUserAccess

        acc = (
            db.query(PortalUserAccess)
            .filter(
                (PortalUserAccess.id_user == int(id_user))
                | (PortalUserAccess.username_nid == (username_nid or "").strip().upper())
            )
            .first()
        )
        if acc and acc.reservasi_role in RESERVASI_ROLE_LABELS:
            r_role = acc.reservasi_role
            if acc.can_approve_reservasi is None:
                can_approve = r_role in ("admin", "staff")
            else:
                can_approve = bool(acc.can_approve_reservasi)
            if acc.can_manage_master is None:
                can_master = r_role == "admin"
            else:
                can_master = bool(acc.can_manage_master)
            catatan = acc.catatan_skenario or catatan
        else:
            can_approve = r_role in ("admin", "staff")
            can_master = r_role == "admin"
    except Exception:
        can_approve = r_role in ("admin", "staff")
        can_master = r_role == "admin"

    return {
        "reservasi_role": r_role,
        "reservasi_label": RESERVASI_ROLE_LABELS.get(r_role, "Pengguna / Pegawai"),
        "can_approve_reservasi": can_approve,
        "can_manage_master": can_master,
        "can_access_dashboard": r_role in ("admin", "staff", "manajemen"),
        "catatan_skenario": catatan,
    }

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
    },
    "viewer_all": {
        "role_label": "Viewer Sertifikat (Baca Semua)",
        "target_view": "ViewerAllView",
        "can_manage_kode_jabatan": False,
        "can_manage_users": False,
        "can_manage_master_sertifikasi": False,
        "can_crud_pegawai": False,
        "can_crud_sertifikasi_pelatihan": False,
        "can_renew_sertifikasi": False,
        "can_bulk_import_excel": False,
        "can_trigger_email_reminder": False,
        "can_view_executive_chart": False,
        "can_view_all_certificates": True,
        "hide_detail_table_by_default": False,
        "sidebar_menus": [
            "profil_saya", "sertifikasi", "pelatihan", "pegawai"
        ]
    }
}

def fetch_user_by_nid(username_nid: str) -> Optional[Dict[str, Any]]:
    """
    [Layer Model: UserModel JOIN PegawaiModel JOIN JabatanModel]
    Mencari akun berdasarkan NID langsung di database aktif (Neon PostgreSQL di produksi).
    Tidak ada lagi fallback ke daftar akun seed di kode: akun yang dibuat di database
    sekarang benar-benar bisa login, dan akun yang tidak ada di database tidak bisa login.
    """
    normalized_nid = username_nid.strip().upper()
    normalized_email = username_nid.strip().lower()
    from sqlalchemy.orm import joinedload
    from config.database import SessionLocal, ensure_tables_and_seed
    from models import User, Pegawai

    try:
        ensure_tables_and_seed()
        db = SessionLocal()
        try:
            user = (
                db.query(User)
                .join(Pegawai, User.id_pegawai == Pegawai.id_pegawai)
                .options(joinedload(User.pegawai).joinedload(Pegawai.jabatan))
                .filter(
                    User.deleted_at.is_(None),
                    (User.username_nid == normalized_nid)
                    | (Pegawai.email_korporat == normalized_email),
                )
                .first()
            )
            if not user:
                return None
            peg = user.pegawai
            jab = peg.jabatan if peg else None
            r_access = resolve_reservasi_access(db, user.id_user, user.username_nid, user.role)
            record = {
                "id_user": user.id_user,
                "user_id": user.id_user,
                "id_pegawai": user.id_pegawai,
                "username_nid": user.username_nid,
                "password_hash": user.password_hash,
                "role": user.role,
                "monitoring_role": user.role,
                "reservasi_role": r_access["reservasi_role"],
                "reservasi_label": r_access["reservasi_label"],
                "can_approve_reservasi": r_access["can_approve_reservasi"],
                "can_manage_master": r_access["can_manage_master"],
                "can_access_dashboard": r_access["can_access_dashboard"],
                "catatan_skenario": r_access["catatan_skenario"],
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
        from config.timeutil import now_utc_naive
        from config.database import SessionLocal
        from models import User
        db = SessionLocal()
        try:
            u = db.query(User).filter(User.id_user == int(id_user)).first()
            if u:
                u.last_login = now_utc_naive()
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


def verify_dummy_password(plain_password: str) -> None:
    """Menyamakan waktu respons saat NID tidak ditemukan (mencegah timing side-channel)."""
    try:
        bcrypt.checkpw((plain_password or "x").encode("utf-8"), DEFAULT_BCRYPT_HASH.encode("utf-8"))
    except Exception:
        pass


WEAK_COMMON_PASSWORDS = frozenset({
    "pln12345",
    "pln123456",
    "123456",
    "12345678",
    "123456789",
    "password",
    "password123",
    "qwerty123",
    "admin123",
    "admin1234",
})


def is_weak_password(plain_password: str) -> bool:
    return (plain_password or "").strip().lower() in WEAK_COMMON_PASSWORDS


def validate_password_policy(plain_password: str, min_length: int = 8) -> Optional[str]:
    """Validator kata sandi tunggal di seluruh endpoint akun & Copilot (minimal 8 char & anti-weak)."""
    pwd = (plain_password or "").strip()
    if len(pwd) < min_length:
        return f"Kata sandi minimal {min_length} karakter."
    if is_weak_password(pwd):
        return "Kata sandi terlalu lemah atau merupakan kata sandi bawaan/umum."
    return None


def hash_password(plain_password: str) -> str:
    """Meng-hash password baru menggunakan Bcrypt (cost factor 12)."""
    return bcrypt.hashpw(plain_password.encode("utf-8"), bcrypt.gensalt(12)).decode("utf-8")


def create_access_token(user_record: Dict[str, Any]) -> str:
    """Membuat JWT Token yang memuat identitas pegawai, role (4 aktor), jti pencabutan, dan kode jabatan."""
    now = datetime.now(timezone.utc)
    role = user_record["role"]
    role_meta = ROLE_ROUTING_AND_PERMISSIONS.get(role, ROLE_ROUTING_AND_PERMISSIONS["viewer"])

    r_role = user_record.get("reservasi_role") or role
    can_approve = bool(user_record.get("can_approve_reservasi", r_role in ("admin", "staff")))
    can_master = bool(user_record.get("can_manage_master", r_role == "admin"))
    can_dash = bool(user_record.get("can_access_dashboard", r_role in ("admin", "staff", "manajemen")))

    payload = {
        "jti": secrets.token_urlsafe(16),
        "sub": str(user_record["username_nid"]),
        "id_user": user_record["id_user"],
        "user_id": user_record["id_user"],
        "id_pegawai": user_record["id_pegawai"],
        "nid": user_record["username_nid"],
        "username": user_record["username_nid"],
        "nama_lengkap": user_record["nama_lengkap"],
        "fullname": user_record["nama_lengkap"],
        "email_korporat": user_record["email_korporat"],
        "email": user_record["email_korporat"],
        "unit_kerja": user_record["unit_kerja"],
        "kode_jabatan": user_record["kode_jabatan"],
        "nama_jabatan": user_record["nama_jabatan"],
        "role": role,
        "monitoring_role": role,
        "reservasi_role": r_role,
        "reservasi_label": user_record.get("reservasi_label") or RESERVASI_ROLE_LABELS.get(r_role, "Pengguna / Pegawai"),
        "can_approve_reservasi": can_approve,
        "can_manage_master": can_master,
        "can_access_dashboard": can_dash,
        "is_admin": (r_role == "admin"),
        "user_type": 1 if r_role in ("admin", "staff") else 2,
        "group": RESERVASI_ROLE_LABELS.get(r_role, "Pengguna / Pegawai"),
        "target_view": role_meta["target_view"],
        # Versi password: token otomatis tidak berlaku lagi setelah password diganti/direset.
        "pv": password_version(user_record.get("password_hash", "")),
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(hours=settings.jwt_expire_hours)).timestamp())
    }
    return jwt.encode(payload, get_jwt_secret(), algorithm=JWT_ALGORITHM)


def password_version(password_hash: str) -> str:
    """Sidik pendek dari hash password (bukan hash itu sendiri) untuk mencabut sesi lama."""
    return hashlib.sha256((password_hash or "").encode("utf-8")).hexdigest()[:12]


# ==============================================================================
# RATE LIMIT LOGIN (lintas instance serverless — disimpan di tabel login_attempt)
# ==============================================================================
LOGIN_MAX_FAILS_PER_NID = settings.login_max_fails_per_nid
LOGIN_MAX_FAILS_PER_IP = settings.login_max_fails_per_ip
LOGIN_WINDOW_MINUTES = settings.login_window_minutes


def _normalize_lockout_key(identifier: str) -> str:
    """Normalisasi kunci lockout agar konsisten pada pencatatan & pemeriksaan (maks 30 char)."""
    clean = (identifier or "").strip().upper()
    if len(clean) <= 30:
        return clean
    return "H:" + hashlib.sha256(clean.encode("utf-8")).hexdigest()[:28]


def check_login_rate_limit(nid: str, ip: Optional[str]) -> None:
    """Menolak (429) bila terlalu banyak percobaan gagal untuk NID/IP yang sama dalam jendela lockout."""
    from sqlalchemy import func
    from config.database import SessionLocal, init_database
    from config.timeutil import now_utc_naive
    from models import LoginAttempt
    lock_key = _normalize_lockout_key(nid)
    win_mins = settings.login_window_minutes
    max_nid = settings.login_max_fails_per_nid
    max_ip = settings.login_max_fails_per_ip
    try:
        init_database()
        db = SessionLocal()
        try:
            since = now_utc_naive() - timedelta(minutes=win_mins)
            fails_nid = db.query(func.count(LoginAttempt.id_attempt)).filter(
                LoginAttempt.nid == lock_key, LoginAttempt.sukses == 0, LoginAttempt.waktu >= since).scalar() or 0
            fails_ip = 0
            if ip:
                fails_ip = db.query(func.count(LoginAttempt.id_attempt)).filter(
                    LoginAttempt.ip == ip, LoginAttempt.sukses == 0, LoginAttempt.waktu >= since).scalar() or 0
        finally:
            db.close()
    except Exception:
        return  # rate limit bersifat pelindung tambahan; DB bermasalah ditangani di langkah login berikutnya
    if fails_nid >= max_nid or fails_ip >= max_ip:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail={"status": "error", "error_code": "TOO_MANY_ATTEMPTS",
                    "message": f"Terlalu banyak percobaan login gagal. Coba lagi dalam {win_mins} menit."},
            headers={"Retry-After": str(win_mins * 60)},
        )


# Mencatat setiap percobaan login berhasil/gagal ke LoginAttempt untuk evaluasi lockout
def record_login_attempt(nid: str, ip: Optional[str], sukses: bool) -> None:
    from config.database import SessionLocal
    from config.timeutil import now_utc_naive
    from models import LoginAttempt
    lock_key = _normalize_lockout_key(nid)
    try:
        db = SessionLocal()
        try:
            db.add(LoginAttempt(nid=lock_key, ip=(ip or None), sukses=1 if sukses else 0, waktu=now_utc_naive()))
            if sukses:
                # Login sukses menghapus hitungan gagal NID tsb & membersihkan catatan > 1 hari (tabel tetap kecil)
                db.query(LoginAttempt).filter(LoginAttempt.nid == lock_key, LoginAttempt.sukses == 0) \
                    .delete(synchronize_session=False)
                db.query(LoginAttempt).filter(LoginAttempt.waktu < now_utc_naive() - timedelta(days=1)) \
                    .delete(synchronize_session=False)
            db.commit()
        finally:
            db.close()
    except Exception as exc:  # pragma: no cover
        logger.warning("Gagal mencatat percobaan login: %r", exc)


def decode_access_token(token: str) -> Dict[str, Any]:
    """Mendekode dan memvalidasi masa berlaku JWT Token."""
    return jwt.decode(token, get_jwt_secret(), algorithms=[JWT_ALGORITHM])


def revoke_token_jti(jti: Optional[str], exp_ts: Optional[int] = None) -> None:
    """Mencabut JWT secara instan lintas worker / instance serverless pada saat Logout."""
    clean_jti = (jti or "").strip()
    if not clean_jti:
        return
    try:
        from services.state_backend import get_state_backend

        now_ts = int(datetime.now(timezone.utc).timestamp())
        ttl = max(60, int(exp_ts) - now_ts) if exp_ts else (settings.jwt_expire_hours * 3600)
        get_state_backend().set_json(
            f"revoked_jti:{clean_jti}",
            {"revoked_at": now_ts},
            ttl_seconds=ttl,
        )
    except Exception:
        pass


# Memeriksa apakah JTI token JWT sudah dicabut melalui StateBackend lintas worker
def is_token_jti_revoked(jti: Optional[str]) -> bool:
    clean_jti = (jti or "").strip()
    if not clean_jti:
        return False
    try:
        from services.state_backend import get_state_backend

        return get_state_backend().get_json(f"revoked_jti:{clean_jti}") is not None
    except Exception:
        return False
