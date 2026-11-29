# Direktori `controllers/` — Router HTTP FastAPI (Monitoring & Reservasi)

Direktori ini menyimpan seluruh endpoint HTTP berbasis `APIRouter` yang didaftarkan di [`main.py`](../main.py). Seluruh controller bersifat tipis (*thin controller*): validasi input Pydantic, penegakan RBAC (`services/rbac_middleware.py`), delegasi logika bisnis ke [`services/`](../services/README.md), dan pencatatan audit atomik.

## 1. Controller Portal Monitoring & Core (11 Berkas)

| Berkas | Prefix / Rute Utama | Tanggung Jawab Domain |
| :--- | :--- | :--- |
| [`auth_controller.py`](./auth_controller.py) | `/api/auth` | Login dual-portal (`login`, `tdc_login`), `POST`-only logout + revokasi JTI (`tdc_logout_api`), status sesi, ganti password, serta matriks RBAC. |
| [`user_controller.py`](./user_controller.py) | `/api/users` | Pengelolaan akun pengguna Monitoring (`list_users`, `create_user`, `update_user`, `delete_user_by_nid`, `reset_password`). |
| [`master_controller.py`](./master_controller.py) | `/api/jabatan`, `/api/pegawai` | CRUD master jabatan, data pegawai (soft-delete + pagination), unit kerja, dan konfigurasi sinkronisasi SDM Ellipse (`sync_ellipse_endpoint`). |
| [`sertifikasi_controller.py`](./sertifikasi_controller.py) | `/api` | Ringkasan dashboard, bootstrap tunggal, CRUD sertifikasi (3/5 tahun/always active), pembaruan ACID riwayat, pelatihan, dokumen PDF, dan unduh ZIP massal. |
| [`sertifikat_eksternal_controller.py`](./sertifikat_eksternal_controller.py) | `/api/sertifikat-eksternal` | Penerbitan sertifikat non-NID dan pelatihan internal satuan/massal, template `.xlsx`/CSV, upload TTD digital HD layer 15, layout Studio, dan verifikasi token QR. |
| [`bulk_import_controller.py`](./bulk_import_controller.py) | `/api/import`, `/api/export` | Unduh template, preview dry-run Excel, impor massal SDM/sertifikasi, dan ekspor Excel `WriteOnlyCell` aman formula. |
| [`email_controller.py`](./email_controller.py) | `/api/notifications/email` | Scan kandidat pengingat H-60/H-30/H-7, eksekusi cron harian (`verify_cron_secret`), preview, test SMTP, dan log notifikasi. |
| [`audit_controller.py`](./audit_controller.py) | `/api/audit-log` | Query log audit terindeks (`get_audit_log`, `get_user_activity_log`), daftar aktor, dan telemetri aktivitas. |
| [`admin_controller.py`](./admin_controller.py) | `/api/admin` | Zona uji reset data (`preview_reset`, `execute_reset`, `execute_restore_baseline`), backup snapshot Monitoring, dan Controlled DB Restore (dry-run preview + execute). |
| [`ai_copilot_controller.py`](./ai_copilot_controller.py) | `/api/ai` | Status kuota AI Copilot, uji koneksi provider, pengaturan Global Admin AI Key terenkripsi, eksekusi chat, dan konfirmasi HitL. |
| [`db_viewer_controller.py`](./db_viewer_controller.py) | `/api/database`, `/db-viewer` | Inspeksi database read-only khusus development (diblokir permanen saat `ENABLE_DB_VIEWER=0` dan pada `staging`/`production`). |

## 2. Controller Portal Reservasi TDC (`controllers/reservasi/` — 8 Berkas)

Paket [`reservasi/__init__.py`](./reservasi/__init__.py) mengelompokkan endpoint manajemen ruangan dan portal publik:

| Berkas | Rute / Tag Utama | Tanggung Jawab Domain |
| :--- | :--- | :--- |
| [`reservasi/agenda_controller.py`](./reservasi/agenda_controller.py) | `/api/agenda`, `/api/reservasi`, `/api/display/agenda` | Reservasi ruangan, deteksi bentrok dengan row lock, approval/reject, jadwal bridge, Mode Layar TV (`/api/reservasi/signage/today`), dan ekspor Excel manajemen ruangan 3-sheet dinamis. |
| [`reservasi/presensi_controller.py`](./reservasi/presensi_controller.py) | `/presensi/{token}`, `/api/presensi/*`, `/api/reservasi/presensi/*` | Halaman dan API publik presensi QR mobile, validasi foto selfie + TTD, rekap admin, ekspor PDF Daftar Hadir resmi, Excel/CSV, ZIP handoff, dan purge retensi. |
| [`reservasi/dashboard_controller.py`](./reservasi/dashboard_controller.py) | `/api/dashboard` | Metrik Control Room, penghitung order baru (`count_new_order`), serta analitik distribusi 7 hari, 15 slot jam, kategori kegiatan, dan utilisasi per ruangan. |
| [`reservasi/room_controller.py`](./reservasi/room_controller.py) | `/api/room`, `/api/home/room` | CRUD katalog ruangan TDC (lantai, kategori, warna kalender, fasilitas) dan upload gambar ruangan. |
| [`reservasi/slideshow_controller.py`](./reservasi/slideshow_controller.py) | `/api/slideshow`, `/api/home/slideshow` | CRUD slide carousel portal beranda serta upload media slideshow. |
| [`reservasi/setting_controller.py`](./reservasi/setting_controller.py) | `/api/setting`, `/api/settings`, `/api/page` | Pengaturan portal, direktori kontak `01-04`, CMS halaman publik ber-`nh3` sanitizer, uji SMTP, dan alur Google OAuth 2.0 Gmail API. |
| [`reservasi/backup_controller.py`](./reservasi/backup_controller.py) | `/api/backup`, `/backup` | Daftar snapshot, pembuatan backup streaming, unduhan, dan Controlled Database Restore Reservasi (preview dry-run + execute). |
| [`reservasi/tdc_user_controller.py`](./reservasi/tdc_user_controller.py) | `/api/user`, `/api/group` | Pengelolaan user portal Reservasi dan pemetaan dual-role terpadu. |

## Invarian Keamanan Controller

1. Setiap endpoint terproteksi wajib memakai dependensi RBAC eksplisit dari [`services/rbac_middleware.py`](../services/rbac_middleware.py).
2. **Jangan pernah** menempelkan `Depends(get_tdc_user_optional)` pada endpoint `/presensi/{token}` atau `/api/presensi/*` agar perangkat seluler yang membawa cookie admin tetap dapat mengirim presensi publik tanpa terblokir CSRF 403.
3. Setiap mutasi data wajib memanggil `record_audit(..., request=request, db=db)` dalam transaksi yang sama.
