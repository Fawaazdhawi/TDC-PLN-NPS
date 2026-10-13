# PANDUAN KHUSUS BACKEND & EMAIL ENGINE — AHMAD DAFA SALAM (DAFA)
**Peran Utama:** Lead / Backend Core Engineer, Autentikasi & RBAC 4 Aktor (`admin`, `staff`, `manajemen`, `viewer`), Logika Sertifikasi Dinamis (`3/5 Tahun` vs Pelatihan `Non-Expired`), Transaksi ACID Perpanjangan ke `riwayat_sertifikasi`, Modular `FileIngestService` (Auto-Rename PDF & Hook untuk Bot Python Pribadi), serta Sistem Notifikasi Email Korporat Otomatis (SMTP + CC Tim Perencanaan TDC).  
**Target Sprint:** 4 Hari (Selasa s.d. Jumat — Presentasi Evaluasi bersama Mas Risanto).

---

## 📌 FOKUS PENGERJAAN DAFA PER HARI (SPRINT SELASA – JUMAT)

### 1. Day 1 (Selasa) — `AuthController` & Middleware RBAC 4 Aktor (`mvc_1_auth_login.png`)
- **Validasi Login & Loop-Back Error:**
  - Menerima input `username_nid` dan `password` dari `LoginView`.
  - Memeriksa keberadaan NID di tabel `users` (join `pegawai` dan `kode_jabatan`). Jika NID tidak ditemukan atau password salah, kembalikan response error terstruktur ke `LoginView` (sesuai garis *loop-back* pada diagram MVC 1).
- **Middleware Otorisasi 4 Role (`RoleMiddleware`):**
  - `admin`: Akses penuh semua endpoint, termasuk satu-satunya yang diizinkan mengakses endpoint `POST/PUT/DELETE /api/jabatan` (Kelola Kode Jabatan).
  - `staff`: Akses penuh operasional CRUD Pegawai, Sertifikasi, Pelatihan, Perpanjangan, dan Bulk Import.
  - `manajemen`: Akses ke endpoint agregasi eksekutif (`GET /api/dashboard/summary`) dan rincian read-only.
  - `viewer`: Hanya bisa mengakses data sertifikasi & pelatihan milik `id_pegawai`-nya sendiri.

### 2. Day 2 (Rabu) — `SertifikasiController`, Transaksi History ACID, & `FileIngestService` (`mvc_2_sertifikasi_perpanjangan.png`)
- **Kalkulasi Otomatis Masa Berlaku (`3` atau `5` Tahun):**
  - Saat menambah atau memperpanjang sertifikasi, ambil `masa_berlaku_tahun` dari tabel `master_jenis_sertifikasi` berdasarkan `id_jenis_sertifikasi`.
  - Hitung otomatis: `tgl_expired = tgl_terbit + INTERVAL masa_berlaku_tahun YEAR`.
  - Hitung otomatis `status_masa_berlaku`:
    * `EXPIRED` jika `tgl_expired < CURDATE()`
    * `WARNING` jika `DATEDIFF(tgl_expired, CURDATE()) BETWEEN 0 AND 60`
    * `AKTIF` jika `DATEDIFF(tgl_expired, CURDATE()) > 60`
- **Transaksi ACID Perpanjangan Sertifikat (Data Lama Tidak Boleh Hilang):**
  - Ketika Staf memilih **Perpanjang Sertifikat** pada `id_sertifikasi` tertentu:
    1. Mulai database transaction (`BEGIN`).
    2. Baca record lama dari tabel `sertifikasi`.
    3. `INSERT` record lama tersebut (beserta `file_pdf_path` lamanya) ke tabel `riwayat_sertifikasi`.
    4. Simpan file PDF baru melalui `FileIngestService` dan `UPDATE` record di tabel `sertifikasi` dengan nomor sertifikat baru, `tgl_terbit` baru, `tgl_expired` baru, status `AKTIF`, dan `file_pdf_path` baru.
    5. `COMMIT` (atau `ROLLBACK` jika gagal).
- **Modular `FileIngestService` (Jembatan untuk Proyek Pribadi Auto-Slicer PDF):**
  - Buat service `FileIngestService` yang menstandarkan seluruh penyimpanan PDF menjadi:
    `storage/sertifikat/{NID}_{NamaPegawaiTanpaSpasi}_{KodeSertifikasi}_{Tahun}.pdf`
  - Siapkan juga endpoint/method `ingestBatchStandardizedPdfs()` sehingga nanti ketika script Python pribadi Anda (pemotong PDF banyak halaman + pembaca OCR Nama/Sertifikasi + pencocok NID Excel) sudah selesai diuji, outputnya bisa langsung masuk ke server tanpa perlu mengubah kode web utama sedikit pun.

### 3. Day 3 (Kamis) — `EmailNotificationController` & Scheduler Harian (`mvc_4_dashboard_manajemen_email.png`)
- **Fokus 100% Notifikasi Email Korporat (Tanpa WhatsApp):**
  - Buat service pengirim email menggunakan SMTP (misal `nodemailer` / `smtplib` / `PHPMailer` sesuai stack yang dipakai) dengan konfigurasi di `.env` (`SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASS`, `CC_TIM_PERENCANAAN=perencanaan.tdc@plnnusantarapower.co.id`).
- **Logika Pengecekan $H-60$ & $H-30$:**
  - Cari sertifikasi yang memiliki `DATEDIFF(tgl_expired, CURDATE()) <= 60` (kategori `H-60`) atau `<= 30` (kategori `H-30`) yang belum tercatat berstatus `SENT` untuk tipe pengingat tersebut di tabel `log_notifikasi_email`.
  - Kirim email HTML berformat resmi PLN NPS ke:
    * **`To`**: `pegawai.email_korporat`
    * **`Cc`**: `perencanaan.tdc@plnnusantarapower.co.id` (agar Tim Perencanaan TDC dapat menganggarkan biaya sertifikasi ulang, dan menelepon pegawai jika email terlewat).
  - Simpan bukti pengiriman ke tabel `log_notifikasi_email` dan sediakan juga tombol **"Kirim Uji Coba Reminder Email Sekarang"** di dashboard agar pada hari Jumat bisa langsung didemokan secara *live* di depan Mas Risanto!

### 4. Day 4 (Jumat) — Integrasi Final & Presentasi ke Mas Risanto
- Menggabungkan branch `dev-dafa`, `dev-theo`, dan `dev-fawwaz`, melakukan *End-to-End Testing* untuk ke-4 role aktor, dan mempresentasikan hasilnya bersama diagram MVC berlatar putih kepada Mas Risanto.
