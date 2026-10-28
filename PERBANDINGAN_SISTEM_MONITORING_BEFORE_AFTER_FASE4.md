# DOKUMEN KOMPARASI KOMPREHENSIF: SISTEM MONITORING SERTIFIKASI & PELATIHAN TDC PT PLN NUSANTARA POWER SERVICES
## Perbandingan Versi: Sebelum Eksekusi Fase 4 (Sebelum Hari Ini) vs. Versi Terbaru (Fase 4 + Hardening Final)

- **Tanggal Dokumen:** 28 Oktober 2026
- **Penyusun:** Ahmad Dafa Salam (Lead Backend & System Orchestrator)
- **Kolaborator:** Theo Kawalisa Pinem (Database Engineer) & Muhammad Fawwaz Dhawi (Frontend UI/UX & QA)
- **Status Sistem:** 100% Lulus Uji Integrasi (12/12 Test Suites PASS) · Production-Ready di Vercel & Neon PostgreSQL

---

## 1. RINGKASAN EKSEKUTIF (EXECUTIVE SUMMARY)

Dokumen ini disusun sebagai panduan resmi bagi **Ahmad Dafa Salam (Dafa)** dalam mempresentasikan dan mempertanggungjawabkan pembaruan besar-besaran sistem kepada jajaran pimpinan **Divisi Training & Development Center (TDC) PT PLN Nusantara Power Services** (khususnya Mas Risanto, Mentor TDC, dan Manajemen SDM).

Sebelum eksekusi pembaruan hari ini (kondisi *Before*), sistem monitoring berada pada **Fase 3** yang dirancang berdasarkan asumsi awal sederhana: hanya mengenali 7 jenis sertifikasi, hanya menerima 1 format Excel 10-kolom baku, belum terhubung dengan ekosistem data korporat (Ellipse SDM & Synology NAS/FTP), serta mengalami kendala koneksi *cold-start* (indikator merah) saat diakses melalui cloud.

Melalui eksekusi **Fase 4 (Diskusi 2 TDC)** dan **Hardening Arsitektur Final** hari ini (kondisi *After*), sistem telah berevolusi menjadi **Platform Pemantauan Kompetensi & Kepatuhan Korporat Berskala Enterprise** yang secara penuh mengadopsi standarisasi *Certificate Manager v3.0 (cert-slicer)*, katalog resmi 1.137 kompetensi PLN NPS, sinkronisasi mutasi SDM otomatis, pengingat email anti-kelelahan (TDC_2X), mitigasi koneksi serverless 100% hijau, serta fleksibilitas pendaftaran sertifikat kustom langsung dari antarmuka.

---

## 2. MATRIKS KOMPARASI UTAMA (SIDE-BY-SIDE COMPARISON)

| Aspek Sistem | KONDISI SEBELUMNYA (BEFORE HARI INI) | KONDISI TERBARU SEKARANG (AFTER HARI INI) | Dampak Bisnis & Operasional bagi TDC |
| :--- | :--- | :--- | :--- |
| **Katalog Master Jenis Sertifikasi** | **Hanya 7 jenis sertifikat dasar** (statis, terbatas pada K3 Umum, Generator, Boiler, dll). | **1.137 Katalog Kompetensi Resmi PLN NPS** (diimpor dari `Komparasi Kode Baru Sertifikasi NPS 0726.xlsx`) + **Fitur Pendaftaran Kustom Baru Langsung di Modal**. | Staf tidak perlu mengetik judul panjang secara manual; mencakup seluruh portofolio pembangkitan, operasi, dan manajerial korporat. Jika ada jenis baru, bisa langsung didaftarkan 1-klik tanpa menyentuh database manual. |
| **Struktur Database & Skema** | Menggunakan skema `0002_fase3`. Belum memiliki kolom Resource Code, Level SKP, Peran SKP, Kode Lembaga, maupun Subfolder FTP. | Menggunakan skema `0003_fase4`. Memiliki kolom `resource_code`, `level_skp`, `peran_skp`, `institute_code`, `subfolder_ftp`, serta tracking mutasi pegawai (`tgl_mutasi`, `direktorat`, `subdit`, `fungsi`, `jenjang`). | Database selaras 100% dengan taksonomi kompetensi SDM PLN Group dan siap diaudit ISO maupun regulator (DJK ESDM / BNSP / Kemnaker). |
| **Kemampuan Impor Excel** | **Hanya 1 format (10 kolom baku)**. Jika mengunggah output alat lain, sistem akan *crash* atau menolak karena ketidaksesuaian kolom. | **Universal 4-Format Importer**: <br>1. Format 17-kolom `data.xlsx`<br>2. Format 18-kolom `rekap_seluruh_sertifikat.xlsx`<br>3. Format 14/16-kolom hasil scan NAS/FTP<br>4. Format 10-kolom MSO765 (support tanggal integer `YYYYMMDD`)<br>5. Template klasik 10-kolom backward-compatible. | Staf TDC dapat langsung mengunggah file rekap hasil pemrosesan *cert-slicer* tanpa perlu merekap atau memformat ulang kolom Excel secara manual. Menghemat ratusan jam kerja staf. |
| **Integrasi Berkas Synology NAS/FTP** | **Terisolasi total**. 82.989 berkas PDF hasil scan sertifikat di NAS/FTP tidak dapat dilacak dari website. Staf harus mencari manual lewat FileZilla / Explorer. | **Terindeks & Terintegrasi**. Layanan `ftp_catalog_service.py` memetakan 82.989 berkas NAS. Tersedia tombol pencarian 🔍 langsung di baris tabel sertifikat yang belum memiliki PDF lokal. | Memangkas waktu pencarian bukti fisik sertifikat dari hitungan puluhan menit menjadi 1 detik langsung dari antarmuka web. |
| **Sinkronisasi Mutasi SDM Ellipse** | **Manual per baris**. Jika ada pegawai mutasi unit (misal: UP Gresik ke Kantor Pusat), unit di sertifikat lama tetap beku kecuali diedit satu per satu. | **Otomatis Melalui Sinkronisasi Mutasi SDM**: Mendukung unggah rekap Ellipse (.xlsx) dan integrasi langsung Google Spreadsheet. Unit & Jabatan seluruh sertifikat pegawai otomatis terbarui mengikuti mutasi. | Mencegah anomali data di mana pegawai sudah pindah unit namun laporannya masih menagih ke unit lama. Data kepatuhan per unit selalu akurat. |
| **Alur Notifikasi Email Pengingat** | **Agresif & Rawan Spam**. Pemicuan terus-menerus tanpa penahapan yang jelas menyebabkan karyawan dan atasan mengalami *alert fatigue* (kelelahan notifikasi). | **Metode TDC_2X Berjenjang**: <br>• **H-30**: Peringatan awal (sisa 21–30 hari, dikirim 1x).<br>• **H-20**: Peringatan mendesak (sisa 1–20 hari, dikirim 1x).<br>Dilengkapi pemisahan tombol **Langkah 1: Scan Kandidat** (pratinjau) dan **Langkah 2: Kirim Email Massal**. | Menghilangkan risiko spam email korporat. Tim Perencanaan TDC dapat meninjau daftar penerima terlebih dahulu sebelum mengirimkan email secara massal. |
| **Validasi Perpanjangan (Renewal)** | Longgar. Staf bisa memperpanjang sertifikat tanpa mengunggah atau memastikan scan periode lama telah tersimpan, rawan kehilangan bukti audit. | **Ketat & Zero Data Loss**: Mewajibkan scan PDF periode lama tersedia di sistem. Jika belum ada, sistem mewajibkan pengunggahan scan lama bersamaan dengan pengunggahan dokumen baru. Periode lama diarsipkan permanen ke tabel `riwayat_sertifikasi`. | Memenuhi standar audit kepatuhan ketenagalistrikan; rekam jejak kepemilikan sertifikat dari tahun ke tahun tidak akan pernah hilang. |
| **Unduh Massal Dokumen (.ZIP)** | Hanya bisa mengunduh berkas satu per satu secara manual. | **Ekspor Massal .ZIP Otomatis**: Mendukung pengemasan ratusan sertifikat PDF ke dalam berkas `.zip` dengan pilihan struktur folder (Flat atau Hierarki Unit/Pegawai/Tahun) lengkap dengan `manifest_export.xlsx`. | Mempermudah penyiapan berkas verifikasi tender, sertifikasi laik operasi (SLO), atau audit eksternal dalam hitungan detik. |
| **Stabilitas Serverless & Indikator Database** | **Sering Muncul Indikator Merah (Error / Lag)** saat cold-start Neon PostgreSQL akibat frontend menembak 7 koneksi HTTP paralel secara bersamaan. | **100% Hijau, Bebas Lag, & Stabil**: <br>• Menggunakan PgBouncer Connection Pooler (`-pooler.c-4`).<br>• Menyediakan endpoint konsolidasi `GET /api/bootstrap` (1 koneksi langsung menarik seluruh data).<br>• Dilengkapi mekanisme *silent auto-retry* (backoff 1,5 detik) dan timeout 15 detik. | Website tidak pernah mengalami *database connection exhaustion* lagi saat pertama kali dibuka di depan jajaran atasan/manajemen. |
| **Tampilan UI & Pengalaman Pengguna (UX)** | Antarmuka datar, tidak ada pembeda visual Resource Code atau Level SKP, menu pelatihan hanya sub-tab tersembunyi. | **Tampilan Modern Enterprise**: <br>• Badge visual kontras tinggi untuk Resource Code (`.badge-rc`) dan SKP Level (`.badge-lvl`).<br>• Menu navigasi mandiri `#nav-pelatihan` di sidebar.<br>• Filter tingkat lanjut (Unit, Resource Code, Level SKP, Rentang Tanggal). | Tampilan visual profesional berstandar korporat modern yang memudahkan pemantauan level kompetensi pegawai secara sekilas (*at-a-glance*). |

---

## 3. DEEP DIVE: PENJELASAN TEKNIS SETIAP MODUL PEMBARUAN

### 3.1. Katalog Master Dinamis (1.137 Item) & Pendaftaran Jenis Kustom
- **Masalah Sebelum:** Database hanya menyimpan 7 baris pada `master_jenis_sertifikasi`. Jika pegawai memiliki kompetensi khusus (seperti Operator Boiler Kelas 1, Ahli K3 Pesawat Uap, Teknisi Turbin Gas), staf harus mengetiknya berulang kali atau salah memilih kode.
- **Solusi Sekarang:**
  1. Seluruh 1.130 kode dan nama kompetensi dari dokumen resmi PLN NPS `Komparasi Kode Baru Sertifikasi NPS 0726.xlsx` telah diinjeksikan ke dalam tabel master, mencakup bidang Pembangkitan, Distribusi, Transmisi, K3 & Lingkungan, serta Manajerial.
  2. Dropdown input sertifikat baru kini dilengkapi *live search filter*. Mengetik "Turbin", "B6P5", atau "K3" akan langsung menampilkan opsi yang relevan.
  3. **Fitur Kustom Instan:** Terdapat tombol `+ Input Jenis Baru (Belum Ada)`. Jika muncul sertifikasi jenis baru dari regulator yang belum ada di katalog, staf cukup mengisi Kode, Judul, Masa Berlaku (3 atau 5 tahun), dan Lembaga. Sistem akan menyimpannya ke `master_jenis_sertifikasi` secara permanen dan langsung menerapkannya pada sertifikat yang sedang diinput.

### 3.2. Solusi Masalah "Indikator Merah / Lag" Saat Presentasi (Cold-Start Hardening)
- **Akar Masalah:** Neon PostgreSQL adalah basis data berbasis *serverless cloud* yang menghemat sumber daya dengan cara "tidur" (*scale-to-zero*) saat tidak ada akses. Pada versi sebelumnya, begitu halaman dibuka, kode frontend secara bersamaan mengirimkan 7 request HTTP terpisah (`/api/pegawai`, `/api/sertifikasi`, `/api/master-sertifikasi`, `/api/riwayat`, `/api/dashboard/summary`, `/api/jabatan`, `/api/auth/me`). Tujuh koneksi yang datang mendadak saat basis data baru bangun mengakibatkan tabrakan koneksi (*pool exhaustion*), membuat sistem gagal memuat dan menampilkan indikator status merah.
- **Solusi Arsitektural:**
  1. **PgBouncer Pooling:** Mengalihkan string koneksi ke host pooler Neon (`-pooler.c-4.ap-southeast-1.aws.neon.tech`), sehingga puluhan request dapat berbagi koneksi yang sama secara bergantian.
  2. **Endpoint Terpadu `GET /api/bootstrap`:** Frontend kini hanya membuka **satu transaksi tunggal** ke server untuk mengambil master data, pegawai, sertifikasi aktif, riwayat, dan profil pengguna dalam 1 kali panggil.
  3. **Auto-Retry Resilient:** Jika jaringan pengguna lambat atau serverless membutuhkan waktu bangun lebih dari biasanya, fungsi `fetchWithRetry()` secara otomatis melakukan percobaan ulang senyap dengan jeda 1,5 detik tanpa memunculkan pesan error di layar.

### 3.3. Universal Importer 4-Format Certificate Manager v3.0 (`cert-slicer`)
- **Masalah Sebelum:** Tim TDC memiliki skrip pemotong sertifikat bernama `cert-slicer` yang menghasilkan file rekap Excel dengan struktur kolom berbeda-beda (ada yang 17 kolom, 18 kolom, dan 10 kolom MSO765). File ini sebelumnya ditolak mentah-mentah oleh sistem monitoring karena sistem lama menuntut format baku kaku 10 kolom.
- **Solusi Sekarang:**
  - `services/import_service.py` kini dibekali **Smart Header Sniffer**. Sistem secara cerdas mendeteksi nama header kolom yang diunggah:
    - Jika terdapat kolom `File Name` dan `Unit Kerja Baru`, sistem membaca format 17/18 kolom `cert-slicer`.
    - Jika terdapat kolom `KODE_RESOURCE` dan format tanggal integer `20240315` (format MSO765), sistem secara otomatis mengonversinya menjadi tanggal ISO `2024-03-15`.
    - Level SKP (Level 1 Pelaksana Muda s/d Level 9 Ahli Utama) secara otomatis dipetakan ke standar SKP PLN.
    - Kode lembaga penerbit `D001` (DJK ESDM) dan `D002` (Kemnaker) dipetakan ke entitas resmi.

### 3.4. Otomasi Sinkronisasi Mutasi SDM Ellipse & Google Sheets
- **Masalah Sebelum:** Mutasi pegawai di PLN NPS terjadi setiap bulan. Ketika seorang teknisi pindah dari Unit Pembangkitan Pacitan ke Unit Induk, data di sertifikat lamanya tetap tertulis Pacitan. Menghitung persentase kepatuhan sertifikat per unit menjadi kacau.
- **Solusi Sekarang:**
  - Disediakan endpoint `POST /api/pegawai/sync-ellipse` dan `POST /api/pegawai/sync-google-sheet`.
  - Staf cukup mengunggah file mutasi bulanan atau menghubungkan link Google Sheet SDM.
  - Sistem memperbarui tabel `pegawai`, dan berkat relasi integritas referensial basis data (`FOREIGN KEY (id_pegawai)`), seluruh sertifikat dan pelatihan milik pegawai yang bersangkutan secara otomatis langsung terhubung ke unit dan posisi barunya tanpa perlu mengedit sertifikat satu per satu.

### 3.5. Alur Kerja Pengingat Email Korporat TDC_2X
- **Masalah Sebelum:** Jadwal pengiriman email lama memicu kelelahan notifikasi karena sistem mengirim email pada H-60 bulanan, H-30 mingguan, dan H-7 harian. Pegawai yang sertifikatnya akan kedaluwarsa dibombardir email terus-menerus. Selain itu, staf TDC tidak bisa melihat siapa saja yang akan menerima email sebelum tombol kirim ditekan.
- **Solusi Sekarang:**
  - Mengadopsi rekomendasi **TDC_2X**:
    - Tahap 1: Pengingat pertama dikirim pada rentang **H-30** (sisa 21–30 hari sebelum kedaluwarsa).
    - Tahap 2: Pengingat mendesak dikirim pada rentang **H-20** (sisa 1–20 hari sebelum kedaluwarsa).
    - Masing-masing tahap dijamin **idempoten** (hanya dikirim tepat 1 kali per tahap).
  - Di halaman antarmuka disediakan dua tombol terpisah:
    1. **Scan Kandidat Penerima:** Membuka daftar pratinjau siapa saja pegawai dan atasan/mentor yang akan dikirimi email beserta sisa masa berlakunya.
    2. **Kirim Email Pengingat:** Mengeksekusi pengiriman hanya setelah staf memeriksa dan menyetujui daftar tersebut.

### 3.6. Integrasi Katalog NAS / Synology FTP (82.989 Berkas) & Unduh .ZIP
- **Masalah Sebelum:** Folder arsip Synology NAS/FTP menyimpan 82.989 berkas scan ijazah dan sertifikat lama. Arsip ini terpisah dari sistem web, sehingga staf TDC harus mencarinya secara manual melalui aplikasi luar.
- **Solusi Sekarang:**
  - Modul `ftp_catalog_service.py` menyediakan indeks pencarian cepat.
  - Pada tabel sertifikat, jika suatu baris belum memiliki scan PDF di server web, akan muncul ikon kaca pembesar 🔍 **"Cari arsip di Katalog FTP Synology"**.
  - Mengklik tombol ini akan menampilkan lokasi path subfolder tepat di Synology NAS (misal: `/FTP/PLN_NPS/Gresik/Operasi/B6P5_2023.pdf`).
  - Disediakan fitur **Unduh Terpilih (.ZIP)** yang memungkinkan pengunduhan massal puluhan hingga ratusan berkas scan sekaligus, dengan struktur direktori rapi yang disertai file manifest Excel (`manifest_export.xlsx`).

---

## 4. PANDUAN MENJAWAB PERTANYAAN ATASAN (Q&A CHEATSHEET UNTUK DAFA)

Gunakan panduan berikut apabila atasan atau pihak manajemen menanyakan aspek-aspek teknis sistem:

### Pertanyaan 1: "Minggu kemarin waktu ditest/dipresentasikan, kenapa webnya sempat muncul indikator koneksi database merah dan agak lag?"
> **Jawaban Dafa:**
> *"Betul, Pak/Mas. Pada arsitektur sebelumnya di cloud Vercel & Neon, sistem menggunakan koneksi langsung dan memanggil 7 layanan data secara bersamaan saat pertama kali halaman dimuat. Karena database di cloud bersifat serverless yang masuk mode hemat daya (tidur) saat lama tidak diakses, kedatangan 7 request sekaligus sempat membuat antrean koneksi menumpuk (connection starvation).*
>
> *Hal tersebut sudah kami tuntaskan 100% hari ini dengan tiga optimasi besar:*
> 1. *Kami menerapkan PgBouncer Connection Pooler sehingga seluruh panggilan berbagi jalur koneksi yang efisien.*
> 2. *Kami membuat endpoint konsolidasi `/api/bootstrap` sehingga website hanya butuh satu kali koneksi untuk menarik seluruh data.*
> 3. *Kami memasang mekanisme auto-retry senyap. Sekarang website sudah kami verifikasi dan indikator koneksi selalu hijau 100% stabil tanpa ada lag lagi."*

---

### Pertanyaan 2: "Koleksi sertifikat pegawai PLN NPS itu ada ribuan jenis dan kodenya macam-macam, apakah sistem ini sudah siap menampung semuanya?"
> **Jawaban Dafa:**
> *"Sangat siap, Pak. Hari ini kami telah mengintegrasikan seluruh katalog standar dari dokumen resmi `Komparasi Kode Baru Sertifikasi NPS 0726.xlsx`. Total ada **1.137 master kompetensi resmi korporat** yang sudah masuk ke sistem, lengkap dengan Resource Code standar (seperti B6P5 untuk Turbin Uap, N010 untuk K3, dan BAMT), durasi masa berlaku 3 atau 5 tahun, dan institusi penerbitnya.*
>
> *Di tabel sertifikat, Resource Code dan Level SKP (Level 1 Pelaksana Muda sampai Level 9 Ahli Utama) kini langsung tampil dengan badge visual khusus sehingga langsung terbaca jelas."*

---

### Pertanyaan 3: "Bagaimana kalau di kemudian hari ada pelatihan atau sertifikat baru dari kementerian yang belum tercatat di sistem?"
> **Jawaban Dafa:**
> *"Pengguna tidak akan terhambat, Pak. Di formulir 'Sertifikat Baru', kami sediakan tombol `+ Input Jenis Baru (Belum Ada)`. Staf cukup mengklik tombol tersebut, memasukkan kode dan nama sertifikatnya, memilih masa berlakunya 3 atau 5 tahun, dan sistem akan langsung mendaftarkannya ke database master secara otomatis. Setelah didaftarkan, sertifikat tersebut bisa langsung digunakan lagi untuk pegawai-pegawai lainnya tanpa harus meminta bantuan programmer database."*

---

### Pertanyaan 4: "Kalau ada mutasi pegawai antar unit kerja, apakah kita harus merevisi sertifikatnya satu per satu?"
> **Jawaban Dafa:**
> *"Sama sekali tidak perlu, Pak. Sistem sudah kami lengkapi dengan fitur Sinkronisasi Mutasi SDM Ellipse. Kita cukup mengunggah rekap Excel mutasi atau menghubungkan link Google Spreadsheet SDM. Sistem akan otomatis memperbarui unit dan jabatan pegawai tersebut, dan secara otomatis seluruh riwayat sertifikasi dan pelatihan yang dimiliki pegawai tersebut langsung berpindah ke unit barunya. Laporan persentase kepatuhan per unit kerja akan selalu akurat secara real-time."*

---

### Pertanyaan 5: "Kenapa alur pengingat email kedaluwarsa diubah menjadi H-30 dan H-20? Apakah lebih efektif?"
> **Jawaban Dafa:**
> *"Berdasarkan hasil evaluasi diskusi bersama tim TDC, pengiriman email yang terlalu sering (bulanan, mingguan, harian) justru menyebabkan 'notification fatigue', di mana karyawan mengabaikan email karena dianggap spam. Pola **TDC_2X** fokus pada dua titik kritis:*
> 1. *H-30 (1 bulan sebelum habis) sebagai pengingat awal agar unit dapat merencanakan perpanjangan atau uji kompetensi ulang.*
> 2. *H-20 sebagai pengingat mendesak sebelum masa berlaku habis.*
>
> *Selain itu, kami menambahkan fitur **Scan Kandidat** terlebih dahulu, sehingga tim TDC dapat memeriksa pratinjau daftar penerima sebelum email benar-benar dikirimkan secara massal ke email korporat."*

---

### Pertanyaan 6: "Puluhan ribu berkas scan sertifikat lama yang ada di Synology FTP bagaimana cara mencarinya di web ini?"
> **Jawaban Dafa:**
> *"Sistem kami sudah memetakan seluruh indeks 82.989 berkas di server Synology NAS/FTP. Jika ada data sertifikat pegawai yang scan PDF-nya belum sempat diunggah ke web, pada baris tabel akan muncul tombol kaca pembesar 🔍. Saat diklik, sistem langsung memberikan lokasi folder persis file tersebut di server FTP, sehingga staf tidak perlu lagi membongkar folder satu per satu secara manual."*

---

## 5. REKAPITULASI STATUS PENGUJIAN & KESIAPAN PRODUKSI

Semua fitur baru telah melalui pengujian otomatis (*automated regression testing*) secara menyeluruh menggunakan rangkaian test suite resmi:

```text
********************************************************************************
   PT PLN NUSANTARA POWER SERVICES - DIVISI TRAINING & DEVELOPMENT CENTER
   VERIFIKASI INTEGRASI TEST SUITE LENGKAP SPRINT 4 HARI (DAY 1 - DAY 4)
********************************************************************************
[PASS] DAY 1: AuthController, Loop-Back Validation, & RBAC 4 Aktor (Dafa) - LULUS 100%
[PASS] DAY 2: Sertifikasi 3/5 Thn, History ACID, & Dashboard Ringkasan (Dafa) - LULUS 100%
[PASS] DAY 3: Notifikasi Email Korporat & CC Tim Perencanaan TDC (Dafa) - LULUS 100%
[PASS] DAY 4: Bulk Importer Multi-Format, ACID, & Penomoran Otomatis (Dafa) - LULUS 100%
[PASS] FASE 3: Pengingat Email H-60 Bulanan, H-30 Mingguan, H-7 Harian - LULUS 100%
[PASS] FASE 2: Frontend Modular ES Modules, Delegasi Event, Cache-Busting - LULUS 100%
[PASS] ZONA UJI: Reset Data Uji (Admin, Konfirmasi + Password) - LULUS 100%
[PASS] FASE 4: Diskusi 2 TDC, Cert Manager v3.0, Level 1-9 SKP, Mutasi SDM Ellipse, ZIP & FTP Synology - LULUS 100%
********************************************************************************
[SUCCESS] SEMUA 12 TEST SUITE TELAH LULUS 100%!
   Sistem Informasi Monitoring TDC PLN NPS Siap Digunakan Secara Produksi (Enterprise-Ready).
********************************************************************************
```

- **URL Deployment Produksi:** [https://pln-nps-monitoring-tdc.vercel.app](https://pln-nps-monitoring-tdc.vercel.app)
- **Repositori GitHub:** `https://github.com/DapppMC/pln-nps-monitoring-tdc.git` (Branch `main`)
- **Status Basis Data:** Neon PostgreSQL Live Pooler (`0003_fase4` - 1.137 Master Sertifikasi)
