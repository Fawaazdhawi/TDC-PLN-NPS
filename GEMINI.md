# GEMINI.md — Mandatory Architecture & Security Lock (Read First)

**STOP:** Before planning or modifying ANY file in this repository, you MUST read [`AGENTS.md`](./AGENTS.md) in full (and [`ENTERPRISE_SCALING_GUIDE.md`](./ENTERPRISE_SCALING_GUIDE.md) §7 when touching infrastructure, DB, or core security).

## Non-Negotiable Summary for Gemini CLI / AI Agents
When asked to add a feature, fix a bug, or refactor UI/backend, **DO NOT alter, bypass, or weaken** the hardened Waves 1–9 architecture:

1. **Do-Not-Modify Core Files (unless explicitly authorized):**
   `main.py`, `config/settings.py`, `config/database.py`, `config/observability.py`, `services/rbac_middleware.py`, `services/auth_service.py`, `services/crypto_service.py`, `services/audit_service.py`, `services/state_backend.py`, `services/storage_backend.py`, `services/task_queue_backend.py`, `services/reservasi/realtime.py`, `services/upload_security.py`, `services/export_security.py`, `migrations/env.py`, `migrations/versions/0001..0004*`, `.github/workflows/ci.yml`.
2. **Database Invariants:** Zero runtime DDL (`CREATE/ALTER/create_all`); schema changes ONLY via new Alembic `0005+` (`upgrade` + `downgrade`, PG + SQLite parity) + `database_schema.sql`; **soft-delete ONLY** (`deleted_at`) on `pegawai`, `sertifikasi`, `riwayat_sertifikasi`, `pelatihan`, `users`, `dokumen`, `audit_log`; enforce pagination (`default=50`, `max=200`) and avoid N+1 queries.
3. **Security Invariants:** Fail-closed RBAC, `POST`-only logout + CSRF + JTI revoke via `StateBackend`, Fernet secret encryption (`crypto_service`), atomic `record_audit()`, `upload_security.py`, `export_security.py`, `nh3` + `purify.min.js`, NEVER add `get_tdc_user_optional` to `/presensi/*`, NEVER relax CSP/SSRF/CORS/strict-env checks.
4. **Stateless & Air-Gap Invariants:** Zero cross-worker RAM state, zero local runtime disk writes, zero external CDN URLs in `views/**`, preserve `__BASE_PATH__` / `apiUrl()`, keep `tdc_logo.png`, zero CSS gradients, WCAG AA contrast.
5. **Mandatory Verification Before Done:** Run `.venv/bin/python run_all_tests.py`, `.venv/bin/python -m pytest -q tests/`, `node --test tests/frontend/*.test.mjs`, and verify 0 CDN / 0 CSS gradient matches.
