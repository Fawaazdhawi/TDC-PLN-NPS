# Project Progress & Continuity Log

- **Project:** PT PLN Nusantara Power Services (Divisi TDC) - Monitoring Sertifikasi & Pelatihan (`Program_1`)
- **Last Updated:** 2026-11-11 09:02:00
- **Current Status:** COMPLETED
- **Current Objective:** Verifikasi push terbaru Fawwaz (fitur Sertifikat Pelatihan Eksternal), integrasi master test runner, perbaikan kompatibilitas CI PostgreSQL 16, merge ke `main`, dan deploy produksi Vercel.

## 1. Completed Work & Changes Made
- [x] **8. Verifikasi Fitur Sertifikat Pelatihan Eksternal (Fawwaz - Commit `55a6d50`)**:
  - Telah memeriksa dan memvalidasi seluruh berkas yang dipush oleh Muhammad Fawwaz Dhawi (`dev-fawwaz`):
    - `controllers/sertifikat_eksternal_controller.py`: Router FastAPI untuk penerbitan sertifikat satuan/massal peserta eksternal (non-NID), unduh & preview PDF, parse CSV, dan export Excel.
    - `services/sertifikat_eksternal_service.py`: Engine penomoran otomatis (`.../TDC/PLN-NPS/...`), integrasi PyMuPDF, template dasar sertifikat `public/img/certificate_template_base.jpg`, regenerasi PDF saat koreksi data/nama atasan penandatangan.
    - `models/sertifikat_eksternal.py`: Tabel `sertifikat_eksternal` dengan relasi dokumen dan metadata lengkap.
    - `public/js/features/sertifikat_eksternal.js` & `views/index.html`: Antarmuka menu penerbitan sertifikat eksternal (Admin, Staff, Manajemen).
    - `tests/test_sertifikat_eksternal.py`: 7 test suite menyeluruh (CSV template, single generate, preview sample, bulk generate, filter list, export Excel, edit & auto-regenerate PDF).
- [x] **9. Hardening Test Harness & Master Test Suite Integration**:
  - `tests/test_sertifikat_eksternal.py`: Menambahkan `sys.path` resolver dan isolasi database (`tests._isolated_env`) agar aman dijalankan secara independen tanpa menyentuh database produksi.
  - `run_all_tests.py`: Mendaftarkan `tests/test_sertifikat_eksternal.py` sebagai test suite ke-14 pada Master Test Runner.
  - `tests/test_fase5_otomasi_magang.py`: Menambahkan auto-provisioning sertifikat kedaluwarsa pada `setUpClass` agar test tetap idempoten dan lulus 100% saat dieksekusi di database bersama (PostgreSQL 16 pada GitHub Actions CI).
  - Seluruh 14/14 test suite lulus 100% (`.venv/bin/python run_all_tests.py`).
  - Unit test frontend 11/11 lulus (`node --test tests/frontend/*.test.mjs`).

- [x] **7. Eliminasi Notifikasi Email H-7, H-4, H-3, H-2, H-1 & Pengetatan Batas Jendela TDC_2X (`H-60` & `H-30`)**:
  - `services/email_service.py`: `classify_reminder_tier_tdc2x(sisa_hari)` strictly hanya H-60 (31-60 hari) dan H-30 (20-30 hari). Sisa < 20 hari selalu `None`.

- [x] **6. Perbaikan Root Cause `Kode sertifikasi 'SKK-TETAP-00'` & Ketahanan Import Produksi**:
  - Idempoten auto-provisioning master sertifikasi pada startup Vercel dan fleksibilitas import service.

- [x] **1. Pemisahan Modal Detail Pegawai Berdasarkan Konteks (`Data Sertifikasi` vs `Data Pelatihan`)**:
  - Pemisahan tampilan portofolio pegawai pada modal detail sesuai tombol asal.

## 2. System State & Invariants
- **Active Port:** `8000-8099` (MASP AGY 1 port allocation).
- **Database:** Neon Cloud PostgreSQL / SQLite test harness (`0003_fase4`).
- **Production URL:** `https://pln-nps-monitoring-tdc.vercel.app`.

## 3. Issues Encountered & Root Causes (If Any)
- **Problem:** GitHub Actions CI gagal pada langkah `Test suite di PostgreSQL 16` (`test_01_wave1_bulk_audit_check_wa_text_dan_excel`: `body["summary"]["EXPIRED"] == 0`), sehingga Vercel memblokir deployment otomatis commit `55a6d50` ("Deployment was blocked").
- **Root Cause:** Pada CI GitHub Actions, PostgreSQL 16 digunakan bersama secara berurutan. Test sebelumnya (`test_reset_data.py`) mereset dan merestore snapshot baseline di mana NID Sekar Ayu (`9210002B`) belum memiliki sertifikat, sehingga saat `test_fase5_otomasi_magang.py` berjalan, tidak ada sertifikat kedaluwarsa yang terdeteksi.
- **Fix:** Menambahkan guard auto-provisioning sertifikat expired di `setUpClass` pada `tests/test_fase5_otomasi_magang.py`, serta memperbaiki isolasi env di `tests/test_sertifikat_eksternal.py`.

## 4. Next Actionable Steps (Resume Point for Next Model/Agent)
- [x] Push commit perbaikan CI dan update test runner ke GitHub branch `main`.
- [x] Pantau GitHub Actions CI dan verifikasi deployment Vercel berjalan sukses ke produksi.
- **Resume Command:** `.venv/bin/python run_all_tests.py`
