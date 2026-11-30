# Spesifikasi Teknis Website — Portal Terpadu Divisi TDC
**PT PLN Nusantara Power Services**

---

## 1. Spesifikasi Stack & Komponen Utama

| Komponen | Spesifikasi Teknis |
|---|---|
| **Backend Framework** | Python `3.12`, FastAPI `0.162.0`, Uvicorn `0.54.0` (ASGI), Pydantic `2.14.1` |
| **ORM & Migrasi** | SQLAlchemy `2.1.6`, Alembic `1.20.1` (revisi `0001`–`0005`), `psycopg2-binary 2.9.13` |
| **Database** | **Produksi/Staging:** PostgreSQL `16` (2 skema: `public` + `reservasi`) · **Dev/Test:** SQLite (`WAL` + `FK ON`) |
| **Auth & Kripto** | JWT `HS256` (`pyjwt 2.15.1`), `bcrypt 5.0.0`, Fernet (`cryptography 50.0.2`), `nh3 0.3.8` |
| **Dokumen & Media** | `pymupdf 2.0`, `openpyxl 3.1.5`, `pillow 13.0.0`, `qrcode 8.2` |
| **HTTP, WS & Timezone** | `httpx 0.28.1`, `websockets 17.3`, `jinja2 3.1.6`, `tzdata 2026.6` (`Asia/Jakarta` / WIB) |
| **Frontend Modern (`/monitoring`, `/presensi/`, `/verify/cert/`)** | Vanilla JS ES Modules (`35` modul di `public/js/` + `presensi.js` + `verify_certificate.js`), CSS Custom Properties (`public/css/`), zero bundler, Light & Dark Mode WCAG AA |
| **Frontend Portal (`/`, `/dashboard`)** | Vue `2` (`vue.min.js`), Vuetify (`vuetify.min.js`), `Chart.js`, `Axios`, `Day.js` |
| **Vendor Lokal (Air-Gap 0 CDN)** | `xlsx.full.min.js`, `pdf.min.js`, `pdf.worker.min.js`, `jspdf.umd.min.js`, `purify.min.js` (DOMPurify), font `.woff2` lokal (`Familjen Grotesk`, `IBM Plex Sans/Mono`, `JetBrains Mono`) |
| **Ekstensi Enterprise Opsional** | `redis 8.1.0`, `rq 3.0.0`, `boto3 1.44.9`, `gunicorn 27.0.1`, `sentry-sdk[fastapi] 2.75.0`, `prometheus-fastapi-instrumentator 8.1.0` (`requirements-enterprise.txt`) |
| **Container & Runtime** | Docker multi-stage `python:3.12-slim`, non-root `appuser` (`uid 10001`), port `8000`, healthcheck `/livez` |
| **Aplikasi Pendamping (Terpisah)** | *Certificate Manager V5* (`CertificateManager.exe`, Windows offline RapidOCR ONNX) — output Excel & PDF langsung kompatibel dengan menu impor web |

---

## 2. Peta Rute Halaman Web

| Rute (+ Alias) | Template & Modul | Fungsi | Keamanan & CSP |
|---|---|---|---|
| **`/`** (`/reservasi`, `/about`, `/services`, `/contact`, `/today`) | `views/reservasi/index.html` | Portal publik, *Quick Finder* ruang (9 viewport), booking `REV-...`, slideshow, CMS, kontak `01–04`, TDC Copilot | `DOMPurify` lokal; nol polling anonim; CSP Vue 2 (`'unsafe-eval'`/`'unsafe-inline'`) |
| **`/dashboard`** (`/approvals`, `/agenda`, `/ruangan`, `/slideshow`, `/pages`, `/settings`, `/backup`) | `views/reservasi/dashboard.html` | Control Room operator, approval, analitik 7 hari/15 jam, ekspor Excel 3-sheet, PDF/ZIP presensi, CMS/setting, **Mode Layar TV** (`?view=tv_signage&kiosk=1`) | Server-side auth guard; WebSocket `/ws`; Wake Lock TV; CSP Vue 2 |
| **`/monitoring`** (`/index.html`) | `views/index.html` + `public/js/` (`core/`, `features/`, `ui/`, `utils/`) | Monitoring sertifikasi/pelatihan, sync Ellipse, bulk import, katalog FTP, email reminder, kelola user, audit log, **Studio Sertifikat 15 Layer** | **CSP ketat `script-src 'self'`**; `data-action` delegation; 0 inline handler |
| **`/presensi/{token}`** | `views/reservasi/presensi.html` + `presensi.js` | Form presensi QR mobile: mode Internal vs Eksternal, kamera selfie (`getUserMedia` + `capture="user"`), Signature Pad | **CSP ketat `script-src 'self'`**; bebas cookie sesi admin (anti-403 CSRF) |
| **`/verify/cert/{token}`** (`/sertifikat/verifikasi/{token}`) | `views/verify_certificate.html` + `verify_certificate.js` | Verifikasi publik keaslian sertifikat (1 kolom fokus privasi, tanpa download bebas) | **CSP ketat `script-src 'self'`**; rate-limited via `StateBackend` |

- **Subpath & API Alias (`_SubpathRootMiddleware`):** Mendukung `APP_ROOT_PATH` (mis. `/tdc`) via injeksi `__BASE_PATH__`, serta rewrite transparan `/api/v1/*` → `/api/*`.

---

## 3. Spesifikasi Fitur & Batas Teknis

| Modul | Spesifikasi Fitur | Engine / Batas Teknis |
|---|---|---|
| **Monitoring Sertifikasi & Pelatihan** | Masa berlaku `0` (`ALWAYS_ACTIVE`), `3`, `5` thn; `AKTIF` (`>60` hr), `WARNING` (`0–60` hr), `EXPIRED` (`<0` hr); perpanjangan ACID ke `riwayat_sertifikasi`; pelatihan non-expired | PyMuPDF kompresi PDF target `PDF_TARGET_BYTES=500 KB`; upload maks `4 MiB` |
| **Sync SDM & Bulk Import** | Sync **Ellipse** (Excel/CSV) & **Google Sheet**; Bulk Import **4 format** (Template TDC 10 kolom, ERP **MSO765**, **Certificate Manager V5**, Eksternal); wajib Dry-Run preview; anti-duplikat 4 parameter (`Nama + NID + Judul + Tahun`) | Sync Ellipse maks `10.000` baris / `<= 4 MiB`; Bulk Import maks `5.000` baris / `<= 4 MiB` |
| **Katalog FTP & Audit Massal** | Pencarian indeks JSON Synology FTP (`82.989` berkas) + pencocokan PDF berdasarkan nama file + Bulk Audit WA/Excel | Inverted index in-memory (`O(log N)`), tambahan RAM `~120–180 MiB/worker` saat file indeks aktif |
| **Email Pengingat & Cron** | Scan `H-60`, `H-30`, `H-20`, `H-7`, `EXPIRED` (`<= 90` hr) + CC Tim Perencanaan TDC; idempoten per periode (`uq_email_periode`); `EMAIL_RECIPIENT_ALLOWLIST` untuk staging | Cron `/api/notifications/email/cron-daily` (`Bearer CRON_SECRET`), maks `40` email / `45` detik per run + auto-purge foto presensi (`30` hr) |
| **Reservasi & Layar TV** | Booking + cek bentrok, `kategori_pemohon`, bridge jadwal pelatihan → ruangan, ekspor Excel 3-sheet bernama dinamis, TV Signage non-PII auto-scroll 15s + QR interaktif | Real-time broadcast via WebSocket `/ws`; ekspor Excel `write_only` (`MAX_EXPORT_ROWS = 20_000`) |
| **Presensi QR & Daftar Hadir** | Split field Internal/Eksternal, kamera selfie (EXIF stripped) + Signature Pad PNG; cetak PDF Daftar Hadir kop PLN + ZIP handoff (`Daftar_Hadir_*.pdf`, `foto kehadiran/`, `tanda tangan/`) | PyMuPDF paginasi otomatis `> 15` peserta/hal; ZIP handoff auto-batch maks `3,5 MB/part` |
| **Studio Sertifikat 15-Layer** | Template `.xlsx` 2-sheet + Custom Column Mapper; editor visual A4 (`841.92 × 595.32 pt`) 15 layer + Undo/Redo + snap guides; QR verifikasi (`tdc_logo.png`); revoke/restore | Layer 15 TTD Digital HD: input gambar `<= 5 MB` → PNG transparan maks `640×280 px`, **`<= 45 KB`**, caching `ETag` (`304`) |
| **TDC Copilot AI** | Multi-provider (**Gemini** / **Omniroute**); prioritas kunci: `BYOK Header → DB Fernet → Env`; **20 tools** dalam **4 tier RBAC**; konfirmasi **HitL** via `StateBackend` + *Circuit Breaker* | Wajib `OMNIROUTE_ALLOWED_HOSTS` di `staging`/`production` |
| **Backup & Restore** | Backup streaming `.json.gz` (`POST`-only, secret `[REDACTED]`); Restore 8 lapis (`ALLOW_WEB_DB_RESTORE=0` default di prod; gunakan CLI `scripts/restore_snapshot.py`) | Web restore `<= 32 MB` dekompresi; CLI restore hingga `256 MB` dekompresi; tabel `audit_log` & `login_attempt` immutable |

---

## 4. Peta API Backend (`20` Router, `244` Endpoint + Sistem)

- **Endpoint Sistem (`main.py`):** `GET /livez`, `GET /readyz` (cek DB + Redis + Storage, HTTP `503` jika unhealthy), `GET /api/health`, `POST /api/ws-ticket` (TTL `30s`), `WS /ws`, `GET /api/jobs/{job_id}`.

| Domain | Controller (`controllers/`) | Prefix | Jml |
|---|---|---|---|
| **Auth & Akun** | `auth_controller.py` (`router`, `tdc_auth_router`), `user_controller.py`, `reservasi/tdc_user_controller.py` | `/api/auth`, `/auth`, `/api/users`, `/api/user` | 24 |
| **Sertifikasi & Master** | `sertifikasi_controller.py`, `master_controller.py`, `bulk_import_controller.py`, `email_controller.py` | `/api`, `/api/import`, `/api/export`, `/api/notifications/email` | 77 |
| **Sertifikat Eksternal** | `sertifikat_eksternal_controller.py` | `/api/sertifikat-eksternal` | 41 |
| **Reservasi, Control Room & Presensi** | `reservasi/agenda_controller.py`, `presensi_controller.py`, `dashboard_controller.py`, `room_controller.py`, `slideshow_controller.py`, `setting_controller.py` | `/api`, `/presensi`, `/api/presensi`, `/api/reservasi`, `/api/dashboard`, `/api/room`, `/api/slideshow`, `/api/settings`, `/api/page` | 72 |
| **AI, Audit, Backup & Dev** | `ai_copilot_controller.py`, `audit_controller.py`, `admin_controller.py`, `reservasi/backup_controller.py`, `db_viewer_controller.py` | `/api/ai`, `/api/audit-log`, `/api/admin`, `/api/backup`, `/api/database` | 30 |

---

## 5. Spesifikasi Database (`28` Tabel ORM + Alembic `0001–0005`)

- **Aturan Skema:** Zero Runtime DDL (`CREATE/ALTER/create_all` dilarang saat runtime); kolom biner memakai `deferred()`; entitas kepatuhan (`pegawai`, `sertifikasi`, `riwayat_sertifikasi`, `pelatihan`, `users`, `dokumen`, `audit_log`) wajib **soft-delete** (`deleted_at`).

| Skema | Jml | Daftar Tabel |
|---|---|---|
| **`public`** | `18` | `kode_jabatan`, `master_jenis_sertifikasi`, `pegawai`, `users`, `sertifikasi`, `riwayat_sertifikasi`, `pelatihan`, `dokumen`, `log_notifikasi_email`, `audit_log`, `login_attempt`, `kpi_snapshot`, `ellipse_sync_config`, `jadwal_pelatihan_mingguan`, `template_sertifikat_eksternal`, `sertifikat_eksternal`, `sys_security_state`, `sys_rate_limit` |
| **`reservasi`** | `10` | `room`, `agenda`, `presensi_peserta`, `presensi_media`, `slideshow`, `slideshow_media`, `pages`, `settings`, `portal_user_access`, `email_log_reservasi` |
| *Legacy & Sistem* | `4` | `dokumen_sertifikasi`, `dokumen_pelatihan`, `dokumen_riwayat` (legacy), `alembic_version` |

---

## 6. Keamanan, RBAC & Guardrails

| Aspek | Mekanisme Implementasi |
|---|---|
| **RBAC 4 Role** | `admin`, `staff`, `manajemen`, `viewer` + dual-role `reservasi.portal_user_access`; pengecekan live DB (`OUTER JOIN`, cache `20s`, **fail-closed HTTP `503`** di strict env). |
| **Sesi & Token** | JWT `HS256` (cookie `HttpOnly` / Bearer); revokasi `jti` lintas worker di `StateBackend`; invalidasi otomatis via `pv` (password version); lockout login `5`/NID & `20`/IP per `15` menit. |
| **CSRF & Origin** | Wajib header `X-CSRF-Token == pln_csrf_token` + validasi `Origin`/`Host` pada seluruh mutasi berbasis cookie. |
| **Enkripsi & Audit** | Fernet (`APP_ENCRYPTION_KEY`) untuk secret DB; redaksi otomatis di API/backup; `audit_log` atomik per transaksi (`request_id`, IP anti-spoofing XFF, `changes_json`). |
| **Upload, Export & SSRF** | Streaming chunk `64 KB` (abort `413`); cek magic bytes + `PIL.Image.verify()` (`<= 25 MP`); anti-ZIP-bomb XLSX; PDF `<= 30` hal / `<= 5.000 pt`; sanitasi formula Excel (`=`, `+`, `-`, `@`); allowlist host SMTP & Omniroute. |
| **Strict Env Fail-Fast** | Di `APP_ENV=staging\|production`, startup gagal jika `JWT_SECRET_KEY` (`<32` char), `APP_ENCRYPTION_KEY`, `CRON_SECRET`, atau `DATABASE_URL` non-SQLite tidak valid. `ENABLE_DB_VIEWER`, `ALLOW_PUBLIC_REGISTRATION`, `ALLOW_PUBLIC_ACCOUNT_DIRECTORY`, `ALLOW_SQLITE_DEV`, `SEED_DEMO_DATA`, `AUTO_MIGRATE_ON_STARTUP`, `ALLOW_WEB_DB_RESTORE`, dan `ALLOW_DATA_RESET` wajib `0`. |

---

## 7. Infrastruktur, 6 Adapter Seams & Deployment

### 7.1 Konfigurasi 6 *Adapter Seams* (Tanpa Ubah Logika Bisnis)

| Adapter (`services/`) | Default (Single / Free-Tier) | Target Enterprise (Aktif via Env) | Env Pemicu |
|---|---|---|---|
| `StateBackend` (`state_backend.py`) | Tabel DB (`sys_security_state`) | **Redis HA** (Lua atomik) | `REDIS_URL` |
| `RealtimeBroker` (`reservasi/realtime.py`) | In-Memory | **Redis Pub/Sub** (lintas pod) | `REDIS_URL` |
| `DocumentStorageAdapter` (`storage_backend.py`) | PostgreSQL `BYTEA` (`database`) | **S3 / MinIO** (`s3`) / **NAS** (`local_fs`) | `STORAGE_BACKEND`, `S3_*`, `STORAGE_NAS_DIR` |
| `TaskQueueAdapter` (`task_queue_backend.py`) | Inline background task | **Redis Queue (`rq` worker)** | `TASK_QUEUE_BACKEND=rq`, `REDIS_URL` |
| `EmailTransportAdapter` (`email_service.py`) | SMTP / Google OAuth 2.0 | **Corporate SMTP Relay** / **MS Graph*** | `EMAIL_TRANSPORT_MODE`, `SMTP_*` |
| `FtpCatalogRepository` (`ftp_catalog_service.py`) | Indeks JSON in-process | **PostgreSQL `pg_trgm` / OpenSearch*** | `FTP_CATALOG_PATH` |

*\*Interface & stub tersedia untuk integrasi layanan internal korporat.*

### 7.2 *Capacity Planning*, Observability & Operasional

- **Memori Pod (`WEB_CONCURRENCY=2`):** Base `~180–240 MiB` RSS/worker (`+120–180 MiB`/worker jika katalog FTP JSON dimuat in-process). Alokasi disarankan: **`512–768 MiB`/pod** (tanpa FTP in-process) atau **`1.5–2 GiB`/pod** (dengan FTP in-process).
- **Koneksi PostgreSQL:** $\text{Total\_PG\_Conn} = N_{\text{pod}} \times W_{\text{worker}} \times (\text{DB\_POOL\_SIZE} + \text{DB\_MAX\_OVERFLOW}) + N_{\text{rq}} \times C_{\text{rq}} + H_{\text{admin}} \le 0.80 \times \text{max\_connections}$ (gunakan PgBouncer *transaction-mode* untuk multi-pod skala besar).
- **Observability:** Log JSON terstruktur ke `stdout` dengan `X-Request-ID`; integrasi opsional `SENTRY_DSN` dan Prometheus `/metrics` (`ENABLE_PROMETHEUS_METRICS=1`).
- **Migrasi DB (Role `tdc_migrator` sebelum start app):**
  ```bash
  APP_ENV=production AUTO_MIGRATE_ON_STARTUP=0 DATABASE_URL="$MIGRATOR_DB_URL" alembic upgrade head
  ```
- **CronJob Harian (`02:00 UTC` / `09:00 WIB`):**
  ```bash
  curl -fsS -H "Authorization: Bearer $CRON_SECRET" "$PUBLIC_BASE_URL/api/notifications/email/cron-daily"
  ```

---

## 8. Baseline Pengujian & Roadmap Integrasi Lanjutan

- **Suite Verifikasi Terisolasi (Hermetic):** `py_compile` PASS; Alembic round-trip SQLite & PostgreSQL 16 PASS; `run_all_tests.py` **38/38** stage PASS; `pytest -q tests/` **268/268** PASS; `node --test tests/frontend/*.test.mjs` **15/15** PASS; Playwright E2E **171/171** cek PASS (5 rute aktif, desktop–mobile `360×800`); `0` CDN eksternal & `0` CSS gradient.
- **Ekstensi Korporat Tahap Lanjut:** (1) Integrasi **SSO Aplikasi Portal PLN** (`OIDC`/`SAML`/`LDAPS`) memakai `SSO_GROUP_ROLE_MAP`, (2) implementasi penuh `MsGraphEmailTransportAdapter`, (3) `PostgresTrgmFtpCatalogRepository`, (4) PgBouncer `NullPool` + Read-Replica + partisi log + WAL/PITR *(serta opsi porting **Oracle DB** bila kelak diwajibkan DBA)*, (5) Multi-Unit RLS + migrasi Vue 2 (`/` & `/dashboard`) ke Vite SPA untuk CSP `script-src 'self'` penuh.
