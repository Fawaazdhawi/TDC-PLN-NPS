# ============================================================================
# KATEGORI        : CLI - GENERATOR TEMPLATE EXCEL SAMPEL
# FUNGSI          : Membuat berkas contoh Excel 2-sheet (data import + panduan)
#                   untuk uji coba fitur bulk ingestion Monitoring ke data_uji/.
# CARI            : [CARI: contoh excel, template import sampel, data_uji excel]
# TITIK UBAH UTAMA: generate_sample_excel
# ============================================================================

import os
import sys
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

# Membangun workbook Excel 2-sheet (8 baris valid + 2 baris uji duplikat + sheet petunjuk pengisian)
def generate_sample_excel(output_path: str = ""):
    wb = Workbook()
    
    # =========================================================================
    # SHEET 1: DATA IMPORT (Siap Di-upload ke Web Vercel)
    # =========================================================================
    ws_data = wb.active
    ws_data.title = "Template_Import_TDC"
    ws_data.views.sheetView[0].showGridLines = True

    # Styling Palette
    PLN_PRIMARY = "035B71"       # Teal Korporat PLN
    PLN_ACCENT = "0078C1"        # Biru Terang PLN
    HEADER_FILL = PatternFill(start_color=PLN_PRIMARY, end_color=PLN_PRIMARY, fill_type="solid")
    SUBHEADER_FILL = PatternFill(start_color="E6F4F8", end_color="E6F4F8", fill_type="solid")
    DUPE_FILL = PatternFill(start_color="FEE2E2", end_color="FEE2E2", fill_type="solid") # Merah muda untuk uji duplikat
    
    FONT_HEADER = Font(name="Segoe UI", size=11, bold=True, color="FFFFFF")
    FONT_REGULAR = Font(name="Segoe UI", size=10)
    FONT_BOLD = Font(name="Segoe UI", size=10, bold=True)
    FONT_ITALIC_MUTED = Font(name="Segoe UI", size=9, italic=True, color="6B7280")
    FONT_DUPE = Font(name="Segoe UI", size=10, color="991B1B", italic=True)

    BORDER_THIN = Border(
        left=Side(style='thin', color='D1D5DB'),
        right=Side(style='thin', color='D1D5DB'),
        top=Side(style='thin', color='D1D5DB'),
        bottom=Side(style='thin', color='D1D5DB')
    )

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

    ws_data.append(headers)
    ws_data.row_dimensions[1].height = 28

    for col_idx in range(1, len(headers) + 1):
        cell = ws_data.cell(row=1, column=col_idx)
        cell.fill = HEADER_FILL
        cell.font = FONT_HEADER
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

    # Dataset Contoh: 8 Data Valid + 2 Data Uji Duplikasi (Total 10 Baris)
    rows = [
        # 1. Sertifikasi 3 Tahun (Teknik)
        [
            "9610005E", "Bambang Pamungkas", "bambang.pamungkas@plnnusantarapower.co.id",
            "JBT-KIT-01", "SERTIFIKASI", "SKT-KIT-01", "No. 312/DJK/2026",
            "Sertifikasi Operator Pembangkit Listrik Tenaga Gas", 2026, "2026-03-15"
        ],
        # 2. Sertifikasi 5 Tahun (K3 Spesialis)
        [
            "9710006F", "Siti Nurhaliza", "siti.nurhaliza@plnnusantarapower.co.id",
            "JBT-TDC-02", "SERTIFIKASI", "SKK-KON-05", "No. 884/BNSP-K3/2026",
            "Sertifikasi Ahli K3 Konstruksi Madya & Proteksi Bahaya", 2026, "2026-02-10"
        ],
        # 3. Sertifikasi 3 Tahun (Energi Terbarukan)
        [
            "9810007G", "Fikri Maulana", "fikri.maulana@plnnusantarapower.co.id",
            "JBT-TDC-03", "SERTIFIKASI", "SKT-EBT-03", "No. 541/LSP-EBT/2026",
            "Sertifikasi Inspektur Pembangkit Listrik Tenaga Surya (PLTS)", 2026, "2026-01-25"
        ],
        # 4. Pelatihan Non-Expired (Internal Diklat)
        [
            "9610005E", "Bambang Pamungkas", "bambang.pamungkas@plnnusantarapower.co.id",
            "JBT-KIT-01", "PELATIHAN", "", "PLT-TDC-2026-015",
            "Pelatihan Root Cause Analysis & Preventive Maintenance Generator", 2026, "2026-02-01"
        ],
        # 5. Pelatihan Non-Expired (Soft Skills & Manajemen)
        [
            "9710006F", "Siti Nurhaliza", "siti.nurhaliza@plnnusantarapower.co.id",
            "JBT-TDC-02", "PELATIHAN", "", "PLT-TDC-2026-020",
            "Workshop Manajemen Risiko Operasional & Audit K3", 2026, "2026-01-18"
        ],
        # 6. Sertifikasi 5 Tahun (Managerial / Cyber Security)
        [
            "9910008H", "Dimas Setiawan", "dimas.setiawan@plnnusantarapower.co.id",
            "JBT-MGT-01", "SERTIFIKASI", "SKK-KON-05", "No. 902/BSSN/2026",
            "Sertifikasi Chief Information Security Officer (CISO) Kelistrikan", 2026, "2026-04-01"
        ],
        # 7. Pelatihan Non-Expired (Digitalisasi)
        [
            "9910008H", "Dimas Setiawan", "dimas.setiawan@plnnusantarapower.co.id",
            "JBT-MGT-01", "PELATIHAN", "", "PLT-TDC-2026-033",
            "Pelatihan AI Predictive Maintenance untuk Turbin Uap", 2026, "2026-03-05"
        ],
        # 8. Sertifikasi 3 Tahun (Instrumentasi & Kontrol)
        [
            "9410009I", "Ratna Sari Dewi", "ratna.sari@plnnusantarapower.co.id",
            "JBT-KIT-02", "SERTIFIKASI", "SKT-KIT-02", "No. 409/DJK-INS/2026",
            "Sertifikasi Pemeliharaan Sistem Kontrol DCS Pembangkit", 2026, "2026-01-10"
        ],
        # =====================================================================
        # 9. CONTOH UJI DUPLIKAT A: Identik dengan Baris #2 (Siti Nurhaliza)
        # Sistem akan OTOMATIS men-SKIP baris ini karena Nama + NID + Judul + Tahun SAMA!
        # =====================================================================
        [
            "9710006F", "Siti Nurhaliza", "siti.nurhaliza@plnnusantarapower.co.id",
            "JBT-TDC-02", "SERTIFIKASI", "SKK-KON-05", "No. 884/BNSP-K3/2026-DUP",
            "Sertifikasi Ahli K3 Konstruksi Madya & Proteksi Bahaya", 2026, "2026-02-10"
        ],
        # =====================================================================
        # 10. CONTOH UJI DUPLIKAT B: Identik dengan Baris #4 (Pelatihan Bambang)
        # Sistem akan OTOMATIS men-SKIP baris ini karena Nama + NID + Judul + Tahun SAMA!
        # =====================================================================
        [
            "9610005E", "Bambang Pamungkas", "bambang.pamungkas@plnnusantarapower.co.id",
            "JBT-KIT-01", "PELATIHAN", "", "PLT-TDC-2026-015-DUP",
            "Pelatihan Root Cause Analysis & Preventive Maintenance Generator", 2026, "2026-02-01"
        ]
    ]

    for row_idx, r in enumerate(rows, start=2):
        ws_data.append(r)
        ws_data.row_dimensions[row_idx].height = 22
        is_dupe_test = (row_idx in [10, 11]) # Baris 9 dan 10 data (row_idx 10 dan 11 di Excel)
        
        for col_idx in range(1, len(headers) + 1):
            cell = ws_data.cell(row=row_idx, column=col_idx)
            cell.font = FONT_DUPE if is_dupe_test else FONT_REGULAR
            cell.border = BORDER_THIN
            if is_dupe_test:
                cell.fill = DUPE_FILL
            
            # Alignments
            if col_idx in [1, 4, 5, 6, 9, 10]:
                cell.alignment = Alignment(horizontal="center", vertical="center")
            else:
                cell.alignment = Alignment(horizontal="left", vertical="center")

    # Atur Lebar Kolom Otomatis yang Nyaman Dibaca
    col_widths = {
        1: 15,  # NID
        2: 24,  # Nama_Pegawai
        3: 38,  # Email_Korporat
        4: 16,  # Kode_Jabatan
        5: 16,  # Kategori_Data
        6: 18,  # Kode_Sertifikasi
        7: 24,  # Nomor_Sertifikat
        8: 48,  # Judul_Sertifikasi_Atau_Pelatihan
        9: 10,  # Tahun
        10: 20  # Tanggal_Terbit_Atau_Mulai
    }
    for col_idx, width in col_widths.items():
        ws_data.column_dimensions[get_column_letter(col_idx)].width = width

    # =========================================================================
    # SHEET 2: PETUNJUK & ATURAN BISNIS (GUIDE SHEET)
    # =========================================================================
    ws_guide = wb.create_sheet(title="Petunjuk_Pengisian")
    ws_guide.views.sheetView[0].showGridLines = True

    guide_title = "PANDUAN RESMI BULK INGESTION DATA SERTIFIKASI & PELATIHAN DIVISI TDC PLN NPS"
    ws_guide.merge_cells("A1:G1")
    title_cell = ws_guide.cell(row=1, column=1, value=guide_title)
    title_cell.font = Font(name="Segoe UI", size=13, bold=True, color="035B71")
    title_cell.alignment = Alignment(horizontal="left", vertical="center")
    ws_guide.row_dimensions[1].height = 32

    rules = [
        ("1. Format Berkas", "Wajib menggunakan format spreadsheet Microsoft Excel (.xlsx). Header 10 kolom pada baris 1 dilarang diubah urutannya."),
        ("2. NID Pegawai", "Nomor Induk Dinas unik pegawai PLN (contoh: 9610005E). Jika NID belum ada di sistem, sistem otomatis mendaftarkannya."),
        ("3. Email Korporat", "Wajib berformat email korporat resmi (contoh: nama.pegawai@plnnusantarapower.co.id). Digunakan untuk pengiriman notifikasi pengingat otomatis (H-60, H-30, H-7) ke inbox pegawai."),
        ("4. Kategori Data", "Pilih salah satu: 'SERTIFIKASI' (memiliki masa berlaku 3/5 tahun) atau 'PELATIHAN' (non-expired / tanpa tanggal kadaluarsa)."),
        ("5. Kode Sertifikasi", "Jika Kategori 'SERTIFIKASI', isi dengan kode referensi (misal SKT-KIT-01 untuk 3 tahun atau SKK-KON-05 untuk 5 tahun). Jika Kategori 'PELATIHAN', kolom ini dikosongkan."),
        ("6. Tahun", "Tahun pelaksanaan sertifikasi/pelatihan (4 digit integer, misal: 2026)."),
        ("7. Tanggal Terbit/Mulai", "Format standar YYYY-MM-DD (contoh: 2026-03-15)."),
        ("8. Logika Anti-Duplikat (4 Parameter)", "Sistem mengecek kombinasi 4 Parameter: [Nama Pegawai + NID + Judul + Tahun]. Jika ada baris dengan 4 data ini sama persis (baik di dalam Excel maupun terhadap data di database), baris tersebut OTOMATIS DI-SKIP (tidak akan merusak/menimpa data yang ada)."),
        ("9. Kenapa Email Tidak Masuk 4 Parameter Duplikat?", "Karena NID adalah Primary Key unik pegawai. Email korporat seorang pegawai dapat mengalami perubahan alias, migrasi domain, atau typo. Jika Email dimasukkan ke parameter cek kembar, sertifikat yang sama bisa terduplikasi hanya karena typo pada email. Oleh karena itu, 4 parameter bisnis murni [Nama + NID + Judul + Tahun] adalah acuan baku terbaik.")
    ]

    ws_guide.cell(row=3, column=1, value="No").font = FONT_BOLD
    ws_guide.cell(row=3, column=2, value="Aspek Aturan").font = FONT_BOLD
    ws_guide.cell(row=3, column=3, value="Penjelasan Rinci Standar TDC PT PLN NPS").font = FONT_BOLD

    for c in range(1, 4):
        cell = ws_guide.cell(row=3, column=c)
        cell.fill = SUBHEADER_FILL
        cell.border = BORDER_THIN
        cell.alignment = Alignment(horizontal="center" if c == 1 else "left", vertical="center")
    ws_guide.row_dimensions[3].height = 24

    for idx, (aspect, explanation) in enumerate(rules, start=1):
        r_num = idx + 3
        c1 = ws_guide.cell(row=r_num, column=1, value=idx)
        c2 = ws_guide.cell(row=r_num, column=2, value=aspect)
        c3 = ws_guide.cell(row=r_num, column=3, value=explanation)
        
        c1.alignment = Alignment(horizontal="center", vertical="top")
        c2.alignment = Alignment(horizontal="left", vertical="top")
        c3.alignment = Alignment(horizontal="left", vertical="top", wrap_text=True)

        c1.font = FONT_REGULAR
        c2.font = FONT_BOLD
        c3.font = FONT_REGULAR

        c1.border = BORDER_THIN
        c2.border = BORDER_THIN
        c3.border = BORDER_THIN
        ws_guide.row_dimensions[r_num].height = 36 if len(explanation) > 100 else 24

    ws_guide.column_dimensions['A'].width = 6
    ws_guide.column_dimensions['B'].width = 28
    ws_guide.column_dimensions['C'].width = 85

    target = (output_path or "").strip() or os.path.join("data_uji", "CONTOH_IMPORT_MASSAL_TDC_PLN.xlsx")
    parent = os.path.dirname(target)
    if parent:
        os.makedirs(parent, exist_ok=True)
    wb.save(target)
    print(f"Sukses membuat berkas {target}!")

if __name__ == "__main__":
    out_arg = sys.argv[1] if len(sys.argv) > 1 else ""
    generate_sample_excel(out_arg)
