# Enterprise Scaling & Cutover Guide — Sistem Informasi TDC PT PLN Nusantara Power Services

> **Audiens:** Tim IT/Infrastruktur, DBA, Security Engineer PT PLN Nusantara Power Services, dan AI Coding Agent penerus.  
> **Basis Kode:** Finalisasi Pasca **Wave 1–12** (FastAPI + SQLAlchemy 2.x + Alembic `0005_wave11_presensi_sertifikat_analytics` + 6 Pluggable Enterprise Seam + Controlled DB Restore 8-Lapis + Studio Sertifikat 15 Layer TTD HD + Air-Gap Intranet Frontend + Non-Root Multi-Stage Docker).  
> **Prinsip Utama:** Aplikasi di-hardening dan dipisahkan melalui 6 *adapter seam* agar berjalan mulus di *free-tier* (Vercel/Neon/SQLite dev) saat handover, lalu dapat di-scale ke infrastruktur enterprise PLN (Kubernetes/Docker HA, Managed PostgreSQL 16 + PgBouncer, Managed Redis HA, MinIO/S3/NAS, RQ Worker, Exchange Online/MS Graph, Entra ID/LDAP SSO) **tanpa menulis ulang logika bisnis inti**.

**Konvensi Status dalam Dokumen Ini:**
- `[READY IN CODE]` — Sudah terimplementasi penuh dan teruji di codebase saat ini (tinggal aktifkan via env/dependensi/infra).
- `[STUB / TODO AT PLN]` — Interface ABC, *wiring hook*, atau *stub* sudah ada di kode, tetapi implementasi produksi penuh menunggu layanan/IAM/infrastruktur PLN.
- `[PROPOSED AT PLN]` — Belum ada di `config/settings.py` maupun kode runtime saat ini; spesifikasi target untuk ditambahkan pada fase cutover terkait.

---

## 1. Peta Codebase, Topologi Layanan & Boundary Keamanan

### 1.1 Peta Struktur Direktori & Titik Kritis Codebase

| Direktori / File | Peran Utama | Catatan Teknis Kritis |
|---|---|---|
| `main.py` | Entrypoint ASGI tunggal (`main.py:app`) | `lifespan` (`engine.dispose()`, `realtime_manager.shutdown()`), 20 router, `/livez`, `/readyz`, `/api/health`, `/api/ws-ticket`, `/ws`, `/api/jobs/{job_id}`, halaman HTML, security headers & CSP. |
| `config/` | Konfigurasi inti (`settings.py`, `database.py`, `observability.py`, `paths.py`, `timeutil.py`) | `settings.py` adalah SSOT 12-Factor; `database.py` menangani engine/pool, dialek PG/SQLite, & helper advisory lock; `observability.py` menangani JSON log, `X-Request-ID`, Sentry, & Prometheus `/metrics`. |
| `controllers/` | 11 controller Monitoring + 8 controller `controllers/reservasi/` | Tipis: validasi input Pydantic, RBAC dependency (`services/rbac_middleware.py`), delegasi ke `services/`, & audit trail atomik. |
| `services/` | Logika bisnis + 6 adapter seam + security helpers + `services/reservasi/` (8 modul termasuk `presensi_pdf_service.py`) | Memuat 6 seam (`state_backend.py`, `reservasi/realtime.py`, `storage_backend.py`, `task_queue_backend.py`, `email_service.py`, `ftp_catalog_service.py`), `restore_service.py` (8-lapis), `auth_service.py`, `rbac_middleware.py`, `audit_service.py`, `crypto_service.py`, `upload_security.py`, `export_security.py`. |
| `models/` | 12 modul ORM SQLAlchemy (`models/__init__.py`) | 28 tabel ORM aktif across 2 skema (`public` 18 tabel + `reservasi` 10 tabel). Kolom biner memakai `deferred(Column(LargeBinary, ...))`. |
| `migrations/versions/` | 5 revisi Alembic (`0001_baseline` s.d. `0005_wave11_presensi_sertifikat_analytics`) | Satu-satunya sumber DDL. Wajib tetap sinkron dengan `database_schema.sql`. |
| `views/` | 5 template HTML aktif (`index.html`, `verify_certificate.html`, `reservasi/index.html`, `reservasi/dashboard.html`, `reservasi/presensi.html`) | **Dua arsitektur UI berbeda** (lihat catatan di bawah). Placeholder `__BASE_PATH__` & `__ASSET_VERSION__` di-render sekali & di-cache oleh `main.py`. |
| `public/js/` & `public/css/` | Frontend ES Modules native untuk `/monitoring` (35 file JS di `core/`, `features/`, `ui/`, `utils/` + `main.js`, `verify_certificate.js`) | Zero bundler, zero inline event handler, CSP ketat tanpa `'unsafe-eval'` & tanpa `'unsafe-inline'` pada `script-src`. Mencakup `cert_layout_editor.js` & `cert_layout_math.js` (Studio 15 layer). |
| `frontend_tdc_public/` | Aset lokal air-gap untuk Portal Reservasi, Control Room, Presensi, & Copilot (`assets/vendor/`, `assets/js/`, `assets/css/`, `assets/fonts/`, `assets/images/`) | Memuat semua pustaka vendor lokal (`vue.min.js`, `vuetify.min.js`, `axios.min.js`, `Chart.min.js`, `xlsx.full.min.js`, `pdf.min.js`, `jspdf.umd.min.js`, `purify.min.js`, font `.woff2`). |
| `tests/` | 38 file pytest/integrasi, `tests/frontend/*.test.mjs` (4 suite / 15 tes `node:test`), `tests/e2e/smoke_playwright.py` (5 rute aktif, 171 cek) | Terisolasi oleh `tests/_isolated_env.py` & `_guard_test_database()` agar mustahil menyentuh `DATABASE_URL` produksi di `.env`. |
| `scripts/` & Root CLI | `verify_database.py`, `manage_users.py`, `db_cli.py`, `run_all_tests.py`, `scripts/restore_snapshot.py`, `scripts/migrate_tdc_sqlite_to_neon.py` | Utilitas operasional/DR & migrasi awal; `restore_snapshot.py` menangani pemulihan snapshot > 4 MB (hingga `256 MB` gzip) atau DB kosong (`--dry-run` 100% read-only); `migrate_tdc_sqlite_to_neon.py` mewajibkan `--sqlite-source` atau `SQLITE_MIGRATION_SOURCE`. |

> **Catatan Kritis — Dua Arsitektur UI yang Berdampingan:**
> 1. **UI Modern ES Modules (`/monitoring`, `/presensi/{token}`, `/verify/cert/{token}`):** `views/index.html` (1.431 baris) + `public/js/**/*.js`, `views/reservasi/presensi.html` (940 baris) + `assets/js/presensi.js`, `views/verify_certificate.html` (861 baris) + `public/js/verify_certificate.js`. Semua berjalan dengan CSP `script-src 'self'` (tanpa `'unsafe-inline'` dan tanpa `'unsafe-eval'`).
> 2. **UI Legacy Vue 2 Runtime-Compiler Monolith (`/` & `/dashboard`):** `views/reservasi/index.html` (11.572 baris) dan `views/reservasi/dashboard.html` (9.347 baris) memakai Vue 2 + Vuetify runtime template compiler secara in-file sehingga CSP rute tersebut masih mengizinkan `script-src 'self' 'unsafe-inline' 'unsafe-eval'` sementara hingga dimigrasi ke build Vite SPA (`ENT-24`). XSS ditutup berlapis melalui `nh3.clean` (server) + `purify.min.js` lokal (klien).

### 1.2 Topologi 20 Router FastAPI & Middleware Stack (`main.py`)

Urutan pemrosesan ASGI dari luar ke dalam (`main.py`): `RequestIdMiddleware` (`X-Request-ID` via `contextvars`) → `security_headers` (HSTS, COOP/CORP, CSP per rute, `Cache-Control`) → `_SubpathRootMiddleware` (strip `APP_ROOT_PATH`, rewrite transparan `/api/v1/*` → `/api/*`) → `_ConditionalProxyHeadersMiddleware` (`ProxyHeadersMiddleware` aktif hanya jika `TRUST_PROXY_HEADERS=1` + `FORWARDED_ALLOW_IPS`) → `CORSMiddleware` → `GZipMiddleware`.

| # | Router (`main.py`) | Modul Sumber | Domain & Boundary Akses |
|---|---|---|---|
| 1 | `auth_router` | `controllers/auth_controller.py` | Login Monitoring (`/api/auth/login`), logout `POST`-only + JTI revoke, session, change-password, registered-accounts (terkunci di strict env) |
| 2 | `tdc_auth_router` | `controllers/auth_controller.py` | Auth Portal Reservasi (`/auth/login`, `/auth/logout`, `/auth/session`, `/auth/register` terkunci di strict env) |
| 3 | `sertifikasi_router` | `controllers/sertifikasi_controller.py` | CRUD Sertifikasi/Pelatihan, perpanjangan ACID, upload/download PDF, ZIP massal, Bulk Audit WA/FTP, FTP Catalog Search, Jadwal Mingguan, Dashboard KPI |
| 4 | `email_router` | `controllers/email_controller.py` | Reminder plan, trigger-scan, `GET /api/notifications/email/cron-daily` (`CRON_SECRET`), log notifikasi email |
| 5 | `master_router` | `controllers/master_controller.py` | Master Kode Jabatan, Master Jenis Sertifikasi (`0/3/5` thn), Data Pegawai (soft-delete/restore), Sync Ellipse Excel & Live Sheet |
| 6 | `bulk_import_router` | `controllers/bulk_import_controller.py` | Template Excel 10 kolom, Bulk Import dry-run/commit, upload PDF berdasarkan nama berkas, ekspor massal `write_only` |
| 7 | `db_viewer_router` | `controllers/db_viewer_controller.py` | Explorer DB read-only **khusus dev** (`ENABLE_DB_VIEWER=1`, selalu diblokir di `is_strict_env()`) |
| 8 | `user_router` | `controllers/user_controller.py` | Manajemen akun & role Monitoring (Admin-only, soft-delete `deleted_at`) |
| 9 | `audit_router` | `controllers/audit_controller.py` | Jejak audit terindeks `/api/audit-log*` (`AuditLog.modul`, `request_id`, `changes_json`) |
| 10 | `admin_router` | `controllers/admin_controller.py` | Reset zona uji (`/api/admin/reset-data`, `/api/admin/restore-baseline`), backup snapshot & **Controlled DB Restore 8-lapis** Monitoring (`/api/admin/backups/restore/preview`, `/execute`, Admin-only) |
| 11 | `sertifikat_eksternal_router` | `controllers/sertifikat_eksternal_controller.py` | Sertifikat Non-NID satuan/massal, **Template `.xlsx` 2-sheet & Custom Mapper**, **Studio Layout 15 Layer + TTD Digital HD `<= 45 KB` (`ETag 304`)**, & **verifikasi publik `/verify/cert/{token}` 1-kolom fokus privasi** |
| 12 | `tdc_room_router` | `controllers/reservasi/room_controller.py` | Katalog & CRUD ruangan TDC + audit |
| 13 | `tdc_agenda_router` | `controllers/reservasi/agenda_controller.py` | Booking + `kategori_pemohon`, approval, matriks publik (tanpa PII/token), track (exact `agenda_kode`), **Mode Layar TV non-PII `/api/reservasi/signage/today`**, & **ekspor Excel 3-sheet bernama dinamis (`/api/reservasi/rooms/export-excel`)** |
| 14 | `tdc_presensi_router` | `controllers/reservasi/presensi_controller.py` | Presensi QR publik (`/presensi/{token}`, `/api/presensi/*`, **split field Internal/Eksternal, kamera selfie & Signature Pad `ttd`, resolusi URL lokal dev/test + lock prod `F-47`**), **cetak PDF Daftar Hadir resmi (`export-pdf`)**, ZIP baru (`Daftar_Hadir_*.pdf`, `foto kehadiran/`, `tanda tangan/`), & retensi purge foto |
| 15 | `tdc_dashboard_router` | `controllers/reservasi/dashboard_controller.py` | Control Room `/api/dashboard`, `/api/dashboard/analytics` (**analitik 7 hari, 15 slot jam, batch `PresensiPeserta` 0 N+1**, kapasitas aktual), KPI reservasi |
| 16 | `tdc_slideshow_router` | `controllers/reservasi/slideshow_controller.py` | Slideshow portal publik, upload gambar via `DocumentStorageAdapter` + Pillow `verify()` + orphan cleanup |
| 17 | `tdc_setting_router` | `controllers/reservasi/setting_controller.py` | Allowlisted settings (**CMS Kontak `01–04`**), CMS pages (`nh3.clean`), contact form rate-limited, SMTP/Google OAuth & test-email |
| 18 | `tdc_user_router` | `controllers/reservasi/tdc_user_controller.py` | Manajemen user & hak akses portal reservasi (`PortalUserAccess`, single outerjoin) |
| 19 | `tdc_backup_router` | `controllers/reservasi/backup_controller.py` | Backup streaming `POST`-only (`POST /api/backup/run`, `POST /backup/download`, `POST /api/backup/create`) tanpa `/tmp`, & **Controlled DB Restore 8-lapis Reservasi (`/api/backup/restore/preview`, `/execute`)** |
| 20 | `ai_copilot_router` | `controllers/ai_copilot_controller.py` | TDC Copilot multi-provider (Gemini/Omniroute, **Global Admin AI Key `BYOK → DB Fernet → Env` + auto-deteksi `AIza` + `clear_ai_api_key`**), 4-tier RBAC (`20` tools), HitL konfirmasi terikat `StateBackend` + `CircuitBreaker` |

### 1.3 Boundary 2 Skema Database (`Alembic 0005_wave11_presensi_sertifikat_analytics`)

Total **28 tabel ORM aktif** (+ 3 tabel legacy base64 `dokumen_sertifikasi`, `dokumen_pelatihan`, `dokumen_riwayat` + `alembic_version` = **32 tabel**), seluruhnya dikelola 100% melalui Alembic (nol DDL runtime saat startup):
- **Skema `public` (18 tabel ORM):** `kode_jabatan`, `master_jenis_sertifikasi`, `pegawai`, `users`, `sertifikasi`, `riwayat_sertifikasi`, `pelatihan`, `dokumen`, `log_notifikasi_email` (partial unique index `uq_email_periode`), `audit_log`, `login_attempt`, `kpi_snapshot`, `ellipse_sync_config`, `jadwal_pelatihan_mingguan`, `template_sertifikat_eksternal` (diperluas `0005` dengan `id_dokumen_ttd`), `sertifikat_eksternal`, `sys_security_state`, `sys_rate_limit`.
- **Skema `reservasi` (10 tabel ORM):** `reservasi.room`, `reservasi.agenda` (FK `room_id -> room.room_id`, `UNIQUE agenda_kode`, `UNIQUE id_jadwal_pelatihan`, diperluas `0005` dengan `kategori_pemohon` & `agenda_pic_instansi`), `reservasi.presensi_peserta` (diperluas `0005` dengan split field Internal/Eksternal & metadata TTD), `reservasi.presensi_media` (`0005`: composite unique `(presensi_id, jenis_media)` untuk `foto`/`ttd`), `reservasi.slideshow`, `reservasi.slideshow_media`, `reservasi.pages`, `reservasi.settings` (`UNIQUE setting_variable`), `reservasi.portal_user_access`, `reservasi.email_log_reservasi`.
- **Parity SQLite Dev/Test:** `config/database.py` menyetel `engine.execution_options(schema_translate_map={"reservasi": None})` dan PRAGMA `foreign_keys=ON`, `journal_mode=WAL`, `busy_timeout=5000`, `synchronous=NORMAL`; pada PostgreSQL menyetel session timezone `UTC`.

### 1.4 Dev Flags Wajib Mati di Produksi & Security Boundaries

| Flag / Boundary | Nilai Wajib `staging`/`production` | Perilaku Aktual di Kode |
|---|---|---|
| `ENABLE_DB_VIEWER` | **`0`** | `[READY IN CODE]` `config/settings.py:enable_db_viewer` & `controllers/db_viewer_controller.py` memaksa `False` saat `is_strict_env()`. |
| `ALLOW_PUBLIC_REGISTRATION` | **`0`** | `[READY IN CODE]` `config/settings.py:allow_public_registration` memaksa `False` saat `is_strict_env()`. |
| `ALLOW_PUBLIC_ACCOUNT_DIRECTORY` | **`0`** | `[READY IN CODE]` `config/settings.py:allow_public_account_directory` memaksa `False` saat `is_strict_env()`. |
| `ALLOW_SQLITE_DEV` | **`0`** | `[READY IN CODE]` `config/settings.py:allow_sqlite_dev` memaksa `False` & `validate_startup_settings()` menolak SQLite (fail-fast). |
| `AUTO_MIGRATE_ON_STARTUP` | **`0`** | `[READY IN CODE]` Default `False` saat `is_strict_env()`; jalankan `alembic upgrade head` via CI/CD Job terpisah. |
| `SEED_DEMO_DATA` | **`0`** | `[READY IN CODE]` `config/database.py:_seed_allowed()` selalu mengembalikan `False` saat `is_strict_env()`. |
| `ALLOW_WEB_DB_RESTORE` | **`0`** | `[READY IN CODE]` `config/settings.py:allow_web_db_restore` & `services/restore_service.py` default `False` di `staging`/`production` (`True` di dev/test). Gunakan CLI `scripts/restore_snapshot.py` untuk pemulihan DR arsip besar / DB kosong. |
| `ALLOW_DATA_RESET` | **`0` (eksplisit!)** | **Perhatian:** `services/reset_service.py:reset_status()` tidak mengecek `is_strict_env()` — reset aktif jika `ALLOW_DATA_RESET=1` **atau** jika `ALLOW_DATA_RESET` kosong **dan** `EMAIL_RECIPIENT_ALLOWLIST` terisi. Wajib set `ALLOW_DATA_RESET=0` di `staging` (yang mengisi allowlist) & `production`; tambahkan guard `is_strict_env()` saat hardening PLN (`[STUB / TODO AT PLN]`). |
| **Presensi QR Publik** | Bebas `get_tdc_user_optional` | `[READY IN CODE]` `/presensi/{token}` & `/api/presensi/*` tidak memakai `get_tdc_user_optional` agar peserta pada perangkat berkuki admin tidak terkena 403 CSRF. |
| **Air-Gap Intranet Assets** | 0 CDN publik di `views/` | `[READY IN CODE]` Seluruh font `.woff2` & pustaka JS/CSS berada lokal di `frontend_tdc_public/assets/vendor/` & `assets/js/` (`rg "https?://(cdn\|fonts\|cdnjs\|unpkg)" views/` = `0`). |

---

## 2. Matriks Lengkap 12-Factor Env & Secrets

Pada `APP_ENV=staging|production`, `config/settings.py:validate_startup_settings()` melakukan **fail-fast** saat startup jika `JWT_SECRET_KEY` (<32 karakter), `APP_ENCRYPTION_KEY`, `CRON_SECRET`, atau `DATABASE_URL` non-SQLite tidak valid.

### 2.1 Tabel Master Variabel Lingkungan

| Kelompok | Variabel Lingkungan | Status & Sumber Pembacaan | Default Dev / Test | Staging / Production PLN | K8s / Vault |
|---|---|---|---|---|---|
| **Core** | `APP_ENV` | `[READY IN CODE]` `config/settings.py` | `development` / `test` | `staging` / `production` (wajib) | ConfigMap |
| | `APP_ROOT_PATH` | `[READY IN CODE]` `config/settings.py` | `""` | `""` (subdomain mandiri `tdc.pln-npservices.com`) atau `/tdc` jika subpath | ConfigMap |
| | `PUBLIC_BASE_URL` *(alias `APP_BASE_URL`)* | `[READY IN CODE]` `config/settings.py` | `http://127.0.0.1:8000` | `https://tdc.pln-npservices.com` | ConfigMap |
| | `PORT` / `WEB_CONCURRENCY` | `[READY IN CODE]` `Dockerfile` / `Procfile` / `render.yaml` | `8000` / `2` | `8000` / `2–4` (lihat §4) | Deployment |
| **Secrets** | `JWT_SECRET_KEY` | `[READY IN CODE]` `config/settings.py` (fail-fast) | Ephemeral dev | Acak CSPRNG `>= 32` karakter | **Secret / Vault** |
| | `APP_ENCRYPTION_KEY` | `[READY IN CODE]` `config/settings.py` (fail-fast) | Ephemeral dev | Kunci Fernet 32-byte URL-safe base64 | **Secret / Vault** |
| | `CRON_SECRET` | `[READY IN CODE]` `config/settings.py` (fail-fast) | Test-only | Token Bearer acak untuk K8s CronJob | **Secret / Vault** |
| **Auth** | `JWT_EXPIRE_HOURS` | `[READY IN CODE]` `config/settings.py` | `8` | `4–8` jam kerja | ConfigMap |
| | `ALLOW_PUBLIC_REGISTRATION` / `_ACCOUNT_DIRECTORY` | `[READY IN CODE]` `config/settings.py` | `0` / `0` | `0` / `0` (dikunci di strict env) | ConfigMap |
| | `SSO_GROUP_ROLE_MAP` | `[STUB / TODO AT PLN]` dibaca `config/settings.py`, konsumen `ENT-08` belum ada | `{}` | JSON mapping grup AD/Entra ID → role | ConfigMap |
| | `LOGIN_MAX_FAILS_PER_NID` / `_IP` / `LOGIN_WINDOW_MINUTES` | `[READY IN CODE]` `config/settings.py` | `5` / `20` / `15` | `5` / `20` / `15` | ConfigMap |
| | `ACCOUNT_CACHE_SECONDS` | `[READY IN CODE]` `config/settings.py` | `20.0` | `15.0–20.0` (delegasi Redis bila aktif) | ConfigMap |
| **Proxy & Gates** | `ENABLE_DB_VIEWER` / `ALLOW_DATA_RESET` / `SEED_DEMO_DATA` / `ALLOW_WEB_DB_RESTORE` | `[READY IN CODE]` `config/settings.py` | `0` / `""` / `""` / `1` | **`0` / `0` / `0` / `0`** (eksplisit) | ConfigMap |
| | `ALLOWED_ORIGINS` | `[READY IN CODE]` `config/settings.py` | Localhost | Origin HTTPS eksplisit dipisah koma | ConfigMap |
| | `TRUST_PROXY_HEADERS` / `FORWARDED_ALLOW_IPS` | `[READY IN CODE]` `config/settings.py` | `0` / `127.0.0.1` | `1` / CIDR subnet Ingress/LB PLN | ConfigMap |
| **Database** | `DATABASE_URL` | `[READY IN CODE]` `config/settings.py` (fail-fast) | SQLite dev | `postgresql://tdc_app:...@pgbouncer:6432/tdc_prod?sslmode=require` | **Secret / Vault** |
| | `AUTO_MIGRATE_ON_STARTUP` / `ALLOW_SQLITE_DEV` | `[READY IN CODE]` `config/settings.py` | `1` / `1` | `0` / `0` | ConfigMap |
| | `DB_POOL_SIZE` / `DB_MAX_OVERFLOW` | `[READY IN CODE]` `config/settings.py` | `5` / `8` | Sesuai rumus §4 (atau `NullPool` + PgBouncer) | ConfigMap |
| | `DB_CONNECT_TIMEOUT` / `DB_FORCE_IPV4` | `[READY IN CODE]` `config/settings.py` | `15` / `1` | `10–15` / `1` (atau `0` jika IPv6 internal) | ConfigMap |
| | `READ_DATABASE_URL` / `DB_POOL_CLASS` / `DB_STATEMENT_TIMEOUT_MS` | `[PROPOSED AT PLN]` belum di `config/settings.py` | — | Read-Replica URL / `null` / `15000` (Fase 1 / `ENT-17`) | Secret / ConfigMap |
| **Adapters** | `REDIS_URL` | `[READY IN CODE]` `config/settings.py` | `""` | `rediss://:pass@redis-ha.pln.internal:6379/0` | **Secret / Vault** |
| | `STORAGE_BACKEND` | `[READY IN CODE]` `config/settings.py` | `database` | `s3` (MinIO/S3/R2) atau `local_fs` (NAS) | ConfigMap |
| | `S3_BUCKET` / `S3_ENDPOINT_URL` / `S3_REGION` | `[READY IN CODE]` `config/settings.py` | `""` / `None` / `ap-southeast-1` | Bucket privat + endpoint MinIO/S3 internal | ConfigMap |
| | `AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY` | `[READY IN CODE]` dibaca langsung oleh `boto3` SDK | `""` | Kredensial S3/MinIO atau IRSA/Workload Identity | **Secret / Vault** |
| | `STORAGE_NAS_DIR` *(alias `STORAGE_LOCAL_DIR`)* | `[READY IN CODE]` `config/settings.py` | `""` | Mount PVC/NFS/Synology (mis. `/mnt/tdc-nas/docs`) | ConfigMap |
| | `TASK_QUEUE_BACKEND` | `[READY IN CODE]` `config/settings.py` | `inline` | `rq` (dengan `REDIS_URL` + pod worker RQ) | ConfigMap |
| | `EMAIL_TRANSPORT_MODE` | `[READY IN CODE]` `config/settings.py` | `smtp` | `smtp` (Corporate Relay) atau `ms_graph` | ConfigMap |
| | `MS_GRAPH_TENANT_ID` / `_CLIENT_ID` / `_CLIENT_SECRET` / `MS_GRAPH_SENDER` | `[STUB / TODO AT PLN]` dibaca `os.getenv` di `services/email_service.py` | `""` | Kredensial App Registration Exchange Online (`ENT-14`) | **Secret / Vault** |
| | `FTP_CATALOG_PATH` / `MONITORING_BACKUP_DIR` | `[READY IN CODE]` `config/settings.py` | Root JSON / `""` | PVC read-only hasil sync Synology / `""` | ConfigMap |
| **Email & OAuth** | `SMTP_HOST` / `SMTP_PORT` / `SMTP_USE_TLS` / `SMTP_USE_SSL` / `SMTP_MOCK` | `[READY IN CODE]` `config/settings.py` | `""` / `587` / `true` / `false` / `false` | Host relay internal PLN + TLS, `SMTP_MOCK=false` | ConfigMap |
| | `SMTP_USER` / `SMTP_PASSWORD` | `[READY IN CODE]` `config/settings.py` | `""` | Kredensial relay (atau kosong bila IP-allowlisted) | **Secret / Vault** |
| | `SMTP_ALLOWED_RELAY_HOSTS` | `[READY IN CODE]` `config/settings.py` | `""` | Allowlist host relay internal PLN (anti-SSRF) | ConfigMap |
| | `SMTP_FROM_EMAIL` / `SMTP_FROM_NAME` / `CC_TIM_PERENCANAAN_TDC` | `[READY IN CODE]` `config/settings.py` | Default TDC | Alamat resmi korporat PLN NPS | ConfigMap |
| | `EMAIL_RECIPIENT_ALLOWLIST` / `EMAIL_OUTBOX_DIR` | `[READY IN CODE]` `settings.py` / `services/email_service.py` | `""` / `storage/email_outbox` | Staging: email uji IT; Prod: **`""`** | ConfigMap |
| | `EMAIL_MAX_PER_RUN` / `EMAIL_TIME_BUDGET_SECONDS` / `EMAIL_EXPIRED_MAX_DAYS` | `[READY IN CODE]` `config/settings.py` | `40` / `45` / `90` | Sesuai kuota relay (mis. `200` / `120` / `90`) | ConfigMap |
| | `GOOGLE_OAUTH_CLIENT_ID` / `_SECRET` / `_REDIRECT_URI` | `[READY IN CODE]` `config/settings.py` | `""` | Kosongkan bila memakai MS Graph / Relay PLN | **Secret / Vault** |
| | `PRESENSI_PHOTO_RETENTION_DAYS` | `[READY IN CODE]` `config/settings.py` | `30` | `30–90` hari sesuai kebijakan privasi PLN | ConfigMap |
| **AI Copilot** | `AI_PROVIDER` / `GEMINI_MODEL_DEFAULT` / `OMNIROUTE_MODEL` | `[READY IN CODE]` `config/settings.py` | `gemini` / `gemini-3.5-flash-lite` / `Agent` | `gemini` / gateway AI internal PLN | ConfigMap |
| | `GEMINI_API_KEY` *(alias `GOOGLE_API_KEY`)* / `OMNIROUTE_API_KEY` | `[READY IN CODE]` `config/settings.py` | `""` | Opsional; tanpa key Copilot nonaktif aman | **Secret / Vault** |
| | `OMNIROUTE_BASE_URL` / `OMNIROUTE_ALLOWED_HOSTS` | `[READY IN CODE]` `config/settings.py` | `""` / `127.0.0.1,localhost` | Wajib allowlist eksplisit di strict env (fail-closed) | ConfigMap |
| **Observability** | `LOG_LEVEL` / `SENTRY_TRACES_SAMPLE_RATE` | `[READY IN CODE]` `os.getenv` di `config/observability.py` | `INFO` / `0.1` | `INFO` / `0.05–0.2` | ConfigMap |
| | `SENTRY_DSN` / `ENABLE_PROMETHEUS_METRICS` | `[READY IN CODE]` `config/settings.py` | `""` / `0` | DSN Sentry internal / `1` (scrape internal-only) | Secret / ConfigMap |
| | `PDF_TARGET_BYTES` / `NEON_STORAGE_QUOTA_BYTES` | `[READY IN CODE]` `config/settings.py` | `512000` / `1073741824` | `512000` / kuota storage yang dipantau | ConfigMap |
| **Branding & Test** | `CORP_SIGNER_NAME` / `_TITLE` / `CORP_CITY` / `_EMAIL_DOMAIN` / `_TDC_EMAIL_DOMAIN` | `[READY IN CODE]` `config/settings.py` | Default TDC Surabaya | Identitas penandatangan & domain resmi PLN NPS | ConfigMap |
| | `TEST_DATABASE_URL` / `SQLITE_MIGRATION_SOURCE` | `[READY IN CODE]` `run_all_tests.py` / `settings.py` | `""` / `""` | Khusus CI/CD & migrasi awal (tidak untuk pod prod) | CI Secret |

### 2.2 Rotasi Kredensial & Pemisahan Role DB Pasca-Handover (`F-39`)

1. **Rotasi Secret Baru:** Generate `JWT_SECRET_KEY` (`python -c "import secrets; print(secrets.token_urlsafe(48))"`), `APP_ENCRYPTION_KEY` (`python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`), dan `CRON_SECRET` baru di Vault/K8s Secret. Bila memigrasikan baris terenkripsi Fernet di `reservasi.settings`, dekripsi dengan kunci lama lalu enkripsi ulang dengan `encrypt_secret()` memakai kunci baru sebelum memensiunkan kunci lama.
2. **Pemisahan Role PostgreSQL:** Role `tdc_migrator` (`CREATE`/`ALTER` untuk `alembic upgrade head` di CI/CD) terpisah dari role `tdc_app` (`SELECT, INSERT, UPDATE, DELETE` pada skema `public` & `reservasi`).
3. **Akun Admin Awal:** Semua 8 password plaintext demo sudah dihapus dari `scripts/migrate_tdc_sqlite_to_neon.py`. Catatan: `manage_users.py` memblokir perintah mutasi saat `is_strict_env()` (`staging`/`production`); buat akun Admin PLN sebelum beralih ke mode strict (atau via konsol Admin web), lalu wajibkan ganti password pada login pertama (atau langsung serahkan ke SSO `ENT-08`).

---

## 3. Kontrak Interface 6 Adapter Seam + `AuthProvider` (`ENT-08`)

Pasang dependensi enterprise saat membangun image produksi PLN (`requirements-enterprise.txt` berisi `redis==8.1.0`, `rq==3.0.0`, `boto3==1.44.9`, `gunicorn==27.0.1`, `sentry-sdk[fastapi]==2.75.0`, `prometheus-fastapi-instrumentator==8.1.0`):
```bash
pip install --no-cache-dir -r requirements.txt -r requirements-enterprise.txt
```

### 3.1 Ringkasan Kontrak & Call-Site Eksak (Referensi AI Coding Agent PLN)

| # | Seam / ABC | File | Status Default → Target PLN | Factory / Setter Wiring | Env Pemicu |
|---|---|---|---|---|---|
| 1 | `StateBackend` | `services/state_backend.py` | `[READY IN CODE]` DB → `[READY IN CODE]` Redis (`[STUB / TODO AT PLN]` strict fail-fast) | `get_state_backend()` | `REDIS_URL` |
| 2 | `RealtimeBroker` | `services/reservasi/realtime.py` | `[READY IN CODE]` InMemory → `[READY IN CODE]` Redis Pub/Sub | `create_realtime_broker()`, `realtime_manager.set_broker()` | `REDIS_URL` |
| 3 | `DocumentStorageAdapter` | `services/storage_backend.py` | `[READY IN CODE]` DB BYTEA → `[READY IN CODE]` S3 / NAS | `get_storage_backend()`, `get_storage_backend_for_name()`, `reset_storage_backend()` | `STORAGE_BACKEND`, `S3_*`, `STORAGE_NAS_DIR` |
| 4 | `TaskQueueAdapter` | `services/task_queue_backend.py` | `[READY IN CODE]` Inline → `[READY IN CODE]` RQ (`[STUB / TODO AT PLN]` retry/DLQ) | `get_task_queue_backend()`, `reset_task_queue_backend()`, `get_job_status()` | `TASK_QUEUE_BACKEND`, `REDIS_URL` |
| 5 | `EmailTransportAdapter` | `services/email_service.py` | `[READY IN CODE]` SMTP/OAuth → `[STUB / TODO AT PLN]` MS Graph | `get_email_transport_adapter()` | `EMAIL_TRANSPORT_MODE`, `SMTP_*`, `MS_GRAPH_*` |
| 6 | `FtpCatalogRepository` | `services/ftp_catalog_service.py` | `[READY IN CODE]` In-Process → `[STUB / TODO AT PLN]` `pg_trgm` / OpenSearch | `get_ftp_catalog_repository()`, `set_ftp_catalog_repository()` | `FTP_CATALOG_PATH` |
| 7 | `AuthProvider` (`ENT-08`) | `services/auth_provider.py` *(baru)* | `[PROPOSED AT PLN]` Local → OIDC Entra ID / Keycloak / LDAPS | `get_auth_provider()` *(target)* | `SSO_GROUP_ROLE_MAP` (+ OIDC/LDAP env) |

#### 1. `StateBackend` — `services/state_backend.py` (`ENT-02`, `ENT-12`, `ENT-28`)
- **Status:** `DatabaseStateBackend` `[READY IN CODE]` | `RedisStateBackend` `[READY IN CODE]` | Fail-fast strict mode tanpa silent fallback ke DB `[STUB / TODO AT PLN]`
- **ABC & Method Wajib:** `class StateBackend(ABC)` — `get_json(key) -> Optional[Dict]`, `set_json(key, value, ttl_seconds) -> None`, `pop_json(key) -> Optional[Dict]`, `delete(key) -> None`, `delete_prefix(prefix) -> None`, `check_and_increment_rate_limit(bucket_key, limit, window_seconds) -> Tuple[bool, int, int]`, `get_rate_limit_count(bucket_key) -> int`; opsional: `acquire_lock(lock_key, ttl_seconds=300) -> Optional[str]`, `release_lock(lock_key, token) -> None`.
- **Factory / Wiring:** `get_state_backend()` otomatis memilih `RedisStateBackend(settings.redis_url)` (Lua script atomik `_REDIS_RATE_LIMIT_LUA`, `_REDIS_GETDEL_LUA`, `_REDIS_UNLOCK_LUA`) saat `REDIS_URL` terisi, selain itu `DatabaseStateBackend` (`sys_security_state` + `sys_rate_limit` + L1 cache tanpa negative-cache untuk `revoked_jti:`).
- **Call-Site Utama:** `main.py` (`ws_ticket:`, `oauth_popup:`, `rl:pub_verify:`), `services/auth_service.py` (`revoked_jti:`), `services/rbac_middleware.py` (`auth_live:`), `services/task_queue_backend.py` (`task_job:`), `services/ttl_cache.py`, `services/ai_copilot_service.py`, `services/ai_tools_registry.py`, `services/reservasi/google_oauth_email.py`, `services/reservasi/presensi_service.py`, `controllers/auth_controller.py`, `controllers/ai_copilot_controller.py`, `controllers/sertifikat_eksternal_controller.py`, `controllers/reservasi/{agenda,backup,presensi,setting}_controller.py`.
- **Catatan PLN:** Saat `REDIS_URL` aktif di produksi, ubah blok `except` di `get_state_backend()` agar *fail-fast* pada `is_strict_env()` (jangan silent fallback ke DB agar revokasi JTI tetap konsisten lintas pod).

#### 2. `RealtimeBroker` — `services/reservasi/realtime.py` (`ENT-01`)
- **Status:** `InMemoryBroker` `[READY IN CODE]` | `RedisPubSubBroker` `[READY IN CODE]`
- **ABC & Method Wajib:** `class RealtimeBroker(ABC)` — `async publish(event_type, data, local_deliver) -> None`; opsional: `start_listener(loop, local_deliver) -> None`, `async stop() -> None`.
- **Factory / Wiring:** `create_realtime_broker()` otomatis mengaktifkan `RedisPubSubBroker(settings.redis_url, channel="tdc:realtime:events")` saat `REDIS_URL` diset; injeksi manual via `realtime_manager.set_broker(broker)`; `main.py:lifespan` memanggil `realtime_manager.set_loop(...)` dan `await realtime_manager.shutdown()`.
- **Call-Site Utama:** `main.py` (`/ws`), `services/ai_tools_registry.py`, `controllers/ai_copilot_controller.py`, `controllers/reservasi/{agenda,backup,presensi,room,setting,slideshow,tdc_user}_controller.py` (memanggil `broadcast_event(...)` / `realtime_manager`).

#### 3. `DocumentStorageAdapter` — `services/storage_backend.py` (`ENT-03`, `ENT-04`)
- **Status:** `DatabaseByteaStorageAdapter` `[READY IN CODE]` | `LocalFilesystemStorageAdapter` `[READY IN CODE]` | `S3CompatibleStorageAdapter` `[READY IN CODE]`
- **ABC & Method Wajib:** `class DocumentStorageAdapter(ABC)` — `put_bytes(object_key, content, content_type="application/pdf") -> str`, `get_bytes(object_key) -> Optional[bytes]`, `delete(object_key) -> None`; opsional: `get_presigned_url(object_key, expires_in=300) -> Optional[str]` (30–900s, AES256 SSE di S3).
- **Factory / Wiring:** `get_storage_backend()` membaca `(STORAGE_BACKEND, STORAGE_NAS_DIR, S3_BUCKET, S3_ENDPOINT_URL, S3_REGION)`, `get_storage_backend_for_name(backend_name)` untuk pembacaan hybrid (data lama di DB + data baru di S3/NAS), `reset_storage_backend()` untuk reset singleton.
- **Call-Site Utama:** `services/dokumen_service.py` (`public.dokumen`), `services/sertifikat_eksternal_service.py` (`public.template_sertifikat_eksternal`), `services/reservasi/presensi_service.py` (`reservasi.presensi_media`), `services/reservasi/media_helper.py` (`reservasi.slideshow_media`), `controllers/reservasi/backup_controller.py`, `main.py` (`_check_storage_readiness`, `/images/{carousels,rooms}/{filename}`).

#### 4. `TaskQueueAdapter` & `CircuitBreaker` — `services/task_queue_backend.py` (`ENT-05`, `ENT-13`, `ENT-27`)
- **Status:** `InlineBackgroundTaskAdapter` `[READY IN CODE]` | `RedisWorkerQueueAdapter` (RQ) `[READY IN CODE]` | `CircuitBreaker` `[READY IN CODE]` | Policy retry eksponensial & DLQ RQ `[STUB / TODO AT PLN]`
- **ABC & Method Wajib:** `class TaskQueueAdapter(ABC)` — `enqueue(func, *args, background_tasks=None, task_name=None, owner_user_id=None, **kwargs) -> str`; tersedia bawaan `run_tracked(...) -> Tuple[str, Any]` dan runner picklable `_execute_tracked_job(...)` yang mencatat status ke `StateBackend` (`task_job:{job_id}`, TTL 24 jam).
- **Factory / Wiring:** `get_task_queue_backend()` mengaktifkan `RedisWorkerQueueAdapter(redis_url, queue_name="tdc_default")` saat `TASK_QUEUE_BACKEND in ("rq", "redis")` & `REDIS_URL` terisi; status dibaca via `get_job_status(job_id)` dan endpoint `GET /api/jobs/{job_id}`; `reset_task_queue_backend()` untuk reset singleton.
- **Call-Site Utama:** `main.py` (`/api/jobs/{job_id}`), `controllers/admin_controller.py`, `controllers/bulk_import_controller.py`, `controllers/email_controller.py`, `controllers/sertifikasi_controller.py`, `controllers/sertifikat_eksternal_controller.py`, `controllers/reservasi/{agenda,backup,setting}_controller.py`, serta `CircuitBreaker` pada `services/ai_copilot_service.py` & `services/ai_tools_registry.py`.

#### 5. `EmailTransportAdapter` — `services/email_service.py` (`ENT-14`)
- **Status:** `SmtpEmailTransportAdapter` `[READY IN CODE]` | `GoogleOAuthEmailTransportAdapter` `[READY IN CODE]` | `MsGraphEmailTransportAdapter` `[STUB / TODO AT PLN]`
- **ABC & Method Wajib:** `class EmailTransportAdapter(ABC)` — `send_message(msg: Message, recipients: List[str], *, cfg: Optional[Dict[str, Any]] = None) -> Tuple[bool, str]`.
- **Factory / Wiring:** `get_email_transport_adapter(mode=None, *, allow_db=None, db_settings=None)` memilih `google_oauth` → `ms_graph` (`EMAIL_TRANSPORT_MODE=ms_graph`) → `smtp`.
- **Call-Site Utama:** `services/email_service.py` (pengingat H-60/H-30/H-7/EXPIRED & cron idempoten) dan `services/reservasi/email_service.py` (notifikasi booking/approval/test-email + SSRF guard `validate_smtp_target()` dengan `SMTP_ALLOWED_RELAY_HOSTS`).
- **Catatan PLN:** `MsGraphEmailTransportAdapter` saat ini baru memvalidasi env `MS_GRAPH_TENANT_ID`, `MS_GRAPH_CLIENT_ID`, `MS_GRAPH_CLIENT_SECRET`, `MS_GRAPH_SENDER` dan mengembalikan stub error di non-test. Lengkapi dengan client-credentials token OAuth2 (`msal`/HTTP POST ke Entra ID) + `POST https://graph.microsoft.com/v1.0/users/{MS_GRAPH_SENDER}/sendMail` (timeout 15s), atau gunakan `SmtpEmailTransportAdapter` ke Corporate SMTP Relay PLN.

#### 6. `FtpCatalogRepository` — `services/ftp_catalog_service.py` (`ENT-29`)
- **Status:** `FtpCatalogRepository` ABC & `InProcessFtpCatalogRepository` `[READY IN CODE]` | `PostgresTrgmFtpCatalogRepository` / `OpenSearchFtpCatalogRepository` `[STUB / TODO AT PLN]`
- **ABC & Method Wajib:** `class FtpCatalogRepository(ABC)` — `get_summary() -> Dict[str, Any]` dan `search(q=None, nid=None, year=None, category=None, limit=50) -> Dict[str, Any]`.
- **Factory / Wiring:** `get_ftp_catalog_repository()` mengembalikan `InProcessFtpCatalogRepository` default; injeksikan backend baru saat startup (`main.py:lifespan`) melalui `set_ftp_catalog_repository(repo)`. Helper publik: `get_ftp_catalog_summary()`, `search_ftp_catalog(...)`.
- **Call-Site Utama:** `controllers/sertifikasi_controller.py`, `services/bulk_audit_service.py`.

#### 7. `AuthProvider` — `services/auth_provider.py` (`ENT-08`, Target Baru)
- **Status:** `[PROPOSED AT PLN]` (file belum ada; `SSO_GROUP_ROLE_MAP` sudah dibaca di `config/settings.py`, autentikasi saat ini langsung di `services/auth_service.py` & `controllers/auth_controller.py`).
- **Kontrak Target:** `class AuthProvider(ABC)` — `authenticate(identifier: str, secret: str) -> Optional[Dict[str, Any]]`, `exchange_oidc_callback(code: str, state: str, nonce: str) -> Dict[str, Any]`, `map_groups_to_roles(groups: List[str]) -> Tuple[str, str]` (memakai `settings.sso_group_role_map`).
- **Implementasi Target:** `LocalPasswordAuthProvider` (wrapping `verify_password`/`fetch_user_by_nid` untuk break-glass), `OIDCAuthProvider` (Authorization Code + PKCE ke Entra ID / Keycloak PLN, simpan `state`/`nonce` di `StateBackend`), `LDAPAuthProvider` (LDAPS 636).
- **Call-Site Integrasi:** `controllers/auth_controller.py`, `services/auth_service.py` (`create_access_token`), `services/rbac_middleware.py` (`resolve_live_account_and_reservasi`).

### 3.2 Kontrak Modul Keamanan Inti (`[READY IN CODE]`)

| Modul | Simbol Eksak yang Wajib Dipakai Ulang (Jangan Duplikasi) | Catatan Perilaku |
|---|---|---|
| `services/auth_service.py` | `fetch_user_by_nid`, `verify_password`, `verify_dummy_password`, `validate_password_policy`, `hash_password`, `create_access_token`, `decode_access_token`, `password_version`, `revoke_token_jti`, `is_token_jti_revoked`, `check_login_rate_limit`, `record_login_attempt` | JWT `HS256` memuat `jti` (revokasi instan lintas worker di `StateBackend`) & `pv` (sidik password 12-char); lockout login via `login_attempt`. |
| `services/rbac_middleware.py` | `get_current_user`, `require_roles`, `require_permission`, `require_admin`, `require_admin_or_staff`, `require_manajemen_access`, `require_any_authenticated`, `require_report_access`, `assert_viewer_self_access`, `get_tdc_user_optional`, `require_tdc_auth`, `require_reservasi_operator`, `require_reservasi_admin`, `require_reservasi_analytics`, `resolve_live_account_and_reservasi`, `invalidate_account_cache` | Menerima Bearer atau cookie `HttpOnly` `access_token` (mutasi via cookie wajib CSRF double-submit `X-CSRF-Token == pln_csrf_token` + Origin check); verifikasi akun live + `PortalUserAccess` dalam 1 `OUTER JOIN` ter-cache (fail-closed HTTP 503 di `is_strict_env()`). |
| `services/audit_service.py` | `record_audit(aksi, entitas, entitas_id=None, rincian="", user=None, request=None, db=None, *, modul=None, request_id=None, user_agent=None, changes=None)`, `list_audit`, `get_audit_actors`, `get_audit_telemetry`, `_client_ip` | `_client_ip` anti-spoofing XFF (rightmost non-trusted hop berdasarkan `TRUST_PROXY_HEADERS` + `FORWARDED_ALLOW_IPS`); sertakan `db=db` agar audit satu transaksi dengan mutasi. |
| `services/upload_security.py` | `read_upload_bytes_sync`, `read_upload_bytes_async`, `validate_pdf_upload_bytes`, `detect_image_mime`, `validate_image_magic_and_decode`, `validate_xlsx_zip_bomb`, `validate_spreadsheet_bytes`, `validate_pdf_mediabox_for_render`, `raise_http_for_upload_error` | Pembacaan chunk 64 KB fail-fast HTTP 413 sebelum RAM spike; `PIL.Image.MAX_IMAGE_PIXELS = 25_000_000`. |
| `services/export_security.py` | `sanitize_spreadsheet_cell`, `sanitize_spreadsheet_row`, `make_write_only_cell`, `sanitize_content_disposition_filename`, `build_content_disposition` | Anti formula-injection (`=`, `+`, `-`, `@`, `\t`, `\r`) dengan menjaga tipe numerik/tanggal asli, serta RFC-6266 `Content-Disposition` bebas CR/LF/quote injection. |

---

## 4. Formula Capacity Planning & Pool Sizing

### 4.1 Rumus Koneksi Database (PostgreSQL & PgBouncer)

1. **Koneksi Langsung ke PostgreSQL (Tanpa PgBouncer):**
   $$\text{Total\_PG\_Conn} = N_{\text{pod}} \times W_{\text{worker}} \times (\text{DB\_POOL\_SIZE} + \text{DB\_MAX\_OVERFLOW}) + N_{\text{rq}} \times C_{\text{rq}} + H_{\text{admin}}$$
   Jaga selalu $\text{Total\_PG\_Conn} \le 0.80 \times \text{max\_connections}$ PostgreSQL.
2. **Di Belakang PgBouncer Transaction-Mode (Direkomendasikan di PLN, `DB_POOL_CLASS=null` `[PROPOSED AT PLN]`):**
   - Set `NullPool` pada SQLAlchemy (`config/database.py`) sehingga setiap worker tidak menahan idle pool.
   - PgBouncer memultipleks `max_client_conn` (mis. `500–1000`) ke `default_pool_size` (`25–50` koneksi server nyata per DB).

| Skenario Beban | Topologi Pod & Worker | Setting Pool Aplikasi | Estimasi Koneksi PG Maks | Rekomendasi DB / PgBouncer |
|---|---|---|---|---|
| **Menengah (1–3 Unit TDC)** | 3 Web Pod × `WEB_CONCURRENCY=2` (6 worker) + 2 RQ Pod (`C_rq=2`) | Tanpa PgBouncer: `DB_POOL_SIZE=4`, `DB_MAX_OVERFLOW=4` | `6 × 8 + 4 + 10 = 62` koneksi | PG `max_connections >= 100` |
| **Besar / Multi-Unit HA** | 6 Web Pod × `WEB_CONCURRENCY=4` (24 worker) + 4 RQ Pod (`C_rq=2`) | **Wajib PgBouncer**: `DB_POOL_CLASS=null` (`NullPool`) `[PROPOSED AT PLN]` | Klien burst `<= 250` → PG server **`35–50`** koneksi aktif | PgBouncer txn-mode (`default_pool_size=40`), PG `max_connections >= 100` |

### 4.2 Estimasi Memori per Worker & Guard Payload

$$\text{Pod\_Memory\_Limit} \ge \left(M_{\text{base}} + M_{\text{ftp}} + M_{\text{burst}}\right) \times \text{WEB\_CONCURRENCY} + 128\text{ MiB}$$

- **$M_{\text{base}}$ (FastAPI + SQLAlchemy + Pillow/PyMuPDF + OpenPyXL):** `~180–240 MiB` RSS per worker.
- **$M_{\text{ftp}}$ (`InProcessFtpCatalogRepository`):** `synology_ftp_catalog.json` berukuran **28 MB** (82.989 file); setelah parsing JSON + pembuatan inverted index `array('I')` & `_entries`, setiap proses worker menahan **`~120–180 MiB` tambahan** (pada `WEB_CONCURRENCY=4` = `+480–720 MiB/pod`). Jika berkas katalog tidak dipasang di container, adapter tetap aman dengan fallback kosong (`available: false`, $M_{\text{ftp}} \approx 0$).
  - **Sebelum migrasi `ENT-29` (`pg_trgm`):** Alokasikan **`1.5–2 GiB` RAM/pod** untuk `WEB_CONCURRENCY=2–4` (bila katalog dimuat in-process).
  - **Setelah migrasi `ENT-29` (`PostgresTrgmFtpCatalogRepository`):** $M_{\text{ftp}} \approx 0$; alokasi turun menjadi **`512–768 MiB` RAM/pod** untuk `WEB_CONCURRENCY=2`.
- **Batas Payload In-Flight (`services/upload_security.py` & `services/export_security.py` — `[READY IN CODE]`):**
  - Upload streaming 64 KB chunk (abort HTTP 413 sebelum masuk RAM): PDF/XLSX `<= 4 MiB` (`DEFAULT_MAX_UPLOAD_BYTES`), Gambar `<= 5 MiB` (`MAX_IMAGE_UPLOAD_BYTES`, maks `10.000 px` / `25 MP`), XLSX anti-ZIP-bomb (`<= 32 MiB` uncompressed, `<= 200` entries, rasio `<= 100x`), PDF render guard (`<= 30` halaman, `<= 5.000 pt` MediaBox, `<= 25 MP`).
  - Export bounds: `MAX_EXPORT_ROWS = 20_000` (`write_only` streaming), `MAX_BULK_ZIP_ITEMS = 250`, `MAX_BULK_ZIP_BYTES = 80 MiB`.

---

## 5. Playbook 4 Item `[DEFERRED: UPGRADE-AT-PLN]`

### 5.1 `ENT-08` — Corporate SSO / IAM PLN (Aplikasi Portal PLN, `OIDC` Entra ID / Keycloak / `LDAP` AD) `[STUB / TODO AT PLN]`
- **Jalur Integrasi SSO Aplikasi Portal PLN NPS:**
  - Tim IT PLN NPS membolehkan autentikasi stand-alone (login lokal tetap berfungsi penuh di tahap uji/awal) maupun SSO dari **Aplikasi Portal PLN**.
  - **Info teknis yang wajib diminta saat pertemuan dengan tim Portal/IT PLN:** protokol autentikasi yang dipakai Portal PLN (OIDC / SAML 2.0 / token portal), endpoint discovery/authorize/token/JWKS atau *signing key*, `client_id` & `client_secret`, callback URL `https://tdc.pln-npservices.com/...`, serta atribut klaim (khususnya **NID** pegawai dan daftar grup/role untuk dipetakan via `SSO_GROUP_ROLE_MAP`).
- **Migrasi Skema (Alembic `0006_corporate_sso`):**
  1. Ubah `public.users.password_hash` menjadi `NULLABLE` (dengan `CHECK (auth_provider <> 'local' OR password_hash IS NOT NULL)`).
  2. Tambah kolom pada `public.users`: `auth_provider VARCHAR(32) NOT NULL DEFAULT 'local'`, `external_subject VARCHAR(255) UNIQUE NULL`, `token_version INTEGER NOT NULL DEFAULT 1` (revokasi global instan saat offboarding), `last_sso_sync_at TIMESTAMP NULL`.
- **Implementasi:** Bangun `services/auth_provider.py` sesuai kontrak §3.1 #7; aktifkan `SSO_GROUP_ROLE_MAP` (sudah dibaca `config/settings.py`), contoh:
  ```json
  {"CN=TDC-Admin,OU=Groups,DC=pln,DC=co,DC=id": "admin", "CN=TDC-Staff": "staff", "CN=TDC-Manajemen": "manajemen"}
  ```
- Pertahankan 1 akun *break-glass* local admin yang nonaktif harian dan hanya diaktifkan lewat prosedur insiden.

### 5.2 `ENT-09` — Multi-Unit / Multi-Tenant PLN NPS `[PROPOSED AT PLN]`
- **Migrasi Skema (Alembic `0007_multi_tenant`):**
  1. Buat `public.master_unit (id_unit SERIAL PK, kode_unit VARCHAR(32) UNIQUE, nama_unit VARCHAR(150), kota VARCHAR(100), signer_name VARCHAR(150), signer_title VARCHAR(150), email_domain VARCHAR(120), is_active BOOLEAN DEFAULT TRUE)`.
  2. Tambah FK `id_unit INTEGER NOT NULL REFERENCES master_unit(id_unit)` (backfill default `TDC-SURABAYA`) pada: `pegawai`, `users`, `sertifikasi`, `riwayat_sertifikasi`, `pelatihan`, `sertifikat_eksternal`, `template_sertifikat_eksternal`, `jadwal_pelatihan_mingguan`, `audit_log`, `reservasi.room`, `reservasi.agenda`, `reservasi.settings`, `reservasi.slideshow`, `reservasi.pages`.
  3. Ubah PK `public.kpi_snapshot` menjadi `(id_unit, bulan)` dan unique key `reservasi.settings` menjadi `(id_unit, setting_variable)`.
- **Defense-in-Depth RLS:** Simpan `id_unit` pada klaim JWT, jalankan `SET LOCAL app.current_unit_id = :id_unit` di `config/database.py:get_db()`, dan aktifkan `ENABLE ROW LEVEL SECURITY` dengan policy `USING (id_unit = current_setting('app.current_unit_id')::int OR current_setting('app.is_superadmin', true) = '1')`.

### 5.3 `ENT-17` — Managed PostgreSQL 16 HA, Read-Replica, PgBouncer, Partitioning & Opsi Porting Oracle DB `[PROPOSED AT PLN]`
1. **Strategi Fase 1 (PostgreSQL via Docker) & Jalur Oracle DB:**
   - **Fase 1 (Go-Live Cepat):** Meskipun DB corporate SDM PLN memakai **Oracle**, Tim IT menyetujui penggunaan **PostgreSQL 16 via Docker** pada tahap awal agar cepat *go-live* tanpa risiko porting. Sinkronisasi master SDM tetap berjalan mulus melalui fitur Sync Ellipse Excel/CSV (`POST /api/pegawai/sync-ellipse`).
   - **Opsi Porting ke Oracle DB (Jika Kelak Diwajibkan DBA):** Penyesuaian teknis yang diperlukan meliputi:
     1. Tambah driver **`oracledb`** (`python-oracledb` thin mode) pada dependensi & `Dockerfile`.
     2. Perbarui **`config/database.py`**: dukung URL `oracle+oracledb://`, set session timezone `UTC` (`ALTER SESSION SET TIME_ZONE = 'UTC'`), dan ganti advisory lock PostgreSQL dengan `DBMS_LOCK` atau delegasikan seluruh locking ke Redis `StateBackend`.
     3. Perbarui **`services/state_backend.py`**: ganti `INSERT ... ON CONFLICT DO UPDATE` dengan **`MERGE INTO`** untuk dialek Oracle (atau wajibkan `REDIS_URL` sehingga `RedisStateBackend` menangani seluruh state & rate-limit).
     4. Sesuaikan **skema & migrasi Alembic (`models/` & `migrations/versions/`)**: petakan 2 skema (`public`/`reservasi` ke owner/schema Oracle), konversi `SERIAL` → `IDENTITY`/sequence, `BYTEA` → `BLOB`, `TEXT` → `CLOB`, `BOOLEAN` (Oracle 23ai native / `NUMBER(1)` pada 19c), dan ubah partial unique index `uq_email_periode` menjadi *function-based unique index*.
2. **Primary + Standby Multi-AZ:** Provision Managed PostgreSQL 16 (Azure PG / AWS RDS / Patroni HA on-prem). *(Jika standar unit mewajibkan SQL Server/MSSQL `ENT-15`, pasang `pyodbc` + ODBC Driver 18 di `Dockerfile`; `config/database.py` & partial index `mssql_where` di `models/email_log.py` sudah dipersiapkan.)*
3. **PgBouncer + Timeout:** Tambahkan dukungan `DB_POOL_CLASS=null` (`NullPool`) & `DB_STATEMENT_TIMEOUT_MS=15000` di `config/settings.py` & `config/database.py`.
4. **Read-Replica Routing:** Tambahkan `READ_DATABASE_URL`, `ReadSessionLocal`, dan dependency `get_read_db()` untuk endpoint read-heavy (`GET /api/dashboard/summary`, `GET /api/audit-log`, `GET /api/dashboard/analytics`, ekspor `/api/sertifikasi`).
5. **Normalisasi Tanggal (`ENT-26`) & Partitioning:** Migrasi bertahap (*expand-and-contract*) kolom tanggal `VARCHAR` → `DATE`/`TIMESTAMPTZ`, serta Declarative Partitioning `BY RANGE` tahunan pada `public.audit_log` (arsip >5 thn ke S3 Parquet), `public.log_notifikasi_email`, `reservasi.email_log_reservasi`, `public.riwayat_sertifikasi`, `reservasi.agenda`, dan `reservasi.presensi_peserta`.

### 5.4 `ENT-31` — Disaster Recovery (DR), PITR & Drill Restore Terotomasi `[PROPOSED AT PLN]`
- **Batas Fitur In-App & Application-Level Recovery:**
  - Endpoint backup JSON (`POST /api/backup/run`, `POST /api/backup/create`, `POST /api/admin/backups`) adalah **arsip portabel tingkat aplikasi** (secret teredaksi).
  - Tersedia **`services/restore_service.py` (8 lapis keamanan)** dan CLI **`scripts/restore_snapshot.py`** (`--dry-run` 100% read-only, hingga `256 MB` dekompresi gzip, mengunci `audit_log` & `login_attempt` immutable, auto pre-restore safety snapshot, & sinkronisasi `reset_sequence()` PostgreSQL) untuk *application-level recovery* — namun tetap **bukan** pengganti Continuous WAL/PITR DR database enterprise.
- **Standar DR PLN:**
  1. **Continuous WAL / PITR:** Managed PG PITR / pgBackRest lintas-AZ/region dengan target **RPO ≤ 5 menit**, **RTO ≤ 30 menit** (retensi harian 30 hari + bulanan 12 bulan).
  2. **Drill Restore Bulanan (K8s CronJob):** Restore snapshot terbaru ke DB staging sementara → jalankan `python verify_database.py` + `alembic current` + `GET /readyz` → laporkan status & durasi RTO ke SIEM/email Tim IT → hapus instance sementara.
  3. **DR Object Storage:** Aktifkan *bucket versioning* + *cross-region replication* MinIO/S3 agar `storage_key` selalu sinkron dengan titik PITR DB.

---

## 6. Runbook Cutover Bertahap 5 Fase

Jangan melompat fase sebelum seluruh *exit gate* fase berjalan lulus.

### Fase 1 — Database Managed, PgBouncer & Migrasi Skema
1. Provision Managed PostgreSQL 16 (Multi-AZ) + PgBouncer + Read-Replica; buat role `tdc_migrator` (DDL) dan `tdc_app` (DML).
2. Jalankan migrasi memakai `tdc_migrator`:
   ```bash
   APP_ENV=production AUTO_MIGRATE_ON_STARTUP=0 DATABASE_URL="$MIGRATOR_DB_URL" alembic upgrade head
   ```
3. Verifikasi `alembic current` menampilkan `0005_wave11_presensi_sertifikat_analytics (head)` dan jalankan `python verify_database.py`.
4. **Exit Gate:** Drill `pg_dump`/`pg_restore` lulus di staging; `AUTO_MIGRATE_ON_STARTUP=0`, `ALLOW_SQLITE_DEV=0`, `ALLOW_DATA_RESET=0` terkonfirmasi.

### Fase 2 — Stateless Multi-Pod Container, Managed Redis HA & Reverse Proxy
1. Provision Managed Redis HA (`REDIS_URL=rediss://...`).
2. Build image produksi dari `Dockerfile` (non-root `appuser` uid `10001`, `.dockerignore` ketat) dengan memasang `requirements-enterprise.txt` (tambahkan `COPY requirements-enterprise.txt .` & `pip install -r requirements-enterprise.txt` di stage builder).
3. Deploy minimal 2 replika pod (`WEB_CONCURRENCY=2–4`) di belakang Nginx/Ingress/ALB dengan `APP_ENV=production`, `TRUST_PROXY_HEADERS=1`, `FORWARDED_ALLOW_IPS=<CIDR_INGRESS>`, `PUBLIC_BASE_URL=https://...`, `APP_ROOT_PATH=/tdc` *(jika subpath)*, `livenessProbe: GET /livez`, `readinessProbe: GET /readyz`.
4. **Exit Gate:** `POST /api/auth/logout` di pod A seketika menolak JWT di pod B; WebSocket `/ws` fan-out diterima lintas pod; `/readyz` mengembalikan HTTP `503` saat DB/Redis/Storage diputus; IP klien asli tercatat pada `audit_log` & rate-limiter.

### Fase 3 — Object Storage (NAS `local_fs` / S3 / MinIO) & Backfill Biner Satu Arah
1. **Jalur paling praktis & tercepat sesuai arahan Infra IT PLN:** Siapkan *mount* volume Docker / PVC ke **NAS atau storage server** (`STORAGE_NAS_DIR=/mnt/tdc-nas/docs`) dengan hak akses tulis untuk `uid 10001` (`appuser`). *(Alternatif bila klaster sudah menyediakan Object Storage: provision bucket privat S3/MinIO dengan AES-256 + versioning.)*
2. Aktifkan `STORAGE_BACKEND=local_fs` + `STORAGE_NAS_DIR=/mnt/tdc-nas/docs` (atau `STORAGE_BACKEND=s3`) pada container/pod web; unggahan baru langsung tersimpan di NAS/Object Storage sementara data lama tetap terbaca lewat `get_storage_backend_for_name()`.
3. Jalankan skrip backfill batch 100 baris berverifikasi **SHA-256 baca-balik identik** untuk ke-4 tabel biner (perhatikan perbedaan skema!):
   - **3 tabel berkolom `storage_backend` & `storage_key` eksplisit:** `public.dokumen` (`isi` nullable), `public.template_sertifikat_eksternal` (`isi_bytes` nullable), `reservasi.presensi_media` (`isi` nullable) → `put_bytes(...)` → verifikasi SHA-256 → `UPDATE storage_backend, storage_key, isi/isi_bytes = NULL`.
   - **1 tabel ber-pointer JSON in-column (`reservasi.slideshow_media`):** kolom `isi` bertipe `LargeBinary NOT NULL` dan tidak memiliki kolom `storage_backend`/`storage_key` (`models/tdc_reservasi.py`, `services/reservasi/media_helper.py`). Backfill hanya baris yang `isi` tidak diawali `b'{"__storage_adapter__":'` → unggah ke key `media/<folder>/<filename>` → verifikasi SHA-256 → `UPDATE isi = '{"__storage_adapter__":"<adapter.name>","storage_key":"<stored_key>"}'::bytea`.
4. **Exit Gate:** 100% unduhan PDF, preview sertifikat (`ETag` 304), foto presensi, dan gambar carousel/ruangan sukses; jalankan `VACUUM (FULL)` terjadwal pada jendela maintenance untuk merebut kembali ruang DB.

### Fase 4 — Async Worker Pod, K8s CronJob & Corporate Mail
1. Set `TASK_QUEUE_BACKEND=rq` di pod web dan jalankan pod worker terpisah:
   ```bash
   rq worker tdc_default --url "$REDIS_URL"
   ```
2. Pasang K8s `CronJob` harian (`0 2 * * *` UTC = `09:00 WIB`, `concurrencyPolicy: Forbid`) memanggil endpoint aktual:
   ```bash
   curl -fsS -H "Authorization: Bearer $CRON_SECRET" "$PUBLIC_BASE_URL/api/notifications/email/cron-daily"
   ```
   *(Catatan: pemanggilan tanpa `?async_job=true` sekaligus menjalankan `run_presensi_photo_retention_purge`; bila memakai `?async_job=true`, jadwalkan job retensi foto secara terpisah.)*
3. Hubungkan `EmailTransportAdapter` ke Exchange Online (`MsGraphEmailTransportAdapter` setelah melengkapi stub §3.1 #5) atau Corporate SMTP Relay PLN (daftarkan host di `SMTP_ALLOWED_RELAY_HOSTS`). Di `staging`, wajib isi `EMAIL_RECIPIENT_ALLOWLIST` + `ALLOW_DATA_RESET=0`.
4. **Exit Gate:** Progres job terlacak via `GET /api/jobs/{job_id}`; pemanggilan cron ganda pada periode sama ditolak idempoten oleh `uq_email_periode`; kegagalan transient tertangani retry/DLQ.

### Fase 5 — Corporate SSO, Observability/SIEM & Modernisasi UI
1. Implementasikan `ENT-08` (`OIDCAuthProvider` / `LDAPAuthProvider` + `SSO_GROUP_ROLE_MAP`) dan nonaktifkan login password lokal bagi pegawai reguler.
2. Kirim log JSON `stdout` (`timestamp`, `level`, `request_id`, `logger`, `message`) ke ELK/Loki/SIEM PLN; aktifkan `ENABLE_PROMETHEUS_METRICS=1` (scrape internal-only `/metrics`) & `SENTRY_DSN`; bangun ekspor periodik `public.audit_log` ke storage WORM (`ENT-11`, `ENT-20`).
3. Migrasikan `views/reservasi/index.html` & `views/reservasi/dashboard.html` ke Vite SPA terkompilasi agar `'unsafe-eval'` dan `'unsafe-inline'` dapat dihapus 100% dari seluruh CSP (`ENT-24`).

---

## 7. AI Agent Quick-Start, Do-Not-Break Checklist & Verifikasi Rilis

### 7.1 Quick-Start Orientasi untuk AI Coding Agent PLN
Sebelum memodifikasi kode apa pun, baca secara berurutan:
1. `config/settings.py` & `config/database.py` (konfigurasi 12-Factor, strict env guard, dialek DB).
2. `main.py` (middleware stack, router, probes, CSP, subpath).
3. File seam target di §3.1 beserta seluruh call-site-nya.
4. File test wave terkait di `tests/` (mis. `tests/test_wave4_adapters_streaming.py`, `tests/test_wave8_deploy_observability_cli.py`, `tests/test_finalization_security_enterprise.py`).

### 7.2 Do-Not-Break Checklist (Invarian Keras & File Sensitif)
- **Zero Runtime DDL:** Dilarang menambah `CREATE TABLE`, `ALTER TABLE`, atau `Base.metadata.create_all()` di jalur startup/request. Semua perubahan skema wajib lewat revisi Alembic baru (`upgrade()` + `downgrade()`) dan disinkronkan ke `database_schema.sql`.
- **Strict Stateless Pod:** Dilarang menyimpan JTI revokasi, rate-limit, ws-ticket, HitL confirmation, atau cache lintas-pod di RAM lokal tanpa delegasi `StateBackend`; dilarang menulis file sementara runtime ke `/tmp`, `writable/`, `storage/`, atau `public/` (gunakan `StreamingResponse` / `io.BytesIO` / `DocumentStorageAdapter`).
- **Upload & Export Guards:** Semua unggahan biner wajib melewati `services/upload_security.py` lalu `get_storage_backend()`; semua ekspor Excel/CSV/ZIP wajib melewati `services/export_security.py` (`sanitize_spreadsheet_cell`, `build_content_disposition`, `WriteOnlyCell`).
- **Larangan Hard-Delete Entitas Kepatuhan:** `pegawai`, `sertifikasi`, `riwayat_sertifikasi`, `pelatihan`, `users`, `dokumen`, dan `audit_log` **wajib soft-delete** (`deleted_at`) di jalur operasional.
- **Enkripsi Secret & Audit Atomik:** Semua secret DB wajib terenkripsi via `services/crypto_service.py` (`encrypt_secret`/`decrypt_secret`), teredaksi di backup/export/log, dan setiap mutasi wajib memanggil `record_audit(..., request=request, db=db)` dalam transaksi yang sama.
- **Invarian Presensi QR, Air-Gap & UI:**
  - Jangan tambahkan `Depends(get_tdc_user_optional)` pada `/presensi/{token}` atau `/api/presensi/*`.
  - Jangan tambahkan URL CDN eksternal di `views/**/*.html`.
  - Jangan hapus `frontend_tdc_public/assets/images/tdc_logo.png` (dipakai QR generator `services/sertifikat_eksternal_service.py`).
  - Jaga Zero CSS Gradient & WCAG AA di seluruh CSS/views.
- **File Sensitif Risiko Tinggi:** `main.py`, `config/settings.py`, `config/database.py`, `services/rbac_middleware.py`, `services/auth_service.py`, `services/state_backend.py`, `services/reservasi/media_helper.py`, `views/reservasi/index.html`, `views/reservasi/dashboard.html`.

### 7.3 Protokol Verifikasi Rilis Wajib (Pre-Merge & Pre-Deploy)

Seluruh gerbang berikut wajib lulus (`exit 0`, sejajar dengan `.github/workflows/ci.yml`):

```bash
# 1. Syntax compile check untuk file Python yang diubah
python -m py_compile main.py config/*.py services/*.py services/reservasi/*.py

# 2. Migrasi Alembic round-trip (SQLite & PostgreSQL 16)
alembic upgrade head && alembic downgrade -1 && alembic upgrade head

# 3. Full Test Suite (38 stage + 268 pytest; ulangi dengan TEST_DATABASE_URL=postgresql://... untuk parity PG 16)
python run_all_tests.py
python -m pytest -q tests/

# 4. Unit Test Frontend (15 tests / 4 file), Guard Air-Gap & Anti-Slop UI
node --test tests/frontend/*.test.mjs
rg "https?://(cdn|fonts|cdnjs|unpkg)" views/            # wajib 0 match
rg "(linear|radial|conic)-gradient" views/ public/css/ frontend_tdc_public/assets/css/tdc_copilot.css  # wajib 0 match
impeccable detect --no-advisory public/css/ http://127.0.0.1:<PORT>/monitoring

# 5. Smoke Multi-Worker + Health Probes + Subpath
# Jalankan uvicorn main:app --workers 4 (dengan REDIS_URL di staging/prod):
# verifikasi /livez == 200, /readyz == 200 (503 saat DB/Redis down), /api/v1/health == 200,
# revokasi JTI lintas worker, dan akses subpath APP_ROOT_PATH=/tdc.

# 6. E2E Playwright 5 Rute Aktif (/, /monitoring, /dashboard, /presensi/{token}, /verify/cert/{token} — 171 cek)
# Gunakan --readonly bila menargetkan staging/produksi agar nol mutasi data.
python tests/e2e/smoke_playwright.py --base http://127.0.0.1:<PORT> --out /tmp/e2e_release
```
