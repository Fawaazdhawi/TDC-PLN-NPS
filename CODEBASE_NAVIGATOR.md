# Codebase Navigator — Indeks Cepat Perubahan & Audit (`Program 1`)

Dokumen ini memetakan pertanyaan operasional dan pengembangan ke berkas serta simbol aktual di repositori. Seluruh path dan nama simbol pada indeks ini merujuk langsung pada kode sumber aktif pasca **Wave 12**.

---

## 1. AI Copilot (Role, 20 Tool, Provider, Global Admin Key & Widget)

| Kebutuhan Ubah / Cek | Berkas Tujuan | Simbol & Bagian Utama |
| :--- | :--- | :--- |
| Mengatur prioritas kunci AI (`BYOK -> Database -> Env`), daftar model, circuit breaker, atau rate limit per role | [`services/ai_copilot_service.py`](./services/ai_copilot_service.py) | `resolve_ai_config`, `run_copilot_chat`, `test_ai_connection`, `get_quota_status`, `check_and_consume_quota`, `classify_auto_intent`, `OMNIROUTE_MODELS`, `GEMINI_MODELS`, `RATE_LIMITS_PER_MIN`, `GUEST_DAILY_LIMIT` |
| Mengubah hak akses 4-tier RBAC Copilot, menambah/membatasi 20 tool internal, atau alur konfirmasi HitL | [`services/ai_tools_registry.py`](./services/ai_tools_registry.py) | `resolve_copilot_caps`, `get_allowed_tools`, `get_allowed_tools_for_intent`, `execute_tool_call`, `execute_confirmed_action`, `_create_pending_action`, `_tool_get_facility_and_rules`, `_tool_find_free_slots`, `_tool_track_reservation`, `_tool_generate_ui_navigation`, `_tool_create_reservation_preview`, `_tool_get_my_reservations`, `_tool_get_my_certificates_summary`, `_tool_cancel_own_booking_preview`, `_tool_search_agendas`, `_tool_search_monitoring_overview`, `_tool_get_employee_certificates`, `_tool_search_external_certificates`, `_tool_get_weekly_training_schedule`, `_tool_get_compliance_kpi`, `_tool_preview_batch_approval`, `_tool_reject_agenda_preview`, `_tool_bridge_jadwal_sync_preview`, `_tool_list_user_accounts_admin`, `_tool_get_audit_logs_admin`, `_tool_reset_user_password_admin_preview` |
| Mengecek endpoint HTTP status, tes koneksi, chat, atau simpan Global Admin AI Key | [`controllers/ai_copilot_controller.py`](./controllers/ai_copilot_controller.py) | `ai_status`, `ai_test_connection`, `get_admin_ai_settings`, `save_admin_ai_settings`, `ai_chat`, `ai_confirm_action` |
| Mengubah UI widget chat Copilot, render Markdown, atau preferensi BYOK di `sessionStorage` | [`frontend_tdc_public/assets/js/tdc_copilot.js`](./frontend_tdc_public/assets/js/tdc_copilot.js), [`frontend_tdc_public/assets/css/tdc_copilot.css`](./frontend_tdc_public/assets/css/tdc_copilot.css) | `getByokPrefs`, `buildHeaders`, `renderMarkdown`, `loadAdminServerAiSettings`, `openSettingsView`, `detectPortal` |

---

## 2. Batas Upload, Validasi Media, Ekspor Aman & Kompresi TTD

| Kebutuhan Ubah / Cek | Berkas Tujuan | Simbol & Bagian Utama |
| :--- | :--- | :--- |
| Mengubah batas ukuran upload stream (`413`), magic bytes PDF/gambar, proteksi XLSX zip-bomb, atau guard MediaBox PyMuPDF | [`services/upload_security.py`](./services/upload_security.py) | `DEFAULT_MAX_UPLOAD_BYTES`, `MAX_IMAGE_UPLOAD_BYTES`, `MAX_IMAGE_PIXELS`, `MAX_IMAGE_DIMENSION`, `MAX_XLSX_UNCOMPRESSED_BYTES`, `MAX_XLSX_DECOMPRESSION_RATIO`, `read_upload_bytes_sync`, `read_upload_bytes_async`, `validate_pdf_upload_bytes`, `validate_image_magic_and_decode`, `validate_spreadsheet_bytes`, `validate_pdf_mediabox_for_render` |
| Mengatur batas baris ekspor, sanitasi formula CSV/XLSX (`= + - @`), `WriteOnlyCell`, atau `Content-Disposition` | [`services/export_security.py`](./services/export_security.py) | `FORMULA_TRIGGER_CHARS`, `MAX_EXPORT_ROWS`, `MAX_BULK_ZIP_ITEMS`, `MAX_BULK_ZIP_BYTES`, `sanitize_spreadsheet_cell`, `make_write_only_cell`, `build_content_disposition` |
| Mengubah kompresi HD TTD Sertifikat (`<= 45 KB`, `640x280`, paletted RGBA) dan upload/attach layer 15 | [`services/sertifikat_eksternal_service.py`](./services/sertifikat_eksternal_service.py), [`controllers/sertifikat_eksternal_controller.py`](./controllers/sertifikat_eksternal_controller.py) | `MAX_CERTIFICATE_PDF_BYTES`, `MAX_SIGNATURE_UPLOAD_BYTES`, `TARGET_SIGNATURE_MAX_BYTES`, `SIGNATURE_MAX_DIM`, `_process_and_compress_signature`, `_encode_compact_hd_signature_png`, `upload_signature_image`, `attach_signature_to_template`, `get_signature_image_bytes`; `upload_digital_signature`, `get_digital_signature_image` |
| Mengubah downscale TTD di sisi browser sebelum upload | [`public/js/features/cert_layout_math.js`](./public/js/features/cert_layout_math.js) | `downscaleSignatureFile` |
| Mengubah batas foto selfie/TTD presensi, resolusi URL presensi lokal vs produksi, dan batas ZIP handoff | [`services/reservasi/presensi_service.py`](./services/reservasi/presensi_service.py) | `MAX_RAW_PHOTO_BYTES`, `MAX_RAW_SIGNATURE_BYTES`, `TARGET_PHOTO_MAX_BYTES`, `HANDOFF_ZIP_MAX_BYTES`, `sanitize_and_compress_photo_bytes`, `sanitize_signature_png_bytes`, `get_presensi_url`, `evaluate_presensi_gate` |
| Mengubah layout PDF Daftar Hadir resmi (auto-fit, paginasi > 15 baris, render TTD batch) | [`services/reservasi/presensi_pdf_service.py`](./services/reservasi/presensi_pdf_service.py), [`controllers/reservasi/presensi_controller.py`](./controllers/reservasi/presensi_controller.py) | `ROWS_PER_PAGE`, `generate_daftar_hadir_pdf_bytes`; `export_presensi_pdf`, `download_presensi_handoff_zip` |

---

## 3. Tampilan UI: Monitoring, Studio Sertifikat, Reservasi, Dashboard, Layar TV & Presensi

| Kebutuhan Ubah / Cek | Berkas Tujuan | Simbol & Bagian Utama |
| :--- | :--- | :--- |
| Konsol Monitoring (`/monitoring`), shell aplikasi, token desain CSS, routing hash, dan auth client | [`views/index.html`](./views/index.html), [`public/js/main.js`](./public/js/main.js), [`public/js/core/api.js`](./public/js/core/api.js), [`public/js/core/session.js`](./public/js/core/session.js), [`public/css/tokens.css`](./public/css/tokens.css), [`public/css/app.css`](./public/css/app.css), [`public/css/components.css`](./public/css/components.css), [`public/css/responsive.css`](./public/css/responsive.css) | `apiUrl`, `request`, `getCsrfToken`; `activateView`, `applyRoleToNav`, `restoreSession`, `doLogin`, `doLogout` |
| Studio Tata Letak Sertifikat 15 Layer (Pointer Events, snap guide, undo/redo, validasi koordinat A4) | [`public/js/features/cert_layout_editor.js`](./public/js/features/cert_layout_editor.js), [`public/js/features/cert_layout_math.js`](./public/js/features/cert_layout_math.js), [`public/js/features/sertifikat_eksternal.js`](./public/js/features/sertifikat_eksternal.js), [`services/sertifikat_eksternal_service.py`](./services/sertifikat_eksternal_service.py) | `openCertLayoutStudio`, `buildStudioShellHtml`, `getLayerMeta`, `getAllSnapItems`; `normalizeLayoutToV2`, `computeSnapPosition`, `pxToPt`, `ptToPx`; `_sanitize_layout_config`, `get_default_layout_config`, `generate_certificate_pdf` |
| Portal Publik Reservasi & Beranda (`/`), Quick Finder responsif (`@container`), CMS sanitasi & kontak `01-04` | [`views/reservasi/index.html`](./views/reservasi/index.html), [`frontend_tdc_public/assets/css/styles.css`](./frontend_tdc_public/assets/css/styles.css), [`frontend_tdc_public/assets/js/main.js`](./frontend_tdc_public/assets/js/main.js) | `.hm-finder`, `.hm-hero__grid`, `.hm-stage__frame`, `sanitizeCmsHtml`, `contactDir` |
| Control Room Dashboard (`/dashboard`), analitik 7 hari/15 jam, ekspor Excel 3-sheet dinamis, & Mode Layar TV (`?view=tv_signage`) | [`views/reservasi/dashboard.html`](./views/reservasi/dashboard.html), [`controllers/reservasi/dashboard_controller.py`](./controllers/reservasi/dashboard_controller.py), [`controllers/reservasi/agenda_controller.py`](./controllers/reservasi/agenda_controller.py) | `tv_signage`, `exportRoomManagementExcel`, `pagePreviewHtml`, `initIsolatedControlRoomClock`; `compute_room_and_period_analytics`, `get_dashboard`, `get_analytics`; `get_signage_today`, `_build_room_management_excel_workbook`, `_resolve_room_report_range_suffix`, `export_rooms_excel` |
| Halaman Presensi QR Mobile (`/presensi/{token}`) & Verifikasi QR Sertifikat 1-kolom (`/verify/cert/{token}`) | [`views/reservasi/presensi.html`](./views/reservasi/presensi.html), [`frontend_tdc_public/assets/js/presensi.js`](./frontend_tdc_public/assets/js/presensi.js), [`views/verify_certificate.html`](./views/verify_certificate.html), [`public/js/verify_certificate.js`](./public/js/verify_certificate.js) | `updateIdentityMode`, `compressImageClientSide`, `handlePhotoSelected`; verifikasi sertifikat via token QR |

---

## 4. Database, Model ORM, Migrasi Alembic & CLI

| Kebutuhan Ubah / Cek | Berkas Tujuan | Simbol & Bagian Utama |
| :--- | :--- | :--- |
| Koneksi engine PG/SQLite, PRAGMA WAL/FK, advisory lock, guard database test, dan session `get_db` | [`config/database.py`](./config/database.py) | `_build_engine`, `_guard_test_database`, `acquire_advisory_lock`, `reset_sequence`, `run_migrations`, `get_db` |
| Daftar 28 tabel ORM (`public`: 18 tabel, `reservasi`: 10 tabel) | [`models/__init__.py`](./models/__init__.py), [`models/README.md`](./models/README.md), [`models/tdc_reservasi.py`](./models/tdc_reservasi.py), [`models/fase3.py`](./models/fase3.py), [`models/sertifikat_eksternal.py`](./models/sertifikat_eksternal.py) | `User`, `Pegawai`, `Sertifikasi`, `RiwayatSertifikasi`, `Pelatihan`, `Dokumen`, `AuditLog`, `SecurityState`, `SertifikatEksternal`, `TemplateSertifikatEksternal`, `Room`, `Agenda`, `PresensiPeserta`, `PresensiMedia`, `Setting`, `Page` |
| Skema SQL kanonik & rantai revisi Alembic (`0001_baseline` s.d. `0005_wave11_presensi_sertifikat`) | [`database_schema.sql`](./database_schema.sql), [`migrations/env.py`](./migrations/env.py), [`migrations/README.md`](./migrations/README.md), [`alembic.ini`](./alembic.ini) | `0001_baseline` s.d. `0005_wave11_presensi_sertifikat_analytics.py` (`upgrade`, `downgrade`) |
| Verifikasi kesiapan skema DB, inspeksi tabel read-only, kelola akun CLI, dan migrasi SQLite ke Neon PG | [`verify_database.py`](./verify_database.py), [`db_cli.py`](./db_cli.py), [`manage_users.py`](./manage_users.py), [`scripts/migrate_tdc_sqlite_to_neon.py`](./scripts/migrate_tdc_sqlite_to_neon.py) | `run_migration`, guard `is_strict_env()` |

---

## 5. Autentikasi, RBAC, CSRF, Enkripsi, Audit, Adapter Enterprise & Restore Database

| Kebutuhan Ubah / Cek | Berkas Tujuan | Simbol & Bagian Utama |
| :--- | :--- | :--- |
| Entrypoint FastAPI, urutan middleware ASGI, CSP per rute, subpath `APP_ROOT_PATH`, `/api/v1/`, `/livez`, `/readyz`, `/ws` | [`main.py`](./main.py) | `lifespan`, `_SubpathRootMiddleware`, `_ConditionalProxyHeadersMiddleware`, `security_headers`, `liveness_probe`, `readiness_probe`, `issue_ws_ticket`, `websocket_endpoint` |
| Konfigurasi 12-Factor SSOT & fail-fast strict env (`staging`/`production`) | [`config/settings.py`](./config/settings.py), [`.env.example`](./.env.example) | `Settings`, `is_strict_env`, `validate_startup_settings` |
| Login dual-portal, JWT JTI revocation, policy password, rate limit login & logout `POST`-only | [`services/auth_service.py`](./services/auth_service.py), [`controllers/auth_controller.py`](./controllers/auth_controller.py) | `create_access_token`, `decode_access_token`, `revoke_token_jti`, `is_token_jti_revoked`, `validate_password_policy`, `check_login_rate_limit`; `login`, `tdc_login`, `tdc_logout_api`, `get_session_status`, `change_my_password` |
| Fail-closed RBAC & double-submit CSRF cookie check | [`services/rbac_middleware.py`](./services/rbac_middleware.py) | `_enforce_cookie_csrf`, `get_current_user`, `require_roles`, `require_permission`, `require_tdc_auth`, `require_reservasi_operator`, `require_reservasi_admin`, `require_reservasi_analytics`, `get_tdc_user_optional` |
| Enkripsi Fernet at-rest & redaksi PII log/ekspor | [`services/crypto_service.py`](./services/crypto_service.py) | `encrypt_secret`, `decrypt_secret`, `encrypt_blob`, `decrypt_blob`, `mask_email`, `mask_nid`, `redact_sensitive_dict` |
| Pencatatan audit log atomik lintas modul | [`services/audit_service.py`](./services/audit_service.py), [`controllers/audit_controller.py`](./controllers/audit_controller.py) | `record_audit`, `list_audit`, `get_audit_actors`, `get_audit_telemetry` |
| Controlled Database Restore 8-lapis (web dry-run + execute) & CLI DR | [`services/restore_service.py`](./services/restore_service.py), [`controllers/admin_controller.py`](./controllers/admin_controller.py), [`controllers/reservasi/backup_controller.py`](./controllers/reservasi/backup_controller.py), [`scripts/restore_snapshot.py`](./scripts/restore_snapshot.py), [`public/js/features/backup.js`](./public/js/features/backup.js) | `RESTORE_CONFIRMATION_PHRASE`, `MAX_WEB_RESTORE_UPLOAD_BYTES`, `decompress_gzip_safely`, `preview_restore`, `execute_restore`; `preview_monitoring_restore`, `execute_monitoring_restore`; `preview_reservasi_restore`, `execute_reservasi_restore` |
| 6 Adapter Seams Enterprise (State, Storage, Task Queue, WS Broker, Email Transport, FTP Catalog) | [`services/state_backend.py`](./services/state_backend.py), [`services/storage_backend.py`](./services/storage_backend.py), [`services/task_queue_backend.py`](./services/task_queue_backend.py), [`services/reservasi/realtime.py`](./services/reservasi/realtime.py), [`services/email_service.py`](./services/email_service.py), [`services/ftp_catalog_service.py`](./services/ftp_catalog_service.py) | `StateBackend`, `DocumentStorageAdapter`, `TaskQueueAdapter`, `RealtimeBroker`, `EmailTransportAdapter`, `FtpCatalogRepository` |

---

## 6. Menjalankan Tes Keamanan, Regresi, Frontend & E2E

Semua tes berjalan hermetic terhadap database SQLite sementara via [`tests/_isolated_env.py`](./tests/_isolated_env.py) dan tidak menyentuh database produksi di `.env`.

```bash
# 1. Seluruh 38 stage end-to-end & keamanan
.venv/bin/python run_all_tests.py

# 2. Suite pytest lengkap
.venv/bin/python -m pytest -q tests/

# 3. Suite keamanan & arsitektur inti tertarget
.venv/bin/python -m pytest -q \
  tests/test_security_hardening.py \
  tests/test_wave1_security_hotfix.py \
  tests/test_wave2_hardening.py \
  tests/test_wave6_frontend_security.py \
  tests/test_finalization_security_enterprise.py \
  tests/test_ai_copilot_rbac.py \
  tests/test_wave10_restore.py

# 4. Unit test ES Modules frontend & E2E browser Playwright (5 rute aktif)
node --test tests/frontend/*.test.mjs
.venv/bin/python tests/e2e/smoke_playwright.py

# 5. Verifikasi migrasi Alembic round-trip (SQLite terisolasi)
APP_ENV=test DATABASE_URL=sqlite:////tmp/tdc_check.sqlite alembic upgrade head \
  && APP_ENV=test DATABASE_URL=sqlite:////tmp/tdc_check.sqlite alembic downgrade -1 \
  && APP_ENV=test DATABASE_URL=sqlite:////tmp/tdc_check.sqlite alembic upgrade head \
  && rm -f /tmp/tdc_check.sqlite

# 6. Audit air-gap (0 CDN eksternal) & zero CSS gradient
rg "https?://(cdn|fonts|cdnjs|unpkg)" views/
rg "(linear|radial|conic)-gradient" views/ public/css/ frontend_tdc_public/assets/css/tdc_copilot.css
```

Lihat inventaris seluruh berkas test di [`tests/README.md`](./tests/README.md).

---

## 7. Konvensi Pencarian Cepat VS Code (`Ctrl+Shift+F`)

Berkas kode di repositori ini menggunakan blok header navigasi seragam dengan tag `[CARI: ...]` dan daftar `TITIK UBAH UTAMA`. Contoh kata kunci pencarian lintas repositori:

- `[CARI: akses AI` — seluruh konfigurasi provider, rate limit, dan 20 tool AI Copilot.
- `[CARI: batas upload` — validasi stream ukuran, magic bytes, PDF MediaBox, dan ZIP-bomb.
- `[CARI: studio sertifikat` — editor visual 15 layer, TTD digital HD, dan generator PDF sertifikat.
- `[CARI: layar TV` — mode kiosk TV signage jadwal lobi dan API `/api/reservasi/signage/today`.
- `[CARI: restore database` — pemulihan snapshot 8-lapis web & CLI DR.
