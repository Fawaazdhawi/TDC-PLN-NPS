"""
Middleware & Dependency Guard RBAC 4 Role Aktor (Admin, Staff, Manajemen, Viewer)
PIC: Ahmad Dafa Salam (Dafa) — Day 1 (Sprint Selasa–Jumat)
Referensi Diagram: diagram_aset/mvc_1_auth_login.png & Use Case Diagram 4 Aktor
"""

import os
import threading
import time
from typing import List, Dict, Any, Callable, Optional, Tuple
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
import jwt

from services.auth_service import decode_access_token, password_version, ROLE_ROUTING_AND_PERMISSIONS

security_scheme = HTTPBearer(auto_error=False)


def _unauthorized(message: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail={
            "status": "error",
            "message": message,
            "mvc_trace": {
                "controller": "RoleMiddleware",
                "loop_back_view": "LoginView",
                "action": "REDIRECT_TO_LOGIN"
            }
        },
        headers={"WWW-Authenticate": "Bearer"},
    )


def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security_scheme),
) -> Dict[str, Any]:
    """
    Memvalidasi header Authorization: Bearer <token>.
    Request TANPA token kini DITOLAK (401). Dahulu request tanpa token otomatis dianggap
    'admin' dan header X-User-Role bisa diisi bebas oleh siapa pun — celah itu sudah ditutup.
    Role SELALU diambil dari isi token JWT yang ditandatangani server.
    """
    if credentials is None or not credentials.credentials:
        raise _unauthorized("Silakan login terlebih dahulu untuk mengakses data ini.")

    try:
        payload = decode_access_token(credentials.credentials)
    except jwt.ExpiredSignatureError:
        raise _unauthorized("Sesi login telah berakhir (token expired). Silakan login kembali.")
    except jwt.InvalidTokenError:
        raise _unauthorized("Token autentikasi tidak valid. Silakan login kembali.")

    # FASE 3: role & status akun dicek ulang ke database (di-cache singkat per instance).
    # Perubahan role / penonaktifan akun / reset password kini berlaku dalam hitungan detik,
    # tidak lagi menunggu token 12 jam kedaluwarsa.
    live = _live_account(payload)
    if live is not None:
        live_role, live_active, live_pv = live
        if not live_active:
            raise _unauthorized("Akun Anda sedang dinonaktifkan. Silakan hubungi Admin TDC.")
        if payload.get("pv") and live_pv and payload.get("pv") != live_pv:
            raise _unauthorized("Password akun telah diganti. Silakan login kembali.")
        payload["role"] = live_role
        payload["target_view"] = ROLE_ROUTING_AND_PERMISSIONS.get(live_role, {}).get("target_view", payload.get("target_view"))

    role = payload.get("role", "viewer")
    if role not in ROLE_ROUTING_AND_PERMISSIONS:
        raise _unauthorized("Role pada token tidak dikenal. Silakan login kembali.")
    payload["permissions"] = ROLE_ROUTING_AND_PERMISSIONS[role]
    return payload


_LIVE_CACHE: Dict[int, Tuple[float, str, bool, str]] = {}
_LIVE_LOCK = threading.Lock()
LIVE_CACHE_SECONDS = float(os.getenv("ACCOUNT_CACHE_SECONDS", "20"))


def invalidate_account_cache(id_user: Optional[int] = None) -> None:
    with _LIVE_LOCK:
        if id_user is None:
            _LIVE_CACHE.clear()
        else:
            _LIVE_CACHE.pop(int(id_user), None)


def _live_account(payload: Dict[str, Any]) -> Optional[Tuple[str, bool, str]]:
    """(role, aktif, versi_password) terkini dari tabel users. None bila DB tak terjangkau (token tetap dipakai)."""
    try:
        id_user = int(payload.get("id_user"))
    except (TypeError, ValueError):
        return None
    now = time.monotonic()
    with _LIVE_LOCK:
        hit = _LIVE_CACHE.get(id_user)
        if hit and hit[0] > now:
            return hit[1], hit[2], hit[3]
    try:
        from config.database import SessionLocal, init_database
        from models import User
        init_database()
        db = SessionLocal()
        try:
            row = db.query(User.role, User.is_active, User.password_hash).filter(User.id_user == id_user).first()
        finally:
            db.close()
    except Exception:
        return None
    if row is None:
        raise _unauthorized("Akun tidak ditemukan. Silakan login kembali.")
    val = (str(row[0]), bool(row[1]), password_version(row[2]))
    with _LIVE_LOCK:
        _LIVE_CACHE[id_user] = (now + LIVE_CACHE_SECONDS, *val)
    return val


def require_roles(allowed_roles: List[str], feature_name: str = "fitur ini") -> Callable:
    """
    Factory dependency untuk membatasi endpoint hanya bagi daftar role tertentu.
    Contoh: require_roles(['admin'], 'Kelola Kode Jabatan')
    """
    def role_checker(current_user: Dict[str, Any] = Depends(get_current_user)) -> Dict[str, Any]:
        user_role = current_user.get("role")
        if user_role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail={
                    "status": "forbidden",
                    "message": (
                        f"Akses ditolak: Role '{user_role}' tidak memiliki izin untuk mengakses {feature_name}. "
                        f"Hanya role {allowed_roles} yang diizinkan."
                    ),
                    "mvc_trace": {
                        "controller": "RoleMiddleware",
                        "current_role": user_role,
                        "required_roles": allowed_roles,
                        "loop_back_view": current_user.get("target_view", "LoginView")
                    }
                }
            )
        return current_user
    return role_checker


# ==============================================================================
# GUARD SIAP PAKAI UNTUK CONTROLLER DAFA & THEO
# ==============================================================================

# 1. Eksklusif Admin TDC (Untuk CRUD Kode Jabatan & Kelola User sesuai arahan Mas Risanto)
require_admin = require_roles(["admin"], "Manajemen Kode Jabatan / Kelola Akun User")

# 2. Operasional TDC (Admin & Staff TDC: CRUD Pegawai, Sertifikasi, Perpanjangan, Bulk Import, Email)
require_admin_or_staff = require_roles(["admin", "staff"], "Operasional Data Pelatihan & Sertifikasi TDC")

# 3. Akses Dashboard Eksekutif Manajemen (Manajemen, Admin, & Staff)
require_manajemen_access = require_roles(
    ["admin", "manajemen", "staff"],
    "Executive Dashboard Manajemen (Bar/Oval Chart)"
)

# 4. Semua Aktor Terautentikasi (Admin, Staff, Manajemen, Viewer)
require_any_authenticated = require_roles(
    ["admin", "staff", "manajemen", "viewer"],
    "Halaman Monitoring TDC"
)


def assert_viewer_self_access(current_user: Dict[str, Any], target_id_pegawai: int) -> None:
    """
    Memastikan jika user yang login adalah 'viewer' (Pegawai biasa),
    ia hanya boleh melihat/mengunduh sertifikat miliknya sendiri (id_pegawai miliknya).
    """
    if current_user.get("role") == "viewer" and int(current_user.get("id_pegawai", -1)) != int(target_id_pegawai):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "status": "forbidden",
                "message": "Akses ditolak: Sebagai Viewer (Pegawai), Anda hanya dapat mengakses data sertifikasi milik Anda sendiri.",
                "mvc_trace": {
                    "controller": "RoleMiddleware.assert_viewer_self_access",
                    "loop_back_view": "ViewerProfileView"
                }
            }
        )


# 5. Pembaca laporan & export (Admin, Staff, Manajemen)
require_report_access = require_roles(
    ["admin", "staff", "manajemen"],
    "Export Laporan Rekapitulasi"
)


def is_viewer(current_user: Dict[str, Any]) -> bool:
    return current_user.get("role") == "viewer"
