# Roadmap Arsitektur Enterprise & Kesiapan Infrastruktur — Portal Terpadu Divisi TDC

> Dokumen ini mencatat arsitektur **Free-Tier Hardened (Rp 0 biaya eksternal aktif)** yang sudah diterapkan hari ini beserta **jalur upgrade drop-in ke skala Enterprise BUMN (ribuan–ratusan ribu dokumen PDF, beban konkuren tinggi, kepatuhan keamanan ketat)** tanpa perlu menulis ulang logika bisnis inti.

---

## 1. Status Saat Ini vs Target Enterprise (Arsitektur Modular Plug-and-Play)

| Domain Sistem | Implementasi Aktif Saat Ini (Rp 0 / Free-Tier) | Batas Fisik Free-Tier | Adapter Drop-In Enterprise (Siap Pakai) | Aktivasi Upgrade |
| :--- | :--- | :--- | :--- | :--- |
| **Session Auth & CSRF** | Cookie `HttpOnly` (`SameSite=Lax`, `Secure` via HTTPS) + Double-Submit CSRF (`pln_csrf_token` + `X-CSRF-Token` + Origin guard) + 0 JWT di `localStorage`. `set_cookie=True` eksplisit pada browser UI & `/auth/login`, stateless Bearer pada REST API. | Single secret signing key (`HS256`), SSO lokal DB | Integrasi Corporate IdP **OIDC / SAML 2.0 (PLN IAM / Azure AD)** + **MFA** wajib untuk role Admin & Staff | Plug-in router OIDC di `controllers/auth_controller.py` |
| **Revoked JWT, HitL & Rate Limiting** | [`services/state_backend.py`](file:///home/dapp/Projects/Program_1_Terpadu/services/state_backend.py) (`DatabaseStateBackend` -> tabel PostgreSQL `sys_security_state` & `sys_rate_limit` di [`models/security_state.py`](file:///home/dapp/Projects/Program_1_Terpadu/models/security_state.py) + L1 memory cache + `with_for_update()`) | Kecepatan transaksi Neon Free (~15-40 ms/ops saat cold, koneksi DB terpakai oleh counter) | **`RedisStateBackend`** (`INCR`/`EXPIRE`/`GETDEL` atomic pipeline < 1 ms, nol beban ke PostgreSQL) | Install paket `redis`, set env **`REDIS_URL=rediss://...`** |
| **Penyimpanan Dokumen PDF** | [`services/storage_backend.py`](file:///home/dapp/Projects/Program_1_Terpadu/services/storage_backend.py) (`DatabaseByteaStorageAdapter` -> kolom `dokumen.isi`, kompresi ketat <= 250 KB/berkas) | Kuota Neon Free ~512 MB; ribuan PDF di `BYTEA` akan memperbesar backup DB & menyita shared buffers PostgreSQL | **`LocalFilesystemStorageAdapter`** (Synology NAS SHA-256 sharded + anti-traversal) atau **`S3CompatibleStorageAdapter`** (AWS S3 / Cloudflare R2 / MinIO + Presigned URL + SSE AES-256) | Set **`STORAGE_BACKEND=s3`** (`S3_BUCKET`, `S3_ENDPOINT_URL`, `S3_REGION`) atau **`STORAGE_BACKEND=local_fs`** (`STORAGE_NAS_DIR=/mnt/synology_tdc`) |
| **Background Queue & Bulk Job** | [`services/task_queue_backend.py`](file:///home/dapp/Projects/Program_1_Terpadu/services/task_queue_backend.py) (`InlineBackgroundTaskAdapter` via `FastAPI BackgroundTasks`) | Eksekusi di proses web Uvicorn/Vercel; di serverless Vercel tugas panjang bisa terpotong timeout | **`RedisWorkerQueueAdapter`** (Redis RQ / ARQ / Celery worker container terpisah + retry & Dead-Letter Queue) | Set **`TASK_QUEUE_BACKEND=rq`** + **`REDIS_URL=rediss://...`** dan jalankan proses worker |
| **Ketahanan Provider AI & Privasi** | Adaptive prompt pruning, TTL read cache, rate limit DB, **`CircuitBreaker`** (threshold 5 error -> cooldown 30s -> `HTTP 503`), SSRF DNS validator | Free-Tier Gemini BYOK dibatasi RPM/RPD Google & zero SLA enterprise | **Google Cloud Vertex AI Enterprise** / **Private Internal LLM** dengan VPC peering, SLA korporat, dan Paid Tier RPM tinggi | Ubah env/provider adapter tanpa menyentuh `ai_tools_registry.py` |
| **Konkurensi Reservasi Ruangan** | PostgreSQL row-level locking (`Room.with_for_update()`) tepat sebelum `check_room_conflict()` di `agenda_controller.py`, `bridge_service.py`, dan `ai_tools_registry.py` | Aman di single primary DB; transaksi panjang mengantre di koneksi pool Free (5 conn) | **PostgreSQL Exclusion Constraint (`btree_gist`)** + **PgBouncer** transaction pooling + Read Replica untuk reporting | Jalankan SQL migrasi `btree_gist` (Bagian 4) + aktifkan PgBouncer URL di `DATABASE_URL` |
| **Kriptografi & Backup Secret** | [`services/crypto_service.py`](file:///home/dapp/Projects/Program_1_Terpadu/services/crypto_service.py) (HKDF-SHA256 + Fernet `enc:v1:` untuk `smtp_password` & `ai_*_api_key`), redaksi penuh di ekspor/backup JSON & `.json.gz` | Master key berasal dari env `APP_ENCRYPTION_KEY` / `JWT_SECRET_KEY` (tidak ada auto key rotation) | **Cloud KMS / HashiCorp Vault HSM** envelope encryption + **Automated PITR Encrypted S3 Backup** + env `BACKUP_ENCRYPTION_ENABLED=1` | Ganti `_derive_master_material()` ke SDK Vault/KMS (1 fungsi) |

---

## 2. Daftar Lapisan Pertahanan Cyber Security yang Sudah Diterapkan (Free-Tier Hardened)

1. **Perlindungan Autentikasi & Sesi Browser:**
   - JWT sesi portal browser berpindah ke cookie **`HttpOnly=True`**, `SameSite=Lax`, dan `Secure=True` (saat HTTPS), serta menghapus total penyimpanan JWT di `localStorage`/`sessionStorage`.
   - Kunci API BYOK TDC Copilot dipindahkan dari `localStorage` ke **`sessionStorage`** (otomatis terhapus saat tab ditutup atau logout).
   - **Double-Submit CSRF Guard** (`pln_csrf_token` + header `X-CSRF-Token` dibanding konstan dengan `hmac.compare_digest` + verifikasi header `Origin`) aktif di seluruh mutasi berbasis cookie.
   - **Revokasi JTI Real-Time pada Logout:** Token JWT membawa klaim unik `jti` ([`services/auth_service.py`](file:///home/dapp/Projects/Program_1_Terpadu/services/auth_service.py)) yang langsung dicabut di `sys_security_state` ketika `/api/auth/logout` atau `/auth/logout` dipanggil.
   - **Timing Attack Defense & Password Hygiene:** Pengecekan bcrypt dummy (`verify_dummy_password`) dijalankan saat NID tidak ditemukan agar waktu respons login seragam; panjang password minimal 8 karakter + daftar hitam password lemah umum diberlakukan pada registrasi mandiri & ganti password; akun default terblokir keras pada `APP_ENV=production` / `VERCEL_ENV=production`.
2. **Enkripsi At-Rest & Keamanan Backup:**
   - Seluruh kredensial integrasi (`smtp_password`, `ai_api_key`, `ai_omniroute_api_key`, `ai_gemini_api_key`) dienkripsi otomatis memakai **Fernet AES-128-CBC + HMAC-SHA256** (`enc:v1:`) dengan kunci derivasi **HKDF-SHA256** saat disimpan melalui control panel maupun migrasi otomatis idempoten di [`config/database.py`](file:///home/dapp/Projects/Program_1_Terpadu/config/database.py).
   - [`controllers/reservasi/backup_controller.py`](file:///home/dapp/Projects/Program_1_Terpadu/controllers/reservasi/backup_controller.py) dan [`services/backup_monitoring_service.py`](file:///home/dapp/Projects/Program_1_Terpadu/services/backup_monitoring_service.py) mengosongkan (`""` / redacted) seluruh kolom password dan kunci AI sebelum data diekspor atau diunduh.
3. **Hardening HTTP Header, CORS, & Error Handling:**
   - Middleware [`security_headers`](file:///home/dapp/Projects/Program_1_Terpadu/main.py) memasang **`Content-Security-Policy` (CSP)** ketat per-portal (memisahkan portal verifikasi/monitoring yang bebas `'unsafe-eval'` dari portal Vue 2), `Cross-Origin-Opener-Policy: same-origin`, `Cross-Origin-Resource-Policy: same-origin`, `X-Permitted-Cross-Domain-Policies: none`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: SAMEORIGIN`, serta `Strict-Transport-Security` saat HTTPS.
   - `CORSMiddleware` tidak lagi memakai wildcard `allow_origins=["*"]`, melainkan whitelist terstruktur dari `ALLOWED_ORIGINS` / `PUBLIC_BASE_URL` / `VERCEL_URL`.
   - Global exception handler mengembalikan `error_id` buram pada mode produksi sehingga jejak stack atau struktur SQL internal tidak pernah bocor ke klien.
4. **Anti-Spoofing, Anti-SSRF, WebSocket Tiering & Privasi PII:**
   - `_client_ip()` ([`services/audit_service.py`](file:///home/dapp/Projects/Program_1_Terpadu/services/audit_service.py)) hanya memercayai `X-Forwarded-For` / `X-Real-IP` ketika berjalan di Vercel atau `TRUST_PROXY_HEADERS=1`, mencegah bypass rate limit melalui header palsu di jaringan internal.
   - `_validate_omniroute_base_url()` ([`services/ai_copilot_service.py`](file:///home/dapp/Projects/Program_1_Terpadu/services/ai_copilot_service.py)) melakukan resolusi DNS (`socket.getaddrinfo`) serta memblokir akses ke metadata cloud (`169.254.169.254`, `metadata.google.internal`), jaringan privat RFC1918 di luar `OMNIROUTE_ALLOWED_HOSTS`, dan port infrastruktur sensitif (`5432`, `6379`, `3306`, `22`, `25`, `445`, `27017`). Pengguna non-Admin dilarang mengganti URL tujuan AI ke host/port lain.
   - Endpoint publik `/api/agenda/track` memakai penyamaran PII (`mask_name_partial`, `mask_email`, `mask_phone`, `mask_nid`) bagi tamu anonim + rate limit 30 req/menit, sementara `/api/home/agenda/save` memisahkan kepemilikan tamu (`user_id = 0`, bukan ID `1` milik Admin) dan membatasi pengajuan anonim (`10 req / 300s`).
   - Endpoint WebSocket `/ws` ([`services/reservasi/realtime.py`](file:///home/dapp/Projects/Program_1_Terpadu/services/reservasi/realtime.py)) memvalidasi cookie JWT & pencabutan JTI saat handshake, membatasi maks. 15 koneksi/IP, menyaring event sensitif (`backup_updated`, `settings_updated`, `users_updated`, `audit_updated`, `email_sent`) khusus role terotorisasi, dan hanya mengirim sinyal penyegaran minimal (`{"refresh": true}`) ke koneksi publik.
   - Endpoint `/api/auth/registered-accounts` dan halaman GUI `/db-viewer` dikunci otomatis di lingkungan produksi (`403` non-admin / `404` tanpa `ENABLE_DB_VIEWER=1`).

---

## 3. Langkah Praktis Migrasi Saat Dana & Infrastruktur Enterprise Tersedia

### Tahap A — Infrastruktur Shared Cache, Rate Limit & Worker (Estimasi Waktu Implementasi: ~30 Menit)
1. Siapkan instance **Managed Redis** (Upstash Redis TLS, Redis Enterprise, atau Valkey on-premise PLN).
2. Tambahkan package `redis` dan `rq` ke `requirements.txt`.
3. Set environment variable:
   ```env
   REDIS_URL=rediss://:PASSWORD@redis-internal.pln-nps.co.id:6379/0
   TASK_QUEUE_BACKEND=rq
   APP_ENCRYPTION_KEY=<64-char-random-secret-dari-Vault-KMS>
   TRUST_PROXY_HEADERS=1
   ALLOWED_ORIGINS=https://tdc.plnnusantarapower.co.id
   ```
4. Jalankan worker daemon terpisah berdampingan dengan web server:
   `rq worker tdc_default --url $REDIS_URL`

### Tahap B — Migrasi Penyimpanan Ribuan–Ratusan Ribu PDF ke NAS / S3 Object Storage (Estimasi: ~2–4 Jam + Skrip Backfill)
1. Siapkan bucket **S3 / MinIO on-premise / Cloudflare R2** (atau mount folder **Synology NAS** Divisi TDC di server Linux).
2. Jika memakai S3/MinIO/R2, tambahkan `boto3` ke `requirements.txt` dan set:
   ```env
   STORAGE_BACKEND=s3
   S3_BUCKET=pln-nps-tdc-dokumen-prod
   S3_ENDPOINT_URL=https://minio-internal.pln-nps.co.id
   S3_REGION=ap-southeast-1
   ```
   *(Atau `STORAGE_BACKEND=local_fs` + `STORAGE_NAS_DIR=/mnt/synology_tdc/sertifikat` untuk NAS).*
3. Tambahkan kolom nullable `storage_key VARCHAR(255)` pada tabel `dokumen` & `dokumen_sertifikat_eksternal`, lalu perbarui [`services/dokumen_service.py`](file:///home/dapp/Projects/Program_1_Terpadu/services/dokumen_service.py) untuk membaca/menulis lewat `get_storage_backend().put_bytes()` / `get_presigned_url()` sebelum membersihkan kolom `isi` BYTEA secara bertahap lewat skrip migrasi aman.

### Tahap C — Database Hardening Skala Tinggi & Anti-Double Booking Fisik (~15 Menit SQL Migration)
1. Aktifkan PgBouncer transaction pool dan tingkatkan `DB_POOL_SIZE` & `DB_MAX_OVERFLOW`.
2. Jalankan migrasi SQL PostgreSQL berikut untuk memaksa aturan larangan bentrok ruangan langsung di level database engine:
   ```sql
   CREATE EXTENSION IF NOT EXISTS btree_gist;

   ALTER TABLE reservasi.agenda
   ADD CONSTRAINT no_overlapping_room_bookings
   EXCLUDE USING gist (
       agenda_tempat WITH =,
       tsrange(
           (tgl_agenda::text || ' ' || COALESCE(waktu, '08:00'))::timestamp,
           (COALESCE(tgl_selesai, tgl_agenda)::text || ' ' || COALESCE(waktu_selesai, '17:00'))::timestamp
       ) WITH &&
   )
   WHERE (jenis_agenda IN (0, 1));
   ```
3. Pasang **Cloudflare WAF / Nginx Reverse Proxy TLS 1.3** di depan aplikasi dengan Rate Limiting L7 dan Geo/IP filtering internal PLN untuk menghentikan serangan DDoS sebelum menyentuh FastAPI worker.
4. Aktifkan **`BACKUP_ENCRYPTION_ENABLED=1`** dan tambahkan scanner malware **`ClamAV`** (ICAP/clamd) pada route unggah berkas PDF & Excel.
