"""
Manajemen Pengguna Terpadu (Dual-Role SSO Controller)
Menghubungkan `public.users JOIN public.pegawai` (Website Monitoring)
dengan `reservasi.portal_user_access` (Manajemen TDC Control Room).
"""

from typing import Optional
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.orm import Session

from config.database import get_db
from models import User, Pegawai, KodeJabatan
from models.tdc_reservasi import PortalUserAccess
from services.auth_service import hash_password, RESERVASI_ROLE_LABELS
from services.rbac_middleware import require_reservasi_admin, invalidate_account_cache
from services.audit_service import record_audit
from services.reservasi.realtime import broadcast_event

router = APIRouter(tags=["Manajemen TDC - User & Dual Role"])

VALID_ROLES = {"admin", "staff", "manajemen", "viewer"}
GROUP_MAP = {
    1: ("admin", "Administrator TDC"),
    2: ("viewer", "Pengguna / Viewer"),
    3: ("staff", "Staff Operator TDC"),
    4: ("manajemen", "Manajemen (Read-Only)"),
}
ROLE_TO_GROUP = {"admin": 1, "viewer": 2, "staff": 3, "manajemen": 4}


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


@router.get("/api/user", summary="Daftar Pengguna & Peta Peran Dual-Portal (Admin)")
def list_users(db: Session = Depends(get_db), admin=Depends(require_reservasi_admin)):
    users = db.query(User).join(Pegawai, User.id_pegawai == Pegawai.id_pegawai).order_by(User.id_user.asc()).all()
    access_map = {a.id_user: a for a in db.query(PortalUserAccess).all()}

    result = []
    for u in users:
        peg = u.pegawai
        acc = access_map.get(u.id_user)
        r_role = (acc.reservasi_role if acc and acc.reservasi_role in VALID_ROLES else u.role) or "viewer"
        gid = ROLE_TO_GROUP.get(r_role, 2)
        gname = RESERVASI_ROLE_LABELS.get(r_role, "Pengguna / Pegawai")
        result.append({
            "user_id": u.id_user,
            "nid": u.username_nid,
            "username": u.username_nid,
            "email": peg.email_korporat if peg else "",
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


@router.post("/api/user/save", summary="Tambah Pengguna SSO Baru via NID (Admin)")
def create_user(payload: UnifiedUserCreateRequest, db: Session = Depends(get_db), admin=Depends(require_reservasi_admin)):
    uname = (payload.nid or payload.username or "").strip().upper()
    pwd = (payload.password or "").strip()
    if not uname:
        raise HTTPException(status_code=400, detail="NID wajib diisi")
    if len(pwd) < 6 or pwd == "pln12345":
        raise HTTPException(status_code=400, detail="Password minimal 6 karakter dan bukan kata sandi bawaan publik")

    if db.query(User).filter(func.upper(User.username_nid) == uname).first():
        raise HTTPException(status_code=400, detail="NID sudah digunakan oleh akun lain")

    email_clean = (payload.email or "").strip()
    if email_clean and db.query(Pegawai).filter(func.upper(Pegawai.email_korporat) == email_clean.upper()).first():
        raise HTTPException(status_code=400, detail="Email sudah digunakan oleh akun lain")

    r_role = (payload.reservasi_role or "").strip().lower()
    if r_role not in VALID_ROLES:
        r_role = GROUP_MAP.get(payload.group_id or 2, ("viewer", ""))[0]
    m_role = (payload.monitoring_role or "").strip().lower()
    if m_role not in VALID_ROLES:
        m_role = r_role

    peg = db.query(Pegawai).filter(func.upper(Pegawai.nid) == uname).first()
    if not peg:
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
            email_korporat=email_clean or f"{uname.lower()}@plnnusantarapower.co.id",
            unit_kerja=(payload.unit_kerja or "Divisi TDC").strip(),
            status_aktif=1,
        )
        db.add(peg)
        db.flush()

    new_user = User(
        id_pegawai=peg.id_pegawai,
        username_nid=uname,
        password_hash=hash_password(pwd),
        role=m_role,
        is_active=payload.is_active if payload.is_active is not None else 1,
    )
    db.add(new_user)
    db.flush()

    db.add(PortalUserAccess(
        id_user=new_user.id_user,
        username_nid=uname,
        reservasi_role=r_role,
        can_approve_reservasi=1 if r_role in ("admin", "staff") else 0,
        can_manage_master=1 if r_role == "admin" else 0,
        catatan_skenario=(payload.catatan_skenario or f"Monitoring: {m_role} | TDC: {r_role}").strip(),
    ))
    record_audit("CREATE_USER_SSO", "Akun", uname, f"Buat akun dual-role ({m_role}/{r_role})", admin, db=db)
    db.commit()
    broadcast_event("users_updated", {"username": uname})
    return {
        "status": True,
        "message": f"Pengguna SSO '{uname}' berhasil dibuat ({m_role} / {r_role})",
        "data": {"user_id": new_user.id_user, "nid": uname, "username": uname},
    }


@router.put("/api/user/update/{id}", summary="Perbarui Pengguna & Dual-Role RBAC (Admin)")
def update_user(id: int, payload: UnifiedUserUpdateRequest, db: Session = Depends(get_db), admin=Depends(require_reservasi_admin)):
    user = db.query(User).filter(User.id_user == id).first()
    if not user:
        raise HTTPException(status_code=404, detail="Pengguna tidak ditemukan")
    peg = user.pegawai

    if payload.email is not None and peg:
        email_clean = payload.email.strip()
        if email_clean:
            dup = db.query(Pegawai).filter(
                func.upper(Pegawai.email_korporat) == email_clean.upper(),
                Pegawai.id_pegawai != peg.id_pegawai,
            ).first()
            if dup:
                raise HTTPException(status_code=400, detail="Email sudah digunakan oleh akun lain")
        peg.email_korporat = email_clean
    if payload.fullname is not None and peg:
        peg.nama_lengkap = payload.fullname.strip()
    if payload.unit_kerja is not None and peg:
        peg.unit_kerja = payload.unit_kerja.strip()

    if payload.password and payload.password.strip():
        pwd = payload.password.strip()
        if len(pwd) < 6 or pwd == "pln12345":
            raise HTTPException(status_code=400, detail="Password baru minimal 6 karakter dan bukan kata sandi bawaan")
        user.password_hash = hash_password(pwd)

    is_protected_admin = user.username_nid.upper() in ("ADMIN", "8810001A")
    if payload.is_active is not None:
        if is_protected_admin and payload.is_active == 0:
            raise HTTPException(status_code=400, detail="Akun superadmin utama tidak dapat dinonaktifkan")
        user.is_active = payload.is_active

    if payload.monitoring_role is not None and payload.monitoring_role.strip().lower() in VALID_ROLES:
        user.role = payload.monitoring_role.strip().lower()

    acc = db.query(PortalUserAccess).filter(PortalUserAccess.id_user == user.id_user).first()
    new_r_role = None
    if payload.reservasi_role is not None and payload.reservasi_role.strip().lower() in VALID_ROLES:
        new_r_role = payload.reservasi_role.strip().lower()
    elif payload.group_id is not None and payload.group_id in GROUP_MAP:
        new_r_role = GROUP_MAP[payload.group_id][0]

    if is_protected_admin and new_r_role and new_r_role != "admin":
        raise HTTPException(status_code=400, detail="Akun superadmin utama wajib memiliki akses Administrator TDC")

    if not acc:
        r_init = new_r_role or user.role or "viewer"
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

    record_audit("UPDATE_USER_SSO", "Akun", user.username_nid, f"Monitoring={user.role}, TDC={acc.reservasi_role}", admin, db=db)
    db.commit()
    invalidate_account_cache(user.id_user)
    broadcast_event("users_updated", {"user_id": id})
    return {"status": True, "message": "Pengguna & hak akses dual-portal berhasil diperbarui"}


@router.delete("/api/user/delete/{id}", summary="Hapus Pengguna (Admin)")
def delete_user(id: int, db: Session = Depends(get_db), admin=Depends(require_reservasi_admin)):
    user = db.query(User).filter(User.id_user == id).first()
    if not user:
        raise HTTPException(status_code=404, detail="Pengguna tidak ditemukan")
    if user.username_nid.upper() in ("ADMIN", "8810001A"):
        raise HTTPException(status_code=400, detail="Akun superadmin utama tidak dapat dihapus")
    db.query(PortalUserAccess).filter(PortalUserAccess.id_user == user.id_user).delete()
    db.delete(user)
    db.commit()
    invalidate_account_cache(id)
    broadcast_event("users_updated", {"user_id": id, "deleted": True})
    return {"status": True, "message": f"Pengguna '{user.username_nid}' berhasil dihapus"}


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
