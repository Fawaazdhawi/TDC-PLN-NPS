# ============================================================================
# KATEGORI        : BACKEND CONTROLLER - MANAJEMEN USER DUAL-PORTAL TDC
# FUNGSI          : CRUD akun SSO terpadu lintas public.users (Monitoring) dan
#                   reservasi.portal_user_access (Manajemen TDC) dengan isolasi role.
# CARI            : [CARI: user dual-portal, PortalUserAccess, kelola user TDC, hak akses reservasi]
# TITIK UBAH UTAMA: _require_monitoring_admin, list_users, create_user, update_user, delete_user
# ============================================================================

"""
Manajemen Pengguna Terpadu (Dual-Role SSO Controller)
Menghubungkan `public.users JOIN public.pegawai` (Website Monitoring)
dengan `reservasi.portal_user_access` (Manajemen TDC Control Room).
"""

from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import case, func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, contains_eager

from config.database import get_db
from config.settings import settings
from config.timeutil import now_utc_naive
from models import User, Pegawai, KodeJabatan
from models.tdc_reservasi import PortalUserAccess
from services.auth_service import hash_password, validate_password_policy, RESERVASI_ROLE_LABELS
from services.rbac_middleware import require_reservasi_admin, invalidate_account_cache
from services.audit_service import record_audit
from services.nid_utils import (
    format_email_display,
    is_placeholder_email,
    is_synthetic_nid,
    make_default_corp_email,
    normalize_email_address,
)
from services.reservasi.realtime import broadcast_event

router = APIRouter(tags=["Manajemen TDC - User & Dual Role"])

VALID_ROLES = {"admin", "staff", "manajemen", "viewer"}
VALID_MONITORING_ROLES = VALID_ROLES | {"viewer_all"}
GROUP_MAP = {
    1: ("admin", "Administrator TDC"),
    2: ("viewer", "Pengguna / Viewer"),
    3: ("staff", "Staff Operator TDC"),
    4: ("manajemen", "Manajemen (Read-Only)"),
}
ROLE_TO_GROUP = {"admin": 1, "viewer": 2, "staff": 3, "manajemen": 4}


def _require_monitoring_admin(actor: dict, action_desc: str) -> None:
    """Isolasi dual-portal: mutasi public.users (role/password/aktif/hapus) wajib monitoring_role == 'admin'."""
    if str(actor.get("monitoring_role") or actor.get("role") or "").strip().lower() != "admin":
        raise HTTPException(
            status_code=403,
            detail=(
                f"Akses ditolak: {action_desc} hanya diizinkan bagi Administrator Monitoring "
                "(monitoring_role=admin). Admin Portal Reservasi hanya dapat mengelola hak akses PortalUserAccess."
            ),
        )


def _count_active_monitoring_admins(db: Session) -> int:
    return db.query(User).filter(User.role == "admin", User.is_active == 1, User.deleted_at.is_(None)).count()


def _count_active_reservasi_admins(db: Session) -> int:
    effective_role = case(
        (PortalUserAccess.reservasi_role.in_(list(VALID_ROLES)), PortalUserAccess.reservasi_role),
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


class UnifiedUserCreateRequest(BaseModel):
    username: Optional[str] = None
    nid: Optional[str] = None
    password: str
    email: Optional[str] = ""
    fullname: Optional[str] = ""
    unit_kerja: Optional[str] = "Divisi TDC"
    user_type: Optional[int] = None
    is_active: Optional[int] = 1
    group_id: Optional[int] = None
    monitoring_role: Optional[str] = None
    reservasi_role: Optional[str] = None
    catatan_skenario: Optional[str] = ""


class UnifiedUserUpdateRequest(BaseModel):
    email: Optional[str] = None
    fullname: Optional[str] = None
    unit_kerja: Optional[str] = None
    password: Optional[str] = None
    user_type: Optional[int] = None
    is_active: Optional[int] = None
    group_id: Optional[int] = None
    monitoring_role: Optional[str] = None
    reservasi_role: Optional[str] = None
    can_approve_reservasi: Optional[int] = None
    can_manage_master: Optional[int] = None
    catatan_skenario: Optional[str] = None


# Lookup pegawai resmi berdasarkan NID untuk auto-fill pembuatan akun (nama verbatim)
@router.get("/api/user/lookup-pegawai", summary="Cari Data Pegawai Berdasarkan NID (Admin)")
def lookup_pegawai_tdc(
    nid: str = "",
    suggest: bool = False,
    db: Session = Depends(get_db),
    admin=Depends(require_reservasi_admin),
):
    from controllers.user_controller import lookup_pegawai_by_nid_for_user
    return lookup_pegawai_by_nid_for_user(db, nid, suggest=suggest)


# Daftar pengguna aktif beserta pemetaan role Monitoring vs Manajemen TDC
@router.get("/api/user", summary="Daftar Pengguna & Peta Peran Dual-Portal (Admin)")
def list_users(db: Session = Depends(get_db), admin=Depends(require_reservasi_admin)):
    rows = (
        db.query(User, PortalUserAccess)
        .join(Pegawai, User.id_pegawai == Pegawai.id_pegawai)
        .outerjoin(PortalUserAccess, User.id_user == PortalUserAccess.id_user)
        .options(contains_eager(User.pegawai))
        .filter(User.deleted_at.is_(None))
        .order_by(User.id_user.asc())
        .all()
    )

    result = []
    for u, acc in rows:
        peg = u.pegawai
        r_role = (acc.reservasi_role if acc and acc.reservasi_role in VALID_ROLES else u.role) or "viewer"
        gid = ROLE_TO_GROUP.get(r_role, 2)
        gname = RESERVASI_ROLE_LABELS.get(r_role, "Pengguna / Pegawai")
        result.append({
            "user_id": u.id_user,
            "nid": u.username_nid,
            "username": u.username_nid,
            "email": "" if (peg and is_placeholder_email(peg.email_korporat)) else (format_email_display(peg.email_korporat, "") if peg else ""),
            "fullname": peg.nama_lengkap if peg else u.username_nid,
            "unit_kerja": peg.unit_kerja if peg else "Divisi TDC",
            "monitoring_role": u.role,
            "reservasi_role": r_role,
            "can_approve_reservasi": bool(acc.can_approve_reservasi) if acc else (r_role in ("admin", "staff")),
            "can_manage_master": bool(acc.can_manage_master) if acc else (r_role == "admin"),
            "catatan_skenario": acc.catatan_skenario if acc else "",
            "user_type": 1 if r_role in ("admin", "staff") else 2,
            "group_id": gid,
            "group_name": gname,
            "is_active": u.is_active,
            "last_logged_in": u.last_login.strftime("%Y-%m-%d %H:%M:%S") if u.last_login else "-",
            "created_at": u.created_at.strftime("%Y-%m-%d %H:%M:%S") if u.created_at else None,
        })
    return {"status": True, "message": "Data pengguna SSO berhasil dimuat", "data": result}


@router.post("/api/user/save", summary="Tambah Pengguna SSO Baru via NID (Admin Monitoring)")
def create_user(payload: UnifiedUserCreateRequest, request: Request, db: Session = Depends(get_db), admin=Depends(require_reservasi_admin)):
    _require_monitoring_admin(admin, "Pembuatan akun baru pada public.users")
    uname = (payload.nid or payload.username or "").strip().upper()
    pwd = (payload.password or "").strip()
    if not uname:
        raise HTTPException(status_code=400, detail="NID wajib diisi")
    if is_synthetic_nid(uname):
        raise HTTPException(status_code=400, detail="Pegawai tanpa NID resmi (NON-NID) tidak dapat diberi akun login.")
    pwd_err = validate_password_policy(pwd)
    if pwd_err:
        raise HTTPException(status_code=400, detail=pwd_err)

    existing_u = db.query(User).filter(User.username_nid == uname).first()
    if existing_u and existing_u.deleted_at is None:
        raise HTTPException(status_code=400, detail="NID sudah digunakan oleh akun lain")

    email_clean = normalize_email_address(payload.email or "", nid=uname)
    if email_clean and is_placeholder_email(email_clean):
        raise HTTPException(status_code=400, detail="Email placeholder (.invalid) tidak dapat digunakan untuk akun login.")

    r_role = (payload.reservasi_role or "").strip().lower()
    if r_role not in VALID_ROLES:
        r_role = GROUP_MAP.get(payload.group_id or 2, ("viewer", ""))[0]
    m_role = (payload.monitoring_role or "").strip().lower()
    if m_role not in VALID_MONITORING_ROLES:
        m_role = r_role

    peg = db.query(Pegawai).filter(Pegawai.nid == uname).first()
    if email_clean:
        dup_q = db.query(Pegawai).filter(
            func.lower(Pegawai.email_korporat) == email_clean.lower(),
            Pegawai.deleted_at.is_(None),
        )
        if peg is not None:
            dup_q = dup_q.filter(Pegawai.id_pegawai != peg.id_pegawai)
        if dup_q.first():
            raise HTTPException(status_code=400, detail="Email sudah digunakan oleh akun lain")

    if not peg:
        if email_clean:
            final_email = email_clean
        else:
            existing_emails = {
                (r[0] or "").lower(): r[1].upper()
                for r in db.query(Pegawai.email_korporat, Pegawai.nid).all()
                if r[0]
            }
            final_email = make_default_corp_email(uname, existing_emails)
        j_default = db.query(KodeJabatan).order_by(KodeJabatan.id_jabatan.asc()).first()
        if not j_default:
            j_default = KodeJabatan(
                kode_jabatan="JBT-UMUM-01",
                nama_jabatan="Pegawai / Pengguna Layanan TDC",
                divisi_unit="Divisi TDC",
                level_struktural="Staf",
            )
            db.add(j_default)
            db.flush()
        peg = Pegawai(
            nid=uname,
            nama_lengkap=(payload.fullname or uname).strip(),
            id_jabatan=j_default.id_jabatan,
            email_korporat=final_email,
            unit_kerja=(payload.unit_kerja or "Divisi TDC").strip(),
            status_aktif=1,
        )
        db.add(peg)
        db.flush()
    else:
        if email_clean:
            peg.email_korporat = email_clean
        elif is_placeholder_email(peg.email_korporat):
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

    if existing_u is not None:
        existing_u.password_hash = hash_password(pwd)
        existing_u.role = m_role
        existing_u.is_active = payload.is_active if payload.is_active is not None else 1
        existing_u.deleted_at = None
        new_user = existing_u
        db.flush()
    else:
        new_user = User(
            id_pegawai=peg.id_pegawai,
            username_nid=uname,
            password_hash=hash_password(pwd),
            role=m_role,
            is_active=payload.is_active if payload.is_active is not None else 1,
        )
        db.add(new_user)
        db.flush()

    acc = db.query(PortalUserAccess).filter(PortalUserAccess.id_user == new_user.id_user).first()
    if acc:
        acc.username_nid = uname
        acc.reservasi_role = r_role
        acc.can_approve_reservasi = 1 if r_role in ("admin", "staff") else 0
        acc.can_manage_master = 1 if r_role == "admin" else 0
        acc.catatan_skenario = (payload.catatan_skenario or f"Monitoring: {m_role} | TDC: {r_role}").strip()
    else:
        db.add(PortalUserAccess(
            id_user=new_user.id_user,
            username_nid=uname,
            reservasi_role=r_role,
            can_approve_reservasi=1 if r_role in ("admin", "staff") else 0,
            can_manage_master=1 if r_role == "admin" else 0,
            catatan_skenario=(payload.catatan_skenario or f"Monitoring: {m_role} | TDC: {r_role}").strip(),
        ))
    record_audit("CREATE_USER_SSO", "Akun", uname, f"Buat akun dual-role ({m_role}/{r_role})", admin, request=request, db=db)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="NID atau email sudah terdaftar pada akun lain.")
    broadcast_event("users_updated", {"username": uname})
    return {
        "status": True,
        "message": f"Pengguna SSO '{uname}' berhasil dibuat ({m_role} / {r_role})",
        "data": {"user_id": new_user.id_user, "nid": uname, "username": uname},
    }


# Pembaruan profil dan dual-role RBAC dengan proteksi agar Admin terakhir tidak terkunci/turun pangkat
@router.put("/api/user/update/{id}", summary="Perbarui Pengguna & Dual-Role RBAC (Admin)")
def update_user(id: int, payload: UnifiedUserUpdateRequest, request: Request, db: Session = Depends(get_db), admin=Depends(require_reservasi_admin)):
    user = db.query(User).filter(User.id_user == id, User.deleted_at.is_(None)).first()
    if not user:
        raise HTTPException(status_code=404, detail="Pengguna tidak ditemukan")
    peg = user.pegawai
    is_self = int(admin.get("id_user", -1)) == user.id_user
    is_mon_admin = str(admin.get("monitoring_role") or admin.get("role") or "").strip().lower() == "admin"

    # Isolasi dual-portal: Admin Reservasi (non-admin Monitoring) tidak boleh mengubah public.users
    wants_user_mutation = (
        (payload.password is not None and bool(payload.password.strip()))
        or (payload.monitoring_role is not None)
        or (payload.is_active is not None)
    )
    if wants_user_mutation and not is_mon_admin:
        _require_monitoring_admin(admin, "Perubahan role Monitoring, password, atau status aktif akun")

    if is_mon_admin:
        if payload.email is not None and peg:
            email_clean = normalize_email_address(payload.email, nid=peg.nid)
            if email_clean:
                if is_placeholder_email(email_clean):
                    raise HTTPException(status_code=400, detail="Email placeholder (.invalid) tidak dapat digunakan")
                dup = db.query(Pegawai).filter(
                    func.lower(Pegawai.email_korporat) == email_clean.lower(),
                    Pegawai.id_pegawai != peg.id_pegawai,
                    Pegawai.deleted_at.is_(None),
                ).first()
                if dup:
                    raise HTTPException(status_code=400, detail="Email sudah digunakan oleh akun lain")
                peg.email_korporat = email_clean
            else:
                existing_emails = {
                    (r[0] or "").lower(): r[1].upper()
                    for r in db.query(Pegawai.email_korporat, Pegawai.nid).all()
                    if r[0]
                }
                peg.email_korporat = make_default_corp_email(peg.nid, existing_emails)
        if payload.fullname is not None and peg:
            peg.nama_lengkap = payload.fullname.strip()
        if payload.unit_kerja is not None and peg:
            peg.unit_kerja = payload.unit_kerja.strip()

        if payload.password and payload.password.strip():
            pwd = payload.password.strip()
            pwd_err = validate_password_policy(pwd)
            if pwd_err:
                raise HTTPException(status_code=400, detail=pwd_err)
            user.password_hash = hash_password(pwd)

        if payload.is_active is not None:
            if is_self and int(payload.is_active) == 0:
                raise HTTPException(status_code=400, detail="Anda tidak dapat menonaktifkan akun Anda sendiri")
            if user.role == "admin" and int(payload.is_active) == 0 and user.is_active:
                if _count_active_monitoring_admins(db) <= 1:
                    raise HTTPException(status_code=400, detail="Tidak dapat menonaktifkan satu-satunya Admin Monitoring yang aktif")
            user.is_active = payload.is_active

        if payload.monitoring_role is not None and payload.monitoring_role.strip().lower() in VALID_MONITORING_ROLES:
            new_m_role = payload.monitoring_role.strip().lower()
            if is_self and new_m_role != "admin":
                raise HTTPException(status_code=400, detail="Anda tidak dapat menurunkan role Monitoring akun Anda sendiri")
            if user.role == "admin" and new_m_role != "admin" and user.is_active:
                if _count_active_monitoring_admins(db) <= 1:
                    raise HTTPException(status_code=400, detail="Tidak dapat menurunkan satu-satunya Admin Monitoring yang aktif")
            user.role = new_m_role

    acc = db.query(PortalUserAccess).filter(PortalUserAccess.id_user == user.id_user).first()
    cur_r_role = (acc.reservasi_role if acc and acc.reservasi_role in VALID_ROLES else user.role) or "viewer"
    new_r_role = None
    if payload.reservasi_role is not None and payload.reservasi_role.strip().lower() in VALID_ROLES:
        new_r_role = payload.reservasi_role.strip().lower()
    elif payload.group_id is not None and payload.group_id in GROUP_MAP:
        new_r_role = GROUP_MAP[payload.group_id][0]

    if new_r_role and new_r_role != "admin" and cur_r_role == "admin":
        if is_self:
            raise HTTPException(status_code=400, detail="Anda tidak dapat menurunkan akses Administrator TDC akun Anda sendiri")
        if user.is_active and _count_active_reservasi_admins(db) <= 1:
            raise HTTPException(status_code=400, detail="Tidak dapat menurunkan satu-satunya Administrator TDC yang aktif")

    if not acc:
        fallback_r = user.role if user.role in VALID_ROLES else "viewer"
        r_init = new_r_role or fallback_r or "viewer"
        acc = PortalUserAccess(
            id_user=user.id_user,
            username_nid=user.username_nid,
            reservasi_role=r_init,
            can_approve_reservasi=1 if r_init in ("admin", "staff") else 0,
            can_manage_master=1 if r_init == "admin" else 0,
        )
        db.add(acc)
    elif new_r_role:
        acc.reservasi_role = new_r_role
        acc.can_approve_reservasi = 1 if new_r_role in ("admin", "staff") else 0
        acc.can_manage_master = 1 if new_r_role == "admin" else 0

    if payload.can_approve_reservasi is not None:
        acc.can_approve_reservasi = 1 if payload.can_approve_reservasi else 0
    if payload.can_manage_master is not None:
        acc.can_manage_master = 1 if payload.can_manage_master else 0
    if payload.catatan_skenario is not None:
        acc.catatan_skenario = payload.catatan_skenario.strip()

    record_audit("UPDATE_USER_SSO", "Akun", user.username_nid, f"Monitoring={user.role}, TDC={acc.reservasi_role}", admin, request=request, db=db)
    db.commit()
    invalidate_account_cache(user.id_user)
    broadcast_event("users_updated", {"user_id": id})
    return {"status": True, "message": "Pengguna & hak akses dual-portal berhasil diperbarui"}


@router.delete("/api/user/delete/{id}", summary="Hapus Pengguna — Soft-Delete Kepatuhan (Admin Monitoring)")
def delete_user(id: int, request: Request, db: Session = Depends(get_db), admin=Depends(require_reservasi_admin)):
    _require_monitoring_admin(admin, "Penghapusan akun pengguna pada public.users")
    user = db.query(User).filter(User.id_user == id, User.deleted_at.is_(None)).first()
    if not user:
        raise HTTPException(status_code=404, detail="Pengguna tidak ditemukan")
    if int(admin.get("id_user", -1)) == user.id_user:
        raise HTTPException(status_code=400, detail="Anda tidak dapat menghapus akun Anda sendiri")
    if user.role == "admin" and user.is_active and _count_active_monitoring_admins(db) <= 1:
        raise HTTPException(status_code=400, detail="Tidak dapat menghapus satu-satunya Admin Monitoring yang aktif")
    user.deleted_at = now_utc_naive()
    user.is_active = 0
    acc = db.query(PortalUserAccess).filter(PortalUserAccess.id_user == user.id_user).first()
    if acc:
        acc.reservasi_role = "viewer"
        acc.can_approve_reservasi = 0
        acc.can_manage_master = 0
    record_audit("DELETE_USER_SSO", "Akun", user.username_nid, "Soft-delete akun pengguna (jejak audit dipertahankan)", admin, request=request, db=db)
    db.commit()
    invalidate_account_cache(id)
    broadcast_event("users_updated", {"user_id": id, "deleted": True})
    return {"status": True, "soft_delete": True, "message": f"Pengguna '{user.username_nid}' berhasil dihapus"}


@router.get("/api/group", summary="Daftar Role Portal Manajemen TDC (Admin)")
def list_groups(admin=Depends(require_reservasi_admin)):
    return {
        "status": True,
        "message": "Data role berhasil dimuat",
        "data": [
            {"group_id": 1, "group_name": "Administrator TDC", "permission": "Full Control & Master Settings", "reservasi_role": "admin"},
            {"group_id": 3, "group_name": "Staff Operator TDC", "permission": "Approval Reservasi & Kelola Agenda", "reservasi_role": "staff"},
            {"group_id": 4, "group_name": "Manajemen (Read-Only)", "permission": "Monitoring & Analitik Control Room", "reservasi_role": "manajemen"},
            {"group_id": 2, "group_name": "Pengguna / Viewer", "permission": "Booking Portal & Lacak Status", "reservasi_role": "viewer"},
        ],
    }
