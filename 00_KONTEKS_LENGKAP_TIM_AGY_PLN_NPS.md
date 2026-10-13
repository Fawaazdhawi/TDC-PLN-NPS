# 00 — KONTEKS LENGKAP PROYEK, ARSITEKTUR MVC, & PROTOKOL KERJA TIM (MASTER CONTEXT UNTUK ANTIGRAVITY)

> **PERHATIAN UNTUK AI AGENT (ANTIGRAVITY / AGY):**  
> File ini adalah **Master Context (Single Source of Truth)** untuk proyek magang **Tim Teknik Komputer ITS** di **PT PLN Nusantara Power Services — Divisi Training & Development Center (TDC)**.  
> Bacalah seluruh isi dokumen ini beserta file pendamping di dalam folder ini (`Blueprint_Tracking_MVC_PLN_NPS.md`, `database_schema.sql`, `Web_PLN NPS.html`, dan folder `diagram_aset/`) sebelum menulis atau memodifikasi kode apa pun.

---

## 1. Latar Belakang Proyek & Kondisi Prototipe Lama (Warisan Tim UNESA)

1. **Masalah Utama di Divisi TDC PT PLN Nusantara Power Services:**
   - Divisi TDC mengelola ribuan data pelatihan dan sertifikasi kompetensi pegawai (pembangkitan, pemeliharaan turbin/generator, K3, konstruksi).
   - Sertifikasi kompetensi memiliki batas masa berlaku (**3 Tahun** atau **5 Tahun**), dan jika terlambat diperpanjang dapat menghambat operasional maupun kepatuhan regulasi (DJK ESDM / Kemnaker / BNSP).
   - Sebelumnya, tim magang dari **Sains Data UNESA** telah membuat prototipe tampilan web (`Web_PLN NPS.html`) dan laporan (`Laporan Magang kelompok Sains Data Unesa.pdf`).
2. **Kelemahan Prototipe UNESA (`Before`) yang Harus Diperbaiki Tim ITS (`After`):**
   - **Data masih statis/dummy di sisi tampilan** dan belum terhubung ke arsitektur MVC + Database Relasional MySQL yang utuh.
   - **Hanya ada 3 Role Aktor (`Admin`, `Staff`, `Viewer`)**, belum ada tampilan khusus untuk level **Manajemen/Eksekutif**.
   - **Grafik Dashboard memakai *Line Chart* (Grafik Garis)** yang dinilai membingungkan oleh mentor (Mas Risanto), dan tabel rincian data yang sangat panjang langsung terbuka penuh di bawahnya.
   - **Bug UI *Sticky Header***: Saat tabel data di-scroll ke bawah, kepala tabel (*table header*) ikut tergulung hilang sehingga pengguna bingung membaca kolom.
   - **Data & PDF Sertifikat Lama Hilang Saat Diperpanjang**: Saat pegawai memperpanjang sertifikat yang sudah expired, data dan file PDF lama langsung tertimpa (*overwrite*), sehingga rekam jejak (*history*) sertifikat tahun-tahun sebelumnya lenyap.
   - **Belum ada pembeda tegas antara Pelatihan vs Sertifikasi**: Padahal di PLN NPS, **Pelatihan biasa tidak pernah expired**, sedangkan **Sertifikasi punya masa berlaku 3 tahun atau 5 tahun** sesuai Kode Sertifikasinya.
   - **Belum ada validasi Anti-Duplikat saat Import Excel**: Jika staf mengimpor file Excel berkali-kali atau ada baris kembar, data langsung masuk ganda.
   - **Belum ada Pengingat Email Otomatis**: Staf harus mengecek satu per satu di web tanpa adanya notifikasi otomatis ke email kantor pegawai maupun ke Tim Perencanaan TDC.

---

## 2. Keputusan Final Hasil Diskusi Evaluasi dengan Mas Risanto (Mentor TDC)

Berdasarkan rapat evaluasi bersama **Mas Risanto** (dan staf TDC **Mbak Sekar**), berikut adalah **9 Keputusan Mutlak** yang wajib diimplementasikan hingga target **Presentasi Jumat (Sprint 4 Hari)**:

1. **Wajib Menggunakan Pola Dokumentasi & Kode Berbasis MVC (`View -> Controller -> Model`):**
   - Mas Risanto meminta agar setiap Use Case memiliki diagram dan struktur kode yang jelas: dari **View** (halaman/modal mana) $\rightarrow$ masuk ke **Controller** (validasi apa, dan jika gagal *loop-back* ke View mana) $\rightarrow$ mengakses **Model** (tabel database MySQL mana).
   - Seluruh diagram wajib menggunakan **background putih bersih** (sudah tersedia di folder `diagram_aset/`).
2. **Penambahan Aktor ke-4: `Manajemen` (Executive View):**
   - Sistem memiliki 4 aktor:
     1. **`admin` (Admin TDC):** Akses penuh seluruh sistem, manajemen akun user, dan **satu-satunya aktor yang berhak mengelola (CRUD) Kode Jabatan**.
     2. **`staff` (Staff TDC):** Operasional harian (CRUD Pegawai, Input/Perpanjangan Sertifikasi & Pelatihan, Upload PDF, Bulk Import Excel, Export Laporan).
     3. **`manajemen` (Manajemen — AKTOR BARU):** Tidak butuh melihat sertifikat satu per satu di awal. Disajikan **Dashboard Eksekutif** berisi **Diagram Batang (Bar Chart)** dan **Diagram Oval (Pie/Donut Chart)** per tahun (misal 2026) dengan indikator warna:
        - 🟢 **Hijau (`AKTIF`)**: Sertifikat masih berlaku aman ($> 60$ hari).
        - 🟡 **Kuning (`WARNING`)**: Sertifikat mendekati kadaluarsa ($\le 60$ hari / $H-60$ & $H-30$) atau *On Progress* perpanjangan.
        - 🔴 **Merah (`EXPIRED`)**: Sertifikat sudah mati/melewati tanggal kadaluarsa.
        - Tabel rincian data di bagian bawah **wajib disembunyikan di awal (`collapsed`/`hidden`)** dan baru terbuka jika tombol **`"Lihat Detail"`** diklik.
     4. **`viewer` (Pegawai):** Hanya melihat profil pribadi, status masa berlaku sertifikat miliknya, dan mengunduh PDF sertifikatnya sendiri.
3. **Tabel Master Kode Sertifikasi (`3 Tahun` atau `5 Tahun`) vs Pelatihan (`Non-Expired`):**
   - **Pelatihan biasa (`pelatihan`)**: Tidak memiliki tanggal kadaluarsa (`is_non_expired = 1`).
   - **Sertifikasi (`sertifikasi`)**: Mengacu pada tabel **`master_jenis_sertifikasi`** yang menyimpan `kode_sertifikasi` (data dari Mbak Sekar) dan `masa_berlaku_tahun` (`3` atau `5` tahun). Saat tanggal terbit diinput, `tgl_expired` otomatis dihitung oleh sistem.
4. **History Sertifikat Lama Wajib Tersimpan (`riwayat_sertifikasi`):**
   - Saat sertifikat diperpanjang, sistem **dilarang menimpa langsung data lama**. Data dan file PDF lama wajib dipindahkan lebih dulu ke tabel **`riwayat_sertifikasi`** dalam satu transaksi database (`BEGIN ... COMMIT`), sehingga rekam jejak pegawai dari tahun ke tahun tetap *stay* dan bisa dilihat kapan saja di modal Riwayat.
5. **Bulk Import Excel dengan Template Baku & Anti-Duplikat 4 Parameter:**
   - Sediakan tombol **Download Format Template Excel Baku (`.xlsx`)** di web agar user tidak salah urutan kolom.
   - Saat proses import, cek kombinasi 4 parameter: **`[Nama Pegawai + NID + Judul Sertifikasi/Pelatihan + Tahun]`**. Jika kembar persis, baris tersebut otomatis di-skip/ditolak agar database tidak kembar.
6. **Fokus Penuh pada Notifikasi Email Korporat (Tanpa WhatsApp):**
   - Mas Risanto memutuskan fokus 100% pada **Email Korporat PLN** (tanpa WA), karena seluruh pegawai PLN pasti memiliki email kantor (`@plnnusantarapower.co.id`).
   - Kolom `email_korporat` pada tabel `pegawai` bersifat **WAJIB (`NOT NULL`)**.
   - Pengingat otomatis ($H-60$ dan $H-30$) dikirim ke email pegawai yang bersangkutan dan di-**CC ke Tim Perencanaan TDC** (`perencanaan.tdc@plnnusantarapower.co.id`) untuk dasar penganggaran (*budgeting*) pelatihan ulang.
7. **Auto-Rename File PDF Standar (`FileIngestService`):**
   - Setiap file PDF sertifikat yang diunggah otomatis di-rename oleh backend menjadi:
     `{NID}_{NamaPegawai}_{KodeSertifikasi}_{Tahun}.pdf` (contoh: `9510004D_Budi_Santoso_SKT-KIT-01_2026.pdf`).

---

## 3. Pembagian Peran Tim & Struktur Folder Proyek (Agar Tidak Bentrok)

Kita bekerja bertiga dalam waktu **4 Hari (Selasa s.d. Jumat)** menuju presentasi evaluasi bersama Mas Risanto. Agar tidak terjadi konflik file (*merge conflict*), berikut adalah pembagian tanggung jawab dan batas modul masing-masing:

| Anggota Tim | Peran Utama | Modul & File yang Menjadi Tanggung Jawabnya |
| :--- | :--- | :--- |
| **1. Ahmad Dafa Salam (Dafa)** | **Backend Core, Auth/RBAC, Sertifikasi & Email Engine** | • `controllers/AuthController` & `middleware/RoleMiddleware` (Login + RBAC 4 Aktor)<br>• `controllers/SertifikasiController` (Kalkulasi 3/5 tahun & Transaksi ACID Perpanjangan ke `riwayat_sertifikasi`)<br>• `services/FileIngestService` (Upload & Auto-Rename PDF `{NID}_{Nama}_{Kode}_{Tahun}.pdf`)<br>• `controllers/EmailNotificationController` & Scheduler SMTP ($H-60$/$H-30$ + CC Tim Perencanaan TDC) |
| **2. Theo Kawalisa Pinem (Theo)** | **Database Engineer, Master CRUD, & Bulk Import/Export** | • `database/database_schema.sql` & Koneksi Database (`config/database`)<br>• `models/*` (Definisi ke-8 Model Tabel MySQL)<br>• `controllers/JabatanController`, `controllers/PegawaiController`, `controllers/MasterSertifikasiController` (CRUD Master Data)<br>• `controllers/BulkImportController` (Download Template Excel Baku + Parser Anti-Duplikat `[Nama + NID + Judul + Tahun]` + Export Laporan) |
| **3. Muhammad Fawwaz Dhawi (Fawwaz)** | **Frontend UI/UX, Dashboard Manajemen, & QA** | • Refactoring `Web_PLN NPS.html` ke komponen `views/*` & `public/css/*`, `public/js/*`<br>• Perbaikan Bug **Sticky Header Tabel** saat scroll & Sidebar Navigasi 4 Role<br>• `views/manajemen/ManajemenDashboardView` (**Bar Chart & Oval/Donut Chart** Hijau-Kuning-Merah + Tombol Toggle **`"Lihat Detail"`**)<br>• Modal Form Input/Perpanjangan Sertifikat, Modal Riwayat Sertifikat Lama, UI Dropzone Import Excel, & End-to-End QA Testing |

---

## 4. Kontrak Integrasi Antar-Anggota Tim (API & Data Contract)

Agar kode **Dafa**, **Theo**, dan **Fawwaz** langsung nyambung saat digabungkan:

1. **Nama Tabel & Kolom Database (Theo $\leftrightarrow$ Dafa):**
   - Wajib menggunakan persis nama tabel dan kolom yang ada di `database_schema.sql`:
     - `kode_jabatan` (`id_jabatan`, `kode_jabatan`, `nama_jabatan`, `divisi_unit`, `level_struktural`)
     - `pegawai` (`id_pegawai`, `nid`, `nama_lengkap`, `id_jabatan`, `email_korporat`, `unit_kerja`, `status_aktif`)
     - `users` (`id_user`, `id_pegawai`, `username_nid`, `password_hash`, `role` [`'admin'`, `'staff'`, `'manajemen'`, `'viewer'`], `is_active`)
     - `master_jenis_sertifikasi` (`id_jenis_sertifikasi`, `kode_sertifikasi`, `nama_sertifikasi`, `masa_berlaku_tahun` [`3` atau `5`], `lembaga_penerbit`, `kategori_bidang`)
     - `sertifikasi` (`id_sertifikasi`, `id_pegawai`, `id_jenis_sertifikasi`, `nomor_sertifikat`, `judul_sertifikasi`, `tahun_sertifikasi`, `tgl_terbit`, `tgl_expired`, `status_masa_berlaku` [`'AKTIF'`, `'WARNING'`, `'EXPIRED'`], `file_pdf_path`)
     - `riwayat_sertifikasi` (`id_riwayat`, `id_sertifikasi_asal`, `id_pegawai`, `id_jenis_sertifikasi`, `nomor_sertifikat_lama`, `judul_sertifikasi_lama`, `tahun_sertifikasi_lama`, `tgl_terbit_lama`, `tgl_expired_lama`, `file_pdf_lama_path`, `archived_at`)
     - `pelatihan` (`id_pelatihan`, `id_pegawai`, `judul_pelatihan`, `penyelenggara`, `tahun_pelaksanaan`, `tgl_mulai`, `tgl_selesai`, `file_sertifikat_path`, `is_non_expired`)
     - `log_notifikasi_email` (`id_notifikasi`, `id_sertifikasi`, `id_pegawai`, `email_tujuan`, `cc_tim_perencanaan`, `tipe_pengingat` [`'H-60'`, `'H-30'`, `'EXPIRED'`], `status_kirim`, `waktu_kirim`, `pesan_error`)

2. **Format JSON Statistik Dashboard Manajemen (Dafa/Theo $\rightarrow$ Fawwaz):**
   - Endpoint `GET /api/dashboard/summary?tahun=2026` mengembalikan:
     ```json
     {
       "tahun": 2026,
       "total_sertifikasi": 150,
       "status_counts": {
         "AKTIF": 110,
         "WARNING": 25,
         "EXPIRED": 15
       },
       "status_percentages": {
         "AKTIF": 73.3,
         "WARNING": 16.7,
         "EXPIRED": 10.0
       },
       "warna_standar": {
         "AKTIF": "#16A34A",
         "WARNING": "#EAB308",
         "EXPIRED": "#DC2626"
       }
     }
     ```

3. **Format JSON Hasil Bulk Import Anti-Duplikat (Theo $\rightarrow$ Fawwaz):**
   - Endpoint `POST /api/import/excel` mengembalikan:
     ```json
     {
       "status": "success",
       "total_rows_read": 50,
       "inserted_count": 44,
       "skipped_duplicates_count": 6,
       "skipped_details": [
         {"nid": "9510004D", "nama": "Budi Santoso", "judul": "Ahli K3 Umum", "tahun": 2025, "reason": "Duplikat [Nama + NID + Judul + Tahun]"}
       ]
     }
     ```

---

## 5. Protokol Kerja Tim Kolaboratif (Git/GitHub + Tips Terbaik untuk 3 Orang dengan Antigravity)

Agar pengerjaan bertiga selama 4 hari (Selasa–Jumat) berjalan sangat cepat dan tidak saling menimpa kode:

### A. Workflow Git Cabang Per Orang (*Role-Based Feature Branching*)
1. **Satu Repository GitHub Utama:** Buat 1 repository GitHub bersama (misal `pln-nps-monitoring-tdc`).
2. **Jangan Push Langsung ke `main` Saat Ngoding:** Gunakan 3 *branch* kerja sesuai nama masing-masing:
   - Branch Dafa: `git checkout -b dev-dafa` (fokus di `controllers/Auth*`, `controllers/Sertifikasi*`, `controllers/Email*`, `services/FileIngestService`)
   - Branch Theo: `git checkout -b dev-theo` (fokus di `database/`, `models/`, `controllers/Master*`, `controllers/BulkImport*`)
   - Branch Fawwaz: `git checkout -b dev-fawwaz` (fokus di `views/`, `public/css/`, `public/js/`, komponen Chart & Modal)
3. **Sinkronisasi Pagi & Sore (2x Sehari):**
   - Setiap selesai 1 fitur (misal Day 1 sore), lakukan `git add . && git commit -m "feat(day1): ..."` lalu `git push origin dev-masing-masing`, dan gabungkan (*Merge*) ke branch `main`.
   - Sebelum mulai ngoding keesokan paginya, masing-masing cukup menjalankan `git pull origin main` (atau minta Antigravity masing-masing: *"Tolong tarik perubahan terbaru dari branch main dan sesuaikan dengan tugasku hari ini"*).

### B. Trik Super Efektif Menggunakan Antigravity Bersama Tim:
1. **File `AGENTS.md` Otomatis di Root Folder:**
   - Di dalam folder proyek ini sudah disiapkan file `AGENTS.md`. Antigravity secara otomatis membaca `AGENTS.md` setiap kali sesi dibuka, sehingga AI langsung tahu siapa pemilik laptop tersebut (Dafa / Theo / Fawwaz) dan file mana yang boleh atau tidak boleh diubah sembarangan.
2. **Gunakan Mock Data / API Stub Saat Menunggu Teman:**
   - **Fawwaz** tidak perlu menunggu Dafa & Theo selesai membuat backend untuk mengetes *Bar/Oval Chart* atau tombol toggle `"Lihat Detail"` — cukup minta Antigravity merender grafik dari struktur JSON kontrak di Bagian 4 di atas.
   - **Dafa & Theo** bisa langsung menguji query MySQL dan endpoint API menggunakan *Seeder* yang sudah ada di `database_schema.sql`.
3. **Cara Berbagi Database Lokal (`localhost`) dengan Cepat:**
   - Karena semua tabel dan data awal sudah dikodifikasikan di dalam `database_schema.sql`, setiap kali Theo menambah tabel/kolom atau data seeder baru, Theo cukup meng-update file `database_schema.sql` dan mengirimkannya via Git (atau grup WA), lalu Dafa dan Fawwaz tinggal menjalankan script tersebut di MySQL lokal masing-masing dalam 2 detik!
