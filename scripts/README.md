# Direktori `scripts/` — Skrip CLI Operasional, Migrasi & Pemulihan DR

Direktori ini berisi 5 skrip CLI untuk pemulihan bencana (*disaster recovery*), migrasi data, seeding environment development, dan pembangkitan aset/data uji.

## Daftar Skrip di `scripts/`

| Berkas | Fungsi Utama | Catatan Keamanan / Guard |
| :--- | :--- | :--- |
| [`restore_snapshot.py`](./restore_snapshot.py) | CLI pemulihan snapshot database Monitoring (`--scope monitoring`) maupun Reservasi (`--scope reservasi`) dari arsip `.json.gz`. Mendukung `--dry-run` (100% read-only) dan berkas berukuran besar (> 4 MB) atau DB kosong. | Memakai mesin 8-lapis [`services/restore_service.py`](../services/restore_service.py), wajib konfirmasi eksplisit saat eksekusi tulis. |
| [`migrate_tdc_sqlite_to_neon.py`](./migrate_tdc_sqlite_to_neon.py) | Migrasi data portal Reservasi TDC dari berkas SQLite sumber ke PostgreSQL target (`run_migration`). | Wajib argumen `--sqlite-source` atau env `SQLITE_MIGRATION_SOURCE`; dilengkapi guard `is_strict_env()`, konfirmasi target PG, dan generator password kuat. |
| [`seed_comprehensive_demo.py`](./seed_comprehensive_demo.py) | Mengisi data demo komprehensif untuk pengujian lokal (`seed_demo`). | Terkunci oleh `_guard_seed_execution()` sehingga tertolak di environment `staging`/`production`. |
| [`generate_data_uji.py`](./generate_data_uji.py) | Pembangkit dataset uji Excel, gambar sertifikat, dan PDF untuk skenario demonstrasi dan pengujian. | Output lokal diarahkan ke direktori uji; tidak menyimpan kredensial atau email pribadi. |
| [`generate_embedded_template.py`](./generate_embedded_template.py) | Mengonversi gambar dasar template sertifikat menjadi modul [`services/assets/template_embedded.py`](../services/assets/template_embedded.py). | Jalankan hanya saat mengganti gambar default sertifikat. |

## Skrip CLI Terkait di Root Repositori

- [`db_cli.py`](../db_cli.py) — Inspeksi tabel terizinkan (`ALLOWED_TABLES`) dalam mode read-only (mutasi diblokir pada `APP_ENV=production`).
- [`manage_users.py`](../manage_users.py) — Manajemen akun pengguna CLI (terproteksi guard environment & redaksi password output).
- [`verify_database.py`](../verify_database.py) — Pemeriksaan read-only kesiapan 16 tabel inti dan versi Alembic aktif.
- [`run_demo.py`](../run_demo.py) — Peluncur server lokal development terikat ke `127.0.0.1` (non-strict env).
- [`generate_sample_excel.py`](../generate_sample_excel.py) — Pembangkit contoh berkas impor Excel ke direktori uji lokal.
