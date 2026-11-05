# Panduan Demo End-to-End (Runbook Presentasi Mas Risanto - PT PLN NPS Divisi TDC)

- **Tanggal Acuan Simulasi (Demo Reference Date):** `4 November 2026` (`2026-11-04`)
- **URL Aplikasi Lokal:** `http://127.0.0.1:8600` (Server aktif dengan `ALLOW_DATA_RESET=1`)
- **Akun Demo Super Admin:** Username `admin` | Password `admin123`
- **Lokasi Paket Data Uji:** `/home/dapp/Projects/Program_1/data/uji/` (serta salinan identik di `/home/dapp/Projects/Program_1/data_uji/`)

---

## Ringkasan Paket File Data Uji di `data/uji/`

| No | Nama File / Folder | Fungsi Pengujian | Isi & Skenario Data (Acuan `2026-11-04`) |
| :--- | :--- | :--- | :--- |
| **1** | `01_Master_Import_Sertifikasi_dan_Pelatihan_TDC_2026.xlsx` | **Bulk Import Excel** (Master Sertifikasi & Pelatihan) | **26 Baris Total** (**20 Sertifikasi** lengkap dengan `Level 1/2/3` & `Resource Code` + **6 Pelatihan**):<br>• **4 Sudah Expired** (`< 2026-11-04`)<br>• **4 Kritis H-20** (sisa `1–20 hari`)<br>• **4 Perhatian H-30** (sisa `21–30 hari`)<br>• **3 Pantauan H-60** (sisa `31–60 hari`)<br>• **5 Aktif Aman** (`> 60 hari`, termasuk **3 pegawai tanpa Kode Jabatan** untuk uji *Antrean Penetapan Jabatan*) |
| **2** | `02_pdf_scan_massal/*.pdf` *(18 File PDF Valid)* | **Bulk Upload Scan PDF Otomatis** | **18 file PDF valid** berformat `{NID}_{Nama}_{Judul}.pdf` (14 sertifikasi + 4 pelatihan). Sengaja menyisakan **6 sertifikasi tanpa PDF** agar filter *"Belum Ada Scan PDF"* di tabel Monitoring Sertifikasi dapat didemokan. |
| **3A** | `03_Daftar_Cek_Massal_WA.txt` | **Cek Massal / Audit via Paste Chat WA** | Daftar **7 personil unit pembangkit** format teks grup WhatsApp (`3 ADA_AKTIF`, `2 EXPIRED`, `2 TIDAK_ADA`). |
| **3B** | `03_Audit_Eksternal_Unit_Pembangkit.xlsx` | **Cek Massal / Audit via Upload Excel** | File Excel eksternal berisi **7 personil unit pembangkit** untuk mendemokan download **Excel Berwarna Kuning (`#FEF08A`)** otomatis pada baris `TIDAK_ADA`. |
| **4** | `04_Sinkronisasi_Mutasi_SDM_Ellipse_Nov2026.xlsx` | **Sinkronisasi Mutasi SDM Bulanan (Ellipse)** | **18 baris pegawai SDM** dengan 3 skenario mutasi nyata:<br>• **3 Pegawai Mutasi Unit & Jabatan** (`8815002B` Budi Santoso, `8916003C` Citra Dewi Lestari, `9219006F` Fajar Nugroho)<br>• **2 Pegawai Baru Masuk TDC** (`9725016R` Rendra Pratama Wijaya, `9825017S` Siska Amelia Putri)<br>• **1 Pegawai Pensiun/Nonaktif** (`9623015P` Joko Susilo) |

---

## Runbook Langkah-demi-Langkah Saat Presentasi

### Tahap 1: Persiapan & Reset Bersih (Zona Uji)
1. Buka browser ke **`http://127.0.0.1:8600`** dan login menggunakan **`admin`** / **`admin123`**.
2. Pada sidebar kiri bawah (kelompok **Sistem & Utilitas**), klik menu **`Zona Uji`**.
3. Di panel kanan **Reset Selektif Data Operasional**:
   - Pastikan kotak centang **Sertifikasi**, **Pelatihan**, dan **Data Pegawai** terpilih (biarkan *Master Jabatan* dan *Akun Pengguna* tidak dicentang agar kamus jabatan tetap utuh).
   - Ketik **`HAPUS DATA`** pada kolom konfirmasi.
   - Klik tombol merah **`Eksekusi Reset Data Uji`**.
4. **Hasil di Layar:** Muncul notifikasi sukses; jika Anda membuka **Dashboard Utama**, seluruh kartu KPI (`Total Sertifikasi`, `Aktif`, `Akan Expired`, `Expired`) kini bernilai **`0`** (kanvas siap didemokan dari nol).

---

### Tahap 2: Bulk Import Master Excel & Auto-Match 18 PDF Scan Massal
1. Klik menu **`Bulk Import Excel & PDF`** di sidebar kiri.
2. **Langkah 2A — Import Master Excel (Panel Kiri):**
   - Pada kartu **1. Import Data Excel / CSV**, klik area pilih file lalu pilih:
     `data/uji/01_Master_Import_Sertifikasi_dan_Pelatihan_TDC_2026.xlsx`
   - Biarkan opsi tujuan pada **`Otomatis dari kolom Jenis`** dan mode duplikat **`Perbarui (Timpa data lama)`**.
   - Klik **`Mulai Import Excel`**.
   - **Hasil di Layar:** Ringkasan import menampilkan **26 baris berhasil diproses** (`20 Sertifikasi` + `6 Pelatihan`, `0 Gagal`), serta otomatis mendaftarkan **15 profil pegawai** ke Master Pegawai.
3. **Langkah 2B — Auto-Match 18 Scan PDF (Panel Kanan):**
   - Pada kartu **2. Upload Scan PDF Massal (Otomatis Cocok Nama File)** di sebelah kanan, pilih seluruh **18 file PDF** di dalam folder:
     `data/uji/02_pdf_scan_massal/`
   - Klik **`Unggah & Cocokkan PDF`**.
   - **Hasil di Layar:** Sistem otomatis membedah pola `{NID}_{Nama}_{Judul}.pdf` dan menampilkan hasil **18/18 dokumen PDF berhasil ditautkan** ke baris sertifikasi dan pelatihan yang tepat tanpa perlu upload satu per satu.

---

### Tahap 3: Eksplorasi Dashboard Utama, Dashboard Eksekutif & Monitoring Sertifikasi
1. Klik menu **`Dashboard`** di sidebar kiri:
   - **Tunjukkan 3 Action Cards Prioritas di Atas (`.action-grid`):**
     - Kartu Merah (**Sudah Expired**): **`4`** sertifikat.
     - Kartu Amber (**Expired ≤ 30 Hari**): **`8`** sertifikat (`4` H-20 + `4` H-30).
     - Kartu Biru/Cyan (**Expired 31–60 Hari**): **`3`** sertifikat.
   - **Tunjukkan 4 Kartu KPI & 2 Panel Grafik Kepatuhan di Bawahnya:**
     - **Total Sertifikasi:** `20` | **Aktif (Berlaku):** `16` (`5` Aman + `11` Akan Expired) | **Akan Expired (≤ 60 Hari):** `11` | **Sudah Expired:** `4`.
     - **Panel Kiri (Distribusi Status Sertifikasi):** 3 horizontal progress bar yang proporsional.
     - **Panel Kanan (Komposisi Masa Berlaku):** Grafik **Donut Chart besar (`136px`)** yang menampilkan persentase kepatuhan beserta legenda rinciannya.
   - **Tunjukkan Panel Antrean Penetapan Jabatan:** Menampilkan **3 pegawai** (`8714013N` Nanda Pratama, `9522014O` Oki Setiawan, `9623015P` Joko Susilo) yang masuk dari Excel tanpa Kode Jabatan dan siap ditetapkan langsung dari dashboard.
2. Klik menu **`Dashboard Eksekutif`** di sidebar kiri:
   - Tunjukkan komposisi matriks **Indeks Kepatuhan per Unit Kerja**, **Distribusi Level Profesi (Level 1 / 2 / 3)**, dan daftar prioritas perpanjangan lintas unit pembangkit.
3. Klik menu **`Monitoring Sertifikasi`** di sidebar kiri:
   - Tunjukkan kolom **Level Profesi (`Level 1`, `Level 2`, `Level 3`)**, **Resource Code (`RC-OP-BLR-01`, `RC-K3-UMM-01`, dll.)**, dan tombol **Lihat PDF** pada 14 baris yang sudah memiliki dokumen.
   - Ubahlah filter dropdown dokumen ke **`Belum Ada Scan PDF`** -> tabel langsung menyaring **6 sertifikasi** yang sengaja belum diunggah PDF-nya.
   - Klik tombol **`Cek Massal / Audit Excel`** di kanan atas halaman Monitoring Sertifikasi:
     - **Tab Paste Teks WA:** Buka file `data/uji/03_Daftar_Cek_Massal_WA.txt`, copy-paste isinya ke kotak teks, lalu klik **`Jalankan Pencocokan Cepat`**. Dalam `< 1 detik`, sistem menampilkan hasil **3 `ADA_AKTIF`**, **2 `EXPIRED`**, dan **2 `TIDAK_ADA`** lengkap dengan draf balasan WhatsApp siap *copy-paste*.
     - **Tab Upload Excel & Highlight Kuning:** Pilih file `data/uji/03_Audit_Eksternal_Unit_Pembangkit.xlsx`, lalu klik tombol **`Download Excel Hasil Audit (Highlight Kuning)`**. Buka file Excel hasil unduhan untuk menunjukkan baris personil `TIDAK_ADA` yang otomatis diberi warna stabilo kuning (`#FEF08A`).

---

### Tahap 4: Data Pelatihan & Jadwal Pelatihan Mingguan (Broadcast WA)
1. Klik menu **`Data Pelatihan`** di sidebar kiri.
   - Tunjukkan **6 riwayat pelatihan** pegawai tahun 2026 yang sudah terhubung dengan berkas PDF sertifikat/surat tugasnya.
2. Klik tombol **`Jadwal Pelatihan Mingguan`** di kanan atas:
   - Sistem langsung mengisi periode otomatis minggu ini (`2026-11-02` s/d `2026-11-08`) yang memuat **3 agenda pelatihan minggu berjalan**.
   - Tunjukkan **Preview Template Broadcast WhatsApp** di sisi kanan yang rapi dan siap dikirim ke grup koordinasi unit tanpa fitur generator gambar/flyer yang tidak diperlukan.
   - Klik **`Salin Teks Broadcast WA`** atau **`Salin Format Konfirmasi PIC`** untuk mendemokan kemudahan operasional harian tim TDC.

---

### Tahap 5: Sinkronisasi Mutasi SDM Bulanan (Ellipse / Google Sheets)
1. Klik menu **`Data Pegawai`** di sidebar kiri, lalu klik tombol **`Sinkronisasi Mutasi SDM (Ellipse / GSheets)`**.
2. Pada tab **Unggah File Excel SDM (`.xlsx` / `.csv`)**, pilih file:
   `data/uji/04_Sinkronisasi_Mutasi_SDM_Ellipse_Nov2026.xlsx`
3. Klik **`Jalankan Sinkronisasi SDM`**.
4. **Hasil di Layar (Laporan Audit Mutasi Otomatis):**
   - **Pegawai Baru Ditambahkan (`2`):** `9725016R` (Rendra Pratama Wijaya) & `9825017S` (Siska Amelia Putri).
   - **Pegawai Mutasi Unit / Jabatan (`3`):**
     - `8815002B` (Budi Santoso): `PLTU Paiton` $\rightarrow$ `PLTU Indramayu` (Jabatan naik ke *Supervisor Pemeliharaan Mekanik*).
     - `8916003C` (Citra Dewi Lestari): `PLTU Indramayu` $\rightarrow$ `Kantor Pusat Surabaya` (Jabatan naik ke *Manajer K3L & Kam*).
     - `9219006F` (Fajar Nugroho): `PLTU Tenayan` $\rightarrow$ `PLTU Paiton` (Jabatan naik ke *Supervisor Operasi*).
   - **Sertifikat & Pelatihan Ikut Berpindah Unit Secara Otomatis:** Sistem melaporkan **4 sertifikat** dan **3 data pelatihan** milik ketiga pegawai tersebut otomatis diperbarui mengikuti unit kerja baru mereka tanpa merusak histori dokumen.
   - **Pegawai Pensiun / Nonaktif (`1`):** `9623015P` (Joko Susilo) otomatis ditandai `[NONAKTIF]` dan dikeluarkan dari antrean pengingat masa berlaku.

---

### Tahap 6: Pengingat Email Otomatis (Mode Jadwal TDC H-60 & H-30)
1. Klik menu **`Pengingat Email`** di sidebar kiri.
2. Pastikan mode pemindaian berada pada **`Jadwal TDC (H-60 & H-30)`**, lalu klik tombol utama **`Pindai Kandidat`**.
3. **Hasil di Layar:**
   - Sistem memindai seluruh sertifikasi aktif dan menampilkan kandidat pengingat prioritas pada rentang **H-60** (sisa 31–60 hari) dan **H-30** (sisa 1–30 hari).
   - Tunjukkan fitur **Preview Isi Email HTML**, tombol **Kirim Ulang / Kirim Terpilih**, serta **Riwayat Log Pengiriman Email** di panel bawah.
