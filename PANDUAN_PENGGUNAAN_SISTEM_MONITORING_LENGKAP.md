# BUKU PANDUAN LENGKAP & ARSITEKTUR SISTEM
# SISTEM INFORMASI MONITORING PELATIHAN & SERTIFIKASI PEGAWAI
## PT PLN Nusantara Power Services — Divisi Training & Development Center (TDC)

---

> [!IMPORTANT]
> **Identitas Proyek & Single Source of Truth (SSOT)**:
> * **Aplikasi**: Sistem Informasi Monitoring Pelatihan & Sertifikasi Pegawai (Unit Pembangkitan)
> * **Organisasi**: PT PLN Nusantara Power Services (PLN NPS) — Divisi TDC
> * **Lead Engineer**: Ahmad Dafa Salam (Dafa)
> * **Database Engineer**: Theo Kawalisa Pinem (Theo)
> * **Frontend & QA Engineer**: Muhammad Fawwaz Dhawi (Fawwaz)
> * **Mentor & Stakeholder**: Mas Risanto (Divisi TDC)
> * **Live URL (Vercel)**: `https://pln-nps-monitoring-tdc.vercel.app`
> * **GitHub Repository**: `https://github.com/DapppMC/pln-nps-monitoring-tdc` (Branch: `main`)

---

## DAFTAR ISI
1. [Bab 1: Latar Belakang & Urgensi Regulasi Ketenagalistrikan](#bab-1-latar-belakang--urgensi-regulasi-ketenagalistrikan)
2. [Bab 2: Arsitektur Sistem Penuh ($0-Budget Cloud Stack)](#bab-2-arsitektur-sistem-penuh-0-budget-cloud-stack)
3. [Bab 3: Matriks 4 Role Pengguna & Model Hak Akses (RBAC)](#bab-3-matriks-4-role-pengguna--model-hak-akses-rbac)
4. [Bab 4: Logika Bisnis & Fitur Unggulan Sistem](#bab-4-logika-bisnis--fitur-unggulan-sistem)
5. [Bab 5: Mekanisme Otomasi Notifikasi Email 24/7 (Cloud-to-Cloud)](#bab-5-mekanisme-otomasi-notifikasi-email-247-cloud-to-cloud)
6. [Bab 6: Panduan Operasional Langkah demi Langkah (SOP Penggunaan)](#bab-6-panduan-operasional-langkah-demi-langkah-sop-penggunaan)
7. [Bab 7: Tanya Jawab Kritis Presentasi Evaluasi (Q&A Defense Guide)](#bab-7-tanya-jawab-kritis-presentasi-evaluasi-qa-defense-guide)

---

## BAB 1: LATAR BELAKANG & URGENSI REGULASI KETENAGALISTRIKAN

### 1.1 Masalah Riil Operasional Pembangkit
Sebelum sistem ini dibuat, pengelolaan sertifikasi kompetensi ribuan teknisi pembangkit di PT PLN Nusantara Power Services dilakukan melalui spreadsheet Excel yang terpisah (*data silo*). Kondisi ini menimbulkan sejumlah risiko operasional berat:
1. **Sertifikat Kedaluwarsa Tanpa Terdeteksi**: Teknisi turbin atau operator generator bertugas di lapangan dengan lisensi yang sudah habis masa berlakunya.
2. **Keterlambatan Penganggaran Diklat**: Divisi Perencanaan TDC baru mengetahui sertifikasi kedaluwarsa setelah masa berlakunya habis, sehingga proses sertifikasi ulang terlambat berbulan-bulan.
3. **Data Tertimpa & Kehilangan Jejak Audit**: Saat memperpanjang sertifikat, staf sering menimpa baris Excel lama, sehingga riwayat sertifikasi terdahulu hilang saat ada audit kepatuhan.
4. **Data Ganda (Duplikasi)**: Penggabungan file Excel antar unit sering memasukkan data kembar berulang kali.

### 1.2 Regulasi Kritis Ketenagalistrikan
Berdasarkan **Undang-Undang No. 30 Tahun 2009 tentang Ketenagalistrikan** dan regulasi Kementerian ESDM/DJK:
* Setiap personil teknik yang mengoperasikan atau memelihara instalasi pembangkit **wajib memiliki Sertifikat Kompetensi Tenaga Teknik Ketenagalistrikan (SKTTK)** yang aktif.
* Pembangkit yang dioperasikan oleh personil tanpa sertifikasi sah terancam **pencabutan Sertifikat Laik Operasi (SLO)** dan pembatalan klaim asuransi industri jika terjadi kerusakan mesin (*machinery breakdown*).

Sistem ini hadir sebagai **Garis Pertahanan Kepatuhan (*Compliance Defense Line*)** otomatis yang menjamin zero-expired certificate di seluruh unit pembangkit.

---

## BAB 2: ARSITEKTUR SISTEM PENUH ($0-BUDGET CLOUD STACK)

Sistem dibangun menggunakan arsitektur **Model-View-Controller (MVC) Terpadu** yang dihosting secara serverless di cloud dengan biaya infrastruktur **$0 (Free-Tier Enterprise)**:

```mermaid
flowchart TD
    subgraph Klien["Perangkat Klien (PC / Laptop / HP)"]
        UI["Web Browser (SPA Responsive)<br>Tailwind + Chart.js + Mermaid.js"]
    end

    subgraph GitHub["GitHub Cloud (24/7 Scheduler)"]
        GHA["GitHub Actions Cron<br>(daily_email_cron.yml)<br>07:30 WIB / 00:30 UTC"]
    end

    subgraph Vercel["Vercel Cloud Serverless"]
        Router["main.py (FastAPI Router & CORS)"]
        AuthController["AuthController (RBAC 4 Aktor)"]
        SertifikasiController["SertifikasiController (3/5 Thn & ACID)"]
        EmailController["EmailNotificationController (Scan & Trigger)"]
        DBViewerController["DatabaseViewerController (Explorer & ERD)"]
    end

    subgraph DataStore["Penyimpanan & Layanan Eksternal"]
        NeonDB[("Neon PostgreSQL Cloud<br>(Primary Cloud DB + SSL)")]
        SQLiteLocal[("SQLite Local DB<br>(Offline Fallback)")]
        GmailSMTP["Google Workspace / Gmail SMTP<br>(smtp.gmail.com:587 TLS)"]
    end

    UI -->|"HTTP REST API (JSON / FormData)"| Router
    GHA -->|"HTTP GET /api/notifications/email/cron-daily"| Router
    Router --> AuthController
    Router --> SertifikasiController
    Router --> EmailController
    Router --> DBViewerController

    AuthController --> NeonDB
    SertifikasiController --> NeonDB
    DBViewerController --> NeonDB
    NeonDB -.->|"Fallback if Offline"| SQLiteLocal
    EmailController --> GmailSMTP
    GmailSMTP -->|"Pengiriman Email H-60, H-30, H-7 + CC"| Klien
```

### Rincian Komponen Arsitektur:
1. **Frontend (View Layer)**:
   * Menggunakan arsitektur Single Page Application (SPA) responsif tanpa framework berat yang memperlambat render.
   * Palet visual Korporat: *Dark Charcoal* (`#0F172A`) dan *Navy Blue* (`#005682`) resmi PLN NPS.
   * *Locked Viewport Sidebar*: Navigasi menu terkunci vertikal dengan tombol minimize fleksibel.
   * Visualisasi Data: Chart.js untuk Donut & Bar chart rasio kepatuhan.
   * Mermaid.js v10: Untuk merender Entity Relationship Diagram (ERD) interaktif di Database Explorer.
2. **Backend (Controller Layer)**:
   * Dibangun di atas **FastAPI (Python 3.13)** dengan kecepatan eksekusi asinkron tinggi.
   * Mengikuti pola MVC murni: Pemisahan tegas antara routing controller, model entitas database, dan view template/payload.
   * Validasi skema input data ketat menggunakan library Pydantic.
3. **Database (Model Layer)**:
   * **Primary Cloud**: **Neon PostgreSQL** (serverless Postgres di cloud dengan pooling koneksi terenkripsi SSL).
   * **Local Fallback**: **SQLite ACID** lokal jika server tidak memiliki koneksi internet, memastikan sistem tetap dapat berjalan saat demonstrasi offline.
4. **Cloud Scheduler**:
   * **GitHub Actions Workflow** yang berjalan 24/7 di server GitHub untuk memicu pemeriksaan notifikasi email setiap hari pukul **07:30 WIB**.
5. **Email Notification Relay**:
   * Menghubungkan engine FastAPI dengan **Gmail SMTP Relay** (`smtp.gmail.com:587 TLS`) menggunakan *App Password* terenkripsi untuk mengirim email berformat HTML formal korporat.

---

## BAB 3: MATRIKS 4 ROLE PENGGUNA & MODEL HAK AKSES (RBAC)

Sistem menerapkan prinsip keamanan **Role-Based Access Control (RBAC)** dan asas *Least Privilege*:

| Fitur / Modul Menu | Admin (Superuser) | Staff (Operator TDC) | Manajemen (Executive) | Pegawai / Viewer (Individual) |
| :--- | :---: | :---: | :---: | :---: |
| **Ringkasan Eksekutif (Dashboard)** | Ya (Penuh) | Ya (Penuh) | Ya (Fokus Chart Utama) | Ya (Data Pribadi Saja) |
| **Kelola Master Kode Jabatan** | **Ya (Satu-satunya)** | Ditolak (403 Forbidden) | Ditolak (403 Forbidden) | Ditolak (403 Forbidden) |
| **Kelola Direktori Pegawai** | Ya (Penuh) | Ya (Penuh) | Read-Only | Profil Pribadi Saja |
| **Input Sertifikasi 3/5 Tahun** | Ya | Ya | Read-Only | Ditolak (403 Forbidden) |
| **Perpanjangan Sertifikat (ACID)** | Ya | Ya | Read-Only | Ditolak (403 Forbidden) |
| **Bulk Import Excel (Multi-File)** | Ya | Ya | Ditolak (403 Forbidden) | Ditolak (403 Forbidden) |
| **Riwayat Arsip Sertifikasi Lama** | Ya | Ya | Ya (Audit Trail) | Riwayat Sendiri |
| **Kirim Reminder Email Manual** | Ya | Ya | Ditolak (403 Forbidden) | Ditolak (403 Forbidden) |
| **Database Explorer (ERD & Data)** | Ya | Ya | Ya (Monitoring) | Ditolak (403 Forbidden) |
| **Ekspor Laporan Rekap Excel** | Ya | Ya | Ya | Ditolak (403 Forbidden) |

> [!NOTE]
> **Mengapa Kode Jabatan Hanya Boleh Diubah oleh Admin?**  
> Standar kode jabatan (misal `JBT-KIT-01` untuk Pemeliharaan Turbin Uap) merupakan standar nomenklatur korporat PLN Grup yang terintegrasi dengan SAP / ERP SDM. Jika Staf diizinkan mengubah atau membuat kode jabatan sembarangan, standardisasi data akan rusak.

---

## BAB 4: LOGIKA BISNIS & FITUR UNGGULAN SISTEM

### 4.1 Kalkulasi Masa Berlaku Otomatis (3 Tahun vs 5 Tahun)
Sistem secara otomatis menghitung tanggal kedaluwarsa tanpa perlu input manual:
* **Masa Berlaku 3 Tahun**: Diberlakukan untuk sertifikasi teknis operasional lapangan berisiko tinggi (Operator Turbin Uap, Operator Generator, K3 Kelistrikan).
* **Masa Berlaku 5 Tahun**: Diberlakukan untuk sertifikasi keahlian manajerial, auditor ISO, dan sertifikat kompetensi penanggung jawab teknik.
* **Pelatihan Non-Expired**: Untuk seminar, workshop kepemimpinan, atau pelatihan internal non-lisensi, sistem menyimpannya sebagai `is_non_expired = 1` dengan status permanen `NON-EXPIRED`, sehingga tidak memicu alarm palsu.

$$\text{Tanggal Expired} = \text{Tanggal Terbit} + \text{Masa Berlaku (Tahun)}$$
$$\text{Sisa Hari } (\Delta t) = \text{Tanggal Expired} - \text{Tanggal Hari Ini}$$

* **Status Kepatuhan**:
  * $\Delta t > 60 \text{ Hari} \implies \text{AKTIF (Hijau)}$
  * $0 \le \Delta t \le 60 \text{ Hari} \implies \text{WARNING (Kuning / Oranye)}$
  * $\Delta t < 0 \text{ Hari} \implies \text{EXPIRED (Merah Merona)}$

---

### 4.2 Transaksi ACID Perpanjangan Sertifikat (Anti-Overwrite Policy)
Salah satu kelemahan fatal pada sistem spreadsheet adalah penimpaan (*overwrite*) sertifikat lama ketika sertifikat baru terbit. Pada sistem ini, diterapkan prinsip **ACID History Archival**:

```mermaid
sequenceDiagram
    autonumber
    actor Staf as Staf Operator TDC
    participant C as SertifikasiController
    participant S as Tabel sertifikasi (Utama)
    participant R as Tabel riwayat_sertifikasi (Arsip)

    Staf->>C: Input Perpanjangan (Nomor Baru, Tanggal Baru, File PDF Baru)
    Note over C: Mulai Transaksi Database (BEGIN TRANSACTION)
    C->>S: Baca data sertifikasi saat ini (Nomor Lama, Tgl Terbit Lama, Path PDF Lama)
    C->>R: INSERT salinan data lama ke tabel riwayat_sertifikasi (Arsip Abadi)
    C->>S: UPDATE tabel utama dengan nomor baru, expired baru, status AKTIF
    Note over C: Selesai Transaksi (COMMIT)
    C-->>Staf: Berhasil Diperpanjang & Riwayat Lama Tersimpan Utuh!
```

Hasilnya:
1. Rekam jejak kompetensi pegawai sejak awal bekerja tidak pernah hilang.
2. Lolos audit ketenagalistrikan dan ISO 9001/ISO 27001 karena seluruh riwayat nomor sertifikat terdahulu dapat dibuktikan.

---

### 4.3 Algoritma Bulk Import Excel dengan Deduplikasi 4 Parameter
Saat mengimpor ribuan data lama dari file Excel, sering terjadi data kembar. Sistem menerapkan formula **Deduplikasi 4 Parameter**:

$$\text{Kunci Identifikasi Unik} = (\text{NID Pegawai}, \text{Kode Sertifikasi}, \text{Tanggal Terbit}, \text{Nomor Sertifikat})$$

Jika sistem menemukan baris Excel yang memiliki ke-4 parameter ini sama persis dengan yang sudah tercatat di database, baris tersebut **otomatis dilewati (*skipped*)**, dan sistem melaporkan jumlah data yang di-skip secara transparan kepada pengguna.

---

### 4.4 Standarisasi Nama File PDF (`FileIngestService`)
Setiap berkas PDF sertifikat yang diunggah secara otomatis dinamai ulang mengikuti konvensi baku:
$$\text{storage/sertifikat/}\{\text{NID}\}\_\{\text{NamaPegawaiTanpaSpasi}\}\_\{\text{KodeSertifikasi}\}\_\{\text{TahunTerbit}\}\text{.pdf}$$
*Contoh*: `storage/sertifikat/9510004D_Budi_Santoso_SKT-KIT-01_2023.pdf`

Fungsi ini juga menjadi *hook* siap pakai untuk script OCR/Auto-slicer pemotong lembar PDF sertifikat massal.

---

### 4.5 Database Explorer (Arsitektur Relasional Enterprise)
Fitur penjelajah database dengan diagram relasional interaktif:
* Menampilkan relasi 6 tabel ternormalisasi (*3rd Normal Form*): `jabatan`, `pegawai`, `sertifikasi`, `riwayat_sertifikasi`, `log_notifikasi_email`, dan `users`.
* ERD diagram berbasis sintaks standar Mermaid v10.
* Preset kueri SQL cepat untuk memeriksa sertifikat kritis dan statistik unit.

---

## BAB 5: MEKANISME OTOMASI NOTIFIKASI EMAIL 24/7 (CLOUD-TO-CLOUD)

Sistem notifikasi pengingat email didesain sepenuhnya otonom tanpa bergantung pada laptop pengembang:

```mermaid
sequenceDiagram
    autonumber
    participant GH as GitHub Cloud Scheduler<br>(daily_email_cron.yml)
    participant VC as Vercel Serverless Function<br>(api/notifications/email/cron-daily)
    participant DB as Neon PostgreSQL Cloud
    participant SMTP as Google Gmail SMTP Relay
    participant Pegawai as Kotak Masuk Pegawai
    participant TimTDC as CC: Tim Perencanaan TDC

    Note over GH: Pukul 07:30 WIB (00:30 UTC) Setiap Hari
    GH->>VC: HTTP GET /api/notifications/email/cron-daily?force_resend=true
    VC->>DB: Scan tabel sertifikasi (Cari sisa hari <= 60, <= 30, <= 7, EXPIRED)
    DB-->>VC: Kembalikan daftar sertifikat yang perlu diingatkan
    VC->>SMTP: Buka sesi TLS & kirim email HTML resmi
    SMTP-->>Pegawai: Email Peringatan Masuk ke Inbox Pegawai
    SMTP-->>TimTDC: Tembusan Otomatis (CC) Masuk ke Tim Perencanaan
    VC->>DB: Catat bukti kirim ke log_notifikasi_email
    VC-->>GH: HTTP 200 OK (5 Sent, 0 Error)
    Note over GH: Workflow Selesai (Completed Success)
```

### Mengapa CC ke Tim Perencanaan TDC Sangat Krusial?
Notifikasi tidak hanya dikirimkan kepada pegawai pemilik sertifikat, melainkan **wajib ditembuskan (CC) ke `perencanaan.tdc@plnnusantarapower.co.id`**.
* **Alasan Bisnis**: Pegawai di unit pembangkit seringkali sibuk dengan operasional lapangan dan mungkin melewatkan email peringatan. Dengan adanya tembusan ini, Tim Perencanaan TDC dapat:
  1. Langsung mengajukan alokasi anggaran (RAB) perpanjangan sertifikasi ke bagian keuangan.
  2. Menghubungi atasan langsung teknisi terkait untuk menjadwalkan diklat perpanjangan sebelum masa berlakunya habis.

---

## BAB 6: PANDUAN OPERASIONAL LANGKAH DEMI LANGKAH (SOP PENGGUNAAN)

### 6.1 Beralih Peran (Role Switcher untuk Pengujian & Demo)
1. Buka website di browser: `https://pln-nps-monitoring-tdc.vercel.app`.
2. Di pojok kanan atas layar atau di header sidebar, temukan menu dropdown **Peran Aktif / Role Selector**.
3. Pilih role yang ingin diuji:
   * **Admin TDC**: Membuka seluruh menu termasuk *Kelola Kode Jabatan*.
   * **Staff Operator**: Membuka operasional harian (Pegawai, Sertifikasi, Import, Export).
   * **Manajemen**: Membuka tampilan ringkasan eksekutif dengan tabel detail tersembunyi.
   * **Pegawai / Viewer**: Membuka portal mandiri berisi sertifikat NID yang sedang login.

---

### 6.2 Menambahkan Pegawai Baru
1. Masuk sebagai **Admin** atau **Staff**.
2. Klik menu **Direktori Pegawai** di sidebar kiri.
3. Klik tombol biru **+ Tambah Pegawai**.
4. Isi data:
   * **NID**: Nomor Induk Dinas (contoh: `9924005E`).
   * **Nama Lengkap**: Nama pegawai beserta gelar.
   * **Kode Jabatan**: Pilih dari dropdown standar jabatan PLN NPS.
   * **Unit Penempatan**: Misal `UP Gresik`, `UP Paiton`, atau `Kantor Pusat Surabaya`.
   * **Email Korporat**: Wajib diisi dengan email aktif (`nama@plnnusantarapower.co.id` atau Gmail pengujian).
5. Klik **Simpan Pegawai**. Data pegawai langsung aktif.

---

### 6.3 Menambahkan Sertifikasi Baru (Auto-Calculate Expired)
1. Masuk sebagai **Admin** atau **Staff**.
2. Klik menu **Sertifikasi Pegawai** di sidebar.
3. Klik tombol **+ Input Sertifikasi Baru**.
4. Pilih **Nama Pegawai** dari daftar.
5. Pilih **Jenis Sertifikasi** (misal: *Pemeliharaan Turbin Uap Level 3*).
6. Tentukan **Masa Berlaku**: Pilih `3 Tahun` atau `5 Tahun` (atau centang *Pelatihan Biasa / Non-Expired*).
7. Masukkan **Tanggal Terbit**: Sistem secara otomatis akan menghitung dan mengisi **Tanggal Expired** di layar tanpa Anda perlu menghitung kalender.
8. Unggah berkas sertifikat dalam format **PDF** (Maksimal 10 MB).
9. Klik **Simpan Sertifikat**. File PDF akan otomatis distandarisasi namanya dan status sertifikat langsung terklasifikasi (`AKTIF` / `WARNING` / `EXPIRED`).

---

### 6.4 Memperpanjang Sertifikat yang Mendekati Expired (Uji ACID History)
1. Pada tabel Sertifikasi, cari sertifikat yang berstatus `WARNING` atau `EXPIRED`.
2. Klik tombol **Perpanjang** di kolom Aksi.
3. Masukkan **Nomor Sertifikat Baru**, **Tanggal Terbit Baru**, dan unggah **File PDF Baru**.
4. Klik **Konfirmasi Perpanjangan**.
5. **Verifikasi Bukti ACID**:
   * Lihat tabel Sertifikasi: Sertifikat pegawai tersebut sekarang berstatus `AKTIF` dengan tanggal kedaluwarsa baru.
   * Buka menu **Riwayat Sertifikasi (History)**: Anda akan melihat nomor sertifikat lama dan tanggal lama tersimpan utuh sebagai arsip audit trail!

---

### 6.5 Mengimpor Data Massal dari Excel (Bulk Import Multi-File)
1. Klik menu **Bulk Import Excel** di sidebar.
2. Anda dapat menyeret (*drag-and-drop*) satu atau beberapa file Excel `.xlsx` sekaligus ke area unggah.
3. Klik tombol **Mulai Pemrosesan Data Massal**.
4. Sistem akan memvalidasi data dan menjalankan formula **Deduplikasi 4 Parameter**.
5. Kotak notifikasi akan menampilkan rekapitulasi: *“Import Selesai: X data berhasil dimasukkan, Y data kembar dilewati (skipped).”*

---

### 6.6 Memantau Riwayat Log Email & Uji Trigger Manual
1. Klik menu **Notifikasi Email** di sidebar.
2. Anda akan melihat ringkasan status Early Warning System:
   * Berapa email H-60, H-30, H-7, dan EXPIRED yang terdeteksi.
   * Tabel riwayat pengiriman (*log_notifikasi_email*) lengkap dengan tanggal, jam, status `SENT`, dan alamat tujuan serta tembusan CC.
3. **Tombol Pengujian Manual**:
   * Klik tombol **Kirim Uji Coba Pengingat Sekarang**.
   * Server cloud akan memindai database dan mengeksekusi pengiriman email saat itu juga.

---

## BAB 7: TANYA JAWAB KRITIS PRESENTASI EVALUASI (Q&A DEFENSE GUIDE)

Berikut adalah ringkasan panduan menjawab pertanyaan evaluasi teknis dari penguji (Mas Risanto / Tim Penguji):

#### Q1: "Apakah sistem ini tetap mengirim email jika laptop Anda mati atau ditinggal bepergian?"
> **Jawaban Tegas**:  
> *"Tentu saja, Mas. Sistem ini tidak berjalan di laptop lokal. Kami telah memasang Cloud Scheduler menggunakan GitHub Actions yang terhubung dengan Vercel Serverless. Setiap hari pukul 07:30 WIB, server GitHub di cloud otomatis aktif, menembak endpoint backend Vercel, dan mengirim email langsung melalui Google SMTP Relay ke pegawai dan CC ke Tim Perencanaan TDC. Laptop pengembang dalam keadaan mati 100% tidak mempengaruhi sistem."*

#### Q2: "Mengapa Anda memisahkan data Pelatihan biasa dengan Sertifikasi Kompetensi?"
> **Jawaban Tegas**:  
> *"Karena secara regulasi ketenagalistrikan (DJK ESDM), sertifikasi kompetensi memiliki status hukum mengikat dan berbatas waktu (3 atau 5 tahun). Jika sertifikasi habis, personil dilarang mengoperasikan pembangkit. Sementara pelatihan internal (seminar, workshop) bersifat pengembangan wawasan dan tidak memiliki masa kedaluwarsa (Non-Expired). Jika keduanya dicampur, sistem Early Warning akan dibanjiri alarm palsu untuk hal-hal yang sebenarnya tidak berisiko terhadap kepatuhan pembangkit."*

#### Q3: "Bagaimana sistem menjamin tidak terjadi spam email berulang kali ke pegawai dalam sehari?"
> **Jawaban Tegas**:  
> *"Sistem memiliki mekanisme Idempotency pada tabel `log_notifikasi_email`. Setiap kali email berhasil dikirim (`SENT`), sistem mencatat stempel waktu pengiriman. Sebelum email dikirim, sistem mengecek apakah jenis notifikasi tersebut untuk ID sertifikasi terkait sudah pernah dikirim pada hari ini. Jika sudah, sistem otomatis melewatinya (skip), sehingga pegawai tidak menerima spam yang mengganggu."*

#### Q4: "Apa yang terjadi pada sertifikat lama saat dilakukan perpanjangan?"
> **Jawaban Tegas**:  
> *"Sistem kami menganut prinsip ACID Transaction Preservation. Sertifikat lama sama sekali tidak ditimpa atau dihapus. Begitu tombol perpanjang dikonfirmasi, data sertifikat lama beserta nomor dan berkas PDF lamanya otomatis disalin ke tabel `riwayat_sertifikasi` sebagai arsip audit trail, barulah sertifikat utama diperbarui. Dengan demikian, rekam jejak kepatuhan pegawai sejak tahun-tahun sebelumnya tetap dapat diaudit oleh PLN Grup maupun auditor eksternal."*

---

> [!TIP]
> **Rekomendasi Tindak Lanjut**:  
> Panduan ini dapat dicetak (*Print to PDF*) atau dibuka langsung sebagai materi acuan utama saat presentasi evaluasi sprint. Seluruh komponen sistem telah terintegrasi penuh dan berstatus **Production Ready**.
