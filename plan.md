# Plan Implementasi — Wave 10: UX Overhaul, Mobile Polish, Signage TV, CMS Contact & Controlled Restore

- **Target Repository:** `/home/dapp/Projects/Program_1`
- **Status:** `READY_FOR_EXECUTION` *(disiapkan untuk dieksekusi bertahap di sesi/chat baru)*
- **Acuan Mutlak:** [`AGENTS.md`](./AGENTS.md) (Immutable Architecture, Security & Database Lock Waves 1–9), [`ENTERPRISE_SCALING_GUIDE.md`](./ENTERPRISE_SCALING_GUIDE.md) §7, dan [`.agents/rules/AGENTS.md`](./.agents/rules/AGENTS.md) (Impeccable UI/UX & Anti-Slop).

---

## 0. Guardrails & Invarian Mutlak (WAJIB DIPATUHI SAAT EKSEKUSI)

1. **ZERO Modifikasi pada Locked Core Files (tanpa ACC eksplisit Lead Architect):**
   `main.py`, `config/settings.py`, `config/database.py`, `config/observability.py`, `services/rbac_middleware.py`, `services/auth_service.py`, `services/crypto_service.py`, `services/audit_service.py`, `services/state_backend.py`, `services/storage_backend.py`, `services/task_queue_backend.py`, `services/reservasi/realtime.py`, `services/upload_security.py`, `services/export_security.py`, `migrations/env.py`, `migrations/versions/0001..0004*`, `.github/workflows/ci.yml`.
   - *Catatan khusus Fase 6 (Controlled Restore):* Jika feature flag `ALLOW_WEB_DB_RESTORE` ditambahkan sebagai properti typed di `config/settings.py`, minta ACC eksplisit di awal Fase 6 sebelum menyentuh `config/settings.py` (atau baca env terkontrol melalui helper berbatas di modul restore tanpa melemahkan `is_strict_env()` / `validate_startup_settings()`).
2. **ZERO Migrasi Skema Database Baru Dibutuhkan (Fase 1–6):**
   - Fase 1 & 2: Murni perbaikan aset/git tracking, CSS, dan frontend JS/HTML.
   - Fase 3 (Kontak Kami `01–04`): Memakai tabel `reservasi.settings` yang sudah ada.
   - Fase 4 (Layar TV Jadwal Hari Ini): Memakai `reservasi.agenda`, `reservasi.room`, & `reservasi.presensi_peserta` yang sudah ada.
   - Fase 5 (Canva-style Certificate Editor): Memakai kolom JSON `template_sertifikat_eksternal.layout_config` yang sudah ada.
   - Fase 6 (Controlled Restore): Memulihkan snapshot ke 10 tabel `reservasi.*` & 19 tabel `public.*` eksisting tanpa DDL baru.
3. **ZERO Runtime DDL (`CREATE/ALTER/create_all`), ZERO External CDN URLs, ZERO CSS Gradients (`linear-gradient`/`radial-gradient`/`conic-gradient` = 0 matches).**
4. **CSP Ketat & Zero Inline Event Handlers:** Pada `/monitoring` (`views/index.html`), `/presensi/{token}` (`views/reservasi/presensi.html`), dan `/verify/cert/{token}` (`views/verify_certificate.html`), jaga `script-src 'self'` murni (0 inline `<script>`, 0 `onclick=`).
5. **Public QR Presensi Invariant:** JANGAN PERNAH memasang `Depends(get_tdc_user_optional)` pada `/presensi/{token}` atau `/api/presensi/*`.
6. **Subpath & Proxy Parity:** Semua URL baru wajib memakai `__BASE_PATH__` / `apiUrl()` / `assetUrl()` (atau `{{ base_path | default('') }}` pada template Jinja2) dan tidak merusak `/api/v1/*`.
7. **Atomic Audit & Soft-Delete:** Setiap mutasi state-changing (termasuk simpan setting kontak, simpan layout sertifikat, eksekusi restore) wajib memanggil `record_audit(..., request=request, db=db)` dalam transaksi yang sama dan menjaga filter `.deleted_at.is_(None)` di semua query.

---

## Ringkasan Urutan Eksekusi & Prioritas

| Urutan | Fase | Prioritas | Estimasi | Dampak Utama |
|---|---|---|---|---|
| 1 | **Fase 1:** Fix Raw HTML CMS & `.gitignore` `vendor/` | `P0 Critical` | ~15 mnt | Memperbaiki bug `<p><strong>...` mentah di Syarat & Ketentuan / Kebijakan Privasi + memulihkan `purify.min.js` & font `.woff2` ke deploy Vercel |
| 2 | **Fase 2:** Audit & Optimalisasi Mobile Total | `P0 Critical` | ~45 mnt | Mengoptimalkan `/verify/cert/{token}` (hasil scan QR sertifikat) & `/presensi/{token}` di HP (`360px`–`430px`), plus audit mobile `/`, `/dashboard`, `/monitoring` |
| 3 | **Fase 3:** CMS Direktori Kontak Kami (`01–04`) | `P1 High` | ~30 mnt | Menghilangkan hardcode kontak di `views/reservasi/index.html`, menyediakan UI edit terstruktur `01–04` di Dashboard → Pengaturan Sistem |
| 4 | **Fase 4:** Mode Layar TV Jadwal Hari Ini (Signage) | `P1 High` | ~60 mnt | Menambahkan view `tv_signage` di Dashboard Konsol + mode Fullscreen TV Lobby Lantai 1 + Modal Detail Ruangan & QR Presensi interaktif |
| 5 | **Fase 5:** Overhaul Certificate Layout Studio (Canva-style) | `P1 High` | ~90 mnt | Mengganti modal form koordinat X/Y menjadi Visual Drag-and-Drop Canvas Studio lengkap dengan smart guides, inline resize, toolbar formatting, Undo/Redo, & sinkron PDF |
| 6 | **Fase 6:** Controlled Database Restore (Web + CLI DR) | `P2 Medium` | ~90 mnt | Import/restore snapshot `.json`/`.json.gz` via drag-and-drop dengan 8 lapis keamanan (Feature Flag, Step-up Auth, Dry-Run Preview, Anti-Bomb, Safe Merge/Upsert, Immutable Audit) |

---

## Fase 1 — Fix Raw HTML CMS & `.gitignore` `vendor/` (P0 Production Bug)

### 1.1 Akar Masalah (Terverifikasi dari Bukti Repo)
1. Baris 10 file [`.gitignore`](./.gitignore#L10) berisi pola generik `vendor/`, yang menyebabkan **seluruh folder [`frontend_tdc_public/assets/vendor/`](./frontend_tdc_public/assets/vendor/)** (`purify.min.js`, `fonts.css`, `fonts/*.woff2`, `xlsx.full.min.js`, `pdf.min.js`, `pdf.worker.min.js`, `jspdf.umd.min.js`) di-ignore oleh Git dan **tidak ter-deploy ke Vercel Production** (`git ls-files frontend_tdc_public/assets/vendor/` menghasilkan kosong).
2. Ketika `purify.min.js` gagal dimuat (`404`) di Vercel Production, `window.DOMPurify` menjadi `undefined`. Akibatnya [`sanitizeCmsHtml()`](./views/reservasi/index.html#L10937-L10947) dan [`pagePreviewHtml()`](./views/reservasi/dashboard.html#L6246) jatuh ke blok fallback escape HTML:
   ```js
   return txt.replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', ... }[c]));
   ```
   sehingga HTML sah dari DB (`<p><strong>Selamat datang...`) tampil sebagai teks mentah `<p><strong>...` di modal **Syarat & Ketentuan Layanan TDC PLN** dan **Kebijakan Privasi**.
3. Selain itu, modal CMS di [`views/reservasi/index.html`](./views/reservasi/index.html#L8497-L8499) belum memiliki class tipografi `.cms-prose` untuk merapikan jarak antar `<p>`, heading `<h3>`, daftar `<ul>/<ol>`, dan `overflow-wrap`.

### 1.2 Langkah Implementasi Rinci
1. **[`.gitignore`](./.gitignore#L9-L11):**
   - Ubah `vendor/` (baris 10) menjadi `/vendor/` (agar hanya mengabaikan folder Composer `vendor` di root bila suatu saat ada), lalu tambahkan negasi eksplisit:
     ```gitignore
     /vendor/
     !frontend_tdc_public/assets/vendor/
     !frontend_tdc_public/assets/vendor/**
     ```
   - Jalankan `git check-ignore -v frontend_tdc_public/assets/vendor/purify.min.js` untuk memastikan exit code `1` (tidak lagi ter-ignore). *(Saat commit di akhir eksekusi, pastikan `frontend_tdc_public/assets/vendor/` ikut di-`git add`.)*
2. **[`views/reservasi/index.html`](./views/reservasi/index.html):**
   - Perbarui `sanitizeCmsHtml(raw)` (L10937–10947):
     - Tetap jadikan `window.DOMPurify.sanitize(...)` sebagai jalur utama dengan allowlist tag/atribut/URI yang sudah ada.
     - Tambahkan normalisasi *single-pass* **sebelum** masuk `DOMPurify.sanitize` khusus jika string mengandung HTML ter-entity-encode tanpa tag mentah (mis. mendeteksi pola `/^[^<]*&lt;(?:p|strong|em|br|ul|ol|li|h[1-6]|div|span|a|blockquote)\b/i` lalu mendecode via `<textarea>` 1 kali sebelum disanitasi ulang oleh `DOMPurify`).
     - Untuk fallback darurat jika `DOMPurify` tidak tersedia (edge case unit test/offline ekstrem): parse dengan `DOMParser().parseFromString(txt, 'text/html')` lalu saring node hanya pada allowlist tag aman & hapus semua `on*`/atribut berbahaya/skema non-`http(s)/mailto` — **jangan** membuang seluruh markup sah menjadi `&lt;p&gt;` mentah!
   - Tambahkan class `cms-prose` pada 4 titik render CMS:
     - `cmsPages.about.body` (L5997)
     - `cmsPages.today.body` (L6605)
     - `cmsPages.contact.body` (L7156)
     - Modal `cmsPageDialog` `activeCmsPage.body` (L8498)
   - Tambahkan CSS `.cms-prose` (WCAG AA, 0 gradient): jarak paragraf `margin-bottom: 0.85em`, `h1..h4` ukuran terstruktur, `ul, ol { padding-left: 1.4em; margin-bottom: 0.85em; }`, `blockquote` dengan border kiri `#005A9C`, `overflow-wrap: anywhere;` agar tautan panjang tidak memecah layout mobile.
3. **[`views/reservasi/dashboard.html`](./views/reservasi/dashboard.html):**
   - Terapkan peningkatan sanitizer & class `.cms-prose` yang identik pada [`pagePreviewHtml()`](./views/reservasi/dashboard.html#L6246) dan kontainer preview modal halaman (L5009).
   - Perbaiki inkonsistensi label UI pada L4190 (`Minimal 6 Karakter` → `Minimal 8 Karakter`, sesuai kontrak password Wave 6).
4. **Audit Lintas Views:**
   - Grep semua `v-html`, `innerHTML`, dan `{{ ... }}` di `views/` untuk memastikan tidak ada kolom HTML lain yang tercetak mentah.

### 1.3 Verifikasi Fase 1
- `git check-ignore frontend_tdc_public/assets/vendor/purify.min.js` → exit `1` (tidak di-ignore).
- Tes FastAPI `TestClient`: `GET /assets/vendor/purify.min.js` (`200`), `GET /assets/vendor/fonts.css` (`200`), `GET /api/home/pages` (`200`, `terms` & `privacy` mengandung HTML valid dari `_clean_page_body`).
- Playwright E2E pada `/`: klik tombol footer `Syarat & Ketentuan` & `Kebijakan Privasi`, pastikan modal menampilkan `<strong>` ter-render sebagai bold heading & `<p>` sebagai paragraf nyata (cek `textContent` tidak mengandung literal `<p>` atau `<strong>`).

---

## Fase 2 — Audit & Optimalisasi Mobile Menyeluruh (Prioritas QR Verify & QR Presensi)

### 2.1 Prioritas #1 — Halaman Hasil Scan QR Sertifikat ([`views/verify_certificate.html`](./views/verify_certificate.html) & [`public/js/verify_certificate.js`](./public/js/verify_certificate.js))
**Masalah teramati pada kode & Screenshot #2:**
- Belum ada blok `@media (max-width: 640px)` di `views/verify_certificate.html`.
- `.hero-content` (`display: flex; align-items: flex-start;`) & `.hero-text` tidak memiliki `min-width: 0`.
- `.token-chip` memakai string panjang tanpa `word-break: break-all` / `overflow-wrap: anywhere` dan tanpa `max-width: 100%`, sehingga di layar HP (`360px–412px`) meluber keluar batas kanan kartu `.hero-banner` dan memotong teks di sebelah kanannya (`Sertifikat ini secara sah diterbitka...`).
- Header atas di HP terlalu sempit antara brand + badge `Sistem Terverifikasi`, dan di mobile preview sertifikat berada di bagian bawah setelah 8 field teks panjang.

**Perubahan Spesifik (`views/verify_certificate.html`):**
1. Set `html, body { overflow-x: clip; max-width: 100%; }` dan `min-width: 0` pada `.brand-wrap`, `.brand-text`, `.hero-text`, `.info-card`, `.preview-card`, `.data-item`.
2. Tambahkan breakpoint `@media (max-width: 640px)`:
   - **Header Ringkas:** `.top-header { padding: 10px 14px; }`, `.header-container { gap: 10px; }`, `.brand-logo { height: 34px; }`, `.brand-text h1 { font-size: 0.9rem; }`, `.brand-text p { font-size: 0.72rem; }`, `.header-badge { padding: 4px 10px; font-size: 0.7rem; white-space: nowrap; flex-shrink: 0; }` (di `@media (max-width: 400px)` ubah `.header-badge` tetap ringkas `Terverifikasi` atau stack bersih bila perlu agar judul perusahaan tidak terjepit 3 baris).
   - **Hero Card Anti-Clip:**
     - `.main-wrapper { margin: 14px auto 32px; padding: 0 12px; }`
     - `.hero-banner { padding: 18px 16px; border-radius: 14px; margin-bottom: 16px; }`
     - `.hero-content { flex-direction: column; gap: 12px; }`
     - `.shield-badge { width: 44px; height: 44px; border-radius: 10px; }`
     - `.hero-text { width: 100%; min-width: 0; }`
     - `.hero-text h2 { font-size: 1.15rem; gap: 6px; line-height: 1.3; }`
     - `.hero-text p { font-size: 0.85rem; overflow-wrap: break-word; }`
     - `.verified-pill { max-width: 100%; white-space: normal; line-height: 1.3; font-size: 0.7rem; }`
     - `.token-chip-wrap { flex-direction: column; align-items: stretch; gap: 4px; margin-top: 12px; }`
     - `.token-chip { display: block; width: 100%; max-width: 100%; overflow-wrap: anywhere; word-break: break-all; font-size: 0.74rem; padding: 7px 10px; }`
   - **Grid Indikator 2×2 Compact di HP:**
     - `.indicator-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; margin-bottom: 16px; }`
     - `.indicator-card { padding: 12px 14px; }`
     - `.ind-title { font-size: 0.68rem; }`, `.ind-value { font-size: 0.98rem; }`, `.ind-desc { font-size: 0.74rem; }`
     - Di `@media (max-width: 350px)`: fallback ke `grid-template-columns: 1fr;`.
   - **Mobile-First Urutan Pratinjau & Aksi:**
     - Pada `@media (max-width: 860px)`: set `.preview-card { order: -1; }` sehingga setelah kartu status otentik, pengguna HP langsung melihat **Pratinjau Sertifikat** + tombol **Unduh Sertifikat PDF Resmi** (`min-height: 46px`), lalu **Rincian Sertifikat** di bawahnya.
     - `.info-card, .preview-card { padding: 16px; }`, `.card-head { flex-wrap: wrap; gap: 6px; margin-bottom: 14px; }`
     - `.data-val, .data-val.mono { max-width: 100%; overflow-wrap: anywhere; word-break: break-word; }`
     - `.action-bar`: tombol utama `btn-full` (`min-height: 46px`), tombol `Salin Tautan` & `Cetak` (`min-height: 44px`, `flex: 1 1 130px`).
     - `#toastMsg`: di mobile posisikan `left: 14px; right: 14px; bottom: 16px; text-align: center;`.
3. Perbaiki typo konsistensi brand di footer L853 (`Talent Development Center` → `Training & Development Center`).
4. Pertahankan 0 inline JS (`public/js/verify_certificate.js` tetap terpisah) & 0 CSS gradients.

### 2.2 Prioritas #2 — Halaman Absen QR ([`views/reservasi/presensi.html`](./views/reservasi/presensi.html) & [`frontend_tdc_public/assets/js/presensi.js`](./frontend_tdc_public/assets/js/presensi.js))
1. **Hardening Overflow Panjang di Mobile (`360px`–`390px`):**
   - Tambahkan `min-width: 0; overflow-wrap: anywhere; word-break: break-word;` pada `.meta-val` dan `.receipt-row__v`.
   - Tambahkan `@media (max-width: 380px)`: buat `.meta-row` dan `.receipt-row` berubah menjadi `flex-direction: column; align-items: flex-start; gap: 2px;` dengan `.meta-val, .receipt-row__v { text-align: left; }` agar email panjang atau nama ruangan panjang tidak berdesakan.
2. **UX Kamera & Galeri Foto Kehadiran di Ponsel:**
   - Saat ini `<input type="file" id="fotoInput" accept="image/*" capture="environment">` memaksa beberapa browser mobile langsung membuka kamera tanpa memberi opsi pilih dari galeri.
   - Hapus atribut `capture="environment"` pada `#fotoInput` (atau sediakan dua tombol jelas: **"Ambil Foto Kamera"** & **"Pilih dari Galeri"** dengan tetap mengirim ke validator & kompresor canvas client-side yang sama di `presensi.js`!). Opsi menghapus `capture` atau memberi pilihan eksplisit Kamera/Galeri memastikan peserta di Android & iOS tidak mengalami bug picker. *(Rekomendasi: hapus `capture="environment"` agar browser HP menampilkan dialog native "Kamera / Galeri", atau tambah 2 tombol kecil di atas area picker.)*
3. **Catatan Ketat:** JANGAN sentuh logika gate/submit API atau dependensi auth di `controllers/reservasi/presensi_controller.py`.

### 2.3 Prioritas #3 — Audit Responsivitas Portal, Dashboard & Monitoring
1. **Portal Publik ([`views/reservasi/index.html`](./views/reservasi/index.html)):**
   - Tambahkan `min-width: 0; overflow-wrap: anywhere;` pada `.hm-dispatch-row__v`, `.hm-dispatch-row__sub`, dan `.hm-titleblock__body`.
   - Di `@media (max-width: 600px)`: pastikan `.hm-dispatch-split` selalu 1 kolom penuh, tombol di `.hm-subhero__bar` rapi (`width: 100%` atau wrap rapi dengan `gap: 8px`), dialog `v-dialog` (`cmsPageDialog`, `modalTrack`, `modalBooking`, `modalAuth`) memiliki padding card responsif (`pa-4` di mobile alih-alih `pa-6` sempit) dan tombol `min-height: 44px`.
   - Pastikan seluruh wrapper kalender & tabel agenda di view `agenda` & `today` tetap terbungkus container `overflow-x: auto` sehingga `document.documentElement.scrollWidth <= window.innerWidth`.
2. **Dashboard Konsol ([`views/reservasi/dashboard.html`](./views/reservasi/dashboard.html)):**
   - Di `@media (max-width: 600px)`:
     - Pastikan `ctrl-topbar` tidak terpotong: beri `min-width: 0`, sembunyikan jam/tag non-esensial di `< 540px`, jaga tombol hamburger menu (`drawer`), badge notifikasi pending, dan tombol tema tetap visible & mudah disentuh (`min-width: 36px; min-height: 36px`).
     - Pastikan semua `.workbench-head` memiliki `flex-wrap: wrap; gap: 10px;` dan kontrol filter di dalamnya memakai `width: 100%` pada `< 600px` (hindari `max-width` tetap atau sejajar sempit).
     - Pastikan seluruh `v-data-table` dan tabel approval/agenda/presensi/backup berada dalam container `overflow-x: auto` yang tidak mendorong lebar body.
3. **Monitoring Sertifikasi ([`views/index.html`](./views/index.html) & [`public/css/responsive.css`](./public/css/responsive.css)):**
   - Uji seluruh tab di `390x844` (termasuk `generateSertifikat`, `sertifikasi`, `pelatihan`, `riwayat`, `pegawai`, `auditLogSertifikasi`, `backupDb`): pastikan modal `openModal(..., { wide: true })` di mobile tetap `width: 96vw; max-width: 96vw; padding: 14px;` dan zero horizontal body scroll.

### 2.4 Verifikasi Fase 2
- Perluas [`tests/e2e/smoke_playwright.py`](./tests/e2e/smoke_playwright.py) menjadi **5 rute aktif** dengan menambahkan rute `/verify/cert/{token}` (membuat/memakai sertifikat eksternal test hermetic) di viewport `1440x900`, `390x844`, dan `360x800`:
  - Assert `scrollWidth <= innerWidth` di ke-5 rute pada mobile.
  - Assert bounding box `.token-chip` & `.hero-text` berada di dalam `.hero-banner` (`chipBox.x + chipBox.width <= bannerBox.x + bannerBox.width`).
  - Cek seluruh 5 rute 0 error console, 0 HTTP >= 400 tak terduga, dan `impeccable detect --no-advisory` 0 error.

---

## Fase 3 — CMS Direktori Kontak Resmi Sekretariat & Lokasi Kantor (`01–04`)

### 3.1 Kondisi Saat Ini
- Tabel `reservasi.settings` & endpoint `GET /api/setting`, `GET /api/settings`, `POST /api/settings/save` sudah tersedia di [`controllers/reservasi/setting_controller.py`](./controllers/reservasi/setting_controller.py).
- Namun bagian **Direktori Saluran Resmi (`01–04`)** di [`views/reservasi/index.html`](./views/reservasi/index.html#L7180-L7269) (serta CTA WA di L7161 dan info kontak lupa sandi di L8077–8087) masih **hardcoded** di HTML. Di [`views/reservasi/dashboard.html`](./views/reservasi/dashboard.html#L3768-L3783) baru tersedia 5 field umum (`app_name`, `company_name`, `company_address`, `company_telp`, `company_email`).

### 3.2 Perubahan Backend ([`controllers/reservasi/setting_controller.py`](./controllers/reservasi/setting_controller.py))
1. Perluas `_PUBLIC_SETTING_ALLOWLIST` (otomatis tergabung ke `_SAVEABLE_SETTING_ALLOWLIST`) dengan kunci direktori kontak:
   - `"contact_pic_name"` (default: `"Ismawan Juniadi"`)
   - `"contact_pic_role"` (default: `"Divisi Training Development Center PLN NPS"`)
   - `"contact_whatsapp_number"` (default: `"6281234869737"` — format digit WA internasional untuk `wa.me/`)
   - `"contact_whatsapp_display"` (default: `"0812 3486 9737"`)
   - `"contact_email_primary"` (default: `"tdc@pln-npservices.com"`)
   - `"contact_email_marketing"` (default: `"marketing@pln-npservices.com"`)
   - `"contact_email_general"` (default: `"info@pln-npservices.com"`)
   - `"contact_fax"` (default: `"031-85483060"`)
   - `"contact_jakarta_address"` (default: `"Jl. Tebet Utara IV No. 6A, Tebet Timur - Jakarta Selatan 12810"`)
   - *(Kunci eksisting yang tetap dipakai ulang: `company_address`, `company_telp`, `company_email`, `company_website`, `operational_hours`, `company_whatsapp`)*
2. Tambahkan validasi nilai di `save_settings` (`POST /api/settings/save`):
   - Batasi panjang maksimum teks (`<= 300` karakter untuk alamat, `<= 160` untuk nama/jabatan/jam layanan/email).
   - Validasi `company_website`: jika terisi, wajib diawali `https://` atau `http://` (auto-prefix `https://` jika hanya domain `pln-npservices.com` tanpa skema, dan tolak `javascript:`/`data:` dengan HTTP `400`).
   - Normalisasi `contact_whatsapp_number`: ambil digit saja (`re.sub(r"\D+", "", val_str)`); jika diawali `0`, ubah ke `62...` agar tautan `https://wa.me/...` selalu valid.
   - Pertahankan `record_audit(..., request=request, db=db)`, invalidasi cache (`invalidate_cache("setting:public")`, `invalidate_cache("setting:admin")`), dan `broadcast_event("settings_updated")`.

### 3.3 Perubahan Frontend Dashboard ([`views/reservasi/dashboard.html`](./views/reservasi/dashboard.html))
1. Lengkapi `settingsForm` (L5875) dengan nilai default terstruktur untuk kunci `contact_*`, `company_website`, dan `operational_hours` sehingga saat halaman dibuka admin langsung melihat isi aktif/bawaan yang siap disunting.
2. Pada `currentView === 'settings'` (setelah Card 1 *Profil & Identitas Instansi* atau sebagai seksi terdedikasi di bawahnya), tambahkan Card **"Direktori Saluran Resmi Sekretariat & Lokasi Kantor (Kontak Kami 01–04)"**:
   - **01 // Contact Person & PIC Reservasi:** Nama PIC (`contact_pic_name`), Jabatan/Unit PIC (`contact_pic_role`), Nomor WhatsApp Tampilan (`contact_whatsapp_display`), Nomor WhatsApp Link (`contact_whatsapp_number`, auto-sync cerdas saat nomor tampilan diketik jika nomor link belum di-override manual).
   - **02 // Alamat Email Resmi:** Email Utama Sekretariat (`contact_email_primary`), Email Pemasaran (`contact_email_marketing`), Email Umum (`contact_email_general`).
   - **03 // Head Office & Gedung TDC:** Alamat Gedung TDC (`company_address`), Nomor Telepon (`company_telp`), Nomor Fax (`contact_fax`).
   - **04 // Jakarta Office & Jam Layanan:** Alamat Jakarta Office (`contact_jakarta_address`), Jam Layanan (`operational_hours`), URL Website Resmi (`company_website`).
   - Tombol **"Simpan Direktori Kontak"** memanggil `saveSettingsForm()`.
3. Pastikan pada `saveSettingsForm()` seluruh key baru terbawa aman (dan tidak mengirim properti non-allowlist dari `res.data.data` ke `POST /api/settings/save`).

### 3.4 Perubahan Frontend Portal Publik ([`views/reservasi/index.html`](./views/reservasi/index.html))
1. Tambahkan state `publicSettings: {}` + method `loadPublicSettings()` yang memanggil `axios.get('/api/setting')` di `mounted()`, serta handler event WebSocket `settings_updated` untuk me-refresh `loadPublicSettings()` secara real-time.
2. Tambahkan computed `contactDir` yang menggabungkan `publicSettings` dengan nilai fallback resmi PLN NPS saat ini (agar tampilan zero-flicker sebelum fetch selesai dan tetap aman jika DB belum memiliki baris key baru).
3. Ganti teks hardcoded pada:
   - Seksi `Kontak Kami` (L7161–7268): `01 // CONTACT PERSON`, `02 // ALAMAT EMAIL RESMI`, `03 // HEAD OFFICE & GEDUNG TDC`, `04 // JAKARTA OFFICE & JAM LAYANAN`, tombol `Salin` (`copyContactValue`), tombol `Chat WA`, tombol CTA hero `WhatsApp Sekretariat`, dan link Website Resmi (sanitasi URL hanya `http(s)://`).
   - Modal `Bantuan Reset Kata Sandi` (`modalForgotInfo`, L8076–8089).

### 3.5 Verifikasi Fase 3
- Tes backend: `POST /api/settings/save` memperbarui 01–04 → `GET /api/setting` mengembalikan nilai baru; menolak URL `javascript:alert(1)` dengan `400`; non-admin ditolak `401/403`.
- Tes Playwright: ubah kontak PIC/alamat dari admin atau API → buka tab `Kontak Kami` di `/` → pastikan nilai terbaru tampil dan tombol salin/link WA sesuai.

---

## Fase 4 — Mode Layar TV / Digital Signage Jadwal Hari Ini (Dashboard Konsol)

### 4.1 Kebutuhan Operasional
- TV always-on di Lantai 1 Gedung TDC PLN (terhubung laptop operator) perlu menampilkan **jadwal kegiatan khusus hari ini** secara bersih, kontras tinggi, dan mudah dibaca dari jarak jauh.
- Saat salah satu jadwal diklik dari laptop, muncul modal detail lengkap kegiatan (ruangan, lantai, lokasi, kapasitas, jam, PIC, keterangan, live counter kehadiran) **beserta QR Code Presensi** yang bisa diperbesar ke layar penuh.

### 4.2 Backend Endpoint Khusus Signage ([`controllers/reservasi/agenda_controller.py`](./controllers/reservasi/agenda_controller.py))
- Tambahkan endpoint `GET /api/reservasi/signage/today` yang diproteksi `Depends(require_reservasi_analytics)` (akses Control Room yang sama dengan `/api/dashboard`, sehingga admin/operator/manajemen dapat membuka layar TV ini dari Dashboard Konsol):
  - **Single-query / bounded query (NO N+1):**
    - Query `Agenda` dengan `outerjoin(Room, Agenda.room_id == Room.room_id)` dan agregat sub-query / outerjoin `PresensiPeserta` (`COUNT` total hadir + `SUM(CASE WHEN tgl_presensi == today_str THEN 1 ELSE 0 END)` hadir hari ini) untuk agenda berstatus `Approved` (`jenis_agenda == 1`) yang berlangsung hari ini (`tgl_agenda <= today_wib <= COALESCE(NULLIF(tgl_selesai, ''), tgl_agenda)`).
    - Muat juga maks 3 `next_upcoming` (agenda `Approved` terdekat setelah `today_wib`) sebagai info pelengkap ketika hari ini tidak ada jadwal.
  - **Privasi & Keamanan:** JANGAN kembalikan PII sensitif (`agenda_pic_kontak`, `agenda_pic_email`, `agenda_pic_nid`, daftar email/HP peserta) pada payload signage publik lobi. Kembalikan hanya:
    - `agenda_id`, `agenda_kode`, `agenda_nama`, `agenda_detail`, `tgl_agenda`, `tgl_selesai`, `waktu`, `waktu_selesai`, `agenda_pic_nama`, `estimasi_peserta`
    - `room`: `room_id`, `room_nama`, `room_lantai`, `room_lokasi`, `room_kapasitas`, `room_kategori`, `room_warna`, `room_fasilitas`
    - `presensi`: `has_token`, `gate_status`, `gate_label`, `wajib_foto`, `qr_image_url` (`/api/reservasi/presensi/{agenda_id}/qr.png`), `presensi_path` (`/presensi/{token}` bila `has_token`), `hadir_hari_ini`, `total_hadir`
    - Metadata waktu: `today_wib`, `today_label` (mis. `"Senin, 23 November 2026"`), `server_time_wib`, `time_status` (`ongoing` | `upcoming_soon` | `upcoming` | `finished`).

### 4.3 Frontend Control Room ([`views/reservasi/dashboard.html`](./views/reservasi/dashboard.html))
1. **Navigasi & View Registry:**
   - Tambahkan item sidebar di grup `01 · OPERASIONAL TDC`:
     - Title: `Layar TV Jadwal Hari Ini`, icon: `mdi-television-classic`, `@click="setView('tv_signage')"`.
   - Daftarkan `'tv_signage'` di `validViews` (L6762), `viewMap` (L6824 & L7025), `VIEW_META`, dan `setView` (L6844+) untuk memanggil `loadTvSignageToday()`.
   - Dukung parameter URL `/dashboard?view=tv_signage` dan `/dashboard?view=tv_signage&kiosk=1` (jika `kiosk=1`, otomatis masuk mode fullscreen canvas bersih saat dimuat).
2. **Tampilan Mode Kontrol (Preview) & Mode TV Fullscreen (`tv-signage-stage`):**
   - **Toolbar Kontrol Signage (di atas kanvas saat mode preview):**
     - Tombol utama **"Mode Layar Penuh TV"** (memicu `.is-fullscreen` + `requestFullscreen()` jika didukung browser; tetap fallback mulus ke CSS `position: fixed; inset: 0; z-index: 2500;` jika fullscreen API diblokir).
     - Toggle **Tema Signage**: `Dark Lobby (#071B30)` / `Light Clean (#F1F5F9)` *(0 CSS gradient — hanya warna solid kontras WCAG AA)*.
     - Toggle **Auto-Halaman (15 detik)** bila jadwal hari ini > 6 item (dengan progress bar halaman).
     - Toggle **Jaga Layar Tetap Menyala** (`navigator.wakeLock.request('screen')` dengan graceful fallback).
     - Tombol **Segarkan Data**.
   - **Struktur Kanvas TV 16:9:**
     - **Header Bar Solid Navy (`#072440`) + Garis Aksen Emas (`#FFCC00`):** Logo PLN NPS, judul *"JADWAL KEGIATAN HARI INI · DIVISI TDC"*, tanggal WIB lengkap, pill status Live WS, tombol tersembunyi halus di pojok kanan untuk keluar dari mode fullscreen (`Keluar Fullscreen / Esc`), dan **Jam Digital Terisolasi** `#tvSignageClock` (update per detik langsung lewat `textContent` di luar reaktivitas Vue!).
     - **Strip Ringkasan Status:** `Total Kegiatan` | `Sedang Berlangsung` | `Akan Datang` | `Selesai`.
     - **Grid Kartu Jadwal (Responsif 1/2/3 kolom, ukuran font besar high-legibility):**
       - Urutkan otomatis: `Sedang Berlangsung` → `Segera Dimulai (<= 60 mnt)` → `Terjadwal` → `Selesai`.
       - Tiap kartu clickable (`role="button"`, `tabindex="0"`, `@keydown.enter`) menampilkan:
         - Jam mulai–selesai besar (monospace), pill status solid (`BERLANGSUNG` hijau `#15803D`, `SEGERA` amber `#B45309`, `TERJADWAL` biru `#005B94`, `SELESAI` slate).
         - Judul kegiatan besar (maks 2 baris rapi), Nama **Ruangan + Lantai**, PIC Penyelenggara, jumlah peserta hadir hari ini (`18 / 30 hadir`), dan petunjuk kecil `Klik untuk Detail & QR`.
       - **Empty State:** Jika hari ini kosong, tampilkan layar ramah berisi status *"Tidak Ada Agenda Terjadwal Hari Ini"* beserta daftar `next_upcoming` (maks 3 agenda terdekat) agar layar TV lobi tetap informatif.
   - **Auto-Refresh & Pergantian Hari Otomatis:**
     - Dengarkan event WebSocket `agenda_created`, `agenda_updated`, `agenda_approved`, `agenda_rejected`, `agenda_deleted`, `presensi_checkin`, `presensi_deleted` → otomatis panggil `loadTvSignageToday(true)` jika `currentView === 'tv_signage'`.
     - Interval sinkronisasi ringan `60000ms` (terjeda saat `document.hidden`) sekaligus pengecekan pergantian tanggal WIB (`00:00`) dan pembaruan badge `time_status` tiap 30 detik.
3. **Modal Detail Kegiatan & QR Code (Klik dari Laptop/TV Touch):**
   - Layout 2 kolom bersih (stack 1 kolom di HP/tablet):
     - **Kolom Kiri (Detail Lengkap):** Kode Agenda, Status Waktu, Nama Kegiatan, **Ruangan & Lantai & Lokasi Gedung**, Kapasitas & Fasilitas Ruangan, Tanggal & Jam WIB, PIC Penyelenggara, Deskripsi Kegiatan, dan Statistik Kehadiran (`hadir_hari_ini` / `estimasi_peserta` / `kapasitas`).
     - **Kolom Kanan (QR Code Presensi Interaktif):** Gambar QR Code besar (`260–280px` dari `assetUrl('/api/reservasi/presensi/' + item.agenda_id + '/qr.png?v=...')`) dalam bingkai putih kontras tinggi, badge status gerbang presensi (`Dibuka Hari Ini` / `Belum Dibuka` / `Ditutup`), link URL pendek, tombol **"Perbesar QR Layar Penuh"** (membuka `openPresensiDisplayFromSignage(item)` ke dialog `prs-display-shell` yang sudah ada!), tombol **"Salin Tautan Presensi"**, dan (khusus operator bila token belum ada) tombol **"Aktifkan QR Presensi"**.

### 4.4 Verifikasi Fase 4
- Tes backend (`GET /api/reservasi/signage/today`): RBAC (`401` anonim, `200` terautentikasi), hanya menampilkan agenda `Approved` yang mencakup `today_wib` (termasuk agenda multi-hari), 0 kebocoran field email/no_hp, dan jumlah query DB konstan.
- Jalankan `node` `vm.Script` sanity check pada `views/reservasi/dashboard.html` & `rg "(linear|radial|conic)-gradient"`.

---

## Fase 5 — Overhaul Certificate Layout Studio (Visual Drag-and-Drop ala Canva)

### 5.1 Tujuan & Prinsip Desain
Menggantikan modal form input koordinat X/Y (`openLayoutAdjusterModal` di [`public/js/features/sertifikat_eksternal.js`](./public/js/features/sertifikat_eksternal.js#L2610-L3197)) dengan **Visual Canvas Studio ala Canva / Word**:
- Halaman A4 Landscape asli (`841.92 × 595.32 pt`) menjadi kanvas interaktif beresolusi skalabel.
- Setiap bagian sertifikat menjadi **objek/layer independen** yang bisa di-klik, di-drag ke mana saja, di-resize (QR / kotak penutup), di-center 1 klik, diubah ukuran huruf, Bold/Italic, rata teks, warna, tampil/sembunyikan, hingga double-click untuk edit teks statis langsung di kanvas.
- Power-user tetap dapat melihat/mengubah angka presisi X/Y di bagian `<details>` terlipat, tanpa membanjiri pengguna biasa.

### 5.2 Arsitektur Frontend ([`public/js/features/cert_layout_editor.js`](./public/js/features/cert_layout_editor.js), [`public/js/features/sertifikat_eksternal.js`](./public/js/features/sertifikat_eksternal.js), [`public/js/ui/modal.js`](./public/js/ui/modal.js), [`public/css/app.css`](./public/css/app.css))
1. **Perluasan Modal (`public/js/ui/modal.js`):**
   - Tambahkan opsi `{ fullscreen: false }` pada `openModal(...)` → toggle class `.modal-fullscreen` (`width: min(96vw, 1440px); max-width: 96vw; height: 92vh; padding: 14px 18px;`) dan hapus class tersebut di `closeModal()` agar modal lain tidak terpengaruh.
2. **Modul Baru ES Module (`public/js/features/cert_layout_editor.js`):**
   - Diekspos & dipanggil oleh `openLayoutAdjusterModal` di `sertifikat_eksternal.js`.
   - **Normalisasi Schema `layout_version: 2`:**
     - Fungsi murni (dapat di-unit-test di Node.js tanpa DOM!):
       - `normalizeLayoutToV2(rawCfg)` → melengkapi default `x`, `y`, `size`, `align`, `color`, `bold`, `italic`, `visible` untuk seluruh 14 elemen tanpa merusak konfigurasi template v1 lama.
       - `pxToPt(px, canvasWidthPx)` & `ptToPx(pt, canvasWidthPx)` berbasis dimensi resmi PyMuPDF `841.92 × 595.32 pt`.
       - `computeSnapPosition({ key, nextX, nextY, allItems, disableSnap })` → snapping magnetik (`threshold = 4 pt`) terhadap tengah horizontal kanvas (`420.96`), tengah vertikal (`297.66`), margin aman (`56 pt`), serta sumbu X/Y elemen lain; mengembalikan `{ x, y, guides: [...] }`.
       - `HistoryStack` (`push`, `undo`, `redo`, maks 40 langkah).
   - **14 Layer Mandiri di Kanvas:**
     1. `nomor` — Nomor Sertifikat (default `#0D0D0D`, Bold, 11.5pt)
     2. `cover_nomor_rect` — Kotak Putih Penutup Nomor Lama (tampil & resizable saat `cover_nomor_box: true`)
     3. `subtitle` — Teks Pengantar (*editable text* via double-click, toggle `show_subtitle`)
     4. `nama` — Nama Peserta (default `#0A2652` Navy PLN, Bold, 28pt)
     5. `nid` — NID Pegawai (toggle `nid.visible`)
     6. `instansi` — Instansi / Perusahaan (toggle `instansi.visible`)
     7. `recognition` — Kalimat Pengakuan (*editable text* via double-click, toggle `recognition.visible`)
     8. `judul` — Judul Program Pelatihan (default `#0A2652` Navy PLN, Bold, 21pt)
     9. `penyelenggara_div` — Conducted by Divisi TDC
     10. `penyelenggara_corp` — PT PLN Nusantara Power Services
     11. `pelaksanaan` — Held on : Tanggal Pelaksanaan
     12. `kota_tgl` — Kota & Tanggal Terbit
     13. `signer` — Blok Penandatangan (grup berisi Nama + Garis Emas + Jabatan + Unit, dengan handle drag grup, pengatur `line_gap`, `x`, `y_nama`, `align`, `show_signer`, & `cover_signer_box` / `cover_rect` resizable)
     14. `qr_code` — Kotak QR Verifikasi (kotak QR pratinjau + 4 corner resize handles untuk ubah `size`, toggle `show_qr`, `with_logo`, `show_caption`, & double-click edit `caption`)
   - **Interaksi Drag, Resize, Inline Edit & Keyboard:**
     - Pointer Events (`pointerdown`, `pointermove`, `pointerup`, `setPointerCapture`) → lancar di mouse maupun trackpad/touchscreen, tanpa library eksternal (zero CDN!).
     - Saat `align === 'center'` atau `'right'`, visual box di CSS memosisikan anchor relatif tepat sesuai cara PyMuPDF menggambar (`center` → `transform: translateX(-50%)`, `right` → `transform: translateX(-100%)`, `left` → `transform: none`) sehingga posisi di canvas visual cocok dengan PDF!
     - Double-click pada `subtitle`, `recognition`, atau `qr_code` caption membuka `<input>` inline di posisi elemen tersebut untuk ubah teks langsung (ala Canva/Word).
     - Pintasan keyboard (ketika fokus tidak di `<input>`/`<textarea>`/`<select>`): `Arrow` (±1 pt), `Shift+Arrow` (±5 pt), `Ctrl/Cmd+Z` (Undo), `Ctrl/Cmd+Y` / `Ctrl+Shift+Z` (Redo), `Escape` (batalkan seleksi / tutup editor bila tak ada seleksi).
   - **Antarmuka Studio (4 Area Bersih, 0 Gradient, WCAG AA):**
     1. **Header Ringkas:** Judul template + tombol mode **[Editor Visual]** vs **[Verifikasi PDF Asli]** + pill status perubahan (`Tersimpan` / `Ada perubahan belum disimpan`).
     2. **Contextual Top Formatting Bar:** Muncul otomatis sesuai elemen terpilih (Font size `[-][input][+]`, `[B]`, `[I]`, `[Rata Kiri/Tengah/Kanan]`, `[Tengahkan di Halaman]`, Preset Warna Korporat + `<input type="color">`, toggle `Tampil/Sembunyi`, atau Slider Ukuran QR + Logo TDC) + kanan: `[Undo]`, `[Redo]`, `[Teks Sampel: Normal / Panjang]`, `[Garis Bantu]`.
     3. **Kanvas Kerja (Kiri/Tengah, ~72% lebar):** Background gambar template dari `/api/sertifikat-eksternal/template-desain/{id}/preview-image` di atas papan meja abu netral (`#E2E8F0` light / `#0B1220` dark), skala zoom (`Pas Layar` | `75%` | `100%` | `125%`), garis bantu tengah & snap guide aktif saat drag. Saat user klik **[Verifikasi PDF Asli]**, kanvas menampilkan `<iframe>` hasil `POST .../preview-pdf` dari PyMuPDF secara real-time!
     4. **Inspector Kanan (~280–310px):**
        - **Daftar Elemen / Layer:** Klik untuk memilih, ikon mata untuk hide/show cepat.
        - **Opsi Khusus & Presisi:** Pengaturan tambahan elemen aktif (mis. *Tutup latar TTD*, *Jarak baris tanda tangan*) + `<details>` **"Koordinat Eksak (pt)"** untuk input angka manual.
     5. **Footer Aksi:** `[Deteksi Otomatis AI / Piksel]` (`POST .../auto-layout` yang menyegarkan state canvas langsung!), `[Reset ke Standar Korporat]`, `[Batal]`, dan `[Simpan Tata Letak Template]` (`PUT .../layout`).
3. **Proteksi UX:** Konfirmasi via `confirmDialog()` bila admin menutup modal dalam kondisi `dirty === true`.

### 5.3 Sinkronisasi Backend ([`services/sertifikat_eksternal_service.py`](./services/sertifikat_eksternal_service.py))
1. **Upgrade `draw_field(...)` (L2318–2341) — Tetap 100% Backward-Compatible dengan Template v1:**
   - Tambahkan dukungan `visible` (`if field_cfg.get("visible") is False: return`).
   - Tambahkan helper `_resolve_pdf_font(base_font: str, field_cfg: Dict[str, Any]) -> str`: memetakan `(bold, italic)` ke font built-in PyMuPDF (`helv`, `hebo`, `heit`, `hebi`).
   - Tambahkan helper `_parse_hex_color(hex_str: Any, fallback: Tuple[float, float, float]) -> Tuple[float, float, float]`: menerima `#RRGGBB` tervalidasi regex dan mengembalikan tuple `(r, g, b)` skala `0..1`.
   - Untuk `layout_version >= 2`: pada `align == "center"`, gunakan `center_x = x_cfg` persis (tanpa paksaan `abs(x_cfg - 420.96) > 45.0` yang sebelumnya menyedot elemen ke `420.96` bila user menggeser sedikit dari tengah!).
2. **Dukungan Penuh Semua Field di `generate_certificate_pdf(...)` (L2207–2537):**
   - Hormati `visible` pada `nid`, `instansi`, `recognition`, `judul`, `penyelenggara_div`, `penyelenggara_corp`, `pelaksanaan`, `kota_tgl`.
   - Pada `layout_version >= 2`, gambar `nid` dan `instansi` tepat di `pos_nid_y` & `pos_instansi_y` hasil drag user (lewati auto-clamping terhadap `pos_rec_y` yang hanya dibutuhkan template v1).
   - Pada `signer`: dukung `x`, `align` (`left`/`center`/`right`), `color`, serta `size_nama`/`size_jabatan`/`size_unit` via `draw_field` dan sesuaikan posisi garis emas (`draw_line`) mengikuti `x` & `align` blok penandatangan.
   - Pada `cover_nomor_rect` & `cover_rect` (`cover_signer_box`): gunakan koordinat rectangle tersimpan yang bisa digeser/di-resize dari kanvas.
3. **Validasi & Sanitasi Konfigurasi di `update_template_layout(...)` (L1928):**
   - Clamp seluruh nilai koordinat ke rentang halaman A4 (`x: 0..841.92`, `y: 0..595.32`, `size: 6..72`, `qr_code.size: 24..220`), validasi `align in ("left", "center", "right")`, validasi `color` regex `^#[0-9A-Fa-f]{6}$`, serta batasi panjang `subtitle.text`, `recognition.text`, dan `qr_code.caption` (`<= 200` karakter) sebelum disimpan ke JSON DB.
   - Catat `record_audit` saat tata letak disimpan.

### 5.4 Verifikasi Fase 5
- Unit test JS (`tests/frontend/cert_layout_editor.test.mjs` dijalankan lewat `node --test`): uji `normalizeLayoutToV2`, `pxToPt`/`ptToPx`, `computeSnapPosition` (center & neighbor snap + bypass `Alt`), serta `HistoryStack` Undo/Redo.
- Tes backend (`tests/test_sertifikat_eksternal.py` / test file baru): uji `PUT /api/sertifikat-eksternal/template-desain/{id}/layout` dengan payload `layout_version: 2` (custom `x/y`, warna `#0F766E`, `visible: false`, `bold: true, italic: true`, `qr_code` resized) → `POST .../preview-pdf` menghasilkan PDF valid `%PDF-` (`<= 250 KB`), plus tes regresi template v1 lama tetap menghasilkan PDF valid tanpa error.
- Playwright smoke check di `/monitoring` → buka `Generate Sertifikat` → buka `Studio Tata Letak` pada template kustom, pastikan canvas render tanpa console error & mode `[Verifikasi PDF Asli]` memuat pratinjau `200`.

---

## Fase 6 — Controlled Database Restore / Import (Analisis Keamanan & Desain Aman)

### 6.1 Analisis Jujur Kelayakan & Risiko Keamanan
1. **Kelayakan Teknis:** **Layak dan sangat praktis** sebagai *Application-Level Recovery* untuk memulihkan data yang terhapus/rusak atau memindahkan data antar-lingkungan — selama **tidak** diposisikan sebagai pengganti DR infrastruktur DB (`ENT-31` PostgreSQL PITR / `pg_dump`).
2. **4 Batasan Nyata yang Wajib Diketahui & Ditangani dalam Desain:**
   - **Bootstrap Paradox:** Jika database/server benar-benar mati total atau seluruh tabel & akun admin hilang, pengguna tidak bisa login ke web UI untuk mengunggah file backup. *Solusi:* Sediakan **CLI pendamping** (`scripts/restore_snapshot.py`) yang memakai service restore yang sama untuk skenario DB kosong/bencana total!
   - **Password & Secret Teredaksi:** Sesuai aturan keamanan Wave 4 & 8, file backup menyamarkan `users.password_hash` menjadi `"[REDACTED]"` ([`services/backup_monitoring_service.py`](./services/backup_monitoring_service.py#L67-L98)) dan mengosongkan `smtp_password` / token OAuth / API key menjadi `""` ([`controllers/reservasi/backup_controller.py`](./controllers/reservasi/backup_controller.py#L39-L53)). Jika restore langsung menimpa kolom tersebut, seluruh akun tidak bisa login dan integrasi email putus! *Solusi:* **Lindungi kolom teredaksi & secret** (jangan pernah menimpa nilai eksisting dengan `"[REDACTED]"` atau `""`).
   - **Immutability Jejak Audit (`audit_log`) & Soft-Delete:** Sesuai [`AGENTS.md`](./AGENTS.md) §3.A.3 & §3.B.10, `audit_log` dan `login_attempt` tidak boleh dihapus/ditimpa oleh operasi aplikasi. *Solusi:* `audit_log` & `login_attempt` **dikecualikan dari penulisan/overwrite** dan sistem wajib menulis log baru `RESTORE_DATABASE_*` dengan `sha256` file sumber.
   - **Batas Payload Vercel (4.5 MB) & Zip/Gzip-Bomb:** Vercel Serverless membatasi request body ~4.5 MB, dan berkas `.json.gz` rentan serangan *decompression bomb*. *Solusi:* Batasi upload web max `4 MB`, dekompresi `.json.gz` secara streaming per chunk dengan batas keluaran max `32 MB` & rasio max `50x` (mengikuti pola `services/upload_security.py`), serta arahkan arsip besar `> 4 MB` (mis. snapshot penuh `+PDF`) menggunakan CLI `scripts/restore_snapshot.py`.

### 6.2 Arsitektur 8 Lapis Keamanan ([`services/restore_service.py`](./services/restore_service.py))
1. **Feature Flag Terkendali (`ALLOW_WEB_DB_RESTORE`):**
   - Di lingkungan `staging`/`production`, endpoint restore web **nonaktif secara default (`403`)** kecuali administrator infrastruktur mengaktifkan `ALLOW_WEB_DB_RESTORE=1` di env server. Di `development`/`test`, aktif untuk pengujian. *(Catat: jika menambah properti `allow_web_db_restore` di [`config/settings.py`](./config/settings.py), minta persetujuan eksplisit Lead Architect terlebih dahulu sebelum edit file locked tersebut.)*
2. **Otorisasi Bertingkat (Admin + Step-up Password + CSRF):**
   - Hanya role `admin` (`require_reservasi_admin` untuk Reservasi; `require_admin` untuk Monitoring).
   - Wajib verifikasi ulang kata sandi admin aktif (`verify_password(password, user.password_hash)`) + frasa konfirmasi persis `"PULIHKAN DATABASE"` pada tahap eksekusi.
3. **Upload & Anti-Bomb Validation:**
   - Gunakan `read_upload_bytes_async` / `read_upload_bytes_sync` (`max_bytes = 4 * 1024 * 1024`) dari `services/upload_security.py`.
   - Reservasi: validasi JSON valid UTF-8, `schema == "reservasi"`, hanya kunci di allowlist `_SNAPSHOT_SECTIONS`.
   - Monitoring: validasi magic bytes gzip `\x1f\x8b`, dekompresi bertahap (`64 KB` chunk) dengan batas keras **max `32 MB`** output & **max rasio `50x`**, validasi JSON `meta.schema == "public"`, hanya tabel di allowlist `MONITORING_BACKUP_TABLES` (kecuali tabel audit terlindungi).
4. **2-Step Mandatory Flow (`Preview Dry-Run` → `Execute`):**
   - **Step 1 — Dry-Run Preview:**
     - `POST /api/backup/restore/preview` (`controllers/reservasi/backup_controller.py`)
     - `POST /api/admin/backups/restore/preview` (`controllers/admin_controller.py`)
     - Memvalidasi & membandingkan isi snapshot dengan DB tanpa mutasi apa pun; mengembalikan tabel per-entitas (`rows_in_file`, `rows_in_db`, `to_insert`, `to_update`, `skipped_protected`), peringatan (mis. kolom biner `[BINARY_OMITTED]` tidak memulihkan file PDF yang hilang, secret SMTP harus diisi ulang bila DB baru), serta `preview_token` acak ber-TTL 5 menit yang disimpan di `get_state_backend()` terikat ke `(user_id, sha256_file, scope)`.
   - **Step 2 — Eksekusi Atomik:**
     - `POST /api/backup/restore/execute` (`controllers/reservasi/backup_controller.py`)
     - `POST /api/admin/backups/restore/execute` (`controllers/admin_controller.py`)
     - Verifikasi `preview_token` (single-use / consumed on execute), `sha256` file cocok, step-up `password`, dan teks `konfirmasi == "PULIHKAN DATABASE"`.
     - Sebelum menulis ke DB: buat **Auto Pre-Restore Safety Snapshot** terlebih dahulu (simpan via `DocumentStorageAdapter`/`StateBackend` untuk Reservasi atau `create_monitoring_backup` untuk Monitoring) agar bisa di-rollback bila perlu.
5. **Mode Default `merge_upsert` (Aman, Urutan FK Ketat, Multi-Dialect Parity):**
   - **Urutan Tabel Reservasi:** `rooms` → `agendas` → `presensi_peserta` → `presensi_media` (skip bila binary hilang atau jaga metadata non-destruktif) → `slideshows` → `slideshow_media` → `settings` (skip key secret/empty) → `pages` (sanitasi ulang via `_clean_page_body()`!) → `portal_access` → `email_logs`.
   - **Urutan Tabel Monitoring:** `kode_jabatan` → `master_jenis_sertifikasi` → `pegawai` → `users` (skip overwrite `password_hash` bila `"[REDACTED]"`; jaga admin pemanggil; user baru dengan hash `"[REDACTED]"` diberi hash random unguessable `!LOCKED...` & `is_active=0`/`status_aktif=0` agar tidak pernah bisa login tanpa reset sandi) → `ellipse_sync_config` → `template_sertifikat_eksternal` → `pelatihan` → `sertifikasi` → `riwayat_sertifikasi` → `sertifikat_eksternal` → `jadwal_pelatihan_mingguan` → `dokumen` → `dokumen_sertifikasi` → `dokumen_pelatihan` → `dokumen_riwayat` → `log_notifikasi_email` → `kpi_snapshot`. *(NEVER sentuh `audit_log` & `login_attempt`.)*
   - Jalankan dalam **1 transaksi atomik** (`try ... commit` / full `rollback` bila ada `SQLAlchemyError`), lalu panggil `reset_sequence(db, table, pk_col)` (dari [`config/database.py`](./config/database.py)) pada PostgreSQL untuk seluruh tabel ber-PK auto-increment agar sequence tetap sinkron.
   - Kolom `"[BINARY_OMITTED]"` / `"[BINARY_OMITTED:..."` tidak menimpa nilai `BYTEA` yang masih ada; kolom `"base64:..."` (dari snapshot penuh `+PDF`) di-decode aman dan melewati validasi magic bytes bila dokumen/template.
   - Invalidasi seluruh cache (`invalidate_cache`) + `broadcast_event("backup_restored")`.
   - Catat `record_audit("RESTORE_DATABASE_RESERVASI" / "RESTORE_DATABASE_MONITORING", ..., request=request, db=db)` sebelum commit.
6. **UI Drag-and-Drop di Kedua Konsol:**
   - **Dashboard Konsol (`views/reservasi/dashboard.html`, view `backup`):** Tambah panel **"Import & Pemulihan Snapshot (.json)"** dengan dropzone drag-and-drop / file picker → otomatis menjalankan `Preview Dry-Run` → menampilkan tabel statistik perubahan & daftar kolom yang dilindungi → form step-up password admin + konfirmasi `"PULIHKAN DATABASE"` → tombol **"Jalankan Pemulihan Data"** + notifikasi status.
   - **Monitoring Admin (`views/index.html` & `public/js/features/backup.js`, view `backupDb`):** Tambah dropzone serupa khusus berkas `.json.gz` → alur Preview Dry-Run → dialog konfirmasi password & frasa `"PULIHKAN DATABASE"` → Eksekusi Restore.
7. **Pendamping CLI Disaster Recovery (`scripts/restore_snapshot.py`):**
   - Memanggil `services/restore_service.py` langsung dari terminal untuk skenario pemulihan DB kosong total / snapshot > 4 MB, dengan opsi `--scope monitoring|reservasi --file <path> --dry-run` serta konfirmasi interaktif saat `is_strict_env()`.

### 6.3 Verifikasi Fase 6
- Tes hermetic baru (`tests/test_wave10_restore.py`):
  1. Non-admin & anonymous ditolak `401/403`.
  2. Password step-up salah / konfirmasi salah ditolak `403/400`.
  3. Gzip-bomb (file `.json.gz` kecil yang terdekompresi melebihi batas rasio/ukuran) ditolak `400/413` tanpa memakan RAM berlebihan.
  4. `audit_log` tetap 100% utuh (tidak ada baris audit terhapus/diubah; justru bertambah 1 baris audit `RESTORE_DATABASE_*`).
  5. `users.password_hash` tidak tertimpa `"[REDACTED]"` & user baru dari backup redacted tidak bisa login tanpa reset; `reservasi.settings` secret terenkripsi tidak tertimpa `""`; kolom `[BINARY_OMITTED]` tidak menimpa `Dokumen.isi`.
  6. Integritas transaksi: injeksi error di tengah batch memicu full rollback (data tetap kondisi pra-restore).
  7. Round-trip penuh: buat data → export snapshot → hapus baris operasional → Preview Dry-Run → Execute Restore → seluruh data pulih 100% & insert record baru setelahnya berhasil (sequence PG/SQLite sinkron).
  8. Halaman CMS `pages` yang dipulihkan tetap melewati `_clean_page_body()` (anti-XSS).

---

## Mandatory Verification Gate (WAJIB DIJALANKAN DI AKHIR EKSEKUSI)

Setelah seluruh fase yang dipilih selesai diimplementasikan di sesi eksekusi, jalankan & pastikan seluruh perintah berikut berakhir dengan **exit code `0`**:

```bash
# 1. Verifikasi file vendor tidak ter-ignore oleh Git
git check-ignore frontend_tdc_public/assets/vendor/purify.min.js; test $? -eq 1

# 2. Sintaks Python
.venv/bin/python -m py_compile main.py config/*.py controllers/*.py controllers/reservasi/*.py services/*.py services/reservasi/*.py scripts/restore_snapshot.py

# 3. Seluruh test suite backend & integrasi (hermetic)
.venv/bin/python run_all_tests.py
.venv/bin/python -m pytest -q tests/

# 4. Unit test frontend, VM inline script & E2E Playwright (5 rute + mobile 390x844 & 360x800)
node --test tests/frontend/*.test.mjs
.venv/bin/python tests/e2e/smoke_playwright.py

# 5. Air-gap intranet, zero CSS gradient, dan Impeccable UI detector
rg "https?://(cdn|fonts|cdnjs|unpkg)" views/            # WAJIB 0 hasil
rg "(linear|radial|conic)-gradient" views/ public/css/ frontend_tdc_public/assets/css/tdc_copilot.css  # WAJIB 0 hasil
impeccable detect --no-advisory public/css/
```
