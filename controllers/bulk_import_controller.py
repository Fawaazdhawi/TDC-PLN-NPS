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
def download_template():
    """
    Mengunduh Template Excel Baku (.xlsx) untuk Ingestion Masal TDC
    Header 10 Kolom Wajib Standar TDC:
    1. NID | 2. Nama_Pegawai | 3. Email_Korporat | 4. Kode_Jabatan | 5. Kategori_Data
    6. Kode_Sertifikasi | 7. Nomor_Sertifikat | 8. Judul_Sertifikasi_Atau_Pelatihan | 9. Tahun | 10. Tanggal_Terbit_Atau_Mulai
    """
    wb = Workbook()
    ws = wb.active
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
# 2. BULK IMPORT EXCEL DENGAN DEDUPLIKASI 4 PARAMETER
# ==============================================================================

@router.post("/api/import/excel")
async def import_excel(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_admin_or_staff)
):
    """
    Parser Bulk Ingestion Excel dengan Validasi Anti-Duplikat 4 Parameter:
    [Nama Pegawai + NID + Judul + Tahun]
    """
    if not file.filename.lower().endswith((".xlsx", ".xls", ".csv")):
        raise HTTPException(
            status_code=400,
            detail="Berkas tidak valid. Harap mengunggah file spreadsheet Excel (.xlsx) atau CSV (.csv)."
        )

    content = await file.read()
    if file.filename.lower().endswith(".csv"):
        import csv
        text_content = content.decode("utf-8-sig", errors="replace")
        csv_reader = list(csv.reader(io.StringIO(text_content)))
        wb = Workbook()
        ws = wb.active
        for r_row in csv_reader:
            ws.append(r_row)
    else:
        try:
            wb = load_workbook(filename=io.BytesIO(content), data_only=True)
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"Gagal membaca file Excel: {str(e)}")

    ws = wb.active
    if not ws:
        raise HTTPException(status_code=400, detail="Sheet Excel kosong.")

    # Validasi Header Row 1
    row1 = [str(cell.value or "").strip().lower() for cell in ws[1]]
    required_keywords = ["nid", "nama", "kategori", "tahun"]
    has_valid_headers = all(any(kw in h for h in row1) for kw in required_keywords)

    if not has_valid_headers:
        raise HTTPException(
            status_code=400,
            detail="Format header kolom tidak sesuai template baku TDC. Harap gunakan tombol Download Template."
        )

    total_rows_read = 0
    inserted_count = 0
    skipped_duplicates_count = 0
    skipped_details = []

    # Baca baris demi baris mulai baris 2
    for row_idx, row in enumerate(ws.iter_rows(min_row=2, values_only=True), start=2):
        if not row or not any(row):
            continue

        nid_val = str(row[0] or "").strip()
        nama_val = str(row[1] or "").strip()
        email_val = str(row[2] or "").strip()
        kode_jabatan_val = str(row[3] or "").strip()
        kategori_val = str(row[4] or "SERTIFIKASI").strip().upper()
        kode_sert_val = str(row[5] or "").strip()
        nomor_sert_val = str(row[6] or "").strip()
        judul_val = str(row[7] or "").strip()
        tahun_val_raw = row[8]
        tgl_val_raw = row[9]
        masa_berlaku_raw = row[10] if len(row) > 10 else None

        if not nid_val or not nama_val or not judul_val:
            continue

        total_rows_read += 1

        # Parsing Tahun
        try:
            tahun_val = int(tahun_val_raw)
        except (ValueError, TypeError):
            tahun_val = date.today().year

        # Parsing Tanggal Terbit / Mulai
        if isinstance(tgl_val_raw, (date, datetime)):
            tgl_terbit_val = tgl_val_raw.date() if isinstance(tgl_val_raw, datetime) else tgl_val_raw
        elif isinstance(tgl_val_raw, str) and tgl_val_raw.strip():
            try:
                tgl_terbit_val = datetime.strptime(tgl_val_raw.strip(), "%Y-%m-%d").date()
            except ValueError:
                tgl_terbit_val = date.today()
        else:
            tgl_terbit_val = date.today()

        # 1. Cari atau Buat Pegawai
        pegawai = db.query(Pegawai).filter(Pegawai.nid == nid_val.upper()).first()
        if not pegawai:
            id_jbt = 1
            if kode_jabatan_val:
                jbt = db.query(KodeJabatan).filter(KodeJabatan.kode_jabatan == kode_jabatan_val.upper()).first()
                if jbt:
                    id_jbt = jbt.id_jabatan

            default_email = email_val.lower() if email_val else f"{nid_val.lower()}@plnnusantarapower.co.id"

            pegawai = Pegawai(
                nid=nid_val.upper(),
                nama_lengkap=nama_val,
                id_jabatan=id_jbt,
                email_korporat=default_email,
                unit_kerja="Unit Pelaksana TDC / Pembangkitan",
                status_aktif=1
            )
            db.add(pegawai)
            db.commit()
            db.refresh(pegawai)
        else:
            updated = False
            if nama_val and pegawai.nama_lengkap != nama_val:
                pegawai.nama_lengkap = nama_val
                updated = True
            if email_val and pegawai.email_korporat != email_val.lower():
                pegawai.email_korporat = email_val.lower()
                updated = True
            if updated:
                db.commit()
                db.refresh(pegawai)

        id_pegawai = pegawai.id_pegawai

        # 2. VALIDASI ANTI-DUPLIKAT 4 PARAMETER: [Nama Pegawai + NID + Judul + Tahun]
        if kategori_val == "SERTIFIKASI":
            existing_sert = db.query(Sertifikasi).filter(
                Sertifikasi.id_pegawai == id_pegawai,
                func.lower(Sertifikasi.judul_sertifikasi) == judul_val.strip().lower(),
                Sertifikasi.tahun_sertifikasi == tahun_val
            ).first()

            if existing_sert:
                skipped_duplicates_count += 1
                skipped_details.append({
                    "nid": nid_val.upper(),
                    "nama": nama_val,
                    "judul": judul_val,
                    "tahun": tahun_val,
                    "reason": "Duplikat [Nama + NID + Judul + Tahun]"
                })
                continue  # SKIP: JANGAN INSERT & JANGAN TIMPA

            # Ambil masa berlaku 3 atau 5 tahun dari master jenis sertifikasi atau kolom Excel
            id_master = 1
            masa_tahun = 3
            if kode_sert_val:
                master = db.query(MasterJenisSertifikasi).filter(
                    MasterJenisSertifikasi.kode_sertifikasi == kode_sert_val.upper()
                ).first()
                if master:
                    id_master = master.id_jenis_sertifikasi
                    masa_tahun = master.masa_berlaku_tahun

            # Jika penginput mencantumkan durasi eksplisit (3 atau 5) di kolom ke-11 Excel:
            if masa_berlaku_raw is not None:
                try:
                    dur_val = int(str(masa_berlaku_raw).strip())
                    if dur_val in (3, 5):
                        masa_tahun = dur_val
                except (ValueError, TypeError):
                    pass

            try:
                tgl_exp = tgl_terbit_val.replace(year=tgl_terbit_val.year + masa_tahun)
            except ValueError:
                tgl_exp = tgl_terbit_val.replace(month=2, day=28, year=tgl_terbit_val.year + masa_tahun)

            status_exp = Sertifikasi.hitung_status(tgl_exp)

            new_sert = Sertifikasi(
                id_pegawai=id_pegawai,
                id_jenis_sertifikasi=id_master,
                nomor_sertifikat=nomor_sert_val or f"SERT-{nid_val}-{tahun_val}",
                judul_sertifikasi=judul_val,
                tahun_sertifikasi=tahun_val,
                tgl_terbit=tgl_terbit_val,
                tgl_expired=tgl_exp,
                status_masa_berlaku=status_exp,
                file_pdf_path=None
            )
            db.add(new_sert)
            db.commit()
            inserted_count += 1

        else:
            # KATEGORI: PELATIHAN (NON-EXPIRED)
            existing_pelatihan = db.query(Pelatihan).filter(
                Pelatihan.id_pegawai == id_pegawai,
                func.lower(Pelatihan.judul_pelatihan) == judul_val.strip().lower(),
                Pelatihan.tahun_pelaksanaan == tahun_val
            ).first()

            if existing_pelatihan:
                skipped_duplicates_count += 1
                skipped_details.append({
                    "nid": nid_val.upper(),
                    "nama": nama_val,
                    "judul": judul_val,
                    "tahun": tahun_val,
                    "reason": "Duplikat [Nama + NID + Judul + Tahun]"
                })
                continue

            new_pelatihan = Pelatihan(
                id_pegawai=id_pegawai,
                judul_pelatihan=judul_val,
                penyelenggara="Divisi TDC PT PLN NPS",
                tahun_pelaksanaan=tahun_val,
                tgl_mulai=tgl_terbit_val,
                tgl_selesai=tgl_terbit_val,
                file_sertifikat_path=None,
                is_non_expired=1
            )
            db.add(new_pelatihan)
            db.commit()
            inserted_count += 1

    # Response JSON Sesuai Kontrak Bagian 4 Integrasi
    return {
        "status": "success",
        "total_rows_read": total_rows_read,
        "inserted_count": inserted_count,
        "skipped_duplicates_count": skipped_duplicates_count,
        "skipped_details": skipped_details
    }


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
            "ID", "NID", "Nama Pegawai", "Email Korporat", "Kode Sertifikasi",
            "Nomor Sertifikat", "Judul Sertifikasi", "Tahun", "Tgl Terbit",
            "Tgl Expired", "Status", "Sisa Hari"
        ]
        ws_sert.append(headers_sert)

        for col_idx, _ in enumerate(headers_sert, start=1):
            cell = ws_sert.cell(row=1, column=col_idx)
            cell.fill = PLN_TEAL_FILL
            cell.font = HEADER_FONT

        query_sert = db.query(Sertifikasi)
        if tahun:
            query_sert = query_sert.filter(Sertifikasi.tahun_sertifikasi == tahun)

        for s in query_sert.order_by(Sertifikasi.tgl_expired.asc()).all():
            ws_sert.append([
                s.id_sertifikasi,
                s.pegawai.nid if s.pegawai else "",
                s.pegawai.nama_lengkap if s.pegawai else "",
                s.pegawai.email_korporat if s.pegawai else "",
                s.master_jenis.kode_sertifikasi if s.master_jenis else "",
                s.nomor_sertifikat,
                s.judul_sertifikasi,
                s.tahun_sertifikasi,
                s.tgl_terbit.isoformat() if s.tgl_terbit else "",
                s.tgl_expired.isoformat() if s.tgl_expired else "",
                s.status_masa_berlaku,
                s.hitung_sisa_hari()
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

        query_pel = db.query(Pelatihan)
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
