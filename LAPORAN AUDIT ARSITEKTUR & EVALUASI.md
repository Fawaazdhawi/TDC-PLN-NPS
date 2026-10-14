# 🏛️ LAPORAN AUDIT ARSITEKTUR & EVALUASI TEKNIS EKSEKUTIF (DOSSIER V2)

## Sistem Informasi Terpadu Monitoring Sertifikasi & Pelatihan Pegawai

**Entitas:** PT PLN Nusantara Power Services (PLN NPS) — Divisi Training & Development Center (TDC)

**Tim Engineering Terkredit:** Ahmad Dafa Salam (*Lead Backend & Notification Specialist*), Theo Kawalisa Pinem (*Database Engineer*), Muhammad Fawwaz Dhawi (*Frontend UI/UX & QA*)

**Disusun Oleh:** *External Principal Enterprise Software Architect, CISO & Senior Product Strategist*

**Status Audit:** *Post-Refactoring & Zero-Card Production Hardening Review*

---

## 1. Kartu Skor Arsitektur Terkini (*Updated Architecture Scorecard*)

Berdasarkan peninjauan menyeluruh terhadap dokumen spesifikasi arsitektur Dossier V2, implementasi kode antarmuka `index.html`, dan pengendali backend `sertifikasi_controller.py`, sistem telah mengalami lompatan kematangan rekayasa perangkat lunak yang signifikan dengan tetap mempertahankan batasan biaya operasional **$0-Budget Murni tanpa kartu kredit/debit**.

### 1.1. Matriks Evaluasi 5 Pilar Arsitektur (Skala 1–100)

| Pilar Arsitektur | Skor Awal (V1) | Skor Terkini (V2) | Delta | Evaluasi Postur Sistem Saat Ini |
| --- | --- | --- | --- | --- |
| **1. Keandalan & Pemulihan Bencana (*Reliability & DR*)** | 62 / 100 | **91 / 100** | `+29` | Mengatasi titik kegagalan tunggal (*single point of failure*) pada kuota PITR Neon melalui otomasi *nightly snapshot* GitHub Actions (`pg_dump` + `gzip -9`) pukul 23:30 WIB dengan retensi 30 hari, serta pemindaian harian otomatis via Vercel Cron pukul 07:30 WIB.

 |
| **2. Skalabilitas & Kinerja (*Scalability & Performance*)** | 58 / 100 | **90 / 100** | `+32` | Mengeliminasi risiko *error* `413 Payload Too Large` pada batas 4.5 MB Vercel Serverless dengan memindahkan beban komputasi kompresi PDF ke sisi peramban (*client-side*) menggunakan `pdf.js` dan `jsPDF` hingga ukuran berkas turun ke kisaran 150 KB–250 KB.

 |
| **3. Keamanan & Hak Akses (*Security & Governance*)** | 68 / 100 | **82 / 100** | `+14` | Backend telah menerapkan *Role-Based Access Control* (RBAC) 4 peran (`admin`, `staff`, `manajemen`, `viewer`), enkripsi Bcrypt, JWT, dan isolasi data *viewer*, namun masih memerlukan penertiban *header* otorisasi pada beberapa panggilan `fetch` di sisi klien dan penyembunyian *role switcher* demo sebelum naik ke produksi penuh.

 |
| **4. Pengalaman Pengguna (*User Experience / UX*)** | 72 / 100 | **94 / 100** | `+22` | Peningkatan drastis melalui fitur *Quick-Look In-Browser Preview Modal* berbasis `<iframe>`, telemetri kompresi waktu nyata, *Dark/Light Mode* korporat, *Matriks Kesiapan Unit Kerja (SLO Risk Radar)*, dan *Smart Dual-Mode Multi-Sheet Excel Export*.

 |
| **5. Efisiensi Biaya (*Cost Efficiency*)** | 95 / 100 | **99 / 100** | `+4` | Memanfaatkan 100% lapisan gratis (*Zero-Card*): Vercel Serverless, Neon PostgreSQL 18 (Singapore PgBouncer), GitHub Private Vault / Supabase Storage 1 GB (mampu menampung 4.000–5.500+ sertifikat pasca-kompresi), dan Gmail SMTP TLS tanpa ketergantungan pustaka pihak ketiga berbayar.

 |
| **SKOR RATA-RATA KESELURUHAN** | **71.0 / 100** | **91.2 / 100** | **`+20.2`** | **Status: *Enterprise-Ready dengan Catatan Hardening Minor Pra-Audit STI*** |

---

## 2. Review Kritis Kualitas Implementasi (*Deep Technical Code & Architecture Critique*)

Berdasarkan bedah kode baris demi baris pada `index.html`, `sertifikasi_controller.py`, dan topologi Dossier V2, berikut adalah analisis mendalam atas empat komponen inti beserta temuan *edge-case*, *race condition*, dan *corner case* yang perlu diantisipasi oleh tim engineering:

### 2.1. Bedah Mesin Kompresi PDF Sisi Klien (`pdf.js` + `jsPDF`)

Implementasi fungsi `compressPdfClientSide()` di dalam `index.html` sudah sangat cerdas karena memuat pustaka `pdf.min.js` (v3.11.174) dan `jspdf.umd.min.js` (v2.5.1) secara *lazy-loading* melalui `ensurePdfCompressionLibs()` dan menerapkan aturan *bypass* untuk berkas PDF vektor `<= 250 KB` (`THRESHOLD_BYTES = 250 * 1024`). Namun, terdapat **5 *corner case* teknis** yang teridentifikasi langsung pada kode `index.html`:

1. **Celah Kompresi Terlewat pada Modal Input Baru & Perpanjangan (*Bypassed Compression Flow*)**:
* Saat ini, fungsi `compressPdfClientSide()` hanya dipanggil di dalam `handleStagedScanFile()` yang terhubung ke modal **Edit / Ganti Scan** (`#fEditScanFile`).


* Sebaliknya, fungsi `saveManual()` (menggunakan `#fPdfFile`) dan `savePerpanjangan()` (menggunakan `#fPerpanjangFile`) mengambil berkas mentah langsung dari `fileEl.files[0]` tanpa melewati `compressPdfClientSide()`.


* **Solusi**: Hubungkan peristiwa `onchange` pada `#fPdfFile` dan `#fPerpanjangFile` ke fungsi `compressPdfClientSide()` agar setiap pintu masuk berkas PDF terjamin berukuran `<= 250 KB`.


2. **Distorsi Rasio Aspek pada Konversi Foto Kamera Berorientasi *Portrait***:
* Untuk dokumen PDF multi-halaman dengan orientasi campuran (*portrait-landscape*), kode Anda di `compressPdfClientSide()` sebenarnya **sudah menangani orientasi campuran dengan baik** karena menghitung dimensi kanvas per halaman (`const isLandscape = canvas.width >= canvas.height`) dan memanggil `outPdf.addPage([widthMm, heightMm], orientation)` secara dinamis.


* Namun, pada blok konversi gambar kamera (`if (inputFile.type.startsWith('image/'))`), kode memaksa orientasi menjadi *landscape* (`new jsPDF({ orientation: 'landscape', unit: 'mm', format: 'a4', compress: true })`) dan merentangkan gambar ke ukuran penuh `297 x 210 mm` (`pdf.addImage(imgDataUrl, 'JPEG', 0, 0, 297, 210, undefined, 'FAST')`). Jika staf memotret sertifikat berorientasi vertikal (*portrait*) menggunakan HP, gambar sertifikat akan tampak gepeng/melebar.


* **Solusi**: Deteksi lebar dan tinggi gambar asli pada `_compressImageFileToJpeg()`, tentukan orientasi `portrait` atau `landscape` secara dinamis, dan gunakan perhitungan *bounding-box centering* agar rasio aspek gambar tetap proporsional.


3. **Pemotongan Halaman Tanpa Peringatan (*Silent Truncation > 5 Pages*)**:
* Baris `const maxPagesToProcess = Math.min(numPages, 5);` membatasi pemrosesan maksimal 5 halaman per sertifikat. Jika terdapat dokumen sertifikat + lampiran daftar unit kompetensi BNSP yang berjumlah 6 halaman, halaman ke-6 akan hilang tanpa peringatan di kotak `#compressionTelemetryBox`.


* **Solusi**: Tampilkan peringatan kuning pada `#compressionTelemetryBox` apabila `numPages > 5` agar pengguna mengetahui bahwa hanya 5 halaman pertama yang dirasterisasi.


4. **Kompatibilitas Filter Kanvas & Kebocoran Memori (*Memory / ObjectURL Leak*) pada Perangkat Lawas**:
* Properti `ctx.filter = 'contrast(1.04)';` efektif mempertajam stempel basah di Chrome/Edge/Firefox modern, tetapi tidak didukung penuh pada mesin WebKit Safari versi lama (iOS/macOS lawas) di mana properti tersebut akan diabaikan secara diam-diam.


* Di dalam `_compressImageFileToJpeg()`, pemanggilan `img.src = URL.createObjectURL(file);` tidak diikuti oleh `URL.revokeObjectURL(img.src)` setelah `img.onload` selesai. Hal serupa terjadi pada `openPdfPreviewModal()` yang membuat `URL.createObjectURL(item.file_blob)` setiap kali modal dibuka. Pada perangkat RAM rendah (4 GB), pembukaan puluhan pratinjau beruntun dapat menahan memori *Blob* di browser.


* **Solusi**: Tambahkan `URL.revokeObjectURL(...)` di dalam blok `img.onload` dan saat `closeModal()` dijalankan.



### 2.2. Bedah Skema Cadangan Harian GitHub Actions (`db-backups`)

Strategi pencadangan otomatis setiap pukul **23:30 WIB** menggunakan `pg_dump "$DATABASE_URL" --clean --if-exists --no-owner --no-privileges | gzip -9` yang disimpan ke *branch* `db-backups` dan *GitHub Actions Artifact* selama 30 hari sudah memberikan postur *Recovery Point Objective* (RPO) 24 jam dan *Recovery Time Objective* (RTO) < 15 menit dengan biaya $0. Namun, terdapat **2 celah arsitektural Git & koneksi Serverless** yang wajib disempurnakan:

1. **Masalah Pembengkakan Riwayat Git (*Git `.git/objects` Bloat*)**:
* Perintah `find snapshots/ -name "*.sql.gz" -mtime +30 -delete` hanya menghapus berkas dari *working tree* pada komit terbaru, tetapi **tidak menghapus biner `.sql.gz` lama dari riwayat komit Git (`git log`)**. Dalam waktu 1–2 tahun, ukuran folder `.git` pada branch `db-backups` akan terus membengkak ratusan megabita meskipun di direktori `snapshots/` hanya terlihat 30 berkas.


* **Teknik *Branch Pruning* yang Lebih Baik**: Gunakan strategi **Orphan Branch Rebuild (`git checkout --orphan temp-backups`)** setiap kali menjalankan *workflow* harian, atau gunakan `git commit --amend` / *force-push* pada *branch* `db-backups` setelah perintah `find ... -delete` dijalankan. Dengan demikian, *branch* `db-backups` selalu hanya memiliki **1 komit tunggal** yang memuat tepat 30 berkas `.sql.gz` terakhir tanpa menumpuk riwayat objek biner masa lalu.


2. **Koneksi `pg_dump` terhadap *PgBouncer Pooler* & *Cold Start* Neon**:
* Arsitektur Anda menggunakan Neon Serverless PostgreSQL di `ap-southeast-1` dengan PgBouncer. Perlu dipastikan bahwa variabel `DATABASE_URL` yang dipakai oleh `pg_dump` di GitHub Actions menggunakan **Direct Connection String** (bukan *pooled connection string* `-pooler` dalam mode *transaction pooling*), serta menyertakan parameter `sslmode=require&connect_timeout=30` untuk mengantisipasi jeda *cold-start wake-up* (1–3 detik) saat *compute* Neon sedang dalam kondisi *scale-to-zero* pada pukul 23:30 WIB.





### 2.3. Bedah Layanan Dual Cloud Storage ($0 Zero-Card) & Validasi Backend

Layanan penyimpanan PDF (`services/pdf_storage_service.py`) dan endpoint `/api/sertifikasi/{id_sertifikasi}/upload-pdf` di `sertifikasi_controller.py` memiliki beberapa risiko *race condition* dan keamanan yang perlu diperkuat:

1. **Potensi *Race Condition* (HTTP `409 Conflict`) pada GitHub Contents API (`pdf-vault`)**:
* Ketika menggunakan opsi **GitHub Private Branch Vault (`pdf-vault`)** melalui REST API Contents, setiap operasi unggah atau pembaruan berkas memodifikasi *tree* dan `HEAD` dari *branch* `pdf-vault`. Jika 2 staf TDC mengunggah berkas PDF pada detik yang bersamaan, salah satu permintaan ke GitHub API berisiko ditolak dengan status `409 Conflict` karena *reference SHA* dari *branch* berubah di tengah transaksi, atau gagal karena belum menyertakan `sha` berkas lama saat menimpa (*overwrite*) nama berkas standar `${NID}_${Nama}_${Kode}_${Tahun}.pdf`.


* **Solusi**: Terapkan mekanisme *Exponential Backoff Retry* (3x percobaan ulang dengan jeda 0.5–1.5 detik) pada `pdf_storage_service.py` khusus untuk penyedia GitHub Vault, atau prioritaskan **Supabase Storage REST API (`x-upsert: true`)** sebagai *primary provider* karena penyimpanan objek S3-compatible menangani unggahan konkuren secara atomik.




2. **Validasi *Magic Bytes* PDF & Selisih Batas *Payload* Vercel (4.5 MB vs 5 MB)**:
* Pada `sertifikasi_controller.py`, validasi berkas hanya memeriksa `if file.content_type != "application/pdf":` dan `if len(file_bytes) > 5 * 1024 * 1024:`.


* Pemeriksaan `file.content_type` hanya membaca *header* MIME dari klien yang mudah dipalsukan (*spoofed*). Selain itu, batas 5 MB di kode Python melebihi batas keras (*hard limit*) 4.5 MB pada fungsi Vercel Serverless.


* **Solusi**: Tambahkan pengecekan *magic number* `if not file_bytes.startswith(b"%PDF-"):` di `upload_sertifikasi_pdf_endpoint()` dan turunkan batas ukuran di backend menjadi `4 * 1024 * 1024` (4 MB) agar selaras dengan batas 4.5 MB Vercel Serverless.



### 2.4. Bedah Infrastruktur Notifikasi Email (Vercel Cron + Reusable TLS SMTP)

Desain *Single Persistent TLS Connection Reuse* (`MAX_BATCH=20`) dengan *Jitter Delay* `0.4 detik` dan header sesuai standar RFC-5322 (`Message-ID`, `Date`, `Reply-To`, `Auto-Submitted: auto-generated`) serta CC otomatis ke `perencanaan.tdc@plnnusantarapower.co.id` sudah sangat tepat untuk menghindari pemblokiran `421 4.7.0 Try again later` dari Gmail. Dua hal yang perlu diwaspadai:

1. **Batas Waktu Eksekusi (*Execution Timeout*) Vercel Hobby Tier**:
* Dengan jeda *jitter* `0.4 detik` per email ditambah latensi *handshake* SMTP dan pengiriman `server.send_message` (~0.6–0.8 detik per email), pengiriman 20 email dalam 1 *batch* membutuhkan waktu sekitar **20–24 detik**. Pada Vercel Hobby ($0), pastikan *Max Duration* fungsi serverless di `vercel.json` diatur ke maksimum (60 detik) agar fungsi tidak terputus di tengah jalan pada detik ke-10.




2. **Idempotensi & *Crash Recovery* di Tengah Batch**:
* Pastikan pencatatan ke tabel `log_notifikasi_email` dilakukan dan di-*commit* ke database **segera setelah setiap email tunggal berhasil terkirim**, bukan menunggu seluruh 20 email dalam satu *batch* selesai. Jika koneksi SMTP terputus pada email ke-12, maka pada eksekusi ulang berikutnya sistem tidak akan mengirim ulang 11 email pertama.





### 2.5. Temuan Ketidaksinkronan Integrasi Antarmuka (`index.html`) vs Backend (`sertifikasi_controller.py`)

Saat menelaah kode `index.html` yang disandingkan dengan `sertifikasi_controller.py`, ditemukan beberapa celah integrasi yang harus diperbaiki:

* **Absennya Header `Authorization: Bearer` pada Sejumlah Fungsi Mutasi**: Di dalam `index.html`, fungsi `saveEditScan()` sudah menyertakan `'Authorization': 'Bearer ' + token`. Namun, fungsi `hapusSertifikasi()`, `hapusSertifikasiTerpilih()`, `hapusPelatihan()`, `hapusPelatihanTerpilih()`, `hapusPegawai()`, `hapusPegawaiTerpilih()`, `commitImport()`, dan `triggerEmailScanManual()` memanggil `fetch()` **tanpa menyertakan header `Authorization**`. Padahal, di `sertifikasi_controller.py`, seluruh endpoint hapus dilindungi oleh `Depends(require_admin)`. Akibatnya, panggilan ke backend akan ditolak dengan HTTP `401/403` dan hanya terhapus di memori lokal browser.


* **Konversi ID String ke Integer pada `hapusSertifikasi()` & `hapusPelatihan()**`: Di `index.html`, data diinisialisasi dengan ID berformat string seperti `"SRT1"` atau `"PLT1"`. Di dalam `saveEditScan()`, Anda menggunakan `parseInt(String(id).replace(/\D/g, ''), 10)` sehingga `"SRT1"` berhasil menjadi `1`. Namun, di dalam `hapusSertifikasi(id)` dan `hapusPelatihan(id)`, kode menulis `const numId = parseInt(id, 10);` yang menghasilkan `NaN` untuk `"SRT1"`, sehingga blok `fetch('/api/sertifikasi/...')` dilewati begitu saja!


* **Endpoint Pelatihan Masih Membaca Fallback Statis**: Pada `sertifikasi_controller.py`, fungsi `get_pelatihan_list()` masih menyalin `rows = list(FALLBACK_PELATIHAN_LIST)` dan belum memanggil fungsi kueri tabel `pelatihan` dari layanan database sebagaimana `list_all_sertifikasi()`.



---

## 3. Audit Kepatuhan Tata Kelola BUMN & Regulasi SLO Pembangkit Listrik

Ditinjau dari perspektif regulasi **DJK Kementerian ESDM**, **Kemnaker RI**, dan **BNSP** serta standar tata kelola Teknologi Informasi BUMN (Kementerian BUMN / PLN Group):

1. **Matriks Kesiapan Unit Kerja (*SLO Risk Radar*)**:
* **Status: Sangat Memenuhi Standar Operasional Pembangkit**.


* Fungsi `getUnitReadinessMatrix()` dan `renderUnitReadinessTable()` di `index.html` mengelompokkan personil dan sertifikat per unit kerja pembangkit serta mengurutkan unit dengan jumlah sertifikat `Expired` tertinggi di baris paling atas (`sort((a, b) => b.expired - a.expired || a.readinessPct - b.readinessPct)`).


* Pelabelan status `RAWAN AUDIT SLO (Ada Expired)`, `PERLU PERPANJANGAN (Warning)`, dan `PATUH / AMAN 100%` secara langsung menjawab risiko pencabutan Sertifikat Laik Operasi (SLO) pembangkit akibat operator yang masa berlaku sertifikatnya habis.


* **Rekomendasi Penyempurnaan**: Tambahkan filter pemisah indikator antara sertifikasi **Regulasi Wajib/Mandatori SLO (DJK ESDM & Kemnaker K3)** dengan sertifikasi **Pendukung/Internal**, karena 1 sertifikat DJK ESDM yang *expired* memiliki dampak hukum penghentian operasi unit pembangkit yang jauh lebih fatal dibanding sertifikasi internal perusahaan.




2. **Smart Dual-Mode Multi-Sheet Excel Export**:
* **Status: Memenuhi Standar Pelaporan Eksekutif pada Modul Sertifikasi, Perlu Diseragamkan ke Modul Pelatihan**.


* Pada `exportFilteredSertExcel()`, sistem menghasilkan berkas `.xlsx` dengan 2 *sheet* sekaligus (`Ringkasan_Kesiapan_Unit` dan `Data_Sertifikasi`) serta mendukung mode selektif maupun ekspor seluruh hasil filter aktif melalui dialog konfirmasi.


* Namun, pada `exportFilteredLatExcel()`, sistem masih memblokir pengguna dengan `alert('Silakan pilih data pelatihan yang ingin diexport terlebih dahulu...')` jika tidak ada baris yang dicentang. Sebaiknya pola *Smart Dual-Mode* pada sertifikasi diterapkan juga pada `exportFilteredLatExcel()`.




3. **In-App Activity & Mutation Audit Trail Log (`state.auditLogs`)**:
* **Status: Memenuhi Secara Antarmuka, Namun Wajib Dipersistensi ke Database (`audit_trail_logs`) untuk Lulus Audit STI**.


* Saat ini, fungsi `recordAuditTrail()` di `index.html` hanya menyimpan rekam jejak mutasi ke dalam array memori peramban (`state.auditLogs.unshift(...)`). Jika halaman dimuat ulang (*refresh*) atau diakses dari komputer lain, riwayat mutasi yang dilakukan staf/admin akan hilang. Selain itu, aksi `savePerpanjangan()`, `saveManual()`, dan `commitImport()` di `index.html` belum memanggil `recordAuditTrail()`.


* Dalam standar audit sistem informasi BUMN (COBIT 2019 / ISO 27001), log audit **wajib bersifat *immutable* (tidak dapat diubah/dihapus dari sisi klien) dan disimpan secara permanen di tabel PostgreSQL** pada setiap transaksi `POST`, `PUT`, dan `DELETE` di backend.



---

## 4. Roadmap Inovasi Tahap Lanjut (*Next-Horizon 2.0 Roadmap*)

Untuk membawa sistem monitoring TDC PLN NPS ke level berikutnya tanpa melanggar prinsip **$0-Budget & Zero-Card**, berikut adalah cetak biru strategis tahap lanjut:

### 4.1. Arsitektur Modular AI Dokumen Intelijen (*AI Document Intelligence* via Gemini 2.5 Flash Free Tier)

Untuk mengotomatisasi ekstraksi metadata (Nomor Sertifikat, Nama Pegawai, Lembaga Penerbit, Tanggal Terbit, dan Masa Berlaku) saat staf mengunggah scan PDF/foto sertifikat **tanpa mengganggu kestabilan sistem inti**:

```
[Browser Staf TDC] 
   │ 1. Pilih Scan PDF / Foto -> Jalankan compressPdfClientSide() (Canvas JPEG page 1)
   ▼
[Tombol Opsional: "✨ Isi Otomatis dengan AI (Auto-Fill)"]
   │ 2. Kirim Base64 JPEG Halaman Pertama ke POST /api/ai/extract-certificate
   ▼
[FastAPI Backend Service (Modular Router)]
   │ 3. Panggil Google AI Studio REST API (Gemini 2.5 Flash Free Tier — 100% Tanpa Kartu Kredit)
   │    dengan Structured Outputs (JSON Schema: nomor_sertifikat, tgl_terbit, penerbit, judul)
   ▼
[Form Modal Upload di Browser]
   └─► 4. Field input (#fJudul, #fJenisSert, #fTgl) terisi otomatis untuk diverifikasi manusia (Human-in-the-Loop)

```

* **Prinsip *Zero-Disruption* (Non-Blocking Fallback)**: Fitur AI dirancang sebagai **asisten pengisi formulir (*Auto-Fill Helper*)**, bukan gerbang pemblokir penyimpanan. Jika kuota *rate-limit* gratis Gemini sedang penuh atau jaringan lambat, staf tetap dapat mengetik dan menyimpan formulir secara manual seperti biasa.
* **Optimalisasi Token & Bandwidth**: Karena halaman pertama sertifikat sudah dirasterisasi menjadi JPEG di elemen `<canvas>` oleh `compressPdfClientSide()`, kirimkan langsung *data URL* JPEG halaman pertama tersebut (~150 KB) ke endpoint AI tanpa perlu memproses ulang PDF di server.



### 4.2. Integrasi Notifikasi Multi-Kanal Gratis (Telegram Bot API / WhatsApp Webhook)

* Selain email korporat yang dikirim tiap pukul 07:30 WIB, tambahkan integrasi **Telegram Bot API Resmi (100% Gratis & Tanpa Kartu Kredit)** melalui `urllib.request` ke grup koordinasi Tim Perencanaan TDC dan Supervisor Unit Pembangkit.


* Setiap pukul 07:30 WIB, saat `/api/notifications/email/cron-daily` selesai dieksekusi, sistem mengirimkan 1 pesan ringkasan harian (*Daily Digest*) berisi daftar personil yang masuk fase kritis `H-7` dan `EXPIRED` beserta ringkasan *SLO Risk Radar*.



### 4.3. Kesiapan Integrasi Single Sign-On (SSO) Korporat PLN Icon+ (IAM / Keycloak / OAuth2)

* Pisahkan logika verifikasi token di `services/rbac_middleware.py` menggunakan pola *Strategy Pattern*: dukung validasi JWT lokal (saat ini) dan validasi *OpenID Connect (OIDC) JWKS URL* milik IAM korporat PLN Group.


* Gunakan atribut `nid` atau `email_korporat` (`@plnnusantarapower.co.id`) dari *claims* token SSO untuk memetakan pengguna secara otomatis ke tabel `pegawai` dan `users`.



### 4.4. Strategi *Multi-Year Cold Storage* untuk Arsip Historis

* Dengan ukuran PDF terkompresi ~180 KB, kuota 1 GB Supabase Storage sanggup menyimpan ~5.500 sertifikat. Untuk mengantisipasi pertumbuhan data `riwayat_sertifikasi` hingga 5–10 tahun ke depan, terapkan kebijakan *Tiered Storage*:


* **Hot Storage (Supabase Storage 1 GB)**: Menyimpan seluruh PDF sertifikat yang berstatus **Aktif (`sertifikasi`)** agar pratinjau `<iframe>` memuat secara instan via CDN.


* **Cold Vault (GitHub Private Branch `pdf-vault-archive-{tahun}`)**: Ketika sertifikat diperpanjang melalui transaksi ACID (`renew_existing_sertifikasi`), pindahkan berkas PDF periode lama dari Supabase ke *repository/branch* arsip tahunan di GitHub sehingga kuota 1 GB Supabase tetap longgar selamanya.





---

## 5. Daftar Periksa Penyempurnaan Akhir Sebelum Audit Formal Divisi STI & Manajemen

Sebelum sistem ini diajukan ke pengujian *Vulnerability Assessment & Penetration Testing* (VAPT) Divisi STI PT PLN Nusantara Power Services, kami sangat merekomendasikan tim (Dafa, Theo, dan Fawwaz) menyelesaikan **6 daftar periksa *hardening*** berikut:

1. **Matikan *Demo Role Switcher* & *Quick Login Chips* di Lingkungan Produksi**: Sembunyikan elemen `#demoRoleSwitch` di topbar dan tombol *Pilihan Cepat* (`admin123`, `staff123`, `viewer123`) di layar login `index.html`, serta wajibkan fungsi `doLogin()` memverifikasi kredensial ke endpoint `POST /api/auth/login`.


2. **Lengkapi Header JWT & Perbaiki Parsing ID pada Fungsi Hapus**: Tambahkan header `Authorization: Bearer ${token}` pada seluruh panggilan `fetch` di `index.html` dan ganti `parseInt(id, 10)` pada `hapusSertifikasi()` serta `hapusPelatihan()` menjadi `parseInt(String(id).replace(/\D/g, ''), 10)`.


3. **Wajibkan Kompresi PDF pada Semua Form Input**: Terapkan `compressPdfClientSide()` pada input `#fPdfFile` (Tambah Baru) dan `#fPerpanjangFile` (Perpanjangan Sertifikat) di `index.html`, serta perbaiki orientasi statis `landscape` pada konversi foto kamera.


4. **Persistensi Tabel `audit_trail_logs` di PostgreSQL**: Buat tabel ke-9 (`audit_trail_logs`) di Neon PostgreSQL untuk menyimpan seluruh jejak mutasi secara permanen dari sisi server, bukan hanya di memori `state.auditLogs` browser.


5. **Amankan Endpoint Cron & Validasi *Magic Bytes* PDF**: Pastikan endpoint `GET /api/notifications/email/cron-daily` memvalidasi header `Authorization: Bearer <CRON_SECRET>` dari Vercel Cron agar tidak dapat dipicu sembarangan oleh pihak eksternal, serta tambahkan pengecekan *magic bytes* `%PDF-` di `upload_sertifikasi_pdf_endpoint`.


6. **Perbaiki Kontrak HTTP Status & Kueri Pelatihan di Backend**: Ubah respons gagal pada `delete_sertifikasi_endpoint` dan `delete_pelatihan_endpoint` di `sertifikasi_controller.py` agar melempar `HTTPException(status_code=404)` (bukan HTTP 200 dengan `"status": "error"`), tambahkan pemeriksaan kepemilikan sertifikat sebelum mengembalikan daftar kosong pada `get_riwayat_sertifikasi_endpoint`, dan hubungkan `get_pelatihan_list` ke tabel database `pelatihan`.