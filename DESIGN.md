---
name: "PLN NPS TDC — The Grid Dispatch Console"
description: "High-density Enterprise Internal Operations design system (Surface Mode: Operate) for PT PLN Nusantara Power Services (Divisi TDC). Engineered with precision 1px borders, IBM Plex Sans/Mono tabular typography, corporate PLN Deep Navy navigation, and dual Light/Dark WCAG AA compliance."
colors:
  primary: "#005A9C"
  secondary: "#072440"
  accent: "#007A8C"
  background: "#F4F6F9"
  surface: "#FFFFFF"
  text: "#0F172A"
  textSecondary: "#475569"
  border: "#D8E0EA"
  success: "#0D7A52"
  warning: "#B45309"
  error: "#C81E1E"
typography:
  fontFamily: "'IBM Plex Sans', 'Segoe UI', -apple-system, sans-serif"
  headingFont: "'IBM Plex Sans', 'Segoe UI', -apple-system, sans-serif"
  monoFont: "'IBM Plex Mono', 'SFMono-Regular', Consolas, monospace"
  baseFontSize: "13px"
  lineHeight: 1.5
  headingFontWeight: 600
  sizes:
    xs: "12px"
    sm: "13px"
    base: "14px"
    lg: "16px"
    xl: "20px"
    2xl: "24px"
    3xl: "28px"
rounded:
  none: "0px"
  sm: "4px"
  md: "6px"
  lg: "8px"
  full: "9999px"
spacing:
  xs: "4px"
  sm: "8px"
  md: "12px"
  lg: "16px"
  xl: "20px"
  2xl: "24px"
components:
  button:
    padding: "6px 12px"
    rounded: "6px"
    fontSize: "12.5px"
    fontWeight: 600
  card:
    padding: "16px"
    rounded: "8px"
    shadow: "0 1px 2px rgba(15, 23, 42, 0.04)"
  input:
    padding: "6px 10px"
    rounded: "6px"
    border: "1px solid #CBD5E1"
---

## Overview

**Creative North Star: *"The Grid Dispatch Console"***

Sistem Monitoring Sertifikasi & Pelatihan PT PLN Nusantara Power Services (Divisi TDC) dirancang dalam **Surface Mode: `Operate`**. Antarmuka ini menolak estetika template SaaS generik ("AI Slop") dan mengadopsi ketajaman konsol operasional kelas enterprise seperti **Linear**, **Retool**, dan **Stripe Dashboard**:

1. **Kepadatan Informasi Tinggi (*High-Density Scanability*):** Mengutamakan keterbacaan tabel ribuan baris sertifikat, keselarasan kolom numerik (`tabular-nums`), dan visibilitas tabel krusial langsung di paruh atas layar (*above the fold*) tanpa terhalang hero banner dekoratif.
2. **Satu Metrik, Satu Representasi:** Metrik kepatuhan dan peringatan kedaluwarsa disajikan dalam satu *KPI & Compliance Strip* terpadu tanpa duplikasi angka berulang di berbagai kartu dan grafik.
3. **Permukaan Netral Bersih & Identitas Korporat PLN:** Sidebar mempertahankan **PLN Deep Navy** (`#072440` di Light Mode, `#0B1526` di Dark Mode) dengan aksen **PLN Corporate Blue** (`#005A9C`) dan **Electric Cyan** (`#007A8C` / `#38BDF8`), sementara permukaan kerja utama tetap netral bersih agar indikator status semantik langsung terlihat jelas.
4. **Pemisahan Anatomi Komponen yang Tegas:** Tombol interaktif (*Buttons*), pengubah tampilan (*Segmented Controls*), dan indikator status pasif (*Status Badges*) memiliki bentuk, sudut, dan kontras border yang berbeda secara struktural.

## Colors

Seluruh warna didefinisikan menggunakan variabel CSS di [`public/css/tokens.css`](file:///home/dapp/Projects/Program_1/public/css/tokens.css) dan [`public/css/theme-control-room.css`](file:///home/dapp/Projects/Program_1/public/css/theme-control-room.css) dengan jaminan kontras **WCAG 2.1 AA (≥ 4.5:1)** di kedua tema:

### Light Mode (Default Operational Workspace)
- **Canvas & Surfaces:**
  - `--bg-app`: `#F4F6F9` (Cool Technical Alabaster — kanvas latar aplikasi)
  - `--bg-card`: `#FFFFFF` (Pure Surface — panel tabel, kartu KPI, modal)
  - `--bg-subtle`: `#EEF2F6` (Header tabel, bar kontrol, track segmented control)
  - `--bg-hover`: `#F1F5F9` (Hover baris tabel & item sekunder)
- **Sidebar & Brand Identity:**
  - `--sb-bg-start` / `--sb-bg-end`: `#072440` → `#051A30` (PLN Deep Navy)
  - `--blue` (Primary Interactive): `#005A9C` (Hover: `#00467A`) — Kontras `7.1:1` terhadap `#FFFFFF`
  - `--cyan` (Technical Accent): `#007A8C`
- **Typography Ink (WCAG AA/AAA Verified):**
  - `--text-main`: `#0F172A` (Slate 900 — Kontras `16.2:1` pada `#FFFFFF`, `14.8:1` pada `#F4F6F9`)
  - `--text-sub`: `#334155` (Slate 700 — Kontras `9.6:1` pada `#FFFFFF`)
  - `--text-muted`: `#475569` (Slate 600 — Kontras `7.5:1` pada `#FFFFFF`, `6.8:1` pada `#F4F6F9`)
- **Borders:**
  - `--border-color`: `#D8E0EA` (`1px` struktural tajam)
  - `--border-subtle`: `#E8EEF5` (`1px` pemisah baris tabel)
  - `--input-border`: `#CBD5E1`
- **Semantic Status Tokens (Sharp Technical Badges, Zero Pastel Card Wash):**
  - **Aktif / Aman (`ok`):** Teks `#065F46`, Background `#ECFDF5`, Border `#A7F3D0`, Dot `#10B981`
  - **Akan Expired / Warning (`warn`):** Teks `#92400E`, Background `#FFFBEB`, Border `#FDE68A`, Dot `#F59E0B`
  - **Expired / Danger (`bad`):** Teks `#991B1B`, Background `#FEF2F2`, Border `#FECACA`, Dot `#EF4444`
  - **Info / Proses (`info`):** Teks `#075985`, Background `#F0F9FF`, Border `#BAE6FD`, Dot `#0284C7`
  - **Role Manajemen (`role-manajemen`):** Teks `#0F4C5C`, Background `#ECFEFF`, Border `#A5F3FC` (Executive Deep Teal — bebas warna ungu/violet AI slop).

### Dark Mode (`[data-theme="dark"]` — Control Room Night Shift)
- **Canvas & Layered Surfaces:**
  - `--bg-app`: `#0D1117` (Deep Carbon Slate)
  - `--bg-card`: `#151B23` (Elevated Surface Layer 1)
  - `--bg-subtle`: `#1C2430` (Surface Layer 2 — Table Header & Segmented Track)
  - `--bg-hover`: `#212B3A` (Row Hover Surface)
- **Sidebar & Brand Identity:**
  - `--sb-bg-start` / `--sb-bg-end`: `#08111D` → `#050B14`
  - `--blue` (Primary Interactive): `#1F7AE0` (Hover: `#388BFD`)
  - `--cyan` (Technical Accent): `#38BDF8`
- **Typography Ink (WCAG AA/AAA Verified):**
  - `--text-main`: `#F0F6FC` (Kontras `15.4:1` pada `#151B23`)
  - `--text-sub`: `#CBD5E1` (Kontras `10.5:1` pada `#151B23`)
  - `--text-muted`: `#94A3B8` (Kontras `5.9:1` pada `#151B23`, `6.6:1` pada `#0D1117`)
- **Borders:**
  - `--border-color`: `#2A3441`
  - `--border-subtle`: `#1F2937`
  - `--input-border`: `#334155`

## Typography

- **Primary UI & Data Font (`--font-ui`):** `'IBM Plex Sans', 'Segoe UI', -apple-system, BlinkMacSystemFont, sans-serif`. Dipilih karena kejelasan karakter teknis, keterbacaan angka tinggi pada ukuran `12px–14px`, dan bebas dari kebosanan font template AI generik (`Inter`).
- **Technical Monospace Font (`--font-mono`):** `'IBM Plex Mono', 'SFMono-Regular', Consolas, monospace`. Wajib digunakan untuk NID Pegawai, Nomor Sertifikat, Resource Code, Level SKP, dan log sistem.
- **Aturan Wajib `tabular-nums`:**
  - `font-variant-numeric: tabular-nums` wajib diterapkan secara global pada seluruh elemen: `.kpi-num`, `.ac-num`, `.status`, `.badge`, `td`, `th`, `.pager`, `.donut-center`, `.bar-val`, serta setiap kolom tanggal, sisa hari, nomor urut, dan persentase.
- **Skala Tipografi & Batas Minimum (`12px` Floor):**
  - **Minimum Mutlak (`xs`):** `12px` (`0.75rem`) — Tidak boleh ada teks UI, label seksi sidebar, badge, atau catatan kaki di bawah `12px`.
  - **Data Tabel & Kontrol (`sm`):** `13px` (`0.8125rem`), `line-height: 1.45`.
  - **Body & Form Input (`base`):** `13.5px–14px`, `line-height: 1.5`.
  - **Judul Panel (`lg`):** `15px–16px`, `font-weight: 600`, `letter-spacing: -0.01em`.
  - **Judul Halaman Topbar (`xl`):** `17px–18px`, `font-weight: 600`, `letter-spacing: -0.015em`.
  - **Angka KPI Utama (`2xl`):** `22px–24px`, `font-weight: 700`, `font-variant-numeric: tabular-nums`.

## Layout

- **App Shell Grid:**
  - Sidebar kiri tetap (`244px` lebar pada desktop, dapat diciutkan menjadi `64px` mode ikon) + Area Konten fleksibel (`1fr`, `min-width: 0`).
  - Topbar kompak setinggi `52px` (`padding: 0 20px`) dengan pemisah bawah `1px solid var(--border-color)`.
  - Area kerja utama (`.content`) menggunakan `padding: 16px 20px` untuk memaksimalkan ruang vertikal bagi tabel data.
- **Prinsip *Above the Fold* (Paruh Atas Layar):**
  - Dilarang menampilkan *Double Header / Hero Banner* di bawah Topbar. Konteks halaman dan filter tahun disajikan dalam **Context Toolbar** satu baris (`36px` tinggi) di bagian atas view.
  - Pada Dashboard Utama & Eksekutif, tabel operasional krusial (*Sertifikat Segera Berakhir* dan *Kepatuhan per Unit Kerja*) langsung berada di bawah satu baris *KPI & Compliance Strip* sehingga terlihat tanpa perlu menggulir layar.
- **Proporsi Lebar Tabel:**
  - Tabel utama multi-kolom menggunakan lebar penuh panel dengan perataan kiri untuk teks, perataan tengah/kanan konsisten untuk tanggal/sisa hari/aksi, dan `tabular-nums`.
  - Tabel dengan sedikit kolom (3–4 kolom seperti *Pegawai Tanpa Kode Jabatan*, *Pegawai Terhapus*, atau *Data Pribadi*) menggunakan `table-layout: fixed` atau pembatasan proporsi kolom agar jarak antar kolom tetap rapat dan mudah dipindai.

## Elevation & Depth

- **Pendekatan *1px Hairline Structuralism*:**
  - Hierarki visual dibangun melalui kontras permukaan berlapis (`--bg-app` vs `--bg-card` vs `--bg-subtle`) dan garis batas tajam `1px solid var(--border-color)`.
  - Bayangan kartu (`--shadow-card`) sangat halus: `0 1px 2px rgba(15, 23, 42, 0.04)` di Light Mode dan `0 1px 3px rgba(0, 0, 0, 0.35)` di Dark Mode.
- **Larangan Efek Semu:**
  - **Dilarang keras** menggunakan *colored neon/dark glow* (`box-shadow: 0 0 8px #10b981` atau hover shadow berwarna mencolok).
  - **Dilarang keras** membungkus kartu di dalam kartu (*nested cards*). Sub-bagian di dalam panel (seperti *Aktivitas Terkini* atau *Hasil Scan Email*) menggunakan pemisah garis tipis (`border-top: 1px solid var(--border-color)`) tanpa membuat kotak ber-border baru di dalam kotak.

## Shapes

- **Panel & Modal Container:** `border-radius: 8px` (`--radius-lg`).
- **Interactive Buttons, Inputs, Selects & Segmented Track:** `border-radius: 6px` (`--radius-md`).
- **Status Badges, Role Tags, Technical Pills & Inner Segmented Items:** `border-radius: 4px` (`--radius-sm`).
- **Penghapusan *Pill Badge Obsession*:** Bentuk kapsul (`9999px`) hanya diizinkan untuk dot indikator lingkaran murni (`6px × 6px` atau `8px × 8px`). Badge status, tombol sinkronisasi cloud, toggle tema, dan badge role wajib menggunakan sudut tegas `4px` atau `6px`.

## Components

### 1. Interactive Buttons (`.btn`, `.btn-primary`, `.btn-outline`, `.btn-danger`, `.btn-icon`)
- **Anatomi:** Tinggi standar `32px` (`padding: 5px 12px`), `border-radius: 6px`, `font-size: 12.5px`, `font-weight: 600`, ikon SVG `14px`.
- **Perilaku:** Perubahan warna latar halus saat `:hover` tanpa lompatan vertikal (`transform: none`), serta `:focus-visible` dengan `outline: 2px solid var(--blue); outline-offset: 2px`.
- **Hierarki Toolbar:** Maksimal 1 tombol `.btn-primary` per grup aksi; aksi sekunder menggunakan `.btn-outline` dengan latar `--bg-card` dan border `1px solid var(--input-border)`.

### 2. Segmented Filter / View Switcher (`.segmented-control`)
- **Anatomi:** Kontainer grup berlatar `var(--bg-subtle)` dengan `padding: 3px`, `border-radius: 6px`, dan `border: 1px solid var(--border-color)`.
- **Item Tombol:** Tombol di dalamnya (`.seg-btn`) memiliki `border-radius: 4px`, `padding: 4px 10px`, `font-size: 12px`, `font-weight: 600`, `font-variant-numeric: tabular-nums`. Saat aktif atau dipilih, menggunakan latar `var(--bg-card)` dan border tipis. Digunakan untuk filter rentang pengingat email (`H-60`, `H-30`, `H-20`, `H-7`, `Expired`) dan pengubah tampilan.

### 3. Passive Status Badges (`.status`, `.badge-role`, `.badge-rc`, `.badge-lvl`)
- **Anatomi:** `display: inline-flex; align-items: center; gap: 5px; padding: 2px 7px; border-radius: 4px; font-size: 12px; font-weight: 600; font-variant-numeric: tabular-nums; border: 1px solid transparent;`.
- **Indikator Dot:** Menggunakan `::before` pseudo-element lingkaran `6px × 6px` berwarna semantik tajam (`#10B981`, `#F59E0B`, `#EF4444`, `#0284C7`) tanpa efek `box-shadow` glow.

### 4. Topbar Controls (Right Cluster)
- **Cloud Sync Status (`#cloudSyncIndicator`):** Indikator status inline minimalis tanpa border kapsul; menampilkan dot status `6px` + teks `12px` `var(--text-muted)` yang bersih dan hanya menampilkan latar tipis saat `:hover`.
- **Theme Toggle (`#themeToggleBtn`):** Icon button persegi `32px × 32px` (`border-radius: 6px`, `1px solid var(--border-color)`) dengan ikon Matahari/Bulan yang tajam (label teks disembunyikan secara visual menggunakan `.visually-hidden` untuk aksesibilitas dan kompatibilitas DOM).
- **Role Badge (`#roleBadge`):** Tag struktural `4px` radius dengan kode warna tegas per peran (`SUPERADMIN`, `ADMIN`, `MANAJEMEN`, `USER`).

### 5. Callouts & Administrative Panels (`.callout`, `.admin-reset-panel`)
- Menggunakan `border: 1px solid var(--border-color)` utuh di keempat sisi (`border-radius: 6px`) dengan ikon status di sebelah kiri—**tanpa pernah menggunakan `border-left: 4px solid ...` (`side-tab`)**.

## Do's and Don'ts

### Do's
- **Gunakan `tabular-nums` pada setiap angka:** Pastikan semua KPI, sisa hari, tanggal, nomor halaman, dan persentase sejajar secara vertikal.
- **Pertahankan kerapatan baris tabel operasional:** Gunakan tinggi baris kompak (`padding: 8px 12px`, `font-size: 13px`) dengan header `12px` yang tegas dan mudah dipindai.
- **Kelompokkan aksi dengan jelas:** Pisahkan Primary Action, Secondary Toolbar, dan Segmented Filter agar operator tidak mengalami kelelahan memilih tombol (*button soup*).
- **Jaga kontras WCAG AA di kedua mode:** Gunakan `#475569` untuk `--text-muted` di Light Mode dan `#94A3B8` di Dark Mode.

### Don'ts
- **JANGAN gunakan `border-left: 4px` (`side-tab`):** Dilarang menggunakan garis kiri tebal pada callout, toast, kartu KPI, atau zona bahaya.
- **JANGAN warnai seluruh kartu dengan warna pastel (*tinted pastel cards*):** Kartu KPI dan antrean prioritas wajib menggunakan permukaan netral `--bg-card` dengan dot/badge semantik yang presisi.
- **JANGAN buat *Double Header*:** Jika judul halaman sudah tampil di Topbar, jangan membuat banner kotak besar ber-judul sama di bawahnya.
- **JANGAN menduplikasi angka KPI di 4 tempat:** Satu metrik cukup ditampilkan satu kali secara tegas di dalam *KPI & Compliance Strip*.
- **JANGAN gunakan bentuk kapsul (`rounded-full`) untuk semua elemen:** Bedakan sudut tombol (`6px`), kontainer panel (`8px`), dan badge status (`4px`).
- **JANGAN gunakan teks di bawah `12px`:** Seluruh label, badge, dan teks bantuan wajib berukuran minimal `12px`.
