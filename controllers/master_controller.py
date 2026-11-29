# ============================================================================
# KATEGORI        : BACKEND CONTROLLER - MASTER JABATAN, PEGAWAI & SERTIFIKASI
# FUNGSI          : Endpoint CRUD Master Kode Jabatan (Admin), Pegawai dengan
#                   soft-delete/restore & sync Ellipse/Sheets, serta Master Sertifikasi.
# CARI            : [CARI: master jabatan, data pegawai, soft-delete pegawai, sync ellipse, master sertifikasi]
# TITIK UBAH UTAMA: create_jabatan, list_pegawai, sync_ellipse_endpoint, update_pegawai, _soft_delete_pegawai, create_master_sertifikasi
# ============================================================================

"""
Controller: Master Data Management (Kode Jabatan, Pegawai, Master Kode Sertifikasi)
Sistem Informasi Monitoring Pelatihan & Sertifikasi Pegawai — PT PLN Nusantara Power Services (Divisi TDC)

Aturan Bisnis Standar Divisi TDC:
1. CRUD Kode Jabatan HANYA boleh diakses oleh Role 'admin' (Admin TDC).
2. email_korporat pada Pegawai bersifat WAJIB (NOT NULL UNIQUE) untuk notifikasi email.
3. masa_berlaku_tahun pada Master Jenis Sertifikasi WAJIB bernilai 3 atau 5 Tahun.

Author: Theo Kawalisa Pinem (Database Engineer)
"""

import re
from typing import Optional, List
from typing import Any, Dict
from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from config.database import get_db
from models import KodeJabatan, Pegawai, MasterJenisSertifikasi
from services.rbac_middleware import require_admin, require_admin_or_staff, require_any_authenticated, invalidate_account_cache
from services.audit_service import record_audit
from services.upload_security import DEFAULT_MAX_UPLOAD_BYTES, read_upload_bytes_sync
from config.timeutil import now_utc_naive

router = APIRouter(tags=["Master Data (Theo)"])

EMAIL_REGEX = r"^[\w.+-]+@[\w.-]+\.\w+$"


# ==============================================================================
# SCHEMAS (PYDANTIC REQUEST/RESPONSE)
# ==============================================================================

class JabatanCreateSchema(BaseModel):
    kode_jabatan: str = Field(..., example="JBT-TDC-03")
    nama_jabatan: str = Field(..., example="Junior Officer Pelatihan")
    divisi_unit: str = Field(..., example="Divisi Training & Development Center (TDC)")
    level_struktural: Optional[str] = Field(None, example="Staf")


class JabatanUpdateSchema(BaseModel):
    kode_jabatan: Optional[str] = None
    nama_jabatan: Optional[str] = None
    divisi_unit: Optional[str] = None
    level_struktural: Optional[str] = None


class PegawaiCreateSchema(BaseModel):
    nid: str = Field(..., example="9710005E")
    nama_lengkap: str = Field(..., example="Ahmad Pratama")
    id_jabatan: int = Field(..., example=1)
    email_korporat: str = Field(..., example="ahmad.pratama@plnnusantarapower.co.id")
    unit_kerja: str = Field(..., example="Unit Pembangkitan Paiton")
    status_aktif: Optional[int] = Field(1, example=1)


class PegawaiUpdateSchema(BaseModel):
    nid: Optional[str] = None
    nama_lengkap: Optional[str] = None
    id_jabatan: Optional[int] = None
    email_korporat: Optional[str] = None
    unit_kerja: Optional[str] = None
    status_aktif: Optional[int] = None


class BulkDeletePegawaiSchema(BaseModel):
    ids: List[int] = Field(..., description="Daftar ID Pegawai yang akan dihapus")


class GoogleSheetSyncSchema(BaseModel):
    google_sheet_url: Optional[str] = Field(None, description="URL Google Spreadsheet Data Master SDM Ellipse")
    sheet_url: Optional[str] = Field(None, description="Alias URL Google Spreadsheet Data Master SDM Ellipse")
    dry_run: bool = Field(False, description="true = pratinjau mutasi tanpa menyimpan")
    auto_sync_enabled: bool = Field(True, description="Aktifkan sinkronisasi terjadwal dari link ini")


class EllipseSyncConfigSchema(BaseModel):
    google_sheet_url: Optional[str] = Field(None, description="URL Google Spreadsheet Data Master SDM Ellipse")
    sheet_url: Optional[str] = Field(None, description="Alias URL Google Spreadsheet Data Master SDM Ellipse")
    auto_sync_enabled: bool = Field(True, description="Status auto-sync")



class MasterSertifikasiCreateSchema(BaseModel):
    kode_sertifikasi: str = Field(..., example="SKT-K3-03")
    nama_sertifikasi: str = Field(..., example="Sertifikasi Ahli K3 Listrik Tingkat 1")
    masa_berlaku_tahun: int = Field(..., example=3, description="Wajib bernilai 3 atau 5 tahun")
    lembaga_penerbit: Optional[str] = Field(None, example="Kemnaker RI")
    kategori_bidang: Optional[str] = Field(None, example="K3 & Keselamatan")


class MasterSertifikasiUpdateSchema(BaseModel):
    kode_sertifikasi: Optional[str] = None
    nama_sertifikasi: Optional[str] = None
    masa_berlaku_tahun: Optional[int] = None
    lembaga_penerbit: Optional[str] = None
    kategori_bidang: Optional[str] = None


# Guard RBAC berbasis token JWT (dahulu memakai header X-User-Role yang bisa diisi siapa saja)
verify_admin_role = require_admin


def _assert_can_read_pegawai(current_user: Dict[str, Any], id_pegawai: int) -> None:
    if current_user.get("role") == "viewer" and int(current_user.get("id_pegawai", -1)) != int(id_pegawai):
        raise HTTPException(status_code=403, detail="Akses ditolak: Viewer hanya dapat melihat data pribadinya sendiri.")


# ==============================================================================
# 1. ENDPOINT KODE JABATAN (CRUD KHUSUS ADMIN)
# ==============================================================================

@router.get("/api/jabatan")
def list_jabatan(
    db: Session = Depends(get_db),
    _user: Dict[str, Any] = Depends(require_any_authenticated),
):
    items = db.query(KodeJabatan).order_by(KodeJabatan.kode_jabatan.asc()).all()
    return {"status": "success", "total": len(items), "data": [item.to_dict() for item in items]}


@router.get("/api/jabatan/{id_jabatan}")
def get_jabatan(
    id_jabatan: int,
    db: Session = Depends(get_db),
    _user: Dict[str, Any] = Depends(require_any_authenticated),
):
    item = db.query(KodeJabatan).filter(KodeJabatan.id_jabatan == id_jabatan).first()
    if not item:
        raise HTTPException(status_code=404, detail=f"Kode jabatan dengan ID {id_jabatan} tidak ditemukan.")
    return {"status": "success", "data": item.to_dict()}


@router.post("/api/jabatan", status_code=status.HTTP_201_CREATED)
def create_jabatan(
    payload: JabatanCreateSchema,
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(verify_admin_role)
):
    clean_kode = payload.kode_jabatan.strip().upper()
    existing = db.query(KodeJabatan).filter(KodeJabatan.kode_jabatan == clean_kode).first()
    if existing:
        raise HTTPException(status_code=409, detail=f"Kode jabatan '{clean_kode}' sudah terdaftar.")

    new_jabatan = KodeJabatan(
        kode_jabatan=clean_kode,
        nama_jabatan=payload.nama_jabatan.strip(),
        divisi_unit=payload.divisi_unit.strip(),
        level_struktural=payload.level_struktural.strip() if payload.level_struktural else None
    )
    db.add(new_jabatan)
    record_audit("TAMBAH_JABATAN", "Kode Jabatan", clean_kode, new_jabatan.nama_jabatan, current_user, db=db)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail=f"Kode jabatan '{clean_kode}' sudah terdaftar.")
    db.refresh(new_jabatan)
    return {"status": "success", "message": "Kode jabatan berhasil ditambahkan.", "data": new_jabatan.to_dict()}


@router.put("/api/jabatan/{id_jabatan}")
def update_jabatan(
    id_jabatan: int,
    payload: JabatanUpdateSchema,
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(verify_admin_role)
):
    item = db.query(KodeJabatan).filter(KodeJabatan.id_jabatan == id_jabatan).first()
    if not item:
        raise HTTPException(status_code=404, detail=f"Kode jabatan dengan ID {id_jabatan} tidak ditemukan.")

    if payload.kode_jabatan:
        clean_kode = payload.kode_jabatan.strip().upper()
        if clean_kode != item.kode_jabatan:
            dup = db.query(KodeJabatan).filter(KodeJabatan.kode_jabatan == clean_kode).first()
            if dup:
                raise HTTPException(status_code=409, detail=f"Kode jabatan '{clean_kode}' sudah digunakan ID lain.")
            item.kode_jabatan = clean_kode

    if payload.nama_jabatan:
        item.nama_jabatan = payload.nama_jabatan.strip()
    if payload.divisi_unit:
        item.divisi_unit = payload.divisi_unit.strip()
    if payload.level_struktural is not None:
        item.level_struktural = payload.level_struktural.strip()

    record_audit("UBAH_JABATAN", "Kode Jabatan", item.kode_jabatan, item.nama_jabatan, current_user, db=db)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail=f"Kode jabatan '{item.kode_jabatan}' sudah digunakan ID lain.")
    db.refresh(item)
    return {"status": "success", "message": "Kode jabatan berhasil diperbarui.", "data": item.to_dict()}


@router.delete("/api/jabatan/{id_jabatan}")
def delete_jabatan(
    id_jabatan: int,
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(verify_admin_role)
):
    item = db.query(KodeJabatan).filter(KodeJabatan.id_jabatan == id_jabatan).first()
    if not item:
        raise HTTPException(status_code=404, detail=f"Kode jabatan dengan ID {id_jabatan} tidak ditemukan.")

    # Cek relasi ke pegawai aktif (RESTRICT)
    has_pegawai = db.query(Pegawai).filter(Pegawai.id_jabatan == id_jabatan).first()
    if has_pegawai:
        raise HTTPException(
            status_code=400,
            detail="Gagal menghapus: Kode jabatan ini masih berelasi dengan data pegawai aktif."
        )

    db.delete(item)
    record_audit("HAPUS_JABATAN", "Kode Jabatan", item.kode_jabatan, item.nama_jabatan, current_user, db=db)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=400, detail="Gagal menghapus: Kode jabatan masih direferensikan oleh data lain.")
    return {"status": "success", "message": f"Kode jabatan '{item.kode_jabatan}' berhasil dihapus."}


# ==============================================================================
# 2. ENDPOINT PEGAWAI (CRUD MASTER PEGAWAI DENGAN EMAIL WAJIB NOT NULL)
# ==============================================================================

# Daftar pegawai terpaginasi dengan pencarian SQL aman (LIKE escape) dan isolasi akses Viewer
@router.get("/api/pegawai")
def list_pegawai(
    unit_kerja: Optional[str] = Query(None),
    status_aktif: Optional[int] = Query(None),
    search: Optional[str] = Query(None),
    q: Optional[str] = Query(None),
    include_deleted: bool = Query(False, description="Admin: tampilkan juga pegawai yang sudah dihapus (soft delete)"),
    page: int = Query(1, ge=1),
    limit: Optional[int] = Query(None, ge=1),
    page_size: Optional[int] = Query(None, ge=1),
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_any_authenticated)
):
    from sqlalchemy.orm import joinedload
    query = db.query(Pegawai)
    if not (include_deleted and current_user.get("role") == "admin"):
        query = query.filter(Pegawai.deleted_at.is_(None))
    if current_user.get("role") == "viewer":
        query = query.filter(Pegawai.id_pegawai == int(current_user.get("id_pegawai", -1)))
    if unit_kerja:
        query = query.filter(Pegawai.unit_kerja == unit_kerja)
    if status_aktif is not None:
        query = query.filter(Pegawai.status_aktif == status_aktif)
    eff_search = (search or q or "").strip()
    if eff_search:
        from services.sertifikasi_service import escape_like
        s = f"%{escape_like(eff_search)}%"
        query = query.filter(
            (Pegawai.nama_lengkap.ilike(s, escape="\\")) |
            (Pegawai.nid.ilike(s, escape="\\")) |
            (Pegawai.email_korporat.ilike(s, escape="\\"))
        )

    eff_limit = min(200, max(1, int(limit if limit is not None else (page_size if page_size is not None else 50))))
    total = query.count()
    items = (
        query.options(joinedload(Pegawai.jabatan))
        .order_by(Pegawai.nama_lengkap.asc())
        .offset((page - 1) * eff_limit)
        .limit(eff_limit)
        .all()
    )
    pages = (total + eff_limit - 1) // eff_limit if total else 1
    return {
        "status": "success",
        "total": total,
        "page": page,
        "limit": eff_limit,
        "page_size": eff_limit,
        "pages": pages,
        "has_more": (page * eff_limit) < total,
        "data": [item.to_dict() for item in items],
    }


@router.get("/api/pegawai/unit-kerja-list")
def list_unit_kerja(
    db: Session = Depends(get_db),
    _user: Dict[str, Any] = Depends(require_any_authenticated),
):
    """Daftar unik Unit Kerja (`UNITKET`) dari pegawai aktif untuk dropdown filter Unit Kerja."""
    rows = (
        db.query(Pegawai.unit_kerja)
        .filter(Pegawai.deleted_at.is_(None), Pegawai.unit_kerja.isnot(None))
        .distinct()
        .all()
    )
    units = sorted({r[0].strip() for r in rows if r[0] and r[0].strip()})
    return {"status": "success", "total": len(units), "data": units}


@router.get("/api/pegawai/sync-config")
def get_sync_config_endpoint(
    _user: Dict[str, Any] = Depends(require_admin_or_staff),
):
    """Mengambil konfigurasi & status terakhir sinkronisasi Data Master SDM (Ellipse / Google Sheets)."""
    from services.ellipse_sync_service import get_ellipse_sync_config
    cfg = get_ellipse_sync_config()
    return {"status": "success", "data": cfg, "config": cfg}


@router.put("/api/pegawai/sync-config")
def save_sync_config_endpoint(
    payload: EllipseSyncConfigSchema,
    current_user: Dict[str, Any] = Depends(require_admin_or_staff),
):
    """Menyimpan URL Google Spreadsheet untuk sinkronisasi otomatis Data Master SDM (Ellipse)."""
    from services.ellipse_sync_service import save_ellipse_sync_config
    url = (payload.google_sheet_url or payload.sheet_url or "").strip()
    cfg = save_ellipse_sync_config(
        google_sheet_url=url,
        auto_sync_enabled=payload.auto_sync_enabled,
        user=current_user,
    )
    return {"status": "success", "message": "Konfigurasi sinkronisasi Google Spreadsheet berhasil disimpan.", "data": cfg, "config": cfg}


@router.post("/api/pegawai/sync-ellipse")
def sync_ellipse_endpoint(
    file: UploadFile = File(...),
    dry_run: bool = Query(False, description="true = pratinjau daftar pegawai baru & mutasi unit tanpa menyimpan"),
    current_user: Dict[str, Any] = Depends(require_admin_or_staff),
):
    """
    Sinkronisasi Data Master SDM Bulanan (`Ellipse` .xlsx / .csv) via chunked streaming reader.
    """
    from services.ellipse_sync_service import sync_ellipse_master_sdm
    content = read_upload_bytes_sync(file, max_bytes=DEFAULT_MAX_UPLOAD_BYTES)
    return sync_ellipse_master_sdm(
        content=content,
        filename=file.filename or "Data_Master_SDM_Ellipse.xlsx",
        user=current_user,
        dry_run=dry_run,
        source_label="EXCEL_UPLOAD",
    )


@router.post("/api/pegawai/sync-google-sheet")
def sync_google_sheet_endpoint(
    payload: GoogleSheetSyncSchema,
    current_user: Dict[str, Any] = Depends(require_admin_or_staff),
):
    """
    Sinkronisasi langsung Data Master SDM (`Ellipse`) dari link Google Spreadsheet.
    """
    from services.ellipse_sync_service import sync_ellipse_from_google_sheet
    url = (payload.google_sheet_url or payload.sheet_url or "").strip()
    return sync_ellipse_from_google_sheet(
        sheet_url=url,
        user=current_user,
        dry_run=payload.dry_run,
    )


@router.get("/api/pegawai/{id_pegawai}")
def get_pegawai(id_pegawai: int, db: Session = Depends(get_db),
                current_user: Dict[str, Any] = Depends(require_any_authenticated)):
    _assert_can_read_pegawai(current_user, id_pegawai)
    item = db.query(Pegawai).filter(Pegawai.id_pegawai == id_pegawai).first()
    if not item:
        raise HTTPException(status_code=404, detail=f"Pegawai dengan ID {id_pegawai} tidak ditemukan.")
    return {"status": "success", "data": item.to_dict()}


@router.post("/api/pegawai", status_code=status.HTTP_201_CREATED)
def create_pegawai(payload: PegawaiCreateSchema, db: Session = Depends(get_db),
                _user: Dict[str, Any] = Depends(require_admin_or_staff)):
    if not payload.nid.strip() or not payload.nama_lengkap.strip():
        raise HTTPException(status_code=400, detail="NID dan nama lengkap wajib diisi.")
    clean_nid = payload.nid.strip().upper()
    clean_email = payload.email_korporat.strip().lower()

    # Validasi format email korporat
    if not re.match(EMAIL_REGEX, clean_email):
        raise HTTPException(status_code=400, detail="Format email_korporat tidak valid.")

    # Validasi keberadaan Jabatan
    jabatan = db.query(KodeJabatan).filter(KodeJabatan.id_jabatan == payload.id_jabatan).first()
    if not jabatan:
        raise HTTPException(status_code=400, detail=f"ID Jabatan {payload.id_jabatan} tidak ditemukan.")

    # Validasi NID Unik (termasuk pegawai yang pernah dihapus — bisa dipulihkan Admin)
    existing_nid = db.query(Pegawai).filter(Pegawai.nid == clean_nid).first()
    if existing_nid:
        hint = " (data pegawai ini pernah dihapus — Admin dapat memulihkannya)" if existing_nid.deleted_at else ""
        raise HTTPException(status_code=409, detail=f"NID '{clean_nid}' sudah terdaftar{hint}.")

    # Validasi Email Korporat Unik
    if db.query(Pegawai).filter(Pegawai.email_korporat == clean_email).first():
        raise HTTPException(status_code=409, detail=f"Email korporat '{clean_email}' sudah terdaftar.")

    new_pegawai = Pegawai(
        nid=clean_nid,
        nama_lengkap=payload.nama_lengkap.strip(),
        id_jabatan=payload.id_jabatan,
        email_korporat=clean_email,
        unit_kerja=payload.unit_kerja.strip(),
        status_aktif=payload.status_aktif if payload.status_aktif is not None else 1
    )
    db.add(new_pegawai)
    try:
        db.flush()
        record_audit("TAMBAH_PEGAWAI", "Pegawai", clean_nid, f"{new_pegawai.nama_lengkap} — {new_pegawai.unit_kerja}", _user, db=db)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail=f"NID '{clean_nid}' atau email '{clean_email}' sudah terdaftar.")
    db.refresh(new_pegawai)
    return {"status": "success", "message": "Data pegawai berhasil disimpan.", "data": new_pegawai.to_dict()}


# Pembaruan profil pegawai sekaligus sinkronisasi otomatis perubahan NID ke tabel User & PortalUserAccess
@router.put("/api/pegawai/{id_pegawai}")
def update_pegawai(id_pegawai: int, payload: PegawaiUpdateSchema, db: Session = Depends(get_db),
                _user: Dict[str, Any] = Depends(require_admin_or_staff)):
    from models import User
    from models.tdc_reservasi import PortalUserAccess

    item = db.query(Pegawai).filter(Pegawai.id_pegawai == id_pegawai).first()
    if not item:
        raise HTTPException(status_code=404, detail=f"Pegawai dengan ID {id_pegawai} tidak ditemukan.")

    if payload.id_jabatan:
        jabatan = db.query(KodeJabatan).filter(KodeJabatan.id_jabatan == payload.id_jabatan).first()
        if not jabatan:
            raise HTTPException(status_code=400, detail=f"ID Jabatan {payload.id_jabatan} tidak ditemukan.")
        item.id_jabatan = payload.id_jabatan

    if payload.email_korporat:
        clean_email = payload.email_korporat.strip().lower()
        if not re.match(EMAIL_REGEX, clean_email):
            raise HTTPException(status_code=400, detail="Format email_korporat tidak valid.")
        if clean_email != item.email_korporat:
            if db.query(Pegawai).filter(Pegawai.email_korporat == clean_email).first():
                raise HTTPException(status_code=409, detail=f"Email '{clean_email}' sudah dipakai pegawai lain.")
            item.email_korporat = clean_email

    synced_user_id = None
    if payload.nid:
        clean_nid = payload.nid.strip().upper()
        if clean_nid != item.nid:
            if db.query(Pegawai).filter(Pegawai.nid == clean_nid).first():
                raise HTTPException(status_code=409, detail=f"NID '{clean_nid}' sudah dipakai pegawai lain.")
            acct = db.query(User).filter(User.id_pegawai == item.id_pegawai).first()
            if acct:
                dup_u = db.query(User).filter(User.username_nid == clean_nid, User.id_user != acct.id_user).first()
                if dup_u:
                    raise HTTPException(status_code=409, detail=f"NID '{clean_nid}' sudah digunakan oleh akun lain.")
                acct.username_nid = clean_nid
                pua = db.query(PortalUserAccess).filter(PortalUserAccess.id_user == acct.id_user).first()
                if pua:
                    pua.username_nid = clean_nid
                synced_user_id = acct.id_user
            item.nid = clean_nid

    if payload.nama_lengkap:
        item.nama_lengkap = payload.nama_lengkap.strip()
    if payload.unit_kerja:
        item.unit_kerja = payload.unit_kerja.strip()
    if payload.status_aktif is not None:
        item.status_aktif = payload.status_aktif

    record_audit("UBAH_PEGAWAI", "Pegawai", item.nid, f"Data pegawai {item.nama_lengkap} diperbarui", _user, db=db)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="NID atau email korporat bentrok dengan data pegawai/akun lain.")
    if synced_user_id is not None:
        invalidate_account_cache(synced_user_id)
    db.refresh(item)
    return {"status": "success", "message": "Data pegawai berhasil diperbarui.", "data": item.to_dict()}


def _assert_can_delete_pegawai_target(db: Session, item: Pegawai, actor: Dict[str, Any]) -> None:
    """Staff tidak boleh menghapus (soft-delete) pegawai yang memiliki akun role 'admin'."""
    from models import User
    acct = db.query(User).filter(User.id_pegawai == item.id_pegawai, User.deleted_at.is_(None)).first()
    if acct and acct.role == "admin":
        if actor.get("role") != "admin":
            raise HTTPException(
                status_code=403,
                detail="Akses ditolak: Staff tidak diperbolehkan menghapus pegawai yang memiliki akun Admin TDC.",
            )
        active_admins = db.query(User).filter(User.role == "admin", User.is_active == 1, User.deleted_at.is_(None)).count()
        if acct.is_active and active_admins <= 1:
            raise HTTPException(
                status_code=400,
                detail="Tidak dapat menghapus pegawai yang merupakan satu-satunya Admin TDC aktif.",
            )


def _soft_delete_pegawai(db: Session, item: Pegawai, user: Dict[str, Any]) -> None:
    """FASE 3: hapus = soft delete. Data sertifikat, riwayat, PDF & log tetap tersimpan untuk audit,
    pegawai disembunyikan dari daftar & pengingat, dan akun loginnya dinonaktifkan."""
    from models import User
    _assert_can_delete_pegawai_target(db, item, user)
    item.deleted_at = now_utc_naive()
    item.status_aktif = 0
    acct = db.query(User).filter(User.id_pegawai == item.id_pegawai).first()
    if acct:
        acct.is_active = 0
        invalidate_account_cache(acct.id_user)
    record_audit("HAPUS_PEGAWAI", "Pegawai", item.nid, f"{item.nama_lengkap} dihapus (soft delete, dapat dipulihkan)", user, db=db)


@router.delete("/api/pegawai/{id_pegawai}")
def delete_pegawai(id_pegawai: int, db: Session = Depends(get_db),
                _user: Dict[str, Any] = Depends(require_admin_or_staff)):
    item = db.query(Pegawai).filter(Pegawai.id_pegawai == id_pegawai, Pegawai.deleted_at.is_(None)).first()
    if not item:
        raise HTTPException(status_code=404, detail=f"Pegawai dengan ID {id_pegawai} tidak ditemukan.")
    if int(_user.get("id_pegawai", -1)) == item.id_pegawai:
        raise HTTPException(status_code=400, detail="Anda tidak dapat menghapus data pegawai milik akun Anda sendiri.")
    _soft_delete_pegawai(db, item, _user)
    db.commit()
    return {"status": "success", "soft_delete": True,
            "message": f"Pegawai '{item.nama_lengkap}' ({item.nid}) dihapus dari daftar. Data sertifikat & riwayat tetap diarsipkan."}


@router.post("/api/pegawai/bulk-delete")
def bulk_delete_pegawai(payload: BulkDeletePegawaiSchema, db: Session = Depends(get_db),
                _user: Dict[str, Any] = Depends(require_admin_or_staff)):
    if not payload.ids:
        raise HTTPException(status_code=400, detail="Daftar ID pegawai tidak boleh kosong.")
    own = int(_user.get("id_pegawai", -1))
    items = db.query(Pegawai).filter(Pegawai.id_pegawai.in_(payload.ids), Pegawai.deleted_at.is_(None),
                                     Pegawai.id_pegawai != own).all()
    for item in items:
        _assert_can_delete_pegawai_target(db, item, _user)
    for item in items:
        _soft_delete_pegawai(db, item, _user)
    db.commit()
    return {"status": "success", "soft_delete": True, "message": f"{len(items)} data pegawai berhasil dihapus (soft delete).",
            "deleted_count": len(items)}


@router.post("/api/pegawai/{id_pegawai}/restore")
def restore_pegawai(id_pegawai: int, db: Session = Depends(get_db),
                    _user: Dict[str, Any] = Depends(require_admin)):
    item = db.query(Pegawai).filter(Pegawai.id_pegawai == id_pegawai, Pegawai.deleted_at.isnot(None)).first()
    if not item:
        raise HTTPException(status_code=404, detail="Pegawai terhapus dengan ID tersebut tidak ditemukan.")
    item.deleted_at = None
    item.status_aktif = 1
    record_audit("PULIHKAN_PEGAWAI", "Pegawai", item.nid, f"{item.nama_lengkap} dipulihkan (akun login tetap nonaktif)", _user, db=db)
    db.commit()
    return {"status": "success", "message": f"Pegawai '{item.nama_lengkap}' dipulihkan. Aktifkan akunnya lewat Kelola User bila perlu.",
            "data": item.to_dict()}



# ==============================================================================
# 3. ENDPOINT MASTER JENIS SERTIFIKASI (3 ATAU 5 TAHUN)
# ==============================================================================

@router.get("/api/master-sertifikasi")
def list_master_sertifikasi(db: Session = Depends(get_db),
                            _user: Dict[str, Any] = Depends(require_any_authenticated)):
    items = db.query(MasterJenisSertifikasi).order_by(MasterJenisSertifikasi.kode_sertifikasi.asc()).all()
    return {"status": "success", "total": len(items), "data": [item.to_dict() for item in items]}


@router.get("/api/master-sertifikasi/{id_jenis}")
def get_master_sertifikasi(id_jenis: int, db: Session = Depends(get_db),
                           _user: Dict[str, Any] = Depends(require_any_authenticated)):
    item = db.query(MasterJenisSertifikasi).filter(MasterJenisSertifikasi.id_jenis_sertifikasi == id_jenis).first()
    if not item:
        raise HTTPException(status_code=404, detail=f"Master sertifikasi dengan ID {id_jenis} tidak ditemukan.")
    return {"status": "success", "data": item.to_dict()}


@router.post("/api/master-sertifikasi", status_code=status.HTTP_201_CREATED)
def create_master_sertifikasi(payload: MasterSertifikasiCreateSchema, db: Session = Depends(get_db),
                _user: Dict[str, Any] = Depends(require_admin_or_staff)):
    if not payload.kode_sertifikasi.strip() or not payload.nama_sertifikasi.strip():
        raise HTTPException(status_code=400, detail="Kode dan nama sertifikasi wajib diisi.")
    clean_kode = payload.kode_sertifikasi.strip().upper()

    # Validasi durasi: 0 (Selamanya / Always Active), 3, atau 5 tahun
    if payload.masa_berlaku_tahun not in (0, 3, 5):
        raise HTTPException(
            status_code=400,
            detail=f"Validasi Gagal: masa_berlaku_tahun harus bernilai 0 (Selamanya), 3, atau 5 tahun (input: {payload.masa_berlaku_tahun})."
        )

    if db.query(MasterJenisSertifikasi).filter(MasterJenisSertifikasi.kode_sertifikasi == clean_kode).first():
        raise HTTPException(status_code=409, detail=f"Kode sertifikasi '{clean_kode}' sudah terdaftar.")

    new_master = MasterJenisSertifikasi(
        kode_sertifikasi=clean_kode,
        nama_sertifikasi=payload.nama_sertifikasi.strip(),
        masa_berlaku_tahun=payload.masa_berlaku_tahun,
        lembaga_penerbit=payload.lembaga_penerbit.strip() if payload.lembaga_penerbit else None,
        kategori_bidang=payload.kategori_bidang.strip() if payload.kategori_bidang else None
    )
    db.add(new_master)
    record_audit("TAMBAH_MASTER", "Master Sertifikasi", clean_kode, f"{new_master.nama_sertifikasi} ({new_master.masa_berlaku_tahun} tahun)", _user, db=db)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail=f"Kode sertifikasi '{clean_kode}' sudah terdaftar.")
    db.refresh(new_master)
    return {"status": "success", "message": "Master jenis sertifikasi berhasil ditambahkan.", "data": new_master.to_dict()}


@router.put("/api/master-sertifikasi/{id_jenis}")
def update_master_sertifikasi(
    id_jenis: int,
    payload: MasterSertifikasiUpdateSchema,
    db: Session = Depends(get_db),
    _user: Dict[str, Any] = Depends(require_admin_or_staff)
):
    item = db.query(MasterJenisSertifikasi).filter(MasterJenisSertifikasi.id_jenis_sertifikasi == id_jenis).first()
    if not item:
        raise HTTPException(status_code=404, detail=f"Master sertifikasi dengan ID {id_jenis} tidak ditemukan.")

    if payload.masa_berlaku_tahun is not None:
        if payload.masa_berlaku_tahun not in (0, 3, 5):
            raise HTTPException(
                status_code=400,
                detail=f"Validasi Gagal: masa_berlaku_tahun harus bernilai 0 (Selamanya), 3, atau 5 tahun (input: {payload.masa_berlaku_tahun})."
            )
        item.masa_berlaku_tahun = payload.masa_berlaku_tahun

    if payload.kode_sertifikasi:
        clean_kode = payload.kode_sertifikasi.strip().upper()
        if clean_kode != item.kode_sertifikasi:
            if db.query(MasterJenisSertifikasi).filter(MasterJenisSertifikasi.kode_sertifikasi == clean_kode).first():
                raise HTTPException(status_code=409, detail=f"Kode sertifikasi '{clean_kode}' sudah terdaftar.")
            item.kode_sertifikasi = clean_kode

    if payload.nama_sertifikasi:
        item.nama_sertifikasi = payload.nama_sertifikasi.strip()
    if payload.lembaga_penerbit is not None:
        item.lembaga_penerbit = payload.lembaga_penerbit.strip()
    if payload.kategori_bidang is not None:
        item.kategori_bidang = payload.kategori_bidang.strip()

    record_audit("UBAH_MASTER", "Master Sertifikasi", item.kode_sertifikasi,
                 f"{item.nama_sertifikasi} ({item.masa_berlaku_tahun} tahun). Tanggal expired sertifikat yang sudah terbit tidak berubah.",
                 _user, db=db)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail=f"Kode sertifikasi '{item.kode_sertifikasi}' sudah terdaftar.")
    db.refresh(item)
    return {"status": "success", "message": "Master jenis sertifikasi berhasil diperbarui.", "data": item.to_dict()}


@router.delete("/api/master-sertifikasi/{id_jenis}")
def delete_master_sertifikasi(id_jenis: int, db: Session = Depends(get_db),
                _user: Dict[str, Any] = Depends(require_admin_or_staff)):
    item = db.query(MasterJenisSertifikasi).filter(MasterJenisSertifikasi.id_jenis_sertifikasi == id_jenis).first()
    if not item:
        raise HTTPException(status_code=404, detail=f"Master sertifikasi dengan ID {id_jenis} tidak ditemukan.")
    from models import Sertifikasi, RiwayatSertifikasi
    used = db.query(Sertifikasi.id_sertifikasi).filter(Sertifikasi.id_jenis_sertifikasi == id_jenis).count()
    used_riw = db.query(RiwayatSertifikasi.id_riwayat).filter(RiwayatSertifikasi.id_jenis_sertifikasi == id_jenis).count()
    if used or used_riw:
        raise HTTPException(
            status_code=400,
            detail=f"Gagal menghapus: master ini masih dipakai {used} data sertifikat dan {used_riw} arsip riwayat.",
        )
    db.delete(item)
    record_audit("HAPUS_MASTER", "Master Sertifikasi", item.kode_sertifikasi, item.nama_sertifikasi, _user, db=db)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=400, detail="Gagal menghapus: master sertifikasi masih direferensikan oleh data lain.")
    return {"status": "success", "message": f"Master jenis sertifikasi '{item.kode_sertifikasi}' berhasil dihapus."}
