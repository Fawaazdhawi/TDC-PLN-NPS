# BUKU PANDUAN KOMPREHENSIF & ARSITEKTUR SISTEM
# SISTEM INFORMASI MONITORING PELATIHAN & SERTIFIKASI PEGAWAI
## PT PLN Nusantara Power Services — Divisi Training & Development Center (TDC)

---

> **Tingkat Dokumen**: Master Technical & Operational Specification (SSOT)  
> **Klasifikasi**: Internal Enterprise Documentation — PT PLN Nusantara Power Services  
> **Target Audiens**: Lead Engineer, System Architect, Database Engineer, Frontend/QA, Divisi Diklat & Perencanaan TDC, serta Auditor Kepatuhan Ketenagalistrikan.  
> **Versi Dokumen**: 3.0.0-Enterprise (Clean Corporate Architecture Edition)

---

## DAFTAR ISI
1. [Bab 1: Landasan Filosofis & Regulasi Ketenagalistrikan](#bab-1-landasan-filosofis--regulasi-ketenagalistrikan)
2. [Bab 2: Arsitektur Data & Dekonstruksi Fitur (Mengapa Sistem Ini Dibangun Seperti Ini?)](#bab-2-arsitektur-data--dekonstruksi-fitur)
   - 2.1 [Dikotomi Sertifikasi Kompetensi vs Pelatihan Pegawai](#21-dikotomi-sertifikasi-kompetensi-vs-pelatihan-pegawai)
   - 2.2 [Urgensi Eksistensi Data Pegawai dalam Monitoring Sertifikasi](#22-urgensi-eksistensi-data-pegawai-dalam-monitoring-sertifikasi)
   - 2.3 [Filosofi Master Kode Jabatan (Kompetensi Berbasis Jabatan)](#23-filosofi-master-kode-jabatan-kompetensi-berbasis-jabatan)
   - 2.4 [Prinsip ACID History: Mengapa Arsip Lama Dilarang Ditimpa (Anti-Overwrite)](#24-prinsip-acid-history-mengapa-arsip-lama-dilarang-ditimpa)
   - 2.5 [Rasionalitas Bulk Import Multi-File & Formula Deduplikasi 4 Parameter](#25-rasionalitas-bulk-import-multi-file--formula-deduplikasi-4-parameter)
   - 2.6 [Mekanisme Early Warning System (EWS) Email & Urgensi CC Tim Perencanaan](#26-mekanisme-early-warning-system-ews-email--urgensi-cc-tim-perencanaan)
   - 2.7 [Filter Dinamis & Export Excel Kontekstual](#27-filter-dinamis--export-excel-kontekstual)
   - 2.8 [Prinsip Least Privilege: Matriks RBAC 4 Aktor](#28-prinsip-least-privilege-matriks-rbac-4-aktor)
   - 2.9 [Desain UI/UX Corporate: Menolak 'AI Slop' Menuju Kerapian Korporat](#29-desain-uiux-corporate-menolak-ai-slop-menuju-kerapian-korporat)
3. [Bab 3: Panduan Operasional Lengkap per Fitur (SOP Penggunaan)](#bab-3-panduan-operasional-lengkap-per-fitur)
4. [Bab 4: Diagram Alur Arsitektur & Interaksi Sistem (Mermaid)](#bab-4-diagram-alur-arsitektur--interaksi-sistem)
5. [Bab 5: Tanya Jawab Kritis & Panduan Penguasaan Mahir (PhD-Level Q&A)](#bab-5-tanya-jawab-kritis--panduan-penguasaan-mahir)

---

## BAB 1: LANDASAN FILOSOFIS & REGULASI KETENAGALISTRIKAN

### 1.1 Mengapa Sertifikasi Bukan Sekadar Dokumen Administratif?
Di sektor energi dan utilitas, khususnya operasional pembangkitan tenaga listrik PT PLN Nusantara Power Services, sertifikasi kompetensi memiliki status **hukum dan keselamatan kritis**. Pembangkit listrik memproses energi bertekanan tinggi (uap superkritis), tegangan ekstra tinggi ($150\text{ kV} - 500\text{ kV}$), bahan bakar kimia berbahaya, serta mekanikal turbin berkecepatan ribuan RPM.

Kegagalan kompetensi personil dapat mengakibatkan:
1. **Bencana Fisik & Fatalitas (Human Hazard)**: Ledakan boiler, sengatan busur listrik (*arc flash*), dan kegagalan isolasi.
2. **Pemadaman Masal (Blackout)**: Gangguan keandalan pasokan listrik regional yang merugikan perekonomian miliaran rupiah per jam.
3. **Pencabutan Izin Operasi Pembangkit (SLO)**: Berdasarkan **Undang-Undang No. 30 Tahun 2009 tentang Ketenagalistrikan**, setiap tenaga teknik ketenagalistrikan **wajib memiliki Sertifikat Kompetensi Tenaga Teknik Ketenagalistrikan (SKTTK)** yang teregistrasi di Direktorat Jenderal Ketenagalistrikan (DJK) Kementerian ESDM.
4. **Pembatalan Polis Asuransi Industri**: Jika terjadi insiden turbin rusak namun operator yang bertugas memegang sertifikat yang telah kedaluwarsa, pihak asuransi berhak membatalkan klaim pertanggungan.

Sistem monitoring ini bukan sekadar aplikasi pencatatan, melainkan **Garis Pertahanan Kepatuhan (*Compliance Defense Line*)** bagi PT PLN Nusantara Power Services.

---

## BAB 2: ARSITEKTUR DATA & DEKONSTRUKSI FITUR
*(Filosofi di Balik Rancang Bangun Setiap Komponen)*

### 2.1 Dikotomi Sertifikasi Kompetensi vs Pelatihan Pegawai
Banyak sistem umum menggabungkan diklat dan sertifikasi menjadi satu entitas. Dalam sistem TDC PLN NPS, keduanya **dipisahkan secara arsitektural**:

```
+-----------------------------------------------------------------------------------+
|                        PENGEMBANGAN SDM KETENAGALISTRIKAN                         |
+-----------------------------------------------------------------------------------+
               |                                                   |
               v                                                   v
   [ SERTIFIKASI KOMPETENSI ]                              [ PELATIHAN PEGAWAI ]
   - Terikat Masa Berlaku (3 / 5 Tahun)                    - Seumur Hidup (Non-Expired)
   - Lisensi Resmi (DJK ESDM, BNSP, Kemenaker)             - Pengembangan Kapasitas Internal
   - Menggugurkan Izin Kerja jika Habis                    - Tidak Menggugurkan Izin Kerja
   - Wajib Notifikasi Eskalasi (H-60, H-30, H-7)           - Bersifat Riwayat Pembelajaran
   - Output: SKK, SKTTK, Lisensi K3                        - Output: Sertifikat Kehadiran / Workshop
```

* **Data Sertifikasi**: Memiliki siklus hidup ketat (*strict lifecycle*). Memerlukan kalkulasi dinamis sisa hari ($\Delta t$), peringatan kedaluwarsa, perpanjangan berkala, dan bukti berkas legalitas.
* **Data Pelatihan**: Berfungsi sebagai repositori *continuous learning* (misal: *Workshop Leadership*, *Refreshment K3 Dasar*, *Pelatihan Soft Skills*). Berstatus `NON-EXPIRED` dan tidak membebani sistem kalkulasi alarm darurat.

---

### 2.2 Urgensi Eksistensi Data Pegawai dalam Monitoring Sertifikasi
Mengapa sistem monitoring sertifikat membutuhkan menu direktori `Data Pegawai` tersendiri?
1. **Integritas Relasional (Foreign Key Integrity)**: Sertifikat tidak bisa berdiri mandiri; ia harus merujuk ke subjek hukum tetap, yaitu entitas Pegawai dengan **Nomor Induk Dinas (NID)** sebagai *Primary Key*.
2. **Kanal Pengiriman Notifikasi Resmi**: Pegawai harus memiliki alamat `email_korporat` terdaftar (`@plnnusantarapower.co.id`). Jika email tidak valid, notifikasi darurat tidak akan sampai ke kotak masuk.
3. **Distribusi Unit Pembangkit**: Pegawai bertugas di berbagai unit (UP Gresik, UP Paiton, UP Muara Tawar, dsb.). Data pegawai memungkinkan analisis ketersediaan tenaga ahli bersertifikat per unit lokasi.
4. **Identitas Multi-Role RBAC**: Menentukan apakah pegawai tersebut login sebagai Viewer (melihat sertifikat sendiri) atau bertindak sebagai Administrator/Staff.

---

### 2.3 Filosofi Master Kode Jabatan (Kompetensi Berbasis Jabatan)
Mengapa menu `Kelola Kode Jabatan` ada di sistem ini dan mengapa wajib dipisahkan dari Data Pegawai?

Di lingkungan PLN NPS, kompetensi melekat pada formasi jabatan (**Job Competency Matrix**).
* Seorang `JBT-TDC-01` (Supervisor Administrasi Diklat) memerlukan kompetensi manajemen pelatihan.
* Seorang `JBT-KIT-01` (Teknisi Pemeliharaan Turbin Uap) diwajibkan memegang sertifikat level teknis turbin.
* Seorang `KPM2IB0AF` (Officer HSE/K3) diwajibkan memegang sertifikat Ahli K3 Umum Kemenaker.

#### Mengapa Dipisahkan ke Menu Tersendiri Khusus Admin?
1. **Pemisahan Peran Operasional vs Konfigurasi Standar**: Pegawai atau Staf operator bertugas menginputkan sertifikat yang diraih personil. Namun yang menentukan **apa standar kode jabatan PLN NPS** adalah Manajemen/Admin TDC.
2. **Mencegah Anarki Standardisasi**: Jika Staf bisa bebas membuat kode jabatan baru, akan terjadi variasi nama (misal: `TEKNISI-01`, `Teknisi_1`, `Tek-Listrik`). Kode jabatan harus terkunci (*immutable standard*) agar kompatibel dengan sistem ERP korporat (SAP / Ellipse PLN).

---

### 2.4 Prinsip ACID History: Mengapa Arsip Lama Dilarang Ditimpa (Anti-Overwrite)
Ketika seorang teknisi memperpanjang sertifikatnya yang kedaluwarsa, tindakan yang lazim namun fatal pada spreadsheet manual adalah **menimpa tanggal dan nomor sertifikat lama dengan yang baru**.

Dalam sistem ini, diterapkan prinsip **ACID Transaction Preservation**:
$$\text{Sertifikasi Baru } (\text{Aktif}) \xrightarrow{\text{Perpanjang}} \begin{cases} \text{Tabel Sertifikasi Utama diupdate ke masa berlaku baru} \\ \text{Data periode lama dipindahkan otomatis ke Tabel Riwayat (History)} \end{cases}$$

#### Mengapa Arsip Lama Wajib Tersimpan Abadi?
1. **Audit Forensik Ketenagalistrikan**: Jika terjadi audit investigasi terhadap operasional pembangkit tahun 2024, auditor DJK/ESDM akan menanyakan: *"Apakah operator pada tanggal 12 Maret 2024 bersertifikat sah?"*. Jika data lama ditimpa dengan sertifikat tahun 2026, perusahaan kehilangan bukti kepatuhan masa lalu.
2. **Riwayat Jam Terbang Personil**: Menjadi landasan rekam jejak penilaian promosi jabatan dan kenaikan level sertifikasi profesi (Level 1 $\rightarrow$ Level 2 $\rightarrow$ Level 3).

---

### 2.5 Rasionalitas Bulk Import Multi-File & Formula Deduplikasi 4 Parameter

#### Masalah Lapangan:
Divisi TDC menerima laporan rekapan berkas pelatihan dari puluhan unit pembangkit yang tersebar di seluruh Indonesia dalam bentuk berkas Excel terpisah.

#### Solusi Multi-File Queue:
Staf TDC dapat memilih banyak berkas sekaligus (*Multiple File Selection*) melalui klik `Ctrl/Shift` atau *Drag-and-Drop* langsung ke kotak antrian (*Drop Zone*). Sistem akan membaca seluruh berkas secara sekuensial tanpa harus diunggah satu per satu.

#### Formula Deduplikasi 4 Parameter:
Untuk mencegah data kembar akibat berkas yang berulang kali dikirim antar unit, sistem menerapkan algoritma komputasi identitas unik:

$$\text{Composite Signature} = \text{Hash}\Big(\text{Trim}(\text{NID}) \;\Vert\; \text{Trim}(\text{Nama}) \;\Vert\; \text{Trim}(\text{Judul Sertifikasi}) \;\Vert\; \text{Year}(\text{Tanggal Kegiatan})\Big)$$

* **Evaluasi Batch**: Jika di dalam file A terdapat baris X, dan di file B terdapat baris X yang identik, sistem hanya memasukkan file A dan menandai file B sebagai *Skipped (Duplikat antar berkas)*.
* **Evaluasi Database**: Jika data sudah tercatat di sistem dari periode sebelumnya, baris tersebut dilewati secara otomatis tanpa merusak data yang telah ada.

---

### 2.6 Mekanisme Early Warning System (EWS) Email & Urgensi CC Tim Perencanaan

#### Matriks Eskalasi Notifikasi Bertingkat:
| Sisa Hari ($\Delta t$) | Kategori Notifikasi | Frekuensi Pengiriman | Wording Header Email |
| :---: | :---: | :---: | :--- |
| $\Delta t < 0$ | **EXPIRED** | Tiap Hari | `PEMBERITAHUAN RESMI: MASA BERLAKU SERTIFIKAT TELAH KADALUARSA` |
| $0 \le \Delta t \le 7$ | **H-7 (Mendesak)** | Tiap Hari | `PENGINGAT MENDESAK: MASA BERLAKU SERTIFIKAT AKAN KADALUARSA DALAM X HARI` |
| $8 \le \Delta t \le 30$ | **H-30 (Mingguan)** | Tiap 1 Minggu | `PENGINGAT MINGGUAN: MASA BERLAKU SERTIFIKAT AKAN KADALUARSA DALAM X HARI` |
| $31 \le \Delta t \le 60$ | **H-60 (Bulanan)** | Tiap 1 Bulan | `PEMBERITAHUAN AWAL: MASA BERLAKU SERTIFIKAT AKAN KADALUARSA DALAM X HARI` |

#### Mengapa Wajib Menembuskan (CC) ke Tim Perencanaan TDC?
* **Alasan Penganggaran RKAP**: Penyelenggaraan uji kompetensi (LSP/DJK) membutuhkan biaya investasi diklat. Tim Perencanaan TDC (`perencanaan.tdc@plnnusantarapower.co.id`) memerlukan data rekapitulasi real-time tentang siapa saja yang akan expired pada triwulan depan agar dapat mengalokasikan anggaran dalam **Rencana Kerja & Anggaran Perusahaan (RKAP)**.
* **Log Anti-Spam**: Sistem mencatat setiap pengiriman ke tabel `log_notifikasi_email`. Jika pada hari yang sama pengingat kategori tersebut sudah dikirim, sistem secara otomatis melewatinya agar tidak membombardir kotak masuk pegawai.

---

### 2.7 Filter Dinamis & Export Excel Kontekstual
Fitur Export Excel pada sistem ini dirancang dengan prinsip **What You Filter Is What You Export**:
* Jika filter status disetel pada `Akan Expired`, jenis sertifikasi `DJK ESDM`, dan tahun `2026`, maka berkas spreadsheet `.xlsx` yang diunduh hanya berisi baris-baris yang memenuhi kriteria tersebut.
* **Manfaat**: Memudahkan Staf TDC ketika diminta oleh Manager: *"Tolong buatkan daftar teknisi boiler yang sertifikatnya akan mati di tahun 2026 ini saja"*. Cukup filter di dashboard, lalu klik **Export Excel**.

---

### 2.8 Prinsip Least Privilege: Matriks RBAC 4 Aktor

```
+--------------------------------------------------------------------------------------------------------+
|                                    MATRIKS HAK AKSES PERAN (RBAC)                                      |
+----------------------+--------------------+--------------------+--------------------+------------------+
| Fitur / Menu         | ADMIN TDC          | STAFF TDC          | MANAJEMEN          | VIEWER / PEGAWAI |
+----------------------+--------------------+--------------------+--------------------+------------------+
| Executive Dashboard  | Akses Penuh        | Akses Penuh        | Khusus Agregat KPI | Terkunci         |
| Monitoring Sertif    | Kelola Penuh + Del | Kelola Penuh (NoDel)| Read-Only          | Data Sendiri     |
| Data Pelatihan       | Kelola Penuh       | Kelola Penuh       | Read-Only          | Data Sendiri     |
| Riwayat & Arsip      | Baca & Unduh PDF   | Baca & Unduh PDF   | Baca & Unduh PDF   | Data Sendiri     |
| Data Pegawai         | Tambah / Edit      | Tambah / Edit      | Read-Only          | Data Sendiri     |
| Bulk Import Excel    | Akses Multi-File   | Akses Multi-File   | Ditolak (Hidden)   | Ditolak (Hidden) |
| Panel Notif Email    | Akses & Trigger    | Akses & Trigger    | Ditolak (Hidden)   | Ditolak (Hidden) |
| Kelola Kode Jabatan  | Akses Penuh        | Ditolak (403 Guard)| Ditolak (403 Guard)| Ditolak (403)    |
| Kelola User Role     | Akses Penuh        | Ditolak (403 Guard)| Ditolak (403 Guard)| Ditolak (403)    |
+----------------------+--------------------+--------------------+--------------------+------------------+
```

---

### 2.9 Desain UI/UX Corporate: Menolak 'AI Slop' Menuju Kerapian Korporat
Berdasarkan arahan desain sistem:
1. **Identitas Warna Korporat**: Menggunakan kombinasi warna resmi biru elektrik PLN (`#0078C1`), biru navy (`#0B223D`), dan putih bersih.
2. **Penghilangan 'AI Slop'**:
   * Menghilangkan gradasi berlebihan (*gradient overkill*) dan efek neon glow.
   * Menghilangkan ikon emoji kartun/slop; digantikan dengan **vektor SVG presisi garis 1.5px** dan **dot-indicator status**.
   * Menghilangkan kata-kata tidak baku atau informal.
3. **Sidebar Stay & Minimize (Collapsible)**:
   * Sidebar memiliki posisi *sticky fixed* sehingga tidak ikut bergulir saat tabel ribuan baris di-scroll.
   * Tombol ciutkan (*minimize toggle*) memungkinkan sidebar menciut menjadi mode ikon (lebar 72px) untuk memberikan ruang kerja maksimal saat meneliti tabel lebar.
4. **Dark Mode Kontras Tinggi**:
   * Mode Gelap dirancang dengan latar belakang *Deep Corporate Slate* (`#0F172A`) dan sidebar *Navy Tint* (`#111827`), mempertahankan keterbacaan teks tanpa membalikkan warna secara asal.

---

## BAB 3: PANDUAN OPERASIONAL LENGKAP PER FITUR

### 3.1 Panduan Login & Pergantian Akun
1. Buka aplikasi via peramban web pada alamat `http://localhost:8000` (atau berkas `Web_PLN NPS.html`).
2. Masukkan **NID Pegawai** dan **Password** Anda.
3. Untuk keperluan demonstrasi atau pengujian cepat, Anda dapat mengklik tombol pintas:
   * **Admin (Budi)**: Untuk hak akses penuh Super Admin.
   * **Staff (Sekar)**: Untuk pengujian operasional harian.
   * **Viewer (Pegawai)**: Untuk melihat sudut pandang teknisi umum.
4. Klik tombol **Masuk**.

---

### 3.2 Panduan Monitoring & Pembaruan Sertifikasi
1. Klik menu **Monitoring Sertifikasi** pada grup navigasi kiri.
2. Gunakan kolom **Pencarian** untuk menyaring berdasarkan nama pegawai atau NID.
3. Gunakan dropdown filter untuk menyaring status: `Aktif`, `Akan Expired`, atau `Expired`.
4. **Melakukan Perpanjangan Sertifikat**:
   * Pada baris sertifikat yang dituju, klik tombol ikon **Perpanjang** (panah putar hijau).
   * Dialog modal akan muncul menampilkan data sertifikat lama.
   * Masukkan tanggal terbit baru dan unggah berkas scan PDF sertifikat baru.
   * Klik **Simpan Perpanjangan**. Data baru akan aktif dan sertifikat lama otomatis pindah ke tab *Riwayat & Arsip*.
5. **Mengunduh PDF Sertifikat**:
   * Klik ikon berkas merah pada kolom aksi untuk mengunduh scan sertifikat asli.

---

### 3.3 Panduan Bulk Import Multi-File Excel
1. Masuk ke menu **Bulk Import Excel**.
2. (Opsional) Klik tombol **Download Format Template Excel Baku (.xlsx)** jika ingin memeriksa susunan kolom standar.
3. **Memilih Berkas**:
   * Tarik dan letakkan (*drag-and-drop*) hingga 5 berkas Excel sekaligus ke dalam kotak putus-putus biru.
   * Atau klik tombol telusuri, tahan tombol `Ctrl` pada keyboard komputer, dan pilih beberapa berkas spreadsheet.
4. Periksa **Antrian Berkas (File Queue)** untuk memastikan semua berkas telah terbaca.
5. Perhatikan kartu ringkasan:
   * Total Baris Terbaca.
   * Baris Valid Siap Masuk.
   * Baris Duplikat yang Di-skip (disertai daftar alasan dan nomor NID).
6. Tinjau pratinjau tabel, lalu klik tombol **Simpan & Terapkan ke Database**.

---

### 3.4 Panduan Pengiriman Pengingat Email & Audit Log
1. Masuk sebagai **Staff** atau **Admin**.
2. Buka menu **Panel Monitoring Email**.
3. Periksa statistik pengingat pada kartu KPI ringkasan.
4. Klik tombol **Jalankan Pengecekan & Trigger Email Sekarang**.
5. Sistem akan menjalankan pemindaian menyeluruh, memproses pengiriman lewat server SMTP Google/PLN, dan memunculkan laporan pop-up jumlah email yang berhasil dikirim.
6. Riwayat pengiriman akan langsung tercatat pada tabel **Log Riwayat Pengiriman Email** di bagian bawah.

---

### 3.5 Panduan Kelola Kode Jabatan (Khusus Super Admin)
1. Masuk sebagai akun berhak akses **Admin TDC**.
2. Buka menu **Kelola Master Kode Jabatan** di bawah seksi Pengaturan Sistem.
3. Untuk menambah kode jabatan:
   * Masukkan Kode Jabatan baku (contoh: `JBT-KIT-05`).
   * Masukkan Nama Formasi Jabatan (contoh: *Senior Operator Boiler PLTU*).
   * Masukkan Unit Kerja dan Standar Sertifikasi Kompetensi minimum.
   * Klik **Tambah Kode Jabatan**.
4. Standar ini akan langsung menjadi opsi pilihan baku pada formulir penambahan pegawai dan sertifikasi.

---

## BAB 4: DIAGRAM ALUR ARSITEKTUR & INTERAKSI SISTEM

### 4.1 Alur Transaksi Perpanjangan ACID (Zero Data Loss)
```mermaid
sequenceDiagram
    autonumber
    actor Staff as Staff TDC / Admin
    participant View as SertifikasiView (UI)
    participant Ctrl as SertifikasiController
    participant Model as Database (Sertifikasi & History)

    Staff->>View: Klik Ikon 'Perpanjang Sertifikasi'
    View->>Staff: Tampilkan Modal Perpanjangan + Data Periode Lama
    Staff->>View: Input Tgl Baru, No Reg Baru, & Upload PDF Baru
    View->>Ctrl: POST /api/sertifikasi/{id}/renew
    Note over Ctrl: Mulai Transaksi ACID
    Ctrl->>Model: INSERT INTO riwayat_sertifikasi (Salin Data Lama)
    Ctrl->>Model: UPDATE sertifikasi SET tgl_berlaku, no_sertifikat, perpanjangan_ke+1
    Model-->>Ctrl: Status Transaksi: COMMIT SUKSES
    Note over Ctrl: Commit Transaksi Selesai
    Ctrl-->>View: 200 OK (Data Terbarukan & Arsip Tersimpan)
    View-->>Staff: Tampilkan Notifikasi Sukses & Segarkan Tabel
```

### 4.2 Alur Ingestion Multi-File & Deduplikasi 4 Parameter
```mermaid
flowchart TD
    A["User Memilih Multi-File Excel (Drag & Drop / Ctrl-Click)"] --> B["File Queue Reader (Membaca Seluruh File)"]
    B --> C["Loop Baris per Baris Spreadsheet"]
    C --> D{"Apakah Baris Memenuhi 4 Param Unik di Batch Ini?"}
    D -- "Kembar di Batch" --> E["Tandai: Di-skip (Duplikat Antar Berkas)"]
    D -- "Unik di Batch" --> F{"Apakah Data Sudah Ada di Database?"}
    F -- "Sudah Ada di DB" --> G["Tandai: Di-skip (Data Sudah Tercatat)"]
    F -- "Belum Ada di DB" --> H["Tandai: Valid Siap Masuk"]
    E --> I["Render Pratinjau & KPI Ingestion Card"]
    G --> I
    H --> I
    I --> J["User Klik 'Simpan & Terapkan'"]
    J --> K["Commit ke Database Utama"]
```

---

## BAB 5: TANYA JAWAB KRITIS & PANDUAN PENGUASAAN MAHIR (PhD-LEVEL Q&A)

### Pertanyaan 1: *"Mengapa masa berlaku sertifikasi ada yang 3 tahun dan ada yang 5 tahun?"*
**Jawaban Arsitektural**:  
Perbedaan ini berakar pada regulasi penerbit sertifikasi:
* **Masa Berlaku 3 Tahun**: Mengikuti regulasi **Badan Nasional Sertifikasi Profesi (BNSP)** dan sertifikasi teknis operator umum ketenagalistrikan yang mensyaratkan evaluasi kompetensi personil setiap 36 bulan sekali untuk memastikan kebiasaan kerja tetap sesuai SOP keselamatan terbaru.
* **Masa Berlaku 5 Tahun**: Mengikuti regulasi ketat **Kementerian Tenaga Kerja (Kemenaker)** dan **DJK ESDM (SKTTK Madya/Utama)** untuk kualifikasi Penanggung Jawab Teknik (PJT) atau Ahli K3 Umum yang melibatkan siklus kompetensi strategis jangka panjang.

### Pertanyaan 2: *"Mengapa pada Dashboard Manajemen tabel detail tertutup di awal?"*
**Jawaban Arsitektural**:  
Prinsip desain kognitif eksekutif (**Executive Cognitive Load Optimization**). Dewan Direksi atau General Manager yang membuka dashboard membutuhkan waktu kurang dari 5 detik untuk memahami rasio kesehatan kepatuhan kompetensi perusahaan:
* Berapa persen yang hijau (aman)?
* Berapa yang kuning (peringatan)?
* Berapa yang merah (kritis)?

Jika tabel ribuan baris langsung terbentang di awal, perhatian eksekutif akan terdistraksi oleh baris data individual daripada gambaran makro kepatuhan. Tabel detail disediakan dengan toggle *Lihat Detail Data* jika manajemen memerlukan verifikasi mendalam.

### Pertanyaan 3: *"Bagaimana sistem menjamin pengiriman email tidak menimbulkan spam jika tombol trigger diklik berulang kali?"*
**Jawaban Arsitektural**:  
Melalui **Guard Table `log_notifikasi_email`**. Sebelum mengirim email, sistem memeriksa log:
```sql
SELECT id_notifikasi FROM log_notifikasi_email 
WHERE id_sertifikasi = :id 
  AND tipe_pengingat = :tipe 
  AND DATE(waktu_kirim) = CURRENT_DATE();
```
Jika record pengiriman untuk kategori dan sertifikat tersebut sudah tercatat hari ini, pengiriman otomatis di-skip (*bypassed*), kecuali parameter `force_resend=true` secara sadar dipicu oleh administrator untuk pengujian.

---

*Dokumen ini merupakan standar operasional dan referensi arsitektural resmi Sistem Monitoring Pelatihan & Sertifikasi PT PLN Nusantara Power Services.*
