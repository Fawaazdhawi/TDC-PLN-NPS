# ============================================================================
# KATEGORI        : BACKEND CONTROLLER - AUTENTIKASI SSO & RBAC
# FUNGSI          : Endpoint login dual-portal (Bearer + HttpOnly Cookie), logout
#                   POST-only + revokasi JTI, status sesi, registrasi, & ganti password.
# CARI            : [CARI: login SSO, logout CSRF, revokasi JTI, ganti password, registered-accounts, RBAC matrix]
# TITIK UBAH UTAMA: _authenticate_core, login, tdc_login, tdc_logout_api, get_session_status, change_my_password, get_registered_accounts
# ============================================================================

"""
Controller Autentikasi Login & Routing 4 Aktor (Admin, Staff, Manajemen, Viewer)
PIC: Ahmad Dafa Salam (Dafa) — Day 1 (Sprint Selasa–Jumat)
Referensi Diagram: diagram_aset/mvc_1_auth_login.png (View -> Controller -> Model)
"""

import os
import secrets
from typing import Dict, Any, Optional
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field

from config.settings import is_strict_env, settings
from services.auth_service import (
    fetch_user_by_nid,
    verify_password,
    verify_dummy_password,
    is_weak_password,
    validate_password_policy,
    hash_password,
    create_access_token,
    decode_access_token,
    revoke_token_jti,
    mark_last_login,
    is_production,
    check_login_rate_limit,
    record_login_attempt,
    DEFAULT_BCRYPT_HASH,
    ROLE_ROUTING_AND_PERMISSIONS,
    RESERVASI_ROLE_LABELS,
)
from services.rbac_middleware import (
    get_current_user,
    require_admin,
    require_tdc_auth,
    get_tdc_user_optional,
    invalidate_account_cache,
    _enforce_cookie_csrf,
    _extract_auth_source,
)
from services.audit_service import record_audit, _client_ip
from services.nid_utils import is_placeholder_email, is_synthetic_nid
from services.state_backend import get_state_backend

router = APIRouter(prefix="/api/auth", tags=["1. Auth & RBAC 4 Aktor (Dafa - Day 1)"])
tdc_auth_router = APIRouter(tags=["1B. SSO Portal Manajemen TDC"])


class LoginRequest(BaseModel):
    username_nid: Optional[str] = Field(default="", description="Nomor Induk Pegawai (NID) PLN NPS")
    username: Optional[str] = Field(default="", description="Alias username/NID SSO")
    nid: Optional[str] = Field(default="", description="Alias NID SSO")
    password: str = Field(default="", description="Password akun pengguna")
    remember: bool = Field(default=True, description="Remember cookie SSO")
    set_cookie: bool = Field(default=False, description="Set HttpOnly auth cookies (untuk sesi browser)")


def _is_https_request(request: Optional[Request]) -> bool:
    if request is None:
        return is_production()
    xf_proto = (request.headers.get("x-forwarded-proto") or "").split(",")[0].strip().lower()
    if xf_proto == "https":
        return True
    return str(request.url.scheme).lower() == "https"


def _cookie_path() -> str:
    return settings.app_root_path or "/"


def _set_auth_cookies(
    request: Optional[Request],
    response: Response,
    access_token: str,
    max_age: Optional[int] = None,
) -> str:
    effective_max_age = int(max_age) if max_age is not None else (settings.jwt_expire_hours * 3600)
    secure_flag = _is_https_request(request)
    csrf_tok = secrets.token_urlsafe(32)
    c_path = _cookie_path()
    response.set_cookie(
        key="access_token",
        value=access_token,
        max_age=effective_max_age,
        httponly=True,
        samesite="lax",
        secure=secure_flag,
        path=c_path,
    )
    response.set_cookie(
        key="pln_csrf_token",
        value=csrf_tok,
        max_age=effective_max_age,
        httponly=False,
        samesite="lax",
        secure=secure_flag,
        path=c_path,
    )
    return csrf_tok


def _revoke_request_token(request: Optional[Request]) -> Optional[Dict[str, Any]]:
    if request is None:
        return None
    tok = None
    auth_hdr = request.headers.get("Authorization", "")
    if auth_hdr.lower().startswith("bearer "):
        tok = auth_hdr.split(" ", 1)[1].strip()
    if not tok:
        tok = (request.cookies.get("access_token") or "").strip()
    if not tok:
        return None
    try:
        payload = decode_access_token(tok)
        revoke_token_jti(payload.get("jti"), payload.get("exp"))
        uid = payload.get("id_user") or payload.get("user_id")
        if uid:
            invalidate_account_cache(int(uid))
        return payload
    except Exception:
        return None


# Pipeline autentikasi inti: rate limit, verifikasi bcrypt, blokir password bawaan di env strict, & cookie/JWT
def _authenticate_core(
    payload: LoginRequest,
    request: Request,
    response: Response,
    strict_http: bool = True,
    set_cookies: bool = False,
) -> Dict[str, Any]:
    nid_clean = (payload.username_nid or payload.nid or payload.username or "").strip()
    pwd_clean = payload.password or ""

    def _fail(http_code: int, error_code: str, msg: str, field: str = "username") -> Dict[str, Any]:
        if strict_http:
            raise HTTPException(
                status_code=http_code,
                detail={
                    "status": "error",
                    "error_code": error_code,
                    "message": msg,
                    "mvc_trace": {"view_origin": "LoginView", "controller": "AuthController.login", "loop_back_view": "LoginView"},
                },
            )
        return {"status": False, "message": msg, "data": {field: msg}}

    if not nid_clean or not pwd_clean:
        return _fail(status.HTTP_400_BAD_REQUEST, "EMPTY_CREDENTIALS", "NID Pegawai dan Password wajib diisi!", "password" if nid_clean else "username")

    client_ip = _client_ip(request)
    check_login_rate_limit(nid_clean, client_ip)
    if is_synthetic_nid(nid_clean):
        verify_dummy_password(pwd_clean)
        record_login_attempt(nid_clean, client_ip, False)
        record_audit(
            "LOGIN_DITOLAK_NON_NID",
            "Auth",
            nid_clean[:40],
            "Login ditolak: pegawai tanpa NID resmi tidak dapat memiliki akun login",
            {"nid": nid_clean[:30]},
            request=request,
        )
        return _fail(
            status.HTTP_403_FORBIDDEN,
            "NON_NID_LOGIN_BLOCKED",
            "Pegawai tanpa NID resmi (NON-NID) tidak dapat login. Daftarkan NID resmi terlebih dahulu melalui Admin TDC.",
        )
    user_record = fetch_user_by_nid(nid_clean)
    if user_record and is_synthetic_nid(user_record.get("username_nid")):
        verify_dummy_password(pwd_clean)
        record_login_attempt(nid_clean, client_ip, False)
        return _fail(
            status.HTTP_403_FORBIDDEN,
            "NON_NID_LOGIN_BLOCKED",
            "Pegawai tanpa NID resmi (NON-NID) tidak dapat login. Daftarkan NID resmi terlebih dahulu melalui Admin TDC.",
        )

    if not user_record:
        verify_dummy_password(pwd_clean)
        record_login_attempt(nid_clean, client_ip, False)
        record_audit("LOGIN_GAGAL", "Auth", nid_clean[:40], "Percobaan login gagal (kredensial tidak valid)", {"nid": nid_clean[:30]}, request=request)
        return _fail(status.HTTP_401_UNAUTHORIZED, "INVALID_CREDENTIALS", "NID atau password salah. Silakan periksa kembali.")

    pwd_valid = verify_password(pwd_clean, user_record["password_hash"])
    if not pwd_valid or not user_record.get("is_active", 1):
        record_login_attempt(nid_clean, client_ip, False)
        record_audit("LOGIN_GAGAL", "Auth", user_record["username_nid"], "Percobaan login gagal (password salah atau akun nonaktif)", user_record, request=request)
        return _fail(status.HTTP_401_UNAUTHORIZED, "INVALID_CREDENTIALS", "NID atau password salah. Silakan periksa kembali.")

    if is_strict_env() and (
        user_record.get("password_hash") == DEFAULT_BCRYPT_HASH or pwd_clean == "pln12345"
    ):
        return _fail(
            status.HTTP_403_FORBIDDEN,
            "DEFAULT_PASSWORD_BLOCKED",
            "Akun ini masih memakai password bawaan publik. Admin TDC perlu mengganti password akun ini terlebih dahulu.",
        )

    access_token = create_access_token(user_record)
    mark_last_login(user_record["id_user"])
    record_login_attempt(nid_clean, client_ip, True)
    role = user_record["role"]
    r_role = user_record.get("reservasi_role") or role
    record_audit("LOGIN_SUKSES", "Auth", user_record["username_nid"], f"Login berhasil ({role}/{r_role})", user_record, request=request)
    role_meta = ROLE_ROUTING_AND_PERMISSIONS.get(role, ROLE_ROUTING_AND_PERMISSIONS["viewer"])

    csrf_tok = ""
    if set_cookies:
        csrf_tok = _set_auth_cookies(
            request,
            response,
            access_token,
            max_age=settings.jwt_expire_hours * 3600,
        )

    raw_em = user_record.get("email_korporat") or ""
    clean_em = "" if is_placeholder_email(raw_em) else raw_em
    unified_user = {
        "id_user": user_record["id_user"],
        "user_id": user_record["id_user"],
        "id_pegawai": user_record["id_pegawai"],
        "nid": user_record["username_nid"],
        "username": user_record["username_nid"],
        "nama_lengkap": user_record["nama_lengkap"],
        "fullname": user_record["nama_lengkap"],
        "email_korporat": clean_em,
        "email": clean_em,
        "unit_kerja": user_record["unit_kerja"],
        "kode_jabatan": user_record["kode_jabatan"],
        "nama_jabatan": user_record["nama_jabatan"],
        "role": role,
        "monitoring_role": role,
        "role_label": role_meta["role_label"],
        "reservasi_role": r_role,
        "reservasi_label": user_record.get("reservasi_label") or RESERVASI_ROLE_LABELS.get(r_role, "Pengguna / Pegawai"),
        "can_approve_reservasi": bool(user_record.get("can_approve_reservasi", r_role in ("admin", "staff"))),
        "can_manage_master": bool(user_record.get("can_manage_master", r_role == "admin")),
        "can_access_dashboard": bool(user_record.get("can_access_dashboard", r_role in ("admin", "staff", "manajemen"))),
        "catatan_skenario": user_record.get("catatan_skenario", ""),
        "group": user_record.get("reservasi_label") or RESERVASI_ROLE_LABELS.get(r_role, "Pengguna / Pegawai"),
        "user_type": 1 if r_role in ("admin", "staff") else 2,
        "is_admin": (r_role == "admin"),
        "is_active": user_record.get("is_active", 1),
    }

    login_role_text = role_meta["role_label"] if strict_http else unified_user["reservasi_label"]
    body: Dict[str, Any] = {
        "status": "success" if strict_http else True,
        "message": f"Login berhasil sebagai {login_role_text}.",
        "user": unified_user,
        "data": unified_user,
        "routing": {
            "target_view": role_meta["target_view"],
            "hide_detail_table_by_default": role_meta["hide_detail_table_by_default"],
            "sidebar_menus": role_meta["sidebar_menus"],
            "permissions": role_meta,
        },
        "mvc_trace": {
            "view_origin": "LoginView",
            "controller": "AuthController.login",
            "model_queried": "UserModel JOIN PegawaiModel JOIN PortalUserAccess",
            "next_view": role_meta["target_view"],
        },
    }
    if not set_cookies:
        body["access_token"] = access_token
        body["token_type"] = "Bearer"
    else:
        body["csrf_token"] = csrf_tok
    return body


@router.post("/login", summary="Login Pengguna & Routing Otomatis 4 Aktor (MVC 1)")
def login(payload: LoginRequest, request: Request, response: Response) -> Dict[str, Any]:
    use_cookie = bool(payload.set_cookie or request.query_params.get("set_cookie") == "1")
    return _authenticate_core(payload, request, response, strict_http=True, set_cookies=use_cookie)


@tdc_auth_router.post("/auth/login", summary="Login SSO Portal Manajemen TDC")
def tdc_login(payload: LoginRequest, request: Request, response: Response) -> Dict[str, Any]:
    return _authenticate_core(payload, request, response, strict_http=False, set_cookies=True)


# Logout POST-only dengan validasi CSRF cookie dan pencabutan JTI token ke StateBackend
@router.post("/logout", summary="Logout API SSO & Cabut JWT")
@tdc_auth_router.post("/auth/logout", summary="Logout API SSO")
@tdc_auth_router.post("/logout", summary="Logout SSO")
def tdc_logout_api(request: Request, response: Response) -> Dict[str, Any]:
    _, auth_source = _extract_auth_source(request)
    if auth_source == "cookie":
        _enforce_cookie_csrf(request)
    revoked_payload = _revoke_request_token(request)
    if revoked_payload:
        record_audit(
            "LOGOUT",
            "Auth",
            revoked_payload.get("nid") or revoked_payload.get("sub"),
            "Logout sesi SSO & pencabutan JWT",
            revoked_payload,
            request=request,
        )
    c_path = _cookie_path()
    response.delete_cookie(key="access_token", path=c_path)
    response.delete_cookie(key="pln_csrf_token", path=c_path)
    return {"status": True, "message": "Berhasil logout SSO"}


# Cek status autentikasi sesi aktif (mengembalikan 200 beserta flag direktori akun & token CSRF)
@router.get("/session", summary="Status Sesi SSO Saat Ini (HttpOnly Cookie / Bearer Safe, Selalu 200)")
@tdc_auth_router.get("/auth/session", summary="Status Sesi SSO Portal Manajemen TDC")
def get_session_status(
    request: Request,
    response: Response,
    current_user: Optional[Dict[str, Any]] = Depends(get_tdc_user_optional),
) -> Dict[str, Any]:
    response.headers["Cache-Control"] = "no-store"
    allow_dir = bool((not is_strict_env()) or settings.allow_public_account_directory)
    if not current_user:
        return {
            "status": True,
            "authenticated": False,
            "user": None,
            "data": None,
            "allow_public_account_directory": allow_dir,
        }
    csrf_tok = (request.cookies.get("pln_csrf_token") or "").strip()
    if not csrf_tok:
        csrf_tok = secrets.token_urlsafe(32)
        response.set_cookie(
            key="pln_csrf_token",
            value=csrf_tok,
            max_age=settings.jwt_expire_hours * 3600,
            httponly=False,
            samesite="lax",
            secure=_is_https_request(request),
            path=_cookie_path(),
        )
    return {
        "status": True,
        "authenticated": True,
        "csrf_token": csrf_tok,
        "user": {
            **current_user,
            "email_korporat": "" if is_placeholder_email(current_user.get("email_korporat")) else (current_user.get("email_korporat") or ""),
            "email": "" if is_placeholder_email(current_user.get("email")) else (current_user.get("email") or ""),
        },
        "data": {
            **current_user,
            "email_korporat": "" if is_placeholder_email(current_user.get("email_korporat")) else (current_user.get("email_korporat") or ""),
            "email": "" if is_placeholder_email(current_user.get("email")) else (current_user.get("email") or ""),
        },
        "allow_public_account_directory": allow_dir,
    }


@router.get("/me", summary="Cek Profil Sesi Aktif & Hak Akses Dual-Portal")
def get_my_session(current_user: Dict[str, Any] = Depends(require_tdc_auth)) -> Dict[str, Any]:
    """Mengembalikan data pegawai yang sedang login beserta hak akses Monitoring & Manajemen TDC."""
    return {
        "status": "success",
        "user": current_user,
        "data": current_user,
        "mvc_trace": {
            "controller": "AuthController.get_my_session",
            "active_view": current_user.get("target_view"),
        },
    }


class RegisterRequest(BaseModel):
    nid: Optional[str] = ""
    username: Optional[str] = ""
    fullname: str = Field(..., description="Nama lengkap pegawai")
    email: str = Field(..., description="Alamat email pegawai")
    password: str = Field(..., description="Kata sandi minimal 6 karakter")


@tdc_auth_router.post("/auth/register", summary="Registrasi Mandiri Pegawai SSO (Viewer)")
def register_account(payload: RegisterRequest, request: Request, response: Response) -> Dict[str, Any]:
    if not settings.allow_public_registration:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "status": False,
                "error_code": "REGISTRATION_DISABLED",
                "message": "Registrasi mandiri dinonaktifkan. Hubungi Admin TDC untuk aktivasi akun.",
            },
        )

    ip = _client_ip(request) or "127.0.0.1"
    ok, _, _ = get_state_backend().check_and_increment_rate_limit(
        f"rl:register:{ip}", limit=15, window_seconds=300
    )
    if not ok:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail={
                "status": False,
                "error_code": "TOO_MANY_ATTEMPTS",
                "message": "Terlalu banyak percobaan registrasi dari alamat IP ini. Coba lagi nanti.",
            },
        )

    from sqlalchemy import func
    from config.database import SessionLocal, ensure_tables_and_seed
    from models import User, Pegawai, KodeJabatan
    from models.tdc_reservasi import PortalUserAccess

    uname = (payload.nid or payload.username or "").strip().upper()
    fullname = (payload.fullname or "").strip()
    email_clean = (payload.email or "").strip()
    pwd = (payload.password or "").strip()

    if not uname or len(uname) < 4 or not uname.replace("_", "").replace("-", "").isalnum():
        return {"status": False, "message": "NID/Username minimal 4 karakter alfanumerik tanpa spasi."}
    if uname == "ADMIN":
        return {"status": False, "message": "Username 'ADMIN' tidak dapat didaftarkan."}
    if is_synthetic_nid(uname):
        return {"status": False, "message": "Akun dengan NID sintetis (NON-NID) tidak dapat didaftarkan."}
    if not fullname:
        return {"status": False, "message": "Nama lengkap wajib diisi."}
    if not email_clean or "@" not in email_clean or "." not in email_clean:
        return {"status": False, "message": "Format alamat email tidak valid."}
    if is_placeholder_email(email_clean):
        return {"status": False, "message": "Email placeholder (.invalid) tidak dapat digunakan untuk pendaftaran akun."}
    pwd_err = validate_password_policy(pwd)
    if pwd_err:
        return {"status": False, "message": pwd_err}

    ensure_tables_and_seed()
    from sqlalchemy.exc import IntegrityError
    db = SessionLocal()
    try:
        if db.query(User).filter(func.upper(User.username_nid) == uname).first():
            return {"status": False, "message": f"NID/Username '{uname}' sudah terdaftar."}
        if db.query(Pegawai).filter(func.upper(Pegawai.email_korporat) == email_clean.upper()).first():
            return {"status": False, "message": f"Email '{email_clean}' sudah terdaftar."}

        peg = db.query(Pegawai).filter(func.upper(Pegawai.nid) == uname).first()
        if peg:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail={
                    "status": False,
                    "error_code": "ACCOUNT_REQUIRES_ADMIN_ACTIVATION",
                    "message": "NID pegawai sudah terdaftar di data kepegawaian. Aktivasi akun wajib melalui Admin TDC.",
                },
            )

        j_default = db.query(KodeJabatan).order_by(KodeJabatan.id_jabatan.asc()).first()
        if not j_default:
            j_default = KodeJabatan(
                kode_jabatan="JBT-UMUM-01",
                nama_jabatan="Pegawai / Pengguna Layanan TDC",
                divisi_unit="Unit Layanan Terpadu",
                level_struktural="Staf",
            )
            db.add(j_default)
            db.flush()
        peg = Pegawai(
            nid=uname,
            nama_lengkap=fullname,
            id_jabatan=j_default.id_jabatan,
            email_korporat=email_clean,
            unit_kerja="Pengguna Layanan TDC",
            status_aktif=1,
        )
        db.add(peg)
        db.flush()

        p_hash = hash_password(pwd)
        new_user = User(id_pegawai=peg.id_pegawai, username_nid=uname, password_hash=p_hash, role="viewer", is_active=1)
        db.add(new_user)
        db.flush()

        db.add(PortalUserAccess(
            id_user=new_user.id_user,
            username_nid=uname,
            reservasi_role="viewer",
            can_approve_reservasi=0,
            can_manage_master=0,
            catatan_skenario="Self-Registration SSO",
        ))
        record_audit(
            "REGISTER_AKUN",
            "Akun",
            uname,
            f"Registrasi mandiri SSO viewer untuk '{fullname}'",
            {"id_user": new_user.id_user, "nid": uname, "nama": fullname, "role": "viewer"},
            request=request,
            db=db,
        )
        db.commit()
    except IntegrityError:
        db.rollback()
        return {"status": False, "message": f"NID/Username '{uname}' atau email '{email_clean}' sudah terdaftar."}
    finally:
        db.close()

    user_record = fetch_user_by_nid(uname)
    access_token = create_access_token(user_record)
    csrf_tok = _set_auth_cookies(request, response, access_token, max_age=settings.jwt_expire_hours * 3600)
    return {
        "status": True,
        "message": f"Akun '{fullname}' berhasil didaftarkan (SSO Terpadu).",
        "csrf_token": csrf_tok,
        "data": {
            "user_id": user_record["id_user"],
            "id_user": user_record["id_user"],
            "nid": uname,
            "username": uname,
            "email": email_clean,
            "fullname": fullname,
            "role": "viewer",
            "reservasi_role": "viewer",
            "can_approve_reservasi": False,
            "can_manage_master": False,
            "can_access_dashboard": False,
            "is_admin": False,
            "user_type": 2,
            "group": "Pengguna / Pegawai",
        },
    }


class AccountRequestPayload(BaseModel):
    nid: Optional[str] = ""
    username: Optional[str] = ""
    fullname: str = Field(..., description="Nama lengkap pegawai")
    email: str = Field(..., description="Alamat email pegawai")
    unit_kerja: Optional[str] = Field(default="", description="Unit kerja pegawai")
    password: str = Field(..., description="Kata sandi minimal 8 karakter")


_GENERIC_ACCOUNT_REQUEST_MSG = (
    "Permintaan akun telah diterima. Jika data valid dan belum terdaftar, "
    "Admin TDC akan meninjau pengajuan Anda sebelum akun dapat digunakan."
)


@tdc_auth_router.post("/auth/request-account", summary="Ajukan Permintaan Pembuatan Akun Baru (Menunggu Persetujuan Admin)")
def request_account(payload: AccountRequestPayload, request: Request) -> Dict[str, Any]:
    """Mengajukan permintaan pembuatan akun baru yang masuk ke antrean persetujuan Admin."""
    ip = _client_ip(request) or "127.0.0.1"
    ok, _, _ = get_state_backend().check_and_increment_rate_limit(
        f"rl:req_acct:{ip}", limit=10, window_seconds=300
    )
    if not ok:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail={
                "status": False,
                "error_code": "TOO_MANY_ATTEMPTS",
                "message": "Terlalu banyak pengajuan akun dari alamat IP ini. Coba lagi nanti.",
            },
        )

    from sqlalchemy import func
    from config.database import SessionLocal
    from models import AccountRequest, User

    uname = (payload.nid or payload.username or "").strip().upper()
    fullname = (payload.fullname or "").strip()
    email_clean = (payload.email or "").strip()
    unit_clean = (payload.unit_kerja or "").strip()
    pwd = (payload.password or "").strip()

    if not uname or len(uname) < 4 or len(uname) > 30 or not uname.replace("_", "").replace("-", "").isalnum():
        return {"status": False, "message": "NID/Username harus 4–30 karakter alfanumerik tanpa spasi."}
    if uname == "ADMIN":
        return {"status": False, "message": "Username 'ADMIN' tidak dapat diajukan."}
    if is_synthetic_nid(uname):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "status": False,
                "error_code": "NON_NID_ACCOUNT_BLOCKED",
                "message": "Pegawai tanpa NID resmi (NON-NID) tidak dapat mengajukan pembuatan akun login.",
            },
        )
    if not fullname:
        return {"status": False, "message": "Nama lengkap wajib diisi."}
    if not email_clean or "@" not in email_clean or "." not in email_clean:
        return {"status": False, "message": "Format alamat email tidak valid."}
    if is_placeholder_email(email_clean):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "status": False,
                "error_code": "INVALID_PLACEHOLDER_EMAIL",
                "message": "Email placeholder (.invalid) tidak dapat digunakan untuk pengajuan akun.",
            },
        )
    pwd_err = validate_password_policy(pwd)
    if pwd_err:
        return {"status": False, "message": pwd_err}

    db = SessionLocal()
    try:
        already_exists = (
            db.query(User.id_user)
            .filter(func.upper(User.username_nid) == uname, User.deleted_at.is_(None))
            .first()
            is not None
            or db.query(AccountRequest.id)
            .filter(func.upper(AccountRequest.nid) == uname, AccountRequest.status == "pending")
            .first()
            is not None
            or db.query(AccountRequest.id)
            .filter(func.lower(AccountRequest.email) == email_clean.lower(), AccountRequest.status == "pending")
            .first()
            is not None
        )
        if already_exists:
            return {"status": True, "message": _GENERIC_ACCOUNT_REQUEST_MSG}

        req_row = AccountRequest(
            nid=uname,
            fullname=fullname,
            email=email_clean,
            unit_kerja=unit_clean or None,
            password_hash=hash_password(pwd),
            requested_role="viewer",
            status="pending",
        )
        db.add(req_row)
        db.flush()
        record_audit(
            "REQUEST_AKUN",
            "AccountRequest",
            uname,
            f"Pengajuan akun baru oleh '{fullname}' ({email_clean}) menunggu persetujuan Admin",
            {"request_id": req_row.id, "nid": uname, "email": email_clean},
            request=request,
            db=db,
        )
        db.commit()
    finally:
        db.close()

    return {
        "status": True,
        "message": _GENERIC_ACCOUNT_REQUEST_MSG,
    }


class ChangePasswordRequest(BaseModel):
    password_lama: Optional[str] = Field(default=None, description="Password saat ini (Monitoring)")
    password_baru: Optional[str] = Field(default=None, description="Password baru min 8/6 char (Monitoring)")
    current_password: Optional[str] = Field(default=None, description="Alias password saat ini (TDC)")
    new_password: Optional[str] = Field(default=None, description="Alias password baru (TDC)")
    confirm_password: Optional[str] = Field(default=None, description="Konfirmasi password baru (TDC)")


@router.post("/change-password", summary="Ganti Password Akun Sendiri")
@tdc_auth_router.post("/auth/change-password", summary="Alias Ganti Password SSO")
def change_my_password(
    payload: ChangePasswordRequest,
    request: Request,
    response: Response,
    current_user: Dict[str, Any] = Depends(require_tdc_auth),
) -> Dict[str, Any]:
    """Mengganti password akun yang sedang login (mendukung Monitoring & Manajemen TDC) + cabut JTI segera."""
    from config.database import SessionLocal
    from models import User

    old_pwd = (payload.password_lama if payload.password_lama is not None else payload.current_password) or ""
    new_pwd = (payload.password_baru if payload.password_baru is not None else payload.new_password) or ""

    if not old_pwd:
        raise HTTPException(status_code=400, detail={"status": "error", "error_code": "EMPTY_PASSWORD", "message": "Password lama wajib diisi."})
    if payload.confirm_password is not None and new_pwd != payload.confirm_password:
        raise HTTPException(status_code=400, detail={"status": "error", "error_code": "PASSWORD_MISMATCH", "message": "Konfirmasi kata sandi baru tidak cocok."})
    pwd_err = validate_password_policy(new_pwd)
    if pwd_err:
        code = "PASSWORD_TOO_SHORT" if len(new_pwd.strip()) < 8 else "WEAK_PASSWORD"
        http_code = 422 if code == "PASSWORD_TOO_SHORT" else 400
        raise HTTPException(status_code=http_code, detail={"status": "error", "error_code": code, "message": pwd_err})
    if new_pwd == old_pwd:
        raise HTTPException(status_code=400, detail={"status": "error", "error_code": "WEAK_PASSWORD",
                            "message": "Password baru tidak boleh sama dengan password lama."})
    db = SessionLocal()
    try:
        user = db.query(User).filter(User.id_user == int(current_user["id_user"]), User.deleted_at.is_(None)).first()
        if not user or not verify_password(old_pwd, user.password_hash):
            raise HTTPException(status_code=401, detail={"status": "error", "error_code": "INVALID_PASSWORD",
                                "message": "Password lama salah."})
        user.password_hash = hash_password(new_pwd)
        record_audit("GANTI_PASSWORD", "Akun", user.username_nid, "Mengganti password akun sendiri", current_user, request, db=db)
        db.commit()
        invalidate_account_cache(user.id_user)
    finally:
        db.close()
    revoke_token_jti(current_user.get("jti"), current_user.get("exp"))
    _revoke_request_token(request)
    c_path = _cookie_path()
    response.delete_cookie(key="access_token", path=c_path)
    response.delete_cookie(key="pln_csrf_token", path=c_path)
    return {"status": "success", "message": "Password berhasil diganti. Silakan login kembali dengan password baru."}


class ProfileChangeRequestCreate(BaseModel):
    requested_email: Optional[str] = Field(default=None, description="Email baru (pribadi/korporat)")
    requested_nama: Optional[str] = Field(default=None, description="Nama lengkap baru")
    requested_nid: Optional[str] = Field(default=None, description="NID / username baru")
    alasan: Optional[str] = Field(default=None, description="Alasan pengajuan perubahan profil (opsional)")


@router.get("/profile-change-requests/my", summary="Lihat Profil & Riwayat Pengajuan Perubahan Profil Saya")
@tdc_auth_router.get("/auth/profile-change-requests/my", summary="Alias Lihat Pengajuan Perubahan Profil Saya")
def get_my_profile_change_requests(
    current_user: Dict[str, Any] = Depends(require_tdc_auth),
) -> Dict[str, Any]:
    """Mengembalikan data profil terkini dan riwayat pengajuan ubah profil milik user aktif (semua role)."""
    from config.database import SessionLocal
    from models import Pegawai, ProfileChangeRequest, User

    db = SessionLocal()
    try:
        user = db.query(User).filter(User.id_user == int(current_user["id_user"]), User.deleted_at.is_(None)).first()
        if not user:
            raise HTTPException(status_code=404, detail="Akun pengguna tidak ditemukan.")
        peg = db.query(Pegawai).filter(Pegawai.id_pegawai == user.id_pegawai, Pegawai.deleted_at.is_(None)).first()
        raw_em = (peg.email_korporat if peg else "") or ""
        profile = {
            "id_user": user.id_user,
            "id_pegawai": user.id_pegawai,
            "nid": user.username_nid,
            "nama_lengkap": peg.nama_lengkap if peg else user.username_nid,
            "email": "" if is_placeholder_email(raw_em) else raw_em,
            "unit_kerja": peg.unit_kerja if peg else "Divisi TDC",
            "role": user.role,
        }
        reqs = (
            db.query(ProfileChangeRequest)
            .filter(ProfileChangeRequest.id_user == user.id_user)
            .order_by(ProfileChangeRequest.created_at.desc(), ProfileChangeRequest.id.desc())
            .limit(20)
            .all()
        )
        return {
            "status": True,
            "profile": profile,
            "has_pending": any(r.status == "pending" for r in reqs),
            "data": [r.to_dict() for r in reqs],
        }
    finally:
        db.close()


@router.post("/profile-change-requests", summary="Ajukan Perubahan Profil Mandiri (Menunggu Persetujuan Admin)")
@tdc_auth_router.post("/auth/profile-change-requests", summary="Alias Ajukan Perubahan Profil Mandiri")
def submit_profile_change_request(
    payload: ProfileChangeRequestCreate,
    request: Request,
    current_user: Dict[str, Any] = Depends(require_tdc_auth),
) -> Dict[str, Any]:
    """
    Semua role (viewer, viewer_all, manajemen, staff, admin) dapat mengajukan perubahan
    email pribadi/korporat, nama lengkap, atau NID/username sendiri. Perubahan baru berlaku
    setelah disetujui Admin TDC.
    """
    import re as _re
    from sqlalchemy import func
    from config.database import SessionLocal
    from models import Pegawai, ProfileChangeRequest, User
    from services.nid_utils import validate_person_name
    from services.reservasi.realtime import broadcast_event

    db = SessionLocal()
    try:
        user = db.query(User).filter(User.id_user == int(current_user["id_user"]), User.deleted_at.is_(None)).first()
        if not user:
            raise HTTPException(status_code=404, detail="Akun pengguna tidak ditemukan.")
        peg = db.query(Pegawai).filter(Pegawai.id_pegawai == user.id_pegawai, Pegawai.deleted_at.is_(None)).first()
        if not peg:
            raise HTTPException(status_code=404, detail="Data pegawai terkait tidak ditemukan.")

        cur_nid = (user.username_nid or peg.nid or "").strip().upper()
        cur_nama = _re.sub(r"\s+", " ", (peg.nama_lengkap or "").strip())
        cur_email_raw = (peg.email_korporat or "").strip().lower()
        cur_email_disp = "" if is_placeholder_email(cur_email_raw) else cur_email_raw

        req_email: Optional[str] = None
        if payload.requested_email is not None:
            em = payload.requested_email.strip().lower()
            if em and em != cur_email_disp:
                if is_placeholder_email(em):
                    raise HTTPException(status_code=400, detail="Email placeholder (.invalid) tidak dapat digunakan.")
                if not _re.match(r"^[\w.+-]+@[\w.-]+\.\w+$", em):
                    raise HTTPException(status_code=400, detail="Format alamat email tidak valid.")
                dup_em = db.query(Pegawai).filter(
                    func.lower(Pegawai.email_korporat) == em,
                    Pegawai.id_pegawai != peg.id_pegawai,
                    Pegawai.deleted_at.is_(None),
                ).first()
                if dup_em:
                    raise HTTPException(status_code=409, detail=f"Email '{em}' sudah digunakan oleh pegawai/akun lain.")
                req_email = em

        req_nama: Optional[str] = None
        if payload.requested_nama is not None:
            nm = _re.sub(r"\s+", " ", payload.requested_nama.strip())
            if nm and nm != cur_nama:
                clean_nm, nm_err = validate_person_name(
                    nm,
                    nid=cur_nid,
                    allow_hr_disambiguator=True,
                    strict_digits=False,
                )
                if nm_err:
                    raise HTTPException(status_code=400, detail=nm_err)
                req_nama = (clean_nm or nm)[:150]

        req_nid: Optional[str] = None
        if payload.requested_nid is not None:
            nn = payload.requested_nid.strip().upper()
            if nn and nn != cur_nid:
                if len(nn) < 4 or len(nn) > 30 or not _re.fullmatch(r"[A-Z0-9][A-Z0-9._-]{3,29}", nn):
                    raise HTTPException(status_code=400, detail="NID / Username harus 4–30 karakter huruf/angka tanpa spasi.")
                if nn == "ADMIN":
                    raise HTTPException(status_code=400, detail="Username 'ADMIN' tidak dapat diajukan.")
                if is_synthetic_nid(nn):
                    raise HTTPException(status_code=400, detail="NID sintetis (NON-NID) tidak dapat digunakan sebagai username login.")
                dup_u = db.query(User).filter(func.upper(User.username_nid) == nn, User.id_user != user.id_user).first()
                dup_p = db.query(Pegawai).filter(func.upper(Pegawai.nid) == nn, Pegawai.id_pegawai != peg.id_pegawai).first()
                if dup_u or dup_p:
                    raise HTTPException(status_code=409, detail=f"NID / Username '{nn}' sudah digunakan oleh akun/pegawai lain.")
                req_nid = nn

        if not any((req_email, req_nama, req_nid)):
            raise HTTPException(status_code=400, detail="Tidak ada perubahan data (Email, Nama, atau NID) yang diajukan.")

        alasan_clean = (payload.alasan or "").strip()[:500] or None

        existing_pending = (
            db.query(ProfileChangeRequest)
            .filter(ProfileChangeRequest.id_user == user.id_user, ProfileChangeRequest.status == "pending")
            .order_by(ProfileChangeRequest.id.desc())
            .first()
        )
        if existing_pending:
            existing_pending.current_nid = cur_nid
            existing_pending.current_nama = cur_nama
            existing_pending.current_email = cur_email_disp or None
            existing_pending.requested_nid = req_nid
            existing_pending.requested_nama = req_nama
            existing_pending.requested_email = req_email
            existing_pending.alasan = alasan_clean
            req_row = existing_pending
            msg = "Pengajuan perubahan profil Anda berhasil diperbarui dan menunggu persetujuan Admin TDC."
        else:
            req_row = ProfileChangeRequest(
                id_user=user.id_user,
                id_pegawai=peg.id_pegawai,
                current_nid=cur_nid,
                current_nama=cur_nama,
                current_email=cur_email_disp or None,
                requested_nid=req_nid,
                requested_nama=req_nama,
                requested_email=req_email,
                alasan=alasan_clean,
                status="pending",
            )
            db.add(req_row)
            msg = "Pengajuan perubahan profil berhasil dikirim. Menunggu persetujuan Admin TDC."

        db.flush()
        changes_desc = []
        if req_email:
            changes_desc.append(f"Email: '{cur_email_disp or '-'}' → '{req_email}'")
        if req_nama:
            changes_desc.append(f"Nama: '{cur_nama}' → '{req_nama}'")
        if req_nid:
            changes_desc.append(f"NID: '{cur_nid}' → '{req_nid}'")
        record_audit(
            "REQUEST_UBAH_PROFIL",
            "ProfileChangeRequest",
            cur_nid,
            f"Pengajuan ubah profil: {'; '.join(changes_desc)}",
            current_user,
            request=request,
            db=db,
        )
        db.commit()
        db.refresh(req_row)
        broadcast_event("profile_requests_updated", {"user_id": user.id_user, "request_id": req_row.id})
        return {"status": True, "message": msg, "data": req_row.to_dict()}
    finally:
        db.close()


@router.delete("/profile-change-requests/{req_id}", summary="Batalkan Pengajuan Perubahan Profil Saya")
@tdc_auth_router.delete("/auth/profile-change-requests/{req_id}", summary="Alias Batalkan Pengajuan Perubahan Profil Saya")
def cancel_my_profile_change_request(
    req_id: int,
    request: Request,
    current_user: Dict[str, Any] = Depends(require_tdc_auth),
) -> Dict[str, Any]:
    """Membatalkan pengajuan perubahan profil yang masih berstatus Menunggu milik user sendiri."""
    from config.database import SessionLocal
    from models import ProfileChangeRequest
    from services.reservasi.realtime import broadcast_event

    db = SessionLocal()
    try:
        req_row = db.query(ProfileChangeRequest).filter(ProfileChangeRequest.id == req_id).first()
        if not req_row:
            raise HTTPException(status_code=404, detail="Pengajuan perubahan profil tidak ditemukan.")
        if int(req_row.id_user) != int(current_user["id_user"]):
            raise HTTPException(status_code=403, detail="Anda tidak berhak membatalkan pengajuan milik pengguna lain.")
        if req_row.status != "pending":
            raise HTTPException(status_code=400, detail=f"Pengajuan sudah diproses ({req_row.status}).")
        req_row.status = "cancelled"
        record_audit(
            "CANCEL_UBAH_PROFIL",
            "ProfileChangeRequest",
            req_row.current_nid,
            f"Pengguna membatalkan pengajuan ubah profil #{req_row.id}",
            current_user,
            request=request,
            db=db,
        )
        db.commit()
        broadcast_event("profile_requests_updated", {"user_id": req_row.id_user, "request_id": req_row.id})
        return {"status": True, "message": "Pengajuan perubahan profil berhasil dibatalkan."}
    finally:
        db.close()


@router.get("/rbac-matrix", summary="Lihat Matriks Hak Akses 4 Role Aktor (Before vs After UNESA)")
def get_rbac_matrix() -> Dict[str, Any]:
    """Mengembalikan matriks lengkap 4 role aktor untuk kebutuhan UI dinamis & tata kelola RBAC Divisi TDC."""
    return {
        "status": "success",
        "total_actors": 4,
        "actors": ROLE_ROUTING_AND_PERMISSIONS
    }


@router.post("/verify-jabatan-access", summary="Verifikasi Hak Eksklusif Admin untuk Kelola Kode Jabatan")
def verify_kode_jabatan_permission(current_user: Dict[str, Any] = Depends(require_admin)) -> Dict[str, Any]:
    """
    Endpoint guard khusus sesuai tata kelola Divisi TDC:
    Hanya Admin TDC (role == 'admin') yang berhak menambah/mengubah/menghapus Kode Jabatan.
    Jika diakses oleh Staff, Manajemen, atau Viewer, otomatis ditolak (403 Forbidden).
    """
    return {
        "status": "authorized",
        "message": "Akses diizinkan: Anda adalah Admin TDC yang berhak mengelola Master Kode Jabatan.",
        "user_nid": current_user.get("nid"),
        "role": current_user.get("role")
    }


@router.get("/registered-accounts", summary="Daftar Akun Terdaftar untuk Autocomplete Login")
def get_registered_accounts(
    request: Request,
    current_user: Optional[Dict[str, Any]] = Depends(get_tdc_user_optional),
) -> Dict[str, Any]:
    """
    Di produksi (VERCEL_ENV/APP_ENV=production), endpoint daftar akun hanya diizinkan
    untuk Admin terautentikasi (mencegah user & admin enumeration publik) kecuali
    ALLOW_PUBLIC_ACCOUNT_DIRECTORY=1 diaktifkan secara eksplisit.
    Di lingkungan lokal/test tetap tersedia dengan rate-limit per IP.
    """
    if is_strict_env() and not settings.allow_public_account_directory:
        if not current_user or current_user.get("role") != "admin":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail={
                    "status": "error",
                    "error_code": "DIRECTORY_PROTECTED_IN_PRODUCTION",
                    "message": "Direktori akun dinonaktifkan untuk publik di staging/produksi.",
                },
            )
    ip = _client_ip(request) or "127.0.0.1"
    if ip != "testclient":
        ok, _, _ = get_state_backend().check_and_increment_rate_limit(
            f"rl:reg_acc:{ip}", limit=25, window_seconds=60
        )
        if not ok:
            raise HTTPException(status_code=429, detail="Terlalu banyak permintaan direktori akun.")
    from config.database import SessionLocal, ensure_tables_and_seed
    from models import User, Pegawai

    try:
        ensure_tables_and_seed()
        db = SessionLocal()
        try:
            users = (
                db.query(User)
                .join(Pegawai, User.id_pegawai == Pegawai.id_pegawai)
                .filter(User.is_active == 1, User.deleted_at.is_(None), Pegawai.deleted_at.is_(None))
                .order_by(Pegawai.nama_lengkap.asc())
                .all()
            )
            accounts = []
            for u in users:
                peg = u.pegawai
                role_meta = ROLE_ROUTING_AND_PERMISSIONS.get(u.role, {})
                accounts.append({
                    "nid": u.username_nid,
                    "nama": peg.nama_lengkap if peg else u.username_nid,
                    "role": u.role,
                    "role_label": role_meta.get("role_label", u.role),
                    "unit": peg.unit_kerja if (peg and peg.unit_kerja) else "Divisi TDC"
                })
            return {"status": "success", "accounts": accounts}
        finally:
            db.close()
    except Exception:
        return {"status": "success", "accounts": []}

