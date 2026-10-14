# 🏛️ SYSTEM ARCHITECTURE & TECHNICAL AUDIT DOSSIER (V2 — POST-REFACTORING & ZERO-CARD HARDENING)
## PT PLN Nusantara Power Services — Divisi Training & Development Center (TDC)
### Sistem Informasi Terpadu Monitoring Sertifikasi & Pelatihan Pegawai (Enterprise Production)

---

> **CATATAN UNTUK PENGGUNA (USER):**
> Salin (*copy*) seluruh isi berkas Markdown (`.md`) ini dan tempelkan (*paste*) langsung ke dalam chat room model AI Anda yang lebih canggih. Dokumen ini telah diperbarui secara menyeluruh mencakup seluruh implementasi Fase 1, Fase 2, dan Fase 3 (Client-Side PDF Compression, In-Browser Quick-Look Preview, Otomasi Backup Neon DB via GitHub Actions, Zero-Card Cloud Storage, Reusable TLS SMTP, Matriks SLO Risk Radar, dan Multi-Sheet Excel Export) agar model AI tersebut dapat memberikan audit dan penilaian terbaru (*updated scorecard & next-level critique*).

---

```
========================================================================================
   PROMPT INSTRUKSI KHUSUS UNTUK MODEL AI PENELAAH (EXTERNAL PRINCIPAL AI ARCHITECT)
========================================================================================
```

### Kepada Model AI Penelaah:
Anda bertindak sebagai **Principal Enterprise Software Architect, Chief Information Security Officer (CISO), dan Senior Product Strategist** kelas dunia.

Beberapa waktu lalu, Anda telah memberikan *audit awal* dan *blueprint implementasi $0-budget* untuk sistem informasi monitoring kepatuhan sertifikasi dan pelatihan personil pembangkit ketenagalistrikan milik **PT PLN Nusantara Power Services (Divisi TDC)**.

Kini, tim engineering (**Ahmad Dafa Salam / Lead Backend & Notification Specialist**, **Theo Kawalisa Pinem / Database Engineer**, dan **Muhammad Fawwaz Dhawi / Frontend UI/UX & QA**) telah **100% mengeksekusi dan mendeploy ke produksi** seluruh rekomendasi arsitektur Anda dengan batasan ketat: **$0-Budget Murni, Bebas Kartu Kredit/Debit, Vercel Serverless, Neon PostgreSQL, dan Gmail SMTP App Password**.

Tugas Anda sekarang:
1. **Berikan Nilai / Skor Terkini (*Updated Architecture Scorecard*)**: Bandingkan kondisi sebelum vs sesudah refaktorisasi pada 5 pilar (Security, Scalability, Reliability & DR, User Experience, dan Cost Efficiency).
2. **Review Kritis Kualitas Implementasi (*Deep Technical Code & Architecture Critique*)**: Bedah implementasi kami (terutama *Client-Side PDF Raster Compression*, *GitHub Actions Automated DB Snapshot*, *Zero-Card Dual Cloud Storage Service*, dan *Reusable TLS SMTP*). Apakah ada *edge-case*, *race condition*, atau *corner case* tersembunyi yang belum terantisipasi?
3. **Audit Kepatuhan Tata Kelola BUMN & SLO Pembangkit Listrik**: Apakah fitur *Matriks Kesiapan Unit Kerja (SLO Risk Radar)*, *In-App Activity Audit Trail*, dan *Smart Dual-Mode Multi-Sheet Excel Export* sudah memenuhi standar audit kepatuhan korporat ketenagalistrikan?
4. **Roadmap Inovasi Tahap Lanjut (*Next-Horizon 2.0 Roadmap*)**: Berikan rekomendasi langkah strategis berikutnya (misal: integrasi AI Dokumen Intelijen dengan Gemini 2.5 Flash Free Tier, webhook notifikasi grup WhatsApp/Telegram gratis, persiapan integrasi SSO korporat PLN Icon+, atau strategi *multi-year cold storage*).
5. **Format Jawaban**: Sajikan ulasan Anda dalam format Markdown (`.md`) yang profesional, terstruktur rapi, elegan, berwawasan mendalam, dan siap dijadikan dokumen evaluasi manajemen level Direksi / Kepala Divisi.

---

# 📋 DAFTAR ISI DOSSIER TEKNIS V2
1. [Konteks Bisnis & Filosofi Domain PLN NPS TDC](#1-konteks-bisnis--filosofi-domain-pln-nps-tdc)
2. [Topologi Arsitektur Cloud Live ($0-Budget Zero-Card)](#2-topologi-arsitektur-cloud-live-0-budget-zero-card)
3. [Skema Basis Data Relasional & Skrip Otomasi Cadangan (Neon PostgreSQL 18)](#3-skema-basis-data-relasional--skrip-otomasi-cadangan-neon-postgresql-18)
4. [Backend API Surface & Layanan Cloud Storage PDF (FastAPI Python 3.13)](#4-backend-api-surface--layanan-cloud-storage-pdf-fastapi-python-313)
5. [Mesin Kompresi Dokumen Client-Side & Smart UX Preview (pdf.js + jsPDF)](#5-mesin-kompresi-dokumen-client-side--smart-ux-preview-pdfjs--jspdf)
6. [Fitur Tata Kelola Eksekutif, SLO Risk Radar & Jejak Audit (In-App Audit Trail)](#6-fitur-tata-kelola-eksekutif-slo-risk-radar--jejak-audit-in-app-audit-trail)
7. [Infrastruktur Notifikasi Email Terjadwal (Vercel Cron + Reusable TLS SMTP)](#7-infrastruktur-notifikasi-email-terjadwal-vercel-cron--reusable-tls-smtp)
8. [Verifikasi Mutu, Status Testing (Day 1 - Day 4) & Paritas SHA256](#8-verifikasi-mutu-status-testing-day-1---day-4--paritas-sha256)
9. [Matriks Perbandingan Sebelum vs Sesudah Refaktorisasi](#9-matriks-perbandingan-sebelum-vs-sesudah-refaktorisasi)
10. [Instruksi Pertanyaan Terfokus untuk Model AI](#10-instruksi-pertanyaan-terfokus-untuk-model-ai)

---

## 1. Konteks Bisnis & Filosofi Domain PLN NPS TDC

### 1.1. Profil Organisasi
**PT PLN Nusantara Power Services (PLN NPS)** adalah bagian dari subholding PT PLN Nusantara Power yang berfokus pada jasa *Operation & Maintenance (O&M)* pembangkit listrik di seluruh Indonesia. Unit bisnis ini mengoperasikan ratusan pembangkit (PLTU, PLTG, PLTGU, PLTA, PLTD, dan EBT) dengan aset bernilai triliunan rupiah.

### 1.2. Peran Divisi Training & Development Center (TDC)
Divisi TDC bertugas menjamin kompetensi legal seluruh personil pembangkit (operator boiler, operator turbin, teknisi proteksi, ahli K3 umum & listrik, inspektur bejana tekan) sesuai standar regulasi nasional:
- **DJK Kementerian ESDM** (Sertifikat Laik Operasi & Sertifikat Kompetensi Ketenagalistrikan).
- **Kemnaker RI** (Lisensi K3 & Ahli Keselamatan Kerja).
- **BNSP** (Badan Nasional Sertifikasi Profesi).

### 1.3. Konsekuensi Hukum & Operasional
- **Risiko Blackout & Gugatan Regulasi**: Unit pembangkit dilarang beroperasi jika personil pengendalinya memiliki sertifikat kadaluarsa (*expired*). Pelanggaran berujung pada pembatalan Sertifikat Laik Operasi (SLO) pembangkit.
- **Waktu Tenggang Sertifikasi (Lead-Time)**: Uji kompetensi ulang di Lembaga Sertifikasi Profesi (LSP) membutuhkan waktu persiapan 1 hingga 2 bulan. Oleh karena itu, sistem wajib mendeteksi masa kadaluarsa secara dini (`H-60`, `H-30`, `H-7`, dan `EXPIRED`).

---

## 2. Topologi Arsitektur Cloud Live ($0-Budget Zero-Card)

```mermaid
flowchart TD
    subgraph ClientTier ["1. Client Tier (Modern Browser / Responsive SPA)"]
        SPA["PLN NPS TDC Web Application\n• Tri-File Parity Engine (views/index.html)\n• Client-Side PDF Compressor (pdf.js + jsPDF)\n• In-Browser Quick-Look Preview (iframe)\n• SheetJS Dual-Mode Multi-Sheet Export"]
    end

    subgraph EdgeVercel ["2. Edge & Serverless Runtime (Vercel Anycast CDN)"]
        CDN["Vercel Edge Network\nURL: https://pln-nps-monitoring-tdc.vercel.app"]
        CronTrigger["Vercel Cron Scheduler\nSetiap 07:30 WIB (30 0 * * *)"]
        FastAPIFunc["FastAPI Serverless Microservice (Python 3.13)\n• RESTful Controllers & RBAC Middleware\n• /api/notifications/email/cron-daily\n• /api/sertifikasi/{id}/upload-pdf\n• /api/*/bulk-delete"]
    end

    subgraph StorageCloud ["3. Zero-Card Cloud Storage Options ($0 / No Credit Card)"]
        GitHubVault["Option A: GitHub Private Branch Vault (pdf-vault)\nREST API Contents (base64)"]
        SupabaseObj["Option B: Supabase Storage Free Tier (1 GB)\nREST API x-upsert: true"]
        LocalFallback["Option C: Local Storage Fallback\nstorage/sertifikat/{tahun}/*.pdf"]
    end

    subgraph DatabaseTier ["4. Cloud Database & Disaster Recovery"]
        NeonDB[("Neon Serverless PostgreSQL 18\nap-southeast-1 (Singapore PgBouncer)\n8 Tabel Relasional + ACID Cascades")]
        GHActions["GitHub Actions Daily Runner (23:30 WIB)\n• pg_dump --clean | gzip -9\n• Simpan ke branch db-backups\n• 30-Day Artifact Retention & Auto-Prune"]
    end

    subgraph EmailRelay ["5. Corporate Email Relay"]
        GmailSMTP["Gmail SMTP Relay (smtp.gmail.com:587 TLS)\n• Reusable Persistent Session (MAX_BATCH=20)\n• RFC-5322 Compliant Headers\n• CC: perencanaan.tdc@plnnusantarapower.co.id"]
    end

    SPA -->|HTTPS + Client Compressed PDF| CDN
    CDN --> FastAPIFunc
    CronTrigger -->|Trigger Daily Scan| FastAPIFunc
    FastAPIFunc -->|SQLAlchemy 2.0 Pooler| NeonDB
    FastAPIFunc -->|Upload Binary PDF| StorageCloud
    FastAPIFunc -->|Batch SMTP TLS Dispatch| GmailSMTP
    GHActions -->|Nightly Snapshot| NeonDB
```

---

## 3. Skema Basis Data Relasional & Skrip Otomasi Cadangan (Neon PostgreSQL 18)

### 3.1. Tabel Relasional Aktif
1. `kode_jabatan`: Master kamus kode jabatan PLN NPS (PK: `kode_jabatan`).
2. `pegawai`: Entitas personil (PK: `id_pegawai`, Unique: `nid`, Mandatory: `email_korporat`, FK: `kode_jabatan`).
3. `users`: Kredensial autentikasi dengan enkripsi Bcrypt (PK: `id_user`, FK: `id_pegawai`, Role: `admin`, `staff`, `manajemen`, `viewer`).
4. `master_jenis_sertifikasi`: Penentu masa berlaku 3 tahun vs 5 tahun (PK: `id_jenis_sertifikasi`, Kolom: `masa_berlaku_tahun`).
5. `sertifikasi`: Dokumen sertifikasi aktif (PK: `id_sertifikasi`, FK: `id_pegawai`, `id_jenis_sertifikasi`, Kolom: `tgl_terbit`, `tgl_expired`, `status_masa_berlaku`, `file_pdf_path`).
6. `riwayat_sertifikasi`: Tabel arsip historis permanen saat perpanjangan dilakukan secara transaksional ACID (PK: `id_riwayat`, FK: `id_sertifikasi`).
7. `pelatihan`: Master pelatihan dan workshop pegawai non-expired (PK: `id_pelatihan`, FK: `id_pegawai`, Kolom: `is_non_expired=1`).
8. `log_notifikasi_email`: Pencatatan idempoten pengiriman email peringatan H-60, H-30, H-7, EXPIRED (PK: `id_log`, FK: `id_sertifikasi`).

### 3.2. Otomasi Cadangan Harian via GitHub Actions (`.github/workflows/neon_db_backup.yml`)
- **Pemicu**: Terjadwal otomatis tiap pukul **23:30 WIB** (`30 16 * * *` UTC) serta dapat dipicu manual melalui tombol *Run workflow*.
- **Integritas Dump**: Menjalankan `pg_dump "$DATABASE_URL" --clean --if-exists --no-owner --no-privileges | gzip -9`.
- **Rotasi & Retensi**:
  - Menyimpan snapshot `.sql.gz` ke branch privat `db-backups`.
  - Otomatis menghapus berkas backup yang berusia lebih dari **30 hari** (`find snapshots/ -name "*.sql.gz" -mtime +30 -delete`) agar repositori tetap ramping.
  - Mengunggah snapshot sebagai *GitHub Actions Artifact* dengan masa retensi 30 hari.

---

## 4. Backend API Surface & Layanan Cloud Storage PDF (FastAPI Python 3.13)

### 4.1. Endpoint RESTful API yang Tersedia
| Method | Endpoint | Hak Akses (RBAC) | Fungsi Utama |
| :--- | :--- | :--- | :--- |
| `POST` | `/api/auth/login` | Publik | Autentikasi NID & password bcrypt, menghasilkan JWT token. |
| `GET` | `/api/auth/me` | Terautentikasi | Informasi profil aktor login aktif. |
| `GET` | `/api/sertifikasi` | Multi-Role | Menampilkan data sertifikasi (Viewer terisolasi hanya miliknya sendiri). |
| `POST` | `/api/sertifikasi` | Admin / Staff | Input data sertifikasi baru (kalkulasi otomatis masa berlaku 3/5 tahun). |
| `POST` | `/api/sertifikasi/{id}/perpanjang` | Admin / Staff | Transaksi ACID perpanjangan: mengarsipkan data lama ke `riwayat_sertifikasi`. |
| `POST` | `/api/sertifikasi/{id}/upload-pdf` | Admin / Staff | **(BARU)** Unggah berkas scan PDF (maks. 5 MB, validasi MIME) ke cloud storage. |
| `DELETE`| `/api/sertifikasi/{id}` | Super Admin | **(BARU)** Menghapus data sertifikasi tunggal fisik dari database. |
| `POST` | `/api/sertifikasi/bulk-delete` | Super Admin | **(BARU)** Hapus massal sertifikasi terpilih secara transaksional. |
| `GET` | `/api/pelatihan` | Multi-Role | Data pelatihan non-expired. |
| `POST` | `/api/pelatihan` | Admin / Staff | Input data pelatihan personil. |
| `DELETE`| `/api/pelatihan/{id}` | Super Admin | **(BARU)** Hapus data pelatihan tunggal. |
| `POST` | `/api/pelatihan/bulk-delete` | Super Admin | **(BARU)** Hapus massal data pelatihan terpilih. |
| `DELETE`| `/api/pegawai/{nid}` | Super Admin | **(BARU)** Hapus data pegawai beserta relasinya. |
| `POST` | `/api/pegawai/bulk-delete` | Super Admin | **(BARU)** Hapus massal pegawai terpilih. |
| `GET` | `/api/notifications/email/cron-daily` | Vercel Cron / Admin | **(BARU)** Pemindaian otomatis harian status masa berlaku & pengiriman email batch. |

### 4.2. Arsitektur Layanan Penyimpanan PDF (`services/pdf_storage_service.py`)
- **Zero Third-Party Pip Dependency**: Hanya menggunakan pustaka standar Python bawaan (`urllib.request`, `base64`, `json`, `os`, `re`, `pathlib`).
- **Konvensi Penamaan Dokumen Standar TDC**:
  $$\langle\text{NID}\rangle\_\langle\text{Nama}\rangle\_\langle\text{Kode/Judul}\rangle\_\langle\text{Tahun}\rangle\text{.pdf}$$
  *Contoh:* `9510004D_Budi_Santoso_SKK-KON-05_2026.pdf`
- **Penyedia Fleksibel (Configurable Provider)**:
  1. **Supabase Storage REST API** (1 GB kuota gratis, CDN URL publik langsung).
  2. **GitHub Private Vault (`pdf-vault`)** (Menyimpan berkas base64 via GitHub Contents API langsung ke branch khusus tanpa perlu kartu kredit).
  3. **Local Storage Fallback** (`storage/sertifikat/{tahun}/*.pdf`).

---

## 5. Mesin Kompresi Dokumen Client-Side & Smart UX Preview (`pdf.js` + `jsPDF`)

### 5.1. Alur Kompresi Dokumen di Sisi Browser (Client-Side)
Untuk memecahkan batasan *hard limit payload* Vercel Serverless (4.5 MB) dan menghemat kuota gratis 1 GB agar muat **4.000–5.500+ dokumen sertifikat**:
1. **Lazy-Loading Library**: Pustaka `pdf.js` (v3.11.174) dan `jsPDF` (v2.5.1) dimuat secara dinamis hanya saat dialog unggah/ganti berkas dibuka.
2. **Aturan Bypass `< 250 KB`**: Berkas PDF vektor asli yang sudah berukuran kecil tidak dikompresi ulang agar ketajaman huruf tetap 100% sempurna.
3. **Canvas Rasterization Engine**: Untuk PDF hasil scan berukuran besar (> 250 KB):
   - Merender setiap halaman (maks. 5 halaman per sertifikat) ke elemen HTML5 `<canvas>`.
   - Mengatur rasio skala resolusi setara **~150 DPI** (sisi terpanjang ~1600 px).
   - Menerapkan filter penajam kontras tipis (`contrast(1.04)`) agar cap stempel basah dan tanda tangan pejabat penerbit tetap terbaca jelas.
   - Mengompresi kanvas menjadi JPEG kualitas `0.68` dan mengemasnya kembali ke berkas PDF A4 (`compress: true`).
4. **Konversi Foto Kamera/HP ke PDF**: File gambar `.jpg` / `.png` otomatis dikonversi menjadi dokumen PDF berstandar A4 siap arsip.

### 5.2. Quick-Look In-Browser Preview Modal
- Menggantikan mekanisme download langsung saat tombol ikon PDF diklik.
- Membuka jendela modal *Quick-Look* berbasis `<iframe type="application/pdf">` yang menampilkan pratinjau dokumen langsung di dalam aplikasi.
- Menyediakan tombol tindakan cepat: **⬇ Unduh PDF** dan **🔄 Ganti Scan PDF**.

### 5.3. Telemetri Kompresi Berkas Real-Time
Pada dialog ganti scan, saat berkas dipilih oleh staf, sistem menampilkan telemetri interaktif sebelum tombol simpan diaktifkan:
$$\text{Indikator:} \quad \mathbf{\checkmark \text{ Dokumen Optimal: 3.8 MB } \rightarrow \text{ 182 KB (Hemat 95.2\%)}}$$

---

## 6. Fitur Tata Kelola Eksekutif, SLO Risk Radar & Jejak Audit (In-App Audit Trail)

### 6.1. Matriks Kesiapan Unit Kerja (SLO Risk Radar)
- **Tersedia di Dua Tempat**: Tampil di **Dashboard Utama (`#view-dashboard`)** tepat di bawah baris grafik Bar/Donut, dan di **Dashboard Manajemen (`#view-dashboardManajemen`)**.
- **Logika Agregasi Real-Time**: Mengelompokkan seluruh pegawai dan sertifikat berdasarkan unit kerja pembangkit / kantor (misal: *Unit Pembangkitan Gresik*, *Divisi TDC Pusat*, dll.).
- **Indikator Risiko Kepatuhan**:
  - `PATUH / AMAN 100%` (Semua sertifikat aktif hijau).
  - `PERLU PERPANJANGAN (Warning)` (Ada sertifikat dalam masa H-60 atau H-30).
  - `RAWAN AUDIT SLO (Ada Expired)` (Ada personil dengan sertifikat kadaluarsa yang dapat membatalkan izin operasional pembangkit).

### 6.2. Smart Dual-Mode Multi-Sheet Excel Export
- Menyempurnakan fungsi `exportFilteredSertExcel()` menggunakan SheetJS (`XLSX`):
  - **Mode Selektif**: Jika ada kotak centang yang dipilih $\rightarrow$ hanya mengekspor baris terpilih.
  - **Mode Menyeluruh Tanpa Blokir Alert**: Jika tidak ada baris yang dicentang $\rightarrow$ menawarkan ekspor seluruh baris sesuai filter aktif ke dalam **1 Berkas Excel 2 Sheet**:
    - **Sheet 1 (`Ringkasan_Kesiapan_Unit`)**: Tabel rekapitulasi kepatuhan eksekutif per unit pembangkit.
    - **Sheet 2 (`Data_Sertifikasi`)**: Rincian lengkap 12 kolom metadata sertifikasi pegawai.

### 6.3. In-App Activity & Mutation Audit Trail Log (`state.auditLogs`)
- Pencatatan otomatis di memori dan antarmuka tabel Jejak Audit (`#auditTrailTable` pada menu Notifikasi Email) mencakup setiap mutasi krusial:
  - `PERPANJANGAN_ACID`, `TRIGGER_EMAIL`, `HAPUS_DATA`, `BULK_DELETE`, `GANTI_SCAN_PDF`, `EXPORT_EXCEL`, `UBAH_ROLE`.
  - Format log: Stempel waktu, NID Pelaksana, Nama Pelaksana, Role, Aksi, Entitas, dan Rincian Kepatuhan Mutasi.

---

## 7. Infrastruktur Notifikasi Email Terjadwal (Vercel Cron + Reusable TLS SMTP)

### 7.1. Jadwal Vercel Cron
- Konfigurasi pada `vercel.json`:
  ```json
  "crons": [
    {
      "path": "/api/notifications/email/cron-daily",
      "schedule": "30 0 * * *"
    }
  ]
  ```
  Berjalan terjadwal otomatis setiap hari pukul **07:30 WIB** (`00:30 UTC`).

### 7.2. Optimasi Reliabilitas SMTP (Anti-Throttling & Anti-Spam)
- **Single Persistent TLS Connection Reuse**: Seluruh antrean pengiriman email pada satu sesi dijalankan melalui **1 sesi koneksi SMTP yang sama** (`server.send_message`), lalu ditutup di akhir blok, mencegah pemblokiran `421 4.7.0 Try again later` dari Gmail.
- **Jitter Delay (0.4 detik)**: Mencegah *burst traffic* yang dapat memicu filter anti-spam korporat.
- **RFC-5322 Compliance Headers**:
  - `Message-ID: <... @plnnusantarapower.co.id>`
  - `Date: formatdate(localtime=True)`
  - `Reply-To: perencanaan.tdc@plnnusantarapower.co.id`
  - `Auto-Submitted: auto-generated`
- **Tembusan CC Resmi**: Otomatis men-CC `perencanaan.tdc@plnnusantarapower.co.id` sebagai dasar penjadwalan diklat ulang oleh Tim Perencanaan TDC.

---

## 8. Verifikasi Mutu, Status Testing (Day 1 - Day 4) & Paritas SHA256

### 8.1. Hasil Pengujian Otomatis (`python run_all_tests.py`)
```
================================================================================
[RUNNING] DAY 1: AuthController, Loop-Back Validation, & RBAC 4 Aktor (Dafa)
[PASS] DAY 1: AuthController, Loop-Back Validation, & RBAC 4 Aktor (Dafa) - LULUS 100%

[RUNNING] DAY 2: Sertifikasi 3/5 Thn, History ACID, & Dashboard Ringkasan (Dafa)
[PASS] DAY 2: Sertifikasi 3/5 Thn, History ACID, & Dashboard Ringkasan (Dafa) - LULUS 100%

[RUNNING] DAY 3: Notifikasi Email Korporat & CC Tim Perencanaan TDC (Dafa)
[PASS] DAY 3: Notifikasi Email Korporat & CC Tim Perencanaan TDC (Dafa) - LULUS 100%

[RUNNING] MODUL THEO: Kalkulasi 3/5 Thn, Deduplikasi 4 Param, & Template Excel (Theo)
[PASS] MODUL THEO: Kalkulasi 3/5 Thn, Deduplikasi 4 Param, & Template Excel (Theo) - LULUS 100%

[RUNNING] DAY 4: End-to-End QA Testing 4 Role Aktor & Alur MVC Terpadu (All)
[PASS] DAY 4: End-to-End QA Testing 4 Role Aktor & Alur MVC Terpadu (All) - LULUS 100%
================================================================================
[SUCCESS] SEMUA TEST SUITE DARI DAY 1 HINGGA DAY 4 TELAH LULUS 100%!
```

### 8.2. Verifikasi Paritas Antarmuka (Tri-File Architecture)
Ketiga berkas HTML utama (`views/index.html`, `Web_PLN NPS.html`, dan `index.html`) terverifikasi memiliki nilai hash SHA256 identik:
$$\text{SHA256:} \quad \mathtt{B47BE1C4454CA868ECE44B7B6FFB23E2AFFA99D9564A7F77FDF258A54C863DE5}$$

---

## 9. Matriks Perbandingan Sebelum vs Sesudah Refaktorisasi

| Dimensi Arsitektur | Kondisi Awal (Dossier V1) | Kondisi Terkini (Dossier V2 Live) |
| :--- | :--- | :--- |
| **Penyimpanan Scan PDF** | Hanya file lokal / prototipe simulasi | **Cloud Storage $0 Modular** (GitHub Vault & Supabase REST) dengan batas aman 5 MB |
| **Beban & Ukuran PDF** | 2.5 MB – 6.0 MB per berkas scan | **150 KB – 250 KB** (Dikompresi otomatis di browser via Canvas `pdf.js` + `jsPDF`) |
| **Resiko Vercel Payload Limit**| Rawan error `413 Payload Too Large` (> 4.5 MB)| **0% Risiko** (File selalu dipadatkan sebelum dikirim ke serverless) |
| **Alur Pengecekan PDF** | Wajib download ke storage laptop | **1-Klik In-Browser Quick-Look Preview Modal** + opsi Ganti Scan |
| **Disaster Recovery Database**| Mengandalkan PITR pendek free tier Neon | **Otomasi Daily Snapshot GitHub Actions** (23:30 WIB) ke branch `db-backups` |
| **Stabilitas SMTP Relay** | Buka-tutup koneksi tiap email (rawan blokir) | **Single Reusable Persistent TLS Connection** + Jitter 0.4s + RFC-5322 Headers |
| **Pemicu Notifikasi Harian** | Pemicu manual lewat tombol UI | **Vercel Cron Harian Otomatis** pukul 07:30 WIB (`30 0 * * *`) |
| **Visibilitas Risiko Pembangkit**| Hanya grafik global agregat | **Matriks Kesiapan Unit Kerja (SLO Risk Radar)** di Dashboard Utama & Manajemen |
| **Laporan Spreadsheet** | Ekspor flat 1 sheet tunggal | **Dual-Mode Multi-Sheet Excel** (*Sheet 1: Rekap Unit, Sheet 2: Data Rincian*) |
| **Audit Jejak Mutasi Data** | Hanya log email | **In-App Activity & Mutation Audit Trail** untuk perpanjangan, hapus, upload, role |
| **Manajemen Hapus Data** | Tidak ada tombol hapus (data terkunci) | **Granular Single & Bulk Delete** dengan proteksi Super Admin & Checkbox All |
| **Biaya Operasional Bulanan** | $0 | **Tetap $0 Murni (Tanpa Kartu Kredit/Debit)** |

---

## 10. Instruksi Pertanyaan Terfokus untuk Model AI

Kepada Model AI Penelaah, mohon berikan ulasan arsitektur Anda dengan memfokuskan pada poin-poin berikut:
1. **Evaluasi Skor Arsitektur**: Bagaimana penilaian Anda terhadap postur sistem saat ini (skala 1-100) ditinjau dari aspek keandalan (*reliability*), keamanan (*security*), efisiensi biaya (*cost efficiency*), dan pengalaman pengguna (*UX*)?
2. **Ulasan Kritis Kompresi Client-Side**: Apakah algoritma *raster-rebuild* canvas kami memiliki celah performa pada browser perangkat lawas atau dokumen dengan orientasi campuran (*portrait-landscape*)?
3. **Ulasan Kritis Skema Cadangan**: Apakah strategi penyimpanan snapshot `pg_dump` ke branch `db-backups` dengan rotasi 30 hari sudah optimal untuk *zero-cost RPO/RTO*, atau ada teknik branch pruning git yang lebih baik?
4. **Strategi Phase Berikutnya (AI Dokumen Intelijen)**: Bagaimana rekomendasi Anda untuk mengaktifkan ekstraksi otomatis metadata dokumen (nomor sertifikat, tanggal terbit, nama) secara modular tanpa mengganggu kestabilan sistem inti saat ini?
5. **Rekomendasi Tambahan**: Celah atau penyempurnaan apa lagi yang menurut Anda dapat ditambahkan sebelum sistem ini diajukan ke audit formal Divisi STI & Manajemen Korporat PT PLN Nusantara Power Services?
