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
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from config.database import get_db
from models import KodeJabatan, Pegawai, MasterJenisSertifikasi
from services.rbac_middleware import require_admin, require_admin_or_staff, require_any_authenticated

router = APIRouter(tags=["Master Data (Theo)"])

EMAIL_REGEX = r"^[\w\.-]+@[\w\.-]+\.\w+$"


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
def list_jabatan(db: Session = Depends(get_db)):
    items = db.query(KodeJabatan).order_by(KodeJabatan.kode_jabatan.asc()).all()
    return {"status": "success", "total": len(items), "data": [item.to_dict() for item in items]}


@router.get("/api/jabatan/{id_jabatan}")
def get_jabatan(id_jabatan: int, db: Session = Depends(get_db)):
    item = db.query(KodeJabatan).filter(KodeJabatan.id_jabatan == id_jabatan).first()
    if not item:
        raise HTTPException(status_code=404, detail=f"Kode jabatan dengan ID {id_jabatan} tidak ditemukan.")
    return {"status": "success", "data": item.to_dict()}


@router.post("/api/jabatan", status_code=status.HTTP_201_CREATED)
def create_jabatan(
    payload: JabatanCreateSchema,
    db: Session = Depends(get_db),
    _: None = Depends(verify_admin_role)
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
    db.commit()
    db.refresh(new_jabatan)
    return {"status": "success", "message": "Kode jabatan berhasil ditambahkan.", "data": new_jabatan.to_dict()}


@router.put("/api/jabatan/{id_jabatan}")
def update_jabatan(
    id_jabatan: int,
    payload: JabatanUpdateSchema,
    db: Session = Depends(get_db),
    _: None = Depends(verify_admin_role)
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

    db.commit()
    db.refresh(item)
    return {"status": "success", "message": "Kode jabatan berhasil diperbarui.", "data": item.to_dict()}


@router.delete("/api/jabatan/{id_jabatan}")
def delete_jabatan(
    id_jabatan: int,
    db: Session = Depends(get_db),
    _: None = Depends(verify_admin_role)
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
    db.commit()
    return {"status": "success", "message": f"Kode jabatan '{item.kode_jabatan}' berhasil dihapus."}


# ==============================================================================
# 2. ENDPOINT PEGAWAI (CRUD MASTER PEGAWAI DENGAN EMAIL WAJIB NOT NULL)
# ==============================================================================

@router.get("/api/pegawai")
def list_pegawai(
    unit_kerja: Optional[str] = Query(None),
    status_aktif: Optional[int] = Query(None),
    search: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_any_authenticated)
):
    query = db.query(Pegawai)
    if current_user.get("role") == "viewer":
        query = query.filter(Pegawai.id_pegawai == int(current_user.get("id_pegawai", -1)))
    if unit_kerja:
        query = query.filter(Pegawai.unit_kerja == unit_kerja)
    if status_aktif is not None:
        query = query.filter(Pegawai.status_aktif == status_aktif)
    if search:
        s = f"%{search.strip()}%"
        query = query.filter(
            (Pegawai.nama_lengkap.ilike(s)) |
            (Pegawai.nid.ilike(s)) |
            (Pegawai.email_korporat.ilike(s))
        )

    items = query.order_by(Pegawai.nama_lengkap.asc()).all()
    return {"status": "success", "total": len(items), "data": [item.to_dict() for item in items]}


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
    clean_nid = payload.nid.strip().upper()
    clean_email = payload.email_korporat.strip().lower()

    # Validasi format email korporat
    if not re.match(EMAIL_REGEX, clean_email):
        raise HTTPException(status_code=400, detail="Format email_korporat tidak valid.")

    # Validasi keberadaan Jabatan
    jabatan = db.query(KodeJabatan).filter(KodeJabatan.id_jabatan == payload.id_jabatan).first()
    if not jabatan:
        raise HTTPException(status_code=400, detail=f"ID Jabatan {payload.id_jabatan} tidak ditemukan.")

    # Validasi NID Unik
    if db.query(Pegawai).filter(Pegawai.nid == clean_nid).first():
        raise HTTPException(status_code=409, detail=f"NID '{clean_nid}' sudah terdaftar.")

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
    db.commit()
    db.refresh(new_pegawai)
    return {"status": "success", "message": "Data pegawai berhasil disimpan.", "data": new_pegawai.to_dict()}


@router.put("/api/pegawai/{id_pegawai}")
def update_pegawai(id_pegawai: int, payload: PegawaiUpdateSchema, db: Session = Depends(get_db),
                _user: Dict[str, Any] = Depends(require_admin_or_staff)):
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

    if payload.nid:
        clean_nid = payload.nid.strip().upper()
        if clean_nid != item.nid:
            if db.query(Pegawai).filter(Pegawai.nid == clean_nid).first():
                raise HTTPException(status_code=409, detail=f"NID '{clean_nid}' sudah dipakai pegawai lain.")
            item.nid = clean_nid

    if payload.nama_lengkap:
        item.nama_lengkap = payload.nama_lengkap.strip()
    if payload.unit_kerja:
        item.unit_kerja = payload.unit_kerja.strip()
    if payload.status_aktif is not None:
        item.status_aktif = payload.status_aktif

    db.commit()
    db.refresh(item)
    return {"status": "success", "message": "Data pegawai berhasil diperbarui.", "data": item.to_dict()}


@router.delete("/api/pegawai/{id_pegawai}")
def delete_pegawai(id_pegawai: int, db: Session = Depends(get_db),
                _user: Dict[str, Any] = Depends(require_admin_or_staff)):
    item = db.query(Pegawai).filter(Pegawai.id_pegawai == id_pegawai).first()
    if not item:
        raise HTTPException(status_code=404, detail=f"Pegawai dengan ID {id_pegawai} tidak ditemukan.")

    db.delete(item)
    db.commit()
    return {"status": "success", "message": f"Pegawai '{item.nama_lengkap}' ({item.nid}) berhasil dihapus."}


@router.post("/api/pegawai/bulk-delete")
def bulk_delete_pegawai(payload: BulkDeletePegawaiSchema, db: Session = Depends(get_db),
                _user: Dict[str, Any] = Depends(require_admin_or_staff)):
    if not payload.ids:
        raise HTTPException(status_code=400, detail="Daftar ID pegawai tidak boleh kosong.")
    items = db.query(Pegawai).filter(Pegawai.id_pegawai.in_(payload.ids)).all()
    count = len(items)
    for item in items:
        db.delete(item)
    db.commit()
    return {"status": "success", "message": f"{count} data pegawai berhasil dihapus.", "deleted_count": count}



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
    clean_kode = payload.kode_sertifikasi.strip().upper()

    # Validasi durasi mutlak 3 atau 5 tahun
    if payload.masa_berlaku_tahun not in (3, 5):
        raise HTTPException(
            status_code=400,
            detail=f"Validasi Gagal: masa_berlaku_tahun harus bernilai 3 atau 5 tahun (input: {payload.masa_berlaku_tahun})."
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
    db.commit()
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
        if payload.masa_berlaku_tahun not in (3, 5):
            raise HTTPException(
                status_code=400,
                detail=f"Validasi Gagal: masa_berlaku_tahun harus bernilai 3 atau 5 tahun (input: {payload.masa_berlaku_tahun})."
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

    db.commit()
    db.refresh(item)
    return {"status": "success", "message": "Master jenis sertifikasi berhasil diperbarui.", "data": item.to_dict()}


@router.delete("/api/master-sertifikasi/{id_jenis}")
def delete_master_sertifikasi(id_jenis: int, db: Session = Depends(get_db),
                _user: Dict[str, Any] = Depends(require_admin_or_staff)):
    item = db.query(MasterJenisSertifikasi).filter(MasterJenisSertifikasi.id_jenis_sertifikasi == id_jenis).first()
    if not item:
        raise HTTPException(status_code=404, detail=f"Master sertifikasi dengan ID {id_jenis} tidak ditemukan.")

    db.delete(item)
    db.commit()
    return {"status": "success", "message": f"Master jenis sertifikasi '{item.kode_sertifikasi}' berhasil dihapus."}
