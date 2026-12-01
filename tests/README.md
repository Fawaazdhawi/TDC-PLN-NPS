# Direktori `tests/` — Suite Pengujian Hermetic, Keamanan, Frontend & E2E

Seluruh pengujian di direktori ini berjalan **100% terisolasi (hermetic)** melalui [`_isolated_env.py`](./_isolated_env.py) (memakai SQLite sementara dan direktori kerja temporer yang dibersihkan saat exit, serta menonaktifkan pengiriman SMTP sungguhan), sehingga aman dijalankan tanpa menyentuh database produksi di `.env`.

## Infrastruktur & Runner Utama

| Berkas | Peran |
| :--- | :--- |
| [`../run_all_tests.py`](../run_all_tests.py) | Orkestrator resmi yang menjalankan seluruh **39 stage** pengujian secara berurutan (Day 1 hingga Wave 12 & Audit Pra-VPS). |
| [`_isolated_env.py`](./_isolated_env.py) | Inisialisasi environment hermetic (`DATABASE_URL`, `WRITABLE_DIR`, `EMAIL_OUTBOX_DIR`, `STORAGE_NAS_DIR`, `FTP_CATALOG_PATH`). |
| [`fixtures/ftp_catalog_sample.json`](./fixtures/ftp_catalog_sample.json) | Fixture mini katalog arsip Synology FTP (4 folder, 6 berkas) untuk pengujian terisolasi. |
| [`e2e/smoke_playwright.py`](./e2e/smoke_playwright.py) | Uji browser Chromium E2E pada 5 rute aktif (`/`, `/dashboard`, `/presensi/{token}`, `/monitoring`, `/verify/cert/{token}`) lintas viewport desktop & mobile. |

## Pengelompokan Suite Pengujian Backend

1. **Fondasi Sprint & Fase 0–5:**
   - [`test_day1_auth_rbac.py`](./test_day1_auth_rbac.py), [`test_day2_sertifikasi_history.py`](./test_day2_sertifikasi_history.py), [`test_day3_email_notification.py`](./test_day3_email_notification.py), [`test_day4_e2e_integration.py`](./test_day4_e2e_integration.py), [`test_theo_business_logic.py`](./test_theo_business_logic.py).
   - [`test_fase0_keamanan_dan_ledger.py`](./test_fase0_keamanan_dan_ledger.py), [`test_fase1_kelola_akun.py`](./test_fase1_kelola_akun.py), [`test_fase2_frontend.py`](./test_fase2_frontend.py), [`test_fase3_backend.py`](./test_fase3_backend.py), [`test_fase3_reminder.py`](./test_fase3_reminder.py), [`test_fase4_pln_disc2.py`](./test_fase4_pln_disc2.py), [`test_fase5_otomasi_magang.py`](./test_fase5_otomasi_magang.py).
2. **Fitur Domain & Integrasi Lintas Portal:**
   - [`test_sertifikat_eksternal.py`](./test_sertifikat_eksternal.py), [`test_presensi_qr.py`](./test_presensi_qr.py), [`test_ai_copilot_rbac.py`](./test_ai_copilot_rbac.py), [`test_unified_bridge_rbac.py`](./test_unified_bridge_rbac.py), [`test_tdc_catalog_cms_slideshow.py`](./test_tdc_catalog_cms_slideshow.py), [`test_email_settings_routing.py`](./test_email_settings_routing.py), [`test_monitoring_backup.py`](./test_monitoring_backup.py), [`test_reset_data.py`](./test_reset_data.py).
3. **Keamanan, Enterprise & Regresi Wave 1–12:**
   - [`test_security_hardening.py`](./test_security_hardening.py), [`test_finalization_security_enterprise.py`](./test_finalization_security_enterprise.py), [`test_security_sqli_traversal_pre_vps.py`](./test_security_sqli_traversal_pre_vps.py).
   - [`test_wave1_security_hotfix.py`](./test_wave1_security_hotfix.py), [`test_wave2_hardening.py`](./test_wave2_hardening.py), [`test_wave3_schema_integrity.py`](./test_wave3_schema_integrity.py), [`test_wave4_adapters_streaming.py`](./test_wave4_adapters_streaming.py), [`test_wave5_perf_upload_export.py`](./test_wave5_perf_upload_export.py), [`test_wave6_frontend_security.py`](./test_wave6_frontend_security.py), [`test_wave7_perf_deploy_subpath.py`](./test_wave7_perf_deploy_subpath.py), [`test_wave8_deploy_observability_cli.py`](./test_wave8_deploy_observability_cli.py).
   - [`test_wave10_fases1_to_4.py`](./test_wave10_fases1_to_4.py), [`test_wave10_cert_studio.py`](./test_wave10_cert_studio.py), [`test_wave10_restore.py`](./test_wave10_restore.py), [`test_wave11_t1_dashboard_analytics.py`](./test_wave11_t1_dashboard_analytics.py), [`test_wave11_t2_portal_ai_verify.py`](./test_wave11_t2_portal_ai_verify.py), [`test_wave11_t3_presensi_pdf.py`](./test_wave11_t3_presensi_pdf.py), [`test_wave11_t4_sertifikat_studio.py`](./test_wave11_t4_sertifikat_studio.py), [`test_wave12_polish_perf.py`](./test_wave12_polish_perf.py).

## Unit Test Frontend (`tests/frontend/`)

Dijalankan menggunakan Node test runner bawaan (`node --test`):
- [`frontend/cert_layout_editor.test.mjs`](./frontend/cert_layout_editor.test.mjs)
- [`frontend/date.test.mjs`](./frontend/date.test.mjs)
- [`frontend/filename.test.mjs`](./frontend/filename.test.mjs)
- [`frontend/html.test.mjs`](./frontend/html.test.mjs)

## Perintah Menjalankan Tes

```bash
# Seluruh 39 stage & pytest discovery penuh
.venv/bin/python run_all_tests.py
.venv/bin/python -m pytest -q tests/

# Unit test frontend & Playwright E2E
node --test tests/frontend/*.test.mjs
.venv/bin/python tests/e2e/smoke_playwright.py
```
