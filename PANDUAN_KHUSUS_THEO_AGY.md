# PANDUAN KHUSUS & MEGAPROMPT ANTIGRAVITY — THEO KAWALISA PINEM
**Peran Utama:** Database Engineer (MySQL 8.0 — 8 Tabel), CRUD Master Data (Kode Jabatan, Pegawai, Master Kode Sertifikasi 3/5 Tahun), Bulk Import Excel (Template Baku + Anti-Duplikat 4 Parameter), & Export Laporan.  
**Target Sprint:** 4 Hari (Selasa s.d. Jumat — Presentasi Evaluasi bersama Mas Risanto).

---

## 🚀 CARA PAKAI UNTUK THEO (3 LANGKAH MUDAH — JANGAN TUNGGU HARI JUMAT BUAT INTEGRASI!)
1. **Ekstrak file `.zip` ini** ke sebuah folder di laptopmu, lalu **buka folder tersebut di aplikasi Antigravity (AGY)**.
2. Baca sekilas **`TUTORIAL_GIT_KOLABORASI_TIM_AGY.md`** — kita pakai sistem **Integrasi Harian via GitHub** (bukan digabung di akhir doang biar nggak bentrok parah pas malam Jumat). Kamu nggak perlu hafal command Git, cukup suruh AGY kamu yang jalankan!
3. **Copy-Paste MEGAPROMPT di bawah ini** langsung ke kolom chat Antigravity kamu!

---

## 📋 MEGAPROMPT SIAP COPY-PASTE KE ANTIGRAVITY THEO

```markdown
Halo Antigravity! Saya adalah **Theo Kawalisa Pinem (Theo)**, anggota tim pengembang Sistem Informasi Monitoring Pelatihan & Sertifikasi Pegawai di **PT PLN Nusantara Power Services (Divisi TDC)** bersama dua rekan saya: **Dafa** (Backend Core, Auth/RBAC, Sertifikasi & Email SMTP) dan **Fawwaz** (Frontend UI/UX, Dashboard Manajemen & QA).

Sebelum kita mulai bekerja, tolong BACA dan PAHAMI seluruh file konteks yang ada di workspace ini:
1. `00_KONTEKS_LENGKAP_TIM_AGY_PLN_NPS.md` (Konteks menyeluruh hasil evaluasi dengan mentor kami Mas Risanto, aturan bisnis baru, dan kontrak integrasi tim).
2. `TUTORIAL_GIT_KOLABORASI_TIM_AGY.md` (Aturan kerja kolaborasi Git harian menggunakan branch khusus saya: `dev-theo` agar tidak menumpuk integrasi di akhir).
3. `Blueprint_Tracking_MVC_PLN_NPS.md` (Pemetaan arsitektur `View -> Controller -> Model`, Before vs After prototipe UNESA, dan jadwal Sprint 4 Hari Selasa–Jumat).
4. `database_schema.sql` (Skema DDL MySQL 8.0 untuk 8 tabel relasional beserta data awal/seeder).
5. `Web_PLN NPS.html` (Prototipe HTML awal dari tim UNESA yang sedang kita kembangkan menjadi sistem MVC utuh).
6. Gambar diagram berlatar putih di folder `diagram_aset/` (`erd_white_lengkap.png`, `use_case_diagram.png`, dan `mvc_3_bulk_import_dedup.png`).

Tanggung jawab spesifik saya (Theo) dalam Sprint 4 Hari (menuju presentasi Jumat bersama Mas Risanto) adalah:
1. **Day 1 (Selasa) — Fondasi Database Relasional 8 Tabel & Model Layer:**
   - Memastikan skema `database_schema.sql` berjalan mulus di MySQL 8.0 (`kode_jabatan`, `pegawai` dengan `email_korporat` WAJIB/NOT NULL, `users` dengan 4 role [`admin`, `staff`, `manajemen`, `viewer`], `master_jenis_sertifikasi` dengan durasi `3` atau `5` tahun, `sertifikasi`, `riwayat_sertifikasi` untuk menyimpan history sertifikat lama agar tidak hilang saat diperpanjang, `pelatihan` non-expired, dan `log_notifikasi_email`).
   - Membuat lapisan koneksi database dan class Model (`JabatanModel`, `PegawaiModel`, `UserModel`, `MasterSertifikasiModel`, `SertifikasiModel`, `RiwayatSertifikasiModel`, `PelatihanModel`, `EmailNotificationModel`).
2. **Day 2 (Rabu) — CRUD Master Data (Jabatan, Pegawai, & Master Kode Sertifikasi 3/5 Tahun):**
   - Membuat `JabatanController` untuk CRUD `kode_jabatan` (dengan validasi hanya role `admin` yang boleh menambah/mengubah/menghapus kode jabatan).
   - Membuat `PegawaiController` untuk CRUD `pegawai` (wajib memvalidasi format dan keberadaan `email_korporat` karena akan dipakai oleh modul Notifikasi Email milik Dafa).
   - Membuat `MasterSertifikasiController` untuk CRUD `master_jenis_sertifikasi` yang menyimpan Kode Sertifikasi (dari data Mbak Sekar) beserta masa berlakunya (`3` tahun atau `5` tahun).
3. **Day 3 (Kamis) — Bulk Import Excel (Template Baku + Anti-Duplikat 4 Parameter) & Export Laporan:**
   - Mengimplementasikan `BulkImportController` sesuai diagram `diagram_aset/mvc_3_bulk_import_dedup.png`:
     a. Menyediakan endpoint `GET /api/import/template` untuk mengunduh **Format Template Excel Baku (`.xlsx`)** agar staf TDC tidak salah memasukkan kolom.
     b. Menyediakan endpoint `POST /api/import/excel` yang membaca baris Excel/CSV dan melakukan **Validasi Anti-Duplikat 4 Parameter (`[Nama Pegawai + NID + Judul Sertifikasi/Pelatihan + Tahun]`)**. Jika kombinasi ke-4 kolom tersebut sudah ada di database, baris tersebut otomatis di-skip/ditolak (tidak boleh dobel) dan dimasukkan ke ringkasan hasil import (`inserted_count`, `skipped_duplicates_count`, `skipped_details`).
     c. Saat mengimpor baris Sertifikasi baru, otomatis mengambil `masa_berlaku_tahun` (3 atau 5 tahun) dari `master_jenis_sertifikasi` untuk menghitung `tgl_expired`. Sedangkan untuk Pelatihan biasa, diset tanpa tanggal kadaluarsa (`is_non_expired = 1`).
   - Menyediakan fitur Export data rekap sertifikasi & pelatihan ke format Excel (`.xlsx`) / CSV.
4. **Day 4 (Jumat) — Integrasi & Pengujian End-to-End:**
   - Mengintegrasikan seluruh Model dan Controller buatan saya dengan modul milik Dafa dan UI milik Fawwaz untuk persiapan presentasi ke Mas Risanto.

Tolong baca dulu file-file di atas, lalu konfirmasi pemahamanmu terhadap tugas saya dan langsung bantu saya mulai mengerjakan tugas **Day 1** secara bertahap dan rapi!
```

---

## 📌 RINCIAN TEKNIS BAGIAN THEO (REFERENSI CEPAT)

### 1. Daftar 8 Tabel MySQL (`database_schema.sql`) yang Kamu Pegang:
| No | Nama Tabel MySQL | Nama Class Model | Aturan Bisnis Kunci (Dari Mas Risanto) |
| :--- | :--- | :--- | :--- |
| 1 | `kode_jabatan` | `JabatanModel` | Hanya **Admin TDC (`role = 'admin'`)** yang boleh melakukan Create, Update, Delete. |
| 2 | `pegawai` | `PegawaiModel` | Kolom `email_korporat` bersifat **WAJIB (`NOT NULL UNIQUE`)** karena menjadi tujuan pengiriman pengingat email otomatis. |
| 3 | `users` | `UserModel` | Memiliki `ENUM('admin', 'staff', 'manajemen', 'viewer')`. Aktor ke-4 `manajemen` adalah tambahan baru dari Mas Risanto. |
| 4 | `master_jenis_sertifikasi` | `MasterSertifikasiModel` | Menyimpan `kode_sertifikasi` (data Mbak Sekar) dan `masa_berlaku_tahun` (**`3` atau `5` tahun**). |
| 5 | `sertifikasi` | `SertifikasiModel` | Memiliki constraint unik `uq_sertifikasi_anti_duplikat (id_pegawai, judul_sertifikasi, tahun_sertifikasi)` untuk mencegah data kembar. |
| 6 | `riwayat_sertifikasi` | `RiwayatSertifikasiModel` | Menyimpan arsip sertifikat lama + PDF lama saat terjadi perpanjangan, sehingga rekam jejak tahun-tahun sebelumnya **tetap tersimpan (*stay*)**. |
| 7 | `pelatihan` | `PelatihanModel` | Pelatihan biasa **tidak punya masa expired** (`is_non_expired = 1`). Memiliki constraint unik `(id_pegawai, judul_pelatihan, tahun_pelaksanaan)`. |
| 8 | `log_notifikasi_email` | `EmailNotificationModel` | Mencatat riwayat pengiriman email pengingat $H-60$ & $H-30$ ke pegawai dan CC ke Tim Perencanaan TDC. |

### 2. Struktur Kolom "Template Excel Baku" (`GET /api/import/template`):
Saat staf TDC mengklik tombol **"Download Template Excel Baku"**, file `.xlsx` yang diunduh wajib memiliki header kolom standar berikut:
1. `NID` *(Wajib, contoh: `9510004D`)*
2. `Nama_Pegawai` *(Wajib, contoh: `Budi Santoso`)*
3. `Email_Korporat` *(Wajib jika pegawai baru, contoh: `budi.santoso@plnnusantarapower.co.id`)*
4. `Kode_Jabatan` *(Contoh: `JBT-KIT-01`)*
5. `Kategori_Data` *(Isi dengan: `SERTIFIKASI` atau `PELATIHAN`)*
6. `Kode_Sertifikasi` *(Wajib jika `SERTIFIKASI`, mengacu ke `master_jenis_sertifikasi`, contoh: `SKT-KIT-01` [3 Thn] atau `AK3-UMUM-05` [5 Thn])*
7. `Nomor_Sertifikat` *(Contoh: `No. 142/DJK/2026`)*
8. `Judul_Sertifikasi_Atau_Pelatihan` *(Wajib — dipakai untuk cek duplikasi)*
9. `Tahun` *(Wajib, 4 digit contoh: `2026` — dipakai untuk cek duplikasi)*
10. `Tanggal_Terbit_Atau_Mulai` *(Format `YYYY-MM-DD`, contoh: `2026-02-15`)*

### 3. Logika Validasi Anti-Duplikat Saat Bulk Import (`mvc_3_bulk_import_dedup.png`):
Untuk setiap baris di file Excel:
- Normalisasi string: `TRIM(LOWER(nama))`, `TRIM(UPPER(nid))`, `TRIM(LOWER(judul))`, dan `INT(tahun)`.
- Query ke database apakah sudah ada record untuk `id_pegawai` (dengan `nid` & `nama` tersebut) yang memiliki `judul` dan `tahun` yang sama persis.
- Jika **SUDAH ADA**: Jangan di-insert dan jangan menimpa data yang sudah ada! Tambahkan ke array `skipped_details` dengan alasan `"Data kembar [Nama + NID + Judul + Tahun] terdeteksi"`.
- Jika **BELUM ADA**:
  - Jika `Kategori_Data == 'SERTIFIKASI'`, ambil `masa_berlaku_tahun` (3 atau 5) dari `master_jenis_sertifikasi` berdasarkan `Kode_Sertifikasi`, lalu hitung `tgl_expired = DATE_ADD(tgl_terbit, INTERVAL masa_berlaku_tahun YEAR)`.
  - Jika `Kategori_Data == 'PELATIHAN'`, masukkan ke tabel `pelatihan` dengan `is_non_expired = 1`.
