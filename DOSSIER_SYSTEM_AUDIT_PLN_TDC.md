# 🏛️ SYSTEM ARCHITECTURE & TECHNICAL AUDIT DOSSIER
## PT PLN Nusantara Power Services — Divisi Training & Development Center (TDC)
### Sistem Informasi Terpadu Monitoring Sertifikasi & Pelatihan Pegawai (Enterprise Production)

---

> **CATATAN UNTUK PENGGUNA (USER):**
> Salin (copy) seluruh isi berkas Markdown (`.md`) ini dan tempelkan (paste) langsung ke dalam chat room model AI eksternal yang kamu gunakan. Berkas ini sudah dirancang secara komprehensif mencakup arsitektur, basis data, endpoint API, struktur DOM UI, aturan bisnis korporat, hingga instruksi prompt terstruktur agar AI tersebut memberikan evaluasi tingkat *Principal Software Architect*.

---

```
========================================================================================
   PROMPT INSTRUKSI KHUSUS UNTUK MODEL AI PENELAAH (EXTERNAL PRINCIPAL AI ARCHITECT)
========================================================================================
```

### Kepada Model AI Penelaah:
Anda bertindak sebagai **Principal Enterprise Software Architect, Chief Information Security Officer (CISO), dan Senior Product Strategist** kelas dunia. Anda diminta untuk melakukan audit menyeluruh (*comprehensive peer-review & architectural critique*), menemukan celah teknis maupun fungsional, dan memberikan rekomendasi peningkatan konkret (*actionable improvement blueprint*) untuk sistem informasi enterprise milik **PT PLN Nusantara Power Services (Divisi TDC)** berikut ini.

Sistem ini dikembangkan oleh tim engineering:
1. **Ahmad Dafa Salam (Dafa)** — Lead Engineer / Backend Core, ACID Transaction & Notification Specialist.
2. **Theo Kawalisa Pinem (Theo)** — Database Engineer & Data Governance Specialist.
3. **Muhammad Fawwaz Dhawi (Fawwaz)** — Frontend UI/UX, Component Specialist & QA Engineer.

Setelah Anda membaca seluruh dokumen arsitektur dan spesifikasi kode di bawah, **tolong berikan balasan dalam format Markdown (`.md`) yang terstruktur rapi, presisi, dan siap eksekusi**, mencakup:
1. **Analisis Kekurangan, Potensi Bottleneck, & Celah Keamanan (Gaps & Weaknesses)** disertai solusi kode/arsitekturnya.
2. **Rekomendasi Optimalisasi Teknis (Performance, Database, Serverless, & Security)**.
3. **Penyempurnaan Fitur & UI/UX Experience** (apakah alur kerja pegawai, staf, dan manajemen sudah optimal?).
4. **Ide Inovasi Fitur Baru (Future Feature Roadmap)** yang akan membuat sistem ini menjadi tolok ukur (*benchmark*) sistem sertifikasi terbaik di BUMN ketenagalistrikan Indonesia (misal: AI OCR Slicer sertifikat otomatis, integrasi SSO korporat PLN, WhatsApp gateway, soft-delete audit trail, dll.).
5. **Rencana Implementasi Bertahap (Sprint Execution Plan)** yang dapat langsung saya berikan kembali ke coding assistant (Antigravity/Dafa) untuk dieksekusi secara otomatis.

---

# 📋 DAFTAR ISI DOSSIER TEKNIS
1. [Konteks Bisnis & Filosofi Domain PLN NPS TDC](#1-konteks-bisnis--filosofi-domain-pln-nps-tdc)
2. [Arsitektur Sistem & Infrastruktur Cloud Live](#2-arsitektur-sistem--infrastruktur-cloud-live)
3. [Skema Basis Data Relasional (PostgreSQL Neon)](#3-skema-basis-data-relasional-postgresql-neon)
4. [Backend Core & RESTful API Surface (FastAPI)](#4-backend-core--restful-api-surface-fastapi)
5. [Logika Bisnis Kritis (Critical Business Rules)](#5-logika-bisnis-kritis-critical-business-rules)
6. [Frontend UI/UX Anatomy & State Management](#6-frontend-uiux-anatomy--state-management)
7. [Daftar Fitur Terbaru yang Sudah Live](#7-daftar-fitur-terbaru-yang-sudah-live)
8. [Batasan Sistem Saat Ini (Known Technical Debt / Gaps)](#8-batasan-sistem-saat-ini-known-technical-debt--gaps)
9. [Format Balasan yang Diharapkan dari Model AI](#9-format-balasan-yang-diharapkan-dari-model-ai)

---

## 1. Konteks Bisnis & Filosofi Domain PLN NPS TDC

### 1.1. Profil Organisasi
**PT PLN Nusantara Power Services (PLN NPS)** adalah anak usaha dari subholding PT PLN Nusantara Power yang berfokus pada jasa *Operation & Maintenance (O&M)* pembangkit listrik di seluruh Indonesia. Unit bisnis ini mengoperasikan PLTU, PLTG, PLTGU, dan EBT dengan aset kritikal bernilai triliunan rupiah.

### 1.2. Peran Divisi Training & Development Center (TDC)
Divisi TDC bertanggung jawab memastikan seluruh personil teknis (operator boiler, teknisi turbin, ahli proteksi, teknisi K3 listrik, dll.) memiliki sertifikasi kompetensi resmi yang valid sesuai regulasi:
- **DJK ESDM** (Direktorat Jenderal Ketenagalistrikan Kementerian ESDM).
- **Kemnaker RI** (Kementerian Ketenagakerjaan).
- **BNSP** (Badan Nasional Sertifikasi Profesi).

### 1.3. Dampak Risiko Bisnis (*Why This System Exists*)
1. **Risiko Hukum & Operasional (*Blackout & Penalties*)**: Pembangkit listrik tidak boleh dioperasikan oleh personil dengan sertifikat kadaluarsa (*expired*). Pelanggaran dapat menyebabkan pencabutan izin operasi unit pembangkit (*SLO*).
2. **Risiko K3 & Fatalitas Kerja**: Pekerjaan tegangan tinggi membutuhkan sertifikasi aktif (*Ahli K3 Listrik / Sertifikasi Kompetensi Ketenagalistrikan*).
3. **Risiko Administratif Pemeliharaan Terlambat**: Sertifikat membutuhkan waktu pengurusan ulang antara 1 hingga 2 bulan (uji kompetensi LSP). Maka notifikasi harus aktif di H-60 dan H-30 sebelum masa berlaku habis.

---

## 2. Arsitektur Sistem & Infrastruktur Cloud Live

```mermaid
flowchart TD
    subgraph ClientLayer ["1. Client Layer (Multi-Role User)"]
        Browser["Modern Browser (Chrome / Edge / Safari / Firefox)"]
        UI["PLN NPS TDC Single Page Application (SPA)\n• Dark/Light Theme\n• Role Switcher (Admin/Staff/Manajemen/Viewer)\n• SheetJS (Excel) + KaTeX + Pure SVG Charts"]
    end

    subgraph EdgeCDN ["2. Global CDN & Hosting (Vercel)"]
        VercelEdge["Vercel Edge Network (Anycast CDN)\nProduction: pln-nps-monitoring-tdc.vercel.app"]
        StaticAsset["Static Asset Engine (index.html, pln_logo.png, styles)"]
        ServerlessFunc["FastAPI Python 3.13 Serverless Function\n(/api/* & /db-viewer)"]
    end

    subgraph DatabaseCloud ["3. Cloud Database Engine (Neon Singapore)"]
        NeonProxy["Neon Serverless Connection Pooler (PgBouncer)\nap-southeast-1.aws.neon.tech"]
        PostgresDB[("PostgreSQL 18 Enterprise DB\n8 Relational Tables (ACID + FK Cascades)")]
    end

    subgraph NotificationLayer ["4. Corporate Communication"]
        SMTPServer["Corporate SMTP Relay Server\n(Port 587 TLS / STARTTLS)"]
        EmailOutbox["Local Fallback Maildir Outbox\n(storage/email_outbox/*.html)"]
    end

    Browser -->|HTTPS Request| VercelEdge
    VercelEdge -->|Zero-Latency Static Cache| StaticAsset
    VercelEdge -->|API Proxy Rewrites| ServerlessFunc
    ServerlessFunc -->|SQLAlchemy 2.0 + Psycopg2 Pool| NeonProxy
    NeonProxy --> PostgresDB
    ServerlessFunc -->|Async SMTP Dispatch| SMTPServer
    ServerlessFunc -->|Audit Trail Backup| EmailOutbox
```

### Spesifikasi Teknis:
- **Arsitektur**: Modern Decoupled MVC / Serverless REST API.
- **Backend**: FastAPI 0.115+, Python 3.13, Pydantic v2, SQLAlchemy 2.0 ORM.
- **Database**: Cloud Neon PostgreSQL 18, Hosted di AWS Singapore (`ap-southeast-1`), PgBouncer Connection Pooling enabled.
- **Frontend**: High-Performance Vanilla ES6+ SPA, CSS Variables Corporate Design System (PLN Blue `#0078C1`, Cyan `#00A2E8`, Yellow `#EAB308`, Red `#DC2626`), SheetJS (xlsx.full.min.js), Pure SVG Charts (Zero Heavy NPM dependencies, zero build-step vulnerability).
- **Deployment URL**:
  - Live Web App: `https://pln-nps-monitoring-tdc.vercel.app/`
  - Live Database Explorer & ERD: `https://pln-nps-monitoring-tdc.vercel.app/db-viewer`
  - GitHub Repo: `https://github.com/DapppMC/pln-nps-monitoring-tdc`

---

## 3. Skema Basis Data Relasional (PostgreSQL Neon)

Database dirancang dengan integritas relasional tinggi, foreign key constraints, unique anti-duplication indexes, dan `ON DELETE CASCADE`.

```mermaid
erDiagram
    kode_jabatan ||--o{ pegawai : "memiliki pegawai (RESTRICT)"
    pegawai ||--|| users : "memiliki akun autentikasi (CASCADE)"
    pegawai ||--o{ sertifikasi : "memiliki sertifikat (CASCADE)"
    pegawai ||--o{ pelatihan : "mengikuti pelatihan (CASCADE)"
    master_jenis_sertifikasi ||--o{ sertifikasi : "kategori masa berlaku 3/5 thn"
    sertifikasi ||--o{ riwayat_sertifikasi : "mengarsipkan sertifikat lama (CASCADE)"
    pegawai ||--o{ log_notifikasi_email : "menerima email notifikasi"
    sertifikasi ||--o{ log_notifikasi_email : "terkait masa expired"

    kode_jabatan {
        int id_jabatan PK
        varchar kode_jabatan UK "JBT-TDC-01"
        varchar nama_jabatan
        varchar divisi_unit
        varchar level_struktural
    }

    pegawai {
        int id_pegawai PK
        varchar nid UK "9510004D"
        varchar nama_lengkap
        int id_jabatan FK
        varchar email_korporat UK "NOT NULL"
        varchar unit_kerja
        smallint status_aktif "1 = Aktif"
    }

    users {
        int id_user PK
        int id_pegawai FK,UK
        varchar username UK
        varchar password_hash "Bcrypt"
        enum role "admin, staff, manajemen, viewer"
        smallint is_active
    }

    master_jenis_sertifikasi {
        int id_jenis_sertifikasi PK
        varchar kode_sertifikasi UK "SKT-KIT-01"
        varchar nama_sertifikasi
        int masa_berlaku_tahun "3 atau 5 Tahun"
        varchar lembaga_penerbit "Kemnaker / DJK / LSP"
        varchar kategori_bidang
    }

    sertifikasi {
        int id_sertifikasi PK
        int id_pegawai FK
        int id_jenis_sertifikasi FK
        varchar nomor_sertifikat
        varchar judul_sertifikasi
        int tahun_sertifikasi
        date tgl_terbit
        date tgl_expired
        enum status_masa_berlaku "AKTIF, WARNING, EXPIRED"
        varchar file_pdf_path
    }

    riwayat_sertifikasi {
        int id_riwayat PK
        int id_sertifikasi_asal FK
        int id_pegawai FK
        varchar nomor_sertifikat_lama
        int tahun_lama
        date tgl_terbit_lama
        date tgl_expired_lama
        timestamp tgl_diperpanjang
        varchar file_pdf_lama
    }

    pelatihan {
        int id_pelatihan PK
        int id_pegawai FK
        varchar judul_pelatihan
        varchar penyelenggara
        int tahun_pelaksanaan
        date tgl_mulai
        date tgl_selesai
        smallint is_non_expired "1 (Always Valid)"
        varchar file_pdf_path
    }

    log_notifikasi_email {
        int id_log PK
        int id_pegawai FK
        int id_sertifikasi FK
        varchar email_tujuan
        varchar cc_tujuan
        varchar jenis_notifikasi "H-60, H-30, H-7, EXPIRED"
        timestamp tgl_kirim
        varchar status_kirim "SENT, FAILED, SKIPPED"
        text pesan_error
    }
```

---

## 4. Backend Core & RESTful API Surface (FastAPI)

Semua endpoint backend dilindungi oleh dependensi RBAC (`require_admin`, `require_admin_or_staff`, `require_manajemen_access`, `require_any_authenticated`, dan `assert_viewer_self_access`):

| Method | Endpoint | Hak Akses | Deskripsi & Aturan Bisnis |
|---|---|---|---|
| `POST` | `/api/auth/login` | Publik | Autentikasi NID + Password Bcrypt. Loop-back modal jika salah. |
| `GET` | `/api/auth/me` | Authenticated | Profil pengguna aktif dan session data. |
| `GET` | `/api/dashboard/summary` | Manajemen, Admin, Staff | Agregasi Bar & Oval Chart (Jumlah/Persentase Aktif, Warning, Expired). |
| `GET` | `/api/sertifikasi` | Authenticated | Daftar sertifikasi (Viewer hanya melihat data diri sendiri). |
| `POST` | `/api/sertifikasi` | Admin, Staff | Unggah sertifikasi baru. Kalkulasi tgl expired otomatis (+3 atau +5 thn). |
| `PUT` | `/api/sertifikasi/{id}/perpanjang` | Admin, Staff | Perpanjangan ACID: data lama diarsipkan ke `riwayat_sertifikasi`, data aktif diperbarui. |
| `GET` | `/api/sertifikasi/{id}/riwayat` | Authenticated | Mengambil seluruh history perpanjangan sertifikat lama. |
| `DELETE` | `/api/sertifikasi/{id}` | **Super Admin** | Hapus sertifikat tunggal beserta riwayat terkait. |
| `POST` | `/api/sertifikasi/bulk-delete` | **Super Admin** | Hapus massal data sertifikasi terpilih secara transaksional. |
| `GET` | `/api/pelatihan` | Authenticated | Daftar pelatihan pegawai (Kategori Non-Expired / Tanpa Expired). |
| `POST` | `/api/pelatihan` | Admin, Staff | Input pelatihan baru. |
| `DELETE` | `/api/pelatihan/{id}` | **Super Admin** | Hapus data pelatihan tunggal. |
| `POST` | `/api/pelatihan/bulk-delete` | **Super Admin** | Hapus massal data pelatihan terpilih. |
| `GET` | `/api/pegawai` | Authenticated | Daftar pegawai beserta jabatan dan unit kerja. |
| `POST` | `/api/pegawai` | Admin, Staff | Tambah pegawai baru (Email korporat wajib NOT NULL UNIQUE). |
| `PUT` | `/api/pegawai/{id}` | Admin, Staff | Perbarui data profil pegawai. |
| `DELETE` | `/api/pegawai/{id}` | **Super Admin** | Hapus data pegawai beserta seluruh cascading data miliknya. |
| `POST` | `/api/pegawai/bulk-delete` | **Super Admin** | Hapus massal pegawai terpilih. |
| `GET` | `/api/jabatan` | **Admin Only** | Daftar kode jabatan. |
| `POST` | `/api/jabatan` | **Admin Only** | Tambah kode jabatan baru. |
| `DELETE` | `/api/jabatan/{id}` | **Admin Only** | Hapus kode jabatan (Dilindungi RESTRICT jika masih ada pegawai). |
| `POST` | `/api/email/kirim-reminder` | Admin, Staff | Pemindaian batch sertifikat mendekati expired & kirim email otomatis. |
| `GET` | `/api/email/logs` | Admin, Staff | Audit log riwayat email terkirim & pencegahan anti-spam. |
| `GET` | `/api/import/template` | Authenticated | Download berkas format baku 10 kolom (.xlsx). |
| `POST` | `/api/import/excel` | Admin, Staff | Ingestion Excel masal dengan deduplikasi 4 parameter: `[NID + Nama + Judul + Tahun]`. |
| `GET` | `/db-viewer` | Authenticated | Visual Explorer tabel relasional dan diagram ERD untuk presentasi database engineer. |

---

## 5. Logika Bisnis Kritis (Critical Business Rules)

1. **Aturan Masa Berlaku Dinamis (3 vs 5 Tahun)**:
   - Dihitung presisi berdasarkan Master Data Sertifikasi:
     - Sertifikasi K3 & Keselamatan Operasi = **3 Tahun** (Kemnaker / DJK).
     - Sertifikasi Kompetensi Manajerial / Keahlian Utama = **5 Tahun** (BNSP / Institusi Khusus).
   - Backend memvalidasi dan otomatis menetapkan: `tgl_expired = tgl_terbit + masa_berlaku_tahun`.
2. **Aturan Status 3 Warna (Green-Yellow-Red)**:
   - **AKTIF (Hijau)**: Sisa hari $> 60$ hari.
   - **WARNING / AKAN EXPIRED (Kuning)**: $0 \le \text{Sisa hari} \le 60$ hari.
   - **EXPIRED / KADALUARSA (Merah)**: Sisa hari $< 0$ hari (sudah lewat dari tanggal kadaluarsa).
3. **Aturan Pelatihan Non-Expired**:
   - Pelatihan (Training / Seminar / Workshop) **TIDAK MEMILIKI TANGGAL EXPIRED**. Sekali diambil, kompetensinya melekat seumur hidup (`is_non_expired = 1`). Kolom yang dicatat adalah Tanggal Mulai dan Tanggal Selesai.
4. **Pencegahan Data Ganda (Deduplikasi 4 Parameter)**:
   - Saat import Excel massal, data tidak boleh dobel. Sistem memeriksa kombinasi:
     $$\text{Unique Key} = \text{NID} + \text{Nama Pegawai} + \text{Judul Sertifikasi} + \text{Tahun Perolehan}$$
   - Baris duplikat otomatis di-*skip* dan ditampilkan dalam log ringkasan.
5. **Anti-Spam Email Notifikasi**:
   - Notifikasi dikirimkan ke email pegawai bersangkutan dan wajib **CC ke Tim Perencanaan TDC** (`perencanaan.tdc@plnnusantarapower.co.id`).
   - Sistem memeriksa tabel `log_notifikasi_email`. Jika kombinasi `[id_sertifikasi + jenis_notifikasi]` sudah terkirim pada periode berjalan, pengiriman akan di-skip agar tidak terjadi pengulangan email (spam).
6. **Penamaan Berkas PDF Terstandar Otomatis**:
   - Pola format penyimpanan berkas PDF:
     $$\text{Format: } \langle\text{NID}\rangle\_\langle\text{Nama}\rangle\_\langle\text{Kode/Judul}\rangle\_\langle\text{Tahun}\rangle\text{.pdf}$$
     *Contoh*: `9510004D_Budi_Santoso_SKK-KON-05_2026.pdf`.

---

## 6. Frontend UI/UX Anatomy & State Management

Aplikasi frontend dibangun sebagai *Single Page Application (SPA)* berbasis Vanilla JavaScript dan CSS Variables korporat, tanpa framework berat (sehingga loading secepat kilat: < 0.2 detik).

### 6.1. Sistem State Terpusat (`window.state`)
```javascript
window.state = {
  role: 'admin',                // 'admin' | 'staff' | 'manajemen' | 'viewer'
  currentUser: { ... },         // NID, Nama, Role, Email
  sertifikasi: [ ... ],         // Data aktif sertifikasi
  pelatihan: [ ... ],           // Data pelatihan non-expired
  pegawai: [ ... ],             // Master pegawai
  kodeMaster: [ ... ],          // Master kode jabatan
  masterSertifikasi: [ ... ],   // Master durasi 3/5 thn
  selected: new Set(),          // Set of ID sertifikasi terpilih (untuk export/bulk-delete)
  selectedLat: new Set(),       // Set of ID pelatihan terpilih
  selectedPeg: new Set(),       // Set of NID pegawai terpilih
  selMode: false,               // Toggle mode pilih sertifikasi
  selModeLat: false,            // Toggle mode pilih pelatihan
  userRoles: { ... },           // Dynamic RBAC override registry
  emailLogs: [ ... ]            // Log pengiriman email notifikasi
};
```

### 6.2. Dekomposisi 10 Tampilan Utama (*Views Hierarchy*)

1. **Top Bar & Role Switcher Bar**:
   - Header korporat dengan indikator role real-time.
   - Tombol Theme Toggle (Dark Mode vs Light Mode).
   - Quick Demo Switcher (memungkinkan penilai atau manajemen mencoba 4 persona aktor dalam 1 klik tanpa logout: Admin, Staff, Manajemen, Viewer).
2. **Sidebar Navigasi Cerdas (Collapsible & RBAC Protected)**:
   - Sidebar dengan logo resmi PLN dan tombol minimize.
   - Menu beradaptasi secara otomatis sesuai peran (Viewer hanya melihat *Data Pribadi Saya*; Manajemen hanya melihat *Dashboard Eksekutif*; Admin melihat seluruh menu pengaturan).
3. **View 1: Dashboard Utama (`#view-dashboard`)**:
   - Filter Tahun (2026, 2025, 2024, Semua).
   - 4 KPI Widget Cards: Total Sertifikasi, Aktif (Hijau), Warning (Kuning), Expired (Merah).
   - Diagram Batang (Progress Bar indikator warna dengan persentase).
   - Diagram Oval/Donut (SVG vector dengan animasi transisi status).
   - Quick Action & Banner Notifikasi Email mendekati expired.
4. **View 2: Monitoring Sertifikasi (`#view-sertifikasi`)**:
   - Segmented Tab Nav: Data Sertifikasi | Data Pelatihan | Riwayat & Arsip.
   - Multi-Filter Toolbar: Pencarian teks NID/Nama, Filter Status (Aktif/Akan Expired/Expired), Filter Lembaga/Provider, Filter Tahun, Filter Judul.
   - Tombol Aksi:
     - `+ Upload Sertifikat Baru` (Membuka modal input).
     - `⬇ Export Excel` (Export selektif cerdas).
     - `🗑 Hapus Terpilih` (Bulk delete khusus Admin dengan konfirmasi protektif).
     - `☑ Pilih Sertifikat` & `⬇ Export PDF` (Bulk PDF downloader).
   - Tabel Responsif dengan kolom: Checkbox (Select All di `<th>`), Nama Pegawai, NID, Kode Jabatan, Judul Sertifikasi, Jenis, Lembaga, Kode, Tgl Kegiatan, Tgl Berlaku, Perpanjangan Ke, Status (Badge), Kolom Aksi.
   - Kolom Aksi: Tombol Perpanjang (Renew ACID), Tombol Riwayat (Modal History arsip lama), Tombol Ganti Scan PDF, Tombol Download PDF, dan **Tombol Hapus Merah (Khusus Admin)**.
5. **View 3: Data Pelatihan (`#view-pelatihan`)**:
   - Menampilkan daftar pelatihan non-expired dengan kolom Mulai, Selesai, Lembaga Penyelenggara.
   - Dilengkapi checkbox Select All, Export Excel terseleksi, Bulk Delete Admin, dan Single Row Delete Admin.
6. **View 4: Riwayat & Arsip (`#view-history`)**:
   - Menampilkan sertifikat-sertifikat periode lama yang sudah digantikan oleh sertifikat perpanjangan baru.
   - Bukti kepatuhan audit historis PLN: data lama tidak pernah ditimpa atau dihapus oleh perpanjangan.
7. **View 5: Data Pegawai (`#view-pegawai`)**:
   - Menampilkan seluruh pegawai PLN NPS Divisi TDC.
   - Kolom Checkbox Select All, NID, Nama, Unit Kerja, Kode Jabatan.
   - Tombol Tambah Pegawai, Bulk Delete Pegawai, dan Single Delete Pegawai (dengan peringatan CASCADE).
8. **View 6: Notifikasi Email (`#view-email`)**:
   - Panel Trigger Pengiriman Reminder Otomatis.
   - Tabel Log Email dengan status pengiriman (Terkirim / Di-skip), alamat email korporat, CC Tim Perencanaan TDC, dan stempel waktu.
9. **View 7: Bulk Import Excel (`#view-import`)**:
   - Tombol Download Template Baku 10 Kolom (.xlsx).
   - Drag & Drop Zone berkas spreadsheet Excel.
   - Preview tabel hasil parsing sebelum di-commit (menandai baris "Masuk" hijau vs "Di-skip" merah jika terdeteksi duplikat).
10. **View 8 & 9: Pengaturan Sistem (Admin Only)**:
    - *Kelola Jabatan* (`#view-kode`): CRUD kode jabatan dan penugasan jabatan ke pegawai yang masih kosong.
    - *Kelola User & Role* (`#view-user`): Manajemen hak akses pengguna (Viewer, Manajemen, Staff, Admin).
11. **View 10: Data Pribadi Saya (`#view-dataPribadi`)**:
    - Tampilan *self-service* untuk pegawai umum (Viewer).
    - Hanya menampilkan data diri, sertifikasi aktif, riwayat perpanjangan pribadi, dan pelatihan yang diikuti sendiri.

---

## 7. Daftar Fitur Terbaru yang Sudah Live

1. **Selective Excel Export with "Select All"**:
   - Pada tabel Sertifikasi dan Pelatihan, terdapat checkbox **Select All** di header `<th>`.
   - Jika pengguna mengklik tombol *Export Excel* tanpa mencentang data, sistem memunculkan peringatan protektif agar pengguna memilih data terlebih dahulu.
   - Jika pengguna mencentang beberapa nama tertentu (misal: Budi Santoso & Hendri), maka berkas `.xlsx` yang diunduh **hanya memuat data pegawai yang dicentang**.
   - Jika pengguna mencentang *Select All*, maka seluruh data aktif sesuai filter akan diekspor.
2. **Pembersihan Tombol Redundan**:
   - Tombol ganda `Tambah Sertifikasi` dan `Tambah Pelatihan` di bagian header telah dibersihkan. Toolbar kini memiliki 1 tombol utama yang konsisten dan patuh RBAC.
3. **Fitur Hapus Tunggal & Bulk Delete Super Admin (Enterprise Data Hygiene)**:
   - Disediakan tombol tempat sampah (*danger*) per baris tabel untuk Admin.
   - Disediakan tombol *Bulk Delete* di toolbar untuk menghapus banyak data sekaligus.
   - Terhubung ke API FastAPI:
     - `DELETE /api/sertifikasi/{id}` & `POST /api/sertifikasi/bulk-delete`
     - `DELETE /api/pelatihan/{id}` & `POST /api/pelatihan/bulk-delete`
     - `DELETE /api/pegawai/{id}` & `POST /api/pegawai/bulk-delete`
   - Integritas database terjaga aman melalui aturan `CASCADE`.
4. **Verifikasi Test Suite Otomatis 100% Lulus**:
   - Seluruh modul pengujian end-to-end (`run_all_tests.py`) dari Day 1 hingga Day 4 lulus 100% tanpa kegagalan.

---

## 8. Batasan Sistem Saat Ini (Known Technical Debt / Gaps)

Meskipun sistem sudah enterprise-ready dan live di Vercel + Neon, tim mengidentifikasi beberapa hal yang bisa dievaluasi oleh AI penelaah:
1. **Serverless Execution Limits & Cron Scheduler**:
   - Vercel Serverless memiliki batasan *timeout* dan tidak memiliki *persistent daemon background process* secara native (kecuali Vercel Cron Jobs).
   - Pengiriman email otomatis saat ini dipicu secara manual via endpoint `/api/email/kirim-reminder` atau membutuhkan external cron webhook.
2. **Client-Side vs Server-Side Pagination**:
   - Saat ini tabel dirender di sisi browser (client-side) dari kumpulan data state. Jika data pegawai PLN bertambah menjadi $> 10.000$ baris, sistem membutuhkan pagination server-side berbasis SQL `LIMIT` & `OFFSET` atau cursor-based.
3. **Autentikasi & Identity Provider**:
   - Saat ini menggunakan Bcrypt NID + password internal dan session token. Belum terintegrasi dengan *Single Sign-On (SSO)* korporat PLN (seperti Microsoft Azure AD / OAuth2 / LDAP korporat PLN).
4. **Hard Delete vs Soft Delete**:
   - Fitur hapus saat ini melakukan *hard delete* langsung dari database (dengan CASCADE). Untuk standar audit ISO/BUMN ketat, pertimbangkan apakah dibutuhkan *soft delete* (`deleted_at TIMESTAMP`) atau tabel khusus audit log penghapusan data.
5. **PDF File Storage**:
   - Berkas PDF sertifikat saat ini disimpan di filesystem lokal / blob memori prototipe. Dalam skala nasional, idealnya disimpan di Object Storage terenkripsi (AWS S3 / Cloudflare R2 / Google Cloud Storage) dengan *presigned URL*.

---

## 9. Format Balasan yang Diharapkan dari Model AI

Kepada Model AI penelaah, mohon berikan tinjauan arsitektur Anda dengan format laporan Markdown (`.md`) berikut agar mudah dibaca dan dieksekusi:

```markdown
# 🚀 LAPORAN AUDIT & BLUEPRINT PENYEMPURNAAN SISTEM MONITORING PLN NPS TDC

## 1. Executive Evaluation & Architecture Score
- Skor Arsitektur Keseluruhan (0 - 100):
- Evaluasi Kekuatan Sistem Saat Ini:
- Celah / Risiko Terbesar yang Harus Segera Ditangani:

## 2. Analisis Kelemahan (Gaps & Weaknesses) dan Solusi Konkret
### 2.1. Keamanan & Autentikasi (Security & Auth)
[Uraikan temuan + solusinya]
### 2.2. Kinerja & Skalabilitas Basis Data (Database & Neon Performance)
[Uraikan temuan + solusinya]
### 2.3. Keandalan Serverless & Scheduler Email (Vercel & Cron Reliability)
[Uraikan temuan + solusinya]
### 2.4. Pengalaman Pengguna (UI/UX & Accessibility)
[Uraikan temuan + solusinya]

## 3. Rekomendasi Fitur Baru & Inovasi Tingkat Lanjut (Future Enterprise Roadmap)
- [Fitur 1]: Alasan bisnis, arsitektur, dan cara kerjanya
- [Fitur 2]: ...
- [Fitur 3]: ...

## 4. Rencana Eksekusi Teknis (Step-by-Step Implementation Guide)
Berikan panduan langsung berupa instruksi teknis dan snippet kode untuk dieksekusi oleh Antigravity / Lead Engineer:
- **Sprint 1 (Quick Wins - Security & Stability)**: ...
- **Sprint 2 (Scalability & Storage)**: ...
- **Sprint 3 (Enterprise Integration & Automation)**: ...
```
