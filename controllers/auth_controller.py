"""
Controller Autentikasi Login & Routing 4 Aktor (Admin, Staff, Manajemen, Viewer)
PIC: Ahmad Dafa Salam (Dafa) — Day 1 (Sprint Selasa–Jumat)
Referensi Diagram: diagram_aset/mvc_1_auth_login.png (View -> Controller -> Model)
"""

from typing import Dict, Any
from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field

from services.auth_service import (
    fetch_user_by_nid,
    verify_password,
    hash_password,
    create_access_token,
    mark_last_login,
    is_production,
    check_login_rate_limit,
    record_login_attempt,
    DEFAULT_BCRYPT_HASH,
    ROLE_ROUTING_AND_PERMISSIONS
)
from services.rbac_middleware import (
    get_current_user,
    require_admin,
    invalidate_account_cache,
)
from services.audit_service import record_audit, _client_ip

router = APIRouter(prefix="/api/auth", tags=["1. Auth & RBAC 4 Aktor (Dafa - Day 1)"])


class LoginRequest(BaseModel):
    username_nid: str = Field(default="", description="Nomor Induk Pegawai (NID) PLN NPS")
    password: str = Field(default="", description="Password akun pengguna")


@router.post("/login", summary="Login Pengguna & Routing Otomatis 4 Aktor (MVC 1)")
def login(payload: LoginRequest, request: Request) -> Dict[str, Any]:
    """
    Mengimplementasikan alur Swimlane Diagram MVC 1 (mvc_1_auth_login.png):
    1. [View -> Controller] Menerima NID & Password dari LoginView.
    2. [Controller] Validasi form kosong -> jika kosong, loop-back ke LoginView (400).
    3. [Controller -> Model] Query UserModel JOIN PegawaiModel JOIN JabatanModel berdasarkan NID.
    4. [Controller] Jika NID tidak ditemukan / non-aktif atau password Bcrypt salah -> loop-back ke LoginView (401).
    5. [Controller -> View] Buat JWT Token & arahkan ke View sesuai 4 Role Aktor:
       - admin     -> AdminDashboardView (Full Akses + Kelola Kode Jabatan)
       - staff     -> StaffDashboardView (Operasional CRUD, Perpanjangan, & Bulk Import)
       - manajemen -> ManajemenDashboardView (Bar/Oval Chart Hijau-Kuning-Merah + Toggle 'Lihat Detail')
       - viewer    -> ViewerProfileView (Profil & Unduh Sertifikat Pribadi)
    """
    nid_clean = (payload.username_nid or "").strip()
    pwd_clean = payload.password or ""

    # Step 1: Validasi Input Kosong (Loop-back ke LoginView)
    if not nid_clean or not pwd_clean:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "status": "error",
                "error_code": "EMPTY_CREDENTIALS",
                "message": "NID Pegawai dan Password wajib diisi!",
                "mvc_trace": {
                    "view_origin": "LoginView",
                    "controller": "AuthController.login",
                    "model_queried": None,
                    "loop_back_view": "LoginView"
                }
            }
        )

    # Step 1b (FASE 3): Rate limit — maks. 5 gagal/NID atau 20 gagal/IP dalam 15 menit
    client_ip = _client_ip(request)
    check_login_rate_limit(nid_clean, client_ip)

    # Step 2: Query ke Model (users JOIN pegawai JOIN kode_jabatan)
    user_record = fetch_user_by_nid(nid_clean)

    # Step 3a: Jika NID tidak terdaftar di database -> Loop-back ke LoginView
    if not user_record:
        record_login_attempt(nid_clean, client_ip, False)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "status": "error",
                "error_code": "NID_NOT_FOUND",
                "message": "NID atau password salah. Silakan periksa kembali.",
                "mvc_trace": {
                    "view_origin": "LoginView",
                    "controller": "AuthController.login",
                    "model_queried": "UserModel (users) JOIN PegawaiModel (pegawai)",
                    "loop_back_view": "LoginView"
                }
            }
        )

    # Step 3b: Jika akun dinonaktifkan -> Loop-back ke LoginView
    if not user_record.get("is_active", 1) and verify_password(pwd_clean, user_record["password_hash"]):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "status": "error",
                "error_code": "ACCOUNT_INACTIVE",
                "message": "Akun Anda sedang dinonaktifkan. Silakan hubungi Admin TDC.",
                "mvc_trace": {
                    "view_origin": "LoginView",
                    "controller": "AuthController.login",
                    "model_queried": "UserModel (users)",
                    "loop_back_view": "LoginView"
                }
            }
        )

    # Step 4: Verifikasi Password Hash Bcrypt -> Jika salah, Loop-back ke LoginView
    if not verify_password(pwd_clean, user_record["password_hash"]):
        record_login_attempt(nid_clean, client_ip, False)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "status": "error",
                "error_code": "INVALID_PASSWORD",
                "message": "NID atau password salah. Silakan periksa kembali.",
                "mvc_trace": {
                    "view_origin": "LoginView",
                    "controller": "AuthController.login",
                    "model_queried": "UserModel (users)",
                    "loop_back_view": "LoginView"
                }
            }
        )

    # Step 4b: Password bawaan 'pln12345' (tertulis publik di database_schema.sql) DILARANG di produksi
    if is_production() and (
        user_record.get("password_hash") == DEFAULT_BCRYPT_HASH or pwd_clean == "pln12345"
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "status": "error",
                "error_code": "DEFAULT_PASSWORD_BLOCKED",
                "message": (
                    "Akun ini masih memakai password bawaan yang tercantum di dokumentasi publik. "
                    "Demi keamanan data pegawai, Admin TDC perlu mengganti password akun ini terlebih dahulu "
                    "(python manage_users.py set-password <NID>)."
                ),
                "mvc_trace": {"view_origin": "LoginView", "controller": "AuthController.login", "loop_back_view": "LoginView"}
            }
        )

    # Step 5: Login Sukses -> Buat JWT & Tentukan Routing View 4 Aktor
    access_token = create_access_token(user_record)
    mark_last_login(user_record["id_user"])
    record_login_attempt(nid_clean, client_ip, True)
    role = user_record["role"]
    role_meta = ROLE_ROUTING_AND_PERMISSIONS.get(role, ROLE_ROUTING_AND_PERMISSIONS["viewer"])

    return {
        "status": "success",
        "message": f"Login berhasil sebagai {role_meta['role_label']}.",
        "access_token": access_token,
        "token_type": "Bearer",
        "user": {
            "id_user": user_record["id_user"],
            "id_pegawai": user_record["id_pegawai"],
            "nid": user_record["username_nid"],
            "nama_lengkap": user_record["nama_lengkap"],
            "email_korporat": user_record["email_korporat"],
            "unit_kerja": user_record["unit_kerja"],
            "kode_jabatan": user_record["kode_jabatan"],
            "nama_jabatan": user_record["nama_jabatan"],
            "role": role,
            "role_label": role_meta["role_label"]
        },
        "routing": {
            "target_view": role_meta["target_view"],
            "hide_detail_table_by_default": role_meta["hide_detail_table_by_default"],
            "sidebar_menus": role_meta["sidebar_menus"],
            "permissions": role_meta
        },
        "mvc_trace": {
            "view_origin": "LoginView",
            "controller": "AuthController.login",
            "model_queried": "UserModel JOIN PegawaiModel JOIN JabatanModel",
            "next_view": role_meta["target_view"]
        }
    }


@router.get("/me", summary="Cek Profil Sesi Aktif & Hak Akses 4 Role")
def get_my_session(current_user: Dict[str, Any] = Depends(get_current_user)) -> Dict[str, Any]:
    """Mengembalikan data pegawai yang sedang login beserta daftar menu dan izin aksesnya."""
    return {
        "status": "success",
        "user": current_user,
        "mvc_trace": {
            "controller": "AuthController.get_my_session",
            "active_view": current_user.get("target_view")
        }
    }


class ChangePasswordRequest(BaseModel):
    password_lama: str = Field(..., description="Password saat ini")
    password_baru: str = Field(..., min_length=8, description="Password baru (min. 8 karakter)")


@router.post("/change-password", summary="Ganti Password Akun Sendiri")
def change_my_password(
    payload: ChangePasswordRequest,
    current_user: Dict[str, Any] = Depends(get_current_user)
) -> Dict[str, Any]:
    """Mengganti password akun yang sedang login (wajib menyertakan password lama)."""
    from config.database import SessionLocal
    from models import User

    if payload.password_baru == "pln12345" or payload.password_baru == payload.password_lama:
        raise HTTPException(status_code=400, detail={"status": "error", "error_code": "WEAK_PASSWORD",
                            "message": "Password baru tidak boleh sama dengan password lama atau password bawaan."})
    db = SessionLocal()
    try:
        user = db.query(User).filter(User.id_user == int(current_user["id_user"])).first()
        if not user or not verify_password(payload.password_lama, user.password_hash):
            raise HTTPException(status_code=401, detail={"status": "error", "error_code": "INVALID_PASSWORD",
                                "message": "Password lama salah."})
        user.password_hash = hash_password(payload.password_baru)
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
def get_registered_accounts() -> Dict[str, Any]:
    """
    Mengembalikan daftar publik (NID, nama lengkap, role, unit) dari seluruh akun aktif
    untuk fitur autocomplete / deteksi akun saat login di LoginView.
    Data aman tanpa password hash atau informasi sensitif.
    """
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

