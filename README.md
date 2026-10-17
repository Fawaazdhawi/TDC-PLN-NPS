# Sistem Informasi Monitoring Pelatihan & Sertifikasi Pegawai — PT PLN Nusantara Power Services (Divisi TDC)

Repository utama proyek kerja praktik / magang **Tim Teknik Komputer ITS** di **PT PLN Nusantara Power Services (Divisi Training & Development Center / TDC)** di bawah bimbingan **Mas Risanto**.

---

## 🧭 Status Arsitektur Terkini (Fase 0–3, Oktober 2026)

**Stack:** FastAPI (MVC) · Neon PostgreSQL · Vercel (serverless + Cron harian 09.00–10.00 WIB) · frontend ES modules tanpa bundler.

| Area | Lokasi | Ringkasan |
| :--- | :--- | :--- |
| Halaman | `views/index.html` | Satu halaman, tanpa handler inline; semua klik lewat `data-action` |
| Gaya | `public/css/` | `tokens` → `components` → `theme-control-room` → `app` → `responsive` |
| Skrip | `public/js/` | `core/` (api, sesi, data, store, aksi) · `ui/` (modal, toast, tabel, grafik) · `features/` (per menu) · `utils/` |
| Migrasi DB | `migrations/` (Alembic) | Jalan otomatis sekali per proses (advisory lock); idempoten |
| PDF | tabel `dokumen` (BYTEA) | Berversi, dioptimalkan ≤ 500 KB, periode lama tidak pernah tertimpa |
| Pengingat | `services/email_service.py` | H-60 bulanan · H-30 mingguan · H-7 harian · expired tiap 30 hari s/d 90 hari; idempoten per periode |
| Audit | tabel `audit_log` | Semua perubahan data & akun, menu Pengingat Email (Admin) |

**Menjalankan lokal**
```bash
pip install -r requirements.txt
SEED_DEMO_DATA=1 uvicorn main:app --reload        # SQLite lokal + 4 akun demo (password: pln12345)
python run_all_tests.py                           # 10 tahap, terisolasi dari produksi
node --test tests/frontend/*.test.mjs             # unit test frontend
python scripts/generate_data_uji.py               # 23 berkas Excel/CSV + PDF dummy di data_uji/
python tests/e2e/smoke_playwright.py --base http://localhost:8000   # uji asap 4 peran (butuh Playwright)
```
Variabel lingkungan lengkap: lihat [`.env.example`](./.env.example).

---

## 👥 Pembagian Branch & Peran Tim (Sprint 4 Hari: Selasa – Jumat)

| Anggota Tim | Branch Git | Fokus & Tanggung Jawab Modul (Arsitektur MVC) | Panduan Khusus AGY |
| :--- | :--- | :--- | :--- |
| **1. Ahmad Dafa Salam (Dafa)** | `dev-dafa` | **Backend Core, Auth/RBAC 4 Aktor, Sertifikasi & Email Engine**<br>• `controllers/AuthController` & `RoleMiddleware` (4 Aktor: `admin`, `staff`, `manajemen`, `viewer`)<br>• `controllers/SertifikasiController` (Masa berlaku 3/5 Thn & Transaksi ACID History `riwayat_sertifikasi`)<br>• `services/FileIngestService` (Auto-rename PDF `{NID}_{Nama}_{Kode}_{Tahun}.pdf`)<br>• `controllers/EmailNotificationController` (SMTP $H-60$ & $H-30$ + CC Tim Perencanaan TDC) | [`PANDUAN_KHUSUS_DAFA_AGY.md`](./PANDUAN_KHUSUS_DAFA_AGY.md) |
| **2. Theo Kawalisa Pinem (Theo)** | `dev-theo` | **Database Engineer (8 Tabel MySQL), Master CRUD, & Bulk Import/Export**<br>• `database_schema.sql` & `config/`<br>• `models/` (8 Model Tabel MySQL 8.0)<br>• `controllers/JabatanController`, `PegawaiController`, `MasterSertifikasiController`<br>• `controllers/BulkImportController` (Download Template Excel Baku + Anti-Duplikat `[Nama + NID + Judul + Tahun]` + Export) | [`PANDUAN_KHUSUS_THEO_AGY.md`](./PANDUAN_KHUSUS_THEO_AGY.md) |
| **3. Muhammad Fawwaz Dhawi (Fawwaz)** | `dev-fawwaz` | **Frontend UI/UX, Executive Dashboard Manajemen, & QA Testing**<br>• `views/`, `public/css/`, `public/js/` (kini modular: `views/index.html` + `public/js/features/`)<br>• Fix Bug **Sticky Header Tabel** saat scroll & Sidebar 4 Role<br>• `views/manajemen/` (**Bar Chart & Oval/Donut Chart** Hijau–Kuning–Merah + Toggle **`"Lihat Detail"`**)<br>• Modal Perpanjangan & Lihat History PDF, Dropzone Import Excel, & End-to-End QA | [`PANDUAN_KHUSUS_FAWWAZ_AGY.md`](./PANDUAN_KHUSUS_FAWWAZ_AGY.md) |

---

## 📚 Dokumen Wajib Dibaca oleh Antigravity (AGY) Masing-Masing:
1. **[`00_KONTEKS_LENGKAP_TIM_AGY_PLN_NPS.md`](./00_KONTEKS_LENGKAP_TIM_AGY_PLN_NPS.md)** — Master Context hasil evaluasi Mas Risanto, 9 aturan bisnis wajib, dan kontrak JSON/API tim.
2. **[`TUTORIAL_GIT_KOLABORASI_TIM_AGY.md`](./TUTORIAL_GIT_KOLABORASI_TIM_AGY.md)** — Cara kerja bareng harian (Clone, pindah branch, Pull tiap pagi, Push tiap selesai fitur).
3. **[`Blueprint_Tracking_MVC_PLN_NPS.md`](./Blueprint_Tracking_MVC_PLN_NPS.md)** — Pemetaan `View -> Controller -> Model`, tabel *Before vs After UNESA*, dan jadwal Sprint 4 Hari (Selasa–Jumat).
4. **[`database_schema.sql`](./database_schema.sql)** — Skema DDL MySQL 8.0 untuk 8 tabel relasional beserta data awal (*seeder*).
5. **Folder [`diagram_aset/`](./diagram_aset/)** — Seluruh diagram Use Case (4 Aktor), ERD (8 Tabel), dan 4 Swimlane MVC berlatar putih bersih.

---

## 🚀 Cara Mulai Cepat untuk Theo & Fawwaz:
1. Buka terminal / Antigravity di laptop kalian, lalu clone repo ini:
   ```bash
   git clone <LINK_REPO_GITHUB_INI>
   cd <NAMA_FOLDER_REPO>
   ```
2. Pindah ke branch masing-masing:
   * **Theo:** `git checkout dev-theo`
   * **Fawwaz:** `git checkout dev-fawwaz`
   * **Dafa:** `git checkout dev-dafa`
3. Buka file panduan masing-masing (`PANDUAN_KHUSUS_THEO_AGY.md` atau `PANDUAN_KHUSUS_FAWWAZ_AGY.md`) dan **copy-paste Megaprompt** di dalamnya ke chat Antigravity kalian!
