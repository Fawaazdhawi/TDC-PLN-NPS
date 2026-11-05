<!-- impeccable:product-schema 1 -->
# PLN NPS TDC — Monitoring Sertifikasi & Pelatihan

Platform: web

## Users

- **Staf & Admin Operasional TDC (Training & Development Center):** Operator harian yang memantau ribuan masa berlaku sertifikat kompetensi & lisensi K3, memproses bulk import Excel & pencocokan arsip PDF dari Synology NAS/FTP (82.989 file), menjalankan audit tagihan VO (Variation Order), memperbarui jadwal pelatihan mingguan, serta mengirim pengingat email jatuh tempo (H-60 s/d Expired).
- **Manajemen Eksekutif (VP, Manajer TDC, Manajer Unit Pembangkit):** Pemangku keputusan yang membaca ringkasan kepatuhan sertifikasi per unit kerja (PLTU, PLTGU, PLTD, Kantor Pusat) dan memantau risiko sertifikat kedaluwarsa secara cepat tanpa gangguan visual.
- **Pegawai / Personil Pembangkit (User):** Teknisi, operator, dan staf unit pembangkit PT PLN Nusantara Power Services yang memeriksa daftar sertifikat, riwayat pelatihan, status masa berlaku, dan mengunduh dokumen PDF kompetensi pribadinya.

## Product Purpose

Menggantikan pelacakan spreadsheet manual dan arsip tersebar di Divisi TDC PT PLN Nusantara Power Services dengan satu konsol kontrol operasional terpusat yang memantau masa berlaku sertifikasi kompetensi, memvalidasi kepatuhan tiap unit pembangkit, mengotomasi rekonsiliasi data Ellipse SDM & arsip FTP, serta mengirimkan peringatan dini sebelum lisensi teknis kedaluwarsa.

## Positioning

- **Category:** Enterprise Internal Operations & Compliance Control Console (Industrial Energy / Power Generation).
- **Surface Mode:** **`Operate`** — Prioritas mutlak pada *scanability* tinggi, kepadatan informasi yang efisien (*high-density operational workspace*), hierarki tabel yang tegas, angka berjajar presisi (`tabular-nums`), dan nol dekorasi mubazir.
- **Design Benchmark:** Linear (ketajaman border `1px` dan navigasi padat), Retool / Stripe Dashboard (tata letak data-first, pemisahan tegas antara tombol aksi, filter segmented, dan indikator status pasif).
- **Anti-Positioning:** Bukan landing page pemasaran, bukan template dashboard SaaS generik penuh kartu pastel warna-warni, bukan aplikasi konsumen yang menduplikasi 1 angka metrik menjadi 4 grafik dekoratif.

## Operating Context

- Digunakan setiap hari kerja di ruang kontrol/kantor Divisi TDC dan unit pembangkit pada layar desktop/laptop (1366×768 hingga 1920×1080) dalam kondisi pencahayaan kantor terang (Light Mode) maupun ruang kerja redup (Dark Mode).
- Operator sering membandingkan ratusan baris sertifikat, nomor NID, kode jabatan (Resource Code & SKP Level 1–9), tanggal kedaluwarsa, serta sisa hari secara berdampingan dengan file Excel dan WhatsApp.
- Kecepatan pemindaian mata (*visual scanning*) atas kolom tanggal, sisa hari, dan status kepatuhan unit menentukan kecepatan tindak lanjut perpanjangan sertifikat.

## Capabilities and Constraints

- **Stack:** Vanilla JavaScript ES Modules (`public/js/`), CSS Custom Properties (`public/css/`), HTML5 Single-Page Application (`views/index.html`), dengan backend FastAPI + SQLAlchemy + PostgreSQL.
- **Architectural Invariants:**
  - Seluruh interaksi DOM menggunakan delegasi event deklaratif (`data-action`, `data-change`, `data-input`, `data-enter`) tanpa inline event handler (`onclick`, `onchange`, dll.).
  - Mendukung sinkronisasi real-time/cloud (`#cloudSyncIndicator`), ekspor/impor multi-format Excel (SheetJS), pemindaian massal WhatsApp/Excel, dan pratinjau PDF terintegrasi.
  - Wajib mendukung penuh **Light Mode** (default korporat bersih) dan **Dark Mode** (`[data-theme="dark"]`) dengan kontras teks memenuhi standar WCAG AA (≥ 4.5:1 untuk teks UI/tabel dan ≥ 7:1 untuk metrik utama).

## Brand Commitments

- **Identitas Korporat PT PLN Nusantara Power Services:** Mempertahankan wibawa korporat BUMN ketenagalistrikan melalui **PLN Deep Navy** (`#072440` / `#0B1526`) yang presisi pada sidebar navigasi, **PLN Corporate Blue** (`#005A9C` / `#2584C6`) untuk aksi utama, dan **Electric Cyan** (`#007A8C` / `#38BDF8`) sebagai aksen teknis terpilih.
- **Permukaan Netral Bersih:** Kanvas kerja utama dan kartu menggunakan permukaan netral bersih (`#F4F6F9` & `#FFFFFF` di Light Mode; `#0D1117` & `#151B23` di Dark Mode). Warna semantik (Merah, Amber, Hijau, Biru) hanya digunakan secara terukur pada dot indikator dan badge status ber-radius tajam, tidak pernah mewarnai seluruh latar kartu menjadi pelangi pastel.

## Evidence on Hand

- Umpan balik langsung dari supervisor/atasan Divisi TDC yang mengkritik ciri khas "AI Slop / AI-generated template":
  1. Duplikasi angka/metrik yang sama hingga 4 kali di satu layar Dashboard (kartu pastel, kartu KPI putih, bar chart, donut chart).
  2. *Double Header / Hero Card* di dalam aplikasi (judul sudah ada di Topbar, tetapi diulang lagi dengan banner kotak besar di bawahnya).
  3. Penggunaan garis tebal di kiri kartu (`border-left: 4px solid ...` / `side-tab`).
  4. Kartu KPI dan banner berlatar warna pastel penuh (*tinted pastel cards*).
  5. Obsesi bentuk kapsul (`rounded-full` / `999px`) yang membuat tombol, toggle, dan badge status tampak seragam dan membingungkan.
  6. *Button Soup* pada halaman Pengingat Email (deretan tombol aksi dan tombol pratinjau template berjejer tanpa hierarki).
  7. Tabel renggang pada tabel berkolom sedikit serta kotak dengan border bertumpuk (*nested cards*) pada bagian Aktivitas Terkini.

## Product Principles

1. **Satu Metrik, Satu Representasi Tegas (Zero Redundancy):** Jangan pernah menampilkan angka yang sama dalam 3–4 komponen berbeda di layar yang sama. Gabungkan indikator aksi prioritas, metrik KPI, dan proporsi kepatuhan ke dalam satu *KPI & Compliance Strip* yang padat sehingga tabel operasional utama langsung terlihat di paruh atas layar (*above the fold*).
2. **Anatomi Komponen yang Tidak Pernah Tertukar:**
   - **Button (Interaktif):** Sudut `6px`, border tegas `1px` atau warna solid primer, tinggi konsisten `32px–34px`, memiliki *hover* dan *focus ring* jelas.
   - **Segmented Control / Filter Tabs (Pengubah Tampilan):** Track grup berlatar `--bg-subtle` (`6px` radius) dengan item aktif berlatar `--bg-card` (`4px` radius).
   - **Status Badge (Indikator Pasif):** Sudut teknis `4px` (bukan kapsul `rounded-full`), dilengkapi dot semantik `6px`, teks `12px` `tabular-nums`, tanpa efek tombol.
3. **Presisi Numerik & Ketajaman Tabel (`tabular-nums`):** Seluruh angka KPI, nomor sertifikat, NID, kode jabatan, tanggal, sisa hari, dan persentase wajib menggunakan `font-variant-numeric: tabular-nums` dan perataan kolom yang konsisten agar ratusan baris dapat dipindai secara vertikal tanpa distorsi.
4. **Permukaan Tenang, Sinyal Tajam:** Hindari kartu di dalam kartu (*nested cards*), efek bersinar (*neon/dark glow*), garis samping `border-left: 4px`, dan latar pastel penuh. Biarkan data sertifikasi dan status kedaluwarsa berbicara melalui tipografi tajam dan kontras permukaan berlapis.

## Accessibility & Inclusion

- **Standar Kontras:** Wajib memenuhi minimal **WCAG 2.1 AA** (rasio kontras ≥ 4.5:1 untuk seluruh teks body, label form, header tabel, dan teks sekunder `--text-muted` terhadap permukaan baik di Light Mode maupun Dark Mode).
- **Batas Bawah Ukuran Teks:** Tidak boleh ada teks fungsional, label navigasi, atau badge di bawah **`12px` (`0.75rem`)**.
- **Navigasi Keyboard & Reduced Motion:** Seluruh elemen interaktif memiliki `:focus-visible` ring yang jelas dan menghormati `prefers-reduced-motion: reduce` tanpa mematikan transisi opasitas secara kasar.
