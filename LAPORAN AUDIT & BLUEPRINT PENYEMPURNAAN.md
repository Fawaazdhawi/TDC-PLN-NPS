# 🚀 LAPORAN AUDIT & BLUEPRINT PENYEMPURNAAN SISTEM MONITORING PLN NPS TDC

> **Disusun oleh:** Principal Enterprise Software Architect, CISO & Senior Product Strategist
> 
> 
> **Target Sistem:** Sistem Informasi Terpadu Monitoring Sertifikasi & Pelatihan Pegawai — PT PLN Nusantara Power Services (Divisi TDC)
> 
> 
> **Tim Engineering:** Ahmad Dafa Salam (Backend Core & ACID), Theo Kawalisa Pinem (Database & Data Governance), Muhammad Fawwaz Dhawi (Frontend UI/UX & QA)
> 
> 

---

## 1. Executive Evaluation & Architecture Score

* **Skor Arsitektur Keseluruhan:** **78 / 100 (Production-Ready Prototype, Membutuhkan Hardening untuk Enterprise Scale)**
* **Evaluasi Kekuatan Sistem Saat Ini:**
* **Pemahaman Domain Regulasi Sangat Kuat:** Sistem telah memetakan secara presisi perbedaan aturan masa berlaku sertifikasi (3 tahun untuk DJK/LSP vs 5 tahun untuk Kemnaker/BNSP) serta memisahkan entitas pelatihan sebagai kompetensi melekat seumur hidup (`is_non_expired = 1`).


* **Desain Kearsipan Berbasis Transaksi ACID:** Mekanisme perpanjangan sertifikat tidak menimpa data lama, melainkan memindahkan rekaman periode sebelumnya ke tabel `riwayat_sertifikasi` untuk menjaga jejak audit historis.


* **Tata Kelola Anti-Duplikasi & Anti-Spam:** Validasi *bulk import* Excel menggunakan kunci komposit 4 parameter (`[NID + Nama Pegawai + Judul Sertifikasi + Tahun Perolehan]`) serta tabel `log_notifikasi_email` mencegah pengiriman email ganda dan memastikan tembusan (CC) otomatis ke `perencanaan.tdc@plnnusantarapower.co.id`.


* **Frontend Ringan & Responsif:** Pendekatan *Single Page Application (SPA)* berbasis Vanilla ES6+, variabel CSS korporat PLN (mode Terang/Gelap), dan grafik SVG murni memberikan waktu muat instan tanpa beban *dependency* NPM yang membengkak.




* **Celah / Risiko Terbesar yang Harus Segera Ditangani:**
* **Bug Runtime DOM `NullPointer` pada `renderDashboard()`:** Di dalam `index.html`, fungsi `renderDashboard()` mencoba mengisi `innerHTML` pada elemen `#kpiGrid`, `#chartJenis`, `#chartJenisLat`, `#chartStatus`, `#chartTrendSert`, dan `#chartTrendLat` yang sudah tidak ada di struktur HTML `#view-dashboard` (karena telah digantikan oleh `#mainDashKpiGrid`, `#mainDashBarChartWrap`, dan `#mainDashDonutChartWrap`). Hal ini memicu `TypeError: Cannot set properties of null (setting 'innerHTML')` yang menghentikan eksekusi fungsi sebelum `renderReminderTable()` dan `renderDashUploadTables()` selesai dijalankan saat inisialisasi awal.


* **Diskoneksi State Frontend vs Database Backend:** Sebagian besar operasi di `index.html` (termasuk `doLogin()`, `saveManual()`, `savePerpanjangan()`, dan inisialisasi data `genSertifikasi()`) masih memanipulasi *state* memori browser (`window.state`) secara lokal dan belum tersinkronisasi penuh dengan database PostgreSQL Neon melalui API.


* **Celah Keamanan Autentikasi & RBAC:** *Role Switcher* demo (`switchRoleDemo`) aktif di antarmuka utama tanpa validasi token JWT/sesi di sisi klien, pemanggilan `fetch()` belum menyertakan header `Authorization`, dan terdapat ketidakkonsistenan pengecekan role `'viewer'` vs `'person'` pada fungsi filter tabel.


* **Penyimpanan PDF Semu (Metadata Only):** Endpoint `POST /api/sertifikasi` dan `POST /api/sertifikasi/{id_sertifikasi}/renew` di `sertifikasi_controller.py` baru menerima parameter teks `nama_file_pdf: str` di dalam body JSON, bukan berkas biner PDF asli melalui `UploadFile` yang disimpan ke *Cloud Object Storage*.





---

## 2. Analisis Kelemahan (Gaps & Weaknesses) dan Solusi Konkret

### 2.1. Keamanan & Autentikasi (Security & Auth)

1. **Bypass Autentikasi di Frontend & Tidak Adanya Header Token pada `fetch()`:**
* **Temuan:** Fungsi `doLogin()` di `index.html` hanya mencocokkan NID terhadap array `state.pegawai` di memori browser tanpa memverifikasi *password* ke endpoint `POST /api/auth/login`. Selain itu, tombol *Quick Login* mengekspos kredensial di atribut `onclick` HTML (`admin123`, `staff123`, `viewer123`), dan pemanggilan `fetch()` pada fungsi hapus/impor tidak mengirimkan header `Authorization: Bearer <token>`.


* **Solusi:** Integrasikan `doLogin()` dengan `POST /api/auth/login`, simpan JWT pada `HttpOnly, Secure, SameSite=Strict` *cookie* (atau kelola melalui *wrapper* `apiFetch()`), dan sembunyikan `#demoRoleSwitch` jika aplikasi berjalan di *environment* `PRODUCTION`.


2. **Inkonsistensi Pengecekan Role `'viewer'` vs `'person'` (Risiko Kebocoran Data Antar-Pegawai):**
* **Temuan:** Di dalam `index.html`, fungsi `applyRole()` mendefinisikan `const isViewer = state.role==='viewer' || state.role==='person'`, tetapi fungsi `renderSertTable()`, `renderLatTable()`, `openPersonil()`, `getFilteredSertifikasiData()`, dan `getFilteredPelatihanData()` hanya memeriksa `const isPerson = state.role==='person'`. Akibatnya, pengguna dengan role `'viewer'` tidak terfilter saat fungsi-fungsi tersebut dipanggil di sisi klien.


* **Solusi:** Standarisasi seluruh pengecekan menggunakan fungsi *helper* tunggal `isViewerRole()`:
```javascript
function isViewerRole() {
  return state.role === 'viewer' || state.role === 'person';
}

```




3. **Kerentanan *Stored/DOM Cross-Site Scripting (XSS)* pada Render Tabel:**
* **Temuan:** Meskipun fungsi `escapeHtml()` sudah tersedia di `index.html`, beberapa *template literal* pada `renderSertTable()`, `renderLatTable()`, `renderPegTable()`, dan `renderMainDetailTable()` masih menyisipkan properti seperti `${s.nama}`, `${s.judul}`, dan `${p.unit}` secara langsung ke dalam `innerHTML` tanpa sanitasi. Jika file Excel yang diimpor mengandung *script* berbahaya pada kolom nama atau judul, *script* tersebut akan dieksekusi di browser Admin.


* **Solusi:** Bungkus seluruh variabel dinamis di dalam `escapeHtml(...)` sebelum dirender ke DOM.


4. **Ketidaksinkronan Kontrak Endpoint & Tipe Data ID antara Frontend dan Backend:**
* **Temuan:**
* Dokumen arsitektur mencantumkan `PUT /api/sertifikasi/{id}/perpanjang`, sedangkan `sertifikasi_controller.py` mengimplementasikan `POST /api/sertifikasi/{id_sertifikasi}/renew`.


* Dokumen arsitektur mencantumkan `POST /api/email/kirim-reminder` dan `GET /api/email/logs`, sedangkan `index.html` memanggil `/api/notifications/email/trigger-scan?force_resend=true` dan `/api/notifications/email/logs` serta memiliki *fallback* *hardcoded* ke `http://localhost:8000`.


* Di `index.html`, ID data lokal dibuat dengan преfiks string seperti `"SRT1"` atau `"PLT1"`, sementara fungsi `hapusSertifikasi(id)` menjalankan `const numId = parseInt(id, 10)` yang menghasilkan `NaN` untuk string berprefiks sehingga pemanggilan `DELETE /api/sertifikasi/{numId}` terlewati.




* **Solusi:** Gunakan integer ID murni dari PostgreSQL (`id_sertifikasi`, `id_pelatihan`, `id_pegawai`) di seluruh *state* frontend, hapus URL `http://localhost:8000` dari kode produksi, dan seragamkan rute endpoint API.



---

### 2.2. Kinerja & Skalabilitas Basis Data (Database & Neon Performance)

1. **Penggunaan Fallback List In-Memory pada Endpoint Produksi:**
* **Temuan:** Pada `sertifikasi_controller.py`, endpoint `GET /api/pelatihan` dan `GET /api/master-sertifikasi-options` masih mengambil data langsung dari variabel Python `FALLBACK_PELATIHAN_LIST` dan `FALLBACK_MASTER_SERTIFIKASI`. Pada arsitektur *serverless* Vercel, memori bersifat *ephemeral* (hilang saat *cold start* atau pergantian *instance*).


* **Solusi:** Pastikan seluruh operasi `GET`, `POST`, `PUT/POST renew`, dan `DELETE` membaca dan menulis langsung ke tabel PostgreSQL Neon melalui *session* SQLAlchemy 2.0.


2. **Risiko Kehilangan Jejak Audit akibat *Hard Delete* (`ON DELETE CASCADE`):**
* **Temuan:** Saat ini skema database menggunakan `ON DELETE CASCADE` pada tabel `pegawai`, `sertifikasi`, `riwayat_sertifikasi`, dan `pelatihan`, serta fitur hapus melakukan *hard delete* permanen. Dalam standar kepatuhan audit BUMN dan investigasi K3 ketenagalistrikan (DJK ESDM / Kemnaker), riwayat sertifikasi personil yang sudah mutasi/pensiun atau sertifikat yang dihapus tidak boleh hilang tanpa jejak.


* **Solusi:** Terapkan pola **Soft Delete** (`deleted_at TIMESTAMP NULL`, `deleted_by INT NULL`) ditambah tabel `audit_trail_logs` untuk mencatat setiap aksi mutasi/penghapusan data:
```sql
ALTER TABLE pegawai ADD COLUMN deleted_at TIMESTAMP WITH TIME ZONE DEFAULT NULL;
ALTER TABLE sertifikasi ADD COLUMN deleted_at TIMESTAMP WITH TIME ZONE DEFAULT NULL;
ALTER TABLE pelatihan ADD COLUMN deleted_at TIMESTAMP WITH TIME ZONE DEFAULT NULL;

CREATE TABLE audit_trail_logs (
    id_audit BIGSERIAL PRIMARY KEY,
    id_user INT REFERENCES users(id_user) ON DELETE SET NULL,
    table_name VARCHAR(64) NOT NULL,
    record_id VARCHAR(64) NOT NULL,
    action_type VARCHAR(16) NOT NULL, -- INSERT, UPDATE, RENEW, SOFT_DELETE, HARD_DELETE
    old_payload JSONB,
    new_payload JSONB,
    ip_address VARCHAR(45),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

```




3. **Kebutuhan *Server-Side Pagination* & *Composite Indexing*:**
* **Temuan:** Seluruh baris sertifikasi dan pelatihan saat ini dimuat sekaligus ke browser (`window.state`) dan difilter di sisi klien. Jika jumlah personil O&M pembangkit di seluruh unit PLN NPS mencapai ribuan pegawai dengan puluhan ribu sertifikat historis, *payload* JSON dan proses *rendering* DOM akan menjadi *bottleneck*.


* **Solusi:** Tambahkan indeks komposit pada PostgreSQL dan terapkan paginasi *server-side* (`page`, `page_size`, `search`, `status`, `tahun`) di FastAPI:
```sql
-- Optimasi pencarian status & masa berlaku untuk Dashboard dan Cron Reminder
CREATE INDEX idx_sertifikasi_exp_status ON sertifikasi (tgl_expired, status_masa_berlaku) WHERE deleted_at IS NULL;
-- Optimasi deduplikasi 4 parameter pada Bulk Import Excel
CREATE UNIQUE INDEX uq_sertifikasi_4param ON sertifikasi (id_pegawai, LOWER(judul_sertifikasi), tahun_sertifikasi) WHERE deleted_at IS NULL;

```





---

### 2.3. Keandalan Serverless & Scheduler Email (Vercel & Cron Reliability)

1. **Otomasi Penjadwalan Harian (07:30 WIB) dengan Vercel Cron Jobs:**
* **Temuan:** Antarmuka menampilkan jadwal scan otomatis harian pukul `07:30 WIB`, namun eksekusi pengiriman email masih bergantung pada pemicu manual atau membutuhkan *cron webhook* eksternal serta berisiko terkena batas *timeout* fungsi *serverless* Vercel jika mengirim ratusan email via SMTP secara sekuensial.


* **Solusi:**
1. Konfigurasikan **Vercel Cron Jobs** di `vercel.json` untuk memanggil endpoint internal setiap pukul 00:30 UTC (07:30 WIB) dengan proteksi header `CRON_SECRET`.
2. Gunakan pengiriman *batch asynchronous* (`asyncio.gather` dengan *semaphore* atau integrasi *transactional email API* / *queue* seperti Upstash QStash) agar tidak melampaui batas waktu eksekusi Vercel Serverless.


```json
{
  "crons": [
    {
      "path": "/api/notifications/email/cron-daily",
      "schedule": "30 0 * * *"
    }
  ]
}

```




2. **Penyimpanan Berkas PDF & Outbox Email pada *Ephemeral Filesystem* Vercel:**
* **Temuan:** Arsitektur saat ini mencatat *fallback* penyimpanan email di `storage/email_outbox/*.html` dan penyimpanan PDF di sistem berkas lokal / *blob* memori browser. Di lingkungan Vercel Serverless, *filesystem* bersifat *read-only* (kecuali `/tmp` yang akan terhapus setelah fungsi selesai dieksekusi).


* **Solusi:** Gunakan **Cloudflare R2** atau **AWS S3 (`ap-southeast-1`)** dengan mekanisme **Presigned URL**. Saat pengguna mengunggah PDF, backend menghasilkan *Presigned PUT URL* (atau mengunggah *stream* `UploadFile` langsung ke S3/R2) dan menyimpan *object key* dengan nama terstandar `<NID>_<Nama>_<Kode/Judul>_<Tahun>.pdf` di kolom `file_pdf_path`.





---

### 2.4. Pengalaman Pengguna (UI/UX & Accessibility)

1. **Perbaikan Bug `TypeError` pada `renderDashboard()` dan Dropdown Role Switcher:**
* **Temuan:**
* Di `index.html`, fungsi `renderDashboard()` gagal mengeksekusi `renderReminderTable()` pada pemuatan awal karena tertahan oleh `document.getElementById('kpiGrid').innerHTML` yang bernilai `null`.


* Dropdown `#demoRoleSwitch` di Topbar hanya menampilkan 3 opsi (`admin`, `staff`, `viewer`) dan belum menyertakan opsi `<option value="manajemen">Manajemen (Executive View)</option>`, padahal sistem mendukung 4 role aktor dan fungsi `switchRoleDemo()` sudah menyiapkan logika untuk `'manajemen'`.




* **Solusi:** Tambahkan *null-guard* (`if (el)`) atau hapus kode warisan (*dead code*) di `renderDashboard()`, serta tambahkan opsi `manajemen` pada `#demoRoleSwitch` dan tombol *Quick Login*.


2. **Penyempurnaan Alur Kerja (*Workflow*) Export Excel & Indikator *Loading*:**
* **Temuan:** Saat ini tombol `Export Excel` pada tab Sertifikasi dan Pelatihan mewajibkan pengguna mencentang minimal satu baris terlebih dahulu; jika belum ada yang dicentang, muncul `alert()` penolakan. Bagi staf operasional yang ingin mengunduh seluruh hasil filter secara cepat, keharusan mengklik *Select All* terlebih dahulu menambah langkah kerja. Selain itu, penggunaan `window.alert()` dan `window.confirm()` bawaan browser terasa kurang modern dibandingkan desain UI aplikasi yang sudah sangat rapi.


* **Solusi:**
* Jika `state.selected.size > 0`, ekspor hanya baris yang dicentang (*Selective Export*); jika `state.selected.size === 0`, tawarkan konfirmasi untuk langsung mengekspor seluruh data yang sesuai dengan filter aktif saat ini.
* Gantikan `alert()` dan `confirm()` bawaan browser dengan komponen **Toast Notification** dan **Custom Confirmation Modal** bertema PLN.





---

## 3. Rekomendasi Fitur Baru & Inovasi Tingkat Lanjut (Future Enterprise Roadmap)

1. **AI Document Intelligence (OCR Auto-Extractor Sertifikat PDF):**
* **Alasan Bisnis:** Staf TDC sering menghabiskan banyak waktu untuk mengetik ulang Nomor Sertifikat, Tanggal Terbit, Kode Sertifikasi, dan Lembaga Penerbit dari ratusan file hasil scan PDF.


* **Arsitektur & Cara Kerja:** Saat staf menjatuhkan (*drag & drop*) file PDF sertifikat ke modal unggah, backend mengirim halaman pertama PDF ke **Gemini 2.5 Flash Vision API**. Model AI secara otomatis mengekstrak `nomor_sertifikat`, `nama_lengkap`, `tgl_terbit`, `lembaga_penerbit` (DJK ESDM / Kemnaker / BNSP), dan mencocokkannya dengan `master_jenis_sertifikasi` untuk mengisi otomatis (*auto-fill*) seluruh kolom formulir dalam waktu < 2 detik.


2. **Integrasi Omnichannel WhatsApp Business API & Microsoft Teams Webhook:**
* **Alasan Bisnis:** Personil teknis lapangan (operator boiler, teknisi turbin di PLTU/PLTG) jarang membuka email korporat setiap jam, sehingga peringatan mendesak `H-30` atau `H-7` berisiko terlewat.


* **Arsitektur & Cara Kerja:** Selain mengirim email SMTP dengan CC ke `perencanaan.tdc@plnnusantarapower.co.id`, *scheduler* H-60/H-30/H-7 juga mengirimkan pesan terenkripsi melalui **WhatsApp Official Business API** ke nomor ponsel pegawai serta mengirimkan kartu ringkasan mingguan (*Adaptive Card*) ke kanal **Microsoft Teams Divisi TDC**.




3. **Integrasi Corporate Single Sign-On (SSO) PLN (Microsoft Entra ID / Azure AD OIDC) & HRIS SAP Sync:**
* **Alasan Bisnis:** Menghilangkan pengelolaan *password* terpisah dan memastikan data mutasi jabatan/unit kerja pegawai selalu sinkron dengan sistem HR pusat PLN.


* **Arsitektur & Cara Kerja:** Gunakan protokol **OAuth2 / OpenID Connect (OIDC)** dengan Microsoft Entra ID korporat (`@plnnusantarapower.co.id`). Tambahkan *webhook* sinkronisasi harian dengan SAP HRIS PLN untuk memperbarui status aktif pegawai (`status_aktif`), mutasi `unit_kerja`, dan `id_jabatan` secara otomatis.




4. **Skill Matrix & Gap Analysis Readiness Map per Unit Pembangkit:**
* **Alasan Bisnis:** Manajemen membutuhkan visibilitas kesiapan kompetensi per unit pembangkit (misal: Unit Pembangkitan Gresik vs Kantor Pusat) guna mencegah risiko pencabutan Sertifikat Laik Operasi (SLO).


* **Arsitektur & Cara Kerja:** Tambahkan matriks *Heatmap* pada Dashboard Eksekutif yang memetakan `Unit Kerja x Jenis Kompetensi Wajib`. Jika suatu unit pembangkit hanya memiliki 1 teknisi bersertifikat aktif yang akan *expired* dalam 30 hari tanpa adanya personil cadangan (*backup*), sistem otomatis menandai unit tersebut sebagai **High Operational Risk (SLO Alert)**.


5. **QR Code Digital Verification & Sertifikat Wallet Pegawai:**
* **Alasan Bisnis:** Saat inspeksi lapangan oleh pengawas K3 atau auditor DJK ESDM, teknisi membutuhkan bukti keaslian sertifikat secara cepat di lokasi pembangkit.


* **Arsitektur & Cara Kerja:** Pada halaman `Data Pribadi Saya` (`#view-dataPribadi`), sediakan fitur **Digital Competency ID Card** lengkap dengan kode QR terenkripsi (HMAC-SHA256). Ketika dipindai oleh pengawas lapangan, QR tersebut membuka halaman verifikasi resmi PLN NPS TDC yang menampilkan status validitas sertifikat secara *real-time*.





---

## 4. Rencana Eksekusi Teknis (Step-by-Step Implementation Guide)

Panduan implementasi berikut dirancang agar dapat langsung dieksekusi secara bertahap oleh **Antigravity / Lead Engineer (Dafa, Theo, dan Fawwaz)**:

### 🛠️ Sprint 1 (Quick Wins — Bugfix DOM, Sinkronisasi Kontrak API, & Security Hardening)

#### Tugas 1A (Fawwaz - `index.html`): Perbaiki Crash `renderDashboard()`, Role `'viewer'`, dan Opsi Role Switcher

Ganti fungsi `renderDashboard()` dan tambahkan *helper* `isViewerRole()` di `index.html`:

```javascript
// 1. Helper konsisten untuk role Viewer
function isViewerRole() {
  return state.role === 'viewer' || state.role === 'person';
}

// 2. Perbaikan renderDashboard() dengan Null-Safe Guard agar tidak crash di tengah jalan
function renderDashboard() {
  renderMainExecutiveCharts();
  renderReminderTable();
  renderDashUploadTables();
  renderKpiSert();
  renderKpiLat();

  // Null-safe guard untuk elemen chart sekunder jika diaktifkan di DOM
  const kpiGridEl = document.getElementById('kpiGrid');
  if (!kpiGridEl) return;

  const isViewer = isViewerRole();
  const active = isViewer && state.currentUser
    ? state.sertifikasi.filter(s => !s.is_history && s.nid === state.currentUser.nid)
    : state.sertifikasi.filter(s => !s.is_history);
  const pelatihanScope = isViewer && state.currentUser
    ? state.pelatihan.filter(l => l.nid === state.currentUser.nid)
    : state.pelatihan;
  const statusCounts = { Aktif: 0, "Akan Expired": 0, Expired: 0 };
  active.forEach(s => statusCounts[certStatus(s)]++);

  const chartJenisEl = document.getElementById('chartJenis');
  if (chartJenisEl) chartJenisEl.innerHTML = renderBarChart(active, 'jenis_kompetensi');
  const chartJenisLatEl = document.getElementById('chartJenisLat');
  if (chartJenisLatEl) chartJenisLatEl.innerHTML = renderBarChart(pelatihanScope, 'jenis_kompetensi');
  const chartTrendSertEl = document.getElementById('chartTrendSert');
  if (chartTrendSertEl) chartTrendSertEl.innerHTML = renderTrendLineChart('sertifikasi');
  const chartTrendLatEl = document.getElementById('chartTrendLat');
  if (chartTrendLatEl) chartTrendLatEl.innerHTML = renderTrendLineChart('pelatihan');
}

```

Tambahkan juga opsi `manajemen` pada `#demoRoleSwitch` di `index.html`:

```html
<select id="demoRoleSwitch" onchange="switchRoleDemo(this.value)">
  <option value="admin">Admin TDC (Super Admin)</option>
  <option value="staff">Staff TDC (Operasional)</option>
  <option value="manajemen">Manajemen (Executive View)</option>
  <option value="viewer">Viewer (Pegawai Biasa)</option>
</select>

```

#### Tugas 1B (Dafa - `sertifikasi_controller.py` & `index.html`): Standarisasi Wrapper `apiFetch` dengan JWT & Perbaikan HTTP Status Code

Tambahkan *helper* `apiFetch` di `index.html` agar setiap request ke backend menyertakan token autentikasi dan tidak memanggil `localhost:8000` di produksi:

```javascript
async function apiFetch(path, options = {}) {
  const token = sessionStorage.getItem('pln_tdc_access_token');
  const headers = new Headers(options.headers || {});
  if (token) {
    headers.set('Authorization', `Bearer ${token}`);
  }
  if (!(options.body instanceof FormData) && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json');
  }
  const response = await fetch(path, { ...options, headers });
  if (response.status === 401) {
    doLogout();
    throw new Error('Sesi telah berakhir. Silakan login kembali.');
  }
  return response;
}

```

Di `sertifikasi_controller.py`, gunakan `HTTPException` dengan kode status yang tepat (`404 Not Found`) serta tambahkan alias endpoint agar kompatibel dengan dokumentasi (`PUT /sertifikasi/{id}/perpanjang` & `POST /sertifikasi/{id}/renew`):

```python
from fastapi import APIRouter, Depends, HTTPException, status

@router.delete("/sertifikasi/{id_sertifikasi}", summary="Hapus Data Sertifikasi (Admin Only)")
def delete_sertifikasi_endpoint(
    id_sertifikasi: int,
    current_user: Dict[str, Any] = Depends(require_admin)
) -> Dict[str, Any]:
    success = delete_sertifikasi(id_sertifikasi)
    if not success:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Sertifikasi ID {id_sertifikasi} tidak ditemukan."
        )
    return {
        "status": "success",
        "message": f"Data sertifikasi ID {id_sertifikasi} dan riwayat terkait berhasil dihapus.",
        "id_sertifikasi": id_sertifikasi
    }

```

---

### 📦 Sprint 2 (Scalability, Soft Delete Audit Trail, & Cloud Object Storage PDF)

#### Tugas 2A (Theo - Database Migration): Implementasi Soft Delete & Server-Side Pagination

1. Jalankan migrasi SQL pada Neon PostgreSQL untuk menambahkan kolom `deleted_at`, `deleted_by`, dan tabel `audit_trail_logs`.
2. Perbarui *query* di `services/sertifikasi_service.py` agar selalu menyertakan filter `WHERE deleted_at IS NULL` dan mendukung parameter paginasi:

```python
@router.get("/sertifikasi", summary="Daftar Sertifikasi Aktif dengan Server-Side Pagination")
def get_sertifikasi_list(
    id_pegawai: Optional[int] = None,
    status_masa_berlaku: Optional[str] = None,
    search: Optional[str] = None,
    tahun: Optional[int] = None,
    page: int = 1,
    page_size: int = 50,
    current_user: Dict[str, Any] = Depends(require_any_authenticated)
) -> Dict[str, Any]:
    if current_user.get("role") == "viewer":
        id_pegawai = int(current_user["id_pegawai"])

    result = list_all_sertifikasi_paginated(
        filter_id_pegawai=id_pegawai,
        filter_status=status_masa_berlaku,
        search=search,
        tahun=tahun,
        page=max(1, page),
        page_size=min(200, max(1, page_size))
    )
    return {
        "status": "success",
        "total": result["total"],
        "page": page,
        "page_size": page_size,
        "data": result["items"]
    }

```

#### Tugas 2B (Dafa - Storage Service): Integrasi Upload PDF Asli ke S3 / Cloudflare R2

Ubah endpoint `POST /api/sertifikasi` untuk mendukung unggahan berkas PDF atau menyediakan endpoint pembuatan *Presigned URL* S3/R2 dengan validasi tipe MIME `application/pdf` dan batas ukuran berkas (maks. 10 MB):

```python
import boto3
from botocore.config import Config
import os

def generate_pdf_presigned_upload_url(nid: str, nama: str, kode: str, tahun: int) -> Dict[str, str]:
    safe_nama = "".join(c if c.isalnum() else "_" for c in nama.strip())
    safe_kode = "".join(c if c.isalnum() or c in "-_" else "_" for c in kode.strip())
    object_key = f"sertifikat/{tahun}/{nid}_{safe_nama}_{safe_kode}_{tahun}.pdf"

    s3_client = boto3.client(
        "s3",
        endpoint_url=os.environ.get("S3_ENDPOINT_URL"),
        aws_access_key_id=os.environ.get("S3_ACCESS_KEY_ID"),
        aws_secret_access_key=os.environ.get("S3_SECRET_ACCESS_KEY"),
        config=Config(signature_version="s3v4"),
        region_name=os.environ.get("S3_REGION", "ap-southeast-1")
    )
    upload_url = s3_client.generate_presigned_url(
        ClientMethod="put_object",
        Params={
            "Bucket": os.environ.get("S3_BUCKET_NAME", "pln-nps-tdc-certs"),
            "Key": object_key,
            "ContentType": "application/pdf"
        },
        ExpiresIn=600
    )
    return {"upload_url": upload_url, "file_pdf_path": object_key}

```

---

### 🤖 Sprint 3 (Enterprise Integration — Automated Cron, AI OCR Slicer, & Corporate SSO)

#### Tugas 3A (Dafa): Endpoint Otomatis Vercel Cron Job dengan Proteksi `CRON_SECRET`

Tambahkan endpoint khusus untuk dijalankan otomatis oleh Vercel Cron setiap pukul 07:30 WIB tanpa memerlukan pemicu manual:

```python
from fastapi import Header, HTTPException
import os

@router.get("/notifications/email/cron-daily", summary="Trigger Otomatis Harian via Vercel Cron (07:30 WIB)")
async def run_daily_cron_reminder(
    authorization: Optional[str] = Header(default=None)
) -> Dict[str, Any]:
    expected_secret = f"Bearer {os.environ.get('CRON_SECRET', '')}"
    if not os.environ.get("CRON_SECRET") or authorization != expected_secret:
        raise HTTPException(status_code=401, detail="Unauthorized Cron Trigger")

    # Memindai sertifikat H-60, H-30, H-7, dan EXPIRED yang belum tercatat di log_notifikasi_email
    dispatch_summary = await scan_and_dispatch_scheduled_reminders()
    return {
        "status": "success",
        "schedule": "07:30 WIB",
        "cc_enforced": "perencanaan.tdc@plnnusantarapower.co.id",
        "summary": dispatch_summary
    }

```

#### Tugas 3B (Dafa & Fawwaz): Endpoint AI OCR Slicer untuk Auto-Fill Form Sertifikat

Tambahkan endpoint `POST /api/sertifikasi/ocr-extract` yang menerima unggahan PDF/Gambar sertifikat, mengekstrak metadata menggunakan LLM Vision secara terstruktur (Pydantic Schema), dan mengembalikan hasilnya ke modal `#overlay` di `index.html` untuk mengisi otomatis kolom `fNid`, `fJudul`, `fJenisSert`, `fKodeSert`, dan `fTgl`.