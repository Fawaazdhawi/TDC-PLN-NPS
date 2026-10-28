# BLUEPRINT ARSITEKTUR DELIVERABLE FINAL PRESENTASI & DOSSIER TEKNIS
**Proyek:** Sistem Informasi Monitoring Pelatihan & Sertifikasi Pegawai — PT PLN Nusantara Power Services (Divisi TDC)  
**Tim Rekayasa (Teknik Komputer ITS):**
1. **Ahmad Dafa Salam (Dafa — NRP. 5024231024)** — Lead System Architect & Core Backend / Integration Engineer
2. **Theo Kawalisa Pinem (Theo — NRP. 5024231008)** — Database & Data Ingestion Engineer
3. **Muhammad Fawwaz Dhawi (Fawwaz — NRP. 5024231052)** — Frontend UI/UX & QA Engineer

---

## 1. Kontrak Visual & Aturan Mutlak (SSOT)
1. **Bebas Penyebutan Nama Pribadi Evaluator di Slide Presentasi**:
   - Di dalam **Slide Deck (`.pptx`, `.pdf`, `.html`)**, JANGAN menulis nama "Mas Risanto" atau "Mbak Sekar". Gunakan terminologi korporat resmi: *"Pimpinan & Evaluator Divisi TDC"*, *"Tim Perencanaan & Administrasi TDC"*, atau *"Standar Tata Kelola Divisi TDC"*.
   - Di dalam **Exhaustive Technical Dossier & Q&A Defense Guide (`.md`)**, berikan panduan lengkap bagi Dafa, Theo, dan Fawwaz untuk menghadapi pertanyaan kritis evaluator saat sesi tanya-jawab.
2. **Standar Visual Slide Deck (16:9 Widescreen Corporate Light Mode)**:
   - Rasio: `16:9` (`13.333 in x 7.5 in` pada PPTX; `1920 x 1080 px` pada PDF & HTML).
   - Palet Warna Korporat PLN (100% Light Mode, DILARANG Dark Mode):
     - Background Utama: Crisp White (`#FFFFFF`) & Soft Corporate Slate (`#F8FAFC`)
     - Primary Brand: PLN Deep Teal (`#035B71`) & PLN Corporate Navy (`#003366`)
     - Secondary Accent: PLN Cyan (`#00A2B9`) & Light Cyan Tint (`#E0F2FE`)
     - Text Hierarchy: Deep Slate (`#0F172A`), Muted Slate (`#475569`), Border (`#CBD5E1`)
     - Indikator Status Baku:
       - `AKTIF` (Hijau): `#16A34A` (Fill lembut `#DCFCE7`)
       - `WARNING` (Kuning/Amber): `#D97706` / `#EAB308` (Fill lembut `#FEF9C3`)
       - `EXPIRED` (Merah): `#DC2626` (Fill lembut `#FEE2E2`)
3. **Penyematan Diagram Resmi Berlatar Putih (`diagram_aset/`)**:
   - `pln_logo.png` (Logo resmi pada Header/Cover)
   - `diagram_aset/use_case_diagram.png` & `diagram_aset/use_case_original_unesa.png`
   - `diagram_aset/erd_white_lengkap.png`
   - `diagram_aset/mvc_1_auth_login.png`
   - `diagram_aset/mvc_2_sertifikasi_perpanjangan.png`
   - `diagram_aset/mvc_3_bulk_import_dedup.png`
   - `diagram_aset/mvc_4_dashboard_manajemen_email.png`

---

## 2. Struktur 16 Slide Eksekutif (`Presentasi_Final_Evaluasi_TDC_PLN_NPS.pptx` & `.pdf` & `.html`)

| Slide | Judul Slide | Fokus Konten & Visual Utama | PIC Presentasi |
| :--- | :--- | :--- | :--- |
| **01** | **Cover Eksekutif** | Transformasi Rekayasa Sistem Informasi Monitoring Pelatihan & Sertifikasi Pegawai PT PLN Nusantara Power Services (Divisi TDC). Kartu Profil Triad Engineering Teknik Komputer ITS (Dafa, Theo, Fawwaz). | Dafa |
| **02** | **Konteks Operasional & Audit Prototipe Awal (Before)** | Pentingnya kepatuhan sertifikasi pembangkit (DJK ESDM, Kemnaker, BNSP) & 7 Kelemahan Fatal Prototipe Awal (Warisan Tim Sains Data UNESA: HTML statis/dummy, 3 role tanpa eksekutif, Line Chart membingungkan, bug Sticky Header, data & PDF lama tertimpa/hilang saat perpanjangan, belum ada pembeda Pelatihan vs Sertifikasi 3/5 tahun, tanpa deduplikasi & tanpa email otomatis). | Dafa |
| **03** | **Matriks Lompatan Rekayasa (Before vs After)** | Komparasi *Head-to-Head* 8 Dimensi Arsitektur (Prototipe Lama vs Sistem MVC Baru Tim ITS) + 4 Kartu Metrik Dampak Utama. | Dafa |
| **04** | **Tata Kelola Keamanan & Segregasi 4 Role Aktor (RBAC)** | Penambahan aktor ke-4 `Manajemen` (Executive View), pemetaan hak akses `Admin TDC`, `Staff TDC`, `Manajemen`, `Viewer`, dan penguncian eksklusif menu **Kode Jabatan** khusus Admin TDC. Menyematkan `diagram_aset/use_case_diagram.png`. | Dafa |
| **05** | **Arsitektur MVC Murni & Kontrak Loop-Back Validasi** | Transformasi dari HTML monolitik ke pola `View -> Controller -> Model` (FastAPI + SQLAlchemy + MySQL 8.0), serta mekanisme *Loop-Back Error Handling* (`mvc_trace.loop_back_view`) saat input gagal validasi. | Dafa |
| **06** | **Arsitektur Database Relasional 8 Tabel (3NF)** | Bedah skema 8 tabel (`kode_jabatan`, `pegawai` dengan `email_korporat NOT NULL UNIQUE`, `users`, `master_jenis_sertifikasi`, `sertifikasi`, `riwayat_sertifikasi`, `pelatihan`, `log_notifikasi_email`). Menyematkan `diagram_aset/erd_white_lengkap.png`. | Theo |
| **07** | **Alur MVC 1: Autentikasi Bcrypt, JWT, & Routing 4 Aktor** | Bedah Swimlane MVC 1: validasi kredensial, enkripsi Bcrypt cost-12, JWT token ber-payload role, rate-limiting login, dan routing otomatis ke 4 View. Menyematkan `diagram_aset/mvc_1_auth_login.png`. | Dafa |
| **08** | **Logika Durasi Dinamis: Pelatihan (Non-Expired) vs Sertifikasi (3/5 Tahun)** | Pemisahan tabel & aturan bisnis: Pelatihan internal (`is_non_expired = 1`) vs Sertifikasi berdurasi regulasi (`3 Tahun` atau `5 Tahun` dari `master_jenis_sertifikasi`), rumus `add_years_safely()`, dan ambang status Hijau/Kuning/Merah. | Theo & Dafa |
| **09** | **Alur MVC 2: Transaksi ACID Perpanjangan & Proteksi Riwayat** | Solusi anti-overwrite: transaksi atomik (`BEGIN -> INSERT riwayat_sertifikasi -> UPDATE sertifikasi -> COMMIT/ROLLBACK`) menjamin data dan PDF periode lama 100% tetap *stay*. Menyematkan `diagram_aset/mvc_2_sertifikasi_perpanjangan.png`. | Dafa |
| **10** | **Standarisasi Repositori PDF & Modular `FileIngestService`** | Penamaan otomatis `{NID}_{NamaPegawai}_{KodeSertifikasi}_{Tahun}.pdf`, validasi MIME/ekstensi dengan *loop-back*, kompresi PDF sisi klien, & kontrak *plug-and-play* untuk *Auto-Slicer OCR*. | Dafa |
| **11** | **Alur MVC 3: Engine Bulk Ingestion Excel & Deduplikasi 4 Parameter** | Fitur Download Template Excel Baku 10 kolom (`#035B71`), parser *in-memory* (`openpyxl`), *Dry-Run Preview*, dan validasi anti-duplikat `[Nama + NID + Judul + Tahun]`. Menyematkan `diagram_aset/mvc_3_bulk_import_dedup.png`. | Theo |
| **12** | **Antarmuka Analitik Eksekutif & Resolusi UX Tabel** | Dashboard khusus `Manajemen` dengan **Bar Chart & Donut Chart** (Hijau-Kuning-Merah), tabel rincian tersembunyi di awal dengan tombol toggle **`"Lihat Detail"`**, Modal Riwayat PDF, serta resolusi bug CSS **Sticky Header** (`position: sticky; top: 0; z-index: 20`). | Fawwaz |
| **13** | **Alur MVC 4: Otomasi Email Korporat Dual-Tier & CC Budgeting TDC** | Fokus 100% Email Korporat PLN, pemindaian terjadwal `H-60` (persiapan anggaran) & `H-30` (tindak lanjut mendesak), tembusan otomatis **CC Tim Perencanaan TDC**, dan log anti-spam idempoten (`log_notifikasi_email`). Menyematkan `diagram_aset/mvc_4_dashboard_manajemen_email.png`. | Dafa |
| **14** | **Sinergi Tim Rekayasa (Triad Engineering ITS) & Alur Kerja Kolaboratif** | Pembagian tanggung jawab modular antara Dafa (Backend Core & Email), Theo (Database 8 Tabel & Bulk Import), dan Fawwaz (Frontend UI/UX, Chart & QA) dengan *Role-Based Feature Branching* (`dev-dafa`, `dev-theo`, `dev-fawwaz`). | Dafa, Theo, Fawwaz |
| **15** | **Verifikasi Kualitas (End-to-End QA Testing) & Keandalan Sistem** | Hasil pengujian terotomatisasi 100% Lulus (Day 1 s.d. Day 4), matriks uji lintas 4 role aktor, perlindungan integritas data, dan kesiapan skenario demonstrasi langsung. | Fawwaz |
| **16** | **Kesimpulan Eksekutif & Nilai Strategis bagi PT PLN NPS** | Ringkasan pencapaian rekayasa, dampak langsung bagi operasional & penganggaran Divisi TDC, serta penutup presentasi. | Dafa |

---

## 3. Pembagian Tugas Swarm PRO (3 Worker Flash High)
1. **Worker 1 (`Slide Deck Generator & Visual Renderer`)**:
   - Menulis dan menjalankan script Python `generate_final_presentation.py` yang membangun:
     - `Presentasi_Final_Evaluasi_TDC_PLN_NPS.pptx` (16 slide 16:9 Light Mode menggunakan `python-pptx` dengan tata letak presisi, bebas tumpang-tindih teks, tabel berformat korporat, kartu KPI, dan gambar dari `diagram_aset/`).
     - `Presentasi_Final_Evaluasi_TDC_PLN_NPS.pdf` (16 halaman 16:9 beresolusi tinggi menggunakan PyMuPDF/Pillow/ReportLab yang merender visual setiap slide beserta diagram secara tajam dan siap tayang).
     - `Presentasi_Final_Slide_Deck_Interaktif.html` (Slide deck interaktif 16:9 berbasis HTML5/CSS3 Light Mode yang dapat dibuka langsung di browser dengan navigasi keyboard & layar penuh).
     - Menyalin output juga ke `Presentasi_Rancang_Bangun_PLN_NPS.pptx` dan `Presentasi_Rancang_Bangun_PLN_NPS.pdf` agar file presentasi utama di root selalu versi terbaru.
2. **Worker 2 (`Technical Dossier Author — Core Architecture & Codebase Deep-Dive`)**:
   - Menulis `scratch/part1_technical_dossier.md` yang membedah secara mendalam seluruh 8 terobosan teknis, arsitektur MVC, bedah kode per file/fungsi, rumus matematika/SQL, DDL 8 tabel, transaksi ACID, algoritma deduplikasi 4 parameter, mesin SMTP email korporat, `FileIngestService`, dan arsitektur CSS/JS frontend.
3. **Worker 3 (`Q&A Defense Strategist & Presentation Playbook Author`)**:
   - Menulis `scratch/part2_qna_defense_guide.md` yang berisi naskah bicara (*speaker script*) slide demi slide (Slide 1–16) untuk Dafa, Theo, dan Fawwaz, panduan koreografi *Live Demo* langkah demi langkah, serta **30 Pertanyaan Kritis Evaluator & Jawaban Teknis Presisi Tinggi** yang dikelompokkan per anggota tim.
4. **AG1 (`Lead Architect / Argon`)**:
   - Menggabungkan dan menyempurnakan `scratch/part1_technical_dossier.md` dan `scratch/part2_qna_defense_guide.md` menjadi dokumen induk `DOSSIER_TEKNIS_DAN_PANDUAN_QNA_FINAL_TDC_PLN_NPS.md`, memverifikasi kualitas visual setiap halaman slide PDF/PPTX/HTML, dan memastikan 0% cacat.
