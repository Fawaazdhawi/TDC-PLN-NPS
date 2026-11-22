# Blind Codebase Audit #1 — Bug/Arsitektur, Full-Stack Performance & Cyber Security

## 1. Ringkasan Eksekutif & Peta Arsitektur Aktual

- **Stack Aktual:** Python 3.11 + FastAPI (`main.py`, ASGI Uvicorn) + SQLAlchemy 2.0 (sync `SessionLocal`) + Alembic (`0001`–`0003`) + PostgreSQL Neon (prod, multi-schema `public` & `reservasi`, `pool_size=3, max_overflow=5` di Vercel; `5+8` di non-Vercel) / SQLite lokal (`storage/dev_monitoring_tdc.sqlite`). Frontend hybrid: SPA Vanilla ES Modules 29 berkas (`views/index.html` → `/monitoring`) + 2 monolit Vue 2/Vuetify 2 inline (`views/reservasi/index.html` 550 KB → `/`, `views/reservasi/dashboard.html` 547 KB → `/dashboard`) + Jinja2 (`views/reservasi/presensi.html`).
- **Entrypoint & Alur Request:** `main.py` mendaftarkan CORS allowlist, `GZipMiddleware(1024)`, middleware `security_headers` (CSP/HSTS/cache), 5 static mount `frontend_tdc_public/*` + `/public`, WebSocket `/ws`, dan 20 router controller (Monitoring, Reservasi TDC, AI Copilot, DB Viewer). Autentikasi dual-transport (cookie HttpOnly `access_token` + double-submit `pln_csrf_token`, atau `Authorization: Bearer`) diverifikasi oleh `services/rbac_middleware.py` (`_live_account` cache 20s + `_enrich_reservasi_claims` tanpa cache), sementara pencabutan JWT, HitL Copilot, dan rate-limit memakai `services/state_backend.py` (`sys_security_state` / `sys_rate_limit` atau Redis).
- **Target Deploy & Database:** Vercel serverless (`vercel.json`, region `sin1`), Docker (`Dockerfile`), dan Render (`render.yaml`, `Procfile`) — seluruhnya single-worker tanpa `--proxy-headers`. Dari **27 tabel ORM**, hanya **13 tabel** yang dikelola Alembic; **14 tabel** lain (termasuk seluruh 9 tabel `reservasi.*`) dibuat via DDL runtime.
- **Kesimpulan Utama:** Fondasi keamanan dasar (bcrypt-12, Fernet secret encryption, HttpOnly+CSRF, `realpath` PDF guard) sudah ada, tetapi postur aktual **Rentan** akibat celah kritis lintas-lapisan: account takeover self-registration, mass IDOR PDF lintas pegawai, eskalasi lintas-portal, SSRF `file://`, panen `presensi_token` publik, Stored XSS CMS, DB Viewer SQL bypass, dan kebocoran `.env` di `Dockerfile`. Di sisi performa, sesi DB yang ditahan saat `await` LLM/SMTP, sync I/O di `async def`, scan `O(M × 82.989)`, N+1 query masif, polling 20 detik permanen di Vercel, serta bloat 25,9 MB aset duplikat menghambat skalabilitas.

| Severitas | `[SEC]` | `[PERF]` | `[BUG/ARCH]` | `[HYGIENE]` | Total |
|---|---:|---:|---:|---:|---:|
| **P0 — Critical** | 10 | 1 | 3 | 0 | **14** |
| **P1 — High** | 14 | 9 | 4 | 1 | **28** |
| **P2 — Medium** | 5 | 5 | 2 | 1 | **13** |
| **P3 — Low** | 1 | 1 | 2 | 1 | **5** |
| **Total Terverifikasi** | **30** | **16** | **11** | **3** | **60** |

## 2. Snapshot Tingkat Keamanan & Bottleneck Performa Menyeluruh

### Security Posture Assessment (OWASP & Boundary)

| Domain Keamanan | Status | Ringkasan Bukti Kode & ID Temuan |
|---|---|---|
| **Auth & Session** | **Rentan** | Bcrypt-12 & prod JWT guard bagus, namun jebol oleh Account Takeover `/auth/register`, bypass rate-limit email >30 char, enumerasi `error_code`, replay window 15–20s, CSRF logout `GET`, dan `/ws` stale JWT (`F-01`, `F-16`, `F-23`, `F-44`, `F-56`). |
| **RBAC & IDOR** | **Rentan** | Mass IDOR PDF & FTP oleh `viewer`, bypass total Audit Log oleh `viewer`, eskalasi `reservasi_admin` → Monitoring Superadmin + downgrade desync, panen publik `presensi_token`, `staff` bisa disable `admin`, `/api/jabatan` tanpa auth (`F-02`, `F-03`, `F-05`, `F-07`, `F-20`, `F-43`). |
| **Input / XSS / SQLi** | **Rentan** | Stored XSS CMS (bypass regex + CSP `unsafe-inline`/`unsafe-eval`), bypass prod-gate & redaksi SQL `/api/database/query`, SSRF `file://` & Gemini path-injection, Formula/SMTP header injection, iframe sandbox rusak, unvalidated redirect (`F-04`, `F-06`, `F-08`, `F-10`, `F-25`, `F-26`, `F-27`, `F-53`). |
| **File Upload** | **Rentan** | `await file.read()` tanpa batas ukuran sebelum muat RAM, media ruangan/slideshow tanpa verifikasi Pillow/magic bytes, ketiadaan proteksi zip/PDF/image-bomb, race global `MAX_IMAGE_PIXELS` (`F-31`, `F-46`). |
| **Rate Limit & Headers** | **Rentan** | Leftmost `X-Forwarded-For` membypass seluruh IP rate-limit, rate-limiter DB fail-open saat race, endpoint publik tanpa limit (`/auth/register`, `/api/ai/test-connection`, `/api/contact/send`), CSP longgar, CDN tanpa SRI, Host Header Poisoning (`F-01`, `F-10`, `F-15`, `F-18`, `F-21`, `F-47`). |
| **Secret & Exposure** | **Rentan** | `Dockerfile` `COPY . .` tanpa `.dockerignore` menyalin `.env` & PII SDM, exfil `SMTP_PASSWORD` di `test-email`, PII publik di `display/agenda`, API key Gemini bocor antar-akun di `localStorage`, plaintext HitL di DB, hardcoded password migrasi (`F-09`, `F-17`, `F-19`, `F-24`, `F-39`, `F-40`, `F-45`). |

### End-to-End Performance Bottlenecks

| Lapisan | Bottleneck Utama | Dampak Nyata | ID Temuan |
|---|---|---|---|
| **DB Query & Schema** | Extra `SessionLocal()` tanpa cache di setiap request auth; N+1 `Pegawai.jabatan`/`User.pegawai`/`Dokumen`; `SELECT *` blob BYTEA saat backup/viewer; 14 tabel luar Alembic + `ACCESS EXCLUSIVE` cold-start lock; missing indexes & predikat non-sargable. | Latensi berlipat di Neon TCP/TLS, lock-queue cold-start, risiko OOM pada backup/ZIP/export. | `F-28`, `F-32`, `F-33`, `F-35`, `F-48`, `F-49`, `F-57` |
| **Backend & I/O** | Sesi DB ditahan selama `await` LLM/SMTP (pool exhaustion 8 koneksi); sync SQLAlchemy/PyMuPDF/openpyxl/PIL dalam `async def`; linear scan `O(M × 82.989)` + 28,5 MB JSON katalog; 240+ query settings/batch email; regen PDF tiap download. | Event loop membeku, `QueuePool` habis oleh 8 chat AI serentak, CPU 100% & timeout serverless. | `F-13`, `F-30`, `F-31`, `F-34`, `F-50` |
| **Concurrency & Worker** | Single-worker Uvicorn tanpa `--proxy-headers`; global `threading.Lock` ditahan selama DB I/O; SQLite tanpa WAL/`busy_timeout`; state in-memory (`realtime`, `ttl_cache`, `_LIVE_CACHE`) tidak sinkron lintas worker. | `database is locked` lokal, serialisasi thread, dan split-brain cache/WS bila di-scale multi-worker. | `F-21`, `F-29`, `F-49`, `F-54` |
| **Frontend & Network** | Badai 403 `/api/auth/registered-accounts` per keystroke; DOM thrashing + 2 API call/keystroke dashboard; polling 20s permanen di Vercel (`limit=1000`); 19 MB `frontend_tdc_public` di Lambda + 1,1 MB monolit `no-cache` + 450 KB vendor mati + 29 eager ES modules. | Kuota serverless/Neon terkuras, LCP/TTFB lambat, lag saat mengetik, bandwidth boros. | `F-36`, `F-37`, `F-38`, `F-52`, `F-57` |

## 3. Daftar Temuan Terverifikasi (P0 Critical → P3 Low)

### P0 — Critical

#### `[F-01][P0][SEC]` Account Takeover Pegawai Eksisting & Hijack Reservasi via `/auth/register`
- **Lokasi:** `controllers/auth_controller.py:L314-L388`, `controllers/reservasi/agenda_controller.py:L142-L154`, `controllers/reservasi/presensi_controller.py:L92-L104`
- **Fakta Saat Ini:** `POST /auth/register` publik tanpa auth maupun rate-limit. Jika `nid` belum ada di `users` namun sudah ada di `pegawai` (`L345`), kode langsung mengikat `User(id_pegawai=peg.id_pegawai)` dengan password pemohon (`L369`) tanpa mencocokkan `peg.email_korporat` lalu menerbitkan JWT + cookie aktif (`L386-L387`).
- **Akar Masalah & Dampak:** Siapa pun dari internet dapat mengambil alih profil ratusan pegawai hasil import Ellipse yang belum punya akun, membaca/mengunduh seluruh data & PDF sertifikasi pribadi pegawai tersebut, mengambil alih kepemilikan agenda via NID/email, serta mendaftar akun spam untuk membypass limit booking tamu.
- **Arah Solusi (1 kalimat):** Blokir pengikatan otomatis NID pegawai eksisting tanpa verifikasi OTP/tautan aktivasi email korporat (atau persetujuan Admin) dan terapkan rate-limit ketat per IP.

#### `[F-02][P0][SEC]` Mass IDOR Data Pegawai & Exfiltrasi Seluruh PDF Sertifikat via Bulk Audit & FTP Catalog
- **Lokasi:** `controllers/sertifikasi_controller.py:L722-L741,L775-L864`, `services/bulk_audit_service.py:L317-L343,L702-L714`
- **Fakta Saat Ini:** Lima endpoint (`/api/ftp-catalog/summary`, `/search`, `/api/sertifikasi/bulk-audit-check`, `-export-excel`, `-download-zip`) hanya memakai `Depends(require_any_authenticated)` tanpa menolak `viewer`. `build_bulk_audit_zip` (`L703-L714`) langsung mengambil biner PDF berdasarkan `id_sertifikasi` dari body JSON klien tanpa verifikasi kepemilikan.
- **Akar Masalah & Dampak:** Setiap `viewer` (termasuk akun self-register baru) dapat menelusuri 82.989 arsip FTP lintas pegawai dan mengunduh seluruh PDF sertifikat milik semua pegawai PLN NPS dengan mengirimkan daftar `id_sertifikasi`.
- **Arah Solusi (1 kalimat):** Ubah guard kelima endpoint tersebut menjadi `require_manajemen_access` atau `require_admin_or_staff` dan tolak penuh role `viewer`.

#### `[F-03][P0][SEC]` Eskalasi Hak Akses Lintas-Portal (Reservasi Admin → Monitoring Superadmin) & Downgrade Desync
- **Lokasi:** `controllers/reservasi/tdc_user_controller.py:L97-L259`, `controllers/user_controller.py:L107-L128`, `services/auth_service.py:L63-L106`, `services/ai_tools_registry.py:L148,L1753-L1782`
- **Fakta Saat Ini:** `POST /api/user/save` & `PUT /api/user/update/{id}` hanya memeriksa `require_reservasi_admin`, tetapi mengizinkan mutasi `user.role` (`monitoring_role`, `L205-L206`) dan `user.password_hash` (`L193-L197`), termasuk mereset password akun Superadmin `ADMIN`/`8810001A` (`is_protected_admin` di `L199-L216` hanya memblokir `is_active=0` & downgrade `reservasi_role`). Menurunkan `User.role` di `user_controller.py:L107-L128` tidak menyinkronkan `PortalUserAccess`, dan `ai_tools_registry.py:L148` memberi `can_user_admin` ke `reservasi_admin`.
- **Akar Masalah & Dampak:** Isolasi dual-role jebol total: akun yang hanya Admin Reservasi (atau mantan Admin Monitoring yang diturunkan ke `viewer`) dapat langsung menaikkan dirinya menjadi Monitoring Admin dan mengambil alih akun Superadmin.
- **Arah Solusi (1 kalimat):** Wajibkan `monitoring_role == "admin"` untuk mengubah `User.role`, mereset password Monitoring, atau menjalankan `can_user_admin`, lindungi akun superadmin dari reset password lintas-role, dan sinkronkan `PortalUserAccess` saat role diubah.

#### `[F-04][P0][SEC]` Unrestricted SSRF & Local File Read (`file://`) pada Sync Google Sheet Ellipse
- **Lokasi:** `controllers/master_controller.py:L309-L323`, `services/ellipse_sync_service.py:L81-L96,L480-L519`
- **Fakta Saat Ini:** `normalize_google_sheet_export_url` (`L89-L95`) hanya mentransformasi URL yang cocok regex `docs.google.com/spreadsheets/d/...` dan mengembalikan `raw` apa adanya jika tidak cocok, lalu `sync_ellipse_from_google_sheet` (`L495-L500`) langsung memanggil `urllib.request.urlopen(req, timeout=15)` dan `resp.read()` tanpa batas ukuran.
- **Akar Masalah & Dampak:** `urllib.request.urlopen` mendukung skema `file://`, `ftp://`, dan redirect otomatis, sehingga `staff`/`admin` (atau akun terkompromi) dapat membaca berkas lokal server, mengakses metadata cloud/jaringan internal (mis. NAS Synology), atau memicu OOM.
- **Arah Solusi (1 kalimat):** Tolak keras URL di luar hostname resmi `https://docs.google.com/spreadsheets/d/...`, gunakan klien HTTP tanpa redirect ke IP privat/non-allowlist, dan terapkan batas ukuran respons.

#### `[F-05][P0][SEC]` Rantai Panen Publik `presensi_token` (`matrix` → `track`) & Pemalsuan Daftar Hadir
- **Lokasi:** `controllers/reservasi/agenda_controller.py:L592-L658,L661-L736`, `controllers/reservasi/presensi_controller.py:L285-L428`
- **Fakta Saat Ini:** `GET /api/agenda/track` (`L629-L655`) membuka `presensi_token` & `presensi_url` kepada pemanggil publik jika `query` cocok persis dengan `agenda_kode`. Namun `agenda_kode` dibocorkan tanpa auth di `GET /api/agenda/matrix` (`L704-L714`, tanpa rate-limit) dan juga tampil pada pencarian parsial `GET /api/agenda/track?query=REV` (`L635`).
- **Akar Masalah & Dampak:** Penyerang anonim dapat memanen seluruh `agenda_kode` dari `/api/agenda/matrix`, menukarnya menjadi `presensi_token` rahasia di `/api/agenda/track`, lalu memalsukan absensi jarak jauh, memblokir pegawai asli (`409 Conflict`), dan memenuhi DB `PresensiMedia` BYTEA.
- **Arah Solusi (1 kalimat):** Hapus `agenda_kode` dari respons publik `/api/agenda/matrix` dan jangan pernah mengekspos `presensi_token` maupun `presensi_url` di `/api/agenda/track` bagi pemanggil selain pemilik atau operator terautentikasi.

#### `[F-06][P0][SEC]` Stored XSS pada CMS Pages (Bypass Regex Sanitizer + CSP `'unsafe-inline' 'unsafe-eval'`)
- **Lokasi:** `controllers/reservasi/setting_controller.py:L61-L79,L407-L475`, `views/reservasi/index.html:L6017,L6625,L7176,L8521,L10960-L10965`, `views/reservasi/dashboard.html:L5011,L6254-L6260`, `main.py:L255-L266`
- **Fakta Saat Ini:** `_clean_page_body` backend dan `sanitizeCmsHtml`/`pagePreviewHtml` frontend hanya menyaring HTML CMS dengan 3–4 regex blacklist (`\s+on[a-z]+=`, closing-tag `<script|iframe|...>`, `javascript:`), lalu dirender via `v-html` di bawah CSP `script-src 'self' 'unsafe-inline' 'unsafe-eval'` (`main.py:L261`). `GET /api/pages` & `/api/page/{slug}` (`L407-L475`) juga mengekspos halaman draft (`active=0`) ke publik.
- **Akar Masalah & Dampak:** Markup event-handler tanpa spasi (dipisah `/`), tag tanpa penutup, atau entity-encoded URI lolos penuh dari regex dan mengeksekusi skrip di browser pengunjung dan Superadmin (mencuri `pln_csrf_token`, API key `localStorage`, dan menjalankan aksi terautentikasi).
- **Arah Solusi (1 kalimat):** Ganti seluruh regex sanitizer CMS dengan HTML parser allowlist (`nh3`/`bleach` di backend dan `DOMPurify` lokal di frontend), filter `active == 1` pada endpoint publik, dan hilangkan `'unsafe-inline'` dari CSP.

#### `[F-07][P0][SEC]` Bypass Total RBAC Audit Log oleh Role `viewer`
- **Lokasi:** `controllers/audit_controller.py:L16-L62`, `public/js/core/session.js:L44`, `public/js/features/audit.js:L107-L182`
- **Fakta Saat Ini:** Meskipun `GET /api/audit-log` (`L19`) dibatasi `require_admin`, baris `L16` mendefinisikan `require_audit_reader = require_roles(["admin", "staff", "manajemen", "viewer"], ...)` untuk `/aktivitas-pengguna`, `/actors`, dan `/telemetry` (kontradiksi dengan docstring `L33`) yang memanggil `list_audit()` identik tanpa filter `nid` sendiri maupun redaksi IP. Frontend `VIEW_ACCESS.viewer` (`session.js:L44`) turut membuka menu tersebut.
- **Akar Masalah & Dampak:** Setiap `viewer` (termasuk akun publik baru dari `/auth/register`) dapat membaca seluruh rekam jejak audit organisasi termasuk IP, NID operator, reset password, backup, dan mutasi data pegawai lain.
- **Arah Solusi (1 kalimat):** Hapus `"viewer"` dari `require_audit_reader` dan `VIEW_ACCESS.viewer`, serta redaksi kolom alamat IP bagi role non-admin.

#### `[F-08][P0][SEC]` Production Gate & Redaction Bypass pada Arbitrary SQL API (`/api/database/query`)
- **Lokasi:** `controllers/db_viewer_controller.py:L24,L48-L50,L53-L146`
- **Fakta Saat Ini:** Guard produksi `_is_production_env() and ENABLE_DB_VIEWER != "1"` hanya dipasang di halaman HTML `GET /db-viewer` (`L145`), **tidak** pada `/api/database/tables` (`L53`), `/api/database/table/{name}` (`L74`), maupun `POST /api/database/query` (`L97`). Selain itu `/api/database/query` tidak membatasi tabel ke `ALLOWED_TABLES`, `_redact()` (`L48-L50`) hanya mengecek nama kolom hasil persis `{"password_hash", "file_base64", "isi"}`, dan reset `PRAGMA query_only = OFF` SQLite (`L135-L138`) menelan error.
- **Akar Masalah & Dampak:** API SQL arbitrer tetap aktif di produksi; kolom rahasia dapat dibaca penuh cukup dengan column alias atau membaca `reservasi.settings` & `sys_security_state` (token OAuth/SMTP/AI/HitL).
- **Arah Solusi (1 kalimat):** Terapkan guard `ENABLE_DB_VIEWER == "1"` pada seluruh API `/api/database/*` dan nonaktifkan eksekusi SQL mentah di produksi.

#### `[F-09][P0][SEC]` `Dockerfile` `COPY . .` Tanpa `.dockerignore` (Kebocoran `.env`/PII SDM + Run as Root + Bloat)
- **Lokasi:** `Dockerfile:L15-L22` (tidak adanya `.dockerignore` di root proyek)
- **Fakta Saat Ini:** `Dockerfile:L16` menjalankan `COPY . .` tanpa `.dockerignore`, dan `L22` menjalankan `uvicorn` sebagai `root` tanpa `USER` maupun `HEALTHCHECK`.
- **Akar Masalah & Dampak:** Setiap `docker build` menyalin `.env`/`.env.local` (kredensial DB Neon, SMTP, JWT secret), Excel PII SDM asli (6,1 MB), `.venv/` (373 MB), `.git/` (51 MB), `storage/`, `writable/`, serta file audio/zip (217 MB) ke dalam image (>650 MB), memicu kebocoran rahasia fatal bila image didistribusikan.
- **Arah Solusi (1 kalimat):** Buat `.dockerignore` ketat (kecualikan `.env*`, `.venv`, `.git`, `storage`, `writable`, `data_uji`, media/dokumen non-runtime) dan jalankan kontainer dengan user non-root plus `HEALTHCHECK`.

#### `[F-10][P0][SEC]` Unauthenticated AI Quota Drain, Gemini URL Path-Injection, & SSRF Omniroute
- **Lokasi:** `controllers/ai_copilot_controller.py:L132-L154,L231-L266`, `services/ai_copilot_service.py:L112-L155,L194-L198,L573,L749`
- **Fakta Saat Ini:** `POST /api/ai/test-connection` (`L133`) memakai `get_tdc_user_optional` tanpa rate-limit dan memakai API key server saat BYOK kosong. Parameter `model` dari header/body diinterpolasi mentah ke URL `.../models/{model}:generateContent` (`L573, L749`) tanpa validasi regex. `_validate_omniroute_base_url` (`L112-L155`) mengizinkan `127.0.0.1/localhost` secara default (termasuk prod), rentan DNS rebinding TOCTOU, dan fail-open saat DNS gagal (`L153-L154`).
- **Akar Masalah & Dampak:** Tamu anonim dapat menguras billing/kuota Gemini server tanpa batas, menyisipkan path traversal ke Google API dengan API key server, atau memicu SSRF melalui konfigurasi Omniroute.
- **Arah Solusi (1 kalimat):** Wajibkan autentikasi (atau BYOK + rate-limit ketat) pada `/api/ai/test-connection`, validasi `model` terhadap allowlist/regex ketat, hapus loopback dari allowlist produksi, dan ubah DNS check menjadi fail-closed.

#### `[F-11][P0][BUG/ARCH]` Audit Trail Hilang 100% di Sertifikat Eksternal (`log_audit` ImportError) & `save_agenda` (Uncommitted)
- **Lokasi:** `services/sertifikat_eksternal_service.py:L1514-L1525,L1540-L1551,L1675-L1686,L2636-L2641,L3291-L3297` (12 lokasi), `controllers/reservasi/agenda_controller.py:L824-L837`
- **Fakta Saat Ini:** Di 12 fungsi mutasi `sertifikat_eksternal_service.py`, audit memanggil `from services.audit_service import log_audit` (fungsi tak pernah ada; nama asli `record_audit`) yang `ImportError`-nya ditelan `except Exception: pass`. Pada `save_agenda` (`L825-L837`), `db.commit()` dipanggil di `L825` sebelum `record_audit("BUAT_RESERVASI", ..., db=db)` di `L830` tanpa commit kedua sehingga baris audit otomatis di-rollback saat sesi ditutup.
- **Akar Masalah & Dampak:** Nol jejak audit terekam untuk seluruh pengajuan reservasi baru maupun seluruh operasi CRUD/regenerasi/revokasi Sertifikat Eksternal & Template (pelanggaran kepatuhan audit).
- **Arah Solusi (1 kalimat):** Ganti 12 pemanggilan `log_audit` menjadi `record_audit` tanpa `except: pass`, dan pindahkan `record_audit` di `save_agenda` sebelum `db.commit()`.

#### `[F-12][P0][BUG/ARCH]` Crash Runtime 100% pada Upload PDF Eksternal (`NameError`) & Tool Audit AI Copilot (`ValueError`)
- **Lokasi:** `services/sertifikasi_service.py:L1478-L1518` (`L1500`), `services/ai_tools_registry.py:L1015-L1019`, `services/ai_copilot_service.py:L369`, `services/audit_service.py:L96-L116`
- **Fakta Saat Ini:** `upload_sertifikat_eksternal_pdf` (`L1500`) memanggil `record_audit(...)` tanpa meng-import-nya (`NameError` tertangkap di `L1517` → rollback + HTTP 503 palsu `DATABASE_UNAVAILABLE`). Di `ai_tools_registry.py:L1018`, `_tool_get_audit_logs_admin` meng-unpack `rows, total = list_audit(...)` lalu `[r.to_dict() for r in rows]`, padahal `list_audit` mengembalikan `dict` 5-key di mana `data` sudah list of dicts; selain itu `ai_copilot_service.py:L369` mengecek flag `can_view_audit` yang tidak pernah diset.
- **Akar Masalah & Dampak:** Unggah PDF sertifikat eksternal lewat `/api/dokumen/unggah-berdasarkan-nama` selalu gagal 100%, dan tool audit log Admin pada AI Copilot selalu crash `ValueError`.
- **Arah Solusi (1 kalimat):** Tambahkan import `record_audit` di `upload_sertifikat_eksternal_pdf`, baca `res["data"]`/`res["total"]` di `_tool_get_audit_logs_admin`, dan selaraskan flag `can_view_audit`.

#### `[F-13][P0][PERF]` Exhaustion Connection Pool PostgreSQL (Sesi DB Ditahan Selama `await` LLM & SMTP)
- **Lokasi:** `controllers/ai_copilot_controller.py:L133-L154,L232-L266`, `services/email_service.py:L50-L125,L751-L785`, `config/database.py:L94-L95`
- **Fakta Saat Ini:** `async def ai_chat` dan `ai_test_connection` menyuntikkan `db: Session = Depends(get_db)` dan menahannya tetap terbuka sepanjang `await run_copilot_chat` / `test_ai_connection` (10–60 detik). `run_daily_email_reminder_scan` (`L751-L785`) juga menahan sesi DB selama loop SMTP + `time.sleep(0.3)` (hingga 45 detik) sambil membuka 4–6 `SessionLocal()` tambahan per email untuk membaca `reservasi.settings` (~240 query/batch).
- **Akar Masalah & Dampak:** Dengan batas pool Vercel `pool_size=3, max_overflow=5` (`config/database.py:L94-L95`), hanya 8 percakapan AI Copilot serentak sudah menghabiskan 100% koneksi DB sehingga seluruh API aplikasi timeout (`QueuePool limit reached`).
- **Arah Solusi (1 kalimat):** Lepaskan sesi DB sebelum `await` panggilan HTTP/SMTP eksternal (buka sesi jangka pendek hanya saat baca/tulis DB) dan muat konfigurasi `Setting` sekali per batch email.

#### `[F-14][P0][BUG/ARCH]` Tabel `jadwal_pelatihan_mingguan` Absen di `init_database()` PostgreSQL + Auto-Seed Demo di Produksi
- **Lokasi:** `config/database.py:L591-L612`, `controllers/sertifikasi_controller.py:L883-L926`, `services/reservasi/bridge_service.py:L130-L134`
- **Fakta Saat Ini:** Pembuatan tabel `JadwalPelatihanMingguan` di `config/database.py:L591-L603` hanya berada pada cabang `sqlite`, terlewat pada cabang PostgreSQL (`L604-L612`), dan tidak ada di Alembic. Satu-satunya pembuatan tabel di PostgreSQL terjadi di `_ensure_jadwal_mingguan_table_and_seed` (`L883-L926`) yang otomatis menyisipkan 3 jadwal demo setiap kali `count() == 0` tanpa cek `is_production()`.
- **Akar Masalah & Dampak:** Pada database PostgreSQL bersih, akses `/api/reservasi/jadwal-bridge` sebelum `/api/pelatihan/jadwal-mingguan` crash `UndefinedTable`; di produksi, jadwal yang dikosongkan Admin langsung terisi ulang data dummy (zombie records).
- **Arah Solusi (1 kalimat):** Masukkan `jadwal_pelatihan_mingguan` ke migrasi Alembic resmi dan batasi auto-seed hanya untuk mode non-produksi/eksplisit demo.

### P1 — High

#### `[F-15][P1][SEC]` IP Spoofing via Leftmost `X-Forwarded-For` Membypass Seluruh Rate-Limit & Audit IP
- **Lokasi:** `services/audit_service.py:L14-L26`
- **Fakta Saat Ini:** Saat `VERCEL` atau `TRUST_PROXY_HEADERS=1`, `_client_ip` membaca `x-forwarded-for` dan mengambil indeks pertama `fwd.split(",")[0]` (`L21-L23`). Fungsi ini dipakai seluruh rate-limit (login, presensi, track, booking, AI Copilot, `/ws`) dan pencatatan `audit_log`.
- **Akar Masalah & Dampak:** Reverse proxy menambahkan IP klien asli di sisi kanan atau di `x-vercel-forwarded-for`/`x-real-ip`; klien dapat mengirim header `X-Forwarded-For` palsu per request untuk melewati seluruh rate-limit per-IP dan memalsukan IP audit.
- **Arah Solusi (1 kalimat):** Gunakan header yang ditimpa edge proxy (`x-vercel-forwarded-for` / `x-real-ip`) atau ambil hop paling kanan di luar jumlah trusted proxy terkonfigurasi.

#### `[F-16][P1][SEC]` Bypass Rate-Limit Login Email >30 Karakter & Enumerasi Akun via `error_code`
- **Lokasi:** `services/auth_service.py:L381-L386,L407-L411`, `controllers/auth_controller.py:L143-L154`, `tests/test_fase0_keamanan_dan_ledger.py:L117-L122`, `tests/test_day1_auth_rbac.py:L29-L40`
- **Fakta Saat Ini:** `record_login_attempt` memotong `nid[:30].upper()` (`L407`), sedangkan `check_login_rate_limit` membandingkan `LoginAttempt.nid == nid.upper()` tanpa pemotongan (`L382`). Selain itu `_authenticate_core` mengembalikan `error_code` berbeda (`NID_NOT_FOUND` vs `INVALID_PASSWORD` vs `ACCOUNT_INACTIVE`), sementara test keamanan `test_a07` hanya mengecek kesamaan `message` (false confidence).
- **Akar Masalah & Dampak:** Login memakai `email_korporat` >30 karakter tidak pernah terkena lockout 5× per-NID, dan enumerasi NID valid dapat dilakukan deterministik lewat `detail.error_code`.
- **Arah Solusi (1 kalimat):** Normalisasi kunci lockout identik (hash/potong `[:30]`) pada pencatatan maupun pengecekan dan satukan seluruh kegagalan login ke satu `error_code` generik (`INVALID_CREDENTIALS`).

#### `[F-17][P1][SEC]` Exfiltrasi `SMTP_PASSWORD` & SSRF Port Scanning via `POST /api/settings/test-email`
- **Lokasi:** `controllers/reservasi/setting_controller.py:L247-L268`, `services/reservasi/email_service.py:L122-L138,L315-L325`
- **Fakta Saat Ini:** `POST /api/settings/test-email` menerima `host` dan `port` bebas tanpa blokir IP privat/loopback. Jika `password` kosong atau `"********"`, `get_smtp_config(override)` (`L133-L138`) tetap memakai `SMTP_PASSWORD` asli dari `.env`/DB lalu memanggil `server.login()` (`L323`) ke host pilihan pemanggil dan mengembalikan pesan error mentah.
- **Akar Masalah & Dampak:** Admin Reservasi (atau sesi terkompromi) dapat mengarahkan `host` ke server SMTP miliknya untuk menangkap plaintext `SMTP_PASSWORD` dari `.env`/DB serta memindai port TCP internal server.
- **Arah Solusi (1 kalimat):** Jangan pernah menyuntikkan password tersimpan bila `host` override berbeda dari host tersimpan, dan terapkan validasi anti-SSRF pada host/port SMTP.

#### `[F-18][P1][SEC]` Unauthenticated Email Bombing, Kuota Gmail Exhaustion, & Log Injection di `/api/contact/send`
- **Lokasi:** `controllers/reservasi/setting_controller.py:L104-L111,L541-L579`, `services/reservasi/email_service.py:L223-L231`
- **Fakta Saat Ini:** `POST /api/contact/send` sepenuhnya publik tanpa autentikasi, tanpa rate-limit, tanpa honeypot, dan tanpa `max_length` pada `ContactMessageRequest`. Setiap panggilan langsung menjadwalkan pengiriman email Gmail/SMTP di background serta menulis field input ke `writable/logs/email_notifications.log` tanpa sanitasi newline.
- **Akar Masalah & Dampak:** Penyerang anonim dapat menghabiskan kuota kirim Gmail harian (500 email/hari), melumpuhkan notifikasi resmi TDC, serta memalsukan entri log notifikasi.
- **Arah Solusi (1 kalimat):** Terapkan rate-limit ketat per-IP, honeypot, batas panjang input Pydantic, dan sanitasi `\r`/`\n` sebelum logging pada `/api/contact/send`.

#### `[F-19][P1][SEC]` Kebocoran PII Massal di Endpoint Publik Reservasi (`display/agenda`, `check-availability`, `track`)
- **Lokasi:** `controllers/reservasi/agenda_controller.py:L261-L335,L548-L584,L609-L614`
- **Fakta Saat Ini:** `GET /api/display/agenda` (publik tanpa auth) mengembalikan `pic_nama`, nomor HP/WA mentah `pic_kontak`/`person` (`L328-L330`), dan `details` seluruh agenda approved. `check-availability` (`L572-L582`) membocorkan `agenda_nama` & `pic_nama` agenda Pending, dan `track` (`L611-L613`) mengizinkan pencarian wildcard `ilike` pada nomor HP/nama PIC.
- **Akar Masalah & Dampak:** Scraping massal nomor WhatsApp, nama lengkap, dan agenda internal pegawai PLN NPS dari internet tanpa login (berlawanan dengan kebijakan masking di `track_agenda`).
- **Arah Solusi (1 kalimat):** Hapus `pic_kontak` dan detail internal dari `/api/display/agenda`, samarkan data agenda Pending di endpoint publik, dan batasi pencarian anonim `/api/agenda/track` pada kode reservasi spesifik.

#### `[F-20][P1][SEC]` Role `staff` Dapat Menonaktifkan Akun `admin` via Soft-Delete Pegawai
- **Lokasi:** `controllers/master_controller.py:L421-L460`
- **Fakta Saat Ini:** `DELETE /api/pegawai/{id_pegawai}` (`L434`) dan `POST /api/pegawai/bulk-delete` (`L448`) mengizinkan `require_admin_or_staff`, dan `_soft_delete_pegawai` (`L427-L430`) langsung menyetel `User.is_active = 0` tanpa memeriksa apakah akun target ber-role `admin`.
- **Akar Masalah & Dampak:** Akun `staff` dapat mengunci keluar (`DoS`) seluruh Administrator TDC dengan melakukan soft-delete terhadap record `Pegawai` milik Admin.
- **Arah Solusi (1 kalimat):** Tolak penghapusan pegawai yang terhubung ke akun `admin` apabila pemanggil bukan `admin`.

#### `[F-21][P1][BUG/ARCH]` Bypass Cek Bentrok Multi-Hari, TOCTOU Double-Booking, Duplikasi `agenda_kode`, & Fail-Open Rate Limiter
- **Lokasi:** `controllers/reservasi/agenda_controller.py:L163-L258,L778-L798,L886-L911`, `services/reservasi/bridge_service.py:L193-L233`, `services/state_backend.py:L245-L274`, `models/tdc_reservasi.py:L49,L63,L162`
- **Fakta Saat Ini:** `_validate_datetime_range` (`L181`) melewatkan validasi jam jika `d_end > d_start`; `check_room_conflict` (`L220-L221`) mengembalikan `None` saat waktu tak valid, dan multi-hari dengan `waktu > waktu_selesai` melewati uji overlap `L254`. `update_agenda` (`L908`) memanggil `check_room_conflict` tanpa `_lock_room_row`; `agenda_kode`, `id_jadwal_pelatihan`, dan `Setting.setting_variable` tidak `UNIQUE`; `bridge_service.py` membandingkan string waktu mentah dan mengabaikan Pending; `check_and_increment_rate_limit` (`state_backend.py:L248-L274`) fail-open (`return True`) saat race `INSERT` memicu `IntegrityError`.
- **Akar Masalah & Dampak:** Double-booking ruangan bisa terjadi sengaja maupun konkuren, kode reservasi/setting terduplikasi, dan rate-limiter DB jebol saat burst paralel antar instance.
- **Arah Solusi (1 kalimat):** Validasi ketat jam pada semua rentang tanggal, kunci baris ruangan di `update_agenda` + tambahkan `UNIQUE`/`EXCLUDE` DB, dan pakai atomic upsert `ON CONFLICT` pada `SecurityRateLimit`.

#### `[F-22][P1][SEC]` State-Changing Backup via HTTP `GET` (CSRF), Ephemeral `/tmp` Vercel, & Snapshot Tak Lengkap
- **Lokasi:** `controllers/reservasi/backup_controller.py:L37-L139`, `services/backup_monitoring_service.py:L80-L84,L152-L227`, `controllers/reservasi/agenda_controller.py:L1136-L1166`, `services/rbac_middleware.py:L75,L96-L102`, `config/paths.py:L17-L39`
- **Fakta Saat Ini:** `GET /api/backup/run` (`L38`) & `GET /backup/download` (`L123`) membuat file snapshot baru di disk tanpa cek CSRF (GET dibebaskan di `rbac_middleware.py:L101`) dan tanpa `record_audit`. Seluruh backup & export Excel menulis ke `WRITABLE_DIR` (`/tmp` ephemeral di Vercel) lalu memberi URL unduh terpisah tanpa rotasi file. Snapshot reservasi (`L45-L104`) kehilangan tabel `PresensiPeserta`, `PresensiMedia`, `SlideshowMedia`, dan kolom extended.
- **Akar Masalah & Dampak:** CSRF GET memicu disk/DB DoS; alur `create` → `download` gagal `404` lintas instance serverless; disk tumbuh tak terbatas; dan backup reservasi tidak cukup untuk pemulihan bencana.
- **Arah Solusi (1 kalimat):** Ubah pembuatan backup khusus ke `POST` dengan CSRF + audit, kirim berkas backup/export langsung secara streaming (atau Object Storage), lengkapi tabel snapshot, dan pasang retensi.

#### `[F-23][P1][SEC]` WebSocket `/ws`: Token di Query String, Tanpa `_live_account`, & Dual-Role Privilege Confusion
- **Lokasi:** `main.py:L312-L343`, `services/reservasi/realtime.py:L20-L114`, `controllers/reservasi/agenda_controller.py:L616-L618,L1058`
- **Fakta Saat Ini:** `/ws` menerima JWT lewat `?token=` (`L316`), tidak memvalidasi `Origin`, tidak memanggil `_live_account()` maupun `_enrich_reservasi_claims()`, dan menentukan `tier="privileged"` hanya dari `payload["role"]` (role Monitoring). Event `reservation_approved` menyiarkan `presensi_token` ke seluruh klien `privileged` (`agenda_controller.py:L1058`). `track_agenda` (`L616-L618`) juga memakai `role` Monitoring alih-alih `reservasi_role`.
- **Akar Masalah & Dampak:** JWT terekam di access log; akun nonaktif/diturunkan/ganti password tetap menyadap event internal + `presensi_token` hingga 12 jam; role dual-portal salah diklasifikasikan.
- **Arah Solusi (1 kalimat):** Hapus `?token=` query string (pakai cookie HttpOnly/ticket singkat), validasi header `Origin`, dan jalankan `_live_account` + cek `reservasi_role` pada handshake `/ws` & `track_agenda`.

#### `[F-24][P1][SEC]` Bug `state?.user` & Kebocoran Gemini API Key Lintas-Akun di `localStorage`
- **Lokasi:** `public/js/features/sertifikat_eksternal.js:L76-L92,L131,L1822`, `public/js/core/store.js:L2-L5`, `public/js/core/session.js:L298-L308`
- **Fakta Saat Ini:** `getUserGeminiStorageKey()` membaca `state?.user` padahal nama properti store adalah `state.currentUser` (`store.js:L4`). Akibatnya seluruh user menyimpan kunci pribadi di satu key `localStorage` sama (`pln_tdc_gemini_api_key_default_user`), dan `doLogout()` (`session.js:L300-L308`) tidak pernah menghapus key tersebut.
- **Akar Masalah & Dampak:** Pada komputer/browser bersama, API Key Google Gemini milik Pengguna A otomatis termuat ke input `#extUserGeminiApiKey` Pengguna B (lengkap tombol eye-toggle) serta rentan dicuri bila terjadi XSS.
- **Arah Solusi (1 kalimat):** Ganti `state?.user` menjadi `state?.currentUser`, pindahkan penyimpanan API key pribadi ke `sessionStorage`, dan hapus pada saat logout.

#### `[F-25][P1][SEC]` Broken Email Iframe Sandbox (`allow-same-origin` + `allow-scripts`) & Unvalidated Copilot Redirect
- **Lokasi:** `public/js/features/email.js:L146-L158` (`L156`), `frontend_tdc_public/assets/js/tdc_copilot.js:L737-L768,L1141`
- **Fakta Saat Ini:** Pratinjau template email merender `srcdoc` dengan `sandbox="allow-popups allow-popups-to-escape-sandbox allow-same-origin allow-top-navigation-by-user-activation allow-scripts"` (`email.js:L156`). Di `tdc_copilot.js:L767`, `executeUiAction` mengeksekusi `window.location.href = action.url || '/'` atas data respons LLM / `localStorage` (`L1141`) tanpa validasi protokol atau origin.
- **Akar Masalah & Dampak:** Kombinasi `allow-same-origin` + `allow-scripts` meniadakan isolasi sandbox sehingga isi iframe bisa mengakses `window.parent` & `pln_csrf_token`; `action.url` berisiko DOM XSS (`javascript:`) atau open redirect.
- **Arah Solusi (1 kalimat):** Hapus `allow-scripts` dan `allow-same-origin` dari iframe pratinjau email, serta validasi `action.url` hanya menerima path relatif same-origin `/...`.

#### `[F-26][P1][SEC]` Excel/CSV Formula Injection di Seluruh Endpoint Export `.xlsx`/`.csv`
- **Lokasi:** `controllers/bulk_import_controller.py:L322-L372`, `controllers/sertifikat_eksternal_controller.py:L289-L303`, `controllers/reservasi/agenda_controller.py:L1088-L1133`, `services/reservasi/presensi_service.py:L737-L812`, `services/bulk_audit_service.py:L611-L656`, `services/sertifikasi_service.py:L1638-L1681`
- **Fakta Saat Ini:** Seluruh generator export Excel dan CSV menulis input pengguna (`nama_lengkap`, `judul_sertifikasi`, `agenda_nama`, `nama_peserta`, `unit_bidang`, `no_hp`) langsung ke sel tanpa menetralisir awalan formula (`=`, `+`, `-`, `@`, `\t`, `\r`).
- **Akar Masalah & Dampak:** Ketika Admin/Manajemen membuka laporan `.xlsx`/`.csv` (yang memuat input dari form publik reservasi/presensi) di Microsoft Excel, formula berbahaya dapat dieksekusi di workstation klien.
- **Arah Solusi (1 kalimat):** Buat helper sanitasi sel Excel/CSV terpusat yang memberi prefiks `'` pada string berawalan `=`, `+`, `-`, `@`, `\t`, atau `\r` di seluruh eksportir.

#### `[F-27][P1][SEC]` SMTP Header Injection, Path Traversal Outbox, & Akumulasi PII di `storage/email_outbox/`
- **Lokasi:** `services/email_service.py:L194-L206,L405-L424,L474-L481,L567-L568`
- **Fakta Saat Ini:** `build_message` (`L408-L418`) menyusun header `Subject`/`From`/`To`/`Cc` tanpa membuang `\r`/`\n` dari data dinamis. `outbox_name` (`L567`) menyusun nama file dari `nid` dan `kode_sertifikasi` tanpa sanitasi path separator, lalu selalu menulis HTML berisi PII ke `storage/email_outbox/` bahkan saat kirim live SMTP/OAuth tanpa rotasi (29 berkas menumpuk).
- **Akar Masalah & Dampak:** Risiko injeksi header email, penulisan berkas di luar direktori outbox, dan akumulasi PII pegawai secara permanen di disk.
- **Arah Solusi (1 kalimat):** Strip `\r`/`\n` pada seluruh header email, sanitasi `os.path.basename` untuk nama file outbox, dan tulis outbox disk hanya pada mode simulasi dengan kebijakan retensi.

#### `[F-28][P1][BUG/ARCH]` Schema Drift 14 Tabel di Luar Alembic & `ACCESS EXCLUSIVE` Cold-Start Lock
- **Lokasi:** `config/database.py:L139-L263,L402-L674`, `migrations/versions/0001_baseline.py`–`0003_fase4_pln_disc2.py`, `database_schema.sql:L1-L745`
- **Fakta Saat Ini:** 14 dari 27 tabel ORM serta 15+ kolom/index baru (`pelatihan.nomor_sertifikat`, `sertifikat_eksternal.qr_token` unique, `audit_log.nid`, `dokumen.id_pegawai`, `agenda.id_jadwal_pelatihan`) berada di luar Alembic (dan `database_schema.sql` tertinggal di `0002`). Di `run_migrations()` (`L235-L237`), fast-path meng-hardcode `"0003_fase4"` namun tetap menjalankan `ALTER TABLE DROP/ADD CONSTRAINT` + ~18 `ALTER TABLE` di setiap cold start tanpa advisory lock (`except: pass`).
- **Akar Masalah & Dampak:** Cold start paralel serverless dapat memicu antrean lock `ACCESS EXCLUSIVE`/deadlock di Neon PostgreSQL, memperpanjang cold start, dan menimbulkan perbedaan skema diam-diam antara DB baru dan DB lama.
- **Arah Solusi (1 kalimat):** Konsolidasikan seluruh 27 tabel, kolom, dan index ke migrasi Alembic `0004` dan hentikan eksekusi DDL otomatis pada cold start runtime.

#### `[F-29][P1][BUG/ARCH]` SQLite Tanpa `PRAGMA foreign_keys=ON`, `journal_mode=WAL`, & `busy_timeout`
- **Lokasi:** `config/database.py:L69-L70,L110,L113-L116`
- **Fakta Saat Ini:** Engine SQLite dibuat hanya dengan `connect_args={"check_same_thread": False}` tanpa `@event.listens_for(engine, "connect")` untuk menyetel `PRAGMA foreign_keys=ON`, `journal_mode=WAL`, dan `busy_timeout`.
- **Akar Masalah & Dampak:** Seluruh FK dan `ON DELETE CASCADE` tidak pernah ditegakkan selama development dan `pytest` (menyembunyikan bug referensial hingga gagal di PostgreSQL produksi), serta akses paralel lokal cepat terkena `OperationalError: database is locked`.
- **Arah Solusi (1 kalimat):** Daftarkan event listener koneksi SQLite untuk selalu mengaktifkan `PRAGMA foreign_keys=ON`, `PRAGMA journal_mode=WAL`, dan `PRAGMA busy_timeout=5000`.

#### `[F-30][P1][PERF]` Blocking Synchronous I/O & Heavy CPU di Dalam `async def` Route Handlers
- **Lokasi:** `controllers/bulk_import_controller.py:L250-L280`, `controllers/master_controller.py:L285-L306`, `controllers/sertifikasi_controller.py:L235-L265,L344-L368,L526-L654,L776-L806`, `controllers/sertifikat_eksternal_controller.py:L209-L218,L405-L439,L542-L563`, `controllers/reservasi/presensi_controller.py:L286-L428`, `services/ai_copilot_service.py:L145,L289,L703,L801`
- **Fakta Saat Ini:** Banyak route `async def` mengeksekusi operasi sinkron berat langsung di event loop single-thread asyncio: query SQLAlchemy sync, openpyxl, PyMuPDF (`optimize_pdf` hingga 5 iterasi / render 300 DPI), PIL resize, sync `httpx.Client(timeout=15)`, `socket.getaddrinfo`, serta `_refresh_certificates_for_template`.
- **Akar Masalah & Dampak:** Satu proses upload/import/render PDF membekukan seluruh request konkuren dan heartbeat WebSocket `/ws` pada worker yang sama.
- **Arah Solusi (1 kalimat):** Ubah handler sinkron menjadi `def` (agar dijalankan di threadpool FastAPI) atau bungkus panggilan blocking di dalam `async def` menggunakan `starlette.concurrency.run_in_threadpool`.

#### `[F-31][P1][PERF]` Unbounded `await file.read()` ke RAM & Ketiadaan Proteksi Zip/Image/PDF-Bomb
- **Lokasi:** `controllers/bulk_import_controller.py:L264-L278`, `controllers/master_controller.py:L297-L299`, `controllers/sertifikasi_controller.py:L95-L102,L798`, `controllers/sertifikat_eksternal_controller.py:L214,L416-L423,L553`, `services/import_service.py:L322-L324`, `services/sertifikat_eksternal_service.py:L1376-L1408,L3318-L3320`
- **Fakta Saat Ini:** Seluruh endpoint upload memanggil `await file.read()` penuh ke memori sebelum cek ukuran — bahkan tanpa batas ukuran sama sekali di `import_excel_preview`, `bulk_audit_check`, `parse_external_csv`, `upload_template_design`, dan `auto_detect_template_layout_config`. Excel dimaterialisasi penuh sebelum cek `MAX_ROWS` tanpa cek rasio ZIP/magic bytes `PK`, dan render PDF 300 DPI + `PIL.Image.open` tidak membatasi dimensi halaman/piksel.
- **Akar Masalah & Dampak:** Unggahan berkas besar, `.xlsx` zip-bomb, PNG decompression-bomb, atau PDF MediaBox raksasa langsung memicu lonjakan RAM ekstrem dan OOM-kill worker.
- **Arah Solusi (1 kalimat):** Buat helper pembacaan upload chunked dengan batas ketat (4–5 MB) sebelum masuk RAM, verifikasi magic bytes, serta batasi rasio dekompresi ZIP, `MAX_IMAGE_PIXELS`, dan ukuran halaman PDF.

#### `[F-32][P1][PERF]` Extra `SessionLocal()` Tanpa Cache per Request Auth (`_enrich_reservasi_claims`)
- **Lokasi:** `services/rbac_middleware.py:L45-L72,L148,L172,L333`
- **Fakta Saat Ini:** `get_current_user` (`L172`) dan `get_tdc_user_optional` (`L333`) selalu memanggil `_enrich_reservasi_claims(payload)` yang membuka `SessionLocal()` baru dan meng-query `reservasi.portal_user_access` tanpa cache di setiap request terautentikasi (di luar `_live_account` yang sudah ber-TTL 20s).
- **Akar Masalah & Dampak:** Setiap panggilan API yang juga memakai `Depends(get_db)` memicu 2–3 koneksi/round-trip DB; pada Neon PostgreSQL (20–80ms/round-trip), ini menggandakan latensi seluruh aplikasi dan boros connection pool.
- **Arah Solusi (1 kalimat):** Gabungkan pembacaan `PortalUserAccess` ke dalam cache `_LIVE_CACHE` per `id_user` (satu query `JOIN` saat miss) dengan invalidasi eksplisit saat role/akses diubah.

#### `[F-33][P1][PERF]` Pola N+1 Query Meluas di Sertifikasi, Pelatihan, Bulk ZIP, Ellipse, Agenda, User, & AI Tools
- **Lokasi:** `services/sertifikasi_service.py:L283-L287,L806-L807,L1570-L1635,L1736-L1795`, `services/bulk_audit_service.py:L695-L714`, `services/ellipse_sync_service.py:L239,L319`, `services/ai_tools_registry.py:L689-L728,L841-L846,L992-L996`, `controllers/reservasi/agenda_controller.py:L400-L402`, `controllers/user_controller.py:L74-L77`, `controllers/master_controller.py:L427,L454-L457`
- **Fakta Saat Ini:** `query_sertifikasi`, `list_pelatihan`, `build_*_bulk_zip`, dan `sync_ellipse_master_sdm` tidak meng-eager-load `Pegawai.jabatan`; `list_agenda`, `list_users`, `get_registered_accounts`, dan `tdc_user_controller` tidak meng-eager-load `User.pegawai`; tool Copilot tidak meng-eager-load `master_jenis`/`pegawai`; dan seluruh builder ZIP memanggil `read_dokumen()` satu per satu di dalam loop.
- **Akar Masalah & Dampak:** Ratusan query sekuensial dalam satu request menyebabkan latensi multi-detik hingga timeout serverless 10–60 detik pada koneksi remote Neon PostgreSQL.
- **Arah Solusi (1 kalimat):** Terapkan `joinedload` berantai (`Sertifikasi.pegawai -> Pegawai.jabatan`, `User.pegawai`, `master_jenis`) dan batch query `Dokumen.id_dokumen.in_(...)` di seluruh endpoint daftar, sync, dan export.

#### `[F-34][P1][PERF]` Algoritma `O(M × 82.989)` Bulk Audit + 28,5 MB JSON RAM + Dead Query `Pelatihan`
- **Lokasi:** `services/ftp_catalog_service.py:L94-L125,L171-L190`, `services/bulk_audit_service.py:L317-L397`
- **Fakta Saat Ini:** `synology_ftp_catalog.json` (28,49 MB, 82.989 file) dimuat penuh sebagai list of dicts di RAM (~100+ MB per worker) tanpa indeks. `run_bulk_audit_check` (`L387-L396`) melakukan linear scan penuh 82.989 item untuk setiap peserta `M` (200 peserta = 16,6 juta substring check) + linear scan `peg_by_name` (`L358-L361`) di dalam `async def`, serta memuat seluruh tabel `Pelatihan` (`lat_by_peg`, `L325-L342`) yang tidak pernah dipakai.
- **Akar Masalah & Dampak:** Lonjakan CPU 100%, RAM tinggi per worker, dan pembekuan event loop hingga timeout saat audit massal daftar peserta.
- **Arah Solusi (1 kalimat):** Hapus dead query `Pelatihan`, pindahkan eksekusi ke threadpool, dan bangun indeks terbalik token/NID (atau tabel DB terindeks) agar pencarian katalog FTP berjalan `O(1)`–`O(log N)`.

#### `[F-35][P1][PERF]` Memory Amplification OOM Backup Monitoring (`SELECT *` BYTEA), Bootstrap, & Bulk ZIP
- **Lokasi:** `services/backup_monitoring_service.py:L160-L199`, `controllers/db_viewer_controller.py:L83`, `services/sertifikasi_service.py:L947-L951,L1395,L1542-L1871`, `controllers/sertifikasi_controller.py:L146-L157`, `controllers/reservasi/agenda_controller.py:L264-L269,L1149`, `controllers/reservasi/dashboard_controller.py:L35,L73`
- **Fakta Saat Ini:** `create_monitoring_backup` menjalankan `SELECT * FROM "dokumen"` dan `"template_sertifikat_eksternal"` meskipun `include_pdfs=False` (`L167`), menarik seluruh blob BYTEA dari Neon sebelum dibuang lalu menahan JSON+base64+bytes (4–5× amplifikasi) serentak di RAM. `match_pdf_filename` memuat seluruh tabel `sertifikat_eksternal` untuk setiap 1 PDF yang diunggah; `build_*_bulk_zip` membuat 1 `openpyxl.Workbook()` per item di satu `BytesIO` tanpa batas; dan `/api/bootstrap`, `/api/display/agenda`, serta `/api/dashboard/analytics` memuat seluruh tabel tanpa batas/rentang tanggal.
- **Akar Masalah & Dampak:** Egress Neon masif dan OOM crash pada dataset/PDF yang terus bertumbuh.
- **Arah Solusi (1 kalimat):** Proyeksi kolom eksplisit tanpa BYTEA saat `include_pdfs=False` + streaming gzip writer, batasi/paginasi endpoint daftar/ZIP/analytics, dan pindahkan filter tanggal/tahun ke SQL.

#### `[F-36][P1][PERF]` Badai Request `403` Login & DOM Thrashing + 2 API Call/Keystroke Dashboard
- **Lokasi:** `public/js/core/session.js:L205-L258`, `views/reservasi/index.html:L10670-L10688`, `views/index.html:L270,L403-L1392`, `public/js/features/dashboard.js:L243-L254`, `public/js/features/audit.js:L187-L233`
- **Fakta Saat Ini:** Di produksi, `/api/auth/registered-accounts` mengembalikan `403`, tetapi flag `accountsLoaded` hanya diset `true` saat `200`, sehingga setiap huruf yang diketik di kolom login menembak 1 request `403`. Di `/monitoring`, `#mainTableSearch` mengikat `renderDashboard` tanpa debounce: setiap 1 huruf men-teardown seluruh dashboard (4 tabel + 2 SVG) dan menembak 2 API audit (`/actors` & `/aktivitas-pengguna`); 9 input pencarian lain juga tanpa debounce.
- **Akar Masalah & Dampak:** Mengetik 10–12 karakter memicu 11–24 HTTP request percuma, log noise/rate-limit, serta UI lag parah pada tabel besar.
- **Arah Solusi (1 kalimat):** Tandai `accountsLoaded = true` saat menerima `403`/nonaktifkan di produksi, pisahkan filter `detailTable()` dari `renderDashboard()`/`loadDashboardActivityFeed()`, dan pasang debounce 250ms di seluruh search input.

#### `[F-37][P1][PERF]` Amplifikasi Polling 20 Detik Permanen di Vercel Serverless (Publik & Control Room)
- **Lokasi:** `views/reservasi/dashboard.html:L8529-L8597,L6412`, `views/reservasi/index.html:L11530-L11592,L9234`, `controllers/reservasi/agenda_controller.py:L261-L271,L661-L736`
- **Fakta Saat Ini:** Karena Vercel serverless tidak mendukung koneksi WebSocket persisten, setelah 2 kali gagal reconnect kedua halaman otomatis masuk `startPollingFallback()` setiap 20 detik: pengunjung publik anonim di `/` menembak `/api/display/agenda` + `/api/agenda/matrix` (keduanya tanpa TTL cache), sementara `/dashboard` menembak `/api/agenda?limit=1000` + `/api/dashboard` + `/api/agenda` kedua secara paralel, ditambah `setInterval` 1 detik pada Vue 550 KB.
- **Akar Masalah & Dampak:** Pengurasan kuota eksekusi Vercel Serverless dan compute Neon secara eksponensial (360+ req/jam per tab publik).
- **Arah Solusi (1 kalimat):** Matikan polling otomatis untuk pengunjung publik anonim di `/`, deduplikasi panggilan `/api/agenda` di `/dashboard` dengan interval lebih longgar (60–120 detik) + ETag/TTL cache, dan isolasi jam live dari root Vue.

#### `[F-38][P1][PERF]` Bloat Aset & Duplikasi Masif (25,9 MB Statis, 19 MB di Lambda, 1,1 MB Monolit, 450 KB Vendor Mati)
- **Lokasi:** `vercel.json:L6-L23`, `.vercelignore:L1-L19`, `main.py:L151-L158,L228-L229,L367-L422`, `views/reservasi/index.html:L26-L28,L8568-L8577`, `views/reservasi/dashboard.html:L15-L20,L5485-L5510`, `frontend_tdc_public/`, `public/`
- **Fakta Saat Ini:** `vercel.json:L15` mem-bundle seluruh `frontend_tdc_public/**` (19 MB: 3,73 MB `.map`, 3,33 MB unminified/SCSS, 3,06 MB font legacy, 1,92 MB `tdc_logo.png` mati, 31 logo partner yatim) ke fungsi `@vercel/python` (bukan `@vercel/static`), melewatkan `data/baseline_demo_snapshot.json.gz`, dan `.vercelignore` tidak mengabaikan `data/uji/` (14,4 MB) maupun `synology_ftp_catalog.json` (28 MB). Tiga mount `main.py:L155-L158` (`/css`, `/img`, `/exports`), 2,1 MB `public/assets/images/partners/`, dan 2,07 MB `public/bg_login.jpg` 100% yatim. `views/reservasi/{index,dashboard}.html` (1,1 MB, `no-cache`) memuat ~450 KB vendor mati (`quill`, `pusher`, `vue-carousel`, `vue-masonry`, `anime`, `vuejs-paginate`), dan `_asset_version()` melakukan `os.walk`+`os.stat` tiap request HTML non-Vercel.
- **Akar Masalah & Dampak:** Cold-start lambat, risiko melampaui batas ukuran Lambda Vercel, TTFB/LCP berat, serta utang sinkronisasi file duplikat.
- **Arah Solusi (1 kalimat):** Sajikan seluruh statis lewat `@vercel/static`/CDN, hapus `.map`/vendor mati/mount & file yatim, ekstrak CSS/JS monolit ke berkas ter-cache, lengkapi `.vercelignore`, dan cache `_asset_version()` saat startup.

#### `[F-39][P1][SEC]` Hardcoded Path & Password Plaintext Lemah pada Skrip Migrasi Neon
- **Lokasi:** `scripts/migrate_tdc_sqlite_to_neon.py:L16,L33,L52-L55,L71-L81`
- **Fakta Saat Ini:** Skrip memuat `.env` produksi langsung (`L16`), meng-hardcode path workstation developer `SQLITE_SOURCE = "/home/dapp/..."` (`L33`), dan menanam password plaintext lemah (`"12345678"`, `"user1234"`, `"tdcpln2026"`) untuk 8 akun termasuk dual superadmin `ADMIN` & `99241005` (`L73-L80`).
- **Akar Masalah & Dampak:** Karena bukan `"pln12345"`, akun-akun tersebut lolos dari blokir `DEFAULT_PASSWORD_BLOCKED` di produksi; siapa pun yang membaca repo dapat mencoba kredensial itu terhadap Neon bila migrasi pernah dijalankan.
- **Arah Solusi (1 kalimat):** Hapus seluruh password dan path absolut hardcoded dari skrip migrasi (wajibkan argumen CLI/env + generate password acak kuat) dan rotasi akun migrasi di Neon.

#### `[F-40][P1][SEC]` SQL Arbitrer di `db_cli.py` & Mutasi DB `.env` Produksi Tanpa Guard pada Skrip CLI
- **Lokasi:** `db_cli.py:L67-L100`, `scripts/seed_comprehensive_demo.py:L29,L43-L67,L294`, `manage_users.py:L114-L126,L150-L189`
- **Fakta Saat Ini:** `db_cli.py` menginterpolasi nama tabel langsung (`SELECT * FROM {table_name}`, `L80`) dan mengeksekusi query mentah `text(query_str)` (`L94`) terhadap `DATABASE_URL` `.env` tanpa read-only maupun konfirmasi. `seed_comprehensive_demo.py` (`L44-L67`) langsung menjalankan `DELETE`/`INSERT` ke `SessionLocal()` tanpa cek `is_production()`, dan `manage_users.py --otomatis` (`L114, L150`) memutasi `CLOUD_POSTGRESQL` tanpa `_confirm_write()` sambil mencetak password plaintext ke stdout.
- **Akar Masalah & Dampak:** Risiko tinggi kerusakan/penghapusan data produksi Neon tak disengaja saat developer menjalankan skrip lokal dengan `.env` produksi aktif.
- **Arah Solusi (1 kalimat):** Tambahkan guard `is_production()` + konfirmasi interaktif wajib pada semua CLI mutasi, batasi `db_cli.py` ke transaksi read-only + whitelist tabel, dan redaksi output password.

#### `[F-41][P1][BUG/ARCH]` Isolasi Test (`_isolated_env.py`) Tidak Hermetic & E2E Playwright Usang Gagal 100%
- **Lokasi:** `tests/_isolated_env.py:L22-L45`, `tests/e2e/smoke_playwright.py:L55-L63`, `tests/test_security_hardening.py:L154`, `tests/test_tdc_catalog_cms_slideshow.py:L51-L58`
- **Fakta Saat Ini:** `_isolated_env.py` hanya mengisolasi `DATABASE_URL` tanpa mengarahkan `WRITABLE_DIR`, `EMAIL_OUTBOX_DIR`, maupun direktori media unggah, sehingga eksekusi test menumpuk 21 snapshot di `writable/backups/`, 371 baris log simulasi, 29 HTML di `storage/email_outbox/`, dan `.jpg` untracked di `frontend_tdc_public/images/rooms/`. Sementara `smoke_playwright.py:L55-L63` masih membuka `/` untuk mencari `#loginNid` (yang telah pindah ke `/monitoring`).
- **Akar Masalah & Dampak:** Setiap run test mengotori workspace produksi/tracked folder, dan seluruh suite E2E Playwright langsung gagal timeout pada langkah pertama tanpa memverifikasi `/` maupun `/monitoring`.
- **Arah Solusi (1 kalimat):** Arahkan seluruh direktori tulis ke `TemporaryDirectory` di `_isolated_env.py` dan perbarui `smoke_playwright.py` agar menguji `/monitoring`, `/`, `/dashboard`, serta `/presensi/{token}`.

#### `[F-42][P1][HYGIENE]` Bloat ~76 MB File Non-Code Ter-Track di Git & 283 MB Working Tree Root
- **Lokasi:** Root repo & `git ls-files` (`synology_ftp_catalog.json`, `Template desain sertifikat.png`, `*.pdf`, `*.docx`, `Pesan_WA_*.txt`, `transkrip_diskusi_lengkap.txt`, `diagram_aset/`, `data/uji/` vs `data_uji/`)
- **Fakta Saat Ini:** ~76 MB berkas biner/non-kode ter-track permanen di Git (`.git` 51 MB), termasuk `synology_ftp_catalog.json` (28 MB), PDF/DOCX laporan/presentasi (19,5 MB), transkrip diskusi, dan 6 file `Pesan_WA_*.txt`. Di working tree root (283 MB) terdapat 3 audio `.m4a` (155 MB), 3 `.zip` (62 MB), lockfile Word `~$*.docx`, dan duplikasi `data/uji/` vs `data_uji/` (37,4 MB).
- **Akar Masalah & Dampak:** Clone/CI lambat, risiko kebocoran catatan internal/chat WA, dan membebani proses packaging.
- **Arah Solusi (1 kalimat):** Keluarkan artefak presentasi, dokumen, transkrip WA, dan katalog besar dari pelacakan Git (simpan di object storage/release asset) serta hapus duplikasi `data/uji/` vs `data_uji/`.

### P2 — Medium

#### `[F-43][P2][SEC]` Endpoint `/api/jabatan` Tanpa Auth, Denylist `/api/setting` Rapuh, & Cron Terbuka Non-Prod
- **Lokasi:** `controllers/master_controller.py:L113-L124`, `controllers/reservasi/setting_controller.py:L113-L129,L189-L230`, `controllers/email_controller.py:L21-L35`
- **Fakta Saat Ini:** `GET /api/jabatan` & `/api/jabatan/{id}` tidak memiliki dependency auth. `GET /api/setting` publik menyaring rahasia via denylist 5 prefix sementara `POST /api/settings/save` menerima key bebas. `verify_cron_secret` melewati autentikasi bila `CRON_SECRET` kosong di luar `APP_ENV=production`.
- **Akar Masalah & Dampak:** Struktur organisasi terekspos publik, secret setting baru di luar 5 prefix otomatis bocor, dan cron (termasuk purge foto presensi) bisa dipicu anonim bila env prod lupa disetel.
- **Arah Solusi (1 kalimat):** Pasang `require_any_authenticated` di `/api/jabatan`, ganti denylist `/api/setting` menjadi allowlist eksplisit, dan wajibkan `CRON_SECRET` atau batas loopback pada endpoint cron.

#### `[F-44][P2][SEC]` Jendela Replay Sesi 15–20 Detik & CSRF Logout `GET` / `Origin: null`
- **Lokasi:** `services/state_backend.py:L120`, `services/rbac_middleware.py:L75,L114-L126,L157-L215`, `controllers/auth_controller.py:L242-L259,L419-L455`
- **Fakta Saat Ini:** Negative cache `get_json` (15s) dan `_LIVE_CACHE` (20s, fail-open saat DB error) serta `change_my_password` tanpa `revoke_token_jti` menciptakan jendela replay sesi lintas-instance; pengecekan `pv` juga dilewati bila klaim `pv` absen (`L162`). Selain itu `/logout`, `/auth/logout`, `/api/auth/logout` menerima `GET` tanpa CSRF dan `_enforce_cookie_csrf` (`L115`) mengecualikan `Origin: null`.
- **Akar Masalah & Dampak:** Token pasca-logout/ganti password tetap bisa direplay 15–20 detik, dan situs eksternal atau sandboxed iframe dapat memicu force-logout atau melewati cek Origin.
- **Arah Solusi (1 kalimat):** Hapus negative-cache `revoked_jti:*`, revoke JTI saat ganti password, wajibkan klaim `pv` + fail-closed di prod, wajibkan `POST` logout, dan tolak `Origin: null`.

#### `[F-45][P2][SEC]` Kebijakan Password Inkonisten & Plaintext Password di `sys_security_state` (HitL)
- **Lokasi:** `controllers/user_controller.py:L91-L93,L134-L146`, `controllers/reservasi/tdc_user_controller.py:L103,L195`, `services/ai_tools_registry.py:L186-L190,L1027,L1043`, `public/js/features/users.js:L59-L60,L104-L120`
- **Fakta Saat Ini:** `user_controller.py` tidak memvalidasi panjang minimal maupun `is_weak_password()` saat Admin menyetel custom password (UI bahkan menyediakan tombol `Gunakan 123456`); `tdc_user_controller.py` dan `ai_tools_registry.py` hanya mensyaratkan 6 karakter. Di `ai_tools_registry.py:L1043`, `custom_password` disimpan **plaintext** dalam JSON di `sys_security_state` hingga 5 menit.
- **Akar Masalah & Dampak:** Akun produksi dapat dibuat/direset dengan password sangat lemah dan password baru plaintext terekspose at-rest di tabel DB/Redis.
- **Arah Solusi (1 kalimat):** Gunakan satu validator password terpusat (min. 8 karakter + `not is_weak_password`), hapus tombol `123456` di UI, dan enkripsi `custom_password` dengan `encrypt_secret` sebelum disimpan ke `StateBackend`.

#### `[F-46][P2][SEC]` Upload Media Tanpa Verifikasi Magic Bytes/Pillow & Race Global `MAX_IMAGE_PIXELS`
- **Lokasi:** `services/reservasi/media_helper.py:L24-L105`, `controllers/reservasi/slideshow_controller.py:L109-L125,L148-L153`, `services/reservasi/presensi_service.py:L302-L327`
- **Fakta Saat Ini:** `save_uploaded_media` hanya mengecek ekstensi; file `< 90 KB`/GIF atau file korup yang gagal diparse Pillow tetap disimpan mentah ke 2 folder disk + DB `SlideshowMedia` (`L26, L46-L47`), tanpa cleanup saat update slideshow dan memakai `ilike` tanpa escape wildcard. `sanitize_and_compress_photo_bytes` (`L302-L327`) memutasi atribut global `Image.MAX_IMAGE_PIXELS` tanpa lock.
- **Akar Masalah & Dampak:** File non-gambar/polyglot tersaji dari `/images/*`, kebocoran orphan media, dan race condition decompression-bomb check antar-thread.
- **Arah Solusi (1 kalimat):** Wajibkan validasi `PIL.Image.open(...).verify()` (tolak jika gagal), bersihkan media lama saat update, dan konfigurasikan `Image.MAX_IMAGE_PIXELS` secara statis saat startup modul.

#### `[F-47][P2][SEC]` Host Header Poisoning (Presensi/OAuth), CDN `xlsx` Tanpa SRI, & Guard `/dashboard` Client-Side-Only
- **Lokasi:** `services/reservasi/presensi_service.py:L85-L97`, `services/reservasi/google_oauth_email.py:L136-L150`, `views/index.html:L38`, `main.py:L470-L548`, `views/reservasi/dashboard.html:L8431-L8459`, `views/reservasi/index.html:L11448-L11511`
- **Fakta Saat Ini:** `get_presensi_url` dan `resolve_redirect_uri` mempercayai `request.base_url` (HTTP `Host` header) saat `APP_BASE_URL` kosong. `xlsx.full.min.js` (~900 KB) dimuat dari CDN tanpa `integrity`/`crossorigin` di semua role termasuk login/`viewer`. Route HTML `/dashboard` (547 KB) dikirim ke anonim sebelum redirect JS, dan portal publik `index.html` menanam fungsi approval admin.
- **Akar Masalah & Dampak:** Host Header Injection pada tautan QR/OAuth, risiko supply-chain CDN, serta eksposur struktur fitur/endpoint admin ke pengguna tak berwenang.
- **Arah Solusi (1 kalimat):** Wajibkan `PUBLIC_BASE_URL` eksplisit di produksi, tambahkan SRI + lazy-load `xlsx`, dan terapkan server-side auth redirect pada route HTML `/dashboard`.

#### `[F-48][P2][PERF]` Missing Indexes Kritis, Predikat Non-Sargable, & Duplicate JOIN + `joinedload`
- **Lokasi:** `models/tdc_reservasi.py:L52-L68`, `models/sertifikasi.py:L27-L30`, `models/pegawai.py:L20-L22`, `models/email_log.py:L19-L24`, `services/sertifikasi_service.py:L283-L287,L861-L918`, `services/auth_service.py:L206-L207`, `services/audit_service.py:L81-L92`
- **Fakta Saat Ini:** Kolom filter/FK utama belum terindeks: `agenda(agenda_tempat, jenis_agenda, tgl_agenda)`, `agenda.agenda_pic_email/created_at`, `sertifikasi.id_jenis_sertifikasi/tahun_sertifikasi`, `pegawai.id_jabatan/unit_kerja`, `log_notifikasi_email(status_kirim, waktu_kirim)`, `riwayat_sertifikasi.id_pegawai`, `audit_log.entitas/nid`. Query memakai `func.upper()`, `extract("year", ...)`, dan leading-wildcard `ILIKE '%...%'` yang melumpuhkan B-tree index, serta menggabungkan `.join()` + `joinedload()` (double JOIN).
- **Akar Masalah & Dampak:** Sequential scan penuh dan redundant self-join memperlambat pencarian, pengecekan bentrok, serta dashboard seiring pertumbuhan data.
- **Arah Solusi (1 kalimat):** Tambahkan composite/FK indexes di migrasi Alembic, ubah `extract("year")` ke range tanggal, normalisasi huruf besar saat tulis, dan ganti `.join()`+`joinedload()` dengan `contains_eager()`.

#### `[F-49][P2][PERF]` Global `threading.Lock` Saat DB I/O & Multi-Query Redundan (Dashboard/Presensi/Audit/Bulk Delete)
- **Lokasi:** `services/state_backend.py:L152-L185,L247-L269`, `controllers/reservasi/dashboard_controller.py:L18-L45`, `controllers/reservasi/presensi_controller.py:L613-L644`, `services/audit_service.py:L136-L207`, `services/sertifikasi_service.py:L602,L902-L910,L1019-L1048,L1090`, `services/sertifikat_eksternal_service.py:L2913-L2933`
- **Fakta Saat Ini:** `DatabaseStateBackend` menahan `self._lock` sepanjang transaksi DB jaringan dan menghapus baris kedaluwarsa di tiap `set_json`. Dashboard Monitoring (4 `COUNT`), Control Room (8 query), Rekap Presensi (2× query identik), Audit Telemetry (5 scan), dan Sertifikat Eksternal (8 query/halaman) menjalankan banyak query terpisah; `delete_*_bulk` membuka 1 sesi + commit per ID, dan `update/renew_sertifikasi` membuka `SessionLocal()` bersarang di dalam sesi terbuka.
- **Akar Masalah & Dampak:** Serialisasi thread pada I/O jaringan, risiko nested-session pool deadlock, dan 4–8× round-trip DB tak perlu per request.
- **Arah Solusi (1 kalimat):** Lepaskan `threading.Lock` dari I/O DB, konsolidasikan agregat ke satu query `CASE WHEN`, gunakan satu transaksi untuk bulk delete, dan teruskan sesi `db` alih-alih membuka sesi bersarang.

#### `[F-50][P2][PERF]` Regenerasi PDF Ulang per Download/Preview Sertifikat Eksternal & Header Injection `Content-Disposition`
- **Lokasi:** `controllers/sertifikat_eksternal_controller.py:L326-L370,L622-L666`, `services/sertifikat_eksternal_service.py:L3745-L3751`
- **Fakta Saat Ini:** `download_external_certificate_pdf` dan `preview_external_certificate_pdf` selalu memanggil `generate_certificate_pdf()` dari nol di setiap request (mengabaikan PDF tersimpan di `cert.id_dokumen`), sementara `clean_fn` (`L362, L658`) tidak membuang `"`, `\r`, `\n` sebelum dimasukkan ke `Content-Disposition`. `get_certificate_pdf_by_token` (`L3745-L3751`) juga menjalankan PyMuPDF `optimize_pdf` ulang di setiap unduhan tanpa menyimpan hasilnya.
- **Akar Masalah & Dampak:** Beban CPU berat berulang pada setiap preview/unduhan publik dan risiko response header injection.
- **Arah Solusi (1 kalimat):** Sajikan langsung biner tersimpan dari `cert.id_dokumen` (regenerasi hanya saat template/data berubah), simpan hasil optimasi, dan sanitasi ketat `Content-Disposition`.

#### `[F-51][P2][BUG/ARCH]` Hilangnya FK & Tipe Data String Date/Time/Int + Uncaught `IntegrityError` & Missing `db.rollback()`
- **Lokasi:** `models/tdc_reservasi.py:L33,L52-L63,L84,L195`, `models/riwayat_sertifikasi.py:L20,L28,L37`, `controllers/master_controller.py:L128-L180,L336-L418,L570-L583`, `services/sertifikat_eksternal_service.py:L2858-L2861,L3249-L3253`, `services/reset_service.py:L132-L176`, `services/dokumen_service.py:L112-L128`
- **Fakta Saat Ini:** Kolom `id_dokumen`, `id_template`, `agenda_tempat`, `portal_user_access.id_user`, dan `riwayat.id_jenis_sertifikasi` tanpa FK; `tgl_agenda`/`waktu`/`room_kapasitas` memakai `VARCHAR`. Bulk certificate loops tidak memanggil `db.rollback()` saat error (`PendingRollbackError`); create/update master & register tidak menangkap `IntegrityError` (HTTP 500); `update_pegawai` tak menyinkronkan `User.username_nid`; `run_restore_baseline` lupa remap `id_pegawai` di `dokumen`/`log_notifikasi_email`; `_doc_still_referenced` lupa cek `SertifikatEksternal`.
- **Akar Masalah & Dampak:** Risiko orphan record, kegagalan berantai saat bulk generate, HTTP 500 pada request paralel, dan desinkronisasi data pasca-restore/edit NID.
- **Arah Solusi (1 kalimat):** Tambahkan FK + tipe `DATE`/`TIME`/`INT` bertahap via migrasi, tangani `IntegrityError` + `db.rollback()`/savepoint di seluruh loop tulis, dan perbaiki remapping/reference check lintas tabel.

#### `[F-52][P2][PERF]` Eager 29 ES Modules, Double-Retry Storm (`4×`–`28×`), Loop `rAF` 60 FPS, & Konflik `Cache-Control`
- **Lokasi:** `public/js/main.js:L5-L26`, `public/js/core/data.js:L156-L219`, `public/js/core/api.js:L76-L86`, `public/js/ui/grid_field.js:L260-L308`, `vercel.json:L25-L38`, `main.py:L211-L229`
- **Fakta Saat Ini:** `main.js` mengimpor statis 15 modul fitur (termasuk 135,8 KB `sertifikat_eksternal.js`) di layar login. `fetchWithRetry` membungkus retry internal `api.get` → 4× percobaan bootstrap lalu fallback 7 endpoint (hingga 28 request saat backend error). `grid_field.js` menjalankan `requestAnimationFrame` 60 FPS terus-menerus dan menggandakan listener `pointermove`+`mousemove`. `vercel.json:L28` memaksa `max-age=0` pada `/public/js/*` (menimpa `?v=` immutable) dan `main.py:L228` melewatkan `no-cache` untuk sub-route SPA.
- **Akar Masalah & Dampak:** Waktu boot lambat, amplifikasi beban saat backend terganggu, boros CPU/baterai klien, dan cache browser tidak efektif.
- **Arah Solusi (1 kalimat):** Gunakan dynamic `import()` per view/role, satukan mekanisme retry tunggal dengan backoff, hentikan `rAF` saat idle, dan selaraskan header `Cache-Control` versioned asset.

#### `[F-53][P2][BUG/ARCH]` Mismatch Validasi Password Frontend (6 vs 8), Error `[object Object]`, & Unescaped Label `email.js`
- **Lokasi:** `views/reservasi/index.html:L10805,L11407-L11442,L11484,L11507`, `views/reservasi/dashboard.html:L8027-L8030`, `public/js/features/email.js:L39-L88`
- **Fakta Saat Ini:** Kedua halaman Reservasi masih memvalidasi ganti password `< 6` karakter (backend menolak `< 8` dengan object `detail`), lalu menampilkan `JSON.stringify(detail)` atau string `[object Object]` pada snackbar error. Di `email.js:L39-L88`, fallback `label` tipe/status dari API disisipkan ke `innerHTML` tanpa `esc()`.
- **Akar Masalah & Dampak:** Pengalaman error rusak bagi pengguna saat validasi gagal dan celah DOM XSS minor bila nilai tipe/status di DB tak terduga.
- **Arah Solusi (1 kalimat):** Samakan validasi frontend menjadi minimal 8 karakter, buat helper ekstraktor `detail?.message || detail`, dan bungkus seluruh interpolasi `email.js` dengan `esc()`.

#### `[F-54][P2][PERF]` Single-Worker Runtime & State In-Memory Tidak Multi-Worker Safe
- **Lokasi:** `Procfile:L1`, `Dockerfile:L22`, `render.yaml:L6`, `services/reservasi/realtime.py:L31-L35`, `services/ttl_cache.py:L17-L18`, `services/rbac_middleware.py:L175-L215`, `services/task_queue_backend.py:L103-L120`
- **Fakta Saat Ini:** Seluruh entrypoint deploy menjalankan `uvicorn main:app` 1 worker tanpa `--proxy-headers` maupun `--timeout-keep-alive`. Koneksi WebSocket (`realtime.py`), `ttl_cache`, `_LIVE_CACHE`, dan `CircuitBreaker` disimpan di memori proses lokal.
- **Akar Masalah & Dampak:** Throughput dibatasi 1 proses Python, sementara menaikkan `--workers > 1` tanpa broker bersama akan memecah broadcast WebSocket dan membuat invalidasi cache/RBAC inkonsisten antar worker.
- **Arah Solusi (1 kalimat):** Tambahkan `--proxy-headers` & tuning keep-alive, dan pindahkan shared cache/pub-sub WebSocket ke Redis bila di-scale multi-worker.

#### `[F-55][P2][HYGIENE]` Test Tautologis/Silent-Skip, 3 Suite Tak Terdeteksi `pytest`, Dependensi Unpinned, & Drift Config
- **Lokasi:** `tests/test_theo_business_logic.py:L54-L79`, `tests/test_fase3_backend.py:L344,L411-L443`, `tests/test_day1_auth_rbac.py:L17`, `tests/test_day2_sertifikasi_history.py:L28`, `tests/test_day3_email_notification.py:L26`, `requirements.txt:L1-L19`, `vercel.json:L47-L52`, `.env.example:L20`
- **Fakta Saat Ini:** `test_theo_business_logic` menguji set/fungsi lokal (bertentangan dengan durasi `0..5` di produksi); `test_fase3_backend:L344` memakai fallback `"gzip"` sehingga assert selalu lulus; 2 blok uji diam-diam skip di CI karena `os.path.exists(...)`; `test_day1`–`day3` tidak memakai `def test_*`/`TestCase` sehingga `pytest` mengumpulkan 0 test. Seluruh 19 paket di `requirements.txt` tidak di-pin (`>=`), jadwal cron (`vercel.json` 09:00 WIB vs GitHub Actions 06:00–07:00 WIB) dan TTL JWT (`12h` vs `.env.example` `8h`) menyimpang.
- **Akar Masalah & Dampak:** False confidence pada hasil CI, risiko breaking change dependensi saat rebuild, dan kebingungan operasional.
- **Arah Solusi (1 kalimat):** Tulis ulang test tautologis agar memanggil kode produksi, ubah `test_day1`–`3` agar discoverable `pytest`, pin versi dependensi dengan lockfile, dan seragamkan config cron/JWT.

### P3 — Low

#### `[F-56][P3][SEC]` Kebocoran Exception Mentah, Metadata `/api/health`, `max_age` Cookie 7 Hari, & `/oauth-popup-result`
- **Lokasi:** `controllers/admin_controller.py:L79,L125`, `controllers/email_controller.py:L252`, `main.py:L345-L361,L486-L537`, `controllers/auth_controller.py:L67,L177,L212`, `controllers/db_viewer_controller.py:L488`
- **Fakta Saat Ini:** `admin_controller` & `email_controller` mengembalikan `{exc}` mentah di HTTP response; `/api/health` publik mengekspos `ACTIVE_DB_MODE` & `schema_version`; cookie `access_token` diberi `max_age=7 hari` (JWT 8–12 jam) dan token tetap dikirim di body JSON (disimpan ke `localStorage` oleh `db-viewer`); `/oauth-popup-result` menulis query param ke `localStorage`/`postMessage` tanpa state/nonce.
- **Akar Masalah & Dampak:** Mempermudah reconnaissance internal, memperpanjang cookie basi, dan membuka spoofing notifikasi popup OAuth.
- **Arah Solusi (1 kalimat):** Kembalikan pesan error generik + `error_id` di produksi, minimalkan `/api/health`, selaraskan `max_age` cookie dengan TTL JWT, dan validasi state sekali pakai di `/oauth-popup-result`.

#### `[F-57][P3][PERF]` Redundant PK/Prefix Indexes, Render-Blocking Google Fonts, & Eager `/api/ai/status` di Layar Login
- **Lokasi:** `database_schema.sql:L595,L687`, `models/tdc_reservasi.py:L76-L83`, `views/index.html:L15`, `views/verify_certificate.html:L10`, `views/reservasi/presensi.html:L28`, `frontend_tdc_public/assets/js/tdc_copilot.js:L726-L735`
- **Fakta Saat Ini:** Hampir seluruh kolom PK diberi `index=True` redundan (`sertifikasi_pkey` + `ix_sertifikasi_id_sertifikasi`), dan `PresensiPeserta` memiliki 2 index prefix redundan dari unique constraint `(agenda_id, tgl_presensi, email_norm)`. Tiga view memuat Google Fonts secara render-blocking, dan `tdc_copilot.js` langsung menembak `/api/ai/status` di setiap page-load termasuk layar login.
- **Akar Masalah & Dampak:** Overhead tulis B-tree ganda, first-paint tertunda, dan request ekstra tak perlu sebelum widget Copilot dibuka.
- **Arah Solusi (1 kalimat):** Hapus index redundan pada PK/prefix, muat Google Fonts non-blocking (`media="print" onload`), dan tunda fetch `/api/ai/status` hingga pengguna membuka widget Copilot.

#### `[F-58][P3][BUG/ARCH]` Inkonsistensi UTC vs WIB, Bug Analitik Heatmap/Occupancy, & State Machine `update_agenda`
- **Lokasi:** `models/tdc_reservasi.py:L40-L41,L68-L69`, `controllers/reservasi/dashboard_controller.py:L25,L112-L139`, `controllers/reservasi/agenda_controller.py:L656,L669-L671,L791,L908`, `services/auth_service.py:L89-L90`
- **Fakta Saat Ini:** Beberapa modul memakai `datetime.utcnow()`/`date.today()`/`datetime.now()` (UTC di Vercel) alih-alih `today_wib()`/`now_wib()`, dan `agenda_controller.py:L656` melabeli timestamp UTC sebagai `"WIB"`. Analitik heatmap (`L112-L125`) mengabaikan hari ke-2..N agenda multi-hari dan occupancy membagi total jam kumulatif sepanjang masa dengan `2200.0`. `update_agenda` (`L908`) mengecek bentrok bahkan saat mengubah status ke Ditolak (`2`), dan `can_approve` (`auth_service.py:L89`) selalu `True` untuk `staff` meski dicabut di `PortalUserAccess`.
- **Akar Masalah & Dampak:** Metrik hari ini bergeser pukul 00:00–06:59 WIB, grafik analitik tidak akurat, dan operator terhambat saat menolak agenda bentrok.
- **Arah Solusi (1 kalimat):** Seragamkan seluruh tanggal/waktu operasional ke helper `config/timeutil.py` WIB, perbaiki perhitungan rentang multi-hari/periode analitik, dan lewati cek bentrok saat `jenis_agenda == 2`.

#### `[F-59][P3][BUG/ARCH]` Dead Code/Architecture, Test-Coupled Hardcoding, & Pelanggaran Aksesibilitas Viewport
- **Lokasi:** `services/storage_backend.py:L156-L157`, `services/import_service.py:L627,L648,L732`, `main.py:L554`, `public/js/core/session.js:L41-L44`, `views/reservasi/index.html:L12`, `views/reservasi/dashboard.html:L7`
- **Fakta Saat Ini:** `storage_backend.py` & `task_queue_backend.py` belum terintegrasi ke layanan utama; `_VERIFY_RATE_BUCKET` (`main.py:L554`) dan 7 aksi UI + `auditLogReservasi` adalah dead code; `import_service.py` meng-hardcode string fixture uji (`"Email Bentrok"`, `"JBT-ZZZ"`). Viewport `user-scalable=no` melanggar WCAG 2.1 AA 1.4.4, dan beberapa `window.open`/`target="_blank"` kurang `noopener`.
- **Akar Masalah & Dampak:** Utang teknis, kebingungan pemeliharaan, dan hambatan aksesibilitas mobile.
- **Arah Solusi (1 kalimat):** Hapus dead code & cabang fixture uji dari layanan produksi, izinkan zoom viewport, dan tambahkan `noopener,noreferrer` pada seluruh tautan tab baru.

#### `[F-60][P3][HYGIENE]` Kebersihan Repo: `.gitignore` Celah/Duplikat, Skrip Diagnostik Usang, & PII Email Tim/IP NAS di Kode
- **Lokasi:** `.gitignore:L2,L12-L40`, `verify_database.py:L6,L49-L93`, `services/ftp_catalog_service.py:L6`, `run_demo.py:L31`, `generate_sample_excel.py:L221`
- **Fakta Saat Ini:** `.gitignore` memiliki entri duplikat dan belum mengabaikan `*.db`/`*.sqlite-wal`/`.pytest_cache/`/upload runtime `images/rooms/*`. `verify_database.py` masih mengasumsikan 8 tabel lama dan rawan `AttributeError`. Email pribadi tim pengembang & IP internal NAS (`10.7.43.8:5001`) tertulis di source code/test; `run_demo.py:L31` mengikat `reload=True` ke `0.0.0.0`.
- **Akar Masalah & Dampak:** Kebocoran informasi internal jaringan/PII tim serta risiko file sementara ter-commit atau server dev terekspos ke LAN.
- **Arah Solusi (1 kalimat):** Rapikan `.gitignore`, pindahkan IP NAS/email contoh ke env/placeholder dummy, ikat `run_demo.py` ke `127.0.0.1`, dan perbarui atau arsipkan skrip diagnostik legacy.

## 4. Cross-Cutting Root Causes

1. **Dual-Portal Identity & Boundary Tidak Terkonsolidasi (`F-01`, `F-03`, `F-07`, `F-20`, `F-23`, `F-43`):** Penyatuan Portal Monitoring & Portal Manajemen TDC menambahkan `PortalUserAccess` dan guard terpisah (`require_roles` vs `require_reservasi_*`), namun sejumlah endpoint memeriksa klaim yang salah, tidak menyinkronkan mutasi dua arah, atau melonggarkan boundary `viewer` dan `public`.
2. **Desain Stateful/Monolit Dipaksakan ke Serverless & Remote DB (`F-13`, `F-21`, `F-22`, `F-28`, `F-37`, `F-38`, `F-54`):** Aplikasi mempertahankan pola server tunggal persisten (DDL runtime cold-start, file `/tmp`, WebSocket in-memory + polling 20s, 19 MB statis di Lambda, sesi DB panjang dalam `async def`) di atas Vercel serverless + Neon PostgreSQL yang berlatensi jaringan dan ber-pool kecil.
3. **Absennya Primitif Keamanan Terpusat (`F-04`, `F-06`, `F-11`, `F-15`, `F-16`, `F-26`, `F-27`, `F-45`):** Sanitasi HTML, validasi URL/SSRF, sanitasi sel Excel, validasi password, pembacaan IP proxy, dan pencatatan audit diimplementasikan berulang secara tidak konsisten di masing-masing controller/view — memicu bypass regex, `log_audit` ImportError, dan celah berulang.
4. **Ketidaksinkronan Dev/Test vs Produksi (`F-14`, `F-28`, `F-29`, `F-41`, `F-55`):** SQLite tanpa `PRAGMA foreign_keys=ON`, test tidak hermetic yang menulis ke workspace, test tautologis/tidak terdeteksi `pytest`, serta DDL di luar Alembic membuat bug skema dan keamanan lolos dari test lokal lalu meledak di PostgreSQL produksi.

## 5. Urutan Prioritas Perbaikan untuk Sesi Implementasi

1. **Emergency Security Hotfix P0 (Hari 1):** Tutup kebocoran segera — blokir auto-bind pegawai eksisting di `/auth/register` (`F-01`), blokir `viewer` di bulk-audit/FTP/audit-log (`F-02`, `F-07`), kunci `/api/database/*` di produksi (`F-08`), pisahkan izin `tdc_user_controller` + sinkronisasi downgrade (`F-03`), hentikan paparan `agenda_kode`/`presensi_token`/`pic_kontak` publik (`F-05`, `F-19`), dan buat `.dockerignore` + non-root `Dockerfile` (`F-09`).
2. **Hardening Boundary, SSRF, XSS & Rate-Limit (Hari 2):** Terapkan allowlist `docs.google.com` di Ellipse (`F-04`), ganti sanitizer CMS ke `nh3`/`bleach` + `DOMPurify` (`F-06`), perbaiki `/api/ai/test-connection` + validasi `model` + Omniroute SSRF (`F-10`), perbaiki `test-email` & `/api/contact/send` (`F-17`, `F-18`), perbaiki `_client_ip` (`F-15`), normalisasi login lockout + `error_code` (`F-16`), dan proteksi `staff` disable `admin` (`F-20`).
3. **Perbaikan Audit Trail, Crash Runtime & Concurrency (Hari 3):** Perbaiki 12 `log_audit`, commit audit `save_agenda`, `NameError` PDF eksternal, dan `ValueError` tool AI (`F-11`, `F-12`), perbaiki cek bentrok multi-hari + lock `update_agenda` + atomic upsert rate-limiter (`F-21`), ubah backup ke `POST` streaming (`F-22`), dan perketat handshake `/ws` (`F-23`).
4. **Konsolidasi Skema DB & Alembic `0004` (Hari 4):** Pindahkan 14 tabel (termasuk `jadwal_pelatihan_mingguan` tanpa auto-seed prod, `F-14`) + missing indexes & `UNIQUE`/FK constraints ke Alembic `0004`, hapus DDL cold-start, dan aktifkan `PRAGMA foreign_keys=ON`/`WAL`/`busy_timeout` SQLite (`F-28`, `F-29`, `F-48`, `F-51`).
5. **Optimasi Connection Pool, Async Event Loop & I/O Backend (Hari 5):** Lepas `Depends(get_db)` sebelum `await` LLM/SMTP + cache `Setting` batch email (`F-13`), pindahkan blocking I/O keluar `async def` + chunked upload & proteksi bomb (`F-30`, `F-31`), dan gabungkan `_enrich_reservasi_claims` ke `_LIVE_CACHE` (`F-32`).
6. **Optimasi Query N+1, Bulk Audit & Memori Backup/ZIP (Hari 6):** Bereskan seluruh N+1 (`joinedload`/`contains_eager`, `F-33`), bangun indeks katalog FTP agar bukan `O(M × 82.989)` (`F-34`), hapus `SELECT *` BYTEA saat backup meta (`F-35`), dan sajikan PDF tersimpan `id_dokumen` (`F-49`, `F-50`).
7. **Hardening Frontend Security & Kontrak API (Hari 7):** Perbaiki `state.currentUser` Gemini key (`F-24`), sandbox iframe email + redirect Copilot (`F-25`), sanitasi formula Excel & SMTP header (`F-26`, `F-27`), validasi password 8 char + ekstraktor error + `esc()` (`F-45`, `F-53`), dan SRI + server guard `/dashboard` (`F-46`, `F-47`).
8. **Optimasi Frontend, Polling & Pembersihan Aset 25,9 MB (Hari 8):** Hentikan 403 login storm + debounce/pisah filter dashboard (`F-36`), matikan polling anonim + deduplikasi polling Vercel (`F-37`), pindahkan statis ke `@vercel/static`, buang `.map`/vendor mati/duplikat/mount yatim, dan lazy-load ES modules (`F-38`, `F-52`).
9. **Standardisasi Keamanan Skrip, Timezone WIB & Repo Hygiene (Hari 9):** Bersihkan hardcoded password/path di skrip migrasi + proteksi `db_cli.py`/`manage_users.py` (`F-39`, `F-40`), seragamkan `today_wib()`/`now_wib()` & analitik (`F-58`), keluarkan ~76 MB non-code dari Git (`F-42`), dan rapikan hygiene (`F-59`, `F-60`).
10. **Perbaikan Test Suite Hermetic, E2E & Dependensi (Hari 10):** Isolasi disk di `tests/_isolated_env.py`, perbaiki `smoke_playwright.py` (`F-41`), tulis ulang test tautologis & buat `test_day1`–`3` discoverable `pytest`, lalu pin dependensi `requirements.txt` (`F-55`).
