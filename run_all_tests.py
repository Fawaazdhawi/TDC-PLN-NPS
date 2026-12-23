# ============================================================================
# KATEGORI        : TESTING - MASTER TEST RUNNER (39 STAGE)
# FUNGSI          : Menjalankan seluruh rangkaian verifikasi terintegrasi mulai
#                   dari Day 1-4, Fase 0-5, hingga Wave 1-12 & Audit Pra-VPS secara berurutan.
# CARI            : [CARI: test runner, run_all_tests, 39 stage test, verifikasi integrasi]
# TITIK UBAH UTAMA: run_command, main
# ============================================================================

"""
Master Test Runner: Menjalankan Seluruh Test Suite Tim (Day 1 s.d. Day 4)
Sistem Informasi Monitoring Pelatihan & Sertifikasi Pegawai — PT PLN Nusantara Power Services (Divisi TDC)

Author: Theo Kawalisa Pinem (Database Engineer) & Tim ITS
"""

import sys
import subprocess


# Mengeksekusi satu stage test melalui subprocess dan langsung gagal bila exit code != 0
def run_command(title, cmd):
    print("\n" + "=" * 80)
    print(f"[RUNNING] {title}")
    print("=" * 80)
    res = subprocess.run(cmd, shell=True)
    if res.returncode != 0:
        print(f"\n[FAILED] TAHAP: {title}")
        sys.exit(res.returncode)
    print(f"[PASS] {title} - LULUS 100%")


def main():
    print("*" * 80)
    print("   PT PLN NUSANTARA POWER SERVICES - DIVISI TRAINING & DEVELOPMENT CENTER")
    print("   VERIFIKASI INTEGRASI TEST SUITE LENGKAP SPRINT 4 HARI (DAY 1 - DAY 4)")
    print("*" * 80)

    py = sys.executable

    # Pagar pengaman: test TIDAK PERNAH memakai DATABASE_URL produksi dari .env.
    # Default: SQLite sementara yang baru untuk tiap file test.
    # Opsional: set TEST_DATABASE_URL ke database test terpisah (mis. branch Neon "test"),
    # sebaiknya di-reset sebelum setiap putaran karena beberapa test mengasumsikan data seed awal.
    import os
    test_db = os.getenv("TEST_DATABASE_URL", "").strip()
    print("   Database test : " + ("TEST_DATABASE_URL (terpisah dari produksi)" if test_db else "SQLite sementara (terisolasi)"))
    print("   SMTP          : dimatikan selama test (tidak ada email sungguhan yang terkirim)")

    # 1. Day 1: Auth & RBAC
    run_command("DAY 1: AuthController, Loop-Back Validation, & RBAC 4 Aktor (Dafa)", f'"{py}" tests/test_day1_auth_rbac.py')

    # 2. Day 2: Sertifikasi Dinamis, ACID History, & Dashboard
    run_command("DAY 2: Sertifikasi 3/5 Thn, History ACID, & Dashboard Ringkasan (Dafa)", f'"{py}" tests/test_day2_sertifikasi_history.py')

    # 3. Day 3: Notifikasi Email Korporat
    run_command("DAY 3: Notifikasi Email Korporat & CC Tim Perencanaan TDC (Dafa)", f'"{py}" tests/test_day3_email_notification.py')

    # 4. Modul Theo: Database & Logika Bisnis
    run_command("MODUL THEO: Kalkulasi 3/5 Thn, Deduplikasi 4 Param, & Template Excel (Theo)", f'"{py}" -m unittest tests/test_theo_business_logic.py')

    # 5. Day 4: End-to-End QA Integration
    run_command("DAY 4: End-to-End QA Testing 4 Role Aktor & Alur MVC Terpadu (All)", f'"{py}" tests/test_day4_e2e_integration.py')

    # 6. Fase 0: Pagar pengaman keamanan & 7 fix kritis di jalur database sungguhan
    run_command("FASE 0: Keamanan RBAC/JWT/Cron/DB-Explorer & Ledger 7 Fix Kritis (Jalur Database)", f'"{py}" tests/test_fase0_keamanan_dan_ledger.py')

    # 7. Fase 1: Kelola akun & role tersimpan di database
    run_command("FASE 1: Kelola Akun & Role (Admin) Tersimpan di Database", f'"{py}" tests/test_fase1_kelola_akun.py')

    # 8. Fase 3: Backend hardening (dokumen berversi, import, soft delete, audit, rate limit, migrasi)
    run_command("FASE 3: Dokumen Berversi, Import Dry-Run, Soft Delete, Audit Log, Rate Limit & Migrasi", f'"{py}" tests/test_fase3_backend.py')

    # 9. Fase 3: Jadwal pengingat email H-60 bulanan / H-30 mingguan / H-7 harian
    run_command("FASE 3: Pengingat Email H-60 Bulanan, H-30 Mingguan, H-7 Harian (Idempoten)", f'"{py}" tests/test_fase3_reminder.py')

    # 10. Fase 2: Frontend modular (ES modules) — tanpa handler inline, aksi & ID terhubung, cache aset
    run_command("FASE 2: Frontend Modular ES Modules, Delegasi Event, Cache-Busting & Unit Test Node", f'"{py}" tests/test_fase2_frontend.py')

    # 11. Zona uji: Reset Data Uji (Admin) — aman, satu transaksi, akun & master tetap
    run_command("ZONA UJI: Reset Data Uji (Admin, Konfirmasi + Password, Akun & Master Tetap)", f'"{py}" tests/test_reset_data.py')

    # 12. Fase 4: Diskusi 2 TDC, Certificate Manager v3.0 (4 format), SKP Level 1-9, Mutasi Ellipse, ZIP & FTP Synology
    run_command("FASE 4: Diskusi 2 TDC, Cert Manager v3.0, Level 1-9 SKP, Mutasi SDM Ellipse, ZIP & FTP Synology", f'"{py}" tests/test_fase4_pln_disc2.py')

    # 13. Fase 5: Otomasi Operasional Harian Magang TDC (Bulk Audit WA/Excel, Highlight Kuning, Flyer WA, & Koreksi ZIP 2 Jenis Excel)
    run_command("FASE 5: Otomasi Harian Magang TDC (Bulk Audit WA/FTP, Highlight Kuning, Flyer WA, & Koreksi ZIP/Excel)", f'"{py}" tests/test_fase5_otomasi_magang.py')

    # 14. Modul Fawwaz: Sertifikat Pelatihan Eksternal (Non-NID Satuan/Massal, Template CSV, Edit Atasan, & Regenerasi PDF)
    run_command("SERTIFIKAT EKSTERNAL: Penerbitan Sertifikat Non-NID Satuan/Massal, Template CSV & Regenerasi PDF (Fawwaz)", f'"{py}" tests/test_sertifikat_eksternal.py')

    # 15. Integrasi Terpadu: Dual-Role SSO, RBAC Lintas Portal, Autofill, Bridge Jadwal <-> Ruangan TDC
    run_command("TERPADU: Dual-Role SSO, RBAC Lintas Portal, Autofill Pegawai & Bridge Jadwal-Ruangan TDC", f'"{py}" -m unittest tests/test_unified_bridge_rbac.py')

    # 16. Backup Database Monitoring & Konsistensi API Kalender/Matriks Terpadu
    run_command("TERPADU: Backup Database Monitoring & Konsistensi Warna Kalender/Matriks", f'"{py}" -m unittest tests/test_monitoring_backup.py')

    # 17. TDC Copilot: Multi-Provider Adapter, Hard 4-Tier RBAC, HitL & Kuota Optimizer
    run_command("COPILOT AI: Multi-Provider Adapter, RBAC 4-Tier, HitL Confirmation & Quota Optimizer", f'"{py}" -m unittest tests/test_ai_copilot_rbac.py')

    # 18. Security Hardening & Pluggable Enterprise Adapters
    run_command("SECURITY HARDENING: HttpOnly Cookie + CSRF, JTI Revoke, Fernet Encryption, SSRF, PII Masking & WS Tiering", f'"{py}" -m unittest tests/test_security_hardening.py')

    # 19. Kustomisasi Katalog Ruangan, Slideshow, CMS Pages & Bootstrap Tunggal
    run_command("TERPADU: Kustomisasi Katalog Ruangan, Slideshow, CMS Pages & Bootstrap Tunggal", f'"{py}" -m unittest tests/test_tdc_catalog_cms_slideshow.py')

    # 20. Modul Presensi Ruangan via QR Code (5 Jalur ACC, Gate WIB, Foto EXIF-Strip, ZIP Handoff, Purge, & RBAC)
    run_command("PRESENSI QR: 5 Jalur ACC, Gate Hari-H WIB, Foto EXIF-Strip, Auto-Batch ZIP Handoff, Purge & RBAC", f'"{py}" -m unittest tests/test_presensi_qr.py')

    # 21. Pengaturan SMTP Terpadu & Routing Penerima Email (DB vs .env, Test-Email Password Inherit, Multi-Penerima & RBAC)
    run_command("EMAIL TERPADU: Unified SMTP DB vs .env, Test-Email Inherit Password, Routing Multi-Penerima & RBAC", f'"{py}" -m unittest tests/test_email_settings_routing.py')

    # 22. Wave 1: Security Hotfix P0, Auth/CSRF, Dual-Portal RBAC, Boundary Gates, SSRF & 12-Factor Config
    run_command("WAVE 1 SECURITY: 12-Factor Config, Auth/CSRF, Dual-Portal RBAC, Boundary Gates, SSRF & AI Hardening", f'"{py}" -m unittest tests/test_wave1_security_hotfix.py')

    # 23. Wave 2: Reservasi/CMS Security, Audit/Crash Fix, Concurrency, StateBackend, /ws Broker & Proxy/WIB
    run_command("WAVE 2 HARDENING: PII/Presensi Harvest, nh3 CMS, Anti-Exfil SMTP, Audit/Crash, Atomic State, /ws & Proxy", f'"{py}" -m unittest tests/test_wave2_hardening.py')

    # 24. Wave 3: Konsolidasi Alembic 0004, Schema/Constraints/Indexes, SQLite/PG Parity, Soft-Delete & Audit Terindeks
    run_command("WAVE 3 SCHEMA & INTEGRITY: Alembic 0004 Fresh/Dirty, PRAGMA FK/WAL, Soft-Delete, Indexed Audit & UNIQUE", f'"{py}" -m unittest tests/test_wave3_schema_integrity.py')

    # 25. Wave 4: Enterprise Adapters (DocumentStorage, TaskQueue, EmailTransport), Streaming Backup/Media/Excel & Cron SQL
    run_command("WAVE 4 ADAPTERS & STREAMING: Storage/TaskQueue/Email Adapters, Streaming Backup/Excel, Pillow Verify & DB Log", f'"{py}" -m unittest tests/test_wave4_adapters_streaming.py')

    # 26. Wave 5: Upload Security (413/Magic/ZIP-Bomb/MediaBox), Cached PDF + ETag, WriteOnly Exports, Pagination, N+1, Heatmap & O(log N) FTP
    run_command("WAVE 5 PERF, UPLOAD & EXPORT: Upload 413/Bombs, Cached PDF/ETag, Formula-Safe WriteOnly, N+1 <=3, Heatmap & FTP Index", f'"{py}" -m unittest tests/test_wave5_perf_upload_export.py')

    # 27. Wave 6: Frontend Security (DOMPurify, CSP Scoping, Iframe Sandbox, BYOK sessionStorage, Guard /dashboard, Jinja2 Cache)
    run_command("WAVE 6 FRONTEND SECURITY: DOMPurify, CSP Scoping, Iframe Sandbox, BYOK, Guard /dashboard & Jinja2 Cache", f'"{py}" -m unittest tests/test_wave6_frontend_security.py')

    # 28. Wave 7: Finalisasi Frontend, Runtime, Aset, Intranet Air-Gap, Vercel & Subpath APP_ROOT_PATH + /api/v1/
    run_command("WAVE 7 PERF, DEPLOY & SUBPATH: No-403 Storm, Decoupled Filter/Debounce, Lazy ES, Asset Cleanup, Air-Gap Vendor & /tdc + /api/v1/", f'"{py}" -m unittest tests/test_wave7_perf_deploy_subpath.py')

    # 29. Wave 8: Container Hardening, Observability (/livez, /readyz, JSON Log, X-Request-ID), CLI Hardening & Git Hygiene
    run_command("WAVE 8 OPS & OBSERVABILITY: Multi-Stage Non-Root Docker, Probes 503, JSON Log, X-Request-ID, CLI Guards & Git Hygiene", f'"{py}" -m unittest tests/test_wave8_deploy_observability_cli.py')

    # 30. Wave 9: Hermetic Regression Suite (Security, Enterprise Adapters, Alembic 0004, Subpath & /api/v1/)
    run_command("WAVE 9 FINALIZATION REGRESSION: Hermetic Isolation, RBAC, SSRF, nh3, CSRF, 413, Atomic RL, Alembic 0004 & /tdc + /api/v1/", f'"{py}" -m unittest tests/test_finalization_security_enterprise.py')

    # 31. Wave 10 (Fase 1-4): CMS Raw HTML + vendor/, Mobile Verify/Presensi, CMS Kontak 01-04 & TV Signage Today
    run_command("WAVE 10 (FASE 1-4): Vendor Assets, Mobile Verify/Presensi, CMS Kontak 01-04 & TV Signage Today", f'"{py}" -m unittest tests/test_wave10_fases1_to_4.py')

    # 32. Wave 10 (Fase 5): Certificate Layout Studio v2 (Validasi, Clamp, Audit, Preview PDF & Regresi v1)
    run_command("WAVE 10 (FASE 5): Certificate Layout Studio v2, Clamp, AuditLog, Preview PDF & Regresi v1", f'"{py}" -m unittest tests/test_wave10_cert_studio.py')

    # 33. Wave 10 (Fase 6): Controlled Database Restore (RBAC, Feature Flag, Anti-Gzip-Bomb, Atomisitas, Round-Trip & CLI)
    run_command("WAVE 10 (FASE 6): Controlled Database Restore, Anti-Bomb, Protected Audit/Secrets, Rollback & CLI", f'"{py}" -m unittest tests/test_wave10_restore.py')

    # 34. Wave 11 (Track 1): Dashboard Analytics 7 Hari, Ekspor .xlsx 3-Sheet, TV Smooth Scroll & Kategori Agenda
    run_command("WAVE 11 (TRACK 1): Dashboard Analytics 7 Hari, .xlsx 3-Sheet, TV Smooth Scroll & Kategori Agenda", f'"{py}" -m unittest tests/test_wave11_t1_dashboard_analytics.py')

    # 35. Wave 11 (Track 2): Beranda Clean, Global Admin AI Key, Tool Kategori Pemohon & Verify QR 1-Kolom
    run_command("WAVE 11 (TRACK 2): Beranda Clean, Global Admin AI Key, AI Kategori Pemohon & Verify QR 1-Kolom", f'"{py}" -m unittest tests/test_wave11_t2_portal_ai_verify.py')

    # 36. Wave 11 (Track 3): Presensi Split Field, Kamera Selfie, Signature Pad, PDF Daftar Hadir Resmi & ZIP
    run_command("WAVE 11 (TRACK 3): Presensi Split Field, Kamera Selfie, Signature Pad, PDF Daftar Hadir & ZIP", f'"{py}" -m unittest tests/test_wave11_t3_presensi_pdf.py')

    # 37. Wave 11 (Track 4): Template .xlsx Custom Mapper, Signature Studio Layer 15, Kalibrasi & DB Gemini Key
    run_command("WAVE 11 (TRACK 4): Cert Template .xlsx Mapper, Digital Signature Layer 15, Kalibrasi & DB AI Key", f'"{py}" -m unittest tests/test_wave11_t4_sertifikat_studio.py')

    # 38. Wave 12: Responsive Home, TTD HD <=45KB + ETag, Nama Laporan Dinamis & URL Presensi Lokal
    run_command("WAVE 12 POLISH & PERF: Responsive Home, TTD HD <=45KB + ETag, Nama Laporan Dinamis & URL Presensi Lokal", f'"{py}" -m unittest tests/test_wave12_polish_perf.py')

    # 39. Pre-VPS Security Audit: Fuzzing SQL Injection, Path Traversal & Null-Byte
    run_command("PRE-VPS SECURITY AUDIT: SQL Injection, Path Traversal & LocalStorage Guard", f'"{py}" -m unittest tests/test_security_sqli_traversal_pre_vps.py')

    # 40. Bulk Import Order-Independent & Riwayat PDF Matching
    run_command("BULK IMPORT ORDER-INDEPENDENT: Bebas Urutan Tahun, Pra-2008 & PDF Arsip Riwayat", f'"{py}" -m unittest tests/test_bulk_import_order_independent.py')

    # 41. Kesiapan Produksi VPS, Isolasi Staging, Subpath CSP/Camera & CLI Bulk Ingest
    run_command("PROD VPS READINESS: Subpath CSP/Camera, Email Allowlist, Account Request Anti-Enum, Bulk Ingest CLI & Compose/Nginx", f'"{py}" -m unittest tests/test_prod_vps_readiness.py')

    # 42. Pegawai & Sertifikat/Pelatihan Internal Tanpa NID (NON-NID)
    run_command("INTERNAL NON-NID: Synthetic Key, Bulk Import, PDF Matching, Email/Auth Guard, Promosi & Merge ACID", f'"{py}" -m unittest tests/test_internal_non_nid.py')

    # 43. Eksternal KPI/Tabel Parity & Modul Arsip Lampiran Kegiatan (Alembic 0007)
    run_command("EKSTERNAL PARITY & LAMPIRAN KEGIATAN: Status WARNING/KPI/Tabel Eksternal, CRUD/RBAC/Dedup Lampiran & CLI Bulk Ingest", f'"{py}" -m unittest tests/test_eksternal_parity_and_lampiran.py')

    # 44. Auto-Merge Pasangan SKP Penunjukan K3 + Kartu Tanda Kewenangan / Lisensi K3
    run_command("MERGE SKP + KARTU K3: Normalisasi Nomor, Klasifikasi, Merge PyMuPDF, Soft-Delete, AuditLog & Idempotensi", f'"{py}" -m unittest tests/test_merge_skp_license_pairs.py')

    # 45. Migrasi Data Aktif Tanpa NID (NON-NID-*) ke Sertifikat Eksternal (Alembic 0008 + Safety Memory + Rollback)
    run_command("MIGRASI NON-NID KE EKSTERNAL: Alembic 0008, Safety Memory JSON, Filter Sumber, PDF Canvas & Rollback Round-Trip", f'"{py}" -m unittest tests/test_migrate_non_nid_to_eksternal.py')

    # 46. Dashboard Aktif-Sentris, Multi-Unit Checklist, Filter BERLAKU & Arsip Kedaluwarsa > 3 Tahun
    run_command("DASHBOARD AKTIF-SENTRIS & ARSIP >3 THN: Multi-Unit Checklist, BERLAKU Filter, aktif_dulu Sort & Arsip >3 Tahun", f'"{py}" -m unittest tests/test_dashboard_active_centric_and_archive.py')

    # 47. Audit Forensik, Perbaikan Idempoten & Guard Sanitasi Judul/Metadata Sertifikat
    run_command("CERT METADATA FIX & IMPORT GUARD: Sanitasi Boilerplate/Lembaga, Fix Idempoten, Rollback JSON & AuditLog", f'"{py}" -m unittest tests/test_cert_metadata_fix_and_guard.py')

    # 48. Reklasifikasi Lampiran Kegiatan, Pemangkasan Bundel DJK & Guard Unggah Lampiran
    run_command("LAMPIRAN RECLASSIFICATION & GUARD: Guard Kategori/Tahun, Merge PPPA, Trim Bundel DJK, Idempotensi & Rollback", f'"{py}" -m unittest tests/test_lampiran_reclassification_and_guard.py')

    # 49. Perbaikan Tampilan Riwayat & Arsip (Data Pribadi, Dossier Personil & Tab Riwayat)
    run_command("RIWAYAT & ARSIP FIX: Bootstrap Viewer Archived, Pagination/Cache Dossier & Modal Riwayat", f'"{py}" -m unittest tests/test_riwayat_arsip_fix.py')

    # 50. Kustomisasi & Reklasifikasi Sertifikat Eksternal <-> Internal + NID + Bulk
    run_command("EKSTERNAL REKLASIFIKASI: Profil Orang, NID Binding, Edit Aman PDF, Bulk Update & Promosi/Demosi 2-Arah", f'"{py}" -m unittest tests/test_eksternal_reklasifikasi.py')

    # 51. Link Publik Layar TV Jadwal Hari Ini (/tv), Default Light Mode & Live Sync
    run_command("PUBLIC TV SIGNAGE: Rute Publik /tv, /api/public/signage/today Bebas PII, Light Default & Auth Parity", f'"{py}" -m unittest tests/test_public_tv_signage.py')

    # 52. Full CMS Beranda & Tentang Kami + Optimasi Foto/Video (HTTP 206 Range)
    run_command("PORTAL CMS & MEDIA: CMS Beranda/Tentang Kami, nh3 XSS, Upload Foto/Video & HTTP 206 Range", f'"{py}" -m unittest tests/test_portal_cms_media.py')

    # 53. Katalog Resmi Pelatihan TDC (Alembic 0009) & Dual-Source Knowledge TDC Copilot
    run_command("TRAINING CATALOG & COPILOT KNOWLEDGE: Alembic 0009, 41 Program/7 Kategori, Guest+All Tiers, Live Website Info & Secret Guard", f'"{py}" -m unittest tests/test_training_catalog_and_copilot_knowledge.py')

    # 54. Kode Ellipse (MSO765 / For NPS), Kamus 1.133 Kode Resmi, Fix import_service & Role viewer_all
    run_command("KODE ELLIPSE & VIEWER_ALL: Alembic 0010, Kamus 1.133 Kode, MSO765 Export, Auto-Suggest/Assign & RBAC viewer_all", f'"{py}" -m unittest tests/test_kode_ellipse_and_viewer_all.py')

    print("\n" + "*" * 80)
    print("[SUCCESS] SEMUA TEST SUITE DARI DAY 1 HINGGA WAVE 12 TELAH LULUS 100%!")
    print("   Sistem Informasi Monitoring TDC PLN NPS terverifikasi siap produksi (Enterprise-Ready).")
    print("*" * 80 + "\n")


if __name__ == "__main__":
    main()
