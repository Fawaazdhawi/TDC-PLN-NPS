# Direktori `migrations/` — Migrasi Skema Alembic (PostgreSQL 16 & SQLite)

Direktori ini mengelola evolusi skema database secara terstruktur dan dapat diaudit. Seluruh perubahan struktur tabel wajib melalui revisi Alembic baru (nol runtime DDL di kode aplikasi).

## Struktur & Rantai Revisi

| Berkas | Status | Revision ID | Cakupan |
| :--- | :--- | :--- | :--- |
| [`env.py`](./env.py) | `[LOCKED]` | `-` | Runner Alembic dengan `schema_translate_map={"reservasi": None}` dan `render_as_batch=True` untuk menjaga paritas penuh antara PostgreSQL 16 dan SQLite. |
| [`script.py.mako`](./script.py.mako) | Aktif | `-` | Template pembangkit berkas revisi Alembic baru. |
| [`versions/0001_baseline.py`](./versions/0001_baseline.py) | `[LOCKED]` | `0001_baseline` | Skema dasar awal aplikasi (`down_revision=None`). |
| [`versions/0002_fase3_hardening.py`](./versions/0002_fase3_hardening.py) | `[LOCKED]` | `0002_fase3` | Penambahan tabel dokumen, audit log, soft-delete, dan state hardening fase 3. |
| [`versions/0003_fase4_pln_disc2.py`](./versions/0003_fase4_pln_disc2.py) | `[LOCKED]` | `0003_fase4` | Ekstensi sertifikat eksternal, pelatihan, dan jadwal mingguan fase 4. |
| [`versions/0004_enterprise_consolidation.py`](./versions/0004_enterprise_consolidation.py) | `[LOCKED]` | `0004_enterprise_consolidation` | Konsolidasi penuh skema `public` + `reservasi`, indeks audit/pencarian, dan constraint enterprise. |
| [`versions/0005_wave11_presensi_sertifikat_analytics.py`](./versions/0005_wave11_presensi_sertifikat_analytics.py) | Aktif | `0005_wave11_presensi_sertifikat` | Kolom kategori pemohon agenda, split field presensi + `jenis_media`, relasi signature template sertifikat, dan kolom pendukung analitik Wave 11. |

## Aturan Perubahan Skema

1. **Append-Only:** Revisi historis `0001` sampai `0004` berstatus `[LOCKED]` dan tidak boleh diedit. Perubahan skema baru wajib memakai nomor revisi berikutnya (`0006+`).
2. **Reversibilitas & Paritas Dialect:** Setiap revisi baru wajib mengimplementasikan `upgrade()` dan `downgrade()` yang lulus di PostgreSQL 16 maupun SQLite.
3. **Sinkronisasi SSOT:** Setelah membuat revisi baru, perbarui model ORM di [`models/`](../models/README.md) serta skema kanonik [`database_schema.sql`](../database_schema.sql), lalu verifikasi konfigurasi [`alembic.ini`](../alembic.ini).

## Perintah Verifikasi Round-Trip

```bash
APP_ENV=test DATABASE_URL=sqlite:////tmp/tdc_check.sqlite alembic upgrade head \
  && APP_ENV=test DATABASE_URL=sqlite:////tmp/tdc_check.sqlite alembic downgrade -1 \
  && APP_ENV=test DATABASE_URL=sqlite:////tmp/tdc_check.sqlite alembic upgrade head \
  && rm -f /tmp/tdc_check.sqlite
```
