# TUTORIAL LENGKAP KERJA BARENG (GIT & GITHUB + ANTIGRAVITY) — TIM DAFA, THEO, & FAWWAZ

> **⚠️ PENTING BANGET: KENAPA KITA NGGAK BOLEH "GABUNGIN DI AKHIR DOANG"?**  
> Kalau kita ngoding sendiri-sendiri di laptop masing-masing dari Selasa sampai Kamis, lalu baru digabung (*integrate*) pas Kamis malam atau Jumat pagi sebelum presentasi ke Mas Risanto, **99% pasti bakal error parah** (nama folder beda, struktur file beda, pemanggilan variabel nggak nyambung).  
> 
> Makanya, kita pakai **1 Repository GitHub Utama** dengan sistem **Sinkronisasi Harian (Tiap Pagi Pull, Tiap Selesai Fitur Push)**.  
> **Kabar baiknya:** Kalian **NGGAK PERLU** hafal perintah Git yang ribet! Kalian cukup nyuruh **Antigravity (AGY)** di laptop kalian buat ngejalanin perintah Git-nya lewat chat bahasa Indonesia biasa!

---

## 🛠️ TAHAP 0: PERSIAPAN AWAL (Cuma Dilakukan Sekali Hari Ini)

1. **Kasih tahu username/email GitHub kalian ke Dafa** supaya Dafa bisa invite kalian sebagai **Collaborator** di Repo GitHub Utama (`Accept Invitation` di email/notifikasi GitHub kalian).
2. Setelah Dafa ngasih **Link Repo GitHub Utama** di grup WA:
   - Buat folder kosong di laptop kalian, lalu **Extract isi file `.zip` (`Paket_AGY_Theo.zip` / `Paket_AGY_Fawwaz.zip`)** ke folder tersebut.
   - Buka folder tersebut di aplikasi **Antigravity (AGY)**.
   - Ketik kalimat ini ke chat Antigravity kalian (ganti `<LINK_REPO_DAFA>` dengan link GitHub dari Dafa):

   **👉 Untuk Theo (Ketik ke AGY Theo):**
   > *"Halo AGY! Tolong hubungkan folder ini ke repository GitHub utama kami di `<LINK_REPO_DAFA>`, tarik isi dari branch `main` (tanpa menghapus file panduan `.md` dan `diagram_aset` yang ada di sini), lalu buatkan dan pindahkan saya ke branch khusus saya bernama `dev-theo`."*

   **👉 Untuk Fawwaz (Ketik ke AGY Fawwaz):**
   > *"Halo AGY! Tolong hubungkan folder ini ke repository GitHub utama kami di `<LINK_REPO_DAFA>`, tarik isi dari branch `main` (tanpa menghapus file panduan `.md` dan `diagram_aset` yang ada di sini), lalu buatkan dan pindahkan saya ke branch khusus saya bernama `dev-fawwaz`."*

---

## 🔄 TAHAP 1: RUTINITAS HARIAN BIAR KODE SELALU NYAMBUNG (SELASA – JUMAT)

Kita pakai **3 Branch terpisah** di GitHub supaya kerjaan kita bertiga nggak pernah saling nimpa:
* **`dev-dafa`** $\rightarrow$ Branch kerja Dafa (Backend Auth/RBAC, Sertifikasi & Perpanjangan History, FileIngest PDF, Notifikasi Email SMTP).
* **`dev-theo`** $\rightarrow$ Branch kerja Theo (Database MySQL 8 Tabel, Model, CRUD Master Jabatan/Pegawai/Kode Sertifikasi, Bulk Import Excel Anti-Duplikat & Export).
* **`dev-fawwaz`** $\rightarrow$ Branch kerja Fawwaz (Frontend UI/UX, Sticky Header Tabel, Dashboard Manajemen Bar/Oval Chart + Toggle `"Lihat Detail"`, Modal & QA).
* **`main`** $\rightarrow$ Branch utama tempat kita nyatuin hasil kerjaan yang udah jalan tiap sore/malam.

---

### ☀️ 1. Setiap Pagi / Sebelum Mulai Ngoding (Tarik Update Teman)
Sebelum kalian mulai ngerjain task hari itu, **selalu tarik (*pull*) dulu progres terbaru dari `main`** supaya file yang udah dikerjain Dafa/Theo/Fawwaz kemarin langsung masuk ke laptop kalian.

* **Cara Paling Gampang (Tinggal Chat ke AGY):**
  > *"AGY, sebelum kita lanjut ngoding hari ini, tolong jalankan `git pull origin main` ke branch saya supaya kode saya sinkron dengan update terbaru dari teman-teman."*
* **Atau kalau mau ketik sendiri di Terminal:**
  ```bash
  git pull origin main
  ```

---

### 💻 2. Saat Sedang Ngoding Bersama AGY (Pegang Area Masing-Masing!)
Supaya pas digabung tidak bentrok (*conflict*), **pastikan AGY kalian hanya mengedit file/folder bagian kalian**:
* **Theo (`dev-theo`):** Fokus di `database_schema.sql`, folder `models/`, dan controller bagian Theo (`JabatanController`, `PegawaiController`, `MasterSertifikasiController`, `BulkImportController`).
* **Fawwaz (`dev-fawwaz`):** Fokus di file tampilan (`views/` atau halaman HTML/CSS/JS), grafik Dashboard Manajemen, dan perbaikan Sticky Tabel.
* **Dafa (`dev-dafa`):** Fokus di `AuthController`, `RoleMiddleware`, `SertifikasiController`, `FileIngestService`, dan `EmailNotificationController`.

> **Catatan Penting Soal Database MySQL:**  
> Kalau **Theo** ada mengubah struktur tabel atau menambah data *seeder* di MySQL, Theo wajib meng-update file `database_schema.sql` lalu nge-push ke GitHub (dan ngabarin di grup WA: *"Guys, `database_schema.sql` ada update ya, tinggal di-import ulang"*).

---

### 🌙 3. Setiap Selesai 1 Fitur / Sore Hari (Simpan & Push ke GitHub)
Jangan nunggu hari Kamis/Jumat! **Setiap kali 1 fitur kecil beres** (misal: *"Tabel MySQL 8 tabel udah jalan"* atau *"Sticky header tabel udah bener"* atau *"Grafik Bar/Oval Manajemen udah tampil"*), langsung **Commit & Push** ke GitHub!

* **Cara Paling Gampang (Tinggal Chat ke AGY):**
  > *"AGY, fitur yang barusan kita kerjakan sudah oke. Tolong cek `git status`, lalu `git add`, `git commit` dengan pesan yang jelas, dan `git push` ke branch saya (`dev-theo` / `dev-fawwaz`) di GitHub!"*
* **Atau kalau mau ketik sendiri di Terminal:**
  ```bash
  git add .
  git commit -m "feat: deskripsi singkat fitur yang selesai"
  git push -u origin dev-theo   # (untuk Fawwaz ganti jadi: dev-fawwaz)
  ```

---

### 🤝 4. Cara Menggabungkan ke Branch `main` (Tiap Sore / Malam)
Begitu kalian sudah nge-push ke branch `dev-theo` atau `dev-fawwaz`:
1. Kabarin di grup WA: *"Daf/Guys, aku barusan push progres Day 1 ke `dev-theo` / `dev-fawwaz` ya!"*
2. Buka halaman GitHub repo kita $\rightarrow$ nanti bakal muncul tombol hijau **"Compare & pull request"** $\rightarrow$ klik **"Create pull request"** $\rightarrow$ lalu klik **"Merge pull request"** ke `main` (atau biar **Dafa** yang bantu cek & klik Merge ke `main`).
3. Setelah di-merge ke `main`, besok paginya kita bertiga tinggal `git pull origin main` lagi, dan **di laptop kita masing-masing fitur buatan Dafa, Theo, dan Fawwaz langsung nyatu secara utuh!**

---

## 💡 RINGKASAN: KENAPA CARA INI JAUH LEBIH ENAK?
1. **Nggak Ada Drama Malam Jumat:** Setiap hari kode kita udah nyatu sedikit demi sedikit di branch `main`. Kalau ada nama variabel yang kurang pas, langsung ketahuan di hari Selasa/Rabu, bukan numpuk pas Jumat pagi.
2. **Fawwaz Bisa Langsung Lihat Data Asli dari Backend Dafa & Theo:** Begitu Dafa & Theo push di hari Selasa/Rabu sore, Fawwaz tinggal `git pull origin main` dan tampilan buatan Fawwaz langsung terhubung ke database MySQL asli!
3. **AGY Kalian yang Ngerjain Teknis Git-nya:** Kalau tiba-tiba muncul pesan error Git atau *merge conflict* kecil, kalian nggak perlu pusing—cukup bilang ke AGY: *"AGY, tolong beresin conflict git ini tanpa menghilangkan kodingan kita dan teman-teman"*, dan AGY akan membereskannya otomatis!
