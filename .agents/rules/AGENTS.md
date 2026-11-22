# Workspace Rules — Architectural Lock & Impeccable UI/UX Directives

## 1. Mandatory Architectural, Security & Database Lock (Non-Negotiable)

Before planning or editing ANY file, **you MUST read [`AGENTS.md`](../../AGENTS.md) in full** (and [`ENTERPRISE_SCALING_GUIDE.md`](../../ENTERPRISE_SCALING_GUIDE.md) §7 for core/DB/infra context).

Even when a user asks only to add a feature, fix a bug, or tweak UI without mentioning architecture or security:
- **DO NOT modify, simplify, or weaken locked core files:** `main.py`, `config/settings.py`, `config/database.py`, `config/observability.py`, `services/rbac_middleware.py`, `services/auth_service.py`, `services/crypto_service.py`, `services/audit_service.py`, `services/state_backend.py`, `services/storage_backend.py`, `services/task_queue_backend.py`, `services/reservasi/realtime.py`, `services/upload_security.py`, `services/export_security.py`, `migrations/env.py`, `migrations/versions/0001..0004*`, `.github/workflows/ci.yml`.
- **Database & Kepatuhan:** Zero runtime DDL (`CREATE/ALTER/create_all`); new schema changes ONLY via Alembic `0005+` (`upgrade` + `downgrade`, PostgreSQL + SQLite parity) synced to `database_schema.sql`; **soft-delete ONLY** (`deleted_at`) on `pegawai`, `sertifikasi`, `riwayat_sertifikasi`, `pelatihan`, `users`, `dokumen`, `audit_log`; enforce pagination (`default=50`, `max=200`) & prevent N+1 queries.
- **Cybersecurity & Stateless:** Fail-closed RBAC, `POST`-only logout + CSRF + JTI revoke via `StateBackend`, Fernet secret encryption (`crypto_service`), atomic `record_audit()`, `upload_security.py`, `export_security.py`, `nh3` + local `purify.min.js`, zero external CDN URLs in `views/**`, never attach `get_tdc_user_optional` to `/presensi/*`, never relax CSP/SSRF/CORS/strict-env checks, zero runtime disk writes.
- **Verify Before Done:** Run `.venv/bin/python run_all_tests.py`, `.venv/bin/python -m pytest -q tests/`, `node --test tests/frontend/*.test.mjs`, and verify 0 CDN / 0 CSS gradient matches.

---

## 2. Impeccable UI/UX Quality & Anti-Slop Directives

Whenever designing, modifying, auditing, or implementing frontend user interfaces (web, dashboards, mobile, landing pages, components):

1. **Activate Impeccable Design Standards:**
   - Eliminate generic "AI slop":
     - NO gratuitous purple-to-blue / cyan-on-dark neon gradients (`ai-color-palette`) or any CSS gradients (`linear-gradient`, `radial-gradient`, `conic-gradient` must stay 0 matches).
     - NO decorative gradient text on headings/metrics (`gradient-text`).
     - NO reflexively chosen cream/beige backgrounds unless explicitly requested by the brand brief (`cream-palette`).
     - NO repetitive overused fonts (Inter, Roboto, Plus Jakarta Sans, Geist) without distinct brand typographic rationale (`overused-font`).
     - NO nested cards within cards (`nested-cards`) or thick accent border on one side of a card (`side-tab`).
     - NO cookie-cutter 56x56 icon-tile stacks directly above headings (`icon-tile-stack`).
     - NO dark zero-offset halo glows (`dark-glow`).
   - Adhere strictly to WCAG AA contrast (minimum 4.5:1 for body text, 3:1 for large text).
   - Maintain typographic scale hierarchy (minimum 1.25x step between heading levels and body).

2. **Respect the 4 Surface Modes:**
   - **Persuade** (Landing pages, marketing, pricing): Bold, distinctive world, high point of view, intentional typography and imagery.
   - **Operate** (Dashboards, admin, tools, app UI): Restraint, scanability, precise spacing rhythm, keyboard affordances, zero visual clutter.
   - **Read** (Documentation, articles, changelogs): Clear typographic hierarchy, comfortable reading width (60-75ch), distraction-free.
   - **Experience** (Portfolios, showcases, interactive art): Artifact leads, UI recedes into the canvas.

3. **Deterministic Quality Verification (`impeccable detect`):**
   - Run the local detector CLI on UI source files or local dev server URLs:
     ```bash
     impeccable detect --no-advisory public/css/
     ```
   - Resolve any reported blocking errors and design drift.
