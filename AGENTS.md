# AGENTS.md — IMMUTABLE ARCHITECTURE, SECURITY & DATABASE LOCK (NON-NEGOTIABLE)

> **STOP & READ THIS ENTIRE FILE BEFORE PLANNING OR EDITING ANY CODE.**
>
> Applies to **ALL developers and ALL AI coding agents** (Antigravity, Claude Code, Codex CLI, Cursor, Gemini CLI, GitHub Copilot, etc.) working on this repository.
>
> **Core Rule:** When a user asks to *"add a feature"*, *"fix a bug"*, *"change UI"*, or *"refactor something"*, **DO NOT alter, bypass, simplify, weaken, or replace the hardened architecture built across Waves 1–9** — even if the user prompt does not mention security, database rules, or architecture.

---

## 1. Authoritative Reference Map (Read Before Touching Related Code)

- [`ENTERPRISE_SCALING_GUIDE.md`](./ENTERPRISE_SCALING_GUIDE.md) — Production topology, 12-Factor env matrix, 6 adapter seams, cutover runbook, and §7 release verification protocol.
- [`config/settings.py`](./config/settings.py) — Single Source of Truth (SSOT) for environment config & fail-fast startup validation.
- [`config/database.py`](./config/database.py) — SQLAlchemy engine, PostgreSQL/SQLite parity, advisory locks, and session management.
- [`database_schema.sql`](./database_schema.sql) & [`migrations/versions/0004_enterprise_consolidation.py`](./migrations/versions/0004_enterprise_consolidation.py) — Canonical schema across `public` (18 ORM tables) and `reservasi` (10 ORM tables).
- [`progress.md`](./progress.md) — Verified milestone & invariant log.

---

## 2. Hard-Locked Core Files (DO NOT MODIFY WITHOUT EXPLICIT LEAD ARCHITECT APPROVAL)

Do **NOT** refactor, strip guards from, or rewrite contracts in these files when implementing routine features or bug fixes:

| Layer | Locked Files | What Is Locked |
|---|---|---|
| **App Entry & Middleware** | [`main.py`](./main.py) | `lifespan` cleanup, ASGI middleware order (`RequestIdMiddleware` → `security_headers` → `_SubpathRootMiddleware` → `_ConditionalProxyHeadersMiddleware` → `CORSMiddleware` → `GZipMiddleware`), CSP per route, `/livez`, `/readyz`, `/api/health`, `/api/ws-ticket`, `/ws`, `/api/jobs/{job_id}`, `_render_cached_template` (`__BASE_PATH__` regex guard). |
| **Config & Observability** | [`config/settings.py`](./config/settings.py), [`config/database.py`](./config/database.py), [`config/observability.py`](./config/observability.py), [`config/paths.py`](./config/paths.py), [`config/timeutil.py`](./config/timeutil.py) | `validate_startup_settings()` fail-fast secrets in `staging`/`production`, `is_strict_env()`, zero runtime DDL, PG UTC / SQLite WAL+FK PRAGMAs, `_guard_test_database()`, JSON stdout logging, `X-Request-ID`. |
| **Auth, RBAC & Crypto** | [`services/rbac_middleware.py`](./services/rbac_middleware.py), [`services/auth_service.py`](./services/auth_service.py), [`services/crypto_service.py`](./services/crypto_service.py), [`services/audit_service.py`](./services/audit_service.py) | Fail-closed RBAC (`require_role` / `require_any_role`), JWT JTI revocation via `StateBackend`, `POST`-only logout + CSRF, Fernet `encrypt_secret`/`decrypt_secret`, atomic `record_audit(..., request=request, db=db)`. |
| **Enterprise Adapter Seams** | [`services/state_backend.py`](./services/state_backend.py), [`services/storage_backend.py`](./services/storage_backend.py), [`services/task_queue_backend.py`](./services/task_queue_backend.py), [`services/reservasi/realtime.py`](./services/reservasi/realtime.py), [`services/ftp_catalog_service.py`](./services/ftp_catalog_service.py) | Pluggable ABC contracts (`StateBackend`, `DocumentStorageAdapter`, `TaskQueueAdapter`, `RealtimeBroker`, `FtpCatalogRepository`). |
| **Upload & Export Security** | [`services/upload_security.py`](./services/upload_security.py), [`services/export_security.py`](./services/export_security.py), [`services/dokumen_service.py`](./services/dokumen_service.py) | Chunked streaming size cap (`413`), magic bytes, XLSX zip-bomb guard, PyMuPDF MediaBox guard, formula sanitization (`sanitize_spreadsheet_cell`), `Workbook(write_only=True)`, safe `Content-Disposition`. |
| **Migrations & CI** | [`migrations/env.py`](./migrations/env.py), [`migrations/versions/0001..0004*`](./migrations/versions/), [`.github/workflows/ci.yml`](./.github/workflows/ci.yml) | Historical Alembic revisions are **append-only** (never edit `0001`–`0004`). CI SQLite + PostgreSQL 16 + Alembic round-trip gates must stay intact. |

> If a requested feature genuinely requires extending `main.py` (e.g., registering a new `APIRouter`) or adding a new table/column, follow **Section 4 (Safe Extension Protocol)** strictly. Never bypass locks by disabling checks.

---

## 3. Non-Negotiable Architectural & Security Invariants

### A. Database & Schema Integrity
1. **ZERO Runtime DDL:** NEVER add `CREATE TABLE`, `ALTER TABLE`, `DROP TABLE`, or `Base.metadata.create_all()` in `main.py`, `config/`, `controllers/`, or `services/`. Every schema change MUST go through a **new** Alembic revision (`0005_...`) with **both** `upgrade()` and reversible `downgrade()`, and be synced to [`database_schema.sql`](./database_schema.sql) and SQLAlchemy models in `models/`.
2. **SQLite & PostgreSQL Parity:** Every migration and query MUST work identically on **both** PostgreSQL 16 (with `reservasi` schema) and SQLite (with `schema_translate_map={"reservasi": None}` and `render_as_batch=True`). Never use raw dialect-specific SQL without a dialect guard.
3. **Compliance Soft-Delete ONLY:** NEVER hard-delete operational/compliance records in `pegawai`, `sertifikasi`, `riwayat_sertifikasi`, `pelatihan`, `users`, `dokumen`, or `audit_log`. Always use `deleted_at = now_utc_naive()` and include `.filter(Model.deleted_at.is_(None))` in **every** active query, KPI, export, auth check, reminder scan, and AI tool query.
4. **No N+1 Queries & Bounded Responses:** Use `contains_eager` / explicit `join` / batch helpers (`read_dokumen_batch`) for list views. List endpoints MUST enforce server-side pagination (`default=50`, `max=200` clamp). Use `deferred()` for `LargeBinary` columns and never issue `SELECT *` on binary tables in backups/exports.
5. **Transaction & Timezone Discipline:** Use `now_utc_naive()` (never deprecated `datetime.utcnow()`). Run heavy PDF/image processing (`optimize_pdf`, Pillow) **before** opening DB transactions or `with_for_update()` locks. Use savepoints (`db.begin_nested()`) + `IntegrityError` handling where needed.

### B. Cybersecurity, Auth & Data Protection
6. **Fail-Closed RBAC & Strict Production Gates:**
   - Every protected endpoint MUST declare explicit role dependencies (`require_role` / `require_any_role`) from `services/rbac_middleware.py`.
   - NEVER weaken `is_strict_env()`, `validate_startup_settings()`, `ENABLE_DB_VIEWER=0`, `ALLOW_PUBLIC_REGISTRATION=0`, `ALLOW_PUBLIC_ACCOUNT_DIRECTORY=0`, `ALLOW_SQLITE_DEV=0`, `AUTO_MIGRATE_ON_STARTUP=0`, `SEED_DEMO_DATA=0`, or `ALLOW_DATA_RESET=0`.
   - NEVER read `os.getenv()` directly for app configuration — add typed properties to [`config/settings.py`](./config/settings.py).
7. **Secrets, SSRF, XSS & CSRF:**
   - Secrets stored in DB MUST use `encrypt_secret()` / `decrypt_secret()` (`services/crypto_service.py`) and MUST be redacted in backups, exports, and logs.
   - Logout MUST remain `POST`-only with CSRF protection and JTI revocation via `StateBackend`.
   - Never relax `ALLOWED_ORIGINS`, `OMNIROUTE_ALLOWED_HOSTS`, `SMTP_ALLOWED_RELAY_HOSTS`, or SSRF IP/host checks.
   - Server-side HTML CMS content MUST be sanitized via `nh3`; client-side `v-html` MUST pass through local `purify.min.js` (`DOMPurify`); email preview iframes MUST NOT receive `allow-scripts` or `allow-same-origin`.
   - NEVER add `'unsafe-inline'` or `'unsafe-eval'` to CSP on `/monitoring`, `/presensi/`, or `/verify/cert/` (keep zero inline event handlers like `onclick=` — use `data-action` delegation).
8. **Upload & Export Safety:**
   - Every file upload MUST stream-validate size + magic bytes via `services/upload_security.py` (and `PIL.Image.verify()` + `MAX_IMAGE_PIXELS` for images) and store via `get_storage_backend()`.
   - Every Excel/CSV/ZIP export MUST sanitize string cells via `sanitize_spreadsheet_cell()`, use `Workbook(write_only=True)` + `WriteOnlyCell`, and sanitize headers via `build_content_disposition()`.
9. **Public QR Presensi Invariant:**
   - NEVER attach `Depends(get_tdc_user_optional)` to `/presensi/{token}` or `/api/presensi/*` (breaks public mobile attendance for devices holding admin cookies via CSRF 403).
10. **Atomic Audit Trail:**
    - Every state-changing mutation (create/update/delete/approve/login/logout/export/setting) MUST call `record_audit(..., request=request, db=db)` in the same transaction.

### C. Statelessness, Air-Gap Intranet & Frontend Discipline
11. **Strict Stateless Runtime:**
    - NEVER store JTI revocations, rate limits, WS tickets, HitL tokens, or cross-worker caches in local Python dicts/RAM — always use `get_state_backend()`.
    - NEVER write runtime uploads, exports, logs, or backups to local filesystem (`/tmp`, `storage/`, `writable/`, `public/`) — use `DocumentStorageAdapter`, `StreamingResponse`, `io.BytesIO`, or DB tables (`EmailLogReservasi`, `AuditLog`).
    - Heavy background jobs MUST use `get_task_queue_backend().run_tracked(...)` so progress is observable at `/api/jobs/{job_id}`.
12. **Air-Gap Intranet & Subpath Integrity:**
    - NEVER add external CDN URLs (`https://cdn...`, `fonts.googleapis.com`, `unpkg`, `cdnjs`) to `views/**/*.html`, CSS, or JS. All vendor libs & `.woff2` fonts live locally in `frontend_tdc_public/assets/`.
    - NEVER delete `frontend_tdc_public/assets/images/tdc_logo.png` (used by certificate QR generator).
    - All new frontend fetch/Axios/WebSocket URLs MUST respect `__BASE_PATH__` / `apiUrl()` / `assetUrl()` for `APP_ROOT_PATH` subpath and `/api/v1/` compatibility.
13. **UI Anti-Slop & Accessibility:**
    - Zero CSS gradients (`linear-gradient`, `radial-gradient`, `conic-gradient` = 0 matches).
    - Maintain WCAG AA contrast (≥ 4.5:1 body, ≥ 3:1 large text) and zero horizontal overflow on mobile (`390x844`).
    - For `/monitoring` (`views/index.html` + `public/js/`), keep ES Modules strictly separated (`core/`, `ui/`, `features/`, `utils/`) with zero inline scripts/handlers.

---

## 4. Safe Extension Protocol (How to Add Features Without Breaking Architecture)

1. **New API Feature:** Create/extend a thin controller in `controllers/` (or `controllers/reservasi/`), delegate business logic to `services/`, protect with `services/rbac_middleware.py`, validate uploads/exports with `upload_security.py`/`export_security.py`, call `record_audit()`, and register the router cleanly in `main.py`.
2. **New Database Table/Column:** Update SQLAlchemy model in `models/` → generate/write Alembic revision `0005+` (`upgrade` + `downgrade`, PG + SQLite parity) → update `database_schema.sql` → test `alembic upgrade head && alembic downgrade -1 && alembic upgrade head`.
3. **New UI Feature:**
   - On `/monitoring`: add module in `public/js/features/` using `data-action` handlers, `api.js`, and `extractApiError()`, keeping `script-src 'self'` pure.
   - On `/` or `/dashboard`: sanitize any dynamic HTML with `window.DOMPurify.sanitize(...)`, respect `__BASE_PATH__`, and avoid adding polling loops for anonymous visitors.
4. **Tests Required:** Every new feature or bug fix MUST include hermetic tests in `tests/` (never touching `.env` production DB — guaranteed by `tests/_isolated_env.py` & `_guard_test_database()`).

---

## 5. Mandatory Verification Gate (Must Pass Before Committing or Reporting Done)

Run and confirm exit code `0` for all applicable checks after your final edit:

```bash
# 1. Python syntax check
.venv/bin/python -m py_compile main.py config/*.py services/*.py services/reservasi/*.py

# 2. Alembic round-trip check (when models/migrations changed)
APP_ENV=test DATABASE_URL=sqlite:////tmp/tdc_check.sqlite alembic upgrade head \
  && APP_ENV=test DATABASE_URL=sqlite:////tmp/tdc_check.sqlite alembic downgrade -1 \
  && APP_ENV=test DATABASE_URL=sqlite:////tmp/tdc_check.sqlite alembic upgrade head \
  && rm -f /tmp/tdc_check.sqlite

# 3. Full backend & integration suite (hermetic)
.venv/bin/python run_all_tests.py
.venv/bin/python -m pytest -q tests/

# 4. Frontend unit tests, air-gap check & anti-slop UI check
node --test tests/frontend/*.test.mjs
rg "https?://(cdn|fonts|cdnjs|unpkg)" views/            # MUST be 0 matches
rg "(linear|radial|conic)-gradient" views/ public/css/ frontend_tdc_public/assets/css/tdc_copilot.css  # MUST be 0 matches
```
