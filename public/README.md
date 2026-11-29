# Direktori `public/` — Aset Statis Antarmuka Monitoring

Direktori ini berisi aset statis publik (stylesheet, modul JavaScript ES Modules, dan gambar antarmuka) untuk konsol Monitoring serta halaman verifikasi sertifikat.

## Struktur Direktori

```text
public/
├── css/
│   ├── tokens.css              # Token warna, tipografi, dan jarak standar UI
│   ├── app.css                 # Tata letak shell konsol, tabel, modal, dan Studio Sertifikat
│   ├── components.css          # Komponen tombol, badge status, form, dan kartu ringkasan
│   ├── responsive.css          # Penyesuaian breakpoint tablet dan perangkat seluler
│   └── theme-control-room.css  # Tema visual mode Control Room
├── img/
│   ├── bg_login.jpg            # Latar halaman masuk (JPEG)
│   ├── bg_login.webp           # Latar halaman masuk (WebP)
│   ├── certificate_template_base.jpg # Gambar dasar pratinjau template sertifikat
│   ├── favicon.png             # Ikon tab peramban
│   └── pln_logo.png            # Logo korporat antarmuka
└── js/
    ├── main.js                 # Titik masuk ES Module utama dan registrasi tampilan
    ├── verify_certificate.js   # Skrip halaman verifikasi token sertifikat
    ├── core/                   # Lapisan inti klien (HTTP, routing sesi, state, aksi)
    ├── ui/                     # Komponen antarmuka pakai-ulang (grafik, modal, tabel, toast)
    ├── utils/                  # Utilitas tanggal, nama berkas, sanitasi HTML, loader XLSX
    └── features/               # Modul fitur per halaman konsol
```

## Rincian Berkas CSS & Gambar

- Stylesheet: [`css/tokens.css`](./css/tokens.css), [`css/app.css`](./css/app.css), [`css/components.css`](./css/components.css), [`css/responsive.css`](./css/responsive.css), [`css/theme-control-room.css`](./css/theme-control-room.css).
- Gambar statis: [`img/bg_login.jpg`](./img/bg_login.jpg), [`img/bg_login.webp`](./img/bg_login.webp), [`img/certificate_template_base.jpg`](./img/certificate_template_base.jpg), [`img/favicon.png`](./img/favicon.png), [`img/pln_logo.png`](./img/pln_logo.png).

## Rincian Modul JavaScript (`public/js/`)

- **Entrypoint:** [`js/main.js`](./js/main.js), [`js/verify_certificate.js`](./js/verify_certificate.js).
- **Core (`js/core/`):** [`js/core/actions.js`](./js/core/actions.js), [`js/core/api.js`](./js/core/api.js), [`js/core/data.js`](./js/core/data.js), [`js/core/session.js`](./js/core/session.js), [`js/core/store.js`](./js/core/store.js), [`js/core/theme-init.js`](./js/core/theme-init.js).
- **UI (`js/ui/`):** [`js/ui/charts.js`](./js/ui/charts.js), [`js/ui/grid_field.js`](./js/ui/grid_field.js), [`js/ui/icons.js`](./js/ui/icons.js), [`js/ui/modal.js`](./js/ui/modal.js), [`js/ui/table.js`](./js/ui/table.js), [`js/ui/toast.js`](./js/ui/toast.js).
- **Utils (`js/utils/`):** [`js/utils/date.js`](./js/utils/date.js), [`js/utils/filename.js`](./js/utils/filename.js), [`js/utils/html.js`](./js/utils/html.js), [`js/utils/xlsx_loader.js`](./js/utils/xlsx_loader.js).
- **Features (`js/features/`):**
  - [`js/features/dashboard.js`](./js/features/dashboard.js) — ringkasan metrik dan grafik utama.
  - [`js/features/sertifikasi.js`](./js/features/sertifikasi.js) — daftar, tambah, ubah, dan perbarui sertifikasi.
  - [`js/features/pelatihan.js`](./js/features/pelatihan.js) — pengelolaan data pelatihan pegawai.
  - [`js/features/sertifikat_eksternal.js`](./js/features/sertifikat_eksternal.js) — penerbitan sertifikat dan pengelolaan template.
  - [`js/features/cert_layout_editor.js`](./js/features/cert_layout_editor.js) & [`js/features/cert_layout_math.js`](./js/features/cert_layout_math.js) — kanvas editor tata letak sertifikat dan kalkulasi koordinat.
  - [`js/features/pegawai.js`](./js/features/pegawai.js), [`js/features/jabatan.js`](./js/features/jabatan.js), [`js/features/riwayat.js`](./js/features/riwayat.js), [`js/features/pribadi.js`](./js/features/pribadi.js) — master data dan riwayat.
  - [`js/features/importer.js`](./js/features/importer.js), [`js/features/pdf.js`](./js/features/pdf.js), [`js/features/email.js`](./js/features/email.js), [`js/features/audit.js`](./js/features/audit.js), [`js/features/backup.js`](./js/features/backup.js), [`js/features/reset.js`](./js/features/reset.js), [`js/features/users.js`](./js/features/users.js) — utilitas operasional antarmuka.
