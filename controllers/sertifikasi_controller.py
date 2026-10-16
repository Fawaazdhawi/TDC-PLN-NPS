"""
Controller Sertifikasi (3/5 Tahun), Perpanjangan & History ACID, Pelatihan Non-Expired,
serta Dashboard Eksekutif Manajemen (Bar/Oval Chart + Toggle 'Lihat Detail')
PIC: Ahmad Dafa Salam (Dafa) — Day 2 (Sprint Selasa–Jumat)
Referensi Diagram:
- diagram_aset/mvc_2_sertifikasi_perpanjangan.png
- diagram_aset/mvc_4_dashboard_manajemen_email.png
"""

from typing import Optional, Dict, Any, List
from fastapi import APIRouter, Depends, UploadFile, File, Form, HTTPException, status
from pydantic import BaseModel, Field

from services.rbac_middleware import (
    require_any_authenticated,
    require_admin_or_staff,
    require_manajemen_access,
    require_admin,
    assert_viewer_self_access
)
from services.sertifikasi_service import (
    list_all_sertifikasi,
    create_new_sertifikasi,
    renew_existing_sertifikasi,
    list_riwayat_by_sertifikasi,
    create_new_pelatihan,
    get_executive_dashboard_summary,
    delete_sertifikasi,
    delete_sertifikasi_bulk,
    delete_pelatihan,
    delete_pelatihan_bulk,
    update_sertifikasi_pdf_path,
    list_master_sertifikasi_options,
    get_sertifikasi_owner_id,
    get_pelatihan_owner_id,
    update_pelatihan_pdf_path,
    get_standard_download_name,
    get_riwayat_pdf,
    _db_error,
)

MAX_PDF_BYTES = 4 * 1024 * 1024  # Batas aman body request Vercel Serverless (maks 4.5 MB)
from services.pdf_storage_service import upload_pdf_binary

router = APIRouter(prefix="/api", tags=["2. Sertifikasi 3/5 Thn, History ACID, & Dashboard Manajemen (Dafa - Day 2)"])


class CreateSertifikasiRequest(BaseModel):
    id_pegawai: int = Field(..., description="ID Pegawai pemilik sertifikat")
    id_jenis_sertifikasi: int = Field(..., description="ID Master Jenis Sertifikasi (penentu masa berlaku 3 atau 5 tahun)")
    nomor_sertifikat: str = Field(..., description="Nomor resmi sertifikat")
    judul_sertifikasi: Optional[str] = Field(default="", description="Judul sertifikasi (kosongkan untuk otomatis dari Master)")
    tahun_sertifikasi: int = Field(..., description="Tahun sertifikasi (4 digit)")
    tgl_terbit: str = Field(..., description="Tanggal terbit format YYYY-MM-DD")
    nama_file_pdf: str = Field(default="scan_sertifikat.pdf", description="Nama file PDF yang diunggah")


class RenewSertifikasiRequest(BaseModel):
    nomor_sertifikat_baru: str = Field(..., description="Nomor sertifikat periode perpanjangan baru")
    tahun_sertifikasi_baru: int = Field(..., description="Tahun perpanjangan baru (4 digit)")
    tgl_terbit_baru: str = Field(..., description="Tanggal terbit baru format YYYY-MM-DD")
    nama_file_pdf_baru: str = Field(default="scan_perpanjangan.pdf", description="Nama file PDF sertifikat baru")


class CreatePelatihanRequest(BaseModel):
    id_pegawai: int = Field(..., description="ID Pegawai peserta pelatihan")
    judul_pelatihan: str = Field(..., description="Judul pelatihan (Non-Expired)")
    penyelenggara: str = Field(default="PLN Corporate University", description="Lembaga penyelenggara")
    tahun_pelaksanaan: int = Field(..., description="Tahun pelaksanaan")
    tgl_mulai: Optional[str] = Field(default=None, description="Tanggal mulai YYYY-MM-DD")
    tgl_selesai: Optional[str] = Field(default=None, description="Tanggal selesai YYYY-MM-DD")


class BulkDeleteRequest(BaseModel):
    ids: List[int] = Field(..., description="Daftar ID yang akan dihapus secara massal")



# ==============================================================================
# 1. ENDPOINT DASHBOARD EKSEKUTIF MANAJEMEN (BAR & OVAL/DONUT CHART HIJAU-KUNING-MERAH)
# ==============================================================================
@router.get("/dashboard/summary", summary="Statistik Bar/Oval Chart (Hijau-Kuning-Merah) & Toggle Lihat Detail (MVC 4A)")
def get_dashboard_summary_endpoint(
    tahun: Optional[int] = None,
    current_user: Dict[str, Any] = Depends(require_manajemen_access)
) -> Dict[str, Any]:
    """
    Menyajikan data agregasi untuk Dashboard Eksekutif Aktor Manajemen (maupun Admin/Staff):
    - Jumlah & persentase sertifikat berstatus AKTIF (Hijau), WARNING (Kuning), dan EXPIRED (Merah).
    - Instruksi UI agar pada tampilan Manajemen tabel rincian disembunyikan di awal dan dibuka dengan tombol 'Lihat Detail'.
    """
    summary = get_executive_dashboard_summary(tahun=tahun)
    summary["mvc_trace"] = {
        "view_target": "ManajemenDashboardView (ChartComponent + TabelRincianView)",
        "controller": "DashboardController.get_dashboard_summary",
        "model_queried": "SertifikasiModel.aggregate()",
        "actor_role": current_user.get("role")
    }
    return summary


# ==============================================================================
# 2. ENDPOINT DAFTAR & INPUT SERTIFIKASI BARU (OTOMATIS DURASI 3 / 5 TAHUN DARI MASTER)
# ==============================================================================
@router.get("/master-sertifikasi-options", summary="Daftar Referensi Kode Sertifikasi & Durasi 3/5 Tahun")
def get_master_sertifikasi_options(
    current_user: Dict[str, Any] = Depends(require_any_authenticated)
) -> Dict[str, Any]:
    """Mengembalikan pilihan Kode Sertifikasi beserta durasi masa berlakunya (3 Tahun atau 5 Tahun)."""
    return {
        "status": "success",
        "data": list_master_sertifikasi_options()
    }


@router.get("/sertifikasi", summary="Daftar Sertifikasi Aktif (Otomatis Filter jika Role = Viewer)")
def get_sertifikasi_list(
    id_pegawai: Optional[int] = None,
    status_masa_berlaku: Optional[str] = None,
    current_user: Dict[str, Any] = Depends(require_any_authenticated)
) -> Dict[str, Any]:
    """
    Mengambil daftar sertifikasi aktif.
    Jika user yang login adalah 'viewer' (Pegawai biasa), sistem otomatis memfilter
    hanya sertifikasi milik pegawai tersebut.
    """
    if current_user.get("role") == "viewer":
        id_pegawai = int(current_user["id_pegawai"])

    data = list_all_sertifikasi(filter_id_pegawai=id_pegawai, filter_status=status_masa_berlaku)
    return {
        "status": "success",
        "total": len(data),
        "data": data
    }


@router.post("/sertifikasi", summary="Input Sertifikasi Baru + Hitung Otomatis 3/5 Tahun + Auto-Rename PDF (MVC 2)")
def create_sertifikasi_endpoint(
    payload: CreateSertifikasiRequest,
    current_user: Dict[str, Any] = Depends(require_admin_or_staff)
) -> Dict[str, Any]:
    """
    Mengimplementasikan alur Input Sertifikasi Baru pada Diagram MVC 2:
    1. Mengambil masa berlaku (3 atau 5 tahun) dari MasterSertifikasiModel.
    2. Menghitung otomatis tgl_expired = tgl_terbit + 3/5 tahun.
    3. Me-rename file PDF secara otomatis ke format {NID}_{Nama}_{KodeSertifikasi}_{Tahun}.pdf.
    """
    record = create_new_sertifikasi(
        id_pegawai=payload.id_pegawai,
        id_jenis_sertifikasi=payload.id_jenis_sertifikasi,
        nomor_sertifikat=payload.nomor_sertifikat,
        judul_sertifikasi=payload.judul_sertifikasi or "",
        tahun_sertifikasi=payload.tahun_sertifikasi,
        tgl_terbit=payload.tgl_terbit,
        original_pdf_filename=payload.nama_file_pdf
    )
    return {
        "status": "success",
        "message": (
            f"Sertifikasi berhasil disimpan dengan masa berlaku {record['masa_berlaku_tahun']} tahun "
            f"(Expired: {record['tgl_expired']})."
        ),
        "data": record,
        "mvc_trace": {
            "view_origin": "SertifikasiModalView",
            "controller": "SertifikasiController.create + FileIngestService",
            "model_queried": "MasterSertifikasiModel -> SertifikasiModel",
            "next_view": "SertifikasiTableView"
        }
    }


# ==============================================================================
# 3. ENDPOINT PERPANJANGAN SERTIFIKAT & ARSIP HISTORY LAMA (DATA LAMA TETAP STAY)
# ==============================================================================
@router.post(
    "/sertifikasi/{id_sertifikasi}/renew",
    summary="Perpanjang Sertifikat & Arsipkan Sertifikat Lama ke Tabel History (MVC 2)"
)
def renew_sertifikasi_endpoint(
    id_sertifikasi: int,
    payload: RenewSertifikasiRequest,
    current_user: Dict[str, Any] = Depends(require_admin_or_staff)
) -> Dict[str, Any]:
    """
    Mengimplementasikan transaksi ACID Perpanjangan Sertifikasi sesuai standar Divisi TDC:
    - Sertifikat & file PDF periode lama TIDAK HILANG/TERTIMPA, melainkan dipindahkan ke tabel `riwayat_sertifikasi`.
    - Tabel `sertifikasi` diperbarui dengan nomor, tanggal terbit, tanggal expired (+3/5 tahun), dan PDF baru.
    """
    result = renew_existing_sertifikasi(
        id_sertifikasi=id_sertifikasi,
        nomor_sertifikat_baru=payload.nomor_sertifikat_baru,
        tahun_sertifikasi_baru=payload.tahun_sertifikasi_baru,
        tgl_terbit_baru=payload.tgl_terbit_baru,
        archived_by_user_id=int(current_user["id_user"]),
        original_pdf_filename=payload.nama_file_pdf_baru
    )
    return {
        "status": "success",
        "message": (
            "Perpanjangan sertifikat berhasil! Sertifikat & berkas PDF lama telah diarsipkan "
            "ke tabel History (riwayat_sertifikasi) dan tetap tersimpan utuh."
        ),
        "updated_sertifikasi": result["updated_sertifikasi"],
        "archived_history": result["archived_history"],
        "mvc_trace": {
            "view_origin": "SertifikasiModalView (Mode: Perpanjangan)",
            "controller": "SertifikasiController.renew (ACID Transaction)",
            "model_queried": "SertifikasiModel -> INSERT RiwayatSertifikasiModel -> UPDATE SertifikasiModel",
            "next_view": "RiwayatModalView / SertifikasiTableView"
        }
    }


@router.get(
    "/sertifikasi/{id_sertifikasi}/riwayat",
    summary="Lihat Daftar History Sertifikat Lama yang Diarsipkan"
)
def get_riwayat_sertifikasi_endpoint(
    id_sertifikasi: int,
    current_user: Dict[str, Any] = Depends(require_any_authenticated)
) -> Dict[str, Any]:
    """Mengambil daftar sertifikat periode lama dari tabel `riwayat_sertifikasi` untuk Modal History."""
    if current_user.get("role") == "viewer":
        owner = get_sertifikasi_owner_id(id_sertifikasi)
        if owner is None:
            raise HTTPException(status_code=404, detail="Sertifikasi tidak ditemukan.")
        assert_viewer_self_access(current_user, owner)
    history_rows = list_riwayat_by_sertifikasi(id_sertifikasi)

    return {
        "status": "success",
        "id_sertifikasi_asal": id_sertifikasi,
        "total_history": len(history_rows),
        "history": history_rows,
        "mvc_trace": {
            "view_target": "RiwayatModalView",
            "controller": "SertifikasiController.get_riwayat",
            "model_queried": "RiwayatSertifikasiModel (riwayat_sertifikasi)"
        }
    }


@router.get("/riwayat", summary="Daftar Seluruh Riwayat / Arsip Sertifikasi")
def get_all_riwayat_endpoint(
    current_user: Dict[str, Any] = Depends(require_any_authenticated)
) -> Dict[str, Any]:
    """Mengambil seluruh riwayat arsip perpanjangan sertifikasi dari database (Viewer: hanya miliknya)."""
    from config.database import SessionLocal
    from models import RiwayatSertifikasi, Pegawai
    rows = []
    try:
        db = SessionLocal()
        try:
            q = db.query(RiwayatSertifikasi, Pegawai).join(Pegawai, RiwayatSertifikasi.id_pegawai == Pegawai.id_pegawai)
            if current_user.get("role") == "viewer":
                q = q.filter(RiwayatSertifikasi.id_pegawai == int(current_user.get("id_pegawai", -1)))
            for r, p in q.order_by(RiwayatSertifikasi.id_riwayat.desc()).all():
                d = r.to_dict()
                d.update({"nid": p.nid, "nama_lengkap": p.nama_lengkap})
                rows.append(d)
        finally:
            db.close()
    except Exception as exc:
        raise _db_error(exc, "RiwayatModalView")
    return {
        "status": "success",
        "total": len(rows),
        "data": rows
    }


# ==============================================================================
# 4. ENDPOINT PELATIHAN BIASA (NON-EXPIRED / TANPA TANGGAL KADALUARSA)
# ==============================================================================
@router.get("/pelatihan", summary="Daftar Pelatihan Pegawai (Non-Expired)")
def get_pelatihan_list(
    current_user: Dict[str, Any] = Depends(require_any_authenticated)
) -> Dict[str, Any]:
    from config.database import SessionLocal
    from models import Pelatihan
    rows = []
    try:
        db = SessionLocal()
        try:
            q = db.query(Pelatihan)
            if current_user.get("role") == "viewer":
                q = q.filter(Pelatihan.id_pegawai == int(current_user.get("id_pegawai", -1)))
            for item in q.order_by(Pelatihan.id_pelatihan.desc()).all():
                rows.append(item.to_dict())
        finally:
            db.close()
    except Exception as exc:
        raise _db_error(exc, "PelatihanTableView")

    return {
        "status": "success",
        "total": len(rows),
        "is_non_expired_rule": True,
        "data": rows
    }


@router.post("/pelatihan", summary="Input Pelatihan Baru (Tanpa Masa Expired)")
def create_pelatihan_endpoint(
    payload: CreatePelatihanRequest,
    current_user: Dict[str, Any] = Depends(require_admin_or_staff)
) -> Dict[str, Any]:
    record = create_new_pelatihan(
        id_pegawai=payload.id_pegawai,
        judul_pelatihan=payload.judul_pelatihan,
        penyelenggara=payload.penyelenggara,
        tahun_pelaksanaan=payload.tahun_pelaksanaan,
        tgl_mulai=payload.tgl_mulai,
        tgl_selesai=payload.tgl_selesai
    )
    return {
        "status": "success",
        "message": "Data pelatihan berhasil disimpan (Kategori: Non-Expired / Tanpa Masa Kadaluarsa).",
        "data": record
    }


# ==============================================================================
# 5. ENDPOINT HAPUS & BULK DELETE SERTIFIKASI & PELATIHAN (ADMIN ONLY)
# ==============================================================================
@router.delete("/sertifikasi/{id_sertifikasi}", summary="Hapus Data Sertifikasi (Admin Only)")
def delete_sertifikasi_endpoint(
    id_sertifikasi: int,
    current_user: Dict[str, Any] = Depends(require_admin)
) -> Dict[str, Any]:
    """Menghapus sertifikat tunggal beserta riwayat terkait secara cascade (Admin Only)."""
    success = delete_sertifikasi(id_sertifikasi)
    if not success:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Sertifikasi ID {id_sertifikasi} tidak ditemukan."
        )
    return {
        "status": "success",
        "message": f"Data sertifikasi ID {id_sertifikasi} dan riwayat terkait berhasil dihapus.",
        "id_sertifikasi": id_sertifikasi
    }


@router.post("/sertifikasi/bulk-delete", summary="Hapus Massal Sertifikasi (Admin Only)")
def bulk_delete_sertifikasi_endpoint(
    payload: BulkDeleteRequest,
    current_user: Dict[str, Any] = Depends(require_admin)
) -> Dict[str, Any]:
    """Menghapus banyak sertifikasi terpilih sekaligus secara transaksional (Admin Only)."""
    deleted_count = delete_sertifikasi_bulk(payload.ids)
    return {
        "status": "success",
        "message": f"{deleted_count} data sertifikasi berhasil dihapus.",
        "deleted_count": deleted_count
    }


@router.delete("/pelatihan/{id_pelatihan}", summary="Hapus Data Pelatihan (Admin Only)")
def delete_pelatihan_endpoint(
    id_pelatihan: int,
    current_user: Dict[str, Any] = Depends(require_admin)
) -> Dict[str, Any]:
    """Menghapus data pelatihan tunggal (Admin Only)."""
    success = delete_pelatihan(id_pelatihan)
    if not success:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Pelatihan ID {id_pelatihan} tidak ditemukan."
        )
    return {
        "status": "success",
        "message": f"Data pelatihan ID {id_pelatihan} berhasil dihapus.",
        "id_pelatihan": id_pelatihan
    }


@router.post("/pelatihan/bulk-delete", summary="Hapus Massal Pelatihan (Admin Only)")
def bulk_delete_pelatihan_endpoint(
    payload: BulkDeleteRequest,
    current_user: Dict[str, Any] = Depends(require_admin)
) -> Dict[str, Any]:
    """Menghapus banyak data pelatihan terpilih sekaligus (Admin Only)."""
    deleted_count = delete_pelatihan_bulk(payload.ids)
    return {
        "status": "success",
        "message": f"{deleted_count} data pelatihan berhasil dihapus.",
        "deleted_count": deleted_count
    }


@router.post("/sertifikasi/{id_sertifikasi}/upload-pdf", summary="Unggah Berkas Scan PDF Sertifikat ke Cloud Gratis")
async def upload_sertifikasi_pdf_endpoint(
    id_sertifikasi: int,
    nid: str = Form(...),
    nama: str = Form(...),
    kode_sertifikasi: str = Form(...),
    tahun: int = Form(...),
    file: UploadFile = File(...),
    judul: Optional[str] = Form(default=None),
    current_user: Dict[str, Any] = Depends(require_admin_or_staff)
) -> Dict[str, Any]:
    """Mengunggah berkas PDF scan sertifikat asli ke Cloud Storage $0 (Neon Cloud DB / Supabase / GitHub Vault)."""
    if file.content_type != "application/pdf":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Hanya berkas berformat PDF (application/pdf) yang diizinkan."
        )
    file_bytes = await file.read()
    if not file_bytes.startswith(b"%PDF-"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Berkas bukan dokumen PDF yang valid (magic bytes mismatch)."
        )
    if len(file_bytes) > MAX_PDF_BYTES:  # Batas aman 4 MB untuk Vercel Serverless (maks 4.5 MB)
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="Ukuran berkas PDF maksimal adalah 4 MB (batas Serverless)."
        )

    from services.pdf_storage_service import build_download_filename, save_pdf_to_neon, upload_pdf_binary
    if get_sertifikasi_owner_id(id_sertifikasi) is None:
        raise HTTPException(status_code=404, detail="Sertifikasi tidak ditemukan; simpan data sertifikat terlebih dahulu.")
    filename = build_download_filename(nid, nama, judul or kode_sertifikasi)

    # 1. Simpan langsung ke Neon Cloud PostgreSQL (100% Shared Cross-Device & Permanen)
    try:
        neon_url = save_pdf_to_neon(id_sertifikasi, file_bytes, filename)
    except Exception as exc:
        raise _db_error(exc)
    update_sertifikasi_pdf_path(id_sertifikasi, neon_url)

    # 2. Salinan sekunder (Supabase/GitHub) bersifat opsional & tidak menggagalkan upload utama
    try:
        storage_res = upload_pdf_binary(
            file_bytes=file_bytes,
            nid=nid,
            nama=nama,
            kode_atau_judul=kode_sertifikasi,
            tahun=tahun
        )
    except Exception as exc:
        storage_res = {"status": "skipped", "note": f"Salinan sekunder dilewati: {exc}"}
    storage_res["file_pdf_path"] = neon_url

    return {
        "status": "success",
        "message": f"Berkas PDF berhasil disimpan ke Cloud Database sebagai {filename}",
        "storage": storage_res,
        "download_url": neon_url
    }


@router.get("/sertifikasi/{id_sertifikasi}/download-pdf", summary="Unduh / Pratinjau Berkas Scan PDF Asli dari Cloud Neon DB")
@router.get("/sertifikasi/{id_sertifikasi}/{filename}", summary="Unduh Berkas dengan URL Berakhiran Nama File Standar")
def download_sertifikasi_pdf_endpoint(
    id_sertifikasi: int,
    filename: Optional[str] = None,
    download: Optional[bool] = False,
    current_user: Dict[str, Any] = Depends(require_any_authenticated)
):
    import urllib.parse
    from fastapi.responses import Response
    from services.pdf_storage_service import get_pdf_from_neon
    owner = get_sertifikasi_owner_id(id_sertifikasi)
    if owner is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Sertifikasi tidak ditemukan.")
    assert_viewer_self_access(current_user, owner)
    doc = get_pdf_from_neon(id_sertifikasi)
    if not doc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Berkas fisik PDF belum tersedia di database cloud untuk sertifikat ini."
        )
    # Catatan: rute "/{filename}" terdaftar lebih dulu sehingga "/download-pdf" ikut tertangkap sebagai nama file.
    # Itulah asal nama "download-pdf.pdf" — kini diabaikan dan memakai nama baku.
    if filename and filename.lower() in ("download-pdf", "download-pdf.pdf"):
        filename = None
    out_filename = filename or get_standard_download_name("sertifikasi", id_sertifikasi) or doc["file_name"] or f"sertifikat_{id_sertifikasi}.pdf"
    if not out_filename.endswith(".pdf"):
        out_filename += ".pdf"

    disp_mode = "attachment" if download else "inline"
    clean_fn = out_filename.replace('"', '').replace('\n', '').replace('\r', '')
    encoded_fn = urllib.parse.quote(clean_fn)

    return Response(
        content=doc["bytes"],
        media_type=doc["mime_type"],
        headers={
            "Content-Disposition": f'{disp_mode}; filename="{clean_fn}"; filename*=UTF-8\'\'{encoded_fn}',
            "Cache-Control": "private, no-store"
        }
    )


@router.post("/pelatihan/{id_pelatihan}/upload-pdf", summary="Unggah Berkas Scan PDF Bukti Pelatihan ke Cloud")
async def upload_pelatihan_pdf_endpoint(
    id_pelatihan: int,
    file: UploadFile = File(...),
    current_user: Dict[str, Any] = Depends(require_admin_or_staff)
) -> Dict[str, Any]:
    file_bytes = await file.read()
    if not file_bytes.startswith(b"%PDF-"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Berkas bukan dokumen PDF yang valid (magic bytes mismatch)."
        )
    if len(file_bytes) > MAX_PDF_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="Ukuran berkas PDF maksimal adalah 4 MB (batas Serverless)."
        )
    if get_pelatihan_owner_id(id_pelatihan) is None:
        raise HTTPException(status_code=404, detail="Data pelatihan tidak ditemukan; simpan data pelatihan terlebih dahulu.")
    from services.pdf_storage_service import save_pelatihan_pdf_to_neon
    fname = file.filename or f"pelatihan_{id_pelatihan}.pdf"
    try:
        neon_url = save_pelatihan_pdf_to_neon(id_pelatihan, file_bytes, fname)
    except Exception as exc:
        raise _db_error(exc, "PelatihanModalView")
    update_pelatihan_pdf_path(id_pelatihan, neon_url)
    return {
        "status": "success",
        "message": f"Berkas PDF pelatihan berhasil disimpan ke Cloud Database sebagai {fname}",
        "download_url": neon_url
    }


@router.get("/pelatihan/{id_pelatihan}/download-pdf", summary="Unduh / Pratinjau Berkas Scan PDF Pelatihan dari Cloud")
@router.get("/pelatihan/{id_pelatihan}/{filename}", summary="Unduh Berkas Pelatihan dengan URL Berakhiran Nama File Standar")
def download_pelatihan_pdf_endpoint(
    id_pelatihan: int,
    filename: Optional[str] = None,
    download: Optional[bool] = False,
    current_user: Dict[str, Any] = Depends(require_any_authenticated)
):
    import urllib.parse
    from fastapi.responses import Response
    from services.pdf_storage_service import get_pelatihan_pdf_from_neon
    owner = get_pelatihan_owner_id(id_pelatihan)
    if owner is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Data pelatihan tidak ditemukan.")
    assert_viewer_self_access(current_user, owner)
    doc = get_pelatihan_pdf_from_neon(id_pelatihan)
    if not doc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Berkas fisik PDF belum tersedia di database cloud untuk pelatihan ini."
        )
    # Catatan: rute "/{filename}" terdaftar lebih dulu sehingga "/download-pdf" ikut tertangkap sebagai nama file.
    # Itulah asal nama "download-pdf.pdf" — kini diabaikan dan memakai nama baku.
    if filename and filename.lower() in ("download-pdf", "download-pdf.pdf"):
        filename = None
    out_filename = filename or get_standard_download_name("pelatihan", id_pelatihan) or doc["file_name"] or f"pelatihan_{id_pelatihan}.pdf"
    if not out_filename.endswith(".pdf"):
        out_filename += ".pdf"

    disp_mode = "attachment" if download else "inline"
    clean_fn = out_filename.replace('"', '').replace('\n', '').replace('\r', '')
    encoded_fn = urllib.parse.quote(clean_fn)

    return Response(
        content=doc["bytes"],
        media_type=doc["mime_type"],
        headers={
            "Content-Disposition": f'{disp_mode}; filename="{clean_fn}"; filename*=UTF-8\'\'{encoded_fn}',
            "Cache-Control": "private, no-store"
        }
    )






@router.get("/riwayat/{id_riwayat}/download-pdf", summary="Unduh Scan PDF Sertifikat Periode Lama (Arsip)")
@router.get("/riwayat/{id_riwayat}/{filename}", summary="Unduh Scan PDF Arsip dengan Nama File Standar")
def download_riwayat_pdf_endpoint(
    id_riwayat: int,
    filename: Optional[str] = None,
    download: Optional[bool] = False,
    current_user: Dict[str, Any] = Depends(require_any_authenticated)
):
    import urllib.parse
    from fastapi.responses import Response
    doc = get_riwayat_pdf(id_riwayat)
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Arsip riwayat tidak ditemukan.")
    assert_viewer_self_access(current_user, int(doc["id_pegawai"]))
    if not doc["bytes"]:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Scan PDF untuk periode lama ini tidak tersedia.")
    if filename and filename.lower() in ("download-pdf", "download-pdf.pdf"):
        filename = None
    out_filename = filename or doc["file_name"] or f"riwayat_{id_riwayat}.pdf"
    if not out_filename.endswith(".pdf"):
        out_filename += ".pdf"
    clean_fn = out_filename.replace('"', '').replace('\n', '').replace('\r', '')
    disp_mode = "attachment" if download else "inline"
    return Response(
        content=doc["bytes"],
        media_type=doc["mime_type"],
        headers={
            "Content-Disposition": f'{disp_mode}; filename="{clean_fn}"; filename*=UTF-8\'\'{urllib.parse.quote(clean_fn)}',
            "Cache-Control": "private, no-store"
        }
    )
