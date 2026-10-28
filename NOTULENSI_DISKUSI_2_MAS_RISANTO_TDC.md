# 📋 NOTULENSI RESMI & REKAP EVALUASI DISKUSI KE-2 BERSAMA MAS RISANTO (MENTOR TDC)
**Divisi Training & Development Center (TDC) — PT PLN Nusantara Power Services**  
**Waktu Diskusi:** Rekaman Audio `Diskusi Ke-dua.m4a` (Durasi: 56 Menit 29 Detik)  
**Peserta Diskusi:**
1. **Mas Risanto** — Mentor & Atasan Divisi TDC PT PLN Nusantara Power Services
2. **Ahmad Dafa Salam (Dafa)** — Lead Backend Engineer & Software Architect
3. **Muhammad Fawwaz Dhawi (Fawwaz)** — Frontend UI/UX & QA Engineer

---

## Executive Summary: Arah & Sorotan Utama Pertemuan

Pertemuan ke-2 ini merupakan sesi demonstrasi langsung kemajuan sistem monitoring pelatihan & sertifikasi, evaluasi mendalam terhadap fitur-fitur yang sudah dibangun (seperti *Email Reminder Notification*, *Riwayat Arsip Perpanjangan*, *Pemisahan Pelatihan vs Sertifikasi*, dan *Account Management*), serta presentasi spesial program pendamping independen **Certificate Manager (`cert-slicer`)** yang dikembangkan oleh Dafa.

Mas Risanto memberikan apresiasi tinggi terhadap kemajuan sistem (**"Ya udah keren banget sih!"**), sekaligus memberikan serangkaian instruksi teknis, aturan bisnis (*business rules*), serta arahan strategis untuk menyelaraskan sistem dengan operasional nyata PLN NPS (mulai dari integrasi arsip FTP ribuan sertifikat, aturan sertifikat vs lisensi Kemnaker/ESDM, hingga penanganan mutasi pegawai per bulan).

---

## 👥 Bagian 1: Identifikasi & Pembedaan Peran Pembicara (Diarisasi Suara)

Dalam rekaman berdurasi 56 menit 29 detik tersebut, terdapat 3 karakter suara dan pola komunikasi yang sangat khas:

| Pembicara | Peran dalam Diskusi | Ciri Khas Suara & Pola Bicara dalam Rekaman |
| :--- | :--- | :--- |
| **Mas Risanto** | **Mentor / Atasan TDC (Evaluator)** | Memberikan arahan kebutuhan operasional PLN, menanyakan alur sistem (*"Kok pakai AI apa ini?"*, *"Terus NID-nya dapet dari mana?"*, *"Kalau Kemnaker itu ada 3 kan?"*), menetapkan aturan bisnis sertifikasi, dan memberikan evaluasi kritis serta persetujuan fitur. |
| **Ahmad Dafa Salam (Dafa)** | **Lead Developer & Presenter Utama** | Menjelaskan arsitektur backend, mendemokan alur sistem email notifikasi, mendemokan aplikasi **Certificate Manager** buatannya, menjelaskan algoritma OCR, integrasi Gemini AI rescue, kompresi PDF, dan database Neon PostgreSQL. Selalu menyapa dengan sopan (*"Iya Mas"*, *"Ini Mas"*, *"Jadi gini Mas"*). |
| **Muhammad Fawwaz Dhawi (Fawwaz)** | **Frontend UI/UX & Testing Specialist** | Menjelaskan interaksi tampilan antarmuka (UI/UX), tabel data, form modal input, filter, tombol unduh berkas, serta skenario pengujian batas kapasitas data (*stress test 300 baris*). |

---

## 📌 Bagian 2: Rangkuman Poin-Poin yang Dibahas (Notulensi Rapat)

### 1. Sistem Pengingat Email Otomatis (*Email Reminder Engine*)
* **Frekuensi Notifikasi Pengingat:**
  * Sebelumnya disiapkan interval fleksibel. Mas Risanto menegaskan frekuensi resmi yang efektif: **Kirim 2 kali saja**, yaitu pada **$H-30$** (1 bulan sebelum kadaluarsa) dan **$H-20$** (atau $H-60$ sebagai persiapan anggaran). Pengingat mingguan tidak diperlukan agar tidak menumpuk di inbox (*anti-spam*).
* **Pemisahan Tombol "Pengecekan (Scan)" vs "Kirim Notifikasi":**
  * Mas Risanto meminta agar proses pemindaian (*scan/check*) dipisah dari eksekusi pengiriman (*send email*).
  * Staf/Admin bisa menjalankan pengecekan terlebih dahulu untuk melihat daftar sertifikat yang mendekati kadaluarsa, lalu memutuskan apakah ingin langsung mengirimkan email atau mengeceknya terlebih dahulu.

### 2. Riwayat & Transaksi Perpanjangan Sertifikat (*History Preservation*)
* **Logika Perpanjangan Berhasil Didemokan:**
  * Dafa mendemokan bahwa ketika tombol *Perpanjang* ditekan, data periode lama otomatis masuk ke tabel **Riwayat & Arsip** tanpa menghapus data sebelumnya.
* **Syarat Mutlak Perpanjangan (Aturan Baru Mas Risanto):**
  * **File Scan Sertifikat Periode Sebelumnya WAJIB ADA di sistem.**
  * Jika suatu sertifikat belum memiliki berkas fisik scan lama, perpanjangan tidak boleh diproses sebelum berkas scan lamanya diunggah. Hal ini penting untuk audit kepatuhan (*compliance*).

### 3. Pemisahan Tegas Tab "Pelatihan" vs "Sertifikasi"
* **Karakteristik Data:**
  * **Pelatihan Biasa:** Tidak memiliki masa berlaku / tidak pernah kadaluarsa (contoh: *Training ISO*, *Pelatihan Internal Corpu*). Cukup didata riwayat keikutsertaannya.
  * **Sertifikasi Kompetensi:** Memiliki masa berlaku (3 atau 5 tahun) dan wajib dipantau untuk perpanjangan.
* **Tampilan UI:**
  * Di antarmuka utama, data Pelatihan dan data Sertifikasi harus memiliki tab/halaman terpisah agar staf fokus pada pemantauan perpanjangan sertifikasi tanpa terdistraksi pelatihan umum.

### 4. Standarisasi Judul & Level Kompetensi Ketenagalistrikan (SKTTK DJK ESDM)
* **Struktur Level (1 s.d. 6):**
  * **Level 1, 2, 3:** Jenjang **Pelaksana** (*Pelaksana Muda, Pelaksana Madya, Pelaksana Utama*).
  * **Level 4, 5, 6:** Jenjang **Analis / Ahli** (*Analis Muda, Analis Madya, Analis Utama*).
* **Format Baku Penamaan Sertifikasi yang Disetujui Mas Risanto:**
  * Mas Risanto menyetujui format gabungan:  
    `{Jenjang Level} + {Peran Jabatan} + {Jenis Unit Pembangkit}`  
    Contoh: **`Analis Muda Operator Control Room Unit PLTU Batubara`**.
  * Parameter ini diambil dari deskripsi jabatan pada lampiran surat transmittal / roster okupasi.

### 5. Klasifikasi 3 Lembaga Penerbit Sertifikasi & Jenis Dokumennya
Mas Risanto menjabarkan 3 rumpun sertifikasi utama di PLN NPS:
1. **ESDM (Direktorat Jenderal Ketenagalistrikan / DJK):**
   * Berupa **SKTTK (Sertifikat Kompetensi Tenaga Teknik Ketenagalistrikan)**.
   * Masa berlaku standar: **5 Tahun**.
2. **BNSP (Badan Nasional Sertifikasi Profesi / LSP):**
   * Berlogo Garuda / LSP terlisensi BNSP.
   * Masa berlaku: **3 Tahun** (atau 5 tahun tergantung skema).
3. **Kemnaker (Kementerian Ketenagakerjaan - K3 & Operasional):**
   * Terdiri dari 2 kategori dokumen:
     * **Level Operator/Petugas:** Mendapatkan 2 dokumen: **Sertifikat** + **Lisensi K3** (kartu fisik menyerupai KTP).
     * **Level Ahli K3:** Mendapatkan 3 dokumen: **Sertifikat Kemnaker** + **Surat Keputusan Penunjukan (SKP)** + **Lisensi K3**.
   * Masa berlaku SKP/Lisensi umumnya: **3 Tahun**.

### 6. Pemanfaatan Arsip Server FTP PLN (Ribuan Sertifikat Lama)
* Mas Risanto menginformasikan bahwa di server **FTP internal PLN NPS**, tersimpan arsip ribuan file scan sertifikat pegawai (dari tahun 2018–2020 hingga sekarang).
* Diharapkan data 3–5 tahun terakhir dari FTP dapat dimasukkan ke dalam sistem monitoring.
* **Keputusan Alur Ingest:**
  * Karena mengunggah ribuan file mentah langsung ke web akan sangat membebani server dan browser, disepakati alur:
    $$\text{Arsip Mentah FTP} \longrightarrow \mathbf{\text{Certificate Manager (Lokal)}} \longrightarrow \text{Hasil PDF Terstandar + Excel Manifest} \longrightarrow \mathbf{\text{Bulk Import Web}}$$

### 7. Fitur Filter Operasional Berdasarkan Kebutuhan Unit Pembangkit
* Mas Risanto meminta penambahan fitur filter pencarian yang sangat penting bagi operasional TDC:
  1. **Filter Berdasarkan Unit Kerja:** Unit-unit pembangkit (misal *UP Paiton, UP Gresik, UP Pacitan, UP Indramayu, UP Amurang*) sering meminta data rekap sertifikasi personil di unit mereka.
  2. **Filter Berdasarkan Nama / NID Pegawai.**
  3. **Fitur Bulk Download PDF (Unduh Terpilih):** Kemampuan untuk mencentang (*checklist*) beberapa baris sertifikat dan mengunduhnya sekaligus dalam bentuk ZIP.

### 8. Penanganan Mutasi / Rotasi Pegawai Bulanan (*Data Master Sync*)
* Di PLN NPS, rotasi dan mutasi pegawai berlangsung dinamis setiap bulannya (misal mutasi dari *UP Amurang* ke *UP Ketapang*, atau promosi jabatan).
* Sistem harus menyediakan mekanisme **"Import Data Master SDM Terbaru"** (dari file *Ellipse*) pada menu Pengaturan Admin, sehingga database pegawai selalu ter-update tanpa harus menghapus data sertifikasi yang sudah ada.

### 9. Kompresi Berkas PDF Otomatis (*Storage Quota Optimization*)
* Untuk menghemat ruang penyimpanan server/database (terutama paket gratisan atau kuota server lokal), Dafa telah melengkapi backend dengan kompresor PDF otomatis yang mereduksi ukuran berkas dari $\sim 1\text{ MB}$ menjadi $\sim 250\text{--}500\text{ KB}$ per berkas. Hal ini memungkinkan sistem menampung ribuan sertifikat tanpa kendala kuota.

### 10. Penyempurnaan Tampilan Form Input: *Searchable Dropdown*
* Karena daftar kode sertifikasi sangat panjang (mencapai puluhan hingga ratusan kode), penggunaan dropdown select biasa menyulitkan pengguna karena harus men-scroll sangat panjang.
* Dafa & Fawwaz mengusulkan perbaikan berupa **Searchable Dropdown (Select dengan pencarian ketik)** pada pemilihan kode sertifikasi.

---

## 🛠️ Bagian 3: Pemahaman Mendalam Program "Certificate Manager" (`cert-slicer`)

Program yang dikembangkan secara mandiri oleh Dafa di folder `/mnt/windows/dev/cert-slicer/` (dan `/home/dapp/Projects/cert_slicer`) merupakan aset luar biasa yang menjadi solusi utama atas kendala manual Mbak Sekar.

### 1. Latar Belakang & Masalah Riil yang Diselesaikan
* **Kondisi Sebelumnya di TDC:**
  * Mbak Sekar menerima berkas scan sertifikat dalam bentuk bundel tebal (satu PDF berisi puluhan peserta), sertifikat bolak-balik (halaman 1 kompetensi, halaman 2 silabus/transkrip unit), serta lampiran surat pengantar (*roster*).
  * Mbak Sekar harus memotong (*slice*) satu per satu secara manual dan mengganti nama file manual di Windows Explorer, yang memakan waktu berjam-jam.
  * Ketika dicoba di laptop dinas Mbak Sekar, proses render awal memakan waktu **10–15 menit**.

### 2. Arsitektur Teknis `cert-slicer`
* **Local-First & Onboard OCR:**
  * Menggunakan **RapidOCR (PP-OCRv6)** dengan *runtime* ONNX lokal, berjalan 100% offline tanpa koneksi internet sehingga aman dari kebocoran data (*data privacy compliance*).
  * **Optimasi "Sweet Spot" 130 DPI:** Mengubah DPI render dari 200 DPI ke 130 DPI menghasilkan akselerasi 9x lipat ($\approx 0.57$ detik per halaman) dengan akurasi pengenalan teks tetap 100%. Inilah versi ringan yang dibuat Dafa agar lancar di laptop spesifikasi standar kantor.
* **Fuzzy Matching Nama Pegawai Indonesia:**
  * Mencocokkan nama hasil OCR dengan tabel `Data Master SDM April (Ellipse)`.
  * Mampu menangani singkatan nama khas Indonesia (*M., Moh., Ach., Muh.*), patronimik (*Bin/Binti*), variasi ejaan lama (*oe/u, ch/kh*), serta nama tunggal (*mononym*).
  * Dilengkapi skor disambiguasi berbasis unit kerja dan posisi.
* **Deteksi Roster Dokumen & Lampiran:**
  * Mengidentifikasi surat pengantar, daftar hadir, atau transkrip nilai secara otomatis dan memberikan penanda `[LAMPIRAN]`.
* **Hybrid Selective AI Vision Rescue (Pass 2):**
  * Jika sertifikat memiliki kontras buruk atau tata letak non-standar sehingga skor fuzzy $< 92\%$, sistem dapat memanggil Gemini API (Flash-Lite) dalam batch 5 dokumen untuk penyelamatan otomatis.
* **Desktop Review GUI (Tkinter):**
  * Menyediakan antarmuka desktop dengan pratinjau halaman PDF langsung (*canvas zoom & pan*) untuk memvalidasi kasus ambigu (misal jika ada dua nama "Susilo": *Susilo Bambang* vs *Susilo Wicaksono*).
* **Dual Output:**
  1. File PDF terstandar dengan penamaan rapi: `{NID}_{NamaPegawai}_{Judul}_{Tahun}.pdf`.
  2. File Excel audit 16-kolom (`data.xlsx` & `manifest_slice.xlsx`) yang strukturnya siap langsung di-import ke Web Monitoring TDC!

---

## 🚀 Bagian 4: Roadmap Pengembangan Selanjutnya & Rencana Perbaikan

Berdasarkan seluruh hasil diskusi, berikut adalah rincian pembagian tugas dan prioritas pengembangan:

```mermaid
flowchart TD
    subgraph "Tahap 1: Penyempurnaan Backend & Database (Dafa & Theo)"
        A1["Pemisahan Scan vs Send Email (H-30 & H-20)"]
        A2["Validasi Prasyarat Perpanjangan (Scan Lama Wajib Ada)"]
        A3["Fitur Sync/Import Bulanan Data Master SDM Ellipse"]
        A4["Endpoint Bulk Download ZIP Berkas Terpilih"]
    end

    subgraph "Tahap 2: Penyempurnaan Frontend & UI/UX (Fawwaz)"
        B1["Pemisahan Tab/Halaman Pelatihan vs Sertifikasi"]
        B2["Filter Cepat: Unit Pembangkit (UP) & Nama Pegawai"]
        B3["Implementasi Searchable Dropdown Kode Sertifikasi"]
        B4["Checkbox Multi-Select & Tombol 'Unduh PDF Terpilih'"]
    end

    subgraph "Tahap 3: Pipeline Certificate Manager & Ingest FTP (Dafa)"
        C1["Pemetaan Baku Judul SKTTK: Level 1-6 + Peran + Unit"]
        C2["Distribusi Aplikasi Portable Windows ke Mbak Sekar"]
        C3["Ingest Massal Arsip FTP (3-5 Tahun Terakhir) ke Web"]
    end

    A1 --> B1
    A2 --> B1
    A4 --> B4
    C1 --> C3
    C3 --> A3
```

### Checklist Rincian Tindak Lanjut:

1. **Email Engine:**
   - [ ] Ubah jadwal pengingat resmi menjadi tier **$H-30$** dan **$H-20$**.
   - [ ] Pisahkan endpoint `/scan` (hanya menampilkan daftar sertifikat warning) dan `/send` (eksekusi pengiriman SMTP resmi ber-CC ke Tim Perencanaan TDC).
2. **Aturan Bisnis Perpanjangan Sertifikat:**
   - [ ] Tambahkan validasi pada `SertifikasiController.renew`: jika `file_pdf_lama` kosong atau berkas fisik tidak ada di direktori penyimpanan, tolak perpanjangan dengan peringatan *"File scan sertifikat periode sebelumnya wajib diunggah lebih dahulu."*
3. **UI / UX Antarmuka:**
   - [ ] Buat dua tab navigasi terpisah: **Tab Monitoring Sertifikasi** dan **Tab Riwayat Pelatihan**.
   - [ ] Tambahkan filter dropdown **Unit Kerja** (UP Paiton, UP Gresik, UP Pacitan, UP Indramayu, dll.) pada tabel sertifikasi.
   - [ ] Pasang *Searchable Select Box* pada pemilihan Kode Sertifikasi di modal tambah/edit.
   - [ ] Pasang checkbox baris tabel + tombol **"Unduh ZIP Terpilih"**.
4. **Certificate Manager & Data Ingest:**
   - [ ] Terapkan format penamaan otomatis `{Jenjang} {Peran} {Unit}` (misal: *Analis Muda Operator Control Room Unit PLTU*) pada modul `levels.py` dan `bulk.py`.
   - [ ] Siapkan paket distribusi portable `CertificateManager_v1.0_Windows.zip` untuk Mbak Sekar.
   - [ ] Kolaborasi dengan Theo untuk menarik arsip FTP 3–5 tahun terakhir melalui Certificate Manager, lalu mengimpor hasilnya ke Web Monitoring.
5. **Administrasi Magang:**
   - [ ] Melakukan finalisasi dokumen administrasi magang ITS (PKS, IKA, dan berkas tanda tangan basah & berstempel resmi) bersama Mas Risanto.

---
*Notulensi ini disusun secara komprehensif dari transkripsi lengkap rekaman diskusi `Diskusi Ke-dua.m4a` untuk menjadi acuan pengerjaan bersama tim pengembang.*
