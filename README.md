# Portal Terpadu Monitoring Sertifikasi & Reservasi TDC — PT PLN Nusantara Power Services

> **PANDUAN SERAH TERIMA & UJI DATA ENTERPRISE IT PLN:** Baca [`HANDOFF.md`](./HANDOFF.md) untuk checklist handover, deployment cepat, dan panduan migrasi/uji coba data asli PLN.  
> **WAJIB BAGI KONTRIBUTOR & AI AGENT:** Baca [`AGENTS.md`](./AGENTS.md) sebelum mengubah kode atau menambah fitur. Dokumen tersebut mengunci arsitektur, keamanan, integritas database, dan gerbang verifikasi hasil finalisasi **Wave 1–12** (`Alembic 0005_wave11_presensi_sertifikat_analytics`).

---

## Ringkasan Arsitektur (Post-Wave 12 Enterprise Hardened)

| Komponen | Lokasi | Deskripsi |
| :--- | :--- | :--- |
| **App Entrypoint** | [`main.py`](./main.py) | FastAPI ASGI (`lifespan`), 20 router, `/livez`, `/readyz`, `/api/health`, `/ws`, subpath `APP_ROOT_PATH`, alias `/api/v1/`, CSP & security headers. |
| **Konfigurasi 12-Factor** | [`config/`](./config/) | `settings.py` (SSOT + fail-fast strict env), `database.py` (PG 16 & SQLite parity), `observability.py` (JSON stdout logs, `X-Request-ID`, Sentry/Prometheus hooks). |
| **Controllers & Services** | [`controllers/`](./controllers/), [`services/`](./services/) | Thin controllers + fail-closed RBAC (`rbac_middleware.py`), Fernet encryption (`crypto_service.py`), audit atomik (`audit_service.py`), upload/export guards, **Controlled DB Restore 8-lapis** (`restore_service.py` + `scripts/restore_snapshot.py`), **Presensi PDF Daftar Hadir** (`presensi_pdf_service.py`), **Studio Sertifikat 15 Layer + TTD HD `<= 45 KB`**, **Global Admin AI Key** (`BYOK → DB Fernet → Env`), serta **6 Pluggable Enterprise Seams**. |
| **Database & Migrasi** | [`models/`](./models/), [`migrations/`](./migrations/), [`database_schema.sql`](./database_schema.sql) | 28 tabel ORM aktif across `public` (18) + `reservasi` (10), dikelola penuh via Alembic (`0001`–`0005_wave11_presensi_sertifikat_analytics`), zero runtime DDL, compliance soft-delete (`deleted_at`). |
| **Frontend Air-Gap** | [`views/`](./views/), [`public/`](./public/), [`frontend_tdc_public/`](./frontend_tdc_public/) | 35 ES Modules di `/monitoring` (+ Studio 15 Layer), `/verify/cert/{token}` (1-kolom fokus privasi), & `/presensi/{token}` (kamera selfie + Signature Pad) dengan CSP `script-src 'self'`; `/` (`@container hm-finder` 9 viewport) & `/dashboard` (Control Room analitik 7 hari + Mode Layar TV Jadwal Lobi Smooth Scroll) dengan `DOMPurify` lokal & 0 CDN eksternal. |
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
# Full stage suite (38 stage) & pytest regression (268 passed)
.venv/bin/python run_all_tests.py
.venv/bin/python -m pytest -q tests/

# Frontend unit tests (4 file / 15 tests) & Playwright E2E (5 rute aktif / 171 cek)
node --test tests/frontend/*.test.mjs
.venv/bin/python tests/e2e/smoke_playwright.py

# Verifikasi kesiapan skema database aktif
.venv/bin/python verify_database.py
```

---

## Dokumen Referensi Utama

- [`HANDOFF.md`](./HANDOFF.md) — **Panduan Serah Terima & Uji Coba Data Enterprise Asli PLN** (checklist aset, rotasi rahasia, panduan migrasi SDM Ellipse/MSO765/Excel/PDF/FTP, & skenario uji penerimaan Tim IT).
- [`AGENTS.md`](./AGENTS.md) — **Aturan Mutlak** (file terkunci, invarian keamanan/database/stateless, & gerbang verifikasi) — juga disinkronkan ke [`CLAUDE.md`](./CLAUDE.md), [`GEMINI.md`](./GEMINI.md), [`.cursorrules`](./.cursorrules), [`.github/copilot-instructions.md`](./.github/copilot-instructions.md), dan [`.agents/rules/AGENTS.md`](./.agents/rules/AGENTS.md).
- [`ENTERPRISE_SCALING_GUIDE.md`](./ENTERPRISE_SCALING_GUIDE.md) — Peta topologi, matriks env, kontrak 6 adapter seam, playbook upgrade PLN, & runbook cutover 5 fase.
- [`PRODUCT.md`](./PRODUCT.md) & [`DESIGN.md`](./DESIGN.md) — Konteks produk & standar desain UI.
- [`progress.md`](./progress.md) — Log progres & bukti verifikasi Wave 1–12.
