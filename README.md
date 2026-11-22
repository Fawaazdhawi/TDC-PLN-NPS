# Portal Terpadu Monitoring Sertifikasi & Reservasi TDC — PT PLN Nusantara Power Services

> **WAJIB BAGI KONTRIBUTOR & AI AGENT:** Baca [`AGENTS.md`](./AGENTS.md) sebelum mengubah kode atau menambah fitur. Dokumen tersebut mengunci arsitektur, keamanan, integritas database, dan gerbang verifikasi hasil finalisasi **Wave 1–9**.

---

## Ringkasan Arsitektur (Post-Wave 9 Enterprise Hardened)

| Komponen | Lokasi | Deskripsi |
| :--- | :--- | :--- |
| **App Entrypoint** | [`main.py`](./main.py) | FastAPI ASGI (`lifespan`), 20 router, `/livez`, `/readyz`, `/api/health`, `/ws`, subpath `APP_ROOT_PATH`, alias `/api/v1/`, CSP & security headers. |
| **Konfigurasi 12-Factor** | [`config/`](./config/) | `settings.py` (SSOT + fail-fast strict env), `database.py` (PG 16 & SQLite parity), `observability.py` (JSON stdout logs, `X-Request-ID`, Sentry/Prometheus hooks). |
| **Controllers & Services** | [`controllers/`](./controllers/), [`services/`](./services/) | Thin controllers + fail-closed RBAC (`rbac_middleware.py`), Fernet encryption (`crypto_service.py`), audit atomik (`audit_service.py`), upload/export guards, serta 6 Pluggable Enterprise Seams. |
| **Database & Migrasi** | [`models/`](./models/), [`migrations/`](./migrations/), [`database_schema.sql`](./database_schema.sql) | 28 tabel ORM aktif across `public` (18) + `reservasi` (10), dikelola penuh via Alembic (`0001`–`0004_enterprise_consolidation`), zero runtime DDL, compliance soft-delete (`deleted_at`). |
| **Frontend Air-Gap** | [`views/`](./views/), [`public/`](./public/), [`frontend_tdc_public/`](./frontend_tdc_public/) | Monitoring (`/monitoring`), Verifikasi Sertifikat (`/verify/cert/{token}`), & Presensi QR (`/presensi/{token}`) via ES Modules (`script-src 'self'`), Portal & Control Room (`/` & `/dashboard`) dengan `DOMPurify` lokal & 0 CDN eksternal. |
| **Deploy & CI/CD** | [`Dockerfile`](./Dockerfile), [`vercel.json`](./vercel.json), [`.github/workflows/`](./.github/workflows/) | Multi-stage non-root Docker (`uid 10001`), Vercel serverless + daily cron (`0 2 * * *` UTC), CI matrix SQLite + PostgreSQL 16 + Alembic round-trip. |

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

Variabel lingkungan lengkap terdokumentasi di [`.env.example`](./.env.example) dan [`ENTERPRISE_SCALING_GUIDE.md`](./ENTERPRISE_SCALING_GUIDE.md) §2.

---

## Verifikasi & Test Suite

Seluruh test berjalan **100% terisolasi (hermetic)** terhadap database sementara sehingga aman dijalankan kapan saja tanpa menyentuh database produksi di `.env`:

```bash
# Full stage suite (30 stage) & pytest regression
.venv/bin/python run_all_tests.py
.venv/bin/python -m pytest -q tests/

# Frontend unit tests
node --test tests/frontend/*.test.mjs

# Verifikasi kesiapan skema database aktif
.venv/bin/python verify_database.py
```

---

## Dokumen Referensi Utama

- [`AGENTS.md`](./AGENTS.md) — **Aturan Mutlak** (file terkunci, invarian keamanan/database/stateless, & gerbang verifikasi) — juga disinkronkan ke [`CLAUDE.md`](./CLAUDE.md), [`GEMINI.md`](./GEMINI.md), [`.cursorrules`](./.cursorrules), [`.github/copilot-instructions.md`](./.github/copilot-instructions.md), dan [`.agents/rules/AGENTS.md`](./.agents/rules/AGENTS.md).
- [`ENTERPRISE_SCALING_GUIDE.md`](./ENTERPRISE_SCALING_GUIDE.md) — Peta topologi, matriks env, kontrak 6 adapter seam, playbook upgrade PLN, & runbook cutover 5 fase.
- [`PRODUCT.md`](./PRODUCT.md) & [`DESIGN.md`](./DESIGN.md) — Konteks produk & standar desain UI.
- [`progress.md`](./progress.md) — Log progres & bukti verifikasi Wave 1–9.
