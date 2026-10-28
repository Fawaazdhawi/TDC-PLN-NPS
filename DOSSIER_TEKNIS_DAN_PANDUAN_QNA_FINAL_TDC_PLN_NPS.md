# 🏛️ EXHAUSTIVE TECHNICAL DOSSIER, ARCHITECTURAL WHITE PAPER, & Q&A DEFENSE GUIDE
## Sistem Informasi Monitoring Pelatihan & Sertifikasi Pegawai — PT PLN Nusantara Power Services (Divisi TDC)

**Dokumen Induk Pegangan Evaluasi Final & Pertahanan Rekayasa (Master SSOT)**  
**Entitas Pemilik:** PT PLN Nusantara Power Services — Divisi Training & Development Center (TDC)  
**Tim Rekayasa (Triad Engineering — Departemen Teknik Komputer, Institut Teknologi Sepuluh Nopember):**
1. **Ahmad Dafa Salam (Dafa — NRP. 5024231024)** — *Lead System Architect, Core Backend & Integration Engineer*
2. **Theo Kawalisa Pinem (Theo — NRP. 5024231008)** — *Database Systems & Bulk Ingestion Engineer*
3. **Muhammad Fawwaz Dhawi (Fawwaz — NRP. 5024231052)** — *Frontend UI/UX, Executive Visual Analytics & QA Engineer*

---

## 📋 DAFTAR ISI LENGKAP (15 BAB)

### BAGIAN I: ARSITEKTUR SISTEM & BEDAH REKAYASA KODE (WHITE PAPER TEKNIS)
1. [BAB 1: Ringkasan Eksekutif & Matriks Lompatan Rekayasa (Before Prototipe UNESA vs After Sistem MVC Tim ITS)](#bab-1-ringkasan-eksekutif--matriks-lompatan-rekayasa-before-prototipe-unesa-vs-after-sistem-mvc-tim-its)
2. [BAB 2: Transformasi Arsitektur Model-View-Controller (MVC) Murni & Kontrak Loop-Back Validation](#bab-2-transformasi-arsitektur-model-view-controller-mvc-murni--kontrak-loop-back-validation)
3. [BAB 3: Tata Kelola Keamanan, Autentikasi Bcrypt + JWT, & Segregasi RBAC 4 Aktor](#bab-3-tata-kelola-keamanan-autentikasi-bcrypt--jwt--segregasi-rbac-4-aktor)
4. [BAB 4: Rekayasa Basis Data Relasional 8 Tabel (3NF) & Integritas Referensial](#bab-4-rekayasa-basis-data-relasional-8-tabel-3nf--integritas-referensial)
5. [BAB 5: Logika Durasi Dinamis — Pemisahan Tegas Pelatihan (Non-Expired) vs Sertifikasi Regulasi (3 & 5 Tahun)](#bab-5-logika-durasi-dinamis--pemisahan-tegas-pelatihan-non-expired-vs-sertifikasi-regulasi-3--5-tahun)
6. [BAB 6: Transaksi Database ACID Perpanjangan Sertifikat & Proteksi Riwayat (`riwayat_sertifikasi`)](#bab-6-transaksi-database-acid-perpanjangan-sertifikat--proteksi-riwayat-riwayat_sertifikasi)
7. [BAB 7: Standarisasi Repositori Berkas Scan PDF & Arsitektur Modular `FileIngestService`](#bab-7-standarisasi-repositori-berkas-scan-pdf--arsitektur-modular-fileingestservice)
8. [BAB 8: Engine Bulk Ingestion Excel In-Memory & Algoritma Deduplikasi 4 Parameter](#bab-8-engine-bulk-ingestion-excel-in-memory--algoritma-deduplikasi-4-parameter)
9. [BAB 9: Sistem Pengingat Otomatis Email Korporat Dual-Tier (`H-60` & `H-30`), CC Budgeting TDC, & Log Anti-Spam](#bab-9-sistem-pengingat-otomatis-email-korporat-dual-tier-h-60--h-30-cc-budgeting-tdc--log-anti-spam)
10. [BAB 10: Rekayasa Antarmuka Analitik Eksekutif (Dashboard Manajemen, Toggle "Lihat Detail", & Resolusi Bug Sticky Header)](#bab-10-rekayasa-antarmuka-analitik-eksekutif-dashboard-manajemen-toggle-lihat-detail--resolusi-bug-sticky-header)

### BAGIAN II: STRATEGI PRESENTASI, PLAYBOOK LIVE DEMO, & PERTAHANAN Q&A (32 KASUS UJI EVALUASI)
11. [BAB 11: Sinergi Tim Rekayasa (Triad Engineering Teknik Komputer ITS) & Orkestrasi Kolaborasi](#bab-11-sinergi-tim-rekayasa-triad-engineering-teknik-komputer-its--orkestrasi-kolaborasi)
12. [BAB 12: Panduan Naskah Bicara Presentasi (Slide-by-Slide Pitch Script) — Slide 1 s.d. Slide 16](#bab-12-panduan-naskah-bicara-presentasi-slide-by-slide-pitch-script--slide-1-sd-slide-16)
13. [BAB 13: Playbook Koreografi Demonstrasi Langsung (Step-by-Step Live Demo Script)](#bab-13-playbook-koreografi-demonstrasi-langsung-step-by-step-live-demo-script)
14. [BAB 14: Bank Pertanyaan Kritis Evaluasi & Jawaban Pertahanan Teknis Presisi Tinggi (32 Q&A Lengkap)](#bab-14-bank-pertanyaan-kritis-evaluasi--jawaban-pertahanan-teknis-presisi-tinggi-32-qa-lengkap)
15. [BAB 15: Lembar Contekan Kilat 1 Halaman (Last-Minute Executive Cheat Sheet)](#bab-15-lembar-contekan-kilat-1-halaman-last-minute-executive-cheat-sheet)

---

## BAB 1: Ringkasan Eksekutif & Matriks Lompatan Rekayasa (Before Prototipe UNESA vs After Sistem MVC Tim ITS)

### 1.1 Konteks Bisnis PT PLN Nusantara Power Services (Divisi TDC) & Kepatuhan Regulasi Pembangkit
PT PLN Nusantara Power Services (PLN NPS) mengemban mandat strategis dalam pengoperasian, pemeliharaan (*Operation & Maintenance / O&M*), dan penjaminan keandalan aset pembangkit listrik nasional. Sebagai unit pelaksana pengembangan sumber daya manusia, **Divisi Training & Development Center (TDC)** mengelola portofolio kompetensi ribuan tenaga ahli teknik ketenagalistrikan yang bertugas pada pembangkit thermal, PLTU, PLTA, PLTG/GU, hingga pembangkit energi baru terbarukan (EBT).

Operasional pembangkit listrik terikat secara mutlak oleh regulasi hukum ketat Republik Indonesia:
1. **Direktorat Jenderal Ketenagalistrikan (DJK) Kementerian ESDM**: Mengatur mandatory kepemilikan Sertifikat Kompetensi Tenaga Teknik Ketenagalistrikan (SKTTK) sebagai syarat mutlak penerbitan dan perpanjangan **Sertifikat Laik Operasi (SLO)** unit pembangkit. Kegagalan mempertahankan sertifikasi berimplikasi pada pembatalan SLO, sanksi penghentian pasokan listrik ke jaringan transmisi, dan kerugian finansial korporat masif (denda penalti ketersediaan pembangkit/EAF).
2. **Kementerian Ketenagakerjaan Republik Indonesia (Kemnaker RI)**: Mewajibkan sertifikasi Ahli K3 Umum, K3 Listrik, K3 Bekerja pada Ketinggian, Petugas Kebakaran, Operator Boiler/Bejana Tekan, dan Teknisi Ruang Terbatas (*Confined Space*).
3. **Badan Nasional Sertifikasi Profesi (BNSP)**: Memberikan lisensi okupasi profesi teknisi instrumentasi, proteksi elektrikal, serta inspektur vibrasi dan keandalan mekanik.

Sertifikasi kompetensi tersebut memiliki siklus kadaluarsa berkala (**3 Tahun** atau **5 Tahun**). Keterlambatan penganggaran (*budgeting*) dan administrasi perpanjangan sertifikat bukan sekadar kegagalan administratif internal, melainkan **risiko kegagalan kepatuhan hukum (*regulatory compliance breach*)** yang mengancam integritas operasional pembangkit tenaga listrik PT PLN NPS.

```mermaid
graph TD
    subgraph Dampak Risiko Regulasi Pembangkit
        A[Sertifikasi Pegawai Expired Tanpa Deteksi] --> B[Pelanggaran Regulasi DJK ESDM / Kemnaker]
        B --> C[Pembekuan Sertifikat Laik Operasi / SLO Pembangkit]
        C --> D[Pembangkit Dipaksa Shutdown / Downtime Operasional]
        D --> E[Penalti Finansial Triliunan Rupiah & Krisis Keandalan Listrik]
    end
```

### 1.2 Audit Forensik 8 Kelemahan Fundamental Prototipe Awal Sains Data UNESA
Sebelum inisiatif rekayasa ulang ini dijalankan oleh Tim Teknik Komputer ITS, Divisi TDC menguji prototipe web berbasis satu berkas HTML monolitik (`Web_PLN NPS.html`) hasil magang Tim Sains Data UNESA. Hasil audit sistem mengungkap 8 kelemahan arsitektural yang berstatus *fatal* bagi standar tata kelola korporat:

1. **Penyimpanan Data Statis Sisi Klien (*In-Memory Dummy Array*)**:
   Seluruh data personil, tanggal, dan rekapitulasi di-*hardcode* ke dalam variabel global JavaScript (`const initialData = [...]`). Tidak ada basis data relasional, tidak ada model data persisten, dan setiap *page refresh* (F5) mengembalikan data ke kondisi awal.
2. **Segregasi Otorisasi Lemah (Hanya 3 Role, Tanpa Level Eksekutif)**:
   Hanya tersedia peran `Admin`, `Staff`, dan `Viewer`. Pimpinan Divisi TDC dan Manajemen Eksekutif dipaksa melihat tampilan operasional teknis dengan daftar ratusan baris data mentah yang tidak relevan dengan kebutuhan strategis pengambilan keputusan.
3. **Penyajian Data Membingungkan (*Line Chart Misalignment*)**:
   Metrik masa berlaku sertifikasi ditampilkan menggunakan diagram garis (*Line Chart*). Padahal data status adalah data kategorikal diskret (Aktif, Warning, Expired), bukan data sekuensial deret waktu (*time-series*). Akibatnya, interpolasi visual garis memberikan ilusi tren kontinu yang menyesatkan evaluator.
4. **Cacat Antarmuka *Sticky Table Header* (Header Hilang Saat Bergulir)**:
   Saat tabel yang memuat ratusan baris di-scroll ke bawah, elemen `<thead>` ikut tergulung ke atas layar. Pengguna kehilangan label kolom dan terpaksa melakukan scroll bolak-balik untuk membaca atribut data.
5. **Pemusnahan Rekam Jejak (*Destructive Overwrite* pada Perpanjangan)**:
   Ketika masa berlaku sertifikat habis dan diperpanjang, aksi edit form langsung menimpa nomor sertifikat, tanggal, dan tautan PDF lama. Riwayat audit historis sertifikasi masa lalu hilang tanpa jejak, melanggar prinsip *non-repudiation* audit mutu ISO 9001.
6. **Ambiguitas Domain: Ketiadaan Pembeda Pelatihan vs Sertifikasi Berdurasi**:
   Prototipe lama mencampuradukkan kegiatan seminar/pelatihan biasa dengan sertifikasi kompetensi formal. Padahal di PT PLN NPS, **Pelatihan Internal bersifat Non-Expired**, sedangkan **Sertifikasi Regulasi memiliki masa berlaku tegas 3 atau 5 Tahun**.
7. **Ketiadaan Validasi Anti-Duplikasi pada Ingesti Data Masif**:
   Sistem tidak memiliki mekanisme verifikasi multi-parameter. Pengunggahan file Excel berkali-kali menciptakan ratusan entri identik yang merusak integritas analitik.
8. **Ketiadaan Sistem Notifikasi Proaktif (Zero Automation)**:
   Staf administrasi TDC diwajibkan melakukan penyisiran visual baris demi baris setiap hari untuk mendeteksi pegawai yang akan expired, rentan terhadap *human error* kelalaian penganggaran diklat.

### 1.3 Matriks Lompatan Rekayasa: Before (UNESA) vs After (Tim ITS)

| No | Dimensi Rekayasa | Prototipe Sains Data UNESA (`Before`) | Sistem Produksi Tim Teknik Komputer ITS (`After`) | Sumber Daya Kode SSOT |
| :--- | :--- | :--- | :--- | :--- |
| **1** | **Pola Arsitektur Perangkat Lunak** | File HTML statis tunggal monolitik; logika bisnis dan state bercampur di DOM browser. | Pola **Model-View-Controller (MVC) Murni** dengan segregasi tegas antara UI Presentation, Business Logic Controllers/Services, dan Database Persistence. | [main.py](file:///c:/Users/lenovo/Downloads/Project%20Magang%20PLN/Program%201/main.py), [`Blueprint_Tracking_MVC_PLN_NPS.md`](file:///c:/Users/lenovo/Downloads/Project%20Magang%20PLN/Program%201/Blueprint_Tracking_MVC_PLN_NPS.md) |
| **2** | **Segregasi Otorisasi & Peran Pengguna** | 3 Aktor primitif (`Admin`, `Staff`, `Viewer`). Role hanya dicocokkan via string lokal tanpa verifikasi otentikasi token. | **4 Aktor Terpisah secara Kriptografis**: `Admin TDC`, `Staff TDC`, `Manajemen` **[AKTOR BARU]**, dan `Viewer`. Pengelolaan Kode Jabatan dikunci eksklusif untuk Admin TDC. | [services/auth_service.py](file:///c:/Users/lenovo/Downloads/Project%20Magang%20PLN/Program%201/services/auth_service.py), [services/rbac_middleware.py](file:///c:/Users/lenovo/Downloads/Project%20Magang%20PLN/Program%201/services/rbac_middleware.py) |
| **3** | **Persistensi Data & Normalisasi** | Memory array global JavaScript (`window.data`); hilang seketika saat tab browser ditutup. | **Relational Database Management System (RDBMS) MySQL 8.0 & Neon PostgreSQL** ternormalisasi 3NF dengan integritas referensial foreign key dan audit trail. | [database_schema.sql](file:///c:/Users/lenovo/Downloads/Project%20Magang%20PLN/Program%201/database_schema.sql), [models/](file:///c:/Users/lenovo/Downloads/Project%20Magang%20PLN/Program%201/models/) |
| **4** | **Integritas Siklus Hidup Perpanjangan** | *Destructive Overwrite*; data dan berkas PDF lama tertimpa permanen (*loss of audit history*). | **Transaksi ACID Atomik** (`BEGIN -> INSERT riwayat_sertifikasi -> UPDATE sertifikasi -> COMMIT/ROLLBACK`); rekam jejak sertifikat dan pointer scan PDF lama tetap utuh sepanjang masa (*immutable audit trail*). | [services/sertifikasi_service.py](file:///c:/Users/lenovo/Downloads/Project%20Magang%20PLN/Program%201/services/sertifikasi_service.py#L447-L573) |
| **5** | **Visualisasi Analitik Eksekutif** | *Line Chart* kontinu yang membingungkan; tabel data 500+ baris terbuka penuh secara default. | **Bar Chart & Donut Chart SVG Standalone** per tahun berbasis status Hijau-Kuning-Merah. Tabel rincian disembunyikan secara default (`hide_detail_table_by_default = True`) dengan tombol toggle **`"Lihat Detail"`**. | [public/js/features/dashboard.js](file:///c:/Users/lenovo/Downloads/Project%20Magang%20PLN/Program%201/public/js/features/dashboard.js), [public/js/ui/charts.js](file:///c:/Users/lenovo/Downloads/Project%20Magang%20PLN/Program%201/public/js/ui/charts.js) |
| **6** | **Ergonomi Tabel Data (UX)** | Header tabel hilang saat digulir ke bawah (*broken sticky table*). | Perbaikan CSS *Sticky Header Engine* (`border-collapse: separate; border-spacing: 0; position: sticky; top: 0; z-index: 20`) dengan scrolling halus di dalam container terbatas. | [public/css/components.css](file:///c:/Users/lenovo/Downloads/Project%20Magang%20PLN/Program%201/public/css/components.css#L396-L405) |
| **7** | **Mekanisme Bulk Data Ingestion** | Input manual baris demi baris via form; rentan duplikasi dan salah ketik. | **Engine Bulk Import Excel In-Memory** (`openpyxl` + `io.BytesIO`) dengan Template Baku 10 Kolom, Dry-Run Simulation, dan Deduplikasi 4 Parameter `[Nama + NID + Judul + Tahun]`. | [services/import_service.py](file:///c:/Users/lenovo/Downloads/Project%20Magang%20PLN/Program%201/services/import_service.py), [controllers/bulk_import_controller.py](file:///c:/Users/lenovo/Downloads/Project%20Magang%20PLN/Program%201/controllers/bulk_import_controller.py) |
| **8** | **Automasi Notifikasi Kepatuhan** | Nol notifikasi; ketergantungan 100% pada penyisiran manual staf TDC. | **Email Daemon Otomatis Terjadwal Dual-Tier (`H-60` & `H-30`)** via SMTP Korporat resmi (`@plnnusantarapower.co.id`) + **CC Otomatis ke Tim Perencanaan TDC** (`perencanaan.tdc@plnnusantarapower.co.id`) dengan proteksi idempoten anti-spam. | [services/email_service.py](file:///c:/Users/lenovo/Downloads/Project%20Magang%20PLN/Program%201/services/email_service.py), [controllers/email_controller.py](file:///c:/Users/lenovo/Downloads/Project%20Magang%20PLN/Program%201/controllers/email_controller.py) |

---

## BAB 2: Transformasi Arsitektur Model-View-Controller (MVC) Murni & Kontrak Loop-Back Validation

### 2.1 Pembedahan Struktur Layer View -> Controller -> Model
Sistem direkayasa ulang dengan mematuhi secara ketat pemisahan tanggung jawab (*Separation of Concerns*) berbasis pola arsitektur **Model-View-Controller (MVC) Murni**:

```mermaid
flowchart TD
    subgraph Layer_View ["1. LAPISAN VIEW (Presentation Layer)"]
        V1["Web Views: index.html, public/js/"]
        V2["Modals: SertifikasiModalView, RiwayatModalView"]
        V3["Dashboards: ManajemenDashboardView, AdminView"]
        V4["Import Dropzone & Reporting Components"]
    end

    subgraph Layer_Controller ["2. LAPISAN CONTROLLER & SERVICES (Business Logic)"]
        C1["controllers/auth_controller.py"]
        C2["controllers/sertifikasi_controller.py"]
        C3["controllers/bulk_import_controller.py"]
        C4["controllers/email_controller.py"]
        S1["services/auth_service.py & rbac_middleware.py"]
        S2["services/sertifikasi_service.py"]
        S3["services/import_service.py"]
        S4["services/file_ingest_service.py & dokumen_service.py"]
    end

    subgraph Layer_Model ["3. LAPISAN MODEL & PERSISTENCE (Data Layer)"]
        M1["models/user.py & models/pegawai.py"]
        M2["models/jabatan.py & models/master_sertifikasi.py"]
        M3["models/sertifikasi.py & models/riwayat_sertifikasi.py"]
        M4["models/pelatihan.py & models/email_log.py"]
        M5["database_schema.sql (RDBMS MySQL 8.0 / PostgreSQL)"]
    end

    V1 -->|HTTP POST/GET/PUT Payload| C1
    V2 -->|Form Submission / File Upload| C2
    V4 -->|Excel / Multipart Ingestion| C3
    
    C1 <--> S1
    C2 <--> S2
    C3 <--> S3
    C4 <--> S4

    S1 <--> M1
    S2 <--> M2
    S2 <--> M3
    S3 <--> M4
    S4 <--> M5

    C2 -.->|Loop-Back Error Response HTTP 400/409/422| V2
    C3 -.->|Loop-Back Error Matrix| V4
    C1 -.->|Loop-Back Auth Failure HTTP 401/429| V1
```

1. **Lapisan View (`views/` & `public/`)**:
   - `views/index.html`: Antarmuka *Single-Page Application (SPA)* berbasis HTML5 semantik dan *Custom CSS Tokens*.
   - `public/js/core/`: Menyediakan modul state management ([`store.js`](file:///c:/Users/lenovo/Downloads/Project%20Magang%20PLN/Program%201/public/js/core/store.js)), network abstraction ([`api.js`](file:///c:/Users/lenovo/Downloads/Project%20Magang%20PLN/Program%201/public/js/core/api.js)), session controller ([`session.js`](file:///c:/Users/lenovo/Downloads/Project%20Magang%20PLN/Program%201/public/js/core/session.js)), dan deklarasi event listener ([`actions.js`](file:///c:/Users/lenovo/Downloads/Project%20Magang%20PLN/Program%201/public/js/core/actions.js)).
   - `public/js/features/`: Modul antarmuka fungsional granular untuk masing-masing domain (dashboard, sertifikasi, pegawai, importer, email, riwayat).
   - View **dilarang keras** memanipulasi kueri SQL atau mengeksekusi logika validasi integritas data primer secara sepihak.
2. **Lapisan Controller & Services (`controllers/` & `services/`)**:
   - `controllers/*`: Berfungsi sebagai API gateway router, menangani de-serialisasi HTTP request, eksekusi middleware security/RBAC guard, dan memetakan output ke HTTP status code yang sesuai.
   - `services/*`: Pusat gravitasi logika bisnis (*domain logic engine*). Menjalankan kalkulasi durasi, pengelolaan hash password, penguncian transaksi basis data (*concurrency control*), validasi MIME type berkas, hingga orkestrasi sesi SMTP.
3. **Lapisan Model (`models/` & `database_schema.sql`)**:
   - Mengimplementasikan Object Relational Mapping (ORM) via SQLAlchemy 2.0 yang memetakan ke-8 tabel inti relasional.
   - Bertanggung jawab mempertahankan aturan integritas referensial tingkat basis data, foreign key cascade/restrict, unique index multi-kolom, serta eksekusi DDL.

### 2.2 Mekanisme Kontrak Loop-Back Validation
Dalam arsitektur perangkat lunak enterprise, input tidak valid tidak boleh sekadar melempar generic exception 500 (*internal server error*). Sistem ini mengimplementasikan **Kontrak Validasi Loop-Back**.

Setiap kegagalan verifikasi pada lapisan Controller atau Service dicegat sebelum menyentuh lapisan basis data Model, lalu dikemas ke dalam objek JSON terstruktur dengan jejak telemetri `mvc_trace`:

```json
{
  "status": "error",
  "error_code": "INVALID_DATE_FORMAT",
  "message": "Format tanggal '15/10/2026' tidak valid. Gunakan format YYYY-MM-DD.",
  "mvc_trace": {
    "view_origin": "SertifikasiModalView",
    "controller": "SertifikasiController",
    "model_queried": "None",
    "loop_back_view": "SertifikasiModalView"
  }
}
```

Jalur ini memastikan bahwa:
1. Beban komputasi basis data terlindungi dari input sampah (*garbage data protection*).
2. UI Presentation Layer (`public/js/core/api.js` dan modul modal) menerima arahan pasti mengenai komponen input mana yang harus difokuskan kembali (`loop_back_view`) lengkap dengan pesan peringatan berbahasa Indonesia yang jelas.

---

## BAB 3: Tata Kelola Keamanan, Autentikasi Bcrypt + JWT, & Segregasi RBAC 4 Aktor

### 3.1 Arsitektur Autentikasi & Verifikasi Kredensial
Alur autentikasi direkayasa di dalam [controllers/auth_controller.py](file:///c:/Users/lenovo/Downloads/Project%20Magang%20PLN/Program%201/controllers/auth_controller.py) dan [services/auth_service.py](file:///c:/Users/lenovo/Downloads/Project%20Magang%20PLN/Program%201/services/auth_service.py) (mengacu pada diagram arsitektur `diagram_aset/mvc_1_auth_login.png`):

```mermaid
sequenceDiagram
    autonumber
    actor Pegawai as Pengguna (Aktor)
    participant V as View (LoginView)
    participant C as Controller (AuthController)
    participant S as Service (AuthService)
    participant M as Model (UserModel / PegawaiModel)
    participant DB as Basis Data (MySQL 8.0)

    Pegawai->>V: Input NID & Password
    V->>C: POST /api/auth/login {username_nid, password}
    C->>S: check_login_rate_limit(nid, client_ip)
    alt Percobaan Gagal > 5 Kali (15 Menit)
        S-->>C: Raise HTTPException 429 (Too Many Requests)
        C-->>V: Loop-back HTTP 429 + Retry-After
    end
    C->>M: fetch_user_by_nid(username_nid)
    M->>DB: SELECT u.*, p.*, j.* FROM users u JOIN pegawai p ...
    DB-->>M: Return baris data pengguna
    alt Akun Tidak Ditemukan / Non-Aktif
        M-->>C: None / is_active = 0
        C-->>V: Loop-back HTTP 401 ("Kredensial tidak valid")
    end
    C->>S: verify_password(plain_password, password_hash)
    alt Hash Bcrypt Cocok
        S->>M: record_login_attempt(nid, ip, sukses=True)
        S->>M: mark_last_login(id_user)
        S->>C: create_access_token(user_record) -> JWT Token
        C-->>V: HTTP 200 {access_token, role, target_view, permissions}
        V->>Pegawai: Arahkan ke Target Dashboard View Sesuai Role
    else Hash Password Salah
        S->>M: record_login_attempt(nid, ip, sukses=False)
        C-->>V: Loop-back HTTP 401 ("NID atau Password salah")
    end
```

### 3.2 Kriptografi Password Bcrypt & Struktur Payload JWT
Sistem menerapkan standar enkripsi adaptif satu arah (*one-way salted hash*) menggunakan library `bcrypt`:
$$\text{Hash} = \text{Bcrypt}(\text{password}, \text{cost\_factor} = 12)$$
Penggunaan *cost factor 12* ($2^{12} = 4.096$ putaran komputasi) menjamin ketahanan terhadap serangan perangkat keras berkecepatan tinggi (*GPU brute-force/ASIC cracking*) dengan waktu komputasi optimal sekitar 250–350 ms per verifikasi.

Setelah kredensial terbukti valid, sistem menerbitkan **JSON Web Token (JWT)** beralgoritma `HS256` dengan masa aktif $12\text{ jam}$ (`JWT_EXPIRE_HOURS = 12`). Payload JWT dirancang kaya data untuk meminimalkan beban kueri berulang ke database:

```json
{
  "sub": "9510004D",
  "id_user": 1,
  "id_pegawai": 1,
  "nid": "9510004D",
  "nama_lengkap": "Budi Santoso",
  "email_korporat": "budi.santoso@plnnusantarapower.co.id",
  "unit_kerja": "Divisi TDC Surabaya",
  "kode_jabatan": "ENG-KIT-01",
  "nama_jabatan": "Senior Specialist Pemeliharaan Turbin",
  "role": "admin",
  "target_view": "AdminDashboardView",
  "pv": "8f3b2a1c0e9d",
  "iat": 1771142400,
  "exp": 1771185600
}
```

#### Mekanisme Password Version (`pv`) & Live Account Invalidation
Kelemahan umum JWT adalah kesulitan mencabut (*revoke*) token yang telah beredar sebelum masa kedaluwarsanya habis. Tim ITS mengimplementasikan mekanisme **Password Version (`pv`)**:
$$\text{pv} = \text{SHA-256}(\text{password\_hash})[0:12]$$
Pada modul [services/rbac_middleware.py](file:///c:/Users/lenovo/Downloads/Project%20Magang%20PLN/Program%201/services/rbac_middleware.py#L58-L115), setiap request diverifikasi melalui fungsi `_live_account()` dengan cache instan *thread-safe* selama $20\text{ detik}$ (`_LIVE_CACHE`). Jika seorang administrator me-reset password atau menonaktifkan akun seorang staf, nilai `pv` atau status `is_active` di database seketika berubah. Pada request berikutnya, sistem mendeteksi ketidakcocokan nilai `pv` token dengan database dan langsung melempar `HTTP 401 Unauthorized` ("Password akun telah diganti. Silakan login kembali."). Sesi lama gugur seketika tanpa perlu membebani database dengan kueri per-milidetik.

### 3.3 Mitigasi Brute-Force via Tabel `login_attempt`
Untuk mencegah serangan *credential stuffing* dan *dictionary brute-force*, modul [services/auth_service.py](file:///c:/Users/lenovo/Downloads/Project%20Magang%20PLN/Program%201/services/auth_service.py#L253-L309) mengelola tabel `login_attempt` dengan batasan:
- Ambang batas kegagalan NID: Maksimal $5\text{ kali}$ kegagalan (`LOGIN_MAX_FAILS_PER_NID = 5`).
- Ambang batas kegagalan IP: Maksimal $20\text{ kali}$ kegagalan (`LOGIN_MAX_FAILS_PER_IP = 20`).
- Jendela waktu evaluasi: $15\text{ menit}$ (`LOGIN_WINDOW_MINUTES = 15`).

Bila ambang batas terlampaui, request langsung dipotong oleh Controller dengan melempar `HTTP 429 Too Many Requests` disertai header HTTP `Retry-After: 900`. Ketika pengguna berhasil login dengan benar, seluruh rekam jejak kegagalan untuk NID tersebut otomatis dibersihkan (`db.delete()`), dan catatan yang berusia lebih dari 24 jam dipangkas agar tabel tetap ramping.

### 3.4 Matriks Otorisasi Segregasi 4 Peran Aktor (Role-Based Access Control)
Sistem membagi batas kewenangan secara ketat ke dalam 4 aktor operasional:

| Fitur / Kapabilitas Sistem | Admin TDC | Staff TDC | Manajemen [AKTOR BARU] | Viewer (Pegawai) |
| :--- | :---: | :---: | :---: | :---: |
| **Login Kredensial & Profil Pribadi** | Ya | Ya | Ya | Ya |
| **Lihat Sertifikat & Pelatihan Milik Sendiri** | Ya | Ya | Ya | Ya |
| **Unduh Berkas Scan PDF Pribadi** | Ya | Ya | Ya | Ya |
| **Pencarian & Rekap Seluruh Data Personil** | Ya | Ya | Ya (Rekap Eksekutif) | **Ditolak (403)** |
| **Operasional CRUD Pegawai & Sertifikasi** | Ya | Ya | **Ditolak (403)** | **Ditolak (403)** |
| **Eksekusi Transaksi Perpanjangan Sertifikat** | Ya | Ya | **Ditolak (403)** | **Ditolak (403)** |
| **Unggah Scan PDF & Ganti Berkas** | Ya | Ya | **Ditolak (403)** | **Ditolak (403)** |
| **Bulk Import Data Excel & Download Template** | Ya | Ya | **Ditolak (403)** | **Ditolak (403)** |
| **Trigger Pengingat Notifikasi Email Manual** | Ya | Ya | **Ditolak (403)** | **Ditolak (403)** |
| **Dashboard Eksekutif (Bar & Donut Chart)** | Ya | Ya | **Ya (Default Landing)** | **Ditolak (403)** |
| **Kelola Master Jenis Sertifikasi (3/5 Thn)** | Ya | Ya | **Ditolak (403)** | **Ditolak (403)** |
| **Manajemen Akun User & Reset Password** | Ya | **Ditolak (403)** | **Ditolak (403)** | **Ditolak (403)** |
| **Kelola Master Kode Jabatan (CRUD)** | **Eksklusif Admin** | **Ditolak (403)** | **Ditolak (403)** | **Ditolak (403)** |

#### Isolasi Data Tingkat Baris (*Row-Level Security*) untuk Viewer
Untuk peran `viewer`, middleware menyuntikkan fungsi pengaman [assert_viewer_self_access](file:///c:/Users/lenovo/Downloads/Project%20Magang%20PLN/Program%201/services/rbac_middleware.py#L169-L186):
```python
def assert_viewer_self_access(current_user: Dict[str, Any], target_id_pegawai: int) -> None:
    if current_user.get("role") == "viewer" and int(current_user.get("id_pegawai", -1)) != int(target_id_pegawai):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "status": "forbidden",
                "message": "Akses ditolak: Sebagai Viewer (Pegawai), Anda hanya dapat mengakses data sertifikasi milik Anda sendiri.",
                "mvc_trace": {
                    "controller": "RoleMiddleware.assert_viewer_self_access",
                    "loop_back_view": "ViewerProfileView"
                }
            }
        )
```
Hal ini mencegah celah keamanan *Insecure Direct Object Reference (IDOR)*, di mana seorang pegawai biasa mencoba mengintip atau mengunduh sertifikat milik pegawai lain melalui modifikasi parameter ID pada URL/API.

#### Penguncian Eksklusif Fitur Kelola Kode Jabatan
Sesuai arahan mutlak mentor TDC (Mas Risanto), struktur formasi jabatan adalah domain tata kelola tertinggi organisasi. Oleh karena itu, endpoint `/api/jabatan/*` pada [controllers/master_controller.py](file:///c:/Users/lenovo/Downloads/Project%20Magang%20PLN/Program%201/controllers/master_controller.py) diproteksi menggunakan guard `require_admin`:
```python
@router.post("/jabatan", dependencies=[Depends(require_admin)])
def create_jabatan(payload: JabatanCreateSchema):
    ...
```
Apabila aktor dengan role `staff`, `manajemen`, atau `viewer` mencoba mengirimkan request HTTP POST/PUT/DELETE terhadap tabel `kode_jabatan`, middleware secara otomatis menolak request dengan status `HTTP 403 Forbidden` dan mengembalikan jejak `mvc_trace` ke View asal tanpa mengeksekusi kueri apa pun ke basis data.

---

## BAB 4: Rekayasa Basis Data Relasional 8 Tabel (3NF) & Integritas Referensial

### 4.1 Arsitektur Skema Relasional 8 Tabel Inti & Tabel Audit
Berdasarkan berkas DDL [database_schema.sql](file:///c:/Users/lenovo/Downloads/Project%20Magang%20PLN/Program%201/database_schema.sql) dan implementasi modul ORM [models/](file:///c:/Users/lenovo/Downloads/Project%20Magang%20PLN/Program%201/models/), struktur basis data dibangun memenuhi kaidah Normalisasi Bentuk Ketiga (Third Normal Form / 3NF) guna menjamin tidak adanya anomali insersi, anomali update, maupun anomali penghapusan data.

```mermaid
erDiagram
    KODE_JABATAN ||--o{ PEGAWAI : "memiliki (RESTRICT)"
    PEGAWAI ||--o| USERS : "memiliki akun (CASCADE)"
    PEGAWAI ||--o{ SERTIFIKASI : "memiliki sertifikat (CASCADE)"
    PEGAWAI ||--o{ PELATIHAN : "mengikuti pelatihan (CASCADE)"
    PEGAWAI ||--o{ RIWAYAT_SERTIFIKASI : "memiliki riwayat (CASCADE)"
    PEGAWAI ||--o{ LOG_NOTIFIKASI_EMAIL : "menerima email (CASCADE)"
    MASTER_JENIS_SERTIFIKASI ||--o{ SERTIFIKASI : "standar durasi 3/5 thn (RESTRICT)"
    MASTER_JENIS_SERTIFIKASI ||--o{ RIWAYAT_SERTIFIKASI : "referensi jenis (RESTRICT)"
    SERTIFIKASI ||--o{ RIWAYAT_SERTIFIKASI : "arsip perpanjangan (CASCADE)"
    SERTIFIKASI ||--o{ LOG_NOTIFIKASI_EMAIL : "objek monitoring (CASCADE)"
    DOKUMEN ||--o| SERTIFIKASI : "pointer berkas scan"
    DOKUMEN ||--o| RIWAYAT_SERTIFIKASI : "pointer scan lama"

    KODE_JABATAN {
        int id_jabatan PK
        string kode_jabatan UK
        string nama_jabatan
        string divisi_unit
        string level_struktural
    }

    PEGAWAI {
        int id_pegawai PK
        string nid UK
        string nama_lengkap
        int id_jabatan FK
        string email_korporat UK
        string unit_kerja
        boolean status_aktif
    }

    USERS {
        int id_user PK
        int id_pegawai FK,UK
        string username_nid UK
        string password_hash
        enum role "admin, staff, manajemen, viewer"
        boolean is_active
    }

    MASTER_JENIS_SERTIFIKASI {
        int id_jenis_sertifikasi PK
        string kode_sertifikasi UK
        string nama_sertifikasi
        tinyint masa_berlaku_tahun "3 atau 5"
        string lembaga_penerbit
        string kategori_bidang
    }

    SERTIFIKASI {
        int id_sertifikasi PK
        int id_pegawai FK
        int id_jenis_sertifikasi FK
        string nomor_sertifikat
        string judul_sertifikasi
        year tahun_sertifikasi
        date tgl_terbit
        date tgl_expired
        enum status_masa_berlaku "AKTIF, WARNING, EXPIRED"
        int perpanjangan_ke
        string file_pdf_path
        int id_dokumen FK
    }

    RIWAYAT_SERTIFIKASI {
        int id_riwayat PK
        int id_sertifikasi_asal FK
        int id_pegawai FK
        int id_jenis_sertifikasi FK
        string nomor_sertifikat_lama
        string judul_sertifikasi_lama
        year tahun_sertifikasi_lama
        date tgl_terbit_lama
        date tgl_expired_lama
        string file_pdf_lama_path
        int id_dokumen FK
        timestamp archived_at
    }

    PELATIHAN {
        int id_pelatihan PK
        int id_pegawai FK
        string judul_pelatihan
        string penyelenggara
        year tahun_pelaksanaan
        date tgl_mulai
        date tgl_selesai
        string file_sertifikat_path
        boolean is_non_expired "Selalu 1"
    }

    LOG_NOTIFIKASI_EMAIL {
        int id_notifikasi PK
        int id_sertifikasi FK
        int id_pegawai FK
        string email_tujuan
        string cc_tim_perencanaan
        string tipe_pengingat "H-60, H-30, H-7, EXPIRED"
        string periode_key UK
        enum status_kirim "SENT, FAILED, PENDING"
        timestamp waktu_kirim
    }
```

### 4.2 Analisis Rasionalitas Constraint & Kebijakan Integritas Relasional
1. **Constraint `email_korporat VARCHAR(150) NOT NULL UNIQUE` pada Tabel `pegawai`**:
   - Kolom ini ditetapkan wajib terisi (`NOT NULL`) karena seluruh sistem automasi peringatan dini masa berlaku sertifikasi bersandar mutlak pada jalur komunikasi surat elektronik resmi korporat PLN (`@plnnusantarapower.co.id`).
   - Sifat `UNIQUE` mencegah anomali di mana dua personil berbeda didaftarkan dengan satu alamat email yang sama, yang dapat memicu kebocoran informasi sertifikasi kompetensi antarpegawai.
2. **Kebijakan Foreign Key `ON DELETE RESTRICT` pada `kode_jabatan` vs `CASCADE` pada Entitas Anak**:
   - Relasi antara `pegawai` dan `kode_jabatan` dikonfigurasi dengan aturan `RESTRICT`. Sebuah entri kode jabatan dilarang keras dihapus dari sistem apabila masih terdapat pegawai aktif yang terikat pada jabatan tersebut. Hal ini mencegah terciptanya *orphan records* data pegawai tanpa struktur divisi organisasi.
   - Sebaliknya, relasi antara `pegawai` dengan `sertifikasi`, `pelatihan`, dan `users` menggunakan aturan `ON DELETE CASCADE`. Jika seorang pegawai secara hukum dinonaktifkan dan dihapus dari master sistem, seluruh relasi otentikasi akun dan portofolio sertifikasinya ikut dibersihkan secara konsisten.
3. **Pencegahan Anomali Duplikasi Multi-Kolom (*Composite Unique Constraint*)**:
   - Pada tabel `sertifikasi`, diterapkan kunci unik komposit:
     ```sql
     UNIQUE KEY uq_sertifikasi_dedup (id_pegawai, judul_sertifikasi, tahun_sertifikasi)
     ```
   - Pada tabel `pelatihan`, diterapkan kunci unik komposit:
     ```sql
     UNIQUE KEY uq_pelatihan_dedup (id_pegawai, judul_pelatihan, tahun_pelaksanaan)
     ```
   Aturan ini menjamin di level terendah database bahwa seorang pegawai tidak dapat memiliki dua entri sertifikasi atau pelatihan yang berjudul sama persis pada tahun pelaksanaan yang sama.

### 4.3 Struktur Tabel Pendukung Audit & Kinerja Sistem
Selain 8 tabel operasional, sistem dilengkapi 4 tabel penunjang kelas enterprise:
- **`dokumen`**: Menyimpan berkas scan sertifikat digital dalam bentuk biner terkompresi (`BYTEA` / `LONGBLOB`) berversi, dilengkapi atribut `sha256_hash`, ukuran berkas asli, ukuran terkompresi, dan waktu unggah.
- **`audit_log`**: Mencatat setiap mutasi data (aksi, nama entitas, ID referensi, aktor pengguna, alamat IP, timestamp) untuk keperluan pemenuhan audit kepatuhan ISO 27001 dan audit regulasi ketenagalistrikan.
- **`login_attempt`**: Menyimpan log percobaan autentikasi untuk memicu mekanisme rate limiting dan proteksi brute force.
- **`kpi_snapshot`**: Menyimpan histori bulanan tingkat kepatuhan sertifikasi (`kepatuhan_pct`) sebagai sumber data grafik tren garis mini (*sparkline*) pada Dashboard Eksekutif.

---

## BAB 5: Logika Durasi Dinamis — Pemisahan Tegas Pelatihan (Non-Expired) vs Sertifikasi Regulasi (3 & 5 Tahun)

### 5.1 Perbedaan Domain Bisnis: Pelatihan vs Sertifikasi Kompetensi
Berdasarkan hasil wawancara mendalam bersama Tim Divisi TDC, sistem ini memisahkan secara tegas dua domain kegiatan pengembangan kompetensi:

1. **Kegiatan Pelatihan / Diklat Internal (`pelatihan`)**:
   - Merupakan kursus teknis, workshop pembinaan, seminar keilmuan, atau pelatihan *in-house* yang bertujuan meningkatkan kapasitas teknis (*upskilling/reskilling*).
   - Karakteristik bisnis: **Tidak Memiliki Tanggal Kadaluarsa** (*Lifetime Record*).
   - Skema basis data mematok nilai bendera konstan: `is_non_expired = 1` dan tidak memerlukan kalkulasi tanggal kadaluarsa.
2. **Sertifikasi Regulasi Ketenagalistrikan (`sertifikasi`)**:
   - Merupakan sertifikasi lisensi kompetensi formal yang diterbitkan oleh instansi otoritas resmi (DJK ESDM, Kemnaker RI, BNSP) atau pabrikan manufaktur (*OEM Turbin/Generator*).
   - Karakteristik bisnis: **Memiliki Masa Berlaku Terbatas Secara Hukum**.
   - Masa berlaku tidak boleh diisi secara sembarang oleh pengguna, melainkan harus mengacu secara otomatis ke atribut `masa_berlaku_tahun` pada entitas [master_jenis_sertifikasi](file:///c:/Users/lenovo/Downloads/Project%20Magang%20PLN/Program%201/models/master_sertifikasi.py) yang bernilai pasti: **3 Tahun** (misal: Sertifikasi K3, Operator Boiler) atau **5 Tahun** (misal: Sertifikasi Operator Pembangkit Thermal DJK).

```mermaid
graph LR
    subgraph Input_Kegiatan ["Input Kegiatan Pegawai"]
        A[Data Mentah Input] --> B{Kategori Data?}
    end

    subgraph Domain_Pelatihan ["Domain Pelatihan"]
        B -->|Kategori PELATIHAN| C[Tabel: pelatihan]
        C --> D["is_non_expired = 1<br>Tanpa tgl_expired<br>Status: Selalu Valid"]
    end

    subgraph Domain_Sertifikasi ["Domain Sertifikasi"]
        B -->|Kategori SERTIFIKASI| E[Lookup: master_jenis_sertifikasi]
        E --> F["Ambil masa_berlaku_tahun (3 / 5 Tahun)"]
        F --> G["Hitung tgl_expired = add_years_safely(tgl_terbit, durasi)"]
        G --> H["Evaluasi Delta Hari vs Zona Waktu WIB"]
        H --> I["Klasifikasi Status: AKTIF / WARNING / EXPIRED"]
        I --> J[Tabel: sertifikasi]
    end
```

### 5.2 Formulasi Matematika & Penanganan Tahun Kabisat (`add_years_safely`)
Perhitungan tanggal kadaluarsa sertifikasi tidak boleh menggunakan estimasi perkalian hari biasa ($3 \times 365 = 1095\text{ hari}$), karena akan menghasilkan deviasi akumulasi akibat keberadaan tahun kabisat (*leap years*).

Modul [services/sertifikasi_service.py](file:///c:/Users/lenovo/Downloads/Project%20Magang%20PLN/Program%201/services/sertifikasi_service.py#L31-L38) mengimplementasikan fungsi tahan kabisat `add_years_safely(d, years)`:
$$t_{\text{expired}} = f(t_{\text{terbit}}, \Delta y)$$

Secara prosedural:
$$\text{add\_years\_safely}(D, Y) = \begin{cases} 
(D.\text{year} + Y, D.\text{month}, D.\text{day}) & \text{jika tanggal valid} \\
(D.\text{year} + Y, 2, 28) & \text{jika } D = \text{29 Februari dan tahun target bukan kabisat}
\end{cases}$$

Kode implementasi Python:
```python
def add_years_safely(d: date, years: int) -> date:
    """Menambahkan sejumlah tahun (3 atau 5 tahun) ke tanggal terbit dengan penanganan tahun kabisat."""
    try:
        return d.replace(year=d.year + years)
    except ValueError:
        # 29 Februari ditambah ke tahun non-kabisat -> 28 Februari
        return d.replace(month=2, day=28, year=d.year + years)
```

### 5.3 Algoritma Penentuan Status Masa Berlaku Berbasis Waktu Indonesia Barat (WIB)
Status masa berlaku dihitung secara dinamis pada saat kueri dijalankan terhadap tanggal referensi hari ini berbasis zona waktu resmi operasional kantor pusat PT PLN NPS di Surabaya, yaitu **Waktu Indonesia Barat (WIB / UTC+7)**:
$$\Delta d = t_{\text{expired}} - t_{\text{today}}^{\text{WIB}}$$

Klasifikasi warna dan status indikator dieksekusi dengan kriteria:
$$\text{Status}(\Delta d) = \begin{cases} 
\text{AKTIF (Hijau, \#16A34A)} & \text{jika } \Delta d > 60\text{ hari} \\
\text{WARNING (Kuning, \#EAB308)} & \text{jika } 0 \le \Delta d \le 60\text{ hari (Jendela H-60 s/d H-0)} \\
\text{EXPIRED (Merah, \#DC2626)} & \text{jika } \Delta d < 0\text{ hari (Telah Melewati Batas)}
\end{cases}$$

Implementasi pada kode sumber:
```python
STATUS_WARNING_DAYS = 60
WARNA = {"AKTIF": "#16A34A", "WARNING": "#EAB308", "EXPIRED": "#DC2626"}

def status_from_days(sisa_hari: int) -> Tuple[str, str]:
    if sisa_hari < 0:
        return "EXPIRED", WARNA["EXPIRED"]
    if sisa_hari <= STATUS_WARNING_DAYS:
        return "WARNING", WARNA["WARNING"]
    return "AKTIF", WARNA["AKTIF"]
```

Dengan logika ini, ketika sertifikat seorang teknisi turbin memasuki rentang 60 hari sebelum kadaluarsa, warnanya seketika berubah menjadi kuning tanpa perlu intervensi staf manual, secara otomatis memicu antrean pada Dashboard dan sistem pengingat email.

---

## BAB 6: Transaksi Database ACID Perpanjangan Sertifikat & Proteksi Riwayat (`riwayat_sertifikasi`)

### 6.1 Kegagalan Prototipe Lama vs Prinsip Rekam Jejak Abadi
Pada prototipe warisan tim UNESA, perpanjangan sertifikat dieksekusi melalui operasi HTTP `PUT /sertifikasi/{id}` yang langsung menimpa data lama (*destructive update*):
```sql
-- PROTOKOL LAMA UNESA (CACAT FATAL): Rekam jejak lama musnah seketika
UPDATE sertifikasi 
SET nomor_sertifikat = 'NO-BARU-2026', tgl_terbit = '2026-05-10', file_pdf_path = 'scan_baru.pdf'
WHERE id_sertifikasi = 105;
```
Ketika auditor eksternal ISO atau inspektur ketenagalistrikan DJK ESDM melakukan audit rekam jejak pelatihan seorang supervisor pembangkit untuk tahun 2021 atau 2023, data masa lalu tersebut telah hilang terhapus.

Tim ITS merekayasa ulang alur perpanjangan menjadi **Transaksi Database Berstandar ACID (Atomicity, Consistency, Isolation, Durability)** melalui fungsi [renew_existing_sertifikasi](file:///c:/Users/lenovo/Downloads/Project%20Magang%20PLN/Program%201/services/sertifikasi_service.py#L447-L573) yang memindahkan data lama ke tabel `riwayat_sertifikasi` sebelum memperbarui tabel utama.

### 6.2 Alur Transaksi Atomik Swimlane MVC 2
Alur kerja perpanjangan sertifikat ditunjukkan pada diagram `diagram_aset/mvc_2_sertifikasi_perpanjangan.png`:

```mermaid
sequenceDiagram
    autonumber
    actor Staf as Staf / Admin TDC
    participant V as View (SertifikasiModalView)
    participant C as Controller (SertifikasiController)
    participant S as Service (SertifikasiService)
    participant DB as Basis Data (RDBMS)
    participant R as View (RiwayatModalView)

    Staf->>V: Klik "Perpanjang" & Masukkan {nomor_baru, tgl_terbit_baru, scan_pdf}
    V->>C: POST /api/sertifikasi/{id}/perpanjang (Multipart / JSON)
    C->>S: renew_existing_sertifikasi(id_sertifikasi, ...)
    Note over S,DB: MEMULAI TRANSAKSI ATOMIK DATABASE (BEGIN TRANSACTION)
    S->>DB: SELECT * FROM sertifikasi WHERE id_sertifikasi = :id FOR UPDATE
    DB-->>S: Return baris aktif saat ini (Kunci Baris Eksklusif)
    alt Tanggal Baru <= Tanggal Periode Lama
        S-->>C: Raise HTTPException 400 ("Tanggal baru harus setelah tanggal lama")
        C-->>V: Loop-back error ke modal
    end
    S->>DB: INSERT INTO riwayat_sertifikasi (id_sertifikasi_asal, id_pegawai, nomor_sertifikat_lama, tgl_terbit_lama, tgl_expired_lama, file_pdf_lama_path, id_dokumen, perpanjangan_ke, archived_at) VALUES (...)
    Note over S,DB: Pointer PDF & Metadata Masa Lalu Resmi Masuk ke Tabel Riwayat
    S->>DB: UPDATE sertifikasi SET nomor_sertifikat = :nomor_baru, tgl_terbit = :tgl_baru, tgl_expired = :tgl_exp_baru, perpanjangan_ke = perpanjangan_ke + 1, id_dokumen = :doc_baru WHERE id_sertifikasi = :id
    S->>DB: INSERT INTO audit_log (aksi='PERPANJANGAN', tabel='Sertifikasi', ...)
    alt Seluruh Operasi Sukses Tanpa Galat
        S->>DB: COMMIT TRANSACTION
        S-->>C: Return {updated_sertifikasi, archived_history}
        C-->>V: HTTP 200 OK (Tutup Modal Input)
        V->>R: Perbarui Tampilan Riwayat (Data Lama Tetap Stay)
    else Terjadi Kesalahan / Integritas Terlanggar
        S->>DB: ROLLBACK TRANSACTION
        S-->>C: Raise HTTPException 503 / 409
        C-->>V: Loop-back error (Kondisi Database Kembali 100% Utuh)
    end
```

### 6.3 Pembuktian Matematis & Logika ACID pada `renew_existing_sertifikasi`
1. **Atomicity (Semua atau Tidak Sama Sekali)**:
   Perpindahan data lama ke `riwayat_sertifikasi` dan pembaruan tabel `sertifikasi` dieksekusi di dalam blok `try...except` tunggal. Jika terjadi crash jaringan atau kegagalan penyimpanan PDF pada langkah ke-4, blok `db.rollback()` seketika dipicu. Sistem tidak akan pernah berada dalam kondisi *setengah terupdate* (data lama terhapus tetapi data baru gagal masuk).
2. **Consistency (Integritas Skema Terjaga)**:
   Operasi insersi ke `riwayat_sertifikasi` memvalidasi integritas foreign key `fk_riwayat_sert` dan `fk_riwayat_pegawai`. Sisa hari dihitung ulang berdasarkan aturan `add_years_safely`, menjaga kekonsistenan status warna di database.
3. **Isolation (Pencegahan *Race Condition* via `SELECT ... FOR UPDATE`)**:
   Untuk mencegah anomali *Lost Updates* ketika dua staf administrasi TDC secara tidak sengaja menekan tombol perpanjangan untuk sertifikat yang sama dalam waktu bersamaan, sistem menerapkan *Pessimistic Concurrency Locking*:
   ```python
   q = db.query(Sertifikasi).filter(Sertifikasi.id_sertifikasi == int(id_sertifikasi))
   if db.bind is not None and db.bind.dialect.name == "postgresql":
       q = q.with_for_update()
   sert_db = q.first()
   ```
   Kueri ini mengunci baris data di level tabel engine RDBMS sampai transaksi selesai (`COMMIT` atau `ROLLBACK`), memaksa transaksi kedua mengantre dan membaca versi data yang telah diperbarui.
4. **Durability (Ketahanan Permanen)**:
   Setelah pernyataan `db.commit()` dijalankan, perubahan dituliskan ke *Write-Ahead Log (WAL)* basis data dan tersimpan permanen di disk non-volatile.

---

## BAB 7: Standarisasi Repositori Berkas Scan PDF & Arsitektur Modular `FileIngestService`

### 7.1 Algoritma Sanitasi Token & Pola Auto-Rename Baku
Untuk mengakhiri fenomena penamaan berkas scan acak yang diunggah staf (seperti `Scan_001.pdf`, `Sertifikat K3 Budi (1).pdf`, atau `New Doc.pdf`), modul [services/file_ingest_service.py](file:///c:/Users/lenovo/Downloads/Project%20Magang%20PLN/Program%201/services/file_ingest_service.py) memberlakukan **Algoritma Auto-Rename Baku**:

$$\text{Format Baku} = \{\text{NID}\}\_\{\text{NamaPegawai}\}\_\{\text{KodeSertifikasi}\}\_\{\text{Tahun}\}\text{.pdf}$$
*Contoh Riil:* `9510004D_Budi_Santoso_SKT-KIT-01_2026.pdf`

Fungsi sanitasi token dijalankan untuk menjamin nama berkas aman terhadap sistem operasi Linux/Windows dan tidak memicu kerentanan *Path Traversal*:
```python
def sanitize_token(text: str) -> str:
    """Membersihkan spasi dan karakter khusus agar aman dijadikan nama file di server."""
    cleaned = re.sub(r"[^A-Za-z0-9\-]", "_", (text or "").strip())
    cleaned = re.sub(r"_+", "_", cleaned).strip("_")
    return cleaned or "UNKNOWN"

def build_standard_pdf_filename(nid: str, nama_pegawai: str, kode_sertifikasi: str, tahun: int) -> str:
    nid_part = sanitize_token(nid).upper()
    nama_part = sanitize_token(nama_pegawai)
    kode_part = sanitize_token(kode_sertifikasi).upper()
    tahun_part = str(int(tahun))
    return f"{nid_part}_{nama_part}_{kode_part}_{tahun_part}.pdf"
```

### 7.2 Penyimpanan PDF Berversi, Verifikasi SHA-256, & Pipeline Optimasi Resample
Sistem menolak penyimpanan berkas scan mentah yang berukuran besar ($> 10\text{ MB}$) yang dapat menghabiskan kuota penyimpanan server. Pada [services/dokumen_service.py](file:///c:/Users/lenovo/Downloads/Project%20Magang%20PLN/Program%201/services/dokumen_service.py):

1. **Verifikasi Magic Bytes & MIME Type**:
   Berkas yang diunggah wajib diawali oleh *magic bytes* `%PDF-` (`raw.startswith(b"%PDF-")`). Berkas teks biasa yang diganti ekstensinya menjadi `.pdf` secara otomatis ditolak dengan `HTTP 400 Bad Request`.
2. **Integritas Kriptografis SHA-256**:
   Setiap berkas dihitung nilai hash-nya:
   $$\text{Checksum} = \text{SHA-256}(\text{PDF\_Bytes})$$
   Nilai ini disimpan di tabel `dokumen.sha256_hash` untuk mendeteksi unggahan berkas duplikat dan membuktikan otentisitas berkas di hadapan auditor.
3. **Pipeline Optimasi Kompresi Sisi Server (PyMuPDF Multi-Step Resampling)**:
   Berkas PDF hasil scan mesin foto kopi yang berukuran $> 500\text{ KB}$ diproses secara bertingkat melalui 5 tahap resolusi gambar (*DPI target, DPI threshold, JPEG quality*):
   $$\text{Tahapan} = \{(170, 190, 82), (150, 165, 75), (130, 140, 68), (110, 120, 60), (96, 100, 55)\}$$
   Proses resampling berhenti seketika saat ukuran berkas telah mencapai $\le 500\text{ KB}$ dengan tetap mempertahankan ketajaman teks stempel dan tanda tangan legalisir.

### 7.3 Kontrak Integrasi Modular Plug-and-Play untuk Auto-Slicer PDF
`FileIngestService` dirancang modular (*pluggable interface*) untuk menerima integrasi masa depan dari modul *Auto-Slicer & OCR PDF* (proyek otomasi pemotong bundle dokumen massal menjadi scan per personil).

Fungsi [parse_standardized_pdf_filename](file:///c:/Users/lenovo/Downloads/Project%20Magang%20PLN/Program%201/services/file_ingest_service.py#L97-L121) dan endpoint `/api/dokumen/unggah-berdasarkan-nama` menyediakan kontrak integrasi:
```python
def parse_standardized_pdf_filename(filename: str) -> Optional[Dict[str, Any]]:
    """Mengekstrak metadata {nid, nama_pegawai, kode_sertifikasi, tahun} dari nama file PDF standar."""
    if not filename.lower().endswith(".pdf"):
        return None
    stem = filename[:-4]
    parts = stem.split("_")
    if len(parts) < 4:
        return None
    nid = parts[0].upper()
    tahun_str = parts[-1]
    kode_sertifikasi = parts[-2].upper()
    nama_pegawai = " ".join(parts[1:-2])
    if not tahun_str.isdigit():
        return None
    return {
        "nid": nid,
        "nama_pegawai": nama_pegawai,
        "kode_sertifikasi": kode_sertifikasi,
        "tahun": int(tahun_str),
        "file_pdf_path": f"storage/sertifikat/{filename}"
    }
```
Skrip pemotong PDF di masa depan cukup meletakkan berkas-berkas hasil slice dengan nama standar, lalu memanggil endpoint ingest. Sistem backend akan secara otomatis membedah metadata, mencocokkan ID pegawai di database, dan mengaitkan berkas ke sertifikat terkait tanpa memerlukan penulisan ulang kode controller.

---

## BAB 8: Engine Bulk Ingestion Excel In-Memory & Algoritma Deduplikasi 4 Parameter

### 8.1 Standarisasi Template Baku 10 Kolom & Pembacaan In-Memory
Untuk mendukung migrasi ribuan data riil dari sistem lama (*Ellipse / SAP HR PLN*), modul [controllers/bulk_import_controller.py](file:///c:/Users/lenovo/Downloads/Project%20Magang%20PLN/Program%201/controllers/bulk_import_controller.py) dan [services/import_service.py](file:///c:/Users/lenovo/Downloads/Project%20Magang%20PLN/Program%201/services/import_service.py) mengimplementasikan **Engine Bulk Ingestion Excel In-Memory** (mengacu pada diagram `diagram_aset/mvc_3_bulk_import_dedup.png`).

Sistem menyediakan endpoint `GET /api/import/template` yang menghasilkan berkas Excel `.xlsx` dengan **10 Kolom Baku Berwarna Korporat PLN Deep Teal (`#035B71`)**:
1. `NID` (Nomor Induk Pegawai PLN)
2. `Nama_Pegawai` (Nama Lengkap Sesuai SK)
3. `Email_Korporat` (Alamat Email `@plnnusantarapower.co.id`)
4. `Kode_Jabatan` (Kode Jabatan Terdaftar di Master)
5. `Kategori_Data` (`SERTIFIKASI` atau `PELATIHAN`)
6. `Kode_Sertifikasi` (Wajib Diisi Jika Kategori Sertifikasi)
7. `Nomor_Sertifikat` (Nomor Registrasi Legal Sertifikat)
8. `Judul_Sertifikasi_Atau_Pelatihan` (Nama Kompetensi / Judul Diklat)
9. `Tahun` (Tahun Pelaksanaan / Penerbitan)
10. `Tanggal_Terbit_Atau_Mulai` (Format `YYYY-MM-DD` atau `DD/MM/YYYY`)

Berkas Excel yang diunggah pengguna diproses sepenuhnya di dalam memori menggunakan `io.BytesIO` dan parser `openpyxl(..., read_only=True, data_only=True)`. Hal ini menjamin:
- Kecepatan baca tinggi (memproses 1.000 baris dalam waktu $< 1,5\text{ detik}$).
- Tidak ada berkas sementara (*temporary file*) yang tertinggal di disk server (*zero storage leak*), sangat krusial untuk lingkungan komputasi *serverless* (seperti Vercel / AWS Lambda / Docker Container).

```mermaid
flowchart TD
    A["File Excel Diunggah (.xlsx / .csv)"] --> B["openpyxl In-Memory (io.BytesIO)"]
    B --> C["Normalisasi Header Kolom via _HEADER_ALIASES"]
    C --> D["Pre-loading Konteks Database Sekali (_Ctx)"]
    D --> E["Validasi Sintaksis Seluruh Baris (_validate)"]
    E --> F{"Ada Kesalahan Kolom Wajib?"}
    F -->|Ya| G["Kumpulkan Error Per Baris (baris, kolom, pesan)"]
    F -->|Tidak| H["Eksekusi Batch Ingestion Satu Transaksi"]
    H --> I["Batch Auto-Provisioning Pegawai Baru (_precreate_pegawai)"]
    I --> J["Evaluasi Logika Deduplikasi 4 Parameter"]
    J --> K{"Status Baris?"}
    K -->|Kembar Persis| L["Aksi: DUPLIKAT (Skip / Tolak Masuk)"]
    K -->|Tanggal Lebih Baru| M["Aksi: PERPANJANGAN (Arsipkan Data Lama)"]
    K -->|Tanggal Lebih Lama| N["Aksi: ARSIP (Simpan ke Riwayat Langsung)"]
    K -->|Data Baru| O["Aksi: BARU (Insersi Sertifikasi / Pelatihan Aktif)"]
    L & M & N & O --> P["Commit Transaksi & Render JSON Matriks Laporan"]
```

### 8.2 Pre-loading Peta Konteks (`_Ctx`) Solusi Anti *N+1 Query Problem*
Kelemahan fatal parser data konvensional adalah eksekusi kueri SQL di dalam perulangan baris:
$$\text{Total Kueri} = N \times (\text{Cek Pegawai} + \text{Cek Jabatan} + \text{Cek Sertifikasi}) \Rightarrow \mathcal{O}(N)$$
Untuk 1.000 baris data, sistem konvensional menjalankan 3.000 hingga 5.000 kueri SQL bolak-balik ke basis data, yang berujung pada *connection timeout*.

Tim ITS memecahkan masalah ini dengan merancang kelas konteks in-memory `_Ctx`:
```python
class _Ctx:
    """Peta data yang dimuat sekali di awal & diperbarui seiring baris diproses."""
    def __init__(self, db, rows):
        nids = {(_cell_str(r.get("NID"))).upper() for r in rows if _cell_str(r.get("NID"))}
        emails = {(_cell_str(r.get("Email_Korporat"))).lower() for r in rows if _cell_str(r.get("Email_Korporat"))}
        # Pre-load seluruh pegawai terkait dalam 1 kueri IN (...)
        self.pegawai = {p.nid.upper(): p for p in db.query(Pegawai).filter(Pegawai.nid.in_(nids)).all()} if nids else {}
        self.jabatan = {j.kode_jabatan.upper(): j for j in db.query(KodeJabatan).all()}
        self.master = {m.kode_sertifikasi.upper(): m for m in db.query(MasterJenisSertifikasi).all()}
        ...
```
Dengan teknik ini, seluruh entitas referensi dimuat dalam **hanya 4 kueri SQL awal**, menurunkan kompleksitas jaringan ke tingkat $\mathcal{O}(1)$ round-trip.

Selain itu, pegawai baru yang belum terdaftar di database ditampung dan di-insert sekaligus secara massal melalui fungsi `_precreate_pegawai()` dengan **satu kali flush** (`db.add_all(fresh); db.flush()`), mengeliminasi overhead transaksi bertingkat.

### 8.3 Algoritma Evaluasi Cerdas Deduplikasi 4 Parameter & Penanganan Arsip
Sesuai arahan evaluasi mentor TDC, sistem memeriksa kombinasi 4 parameter unik:
$$\text{Kunci Dedup} = \big[\text{Nama Pegawai} + \text{NID} + \text{Judul Kegiatan} + \text{Tahun Pelaksanaan}\big]$$

Logika evaluasi baris pada [services/import_service.py](file:///c:/Users/lenovo/Downloads/Project%20Magang%20PLN/Program%201/services/import_service.py#L418-L490) bekerja secara cerdas:
1. **Kasus 1: Baris Kembar Persis (Duplikat Absolut)**:
   Jika kombinasi 4 parameter telah ada di database aktif atau di tabel riwayat, baris tersebut ditandai sebagai `DUPLIKAT` dan di-skip tanpa mengotori database.
2. **Kasus 2: Perpanjangan Otomatis Melalui Import**:
   Jika ditemukan sertifikat aktif dengan `NID` dan `Judul` yang sama, tetapi baris Excel membawa `Tanggal_Terbit` yang **lebih baru** ($t_{\text{import}} > t_{\text{aktif}}$):
   - Sistem secara cerdas menyimpulkan ini adalah peristiwa perpanjangan periode.
   - Periode lama otomatis dipindahkan ke `riwayat_sertifikasi`.
   - Data aktif di tabel `sertifikasi` dimutakhirkan ke tanggal baru dengan `perpanjangan_ke + 1`.
   - Baris ditandai dengan aksi: `PERPANJANGAN`.
3. **Kasus 3: Impor Data Historis Masa Lalu**:
   Jika baris Excel memiliki tanggal terbit yang **lebih lama** daripada data aktif yang ada di sistem ($t_{\text{import}} < t_{\text{aktif}}$):
   - Sistem tidak menimpa data aktif.
   - Baris tersebut langsung disisipkan ke tabel `riwayat_sertifikasi` sebagai arsip rekam jejak masa lalu.
   - Baris ditandai dengan aksi: `ARSIP`.
4. **Kasus 4: Sertifikasi Baru**:
   Jika belum ada data sebelumnya, baris disisipkan ke tabel `sertifikasi` dengan status `BARU`.

Hasil eksekusi dikembalikan ke pengguna dalam format JSON transparan yang merinci total baris dibaca, jumlah berhasil, jumlah di-skip karena duplikat, dan detail baris bermasalah.

---

## BAB 9: Sistem Pengingat Otomatis Email Korporat Dual-Tier (`H-60` & `H-30`), CC Budgeting TDC, & Log Anti-Spam

### 9.1 Rasionalitas Fokus 100% pada Jalur Email Korporat Resmi
Mentor TDC (Mas Risanto) menginstruksikan penghapusan integrasi WhatsApp Gateway dan menetapkan fokus 100% pada **Email Korporat PLN** (`@plnnusantarapower.co.id`). Pertimbangan arsitektur dan bisnis yang mendasari keputusan ini:
1. **Legalitas & Kepatuhan Korporat**: Surat elektronik resmi perusahaan memiliki kekuatan hukum audit (*official corporate correspondence*) yang sah, sedangkan pesan instan WhatsApp bersifat informal dan tidak tercatat di arsip surat-menyurat perusahaan.
2. **Ketersediaan & Keandalan Alamat Akun**: Setiap pegawai teknis dan pimpinan unit PT PLN NPS dipastikan memiliki satu akun email korporat resmi aktif yang terikat dengan single sign-on (SSO) perusahaan.
3. **Kerahasiaan Data & Nol Biaya Pihak Ketiga**: Mengeliminasi ketergantungan pada vendor pihak ketiga API WhatsApp berbayar, menjaga kerahasiaan data personil di dalam jaringan intranet PLN ($0-Budget Architecture).

```mermaid
sequenceDiagram
    autonumber
    participant Cron as Vercel Cron Daemon / Scheduler
    participant EC as EmailController
    participant ES as EmailService
    participant DB as Basis Data (MySQL 8.0)
    participant SMTP as Server SMTP PLN (Port 587)
    actor Pegawai as Pegawai Pemilik Sertifikat
    actor Perencanaan as Tim Perencanaan TDC (CC)

    Cron->>EC: Trigger GET /api/cron/email-reminder (Authorization: Bearer CRON_SECRET)
    EC->>ES: scan_and_send_due_reminders()
    ES->>DB: Query Sertifikasi Mendekati Expired (Sisa Hari <= 60)
    DB-->>ES: Return daftar sertifikat jatuh tempo
    loop Setiap Sertifikasi
        ES->>ES: classify_reminder_tier(sisa_hari) -> 'H-60', 'H-30', 'H-7', 'EXPIRED'
        ES->>ES: reminder_period_key(tgl_expired, sisa_hari, tier)
        ES->>DB: INSERT INTO log_notifikasi_email (id_sertifikasi, periode_key, status='PENDING')
        alt Klaim Berhasil (Belum Pernah Terkirim di Periode Ini)
            ES->>ES: render_official_email_html(cert, tier)
            ES->>SMTP: Kirim Email via TLS Session Pooling (To: Pegawai, CC: Tim Perencanaan)
            SMTP-->>ES: 250 Message Accepted for Delivery
            ES->>DB: UPDATE log_notifikasi_email SET status='SENT', waktu_kirim=NOW()
            SMTP->>Pegawai: Terkirim ke Kotak Masuk
            SMTP->>Perencanaan: Salinan Masuk ke Bagian Anggaran Diklat
        else Gagal Kunci Unique (Sudah Terkirim Sebelumnya)
            ES->>ES: Skip (Idempoten Anti-Spam Terlindungi)
        end
    end
    ES-->>EC: Return Ringkasan Eksekusi Pengiriman
```

### 9.2 Klasifikasi Tier Pengingat & Sinergi Anggaran (*Budgeting CC*)
Pengingat masa berlaku dibagi ke dalam tingkatan interval waktu strategis:

| Tingkatan Tier | Interval Sisa Hari | Frekuensi Pengiriman | Tujuan Strategis Divisi TDC PT PLN NPS |
| :--- | :---: | :---: | :--- |
| **`H-60`** | $31 \le \Delta d \le 60\text{ hari}$ | $1\times\text{ per bulan}$ | **Pemberitahuan Awal Perencanaan Anggaran Diklat**: Memberikan waktu 2 bulan bagi Tim Perencanaan TDC untuk memasukkan biaya ujian sertifikasi ke dalam anggaran operasional unit (*Rencana Kerja dan Anggaran Perusahaan / RKAP*). |
| **`H-30`** | $8 \le \Delta d \le 30\text{ hari}$ | $1\times\text{ per minggu}$ | **Pengingat Mingguan Tindak Lanjut Mendesak**: Mendorong pegawai dan atasan langsung untuk memproses administrasi pendaftaran berkas ke lembaga sertifikasi (DJK/Kemnaker). |
| **`H-7`** | $0 \le \Delta d \le 7\text{ hari}$ | $1\times\text{ per hari}$ | **Peringatan Kritis Harian**: Notifikasi darurat agar pegawai tidak dijadwalkan dinas lapangan berisiko tinggi tanpa perpanjangan sertifikat. |
| **`EXPIRED`** | $\Delta d < 0\text{ hari}$ | $1\times\text{ per 30 hari}$ | **Peringatan Pembekuan Penugasan**: Pemberitahuan bahwa wewenang teknis pegawai dibekukan sementara hingga sertifikat baru diterbitkan. |

#### Mekanisme Tembusan Otomatis (CC) ke Tim Perencanaan TDC
Setiap email pengingat secara otomatis menyertakan tembusan (*Carbon Copy / CC*) ke alamat:
$$\text{CC Target} = \texttt{perencanaan.tdc@plnnusantarapower.co.id}$$
Dengan tembusan ini, tim administrasi anggaran Divisi TDC tidak perlu lagi menunggu laporan manual pegawai, melainkan secara otomatis menerima rekapitulasi personil yang memerlukan perpanjangan lisensi tepat waktu.

### 9.3 Klaim Idempoten Anti-Spam via `periode_key` & Optimasi Sesi SMTP
Salah satu risiko fatal automasi email pada arsitektur modern adalah *double-send anomaly* (pengiriman email ganda berkali-kali karena script cron terpicu lebih dari satu kali atau instans server mengalami replikasi).

Modul [services/email_service.py](file:///c:/Users/lenovo/Downloads/Project%20Magang%20PLN/Program%201/services/email_service.py#L106-L126) memecahkan masalah ini melalui **Kunci Periode Unik (`periode_key`)**:
- Untuk Tier H-60: `periode_key = "{tgl_expired}|H60"`
- Untuk Tier H-30: `periode_key = "{tgl_expired}|H30|W{minggu_ke}"`
- Untuk Tier H-7: `periode_key = "{tgl_expired}|H7|{tanggal_hari_ini}"`
- Untuk Tier Expired: `periode_key = "{tgl_expired}|EXP|M{bulan_ke}"`

Pada basis data, diterapkan constraint unik:
```sql
ALTER TABLE log_notifikasi_email ADD CONSTRAINT uq_email_idempoten UNIQUE (id_sertifikasi, tipe_pengingat, periode_key);
```
Sebelum email dikirim, sistem melakukan klaim insersi status `PENDING` dengan `periode_key` tersebut. Apabila ada daemon kedua yang mencoba mengirim pengingat yang sama di hari/minggu yang sama, transaksi langsung ditolak oleh integritas basis data. Pegawai dijamin bebas dari spam email ganda!

Selain itu, pengiriman massal mengoptimalkan protokol TCP/IP melalui kelas `_SmtpSession`. Sistem membuka **satu koneksi TLS terenkripsi** di awal proses dan menggunakan kembali soket tersebut untuk seluruh antrean email, memangkas *handshake latency* hingga 80% dibandingkan pembuatan koneksi SMTP baru per email.

---

## BAB 10: Rekayasa Antarmuka Analitik Eksekutif (Dashboard Manajemen, Toggle "Lihat Detail", & Resolusi Bug Sticky Header)

### 10.1 Rasionalitas Penggantian Line Chart ke Bar Chart & Donut Chart
Evaluator Divisi TDC (Mas Risanto) mengkritik tajam visualisasi awal UNESA yang menggunakan grafik garis (*Line Chart*). Evaluasi teknis rekayasa antarmuka membuktikan:
- *Line Chart* mengasumsikan adanya korelasi temporal kontinu antar titik data pada sumbu X.
- Status sertifikasi pegawai adalah **distribusi proporsional diskret** pada suatu tahun kalender tertentu.
- Oleh karena itu, Tim ITS merombak visualisasi dengan menggantinya menjadi **Diagram Batang Horizontal (Bar Chart)** dan **Diagram Donut (Donut/Pie Chart) SVG Murni** tanpa library eksternal pihak ketiga (seperti Chart.js yang membebani memori).

Komposisi visual dirancang presisi pada [public/js/ui/charts.js](file:///c:/Users/lenovo/Downloads/Project%20Magang%20PLN/Program%201/public/js/ui/charts.js):
1. **Bar Chart Horizontal**: Menyajikan perbandingan volume data riil per kategori status lengkap dengan persentase kepatuhan.
2. **Donut Chart SVG**: Memberikan gambaran rasio proporsional lingkaran dengan perhitungan koordinat busur lingkaran analitik:
   $$C = 2\pi r = 2 \times \pi \times 45 \approx 282.74$$
   $$\text{Stroke Dasharray} = \left(\frac{N_{\text{status}}}{N_{\text{total}}} \times C\right) \text{ spasi } C$$
   Masing-masing segmen busur diwarnai secara tegas dengan palet korporat: **Hijau (`#16A34A`)**, **Kuning (`#EAB308`)**, dan **Merah (`#DC2626`)**.

### 10.2 Mekanisme Penyembunyian Default Tabel & Interaksi Toggle `"Lihat Detail"`
Sesuai kebutuhan pejabat eksekutif (*Executive Persona*), level Manajemen tidak membutuhkan tampilan ratusan baris data mentah saat pertama kali membuka aplikasi. Hal tersebut hanya menimbulkan *kepadatan kognitif (*cognitive overload*)*.

Pada [services/auth_service.py](file:///c:/Users/lenovo/Downloads/Project%20Magang%20PLN/Program%201/services/auth_service.py#L109), konfigurasi role `manajemen` memuat instruksi antarmuka:
```python
"hide_detail_table_by_default": True
```
Pada sisi klien ([public/js/features/dashboard.js](file:///c:/Users/lenovo/Downloads/Project%20Magang%20PLN/Program%201/public/js/features/dashboard.js#L163-L170)), kontainer tabel rincian dibungkus dengan atribut HTML `hidden`:
```javascript
function toggleDetail(el) {
  const wrap = byId(el.dataset.target);
  const open = wrap.hasAttribute('hidden');
  if (open) wrap.removeAttribute('hidden'); 
  else wrap.setAttribute('hidden', '');
  el.setAttribute('aria-expanded', open ? 'true' : 'false');
  el.querySelector('.toggle-text').textContent = open ? 'Tutup detail tabel' : 'Lihat detail tabel';
  if (el.dataset.target === 'mainDetailWrapper') renderDashboard(); 
  else renderManajemen();
}
```
Ketika tombol **`"Lihat Detail"`** diklik, antarmuka melakukan transisi membuka tabel rincian pegawai, menyajikan data tabular lengkap dengan pencarian real-time dan penyaringan status.

### 10.3 Bedah Teknis Resolusi Bug CSS Sticky Table Header
Kelemahan paling mencolok pada prototipe awal UNESA adalah hilangnya baris kepala tabel (`<thead>`) saat pengguna melakukan *scrolling* ke bawah pada tabel data yang panjang.

#### Analisis Akar Masalah (*Root Cause Analysis*)
Pada CSS spesifikasi tabel standar W3C, ketika sebuah tabel diberikan properti `border-collapse: collapse;`, implementasi mesin peramban (Chromium Blink, WebKit, Gecko) menonaktifkan kemampuan penahan posisi mengambang (`position: sticky`) pada elemen `<th>`. Garis pembatas sel (*border*) yang dilebur menyebabkan koordinat `top: 0` gagal melakukan *clipping* terhadap kontainer pembungkus, sehingga kepala tabel ikut hanyut tergulung ke atas layar.

#### Solusi Rekayasa Presisi Tim ITS
Tim ITS merekayasa arsitektur CSS pada [public/css/components.css](file:///c:/Users/lenovo/Downloads/Project%20Magang%20PLN/Program%201/public/css/components.css#L396-L405) dengan menerapkan kombinasi:
1. `border-collapse: separate;` dan `border-spacing: 0;` pada elemen `<table>`.
2. Pembungkus kaku `.table-scroll-container` dengan tinggi maksimal terbatas (`max-height: 560px`) dan `overflow-y: auto`.
3. Penjangkaran eksplisit `position: sticky; top: 0; z-index: 20;` pada elemen `thead` dan `th`.
4. Pewarnaan latar belakang padat (`background: var(--table-head-bg);`) dan garis bawah tebal (`border-bottom: 2px solid var(--pln-blue);`) pada `<th>` agar teks sel data di bawahnya tidak tembus pandang saat melintas di belakang header.

```css
/* STICKY TABLE HEADER ENGINE — TIM TEKNIK KOMPUTER ITS */
.table-scroll-container { 
    max-height: 560px; 
    overflow-y: auto; 
    overflow-x: auto; 
    border: 1px solid var(--border-color); 
    border-radius: 10px; 
    background: var(--bg-card); 
    position: relative; 
}

table { 
    width: 100%; 
    border-collapse: separate; /* KUNCI: Mencegah kegagalan sticky positioning */
    border-spacing: 0; 
    font-size: 13px; 
}

thead { 
    position: sticky; 
    top: 0; 
    z-index: 20; 
}

thead th, th { 
    text-align: left; 
    background: var(--table-head-bg); /* Latar belakang pekat anti-transparansi */
    color: var(--table-head-text); 
    padding: 11px 13px; 
    font-size: 11.5px; 
    text-transform: uppercase; 
    letter-spacing: .04em; 
    position: sticky; 
    top: 0; 
    z-index: 20; 
    border-bottom: 2px solid var(--pln-blue); 
    font-weight: 700; 
    white-space: nowrap; 
}
```

Hasilnya, pengguna dapat melakukan penelusuran ratusan data personil dengan kepala tabel yang tetap terkunci kokoh di bagian atas layar, menjamin kenyamanan operasional dan keterbacaan data secara sempurna.

---
*(Bersambung ke Bagian 2: Q&A Defense Strategy, Speaker Scripts Slide 1–16, & Panduan Live Demo Evaluator TDC)*

---

## BAB 11: Sinergi Tim Rekayasa (Triad Engineering Teknik Komputer ITS) & Orkestrasi Kolaborasi

Keberhasilan mentransformasikan prototipe statis warisan tim terdahulu menjadi sistem informasi tingkat korporat siap produksi dalam siklus rekayasa 4 hari (Sprint Selasa s.d. Jumat) berakar pada penerapan prinsip **Triad Engineering**: pemisahan domain tanggung jawab yang tegas (*Separation of Concerns*), kontrak integrasi berbasis spesifikasi formal (*Contract-First Development*), serta isolasi alur kerja repositori berbasis peran (*Role-Based Feature Branching*).

---

## 11.1 Peta Tanggung Jawab Modul & Matriks RACI

Untuk menjamin tidak adanya tumpang tindih implementasi (*code duplication*) maupun area tak bertuan (*unassigned gap*), seluruh arsitektur sistem dipetakan ke dalam matriks RACI (*Responsible, Accountable, Consulted, Informed*):

| Modul & Komponen Arsitektur | File / Direktori Kode | Dafa (Backend/Lead) | Theo (Database) | Fawwaz (Frontend/QA) |
| :--- | :--- | :---: | :---: | :---: |
| **Arsitektur MVC & Global App Bootstrap** | `app.py`, `config/` | **A / R** | C | I |
| **Skema Database Relasional 8 Tabel** | `database_schema.sql`, `models/` | C | **A / R** | I |
| **Autentikasi Bcrypt, JWT, & RBAC Guard** | `services/auth_service.py`, `services/rbac_middleware.py` | **A / R** | C | C |
| **CRUD Master Data (Jabatan, Pegawai, Sertifikasi)** | `controllers/*_controller.py`, `models/*` | C | **A / R** | I |
| **Logika Sertifikasi 3/5 Th vs Pelatihan** | `services/sertifikasi_service.py` | **A / R** | C | I |
| **Transaksi ACID Perpanjangan & History** | `services/sertifikasi_service.py`, `models/sertifikasi.py` | **A / R** | C | I |
| **Standardisasi & Ingesti PDF** | `services/file_ingest_service.py` | **A / R** | I | C |
| **Bulk Ingestion Excel & Deduplikasi 4-Param** | `services/bulk_import_service.py`, `controllers/bulk_import_controller.py` | C | **A / R** | C |
| **Dual-Tier SMTP Email Reminders & Anti-Spam** | `services/email_service.py`, `controllers/email_controller.py` | **A / R** | C | I |
| **Refactoring UI Tampilan & CSS Modern** | `public/css/`, `views/` | I | I | **A / R** |
| **Resolusi Bug CSS Sticky Header Tabel** | `public/css/tables.css`, `views/` | I | I | **A / R** |
| **Executive Dashboard (Bar/Donut Chart & Toggle)**| `public/js/dashboard_manajemen.js`, `views/manajemen/` | C | I | **A / R** |
| **Modal Riwayat PDF & Dropzone Excel** | `views/modals/`, `public/js/import_dropzone.js` | C | C | **A / R** |
| **End-to-End QA Testing Suite & Verifikasi** | `tests/`, `tests/e2e/` | C | C | **A / R** |

*Keterangan:*  
- **R (Responsible):** Pelaksana teknis penulisan kode dan algoritma.  
- **A (Accountable):** Penanggung jawab penuh arsitektur dan kebenaran fungsi saat dievaluasi.  
- **C (Consulted):** Rekan diskusi untuk menyelaraskan kontrak parameter, skema, atau estetika antarmuka.  
- **I (Informed):** Pihak yang menerima pembaruan API/komponen untuk dikonsumsi pada modulnya.

---

## 11.2 Tiga Titik Kontrak Integrasi (*Contract-First Engineering*)

Ketiga rekayasawan menyepakati 3 kontrak formal sebelum penulisan baris kode pertama dimulai pada Selasa pagi:

### 1. Kontrak Skema Database (Theo $\rightarrow$ Dafa & Fawwaz)
Theo membekukan skema 8 tabel ternormalisasi (3NF) dalam `database_schema.sql` dan mendistribusikan representasi ORM SQLAlchemy (`models/`). Dafa mengonsumsi model ini untuk query transaksi dan validasi relasi, sementara Fawwaz mengacu pada kamus nama atribut untuk rendering tabel HTML.

### 2. Kontrak JSON API Payload (Dafa & Theo $\rightarrow$ Fawwaz)
Format pertukaran data RESTful disepakati secara ketat. Tiga kontrak payload utama meliputi:

#### a. Autentikasi & Otorisasi (`POST /api/auth/login`)
```json
{
  "access_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
  "token_type": "bearer",
  "user": {
    "nid": "8810001A",
    "nama": "Bambang Wicaksono",
    "role": "admin",
    "email_korporat": "bambang.wicaksono@plnnusantarapower.co.id",
    "jabatan": "Supervisor Administrasi TDC",
    "kode_jabatan": "JBT-TDC-01"
  },
  "authorized_menus": [
    "dashboard", "dashboard_manajemen", "sertifikasi", "pelatihan",
    "riwayat", "pegawai", "kode_jabatan", "import_excel", "email_reminder"
  ]
}
```

#### b. Statistik Agregasi Eksekutif (`GET /api/dashboard/summary?tahun=2026`)
```json
{
  "tahun_evaluasi": 2026,
  "total_sertifikasi": 150,
  "distribusi_status": {
    "AKTIF": { "jumlah": 110, "persentase": 73.33, "warna_hex": "#16A34A" },
    "WARNING": { "jumlah": 25, "persentase": 16.67, "warna_hex": "#EAB308" },
    "EXPIRED": { "jumlah": 15, "persentase": 10.00, "warna_hex": "#DC2626" }
  },
  "default_view_config": {
    "hide_detail_table_by_default": true,
    "interactive_toggle_label": "Lihat Rincian Data Sertifikasi (150 Baris)"
  }
}
```

#### c. Ringkasan Eksekusi Bulk Import Excel (`POST /api/import/excel`)
```json
{
  "status": "success",
  "execution_mode": "dry_run_or_commit",
  "metrics": {
    "total_rows_scanned": 50,
    "inserted_count": 44,
    "skipped_duplicates_count": 6
  },
  "duplicate_records": [
    {
      "row_number": 14,
      "nid": "9510004D",
      "nama_pegawai": "Budi Santoso",
      "judul_sertifikasi": "Ahli K3 Umum & Keselamatan Ketenagalistrikan",
      "tahun_sertifikasi": 2025,
      "rejection_reason": "Kombinasi [Nama + NID + Judul + Tahun] sudah eksis di basis data."
    }
  ]
}
```

### 3. Kontrak RBAC & Alur Balik Validasi (*Loop-Back Contract*)
Setiap request yang gagal validasi di lapis Controller tidak boleh melempar unhandled exception (HTTP 500), melainkan wajib mengembalikan payload standar:
```json
{
  "status": "error",
  "code": 400,
  "message": "Format file tidak valid. Sistem hanya menerima dokumen bereksistensi .pdf.",
  "mvc_trace": {
    "layer": "Controller",
    "validator": "FileIngestService.validate_mime_type",
    "loop_back_view": "SertifikasiModalView",
    "preserve_input_fields": true
  }
}
```

---

## 11.3 Alur Kerja Git Role-Based Feature Branching & Sinkronisasi Harian

Untuk mengeliminasi risiko bentrokan kode (*merge conflicts*) pada repositori proyek, tim menerapkan protokol branching berbasis peran:

```
[main] -----------------------------------------------------> [Sprint Demo Final]
  │                           ▲                ▲
  ├── (Selasa) ───────────────┼────────────────┤
  │   └── branch: dev-theo ───┘ (PR 1: DDL DB) │
  ├── (Rabu) ──────────────────────────────────┼
  │   └── branch: dev-dafa ────────────────────┘ (PR 2: Core MVC & ACID)
  └── (Kamis) ─────────────────────────────────┬
      └── branch: dev-fawwaz ──────────────────┘ (PR 3: UI, Sticky Header, E2E QA)
```

1. **Aturan Isolasi Direktori:**
   - Dafa hanya bekerja pada branch `dev-dafa` dengan domain direktori: `services/`, `controllers/`, `config/`.
   - Theo hanya bekerja pada branch `dev-theo` dengan domain direktori: `models/`, `database/`, skrip migrasi, dan generator template.
   - Fawwaz hanya bekerja pada branch `dev-fawwaz` dengan domain direktori: `public/`, `views/`, `templates/`, `tests/`.
2. **Sinkronisasi Harian Pukul 17:00 WIB:**
   - Setiap hari kerja diakhiri dengan proses *pull request*, *code review*, dan pengujian integrasi otomatis.
   - Dafa memverifikasi kesesuaian arsitektur MVC, Theo memvalidasi integritas relasi foreign key, dan Fawwaz menjalankan *smoke test suite*.
   - Hasil integrasi di-*merge* ke branch `main`, sehingga pada Jumat pagi sistem telah berada pada status *production-ready* tanpa stres integrasi di menit-menit akhir.

---

## BAB 12: Panduan Naskah Bicara Presentasi (*Slide-by-Slide Pitch Script*) — Slide 1 s.d. Slide 16

Panduan ini memuat naskah bicara kata demi kata (*verbatim script*), pesan psikologis yang harus ditanamkan ke benak evaluator, dan titik visual yang wajib ditunjuk pada proyektor/layar presentasi.

---

### SLIDE 01: COVER EKSEKUTIF
- **Pembicara (PIC):** Ahmad Dafa Salam (Dafa)
- **Tujuan Psikologis & Pesan Kunci:** Membangun impresi pertama yang solid, profesional, dan berwibawa sebagai insinyur teknik komputer muda ITS yang menghadirkan solusi konkret bagi tata kelola ketenagalistrikan nasional.
- **Elemen Visual yang Ditunjuk:** Logo Resmi PLN Nusantara Power Services, Judul Transformasi Sistem Informasi, dan Kartu Identitas Tim Triad ITS (Dafa, Theo, Fawwaz).
- **Naskah Bicara Verbatim:**
  > *"Selamat pagi Bapak dan Ibu Pimpinan serta Tim Evaluator Divisi Training and Development Center PT PLN Nusantara Power Services.  
  > Saya Ahmad Dafa Salam, bersama dua rekan saya, Theo Kawalisa Pinem dan Muhammad Fawwaz Dhawi, dari Departemen Teknik Komputer Institut Teknologi Sepuluh Nopember Surabaya.  
  > Merupakan sebuah kehormatan bagi kami untuk mempresentasikan hasil rancang bangun dan transformasi penuh: **Sistem Informasi Monitoring Pelatihan dan Sertifikasi Kompetensi Pegawai Berbasis Arsitektur Model-View-Controller dan Transaksi ACID Terproteksi**.  
  > Dalam sesi ini, kami akan membuktikan bagaimana inovasi rekayasa perangkat lunak ini menjawab seluruh kebutuhan operasional Divisi TDC secara tuntas, presisi, dan siap diimplementasikan di lingkungan produksi."*

---

### SLIDE 02: KONTEKS OPERASIONAL & AUDIT PROTOTIPE AWAL (BEFORE)
- **Pembicara (PIC):** Ahmad Dafa Salam (Dafa)
- **Tujuan Psikologis & Pesan Kunci:** Menunjukkan pemahaman mendalam tentang risiko regulasi pembangkitan (DJK ESDM, Kemnaker, BNSP) dan mengungkap 7 kelemahan fatal prototipe statis terdahulu tanpa mendiskreditkan pihak lain.
- **Elemen Visual yang Ditunjuk:** Tabel 7 Kelemahan Kritis Prototipe Sains Data UNESA (`Web_PLN NPS.html`) dan Diagram Regulasi Ketenagalistrikan.
- **Naskah Bicara Verbatim:**
  > *"Bapak dan Ibu Evaluator, keandalan operasional pembangkitan tenaga listrik di lingkungan PT PLN NPS bertumpu pada validitas sertifikasi kompetensi para personel teknis di lapangan. Keterlambatan perpanjangan sertifikat berdampak langsung pada kepatuhan regulasi DJK Kementerian ESDM, BNSP, dan Kemnaker RI.  
  > Berdasarkan audit mendalam terhadap prototipe awal warisan tim sebelumnya, kami mengidentifikasi tujuh celah rekayasa yang sangat berisiko:  
  > Pertama, data masih bersifat array statis di memori browser yang hilang begitu halaman di-refresh.  
  > Kedua, sistem hanya mengenal tiga peran pengguna tanpa antarmuka khusus untuk level pimpinan atau Manajemen.  
  > Ketiga, visualisasi menggunakan Line Chart yang keliru secara analitik, disertai runtuhnya keterbacaan tabel akibat kepala tabel yang tergulung hilang saat di-scroll.  
  > Keempat—dan yang paling kritis—data riwayat dan berkas scan PDF sertifikat lama tertimpa dan musnah saat dilakukan perpanjangan.  
  > Kelima, tidak adanya diferensiasi masa berlaku antara pelatihan internal dan sertifikasi regulasi.  
  > Serta keenam dan ketujuh: tidak adanya mekanisme pencegahan impor ganda pada berkas Excel dan nihilnya otomasi notifikasi email korporat."*

---

### SLIDE 03: MATRIKS LOMPATAN REKAYASA (BEFORE VS AFTER)
- **Pembicara (PIC):** Ahmad Dafa Salam (Dafa)
- **Tujuan Psikologis & Pesan Kunci:** Memberikan pukulan visual (*visual impact*) yang membuktikan lompatan kualitas rekayasa dari prototipe akademis menjadi platform enterprise.
- **Elemen Visual yang Ditunjuk:** 8 Baris Matriks Komparasi Head-to-Head dan 4 Kotak Metrik Utama (100% Relational, 4 Roles, 0% Data Loss, Zero Merge Conflict).
- **Naskah Bicara Verbatim:**
  > *"Sebagai respon insinyur atas ketujuh kelemahan tersebut, kami merancang matriks lompatan rekayasa yang merombak total delapan dimensi fundamental sistem:  
  > Dari penyimpanan statis, kami bertransformasi ke delapan tabel relasional MySQL 8.0 dalam Third Normal Form.  
  > Dari ketiadaan hak akses eksekutif, kami mengintegrasikan Role-Based Access Control 4 Aktor lengkap dengan token JWT dan enkripsi Bcrypt.  
  > Dari hilangnya data saat perpanjangan, kami menerapkan Transaksi Database ACID bergaransi ke tabel riwayat.  
  > Dari penamaan berkas acak, kami membangun engine standardisasi repositori PDF otomatis.  
  > Dari impor manual yang rawan baris kembar, kami menyusun engine deduplikasi 4 parameter berbasis openpyxl in-memory.  
  > Dan dari pengecekan manual, kami menghadirkan mesin pemindai berkala dengan pengiriman email korporat resmi bertembusan ke Tim Perencanaan TDC.  
  > Inilah fondasi arsitektur baru yang kami bangun."*

---

### SLIDE 04: TATA KELOLA KEAMANAN & SEGREGASI 4 ROLE AKTOR (RBAC)
- **Pembicara (PIC):** Ahmad Dafa Salam (Dafa)
- **Tujuan Psikologis & Pesan Kunci:** Menegaskan kepatuhan pada prinsip tata kelola data (Governance) dan keamanan segregasi peran (*Least Privilege*), terutama isolasi menu master Kode Jabatan.
- **Elemen Visual yang Ditunjuk:** Diagram `diagram_aset/use_case_diagram.png` (fokus pada 4 Actor Node dan panah asosiasi ke Use Case `Kelola Kode Jabatan` yang hanya terhubung ke `Admin TDC`).
- **Naskah Bicara Verbatim:**
  > *"Pada slide ini, kita melihat arsitektur Use Case Diagram resmi sistem kami. Kami membagi otorisasi ke dalam empat peran aktor yang terisolasi ketat:  
  > Pertama, **Admin TDC** yang memegang kendali tata kelola sistem, manajemen pengguna, dan merupakan **satu-satunya aktor** yang berhak mengelola Master Kode Jabatan.  
  > Kedua, **Staff TDC** yang menjalankan operasional harian: entri sertifikasi, pembaruan data diklat, dan import massal, namun secara mutlak ditutup hak aksesnya dari perubahan struktur jabatan.  
  > Ketiga, aktor baru yang kami bangun: **Manajemen**, yang disajikan ringkasan eksekutif tingkat tinggi tanpa harus dibebani kerumitan operasional mikro.  
  > Dan keempat, **Viewer** atau Pegawai umum yang hanya dapat memantau sertifikat kompetensi atas nama pribadinya sendiri.  
  > Pemisahan ini kami kunci tidak hanya pada antarmuka visual, melainkan pada lapisan middleware pengaman di backend server."*

---

### SLIDE 05: ARSITEKTUR MVC MURNI & KONTRAK LOOP-BACK VALIDASI
- **Pembicara (PIC):** Ahmad Dafa Salam (Dafa)
- **Tujuan Psikologis & Pesan Kunci:** Menjawab tuntas kebutuhan arsitektur yang diminta evaluator: membuktikan pemisahan lapisan MVC yang murni dan alur penanganan galat (*Loop-Back Error Flow*) yang elegan tanpa mengganggu basis data.
- **Elemen Visual yang Ditunjuk:** Diagram Swimlane MVC dan panah merah berputar (*Loop-Back Path*) dari layer Controller kembali ke View tanpa menyentuh Layer Model.
- **Naskah Bicara Verbatim:**
  > *"Menjawab arahan spesifik Tim Evaluator pada sesi reviu sebelumnya, kami menolak pola kode monolitik dan mengimplementasikan Arsitektur Model-View-Controller secara murni.  
  > Di sebelah kiri, **Layer View** hanya bertugas menangkap interaksi pengguna dan mengirimkan payload HTTP.  
  > Di tengah, **Layer Controller dan Service** bertindak sebagai benteng validasi dan logika bisnis.  
  > Dan di kanan, **Layer Model** berfokus pada persistensi data relasional.  
  > Mari kita perhatikan panah merah ini: ini adalah **Kontrak Loop-Back Error Handling**.  
  > Ketika pengguna memasukkan NID yang salah, sandi keliru, atau mengunggah berkas yang bukan PDF, Controller seketika memotong alur eksekusi, menolak permintaan dengan kode HTTP 400 atau 401, dan mengembalikan pengguna ke form antarmuka semula beserta pesan peringatan kontekstual.  
  > Tidak ada proses komputasi yang bocor ke Layer Model, sehingga beban basis data tetap terlindungi secara optimal."*

---

### SLIDE 06: ARSITEKTUR DATABASE RELASIONAL 8 TABEL (3NF)
- **Pembicara (PIC):** Theo Kawalisa Pinem (Theo)
- **Hand-off dari Dafa:**  
  > *"Untuk membedah bagaimana struktur delapan tabel relasional ini dirancang menjamin integritas data tingkat tinggi, rekan saya Theo Kawalisa Pinem akan memaparkannya."*
- **Tujuan Psikologis & Pesan Kunci:** Menunjukkan keahlian tingkat lanjut dalam pemodelan data relasional, pemenuhan kaidah bentuk normal ketiga (3NF), dan penegakan constraint wajib untuk alamat surel kedinasan.
- **Elemen Visual yang Ditunjuk:** Diagram `diagram_aset/erd_white_lengkap.png`, menunjuk Foreign Key relasi antar 8 tabel dan constraint `NOT NULL UNIQUE` pada kolom `email_korporat` di tabel `pegawai`.
- **Naskah Bicara Verbatim:**
  > *"Terima kasih Dafa. Selamat pagi Bapak dan Ibu Evaluator TDC.  
  > Pada diagram Entity-Relationship berlatar putih ini, saya menyajikan cetak biru arsitektur data MySQL 8.0 yang telah kami normalisasi penuh ke dalam bentuk Third Normal Form.  
  > Kami memetakan seluruh entitas operasional TDC ke dalam **delapan tabel relasional**:  
  > Tabel `kode_jabatan` bertindak sebagai master struktur organisasi.  
  > Tabel `pegawai` menyimpan data induk kepegawaian. Di sini, atas kebutuhan otomasi notifikasi, kolom `email_korporat` kami kunci secara mutlak dengan constraint **NOT NULL dan UNIQUE**. Tidak boleh ada pegawai tanpa surel resmi PLN NPS, dan tidak boleh ada duplikasi akun.  
  > Tabel `users` mengamankan kredensial login dengan relasi one-to-one ke tabel pegawai.  
  > Kemudian kami memisahkan tabel `master_jenis_sertifikasi` untuk menentukan durasi masa berlaku tiga atau lima tahun.  
  > Tabel `sertifikasi` mengelola sertifikat aktif, sementara tabel `riwayat_sertifikasi` berfungsi sebagai brankas arsip periode sebelumnya.  
  > Dan terakhir, tabel `pelatihan` untuk diklat rutin non-expired serta tabel `log_notifikasi_email` sebagai buku catatan audit transmisi surel."*

---

### SLIDE 07: ALUR MVC 1: AUTENTIKASI BCRYPT, JWT, & ROUTING 4 AKTOR
- **Pembicara (PIC):** Ahmad Dafa Salam (Dafa)
- **Hand-off dari Theo:**  
  > *"Selanjutnya, alur verifikasi keamanan saat kredensial ini divalidasi oleh sistem akan kembali dijelaskan oleh Dafa melalui diagram MVC 1."*
- **Tujuan Psikologis & Pesan Kunci:** Membuktikan ketangguhan sistem keamanan autentikasi setara industri perbankan/korporat besar melalui enkripsi adaptif Bcrypt dan otorisasi stateless JWT.
- **Elemen Visual yang Ditunjuk:** Diagram `diagram_aset/mvc_1_auth_login.png`, menunjuk tahapan verifikasi sandi Bcrypt cost-12, pembuatan token JWT, dan percabangan 4 View.
- **Naskah Bicara Verbatim:**
  > *"Terima kasih Theo. Diagram MVC 1 ini mendetailkan rantai eksekusi pada alur masuk sistem.  
  > Ketika pengguna menginput NID dan kata sandi pada `LoginView`, Controller menerima request dan mengecek kelengkapan field. Jika kosong, terjadi Loop-Back seketika.  
  > Jika terisi, Controller memanggil fungsi `fetch_user_by_nid()` pada Model.  
  > Kata sandi tidak disimpan dalam bentuk teks mentah, melainkan diverifikasi menggunakan algoritma **Bcrypt dengan faktor kerja cost-12**.  
  > Begitu terverifikasi sah, sistem menerbitkan **JSON Web Token (JWT)** berumur terbatas yang menyematkan NID dan Role pengguna di dalam payload-nya.  
  > Token inilah yang menjadi paspor digital bagi middleware kami untuk merutekan pengguna secara otomatis:  
  > Admin diarahkan ke `AdminDashboardView` dengan akses penuh.  
  > Staff diarahkan ke `StaffDashboardView`.  
  > Manajemen secara cerdas langsung disajikan `ManajemenDashboardView`.  
  > Dan Viewer diarahkan ke `ViewerProfileView`.  
  > Seluruh navigasi terkontrol secara presisi sejak detik pertama login."*

---

### SLIDE 08: LOGIKA DURASI DINAMIS: PELATIHAN (NON-EXPIRED) VS SERTIFIKASI (3/5 TAHUN)
- **Pembicara (PIC):** Theo Kawalisa Pinem (Theo) & Ahmad Dafa Salam (Dafa)
- **Tujuan Psikologis & Pesan Kunci:** Memperlihatkan kecermatan tim dalam menerjemahkan aturan bisnis riil di lapangan mengenai perbedaan hakiki diklat internal vs sertifikasi kompetensi profesi regulasi.
- **Elemen Visual yang Ditunjuk:** Tabel Komparasi Logika Bisnis (Pelatihan vs Sertifikasi), Cuplikan Kode Python Fungsi `add_years_safely()`, dan Formula Ambang Status Hari ($>60$, $31\text{--}60$, $\le 30$, $<0$).
- **Naskah Bicara Verbatim:**
  > *(Theo)*:  
  > *"Salah satu evaluasi penting dari Tim TDC adalah rancunya pemahaman antara Pelatihan biasa dengan Sertifikasi Kompetensi pada sistem terdahulu.  
  > Di sistem baru ini, kami membelah kedua entitas tersebut pada tataran basis data:  
  > Pelatihan internal PLN NPS diset dengan flag `is_non_expired = 1`. Diklat keahlian internal tidak memiliki masa kedaluwarsa sehingga tidak boleh memicu peringatan kedaluwarsa sistem.  
  > Sebaliknya, Sertifikasi Kompetensi mengacu pada tabel Master yang menentukan apakah masa berlakunya **Tiga Tahun** seperti sertifikasi operator pembangkit dari DJK ESDM, atau **Lima Tahun** seperti sertifikasi Ahli K3 Umum dari Kemnaker."  
  > *(Dafa)*:  
  > *"Dan di sisi backend, saya mengimplementasikan fungsi deterministik `add_years_safely()`. Sistem secara otomatis menghitung `tgl_expired` persis dari tanggal terbit tanpa risiko bug tahun kabisat.  
  > Sistem juga mengkalkulasi selisih hari berjalan secara real-time terhadap tanggal hari ini untuk menyematkan status visual:  
  > Hijau atau AKTIF jika sisa hari lebih dari 60 hari.  
  > Kuning atau WARNING jika sisa hari berada di rentang 1 hingga 60 hari, yang terbagi dalam tahap persiapan anggaran H-60 dan tindak lanjut H-30.  
  > Serta Merah atau EXPIRED jika tanggal telah terlampaui.  
  > Logika ini berjalan otomatis tanpa intervensi manual staf."*

---

### SLIDE 09: ALUR MVC 2: TRANSAKSI ACID PERPANJANGAN & PROTEKSI RIWAYAT
- **Pembicara (PIC):** Ahmad Dafa Salam (Dafa)
- **Tujuan Psikologis & Pesan Kunci:** Memperlihatkan penyelesaian atas kelemahan paling fatal di prototipe lama (data hilang saat perpanjangan) dengan menggaransi keutuhan rekam jejak sertifikasi melalui transaksi atomik tingkat tinggi.
- **Elemen Visual yang Ditunjuk:** Diagram `diagram_aset/mvc_2_sertifikasi_perpanjangan.png`, menunjuk blok transaksi `BEGIN TRANSACTION`, langkah `INSERT` ke `riwayat_sertifikasi`, langkah `UPDATE` ke `sertifikasi`, dan perintah penutup `COMMIT`.
- **Naskah Bicara Verbatim:**
  > *"Bapak dan Ibu Evaluator, inilah terobosan rekayasa terpenting pada lapis logika bisnis kami.  
  > Pada prototipe UNESA terdahulu, ketika staf memperbarui sertifikat yang kedaluwarsa, berkas dan data lama langsung ditimpa dan lenyap selamanya. Audit trail pegawai rusak.  
  > Pada diagram MVC 2 ini, kami menerapkan **Transaksi Database ACID (Atomicity, Consistency, Isolation, Durability)**.  
  > Ketika staf mengklik 'Perpanjang Sertifikat', Controller membuka blok transaksi: `connection.begin()`.  
  > Langkah pertama yang dieksekusi secara wajib adalah menyalin seluruh rekaman masa lalu—nomor sertifikat lama, periode terbit lama, tanggal kedaluwarsa lama, hingga path berkas PDF lamanya—ke dalam tabel `riwayat_sertifikasi`.  
  > Hanya setelah langkah pertama berhasil 100%, sistem melanjutkan ke langkah kedua: memperbarui baris aktif di tabel `sertifikasi` dengan nomor, masa berlaku baru, dan berkas baru.  
  > Terakhir, Controller mengeksekusi `connection.commit()`.  
  > Jika terjadi pemadaman server atau kegagalan jaringan di tengah proses, seluruh tahapan dibatalkan secara atomik lewat `rollback`.  
  > Hasilnya: sertifikat lama dan riwayat perpanjangannya dijamin **100% aman, tidak akan pernah hilang, dan selalu dapat diakses kembali**."*

---

### SLIDE 10: STANDARISASI REPOSITORI PDF & MODULAR `FILEINGESTSERVICE`
- **Pembicara (PIC):** Ahmad Dafa Salam (Dafa)
- **Tujuan Psikologis & Pesan Kunci:** Membuktikan kerapian tata kelola aset digital korporat, proteksi berkas dari kerentanan keamanan siber, dan kesiapan arsitektur masa depan untuk integrasi pemindai cerdas OCR.
- **Elemen Visual yang Ditunjuk:** Pola Regex Tata Nama Berkas `{NID}_{NamaPegawai}_{KodeSertifikasi}_{Tahun}.pdf`, Diagram Validasi MIME Type di Lapis Service, dan Blok Arsitektur Plug-and-Play Auto-Slicer OCR.
- **Naskah Bicara Verbatim:**
  > *"Selain integritas basis data, kerapian repositori berkas fisik adalah prioritas kami.  
  > Melalui layanan `FileIngestService`, sistem tidak lagi membiarkan pengguna mengunggah nama berkas yang berantakan dari komputer masing-masing.  
  > Setiap berkas scan yang masuk secara otomatis divalidasi MIME type dan ekstensinya pada Controller.  
  > Jika valid, backend melakukan penamaan ulang berstandar korporat:  
  > Format baku yang kami tetapkan adalah: `{NID}_{NamaPegawai}_{KodeSertifikasi}_{Tahun}.pdf`.  
  > Sebagai contoh: `9510004D_Budi_Santoso_SKT-KIT-01_2026.pdf`.  
  > Berkas disimpan secara terstruktur di dalam direktori penyimpanan terisolasi.  
  > Yang terpenting, arsitektur `FileIngestService` ini kami rancang secara modular dan berkontrak *loose coupling*.  
  > Artinya, modul ini siap dihubungkan secara *plug-and-play* dengan engine masa depan seperti **Auto-Slicer OCR** untuk membaca nomor dan tanggal sertifikat dari lembar scan secara otomatis tanpa merombak arsitektur inti sistem."*

---

### SLIDE 11: ALUR MVC 3: ENGINE BULK INGESTION EXCEL & DEDUPLIKASI 4 PARAMETER
- **Pembicara (PIC):** Theo Kawalisa Pinem (Theo)
- **Hand-off dari Dafa:**  
  > *"Untuk memaparkan bagaimana ratusan baris data kepegawaian dapat dimasukkan sekaligus secara aman tanpa risiko data kembar, Theo akan menjelaskan engine bulk ingestion pada diagram MVC 3."*
- **Tujuan Psikologis & Pesan Kunci:** Meyakinkan tim operasional TDC bahwa impor berkas massal dari berbagai unit pembangkitan tidak akan merusak basis data berkat template baku dan filter anti-duplikat cerdas.
- **Elemen Visual yang Ditunjuk:** Diagram `diagram_aset/mvc_3_bulk_import_dedup.png`, menunjuk alur tombol template baku 10 kolom, pembacaan openpyxl in-memory, dan percabangan deduplikasi 4 parameter: `[Nama + NID + Judul + Tahun]`.
- **Naskah Bicara Verbatim:**
  > *"Terima kasih Dafa. Diagram MVC 3 ini menyajikan solusi tuntas atas kendala klasik Divisi TDC: berkas Excel yang berantakan dan data kembar akibat impor berulang kali.  
  > Solusi kami terdiri dari dua pilar utama:  
  > Pertama, kami menyediakan tombol unduh **Template Excel Baku 10 Kolom** berstandar warna korporat PLN `#035B71`. Urutan header kolom dikunci secara ketat, sehingga staf unit tidak dapat mengubah struktur yang diharapkan oleh parser backend.  
  > Kedua, saat berkas `.xlsx` diunggah ke `ImportDropzoneView`, Controller memproses data secara **in-memory menggunakan library openpyxl** tanpa menulis berkas sementara ke piringan disk, menjamin efisiensi I/O yang sangat tinggi.  
  > Sebelum perintah `INSERT` dieksekusi, Model menjalankan algoritma **Deduplikasi 4 Parameter**.  
  > Sistem mengevaluasi kunci gabungan: `[Nama Pegawai + NID + Judul Sertifikasi + Tahun]`.  
  > Mengapa empat parameter? Karena seorang pegawai dengan satu NID sah memiliki banyak sertifikasi berbeda dalam satu tahun, atau memperpanjang sertifikasi yang sama di tahun yang berbeda.  
  > Tetapi jika keempat parameter ini identik, sistem secara cerdas mendeteksi baris tersebut sebagai data duplikat human error.  
  > Baris duplikat di-skip otomatis tanpa menghentikan proses baris lainnya, dan sistem menampilkan ringkasan transparan: berapa baris berhasil masuk dan baris mana saja yang dilewati."*

---

### SLIDE 12: ANTARMUKA ANALITIK EKSEKUTIF & RESOLUSI UX TABEL
- **Pembicara (PIC):** Muhammad Fawwaz Dhawi (Fawwaz)
- **Hand-off dari Theo:**  
  > *"Bagaimana data yang terstruktur rapi ini diproyeksikan ke hadapan pimpinan eksekutif dan diselesaikan kendala kenyamanan antarmukanya, rekan kami Muhammad Fawwaz Dhawi akan mendemonstrasikannya."*
- **Tujuan Psikologis & Pesan Kunci:** Memukau evaluator dari sisi estetika profesional modern, ketepatan pilihan grafik analitik untuk pimpinan, dan pembuktian tuntas atas terselesaikannya bug Sticky Header yang selama ini mengganggu.
- **Elemen Visual yang Ditunjuk:** Mockup `ManajemenDashboardView`, Diagram Bar Chart & Donut Chart (Hijau-Kuning-Merah), Tombol Toggle `"Lihat Detail"`, serta Cuplikan CSS Sticky Header (`position: sticky; top: 0; z-index: 20`).
- **Naskah Bicara Verbatim:**
  > *"Terima kasih Theo. Selamat pagi Bapak dan Ibu Evaluator Divisi TDC.  
  > Dari sudut pandang antarmuka pengguna, sistem lama dinilai kurang ramah bagi level pengambil keputusan karena menampilkan Line Chart yang tidak memberikan makna proporsi dan langsung membentangkan ratusan baris tabel di bawahnya.  
  > Untuk peran **Manajemen**, kami merekayasa ulang `ManajemenDashboardView` menjadi panel analitik eksekutif modern:  
  > Pertama, kami mengganti grafik garis dengan **Bar Chart dan Donut Chart interaktif** berbasis palet warna baku PLN:  
  > Hijau untuk sertifikat aktif, Kuning untuk masa peringatan, dan Merah untuk status kedaluwarsa. Pimpinan dapat menangkap potret kepatuhan kompetensi hanya dalam tiga detik.  
  > Kedua, tabel rincian data di bawah grafik kami **sembunyikan secara default**. Manajemen disajikan tombol kendali elegan: **'Lihat Detail Tabel'**. Tabel hanya akan terbuka saat pimpinan membutuhkan analisis mendalam.  
  > Dan ketiga, kami menyelesaikan **bug teknis Sticky Header** yang selama ini dikeluhkan.  
  > Melalui rekayasa CSS murni pada elemen `thead` menggunakan properti `position: sticky; top: 0; z-index: 20` yang dikombinasikan dengan container overflow terisolasi, judul kolom tabel kini tetap menempel kokoh di bagian atas layar saat pengguna menggulir ratusan baris data pegawai.  
  > Antarmuka kini stabil, presisi, dan nyaman digunakan."*

---

### SLIDE 13: ALUR MVC 4: OTOMASI EMAIL KORPORAT DUAL-TIER & CC BUDGETING TDC
- **Pembicara (PIC):** Ahmad Dafa Salam (Dafa)
- **Hand-off dari Fawwaz:**  
  > *"Untuk menutup rangkaian inovasi sistem dengan mesin pengingat otomatis kedaluwarsa, Dafa akan menguraikan alur MVC 4."*
- **Tujuan Psikologis & Pesan Kunci:** Menegaskan nilai strategis sistem dalam mendukung perencanaan anggaran diklat TDC secara proaktif, mengeliminasi kerja manual staf, dan menjamin komunikasi bebas spam.
- **Elemen Visual yang Ditunjuk:** Diagram `diagram_aset/mvc_4_dashboard_manajemen_email.png`, menunjuk pemicu scheduler harian 07:30 WIB, pengelompokan Dual-Tier H-60 & H-30, tembusan CC ke Tim Perencanaan TDC, dan pengecekan anti-spam ke tabel `log_notifikasi_email`.
- **Naskah Bicara Verbatim:**
  > *"Terima kasih Fawwaz. Diagram pamungkas kami, MVC 4, menghadirkan fungsi proaktif yang mentransformasikan Divisi TDC dari unit reaktif menjadi unit yang terencana secara matang.  
  > Sesuai arahan evaluasi, notifikasi difokuskan 100% pada **Email Korporat Resmi** PLN NPS tanpa jalur pesan instan pribadi yang tidak terstandardisasi.  
  > Sistem mengoperasikan pemindai otomatis setiap hari pada pukul 07.30 WIB melalui `email_service.py`.  
  > Kami membagi pengingat ke dalam **arsitektur Dual-Tier**:  
  > Tingkat pertama adalah **H-60 (Dua Bulan sebelum Habis)**, ditujukan sebagai peringatan dini administratif dan dasar penganggaran perpanjangan diklat.  
  > Tingkat kedua adalah **H-30 (Satu Bulan sebelum Habis)**, sebagai peringatan mendesak untuk pelaksanaan sertifikasi ulang.  
  > Setiap email resmi yang dikirimkan ke pegawai secara otomatis menembuskan atau **men-CC alamat Tim Perencanaan TDC** di `perencanaan.tdc@plnnusantarapower.co.id`.  
  > Dengan demikian, bagian anggaran tidak akan pernah terlewat dalam menyusun alokasi biaya sertifikasi unit.  
  > Dan untuk mencegah banjir email atau spamming, Controller selalu mengecek tabel `log_notifikasi_email`.  
  > Jika untuk tahap H-60 status sudah `SENT`, sistem secara cerdas akan melewati pegawai tersebut dan baru akan mengirimkan kembali ketika ambang H-30 tercapai.  
  > Transmisi email berjalan efisien, terukur, dan tercatat dalam buku audit."*

---

### SLIDE 14: SINERGI TIM REKAYASA (TRIAD ENGINEERING ITS) & ALUR KERJA KOLABORATIF
- **Pembicara (PIC):** Ahmad Dafa Salam (Dafa), Theo Kawalisa Pinem (Theo), & Muhammad Fawwaz Dhawi (Fawwaz)
- **Tujuan Psikologis & Pesan Kunci:** Menunjukkan etos kerja tinggi, kedewasaan kolaborasi teknis, dan manajemen proyek modern dari mahasiswa ITS yang mampu menyelesaikan proyek perangkat lunak kompleks dalam 4 hari kerja tanpa cacat.
- **Elemen Visual yang Ditunjuk:** Peta Kerja Sprint 4 Hari (Selasa s.d. Jumat), Diagram Git Feature Branching (`dev-dafa`, `dev-theo`, `dev-fawwaz` ke `main`), dan Ringkasan Kontrak Integrasi.
- **Naskah Bicara Verbatim:**
  > *(Dafa)*:  
  > *"Bapak dan Ibu Evaluator, seluruh lompatan rekayasa yang kami tunjukkan bukanlah hasil kerja satu malam yang tergesa-gesa, melainkan buah dari orkestrasi Triad Engineering yang solid selama empat hari siklus Sprint.  
  > Sebagai Lead Architect, saya menyusun kontrak integrasi API dan arsitektur pengamanan backend, memastikan setiap request tervalidasi sebelum masuk ke penyimpanan."  
  > *(Theo)*:  
  > *"Dari sisi basis data, saya mengawal normalisasi skema 8 tabel, menyusun logika deduplikasi in-memory, serta memastikan integritas relasi antar tabel terjaga kokoh tanpa ada anomali modifikasi."  
  > *(Fawwaz)*:  
  > *"Dan dari sisi frontend serta penjaminan mutu, saya merekayasa antarmuka pengguna, memastikan pengalaman visual pimpinan terpenuhi secara prima, dan mengeksekusi rangkaian pengujian fungsional lintas skenario."  
  > *(Dafa)*:  
  > *"Dengan membagi alur kerja ke dalam tiga branch Git independen dan melakukan penggabungan harian pada pukul 17.00 WIB, kami berhasil mengeksekusi seluruh rencana kerja tanpa pernah mengalami satupun konflik kode.  
  > Kolaborasi inilah yang menjamin ketepatan waktu dan keandalan sistem kami."*

---

### SLIDE 15: VERIFIKASI KUALITAS (END-TO-END QA TESTING) & KEANDALAN SISTEM
- **Pembicara (PIC):** Muhammad Fawwaz Dhawi (Fawwaz)
- **Hand-off dari Dafa:**  
  > *"Kesiapan teknis sistem ini telah dibuktikan melalui pengujian mutu menyeluruh yang akan dilaporkan oleh Fawwaz."*
- **Tujuan Psikologis & Pesan Kunci:** Menyingkirkan segala keraguan teknis dari benak evaluator mengenai potensi bug atau kegagalan sistem saat sesi demonstrasi langsung.
- **Elemen Visual yang Ditunjuk:** Matriks Hasil Automated Test Suite (Day 1 s.d. Day 4: 100% Pass Rate), Grafik Cakupan Pengujian 4 Role Aktor, dan Indikator Kesiapan Live Demo.
- **Naskah Bicara Verbatim:**
  > *"Terima kasih Dafa. Sebelum membawa sistem ini ke hadapan Bapak dan Ibu Pimpinan, kami menempuh protokol pengujian perangkat lunak yang ketat.  
  > Kami menyusun dan mengeksekusi automated test suite menggunakan Pytest dan Playwright yang mencakup empat fase pengujian:  
  > Pengujian Day 1 menguji otentikasi login, hashing Bcrypt, penerbitan JWT, serta validasi Loop-Back saat kata sandi keliru dengan tingkat keberhasilan 100%.  
  > Pengujian Day 2 membuktikan integritas kalkulasi masa berlaku tiga dan lima tahun serta garansi nol persen kehilangan data pada transaksi perpanjangan ACID.  
  > Pengujian Day 3 memvalidasi pencegahan baris ganda pada bulk import Excel dan pengiriman email dual-tier anti-spam.  
  > Serta pengujian Day 4 yang menuntaskan verifikasi lintas peran aktor pada antarmuka pengguna.  
  > Seluruh skenario uji mencatatkan status hijau atau Lulus 100%.  
  > Sistem ini telah terverifikasi secara formal, stabil, dan siap untuk kami demonstrasikan secara langsung tanpa cela."*

---

### SLIDE 16: KESIMPULAN EKSEKUTIF & NILAI STRATEGIS BAGI PT PLN NPS
- **Pembicara (PIC):** Ahmad Dafa Salam (Dafa)
- **Hand-off dari Fawwaz:**  
  > *"Dan sebagai penutup kesimpulan nilai strategis sistem bagi PT PLN NPS, saya kembalikan kepada Dafa."*
- **Tujuan Psikologis & Pesan Kunci:** Menutup presentasi dengan elegan, merangkum dampak efisiensi bisnis nyata bagi Divisi TDC, dan membuka pintu dengan percaya diri menuju sesi demonstrasi langsung.
- **Elemen Visual yang Ditunjuk:** 4 Pilar Nilai Strategis Korporat (Regulatory Compliance, Operational Efficiency, Zero Data Loss, Proactive Budgeting) dan Teks Pembuka Sesi Live Demo.
- **Naskah Bicara Verbatim:**
  > *"Terima kasih Fawwaz. Bapak dan Ibu Pimpinan serta Tim Evaluator Divisi TDC PT PLN Nusantara Power Services,  
  > Sebagai kesimpulan eksekutif, transformasi sistem informasi yang kami selesaikan menghadirkan empat nilai strategis nyata bagi korporasi:  
  > Pertama, **Kepatuhan Regulasi Penuh**: Mengeliminasi risiko denda atau penghentian operasional pembangkit akibat keterlambatan sertifikasi DJK ESDM, Kemnaker, dan BNSP.  
  > Kedua, **Efisiensi Operasional**: Memangkas waktu impor data massal dari jam menjadi hitungan detik dengan jaminan proteksi data kembar.  
  > Ketiga, **Akuntabilitas Rekam Jejak 100%**: Menjamin data sertifikat masa lalu tersimpan abadi sebagai aset audit kepegawaian.  
  > Dan keempat, **Penganggaran Proaktif**: Menyelaraskan Divisi TDC dengan Tim Perencanaan melalui otomasi pengingat surel H-60 dan H-30.  
  > Kami percaya, karya rekayasa mahasiswa Teknik Komputer ITS ini mampu menjadi standar baru tata kelola pelatihan dan sertifikasi di lingkungan PT PLN Nusantara Power Services.  
  > Untuk membuktikan seluruh klaim rekayasa ini secara nyata, kami mengundang Bapak dan Ibu untuk menyaksikan Sesi Demonstrasi Langsung Sistem.  
  > Terima kasih. Wassalamu’alaikum Warahmatullahi Wabarakatuh."*

---

## BAB 13: Playbook Koreografi Demonstrasi Langsung (*Step-by-Step Live Demo Script*)

Sesi demonstrasi langsung dialokasikan selama **7 hingga 10 menit**. Koreografi ini dirancang secara taktis agar membuktikan seluruh 8 terobosan teknis secara mulus di hadapan evaluator.

```
+-----------------------------------------------------------------------------------+
|                           KOREOGRAFI LIVE DEMO (8-10 MENIT)                       |
+-----------------------------------------------------------------------------------+
| [Demo 1] Dafa & Fawwaz : Login 4 Aktor, Loop-Back Error, RBAC Kode Jabatan (2 mnt)|
| [Demo 2] Fawwaz        : View Manajemen, Bar/Donut Chart, Sticky Header (2 mnt)   |
| [Demo 3] Dafa          : Input 3/5 Th, Transaksi ACID & Modal Riwayat PDF (2 mnt) |
| [Demo 4] Theo          : Template Baku, Bulk Import Deduplikasi 4-Param (2 mnt)   |
| [Demo 5] Dafa          : Trigger Email H-60/H-30, Kop PLN & Log Anti-Spam (1.5 mnt|
+-----------------------------------------------------------------------------------+
```

---

## 13.1 Demo 1: Multi-Role Auth, Loop-Back Error, & RBAC Privilege Enforcement
- **Operator:** Fawwaz (Pengendali Mouse/Layar)  
- **Narator:** Dafa  
- **Durasi:** 2 Menit  
- **Langkah Taktis:**
  1. **Pembuktian Loop-Back Error:**  
     - Pada layar login, ketikkan NID `8810001A` dan masukkan kata sandi yang salah: `passwordsalah123`.  
     - Klik tombol **Login**.  
     - *Narasi Dafa:*  
       > *"Perhatikan layar Bapak/Ibu, ketika kata sandi salah, Controller seketika menolak otentikasi dan melakukan Loop-Back ke halaman LoginView tanpa menyentuh database operasional. Muncul toast alert merah: 'NID atau kata sandi tidak valid'."*
  2. **Login Role Admin TDC (`8810001A` / `pln12345`):**  
     - Masukkan sandi benar: `pln12345`. Klik **Login**.  
     - Tunjukkan bahwa navigasi sidebar menampilkan menu **Kelola Kode Jabatan**.  
     - *Narasi Dafa:*  
       > *"Saat masuk sebagai Admin TDC (Bambang Wicaksono), seluruh menu operasional terbuka, termasuk menu vital Master Kode Jabatan."*
  3. **Pembuktian Otorisasi RBAC Non-Admin (Staff `9210002B`):**  
     - Logout dari Admin. Login sebagai Staff TDC: NID `9210002B` / `pln12345`.  
     - Tunjukkan bahwa menu **Kelola Kode Jabatan** otomatis hilang dari sidebar.  
     - Buka console browser / ketik URL `/api/jabatan` langsung untuk membuktikan pertahanan backend.  
     - *Narasi Dafa:*  
       > *"Sekarang kita login sebagai Staff TDC (Sekar Ayu). Menu Kode Jabatan otomatis disembunyikan dari antarmuka. Bahkan jika staf mencoba mengakses endpoint backend secara langsung, middleware RBAC server seketika menolak dengan respon HTTP 403 Forbidden. Segregasi peran terjamin 100%."*

---

## 13.2 Demo 2: Executive Analytics Dashboard, Interactive Toggle, & High-Performance Sticky Header
- **Operator & Narator:** Fawwaz  
- **Durasi:** 2 Menit  
- **Langkah Taktis:**
  1. **Login Role Manajemen (`8510003C` / `pln12345`):**  
     - Logout, lalu login menggunakan akun Manajemen (Hendra Kusuma).  
     - Sistem langsung merutekan ke `ManajemenDashboardView`.  
     - *Narasi Fawwaz:*  
       > *"Sekarang kita beralih ke peran Manajemen. Layar pertama yang menyambut pimpinan bukanlah deretan tabel rumit, melainkan ringkasan visual tingkat tinggi: Bar Chart perbandingan status sertifikasi dan Donut Chart komposisi persentase. Warna hijau, kuning, dan merah langsung memperlihatkan rasio kepatuhan sertifikasi korporat."*
  2. **Pembuktian Toggle `"Lihat Detail"`:**  
     - Arahkan kursor ke bawah grafik. Tunjukkan bahwa area tabel dalam kondisi tersembunyi (*collapsed*).  
     - Klik tombol **`"Lihat Detail Tabel (150 Data)"`**. Tabel terbuka mulus dengan animasi CSS rapi.  
     - *Narasi Fawwaz:*  
       > *"Sesuai kebutuhan eksekutif, tabel rincian disembunyikan secara default agar tidak membingungkan. Ketika pimpinan membutuhkan rincian audit, cukup mengklik tombol 'Lihat Detail', dan tabel data langsung terbentang."*
  3. **Pembuktian Resolusi Bug CSS Sticky Header:**  
     - Gulirkan (*scroll*) tabel data ke bawah melewati puluhan hingga ratusan baris data pegawai.  
     - Tunjukkan bahwa baris kepala tabel (`<thead>`: NID, Nama Pegawai, Kode Sertifikasi, Masa Berlaku, Status) **tetap menempel kokoh di batas atas tabel**.  
     - *Narasi Fawwaz:*  
       > *"Dan inilah bukti perbaikan tuntas atas kendala Sticky Header pada sistem terdahulu. Saat saya menggulir tabel ke bawah, baris kepala tabel tetap menempel kokoh di atas. Membaca data ratusan pegawai kini sangat nyaman dan bebas disorientasi kolom."*

---

## 13.3 Demo 3: Dual-Mode Duration Logic, Atomic ACID Renewal, & Historical PDF Archive
- **Operator:** Fawwaz  
- **Narator:** Dafa  
- **Durasi:** 2 Menit  
- **Langkah Taktis:**
  1. **Diferensiasi Input 3/5 Tahun vs Pelatihan Non-Expired:**  
     - Login kembali sebagai Staff TDC (`9210002B`). Buka menu **Sertifikasi & Pelatihan**.  
     - Klik tombol **Tambah Sertifikasi Baru**. Pilih Pegawai: Budi Santoso (`9510004D`).  
     - Pilih Kode Sertifikasi: `SKT-KIT-01`. Tunjukkan bahwa sistem langsung menampilkan label: *Masa Berlaku Regulasi: 3 Tahun*. Input Tanggal Terbit: `10 Januari 2026`. Tanggal kedaluwarsa otomatis terisi: `10 Januari 2029`.  
     - Beralih ke tab **Input Pelatihan**. Pilih Judul Diklat: *Workshop Pemeliharaan Transformator*. Tunjukkan bahwa sistem langsung menyematkan badge: **`Non-Expired (Tanpa Kedaluwarsa)`**.  
     - *Narasi Dafa:*  
       > *"Sistem membedakan perlakuan secara dinamis. Sertifikasi kompetensi terikat pada durasi regulasi 3 atau 5 tahun dari tabel master, sementara pelatihan internal diakui sebagai non-expired tanpa tanggal kedaluwarsa."*
  2. **Eksekusi Transaksi ACID Perpanjangan Sertifikat:**  
     - Cari sertifikat Budi Santoso (`SKT-KIT-01`) yang berstatus `WARNING`.  
     - Klik tombol **Perpanjang Sertifikat**.  
     - Masukkan nomor sertifikat baru: `No. 999/DJK-TURBIN/2026`, tanggal baru, dan unggah berkas PDF baru. Klik **Simpan Pembaruan**.  
     - Sistem memproses via transaksi `BEGIN -> INSERT riwayat -> UPDATE sertifikasi -> COMMIT`.  
  3. **Inspeksi Modal Riwayat (`RiwayatModalView`) & Berkas PDF Lama:**  
     - Klik ikon **`Riwayat (History)`** pada baris sertifikat Budi Santoso.  
     - Modal terbuka: bagian atas menampilkan sertifikat aktif periode 2026–2029.  
     - Bagian bawah menampilkan arsip sertifikat lama periode 2023–2026 lengkap dengan tombol **Buka PDF Lama**.  
     - Buka PDF tersebut dan perlihatkan tata nama otomatisnya: `9510004D_Budi_Santoso_SKT-KIT-01_2023.pdf`.  
     - *Narasi Dafa:*  
       > *"Bapak dan Ibu Evaluator, perhatikan modal ini. Sertifikat aktif telah diperbarui, namun sertifikat lama tidak terhapus! Data lama dan berkas PDF periode sebelumnya tersimpan utuh di tabel riwayat dengan penamaan terstandarisasi. Ini membuktikan jaminan nol persen kehilangan data."*

---

## 13.4 Demo 4: Standardized Bulk Excel Ingestion, 4-Parameter Deduplication, & Multi-Sheet Export
- **Operator & Narator:** Theo  
- **Durasi:** 2 Menit  
- **Langkah Taktis:**
  1. **Pengunduhan Format Template Baku:**  
     - Buka menu **Bulk Ingestion Excel**.  
     - Klik tombol **Download Template Excel Baku (.xlsx)**. Buka file hasil unduhan.  
     - Perlihatkan 10 kolom ber-header warna korporat PLN `#035B71`.  
     - *Narasi Theo:*  
       > *"Untuk mengeliminasi kesalahan format, staf unit dapat mengunduh format template resmi 10 kolom ini. Tata letak kolom telah terstandarisasi."*
  2. **Eksekusi Bulk Import dengan Uji Baris Duplikat:**  
     - Siapkan berkas uji `sample_import_50_rows.xlsx` yang sengaja disisipkan baris kembar Budi Santoso (`9510004D`, Ahli K3 Umum, tahun 2025).  
     - Seret (*drag and drop*) berkas ke area Dropzone. Klik **Proses Import**.  
     - Tunjukkan notifikasi ringkasan:  
       *Total Baris Dibaca: 50 | Berhasil Masuk: 44 | Duplikat Dilewati: 6*.  
     - Buka rincian penolakan: terlihat bahwa baris ke-14 ditolak karena melanggar keunikan `[Nama + NID + Judul + Tahun]`.  
     - *Narasi Theo:*  
       > *"Engine import in-memory kami memproses 50 baris data dalam sepersekian detik. Perhatikan ringkasannya: 44 data baru sukses disimpan, dan 6 data yang kembar otomatis di-skip secara transparan. Database kita bebas dari redundansi."*
  3. **Ekspor Multi-Sheet Excel:**  
     - Klik tombol **Export Data Laporan**. Unduh berkas `.xlsx`.  
     - Buka berkas dan tunjukkan adanya tab sheet terpisah: **Sheet 1 Rekap Sertifikasi** dan **Sheet 2 Rekap Pelatihan**.  
     - *Narasi Theo:*  
       > *"Laporan rekapitulasi dapat diekspor kapan saja dengan format multi-sheet rapi yang memisahkan sertifikasi dan pelatihan, siap untuk kebutuhan audit eksternal."*

---

## 13.5 Demo 5: Automated Dual-Tier SMTP Email Reminders (H-60 / H-30) & Anti-Spam Audit Log
- **Operator:** Fawwaz  
- **Narator:** Dafa  
- **Durasi:** 1.5 Menit  
- **Langkah Taktis:**
  1. **Pemicuan Pemindaian Notifikasi:**  
     - Buka menu **Monitoring Notifikasi Email**.  
     - Klik tombol pemicu manual **Jalankan Pemindaian Pengingat Sekarang**.  
     - *Narasi Dafa:*  
       > *"Pada operasional riil, pemindaian ini berjalan otomatis setiap pukul 07.30 WIB. Di sini saya menekan tombol trigger untuk mendemonstrasikan eksekusinya."*
  2. **Inspeksi Surat Surel HTML Resmi & Tembusan CC:**  
     - Buka berkas pratinjau surat keluar di folder `storage/email_outbox/` (contoh: `email_H-60_9510004D_SKT-KIT-01.html`).  
     - Tunjukkan kop surat resmi PT PLN Nusantara Power Services, tabel data sertifikat yang mendekati kedaluwarsa, dan baris tembusan **CC: `perencanaan.tdc@plnnusantarapower.co.id`**.  
     - *Narasi Dafa:*  
       > *"Inilah wujud surat resmi berformat HTML yang diterima pegawai. Dan perhatikan baris tembusan ini: Tim Perencanaan TDC otomatis menerima salinan informasi ini untuk segera mengalokasikan anggaran perpanjangan diklat."*
  3. **Verifikasi Log Audit Anti-Spam:**  
     - Tunjukkan tabel `log_notifikasi_email` pada antarmuka. Terlihat rekaman status `SENT` dengan timestamp pengiriman.  
     - Klik tombol pemicu pemindaian sekali lagi. Tunjukkan bahwa sistem melaporkan: *0 email terkirim (seluruh data telah tercatat di log)*.  
     - *Narasi Dafa:*  
       > *"Dan ketika pemindaian dipicu kembali, sistem tidak mengirimkan email berulang karena status H-60 telah tercatat. Pegawai dan tim anggaran terbebas dari gangguan pesan spam. Tata kelola email terjaga secara sempurna."*

---

## BAB 14: Bank Pertanyaan Kritis Evaluasi & Jawaban Pertahanan Teknis Presisi Tinggi (32 Q&A Lengkap)

Bagian ini memuat **32 pertanyaan tajam dan mendalam** yang dirancang mengantisipasi seluruh kemungkinan pengujian dari Pimpinan dan Evaluator Divisi TDC, lengkap dengan strategi jawaban taktis dan rujukan bukti kode konkret.

---

## Seksi 14.1: Pertahanan Dafa (10 Q&A — Arsitektur MVC, Loop-Back, Auth/RBAC, ACID Perpanjangan, `FileIngestService`, & SMTP Email H-60/H-30)

#### Q01: "Mengapa Anda memaksakan pola MVC murni pada aplikasi web ini, bukankah menggabungkan pemrosesan langsung di file tampilan lebih cepat untuk prototipe magang?"
- **Sasaran Penguji:** Menguji kedewasaan arsitektural dan pandangan jangka panjang terhadap *maintainability*.
- **Jawaban Taktis Dafa:**  
  > *"Pola penggabungan kode di lapis tampilan adalah akar kegagalan prototipe terdahulu, Bapak/Ibu. Ketika logika otentikasi, kueri database, dan antarmuka bercampur, kode menjadi rapuh, sulit diuji, dan mustahil dikembangkan secara kolaboratif.  
  > Dengan Arsitektur MVC murni, kami menerapkan prinsip Single Responsibility. Jika Divisi TDC ingin mengganti mesin database atau mengubah tampilan antarmuka di masa depan, perubahan tersebut terisolasi pada layer masing-masing tanpa merusak logika bisnis inti di Controller. Ini menjamin sistem memiliki siklus hidup enterprise yang panjang."*
- **Bukti Kode:** Pemisahan ketat antara `views/` (hanya Jinja2/HTML), `controllers/` (penanganan HTTP request), dan `models/` (entitas SQLAlchemy).

---

#### Q02: "Jelaskan secara teknis apa yang dimaksud dengan alur balik atau Loop-Back Error saat pengguna salah memasukkan data, dan bagaimana mekanismenya di kode Anda?"
- **Sasaran Penguji:** Menguji pemahaman atas arahan reviu sebelumnya mengenai penanganan kesalahan input pengguna.
- **Jawaban Taktis Dafa:**  
  > *"Alur Loop-Back adalah mekanisme penanganan galat di mana validasi yang gagal pada layer Controller langsung memotong siklus eksekusi dan mengembalikan alur ke View pemanggil semula dengan membawa status kesalahan, tanpa pernah menyentuh atau membebani layer Model.  
  > Pada implementasi kami, ketika masukan tidak valid terdeteksi, Controller mengembalikan payload terstruktur yang mencantumkan field `loop_back_view`. Antarmuka menangkap sinyal ini untuk mempertahankan data masukan sebelumnya dan menampilkan pesan peringatan merah tepat di field yang salah, sehingga pengguna tidak perlu mengetik ulang seluruh form dari awal."*
- **Bukti Kode:** Lihat `controllers/auth_controller.py` dan `controllers/sertifikasi_controller.py` pada penanganan exception `ValidationError` yang mengembalikan respon JSON terstandarisasi.

---

#### Q03: "Bagaimana mekanisme JWT melindungi endpoint backend dari manipulasi pengguna jahat, dan mengapa tidak menggunakan session berbasis cookie biasa?"
- **Sasaran Penguji:** Menguji pemahaman standar keamanan aplikasi web modern.
- **Jawaban Taktis Dafa:**  
  > *"Session berbasis cookie menyimpan state di memori server, yang membatasi skalabilitas jika sistem di-deploy secara multi-instance atau containerized.  
  > Kami memilih JWT (JSON Web Token) karena bersifat stateless namun terproteksi secara kriptografis. Payload token yang memuat NID dan Role pengguna ditandatangani dengan algoritma HMAC-SHA256 menggunakan secret key server yang kuat. Jika seorang penyerang mencoba mengubah rolenya dari 'staff' menjadi 'admin' di browser, tanda tangan kriptografis token akan rusak seketika saat diverifikasi oleh middleware backend kami, dan request langsung ditolak dengan status 401 Unauthorized."*
- **Bukti Kode:** Fungsi `create_access_token()` dan `verify_token()` pada `services/auth_service.py`.

---

#### Q04: "Bagaimana Anda memastikan seorang Staff TDC tidak bisa memanggil API manipulasi Kode Jabatan secara ilegal melalui Postman atau cURL?"
- **Sasaran Penguji:** Menguji penerapan pengamanan di level server (*Server-Side Authorization*) vs proteksi tampilan semata.
- **Jawaban Taktis Dafa:**  
  > *"Kami tidak pernah mengandalkan penyembunyian menu di antarmuka sebagai lapis keamanan tunggal.  
  > Di sisi server, seluruh route yang memanipulasi Kode Jabatan (`POST`, `PUT`, `DELETE /api/jabatan`) diproteksi oleh middleware guard `require_admin`.  
  > Middleware ini mengekstrak JWT token dari header Authorization, mendekripsi payload-nya, dan memverifikasi apakah klaim `role == 'admin'`. Jika aktor memiliki role 'staff' atau lainnya, server langsung menghentikan request dan mengembalikan status HTTP 403 Forbidden sebelum fungsi controller sempat dipanggil."*
- **Bukti Kode:** Decorator/Dependency `require_admin` pada `services/rbac_middleware.py`.

---

#### Q05: "Bagaimana algoritma transaksi ACID perpanjangan sertifikat Anda menjamin bahwa data sertifikat tahun lalu benar-benar tidak terhapus jika tiba-tiba koneksi database terputus?"
- **Sasaran Penguji:** Menguji pemahaman integritas data relasional dan kontrol transaksi database.
- **Jawaban Taktis Dafa:**  
  > *"Kami memanfaatkan properti Atomicity dan Durability dari mesin InnoDB MySQL 8.0 melalui blok transaksi formal.  
  > Pada fungsi `renew_existing_sertifikasi()`, kami mengawali proses dengan `session.begin()`.  
  > Operasi pertama adalah melakukan `INSERT` data periode lama beserta path berkas PDF lamanya ke dalam tabel `riwayat_sertifikasi`.  
  > Operasi kedua adalah melakukan `UPDATE` data periode baru pada tabel `sertifikasi`.  
  > Kedua perintah ini berada dalam satu unit kerja. Jika koneksi terputus atau terjadi kegagalan sistem pada operasi kedua, perintah `COMMIT` tidak akan pernah dieksekusi, dan transaksi otomatis mengalami `ROLLBACK` penuh. Status database kembali persis ke kondisi awal sebelum perpanjangan dimulai. Tidak ada data yang menggantung atau terhapus secara parsial."*
- **Bukti Kode:** Blok `try ... session.commit() except ... session.rollback()` pada `services/sertifikasi_service.py`.

---

#### Q06: "Apa yang terjadi jika proses upload file PDF baru gagal di tengah jalan saat transaksi perpanjangan sedang berlangsung di database?"
- **Sasaran Penguji:** Menguji sinkronisasi antara integritas data di database dan penyimpanan berkas fisik di disk (*Filesystem vs Database Consistency*).
- **Jawaban Taktis Dafa:**  
  > *"Kami menerapkan strategi dua fase (*Two-Phase Staging*).  
  > Berkas PDF baru diunggah dan divalidasi terlebih dahulu ke direktori penampungan sementara (*staging*) oleh `FileIngestService`.  
  > Hanya jika berkas terbukti valid dan tersimpan aman di disk, transaksi database perpanjangan dieksekusi. Jika transaksi database berhasil di-commit, berkas di-rename ke format baku permanen.  
  > Namun jika transaksi database gagal dan melempar rollback, blok `finally/except` pada service kami akan memicu fungsi pembersihan (*cleanup*) untuk menghapus berkas sementara tersebut dari disk. Dengan demikian, tidak akan pernah ada berkas sampah yatim (*orphaned files*) di server."*
- **Bukti Kode:** Mekanisme penanganan rollback berkas pada `services/file_ingest_service.py`.

---

#### Q07: "Bagaimana FileIngestService Anda mengamankan server dari serangan peretasan berupa unggahan skrip berbahaya atau file executable yang sengaja diberi nama `.pdf`?"
- **Sasaran Penguji:** Menguji kesadaran keamanan siber (*File Upload Vulnerability*).
- **Jawaban Taktis Dafa:**  
  > *"Sistem kami tidak pernah mempercayai ekstensi nama berkas yang dikirimkan oleh klien.  
  > `FileIngestService` melakukan tiga lapis verifikasi:  
  > Pertama, pengecekan ekstensi berbasis whitelist ketat yang hanya mengizinkan ekstensi `.pdf`.  
  > Kedua, pemeriksaan MIME Type pada header berkas.  
  > Dan ketiga—yang paling krusial—pembacaan *Magic Bytes* atau signature awal dari file biner. Berkas PDF asli wajib memiliki awalan byte `%PDF-`. Jika penyerang mengunggah skrip PHP atau executable Windows yang dinamai `.pdf`, pembacaan magic bytes akan mendeteksi ketidakcocokan signature biner tersebut, seketika menolak unggahan, dan memicu Loop-Back Error dengan pesan 'Berkas korup atau bukan dokumen PDF valid'."*
- **Bukti Kode:** Fungsi `validate_pdf_magic_bytes()` pada `services/file_ingest_service.py`.

---

#### Q08: "Bagaimana rumus penentuan kategori sisa hari di backend Anda, dan bagaimana Anda menangani variasi jumlah hari dalam bulan atau tahun kabisat?"
- **Sasaran Penguji:** Menguji ketepatan logika penanggalan (*Date Arithmetic Edge Cases*).
- **Jawaban Taktis Dafa:**  
  > *"Untuk kalkulasi sisa hari, kami tidak melakukan estimasi pembagian rata-rata 30 hari, melainkan menggunakan operasi selisih tanggal mutlak Python `dateutil` dan `datetime.date`:  
  > $$\Delta t = \text{tgl\_expired} - \text{date.today()}$$  
  > Nilai $\Delta t$ integer tersebut kemudian diklasifikasikan:  
  > Jika $\Delta t > 60$, diklasifikasikan sebagai `AKTIF`.  
  > Jika $31 \le \Delta t \le 60$, masuk ke kategori `H-60`.  
  > Jika $0 \le \Delta t \le 30$, masuk ke kategori `H-30`.  
  > Dan jika $\Delta t < 0$, berstatus `EXPIRED`.  
  > Untuk penambahan 3 atau 5 tahun masa berlaku dari tanggal terbit, kami menyusun fungsi `add_years_safely()`. Jika seseorang terbit sertifikatnya pada tanggal kabisat 29 Februari, fungsi kami otomatis memetakan tanggal kedaluwarsa ke 28 Februari pada tahun target tanpa menimbulkan exception ValueError."*
- **Bukti Kode:** Fungsi `classify_reminder_tier()` dan `add_years_safely()` pada `services/sertifikasi_service.py`.

---

#### Q09: "Bagaimana sistem Anda menjamin pegawai yang sama tidak diberondong email pengingat setiap hari selama masa H-60 berlangsung?"
- **Sasaran Penguji:** Menguji logika idempoten dan pencegahan spam pada otomasi notifikasi.
- **Jawaban Taktis Dafa:**  
  > *"Otomasi pemindaian kami dikendalikan oleh prinsip idempoten berbasis audit log.  
  > Sebelum fungsi SMTP mengirimkan surel, Controller menjalankan query verifikasi ke tabel `log_notifikasi_email`:  
  > `SELECT COUNT(*) FROM log_notifikasi_email WHERE id_sertifikasi = :id AND tipe_pengingat = 'H-60' AND status_kirim = 'SENT'`  
  > Jika rekaman tersebut sudah ditemukan, pemindai langsung melewati (*skip*) baris tersebut. Pegawai bersangkutan tidak akan pernah dikirimi email H-60 lagi.  
  > Surel baru akan dipicu kembali hanya ketika sisa hari pegawai tersebut menyusut masuk ke ambang batas berikutnya, yaitu kategori H-30."*
- **Bukti Kode:** Fungsi `is_already_sent()` pada `services/email_service.py`.

---

#### Q10: "Mengapa Anda meniadakan fitur notifikasi WhatsApp dan bersikeras memfokuskan 100% pada Email Korporat PLN?"
- **Sasaran Penguji:** Menguji keselarasan keputusan teknis dengan standar tata kelola korporat PLN.
- **Jawaban Taktis Dafa:**  
  > *"Keputusan ini kami ambil berdasarkan arahan mentor TDC dan tiga pertimbangan arsitektural:  
  > Pertama, aspek formalitas korporat: pemberitahuan kedaluwarsa sertifikasi kompetensi ketenagalistrikan adalah urusan kedinasan resmi yang berkaitan erat dengan penganggaran diklat, sehingga saluran surel korporat `@plnnusantarapower.co.id` adalah saluran hukum yang sah dan memiliki jejak audit (*audit trail*).  
  > Kedua, integrasi tembusan CC: notifikasi wajib ditembuskan ke Tim Perencanaan TDC untuk dasar penganggaran, sesuatu yang tidak dapat difasilitasi secara rapi pada WhatsApp personal.  
  > Dan ketiga, keandalan operasional: nomor ponsel pegawai dapat berganti dan integrasi WhatsApp pihak ketiga tidak resmi rentan pemblokiran API, sementara akun surel korporat terdaftar mutlak di Active Directory PLN."*

---

## Seksi 14.2: Pertahanan Theo (8 Q&A — Skema 8 Tabel 3NF, Constraint `email_korporat`, Master 3/5 Tahun vs Pelatihan, Template Baku, & Deduplikasi 4 Parameter)

#### Q11: "Mengapa Anda memecah skema database menjadi 8 tabel terpisah, bukankah tabel denormalisasi yang lebih sedikit membuat kueri data menjadi lebih cepat?"
- **Sasaran Penguji:** Menguji pemahaman prinsip normalisasi data (3NF) dan integritas relasional.
- **Jawaban Taktis Theo:**  
  > *"Tabel denormalisasi memang mengurangi jumlah operasi JOIN, namun membuka celah anomali data yang sangat berbahaya: anomali penyisipan (*insertion anomaly*), anomali penghapusan (*deletion anomaly*), dan redundansi data masif.  
  > Dengan membagi ke dalam 8 tabel 3NF, setiap entitas memiliki batas tanggung jawab tunggal. Sebagai contoh, jika nama suatu jabatan diubah, kita cukup meng-update satu baris di tabel `kode_jabatan`, dan seluruh ribuan pegawai yang berelasi otomatis merefleksikan perubahan tersebut tanpa risiko ketidakkonsistenan data. Integritas data adalah prioritas utama pada sistem ketenagalistrikan."*
- **Bukti DDL:** Skema 8 tabel ternormalisasi pada `database_schema.sql`.

---

#### Q12: "Mengapa kolom `email_korporat` pada tabel `pegawai` Anda jadikan NOT NULL dan UNIQUE, bagaimana jika ada tenaga alih daya atau pegawai baru yang belum memiliki email resmi?"
- **Sasaran Penguji:** Menguji integritas constraint basis data dan penanganan kasus khusus kepegawaian.
- **Jawaban Taktis Theo:**  
  > *"Dalam tata kelola PT PLN Nusantara Power Services, setiap personel yang memegang sertifikasi kompetensi operasional pembangkitan terdaftar secara resmi di sistem korporat dan berhak atas akun surel kedinasan.  
  > Constraint `NOT NULL UNIQUE` kami pasang sebagai benteng pertahanan integritas modul notifikasi. Jika kolom surel dibiarkan NULL, maka saat scheduler pemindai kedaluwarsa berjalan, sistem akan melempar exception transmisi SMTP atau membuang siklus komputasi secara sia-sia.  
  > Untuk pegawai baru yang sedang dalam proses provisi email, pendaftaran di sistem ini diselaraskan dengan penerbitan akun korporat oleh divisi TI, sehingga tata kelola data kepegawaian tetap berada pada satu standar mutu tunggal."*
- **Bukti DDL:** `email_korporat VARCHAR(150) NOT NULL UNIQUE` pada definisi tabel `pegawai` di `database_schema.sql`.

---

#### Q13: "Bagaimana skema database Anda memfasilitasi perbedaan aturan bisnis antara sertifikasi yang memiliki masa berlaku regulasi dengan pelatihan rutin internal?"
- **Sasaran Penguji:** Menguji pemisahan model domain data (*Domain Data Modeling*).
- **Jawaban Taktis Theo:**  
  > *"Kami membedakan keduanya secara tegas pada entitas tabel yang terpisah:  
  > Untuk sertifikasi kompetensi, kami membuat tabel `sertifikasi` yang memiliki relasi Foreign Key wajib ke tabel `master_jenis_sertifikasi`. Dari tabel master inilah sistem mengambil atribut `masa_berlaku_tahun` (apakah 3 atau 5 tahun) untuk menghitung `tgl_expired`.  
  > Sedangkan untuk pelatihan rutin internal, kami menyusun tabel `pelatihan` independen dengan atribut `is_non_expired TINYINT DEFAULT 1`. Tabel ini tidak memiliki kolom `tgl_expired`.  
  > Pemisahan fisik tabel ini menjamin modul kalkulasi kedaluwarsa dan pemindai email tidak akan pernah salah menarik data pelatihan internal sebagai sertifikasi yang kedaluwarsa."*
- **Bukti DDL:** Tabel `sertifikasi` vs tabel `pelatihan` pada `database_schema.sql`.

---

#### Q14: "Mengapa Anda bersikukuh bahwa validasi anti-duplikat pada bulk import harus memeriksa 4 parameter, bukan cukup NID dan Judul Sertifikasi saja?"
- **Sasaran Penguji:** Menguji ketajaman logika bisnis dan pencegahan false-positive rejection.
- **Jawaban Taktis Theo:**  
  > *"Jika kita hanya memeriksa NID dan Judul Sertifikasi, sistem akan melakukan *false-positive rejection* saat seorang pegawai memperpanjang sertifikasi yang sama di tahun yang berbeda. Sebagai contoh, Budi Santoso mengambil sertifikasi K3 pada tahun 2020, dan memperbaruinya di tahun 2025. Jika kuncinya hanya NID + Judul, sertifikasi perpanjangan 2025 akan ditolak karena dianggap kembar dengan tahun 2020.  
  > Sebaliknya, jika kita hanya memeriksa NID saja, seorang pegawai tidak akan bisa menginput dua sertifikasi berbeda dalam satu tahun.  
  > Maka dari itu, rumus kombinasi empat parameter:  
  > $$\text{Key} = [\text{Nama Pegawai} + \text{NID} + \text{Judul} + \text{Tahun}]$$  
  > adalah formula matematis paling presisi untuk mengunci baris data yang benar-benar merupakan redundansi akibat kelalaian manusia (*human error*)."*
- **Bukti Kode:** Fungsi pengecekan deduplikasi 4 parameter pada `services/bulk_import_service.py`.

---

#### Q15: "Bagaimana mekanisme penanganan bulk import jika di dalam file Excel terdapat NID pegawai yang belum pernah terdaftar di tabel pegawai?"
- **Sasaran Penguji:** Menguji ketahanan parser terhadap inkonsistensi data eksternal (*Auto-Provisioning Graceful Handling*).
- **Jawaban Taktis Theo:**  
  > *"Pada `bulk_import_service.py`, kami mengimplementasikan mekanisme *Graceful Auto-Provisioning*.  
  > Ketika parser membaca suatu baris dan mendeteksi bahwa NID tersebut belum ada di tabel `pegawai`, sistem tidak langsung mematikan proses import secara fatal.  
  > Sistem akan membaca kolom NID, Nama, dan Surel pada baris Excel tersebut, lalu secara otomatis mendaftarkan entitas pegawai baru ke tabel `pegawai` dengan mengaitkannya pada Kode Jabatan standar sementara.  
  > Setelah pegawai baru terdaftar, rekaman sertifikasinya langsung dikaitkan melalui Foreign Key. Dengan demikian, staf TDC tidak perlu membuang waktu untuk menginput master pegawai secara manual satu per satu sebelum melakukan bulk import."*
- **Bukti Kode:** Blok logika pendaftaran otomatis pegawai pada `services/bulk_import_service.py`.

---

#### Q16: "Mengapa Anda memilih pembacaan berkas Excel secara in-memory menggunakan openpyxl daripada menyimpannya terlebih dahulu ke disk server?"
- **Sasaran Penguji:** Menguji efisiensi arsitektur I/O dan manajemen resource server.
- **Jawaban Taktis Theo:**  
  > *"Menyimpan berkas Excel yang diunggah ke disk server menciptakan beban operasi I/O penyimpanan fisik, membutuhkan manajemen pembersihan berkas sementara (*garbage collection*), dan menimbulkan risiko keamanan jika direktori temporer dapat diakses pihak luar.  
  > Dengan membaca aliran biner berkas secara in-memory melalui `io.BytesIO` dan parser `openpyxl(read_only=True)`, berkas diproses langsung pada memori RAM dalam hitungan milidetik dan seketika dilepaskan setelah eksekusi selesai. Pendekatan ini menghasilkan performa impor yang sangat cepat sekaligus menjaga disk server tetap bersih dari penumpukan berkas sementara."*
- **Bukti Kode:** Pemrosesan stream in-memory pada `controllers/bulk_import_controller.py`.

---

#### Q17: "Bagaimana Anda menjamin konsistensi relasi antara tabel `sertifikasi` dan tabel `riwayat_sertifikasi` ketika suatu saat data induk pegawai dihapus?"
- **Sasaran Penguji:** Menguji pemahaman cascading rules dan kebijakan integritas referensial.
- **Jawaban Taktis Theo:**  
  > *"Di lingkungan data enterprise ketenagalistrikan, penghapusan fisik (*hard delete*) pada data induk kepegawaian adalah tindakan terlarang karena akan merusak rekam jejak audit historis.  
  > Kami menerapkan kebijakan *Soft-Delete* pada tabel `pegawai` menggunakan flag `status_aktif = 0`.  
  > Pada level basis data, relasi Foreign Key dari tabel `sertifikasi` dan `riwayat_sertifikasi` ke tabel `pegawai` dikonfigurasikan dengan aturan `ON DELETE RESTRICT`. Artinya, basis data secara otomatis menolak perintah penghapusan fisik jika seorang pegawai masih memiliki rekaman sertifikasi atau riwayat aktif. Ini menjamin riwayat audit sertifikasi korporat tidak akan pernah terputus relasinya (*broken relation*)."*
- **Bukti DDL:** Deklarasi foreign key constraint `RESTRICT` pada `database_schema.sql`.

---

#### Q18: "Bagaimana struktur ekspor Excel multi-sheet Anda dirancang agar siap diaudit langsung oleh inspektur dari DJK ESDM atau auditor eksternal?"
- **Sasaran Penguji:** Menguji kesiapan sistem terhadap kebutuhan audit kepatuhan regulasi (*Compliance Reporting*).
- **Jawaban Taktis Theo:**  
  > *"Modul ekspor laporan kami (`GET /api/export/excel`) menghasilkan workbook `.xlsx` yang memisahkan ranah regulasi secara terstruktur:  
  > **Sheet 1 — Rekapitulasi Sertifikasi Regulasi**: Memuat daftar sertifikasi kompetensi berdasar masa berlaku, lengkap dengan Nomor Registrasi Sertifikat, Lembaga Penerbit (DJK/BNSP/Kemnaker), Tanggal Kadaluarsa, dan Indikator Kepatuhan (Aktif/Warning/Expired).  
  > **Sheet 2 — Rekapitulasi Pelatihan Internal**: Memuat catatan pengembangan SDM internal yang berstatus non-expired.  
  > Seluruh sheet dilengkapi dengan header baku korporat, lebar kolom yang otomatis presisi (*auto-fit*), dan tanggal cetak audit, sehingga laporan dapat langsung dicetak atau diserahkan ke auditor regulasi tanpa perlu pengeditan manual."*
- **Bukti Kode:** Fungsi pembangkit berkas Excel multi-sheet pada `services/bulk_import_service.py`.

---

## Seksi 14.3: Pertahanan Fawwaz (8 Q&A — Dashboard Eksekutif Bar/Donut Chart, Toggle `"Lihat Detail"`, Resolusi Bug CSS Sticky Header, Modal Riwayat PDF, & End-to-End QA Testing)

#### Q19: "Mengapa Anda mengganti Line Chart pada prototipe lama menjadi Bar Chart dan Donut Chart pada tampilan Manajemen?"
- **Sasaran Penguji:** Menguji pemahaman prinsip visualisasi data (*Data Visualization Best Practices*).
- **Jawaban Taktis Fawwaz:**  
  > *"Line Chart secara fundamental dirancang untuk memvisualisasikan data runtun waktu kontinu (*continuous time-series data*), seperti fluktuasi beban daya listrik dari jam ke jam. Menggunakan grafik garis untuk membandingkan status kategori sertifikasi pada satu titik evaluasi adalah kesalahan kaidah visualisasi yang membingungkan pimpinan.  
  > Kami menggantinya dengan kombinasi dua visualisasi yang tepat guna:  
  > **Bar Chart (Diagram Batang)** untuk membandingkan volume absolut sertifikat Aktif, Warning, dan Expired antar kategori atau tahun evaluasi.  
  > Dan **Donut Chart (Diagram Lingkaran Berongga)** untuk memberikan visualisasi proporsi persentase kepatuhan secara instan. Pimpinan dapat langsung melihat apakah porsi sertifikat aktif korporat telah memenuhi target di atas 80% hanya dalam pandangan sekilas."*
- **Bukti Implementasi:** Komponen visualisasi Chart.js pada `public/js/dashboard_manajemen.js`.

---

#### Q20: "Mengapa tabel rincian data di bawah grafik harus disembunyikan secara default pada tampilan Manajemen, bukankah pimpinan ingin melihat data selengkap mungkin?"
- **Sasaran Penguji:** Menguji empati desain UX terhadap persona pengguna eksekutif (*Executive Persona UX*).
- **Jawaban Taktis Fawwaz:**  
  > *"Pimpinan eksekutif beroperasi pada level pengambilan keputusan strategis (*Executive Summary Level*), bukan verifikasi administratif baris demi baris.  
  > Membentangkan ratusan baris tabel langsung di bawah grafik menciptakan *cognitive overload* atau beban visual berlebih yang mengalihkan perhatian pimpinan dari angka metrik utama.  
  > Dengan menyembunyikan tabel secara default dan menyediakan tombol kendali interaktif **'Lihat Detail Tabel'**, kami menerapkan prinsip *Progressive Disclosure*: menyajikan ringkasan terlebih dahulu, dan memberikan akses rincian mendalam hanya ketika pimpinan membutuhkan analisis penelusuran (*drill-down analysis*). Ini adalah standar antarmuka dashboard eksekutif modern."*
- **Bukti Implementasi:** Logika toggle collapse interaktif pada `views/manajemen/ManajemenDashboardView.html`.

---

#### Q21: "Jelaskan apa akar masalah teknis bug Sticky Header pada tabel prototipe lama dan bagaimana Anda menyelesaikannya secara tuntas di CSS?"
- **Sasaran Penguji:** Menguji penguasaan teknis CSS murni (*CSS Layout Engine & Stacking Context*).
- **Jawaban Taktis Fawwaz:**  
  > *"Pada prototipe lama UNESA, properti `position: sticky; top: 0` gagal berfungsi karena elemen induk tabel (*parent container*) memiliki properti CSS `overflow: hidden` atau tidak memiliki batas ketinggian (*height/max-height*) yang terdefinisi secara eksplisit. Akibatnya, konteks scroll (*scroll context*) terjadi pada level jendela browser global (`window`), sehingga elemen `thead` ikut terdorong ke atas dan menghilang.  
  > Solusi tuntas yang saya terapkan:  
  > Pertama, membungkus tabel dalam container khusus dengan batasan ketinggian dan overflow terkontrol: `.table-responsive-container { max-height: 65vh; overflow-y: auto; }`.  
  > Kedua, memberikan deklarasi sticky eksplisit pada elemen `th`:  
  > `thead th { position: sticky; top: 0; background-color: #F8FAFC; z-index: 20; box-shadow: 0 1px 2px rgba(0,0,0,0.05); }`.  
  > Dengan isolasi stacking context ini, header tabel dijamin menempel kokoh di bagian atas container saat ribuan baris digulir."*
- **Bukti Kode:** Aturan CSS tabel pada `public/css/tables.css`.

---

#### Q22: "Bagaimana antarmuka Modal Riwayat (`RiwayatModalView`) Anda membantu pembuktian audit bahwa sertifikat lama tidak pernah hilang?"
- **Sasaran Penguji:** Menguji rancangan UX untuk kebutuhan pembuktian transparansi data (*Audit Trail Visualization*).
- **Jawaban Taktis Fawwaz:**  
  > *"Modal Riwayat kami rancang dengan pendekatan *Two-Tier Timeline Card*:  
  > Kartu teratas menampilkan **Sertifikat Aktif Berjalan** dengan badge status hijau/kuning, tanggal kedaluwarsa terbaru, dan tautan berkas PDF aktif.  
  > Tepat di bawahnya, terdapat panel **Arsip Rekam Jejak Historis** yang disusun secara kronologis mundur berdasarkan data dari tabel `riwayat_sertifikasi`.  
  > Setiap baris arsip menampilkan nomor sertifikat periode lama, masa berlaku yang telah dilewati, tanggal pengarsipan, serta tombol unduh berkas PDF fisik masa lalu yang dinamai berstandar.  
  > Antarmuka ini memberikan bukti visual transparan kepada pimpinan dan auditor bahwa riwayat kompetensi pegawai tersimpan abadi dari periode ke periode."*
- **Bukti Implementasi:** Komponen `RiwayatModalView` pada `views/modals/riwayat_modal.html`.

---

#### Q23: "Bagaimana Dropzone UI Anda mengomunikasikan hasil bulk import yang memiliki baris duplikat kepada staf TDC tanpa membuat mereka panik?"
- **Sasaran Penguji:** Menguji penyampaian umpan balik kesalahan (*Error Feedback & User Reassurance*).
- **Jawaban Taktis Fawwaz:**  
  > *"Kami menghindari pesan galat biner yang kasar seperti 'Import Gagal'.  
  > Antarmuka Dropzone kami menyajikan **Kartu Ringkasan Hasil Eksekusi** dengan segregasi warna yang informatif:  
  > Kotak hijau menampilkan jumlah baris data baru yang sukses dimasukkan: *'44 Data Berhasil Disimpan'*.  
  > Kotak amber menampilkan jumlah baris duplikat yang diamankan: *'6 Data Kembar Dilewati (Skipped)'*.  
  > Di bawah kotak ringkasan, kami sediakan tabel lipat (*accordion*) yang memperlihatkan nomor baris Excel yang duplikat beserta alasan penolakannya (misal: 'NID 9510004D untuk sertifikat K3 tahun 2025 sudah terdaftar').  
  > Dengan transparansi ini, staf mengetahui persis bahwa sistem bekerja cerdas melindungi integritas data tanpa perlu panik mengulang proses import."*
- **Bukti Implementasi:** Komponen alert feedback pada `public/js/import_dropzone.js`.

---

#### Q24: "Bagaimana Anda menjamin responsivitas antarmuka sistem ini saat diakses melalui laptop pimpinan beresolusi 1366x768 hingga monitor rapat 4K?"
- **Sasaran Penguji:** Menguji desain antarmuka adaptif lintas perangkat (*Responsive Web Design*).
- **Jawaban Taktis Fawwaz:**  
  > *"Antarmuka kami dibangun menggunakan sistem Grid dan Flexbox modern berbasis standar CSS Tailwind/Bootstrap kustom yang sepenuhnya responsif.  
  > Kami menerapkan breakpoint adaptif:  
  > Pada layar beresolusi standar laptop rapat (1366x768), panel Bar Chart dan Donut Chart secara fleksibel membagi lebar 50:50 dengan batas tinggi canvas yang terkunci agar tidak memakan ruang vertikal.  
  > Pada layar proyektor resolusi rendah, tata letak otomatis beralih menjadi susunan vertikal bertumpuk yang proporsional.  
  > Kontainer tabel selalu dikunci dengan properti horizontal scrolling terisolasi (`overflow-x: auto`), sehingga tabel lebar dengan 10 kolom tidak akan pernah merusak layout utama atau menimbulkan scrollbar liar pada body halaman."*
- **Bukti Kode:** Media queries dan grid layout pada `public/css/responsive.css`.

---

#### Q25: "Jelaskan cakupan dan metodologi pengujian otomatis End-to-End QA yang Anda jalankan dari Day 1 sampai Day 4!"
- **Sasaran Penguji:** Menguji profesionalitas pengujian perangkat lunak (*Software Quality Assurance Methodology*).
- **Jawaban Taktis Fawwaz:**  
  > *"Kami menerapkan piramida pengujian perangkat lunak yang mencakup Unit Testing, Integration Testing, dan End-to-End Browser Testing menggunakan Pytest dan Playwright:  
  > **Day 1 Test Suite:** Menguji fungsionalitas otentikasi, enkripsi kata sandi Bcrypt, penerbitan JWT, serta validasi Loop-Back saat kata sandi salah.  
  > **Day 2 Test Suite:** Menguji logika durasi 3 dan 5 tahun serta verifikasi keutuhan data pada transaksi perpanjangan ACID di tabel riwayat.  
  > **Day 3 Test Suite:** Menguji engine openpyxl, pencegahan baris duplikat 4 parameter, serta simulasi pengiriman surel H-60/H-30 bertembusan CC.  
  > **Day 4 Test Suite:** Menjalankan automated smoke test yang mensimulasikan interaksi klik pengguna nyata untuk keempat peran aktor (Admin, Staff, Manajemen, Viewer).  
  > Seluruh skenario pengujian mencatatkan tingkat kelulusan 100% tanpa satupun regresi cacat."*
- **Bukti Uji:** Skrip pengujian otomatis pada direktori `tests/` dan `tests/e2e/smoke_playwright.py`.

---

#### Q26: "Bagaimana antarmuka Anda menangani kondisi jaringan lambat saat mengunggah berkas PDF berukuran relatif besar?"
- **Sasaran Penguji:** Menguji penanganan status asinkron antarmuka (*Asynchronous Loading State & UX Feedback*).
- **Jawaban Taktis Fawwaz:**  
  > *"Kami menerapkan penanganan asinkron berbasis Promise dengan indikator visual aktif (*Active Loading State*).  
  > Ketika tombol simpan atau unggah diklik:  
  > Tombol seketika dinonaktifkan (`disabled = true`) dan label tombol berubah menjadi spinner animasi: *'Mengunggah & Memvalidasi Berkas...'* untuk mencegah pengiriman ganda akibat klik ganda pengguna (*double-submit prevention*).  
  > Pada area Dropzone, kami menyajikan progress-bar persentase unggahan.  
  > Jika jaringan terputus di tengah jalan, sistem menangkap rejection event, mengembalikan tombol ke keadaan aktif, dan memunculkan toast alert merah yang ramah: *'Koneksi terputus, berkas gagal diunggah. Silakan coba kembali.'* Pengguna selalu memegang kendali atas status aplikasi."*
- **Bukti Kode:** Event handler form submit pada `public/js/sertifikasi_form.js`.

---

## Seksi 14.4: Pertahanan Strategis Bersama (6 Q&A — Keamanan Produksi, Skalabilitas Data Ribuan Pegawai, Kompresi PDF, Backup Database, & Integrasi Masa Depan Auto-Slicer OCR)

#### Q27: "Bagaimana kesiapan arsitektur sistem ini jika diterapkan di lingkungan produksi server on-premise PLN dengan ribuan data pegawai dan akses serentak?"
- **Sasaran Penguji:** Menguji kesiapan skalabilitas produksi (*Production Readiness & Concurrency*).
- **Jawaban Taktis Bersama (Dafa & Theo):**  
  > *(Dafa)*: *"Dari sisi backend, arsitektur RESTful berbasis FastAPI/Python yang kami bangun bersifat stateless dan mendukung konkurensi tinggi melalui worker Asynchronous Server Gateway Interface (ASGI seperti Uvicorn/Gunicorn). Backend ini siap dipasang di balik reverse-proxy Nginx dengan konfigurasi load balancing multi-worker."*  
  > *(Theo)*: *"Dari sisi basis data, skema MySQL 8.0 kami telah dilengkapi dengan pengindeksan strategis (*B-Tree Indexing*) pada kolom yang sering dicari: `nid`, `kode_sertifikasi`, `status_masa_berlaku`, dan `tgl_expired`. Kueri analitik dashboard yang kami susun menggunakan klausa agregasi terindeks yang mengeksekusi data puluhan ribu rekaman dalam waktu kurang dari 50 milidetik."*

---

#### Q28: "Bagaimana strategi pengelolaan kapasitas media penyimpanan jika ribuan berkas scan PDF sertifikat terus bertambah setiap tahunnya?"
- **Sasaran Penguji:** Menguji perencanaan kapasitas infrastruktur penyimpanan (*Storage Capacity Planning & Optimization*).
- **Jawaban Taktis Bersama (Dafa & Fawwaz):**  
  > *(Fawwaz)*: *"Di sisi antarmuka, kami menerapkan kompresi dokumen sisi klien (*client-side canvas/PDF pre-compression*) sebelum berkas dikirimkan, memastikan berkas scan beresolusi tinggi dioptimasi ke batas wajar tanpa mengurangi keterbacaan teks sertifikat."*  
  > *(Dafa)*: *"Di sisi server, `FileIngestService` membatasi ukuran maksimal berkas sebesar 5 MB per sertifikat. Dengan rata-rata berkas terkompresi sebesar 300 KB, penyimpanan 10.000 sertifikat kompetensi hanya membutuhkan ruang sekitar 3 GB. Struktur direktori kami partisi secara hierarkis per tahun dan unit: `storage/sertifikat/{tahun}/{kode_unit}/` untuk menghindari penumpukan ribuan berkas dalam satu folder tunggal sistem operasi."*

---

#### Q29: "Bagaimana arsitektur sistem ini mendukung rencana pengembangan masa depan untuk integrasi modul Auto-Slicer OCR pembaca sertifikat otomatis?"
- **Sasaran Penguji:** Menguji rancangan sistem yang dapat diperluas (*Extensibility & Loose Coupling*).
- **Jawaban Taktis Bersama (Dafa & Theo):**  
  > *(Dafa)*: *"Inilah keunggulan desain berorientasi layanan kami. Layanan `FileIngestService` bertindak sebagai pintu gerbang modular berkontrak longgar (*loose coupling*).  
  > Ketika modul kecerdasan buatan Auto-Slicer OCR siap diimplementasikan, modul tersebut cukup disuntikkan ke dalam alur ingesti sebagai pre-processor.  
  > Alurnya: berkas PDF dipindai oleh OCR, teks nomor sertifikat, tanggal terbit, dan masa berlaku diekstraksi ke format JSON, lalu JSON tersebut langsung diteruskan ke Controller untuk mengisi form secara otomatis.  
  > Arsitektur MVC dan skema basis data kami tidak perlu dirombak sama sekali."*

---

#### Q30: "Bagaimana rencana prosedur pencadangan data (*Backup & Disaster Recovery*) untuk memastikan data riwayat sertifikasi aman dari kerusakan fatal?"
- **Sasaran Penguji:** Menguji tata kelola perlindungan data dan kelangsungan bisnis (*Disaster Recovery & Business Continuity*).
- **Jawaban Taktis Bersama (Theo & Dafa):**  
  > *(Theo)*: *"Kami merancang prosedur pencadangan otomatis dua lapis:  
  > Untuk basis data MySQL 8.0, cron job harian mengeksekusi utilitas `mysqldump` dengan opsi `--single-transaction` pada pukul 01.00 WIB untuk menghasilkan dump biner terkompresi tanpa mengunci tabel operasional.  
  > Untuk direktori berkas PDF `storage/`, sinkronisasi inkremental dijalankan menggunakan `rsync` ke server penyimpanan cadangan (*secondary storage target*) terisolasi."*  
  > *(Dafa)*: *"Kedua arsip cadangan dienkripsi dan diuji integritas pemulihannya (*recovery drill*) secara periodik, menjamin RPO (*Recovery Point Objective*) kurang dari 24 jam dan RTO (*Recovery Time Objective*) kurang dari 30 menit jika terjadi insiden darurat."*

---

#### Q31: "Bagaimana sistem Anda melindungi kerahasiaan data kepegawaian antar sesama pegawai (Data Privacy & Segregation)?"
- **Sasaran Penguji:** Menguji kepatuhan terhadap regulasi pelindungan data pribadi (UU PDP).
- **Jawaban Taktis Bersama (Dafa & Fawwaz):**  
  > *(Dafa)*: *"Kami menerapkan segregasi data horizontal pada lapis Controller dan Model.  
  > Ketika seorang pengguna dengan role 'viewer' (pegawai biasa) mengakses endpoint profil dan sertifikasi, kueri database secara otomatis mengunci parameter: `WHERE id_pegawai = :token_user_id`.  
  > Server mengabaikan parameter ID yang dikirim dari browser dan hanya membaca ID yang tertera pada JWT Token terotentikasi. Pegawai biasa secara mutlak tidak dapat mengintip riwayat sertifikasi, nomor induk, atau data evaluasi pegawai lain."*  
  > *(Fawwaz)*: *"Di sisi antarmuka, navigasi pencarian global dan daftar master pegawai disembunyikan sepenuhnya dari pandangan aktor Viewer. Privasi data terjaga sesuai amanat regulasi perlindungan data."*

---

#### Q32: "Secara konkret, apa nilai efisiensi dan Return on Investment (ROI) operasional terbesar yang diberikan sistem baru ini kepada Divisi TDC dibanding cara lama?"
- **Sasaran Penguji:** Menguji pemahaman dampak nilai bisnis nyata bagi pemangku kepentingan (*Business Value & Executive ROI*).
- **Jawaban Taktis Bersama (Dafa, Theo, Fawwaz):**  
  > *(Dafa)*: *"Nilai efisiensi terbesar tercermin dalam tiga metrik operasional terukur:  
  > Pertama, **Eliminasi 100% Jam Kerja Manual Pengecekan Kedaluwarsa**: Staf TDC tidak perlu lagi menyisir ribuan baris spreadsheet setiap bulan; mesin otomatis H-60 dan H-30 bekerja secara proaktif dan tepat sasaran.  
  > Kedua, **Kepastian Anggaran Tanpa Kejutan**: Dengan notifikasi dini bertembusan ke Tim Perencanaan TDC dua bulan sebelum masa berlaku habis, proses pengusulan anggaran diklat menjadi terencana, terhindar dari pengeluaran mendadak yang tidak efisien."*  
  > *(Theo)*: *"Ketiga, **Nol Persen Risiko Hukum Regulasi Ketenagalistrikan**: Menghilangkan risiko kelalaian operasional pembangkit akibat personil yang bekerja dengan sertifikasi kedaluwarsa, yang dapat berujung pada sanksi administratif inspektur ketenagalistrikan atau pembatalan klaim asuransi aset pembangkitan."*  
  > *(Fawwaz)*: *"Dan keempat, **Peningkatan Produktivitas Eksekutif**: Pimpinan TDC kini memperoleh visibilitas penuh atas status kompetensi ribuan personel dalam hitungan detik melalui antarmuka analitik yang jernih dan terpercaya."*

---

## BAB 15: Lembar Contekan Kilat 1 Halaman (*Last-Minute Executive Cheat Sheet*)

*Cetak atau simpan lembar ini di ponsel/catatan saku Dafa, Theo, dan Fawwaz untuk dibaca 5 menit sebelum memasuki ruang presentasi dan evaluasi.*

---

## 15.1 Matriks Kredensial Akun Uji Demo

| Peran Aktor | NID Login | Kata Sandi | Nama Personel Akun Uji | Menu Kunci yang Terbuka | Menu yang Wajib Terkunci |
| :--- | :---: | :---: | :--- | :--- | :--- |
| **Admin TDC** | `8810001A` | `pln12345` | Bambang Wicaksono | **Kelola Kode Jabatan**, User Management, Seluruh Fitur | *(Tidak ada — Akses Penuh)* |
| **Staff TDC** | `9210002B` | `pln12345` | Sekar Ayu Ningrum | CRUD Sertifikasi, CRUD Pelatihan, Bulk Import | **Kelola Kode Jabatan (403 Forbidden)** |
| **Manajemen** | `8510003C` | `pln12345` | Hendra Kusuma (Manajemen) | **Bar & Donut Chart**, Toggle Detail Tabel | Form Input / Edit Data Operasional |
| **Viewer** | `9510004D` | `pln12345` | Budi Santoso | Profil Pribadi, Riwayat Sertifikat Sendiri | Seluruh Menu Master & Data Pegawai Lain |

*Skenario Uji Salah Sandi:* Ketik NID `8810001A` + sandi `salahpassword` $\rightarrow$ Buktikan **Loop-Back Error** ke `LoginView`!

---

## 15.2 Kamus Endpoint RESTful Kunci

| Metode HTTP | Endpoint URL | Lapisan Controller | Fungsi Operasional & Bukti Rekayasa |
| :---: | :--- | :--- | :--- |
| `POST` | `/api/auth/login` | `AuthController.login` | Autentikasi Bcrypt cost-12, terbitkan JWT, alur Loop-Back jika salah. |
| `GET` | `/api/dashboard/summary` | `SertifikasiController.summary` | Agregasi status Aktif, Warning, Expired untuk Bar & Donut Chart Manajemen. |
| `POST` | `/api/sertifikasi/{id}/renew` | `SertifikasiController.renew` | **Transaksi ACID**: Pindahkan data lama ke `riwayat`, update data baru. |
| `GET` | `/api/import/template` | `BulkImportController.template` | Download file Excel baku 10 kolom dengan header korporat `#035B71`. |
| `POST` | `/api/import/excel` | `BulkImportController.import_excel`| Engine openpyxl in-memory, **Deduplikasi 4 Parameter**, ringkasan skip. |
| `GET` | `/api/export/excel` | `BulkImportController.export_excel`| Export laporan rekapitulasi multi-sheet (Sheet Sertifikasi & Pelatihan). |
| `POST` | `/api/notifications/email/scan`| `EmailController.trigger_scan` | Pemindai Dual-Tier H-60 & H-30, kirim surat resmi ber-kop PLN, CC Budgeting TDC. |

---

## 15.3 Daftar 8 Tabel Database (MySQL 8.0 — 3NF)

1. `kode_jabatan` $\rightarrow$ Master jabatan dan level struktural korporat.
2. `pegawai` $\rightarrow$ Data induk pegawai (**`email_korporat VARCHAR(150) NOT NULL UNIQUE`**).
3. `users` $\rightarrow$ Akun otentikasi login 4 aktor berpasangan dengan tabel pegawai.
4. `master_jenis_sertifikasi` $\rightarrow$ Kamus kode sertifikasi dengan kolom durasi: **3 Tahun atau 5 Tahun**.
5. `sertifikasi` $\rightarrow$ Berkas dan masa berlaku sertifikasi kompetensi aktif pegawai.
6. `riwayat_sertifikasi` $\rightarrow$ Brankas arsip sertifikat masa lalu hasil transaksi perpanjangan.
7. `pelatihan` $\rightarrow$ Catatan pengembangan internal pegawai PLN NPS (**`is_non_expired = 1`**).
8. `log_notifikasi_email` $\rightarrow$ Buku audit pengiriman surel H-60 & H-30 pengunci anti-spam.

---

## 15.4 Lima Rumus & Konstanta Bisnis Mutlak

1. **Rumus Kunci Unik Anti-Duplikat (Deduplikasi):**
   $$\text{Unique Key} = [\text{Nama Pegawai} + \text{NID} + \text{Judul Sertifikasi} + \text{Tahun}]$$
2. **Kalkulasi Selisih Hari Kedaluwarsa:**
   $$\Delta t = \text{tgl\_expired} - \text{today()}$$
3. **Ambang Batas Status & Surel:**
   - $\Delta t > 60 \rightarrow$ Status `AKTIF` (Warna Hijau `#16A34A`).
   - $31 \le \Delta t \le 60 \rightarrow$ Status `WARNING` $\rightarrow$ Pemicu **Surel H-60** (Persiapan Anggaran TDC).
   - $0 \le \Delta t \le 30 \rightarrow$ Status `WARNING` $\rightarrow$ Pemicu **Surel H-30** (Tindak Lanjut Mendesak).
   - $\Delta t < 0 \rightarrow$ Status `EXPIRED` (Warna Merah `#DC2626`).
4. **Pola Standardisasi Penamaan Berkas PDF:**
   $$\text{Nama Berkas} = \mathbf{\{NID\}\_\{NamaPegawai\}\_\{KodeSertifikasi\}\_\{Tahun\}.pdf}$$
   *(Contoh nyata: `9510004D_Budi_Santoso_SKT-KIT-01_2026.pdf`)*
5. **Alamat Surel Tembusan Anggaran (CC Mutlak):**
   $$\mathbf{perencanaan.tdc@plnnusantarapower.co.id}$$

---

## 15.5 Kata Kunci Emas (*Golden Keywords*) per Pembicara

- **Dafa (Lead & Backend):**  
  *"Arsitektur MVC Murni"*, *"Loop-Back Error Handling"*, *"Bcrypt Cost-12 & Stateless JWT"*, *"Role-Based Middleware Guard"*, *"Transaksi Database ACID Atomik"*, *"Garansi Nol Persen Data Loss"*, *"FileIngestService Modular"*, *"Dual-Tier Email H-60 & H-30"*, *"Idempoten Anti-Spam Log"*.
- **Theo (Database & Data Ingestion):**  
  *"Normalisasi 8 Tabel Third Normal Form (3NF)"*, *"Constraint email_korporat NOT NULL UNIQUE"*, *"Diferensiasi Master 3/5 Tahun vs Pelatihan Non-Expired"*, *"Template Baku Excel 10 Kolom"*, *"Deduplikasi 4 Parameter in-memory openpyxl"*, *"Graceful Auto-Provisioning"*, *"Multi-Sheet Compliance Reporting"*.
- **Fawwaz (Frontend UI/UX & QA):**  
  *"Executive Dashboard Manajemen"*, *"Bar Chart & Donut Chart Baku PLN"*, *"Progressive Disclosure Toggle Lihat Detail"*, *"Resolusi Tuntas CSS Sticky Header"*, *"Modal Riwayat Dua Lapis (Two-Tier History Timeline)"*, *"Client-Side Double-Submit Prevention"*, *"Automated E2E Test Suite 100% Pass Rate"*.

---
*(Dokumen Pegangan Siap Tempur — Triad Engineering Teknik Komputer ITS — Evaluasi Divisi TDC PT PLN Nusantara Power Services)*
