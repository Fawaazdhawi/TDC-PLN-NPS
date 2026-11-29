# Direktori `config/` — Konfigurasi 12-Factor, Database & Observability

Direktori ini berisi 5 modul fondasi aplikasi. Seluruh berkas di dalamnya berstatus **Hard-Locked Core Files** (`AGENTS.md` §2): jangan menghapus guard, melemahkan validasi strict environment, atau menambahkan runtime DDL.

## Daftar Berkas

| Berkas | Status | Peran & Simbol Utama |
| :--- | :--- | :--- |
| [`settings.py`](./settings.py) | `[LOCKED]` | Single Source of Truth (SSOT) seluruh variabel environment (`Settings`, `is_strict_env`, `validate_startup_settings`). Melakukan fail-fast saat startup jika rahasia inti belum diisi pada mode `staging`/`production`. |
| [`database.py`](./database.py) | `[LOCKED]` | Engine SQLAlchemy dengan paritas PostgreSQL 16 (UTC) dan SQLite (WAL + Foreign Keys), proteksi `_guard_test_database`, advisory lock (`acquire_advisory_lock`, `try_advisory_lock`, `release_advisory_lock`), `reset_sequence`, `run_migrations`, dan dependency session `get_db`. |
| [`observability.py`](./observability.py) | `[LOCKED]` | Logging terstruktur JSON ke `stdout` (`JsonLogFormatter`, `configure_logging`), korelasi permintaan HTTP (`RequestIdMiddleware`, `get_request_id`, `sanitize_request_id`), serta hook opsional `init_sentry` dan `mount_prometheus_metrics`. |
| [`paths.py`](./paths.py) | `[LOCKED]` | Resolusi path direktori view, aset statis (`PUBLIC_MON_DIR`, `PUBLIC_TDC_DIR`), dan direktori kerja baca/tulis (`WRITABLE_DIR`, `BACKUP_DIR`, `LOG_DIR`, `UPLOAD_DIR`, `EXPORT_DIR`). |
| [`timeutil.py`](./timeutil.py) | `[LOCKED]` | Helper zona waktu standar (`now_wib`, `today_wib`, `now_utc_naive`, `iso_utc`). Seluruh stempel waktu database memakai `now_utc_naive()`, bukan `datetime.utcnow()`. |

## Aturan Perubahan

- Penambahan variabel konfigurasi baru wajib didaftarkan sebagai properti bertipe di [`settings.py`](./settings.py) dan didokumentasikan di [`.env.example`](../.env.example). Dilarang memanggil `os.getenv()` langsung di controller maupun service.
- Dilarang menambahkan `CREATE TABLE`, `ALTER TABLE`, `DROP TABLE`, atau `Base.metadata.create_all()` pada modul ini.
- Referensi terkait: [`AGENTS.md`](../AGENTS.md) dan [`CODEBASE_NAVIGATOR.md`](../CODEBASE_NAVIGATOR.md).
