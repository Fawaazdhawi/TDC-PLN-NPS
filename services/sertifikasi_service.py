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

from services.auth_service import get_mysql_connection
from services.file_ingest_service import validate_and_store_single_pdf
# DATA MASTER & TRANSAKSI CADANGAN (SINKRON DENGAN database_schema.sql)
# Memastikan aplikasi berjalan 100% baik dengan MySQL aktif maupun saat pengembangan lokal
# ==============================================================================
FALLBACK_MASTER_SERTIFIKASI: Dict[int, Dict[str, Any]] = {
    1: {
        "id_jenis_sertifikasi": 1,
        "kode_sertifikasi": "SKT-KIT-01",
        "nama_sertifikasi": "Sertifikasi Kompetensi Pemeliharaan Turbin Uap Level 3",
        "masa_berlaku_tahun": 3,
        "lembaga_penerbit": "DJK Kementerian ESDM",
        "kategori_bidang": "Pembangkitan"
    },
    2: {
        "id_jenis_sertifikasi": 2,
        "kode_sertifikasi": "SKT-KIT-02",
        "nama_sertifikasi": "Sertifikasi Kompetensi Pengoperasian Generator Pembangkit",
        "masa_berlaku_tahun": 3,
        "lembaga_penerbit": "LSP PLN",
        "kategori_bidang": "Pembangkitan"
    },
    3: {
        "id_jenis_sertifikasi": 3,
        "kode_sertifikasi": "AK3-UMUM-05",
        "nama_sertifikasi": "Ahli K3 Umum & Keselamatan Ketenagalistrikan",
        "masa_berlaku_tahun": 5,
        "lembaga_penerbit": "Kemnaker RI",
        "kategori_bidang": "K3 & Keselamatan"
    },
    4: {
        "id_jenis_sertifikasi": 4,
        "kode_sertifikasi": "SKK-KON-05",
        "nama_sertifikasi": "Sertifikat Kompetensi Kerja Konstruksi Ketenagalistrikan",
        "masa_berlaku_tahun": 5,
        "lembaga_penerbit": "LPJK / BNSP",
        "kategori_bidang": "Konstruksi"
    }
}

FALLBACK_PEGAWAI_MAP: Dict[int, Dict[str, Any]] = {
    1: {"id_pegawai": 1, "nid": "8810001A", "nama_lengkap": "Bambang Wicaksono", "email_korporat": "bambang.wicaksono@plnnusantarapower.co.id", "unit_kerja": "Divisi TDC Pusat"},
    2: {"id_pegawai": 2, "nid": "9210002B", "nama_lengkap": "Sekar Ayu Ningrum", "email_korporat": "sekar.ayu@plnnusantarapower.co.id", "unit_kerja": "Divisi TDC Pusat"},
    3: {"id_pegawai": 3, "nid": "8510003C", "nama_lengkap": "Hendra Kusuma (Manajemen)", "email_korporat": "hendra.kusuma@plnnusantarapower.co.id", "unit_kerja": "Manajemen TDC"},
    4: {"id_pegawai": 4, "nid": "9510004D", "nama_lengkap": "Budi Santoso", "email_korporat": "budi.santoso@plnnusantarapower.co.id", "unit_kerja": "Unit Pembangkitan Gresik"},
    5: {"id_pegawai": 5, "nid": "9924001A", "nama_lengkap": "Ahmad Dafa Salam", "email_korporat": "ahmaddafa1017@gmail.com", "unit_kerja": "Divisi TDC Pusat"},
    6: {"id_pegawai": 6, "nid": "9924002B", "nama_lengkap": "Muhammad Fawwaz Dhawi", "email_korporat": "fawaazdhawi@gmail.com", "unit_kerja": "Divisi TDC Pusat"},
    7: {"id_pegawai": 7, "nid": "9924003C", "nama_lengkap": "Theo Kawalisa Pinem", "email_korporat": "nanomushinkakaopage@gmail.com", "unit_kerja": "Divisi TDC Pusat"},
}

# State memori cadangan untuk pengujian lokal tanpa MySQL daemon
FALLBACK_SERTIFIKASI_LIST: List[Dict[str, Any]] = [
    {
        "id_sertifikasi": 1,
        "id_pegawai": 4,
        "nid": "9510004D",
        "nama_lengkap": "Budi Santoso",
        "email_korporat": "budi.santoso@plnnusantarapower.co.id",
        "id_jenis_sertifikasi": 1,
        "kode_sertifikasi": "SKT-KIT-01",
        "masa_berlaku_tahun": 3,
        "nomor_sertifikat": "No. 088/DJK-TURBIN/2023",
        "judul_sertifikasi": "Sertifikasi Kompetensi Pemeliharaan Turbin Uap Level 3",
        "tahun_sertifikasi": 2023,
        "tgl_terbit": "2023-11-15",
        "tgl_expired": "2026-11-15",
        "status_masa_berlaku": "WARNING",
        "file_pdf_path": "storage/sertifikat/9510004D_Budi_Santoso_SKT-KIT-01_2023.pdf"
    },
    {
        "id_sertifikasi": 2,
        "id_pegawai": 4,
        "nid": "9510004D",
        "nama_lengkap": "Budi Santoso",
        "email_korporat": "budi.santoso@plnnusantarapower.co.id",
        "id_jenis_sertifikasi": 3,
        "kode_sertifikasi": "AK3-UMUM-05",
        "masa_berlaku_tahun": 5,
        "nomor_sertifikat": "No. 512/AK3-KEMNAKER/2025",
        "judul_sertifikasi": "Ahli K3 Umum & Keselamatan Ketenagalistrikan",
        "tahun_sertifikasi": 2025,
        "tgl_terbit": "2025-01-10",
        "tgl_expired": "2030-01-10",
        "status_masa_berlaku": "AKTIF",
        "file_pdf_path": "storage/sertifikat/9510004D_Budi_Santoso_AK3-UMUM-05_2025.pdf"
    },
    {
        "id_sertifikasi": 3,
        "id_pegawai": 2,
        "nid": "9210002B",
        "nama_lengkap": "Sekar Ayu Ningrum",
        "email_korporat": "sekar.ayu@plnnusantarapower.co.id",
        "id_jenis_sertifikasi": 2,
        "kode_sertifikasi": "SKT-KIT-02",
        "masa_berlaku_tahun": 3,
        "nomor_sertifikat": "No. 019/LSP-GEN/2022",
        "judul_sertifikasi": "Sertifikasi Kompetensi Pengoperasian Generator Pembangkit",
        "tahun_sertifikasi": 2022,
        "tgl_terbit": "2022-05-01",
        "tgl_expired": "2025-05-01",
        "status_masa_berlaku": "EXPIRED",
        "file_pdf_path": "storage/sertifikat/9210002B_Sekar_Ayu_Ningrum_SKT-KIT-02_2022.pdf"
    },
    {
        "id_sertifikasi": 4,
        "id_pegawai": 5,
        "nid": "9924001A",
        "nama_lengkap": "Ahmad Dafa Salam",
        "email_korporat": "ahmaddafa1017@gmail.com",
        "id_jenis_sertifikasi": 1,
        "kode_sertifikasi": "SKT-KIT-01",
        "masa_berlaku_tahun": 3,
        "nomor_sertifikat": "No. 772/DJK-LISTRIK/2023",
        "judul_sertifikasi": "Sertifikasi Pemeliharaan Sistem & K3 Kelistrikan",
        "tahun_sertifikasi": 2023,
        "tgl_terbit": (date.today() - timedelta(days=3*365-5)).strftime("%Y-%m-%d"),
        "tgl_expired": (date.today() + timedelta(days=5)).strftime("%Y-%m-%d"),
        "status_masa_berlaku": "WARNING",
        "file_pdf_path": "storage/sertifikat/9924001A_Ahmad_Dafa_Salam_SKT-KIT-01_2023.pdf"
    },
    {
        "id_sertifikasi": 5,
        "id_pegawai": 6,
        "nid": "9924002B",
        "nama_lengkap": "Muhammad Fawwaz Dhawi",
        "email_korporat": "fawaazdhawi@gmail.com",
        "id_jenis_sertifikasi": 1,
        "kode_sertifikasi": "SKT-KIT-02",
        "masa_berlaku_tahun": 3,
        "nomor_sertifikat": "No. 883/DJK-LISTRIK/2023",
        "judul_sertifikasi": "Sertifikasi Frontend UI/UX & Web Developer Sistem Pembangkit",
        "tahun_sertifikasi": 2023,
        "tgl_terbit": (date.today() - timedelta(days=3*365-5)).strftime("%Y-%m-%d"),
        "tgl_expired": (date.today() + timedelta(days=5)).strftime("%Y-%m-%d"),
        "status_masa_berlaku": "WARNING",
        "file_pdf_path": "storage/sertifikat/9924002B_Muhammad_Fawwaz_Dhawi_SKT-KIT-02_2023.pdf"
    },
    {
        "id_sertifikasi": 6,
        "id_pegawai": 7,
        "nid": "9924003C",
        "nama_lengkap": "Theo Kawalisa Pinem",
        "email_korporat": "nanomushinkakaopage@gmail.com",
        "id_jenis_sertifikasi": 1,
        "kode_sertifikasi": "SKT-KIT-03",
        "masa_berlaku_tahun": 3,
        "nomor_sertifikat": "No. 914/DJK-LISTRIK/2023",
        "judul_sertifikasi": "Sertifikasi Database Administrator & MySQL Enterprise Ketenagalistrikan",
        "tahun_sertifikasi": 2023,
        "tgl_terbit": (date.today() - timedelta(days=3*365-14)).strftime("%Y-%m-%d"),
        "tgl_expired": (date.today() + timedelta(days=14)).strftime("%Y-%m-%d"),
        "status_masa_berlaku": "WARNING",
        "file_pdf_path": "storage/sertifikat/9924003C_Theo_Kawalisa_Pinem_SKT-KIT-03_2023.pdf"
    }
]

FALLBACK_RIWAYAT_LIST: List[Dict[str, Any]] = []

FALLBACK_PELATIHAN_LIST: List[Dict[str, Any]] = [
    {
        "id_pelatihan": 1,
        "id_pegawai": 4,
        "nid": "9510004D",
        "nama_lengkap": "Budi Santoso",
        "judul_pelatihan": "Workshop Manajemen Risiko Operasional Pembangkit",
        "penyelenggara": "PLN Corporate University",
        "tahun_pelaksanaan": 2025,
        "tgl_mulai": "2025-08-10",
        "tgl_selesai": "2025-08-12",
        "file_sertifikat_path": None,
        "is_non_expired": 1
    }
]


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


def get_master_jenis_sertifikasi(id_jenis_sertifikasi: int) -> Dict[str, Any]:
    """
    [Model: MasterSertifikasiModel (master_jenis_sertifikasi)]
    Mengambil Kode Sertifikasi & Masa Berlaku (3 atau 5 Tahun) dari database.
    """
    try:
        from config.database import SessionLocal
        from models import MasterJenisSertifikasi
        db = SessionLocal()
        try:
            m = db.query(MasterJenisSertifikasi).filter(MasterJenisSertifikasi.id_jenis_sertifikasi == int(id_jenis_sertifikasi)).first()
            if m:
                return m.to_dict()
        finally:
            db.close()
    except Exception:
        pass

    try:
        conn = get_mysql_connection()
        with conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT * FROM master_jenis_sertifikasi WHERE id_jenis_sertifikasi = %s LIMIT 1",
                    (id_jenis_sertifikasi,)
                )
                row = cur.fetchone()
                if row:
                    return row
    except Exception:
        pass

    master = FALLBACK_MASTER_SERTIFIKASI.get(int(id_jenis_sertifikasi))
    if not master:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "status": "error",
                "error_code": "MASTER_SERTIFIKASI_NOT_FOUND",
                "message": f"Kode Jenis Sertifikasi dengan ID {id_jenis_sertifikasi} tidak ditemukan di Tabel Master.",
                "mvc_trace": {
                    "view_origin": "SertifikasiModalView",
                    "controller": "SertifikasiController",
                    "model_queried": "MasterSertifikasiModel (master_jenis_sertifikasi)",
                    "loop_back_view": "SertifikasiModalView"
                }
            }
        )
    return master


def get_pegawai_by_id(id_pegawai: int) -> Dict[str, Any]:
    """Mengambil data pegawai (NID, Nama Lengkap, Email Korporat) berdasarkan id_pegawai."""
    try:
        from config.database import SessionLocal
        from models import Pegawai
        db = SessionLocal()
        try:
            p = db.query(Pegawai).filter(Pegawai.id_pegawai == int(id_pegawai)).first()
            if p:
                return p.to_dict()
        finally:
            db.close()
    except Exception:
        pass

    try:
        conn = get_mysql_connection()
        with conn:
            with conn.cursor() as cur:
                cur.execute("SELECT * FROM pegawai WHERE id_pegawai = %s LIMIT 1", (id_pegawai,))
                row = cur.fetchone()
                if row:
                    return row
    except Exception:
        pass

    peg = FALLBACK_PEGAWAI_MAP.get(int(id_pegawai))
    if not peg:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "status": "error",
                "error_code": "PEGAWAI_NOT_FOUND",
                "message": f"Pegawai dengan ID {id_pegawai} tidak ditemukan.",
                "mvc_trace": {
                    "view_origin": "SertifikasiModalView",
                    "controller": "SertifikasiController",
                    "model_queried": "PegawaiModel (pegawai)",
                    "loop_back_view": "SertifikasiModalView"
                }
            }
        )
    return peg


# ==============================================================================
# OPERASI UTAMA SERTIFIKASI BARU & PERPANJANGAN DENGAN ARSIP HISTORY (ACID)
# ==============================================================================
def list_all_sertifikasi(
    filter_id_pegawai: Optional[int] = None,
    filter_status: Optional[str] = None
) -> List[Dict[str, Any]]:
    """Mengambil daftar sertifikasi aktif beserta kalkulasi sisa hari real-time."""
    rows: List[Dict[str, Any]] = []
    try:
        from config.database import SessionLocal
        from models import Sertifikasi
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
            if rows:
                return rows
        finally:
            db.close()
    except Exception:
        pass

    rows = [dict(item) for item in FALLBACK_SERTIFIKASI_LIST]

    enriched: List[Dict[str, Any]] = []
    for r in rows:
        tgl_terbit_str = str(r["tgl_terbit"])
        calc = calculate_expiry_and_status(tgl_terbit_str, int(r["masa_berlaku_tahun"]))
        r["status_masa_berlaku"] = calc["status_masa_berlaku"]
        r["sisa_hari"] = calc["sisa_hari"]
        r["warna_indikator"] = calc["warna_indikator"]

        if filter_id_pegawai is not None and int(r["id_pegawai"]) != int(filter_id_pegawai):
            continue
        if filter_status and r["status_masa_berlaku"].upper() != filter_status.upper():
            continue
        enriched.append(r)

    return enriched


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
    3. Auto-rename PDF ke {NID}_{Nama}_{KodeSertifikasi}_{Tahun}.pdf melalui FileIngestService.
    4. Simpan ke SertifikasiModel (sertifikasi).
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

    # Cek duplikasi [id_pegawai + judul_sertifikasi + tahun_sertifikasi]
    for existing in FALLBACK_SERTIFIKASI_LIST:
        if (
            int(existing["id_pegawai"]) == int(id_pegawai)
            and existing["judul_sertifikasi"].strip().lower() == judul_final.lower()
            and int(existing["tahun_sertifikasi"]) == int(tahun_sertifikasi)
        ):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={
                    "status": "error",
                    "error_code": "DUPLICATE_SERTIFIKASI",
                    "message": (
                        f"Data duplikat terdeteksi! Pegawai {pegawai['nama_lengkap']} ({pegawai['nid']}) "
                        f"sudah memiliki sertifikasi '{judul_final}' pada tahun {tahun_sertifikasi}."
                    ),
                    "mvc_trace": {
                        "view_origin": "SertifikasiModalView",
                        "controller": "SertifikasiController.create",
                        "model_queried": "SertifikasiModel (uq_sertifikasi_anti_duplikat)",
                        "loop_back_view": "SertifikasiModalView"
                    }
                }
            )

    new_id = len(FALLBACK_SERTIFIKASI_LIST) + 1
    try:
        from config.database import SessionLocal
        from models import Sertifikasi
        db = SessionLocal()
        try:
            existing_db = db.query(Sertifikasi).filter(
                Sertifikasi.id_pegawai == int(id_pegawai),
                Sertifikasi.judul_sertifikasi.ilike(judul_final.strip()),
                Sertifikasi.tahun_sertifikasi == int(tahun_sertifikasi)
            ).first()
            if existing_db:
                existing_db.nomor_sertifikat = nomor_sertifikat.strip()
                existing_db.id_jenis_sertifikasi = int(id_jenis_sertifikasi)
                existing_db.tgl_terbit = datetime.strptime(calc["tgl_terbit"], "%Y-%m-%d").date()
                existing_db.tgl_expired = datetime.strptime(calc["tgl_expired"], "%Y-%m-%d").date()
                existing_db.status_masa_berlaku = calc["status_masa_berlaku"]
                if pdf_info.get("file_pdf_path"):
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
        finally:
            db.close()
    except Exception:
        pass

    new_record = {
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
    FALLBACK_SERTIFIKASI_LIST.append(new_record)
    return new_record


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
    [Transaksi ACID Perpanjangan Sertifikasi — Diagram MVC 2 (mvc_2_sertifikasi_perpanjangan.png)]
    Sesuai keputusan Mas Risanto:
    Saat sertifikat diperpanjang, data & file PDF lama TIDAK BOLEH HILANG / TERTIMPA BEGITU SAJA.
    Urutan Transaksi:
    1. Ambil record sertifikat lama dari tabel `sertifikasi`.
    2. INSERT record lama (beserta file_pdf_path lamanya) ke tabel `riwayat_sertifikasi` (History).
    3. Hitung tgl_expired_baru otomatis (+3 atau +5 tahun dari tabel Master) & simpan PDF baru via FileIngestService.
    4. UPDATE record di tabel `sertifikasi` menjadi data periode terbaru.
    """
    target_record = None
    for item in FALLBACK_SERTIFIKASI_LIST:
        if int(item["id_sertifikasi"]) == int(id_sertifikasi):
            target_record = item
            break

    if not target_record:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "status": "error",
                "error_code": "SERTIFIKASI_NOT_FOUND",
                "message": f"Data sertifikasi dengan ID {id_sertifikasi} tidak ditemukan.",
                "mvc_trace": {
                    "view_origin": "SertifikasiModalView",
                    "controller": "SertifikasiController.renew",
                    "model_queried": "SertifikasiModel (sertifikasi)",
                    "loop_back_view": "SertifikasiModalView"
                }
            }
        )

    master = get_master_jenis_sertifikasi(int(target_record["id_jenis_sertifikasi"]))
    calc_baru = calculate_expiry_and_status(tgl_terbit_baru, int(master["masa_berlaku_tahun"]))

    pdf_baru_info = validate_and_store_single_pdf(
        original_filename=original_pdf_filename,
        file_bytes=pdf_bytes,
        nid=target_record["nid"],
        nama_pegawai=target_record["nama_lengkap"],
        kode_sertifikasi=master["kode_sertifikasi"],
        tahun=tahun_sertifikasi_baru
    )

    # 1. Buat entri arsip untuk tabel riwayat_sertifikasi (Data Lama Tetap Stay!)
    archived_entry = {
        "id_riwayat": len(FALLBACK_RIWAYAT_LIST) + 1,
        "id_sertifikasi_asal": int(id_sertifikasi),
        "id_pegawai": int(target_record["id_pegawai"]),
        "nid": target_record["nid"],
        "nama_lengkap": target_record["nama_lengkap"],
        "id_jenis_sertifikasi": int(target_record["id_jenis_sertifikasi"]),
        "kode_sertifikasi": target_record["kode_sertifikasi"],
        "nomor_sertifikat_lama": target_record["nomor_sertifikat"],
        "judul_sertifikasi_lama": target_record["judul_sertifikasi"],
        "tahun_sertifikasi_lama": int(target_record["tahun_sertifikasi"]),
        "tgl_terbit_lama": str(target_record["tgl_terbit"]),
        "tgl_expired_lama": str(target_record["tgl_expired"]),
        "file_pdf_lama_path": target_record["file_pdf_path"],
        "archived_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "archived_by_user": archived_by_user_id
    }

    # Eksekusi Transaksi ACID ke Neon PostgreSQL via SQLAlchemy
    try:
        from config.database import SessionLocal
        from models import Sertifikasi, RiwayatSertifikasi
        db = SessionLocal()
        try:
            sert_db = db.query(Sertifikasi).filter(Sertifikasi.id_sertifikasi == int(id_sertifikasi)).first()
            if sert_db:
                # Step A: INSERT sertifikat lama ke riwayat_sertifikasi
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

                # Step B: UPDATE sertifikasi periode baru
                sert_db.nomor_sertifikat = nomor_sertifikat_baru.strip()
                sert_db.tahun_sertifikasi = int(tahun_sertifikasi_baru)
                sert_db.tgl_terbit = datetime.strptime(calc_baru["tgl_terbit"], "%Y-%m-%d").date()
                sert_db.tgl_expired = datetime.strptime(calc_baru["tgl_expired"], "%Y-%m-%d").date()
                sert_db.status_masa_berlaku = calc_baru["status_masa_berlaku"]
                sert_db.file_pdf_path = pdf_baru_info["file_pdf_path"]
                db.commit()
                if riwayat_db.id_riwayat:
                    archived_entry["id_riwayat"] = riwayat_db.id_riwayat
        finally:
            db.close()
    except Exception:
        pass

    # Simpan arsip ke state riwayat & perbarui record aktif
    FALLBACK_RIWAYAT_LIST.append(archived_entry)

    target_record["nomor_sertifikat"] = nomor_sertifikat_baru.strip()
    target_record["tahun_sertifikasi"] = int(tahun_sertifikasi_baru)
    target_record["tgl_terbit"] = calc_baru["tgl_terbit"]
    target_record["tgl_expired"] = calc_baru["tgl_expired"]
    target_record["sisa_hari"] = calc_baru["sisa_hari"]
    target_record["status_masa_berlaku"] = calc_baru["status_masa_berlaku"]
    target_record["warna_indikator"] = calc_baru["warna_indikator"]
    target_record["file_pdf_path"] = pdf_baru_info["file_pdf_path"]

    return {
        "updated_sertifikasi": dict(target_record),
        "archived_history": archived_entry
    }


def list_riwayat_by_sertifikasi(id_sertifikasi: int) -> List[Dict[str, Any]]:
    """
    [Model: RiwayatSertifikasiModel (riwayat_sertifikasi)]
    Mengambil seluruh riwayat sertifikat lama dari tahun ke tahun untuk 1 sertifikasi pegawai.
    """
    try:
        conn = get_mysql_connection()
        with conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT r.*, p.nid, p.nama_lengkap, m.kode_sertifikasi
                    FROM riwayat_sertifikasi r
                    INNER JOIN pegawai p ON r.id_pegawai = p.id_pegawai
                    INNER JOIN master_jenis_sertifikasi m ON r.id_jenis_sertifikasi = m.id_jenis_sertifikasi
                    WHERE r.id_sertifikasi_asal = %s
                    ORDER BY r.tahun_sertifikasi_lama DESC
                    """,
                    (id_sertifikasi,)
                )
                rows = list(cur.fetchall())
                if rows:
                    return rows
    except Exception:
        pass

    return [
        item for item in FALLBACK_RIWAYAT_LIST
        if int(item["id_sertifikasi_asal"]) == int(id_sertifikasi)
    ]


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

    new_record = {
        "id_pelatihan": len(FALLBACK_PELATIHAN_LIST) + 1,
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
    try:
        from config.database import SessionLocal
        from models import Pelatihan
        db = SessionLocal()
        try:
            tgl_m = datetime.strptime(tgl_mulai, "%Y-%m-%d").date() if tgl_mulai else None
            tgl_s = datetime.strptime(tgl_selesai, "%Y-%m-%d").date() if tgl_selesai else None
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
            new_record["id_pelatihan"] = pel_db.id_pelatihan
        finally:
            db.close()
    except Exception:
        pass

    FALLBACK_PELATIHAN_LIST.append(new_record)
    return new_record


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
# 6. OPERASI HAPUS DATA (SUPER ADMIN / ADMIN TDC)
# ==============================================================================
def delete_sertifikasi(id_sertifikasi: int) -> bool:
    """Menghapus data sertifikasi secara fisik dari database relasional dan memory."""
    try:
        from config.database import SessionLocal
        from models import Sertifikasi, RiwayatSertifikasi
        db = SessionLocal()
        try:
            db.query(RiwayatSertifikasi).filter(RiwayatSertifikasi.id_sertifikasi_asal == int(id_sertifikasi)).delete()
            item = db.query(Sertifikasi).filter(Sertifikasi.id_sertifikasi == int(id_sertifikasi)).first()
            if item:
                db.delete(item)
                db.commit()
        finally:
            db.close()
    except Exception:
        pass

    global FALLBACK_SERTIFIKASI_LIST
    FALLBACK_SERTIFIKASI_LIST = [s for s in FALLBACK_SERTIFIKASI_LIST if int(s.get("id_sertifikasi", s.get("id", 0))) != int(id_sertifikasi)]
    return True


def delete_sertifikasi_bulk(ids: List[int]) -> int:
    """Menghapus banyak data sertifikasi sekaligus berdasarkan daftar ID."""
    count = 0
    for id_val in ids:
        if delete_sertifikasi(id_val):
            count += 1
    return count


def delete_pelatihan(id_pelatihan: int) -> bool:
    """Menghapus data pelatihan secara fisik dari database relasional dan memory."""
    try:
        from config.database import SessionLocal
        from models import Pelatihan
        db = SessionLocal()
        item = db.query(Pelatihan).filter(Pelatihan.id_pelatihan == int(id_pelatihan)).first()
        if item:
            db.delete(item)
            db.commit()
        db.close()
    except Exception:
        pass

    global FALLBACK_PELATIHAN_LIST
    FALLBACK_PELATIHAN_LIST = [p for p in FALLBACK_PELATIHAN_LIST if int(p.get("id_pelatihan", p.get("id", 0))) != int(id_pelatihan)]
    return True


def delete_pelatihan_bulk(ids: List[int]) -> int:
    """Menghapus banyak data pelatihan sekaligus berdasarkan daftar ID."""
    count = 0
    for id_val in ids:
        if delete_pelatihan(id_val):
            count += 1
    return count


def update_sertifikasi_pdf_path(id_sertifikasi: int, file_pdf_path: str) -> bool:
    """Memperbarui path file PDF pada data sertifikasi di database relasional dan memory fallback."""
    try:
        from config.database import SessionLocal
        from models import Sertifikasi
        db = SessionLocal()
        item = db.query(Sertifikasi).filter(Sertifikasi.id_sertifikasi == int(id_sertifikasi)).first()
        if item:
            item.file_pdf_path = file_pdf_path
            db.commit()
        db.close()
    except Exception:
        pass

    global FALLBACK_SERTIFIKASI_LIST
    for s in FALLBACK_SERTIFIKASI_LIST:
        if int(s.get("id_sertifikasi", s.get("id", 0))) == int(id_sertifikasi):
            s["file_pdf_path"] = file_pdf_path
            break
    return True


