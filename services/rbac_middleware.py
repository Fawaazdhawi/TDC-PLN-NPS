"""
Middleware & Dependency Guard RBAC 4 Role Aktor (Admin, Staff, Manajemen, Viewer)
PIC: Ahmad Dafa Salam (Dafa) — Day 1 (Sprint Selasa–Jumat)
Referensi Diagram: diagram_aset/mvc_1_auth_login.png & Use Case Diagram 4 Aktor
"""

import hmac
import os
import threading
import time
from typing import List, Dict, Any, Callable, Optional, Tuple
from urllib.parse import urlparse
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
import jwt

from services.auth_service import (
    decode_access_token,
    is_token_jti_revoked,
    password_version,
    ROLE_ROUTING_AND_PERMISSIONS,
    RESERVASI_ROLE_LABELS,
    resolve_reservasi_access,
)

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


def _enrich_reservasi_claims(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Memastikan klaim dual-role Manajemen TDC selalu sinkron dengan database."""
    try:
        from config.database import SessionLocal
        db = SessionLocal()
        try:
            id_u = int(payload.get("id_user") or payload.get("user_id") or 0)
            nid = str(payload.get("nid") or payload.get("username") or payload.get("sub") or "")
            mon_role = str(payload.get("role") or "viewer")
            acc = resolve_reservasi_access(db, id_u, nid, mon_role)
            payload.update(acc)
            r_role = acc["reservasi_role"]
            payload["is_admin"] = (r_role == "admin")
            payload["user_type"] = 1 if r_role in ("admin", "staff") else 2
            payload["group"] = acc["reservasi_label"]
        finally:
            db.close()
    except Exception:
        r_role = payload.get("reservasi_role") or payload.get("role") or "viewer"
        payload.setdefault("reservasi_role", r_role)
        payload.setdefault("reservasi_label", RESERVASI_ROLE_LABELS.get(r_role, "Pengguna / Pegawai"))
        payload.setdefault("can_approve_reservasi", r_role in ("admin", "staff"))
        payload.setdefault("can_manage_master", r_role == "admin")
        payload.setdefault("can_access_dashboard", r_role in ("admin", "staff", "manajemen"))
        payload["is_admin"] = (r_role == "admin")
        payload["user_type"] = 1 if r_role in ("admin", "staff") else 2
        payload["group"] = payload.get("reservasi_label", "Pengguna / Pegawai")
    return payload


_CSRF_SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS", "TRACE"})


def _extract_auth_source(
    request: Request,
    credentials: Optional[HTTPAuthorizationCredentials] = None,
) -> Tuple[Optional[str], str]:
    """Mengembalikan (token, auth_source) dimana auth_source adalah 'bearer', 'cookie', atau 'none'."""
    if credentials and credentials.credentials:
        return credentials.credentials, "bearer"
    auth_hdr = request.headers.get("Authorization", "")
    if auth_hdr.lower().startswith("bearer "):
        tok = auth_hdr.split(" ", 1)[1].strip()
        if tok:
            return tok, "bearer"
    cookie_tok = request.cookies.get("access_token")
    if cookie_tok and cookie_tok.strip():
        return cookie_tok.strip(), "cookie"
    return None, "none"


def _enforce_cookie_csrf(request: Request) -> None:
    """
    Mencegah Cross-Site Request Forgery saat request mutating menggunakan cookie HttpOnly `access_token`
    tanpa header Bearer eksplisit. Wajib cocok X-CSRF-Token == cookie pln_csrf_token (plus cek Origin jika ada).
    """
    if request.method.upper() in _CSRF_SAFE_METHODS:
        return
    cookie_csrf = (request.cookies.get("pln_csrf_token") or "").strip()
    header_csrf = (request.headers.get("X-CSRF-Token") or request.headers.get("X-XSRF-Token") or "").strip()
    if not cookie_csrf or not header_csrf or not hmac.compare_digest(cookie_csrf, header_csrf):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "status": "error",
                "error_code": "CSRF_VALIDATION_FAILED",
                "message": "Validasi keamanan CSRF gagal. Muat ulang halaman lalu coba kembali.",
            },
        )
    origin = (request.headers.get("Origin") or "").strip()
    if origin and origin.lower() != "null":
        req_host = (request.headers.get("Host") or request.url.netloc or "").split(":")[0].lower()
        orig_host = (urlparse(origin).hostname or "").lower()
        if req_host and orig_host and orig_host != req_host:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail={
                    "status": "error",
                    "error_code": "CSRF_ORIGIN_MISMATCH",
                    "message": "Origin permintaan tidak diizinkan.",
                },
            )


def get_current_user(
    request: Request,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security_scheme),
) -> Dict[str, Any]:
    """
    Memvalidasi header Authorization: Bearer <token> ATAU cookie HttpOnly `access_token`
    (dengan validasi CSRF double-submit + Origin untuk request mutasi via cookie).
    """
    tok, auth_source = _extract_auth_source(request, credentials)
    if not tok:
        raise _unauthorized("Silakan login terlebih dahulu untuk mengakses data ini.")

    try:
        payload = decode_access_token(tok)
    except jwt.ExpiredSignatureError:
        raise _unauthorized("Sesi login telah berakhir (token expired). Silakan login kembali.")
    except jwt.InvalidTokenError:
        raise _unauthorized("Token autentikasi tidak valid. Silakan login kembali.")

    if is_token_jti_revoked(payload.get("jti")):
        raise _unauthorized("Sesi login telah diakhiri (logout). Silakan login kembali.")

    if auth_source == "cookie":
        _enforce_cookie_csrf(request)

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
        payload["monitoring_role"] = live_role
        payload["target_view"] = ROLE_ROUTING_AND_PERMISSIONS.get(live_role, {}).get("target_view", payload.get("target_view"))

    role = payload.get("role", "viewer")
    if role not in ROLE_ROUTING_AND_PERMISSIONS:
        raise _unauthorized("Role pada token tidak dikenal. Silakan login kembali.")
    payload["permissions"] = ROLE_ROUTING_AND_PERMISSIONS[role]
    return _enrich_reservasi_claims(payload)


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


# ==============================================================================
# DEPENDENCY SSO MANAJEMEN TDC (Cookie `access_token` atau Bearer Header)
# ==============================================================================
def _extract_tdc_token(
    request: Request,
    credentials: Optional[HTTPAuthorizationCredentials] = None,
) -> Optional[str]:
    tok, _ = _extract_auth_source(request, credentials)
    return tok


def get_tdc_user_optional(
    request: Request,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security_scheme),
) -> Optional[Dict[str, Any]]:
    """Membaca sesi SSO dari header Bearer ATAU cookie HttpOnly `access_token` tanpa melempar 401."""
    tok, auth_source = _extract_auth_source(request, credentials)
    if not tok:
        return None
    try:
        payload = decode_access_token(tok)
        if is_token_jti_revoked(payload.get("jti")):
            return None
        if auth_source == "cookie":
            _enforce_cookie_csrf(request)
        live = _live_account(payload)
        if live is not None:
            live_role, live_active, live_pv = live
            if not live_active:
                return None
            if payload.get("pv") and live_pv and payload.get("pv") != live_pv:
                return None
            payload["role"] = live_role
            payload["monitoring_role"] = live_role
        payload = _enrich_reservasi_claims(payload)
        payload["user_id"] = int(payload.get("id_user") or payload.get("user_id") or 0)
        payload["username"] = payload.get("nid") or payload.get("username") or payload.get("sub")
        payload["fullname"] = payload.get("nama_lengkap") or payload.get("fullname") or payload["username"]
        payload["email"] = payload.get("email_korporat") or payload.get("email") or ""
        return payload
    except HTTPException:
        raise
    except Exception:
        return None


def require_tdc_auth(
    user: Optional[Dict[str, Any]] = Depends(get_tdc_user_optional),
) -> Dict[str, Any]:
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"status": False, "message": "Silakan login SSO terlebih dahulu untuk mengakses fitur ini."},
        )
    return user


def require_reservasi_operator(
    user: Dict[str, Any] = Depends(require_tdc_auth),
) -> Dict[str, Any]:
    """Mengizinkan Admin TDC & Staff Operator TDC melakukan Approval/Reject & kelola Agenda."""
    if user.get("reservasi_role") not in ("admin", "staff") and not user.get("can_approve_reservasi"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "status": False,
                "message": "Akses ditolak: Hanya Admin TDC atau Staff Operator Reservasi yang dapat memproses aksi ini.",
            },
        )
    return user


def require_reservasi_admin(
    user: Dict[str, Any] = Depends(require_tdc_auth),
) -> Dict[str, Any]:
    """Eksklusif Admin Manajemen TDC (Master Ruangan, Slideshow, Settings/SMTP, Users, Backup)."""
    if user.get("reservasi_role") != "admin" and not user.get("can_manage_master"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "status": False,
                "message": "Akses ditolak: Fitur pengaturan & master sistem hanya dapat diakses Administrator TDC.",
            },
        )
    return user


def require_reservasi_analytics(
    user: Dict[str, Any] = Depends(require_tdc_auth),
) -> Dict[str, Any]:
    """Mengizinkan Admin, Staff, & Manajemen melihat Control Room / kalender analitik `/dashboard`."""
    if user.get("reservasi_role") not in ("admin", "staff", "manajemen") and not user.get("can_access_dashboard"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "status": False,
                "message": "Akses ditolak: Akun Viewer hanya dapat mengakses portal booking publik.",
            },
        )
    return user
