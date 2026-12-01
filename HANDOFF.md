# Panduan Serah Terima (Handover) & Uji Coba Data Enterprise — Portal Terpadu TDC PT PLN Nusantara Power Services

> **Audiens:** Tim Pengembang (Handover) & Tim IT / DBA / Security Engineer PT PLN Nusantara Power Services.  
> **Basis Kode:** **Wave 12** (FastAPI + SQLAlchemy 2.x + PostgreSQL 16 + Alembic `0005_wave11_presensi_sertifikat_analytics` + 6 Enterprise Adapter Seams + Air-Gap Intranet Frontend + Companion Offline **Certificate Manager V5**).  
> **Tujuan Dokumen:** Menjadi pegangan tunggal yang langsung bisa dijalankan Tim IT PLN untuk mengambil alih repositori, menjalankan aplikasi secara lokal/container, **mengimpor & menguji data enterprise asli PLN secara aman**, serta memverifikasi kelayakan sebelum *go-live*.

---

## 1. Ringkasan Eksekutif & Peta Dokumen

Aplikasi ini adalah **Portal Terpadu Divisi TDC** dengan dua domain utama dalam satu backend terintegrasi (`main.py`), plus satu aplikasi desktop pendamping:
1. **Pusat Monitoring Sertifikasi, Pelatihan & Studio Sertifikat (`/monitoring`):** Tracking masa berlaku sertifikasi (3/5 tahun) vs pelatihan (non-expired), histori perpanjangan ACID, sinkronisasi master SDM Ellipse & Google Sheet, pencarian 82.989 arsip FTP (`O(log N)`), notifikasi email otomatis (`H-60` & `H-30`), serta generator + **Studio Tata Letak Sertifikat 15 Layer (TTD HD `<= 45 KB`)**.
2. **Portal Publik, Control Room, Mode Layar TV & Presensi QR (`/`, `/dashboard`, `/presensi/{token}`, `/verify/cert/{token}`):** Pencarian ruang publik adaptif, Control Room analitik 7 hari + laporan Excel 3-sheet bernama dinamis, Mode Layar TV jadwal lobi real-time (non-PII, *Smooth Auto-Scroll*), CMS tanpa hardcode + direktori kontak `01–04`, presensi QR mobile (kamera selfie + Signature Pad → PDF Daftar Hadir resmi kop PLN NPS), dan verifikasi sertifikat publik 1-kolom fokus privasi.
3. **Certificate Manager V5 (`CertificateManager.exe` — terpisah/offline):** Aplikasi desktop Windows mandiri berbasis RapidOCR ONNX untuk memecah & menamai ulang bundel PDF scan ratusan halaman; keluaran Excel dan PDF-nya langsung kompatibel dengan menu impor portal web.

| Dokumen | Fungsi Utama | Kapan Dibaca |
|---|---|---|
| [`README.md`](./README.md) | Ringkasan arsitektur, quick-start lokal/Docker, dan perintah test suite | Hari ke-1 clone repo |
| [`HANDOFF.md`](./HANDOFF.md) *(file ini)* | Checklist serah terima, mode aman uji coba, panduan migrasi data asli PLN, & skenario UAT/stress test IT | Saat serah terima & uji coba data asli |
| [`ENTERPRISE_SCALING_GUIDE.md`](./ENTERPRISE_SCALING_GUIDE.md) | Matriks lengkap env 12-Factor, kontrak 6 adapter seam (Redis/S3/NAS/RQ/Exchange/SSO), capacity planning, & runbook cutover 5 fase | Saat masuk ke server/K8s/infra produksi PLN |
| [`AGENTS.md`](./AGENTS.md) | Aturan keras pengunci arsitektur, keamanan, DB (Zero Runtime DDL & Soft-Delete), & verification gate | Wajib sebelum mengubah kode |
| [`SECURITY_AUDIT_PRE_VPS.md`](./SECURITY_AUDIT_PRE_VPS.md) | Laporan audit keamanan menyeluruh (Pilar A 9 kategori serangan + Pilar B Uji 1–4 Pra-VPS, CVE, ZAP, load test, PG16 & `local_fs`) | Review keamanan & kesiapan *staging* Tim IT/Security PLN |
| [`progress.md`](./progress.md) | Catatan milestone & hasil verifikasi Wave 1–12 serta Audit Pra-VPS | Referensi histori perubahan & skor tes |

### Target Konfigurasi Deployment PLN NPS

| Aspek | Keputusan & Arahan Terkini Tim IT PLN NPS |
|---|---|
| **Runtime** | **Docker** (dikonfirmasi Tim IT PLN NPS; image multi-stage non-root `appuser` uid `10001`). |
| **Database** | **Tahap awal:** **PostgreSQL 16 via Docker** (disetujui Tim IT agar cepat *go-live* tanpa risiko porting; sinkronisasi master SDM tetap via Sync Ellipse Excel/CSV). **Opsi lanjutan:** DB corporate SDM PLN memakai **Oracle** dan dicatat sebagai opsi integrasi/porting tahap lanjutan jika kelak diwajibkan DBA. |
| **Domain & Akses Jaringan** | Subdomain mandiri HTTPS (`https://tdc.pln-npservices.com`, `APP_ROOT_PATH` kosong). **Keputusan awal:** akses dibuka **publik (HTTPS)** agar scan QR Presensi (`/presensi/{token}`) dan Verifikasi Sertifikat (`/verify/cert/{token}`) berjalan mulus di HP peserta tanpa VPN *(dengan opsi penyesuaian hybrid intranet/publik bila nanti diminta keamanan IT)*. |
| **Login (SSO) & Email** | IT membolehkan stand-alone atau SSO dari **Aplikasi Portal PLN**. Target rencana: mendukung integrasi SSO Aplikasi Portal PLN setelah spesifikasi protokol & atribut **NID** diterima pada pertemuan IT; login lokal bawaan tetap berfungsi penuh di tahap uji/awal. Untuk notifikasi email `H-60`/`H-30`, tersedia **Email Korporat** (diajukan Key User SDM ke IT). |
| **Penyimpanan PDF & Foto** | Menggunakan **NAS atau storage server** sesuai koordinasi Infra IT — opsi tercepat menggunakan `STORAGE_BACKEND=local_fs` + `STORAGE_NAS_DIR` melalui *mount* volume Docker (di samping opsi S3/MinIO jika tersedia). |
| **Pentest/VAPT & Jadwal Staging** | Belum dijawab Tim IT — akan dikonfirmasi pada pertemuan pengajuan resmi bersama Tim IT & Infra IT. |

### Checklist Bahan Rapat / Pengajuan ke Tim IT & Infra IT

- [ ] **SSO Aplikasi Portal PLN:** Protokol yang digunakan (OIDC / SAML 2.0 / token portal), endpoint discovery/authorize/token/JWKS atau *signing key*, `client_id` & `client_secret`, callback URL (`https://tdc.pln-npservices.com/...`), daftar klaim atribut (terutama **NID**, nama, email, grup/role untuk `SSO_GROUP_ROLE_MAP`), serta kebijakan akun *break-glass* admin lokal.
- [ ] **SMTP Email Korporat:** Host relay (`SMTP_HOST` untuk `SMTP_ALLOWED_RELAY_HOSTS`), port (`587`/`465`/`25`), mode TLS/SSL (`SMTP_USE_TLS`/`SMTP_USE_SSL`), kredensial akun pengirim (`SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM_EMAIL`) atau IP whitelist relay, kuota pengiriman harian, dan alamat CC Tim Perencanaan TDC.
- [ ] **NAS / Storage Server & Backup:** Path *mount* NAS/storage di host Docker (untuk di-mount ke `STORAGE_NAS_DIR`, mis. `/mnt/tdc-nas/docs`), izin tulis untuk `uid 10001` (`appuser`), kuota kapasitas, serta jadwal dan retensi backup NAS maupun volume data PostgreSQL.
- [ ] **Reverse Proxy, SSL & Domain:** Konfigurasi DNS & sertifikat SSL/TLS untuk `https://tdc.pln-npservices.com`, IP/CIDR Reverse Proxy/Load Balancer (untuk `TRUST_PROXY_HEADERS=1` & `FORWARDED_ALLOW_IPS`), dukungan proxy WebSocket (`/ws`), serta konfirmasi final mode akses publik vs *hybrid* intranet/publik.
- [ ] **VAPT / Pentest & Jadwal Staging:** Kepastian kewajiban Pentest/VAPT sebelum *go-live* (ruang lingkup & estimasi SLA), jadwal penyediaan VM/host Docker staging & produksi, serta daftar email tim penguji untuk `EMAIL_RECIPIENT_ALLOWLIST`.

---

## 2. Checklist Serah Terima Aset, Akses & Rotasi Rahasia

| # | Item Serah Terima | Lokasi / Mekanisme | Status & Catatan Penting untuk Tim IT |
|---|---|---|---|
| 1 | **Repositori Kode & Riwayat Migrasi** | Branch `main` GitHub (`migrations/versions/0001..0005*`, `database_schema.sql`) | Tidak menyertakan file rahasia (`.env`), database lokal, audio/dokumen internal, maupun `data_uji/` (terfilter oleh `.gitignore`). Total ukuran repo ringan (`~15 MB`) termasuk aset JS/font lokal 0 CDN. |
| 2 | **Templat Konfigurasi 12-Factor** | [`.env.example`](./.env.example) | Salin menjadi `.env` (atau suntikkan via Docker/K8s Secrets). Jangan pernah commit `.env` ke Git. |
| 3 | **Rotasi Rahasia Wajib (`F-39`)** | `JWT_SECRET_KEY`, `APP_ENCRYPTION_KEY`, `CRON_SECRET` | Generate kunci baru di environment PLN (`secrets.token_urlsafe(48)` untuk JWT/Cron; `Fernet.generate_key()` untuk `APP_ENCRYPTION_KEY`). Di `staging`/`production`, server menolak menyala (*fail-fast*) jika secret belum valid. |
| 4 | **Database PostgreSQL & Skema** | `DATABASE_URL` + `alembic upgrade head` | Di `staging`/`production`, `ALLOW_SQLITE_DEV=0` & `AUTO_MIGRATE_ON_STARTUP=0` (wajib PostgreSQL). Skema terdiri atas **28 tabel ORM** dalam 2 skema (`public`: 18 tabel; `reservasi`: 10 tabel). |
| 5 | **Snapshot Data Awal (Opsional Demo)** | [`data/baseline_demo_snapshot.json.gz`](./data/baseline_demo_snapshot.json.gz) | Arsip snapshot non-produksi ikut ter-track di repo untuk keperluan demo cepat jika diperlukan (dapat dipulihkan lewat `scripts/restore_snapshot.py`). |
| 6 | **Akun Admin Awal** | `manage_users.py` / Admin Console / SSO | **Catatan:** `manage_users.py` memblokir perintah mutasi saat `APP_ENV=staging\|production`. Siapkan akun admin awal sebelum beralih ke mode strict, melalui UI Admin Console, atau hubungkan ke SSO PLN (`ENT-08`). |
| 7 | **Paket Companion Desktop & Arsip FTP** | `CertificateManager_V5_Windows.zip` & `synology_ftp_catalog.json` | Diserahkan terpisah di luar GitHub (ukuran biner/indeks besar). Pasang path indeks katalog pada env `FTP_CATALOG_PATH` jika fitur audit FTP diaktifkan. |

---

## 3. Panduan Cepat Menjalankan untuk Pengujian IT PLN

### Opsi A — Via Docker (Direkomendasikan untuk Tim Infra PLN NPS)
Container aplikasi berjalan non-root (`appuser` uid `10001`) dengan `Dockerfile` multi-stage. Untuk tahap awal PLN NPS, jalankan **PostgreSQL 16 via Docker** dan *mount* volume **NAS/storage server** ke `STORAGE_NAS_DIR` (`STORAGE_BACKEND=local_fs`):

```bash
cp .env.example .env
# Edit .env:
#   APP_ENV=staging
#   PUBLIC_BASE_URL=https://tdc.pln-npservices.com
#   APP_ROOT_PATH=
#   DATABASE_URL=postgresql://tdc_app:<PASSWORD>@tdc-postgres:5432/tdc_staging
#   STORAGE_BACKEND=local_fs
#   STORAGE_NAS_DIR=/mnt/tdc-nas/docs
#   JWT_SECRET_KEY=<random-48+>, APP_ENCRYPTION_KEY=<fernet-key>, CRON_SECRET=<random-48+>

# Siapkan network & container PostgreSQL 16 (bila DB dijalankan via Docker di host yang sama)
docker network create tdc-net
docker run -d --name tdc-postgres --network tdc-net \
  -e POSTGRES_DB=tdc_staging -e POSTGRES_USER=tdc_app -e POSTGRES_PASSWORD=<PASSWORD> \
  -v tdc-pgdata:/var/lib/postgresql/data postgres:16-alpine

# Siapkan folder mount NAS di host (pastikan dapat ditulisi appuser uid 10001)
mkdir -p /mnt/host-nas/tdc-docs && chown -R 10001:10001 /mnt/host-nas/tdc-docs

# Build image & jalankan migrasi skema Alembic terlebih dahulu
docker build -t pln-tdc-portal:wave12 .
docker run --rm --network tdc-net --env-file .env pln-tdc-portal:wave12 alembic upgrade head

# Jalankan container aplikasi dengan mount volume NAS
docker run -d --name pln-tdc-staging --network tdc-net --env-file .env \
  -v /mnt/host-nas/tdc-docs:/mnt/tdc-nas/docs \
  -p 8000:8000 pln-tdc-portal:wave12

# Verifikasi kesiapan layanan
curl -fsS http://127.0.0.1:8000/livez
curl -fsS http://127.0.0.1:8000/readyz
```

### Opsi B — Via Python Virtualenv (VM Linux / Lokal)

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install --no-cache-dir -r requirements.txt
# Jika mengaktifkan Redis/S3/RQ/Sentry/Prometheus/Gunicorn:
# pip install --no-cache-dir -r requirements-enterprise.txt

cp .env.example .env
# Isi DATABASE_URL & secrets pada .env
alembic upgrade head
.venv/bin/python verify_database.py
uvicorn main:app --host 0.0.0.0 --port 8000 --workers 2
```

> **Pengaman WAJIB Sebelum Uji Data Pegawai Asli di Staging:**
> 1. Isi **`EMAIL_RECIPIENT_ALLOWLIST=tim.it@plnnusantarapower.co.id`** (daftar email tim penguji dipisah koma). Selama variabel ini terisi, seluruh email pengingat `H-60`/`H-30` atau tes email **tidak akan pernah terkirim ke email asli pegawai** meskipun datanya memakai email korporat sungguhan!
> 2. Pastikan **`ALLOW_DATA_RESET=0`** dan **`ALLOW_WEB_DB_RESTORE=0`** setelah tahap persiapan selesai.
> 3. Untuk subdomain mandiri (`https://tdc.pln-npservices.com`), biarkan `APP_ROOT_PATH=` kosong dan isi `PUBLIC_BASE_URL=https://tdc.pln-npservices.com` serta `TRUST_PROXY_HEADERS=1` + `FORWARDED_ALLOW_IPS=<IP_LB>`. (Isi `APP_ROOT_PATH=/tdc` hanya bila kelak dipasang di subpath reverse proxy seperti `https://portal.pln/tdc/`.)

---

## 4. Panduan Langkah Demi Langkah: Uji Coba & Migrasi Data Enterprise Asli PLN

Ikuti urutan **Tahap 0 $\rightarrow$ Tahap 4** di bawah ini agar relasi Foreign Key (`kode_jabatan` $\rightarrow$ `pegawai` $\rightarrow$ `sertifikasi`/`pelatihan`/`riwayat_sertifikasi`) terbentuk bersih tanpa duplikasi.

### Tahap 0 — Siapkan Database Bersih (Pilih Salah Satu Jalur)
- **Jalur 1 (Paling Bersih — Direkomendasikan untuk Data Asli PLN):**
  1. Buat database PostgreSQL baru yang kosong (mis. `tdc_staging` atau `tdc_prod`).
  2. Jalankan `alembic upgrade head` lalu `.venv/bin/python verify_database.py`.
  3. Buat akun admin awal sebelum mengunci `APP_ENV=production` (contoh saat `APP_ENV=development`: `.venv/bin/python manage_users.py akun-awal --otomatis` lalu ubah password & nonaktifkan akun demo yang tidak dipakai).
- **Jalur 2 (Jika Berangkat dari Database Berisi Data Demo):**
  1. Pastikan hanya dijalankan di lingkungan uji non-produksi dengan menyetel sementara `ALLOW_DATA_RESET=1`.
  2. Login sebagai `admin` di `/monitoring` (atau panggil `GET /api/admin/reset-data` untuk pratinjau, lalu `POST /api/admin/reset-data` dengan password admin & frasa `"RESET DATA UJI"`).
  3. Aksi ini menghapus data transaksi uji (`sertifikasi`, `riwayat_sertifikasi`, `pelatihan`, `dokumen`, `log_notifikasi_email`, `kpi_snapshot`, dan `pegawai` non-akun) sambil **tetap mempertahankan** `users`, `kode_jabatan`, `master_jenis_sertifikasi`, dan `audit_log`.
  4. Segera kembalikan `ALLOW_DATA_RESET=0`.

### Tahap 1 — Impor Data Master SDM / Pegawai Asli PLN (Ellipse / CSV / Google Sheet)
Sebelum mengimpor riwayat sertifikasi ribuan pegawai, masukkan Master SDM dulu agar `unit_kerja`, `direktorat`, `subdit`, `fungsi`, `jenjang`, jabatan, dan `email_korporat` akurat.
- **Lokasi UI / Endpoint:** `/monitoring` $\rightarrow$ menu **Data Pegawai** $\rightarrow$ **Sinkronisasi Ellipse** (`POST /api/pegawai/sync-ellipse`) atau **Sync Google Sheet** (`POST /api/pegawai/sync-google-sheet`).
- **Format Kolom yang Dikenali Otomatis (`services/ellipse_sync_service.py`):**
  `NID` (`NIP`/`Employee ID`), `Nama`, `Kode Jabatan`, `Jabatan` (`Position`), `Unit Kerja` (`Lokasi`/`Cabang`), `Email Korporat`, `Direktorat`, `Subdit`, `Fungsi`, `Jenjang` (`Grade`/`Level`), `Status`, `Tgl Mutasi` (`Effective Date`).
- **Batas Aman Per Upload (Guardrail):**
  - Maksimal **`10.000` baris** per proses (`MAX_ELLIPSE_ROWS`) dan ukuran berkas **`<= 4 MB`** (`DEFAULT_MAX_UPLOAD_BYTES`).
  - **Jika data SDM PLN > 4 MB atau > 10.000 baris:** Ekspor dari Excel menjadi `.csv` (jauh lebih ringan daripada `.xlsx`) atau pecah per unit kerja/batch di bawah 10.000 baris, lalu unggah bertahap.
- **Perilaku Saat Mutasi Bulanan:** Pegawai baru otomatis dibuat; pegawai lama yang pindah unit/jabatan otomatis diperbarui dan seluruh sertifikat/pelatihannya ikut mencerminkan unit/jabatan baru tanpa edit satu per satu, disertai catatan jejak di `audit_log`.

### Tahap 2 — Impor Massal Sertifikasi & Pelatihan Asli (Selalu Dry-Run Dulu!)
- **Lokasi UI / Endpoint:** `/monitoring` $\rightarrow$ menu **Import Excel**.
  1. **Wajib jalankan Pratinjau (Dry-Run)** lebih dulu (`POST /api/import/excel/preview`) untuk melihat ringkasan baris valid, pegawai baru yang akan ter-provision otomatis, serta baris duplikat **tanpa menulis apa pun ke DB**.
  2. Jika hasil pratinjau sesuai, klik **Commit Import** (`POST /api/import/excel`).
- **4 Format Excel yang Didukung Otomatis (`services/import_service.py`):**
  1. **Template Baku 10 Kolom TDC** — unduh dari `GET /api/import/template`.
  2. **Export ERP MSO765 (10 Kolom)** — header `NID`, `RESOURCE CLASS`, `RESOURCE CODE`, `COMPETENCY LEVEL`, `EFFECTIVE DATE`, `GAINED DATE`, `EXP DATE`, `REQ TYPE`, `INSTITUTE CODE`, `PRIMARY`; otomatis memetakan Level SKP `1–9` dan Institute Code `D001`/`D002`.
  3. **Output Certificate Manager V5** — mendukung otomatis manifest 17 kolom (Single-Folder), 18 kolom (Multi-Folder), dan 14/16 kolom (FTP Scan); contoh format tersedia via `GET /api/import/template?format=cert_manager`.
  4. **Peserta Eksternal / Non-NID** — format 10 kolom eksternal (`GET /api/import/template?format=external`), atau di modul **Sertifikat Eksternal** tersedia unduh template `.xlsx` 2-sheet `[WAJIB]`/`[OPSIONAL]` (`GET /api/sertifikat-eksternal/template-excel`) dan **Custom Column Mapper** (`POST /api/sertifikat-eksternal/parse-csv`) sehingga Excel format bebas milik panitia bisa langsung dipetakan di browser.
- **Batas Aman & Pengaman Duplikasi:**
  - Maksimal **`5.000` baris** per file (`MAX_ROWS = 5000`), ukuran file **`<= 4 MB`** (guard ZIP-bomb: maks `32 MB` uncompressed, `<= 200` entri ZIP, rasio `<= 100×`). Untuk migrasi data historis 20.000+ baris, pecah menjadi beberapa file per 2.500–5.000 baris.
  - **Anti-Duplikat 4 Parameter (`Nama Pegawai + NID + Judul + Tahun`):** Mengunggah file yang sama dua kali aman—baris yang sudah ada otomatis di-skip dan dilaporkan transparan; sertifikat dengan tahun perpanjangan baru akan memindahkan periode lama ke `riwayat_sertifikasi` secara atomik.

### Tahap 3 — Impor Berkas Scan PDF, TTD Digital & Katalog FTP
- **Berkas Scan PDF Sertifikat:**
  - Bundel PDF scan ratusan halaman dari vendor $\rightarrow$ proses secara offline di **Certificate Manager V5 (`CertificateManager.exe`)** untuk memecah dan menamai ulang ke format `{NID}_{NamaPegawai}_{KodeSertifikasi}_{Tahun}.pdf`.
  - Unggah hasil Excel-nya di Tahap 2, lalu unggah file PDF ke portal (`POST /api/dokumen/unggah-berdasarkan-nama` atau per record) agar otomatis tertaut. Batas per upload PDF adalah **`<= 4 MB`** (otomatis dikompresi menuju target `PDF_TARGET_BYTES = 500 KB`).
  - **Rekomendasi Kapasitas Enterprise:** Untuk uji coba atau migrasi **ribuan berkas PDF**, aktifkan `STORAGE_BACKEND=s3` (MinIO/S3) atau `STORAGE_BACKEND=local_fs` (`STORAGE_NAS_DIR=/mnt/tdc-nas/docs`) sebelum mengunggah PDF massal agar ukuran database PostgreSQL tetap kecil dan kencang.
- **Tanda Tangan Digital (Studio Sertifikat):** Unggah foto/scan TTD (PNG/JPG/WebP `<= 5 MB`) melalui `/monitoring` $\rightarrow$ **Sertifikat Eksternal** (`POST /api/sertifikat-eksternal/upload-signature`); backend otomatis menghapus latar putih dan mengompresi ke PNG transparan HD (`<= 45 KB`, `640×280 px`).
- **Katalog Arsip Synology FTP (82.989 file):** Letakkan file indeks JSON di volume read-only dan arahkan `FTP_CATALOG_PATH` ke path file tersebut.

### Tahap 4 — Data Operasional Ruangan, CMS & Pemindahan Snapshot
- **Data Ruangan, Jadwal & CMS Portal:** Dikelola langsung lewat UI `/dashboard` (Master Ruangan, Agenda, Slideshow, Halaman CMS ter-sanitasi `nh3`, & Direktori Kontak `01–04`).
- **Pemindahan / Pemulihan Snapshot Antar-Server:**
  - Gunakan CLI **`scripts/restore_snapshot.py`** (mendukung arsip besar hingga `256 MB` dekompresi gzip & DB kosong, otomatis menjalankan `reset_sequence()` PostgreSQL, serta menjaga `audit_log` & `login_attempt` immutable):
    ```bash
    # Selalu uji read-only dulu dengan --dry-run
    .venv/bin/python scripts/restore_snapshot.py --scope monitoring --file <snapshot.json.gz> --dry-run
    .venv/bin/python scripts/restore_snapshot.py --scope monitoring --file <snapshot.json.gz>
    ```
  - Untuk migrasi penuh level database antar-server PostgreSQL produksi, gunakan standar DBA `pg_dump` / `pg_restore` (lihat [`ENTERPRISE_SCALING_GUIDE.md`](./ENTERPRISE_SCALING_GUIDE.md) §5.4 & §6).

---

## 5. Checklist Skenario Uji Penerimaan & Stress Test Tim IT PLN

Tim IT dapat menjalankan 8 pengujian objektif berikut untuk memvalidasi sistem terhadap data asli dan kebijakan keamanan PLN:

| # | Skenario Pengujian | Cara Uji Singkat | Hasil yang Diharapkan |
|---|---|---|---|
| **1** | **Health Probes & Integritas Skema** | Cek `GET /livez`, `GET /readyz`, `alembic current`, & `.venv/bin/python verify_database.py`. | HTTP `200`, Alembic di `0005_wave11_presensi_sertifikat_analytics (head)`, seluruh 28 tabel tervalidasi (`readyz` kembali `503` jika DB dimatikan). |
| **2** | **Onboarding & Deduplikasi Data Riil** | Impor batch Master SDM Ellipse + Bulk Import Excel (Dry-Run $\rightarrow$ Commit), lalu unggah ulang file Excel yang sama persis. | Batch pertama masuk rapi dengan auto-provisioning pegawai & kalkulasi expired 3/5 thn; unggahan ulang ke-2 memiliki `inserted = 0` & seluruh baris di-skip bersih. |
| **3** | **Uji Keamanan Auth Lintas Worker** | Jalankan `uvicorn --workers 2`, login, lakukan `POST /api/auth/logout`, lalu kirim request memakai token JWT lama. | Seluruh percobaan memakai token pasca-logout ditolak `401 Unauthorized` di semua worker (JTI revoked di `StateBackend`). |
| **4** | **Uji Upload Jahat & Excel Formula Injection** | Coba unggah file non-PDF yang di-rename `.pdf`; buat data pegawai bernama `=1+1` lalu ekspor Excel. | Upload palsu ditolak sebelum masuk RAM (`400`/`413`); sel ekspor Excel ter-sanitasi (`'=1+1`) dengan header `Content-Disposition` aman. |
| **5** | **Uji Presensi QR & PDF Daftar Hadir Resmi** | Buat agenda hari ini WIB, buka `/presensi/{token}` di HP (uji Internal vs Eksternal + selfie + Signature Pad), lalu unduh PDF & ZIP di `/dashboard`. | Sukses submit tanpa login (meski browser sempat login admin), foto bersih EXIF, PDF Daftar Hadir kop PLN tercetak rapi (paginasi otomatis > 15 peserta). |
| **6** | **Uji Studio Sertifikat 15 Layer & Verify QR** | Unggah foto TTD di Studio `/monitoring`, cek ukuran & header `ETag`, generate sertifikat, lalu pindai QR ke `/verify/cert/{token}`. | Latar TTD bersih otomatis (`<= 45 KB`, `ETag 304`), halaman `/verify/cert/{token}` tampil 1-kolom fokus privasi tanpa tombol download bebas. |
| **7** | **Uji Intranet Air-Gap (0 CDN)** | Buka DevTools tab Network pada ke-5 rute aktif dan blokir akses internet keluar. | `0` request ke domain CDN/font eksternal; seluruh tampilan, Chart, PDF, XLSX, & font `.woff2` berfungsi 100% lokal. |
| **8** | **Suite Regresi Otomatis (Hermetic) & Audit Pra-VPS** | Jalankan `.venv/bin/python run_all_tests.py`, `.venv/bin/python -m pytest -q tests/`, `node --test tests/frontend/*.test.mjs`, Playwright E2E, & rujuk [`SECURITY_AUDIT_PRE_VPS.md`](./SECURITY_AUDIT_PRE_VPS.md). | Exit code `0`: **39/39** stage (termasuk Stage #39 SQLi & Path Traversal), **277/277** pytest, **15/15** frontend unit test, **171/171** cek Playwright E2E, serta bukti Pilar B (`pip-audit` `0` CVE, Trivy `0` CRITICAL, ZAP `0` FAIL-NEW, Load Test `237,08 req/s`, `local_fs` `uid 10001`). |

---

## 6. Eskalasi Infrastruktur & Aturan Pengembangan Lanjutan

Saat aplikasi siap dipindahkan dari tahap uji coba ke infrastruktur produksi penuh PLN (Managed PostgreSQL HA + PgBouncer, Managed Redis HA, MinIO/S3 atau Synology NAS, RQ Worker, Exchange Online / MS Graph, serta SSO Entra ID / Keycloak / LDAPS):
- Ikuti **Runbook Cutover Bertahap 5 Fase** dan kontrak **6 Enterprise Adapter Seams** di [`ENTERPRISE_SCALING_GUIDE.md`](./ENTERPRISE_SCALING_GUIDE.md) §3 & §6 (seluruh adaptasi dilakukan lewat konfigurasi environment & implementasi adapter tanpa mengubah logika bisnis inti).
- Pastikan tim pengembang lanjutan (atau AI coding agent) mematuhi [`AGENTS.md`](./AGENTS.md): **Zero Runtime DDL** (wajib Alembic `0006+`), **Soft-Delete ONLY** pada entitas kepatuhan, **Fail-Closed RBAC + Audit Atomik**, dan lulus seluruh **Verification Gate** sebelum deploy.
