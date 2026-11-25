# Plan Implementasi — Wave 12: Responsive Scaling Beranda & Multi-Viewport, Kompresi & Optimasi TTD Sertifikat HD (< 45 KB), Penamaan Laporan Ruangan Dinamis, & Resolusi URL Presensi Lokal

- **Target Repository:** `/home/dapp/Projects/Program_1` (symlink ke `/mnt/windows/Users/lenovo/Downloads/Project Magang PLN/Program 1`)
- **Basis Kode Saat Ini:** Pasca Wave 11 (`VERIFIED`), revisi Alembic `0005_wave11_presensi_sertifikat_analytics` (`18` tabel `public` + `10` tabel `reservasi`) — **Wave 12 tidak memerlukan migrasi DB baru**
- **Acuan Mutlak:** [`AGENTS.md`](./AGENTS.md), [`ENTERPRISE_SCALING_GUIDE.md`](./ENTERPRISE_SCALING_GUIDE.md) §7, dan [`.agents/rules/AGENTS.md`](./.agents/rules/AGENTS.md)
- **Arsip Plan Sebelumnya:** [`plan_wave11.md`](./plan_wave11.md), [`plan_wave10.md`](./plan_wave10.md)
- **Status:** `READY_FOR_EXECUTION` *(Eksekusi Tunggal di 1 Sesi UChat / New Chat — estimasi ~45–60 menit, rekomendasi model: **Gemini 4 Neon** atau **Gemini 4 Hydrogen**)*

---

## 0. Guardrails & Hard-Locked Core Files (`AGENTS.md`)

### 0.1. Hard-Locked Core Files (DILARANG DISENTUH DI WAVE 12)
Sesuai [`AGENTS.md`](./AGENTS.md) §2, file-file berikut berstatus **TERKUNCI MUTLAK** dan tidak perlu disentuh untuk seluruh cakupan Wave 12:
- `main.py`
- `config/settings.py`, `config/database.py`, `config/observability.py`, `config/paths.py`, `config/timeutil.py`
- `services/rbac_middleware.py`, `services/auth_service.py`, `services/crypto_service.py`, `services/audit_service.py`
- `services/state_backend.py`, `services/storage_backend.py`, `services/task_queue_backend.py`, `services/reservasi/realtime.py`, `services/ftp_catalog_service.py`
- `services/upload_security.py`, `services/export_security.py`, `services/dokumen_service.py`
- `migrations/env.py`, `migrations/versions/0001..0005*`, `.github/workflows/ci.yml`

### 0.2. Tujuh Invarian Mutlak (`AGENTS.md` §3)
1. **Zero Runtime DDL:** Dilarang `CREATE TABLE`, `ALTER TABLE`, `DROP TABLE`, atau `create_all()` di runtime. Wave 12 tidak menambah kolom DB baru.
2. **Soft-Delete & Pagination:** Pertahankan `.deleted_at.is_(None)`, pagination (`default=50, max=200`), dan query bebas N+1.
3. **RBAC Fail-Closed & Atomic Audit:** Setiap mutasi/ekspor wajib memanggil `record_audit(..., request=request, db=db)` dalam transaksi yang sama dan dilindungi RBAC eksplisit.
4. **Public QR Presensi Invariant:** **JANGAN PERNAH** memasang `Depends(get_tdc_user_optional)` pada `/presensi/{token}` atau `/api/presensi/*` (melindungi perangkat peserta yang masih memegang cookie sesi agar tidak kena `403 CSRF_VALIDATION_FAILED`).
5. **CSP Ketat & Zero Inline Handlers:** Pada `/monitoring` (`views/index.html`), `/presensi/{token}` (`views/reservasi/presensi.html`), dan `/verify/cert/{token}` (`views/verify_certificate.html`), wajib murni `script-src 'self'` (0 inline `<script>`, 0 atribut `onclick=`/`onchange=`).
6. **Air-Gap Intranet & Anti-Slop UI:** 0 URL CDN eksternal (`rg "https?://(cdn|fonts|cdnjs|unpkg)" views/` = `0`), 0 CSS gradient (`(linear|radial|conic)-gradient` = `0`), kontras WCAG AA, jaga `frontend_tdc_public/assets/images/tdc_logo.png`, dan hormati `__BASE_PATH__` / `apiUrl()` / `assetUrl()`.
7. **Stateless Storage, Upload & Export Security:** Semua biner divalidasi via `services/upload_security.py` + Pillow (`Image.MAX_IMAGE_PIXELS = 25_000_000`) dan disimpan via `DocumentStorageAdapter` / `dokumen` (0 tulis ke disk lokal). Semua ekspor `.xlsx` memakai `Workbook(write_only=True)`, `make_write_only_cell()`, `sanitize_spreadsheet_cell()`, dan `build_content_disposition()`.
8. **Larangan Keras `git add -A`:** Selalu jalankan `git add` secara eksplisit hanya untuk file yang diubah/ditambahkan di Wave 12 (jangan menyertakan file untracked lokal atau file sementara).

---

## 1. Ringkasan Cakupan Wave 12 & Peta File

| # | Poin Perbaikan | Ringkasan Perubahan | Target File |
|---|---|---|---|
| **1** | **Responsive Scaling Beranda `/` & Audit All Viewports** | Perbaiki `.hm-hero__grid`, `.hm-finder__row`, `.hm-stage__frame`, dan `.hm-cluster-grid` agar tidak pernah meluber/terpotong pada window diperkecil (`900px–1280px`) hingga HP (`360px–430px`); perluas audit Playwright ke seluruh breakpoint pada 5 rute aktif. | [`views/reservasi/index.html`](./views/reservasi/index.html), [`tests/e2e/smoke_playwright.py`](./tests/e2e/smoke_playwright.py) |
| **2** | **Optimasi Kecepatan + Kompresi HD TTD Sertifikat (`~10–45 KB`)** | Ganti loop piksel Python lambat dengan C-level Pillow (`split()` + `ImageChops.darker` + LUT 256-entry) setelah pre-downscale, kompresi adaptif paletted RGBA PNG **HD `640×280 px` target `<= 45 KB`** (`compress_level=6`), kembalikan `preview_data_url` langsung dari endpoint upload + client-side pre-downscale `<canvas>` + non-blocking refresh + `ETag` HTTP cache. | [`services/sertifikat_eksternal_service.py`](./services/sertifikat_eksternal_service.py), [`controllers/sertifikat_eksternal_controller.py`](./controllers/sertifikat_eksternal_controller.py), [`public/js/features/cert_layout_editor.js`](./public/js/features/cert_layout_editor.js), [`public/js/features/sertifikat_eksternal.js`](./public/js/features/sertifikat_eksternal.js) |
| **3** | **Nama File Laporan Manajemen Ruangan Sesuai Rentang Waktu** | Tambahkan parameter `period` & helper `_resolve_room_report_range_suffix()` agar unduhan bernama `Laporan Manajemen Ruangan TDC_30_Hari_Terakhir.xlsx`, `_90_Hari_Terakhir.xlsx`, `_Semua.xlsx`, `_Tahun_{YYYY}.xlsx`, atau `_{YYYYMMDD}_sd_{YYYYMMDD}.xlsx`. | [`controllers/reservasi/agenda_controller.py`](./controllers/reservasi/agenda_controller.py), [`views/reservasi/dashboard.html`](./views/reservasi/dashboard.html) |
| **4** | **URL Presensi Lokal (Localhost/LAN vs Vercel) + Verifikasi Fitur Presensi** | Perbaiki `get_presensi_url()` agar di mode non-strict (`development`/`test`, tanpa `PUBLIC_BASE_URL`) otomatis memakai host request lokal (`localhost`/`127.0.0.1`/IP privat LAN) alih-alih terkunci ke `APP_BASE_URL` Vercel, sambil menjaga 100% lock F-47 di `staging`/`production`; verifikasi form Internal/Eksternal, kamera selfie, & Signature Pad di Playwright mobile. | [`services/reservasi/presensi_service.py`](./services/reservasi/presensi_service.py), [`tests/e2e/smoke_playwright.py`](./tests/e2e/smoke_playwright.py) |
| **5** | **Suite Regresi Wave 12 & Verification Gate Penuh** | Tambahkan `tests/test_wave12_polish_perf.py`, daftarkan Stage #38 di `run_all_tests.py`, jalankan seluruh test suite + Playwright multi-viewport + `impeccable detect`, dan perbarui `progress.md`. | [`tests/test_wave12_polish_perf.py`](./tests/test_wave12_polish_perf.py) *(baru)*, [`run_all_tests.py`](./run_all_tests.py), [`progress.md`](./progress.md) |

---

## 2. Spesifikasi Teknis Mendalam Per Poin

### Poin 1 — Perbaikan Scaling Responsive Beranda `/` & Audit All Window Sizes + Mobile

#### A. Akar Masalah Terverifikasi di [`views/reservasi/index.html`](./views/reservasi/index.html)
1. **Quick Slot Finder meluber saat window diperkecil (`~981px–1280px`):**
   - `.hm-hero__grid` (`L1569–1576`) membagi layar menjadi `minmax(0, 0.86fr) minmax(0, 1.14fr)` sampai `max-width: 980px` (`L4112`). Pada lebar viewport `1000px–1200px`, kolom kiri hanya selebar `~380–440px`.
   - Sementara itu `.hm-finder__row` (`L1618–1623`) memaksa 4 kolom sejajar `grid-template-columns: 1.2fr 0.85fr 0.85fr auto` tanpa `minmax(0, ...)` dan tanpa breakpoint menengah (hanya berubah di `<= 980px`). Akibatnya input `Mulai (WIB)` dan `Selesai (WIB)` terjepit (teks jam terpotong) dan tombol **Cari Ruangan Tersedia** meluber keluar tepi kanan kotak `.hm-finder`.
2. **Carousel `.hm-stage__frame` memaksa lebar minimum:**
   - Pada `L1703–1711` (`min-height: 390px`) dan `L4280–4283` (`aspect-ratio: 16 / 10; min-height: 320px;`), kombinasi `aspect-ratio: 16 / 10` dengan `min-height: 320px` memaksa lebar minimum intrinsik `320 * 1.6 = 512px` di CSS Grid track, yang membuat frame gambar menekan/meluber keluar batas kartu `.hm-stage` pada layar menengah.
3. **Audit layout lain pada ukuran menengah & HP:**
   - `.hm-cluster-grid` (`L4538–4625`, `L4853`) dan navbar header perlu ikut diaudit di semua lebar agar tidak ada kartu terpotong, teks bertumpuk, atau horizontal overflow (`scrollWidth > innerWidth`).

#### B. Perubahan Konkret pada [`views/reservasi/index.html`](./views/reservasi/index.html)
1. **Container Query + Breakpoint Adaptif pada `.hm-finder` (`L1605–1650`, `L4151`, `L4175`):**
   - Pada `.hm-finder`: tambahkan `container-type: inline-size; container-name: hm-finder; min-width: 0; max-width: 100%; overflow: hidden;`.
   - Pastikan `.hm-hero__grid > div` dan `.hm-field` memiliki `min-width: 0;`, serta `.hm-field input, .hm-field select` memiliki `min-width: 0; width: 100%; box-sizing: border-box;`.
   - Ubah `.hm-finder__row` default menjadi:
     ```css
     grid-template-columns: minmax(128px, 1.25fr) minmax(84px, 0.8fr) minmax(84px, 0.8fr) auto;
     gap: 10px;
     align-items: end;
     ```
   - Tambahkan aturan `@container hm-finder (max-width: 560px)` (dan fallback `@media (max-width: 1280px)` untuk `.hm-finder__row`) agar saat ruang kartu `<= 560px`:
     - `.hm-finder__row` berubah ke 2 kolom: `grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);`
     - `.hm-finder__row > .hm-field:first-child` (`Tanggal Kegiatan`) membentang penuh (`grid-column: 1 / -1;`) atau tetap di baris 1 bersama tombol? Paling ergonomis & rapi:
       - Baris 1: `Tanggal Kegiatan` (`grid-column: 1 / -1;`)
       - Baris 2: `Mulai (WIB)` + `Selesai (WIB)` (2 kolom 50%/50% — lebar dan terbaca penuh tanpa terpotong)
       - Baris 3: tombol `Cari Ruangan Tersedia` (`grid-column: 1 / -1; width: 100%; justify-content: center;`)
   - Tambahkan aturan `@container hm-finder (max-width: 320px)` / `@media (max-width: 420px)` agar di layar sempit sekali semua field stack 1 kolom (`grid-template-columns: minmax(0, 1fr);`).
2. **Proporsi Aman `.hm-stage` & `.hm-hero__grid` (`L1699–1719`, `L4112–4284`):**
   - Pada `.hm-stage`: `min-width: 0; max-width: 100%; overflow: hidden;`.
   - Pada `.hm-stage__frame` (di `L4280–4283` dan `L1703–1711`): set `width: 100%; max-width: 100%; aspect-ratio: 16 / 10; min-height: 0;` (hapus `min-height: 390px` / `320px` yang memaksa lebar minimum > kolom). Gunakan `max-height: 440px;` agar tetap proporsional di desktop lebar.
   - Pastikan `.hm-hero__grid` (`L1569–1576` & `L4112`) turun ke 1 kolom pada `@media (max-width: 1024px)` (naikkan sedikit dari `980px` ke `1024px` jika di `1000px` ruang terasa sempit — di `981px..1024px` 1 kolom jauh lebih lega untuk hero copy + quick finder + showcase).
3. **Zero Regression Rules:**
   - Dilarang menambah `linear-gradient` / `radial-gradient` / `conic-gradient` (harus tetap `0` matches).
   - Jaga kontras WCAG AA di Light & Dark theme (`.theme--dark .hm-finder`).
   - Pastikan teks & tombol hero tidak terpotong di `360x800`, `390x844`, `430x932`, `768x1024`, `900x700`, `1024x768`, `1100x768`, `1280x800`, `1440x900`.

---

### Poin 2 — Optimasi Kecepatan Loading & Kompresi HD Tanda Tangan Digital Sertifikat (`~10–45 KB`)

#### A. Akar Masalah Terverifikasi
1. Di [`services/sertifikat_eksternal_service.py`](./services/sertifikat_eksternal_service.py) (`upload_signature_image`, `L2252–2284`):
   - **Bottleneck 1 (CPU tinggi):** `remove_white_bg` membaca seluruh piksel mentah (`rgba.getdata()`) dalam Python list comprehension **sebelum** gambar di-resize (`w > 800`). Untuk foto TTD kamera HP `4000×3000 px` (12 juta piksel), loop Python mengeksekusi 12 juta iterasi tuple Python (~1.5–4 detik per upload).
   - **Bottleneck 2 (Ukuran file bengkak & kompresi lambat):** `rgba.save(out_buf, format="PNG", optimize=True)` menyimpan 32-bit RGBA full-color dengan zlib `optimize=True` (bisa ratusan KB untuk TTD polos, dan lambat karena multiple zlib trials).
2. Di [`public/js/features/cert_layout_editor.js`](./public/js/features/cert_layout_editor.js) (`L903–945`) dan [`public/js/features/sertifikat_eksternal.js`](./public/js/features/sertifikat_eksternal.js) (`L765–786`):
   - Setelah `POST` upload sukses, frontend selalu melakukan `GET /api/sertifikat-eksternal/signature/{sigId}/image?t=${Date.now()}` (round-trip jaringan ke-2 yang selalu cache-busted) dan di Studio Canvas memblokir UI dengan `await onSaved()` sebelum menandai selesai.

#### B. Target Teknis & Desain Kompresi HD
- **Target ukuran file TTD di DB/Storage:** **10–45 KB** (`TARGET_SIGNATURE_MAX_BYTES = 45 * 1024`, hard ceiling pasca-kompresi `<= 55 KB` untuk gambar sangat kompleks).
- **Kualitas visual HD pada sertifikat A4:** Ukuran kanvas TTD pada sertifikat A4 (`841.92 × 595.32 pt`) umumnya ~`120–160 pt × 55–75 pt` (~`1.7–2.2 inch`). Dimensi output **`max 640 × 280 px`** menghasilkan **~290–375 DPI efektif** saat dicetak ke PDF — sangat tajam (*crisp/HD*) tanpa pikselasi, sekaligus hemat penyimpanan hingga 85–95% dibanding RGBA mentah.
- **Waktu pemrosesan backend:** `< 50 ms` untuk foto HP hingga 12 MP.

#### C. Perubahan Konkret Backend ([`services/sertifikat_eksternal_service.py`](./services/sertifikat_eksternal_service.py))
1. **Tambahkan konstanta baru di dekat `MAX_SIGNATURE_UPLOAD_BYTES` (`L90`):**
   - `TARGET_SIGNATURE_MAX_BYTES = 45 * 1024` (45 KB)
   - `SIGNATURE_MAX_DIM = (640, 280)` (HD ~300+ DPI pada slot TTD sertifikat A4)
2. **Buat helper C-level `_process_and_compress_signature(raw_bytes: bytes, remove_white_bg: bool = True) -> Tuple[bytes, int, int]`:**
   - Validasi awal tetap lewat `validate_image_magic_and_decode(raw_bytes, allowed_mimes=("image/png", "image/jpeg", "image/webp"), max_bytes=MAX_SIGNATURE_UPLOAD_BYTES)`.
   - **Pre-downscale cepat (C-level):** Buka via `Image.open(io.BytesIO(raw_bytes))`. Terapkan `ImageOps.exif_transpose(src_im)` bila ada orientasi EXIF kamera HP! Jika `max(src_im.size) > 1000`, panggil `src_im.thumbnail((1000, 1000), Image.Resampling.BILINEAR)` sebelum `convert("RGBA")`. Simpan salinan `orig_rgba = rgba.copy()`.
   - **Hapus latar putih bebas loop Python (C-level `ImageChops` + `point()` LUT):**
     - Jika `remove_white_bg`:
       - `r, g, b, a = rgba.split()`
       - `min_rgb = ImageChops.darker(ImageChops.darker(r, g), b)` (menilai seberapa dekat piksel ke putih murni; tinta biru/hitam/merah tetap dipertahankan penuh).
       - Gunakan precomputed module-level LUT 256-entry `_WHITE_BG_ALPHA_LUT`:
         - `v >= 238` → `0` (transparan penuh)
         - `v <= 205` → `255` (solid penuh, tinta tetap pekat HD)
         - `206 <= v <= 237` → ramp linear anti-aliased `int(round((238 - v) * 255 / 33))` agar tepi goresan pena halus dan bebas halo putih!
       - `new_alpha = ImageChops.darker(a, min_rgb.point(_WHITE_BG_ALPHA_LUT))`
       - `rgba.putalpha(new_alpha)`
   - **Auto-crop + padding + resize HD `LANCZOS`:**
     - `bbox = rgba.getbbox()`; jika `None`, fallback ke `rgba = orig_rgba; bbox = rgba.getbbox()`.
     - Crop `bbox`, tambah padding transparan `6 px`.
     - Resize proporsional (hanya mengecilkan, tidak pernah memperbesar gambar kecil) dengan `rgba.thumbnail(SIGNATURE_MAX_DIM, Image.Resampling.LANCZOS)` bila melebihi `640×280`.
   - **Kompresi HD adaptif ke `<= 45 KB` (`_encode_compact_hd_signature_png`):**
     - Coba quantize paletted RGBA dengan transparansi alpha terjaga: `q = rgba.quantize(colors=64, method=Image.Quantize.FASTOCTREE, dither=Image.Dither.NONE)` → simpan ke `io.BytesIO` dengan `format="PNG", compress_level=6` (tanpa `optimize=True`, karena `compress_level=6` jauh lebih cepat).
     - Jika `len(png_bytes) > TARGET_SIGNATURE_MAX_BYTES`: ulangi `rgba.quantize(colors=32, method=Image.Quantize.FASTOCTREE, dither=Image.Dither.NONE)` + `compress_level=9`.
     - Jika masih `> TARGET_SIGNATURE_MAX_BYTES`: perkecil proporsional ke `(480, 220)` via `LANCZOS` lalu `quantize(colors=32)` + `compress_level=9`.
     - Verifikasi kompatibilitas: semua hasil adalah PNG paletted RGBA valid (`PIL.Image.open` & PyMuPDF `insert_image(stream=png_bytes)` bekerja penuh dengan transparansi alpha).
3. **Update return payload `upload_signature_image()` (`L2322–2329`) & `attach_signature_to_template()` (`L2403–2405`):**
   - Di `upload_signature_image()`: kembalikan tambahan `"preview_data_url": f"data:image/png;base64,{base64.b64encode(png_bytes).decode('ascii')}"` (karena `png_bytes` hanya 10–45 KB, base64 inline langsung menghilangkan 1 round-trip HTTP preview!).
   - Di `attach_signature_to_template()`: bila `raw_bytes` diberikan, ikut sertakan `"id_dokumen_ttd": sig_id`, `"width"`, `"height"`, `"ukuran_bytes"`, dan `"preview_data_url"` di dict response agar Studio Canvas bisa langsung merender tanpa fetch ulang.

#### D. Perubahan Konkret Controller ([`controllers/sertifikat_eksternal_controller.py`](./controllers/sertifikat_eksternal_controller.py))
- Pada `GET /api/sertifikat-eksternal/signature/{id_dokumen_ttd}/image` (`L373–391`):
  - Ambil juga `sha256` (atau hitung `hashlib.sha256(raw_bytes).hexdigest()[:16]` bila `raw_bytes` ada) untuk menyusun header `ETag: f'"sig-{id_dokumen_ttd}-{digest}"'`.
  - Terima `request: Request`; jika `request.headers.get("if-none-match") == etag`, kembalikan `Response(status_code=304, headers={"ETag": etag, "Cache-Control": "private, max-age=3600"})`.
  - Ganti `Cache-Control` response non-presigned dari `private, no-store` menjadi `private, max-age=3600` + `ETag`.

#### E. Perubahan Konkret Frontend ([`public/js/features/cert_layout_editor.js`](./public/js/features/cert_layout_editor.js) & [`public/js/features/sertifikat_eksternal.js`](./public/js/features/sertifikat_eksternal.js))
1. **Pre-downscale client-side sebelum upload (opsional cepat di browser):**
   - Buat helper bersama (atau di masing-masing modul karena ES module terpisah; bisa export ringan dari `cert_layout_math.js` atau helper kecil di kedua file — *hindari duplikasi*: export `downscaleSignatureFileIfNeeded(file)` di `cert_layout_editor.js` / `utils/image_compress.js` baru atau `sertifikat_eksternal.js`). Paling bersih: tambahkan `downscaleSignatureFile(file, maxDim = 1000)` di `public/js/features/cert_layout_math.js` (sudah di-import oleh `cert_layout_editor.js` dan bisa di-import oleh `sertifikat_eksternal.js`; pure browser guard `typeof document === 'undefined'` agar unit test Node.js `tests/frontend/cert_layout_editor.test.mjs` tetap 100% lulus!).
   - Jika `file.size > 120 * 1024` (120 KB), gambar di-decode lewat `createImageBitmap` / `Image`, digambar ke `<canvas>` maksimal `1000px`, lalu `canvas.toBlob(..., 'image/png')` — memperkecil payload jaringan dari MB ke puluhan KB sebelum dikirim ke server. Jika gagal (mis. environment uji), fallback aman ke `file` asli.
2. **Render instan dari `preview_data_url` (0 round-trip tambahan):**
   - Di `cert_layout_editor.js` (`L922–944`):
     - Gunakan `res?.data?.preview_data_url` langsung untuk menampilkan TTD di kanvas (`st.sigBlobUrl = previewDataUrl`, hanya `revokeObjectURL` jika URL lama diawali `blob:`). Jika `preview_data_url` tidak ada (fallback), baru panggil `loadSignatureBlob(newSigId)`.
     - Panggil `Promise.resolve(onSaved()).catch(() => {})` secara non-blocking agar dialog & kanvas responsif seketika, dan hanya muat `loadPdfPreview()` jika `st.mode === 'pdf'`.
     - Pada `loadSignatureBlob(sigId)` (`L910`): gunakan `/api/sertifikat-eksternal/signature/${Number(sigId)}/image` (tanpa `?t=${Date.now()}`) agar cache `ETag`/`max-age` bekerja saat membuka kembali editor untuk `sigId` yang sama.
   - Di `sertifikat_eksternal.js` (`L765–786` & `L982`):
     - Gunakan `info.preview_data_url` langsung untuk `_setSigContextState(...)` tanpa `await api.blob(...)` kedua, dan tampilkan info ringkas ukuran KB (`${(Number(info.ukuran_bytes || 0) / 1024).toFixed(1)} KB`).
     - Hapus `?t=${Date.now()}` pada `L982`.

---

### Poin 3 — Nama File Unduhan Laporan Manajemen Ruangan Sesuai Rentang Waktu

#### A. Kondisi Saat Ini
- Di [`views/reservasi/dashboard.html`](./views/reservasi/dashboard.html) (`L10190–10210`): `exportRoomManagementExcel()` memanggil `GET /api/reservasi/rooms/export-excel` dengan `params = { ...this.getAnalyticsDateParams() }` (berisi `start_date`/`end_date` untuk `30d`/`90d`/`year`, atau kosong untuk `all`), tetapi belum mengirim parameter `period`.
- Di [`controllers/reservasi/agenda_controller.py`](./controllers/reservasi/agenda_controller.py) (`L1881`): nama file dikunci ke `Laporan_Manajemen_Ruangan_TDC_{timestamp}.xlsx`.

#### B. Perubahan Konkret
1. **Backend ([`controllers/reservasi/agenda_controller.py`](./controllers/reservasi/agenda_controller.py)):**
   - Tambahkan helper murni:
     ```python
     def _resolve_room_report_range_suffix(
         period: Optional[str] = None,
         start_date: Optional[str] = None,
         end_date: Optional[str] = None,
     ) -> str:
     ```
     dengan aturan deterministik:
     - Normalisasi `p = (period or "").strip().lower()`.
     - Jika `p == "30d"`: return `"30_Hari_Terakhir"`.
     - Jika `p == "90d"`: return `"90_Hari_Terakhir"`.
     - Jika `p == "all"` atau (`not p and not start_date and not end_date`): return `"Semua"`.
     - Jika `p == "year"`: jika `start_date` diawali 4 digit tahun `YYYY`, return `f"Tahun_{start_date[:4]}"`, selain itu `"Tahun_Ini"`.
     - Jika `start_date` dan `end_date` valid (`YYYY-MM-DD`) dan `p` kosong (mis. caller memanggil langsung dengan tanggal tanpa `period`): hitung selisih hari `(d_end - d_start).days`:
       - `28 <= diff <= 30` dan `d_end == today_wib()` → `"30_Hari_Terakhir"`
       - `88 <= diff <= 90` dan `d_end == today_wib()` → `"90_Hari_Terakhir"`
       - selain itu → `f"{d_start.strftime('%Y%m%d')}_sd_{d_end.strftime('%Y%m%d')}"`.
     - Jika hanya `start_date` atau hanya `end_date`: return `f"Mulai_{s}"` / `f"Sampai_{e}"` (dibersihkan hanya `[A-Za-z0-9_-]`).
   - Pada `export_rooms_excel` (`GET /api/reservasi/rooms/export-excel`, `L1846–1882`):
     - Tambahkan parameter `period: Optional[str] = Query(None, description="Preset rentang waktu: 30d, 90d, year, all")`.
     - Bentuk `range_suffix = _resolve_room_report_range_suffix(period=period, start_date=start_date, end_date=end_date)`.
     - Bentuk `filename = f"Laporan Manajemen Ruangan TDC_{range_suffix}.xlsx"`.
     - Kembalikan `_stream_workbook_response(wb, filename)` (memakai `build_content_disposition(filename)` yang otomatis memberi fallback ASCII + `filename*=UTF-8''Laporan%20Manajemen%20Ruangan%20TDC_30_Hari_Terakhir.xlsx`).
   - *(Opsional selaras)* Terapkan `period` & pola yang sama di `GET /api/excel/exporttoexcel` bila diinginkan, **tanpa menyentuh** signature/kolom `_build_excel_workbook` maupun `_build_room_management_excel_workbook` agar `tests/test_wave5_perf_upload_export.py` & `tests/test_wave11_t1_dashboard_analytics.py` tetap 100% lulus.
2. **Frontend ([`views/reservasi/dashboard.html`](./views/reservasi/dashboard.html), `L10190–10210`):**
   - Di `exportRoomManagementExcel()`: set `params.period = this.analyticsPeriod || 'all';`.
   - `_triggerBlobDownload()` (`L10821–10831`) sudah memprioritaskan `filename*=UTF-8''...` sehingga nama file dengan spasi `Laporan Manajemen Ruangan TDC_30_Hari_Terakhir.xlsx` akan tersimpan persis seperti yang diinginkan user! Perbarui pula fallback string di `L10203` agar dinamis sesuai `analyticsPeriod` (`'Laporan Manajemen Ruangan TDC_' + suffix + '.xlsx'`).

---

### Poin 4 — Resolusi URL Presensi Lokal (Localhost/LAN vs Vercel) + Audit Fitur Presensi

#### A. Akar Masalah Terverifikasi
- Di `.env` lokal (`L20`), tertulis `APP_BASE_URL=https://pln-nps-monitoring-tdc.vercel.app`.
- Di [`services/reservasi/presensi_service.py`](./services/reservasi/presensi_service.py) (`get_presensi_url`, `L100–112`), fungsi langsung membaca `os.getenv("PUBLIC_BASE_URL") or os.getenv("APP_BASE_URL")` **sebelum** mengecek `is_strict_env()` atau host request lokal (`base_url`). Akibatnya saat tes di localhost (`http://127.0.0.1:8490`), tombol "Buka Form Presensi", QR Code, dan salin link tetap mengarah ke `https://pln-nps-monitoring-tdc.vercel.app/presensi/...` sehingga perubahan fitur presensi terbaru belum bisa diuji di lokal.

#### B. Perubahan Konkret ([`services/reservasi/presensi_service.py`](./services/reservasi/presensi_service.py))
Perbarui `get_presensi_url(token: str, base_url: Optional[str] = None) -> str` dengan aturan prioritas yang tetap mematuhi 100% keamanan F-47 (`tests/test_wave2_hardening.py` L644–647):
1. Helper kecil `_is_local_or_private_origin(url: str) -> bool`:
   - Parse `url` lewat `urllib.parse.urlparse`. Harus skema `http`/`https` dengan `hostname` valid.
   - Return `True` jika `hostname.lower() in {"localhost", "127.0.0.1", "::1", "0.0.0.0"}` atau `hostname.lower().endswith(".local")`, atau jika `ipaddress.ip_address(hostname).is_private or ipaddress.ip_address(hostname).is_loopback` (agar testing dari HP di jaringan Wi-Fi LAN `http://192.168.x.x:8490` juga otomatis menghasilkan QR/link LAN yang bisa discan langsung oleh HP!).
2. Urutan resolusi `get_presensi_url(token, base_url=None)`:
   - `public_env = (os.getenv("PUBLIC_BASE_URL") or "").strip().rstrip("/")`
   - `app_env = (os.getenv("APP_BASE_URL") or "").strip().rstrip("/")`
   - `req_url = (base_url or "").strip().rstrip("/")`
   - **Rule 1 (`PUBLIC_BASE_URL` eksplisit):** Jika `public_env.startswith(("http://", "https://"))`, gunakan `public_env` (menjaga test `test_wave2_hardening.py` & override admin eksplisit).
   - **Rule 2 (Strict env `staging`/`production`):** Jika `is_strict_env()`, gunakan `app_env` (jika valid `http/https`), else `settings.public_base_url`, else `req_url` — mencegah Host header spoofing 100%.
   - **Rule 3 (Non-strict env `development`/`test`):**
     - Jika `req_url.startswith(("http://", "https://"))` dan `_is_local_or_private_origin(req_url)` bernilai `True`: gunakan `req_url`! *(Sehingga tes dari `127.0.0.1:8490`, `localhost:8490`, atau `192.168.x.x:8490` langsung menghasilkan link presensi lokal yang bisa dibuka & dites).*
     - Jika tidak, fallback ke `app_env` (bila valid) → `req_url` (bila valid) → `settings.public_base_url` → `"http://127.0.0.1:8000"`.

#### C. Audit & Verifikasi Fitur Presensi Eksisting (Tanpa Mengubah Struktur DB)
Saat menjalankan verifikasi E2E Wave 12, **WAJIB** memverifikasi langsung melalui halaman `/presensi/{token}` di localhost bahwa seluruh fitur permintaan user bekerja mulus:
1. **Versi Internal vs Eksternal (`views/reservasi/presensi.html` L989–1095 & `presensi.js`):**
   - Internal menampilkan `NID Pegawai`, `Unit / Divisi`, `Jabatan` + checkbox tamu eksternal `#isEksternal`.
   - Eksternal (agenda `EKSTERNAL` atau saat `#isEksternal` dicentang) menampilkan `Asal Instansi / Perusahaan` dan menyembunyikan field internal.
   - *Catatan label untuk laporan akhir:* Di Wave 11 kolom DB yang dibuat adalah `unit_kerja` (`Unit / Divisi`), `jabatan` (`Jabatan`), dan `asal_instansi` (`Asal Instansi / Perusahaan`). Pastikan laporkan secara transparan ke user bahwa `Unit / Divisi` + `Jabatan` vs `Asal Instansi` sudah dipisah, dan apabila user menginginkan kolom input `Bidang` terpisah lagi dari `Unit` sebagai 2 kolom DB berbeda, hal itu bisa ditambahkan di wave berikutnya via Alembic `0006`.
2. **Kamera Selfie Langsung + Galeri (`presensi.html` L1147–1201):**
   - Tombol **Buka Kamera Langsung (Selfie)** (`#fotoCameraBtn`) memanggil `navigator.mediaDevices.getUserMedia` dalam `<dialog id="cameraModal">` dengan fallback otomatis ke `<input id="fotoCameraInput" accept="image/*" capture="user">`.
   - Tombol **Pilih dari Galeri / Folder** (`#fotoTriggerBtn`) membuka `<input id="fotoInput" accept="image/*">`.
3. **Tanda Tangan Digital di Layar HP (`presensi.html` L1167–1182):**
   - `<canvas id="signatureCanvas">` dengan Pointer Events (`touch-action: none`) + tombol **Ulangi / Bersihkan** (`#signatureClearBtn`).

---

## 3. Rencana Pengujian Baru & Perluasan E2E

### 3.1. File Test Baru: [`tests/test_wave12_polish_perf.py`](./tests/test_wave12_polish_perf.py)
Daftarkan sebagai **Stage #38** di [`run_all_tests.py`](./run_all_tests.py) (menggunakan `tests/_isolated_env.py` hermetic SQLite):
1. **Kompresi & Kecepatan TTD Sertifikat:**
   - Buat gambar uji sintetik resolusi besar (mis. `2400×1200 px` PNG/JPEG latar putih dengan goresan tinta gelap).
   - Uji `POST /api/sertifikat-eksternal/upload-signature` (dan `POST /api/sertifikat-eksternal/template-desain/{id}/signature`):
     - `ukuran_bytes <= 45 * 1024` (puluhan KB, bukan ratusan KB).
     - Dimensi hasil `width <= 640`, `height <= 280`, memiliki transparansi alpha (pixel sudut transparan saat `remove_white_bg=True`), valid dibuka `PIL.Image.open()`, dan berhasil dirender ke PDF oleh `generate_certificate_pdf` (PyMuPDF).
     - Response JSON menyertakan `preview_data_url` diawali `"data:image/png;base64,"`.
   - Uji `GET /api/sertifikat-eksternal/signature/{id}/image`: mengembalikan `ETag` & `Cache-Control: private, max-age=3600`, dan request ulang dengan header `If-None-Match` mengembalikan HTTP `304`.
2. **Penamaan File Unduhan Laporan Ruangan:**
   - Uji `GET /api/reservasi/rooms/export-excel?period=30d` → `Content-Disposition` memuat `Laporan Manajemen Ruangan TDC_30_Hari_Terakhir.xlsx`.
   - Uji `?period=90d` → memuat `Laporan Manajemen Ruangan TDC_90_Hari_Terakhir.xlsx`.
   - Uji `?period=all` (dan tanpa parameter) → memuat `Laporan Manajemen Ruangan TDC_Semua.xlsx`.
   - Uji `?period=year&start_date=2026-01-01&end_date=2026-12-31` → memuat `Laporan Manajemen Ruangan TDC_Tahun_2026.xlsx`.
   - Uji rentang tanggal kustom (`?start_date=2026-06-01&end_date=2026-06-15`) → memuat `Laporan Manajemen Ruangan TDC_20260601_sd_20260615.xlsx`.
   - Pastikan workbook hasil unduhan tetap valid 3-sheet (`Ringkasan Eksekutif`, `Kinerja Ruangan`, `Detail Reservasi`).
3. **Resolusi URL Presensi Lokal vs Strict Production:**
   - Saat `APP_ENV=test` (non-strict), `PUBLIC_BASE_URL` kosong, `APP_BASE_URL=https://pln-nps-monitoring-tdc.vercel.app`, dan `base_url="http://127.0.0.1:8490"` (serta `"http://192.168.1.25:8490"`): `get_presensi_url("tok123", base_url=...)` **wajib** mengembalikan `http://127.0.0.1:8490/presensi/tok123` (dan `http://192.168.1.25:8490/presensi/tok123`).
   - Saat `APP_ENV=production` (strict) + `APP_BASE_URL=https://pln-nps-monitoring-tdc.vercel.app` dan `base_url="http://127.0.0.1:8490"` (atau host spoof): **wajib** mengembalikan `https://pln-nps-monitoring-tdc.vercel.app/presensi/tok123` (F-47 tetap terkunci).
   - Saat `PUBLIC_BASE_URL=https://tdc.pln-nps.co.id`: selalu menang atas `base_url` lokal sekalipun.
4. **Cek Struktur CSS Responsive Beranda:**
   - Assert di `views/reservasi/index.html` bahwa `.hm-finder` memiliki `container-type: inline-size` / `@container hm-finder`, dan `.hm-stage__frame` tidak lagi mengunci `min-height: 390px` atau `min-height: 320px`.

### 3.2. Perluasan E2E Playwright ([`tests/e2e/smoke_playwright.py`](./tests/e2e/smoke_playwright.py))
- Perluas cek beranda `/` dari hanya `1440x900` + mobile ke matriks ukuran layar lengkap:
  - `(1440, 900)`, `(1280, 800)`, `(1100, 768)`, `(1024, 768)`, `(900, 700)`, `(768, 1024)`, `(430, 932)`, `(390, 844)`, `(360, 800)`.
- Pada **setiap** viewport di `/`:
  1. `document.documentElement.scrollWidth <= window.innerWidth + 1` (0 horizontal overflow).
  2. Asersi bounding-box containment (`getBoundingClientRect()`):
     - Tombol `Cari Ruangan Tersedia` (`button` di `.hm-finder__row`) memiliki `btn.right <= finder.right + 1` dan `btn.left >= finder.left - 1`.
     - Input `#hmFinderStart` & `#hmFinderEnd` memiliki `width >= 60` dan `right <= finder.right + 1`.
     - `.hm-stage__frame` memiliki `frame.right <= stage.right + 1`.
- Pada `/presensi/{token}` di mobile (`390x844` & `360x800`):
  - Pastikan form internal menampilkan `#nidInput`, `#unitKerjaInput`, `#jabatanInput`, tombol `#fotoCameraBtn`, `#fotoTriggerBtn`, dan `#signatureCanvas` dengan bounding-box di dalam viewport.
  - Uji centang `#isEksternal` → `#asalInstansiGroup` tampil (`visible`) dan `#internalFieldsGroup` tersembunyi.
- Cek pula semua viewport menengah (`900x700`, `768x1024`) untuk `/monitoring`, `/dashboard`, dan `/verify/cert/{token}` agar dipastikan bebas horizontal overflow.

---

## 4. Mandatory Verification Gate (`AGENTS.md` §5)

Setelah seluruh edit selesai, jalankan berurutan hingga **semuanya exit code `0`**:

```bash
# 1. Syntax check Python
.venv/bin/python -m py_compile main.py config/*.py controllers/*.py controllers/reservasi/*.py services/*.py services/reservasi/*.py

# 2. Full test suite (Stage #1..#38)
.venv/bin/python run_all_tests.py

# 3. Pytest penuh
.venv/bin/python -m pytest -q tests/

# 4. Frontend JS unit tests + check ES modules
node --test tests/frontend/*.test.mjs
node --check public/js/features/cert_layout_editor.js public/js/features/sertifikat_eksternal.js public/js/features/cert_layout_math.js

# 5. Live Playwright E2E multi-viewport (server SQLite terisolasi di port :8495)
.venv/bin/python tests/e2e/smoke_playwright.py --port 8495

# 6. Air-Gap CDN, Zero-Gradient & Impeccable UI Detector
rg "https?://(cdn|fonts|cdnjs|unpkg)" views/
rg "(linear|radial|conic)-gradient" views/ public/css/ frontend_tdc_public/assets/css/tdc_copilot.css
impeccable detect --no-advisory public/css/
```

Setelah seluruh gate lulus `0`:
- Perbarui [`progress.md`](./progress.md) dengan ringkasan Wave 12, bukti angka verifikasi aktual (ukuran KB TTD hasil kompresi, jumlah viewport Playwright, jumlah stage `run_all_tests.py`, hasil `pytest`), serta catatan status `git status --short`.
- Jangan menjalankan `git push` atau mengubah branch remote kecuali diperintahkan user.

---

## 5. Prompt Siap Copy untuk Menjalankan Wave 12 di UChat

Salin dan tempel prompt di bawah ini di **New Chat / UChat** (model rekomendasi: **Gemini 4 Neon** atau **Gemini 4 Hydrogen**):

```text
Baca AGENTS.md, progress.md, dan plan.md secara menyeluruh, lalu langsung eksekusi seluruh Wave 12 di plan.md sampai tuntas dan lolos semua Mandatory Verification Gate.

Pastikan hal berikut terpenuhi:
1. Ikuti seluruh Hard-Locked Core Files dan Invarian Mutlak di AGENTS.md (0 perubahan pada main.py/config/migrations/rbac/upload_security/export_security, 0 CDN, 0 CSS gradient, CSP murni tanpa inline handler).
2. Implementasikan semua 4 poin di plan.md §2 secara persis:
   - Poin 1: Perbaiki responsive scaling Quick Slot Finder (.hm-finder__row), .hm-stage__frame, dan breakpoint hero di views/reservasi/index.html, serta audit seluruh viewport (1440px hingga 360px) pada 5 rute aktif.
   - Poin 2: Optimasi kecepatan proses upload TTD sertifikat (pre-downscale + C-level Pillow alpha LUT + non-blocking UI + ETag + preview_data_url instan + client-side canvas downscale) dan kompresi HD PNG paletted RGBA agar ukuran file hanya puluhan KB (<= 45 KB) dengan kualitas tetap tajam.
   - Poin 3: Perbarui nama file unduhan Laporan Manajemen Ruangan menjadi Laporan Manajemen Ruangan TDC_{rentang_waktu}.xlsx (30_Hari_Terakhir, 90_Hari_Terakhir, Semua, Tahun_YYYY, atau rentang kustom).
   - Poin 4: Perbaiki get_presensi_url() agar mode lokal/non-strict otomatis memakai host request localhost/127.0.0.1/LAN (bukan Vercel) sambil mempertahankan proteksi F-47 di staging/production, dan verifikasi alur Internal/Eksternal, kamera selfie, & signature pad presensi di Playwright.
3. Buat tests/test_wave12_polish_perf.py, daftarkan ke run_all_tests.py, perluas matriks multi-viewport & containment check di tests/e2e/smoke_playwright.py, jalankan seluruh Mandatory Verification Gate di plan.md §4 hingga exit code 0, lalu perbarui progress.md.
```
