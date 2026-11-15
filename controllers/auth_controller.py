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

from services.auth_service import (
    fetch_user_by_nid,
    verify_password,
    verify_dummy_password,
    is_weak_password,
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
)
from services.audit_service import record_audit, _client_ip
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


def _set_auth_cookies(
    request: Optional[Request],
    response: Response,
    access_token: str,
    max_age: int = 86400 * 7,
) -> str:
    secure_flag = _is_https_request(request)
    csrf_tok = secrets.token_urlsafe(32)
    response.set_cookie(
        key="access_token",
        value=access_token,
        max_age=max_age,
        httponly=True,
        samesite="lax",
        secure=secure_flag,
        path="/",
    )
    response.set_cookie(
        key="pln_csrf_token",
        value=csrf_tok,
        max_age=max_age,
        httponly=False,
        samesite="lax",
        secure=secure_flag,
        path="/",
    )
    return csrf_tok


def _revoke_request_token(request: Optional[Request]) -> None:
    if request is None:
        return
    tok = None
    auth_hdr = request.headers.get("Authorization", "")
    if auth_hdr.lower().startswith("bearer "):
        tok = auth_hdr.split(" ", 1)[1].strip()
    if not tok:
        tok = (request.cookies.get("access_token") or "").strip()
    if not tok:
        return
    try:
        payload = decode_access_token(tok)
        revoke_token_jti(payload.get("jti"), payload.get("exp"))
        uid = payload.get("id_user") or payload.get("user_id")
        if uid:
            invalidate_account_cache(int(uid))
    except Exception:
        pass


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
    user_record = fetch_user_by_nid(nid_clean)

    if not user_record:
        verify_dummy_password(pwd_clean)
        record_login_attempt(nid_clean, client_ip, False)
        return _fail(status.HTTP_401_UNAUTHORIZED, "NID_NOT_FOUND", "NID atau password salah. Silakan periksa kembali.")

    if not user_record.get("is_active", 1) and verify_password(pwd_clean, user_record["password_hash"]):
        return _fail(status.HTTP_403_FORBIDDEN, "ACCOUNT_INACTIVE", "Akun Anda sedang dinonaktifkan. Silakan hubungi Admin TDC.")

    if not verify_password(pwd_clean, user_record["password_hash"]):
        record_login_attempt(nid_clean, client_ip, False)
        return _fail(status.HTTP_401_UNAUTHORIZED, "INVALID_PASSWORD", "NID atau password salah. Silakan periksa kembali.", "password")

    if is_production() and (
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
    role_meta = ROLE_ROUTING_AND_PERMISSIONS.get(role, ROLE_ROUTING_AND_PERMISSIONS["viewer"])

    csrf_tok = ""
    if set_cookies:
        csrf_tok = _set_auth_cookies(
            request,
            response,
            access_token,
            max_age=86400 * 7 if payload.remember else 86400,
        )

    unified_user = {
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
    return {
        "status": "success" if strict_http else True,
        "message": f"Login berhasil sebagai {login_role_text}.",
        "access_token": access_token,
        "token_type": "Bearer",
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


@router.post("/login", summary="Login Pengguna & Routing Otomatis 4 Aktor (MVC 1)")
def login(payload: LoginRequest, request: Request, response: Response) -> Dict[str, Any]:
    use_cookie = bool(payload.set_cookie or request.query_params.get("set_cookie") == "1")
    return _authenticate_core(payload, request, response, strict_http=True, set_cookies=use_cookie)


@tdc_auth_router.post("/auth/login", summary="Login SSO Portal Manajemen TDC")
def tdc_login(payload: LoginRequest, request: Request, response: Response) -> Dict[str, Any]:
    return _authenticate_core(payload, request, response, strict_http=False, set_cookies=True)


@tdc_auth_router.get("/auth/logout", summary="Logout Redirect SSO")
@tdc_auth_router.get("/logout")
def tdc_logout_redirect(request: Request):
    _revoke_request_token(request)
    resp = RedirectResponse(url="/", status_code=status.HTTP_302_FOUND)
    resp.delete_cookie(key="access_token", path="/")
    resp.delete_cookie(key="pln_csrf_token", path="/")
    return resp


@router.post("/logout", summary="Logout API SSO & Cabut JWT")
@router.get("/logout", summary="Logout API SSO (GET)")
@tdc_auth_router.post("/auth/logout", summary="Logout API SSO")
def tdc_logout_api(request: Request, response: Response) -> Dict[str, Any]:
    _revoke_request_token(request)
    response.delete_cookie(key="access_token", path="/")
    response.delete_cookie(key="pln_csrf_token", path="/")
    return {"status": True, "message": "Berhasil logout SSO"}


@router.get("/session", summary="Status Sesi SSO Saat Ini (HttpOnly Cookie / Bearer Safe, Selalu 200)")
@tdc_auth_router.get("/auth/session", summary="Status Sesi SSO Portal Manajemen TDC")
def get_session_status(
    request: Request,
    response: Response,
    current_user: Optional[Dict[str, Any]] = Depends(get_tdc_user_optional),
) -> Dict[str, Any]:
    if not current_user:
        return {"status": True, "authenticated": False, "user": None, "data": None}
    csrf_tok = (request.cookies.get("pln_csrf_token") or "").strip()
    if not csrf_tok:
        csrf_tok = secrets.token_urlsafe(32)
        response.set_cookie(
            key="pln_csrf_token",
            value=csrf_tok,
            max_age=86400 * 7,
            httponly=False,
            samesite="lax",
            secure=_is_https_request(request),
            path="/",
        )
    return {
        "status": True,
        "authenticated": True,
        "csrf_token": csrf_tok,
        "user": current_user,
        "data": current_user,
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
    if not fullname:
        return {"status": False, "message": "Nama lengkap wajib diisi."}
    if not email_clean or "@" not in email_clean or "." not in email_clean:
        return {"status": False, "message": "Format alamat email tidak valid."}
    if len(pwd) < 8 or is_weak_password(pwd):
        return {"status": False, "message": "Kata sandi minimal 8 karakter dan tidak boleh memakai password umum/bawaan."}

    ensure_tables_and_seed()
    db = SessionLocal()
    try:
        if db.query(User).filter(func.upper(User.username_nid) == uname).first():
            return {"status": False, "message": f"NID/Username '{uname}' sudah terdaftar."}
        if db.query(Pegawai).filter(func.upper(Pegawai.email_korporat) == email_clean.upper()).first():
            return {"status": False, "message": f"Email '{email_clean}' sudah terdaftar."}

        peg = db.query(Pegawai).filter(func.upper(Pegawai.nid) == uname).first()
        if not peg:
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
        db.commit()
    finally:
        db.close()

    user_record = fetch_user_by_nid(uname)
    access_token = create_access_token(user_record)
    _set_auth_cookies(request, response, access_token, max_age=86400 * 7)
    return {
        "status": True,
        "message": f"Akun '{fullname}' berhasil didaftarkan (SSO Terpadu).",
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
        "access_token": access_token,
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
    current_user: Dict[str, Any] = Depends(require_tdc_auth)
) -> Dict[str, Any]:
    """Mengganti password akun yang sedang login (mendukung Monitoring & Manajemen TDC)."""
    from config.database import SessionLocal
    from models import User

    old_pwd = (payload.password_lama if payload.password_lama is not None else payload.current_password) or ""
    new_pwd = (payload.password_baru if payload.password_baru is not None else payload.new_password) or ""
    is_mon_style = payload.password_baru is not None

    if not old_pwd:
        raise HTTPException(status_code=400, detail={"status": "error", "error_code": "EMPTY_PASSWORD", "message": "Password lama wajib diisi."})
    min_len = 8 if is_mon_style else 8
    if len(new_pwd) < min_len:
        raise HTTPException(status_code=422, detail={"status": "error", "error_code": "PASSWORD_TOO_SHORT", "message": f"Password baru minimal {min_len} karakter."})
    if payload.confirm_password is not None and new_pwd != payload.confirm_password:
        raise HTTPException(status_code=400, detail={"status": "error", "error_code": "PASSWORD_MISMATCH", "message": "Konfirmasi kata sandi baru tidak cocok."})
    if is_weak_password(new_pwd) or new_pwd == old_pwd:
        raise HTTPException(status_code=400, detail={"status": "error", "error_code": "WEAK_PASSWORD",
                            "message": "Password baru tidak boleh sama dengan password lama atau password bawaan."})
    db = SessionLocal()
    try:
        user = db.query(User).filter(User.id_user == int(current_user["id_user"])).first()
        if not user or not verify_password(old_pwd, user.password_hash):
            raise HTTPException(status_code=401, detail={"status": "error", "error_code": "INVALID_PASSWORD",
                                "message": "Password lama salah."})
        user.password_hash = hash_password(new_pwd)
        record_audit("GANTI_PASSWORD", "Akun", user.username_nid, "Mengganti password akun sendiri", current_user, db=db)
        db.commit()
        invalidate_account_cache(user.id_user)
    finally:
        db.close()
    return {"status": "success", "message": "Password berhasil diganti. Silakan login kembali dengan password baru."}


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
    if is_production() and os.getenv("ALLOW_PUBLIC_ACCOUNT_DIRECTORY", "0") != "1":
        if not current_user or current_user.get("role") != "admin":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail={
                    "status": "error",
                    "error_code": "DIRECTORY_PROTECTED_IN_PRODUCTION",
                    "message": "Direktori akun dinonaktifkan untuk publik di produksi.",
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
                .filter(User.is_active == 1)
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

