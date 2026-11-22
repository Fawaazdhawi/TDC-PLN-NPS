# Master Plan Finalisasi & Kesiapan Enterprise — Sistem Informasi Monitoring & Reservasi TDC PLN NPS

**Dokumen SSOT Eksekusi:** Satu-satunya panduan operasional bagi seluruh Chat Eksekusi pasca-audit (`research_audit.md`: `F-01..F-60` + `research_enterprise.md`: `ENT-01..ENT-31` = **91 temuan, 100% terpetakan tanpa silent drop**). Chat Eksekusi cukup membaca dokumen ini + `progress.md` tanpa membaca ulang 144 KB file riset.

---

## 1. Protokol Eksekusi & Hard Invariants Global

### Aturan Kerja Lintas-Wave
1. **1 Wave = 1 New Chat (~9–11 unit file inti):** Setiap Wave dibatasi pada 1–2 subsistem kohesif agar tuntas (edit → test → verifikasi → update `progress.md`) dalam satu sesi tanpa *context rot*. *(Tahap Backend dari draf 8-wave dipecah menjadi Wave 4 [Adapters & Streaming] dan Wave 5 [Async/Upload/Pagination/N+1/FTP] agar tidak melampaui 11 unit file inti).*
2. **Alur Wajib Tiap Sesi:** Baca `progress.md` + seksi Wave target di `FINALIZATION_PLAN.md` → eksekusi seluruh Action Spec secara berurutan → jalankan seluruh perintah DoD hingga exit `0` → perbarui `progress.md` dengan bukti verifikasi sebelum menutup sesi.
3. **Baseline Verifikasi Standar:**
   - **Backend Python:** `.venv/bin/python -m py_compile <file_diubah>` dan `.venv/bin/python run_all_tests.py` (exit `0`).
   - **Frontend (Wave 6–7 & 9):** `node --test tests/frontend/*.test.mjs` (`11/11 PASS`), `node --check <es_modules>`, `node` `vm.Script` pada blok inline `<script>` di `views/**/*.html`, `impeccable detect --no-advisory` (`0` anti-pattern), dan `rg "(linear|radial|conic)-gradient" views/ public/css/ frontend_tdc_public/css/ frontend_tdc_public/assets/css/tdc_copilot.css` (`0` hasil).

### Hard Invariants Global (DILARANG Dilanggar di Wave Mana Pun)
- **Isolasi Tes (`PLN_TESTING=1`):** Seluruh pengujian wajib memakai SQLite sementara atau `TEST_DATABASE_URL`, tidak pernah menyentuh Neon produksi maupun SMTP nyata. Jangan mematikan/menimpa server preview `:8090` bila aktif; server uji terisolasi gunakan port alokasi akun (mis. AGY 7: `8600–8699`).
- **Endpoint Publik Presensi QR:** `/presensi/{token}` & `/api/presensi/*` wajib tetap bebas dari `get_tdc_user_optional` agar peserta yang memindai QR saat cookie `HttpOnly` Admin aktif tidak terkena 403 CSRF.
- **Logo QR Sertifikat (`tdc_logo.png`):** `frontend_tdc_public/assets/images/tdc_logo.png` aktif dipakai `sertifikat_eksternal_service.py` untuk penyematan logo QR (`progress.md` §0.7) — **KOMPRESI** (~30 KB PNG), **JANGAN DIHAPUS**. Wajib audit referensi `rg` sebelum menghapus aset apa pun.
- **Scoping CSP Vue 2 Legacy:** Hapus `'unsafe-eval'` & `'unsafe-inline'` dari CSP pada `/monitoring`, `/presensi/`, `/verify/cert/`, & API; pertahankan `'unsafe-eval'` **hanya** pada rute Vue 2 runtime compiler legacy `/` & `/dashboard` hingga migrasi Vite di PLN (XSS ditutup oleh `nh3` server + `DOMPurify` klien).
- **Non-Destructive Git Hygiene:** Keluarkan ~76 MB berkas non-kode dari Git dengan `git rm --cached` + `.gitignore` (jangan menghapus salinan lokal user dari disk tanpa persetujuan eksplisit).
- **Docker Build Gate:** Dilarang menjalankan `docker build` produksi sebelum Wave 8 menyelesaikan `.dockerignore` & non-root `Dockerfile` (`F-09`).
- **Standar Visual UI:** Pertahankan Zero CSS Gradient, zero `backdrop-filter` pada `/monitoring`, Impeccable Operate Mode, serta kontras & aksesibilitas WCAG AA.

### Resolusi Konflik Antar-Temuan & Kontrak Tes Eksisting (Wajib Dipatuhi)

| Potensi Benturan | Sumber A vs Sumber B | Resolusi Resmi Terkunci | Wave |
|---|---|---|---|
| **Logo QR `tdc_logo.png`** | `F-38` (sebut mati 1,92 MB) vs `progress.md` §0.7 (aktif di QR sertifikat) | **KOMPRESI** ke ~30 KB PNG (`256×256`), **JANGAN DIHAPUS**; verifikasi scan `zbarimg`/test QR | Wave 7 |
| **CSP `'unsafe-eval'`** | `F-06` (hapus `'unsafe-eval'`) vs `ENT-24` (Vue 2 runtime compiler `/` & `/dashboard`) | Hapus `'unsafe-eval'`/`'unsafe-inline'` di `/monitoring`, `/presensi/`, `/verify/cert/`, & API; pertahankan `'unsafe-eval'` **hanya** di `/` & `/dashboard` + tutup XSS via `nh3` + `DOMPurify` | Wave 6 |
| **Token `modalTrack`** | `F-05` (blokir `presensi_token` publik) vs `test_presensi_qr.py` (exact `agenda_kode` publik) | Anonim `/api/agenda/track` **tidak pernah** menerima `presensi_token` (`presensi_locked_hint=True`); hanya pemilik/operator terautentikasi; perbarui test & UI copy | Wave 2, 6 |
| **Login `error_code`** | `F-16` (satukan `INVALID_CREDENTIALS`) vs `test_day1_auth_rbac.py` / `test_fase0` | Satukan seluruh error login ke `INVALID_CREDENTIALS` & perbarui assertion kedua test agar mengecek `message` DAN `error_code` | Wave 1 |
| **Google Fonts vs Offline** | `F-57` (fonts non-blocking) vs `ENT-24` (air-gap intranet tanpa CDN publik) | Vendor-kan font & SheetJS/ikon secara lokal (`frontend_tdc_public/assets/vendor/`) — menuntaskan `F-57`, `F-47`, & `ENT-24` sekaligus | Wave 7 |
| **Alembic vs Test DB** | `F-28`/`ENT-06` (`AUTO_MIGRATE_ON_STARTUP=0`) vs `tests/_isolated_env.py` (fresh SQLite) | Default `0` di `staging`/`prod`; default `1` di `dev`/`test` menjalankan `alembic upgrade head` resmi (0 bypass DDL) | Wave 3 |
| **Cleanup ~76 MB Git** | `F-42` (keluarkan non-code dari repo) vs proteksi data lokal user | Gunakan `git rm --cached` + `.gitignore` (non-destruktif; berkas lokal tetap aman di disk kecuali user ACC hapus) | Wave 8 |

---

## 2. Ringkasan Peta 9 Wave Eksekusi

| Wave | Subsistem & Fokus Utama | Jumlah ID | File Inti | Dependensi | Milestone Utama |
|---|---|---:|---:|---|---|
| **Wave 1** | Security P0, Auth/CSRF, Dual-Portal RBAC & 12-Factor `settings.py` | 18 | ~11 | — | Config fail-fast `staging`/`prod`, tutup takeover/IDOR/RBAC/SSRF/SQLi |
| **Wave 2** | Reservasi/CMS Security, Audit/Crash Fix, Concurrency, StateBackend & `/ws` | 20 | ~11 | Wave 1 | `nh3` CMS, tutup panen token/PII, fix 12 `log_audit`/crash, atomic rate-limit & `RealtimeBroker` |
| **Wave 3** | Konsolidasi Alembic `0004`, Constraints/Indexes, SQLite/PG Parity & Soft-Delete | 14 | ~10 | Wave 1–2 | 27 tabel resmi di Alembic, `AUTO_MIGRATE_ON_STARTUP=0`, SQLite FK/WAL, soft-delete kepatuhan |
| **Wave 4** | Pluggable Adapters (`Storage`/`TaskQueue`/`Email`) & Streaming Backup/Media | 11 | ~10 | Wave 2–3 | `DocumentStorageAdapter`+`TaskQueueAdapter`+`EmailTransportAdapter` terpasang penuh, 0 `/tmp` |
| **Wave 5** | Backend Async/I/O, Upload/PDF/Formula Safety, Pagination, N+1 & FTP Index | 12 | ~11 | Wave 3–4 | 0 blocking I/O `async def`, upload bomb guard, 8 N+1 hilang, FTP `O(log N)`, Excel formula-safe |
| **Wave 6** | Frontend Security (`DOMPurify`, CSP, Iframe Sandbox, Storage) & Kontrak API | 13 | ~10 | Wave 1–5 | 0 Stored/DOM XSS, BYOK `sessionStorage`, server guard `/dashboard`, kontrak error/password seragam |
| **Wave 7** | Frontend Perf, Polling, Asset Cleanup (25,9 MB) & Intranet/Subpath Readiness | 7 | ~11 | Wave 5–6 | 0 badai 403/polling anonim, `@vercel/static`, 100% offline intranet, `APP_ROOT_PATH` & `/api/v1/` |
| **Wave 8** | Container Non-Root, Observability (`/livez`/`/readyz`/JSON), CLI & Git Hygiene | 11 | ~10 | Wave 1–7 | `.dockerignore`+multi-stage non-root, `/readyz` 503, JSON log+`X-Request-ID`, CLI aman, Git bersih |
| **Wave 9** | Hermetic Tests, E2E/Multi-Worker Verification & `ENTERPRISE_SCALING_GUIDE.md` | 6 (+4 deferred) | ~9 | Wave 1–8 | 0 kotoran workspace saat test, Playwright & `pytest` 100% pass, panduan handoff PLN lengkap |

*(Beberapa ID lintas-lapisan diselesaikan bertahap sesuai kepemilikan file agar tidak terjadi edit berulang; total ID unik tepat **91**).*

---

## 3. Matriks Pemetaan Lengkap 100% (91 ID: `F-01..F-60` & `ENT-01..ENT-31`)

| ID | Sev / Tag | Ringkasan Temuan | Target Wave / Status | Catatan Merge / Split |
|---|---|---|---|---|
| `F-01` | P0 SEC | Account takeover pegawai eksisting & hijack reservasi via `/auth/register` | **Wave-1** | Gabung `ENT-21`/`ENT-22` (`ALLOW_PUBLIC_REGISTRATION=0`) |
| `F-02` | P0 SEC | Mass IDOR PDF & arsip FTP oleh `viewer` (5 endpoint bulk-audit/FTP) | **Wave-1** | Kunci ke `require_admin_or_staff` / tolak `viewer` |
| `F-03` | P0 SEC | Eskalasi `reservasi_admin` → Monitoring Superadmin & downgrade desync | **Wave-1** | Merge erat `ENT-10` & `ENT-25` |
| `F-04` | P0 SEC | Unrestricted SSRF & local file read (`file://`) sync Google Sheet Ellipse | **Wave-1** | Allowlist `docs.google.com` + anti-private-IP + cap size |
| `F-05` | P0 SEC | Panen publik `presensi_token` (`matrix` → `track`) & pemalsuan absensi | **Wave-2** | Copy UI `modalTrack` diselaraskan di Wave-6 |
| `F-06` | P0 SEC | Stored XSS CMS Pages (regex bypass + CSP longgar + draft `active=0`) | **Wave-2 (+Wave-6)** | Wave-2: backend `nh3` + `active==1`; Wave-6: `DOMPurify` + CSP |
| `F-07` | P0 SEC | Bypass total RBAC Audit Log oleh role `viewer` | **Wave-1 (+Wave-6)** | Wave-1: backend guard + redaksi IP (`ENT-10`); Wave-6: UI menu |
| `F-08` | P0 SEC | Production gate & redaction bypass pada arbitrary SQL `/api/database/*` | **Wave-1** | Kunci seluruh `/api/database/*` di `staging`/`prod` |
| `F-09` | P0 SEC | `Dockerfile` `COPY . .` tanpa `.dockerignore` (kebocoran `.env`/PII) & root | **Wave-8** | Merge erat `ENT-23` (gate: dilarang `docker build` s/d Wave-8) |
| `F-10` | P0 SEC | Unauthenticated AI quota drain, Gemini path-injection, SSRF Omniroute | **Wave-1** | Sekalian rilis DB session sebelum `await` LLM (`F-13`) |
| `F-11` | P0 BUG | Audit trail hilang 100%: 12× `log_audit` ImportError & `save_agenda` uncommitted | **Wave-2** | Pindah `record_audit` pra-commit & hapus `except: pass` |
| `F-12` | P0 BUG | Crash runtime 100%: `NameError` upload PDF eksternal & `ValueError` tool AI | **Wave-2** | Fix import `record_audit`, unpack dict `list_audit`, `can_view_audit` |
| `F-13` | P0 PERF | Exhaustion connection pool PG (DB session ditahan saat `await` LLM & SMTP) | **Wave-1 (+Wave-4)** | Wave-1: lepas DB di `ai_copilot`; Wave-4: lepas DB & cache `Setting` SMTP |
| `F-14` | P0 BUG | Tabel `jadwal_pelatihan_mingguan` absen di PG `init_database()` + auto-seed prod | **Wave-3** | Merge `ENT-06` (Alembic `0004` + gate seed non-prod) |
| `F-15` | P1 SEC | IP spoofing via leftmost `X-Forwarded-For` bypass rate-limit & audit IP | **Wave-2** | Merge `ENT-18` (sentralisasi `_client_ip` & proxy trust) |
| `F-16` | P1 SEC | Bypass lockout login email >30 char & enumerasi akun via `error_code` | **Wave-1** | Normalisasi key identik + satukan `INVALID_CREDENTIALS` |
| `F-17` | P1 SEC | Exfiltrasi `SMTP_PASSWORD` & SSRF port scan via `POST /api/settings/test-email` | **Wave-2** | Larang injeksi password tersimpan jika override host beda |
| `F-18` | P1 SEC | Unauthenticated email bombing & log injection di `/api/contact/send` | **Wave-2** | Merge `ENT-30` (rate-limit `StateBackend`, honeypot, sanitize `\r\n`) |
| `F-19` | P1 SEC | Kebocoran PII massal publik (`display/agenda`, `check-availability`, `track`) | **Wave-2** | Satu file dengan `F-05` (`agenda_controller.py`) |
| `F-20` | P1 SEC | Role `staff` dapat menonaktifkan akun `admin` via soft-delete pegawai | **Wave-1** | Tolak soft-delete pegawai terikat `admin` oleh non-admin |
| `F-21` | P1 BUG | Bypass bentrok multi-hari, TOCTOU booking, dup `agenda_kode`, fail-open rate-limit | **Wave-2 (+Wave-3)** | Wave-2: runtime lock/conflict/atomic upsert; Wave-3: `UNIQUE` DB |
| `F-22` | P1 SEC | State-changing backup via `GET` (CSRF), `/tmp` Vercel, snapshot tak lengkap | **Wave-4 (+Wave-6)** | Merge `ENT-04`; Wave-4: `POST` streaming backend; Wave-6: trigger UI |
| `F-23` | P1 SEC | `/ws` token di query string, tanpa `_live_account`, dual-role confusion | **Wave-2** | Merge `ENT-01` (cookie/ticket, Origin, `_live_account`, `reservasi_role`) |
| `F-24` | P1 SEC | Bug `state?.user` & kebocoran Gemini API key lintas-akun di `localStorage` | **Wave-6** | Pindah ke `state?.currentUser` + `sessionStorage` + clear logout |
| `F-25` | P1 SEC | Broken email iframe sandbox (`allow-same-origin`+`scripts`) & Copilot redirect | **Wave-6** | Hapus `allow-scripts`/`allow-same-origin` & validasi path relatif `/...` |
| `F-26` | P1 SEC | Excel/CSV formula injection di seluruh 6 eksportir `.xlsx`/`.csv` | **Wave-5** | Helper sanitasi terpusat di `services/export_security.py` |
| `F-27` | P1 SEC | SMTP header injection, path traversal outbox, akumulasi PII disk | **Wave-4** | Merge `ENT-14` (`EmailTransportAdapter`, strip `\r\n`, sim-only outbox) |
| `F-28` | P1 BUG | Schema drift 14 tabel di luar Alembic & `ACCESS EXCLUSIVE` cold-start lock | **Wave-3** | Merge `ENT-06` (Alembic `0004` + `AUTO_MIGRATE_ON_STARTUP=0`) |
| `F-29` | P1 BUG | SQLite tanpa `PRAGMA foreign_keys=ON`, `journal_mode=WAL`, `busy_timeout` | **Wave-3** | Event listener koneksi SQLite di `config/database.py` |
| `F-30` | P1 PERF | Blocking sync I/O & heavy CPU di dalam `async def` route handlers | **Wave-5** | Merge `ENT-05` (`def` / `run_in_threadpool`) |
| `F-31` | P1 PERF | Unbounded `await file.read()` ke RAM & tanpa proteksi zip/image/PDF-bomb | **Wave-5** | Helper chunked reader + magic bytes + ratio/MediaBox guard |
| `F-32` | P1 PERF | Extra `SessionLocal()` tanpa cache per request (`_enrich_reservasi_claims`) | **Wave-2** | Merge `ENT-02` & `ENT-16` (1 `JOIN` ter-cache + invalidasi) |
| `F-33` | P1 PERF | Pola N+1 query meluas (sertifikasi, pelatihan, ZIP, Ellipse, agenda, user, AI) | **Wave-5** | Merge `ENT-07` (`joinedload`/`contains_eager`, batch `Dokumen.in_`) |
| `F-34` | P1 PERF | Algoritma `O(M × 82.989)` bulk audit + 28,5 MB JSON RAM + dead `Pelatihan` | **Wave-5** | Merge `ENT-29` (`FtpCatalogRepository` + inverted token/NID index) |
| `F-35` | P1 PERF | OOM backup monitoring (`SELECT *` BYTEA), `/api/bootstrap`, bulk ZIP, analytics | **Wave-4 (+Wave-5)** | Wave-4: proyeksi kolom+streaming backup; Wave-5: pagination+bounds |
| `F-36` | P1 PERF | Badai 403 login & DOM thrashing + 2 API call/keystroke dashboard | **Wave-7** | Stop 403 retry, pisah `detailTable()`, debounce 250ms |
| `F-37` | P1 PERF | Amplifikasi polling 20 detik permanen di Vercel (publik & Control Room) | **Wave-7** | Matikan polling anonim `/`, dedupe & perlambat `/dashboard` 60–120s |
| `F-38` | P1 PERF | Bloat 25,9 MB aset statis, 19 MB Lambda, 450 KB vendor mati, `_asset_version` | **Wave-7** | `@vercel/static`, hapus mati/duplikat, kompres `tdc_logo.png` (bukan hapus) |
| `F-39` | P1 SEC | Hardcoded path workstation & password plaintext lemah skrip migrasi Neon | **Wave-8** | Wajib CLI/env + random strong password + catatan rotasi Neon |
| `F-40` | P1 SEC | SQL arbitrer `db_cli.py` & mutasi DB produksi tanpa guard di skrip CLI | **Wave-8** | Guard `is_production()`, konfirmasi wajib, read-only whitelist `db_cli` |
| `F-41` | P1 BUG | `_isolated_env.py` tak hermetic (kotor disk) & `smoke_playwright.py` usang | **Wave-9** | `TemporaryDirectory` semua write-path + update 4 rute E2E |
| `F-42` | P1 HYG | Bloat ~76 MB file non-code ter-track di Git & 283 MB working tree root | **Wave-8** | `git rm --cached` aman + `.gitignore` + pindah fixture kecil |
| `F-43` | P2 SEC | `/api/jabatan` tanpa auth, denylist `/api/setting` rapuh, cron terbuka non-prod | **Wave-1 (+Wave-2)** | Wave-1: `/api/jabatan` + `CRON_SECRET`; Wave-2: allowlist `/api/setting` |
| `F-44` | P2 SEC | Replay sesi 15–20s, `pv` opsional, CSRF logout `GET` & `Origin: null` | **Wave-1 (+Wave-2)** | Wave-1: logout `POST`/Origin/`pv`/JTI; Wave-2: no neg-L1 `revoked_jti:` |
| `F-45` | P2 SEC | Kebijakan password inkonsisten (6 vs 8) & plaintext HitL di `sys_security_state` | **Wave-1 (+Wave-6)** | Wave-1: validator 8 char + enkripsi HitL; Wave-6: hapus tombol `123456` |
| `F-46` | P2 SEC | Upload media tanpa Pillow `verify()`, orphan slideshow, race `MAX_IMAGE_PIXELS` | **Wave-2 (+Wave-4)** | Wave-2: static `MAX_IMAGE_PIXELS`; Wave-4: `verify()` & cleanup media |
| `F-47` | P2 SEC | Host header poisoning, CDN `xlsx` tanpa SRI, guard `/dashboard` client-side | **Wave-2 (+Wave-6)** | Wave-2: `PUBLIC_BASE_URL` (`ENT-18`); Wave-6: server guard `/dashboard` + SRI |
| `F-48` | P2 PERF | Missing composite/FK indexes, predikat non-sargable, double JOIN+`joinedload` | **Wave-3 (+Wave-5)** | Wave-3: indexes Alembic `0004` (`ENT-16`); Wave-5: `contains_eager`+sargable |
| `F-49` | P2 PERF | Global `threading.Lock` saat DB I/O & multi-query redundan/nested session | **Wave-2 (+Wave-5)** | Wave-2: lepas lock `StateBackend`; Wave-5: `CASE WHEN`/single-tx bulk |
| `F-50` | P2 PERF | Regen PDF ulang tiap download/preview sertifikat eksternal & `Content-Disposition` | **Wave-5** | Sajikan `cert.id_dokumen` tersimpan + sanitasi header filename |
| `F-51` | P2 BUG | Missing FK, uncaught `IntegrityError`, missing `rollback`, remap/ref-check bug | **Wave-3** | FK di `0004`, savepoint/rollback, sync `username_nid`, fix restore/ref |
| `F-52` | P2 PERF | Eager 29 ES modules, double-retry storm 4×–28×, `rAF` 60 FPS idle, Cache-Control | **Wave-7** | Dynamic `import()`, single backoff retry, pause `rAF`, selaras cache |
| `F-53` | P2 BUG | Mismatch password UI (6 vs 8), snackbar `[object Object]`, unescaped `email.js` | **Wave-6** | Validasi 8 char, helper ekstraktor error, `esc()` seluruh `email.js` |
| `F-54` | P2 PERF | Single-worker runtime & in-memory state tak multi-worker safe | **Wave-2 (+Wave-8)** | Wave-2: shared state/`RealtimeBroker`; Wave-8: multi-worker+`--proxy-headers` |
| `F-55` | P2 HYG | Test tautologis/silent-skip, 3 suite tak terdeteksi `pytest`, deps unpinned, drift | **Wave-8 (+Wave-9)** | Wave-8: pin `requirements.txt` & cron; Wave-9: tulis ulang/discoverable test |
| `F-56` | P3 SEC | Kebocoran `{exc}` mentah, `/api/health` info, cookie `max_age` 7d, `/oauth-popup` | **Wave-1 (+Wave-2)** | Wave-1: error masking/cookie/health; Wave-2: state/nonce `/oauth-popup-result` |
| `F-57` | P3 PERF | Redundant PK/prefix indexes, render-blocking Fonts, eager `/api/ai/status` | **Wave-3/6/7** | Wave-3: drop dup indexes; Wave-6: lazy Copilot status; Wave-7: local fonts |
| `F-58` | P3 BUG | Inkonsistensi UTC vs WIB, bug heatmap/occupancy, `update_agenda` tolak, `can_approve` | **Wave-2 (+Wave-5)** | Wave-2: WIB+reject state+`can_approve`; Wave-5: multi-day heatmap/occupancy |
| `F-59` | P3 BUG | Dead code/adapter belum wired, test-coupled hardcoding, viewport `user-scalable=no` | **Wave-3/4/6** | Wave-3: fixture `import_service`; Wave-4: wire adapters; Wave-6: UI/a11y/dead |
| `F-60` | P3 HYG | `.gitignore` celah/dup, `verify_database.py` usang, IP NAS/email tim, `0.0.0.0` | **Wave-8** | Rapikan `.gitignore`, placeholder env, `127.0.0.1`, arsip/update skrip |
| `ENT-01` | KRITIS | `RealtimeManager` WebSocket terikat 1 proses (split-brain multi-instance) | **Wave-2** | `RealtimeBroker` ABC (`InMemoryBroker` + `RedisPubSubBroker`) |
| `ENT-02` | KRITIS | In-memory TTL/auth/OAuth cache & HitL `_PENDING_ACTIONS` dual-write race | **Wave-2** | `StateBackend` SSOT HitL + delegasi cache saat `REDIS_URL` aktif |
| `ENT-03` | KRITIS | `DocumentStorageAdapter` belum terpasang ke `Dokumen` & template (hardcode BYTEA) | **Wave-3 (+Wave-4)** | Wave-3: kolom `storage_backend`/`storage_key`; Wave-4: wiring + presigned |
| `ENT-04` | KRITIS | Excel 2-langkah, backup & dual-write media disk pecah antar-pod (404/file basi) | **Wave-4** | Merge `F-22` (streaming Excel/backup, storage-backed media, no disk-first) |
| `ENT-05` | KRITIS | `TaskQueueAdapter` 0 pemanggil; kompresi PDF, bulk import/ZIP & re-render blok loop | **Wave-4 (+Wave-5)** | Wave-4: wire `TaskQueueAdapter`; Wave-5: async offload, `optimize_pdf` luar lock |
| `ENT-06` | KRITIS | Bypass Alembic 14 tabel di `init_database()` & `jadwal_pelatihan_mingguan` absen PG | **Wave-3** | Merge `F-14` & `F-28` (Alembic `0004`, `AUTO_MIGRATE_ON_STARTUP=0`) |
| `ENT-07` | KRITIS | `/api/bootstrap` full-dump, `.all()` unbounded & 8 pola N+1 OOM di volume besar | **Wave-5** | Merge `F-33` & `F-35` (pagination wajib, slim bootstrap, `write_only=True`) |
| `ENT-08` | KRITIS | Tidak ada `AuthProvider` / Corporate SSO (OIDC/SAML/LDAP/AD) & `password_hash` NOT NULL | **[DEFERRED: UPGRADE-AT-PLN]** | Self-register publik ditutup Wave-1 (`F-01`); SSO/LDAP masuk `ENTERPRISE_SCALING_GUIDE.md` (Wave-9) |
| `ENT-09` | KRITIS | Single-tenant global tanpa `unit_id`/`tenant_id` & hardcode 1 unit TDC | **[DEFERRED: UPGRADE-AT-PLN]** | Hardcode URL/branding dieksternalisasi Wave-1 (`ENT-21`); multi-tenant+RLS masuk Wave-9 Guide |
| `ENT-10` | KRITIS | Celah RBAC: audit log `viewer`, eskalasi `tdc_user_controller`, `/api/jabatan` publik | **Wave-1** | Merge persis dengan `F-03`, `F-07`, `F-43` |
| `ENT-11` | TINGGI | Hard-delete hapus riwayat kepatuhan sertifikasi & audit trail tak lengkap | **Wave-3** | Soft-delete `sertifikasi`/`pelatihan`/`users` + kolom/event `audit_log` |
| `ENT-12` | TINGGI | `DatabaseStateBackend` L1 negative cache 15s & insert race fail-open rate-limit | **Wave-2** | Merge `F-21` & `F-44` (atomic `ON CONFLICT` + no neg-L1 `revoked_jti:`) |
| `ENT-13` | TINGGI | Cron email sinkron tahan koneksi DB 45s (`list_all_sertifikasi`) & `BackgroundTasks` | **Wave-4** | Filter SQL `tgl_expired`, lepas DB saat SMTP, wire `TaskQueueAdapter` |
| `ENT-14` | TINGGI | Dual subsistem email duplikatif, flat-file log, tanpa retry/DLQ/MS Graph seam | **Wave-4 (+Wave-3)** | Wave-3: ORM `uq_email_periode`+tabel log; Wave-4: `EmailTransportAdapter` |
| `ENT-15` | TINGGI | Coupling dialek PG/SQLite (`connect_args`, raw DDL, `LIMIT`, partial index) | **Wave-3** | Guard PG `connect_args`, helper dialek, `mssql_where` di `0004` |
| `ENT-16` | TINGGI | Churn 2–4 sesi DB/request (`_enrich_reservasi_claims`) & missing hot composite indexes | **Wave-2 (+Wave-3)** | Wave-2: gabung cache auth (`F-32`); Wave-3: composite indexes+`audit_log.modul` |
| `ENT-17` | TINGGI | Tidak ada Read-Replica, PgBouncer (`NullPool`) & partitioning/archiving historis | **[DEFERRED: UPGRADE-AT-PLN]** | Masuk blueprint & runbook infrastruktur `ENTERPRISE_SCALING_GUIDE.md` (Wave-9) |
| `ENT-18` | TINGGI | Tanpa `--proxy-headers` / `ProxyHeadersMiddleware` & trust `X-Forwarded-*` tak seragam | **Wave-2 (+Wave-8)** | Wave-2: middleware/IP/`PUBLIC_BASE_URL` (`F-15`/`F-47`); Wave-8: CLI flags |
| `ENT-19` | TINGGI | `/api/health` false-200 saat DB mati & tanpa probe `/livez`/`/readyz` | **Wave-8** | Tambah `/livez`, `/readyz` (503), perbaiki status code `/api/health` |
| `ENT-20` | TINGGI | Tanpa structured JSON logging, `X-Request-ID`, Prometheus metrics & Sentry hook | **Wave-8** | Middleware `X-Request-ID`, `dictConfig` JSON stdout, hapus `print()`, hooks |
| `ENT-21` | TINGGI | Konfigurasi 12-Factor tersebar, 20+ env absen, URL Vercel hardcoded, fail-lazy | **Wave-1** | Buat `config/settings.py` fail-fast, bersihkan URL/path, sinkron `.env.example` |
| `ENT-22` | TINGGI | Deteksi env hanya `production` vs dev — `staging`/UAT jatuh ke mode tak aman | **Wave-1** | `APP_ENV in (development,test,staging,production)`, guard ketat `staging`+`prod` |
| `ENT-23` | TINGGI | `Dockerfile` tanpa `.dockerignore`/non-root/pin/multi-worker/graceful shutdown | **Wave-8** | Merge `F-09` & `F-54`: multi-stage Py3.12 non-root + `lifespan` + lockfile |
| `ENT-24` | TINGGI | Vue 2 monolith (`unsafe-eval`), root `/` hardcoded, tanpa `/api/v1/`, CDN publik | **Wave-6 (+Wave-7)** | Wave-6: `FileSystemLoader`+CSP scope; Wave-7: local vendor, `APP_ROOT_PATH`, `/api/v1/` |
| `ENT-25` | SEDANG | RBAC statis 4-enum inline, hardcode NID superadmin, tanpa `SSO_GROUP_ROLE_MAP` | **Wave-1** | Hapus hardcode `("ADMIN","8810001A")`, `require_permission(...)`, config map |
| `ENT-26` | SEDANG | Tanggal `VARCHAR`, boolean tak seragam, naive `datetime.utcnow` drift timezone | **Wave-3** | `now_utc_naive()` + session TZ UTC (migrasi `DATE`/`TIMESTAMPTZ` di Guide Wave-9) |
| `ENT-27` | SEDANG | Race condition `agenda_kode` (`max+1`) & purge foto presensi tanpa distributed lock | **Wave-2 (+Wave-3)** | Wave-2: advisory/Redis lock purge; Wave-3: sequence/UUID + `UNIQUE agenda_kode` |
| `ENT-28` | SEDANG | Celah atomik Redis `INCR`+`EXPIRE` & tanpa pruning `sys_rate_limit` | **Wave-2** | Lua script atomik Redis + pruning berkala `sys_rate_limit` |
| `ENT-29` | SEDANG | Katalog FTP 82.989 baris dimuat penuh ke RAM tiap worker & scan `O(N)` | **Wave-5** | Merge `F-34` (`FtpCatalogRepository` + inverted index; `pg_trgm` di Guide Wave-9) |
| `ENT-30` | SEDANG | Publik `/api/contact/send` tanpa rate-limit & logout `GET` tanpa CSRF | **Wave-1 (+Wave-2)** | Wave-1: logout `POST`+CSRF (`F-44`); Wave-2: rate-limit kontak (`F-18`) |
| `ENT-31` | SEDANG | Backup `pg_dump` tanpa uji restore terotomasi & snapshot in-app tanpa DR restore | **[DEFERRED: UPGRADE-AT-PLN]** | Masuk prosedur PITR & DR restore drill `ENTERPRISE_SCALING_GUIDE.md` (Wave-9) |

---

## 4. Spesifikasi Eksekusi Per Wave (Wave 1 → Wave 9)

### Wave 1 — Security Hotfix P0, Auth/CSRF, Dual-Portal RBAC & 12-Factor Config

- **Prasyarat:** Baseline `.venv/bin/python run_all_tests.py` lulus (`exit 0`).
- **Scope ID (18):** `F-01`, `F-02`, `F-03`, `F-04`, `F-07` *(backend)*, `F-08`, `F-10`, `F-13` *(LLM)*, `F-16`, `F-20`, `F-43` *(jabatan+cron)*, `F-44` *(logout/Origin/pv/JTI)*, `F-45` *(backend)*, `F-56` *(error/cookie/health)*, `ENT-10`, `ENT-21`, `ENT-22`, `ENT-25`, `ENT-30` *(logout)*.
- **Target Files (~11 unit inti):**
  - Config: `config/settings.py` *(baru)*, `.env.example`
  - Auth & RBAC: `services/auth_service.py`, `services/rbac_middleware.py`, `controllers/auth_controller.py`, `controllers/user_controller.py`, `controllers/reservasi/tdc_user_controller.py`
  - Boundary Gates: `controllers/audit_controller.py`, `controllers/db_viewer_controller.py`, `controllers/master_controller.py`, `controllers/sertifikasi_controller.py` *(5 guard)*, `controllers/email_controller.py`, `controllers/admin_controller.py`, `main.py` *(`/api/health`)*
  - SSRF & AI: `services/ellipse_sync_service.py`, `controllers/ai_copilot_controller.py`, `services/ai_copilot_service.py`, `services/ai_tools_registry.py`
- **Action Spec:**
  1. **Sentralisasi `config/settings.py` (`ENT-21`, `ENT-22`):** Buat modul konfigurasi tunggal menggantikan `os.getenv()` di 18+ file; validasi `APP_ENV in ("development", "test", "staging", "production")` dan sediakan helper tunggal `is_strict_env()` (`staging` & `production`).
  2. **Fail-Fast Startup Secrets (`ENT-21`, `ENT-22`):** Gagal cepat saat startup bila `JWT_SECRET_KEY` (<32 char), `APP_ENCRYPTION_KEY`, `CRON_SECRET`, atau `DATABASE_URL` non-SQLite kosong di `is_strict_env()`.
  3. **Purge Hardcode & Sinkron `.env.example` (`ENT-21`):** Seragamkan `JWT_EXPIRE_HOURS=8` & `PDF_TARGET_BYTES=512000`; eksternalisasi `CORP_SIGNER_NAME`, `CORP_CITY`, `CORP_EMAIL_DOMAIN`, & `SSO_GROUP_ROLE_MAP`; hapus hardcoded URL `pln-nps-monitoring-tdc.vercel.app`, `127.0.0.1:20129`, & `/home/dapp/...`; dokumentasikan 20+ variabel aktif ke `.env.example`.
  4. **Lockdown `/auth/register` (`F-01`):** Di `auth_controller.py:L314-L388`, gerbang registrasi tunduk pada `settings.ALLOW_PUBLIC_REGISTRATION` (`False` di `is_strict_env()`), tambah rate-limit IP `StateBackend`, dan blokir keras pengikatan otomatis `User(id_pegawai=peg.id_pegawai)` untuk NID pegawai eksisting (`403/409` `ACCOUNT_REQUIRES_ADMIN_ACTIVATION`).
  5. **Lockout & Anti-Enumerasi Login (`F-16`):** Di `auth_service.py:L381-L411`, samakan normalisasi kunci lockout (`identifier.strip().upper()[:30]` / SHA-256 prefix) pada catat & cek; satukan `NID_NOT_FOUND`, `INVALID_PASSWORD`, & `ACCOUNT_INACTIVE` di `_authenticate_core` ke `error_code="INVALID_CREDENTIALS"` dengan pesan identik.
  6. **Logout `POST`, JTI & Cookie TTL (`F-44`, `F-56`, `ENT-30`):** Di `auth_controller.py:L67,L177,L212,L242-L259,L419-L455`, wajibkan `POST` + CSRF pada `/logout`, `/auth/logout`, `/api/auth/logout` (tolak mutasi `GET`), cabut JTI pada `change_my_password`, samakan `max_age` cookie dengan `JWT_EXPIRE_HOURS * 3600`, dan jangan sertakan JWT mentah di JSON saat `set_cookie=True`.
  7. **CSRF `Origin: null`, Klaim `pv` & Validator Password (`F-44`, `F-45`):** Di `rbac_middleware.py:L114-L166`, tolak `Origin: null`, wajibkan klaim `pv`, dan ubah DB error pada lookup akun ke fail-closed di `is_strict_env()`; terapkan satu validator password (`>= 8` char + `not is_weak_password`) di `user_controller`, `tdc_user_controller`, `auth_controller`, & `ai_tools_registry`.
  8. **Tutup Mass IDOR Bulk-Audit & FTP (`F-02`):** Ubah guard 5 endpoint di `sertifikasi_controller.py:L722-L864` (`/api/ftp-catalog/summary`, `/search`, `/api/sertifikasi/bulk-audit-check`, `-export-excel`, `-download-zip`) menolak penuh `viewer` (wajib `admin`/`staff`, plus `manajemen` untuk read-only) dan verifikasi otorisasi di `build_bulk_audit_zip`.
  9. **Tutup Bypass Audit Log `viewer` (`F-07`, `ENT-10`):** Hapus `"viewer"` dari `require_audit_reader` di `audit_controller.py:L16-L62` (`/aktivitas-pengguna`, `/actors`, `/telemetry`) dan redaksi kolom alamat `ip` bagi non-admin.
  10. **Isolasi Dual-Portal & Capability Guards (`F-03`, `ENT-10`, `ENT-25`):** Di `tdc_user_controller.py:L97-L259`, batasi `require_reservasi_admin` hanya untuk mengelola `PortalUserAccess`, sedangkan mutasi `public.users` (`role`, `password_hash`, `is_active`, delete) wajib `monitoring_role == "admin"`; hapus hardcode `("ADMIN","8810001A")` ganti proteksi role/last-admin; sinkronkan `PortalUserAccess` saat `user_controller.py:L107-L128` menurunkan role; tambah `require_permission(...)` di `rbac_middleware.py`.
  11. **AI Admin Cap, `/api/jabatan` & Proteksi Admin (`F-03`, `F-20`, `F-43`, `F-45`):** Batasi `can_user_admin` (`ai_tools_registry.py:L148`) hanya untuk `monitoring_role == "admin"` dan enkripsi HitL `custom_password` (`L1043`) via `encrypt_secret()`; pasang `require_any_authenticated` pada `/api/jabatan` & `/api/jabatan/{id}` (`master_controller.py:L113-L125`); tolak soft-delete pegawai ber-akun `admin` oleh `staff` (`L421-L460`).
  12. **Kunci Seluruh `/api/database/*` (`F-08`):** Di `db_viewer_controller.py:L24-L146`, wajibkan `ENABLE_DB_VIEWER == "1"` + blokir total di `is_strict_env()` untuk `/tables`, `/table/{name}`, `/query`, & `/db-viewer`; batasi query ke `ALLOWED_TABLES`, blokir alias/baca `reservasi.settings`/`sys_security_state`, dan jamin reset `PRAGMA query_only = OFF` aman di `finally`.
  13. **Tutup SSRF Ellipse Google Sheet (`F-04`):** Di `ellipse_sync_service.py:L81-L96,L480-L519`, terima hanya `https://docs.google.com/spreadsheets/d/...`, ganti `urllib` ke `httpx` tanpa redirect ke IP privat/non-allowlist, dan batasi ukuran respons maksimal 10 MB.
  14. **Hardening AI Copilot & Release DB Session (`F-10`, `F-13`):** Di `ai_copilot_controller.py:L132-L266` & `ai_copilot_service.py:L112-L198,L573,L749`, wajibkan auth (atau BYOK + rate-limit ketat) pada `/api/ai/test-connection`, validasi `model` via regex `^[A-Za-z0-9._-]{1,80}$`, hapus loopback/private CIDR dari `_validate_omniroute_base_url` di `is_strict_env()` + fail-closed saat DNS error, dan **lepaskan sesi `db` sebelum `await` LLM**.
  15. **Cron Secret, Error Masking & `/api/health` Minimal (`F-43`, `F-56`):** Wajibkan `CRON_SECRET` di `is_strict_env()` (`email_controller.py:L21-L35`, fallback loopback-only di dev/test), ganti `{exc}` mentah (`admin_controller.py:L79,L125`, `email_controller.py:L252`) menjadi pesan generik + `error_id`, dan hapus `ACTIVE_DB_MODE`/`schema_version` dari `/api/health` publik (`main.py:L345-L361`).
- **Edge Cases & Invariants:**
  - Perbarui assertion lama di `tests/test_day1_auth_rbac.py:L29-L40` & `tests/test_fase0_keamanan_dan_ledger.py:L117-L122` untuk menguji anti-enumerasi pada `message` DAN `error_code`.
  - Mode `APP_ENV=test` tetap mengizinkan SQLite sementara & `PLN_TESTING=1`; fail-fast berlaku ketat pada `staging` & `production`.
  - Login Bearer headless (`set_cookie=False`) tetap kompatibel untuk REST/skrip uji.
- **Definition of Done (DoD):**
  - `.venv/bin/python -m py_compile` seluruh file diubah exit `0`.
  - Uji negatif RBAC: `viewer` → `403` pada 5 endpoint bulk-audit/FTP & 3 endpoint audit-log; `reservasi_admin` → `403` mutasi `User.role`/password Monitoring; `staff` → `403` soft-delete pegawai `admin`; `/auth/register` gagal mengikat NID eksisting.
  - Uji boundary: `file:///etc/passwd` ditolak Ellipse; `/api/database/query` ditolak di `staging`/`production`; `GET /api/jabatan` anonim → `401`; `GET /auth/logout` tidak memutasi sesi; `POST /api/ai/test-connection` anonim tanpa BYOK ditolak.
  - `.venv/bin/python run_all_tests.py` lulus 100% (exit `0`).

---

### Wave 2 — Reservasi/CMS Security, Audit/Crash Fix, Concurrency, StateBackend, `/ws` Broker & Proxy/WIB

- **Prasyarat:** Wave 1 selesai & `config/settings.py` aktif.
- **Scope ID (20):** `F-05`, `F-06` *(backend)*, `F-11`, `F-12`, `F-15`, `F-17`, `F-18`, `F-19`, `F-21` *(runtime)*, `F-23`, `F-32`, `F-43` *(`/api/setting`)*, `F-44` *(neg-L1)*, `F-46` *(`MAX_IMAGE_PIXELS`)*, `F-47` *(`PUBLIC_BASE_URL`)*, `F-49` *(StateBackend lock)*, `F-54` *(state/WS)*, `F-56` *(OAuth popup nonce)*, `F-58` *(WIB+reject+`can_approve`)*, `ENT-01`, `ENT-02`, `ENT-12`, `ENT-16` *(auth cache)*, `ENT-18` *(app proxy)*, `ENT-27` *(purge lock)*, `ENT-28`, `ENT-30` *(contact)*.
- **Target Files (~11 unit inti):**
  - Reservasi & CMS: `controllers/reservasi/agenda_controller.py`, `controllers/reservasi/setting_controller.py`, `services/reservasi/bridge_service.py`, `services/reservasi/email_service.py`
  - Realtime, Presensi & OAuth: `services/reservasi/realtime.py`, `services/reservasi/presensi_service.py`, `services/reservasi/google_oauth_email.py`, `main.py` *(proxy, `/ws`, `/oauth-popup-result`)*
  - State, Audit & Crash Fix: `services/state_backend.py`, `services/ttl_cache.py`, `services/audit_service.py`, `services/rbac_middleware.py`, `services/sertifikat_eksternal_service.py`, `services/sertifikasi_service.py`, `services/ai_tools_registry.py`
- **Action Spec:**
  1. **Tutup Panen `presensi_token` (`F-05`, `F-23`):** Di `agenda_controller.py:L592-L736`, hapus `agenda_kode` dari publik `GET /api/agenda/matrix` (khusus operator/pemilik terautentikasi); blokir paparan `presensi_token`/`presensi_url` pada `GET /api/agenda/track` untuk anonim (hanya pemilik atau operator ber-`reservasi_role` sah — perbaiki `L616-L618`; set `presensi_locked_hint=True` untuk lainnya).
  2. **Tutup Kebocoran PII Publik (`F-19`):** Di `agenda_controller.py:L261-L335,L548-L614`, hapus `pic_kontak`/`person` & detail internal dari `GET /api/display/agenda`, samarkan `agenda_nama`/`pic_nama` agenda Pending di `check-availability`, dan batasi pencarian anonim `/api/agenda/track` pada kode persis (nonaktifkan wildcard `ilike` nomor HP/nama PIC).
  3. **CMS `nh3` & Allowlist `/api/setting` (`F-06`, `F-43`):** Tambah `nh3` ke `requirements.txt` & `.venv`; ganti regex `_clean_page_body` (`setting_controller.py:L61-L79`) dengan `nh3.clean(...)` allowlist tag/atribut/skema `http/https/mailto`, dan filter `active == 1` pada publik `/api/pages` & `/api/page/{slug}`; ubah denylist `/api/setting` (`L113-L129`) ke allowlist key publik eksplisit dan batasi key `POST /api/settings/save`.
  4. **Rate-Limit `/api/contact/send` (`F-18`, `ENT-30`):** Pada `setting_controller.py:L104-L111,L541-L579`, pasang rate-limit IP ketat `StateBackend`, field honeypot, `max_length` Pydantic di `ContactMessageRequest`, dan sanitasi `\r`/`\n` sebelum logging.
  5. **Anti-Exfil `SMTP_PASSWORD` & SSRF `test-email` (`F-17`):** Di `setting_controller.py:L247-L268` & `reservasi/email_service.py:L122-L138,L315-L325`, larang penyuntikan `SMTP_PASSWORD` tersimpan bila override `host`/`port`/`user` berbeda dari config tersimpan, blokir IP privat/loopback/link-local & port non-SMTP (kecuali relay internal allowlisted), dan sanitasi pesan error respons.
  6. **Perbaiki Audit Trail Hilang 100% (`F-11`):** Ganti seluruh 12 pemanggilan `log_audit` di `sertifikat_eksternal_service.py:L1514..L3297` ke `record_audit` tanpa `except: pass` (ganti `logger.exception`); pindahkan `record_audit("BUAT_RESERVASI", ..., db=db)` sebelum `db.commit()` di `agenda_controller.py:L824-L837`.
  7. **Perbaiki Crash Runtime 100% (`F-12`):** Tambahkan import `record_audit` di `sertifikasi_service.py:L1478-L1518` (`upload_sertifikat_eksternal_pdf`); perbaiki `_tool_get_audit_logs_admin` (`ai_tools_registry.py:L1015-L1019`) membaca `res["data"]`/`res["total"]` dari dict `list_audit`; setel flag `can_view_audit` di `ai_copilot_service.py:L369`.
  8. **Proxy Trust, Anti-Spoofing IP & `PUBLIC_BASE_URL` (`F-15`, `F-47`, `ENT-18`):** Perbaiki `_client_ip()` (`audit_service.py:L14-L26`) memprioritaskan `x-vercel-forwarded-for`/`x-real-ip` atau hop paling kanan di luar `FORWARDED_ALLOW_IPS` (hentikan leftmost XFF); pasang `ProxyHeadersMiddleware` di `main.py`; selaraskan `X-Forwarded-Host` di `_enforce_cookie_csrf` (`rbac_middleware.py:L116`); wajibkan `settings.PUBLIC_BASE_URL` di `presensi_service.py:L85-L97`, verifikasi sertifikat, & `google_oauth_email.py:L136-L150`.
  9. **Atomic `DatabaseStateBackend` & Redis Lua (`F-21`, `F-44`, `F-49`, `ENT-12`, `ENT-28`):** Di `state_backend.py:L67-L275,L340-L352`, pakai atomic `INSERT ... ON CONFLICT DO UPDATE` (tidak pernah fail-open pada `IntegrityError`), Lua script atomik `INCR`+`EXPIRE` pada `RedisStateBackend`, pruning berkala `sys_rate_limit`, matikan L1 negative-cache untuk prefix `revoked_jti:`, dan lepaskan `self._lock` dari I/O jaringan DB.
  10. **Shared Cache & Eliminasi HitL Dual-Write (`ENT-02`, `F-32`, `ENT-16`):** Hapus `_PENDING_ACTIONS` lokal di `ai_tools_registry.py:L1501-L1529` (`StateBackend` SSOT tunggal); delegasikan `ttl_cache`, `_LIVE_CACHE`, & Gmail `_ACCESS_TOKEN_CACHE` ke `StateBackend` saat `REDIS_URL` aktif; gabungkan `_live_account` + `_enrich_reservasi_claims` (`rbac_middleware.py:L45-L72,L148-L215`) ke satu query `JOIN` ter-cache dengan invalidasi eksplisit saat mutasi role/password/akses.
  11. **Booking Conflict Guard & `bridge_service` (`F-21`, `F-58`):** Di `agenda_controller.py:L163-L258,L886-L911`, validasi ketat `waktu < waktu_selesai` pada semua rentang 1/multi-hari (tolak input invalid, bukan return `None`), panggil `_lock_room_row` di `update_agenda`, dan lewati cek bentrok ketika `jenis_agenda == 2` (Ditolak); di `bridge_service.py:L193-L233`, bandingkan waktu ter-parse & ikutkan status Pending.
  12. **WebSocket `/ws` Hardening & `RealtimeBroker` (`F-23`, `F-54`, `ENT-01`):** Hapus `?token=` query string di `/ws` (`main.py:L312-L343`, pakai cookie `HttpOnly` atau ticket 30s `POST /api/ws-ticket`), validasi header `Origin` terhadap `ALLOWED_ORIGINS`, jalankan `_live_account` + cek `reservasi_role`, dan bungkus `RealtimeManager` dengan `RealtimeBroker` ABC (`InMemoryBroker` + `RedisPubSubBroker`).
  13. **OAuth Nonce, Static `MAX_IMAGE_PIXELS`, Purge Lock & WIB (`F-46`, `F-56`, `F-58`, `ENT-27`):** Validasi state/nonce sekali pakai di `/oauth-popup-result` (`main.py:L486-L537`); tetapkan `Image.MAX_IMAGE_PIXELS` statis di `presensi_service.py:L302-L327`; lindungi `run_presensi_photo_retention_purge` dengan `pg_try_advisory_lock`/Redis lock; seragamkan waktu operasional ke `today_wib()`/`now_wib()` (fix label UTC→WIB `agenda_controller.py:L656`); hormati pencabutan `can_approve` (`auth_service.py:L89-L90`).
- **Edge Cases & Invariants:**
  - Perbarui `tests/test_presensi_qr.py` mengikuti kebijakan `F-05` (anonim `track` menerima `presensi_locked_hint=True`; pemilik/operator terautentikasi tetap menerima `presensi_url`).
  - Jaga Hard Invariant: `/presensi/{token}` & `/api/presensi/*` tetap bebas `get_tdc_user_optional`.
  - Pastikan impor paket `redis` bersifat lazy agar dev SQLite tanpa `redis` tidak gagal impor.
- **Definition of Done (DoD):**
  - `.venv/bin/python -m py_compile` seluruh file diubah exit `0`.
  - Audit & crash: `save_agenda` & CRUD sertifikat eksternal menulis baris nyata ke `audit_log`; `upload_sertifikat_eksternal_pdf` & AI tool audit lulus tanpa `NameError`/`ValueError`.
  - Security: anonim `matrix`/`track`/`display` bebas `agenda_kode`/`presensi_token`/`pic_kontak`; `<img/onerror=...>` tersanitasi `nh3`; `test-email` blokir exfil password; `/api/contact/send` kena `429`; spoofed XFF tidak bypass limit; `/ws?token=...` ditolak & cookie+Origin valid terhubung.
  - `.venv/bin/python run_all_tests.py` lulus 100% (exit `0`).

---

### Wave 3 — Konsolidasi Alembic `0004`, Schema/Constraints/Indexes, SQLite/PG Parity & Soft-Delete Kepatuhan

- **Prasyarat:** Wave 1–2 selesai.
- **Scope ID (14):** `F-14`, `F-21` *(DB constraints)*, `F-28`, `F-29`, `F-48` *(indexes)*, `F-51`, `F-57` *(drop dup indexes)*, `F-59` *(fixture `import_service`)*, `ENT-03` *(schema cols)*, `ENT-06`, `ENT-11`, `ENT-14` *(ORM `uq_email_periode`+log table)*, `ENT-15`, `ENT-16` *(indexes+`modul`)*, `ENT-26`, `ENT-27` *(UNIQUE `agenda_kode`)*.
- **Target Files (~10 unit inti):**
  - Migrasi & Skema: `migrations/versions/0004_enterprise_consolidation.py` *(baru)*, `migrations/env.py`, `database_schema.sql`
  - Engine & Timezone: `config/database.py`, `config/timeutil.py`
  - ORM Monitoring: `models/fase3.py`, `models/sertifikat_eksternal.py`, `models/sertifikasi.py`, `models/pelatihan.py`, `models/user.py`, `models/pegawai.py`, `models/riwayat_sertifikasi.py`, `models/email_log.py`
  - ORM Reservasi: `models/tdc_reservasi.py`
  - Soft-Delete & Audit: `services/audit_service.py`, `services/sertifikasi_service.py`, `controllers/sertifikasi_controller.py`, `controllers/master_controller.py`, `controllers/user_controller.py`, `controllers/reservasi/room_controller.py`
  - Integrity & Reset: `services/reset_service.py`, `services/dokumen_service.py`, `services/import_service.py`
- **Action Spec:**
  1. **Alembic `0004` — 5 Tabel `public` di Luar Alembic (`F-14`, `F-28`, `ENT-06`):** Masukkan secara idempoten (via `sa.inspect(bind)`) tabel `jadwal_pelatihan_mingguan`, `sertifikat_eksternal`, `template_sertifikat_eksternal`, `sys_security_state`, & `sys_rate_limit`.
  2. **Alembic `0004` — 9 Tabel `reservasi.*` + Log Email (`F-28`, `ENT-06`, `ENT-14`):** Masukkan seluruh skema `reservasi` (`room`, `agenda`, `presensi_peserta`, `presensi_media`, `slideshow`, `slideshow_media`, `pages`, `settings`, `portal_user_access`) plus tabel baru `reservasi.email_log_reservasi`.
  3. **Alembic `0004` — Kolom Extended, Storage, Soft-Delete & Audit (`ENT-03`, `ENT-11`, `ENT-16`):** Konsolidasikan 15+ kolom tambahan (`pelatihan.nomor_sertifikat`, `dokumen.id_pegawai`, `audit_log.nid`, `agenda.id_jadwal_pelatihan`, `agenda.estimasi_peserta`, `agenda.presensi_*`, `room_*`, `kategori_template`); tambah `storage_backend`/`storage_key` & ubah `isi`/`isi_bytes` nullable pada `dokumen` & `template_sertifikat_eksternal`; tambah `deleted_at` (indexed) pada `sertifikasi`, `pelatihan`, & `users`; tambah `modul`, `request_id`, `user_agent`, & `changes_json` pada `audit_log`.
  4. **Alembic `0004` — `UNIQUE`, Partial Index & 5 Missing FKs (`F-21`, `F-51`, `ENT-14`, `ENT-15`, `ENT-27`):** Tambah `UNIQUE` pada `agenda_kode`, `id_jadwal_pelatihan`, & `setting_variable`; deklarasikan `uq_email_periode` (`postgresql_where`, `sqlite_where`, `mssql_where`); tambah 5 FK hilang (`sertifikasi.id_dokumen`, `sertifikat_eksternal.id_template`, `agenda.agenda_tempat`, `portal_user_access.id_user`, `riwayat_sertifikasi.id_jenis_sertifikasi` memakai `render_as_batch=True` SQLite).
  5. **Alembic `0004` — 8 Composite/FK Indexes, Drop Dup & `downgrade()` (`F-48`, `F-57`, `ENT-16`):** Buat index panas pada `agenda(agenda_tempat, jenis_agenda, tgl_agenda, tgl_selesai)`, `agenda(agenda_pic_email, created_at)`, `sertifikasi(id_jenis_sertifikasi, id_pegawai, tgl_expired)`, `pegawai(unit_kerja, deleted_at, id_jabatan)`, `log_notifikasi_email(id_pegawai, waktu_kirim, status_kirim)`, `riwayat_sertifikasi(id_pegawai)`, `pelatihan(tahun_pelaksanaan)`, & `audit_log(entitas, nid, modul)`; drop redundant PK/prefix indexes; implementasikan `downgrade()` reversibel; sinkronkan `database_schema.sql` & seluruh `models/*.py`.
  6. **Matikan Runtime DDL & Cold-Start Lock (`F-28`, `ENT-06`):** Di `config/database.py:L139-L263,L402-L674`, hapus fast-path `"0003_fase4"` dan seluruh raw `ALTER TABLE` / `_ensure_permanent_cert_constraint` cold-start (`ACCESS EXCLUSIVE` lock); gunakan `settings.AUTO_MIGRATE_ON_STARTUP` (`False` di `staging`/`prod`; `True` di `dev`/`test` menjalankan `alembic upgrade head` murni tanpa `__table__.create()`).
  7. **Parity SQLite/PG, Dialect Guard & Timezone (`F-29`, `ENT-15`, `ENT-26`):** Di `config/database.py:L36-L116`, lindungi libpq `connect_args` dengan `url.startswith("postgresql")`, abstraksikan helper dialek (advisory lock, sequence reset, read-only), setel session timezone UTC saat connect, ganti semua `datetime.utcnow` di `models/tdc_reservasi.py` ke `now_utc_naive()`, dan daftarkan listener koneksi SQLite (`PRAGMA foreign_keys=ON`, `PRAGMA journal_mode=WAL`, `PRAGMA busy_timeout=5000`).
  8. **Gate Auto-Seed Demo (`F-14`):** Di `sertifikasi_controller.py:L883-L926`, batasi `_ensure_jadwal_mingguan_table_and_seed` agar tidak menyisipkan 3 jadwal dummy pada `is_strict_env()`.
  9. **Soft-Delete Kepatuhan (`ENT-11`):** Ubah `delete_sertifikasi`, `delete_pelatihan` (`sertifikasi_service.py:L992-L1044`), & delete user (`user_controller.py`/`tdc_user_controller.py`) ke soft-delete (`deleted_at = now_utc_naive()`) menjaga `RiwayatSertifikasi`/`LogNotifikasiEmail`/`Dokumen` utuh; filter `deleted_at.is_(None)` di seluruh query aktif/KPI/reminder/auth.
  10. **Audit Trail Lengkap & Indexed `modul` (`ENT-11`, `ENT-16`):** Perluas `record_audit()` mengisi `modul`, `request_id`, `user_agent`, `changes_json`, & `ip` (ekspor `ip` khusus admin); tambahkan audit event hilang (login sukses/gagal, logout, register, delete user, CRUD room); ganti 4× `ILIKE` di `audit_service.py:L81-L88` dengan filter terindeks pada `audit_log.modul`.
  11. **Generator `agenda_kode`, IntegrityError & Savepoint (`F-51`, `ENT-27`):** Ganti `max(agenda_id)+1` ke generator unik sequence/UUID pendek pada `agenda_kode`; tangkap `IntegrityError` + `db.rollback()`/savepoint `begin_nested()` di bulk certificate loops (`sertifikat_eksternal_service.py:L2858-L2861,L3249-L3253`), CRUD master (`master_controller.py:L128-L180,L336-L418,L570-L583`), & registrasi.
  12. **Sync NID, Remap Restore, Ref-Check & Cleanup Fixture (`F-51`, `F-59`):** Sinkronkan `User.username_nid` saat `update_pegawai` mengubah NID; remap `id_pegawai` di `dokumen` & `log_notifikasi_email` pada `run_restore_baseline` (`reset_service.py:L132-L176`); cek `SertifikatEksternal` di `_doc_still_referenced` (`dokumen_service.py:L112-L128`); hapus cabang hardcode fixture uji (`"Email Bentrok"`, `"JBT-ZZZ"`) di `import_service.py:L627,L648,L732`.
- **Edge Cases & Invariants:**
  - `PRAGMA foreign_keys=ON` di SQLite wajib selalu aktif; bila test lama gagal karena urutan FK/orphan fixture, perbaiki urutan hapus/fixture di test terkait (jangan matikan pragma).
  - `reset_service.py` (Zona Uji Admin) tetap dapat mereset data uji dengan urutan FK benar; soft-delete berlaku pada seluruh delete operasional normal.
  - Uji `0004` pada DUA kondisi: fresh DB kosong (`0001 -> 0004`) dan upgrade dari DB `0003` yang sebagian tabelnya sudah dibuat manual.
- **Definition of Done (DoD):**
  - Fresh SQLite DB lulus `alembic upgrade head` → `alembic downgrade -1` → `alembic upgrade head`, lalu app boot dengan `AUTO_MIGRATE_ON_STARTUP=0`; seluruh 27 tabel + `jadwal_pelatihan_mingguan` + `email_log_reservasi` hadir.
  - `PRAGMA foreign_keys` = `1` & `PRAGMA journal_mode` = `wal` terverifikasi; hapus sertifikasi mempertahankan `riwayat_sertifikasi` & `log_notifikasi_email`.
  - `audit_log` merekam `modul`, `ip`, & event auth/CRUD; duplikasi `agenda_kode` ditolak DB `UNIQUE`.
  - `.venv/bin/python run_all_tests.py` lulus 100% (exit `0`).

---

### Wave 4 — Enterprise Adapters (`DocumentStorage`, `TaskQueue`, Unified `EmailTransport`) & Streaming Backup/Media

- **Prasyarat:** Wave 2–3 selesai (kolom `storage_backend`/`storage_key` & tabel `email_log_reservasi` sudah ada di `0004`).
- **Scope ID (11):** `F-13` *(SMTP)*, `F-22` *(backend)*, `F-27`, `F-35` *(backup BYTEA)*, `F-46` *(Pillow verify & cleanup)*, `F-59` *(wire adapters)*, `ENT-03` *(wiring)*, `ENT-04`, `ENT-05` *(queue wiring)*, `ENT-13`, `ENT-14` *(transport)*.
- **Target Files (~10 unit inti):**
  - Storage & Media: `services/storage_backend.py`, `services/dokumen_service.py`, `services/reservasi/media_helper.py`, `controllers/reservasi/slideshow_controller.py`, `services/import_service.py` *(path mati)*, `main.py` *(`_serve_uploaded_media`)*
  - Backup & Export Streaming: `controllers/reservasi/backup_controller.py`, `services/backup_monitoring_service.py`, `controllers/reservasi/agenda_controller.py` *(Excel streaming)*
  - Email & Queue: `services/email_service.py`, `services/reservasi/email_service.py`, `services/task_queue_backend.py`
- **Action Spec:**
  1. **Wiring `DocumentStorageAdapter` ke `Dokumen` (`ENT-03`, `F-59`):** Sambungkan `get_storage_backend()` (`storage_backend.py:L22-L162`) ke `dokumen_service.py:L97-L171` (`create_dokumen`, `read_dokumen`, `delete_dokumen`) dengan fallback baca legacy BYTEA (`storage_backend IS NULL`) dan opsi redirect Presigned URL saat `STORAGE_BACKEND=s3`.
  2. **Wiring `TemplateSertifikatEksternal` & Hapus Path Mati (`ENT-03`):** Sambungkan `TemplateSertifikatEksternal` (`sertifikat_eksternal_service.py`) ke `DocumentStorageAdapter`; hapus penulisan path lokal mati `"storage/sertifikat/..."` pada `import_service.py:L899,L976,L1006,L1232,L1245`.
  3. **Storage-Backed Media & Anti-Stale Disk (`ENT-04`, `F-46`):** Pindahkan simpan/baca gambar ruangan & slideshow (`media_helper.py:L24-L127`) ke `DocumentStorageAdapter`; hentikan prioritas baca disk lokal di `_serve_uploaded_media` (`main.py:L119-L148`) agar 0 file basi antar-pod.
  4. **Validasi Pillow `verify()` & Cleanup Media (`F-46`):** Wajibkan `PIL.Image.open(...).verify()` di `media_helper.py` untuk semua ukuran file (tolak korup/polyglot/non-gambar meski `< 90 KB`), escape wildcard `ilike`, dan hapus media lama yatim saat update slideshow (`slideshow_controller.py:L109-L153`).
  5. **Backup Reservasi `POST`-Only Streaming & Snapshot Lengkap (`F-22`, `ENT-04`):** Di `backup_controller.py:L18-L139`, hentikan mutasi file pada `GET /api/backup/run` & `GET /backup/download` (wajib `POST` ber-CSRF + `record_audit`), lengkapi tabel snapshot (`PresensiPeserta`, metadata `PresensiMedia`, `SlideshowMedia`, kolom extended), dan kirim hasil backup sebagai `StreamingResponse` (atau via `DocumentStorageAdapter` ber-retensi, nol `/tmp`).
  6. **Anti-OOM Backup Monitoring (`F-35`):** Di `backup_monitoring_service.py:L80-L227`, terapkan proyeksi kolom eksplisit mengecualikan kolom BYTEA saat `include_pdfs=False` (hentikan `SELECT * FROM dokumen/template_sertifikat_eksternal`) + streaming gzip writer agar bebas amplifikasi RAM 4–5×.
  7. **Single-Step Streaming Excel Export (`ENT-04`):** Di `agenda_controller.py:L1136-L1166`, ubah export Excel agenda ke streaming langsung (`StreamingResponse` `.xlsx`), menghapus alur 2-langkah tulis file ke `writable/exports/`.
  8. **Konsolidasi `EmailTransportAdapter` (`ENT-14`):** Satukan `services/email_service.py` & `services/reservasi/email_service.py` di balik satu `EmailTransportAdapter` (`smtp` | `google_oauth` | `ms_graph` stub) dengan sumber konfigurasi & timeout seragam.
  9. **Cron Email SQL Filter & DB Release (`F-13`, `ENT-13`):** Di `run_daily_email_reminder_scan()` (`email_service.py:L723-L785`), dorong filter `tgl_expired <= cutoff` ke query SQL (hentikan `list_all_sertifikasi()`), muat `Setting` sekali per batch (hentikan 240+ query/batch), dan **lepaskan sesi DB sebelum panggilan jaringan SMTP/OAuth**.
  10. **Log Email DB, Header Sanitize & Sim-Only Outbox (`F-27`, `ENT-14`):** Alihkan log email reservasi dari flat-file `writable/logs/email_notifications.log` ke tabel DB `reservasi.email_log_reservasi`; strip `\r`/`\n` di seluruh header email (`build_message`, `L405-L424`); sanitasi `outbox_name` (`L567-L568`) via `os.path.basename` + regex alfanumerik; tulis `storage/email_outbox/` **hanya** pada mode simulasi/test.
  11. **Wiring `TaskQueueAdapter` ke Job Berat (`ENT-05`, `ENT-13`, `F-59`):** Sambungkan `get_task_queue_backend()` (`task_queue_backend.py:L21-L149`) pada notifikasi/cron email (gantikan `BackgroundTasks` non-persisten di `agenda_controller`, `setting_controller`, `email_controller`, `ai_tools_registry`), bulk import/ZIP, batch PDF sertifikat eksternal, dan backup berat dengan pelacakan status job di `StateBackend`.
- **Edge Cases & Invariants:**
  - Baris biner lama dengan `storage_backend IS NULL` wajib tetap terbaca transparan melalui fallback BYTEA.
  - Mode `PLN_TESTING=1` tetap menyimulasikan seluruh transport email tanpa koneksi jaringan nyata.
  - Perbarui `tests/test_monitoring_backup.py` bila sebelumnya memanggil rute backup `GET` lama.
- **Definition of Done (DoD):**
  - `.venv/bin/python -m py_compile` seluruh file diubah exit `0`.
  - Verifikasi wiring: `rg "email_notifications\.log"` = `0` pada path tulis runtime; `get_storage_backend()` aktif di `dokumen_service` & `media_helper`; `get_task_queue_backend()` memiliki pemanggil aktif di semua job berat.
  - Verifikasi keamanan & memori: `GET /api/backup/run` → `405`, `POST` → streaming backup + audit; `create_monitoring_backup(include_pdfs=False)` tanpa query BYTEA; upload gambar korup/polyglot ditolak `400`; header `\r\nBcc:` ternetralisasi.
  - `.venv/bin/python run_all_tests.py` lulus 100% (exit `0`).

---

### Wave 5 — Backend Async/I/O, Upload/PDF/Formula Safety, Pagination, N+1 Elimination & FTP Catalog Index

- **Prasyarat:** Wave 3–4 selesai (composite indexes `0004` & adapters aktif).
- **Scope ID (12):** `F-26`, `F-30`, `F-31`, `F-33`, `F-34`, `F-35` *(lists/ZIP/analytics)*, `F-48` *(queries)*, `F-49` *(aggregates/bulk)*, `F-50`, `F-58` *(analytics)*, `ENT-05` *(async/PDF)*, `ENT-07`, `ENT-29`.
- **Target Files (~11 unit inti):**
  - Helper Baru: `services/upload_security.py` *(baru)*, `services/export_security.py` *(baru)*
  - Upload & Export Controllers: `controllers/bulk_import_controller.py`, `controllers/sertifikasi_controller.py`, `controllers/sertifikat_eksternal_controller.py`, `controllers/reservasi/presensi_controller.py`, `controllers/master_controller.py`
  - Query, N+1, PDF & FTP Services: `services/sertifikasi_service.py`, `services/sertifikat_eksternal_service.py`, `services/bulk_audit_service.py`, `services/ftp_catalog_service.py`, `controllers/reservasi/dashboard_controller.py`, `services/ellipse_sync_service.py`, `services/ai_tools_registry.py`
- **Action Spec:**
  1. **Chunked Upload Guard & Anti-Bomb (`F-31`):** Buat `services/upload_security.py`: baca `UploadFile` per-chunk (64 KB) dengan batas keras 4–5 MB **sebelum** muat RAM (`HTTP 413`), cek magic bytes (`%PDF-`, `PK\x03\x04`, JPEG/PNG/WEBP), cek rasio dekompresi & ukuran tak-terkompresi XLSX/ZIP sebelum `openpyxl` (`MAX_ROWS` ketat), serta batas MediaBox PDF & piksel gambar sebelum render 300 DPI.
  2. **Terapkan Upload Guard di 5 Controller (`F-31`):** Pasang helper `upload_security.py` di `bulk_import_controller:L250-L280`, `master_controller:L285-L306`, `sertifikasi_controller:L95-L102,L798`, `sertifikat_eksternal_controller:L209-L218,L405-L439,L542-L563`, & `presensi_controller:L286-L428`.
  3. **Hilangkan Blocking I/O di `async def` & Lock Kompresi (`F-30`, `ENT-05`):** Ubah handler sinkron berat dari `async def` ke `def` (threadpool FastAPI) atau bungkus panggilan blocking (`openpyxl`, PyMuPDF, Pillow, sync `httpx`, `socket.getaddrinfo`) dengan `run_in_threadpool`; pindahkan `optimize_pdf()` keluar dari transaksi DB + `FOR UPDATE` (`sertifikasi_service.py:L1184-L1204`).
  4. **Cached PDF Serve & `Content-Disposition` Aman (`F-50`):** Di `sertifikat_eksternal_controller.py:L326-L370,L622-L666` & `sertifikat_eksternal_service.py:L3745-L3751`, sajikan langsung PDF tersimpan dari `cert.id_dokumen` pada `download-pdf`, `preview-pdf`, & verify token (regen hanya saat data/template berubah; simpan hasil optimasi sekali), tambah ETag/Cache-Control `preview.png`, dan strip `"`, `\r`, `\n`, & karakter kontrol pada `Content-Disposition`.
  5. **Sanitasi Formula Excel/CSV di Seluruh 6 Eksportir (`F-26`, `ENT-07`):** Buat `services/export_security.py` (`sanitize_spreadsheet_cell()` prefiks `'` untuk string berawalan `=`, `+`, `-`, `@`, `\t`, `\r`) dan ubah eksportir besar ke `openpyxl.Workbook(write_only=True)` + batas ukuran/streaming ZIP massal pada:
     - `controllers/bulk_import_controller.py:L322-L372` (template & laporan import),
     - `controllers/sertifikat_eksternal_controller.py:L289-L303` (export CSV/Excel sertifikat eksternal),
     - `controllers/reservasi/agenda_controller.py:L1088-L1133` (export Excel reservasi),
     - `services/reservasi/presensi_service.py:L737-L812` (export Excel/CSV daftar hadir & handoff),
     - `services/bulk_audit_service.py:L611-L656` (export Excel hasil bulk audit),
     - `services/sertifikasi_service.py:L1638-L1681` (export Excel/ZIP sertifikasi & pelatihan).
  6. **Paginasi Wajib 6 Endpoint & Slim `/api/bootstrap` (`F-35`, `ENT-07`):** Wajibkan paginasi server-side (`default=50, max=200`, envelope `data`/`total`/`page`/`limit`/`has_more`) pada `/api/sertifikasi`, `/api/pelatihan`, `/api/riwayat`, `/api/pegawai`, `/api/agenda`, & `/api/reservasi/presensi/{id}/rekap`; pangkas `/api/bootstrap` (`sertifikasi_controller.py:L146-L157`) ke KPI + master ringan + halaman awal terbatas; tambah batas rentang tanggal default di `/api/display/agenda` & `/api/dashboard/analytics`.
  7. **Eliminasi Seluruh 8 Pola N+1 (`F-33`, `F-48`, `ENT-07`):** Terapkan `joinedload` berantai & `contains_eager()` (mengganti `.join()`+`joinedload()` ganda) pada 8 titik terverifikasi:
     - `sertifikasi_service.py:L283-L287` (`query_sertifikasi` → `Sertifikasi.pegawai -> Pegawai.jabatan`),
     - `sertifikasi_service.py:L806-L807` (`list_pelatihan` → `Pegawai.jabatan`),
     - `ellipse_sync_service.py:L239,L319` (`sync_ellipse_master_sdm` → `Pegawai.jabatan`),
     - `import_service.py` (batch lookup `Pegawai` + `Jabatan`),
     - `agenda_controller.py:L400-L402` (`list_agenda` → `User.pegawai`),
     - `user_controller.py:L74-L77` & `tdc_user_controller.py` (`list_users`/`registered_accounts` → `User.pegawai`),
     - `ai_tools_registry.py:L689-L728,L841-L846,L992-L996` (`Sertifikasi.master_jenis` & `pegawai`),
     - `sertifikasi_service.py:L1570-L1795` & `bulk_audit_service.py:L695-L714` (batch `Dokumen.id_dokumen.in_(...)` di seluruh ZIP builder).
  8. **Konsolidasi Agregat & Transaksi Bulk (`F-49`):** Gabungkan multi-`COUNT` dashboard Monitoring (4 query), Control Room (`dashboard_controller.py:L18-L45`, 8 query), Rekap Presensi (2× identik), Audit Telemetry (5 scan), & Sertifikat Eksternal (8 query) menjadi 1 query `CASE WHEN`; satukan `delete_*_bulk` ke 1 transaksi tunggal; hapus `SessionLocal()` bersarang pada `update/renew_sertifikasi`.
  9. **Query Sargable, PDF Filename Match & Fix Analitik (`F-35`, `F-48`, `F-58`):** Ubah `extract("year", ...)` ke range tanggal sargable & simpan kunci uppercase ternormalisasi saat tulis; optimalkan `match_pdf_filename` (`sertifikasi_service.py:L947-L951`) via filter SQL terindeks (hentikan full-table load `sertifikat_eksternal`); perbaiki analitik heatmap multi-hari (ekspansi hari ke-2..N) & pembagi periode occupancy aktual (`dashboard_controller.py:L112-L139`).
  10. **`FtpCatalogRepository` & Indeks Terbalik `O(log N)` (`F-34`, `ENT-29`):** Hapus dead query `Pelatihan` (`lat_by_peg`) di `bulk_audit_service.py:L325-L342`; bungkus `ftp_catalog_service.py:L21-L202` di balik `FtpCatalogRepository` (baca `settings.FTP_CATALOG_PATH`, fallback kosong aman); bangun indeks terbalik token/NID ringkas menggantikan linear scan `O(M × 82.989)` & `peg_by_name`.
- **Edge Cases & Invariants:**
  - Pertahankan kompatibilitas envelope JSON (`data` tetap list + metadata `total`/`page`/`limit`/`has_more`) agar frontend & test eksisting tidak pecah sebelum Wave 7 menyempurnakan paginator UI.
  - `sanitize_spreadsheet_cell()` hanya memprefiks tipe `str`; tipe `int`/`float` tetap numerik murni di Excel.
- **Definition of Done (DoD):**
  - `.venv/bin/python -m py_compile` seluruh file diubah exit `0`.
  - Upload & export: payload >5 MB ditolak `413` streaming; `=HYPERLINK(...)` menjadi `'=HYPERLINK(...)` di 6 eksportir; `download-pdf` sertifikat eksternal menyajikan `id_dokumen` tanpa regen ulang; `Content-Disposition` bebas `\r\n"`.
  - Performa: SQLAlchemy query counter memastikan `query_sertifikasi`/`list_agenda`/`list_users` konstan (<=3 query); bulk audit 200 nama <500 ms; heatmap menghitung semua hari rentang multi-hari.
  - `.venv/bin/python run_all_tests.py` lulus 100% (exit `0`).

---

### Wave 6 — Frontend Security (`DOMPurify`, CSP, Iframe Sandbox, Storage/Guard) & Kontrak API

- **Prasyarat:** Wave 1–5 selesai (endpoint `POST` backup, streaming Excel, auth guards, `nh3` CMS, & password policy 8 char aktif).
- **Scope ID (13):** `F-05` *(UI copy)*, `F-06` *(frontend+CSP)*, `F-07` *(UI menu)*, `F-22` *(UI backup)*, `F-24`, `F-25`, `F-45` *(UI)*, `F-47` *(guard `/dashboard`, SRI, strip admin)*, `F-53`, `F-57` *(Copilot lazy)*, `F-59` *(UI dead/a11y)*, `ENT-24` *(Jinja2 cache+CSP scope)*.
- **Target Files (~10 unit inti):**
  - Vendor & Views: `frontend_tdc_public/assets/vendor/purify.min.js` *(baru lokal)*, `views/reservasi/index.html`, `views/reservasi/dashboard.html`, `views/index.html`
  - Portal Monitoring JS: `public/js/features/email.js`, `public/js/features/sertifikat_eksternal.js`, `public/js/features/users.js`, `public/js/core/session.js`
  - Copilot & Server Guard: `frontend_tdc_public/assets/js/tdc_copilot.js`, `main.py` *(CSP, `/dashboard` redirect, Jinja2 `FileSystemLoader`, `_VERIFY_RATE_BUCKET`)*
- **Action Spec:**
  1. **Sanitizer `DOMPurify` Lokal (`F-06`):** Pasang `DOMPurify` terpin lokal (`frontend_tdc_public/assets/vendor/purify.min.js`) dan ganti seluruh regex `sanitizeCmsHtml`/`pagePreviewHtml` sebelum `v-html` pada `views/reservasi/index.html:L6017,L6625,L7176,L8521,L10960-L10965` & `views/reservasi/dashboard.html:L5011,L6254-L6260`.
  2. **Scoping CSP Ketat (`F-06`, `ENT-24`):** Di `main.py:L255-L266`, hapus `'unsafe-inline'` & `'unsafe-eval'` dari CSP pada `/monitoring`, `/presensi/`, `/verify/cert/`, & API; pertahankan `'unsafe-eval'` **hanya** pada rute Vue 2 legacy `/` & `/dashboard` (Hard Invariant).
  3. **Cache Template Jinja2 (`ENT-24`):** Di `main.py:L570-L598` & controller Jinja2 (`presensi_controller.py`, `db_viewer_controller.py`), ganti pembacaan `from_string` tiap request menjadi cached `Environment(loader=FileSystemLoader("views"), autoescape=True)`.
  4. **Isolasi API Key BYOK (`F-24`):** Di `sertifikat_eksternal.js:L76-L92,L131,L1822`, ubah `state?.user` menjadi `state?.currentUser`, pindahkan penyimpanan API key Gemini pribadi ke `sessionStorage`, dan hapus seluruh kunci BYOK pada `doLogout()` (`session.js:L298-L308`).
  5. **Email Iframe Sandbox & Escaping (`F-25`, `F-53`):** Di `public/js/features/email.js:L39-L88,L146-L158`, hapus `allow-scripts` dan `allow-same-origin` dari `sandbox` iframe pratinjau email, serta bungkus seluruh interpolasi label/status dengan `esc()`.
  6. **Validasi Redirect & Lazy Status Copilot (`F-25`, `F-57`):** Di `tdc_copilot.js:L726-L768,L1141`, validasi `action.url` hanya menerima path relatif same-origin (`/^\/(?!\/)/`) sebelum navigasi (tolak `javascript:`/`//`/origin eksternal), dan tunda fetch `/api/ai/status` hingga widget Copilot dibuka.
  7. **Server-Side Guard `/dashboard` & Strip Admin Publik (`F-47`):** Di `main.py:L470-L548`, pasang verifikasi auth server-side pada `GET /dashboard` (redirect `302/307` ke `/?login=1` bila anonim/tanpa akses dashboard, jangan kirim 547 KB HTML admin ke publik); hapus fungsi approval admin mati dari `views/reservasi/index.html:L11448-L11511`.
  8. **Kontrak Logout `POST`, Backup Streaming & `modalTrack` (`F-05`, `F-22`, `F-44`):** Pastikan seluruh tombol logout di `/`, `/dashboard`, & `/monitoring` memakai `POST` + `X-CSRF-Token`; ubah tombol backup & export Excel Control Room memakai `POST`/streaming langsung; selaraskan pesan privasi `modalTrack` dengan kebijakan `F-05`.
  9. **Password Policy, Error Extractor & Menu Viewer (`F-07`, `F-45`, `F-53`):** Hapus menu audit dari `VIEW_ACCESS.viewer` (`session.js:L41-L44`); hapus tombol `Gunakan 123456` (`users.js:L59-L60,L104-L120`); samakan validasi ganti password ke minimal 8 karakter + buat helper ekstraktor `extractApiError(detail)` di `index.html` & `dashboard.html` (hapus `[object Object]`).
  10. **Dead Code, SRI & Aksesibilitas (`F-47`, `F-59`):** Hapus 7 dead UI actions/`auditLogReservasi` (`session.js`) & `_VERIFY_RATE_BUCKET` (`main.py:L554`); hapus `user-scalable=no` pada `<meta name="viewport">` (`index.html:L12`, `dashboard.html:L7`); tambahkan `noopener,noreferrer` di seluruh `window.open`/`target="_blank"`; pasang lazy-load + SRI pada `xlsx` (`views/index.html:L38`).
- **Edge Cases & Invariants:**
  - `#pln-grid-field` & seluruh fitur `/monitoring` wajib lolos CSP ketat (`cspViolationsCount: 0`).
  - Jaga Zero CSS Gradient (`rg` = `0`) & `impeccable detect --no-advisory` = `0`.
  - Klien WebSocket di `index.html` & `dashboard.html` terhubung otomatis via cookie `HttpOnly` tanpa `?token=`.
- **Definition of Done (DoD):**
  - `node --check` seluruh ES modules + `node` `vm.Script` pada `views/reservasi/{index,dashboard,presensi}.html` & `views/index.html` exit `0`.
  - `rg` zero-gradient = `0`, `impeccable detect --no-advisory` = `0`, `node --test tests/frontend/*.test.mjs` = `11/11 PASS`.
  - Verifikasi HTTP/DOM: `GET /dashboard` anonim merespons redirect (bukan 200 HTML admin); CSP `/monitoring` bebas `'unsafe-inline'`/`'unsafe-eval'`; `tdc_copilot.js` menolak `javascript:alert(1)` & `https://evil.com`; `email.js` iframe sandbox tanpa `allow-scripts` & `allow-same-origin`.
  - `.venv/bin/python run_all_tests.py` lulus 100% (exit `0`).

---

### Wave 7 — Frontend Performance, Polling, Asset Cleanup (25,9 MB) & Intranet/Subpath Readiness

- **Prasyarat:** Wave 5–6 selesai (pagination backend & security frontend stabil).
- **Scope ID (7):** `F-36`, `F-37`, `F-38`, `F-52`, `F-57` *(fonts)*, `ENT-24` *(intranet vendor, `APP_ROOT_PATH`, `/api/v1/`)*.
- **Target Files (~11 unit inti):**
  - Monitoring JS: `public/js/main.js`, `public/js/core/api.js`, `public/js/core/data.js`, `public/js/core/session.js`, `public/js/features/dashboard.js`, `public/js/features/audit.js`, `public/js/ui/grid_field.js`
  - Views: `views/index.html`, `views/reservasi/index.html`, `views/reservasi/dashboard.html`, `views/verify_certificate.html`, `views/reservasi/presensi.html`
  - Deploy, Routing & Assets: `vercel.json`, `.vercelignore`, `main.py` *(mounts, `_asset_version`, `APP_ROOT_PATH`, `/api/v1/`)*, `frontend_tdc_public/` & `public/`
- **Action Spec:**
  1. **Hentikan Badai 403 Login (`F-36`):** Di `session.js:L205-L258` & `views/reservasi/index.html:L10670-L10688`, setel `accountsLoaded = true` saat menerima `403` dan lewati auto-fetch `/api/auth/registered-accounts` pada lingkungan produksi.
  2. **Pisah Filter Tabel, Debounce 250ms & Paginator Server-Side (`F-36`):** Di `dashboard.js:L243-L254` & `audit.js:L187-L233`, pisahkan pemfilteran tabel `detailTable()` dari `renderDashboard()`/`loadDashboardActivityFeed()`, pasang debounce `250ms` di `#mainTableSearch` & 9 input pencarian lain, dan sambungkan kontrol halaman UI ke query `page`/`limit`/`q`.
  3. **Hentikan Amplifikasi Polling 20 Detik & Isolasi Jam Vue (`F-37`):** Di `views/reservasi/index.html:L11530-L11592`, matikan `startPollingFallback()` otomatis bagi pengunjung publik anonim. Di `views/reservasi/dashboard.html:L8529-L8597,L6412`, deduplikasi pemanggilan paralel `/api/agenda`, longgarkan interval polling fallback ke `60–120s` (pause saat `document.hidden`), dan pisahkan jam live 1-detik ke DOM updater independen di luar root Vue 550 KB.
  4. **Lazy ES Modules, Single Retry & Idle `rAF` (`F-52`):** Ubah 15 static import fitur di `public/js/main.js:L5-L26` ke dynamic `import()` per view/role aktif (tunda 135,8 KB `sertifikat_eksternal.js` hingga tab dibuka); satukan retry ganda `fetchWithRetry` (`data.js:L156-L219`) & `api.get` (`api.js:L76-L86`) menjadi satu retry backoff terbatas; di `grid_field.js:L260-L308`, hentikan total loop `requestAnimationFrame` saat idle/tersembunyi dan hapus duplikasi listener `pointermove`+`mousemove`.
  5. **Konfigurasi `@vercel/static`, `.vercelignore` & `Cache-Control` (`F-38`, `F-52`):** Di `vercel.json:L6-L38` & `.vercelignore:L1-L19`, sajikan statis via `@vercel/static`, sertakan `data/baseline_demo_snapshot.json.gz`, tambahkan `data/uji/`, `data_uji/`, & `synology_ftp_catalog.json` ke `.vercelignore`, dan selaraskan `Cache-Control` (long-cache immutable untuk `?v=`, `no-cache` untuk semua HTML SPA).
  6. **Pembersihan 25,9 MB Aset Mati & Mount Yatim (`F-38`):** Setelah verifikasi `rg` = `0`, hapus file `.map` (3,73 MB), SCSS/unminified source (3,33 MB), font legacy tak terpakai (3,06 MB), 3 mount yatim `main.py:L155-L158` (`/css`, `/img`, `/exports`), `public/bg_login.jpg` (2,07 MB) & logo partner yatim, serta 450 KB tag vendor mati (`quill`, `pusher`, `vue-carousel`, `vue-masonry`, `anime`, `vuejs-paginate`).
  7. **Kompresi Aman `tdc_logo.png` & Cache `_asset_version` (`F-38`):** **Kompresi `frontend_tdc_public/assets/images/tdc_logo.png` (1,92 MB → ~30 KB PNG 256×256) — DILARANG DIHAPUS** karena aktif dipakai QR logo; cache hasil `_asset_version()` (`main.py:L367-L422`) sekali saat startup (hentikan `os.walk`+`os.stat` tiap request).
  8. **Intranet Air-Gap Vendoring (`F-57`, `ENT-24`):** Vendor-kan secara lokal SheetJS (`xlsx.full.min.js`), ikon MDI/FontAwesome, & font lokal di `frontend_tdc_public/assets/vendor/` lalu hapus seluruh tag CDN publik (`fonts.googleapis.com`, `cdnjs.cloudflare.com`, `cdn.jsdelivr.net`) pada 5 file `views/` agar 100% berfungsi offline di intranet PLN tanpa render-blocking.
  9. **Subpath `APP_ROOT_PATH` & `/api/v1/` Alias (`ENT-24`):** Konfigurasikan `FastAPI(root_path=settings.APP_ROOT_PATH)`, injeksikan `BASE_PATH` ke seluruh template HTML, `public/js/core/api.js`, & WebSocket (`${wsProto}//${loc.host}${BASE_PATH}/ws`), serta daftarkan alias router `/api/v1/` sejajar `/api/`.
- **Edge Cases & Invariants:**
  - Wajib `rg` sebelum menghapus berkas aset agar 0 gambar aktif (klaster fasilitas, logo mitra aktif, `tdc_logo.png`) terhapus.
  - Uji optik QR logo (`test_sertifikat_eksternal.py` / `zbarimg`) pasca-kompresi `tdc_logo.png` memastikan hasil scan 100% akurat.
  - Saat `APP_ROOT_PATH=""` (default root), URL tetap bersih tanpa double-slash `//`.
- **Definition of Done (DoD):**
  - `node --check`, `vm.Script`, zero-gradient `rg` = `0`, `impeccable detect --no-advisory` = `0`, & `node --test tests/frontend/*.test.mjs` = `11/11 PASS`.
  - Ukuran total direktori statis turun >50%; `tdc_logo.png` ada & <100 KB; `rg "(fonts\.googleapis|cdnjs\.cloudflare|cdn\.jsdelivr)" views/` = `0`.
  - `GET /api/v1/health` = `200`; server uji dengan `APP_ROOT_PATH=/tdc` merespons normal pada HTML, aset statis, & API.
  - `.venv/bin/python run_all_tests.py` lulus 100% (exit `0`).

---

### Wave 8 — Container Hardening, Observability (`/livez`/`/readyz`/JSON Log), CLI Scripts & Git Hygiene

- **Prasyarat:** Wave 1–7 selesai (seluruh dependensi Python, aset, & `config/settings.py` sudah final).
- **Scope ID (11):** `F-09`, `F-39`, `F-40`, `F-42`, `F-54` *(runtime flags)*, `F-55` *(pin deps & cron)*, `F-60`, `ENT-18` *(CLI proxy flags)*, `ENT-19`, `ENT-20`, `ENT-23`.
- **Target Files (~10 unit inti):**
  - Packaging & Deploy: `.dockerignore` *(baru)*, `Dockerfile`, `Procfile`, `render.yaml`, `requirements.txt`, `requirements-enterprise.txt` *(baru)*, `vercel.json` *(cron)*
  - Observability & Lifespan: `main.py` *(`/livez`, `/readyz`, `lifespan`, JSON logging, `X-Request-ID`, Sentry/Prometheus hooks)*, `config/database.py` *(`test_db_connection`)*
  - CLI Scripts & Git Hygiene: `scripts/migrate_tdc_sqlite_to_neon.py`, `scripts/seed_comprehensive_demo.py`, `db_cli.py`, `manage_users.py`, `run_demo.py`, `verify_database.py`, `generate_sample_excel.py`, `.gitignore`
- **Action Spec:**
  1. **`.dockerignore` Ketat (`F-09`, `ENT-23`):** Buat `.dockerignore` mengecualikan `.env*`, `.venv/`, `.git/`, `storage/`, `writable/`, `data_uji/`, `data/uji/`, `*.m4a`, `*.zip`, `*.pdf`, `*.docx`, `Pesan_WA_*.txt`, & `synology_ftp_catalog.json`.
  2. **Multi-Stage Non-Root `Dockerfile` & Multi-Worker Entrypoint (`F-09`, `F-54`, `ENT-18`, `ENT-23`):** Tulis ulang `Dockerfile` multi-stage `python:3.12-slim` (selaras CI), hapus build tools di stage final, jalankan non-root `USER appuser`, tambah `HEALTHCHECK` ke `/livez`, pakai `$PORT` dinamis & Gunicorn/Uvicorn multi-worker (`WEB_CONCURRENCY`) dengan `--proxy-headers --forwarded-allow-ips=${FORWARDED_ALLOW_IPS:-127.0.0.1} --timeout-keep-alive 30`; samakan `Procfile` & `render.yaml`.
  3. **Pin Dependensi, Cron Parity & FastAPI `lifespan` (`F-55`, `ENT-23`):** Pin versi eksak seluruh paket di `requirements.txt` (termasuk `nh3`), buat `requirements-enterprise.txt` (`redis`, `rq`, `boto3`, `gunicorn`, `sentry-sdk`, `prometheus-fastapi-instrumentator`), seragamkan jadwal cron `vercel.json:L47-L52` dengan GitHub Actions, dan migrasikan `@app.on_event("startup")` (`main.py:L304-L309`) ke `lifespan` dengan graceful shutdown (`engine.dispose()`, tutup koneksi WebSocket & broker).
  4. **Health Probes `/livez` & `/readyz` (`ENT-19`):** Tambahkan `GET /livez` (HTTP `200` ringan tanpa I/O) dan `GET /readyz` (cek DB + Redis jika `REDIS_URL` aktif + Storage jika aktif; kembalikan **HTTP `503`** saat unhealthy), serta perbaiki `GET /api/health` agar mengembalikan **HTTP `503`** saat DB mati.
  5. **Structured JSON Logging, `X-Request-ID` & Telemetry Hooks (`ENT-20`):** Pasang middleware `X-Request-ID` (`contextvars`) dan `logging.dictConfig` berformat JSON ke `stdout` (`timestamp`, `level`, `request_id`, `logger`, `message`), ganti seluruh 6 `print()` error operasional (`email_controller`, `audit_service`, `auth_service`, `email_service`, `sertifikasi_service`) ke logger terstruktur, serta pasang hook opsional `SENTRY_DSN` & `ENABLE_PROMETHEUS_METRICS=1` (`/metrics`).
  6. **Hardening Skrip Migrasi & CLI Mutasi (`F-39`, `F-40`):** Di `scripts/migrate_tdc_sqlite_to_neon.py:L16,L33,L52-L81`, hapus path `/home/dapp/...` & 8 password plaintext lemah (wajib argumen CLI/env + generate random strong password; catat rotasi akun Neon). Pasang guard `is_strict_env()` + konfirmasi interaktif wajib di `scripts/seed_comprehensive_demo.py` & `manage_users.py` (redaksi output password stdout), dan batasi `db_cli.py:L67-L100` ke transaksi read-only + whitelist tabel.
  7. **Placeholder Hygiene & Skrip Legacy (`F-60`):** Ubah `run_demo.py:L31` ke `127.0.0.1`, ganti IP internal NAS `10.7.43.8:5001` (`ftp_catalog_service.py:L6`) & email pribadi tim (`generate_sample_excel.py:L221`) ke env/placeholder dummy, serta perbarui atau arsipkan `verify_database.py`.
  8. **`.gitignore` & Git Tracking Cleanup ~76 MB (`F-42`, `F-60`):** Rapikan `.gitignore` (hapus duplikat; tambah `*.db`, `*.sqlite-wal`, `*.sqlite-shm`, `.pytest_cache/`, upload `images/rooms/*`, `~$*.docx`, `*.m4a`), lalu lepaskan pelacakan Git ~76 MB berkas non-kode (`synology_ftp_catalog.json`, PDF/DOCX presentasi, `Pesan_WA_*.txt`, `transkrip_diskusi_lengkap.txt`, `diagram_aset/`, `Template desain sertifikat.png`, duplikat `data/uji/`) via **`git rm --cached`** tanpa menghapus salinan lokal user.
- **Edge Cases & Invariants:**
  - Versi `requirements.txt` yang di-pin wajib kompatibel dengan Python `3.12` (CI/Dockerfile) dan `.venv` lokal.
  - Dilarang `rm -rf` berkas presentasi/audio/WA lokal milik user; gunakan `git rm --cached` + `.gitignore` saja.
- **Definition of Done (DoD):**
  - `GET /livez` = `200`; `GET /readyz` & `GET /api/health` = `503` saat DB gagal; header `X-Request-ID` hadir & log `stdout` valid JSON.
  - `.dockerignore` memblokir `.env*`/`.venv`/`.git`/`storage`/`writable`/`data_uji`; `Dockerfile` non-root `python:3.12-slim` multi-stage + `HEALTHCHECK` (uji build bila `docker` tersedia).
  - `git ls-files` bebas `.env*`, `synology_ftp_catalog.json`, `Pesan_WA_*.txt`, `*.docx`, `*.pdf` presentasi, & duplikat `data/uji/`.
  - `db_cli.py`, `seed_comprehensive_demo.py`, & `manage_users.py` menolak mutasi saat `APP_ENV=production`; `.venv/bin/python run_all_tests.py` lulus 100%.

---

### Wave 9 — Hermetic Test Suite, E2E/Multi-Worker Verification & Generate `ENTERPRISE_SCALING_GUIDE.md`

- **Prasyarat:** Wave 1–8 selesai 100%.
- **Scope ID (6 + 4 Deferred):** `F-41`, `F-55` *(tests)* + penyusunan `ENTERPRISE_SCALING_GUIDE.md` mencakup `[DEFERRED: UPGRADE-AT-PLN]` (`ENT-08`, `ENT-09`, `ENT-17`, `ENT-31`) serta seluruh playbook cutover enterprise (`ENT-01..31`).
- **Target Files (~9 unit inti):**
  - Test Isolation & E2E: `tests/_isolated_env.py`, `tests/e2e/smoke_playwright.py`, `tests/fixtures/ftp_catalog_sample.json` *(baru mini)*
  - Perbaikan Suite Eksisting: `tests/test_theo_business_logic.py`, `tests/test_fase3_backend.py`, `tests/test_day1_auth_rbac.py`, `tests/test_day2_sertifikasi_history.py`, `tests/test_day3_email_notification.py`
  - Suite Baru, CI & Guide: `tests/test_finalization_security_enterprise.py` *(baru)*, `run_all_tests.py`, `.github/workflows/ci.yml`, `ENTERPRISE_SCALING_GUIDE.md` *(baru)*
- **Action Spec:**
  1. **Isolasi Test 100% Hermetic (`F-41`):** Perbarui `tests/_isolated_env.py:L22-L45` untuk mengarahkan seluruh direktori tulis (`WRITABLE_DIR`, `EMAIL_OUTBOX_DIR`, `STORAGE_LOCAL_DIR`, upload media ruangan/slideshow) ke `TemporaryDirectory` yang dibersihkan `atexit`, serta arahkan `FTP_CATALOG_PATH` ke `tests/fixtures/ftp_catalog_sample.json`.
  2. **Perbarui E2E Playwright 4 Rute (`F-41`):** Perbarui `tests/e2e/smoke_playwright.py:L55-L63` agar menguji seluruh 4 rute aktif: `/monitoring` (login `#loginNid`), `/` (portal publik & `modalTrack`), `/dashboard` (redirect anonim + Control Room terautentikasi), dan `/presensi/{token}` (form mobile).
  3. **Perbaiki Test Tautologis & Silent-Skip (`F-55`):** Tulis ulang `tests/test_theo_business_logic.py:L54-L79` agar memanggil fungsi layanan produksi nyata (durasi `0..5` tahun); hapus fallback `"gzip"` (`L344`) & silent skip `os.path.exists(...)` (`L411-L443`) di `tests/test_fase3_backend.py`.
  4. **Pytest Discovery `test_day1..3` (`F-55`):** Konversi `test_day1_auth_rbac.py`, `test_day2_sertifikasi_history.py`, & `test_day3_email_notification.py` ke `unittest.TestCase` / `def test_*` agar discoverable oleh `pytest` sambil tetap kompatibel dengan `run_all_tests.py`.
  5. **Suite Regresi Finalisasi & CI Parity:** Buat `tests/test_finalization_security_enterprise.py` dan daftarkan di `run_all_tests.py` + `.github/workflows/ci.yml` (tambah step `pytest` & `alembic upgrade head` fresh DB) memverifikasi seluruh hardening Waves 1–8: RBAC negatif, takeover, SSRF, XSS `nh3`, CSRF/logout `GET`, formula Excel, upload >5 MB, atomic rate-limit, Alembic `0004` upgrade+downgrade, soft-delete, pagination, `/livez`/`/readyz` 503, `APP_ROOT_PATH=/tdc`, & `/api/v1/`.
  6. **Verifikasi Multi-Worker Runtime:** Jalankan smoke test `uvicorn main:app --workers 2` pada port alokasi akun terisolasi dengan SQLite WAL sementara, verifikasi login, revokasi JTI lintas worker, `/livez`, & `/readyz`, lalu matikan PID spesifik secara bersih.
  7. **Susun `ENTERPRISE_SCALING_GUIDE.md`:** Tulis dokumen handoff operasional & arsitektural definitif bagi Tim IT/Infra PLN dan AI Coding Agent mereka mengikuti seluruh 6 seksi Bagian 5 & 6 di bawah berdasarkan kondisi kode final pasca Wave 1–8.
- **Edge Cases & Invariants:**
  - Server uji multi-worker & Playwright wajib dijalankan pada DB SQLite sementara di port akun (mis. `8605`) dan dimatikan dengan `kill <PID>` spesifik pasca-uji (dilarang `pkill`/`killall`).
  - `test_day1..3` tetap bisa dieksekusi langsung via `python tests/test_day1_auth_rbac.py` maupun `pytest`.
- **Definition of Done (DoD):**
  - `.venv/bin/python run_all_tests.py` lulus 100% & `.venv/bin/python -m pytest` mendeteksi + meluluskan seluruh test (termasuk `test_day1..3` & `test_finalization_security_enterprise.py`).
  - `git status --short` sebelum vs sesudah menjalankan penuh `run_all_tests.py` + `pytest` **identik 100%** (0 artefak baru di workspace).
  - `node --test tests/frontend/*.test.mjs` (`11/11 PASS`), `smoke_playwright.py` lulus 4 rute, multi-worker smoke (`--workers 2`) lulus, `impeccable detect --no-advisory` = `0`, zero-gradient `rg` = `0`.
  - `ENTERPRISE_SCALING_GUIDE.md` selesai memuat seluruh 6 bagian + seluruh 4 item `[DEFERRED: UPGRADE-AT-PLN]`.

---

## 5. Checklist Referensi `ENTERPRISE_SCALING_GUIDE.md` (Deliverable Wave 9)

Seluruh item murni **`[DEFERRED: UPGRADE-AT-PLN]`** tidak di-coding di Wave 1–8 dan **wajib** dituangkan lengkap dalam 6 bagian `ENTERPRISE_SCALING_GUIDE.md` pada Wave 9:

1. **Peta Topologi, Boundary & Dev Flags (`Architecture & Boundary Map`):**
   - Peta 20 router FastAPI, 2 skema DB (`public` & `reservasi`), daftar flag wajib mati di produksi (`ENABLE_DB_VIEWER=0`, `ALLOW_PUBLIC_REGISTRATION=0`, `ALLOW_SQLITE_DEV=0`, `AUTO_MIGRATE_ON_STARTUP=0`), dan catatan CSP `'unsafe-eval'` terbatas khusus rute Vue 2 legacy.
2. **Matriks Lengkap 12-Factor Env & Secrets (`config/settings.py`):**
   - Tabel master tunggal seluruh env var per `APP_ENV` (`development|test|staging|production`), klasifikasi K8s ConfigMap vs Secret / HashiCorp Vault / Azure Key Vault, serta panduan rotasi akun migrasi Neon (`F-39`).
3. **Registri 6 Adapter Seam & Panduan Aktivasi di PLN:**
   - `StateBackend` (`services/state_backend.py`) → Managed Redis HA (`REDIS_URL`, tanpa silent fallback ke DB, `ENT-02`, `ENT-12`, `ENT-28`).
   - `RealtimeBroker` (`services/reservasi/realtime.py`) → `RedisPubSubBroker` fan-out WebSocket lintas pod (`ENT-01`).
   - `DocumentStorageAdapter` (`services/storage_backend.py`) → `STORAGE_BACKEND=s3|local_fs` (MinIO/S3/Azure Blob/NAS) + skrip backfill satu arah BYTEA → Object Storage berverifikasi SHA-256 & presigned URL (`ENT-03`, `ENT-04`).
   - `TaskQueueAdapter` (`services/task_queue_backend.py`) → deployment pod worker terpisah (`TASK_QUEUE_BACKEND=rq`/Celery/ARQ) + K8s `CronJob` (`concurrencyPolicy: Forbid`, `ENT-05`, `ENT-13`, `ENT-27`).
   - `EmailTransportAdapter` (`services/email_service.py`) → aktivasi `MSGraphEmailTransport` Exchange Online / Corporate SMTP Relay ber-retry & DLQ (`ENT-14`).
   - `FtpCatalogRepository` (`services/ftp_catalog_service.py`) → migrasi indeks 82.989 baris ke PostgreSQL `pg_trgm` GIN atau OpenSearch terjadwal dari NAS/S3 (`ENT-29`).
4. **Playbook 4 Item `[DEFERRED: UPGRADE-AT-PLN]`:**
   - **`ENT-08` (Corporate SSO / IAM PLN):** Implementasi `AuthProvider` (`OIDCAuthProvider` Microsoft Entra ID/PLN IAM/Keycloak atau `LDAPAuthProvider` Active Directory + MFA), migrasi `users.password_hash` nullable + kolom `auth_provider`/`external_subject`/`token_version`, dan pemetaan grup AD via `SSO_GROUP_ROLE_MAP` (`ENT-25`).
   - **`ENT-09` (Ekspansi Multi-Unit / Multi-Tenant):** Tabel `master_unit`, FK `id_unit`/`tenant_id` lintas tabel inti, refactor PK `kpi_snapshot(id_unit, bulan)`, isolasi `reservasi.settings`/`room`/`agenda`, kebijakan PostgreSQL Row-Level Security (RLS), dan branding/penandatangan per unit.
   - **`ENT-17` (Managed DB HA, Read-Replica, PgBouncer & Partitioning):** Provisioning Managed PostgreSQL 16 Multi-AZ (atau driver `pyodbc` jika wajib MSSQL, `ENT-15`), `READ_DATABASE_URL` + dependency `get_read_db()`, PgBouncer transaction-mode (`DB_POOL_CLASS=null`, `DB_STATEMENT_TIMEOUT_MS`), migrasi `VARCHAR` tanggal → `DATE`/`TIMESTAMPTZ` pada jendela maintenance (`ENT-26`), dan declarative partitioning/archiving tahunan (`riwayat_sertifikasi`, `log_notifikasi_email`, `audit_log`, `agenda`, `presensi_peserta`).
   - **`ENT-31` (Disaster Recovery, PITR & Drill Restore Terotomasi):** Managed PostgreSQL Automated Snapshot + cross-region PITR, script & jadwal drill restore `pg_dump` terotomasi validasi RPO/RTO, serta penegasan batas arsip JSON in-app vs DR resmi.
5. **Runbook Cutover Bertahap 5 Fase di Infrastruktur PLN (`Ordered Migration Runbook`):**
   - **Fase 1 (Database & Pooler):** Provision Managed PostgreSQL 16 + PgBouncer, jalankan `alembic upgrade head` memakai akun DDL terpisah, aktifkan Read-Replica (`READ_DATABASE_URL`), & uji drill restore `pg_dump`.
   - **Fase 2 (Stateless Multi-Pod & Proxy):** Aktifkan Managed Redis (`REDIS_URL`), deploy multi-worker non-root container di balik Ingress (`--proxy-headers`, `PUBLIC_BASE_URL`, `APP_ROOT_PATH`), verifikasi `/livez`, `/readyz` 503, WebSocket lintas pod, & IP rate-limit asli.
   - **Fase 3 (Object Storage & Backfill Biner):** Aktifkan `STORAGE_BACKEND=s3|local_fs`, jalankan skrip backfill satu arah (`dokumen.isi`, `presensi_media.isi`, `slideshow_media.isi`, `template_sertifikat_eksternal.isi_bytes`) berverifikasi SHA-256, lalu aktifkan presigned download.
   - **Fase 4 (Async Worker, Cron & Corporate Mail):** Deploy pod worker terpisah (`TASK_QUEUE_BACKEND=rq`) + K8s `CronJob` (`concurrencyPolicy: Forbid`), hubungkan `MSGraphEmailTransport` / Corporate SMTP Relay, verifikasi `uq_email_periode` & DLQ.
   - **Fase 5 (Corporate SSO, SIEM & Modernisasi UI):** Aktifkan `AuthProvider` Entra ID/LDAP + mapping grup AD, hubungkan JSON log/metrics ke ELK/Prometheus/Sentry/SIEM (WORM audit `ENT-11`/`ENT-20`), & jadwalkan migrasi bertahap Vue 2 monolith (`/` & `/dashboard`) ke Vite SPA agar menghapus `'unsafe-eval'` sepenuhnya (`ENT-24`).
6. **Guardrail Perubahan untuk Engineer & AI Coding Agent PLN (`Hard Invariants & Release Verification`):**
   - **Invarian Skema & Statelessness:** Dilarang menambah DDL/tabel runtime (wajib Alembic `upgrade()`/`downgrade()`); dilarang state sesi/cache/file sementara di memori atau disk lokal pod.
   - **Invarian Storage, Queue & Kepatuhan:** Seluruh biner melewati `DocumentStorageAdapter`; seluruh proses >2 detik melewati `TaskQueueAdapter`; dilarang hard-delete entitas kepatuhan (`pegawai`, `sertifikasi`, `riwayat_sertifikasi`, `pelatihan`, `users`); seluruh secret terenkripsi Fernet & teredaksi di ekspor/log; seluruh mutasi memanggil `record_audit(..., request=request)`.
   - **Protokol Verifikasi Rilis:** Lulus CI dual-DB (`.github/workflows/ci.yml`), uji multi-worker (`uvicorn --workers 4` + Redis), uji `/readyz` HTTP 503 saat DB down, uji subpath `/tdc/` + intranet offline, serta drill restore `pg_dump` berkala.

---

## 6. Kontrak Referensi Cepat: Env `config/settings.py` & Registri 6 Seam

### A. Kontrak Variabel Lingkungan Kunci (SSOT untuk Wave 1, 3, 4, 7, 8, & 9)

| Kelompok | Variabel Lingkungan | Default Dev / Test | Wajib / Kebijakan `staging` & `production` |
|---|---|---|---|
| **Core & Env** | `APP_ENV`, `APP_ROOT_PATH`, `PUBLIC_BASE_URL` | `development`, `""`, `http://127.0.0.1:8000` | `staging`/`production`; `PUBLIC_BASE_URL` HTTPS wajib |
| **Secrets** | `JWT_SECRET_KEY`, `APP_ENCRYPTION_KEY`, `CRON_SECRET` | Ephemeral / test-only | **Fail-fast saat startup** (`JWT_SECRET_KEY >= 32` char) |
| **Auth & Policy** | `JWT_EXPIRE_HOURS`, `ALLOW_PUBLIC_REGISTRATION`, `SSO_GROUP_ROLE_MAP` | `8`, `0` (`1` opt dev), `{}` | `ALLOW_PUBLIC_REGISTRATION=0` (terkunci) |
| **Security Gates** | `ENABLE_DB_VIEWER`, `ALLOW_PUBLIC_ACCOUNT_DIRECTORY`, `ALLOWED_ORIGINS` | `0`, `0`, localhost | Kedua flag wajib `0`; allowlist origin eksplisit |
| **Proxy** | `TRUST_PROXY_HEADERS`, `FORWARDED_ALLOW_IPS` | `0`, `127.0.0.1` | `1` di balik LB + CIDR proxy tepercaya |
| **Database** | `DATABASE_URL`, `AUTO_MIGRATE_ON_STARTUP`, `ALLOW_SQLITE_DEV` | SQLite temp, `1`, `1` | PostgreSQL wajib; `AUTO_MIGRATE_ON_STARTUP=0`; `ALLOW_SQLITE_DEV=0` |
| **Pool & PDF** | `DB_POOL_SIZE`, `DB_MAX_OVERFLOW`, `PDF_TARGET_BYTES` | `5`, `8`, `512000` | Disesuaikan worker/PgBouncer (`PDF_TARGET_BYTES=512000`) |
| **Adapters** | `REDIS_URL`, `STORAGE_BACKEND`, `TASK_QUEUE_BACKEND`, `EMAIL_TRANSPORT_MODE` | `""`, `database`, `inline`, `smtp` | Diset ke `redis`, `s3`/`local_fs`, `rq`, `ms_graph`/`smtp` di PLN |
| **Catalog & Obs** | `FTP_CATALOG_PATH`, `SENTRY_DSN`, `ENABLE_PROMETHEUS_METRICS` | Fixture / lokal, `""`, `0` | Path volume/repositori, DSN & metrics aktif di PLN |
| **Branding** | `CORP_SIGNER_NAME`, `CORP_SIGNER_TITLE`, `CORP_CITY`, `CORP_EMAIL_DOMAIN` | Default TDC Surabaya | Dikonfigurasi via env / `reservasi.settings` tanpa hardcode |

### B. Registri 6 Adapter Seam Pre-Handover (Status Target Akhir Wave 9)

| Seam / Interface | Lokasi File | Mode Default (Free / Vercel) | Target Enterprise PLN | Wave Pengkabelan |
|---|---|---|---|---|
| `StateBackend` | `services/state_backend.py` | PostgreSQL `sys_*` (atomic `ON CONFLICT`) | Managed Redis HA (Lua atomic) | Wave 2 |
| `RealtimeBroker` | `services/reservasi/realtime.py` | `InMemoryBroker` | `RedisPubSubBroker` lintas pod | Wave 2 |
| `DocumentStorageAdapter` | `services/storage_backend.py` | DB BYTEA (fallback legacy aman) | S3 / MinIO / Azure Blob / NAS + Presigned | Wave 3 + 4 |
| `TaskQueueAdapter` | `services/task_queue_backend.py` | Inline worker + status `StateBackend` | RQ / Celery / ARQ Worker + K8s CronJob | Wave 4 + 5 |
| `EmailTransportAdapter` | `services/email_service.py` | SMTP / Google OAuth 2.0 | MS Graph API / Corporate Relay + DLQ | Wave 4 |
| `FtpCatalogRepository` | `services/ftp_catalog_service.py` | Inverted Index in-process (`FTP_CATALOG_PATH`) | PostgreSQL `pg_trgm` GIN / OpenSearch | Wave 5 |
