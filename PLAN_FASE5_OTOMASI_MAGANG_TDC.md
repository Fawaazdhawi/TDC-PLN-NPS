# BLUEPRINT & RENCANA EKSEKUSI FASE 5: OTOMASI OPERASIONAL HARIAN MAGANG TDC PLN NPS
## Integrasi Fitur Berdasarkan Analisis Kebutuhan Riil Grup WhatsApp Magang TDC (`chat.md`)

- **Tanggal Penyusunan:** 4 November 2026
- **Arsitek & Lead Engineer:** Ahmad Dafa Salam (Dafa)
- **Target Sistem:**
  1. **Project 1 — Website Monitoring Sertifikasi & Pelatihan (`Program_1`)**: `/home/dapp/Projects/Program_1`
  2. **Project 2 — Certificate Manager v3.0 (`cert-slicer`)**: `/mnt/windows/dev/cert-slicer`
- **Sumber Kebutuhan (Evidence-Based):** Ekspor obrolan WhatsApp `"Magang TDC PT PLN NPS"` (`/home/dapp/Downloads/Chat Magang/chat.md`, 1.098 baris).

---

## 1. PENJELASAN KONSEPTUAL: MENGAPA TIDAK PERLU BUAT PROJECT KE-3 YANG TERPISAH?

Berdasarkan evaluasi terhadap dua sistem yang sudah dibangun Dafa:
1. **Certificate Manager v3.0 (`cert-slicer`)** sebenarnya **SUDAH memiliki Desktop GUI (`gui.py` / `.exe`) sekaligus Web Precision Studio v3.0 (`web.py` di port `:8500`)**. Oleh karena itu, **tidak perlu lagi membuat aplikasi "Web Dropzone" baru dari nol**. Cukup menambahkan 3 peningkatan fitur langsung ke dalam `cert-slicer` yang sudah ada.
2. **Website Monitoring (`Program_1`)** sudah memiliki database cloud Neon PostgreSQL, 1.137 katalog master kompetensi, dan indeks pencarian 82.989 berkas FTP Synology (`synology_ftp_catalog.json`). Namun, **masih ada celah (gap) fitur operasional harian** yang membuat anak magang (Lintang, Sekar, Icha, dll) masih harus bekerja manual berjam-jam setiap hari di grup WhatsApp.

Seluruh kebutuhan di grup WhatsApp dapat dituntaskan 100% hanya dengan **memperkuat Website Monitoring (`Program_1`)** dan **Certificate Manager (`cert-slicer`)**.

---

## 2. ANALISIS GAP: APA YANG BELUM BISA DILAKUKAN SISTEM SAAT INI?

Berikut adalah perbandingan antara kemampuan sistem saat ini vs. tugas harian di grup WhatsApp:

| Kebutuhan Harian di Grup WA (`chat.md`) | Kondisi Saat Ini di Website Monitoring & Cert Manager | Gap / Fitur yang Harus Ditambahkan |
| :--- | :--- | :--- |
| **1. Cek Daftar Nama / Excel Personil Unit Secara Massal**<br>*(Contoh: Mas Risanto/Mas Satria kirim Excel PLTU Tidore, Sofifi, Bawean, MONEV SKTTK, atau list 15 nama di chat WA lalu minta dicek siapa yang sertifikatnya ada, siapa yang tidak ada, dan siapa yang expired).* | Website saat ini **hanya bisa mencari 1 nama sekali ketik** di kotak pencarian. Jika ada 25 nama di Excel, anak magang harus mencari manual satu per satu (25 kali) di DB dan di FTP, lalu mengetik rekapnya manual di WA. | **Fitur "Bulk Certificate & FTP Audit Checker"**: Upload Excel eksternal atau *paste* banyak nama sekaligus $\rightarrow$ sistem mengecek ke DB Aktif + 82.989 file FTP Synology sekaligus dalam 1 detik. |
| **2. Membedakan "Hanya Ada Lisensi/SIO" vs "Sertifikat" & Format Laporan WA**<br>*(Contoh chat 14 Okt & 3 Nov: Anak magang melapor kategori: 1. Tidak ada sertifikat, 2. Hanya ada lisensi, 3. Tanggal berbeda, 4. Sudah expired, lalu menandai warna kuning di Excel).* | Pencarian katalog FTP saat ini hanya menampilkan path mentah per 1 pegawai. Belum bisa mengklasifikasikan batch nama ke dalam 4 status tersebut, belum bisa menandai baris kuning otomatis di Excel, dan belum ada tombol *Copy Format Laporan WA*. | **Smart Batch Classifier + WA Report & Yellow-Highlight Excel Exporter**: Otomatis mengelompokkan hasil batch ke 4 kategori, menyediakan tombol *Copy Laporan WA*, dan mengekspor kembali file Excel dengan highlight warna kuning/merah otomatis. |
| **3. Rekap Berkas Tagihan VO Per Judul Kegiatan**<br>*(Contoh chat 23 Okt: Mas Risanto kirim `DataVO_NPS2026` — judul kegiatan di sheet "Data VO" dijadikan nama folder, scan sertifikat dicari berdasarkan sheet "Peserta" yang terbit 2026/masih berlaku).* | Fitur Bulk Download `.ZIP` di Website saat ini hanya mendukung struktur folder `flat` atau `Kategori/Tahun`. Belum bisa membaca file Excel Tagihan VO dan mengelompokkan PDF ke dalam folder per `Judul Kegiatan`. | **Mode Reconcile Tagihan VO pada Bulk Checker**: Membaca sheet kegiatan & peserta, mencari scan PDF-nya, dan mengemas `.ZIP` dengan struktur folder per `Judul Kegiatan`. |
| **4. Pembuatan Flyer Jadwal Pelatihan Mingguan & Konfirmasi PIC**<br>*(Contoh chat 13, 15, 21, 26, 27, 30 Okt & 3 Nov: Mas Rahman & Icha menagih jadwal ke 5 PIC, lalu desain flyer manual di Canva. Sering revisi bolak-balik karena salah tanggal, lokasi, atau status Cancel/Lanjut).* | Menu `#nav-pelatihan` di Website saat ini hanya mencatat histori pelatihan yang sudah selesai per individu pegawai. Belum ada papan jadwal rencana pelatihan mingguan dan belum bisa men-generate gambar flyer. | **Sub-Modul "Jadwal Pelatihan Mingguan & Generator Flyer WA Otomatis"** di dalam menu `#view-pelatihan`: Input jadwal & status (`Lanjut`/`Cancel`), klik 1 tombol langsung jadi gambar Flyer PNG resmi berlogo PLN NPS siap *share* ke WA + teks checklist PIC. |
| **5. Duplikasi Upload FTP & File `.RAR`/`.ZIP` atau Gabung `SK + Sertifikat`**<br>*(Contoh chat 12 Okt, 21 Okt, 28 Okt, 2 Nov: Mbak Janne/Mas Risanto kirim file yang ternyata minggu lalu sudah di-upload ke FTP; atau kirim `.rar`; atau minta file SK & Sertifikat dijadikan 1 PDF).* | `cert-slicer` saat ini memproses file `.pdf` menjadi potongan individu, tetapi belum mengecek apakah file tersebut sudah ada di `synology_ftp_catalog.json` (82.989 file) dan belum punya tombol *Merge SK + Sertifikat*. | **Upgrade `cert-slicer` v3.1**: Tambah *FTP Duplicate Detector* (cek ke 82.989 katalog FTP sebelum simpan), auto-extract `.zip`/`.rar`, fitur *Merge Companion PDF (SK + Sertifikat)*, dan tombol *1-Click Sync ke Website Monitoring*. |

---

## 3. RENCANA IMPLEMENTASI TEKNIS (WAVE EXECUTION PLAN)

Rencana ini dirancang agar dapat langsung dieksekusi di sesi chat baru secara bertahap (Wave 1 s/d Wave 4) tanpa memboroskan kuota.

---

### 🌐 BAGIAN A: PENAMBAHAN FITUR PADA WEBSITE MONITORING (`Program_1`)
**Workspace:** `/home/dapp/Projects/Program_1`

#### **Wave 1 — Backend Engine: Bulk Audit Checker, Tagihan VO Reconciler & Excel Yellow-Highlighter**
1. **File Target:**
   - Buat [`services/bulk_audit_service.py`](file:///home/dapp/Projects/Program_1/services/bulk_audit_service.py)
   - Perbarui [`controllers/sertifikasi_controller.py`](file:///home/dapp/Projects/Program_1/controllers/sertifikasi_controller.py)
2. **Spesifikasi Endpoint Baru:**
   - `POST /api/sertifikasi/bulk-audit-check`:
     - Menerima input berupa:
       - `raw_text`: Teks daftar nama / NID / jenis sertifikat yang di-*paste* dari WA (misal: `"1. Sahbudin Mahifa (Ahli K3 Kimia)\n2. Arif Eko Prasetyo (Ahli K3 Kimia)"`), **ATAU**
       - `file`: Unggahan file Excel eksternal (`.xlsx` seperti `DATA SERTIFIKASI PLTU TIDORE.xlsx`, `MONEV SKTTK.xlsx`, `sertfikasi personil.xlsx`, atau `DataVO_NPS2026.xlsx`).
       - `filter_jenis` (opsional): Filter kata kunci kompetensi (misal: `"PMK D"`, `"Ahli K3 Umum"`, `"BNSP"`).
     - **Algoritma Pencocokan Hybrid:**
       - Untuk setiap baris peserta, cari di tabel `sertifikasi` (Database PostgreSQL) **DAN** di indeks 82.989 berkas `synology_ftp_catalog.json` (`services/ftp_catalog_service.py`).
       - Klasifikasikan otomatis setiap nama ke dalam 4 status:
         1. `ADA_AKTIF`: Sertifikat ditemukan dan masih berlaku (atau tahun terbit $\ge$ batas masa berlaku).
         2. `HANYA_LISENSI_ATAU_BEDA`: Ditemukan berkas dengan kata `LISENSI` / `SIO` saja tanpa `SERTIFIKAT` (`SER`), atau tanggal/tahun berbeda.
         3. `EXPIRED`: Sertifikat ditemukan tetapi masa berlakunya sudah habis.
         4. `TIDAK_ADA`: Tidak ditemukan di Database maupun di 82.989 berkas FTP Synology.
     - **Output JSON:**
       - Daftar detail per peserta (beserta `ftp_path`, `id_sertifikasi`, `has_local_pdf`).
       - `wa_report_text`: String laporan siap pakai berformat WhatsApp persis gaya pelaporan grup Magang TDC.
   - `POST /api/sertifikasi/bulk-audit-export-excel`:
     - Mengembalikan file Excel (`.xlsx`) hasil pengecekan di mana baris yang berstatus `TIDAK_ADA` otomatis diberi *fill* **warna kuning (`#FEF08A`)** dan `EXPIRED` diberi **warna merah muda (`#FECACA`)**, lengkap dengan kolom tambahan `Status Pemeriksaan FTP/DB` dan `Lokasi Path FTP`.
   - `POST /api/sertifikasi/bulk-audit-download-zip`:
     - Mengemas seluruh PDF yang ditemukan dari hasil *bulk audit* ke dalam satu file `.ZIP` (mendukung pengelompokan folder berdasarkan `Judul Kegiatan` untuk kebutuhan **Tagihan VO**).

---

#### **Wave 2 — Backend & Frontend: Jadwal Pelatihan Mingguan & Generator Flyer WA Otomatis**
1. **File Target:**
   - Perbarui [`models/fase3.py`](file:///home/dapp/Projects/Program_1/models/fase3.py) (atau tambahkan tabel ringan `jadwal_pelatihan_mingguan` / penyimpanan JSON terstruktur).
   - Perbarui [`controllers/sertifikasi_controller.py`](file:///home/dapp/Projects/Program_1/controllers/sertifikasi_controller.py) (endpoint CRUD `GET/POST/PUT/DELETE /api/pelatihan/jadwal-mingguan`).
   - Perbarui [`views/index.html`](file:///home/dapp/Projects/Program_1/views/index.html) dan [`public/js/features/pelatihan.js`](file:///home/dapp/Projects/Program_1/public/js/features/pelatihan.js).
2. **Spesifikasi Fitur di UI (`#view-pelatihan`):**
   - Tambahkan tombol **`🎨 Jadwal Mingguan & Flyer WA`** di toolbar halaman Data Pelatihan.
   - **Tabel Rencana Pelatihan Mingguan:**
     - Input cepat: `Judul Pelatihan`, `Tanggal Pelaksanaan` (bisa rentang `2–6 Nov 2026` atau tanggal terpisah `26 & 28 Okt 2026`), `Lokasi / Metode` (`Online Zoom`, `Offline TDC R. 301`, `Hotel Papilio Surabaya`, dll), `PIC TDC` (`Mas Risanto`, `Mas Rahman`, `Pak Juned`, `Mbak Janne`, `Mas Oki`), `Estimasi Peserta`, dan `Status` (`Lanjut`, `Cancel`, `Menunggu Konfirmasi`).
   - **Generator Flyer Otomatis (Client-Side HTML5 Canvas 1080x1920 px):**
     - Merender pamflet resmi beresolusi tinggi dengan pilihan tema **Dark Corporate PLN NPS** atau **Light Clean PLN NPS**, memuat logo resmi `/public/img/pln_logo.png`, periode minggu pelatihan, serta daftar kartu pelatihan yang berstatus `Lanjut`.
     - Tombol **`⬇️ Unduh Gambar Flyer (.PNG)`**: Langsung mengunduh gambar siap kirim ke grup WA / Status WA tanpa perlu buka Canva.
     - Tombol **`📋 Salin Teks Konfirmasi PIC WA`**: Menghasilkan teks rekap WA untuk menagih update ke 5 PIC TDC.

---

#### **Wave 3 — Frontend UI: Modal & Panel "Cek Massal & Audit FTP" di Halaman Sertifikasi**
1. **File Target:**
   - Perbarui [`views/index.html`](file:///home/dapp/Projects/Program_1/views/index.html) dan [`public/js/features/sertifikasi.js`](file:///home/dapp/Projects/Program_1/public/js/features/sertifikasi.js).
2. **Spesifikasi Fitur di UI (`#view-sertifikasi`):**
   - Tambahkan tombol **`🔎 Cek Massal / Audit Excel`** di sebelah tombol *Sertifikat Baru*.
   - Di dalam modal/panel:
     - **Tab 1: Paste Daftar Nama dari WA** (textarea tempat *paste* list nama dari chat Mas Risanto/Mas Satria + input opsional jenis sertifikat yang dicari, misal `"PMK D"` atau `"Ahli K3 Umum"`).
     - **Tab 2: Upload Excel Unit / MONEV / Tagihan VO** (unggah `.xlsx` daftar personil unit).
   - Menampilkan tabel hasil dalam 4 tab/kelompok status (`✅ Ada & Aktif`, `⚠️ Hanya Lisensi / Beda Tanggal`, `❌ Expired`, `🚫 Tidak Ada di FTP`) lengkap dengan tombol:
     - **`📋 Copy Laporan WA`** (1 klik langsung ter-copy ke clipboard).
     - **`🟨 Download Excel (Tanda Kuning Otomatis)`**.
     - **`📦 Download Semua PDF (.ZIP)`**.

---

### 🖥️ BAGIAN B: PENINGKATAN PADA CERTIFICATE MANAGER v3.0 (`cert-slicer`)
**Workspace:** `/mnt/windows/dev/cert-slicer`

#### **Wave 4 — Upgrade Certificate Manager v3.1 (Anti-Duplikasi FTP, ZIP/RAR & Merge SK+Sertifikat)**
1. **File Target:**
   - `/mnt/windows/dev/cert-slicer/src/certslice/bulk.py`
   - `/mnt/windows/dev/cert-slicer/src/certslice/web.py` & `gui.py`
2. **Spesifikasi Fitur Baru:**
   - **1. Integrasi `FTP Duplicate Guard`:**
     - Membaca katalog `synology_ftp_catalog.json` (82.989 berkas).
     - Saat hasil OCR mendeteksi `(NID, Nama Pegawai, Judul Sertifikat, Tahun)`, sistem mengecek apakah file tersebut sudah pernah diarsipkan di FTP. Jika sudah ada, tampilkan badge **`⚠️ Sudah Ada di FTP`** beserta lokasinya agar anak magang tidak mengunggah ulang file duplikat.
   - **2. Auto-Extract `.ZIP` & Gabung `SK + Sertifikat` (`Merge Companion PDF`):**
     - Mendukung pemilihan file `.zip` secara langsung di `process_bulk_files`.
     - Menyediakan tombol/aksi **`🔗 Gabungkan SK + Sertifikat`** pada halaman Review bagi peserta yang memiliki 2 file PDF terpisah (Surat Keputusan + Sertifikat) agar menjadi 1 file PDF utuh sebelum di-rename.
   - **3. Tombol `"☁️ Kirim ke Website Monitoring"`:**
     - Menambahkan integrasi API langsung dari `cert-slicer` ke endpoint bulk import Website Monitoring (`Program_1`) sehingga hasil *slicing* bisa langsung masuk ke database monitoring dalam 1 klik.

---

## 4. PROMPT SIAP PAKAI UNTUK MEMULAI DI CHAT BARU (HEMAT KUOTA)

Saat Anda membuka ruang chat baru nanti, Anda cukup menyalin (*copy-paste*) perintah singkat di bawah ini:

```text
Tolong baca file progress.md dan PLAN_FASE5_OTOMASI_MAGANG_TDC.md di /home/dapp/Projects/Program_1.
Kita akan mengeksekusi rencana Fase 5 tersebut secara berurutan (mulai dari Bagian A: Wave 1, Wave 2, dan Wave 3 pada Website Monitoring Program_1, lalu pastikan seluruh test suite run_all_tests.py tetap 100% PASS). Langsung eksekusi secara otonom.
```
