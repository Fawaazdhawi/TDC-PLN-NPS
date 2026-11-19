"""
Controller: Bulk Import & Export Controller (Excel Ingestion Engine)
Sistem Informasi Monitoring Pelatihan & Sertifikasi Pegawai — PT PLN Nusantara Power Services (Divisi TDC)

Aturan Bisnis Standar Divisi TDC:
1. Endpoint GET /api/import/template mengunduh Format Template Excel Baku (.xlsx) dengan 10 Header Resmi.
2. Endpoint POST /api/import/excel memvalidasi Anti-Duplikat 4 Parameter: [Nama Pegawai + NID + Judul + Tahun].
3. Baris duplikat otomatis di-skip (tidak boleh menimpa data yang sudah ada).
4. Sertifikasi dihitung masa berlakunya (3 atau 5 tahun dari master) vs Pelatihan non-expired (is_non_expired = 1).
5. Endpoint GET /api/export/excel mengekspor rekap sertifikasi dan pelatihan ke berkas .xlsx.

Author: Theo Kawalisa Pinem (Database Engineer)
"""

import io
from datetime import date, datetime
from typing import Any, Dict, Optional
from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from fastapi.responses import Response
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from sqlalchemy import func
from sqlalchemy.orm import Session
from config.database import get_db
from models import KodeJabatan, Pegawai, MasterJenisSertifikasi, Sertifikasi, Pelatihan
from services.rbac_middleware import require_admin_or_staff, require_report_access

router = APIRouter(tags=["Bulk Import & Export (Theo)"])

# Warna Standar Korporat PLN Nusantara Power Services
PLN_TEAL_FILL = PatternFill(start_color="035B71", end_color="035B71", fill_type="solid")
PLN_BLUE_FILL = PatternFill(start_color="0078C1", end_color="0078C1", fill_type="solid")
HEADER_FONT = Font(name="Segoe UI", size=11, bold=True, color="FFFFFF")
REGULAR_FONT = Font(name="Segoe UI", size=10)


# ==============================================================================
# 1. DOWNLOAD TEMPLATE EXCEL BAKU (10 KOLOM STANDAR)
# ==============================================================================

@router.get("/api/import/template")
def download_template(
    format: Optional[str] = Query(None, description="Kosong/standard = 10 kolom baku TDC; cert_manager = 17 kolom Certificate Manager v3.0; external = Template Sertifikat Eksternal (Non-NID)"),
):
    """
    Mengunduh Template Excel Baku (.xlsx) untuk Ingestion Masal TDC.
    - Default (tanpa parameter `format`): Header 10 Kolom Wajib Standar TDC.
    - `format=cert_manager` (atau `v3`): Header 17 Kolom Certificate Manager v3.0 (`data.xlsx` / `manifest_slice.xlsx`).
    - `format=external` (atau `eksternal`): Header 10 Kolom Sertifikat Eksternal (Tanpa Wajib NID / Unit).
    """
    from services.import_service import CERT_MANAGER_17_HEADERS, EXTERNAL_TEMPLATE_HEADERS
    wb = Workbook()
    ws = wb.active
    fmt = (format or "").strip().lower()

    if fmt in ("external", "eksternal", "ext"):
        ws.title = "Template_Import_Eksternal"
        headers = list(EXTERNAL_TEMPLATE_HEADERS)
        ws.append(headers)
        for col_idx, _ in enumerate(headers, start=1):
            cell = ws.cell(row=1, column=col_idx)
            cell.fill = PLN_BLUE_FILL
            cell.font = HEADER_FONT
            cell.alignment = Alignment(horizontal="center", vertical="center")
        ws.row_dimensions[1].height = 26
        ws.append([
            "Bambang Hermanto",
            "PT Pertamina Power Indonesia",
            "bambang.hermanto@pertamina.com",
            "081234567801",
            "EXT/2026/USC-001",
            "Ultra-Supercritical (USC) Boiler Simulator Training",
            "4–7 Mei 2026",
            "2026-05-07",
            0,
            "Lulus Kompeten",
        ])
        ws.append([
            "Dewi Kurniawati",
            "PT Petrokimia Gresik",
            "dewi.kurnia@petrokimia.co.id",
            "081234567802",
            "EXT/2026/DCS-002",
            "Advanced DCS Simulator & Power Plant Controls",
            "11–15 Mei 2026",
            "2026-05-15",
            3,
            "Sangat Baik (Distinction)",
        ])
        for idx, width in enumerate([28, 34, 34, 18, 24, 46, 22, 18, 20, 26], start=1):
            col_letter = ws.cell(row=1, column=idx).column_letter
            ws.column_dimensions[col_letter].width = width
        output = io.BytesIO()
        wb.save(output)
        output.seek(0)
        return Response(
            content=output.getvalue(),
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": 'attachment; filename="Template_Import_Sertifikat_Eksternal_TDC.xlsx"'},
        )

    if fmt in ("cert_manager", "v3", "cert-slicer"):
        ws.title = "Manifest_Cert_Manager_v3"
        headers = list(CERT_MANAGER_17_HEADERS)
        ws.append(headers)
        for col_idx, _ in enumerate(headers, start=1):
            cell = ws.cell(row=1, column=col_idx)
            cell.fill = PLN_TEAL_FILL
            cell.font = HEADER_FONT
            cell.alignment = Alignment(horizontal="center", vertical="center")
        ws.row_dimensions[1].height = 26
        ws.append([
            1,
            "Sertifikat_DJK_PLTD_Budi.pdf",
            "9510004D_Budi_Santoso_Pengoperasian_PLTD_Level_2.pdf",
            "9510004D",
            "Budi Santoso",
            "Teknisi Pemeliharaan Turbin & Generator",
            "Unit Pembangkitan Gresik",
            "SKP Ketenagalistrikan",
            "Sertifikasi Kompetensi Pengoperasian PLTD",
            "Level 2 - PELAKSANA MADYA",
            "Pengoperasian PLTD",
            "B6P5",
            "No. 142/DJK/2026",
            "2026-02-15",
            "2029-02-15",
            "VALID",
            "-",
        ])
        output = io.BytesIO()
        wb.save(output)
        output.seek(0)
        return Response(
            content=output.getvalue(),
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": 'attachment; filename="Template_Cert_Manager_v3_17Kolom.xlsx"'},
        )

    ws.title = "Template_Import_TDC"

    headers = [
        "NID",
        "Nama_Pegawai",
        "Email_Korporat",
        "Kode_Jabatan",
        "Kategori_Data",
        "Kode_Sertifikasi",
        "Nomor_Sertifikat",
        "Judul_Sertifikasi_Atau_Pelatihan",
        "Tahun",
        "Tanggal_Terbit_Atau_Mulai"
    ]

    ws.append(headers)

    # Style Header Row 1
    for col_idx, _ in enumerate(headers, start=1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = PLN_TEAL_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(horizontal="center", vertical="center")

    ws.row_dimensions[1].height = 26

    # Contoh Baris Data (Row 2: Sertifikasi, Row 3: Pelatihan)
    sample_rows = [
        [
            "9510004D",
            "Budi Santoso",
            "budi.santoso@plnnusantarapower.co.id",
            "JBT-KIT-01",
            "SERTIFIKASI",
            "SKT-KIT-01",
            "No. 142/DJK/2026",
            "Sertifikasi Pemeliharaan Turbin Uap Level 3",
            2026,
            "2026-02-15"
        ],
        [
            "9510004D",
            "Budi Santoso",
            "budi.santoso@plnnusantarapower.co.id",
            "JBT-KIT-01",
            "PELATIHAN",
            "",
            "PLT-TDC-2026-009",
            "Pelatihan Refreshment K3 Ketenagalistrikan",
            2026,
            "2026-01-20"
        ]
    ]

    for r in sample_rows:
        ws.append(r)

    # Penyesuaian Lebar Kolom
    column_widths = [16, 28, 38, 18, 18, 20, 26, 44, 12, 26]
    for idx, width in enumerate(column_widths, start=1):
        col_letter = ws.cell(row=1, column=idx).column_letter
        ws.column_dimensions[col_letter].width = width

    # Sheet petunjuk (sheet pertama tetap template 10 kolom baku)
    ws2 = wb.create_sheet("Petunjuk")
    petunjuk = [
        ["Kolom", "Wajib?", "Keterangan"],
        ["NID", "Ya", "Nomor Induk Pegawai (huruf/angka). Pegawai baru otomatis didaftarkan."],
        ["Nama_Pegawai", "Ya", "Nama lengkap pegawai."],
        ["Email_Korporat", "Ya untuk pegawai baru", "Tujuan email pengingat masa berlaku. Tidak boleh dipakai pegawai lain."],
        ["Kode_Jabatan", "Tidak", "Harus terdaftar di Master Kode Jabatan. Kosong = 'BELUM-DITENTUKAN'."],
        ["Kategori_Data", "Ya", "SERTIFIKASI atau PELATIHAN. Pelatihan tidak memiliki masa kedaluwarsa."],
        ["Kode_Sertifikasi", "Ya untuk SERTIFIKASI", "Harus terdaftar di Master Sertifikasi (3/5 tahun, atau SKK-TETAP-00 untuk Selamanya / Always Active)."],
        ["Nomor_Sertifikat", "Ya untuk SERTIFIKASI", "Sesuai yang tertera di dokumen."],
        ["Judul_Sertifikasi_Atau_Pelatihan", "Ya", "Judul sertifikat / pelatihan."],
        ["Tahun", "Ya", "4 digit (rentang wajar arsip FTP TDC: 2008–2027); untuk SERTIFIKASI harus sama dengan tahun tanggal terbit."],
        ["Tanggal_Terbit_Atau_Mulai", "Ya untuk SERTIFIKASI", "Format YYYY-MM-DD (boleh tanggal di tahun berjalan meskipun akhir tahun)."],
        ["Masa_Berlaku_Tahun (opsional)", "Tidak", "Kolom tambahan ke-11: 0 / 'SELAMANYA' / 'ALWAYS ACTIVE' (tanpa masa akhir), 3, atau 5 tahun."],
        ["Unit_Kerja (opsional)", "Tidak", "Kolom tambahan: unit kerja pegawai."],
        ["", "", ""],
        ["Aturan", "", "Baris dengan [Nama + NID + Judul + Tahun] yang sama di-SKIP (anti-duplikat)."],
        ["", "", "NID + Judul sama tetapi tanggal terbit LEBIH BARU = PERPANJANGAN (periode lama masuk riwayat)."],
        ["", "", "NID + Judul sama tetapi tanggal terbit LEBIH LAMA = disimpan sebagai ARSIP riwayat."],
        ["", "", "Gunakan tombol 'Pratinjau' di menu Bulk Import untuk melihat hasil per baris sebelum menyimpan."],
    ]
    for r in petunjuk:
        ws2.append(r)
    for col_idx in range(1, 4):
        ws2.cell(row=1, column=col_idx).fill = PLN_TEAL_FILL
        ws2.cell(row=1, column=col_idx).font = HEADER_FONT
    ws2.column_dimensions["A"].width = 34
    ws2.column_dimensions["B"].width = 22
    ws2.column_dimensions["C"].width = 100

    output = io.BytesIO()
    wb.save(output)
    output.seek(0)

    filename = "Template_Baku_Monitoring_TDC_PLN.xlsx"
    return Response(
        content=output.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'}
    )


# ==============================================================================
# 2. BULK IMPORT EXCEL (FASE 3: validasi per baris, dry-run, satu transaksi, perpanjangan otomatis)
# ==============================================================================

@router.post("/api/import/excel")
async def import_excel(
    file: UploadFile = File(...),
    dry_run: bool = Query(False, description="true = pratinjau saja (tidak menyimpan apa pun)"),
    mode: str = Query("auto", description="internal | external | auto"),
    current_user: Dict[str, Any] = Depends(require_admin_or_staff)
):
    """
    Import massal dengan dukungan Mode Internal ([Nama + NID + Judul + Tahun]) maupun
    Mode Eksternal ([Nama_Peserta + Judul_Pelatihan + Tahun] tanpa wajib NID/Unit).
    - dry_run=true  -> pratinjau hasil per baris (BARU / DUPLIKAT / PERPANJANGAN / ARSIP / ERROR), tidak ada yang disimpan.
    - dry_run=false -> menyimpan dalam satu transaksi; baris error dilaporkan dan dilewati.
    """
    from services.import_service import run_import
    content = await file.read()
    if len(content) > 4 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="Ukuran berkas maksimal 4 MB.")
    return run_import(content, file.filename or "import.xlsx", user=current_user, dry_run=dry_run, mode=mode)


@router.post("/api/import/excel/preview")
async def import_excel_preview(
    file: UploadFile = File(...),
    mode: str = Query("auto", description="internal | external | auto"),
    current_user: Dict[str, Any] = Depends(require_admin_or_staff)
):
    """Alias pratinjau (dry-run) agar mudah dipanggil dari UI."""
    from services.import_service import run_import
    content = await file.read()
    return run_import(content, file.filename or "import.xlsx", user=current_user, dry_run=True, mode=mode)


# ==============================================================================
# 3. EXPORT REKAPITULASI DATA KE EXCEL (.XLSX)
# ==============================================================================

@router.get("/api/export/excel")
def export_excel(
    tahun: Optional[int] = Query(None),
    kategori: Optional[str] = Query(None, pattern="^(SERTIFIKASI|PELATIHAN)$"),
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_report_access)
):
    """
    Export Rekapitulasi Data Sertifikasi & Pelatihan ke format Excel (.xlsx)
    """
    wb = Workbook()
    ws_default = wb.active

    # 1. Sheet Rekap Sertifikasi
    if not kategori or kategori == "SERTIFIKASI":
        ws_sert = wb.create_sheet(title="Rekap_Sertifikasi")
        headers_sert = [
            "ID", "NID", "Nama Pegawai", "Unit Kerja", "Email Korporat", "Kode Sertifikasi",
            "Resource Code", "Level SKP", "Peran SKP",
            "Nomor Sertifikat", "Judul Sertifikasi", "Tahun", "Tgl Terbit",
            "Tgl Expired", "Status", "Sisa Hari"
        ]
        ws_sert.append(headers_sert)

        for col_idx, _ in enumerate(headers_sert, start=1):
            cell = ws_sert.cell(row=1, column=col_idx)
            cell.fill = PLN_TEAL_FILL
            cell.font = HEADER_FONT

        from sqlalchemy.orm import joinedload
        query_sert = (db.query(Sertifikasi).join(Pegawai, Sertifikasi.id_pegawai == Pegawai.id_pegawai)
                      .options(joinedload(Sertifikasi.pegawai), joinedload(Sertifikasi.master_jenis))
                      .filter(Pegawai.deleted_at.is_(None)))
        if tahun:
            query_sert = query_sert.filter(Sertifikasi.tahun_sertifikasi == tahun)

        for s in query_sert.order_by(Sertifikasi.tgl_expired.asc()).all():
            perm = s.is_permanent() if hasattr(s, "is_permanent") else (s.tgl_expired and s.tgl_expired.year >= 9999)
            ws_sert.append([
                s.id_sertifikasi,
                s.pegawai.nid if s.pegawai else "",
                s.pegawai.nama_lengkap if s.pegawai else "",
                s.pegawai.unit_kerja if s.pegawai else "",
                s.pegawai.email_korporat if s.pegawai else "",
                s.master_jenis.kode_sertifikasi if s.master_jenis else "",
                s.resource_code or "-",
                s.level_skp or "-",
                s.peran_skp or "-",
                s.nomor_sertifikat,
                s.judul_sertifikasi,
                s.tahun_sertifikasi,
                s.tgl_terbit.isoformat() if s.tgl_terbit else "",
                "-" if perm else (s.tgl_expired.isoformat() if s.tgl_expired else ""),
                "ALWAYS ACTIVE" if perm else (Sertifikasi.hitung_status(s.tgl_expired) if s.tgl_expired else s.status_masa_berlaku),
                "-" if perm else s.hitung_sisa_hari()
            ])

    # 2. Sheet Rekap Pelatihan
    if not kategori or kategori == "PELATIHAN":
        ws_pel = wb.create_sheet(title="Rekap_Pelatihan")
        headers_pel = [
            "ID", "NID", "Nama Pegawai", "Judul Pelatihan",
            "Penyelenggara", "Tahun Pelaksanaan", "Status Masa Berlaku"
        ]
        ws_pel.append(headers_pel)

        for col_idx, _ in enumerate(headers_pel, start=1):
            cell = ws_pel.cell(row=1, column=col_idx)
            cell.fill = PLN_BLUE_FILL
            cell.font = HEADER_FONT

        from sqlalchemy.orm import joinedload as _jl
        query_pel = (db.query(Pelatihan).join(Pegawai, Pelatihan.id_pegawai == Pegawai.id_pegawai)
                     .options(_jl(Pelatihan.pegawai)).filter(Pegawai.deleted_at.is_(None)))
        if tahun:
            query_pel = query_pel.filter(Pelatihan.tahun_pelaksanaan == tahun)

        for p in query_pel.order_by(Pelatihan.tahun_pelaksanaan.desc()).all():
            ws_pel.append([
                p.id_pelatihan,
                p.pegawai.nid if p.pegawai else "",
                p.pegawai.nama_lengkap if p.pegawai else "",
                p.judul_pelatihan,
                p.penyelenggara or "",
                p.tahun_pelaksanaan,
                "NON-EXPIRED"
            ])

    # Hapus sheet default kosong jika sheet lain dibuat
    if "Sheet" in wb.sheetnames:
        wb.remove(wb["Sheet"])

    output = io.BytesIO()
    wb.save(output)
    output.seek(0)

    filename = f"Rekap_Monitoring_TDC_PLN_{tahun or 'Semua'}.xlsx"
    return Response(
        content=output.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'}
    )
