# BLUEPRINT ARSITEKTUR MVC, SPESIFIKASI DATABASE, & TRACKING SPRINT 4 HARI (MENUJU PRESENTASI JUMAT)
**Proyek:** Sistem Informasi Monitoring Pelatihan & Sertifikasi Pegawai — PT PLN Nusantara Power Services (Divisi TDC)  
**Mentor / Supervisor:** Mas Risanto (Divisi TDC)  
**Tim Pengembang (Teknik Komputer ITS):**
1. **Ahmad Dafa Salam (Dafa)** — Backend Core, Auth & RBAC 4 Aktor, Logika Masa Berlaku Dinamis (3/5 Tahun), Transaksi Perpanjangan & History, `FileIngestService`, & Sistem Notifikasi Email Otomatis (SMTP).
2. **Theo Kawalisa Pinem (Theo)** — Database Engineer (MySQL 8.0 Skema 8 Tabel), CRUD Master Data (Pegawai, Kode Jabatan, Master Kode Sertifikasi 3/5 Tahun), Bulk Import Excel (Template Baku + Anti-Duplikat 4 Parameter), & Export Laporan.
3. **Muhammad Fawwaz Dhawi (Fawwaz)** — Frontend UI/UX Engineer, Dashboard Eksekutif Aktor Manajemen (Bar Chart & Oval/Donut Chart Hijau-Kuning-Merah + Toggle `"Lihat Detail"`), Fix Bug Sticky Header Tabel, Integrasi Modal Upload/History PDF, & QA Testing.

> **INSTRUKSI KHUSUS UNTUK AI AGENT (ANTIGRAVITY / CURSOR / COPILOT TEMAN KELOMPOK):**  
> Dokumen `.md` ini dirancang sebagai **Single Source of Truth (SSOT)** untuk seluruh anggota tim (Dafa, Theo, Fawwaz). Ketika salah satu anggota tim meminta bantuan AI untuk mengerjakan bagiannya, AI **WAJIB** mematuhi nama tabel database, nama kolom, aturan bisnis, arsitektur `View -> Controller -> Model`, serta pembagian tugas Sprint 4 Hari (Day 1 s.d. Day 4) yang tertulis di dokumen ini agar kode ketiganya langsung kompatibel saat digabungkan (*merge*).

---

## 1. Ringkasan Arahan Mas Risanto & Aturan Bisnis Wajib (Mandatory Business Rules)

1. **Pola Dokumentasi & Kode Berbasis MVC (`View -> Controller -> Model`):**
   - Setiap fitur/Use Case wajib memiliki ketertelusuran (*traceability*) yang jelas: dari **View** (halaman/komponen UI mana) $\rightarrow$ diproses oleh **Controller** (validasi & logika bisnis apa, termasuk *loop-back* kembali ke View jika input tidak valid) $\rightarrow$ mengakses **Model** (tabel database MySQL mana).
   - Semua diagram wajib menggunakan **background putih bersih** (tidak boleh *dark mode*).
2. **Penambahan Aktor ke-4: `Manajemen` (Executive View):**
   - Sistem kini memiliki **4 Role Aktor**: `admin` (Admin TDC), `staff` (Staff TDC), `manajemen` (Manajemen / Eksekutif), dan `viewer` (Pegawai).
   - Hanya **Admin TDC** yang berhak menambah/mengubah/menghapus **Kode Jabatan**.
   - **Manajemen** tidak melihat sertifikat satu per satu di awal, melainkan disajikan **Dashboard Rekap Analisa** berisi **Diagram Batang (Bar Chart)** dan **Diagram Oval (Pie/Donut Chart)** per tahun (misal 2026) dengan indikator warna:
     - 🟢 **Hijau (`AKTIF`)**: Sertifikat masih berlaku (> 60 hari).
     - 🟡 **Kuning (`WARNING`)**: Sertifikat mendekati masa kadaluarsa ($\le 60$ hari / $H-60$ & $H-30$) atau sedang dalam proses perpanjangan.
     - 🔴 **Merah (`EXPIRED`)**: Sertifikat sudah mati/melewati tanggal kadaluarsa.
   - Tabel rincian data yang panjang di bagian bawah **disembunyikan secara default (`hidden`/`collapsed`)** pada tampilan Manajemen, dan hanya muncul ketika tombol **`"Lihat Detail"`** diklik.
3. **Perbedaan Pelatihan vs Sertifikasi & Tabel Master Kode Sertifikasi (3 / 5 Tahun):**
   - **Pelatihan biasa (`pelatihan`)**: Tidak memiliki tanggal kadaluarsa (*Non-Expired*).
   - **Sertifikasi (`sertifikasi`)**: Memiliki masa berlaku spesifik (**3 Tahun** atau **5 Tahun**) tergantung jenis/kodenya.
   - Wajib ada tabel **`master_jenis_sertifikasi`** yang menyimpan `kode_sertifikasi` (data dari Mbak Sekar) beserta `masa_berlaku_tahun` (`3` atau `5`). Saat tanggal terbit diinput, tanggal kadaluarsa dihitung otomatis oleh sistem.
4. **Penyimpanan History Sertifikat Lama Saat Perpanjangan (Data Lama Tidak Boleh Hilang):**
   - Pada prototipe UNESA sebelumnya, perpanjangan sertifikat langsung menimpa (*overwrite*) data dan file PDF lama sehingga histori hilang.
   - Pada sistem baru ini, saat sertifikat diperpanjang, **data & path file PDF sertifikat lama WAJIB dipindahkan lebih dulu ke tabel `riwayat_sertifikasi`** dalam satu transaksi database (ACID), baru kemudian tabel `sertifikasi` diperbarui dengan sertifikat terbaru.
5. **Bulk Import Excel dengan Template Baku & Validasi Anti-Duplikat 4 Parameter:**
   - Sediakan tombol **Download Format Template Excel Baku (`.xlsx` / `.csv`)** di halaman web agar staf tidak salah urutan kolom.
   - Saat proses *Bulk Import*, `BulkImportController` wajib mengecek kombinasi 4 parameter: **`[Nama Pegawai + NID + Judul Sertifikasi/Pelatihan + Tahun]`**. Jika ditemukan baris yang kembar persis, baris duplikat tersebut otomatis di-skip/ditolak dan dicatat di ringkasan hasil import.
6. **Fokus Penuh pada Notifikasi Email Korporat (Tanpa WhatsApp):**
   - Pengingat otomatis hanya dikirim melalui **Email Korporat PLN** (karena setiap pegawai pasti punya email kantor, sehingga kolom `email_korporat` pada tabel `pegawai` bersifat **WAJIB / `NOT NULL`**).
   - Email pengingat ($H-60$ dan $H-30$ sebelum expired) dikirim ke **Pegawai pemilik sertifikat** dan di-**CC ke Tim Perencanaan TDC** (untuk kebutuhan penganggaran/budgeting pelatihan ulang).
7. **Standarisasi Nama File PDF & Arsitektur Modular `FileIngestService`:**
   - Setiap file scan sertifikat PDF yang masuk ke server wajib di-rename otomatis oleh `FileIngestService` menjadi format baku:
     `{NID}_{NamaPegawai}_{KodeSertifikasi}_{Tahun}.pdf` (contoh: `8911234Z_Budi_Santoso_SKT-KIT-01_2026.pdf`).
   - Desain service ini dibuat modular agar ke depannya siap menerima integrasi *plug-and-play* dari modul pemotong/pembaca PDF otomatis (*batch PDF ingestion*).

---

## 2. Matriks Perbedaan Sistem (Before UNESA vs After Tim ITS) & Pemetaan MVC

| No | Modul / Fitur | Kondisi Sebelumnya (Prototipe UNESA) | Hasil Pengembangan Baru (Tim ITS + Revisi Mas Risanto) | Pemetaan Komponen MVC (`View -> Controller -> Model`) |
| :--- | :--- | :--- | :--- | :--- |
| **1** | **Pembagian Role & Aktor** | Hanya 3 aktor (`Admin`, `Staff`, `Viewer`). Belum ada tampilan eksekutif. | **4 Aktor:** `Admin TDC`, `Staff TDC`, `Manajemen` **[BARU]**, & `Viewer`. Hak kelola Kode Jabatan dikunci khusus Admin. | **View:** `LoginView`, `ManajemenDashboardView`<br>**Controller:** `AuthController`, `RoleMiddleware`<br>**Model:** `UserModel`, `PegawaiModel`, `JabatanModel` |
| **2** | **Visualisasi Dashboard & Sticky Tabel** | Menggunakan *Line Chart* (grafik garis) yang membingungkan & tabel panjang langsung terbuka penuh. Header tabel hilang saat di-scroll. | Diganti menjadi **Bar Chart** & **Oval (Donut/Pie) Chart** per tahun (Hijau=Aktif, Kuning=Warning, Merah=Expired). Tabel bawah pada Manajemen disembunyikan di awal dengan tombol toggle **`"Lihat Detail"`**. Bug *Sticky Header* diperbaiki. | **View:** `ManajemenDashboardView`, `ChartComponent`, `TabelRincianView`<br>**Controller:** `DashboardController`<br>**Model:** `SertifikasiModel` |
| **3** | **Durasi Sertifikasi vs Pelatihan** | Masa berlaku sertifikasi diasumsikan seragam dan belum memiliki tabel master durasi per kode sertifikasi. | **Pelatihan** ditetapkan tanpa masa expired. **Sertifikasi** mengacu pada Tabel Master Kode Sertifikasi yang menyimpan durasi **3 Tahun** atau **5 Tahun**. | **View:** `KodeSertifikasiView`<br>**Controller:** `MasterSertifikasiController`<br>**Model:** `MasterSertifikasiModel` (`master_jenis_sertifikasi`) |
| **4** | **Perpanjangan & History Sertifikat** | Saat sertifikat diperpanjang, data & file PDF lama langsung tertimpa (*overwrite*) sehingga rekam jejak hilang. | Saat diperpanjang, data & file PDF lama otomatis dipindahkan ke tabel **History (`riwayat_sertifikasi`)**. File PDF di-rename otomatis dengan format `{NID}_{Nama}_{Kode}_{Tahun}.pdf`. | **View:** `SertifikasiModalView`, `RiwayatModalView`<br>**Controller:** `SertifikasiController`, `FileIngestService`<br>**Model:** `SertifikasiModel`, `RiwayatSertifikasiModel` |
| **5** | **Bulk Import Excel & Anti-Duplikat** | Belum ada template baku di web dan belum ada pengecekan baris kembar multi-kolom saat import. | Tersedia tombol **Download Template Excel Baku** & validasi Anti-Duplikat kombinasi **`[Nama + NID + Judul + Tahun]`**. | **View:** `ImportDropzoneView`<br>**Controller:** `BulkImportController`<br>**Model:** `SertifikasiModel`, `PelatihanModel` |
| **6** | **Sistem Pengingat (Notifikasi Email)** | Hanya berupa daftar statis di halaman web (staf harus login manual untuk mengecek). | **Notifikasi Email Otomatis ($H-60$ & $H-30$)** ke Email Korporat Pegawai (kolom wajib) + **CC Tim Perencanaan TDC**. | **View:** `EmailTemplateView`, `ReminderPanelView`<br>**Controller:** `EmailNotificationController`<br>**Model:** `EmailNotificationModel` (`log_notifikasi_email`) |

---

## 3. Spesifikasi Lengkap Database MySQL 8.0 (8 Tabel Relasional — Bagian Theo & Dafa)

> Referensi Visual ERD (Latar Putih): `diagram_aset/erd_white_lengkap.png` / `erd_diagram.svg`

Berikut adalah DDL SQL standar untuk ke-8 tabel yang memetakan langsung ke lapisan **Model**:

```sql
-- 1. Tabel Kode Jabatan (Model: JabatanModel) — Hanya Admin yang boleh CRUD
CREATE TABLE kode_jabatan (
    id_jabatan INT AUTO_INCREMENT PRIMARY KEY,
    kode_jabatan VARCHAR(30) NOT NULL UNIQUE,
    nama_jabatan VARCHAR(120) NOT NULL,
    divisi_unit VARCHAR(100) NOT NULL,
    level_struktural VARCHAR(50) DEFAULT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 2. Tabel Pegawai (Model: PegawaiModel) — email_korporat WAJIB (NOT NULL) untuk Notifikasi Email
CREATE TABLE pegawai (
    id_pegawai INT AUTO_INCREMENT PRIMARY KEY,
    nid VARCHAR(30) NOT NULL UNIQUE,
    nama_lengkap VARCHAR(150) NOT NULL,
    id_jabatan INT NOT NULL,
    email_korporat VARCHAR(150) NOT NULL UNIQUE,
    unit_kerja VARCHAR(100) NOT NULL,
    status_aktif TINYINT(1) DEFAULT 1,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_pegawai_jabatan FOREIGN KEY (id_jabatan) REFERENCES kode_jabatan(id_jabatan)
);

-- 3. Tabel Users & RBAC 4 Role (Model: UserModel)
CREATE TABLE users (
    id_user INT AUTO_INCREMENT PRIMARY KEY,
    id_pegawai INT NOT NULL UNIQUE,
    username_nid VARCHAR(30) NOT NULL UNIQUE,
    password_hash VARCHAR(255) NOT NULL,
    role ENUM('admin', 'staff', 'manajemen', 'viewer') NOT NULL DEFAULT 'viewer',
    is_active TINYINT(1) DEFAULT 1,
    last_login TIMESTAMP NULL,
    CONSTRAINT fk_users_pegawai FOREIGN KEY (id_pegawai) REFERENCES pegawai(id_pegawai) ON DELETE CASCADE
);

-- 4. Tabel Master Jenis Sertifikasi 3 / 5 Tahun (Model: MasterSertifikasiModel)
CREATE TABLE master_jenis_sertifikasi (
    id_jenis_sertifikasi INT AUTO_INCREMENT PRIMARY KEY,
    kode_sertifikasi VARCHAR(50) NOT NULL UNIQUE,
    nama_sertifikasi VARCHAR(200) NOT NULL,
    masa_berlaku_tahun TINYINT NOT NULL COMMENT 'Nilai wajib: 3 atau 5 (tahun)',
    lembaga_penerbit VARCHAR(150) DEFAULT NULL,
    kategori_bidang VARCHAR(100) DEFAULT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 5. Tabel Sertifikasi Aktif (Model: SertifikasiModel)
CREATE TABLE sertifikasi (
    id_sertifikasi INT AUTO_INCREMENT PRIMARY KEY,
    id_pegawai INT NOT NULL,
    id_jenis_sertifikasi INT NOT NULL,
    nomor_sertifikat VARCHAR(100) NOT NULL,
    judul_sertifikasi VARCHAR(200) NOT NULL,
    tahun_sertifikasi YEAR NOT NULL,
    tgl_terbit DATE NOT NULL,
    tgl_expired DATE NOT NULL COMMENT 'Otomatis: tgl_terbit + masa_berlaku_tahun (3/5 thn)',
    status_masa_berlaku ENUM('AKTIF', 'WARNING', 'EXPIRED') NOT NULL DEFAULT 'AKTIF',
    file_pdf_path VARCHAR(255) DEFAULT NULL COMMENT 'Format: {NID}_{Nama}_{Kode}_{Tahun}.pdf',
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT fk_sert_pegawai FOREIGN KEY (id_pegawai) REFERENCES pegawai(id_pegawai) ON DELETE CASCADE,
    CONSTRAINT fk_sert_master FOREIGN KEY (id_jenis_sertifikasi) REFERENCES master_jenis_sertifikasi(id_jenis_sertifikasi),
    UNIQUE KEY uq_sertifikasi_dedup (id_pegawai, judul_sertifikasi, tahun_sertifikasi)
);

-- 6. Tabel Riwayat / History Sertifikasi Lama (Model: RiwayatSertifikasiModel)
-- Menyimpan sertifikat lama saat diperpanjang agar data & PDF lama TIDAK HILANG
CREATE TABLE riwayat_sertifikasi (
    id_riwayat INT AUTO_INCREMENT PRIMARY KEY,
    id_sertifikasi_asal INT NOT NULL,
    id_pegawai INT NOT NULL,
    id_jenis_sertifikasi INT NOT NULL,
    nomor_sertifikat_lama VARCHAR(100) NOT NULL,
    tgl_terbit_lama DATE NOT NULL,
    tgl_expired_lama DATE NOT NULL,
    file_pdf_lama_path VARCHAR(255) DEFAULT NULL,
    archived_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    archived_by_user INT DEFAULT NULL,
    CONSTRAINT fk_riwayat_sert FOREIGN KEY (id_sertifikasi_asal) REFERENCES sertifikasi(id_sertifikasi) ON DELETE CASCADE,
    CONSTRAINT fk_riwayat_pegawai FOREIGN KEY (id_pegawai) REFERENCES pegawai(id_pegawai) ON DELETE CASCADE
);

-- 7. Tabel Pelatihan Non-Expired (Model: PelatihanModel)
CREATE TABLE pelatihan (
    id_pelatihan INT AUTO_INCREMENT PRIMARY KEY,
    id_pegawai INT NOT NULL,
    judul_pelatihan VARCHAR(200) NOT NULL,
    penyelenggara VARCHAR(150) DEFAULT NULL,
    tahun_pelaksanaan YEAR NOT NULL,
    tgl_mulai DATE DEFAULT NULL,
    tgl_selesai DATE DEFAULT NULL,
    file_sertifikat_path VARCHAR(255) DEFAULT NULL,
    is_non_expired TINYINT(1) DEFAULT 1 COMMENT 'Selalu 1: Pelatihan tidak punya masa expired',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_pelatihan_pegawai FOREIGN KEY (id_pegawai) REFERENCES pegawai(id_pegawai) ON DELETE CASCADE,
    UNIQUE KEY uq_pelatihan_dedup (id_pegawai, judul_pelatihan, tahun_pelaksanaan)
);

-- 8. Tabel Log Notifikasi Email (Model: EmailNotificationModel)
CREATE TABLE log_notifikasi_email (
    id_notifikasi INT AUTO_INCREMENT PRIMARY KEY,
    id_sertifikasi INT NOT NULL,
    id_pegawai INT NOT NULL,
    email_tujuan VARCHAR(150) NOT NULL,
    cc_tim_perencanaan VARCHAR(150) NOT NULL,
    tipe_pengingat ENUM('H-60', 'H-30', 'EXPIRED') NOT NULL,
    status_kirim ENUM('SENT', 'FAILED', 'PENDING') NOT NULL DEFAULT 'PENDING',
    waktu_kirim TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    pesan_error TEXT DEFAULT NULL,
    CONSTRAINT fk_notif_sert FOREIGN KEY (id_sertifikasi) REFERENCES sertifikasi(id_sertifikasi) ON DELETE CASCADE,
    CONSTRAINT fk_notif_pegawai FOREIGN KEY (id_pegawai) REFERENCES pegawai(id_pegawai) ON DELETE CASCADE
);
```

---

## 4. Alur Teknis MVC (`View -> Controller -> Model`) & Diagram Swimlane

Setiap alur kerja utama telah digambarkan dalam diagram Swimlane berlatar putih di folder `diagram_aset/` dan wajib diimplementasikan sesuai urutan berikut:

### 4.1 Alur MVC 1: Autentikasi Login & Routing 4 Role Aktor
* **File Diagram:** `diagram_aset/mvc_1_auth_login.png`
* **Alur:**
  1. **[View]** `LoginView` menerima input `NID` & `Password` lalu mengirim `POST /auth/login`.
  2. **[Controller]** `AuthController` memvalidasi kelengkapan input. Jika kosong $\rightarrow$ *loop-back* ke `LoginView` dengan pesan error.
  3. **[Model]** `UserModel` & `PegawaiModel` melakukan query `SELECT` berdasarkan `username_nid` beserta `role` dan `id_jabatan`.
  4. **[Controller]** `AuthController` memverifikasi `bcrypt.verify(password, password_hash)`. Jika NID tidak ditemukan atau password salah $\rightarrow$ *loop-back* ke `LoginView` (`"NID / Password salah"`).
  5. **[Controller $\rightarrow$ View]** Jika valid, buat session/JWT dan arahkan sesuai role:
     - `admin` $\rightarrow$ `AdminDashboardView` (Full Akses + Kelola Kode Jabatan)
     - `staff` $\rightarrow$ `StaffDashboardView` (Operasional CRUD, Perpanjangan, & Bulk Import)
     - `manajemen` $\rightarrow$ `ManajemenDashboardView` (Executive Bar/Oval Chart + Toggle `"Lihat Detail"`)
     - `viewer` $\rightarrow$ `ViewerProfileView` (Profil & Unduh Sertifikat Pribadi)

### 4.2 Alur MVC 2: Input & Perpanjangan Sertifikasi, Kalkulasi 3/5 Tahun, & Arsip History
* **File Diagram:** `diagram_aset/mvc_2_sertifikasi_perpanjangan.png`
* **Alur:**
  1. **[View]** `SertifikasiModalView` mengirimkan data form (`id_pegawai`, `id_jenis_sertifikasi`, `nomor_sertifikat`, `tgl_terbit`, `mode: BARU / PERPANJANGAN`) + file scan PDF.
  2. **[Controller $\rightarrow$ Model]** `SertifikasiController` mengambil `masa_berlaku_tahun` (`3` atau `5` tahun) dari `MasterSertifikasiModel` (`master_jenis_sertifikasi`) dan menghitung otomatis `tgl_expired = tgl_terbit + masa_berlaku_tahun`.
  3. **[Controller]** `FileIngestService` memvalidasi file PDF dan otomatis me-rename file menjadi `{NID}_{NamaPegawai}_{KodeSertifikasi}_{Tahun}.pdf`.
  4. **[Controller $\rightarrow$ Model]** Jika `mode == 'PERPANJANGAN'`, jalankan transaksi database (`BEGIN TRANSACTION`):
     - Ambil data sertifikat lama dari `SertifikasiModel`.
     - `INSERT` data & path PDF lama ke `RiwayatSertifikasiModel` (`riwayat_sertifikasi`) agar histori tetap tersimpan (*stay*).
     - `UPDATE` baris pada `SertifikasiModel` (`sertifikasi`) dengan nomor, tanggal terbit/expired, dan path PDF baru.
     - Jika ada kegagalan $\rightarrow$ `ROLLBACK` & *loop-back* pesan error ke `SertifikasiModalView`. Jika sukses $\rightarrow$ `COMMIT`.

### 4.3 Alur MVC 3: Bulk Import Excel (Template Baku) & Deduplikasi 4 Parameter
* **File Diagram:** `diagram_aset/mvc_3_bulk_import_dedup.png`
* **Alur:**
  1. **[View]** `ImportDropzoneView` menyediakan tombol **`Download Template Excel Baku`** (`GET /import/template`) dan area unggah file `.xlsx`/`.csv`.
  2. **[Controller]** `BulkImportController` memeriksa header kolom file Excel terhadap struktur template baku. Jika kolom tidak sesuai $\rightarrow$ tolak file & *loop-back* ke `ImportDropzoneView`.
  3. **[Controller $\rightarrow$ Model]** Untuk setiap baris pada file Excel:
     - Cari `id_pegawai` berdasarkan `NID` pada `PegawaiModel`.
     - Cek duplikasi pada `SertifikasiModel` / `PelatihanModel` dengan memeriksa kombinasi 4 parameter: **`[Nama + NID + Judul + Tahun]`**.
     - Jika **SUDAH ADA (Duplikat)** $\rightarrow$ lewati baris (*skip*) dan tambahkan ke penghitung `skipped_duplicates`.
     - Jika **BELUM ADA (Unik)** $\rightarrow$ masukkan ke antrean *batch insert* beserta kalkulasi `tgl_expired` (3/5 tahun untuk sertifikasi, atau `is_non_expired=1` untuk pelatihan).
  4. **[View]** Tampilkan ringkasan hasil import di `ImportDropzoneView` (contoh: *"120 baris berhasil diimpor, 8 baris duplikat dilewati"*).

### 4.4 Alur MVC 4: Dashboard Eksekutif Manajemen & Scheduler Notifikasi Email
* **File Diagram:** `diagram_aset/mvc_4_dashboard_manajemen_email.png`
* **Alur A — Dashboard Manajemen (Bagian Fawwaz & Dafa):**
  1. Saat aktor `manajemen` membuka `ManajemenDashboardView`, `DashboardController` memanggil query agregasi `COUNT` & persentase pada `SertifikasiModel` yang dikelompokkan berdasarkan `status_masa_berlaku` (`AKTIF` Hijau, `WARNING` Kuning, `EXPIRED` Merah) per tahun.
  2. `ManajemenDashboardView` merender **Bar Chart (Diagram Batang)** dan **Oval/Donut Chart** di bagian utama, sedangkan `TabelRincianView` di bawahnya disembunyikan (`collapsed`) dan baru ditampilkan saat tombol **`"Lihat Detail"`** diklik.
* **Alur B — Notifikasi Email Otomatis (Bagian Dafa):**
  1. Setiap hari pukul `07:30 WIB` (atau saat tombol *Trigger Test Reminder* diklik), `EmailNotificationController` memindai `SertifikasiModel` yang memiliki sisa masa berlaku $\le 60$ hari ($H-60$) atau $\le 30$ hari ($H-30$) dan belum dikirimi email untuk tahapan tersebut pada `EmailNotificationModel` (`log_notifikasi_email`).
  2. `EmailNotificationController` merender template HTML email (`EmailTemplateView`) dan mengirimkan email melalui SMTP ke `pegawai.email_korporat` dengan **CC otomatis ke email Tim Perencanaan TDC**.
  3. Status pengiriman (`SENT` / `FAILED`) dicatat ke tabel `log_notifikasi_email`.

---

## 5. Tabel Tracking Pengerjaan Harian: Sprint 4 Hari (Selasa s.d. Jumat)

> Target utama: **Jumat (Day 4)** seluruh fitur inti, perbaikan UI, database 8 tabel, dan diagram MVC berlatar putih siap dipresentasikan dan didiskusikan kembali bersama Mas Risanto.

| Hari / Target | PIC & Fokus | Detail Task & Bagian yang Dikerjakan | Komponen MVC (`View / Controller / Model`) | Perbedaan yang Dihasilkan (`Before UNESA vs After ITS`) |
| :--- | :--- | :--- | :--- | :--- |
| **Pra-Sprint (Senin)**<br>Review Awal & Alignment | **Dafa, Theo, Fawwaz** | • Presentasi rancang bangun awal ke Mas Risanto & bedah gap prototipe UNESA.<br>• Penyelarasan aturan bisnis baru (4 Aktor, Tabel Master 3/5 Tahun, History Sertifikat Lama, Template Baku Excel, & Fokus Notifikasi Email). | • Evaluasi seluruh View UNESA<br>• Penyusunan Blueprint MVC & Re-desain Diagram Berlatar Putih | Terpetakannya seluruh kelemahan prototipe UNESA & disepakatinya arsitektur MVC terukur (`View -> Controller -> Model`) berlatar putih. |
| **Day 1 (Selasa)**<br>Fondasi DB 8 Tabel, Auth 4 Aktor, & Fix UI Sticky | • **Theo** (DB)<br>• **Dafa** (Backend)<br>• **Fawwaz** (UI) | • **[Theo]** Eksekusi DDL MySQL 8.0 untuk 8 tabel relasional (termasuk `master_jenis_sertifikasi` 3/5 thn, `riwayat_sertifikasi`, & kolom `email_korporat` wajib) + Seeder data awal.<br>• **[Dafa]** Implementasi `AuthController` (login, validasi NID/password dengan *loop-back error*) & middleware RBAC 4 Role (`admin`, `staff`, `manajemen`, `viewer`).<br>• **[Fawwaz]** Perbaikan bug *Sticky Header* pada tabel saat di-scroll & penyesuaian sidebar navigasi dinamis untuk 4 role. | • **View:** `LoginView`, `MainLayoutView`, `StickyTableCSS`<br>• **Controller:** `AuthController`, `RoleMiddleware`<br>• **Model:** `UserModel`, `PegawaiModel`, `JabatanModel`, `MasterSertifikasiModel` | • Database beralih ke MySQL relasional 8 tabel (bukan lagi data statis).<br>• Login mendukung 4 Aktor (hak kelola kode jabatan dikunci khusus Admin).<br>• Header tabel tidak lagi hilang saat di-scroll ke bawah. |
| **Day 2 (Rabu)**<br>CRUD Sertifikasi 3/5 Thn, History, & Dashboard Manajemen | • **Dafa** (Backend)<br>• **Theo** (Master CRUD)<br>• **Fawwaz** (Dashboard UI) | • **[Dafa]** Implementasi `SertifikasiController` (kalkulasi otomatis expired 3/5 thn dari Master, pemisahan Pelatihan non-expired, transaksi ACID pindah sertifikat lama ke `riwayat_sertifikasi`, & `FileIngestService` auto-rename PDF).<br>• **[Theo]** Implementasi CRUD Pegawai (validasi `email_korporat` wajib), CRUD Kode Jabatan, & CRUD Master Kode Sertifikasi (3/5 thn).<br>• **[Fawwaz]** Pembuatan `ManajemenDashboardView`: ganti *Line Chart* menjadi **Bar Chart & Oval (Donut) Chart** indikator Hijau-Kuning-Merah + tombol toggle **`"Lihat Detail"`**. | • **View:** `ManajemenDashboardView`, `ChartWidget`, `SertifikasiModalView`, `RiwayatView`<br>• **Controller:** `SertifikasiController`, `FileIngestService`, `DashboardController`<br>• **Model:** `SertifikasiModel`, `RiwayatSertifikasiModel`, `PelatihanModel` | • Sertifikat yang diperpanjang tidak lagi menimpa/menghilangkan data lama (tersimpan utuh di History).<br>• Manajemen punya *Executive View* dengan Bar/Oval Chart & tabel bawah yang disembunyikan di awal (`"Lihat Detail"`).<br>• Nama file PDF tersimpan rapi (`{NID}_{Nama}_{Kode}_{Tahun}.pdf`). |
| **Day 3 (Kamis)**<br>Bulk Import Anti-Duplikat & Notifikasi Email | • **Theo** (Import/Export)<br>• **Dafa** (Email SMTP)<br>• **Fawwaz** (UI Modal) | • **[Theo]** Implementasi `BulkImportController`: fitur Download Format Template Excel Baku & validasi anti-duplikat multi-kolom `[Nama + NID + Judul + Tahun]` + fitur Export laporan.<br>• **[Dafa]** Pembangunan `EmailNotificationController` & Cron Scheduler harian (`07:30 WIB`) untuk kirim email pengingat $H-60$ & $H-30$ ke email korporat pegawai + CC Tim Perencanaan TDC.<br>• **[Fawwaz]** Integrasi UI Dropzone Import Excel, Modal Perpanjangan & Lihat History PDF, serta halaman Log Pengiriman Email. | • **View:** `ImportDropzoneView`, `EmailTemplateView`, `ReminderPanelView`<br>• **Controller:** `BulkImportController`, `EmailNotificationController`<br>• **Model:** `EmailNotificationModel` (`log_notifikasi_email`), `SertifikasiModel` | • Tersedia template Excel resmi dari web & baris kembar otomatis ditolak/di-skip saat import masal.<br>• Pengingat expired aktif dikirim otomatis via Email Korporat (tanpa WA) & terpantau oleh Tim Perencanaan TDC. |
| **Day 4 (Jumat)**<br>End-to-End QA, Finalisasi Diagram, & Presentasi | **Dafa, Theo, Fawwaz** | • **[Fawwaz, Dafa, Theo]** Pengujian integrasi menyeluruh (*End-to-End QA Testing*) untuk ke-4 role aktor menggunakan data sampel TDC.<br>• Verifikasi kesesuaian seluruh kode dengan 4 Diagram Swimlane MVC & kesiapan demo di `localhost`.<br>• **Presentasi progres mingguan & diskusi evaluasi bersama Mas Risanto.** | • Seluruh Layer `View`, `Controller`, & `Model` MySQL 8.0 terintegrasi penuh | • Sistem siap didemokan secara *live* di hadapan Mas Risanto dengan rekam jejak perubahan (*Before vs After*) & diagram MVC berlatar putih yang lengkap. |

---

## 6. Spesifikasi Modular `FileIngestService` (Siap Plug-and-Play dengan Proyek Pribadi Auto-Slicer PDF)

Agar proyek web utama tetap fokus dan selesai tepat waktu pada hari Jumat, fitur pemotong PDF multi-halaman otomatis (*PDF Auto-Slicer & OCR Matcher*) **tidak dijanjikan di dalam scope wajib mingguan**. Namun, `FileIngestService` pada web utama wajib dibangun dengan kontrak antarmuka berikut agar nantinya script Python Auto-Slicer milik Dafa bisa langsung dipasang (*plug-and-play*):

1. **Format Standar Nama Berkas di Server:**
   ```text
   storage/sertifikat/{NID}_{NamaPegawaiTanpaSpasi}_{KodeSertifikasi}_{Tahun}.pdf
   Contoh: storage/sertifikat/8911234Z_Budi_Santoso_SKT-KIT-01_2026.pdf
   ```
2. **Method Standar pada `FileIngestService`:**
   - `storeSingleUploadedPdf(file, nid, nama, kode_sertifikasi, tahun)`: Dipakai oleh form upload web biasa saat ini.
   - `ingestBatchStandardizedPdfs(directory_or_files[])`: Endpoint/method penerima kumpulan file PDF yang sudah terpotong dan bernama standar `{NID}_{Nama}_{Kode}_{Tahun}.pdf` untuk langsung di-link ke tabel `sertifikasi` dan mengarsipkan sertifikat sebelumnya ke `riwayat_sertifikasi`.
