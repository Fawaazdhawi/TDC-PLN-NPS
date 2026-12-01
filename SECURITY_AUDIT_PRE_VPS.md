# Laporan Audit Keamanan Menyeluruh & Simulasi Pra-VPS — Portal Terpadu TDC PT PLN Nusantara Power Services

> **Dokumen Resmi Audit Keamanan Pra-Deployment (Diserahkan kepada Tim IT & Security PT PLN Nusantara Power Services)**  
> **Tanggal Audit:** `2026-11-30`  
> **Basis Kode:** `Wave 12` (FastAPI + SQLAlchemy 2.x + PostgreSQL 16 + Alembic `0005_wave11_presensi_sertifikat_analytics`)  
> **Target Infrastruktur VPS:** `4 Core CPU`, `4 GB RAM`, Docker Compose PostgreSQL 16 (`--memory 1024m`) + Aplikasi (`--memory 1536m`, `WEB_CONCURRENCY=1`, `APP_ENV=staging`), `STORAGE_BACKEND=local_fs` (`uid 10001:10001`), Domain Publik `https://tdc.pln-npservices.com` (`APP_ROOT_PATH` kosong)  
> **Kebijakan Audit:** *Report-First* (0 perubahan pada *Hard-Locked Core Files* `AGENTS.md` §2, 0 mutasi paksa dependensi, 0 sentuhan terhadap `.env` atau database produksi)

---

## 1. Ringkasan Eksekutif & Cakupan Uji

Audit keamanan pra-VPS ini dirancang untuk membuktikan ketahanan aplikasi Portal Terpadu TDC PT PLN Nusantara Power Services (domain Monitoring Sertifikasi/Pelatihan `/monitoring`, Portal Publik & Control Room `/`, `/dashboard`, Presensi QR `/presensi/{token}`, dan Verifikasi Sertifikat `/verify/cert/{token}`) sebelum dinaikkan ke server VPS *staging* maupun *production*.

Seluruh pengujian dijalankan pada dua pilar terpisah namun saling melengkapi:
1. **Pilar A (Verifikasi Kontrol Keamanan Level Kode — 9 Kategori Serangan):** Audit mendalam terhadap 10 *test suite* keamanan eksisting ditambah 1 *suite* hermetic baru khusus *fuzzing* SQL Injection dan Path Traversal (**Stage #39**, [`tests/test_security_sqli_traversal_pre_vps.py`](./tests/test_security_sqli_traversal_pre_vps.py)).
2. **Pilar B (Simulasi Pra-VPS & Pemindaian Aktif — 4 Pengujian Tambahan):** Pemindaian rantai pasok CVE (`pip-audit` + `trivy`), pemindaian OWASP ZAP Baseline + *live fuzzing* terhadap *stack* Docker terisolasi `APP_ENV=staging`, simulasi beban (*load test*) + *profiling* RAM + pemicu *rate-limit* `429`, serta verifikasi penyimpanan `local_fs` (`uid 10001`) dan eksekusi *test suite* langsung terhadap PostgreSQL 16 *live*.

### Kesimpulan Kesiapan Staging VPS

**STATUS: SIAP MASUK STAGING VPS** (dengan `0` temuan `CRITICAL`, `0` celah kebocoran data/SQLi/XSS/IDOR pada logika bisnis, serta `5` catatan temuan terdokumentasi `F-PRE-01` s.d. `F-PRE-05` yang diuraikan secara transparan untuk tindak lanjut terkendali).

| Pilar / Pengujian | Cakupan Utama | Hasil Aktual Terukur | Status |
|---|---|---|---|
| **Pilar A — Matriks 9 Kategori Serangan** | 10 *suite* keamanan eksisting + Stage #39 baru (`SQLi`, `Path Traversal`, `LocalStorage`) | 8 kategori `VERIFIED_PASS`; Kategori 5 `VERIFIED_PASS_WITH_GAP_NOTE` (`F-PRE-02`, null-byte `500`/disconnect tanpa bocor data pada rute admin) | **LULUS (Catatan Low)** |
| **Uji 1 — Supply Chain & Container Scan** | `pip-audit` (`requirements.txt` & `requirements-enterprise.txt`) + `docker build` + `aquasec/trivy:latest` | `pip-audit`: **0 CVE** (`53` + `67` paket). Image `pln-tdc-portal:wave12` (`849 MB`, `uid 10001`): **0 CRITICAL**, 55 HIGH (54 OS Debian `13.8`, 1 `setuptools` build tool), 95 MEDIUM, 102 LOW, 15 UNKNOWN | **TERAUDIT (Report-First)** |
| **Uji 2 — ZAP Baseline & Live Fuzzing** | `zaproxy/zap-stable:latest` ke `http://tdc-sec-app:8000` + 44 probe *live fuzzing* (`30` SQLi + `14` Path Traversal) | ZAP (`74` URL spidered, exit `2`): **0 FAIL-NEW**, **4 WARN-NEW**, **58 PASS**. Live SQLi: **30/30 PASS** (0 bypass/drop). Live Path Traversal: **12/14 PASS** (`2` null-byte `F-PRE-02`) | **LULUS (Catatan CSP Legacy & Low)** |
| **Uji 3 — Load Test, RAM & Anti-Bruteforce** | `800` request (`50` concurrency) ke 6 endpoint + `docker stats` + burst `429` pada `/api/contact/send` & `/api/auth/login` | **800/800 HTTP 200** (`0` error), throughput **237,08 req/s**, p50 **140,28 ms**, p95 **608,59 ms**, p99 **850,70 ms**. Puncak RAM App **232,7 MiB / 1536 MiB** (`15,15%`), PG **46,21 MiB / 1024 MiB** (`4,51%`). HTTP **429** terpicu sesuai ambang | **LULUS** |
| **Uji 4 — `local_fs` (`uid 10001`) & PG 16 Live** | Upload/download PDF di container (`STORAGE_BACKEND=local_fs`) + Alembic round-trip + `run_all_tests.py` & `pytest` pada PostgreSQL 16 (`127.0.0.1:5439`) | Upload/download `886 B` identik (`sha256` sama persis), owner disk `10001:10001`. Alembic PG16 round-trip **PASS** (exit `0`). `run_all_tests.py` PG16 lolos Stage 1–19, gagal di Stage 20 (`F-PRE-01`); `pytest` PG16 **263 passed, 14 failed** (`12` `F-PRE-01` + `2` `F-PRE-04`) | **LULUS DI STAGING (`SEED_DEMO_DATA=0`)** |
| **Verification Gate Pasca-Audit (SQLite Hermetic)** | `py_compile`, `run_all_tests.py` (39 stage), `pytest -q tests/`, `node --test`, `rg` Air-Gap & Gradient | **39/39** stage PASS, **277/277** pytest PASS, **15/15** frontend test PASS, **0** CDN eksternal, **0** CSS gradient | **LULUS 100%** |

### Ringkasan 5 Temuan Terdokumentasi (`F-PRE-01` s.d. `F-PRE-05`)

| ID Temuan | Severity | Area / Berkas | Deskripsi Temuan Aktual | Dampak di VPS Produksi & Rekomendasi |
|---|---|---|---|---|
| **F-PRE-01** | `MEDIUM` | *Hard-Locked Core File* — [`config/database.py`](./config/database.py) (`seed_demo_data()`) | Penyemaian awal `baseline_rooms` menyisipkan `room_id=1..20` secara eksplisit tanpa memanggil `reset_sequence(db, Room, 'room_id')`. Pada PostgreSQL 16 (mode dev/test), *sequence* `reservasi.room_room_id_seq` tidak maju sehingga `INSERT` ruang uji berikutnya bertabrakan (`UniqueViolation` pada `room_pkey`). | **Tidak berdampak di VPS staging/produksi** karena `SEED_DEMO_DATA=0` (aturan wajib `AGENTS.md` & `VPS_DEPLOYMENT_GUIDE.md` §7.2). **Rekomendasi:** Tambahkan `reset_sequence(db, Room, 'room_id')` setelah *seed* `baseline_rooms` pada sesi pemeliharaan terkendali atas persetujuan Lead Architect. |
| **F-PRE-02** | `LOW` | Validasi Null-Byte Path — `controllers/admin_controller.py`, `controllers/reservasi/backup_controller.py`, `services/backup_monitoring_service.py`, `services/storage_backend.py` | Payload *null-byte* (`%00`) yang disisipkan tepat sebelum ekstensi sah (`.json.gz` / `.json`) pada endpoint khusus Admin `/api/admin/backups/download/monitoring_backup_test%00.json.gz` dan `/api/backup/download/test%00.json` memicu `ValueError: embedded null byte` di `os.path.realpath` (HTTP `500` atau pemutusan koneksi ASGI, tanpa kebocoran data dan mensyaratkan JWT Admin). `LocalFilesystemStorageAdapter` juga melempar `ValueError`. | **Risiko rendah** karena endpoint mensyaratkan peran Admin dan tidak membocorkan file/stack trace. **Rekomendasi:** Tolak karakter NUL (`'\x00' in filename`) secara eksplisit dengan HTTP `400 Bad Request` di `resolve_backup_path()`, `download_backup()`, dan `LocalFilesystemStorageAdapter._resolve()`. |
| **F-PRE-03** | `HIGH (ZAP)` / `MEDIUM (CSP)` | Aset Vendor JS & CSP Legacy Vue 2 — [`frontend_tdc_public/assets/`](./frontend_tdc_public/assets/), [`main.py`](./main.py) | OWASP ZAP mendeteksi `axios v0.25.0` & `DOMPurify 3.2.4` (`High [10003]`), `vue.min.js v2.7.14` (`Low [10003]`), serta direktif CSP `'unsafe-inline'`/`'unsafe-eval'` pada rute legacy Vue 2 (`/` dan `/dashboard`). Sebaliknya, `/monitoring`, `/presensi/`, dan `/verify/cert/` sudah menerapkan `script-src 'self'`. | Konten HTML CMS sudah disanitasi berlapis di server dengan `nh3` (`_clean_page_body`) sebelum masuk DB dan `DOMPurify` di klien. **Rekomendasi:** Mutakhirkan `purify.min.js` (`>= 3.4.17`) & `axios.min.js` pada *maintenance release* terpisah, dan tuntaskan migrasi SPA Vue 2 pada Fase 3 (`ENT-24`) untuk menghapus `'unsafe-eval'`. |
| **F-PRE-04** | `INFO` | Paritas Test Suite PG16 — [`tests/test_wave2_hardening.py`](./tests/test_wave2_hardening.py), [`tests/test_wave3_schema_integrity.py`](./tests/test_wave3_schema_integrity.py) | `test_wave3_schema_integrity.py::test_03` mengeksekusi `PRAGMA foreign_keys` khusus SQLite tanpa *guard* dialek, dan `test_wave2_hardening.py::test_08` menguji `_PURGE_LOCAL_LOCK` padahal pada PostgreSQL aplikasi menggunakan `pg_try_advisory_lock`. | Tidak memengaruhi *runtime* produksi. **Rekomendasi:** Tambahkan *guard* dialek PostgreSQL vs SQLite pada kedua test tersebut agar eksekusi `pytest` pada PG16 mencapai 100% lulus. |
| **F-PRE-05** | `INFO` | Operasional Bootstrap DB Kosong — [`VPS_DEPLOYMENT_GUIDE.md`](./VPS_DEPLOYMENT_GUIDE.md) §9.3 | Pada database kosong dengan `SEED_DEMO_DATA=0`, eksekusi `manage_users.py akun-awal --otomatis` hanya dengan `-e APP_ENV=development` ditolak oleh guard `Tabel kode_jabatan kosong` sebelum data master jabatan tersedia. | Sudah didokumentasikan pada pembaruan [`VPS_DEPLOYMENT_GUIDE.md`](./VPS_DEPLOYMENT_GUIDE.md) §9.3 (gunakan `-e APP_ENV=development -e SEED_DEMO_DATA=1` sekali pakai saat bootstrap awal atau isi master `kode_jabatan` lebih dahulu). |

---

## 2. Pilar A — Matriks Verifikasi Vektor Serangan Lengkap (9 Kategori OWASP Top 10 + Fitur Kritis)

Seluruh 10 *test suite* keamanan eksisting ditambah Stage #39 baru ([`tests/test_security_sqli_traversal_pre_vps.py`](./tests/test_security_sqli_traversal_pre_vps.py)) dipetakan ke 9 kategori serangan berdasarkan bukti aktual di [`Dokumentasi_Uji/security_pre_vps/pilar_a_test_inventory.json`](./Dokumentasi_Uji/security_pre_vps/pilar_a_test_inventory.json).

| Kategori & Vektor Serangan | Contoh Payload / Skenario | Mekanisme Pertahanan di Kode | File & Nama Test Pembukti | Status |
|---|---|---|---|---|
| **1. Broken Access Control & IDOR**<br>Akses endpoint admin/staff/manajemen oleh anonim/Viewer; IDOR data sertifikasi/pegawai/presensi milik pengguna lain; eskalasi hak lintas portal Monitoring <-> Reservasi. | Viewer memanggil `GET /api/audit-log`, `GET /api/ftp-catalog/search`, `POST /api/sertifikasi/bulk-audit-download-zip`, `POST /api/backup/run`; Staff `DELETE /api/pegawai/1`; `reservasi_admin` `PUT /api/user/update/4 {monitoring_role: 'admin'}`; anonim `GET /dashboard`. | `services/rbac_middleware.py` (`require_roles`, `require_admin`, `require_admin_or_staff`, `require_report_access`, `require_reservasi_admin`, `require_reservasi_operator`, `assert_viewer_self_access`, `resolve_live_account_and_reservasi`); `controllers/master_controller.py` (`list_pegawai` filter self); `controllers/sertifikasi_controller.py` (`get_sertifikasi_list` filter self); `main.py` (`/dashboard` server guard). | `tests/test_wave1_security_hotfix.py::TestWave1SecurityHotfix.test_05_viewer_forbidden_bulk_audit_ftp_and_audit_log`<br>`tests/test_wave1_security_hotfix.py::TestWave1SecurityHotfix.test_06_dual_portal_isolation_jabatan_auth_and_admin_pegawai_guard`<br>`tests/test_wave2_hardening.py::TestWave2Hardening.test_07_booking_conflict_guard_bridge_and_can_approve_revocation`<br>`tests/test_wave6_frontend_security.py::TestWave6FrontendSecurity.test_01_dashboard_server_guard_anonymous_and_viewer_redirected`<br>`tests/test_finalization_security_enterprise.py::TestFinalizationSecurityEnterprise.test_02_rbac_negatif_lintas_aktor`<br>`tests/test_presensi_qr.py::TestPresensiQR.test_10_rbac_rekap_photo_preview_and_exports`<br>`tests/test_unified_bridge_rbac.py::TestUnifiedBridgeRbac.test_02_dual_role_sso_login_and_rbac_matrix` | `VERIFIED_PASS` |
| **2. Authentication, Bruteforce & Session Hijacking**<br>Bruteforce login; enumerasi NID; *reuse* JWT pasca-logout/ganti password; token tanpa klaim `pv`; *takeover* via registrasi mandiri; cookie tanpa `HttpOnly`. | 6x login gagal berturut-turut dengan email panjang (`>30` char); login NID tidak ada vs password salah; pemakaian ulang Bearer token pasca `POST /api/auth/logout` atau `/api/auth/change-password`; JWT valid tanpa klaim `pv`; `POST /auth/register` memakai NID pegawai eksisting `7788001E`; *downgrade role* via `PUT /api/users/{nid}`. | `services/auth_service.py` (`check_login_rate_limit`, `record_login_attempt`, `_normalize_lockout_key`, `verify_dummy_password`, `validate_password_policy`, `create_access_token` dgn `jti`+`pv`, `revoke_token_jti`, `is_token_jti_revoked`); `controllers/auth_controller.py` (`_authenticate_core`, `_set_auth_cookies` `HttpOnly`+`Max-Age=28800`, blokir `DEFAULT_BCRYPT_HASH` di *strict env*); `services/rbac_middleware.py` (`get_current_user` cek `pv`+`jti`+`is_active`, `invalidate_account_cache`). | `tests/test_security_hardening.py::TestSecurityHardening.test_01_httponly_cookie_session_and_csrf_double_submit`<br>`tests/test_security_hardening.py::TestSecurityHardening.test_02_logout_revokes_jwt_jti_immediately`<br>`tests/test_security_hardening.py::TestSecurityHardening.test_07_production_gates_and_password_policy`<br>`tests/test_wave1_security_hotfix.py::TestWave1SecurityHotfix.test_02_register_lockdown_and_existing_nid_block`<br>`tests/test_wave1_security_hotfix.py::TestWave1SecurityHotfix.test_03_lockout_long_email_and_anti_enumeration`<br>`tests/test_wave1_security_hotfix.py::TestWave1SecurityHotfix.test_04_logout_post_csrf_cookie_ttl_origin_null_and_pv`<br>`tests/test_wave1_security_hotfix.py::TestWave1SecurityHotfix.test_08_change_password_jti_portal_sync_db_release_and_error_masking`<br>`tests/test_finalization_security_enterprise.py::TestFinalizationSecurityEnterprise.test_03_takeover_and_anti_enumeration` | `VERIFIED_PASS` |
| **3. CSRF & Origin Spoofing**<br>Mutasi *cross-site* berbasis cookie `HttpOnly` tanpa token CSRF; pemalsuan `Origin` (`Origin` asing / `Origin: null`); logout via `GET`; pembajakan WebSocket lewat `?token=`; *replay* *nonce* popup OAuth. | `POST /api/room/save` atau `POST /api/pelatihan` via cookie tanpa `X-CSRF-Token`; `POST` dengan `Origin: https://evil-attacker.invalid` atau `Origin: null`; `GET /api/auth/logout`; `WS /ws?token=<jwt>` atau `WS` dgn `Origin: null`; *reuse* `/api/ws-ticket` & `/oauth-popup-result?nonce=...`. | `services/rbac_middleware.py` (`_enforce_cookie_csrf` *double-submit* `hmac.compare_digest` + validasi `Host`/`Origin`); `controllers/auth_controller.py` (logout `POST`-only); `main.py` (`/ws` hanya terima `HttpOnly` cookie atau `/api/ws-ticket` sekali-pakai + `Origin` *allowlist*); `services/reservasi/google_oauth_email.py` (*popup nonce* sekali-pakai di `StateBackend`). *Invariant:* `/api/presensi/*` bebas `get_tdc_user_optional` agar HP peserta ber-cookie admin tidak kena CSRF `403`. | `tests/test_security_hardening.py::TestSecurityHardening.test_01_httponly_cookie_session_and_csrf_double_submit`<br>`tests/test_security_hardening.py::TestSecurityHardening.test_08_websocket_tiering_and_event_scoping`<br>`tests/test_wave1_security_hotfix.py::TestWave1SecurityHotfix.test_04_logout_post_csrf_cookie_ttl_origin_null_and_pv`<br>`tests/test_wave2_hardening.py::TestWave2Hardening.test_08_ws_hardening_broker_oauth_nonce_pixels_purge_lock_and_public_base_url`<br>`tests/test_finalization_security_enterprise.py::TestFinalizationSecurityEnterprise.test_06_csrf_enforcement_and_logout_post_only_jti_revoke`<br>`tests/test_presensi_qr.py::TestPresensiQR.test_07_public_submit_with_logged_in_httponly_cookie_no_csrf_403` | `VERIFIED_PASS` |
| **4. XSS & HTML Injection**<br>Stored XSS di CMS Portal TDC (`/api/page/save`); DOM XSS `v-html` di Vue 2; injeksi *inline script/handler* pada rute ketat; eksekusi skrip di *iframe* pratinjau email; *Open Redirect* via URL Copilot. | `<script>alert(1)</script><img src=x onerror=alert(1)><svg onload=alert(2)><a href='javascript:alert(3)'>`; `<img src='data:image/png;base64,...'>`; `javascript:alert(1)` / `//evil.com` pada navigasi Copilot; payload HTML email di *iframe*. | `controllers/reservasi/setting_controller.py` (`_clean_page_body` dengan `nh3` *allowlist* tag/atribut/skema `http`/`https`/`mailto`); `frontend_tdc_public/assets/vendor/purify.min.js` + `DOMPurify.sanitize` pada `v-html`; `main.py` (`security_headers` CSP `script-src 'self'` pada `/monitoring`, `/presensi/`, `/verify/cert/`; `FileSystemLoader` tanpa `from_string`); `public/js/features/email.js` (`iframe sandbox` tanpa `allow-scripts` & `allow-same-origin`); `frontend_tdc_public/assets/js/tdc_copilot.js` (regex `/^\/(?!\/)/`). | `tests/test_security_hardening.py::TestSecurityHardening.test_05_csp_cors_headers_and_ssrf_defense`<br>`tests/test_wave2_hardening.py::TestWave2Hardening.test_02_cms_nh3_sanitization_active_filter_and_setting_allowlist`<br>`tests/test_wave6_frontend_security.py::TestWave6FrontendSecurity.test_02_csp_scoping_strict_vs_vue2_legacy`<br>`tests/test_wave6_frontend_security.py::TestWave6FrontendSecurity.test_03_jinja2_filesystem_loader_dompurify_and_verify_bucket_removed`<br>`tests/test_wave6_frontend_security.py::TestWave6FrontendSecurity.test_05_email_iframe_sandbox_and_copilot_redirect_lazy_status`<br>`tests/test_finalization_security_enterprise.py::TestFinalizationSecurityEnterprise.test_05_xss_nh3_cms_sanitization`<br>`tests/test_presensi_qr.py::TestPresensiQR.test_08_security_headers_and_csp_presensi_page` | `VERIFIED_PASS` |
| **5. SQL Injection & Path Traversal**<br>SQLi pada endpoint pencarian/filter & login; `LIKE` *wildcard abuse*; Path Traversal (`../`, `%2F`, `\`, `subdir/../../`) dan *null-byte injection* pada media gambar, unduh backup, & `LocalFilesystemStorageAdapter`. | SQLi: `' OR 1=1 --`, `' UNION SELECT 1,2,3 --`, `'; DROP TABLE pegawai; --`, `" OR ""="`, `%27%20OR%201%3D1--` ke `/api/pegawai`, `/api/sertifikasi`, `/api/audit-log`, `/api/agenda/track`, `/api/ftp-catalog/search`, `/api/auth/login`. Path Traversal & Null-Byte: `../../etc/passwd`, `..%2F..%2Fetc%2Fpasswd`, `..\\..\\windows\\win.ini`, `subdir/../../.env`, `../../etc/passwd%00.jpg`, `monitoring_backup_test.json.gz%00.txt` ke `/images/carousels/{f}`, `/images/rooms/{f}`, backup download, & `LocalFilesystemStorageAdapter`. | SQLAlchemy ORM *bound parameters* + `escape_like()` di `services/sertifikasi_service.py`, `services/audit_service.py`, `controllers/master_controller.py`, `controllers/reservasi/agenda_controller.py`; *inverted index token* di `services/ftp_catalog_service.py`; `main.py` (`_serve_uploaded_media` pakai `os.path.basename`); `services/backup_monitoring_service.py` (`resolve_backup_path`); `controllers/reservasi/backup_controller.py` (`download_backup`); `services/storage_backend.py` (`LocalFilesystemStorageAdapter._resolve` SHA-256 *shard* + `realpath` prefix guard). *Gap:* lihat `F-PRE-02`. | `tests/test_security_sqli_traversal_pre_vps.py::TestSecuritySqliAndPathTraversalPreVps.test_01_sqli_fuzzing_search_and_login_endpoints`<br>`tests/test_security_sqli_traversal_pre_vps.py::TestSecuritySqliAndPathTraversalPreVps.test_02_path_traversal_media_and_backup_endpoints`<br>`tests/test_security_sqli_traversal_pre_vps.py::TestSecuritySqliAndPathTraversalPreVps.test_03_local_filesystem_storage_adapter_traversal_and_null_byte` | `VERIFIED_PASS_WITH_GAP_NOTE` |
| **6. SSRF & IP Spoofing**<br>SSRF ke metadata cloud (`169.254.169.254`, `metadata.google.internal`), loopback, IP privat, atau port non-layanan via Omniroute URL, SMTP test-email, atau Google Sheet Ellipse; pemalsuan `X-Forwarded-For` kiri. | Omniroute: `http://169.254.169.254/latest/meta-data`, `http://metadata.google.internal/computeMetadata/v1`, `http://10.20.30.40:8080/v1`, `http://127.0.0.1:5432/v1`, header `X-AI-Base-URL` oleh Guest; `POST /api/settings/test-email` ke `127.0.0.1:587`, `169.254.169.254:587`, `smtp.gmail.com:6379/22/80`; `normalize_google_sheet_export_url('file:///etc/passwd')`; `X-Forwarded-For: 1.2.3.4, 203.0.113.77, 10.0.0.2`. | `services/ai_copilot_service.py` (`_validate_omniroute_base_url`, `_validate_model_name`, `resolve_ai_config` abaikan header non-admin/non-BYOK); `services/reservasi/email_service.py` (`validate_smtp_target` blokir IP privat/loopback/link-local & batasi port SMTP); `services/ellipse_sync_service.py` (`normalize_google_sheet_export_url` *allowlist* `docs.google.com`); `services/audit_service.py` (`_client_ip` *rightmost untrusted hop* vs `FORWARDED_ALLOW_IPS` & `TRUST_PROXY_HEADERS`). | `tests/test_security_hardening.py::TestSecurityHardening.test_05_csp_cors_headers_and_ssrf_defense`<br>`tests/test_wave1_security_hotfix.py::TestWave1SecurityHotfix.test_07_boundary_gates_ssrf_db_viewer_ai_and_health`<br>`tests/test_wave2_hardening.py::TestWave2Hardening.test_03_contact_send_rate_limit_honeypot_crlf_and_xff_anti_spoof`<br>`tests/test_wave2_hardening.py::TestWave2Hardening.test_04_test_email_anti_exfil_and_ssrf_guard`<br>`tests/test_finalization_security_enterprise.py::TestFinalizationSecurityEnterprise.test_04_ssrf_guards_smtp_and_omniroute` | `VERIFIED_PASS` |
| **7. File Upload Abuse, ZIP/Gzip-Bomb & Formula/CRLF Injection**<br>Upload raksasa penyebab OOM; *spoofing* ekstensi/magic bytes; XLSX zip-bomb & Gzip-bomb; PDF MediaBox raksasa; *decompression bomb* citra; kebocoran EXIF/GPS selfie; Formula Injection Excel/CSV; CRLF Header Injection. | Payload `>4 MB`/`5 MB`; `fake.xlsx` berisi `%PDF-1.7`; `bad.png` berisi `<svg onload=alert(1)>`; `bomb.xlsx` 34 MB terkompresi; `bomb.json.gz` `>500x` rasio; PDF MediaBox `12000x8000` pt; JPEG ber-`GPSInfo` EXIF; sel Excel `=HYPERLINK(...)`, `+Divisi`, `-cmd|/c calc`, `@SUM(1,2)`; nama file `'bad"name\r\nX-Injected: 1'`. | `services/upload_security.py` (`read_upload_bytes_sync/async` *chunk* 64 KB cap HTTP `413`, `validate_pdf_magic`, `detect_image_mime`, `validate_image_magic_and_decode`, `validate_xlsx_zip_bomb`, `validate_pdf_mediabox_for_render`, `MAX_IMAGE_PIXELS=25000000`); `services/reservasi/presensi_service.py` (`sanitize_and_compress_photo_bytes` *strip* EXIF/GPS, `sanitize_signature_png_bytes`); `services/restore_service.py` (`decompress_gzip_safely`); `services/export_security.py` (`sanitize_spreadsheet_cell`, `make_write_only_cell`, `build_content_disposition`). | `tests/test_wave5_perf_upload_export.py::TestWave5UploadAndMediaBoxSecurity.test_upload_413_and_magic_bytes_guards`<br>`tests/test_wave5_perf_upload_export.py::TestWave5UploadAndMediaBoxSecurity.test_sync_handlers_non_blocking_and_optimize_outside_for_update`<br>`tests/test_wave5_perf_upload_export.py::TestWave5ExportSecurityAndWriteOnly.test_formula_sanitization_preserves_numbers_and_escapes_triggers`<br>`tests/test_wave5_perf_upload_export.py::TestWave5ExportSecurityAndWriteOnly.test_exporters_sanitize_formulas_and_preserve_yellow_fill`<br>`tests/test_wave10_restore.py::TestWave10Restore.test_03_gzip_bomb_and_invalid_payload_rejected`<br>`tests/test_finalization_security_enterprise.py::TestFinalizationSecurityEnterprise.test_07_formula_excel_sanitization`<br>`tests/test_finalization_security_enterprise.py::TestFinalizationSecurityEnterprise.test_08_upload_size_413_and_magic_bytes`<br>`tests/test_presensi_qr.py::TestPresensiQR.test_06_photo_sanitization_exif_strip_and_limits` | `VERIFIED_PASS` |
| **8. Security Misconfiguration & Secret Exposure**<br>Startup di `staging`/`production` tanpa secret kuat; terbukanya `/db-viewer`, daftar akun, atau registrasi publik di *strict env*; kebocoran SMTP password, AI API key, atau ciphertext Fernet; eksfiltrasi SMTP password; kebocoran *stack trace*. | `APP_ENV=staging/production` dengan `JWT_SECRET_KEY` pendek, `APP_ENCRYPTION_KEY` kosong, `CRON_SECRET` kosong, `DATABASE_URL` SQLite; akses `/db-viewer` & `/api/database/*` saat `ENABLE_DB_VIEWER=1`; ekspor backup saat `smtp_password` & `ai_gemini_api_key` tersimpan; `POST /api/settings/test-email` host `evil-smtp.example.org` + `password=''`; `RuntimeError('SECRET_INTERNAL_DSN_LEAK')` di `admin_controller`. | `config/settings.py` (`is_strict_env`, `validate_startup_settings` *fail-fast*); `services/crypto_service.py` (`encrypt_secret`, `decrypt_secret` Fernet HKDF-SHA256 `enc:v1:`); `controllers/reservasi/backup_controller.py` (`_mask_setting_value`); `services/backup_monitoring_service.py` (redaksi secret & `BINARY_OMITTED`); `controllers/reservasi/setting_controller.py` (`_PUBLIC_SETTING_ALLOWLIST`); `services/reservasi/email_service.py` (`get_smtp_config` anti-inherit password); `controllers/admin_controller.py` (`error_id` *masking*). | `tests/test_security_hardening.py::TestSecurityHardening.test_03_fernet_secret_encryption_and_backup_redaction`<br>`tests/test_security_hardening.py::TestSecurityHardening.test_07_production_gates_and_password_policy`<br>`tests/test_wave1_security_hotfix.py::TestWave1SecurityHotfix.test_01_settings_validation_and_fail_fast`<br>`tests/test_wave1_security_hotfix.py::TestWave1SecurityHotfix.test_07_boundary_gates_ssrf_db_viewer_ai_and_health`<br>`tests/test_wave1_security_hotfix.py::TestWave1SecurityHotfix.test_08_change_password_jti_portal_sync_db_release_and_error_masking`<br>`tests/test_wave2_hardening.py::TestWave2Hardening.test_02_cms_nh3_sanitization_active_filter_and_setting_allowlist`<br>`tests/test_wave2_hardening.py::TestWave2Hardening.test_04_test_email_anti_exfil_and_ssrf_guard`<br>`tests/test_ai_copilot_rbac.py::TestAiCopilotRbacAndQuota.test_01_public_and_admin_settings_never_leak_api_keys` | `VERIFIED_PASS` |
| **9. Keamanan Fitur Spesifik (AI Copilot, Controlled DB Restore, Presensi QR & PII)**<br>Eskalasi tool AI Copilot; *replay* token HitL `300s`; penyalahgunaan DB Restore untuk menimpa `audit_log`/`login_attempt` atau mengaktifkan user `[REDACTED]`; panen `presensi_token` & PII publik; *bypass* Gate Hari-H WIB; tebakan token QR. | Guest/Manajemen/Staff memanggil `reset_user_password_admin` atau `preview_batch_approval`; Staff `POST /api/ai/agent/confirm` milik Admin; *replay* `action_id`; `POST /api/backup/restore/execute` tanpa `ALLOW_WEB_DB_RESTORE=1`, frasa salah, password salah, atau file berubah pasca-preview; snapshot berisi `[REDACTED]`, `TAMPERED_AUDIT`, `<script>alert(1)</script>`; `/api/agenda/track` *wildcard*; submit presensi di luar hari-H/rejected. | `services/ai_tools_registry.py` (`resolve_copilot_caps` dari JWT, filter skema per tier+intent, `_create_pending_action` `_CONFIRM_TTL_SEC=300.0` + `hitl:` *single-use* `StateBackend`); `services/restore_service.py` (8 lapis: flag, admin+step-up+`"PULIHKAN DATABASE"`, `preview_token` SHA-256 *match*, `PROTECTED_MONITORING_TABLES`, `!LOCKED_`, `_clean_page_body`, transaksi atomik+`reset_sequence`); `services/sertifikat_eksternal_service.py` (`generate_qr_token` `secrets.token_urlsafe(24)` = 192-bit); `services/reservasi/presensi_service.py` (WIB date gate, dedup, `rl:presensi_`, retensi H+30); `controllers/reservasi/agenda_controller.py` (kode persis + masking PII). | `tests/test_security_hardening.py::TestSecurityHardening.test_04_public_track_pii_masking_and_guest_owner_isolation`<br>`tests/test_security_hardening.py::TestSecurityHardening.test_06_state_backend_hitl_persistence_and_circuit_breaker`<br>`tests/test_wave2_hardening.py::TestWave2Hardening.test_01_public_pii_and_presensi_token_harvesting_blocked`<br>`tests/test_ai_copilot_rbac.py::TestAiCopilotRbacAndQuota.test_02_rbac_tier_status_and_tool_filtering`<br>`tests/test_ai_copilot_rbac.py::TestAiCopilotRbacAndQuota.test_03_backend_hard_guard_and_viewer_nid_scoping`<br>`tests/test_ai_copilot_rbac.py::TestAiCopilotRbacAndQuota.test_05_agent_hitl_admin_password_reset_and_audit`<br>`tests/test_wave10_restore.py::TestWave10Restore.test_01_rbac_and_feature_flag_gates`<br>`tests/test_wave10_restore.py::TestWave10Restore.test_02_step_up_password_confirmation_and_single_use_token`<br>`tests/test_wave10_restore.py::TestWave10Restore.test_04_audit_immutability_redacted_secrets_binary_and_xss_protection`<br>`tests/test_wave10_restore.py::TestWave10Restore.test_05_transaction_atomicity_rollback`<br>`tests/test_presensi_qr.py::TestPresensiQR.test_01_five_approval_paths_generate_token`<br>`tests/test_presensi_qr.py::TestPresensiQR.test_03_wib_date_gate_enforcement`<br>`tests/test_presensi_qr.py::TestPresensiQR.test_09_track_visibility_exact_code_vs_keyword`<br>`tests/test_presensi_qr.py::TestPresensiQR.test_13_token_rotation_rate_limit_and_cron_retention` | `VERIFIED_PASS` |

---

## 3. Pilar B — Hasil Lengkap 4 Pengujian Tambahan Pra-VPS

### 3.1 Uji 1 — Supply Chain (`pip-audit`) & Container Image Scan (`trivy`)

#### A. Hasil Pemindaian Dependensi Python (`pip-audit`)
Sesuai kebijakan *Report-First*, `requirements.txt` dan `requirements-enterprise.txt` dipindai apa adanya tanpa mutasi paksa:

| Berkas Dependensi | Jumlah Paket Diaudit | Kerentanan (`CVE`) Ditemukan | Status |
|---|---|---|---|
| [`requirements.txt`](./requirements.txt) | `53` paket | `0` (`No known vulnerabilities found`) | **BERSIH (0 CVE)** |
| [`requirements-enterprise.txt`](./requirements-enterprise.txt) | `67` paket | `0` (`No known vulnerabilities found`) | **BERSIH (0 CVE)** |

#### B. Hasil Build & Pemindaian Container Image (`pln-tdc-portal:wave12`)
- **Hasil Build:** `docker build -t pln-tdc-portal:wave12 .` selesai dengan exit code `0`, ukuran image `849 MB`, berbasis `python:3.12-slim` (OS Debian `13.8`), berjalan sebagai user non-root `appuser` (`uid 10001`).
- **Ringkasan Trivy (`aquasec/trivy:latest`):**

| Target Scan | `CRITICAL` | `HIGH` | `MEDIUM` | `LOW` | `UNKNOWN` | Total | Temuan dengan `FixedVersion` Tersedia |
|---|---|---|---|---|---|---|---|
| OS Debian `13.8` (`debian`) | `0` | `54` | `89` | `100` | `15` | `258` | `3` (`libzstd1` HIGH; `login.defs` & `passwd` UNKNOWN) |
| Paket Python `/opt/venv` (`python-pkg`) | `0` | `1` | `6` | `2` | `0` | `9` | `9` (`setuptools` `70.3.0`: 3 temuan; `pip` `25.0.1`: 6 temuan) |
| **Total Gabungan Image** | **`0`** | **`55`** | **`95`** | **`102`** | **`15`** | **`267`** | **`12` (*fixable* di upstream)** |

#### C. Evaluasi Reachability & Rekomendasi Patch Aman (*Post-Review*)

| Target & Paket | Versi Terpasang | CVE / Advisory | Severity | Versi Patch (`FixedVersion`) | Evaluasi Reachability & Rekomendasi Aman |
|---|---|---|---|---|---|
| `Python` — `setuptools` | `70.3.0` | `CVE-2025-47273` (HIGH), `CVE-2026-59890` (MEDIUM), `GHSA-xmj3-9gf7-h52w` (LOW) | `HIGH`/`MED`/`LOW` | `78.1.1` / `83.0.0` / `84.1.0` | *Build/packaging tool* di `/opt/venv`; **tidak di-import oleh runtime HTTP FastAPI**. Rekomendasi: naikkan `setuptools>=84.1.0` di stage *builder* `Dockerfile` (atau hapus `pip`/`setuptools` dari `/opt/venv` *runtime*). |
| `Python` — `pip` | `25.0.1` | `CVE-2025-8869`, `CVE-2026-3219`, `CVE-2026-6357`, `CVE-2026-8643`, `CVE-2026-13346` (MEDIUM); `CVE-2026-1703` (LOW) | `MEDIUM`/`LOW` | `25.3` / `26.0` / `26.1` / `26.1.2` / `26.2.0` | CLI *installer* di `/opt/venv`; **tidak pernah dipanggil oleh aplikasi FastAPI saat runtime**. Rekomendasi: `pip install --upgrade pip>=26.2.0` saat build image. |
| `Debian 13.8` — `libzstd1` | `1.5.7+dfsg-1` | `CVE-2026-124851` | `HIGH` | `1.5.7+dfsg-1+deb13u1` | Pustaka kompresi bersama level OS. Rekomendasi: tambahkan `apt-get upgrade -y` pada stage *runtime* `Dockerfile` saat jendela pemeliharaan. |
| `Debian 13.8` — `login.defs`, `passwd` | `1:4.17.4-2` | `CVE-2026-135901` | `UNKNOWN` | `1:4.17.4-2+deb13u1` | Utilitas shadow auth OS; container berjalan non-root `uid 10001` (`/usr/sbin/nologin`) tanpa login interaktif. Ikut ter-patch lewat `apt-get upgrade -y`. |
| `Debian 13.8` — `bsdutils`, `util-linux`, `libsqlite3-0`, `libssl3t64`, `openssl`, dll. | Bawaan `python:3.12-slim` (`13.8`) | 53 `HIGH` berstatus `46 affected` + `7 fix_deferred` | `HIGH` | Belum tersedia *patch* dari Debian upstream | Tidak ada *fix* Debian upstream saat pemindaian; aplikasi memakai PostgreSQL 16 (bukan SQLite runtime) dan terminasi TLS eksternal ditangani Nginx Host. Pantau *base image digest* `python:3.12-slim` secara berkala dengan Trivy di CI. |

#### D. Perintah Reproduksi Uji 1

```bash
# 1. Audit dependensi Python tanpa mengubah virtualenv proyek
python3 -m venv /tmp/sec_audit_venv
/tmp/sec_audit_venv/bin/pip install -q pip-audit
/tmp/sec_audit_venv/bin/pip-audit -r requirements.txt
/tmp/sec_audit_venv/bin/pip-audit -r requirements-enterprise.txt
rm -rf /tmp/sec_audit_venv

# 2. Build & scan image Docker dengan Trivy
docker build -t pln-tdc-portal:wave12 .
mkdir -p /tmp/trivy-cache
docker run --rm -v /var/run/docker.sock:/var/run/docker.sock -v /tmp/trivy-cache:/root/.cache/ \
  aquasec/trivy:latest image --format table --severity CRITICAL,HIGH,MEDIUM,LOW pln-tdc-portal:wave12
```

---

### 3.2 Uji 2 — Stack Docker Terisolasi, OWASP ZAP Baseline Scan & Live Fuzzing SQLi/Path Traversal

#### A. Lingkungan Container Uji Terisolasi
Simulasi dijalankan pada jaringan internal `tdc-sec-audit-net` tanpa menyentuh `.env` atau DB produksi:
- **Database:** `postgres:16-alpine` (`tdc-sec-pg`, `--memory 1024m`, port loopback `127.0.0.1:5439`).
- **Aplikasi:** `pln-tdc-portal:wave12` (`tdc-sec-app`, `--memory 1536m`, `WEB_CONCURRENCY=1`, `APP_ENV=staging`, `STORAGE_BACKEND=local_fs` dengan volume owner `10001:10001`, seluruh flag ketat `AUTO_MIGRATE_ON_STARTUP=0`, `ALLOW_SQLITE_DEV=0`, `ALLOW_DATA_RESET=0`, `ALLOW_WEB_DB_RESTORE=0`, `ENABLE_DB_VIEWER=0`, `ALLOW_PUBLIC_REGISTRATION=0`, `ALLOW_PUBLIC_ACCOUNT_DIRECTORY=0`, `SEED_DEMO_DATA=0`).
- **Probes Kesiapan:** `GET /livez` mengembalikan HTTP `200` (`{"status":"alive"}`) dan `GET /readyz` mengembalikan HTTP `200` (`{"status":"ready","checks":{"database":true,"storage":true}}`).

#### B. Hasil OWASP ZAP Baseline Scan (`zaproxy/zap-stable:latest`)
- **Cakupan Spider:** `74` URL di-crawl (`57` endpoint terdeteksi pada `http://tdc-sec-app:8000`; exit code `2` menandakan ada alert `WARN-NEW`, bukan *crash*).
- **Ringkasan Hasil:** **`0` FAIL-NEW**, **`4` WARN-NEW**, **`58` PASS**. *(Catatan teknis: digunakan image resmi identik `zaproxy/zap-stable:latest` dari Docker Hub karena pull dari `ghcr.io` ter-throttle jaringan.)*

| Plugin ID | Nama Alert ZAP | Risk Level | Jumlah Instance | Target / Bukti Aktual | Analisis Teknis & Tindak Lanjut |
|---|---|---|---|---|---|
| `10003` | Vulnerable JS Library | `High` | `2` | `axios v0.25.0` (`/assets/js/axios.min.js`) dan `DOMPurify 3.2.4` (`/assets/vendor/purify.min.js`) | Bagian dari temuan `F-PRE-03`. Kedua berkas berada di aset frontend statis lokal (air-gap 0 CDN). Direkomendasikan pembaruan terkendali `purify.min.js >= 3.4.17` dan `axios.min.js` versi stabil terbaru di rilis pemeliharaan berikutnya. |
| `10055` | CSP: Wildcard Directive | `Medium` | `4` | `connect-src 'self' ws: wss:` pada `/`, `/?login=1`, `/monitoring` | Diperlukan agar WebSocket `/ws` berfungsi di HTTP lokal maupun HTTPS reverse proxy. Di produksi dapat dipersempit ke `wss://tdc.pln-npservices.com` jika seluruh akses wajib HTTPS. |
| `10055` | CSP: script-src unsafe-eval | `Medium` | `3` | Rute `/` (`http://tdc-sec-app:8000`, `/`, `/?login=1`) | **Catatan Jujur CSP Legacy Vue 2:** Vue 2 *runtime-with-compiler* pada `/` dan `/dashboard` membutuhkan `'unsafe-eval'` dan `'unsafe-inline'`, sehingga sengaja di-scope hanya untuk rute legacy tersebut dan **ditargetkan migrasi SPA penuh pada Fase 3 (`ENT-24`)**. Sementara itu, rute modern `/monitoring`, `/presensi/`, dan `/verify/cert/` **sudah menerapkan `script-src 'self'` ketat** (terkonfirmasi langsung pada bukti ZAP `/monitoring`). |
| `10055` | CSP: script-src unsafe-inline | `Medium` | `3` | Rute `/` (`http://tdc-sec-app:8000`, `/`, `/?login=1`) | Sama seperti di atas: dibatasi pada template legacy Vue 2 (`/` dan `/dashboard`); HTML CMS disanitasi di server (`nh3`) dan di browser (`DOMPurify`). |
| `10055` | CSP: style-src unsafe-inline | `Medium` | `4` | Rute `/` dan `/monitoring` | Diperlukan oleh komponen inline style Vuetify/UI dinamis; risiko eksekusi skrip tetap diblokir oleh `script-src 'self'` (di `/monitoring`) dan `object-src 'none'`. |
| `10003` | Vulnerable JS Library | `Low` | `1` | `vue.min.js v2.7.14` (`CVE-2024-9506`) | Bagian dari `F-PRE-03`; terkait komponen legacy Vue 2 yang masuk rencana penggantian pada Fase 3 (`ENT-24`). |
| `10027` | Information Disclosure - Suspicious Comments | `Informational` | `12` | Komentar HTML/JS mengandung kata kunci umum (`ADMIN`, `USER`, `SELECT`, `DB`) | *False positive* berisiko rendah dari penanda navigasi developer pada template dan `public/js/core/data.js` (tidak memuat kredensial, secret, maupun DSN). |
| `10109` | Modern Web Application | `Informational` | `4` | Rute `/` & `/monitoring` (`<noscript>`, link dinamis) | Sekadar informasi struktur aplikasi SPA/AJAX modern. |

#### C. Hasil Live Fuzzing SQL Injection & Path Traversal (`http://127.0.0.1:8088`)
- **Live SQL Injection (`30/30` PASS):** 5 payload SQLi (`' OR 1=1 --`, `' UNION SELECT 1,2,3 --`, `'; DROP TABLE pegawai; --`, `" OR ""="`, `%27%20OR%201%3D1--`) dikirimkan ke 6 endpoint (`GET /api/pegawai`, `GET /api/sertifikasi`, `GET /api/audit-log`, `GET /api/agenda/track`, `GET /api/ftp-catalog/search`, dan `POST /api/auth/login`). Hasil: 25 request pencarian mengembalikan HTTP `200` dengan `0` kebocoran data (`audit-log` hanya mencocokkan log payload itu sendiri secara literal), 5 request login mengembalikan HTTP `401 INVALID_CREDENTIALS`, dan integritas tabel `pegawai` pasca-payload `DROP TABLE` tetap utuh (`post_sqli_pegawai_total = 4`).
- **Live Path Traversal (`12/14` PASS + 2 temuan `F-PRE-02`):**
  - Seluruh 6 uji traversal pada rute publik (`/images/carousels/...`, `/images/rooms/...` termasuk traversal URL-encoded, Windows backslash, `subdir/../../.env`, dan null-byte `.jpg`/`.png`) mengembalikan HTTP `404` dengan `leaked_sensitive = false`.
  - 6 dari 8 uji traversal terautentikasi Admin pada `/api/admin/backups/download/...` dan `/api/backup/download/...` ditolak bersih dengan HTTP `404`/`400`.
  - **2 temuan `LOW` (`F-PRE-02`):** Payload `monitoring_backup_test%00.json.gz` pada `/api/admin/backups/download/` memicu HTTP `500` dan `test%00.json` pada `/api/backup/download/` memicu pemutusan koneksi ASGI (`RemoteProtocolError`) akibat `ValueError` dari `os.path.realpath()` terhadap karakter NUL (`\x00`), namun **0 data bocor** dan endpoint hanya dapat diakses oleh role **Admin**.

#### D. Perintah Reproduksi Uji 2

```bash
# 1. Jalankan ZAP Baseline terhadap container aplikasi uji di network tdc-sec-audit-net
mkdir -p /tmp/tdc_zap_wrk && chmod 777 /tmp/tdc_zap_wrk
docker run --rm --network tdc-sec-audit-net -v /tmp/tdc_zap_wrk:/zap/wrk/:rw \
  zaproxy/zap-stable:latest zap-baseline.py -t http://tdc-sec-app:8000 \
  -J zap_report.json -r zap_report.html -w zap_report.md

# 2. Jalankan suite hermetic SQLi & Path Traversal (Stage #39)
.venv/bin/python -m pytest -q tests/test_security_sqli_traversal_pre_vps.py
```

---

### 3.3 Uji 3 — Simulasi Load Test / Anti-DDoS & Profiling RAM Container VPS

#### A. Fase A — Concurrent Load Test & Memory Profiling (`--memory 1536m`, `WEB_CONCURRENCY=1`)
Simulasi beban konkuren dikirimkan ke `http://127.0.0.1:8088` menggunakan `httpx.AsyncClient` (`50` koneksi konkuren, total `800` request across 6 rute: `/`, `/livez`, `/readyz`, `/api/health`, `/api/room`, `/api/agenda/matrix?target_date=2026-12-01`) sembari merekam `docker stats` (`Dokumentasi_Uji/security_pre_vps/docker_stats.log`):

| Metrik Pengukuran | Hasil Aktual Terukur | Batas Aman / Target VPS |
|---|---|---|
| Total Request / Concurrency | `800` request / `50` concurrent clients | Simulasi trafik puncak lobi + API publik |
| Distribusi Status HTTP | `800` HTTP `200` (`0` error `4xx`/`5xx`) | `0%` error rate |
| Durasi Total & Throughput | `3,374 detik` / **`237,08 req/s`** | Memadai untuk beban 1 worker async |
| Latency (`min` / `p50` / `p95` / `p99` / `max`) | `25,43 ms` / **`140,28 ms`** / **`608,59 ms`** / **`850,70 ms`** / `1206,79 ms` | Responsif tanpa timeout |
| Memori Container App (`tdc-sec-app`) | Baseline **`230,2 MiB`** -> Puncak **`232,7 MiB`** (`15,15%` dari limit `1536 MiB`) | Headroom `> 1.300 MiB` |
| Memori Container DB (`tdc-sec-pg`) | Baseline **`37,2 MiB`** -> Puncak **`46,21 MiB`** (`4,51%` dari limit `1024 MiB`) | Headroom `> 975 MiB` |

#### B. Fase B — Verifikasi Rate-Limit / Anti-Bruteforce (`HTTP 429`)

| Skenario Burst Uji | Total Request | HTTP `429` Pertama Terpicu | Status |
|---|---|---|---|
| `POST /api/contact/send` (spam formulir kontak publik) | `8` | Request ke-**6** (`5 x 200`, lalu `3 x 429`) | **VERIFIED (`429` Aktif)** |
| `POST /api/auth/login` (NID sama, password salah berulang) | `7` | Request ke-**6** (`5 x 401`, lalu `2 x 429`; batas `LOGIN_MAX_FAILS_PER_NID=5`) | **VERIFIED (`429` Aktif)** |
| `POST /api/auth/login` (NID berbeda-beda dari IP yang sama) | `25` | Request ke-**6** pada fase ini (akumulasi ke-**21** dari IP uji; batas `LOGIN_MAX_FAILS_PER_IP=20`) | **VERIFIED (`429` Aktif)** |

#### C. Rancangan Lapisan Proteksi Anti-DDoS & Bruteforce di VPS Produksi
Karena aplikasi container (`uvicorn` 1 worker) tidak boleh menerima lonjakan *flood* L7 langsung tanpa penyaring depan, arsitektur produksi menerapkan pertahanan berlapis (sudah dipasangkan lengkap pada [`VPS_DEPLOYMENT_GUIDE.md`](./VPS_DEPLOYMENT_GUIDE.md) §8.1):
1. **Lapis 1 — Network Firewall (`UFW` + `Fail2ban`):** Hanya membuka port `22`, `80`, dan `443`; port `8000` terikat ke `127.0.0.1` dan port `5432` tertutup dari publik.
2. **Lapis 2 — Edge WAF / Cloudflare (atau WAF Korporat PLN):** Menyerap *volumetric/L7 flood* & bot sebelum menyentuh VPS, dengan `set_real_ip_from` di Nginx agar IP klien asli tetap terbaca akurat.
3. **Lapis 3 — Nginx Reverse Proxy (`limit_req_zone` & `limit_conn_zone`):** Memisahkan *zone* ketat login `/api/auth/login` & `/auth/login` (`10r/m`, `burst=5`), API umum `/api/` (`30r/s`, `burst=60`), halaman publik `/` (`20r/s`, `burst=40`), batas `40` koneksi konkuren per IP, `limit_req_status 429`, `server_tokens off`, serta blok khusus `/ws` tanpa throttling agresif.
4. **Lapis 4 — Aplikasi FastAPI (`StateBackend`):** *Lockout* akun/IP berbasis database PostgreSQL (`LOGIN_MAX_FAILS_PER_NID=5`, `LOGIN_MAX_FAILS_PER_IP=20`), pembatasan `/api/contact/send` & `/api/presensi/*`, serta `_client_ip()` anti-spoofing XFF.

#### D. Perintah Reproduksi Uji 3

```bash
# Pantau statistik kontainer selama pengujian beban
docker stats --no-stream --format "{{.Name}},{{.CPUPerc}},{{.MemUsage}},{{.MemPerc}}" tdc-sec-app tdc-sec-pg

# Ringkasan metrik hasil eksekusi Chat 1 tersimpan di:
cat Dokumentasi_Uji/security_pre_vps/load_test_summary.json
```

---

### 3.4 Uji 4 — Verifikasi `STORAGE_BACKEND=local_fs` (`uid 10001`) & Full Suite PostgreSQL 16 Live

#### A. Verifikasi `STORAGE_BACKEND=local_fs` (`uid 10001:10001`)
Pengujian dilakukan ke container `tdc-sec-app` (`APP_ENV=staging`, `STORAGE_BACKEND=local_fs`) yang me-mount volume host dengan kepemilikan `10001:10001`:
- **Upload:** `POST /api/sertifikasi/3/upload-pdf` dengan berkas PDF uji `886 bytes`.
- **Verifikasi Disk Host:** Berkas tertulis langsung di shard storage `92/15/9215604cd3100f5168d00f2914a124ed079590eb997bc260e356fd3584b7f094_3_3155a4411158.pdf` dengan `stat` **`uid=10001`, `gid=10001`** (`886 bytes`), tanpa menyimpan biner ke tabel PostgreSQL.
- **Integritas Unduh (`SHA-256`):** `GET /api/sertifikasi/3/download-pdf` mengembalikan `886 bytes` dengan hash identik 100% antara input, file disk, dan output HTTP:
  `9d8464c42b746636d3457a1dd6ebc88f47846867035db29aaa062277f5562d51`.

#### B. Verifikasi Skema & Regresi Penuh terhadap PostgreSQL 16 Container Live (`127.0.0.1:5439/tdc_pg16_test`)
- **Alembic Round-Trip PG16:** `alembic upgrade head` (`0005_wave11_presensi_sertifikat`) -> `alembic downgrade -1` (`0004_enterprise_consolidation`) -> `alembic upgrade head` (`0005_wave11_presensi_sertifikat`) selesai **exit code `0`**.
- **Eksekusi `run_all_tests.py` terhadap PG16:** Lolos penuh Stage **1 s.d. 19** (termasuk seluruh test *security hardening*, RBAC, dual-role SSO, backup, AI Copilot, dan integrasi portal), lalu berhenti pada **Stage #20** (`tests/test_presensi_qr.py`) karena temuan **`F-PRE-01`**.
- **Eksekusi `pytest -q tests/` terhadap PG16:** **`263 passed, 14 failed`** (`131,07 detik`), dengan rincian penyebab kegagalan 100% teridentifikasi:
  - **12 gagal** di `tests/test_presensi_qr.py`: disebabkan **`F-PRE-01`** (`config/database.py:seed_demo_data()` menyisipkan `room_id=1..20` tanpa memanggil `reset_sequence()` untuk tabel `reservasi.room`, sehingga `INSERT` ruang uji berikutnya gagal `UniqueViolation` pada `room_pkey`). *Aman di produksi/staging karena `SEED_DEMO_DATA=0`.*
  - **2 gagal** di `tests/test_wave2_hardening.py::test_08` & `tests/test_wave3_schema_integrity.py::test_03`: disebabkan **`F-PRE-04`** (asersi test menguji `_PURGE_LOCAL_LOCK` / `PRAGMA foreign_keys` khusus SQLite tanpa guard dialek PostgreSQL).

#### C. Batas Cakupan Arsitektur: Fase 1 Single-VPS vs Fase 3 Enterprise
Seluruh simulasi pada Uji 1–4 merepresentasikan **Fase 1 Single-VPS** (Docker Compose PostgreSQL 16 + `STORAGE_BACKEND=local_fs` + `WEB_CONCURRENCY=1`). Skalabilitas multi-pod Kubernetes, Managed Redis HA (`REDIS_URL` + RQ Worker), dan Object Storage S3/MinIO berada di luar cakupan VPS tunggal ini dan telah disiapkan arsitekturnya pada **Fase 3** di [`ENTERPRISE_SCALING_GUIDE.md`](./ENTERPRISE_SCALING_GUIDE.md).

#### D. Perintah Reproduksi Uji 4

```bash
# 1. Alembic round-trip pada PostgreSQL 16 uji
APP_ENV=test DATABASE_URL=postgresql://tdc_sec:SecAuditPass2026@127.0.0.1:5439/tdc_pg16_test \
  .venv/bin/alembic upgrade head && \
APP_ENV=test DATABASE_URL=postgresql://tdc_sec:SecAuditPass2026@127.0.0.1:5439/tdc_pg16_test \
  .venv/bin/alembic downgrade -1 && \
APP_ENV=test DATABASE_URL=postgresql://tdc_sec:SecAuditPass2026@127.0.0.1:5439/tdc_pg16_test \
  .venv/bin/alembic upgrade head

# 2. Suite regresi & pytest terhadap PostgreSQL 16 uji
TEST_DATABASE_URL=postgresql://tdc_sec:SecAuditPass2026@127.0.0.1:5439/tdc_pg16_test \
  .venv/bin/python run_all_tests.py
TEST_DATABASE_URL=postgresql://tdc_sec:SecAuditPass2026@127.0.0.1:5439/tdc_pg16_test \
  .venv/bin/python -m pytest -q tests/
```

---

## 4. Pemisahan Jujur: Otomatis Terbawa ke VPS vs Wajib Diulang di VPS Staging / VAPT & WAF PLN

| Kontrol Keamanan / Pengujian | Otomatis Terbawa ke VPS (Dari Kode & Image `Wave 12`) | Wajib Diulang / Diverifikasi di VPS Staging & Jaringan PLN |
|---|---|---|
| **RBAC, JWT JTI/PV, CSRF Double-Submit, Lockout & `StateBackend` PG** | **Ya (1:1)** — dikunci di `services/rbac_middleware.py`, `services/auth_service.py`, `controllers/`. | Uji sesi login lintas browser/HP di domain publik `https://tdc.pln-npservices.com` & pastikan `PUBLIC_BASE_URL` + `ALLOWED_ORIGINS` persis cocok. |
| **Proteksi SQLi, Path Traversal, Upload 413/Magic-Bytes, Formula Sanitization & `nh3`/`DOMPurify`** | **Ya (1:1)** — seluruh validasi streaming & sanitasi ada di kode aplikasi + container non-root `uid 10001`. | Uji unggah PDF/TTD/foto presensi nyata melalui Nginx HTTPS (`client_max_body_size 10m`) ke `/srv/tdc/docs` host VPS (`chown 10001:10001`). |
| **Fail-Fast Startup (`APP_ENV=staging`/`production`) & Enkripsi Fernet** | **Ya (1:1)** — server menolak menyala jika secret lemah atau SQLite aktif. | Verifikasi `.env` VPS memakai `JWT_SECRET_KEY`, `APP_ENCRYPTION_KEY`, `CRON_SECRET`, dan `POSTGRES_PASSWORD` unik baru (`chmod 600 .env`). |
| **Air-Gap Frontend (0 CDN, 0 CSS Gradient) & Strict CSP `/monitoring`, `/presensi/`, `/verify/cert/`** | **Ya (1:1)** — seluruh `.js`/`.css`/`.woff2` ter-bundle di repo/image Docker. | Verifikasi via DevTools browser bahwa gembok SSL HTTPS aktif tanpa *mixed-content* dan jalur publik QR `/presensi/{token}` lancar lewat jaringan seluler non-VPN. |
| **Hardening OS VPS (SSH Key, `PermitRootLogin no`, UFW `22/80/443`, Swap 2 GB, Fail2ban)** | Tidak (level host Ubuntu VPS). | **Wajib dieksekusi & diaudit ulang** di VPS mengikuti [`VPS_DEPLOYMENT_GUIDE.md`](./VPS_DEPLOYMENT_GUIDE.md) §4 & `sudo ss -tulpn`. |
| **Nginx Rate-Limit (`limit_req_zone`/`limit_conn`), TLS Certbot & WAF/Cloudflare (`set_real_ip_from`)** | Konfigurasi contoh siap pakai tersedia di `VPS_DEPLOYMENT_GUIDE.md` §8.1. | **Wajib dipasang & diuji** langsung pada Nginx host VPS + uji `429` dan pembacaan IP klien asli di `audit_log` setelah WAF aktif. |
| **SMTP Relay Korporat PLN, Whitelist Firewall & Cron Harian (`02:00` & `09:00` WIB)** | Adapter SMTP & proteksi SSRF relay sudah terbawa di kode. | **Wajib diuji** di VPS staging dengan `EMAIL_RECIPIENT_ALLOWLIST` tim penguji IT + simulasi `backup_vps.sh` dan drill restore `pg_dump` (§10.4). |
| **Penetration Testing / VAPT Resmi Tim Security PLN** | Tidak (butuh target live ber-domain, WAF, & topologi final PLN). | **Wajib dilaksanakan** Tim IT/Security PLN di lingkungan VPS Staging/Pre-Prod sebelum pemutusan transisi `APP_ENV=production` dan integrasi SSO Portal PLN (`ENT-08`). |

---

## 5. Lampiran Indeks Artefak Bukti Lokal (`Dokumentasi_Uji/security_pre_vps/`)

Seluruh berkas mentah hasil eksekusi Chat 1 tersimpan lokal pada direktori [`Dokumentasi_Uji/security_pre_vps/`](./Dokumentasi_Uji/security_pre_vps/) dan otomatis diabaikan oleh [`.gitignore`](./.gitignore) (`Dokumentasi_Uji/`) agar tidak mengotori repositori Git.

| # | Nama Berkas Bukti | Keterangan Isi |
|---|---|---|
| 1 | `SUMMARY_EVIDENCE.json` | Ringkasan terstruktur seluruh angka Pilar A, Uji 1–4, 5 temuan (`F-PRE-01`..`F-PRE-05`), dan bukti pembersihan container/temp. |
| 2 | `pilar_a_test_inventory.json` | Pemetaan lengkap 9 kategori serangan ke mekanisme pertahanan kode & simbol test pembukti. |
| 3 | `pip_audit_requirements.json` | Output JSON `pip-audit` untuk `requirements.txt` (`53` paket, `0` CVE). |
| 4 | `pip_audit_enterprise.json` | Output JSON `pip-audit` untuk `requirements-enterprise.txt` (`67` paket, `0` CVE). |
| 5 | `pip_audit_summary.txt` | Ringkasan teks keluaran `pip-audit` untuk kedua berkas dependensi. |
| 6 | `docker_build.log` | Log build Docker multi-stage `pln-tdc-portal:wave12` (exit code `0`, `849 MB`). |
| 7 | `trivy_wave12.json` | Laporan lengkap format JSON hasil pemindaian `aquasec/trivy:latest` terhadap `pln-tdc-portal:wave12`. |
| 8 | `trivy_wave12_table.txt` | Tabel ringkasan CVE Trivy untuk severity `CRITICAL`, `HIGH`, `MEDIUM`, dan `LOW`. |
| 9 | `zap_report.json` | Laporan JSON hasil pemindaian OWASP ZAP Baseline (`zaproxy/zap-stable:latest`). |
| 10 | `zap_report.html` | Laporan HTML visual hasil pemindaian OWASP ZAP Baseline. |
| 11 | `zap_report.md` | Laporan Markdown terperinci seluruh alert ZAP (`58` PASS, `4` WARN-NEW, `0` FAIL-NEW). |
| 12 | `zap_exit_code.txt` | Kode keluaran eksekusi ZAP Baseline (`2`). |
| 13 | `live_sqli_traversal.json` | Hasil 30 uji SQLi + 14 uji Path Traversal langsung ke container `http://127.0.0.1:8088`. |
| 14 | `load_test_summary.json` | Metrik latensi (`min`/`p50`/`p95`/`p99`/`max`), throughput (`237,08 req/s`), memori, & burst `429`. |
| 15 | `docker_stats.log` | Sampel pemakaian CPU dan RAM `tdc-sec-app` & `tdc-sec-pg` selama simulasi beban. |
| 16 | `local_fs_uid10001_verify.json` | Bukti `stat` (`10001:10001`) dan perbandingan SHA-256 upload vs disk vs download pada `local_fs`. |
| 17 | `pg16_alembic_roundtrip.log` | Log Alembic `upgrade head -> downgrade -1 -> upgrade head` pada PostgreSQL 16 (`127.0.0.1:5439`). |
| 18 | `pg16_run_all_tests.log` | Log eksekusi `run_all_tests.py` terhadap database live PostgreSQL 16. |
| 19 | `pg16_pytest.log` | Log eksekusi penuh `pytest -q tests/` terhadap database live PostgreSQL 16 (`263 passed, 14 failed`). |
| 20 | `pg16_pytest_exit.txt` | Kode keluaran eksekusi `pytest` pada PostgreSQL 16 (`1`). |
