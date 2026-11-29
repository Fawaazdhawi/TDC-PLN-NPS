# Direktori `views/` — Template HTML Aktif

Direktori ini berisi 5 halaman HTML aktif yang di-render oleh FastAPI ([`main.py`](../main.py)) dan [`controllers/reservasi/presensi_controller.py`](../controllers/reservasi/presensi_controller.py) menggunakan mekanisme subpath prefixing (`APP_ROOT_PATH`) dan cache versi aset.

## Daftar Halaman Aktif

| Berkas HTML | Rute HTTP | Profil CSP & Aset Utama | Fungsi Halaman |
| :--- | :--- | :--- | :--- |
| [`index.html`](./index.html) | `/monitoring`, `/monitoring/index.html`, `/index.html` | `script-src 'self'` (nol inline script/handler); memuat ES Modules [`public/js/main.js`](../public/js/main.js) & stylesheet di [`public/`](../public/README.md) | Konsol Monitoring Sertifikasi Pegawai, Pelatihan, Studio Tata Letak Sertifikat 15 Layer, Import/Export, Email Reminder, Backup/Restore, dan Kelola Akun. |
| [`verify_certificate.html`](./verify_certificate.html) | `/verify/cert/{token}`, `/sertifikat/verifikasi/{token}` | `script-src 'self'`; memuat [`public/js/verify_certificate.js`](../public/js/verify_certificate.js) | Halaman verifikasi keaslian sertifikat via QR Code dalam tata letak 1 kolom fokus privasi. |
| [`reservasi/index.html`](./reservasi/index.html) | `/`, `/reservasi`, `/about`, `/services`, `/contact`, `/today` | Vue 2 + Vuetify + `DOMPurify` lokal ([`frontend_tdc_public/`](../frontend_tdc_public/README.md)) | Portal publik Manajemen & Reservasi Ruangan TDC, Quick Finder responsif (`@container hm-finder`), katalog ruangan, kalender/matriks slot, formulir booking, lacak tiket, dan direktori kontak `01-04`. |
| [`reservasi/dashboard.html`](./reservasi/dashboard.html) | `/dashboard`, `/approvals`, `/agenda`, `/ruangan`, `/slideshow`, `/pages`, `/settings`, `/backup` | Vue 2 + Vuetify + Chart.js + `DOMPurify` lokal | Control Room terautentikasi untuk persetujuan agenda, analitik ruangan 7 hari/15 jam, ekspor Excel 3-sheet, CMS halaman, pengaturan SMTP/OAuth/AI, backup/restore, serta Mode Layar TV (`?view=tv_signage`). |
| [`reservasi/presensi.html`](./reservasi/presensi.html) | `/presensi/{token}` | `script-src 'self'` (Jinja2 `FileSystemLoader`); memuat [`frontend_tdc_public/assets/js/presensi.js`](../frontend_tdc_public/assets/js/presensi.js) | Formulir presensi kehadiran QR mobile (split field internal vs eksternal, kamera selfie dual-path, dan Signature Pad Pointer Events). |

## Invarian Template & Air-Gap

1. Baris 1 setiap berkas HTML wajib `<!DOCTYPE html>` (komentar navigasi HTML diletakkan pada baris 2 atau setelahnya).
2. Dilarang menambahkan URL CDN eksternal (`cdn.*`, `cdnjs`, `unpkg`, `fonts.googleapis`) maupun CSS gradient (`linear-gradient`, `radial-gradient`, `conic-gradient`).
3. Seluruh elemen interaktif di `/monitoring`, `/verify/cert/*`, dan `/presensi/*` wajib menggunakan delegasi event (`data-action` / `addEventListener`) tanpa atribut event inline.
