"""
Service Logika Bisnis Sertifikasi (Masa Berlaku 3/5 Tahun), Arsip History ACID,
Pelatihan Non-Expired, & Agregasi Statistik Dashboard Eksekutif Manajemen
PIC: Ahmad Dafa Salam (Dafa) — Day 2 (Sprint Selasa–Jumat)
Referensi Diagram:
- diagram_aset/mvc_2_sertifikasi_perpanjangan.png
"""

from datetime import date, datetime, timedelta
from typing import Dict, Any, List, Optional
from fastapi import HTTPException, status

from services.file_ingest_service import validate_and_store_single_pdf
# ==============================================================================
# FUNGSI KALKULASI OTOMATIS MASA BERLAKU (3 ATAU 5 TAHUN) & STATUS WARNA
# ==============================================================================
def add_years_safely(d: date, years: int) -> date:
    """Menambahkan sejumlah tahun (3 atau 5 tahun) ke tanggal terbit dengan penanganan tahun kabisat."""
    try:
        return d.replace(year=d.year + years)
    except ValueError:
        # Jika 29 Februari ditambah ke tahun non-kabisat -> 28 Februari
        return d.replace(month=2, day=28, year=d.year + years)


def calculate_expiry_and_status(
    tgl_terbit_str: str,
    masa_berlaku_tahun: int,
    reference_date: Optional[date] = None
) -> Dict[str, Any]:
    """
    Menghitung tgl_expired otomatis berdasarkan masa_berlaku_tahun (3 atau 5 tahun dari Master)
    dan menentukan status warna indikator Dashboard:
    - AKTIF   (Hijau  #16A34A): Sisa masa berlaku > 60 hari
    - WARNING (Kuning #EAB308): Sisa masa berlaku 0 s.d. 60 hari (H-60 & H-30)
    - EXPIRED (Merah  #DC2626): Sisa masa berlaku < 0 hari (sudah lewat tgl_expired)
    """
    try:
        tgl_terbit_dt = datetime.strptime(tgl_terbit_str.strip(), "%Y-%m-%d").date()
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "status": "error",
                "error_code": "INVALID_DATE_FORMAT",
                "message": f"Format tanggal terbit '{tgl_terbit_str}' tidak valid. Gunakan YYYY-MM-DD.",
                "mvc_trace": {
                    "view_origin": "SertifikasiModalView",
                    "controller": "SertifikasiController",
                    "loop_back_view": "SertifikasiModalView"
                }
            }
        )

    today = reference_date or date.today()
    tgl_expired_dt = add_years_safely(tgl_terbit_dt, int(masa_berlaku_tahun))
    sisa_hari = (tgl_expired_dt - today).days

    if sisa_hari < 0:
        status_label = "EXPIRED"
        warna_hex = "#DC2626"  # Merah
    elif sisa_hari <= 60:
        status_label = "WARNING"
        warna_hex = "#EAB308"  # Kuning
    else:
        status_label = "AKTIF"
        warna_hex = "#16A34A"  # Hijau

    return {
        "tgl_terbit": tgl_terbit_dt.isoformat(),
        "tgl_expired": tgl_expired_dt.isoformat(),
        "masa_berlaku_tahun": int(masa_berlaku_tahun),
        "sisa_hari": sisa_hari,
        "status_masa_berlaku": status_label,
        "warna_indikator": warna_hex
    }


def _db_error(exc: Exception, view: str = "SertifikasiModalView") -> HTTPException:
    """
    Error database TIDAK lagi ditelan diam-diam. Dahulu `except Exception: pass` membuat API
    melaporkan sukses padahal data tidak tersimpan (pola "muncul sesaat lalu hilang").
    """
    print(f"[DB] Operasi database gagal: {exc!r}")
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


def get_master_jenis_sertifikasi(id_jenis_sertifikasi: int) -> Dict[str, Any]:
    """
    [Model: MasterSertifikasiModel (master_jenis_sertifikasi)]
    Mengambil Kode Sertifikasi & Masa Berlaku (3 atau 5 Tahun) dari database aktif.
    """
    from config.database import SessionLocal
    from models import MasterJenisSertifikasi
    try:
        db = SessionLocal()
        try:
            m = db.query(MasterJenisSertifikasi).filter(
                MasterJenisSertifikasi.id_jenis_sertifikasi == int(id_jenis_sertifikasi)
            ).first()
            master = m.to_dict() if m else None
        finally:
            db.close()
    except Exception as exc:
        raise _db_error(exc)
    if not master:
        raise _not_found(
            "MASTER_SERTIFIKASI_NOT_FOUND",
            f"Kode Jenis Sertifikasi dengan ID {id_jenis_sertifikasi} tidak ditemukan di Tabel Master.",
            "MasterSertifikasiModel (master_jenis_sertifikasi)",
        )
    return master


def list_master_sertifikasi_options() -> List[Dict[str, Any]]:
    """Daftar master jenis sertifikasi dari database (bukan daftar statis di kode)."""
    from config.database import SessionLocal
    from models import MasterJenisSertifikasi
    try:
        db = SessionLocal()
        try:
            items = db.query(MasterJenisSertifikasi).order_by(MasterJenisSertifikasi.kode_sertifikasi.asc()).all()
            return [m.to_dict() for m in items]
        finally:
            db.close()
    except Exception as exc:
        raise _db_error(exc)


def get_pegawai_by_id(id_pegawai: int) -> Dict[str, Any]:
    """Mengambil data pegawai (NID, Nama Lengkap, Email Korporat) berdasarkan id_pegawai dari database."""
    from config.database import SessionLocal
    from models import Pegawai
    try:
        db = SessionLocal()
        try:
            p = db.query(Pegawai).filter(Pegawai.id_pegawai == int(id_pegawai)).first()
            peg = p.to_dict() if p else None
        finally:
            db.close()
    except Exception as exc:
        raise _db_error(exc)
    if not peg:
        raise _not_found("PEGAWAI_NOT_FOUND", f"Pegawai dengan ID {id_pegawai} tidak ditemukan.", "PegawaiModel (pegawai)")
    return peg


# ==============================================================================
# OPERASI UTAMA SERTIFIKASI BARU & PERPANJANGAN DENGAN ARSIP HISTORY (ACID)
# ==============================================================================
def list_all_sertifikasi(
    filter_id_pegawai: Optional[int] = None,
    filter_status: Optional[str] = None
) -> List[Dict[str, Any]]:
    """
    Mengambil daftar sertifikasi aktif beserta kalkulasi sisa hari real-time.
    Hasil kosong dikembalikan apa adanya (TIDAK diganti data dummy seperti sebelumnya).
    """
    from config.database import SessionLocal
    from models import Sertifikasi
    rows: List[Dict[str, Any]] = []
    try:
        db = SessionLocal()
        try:
            query = db.query(Sertifikasi)
            if filter_id_pegawai is not None:
                query = query.filter(Sertifikasi.id_pegawai == int(filter_id_pegawai))
            items = query.order_by(Sertifikasi.tgl_expired.asc()).all()
            for item in items:
                d = item.to_dict()
                calc = calculate_expiry_and_status(d["tgl_terbit"], int(d["masa_berlaku_tahun"] or 3))
                d["status_masa_berlaku"] = calc["status_masa_berlaku"]
                d["sisa_hari"] = calc["sisa_hari"]
                d["warna_indikator"] = calc["warna_indikator"]
                if filter_status and d["status_masa_berlaku"].upper() != filter_status.upper():
                    continue
                rows.append(d)
        finally:
            db.close()
    except HTTPException:
        raise
    except Exception as exc:
        raise _db_error(exc, "SertifikasiTableView")
    return rows


def get_sertifikasi_owner_id(id_sertifikasi: int) -> Optional[int]:
    """id_pegawai pemilik sertifikat (untuk cek akses Viewer)."""
    from config.database import SessionLocal
    from models import Sertifikasi
    try:
        db = SessionLocal()
        try:
            s = db.query(Sertifikasi.id_pegawai).filter(Sertifikasi.id_sertifikasi == int(id_sertifikasi)).first()
            return int(s[0]) if s else None
        finally:
            db.close()
    except Exception as exc:
        raise _db_error(exc)


def get_pelatihan_owner_id(id_pelatihan: int) -> Optional[int]:
    """id_pegawai pemilik data pelatihan (untuk cek akses Viewer)."""
    from config.database import SessionLocal
    from models import Pelatihan
    try:
        db = SessionLocal()
        try:
            p = db.query(Pelatihan.id_pegawai).filter(Pelatihan.id_pelatihan == int(id_pelatihan)).first()
            return int(p[0]) if p else None
        finally:
            db.close()
    except Exception as exc:
        raise _db_error(exc)


def create_new_sertifikasi(
    id_pegawai: int,
    id_jenis_sertifikasi: int,
    nomor_sertifikat: str,
    judul_sertifikasi: str,
    tahun_sertifikasi: int,
    tgl_terbit: str,
    original_pdf_filename: str = "sertifikat_upload.pdf",
    pdf_bytes: Optional[bytes] = None
) -> Dict[str, Any]:
    """
    Menambahkan sertifikasi baru:
    1. Ambil durasi 3 atau 5 tahun dari MasterSertifikasiModel (master_jenis_sertifikasi).
    2. Hitung otomatis tgl_expired & status warna (Hijau/Kuning/Merah).
    3. Auto-rename PDF ke format standar melalui FileIngestService.
    4. Simpan ke SertifikasiModel (sertifikasi). Jika gagal tersimpan, API mengembalikan error (bukan sukses palsu).
    """
    pegawai = get_pegawai_by_id(id_pegawai)
    master = get_master_jenis_sertifikasi(id_jenis_sertifikasi)

    calc = calculate_expiry_and_status(tgl_terbit, int(master["masa_berlaku_tahun"]))
    pdf_info = validate_and_store_single_pdf(
        original_filename=original_pdf_filename,
        file_bytes=pdf_bytes,
        nid=pegawai["nid"],
        nama_pegawai=pegawai["nama_lengkap"],
        kode_sertifikasi=master["kode_sertifikasi"],
        tahun=tahun_sertifikasi
    )

    judul_final = (judul_sertifikasi or "").strip() or master["nama_sertifikasi"]

    from config.database import SessionLocal
    from models import Sertifikasi
    from sqlalchemy import func
    try:
        db = SessionLocal()
        try:
            existing_db = db.query(Sertifikasi).filter(
                Sertifikasi.id_pegawai == int(id_pegawai),
                func.lower(Sertifikasi.judul_sertifikasi) == judul_final.strip().lower(),
                Sertifikasi.tahun_sertifikasi == int(tahun_sertifikasi)
            ).first()
            if existing_db:
                # Perilaku lama dipertahankan: kombinasi [Pegawai + Judul + Tahun] yang sama memperbarui data tersebut.
                existing_db.nomor_sertifikat = nomor_sertifikat.strip()
                existing_db.id_jenis_sertifikasi = int(id_jenis_sertifikasi)
                existing_db.tgl_terbit = datetime.strptime(calc["tgl_terbit"], "%Y-%m-%d").date()
                existing_db.tgl_expired = datetime.strptime(calc["tgl_expired"], "%Y-%m-%d").date()
                existing_db.status_masa_berlaku = calc["status_masa_berlaku"]
                if pdf_info.get("file_pdf_path") and not (existing_db.file_pdf_path or "").startswith("/api/"):
                    existing_db.file_pdf_path = pdf_info["file_pdf_path"]
                db.commit()
                db.refresh(existing_db)
                new_id = existing_db.id_sertifikasi
            else:
                sert_db = Sertifikasi(
                    id_pegawai=int(id_pegawai),
                    id_jenis_sertifikasi=int(id_jenis_sertifikasi),
                    nomor_sertifikat=nomor_sertifikat.strip(),
                    judul_sertifikasi=judul_final,
                    tahun_sertifikasi=int(tahun_sertifikasi),
                    tgl_terbit=datetime.strptime(calc["tgl_terbit"], "%Y-%m-%d").date(),
                    tgl_expired=datetime.strptime(calc["tgl_expired"], "%Y-%m-%d").date(),
                    status_masa_berlaku=calc["status_masa_berlaku"],
                    file_pdf_path=pdf_info["file_pdf_path"]
                )
                db.add(sert_db)
                db.commit()
                db.refresh(sert_db)
                new_id = sert_db.id_sertifikasi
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
        "id_jenis_sertifikasi": int(id_jenis_sertifikasi),
        "kode_sertifikasi": master["kode_sertifikasi"],
        "masa_berlaku_tahun": int(master["masa_berlaku_tahun"]),
        "nomor_sertifikat": nomor_sertifikat.strip(),
        "judul_sertifikasi": judul_final,
        "tahun_sertifikasi": int(tahun_sertifikasi),
        "tgl_terbit": calc["tgl_terbit"],
        "tgl_expired": calc["tgl_expired"],
        "sisa_hari": calc["sisa_hari"],
        "status_masa_berlaku": calc["status_masa_berlaku"],
        "warna_indikator": calc["warna_indikator"],
        "file_pdf_path": pdf_info["file_pdf_path"],
        "standardized_pdf_name": pdf_info["standardized_filename"]
    }


def renew_existing_sertifikasi(
    id_sertifikasi: int,
    nomor_sertifikat_baru: str,
    tahun_sertifikasi_baru: int,
    tgl_terbit_baru: str,
    archived_by_user_id: int,
    original_pdf_filename: str = "sertifikat_perpanjangan.pdf",
    pdf_bytes: Optional[bytes] = None
) -> Dict[str, Any]:
    """
    [Transaksi ACID Perpanjangan Sertifikasi — Diagram MVC 2]
    Sertifikat DICARI DI DATABASE (dahulu dicari di list memori sehingga sertifikat hasil import
    atau dari instance serverless lain selalu 404). Dalam SATU transaksi:
    1. Kunci baris sertifikat lama (SELECT ... FOR UPDATE di PostgreSQL).
    2. INSERT salinan data lama (beserta file_pdf_path lamanya) ke `riwayat_sertifikasi`.
    3. Hitung tgl_expired baru (+3/+5 tahun dari Master) dan UPDATE baris `sertifikasi`.
    4. COMMIT — atau ROLLBACK seluruhnya bila ada langkah yang gagal (data lama tidak pernah hilang).
    """
    from config.database import SessionLocal
    from models import Sertifikasi, RiwayatSertifikasi

    try:
        db = SessionLocal()
    except Exception as exc:
        raise _db_error(exc)

    try:
        q = db.query(Sertifikasi).filter(Sertifikasi.id_sertifikasi == int(id_sertifikasi))
        if db.bind is not None and db.bind.dialect.name == "postgresql":
            q = q.with_for_update()
        sert_db = q.first()
        if not sert_db:
            raise _not_found(
                "SERTIFIKASI_NOT_FOUND",
                f"Data sertifikasi dengan ID {id_sertifikasi} tidak ditemukan.",
                "SertifikasiModel (sertifikasi)",
            )

        master = sert_db.master_jenis.to_dict() if sert_db.master_jenis else get_master_jenis_sertifikasi(sert_db.id_jenis_sertifikasi)
        calc_baru = calculate_expiry_and_status(tgl_terbit_baru, int(master["masa_berlaku_tahun"]))
        peg = sert_db.pegawai

        pdf_baru_info = validate_and_store_single_pdf(
            original_filename=original_pdf_filename,
            file_bytes=pdf_bytes,
            nid=peg.nid if peg else "",
            nama_pegawai=peg.nama_lengkap if peg else "",
            kode_sertifikasi=master["kode_sertifikasi"],
            tahun=tahun_sertifikasi_baru
        )

        # Step A: Arsipkan periode lama (data lama TETAP STAY)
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
            archived_by_user=archived_by_user_id
        )
        db.add(riwayat_db)
        db.flush()  # mendapatkan id_riwayat di dalam transaksi yang sama

        # Step A2: Arsipkan juga BERKAS scan PDF lama (dokumen_sertifikasi -> dokumen_riwayat) secara atomik,
        # sehingga upload PDF periode baru tidak pernah menimpa scan lama.
        from sqlalchemy import text as _sql
        archived_pdf = db.execute(_sql("""
            INSERT INTO dokumen_riwayat (id_riwayat, file_name, mime_type, file_base64, file_size, uploaded_at)
            SELECT :rid, file_name, mime_type, file_base64, file_size, uploaded_at
            FROM dokumen_sertifikasi WHERE id_sertifikasi = :sid
        """), {"rid": riwayat_db.id_riwayat, "sid": sert_db.id_sertifikasi}).rowcount
        if archived_pdf:
            riwayat_db.file_pdf_lama_path = f"/api/riwayat/{riwayat_db.id_riwayat}/download-pdf"
            db.execute(_sql("DELETE FROM dokumen_sertifikasi WHERE id_sertifikasi = :sid"), {"sid": sert_db.id_sertifikasi})

        # Step B: Perbarui sertifikasi ke periode baru
        sert_db.nomor_sertifikat = nomor_sertifikat_baru.strip()
        sert_db.tahun_sertifikasi = int(tahun_sertifikasi_baru)
        sert_db.tgl_terbit = datetime.strptime(calc_baru["tgl_terbit"], "%Y-%m-%d").date()
        sert_db.tgl_expired = datetime.strptime(calc_baru["tgl_expired"], "%Y-%m-%d").date()
        sert_db.status_masa_berlaku = calc_baru["status_masa_berlaku"]
        # Scan PDF lama sudah diarsipkan di riwayat. Periode baru belum punya scan sampai PDF baru diunggah
        # (dahulu diisi path placeholder sehingga tampak "ada PDF" padahal belum).
        sert_db.file_pdf_path = pdf_baru_info["file_pdf_path"] if pdf_bytes is not None else None
        db.commit()
        db.refresh(riwayat_db)
        db.refresh(sert_db)

        archived_entry = riwayat_db.to_dict()
        archived_entry.update({
            "nid": peg.nid if peg else None,
            "nama_lengkap": peg.nama_lengkap if peg else None,
            "kode_sertifikasi": master["kode_sertifikasi"],
        })
        updated = sert_db.to_dict()
        updated.update({
            "sisa_hari": calc_baru["sisa_hari"],
            "status_masa_berlaku": calc_baru["status_masa_berlaku"],
            "warna_indikator": calc_baru["warna_indikator"],
        })
        return {"updated_sertifikasi": updated, "archived_history": archived_entry}
    except HTTPException:
        db.rollback()
        raise
    except Exception as exc:
        db.rollback()
        raise _db_error(exc)
    finally:
        db.close()


def list_riwayat_by_sertifikasi(id_sertifikasi: int) -> List[Dict[str, Any]]:
    """
    [Model: RiwayatSertifikasiModel (riwayat_sertifikasi)]
    Seluruh riwayat periode lama untuk 1 sertifikasi pegawai, terbaru di atas.
    """
    from config.database import SessionLocal
    from models import RiwayatSertifikasi, Pegawai, MasterJenisSertifikasi
    try:
        db = SessionLocal()
        try:
            rows = (
                db.query(RiwayatSertifikasi, Pegawai, MasterJenisSertifikasi)
                .join(Pegawai, RiwayatSertifikasi.id_pegawai == Pegawai.id_pegawai)
                .outerjoin(MasterJenisSertifikasi, RiwayatSertifikasi.id_jenis_sertifikasi == MasterJenisSertifikasi.id_jenis_sertifikasi)
                .filter(RiwayatSertifikasi.id_sertifikasi_asal == int(id_sertifikasi))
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


# ==============================================================================
# OPERASI PELATIHAN BIASA (NON-EXPIRED SESUAI ARAHAN MAS RISANTO)
# ==============================================================================
def create_new_pelatihan(
    id_pegawai: int,
    judul_pelatihan: str,
    penyelenggara: str,
    tahun_pelaksanaan: int,
    tgl_mulai: Optional[str] = None,
    tgl_selesai: Optional[str] = None
) -> Dict[str, Any]:
    """
    Menyimpan data Pelatihan biasa.
    Aturan Mas Risanto: Pelatihan biasa TIDAK memiliki masa kadaluarsa (is_non_expired = 1).
    """
    pegawai = get_pegawai_by_id(id_pegawai)
    judul_clean = (judul_pelatihan or "").strip()
    if not judul_clean:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "status": "error",
                "message": "Judul pelatihan wajib diisi!",
                "mvc_trace": {"loop_back_view": "PelatihanModalView"}
            }
        )
    try:
        tgl_m = datetime.strptime(tgl_mulai, "%Y-%m-%d").date() if tgl_mulai else None
        tgl_s = datetime.strptime(tgl_selesai, "%Y-%m-%d").date() if tgl_selesai else None
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"status": "error", "error_code": "INVALID_DATE_FORMAT",
                    "message": "Format tanggal pelatihan tidak valid. Gunakan YYYY-MM-DD.",
                    "mvc_trace": {"loop_back_view": "PelatihanModalView"}}
        )

    from config.database import SessionLocal
    from models import Pelatihan
    try:
        db = SessionLocal()
        try:
            pel_db = Pelatihan(
                id_pegawai=int(id_pegawai),
                judul_pelatihan=judul_clean,
                penyelenggara=penyelenggara,
                tahun_pelaksanaan=int(tahun_pelaksanaan),
                tgl_mulai=tgl_m,
                tgl_selesai=tgl_s,
                is_non_expired=1
            )
            db.add(pel_db)
            db.commit()
            db.refresh(pel_db)
            new_id = pel_db.id_pelatihan
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()
    except Exception as exc:
        from sqlalchemy.exc import IntegrityError
        if isinstance(exc, IntegrityError):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={"status": "error", "error_code": "DUPLICATE_PELATIHAN",
                        "message": f"Pelatihan '{judul_clean}' tahun {tahun_pelaksanaan} untuk pegawai ini sudah tercatat.",
                        "mvc_trace": {"loop_back_view": "PelatihanModalView"}}
            )
        raise _db_error(exc, "PelatihanModalView")

    return {
        "id_pelatihan": new_id,
        "id_pegawai": int(id_pegawai),
        "nid": pegawai["nid"],
        "nama_lengkap": pegawai["nama_lengkap"],
        "judul_pelatihan": judul_clean,
        "penyelenggara": penyelenggara,
        "tahun_pelaksanaan": int(tahun_pelaksanaan),
        "tgl_mulai": tgl_mulai,
        "tgl_selesai": tgl_selesai,
        "is_non_expired": 1,
        "masa_berlaku_label": "NON-EXPIRED (Pelatihan Tanpa Masa Kadaluarsa)"
    }


# ==============================================================================
# AGREGASI STATISTIK DASHBOARD EKSEKUTIF MANAJEMEN (BAR & OVAL/DONUT CHART)
# ==============================================================================
def get_executive_dashboard_summary(tahun: Optional[int] = None) -> Dict[str, Any]:
    """
    [Diagram MVC 4A — Dashboard Eksekutif Aktor Manajemen]
    Menghitung jumlah & persentase sertifikat berdasarkan 3 status warna baku:
    - Hijau  (#16A34A): AKTIF
    - Kuning (#EAB308): WARNING (Mendekati Expired H-60 / H-30)
    - Merah  (#DC2626): EXPIRED (Mati)
    """
    all_certs = list_all_sertifikasi()
    if tahun is not None:
        # Filter berdasarkan tahun terbit atau tahun berjalan jika diminta spesifik
        filtered = [
            c for c in all_certs
            if int(c["tahun_sertifikasi"]) <= int(tahun)
        ]
    else:
        filtered = all_certs

    total = len(filtered)
    counts = {"AKTIF": 0, "WARNING": 0, "EXPIRED": 0}
    for c in filtered:
        st = c["status_masa_berlaku"]
        counts[st] = counts.get(st, 0) + 1

    if total > 0:
        percentages = {
            "AKTIF": round((counts["AKTIF"] / total) * 100, 1),
            "WARNING": round((counts["WARNING"] / total) * 100, 1),
            "EXPIRED": round((counts["EXPIRED"] / total) * 100, 1),
        }
    else:
        percentages = {"AKTIF": 0.0, "WARNING": 0.0, "EXPIRED": 0.0}

    return {
        "tahun": tahun or date.today().year,
        "total_sertifikasi": total,
        "chart_types_recommended": ["BAR_CHART", "OVAL_DONUT_CHART"],
        "status_counts": counts,
        "status_percentages": percentages,
        "warna_standar": {
            "AKTIF": "#16A34A",    # Hijau
            "WARNING": "#EAB308",  # Kuning
            "EXPIRED": "#DC2626"   # Merah
        },
        "manajemen_ui_config": {
            "hide_detail_table_by_default": True,
            "toggle_button_label": "Lihat Detail"
        },
        "detail_rows": filtered
    }




# ==============================================================================
# 6. OPERASI HAPUS DATA (ADMIN TDC)
# ==============================================================================
def delete_sertifikasi(id_sertifikasi: int) -> bool:
    """Menghapus sertifikasi beserta riwayatnya. Mengembalikan False jika ID tidak ditemukan."""
    from config.database import SessionLocal
    from models import Sertifikasi, RiwayatSertifikasi
    try:
        db = SessionLocal()
        try:
            item = db.query(Sertifikasi).filter(Sertifikasi.id_sertifikasi == int(id_sertifikasi)).first()
            if not item:
                return False
            db.query(RiwayatSertifikasi).filter(RiwayatSertifikasi.id_sertifikasi_asal == int(id_sertifikasi)).delete()
            db.delete(item)
            db.commit()
            return True
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()
    except Exception as exc:
        raise _db_error(exc, "SertifikasiTableView")


def delete_sertifikasi_bulk(ids: List[int]) -> int:
    """Menghapus banyak data sertifikasi sekaligus berdasarkan daftar ID."""
    return sum(1 for id_val in ids if delete_sertifikasi(id_val))


def delete_pelatihan(id_pelatihan: int) -> bool:
    """Menghapus data pelatihan. Mengembalikan False jika ID tidak ditemukan."""
    from config.database import SessionLocal
    from models import Pelatihan
    try:
        db = SessionLocal()
        try:
            item = db.query(Pelatihan).filter(Pelatihan.id_pelatihan == int(id_pelatihan)).first()
            if not item:
                return False
            db.delete(item)
            db.commit()
            return True
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()
    except Exception as exc:
        raise _db_error(exc, "PelatihanTableView")


def delete_pelatihan_bulk(ids: List[int]) -> int:
    """Menghapus banyak data pelatihan sekaligus."""
    return sum(1 for id_val in ids if delete_pelatihan(id_val))


def update_sertifikasi_pdf_path(id_sertifikasi: int, file_pdf_path: str) -> bool:
    """Memperbarui path file PDF pada data sertifikasi."""
    from config.database import SessionLocal
    from models import Sertifikasi
    try:
        db = SessionLocal()
        try:
            item = db.query(Sertifikasi).filter(Sertifikasi.id_sertifikasi == int(id_sertifikasi)).first()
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
    """Memperbarui path file PDF bukti pelatihan (sebelumnya tidak pernah diperbarui sehingga PDF 'hilang' setelah refresh)."""
    from config.database import SessionLocal
    from models import Pelatihan
    try:
        db = SessionLocal()
        try:
            item = db.query(Pelatihan).filter(Pelatihan.id_pelatihan == int(id_pelatihan)).first()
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
    from config.database import SessionLocal
    from models import Sertifikasi, Pelatihan
    from services.pdf_storage_service import build_download_filename
    db = SessionLocal()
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


def get_riwayat_pdf(id_riwayat: int) -> Optional[Dict[str, Any]]:
    """Mengambil berkas scan PDF periode lama dari tabel dokumen_riwayat beserta pemiliknya."""
    import base64
    from sqlalchemy import text as _sql
    from config.database import SessionLocal
    from models import RiwayatSertifikasi
    from services.pdf_storage_service import build_download_filename
    try:
        db = SessionLocal()
        try:
            r = db.query(RiwayatSertifikasi).filter(RiwayatSertifikasi.id_riwayat == int(id_riwayat)).first()
            if not r:
                return None
            row = db.execute(_sql("SELECT file_name, mime_type, file_base64 FROM dokumen_riwayat WHERE id_riwayat = :rid"),
                             {"rid": int(id_riwayat)}).fetchone()
            peg = r.sertifikasi_asal.pegawai if r.sertifikasi_asal else None
            name = build_download_filename(peg.nid, peg.nama_lengkap, r.judul_sertifikasi_lama) if peg else (row[0] if row else None)
            return {
                "id_pegawai": r.id_pegawai,
                "file_name": name,
                "mime_type": (row[1] if row else None) or "application/pdf",
                "bytes": base64.b64decode(row[2]) if row else None,
            }
        finally:
            db.close()
    except Exception as exc:
        raise _db_error(exc, "RiwayatModalView")
