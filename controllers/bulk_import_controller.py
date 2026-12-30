# ============================================================================
# KATEGORI        : BACKEND CONTROLLER - BULK IMPORT & EXPORT EXCEL
# FUNGSI          : Unduh template baku Excel (10/17 kolom & eksternal), validasi
#                   dan eksekusi import Excel dry-run/TaskQueue, serta ekspor rekap .xlsx.
# CARI            : [CARI: bulk import excel, template excel import, export excel rekap, anti duplikat]
# TITIK UBAH UTAMA: download_template, import_excel, import_excel_preview, export_excel
# ============================================================================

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
import json
import re
from datetime import date, datetime
from typing import Any, Dict, Optional
from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Query, UploadFile, status
from fastapi.responses import Response
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from sqlalchemy import func
from sqlalchemy.orm import Session, contains_eager
from config.database import get_db
from models import KodeJabatan, Pegawai, MasterJenisSertifikasi, Sertifikasi, Pelatihan
from services.export_security import (
    MAX_EXPORT_ROWS,
    build_content_disposition,
    make_write_only_cell,
    sanitize_spreadsheet_row,
)
from services.nid_utils import format_email_display, format_nid_display, is_synthetic_nid
from services.rbac_middleware import require_admin_or_staff, require_report_access
from services.task_queue_backend import get_task_queue_backend
from services.upload_security import DEFAULT_MAX_UPLOAD_BYTES, read_upload_bytes_sync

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
    Mengunduh Template Excel Baku (.xlsx) via `Workbook(write_only=True)` + sanitasi formula.
    """
    from services.import_service import CERT_MANAGER_17_HEADERS, EXTERNAL_TEMPLATE_HEADERS
    wb = Workbook(write_only=True)
    fmt = (format or "").strip().lower()
    center_align = Alignment(horizontal="center", vertical="center")

    if fmt in ("external", "eksternal", "ext"):
        ws = wb.create_sheet(title="Template_Import_Eksternal")
        headers = list(EXTERNAL_TEMPLATE_HEADERS)
        for idx, width in enumerate([28, 34, 34, 18, 24, 46, 22, 18, 20, 26], start=1):
            ws.column_dimensions[get_column_letter(idx)].width = width
        ws.row_dimensions[1].height = 26
        ws.append([
            make_write_only_cell(ws, h, font=HEADER_FONT, fill=PLN_BLUE_FILL, alignment=center_align)
            for h in headers
        ])
        ws.append(sanitize_spreadsheet_row([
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
        ]))
        ws.append(sanitize_spreadsheet_row([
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
        ]))
        output = io.BytesIO()
        wb.save(output)
        return Response(
            content=output.getvalue(),
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": build_content_disposition("Template_Import_Sertifikat_Eksternal_TDC.xlsx")},
        )

    if fmt in ("cert_manager", "v3", "cert-slicer"):
        ws = wb.create_sheet(title="Manifest_Cert_Manager_v3")
        headers = list(CERT_MANAGER_17_HEADERS)
        for idx in range(1, len(headers) + 1):
            ws.column_dimensions[get_column_letter(idx)].width = 22
        ws.row_dimensions[1].height = 26
        ws.append([
            make_write_only_cell(ws, h, font=HEADER_FONT, fill=PLN_TEAL_FILL, alignment=center_align)
            for h in headers
        ])
        ws.append(sanitize_spreadsheet_row([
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
        ]))
        output = io.BytesIO()
        wb.save(output)
        return Response(
            content=output.getvalue(),
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": build_content_disposition("Template_Cert_Manager_v3_17Kolom.xlsx")},
        )

    ws = wb.create_sheet(title="Template_Import_TDC")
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
        "Tanggal_Terbit_Atau_Mulai",
    ]
    column_widths = [16, 28, 38, 18, 18, 20, 26, 44, 12, 26]
    for idx, width in enumerate(column_widths, start=1):
        ws.column_dimensions[get_column_letter(idx)].width = width
    ws.row_dimensions[1].height = 26
    ws.append([
        make_write_only_cell(ws, h, font=HEADER_FONT, fill=PLN_TEAL_FILL, alignment=center_align)
        for h in headers
    ])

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
            "2026-02-15",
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
            "2026-01-20",
        ],
    ]
    for r in sample_rows:
        ws.append(sanitize_spreadsheet_row(r))

    ws2 = wb.create_sheet("Petunjuk")
    ws2.column_dimensions["A"].width = 34
    ws2.column_dimensions["B"].width = 22
    ws2.column_dimensions["C"].width = 100
    petunjuk = [
        ["Kolom", "Wajib?", "Keterangan"],
        ["NID", "Ya (atau kosong/'-' untuk Tanpa NID)", "Nomor Induk Pegawai (huruf/angka). Untuk pegawai internal tanpa NID, kosongkan atau isi '-' / 'NON-NID' (otomatis dibuatkan kunci sintetis internal)."],
        ["Nama_Pegawai", "Ya", "Nama lengkap pegawai."],
        ["Email_Korporat", "Ya untuk pegawai ber-NID baru", "Tujuan email pengingat masa berlaku. Boleh kosong untuk pegawai internal tanpa NID (tidak dikirimi pengingat email)."],
        ["Kode_Jabatan", "Tidak", "Harus terdaftar di Master Kode Jabatan. Kosong = 'BELUM-DITENTUKAN'."],
        ["Kategori_Data", "Ya", "SERTIFIKASI atau PELATIHAN. Pelatihan tidak memiliki masa kedaluwarsa."],
        ["Kode_Sertifikasi", "Ya untuk SERTIFIKASI", "Harus terdaftar di Master Sertifikasi (3/5 tahun, atau SKK-TETAP-00 untuk Selamanya / Always Active)."],
        ["Nomor_Sertifikat", "Ya untuk SERTIFIKASI", "Sesuai yang tertera di dokumen."],
        ["Judul_Sertifikasi_Atau_Pelatihan", "Ya", "Judul sertifikat / pelatihan."],
        ["Tahun", "Ya", "4 digit (rentang wajar: 1980–2027); untuk SERTIFIKASI harus sama dengan tahun tanggal terbit. Urutan tahun import bebas (tidak harus dari tahun awal)."],
        ["Tanggal_Terbit_Atau_Mulai", "Ya untuk SERTIFIKASI", "Format YYYY-MM-DD (boleh tanggal di tahun berjalan meskipun akhir tahun)."],
        ["Masa_Berlaku_Tahun (opsional)", "Tidak", "Kolom tambahan ke-11: 0 / 'SELAMANYA' / 'ALWAYS ACTIVE' (tanpa masa akhir), 3, atau 5 tahun."],
        ["Unit_Kerja (opsional)", "Tidak", "Kolom tambahan: unit kerja pegawai."],
        ["", "", ""],
        ["Aturan", "", "Baris dengan [Nama + NID + Judul + Tahun] yang sama di-SKIP (anti-duplikat)."],
        ["", "", "NID + Judul sama tetapi tanggal terbit LEBIH BARU = PERPANJANGAN (periode lama masuk riwayat)."],
        ["", "", "NID + Judul sama tetapi tanggal terbit LEBIH LAMA = disimpan sebagai ARSIP riwayat."],
        ["", "", "Gunakan tombol 'Pratinjau' di menu Bulk Import untuk melihat hasil per baris sebelum menyimpan."],
    ]
    ws2.append([
        make_write_only_cell(ws2, h, font=HEADER_FONT, fill=PLN_TEAL_FILL)
        for h in petunjuk[0]
    ])
    for r in petunjuk[1:]:
        ws2.append(sanitize_spreadsheet_row(r))

    output = io.BytesIO()
    wb.save(output)
    filename = "Template_Baku_Monitoring_TDC_PLN.xlsx"
    return Response(
        content=output.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": build_content_disposition(filename)},
    )


# ==============================================================================
# 2. BULK IMPORT EXCEL (FASE 3: validasi per baris, dry-run, satu transaksi, perpanjangan otomatis)
# ==============================================================================

_MAX_ROW_OVERRIDES_BYTES = 128_000
_MAX_ROW_OVERRIDES_COUNT = 5_000
_OVERRIDE_NID_RE = re.compile(r"^[A-Z0-9][A-Z0-9.\-]{2,29}$")
RESTORE_NON_NID_TOKEN = "__RESTORE_NON_NID__"


def _parse_row_overrides(raw: Optional[str]) -> Dict[str, str]:
    """Validasi ketat JSON map `{ "<nomor_baris>": "<TARGET_NID atau __RESTORE_NON_NID__>" }` (fail-closed)."""
    if raw is None or not raw.strip():
        return {}
    if len(raw.encode("utf-8")) > _MAX_ROW_OVERRIDES_BYTES:
        raise HTTPException(status_code=400, detail="Payload row_overrides melebihi batas ukuran (128 KB).")
    try:
        parsed = json.loads(raw)
    except Exception:
        raise HTTPException(status_code=400, detail="Format row_overrides bukan JSON yang valid.")
    if not isinstance(parsed, dict):
        raise HTTPException(status_code=400, detail="row_overrides harus berupa JSON object map { baris: target }.")
    if len(parsed) > _MAX_ROW_OVERRIDES_COUNT:
        raise HTTPException(status_code=400, detail=f"Jumlah entri row_overrides melebihi batas ({_MAX_ROW_OVERRIDES_COUNT}).")

    clean: Dict[str, str] = {}
    for k, v in parsed.items():
        ks = str(k).strip()
        if not ks.isdigit() or int(ks) < 1:
            raise HTTPException(status_code=400, detail=f"Nomor baris override '{ks}' tidak valid.")
        if not isinstance(v, str):
            raise HTTPException(status_code=400, detail=f"Nilai override untuk baris {ks} harus berupa string.")
        vs = v.strip().upper()
        if vs == RESTORE_NON_NID_TOKEN:
            clean[str(int(ks))] = RESTORE_NON_NID_TOKEN
            continue
        if not _OVERRIDE_NID_RE.fullmatch(vs) or is_synthetic_nid(vs):
            raise HTTPException(
                status_code=400,
                detail=f"Target override '{vs}' pada baris {ks} tidak valid (wajib NID resmi atau {RESTORE_NON_NID_TOKEN}).",
            )
        clean[str(int(ks))] = vs
    return clean


@router.post("/api/import/excel")
def import_excel(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    dry_run: bool = Query(False, description="true = pratinjau saja (tidak menyimpan apa pun)"),
    mode: str = Query("auto", description="internal | external | auto"),
    async_job: bool = Query(False, description="true = jalankan import di TaskQueue secara asinkron"),
    row_overrides: Optional[str] = Form(None),
    current_user: Dict[str, Any] = Depends(require_admin_or_staff)
):
    """
    Import massal dengan dukungan Mode Internal ([Nama + NID + Judul + Tahun]) maupun
    Mode Eksternal ([Nama_Peserta + Judul_Pelatihan + Tahun] tanpa wajib NID/Unit).
    - Streaming 64 KB chunk reader rejecting > 4 MB BEFORE full RAM load.
    """
    from services.import_service import run_import
    overrides = _parse_row_overrides(row_overrides)
    content = read_upload_bytes_sync(file, max_bytes=DEFAULT_MAX_UPLOAD_BYTES)
    fname = file.filename or "import.xlsx"
    queue = get_task_queue_backend()
    if async_job and not dry_run:
        job_id = queue.enqueue(
            run_import,
            content,
            fname,
            user=current_user,
            dry_run=False,
            mode=mode,
            row_overrides=overrides,
            background_tasks=background_tasks,
            task_name="bulk_import_excel",
            owner_user_id=current_user.get("id_user"),
        )
        return {"status": "queued", "job_id": job_id, "message": "Import Excel dijadwalkan di TaskQueue."}
    _, res = queue.run_tracked(
        run_import,
        content,
        fname,
        user=current_user,
        dry_run=dry_run,
        mode=mode,
        row_overrides=overrides,
        task_name="bulk_import_excel_preview" if dry_run else "bulk_import_excel",
        owner_user_id=current_user.get("id_user"),
    )
    return res


@router.post("/api/import/excel/preview")
def import_excel_preview(
    file: UploadFile = File(...),
    mode: str = Query("auto", description="internal | external | auto"),
    row_overrides: Optional[str] = Form(None),
    current_user: Dict[str, Any] = Depends(require_admin_or_staff)
):
    """Alias pratinjau (dry-run) agar mudah dipanggil dari UI."""
    from services.import_service import run_import
    overrides = _parse_row_overrides(row_overrides)
    content = read_upload_bytes_sync(file, max_bytes=DEFAULT_MAX_UPLOAD_BYTES)
    return run_import(
        content,
        file.filename or "import.xlsx",
        user=current_user,
        dry_run=True,
        mode=mode,
        row_overrides=overrides,
    )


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
    Export Rekapitulasi Data Sertifikasi & Pelatihan ke format Excel (.xlsx) via `write_only=True` + sanitasi sel formula.
    """
    wb = Workbook(write_only=True)

    # 1. Sheet Rekap Sertifikasi
    if not kategori or kategori == "SERTIFIKASI":
        ws_sert = wb.create_sheet(title="Rekap_Sertifikasi")
        headers_sert = [
            "ID", "NID", "Nama Pegawai", "Unit Kerja", "Email Korporat", "Kode Sertifikasi",
            "Resource Code", "Level SKP", "Peran SKP",
            "Nomor Sertifikat", "Judul Sertifikasi", "Tahun", "Tgl Terbit",
            "Tgl Expired", "Status", "Sisa Hari",
        ]
        ws_sert.append([
            make_write_only_cell(ws_sert, h, font=HEADER_FONT, fill=PLN_TEAL_FILL)
            for h in headers_sert
        ])

        query_sert = (
            db.query(Sertifikasi)
            .join(Pegawai, Sertifikasi.id_pegawai == Pegawai.id_pegawai)
            .outerjoin(KodeJabatan, Pegawai.id_jabatan == KodeJabatan.id_jabatan)
            .outerjoin(MasterJenisSertifikasi, Sertifikasi.id_jenis_sertifikasi == MasterJenisSertifikasi.id_jenis_sertifikasi)
            .options(
                contains_eager(Sertifikasi.pegawai).contains_eager(Pegawai.jabatan),
                contains_eager(Sertifikasi.master_jenis),
            )
            .filter(Pegawai.deleted_at.is_(None), Sertifikasi.deleted_at.is_(None))
        )
        if tahun:
            query_sert = query_sert.filter(Sertifikasi.tahun_sertifikasi == tahun)

        for s in query_sert.order_by(Sertifikasi.tgl_expired.asc()).limit(MAX_EXPORT_ROWS).all():
            perm = s.is_permanent() if hasattr(s, "is_permanent") else (s.tgl_expired and s.tgl_expired.year >= 9999)
            ws_sert.append(sanitize_spreadsheet_row([
                s.id_sertifikasi,
                format_nid_display(s.pegawai.nid, "-") if s.pegawai else "-",
                s.pegawai.nama_lengkap if s.pegawai else "",
                s.pegawai.unit_kerja if s.pegawai else "",
                format_email_display(s.pegawai.email_korporat, "-") if s.pegawai else "-",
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
                "-" if perm else s.hitung_sisa_hari(),
            ]))

    # 2. Sheet Rekap Pelatihan
    if not kategori or kategori == "PELATIHAN":
        ws_pel = wb.create_sheet(title="Rekap_Pelatihan")
        headers_pel = [
            "ID", "NID", "Nama Pegawai", "Judul Pelatihan",
            "Penyelenggara", "Tahun Pelaksanaan", "Status Masa Berlaku",
        ]
        ws_pel.append([
            make_write_only_cell(ws_pel, h, font=HEADER_FONT, fill=PLN_BLUE_FILL)
            for h in headers_pel
        ])

        query_pel = (
            db.query(Pelatihan)
            .join(Pegawai, Pelatihan.id_pegawai == Pegawai.id_pegawai)
            .outerjoin(KodeJabatan, Pegawai.id_jabatan == KodeJabatan.id_jabatan)
            .options(contains_eager(Pelatihan.pegawai).contains_eager(Pegawai.jabatan))
            .filter(Pegawai.deleted_at.is_(None), Pelatihan.deleted_at.is_(None))
        )
        if tahun:
            query_pel = query_pel.filter(Pelatihan.tahun_pelaksanaan == tahun)

        for p in query_pel.order_by(Pelatihan.tahun_pelaksanaan.desc()).limit(MAX_EXPORT_ROWS).all():
            ws_pel.append(sanitize_spreadsheet_row([
                p.id_pelatihan,
                format_nid_display(p.pegawai.nid, "-") if p.pegawai else "-",
                p.pegawai.nama_lengkap if p.pegawai else "",
                p.judul_pelatihan,
                p.penyelenggara or "",
                p.tahun_pelaksanaan,
                "NON-EXPIRED",
            ]))

    output = io.BytesIO()
    wb.save(output)
    filename = f"Rekap_Monitoring_TDC_PLN_{tahun or 'Semua'}.xlsx"
    return Response(
        content=output.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": build_content_disposition(filename)},
    )
