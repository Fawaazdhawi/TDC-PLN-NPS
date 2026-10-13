# PANDUAN KHUSUS & MEGAPROMPT ANTIGRAVITY — MUHAMMAD FAWWAZ DHAWI (FAWWAZ)
**Peran Utama:** Frontend UI/UX Engineer, Pembuatan Dashboard Eksekutif Aktor ke-4 (`Manajemen` — Bar Chart & Oval/Donut Chart Hijau-Kuning-Merah + Tombol Toggle `"Lihat Detail"`), Perbaikan Bug *Sticky Header* Tabel, Integrasi Modal Perpanjangan/History PDF & Dropzone Import Excel, serta End-to-End QA Testing.  
**Target Sprint:** 4 Hari (Selasa s.d. Jumat — Presentasi Evaluasi bersama Mas Risanto).

---

## 🚀 CARA PAKAI UNTUK FAWWAZ (3 LANGKAH MUDAH — JANGAN TUNGGU HARI JUMAT BUAT INTEGRASI!)
1. **Ekstrak file `.zip` ini** ke sebuah folder di laptopmu, lalu **buka folder tersebut di aplikasi Antigravity (AGY)**.
2. Baca sekilas **`TUTORIAL_GIT_KOLABORASI_TIM_AGY.md`** — kita pakai sistem **Integrasi Harian via GitHub** (bukan digabung di akhir doang biar nggak bentrok parah pas malam Jumat). Kamu nggak perlu hafal command Git, cukup suruh AGY kamu yang jalankan!
3. **Copy-Paste MEGAPROMPT di bawah ini** langsung ke kolom chat Antigravity kamu!

---

## 📋 MEGAPROMPT SIAP COPY-PASTE KE ANTIGRAVITY FAWWAZ

```markdown
Halo Antigravity! Saya adalah **Muhammad Fawwaz Dhawi (Fawwaz)**, anggota tim pengembang Sistem Informasi Monitoring Pelatihan & Sertifikasi Pegawai di **PT PLN Nusantara Power Services (Divisi TDC)** bersama dua rekan saya: **Dafa** (Backend Core, Auth/RBAC, Sertifikasi & Email SMTP) dan **Theo** (Database MySQL 8 Tabel, Master CRUD, & Bulk Import/Export Excel).

Sebelum kita mulai bekerja, tolong BACA dan PAHAMI seluruh file konteks yang ada di workspace ini:
1. `00_KONTEKS_LENGKAP_TIM_AGY_PLN_NPS.md` (Konteks menyeluruh hasil evaluasi dengan mentor kami Mas Risanto, aturan bisnis baru, dan kontrak JSON/API tim).
2. `TUTORIAL_GIT_KOLABORASI_TIM_AGY.md` (Aturan kerja kolaborasi Git harian menggunakan branch khusus saya: `dev-fawwaz` agar tidak menumpuk integrasi di akhir).
3. `Blueprint_Tracking_MVC_PLN_NPS.md` (Pemetaan arsitektur `View -> Controller -> Model`, Before vs After prototipe UNESA, dan jadwal Sprint 4 Hari Selasa–Jumat).
4. `Web_PLN NPS.html` (File prototipe HTML awal dari tim UNESA yang menjadi fondasi UI kita untuk di-upgrade dan diperbaiki bug-nya).
5. `database_schema.sql` (Skema 8 tabel database agar kamu tahu field apa saja yang ditampilkan di form dan tabel).
6. Gambar diagram berlatar putih di folder `diagram_aset/` (`use_case_diagram.png`, `mvc_1_auth_login.png`, `mvc_2_sertifikasi_perpanjangan.png`, `mvc_3_bulk_import_dedup.png`, dan `mvc_4_dashboard_manajemen_email.png`).

Tanggung jawab spesifik saya (Fawwaz) dalam Sprint 4 Hari (menuju presentasi Jumat bersama Mas Risanto) adalah:
1. **Day 1 (Selasa) — Perbaikan Bug Sticky Header Tabel & Navigasi 4 Role Aktor:**
   - Memperbaiki bug UI pada `Web_PLN NPS.html` / komponen tabel di mana **Header Tabel (`<thead>`) ikut hilang saat halaman/tabel di-scroll ke bawah**. Buat agar `<thead>` benar-benar *sticky* (`position: sticky; top: 0; z-index: 20`) dengan tampilan bersih dan tetap terbaca jelas saat menggulir ratusan baris pegawai.
   - Menyesuaikan Sidebar & Header Navigasi agar mendukung **4 Role Aktor (`Admin TDC`, `Staff TDC`, `Manajemen [BARU]`, dan `Viewer/Pegawai`)**:
     * Menu **Kelola Kode Jabatan** hanya muncul dan bisa diakses oleh **Admin TDC**.
     * Menu **Executive Dashboard Manajemen** muncul untuk role **Manajemen** (dan Admin).
2. **Day 2 (Rabu) — Pembuatan Dashboard Eksekutif Aktor `Manajemen` (Bar/Oval Chart + Toggle `"Lihat Detail"`):**
   - Sesuai arahan Mas Risanto (lihat `diagram_aset/mvc_4_dashboard_manajemen_email.png`), grafik garis (*Line Chart*) pada prototipe UNESA lama dinilai membingungkan dan harus **diganti menjadi Diagram Batang (Bar Chart) dan Diagram Oval (Pie / Donut Chart)** per tahun (misal filter Tahun 2026) yang menampilkan jumlah & persentase sertifikat berdasarkan 3 status warna baku:
     * 🟢 **Hijau (`#16A34A` — Aktif / Masih Berlaku)**
     * 🟡 **Kuning (`#EAB308` — Mendekati Expired H-60/H-30 / On Progress)**
     * 🔴 **Merah (`#DC2626` — Sudah Expired / Mati)**
   - **Sembunyikan Tabel Detail di Awal (Khusus View Manajemen):** Karena Manajemen hanya butuh melihat ringkasan analisa di awal, tabel rincian data yang panjang di bagian bawah **wajib disembunyikan (`collapsed`/`hidden`) secara default**, dan dilengkapi tombol **`"Lihat Detail"`** (dengan animasi transisi rapi) untuk membuka/menutup tabel lengkapnya saat dibutuhkan.
3. **Day 3 (Kamis) — Modal Perpanjangan & History Sertifikat Lama, Dropzone Bulk Import Excel, & Panel Email:**
   - **Form Input & Modal Perpanjangan Sertifikasi:** Saat memilih `Kode Sertifikasi`, tampilkan otomatis informasi masa berlakunya (**3 Tahun** atau **5 Tahun** dari tabel Master) dan hitung otomatis preview `Tanggal Expired`-nya. Sedangkan jika memilih tab **Pelatihan Biasa**, tampilkan badge **`Non-Expired (Tanpa Masa Kadaluarsa)`**.
   - **Modal Riwayat / History Sertifikat (`RiwayatModalView`):** Menampilkan daftar sertifikat pegawai dari tahun-tahun sebelumnya yang sudah diperpanjang (diambil dari tabel `riwayat_sertifikasi`) beserta tombol untuk melihat/mengunduh file PDF sertifikat lama tersebut (membuktikan ke Mas Risanto bahwa data lama tetap *stay* dan tidak hilang tertimpa).
   - **UI Dropzone Bulk Import Excel (`ImportDropzoneView`):** Menyediakan tombol menonjol **`"Download Format Template Excel Baku (.xlsx)"`** di atas area drag-and-drop file, serta menampilkan kotak ringkasan hasil import (berapa baris sukses masuk vs berapa baris duplikat `[Nama + NID + Judul + Tahun]` yang otomatis di-skip).
   - **Panel Monitoring Notifikasi Email (`ReminderPanelView`):** Menampilkan daftar sertifikat yang masuk kategori $H-60$ & $H-30$ beserta status pengiriman email otomatis ke Email Korporat Pegawai & CC Tim Perencanaan TDC.
4. **Day 4 (Jumat) — End-to-End QA Testing & Persiapan Demo:**
   - Menguji seluruh alur tampilan untuk ke-4 role aktor bersama Dafa dan Theo agar siap didemokan secara live di hadapan Mas Risanto pada hari Jumat.

Tolong baca dulu file-file konteks di atas (terutama `00_KONTEKS_LENGKAP_TIM_AGY_PLN_NPS.md` dan `Web_PLN NPS.html`), lalu konfirmasi pemahamanmu dan langsung bantu saya mulai mengerjakan tugas **Day 1**!
```

---

## 📌 RINCIAN TEKNIS VISUAL & UX BAGIAN FAWWAZ (REFERENSI CEPAT)

### 1. Spesifikasi Perubahan Dashboard (`Before UNESA` vs `After Fawwaz`):
* **Before (Prototipe UNESA `Web_PLN NPS.html`):**
  - Memakai *Line Chart* (grafik garis) yang tidak cocok untuk membandingkan proporsi sertifikat aktif vs mati.
  - Tabel panjang langsung tampil penuh di bawah grafik.
  - Saat tabel di-scroll, judul kolom (`<thead>`) ikut tergulung ke atas dan hilang.
* **After (Versi Baru Tim ITS sesuai Permintaan Mas Risanto):**
  - Menggunakan **Chart.js** (atau komponen SVG/Canvas interaktif) dengan 2 panel berdampingan:
    1. **Bar Chart (Diagram Batang):** Perbandingan jumlah sertifikat `Aktif (Hijau)`, `Mendekati Expired / Warning (Kuning)`, dan `Expired (Merah)` per tahun/unit.
    2. **Oval / Donut Chart (Diagram Lingkaran/Oval):** Persentase (`%`) komposisi `Hijau`, `Kuning`, dan `Merah` lengkap dengan angka total di tengah lingkaran.
  - Di bawah grafik (khusus tampilan **Manajemen**), terdapat bar kontrol berisi tombol **`"Lihat Detail Tabel (150 Data)"`**. Saat halaman pertama kali dibuka, tabel rincian dalam keadaan tertutup (`display: none` / `collapsed`). Ketika tombol diklik, tabel terbuka dengan *Sticky Header* yang menempel rapi di bagian atas container tabel saat di-scroll.

### 2. Spesifikasi Modal "Riwayat / History Sertifikat Lama" (`RiwayatModalView`):
Mas Risanto sangat menekankan bahwa sertifikat yang sudah lewat masa berlakunya dan diperpanjang **tidak boleh hilang**. Oleh karena itu, pada setiap baris sertifikasi di tabel, sediakan tombol ikon **`"Riwayat (History)"`** yang ketika diklik membuka modal berisi:
- **Bagian Atas (Sertifikat Aktif Saat Ini):** Nomor sertifikat terbaru, Tanggal Terbit, Tanggal Expired (3/5 tahun), Status Badge (`AKTIF`), dan tombolLihat PDF (`{NID}_{Nama}_{Kode}_{Tahun}.pdf`).
- **Bagian Bawah (Timeline Arsip History dari `riwayat_sertifikasi`):** Daftar sertifikat periode-periode sebelumnya (misal periode 2020–2023 dan 2023–2026) lengkap dengan nomor sertifikat lama dan tombol **"Buka Arsip PDF Lama"**.
