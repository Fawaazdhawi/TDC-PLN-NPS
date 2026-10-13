# 🎓 CRASH COURSE "VIBE CODER" & CONTEKAN PRESENTASI DAFA KE MAS RISANTO
**Khusus Pegangan Pribadi:** Ahmad Dafa Salam (Dafa)  
**Cakupan:** Penjelasan Bahasa Manusia untuk Seluruh Pekerjaan **Day 1, Day 2, dan Day 3** + Cara Menjelaskan Diagram `View -> Controller -> Model` Seolah Kamu Ngoding Semuanya Sendiri dari Nol.

---

## 🧠 BAB 0: KAMUS KILAT "VIBE CODER" (5 Konsep yang Bikin Kamu Terlihat Jago Banget di Depan Mas Risanto)

Sebelum masuk ke Day 1–3, pahami dulu 5 istilah ini pakai perumpamaan sehari-hari. Kalau kamu paham 5 hal ini, mau diputar-putar pertanyaannya sama Mas Risanto, kamu bakal bisa jawab dengan santai:

### 1. Apa itu Pola `View -> Controller -> Model` (MVC)?
Bayangkan sistem web kita itu seperti **Restoran**:
* **🖥️ VIEW (Tampilan Depan / Layar Browser — Bagian Fawwaz):**
  Ibarat **Meja Pelanggan & Buku Menu**. Tugasnya cuma menampilkan tombol, tabel, grafik, dan form input, lalu menerima klik dari pengguna. *View tidak boleh mikir rumit atau ngambil data langsung ke gudang.*
* **⚙️ CONTROLLER & SERVICE (Otak Pemroses & Satpam Validasi — Bagian Kamu / Dafa):**
  Ibarat **Pelayan & Koki Kepala**. Begitu pengguna klik tombol di *View*, data dikirim ke *Controller*. Tugas *Controller* adalah **mengecek aturan (validasi)**: *"Eh, ini NID-nya bener nggak? Role-nya Admin bukan? File yang di-upload beneran PDF nggak? Sertifikat ini masa berlakunya 3 tahun atau 5 tahun?"*
* **🗄️ MODEL (Gudang Data / Tabel Database MySQL — Bagian Theo & Dafa):**
  Ibarat **Gudang Bahan Makanan (8 Tabel MySQL kita)**. Setelah *Controller* yakin datanya benar, *Controller* menyuruh *Model* untuk menyimpan (`INSERT`/`UPDATE`) atau mengambil (`SELECT`) data dari tabel MySQL.

### 2. Apa itu "Alur Balik / Loop-Back Error" yang Diminta Mas Risanto?
Di rekaman kemarin, Mas Risanto bilang: *"Kalau masukin NID/password salah, alur baliknya ke mana? Harus jelas di diagram."*
* **Artinya:** Kalau pengguna salah input di **View** (misal password salah, atau upload file Word padahal harus PDF), **Controller** langsung menolak (`HTTP 400 / 401`) dan **mengembalikan pengguna ke halaman form semula (*Loop-Back ke View*)** sambil memunculkan pesan peringatan merah, **tanpa menyentuh Database (Model)**.
* Di kode yang kubuat untukmu, setiap kali ada error validasi, kita selalu menyertakan penanda `"loop_back_view"` (misal `"loop_back_view": "LoginView"` atau `"SertifikasiModalView"`) supaya alur baliknya tercatat eksplisit!

### 3. Apa itu `Bcrypt` dan `JWT Token` (Di Kodingan Day 1 Kamu)?
* **`Bcrypt` (Pengacak Password):** Password pegawai di tabel `users` (misal `pln12345`) **tidak disimpan mentah-mentah**, tapi diubah jadi kode acak panjang (`$2b$12$gDPbjRc5...`). Jadi kalaupun ada orang mengintip isi database MySQL, mereka tidak tahu password aslinya.
* **`JWT Token` (Gelang Tiket VIP Digital):** Setelah pegawai berhasil login, *Controller* kamu mencetak "gelang tiket digital" bernama `access_token`. Di dalam gelang itu sudah tertulis identitasnya: `nid`, `nama`, dan **`role` (`admin`, `staff`, `manajemen`, atau `viewer`)**. Setiap kali dia pindah halaman atau klik tombol, gelang itu dicek oleh satpam (`rbac_middleware.py`).

### 4. Apa itu `Transaksi ACID (Begin -> Commit / Rollback)` (Di Kodingan Day 2 Kamu)?
Waktu sertifikat diperpanjang, ada **2 langkah wajib** yang tidak boleh terpisah:
1. Pindahkan data & file PDF sertifikat lama ke tabel History (`riwayat_sertifikasi`).
2. Update tabel `sertifikasi` utama dengan tanggal dan PDF yang baru.
* **Analogi Transfer Bank:** Kalau kamu transfer uang, saldo kamu dipotong (Langkah 1) dan saldo temanmu bertambah (Langkah 2). Bagaimana kalau lampu mati pas Langkah 1 baru selesai? Uangmu hilang!
* Nah, **Transaksi ACID (`conn.begin()` $\rightarrow$ `conn.commit()`)** menjamin: **Langkah 1 (Simpan History Lama) dan Langkah 2 (Update Sertifikat Baru) harus sukses dua-duanya.** Kalau ada error di tengah jalan, otomatis dibatalkan semua (`conn.rollback()`) sehingga data sertifikat lama dijamin **100% aman dan tidak pernah hilang!**

### 5. Apa itu `SMTP` & `Anti-Spam Log` (Di Kodingan Day 3 Kamu)?
* **`SMTP` (Tukang Pos Email Resmi):** Protokol standar untuk mengirim email otomatis dari server Python kita ke alamat email kantor pegawai (`@plnnusantarapower.co.id`) dan menembuskan (**CC**) ke email **Tim Perencanaan TDC**.
* **`Anti-Spam Log` (`log_notifikasi_email`):** Buku catatan tukang pos. Sebelum kirim email pengingat $H-60$, sistem cek buku catatan dulu: *"Eh, sertifikat Budi ini kemarin udah dikirimi email H-60 belum?"* Kalau sudah tercatat `SENT`, hari ini di-skip biar kotak masuk pegawai dan Tim Perencanaan TDC tidak kena spam tiap hari!

---

## 📅 BAB 1: BEDAH TUNTAS KERJAAN DAY 1 KAMU
### Topik: Autentikasi Login, Loop-Back Validasi, & RBAC 4 Role Aktor

#### 1. Tabel Tracking Day 1 (Before UNESA vs After Dafa)
| Aspek | Kondisi Lama (Prototipe UNESA) | Hasil Kodingan Baru Kamu (Day 1) | File Kodingan Kamu |
| :--- | :--- | :--- | :--- |
| **Database Login** | Masih *hardcode* / statis di browser (di-refresh hilang). | Terhubung ke MySQL 8.0 (`users` JOIN `pegawai` JOIN `kode_jabatan`) + *password hashing* `Bcrypt`. | `services/auth_service.py` |
| **Jumlah Aktor** | Hanya 3 aktor (`Admin`, `Staff`, `Viewer`). | **4 Aktor:** Ditambah aktor ke-4 **`Manajemen`** (*Executive View*). | `services/auth_service.py` |
| **Hak Akses Kode Jabatan** | Belum dikunci di level server/backend. | Dikunci dengan *Middleware Guard* `require_admin`: **Hanya Admin TDC** yang bisa tambah/edit/hapus Kode Jabatan. | `services/rbac_middleware.py` |
| **Alur Error (Loop-Back)** | Belum terstruktur per layer MVC. | Jika input kosong / NID tidak ada / password salah $\rightarrow$ *Loop-back* kembali ke `LoginView` dengan kode error jelas. | `controllers/auth_controller.py` |

#### 2. Alur Diagram MVC Day 1 (Lihat Gambar `diagram_aset/mvc_1_auth_login.png`)
Kalau Mas Risanto menunjuk diagram **MVC 1**, jelaskan urutannya dari kiri ke kanan seperti ini:
1. **[Layer View — `LoginView`]:** User memasukkan `NID` dan `Password` lalu klik Login $\rightarrow$ mengirim request `POST /api/auth/login`.
2. **[Layer Controller — `AuthController.login`]:**
   - Mengecek apakah kotak NID/Password kosong? Kalau kosong $\rightarrow$ **Loop-back balik ke `LoginView`** (*"NID dan Password wajib diisi"*).
3. **[Layer Model — `UserModel JOIN PegawaiModel JOIN JabatanModel`]:**
   - Controller memanggil fungsi `fetch_user_by_nid()` di `services/auth_service.py` untuk mencari NID tersebut di tabel `users` sekaligus mengambil nama lengkap, email korporat, dan jabatannya.
4. **[Layer Controller — Validasi & Routing 4 Aktor]:**
   - Kalau NID tidak ditemukan di database atau password Bcrypt tidak cocok $\rightarrow$ **Loop-back balik ke `LoginView`** (*"NID tidak terdaftar / Password salah"*).
   - Kalau cocok $\rightarrow$ Buat `JWT Token` dan arahkan (*route*) ke halaman sesuai ke-4 Role Aktor:
     * Role `admin` $\rightarrow$ diarahkan ke `AdminDashboardView` (bisa akses semua menu + menu eksklusif **Kelola Kode Jabatan**).
     * Role `staff` $\rightarrow$ diarahkan ke `StaffDashboardView` (operasional harian, tapi menu Kelola Kode Jabatan dikunci).
     * Role `manajemen` $\rightarrow$ diarahkan ke `ManajemenDashboardView` (langsung menampilkan grafik Bar/Oval & menyembunyikan tabel bawah dengan flag `hide_detail_table_by_default = True`).
     * Role `viewer` $\rightarrow$ diarahkan ke `ViewerProfileView` (hanya bisa lihat sertifikat dirinya sendiri).

#### 3. 🎙️ Contekan Kalimat Presentasi Day 1 ke Mas Risanto:
> *"Untuk Day 1 Mas, saya mengerjakan fondasi Autentikasi dan pembagian hak akses (RBAC) di sisi Backend sesuai diagram MVC 1 ini. Bedanya dengan versi UNESA kemarin yang masih statis dan cuma 3 role, di sini saya sudah sambungkan ke tabel `users`, `pegawai`, dan `kode_jabatan` menggunakan enkripsi Bcrypt dan JWT Token untuk **4 Aktor** (Admin, Staff, Manajemen, dan Viewer).*  
> *Sesuai arahan Mas Risanto juga, di file `rbac_middleware.py` saya pasang penjaga (`require_admin`) yang mengunci fitur **Kelola Kode Jabatan** supaya eksklusif hanya bisa diakses oleh Admin TDC. Kalau Staff atau role lain mencoba mengakses, langsung ditolak oleh Controller dengan status `403 Forbidden`."*

---

## 📅 BAB 2: BEDAH TUNTAS KERJAAN DAY 2 KAMU
### Topik: Sertifikasi Dinamis (3/5 Tahun), Transaksi History ACID (`riwayat_sertifikasi`), Auto-Rename PDF, & Statistik Grafik Manajemen

#### 1. Tabel Tracking Day 2 (Before UNESA vs After Dafa)
| Aspek | Kondisi Lama (Prototipe UNESA) | Hasil Kodingan Baru Kamu (Day 2) | File Kodingan Kamu |
| :--- | :--- | :--- | :--- |
| **Masa Berlaku Sertifikasi vs Pelatihan** | Disamakan semua, belum ada tabel acuan masa berlaku per kode sertifikasi. | • **Pelatihan biasa** diset `is_non_expired = 1` (tanpa kadaluarsa).<br>• **Sertifikasi** otomatis mengecek tabel `master_jenis_sertifikasi` (apakah kode tersebut **3 Tahun** atau **5 Tahun**) dan menghitung `tgl_expired` secara otomatis. | `services/sertifikasi_service.py` |
| **Perpanjangan Sertifikat (History)** | Saat diperpanjang, data & file PDF lama langsung tertimpa (*overwrite*) dan hilang. | Menggunakan **Transaksi ACID**: saat diperpanjang, data & PDF lama **dipindahkan dulu ke tabel `riwayat_sertifikasi` (History)** baru data utama di-update. Data lama tetap *stay*! | `services/sertifikasi_service.py` & `controllers/sertifikasi_controller.py` |
| **Penamaan File Scan PDF** | Nama file tersimpan seadanya sesuai nama file mentah dari komputer user. | Dibuatkan `FileIngestService` yang otomatis me-rename setiap PDF menjadi format standar: `{NID}_{Nama}_{KodeSertifikasi}_{Tahun}.pdf`. | `services/file_ingest_service.py` |
| **Data Grafik Dashboard Manajemen** | Memakai grafik garis (*line chart*) tanpa pengelompokan warna status per tahun. | Endpoint `/api/dashboard/summary` menghitung jumlah & persentase **Hijau (`AKTIF`)**, **Kuning (`WARNING` H-60/H-30)**, dan **Merah (`EXPIRED`)** + opsi sembunyikan tabel bawah (`Lihat Detail`). | `controllers/sertifikasi_controller.py` |

#### 2. Alur Diagram MVC Day 2 (Lihat Gambar `diagram_aset/mvc_2_sertifikasi_perpanjangan.png`)
Kalau Mas Risanto bertanya bagaimana proses input & perpanjangan sertifikat bekerja di belakang layar:
1. **[Layer View — `SertifikasiModalView`]:** Staf TDC memilih Pegawai, memilih Kode Sertifikasi (misal `SKT-KIT-01` atau `SKK-KON-05`), mengisi tanggal terbit, dan mengunggah file scan `.pdf`.
2. **[Layer Controller — `FileIngestService`]:**
   - Mengecek apakah file yang diunggah benar-benar berekstensi `.pdf`? Kalau bukan `.pdf` (misal `.docx`) $\rightarrow$ **Loop-back balik ke `SertifikasiModalView`** (*"Hanya file PDF yang diizinkan"*).
   - Kalau benar `.pdf`, otomatis di-rename menjadi `{NID}_{NamaPegawai}_{KodeSertifikasi}_{Tahun}.pdf` dan disimpan ke `storage/sertifikat/`.
3. **[Layer Controller $\leftrightarrow$ Model — Hitung Otomatis 3 atau 5 Tahun]:**
   - Controller mengambil kolom `masa_berlaku_tahun` (`3` atau `5`) dari tabel `master_jenis_sertifikasi`.
   - Controller otomatis menjumlahkan `tgl_expired = tgl_terbit + 3 atau 5 tahun` dan menentukan warnanya (Hijau/Kuning/Merah).
4. **[Layer Controller $\rightarrow$ Model — Transaksi ACID Saat Perpanjangan (`/renew`)]:**
   - Ketika staf mengklik **Perpanjang Sertifikat**, fungsi `renew_existing_sertifikasi()` di `services/sertifikasi_service.py` melakukan:
     1. Ambil data sertifikat periode lama dari tabel `sertifikasi`.
     2. **`INSERT` ke tabel `riwayat_sertifikasi`**: Simpan nomor sertifikat lama, tanggal lama, dan path file PDF lama ke tabel History.
     3. **`UPDATE` tabel `sertifikasi`**: Perbarui baris aktif dengan nomor sertifikat baru, tanggal expired baru, dan path PDF baru.

#### 3. 🎙️ Contekan Kalimat Presentasi Day 2 ke Mas Risanto:
> *"Di Day 2 Mas, saya menyelesaikan 3 masalah utama dari evaluasi kemarin. Pertama, saya memisahkan logika **Pelatihan biasa (Non-Expired)** dengan **Sertifikasi** yang mengambil durasi **3 tahun atau 5 tahun** otomatis dari Tabel Master Kode Sertifikasi.*  
> *Kedua, untuk mengatasi masalah prototipe UNESA yang datanya hilang saat sertifikat diperpanjang, di `sertifikasi_service.py` saya menerapkan transaksi database: begitu sertifikat diperpanjang, data dan file PDF periode lama otomatis dipindahkan lebih dulu ke tabel `riwayat_sertifikasi` (History), baru tabel sertifikasi aktifnya di-update. Jadi histori dari tahun ke tahun tetap stay dan bisa dibuka kembali.*  
> *Ketiga, lewat `FileIngestService`, setiap PDF yang di-upload otomatis di-rename rapi menjadi `{NID}_{Nama}_{Kode}_{Tahun}.pdf`."*

---

## 📅 BAB 3: BEDAH TUNTAS KERJAAN DAY 3 KAMU
### Topik: Sistem Notifikasi Email Korporat Otomatis (`H-60` & `H-30`) + CC Tim Perencanaan TDC

#### 1. Tabel Tracking Day 3 (Before UNESA vs After Dafa)
| Aspek | Kondisi Lama (Prototipe UNESA) | Hasil Kodingan Baru Kamu (Day 3) | File Kodingan Kamu |
| :--- | :--- | :--- | :--- |
| **Metode Pengingat Expired** | Hanya daftar pasif di halaman web (staf harus buka web manual buat ngecek). | **Notifikasi Email Korporat Otomatis** ($H-60$ & $H-30$ sebelum expired) langsung ke `email_korporat` pegawai. | `services/email_service.py` & `controllers/email_controller.py` |
| **Koordinasi Penganggaran TDC** | Tidak ada tembusan ke tim perencanaan anggaran. | Setiap email pengingat otomatis di-**CC ke Tim Perencanaan TDC** (`perencanaan.tdc@plnnusantarapower.co.id`) untuk dasar penganggaran (*budgeting*) pelatihan ulang. | `services/email_service.py` |
| **Pencegahan Spam Berulang** | Belum ada tabel log pengiriman notifikasi. | Setiap email yang terkirim dicatat di tabel **`log_notifikasi_email`**. Jika untuk tahap `H-60` sudah berstatus `SENT`, sistem otomatis melewati (*skip*) agar tidak mengirim email ganda tiap hari. | `services/email_service.py` |

#### 2. Alur Diagram MVC Day 3 (Lihat Gambar `diagram_aset/mvc_4_dashboard_manajemen_email.png` — Bagian Bawah)
1. **[Pemicu / Scheduler `07:30 WIB` atau Tombol Trigger di Web]:** Memanggil endpoint `POST /api/notifications/email/trigger-scan` pada `controllers/email_controller.py`.
2. **[Layer Controller $\leftrightarrow$ Model — Pemindaian Sisa Hari & Cek Anti-Spam]:**
   - Fungsi `run_daily_email_reminder_scan()` di `services/email_service.py` membaca seluruh sertifikasi dari `SertifikasiModel`.
   - Menghitung `sisa_hari` dan mengelompokkannya:
     * Sisa $31 \text{–} 60$ hari $\rightarrow$ Kategori **`H-60`** *(Peringatan Awal 2 Bulan — Persiapan Anggaran)*.
     * Sisa $0 \text{–} 30$ hari $\rightarrow$ Kategori **`H-30`** *(Peringatan Mendesak 1 Bulan — Tindak Lanjut Telepon oleh TDC)*.
     * Sisa $< 0$ hari $\rightarrow$ Kategori **`EXPIRED`**.
   - Mengecek ke tabel `log_notifikasi_email` (`is_already_sent`): apakah pegawai ini sudah pernah dikirimi email untuk kategori tersebut? Kalau sudah $\rightarrow$ **Skip**.
3. **[Layer View & Pengiriman SMTP — `render_official_email_html`]:**
   - Merender surat email HTML resmi ber-kop PT PLN Nusantara Power Services lengkap dengan tabel rincian sertifikat dan sisa harinya.
   - Mengirimkan email ke `To: pegawai.email_korporat` dan `Cc: perencanaan.tdc@plnnusantarapower.co.id`, menyimpan bukti file HTML-nya di `storage/email_outbox/`, lalu mencatat status `SENT` ke tabel `log_notifikasi_email`.

#### 3. 🎙️ Contekan Kalimat Presentasi Day 3 ke Mas Risanto (+ Trik Demo Live!):
> *"Untuk Day 3 Mas, sesuai keputusan kita kemarin bahwa notifikasi difokuskan penuh ke **Email Korporat** (tanpa WhatsApp karena semua pegawai PLN pasti punya email kantor), saya sudah membuat modul `email_service.py` dan `email_controller.py`.*  
> *Sistem ini otomatis memindai sertifikat yang masuk masa **H-60 (2 bulan sebelum habis)** dan **H-30 (1 bulan sebelum habis)**, lalu mengirimkan email berformat resmi PLN ke email korporat pegawai sekaligus menembuskan (**CC**) ke email **Tim Perencanaan TDC** supaya bisa langsung dianggarkan. Supaya tidak nyepam tiap hari, setiap email yang sudah terkirim dicatat ke tabel `log_notifikasi_email` sehingga tidak akan dikirim dobel.*  
> *Bahkan Mas, ini contoh wujud asli tampilan email HTML yang diterima pegawai dan Tim Perencanaan TDC (buka file di `storage/email_outbox/email_H-60_9510004D_SKT-KIT-01.html`)."*

---

## 🛡️ BAB 4: 4 PERTANYAAN "TES PEMAHAMAN" DARI MAS RISANTO & JAWABAN JITU KAMU

1. **❓ Mas Risanto: *"Daf, itu gimana caranya sistem tahu kapan harus kirim email H-60 dan kapan nggak usah kirim lagi biar nggak dobel?"***
   * **💡 Jawaban Kamu:** *"Di file `services/email_service.py` saya buat fungsi `classify_reminder_tier()` dan `is_already_sent()`, Mas. Jadi sistem menghitung selisih hari (`tgl_expired` dikurangi tanggal hari ini). Kalau masuk rentang 31–60 hari, dia dilabeli `H-60`. Sebelum kirim SMTP, Controller ngecek dulu ke tabel `log_notifikasi_email` berdasarkan `id_sertifikasi` dan tipe `H-60`. Kalau di tabel log statusnya sudah `SENT`, otomatis di-skip oleh sistem sampai nanti dia masuk ke rentang `H-30` (di bawah 30 hari)."*

2. **❓ Mas Risanto: *"Terus kalau ada staf TDC yang coba-coba nambah atau ngedit Kode Jabatan gimana?"***
   * **💡 Jawaban Kamu:** *"Langsung ketahan di dua lapis, Mas. Di lapis tampilan (View), tombol menu Kode Jabatan sudah kami sembunyikan untuk selain Admin melalui konfigurasi `sidebar_menus` saat login. Dan di lapis Backend (Controller), saya pasang guard `require_admin` di `services/rbac_middleware.py` yang mengecek isi JWT Token-nya. Kalau role di tokennya bukan `admin`, server langsung menolak dengan error `403 Forbidden`."*

3. **❓ Mas Risanto: *"Waktu sertifikat diperpanjang, beneran nggak bakal ilang data dan file PDF tahun lalunya?"***
   * **💡 Jawaban Kamu:** *"Dijamin nggak hilang, Mas. Di endpoint `/api/sertifikasi/{id}/renew` pada `sertifikasi_service.py`, saya pakai transaksi database (`BEGIN` sampai `COMMIT`). Jadi sebelum sistem melakukan `UPDATE` nomor dan tanggal sertifikat baru di tabel `sertifikasi`, sistem wajib melakukan `INSERT` seluruh data lama beserta lokasi file PDF lamanya ke tabel `riwayat_sertifikasi`. Jadi kalau tombol History diklik, semua sertifikat tahun-tahun sebelumnya tetap muncul lengkap sama PDF lamanya."*

4. **❓ Mas Risanto: *"Kenapa di tampilan Manajemen tabel bawahnya disembunyikan dulu?"***
   * **💡 Jawaban Kamu:** *"Sesuai arahan Mas Risanto kemarin, level Manajemen kan fokusnya ke ringkasan analisa eksekutif, bukan ngecek sertifikat satu-satu. Jadi dari endpoint `/api/dashboard/summary` buatan saya, saya kirimkan data rekap jumlah dan persentase status **Hijau (Aktif)**, **Kuning (Warning)**, dan **Merah (Expired)** untuk dirender jadi **Diagram Batang (Bar Chart)** dan **Diagram Oval (Donut Chart)**, disertai pengaturan `hide_detail_table_by_default = True` supaya tabel panjang di bawah baru terbuka kalau mereka klik tombol **'Lihat Detail'**."*
