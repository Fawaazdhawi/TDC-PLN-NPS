# ============================================================================
# KATEGORI        : BACKEND CONTROLLER - KELOLA AKUN MONITORING
# FUNGSI          : CRUD akun login Monitoring (admin/staff/manajemen/viewer),
#                   soft-delete akun, reset password, & cegah privilege drift.
# CARI            : [CARI: kelola user monitoring, reset password akun, soft-delete user, anti-privilege-drift]
# TITIK UBAH UTAMA: list_users, create_user, update_user, delete_user_by_nid, reset_password
# ============================================================================

"""
Controller Kelola Akun Login & Role (Khusus Admin TDC)
Sistem Informasi Monitoring Pelatihan & Sertifikasi Pegawai — PT PLN Nusantara Power Services (Divisi TDC)

Menggantikan menu "Kelola User & Role" lama yang hanya mengubah tampilan di browser
(perubahan role tidak pernah tersimpan). Kini role & akun tersimpan di database.
"""

import secrets
import string
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from config.database import get_db
from config.timeutil import iso_utc, now_utc_naive
from models import Pegawai, User
from models.tdc_reservasi import PortalUserAccess
from services.auth_service import hash_password, validate_password_policy
from services.rbac_middleware import require_admin, invalidate_account_cache
from services.audit_service import record_audit

router = APIRouter(prefix="/api/users", tags=["Kelola Akun & Role (Admin)"])

ROLES = ("admin", "staff", "manajemen", "viewer")
_ROLE_RANK = {"viewer": 0, "manajemen": 1, "staff": 2, "admin": 3}


def _temp_password() -> str:
    alphabet = string.ascii_letters + string.digits
    while True:
        pw = "".join(secrets.choice(alphabet) for _ in range(12))
        if any(c.isdigit() for c in pw) and any(c.isupper() for c in pw) and any(c.islower() for c in pw):
            return pw


def _user_dict(u: User) -> Dict[str, Any]:
    p = u.pegawai
    return {
        "id_user": u.id_user,
        "id_pegawai": u.id_pegawai,
        "nid": u.username_nid,
        "nama_lengkap": p.nama_lengkap if p else None,
        "unit_kerja": p.unit_kerja if p else None,
        "role": u.role,
        "is_active": bool(u.is_active),
        "last_login": iso_utc(u.last_login),
    }


def _get_user(db: Session, nid: str) -> User:
    u = db.query(User).options(joinedload(User.pegawai)).filter(
        User.username_nid == nid.strip().upper(), User.deleted_at.is_(None)
    ).first()
    if not u:
        raise HTTPException(status_code=404, detail=f"Akun dengan NID {nid} tidak ditemukan.")
    return u


class CreateUserRequest(BaseModel):
    nid: str = Field(..., description="NID pegawai yang sudah terdaftar")
    role: str = Field("viewer", description="admin / staff / manajemen / viewer")
    password: Optional[str] = Field(None, description="Password kustom awal (opsional, jika kosong di-generate acak)")


class ResetPasswordRequest(BaseModel):
    password: Optional[str] = Field(None, description="Password baru yang ditentukan admin (opsional, jika kosong dibuat acak)")


class UpdateUserRequest(BaseModel):
    role: Optional[str] = None
    is_active: Optional[bool] = None


@router.get("", summary="Daftar akun login")
def list_users(db: Session = Depends(get_db), _: Dict[str, Any] = Depends(require_admin)):
    users = (
        db.query(User)
        .options(joinedload(User.pegawai))
        .filter(User.deleted_at.is_(None))
        .order_by(User.role.asc(), User.username_nid.asc())
        .all()
    )
    return {"status": "success", "total": len(users), "data": [_user_dict(u) for u in users]}


@router.post("", status_code=status.HTTP_201_CREATED, summary="Buat akun login untuk pegawai")
def create_user(payload: CreateUserRequest, request: Request, db: Session = Depends(get_db), current_user: Dict[str, Any] = Depends(require_admin)):
    role = payload.role.strip().lower()
    if role not in ROLES:
        raise HTTPException(status_code=400, detail=f"Role harus salah satu dari: {', '.join(ROLES)}.")
    nid = payload.nid.strip().upper()
    peg = db.query(Pegawai).filter(Pegawai.nid == nid, Pegawai.deleted_at.is_(None)).first()
    if not peg:
        raise HTTPException(status_code=404, detail=f"Pegawai dengan NID {nid} belum terdaftar.")
    existing_u = db.query(User).filter(User.id_pegawai == peg.id_pegawai).first()
    if existing_u and existing_u.deleted_at is None:
        raise HTTPException(status_code=409, detail="Pegawai ini sudah memiliki akun.")
    custom_pw = payload.password.strip() if (payload.password and payload.password.strip()) else None
    if custom_pw:
        pwd_err = validate_password_policy(custom_pw)
        if pwd_err:
            raise HTTPException(status_code=400, detail=pwd_err)
    temp = custom_pw if custom_pw else _temp_password()
    if existing_u is not None:
        existing_u.username_nid = peg.nid
        existing_u.password_hash = hash_password(temp)
        existing_u.role = role
        existing_u.is_active = 1
        existing_u.deleted_at = None
        user = existing_u
    else:
        user = User(id_pegawai=peg.id_pegawai, username_nid=peg.nid, password_hash=hash_password(temp), role=role, is_active=1)
        db.add(user)
    record_audit("BUAT_AKUN", "Akun", peg.nid, f"Membuat akun {role} untuk {peg.nama_lengkap} ({peg.nid})", current_user, request=request, db=db)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail=f"Akun dengan NID {peg.nid} sudah terdaftar.")
    db.refresh(user)
    return {
        "status": "success",
        "message": "Akun dibuat. Sampaikan password ke pemilik akun.",
        "data": _user_dict(user),
        "password_sementara": temp,
        "is_custom": bool(custom_pw),
    }


class ApproveAccountRequestPayload(BaseModel):
    role: str = "viewer"
    catatan: Optional[str] = None


class RejectAccountRequestPayload(BaseModel):
    catatan: Optional[str] = None


@router.get("/requests", summary="Daftar permintaan pembuatan akun baru (Khusus Admin)")
def list_account_requests(
    status_filter: str = "pending",
    limit: int = 50,
    offset: int = 0,
    db: Session = Depends(get_db),
    _user: Dict[str, Any] = Depends(require_admin),
):
    from models import AccountRequest

    limit = max(1, min(int(limit or 50), 200))
    offset = max(0, int(offset or 0))
    q = db.query(AccountRequest)
    if status_filter and status_filter != "all":
        q = q.filter(AccountRequest.status == status_filter)
    total = q.count()
    pending_count = db.query(AccountRequest).filter(AccountRequest.status == "pending").count()
    items = q.order_by(AccountRequest.created_at.desc()).offset(offset).limit(limit).all()
    return {
        "status": "success",
        "total": total,
        "pending_count": pending_count,
        "data": [item.to_dict() for item in items],
    }


@router.post("/requests/{req_id}/approve", summary="Setujui permintaan pembuatan akun baru (Khusus Admin)")
def approve_account_request(
    req_id: int,
    request: Request,
    payload: Optional[ApproveAccountRequestPayload] = None,
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_admin),
):
    from models import AccountRequest, KodeJabatan

    req = db.query(AccountRequest).filter(AccountRequest.id == req_id).first()
    if not req:
        raise HTTPException(status_code=404, detail="Permintaan akun tidak ditemukan.")
    if req.status != "pending":
        raise HTTPException(status_code=400, detail=f"Permintaan akun sudah diproses ({req.status}).")

    target_role = (payload.role if payload and payload.role else req.requested_role or "viewer").strip().lower()
    if target_role not in ROLES:
        raise HTTPException(status_code=400, detail=f"Role harus salah satu dari: {', '.join(ROLES)}")

    if db.query(User).filter(func.upper(User.username_nid) == req.nid.upper(), User.deleted_at.is_(None)).first():
        raise HTTPException(status_code=409, detail=f"Akun dengan NID '{req.nid}' sudah terdaftar.")

    peg = db.query(Pegawai).filter(func.upper(Pegawai.nid) == req.nid.upper(), Pegawai.deleted_at.is_(None)).first()
    if not peg:
        if db.query(Pegawai).filter(func.lower(Pegawai.email_korporat) == req.email.lower(), Pegawai.deleted_at.is_(None)).first():
            raise HTTPException(status_code=409, detail=f"Email '{req.email}' sudah dipakai pegawai lain.")
        jab = db.query(KodeJabatan).order_by(KodeJabatan.id_jabatan.asc()).first()
        if not jab:
            raise HTTPException(status_code=400, detail="Master kode jabatan kosong; tambahkan kode jabatan terlebih dahulu.")
        peg = Pegawai(
            nid=req.nid,
            nama_lengkap=req.fullname,
            id_jabatan=jab.id_jabatan,
            email_korporat=req.email,
            unit_kerja=(req.unit_kerja or "Divisi TDC").strip(),
            status_aktif=1,
        )
        db.add(peg)
        db.flush()

    user = User(
        id_pegawai=peg.id_pegawai,
        username_nid=peg.nid,
        password_hash=req.password_hash,
        role=target_role,
        is_active=1,
    )
    db.add(user)
    db.flush()
    db.add(PortalUserAccess(
        id_user=user.id_user,
        username_nid=user.username_nid,
        reservasi_role=target_role,
        can_approve_reservasi=1 if target_role in ("admin", "staff") else 0,
        can_manage_master=1 if target_role == "admin" else 0,
        catatan_skenario="Disetujui Admin dari permintaan registrasi",
    ))

    req.status = "approved"
    req.requested_role = target_role
    req.catatan_admin = (payload.catatan or "").strip() if payload and payload.catatan else None
    req.reviewed_by = current_user.get("username_nid") or "ADMIN"
    req.reviewed_at = now_utc_naive()

    record_audit(
        "APPROVE_AKUN",
        "AccountRequest",
        req.nid,
        f"Admin menyetujui permintaan akun '{req.fullname}' ({req.nid}) dengan role {target_role}",
        current_user,
        request=request,
        db=db,
    )
    db.commit()
    email_sent = False
    try:
        from services.reservasi.email_service import send_account_approved_notification

        email_sent = bool(send_account_approved_notification(req.email, req.fullname, req.nid, target_role))
    except Exception:
        email_sent = False
    return {
        "status": "success",
        "message": f"Akun '{req.nid}' ({target_role}) disetujui dan langsung aktif.",
        "email_sent": email_sent,
        "data": _user_dict(user),
    }


@router.post("/requests/{req_id}/reject", summary="Tolak permintaan pembuatan akun baru (Khusus Admin)")
def reject_account_request(
    req_id: int,
    request: Request,
    payload: Optional[RejectAccountRequestPayload] = None,
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_admin),
):
    from models import AccountRequest

    req = db.query(AccountRequest).filter(AccountRequest.id == req_id).first()
    if not req:
        raise HTTPException(status_code=404, detail="Permintaan akun tidak ditemukan.")
    if req.status != "pending":
        raise HTTPException(status_code=400, detail=f"Permintaan akun sudah diproses ({req.status}).")

    req.status = "rejected"
    req.catatan_admin = (payload.catatan or "").strip() if payload and payload.catatan else None
    req.reviewed_by = current_user.get("username_nid") or "ADMIN"
    req.reviewed_at = now_utc_naive()

    record_audit(
        "REJECT_AKUN",
        "AccountRequest",
        req.nid,
        f"Admin menolak permintaan akun '{req.fullname}' ({req.nid})",
        current_user,
        request=request,
        db=db,
    )
    db.commit()
    return {"status": "success", "message": f"Permintaan akun '{req.nid}' ditolak."}


# Memperbarui role atau status aktif akun sekaligus menyelaraskan PortalUserAccess agar hak akses tidak melampaui role baru
@router.put("/{nid}", summary="Ubah role / status aktif akun")
def update_user(nid: str, payload: UpdateUserRequest, request: Request, db: Session = Depends(get_db),
                current_user: Dict[str, Any] = Depends(require_admin)):
    user = _get_user(db, nid)
    is_self = int(current_user.get("id_user", -1)) == user.id_user
    old_role = user.role
    if payload.role is not None:
        role = payload.role.strip().lower()
        if role not in ROLES:
            raise HTTPException(status_code=400, detail=f"Role harus salah satu dari: {', '.join(ROLES)}.")
        if is_self and role != "admin":
            raise HTTPException(status_code=400, detail="Anda tidak dapat menurunkan role akun Anda sendiri.")
        if old_role == "admin" and role != "admin" and user.is_active:
            active_admins = db.query(User).filter(User.role == "admin", User.is_active == 1, User.deleted_at.is_(None)).count()
            if active_admins <= 1:
                raise HTTPException(status_code=400, detail="Tidak dapat menurunkan role satu-satunya Admin TDC yang aktif.")
        user.role = role
    if payload.is_active is not None:
        if is_self and not payload.is_active:
            raise HTTPException(status_code=400, detail="Anda tidak dapat menonaktifkan akun Anda sendiri.")
        if user.role == "admin" and not payload.is_active and user.is_active:
            active_admins = db.query(User).filter(User.role == "admin", User.is_active == 1, User.deleted_at.is_(None)).count()
            if active_admins <= 1:
                raise HTTPException(status_code=400, detail="Tidak dapat menonaktifkan satu-satunya Admin TDC yang aktif.")
        user.is_active = 1 if payload.is_active else 0

    # Sinkronisasi PortalUserAccess saat role diturunkan atau akun dinonaktifkan (anti-privilege-drift)
    acc = db.query(PortalUserAccess).filter(PortalUserAccess.id_user == user.id_user).first()
    if acc:
        if not user.is_active:
            acc.can_approve_reservasi = 0
            acc.can_manage_master = 0
        elif payload.role is not None and _ROLE_RANK.get(user.role, 0) < _ROLE_RANK.get(old_role, 0):
            if _ROLE_RANK.get(acc.reservasi_role or "viewer", 0) > _ROLE_RANK.get(user.role, 0):
                acc.reservasi_role = user.role
                acc.can_approve_reservasi = 1 if user.role in ("admin", "staff") else 0
                acc.can_manage_master = 1 if user.role == "admin" else 0

    record_audit("UBAH_AKUN", "Akun", user.username_nid,
                 f"Role={user.role}, aktif={'ya' if user.is_active else 'tidak'}", current_user, request=request, db=db)
    db.commit()
    db.refresh(user)
    invalidate_account_cache(user.id_user)
    return {"status": "success", "message": "Akun diperbarui. Perubahan berlaku dalam beberapa detik.", "data": _user_dict(user)}


@router.delete("/{nid}", summary="Soft-delete akun login (Khusus Admin TDC)")
def delete_user_by_nid(nid: str, request: Request, db: Session = Depends(get_db),
                       current_user: Dict[str, Any] = Depends(require_admin)):
    user = _get_user(db, nid)
    if int(current_user.get("id_user", -1)) == user.id_user:
        raise HTTPException(status_code=400, detail="Anda tidak dapat menghapus akun Anda sendiri.")
    if user.role == "admin" and user.is_active:
        active_admins = db.query(User).filter(User.role == "admin", User.is_active == 1, User.deleted_at.is_(None)).count()
        if active_admins <= 1:
            raise HTTPException(status_code=400, detail="Tidak dapat menghapus satu-satunya Admin TDC yang aktif.")
    user.deleted_at = now_utc_naive()
    user.is_active = 0
    acc = db.query(PortalUserAccess).filter(PortalUserAccess.id_user == user.id_user).first()
    if acc:
        acc.reservasi_role = "viewer"
        acc.can_approve_reservasi = 0
        acc.can_manage_master = 0
    record_audit("HAPUS_AKUN", "Akun", user.username_nid, "Soft-delete akun pengguna (jejak audit tetap dipertahankan)", current_user, request=request, db=db)
    db.commit()
    invalidate_account_cache(user.id_user)
    return {"status": "success", "soft_delete": True, "message": f"Akun '{user.username_nid}' berhasil dinonaktifkan (soft delete)."}


@router.post("/{nid}/reset-password", summary="Reset atau atur ulang password akun (kustom atau acak)")
def reset_password(nid: str, request: Request, payload: Optional[ResetPasswordRequest] = None, db: Session = Depends(get_db), current_user: Dict[str, Any] = Depends(require_admin)):
    user = _get_user(db, nid)
    custom_pw = payload.password.strip() if (payload and payload.password and payload.password.strip()) else None
    if custom_pw:
        pwd_err = validate_password_policy(custom_pw)
        if pwd_err:
            raise HTTPException(status_code=400, detail=pwd_err)
        final_pw = custom_pw
        audit_msg = f"Password diatur kustom oleh Admin (sesi lama dicabut)"
        msg = f"Password akun {user.username_nid} berhasil diatur ulang."
        is_custom = True
    else:
        final_pw = _temp_password()
        audit_msg = "Password direset acak oleh Admin (sesi lama dicabut)"
        msg = "Password direset. Password sementara hanya ditampilkan sekali."
        is_custom = False

    user.password_hash = hash_password(final_pw)
    record_audit("RESET_PASSWORD", "Akun", user.username_nid, audit_msg, current_user, request=request, db=db)
    db.commit()
    invalidate_account_cache(user.id_user)
    return {
        "status": "success",
        "message": msg,
        "nid": user.username_nid,
        "password_sementara": final_pw,
        "is_custom": is_custom,
    }
