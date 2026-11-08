# Project Progress & Continuity Log

- **Project:** PT PLN Nusantara Power Services (Divisi TDC) - Monitoring Sertifikasi & Pelatihan (`Program_1`)
- **Last Updated:** 2026-11-08 10:32:00
- **Current Status:** COMPLETED
- **Current Objective:** Investigasi & perbaikan tuntas email pengingat kedaluwarsa ("berakhir dalam 4 hari, 3 hari, 7 hari") agar strictly hanya terkirim 2x pada H-60 (sisa 31-60 hari) & H-30 (sisa 20-30 hari) tanpa spam sisa < 20 hari.

## 1. Completed Work & Changes Made
- [x] **7. Eliminasi Notifikasi Email H-7, H-4, H-3, H-2, H-1 & Pengetatan Batas Jendela TDC_2X (`H-60` & `H-30`)**:
  - **Akar Masalah (Root Cause)**:
    - Pada log database Neon (`log_notifikasi_email`), Vercel Cron harian mengeksekusi `/api/notifications/email/cron-daily` pukul 02:52 UTC (09:52 WIB).
    - Definisi fungsi `classify_reminder_tier_tdc2x(sisa_hari)` sebelumnya menyertakan rentang `1 <= sisa_hari <= 30` sebagai `H-30`.
    - Akibatnya, sertifikat uji coba di database yang memiliki sisa masa berlaku 4 hari, 3 hari, 2 hari, dan 1 hari (seperti ID 2304 `Uji Batas Sisa 8 Hari` [sisa 4 hari], ID 2305 `Uji Batas Sisa 7 Hari` [sisa 3 hari], ID 2283 `Maya Nugroho` [sisa 3 hari], ID 2149 `Gilang Ramadhan` [sisa 2 hari]) yang belum memiliki kunci `{exp}|H30|ONCE` dikirimkan email pengingat bertipe `H-30`.
    - Template email pada `_headline()` menghasilkan teks: `"Sertifikat berakhir dalam {sisa} hari — pengingat 1 bulan sebelum expired (H-30)"`, sehingga email masuk ke inbox Dafa dengan subjek/judul "berakhir dalam 4 hari", "berakhir dalam 3 hari", dan "berakhir dalam 7 hari".
  - **Solusi & Implementasi**:
    - `services/email_service.py`: Mengubah `classify_reminder_tier_tdc2x(sisa_hari)` sehingga:
      - `H-60`: `31 <= sisa_hari <= 60` (1x kirim).
      - `H-30`: `20 <= sisa_hari <= 30` (1x kirim).
      - Untuk `sisa_hari < 20` (termasuk sisa 7, 4, 3, 2, 1, 0 hari, maupun yang telah kedaluwarsa) **selalu mengembalikan `None`**.
    - `controllers/email_controller.py`, `public/js/features/email.js`, `views/index.html`: Memperbarui seluruh dokumentasi dan teks UI bahwa jendela H-30 adalah sisa 20–30 hari.
    - `tests/test_fase4_pln_disc2.py`: Menambahkan 14 baris penegakan unit test untuk memverifikasi nilai kembalian `classify_reminder_tier_tdc2x` pada sisa 60, 45, 31, 30, 25, 20 (mengembalikan H-60/H-30) dan sisa 19, 15, 7, 4, 3, 1, 0, -5 (wajib `None`).
    - Verifikasi database riil Neon: `scan_reminder_candidates(schedule_mode="TDC_2X")` kini mengembalikan 0 kandidat `AKAN_DIKIRIM` dan sertifikat sisa 4, 3, 2, 1 hari sepenuhnya tereliminasi dari antrean.
    - Semua test suite (`run_all_tests.py`) lulus 100%.
- [x] **5. Penguncian Jadwal Pengingat Email Menjadi 2x (`H-60` dan `H-30` Saja — `TDC_2X`)**:
  - `controllers/email_controller.py`, `services/email_service.py`, `public/js/features/email.js`: Mengubah default `schedule_mode` pada seluruh endpoint operasional (`/api/notifications/email/cron-daily`, `/trigger-scan`, `/send-reminders`, `/scan-candidates`, `/rencana`) dari `DEFAULT` menjadi `TDC_2X`.
  - Menambahkan `_is_key_claimed()` lintas format `periode_key` sehingga sertifikat yang sudah pernah menerima email `H-60` atau `H-30` pada masa berlaku yang sama (baik dari mode `DEFAULT` lama maupun `TDC_2X`) langsung dikenali sebagai `SUDAH_TERKIRIM` dan tidak akan dikirimi email berulang (`H-7` harian & `EXPIRED` dihentikan).
- [x] **6. Perbaikan Root Cause `Kode sertifikasi 'SKK-TETAP-00' belum terdaftar di Master Sertifikasi` & Ketahanan Import Produksi**:
  - **Root Cause 1 (`config/database.py`)**: Di Vercel produksi (`_is_production_env() == True`), `seed_demo_data()` tidak dipanggil dan database Neon sudah berada di revisi `0003_fase4`, sehingga kode baru `SKK-TETAP-00` belum masuk ke tabel `master_jenis_sertifikasi`. Diperbaiki dengan memastikan `_ensure_permanent_cert_constraint()` selalu menyisipkan master sertifikasi standar (`SKT-KIT-01`, `SKT-KIT-02`, `AK3-UMUM-05`, `SKK-KON-05`, `SKK-TETAP-00`) dan master kode jabatan standar secara idempoten di setiap startup produksi.
  - **Root Cause 2 (`services/import_service.py`)**: Sebelumnya, jika kolom `Kode_Sertifikasi` diisi (`SKK-TETAP-00` atau kode kustom lain) namun belum ada di tabel `master_jenis_sertifikasi`, `_validate()` langsung menolak baris dengan error `belum terdaftar di Master Sertifikasi`. Diperbaiki sehingga setiap kode sertifikasi valid (termasuk sertifikat permanen `SKK-TETAP-00`, sheet Certificate Manager 17/19 kolom, atau kode baru dari user) otomatis dibuatkan entri `MasterJenisSertifikasi` melalui `_ensure_dynamic_master(..., explicit_kode=kode_sert)` tanpa error.
  - **Root Cause 3 (`services/sertifikasi_service.py` & `public/js/features/sertifikasi.js`)**: `match_pdf_filename()` kini mencocokkan nama berkas PDF baik dengan maupun tanpa akhiran `(Level X)` yang ditambahkan otomatis saat import, sehingga 5 berkas PDF di `data_uji/05_pdf_always_active_selamanya/` 100% cocok saat diunggah di Tahap 2.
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
