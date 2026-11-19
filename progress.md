# Project Progress & Continuity Log

- **Project:** PT PLN Nusantara Power Services (Divisi TDC) - Monitoring Sertifikasi & Pelatihan (`Program_1`)
- **Last Updated:** 2026-11-14 16:29:15
- **Current Status:** COMPLETED
- **Current Objective:** Penggantian seluruh emoji menjadi ikon SVG `currentColor` yang bersih serta optimalisasi tampilan *Dark Mode* pada modul Generate Sertifikat, Template Desain, Layout Adjuster, Data Sertifikat Eksternal, Pelatihan, dan API Key Gemini AI.

## 1. Completed Work & Changes Made
- [x] **12. Unified Certificate Generator (Eksternal + Internal `Pelatihan` Pegawai)**:
  - Menambahkan kolom & field ekstensi pada `models/pelatihan.py` (`qr_token`, `nomor_sertifikat`, `kota_terbit`, `predikat`, `nama_penandatangan`, `jabatan_penandatangan`, `unit_penandatangan`, `id_template`, `is_revoked`) + migrasi idempoten di `config/database.py` (`_ensure_extended_certificate_columns`).
  - Menambahkan endpoint & service internal pelatihan: `create_internal_pelatihan_with_certificate`, `bulk_create_internal_pelatihan_certificates`, `generate_certificate_for_pelatihan` (`POST /api/sertifikat-eksternal/generate-pelatihan`, `/bulk-generate-pelatihan`, `POST /api/pelatihan/{id}/generate-certificate`, `POST /api/pelatihan/{id}/revoke-certificate`).
  - Memperbarui UI `views/index.html`, `public/js/core/data.js`, `public/js/features/pelatihan.js`, dan `public/js/features/sertifikat_eksternal.js` untuk mendukung pemilihan kategori **Eksternal vs Pelatihan Internal Pegawai** (single & bulk CSV/Excel), autocomplete pegawai PLN NPS (`NID`/`Nama`), serta aksi 1-klik Generate & Buka QR langsung dari tabel **Data Pelatihan**.
- [x] **13. QR Code Verification Fix, URL Produksi, & Revokasi (Soft-Revoke)**:
  - Memperbaiki `get_verification_url()` agar memprioritaskan `APP_BASE_URL` publik (`https://pln-nps-monitoring-tdc.vercel.app`) dibanding `localhost` dan menjalankan backfill ke database Neon aktif (`BACKFILL_UPDATED: 2`, termasuk `ID 1 Ahmad Dafa Salam` & `ID 2`).
  - Memperluas portal verifikasi terpadu `/verify/cert/{token}` (`main.py`, `controllers/sertifikat_eksternal_controller.py`, `views/verify_certificate.html`, `services/sertifikat_eksternal_service.py`) untuk mengenali sertifikat `SertifikatEksternal` maupun `Pelatihan`, menyamarkan NID (`_mask_nid`), memberi watermark pada pratinjau PNG publik, memblokir unduhan PDF (`HTTP 410`) saat berstatus dicabut, serta tombol **Sync QR** & **Cabut / Pulihkan** (`revoke` / `restore`).
- [x] **14. Security Hardening, Dependencies & Vercel Parity**:
  - Mengaktifkan Jinja2 `autoescape=True` + header `Content-Security-Policy` & `Cache-Control: no-cache, no-store, must-revalidate` pada portal `/verify/cert/{token}*`, serta menghapus inline `onclick="copyText(...)"` di `views/verify_certificate.html`.
  - Membatasi RBAC daftar/detail/ekspor/unduh/pratinjau sertifikat eksternal ke `require_manajemen_access`, mewajibkan autentikasi pada `/template-desain*/preview-image`, memperbarui UI galeri/pratinjau/zoom template agar memakai `api.blob(...)` Object URL, dan menambahkan rate-limiting publik pada endpoint `/verify/*`.
  - Melengkapi `requirements.txt` (`jinja2>=3.1.4`, `qrcode>=8.0`, `pillow>=10.0.0`) dan memperbaiki `vercel.json` (`views/**` menggantikan `templates/**`).
- [x] **15. Google Gemini Latest Flash-Lite & Network Resilience**:
  - Menyimpan API Key Google secara aman pada `.env` (gitignored, diverifikasi bersih dari tracking Git) sebagai server fallback di samping penyimpanan lokal browser pengguna.
  - Mengarahkan seluruh panggilan AI (`analyze_layout_with_gemini_ai`, `test_gemini_api_key`) ke alias `gemini-flash-lite-latest` (resolves ke `gemini-3.5-flash-lite`) via header `x-goog-api-key`, `thinkingConfig: {"thinkingLevel": "minimal"}`, cache SHA-256 per template/sampel, transport IPv4 (`httpx.HTTPTransport(local_address="0.0.0.0")`), perbaikan upload `FormData` dengan `api.upload` pada `/auto-layout`, dan tombol **Test API Key**.
  - Menambahkan resolver IPv4 `hostaddr` pada `config/database.py` (di luar Vercel) untuk mencegah timeout koneksi IPv6 ke Neon PostgreSQL di lingkungan Linux/WSL lokal.
- [x] **16. Verifikasi Pengujian Menyeluruh & Audit UI Cleanliness (Zero-Emoji SVG + Dark Mode):**
  - **Ikon SVG Bersih (`public/js/ui/icons.js`, `views/index.html`, `public/js/features/sertifikat_eksternal.js`, `public/js/features/pelatihan.js`):** Menambahkan ikon SVG inline berbasis `currentColor` (`star`, `sparkles`, `cpu`, `bolt`, `key`, `lock`, `eye`, `eyeOff`, `sliders`, `qr`, `award`, `image`, `save`, `info`, `alertTriangle`, serta helper `svgIcon(name, size)`) dan mengganti seluruh emoji (`🔄`, `🤖`, `🌐`, `🏢`, `👁️`, `⚡`, `🔒`, `🔑`, `✍️`, `🎨`, `💾`, `🎓`, `🎉`, `📥`, `🔍`, `♻️`, `🚫`, `📄`, `🖼️`, `★`, `✨`, `⚙️`, `💡`, `⏳`, `⚠️`, `✓`, `✅`, `❌`) dengan ikon SVG konsisten atau label teks bersih di `<option>`/dialog. Hasil audit regex emoji pada 5 berkas UI terkait (`views/index.html`, `views/verify_certificate.html`, `public/js/features/sertifikat_eksternal.js`, `public/js/features/pelatihan.js`, `public/js/ui/icons.js`) = `0`.
  - **Optimalisasi Dark Mode (`public/css/app.css`, `views/index.html`, `public/js/features/sertifikat_eksternal.js`):** Menambahkan styling bertoken tema (`--bg-card`, `--bg-subtle`, `--input-bg`, `--input-border`, `--input-text`, `--border-color`, `--badge-*-*`, `color-scheme: dark`) untuk seluruh `input`/`select`/`textarea` di `#view-generateSertifikat` & `.cert-edit-form`, dropzone `#tplDropZone` & `#tplSampleDropZone` (`.tpl-dropzone`), pratinjau template (`.tpl-preview-frame`, `.tpl-preview-zoom`), kartu meta & galeri template (`.tpl-meta-card`, `.tpl-gallery-card`), modal **Layout Adjuster** (`.adj-section-card`, `.adj-input`, `.adj-modal-head/foot`, `.cert-callout-accent`), dan panel **API Key AI** (`.gemini-status-box`, `.cert-callout-info`, `.tpl-pill-*`).
  - **Verifikasi Pasca-Edit Final:**
    - `node --check` pada `icons.js`, `sertifikat_eksternal.js`, `pelatihan.js`: OK.
    - `node --test tests/frontend/*.test.mjs`: `11/11` PASS (`fail 0`).
    - `.venv/bin/python run_all_tests.py`: 100% PASS di seluruh 14 modul suite (termasuk `21/21` di `tests/test_sertifikat_eksternal.py`, `6/6` `TestFase2Frontend`, `8/8` `TestFase4PlnDisc2`, `3/3` `TestFase5OtomasiMagang`).
    - Live Uvicorn `http://127.0.0.1:8600` (`task-632`): `GET /`, `/public/css/app.css`, `/public/js/ui/icons.js`, `/public/js/features/sertifikat_eksternal.js`, dan `/public/js/features/pelatihan.js` semuanya HTTP `200`, `emoji_hits=0`, dan aturan `[data-theme="dark"]` terkonfirmasi aktif.

## 2. System State & Invariants
- **Git Branch & Base:** `main` berbasis `02bd1e6` + perbaikan lokal terverifikasi; `.env` terkonfirmasi terabaikan `.gitignore`.
- **Active Localhost Port:** `8600` (MASP AGY 7 — Uvicorn daemon aktif di `http://0.0.0.0:8600`).
- **Database Mode:** `CLOUD_POSTGRESQL` (Neon PostgreSQL via IPv4 `hostaddr` fast-connect, `schema_version: 0003_fase4` + kolom ekstensi sertifikat/revokasi).
- **Verified Live Endpoints (`127.0.0.1:8600`):**
  - `GET /verify/cert/thGyf66k5c-_PujC4Xj2og5qT9bRb8Ql` -> HTTP `200`, HTML valid (`Ahmad Dafa Salam`), header CSP & `no-store`.
  - `GET /verify/cert/thGyf66k5c-_PujC4Xj2og5qT9bRb8Ql/preview.png` -> HTTP `200` PNG valid.
  - `GET /verify/cert/thGyf66k5c-_PujC4Xj2og5qT9bRb8Ql/download` -> HTTP `200` PDF (`199.84 KB <= 250 KB`) dengan link QR menuju `https://pln-nps-monitoring-tdc.vercel.app/verify/cert/thGyf66k5c-_PujC4Xj2og5qT9bRb8Ql`.
  - `GET /api/sertifikat-eksternal/template-desain/preview-image` (anonim) -> HTTP `401`.
  - `test_gemini_api_key()` via `.env` -> `ok: True`, `model: gemini-flash-lite-latest`, `model_version: gemini-3.5-flash-lite`, `total_tokens: 8`.

## 3. Issues Encountered & Root Causes (If Any)
- **Problem:** Koneksi PostgreSQL Neon dari lingkungan Linux/WSL lokal sempat tertahan pada resolusi IPv6 DNS (`TimeoutError` saat TCP SYN ke alamat IPv6 AWS ap-southeast-1).
- **Root Cause:** Jaringan host gagal merutekan paket IPv6 ke Neon & Gemini API sebelum fallback IPv4.
- **Attempted Fixes:** Menambahkan `hostaddr` IPv4 otomatis di `config/database.py` (ketika bukan di Vercel) dan `httpx.HTTPTransport(local_address="0.0.0.0")` fallback di `services/sertifikat_eksternal_service.py`; koneksi turun dari timeout >60 detik menjadi ~1.4 detik (Neon) dan <1 detik (Gemini API).

## 4. Next Actionable Steps (Resume Point for Next Model/Agent)
- **Verify / Next Step:** Lakukan review visual mode terang/gelap di `http://localhost:8600`, lalu jalankan `git commit` & `git push` agar perubahan kode & template produksi sinkron dengan URL verifikasi Vercel (`https://pln-nps-monitoring-tdc.vercel.app`).
- **Resume Command:** `.venv/bin/python run_all_tests.py && node --test tests/frontend/*.test.mjs`
