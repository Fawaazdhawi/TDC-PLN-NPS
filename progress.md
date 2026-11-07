# Project Progress & Continuity Log

- **Project:** PT PLN Nusantara Power Services (Divisi TDC) - Monitoring Sertifikasi & Pelatihan (`Program_1`)
- **Last Updated:** 2026-11-07 17:28:00
- **Current Status:** COMPLETED
- **Current Objective:** Final correction pra-presentasi atasan: (1) Pemisahan tampilan detail pegawai antara menu Data Sertifikasi vs Data Pelatihan, (2) Penyesuaian rentang tahun wajar berdasarkan katalog FTP (2008–2027) & dukungan tanggal terbit unreleased di tahun berjalan, (3) Penambahan jenis sertifikasi tanpa masa berlaku (Selamanya / Always Active) beserta dummy Excel & PDF, dan (4) Optimisasi penuh tampilan mobile/handphone.

## 1. Completed Work & Changes Made
- [x] **1. Pemisahan Modal Detail Pegawai ("More Detail Information") Berdasarkan Konteks (`Data Sertifikasi` vs `Data Pelatihan`)**:
  - `public/js/features/pegawai.js`: `personilHtml(p, { withActions, mode })` dan `openPersonil(el)` kini memisahkan tampilan berdasarkan `mode`:
    - `mode = 'sertifikasi'` (saat klik nama di `Data Sertifikasi`, `Riwayat & Arsip`, atau tabel sertifikasi Dashboard): menampilkan profil pegawai (`Unit Kerja`, `Jabatan & Kode`, `Email Korporat`, `Ringkasan Portofolio` khusus sertifikasi), tombol `+ Sertifikat`, `Sertifikasi Kompetensi Berjalan`, dan `Riwayat Sertifikasi (Periode Lama)` **tanpa** `Riwayat Pelatihan`.
    - `mode = 'pelatihan'` (saat klik nama di `Data Pelatihan` atau tabel Pelatihan Terbaru): menampilkan profil pegawai (`Unit Kerja`, `Jabatan & Kode`, `Email Korporat`, `Ringkasan Portofolio` khusus pelatihan), tombol `+ Pelatihan`, dan **hanya** `Riwayat Pelatihan` (**tanpa** bagian sertifikasi).
    - `mode = 'all'` (saat klik dari `Data Pegawai` atau `Data Pribadi Saya`): tetap menampilkan gabungan lengkap.
  - `public/js/features/sertifikasi.js`, `public/js/features/pelatihan.js`, `public/js/features/riwayat.js`, `public/js/features/dashboard.js`: menambahkan atribut `data-mode="sertifikasi"` / `data-mode="pelatihan"` pada tombol `openPersonil`.
- [x] **2. Rentang Tahun Normal Berdasarkan Katalog FTP (`2008–2027`) & Dukungan Tanggal Unreleased di Tahun Berjalan**:
  - Berdasarkan hasil audit `synology_ftp_catalog.json` (82.989 berkas), folder tahun paling lama di FTP adalah **2008** (`/FTP-TDC_WDC/sertifikat/Sertifikat-Pelatihan/OTHER/.../2008 []` & `ARCHIVE/1/SCAN/.../7 November 2008`).
  - `services/import_service.py` & `controllers/bulk_import_controller.py`: mengubah batas bawah rentang tahun normal dari `1980` menjadi **`2008`** (`MIN_FTP_CATALOG_YEAR = 2008`) dan batas atas tetap **`2027`**.
  - Mengizinkan input tanggal terbit *unreleased* selama masih di tahun berjalan (`tgl.year <= today_wib().year`, misal input `2026-12-30` saat hari ini `2026-11-07`) baik melalui Bulk Import Excel maupun form input manual (`#fTgl`, `#fRenTgl`, `#fLatMulai`, `#fLatSelesai`).
- [x] **3. Jenis Sertifikasi Tanpa Masa Akhir (`Selamanya` / `Always Active`) + Dummy Excel & Dummy PDF**:
  - `models/master_sertifikasi.py`, `models/sertifikasi.py`, `migrations/versions/0001_baseline.py`, `migrations/versions/0003_fase4_pln_disc2.py`, `config/database.py`: mendukung `masa_berlaku_tahun = 0` (Selamanya / Always Active) dan seed master default `SKK-TETAP-00` (`Sertifikasi Kompetensi Profesi Tetap (Tanpa Masa Akhir)`).
  - `services/sertifikasi_service.py`, `controllers/sertifikasi_controller.py`, `services/import_service.py`, `services/email_service.py`: sertifikat permanen mengembalikan `is_permanent: True`, `tgl_expired: None` (tampil `-`), `sisa_hari: None` (tampil `-`), dan `status_masa_berlaku: "ALWAYS_ACTIVE"` (tampil badge `Always Active`), serta otomatis dikecualikan dari pengingat email kedaluwarsa.
  - `public/js/core/data.js`, `public/js/ui/charts.js`, `public/js/features/sertifikasi.js`, `views/index.html`, `public/css/components.css`: menampilkan `Berlaku s/d = -`, `Sisa = -`, dan badge status `Always Active` (`.status.always-active`), menyediakan opsi `Selamanya — Tanpa Masa Akhir (Always Active)` pada form tambah sertifikat baru & filter status.
  - `scripts/generate_data_uji.py`: menghasilkan berkas dummy siap uji:
    - `/home/dapp/Projects/Program_1/Dummy_Sertifikasi_Always_Active_Selamanya_TDC.xlsx`
    - `/home/dapp/Projects/Program_1/data_uji/05_Sertifikasi_Always_Active_Selamanya_TDC.xlsx`
    - `/home/dapp/Projects/Program_1/data_uji/05_pdf_always_active_selamanya/*.pdf` (5 file PDF pasangan).
- [x] **4. Optimisasi Tampilan Mobile / Handphone (`public/css/responsive.css`)**:
  - Mengoptimalkan tata letak untuk layar smartphone (`<= 768px` dan `<= 420px`): topbar sticky bebas overflow, navigasi tab & tombol aksi responsif, grid KPI 2 kolom proporsional, form input & filter ramah sentuhan (`touch-action: manipulation`), tabel scroll horizontal halus (`-webkit-overflow-scrolling: touch`), serta modal bottom-sheet & kartu profil detail pegawai yang rapi di layar HP.

## 2. System State & Invariants
- **Active Port:** `8000-8099` (MASP AGY 1 port allocation).
- **Database:** Neon Cloud PostgreSQL / SQLite test harness (`0003_fase4`).

## 3. Issues Encountered & Root Causes (If Any)
- *None.*

## 4. Next Actionable Steps (Resume Point for Next Model/Agent)
- [x] Seluruh 4 poin koreksi final pra-presentasi telah selesai diimplementasikan dan terverifikasi.
- **Resume Command:** `.venv/bin/python run_all_tests.py`
