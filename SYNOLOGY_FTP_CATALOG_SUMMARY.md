# 📊 LAPORAN LENGKAP AUDIT STRUKTUR ARSIP SYNOLOGY FTP (TDC PLN NPS)

- **Sumber Server:** Synology DSM File Station (`https://10.7.43.8:5001/`)
- **Root Directory:** `/FTP-TDC_WDC/sertifikat`
- **Total Direktori Terpeta:** **6.214 Subfolder**
- **Total Berkas Terdata:** **82.989 Berkas**
- **Berkas Katalog JSON:** [`synology_ftp_catalog.json`](file:///home/dapp/Projects/Program_1/synology_ftp_catalog.json) (28 MB)
- **Waktu Pemindaian:** 28 Oktober 2026, 12:04 WIB (Selesai dalam 3 menit 45 detik)

---

## 1. Rekapitulasi 11 Kategori Direktori Utama

| No | Kategori / Subfolder Utama | Jumlah Subfolder | Total Berkas | Keterangan & Karakteristik Data |
|---|---|---|---|---|
| 1 | **`Sertifikat-Sertifikasi`** | **2.533 folder** | **39.636 file** | **Fokus Utama Monitoring.** Berisi sertifikasi kompetensi (DJK ESDM, BNSP, Kemnaker K3) terorganisir per tahun (2016–2026) dan folder `OTHER`. |
| 2 | **`Sertifikat-Pelatihan`** | **2.711 folder** | **28.233 file** | **Data Pelatihan Non-Expired.** Pelatihan teknis internal Corpu, soft skills, sertifikat pelatihan ISO, dan diklat (2017–2026). |
| 3 | **`ARCHIVE`** | **827 folder** | **10.564 file** | Arsip data historis lama (tahun 2009–2016) termasuk scan fisik era PJBS lama. |
| 4 | **`Sertifikat-Unit-NP`** | **4 folder** | **1.227 file** | Rekap berkas per unit kerja pembangkit (misal *Sertif UP Rembang*). |
| 5 | **`@Belum Rapi`** | **30 folder** | **1.098 file** | Berkas mentah baru masuk (Agustus 2023, Mei 2024, Gada Utama, LCA). |
| 6 | **`Sertifikat-PJB`** | **46 folder** | **921 file** | Berkas masa transisi PJB (Juni 2022). |
| 7 | **`Sertifikat JSE`** | **19 folder** | **466 file** | Junior Supervisory Education per batch & unit (2020–2025). |
| 8 | **`Sertifikat Inovasi`** | **16 folder** | **433 file** | Piagam karya inovasi PLN NPS (Creatovation, SPKI Nasional). |
| 9 | **`Sertifikat UPK`** | **26 folder** | **390 file** | Uji Penyesuaian Kualifikasi per semester (2021–2025). |
| 10 | **`K3 PLTU Belitung`** | **1 folder** | **16 file** | Berkas spesifik K3 unit Belitung (Juli 2024). |
| 11 | **`Sertifikat-PJB-Rename`** | **1 folder** | **5 file** | Sampel rename Desember 2022. |
| | **TOTAL KESELURUHAN** | **6.214 folder** | **82.989 file** | |

---

## 2. Peta Distribusi Waktu Kategori Kunci: `Sertifikat-Sertifikasi`

Sesuai instruksi **Mas Risanto** (prioritaskan 3–5 tahun terakhir, yaitu 2021–2026):

```mermaid
pie title Distribusi Berkas Sertifikat-Sertifikasi (39.636 File)
    "Tahun 2021-2026 (Target Aktif)" : 16937
    "Arsip 2016-2020 (Legacy)" : 1288
    "Folder OTHER (Bundel & Arsip)" : 21411
```

* **Target Prioritas 5 Tahun Terakhir (Total: 16.937 Berkas):**
  * **2021:** 505 subfolder, **4.245 berkas** (didominasi SKTTK DJK ESDM per unit, Gardner/GI Level 3–5, LK3).
  * **2022:** 179 subfolder, **1.722 berkas** (Kemnaker K3 & Lisensi, OPLB3, Pemeliharaan Crane, Fan/Blower).
  * **2023:** 207 subfolder, **2.287 berkas** (DJK Batch 1–13 per unit PLTU Ampana/Amurang/Anggrek, BNSP Auditor Energi, K3 Listrik).
  * **2024:** 370 subfolder, **3.962 berkas** (SKTTK 22072024, dari Patra, Kemnaker SMK3, Crane, Turbin Uap Kelas 1).
  * **2025:** 313 subfolder, **3.047 berkas** (DJK 2025 per unit, SKM LCA, Ahli K3 Listrik, Operator Alat Berat).
  * **2026:** 130 subfolder, **1.674 berkas** (DJK 2026 per unit: PLTMG Nias, Maumere, Sumbawa, PLTU Banjarsari).
* **Arsip Historis 2016–2020:** 59 subfolder, **1.288 berkas**.
* **Folder `OTHER`:** 769 subfolder, **21.411 berkas** (berisi bundel raw scan dan subfolder bernama topik pelatihan/sertifikasi).

---

## 3. Temuan Pola Penamaan Berkas & Struktur Folder Riil

Dari penjelajahan menyeluruh, ditemukan 4 pola pengarsipan yang dipakai di Synology NAS:

1. **Pola Standard Terstruktur (Paling Modern - 2023–2026):**
   * Format: `!{NoReg}_{NamaPerusahaan}_{UnitPembangkit}.pdf` atau `{NID}_{NamaPegawai}_{Judul}.pdf`
   * *Contoh riil:*
     * `9516136TB_EDY NURDIANSYAH_AHLI MUDA K3 KONTRUKSI.pdf`
     * `!083_PT PLN Nusantara Power Services PLTMG Nias.pdf`
     * `!103_PT PLN Nusantara Power Services - PLTU Banjarsari.pdf`
2. **Pola Berkas Terpisah Kemnaker (Sertifikat vs Lisensi K3):**
   * Di folder-folder Kemnaker, berkas diarsipkan ke dua subfolder terpisah:
     * `.../K3 KESELAMATAN DAN KESEHATAN KERJA/KEMENKER/` (Sertifikat)
     * `.../K3 KESELAMATAN DAN KESEHATAN KERJA/LISENSI/` (Kartu Lisensi Fisik K3)
   * *Ini membuktikan 100% apa yang disampaikan Mas Risanto pada Diskusi 2!*
3. **Pola Bundel DJK ESDM per Unit Pembangkit:**
   * Di folder DJK, terdapat pengelompokan:
     * `1. Master Data Uji`
     * `2. Laporan Hasil Uji`
     * `3. Scan Sertifikat`
     * `4. Rekap Exel No sertifikat _ Registrasi`
4. **Pola Bundel Multi-Halaman Bolak-Balik:**
   * Ditemukan subfolder `Halaman Depan` dan `Halaman Belakang` untuk sertifikat yang discan terpisah sebelum ada tools `cert-slicer`.

---

## 4. Rekomendasi Alur Integrasi ke Web Monitoring TDC

1. **Zero-Storage Transfer (Katalog Metadata):**
   * Seluruh 82.989 data berkas sudah tersimpan strukturnya di `synology_ftp_catalog.json`.
   * Web Monitoring tidak perlu menyimpan 90 GB PDF fisik di cloud.
2. **Pipeline Ingest Bersama `cert-slicer` (Dafa):**
   * Ambil folder target aktif (2021–2026, $\sim 16.900$ berkas) secara bertahap.
   * Jalankan melalui `cert-slicer v3.0` lokal untuk OCR + pemisahan halaman + penambahan `Resource Code` dan `Level 1–9`.
   * Hasil akhir `manifest_slice.xlsx` + PDF terkompresi ($\sim 250\text{ KB}$) langsung di-import ke Web Monitoring TDC.
