# Direktori `models/` — Model SQLAlchemy ORM (28 Tabel Aktif)

Direktori ini mendefinisikan skema objek SQLAlchemy untuk seluruh tabel database pada dua skema: `public` (18 tabel Monitoring & Keamanan) dan `reservasi` (10 tabel Portal Manajemen & Reservasi TDC). Seluruh registrasi model diekspor melalui [`__init__.py`](./__init__.py).

## 1. Skema `public` (18 Tabel ORM)

| Berkas | Kelas ORM | Nama Tabel | Fungsi Utama |
| :--- | :--- | :--- | :--- |
| [`user.py`](./user.py) | `User` | `users` | Akun pengguna Monitoring/Portal (`nid`, `role`, `password_hash`, `is_active`, `deleted_at`). |
| [`jabatan.py`](./jabatan.py) | `KodeJabatan` | `kode_jabatan` | Master kode jabatan, jenjang, dan bidang/unit organisasi. |
| [`pegawai.py`](./pegawai.py) | `Pegawai` | `pegawai` | Data induk pegawai (NID, nama, email, unit kerja, relasi jabatan, `deleted_at`). |
| [`master_sertifikasi.py`](./master_sertifikasi.py) | `MasterJenisSertifikasi` | `master_jenis_sertifikasi` | Katalog jenis sertifikasi dan kategori periode masa berlaku. |
| [`sertifikasi.py`](./sertifikasi.py) | `Sertifikasi` | `sertifikasi` | Kepemilikan sertifikasi aktif pegawai (status hijau/kuning/merah/always-active, `dokumen_id`, `deleted_at`). |
| [`riwayat_sertifikasi.py`](./riwayat_sertifikasi.py) | `RiwayatSertifikasi` | `riwayat_sertifikasi` | Ledger histori perpanjangan dan arsip sertifikasi secara ACID. |
| [`pelatihan.py`](./pelatihan.py) | `Pelatihan` | `pelatihan` | Data pelatihan internal pegawai, nomor sertifikat, token QR verifikasi, dan metadata tata letak. |
| [`sertifikat_eksternal.py`](./sertifikat_eksternal.py) | `SertifikatEksternal`, `TemplateSertifikatEksternal` | `sertifikat_eksternal`, `template_sertifikat_eksternal` | Sertifikat peserta eksternal (non-NID) serta template latar, metadata penandatangan, dan layout JSON Studio v1/v2 (+ TTD layer 15). |
| [`email_log.py`](./email_log.py) | `LogNotifikasiEmail` | `log_notifikasi_email` | Riwayat pengiriman email pengingat H-60/H-30/H-7 untuk menjaga idempotensi. |
| [`fase3.py`](./fase3.py) | `Dokumen`, `AuditLog`, `LoginAttempt`, `KpiSnapshot`, `EllipseSyncConfig`, `JadwalPelatihanMingguan` | `dokumen`, `audit_log`, `login_attempt`, `kpi_snapshot`, `ellipse_sync_config`, `jadwal_pelatihan_mingguan` | Penyimpanan biner PDF/TTD berversi (`deferred`), audit trail immutable, log percobaan login, snapshot KPI, config sync Ellipse, dan jadwal pelatihan mingguan. |
| [`security_state.py`](./security_state.py) | `SecurityState`, `SecurityRateLimit` | `sys_security_state`, `sys_rate_limit` | Backend database untuk state terdistribusi (revokasi JTI, WS ticket, HitL, dan rate limit atomik). |

## 2. Skema `reservasi` (10 Tabel ORM di [`tdc_reservasi.py`](./tdc_reservasi.py))

| Kelas ORM | Tabel (`schema="reservasi"`) | Fungsi Utama |
| :--- | :--- | :--- |
| `Room` | `room` | Katalog ruangan TDC (nama, kapasitas, lantai, kategori, warna kalender, gambar, fasilitas). |
| `Agenda` | `agenda` | Agenda reservasi ruangan, status approval, token QR presensi, kategori pemohon, dan jumlah estimasi peserta. |
| `PresensiPeserta` | `presensi_peserta` | Rekap kehadiran peserta via QR (split field internal NID/unit/jabatan vs eksternal instansi). |
| `PresensiMedia` | `presensi_media` | Media terpisah (`foto`, `ttd`) hasil kompresi dengan relasi ke `presensi_peserta`. |
| `Slideshow` | `slideshow` | Daftar slide carousel beranda portal publik. |
| `SlideshowMedia` | `slideshow_media` | Payload biner gambar slide dan ruangan (`deferred`). |
| `Setting` | `settings` | Pengaturan kunci-nilai portal, direktori kontak `01-04`, konfigurasi SMTP/OAuth/AI terenkripsi. |
| `Page` | `pages` | Halaman statis/CMS portal publik yang telah disanitasi via `nh3`. |
| `PortalUserAccess` | `portal_user_access` | Pemetaan hak akses dual-role user portal Reservasi. |
| `EmailLogReservasi` | `email_log_reservasi` | Log pengiriman email operasional portal Reservasi. |

## Invarian Model & Skema

- **Compliance Soft-Delete:** Tabel `pegawai`, `sertifikasi`, `riwayat_sertifikasi`, `pelatihan`, `users`, `dokumen`, dan `audit_log` menggunakan kolom `deleted_at` (dilarang hard-delete operasional).
- **Sinkronisasi Wajib:** Setiap perubahan kolom/tabel harus disertai revisi Alembic baru di [`migrations/`](../migrations/README.md) dan pembaruan [`database_schema.sql`](../database_schema.sql).
- **Binary Safety:** Kolom `LargeBinary` dimuat dengan `deferred()` agar query daftar dan backup tidak memicu pembacaan payload besar secara massal.
