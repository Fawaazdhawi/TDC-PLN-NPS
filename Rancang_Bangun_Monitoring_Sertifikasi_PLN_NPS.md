# PROPOSAL RANCANG BANGUN & RENCANA PENGEMBANGAN SISTEM
## SISTEM INFORMASI MONITORING PELATIHAN & SERTIFIKASI PEGAWAI
**PT PLN Nusantara Power Services — Divisi Talent Development Center (TDC) / Human Capital Development (HCD)**

---

### Tim Pengembang (Teknik Komputer - Institut Teknologi Sepuluh Nopember):
1. **Ahmad Dafa Salam** (NRP. 5024231024) — *Lead Backend & System Architect*
2. **Theo Kawalisa Pinem** (NRP. 5024231008) — *Database & Data Integration Engineer*
3. **Muhammad Fawwaz Dhawi** (NRP. 5024231052) — *Frontend Integration & Quality Assurance (QA) Specialist*

---

## 1. Pendahuluan & Latar Belakang Masalah

### 1.1 Konteks Proyek
PT PLN Nusantara Power Services (PLN NPS) memiliki ratusan pegawai dengan berbagai kualifikasi teknis dan manajerial (K3, Operasi & Maintenance, Elektrikal, Mekanikal, dan Manajerial). Setiap pegawai wajib memiliki sertifikasi kompetensi yang terakreditasi (BNSP, Kemnaker, DJK ESDM, dsb.) dengan masa berlaku terbatas (umumnya 3 tahun).

### 1.2 Hasil Evaluasi Prototipe Sebelumnya (Kelompok UNESA)
Kelompok sebelumnya telah berhasil menyusun:
* Analisis kebutuhan bisnis dan perancangan antarmuka (UI/UX) yang representatif.
* File rancangan blueprint arsitektur (`Blueprint.drawio`).
* File prototipe tampilan antarmuka (`Web_PLN NPS.html`).

**Namun, sistem tersebut saat ini masih memiliki keterbatasan teknis fundamental:**
1. **Volatile (Tanpa Database)**: Seluruh data hanya disimpan di memori sementara browser (*client-side*). Data hilang saat halaman di-refresh (*F5*) dan tidak terhubung ke server database pusat.
2. **Tidak Mendukung Multi-User**: Perubahan data di satu komputer tidak tersinkronisasi ke komputer staf/admin lainnya.
3. **Dokumen Fisik Belum Tersimpan**: Fitur upload berkas PDF sertifikat belum menyimpan file secara fisik di storage server.
4. **Keamanan Belum Riil**: Belum ada enkripsi kredensial (password hashing) dan mekanisme token sesi otentikasi (JWT / Session-based).

### 1.3 Sasaran & Metodologi Pengembangan (Agile Fast-Track Sprint)
Dengan menerapkan metodologi **Rapid Application Development (RAD)** dan pendekatan **Agile Sprint**, proyek ini dapat diakselerasi secara terukur karena:
* Desain antarmuka (UI/UX) telah mencapai kesiapan 90% dari hasil perancangan kelompok sebelumnya.
* Dari tim kami melakukan pembagian: Backend & Security (Dafa), Database & ETL (Theo), dan Frontend & Quality Assurance (Fawwaz).
* Penggunaan framework modern berkinerja tinggi (Python FastAPI & MySQL 8.0) yang memungkinkan siklus pengembangan, integrasi, dan deployment selesai dalam **1 minggu kerja (Senin s.d. Jumat)**.

---

## 2. Arsitektur Sistem (Three-Tier Enterprise Architecture)

Sistem dirancang menggunakan arsitektur **Three-Tier Architecture (Client-Server)** yang modular, terukur, dan mudah dirawat:

```mermaid
graph TD
    subgraph Client_Tier ["1. Client Tier (Presentation)"]
        UI_Admin["Web Browser (Admin TDC)"]
        UI_Staff["Web Browser (Staff TDC)"]
        UI_User["Web Browser (Pegawai/Viewer)"]
    end

    subgraph Application_Tier ["2. Application Tier (FastAPI REST Backend)"]
        Gateway["API Gateway / Uvicorn Server"]
        Auth_Mod["Auth & RBAC Service (JWT/Bcrypt)"]
        Cert_Mod["Certification & Reminder Engine"]
        Train_Mod["Training Management Service"]
        Import_Mod["Excel/CSV ETL & Parsing Engine"]
        File_Mod["Document Storage & Security Service"]
        Report_Mod["Export & Reporting Engine (Excel/PDF)"]
    end

    subgraph Data_Tier ["3. Data & Storage Tier"]
        DB[(MySQL 8.0 Enterprise Database)]
        Storage[("Local / Server Volume File Storage (.pdf)")]
    end

    UI_Admin -->|HTTPS / JSON API| Gateway
    UI_Staff -->|HTTPS / JSON API| Gateway
    UI_User -->|HTTPS / JSON API| Gateway

    Gateway --> Auth_Mod
    Gateway --> Cert_Mod
    Gateway --> Train_Mod
    Gateway --> Import_Mod
    Gateway --> File_Mod
    Gateway --> Report_Mod

    Auth_Mod --> DB
    Cert_Mod --> DB
    Train_Mod --> DB
    Import_Mod --> DB
    Report_Mod --> DB
    File_Mod --> Storage
    Cert_Mod -.-> File_Mod
```

* **Frontend**: HTML5, Modern Vanilla JS / Fetch API, Chart.js, SheetJS, tema visual resmi PLN NPS.
* **Backend**: Python FastAPI (Asynchronous, High-Performance, Type-Safe via Pydantic, Auto Swagger Documentation).
* **Database**: MySQL Server 8.0 (Relational, Foreign Keys, Triggers, Constraints, Indexing).
* **Document Storage**: Penyimpanan lokal terstruktur server dengan sanitasi nama file standar PLN (`NID_NAMA_JUDUL.pdf`).

---

## 3. Alur Kerja Sistem (Flowchart Bisnis Utama)

### 3.1 Alur Autentikasi & Pembagian Hak Akses (RBAC)

```mermaid
flowchart TD
    Start([User Membuka Halaman Login]) --> InputForm[Input NID Pegawai & Password]
    InputForm --> Submit[Kirim Request POST /api/auth/login]
    Submit --> VerifyNID{Apakah NID Terdaftar?}
    VerifyNID -- Tidak --> ErrorAuth[Tampilkan: NID atau Password Salah]
    VerifyNID -- Ya --> VerifyPass{Apakah Password Hash Cocok?}
    VerifyPass -- Tidak --> ErrorAuth
    VerifyPass -- Ya --> GenToken[Generate JWT Token & Identifikasi Role]
    GenToken --> RoleCheck{Cek Role Pengguna}
    
    RoleCheck -- Admin --> FullAccess[Akses Penuh: Dashboard, Data Pribadi, Sertifikasi, Pelatihan, Pegawai, History, Import, Kode Jabatan, Kelola User]
    RoleCheck -- Staff --> StaffAccess[Akses Operasional: Semua Fitur Kecuali Kelola User]
    RoleCheck -- Person --> PersonAccess[Akses Pegawai: Dashboard Pribadi & Data Diri Mandiri]
    
    FullAccess --> EndDashboard([Masuk ke Dashboard Utama])
    StaffAccess --> EndDashboard
    PersonAccess --> EndDashboard
```

### 3.2 Alur Logika Reminder & Klasifikasi Masa Berlaku Sertifikasi

```mermaid
flowchart TD
    Start([Data Sertifikasi Dimuat]) --> GetDate[Ambil Tanggal Hari Ini: today]
    GetDate --> CalcDays["Hitung: daysLeft = (Tanggal_Berlaku - today) dalam hari"]
    CalcDays --> CheckExpired{daysLeft < 0 ?}
    
    CheckExpired -- Ya --> SetExpired["Status: EXPIRED (Merah)\nKeterangan: Lewat N Hari"]
    CheckExpired -- Tidak --> CheckNear{daysLeft <= Rentang Reminder?\n(Default: 60 hari / 2 Bulan)}
    
    CheckNear -- Ya --> SetNear["Status: AKAN EXPIRED (Kuning)\nKeterangan: Sisa N Hari\nMasuk ke Tabel Reminder Dashboard"]
    CheckNear -- Tidak --> SetActive["Status: AKTIF (Hijau)\nKeterangan: Sertifikat Berlaku Normal"]
    
    SetExpired --> RenderTable[Tampilkan pada Tabel & Update Kartu KPI]
    SetNear --> RenderTable
    SetActive --> RenderTable
```

### 3.3 Alur Resertifikasi / Perpanjangan dengan History Logging

```mermaid
flowchart TD
    Start([Admin/Staff Pilih Sertifikat]) --> ClickExtend[Klik Tombol 'Perpanjang Sertifikasi']
    ClickExtend --> OpenModal[Buka Form Perpanjangan]
    OpenModal --> FillData[Input: Tanggal Kegiatan Baru, Masa Berlaku Baru, Upload File PDF Baru]
    FillData --> SubmitExtend[Kirim ke Endpoint /api/sertifikasi/{id}/extend]
    
    SubmitExtend --> BeginTrx[Mulai Database Transaction]
    BeginTrx --> ArchiveOld["1. Salin Record Sertifikat Lama ke Tabel RIWAYAT (is_history = TRUE)"]
    ArchiveOld --> UpdateActive["2. Perbarui Record Utama dengan Tanggal Baru, File Baru, & Reset Status ke 'Aktif'"]
    UpdateActive --> SaveFile["3. Simpan File PDF Baru dengan Format: NID_Nama_Judul_PERPANJANGAN.pdf"]
    SaveFile --> CommitTrx{Berhasil Semua?}
    
    CommitTrx -- Ya --> Commit[COMMIT Transaksi DB]
    CommitTrx -- Gagal --> Rollback[ROLLBACK Transaksi & Batalkan File]
    Commit --> Finish([Perpanjangan Sukses, Histori Terekam Permanen])
    Rollback --> Error([Tampilkan Pesan Gagal])
```

### 3.4 Alur Import Massal Excel / CSV

```mermaid
flowchart TD
    Start([User Mengunggah File .xlsx / .csv]) --> ReadFile[Backend Menerima Berkas Upload]
    ReadFile --> ValidateExt{Format Valid? (.xlsx / .csv)}
    ValidateExt -- Tidak --> RejectFormat[Tolak: Format Harus Excel/CSV]
    ValidateExt -- Ya --> ParseRows[Ekstrak Header & Baris Data]
    
    ParseRows --> CheckHeader{Header Kolom Sesuai Template?}
    CheckHeader -- Tidak --> RejectHeader[Tolak: Susunan Kolom Tidak Sesuai]
    CheckHeader -- Ya --> LoopRow[Iterasi Setiap Baris Data]
    
    LoopRow --> ValRow{Cek NID & Data Wajib}
    ValRow -- Tidak Valid --> RecordErr[Catat ke Log Error Baris]
    ValRow -- Valid --> CheckExist{Apakah NID/Sertifikat Sudah Ada?}
    CheckExist -- Sudah Ada --> UpdateDB[Update Informasi yang Berubah]
    CheckExist -- Belum Ada --> InsertDB[Insert Record Baru]
    
    UpdateDB --> NextRow{Masih Ada Baris?}
    InsertDB --> NextRow
    RecordErr --> NextRow
    
    NextRow -- Ya --> LoopRow
    NextRow -- Selesai --> SaveLog["Simpan Rangkuman ke Tabel LOG_IMPORT (Waktu, Jumlah Sukses, Jumlah Gagal)"]
    SaveLog --> ReturnModal[Tampilkan Modal Feedback: Total Baris Berhasil Diimpor]
```

### 3.5 Alur & Mekanisme Pengiriman Notifikasi Otomatis (Email & WhatsApp)

Sistem mengimplementasikan mesin pengingat proaktif (*Automated Reminder Engine*) untuk mencegah terjadinya sertifikasi kedaluwarsa tanpa penanganan:

```mermaid
flowchart TD
    Cron(["Background Scheduler (Cron Harian 07:30 WIB)"]) --> QueryDB["Query DB: Cari Sertifikasi Masa Berlaku H-90, H-60, H-30, H-7, H-1"]
    QueryDB --> CheckFound{"Ditemukan Sertifikasi Mendekati Kadaluwarsa?"}
    CheckFound -- Tidak --> Standby(["Standby / Selesai Siklus Hari Ini"])
    CheckFound -- Ya --> LoopData["Iterasi Data Pegawai & Masa Berlaku"]
    
    LoopData --> PrepTemplate["Susun Format Pesan Notifikasi Terstandar PLN NPS:\n(NID, Nama Pegawai, Judul Sertifikat, Sisa Hari, Link Perpanjangan)"]
    
    PrepTemplate --> ChannelCheck{"Pilih Kanal Notifikasi"}
    ChannelCheck --> EmailTrack["Kanal EMAIL (Resmi Kedinasan):\nKirim HTML Email via SMTP Server PLN/Gmail"]
    ChannelCheck --> WATrack["Kanal WHATSAPP (Respon Cepat):\nKirim via WA API Gateway / Tombol Direct wa.me"]
    
    EmailTrack --> RecordLog["Catat ke Tabel LOG_NOTIFIKASI\n(Timestamp, NID, Kanal, Status Sukses/Gagal)"]
    WATrack --> RecordLog
    
    RecordLog --> NextEmp{"Masih Ada Data Pegawai?"}
    NextEmp -- Ya --> LoopData
    NextEmp -- Selesai --> Standby
```

#### Cara Kerja Teknis Arsitektur Notifikasi:
1. **Background Scheduler Engine**:
   - Berjalan secara otomatis di latar belakang menggunakan pustaka `APScheduler` pada Python FastAPI setiap hari kerja pukul 07:30 WIB (sebelum jam kerja dimulai).
   - Menghitung delta hari kedaluwarsa (`DATEDIFF(tanggal_berlaku, CURDATE())`).
   - Menerapkan interval *milestone* berjenjang (anti-spamming): **H-90 (3 Bulan)**, **H-60 (2 Bulan)**, **H-30 (1 Bulan)**, **H-7 (1 Minggu)**, dan **H-1 (Hari Terakhir)**.
2. **Kanal 1: Notifikasi Email (SMTP Resmi Kedinasan)**:
   - Protokol standar `smtplib` / `fastapi-mail` melalui port aman 587 (TLS).
   - Format: Surat dinas digital berbasis *HTML Template* bertema resmi PLN NPS lengkap dengan identitas pegawai, judul sertifikasi, tanggal batas kedaluwarsa, dan tautan langsung (*Call-to-Action*) menuju sistem web.
   - Sangat ideal sebagai bukti administrasi formal kepatuhan sertifikasi.
3. **Kanal 2: Notifikasi WhatsApp (Dua Pendekatan Fleksibel)**:
   - **Pendekatan Otomatis (API Gateway)**: Menggunakan REST API WhatsApp Gateway (seperti Fonnte / Meta Business API) yang menembak pesan langsung dari server ke nomor ponsel pegawai.
   - **Pendekatan Interaktif Cerdas (Direct wa.me Link)**: Tombol *Kirim WhatsApp* pada baris tabel sertifikasi dashboard Admin TDC yang langsung membuka WhatsApp Web dengan teks pengingat terformat rapi satu klik (solusi praktis tanpa biaya API pihak ketiga).
4. **Audit Log Pengiriman (`LOG_NOTIFIKASI`)**:
   - Seluruh histori notifikasi (waktu kirim, kanal, tujuan, status sukses/gagal, dan pesan error jika ada) disimpan ke database untuk monitoring audit.

---

## 4. Perancangan Basis Data Relasional (MySQL 8.0)

Struktur database mengimplementasikan 10 tabel relasional normalisasi ketiga (3NF) pada MySQL 8.0:

```mermaid
erDiagram
    PEGAWAI ||--|| USER : "memiliki akun"
    PEGAWAI ||--o{ SERTIFIKASI : "memiliki"
    PEGAWAI ||--o{ PELATIHAN : "mengikuti"
    PEGAWAI ||--o{ RIWAYAT : "memiliki rekam jejak"
    PEGAWAI }o--|| KODE_JABATAN : "ditugaskan pada"
    
    KODE_JABATAN ||--o{ DETAIL_SERTIFIKASI : "terkait dengan"
    DETAIL_SERTIFIKASI ||--o{ SERTIFIKASI : "mengklasifikasikan"
    DETAIL_PELATIHAN ||--o{ PELATIHAN : "mengklasifikasikan"
    
    USER ||--o{ LOG_IMPORT : "melakukan transaksi impor"
    PEGAWAI ||--o{ LOG_NOTIFIKASI : "menerima notifikasi"
    SERTIFIKASI ||--o{ LOG_NOTIFIKASI : "menjadi rujukan"

    PEGAWAI {
        varchar_20 nid PK
        varchar_150 nama
        varchar_100 email
        varchar_20 no_hp
        varchar_100 jabatan
        varchar_50 kode_jabatan FK
        varchar_100 unit
        datetime created_at
    }

    USER {
        varchar_20 nid PK, FK
        varchar_255 password_hash
        enum role "admin, staff, person"
        datetime last_login
    }

    KODE_JABATAN {
        varchar_50 kode_jabatan PK
        varchar_150 nama_jabatan
        text keterangan
    }

    DETAIL_SERTIFIKASI {
        int id_detail_sertifikasi PK
        varchar_50 kode_jabatan FK
        varchar_200 judul_sertifikasi
        varchar_100 jenis_sertifikasi
        varchar_100 penerbit
        varchar_100 provider
    }

    SERTIFIKASI {
        int id_sertifikasi PK
        varchar_20 nid FK
        int id_detail_sertifikasi FK
        varchar_200 judul_sertifikasi
        varchar_50 jenis_kompetensi
        varchar_100 jenis_sertifikasi
        varchar_50 kode_sertifikasi
        date tanggal_kegiatan
        date tanggal_berlaku
        enum status "Aktif, Akan Expired, Expired"
        varchar_255 file_sertifikat
        boolean is_history
        int diperbaharui_dari FK
        datetime created_at
    }

    DETAIL_PELATIHAN {
        int id_detail_pelatihan PK
        varchar_200 judul_pelatihan
        varchar_50 jenis_kompetensi
        varchar_100 provider
    }

    PELATIHAN {
        int id_pelatihan PK
        varchar_20 nid FK
        int id_detail_pelatihan FK
        varchar_200 judul_pelatihan
        varchar_50 jenis_kompetensi
        varchar_100 provider
        date tanggal_mulai
        date tanggal_selesai
        enum status "Belum Diikuti, Berjalan, Selesai"
        varchar_255 file_sertifikat
        datetime created_at
    }

    RIWAYAT {
        int id_riwayat PK
        varchar_20 nid FK
        varchar_150 nama
        varchar_100 aktivitas "Upload Baru, Perpanjangan, Koreksi Berkas"
        varchar_200 detail_kegiatan
        datetime tanggal_upload
        varchar_255 file_ref
    }

    LOG_IMPORT {
        int id_log PK
        varchar_20 nid_actor FK
        varchar_50 jenis_data "Pegawai, Sertifikasi, Pelatihan"
        int jumlah_total
        int jumlah_sukses
        int jumlah_gagal
        datetime waktu_import
        text catatan_log
    }

    LOG_NOTIFIKASI {
        int id_notifikasi PK
        varchar_20 nid FK
        int id_sertifikasi FK
        enum kanal "Email, WhatsApp"
        varchar_100 tujuan
        text pesan
        enum status "Terkirim, Gagal"
        datetime waktu_kirim
    }
```

---

## 5. Pembagian Peran & Tanggung Jawab Tim

Beban kerja didistribusikan secara terstruktur berdasarkan spesialisasi bidang keilmuan Teknik Komputer yang proporsional dan terfokus:

### 👤 1. Ahmad Dafa Salam (Lead Developer & System Architect)
* **Fokus Utama**: Arsitektur Backend API, Keamanan Informasi, dan Core Business Logic.
* **Tanggung Jawab Spesifik**:
  1. Merancang struktur arsitektur proyek backend menggunakan **Python FastAPI** dan validasi Pydantic schema.
  2. Mengimplementasikan modul autentikasi: Hashing `bcrypt`, sistem token `JWT`, dan middleware proteksi **RBAC** (Admin TDC, Staff, Person).
  3. Membangun logika bisnis penentuan status masa berlaku (*Aktif, Akan Expired, Expired*) dan reminder scheduler.
  4. Mengembangkan transaksi API perpanjangan sertifikasi (pencatatan otomatis ke tabel Riwayat tanpa menghapus data lama).
  5. Mengelola pengujian endpoint melalui Swagger UI `/docs` dan penyiapan berkas peluncur sistem (*Quick Launcher*).

### 👤 2. Theo Kawalisa Pinem (Database & Data Pipeline Engineer)
* **Fokus Utama**: Database Engineering, Integritas Relasi, dan Mesin Pemrosesan Excel (ETL).
* **Tanggung Jawab Spesifik**:
  1. Mengeksekusi dan mengoptimasi skema fisik **MySQL 8.0** (`database_schema.sql`), integritas *Foreign Keys*, dan *Index*.
  2. Menyusun skrip database seeder awal data realistis pegawai PLN NPS untuk kebutuhan simulasi dan pengujian.
  3. Membangun **Mesin Bulk Import Excel/CSV**: validasi pemetaan kolom, penanganan error baris, dan pencatatan riwayat di `LOG_IMPORT`.
  4. Membangun mesin ekspor laporan rekapitulasi data (Excel `.xlsx` dan ringkasan tabular).
  5. Mengembangkan modul master data Kode Jabatan dan mekanisme otomatis penugasan kode jabatan.

### 👤 3. Muhammad Fawwaz Dhawi (Frontend Integration & Quality Assurance Specialist)
* **Fokus Utama**: Integrasi Antarmuka Web, Pengalaman Pengguna (UI/UX), dan Pengujian Kualitas Sistem (QA).
* **Tanggung Jawab Spesifik**:
  1. Mengintegrasikan file antarmuka `Web_PLN NPS.html` dengan REST API backend (penggantian data lokal dengan *Asynchronous Fetch API*).
  2. Mengelola interaktivitas formulir dan penanganan berkas unggahan PDF sertifikat (validasi ukuran berkas, format PDF, dan modal pratinjau dokumen).
  3. Menjamin keselarasan tampilan visual dan navigasi antarmuka sesuai dengan 21 wireframe `Blueprint.drawio`.
  4. Memimpin **Quality Assurance (QA) & User Acceptance Testing (UAT)**: menyusun dan mengeksekusi skenario uji fungsional mencakup 13 Use Case untuk memastikan sistem bebas *bug*.
  5. Menyusun buku panduan operasional (*User Manual Guide*) untuk mempermudah pegawai dan staf Divisi TDC dalam mengoperasikan sistem.

---

## 6. Rencana Timeline Fast-Track 1 Minggu (Senin s.d. Jumat)

Dengan memanfaatkan kesiapan prototipe antarmuka serta arsitektur modular yang terdefinisi dengan jelas, proyek ditargetkan tuntas dalam **1 minggu kerja**:

| Hari | Target Capaian (Milestone) | Penanggung Jawab |
| :--- | :--- | :--- |
| **Senin** | **Review, ACC Atasan & Setup Fondasi**<br>&bull; Presentasi rancangan ke atasan/pembimbing lapangan PLN NPS.<br>&bull; Eksekusi skema database MySQL 8.0 (`database_schema.sql`).<br>&bull; Setup proyek backend FastAPI, konfigurasi environment, & modul Auth JWT (Login multi-role). | **Dafa, Theo, Fawwaz** |
| **Selasa** | **Core Backend & Manajemen Berkas Fisik**<br>&bull; Pembuatan API CRUD Pegawai, Kode Jabatan, dan Kelola User.<br>&bull; Pembuatan API Sertifikasi (Upload Baru, Kalkulasi Expired, dan Perpanjangan ber-History).<br>&bull; Pembuatan API Pelatihan & modul penyimpanan berkas fisik PDF sertifikat di storage server. | **Dafa & Fawwaz** |
| **Rabu** | **Bulk Import/Export & Integrasi Frontend**<br>&bull; Implementasi dan pengujian parser Bulk Import Excel/CSV dengan pencatatan Log.<br>&bull; Implementasi generator Export Excel & PDF rekapitulasi.<br>&bull; Menghubungkan antarmuka `Web_PLN NPS.html` ke REST API backend (Dashboard, Tabel, Filter, Modal). | **Theo & Fawwaz** |
| **Kamis** | **Audit Trail, Validasi Hak Akses & End-to-End Testing**<br>&bull; Verifikasi alur perpanjangan sertifikat & pencatatan ke tabel Riwayat.<br>&bull; Penegakan hak akses antarmuka (Menu Admin vs Staff vs Pegawai biasa).<br>&bull; Pengujian menyeluruh (*Black-Box Testing*) mencakup 13 skenario use case laporan. | **Dafa, Theo, Fawwaz** |
| **Jumat** | **Packaging, Final Polish & Serah Terima Sistem**<br>&bull; Pengemasan sistem & pembuatan skrip peluncur satu-klik (*Quick Launcher* `run.bat`).<br>&bull; Penyusunan buku panduan pengoperasian singkat (*User Manual Guide*).<br>&bull; Demo live sistem lengkap ke atasan dan serah terima sistem siap pakai (*ready to use*). | **Dafa, Theo, Fawwaz** |

---

## 7. Checklist Kesiapan Presentasi ke Atasan

Dokumen ini siap dijadikan dasar paparan kepada atasan/pembimbing lapangan PLN NPS:
* [x] Identifikasi masalah riil dari prototipe sebelumnya terdefinisikan dengan jelas.
* [x] Solusi teknis menjawab seluruh saran BAB V pada Laporan Magang UNESA.
* [x] Arsitektur sistem 3-tier dijelaskan dengan diagram alur transparan.
* [x] Skema database 9 tabel relasional telah memenuhi normalisasi data enterprise.
* [x] Pembagian tugas tim 3 orang (Dafa, Theo, Fawwaz) terukur, adil, dan saling mendukung.
* [x] Target timeline 1 minggu (Senin - Jumat) terstruktur rapi dengan deliverable harian yang jelas.
* [x] Target akhir adalah sistem **Production Ready** berbasis MySQL terpusat dan siap pakai langsung.
