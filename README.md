# Portal Terpadu Monitoring Sertifikasi & Reservasi TDC — PT PLN Nusantara Power Services

> **PANDUAN SERAH TERIMA & UJI DATA ENTERPRISE IT PLN:** Baca [`HANDOFF.md`](./HANDOFF.md) untuk checklist handover, deployment, dan panduan migrasi/uji data PLN.
> **NAVIGASI KODE CEPAT:** Buka [`CODEBASE_NAVIGATOR.md`](./CODEBASE_NAVIGATOR.md) untuk indeks *"Ingin Mengubah / Mengecek Apa? Buka File & Simbol Ini"*.
> **ATURAN ARSITEKTUR & KEAMANAN:** Baca [`AGENTS.md`](./AGENTS.md) sebelum memodifikasi kode. Dokumen tersebut mengunci arsitektur, keamanan, integritas database, dan gerbang verifikasi hasil finalisasi **Wave 1–12** (`Alembic 0005_wave11_presensi_sertifikat`).

---

## Peta Kategori Fungsional (Navigasi GitHub)

| Kategori Fungsional | Lokasi Utama | Cakupan & Titik Masuk |
| :--- | :--- | :--- |
| **1. Frontend Monitoring (`/monitoring`, `/verify/cert/{token}`)** | [`views/index.html`](./views/index.html), [`views/verify_certificate.html`](./views/verify_certificate.html), [`public/README.md`](./public/README.md), [`views/README.md`](./views/README.md) | Konsol Monitoring Sertifikasi (35 ES Modules CSP `script-src 'self'`), Studio Tata Letak Sertifikat 15 Layer, serta halaman verifikasi QR sertifikat 1-kolom fokus privasi. |
| **2. Frontend Reservasi, Dashboard & Presensi (`/`, `/dashboard`, `/presensi/{token}`)** | [`views/reservasi/index.html`](./views/reservasi/index.html), [`views/reservasi/dashboard.html`](./views/reservasi/dashboard.html), [`views/reservasi/presensi.html`](./views/reservasi/presensi.html), [`frontend_tdc_public/README.md`](./frontend_tdc_public/README.md) | Portal publik reservasi ruangan (`@container hm-finder` + `DOMPurify` lokal), Control Room analitik 7 hari + Mode Layar TV (`?view=tv_signage`), dan form presensi mobile (kamera selfie + Signature Pad). |
| **3. Backend Core, Adapters & Security** | [`main.py`](./main.py), [`config/README.md`](./config/README.md), [`controllers/README.md`](./controllers/README.md), [`services/README.md`](./services/README.md), [`AGENTS.md`](./AGENTS.md), [`ENTERPRISE_SCALING_GUIDE.md`](./ENTERPRISE_SCALING_GUIDE.md) | Entrypoint ASGI (`lifespan`, subpath `APP_ROOT_PATH`, `/api/v1/`, `/livez`, `/readyz`, `/ws`), fail-closed RBAC, CSRF + JWT JTI revocation, Fernet at-rest encryption, audit atomik, Controlled DB Restore 8-lapis, upload/export security, serta 6 pluggable adapter seams. |
| **4. AI Copilot (TDC Assistant & 20 Tools RBAC 4-Tier)** | [`controllers/ai_copilot_controller.py`](./controllers/ai_copilot_controller.py), [`services/ai_copilot_service.py`](./services/ai_copilot_service.py), [`services/ai_tools_registry.py`](./services/ai_tools_registry.py), [`frontend_tdc_public/assets/js/tdc_copilot.js`](./frontend_tdc_public/assets/js/tdc_copilot.js), [`frontend_tdc_public/assets/css/tdc_copilot.css`](./frontend_tdc_public/assets/css/tdc_copilot.css) | Orkestrasi LLM multi-provider (Gemini / Omniroute, prioritas konfigurasi `BYOK -> Database Fernet -> Env`), 20 tool internal dengan gate RBAC 4-tier, HitL confirmation, serta widget asisten lintas portal. |
| **5. Database, ORM & Migrasi Alembic** | [`models/README.md`](./models/README.md), [`migrations/README.md`](./migrations/README.md), [`database_schema.sql`](./database_schema.sql), [`scripts/README.md`](./scripts/README.md), [`alembic.ini`](./alembic.ini) | 28 tabel ORM aktif across skema `public` (18 tabel) + `reservasi` (10 tabel), dikelola penuh via Alembic (`0001_baseline` s.d. `0005_wave11_presensi_sertifikat`), zero runtime DDL, compliance soft-delete (`deleted_at`), serta CLI migrasi/restore. |
| **6. Testing, E2E & Cybersecurity** | [`tests/README.md`](./tests/README.md), [`run_all_tests.py`](./run_all_tests.py), [`tests/e2e/smoke_playwright.py`](./tests/e2e/smoke_playwright.py), [`.github/workflows/ci.yml`](./.github/workflows/ci.yml) | Runner 38 stage terisolasi (`run_all_tests.py`), 268+ unit/integration test `pytest`, 15 unit test frontend Node (`.mjs`), 171 cek Playwright E2E pada 5 rute aktif, dan CI matrix SQLite + PostgreSQL 16. |
| **7. Konfigurasi `.env.example` & Deployment** | [`.env.example`](./.env.example), [`Dockerfile`](./Dockerfile), [`Procfile`](./Procfile), [`render.yaml`](./render.yaml), [`vercel.json`](./vercel.json), [`requirements.txt`](./requirements.txt), [`requirements-enterprise.txt`](./requirements-enterprise.txt) | Konfigurasi 12-Factor (`config/settings.py`), multi-stage non-root Docker (`uid 10001`), Vercel serverless + daily cron (`0 2 * * *` UTC), serta dependensi Python 3.12 yang dipin eksak. |

---

## Peta Direktori Repositori

| Direktori | Panduan Lokal | Ringkasan Isi |
| :--- | :--- | :--- |
| `config/` | [`config/README.md`](./config/README.md) | Pengaturan 12-Factor SSOT, engine database PG/SQLite, observability JSON + `X-Request-ID`, path, dan waktu WIB/UTC. |
| `controllers/` | [`controllers/README.md`](./controllers/README.md) | 11 controller Monitoring/Core + 8 controller Reservasi TDC (`controllers/reservasi/`). |
| `services/` | [`services/README.md`](./services/README.md) | Layanan keamanan, adapter enterprise, AI Copilot, backup/restore, domain sertifikasi, dan domain reservasi (`services/reservasi/`). |
| `models/` | [`models/README.md`](./models/README.md) | 12 modul SQLAlchemy ORM yang memetakan 28 tabel di skema `public` dan `reservasi`. |
| `migrations/` | [`migrations/README.md`](./migrations/README.md) | Lingkungan Alembic (`env.py`) dan rantai 5 revisi (`0001` s.d. `0005`). |
| `views/` | [`views/README.md`](./views/README.md) | 5 berkas HTML aktif (`monitoring`, `verify_certificate`, `reservasi/index`, `reservasi/dashboard`, `reservasi/presensi`). |
| `public/` | [`public/README.md`](./public/README.md) | Aset statis publik Monitoring (`css/`, `js/` ES Modules, `img/`) yang di-mount pada `/public`. |
| `frontend_tdc_public/` | [`frontend_tdc_public/README.md`](./frontend_tdc_public/README.md) | Aset Portal Reservasi/Copilot/Presensi (6 berkas tim vs 22 berkas vendor/SRI wajib skip + aset gambar/font). |
| `scripts/` | [`scripts/README.md`](./scripts/README.md) | Skrip CLI pemulihan snapshot DR, migrasi SQLite ke PostgreSQL, seeding demo, dan generator data/template. |
| `tests/` | [`tests/README.md`](./tests/README.md) | 46 berkas pengujian backend hermetic, security/wave suite, E2E Playwright, dan unit test frontend Node. |

---

## Menjalankan Secara Lokal

```bash
# 1. Buat & aktifkan virtualenv, lalu pasang dependensi
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# 2. Salin konfigurasi contoh (development memakai SQLite lokal + auto-migrate)
cp .env.example .env

# 3. Jalankan server lokal (dengan akun demo opsional di dev)
SEED_DEMO_DATA=1 uvicorn main:app --reload --port 8000
```

### Menjalankan via Docker & Restore Data Awal

```bash
# Build & jalankan container produksi/staging (non-root uid 10001)
docker build -t pln-tdc-portal .
docker run --env-file .env -p 8000:8000 pln-tdc-portal

# Cek health probes setelah container berjalan
curl -fsS http://127.0.0.1:8000/livez && curl -fsS http://127.0.0.1:8000/readyz

# Opsional: pratinjau (dry-run read-only) pemulihan snapshot awal ke DB kosong/staging
.venv/bin/python scripts/restore_snapshot.py --scope monitoring --file data/baseline_demo_snapshot.json.gz --dry-run
```

Variabel lingkungan lengkap terdokumentasi di [`.env.example`](./.env.example), [`HANDOFF.md`](./HANDOFF.md), dan [`ENTERPRISE_SCALING_GUIDE.md`](./ENTERPRISE_SCALING_GUIDE.md) §2.

---

## Verifikasi & Test Suite

Seluruh test berjalan **100% terisolasi (hermetic)** terhadap database sementara sehingga aman dijalankan kapan saja tanpa menyentuh database produksi di `.env`:

```bash
# Full stage suite (38 stage) & pytest regression
.venv/bin/python run_all_tests.py
.venv/bin/python -m pytest -q tests/

# Frontend unit tests (4 file / 15 tests) & Playwright E2E (5 rute aktif)
node --test tests/frontend/*.test.mjs
.venv/bin/python tests/e2e/smoke_playwright.py

# Verifikasi kesiapan skema database aktif
.venv/bin/python verify_database.py
```

---

## Dokumen Referensi Utama

- [`CODEBASE_NAVIGATOR.md`](./CODEBASE_NAVIGATOR.md) — Indeks cepat pencarian lokasi berkas & simbol berdasarkan kebutuhan perubahan atau audit.
- [`HANDOFF.md`](./HANDOFF.md) — Panduan serah terima & uji coba data enterprise PLN (checklist aset, rotasi rahasia, migrasi SDM Ellipse/MSO765/Excel/PDF/FTP, & skenario uji penerimaan Tim IT).
- [`AGENTS.md`](./AGENTS.md) — Aturan mutlak arsitektur, file terkunci, invarian keamanan/database/stateless, & gerbang verifikasi (disinkronkan ke [`CLAUDE.md`](./CLAUDE.md), [`GEMINI.md`](./GEMINI.md), [`.cursorrules`](./.cursorrules), [`.github/copilot-instructions.md`](./.github/copilot-instructions.md), dan [`.agents/rules/AGENTS.md`](./.agents/rules/AGENTS.md)).
- [`ENTERPRISE_SCALING_GUIDE.md`](./ENTERPRISE_SCALING_GUIDE.md) — Peta topologi, matriks env, kontrak 6 adapter seam, playbook upgrade PLN, & runbook cutover 5 fase.
- [`PRODUCT.md`](./PRODUCT.md) & [`DESIGN.md`](./DESIGN.md) — Konteks produk & standar desain antarmuka.
- [`progress.md`](./progress.md) — Log progres & bukti verifikasi per wave.
