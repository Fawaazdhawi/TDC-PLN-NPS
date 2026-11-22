# Audit Kesiapan Skalabilitas Enterprise (PLN Full-Scale Readiness) — Blind Code Audit

**Tanggal Audit:** 2026-11-22 | **Metode:** Strict Blind-Code Inspection (100% Source Code, Config, Migrations, Models, Services, Controllers, Deployment Manifests)
**Target Infrastruktur Enterprise PLN:** Managed PostgreSQL / SQL Server (+ Read-Replica & PgBouncer), Object Storage (S3/MinIO/Azure Blob/NAS), Managed Redis Cluster, Dedicated Async Worker, Multi-Instance Container/K8s di belakang Enterprise Reverse Proxy/LB, Corporate SSO (OIDC/SAML/LDAP/Active Directory), serta Monitoring/SIEM/Backup Terpusat.

---

## 1. Ringkasan Kesiapan Enterprise (Executive Scorecard)

| # | Dimensi Enterprise | Status Saat Ini | Aset Fondasi yang Sudah Siap di Kode | Risiko Utama di Skala Full-Scale PLN | ID Temuan |
|---|---|---|---|---|---|
| 1 | **Statelessness & Multi-Instance** | `Partial` | JWT HS256 stateless + CSRF double-submit, `StateBackend` pluggable Redis, advisory lock migrasi, idempotent cron index `uq_email_periode`. | WebSocket `RealtimeManager`, `ttl_cache`, `_LIVE_CACHE`, OAuth token cache, & HitL dual-write pecah di >1 pod; tanpa `--proxy-headers`, LB memicu rate-limit palsu & URL QR `http://`. | `ENT-01`, `ENT-02`, `ENT-12`, `ENT-18`, `ENT-27`, `ENT-28` |
| 2 | **DB Portability & Volume** | `Tightly Coupled` | Core CRUD memakai SQLAlchemy 2.x ORM terparameterisasi, kolom biner `deferred()`, agregasi KPI SQL `GROUP BY`, `render_as_batch` SQLite, `with_for_update()`. | Bypass Alembic pada 14 tabel di `init_database()` (`jadwal_pelatihan_mingguan` hilang di fresh PG), raw DDL 2-cabang PG/SQLite, `/api/bootstrap` & cron memuat seluruh DB ke RAM (`.all()`), 8 pola N+1, 2–4 sesi DB/request. | `ENT-06`, `ENT-07`, `ENT-15`, `ENT-16`, `ENT-17`, `ENT-26` |
| 3 | **Storage Abstraction** | `Partial` | `DocumentStorageAdapter` ABC (`database`, `local_fs` NAS, `s3` + presigned URL) sudah ada di `services/storage_backend.py` & terpasang bersih pada `PresensiMedia`. | Adapter tidak terpasang ke PDF sertifikat (`dokumen_service.py` hardcode BYTEA DB), backup lokal, export Excel 2-langkah (404 antar-pod), dual-write media disk (file basi lintas pod), serta katalog FTP 82.989 baris di RAM per worker. | `ENT-03`, `ENT-04`, `ENT-29` |
| 4 | **Async / Queue Jobs & Email** | `Tightly Coupled` | `TaskQueueAdapter` (inline/RQ) + `CircuitBreaker` tersedia (`services/task_queue_backend.py`), planner email idempoten, Google OAuth PKCE terenkripsi Fernet. | `get_task_queue_backend()` memiliki 0 pemanggil; kompresi PDF 5-pass, bulk import/ZIP, re-render PDF tiap GET, & cron email (`sleep(0.3)`) memblokir event loop/pool DB; `BackgroundTasks` non-persisten; tanpa MS Graph API/DLQ. | `ENT-05`, `ENT-13`, `ENT-14`, `ENT-30` |
| 5 | **Auth/SSO & Multi-Unit/Tenant** | `Missing` | Bcrypt cost-12, JTI revocation via `StateBackend`, live account check (`pv`), enkripsi secret Fernet+HKDF, guard prod `JWT_SECRET_KEY >= 32`. | Nol integrasi OIDC/SAML/LDAP/AD (`password_hash NOT NULL`), self-register publik terbuka; nol `unit_id`/`tenant_id` di seluruh tabel (`KpiSnapshot` PK hanya `bulan`), nama unit/gedung/pejabat hardcoded; celah RBAC & audit terbuka ke `viewer`. | `ENT-08`, `ENT-09`, `ENT-10`, `ENT-25`, `ENT-30` |
| 6 | **12-Factor & Packaging/Deploy** | `Partial` | `.env*` ter-gitignore, fail-fast `DATABASE_URL` prod, CI dual-DB SQLite+PG16, backup `pg_dump` GPG AES-256 otomatis di GitHub Actions. | `os.getenv` tersebar di 18+ file (20+ env tak ada di `.env.example`), URL Vercel/lokal hardcoded, secret fail-lazy, `staging` jatuh ke mode dev, `Dockerfile` tanpa `.dockerignore`/non-root/pin versi/graceful shutdown, tanpa uji restore. | `ENT-21`, `ENT-22`, `ENT-23`, `ENT-31` |
| 7 | **Observability & Auditability** | `Partial` | Tabel `audit_log` persisten & atomik (`record_audit`), soft-delete + restore `pegawai`, arsip `riwayat_sertifikasi`, redaksi kolom sensitif di `db_viewer` & backup. | `/api/health` selalu HTTP 200 walau DB mati; tanpa `/livez`/`/readyz`, JSON logging, `X-Request-ID`, Prometheus/OTel/Sentry; `audit_log` tanpa before/after diff, `user_agent`, IP sering `NULL`, login/logout/delete tak diaudit, hard-delete sertifikasi menghapus riwayat. | `ENT-11`, `ENT-19`, `ENT-20` |
| 8 | **Frontend / API Boundary** | `Tightly Coupled` | CORS allow-list eksplisit, security headers lengkap (HSTS/CSP/COOP/CORP), `GZipMiddleware`, native ES Modules di portal Monitoring, cache-busting `?v=`. | Monolith HTML 11.670 & 9.225 baris berbasis Vue 2 runtime (`'unsafe-eval'`), semua URL API/aset/WS hardcoded di root `/` (gagal di reverse proxy subpath), nol versioning `/api/v1/`, dependensi CDN publik (Google Fonts/cdnjs/Maps) gagal di jaringan intranet/air-gap. | `ENT-24` |

### Fondasi Modular yang Sudah Terverifikasi Siap Scale (Pertahankan)

| Komponen / Pola | Lokasi Kode Terverifikasi | Nilai di Skala Enterprise PLN |
|---|---|---|
| **Pluggable `StateBackend`** | `services/state_backend.py:L32-L381` | Drop-in `RedisStateBackend` otomatis aktif via `REDIS_URL` untuk JTI revocation, OAuth PKCE state, & rate limit. |
| **Pluggable `DocumentStorageAdapter`** | `services/storage_backend.py:L22-L162`, `models/tdc_reservasi.py:L103-L128` | Interface bersih (`database`/`local_fs`/`s3` + AES256 + presigned URL), sudah teruji end-to-end di `PresensiMedia`. |
| **Pluggable `TaskQueueAdapter` & `CircuitBreaker`** | `services/task_queue_backend.py:L21-L149`, `services/ai_copilot_service.py:L514` | Kerangka RQ/Redis queue & pelindung upstream AI sudah tersedia, tinggal disambungkan ke call-site. |
| **Migration & Concurrency Guards** | `config/database.py:L248-L254`, `services/sertifikasi_service.py:L563-L564`, `migrations/versions/0002_fase3_hardening.py:L130-L135` | `pg_advisory_xact_lock(772026)`, `SELECT ... FOR UPDATE` pada renewal/booking, dan partial unique index `uq_email_periode`. |
| **At-Rest Crypto & Redaksi Backup** | `services/crypto_service.py:L22-L122`, `services/backup_monitoring_service.py:L67-L89`, `controllers/db_viewer_controller.py:L111-L139` | Enkripsi Fernet + HKDF untuk secret DB, redaksi otomatis di backup, read-only SQL sandbox, dan `deferred()` pada seluruh kolom BLOB. |

- **Skor Kesiapan Ringkas:** **Desain Seam ~65% Siap**, namun **Operasional Multi-Instance Full-Scale ~35% Siap** karena adapter inti belum tersambung menyeluruh, beban berat masih sinkron di HTTP worker, DDL masih bypass Alembic di runtime, dan auth/skema belum mendukung federasi SSO/multi-unit.

---

## 2. Daftar Gap Skalabilitas Terverifikasi (Kritis → Tinggi → Sedang)

### Kategori: KRITIS

#### `[ENT-01][KRITIS][PREPARE-NOW]` WebSocket Realtime Registry Terikat Memori Proses Tunggal (Split-Brain Multi-Instance)
- **Lokasi:**
  - `services/reservasi/realtime.py:L17-L146` (`RealtimeManager.active_connections`, `connection_meta`, `MAX_CONNECTIONS_PER_IP`, `broadcast_event`)
  - `main.py:L304-L343` (`_bind_realtime_loop`, `websocket_endpoint`)
- **Fakta Saat Ini:**
  - `RealtimeManager` menyimpan `active_connections: Set[WebSocket]` (`L32`), `connection_meta` (`L33`), dan batas `MAX_CONNECTIONS_PER_IP = 15` (`L20,L42-L48`) murni di memori proses lokal tanpa broker Pub/Sub lintas instance.
  - `broadcast_event()` (`L139-L146`) hanya mendorong event ke klien yang menempel pada worker yang sama.
- **Dampak di Skala Enterprise PLN:** Saat dijalankan di >1 worker Uvicorn/Gunicorn atau >1 pod Kubernetes di belakang Load Balancer, mutasi agenda/approval/ruangan di Pod A tidak pernah muncul realtime di Control Room klien Pod B, dan batas koneksi per IP membengkak menjadi `15 × N` worker.
- **Jalur Persiapan / Target Arsitektur:** Sekarang: bungkus pengiriman event di balik interface tipis `RealtimeBroker` (default `InMemoryBroker`). Di PLN: aktifkan `RedisPubSubBroker` memakai Managed Redis (`REDIS_URL`) untuk fan-out WebSocket lintas pod.

#### `[ENT-02][KRITIS][PREPARE-NOW]` In-Memory TTL Cache, Auth Cache, Gmail OAuth Cache & HitL Replay Race Lintas Worker
- **Lokasi:**
  - `services/ttl_cache.py:L17-L63`, `controllers/reservasi/room_controller.py:L84,L138-L139`, `controllers/reservasi/setting_controller.py:L129,L175,L241`, `controllers/reservasi/slideshow_controller.py:L53,L74,L94`
  - `services/rbac_middleware.py:L175-L215` (`_LIVE_CACHE`, TTL 20s)
  - `services/reservasi/google_oauth_email.py:L52-L78,L430-L497` (`_ACCESS_TOKEN_CACHE`, TTL 2800s)
  - `services/ai_tools_registry.py:L54-L90,L1501-L1529` (`_READ_CACHE` & `_PENDING_ACTIONS` dual-write)
- **Fakta Saat Ini:**
  - `ttl_cache._STORE` (TTL 20–60s), `_LIVE_CACHE` (TTL 20s), `_READ_CACHE` AI (30–60s), dan `_ACCESS_TOKEN_CACHE` Gmail (TTL 2800s) seluruhnya disimpan di `dict` lokal; invalidasi hanya membersihkan worker mutator.
  - Pada HitL AI Copilot (`ai_tools_registry.py:L1502-L1517`), token ditulis ganda ke `_PENDING_ACTIONS` lokal dan `StateBackend`; konfirmasi di Worker B (`pop_json`) menyisakan salinan aktif di Worker A yang dapat dieksekusi ulang.
- **Dampak di Skala Enterprise PLN:** Deaktivasi user, penurunan role, atau pemutusan OAuth di Pod A tidak segera efektif di Pod B (jendela basi 20s–2800s), dan aksi mutasi AI single-use rentan eksekusi ganda lintas worker.
- **Jalur Persiapan / Target Arsitektur:** Sekarang: hapus `_PENDING_ACTIONS` lokal (jadikan `StateBackend` SSOT tunggal) dan delegasikan `ttl_cache`, `_LIVE_CACHE`, serta `_ACCESS_TOKEN_CACHE` ke `StateBackend` bila `REDIS_URL` aktif. Di PLN: gunakan Managed Redis sebagai shared cache terpusat dengan invalidasi instan lintas pod.

#### `[ENT-03][KRITIS][PREPARE-NOW]` `DocumentStorageAdapter` Belum Terpasang ke PDF Sertifikat & Media (`Dokumen.isi` Hardcode BYTEA DB)
- **Lokasi:**
  - `services/storage_backend.py:L22-L162` (`DocumentStorageAdapter`, `get_storage_backend()`)
  - `services/dokumen_service.py:L97-L171` (`create_dokumen`, `read_dokumen`)
  - `models/fase3.py:L17-L31` (`Dokumen`), `models/sertifikat_eksternal.py:L92-L109` (`TemplateSertifikatEksternal`)
  - `services/import_service.py:L899,L976,L1006,L1232,L1245`, `config/database.py:L396`
- **Fakta Saat Ini:**
  - `get_storage_backend()` hanya dipanggil di `services/reservasi/presensi_service.py:L37,L365-L397`.
  - Model `Dokumen` tidak memiliki kolom `storage_backend`/`storage_key`, dan `dokumen_service.py:L104-L171` langsung menyimpan/membaca biner PDF di kolom `Dokumen.isi` (`LargeBinary` BYTEA); `TemplateSertifikatEksternal.isi_bytes` juga langsung BYTEA.
  - `import_service.py` masih menuliskan path disk lokal mati `"storage/sertifikat/..."` pada kolom `file_pdf_path` meskipun biner belum diunggah.
- **Dampak di Skala Enterprise PLN:** Pada 100.000+ sertifikat (25–50 GB PDF), penyimpanan biner di tabel OLTP membengkakkan ukuran DB, WAL, waktu VACUUM/replikasi/backup, serta menaikkan biaya storage Managed DB PLN secara drastis.
- **Jalur Persiapan / Target Arsitektur:** Sekarang: tambah kolom `storage_backend`, `storage_key` (dan buat `isi` nullable) di `Dokumen` & `TemplateSertifikatEksternal`, lalu sambungkan `dokumen_service.py` ke `DocumentStorageAdapter` dengan dukungan redirect Presigned URL. Di PLN: aktifkan `STORAGE_BACKEND=s3` (MinIO/AWS S3/Azure Blob) atau `local_fs` (NAS) lalu jalankan backfill BYTEA -> Object Storage.

#### `[ENT-04][KRITIS][PREPARE-NOW]` Export Excel 2-Langkah, Backup Snapshot & Dual-Write Media Disk Pecah di Klaster Multi-Pod (404 & File Basi)
- **Lokasi:**
  - `controllers/reservasi/agenda_controller.py:L1136-L1166` (`POST /api/excel/exporttoexcel` -> `GET /api/excel/download/{filename}`)
  - `controllers/reservasi/backup_controller.py:L18-L139`, `services/backup_monitoring_service.py:L80-L125,L146-L216`, `controllers/admin_controller.py:L88-L159`
  - `services/reservasi/media_helper.py:L84-L127`, `main.py:L119-L148,L286-L301`, `config/paths.py:L17-L39`
- **Fakta Saat Ini:**
  - Export Excel 2-langkah menulis `.xlsx` ke `writable/exports/` tanpa TTL pembersih lalu mengembalikan URL `/api/excel/download/{filename}`.
  - Backup reservasi (`writable/backups/`) dan backup monitoring (`writable/backups/monitoring/`) menulis, mendata, dan menyajikan file dari disk lokal container (ditemukan 21 file snapshot lokal tersimpan di repo).
  - `media_helper.py` melakukan dual-write gambar ke 2 folder disk lokal + `SlideshowMedia` BYTEA, sementara `main.py:L122-L125` mengecek disk lokal lebih dulu sebelum DB; `GET /storage/sertifikat/*` (`main.py:L286-L301`) juga melayani langsung dari disk lokal.
- **Dampak di Skala Enterprise PLN:** Di klaster multi-pod tanpa shared volume, unduh Excel 2-langkah dan daftar/unduh backup yang diarahkan LB ke Pod B gagal 404; penghapusan/penggantian gambar ruangan/carousel di Pod B meninggalkan file basi di disk lokal Pod A yang terus disajikan ke pengguna.
- **Jalur Persiapan / Target Arsitektur:** Sekarang: arahkan UI export Excel ke endpoint streaming langsung (`GET /api/excel/exporttoexcel`), pindahkan media upload & ekspor backup ke `DocumentStorageAdapter`, dan hentikan prioritas baca disk lokal pada `_serve_uploaded_media`. Di PLN: simpan seluruh artefak dinamis di S3/MinIO/Azure Blob dengan lifecycle expiry.

#### `[ENT-05][KRITIS][PREPARE-NOW]` `TaskQueueAdapter` Tidak Pernah Dipanggil; Kompresi PDF, Bulk Import/ZIP & Re-Render PDF Memblokir Event Loop
- **Lokasi:**
  - `services/task_queue_backend.py:L21-L100` (`get_task_queue_backend` — 0 pemanggil)
  - `controllers/sertifikasi_controller.py:L95-L102,L235-L261,L671-L716`, `services/dokumen_service.py:L45-L90`, `services/sertifikasi_service.py:L1184-L1244,L1542-L1871`
  - `controllers/sertifikat_eksternal_controller.py:L123-L166,L338-L352,L405-L439,L634-L648`, `main.py:L645-L660`
  - `controllers/bulk_import_controller.py:L250-L280`, `controllers/master_controller.py:L285-L324`, `controllers/reservasi/presensi_controller.py:L286-L428`
- **Fakta Saat Ini:**
  - `get_task_queue_backend()` tidak pernah diimpor di satu pun controller/service.
  - Endpoint `async def` (upload PDF, upload template 300 DPI + AI layout, bulk Excel import, presensi foto Pillow 8-pass) memanggil `await file.read()` tanpa batas streaming (`import_excel_preview` tanpa batas 4 MB) lalu menjalankan kerja CPU-bound sinkron langsung di asyncio event loop.
  - `optimize_pdf()` menjalankan 5 pass PyMuPDF di dalam transaksi DB + `FOR UPDATE` (`sertifikasi_service.py:L1194-L1204`); `download-pdf`/`preview-pdf` sertifikat eksternal (`L338-L352,L634-L648`) me-render ulang PDF dari nol tiap GET; `preview.png` me-render 150 DPI tiap hit dengan `no-store`.
- **Dampak di Skala Enterprise PLN:** Beban konkuren (bulk import ribuan SDM, batch PDF, ZIP export, atau pemindaian QR massal) membekukan event loop Uvicorn, menghabiskan pool DB (5+8), memicu HTTP 504 gateway timeout di LB, dan OOMKill container.
- **Jalur Persiapan / Target Arsitektur:** Sekarang: sambungkan semua beban berat (batch PDF, bulk import/ZIP, backup, email) ke `TaskQueueAdapter` + status job asinkron, ubah endpoint CPU-bound dari `async def` ke threadpool/worker, jalankan kompresi PDF sebelum mengunci transaksi DB, dan sajikan PDF tersimpan alih-alih re-render per GET. Di PLN: aktifkan worker terpisah (`TASK_QUEUE_BACKEND=rq` / Celery / ARQ + Redis).

#### `[ENT-06][KRITIS][PREPARE-NOW]` Bypass Alembic Masif di Runtime `init_database()` & Tabel `jadwal_pelatihan_mingguan` Hilang di Fresh PostgreSQL
- **Lokasi:**
  - `config/database.py:L139-L263,L402-L575,L577-L674` (`_ensure_permanent_cert_constraint`, `run_migrations`, `_ensure_extended_certificate_columns`, `_ensure_reservasi_schema`, `init_database`)
  - `migrations/env.py:L1-L33`, `migrations/versions/0001_baseline.py:L164-L165`, `0002_fase3_hardening.py:L198-L201,L232-L233`, `0003_fase4_pln_disc2.py:L186-L187`, `database_schema.sql:L36-L41,L297`
- **Fakta Saat Ini:**
  - `config/database.py:L235` meng-hardcode revisi head `"0003_fase4"` pada fast-path; pasca Alembic, `init_database()` membypass Alembic lewat `__table__.create(checkfirst=True)` + raw `ALTER TABLE` pada 14 tabel (`sertifikat_eksternal`, `template_sertifikat_eksternal`, 9 tabel `reservasi.*`, `sys_security_state`, `sys_rate_limit`, kolom tambahan `pelatihan`) dengan `except Exception: pass`.
  - Kritis: `JadwalPelatihanMingguan.__table__.create()` hanya ada di cabang `if dialect == "sqlite"` (`L591-L595`), absen di cabang PostgreSQL (`L604-L612`) maupun seluruh migrasi Alembic.
  - `_ensure_permanent_cert_constraint()` mengeksekusi `ALTER TABLE ... DROP/ADD CONSTRAINT` (`ACCESS EXCLUSIVE` lock) di setiap cold start (`L148-L153,L236`), semua `downgrade()` diblokir (`raise RuntimeError`), dan `database_schema.sql` tertinggal di Fase 3.
- **Dampak di Skala Enterprise PLN:** Fresh deployment di Managed PostgreSQL PLN akan langsung gagal pada modul jadwal pelatihan mingguan (`relation does not exist`); tiap pod scale-out mengambil `ACCESS EXCLUSIVE` lock pada tabel master saat trafik aktif; DBA PLN tidak dapat menerapkan *least-privilege* (runtime non-DDL) maupun rollback rilis.
- **Jalur Persiapan / Target Arsitektur:** Sekarang: konsolidasikan seluruh 14 tabel, kolom, indeks, dan constraint ke migrasi Alembic `0004_*`, hapus hardcode `"0003_fase4"`, dan matikan DDL runtime lewat env `AUTO_MIGRATE_ON_STARTUP=0`. Di PLN: jalankan `alembic upgrade head` di CI/CD atau K8s `initContainer` dengan akun DB migrasi terpisah.

#### `[ENT-07][KRITIS][PREPARE-NOW]` Endpoint `/api/bootstrap` Full-Dump, Query Unbounded (`.all()`) & 8 Pola N+1 Memicu OOM di Skala Puluhan Ribu Data
- **Lokasi:**
  - `controllers/sertifikasi_controller.py:L127-L169,L194,L390-L406`, `controllers/master_controller.py:L211-L240`
  - `services/sertifikasi_service.py:L286,L326,L721,L807,L947-L951,L1019-L1048,L1570-L1791`
  - `controllers/reservasi/agenda_controller.py:L264-L268,L376,L400,L473`, `controllers/reservasi/dashboard_controller.py:L35,L73`, `controllers/reservasi/presensi_controller.py:L613-L635`
  - `services/bulk_audit_service.py:L317-L331`, `services/backup_monitoring_service.py:L163-L199`, `services/ellipse_sync_service.py:L239,L319`, `services/ai_tools_registry.py:L689-L720,L841-L844`
- **Fakta Saat Ini:**
  - `GET /api/bootstrap` (`L146-L157`) memuat seluruh isi 6 tabel inti ke satu JSON tanpa paginasi; `/api/sertifikasi`, `/api/pelatihan`, `/api/riwayat`, `/api/pegawai`, `/api/display/agenda`, `/api/dashboard/analytics`, dan `/api/reservasi/presensi/{id}/rekap` mengizinkan atau memaksa `.all()`.
  - Ditemukan 8 pola N+1 aktif: `Pegawai.jabatan` tidak di-`joinedload` pada `query_sertifikasi`/`list_pelatihan`/Ellipse sync/import, `User.pegawai`, `Sertifikasi.master_jenis` di AI tools, `read_dokumen()` per item di ZIP builder, dan `delete_sertifikasi_bulk` membuka N sesi/transaksi terpisah.
  - `backup_monitoring_service.py` menumpuk `SELECT *` 19 tabel + PDF base64 ke satu dict RAM; export Excel membangun `openpyxl.Workbook` penuh di memori (bukan `write_only=True`).
- **Dampak di Skala Enterprise PLN:** Pada 10.000+ pegawai & 50.000+ sertifikat/riwayat, satu kali buka dashboard memicu payload puluhan MB + ribuan query N+1, menyebabkan browser hang, latensi >10 detik, dan OOMKill pod saat backup/ZIP/export berjalan bersamaan.
- **Jalur Persiapan / Target Arsitektur:** Sekarang: wajibkan paginasi server-side dengan batas atas (`default=50, max=200`), pangkas `/api/bootstrap` agar hanya mengirim KPI ringkas + master ringan, lengkapi `joinedload` berantai, batch-kan operasi hapus/ZIP, dan pakai `openpyxl(write_only=True)` + streaming JSON/ZIP. Di PLN: kombinasikan dengan Read-Replica & Redis cache untuk agregasi KPI.

#### `[ENT-08][KRITIS][UPGRADE-AT-PLN]` Tidak Ada `AuthProvider` / Corporate SSO (OIDC/SAML/LDAP/AD), `password_hash NOT NULL` & Registrasi Publik Terbuka
- **Lokasi:**
  - `models/user.py:L15-L37`, `migrations/versions/0001_baseline.py:L60`
  - `controllers/auth_controller.py:L113-L228,L314-L408,L419-L455`, `controllers/admin_controller.py:L42-L44,L66-L68`
  - `services/auth_service.py:L186-L212,L311-L359`, `services/rbac_middleware.py:L157-L166,L205-L212`
- **Fakta Saat Ini:**
  - Nol dukungan OIDC, SAML 2.0, LDAP, atau Active Directory ("SSO" di kode hanya sharing JWT HS256 lokal antar-modul; Google OAuth di `google_oauth_email.py:L1-L49` khusus pengiriman Gmail).
  - `users.password_hash` bertipe `nullable=False` (`models/user.py:L21`), tanpa kolom `auth_provider`/`external_sub`/`ad_dn`; validasi sesi (`rbac_middleware.py:L162-L163`) dan konfirmasi aksi destruktif admin (`admin_controller.py:L42-L68`) terikat langsung ke hash password lokal (`pv`).
  - Endpoint `POST /auth/register` (`auth_controller.py:L314-L408`) terbuka untuk publik tanpa rate-limit, verifikasi email, atau pembatasan domain korporat, dan langsung menerbitkan JWT aktif.
- **Dampak di Skala Enterprise PLN:** Tidak memenuhi kebijakan keamanan TI BUMN yang mewajibkan federasi identitas terpusat (Microsoft Entra ID / PLN IAM / AD + MFA); provisioning akun SSO tanpa password terblokir constraint skema; self-registration publik menjadi celah akses tidak sah.
- **Jalur Persiapan / Target Arsitektur:** Sekarang: buat seam `AuthProvider` (default `LocalPasswordAuthProvider`), tambahkan kolom `auth_provider`, `external_subject`, `token_version` (pengganti `pv`), jadikan `password_hash` nullable, dan kunci `/auth/register` di balik `ALLOW_PUBLIC_REGISTRATION=0`. Di PLN: pasang `OIDCAuthProvider` (Entra ID/Keycloak) atau `LDAPAuthProvider` via env config.

#### `[ENT-09][KRITIS][UPGRADE-AT-PLN]` Model Data Single-Tenant Global Tanpa `unit_id`/`tenant_id` & Hardcode Identitas 1 Unit TDC
- **Lokasi:**
  - `models/pegawai.py:L22,L28-L31`, `models/jabatan.py:L20`, `models/fase3.py:L87-L98,L113-L124,L156,L170`, `models/tdc_reservasi.py:L156-L166`
  - `models/sertifikat_eksternal.py:L26-L37,L65`, `models/pelatihan.py:L74-L78`, `controllers/reservasi/room_controller.py:L120,L167-L175`, `services/reservasi/room_meta.py:L100,L117`, `config/database.py:L287-L300`, `services/email_service.py:L79,L145,L361`
- **Fakta Saat Ini:**
  - Nol FK `unit_id`/`tenant_id`/`branch_id` di seluruh tabel `public` maupun `reservasi`; unit kerja hanya string teks bebas (`pegawai.unit_kerja`) tanpa isolasi akses (seluruh `admin`/`staff`/`manajemen` melihat dan mengubah data lintas unit secara global).
  - `KpiSnapshot` memakai `bulan` sebagai Primary Key tunggal (`models/fase3.py:L90`), dan `reservasi.settings` serta `ellipse_sync_config` bersifat singleton global.
  - Nama organisasi, `"Surabaya"`, `"Gedung TDC"`, 12 nama ruang fisik, domain `@plnnusantarapower.co.id`, serta nama personal `"WILLY SISKA"` dan `"Mas Risanto"` ter-hardcode langsung di kode/model.
- **Dampak di Skala Enterprise PLN:** Jika diterapkan lintas Unit Pembangkitan / UIW / TDC regional PLN, tidak ada isolasi data antar-unit, KPI per unit tidak dapat direkam di `kpi_snapshot`, dan dokumen sertifikat/email unit lain tercetak dengan lokasi/penandatangan Surabaya secara keliru.
- **Jalur Persiapan / Target Arsitektur:** Sekarang: eksternalisasi seluruh string branding/kota/penandatangan/domain email ke `config/settings.py` & `reservasi.settings` agar bebas hardcode personal/lokasi. Di PLN: jika ekspansi multi-unit/multi-TDC dijalankan, tambahkan tabel `master_unit`, FK `id_unit`, refactor PK `kpi_snapshot(id_unit, bulan)`, dan terapkan scoping query/PostgreSQL RLS.

#### `[ENT-10][KRITIS][PREPARE-NOW]` Celah RBAC: Audit Log Terbuka ke `viewer`, Eskalasi Lintas Portal & Endpoint Master Publik
- **Lokasi:**
  - `controllers/audit_controller.py:L16,L33-L62` (`require_audit_reader` menyertakan `"viewer"`)
  - `controllers/reservasi/tdc_user_controller.py:L171-L259` (`require_reservasi_admin` memutasi `public.users`)
  - `controllers/master_controller.py:L113-L125` (`GET /api/jabatan` tanpa auth guard)
- **Fakta Saat Ini:**
  - `audit_controller.py:L16` memasukkan `"viewer"` ke `require_audit_reader` tanpa pembatasan `id_user`, sehingga akun `viewer` mana pun (termasuk akun self-register) dapat membaca seluruh log aktivitas/aktor/telemetri sistem pada `/api/audit-log/aktivitas-pengguna`, `/actors`, dan `/telemetry`.
  - `tdc_user_controller.py:L171-L259` hanya memeriksa `require_reservasi_admin` (`reservasi_role == "admin"` atau `can_manage_master`), namun mengizinkan perubahan `public.users.role` (`L205-L206`), `password_hash`, `is_active`, dan hard-delete `User`; `GET /api/jabatan` (`master_controller.py:L113-L125`) tidak memiliki dependency autentikasi.
- **Dampak di Skala Enterprise PLN:** Menjadi temuan pentest kritikal (Broken Access Control — OWASP A01): kebocoran jejak audit korporasi ke pegawai biasa, eskalasi hak akses dari modul Reservasi ke Admin Monitoring, dan enumerasi struktur jabatan tanpa autentikasi.
- **Jalur Persiapan / Target Arsitektur:** Sekarang: hapus `"viewer"` dari `require_audit_reader`, batasi mutasi `public.users` di `tdc_user_controller` hanya untuk `monitoring_role == "admin"` (pisahkan pengelolaan `portal_user_access`), dan pasang `Depends(require_any_authenticated)` pada `GET /api/jabatan`. Di PLN: verifikasi via automated security test & pentest korporasi.

---

### Kategori: TINGGI

#### `[ENT-11][TINGGI][PREPARE-NOW]` Hard Delete Menghapus Riwayat Kepatuhan Sertifikasi & Audit Trail Tidak Lengkap
- **Lokasi:**
  - `models/fase3.py:L47-L74`, `services/audit_service.py:L29-L62`
  - `services/sertifikasi_service.py:L992-L1044` (hard-delete `Sertifikasi`, `RiwayatSertifikasi`, `LogNotifikasiEmail`, `Dokumen`, `Pelatihan`)
  - `controllers/auth_controller.py:L113-L228,L242-L259,L314-L408`, `controllers/reservasi/tdc_user_controller.py:L247-L259`, `controllers/reservasi/room_controller.py:L110-L225`, `controllers/sertifikat_eksternal_controller.py:L123-L237`
- **Fakta Saat Ini:**
  - Soft-delete (`deleted_at`) hanya ada di `pegawai`; `delete_sertifikasi()` (`L992-L1014`) mengeksekusi hard-delete pada `Sertifikasi`, `RiwayatSertifikasi`, `LogNotifikasiEmail`, dan `Dokumen` (demikian pula `pelatihan`, `users`, `agenda`, `room`, dan `sertifikat_eksternal`).
  - Tabel `audit_log` tidak punya `before_state`/`after_state`, `user_agent`, atau `request_id`; `to_dict()` tidak mengekspor `ip`; sebagian besar panggilan `record_audit()` tidak meneruskan `request` (`ip = NULL`); event login/logout/register/delete user/CRUD room/sertifikat eksternal tidak diaudit; nol kolom `updated_by` di seluruh skema.
- **Dampak di Skala Enterprise PLN:** Melanggar standar audit ketenagalistrikan & ISO 27001 karena bukti historis sertifikat bisa lenyap permanen dan investigasi forensik gagal melacak siapa melakukan login/perubahan nilai/penghapusan dari IP mana.
- **Jalur Persiapan / Target Arsitektur:** Sekarang: ubah penghapusan `sertifikasi`, `pelatihan`, dan `users` ke soft-delete (`deleted_at`), lengkapi `audit_log` dengan `request_id`/`user_agent`/`changes_json` + audit event auth & CRUD yang hilang, serta pastikan `request` selalu diteruskan. Di PLN: terapkan trigger append-only DB (WORM) dan forwarding audit ke SIEM korporat.

#### `[ENT-12][TINGGI][PREPARE-NOW]` `DatabaseStateBackend` L1 Negative Cache (15s Revocation Lag) & Insert Race Fail-Open Rate Limit
- **Lokasi:**
  - `services/state_backend.py:L67-L160,L234-L275` (`DatabaseStateBackend._l1_kv`, `get_json`, `set_json`, `check_and_increment_rate_limit`)
  - `services/auth_service.py:L426-L454` (`revoke_token_jti`, `is_token_jti_revoked`)
- **Fakta Saat Ini:**
  - `DatabaseStateBackend._l1_kv` (`L74`) menyimpan cache negative miss (`None`) selama 15 detik (`L120`), sehingga token JWT yang telah logout di Worker A tetap diterima Worker B hingga 15 detik.
  - Pada `check_and_increment_rate_limit()` (`L234-L275`) dan `set_json()` (`L132-L160`), `self._lock` hanya lokal per proses; dua pod yang membuat `bucket_key`/`state_key` baru serentak memicu `IntegrityError` yang ditelan `except Exception` (`L272-L274`) lalu mengembalikan fail-open `(True, 0, limit)`.
- **Dampak di Skala Enterprise PLN:** Jika Redis sedang failover atau belum diaktifkan, token yang telah dicabut pasca-logout masih bisa dipakai di pod lain, dan burst request serentak dapat mem-bypass rate limiter via fail-open.
- **Jalur Persiapan / Target Arsitektur:** Sekarang: gunakan `INSERT ... ON CONFLICT DO UPDATE` atomik pada `DatabaseStateBackend` dan nonaktifkan negative L1 cache untuk prefix `revoked_jti:`. Di PLN: wajibkan `RedisStateBackend` (Managed Redis HA) di produksi tanpa silent fallback ke DB.

#### `[ENT-13][TINGGI][PREPARE-NOW]` Cron Email Sinkron Menahan Koneksi DB 45 Detik (`list_all_sertifikasi()`) & `BackgroundTasks` Non-Persisten
- **Lokasi:**
  - `services/email_service.py:L644,L723-L785`, `controllers/email_controller.py:L54-L77,L98-L130,L228-L268`
  - `controllers/reservasi/agenda_controller.py:L860-L863,L1057,L1083`, `controllers/reservasi/setting_controller.py:L542,L572-L578`, `services/ai_tools_registry.py:L1615-L1617,L1674-L1723`
- **Fakta Saat Ini:**
  - `run_daily_email_reminder_scan()` (`email_service.py:L745`) memanggil `list_all_sertifikasi()` (memuat seluruh sertifikat aktif di DB ke Python alih-alih filter SQL `tgl_expired <= ...`), lalu mengirim hingga 40 email sinkron dengan `time.sleep(0.3)` per pesan (`L781`) sampai `TIME_BUDGET_SECONDS = 45`, sambil menahan sesi DB + koneksi SMTP.
  - Email reservasi, persetujuan/penolakan agenda, dan formulir kontak memakai FastAPI `BackgroundTasks` in-memory tanpa persistensi atau mekanisme retry.
- **Dampak di Skala Enterprise PLN:** Dengan ribuan pegawai dan ratusan sertifikat jatuh tempo harian, cron HTTP cepat timeout, menyita koneksi pool DB selama 45 detik penuh, dan `BackgroundTasks` kehilangan email konfirmasi booking saat pod di-scale-down atau rolling restart.
- **Jalur Persiapan / Target Arsitektur:** Sekarang: dorong filter rentang `tgl_expired` ke query SQL, lepas sesi DB selama panggilan jaringan SMTP/OAuth, dan arahkan seluruh pengiriman email ke `TaskQueueAdapter` berbasis outbox DB/Redis. Di PLN: eksekusi scan via K8s `CronJob` yang meng-enqueue batch kecil ke worker asinkron terpisah.

#### `[ENT-14][TINGGI][PREPARE-NOW]` Dual Subsistem Email Duplikatif, Log Flat-File Lokal, Tanpa Retry/DLQ & Tanpa Abstraksi MS Graph API
- **Lokasi:**
  - `services/email_service.py:L69-L125,L194-L206,L444-L481,L567-L568`, `models/email_log.py:L14-L28`
  - `services/reservasi/email_service.py:L22-L26,L109-L162,L223-L231,L315-L336`, `controllers/reservasi/setting_controller.py:L290-L297`
  - `services/reservasi/google_oauth_email.py:L187-L194,L531-L543`
- **Fakta Saat Ini:**
  - Pembacaan konfigurasi & pengiriman email terduplikasi di dua modul berbeda (`services/email_service.py` vs `services/reservasi/email_service.py`) dengan default pengirim & timeout berbeda (`20s` vs `12s`); hanya mendukung SMTP Basic Auth dan Gmail REST API (nol abstraksi Microsoft Graph API).
  - Email reservasi menulis log datar ke `writable/logs/email_notifications.log` tanpa lock & nol retry; email monitoring selalu menulis file HTML ke `storage/email_outbox/` di disk lokal, dan `models/email_log.py` tidak mendeklarasikan indeks unik `uq_email_periode`.
- **Dampak di Skala Enterprise PLN:** Lingkungan Microsoft 365 PLN umumnya memblokir SMTP Basic Auth; tanpa transport adapter tunggal, migrasi ke Graph API harus merombak dua modul; log email reservasi hilang/terpecah antar pod; kegagalan sementara tidak di-retry dengan exponential backoff/DLQ.
- **Jalur Persiapan / Target Arsitektur:** Sekarang: konsolidasikan kedua modul di balik `EmailTransportAdapter` (`smtp` | `google_oauth` | `ms_graph` stub), simpan log email reservasi ke tabel DB, matikan penulisan disk `email_outbox` di prod, dan deklarasikan `uq_email_periode` pada model ORM. Di PLN: aktifkan `MSGraphEmailTransport` atau Corporate SMTP Relay lewat worker ber-retry/DLQ.

#### `[ENT-15][TINGGI][PREPARE-NOW]` Coupling Dialek PostgreSQL/SQLite pada Engine `connect_args`, Raw DDL, `LIMIT` & Partial Index
- **Lokasi:**
  - `config/database.py:L36-L42,L69-L100,L147-L190,L248-L251,L406-L535,L648-L673`, `requirements.txt:L3-L5`
  - `services/reset_service.py:L185-L204`, `migrations/versions/0002_fase3_hardening.py:L130-L135`, `migrations/versions/0003_fase4_pln_disc2.py:L137-L138`
  - `controllers/db_viewer_controller.py:L83,L114-L119`, `services/backup_monitoring_service.py:L104-L105,L167`
- **Fakta Saat Ini:**
  - `_build_engine()` meneruskan `connect_args` khusus libpq (`application_name`, `keepalives`, `keepalives_idle`, `hostaddr` port 5432) untuk semua URL non-SQLite dan menandainya `CLOUD_POSTGRESQL`.
  - DDL & utility SQL hanya mengenal 2 cabang (`postgresql` vs `else`/SQLite) memakai `ADD COLUMN IF NOT EXISTS`, `CREATE SCHEMA IF NOT EXISTS`, `ALTER TYPE ... ADD VALUE`, `pg_advisory_xact_lock`, `DO $$ ... setval`, `PRAGMA`, `SELECT ... LIMIT`, dan double-quote identifier; partial index `uq_email_periode` hanya punya `postgresql_where` & `sqlite_where`; `with_for_update()` hanya aktif bila `dialect == "postgresql"`.
- **Dampak di Skala Enterprise PLN:** Siap untuk Managed PostgreSQL (pasca perbaikan `ENT-06`), tetapi jika standar PLN mewajibkan SQL Server (MSSQL) atau MySQL, engine langsung crash `TypeError` saat connect, query `LIMIT`/DDL gagal syntax, partial index menjadi full unique (mematahkan retry email `FAILED`), dan row lock hilang diam-diam.
- **Jalur Persiapan / Target Arsitektur:** Sekarang: jaga `connect_args` khusus PostgreSQL dengan cek `url.startswith("postgresql")`, abstraksikan helper dialect (lock/sequence/read-only), dan tambahkan `mssql_where` di migrasi Alembic. Di PLN: rekomendasikan Managed PostgreSQL 16 sebagai target primer (migrasi termulus), atau tambahkan driver `pyodbc` jika wajib MSSQL.

#### `[ENT-16][TINGGI][PREPARE-NOW]` Churn 2–4 Sesi DB per Request (`_enrich_reservasi_claims` Tanpa Cache) & Indeks Komposit Hilang pada Tabel Panas
- **Lokasi:**
  - `services/rbac_middleware.py:L45-L72,L148-L207` (`_enrich_reservasi_claims` membuka `SessionLocal()` di setiap request)
  - `models/riwayat_sertifikasi.py:L18-L20`, `models/email_log.py:L14-L28`, `models/tdc_reservasi.py:L44-L69`, `models/pegawai.py:L22`, `models/sertifikasi.py:L26-L32`, `models/pelatihan.py:L28`
  - `services/audit_service.py:L81-L88`, `controllers/reservasi/agenda_controller.py:L223-L233`
- **Fakta Saat Ini:**
  - Setiap request terautentikasi membuka 2–4 sesi `SessionLocal()` terpisah: `is_token_jti_revoked`, `_live_account`, **`_enrich_reservasi_claims` (tanpa cache sama sekali di `L45-L72`)**, ditambah sesi `get_db()` endpoint.
  - Indeks komposit/FK hilang di kolom panas: `riwayat_sertifikasi.id_pegawai`, `log_notifikasi_email.(id_pegawai, waktu_kirim, status_kirim)`, `pegawai.(unit_kerja, deleted_at, id_jabatan)`, `sertifikasi.(id_jenis_sertifikasi, id_pegawai, tgl_expired)`, `pelatihan.tahun_pelaksanaan`, `reservasi.agenda.(agenda_tempat, jenis_agenda, tgl_agenda, tgl_selesai)`, dan `audit_log.(entitas, nid)`.
  - Filter modul audit memakai 4× `ILIKE '%...%'` (`L81-L88`) dan rentang agenda memakai `CASE` non-sargable, memaksa full scan.
- **Dampak di Skala Enterprise PLN:** Pada ratusan request/detik, churn 3 sesi DB/request cepat menghabiskan connection pool, dan sequential scan berulang pada `audit_log`, `agenda`, serta `riwayat_sertifikasi` memicu lonjakan CPU & IOPS database.
- **Jalur Persiapan / Target Arsitektur:** Sekarang: gabungkan lookup `_live_account` + `_enrich_reservasi_claims` menjadi satu query ter-cache, tambah kolom eksplisit `modul` di `audit_log`, dan buat indeks komposit pada migrasi `0004_*`. Di PLN: pantau slow-query (`pg_stat_statements`) dan tambahkan indeks `pg_trgm` GIN untuk pencarian teks penuh.

#### `[ENT-17][TINGGI][UPGRADE-AT-PLN]` Tidak Ada Kesiapan Read-Replica, External Pooler (PgBouncer `NullPool`) & Archiving/Partitioning Data Historis
- **Lokasi:**
  - `config/database.py:L89-L116,L248-L254,L693-L700`
  - `models/riwayat_sertifikasi.py:L15-L38`, `models/email_log.py:L14-L28`, `models/fase3.py:L17-L74`, `models/tdc_reservasi.py:L44-L128`, `migrations/versions/0002_fase3_hardening.py:L5-L6`
- **Fakta Saat Ini:**
  - Seluruh query analitik, export, backup, `db_viewer`, transaksi OLTP, dan DDL memakai satu `engine`/`SessionLocal` (`config/database.py:L113-L116`) tanpa `READ_DATABASE_URL`, opsi `NullPool` (untuk PgBouncer transaction mode), atau `statement_timeout` global.
  - Tidak ada mekanisme partisi/arsip untuk tabel bertumbuh cepat (`riwayat_sertifikasi`, `log_notifikasi_email`, `audit_log`, `reservasi.agenda`, `presensi_peserta`) maupun pembersihan 3 tabel dokumen legacy yang dibiarkan permanen oleh migrasi `0002`.
- **Dampak di Skala Enterprise PLN:** Beban dashboard eksekutif/export/backup mengganggu latensi transaksi OLTP; pada skala 10 pod × 4 worker × 13 pool (520 koneksi), batas `max_connections` DB cepat habis tanpa PgBouncer; pertumbuhan tabel audit/log multi-tahun menurunkan performa harian.
- **Jalur Persiapan / Target Arsitektur:** Sekarang: sediakan dependency `get_read_db()` (default alias `get_db()`, otomatis membaca `READ_DATABASE_URL` bila diset) untuk endpoint analitik/export serta opsi `DB_POOL_CLASS=null` & `DB_STATEMENT_TIMEOUT_MS`. Di PLN: aktifkan Managed Read-Replica, PgBouncer, dan declarative partitioning/archiving tahunan.

#### `[ENT-18][TINGGI][PREPARE-NOW]` Tidak Ada `--proxy-headers` / `ProxyHeadersMiddleware` & Trust `X-Forwarded-*` Tidak Konsisten di Balik Enterprise LB
- **Lokasi:**
  - `Dockerfile:L22`, `Procfile:L1`, `render.yaml:L6`, `main.py:L176`, `controllers/auth_controller.py:L54-L60`, `services/audit_service.py:L14-L26`, `services/rbac_middleware.py:L114-L126`
  - `controllers/reservasi/agenda_controller.py:L398,L476,L632,L838,L1046`, `controllers/sertifikasi_controller.py:L428`, `controllers/sertifikat_eksternal_controller.py:L132-L230`, `services/reservasi/google_oauth_email.py:L141,L149`
- **Fakta Saat Ini:**
  - Tidak ada `ProxyHeadersMiddleware` maupun flag `--proxy-headers --forwarded-allow-ips` pada seluruh startup Uvicorn, sehingga `request.base_url` di 13 titik (link QR presensi, verifikasi sertifikat, fallback OAuth redirect) membentuk URL `http://` di balik TLS-terminating LB.
  - `_client_ip()` (`audit_service.py:L14-L26`) membaca `X-Forwarded-For` hanya jika `TRUST_PROXY_HEADERS=1` dan mengambil elemen paling kiri (dapat dipalsukan klien), sementara `main.py:L176` & `auth_controller.py:L57` selalu mempercayai `X-Forwarded-Proto`, dan cek Origin CSRF (`rbac_middleware.py:L116`) mengabaikan `X-Forwarded-Host`.
- **Dampak di Skala Enterprise PLN:** Di balik F5/Nginx/Kong/Azure App Gateway PLN, jika `TRUST_PROXY_HEADERS` mati maka seluruh karyawan terdeteksi 1 IP LB sehingga 1 akun terkunci memblokir satu kantor; jika aktif tanpa stripping header di LB, penyerang dapat memalsukan IP rate-limit; QR code tercetak `http://`.
- **Jalur Persiapan / Target Arsitektur:** Sekarang: aktifkan `--proxy-headers --forwarded-allow-ips=${FORWARDED_ALLOW_IPS:-127.0.0.1}`, satukan parsing IP/proto/host di utilitas terpusat, dan wajibkan `PUBLIC_BASE_URL` untuk seluruh pembuatan URL eksternal/QR. Di PLN: pastikan Ingress/LB menimpa `X-Forwarded-For` dari CIDR tepercaya.

#### `[ENT-19][TINGGI][PREPARE-NOW]` Healthcheck `/api/health` False-200 Saat DB Mati & Ketiadaan Probe `/livez`/`/readyz`
- **Lokasi:**
  - `main.py:L345-L361` (`GET /api/health`)
  - `config/database.py:L703-L715` (`test_db_connection`)
- **Fakta Saat Ini:** Satu-satunya endpoint kesehatan adalah `GET /api/health` yang selalu mengembalikan `"status": "ok"` dengan **HTTP 200 meskipun `database.connected == False`**, serta tidak memeriksa konektivitas Redis (`StateBackend`), Object Storage (`DocumentStorageAdapter`), atau Task Queue. Tidak ada pemisahan `/livez` (liveness) dan `/readyz` (readiness).
- **Dampak di Skala Enterprise PLN:** Kubernetes `readinessProbe` dan Load Balancer tetap mengalirkan trafik ke pod yang kehilangan konektivitas DB/Redis sehingga ribuan user menerima HTTP 500, sedangkan pemakaian `/api/health` sebagai liveness probe berisiko memicu restart loop saat DB failover sesaat.
- **Jalur Persiapan / Target Arsitektur:** Sekarang: tambahkan `GET /livez` (ringan, tanpa I/O) dan `GET /readyz` (cek DB + Redis + Storage bila aktif, kembalikan HTTP 503 saat `unhealthy`), serta perbaiki status code `/api/health`. Di PLN: petakan `/livez` & `/readyz` ke probe K8s/Load Balancer.

#### `[ENT-20][TINGGI][PREPARE-NOW]` Tidak Ada Structured JSON Logging, `X-Request-ID` Correlation, Prometheus Metrics & Error Tracking
- **Lokasi:**
  - `main.py:L270-L283`, `requirements.txt:L1-L19`
  - `controllers/email_controller.py:L251,L262`, `services/audit_service.py:L61`, `services/auth_service.py:L418`, `services/email_service.py:L790`, `services/sertifikasi_service.py:L108`, `services/reservasi/email_service.py:L26,L223-L231`
- **Fakta Saat Ini:** Tidak ada `logging.dictConfig` atau formatter JSON terstruktur; 7 logger stdlib berdiri sendiri, terdapat 6 `print()` di path kegagalan operasional, dan email reservasi menulis ke file lokal `writable/logs/email_notifications.log` tanpa rotasi. Tidak ada middleware `X-Request-ID`/`trace_id` (hanya `err_id` acak saat HTTP 500 di `main.py:L275`), tidak ada `/metrics` Prometheus, OpenTelemetry, atau SDK Sentry.
- **Dampak di Skala Enterprise PLN:** Tim SRE/SOC PLN tidak dapat mengindeks log di ELK/Grafana Loki, melacak satu transaksi gagal lintas LB -> App -> DB, maupun menerima alert real-time saat error rate/latensi/pool saturation melonjak.
- **Jalur Persiapan / Target Arsitektur:** Sekarang: pasang middleware `X-Request-ID` + structured JSON logging ke `stdout` (hapus `print()` dan file log lokal), serta sediakan hook opsional `SENTRY_DSN` dan `ENABLE_PROMETHEUS_METRICS=1`. Di PLN: sambungkan ke stack observability korporat (Prometheus/Grafana, ELK/Loki, Sentry/OTel Collector).

#### `[ENT-21][TINGGI][PREPARE-NOW]` Konfigurasi 12-Factor Tersebar, 20+ Env Tak Terdokumentasi, URL Vercel/Lokal Hardcoded & Secret Fail-Lazy
- **Lokasi:**
  - `config/database.py:L20-L24`, `services/auth_service.py:L24-L49`, `services/crypto_service.py:L35-L62`, `controllers/email_controller.py:L21-L35`
  - `services/email_service.py:L33-L37,L181-L188`, `services/reservasi/email_service.py:L504`, `services/reservasi/presensi_service.py:L96`, `services/sertifikat_eksternal_service.py:L2144`
  - `services/ai_copilot_service.py:L116,L177`, `views/reservasi/dashboard.html:L3971,L4307`, `.env.example:L1-L70`, `scripts/migrate_tdc_sqlite_to_neon.py:L33`
- **Fakta Saat Ini:**
  - `os.getenv()` tersebar di 18+ file tanpa skema terpusat; 20+ variabel aktif (termasuk `APP_ENV`, `APP_ENCRYPTION_KEY`, `REDIS_URL`, `STORAGE_BACKEND`, `TASK_QUEUE_BACKEND`, `TRUST_PROXY_HEADERS`, `ALLOWED_ORIGINS`) absen dari `.env.example`, dan default `JWT_EXPIRE_HOURS` (`8` vs `12`) serta `PDF_TARGET_BYTES` (`512KB` vs `250KB`) bentrok.
  - URL `https://pln-nps-monitoring-tdc.vercel.app` hardcoded di 5 file (`email_service.py:L186-L188` diam-diam menimpa `localhost` dengan URL Vercel), plus port lokal `127.0.0.1:20129`/`8090` dan path developer `/home/dapp/...`; secret (`JWT_SECRET_KEY`, `CRON_SECRET`, `APP_ENCRYPTION_KEY`) hanya gagal lazy saat request pertama.
- **Dampak di Skala Enterprise PLN:** Email/QR di jaringan internal PLN dapat mengarah ke domain publik Vercel, dan salah konfigurasi secret baru ketahuan di produksi (HTTP 503) alih-alih menggagalkan startup pod saat deployment.
- **Jalur Persiapan / Target Arsitektur:** Sekarang: buat `config/settings.py` terpusat dengan fail-fast validation saat startup, bersihkan seluruh URL Vercel/lokal/path developer, dan sinkronkan `.env.example` secara lengkap. Di PLN: kelola semua env/secret lewat K8s ConfigMap/Secrets, HashiCorp Vault, atau Azure Key Vault.

#### `[ENT-22][TINGGI][PREPARE-NOW]` Deteksi Lingkungan Hanya `production` vs Dev — Environment `staging`/UAT Jatuh ke Mode Tidak Aman
- **Lokasi:**
  - `config/database.py:L32-L33,L102-L110`, `services/auth_service.py:L18-L25,L49`, `services/crypto_service.py:L28-L61`
  - `main.py:L71-L79,L277-L282`, `controllers/email_controller.py:L26-L31`, `controllers/db_viewer_controller.py:L145-L146`, `controllers/auth_controller.py:L494-L503`
- **Fakta Saat Ini:** Logika `_is_production_env()` diduplikasi di 5 file dan hanya mengenali `production`. Semua nilai `APP_ENV` lain (`staging`, `uat`, `preview`) otomatis masuk jalur dev: menghasilkan `_EPHEMERAL_DEV_SECRET` JWT berbeda per worker (`auth_service.py:L25,L49`), membuka `/db-viewer` & `/api/auth/registered-accounts`, membiarkan `/cron-daily` tanpa `CRON_SECRET`, mengizinkan fallback SQLite, dan menampilkan nama kelas exception di respons 500.
- **Dampak di Skala Enterprise PLN:** Environment UAT/Staging multi-worker PLN akan mengalami 401 acak (JWT secret berbeda tiap worker) dan membuka permukaan serangan yang melanggar standar pentest pra-produksi PLN.
- **Jalur Persiapan / Target Arsitektur:** Sekarang: pusatkan deteksi `APP_ENV in ("development", "test", "staging", "production")` di `config/settings.py` dan berlakukan seluruh guard keamanan ketat untuk `staging` dan `production`. Di PLN: pisahkan konfigurasi dev/staging/prod secara identik (12-Factor parity).

#### `[ENT-23][TINGGI][PREPARE-NOW]` `Dockerfile` Tanpa `.dockerignore`, Root User, Dependency Unpinned, Single-Worker & Tanpa Graceful Shutdown
- **Lokasi:**
  - `Dockerfile:L1-L22`, `requirements.txt:L1-L19`, `requirements-dev.txt:L1-L4`
  - `Procfile:L1`, `render.yaml:L6-L9`, `.github/workflows/ci.yml:L27`, `main.py:L304-L309`
- **Fakta Saat Ini:**
  - Tidak ada `.dockerignore`, sehingga `COPY . .` (`Dockerfile:L16`) ikut memaketkan `.git/`, `.venv/`, `.env`, `storage/`, `writable/`, `data_uji/`, dan berkas media besar; image single-stage menyisakan `build-essential` & `libpq-dev`, berjalan sebagai `root`, tanpa `HEALTHCHECK`, meng-hardcode `--port 8000`, dan hanya 1 worker Uvicorn.
  - `main.py:L304-L309` memakai `@app.on_event("startup")` deprecated tanpa shutdown cleanup (`engine.dispose()`, penutupan WebSocket); `requirements.txt` tidak di-pin (`>=`) dan tanpa optional extras (`redis`, `rq`, `boto3`); versi Python drift (`3.11` di Dockerfile vs `3.12` di CI).
- **Dampak di Skala Enterprise PLN:** Risiko kebocoran `.env` ke container registry, penolakan kebijakan PodSecurity/OpenShift (non-root wajib), build tidak deterministik, bottleneck 1 core CPU per container, dan putusnya koneksi aktif saat rolling update.
- **Jalur Persiapan / Target Arsitektur:** Sekarang: tambahkan `.dockerignore`, multi-stage non-root `Dockerfile` + `HEALTHCHECK` + Gunicorn/Uvicorn multi-worker, pin lockfile + `requirements-enterprise.txt`, seragamkan Python `3.12`, dan migrasi ke FastAPI `lifespan` dengan graceful shutdown. Di PLN: integrasikan build & scan image (Trivy/Sonar) ke CI/CD korporat.

#### `[ENT-24][TINGGI][PREPARE-NOW]` Monolith Frontend Vue 2 (`'unsafe-eval'`), Root-Path Hardcoded, Tanpa `/api/v1/` & Bergantung CDN Eksternal
- **Lokasi:**
  - `views/reservasi/index.html:L11534-L11539`, `views/reservasi/dashboard.html:L5498-L5510,L8533-L8538`, `views/index.html:L22-L38`
  - `main.py:L53-L57,L211-L266,L570-L598`, `controllers/reservasi/presensi_controller.py:L65,L146`, `controllers/db_viewer_controller.py:L142-L154`, `public/js/core/api.js:L65`, `vercel.json:L25-L37`
- **Fakta Saat Ini:**
  - Portal Reservasi & Control Room berupa 2 file HTML monolitik (11.670 & 9.225 baris) memakai Vue 2 runtime compiler (memaksa CSP `'unsafe-eval'` & `'unsafe-inline'`, `main.py:L255-L266`) dan masih memuat `pusher.min.js` yang tak dipakai; tidak ada bundler (`package.json`/Vite), sehingga modul ES `/public/js/**` tanpa content-hash terpaksa `max-age=0, must-revalidate`.
  - Semua URL API, aset, navigasi, dan WebSocket (`${wsProto}//${loc.host}/ws`) di-hardcode ke root `/` tanpa `root_path` FastAPI; belum ada `/api/v1/`; template Jinja2 (`/verify/cert`, `/presensi`) dibaca dari disk tiap request via `from_string`; halaman memuat Google Fonts, `cdnjs.cloudflare.com`, `cdn.jsdelivr.net`, dan `maps.google.com`.
- **Dampak di Skala Enterprise PLN:** Deploy di balik reverse proxy subpath (`/tdc/`) langsung 404; jaringan intranet/air-gap PLN memblokir CDN publik sehingga export Excel client-side & ikon/font rusak; `'unsafe-eval'` menjadi temuan pentest; perubahan API berisiko memutus integrasi sistem HR/mobile PLN tanpa `/api/v1/`.
- **Jalur Persiapan / Target Arsitektur:** Sekarang: vendor-kan lokal aset CDN publik (SheetJS/Fonts/FontAwesome) agar siap intranet/air-gap, dukung `APP_ROOT_PATH` + injeksi `BASE_PATH` di template, cache Jinja2 via `FileSystemLoader`, dan siapkan prefix `/api/v1/` (alias `/api/`). Di PLN: sajikan aset via CDN/Nginx dan modernisasi bertahap Vue 2 monolith ke SPA ter-bundle (Vite) tanpa `'unsafe-eval'`.

---

### Kategori: SEDANG

#### `[ENT-25][SEDANG][PREPARE-NOW]` RBAC Statis 4-Enum Tersebar Inline, Hardcode NID Superadmin & Tanpa Mapping Grup AD
- **Lokasi:** `models/user.py:L22`, `models/tdc_reservasi.py:L184-L201`, `services/auth_service.py:L63-L184`, `services/rbac_middleware.py:L218-L296,L345-L398`, `controllers/sertifikasi_controller.py:L141,L198,L376-L410`, `controllers/reservasi/tdc_user_controller.py:L199,L252`, `main.py:L297,L321-L325`
- **Fakta Saat Ini:** Role monitoring terkunci pada SQL `Enum("admin","staff","manajemen","viewer")`, pengecekan string role tersebar inline di 15+ tempat, NID superadmin `("ADMIN", "8810001A")` ter-hardcode (`tdc_user_controller.py:L199,L252`), dan `ROLE_ROUTING_AND_PERMISSIONS` hanya metadata UI (bukan guard backend). Belum ada mapping grup Active Directory -> role.
- **Dampak di Skala Enterprise PLN:** Penambahan peran baru (`auditor_internal`, `admin_unit`) membutuhkan migrasi Enum + banyak edit controller, dan klaim grup AD/OIDC tidak dapat dipetakan secara deklaratif.
- **Jalur Persiapan / Target Arsitektur:** Sekarang: hapus hardcode NID superadmin, pusatkan guard pada dependency berbasis capability (`require_permission(...)`), dan tambahkan config `SSO_GROUP_ROLE_MAP`. Di PLN: integrasikan grup AD/Entra ID ke tabel mapping RBAC dinamis.

#### `[ENT-26][SEDANG][PREPARE-NOW]` Ketidakseragaman Tipe Tanggal `VARCHAR`, Boolean/SmallInteger & Naive Timestamp Rentan Drift Timezone
- **Lokasi:** `models/tdc_reservasi.py:L40-L41,L53-L69,L84-L100`, `models/pegawai.py:L23,L32-L33`, `models/sertifikasi.py:L33,L57`, `config/timeutil.py:L28-L40`, `services/sertifikasi_service.py:L82,L240`
- **Fakta Saat Ini:** `Agenda.tgl_agenda`, `tgl_selesai`, dan `PresensiPeserta.tgl_presensi` bertipe `VARCHAR` (bukan `Date`); boolean bercampur `SmallInteger (0/1)`, `Integer`, dan `Boolean`; seluruh `DateTime` naive (`datetime.utcnow` deprecated di `tdc_reservasi.py` vs `func.now()` bergantung timezone OS server DB); status `"ALWAYS_ACTIVE"` memakai sentinel `9999-12-31`.
- **Dampak di Skala Enterprise PLN:** Jika server DB on-prem PLN berjalan pada timezone `Asia/Jakarta` (bukan UTC), `func.now()` bergeser 7 jam dibanding `datetime.utcnow()`; kolom tanggal `VARCHAR` menghalangi partisi waktu dan agregasi Data Warehouse/BI.
- **Jalur Persiapan / Target Arsitektur:** Sekarang: ganti `datetime.utcnow` ke `now_utc_naive()` dan tetapkan session timezone UTC pada koneksi DB. Di PLN: migrasikan kolom tanggal `reservasi` ke `DATE` dan timestamp ke `TIMESTAMPTZ` pada jendela maintenance.

#### `[ENT-27][SEDANG][PREPARE-NOW]` Race Condition Pembuatan `agenda_kode` & Purge Foto Presensi Tanpa Distributed Lock
- **Lokasi:** `controllers/reservasi/agenda_controller.py:L791-L797`, `models/tdc_reservasi.py:L49`, `controllers/email_controller.py:L239-L249`, `services/reservasi/presensi_service.py:L438-L505`
- **Fakta Saat Ini:** `agenda_kode` dihitung via `max(agenda_id) + 1` tanpa `UNIQUE` constraint di DB (`models/tdc_reservasi.py:L49`), sehingga 2 reservasi serentak pada ruangan berbeda dapat menghasilkan kode tiket identik. `run_presensi_photo_retention_purge()` tidak memakai distributed lock sehingga pemicuan cron ganda dapat berlomba menghapus objek storage & menduplikasi audit log.
- **Dampak di Skala Enterprise PLN:** Pada beban booking tinggi atau pemicuan cron lintas pod, terjadi duplikasi nomor tiket reservasi dan race penghapusan objek S3/MinIO.
- **Jalur Persiapan / Target Arsitektur:** Sekarang: gunakan sequence DB/UUID pendek + `UNIQUE` index pada `agenda_kode`, dan bungkus purge retensi dengan `pg_try_advisory_lock`/Redis lock. Di PLN: jadwalkan purge via K8s `CronJob` (`concurrencyPolicy: Forbid`).

#### `[ENT-28][SEDANG][PREPARE-NOW]` Celah Atomik `INCR`+`EXPIRE` di `RedisStateBackend` & Tidak Ada Pruning `sys_rate_limit`
- **Lokasi:** `services/state_backend.py:L234-L275,L340-L352`
- **Fakta Saat Ini:** Di `RedisStateBackend.check_and_increment_rate_limit()` (`L343-L348`), `expire()` dipanggil di luar pipeline `incr`; bila proses crash di antara keduanya, key rate-limit tertinggal permanen tanpa TTL. Pada `DatabaseStateBackend`, baris kedaluwarsa di `sys_rate_limit` tidak pernah di-prune (berbeda dengan `sys_security_state` di `L152-L154`).
- **Dampak di Skala Enterprise PLN:** Potensi pemblokiran permanen IP/akun di Redis saat crash worker, atau pertumbuhan tak terbatas tabel `sys_rate_limit` bila mode DB dipakai.
- **Jalur Persiapan / Target Arsitektur:** Sekarang: ubah rate-limit Redis memakai Lua script atomik (`INCR` + `EXPIRE` pada hit pertama) dan tambahkan pruning berkala untuk `sys_rate_limit`. Di PLN: pantau memori/eviction policy Redis (`volatile-ttl`).

#### `[ENT-29][SEDANG][PREPARE-NOW]` Katalog FTP 82.989 Baris Dimuat Penuh ke RAM Tiap Worker & Pencarian Linear `O(N)`
- **Lokasi:** `services/ftp_catalog_service.py:L21-L25,L76-L135,L151-L202`
- **Fakta Saat Ini:** `synology_ftp_catalog.json` (82.989 entri) dibaca dari disk lokal dan dimuat penuh ke RAM global `_CACHED_ENTRIES` di setiap worker pada request pertama, lalu dipindai linear `O(N)` per pencarian (`O(N×M)` di `bulk_audit_service.py`).
- **Dampak di Skala Enterprise PLN:** Pada 4–8 worker/pod, jejak RAM berlipat ganda hanya untuk katalog statis, pembaruan katalog butuh redeploy image, dan bulk audit membebani CPU worker.
- **Jalur Persiapan / Target Arsitektur:** Sekarang: bungkus akses katalog di balik interface repositori agar tidak terikat file lokal repo. Di PLN: pindahkan indeks katalog ke tabel PostgreSQL (`pg_trgm` GIN) atau OpenSearch yang disinkronkan terjadwal dari NAS/S3.

#### `[ENT-30][SEDANG][PREPARE-NOW]` Endpoint Publik `POST /api/contact/send` Tanpa Rate-Limit & Logout GET Tanpa CSRF Guard
- **Lokasi:** `controllers/reservasi/setting_controller.py:L541-L579`, `controllers/auth_controller.py:L242-L259`
- **Fakta Saat Ini:** `POST /api/contact/send` dapat dipanggil publik tanpa autentikasi dan tanpa rate-limit `StateBackend`, langsung menjadwalkan pengiriman email via `BackgroundTasks`. Route `GET /auth/logout`, `/logout`, dan `/api/auth/logout` mencabut JTI sesi tanpa validasi CSRF (rentan logout CSRF via tag `<img>`).
- **Dampak di Skala Enterprise PLN:** Berpotensi disalahgunakan sebagai spam relay ke inbox TDC/SMTP korporat (memicu throttling/blokir reputasi pengirim) dan menjadi temuan pentest OWASP.
- **Jalur Persiapan / Target Arsitektur:** Sekarang: pasang rate-limit berbasis `StateBackend` pada `/api/contact/send` dan wajibkan `POST` + CSRF token untuk logout (jadikan `GET` sekadar redirect/deprecated). Di PLN: tambah proteksi WAF/Rate-Limit pada Reverse Proxy/Ingress.

#### `[ENT-31][SEDANG][UPGRADE-AT-PLN]` Otomasi Backup `pg_dump` Belum Memiliki Uji/Script Restore Terotomasi & Snapshot In-App Tanpa Restore
- **Lokasi:** `.github/workflows/neon_db_backup.yml:L1-L73`, `controllers/admin_controller.py:L61-L159`, `controllers/reservasi/backup_controller.py:L18-L139`
- **Fakta Saat Ini:** Workflow backup otomatis `pg_dump` GPG di GitHub Actions hanya mencantumkan 1 baris komentar perintah restore tanpa uji restore otomatis. Endpoint backup in-app (`/api/admin/backups`, `/api/backup/create`) hanya mengekspor JSON ke disk lokal dan tidak memiliki endpoint/script restore snapshot produksi (hanya `restore-baseline` untuk data demo).
- **Dampak di Skala Enterprise PLN:** Tanpa prosedur & uji restore terotomasi, RPO/RTO bencana (Disaster Recovery) tidak tervalidasi saat terjadi insiden korupsi data atau kesalahan operasional.
- **Jalur Persiapan / Target Arsitektur:** Sekarang: sediakan script verifikasi restore `pg_dump` di `scripts/` dan posisikan backup JSON in-app hanya sebagai ekspor arsip (bukan DR). Di PLN: aktifkan Managed PostgreSQL Automated Snapshot + PITR cross-region dengan drill restore berkala.

---

## 3. Peta "Prepare Now vs Upgrade Later at PLN"

### A. Prepare Now (Pre-Handover — Low-Effort, High-Leverage di Codebase Saat Ini)
Fokus: memasang *seam*/abstraksi tipis, menyambungkan adapter yang sudah ada, dan menutup celah arsitektur/keamanan agar tim IT PLN cukup menukar config/adapter tanpa merombak core logic.

| Prioritas | Paket Persiapan Pre-Handover | ID Temuan | Bukti Target Selesai (Definition of Done) |
|---|---|---|---|
| **P0 (Wajib)** | **Konsolidasi Alembic `0004_*` & Matikan Runtime DDL:** masukkan 14 tabel bypass (`jadwal_pelatihan_mingguan`, `reservasi.*`, `sertifikat_eksternal`, `sys_*`), indeks komposit panas, `uq_email_periode`, `agenda_kode UNIQUE`; hapus hardcode `"0003_fase4"`; tambah `AUTO_MIGRATE_ON_STARTUP=0`. | `ENT-06`, `ENT-15`, `ENT-16`, `ENT-26`, `ENT-27` | Fresh DB PostgreSQL lulus `alembic upgrade head` & seluruh test tanpa DDL runtime; akun DB non-DDL bisa menjalankan aplikasi. |
| **P0 (Wajib)** | **Wiring Penuh 3 Adapter Inti + Satukan Email:** pasang `DocumentStorageAdapter` ke `dokumen_service` & `media_helper`; pasang `TaskQueueAdapter` ke email, bulk import/ZIP/PDF; ubah Excel 2-langkah ke streaming; satukan email di balik `EmailTransportAdapter` (`ms_graph` stub) + log DB; hapus dual-write lokal HitL & cache gabungan `_live_account` + `_enrich_reservasi_claims`. | `ENT-01`, `ENT-02`, `ENT-03`, `ENT-04`, `ENT-05`, `ENT-12`, `ENT-13`, `ENT-14`, `ENT-28` | 0 file baru ditulis ke disk lokal di mode `s3`; `get_task_queue_backend()` terpasang di semua job berat; 1 query auth per request. |
| **P0 (Wajib)** | **Hardening RBAC, Soft-Delete Kepatuhan & Seam `AuthProvider`:** cabut `viewer` dari audit log, pisahkan izin `tdc_user_controller`, auth `GET /api/jabatan`, rate-limit `/api/contact/send`, `ALLOW_PUBLIC_REGISTRATION=0`, soft-delete `sertifikasi`/`pelatihan`/`users`, lengkapi `audit_log` (`ip`, `request_id`, event auth), tambah interface `AuthProvider` + kolom `auth_provider`/`external_subject` + `password_hash` nullable. | `ENT-08`, `ENT-10`, `ENT-11`, `ENT-25`, `ENT-30` | Test RBAC negatif lulus untuk `viewer`/cross-portal; penghapusan sertifikasi mempertahankan riwayat; `AuthProvider` terisolasi. |
| **P1 (Tinggi)** | **Pagination Wajib, Query Hygiene & Intranet/Proxy Readiness:** paginasi wajib + pangkas `/api/bootstrap`, perbaiki 8 N+1 (`joinedload`), filter SQL di cron email, tambah `get_read_db()` & `DB_POOL_CLASS=null`, vendor-kan aset CDN publik, dukung `APP_ROOT_PATH`, `--proxy-headers`, `/api/v1/` alias. | `ENT-07`, `ENT-17`, `ENT-18`, `ENT-24`, `ENT-29` | Semua list API dibatasi `max_page_size`; UI berfungsi 100% offline/intranet & di balik subpath `/tdc/`. |
| **P1 (Tinggi)** | **12-Factor, Observability & Container Hygiene:** buat `config/settings.py` fail-fast (`staging`/`production`), hapus URL Vercel/lokal/branding personal hardcoded, lengkapi `.env.example`, tambah `/livez` & `/readyz` (HTTP 503), JSON logging + `X-Request-ID`, `.dockerignore`, multi-stage non-root `Dockerfile`, lock dependency, `lifespan` cleanup. | `ENT-09`, `ENT-19`, `ENT-20`, `ENT-21`, `ENT-22`, `ENT-23` | Image Docker non-root <300 MB tanpa `.env`/`.git`; `/readyz` kembali 503 saat DB mati; startup fail-fast bila secret hilang. |

### B. Upgrade Later (Dieksekusi di Infrastruktur Enterprise PLN)
- **Database Managed HA (`ENT-15`, `ENT-17`, `ENT-31`):** Managed PostgreSQL 16 Multi-AZ + Read-Replica (`READ_DATABASE_URL`) + PgBouncer (`DB_POOL_CLASS=null`) + declarative partitioning tabel historis (`riwayat_sertifikasi`, `log_notifikasi_email`, `audit_log`, `agenda`) + PITR & DR restore drill terjadwal.
- **Managed Redis Cluster (`ENT-01`, `ENT-02`, `ENT-12`, `ENT-28`):** Aktivasi `REDIS_URL` untuk `RedisStateBackend` (Lua atomic rate-limit), shared app/auth cache, dan `RedisPubSubBroker` WebSocket lintas pod.
- **Enterprise Object Storage & Search (`ENT-03`, `ENT-04`, `ENT-29`):** Aktivasi `STORAGE_BACKEND=s3` (MinIO/AWS S3/Azure Blob) + backfill BYTEA historis + migrasi katalog FTP 82.989 baris ke PostgreSQL `pg_trgm`/OpenSearch.
- **Dedicated Async Workers & Corporate Mail (`ENT-05`, `ENT-13`, `ENT-14`, `ENT-27`):** Deployment pod worker terpisah (`TASK_QUEUE_BACKEND=rq`/Celery/ARQ) + K8s `CronJob` (`concurrencyPolicy: Forbid`) + `MSGraphEmailTransport` Exchange Online / Corporate Relay.
- **Corporate Identity & Multi-Unit Expansion (`ENT-08`, `ENT-09`, `ENT-25`):** Implementasi `OIDCAuthProvider` (Entra ID / PLN IAM) / `LDAPAuthProvider` + mapping grup AD; perluasan skema `master_unit` & PostgreSQL RLS bila diadopsi multi-unit.
- **Edge, Observability & UI Modernization (`ENT-11`, `ENT-20`, `ENT-24`):** Nginx/F5/Kong Ingress + WAF + CDN statis, integrasi Prometheus/Grafana/ELK/Loki/Sentry/SIEM (WORM audit), serta migrasi bertahap Vue 2 monolith ke SPA ter-bundle (Vite) tanpa `'unsafe-eval'`.

---

## 4. Rancangan Struktur Dokumen Handoff IT PLN (`ENTERPRISE_SCALING_GUIDE.md`)

Outline konkret berikut dirancang berbasis fakta kode aktual agar optimal dibaca oleh **Tim IT/Infra PLN** maupun **AI Coding Agent mereka** setelah fase finalisasi selesai:

1. **Peta Topologi Sistem & Inventaris Modul (`Architecture & Boundary Map`)**
   - Peta 20 router FastAPI, 2 skema DB (`public` Monitoring & `reservasi` Manajemen TDC), batas auth/CSRF/WebSocket, serta daftar fitur dev/legacy yang wajib dimatikan di produksi (`ENABLE_DB_VIEWER=0`, `ALLOW_PUBLIC_REGISTRATION=0`, `ALLOW_SQLITE_DEV=0`, `AUTO_MIGRATE_ON_STARTUP=0`).
2. **Kontrak Variabel Lingkungan & Secrets (`Complete 12-Factor Env Matrix`)**
   - Tabel master tunggal seluruh env var (termasuk 20+ variabel aktif di kode yang sebelumnya absen dari `.env.example`), dipetakan per `APP_ENV` (`development|staging|production`) & klasifikasi Secret (K8s Secret/Vault):
   - **Core & Security:** `APP_ENV`, `JWT_SECRET_KEY`, `APP_ENCRYPTION_KEY`, `CRON_SECRET`, `PUBLIC_BASE_URL`, `APP_ROOT_PATH`, `ALLOWED_ORIGINS`, `TRUST_PROXY_HEADERS`, `FORWARDED_ALLOW_IPS`, `ALLOW_PUBLIC_REGISTRATION`, `ENABLE_DB_VIEWER`, `ALLOW_PUBLIC_ACCOUNT_DIRECTORY`.
   - **Database & Pooler:** `DATABASE_URL`, `READ_DATABASE_URL`, `DB_POOL_SIZE`, `DB_MAX_OVERFLOW`, `DB_POOL_CLASS`, `DB_CONNECT_TIMEOUT`, `DB_FORCE_IPV4`, `AUTO_MIGRATE_ON_STARTUP`, `ALLOW_SQLITE_DEV`.
   - **Backing Adapters:** `REDIS_URL`, `STORAGE_BACKEND`, `S3_BUCKET`, `S3_ENDPOINT_URL`, `S3_REGION`, `STORAGE_NAS_DIR`, `TASK_QUEUE_BACKEND`, `EMAIL_TRANSPORT_MODE`, `AUTH_PROVIDER`, `SSO_GROUP_ROLE_MAP`, `SENTRY_DSN`, `ENABLE_PROMETHEUS_METRICS`.
3. **Registri Seam & Kontrak Adapter (`Extension Points for Engineers & AI Agents`)**
   | Seam / Interface | Lokasi File Target | Mode Free / Default | Target Enterprise PLN | Env Aktivasi |
   |---|---|---|---|---|
   | `StateBackend` | `services/state_backend.py` | PostgreSQL `sys_*` | Managed Redis Cluster | `REDIS_URL` |
   | `DocumentStorageAdapter` | `services/storage_backend.py` | DB BYTEA | S3 / MinIO / Azure Blob / NAS | `STORAGE_BACKEND`, `S3_*` |
   | `TaskQueueAdapter` | `services/task_queue_backend.py` | Inline / BackgroundTasks | RQ / Celery / ARQ Worker | `TASK_QUEUE_BACKEND`, `REDIS_URL` |
   | `EmailTransportAdapter` | `services/email_service.py` | SMTP / Gmail OAuth | MS Graph API / Corporate Relay | `EMAIL_TRANSPORT_MODE`, `MS_GRAPH_*` |
   | `AuthProvider` | `services/auth_service.py` | Local bcrypt | OIDC (Entra ID / IAM) / LDAP | `AUTH_PROVIDER`, `OIDC_*` |
   | `RealtimeBroker` | `services/reservasi/realtime.py` | In-Memory Set | Redis Pub/Sub | `REDIS_URL` |
4. **Playbook Cutover Enterprise Bertahap (`Ordered Infrastructure Migration Runbook`)**
   - **Fase 1 (Database & Pooler):** Provision Managed PostgreSQL 16 + PgBouncer, jalankan `alembic upgrade head` memakai akun DDL terpisah, verifikasi seluruh indeks komposit & Read-Replica (`READ_DATABASE_URL`), uji script restore `pg_dump`.
   - **Fase 2 (Stateless Multi-Pod & Proxy):** Aktifkan Redis (`REDIS_URL`), deploy multi-worker non-root container di balik Ingress (`--proxy-headers`, `PUBLIC_BASE_URL`, `APP_ROOT_PATH`), verifikasi `/livez`, `/readyz`, WebSocket lintas pod, dan rate-limit IP asli.
   - **Fase 3 (Storage & Backfill Biner):** Aktifkan S3/MinIO/NAS, jalankan skrip backfill satu arah (`dokumen.isi`, `presensi_media.isi`, `slideshow_media.isi`, `template_sertifikat_eksternal.isi_bytes`) dengan verifikasi checksum SHA-256, lalu aktifkan presigned download.
   - **Fase 4 (Async Worker, Cron & Corporate Mail):** Deploy worker terpisah + K8s `CronJob`, hubungkan MS Graph API / SMTP Relay, verifikasi idempotensi `uq_email_periode` & DLQ.
   - **Fase 5 (Corporate SSO, SIEM & Governance):** Aktifkan `AuthProvider` Entra ID/LDAP, petakan grup AD, hubungkan JSON log/metrics ke ELK/Prometheus/Sentry/SIEM, dan terapkan append-only audit policy.
5. **Blueprint Ekspansi Multi-Unit / Multi-Tenant (`Beyond Single TDC`)**
   - Daftar tabel target untuk kolom `id_unit`, refactor PK `kpi_snapshot(id_unit, bulan)`, isolasi `reservasi.settings`/`room`/`agenda`, strategi PostgreSQL Row-Level Security (RLS), serta daftar parameter branding/penandatangan yang dikendalikan per unit.
6. **Guardrail Perubahan untuk Engineer & AI Coding Agent (`Hard Invariants & Verification Checklist`)**
   - **Invarian Skema & Migrasi:** Dilarang menambah tabel/kolom/indeks via runtime DDL atau `__table__.create()`; seluruh perubahan skema wajib melalui migrasi Alembic yang memiliki `upgrade()`/`downgrade()` idempoten.
   - **Invarian Statelessness:** Dilarang menyimpan state sesi, cache lintas-request, koneksi WebSocket tanpa broker, atau file sementara/ekspor di memori maupun disk lokal worker.
   - **Invarian Storage & Queue:** Seluruh biner baru (PDF/media/backup) wajib melewati `DocumentStorageAdapter`; seluruh proses >2 detik (email, bulk import/ZIP, render PDF massal) wajib melewati `TaskQueueAdapter`.
   - **Invarian Kepatuhan & Keamanan:** Dilarang melakukan hard-delete pada entitas kepatuhan (`pegawai`, `sertifikasi`, `riwayat_sertifikasi`, `pelatihan`, `users`); seluruh secret DB wajib terenkripsi Fernet & teredaksi di ekspor/log; seluruh endpoint mutasi wajib audit `record_audit(..., request=request)`.
   - **Invarian Performa Query:** Seluruh endpoint list wajib memakai paginasi server-side dengan batas atas; dilarang `.all()` tanpa batas pada tabel transaksional, fungsi non-sargable pada kolom terindeks, atau relasi tanpa `joinedload`.
   - **Protokol Verifikasi Rilis:** Lulus CI dual-DB (`.github/workflows/ci.yml`), uji multi-worker (`uvicorn --workers 4` + Redis), uji `/readyz` HTTP 503 saat DB down, uji subpath proxy + intranet offline, serta drill restore `pg_dump` berkala.
