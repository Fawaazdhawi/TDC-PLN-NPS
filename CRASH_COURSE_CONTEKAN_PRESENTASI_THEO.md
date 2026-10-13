# 🎓 CRASH COURSE & CONTEKAN PRESENTASI THEO KE MAS RISANTO
**Khusus Pegangan Pribadi:** Theo Kawalisa Pinem (Database Engineer & Bulk Ingestion Specialist)  
**Cakupan:** Panduan Bahasa Manusia untuk Menjelaskan **Skema Database MySQL 8.0 (8 Tabel)**, **CRUD Master Data**, **Engine Bulk Import Excel Anti-Duplikat 4 Parameter**, dan **Diagram Swimlane MVC 3**.

---

## 🧠 BAB 0: KAMUS KILAT "DATABASE ENGINEER" (5 Konsep Kunci Theo di Depan Mas Risanto)

Kalau Mas Risanto bertanya mengenai arsitektur data dan import massal, pegang 5 konsep ini:

### 1. Mengapa Butuh 8 Tabel Relasional MySQL 8.0?
* **Masalah UNESA Kemarin:** Data masih berupa array statis/dummy di JavaScript dan langsung hilang saat halaman di-refresh. Belum ada relasi formal antara jabatan, sertifikasi, riwayat perpanjangan, dan log email.
* **Solusi Theo:** Skema MySQL 8.0 dinormalisasi menjadi **8 Tabel Relasional** yang saling terhubung dengan Foreign Key:
  1. `kode_jabatan` $\rightarrow$ Master jabatan dan level struktural.
  2. `pegawai` $\rightarrow$ Data induk pegawai (wajib terikat ke jabatan).
  3. `users` $\rightarrow$ Akun login dengan 4 peran aktor (`admin`, `staff`, `manajemen`, `viewer`).
  4. `master_jenis_sertifikasi` $\rightarrow$ Kamus kode sertifikasi dengan masa berlaku **3 atau 5 Tahun**.
  5. `sertifikasi` $\rightarrow$ Sertifikasi aktif pegawai.
  6. `riwayat_sertifikasi` $\rightarrow$ Brankas arsip sertifikat lama saat diperpanjang.
  7. `pelatihan` $\rightarrow$ Catatan diklat rutin internal PLN NPS (**Non-Expired**).
  8. `log_notifikasi_email` $\rightarrow$ Buku audit pengiriman email pengingat H-60 & H-30.

### 2. Mengapa Kolom `email_korporat` Dibuat `NOT NULL UNIQUE`?
* Di PLN NPS, setiap pegawai resmi wajib memiliki akun email kantor (`@plnnusantarapower.co.id`).
* Modul pengingat otomatis milik Dafa bergantung 100% pada alamat email ini untuk mengirimkan surat pengingat $H-60$ dan $H-30$.
* Jika kolom email dibiarkan kosong (`NULL`), sistem pengirim email akan mengalami kegagalan transmisi (*SMTP error*). Jadi di level database dan model, Theo menguncinya menjadi **Wajib Diisi dan Tidak Boleh Kembar**.

### 3. Mengapa Validasi Anti-Duplikat Menggunakan 4 Parameter?
* Rumus Kunci Unik:
  $$\text{Key} = [\text{Nama Pegawai} + \text{NID} + \text{Judul Sertifikasi/Pelatihan} + \text{Tahun}]$$
* **Kenapa tidak cuma NID?** Karena satu pegawai (satu NID) boleh memiliki **banyak sertifikasi berbeda** dalam setahun (misal: Budi punya sertifikat Turbin Uap DAN sertifikat K3 Umum).
* **Kenapa tidak cuma NID + Judul?** Karena satu sertifikat yang sama bisa diambil kembali di tahun yang berbeda saat perpanjangan (misal tahun 2023 lalu diperpanjang 2026).
* **Makanya harus 4 parameter:** Jika seorang pegawai dengan NID yang sama mengambil judul sertifikat yang sama di tahun yang sama persis, itu sudah pasti **baris duplikat (human error)** dan wajib ditolak/di-skip otomatis oleh backend!

### 4. Apa Bedanya Tabel `sertifikasi` vs `pelatihan`?
* **`sertifikasi`**: Berorientasi pada regulasi ketat (DJK ESDM, Kemnaker, BNSP). Memiliki masa kadaluarsa mengacu pada tabel master (**3 Tahun** atau **5 Tahun**).
* **`pelatihan`**: Berorientasi pada diklat atau workshop internal keahlian. **Tidak memiliki masa kadaluarsa** (`is_non_expired = 1`).
* Pemisahan ini mencegah sistem salah mengirimkan email notifikasi kadaluarsa ke pegawai yang hanya mengikuti pelatihan rutin.

### 5. Apa itu Template Excel Baku (`openpyxl`)?
* Staf TDC sering mengeluh file Excel berantakan karena urutan kolom sering tertukar saat diisi oleh unit pembangkitan yang berbeda-beda.
* Theo menyediakan tombol **"Download Template Excel Baku"** (`GET /api/import/template`) yang langsung menghasilkan file `.xlsx` dengan 10 header resmi berstandar korporat PLN (Warna Teal `#035B71`). Urutan kolom terkunci sehingga parser import membaca data tanpa takut salah kolom.

---

## 📅 BAB 1: BEDAH ALUR MVC 3 (BULK IMPORT DEDUPLIKASI)
*(Lihat Gambar `diagram_aset/mvc_3_bulk_import_dedup.png`)*

Kalau Mas Risanto menunjuk diagram **MVC 3**, jelaskan alurnya dari kiri ke kanan:

1. **[🖥️ Layer View — `ImportDropzoneView`]:**
   * Staf TDC mengunduh format baku via tombol **"Download Template Excel"** (`GET /api/import/template`).
   * Staf mengunggah file `.xlsx` yang sudah diisi ke area Dropzone $\rightarrow$ mengirim request `POST /api/import/excel`.
2. **[⚙️ Layer Controller — `BulkImportController.import_excel`]:**
   * **Cek Ekstensi & Header:** Memeriksa apakah format file benar `.xlsx` dan memiliki 10 kolom standar? Kalau salah format $\rightarrow$ **Loop-back balik ke View** (*"Format kolom tidak sesuai template"*).
   * **Pembacaan In-Memory:** File Excel dibaca langsung dari RAM tanpa disimpan ke harddisk untuk menghemat storage dan memaksimalkan kecepatan.
3. **[🗄️ Layer Model — Validasi Anti-Duplikat 4 Parameter]:**
   * Untuk setiap baris, sistem mengecek ke tabel `sertifikasi` atau `pelatihan`:
     Apakah ada record dengan kombinasi `[Nama Pegawai + NID + Judul + Tahun]` yang sama?
   * **Jika SUDAH ADA:** Baris tersebut **di-skip** (tidak di-insert dan tidak menimpa data yang ada), lalu dicatat ke daftar `skipped_details`.
   * **Jika BELUM ADA:**
     * Untuk Sertifikasi: Mengambil `masa_berlaku_tahun` (3 atau 5 tahun) dari `master_jenis_sertifikasi`, menghitung `tgl_expired`, lalu `INSERT` ke tabel `sertifikasi`.
     * Untuk Pelatihan: Disimpan ke tabel `pelatihan` dengan status non-expired (`is_non_expired = 1`).
4. **[🖥️ Kembali ke View — Menampilkan Ringkasan Hasil]:**
   * Controller mengembalikan JSON:
     `{"inserted_count": 44, "skipped_duplicates_count": 6, "skipped_details": [...]}`.
   * View menampilkan notifikasi hijau/kuning ke staf TDC secara transparan.

---

## 🎙️ CONTEKAN KALIMAT PRESENTASI THEO KE MAS RISANTO

### Saat Membuka Bagian Database (Theo):
> *"Selamat pagi Mas Risanto dan Tim TDC. Bagian yang saya kerjakan berfokus pada **Arsitektur Database MySQL 8.0, CRUD Master Data, serta Engine Bulk Ingestion Excel Anti-Duplikat**.*  
> *Pada prototipe UNESA kemarin, data masih statis di sisi tampilan dan belum ada relasi relasional. Di sistem baru ini, saya telah membangun **8 Tabel Relasional MySQL 8.0** yang dinormalisasi dengan Foreign Key ketat, mulai dari `kode_jabatan`, `pegawai`, `users` dengan 4 Role Aktor, `master_jenis_sertifikasi`, `sertifikasi`, `riwayat_sertifikasi` untuk menyimpan sertifikat lama saat perpanjangan, `pelatihan` non-expired, hingga `log_notifikasi_email`.*  
> *Sesuai arahan Mas Risanto, kolom `email_korporat` pada tabel pegawai saya kunci **Wajib Diisi (NOT NULL UNIQUE)** agar modul pengirim email otomatis milik Dafa terjamin tidak pernah gagal kirim."*

### Saat Mempresentasikan Fitur Bulk Import & Anti-Duplikat (Theo):
> *"Masalah besar yang sering dihadapi staf TDC saat mengimpor Excel adalah baris kembar akibat staf mengimpor berulang kali. Untuk menyelesaikan itu, di diagram **MVC 3** ini saya mengimplementasikan dua solusi:*  
> *1. **Template Excel Baku:** Tersedia tombol download template resmi 10 kolom dengan header terstandarisasi PLN.*  
> *2. **Deduplikasi 4 Parameter:** Saat file Excel diunggah, backend secara cerdas memvalidasi kombinasi **[Nama Pegawai + NID + Judul Sertifikasi + Tahun]**. Jika data kembar terdeteksi, data lama tidak akan tertimpa dan baris baru tidak akan dibuat ganda—sistem otomatis melewatinya (skip) dan menampilkan rekap baris mana saja yang duplikat secara transparan kepada staf."*

---

## 🛡️ PERTANYAAN KRUSIAL DARI MAS RISANTO & JAWABAN THEO

1. **❓ Mas Risanto: *"Theo, kalau pas staf import Excel ternyata nama pegawainya belum terdaftar di database, sistemnya bakal error atau gimana?"***
   * **💡 Jawaban Theo:** *"Tidak error, Mas. Di `bulk_import_controller.py`, sistem saya pasang logika auto-provisioning: kalau NID pegawai belum terdaftar di tabel `pegawai`, sistem akan otomatis mendaftarkan pegawai baru tersebut menggunakan data NID, Nama, dan Email dari baris Excel yang bersangkutan dengan jabatan default, baru kemudian sertifikasinya dihubungkan. Jadi staf tidak perlu bolak-balik input pegawai manual satu per satu."*

2. **❓ Mas Risanto: *"Kenapa hak kelola Kode Jabatan harus dikunci khusus Admin, kenapa Staff biasa nggak boleh?"***
   * **💡 Jawaban Theo:** *"Karena Kode Jabatan adalah struktur organisasi fundamental, Mas. Kalau staf biasa diizinkan mengubah atau menghapus Kode Jabatan sembarangan, ribuan data pegawai yang terhubung ke jabatan tersebut bisa terpengaruh atau bahkan putus relasinya (*broken relation*). Maka dari itu, operasi Create, Update, dan Delete Kode Jabatan hanya bisa dieksekusi oleh role `admin`, sedangkan Staff dan Manajemen hanya memiliki hak baca (*read-only*)."*

3. **❓ Mas Risanto: *"Kalau saya mau ekspor data rekapitulasi ke Excel lagi, apakah sudah bisa?"***
   * **💡 Jawaban Theo:** *"Sudah bisa langsung, Mas. Saya sudah sediakan endpoint `GET /api/export/excel`. Staf bisa mengekspor seluruh data atau memfilter berdasarkan tahun tertentu (misal tahun 2026), dan output-nya berupa file Excel rapi dengan sheet terpisah antara Rekap Sertifikasi dan Rekap Pelatihan."*
