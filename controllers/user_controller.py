# ============================================================================
# KATEGORI        : BACKEND CONTROLLER - KELOLA AKUN MONITORING & DUAL-ROLE SSO
# FUNGSI          : CRUD akun login terpadu lintas Monitoring & Manajemen TDC
#                   (dual-role RBAC, approval permintaan akun, soft-delete, reset password).
# CARI            : [CARI: kelola user monitoring, dual-role SSO, account requests, reset password akun, soft-delete user]
# TITIK UBAH UTAMA: list_users, create_user, list_account_requests, approve_account_request, update_user, delete_user_by_nid
# ============================================================================

"""
Controller Kelola Akun Login & Dual-Role SSO (Khusus Admin TDC)
Sistem Informasi Monitoring Pelatihan & Sertifikasi Pegawai — PT PLN Nusantara Power Services (Divisi TDC)

Menyelaraskan manajemen akun Monitoring (/monitoring) dengan Control Room Manajemen TDC (/dashboard):
mendukung dual-role (Role Website Monitoring + Role Manajemen TDC), flag izin reservasi/master,
catatan peran/skenario, persetujuan permintaan registrasi akun, soft-delete kepatuhan, dan proteksi anti-self-lock.
"""

import secrets
import string
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import case, func, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, contains_eager, joinedload

from config.database import get_db
from config.settings import settings
from config.timeutil import iso_utc, now_utc_naive
from models import KodeJabatan, Pegawai, User
from models.tdc_reservasi import PortalUserAccess
from services.auth_service import hash_password, validate_password_policy
from services.rbac_middleware import require_admin, invalidate_account_cache
from services.audit_service import record_audit
from services.nid_utils import (
    format_email_display,
    is_placeholder_email,
    is_synthetic_nid,
    make_default_corp_email,
    normalize_email_address,
)
from services.reservasi.realtime import broadcast_event

router = APIRouter(prefix="/api/users", tags=["Kelola Akun & Role (Admin)"])

ROLES = ("admin", "staff", "manajemen", "viewer", "viewer_all")
RESERVASI_ROLES = ("admin", "staff", "manajemen", "viewer")
_ROLE_RANK = {"viewer": 0, "viewer_all": 0, "manajemen": 1, "staff": 2, "admin": 3}


def _temp_password() -> str:
    alphabet = string.ascii_letters + string.digits
    while True:
        pw = "".join(secrets.choice(alphabet) for _ in range(12))
        if any(c.isdigit() for c in pw) and any(c.isupper() for c in pw) and any(c.islower() for c in pw):
            return pw


def _count_active_reservasi_admins(db: Session) -> int:
    effective_role = case(
        (PortalUserAccess.reservasi_role.in_(list(ROLES)), PortalUserAccess.reservasi_role),
        else_=User.role,
    )
    cnt = (
        db.query(func.count(User.id_user))
        .outerjoin(PortalUserAccess, User.id_user == PortalUserAccess.id_user)
        .filter(
            User.is_active == 1,
            User.deleted_at.is_(None),
            effective_role == "admin",
        )
        .scalar()
        or 0
    )
    return int(cnt)


def _user_dict(u: User, acc: Optional[PortalUserAccess] = None) -> Dict[str, Any]:
    p = u.pegawai
    fallback_r = u.role if u.role in RESERVASI_ROLES else "viewer"
    r_role = (acc.reservasi_role if acc and acc.reservasi_role in RESERVASI_ROLES else fallback_r) or "viewer"
    return {
        "id_user": u.id_user,
        "user_id": u.id_user,
        "id_pegawai": u.id_pegawai,
        "nid": u.username_nid,
        "username": u.username_nid,
        "nama_lengkap": p.nama_lengkap if p else None,
        "fullname": p.nama_lengkap if p else u.username_nid,
        "email": "" if (p and is_placeholder_email(p.email_korporat)) else (format_email_display(p.email_korporat, "") if p else ""),
        "unit_kerja": p.unit_kerja if p else None,
        "role": u.role,
        "monitoring_role": u.role,
        "reservasi_role": r_role,
        "can_approve_reservasi": bool(acc.can_approve_reservasi) if acc else (r_role in ("admin", "staff")),
        "can_manage_master": bool(acc.can_manage_master) if acc else (r_role == "admin"),
        "catatan_skenario": (acc.catatan_skenario or "") if acc else "",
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
    nid: str = Field(..., description="NID pegawai / username SSO")
    role: str = Field("viewer", description="admin / staff / manajemen / viewer")
    monitoring_role: Optional[str] = Field(None, description="Role portal Monitoring (opsional, alias role)")
    reservasi_role: Optional[str] = Field(None, description="Role portal Manajemen TDC (opsional)")
    fullname: Optional[str] = Field(None, description="Nama lengkap (opsional, untuk buat pegawai otomatis)")
    email: Optional[str] = Field(None, description="Alamat email korporat (opsional)")
    unit_kerja: Optional[str] = Field(None, description="Unit kerja / bidang (opsional)")
    catatan_skenario: Optional[str] = Field(None, description="Catatan peran / skenario (opsional)")
    can_approve_reservasi: Optional[bool] = Field(None, description="Hak approve reservasi ruangan")
    can_manage_master: Optional[bool] = Field(None, description="Hak kelola master & sistem TDC")
    password: Optional[str] = Field(None, description="Password kustom awal (opsional, jika kosong di-generate acak)")


class ResetPasswordRequest(BaseModel):
    password: Optional[str] = Field(None, description="Password baru yang ditentukan admin (opsional, jika kosong dibuat acak)")


class UpdateUserRequest(BaseModel):
    role: Optional[str] = None
    monitoring_role: Optional[str] = None
    reservasi_role: Optional[str] = None
    is_active: Optional[bool] = None
    fullname: Optional[str] = None
    email: Optional[str] = None
    unit_kerja: Optional[str] = None
    password: Optional[str] = None
    can_approve_reservasi: Optional[bool] = None
    can_manage_master: Optional[bool] = None
    catatan_skenario: Optional[str] = None


class ApproveAccountRequestPayload(BaseModel):
    role: str = "viewer"
    catatan: Optional[str] = None


class RejectAccountRequestPayload(BaseModel):
    catatan: Optional[str] = None


class ProfileRequestDecisionPayload(BaseModel):
    catatan: Optional[str] = None


def lookup_pegawai_by_nid_for_user(db: Session, nid: str, suggest: bool = False) -> Dict[str, Any]:
    """Lookup pegawai resmi berdasarkan NID untuk auto-fill pembuatan akun (nama verbatim)."""
    from services.sertifikasi_service import escape_like

    nid_u = (nid or "").strip().upper()
    if not nid_u:
        return {"status": True, "found": False, "is_synthetic": False, "pegawai": None, "suggestions": []}
    if is_synthetic_nid(nid_u):
        return {
            "status": True,
            "found": False,
            "is_synthetic": True,
            "pegawai": None,
            "suggestions": [],
            "message": "Pegawai tanpa NID resmi (NON-NID) tidak dapat dibuatkan akun login.",
        }

    peg = (
        db.query(Pegawai)
        .options(joinedload(Pegawai.jabatan))
        .filter(func.upper(Pegawai.nid) == nid_u, Pegawai.deleted_at.is_(None))
        .first()
    )

    suggestions = []
    if suggest and len(nid_u) >= 2:
        pat = f"%{escape_like(nid_u)}%"
        s_rows = (
            db.query(Pegawai)
            .filter(
                Pegawai.deleted_at.is_(None),
                ~Pegawai.nid.ilike("NON-NID-%"),
                or_(Pegawai.nid.ilike(pat, escape="\\"), Pegawai.nama_lengkap.ilike(pat, escape="\\")),
            )
            .order_by(Pegawai.nid.asc())
            .limit(10)
            .all()
        )
        for sp in s_rows:
            s_em = "" if is_placeholder_email(sp.email_korporat) else format_email_display(sp.email_korporat, "")
            suggestions.append({
                "nid": sp.nid,
                "nama_lengkap": sp.nama_lengkap,
                "unit_kerja": sp.unit_kerja or "",
                "email_korporat": s_em,
                "default_email": s_em or make_default_corp_email(sp.nid),
            })

    if not peg:
        return {
            "status": True,
            "found": False,
            "is_synthetic": False,
            "has_account": False,
            "pegawai": None,
            "default_email": make_default_corp_email(nid_u),
            "suggestions": suggestions,
        }

    existing_u = (
        db.query(User.id_user)
        .filter(User.id_pegawai == peg.id_pegawai, User.deleted_at.is_(None))
        .first()
    )
    disp_email = "" if is_placeholder_email(peg.email_korporat) else format_email_display(peg.email_korporat, "")
    default_email = disp_email or make_default_corp_email(peg.nid)
    return {
        "status": True,
        "found": True,
        "is_synthetic": False,
        "has_account": bool(existing_u),
        "pegawai": {
            "id_pegawai": peg.id_pegawai,
            "nid": peg.nid,
            "nama_lengkap": peg.nama_lengkap,
            "unit_kerja": peg.unit_kerja or "Divisi TDC",
            "nama_jabatan": peg.jabatan.nama_jabatan if peg.jabatan else "",
            "email_korporat": disp_email,
            "default_email": default_email,
        },
        "default_email": default_email,
        "suggestions": suggestions,
    }


@router.get("/lookup-pegawai", summary="Cari data pegawai berdasarkan NID untuk auto-fill akun (Admin)")
def lookup_pegawai_endpoint(
    nid: str = "",
    suggest: bool = False,
    db: Session = Depends(get_db),
    _: Dict[str, Any] = Depends(require_admin),
):
    return lookup_pegawai_by_nid_for_user(db, nid, suggest=suggest)


@router.get("", summary="Daftar akun login & peta peran dual-portal")
def list_users(db: Session = Depends(get_db), _: Dict[str, Any] = Depends(require_admin)):
    rows = (
        db.query(User, PortalUserAccess)
        .outerjoin(Pegawai, User.id_pegawai == Pegawai.id_pegawai)
        .outerjoin(PortalUserAccess, User.id_user == PortalUserAccess.id_user)
        .options(contains_eager(User.pegawai))
        .filter(User.deleted_at.is_(None))
        .order_by(User.id_user.asc())
        .all()
    )
    return {
        "status": "success",
        "total": len(rows),
        "data": [_user_dict(u, acc) for u, acc in rows],
    }


@router.post("", status_code=status.HTTP_201_CREATED, summary="Buat akun login SSO (dual-role)")
def create_user(payload: CreateUserRequest, request: Request, db: Session = Depends(get_db), current_user: Dict[str, Any] = Depends(require_admin)):
    role = (payload.monitoring_role or payload.role or "viewer").strip().lower()
    if role not in ROLES:
        raise HTTPException(status_code=400, detail=f"Role harus salah satu dari: {', '.join(ROLES)}.")

    r_role = (payload.reservasi_role or (role if role in RESERVASI_ROLES else "viewer")).strip().lower()
    if r_role not in RESERVASI_ROLES:
        raise HTTPException(status_code=400, detail=f"Role Manajemen TDC harus salah satu dari: {', '.join(RESERVASI_ROLES)}.")

    nid = payload.nid.strip().upper()
    if not nid:
        raise HTTPException(status_code=400, detail="NID / Username wajib diisi.")
    if is_synthetic_nid(nid):
        raise HTTPException(
            status_code=400,
            detail="Pegawai tanpa NID resmi (NON-NID) tidak dapat diberi akun login. Promosikan ke NID resmi terlebih dahulu.",
        )

    custom_pw = payload.password.strip() if (payload.password and payload.password.strip()) else None
    if custom_pw:
        pwd_err = validate_password_policy(custom_pw)
        if pwd_err:
            raise HTTPException(status_code=400, detail=pwd_err)

    peg = db.query(Pegawai).filter(Pegawai.nid == nid, Pegawai.deleted_at.is_(None)).first()
    email_clean = normalize_email_address(payload.email or "", nid=nid)
    if email_clean and is_placeholder_email(email_clean):
        raise HTTPException(status_code=400, detail="Email placeholder (.invalid) tidak dapat digunakan untuk akun login.")

    if not peg:
        if not (payload.fullname and payload.fullname.strip()):
            raise HTTPException(status_code=404, detail=f"Pegawai dengan NID {nid} belum terdaftar.")
        if email_clean:
            dup_email = db.query(Pegawai).filter(
                func.lower(Pegawai.email_korporat) == email_clean.lower(),
                Pegawai.deleted_at.is_(None),
            ).first()
            if dup_email:
                raise HTTPException(status_code=400, detail="Email sudah digunakan oleh akun lain.")
            final_email = email_clean
        else:
            existing_emails = {
                (r[0] or "").lower(): r[1].upper()
                for r in db.query(Pegawai.email_korporat, Pegawai.nid).all()
                if r[0]
            }
            final_email = make_default_corp_email(nid, existing_emails)
        j_default = db.query(KodeJabatan).order_by(KodeJabatan.id_jabatan.asc()).first()
        if not j_default:
            j_default = KodeJabatan(
                kode_jabatan="JBT-TDC-GEN",
                nama_jabatan="Pegawai / Operator TDC",
                unit_bidang="Divisi TDC",
            )
            db.add(j_default)
            db.flush()
        peg = Pegawai(
            nid=nid,
            nama_lengkap=payload.fullname.strip(),
            id_jabatan=j_default.id_jabatan,
            email_korporat=final_email,
            unit_kerja=(payload.unit_kerja or "Divisi TDC").strip(),
            status_aktif=1,
        )
        db.add(peg)
        db.flush()
    else:
        if email_clean and email_clean.lower() != (peg.email_korporat or "").strip().lower():
            dup_email = db.query(Pegawai).filter(
                func.lower(Pegawai.email_korporat) == email_clean.lower(),
                Pegawai.id_pegawai != peg.id_pegawai,
                Pegawai.deleted_at.is_(None),
            ).first()
            if dup_email:
                raise HTTPException(status_code=400, detail="Email sudah digunakan oleh akun lain.")
            peg.email_korporat = email_clean
        elif not email_clean and is_placeholder_email(peg.email_korporat):
            existing_emails = {
                (r[0] or "").lower(): r[1].upper()
                for r in db.query(Pegawai.email_korporat, Pegawai.nid).all()
                if r[0]
            }
            peg.email_korporat = make_default_corp_email(peg.nid, existing_emails)
        if payload.fullname and payload.fullname.strip():
            peg.nama_lengkap = payload.fullname.strip()
        if payload.unit_kerja and payload.unit_kerja.strip():
            peg.unit_kerja = payload.unit_kerja.strip()

    existing_u = db.query(User).filter(User.id_pegawai == peg.id_pegawai).first()
    if existing_u and existing_u.deleted_at is None:
        raise HTTPException(status_code=409, detail="Pegawai ini sudah memiliki akun.")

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
    db.flush()

    wants_portal_access = (
        payload.reservasi_role is not None
        or payload.can_approve_reservasi is not None
        or payload.can_manage_master is not None
        or (payload.catatan_skenario is not None and bool(payload.catatan_skenario.strip()))
    )
    acc = db.query(PortalUserAccess).filter(PortalUserAccess.id_user == user.id_user).first()
    if wants_portal_access or acc is not None:
        can_approve = (
            (1 if payload.can_approve_reservasi else 0)
            if payload.can_approve_reservasi is not None
            else (1 if r_role in ("admin", "staff") else 0)
        )
        can_master = (
            (1 if payload.can_manage_master else 0)
            if payload.can_manage_master is not None
            else (1 if r_role == "admin" else 0)
        )
        if not acc:
            acc = PortalUserAccess(
                id_user=user.id_user,
                username_nid=peg.nid,
                reservasi_role=r_role,
                can_approve_reservasi=can_approve,
                can_manage_master=can_master,
                catatan_skenario=(payload.catatan_skenario or "").strip(),
            )
            db.add(acc)
        else:
            acc.username_nid = peg.nid
            acc.reservasi_role = r_role
            acc.can_approve_reservasi = can_approve
            acc.can_manage_master = can_master
            if payload.catatan_skenario is not None:
                acc.catatan_skenario = payload.catatan_skenario.strip()

    record_audit(
        "BUAT_AKUN",
        "Akun",
        peg.nid,
        f"Membuat akun SSO Monitoring={role}, TDC={r_role} untuk {peg.nama_lengkap} ({peg.nid})",
        current_user,
        request=request,
        db=db,
    )
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail=f"Akun dengan NID {peg.nid} sudah terdaftar.")
    db.refresh(user)
    if acc:
        db.refresh(acc)
    broadcast_event("users_updated", {"user_id": user.id_user})
    return {
        "status": "success",
        "message": "Akun dibuat. Sampaikan password ke pemilik akun.",
        "data": _user_dict(user, acc),
        "password_sementara": temp,
        "is_custom": bool(custom_pw),
    }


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
    from models import AccountRequest

    req = db.query(AccountRequest).filter(AccountRequest.id == req_id).first()
    if not req:
        raise HTTPException(status_code=404, detail="Permintaan akun tidak ditemukan.")
    if req.status != "pending":
        raise HTTPException(status_code=400, detail=f"Permintaan akun sudah diproses ({req.status}).")
    if is_synthetic_nid(req.nid):
        raise HTTPException(status_code=400, detail="Permintaan akun dengan NID sintetis (NON-NID) tidak dapat disetujui.")
    if is_placeholder_email(req.email):
        raise HTTPException(status_code=400, detail="Permintaan akun dengan email placeholder (.invalid) tidak dapat disetujui.")

    target_role = (payload.role if payload and payload.role else req.requested_role or "viewer").strip().lower()
    if target_role not in ROLES:
        raise HTTPException(status_code=400, detail=f"Role harus salah satu dari: {', '.join(ROLES)}")

    if db.query(User).filter(func.upper(User.username_nid) == req.nid.upper(), User.deleted_at.is_(None)).first():
        raise HTTPException(status_code=409, detail=f"Akun dengan NID '{req.nid}' sudah terdaftar.")

    peg = db.query(Pegawai).filter(func.upper(Pegawai.nid) == req.nid.upper()).first()
    if peg is not None:
        if db.query(Pegawai).filter(
            func.lower(Pegawai.email_korporat) == req.email.lower(),
            Pegawai.id_pegawai != peg.id_pegawai,
            Pegawai.deleted_at.is_(None),
        ).first():
            raise HTTPException(status_code=409, detail=f"Email '{req.email}' sudah dipakai pegawai lain.")
        if peg.deleted_at is not None:
            peg.deleted_at = None
            peg.status_aktif = 1
        peg.nama_lengkap = req.fullname
        peg.email_korporat = req.email.strip().lower()
        if req.unit_kerja and req.unit_kerja.strip():
            peg.unit_kerja = req.unit_kerja.strip()
        db.flush()
    else:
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

    existing_u = db.query(User).filter(
        or_(User.id_pegawai == peg.id_pegawai, func.upper(User.username_nid) == req.nid.upper())
    ).first()
    if existing_u is not None:
        if existing_u.deleted_at is None:
            raise HTTPException(status_code=409, detail=f"Akun dengan NID '{req.nid}' sudah terdaftar.")
        existing_u.id_pegawai = peg.id_pegawai
        existing_u.username_nid = peg.nid
        existing_u.password_hash = req.password_hash
        existing_u.role = target_role
        existing_u.is_active = 1
        existing_u.deleted_at = None
        user = existing_u
    else:
        user = User(
            id_pegawai=peg.id_pegawai,
            username_nid=peg.nid,
            password_hash=req.password_hash,
            role=target_role,
            is_active=1,
        )
        db.add(user)
    db.flush()
    can_app_res = 1 if target_role in ("admin", "staff") else 0
    can_mgr = 1 if target_role == "admin" else 0
    acc = db.query(PortalUserAccess).filter(PortalUserAccess.id_user == user.id_user).first()
    if acc is not None:
        acc.username_nid = user.username_nid
        acc.reservasi_role = target_role
        acc.can_approve_reservasi = can_app_res
        acc.can_manage_master = can_mgr
        acc.catatan_skenario = "Disetujui Admin dari permintaan registrasi"
    else:
        acc = PortalUserAccess(
            id_user=user.id_user,
            username_nid=user.username_nid,
            reservasi_role=target_role,
            can_approve_reservasi=can_app_res,
            can_manage_master=can_mgr,
            catatan_skenario="Disetujui Admin dari permintaan registrasi",
        )
        db.add(acc)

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
    broadcast_event("users_updated", {"user_id": user.id_user})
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
        "data": _user_dict(user, acc),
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
    if is_synthetic_nid(req.nid):
        raise HTTPException(status_code=400, detail="Permintaan akun dengan NID sintetis (NON-NID) tidak dapat disetujui.")
    if is_placeholder_email(req.email):
        raise HTTPException(status_code=400, detail="Permintaan akun dengan email placeholder (.invalid) tidak dapat disetujui.")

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


# ------------------------------------------------------------------ Persetujuan Perubahan Profil Mandiri (Semua Role)
@router.get("/profile-requests", summary="Daftar permintaan perubahan profil pegawai (Khusus Admin)")
def list_profile_change_requests(
    status_filter: str = "pending",
    limit: int = 50,
    offset: int = 0,
    db: Session = Depends(get_db),
    _user: Dict[str, Any] = Depends(require_admin),
):
    from models import ProfileChangeRequest

    limit = max(1, min(int(limit or 50), 200))
    offset = max(0, int(offset or 0))
    q = db.query(ProfileChangeRequest)
    if status_filter and status_filter != "all":
        q = q.filter(ProfileChangeRequest.status == status_filter)
    total = q.count()
    pending_count = db.query(ProfileChangeRequest).filter(ProfileChangeRequest.status == "pending").count()
    items = q.order_by(ProfileChangeRequest.created_at.desc(), ProfileChangeRequest.id.desc()).offset(offset).limit(limit).all()
    return {
        "status": "success",
        "total": total,
        "pending_count": pending_count,
        "data": [it.to_dict() for it in items],
    }


@router.post("/profile-requests/{req_id}/approve", summary="Setujui permintaan perubahan profil pegawai (Khusus Admin)")
def approve_profile_change_request(
    req_id: int,
    request: Request,
    payload: Optional[ProfileRequestDecisionPayload] = None,
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_admin),
):
    from models import ProfileChangeRequest

    req = db.query(ProfileChangeRequest).filter(ProfileChangeRequest.id == req_id).first()
    if not req:
        raise HTTPException(status_code=404, detail="Permintaan perubahan profil tidak ditemukan.")
    if req.status != "pending":
        raise HTTPException(status_code=400, detail=f"Permintaan perubahan profil sudah diproses ({req.status}).")

    user = db.query(User).filter(User.id_user == req.id_user, User.deleted_at.is_(None)).first()
    peg = db.query(Pegawai).filter(Pegawai.id_pegawai == req.id_pegawai, Pegawai.deleted_at.is_(None)).first()
    if not user or not peg:
        raise HTTPException(status_code=404, detail="Akun atau data pegawai terkait tidak ditemukan / sudah nonaktif.")

    applied_changes = []
    if req.requested_email:
        new_em = req.requested_email.strip().lower()
        if is_placeholder_email(new_em):
            raise HTTPException(status_code=400, detail="Email placeholder (.invalid) tidak dapat disetujui.")
        dup_em = db.query(Pegawai).filter(
            func.lower(Pegawai.email_korporat) == new_em,
            Pegawai.id_pegawai != peg.id_pegawai,
            Pegawai.deleted_at.is_(None),
        ).first()
        if dup_em:
            raise HTTPException(status_code=409, detail=f"Email '{new_em}' sudah digunakan oleh pegawai lain.")
        applied_changes.append(f"Email: '{peg.email_korporat}' → '{new_em}'")
        peg.email_korporat = new_em

    if req.requested_nama:
        new_nm = req.requested_nama.strip()
        applied_changes.append(f"Nama: '{peg.nama_lengkap}' → '{new_nm}'")
        peg.nama_lengkap = new_nm[:150]

    if req.requested_nid:
        new_nid = req.requested_nid.strip().upper()
        if is_synthetic_nid(new_nid) or new_nid == "ADMIN":
            raise HTTPException(status_code=400, detail=f"NID '{new_nid}' tidak dapat disetujui.")
        dup_u = db.query(User).filter(func.upper(User.username_nid) == new_nid, User.id_user != user.id_user).first()
        dup_p = db.query(Pegawai).filter(func.upper(Pegawai.nid) == new_nid, Pegawai.id_pegawai != peg.id_pegawai).first()
        if dup_u or dup_p:
            raise HTTPException(status_code=409, detail=f"NID '{new_nid}' sudah digunakan oleh akun/pegawai lain.")
        applied_changes.append(f"NID: '{user.username_nid}' → '{new_nid}'")
        peg.nid = new_nid
        user.username_nid = new_nid
        acc = db.query(PortalUserAccess).filter(PortalUserAccess.id_user == user.id_user).first()
        if acc:
            acc.username_nid = new_nid

    req.status = "approved"
    req.catatan_admin = (payload.catatan or "").strip() if payload and payload.catatan else None
    req.reviewed_by = current_user.get("username_nid") or "ADMIN"
    req.reviewed_at = now_utc_naive()

    record_audit(
        "APPROVE_UBAH_PROFIL",
        "ProfileChangeRequest",
        user.username_nid,
        f"Admin menyetujui ubah profil #{req.id}: {'; '.join(applied_changes)}",
        current_user,
        request=request,
        db=db,
    )
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="NID atau email bentrok dengan data pegawai/akun lain.")
    invalidate_account_cache(user.id_user)
    broadcast_event("users_updated", {"user_id": user.id_user})
    broadcast_event("profile_requests_updated", {"user_id": user.id_user, "request_id": req.id})
    return {
        "status": "success",
        "message": f"Perubahan profil untuk '{user.username_nid}' disetujui dan langsung aktif.",
        "data": req.to_dict(),
    }


@router.post("/profile-requests/{req_id}/reject", summary="Tolak permintaan perubahan profil pegawai (Khusus Admin)")
def reject_profile_change_request(
    req_id: int,
    request: Request,
    payload: Optional[ProfileRequestDecisionPayload] = None,
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_admin),
):
    from models import ProfileChangeRequest

    req = db.query(ProfileChangeRequest).filter(ProfileChangeRequest.id == req_id).first()
    if not req:
        raise HTTPException(status_code=404, detail="Permintaan perubahan profil tidak ditemukan.")
    if req.status != "pending":
        raise HTTPException(status_code=400, detail=f"Permintaan perubahan profil sudah diproses ({req.status}).")

    req.status = "rejected"
    req.catatan_admin = (payload.catatan or "").strip() if payload and payload.catatan else None
    req.reviewed_by = current_user.get("username_nid") or "ADMIN"
    req.reviewed_at = now_utc_naive()

    record_audit(
        "REJECT_UBAH_PROFIL",
        "ProfileChangeRequest",
        req.current_nid,
        f"Admin menolak pengajuan ubah profil #{req.id}",
        current_user,
        request=request,
        db=db,
    )
    db.commit()
    broadcast_event("profile_requests_updated", {"user_id": req.id_user, "request_id": req.id})
    return {"status": "success", "message": f"Permintaan perubahan profil '{req.current_nid}' ditolak."}


# Memperbarui profil, dual-role RBAC, status aktif, & password dengan proteksi anti-self-lock & anti-privilege-drift
@router.put("/{nid}", summary="Ubah profil, dual-role, password, atau status aktif akun")
def update_user(nid: str, payload: UpdateUserRequest, request: Request, db: Session = Depends(get_db),
                current_user: Dict[str, Any] = Depends(require_admin)):
    user = _get_user(db, nid)
    peg = user.pegawai
    is_self = int(current_user.get("id_user", -1)) == user.id_user
    old_role = user.role

    if payload.email is not None and peg:
        email_clean = normalize_email_address(payload.email, nid=peg.nid)
        if email_clean:
            if is_placeholder_email(email_clean):
                raise HTTPException(status_code=400, detail="Email placeholder (.invalid) tidak dapat digunakan.")
            dup = db.query(Pegawai).filter(
                func.lower(Pegawai.email_korporat) == email_clean.lower(),
                Pegawai.id_pegawai != peg.id_pegawai,
                Pegawai.deleted_at.is_(None),
            ).first()
            if dup:
                raise HTTPException(status_code=400, detail="Email sudah digunakan oleh akun lain.")
            peg.email_korporat = email_clean
        else:
            existing_emails = {
                (r[0] or "").lower(): r[1].upper()
                for r in db.query(Pegawai.email_korporat, Pegawai.nid).all()
                if r[0]
            }
            peg.email_korporat = make_default_corp_email(peg.nid, existing_emails)
    if payload.fullname is not None and peg and payload.fullname.strip():
        peg.nama_lengkap = payload.fullname.strip()
    if payload.unit_kerja is not None and peg:
        peg.unit_kerja = payload.unit_kerja.strip()

    if payload.password is not None and payload.password.strip():
        pwd = payload.password.strip()
        pwd_err = validate_password_policy(pwd)
        if pwd_err:
            raise HTTPException(status_code=400, detail=pwd_err)
        user.password_hash = hash_password(pwd)

    raw_m_role = payload.monitoring_role if payload.monitoring_role is not None else payload.role
    if raw_m_role is not None:
        role = raw_m_role.strip().lower()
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

    acc = db.query(PortalUserAccess).filter(PortalUserAccess.id_user == user.id_user).first()
    cur_r_role = (acc.reservasi_role if acc and acc.reservasi_role in RESERVASI_ROLES else (old_role if old_role in RESERVASI_ROLES else "viewer")) or "viewer"

    if payload.reservasi_role is not None:
        new_r_role = payload.reservasi_role.strip().lower()
        if new_r_role not in RESERVASI_ROLES:
            raise HTTPException(status_code=400, detail=f"Role Manajemen TDC harus salah satu dari: {', '.join(RESERVASI_ROLES)}.")
        if new_r_role != "admin" and cur_r_role == "admin":
            if is_self:
                raise HTTPException(status_code=400, detail="Anda tidak dapat menurunkan akses Administrator TDC akun Anda sendiri.")
            if user.is_active and _count_active_reservasi_admins(db) <= 1:
                raise HTTPException(status_code=400, detail="Tidak dapat menurunkan satu-satunya Administrator TDC yang aktif.")
        if not acc:
            acc = PortalUserAccess(
                id_user=user.id_user,
                username_nid=user.username_nid,
                reservasi_role=new_r_role,
                can_approve_reservasi=1 if new_r_role in ("admin", "staff") else 0,
                can_manage_master=1 if new_r_role == "admin" else 0,
            )
            db.add(acc)
        else:
            acc.reservasi_role = new_r_role
            acc.can_approve_reservasi = 1 if new_r_role in ("admin", "staff") else 0
            acc.can_manage_master = 1 if new_r_role == "admin" else 0
    else:
        # Sinkronisasi PortalUserAccess saat role diturunkan atau akun dinonaktifkan (anti-privilege-drift)
        if acc:
            if not user.is_active:
                acc.can_approve_reservasi = 0
                acc.can_manage_master = 0
            elif raw_m_role is not None and _ROLE_RANK.get(user.role, 0) < _ROLE_RANK.get(old_role, 0):
                if _ROLE_RANK.get(acc.reservasi_role or "viewer", 0) > _ROLE_RANK.get(user.role, 0):
                    acc.reservasi_role = user.role
                    acc.can_approve_reservasi = 1 if user.role in ("admin", "staff") else 0
                    acc.can_manage_master = 1 if user.role == "admin" else 0

    wants_acc_field = (
        payload.can_approve_reservasi is not None
        or payload.can_manage_master is not None
        or payload.catatan_skenario is not None
    )
    if wants_acc_field and not acc:
        r_init = cur_r_role
        acc = PortalUserAccess(
            id_user=user.id_user,
            username_nid=user.username_nid,
            reservasi_role=r_init,
            can_approve_reservasi=1 if r_init in ("admin", "staff") else 0,
            can_manage_master=1 if r_init == "admin" else 0,
        )
        db.add(acc)

    if acc:
        if payload.can_approve_reservasi is not None:
            acc.can_approve_reservasi = 1 if payload.can_approve_reservasi else 0
        if payload.can_manage_master is not None:
            acc.can_manage_master = 1 if payload.can_manage_master else 0
        if payload.catatan_skenario is not None:
            acc.catatan_skenario = payload.catatan_skenario.strip()
        if not user.is_active:
            acc.can_approve_reservasi = 0
            acc.can_manage_master = 0

    effective_r_role = (acc.reservasi_role if acc else user.role) or "viewer"
    record_audit(
        "UBAH_AKUN",
        "Akun",
        user.username_nid,
        f"Monitoring={user.role}, TDC={effective_r_role}, aktif={'ya' if user.is_active else 'tidak'}",
        current_user,
        request=request,
        db=db,
    )
    db.commit()
    db.refresh(user)
    if acc:
        db.refresh(acc)
    invalidate_account_cache(user.id_user)
    broadcast_event("users_updated", {"user_id": user.id_user})
    return {"status": "success", "message": "Akun SSO & dual-role berhasil diperbarui.", "data": _user_dict(user, acc)}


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
    broadcast_event("users_updated", {"user_id": user.id_user, "deleted": True})
    return {"status": "success", "soft_delete": True, "message": f"Pengguna '{user.username_nid}' berhasil dihapus."}


@router.post("/{nid}/reset-password", summary="Reset atau atur ulang password akun (kustom atau acak)")
def reset_password(nid: str, request: Request, payload: Optional[ResetPasswordRequest] = None, db: Session = Depends(get_db), current_user: Dict[str, Any] = Depends(require_admin)):
    user = _get_user(db, nid)
    custom_pw = payload.password.strip() if (payload and payload.password and payload.password.strip()) else None
    if custom_pw:
        pwd_err = validate_password_policy(custom_pw)
        if pwd_err:
            raise HTTPException(status_code=400, detail=pwd_err)
        final_pw = custom_pw
        audit_msg = "Password diatur kustom oleh Admin (sesi lama dicabut)"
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
