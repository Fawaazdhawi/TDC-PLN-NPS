# GitHub Copilot Instructions — Mandatory Architecture & Security Lock

Before suggesting or editing ANY code in this repository, read [`AGENTS.md`](../AGENTS.md) in full.

## Non-Negotiable Locks
- **Do Not Modify Core Architecture:** Never rewrite or weaken `main.py` middleware/CSP/probes, `config/settings.py` strict env validation, `config/database.py` dialect parity, `services/rbac_middleware.py`, `services/auth_service.py`, `services/crypto_service.py`, `services/audit_service.py`, `services/state_backend.py`, `services/storage_backend.py`, `services/task_queue_backend.py`, `services/reservasi/realtime.py`, `services/upload_security.py`, `services/export_security.py`, or historical migrations `0001`–`0004`.
- **Database:** Zero runtime DDL. Use new Alembic revisions (`0005+`) with `upgrade()` + `downgrade()` (PostgreSQL + SQLite parity) synced to `database_schema.sql`. Always soft-delete (`deleted_at`) compliance entities (`pegawai`, `sertifikasi`, `riwayat_sertifikasi`, `pelatihan`, `users`, `dokumen`, `audit_log`) and filter `deleted_at.is_(None)`. Enforce pagination (`default=50`, `max=200`) and avoid N+1 queries.
- **Security:** Keep fail-closed RBAC, `POST`-only logout + JTI revocation, `crypto_service` encryption, atomic `record_audit()`, `upload_security.py`, `export_security.py`, `nh3` + local `DOMPurify` (`purify.min.js`), strict CSP (zero `'unsafe-inline'`/`'unsafe-eval'` on `/monitoring`, `/presensi/`, `/verify/cert/`), and never attach `get_tdc_user_optional` to `/presensi/*`.
- **Stateless & Air-Gap:** No cross-worker RAM state, no local runtime disk writes, no external CDN URLs in `views/**`, preserve `__BASE_PATH__` / `apiUrl()`, keep `tdc_logo.png`, zero CSS gradients, WCAG AA contrast.
- **Verify Before Done:** `.venv/bin/python run_all_tests.py`, `.venv/bin/python -m pytest -q tests/`, `node --test tests/frontend/*.test.mjs`.
