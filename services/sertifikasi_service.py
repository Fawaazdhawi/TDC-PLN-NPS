# ============================================================================
# KATEGORI        : BACKEND SERVICE - SERTIFIKASI, RIWAYAT ACID & PELATIHAN
# FUNGSI          : Kalkulasi masa berlaku 0/3/5 tahun, CRUD sertifikasi &
#                   perpanjangan ACID, riwayat terarsip, pelatihan non-expired,
#                   KPI eksekutif, soft-delete, PDF, & bulk ZIP sertifikat/pelatihan.
# CARI            : [CARI: sertifikasi service, masa berlaku, perpanjangan ACID, pelatihan, KPI eksekutif, bulk zip]
# TITIK UBAH UTAMA: calculate_expiry_and_status, query_sertifikasi, create_new_sertifikasi, renew_existing_sertifikasi, get_executive_dashboard_summary, build_sertifikasi_bulk_zip
# ============================================================================

"""
Service Logika Bisnis Sertifikasi (Masa Berlaku 3/5 Tahun), Arsip History ACID,
Pelatihan Non-Expired, & Agregasi Statistik Dashboard Eksekutif Manajemen
PIC: Ahmad Dafa Salam (Dafa)

FASE 3 (hardening):
- Satu jalur data: SQLAlchemy (tanpa list cadangan di memori).
- Status dihitung dari `tgl_expired` yang tersimpan, berbasis tanggal WIB.
- Daftar memakai eager-loading (tanpa N+1 query) + filter/sort/pagination di SQL (opsional).
- PDF berversi di tabel `dokumen`; perpanjangan memindahkan versi lama ke riwayat (tidak tertimpa).
- Perpanjangan bisa sekaligus mengunggah PDF baru dalam SATU transaksi (SELECT ... FOR UPDATE).
- Dashboard memakai agregasi GROUP BY di database.
"""

import logging
import re
from datetime import date, datetime, timedelta
from typing import Dict, Any, List, Optional, Sequence, Tuple, Union

logger = logging.getLogger("tdc.sertifikasi")

from fastapi import HTTPException, status

from config.timeutil import today_wib
from services.file_ingest_service import validate_and_store_single_pdf

STATUS_WARNING_DAYS = 60
ARCHIVE_EXPIRED_YEARS = 3
WARNA = {"AKTIF": "#16A34A", "WARNING": "#EAB308", "EXPIRED": "#DC2626"}


def _archive_cutoff(today: date) -> date:
    """Batas tanggal kedaluwarsa (> 3 tahun) yang otomatis masuk arsip dashboard."""
    try:
        return today.replace(year=today.year - ARCHIVE_EXPIRED_YEARS)
    except ValueError:
        return date(today.year - ARCHIVE_EXPIRED_YEARS, 2, 28)


def _non_archived_filter(Sertifikasi, today: date):
    return Sertifikasi.tgl_expired >= _archive_cutoff(today)


def _archived_expired_filter(Sertifikasi, today: date):
    return Sertifikasi.tgl_expired < _archive_cutoff(today)


# ==============================================================================
# KALKULASI MASA BERLAKU (3 ATAU 5 TAHUN) & STATUS WARNA
# ==============================================================================
def add_years_safely(d: date, years: int) -> date:
    """Menambahkan sejumlah tahun (3 atau 5 tahun) ke tanggal terbit dengan penanganan tahun kabisat."""
    try:
        return d.replace(year=d.year + years)
    except ValueError:
        # 29 Februari ditambah ke tahun non-kabisat -> 28 Februari
        return d.replace(month=2, day=28, year=d.year + years)


def status_from_days(sisa_hari: int) -> Tuple[str, str]:
    if sisa_hari < 0:
        return "EXPIRED", WARNA["EXPIRED"]
    if sisa_hari <= STATUS_WARNING_DAYS:
        return "WARNING", WARNA["WARNING"]
    return "AKTIF", WARNA["AKTIF"]


def _parse_date(value: str, view: str = "SertifikasiModalView") -> date:
    try:
        return datetime.strptime(str(value).strip()[:10], "%Y-%m-%d").date()
    except (ValueError, TypeError):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "status": "error",
                "error_code": "INVALID_DATE_FORMAT",
                "message": f"Format tanggal '{value}' tidak valid. Gunakan YYYY-MM-DD.",
                "mvc_trace": {"view_origin": view, "controller": "SertifikasiController", "loop_back_view": view},
            },
        )


def calculate_expiry_and_status(
    tgl_terbit_str: str,
    masa_berlaku_tahun: int,
    reference_date: Optional[date] = None
) -> Dict[str, Any]:
    """
    Menghitung tgl_expired otomatis berdasarkan masa_berlaku_tahun (0=Selamanya/Always Active, 3, atau 5 tahun dari Master)
    dan menentukan status warna indikator Dashboard:
    - ALWAYS_ACTIVE (Hijau #16A34A): Masa berlaku selamanya (masa_berlaku_tahun == 0)
    - AKTIF   (Hijau  #16A34A): Sisa masa berlaku > 60 hari
    - WARNING (Kuning #EAB308): Sisa masa berlaku 0 s.d. 60 hari (H-60 & H-30)
    - EXPIRED (Merah  #DC2626): Sisa masa berlaku < 0 hari (sudah lewat tgl_expired)
    """
    tgl_terbit_dt = _parse_date(tgl_terbit_str)
    today = reference_date or today_wib()
    if int(masa_berlaku_tahun) == 0:
        return {
            "tgl_terbit": tgl_terbit_dt.isoformat(),
            "tgl_expired": None,
            "tgl_expired_db": "9999-12-31",
            "masa_berlaku_tahun": 0,
            "is_permanent": True,
            "sisa_hari": None,
            "status_masa_berlaku": "ALWAYS_ACTIVE",
            "status_db": "AKTIF",
            "warna_indikator": WARNA["AKTIF"],
        }
    tgl_expired_dt = add_years_safely(tgl_terbit_dt, int(masa_berlaku_tahun))
    sisa_hari = (tgl_expired_dt - today).days
    status_label, warna_hex = status_from_days(sisa_hari)
    return {
        "tgl_terbit": tgl_terbit_dt.isoformat(),
        "tgl_expired": tgl_expired_dt.isoformat(),
        "tgl_expired_db": tgl_expired_dt.isoformat(),
        "masa_berlaku_tahun": int(masa_berlaku_tahun),
        "is_permanent": False,
        "sisa_hari": sisa_hari,
        "status_masa_berlaku": status_label,
        "status_db": status_label,
        "warna_indikator": warna_hex,
    }


def _db_error(exc: Exception, view: str = "SertifikasiModalView") -> HTTPException:
    """Error database TIDAK ditelan diam-diam: API mengembalikan 503 terstruktur (bukan sukses palsu)."""
    logger.error("Operasi database gagal: %r", exc)
    return HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail={
            "status": "error",
            "error_code": "DATABASE_UNAVAILABLE",
            "message": "Data belum tersimpan karena database sedang tidak dapat dihubungi. Silakan coba lagi.",
            "mvc_trace": {"loop_back_view": view},
        },
    )


def _not_found(error_code: str, message: str, model: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail={
            "status": "error",
            "error_code": error_code,
            "message": message,
            "mvc_trace": {
                "view_origin": "SertifikasiModalView",
                "controller": "SertifikasiController",
                "model_queried": model,
                "loop_back_view": "SertifikasiModalView",
            },
        },
    )


def _conflict(error_code: str, message: str, view: str = "SertifikasiModalView") -> HTTPException:
    return HTTPException(status_code=status.HTTP_409_CONFLICT,
                         detail={"status": "error", "error_code": error_code, "message": message,
                                 "mvc_trace": {"loop_back_view": view}})


def _session():
    from config.database import SessionLocal, init_database
    init_database()
    return SessionLocal()


def escape_like(s: str) -> str:
    return s.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


# ==============================================================================
# MASTER & PEGAWAI
# ==============================================================================
def get_master_jenis_sertifikasi(id_jenis_sertifikasi: int, db: Optional[Any] = None) -> Dict[str, Any]:
    from models import MasterJenisSertifikasi
    own_db = db is None
    try:
        db = db if db is not None else _session()
        try:
            m = db.query(MasterJenisSertifikasi).filter(
                MasterJenisSertifikasi.id_jenis_sertifikasi == int(id_jenis_sertifikasi)).first()
            master = m.to_dict() if m else None
        finally:
            if own_db:
                db.close()
    except HTTPException:
        raise
    except Exception as exc:
        raise _db_error(exc)
    if not master:
        raise _not_found("MASTER_SERTIFIKASI_NOT_FOUND",
                         f"Kode Jenis Sertifikasi dengan ID {id_jenis_sertifikasi} tidak ditemukan di Tabel Master.",
                         "MasterSertifikasiModel (master_jenis_sertifikasi)")
    return master


def list_master_sertifikasi_options() -> List[Dict[str, Any]]:
    from models import MasterJenisSertifikasi
    try:
        db = _session()
        try:
            items = db.query(MasterJenisSertifikasi).order_by(MasterJenisSertifikasi.kode_sertifikasi.asc()).all()
            return [m.to_dict() for m in items]
        finally:
            db.close()
    except Exception as exc:
        raise _db_error(exc)


def get_pegawai_by_id(id_pegawai: int, allow_deleted: bool = False, db: Optional[Any] = None) -> Dict[str, Any]:
    from sqlalchemy.orm import joinedload
    from models import Pegawai
    own_db = db is None
    try:
        db = db if db is not None else _session()
        try:
            p = (
                db.query(Pegawai)
                .options(joinedload(Pegawai.jabatan))
                .filter(Pegawai.id_pegawai == int(id_pegawai))
                .first()
            )
            peg = p.to_dict() if p and (allow_deleted or p.deleted_at is None) else None
        finally:
            if own_db:
                db.close()
    except HTTPException:
        raise
    except Exception as exc:
        raise _db_error(exc)
    if not peg:
        raise _not_found("PEGAWAI_NOT_FOUND", f"Pegawai dengan ID {id_pegawai} tidak ditemukan.", "PegawaiModel (pegawai)")
    return peg


# ==============================================================================
# DAFTAR SERTIFIKASI (FILTER, SORT, PAGINATION DI SQL)
# ==============================================================================
def _enrich(item, today: date) -> Dict[str, Any]:
    d = item.to_dict()
    perm = item.is_permanent() if hasattr(item, "is_permanent") else (
        (item.master_jenis is not None and int(item.master_jenis.masa_berlaku_tahun) == 0)
        or (item.tgl_expired is not None and item.tgl_expired.year >= 9999)
    )
    if perm:
        d["is_permanent"] = True
        d["masa_berlaku_tahun"] = 0
        d["tgl_expired"] = None
        d["sisa_hari"] = None
        d["status_masa_berlaku"] = "ALWAYS_ACTIVE"
        d["warna_indikator"] = WARNA["AKTIF"]
        d["is_archived_expired"] = False
    else:
        sisa = (item.tgl_expired - today).days if item.tgl_expired else 0
        st, warna = status_from_days(sisa)
        d["is_permanent"] = False
        d["sisa_hari"] = sisa
        d["status_masa_berlaku"] = st
        d["warna_indikator"] = warna
        d["is_archived_expired"] = bool(item.tgl_expired is not None and item.tgl_expired < _archive_cutoff(today))
    if item.master_jenis:
        d["lembaga_penerbit"] = item.master_jenis.lembaga_penerbit
        d["kategori_bidang"] = item.master_jenis.kategori_bidang
    return d


def _status_filter(query, Sertifikasi, status_value: str, today: date):
    s = (status_value or "").strip().upper()
    if s in ("BERLAKU", "MASIH_BERLAKU", "VALID"):
        return query.filter(Sertifikasi.tgl_expired >= today)
    if s in ("ALWAYS_ACTIVE", "ALWAYS ACTIVE", "SELAMANYA", "PERMANEN"):
        return query.filter(Sertifikasi.tgl_expired >= date(9999, 1, 1))
    if s == "EXPIRED":
        return query.filter(Sertifikasi.tgl_expired < today)
    if s == "WARNING":
        return query.filter(Sertifikasi.tgl_expired >= today,
                            Sertifikasi.tgl_expired <= today + timedelta(days=STATUS_WARNING_DAYS))
    if s == "AKTIF":
        return query.filter(Sertifikasi.tgl_expired > today + timedelta(days=STATUS_WARNING_DAYS))
    return query


SORT_FIELDS = {
    "tgl_expired": "tgl_expired", "sisa_hari": "tgl_expired", "tgl_terbit": "tgl_terbit",
    "tahun": "tahun_sertifikasi", "judul": "judul_sertifikasi", "nomor": "nomor_sertifikat",
    "nama": "nama_lengkap", "nid": "nid", "unit": "unit_kerja", "id": "id_sertifikasi",
}


def query_sertifikasi(
    id_pegawai: Optional[int] = None,
    status_value: Optional[str] = None,
    q: Optional[str] = None,
    tahun: Optional[int] = None,
    tahun_mulai: Optional[int] = None,
    tahun_selesai: Optional[int] = None,
    kode_sertifikasi: Optional[str] = None,
    resource_code: Optional[str] = None,
    unit_kerja: Optional[Union[str, Sequence[str]]] = None,
    sisa_min: Optional[int] = None,
    sisa_max: Optional[int] = None,
    include_archived: bool = False,
    archived_only: bool = False,
    sort: str = "aktif_dulu",
    order: str = "asc",
    page: Optional[int] = 1,
    page_size: int = 50,
    limit: Optional[int] = None,
    db: Optional[Any] = None,
) -> Dict[str, Any]:
    """Query sertifikasi aktif dengan `contains_eager` tunggal + pagination server-side (`default=50, max=200`)."""
    from sqlalchemy import case, or_
    from sqlalchemy.orm import contains_eager
    from models import Sertifikasi, Pegawai, KodeJabatan, MasterJenisSertifikasi
    today = today_wib()
    own_db = db is None
    eff_limit = min(200, max(1, int(limit if limit is not None else (page_size or 50))))
    try:
        db = db if db is not None else _session()
        try:
            base_q = (
                db.query(Sertifikasi)
                .join(Pegawai, Sertifikasi.id_pegawai == Pegawai.id_pegawai)
                .outerjoin(KodeJabatan, Pegawai.id_jabatan == KodeJabatan.id_jabatan)
                .outerjoin(MasterJenisSertifikasi, Sertifikasi.id_jenis_sertifikasi == MasterJenisSertifikasi.id_jenis_sertifikasi)
                .filter(Pegawai.deleted_at.is_(None), Sertifikasi.deleted_at.is_(None))
            )
            if archived_only:
                base_q = base_q.filter(_archived_expired_filter(Sertifikasi, today))
            elif not include_archived:
                base_q = base_q.filter(_non_archived_filter(Sertifikasi, today))
            if id_pegawai is not None:
                base_q = base_q.filter(Sertifikasi.id_pegawai == int(id_pegawai))
            if status_value:
                base_q = _status_filter(base_q, Sertifikasi, status_value, today)
            if tahun:
                base_q = base_q.filter(Sertifikasi.tahun_sertifikasi == int(tahun))
            elif tahun_mulai is not None and tahun_selesai is not None:
                base_q = base_q.filter(_tahun_range_filter(Sertifikasi, tahun_mulai, tahun_selesai))
            if kode_sertifikasi:
                base_q = base_q.filter(MasterJenisSertifikasi.kode_sertifikasi == kode_sertifikasi.strip().upper())
            if resource_code:
                base_q = base_q.filter(Sertifikasi.resource_code == resource_code.strip().upper())
            unit_clause = _unit_kerja_filter(Pegawai, unit_kerja)
            if unit_clause is not None:
                base_q = base_q.filter(unit_clause)
            if sisa_min is not None:
                base_q = base_q.filter(
                    Sertifikasi.tgl_expired >= today + timedelta(days=int(sisa_min)),
                    Sertifikasi.tgl_expired < date(9999, 1, 1),
                )
            if sisa_max is not None:
                base_q = base_q.filter(
                    Sertifikasi.tgl_expired <= today + timedelta(days=int(sisa_max)),
                    Sertifikasi.tgl_expired < date(9999, 1, 1),
                )
            if q and q.strip():
                like = f"%{escape_like(q.strip())}%"
                base_q = base_q.filter(or_(Pegawai.nama_lengkap.ilike(like, escape="\\"), Pegawai.nid.ilike(like, escape="\\"),
                                           Sertifikasi.judul_sertifikasi.ilike(like, escape="\\"),
                                           Sertifikasi.nomor_sertifikat.ilike(like, escape="\\"),
                                           Sertifikasi.resource_code.ilike(like, escape="\\")))
            sort_key = (sort or "aktif_dulu").lower()
            if sort_key == "aktif_dulu":
                warn_limit = today + timedelta(days=STATUS_WARNING_DAYS)
                perm_limit = date(9999, 1, 1)
                status_rank = case(
                    (Sertifikasi.tgl_expired >= perm_limit, 0),
                    (Sertifikasi.tgl_expired > warn_limit, 1),
                    (Sertifikasi.tgl_expired >= today, 2),
                    else_=3,
                )
                order_clauses = [status_rank.asc(), Sertifikasi.tgl_expired.desc(), Sertifikasi.id_sertifikasi.asc()]
            else:
                col_name = SORT_FIELDS.get(sort_key, "tgl_expired")
                col = getattr(Pegawai, col_name) if col_name in ("nama_lengkap", "nid", "unit_kerja") else getattr(Sertifikasi, col_name)
                col = col.desc() if (order or "asc").lower() == "desc" else col.asc()
                order_clauses = [col, Sertifikasi.id_sertifikasi.asc()]
            eager_q = base_q.options(
                contains_eager(Sertifikasi.pegawai).contains_eager(Pegawai.jabatan),
                contains_eager(Sertifikasi.master_jenis),
            ).order_by(*order_clauses)

            if page is not None:
                page = max(1, int(page))
                total = base_q.count()
                items = eager_q.offset((page - 1) * eff_limit).limit(eff_limit).all()
            else:
                items = eager_q.all()
                total = len(items)
            rows = [_enrich(i, today) for i in items]
        finally:
            if own_db:
                db.close()
    except HTTPException:
        raise
    except Exception as exc:
        raise _db_error(exc, "SertifikasiTableView")
    result: Dict[str, Any] = {"total": total, "data": rows}
    if page is not None:
        pages = (total + eff_limit - 1) // eff_limit if total else 1
        result.update({
            "page": page,
            "limit": eff_limit,
            "page_size": eff_limit,
            "pages": pages,
            "has_more": (page * eff_limit) < total,
        })
    return result


def list_all_sertifikasi(filter_id_pegawai: Optional[int] = None, filter_status: Optional[str] = None) -> List[Dict[str, Any]]:
    """Daftar sertifikasi aktif lengkap (khusus helper internal)."""
    return query_sertifikasi(id_pegawai=filter_id_pegawai, status_value=filter_status, page=None)["data"]


# Mengembalikan ID pegawai pemilik baris sertifikasi untuk validasi self-access viewer
def get_sertifikasi_owner_id(id_sertifikasi: int) -> Optional[int]:
    from models import Sertifikasi
    try:
        db = _session()
        try:
            s = db.query(Sertifikasi.id_pegawai).filter(Sertifikasi.id_sertifikasi == int(id_sertifikasi), Sertifikasi.deleted_at.is_(None)).first()
            return int(s[0]) if s else None
        finally:
            db.close()
    except HTTPException:
        raise
    except Exception as exc:
        raise _db_error(exc)


# Mengembalikan ID pegawai pemilik baris pelatihan untuk validasi self-access viewer
def get_pelatihan_owner_id(id_pelatihan: int) -> Optional[int]:
    from models import Pelatihan
    try:
        db = _session()
        try:
            p = db.query(Pelatihan.id_pegawai).filter(Pelatihan.id_pelatihan == int(id_pelatihan), Pelatihan.deleted_at.is_(None)).first()
            return int(p[0]) if p else None
        finally:
            db.close()
    except HTTPException:
        raise
    except Exception as exc:
        raise _db_error(exc)


# ==============================================================================
# SERTIFIKASI BARU
# ==============================================================================
def create_new_sertifikasi(
    id_pegawai: int,
    id_jenis_sertifikasi: int,
    nomor_sertifikat: str,
    judul_sertifikasi: str,
    tahun_sertifikasi: int,
    tgl_terbit: str,
    original_pdf_filename: str = "sertifikat_upload.pdf",
    pdf_bytes: Optional[bytes] = None,
    user: Optional[Dict[str, Any]] = None,
    resource_code: Optional[str] = None,
    level_skp: Optional[str] = None,
    peran_skp: Optional[str] = None,
    institute_code: Optional[str] = None,
    subfolder_ftp: Optional[str] = None,
    masa_berlaku_override: Optional[int] = None,
) -> Dict[str, Any]:
    """
    Menambahkan sertifikasi baru:
    1. Ambil durasi 0 (Selamanya / Always Active) / 3 / 5 tahun dari master (atau masa_berlaku_override), hitung tgl_expired & status.
    2. Kombinasi [Pegawai + Judul + Tahun] yang sudah ada DITOLAK (409) — dulu data lama ditimpa diam-diam.
    3. PDF (opsional) disimpan dalam transaksi yang sama sebagai dokumen versi pertama.
    """
    from sqlalchemy import func
    from sqlalchemy.exc import IntegrityError
    from models import Sertifikasi
    from services.audit_service import record_audit
    from services.dokumen_service import attach_pdf_to_sertifikasi, prepare_pdf_for_storage, validate_pdf_upload
    from services.pdf_storage_service import build_download_filename
    from services.import_service import normalize_level_skp, resolve_resource_and_institute

    nomor = (nomor_sertifikat or "").strip()
    if not nomor:
        raise HTTPException(status_code=400, detail={"status": "error", "error_code": "NOMOR_WAJIB",
                                                     "message": "Nomor sertifikat wajib diisi sesuai dokumen.",
                                                     "mvc_trace": {"loop_back_view": "SertifikasiModalView"}})
    pre_opt = None
    if pdf_bytes is not None:
        validate_pdf_upload(pdf_bytes)
        pre_opt = prepare_pdf_for_storage(pdf_bytes)

    judul_final_seed = (judul_sertifikasi or "").strip()
    norm_lvl = normalize_level_skp(level_skp)
    doc_meta = None
    try:
        db = _session()
        try:
            pegawai = get_pegawai_by_id(id_pegawai, db=db)
            master = get_master_jenis_sertifikasi(id_jenis_sertifikasi, db=db)
            effective_masa = int(masa_berlaku_override) if masa_berlaku_override is not None else int(master["masa_berlaku_tahun"])
            calc = calculate_expiry_and_status(tgl_terbit, effective_masa)
            pdf_info = validate_and_store_single_pdf(
                original_filename=original_pdf_filename, file_bytes=None, nid=pegawai["nid"],
                nama_pegawai=pegawai["nama_lengkap"], kode_sertifikasi=master["kode_sertifikasi"], tahun=tahun_sertifikasi,
                write_placeholder=False,
            )
            judul_final = judul_final_seed or master["nama_sertifikasi"]
            rc_resolved, ic_resolved = resolve_resource_and_institute(
                judul=judul_final,
                peran_skp=peran_skp,
                level_skp=norm_lvl,
                resource_code_in=resource_code,
                institute_code_in=institute_code,
            )

            dup = db.query(Sertifikasi).filter(
                Sertifikasi.id_pegawai == int(id_pegawai),
                func.lower(Sertifikasi.judul_sertifikasi) == judul_final.lower(),
                Sertifikasi.tahun_sertifikasi == int(tahun_sertifikasi),
            ).first()
            if dup and dup.deleted_at is None:
                raise _conflict("DUPLIKAT_SERTIFIKASI",
                                f"Sertifikat '{judul_final}' tahun {tahun_sertifikasi} milik {pegawai['nama_lengkap']} sudah tercatat "
                                f"(ID {dup.id_sertifikasi}). Gunakan tombol Perpanjang untuk periode baru, atau Ganti Scan untuk memperbaiki PDF.")
            if dup is not None:
                # Pulihkan baris yang pernah di-soft-delete agar tidak melanggar uq_sertifikasi_anti_duplikat
                dup.deleted_at = None
                dup.id_jenis_sertifikasi = int(id_jenis_sertifikasi)
                dup.nomor_sertifikat = nomor
                dup.judul_sertifikasi = judul_final
                dup.tgl_terbit = _parse_date(calc["tgl_terbit"])
                dup.tgl_expired = _parse_date(calc["tgl_expired_db"])
                dup.status_masa_berlaku = calc["status_db"]
                dup.resource_code = rc_resolved
                dup.level_skp = norm_lvl
                dup.peran_skp = (peran_skp or "").strip() or None
                dup.institute_code = ic_resolved
                dup.subfolder_ftp = (subfolder_ftp or "").strip() or None
                sert_db = dup
                db.flush()
            else:
                sert_db = Sertifikasi(
                    id_pegawai=int(id_pegawai), id_jenis_sertifikasi=int(id_jenis_sertifikasi), nomor_sertifikat=nomor,
                    judul_sertifikasi=judul_final, tahun_sertifikasi=int(tahun_sertifikasi),
                    tgl_terbit=_parse_date(calc["tgl_terbit"]), tgl_expired=_parse_date(calc["tgl_expired_db"]),
                    status_masa_berlaku=calc["status_db"], file_pdf_path=None, perpanjangan_ke=0,
                    resource_code=rc_resolved, level_skp=norm_lvl, peran_skp=(peran_skp or "").strip() or None,
                    institute_code=ic_resolved, subfolder_ftp=(subfolder_ftp or "").strip() or None,
                )
                db.add(sert_db)
                db.flush()
            if pdf_bytes is not None:
                doc_meta = attach_pdf_to_sertifikasi(
                    db, sert_db, pdf_bytes,
                    build_download_filename(pegawai["nid"], pegawai["nama_lengkap"], judul_final),
                    (user or {}).get("id_user"),
                    pre_optimized=pre_opt,
                )
            record_audit("TAMBAH_SERTIFIKASI", "Sertifikasi", sert_db.id_sertifikasi,
                         f"{judul_final} ({nomor}) untuk {pegawai['nama_lengkap']} ({pegawai['nid']})", user, db=db)
            db.commit()
            new_id = sert_db.id_sertifikasi
        except IntegrityError:
            db.rollback()
            raise _conflict("DUPLIKAT_SERTIFIKASI", f"Sertifikat '{judul_final}' tahun {tahun_sertifikasi} untuk pegawai ini sudah tercatat.")
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()
    except HTTPException:
        raise
    except Exception as exc:
        raise _db_error(exc)

    return {
        "id_sertifikasi": new_id,
        "id_pegawai": int(id_pegawai),
        "nid": pegawai["nid"],
        "nama_lengkap": pegawai["nama_lengkap"],
        "email_korporat": pegawai["email_korporat"],
        "unit_kerja": pegawai["unit_kerja"],
        "id_jenis_sertifikasi": int(id_jenis_sertifikasi),
        "kode_sertifikasi": master["kode_sertifikasi"],
        "masa_berlaku_tahun": calc["masa_berlaku_tahun"],
        "is_permanent": calc["is_permanent"],
        "nomor_sertifikat": nomor,
        "judul_sertifikasi": judul_final,
        "tahun_sertifikasi": int(tahun_sertifikasi),
        "tgl_terbit": calc["tgl_terbit"],
        "tgl_expired": calc["tgl_expired"],
        "sisa_hari": calc["sisa_hari"],
        "status_masa_berlaku": calc["status_masa_berlaku"],
        "warna_indikator": calc["warna_indikator"],
        "resource_code": rc_resolved,
        "level_skp": norm_lvl,
        "peran_skp": (peran_skp or "").strip() or None,
        "institute_code": ic_resolved,
        "subfolder_ftp": (subfolder_ftp or "").strip() or None,
        # Nama baku hasil auto-rename (kompatibilitas). Status penyimpanan PDF sebenarnya ada di `pdf_tersimpan`.
        "file_pdf_path": pdf_info["file_pdf_path"],
        "standardized_pdf_name": pdf_info["standardized_filename"],
        "download_filename": build_download_filename(pegawai["nid"], pegawai["nama_lengkap"], judul_final),
        "pdf_tersimpan": doc_meta is not None,
        "dokumen": doc_meta,
    }


# ==============================================================================
# PERPANJANGAN (ACID) — ARSIP DATA & PDF LAMA, OPSIONAL PDF BARU DALAM TRANSAKSI YANG SAMA
# ==============================================================================
def renew_existing_sertifikasi(
    id_sertifikasi: int,
    nomor_sertifikat_baru: str,
    tahun_sertifikasi_baru: int,
    tgl_terbit_baru: str,
    archived_by_user_id: int,
    original_pdf_filename: str = "sertifikat_perpanjangan.pdf",
    pdf_bytes: Optional[bytes] = None,
    user: Optional[Dict[str, Any]] = None,
    old_pdf_bytes: Optional[bytes] = None,
    old_pdf_filename: str = "scan_sertifikat_lama.pdf",
    require_old_pdf: bool = False,
) -> Dict[str, Any]:
    """
    Dalam SATU transaksi:
    1. Kunci baris sertifikat (SELECT ... FOR UPDATE di PostgreSQL).
    2. Jika `old_pdf_bytes` dilampirkan, unggah terlebih dahulu sebagai scan periode lama sebelum diarsipkan.
    3. Jika `require_old_pdf=True` (aturan Mas Risanto R-05: "Kalau scan sertifikat sebelumnya gak ada, gak bisa diperpanjang"),
       tolak perpanjangan apabila sertifikat periode lama belum memiliki scan PDF (`id_dokumen` / `file_pdf_path`).
    4. INSERT salinan periode lama ke `riwayat_sertifikasi` (beserta pointer versi PDF lamanya).
    5. UPDATE sertifikat ke periode baru (+3/+5 tahun dari master), perpanjangan_ke + 1.
    6. Bila PDF baru dikirim, simpan sebagai versi dokumen baru.
    7. COMMIT — atau ROLLBACK seluruhnya (data & PDF lama tidak pernah hilang).
    """
    from sqlalchemy.exc import IntegrityError
    from models import Sertifikasi, RiwayatSertifikasi
    from services.audit_service import record_audit
    from services.dokumen_service import attach_pdf_to_sertifikasi, prepare_pdf_for_storage, validate_pdf_upload
    from services.pdf_storage_service import build_download_filename

    nomor = (nomor_sertifikat_baru or "").strip()
    if not nomor:
        raise HTTPException(status_code=400, detail={"status": "error", "error_code": "NOMOR_WAJIB",
                                                     "message": "Nomor sertifikat baru wajib diisi sesuai dokumen.",
                                                     "mvc_trace": {"loop_back_view": "SertifikasiModalView"}})
    pre_new_pdf = None
    pre_old_pdf = None
    if pdf_bytes is not None:
        validate_pdf_upload(pdf_bytes)
        pre_new_pdf = prepare_pdf_for_storage(pdf_bytes)
    if old_pdf_bytes is not None:
        validate_pdf_upload(old_pdf_bytes)
        pre_old_pdf = prepare_pdf_for_storage(old_pdf_bytes)
    tgl_baru = _parse_date(tgl_terbit_baru)
    try:
        db = _session()
    except Exception as exc:
        raise _db_error(exc)

    try:
        q = db.query(Sertifikasi).filter(Sertifikasi.id_sertifikasi == int(id_sertifikasi), Sertifikasi.deleted_at.is_(None))
        if db.bind is not None and db.bind.dialect.name == "postgresql":
            q = q.with_for_update()
        sert_db = q.first()
        if not sert_db:
            raise _not_found("SERTIFIKASI_NOT_FOUND", f"Data sertifikasi dengan ID {id_sertifikasi} tidak ditemukan.",
                             "SertifikasiModel (sertifikasi)")
        if sert_db.tgl_terbit and tgl_baru <= sert_db.tgl_terbit:
            raise HTTPException(status_code=400, detail={
                "status": "error", "error_code": "TANGGAL_PERPANJANGAN_TIDAK_VALID",
                "message": f"Tanggal terbit baru ({tgl_baru.isoformat()}) harus setelah tanggal terbit periode lama "
                           f"({sert_db.tgl_terbit.isoformat()}).",
                "mvc_trace": {"loop_back_view": "SertifikasiModalView"}})

        peg = sert_db.pegawai
        if old_pdf_bytes is not None:
            attach_pdf_to_sertifikasi(
                db,
                sert_db,
                old_pdf_bytes,
                build_download_filename(peg.nid if peg else "", peg.nama_lengkap if peg else "", sert_db.judul_sertifikasi),
                archived_by_user_id,
                pre_optimized=pre_old_pdf,
            )
            db.flush()

        # Validasi R-05 (Diskusi Ke-2 Mas Risanto [28:31-28:41]): Scan sertifikat sebelumnya wajib ada sebelum diperpanjang
        if require_old_pdf and not sert_db.id_dokumen:
            raise HTTPException(
                status_code=400,
                detail={
                    "status": "error",
                    "error_code": "SCAN_LAMA_WAJIB",
                    "message": (
                        "Perpanjangan tidak dapat diproses karena scan PDF sertifikat periode lama belum diunggah. "
                        "Silakan lampirkan scan sertifikat periode lama pada form perpanjangan atau unggah scan lama terlebih dahulu."
                    ),
                    "mvc_trace": {"loop_back_view": "SertifikasiModalView"},
                },
            )

        master = sert_db.master_jenis.to_dict() if sert_db.master_jenis else get_master_jenis_sertifikasi(sert_db.id_jenis_sertifikasi, db=db)
        calc_baru = calculate_expiry_and_status(tgl_baru.isoformat(), int(master["masa_berlaku_tahun"]))

        # Step A: Arsipkan periode lama (data & pointer PDF lama TETAP STAY)
        riwayat_db = RiwayatSertifikasi(
            id_sertifikasi_asal=sert_db.id_sertifikasi,
            id_pegawai=sert_db.id_pegawai,
            id_jenis_sertifikasi=sert_db.id_jenis_sertifikasi,
            nomor_sertifikat_lama=sert_db.nomor_sertifikat,
            judul_sertifikasi_lama=sert_db.judul_sertifikasi,
            tahun_sertifikasi_lama=sert_db.tahun_sertifikasi,
            tgl_terbit_lama=sert_db.tgl_terbit,
            tgl_expired_lama=sert_db.tgl_expired,
            file_pdf_lama_path=sert_db.file_pdf_path,
            id_dokumen=sert_db.id_dokumen,
            perpanjangan_ke=int(sert_db.perpanjangan_ke or 0),
            resource_code=sert_db.resource_code,
            level_skp=sert_db.level_skp,
            peran_skp=sert_db.peran_skp,
            institute_code=sert_db.institute_code,
            subfolder_ftp=sert_db.subfolder_ftp,
            archived_by_user=archived_by_user_id,
        )
        db.add(riwayat_db)
        db.flush()
        if riwayat_db.id_dokumen:
            riwayat_db.file_pdf_lama_path = f"/api/riwayat/{riwayat_db.id_riwayat}/download-pdf"

        # Step B: Perbarui sertifikasi ke periode baru (belum ada scan sampai PDF baru diunggah)
        sert_db.nomor_sertifikat = nomor
        sert_db.tahun_sertifikasi = int(tahun_sertifikasi_baru)
        sert_db.tgl_terbit = _parse_date(calc_baru["tgl_terbit"])
        sert_db.tgl_expired = _parse_date(calc_baru["tgl_expired_db"])
        sert_db.status_masa_berlaku = calc_baru["status_db"]
        sert_db.perpanjangan_ke = int(sert_db.perpanjangan_ke or 0) + 1
        sert_db.id_dokumen = None
        sert_db.file_pdf_path = None
        db.flush()

        doc_meta = None
        if pdf_bytes is not None:
            doc_meta = attach_pdf_to_sertifikasi(
                db, sert_db, pdf_bytes,
                build_download_filename(peg.nid if peg else "", peg.nama_lengkap if peg else "", sert_db.judul_sertifikasi),
                archived_by_user_id,
                pre_optimized=pre_new_pdf,
            )

        exp_label = calc_baru["tgl_expired"] or "Selamanya (Always Active)"
        record_audit("PERPANJANGAN", "Sertifikasi", sert_db.id_sertifikasi,
                     f"Perpanjangan ke-{sert_db.perpanjangan_ke}: {sert_db.judul_sertifikasi} "
                     f"({riwayat_db.nomor_sertifikat_lama} → {nomor}), berlaku s/d {exp_label}"
                     + (" + scan PDF baru" if doc_meta else ""), user, db=db)
        db.commit()

        archived_entry = riwayat_db.to_dict()
        archived_entry.update({
            "nid": peg.nid if peg else None,
            "nama_lengkap": peg.nama_lengkap if peg else None,
            "kode_sertifikasi": master["kode_sertifikasi"],
        })
        updated = _enrich(sert_db, today_wib())
        updated.update({
            "sisa_hari": calc_baru["sisa_hari"],
            "status_masa_berlaku": calc_baru["status_masa_berlaku"],
            "warna_indikator": calc_baru["warna_indikator"],
        })
        return {"updated_sertifikasi": updated, "archived_history": archived_entry,
                "pdf_tersimpan": doc_meta is not None, "dokumen": doc_meta}
    except HTTPException:
        db.rollback()
        raise
    except IntegrityError:
        db.rollback()
        raise _conflict("DUPLIKAT_SERTIFIKASI",
                        f"Pegawai ini sudah memiliki sertifikat dengan judul yang sama untuk tahun {tahun_sertifikasi_baru}.")
    except Exception as exc:
        db.rollback()
        raise _db_error(exc)
    finally:
        db.close()


# Mengambil daftar riwayat perpanjangan milik satu ID sertifikasi beserta relasi pegawai
def list_riwayat_by_sertifikasi(id_sertifikasi: int) -> List[Dict[str, Any]]:
    from models import RiwayatSertifikasi, Pegawai, MasterJenisSertifikasi
    try:
        db = _session()
        try:
            rows = (
                db.query(RiwayatSertifikasi, Pegawai, MasterJenisSertifikasi)
                .join(Pegawai, RiwayatSertifikasi.id_pegawai == Pegawai.id_pegawai)
                .outerjoin(MasterJenisSertifikasi, RiwayatSertifikasi.id_jenis_sertifikasi == MasterJenisSertifikasi.id_jenis_sertifikasi)
                .filter(
                    RiwayatSertifikasi.id_sertifikasi_asal == int(id_sertifikasi),
                    Pegawai.deleted_at.is_(None),
                )
                .order_by(RiwayatSertifikasi.tahun_sertifikasi_lama.desc(), RiwayatSertifikasi.id_riwayat.desc())
                .all()
            )
            result = []
            for r, p, m in rows:
                d = r.to_dict()
                d.update({"nid": p.nid, "nama_lengkap": p.nama_lengkap, "kode_sertifikasi": m.kode_sertifikasi if m else None})
                result.append(d)
            return result
        finally:
            db.close()
    except Exception as exc:
        raise _db_error(exc, "RiwayatModalView")


def query_riwayat(
    id_pegawai: Optional[int] = None,
    q: Optional[str] = None,
    page: int = 1,
    limit: int = 50,
    db: Optional[Any] = None,
) -> Dict[str, Any]:
    """Query riwayat sertifikasi dengan pagination server-side (`default=50, max=200`)."""
    from sqlalchemy import or_
    from models import RiwayatSertifikasi, Pegawai, MasterJenisSertifikasi
    own_db = db is None
    page = max(1, int(page or 1))
    eff_limit = min(200, max(1, int(limit or 50)))
    try:
        db = db if db is not None else _session()
        try:
            q_stmt = (
                db.query(RiwayatSertifikasi, Pegawai, MasterJenisSertifikasi)
                .join(Pegawai, RiwayatSertifikasi.id_pegawai == Pegawai.id_pegawai)
                .outerjoin(MasterJenisSertifikasi, RiwayatSertifikasi.id_jenis_sertifikasi == MasterJenisSertifikasi.id_jenis_sertifikasi)
                .filter(Pegawai.deleted_at.is_(None))
            )
            if id_pegawai is not None:
                q_stmt = q_stmt.filter(RiwayatSertifikasi.id_pegawai == int(id_pegawai))
            if q and q.strip():
                like = f"%{escape_like(q.strip())}%"
                q_stmt = q_stmt.filter(
                    or_(
                        Pegawai.nama_lengkap.ilike(like, escape="\\"),
                        Pegawai.nid.ilike(like, escape="\\"),
                        RiwayatSertifikasi.judul_sertifikasi_lama.ilike(like, escape="\\"),
                        RiwayatSertifikasi.nomor_sertifikat_lama.ilike(like, escape="\\"),
                    )
                )
            total = q_stmt.count()
            rows = (
                q_stmt.order_by(RiwayatSertifikasi.id_riwayat.desc())
                .offset((page - 1) * eff_limit)
                .limit(eff_limit)
                .all()
            )
            out = []
            for r, p, m in rows:
                d = r.to_dict()
                d.update({
                    "nid": p.nid,
                    "nama_lengkap": p.nama_lengkap,
                    "unit_kerja": p.unit_kerja,
                    "kode_sertifikasi": m.kode_sertifikasi if m else None,
                    "lembaga_penerbit": m.lembaga_penerbit if m else None,
                })
                out.append(d)
        finally:
            if own_db:
                db.close()
    except Exception as exc:
        raise _db_error(exc, "RiwayatModalView")
    pages = (total + eff_limit - 1) // eff_limit if total else 1
    return {
        "total": total,
        "page": page,
        "limit": eff_limit,
        "page_size": eff_limit,
        "pages": pages,
        "has_more": (page * eff_limit) < total,
        "data": out,
    }


# Mengambil daftar riwayat perpanjangan sertifikasi (mendukung filter per pegawai dan limit)
def list_all_riwayat(id_pegawai: Optional[int] = None, db: Optional[Any] = None, limit: Optional[int] = None) -> List[Dict[str, Any]]:
    from models import RiwayatSertifikasi, Pegawai, MasterJenisSertifikasi
    own_db = db is None
    try:
        db = db if db is not None else _session()
        try:
            q = (db.query(RiwayatSertifikasi, Pegawai, MasterJenisSertifikasi)
                 .join(Pegawai, RiwayatSertifikasi.id_pegawai == Pegawai.id_pegawai)
                 .outerjoin(MasterJenisSertifikasi, RiwayatSertifikasi.id_jenis_sertifikasi == MasterJenisSertifikasi.id_jenis_sertifikasi)
                 .filter(Pegawai.deleted_at.is_(None)))
            if id_pegawai is not None:
                q = q.filter(RiwayatSertifikasi.id_pegawai == int(id_pegawai))
            q = q.order_by(RiwayatSertifikasi.id_riwayat.desc())
            if limit is not None:
                q = q.limit(min(200, max(1, int(limit))))
            out = []
            for r, p, m in q.all():
                d = r.to_dict()
                d.update({"nid": p.nid, "nama_lengkap": p.nama_lengkap, "unit_kerja": p.unit_kerja,
                          "kode_sertifikasi": m.kode_sertifikasi if m else None,
                          "lembaga_penerbit": m.lembaga_penerbit if m else None})
                out.append(d)
            return out
        finally:
            if own_db:
                db.close()
    except Exception as exc:
        raise _db_error(exc, "RiwayatModalView")


# ==============================================================================
# PELATIHAN (NON-EXPIRED)
# ==============================================================================
def create_new_pelatihan(
    id_pegawai: int,
    judul_pelatihan: str,
    penyelenggara: str,
    tahun_pelaksanaan: int,
    tgl_mulai: Optional[str] = None,
    tgl_selesai: Optional[str] = None,
    user: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Pelatihan biasa TIDAK memiliki masa kadaluarsa (is_non_expired = 1)."""
    from models import Pelatihan
    from services.audit_service import record_audit
    pegawai = get_pegawai_by_id(id_pegawai)
    judul_clean = (judul_pelatihan or "").strip()
    if not judul_clean:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail={
            "status": "error", "message": "Judul pelatihan wajib diisi!", "mvc_trace": {"loop_back_view": "PelatihanModalView"}})
    tgl_m = _parse_date(tgl_mulai, "PelatihanModalView") if tgl_mulai else None
    tgl_s = _parse_date(tgl_selesai, "PelatihanModalView") if tgl_selesai else None
    if tgl_m and tgl_s and tgl_s < tgl_m:
        raise HTTPException(status_code=400, detail={"status": "error", "error_code": "TANGGAL_TIDAK_VALID",
                                                     "message": "Tanggal selesai tidak boleh sebelum tanggal mulai.",
                                                     "mvc_trace": {"loop_back_view": "PelatihanModalView"}})
    try:
        db = _session()
        try:
            pel_db = Pelatihan(id_pegawai=int(id_pegawai), judul_pelatihan=judul_clean, penyelenggara=penyelenggara,
                               tahun_pelaksanaan=int(tahun_pelaksanaan), tgl_mulai=tgl_m, tgl_selesai=tgl_s, is_non_expired=1)
            db.add(pel_db)
            db.flush()
            record_audit("TAMBAH_PELATIHAN", "Pelatihan", pel_db.id_pelatihan,
                         f"{judul_clean} ({tahun_pelaksanaan}) untuk {pegawai['nama_lengkap']} ({pegawai['nid']})", user, db=db)
            db.commit()
            new_id = pel_db.id_pelatihan
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()
    except Exception as exc:
        from sqlalchemy.exc import IntegrityError
        if isinstance(exc, IntegrityError):
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail={
                "status": "error", "error_code": "DUPLICATE_PELATIHAN",
                "message": f"Pelatihan '{judul_clean}' tahun {tahun_pelaksanaan} untuk pegawai ini sudah tercatat.",
                "mvc_trace": {"loop_back_view": "PelatihanModalView"}})
        if isinstance(exc, HTTPException):
            raise
        raise _db_error(exc, "PelatihanModalView")

    return {
        "id_pelatihan": new_id, "id_pegawai": int(id_pegawai), "nid": pegawai["nid"],
        "nama_lengkap": pegawai["nama_lengkap"], "judul_pelatihan": judul_clean, "penyelenggara": penyelenggara,
        "tahun_pelaksanaan": int(tahun_pelaksanaan), "tgl_mulai": tgl_mulai, "tgl_selesai": tgl_selesai,
        "is_non_expired": 1, "masa_berlaku_label": "NON-EXPIRED (Pelatihan Tanpa Masa Kadaluarsa)",
    }


# Mengambil daftar pelatihan non-expired terpaginasi dengan filter pegawai, tahun, unit, dan kata kunci
def list_pelatihan(
    id_pegawai: Optional[int] = None,
    q: Optional[str] = None,
    tahun: Optional[int] = None,
    unit_kerja: Optional[str] = None,
    page: Optional[int] = 1,
    page_size: int = 50,
    limit: Optional[int] = None,
    db: Optional[Any] = None,
) -> Dict[str, Any]:
    from sqlalchemy import or_
    from sqlalchemy.orm import contains_eager
    from models import Pelatihan, Pegawai, KodeJabatan
    own_db = db is None
    eff_limit = min(200, max(1, int(limit if limit is not None else (page_size or 50))))
    try:
        db = db if db is not None else _session()
        try:
            base_q = (
                db.query(Pelatihan)
                .join(Pegawai, Pelatihan.id_pegawai == Pegawai.id_pegawai)
                .outerjoin(KodeJabatan, Pegawai.id_jabatan == KodeJabatan.id_jabatan)
                .filter(Pegawai.deleted_at.is_(None), Pelatihan.deleted_at.is_(None))
            )
            if id_pegawai is not None:
                base_q = base_q.filter(Pelatihan.id_pegawai == int(id_pegawai))
            if tahun:
                base_q = base_q.filter(Pelatihan.tahun_pelaksanaan == int(tahun))
            if unit_kerja:
                base_q = base_q.filter(Pegawai.unit_kerja == unit_kerja)
            if q and q.strip():
                like = f"%{escape_like(q.strip())}%"
                base_q = base_q.filter(or_(Pegawai.nama_lengkap.ilike(like, escape="\\"), Pegawai.nid.ilike(like, escape="\\"),
                                           Pelatihan.judul_pelatihan.ilike(like, escape="\\")))
            eager_q = base_q.options(
                contains_eager(Pelatihan.pegawai).contains_eager(Pegawai.jabatan)
            ).order_by(Pelatihan.id_pelatihan.desc())

            if page is not None:
                page = max(1, int(page))
                total = base_q.count()
                items = eager_q.offset((page - 1) * eff_limit).limit(eff_limit).all()
            else:
                items = eager_q.all()
                total = len(items)
            data = [i.to_dict() for i in items]
        finally:
            if own_db:
                db.close()
    except Exception as exc:
        raise _db_error(exc, "PelatihanTableView")
    out: Dict[str, Any] = {"total": total, "data": data}
    if page is not None:
        pages = (total + eff_limit - 1) // eff_limit if total else 1
        out.update({
            "page": page,
            "limit": eff_limit,
            "page_size": eff_limit,
            "pages": pages,
            "has_more": (page * eff_limit) < total,
        })
    return out


# ==============================================================================
# DASHBOARD EKSEKUTIF (AGREGASI DI DATABASE)
# ==============================================================================
def _status_case(Sertifikasi, today: date):
    from sqlalchemy import case
    return case(
        (Sertifikasi.tgl_expired < today, "EXPIRED"),
        (Sertifikasi.tgl_expired <= today + timedelta(days=STATUS_WARNING_DAYS), "WARNING"),
        else_="AKTIF",
    )


def _tahun_terbit_atau_expired_filter(Sertifikasi, tahun: int):
    """Filter tahun sargable (memakai rentang tanggal pada `tgl_expired` alih-alih `EXTRACT(YEAR)`)."""
    from sqlalchemy import and_, or_
    yr = int(tahun)
    yr_start = date(yr, 1, 1)
    yr_end = date(yr + 1, 1, 1)
    return or_(
        Sertifikasi.tahun_sertifikasi == yr,
        and_(Sertifikasi.tgl_expired >= yr_start, Sertifikasi.tgl_expired < yr_end),
    )


def _tahun_range_filter(Sertifikasi, tahun_mulai: int, tahun_selesai: int):
    """Filter rentang tahun sargable (inklusif) untuk tahun terbit atau jatuh tempo."""
    from sqlalchemy import and_, or_
    y1, y2 = min(int(tahun_mulai), int(tahun_selesai)), max(int(tahun_mulai), int(tahun_selesai))
    start_dt = date(y1, 1, 1)
    end_dt = date(y2 + 1, 1, 1)
    return or_(
        and_(Sertifikasi.tahun_sertifikasi >= y1, Sertifikasi.tahun_sertifikasi <= y2),
        and_(Sertifikasi.tgl_expired >= start_dt, Sertifikasi.tgl_expired < end_dt),
    )


def _normalize_unit_filter_values(unit_kerja: Optional[Union[str, Sequence[str]]]) -> List[str]:
    if unit_kerja is None:
        return []
    raw_items = [unit_kerja] if isinstance(unit_kerja, str) else list(unit_kerja)
    out: List[str] = []
    seen = set()
    for item in raw_items:
        val = (item or "").strip()
        if not val or val in seen:
            continue
        seen.add(val)
        out.append(val)
    return out


def _unit_kerja_filter(Pegawai, unit_kerja: Optional[Union[str, Sequence[str]]]):
    """Filter unit kerja pegawai (single/multi) termasuk sentinel `Tanpa Unit` untuk NULL/kosong."""
    from sqlalchemy import or_
    units = _normalize_unit_filter_values(unit_kerja)
    if not units:
        return None
    has_tanpa_unit = "Tanpa Unit" in units
    normal_units = [u for u in units if u != "Tanpa Unit"]
    clauses = []
    if normal_units:
        clauses.append(Pegawai.unit_kerja.in_(normal_units))
    if has_tanpa_unit:
        clauses.append(or_(Pegawai.unit_kerja.is_(None), Pegawai.unit_kerja == ""))
    return clauses[0] if len(clauses) == 1 else or_(*clauses)


# Menghitung agregasi jumlah sertifikasi per status (AKTIF, WARNING, EXPIRED) di database
def compute_status_counts(
    db,
    tahun: Optional[int] = None,
    tahun_mulai: Optional[int] = None,
    tahun_selesai: Optional[int] = None,
    unit_kerja: Optional[Union[str, Sequence[str]]] = None,
    include_archived: bool = False,
) -> Dict[str, Any]:
    from sqlalchemy import func
    from models import Sertifikasi, Pegawai
    today = today_wib()
    st = _status_case(Sertifikasi, today).label("st")
    q = (db.query(st, func.count(Sertifikasi.id_sertifikasi))
         .join(Pegawai, Sertifikasi.id_pegawai == Pegawai.id_pegawai)
         .filter(Pegawai.deleted_at.is_(None), Sertifikasi.deleted_at.is_(None)))
    if not include_archived:
        q = q.filter(_non_archived_filter(Sertifikasi, today))
    unit_clause = _unit_kerja_filter(Pegawai, unit_kerja)
    if unit_clause is not None:
        q = q.filter(unit_clause)
    if tahun:
        q = q.filter(_tahun_terbit_atau_expired_filter(Sertifikasi, tahun))
    elif tahun_mulai is not None and tahun_selesai is not None:
        q = q.filter(_tahun_range_filter(Sertifikasi, tahun_mulai, tahun_selesai))
    counts = {"AKTIF": 0, "WARNING": 0, "EXPIRED": 0}
    for label, n in q.group_by(st).all():
        counts[str(label)] = int(n)
    return counts


def get_executive_dashboard_summary(
    tahun: Optional[int] = None,
    include_detail: bool = True,
    db: Optional[Any] = None,
    tahun_mulai: Optional[int] = None,
    tahun_selesai: Optional[int] = None,
    unit_kerja: Optional[Union[str, Sequence[str]]] = None,
    include_archived: bool = False,
) -> Dict[str, Any]:
    """
    Jumlah & persentase sertifikat per status (Hijau/Kuning/Merah), per unit kerja,
    antrian tindakan (1 query CASE WHEN), statistik pelatihan global, daftar filter,
    dan tren bulanan dari kpi_snapshot.
    """
    from sqlalchemy import and_, case, func
    from models import Sertifikasi, Pegawai, Pelatihan, KpiSnapshot
    today = today_wib()
    own_db = db is None
    unit_clause = _unit_kerja_filter(Pegawai, unit_kerja)
    try:
        db = db if db is not None else _session()
        try:
            counts = compute_status_counts(
                db,
                tahun=tahun,
                tahun_mulai=tahun_mulai,
                tahun_selesai=tahun_selesai,
                unit_kerja=unit_kerja,
                include_archived=include_archived,
            )
            total = sum(counts.values())

            peg_unit_q = db.query(Pegawai.unit_kerja, func.count(Pegawai.id_pegawai)).filter(Pegawai.deleted_at.is_(None))
            if unit_clause is not None:
                peg_unit_q = peg_unit_q.filter(unit_clause)
            peg_counts: Dict[str, int] = {}
            for u_name, p_cnt in peg_unit_q.group_by(Pegawai.unit_kerja).all():
                u_key = (u_name or "").strip() or "Tanpa Unit"
                peg_counts[u_key] = peg_counts.get(u_key, 0) + int(p_cnt or 0)

            st = _status_case(Sertifikasi, today).label("st")
            unit_q = (db.query(Pegawai.unit_kerja, st, func.count(Sertifikasi.id_sertifikasi))
                      .join(Pegawai, Sertifikasi.id_pegawai == Pegawai.id_pegawai)
                      .filter(Pegawai.deleted_at.is_(None), Sertifikasi.deleted_at.is_(None)))
            if not include_archived:
                unit_q = unit_q.filter(_non_archived_filter(Sertifikasi, today))
            if unit_clause is not None:
                unit_q = unit_q.filter(unit_clause)
            if tahun:
                unit_q = unit_q.filter(_tahun_terbit_atau_expired_filter(Sertifikasi, tahun))
            elif tahun_mulai is not None and tahun_selesai is not None:
                unit_q = unit_q.filter(_tahun_range_filter(Sertifikasi, tahun_mulai, tahun_selesai))
            per_unit: Dict[str, Dict[str, Any]] = {}
            for unit, label, n in unit_q.group_by(Pegawai.unit_kerja, st).all():
                u_key = (unit or "").strip() or "Tanpa Unit"
                u = per_unit.setdefault(
                    u_key,
                    {"unit_kerja": u_key, "pegawai_count": peg_counts.get(u_key, 0), "AKTIF": 0, "WARNING": 0, "EXPIRED": 0},
                )
                u[str(label)] = u.get(str(label), 0) + int(n)
            unit_rows = []
            for u in per_unit.values():
                t = u["AKTIF"] + u["WARNING"] + u["EXPIRED"]
                berlaku = u["AKTIF"] + u["WARNING"]
                u["total"] = t
                u["BERLAKU"] = berlaku
                u["kepatuhan_pct"] = round(u["AKTIF"] / t * 100, 1) if t else None
                u["berlaku_pct"] = round(berlaku / t * 100, 1) if t else 0.0
                unit_rows.append(u)
            unit_rows.sort(key=lambda r: (-r["BERLAKU"], -r["AKTIF"], r["EXPIRED"], r["unit_kerja"]))

            antrian_q = (
                db.query(
                    func.coalesce(func.sum(case((Sertifikasi.tgl_expired < today, 1), else_=0)), 0),
                    func.coalesce(func.sum(case((and_(Sertifikasi.tgl_expired >= today, Sertifikasi.tgl_expired <= today + timedelta(days=30)), 1), else_=0)), 0),
                    func.coalesce(func.sum(case((and_(Sertifikasi.tgl_expired > today + timedelta(days=30), Sertifikasi.tgl_expired <= today + timedelta(days=60)), 1), else_=0)), 0),
                    func.coalesce(func.sum(case((and_(Sertifikasi.tgl_expired >= today, Sertifikasi.tgl_expired <= today + timedelta(days=90)), 1), else_=0)), 0),
                )
                .join(Pegawai, Sertifikasi.id_pegawai == Pegawai.id_pegawai)
                .filter(Pegawai.deleted_at.is_(None), Sertifikasi.deleted_at.is_(None))
            )
            if not include_archived:
                antrian_q = antrian_q.filter(_non_archived_filter(Sertifikasi, today))
            if unit_clause is not None:
                antrian_q = antrian_q.filter(unit_clause)
            antrian_row = antrian_q.one()
            antrian = {
                "aktif": int(counts.get("AKTIF", 0)),
                "warning": int(counts.get("WARNING", 0)),
                "berlaku": int(counts.get("AKTIF", 0) + counts.get("WARNING", 0)),
                "expired": int(antrian_row[0] or 0),
                "d30": int(antrian_row[1] or 0),
                "d60": int(antrian_row[2] or 0),
                "d90": int(antrian_row[3] or 0),
            }

            archived_q = (
                db.query(func.count(Sertifikasi.id_sertifikasi))
                .join(Pegawai, Sertifikasi.id_pegawai == Pegawai.id_pegawai)
                .filter(
                    Pegawai.deleted_at.is_(None),
                    Sertifikasi.deleted_at.is_(None),
                    _archived_expired_filter(Sertifikasi, today),
                )
            )
            if unit_clause is not None:
                archived_q = archived_q.filter(unit_clause)
            if tahun:
                archived_q = archived_q.filter(_tahun_terbit_atau_expired_filter(Sertifikasi, tahun))
            elif tahun_mulai is not None and tahun_selesai is not None:
                archived_q = archived_q.filter(_tahun_range_filter(Sertifikasi, tahun_mulai, tahun_selesai))
            archived_expired_count = int(archived_q.scalar() or 0)

            pel_base = (
                db.query(
                    func.count(Pelatihan.id_pelatihan),
                    func.count(func.distinct(Pelatihan.judul_pelatihan)),
                    func.count(func.distinct(Pelatihan.id_pegawai)),
                )
                .join(Pegawai, Pelatihan.id_pegawai == Pegawai.id_pegawai)
                .filter(Pegawai.deleted_at.is_(None), Pelatihan.deleted_at.is_(None))
            )
            if unit_clause is not None:
                pel_base = pel_base.filter(unit_clause)
            pel_total, pel_programs, pel_persons = pel_base.one()
            pel_years_q = (
                db.query(Pelatihan.tahun_pelaksanaan)
                .join(Pegawai, Pelatihan.id_pegawai == Pegawai.id_pegawai)
                .filter(Pegawai.deleted_at.is_(None), Pelatihan.deleted_at.is_(None), Pelatihan.tahun_pelaksanaan.isnot(None))
            )
            if unit_clause is not None:
                pel_years_q = pel_years_q.filter(unit_clause)
            pel_years = sorted({int(y[0]) for y in pel_years_q.distinct().all() if y[0]}, reverse=True)
            pel_tahun_q = (
                db.query(func.count(Pelatihan.id_pelatihan))
                .join(Pegawai, Pelatihan.id_pegawai == Pegawai.id_pegawai)
                .filter(Pegawai.deleted_at.is_(None), Pelatihan.deleted_at.is_(None), Pelatihan.tahun_pelaksanaan == (tahun or today.year))
            )
            if unit_clause is not None:
                pel_tahun_q = pel_tahun_q.filter(unit_clause)
            pelatihan_tahun_ini = int(pel_tahun_q.scalar() or 0)
            pelatihan_stats = {
                "total": int(pel_total or 0),
                "program_berbeda": int(pel_programs or 0),
                "tahun_ini": pelatihan_tahun_ini,
                "personil_terlatih": int(pel_persons or 0),
                "daftar_tahun": pel_years,
            }

            sert_years = {
                int(y[0])
                for y in (
                    db.query(Sertifikasi.tahun_sertifikasi)
                    .join(Pegawai, Sertifikasi.id_pegawai == Pegawai.id_pegawai)
                    .filter(Pegawai.deleted_at.is_(None), Sertifikasi.deleted_at.is_(None), Sertifikasi.tahun_sertifikasi.isnot(None))
                    .distinct()
                    .all()
                )
                if y[0]
            }
            exp_bounds = (
                db.query(func.min(Sertifikasi.tgl_expired), func.max(Sertifikasi.tgl_expired))
                .join(Pegawai, Sertifikasi.id_pegawai == Pegawai.id_pegawai)
                .filter(
                    Pegawai.deleted_at.is_(None),
                    Sertifikasi.deleted_at.is_(None),
                    Sertifikasi.tgl_expired.isnot(None),
                    Sertifikasi.tgl_expired < date(9999, 1, 1),
                )
                .one()
            )
            for dt_val in exp_bounds:
                if dt_val is not None:
                    sert_years.add(dt_val.year if hasattr(dt_val, "year") else int(str(dt_val)[:4]))
            available_years = sorted(sert_years, reverse=True)

            raw_peg_units = db.query(Pegawai.unit_kerja).filter(Pegawai.deleted_at.is_(None)).distinct().all()
            unit_set = set()
            has_tanpa_unit = False
            for (u_val,) in raw_peg_units:
                clean_u = (u_val or "").strip()
                if clean_u:
                    unit_set.add(clean_u)
                else:
                    has_tanpa_unit = True
            available_units = sorted(unit_set)
            if has_tanpa_unit:
                available_units.append("Tanpa Unit")

            recent_q = (
                db.query(
                    Sertifikasi.id_sertifikasi,
                    Pegawai.nid,
                    Pegawai.nama_lengkap,
                    Pegawai.unit_kerja,
                    Sertifikasi.judul_sertifikasi,
                    Sertifikasi.created_at,
                )
                .join(Pegawai, Sertifikasi.id_pegawai == Pegawai.id_pegawai)
                .filter(Pegawai.deleted_at.is_(None), Sertifikasi.deleted_at.is_(None))
            )
            if not include_archived:
                recent_q = recent_q.filter(_non_archived_filter(Sertifikasi, today))
            if unit_clause is not None:
                recent_q = recent_q.filter(unit_clause)
            recent_rows = recent_q.order_by(Sertifikasi.created_at.desc(), Sertifikasi.id_sertifikasi.desc()).limit(8).all()
            recent_sertifikasi = [
                {
                    "id_sertifikasi": int(r[0]),
                    "nid": r[1],
                    "nama_lengkap": r[2],
                    "unit_kerja": (r[3] or "").strip() or "Tanpa Unit",
                    "judul_sertifikasi": r[4],
                    "created_at": r[5].isoformat() if r[5] else None,
                }
                for r in recent_rows
            ]

            rc_q = (db.query(Sertifikasi.resource_code, func.count(Sertifikasi.id_sertifikasi))
                    .join(Pegawai, Sertifikasi.id_pegawai == Pegawai.id_pegawai)
                    .filter(Pegawai.deleted_at.is_(None), Sertifikasi.deleted_at.is_(None), Sertifikasi.resource_code.isnot(None)))
            if not include_archived:
                rc_q = rc_q.filter(_non_archived_filter(Sertifikasi, today))
            if unit_clause is not None:
                rc_q = rc_q.filter(unit_clause)
            if tahun:
                rc_q = rc_q.filter(_tahun_terbit_atau_expired_filter(Sertifikasi, tahun))
            elif tahun_mulai is not None and tahun_selesai is not None:
                rc_q = rc_q.filter(_tahun_range_filter(Sertifikasi, tahun_mulai, tahun_selesai))
            per_rc = [{"resource_code": rc, "total": int(cnt)} for rc, cnt in rc_q.group_by(Sertifikasi.resource_code).all() if rc]
            per_rc.sort(key=lambda x: -x["total"])
            trend = [s.to_dict() for s in db.query(KpiSnapshot).order_by(KpiSnapshot.bulan.desc()).limit(12).all()][::-1]
        finally:
            if own_db:
                db.close()
    except HTTPException:
        raise
    except Exception as exc:
        raise _db_error(exc, "ManajemenDashboardView")

    percentages = ({k: round(v / total * 100, 1) for k, v in counts.items()} if total else {"AKTIF": 0.0, "WARNING": 0.0, "EXPIRED": 0.0})
    result = {
        "tahun": tahun or today.year,
        "tanggal_acuan": today.isoformat(),
        "total_sertifikasi": total,
        "archived_expired_count": archived_expired_count,
        "archive_cutoff_date": _archive_cutoff(today).isoformat(),
        "chart_types_recommended": ["BAR_CHART", "OVAL_DONUT_CHART"],
        "status_counts": counts,
        "status_percentages": percentages,
        "kepatuhan_pct": percentages.get("AKTIF", 0.0),
        "antrian_tindakan": antrian,
        "pelatihan_tahun_ini": pelatihan_tahun_ini,
        "pelatihan_stats": pelatihan_stats,
        "available_years": available_years,
        "available_units": available_units,
        "recent_sertifikasi": recent_sertifikasi,
        "per_unit": unit_rows,
        "per_resource_code": per_rc,
        "tren_bulanan": trend,
        "warna_standar": dict(WARNA),
        "manajemen_ui_config": {"hide_detail_table_by_default": True, "toggle_button_label": "Lihat Detail"},
    }
    if include_detail:
        rows = query_sertifikasi(
            unit_kerja=unit_kerja,
            include_archived=include_archived,
            sort="aktif_dulu",
            page=None,
        )["data"]
        if tahun:
            rows = [r for r in rows if int(r["tahun_sertifikasi"]) == int(tahun) or str(r["tgl_expired"])[:4] == str(tahun)]
        elif tahun_mulai is not None and tahun_selesai is not None:
            y1, y2 = min(int(tahun_mulai), int(tahun_selesai)), max(int(tahun_mulai), int(tahun_selesai))
            rows = [
                r for r in rows
                if (y1 <= int(r["tahun_sertifikasi"]) <= y2)
                or (r.get("tgl_expired") and y1 <= int(str(r["tgl_expired"])[:4]) <= y2)
            ]
        result["detail_rows"] = rows
    return result


def update_kpi_snapshot() -> Dict[str, Any]:
    """Upsert baris KPI bulan berjalan (dipanggil cron harian) — sumber data sparkline/tren 12 bulan."""
    from sqlalchemy import func
    from models import KpiSnapshot, Pegawai, Pelatihan
    today = today_wib()
    bulan = today.strftime("%Y-%m")
    db = _session()
    try:
        counts = compute_status_counts(db)
        n_peg = db.query(func.count(Pegawai.id_pegawai)).filter(Pegawai.deleted_at.is_(None)).scalar() or 0
        n_pel = (db.query(func.count(Pelatihan.id_pelatihan)).join(Pegawai, Pelatihan.id_pegawai == Pegawai.id_pegawai)
                 .filter(Pegawai.deleted_at.is_(None), Pelatihan.deleted_at.is_(None), Pelatihan.tahun_pelaksanaan == today.year).scalar() or 0)
        snap = db.query(KpiSnapshot).filter(KpiSnapshot.bulan == bulan).first()
        if not snap:
            snap = KpiSnapshot(bulan=bulan)
            db.add(snap)
        snap.total_sertifikasi = sum(counts.values())
        snap.aktif, snap.warning, snap.expired = counts["AKTIF"], counts["WARNING"], counts["EXPIRED"]
        snap.pelatihan_tahun_ini = n_pel
        snap.total_pegawai = n_peg
        db.commit()
        return snap.to_dict()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


# ==============================================================================
# HAPUS DATA (ADMIN TDC)
# ==============================================================================
def _delete_docs(db, kategori: str, ref_id: int) -> None:
    from models import Dokumen
    from services.dokumen_service import delete_dokumen
    doc_ids = [
        row[0]
        for row in db.query(Dokumen.id_dokumen).filter(
            Dokumen.kategori == kategori, Dokumen.ref_id == int(ref_id)
        ).all()
    ]
    for doc_id in doc_ids:
        delete_dokumen(db, doc_id)


def delete_sertifikasi(id_sertifikasi: int, user: Optional[Dict[str, Any]] = None) -> bool:
    """
    Soft-delete kepatuhan (ENT-11): menandai `deleted_at = now_utc_naive()` tanpa menghapus
    `RiwayatSertifikasi`, `LogNotifikasiEmail`, maupun `Dokumen` agar jejak audit tetap utuh.
    """
    from config.timeutil import now_utc_naive
    from models import Sertifikasi
    from services.audit_service import record_audit
    try:
        db = _session()
        try:
            item = db.query(Sertifikasi).filter(
                Sertifikasi.id_sertifikasi == int(id_sertifikasi),
                Sertifikasi.deleted_at.is_(None),
            ).first()
            if not item:
                return False
            desc = f"{item.judul_sertifikasi} ({item.nomor_sertifikat}) milik {item.pegawai.nama_lengkap if item.pegawai else item.id_pegawai} (soft delete)"
            item.deleted_at = now_utc_naive()
            record_audit("HAPUS_SERTIFIKASI", "Sertifikasi", id_sertifikasi, desc, user, db=db)
            db.commit()
            return True
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()
    except Exception as exc:
        raise _db_error(exc, "SertifikasiTableView")


# Melakukan soft-delete massal pada daftar ID sertifikasi beserta pencatatan log audit
def delete_sertifikasi_bulk(ids: List[int], user: Optional[Dict[str, Any]] = None) -> int:
    from config.timeutil import now_utc_naive
    from sqlalchemy.orm import joinedload
    from models import Sertifikasi
    from services.audit_service import record_audit

    clean_ids = sorted({int(x) for x in (ids or []) if str(x).isdigit() or isinstance(x, int)})
    if not clean_ids:
        return 0
    try:
        db = _session()
        try:
            items = (
                db.query(Sertifikasi)
                .options(joinedload(Sertifikasi.pegawai))
                .filter(Sertifikasi.id_sertifikasi.in_(clean_ids), Sertifikasi.deleted_at.is_(None))
                .all()
            )
            if not items:
                return 0
            ts = now_utc_naive()
            for item in items:
                item.deleted_at = ts
                desc = (
                    f"{item.judul_sertifikasi} ({item.nomor_sertifikat}) milik "
                    f"{item.pegawai.nama_lengkap if item.pegawai else item.id_pegawai} (soft delete bulk)"
                )
                record_audit("HAPUS_SERTIFIKASI", "Sertifikasi", item.id_sertifikasi, desc, user, db=db)
            db.commit()
            return len(items)
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()
    except Exception as exc:
        raise _db_error(exc, "SertifikasiTableView")


def delete_pelatihan(id_pelatihan: int, user: Optional[Dict[str, Any]] = None) -> bool:
    """
    Soft-delete kepatuhan (ENT-11): menandai `deleted_at = now_utc_naive()` tanpa menghapus `Dokumen`
    agar jejak bukti sertifikat pelatihan tetap terjaga untuk audit.
    """
    from config.timeutil import now_utc_naive
    from models import Pelatihan
    from services.audit_service import record_audit
    try:
        db = _session()
        try:
            item = db.query(Pelatihan).filter(
                Pelatihan.id_pelatihan == int(id_pelatihan),
                Pelatihan.deleted_at.is_(None),
            ).first()
            if not item:
                return False
            desc = f"{item.judul_pelatihan} ({item.tahun_pelaksanaan}) milik {item.pegawai.nama_lengkap if item.pegawai else item.id_pegawai} (soft delete)"
            item.deleted_at = now_utc_naive()
            record_audit("HAPUS_PELATIHAN", "Pelatihan", id_pelatihan, desc, user, db=db)
            db.commit()
            return True
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()
    except Exception as exc:
        raise _db_error(exc, "PelatihanTableView")


# Melakukan soft-delete massal pada daftar ID pelatihan beserta pencatatan log audit
def delete_pelatihan_bulk(ids: List[int], user: Optional[Dict[str, Any]] = None) -> int:
    from config.timeutil import now_utc_naive
    from sqlalchemy.orm import joinedload
    from models import Pelatihan
    from services.audit_service import record_audit

    clean_ids = sorted({int(x) for x in (ids or []) if str(x).isdigit() or isinstance(x, int)})
    if not clean_ids:
        return 0
    try:
        db = _session()
        try:
            items = (
                db.query(Pelatihan)
                .options(joinedload(Pelatihan.pegawai))
                .filter(Pelatihan.id_pelatihan.in_(clean_ids), Pelatihan.deleted_at.is_(None))
                .all()
            )
            if not items:
                return 0
            ts = now_utc_naive()
            for item in items:
                item.deleted_at = ts
                desc = (
                    f"{item.judul_pelatihan} ({item.tahun_pelaksanaan}) milik "
                    f"{item.pegawai.nama_lengkap if item.pegawai else item.id_pegawai} (soft delete bulk)"
                )
                record_audit("HAPUS_PELATIHAN", "Pelatihan", item.id_pelatihan, desc, user, db=db)
            db.commit()
            return len(items)
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()
    except Exception as exc:
        raise _db_error(exc, "PelatihanTableView")


# Memperbarui metadata sertifikasi, menghitung ulang tanggal kedaluwarsa, dan mencatat audit
def update_existing_sertifikasi(
    id_sertifikasi: int,
    id_pegawai: Optional[int] = None,
    id_jenis_sertifikasi: Optional[int] = None,
    nomor_sertifikat: Optional[str] = None,
    judul_sertifikasi: Optional[str] = None,
    tahun_sertifikasi: Optional[int] = None,
    tgl_terbit: Optional[str] = None,
    resource_code: Optional[str] = None,
    level_skp: Optional[str] = None,
    peran_skp: Optional[str] = None,
    institute_code: Optional[str] = None,
    subfolder_ftp: Optional[str] = None,
    masa_berlaku_override: Optional[int] = None,
    user: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    from sqlalchemy.orm import joinedload
    from models import Sertifikasi, Pegawai
    from services.audit_service import record_audit
    from services.import_service import normalize_level_skp, resolve_resource_and_institute

    try:
        db = _session()
        try:
            item = (
                db.query(Sertifikasi)
                .options(
                    joinedload(Sertifikasi.pegawai).joinedload(Pegawai.jabatan),
                    joinedload(Sertifikasi.master_jenis),
                )
                .filter(Sertifikasi.id_sertifikasi == int(id_sertifikasi), Sertifikasi.deleted_at.is_(None))
                .first()
            )
            if not item:
                raise _not_found("SERTIFIKASI_NOT_FOUND", f"Sertifikasi ID {id_sertifikasi} tidak ditemukan.", "SertifikasiModel")
            if id_pegawai is not None:
                item.id_pegawai = int(id_pegawai)
            if id_jenis_sertifikasi is not None:
                item.id_jenis_sertifikasi = int(id_jenis_sertifikasi)
            if nomor_sertifikat is not None and nomor_sertifikat.strip():
                item.nomor_sertifikat = nomor_sertifikat.strip()
            if judul_sertifikasi is not None and judul_sertifikasi.strip():
                item.judul_sertifikasi = judul_sertifikasi.strip()
            if tahun_sertifikasi is not None:
                item.tahun_sertifikasi = int(tahun_sertifikasi)
            if tgl_terbit is not None and tgl_terbit.strip():
                item.tgl_terbit = _parse_date(tgl_terbit)

            master = get_master_jenis_sertifikasi(item.id_jenis_sertifikasi, db=db)
            if masa_berlaku_override is not None:
                effective_masa = int(masa_berlaku_override)
            elif item.tgl_expired and item.tgl_expired.year >= 9999 and id_jenis_sertifikasi is None:
                effective_masa = 0
            else:
                effective_masa = int(master["masa_berlaku_tahun"])

            calc = calculate_expiry_and_status(item.tgl_terbit.isoformat(), effective_masa)
            item.tgl_expired = _parse_date(calc["tgl_expired_db"])
            item.status_masa_berlaku = calc["status_db"]

            if level_skp is not None:
                item.level_skp = normalize_level_skp(level_skp)
            if peran_skp is not None:
                item.peran_skp = peran_skp.strip() or None
            if subfolder_ftp is not None:
                item.subfolder_ftp = subfolder_ftp.strip() or None
            if resource_code is not None or institute_code is not None:
                rc_res, ic_res = resolve_resource_and_institute(
                    judul=item.judul_sertifikasi,
                    peran_skp=item.peran_skp,
                    level_skp=item.level_skp,
                    resource_code_in=resource_code if resource_code is not None else item.resource_code,
                    institute_code_in=institute_code if institute_code is not None else item.institute_code,
                )
                item.resource_code = rc_res
                item.institute_code = ic_res

            record_audit("UBAH_SERTIFIKASI", "Sertifikasi", item.id_sertifikasi,
                         f"{item.judul_sertifikasi} ({item.nomor_sertifikat})", user, db=db)
            db.commit()
            db.refresh(item)
            return _enrich(item, today_wib())
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()
    except HTTPException:
        raise
    except Exception as exc:
        raise _db_error(exc)


# Memperbarui data pelatihan pegawai beserta pencatatan log audit
def update_existing_pelatihan(
    id_pelatihan: int,
    id_pegawai: Optional[int] = None,
    judul_pelatihan: Optional[str] = None,
    penyelenggara: Optional[str] = None,
    tahun_pelaksanaan: Optional[int] = None,
    tgl_mulai: Optional[str] = None,
    tgl_selesai: Optional[str] = None,
    user: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    from models import Pelatihan
    from services.audit_service import record_audit

    try:
        db = _session()
        try:
            item = db.query(Pelatihan).filter(Pelatihan.id_pelatihan == int(id_pelatihan), Pelatihan.deleted_at.is_(None)).first()
            if not item:
                raise _not_found("PELATIHAN_NOT_FOUND", f"Pelatihan ID {id_pelatihan} tidak ditemukan.", "PelatihanModel")
            if id_pegawai is not None:
                item.id_pegawai = int(id_pegawai)
            if judul_pelatihan is not None and judul_pelatihan.strip():
                item.judul_pelatihan = judul_pelatihan.strip()
            if penyelenggara is not None:
                item.penyelenggara = penyelenggara.strip() or "PLN Corporate University"
            if tahun_pelaksanaan is not None:
                item.tahun_pelaksanaan = int(tahun_pelaksanaan)
            if tgl_mulai is not None:
                item.tgl_mulai = _parse_date(tgl_mulai, "PelatihanModalView") if tgl_mulai else None
            if tgl_selesai is not None:
                item.tgl_selesai = _parse_date(tgl_selesai, "PelatihanModalView") if tgl_selesai else None
            record_audit("UBAH_PELATIHAN", "Pelatihan", item.id_pelatihan, item.judul_pelatihan, user, db=db)
            db.commit()
            db.refresh(item)
            return item.to_dict()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()
    except HTTPException:
        raise
    except Exception as exc:
        raise _db_error(exc, "PelatihanModalView")


# ==============================================================================
# PDF (UNGGAH & UNDUH)
# ==============================================================================
# Mengoptimasi PDF di luar transaksi lalu menyimpan unggahan baru pada sertifikasi dengan lock DB
def upload_sertifikasi_pdf(id_sertifikasi: int, raw: bytes, user: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    from models import Sertifikasi
    from services.audit_service import record_audit
    from services.dokumen_service import (
        attach_pdf_to_sertifikasi,
        prepare_pdf_for_storage,
        validate_pdf_upload,
    )
    from services.pdf_storage_service import build_download_filename
    validate_pdf_upload(raw)
    # Jalankan optimasi PyMuPDF DI LUAR transaksi & SELECT ... FOR UPDATE agar lock DB sangat singkat
    pre_opt = prepare_pdf_for_storage(raw)
    try:
        db = _session()
        try:
            q = db.query(Sertifikasi).filter(Sertifikasi.id_sertifikasi == int(id_sertifikasi), Sertifikasi.deleted_at.is_(None))
            if db.bind is not None and db.bind.dialect.name == "postgresql":
                q = q.with_for_update()
            sert = q.first()
            if not sert:
                raise HTTPException(status_code=404, detail="Sertifikasi tidak ditemukan; simpan data sertifikat terlebih dahulu.")
            peg = sert.pegawai
            fname = build_download_filename(peg.nid if peg else "", peg.nama_lengkap if peg else "", sert.judul_sertifikasi)
            meta = attach_pdf_to_sertifikasi(db, sert, raw, fname, (user or {}).get("id_user"), pre_optimized=pre_opt)
            record_audit("UNGGAH_PDF", "Sertifikasi", sert.id_sertifikasi,
                         f"{fname} ({meta['ukuran_asli'] // 1024} KB → {meta['ukuran'] // 1024} KB)", user, db=db)
            db.commit()
            return {"file_name": fname, "download_url": sert.file_pdf_path, "dokumen": meta}
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()
    except HTTPException:
        raise
    except Exception as exc:
        raise _db_error(exc)


# Mengoptimasi PDF di luar transaksi lalu menyimpan unggahan baru pada catatan pelatihan
def upload_pelatihan_pdf(id_pelatihan: int, raw: bytes, user: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    from models import Pelatihan
    from services.audit_service import record_audit
    from services.dokumen_service import (
        attach_pdf_to_pelatihan,
        prepare_pdf_for_storage,
        validate_pdf_upload,
    )
    from services.pdf_storage_service import build_download_filename
    validate_pdf_upload(raw)
    pre_opt = prepare_pdf_for_storage(raw)
    try:
        db = _session()
        try:
            pel = db.query(Pelatihan).filter(Pelatihan.id_pelatihan == int(id_pelatihan), Pelatihan.deleted_at.is_(None)).first()
            if not pel:
                raise HTTPException(status_code=404, detail="Data pelatihan tidak ditemukan; simpan data pelatihan terlebih dahulu.")
            peg = pel.pegawai
            fname = build_download_filename(peg.nid if peg else "", peg.nama_lengkap if peg else "", pel.judul_pelatihan)
            meta = attach_pdf_to_pelatihan(db, pel, raw, fname, (user or {}).get("id_user"), pre_optimized=pre_opt)
            record_audit("UNGGAH_PDF", "Pelatihan", pel.id_pelatihan,
                         f"{fname} ({meta['ukuran_asli'] // 1024} KB → {meta['ukuran'] // 1024} KB)", user, db=db)
            db.commit()
            return {"file_name": fname, "download_url": pel.file_sertifikat_path, "dokumen": meta}
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()
    except HTTPException:
        raise
    except Exception as exc:
        raise _db_error(exc, "PelatihanModalView")


# Mengambil biner PDF sertifikasi dari storage adapter dengan nama unduhan terstandar
def get_sertifikasi_pdf(id_sertifikasi: int, prefer_presigned: bool = False) -> Optional[Dict[str, Any]]:
    from models import Sertifikasi
    from services.dokumen_service import read_dokumen
    from services.pdf_storage_service import build_download_filename
    try:
        db = _session()
        try:
            s = db.query(Sertifikasi).filter(Sertifikasi.id_sertifikasi == int(id_sertifikasi), Sertifikasi.deleted_at.is_(None)).first()
            if not s:
                return None
            doc = read_dokumen(db, s.id_dokumen, prefer_presigned=prefer_presigned)
            if doc and s.pegawai:
                doc["file_name"] = build_download_filename(s.pegawai.nid, s.pegawai.nama_lengkap, s.judul_sertifikasi)
            return doc
        finally:
            db.close()
    except Exception as exc:
        raise _db_error(exc)


# Mengambil biner PDF pelatihan dari storage adapter dengan nama unduhan terstandar
def get_pelatihan_pdf(id_pelatihan: int, prefer_presigned: bool = False) -> Optional[Dict[str, Any]]:
    from models import Pelatihan
    from services.dokumen_service import read_dokumen
    from services.pdf_storage_service import build_download_filename
    try:
        db = _session()
        try:
            p = db.query(Pelatihan).filter(Pelatihan.id_pelatihan == int(id_pelatihan), Pelatihan.deleted_at.is_(None)).first()
            if not p:
                return None
            doc = read_dokumen(db, p.id_dokumen, prefer_presigned=prefer_presigned)
            if doc and p.pegawai:
                doc["file_name"] = build_download_filename(p.pegawai.nid, p.pegawai.nama_lengkap, p.judul_pelatihan)
            return doc
        finally:
            db.close()
    except Exception as exc:
        raise _db_error(exc, "PelatihanModalView")


def update_sertifikasi_pdf_path(id_sertifikasi: int, file_pdf_path: str) -> bool:
    """(Kompatibilitas) Memperbarui path file PDF pada data sertifikasi."""
    from models import Sertifikasi
    try:
        db = _session()
        try:
            item = db.query(Sertifikasi).filter(Sertifikasi.id_sertifikasi == int(id_sertifikasi), Sertifikasi.deleted_at.is_(None)).first()
            if not item:
                return False
            item.file_pdf_path = file_pdf_path
            db.commit()
            return True
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()
    except Exception as exc:
        raise _db_error(exc)


def update_pelatihan_pdf_path(id_pelatihan: int, file_pdf_path: str) -> bool:
    from models import Pelatihan
    try:
        db = _session()
        try:
            item = db.query(Pelatihan).filter(Pelatihan.id_pelatihan == int(id_pelatihan), Pelatihan.deleted_at.is_(None)).first()
            if not item:
                return False
            item.file_sertifikat_path = file_pdf_path
            db.commit()
            return True
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()
    except Exception as exc:
        raise _db_error(exc, "PelatihanModalView")


def get_standard_download_name(kind: str, item_id: int) -> Optional[str]:
    """Nama file unduhan baku {NID}_{Nama}_{Judul}.pdf dihitung dari data terbaru di database."""
    from models import Sertifikasi, Pelatihan
    from services.pdf_storage_service import build_download_filename
    db = _session()
    try:
        if kind == "sertifikasi":
            row = db.query(Sertifikasi).filter(Sertifikasi.id_sertifikasi == int(item_id)).first()
            judul = row.judul_sertifikasi if row else None
        else:
            row = db.query(Pelatihan).filter(Pelatihan.id_pelatihan == int(item_id)).first()
            judul = row.judul_pelatihan if row else None
        if not row or not row.pegawai:
            return None
        return build_download_filename(row.pegawai.nid, row.pegawai.nama_lengkap, judul or "Sertifikat")
    except Exception:
        return None
    finally:
        db.close()


def upload_riwayat_pdf(id_riwayat: int, raw: bytes, user: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Unggah / ganti scan PDF untuk entri arsip `RiwayatSertifikasi` (optimasi di luar transaksi)."""
    from models import Pegawai, RiwayatSertifikasi, Sertifikasi
    from services.audit_service import record_audit
    from services.dokumen_service import (
        _delete_doc_if_orphan,
        create_dokumen,
        prepare_pdf_for_storage,
        validate_pdf_upload,
    )
    from services.pdf_storage_service import build_download_filename

    validate_pdf_upload(raw)
    pre_opt = prepare_pdf_for_storage(raw)
    try:
        db = _session()
        try:
            q = (
                db.query(RiwayatSertifikasi)
                .join(Sertifikasi, RiwayatSertifikasi.id_sertifikasi_asal == Sertifikasi.id_sertifikasi)
                .filter(
                    RiwayatSertifikasi.id_riwayat == int(id_riwayat),
                    Sertifikasi.deleted_at.is_(None),
                )
            )
            if db.bind is not None and db.bind.dialect.name == "postgresql":
                q = q.with_for_update()
            riw = q.first()
            if not riw:
                raise HTTPException(status_code=404, detail="Arsip riwayat tidak ditemukan.")
            peg = db.query(Pegawai).filter(Pegawai.id_pegawai == riw.id_pegawai, Pegawai.deleted_at.is_(None)).first()
            if not peg:
                raise HTTPException(status_code=404, detail="Pegawai pemilik arsip tidak ditemukan.")
            fname = build_download_filename(peg.nid, peg.nama_lengkap, riw.judul_sertifikasi_lama)
            old_id = riw.id_dokumen
            doc, info = create_dokumen(
                db,
                "riwayat",
                riw.id_riwayat,
                riw.id_pegawai,
                fname,
                raw,
                (user or {}).get("id_user"),
                pre_optimized=pre_opt,
            )
            riw.id_dokumen = doc.id_dokumen
            riw.file_pdf_lama_path = f"/api/riwayat/{riw.id_riwayat}/download-pdf"
            db.flush()
            _delete_doc_if_orphan(db, old_id, "riwayat", riw.id_riwayat)
            meta = {**doc.meta(), **info}
            record_audit(
                "UNGGAH_PDF_RIWAYAT",
                "Riwayat Sertifikasi",
                riw.id_riwayat,
                f"{fname} ({riw.tahun_sertifikasi_lama}) ({meta['ukuran_asli'] // 1024} KB → {meta['ukuran'] // 1024} KB)",
                user,
                db=db,
            )
            db.commit()
            return {"file_name": fname, "download_url": riw.file_pdf_lama_path, "dokumen": meta}
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()
    except HTTPException:
        raise
    except Exception as exc:
        raise _db_error(exc, "RiwayatModalView")


def get_riwayat_pdf(id_riwayat: int, prefer_presigned: bool = False) -> Optional[Dict[str, Any]]:
    """Scan PDF periode lama (versi dokumen yang diarsipkan) beserta pemiliknya."""
    from models import RiwayatSertifikasi, Pegawai
    from services.dokumen_service import read_dokumen
    from services.pdf_storage_service import build_download_filename
    try:
        db = _session()
        try:
            r = db.query(RiwayatSertifikasi).filter(RiwayatSertifikasi.id_riwayat == int(id_riwayat)).first()
            if not r:
                return None
            doc = read_dokumen(db, r.id_dokumen, prefer_presigned=prefer_presigned)
            peg = db.query(Pegawai).filter(Pegawai.id_pegawai == r.id_pegawai).first()
            name = build_download_filename(peg.nid, peg.nama_lengkap, r.judul_sertifikasi_lama) if peg else (doc or {}).get("file_name")
            return {
                "id_pegawai": r.id_pegawai,
                "file_name": name,
                "mime_type": (doc or {}).get("mime_type") or "application/pdf",
                "bytes": (doc or {}).get("bytes"),
                "presigned_url": (doc or {}).get("presigned_url"),
            }
        finally:
            db.close()
    except Exception as exc:
        raise _db_error(exc, "RiwayatModalView")


# ==============================================================================
# UNGGAH PDF MASSAL BERDASARKAN NAMA BERKAS {NID}_{Nama}_{Judul}.pdf
# (format yang sama dengan hasil aplikasi "sertifikat manager")
# ==============================================================================
def match_pdf_filename(
    filename: str,
    mode: str = "auto",
    tahun: Optional[int] = None,
    timpa: bool = False,
) -> Dict[str, Any]:
    """Mencari sertifikat aktif / arsip riwayat / pelatihan / sertifikat eksternal yang cocok (sadar tahun & NON-NID internal)."""
    from models import Pegawai, Sertifikasi, RiwayatSertifikasi, Pelatihan
    from models.sertifikat_eksternal import SertifikatEksternal
    from services.nid_utils import SYNTHETIC_NID_PREFIX
    from services.pdf_storage_service import build_download_filename, parse_download_filename, clean_part

    mode_norm = (mode or "auto").strip().lower()
    raw_name = (filename or "").strip()
    target = raw_name.lower()
    target_stem = re.sub(r"(?i)\.pdf$", "", raw_name).strip()
    target_stem = re.sub(r"(?i)^\[(?:review|ext|eksternal)\]_", "", target_stem).strip()

    explicit_synthetic_nid: Optional[str] = None
    has_non_nid_prefix = False
    stripped_stem = target_stem
    m_syn = re.match(r"(?i)^(NON[-_]?NID[-_]([0-9A-F]{12}))_(.+)$", target_stem)
    if m_syn:
        explicit_synthetic_nid = f"{SYNTHETIC_NID_PREFIX}{m_syn.group(2).upper()}"
        stripped_stem = m_syn.group(3).strip()
        has_non_nid_prefix = True
    else:
        m_pref = re.match(r"(?i)^(?:NON[-_]?NID|NONNID)_(.+)$", target_stem)
        if m_pref:
            stripped_stem = m_pref.group(1).strip()
            has_non_nid_prefix = True

    this_year = today_wib().year
    max_year = max(this_year + 1, 2027)

    def _extract_year_and_norm(stem: str) -> Tuple[Optional[int], str, str]:
        full_norm = re.sub(r"[^a-z0-9]", "", stem.lower())
        f_yr: Optional[int] = None
        no_yr_norm = full_norm
        m_yr = re.search(r"(?:[_\-\s]+|\()((?:19|20)\d{2})\)?$", stem)
        if m_yr:
            cand_yr = int(m_yr.group(1))
            if 1980 <= cand_yr <= max_year:
                f_yr = cand_yr
                stem_no_yr = stem[: m_yr.start()].strip()
                if stem_no_yr:
                    no_yr_norm = re.sub(r"[^a-z0-9]", "", stem_no_yr.lower())
        return f_yr, full_norm, no_yr_norm

    file_year, target_norm, target_no_year_norm = _extract_year_and_norm(target_stem)
    stripped_file_year, stripped_norm, stripped_no_year_norm = _extract_year_and_norm(stripped_stem)
    if file_year is None and stripped_file_year is not None:
        file_year = stripped_file_year

    explicit_year = int(tahun) if tahun is not None else None
    effective_year = explicit_year if explicit_year is not None else file_year

    db = _session()
    try:
        def _match_external() -> Optional[Dict[str, Any]]:
            from sqlalchemy import or_
            toks = [t for t in re.split(r"[^a-z0-9]+", target_stem.lower()) if len(t) >= 3][:6]
            ext_q = db.query(SertifikatEksternal).filter(
                SertifikatEksternal.is_revoked.is_(False),
                SertifikatEksternal.deleted_at.is_(None),
            )
            if toks:
                clauses = []
                for tok in toks[:4]:
                    like = f"%{escape_like(tok)}%"
                    clauses.append(SertifikatEksternal.nama_peserta.ilike(like, escape="\\"))
                    clauses.append(SertifikatEksternal.judul_pelatihan.ilike(like, escape="\\"))
                    clauses.append(SertifikatEksternal.file_pdf_path.ilike(like, escape="\\"))
                ext_q = ext_q.filter(or_(*clauses))
            ext_rows = ext_q.limit(200).all()
            ext_kands: List[str] = []
            for ext in ext_rows:
                expected_name = f"{clean_part(ext.nama_peserta)}_{clean_part(ext.judul_pelatihan)}.pdf"
                expected_norm = re.sub(r"[^a-z0-9]", "", expected_name[:-4].lower())
                nama_only_norm = re.sub(r"[^a-z0-9]", "", (ext.nama_peserta or "").lower())
                judul_only_norm = re.sub(r"[^a-z0-9]", "", (ext.judul_pelatihan or "").lower())
                path_norm = "" if (ext.file_pdf_path or "").startswith("/api/") else re.sub(r"[^a-z0-9]", "", (ext.file_pdf_path or "").lower())
                title_ok = (
                    expected_name.lower() == target
                    or target_norm == expected_norm
                    or (file_year is not None and target_no_year_norm == expected_norm)
                    or (nama_only_norm and judul_only_norm and nama_only_norm in target_norm and judul_only_norm[:12] in target_norm)
                    or (path_norm and target_norm and target_norm in path_norm)
                )
                if title_ok:
                    if explicit_year is not None and ext.tgl_terbit and ext.tgl_terbit.year != explicit_year:
                        ext_kands.append(expected_name)
                        continue
                    return {
                        "cocok": True,
                        "jenis": "sertifikat_eksternal",
                        "id": ext.id_sertifikat_eksternal,
                        "file_name": expected_name,
                        "sudah_ada_pdf": bool(ext.id_dokumen),
                        "pegawai": f"{ext.nama_peserta} ({ext.instansi})",
                        "tahun": ext.tgl_terbit.year if ext.tgl_terbit else None,
                    }
                ext_kands.append(expected_name)
            if mode_norm in ("external", "eksternal"):
                return {
                    "cocok": False,
                    "pesan": "Tidak ditemukan data Sertifikat Eksternal dengan pola {Nama_Peserta}_{Judul_Pelatihan}.pdf yang cocok.",
                    "kandidat": ext_kands[:10],
                }
            return None

        def _match_pegawai_records(
            peg,
            eff_target: str,
            eff_norm: str,
            eff_no_year_norm: str,
        ) -> Dict[str, Any]:
            def _matches_judul(judul_raw: Optional[str], legacy_path: Optional[str]) -> Tuple[bool, str]:
                nama = build_download_filename(peg.nid, peg.nama_lengkap, judul_raw or "Sertifikasi")
                nama_stem_norm = re.sub(r"[^a-z0-9]", "", nama[:-4].lower())
                judul_no_lvl = re.sub(r"\s*\(level\s*\d+\)\s*$", "", judul_raw or "", flags=re.IGNORECASE)
                nama_no_lvl = build_download_filename(peg.nid, peg.nama_lengkap, judul_no_lvl)
                nama_no_lvl_norm = re.sub(r"[^a-z0-9]", "", nama_no_lvl[:-4].lower())
                path_norm = "" if (legacy_path or "").startswith("/api/") else re.sub(r"[^a-z0-9]", "", re.sub(r"(?i)\.pdf$", "", legacy_path or "").lower())
                ok = (
                    nama.lower() == eff_target
                    or nama_no_lvl.lower() == eff_target
                    or eff_norm == nama_stem_norm
                    or eff_norm == nama_no_lvl_norm
                    or (file_year is not None and (eff_no_year_norm == nama_stem_norm or eff_no_year_norm == nama_no_lvl_norm))
                    or (path_norm and eff_norm and (eff_norm in path_norm or path_norm in eff_norm))
                )
                return ok, nama

            kandidat: List[str] = []
            matched_sert: List[Tuple[Any, str]] = []
            matched_riw: List[Tuple[Any, str]] = []
            matched_pel: List[Tuple[Any, str]] = []

            for s in (
                db.query(Sertifikasi)
                .filter(Sertifikasi.id_pegawai == peg.id_pegawai, Sertifikasi.deleted_at.is_(None))
                .order_by(Sertifikasi.tahun_sertifikasi.desc(), Sertifikasi.id_sertifikasi.desc())
                .all()
            ):
                ok, nama = _matches_judul(s.judul_sertifikasi, s.file_pdf_path)
                kandidat.append(nama)
                if ok:
                    matched_sert.append((s, nama))

            for r in (
                db.query(RiwayatSertifikasi)
                .join(Sertifikasi, RiwayatSertifikasi.id_sertifikasi_asal == Sertifikasi.id_sertifikasi)
                .filter(RiwayatSertifikasi.id_pegawai == peg.id_pegawai, Sertifikasi.deleted_at.is_(None))
                .order_by(RiwayatSertifikasi.tahun_sertifikasi_lama.desc(), RiwayatSertifikasi.id_riwayat.desc())
                .all()
            ):
                ok, nama = _matches_judul(r.judul_sertifikasi_lama, r.file_pdf_lama_path)
                kandidat.append(nama)
                if ok:
                    matched_riw.append((r, nama))

            for p in (
                db.query(Pelatihan)
                .filter(Pelatihan.id_pegawai == peg.id_pegawai, Pelatihan.deleted_at.is_(None))
                .order_by(Pelatihan.tahun_pelaksanaan.desc(), Pelatihan.id_pelatihan.desc())
                .all()
            ):
                ok, nama = _matches_judul(p.judul_pelatihan, p.file_sertifikat_path)
                kandidat.append(nama)
                if ok:
                    matched_pel.append((p, nama))

            uniq_kandidat = list(dict.fromkeys(kandidat))[:10]
            if not matched_sert and not matched_riw and not matched_pel:
                return {"cocok": False, "pesan": "Tidak ada sertifikat/pelatihan dengan judul yang cocok untuk pegawai ini.",
                        "kandidat": uniq_kandidat}

            def _pick(items):
                if not items:
                    return None
                if not timpa:
                    unfilled = [x for x in items if not x[0].id_dokumen]
                    if unfilled:
                        return unfilled[0]
                return items[0]

            if effective_year is not None:
                sert_yr = [(s, n) for s, n in matched_sert if int(s.tahun_sertifikasi) == effective_year]
                if sert_yr:
                    s_cand, s_nama = _pick(sert_yr)
                    return {
                        "cocok": True, "jenis": "sertifikasi", "id": s_cand.id_sertifikasi,
                        "file_name": s_nama, "sudah_ada_pdf": bool(s_cand.id_dokumen),
                        "pegawai": peg.nama_lengkap, "tahun": int(s_cand.tahun_sertifikasi),
                    }
                riw_yr = [(r, n) for r, n in matched_riw if int(r.tahun_sertifikasi_lama) == effective_year]
                if riw_yr:
                    r_cand, r_nama = _pick(riw_yr)
                    return {
                        "cocok": True, "jenis": "riwayat", "id": r_cand.id_riwayat,
                        "file_name": r_nama, "sudah_ada_pdf": bool(r_cand.id_dokumen),
                        "pegawai": peg.nama_lengkap, "tahun": int(r_cand.tahun_sertifikasi_lama),
                    }
                pel_yr = [(p, n) for p, n in matched_pel if int(p.tahun_pelaksanaan) == effective_year]
                if pel_yr:
                    p_cand, p_nama = _pick(pel_yr)
                    return {
                        "cocok": True, "jenis": "pelatihan", "id": p_cand.id_pelatihan,
                        "file_name": p_nama, "sudah_ada_pdf": bool(p_cand.id_dokumen),
                        "pegawai": peg.nama_lengkap, "tahun": int(p_cand.tahun_pelaksanaan),
                    }
                if explicit_year is not None:
                    avail_years = sorted(
                        {int(s.tahun_sertifikasi) for s, _ in matched_sert}
                        | {int(r.tahun_sertifikasi_lama) for r, _ in matched_riw}
                        | {int(p.tahun_pelaksanaan) for p, _ in matched_pel}
                    )
                    return {
                        "cocok": False,
                        "pesan": f"Tidak ditemukan data tahun {explicit_year} untuk judul yang cocok (tahun tersedia: {', '.join(map(str, avail_years))}).",
                        "kandidat": uniq_kandidat,
                    }

            if matched_sert:
                s_cand, s_nama = _pick(matched_sert)
                if s_cand.id_dokumen and not timpa:
                    unfilled_riw = [(r, n) for r, n in matched_riw if not r.id_dokumen]
                    if len(unfilled_riw) == 1:
                        r_cand, r_nama = unfilled_riw[0]
                        return {
                            "cocok": True, "jenis": "riwayat", "id": r_cand.id_riwayat,
                            "file_name": r_nama, "sudah_ada_pdf": False,
                            "pegawai": peg.nama_lengkap, "tahun": int(r_cand.tahun_sertifikasi_lama),
                        }
                    if len(unfilled_riw) > 1:
                        yrs = sorted({int(r.tahun_sertifikasi_lama) for r, _ in unfilled_riw})
                        return {
                            "cocok": False,
                            "error_code": "AMBIGU_TAHUN",
                            "pesan": (
                                f"Sertifikat aktif ({s_cand.tahun_sertifikasi}) sudah memiliki PDF, dan terdapat {len(yrs)} arsip "
                                f"tanpa PDF (tahun: {', '.join(map(str, yrs))}). Isi 'Tahun PDF' atau tambahkan _TAHUN pada nama file."
                            ),
                            "kandidat": uniq_kandidat,
                        }
                return {
                    "cocok": True, "jenis": "sertifikasi", "id": s_cand.id_sertifikasi,
                    "file_name": s_nama, "sudah_ada_pdf": bool(s_cand.id_dokumen),
                    "pegawai": peg.nama_lengkap, "tahun": int(s_cand.tahun_sertifikasi),
                }

            if matched_riw:
                r_cand, r_nama = _pick(matched_riw)
                return {
                    "cocok": True, "jenis": "riwayat", "id": r_cand.id_riwayat,
                    "file_name": r_nama, "sudah_ada_pdf": bool(r_cand.id_dokumen),
                    "pegawai": peg.nama_lengkap, "tahun": int(r_cand.tahun_sertifikasi_lama),
                }

            p_cand, p_nama = _pick(matched_pel)
            return {
                "cocok": True, "jenis": "pelatihan", "id": p_cand.id_pelatihan,
                "file_name": p_nama, "sudah_ada_pdf": bool(p_cand.id_dokumen),
                "pegawai": peg.nama_lengkap, "tahun": int(p_cand.tahun_pelaksanaan),
            }

        def _match_internal_non_nid() -> Tuple[Optional[Dict[str, Any]], List[str]]:
            non_nid_pegs = (
                db.query(Pegawai)
                .filter(Pegawai.nid.like(f"{SYNTHETIC_NID_PREFIX}%"), Pegawai.deleted_at.is_(None))
                .all()
            )
            if not non_nid_pegs:
                return None, []
            eff_target = f"{stripped_stem}.pdf".lower()
            if explicit_synthetic_nid:
                exact_peg = next((p for p in non_nid_pegs if p.nid.upper() == explicit_synthetic_nid), None)
                if not exact_peg:
                    return {
                        "cocok": False,
                        "pesan": f"Pegawai internal tanpa NID ({explicit_synthetic_nid}) tidak ditemukan.",
                    }, []
                return _match_pegawai_records(exact_peg, eff_target, stripped_norm, stripped_no_year_norm), []

            cand_pegs: List[Tuple[int, Any]] = []
            for p_item in non_nid_pegs:
                nama_norm = re.sub(r"[^a-z0-9]", "", clean_part(p_item.nama_lengkap).lower())
                if not nama_norm:
                    continue
                if stripped_norm.startswith(nama_norm) or stripped_no_year_norm.startswith(nama_norm):
                    cand_pegs.append((len(nama_norm), p_item))
            cand_pegs.sort(key=lambda item: item[0], reverse=True)

            hits: List[Dict[str, Any]] = []
            ambigu_err: Optional[Dict[str, Any]] = None
            all_kands: List[str] = []
            for _nlen, p_cand in cand_pegs:
                res_p = _match_pegawai_records(p_cand, eff_target, stripped_norm, stripped_no_year_norm)
                all_kands.extend(res_p.get("kandidat") or [])
                if res_p.get("cocok"):
                    hits.append(res_p)
                elif res_p.get("error_code") == "AMBIGU_TAHUN" and ambigu_err is None:
                    ambigu_err = res_p
                elif explicit_year is not None and "Tidak ditemukan data tahun" in (res_p.get("pesan") or "") and ambigu_err is None:
                    ambigu_err = res_p

            uniq_k = list(dict.fromkeys(all_kands))[:10]
            if len(hits) == 1:
                return hits[0], uniq_k
            if len(hits) > 1:
                return {
                    "cocok": False,
                    "error_code": "AMBIGU_PEGAWAI",
                    "pesan": (
                        f"Ditemukan {len(hits)} pegawai internal tanpa NID dengan nama/judul cocok untuk '{raw_name}'. "
                        "Tambahkan awalan NON-NID-<12HEX>_ pada nama file untuk membedakan."
                    ),
                    "kandidat": [h.get("file_name") for h in hits if h.get("file_name")][:10],
                }, uniq_k
            if ambigu_err is not None:
                return ambigu_err, uniq_k
            return None, uniq_k

        if mode_norm in ("external", "eksternal"):
            res_ext = _match_external()
            if res_ext:
                return res_ext

        if has_non_nid_prefix:
            res_non_nid, non_nid_kands = _match_internal_non_nid()
            if res_non_nid is not None:
                return res_non_nid
            return {
                "cocok": False,
                "pesan": "Tidak ada sertifikat/pelatihan internal tanpa NID yang cocok dengan nama berkas tersebut.",
                "kandidat": non_nid_kands,
            }

        parsed = parse_download_filename(f"{target_stem}.pdf" if target_stem else "")
        if not parsed:
            res_non_nid, non_nid_kands = _match_internal_non_nid()
            if res_non_nid is not None:
                return res_non_nid
            res_ext = _match_external()
            if res_ext:
                return res_ext
            return {"cocok": False, "pesan": "Nama berkas harus berformat {NID}_{Nama}_{Judul}.pdf (Internal) atau {Nama}_{Judul}.pdf (Internal Tanpa NID / Eksternal)"}

        peg = db.query(Pegawai).filter(Pegawai.nid == parsed["nid"].strip().upper(), Pegawai.deleted_at.is_(None)).first()
        if peg:
            return _match_pegawai_records(peg, target, target_norm, target_no_year_norm)

        res_non_nid, non_nid_kands = _match_internal_non_nid()
        if res_non_nid is not None:
            return res_non_nid
        if mode_norm == "internal":
            if non_nid_kands:
                return {
                    "cocok": False,
                    "pesan": "Tidak ada sertifikat/pelatihan internal yang cocok dengan nama berkas tersebut.",
                    "kandidat": non_nid_kands,
                }
            return {"cocok": False, "pesan": f"NID {parsed['nid']} tidak ditemukan di data pegawai."}

        res_ext = _match_external()
        if res_ext and res_ext.get("cocok"):
            return res_ext
        if non_nid_kands:
            return {
                "cocok": False,
                "pesan": "Tidak ada sertifikat/pelatihan internal tanpa NID maupun eksternal yang cocok.",
                "kandidat": non_nid_kands,
            }
        return {"cocok": False, "pesan": f"NID {parsed['nid']} tidak ditemukan di data pegawai."}
    finally:
        db.close()


def upload_sertifikat_eksternal_pdf(id_sertifikat_eksternal: int, raw: bytes, user: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Unggah / perbarui berkas PDF untuk Sertifikat Eksternal."""
    from models.sertifikat_eksternal import SertifikatEksternal
    from services.audit_service import record_audit
    from services.dokumen_service import (
        _delete_doc_if_orphan,
        create_dokumen,
        prepare_pdf_for_storage,
        validate_pdf_upload,
    )
    from services.pdf_storage_service import clean_part

    validate_pdf_upload(raw)
    pre_opt = prepare_pdf_for_storage(raw)
    try:
        db = _session()
        try:
            ext = db.query(SertifikatEksternal).filter(
                SertifikatEksternal.id_sertifikat_eksternal == int(id_sertifikat_eksternal),
                SertifikatEksternal.deleted_at.is_(None),
            ).first()
            if not ext:
                raise HTTPException(status_code=404, detail="Data sertifikat eksternal tidak ditemukan.")
            fname = f"{clean_part(ext.nama_peserta)}_{clean_part(ext.judul_pelatihan)}.pdf"
            old_id = ext.id_dokumen
            doc, info = create_dokumen(
                db,
                "sertifikat_eksternal",
                ext.id_sertifikat_eksternal,
                None,
                fname,
                raw,
                (user or {}).get("id_user"),
                pre_optimized=pre_opt,
            )
            ext.id_dokumen = doc.id_dokumen
            ext.file_pdf_path = f"/api/sertifikat-eksternal/{ext.id_sertifikat_eksternal}/download-pdf"
            db.flush()
            _delete_doc_if_orphan(db, old_id, "sertifikat_eksternal", ext.id_sertifikat_eksternal)
            meta = {**doc.meta(), **info}
            record_audit(
                "UNGGAH_PDF_EKSTERNAL",
                "Sertifikat Eksternal",
                ext.id_sertifikat_eksternal,
                f"{fname} ({meta['ukuran_asli'] // 1024} KB -> {meta['ukuran'] // 1024} KB)",
                user,
                db=db,
            )
            db.commit()
            return {"file_name": fname, "download_url": ext.file_pdf_path, "dokumen": meta}
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()
    except HTTPException:
        raise
    except Exception as exc:
        raise _db_error(exc, "SertifikatEksternalView")


def func_upper(col):
    from sqlalchemy import func
    return func.upper(col)


# ==============================================================================
# BULK DOWNLOAD ZIP (SERTIFIKASI & PELATIHAN) + MANIFEST 17 KOLOM & FTP STRUCTURE (R-08)
# ==============================================================================
def _ftp_category_for_sertifikasi(s) -> str:
    judul = (s.judul_sertifikasi or "").lower()
    if s.institute_code == "D002" or s.level_skp or "ketenagalistrikan" in judul or "djk" in judul or "pltd" in judul or "turbin" in judul or "generator" in judul:
        return "Sertifikat Ketenagalistrikan"
    if "lingkungan" in judul or "plb3" in judul or "ppa" in judul or "ppu" in judul or "amdal" in judul:
        return "Sertifikat Lingkungan"
    if "bnsp" in judul or "lsp" in judul:
        return "Sertifikat BNSP"
    if "k3" in judul or "kemnaker" in judul or "kebakaran" in judul or "p3k" in judul or "ketinggian" in judul:
        return "Sertifikat K3"
    return "Sertifikat Ketenagalistrikan"


def build_sertifikasi_bulk_zip(
    ids: Optional[List[int]] = None,
    folder_mode: str = "flat",
    include_manifest: bool = True,
    viewer_id_pegawai: Optional[int] = None,
) -> Tuple[bytes, int, int]:
    """
    Mengemas seluruh sertifikat terpilih ke dalam satu arsip `.zip` (`io.BytesIO`):
    - Batch read (`read_dokumen_batch` + `joinedload(Pegawai.jabatan)`) tanpa N+1 query.
    - Workbook manifest memakai `Workbook(write_only=True)` + `sanitize_spreadsheet_row`.
    - Terbatas aman pada `MAX_BULK_ZIP_ITEMS` & `MAX_BULK_ZIP_BYTES`.
    """
    import io
    import zipfile
    from openpyxl import Workbook
    from sqlalchemy.orm import joinedload
    from models import Sertifikasi, Pegawai
    from services.dokumen_service import read_dokumen_batch
    from services.export_security import (
        MAX_BULK_ZIP_BYTES,
        MAX_BULK_ZIP_ITEMS,
        sanitize_spreadsheet_row,
    )
    from services.nid_utils import format_email_display, format_nid_display, is_synthetic_nid
    from services.pdf_storage_service import build_download_filename, _clean_filename_part
    from services.import_service import CERT_MANAGER_17_HEADERS, TEMPLATE_HEADERS, OPTIONAL_HEADERS

    db = _session()
    try:
        q = (
            db.query(Sertifikasi)
            .join(Pegawai, Sertifikasi.id_pegawai == Pegawai.id_pegawai)
            .options(
                joinedload(Sertifikasi.pegawai).joinedload(Pegawai.jabatan),
                joinedload(Sertifikasi.master_jenis),
            )
            .filter(Pegawai.deleted_at.is_(None), Sertifikasi.deleted_at.is_(None))
        )
        if viewer_id_pegawai is not None:
            q = q.filter(Sertifikasi.id_pegawai == int(viewer_id_pegawai))
        if ids:
            clean_ids = [int(i) for i in ids if str(i).isdigit() or isinstance(i, int)]
            if len(clean_ids) > MAX_BULK_ZIP_ITEMS:
                raise HTTPException(
                    status_code=400,
                    detail=f"Maksimal {MAX_BULK_ZIP_ITEMS} sertifikat per paket ZIP.",
                )
            if clean_ids:
                q = q.filter(Sertifikasi.id_sertifikasi.in_(clean_ids))
        items = q.order_by(Sertifikasi.id_sertifikasi.asc()).limit(MAX_BULK_ZIP_ITEMS + 1).all()
        if len(items) > MAX_BULK_ZIP_ITEMS:
            raise HTTPException(
                status_code=400,
                detail=f"Jumlah sertifikat ({len(items)}+) melebihi batas maksimal {MAX_BULK_ZIP_ITEMS} item per paket ZIP.",
            )

        docs_by_id = read_dokumen_batch(db, [s.id_dokumen for s in items if s.id_dokumen])

        buf = io.BytesIO()
        used_paths = set()
        pdf_count = 0
        total_payload_bytes = 0
        full_import_headers = list(TEMPLATE_HEADERS) + list(OPTIONAL_HEADERS)

        wb = Workbook(write_only=True) if include_manifest else None
        ws = wb.create_sheet(title="Manifest_Cert_Manager_v3") if wb is not None else None
        ws_tpl = wb.create_sheet(title="Template_Import_TDC") if wb is not None else None
        if ws is not None:
            ws.append(list(CERT_MANAGER_17_HEADERS))
        if ws_tpl is not None:
            ws_tpl.append(full_import_headers)

        wb_rekap = Workbook(write_only=True) if include_manifest else None
        ws_rekap_tpl = wb_rekap.create_sheet(title="Template_Import_TDC") if wb_rekap is not None else None
        ws_rekap_cm = wb_rekap.create_sheet(title="Manifest_Cert_Manager_v3") if wb_rekap is not None else None
        if ws_rekap_tpl is not None:
            ws_rekap_tpl.append(full_import_headers)
        if ws_rekap_cm is not None:
            ws_rekap_cm.append(list(CERT_MANAGER_17_HEADERS))

        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for idx, s in enumerate(items, start=1):
                peg = s.pegawai
                raw_nid = peg.nid if peg else "NONID"
                nid_disp = format_nid_display(raw_nid, "-")
                nama = peg.nama_lengkap if peg else "Pegawai"
                raw_email = peg.email_korporat if (peg and peg.email_korporat) else ""
                email_disp = format_email_display(raw_email, "-") if raw_email else (
                    "-" if (is_synthetic_nid(raw_nid) or not peg) else f"{raw_nid.lower()}@plnnps.co.id"
                )
                kode_jab = (peg.jabatan.kode_jabatan if (peg and peg.jabatan) else "PLN-STF-01")
                jab = (peg.jabatan.nama_jabatan if (peg and peg.jabatan) else "-")
                unit = peg.unit_kerja if peg else "-"
                kode_sert = s.master_jenis.kode_sertifikasi if s.master_jenis else (s.resource_code or "SERT-01")
                perm_s = s.is_permanent() if hasattr(s, "is_permanent") else (s.tgl_expired and s.tgl_expired.year >= 9999)
                masa_thn = 0 if perm_s else (s.master_jenis.masa_berlaku_tahun if s.master_jenis else 3)
                penyelenggara = s.master_jenis.lembaga_penerbit if (s.master_jenis and s.master_jenis.lembaga_penerbit) else "DJK ESDM / Kemnaker"
                base_fname = build_download_filename(raw_nid, nama, s.judul_sertifikasi or "Sertifikasi")

                if (folder_mode or "flat").lower() == "ftp_synology":
                    cat_folder = _ftp_category_for_sertifikasi(s)
                    yr_folder = str(s.tahun_sertifikasi or (s.tgl_terbit.year if s.tgl_terbit else today_wib().year))
                    sub_folder = _clean_filename_part(s.subfolder_ftp or s.resource_code or (s.master_jenis.kode_sertifikasi if s.master_jenis else "UMUM"))
                    arc_path = f"{cat_folder}/{yr_folder}/{sub_folder}/{base_fname}"
                else:
                    arc_path = base_fname

                if arc_path in used_paths:
                    stem, ext = (arc_path[:-4], ".pdf") if arc_path.lower().endswith(".pdf") else (arc_path, ".pdf")
                    arc_path = f"{stem}_{s.tahun_sertifikasi}_{s.id_sertifikasi}{ext}"
                used_paths.add(arc_path)

                has_doc = False
                doc = docs_by_id.get(int(s.id_dokumen)) if s.id_dokumen else None
                if doc and doc.get("bytes"):
                    raw_pdf = doc["bytes"]
                    if total_payload_bytes + len(raw_pdf) > MAX_BULK_ZIP_BYTES:
                        raise HTTPException(
                            status_code=413,
                            detail="Total ukuran paket ZIP Sertifikasi melebihi batas maksimal 80 MB.",
                        )
                    zf.writestr(arc_path, raw_pdf)
                    total_payload_bytes += len(raw_pdf)
                    pdf_count += 1
                    has_doc = True

                tipe_dok = "SKP Ketenagalistrikan" if (s.level_skp or s.institute_code == "D002") else "Sertifikat Standar"
                cm_row = sanitize_spreadsheet_row([
                    idx,
                    s.file_pdf_path or base_fname,
                    base_fname,
                    nid_disp,
                    nama,
                    jab,
                    unit,
                    tipe_dok,
                    s.judul_sertifikasi,
                    s.level_skp or "-",
                    s.peran_skp or "-",
                    s.resource_code or "-",
                    s.nomor_sertifikat,
                    s.tgl_terbit.isoformat() if s.tgl_terbit else "",
                    "-" if perm_s else (s.tgl_expired.isoformat() if s.tgl_expired else ""),
                    "VALID" if has_doc else "BELUM_ADA_SCAN",
                    f"Path ZIP: {arc_path}" if has_doc else "Scan PDF belum diunggah",
                ])
                tpl_row = sanitize_spreadsheet_row([
                    nid_disp,
                    nama,
                    email_disp,
                    kode_jab,
                    "SERTIFIKASI",
                    kode_sert,
                    s.nomor_sertifikat,
                    s.judul_sertifikasi,
                    s.tahun_sertifikasi,
                    s.tgl_terbit.isoformat() if s.tgl_terbit else "",
                    masa_thn,
                    unit,
                    "-" if perm_s else (s.tgl_expired.isoformat() if s.tgl_expired else ""),
                    penyelenggara,
                    s.resource_code or "",
                    s.level_skp or "",
                    s.peran_skp or "",
                    s.institute_code or "",
                    s.subfolder_ftp or "",
                ])
                if ws is not None:
                    ws.append(cm_row)
                if ws_tpl is not None:
                    ws_tpl.append(tpl_row)
                if ws_rekap_tpl is not None:
                    ws_rekap_tpl.append(tpl_row)
                if ws_rekap_cm is not None:
                    ws_rekap_cm.append(cm_row)

                wb_single = Workbook(write_only=True)
                ws_s_tpl = wb_single.create_sheet(title="Template_Import_TDC")
                ws_s_tpl.append(full_import_headers)
                ws_s_tpl.append(tpl_row)
                ws_s_cm = wb_single.create_sheet(title="Manifest_Cert_Manager_v3")
                ws_s_cm.append(list(CERT_MANAGER_17_HEADERS))
                ws_s_cm.append([1] + cm_row[1:])
                s_buf = io.BytesIO()
                wb_single.save(s_buf)
                wb_single.close()
                s_bytes = s_buf.getvalue()
                if total_payload_bytes + len(s_bytes) > MAX_BULK_ZIP_BYTES:
                    raise HTTPException(
                        status_code=413,
                        detail="Total ukuran paket ZIP Sertifikasi melebihi batas maksimal 80 MB.",
                    )
                stem_xlsx = base_fname[:-4] if base_fname.lower().endswith(".pdf") else base_fname
                single_xlsx_path = f"Excel_Per_Peserta/{stem_xlsx}.xlsx"
                if single_xlsx_path in used_paths:
                    single_xlsx_path = f"Excel_Per_Peserta/{stem_xlsx}_{s.id_sertifikasi}.xlsx"
                used_paths.add(single_xlsx_path)
                zf.writestr(single_xlsx_path, s_bytes)
                total_payload_bytes += len(s_bytes)

            if include_manifest and wb is not None and wb_rekap is not None:
                xl_buf = io.BytesIO()
                wb.save(xl_buf)
                wb.close()
                zf.writestr("manifest_export.xlsx", xl_buf.getvalue())

                rekap_buf = io.BytesIO()
                wb_rekap.save(rekap_buf)
                wb_rekap.close()
                zf.writestr("Rekap_Gabungan_Sertifikasi.xlsx", rekap_buf.getvalue())

        return buf.getvalue(), len(items), pdf_count
    finally:
        db.close()


def build_pelatihan_bulk_zip(
    ids: Optional[List[int]] = None,
    folder_mode: str = "flat",
    include_manifest: bool = True,
    viewer_id_pegawai: Optional[int] = None,
) -> Tuple[bytes, int, int]:
    """Mengemas bukti PDF pelatihan terpilih via `read_dokumen_batch` + `Workbook(write_only=True)` + sanitasi sel formula."""
    import io
    import zipfile
    from openpyxl import Workbook
    from sqlalchemy.orm import joinedload
    from models import Pelatihan, Pegawai
    from services.dokumen_service import read_dokumen_batch
    from services.export_security import (
        MAX_BULK_ZIP_BYTES,
        MAX_BULK_ZIP_ITEMS,
        sanitize_spreadsheet_row,
    )
    from services.nid_utils import format_email_display, format_nid_display, is_synthetic_nid
    from services.pdf_storage_service import build_download_filename, _clean_filename_part
    from services.import_service import CERT_MANAGER_17_HEADERS, TEMPLATE_HEADERS, OPTIONAL_HEADERS

    db = _session()
    try:
        q = (
            db.query(Pelatihan)
            .join(Pegawai, Pelatihan.id_pegawai == Pegawai.id_pegawai)
            .options(joinedload(Pelatihan.pegawai).joinedload(Pegawai.jabatan))
            .filter(Pegawai.deleted_at.is_(None), Pelatihan.deleted_at.is_(None))
        )
        if viewer_id_pegawai is not None:
            q = q.filter(Pelatihan.id_pegawai == int(viewer_id_pegawai))
        if ids:
            clean_ids = [int(i) for i in ids if str(i).isdigit() or isinstance(i, int)]
            if len(clean_ids) > MAX_BULK_ZIP_ITEMS:
                raise HTTPException(
                    status_code=400,
                    detail=f"Maksimal {MAX_BULK_ZIP_ITEMS} pelatihan per paket ZIP.",
                )
            if clean_ids:
                q = q.filter(Pelatihan.id_pelatihan.in_(clean_ids))
        items = q.order_by(Pelatihan.id_pelatihan.asc()).limit(MAX_BULK_ZIP_ITEMS + 1).all()
        if len(items) > MAX_BULK_ZIP_ITEMS:
            raise HTTPException(
                status_code=400,
                detail=f"Jumlah pelatihan ({len(items)}+) melebihi batas maksimal {MAX_BULK_ZIP_ITEMS} item per paket ZIP.",
            )

        docs_by_id = read_dokumen_batch(db, [p.id_dokumen for p in items if p.id_dokumen])

        buf = io.BytesIO()
        used_paths = set()
        pdf_count = 0
        total_payload_bytes = 0
        full_import_headers = list(TEMPLATE_HEADERS) + list(OPTIONAL_HEADERS)

        wb = Workbook(write_only=True) if include_manifest else None
        ws = wb.create_sheet(title="Manifest_Pelatihan_TDC") if wb is not None else None
        ws_tpl = wb.create_sheet(title="Template_Import_TDC") if wb is not None else None
        if ws is not None:
            ws.append(list(CERT_MANAGER_17_HEADERS))
        if ws_tpl is not None:
            ws_tpl.append(full_import_headers)

        wb_rekap = Workbook(write_only=True) if include_manifest else None
        ws_rekap_tpl = wb_rekap.create_sheet(title="Template_Import_TDC") if wb_rekap is not None else None
        ws_rekap_cm = wb_rekap.create_sheet(title="Manifest_Pelatihan_TDC") if wb_rekap is not None else None
        if ws_rekap_tpl is not None:
            ws_rekap_tpl.append(full_import_headers)
        if ws_rekap_cm is not None:
            ws_rekap_cm.append(list(CERT_MANAGER_17_HEADERS))

        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for idx, p in enumerate(items, start=1):
                peg = p.pegawai
                raw_nid = peg.nid if peg else "NONID"
                nid_disp = format_nid_display(raw_nid, "-")
                nama = peg.nama_lengkap if peg else "Pegawai"
                raw_email = peg.email_korporat if (peg and peg.email_korporat) else ""
                email_disp = format_email_display(raw_email, "-") if raw_email else (
                    "-" if (is_synthetic_nid(raw_nid) or not peg) else f"{raw_nid.lower()}@plnnps.co.id"
                )
                kode_jab = (peg.jabatan.kode_jabatan if (peg and peg.jabatan) else "PLN-STF-01")
                jab = (peg.jabatan.nama_jabatan if (peg and peg.jabatan) else "-")
                unit = peg.unit_kerja if peg else "-"
                base_fname = build_download_filename(raw_nid, nama, p.judul_pelatihan or "Pelatihan")
                plt_no = f"PLT-NONNID-{p.tahun_pelaksanaan}" if is_synthetic_nid(raw_nid) else f"PLT-{raw_nid}-{p.tahun_pelaksanaan}"

                if (folder_mode or "flat").lower() == "ftp_synology":
                    yr_folder = str(p.tahun_pelaksanaan or today_wib().year)
                    sub_folder = _clean_filename_part(p.penyelenggara or "TDC")
                    arc_path = f"Sertifikat Akademi (Diklat & Pelatihan)/{yr_folder}/{sub_folder}/{base_fname}"
                else:
                    arc_path = base_fname

                if arc_path in used_paths:
                    stem, ext = (arc_path[:-4], ".pdf") if arc_path.lower().endswith(".pdf") else (arc_path, ".pdf")
                    arc_path = f"{stem}_{p.tahun_pelaksanaan}_{p.id_pelatihan}{ext}"
                used_paths.add(arc_path)

                has_doc = False
                doc = docs_by_id.get(int(p.id_dokumen)) if p.id_dokumen else None
                if doc and doc.get("bytes"):
                    raw_pdf = doc["bytes"]
                    if total_payload_bytes + len(raw_pdf) > MAX_BULK_ZIP_BYTES:
                        raise HTTPException(
                            status_code=413,
                            detail="Total ukuran paket ZIP Pelatihan melebihi batas maksimal 80 MB.",
                        )
                    zf.writestr(arc_path, raw_pdf)
                    total_payload_bytes += len(raw_pdf)
                    pdf_count += 1
                    has_doc = True

                cm_row = sanitize_spreadsheet_row([
                    idx,
                    p.file_sertifikat_path or base_fname,
                    base_fname,
                    nid_disp,
                    nama,
                    jab,
                    unit,
                    "Pelatihan",
                    p.judul_pelatihan,
                    "-",
                    "-",
                    "-",
                    plt_no,
                    p.tgl_mulai.isoformat() if p.tgl_mulai else "",
                    "NON-EXPIRED",
                    "VALID" if has_doc else "BELUM_ADA_SCAN",
                    p.penyelenggara or "Divisi TDC PT PLN NPS",
                ])
                tpl_row = sanitize_spreadsheet_row([
                    nid_disp,
                    nama,
                    email_disp,
                    kode_jab,
                    "PELATIHAN",
                    "",
                    plt_no,
                    p.judul_pelatihan,
                    p.tahun_pelaksanaan,
                    p.tgl_mulai.isoformat() if p.tgl_mulai else "",
                    "",
                    unit,
                    p.tgl_selesai.isoformat() if p.tgl_selesai else "",
                    p.penyelenggara or "PLN Corporate University",
                    "",
                    "",
                    "",
                    "",
                    "",
                ])
                if ws is not None:
                    ws.append(cm_row)
                if ws_tpl is not None:
                    ws_tpl.append(tpl_row)
                if ws_rekap_tpl is not None:
                    ws_rekap_tpl.append(tpl_row)
                if ws_rekap_cm is not None:
                    ws_rekap_cm.append(cm_row)

                wb_single = Workbook(write_only=True)
                ws_s_tpl = wb_single.create_sheet(title="Template_Import_TDC")
                ws_s_tpl.append(full_import_headers)
                ws_s_tpl.append(tpl_row)
                ws_s_cm = wb_single.create_sheet(title="Manifest_Pelatihan_TDC")
                ws_s_cm.append(list(CERT_MANAGER_17_HEADERS))
                ws_s_cm.append([1] + cm_row[1:])
                s_buf = io.BytesIO()
                wb_single.save(s_buf)
                wb_single.close()
                s_bytes = s_buf.getvalue()
                if total_payload_bytes + len(s_bytes) > MAX_BULK_ZIP_BYTES:
                    raise HTTPException(
                        status_code=413,
                        detail="Total ukuran paket ZIP Pelatihan melebihi batas maksimal 80 MB.",
                    )
                stem_xlsx = base_fname[:-4] if base_fname.lower().endswith(".pdf") else base_fname
                single_xlsx_path = f"Excel_Per_Peserta/{stem_xlsx}.xlsx"
                if single_xlsx_path in used_paths:
                    single_xlsx_path = f"Excel_Per_Peserta/{stem_xlsx}_{p.id_pelatihan}.xlsx"
                used_paths.add(single_xlsx_path)
                zf.writestr(single_xlsx_path, s_bytes)
                total_payload_bytes += len(s_bytes)

            if include_manifest and wb is not None and wb_rekap is not None:
                xl_buf = io.BytesIO()
                wb.save(xl_buf)
                wb.close()
                zf.writestr("manifest_export.xlsx", xl_buf.getvalue())

                rekap_buf = io.BytesIO()
                wb_rekap.save(rekap_buf)
                wb_rekap.close()
                zf.writestr("Rekap_Gabungan_Pelatihan.xlsx", rekap_buf.getvalue())

        return buf.getvalue(), len(items), pdf_count
    finally:
        db.close()
