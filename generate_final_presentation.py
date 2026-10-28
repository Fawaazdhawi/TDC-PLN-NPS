#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
================================================================================
ENGINE GENERATOR PRESENTASI EKSEKUTIF FINAL (16 SLIDE 16:9 CORPORATE LIGHT MODE)
PT PLN NUSANTARA POWER SERVICES — DIVISI TRAINING & DEVELOPMENT CENTER (TDC)
================================================================================
Tim Pengembang (Teknik Komputer ITS):
1. Ahmad Dafa Salam (Dafa — NRP. 5024231024) — Lead System Architect & Backend
2. Theo Kawalisa Pinem (Theo — NRP. 5024231008) — Database & Ingestion Engineer
3. Muhammad Fawwaz Dhawi (Fawwaz — NRP. 5024231052) — Frontend UI/UX & QA

Menghasilkan Tiga Format Deliverable Final:
1. Presentasi_Final_Evaluasi_TDC_PLN_NPS.pptx (dan salinan ke Presentasi_Rancang_Bangun_PLN_NPS.pptx)
2. Presentasi_Final_Evaluasi_TDC_PLN_NPS.pdf (dan salinan ke Presentasi_Rancang_Bangun_PLN_NPS.pdf)
3. Presentasi_Final_Slide_Deck_Interaktif.html

ATURAN MUTLAK KONTEN:
- 100% BEBAS DARI NAMA PRIBADI EVALUATOR ("Mas Risanto", "Mbak Sekar").
- Gunakan terminologi korporat: "Pimpinan & Evaluator Divisi TDC", "Tim Perencanaan TDC", "Standar Tata Kelola Divisi TDC".
- 100% Corporate Light Mode PLN (Crisp White #FFFFFF, Slate #F8FAFC, Deep Teal #035B71, Navy #003366, Cyan #00A2B9).
- Status Warna Baku: Hijau (#16A34A), Kuning (#D97706 / #EAB308), Merah (#DC2626).
- Aspek Rasio Diagram dipertahankan secara presisi (TIDAK GEPENG/DISTORSI).
================================================================================
"""

import os
import sys
import shutil
from PIL import Image, ImageDraw, ImageFont
import fitz  # PyMuPDF
import pptx
from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.enum.shapes import MSO_SHAPE

# ------------------------------------------------------------------------------
# KONFIGURASI WARNA & PATH
# ------------------------------------------------------------------------------
WORKSPACE_DIR = os.path.dirname(os.path.abspath(__file__))
DIAGRAM_DIR = os.path.join(WORKSPACE_DIR, "diagram_aset")
LOGO_PATH = os.path.join(WORKSPACE_DIR, "pln_logo.png")

# Palet Warna Korporat PLN (Light Mode)
HEX_DEEP_TEAL = "#035B71"
HEX_NAVY = "#003366"
HEX_CYAN = "#00A2B9"
HEX_CYAN_LIGHT = "#E0F2FE"
HEX_BG_LIGHT = "#FFFFFF"
HEX_BG_SLATE = "#F8FAFC"
HEX_TEXT_DARK = "#0F172A"
HEX_TEXT_MUTED = "#475569"
HEX_BORDER = "#CBD5E1"
HEX_STATUS_AKTIF = "#16A34A"
HEX_STATUS_WARNING = "#D97706"
HEX_STATUS_EXPIRED = "#DC2626"
HEX_BG_AKTIF = "#DCFCE7"
HEX_BG_WARNING = "#FEF9C3"
HEX_BG_EXPIRED = "#FEE2E2"

RGB_DEEP_TEAL = RGBColor(3, 91, 113)
RGB_NAVY = RGBColor(0, 51, 102)
RGB_CYAN = RGBColor(0, 162, 185)
RGB_CYAN_LIGHT = RGBColor(224, 242, 254)
RGB_BG_SLATE = RGBColor(248, 250, 252)
RGB_TEXT_DARK = RGBColor(15, 23, 42)
RGB_TEXT_MUTED = RGBColor(71, 85, 105)
RGB_BORDER = RGBColor(203, 213, 225)
RGB_STATUS_AKTIF = RGBColor(22, 163, 74)
RGB_STATUS_WARNING = RGBColor(217, 119, 6)
RGB_STATUS_EXPIRED = RGBColor(220, 38, 38)
RGB_WHITE = RGBColor(255, 255, 255)

# Font Windows
FONT_BOLD_PATH = "C:/Windows/Fonts/segoeuib.ttf" if os.path.exists("C:/Windows/Fonts/segoeuib.ttf") else "C:/Windows/Fonts/arialbd.ttf"
FONT_REG_PATH = "C:/Windows/Fonts/segoeui.ttf" if os.path.exists("C:/Windows/Fonts/segoeui.ttf") else "C:/Windows/Fonts/arial.ttf"

# ------------------------------------------------------------------------------
# DATA STRUKTUR 16 SLIDE EKSEKUTIF (SSOT)
# ------------------------------------------------------------------------------
SLIDES_DATA = [
    # SLIDE 1
    {
        "slide_num": 1,
        "category": "LAPORAN EVALUASI & RANCANG BANGUN AKHIR",
        "title": "TRANSFORMASI SISTEM INFORMASI MONITORING PELATIHAN & SERTIFIKASI PEGAWAI",
        "subtitle": "Rancang Bangun Arsitektur MVC Terstandarisasi, Database Relasional 8 Tabel, & Otomasi Dual-Tier Notifikasi",
        "presenter": "Ahmad Dafa Salam (Lead System Architect)",
        "has_diagram": False,
        "team": [
            {
                "name": "Ahmad Dafa Salam",
                "nrp": "NRP. 5024231024",
                "role": "Lead System Architect & Core Backend Engineer",
                "dept": "Departemen Teknik Komputer — FTEIC ITS",
                "focus": "Arsitektur MVC, Keamanan Auth Bcrypt/JWT, RBAC 4 Aktor, Transaksi ACID Perpanjangan, FileIngestService, Scheduler SMTP Dual-Tier."
            },
            {
                "name": "Theo Kawalisa Pinem",
                "nrp": "NRP. 5024231008",
                "role": "Database & Data Ingestion Engineer",
                "dept": "Departemen Teknik Komputer — FTEIC ITS",
                "focus": "Desain Skema 8 Tabel Relasional MySQL 8.0 (3NF), Master CRUD, Engine In-Memory Bulk Import Excel, Deduplikasi 4 Parameter."
            },
            {
                "name": "Muhammad Fawwaz Dhawi",
                "nrp": "NRP. 5024231052",
                "role": "Frontend UI/UX & Quality Assurance Engineer",
                "dept": "Departemen Teknik Komputer — FTEIC ITS",
                "focus": "Refactoring Jinja2 Views, Dashboard Manajemen (Bar & Donut Chart), Collapsible UX 'Lihat Detail', Resolusi Sticky Header CSS, QA Testing."
            }
        ]
    },
    # SLIDE 2
    {
        "slide_num": 2,
        "category": "KONTEKS OPERASIONAL & AUDIT SISTEM",
        "title": "Konteks Operasional Divisi TDC & Audit 7 Kelemahan Prototipe Awal",
        "subtitle": "Urgensi Kepatuhan Regulasi Ketenagalistrikan & Evaluasi Keterbatasan Sistem Warisan (Sains Data UNESA)",
        "presenter": "Ahmad Dafa Salam",
        "has_diagram": False,
        "left_card": {
            "title": "Urgensi Kepatuhan & Skala Operasional TDC",
            "items": [
                "Divisi TDC mengelola ribuan sertifikasi kompetensi personel pembangkitan, operasi turbin, K3, & pemeliharaan di PT PLN NPS.",
                "Kepatuhan regulasi eksternal ketat: Direktorat Jenderal Ketenagalistrikan (DJK ESDM), Kementerian Ketenagakerjaan (Kemnaker), & BNSP.",
                "Risiko Keterlambatan: Pelanggaran regulasi hukum ketenagalistrikan, denda administratif, hingga risiko penghentian operasional unit pembangkit.",
                "Siklus Validitas Regulasi: Sertifikasi memiliki masa berlaku mengikat (3 Tahun atau 5 Tahun) yang wajib diperpanjang secara proaktif dan tepat waktu."
            ]
        },
        "right_card": {
            "title": "Audit 7 Kelemahan Fatal Prototipe Awal (Sains Data UNESA)",
            "items": [
                "1. Data Statis & Dummy: Tampilan frontend belum terhubung ke database relasional; data hilang seketika saat halaman di-refresh.",
                "2. Ketiadaan View Manajemen: Hanya ada 3 role dasar (Admin, Staff, Viewer), tanpa antarmuka ringkasan analitik bagi pimpinan/eksekutif.",
                "3. Visualisasi Kurang Relevan: Menggunakan Line Chart untuk proporsi status; ratusan baris tabel detail terbuka penuh di awal.",
                "4. Bug UX Sticky Header: Kepala tabel (thead) tergulung hilang saat pengguna melakukan scroll pada tabel ratusan pegawai.",
                "5. Hilangnya Riwayat Sertifikat: Perpanjangan sertifikat langsung me-replace baris database dan file PDF lama (arsip hilang permanen).",
                "6. Ambiguitas Durasi Pelatihan vs Sertifikasi: Tidak ada pemisahan aturan durasi (Pelatihan non-expired vs Sertifikasi 3/5 tahun).",
                "7. Tanpa Deduplikasi & Notifikasi: Impor Excel rawan data ganda; staf harus mengecek manual satu per satu tanpa email otomatis."
            ]
        }
    },
    # SLIDE 3
    {
        "slide_num": 3,
        "category": "MATRIKS KOMPARASI ARSITEKTUR",
        "title": "Matriks Lompatan Rekayasa Arsitektur (Before vs After)",
        "subtitle": "Komparasi Head-to-Head 8 Dimensi Sistem Antara Prototipe Awal & Sistem MVC Tim ITS",
        "presenter": "Ahmad Dafa Salam",
        "has_diagram": False,
        "metrics": [
            {"val": "100%", "lbl": "Retensi Riwayat", "sub": "Zero Historical Loss"},
            {"val": "0%", "lbl": "Duplikasi Baris", "sub": "4-Parameter Guard"},
            {"val": "4 Aktor", "lbl": "Segregasi RBAC", "sub": "Middleware Enforced"},
            {"val": "100%", "lbl": "Email Korporat", "sub": "Dual-Tier + CC Budgeting"}
        ],
        "table_rows": [
            ("Arsitektur Aplikasi", "Web Statis Monolitik (HTML/JS Dummy Tanpa Backend)", "Full MVC Pattern (FastAPI + SQLAlchemy + Jinja2/REST API)"),
            ("Penyimpanan Data", "Array JavaScript In-Memory (Hilang Saat Refresh)", "Basis Data Relasional MySQL 8.0 Terstandarisasi (8 Tabel 3NF)"),
            ("Segregasi Aktor (RBAC)", "3 Role Dasar Tanpa Proteksi Khusus Menu Jabatan", "4 Role Aktor (Admin, Staff, Manajemen, Viewer) + Guard RBAC"),
            ("Logika Masa Berlaku", "Durasi Disamaratakan / Tidak Terdefinisi Regulasi", "Pemisahan Tegas: Pelatihan (Non-Expired) vs Sertifikasi (3/5 Thn)"),
            ("Integritas Perpanjangan", "Data & Berkas PDF Lama Tertimpa / Lenyap Permanen", "Transaksi ACID Atomik ke riwayat_sertifikasi (0% Data Loss)"),
            ("Tata Kelola Berkas PDF", "Penamaan Acak & Berisiko Tercecer / Rusak", "Standarisasi {NID}_{Nama}_{Kode}_{Tahun}.pdf via FileIngestService"),
            ("Bulk Ingestion Excel", "Rentan Baris Ganda & Format Kolom Tidak Baku", "Template Baku 10 Kolom (#035B71) + Deduplikasi 4-Param In-Memory"),
            ("Mekanisme Notifikasi", "Pengecekan Manual di Web Tanpa Pengingat", "Mesin SMTP Dual-Tier (H-60 & H-30) + CC Tim Perencanaan TDC")
        ]
    },
    # SLIDE 4
    {
        "slide_num": 4,
        "category": "KEAMANAN & AKSES KONTROL",
        "title": "Tata Kelola Keamanan & Segregasi 4 Role Aktor (RBAC)",
        "subtitle": "Penambahan Aktor Eksekutif Manajemen & Penguncian Eksklusif Menu Master Kode Jabatan",
        "presenter": "Ahmad Dafa Salam",
        "has_diagram": True,
        "diagram_path": os.path.join(DIAGRAM_DIR, "use_case_diagram.png"),
        "diagram_title": "USE CASE DIAGRAM: 4 ROLE AKTOR & SEGREGASI HAK AKSES",
        "bullet_points": [
            ("Admin TDC (Hak Penuh)", "Akses menyeluruh, manajemen otorisasi pengguna, dan SATU-SATUNYA aktor yang berhak mengelola (CRUD) Master Kode Jabatan."),
            ("Staff TDC (Operasional)", "Eksekusi harian: CRUD data pegawai, registrasi & perpanjangan sertifikat, upload berkas PDF, ekspor-impor Excel massal."),
            ("Manajemen [Aktor Baru]", "Analitik pimpinan: Tinjauan statistik visual (Bar & Donut Chart), kepatuhan per tahun, tabel detail tertutup default ('Lihat Detail')."),
            ("Viewer (Self-Service)", "Akses mandiri pegawai: Melihat portofolio kompetensi pribadi, memantau masa berlaku, dan mengunduh berkas scan sertifikat sendiri."),
            ("Penguncian Eksklusif Kode Jabatan", "Kode jabatan adalah struktur organisasi vital. Middleware guard backend (require_admin) menolak akses non-admin dengan status HTTP 403.")
        ]
    },
    # SLIDE 5
    {
        "slide_num": 5,
        "category": "POLA ARSITEKTUR PERANGKAT LUNAK",
        "title": "Arsitektur Model-View-Controller & Loop-Back Error Handling",
        "subtitle": "Pemisahan Tanggung Jawab Tiga Lapisan & Kontrak Alur Balik Validasi Presisi",
        "presenter": "Ahmad Dafa Salam",
        "has_diagram": False,
        "layers": [
            {
                "name": "VIEW LAYER (Presentation Tier)",
                "author": "Muhammad Fawwaz Dhawi",
                "tech": "Jinja2 Templates & Modern UI Components",
                "desc": "Menangani render tampilan web responsif, modal form interaktif, grafik visualisasi (Bar & Donut Chart), serta tabel dengan Sticky Header.",
                "rule": "Bebas logika bisnis rumit & tidak mengakses database secara langsung."
            },
            {
                "name": "CONTROLLER & SERVICE LAYER (Logic Tier)",
                "author": "Ahmad Dafa Salam & Theo Kawalisa Pinem",
                "tech": "FastAPI Endpoints & Dedicated Services",
                "desc": "Validasi skema Pydantic, verifikasi hash Bcrypt & JWT, perhitungan durasi regulasi 3/5 tahun, transaksi ACID, dan orkestrasi SMTP.",
                "rule": "Pusat pengendali aturan bisnis & gerbang validasi data sebelum menyentuh Model."
            },
            {
                "name": "MODEL LAYER (Data Persistence Tier)",
                "author": "Theo Kawalisa Pinem",
                "tech": "SQLAlchemy ORM & MySQL 8.0 Engine",
                "desc": "Memetakan 8 tabel relasional dalam entitas Python, mengelola relasi Foreign Key, integrity constraints, dan eksekusi transaksi database.",
                "rule": "Menjamin integritas struktural, konsistensi relasional (3NF), dan keamanan data."
            }
        ],
        "loop_back_box": {
            "title": "Mekanisme Kontrak Loop-Back Error Validation (mvc_trace.loop_back_view)",
            "desc": "Setiap kegagalan validasi (kredensial salah, NID tidak terdaftar, berkas non-PDF, header Excel cacat) dicegat langsung di Controller. Controller mengembalikan response error HTTP 400/401/422 dengan tag loop_back_view yang mengarahkan pengguna kembali ke form asal dengan pesan spesifik, tanpa pernah menyentuh atau membebani database (Model)."
        }
    },
    # SLIDE 6
    {
        "slide_num": 6,
        "category": "BASIS DATA & DATA GOVERNANCE",
        "title": "Rekayasa Basis Data Relasional 8 Tabel Terstandarisasi (3NF)",
        "subtitle": "Desain Skema Database MySQL 8.0, Integritas Referensial, & Kebijakan Email Korporat",
        "presenter": "Theo Kawalisa Pinem",
        "has_diagram": True,
        "diagram_path": os.path.join(DIAGRAM_DIR, "erd_white_lengkap.png"),
        "diagram_title": "ENTITY RELATIONSHIP DIAGRAM (ERD): 8 TABEL RELASIONAL (3NF)",
        "bullet_points": [
            ("kode_jabatan", "Master kamus jabatan, divisi unit kerja, dan level struktural organisasi PLN NPS."),
            ("pegawai", "Data induk personel; terikat ke kode_jabatan dengan foreign key ketat."),
            ("users", "Kredensial login, enkripsi hash Bcrypt cost-12, enum 4 role aktor."),
            ("master_jenis_sertifikasi", "Kamus jenis sertifikasi dengan kolom masa_berlaku_tahun (3 atau 5 Tahun)."),
            ("sertifikasi", "Entitas sertifikat aktif; mencatat nomor, tanggal terbit, expired, dan path PDF."),
            ("riwayat_sertifikasi", "Brankas arsip historis; menyimpan data & PDF sertifikat lama saat perpanjangan."),
            ("pelatihan", "Catatan diklat internal non-regulasi; berstatus permanen (is_non_expired = 1)."),
            ("log_notifikasi_email", "Buku audit pengiriman email pengingat H-60 & H-30 (idempoten anti-spam)."),
            ("Kebijakan email_korporat", "Kolom email_korporat dikunci NOT NULL UNIQUE untuk menjamin 100% transmisi SMTP.")
        ]
    },
    # SLIDE 7
    {
        "slide_num": 7,
        "category": "ALUR SWIMLANE MVC 1",
        "title": "Alur MVC 1 — Autentikasi Bcrypt, JWT Token, & Routing 4 Aktor",
        "subtitle": "Mekanisme Keamanan Kredensial, Loop-Back Error Login, & Segregasi Antarmuka Pengguna",
        "presenter": "Ahmad Dafa Salam",
        "has_diagram": True,
        "diagram_path": os.path.join(DIAGRAM_DIR, "mvc_1_auth_login.png"),
        "diagram_title": "SWIMLANE MVC 1: PROSES AUTENTIKASI, LOOP-BACK ERROR, & ROUTING",
        "bullet_points": [
            ("1. Input Kredensial (View)", "Pengguna memasukkan NID dan Password pada LoginView -> Mengirim request POST /api/auth/login."),
            ("2. Pemeriksaan Form (Controller)", "AuthController memvalidasi kelengkapan field. Jika kosong -> Loop-back kembali ke LoginView (HTTP 422)."),
            ("3. Query Model & Bcrypt Match", "Controller memanggil Model users JOIN pegawai. Verifikasi hash via Bcrypt.checkpw(). Jika salah -> Loop-back ke LoginView (HTTP 401)."),
            ("4. Penerbitan JWT Token", "Jika kredensial valid, backend mencetak access_token JWT dengan masa berlaku 8 jam dan payload NID serta Role."),
            ("5. Routing Otomatis 4 Aktor", "Browser merutekan pengguna sesuai hak akses: Admin -> AdminDashboardView, Staff -> StaffDashboardView, Manajemen -> ManajemenDashboardView, Viewer -> ViewerProfileView.")
        ]
    },
    # SLIDE 8
    {
        "slide_num": 8,
        "category": "LOGIKA BISNIS & REGULASI",
        "title": "Logika Durasi Dinamis: Pelatihan Internal vs Sertifikasi Regulasi",
        "subtitle": "Pemisahan Entitas Bisnis, Algoritma Kalkulasi Kadaluarsa, & Ambang Status Tiga Warna",
        "presenter": "Theo Kawalisa Pinem & Ahmad Dafa Salam",
        "has_diagram": False,
        "comparison": [
            {
                "title": "PELATIHAN INTERNAL (pelatihan)",
                "badge": "NON-EXPIRED (is_non_expired = 1)",
                "items": [
                    "Karakteristik: Program diklat keahlian internal PLN NPS, workshop teknis, & upskilling non-regulasi.",
                    "Masa Berlaku: Permanen tanpa batas kedaluwarsa (is_non_expired = 1).",
                    "Penanganan Sistem: Tidak memiliki tgl_expired, tidak memicu email pengingat, dan tersimpan sebagai aset portofolio pegawai seumur hidup.",
                    "Keuntungan: Mencegah sistem keliru mengirimkan alarm kedaluwarsa untuk pelatihan rutin non-sertifikasi."
                ]
            },
            {
                "title": "SERTIFIKASI REGULASI (sertifikasi)",
                "badge": "BERLAKU 3 TAHUN ATAU 5 TAHUN",
                "items": [
                    "Karakteristik: Sertifikasi kompetensi pembangkitan, operasi turbin, K3, berstandar DJK ESDM / Kemnaker / BNSP.",
                    "Masa Berlaku: Mengikat secara ketat: 3 Tahun atau 5 Tahun mengacu pada tabel master_jenis_sertifikasi.",
                    "Penanganan Sistem: Menghitung tgl_expired otomatis, memicu pengingat terjadwal, dan mewajibkan perpanjangan berkala.",
                    "Keuntungan: Memastikan kepatuhan hukum 100% dan mencegah denda atau penutupan unit pembangkit."
                ]
            }
        ],
        "calc_box": {
            "title": "Algoritma Presisi Penambahan Tahun (add_years_safely)",
            "formula": "tgl_expired = add_years_safely(tgl_terbit, masa_berlaku_tahun)",
            "note": "Menangani kasus khusus tahun kabisat (29 Februari) dengan fallback otomatis ke 28 Februari pada tahun non-kabisat berikutnya, mencegah exception date overflow."
        },
        "status_indicators": [
            {"status": "AKTIF", "color": HEX_STATUS_AKTIF, "bg": HEX_BG_AKTIF, "cond": "Sisa Masa Berlaku > 60 Hari", "desc": "Kondisi kompetensi aman & valid."},
            {"status": "WARNING", "color": HEX_STATUS_WARNING, "bg": HEX_BG_WARNING, "cond": "Sisa Masa Berlaku <= 60 Hari", "desc": "Fase pengingat intensif H-60 & H-30."},
            {"status": "EXPIRED", "color": HEX_STATUS_EXPIRED, "bg": HEX_BG_EXPIRED, "cond": "Melewati Tanggal Expired", "desc": "Sertifikat mati, butuh perpanjangan segera."}
        ]
    },
    # SLIDE 9
    {
        "slide_num": 9,
        "category": "ALUR SWIMLANE MVC 2",
        "title": "Alur MVC 2 — Transaksi Database ACID Perpanjangan Sertifikat",
        "subtitle": "Jaminan Perlindungan 100% Rekam Jejak Historis & Integritas File PDF Lama",
        "presenter": "Ahmad Dafa Salam",
        "has_diagram": True,
        "diagram_path": os.path.join(DIAGRAM_DIR, "mvc_2_sertifikasi_perpanjangan.png"),
        "diagram_title": "SWIMLANE MVC 2: TRANSAKSI PERPANJANGAN SERTIFIKAT & PERLINDUNGAN ARSIP",
        "bullet_points": [
            ("1. Input Data Baru (View)", "Staf TDC membuka SertifikasiModalView (Mode Perpanjangan), memasukkan tanggal terbit baru, dan mengunggah berkas scan PDF baru."),
            ("2. Validasi & Standarisasi PDF", "FileIngestService memvalidasi MIME type berkas dan me-rename file secara standar: {NID}_{Nama}_{Kode}_{Tahun}.pdf."),
            ("3. Pembukaan Transaksi ACID", "SertifikasiController membuka sesi transaksi database atomik (conn.begin()) untuk memastikan integritas multi-langkah."),
            ("4. Operasi 1: INSERT riwayat", "Data sertifikat aktif periode lama beserta path PDF lama disalin utuh ke tabel riwayat_sertifikasi (arsip terlindungi)."),
            ("5. Operasi 2: UPDATE sertifikasi", "Baris sertifikat aktif diperbarui dengan nomor sertifikat, tanggal baru, tanggal expired baru, dan file PDF baru."),
            ("6. Jaminan Komitmen Atomik", "Jika kedua operasi sukses -> conn.commit(). Jika salah satu gagal -> conn.rollback(). Zero data loss, histori tetap stay!")
        ]
    },
    # SLIDE 10
    {
        "slide_num": 10,
        "category": "LAYANAN BERKAS & PENYIMPANAN",
        "title": "Standarisasi Repositori PDF & Layanan Modular FileIngestService",
        "subtitle": "Tata Kelola Penyimpanan Berkas Scan, Validasi MIME, & Kesiapan Otomasi Auto-Slicer",
        "presenter": "Ahmad Dafa Salam",
        "has_diagram": False,
        "cards": [
            {
                "title": "Pola Penamaan Berkas Terstandarisasi",
                "badge": "KONSISTENSI PENYIMPANAN",
                "items": [
                    "Format Penamaan Baku: {NID}_{NamaPegawai}_{KodeSertifikasi}_{Tahun}.pdf",
                    "Contoh Nyata: 9510004D_Budi_Santoso_SKT-KIT-01_2026.pdf",
                    "Menghilangkan nama berkas acak yang membingungkan staf.",
                    "Mempermudah pengindeksan di media penyimpanan (storage) server.",
                    "Mencegah berkas tertimpa secara tidak sengaja antar-pegawai."
                ]
            },
            {
                "title": "Validasi Keamanan & Kompresi Berkas",
                "badge": "INTEGRITAS & EFISIENSI",
                "items": [
                    "Validasi Magic-Byte: Pengecekan header berkas memastikan file benar-benar application/pdf.",
                    "Loop-Back Guard: Jika user mengunggah berkas non-PDF, Controller menolak dengan notifikasi edukatif.",
                    "Kompresi Cerdas: Memastikan ukuran berkas scan di bawah 2 MB tanpa mengurangi ketajaman stempel.",
                    "Sanitasi Input: Nama berkas dibersihkan dari karakter ilegal untuk keamanan filesystem."
                ]
            },
            {
                "title": "Arsitektur Modular Siap Masa Depan",
                "badge": "PLUG-AND-PLAY OCR READY",
                "items": [
                    "FileIngestService dibangun dengan pola Interface & Service terisolasi.",
                    "Tersedia hook abstraksi untuk integrasi modul pemotong otomatis (PDF Auto-Slicer).",
                    "Dapat dihubungkan langsung ke mesin OCR pada fase pengembangan lanjutan.",
                    "Memungkinkan pemotongan otomatis dokumen bundel sertifikat tanpa merombak controller."
                ]
            }
        ]
    },
    # SLIDE 11
    {
        "slide_num": 11,
        "category": "ALUR SWIMLANE MVC 3",
        "title": "Alur MVC 3 — Engine Bulk Ingestion Excel & Deduplikasi 4 Parameter",
        "subtitle": "Pembacaan Berkas In-Memory, Template Terstandarisasi, & Perlindungan Integritas Data",
        "presenter": "Theo Kawalisa Pinem",
        "has_diagram": True,
        "diagram_path": os.path.join(DIAGRAM_DIR, "mvc_3_bulk_import_dedup.png"),
        "diagram_title": "SWIMLANE MVC 3: INGESTION EXCEL IN-MEMORY & ENGINE DEDUPLIKASI 4 PARAMETER",
        "bullet_points": [
            ("1. Unduh Template Baku 10 Kolom", "Tersedia endpoint unduh template resmi (GET /api/import/template) dengan header baku Deep Teal (#035B71) yang mengunci urutan kolom."),
            ("2. Unggah & Parsing In-Memory", "Staf mengunggah file .xlsx ke ImportDropzoneView -> Dibaca langsung di RAM menggunakan openpyxl tanpa membebani disk server."),
            ("3. Validasi Kunci Unik 4 Parameter", "Sistem memeriksa kombinasi: Key = [Nama Pegawai + NID + Judul Sertifikasi + Tahun]. Mencegah data kembar akibat impor berulang."),
            ("4. Percabangan Cerdas Baris Data", "Jika KEMBAR: Baris otomatis dilewati (skip), data lama aman, dicatat di skipped_details. Jika BARU: Dihitung masa berlaku & di-insert."),
            ("5. Auto-Provisioning Pegawai", "Jika NID pegawai pada Excel belum terdaftar, sistem otomatis mendaftarkan profil pegawai baru dengan jabatan default."),
            ("6. Rekap Transparan", "Controller mengembalikan ringkasan transparan (jumlah sukses di-insert vs jumlah duplikat yang di-skip).")
        ]
    },
    # SLIDE 12
    {
        "slide_num": 12,
        "category": "PENGEMBANGAN UI/UX & INTERAKSI",
        "title": "Transformasi UI/UX Analitik Eksekutif & Resolusi Desain",
        "subtitle": "Dashboard Manajemen, Diagram Proporsi Status, Collapsible Table, & Perbaikan Sticky Header",
        "presenter": "Muhammad Fawwaz Dhawi",
        "has_diagram": False,
        "ux_cards": [
            {
                "title": "Dashboard Analitik Eksekutif (Bar & Donut Chart)",
                "desc": "Menggantikan grafik garis (Line Chart) lama yang membingungkan dengan Bar Chart dan Donut Chart interaktif berbasis Chart.js. Menampilkan proporsi 3 status warna baku korporat: Hijau (Aktif), Kuning (Warning), dan Merah (Expired) per tahun secara instan bagi Pimpinan Divisi TDC."
            },
            {
                "title": "Pola Interaksi Collapsible 'Lihat Detail'",
                "desc": "Tabel rincian ratusan data pegawai disembunyikan secara default (collapsed/hidden) saat halaman dibuka untuk menjaga kebersihan visual eksekutif. Pimpinan cukup mengklik tombol toggle 'Lihat Detail' untuk membuka dan menelusuri data lengkap dengan transisi halus."
            },
            {
                "title": "Modal Linimasa Riwayat Sertifikat (History)",
                "desc": "Menyediakan modal khusus yang menampilkan riwayat perpanjangan sertifikat pegawai dari tahun-tahun sebelumnya (bersumber dari riwayat_sertifikasi). Dilengkapi tombol unduh langsung ke berkas arsip PDF lama, membuktikan perlindungan data historis 100% terjaga."
            },
            {
                "title": "Resolusi Kritis Bug CSS Sticky Header Tabel",
                "desc": "Memperbaiki cacat tampilan prototipe lama di mana kepala tabel tergulung hilang saat di-scroll. Mengimplementasikan aturan CSS: thead { position: sticky; top: 0; z-index: 20; background-color: #F8FAFC; } dengan bayangan pemisah yang menjaga judul kolom tetap terbaca presisi."
            }
        ]
    },
    # SLIDE 13
    {
        "slide_num": 13,
        "category": "ALUR SWIMLANE MVC 4",
        "title": "Alur MVC 4 — Otomasi Pengingat Email Korporat Dual-Tier & CC Budgeting",
        "subtitle": "Notifikasi Otomatis Terjadwal, Integrasi Tim Perencanaan TDC, & Log Anti-Spam Idempoten",
        "presenter": "Ahmad Dafa Salam",
        "has_diagram": True,
        "diagram_path": os.path.join(DIAGRAM_DIR, "mvc_4_dashboard_manajemen_email.png"),
        "diagram_title": "SWIMLANE MVC 4: SCHEDULER EMAIL DUAL-TIER & CC TIM PERENCANAAN TDC",
        "bullet_points": [
            ("1. 100% Fokus Email Korporat Resmi", "Menghilangkan ketergantungan WhatsApp dan memanfaatkan akun email resmi @plnnusantarapower.co.id (email_korporat NOT NULL)."),
            ("2. Pemindaian Terjadwal Otomatis", "Scheduler mengeksekusi scanning harian membandingkan tgl_expired dengan tanggal berjalan (H-60 dan H-30)."),
            ("3. Tier 1 (H-60): Penganggaran (Budgeting)", "Notifikasi H-60 dikirim ke pegawai dan di-CC wajib ke Tim Perencanaan TDC (perencanaan.tdc@plnnusantarapower.co.id) sebagai dasar estimasi anggaran."),
            ("4. Tier 2 (H-30): Tindak Lanjut Mendesak", "Peringatan mendesak kedua untuk memastikan pendaftaran pelatihan/sertifikasi ulang telah diproses di unit."),
            ("5. Log Anti-Spam Idempoten", "Sebelum mengirim email, sistem memeriksa log_notifikasi_email. Jika status SENT sudah ada pada siklus berjalan, pengiriman di-skip."),
            ("6. Panel Monitoring Interaktif", "Menyajikan status pengiriman email secara real-time pada ReminderPanelView bagi administrator.")
        ]
    },
    # SLIDE 14
    {
        "slide_num": 14,
        "category": "KOLABORASI & WORKFLOW TIM",
        "title": "Sinergi Tim Rekayasa (Triad Engineering) & Alur Kerja Kolaboratif",
        "subtitle": "Pembagian Peran Berbasis Modul & Protokol Integrasi Berkelanjutan Teknik Komputer ITS",
        "presenter": "Ahmad Dafa Salam, Theo Kawalisa Pinem, & Muhammad Fawwaz Dhawi",
        "has_diagram": False,
        "engineers": [
            {
                "name": "Ahmad Dafa Salam",
                "role": "Lead Architect & Backend Core",
                "branch": "Branch: dev-dafa",
                "loc": "1.850+ Baris Kode",
                "deliverables": [
                    "Auth Controller, Bcrypt Hash, & JWT Guard",
                    "Role Middleware & Penguncian Kode Jabatan",
                    "Sertifikasi Controller & Transaksi ACID",
                    "Layanan Modular FileIngestService PDF",
                    "Scheduler SMTP Dual-Tier & CC Perencanaan"
                ]
            },
            {
                "name": "Theo Kawalisa Pinem",
                "role": "Database & Ingestion Engineer",
                "branch": "Branch: dev-theo",
                "loc": "1.400+ Baris Kode & DDL",
                "deliverables": [
                    "Normalisasi Skema 8 Tabel MySQL 8.0 (3NF)",
                    "Integritas Referensial & Kebijakan Email",
                    "CRUD Master Jabatan & Master Sertifikasi",
                    "Engine Ingestion openpyxl & Template Baku",
                    "Algoritma Deduplikasi 4 Parameter Unik"
                ]
            },
            {
                "name": "Muhammad Fawwaz Dhawi",
                "role": "Frontend UI/UX & QA Engineer",
                "branch": "Branch: dev-fawwaz",
                "loc": "1.250+ Baris Kode UI",
                "deliverables": [
                    "Refactoring Jinja2 Views & Navigasi 4 Role",
                    "Dashboard Manajemen (Bar & Donut Chart)",
                    "Interaksi Collapsible 'Lihat Detail' Tabel",
                    "Modal Riwayat Linimasa & Download PDF",
                    "Resolusi CSS Sticky Header & QA Test Suite"
                ]
            }
        ],
        "workflow_box": {
            "title": "Protokol Feature Branching Git & Sinkronisasi Berkala",
            "desc": "Setiap anggota tim mengisolasi pekerjaan pada branch kerja masing-masing (dev-dafa, dev-theo, dev-fawwaz). Sinkronisasi dilakukan dua kali sehari (pagi & sore) melalui Pull Request dan pengujian terotomatisasi sebelum di-merge ke branch main. Metode ini mengeliminasi merge conflict dan menjamin integrasi 100% mulus."
        }
    },
    # SLIDE 15
    {
        "slide_num": 15,
        "category": "JAMINAN KUALITAS & TESTING",
        "title": "Verifikasi Kualitas Menyeluruh (End-to-End QA Testing)",
        "subtitle": "Pengujian Fungsionalitas Lintas 4 Role Aktor, Integritas Transaksi, & Kesiapan Demonstrasi",
        "presenter": "Muhammad Fawwaz Dhawi",
        "has_diagram": False,
        "qa_sprints": [
            {
                "day": "Day 1 — Auth & RBAC",
                "pass_rate": "12 / 12 Test (100% Pass)",
                "tests": "Login valid Bcrypt, lockout kredensial salah, token JWT payload, isolasi menu Kode Jabatan khusus Admin TDC."
            },
            {
                "day": "Day 2 — Sertifikasi & ACID",
                "pass_rate": "15 / 15 Test (100% Pass)",
                "tests": "Kalkulasi 3/5 tahun, pemisahan pelatihan non-expired, rollback otomatis saat kegagalan upload, verifikasi arsip riwayat."
            },
            {
                "day": "Day 3 — Ingestion & Email",
                "pass_rate": "14 / 14 Test (100% Pass)",
                "tests": "Deduplikasi 4 parameter menolak baris ganda, parser Excel in-memory, dispatch SMTP H-60 & H-30 dengan CC Tim Perencanaan."
            },
            {
                "day": "Day 4 — UI/UX & Live Demo",
                "pass_rate": "10 / 10 Test (100% Pass)",
                "tests": "Render grafik Bar & Donut chart dinamis, toggle collapsible 'Lihat Detail', stabilitas CSS sticky header, modal riwayat PDF."
            }
        ],
        "matrix_title": "Matriks Kesiapan Skenario Live Demo Lintas 4 Role Aktor",
        "matrix_roles": [
            ("Admin TDC", "Siap uji kelola user, konfigurasi sistem, dan manajemen kode jabatan."),
            ("Staff TDC", "Siap uji registrasi pegawai, transaksi perpanjangan ACID, dan impor Excel anti-duplikat."),
            ("Manajemen", "Siap uji analitik dashboard Bar & Donut chart serta peninjauan kepatuhan per tahun."),
            ("Viewer", "Siap uji swalayan profil mandiri, cek masa berlaku sertifikat, dan unduh berkas personal.")
        ]
    },
    # SLIDE 16
    {
        "slide_num": 16,
        "category": "KESIMPULAN & PENUTUP",
        "title": "Kesimpulan Eksekutif & Nilai Strategis bagi PT PLN NPS",
        "subtitle": "Ringkasan Pencapaian Transformasi Rekayasa & Rekomendasi Pemanfaatan Berkelanjutan",
        "presenter": "Ahmad Dafa Salam (Lead System Architect)",
        "has_diagram": False,
        "pillars": [
            {
                "num": "01",
                "title": "Keunggulan Arsitektur MVC & Skalabilitas",
                "desc": "Transformasi total dari kode monolitik statis menjadi arsitektur MVC modern dengan pemisahan tanggung jawab yang bersih, memudahkan pemeliharaan jangka panjang."
            },
            {
                "num": "02",
                "title": "Kepastian Kepatuhan Regulasi Ketenagalistrikan",
                "desc": "Kalkulasi dinamis 3/5 tahun dan pengingat terpusat mengeliminasi risiko sertifikasi kedaluwarsa, menjamin keabsahan hukum operasional personel pembangkit."
            },
            {
                "num": "03",
                "title": "Efisiensi Anggaran & Optimalisasi Operasional",
                "desc": "Tembusan otomatis notifikasi H-60 ke Tim Perencanaan TDC memungkinkan penyusunan anggaran diklat tepat waktu dan mencegah keterlambatan administrasi."
            },
            {
                "num": "04",
                "title": "Integritas Data Total & Zero Historical Loss",
                "desc": "Transaksi ACID atomik, arsip riwayat abadi, dan engine deduplikasi 4 parameter memastikan kebersihan dan keandalan data 100% untuk audit internal maupun eksternal."
            }
        ],
        "closing_box": {
            "title": "Pernyataan Kesiapan Implementasi Produksi",
            "text": "Sistem Informasi Monitoring Pelatihan & Sertifikasi Pegawai dinyatakan 100% Siap untuk diimplementasikan secara penuh pada lingkungan produksi Divisi TDC PT PLN Nusantara Power Services, sebagai wujud kontribusi rekayasa teknologi informasi Teknik Komputer ITS bagi keandalan sistem ketenagalistrikan nasional."
        }
    }
]

# ==============================================================================
# BAGIAN 1: GENERATOR PPTX (MICROSOFT POWERPOINT 16:9 CORPORATE LIGHT MODE)
# ==============================================================================
class PPTXDeckGenerator:
    def __init__(self):
        self.prs = pptx.Presentation()
        self.prs.slide_width = Inches(13.333333)
        self.prs.slide_height = Inches(7.5)
        self.blank_layout = self.prs.slide_layouts[6]

    def _add_header(self, slide, title, subtitle, category, slide_num, total_slides=16):
        # Header banner rectangle
        header_shape = slide.shapes.add_shape(
            MSO_SHAPE.RECTANGLE, Inches(0), Inches(0), Inches(13.333333), Inches(1.25)
        )
        header_shape.fill.solid()
        header_shape.fill.fore_color.rgb = RGB_DEEP_TEAL
        header_shape.line.fill.background()

        # Accent line under header
        line = slide.shapes.add_shape(
            MSO_SHAPE.RECTANGLE, Inches(0), Inches(1.25), Inches(13.333333), Inches(0.06)
        )
        line.fill.solid()
        line.fill.fore_color.rgb = RGB_CYAN
        line.line.fill.background()

        # Category pill badge
        cat_badge = slide.shapes.add_shape(
            MSO_SHAPE.ROUNDED_RECTANGLE, Inches(0.6), Inches(0.12), Inches(3.6), Inches(0.28)
        )
        cat_badge.fill.solid()
        cat_badge.fill.fore_color.rgb = RGB_CYAN
        cat_badge.line.fill.background()
        tf_cat = cat_badge.text_frame
        tf_cat.word_wrap = False
        p_cat = tf_cat.paragraphs[0]
        p_cat.text = f"SLIDE {slide_num:02d} / {total_slides:02d} • {category.upper()}"
        p_cat.font.size = Pt(9.5)
        p_cat.font.bold = True
        p_cat.font.color.rgb = RGB_WHITE
        p_cat.alignment = PP_ALIGN.CENTER

        # Title text
        txBox = slide.shapes.add_textbox(Inches(0.55), Inches(0.38), Inches(11.0), Inches(0.5))
        tf = txBox.text_frame
        tf.word_wrap = True
        p = tf.paragraphs[0]
        p.text = title
        p.font.size = Pt(20)
        p.font.bold = True
        p.font.color.rgb = RGB_WHITE

        # Subtitle text
        p2 = tf.add_paragraph()
        p2.text = subtitle
        p2.font.size = Pt(11)
        p2.font.color.rgb = RGB_CYAN_LIGHT

        # Logo on right side of header
        if os.path.exists(LOGO_PATH):
            slide.shapes.add_picture(
                LOGO_PATH, Inches(12.0), Inches(0.15), width=Inches(0.95), height=Inches(0.95)
            )

    def _add_footer(self, slide, presenter):
        # Footer container
        footer_shape = slide.shapes.add_shape(
            MSO_SHAPE.RECTANGLE, Inches(0), Inches(7.05), Inches(13.333333), Inches(0.45)
        )
        footer_shape.fill.solid()
        footer_shape.fill.fore_color.rgb = RGB_BG_SLATE
        footer_shape.line.color.rgb = RGB_BORDER

        # Footer text left
        tx_left = slide.shapes.add_textbox(Inches(0.6), Inches(7.07), Inches(8.5), Inches(0.35))
        tf_l = tx_left.text_frame
        p_l = tf_l.paragraphs[0]
        p_l.text = "PT PLN Nusantara Power Services — Divisi Training & Development Center (TDC) • Sistem Monitoring Pelatihan & Sertifikasi"
        p_l.font.size = Pt(9)
        p_l.font.color.rgb = RGB_TEXT_MUTED

        # Footer text right
        tx_right = slide.shapes.add_textbox(Inches(8.5), Inches(7.07), Inches(4.2), Inches(0.35))
        tf_r = tx_right.text_frame
        p_r = tf_r.paragraphs[0]
        p_r.text = f"Presenter: {presenter}"
        p_r.font.size = Pt(9.5)
        p_r.font.bold = True
        p_r.font.color.rgb = RGB_DEEP_TEAL
        p_r.alignment = PP_ALIGN.RIGHT

    def _add_card(self, slide, left, top, width, height, bg_color=None, border_color=None):
        card = slide.shapes.add_shape(
            MSO_SHAPE.ROUNDED_RECTANGLE, Inches(left), Inches(top), Inches(width), Inches(height)
        )
        card.fill.solid()
        card.fill.fore_color.rgb = bg_color or RGB_BG_SLATE
        if border_color:
            card.line.color.rgb = border_color
            card.line.width = Pt(1)
        else:
            card.line.fill.background()
        return card

    def _add_image_scaled(self, slide, img_path, left, top, max_w, max_h):
        if not os.path.exists(img_path):
            return
        im = Image.open(img_path)
        img_w, img_h = im.size
        aspect = img_w / img_h
        target_aspect = max_w / max_h

        if aspect > target_aspect:
            final_w = max_w
            final_h = max_w / aspect
        else:
            final_h = max_h
            final_w = max_h * aspect

        final_left = left + (max_w - final_w) / 2.0
        final_top = top + (max_h - final_h) / 2.0

        slide.shapes.add_picture(
            img_path, Inches(final_left), Inches(final_top), width=Inches(final_w), height=Inches(final_h)
        )

    def generate(self, output_path):
        for data in SLIDES_DATA:
            s_num = data["slide_num"]
            slide = self.prs.slides.add_slide(self.blank_layout)

            # Slide 1: Cover
            if s_num == 1:
                self._render_slide_1(slide, data)
                continue

            # Universal Header & Footer for Slide 2 to 16
            self._add_header(
                slide, data["title"], data["subtitle"], data["category"], s_num
            )
            self._add_footer(slide, data["presenter"])

            # Render specific content
            if s_num == 2:
                self._render_slide_2(slide, data)
            elif s_num == 3:
                self._render_slide_3(slide, data)
            elif s_num == 4:
                self._render_slide_diagram(slide, data)
            elif s_num == 5:
                self._render_slide_5(slide, data)
            elif s_num == 6:
                self._render_slide_diagram(slide, data)
            elif s_num == 7:
                self._render_slide_diagram(slide, data)
            elif s_num == 8:
                self._render_slide_8(slide, data)
            elif s_num == 9:
                self._render_slide_diagram(slide, data)
            elif s_num == 10:
                self._render_slide_10(slide, data)
            elif s_num == 11:
                self._render_slide_diagram(slide, data)
            elif s_num == 12:
                self._render_slide_12(slide, data)
            elif s_num == 13:
                self._render_slide_diagram(slide, data)
            elif s_num == 14:
                self._render_slide_14(slide, data)
            elif s_num == 15:
                self._render_slide_15(slide, data)
            elif s_num == 16:
                self._render_slide_16(slide, data)

        self.prs.save(output_path)
        print(f"[PPTX] Berhasil membuat slide deck: {output_path}")

    # --- SLIDE RENDERERS ---
    def _render_slide_1(self, slide, data):
        # Top brand bar
        top_bar = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0), Inches(0), Inches(13.333333), Inches(0.2))
        top_bar.fill.solid()
        top_bar.fill.fore_color.rgb = RGB_DEEP_TEAL
        top_bar.line.fill.background()

        # Header Badge
        badge = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(0.8), Inches(0.6), Inches(5.8), Inches(0.35))
        badge.fill.solid()
        badge.fill.fore_color.rgb = RGB_CYAN
        badge.line.fill.background()
        tf_b = badge.text_frame
        p_b = tf_b.paragraphs[0]
        p_b.text = "PT PLN NUSANTARA POWER SERVICES — DIVISI TDC"
        p_b.font.size = Pt(11)
        p_b.font.bold = True
        p_b.font.color.rgb = RGB_WHITE
        p_b.alignment = PP_ALIGN.CENTER

        # Main Title Box
        t_box = slide.shapes.add_textbox(Inches(0.75), Inches(1.05), Inches(10.2), Inches(1.8))
        tf = t_box.text_frame
        tf.word_wrap = True
        p = tf.paragraphs[0]
        p.text = "TRANSFORMASI SISTEM INFORMASI MONITORING PELATIHAN & SERTIFIKASI PEGAWAI"
        p.font.size = Pt(26)
        p.font.bold = True
        p.font.color.rgb = RGB_DEEP_TEAL

        p_sub = tf.add_paragraph()
        p_sub.text = "Rancang Bangun Arsitektur MVC Terstandarisasi, Database Relasional 8 Tabel, & Otomasi Dual-Tier Notifikasi"
        p_sub.font.size = Pt(14)
        p_sub.font.bold = True
        p_sub.font.color.rgb = RGB_NAVY

        # Logo on upper right
        if os.path.exists(LOGO_PATH):
            slide.shapes.add_picture(LOGO_PATH, Inches(11.2), Inches(0.6), width=Inches(1.4), height=Inches(1.4))

        # Accent line
        line = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0.8), Inches(2.95), Inches(11.733), Inches(0.04))
        line.fill.solid()
        line.fill.fore_color.rgb = RGB_CYAN
        line.line.fill.background()

        # Section Header for Team
        sec_tx = slide.shapes.add_textbox(Inches(0.75), Inches(3.05), Inches(10.0), Inches(0.4))
        tf_sec = sec_tx.text_frame
        p_sec = tf_sec.paragraphs[0]
        p_sec.text = "TIM PENGEMBANG REKAYASA SISTEM — DEPARTEMEN TEKNIK KOMPUTER FTEIC ITS"
        p_sec.font.size = Pt(11)
        p_sec.font.bold = True
        p_sec.font.color.rgb = RGB_DEEP_TEAL

        # 3 Profile Cards Side-by-Side
        card_w = 3.75
        card_gap = 0.24
        card_top = 3.5
        card_h = 3.2

        for idx, member in enumerate(data["team"]):
            c_left = 0.8 + idx * (card_w + card_gap)
            self._add_card(slide, c_left, card_top, card_w, card_h, RGB_BG_SLATE, RGB_BORDER)

            # Top Accent Bar on Card
            c_bar = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(c_left), Inches(card_top), Inches(card_w), Inches(0.1))
            c_bar.fill.solid()
            c_bar.fill.fore_color.rgb = RGB_DEEP_TEAL if idx == 0 else (RGB_CYAN if idx == 1 else RGB_NAVY)
            c_bar.line.fill.background()

            # Text inside Card
            t_box_c = slide.shapes.add_textbox(Inches(c_left + 0.15), Inches(card_top + 0.15), Inches(card_w - 0.3), Inches(card_h - 0.3))
            tf_c = t_box_c.text_frame
            tf_c.word_wrap = True

            p1 = tf_c.paragraphs[0]
            p1.text = member["name"]
            p1.font.size = Pt(13)
            p1.font.bold = True
            p1.font.color.rgb = RGB_DEEP_TEAL

            p2 = tf_c.add_paragraph()
            p2.text = f"{member['nrp']} • {member['role']}"
            p2.font.size = Pt(9.5)
            p2.font.bold = True
            p2.font.color.rgb = RGB_NAVY

            p3 = tf_c.add_paragraph()
            p3.text = member["dept"]
            p3.font.size = Pt(8.5)
            p3.font.italic = True
            p3.font.color.rgb = RGB_TEXT_MUTED

            p4 = tf_c.add_paragraph()
            p4.text = "\nFokus Rekayasa & Spesialisasi:"
            p4.font.size = Pt(9)
            p4.font.bold = True
            p4.font.color.rgb = RGB_DEEP_TEAL

            p5 = tf_c.add_paragraph()
            p5.text = member["focus"]
            p5.font.size = Pt(8.5)
            p5.font.color.rgb = RGB_TEXT_DARK

        # Bottom Sub-footer
        self._add_footer(slide, "Ahmad Dafa Salam (Lead System Architect)")

    def _render_slide_2(self, slide, data):
        # 2 Wide Columns: Left = Konteks & Urgensi, Right = 7 Kelemahan Prototipe
        c_top = 1.45
        c_h = 5.4

        # Left Card
        c1_w = 5.6
        c1_left = 0.6
        self._add_card(slide, c1_left, c_top, c1_w, c_h, RGB_BG_SLATE, RGB_BORDER)

        t_box1 = slide.shapes.add_textbox(Inches(c1_left + 0.25), Inches(c_top + 0.2), Inches(c1_w - 0.5), Inches(c_h - 0.4))
        tf1 = t_box1.text_frame
        tf1.word_wrap = True

        p_h1 = tf1.paragraphs[0]
        p_h1.text = data["left_card"]["title"]
        p_h1.font.size = Pt(14)
        p_h1.font.bold = True
        p_h1.font.color.rgb = RGB_DEEP_TEAL

        for item in data["left_card"]["items"]:
            p = tf1.add_paragraph()
            p.text = f"•  {item}"
            p.font.size = Pt(11)
            p.font.color.rgb = RGB_TEXT_DARK
            p.space_before = Pt(12)

        # Right Card
        c2_w = 6.3
        c2_left = 6.45
        self._add_card(slide, c2_left, c_top, c2_w, c_h, RGB_WHITE, RGB_BORDER)

        t_box2 = slide.shapes.add_textbox(Inches(c2_left + 0.25), Inches(c_top + 0.2), Inches(c2_w - 0.5), Inches(c_h - 0.4))
        tf2 = t_box2.text_frame
        tf2.word_wrap = True

        p_h2 = tf2.paragraphs[0]
        p_h2.text = data["right_card"]["title"]
        p_h2.font.size = Pt(14)
        p_h2.font.bold = True
        p_h2.font.color.rgb = RGB_STATUS_EXPIRED

        for item in data["right_card"]["items"]:
            p = tf2.add_paragraph()
            p.text = f"[!]  {item}"
            p.font.size = Pt(9.5)
            p.font.color.rgb = RGB_TEXT_DARK
            p.space_before = Pt(8)

    def _render_slide_3(self, slide, data):
        # Top 4 KPI Metrics
        m_top = 1.45
        m_w = 2.85
        m_gap = 0.2
        m_h = 1.05

        for idx, m in enumerate(data["metrics"]):
            m_left = 0.6 + idx * (m_w + m_gap)
            self._add_card(slide, m_left, m_top, m_w, m_h, RGB_BG_SLATE, RGB_CYAN)

            tx_m = slide.shapes.add_textbox(Inches(m_left + 0.1), Inches(m_top + 0.08), Inches(m_w - 0.2), Inches(m_h - 0.16))
            tf_m = tx_m.text_frame
            tf_m.word_wrap = True

            p1 = tf_m.paragraphs[0]
            p1.text = m["val"]
            p1.font.size = Pt(20)
            p1.font.bold = True
            p1.font.color.rgb = RGB_DEEP_TEAL
            p1.alignment = PP_ALIGN.CENTER

            p2 = tf_m.add_paragraph()
            p2.text = f"{m['lbl']} ({m['sub']})"
            p2.font.size = Pt(9)
            p2.font.bold = True
            p2.font.color.rgb = RGB_NAVY
            p2.alignment = PP_ALIGN.CENTER

        # Comparison Table below
        tbl_top = 2.65
        tbl_left = 0.6
        tbl_w = 12.133
        tbl_h = 4.25

        rows = len(data["table_rows"]) + 1
        cols = 3
        table_shape = slide.shapes.add_table(rows, cols, Inches(tbl_left), Inches(tbl_top), Inches(tbl_w), Inches(tbl_h))
        tbl = table_shape.table

        tbl.columns[0].width = Inches(2.3)
        tbl.columns[1].width = Inches(4.5)
        tbl.columns[2].width = Inches(5.333)

        # Header Row
        headers = ["Dimensi Arsitektur", "Prototipe Awal (Sains Data UNESA)", "Sistem Baru Terstandarisasi (Tim ITS)"]
        for c_idx, h in enumerate(headers):
            cell = tbl.cell(0, c_idx)
            cell.text = h
            cell.fill.solid()
            cell.fill.fore_color.rgb = RGB_DEEP_TEAL
            for p in cell.text_frame.paragraphs:
                p.font.size = Pt(10.5)
                p.font.bold = True
                p.font.color.rgb = RGB_WHITE
                p.alignment = PP_ALIGN.CENTER

        # Body Rows
        for r_idx, (dim, before, after) in enumerate(data["table_rows"]):
            cell_dim = tbl.cell(r_idx + 1, 0)
            cell_dim.text = dim
            cell_bef = tbl.cell(r_idx + 1, 1)
            cell_bef.text = before
            cell_aft = tbl.cell(r_idx + 1, 2)
            cell_aft.text = after

            bg_color = RGB_WHITE if r_idx % 2 == 0 else RGB_BG_SLATE
            for c_idx in range(3):
                cell = tbl.cell(r_idx + 1, c_idx)
                cell.fill.solid()
                cell.fill.fore_color.rgb = bg_color
                for p in cell.text_frame.paragraphs:
                    p.font.size = Pt(9)
                    if c_idx == 0:
                        p.font.bold = True
                        p.font.color.rgb = RGB_DEEP_TEAL
                    elif c_idx == 1:
                        p.font.color.rgb = RGB_STATUS_EXPIRED
                    else:
                        p.font.bold = True
                        p.font.color.rgb = RGB_STATUS_AKTIF

    def _render_slide_diagram(self, slide, data):
        c_top = 1.45
        c_h = 5.4

        # Left Column: Structured Bullet Points (width 5.1 in)
        l_w = 5.1
        l_left = 0.6
        self._add_card(slide, l_left, c_top, l_w, c_h, RGB_BG_SLATE, RGB_BORDER)

        tx_l = slide.shapes.add_textbox(Inches(l_left + 0.2), Inches(c_top + 0.15), Inches(l_w - 0.4), Inches(c_h - 0.3))
        tf_l = tx_l.text_frame
        tf_l.word_wrap = True

        p_head = tf_l.paragraphs[0]
        p_head.text = "POIN KUNCI REKAYASA & KONTRAK SISTEM"
        p_head.font.size = Pt(13)
        p_head.font.bold = True
        p_head.font.color.rgb = RGB_DEEP_TEAL

        for title, desc in data["bullet_points"]:
            p1 = tf_l.add_paragraph()
            p1.text = f"•  {title}"
            p1.font.size = Pt(10)
            p1.font.bold = True
            p1.font.color.rgb = RGB_NAVY
            p1.space_before = Pt(8)

            p2 = tf_l.add_paragraph()
            p2.text = f"    {desc}"
            p2.font.size = Pt(8.5)
            p2.font.color.rgb = RGB_TEXT_DARK

        # Right Column: Diagram Container (width 6.8 in)
        r_w = 6.8
        r_left = 5.95
        self._add_card(slide, r_left, c_top, r_w, c_h, RGB_WHITE, RGB_BORDER)

        # Diagram Header Bar inside Card
        d_bar = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(r_left), Inches(c_top), Inches(r_w), Inches(0.4))
        d_bar.fill.solid()
        d_bar.fill.fore_color.rgb = RGB_DEEP_TEAL
        d_bar.line.fill.background()
        tf_d = d_bar.text_frame
        p_dh = tf_d.paragraphs[0]
        p_dh.text = data["diagram_title"]
        p_dh.font.size = Pt(10)
        p_dh.font.bold = True
        p_dh.font.color.rgb = RGB_WHITE
        p_dh.alignment = PP_ALIGN.CENTER

        # Place Diagram with Preserved Aspect Ratio
        if os.path.exists(data["diagram_path"]):
            self._add_image_scaled(
                slide, data["diagram_path"],
                left=r_left + 0.2, top=c_top + 0.45,
                max_w=r_w - 0.4, max_h=c_h - 0.6
            )

    def _render_slide_5(self, slide, data):
        c_top = 1.45
        c_w = 3.85
        c_gap = 0.28
        c_h = 3.5

        # 3 Columns for 3 Tiers
        for idx, layer in enumerate(data["layers"]):
            c_left = 0.6 + idx * (c_w + c_gap)
            self._add_card(slide, c_left, c_top, c_w, c_h, RGB_BG_SLATE, RGB_BORDER)

            # Accent header on each column
            col_bar = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(c_left), Inches(c_top), Inches(c_w), Inches(0.4))
            col_bar.fill.solid()
            col_bar.fill.fore_color.rgb = RGB_DEEP_TEAL if idx == 0 else (RGB_CYAN if idx == 1 else RGB_NAVY)
            col_bar.line.fill.background()
            tf_cb = col_bar.text_frame
            p_cb = tf_cb.paragraphs[0]
            p_cb.text = layer["name"]
            p_cb.font.size = Pt(10)
            p_cb.font.bold = True
            p_cb.font.color.rgb = RGB_WHITE
            p_cb.alignment = PP_ALIGN.CENTER

            tx = slide.shapes.add_textbox(Inches(c_left + 0.15), Inches(c_top + 0.45), Inches(c_w - 0.3), Inches(c_h - 0.55))
            tf = tx.text_frame
            tf.word_wrap = True

            p1 = tf.paragraphs[0]
            p1.text = f"Penanggung Jawab: {layer['author']}"
            p1.font.size = Pt(9.5)
            p1.font.bold = True
            p1.font.color.rgb = RGB_DEEP_TEAL

            p2 = tf.add_paragraph()
            p2.text = f"Teknologi: {layer['tech']}"
            p2.font.size = Pt(9)
            p2.font.bold = True
            p2.font.color.rgb = RGB_NAVY
            p2.space_before = Pt(4)

            p3 = tf.add_paragraph()
            p3.text = f"\n{layer['desc']}"
            p3.font.size = Pt(8.5)
            p3.font.color.rgb = RGB_TEXT_DARK

            p4 = tf.add_paragraph()
            p4.text = f"\nPrinsip Utama:\n{layer['rule']}"
            p4.font.size = Pt(8.5)
            p4.font.italic = True
            p4.font.color.rgb = RGB_TEXT_MUTED

        # Bottom Full-Width Card: Loop-Back Error Handling
        b_top = 5.15
        b_left = 0.6
        b_w = 12.133
        b_h = 1.7
        self._add_card(slide, b_left, b_top, b_w, b_h, RGB_WHITE, RGB_CYAN)

        tx_b = slide.shapes.add_textbox(Inches(b_left + 0.2), Inches(b_top + 0.15), Inches(b_w - 0.4), Inches(b_h - 0.3))
        tf_b = tx_b.text_frame
        tf_b.word_wrap = True

        pb1 = tf_b.paragraphs[0]
        pb1.text = f"[KONTRAK ARSITEKTUR]  {data['loop_back_box']['title']}"
        pb1.font.size = Pt(12)
        pb1.font.bold = True
        pb1.font.color.rgb = RGB_DEEP_TEAL

        pb2 = tf_b.add_paragraph()
        pb2.text = data['loop_back_box']['desc']
        pb2.font.size = Pt(10)
        pb2.font.color.rgb = RGB_TEXT_DARK
        pb2.space_before = Pt(6)

    def _render_slide_8(self, slide, data):
        c_top = 1.45
        c_w = 5.9
        c_gap = 0.33
        c_h = 3.3

        # 2 Top Columns: Pelatihan vs Sertifikasi
        for idx, col in enumerate(data["comparison"]):
            c_left = 0.6 + idx * (c_w + c_gap)
            self._add_card(slide, c_left, c_top, c_w, c_h, RGB_BG_SLATE, RGB_BORDER)

            col_bar = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(c_left), Inches(c_top), Inches(c_w), Inches(0.4))
            col_bar.fill.solid()
            col_bar.fill.fore_color.rgb = RGB_STATUS_AKTIF if idx == 0 else RGB_DEEP_TEAL
            col_bar.line.fill.background()
            tf_cb = col_bar.text_frame
            p_cb = tf_cb.paragraphs[0]
            p_cb.text = f"{col['title']}  •  [{col['badge']}]"
            p_cb.font.size = Pt(10.5)
            p_cb.font.bold = True
            p_cb.font.color.rgb = RGB_WHITE
            p_cb.alignment = PP_ALIGN.CENTER

            tx = slide.shapes.add_textbox(Inches(c_left + 0.2), Inches(c_top + 0.45), Inches(c_w - 0.4), Inches(c_h - 0.55))
            tf = tx.text_frame
            tf.word_wrap = True

            for i_idx, item in enumerate(col["items"]):
                p = tf.paragraphs[0] if i_idx == 0 else tf.add_paragraph()
                p.text = f"•  {item}"
                p.font.size = Pt(9.5)
                p.font.color.rgb = RGB_TEXT_DARK
                p.space_before = Pt(5)

        # Bottom Left Card: Algoritma Kalkulasi
        b1_left = 0.6
        b1_top = 4.95
        b1_w = 5.9
        b1_h = 1.9
        self._add_card(slide, b1_left, b1_top, b1_w, b1_h, RGB_WHITE, RGB_BORDER)

        tx_b1 = slide.shapes.add_textbox(Inches(b1_left + 0.2), Inches(b1_top + 0.15), Inches(b1_w - 0.4), Inches(b1_h - 0.3))
        tf_b1 = tx_b1.text_frame
        tf_b1.word_wrap = True

        p_h_b1 = tf_b1.paragraphs[0]
        p_h_b1.text = f"[FORMULA KALKULASI]  {data['calc_box']['title']}"
        p_h_b1.font.size = Pt(11.5)
        p_h_b1.font.bold = True
        p_h_b1.font.color.rgb = RGB_DEEP_TEAL

        p_f = tf_b1.add_paragraph()
        p_f.text = f"Rumus: {data['calc_box']['formula']}"
        p_f.font.size = Pt(10)
        p_f.font.bold = True
        p_f.font.color.rgb = RGB_NAVY
        p_f.space_before = Pt(4)

        p_n = tf_b1.add_paragraph()
        p_n.text = data['calc_box']['note']
        p_n.font.size = Pt(8.5)
        p_n.font.color.rgb = RGB_TEXT_DARK
        p_n.space_before = Pt(4)

        # Bottom Right Card: Ambang Status 3 Warna
        b2_left = 6.83
        b2_top = 4.95
        b2_w = 5.9
        b2_h = 1.9
        self._add_card(slide, b2_left, b2_top, b2_w, b2_h, RGB_WHITE, RGB_BORDER)

        tx_b2 = slide.shapes.add_textbox(Inches(b2_left + 0.2), Inches(b2_top + 0.15), Inches(b2_w - 0.4), Inches(b2_h - 0.3))
        tf_b2 = tx_b2.text_frame
        tf_b2.word_wrap = True

        p_h_b2 = tf_b2.paragraphs[0]
        p_h_b2.text = "[INDIKATOR WARNA]  Ambang Batas Status 3 Warna Korporat PLN"
        p_h_b2.font.size = Pt(11.5)
        p_h_b2.font.bold = True
        p_h_b2.font.color.rgb = RGB_DEEP_TEAL

        for st in data["status_indicators"]:
            p = tf_b2.add_paragraph()
            p.text = f"[{st['status']}]  {st['cond']}  —  {st['desc']}"
            p.font.size = Pt(9)
            p.font.bold = True
            p.font.color.rgb = RGB_STATUS_AKTIF if st["status"] == "AKTIF" else (RGB_STATUS_WARNING if st["status"] == "WARNING" else RGB_STATUS_EXPIRED)
            p.space_before = Pt(4)

    def _render_slide_10(self, slide, data):
        c_top = 1.55
        c_w = 3.85
        c_gap = 0.28
        c_h = 5.2

        for idx, card in enumerate(data["cards"]):
            c_left = 0.6 + idx * (c_w + c_gap)
            self._add_card(slide, c_left, c_top, c_w, c_h, RGB_BG_SLATE, RGB_BORDER)

            bar = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(c_left), Inches(c_top), Inches(c_w), Inches(0.45))
            bar.fill.solid()
            bar.fill.fore_color.rgb = RGB_DEEP_TEAL if idx == 0 else (RGB_CYAN if idx == 1 else RGB_NAVY)
            bar.line.fill.background()
            tf_b = bar.text_frame
            p_b = tf_b.paragraphs[0]
            p_b.text = card["badge"]
            p_b.font.size = Pt(10)
            p_b.font.bold = True
            p_b.font.color.rgb = RGB_WHITE
            p_b.alignment = PP_ALIGN.CENTER

            tx = slide.shapes.add_textbox(Inches(c_left + 0.2), Inches(c_top + 0.55), Inches(c_w - 0.4), Inches(c_h - 0.7))
            tf = tx.text_frame
            tf.word_wrap = True

            p1 = tf.paragraphs[0]
            p1.text = card["title"]
            p1.font.size = Pt(12)
            p1.font.bold = True
            p1.font.color.rgb = RGB_DEEP_TEAL

            for item in card["items"]:
                p = tf.add_paragraph()
                p.text = f"•  {item}"
                p.font.size = Pt(9.5)
                p.font.color.rgb = RGB_TEXT_DARK
                p.space_before = Pt(10)

    def _render_slide_12(self, slide, data):
        # 2x2 Grid of UX Cards with Visual Spec Badges
        card_w = 5.9
        card_gap = 0.33
        card_h = 2.55
        row_gap = 0.25
        spec_notes = [
            "Komponen Visual: Grouped Bar Chart (Tahun 2024–2026) & Donut Chart Proporsi 3 Warna (#16A34A Aktif, #EAB308 Warning, #DC2626 Expired)",
            "State UI: hide_detail_table_by_default = True -> Tombol 'Lihat Detail' membuka/menutup #detail-table-wrapper secara dinamis",
            "Kontrak Data: GET /api/sertifikasi/{id}/riwayat -> Merender daftar sertifikat periode lama beserta tautan unduh PDF arsip",
            "Spesifikasi CSS: .data-table thead th { position: sticky; top: 0; z-index: 20; border-collapse: separate; border-spacing: 0; }"
        ]

        for idx, card in enumerate(data["ux_cards"]):
            col_idx = idx % 2
            row_idx = idx // 2

            c_left = 0.6 + col_idx * (card_w + card_gap)
            c_top = 1.55 + row_idx * (card_h + row_gap)

            self._add_card(slide, c_left, c_top, card_w, card_h, RGB_WHITE, RGB_BORDER)

            # Left accent stripe
            stripe = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(c_left), Inches(c_top), Inches(0.12), Inches(card_h))
            stripe.fill.solid()
            stripe.fill.fore_color.rgb = RGB_DEEP_TEAL if idx == 0 else (RGB_CYAN if idx == 1 else (RGB_STATUS_AKTIF if idx == 2 else RGB_NAVY))
            stripe.line.fill.background()

            tx = slide.shapes.add_textbox(Inches(c_left + 0.3), Inches(c_top + 0.12), Inches(card_w - 0.5), Inches(1.65))
            tf = tx.text_frame
            tf.word_wrap = True

            p1 = tf.paragraphs[0]
            p1.text = f"Pilar {idx+1}: {card['title']}"
            p1.font.size = Pt(12)
            p1.font.bold = True
            p1.font.color.rgb = RGB_DEEP_TEAL

            p2 = tf.add_paragraph()
            p2.text = card["desc"]
            p2.font.size = Pt(9)
            p2.font.color.rgb = RGB_TEXT_DARK
            p2.space_before = Pt(6)

            # Technical spec footer box inside card
            spec_box = self._add_card(slide, c_left + 0.3, c_top + 1.82, card_w - 0.5, 0.58, RGB_BG_SLATE, RGB_BORDER)
            tf_s = spec_box.text_frame
            tf_s.word_wrap = True
            ps = tf_s.paragraphs[0]
            ps.text = spec_notes[idx]
            ps.font.size = Pt(8)
            ps.font.bold = True
            ps.font.color.rgb = RGB_NAVY

    def _render_slide_14(self, slide, data):
        c_top = 1.45
        c_w = 3.85
        c_gap = 0.28
        c_h = 3.65

        for idx, eng in enumerate(data["engineers"]):
            c_left = 0.6 + idx * (c_w + c_gap)
            self._add_card(slide, c_left, c_top, c_w, c_h, RGB_BG_SLATE, RGB_BORDER)

            bar = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(c_left), Inches(c_top), Inches(c_w), Inches(0.4))
            bar.fill.solid()
            bar.fill.fore_color.rgb = RGB_DEEP_TEAL if idx == 0 else (RGB_CYAN if idx == 1 else RGB_NAVY)
            bar.line.fill.background()
            tf_b = bar.text_frame
            p_b = tf_b.paragraphs[0]
            p_b.text = eng["name"]
            p_b.font.size = Pt(10.5)
            p_b.font.bold = True
            p_b.font.color.rgb = RGB_WHITE
            p_b.alignment = PP_ALIGN.CENTER

            tx = slide.shapes.add_textbox(Inches(c_left + 0.15), Inches(c_top + 0.45), Inches(c_w - 0.3), Inches(c_h - 0.55))
            tf = tx.text_frame
            tf.word_wrap = True

            p1 = tf.paragraphs[0]
            p1.text = f"{eng['role']}\n{eng['branch']}  •  {eng['loc']}"
            p1.font.size = Pt(9)
            p1.font.bold = True
            p1.font.color.rgb = RGB_NAVY

            p2 = tf.add_paragraph()
            p2.text = "\nModul & Kode yang Dibangun:"
            p2.font.size = Pt(8.5)
            p2.font.bold = True
            p2.font.color.rgb = RGB_DEEP_TEAL

            for item in eng["deliverables"]:
                p = tf.add_paragraph()
                p.text = f"•  {item}"
                p.font.size = Pt(8)
                p.font.color.rgb = RGB_TEXT_DARK
                p.space_before = Pt(3)

        # Bottom Git Workflow Box
        b_top = 5.25
        b_left = 0.6
        b_w = 12.133
        b_h = 1.6
        self._add_card(slide, b_left, b_top, b_w, b_h, RGB_WHITE, RGB_CYAN)

        tx_w = slide.shapes.add_textbox(Inches(b_left + 0.2), Inches(b_top + 0.12), Inches(b_w - 0.4), Inches(b_h - 0.24))
        tf_w = tx_w.text_frame
        tf_w.word_wrap = True

        p1 = tf_w.paragraphs[0]
        p1.text = f"[GIT WORKFLOW]  {data['workflow_box']['title']}"
        p1.font.size = Pt(11.5)
        p1.font.bold = True
        p1.font.color.rgb = RGB_DEEP_TEAL

        p2 = tf_w.add_paragraph()
        p2.text = data['workflow_box']['desc']
        p2.font.size = Pt(9.5)
        p2.font.color.rgb = RGB_TEXT_DARK
        p2.space_before = Pt(4)

    def _render_slide_15(self, slide, data):
        c_top = 1.45
        c_w = 2.85
        c_gap = 0.24
        c_h = 2.8

        # 4 QA Sprint Cards
        for idx, qa in enumerate(data["qa_sprints"]):
            c_left = 0.6 + idx * (c_w + c_gap)
            self._add_card(slide, c_left, c_top, c_w, c_h, RGB_BG_SLATE, RGB_BORDER)

            bar = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(c_left), Inches(c_top), Inches(c_w), Inches(0.4))
            bar.fill.solid()
            bar.fill.fore_color.rgb = RGB_STATUS_AKTIF
            bar.line.fill.background()
            tf_b = bar.text_frame
            p_b = tf_b.paragraphs[0]
            p_b.text = qa["pass_rate"]
            p_b.font.size = Pt(10)
            p_b.font.bold = True
            p_b.font.color.rgb = RGB_WHITE
            p_b.alignment = PP_ALIGN.CENTER

            tx = slide.shapes.add_textbox(Inches(c_left + 0.15), Inches(c_top + 0.45), Inches(c_w - 0.3), Inches(c_h - 0.55))
            tf = tx.text_frame
            tf.word_wrap = True

            p1 = tf.paragraphs[0]
            p1.text = qa["day"]
            p1.font.size = Pt(10.5)
            p1.font.bold = True
            p1.font.color.rgb = RGB_DEEP_TEAL

            p2 = tf.add_paragraph()
            p2.text = f"\nCakupan Pengujian:\n{qa['tests']}"
            p2.font.size = Pt(8.5)
            p2.font.color.rgb = RGB_TEXT_DARK

        # Bottom Verification Matrix (4 Roles)
        b_top = 4.45
        b_left = 0.6
        b_w = 12.133
        b_h = 2.45
        self._add_card(slide, b_left, b_top, b_w, b_h, RGB_WHITE, RGB_BORDER)

        tx_m = slide.shapes.add_textbox(Inches(b_left + 0.2), Inches(b_top + 0.15), Inches(b_w - 0.4), Inches(b_h - 0.3))
        tf_m = tx_m.text_frame
        tf_m.word_wrap = True

        p_hm = tf_m.paragraphs[0]
        p_hm.text = f"[VERIFIKASI 4 AKTOR]  {data['matrix_title']}"
        p_hm.font.size = Pt(12)
        p_hm.font.bold = True
        p_hm.font.color.rgb = RGB_DEEP_TEAL

        for role, desc in data["matrix_roles"]:
            p = tf_m.add_paragraph()
            p.text = f"•  Role [{role}]:  {desc}"
            p.font.size = Pt(9.5)
            p.font.color.rgb = RGB_TEXT_DARK
            p.space_before = Pt(6)

    def _render_slide_16(self, slide, data):
        c_top = 1.45
        c_w = 2.85
        c_gap = 0.24
        c_h = 3.6

        for idx, pillar in enumerate(data["pillars"]):
            c_left = 0.6 + idx * (c_w + c_gap)
            self._add_card(slide, c_left, c_top, c_w, c_h, RGB_BG_SLATE, RGB_BORDER)

            bar = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(c_left), Inches(c_top), Inches(c_w), Inches(0.45))
            bar.fill.solid()
            bar.fill.fore_color.rgb = RGB_DEEP_TEAL if idx % 2 == 0 else RGB_CYAN
            bar.line.fill.background()
            tf_b = bar.text_frame
            p_b = tf_b.paragraphs[0]
            p_b.text = f"PILAR {pillar['num']}"
            p_b.font.size = Pt(11)
            p_b.font.bold = True
            p_b.font.color.rgb = RGB_WHITE
            p_b.alignment = PP_ALIGN.CENTER

            tx = slide.shapes.add_textbox(Inches(c_left + 0.15), Inches(c_top + 0.55), Inches(c_w - 0.3), Inches(c_h - 0.7))
            tf = tx.text_frame
            tf.word_wrap = True

            p1 = tf.paragraphs[0]
            p1.text = pillar["title"]
            p1.font.size = Pt(11)
            p1.font.bold = True
            p1.font.color.rgb = RGB_DEEP_TEAL

            p2 = tf.add_paragraph()
            p2.text = f"\n{pillar['desc']}"
            p2.font.size = Pt(9)
            p2.font.color.rgb = RGB_TEXT_DARK
            p2.space_before = Pt(8)

        # Closing Statement Box
        b_top = 5.25
        b_left = 0.6
        b_w = 12.133
        b_h = 1.6
        self._add_card(slide, b_left, b_top, b_w, b_h, RGB_WHITE, RGB_STATUS_AKTIF)

        tx_c = slide.shapes.add_textbox(Inches(b_left + 0.25), Inches(b_top + 0.12), Inches(b_w - 0.5), Inches(b_h - 0.24))
        tf_c = tx_c.text_frame
        tf_c.word_wrap = True

        p1 = tf_c.paragraphs[0]
        p1.text = f"[STATUS PRODUKSI: SIAP 100%]  {data['closing_box']['title']}"
        p1.font.size = Pt(12)
        p1.font.bold = True
        p1.font.color.rgb = RGB_STATUS_AKTIF

        p2 = tf_c.add_paragraph()
        p2.text = data['closing_box']['text']
        p2.font.size = Pt(10)
        p2.font.bold = True
        p2.font.color.rgb = RGB_DEEP_TEAL
        p2.space_before = Pt(4)


# ==============================================================================
# BAGIAN 2: GENERATOR PDF (CANVAS FULL HD 1920x1080 PIXEL DENGAN PIL & PYMUPDF)
# ==============================================================================
class PDFDeckGenerator:
    def __init__(self):
        self.width = 1920
        self.height = 1080

        # Load fonts
        try:
            self.f_title = ImageFont.truetype(FONT_BOLD_PATH, 30)
            self.f_sub = ImageFont.truetype(FONT_REG_PATH, 16)
            self.f_cat = ImageFont.truetype(FONT_BOLD_PATH, 13)
            self.f_card_h = ImageFont.truetype(FONT_BOLD_PATH, 18)
            self.f_body = ImageFont.truetype(FONT_REG_PATH, 14)
            self.f_body_b = ImageFont.truetype(FONT_BOLD_PATH, 14)
            self.f_small = ImageFont.truetype(FONT_REG_PATH, 12)
            self.f_small_b = ImageFont.truetype(FONT_BOLD_PATH, 12)
            self.f_foot = ImageFont.truetype(FONT_REG_PATH, 13)
            self.f_foot_b = ImageFont.truetype(FONT_BOLD_PATH, 13)
            self.f_cover_t = ImageFont.truetype(FONT_BOLD_PATH, 36)
            self.f_cover_s = ImageFont.truetype(FONT_BOLD_PATH, 20)
            self.f_num_big = ImageFont.truetype(FONT_BOLD_PATH, 28)
        except Exception as e:
            print(f"[WARN] Error loading TTF fonts: {e}. Fallback to default.")
            self.f_title = ImageFont.load_default()
            self.f_sub = self.f_title
            self.f_cat = self.f_title
            self.f_card_h = self.f_title
            self.f_body = self.f_title
            self.f_body_b = self.f_title
            self.f_small = self.f_title
            self.f_small_b = self.f_title
            self.f_foot = self.f_title
            self.f_foot_b = self.f_title
            self.f_cover_t = self.f_title
            self.f_cover_s = self.f_title
            self.f_num_big = self.f_title

    def _draw_wrapped(self, draw, text, font, fill, x, y, max_w, line_spacing=5):
        words = text.split()
        lines = []
        curr = ""
        for w in words:
            test_line = f"{curr} {w}".strip()
            bbox = draw.textbbox((0, 0), test_line, font=font)
            if bbox[2] - bbox[0] <= max_w:
                curr = test_line
            else:
                if curr:
                    lines.append(curr)
                curr = w
        if curr:
            lines.append(curr)

        curr_y = y
        for line in lines:
            draw.text((x, curr_y), line, fill=fill, font=font)
            bbox = draw.textbbox((0, 0), line, font=font)
            curr_y += (bbox[3] - bbox[1]) + line_spacing
        return curr_y

    def _render_header(self, img, draw, title, subtitle, category, slide_num, total_slides=16):
        # Header banner rectangle
        draw.rectangle([0, 0, self.width, 135], fill=HEX_DEEP_TEAL)
        # Cyan accent line
        draw.rectangle([0, 135, self.width, 142], fill=HEX_CYAN)

        # Category pill badge
        cat_text = f"SLIDE {slide_num:02d} / {total_slides:02d} • {category.upper()}"
        bbox_c = draw.textbbox((0, 0), cat_text, font=self.f_cat)
        w_c = bbox_c[2] - bbox_c[0] + 24
        draw.rounded_rectangle([70, 16, 70 + w_c, 44], radius=6, fill=HEX_CYAN)
        draw.text((82, 22), cat_text, fill="#FFFFFF", font=self.f_cat)

        # Title
        draw.text((70, 52), title, fill="#FFFFFF", font=self.f_title)
        # Subtitle
        draw.text((70, 96), subtitle, fill=HEX_CYAN_LIGHT, font=self.f_sub)

        # Logo on right
        if os.path.exists(LOGO_PATH):
            logo_img = Image.open(LOGO_PATH).convert("RGBA")
            logo_img.thumbnail((105, 105), Image.Resampling.LANCZOS)
            img.paste(logo_img, (self.width - 160, 15), mask=logo_img)

    def _render_footer(self, draw, presenter):
        draw.rectangle([0, 1020, self.width, 1080], fill=HEX_BG_SLATE)
        draw.line([0, 1020, self.width, 1020], fill=HEX_BORDER, width=2)

        left_txt = "PT PLN Nusantara Power Services — Divisi Training & Development Center (TDC) • Sistem Monitoring Pelatihan & Sertifikasi"
        draw.text((70, 1040), left_txt, fill=HEX_TEXT_MUTED, font=self.f_foot)

        pres_txt = f"Presenter: {presenter}"
        bbox_p = draw.textbbox((0, 0), pres_txt, font=self.f_foot_b)
        w_p = bbox_p[2] - bbox_p[0]
        draw.text((self.width - 70 - w_p, 1040), pres_txt, fill=HEX_DEEP_TEAL, font=self.f_foot_b)

    def _render_page(self, data):
        s_num = data["slide_num"]
        img = Image.new("RGB", (self.width, self.height), "#FFFFFF")
        draw = ImageDraw.Draw(img)

        if s_num == 1:
            self._draw_page_1(img, draw, data)
        else:
            self._render_header(img, draw, data["title"], data["subtitle"], data["category"], s_num)
            self._render_footer(draw, data["presenter"])

            if s_num == 2:
                self._draw_page_2(img, draw, data)
            elif s_num == 3:
                self._draw_page_3(img, draw, data)
            elif s_num == 4:
                self._draw_page_diagram(img, draw, data)
            elif s_num == 5:
                self._draw_page_5(img, draw, data)
            elif s_num == 6:
                self._draw_page_diagram(img, draw, data)
            elif s_num == 7:
                self._draw_page_diagram(img, draw, data)
            elif s_num == 8:
                self._draw_page_8(img, draw, data)
            elif s_num == 9:
                self._draw_page_diagram(img, draw, data)
            elif s_num == 10:
                self._draw_page_10(img, draw, data)
            elif s_num == 11:
                self._draw_page_diagram(img, draw, data)
            elif s_num == 12:
                self._draw_page_12(img, draw, data)
            elif s_num == 13:
                self._draw_page_diagram(img, draw, data)
            elif s_num == 14:
                self._draw_page_14(img, draw, data)
            elif s_num == 15:
                self._draw_page_15(img, draw, data)
            elif s_num == 16:
                self._draw_page_16(img, draw, data)

        return img

    def generate(self, output_pdf_path):
        doc = fitz.open()

        temp_img_paths = []
        for idx, data in enumerate(SLIDES_DATA):
            page_img = self._render_page(data)
            temp_path = os.path.join(WORKSPACE_DIR, f"temp_slide_{idx+1}.jpg")
            page_img.save(temp_path, "JPEG", quality=92, optimize=True)
            temp_img_paths.append(temp_path)

            page = doc.new_page(width=self.width, height=self.height)
            page.insert_image(fitz.Rect(0, 0, self.width, self.height), filename=temp_path)

        doc.save(output_pdf_path, deflate=True)
        doc.close()

        # Clean up temp images
        for p in temp_img_paths:
            if os.path.exists(p):
                os.remove(p)

        print(f"[PDF] Berhasil membuat PDF tajam 1920x1080: {output_pdf_path}")

    # --- INDIVIDUAL PDF DRAWERS ---
    def _draw_page_1(self, img, draw, data):
        draw.rectangle([0, 0, self.width, 24], fill=HEX_DEEP_TEAL)

        # Header Badge
        b_txt = "PT PLN NUSANTARA POWER SERVICES — DIVISI TRAINING & DEVELOPMENT CENTER (TDC)"
        draw.rounded_rectangle([90, 60, 920, 105], radius=8, fill=HEX_CYAN)
        draw.text((115, 72), b_txt, fill="#FFFFFF", font=self.f_card_h)

        # Big Title
        draw.text((90, 130), "TRANSFORMASI SISTEM INFORMASI MONITORING", fill=HEX_DEEP_TEAL, font=self.f_cover_t)
        draw.text((90, 180), "PELATIHAN & SERTIFIKASI PEGAWAI", fill=HEX_DEEP_TEAL, font=self.f_cover_t)

        draw.text((90, 245), "Rancang Bangun Arsitektur MVC Terstandarisasi, Database Relasional 8 Tabel, & Otomasi Dual-Tier Notifikasi", fill=HEX_NAVY, font=self.f_cover_s)

        # Logo on Right
        if os.path.exists(LOGO_PATH):
            logo_img = Image.open(LOGO_PATH).convert("RGBA")
            logo_img.thumbnail((200, 200), Image.Resampling.LANCZOS)
            img.paste(logo_img, (self.width - 290, 70), mask=logo_img)

        # Divider line
        draw.rectangle([90, 310, self.width - 90, 316], fill=HEX_CYAN)

        draw.text((90, 340), "TIM PENGEMBANG REKAYASA SISTEM — DEPARTEMEN TEKNIK KOMPUTER FTEIC ITS", fill=HEX_DEEP_TEAL, font=self.f_card_h)

        # 3 Profile Cards Side-by-Side
        c_w = 550
        c_gap = 45
        c_top = 400
        c_h = 570

        for idx, m in enumerate(data["team"]):
            c_x = 90 + idx * (c_w + c_gap)
            draw.rounded_rectangle([c_x, c_top, c_x + c_w, c_top + c_h], radius=10, fill=HEX_BG_SLATE, outline=HEX_BORDER, width=2)
            draw.rounded_rectangle([c_x, c_top, c_x + c_w, c_top + 16], radius=4, fill=HEX_DEEP_TEAL if idx == 0 else (HEX_CYAN if idx == 1 else HEX_NAVY))

            draw.text((c_x + 25, c_top + 35), m["name"], fill=HEX_DEEP_TEAL, font=self.f_card_h)
            draw.text((c_x + 25, c_top + 70), f"{m['nrp']} • {m['role']}", fill=HEX_NAVY, font=self.f_body_b)
            draw.text((c_x + 25, c_top + 98), m["dept"], fill=HEX_TEXT_MUTED, font=self.f_small)

            draw.line([c_x + 25, c_top + 130, c_x + c_w - 25, c_top + 130], fill=HEX_BORDER, width=1)

            draw.text((c_x + 25, c_top + 145), "Spesialisasi & Kontribusi Utama:", fill=HEX_DEEP_TEAL, font=self.f_body_b)
            self._draw_wrapped(draw, m["focus"], self.f_body, HEX_TEXT_DARK, c_x + 25, c_top + 180, c_w - 50, line_spacing=6)

        self._render_footer(draw, "Ahmad Dafa Salam (Lead System Architect)")

    def _draw_page_2(self, img, draw, data):
        c_top = 175
        c_h = 810

        # Left Column (width 820)
        c1_x = 70
        c1_w = 840
        draw.rounded_rectangle([c1_x, c_top, c1_x + c1_w, c_top + c_h], radius=8, fill=HEX_BG_SLATE, outline=HEX_BORDER, width=2)
        draw.text((c1_x + 35, c_top + 30), data["left_card"]["title"], fill=HEX_DEEP_TEAL, font=self.f_card_h)

        curr_y = c_top + 80
        for item in data["left_card"]["items"]:
            draw.text((c1_x + 35, curr_y), "•", fill=HEX_CYAN, font=self.f_card_h)
            curr_y = self._draw_wrapped(draw, item, self.f_body, HEX_TEXT_DARK, c1_x + 65, curr_y, c1_w - 100, line_spacing=6)
            curr_y += 24

        # Right Column (width 900)
        c2_x = 950
        c2_w = 900
        draw.rounded_rectangle([c2_x, c_top, c2_x + c2_w, c_top + c_h], radius=8, fill="#FFFFFF", outline=HEX_BORDER, width=2)
        draw.text((c2_x + 35, c_top + 30), data["right_card"]["title"], fill=HEX_STATUS_EXPIRED, font=self.f_card_h)

        curr_y = c_top + 80
        for item in data["right_card"]["items"]:
            draw.rounded_rectangle([c2_x + 32, curr_y + 2, c2_x + 58, curr_y + 22], radius=4, fill=HEX_BG_EXPIRED, outline=HEX_STATUS_EXPIRED, width=1)
            draw.text((c2_x + 41, curr_y + 3), "!", fill=HEX_STATUS_EXPIRED, font=self.f_small_b)
            curr_y = self._draw_wrapped(draw, item, self.f_body, HEX_TEXT_DARK, c2_x + 70, curr_y, c2_w - 105, line_spacing=4)
            curr_y += 14

    def _draw_page_3(self, img, draw, data):
        # 4 KPI Cards
        m_top = 165
        m_w = 420
        m_gap = 30
        m_h = 110

        for idx, m in enumerate(data["metrics"]):
            mx = 70 + idx * (m_w + m_gap)
            draw.rounded_rectangle([mx, m_top, mx + m_w, m_top + m_h], radius=8, fill=HEX_BG_SLATE, outline=HEX_CYAN, width=2)
            draw.text((mx + 25, m_top + 15), m["val"], fill=HEX_DEEP_TEAL, font=self.f_num_big)
            draw.text((mx + 25, m_top + 60), f"{m['lbl']} • {m['sub']}", fill=HEX_NAVY, font=self.f_body_b)

        # Comparison Table below
        tbl_top = 305
        tbl_x = 70
        tbl_w = 1780
        tbl_h = 680

        draw.rounded_rectangle([tbl_x, tbl_top, tbl_x + tbl_w, tbl_top + tbl_h], radius=8, fill="#FFFFFF", outline=HEX_BORDER, width=2)

        # Header Row
        draw.rectangle([tbl_x, tbl_top, tbl_x + tbl_w, tbl_top + 50], fill=HEX_DEEP_TEAL)
        draw.text((tbl_x + 25, tbl_top + 15), "Dimensi Arsitektur", fill="#FFFFFF", font=self.f_body_b)
        draw.text((tbl_x + 360, tbl_top + 15), "Prototipe Awal (Sains Data UNESA)", fill="#FFFFFF", font=self.f_body_b)
        draw.text((tbl_x + 1020, tbl_top + 15), "Sistem Baru Terstandarisasi (Tim ITS)", fill="#FFFFFF", font=self.f_body_b)

        # Rows
        row_h = 75
        for idx, (dim, before, after) in enumerate(data["table_rows"]):
            ry = tbl_top + 50 + idx * row_h
            bg_col = "#FFFFFF" if idx % 2 == 0 else HEX_BG_SLATE
            draw.rectangle([tbl_x, ry, tbl_x + tbl_w, ry + row_h], fill=bg_col)
            draw.line([tbl_x, ry + row_h, tbl_x + tbl_w, ry + row_h], fill=HEX_BORDER, width=1)

            draw.text((tbl_x + 25, ry + 22), dim, fill=HEX_DEEP_TEAL, font=self.f_body_b)
            self._draw_wrapped(draw, before, self.f_small, HEX_STATUS_EXPIRED, tbl_x + 360, ry + 15, 620, line_spacing=3)
            self._draw_wrapped(draw, after, self.f_body_b, HEX_STATUS_AKTIF, tbl_x + 1020, ry + 15, 720, line_spacing=3)

    def _draw_page_diagram(self, img, draw, data):
        c_top = 170
        c_h = 820

        # Left Column: Bullets (width 740)
        l_x = 70
        l_w = 750
        draw.rounded_rectangle([l_x, c_top, l_x + l_w, c_top + c_h], radius=8, fill=HEX_BG_SLATE, outline=HEX_BORDER, width=2)
        draw.text((l_x + 30, c_top + 25), "POIN KUNCI REKAYASA & KONTRAK SISTEM", fill=HEX_DEEP_TEAL, font=self.f_card_h)

        curr_y = c_top + 70
        for title, desc in data["bullet_points"]:
            draw.text((l_x + 30, curr_y), f"•  {title}", fill=HEX_NAVY, font=self.f_body_b)
            curr_y += 24
            curr_y = self._draw_wrapped(draw, desc, self.f_small, HEX_TEXT_DARK, l_x + 50, curr_y, l_w - 80, line_spacing=3)
            curr_y += 16

        # Right Column: Diagram (width 1000)
        r_x = 850
        r_w = 1000
        draw.rounded_rectangle([r_x, c_top, r_x + r_w, c_top + c_h], radius=8, fill="#FFFFFF", outline=HEX_BORDER, width=2)

        # Header bar for diagram
        draw.rectangle([r_x, c_top, r_x + r_w, c_top + 45], fill=HEX_DEEP_TEAL)
        draw.text((r_x + 25, c_top + 12), data["diagram_title"], fill="#FFFFFF", font=self.f_small_b)

        # Paste Diagram Image
        if os.path.exists(data["diagram_path"]):
            im = Image.open(data["diagram_path"])
            im_w, im_h = im.size
            max_pw = r_w - 40
            max_ph = c_h - 75

            aspect = im_w / im_h
            t_aspect = max_pw / max_ph

            if aspect > t_aspect:
                fw = max_pw
                fh = int(max_pw / aspect)
            else:
                fh = max_ph
                fw = int(max_ph * aspect)

            im_res = im.resize((fw, fh), Image.Resampling.LANCZOS)
            px = r_x + (r_w - fw) // 2
            py = c_top + 55 + (max_ph - fh) // 2
            img.paste(im_res, (px, py))

    def _draw_page_5(self, img, draw, data):
        c_top = 175
        c_w = 570
        c_gap = 35
        c_h = 510

        for idx, layer in enumerate(data["layers"]):
            cx = 70 + idx * (c_w + c_gap)
            draw.rounded_rectangle([cx, c_top, cx + c_w, c_top + c_h], radius=8, fill=HEX_BG_SLATE, outline=HEX_BORDER, width=2)
            draw.rectangle([cx, c_top, cx + c_w, c_top + 50], fill=HEX_DEEP_TEAL if idx == 0 else (HEX_CYAN if idx == 1 else HEX_NAVY))
            draw.text((cx + 25, c_top + 15), layer["name"], fill="#FFFFFF", font=self.f_card_h)

            draw.text((cx + 25, c_top + 70), f"Penanggung Jawab: {layer['author']}", fill=HEX_DEEP_TEAL, font=self.f_body_b)
            draw.text((cx + 25, c_top + 100), f"Teknologi: {layer['tech']}", fill=HEX_NAVY, font=self.f_body_b)

            draw.line([cx + 25, c_top + 135, cx + c_w - 25, c_top + 135], fill=HEX_BORDER, width=1)

            draw.text((cx + 25, c_top + 155), "Fungsi & Peran Utama:", fill=HEX_DEEP_TEAL, font=self.f_body_b)
            y = self._draw_wrapped(draw, layer["desc"], self.f_body, HEX_TEXT_DARK, cx + 25, c_top + 185, c_w - 50, line_spacing=5)

            draw.text((cx + 25, y + 20), "Prinsip Utama:", fill=HEX_DEEP_TEAL, font=self.f_body_b)
            self._draw_wrapped(draw, layer["rule"], self.f_body, HEX_TEXT_MUTED, cx + 25, y + 50, c_w - 50, line_spacing=5)

        # Bottom Box: Loop Back
        bx = 70
        by = 715
        bw = 1780
        bh = 270
        draw.rounded_rectangle([bx, by, bx + bw, by + bh], radius=8, fill="#FFFFFF", outline=HEX_CYAN, width=2)
        draw.rounded_rectangle([bx + 35, by + 24, bx + 185, by + 54], radius=6, fill=HEX_DEEP_TEAL)
        draw.text((bx + 50, by + 30), "LOOP-BACK GUARD", fill="#FFFFFF", font=self.f_small_b)
        draw.text((bx + 200, by + 26), data['loop_back_box']['title'], fill=HEX_DEEP_TEAL, font=self.f_card_h)
        self._draw_wrapped(draw, data['loop_back_box']['desc'], self.f_body, HEX_TEXT_DARK, bx + 35, by + 75, bw - 70, line_spacing=8)

    def _draw_page_8(self, img, draw, data):
        c_top = 175
        c_w = 870
        c_gap = 40
        c_h = 490

        for idx, col in enumerate(data["comparison"]):
            cx = 70 + idx * (c_w + c_gap)
            draw.rounded_rectangle([cx, c_top, cx + c_w, c_top + c_h], radius=8, fill=HEX_BG_SLATE, outline=HEX_BORDER, width=2)
            draw.rectangle([cx, c_top, cx + c_w, c_top + 50], fill=HEX_STATUS_AKTIF if idx == 0 else HEX_DEEP_TEAL)
            draw.text((cx + 25, c_top + 15), f"{col['title']}  •  [{col['badge']}]", fill="#FFFFFF", font=self.f_card_h)

            curr_y = c_top + 75
            for item in col["items"]:
                draw.text((cx + 25, curr_y), "•", fill=HEX_CYAN, font=self.f_card_h)
                curr_y = self._draw_wrapped(draw, item, self.f_body, HEX_TEXT_DARK, cx + 55, curr_y, c_w - 80, line_spacing=6)
                curr_y += 18

        # Bottom Left: Calc box
        b1_x = 70
        b1_y = 695
        b1_w = 870
        b1_h = 290
        draw.rounded_rectangle([b1_x, b1_y, b1_x + b1_w, b1_y + b1_h], radius=8, fill="#FFFFFF", outline=HEX_BORDER, width=2)
        draw.rounded_rectangle([b1_x + 30, b1_y + 24, b1_x + 135, b1_y + 52], radius=5, fill=HEX_CYAN)
        draw.text((b1_x + 44, b1_y + 30), "FORMULA", fill="#FFFFFF", font=self.f_small_b)
        draw.text((b1_x + 150, b1_y + 25), data['calc_box']['title'], fill=HEX_DEEP_TEAL, font=self.f_card_h)
        draw.text((b1_x + 30, b1_y + 70), f"Rumus: {data['calc_box']['formula']}", fill=HEX_NAVY, font=self.f_body_b)
        self._draw_wrapped(draw, data['calc_box']['note'], self.f_body, HEX_TEXT_DARK, b1_x + 30, b1_y + 115, b1_w - 60, line_spacing=6)

        # Bottom Right: Status indicator box
        b2_x = 980
        b2_y = 695
        b2_w = 870
        b2_h = 290
        draw.rounded_rectangle([b2_x, b2_y, b2_x + b2_w, b2_y + b2_h], radius=8, fill="#FFFFFF", outline=HEX_BORDER, width=2)
        draw.rounded_rectangle([b2_x + 30, b2_y + 24, b2_x + 155, b2_y + 52], radius=5, fill=HEX_DEEP_TEAL)
        draw.text((b2_x + 42, b2_y + 30), "3 INDIKATOR", fill="#FFFFFF", font=self.f_small_b)
        draw.text((b2_x + 170, b2_y + 25), "Ambang Batas Status 3 Warna Korporat PLN", fill=HEX_DEEP_TEAL, font=self.f_card_h)

        sy = b2_y + 75
        for st in data["status_indicators"]:
            col = HEX_STATUS_AKTIF if st["status"] == "AKTIF" else (HEX_STATUS_WARNING if st["status"] == "WARNING" else HEX_STATUS_EXPIRED)
            draw.rounded_rectangle([b2_x + 30, sy, b2_x + 130, sy + 35], radius=6, fill=col)
            draw.text((b2_x + 45, sy + 8), st["status"], fill="#FFFFFF", font=self.f_small_b)
            draw.text((b2_x + 145, sy + 8), f"{st['cond']}  —  {st['desc']}", fill=HEX_TEXT_DARK, font=self.f_body)
            sy += 55

    def _draw_page_10(self, img, draw, data):
        c_top = 180
        c_w = 570
        c_gap = 35
        c_h = 800

        for idx, card in enumerate(data["cards"]):
            cx = 70 + idx * (c_w + c_gap)
            draw.rounded_rectangle([cx, c_top, cx + c_w, c_top + c_h], radius=8, fill=HEX_BG_SLATE, outline=HEX_BORDER, width=2)
            draw.rectangle([cx, c_top, cx + c_w, c_top + 50], fill=HEX_DEEP_TEAL if idx == 0 else (HEX_CYAN if idx == 1 else HEX_NAVY))
            draw.text((cx + 25, c_top + 15), card["badge"], fill="#FFFFFF", font=self.f_card_h)

            draw.text((cx + 25, c_top + 75), card["title"], fill=HEX_DEEP_TEAL, font=self.f_card_h)

            curr_y = c_top + 130
            for item in card["items"]:
                draw.text((cx + 25, curr_y), "•", fill=HEX_CYAN, font=self.f_card_h)
                curr_y = self._draw_wrapped(draw, item, self.f_body, HEX_TEXT_DARK, cx + 50, curr_y, c_w - 75, line_spacing=8)
                curr_y += 24

    def _draw_page_12(self, img, draw, data):
        # 2x2 Grid with Embedded Vector UI Mockups
        c_w = 870
        c_gap = 40
        c_h = 385
        row_gap = 30

        for idx, card in enumerate(data["ux_cards"]):
            c_idx = idx % 2
            r_idx = idx // 2
            cx = 70 + c_idx * (c_w + c_gap)
            cy = 180 + r_idx * (c_h + row_gap)

            draw.rounded_rectangle([cx, cy, cx + c_w, cy + c_h], radius=8, fill="#FFFFFF", outline=HEX_BORDER, width=2)
            stripe_col = HEX_DEEP_TEAL if idx == 0 else (HEX_CYAN if idx == 1 else (HEX_STATUS_AKTIF if idx == 2 else HEX_NAVY))
            draw.rectangle([cx, cy, cx + 16, cy + c_h], fill=stripe_col)

            draw.text((cx + 40, cy + 22), f"Pilar {idx+1}: {card['title']}", fill=HEX_DEEP_TEAL, font=self.f_card_h)
            self._draw_wrapped(draw, card["desc"], self.f_body, HEX_TEXT_DARK, cx + 40, cy + 62, c_w - 75, line_spacing=5)

            # Visual UI Mockup Panel inside bottom half of card
            mx = cx + 40
            my = cy + 210
            mw = c_w - 70
            mh = 150
            draw.rounded_rectangle([mx, my, mx + mw, my + mh], radius=6, fill=HEX_BG_SLATE, outline=HEX_BORDER, width=1)

            if idx == 0:
                # Bar Chart + Donut Proportion Mockup
                draw.text((mx + 20, my + 12), "Pratinjau Grafik: Grouped Bar Chart per Tahun & Proporsi 3 Warna", fill=HEX_NAVY, font=self.f_small_b)
                years = [("2024", 82, 24, 12), ("2025", 95, 32, 18), ("2026", 110, 28, 8)]
                for y_i, (yr, g_h, w_h, r_h) in enumerate(years):
                    bx_g = mx + 35 + y_i * 155
                    base_y = my + 122
                    draw.rectangle([bx_g, base_y - int(g_h * 0.65), bx_g + 26, base_y], fill=HEX_STATUS_AKTIF)
                    draw.rectangle([bx_g + 30, base_y - int(w_h * 0.65), bx_g + 56, base_y], fill=HEX_STATUS_WARNING)
                    draw.rectangle([bx_g + 60, base_y - int(r_h * 0.65), bx_g + 86, base_y], fill=HEX_STATUS_EXPIRED)
                    draw.text((bx_g + 22, base_y + 5), yr, fill=HEX_TEXT_MUTED, font=self.f_small_b)
                # Legend + Proportion Summary on right
                draw.rounded_rectangle([mx + 510, my + 38, mx + mw - 20, my + 132], radius=6, fill="#FFFFFF", outline=HEX_BORDER, width=1)
                draw.text((mx + 528, my + 48), "Donut Proporsi Total:", fill=HEX_DEEP_TEAL, font=self.f_small_b)
                draw.rectangle([mx + 528, my + 74, mx + 670, my + 90], fill=HEX_STATUS_AKTIF)
                draw.rectangle([mx + 670, my + 74, mx + 725, my + 90], fill=HEX_STATUS_WARNING)
                draw.rectangle([mx + 725, my + 74, mx + 755, my + 90], fill=HEX_STATUS_EXPIRED)
                draw.text((mx + 528, my + 100), "Aktif 74%  |  Warning 17%  |  Expired 9%", fill=HEX_TEXT_DARK, font=self.f_small_b)
            elif idx == 1:
                # Collapsible 'Lihat Detail' Mockup
                draw.text((mx + 20, my + 12), "State Default: Tabel Detail Tertutup (hide_detail_table_by_default = True)", fill=HEX_NAVY, font=self.f_small_b)
                draw.rounded_rectangle([mx + 20, my + 42, mx + 360, my + 82], radius=6, fill=HEX_DEEP_TEAL)
                draw.text((mx + 42, my + 53), "Lihat Detail Tabel Rincian (Klik Toggle)", fill="#FFFFFF", font=self.f_small_b)
                draw.rounded_rectangle([mx + 380, my + 42, mx + mw - 20, my + 82], radius=6, fill="#FFFFFF", outline=HEX_CYAN, width=1)
                draw.text((mx + 398, my + 53), "DOM Toggle: #detail-table-wrapper.hidden <-> visible", fill=HEX_DEEP_TEAL, font=self.f_small_b)
                draw.text((mx + 20, my + 98), "Manfaat Eksekutif: Halaman Dashboard Manajemen bebas clutter; pimpinan fokus pada KPI & Grafik lebih dulu.", fill=HEX_TEXT_MUTED, font=self.f_small)
            elif idx == 2:
                # Riwayat Modal Timeline Mockup
                draw.text((mx + 20, my + 12), "Linimasa Modal Riwayat Sertifikat (Tabel: riwayat_sertifikasi)", fill=HEX_NAVY, font=self.f_small_b)
                steps = [
                    ("Periode Ke-1 (2020-2023)", "TERARSIP [PDF]", HEX_BG_SLATE, HEX_DEEP_TEAL),
                    ("Periode Ke-2 (2023-2026)", "TERARSIP [PDF]", HEX_BG_SLATE, HEX_DEEP_TEAL),
                    ("Periode Ke-3 (2026-2029)", "AKTIF SAAT INI", HEX_BG_AKTIF, HEX_STATUS_AKTIF)
                ]
                for s_i, (st_lbl, st_b, bg_c, fg_c) in enumerate(steps):
                    sx = mx + 20 + s_i * 255
                    draw.rounded_rectangle([sx, my + 45, sx + 235, my + 130], radius=6, fill=bg_c, outline=fg_c, width=2)
                    draw.text((sx + 14, my + 58), st_lbl, fill=HEX_TEXT_DARK, font=self.f_small_b)
                    draw.rounded_rectangle([sx + 14, my + 88, sx + 165, my + 116], radius=4, fill=fg_c)
                    draw.text((sx + 24, my + 94), st_b, fill="#FFFFFF", font=self.f_small_b)
            else:
                # Sticky Header CSS Mockup
                draw.rectangle([mx + 15, my + 15, mx + mw - 15, my + 52], fill=HEX_DEEP_TEAL)
                draw.text((mx + 30, my + 25), "THEAD STICKY (position: sticky; top: 0; z-index: 20)  |  NID  |  Nama Pegawai  |  Status", fill="#FFFFFF", font=self.f_small_b)
                draw.rectangle([mx + 15, my + 52, mx + mw - 15, my + 90], fill="#FFFFFF", outline=HEX_BORDER, width=1)
                draw.text((mx + 30, my + 63), "Baris #142  |  9510004D  |  Budi Santoso  |  SKT Pembangkit (3 Tahun)  |  AKTIF", fill=HEX_TEXT_DARK, font=self.f_small)
                draw.rectangle([mx + 15, my + 90, mx + mw - 15, my + 128], fill=HEX_BG_SLATE, outline=HEX_BORDER, width=1)
                draw.text((mx + 30, my + 101), "Baris #143  |  8810001A  |  Hendra Wijaya |  K3 Listrik (5 Tahun)      |  WARNING", fill=HEX_TEXT_DARK, font=self.f_small)

    def _draw_page_14(self, img, draw, data):
        c_top = 175
        c_w = 570
        c_gap = 35
        c_h = 520

        for idx, eng in enumerate(data["engineers"]):
            cx = 70 + idx * (c_w + c_gap)
            draw.rounded_rectangle([cx, c_top, cx + c_w, c_top + c_h], radius=8, fill=HEX_BG_SLATE, outline=HEX_BORDER, width=2)
            draw.rectangle([cx, c_top, cx + c_w, c_top + 50], fill=HEX_DEEP_TEAL if idx == 0 else (HEX_CYAN if idx == 1 else HEX_NAVY))
            draw.text((cx + 25, c_top + 15), eng["name"], fill="#FFFFFF", font=self.f_card_h)

            draw.text((cx + 25, c_top + 70), f"{eng['role']}", fill=HEX_NAVY, font=self.f_body_b)
            draw.text((cx + 25, c_top + 98), f"{eng['branch']}  •  {eng['loc']}", fill=HEX_DEEP_TEAL, font=self.f_body_b)

            draw.line([cx + 25, c_top + 130, cx + c_w - 25, c_top + 130], fill=HEX_BORDER, width=1)
            draw.text((cx + 25, c_top + 145), "Modul & Kode yang Dibangun:", fill=HEX_DEEP_TEAL, font=self.f_body_b)

            curr_y = c_top + 180
            for item in eng["deliverables"]:
                draw.text((cx + 25, curr_y), "•", fill=HEX_CYAN, font=self.f_card_h)
                curr_y = self._draw_wrapped(draw, item, self.f_small, HEX_TEXT_DARK, cx + 50, curr_y, c_w - 75, line_spacing=4)
                curr_y += 10

        # Bottom Git Workflow Box
        bx = 70
        by = 725
        bw = 1780
        bh = 260
        draw.rounded_rectangle([bx, by, bx + bw, by + bh], radius=8, fill="#FFFFFF", outline=HEX_CYAN, width=2)
        draw.rounded_rectangle([bx + 35, by + 24, bx + 180, by + 52], radius=5, fill=HEX_DEEP_TEAL)
        draw.text((bx + 50, by + 30), "GIT WORKFLOW", fill="#FFFFFF", font=self.f_small_b)
        draw.text((bx + 195, by + 25), data['workflow_box']['title'], fill=HEX_DEEP_TEAL, font=self.f_card_h)
        self._draw_wrapped(draw, data['workflow_box']['desc'], self.f_body, HEX_TEXT_DARK, bx + 35, by + 75, bw - 70, line_spacing=8)

    def _draw_page_15(self, img, draw, data):
        c_top = 175
        c_w = 420
        c_gap = 33
        c_h = 420

        for idx, qa in enumerate(data["qa_sprints"]):
            cx = 70 + idx * (c_w + c_gap)
            draw.rounded_rectangle([cx, c_top, cx + c_w, c_top + c_h], radius=8, fill=HEX_BG_SLATE, outline=HEX_BORDER, width=2)
            draw.rectangle([cx, c_top, cx + c_w, c_top + 50], fill=HEX_STATUS_AKTIF)
            draw.text((cx + 25, c_top + 15), qa["pass_rate"], fill="#FFFFFF", font=self.f_card_h)

            draw.text((cx + 25, c_top + 75), qa["day"], fill=HEX_DEEP_TEAL, font=self.f_card_h)
            draw.text((cx + 25, c_top + 120), "Cakupan Pengujian:", fill=HEX_NAVY, font=self.f_body_b)
            self._draw_wrapped(draw, qa["tests"], self.f_body, HEX_TEXT_DARK, cx + 25, c_top + 155, c_w - 50, line_spacing=6)

        # Bottom Matrix Box
        bx = 70
        by = 630
        bw = 1780
        bh = 360
        draw.rounded_rectangle([bx, by, bx + bw, by + bh], radius=8, fill="#FFFFFF", outline=HEX_BORDER, width=2)
        draw.rounded_rectangle([bx + 35, by + 24, bx + 200, by + 52], radius=5, fill=HEX_STATUS_AKTIF)
        draw.text((bx + 48, by + 30), "MATRIKS 4 AKTOR", fill="#FFFFFF", font=self.f_small_b)
        draw.text((bx + 215, by + 25), data['matrix_title'], fill=HEX_DEEP_TEAL, font=self.f_card_h)

        my = by + 80
        for role, desc in data["matrix_roles"]:
            draw.rounded_rectangle([bx + 35, my, bx + 180, my + 38], radius=6, fill=HEX_DEEP_TEAL)
            draw.text((bx + 50, my + 10), role, fill="#FFFFFF", font=self.f_body_b)
            draw.text((bx + 200, my + 10), f"—  {desc}", fill=HEX_TEXT_DARK, font=self.f_body)
            my += 60

    def _draw_page_16(self, img, draw, data):
        c_top = 175
        c_w = 420
        c_gap = 33
        c_h = 510

        for idx, p in enumerate(data["pillars"]):
            cx = 70 + idx * (c_w + c_gap)
            draw.rounded_rectangle([cx, c_top, cx + c_w, c_top + c_h], radius=8, fill=HEX_BG_SLATE, outline=HEX_BORDER, width=2)
            draw.rectangle([cx, c_top, cx + c_w, c_top + 50], fill=HEX_DEEP_TEAL if idx % 2 == 0 else HEX_CYAN)
            draw.text((cx + 25, c_top + 15), f"PILAR {p['num']}", fill="#FFFFFF", font=self.f_card_h)

            draw.text((cx + 25, c_top + 75), p["title"], fill=HEX_DEEP_TEAL, font=self.f_card_h)
            self._draw_wrapped(draw, p["desc"], self.f_body, HEX_TEXT_DARK, cx + 25, c_top + 140, c_w - 50, line_spacing=8)

        # Closing Statement
        bx = 70
        by = 720
        bw = 1780
        bh = 265
        draw.rounded_rectangle([bx, by, bx + bw, by + bh], radius=8, fill="#FFFFFF", outline=HEX_STATUS_AKTIF, width=2)
        draw.rounded_rectangle([bx + 35, by + 24, bx + 225, by + 54], radius=5, fill=HEX_STATUS_AKTIF)
        draw.text((bx + 50, by + 30), "PRODUCTION READY", fill="#FFFFFF", font=self.f_small_b)
        draw.text((bx + 240, by + 25), data['closing_box']['title'], fill=HEX_STATUS_AKTIF, font=self.f_card_h)
        self._draw_wrapped(draw, data['closing_box']['text'], self.f_cover_s, HEX_DEEP_TEAL, bx + 35, by + 80, bw - 70, line_spacing=8)


# ==============================================================================
# BAGIAN 3: GENERATOR HTML5/CSS3 INTERAKTIF (16:9 LIGHT MODE STANDALONE)
# ==============================================================================
class HTMLDeckGenerator:
    def __init__(self):
        pass

    def generate(self, output_html_path):
        slides_html = []
        nav_options = []

        for data in SLIDES_DATA:
            s_num = data["slide_num"]
            cat = data["category"]
            title = data["title"]
            subtitle = data["subtitle"]
            presenter = data["presenter"]

            nav_options.append(f'<option value="{s_num}">Slide {s_num:02d}: {title[:40]}...</option>')

            if s_num == 1:
                content = self._render_slide_1_html(data)
            elif s_num == 2:
                content = self._render_slide_2_html(data)
            elif s_num == 3:
                content = self._render_slide_3_html(data)
            elif data.get("has_diagram", False):
                content = self._render_slide_diagram_html(data)
            elif s_num == 5:
                content = self._render_slide_5_html(data)
            elif s_num == 8:
                content = self._render_slide_8_html(data)
            elif s_num == 10:
                content = self._render_slide_10_html(data)
            elif s_num == 12:
                content = self._render_slide_12_html(data)
            elif s_num == 14:
                content = self._render_slide_14_html(data)
            elif s_num == 15:
                content = self._render_slide_15_html(data)
            elif s_num == 16:
                content = self._render_slide_16_html(data)
            else:
                content = "<p>Slide Content</p>"

            header_html = ""
            if s_num > 1:
                header_html = f"""
                <header class="slide-header">
                    <div class="header-left">
                        <span class="category-badge">SLIDE {s_num:02d} / 16 • {cat}</span>
                        <h2 class="slide-title">{title}</h2>
                        <p class="slide-subtitle">{subtitle}</p>
                    </div>
                    <div class="header-right">
                        <img src="pln_logo.png" alt="PLN Logo" class="header-logo" onerror="this.style.display='none'">
                    </div>
                </header>
                """

            footer_html = f"""
            <footer class="slide-footer">
                <span class="footer-left">PT PLN Nusantara Power Services — Divisi TDC • Sistem Monitoring Pelatihan & Sertifikasi</span>
                <span class="footer-right">Presenter: <strong>{presenter}</strong></span>
            </footer>
            """

            slides_html.append(f"""
            <section class="slide {'active' if s_num == 1 else ''}" id="slide-{s_num}">
                {header_html}
                <div class="slide-body">
                    {content}
                </div>
                {footer_html}
            </section>
            """)

        html_template = f"""<!DOCTYPE html>
<html lang="id">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Presentasi Final Evaluasi TDC PT PLN Nusantara Power Services</title>
    <style>
        :root {{
            --pln-deep-teal: #035B71;
            --pln-navy: #003366;
            --pln-cyan: #00A2B9;
            --pln-cyan-light: #E0F2FE;
            --bg-light: #FFFFFF;
            --bg-slate: #F8FAFC;
            --text-dark: #0F172A;
            --text-muted: #475569;
            --border-color: #CBD5E1;
            --status-aktif: #16A34A;
            --status-warning: #D97706;
            --status-expired: #DC2626;
            --bg-aktif: #DCFCE7;
            --bg-warning: #FEF9C3;
            --bg-expired: #FEE2E2;
        }}

        * {{
            box-sizing: border-box;
            margin: 0;
            padding: 0;
        }}

        body {{
            font-family: 'Segoe UI', -apple-system, BlinkMacSystemFont, Roboto, sans-serif;
            background-color: #0F172A;
            color: var(--text-dark);
            display: flex;
            flex-direction: column;
            justify-content: center;
            align-items: center;
            min-height: 100vh;
            overflow: hidden;
        }}

        /* PRESENTATION STAGE (16:9 CONTAINER) */
        .stage-container {{
            width: 100vw;
            height: 56.25vw; /* 16:9 */
            max-height: 100vh;
            max-width: 177.78vh; /* 16:9 */
            position: relative;
            background: #FFFFFF;
            box-shadow: 0 25px 50px -12px rgba(0, 0, 0, 0.5);
            display: flex;
            flex-direction: column;
            overflow: hidden;
        }}

        .slide {{
            display: none;
            width: 100%;
            height: 100%;
            flex-direction: column;
            background: #FFFFFF;
            position: absolute;
            top: 0;
            left: 0;
        }}

        .slide.active {{
            display: flex;
        }}

        /* HEADER */
        .slide-header {{
            background: var(--pln-deep-teal);
            color: #FFFFFF;
            padding: 12px 35px 10px;
            border-bottom: 4px solid var(--pln-cyan);
            display: flex;
            justify-content: space-between;
            align-items: center;
            flex-shrink: 0;
        }}

        .category-badge {{
            display: inline-block;
            background: var(--pln-cyan);
            color: #FFFFFF;
            font-size: 11px;
            font-weight: 700;
            padding: 2px 10px;
            border-radius: 4px;
            margin-bottom: 4px;
            letter-spacing: 0.5px;
        }}

        .slide-title {{
            font-size: 20px;
            font-weight: 700;
            line-height: 1.2;
            color: #FFFFFF;
        }}

        .slide-subtitle {{
            font-size: 12px;
            color: var(--pln-cyan-light);
            margin-top: 2px;
        }}

        .header-logo {{
            height: 55px;
            width: auto;
            object-fit: contain;
        }}

        /* FOOTER */
        .slide-footer {{
            background: var(--bg-slate);
            border-top: 1px solid var(--border-color);
            padding: 8px 35px;
            display: flex;
            justify-content: space-between;
            font-size: 11.5px;
            color: var(--text-muted);
            flex-shrink: 0;
        }}

        .footer-right strong {{
            color: var(--pln-deep-teal);
        }}

        /* BODY AREA */
        .slide-body {{
            flex: 1;
            padding: 20px 35px;
            overflow: hidden;
            background: #FFFFFF;
            display: flex;
            flex-direction: column;
        }}

        /* CARDS & GRIDS */
        .grid-2 {{
            display: grid;
            grid-template-columns: 1fr 1fr;
            gap: 20px;
            height: 100%;
        }}

        .grid-3 {{
            display: grid;
            grid-template-columns: 1fr 1fr 1fr;
            gap: 20px;
            height: 100%;
        }}

        .grid-4 {{
            display: grid;
            grid-template-columns: repeat(4, 1fr);
            gap: 15px;
            height: 100%;
        }}

        .card {{
            background: var(--bg-slate);
            border: 1px solid var(--border-color);
            border-radius: 8px;
            padding: 16px;
            display: flex;
            flex-direction: column;
            overflow: hidden;
        }}

        .card-white {{
            background: #FFFFFF;
        }}

        .card-title {{
            font-size: 14px;
            font-weight: 700;
            color: var(--pln-deep-teal);
            margin-bottom: 10px;
            display: flex;
            align-items: center;
            gap: 8px;
        }}

        /* BULLET LIST */
        ul.styled-list {{
            list-style: none;
            font-size: 12px;
            color: var(--text-dark);
            line-height: 1.5;
        }}

        ul.styled-list li {{
            margin-bottom: 8px;
            position: relative;
            padding-left: 18px;
        }}

        ul.styled-list li::before {{
            content: "•";
            position: absolute;
            left: 0;
            color: var(--pln-cyan);
            font-size: 16px;
            line-height: 1;
        }}

        /* DIAGRAM SLIDE LAYOUT */
        .diagram-layout {{
            display: grid;
            grid-template-columns: 4.8fr 7.2fr;
            gap: 20px;
            height: 100%;
        }}

        .diagram-container {{
            background: #FFFFFF;
            border: 1px solid var(--border-color);
            border-radius: 8px;
            padding: 10px;
            display: flex;
            flex-direction: column;
            align-items: center;
            justify-content: center;
            overflow: hidden;
        }}

        .diagram-title-bar {{
            background: var(--pln-deep-teal);
            color: #FFFFFF;
            font-size: 11px;
            font-weight: 700;
            text-align: center;
            padding: 5px;
            border-radius: 4px;
            width: 100%;
            margin-bottom: 10px;
        }}

        .diagram-img {{
            max-width: 100%;
            max-height: calc(100% - 35px);
            object-fit: contain;
            border-radius: 4px;
        }}

        /* TABLES */
        .comparison-table {{
            width: 100%;
            border-collapse: collapse;
            font-size: 11px;
            background: #FFFFFF;
            border-radius: 6px;
            overflow: hidden;
        }}

        .comparison-table th {{
            background: var(--pln-deep-teal);
            color: #FFFFFF;
            padding: 8px 12px;
            text-align: left;
            font-weight: 600;
        }}

        .comparison-table td {{
            padding: 7px 12px;
            border-bottom: 1px solid var(--border-color);
        }}

        .comparison-table tr:nth-child(even) {{
            background: var(--bg-slate);
        }}

        /* FLOATING NAVIGATION TOOLBAR */
        .nav-toolbar {{
            position: fixed;
            bottom: 15px;
            left: 50%;
            transform: translateX(-50%);
            background: rgba(15, 23, 42, 0.9);
            backdrop-filter: blur(8px);
            padding: 8px 18px;
            border-radius: 30px;
            display: flex;
            align-items: center;
            gap: 12px;
            z-index: 1000;
            box-shadow: 0 10px 25px rgba(0,0,0,0.4);
            border: 1px solid rgba(255,255,255,0.15);
        }}

        .nav-btn {{
            background: var(--pln-deep-teal);
            color: #FFFFFF;
            border: none;
            padding: 6px 14px;
            border-radius: 20px;
            cursor: pointer;
            font-size: 12px;
            font-weight: 600;
            transition: all 0.2s;
        }}

        .nav-btn:hover {{
            background: var(--pln-cyan);
        }}

        .slide-counter {{
            color: #FFFFFF;
            font-size: 13px;
            font-weight: 700;
            min-width: 80px;
            text-align: center;
        }}

        .slide-select {{
            background: #1E293B;
            color: #FFFFFF;
            border: 1px solid #334155;
            padding: 5px 10px;
            border-radius: 6px;
            font-size: 11px;
            outline: none;
        }}

        /* PROGRESS BAR */
        .progress-bar {{
            position: absolute;
            top: 0;
            left: 0;
            height: 3px;
            background: var(--pln-cyan);
            width: 6.25%;
            z-index: 999;
            transition: width 0.3s;
        }}
    </style>
</head>
<body>

    <div class="stage-container" id="presentationStage">
        <div class="progress-bar" id="progressBar"></div>

        {''.join(slides_html)}

    </div>

    <!-- FLOATING CONTROLS -->
    <div class="nav-toolbar">
        <button class="nav-btn" onclick="prevSlide()">◀ Prev</button>
        <span class="slide-counter" id="slideCounter">01 / 16</span>
        <button class="nav-btn" onclick="nextSlide()">Next ▶</button>
        <select class="slide-select" id="slideSelect" onchange="goToSlide(parseInt(this.value))">
            {''.join(nav_options)}
        </select>
        <button class="nav-btn" onclick="toggleFullScreen()">⛶ Fullscreen</button>
    </div>

    <script>
        let currentSlide = 1;
        const totalSlides = 16;

        function showSlide(n) {{
            if (n < 1) n = 1;
            if (n > totalSlides) n = totalSlides;
            currentSlide = n;

            document.querySelectorAll('.slide').forEach(s => s.classList.remove('active'));
            const activeSlide = document.getElementById(`slide-${{currentSlide}}`);
            if (activeSlide) activeSlide.classList.add('active');

            document.getElementById('slideCounter').innerText = `${{currentSlide.toString().padStart(2, '0')}} / ${{totalSlides.toString().padStart(2, '0')}}`;
            document.getElementById('slideSelect').value = currentSlide;
            document.getElementById('progressBar').style.width = `${{(currentSlide / totalSlides) * 100}}%`;
        }}

        function nextSlide() {{
            if (currentSlide < totalSlides) showSlide(currentSlide + 1);
        }}

        function prevSlide() {{
            if (currentSlide > 1) showSlide(currentSlide - 1);
        }}

        function goToSlide(n) {{
            showSlide(n);
        }}

        function toggleFullScreen() {{
            const elem = document.getElementById("presentationStage");
            if (!document.fullscreenElement) {{
                if (elem.requestFullscreen) {{
                    elem.requestFullscreen();
                }} else if (elem.webkitRequestFullscreen) {{
                    elem.webkitRequestFullscreen();
                }}
            }} else {{
                if (document.exitFullscreen) {{
                    document.exitFullscreen();
                }}
            }}
        }}

        document.addEventListener('keydown', (e) => {{
            if (e.key === 'ArrowRight' || e.key === ' ' || e.key === 'PageDown') {{
                nextSlide();
            }} else if (e.key === 'ArrowLeft' || e.key === 'PageUp') {{
                prevSlide();
            }} else if (e.key === 'Home') {{
                showSlide(1);
            }} else if (e.key === 'End') {{
                showSlide(totalSlides);
            }} else if (e.key.toLowerCase() === 'f') {{
                toggleFullScreen();
            }}
        }});
    </script>
</body>
</html>
"""
        with open(output_html_path, "w", encoding="utf-8") as f:
            f.write(html_template)
        print(f"[HTML] Berhasil membuat slide deck interaktif: {output_html_path}")

    # --- HTML SLIDE RENDERERS ---
    def _render_slide_1_html(self, data):
        team_cards = ""
        for idx, m in enumerate(data["team"]):
            col_strip = "var(--pln-deep-teal)" if idx == 0 else ("var(--pln-cyan)" if idx == 1 else "var(--pln-navy)")
            team_cards += f"""
            <div class="card" style="border-top: 4px solid {col_strip};">
                <h4 style="font-size: 15px; color: var(--pln-deep-teal); font-weight: 700;">{m['name']}</h4>
                <div style="font-size: 12px; font-weight: 700; color: var(--pln-navy); margin: 3px 0;">{m['nrp']} • {m['role']}</div>
                <div style="font-size: 11px; color: var(--text-muted); font-style: italic;">{m['dept']}</div>
                <hr style="border: none; border-top: 1px solid var(--border-color); margin: 10px 0;">
                <div style="font-size: 11px; font-weight: 700; color: var(--pln-deep-teal); margin-bottom: 4px;">Spesialisasi & Kontribusi:</div>
                <div style="font-size: 11px; color: var(--text-dark); line-height: 1.4;">{m['focus']}</div>
            </div>
            """

        return f"""
        <div style="display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 12px;">
            <div>
                <span class="category-badge" style="font-size: 12px; padding: 4px 12px;">PT PLN NUSANTARA POWER SERVICES — DIVISI TDC</span>
                <h1 style="font-size: 26px; font-weight: 800; color: var(--pln-deep-teal); margin-top: 8px; line-height: 1.2;">
                    TRANSFORMASI SISTEM INFORMASI MONITORING<br>PELATIHAN & SERTIFIKASI PEGAWAI
                </h1>
                <p style="font-size: 14px; font-weight: 600; color: var(--pln-navy); margin-top: 6px;">
                    Rancang Bangun Arsitektur MVC Terstandarisasi, Database Relasional 8 Tabel, & Otomasi Dual-Tier Notifikasi
                </p>
            </div>
            <img src="pln_logo.png" alt="PLN Logo" style="height: 85px; width: auto;" onerror="this.style.display='none'">
        </div>
        <hr style="border: none; border-top: 3px solid var(--pln-cyan); margin-bottom: 15px;">
        <div style="font-size: 13px; font-weight: 700; color: var(--pln-deep-teal); margin-bottom: 10px;">
            TIM PENGEMBANG REKAYASA SISTEM — DEPARTEMEN TEKNIK KOMPUTER FTEIC ITS
        </div>
        <div class="grid-3" style="flex: 1;">
            {team_cards}
        </div>
        """

    def _render_slide_2_html(self, data):
        items_left = "".join([f"<li>{item}</li>" for item in data["left_card"]["items"]])
        items_right = "".join([f"<li style='color: var(--status-expired); font-weight: 500;'>{item}</li>" for item in data["right_card"]["items"]])

        return f"""
        <div class="grid-2">
            <div class="card">
                <div class="card-title">📌 {data['left_card']['title']}</div>
                <ul class="styled-list">
                    {items_left}
                </ul>
            </div>
            <div class="card card-white">
                <div class="card-title" style="color: var(--status-expired);">⚠️ {data['right_card']['title']}</div>
                <ul class="styled-list">
                    {items_right}
                </ul>
            </div>
        </div>
        """

    def _render_slide_3_html(self, data):
        metrics_html = ""
        for m in data["metrics"]:
            metrics_html += f"""
            <div class="card" style="text-align: center; border-color: var(--pln-cyan); padding: 8px;">
                <div style="font-size: 22px; font-weight: 800; color: var(--pln-deep-teal);">{m['val']}</div>
                <div style="font-size: 11px; font-weight: 700; color: var(--pln-navy);">{m['lbl']}</div>
                <div style="font-size: 9.5px; color: var(--text-muted);">{m['sub']}</div>
            </div>
            """

        table_rows_html = ""
        for dim, before, after in data["table_rows"]:
            table_rows_html += f"""
            <tr>
                <td style="font-weight: 700; color: var(--pln-deep-teal);">{dim}</td>
                <td style="color: var(--status-expired);">{before}</td>
                <td style="color: var(--status-aktif); font-weight: 600;">{after}</td>
            </tr>
            """

        return f"""
        <div class="grid-4" style="height: auto; margin-bottom: 12px;">
            {metrics_html}
        </div>
        <div style="flex: 1; overflow-y: auto; border: 1px solid var(--border-color); border-radius: 6px;">
            <table class="comparison-table">
                <thead>
                    <tr>
                        <th style="width: 20%;">Dimensi Arsitektur</th>
                        <th style="width: 38%;">Prototipe Awal (Sains Data UNESA)</th>
                        <th style="width: 42%;">Sistem Baru Terstandarisasi (Tim ITS)</th>
                    </tr>
                </thead>
                <tbody>
                    {table_rows_html}
                </tbody>
            </table>
        </div>
        """

    def _render_slide_diagram_html(self, data):
        bullets = ""
        for title, desc in data["bullet_points"]:
            bullets += f"""
            <li style="margin-bottom: 10px;">
                <strong style="color: var(--pln-navy);">{title}:</strong>
                <span style="display: block; color: var(--text-dark); margin-top: 2px;">{desc}</span>
            </li>
            """

        rel_img_path = data["diagram_path"].replace(WORKSPACE_DIR, "").replace("\\", "/").lstrip("/")

        return f"""
        <div class="diagram-layout">
            <div class="card" style="overflow-y: auto;">
                <div class="card-title">🔍 Poin Kunci Rekayasa & Kontrak Sistem</div>
                <ul class="styled-list">
                    {bullets}
                </ul>
            </div>
            <div class="diagram-container">
                <div class="diagram-title-bar">{data['diagram_title']}</div>
                <img src="{rel_img_path}" alt="{data['diagram_title']}" class="diagram-img">
            </div>
        </div>
        """

    def _render_slide_5_html(self, data):
        layers_html = ""
        for idx, l in enumerate(data["layers"]):
            col_bar = "var(--pln-deep-teal)" if idx == 0 else ("var(--pln-cyan)" if idx == 1 else "var(--pln-navy)")
            layers_html += f"""
            <div class="card" style="border-top: 4px solid {col_bar};">
                <div class="card-title">{l['name']}</div>
                <div style="font-size: 11px; font-weight: 700; color: var(--pln-deep-teal);">PIC: {l['author']}</div>
                <div style="font-size: 10.5px; font-weight: 600; color: var(--pln-navy); margin-bottom: 8px;">Stack: {l['tech']}</div>
                <div style="font-size: 11px; color: var(--text-dark); line-height: 1.4; margin-bottom: 10px;">{l['desc']}</div>
                <div style="font-size: 10.5px; font-style: italic; color: var(--text-muted); margin-top: auto;">Prinsip: {l['rule']}</div>
            </div>
            """

        return f"""
        <div class="grid-3" style="height: 65%;">
            {layers_html}
        </div>
        <div class="card card-white" style="margin-top: 15px; border-color: var(--pln-cyan); height: 30%;">
            <div class="card-title">🛡️ {data['loop_back_box']['title']}</div>
            <p style="font-size: 11.5px; color: var(--text-dark); line-height: 1.4;">
                {data['loop_back_box']['desc']}
            </p>
        </div>
        """

    def _render_slide_8_html(self, data):
        cols_html = ""
        for idx, col in enumerate(data["comparison"]):
            badge_col = "var(--status-aktif)" if idx == 0 else "var(--pln-deep-teal)"
            items = "".join([f"<li>{item}</li>" for item in col["items"]])
            cols_html += f"""
            <div class="card" style="border-top: 4px solid {badge_col};">
                <div class="card-title">{col['title']}</div>
                <span class="category-badge" style="background: {badge_col}; margin-bottom: 10px;">{col['badge']}</span>
                <ul class="styled-list">
                    {items}
                </ul>
            </div>
            """

        status_html = ""
        for st in data["status_indicators"]:
            col = "var(--status-aktif)" if st["status"] == "AKTIF" else ("var(--status-warning)" if st["status"] == "WARNING" else "var(--status-expired)")
            status_html += f"""
            <div style="display: flex; align-items: center; gap: 8px; margin-bottom: 6px;">
                <span style="background: {col}; color: #FFFFFF; font-size: 10px; font-weight: 700; padding: 2px 8px; border-radius: 4px; min-width: 60px; text-align: center;">{st['status']}</span>
                <span style="font-size: 11px; color: var(--text-dark);"><strong>{st['cond']}:</strong> {st['desc']}</span>
            </div>
            """

        return f"""
        <div class="grid-2" style="height: 60%;">
            {cols_html}
        </div>
        <div class="grid-2" style="height: 35%; margin-top: 15px;">
            <div class="card card-white">
                <div class="card-title">⚙️ {data['calc_box']['title']}</div>
                <div style="font-size: 12px; font-weight: 700; color: var(--pln-navy); margin-bottom: 6px;">
                    {data['calc_box']['formula']}
                </div>
                <p style="font-size: 11px; color: var(--text-dark); line-height: 1.4;">
                    {data['calc_box']['note']}
                </p>
            </div>
            <div class="card card-white">
                <div class="card-title">🚦 Ambang Batas 3 Warna Korporat PLN</div>
                {status_html}
            </div>
        </div>
        """

    def _render_slide_10_html(self, data):
        cards_html = ""
        for idx, card in enumerate(data["cards"]):
            col_bar = "var(--pln-deep-teal)" if idx == 0 else ("var(--pln-cyan)" if idx == 1 else "var(--pln-navy)")
            items = "".join([f"<li>{item}</li>" for item in card["items"]])
            cards_html += f"""
            <div class="card" style="border-top: 4px solid {col_bar};">
                <span class="category-badge" style="background: {col_bar}; margin-bottom: 8px;">{card['badge']}</span>
                <div class="card-title">{card['title']}</div>
                <ul class="styled-list">
                    {items}
                </ul>
            </div>
            """

        return f"""
        <div class="grid-3">
            {cards_html}
        </div>
        """

    def _render_slide_12_html(self, data):
        cards_html = ""
        for idx, card in enumerate(data["ux_cards"]):
            col_strip = "var(--pln-deep-teal)" if idx == 0 else ("var(--pln-cyan)" if idx == 1 else ("var(--status-aktif)" if idx == 2 else "var(--pln-navy)"))
            cards_html += f"""
            <div class="card card-white" style="border-left: 5px solid {col_strip};">
                <div class="card-title">Pilar {idx+1}: {card['title']}</div>
                <p style="font-size: 11.5px; color: var(--text-dark); line-height: 1.45;">
                    {card['desc']}
                </p>
            </div>
            """

        return f"""
        <div class="grid-2" style="grid-template-rows: 1fr 1fr; gap: 15px;">
            {cards_html}
        </div>
        """

    def _render_slide_14_html(self, data):
        eng_html = ""
        for idx, eng in enumerate(data["engineers"]):
            col_bar = "var(--pln-deep-teal)" if idx == 0 else ("var(--pln-cyan)" if idx == 1 else "var(--pln-navy)")
            deliv = "".join([f"<li>{item}</li>" for item in eng["deliverables"]])
            eng_html += f"""
            <div class="card" style="border-top: 4px solid {col_bar};">
                <div class="card-title">{eng['name']}</div>
                <div style="font-size: 11px; font-weight: 700; color: var(--pln-navy);">{eng['role']}</div>
                <div style="font-size: 10px; color: var(--pln-deep-teal); font-weight: 600; margin-bottom: 6px;">{eng['branch']} • {eng['loc']}</div>
                <div style="font-size: 10.5px; font-weight: 700; color: var(--pln-deep-teal); margin-bottom: 4px;">Modul yang Dibangun:</div>
                <ul class="styled-list" style="font-size: 10.5px;">
                    {deliv}
                </ul>
            </div>
            """

        return f"""
        <div class="grid-3" style="height: 65%;">
            {eng_html}
        </div>
        <div class="card card-white" style="margin-top: 15px; border-color: var(--pln-cyan); height: 30%;">
            <div class="card-title">🚀 {data['workflow_box']['title']}</div>
            <p style="font-size: 11.5px; color: var(--text-dark); line-height: 1.4;">
                {data['workflow_box']['desc']}
            </p>
        </div>
        """

    def _render_slide_15_html(self, data):
        qa_html = ""
        for qa in data["qa_sprints"]:
            qa_html += f"""
            <div class="card" style="border-top: 4px solid var(--status-aktif);">
                <div style="font-size: 14px; font-weight: 800; color: var(--status-aktif); margin-bottom: 4px;">{qa['pass_rate']}</div>
                <div class="card-title" style="font-size: 12.5px;">{qa['day']}</div>
                <div style="font-size: 11px; color: var(--text-dark); line-height: 1.35;">{qa['tests']}</div>
            </div>
            """

        matrix_rows = ""
        for role, desc in data["matrix_roles"]:
            matrix_rows += f"""
            <div style="display: flex; align-items: center; gap: 10px; margin-bottom: 6px;">
                <span style="background: var(--pln-deep-teal); color: #FFFFFF; font-size: 11px; font-weight: 700; padding: 3px 10px; border-radius: 4px; min-width: 90px; text-align: center;">{role}</span>
                <span style="font-size: 11.5px; color: var(--text-dark);">{desc}</span>
            </div>
            """

        return f"""
        <div class="grid-4" style="height: 48%;">
            {qa_html}
        </div>
        <div class="card card-white" style="margin-top: 15px; height: 48%;">
            <div class="card-title">📋 {data['matrix_title']}</div>
            {matrix_rows}
        </div>
        """

    def _render_slide_16_html(self, data):
        pillars_html = ""
        for idx, p in enumerate(data["pillars"]):
            col_bar = "var(--pln-deep-teal)" if idx % 2 == 0 else "var(--pln-cyan)"
            pillars_html += f"""
            <div class="card" style="border-top: 4px solid {col_bar};">
                <span class="category-badge" style="background: {col_bar}; margin-bottom: 8px;">PILAR {p['num']}</span>
                <div class="card-title">{p['title']}</div>
                <p style="font-size: 11px; color: var(--text-dark); line-height: 1.4;">{p['desc']}</p>
            </div>
            """

        return f"""
        <div class="grid-4" style="height: 60%;">
            {pillars_html}
        </div>
        <div class="card card-white" style="margin-top: 15px; border-color: var(--status-aktif); height: 35%;">
            <div class="card-title" style="color: var(--status-aktif);">🏆 {data['closing_box']['title']}</div>
            <p style="font-size: 13.5px; font-weight: 600; color: var(--pln-deep-teal); line-height: 1.45; margin-top: 6px;">
                {data['closing_box']['text']}
            </p>
        </div>
        """


# ==============================================================================
# ENTRYPOINT UTAMA (ORCHESTRATOR)
# ==============================================================================
def main():
    print("=" * 75)
    print("MEMULAI PEMBUATAN 3 FORMAT EXECUTIVE SLIDE DECK (16 SLIDE 16:9 LIGHT MODE)")
    print("PT PLN NUSANTARA POWER SERVICES — DIVISI TRAINING & DEVELOPMENT CENTER")
    print("=" * 75)

    pptx_out = os.path.join(WORKSPACE_DIR, "Presentasi_Final_Evaluasi_TDC_PLN_NPS.pptx")
    pptx_copy = os.path.join(WORKSPACE_DIR, "Presentasi_Rancang_Bangun_PLN_NPS.pptx")

    pdf_out = os.path.join(WORKSPACE_DIR, "Presentasi_Final_Evaluasi_TDC_PLN_NPS.pdf")
    pdf_copy = os.path.join(WORKSPACE_DIR, "Presentasi_Rancang_Bangun_PLN_NPS.pdf")

    html_out = os.path.join(WORKSPACE_DIR, "Presentasi_Final_Slide_Deck_Interaktif.html")

    # 1. Generate PPTX
    print("\n[1/3] Merender PPTX 16:9 Widescreen...")
    pptx_gen = PPTXDeckGenerator()
    pptx_gen.generate(pptx_out)
    shutil.copyfile(pptx_out, pptx_copy)
    print(f"      -> Salinan diperbarui: {pptx_copy}")

    # 2. Generate PDF
    print("\n[2/3] Merender PDF High-Resolution 1920x1080 (PyMuPDF + Pillow)...")
    pdf_gen = PDFDeckGenerator()
    pdf_gen.generate(pdf_out)
    shutil.copyfile(pdf_out, pdf_copy)
    print(f"      -> Salinan diperbarui: {pdf_copy}")

    # 3. Generate HTML
    print("\n[3/3] Merender HTML5/CSS3 Interaktif Standalone...")
    html_gen = HTMLDeckGenerator()
    html_gen.generate(html_out)

    print("\n" + "=" * 75)
    print("SEMUA DELIVERABLE EKSEKUTIF BERHASIL DIBUAT SECARA SEMPURNA:")
    print(f"1. PPTX: {pptx_out} ({os.path.getsize(pptx_out):,} bytes)")
    print(f"2. PDF : {pdf_out} ({os.path.getsize(pdf_out):,} bytes)")
    print(f"3. HTML: {html_out} ({os.path.getsize(html_out):,} bytes)")
    print(f"4. PPTX Copy: {pptx_copy}")
    print(f"5. PDF Copy : {pdf_copy}")
    print("=" * 75)

if __name__ == "__main__":
    main()
