# GRAND PLAN & HANDOFF BLUEPRINT — PERBAIKAN UI PRESISI + DUAL-MODE AI CHATBOT & AGENT (OMNIROUTE + GEMINI 3.5 FLASH-LITE BYOK)

- **Workspace Target (TUNGGAL):** `/home/dapp/Projects/Program_1_Terpadu` (`http://127.0.0.1:8602`)
- **Database Aktif:** Neon PostgreSQL (`public.*` & `reservasi.*`)
- **Port MASP Wajib (Antigravity):** Binding server lokal wajib memakai port yang dialokasikan (`8602` / range sesuai profil AGY). Jangan mengubah folder cadangan `/home/dapp/Projects/Program_1` maupun `/home/dapp/Projects/plntdc-reservasiruangan`.

---

## RINGKASAN MISI DI CONVERSATION BARU

1. **Perbaikan UI/UX Portal Utama (`views/reservasi/index.html`) & Control Room (`views/reservasi/dashboard.html`) + Cek Layar Kecil `/monitoring` (`views/index.html`):**
   - Mengembalikan & memperjelas efek interaktif kursor elektrik PLN (`#pln-grid-field`) di seluruh halaman agar responsif dan hidup saat kursor bergerak maupun klik, namun tetap bersih.
   - Overhaul total Sidebar / Navigation Drawer utama Manajemen TDC (`views/reservasi/index.html` L3800–3866) serta sinkronisasi visual sidebar Control Room (`views/reservasi/dashboard.html` L1194–1350): highlight aktif sesuai section/view saat ini, pembagian grup & label kategori bernomor, pemisah struktural tegas, dan permukaan biru-es non-putih polos.
   - **Zero-Gradient Policy (Hapus 100% Gradasi Warna "AI Slop"):** Eliminasi seluruh `linear-gradient` / `radial-gradient` dekoratif pada `views/reservasi/index.html` (48 kemunculan terdeteksi), `views/reservasi/dashboard.html` (L400), dan `views/verify_certificate.html` (4 kemunculan), diganti dengan *Swiss Architectural Flat Tonal Layering* (warna solid terkurasi, kontras batas 1px–2px, aksen kuning PLN `#FFCC00` solid).
   - Cek & haluskan tampilan responsif layar sempit pada `/monitoring` (`views/index.html`) agar daftar sertifikat & sub-menu tetap mudah diklik di layar kecil.

2. **Pengembangan Fitur Besar Baru: Dual-Mode Contextual AI Chatbot & Autonomous Agent (Provider-Agnostic: Omniroute + Gemini 3.5 Flash-Lite BYOK):**
   - Membangun asisten AI **TDC Copilot** terintegrasi di ketiga portal (`/` Portal Publik, `/dashboard` Control Room, `/monitoring` Monitoring Sertifikat) menggunakan arsitektur **3-Layer Adapter**:
     1. **Testing / Power-User Internal:** Terhubung ke **Omniroute** (OpenAI-compatible `/v1/chat/completions`, preset/model `agentic main`, lewat `httpx` yang sudah ada di `requirements.txt`).
     2. **Produksi / Klien & Pembeli Lain (BYOK — *Bring Your Own Key*):** Dukungan native **Google Gemini REST API** dengan default **`gemini-3.5-flash-lite`** (atau `gemini-flash-lite-latest`) + opsi dropdown model (`gemini-4-hydrogen` / `gemini-4-argon`), sehingga pengguna lain cukup menempelkan API Key Google AI Studio miliknya sendiri di Pengaturan Sistem / panel Copilot (mengikuti pola kunci Gemini yang sudah ada di [sertifikat_eksternal_service.py](file:///home/dapp/Projects/Program_1_Terpadu/services/sertifikat_eksternal_service.py)).
     3. **Optimalisasi Kuota & Limitasi Agresif:** Didesain khusus agar penggunaan API tetap sangat irit dan awet bahkan di Free Tier `gemini-3.5-flash-lite` (*coarse-grained tools*, *adaptive thinkingConfig*, TTL cache, sliding history + JSON pruning, dan per-tier rate limiting).
   - Memiliki **2 Mode Eksplisit:**
     - **Chat Mode:** Tanya jawab kontekstual real-time langsung terhadap seluruh database TDC (ketersediaan ruang per lantai/jam/hari, status pengajuan, jadwal pelatihan mingguan, sertifikasi internal/eksternal, analitik kepatuhan) dengan filter keamanan RBAC.
     - **Agent Mode:** Dapat mengeksekusi aksi nyata lintas portal atas nama user yang login (membuat reservasi ruang, *approve/reject* pengajuan per tanggal/filter, sinkronisasi Bridge Jadwal-Ruang, input/pencarian sertifikat, *reset* password user khusus Admin, serta *deep-link navigation* langsung ke tab/pegawai/ruangan tertentu), dilengkapi kartu pratinjau konfirmasi (*Human-in-the-Loop*) dan `audit_logs`.

---

## HASIL AUDIT KODE AKTUAL (GROUND TRUTH UNTUK EKSEKUSI)

### A. Temuan UI/UX Nyata
1. **Efek Kursor (`#pln-grid-field`) Terlihat Hilang:**
   - Lokasi: `views/reservasi/index.html` (`L1090-1105`, `L1425-1436`, `L7891-8063`) dan `views/reservasi/dashboard.html` (`L530`, `L1192`, `L3609-3738`).
   - Akar Masalah: Canvas berada di `z-index: 0` di bawah `.v-main` (`z-index: 1`), sementara banyak band/section (`.hm-hero`, `.hm-subhero`, dsb.) memakai latar semi-opaque yang menutupi canvas. Selain itu, alpha di `initPlnGridCanvas()` diturunkan terlalu ekstrem (`rgba(0, 90, 156, 0.032)`, radius `88px`–`148px`, `lineWidth: 0.75`) sehingga nyaris tidak kasatmata di Light Mode.
   - Arah Fix: Buat wrapper band utama bertumpu pada latar transparan agar canvas `#pln-grid-field` menembus mulus seluruh halaman; ganti *radial-gradient halo* menjadi induksi vektor nodus konduktor listrik crisp (`pointermove` & `pointerdown` ripple) dengan ketajaman visual yang pas di Light (`#005A9C` / `#0284C7`) dan Dark (`#38BDF8`), sambil tetap menghormati `prefers-reduced-motion`.

2. **Sidebar Utama Manajemen TDC Polos, Putih Full, Tanpa Highlight & Separasi:**
   - Lokasi utama: `views/reservasi/index.html` `L3800-3866` (`<v-navigation-drawer v-model="drawer" app temporary>`).
   - Akar Masalah:
     - Latar full putih polos tanpa aksen korporat; `.hm-drawer-head` (`L2106`) memakai `linear-gradient`.
     - Tidak ada binding aktif (`:class="view === 'home' ? ... : ''"` absen di seluruh item navigasi Beranda, Tentang Kami, Layanan & Ruangan, Agenda & Kalender, Slot Ruangan, Kontak Kami).
     - Tidak ada header grup/kategori (`01 · NAVIGASI UTAMA`, `02 · PORTAL INTEGRASI`, `03 · AKSI CEPAT`) serta separator struktural antar bagian.
   - Arah Fix: Desain ulang penuh drawer `index.html` (dan perhalus kontras grup/divider pada `.ctrl-sidebar` di `views/reservasi/dashboard.html` `L1194-1350`) memakai panel tonal biru-es `#EDF3FA` (Light) / `#091527` (Dark), header solid `#072440` + garis kuning solid `3px solid #FFCC00`, highlight aktif beraksen garis kiri solid & latar tegas pada section yang sedang dibuka, serta pemisah antar kelompok yang rapi dan jelas.

3. **Kebijakan Nol Gradasi (Anti AI-Slop):**
   - Hasil `rg -c "gradient"`: `48` kecocokan di `views/reservasi/index.html`, `1` di `views/reservasi/dashboard.html` (`L400`), `4` di `views/verify_certificate.html` (`L43, L122, L138, L604`).
   - Arah Fix:
     - Ganti semua gradasi dekoratif (`.hm-appbar`, `.hm-spine__fill`, `.hm-drawer-head`, `.hm-hero`, `.hm-finder`, `.hm-subhero`, `.hm-bevel-panel`, `.hm-spec-card__head`, `.hm-wb-box__head`, modal header `L6208`, `dashboard.html:400`, dsb.) ke **Solid Tonal Flat Surfaces**:
       - Kanvas utama Light Mode: `#EAF0F7`
       - Topbar `.hm-appbar` & Control Room topbar: solid `#DCE8F6` (Light) / `#0B1628` (Dark) + border tegas `#B4CBE4`
       - Kartu & Container: solid `#F5F9FF` (Light) dengan pembagian zona `#E5EFFA`
       - Header Kartu Layanan `TDC-009..` (`.hm-spec-card__head`): solid navy `#0A2E5C` dengan garis solid `2px solid #FFCC00` (tanpa gradasi)
       - Pola garis kisi blueprint & arsir slot matriks: ubah ke inline SVG pattern (`url("data:image/svg+xml,...")`) atau border solid agar hitungan string `gradient` pada stylesheet CSS benar-benar bersih (**0% CSS gradient**).

---

### B. Arsitektur Keamanan, Provider Adapter, & Optimalisasi Kuota AI (`TDC Copilot`)

#### 1. Provider-Agnostic AI Adapter (Omniroute + Google Gemini 3.5 Flash-Lite BYOK)
- Buat service baru: `services/ai_copilot_service.py` menggunakan `httpx.AsyncClient` (sudah tersedia di `requirements.txt`, tanpa dependency SDK berat tambahan) dengan antarmuka adapter seragam untuk **2 provider**:
  1. **Provider `omniroute` (Testing / Power-User Internal):**
     - Memanggil endpoint OpenAI-compatible `{OMNIROUTE_BASE_URL}/chat/completions` (`model: OMNIROUTE_MODEL`, preset `agentic main`).
     - Env config di `.env` & `.env.example`: `AI_PROVIDER=omniroute|gemini`, `OMNIROUTE_BASE_URL`, `OMNIROUTE_API_KEY`, `OMNIROUTE_MODEL=agentic main`.
  2. **Provider `gemini` (Produksi Multi-Klien / BYOK — *Bring Your Own Key*):**
     - Memanggil endpoint resmi `https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent` dengan header `x-goog-api-key` dan native `tools` (`functionDeclarations`).
     - Default model: **`gemini-3.5-flash-lite`** (atau alias `gemini-flash-lite-latest`), plus pilihan opsional di dropdown Admin (`gemini-4-hydrogen`, `gemini-4-argon`) bila pengguna/klien memiliki akses kuota lebih tinggi.
     - **Resolusi API Key BYOK berjenjang:**
       1. Prioritas 1 (jika diizinkan Admin): Header `X-AI-Api-Key` / BYOK key yang dimasukkan pengguna di panel setting Copilot (`localStorage`, tidak pernah dicatat di log).
       2. Prioritas 2: Konfigurasi tersimpan Admin di `reservasi.settings` (nilai key **selalu di-mask / `has_ai_api_key: true`** saat dikirim ke frontend, tidak pernah diekspos plaintext).
       3. Prioritas 3: Fallback server `.env` (`GEMINI_API_KEY` atau `OMNIROUTE_API_KEY`).
     - Tersedia tombol **"Uji Koneksi AI"** di Pengaturan Sistem Control Room & Copilot Settings (serupa fitur `/test-gemini-key` yang sudah ada di modul Sertifikat Eksternal).

#### 2. Desain *Coarse-Grained Tools* & *Adaptive Thinking* (Akurat untuk Model Lite)
- **Mengapa *Coarse-Grained*?** Model ringan seperti `gemini-3.5-flash-lite` akan sangat akurat & hemat kuota jika 1 pertanyaan cukup diselesaikan dalam **1–2 putaran tool call**, bukan 6–8 query kecil bertingkat, serta tidak pernah diminta menulis query SQL mentah.
- **Tool Komposit Deterministik di Python (`services/ai_tools_registry.py`):**
  - `find_free_slots(date_from, date_to, floor, min_capacity, start_hour, end_hour)` -> Python/DB langsung menghitung ruang kosong bebas bentrok (menghindari AI berhitung manual slot 30 menit).
  - `search_agendas_or_bookings(...)` -> Filter tanggal/status/kode `REV-...`/nama ruangan sekaligus.
  - `search_monitoring_overview(query, scope, unit)` -> Gabungkan ringkasan pegawai, sertifikasi, pelatihan, & eksternal dalam JSON padat.
  - Tool tulis terpisah + fungsi pratinjau (`preview_batch_approval`, `execute_batch_approval`, `create_reservation`, `reset_user_password_admin`, dll.).
- **Adaptive `thinkingConfig` (khusus Gemini 3.5+):**
  - **Chat Mode:** `thinkingConfig: {"thinkingLevel": "minimal"}` (atau `"low"`) + `maxOutputTokens: 768` -> respons cepat & super irit output/thinking token.
  - **Agent Mode:** `thinkingConfig: {"thinkingLevel": "medium"}` + `maxOutputTokens: 1536` -> meningkatkan ketepatan ekstraksi argumen fungsi dan multi-step planning tanpa biaya model pro.

#### 3. Strategi Optimalisasi & Limitasi Kuota API (Wajib Agar Awet di `gemini-3.5-flash-lite` Free Tier / Low Quota)
Agar pemakaian API Key klien sangat awet dan tahan terhadap limit RPM/RPD Free Tier:
1. **Sliding Context Window + Pemangkasan JSON Tool Lama (*Tool Result Pruning*):**
   - Hanya kirim maksimal **6–8 giliran pesan terakhir** ke API LLM.
   - Payload mentah hasil `tool` (JSON daftar ruangan/agenda/sertifikat) dari giliran-giliran sebelumnya **dipangkas/diringkas menjadi teks singkat** di riwayat konteks agar token input tidak membengkak setiap pesan baru.
2. **Compact Tool Responses & Hard Result Limits:**
   - Setiap tool backend mengembalikan hanya field penting (tanpa HTML panjang, `isi_bytes`, base64 gambar, atau metadata verbose) dan dibatasi maksimal **`15`–`20` item teratas** ditambah counter `total_matched` agar AI tidak menelan ratusan baris sekaligus.
3. **In-Memory TTL Cache (Read-Only):**
   - Cache in-memory ringan (`TTL 20–60 detik`) untuk data berulang berfrekuensi tinggi seperti katalog 12 ruangan, ringkasan KPI harian, dan konten SOP/halaman publik (otomatis di-invalidate bila ada aksi mutasi ruangan/agenda/sertifikasi dari Agent).
4. **System Prompt Padat & Injeksi Tool Selektif per Portal & Role:**
   - Jangan mengirim 20+ definisi schema tool ke LLM di setiap request: filter daftar `tools` hanya yang relevan dengan **Tier Role user saat itu** dan **konteks mode (`chat` vs `agent`)** -> menghemat ratusan hingga ribuan token schema per panggilan.
5. **Loop Cap & Stop Guardrails:**
   - Batasi maksimum putaran *tool-calling* (`max_iterations = 2` di Chat Mode, `max_iterations = 3` di Agent Mode).
   - Batasi panjang pesan input user (mis. max `1.000` karakter) dan cooldown di UI (`request lock` + tombol Stop/Cancel via `AbortController`) agar user tidak menekan kirim berkali-kali saat model masih memproses.
6. **Per-Tier Rate Limiter & Kuota Harian di Backend:**
   - **Tamu Publik (Guest):** Batas ketat (mis. maks `6` request/menit dan kuota harian `25` chat/IP di jendela sliding 24 jam + *zero-cost local FAQ/slot shortcut* opsional bila kode `REV-...` terdeteksi langsung). Mencegah penyalahgunaan/spam menguras API Key pemilik sistem.
   - **Viewer (`viewer`):** Mis. `12` request/menit (`80`/hari).
   - **Staff / Manajemen / Admin:** Batas longgar operasional (`25–40` request/menit) dengan pencatatan jumlah pemakaian token/request di telemetry memori/log.
   - **Penanganan `429 Rate Limit` / Kuota Habis:** Tangkap error `429` dari Gemini/Omniroute secara bersih menjadi pesan UI ramah (*"Kuota permintaan API saat ini penuh, silakan coba lagi dalam beberapa detik atau periksa kuota API Key Anda"*) tanpa stacktrace atau error 500.

#### 4. Matriks RBAC 4-Tier (Penegakan Keras di Backend, Bukan Hanya Prompt)
Autentikasi menggunakan JWT Bearer via `get_optional_current_user` + `resolve_reservasi_access()` (`services/auth_service.py` L63–106). **LLM tidak pernah didaftarkan tool di luar izin tier penggunanya.**

| Tier / Role | Akses Chat Mode (Read / Search) | Akses Agent Mode (Eksekusi / Aksi) | Dilarang Keras (Hard Guardrail Backend) |
| :--- | :--- | :--- | :--- |
| **0. Publik / Tamu** (Tanpa JWT) | Katalog 12 ruangan, agenda disetujui (`status_agenda = 1`), cari slot kosong berdasarkan lantai/kapasitas/hari/jam, SOP & halaman publik, lacak status booking via kode unik (`REV-...`). | **Terbatas**: Bantu *prefill* & arahkan ke form reservasi atau slot matriks di browser (`ui_action` saja, tanpa mutasi langsung tanpa input pengguna). | Melihat data pengaju/kontak orang lain, agenda pending/ditolak, data pegawai/sertifikasi SDM, list user, log sistem, atau aksi tulis DB. |
| **1. Pegawai / Pengguna Biasa** (`viewer`) | Semua akses publik + daftar **sertifikasi, pelatihan, & riwayat miliknya sendiri** (filter otomatis `id_pegawai == jwt.id_pegawai`) + status **reservasi miliknya sendiri**. | Mengajukan reservasi baru atas nama dirinya sendiri (`save_agenda`), membatalkan pengajuan *pending* miliknya sendiri, membuka halaman profil/sertifikat miliknya. | Mengintip data sertifikasi/reservasi pegawai lain, melihat daftar user, password siapa pun, atau menyetujui reservasi. |
| **2. Staf Operator TDC** (`staff`, dicek per portal via `monitoring_role` & `reservasi_role` + `can_approve_reservasi`) | Seluruh data ruangan & seluruh agenda (pending/disetujui/ditolak), daftar pegawai (`public.pegawai`), sertifikasi, pelatihan, riwayat, sertifikat eksternal, jadwal mingguan, katalog arsip Synology 82.989 file. | **Approve / Reject reservasi** (berdasarkan ID atau filter tanggal/ruang jika `can_approve_reservasi=True`), sinkronisasi Bridge Jadwal-Ruang, CRUD agenda TDC, input/perbarui sertifikasi & terbitkan sertifikat (mengikuti hak portal Monitoring), deep-link ke halaman & pencarian pegawai spesifik. | Mengakses/mengelola `users`, `kode_jabatan` (eksklusif Admin), pengaturan SMTP sensitif, reset database (`Zona Uji`), melihat/mengubah password akun lain, serta bulk import file lokal komputer pengguna. |
| **3. Manajemen Eksekutif** (`manajemen`) | Analitik KPI kepatuhan unit, ringkasan utilisasi & heatmap ruangan, pencarian read-only seluruh data monitoring & agenda TDC. | **Read-Only Copilot**: Analisis tren, ringkasan eksekutif, navigasi *deep-link* ke grafik/tabel target, pemicu unduh laporan. | Semua aksi mutasi/tulis (approve, create, edit, delete, reset). |
| **4. Superadmin** (`admin`) | Akses penuh seluruh data operasional: semua agenda, ruangan, settings (non-secret host/identitas), daftar akun `users` & peta dual-role (`Public/Monitoring/TDC`), `audit_logs`, seluruh data sertifikasi & log email. | **Full Web Operations Agent**: Semua kapabilitas Staff + kelola Master Jabatan, kelola Master Ruangan, kelola Halaman/Slideshow, kelola User/Role lintas portal, dan **Reset / Tetapkan Password Sementara Akun User** (eksklusif Admin + wajib konfirmasi UI + tercatat di `audit_logs`). | **Tidak dapat melakukan bulk import dari file lokal PC pengguna** dan **tidak dapat membaca password lama secara plaintext** *(lihat catatan keamanan di bawah)*. |

> **⚠️ CATATAN KEAMANAN PENTING SOAL PASSWORD AKUN (KEJUJURAN ARSITEKTUR):**
> Pada sistem aktif (`models/user.py`, `controllers/auth_controller.py`, `services/auth_service.py`), password pengguna disimpan menggunakan hash satu-arah **`bcrypt` (`$2b$12$...`)**, **bukan plaintext**. Secara teknis kriptografi dan standar keamanan perusahaan (BUMN/PLN), password yang sudah di-hash **tidak dapat di-dekripsi / dibaca kembali**.
> - **Solusi tepat guna untuk Tier Admin:** Admin dapat menanyakan status & profil keamanan akun (NID, role Monitoring, role Manajemen TDC, apakah memakai default password / aktif), serta memerintahkan Agent **melakukan Reset Password / membuatkan Password Sementara baru** untuk akun tersebut (`POST /api/users/{nid}/reset-password` / `PUT /api/user/update/{id}`) setelah mengklik konfirmasi.

#### 5. Mekanisme Pengaman Agent Mode (*Human-in-the-Loop*)
1. **Klasifikasi Tool:**
   - `READ / NAVIGATE Tools`: langsung dijalankan di backend/UI (`find_free_slots`, `search_agendas_or_bookings`, `search_pegawai_certificates`, `get_kpi_summary`, `get_user_accounts_admin`, `navigate_to_view`, `prefill_booking_form`).
   - `WRITE / BATCH Tools`: seperti `approve_agendas_by_filter`, `reject_agenda`, `create_reservation`, `reset_user_password_admin`, `bridge_sync_schedule`.
2. **Alur Konfirmasi Wajib untuk Aksi Mutasi:**
   - Ketika user memerintahkan misalnya *"Approve semua reservasi di tanggal 15 dan 16 November"*, Agent memanggil tool `preview_batch_approval(date_from="2026-11-15", date_to="2026-11-16")`, lalu menampilkan **Action Confirmation Card** di jendela chat (daftar kode booking, judul acara, ruangan, jam, jumlah total) dengan tombol **"Eksekusi Approval (X item)"** dan **"Batal"**.
   - Eksekusi nyata `POST /api/ai/agent/confirm` memverifikasi ulang JWT + izin role + nonce action ID (single-use, expire 5 menit) lalu menyimpan log lengkap di tabel `public.audit_logs`.

#### 6. Ruang Lingkup UI "TDC Copilot" Lintas 3 Portal
- Buat komponen/skrip terpadu ringan (mis. `public/assets/js/tdc_copilot.js` + stylesheet solid flat non-gradient `public/assets/css/tdc_copilot.css`) yang dimuat di:
  - `views/reservasi/index.html` (`/`)
  - `views/reservasi/dashboard.html` (`/dashboard`)
  - `views/index.html` (`/monitoring`)
- **Fitur UI:**
  - Floating trigger pill elegan di kanan bawah (`TDC Copilot`) -> membuka Panel Drawer Chat (bisa *pin* / perlebar di desktop, responsif di mobile).
  - Switch Mode di header chat: **`Chat (Tanya Jawab)`** | **`Agent (Eksekusi)`** (dengan badge tier role pengguna aktif, mis. `ADMIN · Akses Penuh` atau `TAMU PUBLIK · Read-Only`).
  - **Panel Pengaturan AI / BYOK Ringkas:** Memungkinkan user/klien memilih provider (`Omniroute (agentic main)` atau `Google Gemini Direct`), memasukkan **API Key sendiri** secara opsional, memilih model (`gemini-3.5-flash-lite` default / `gemini-4-hydrogen` / `gemini-4-argon`), menekan **Uji Koneksi**, serta melihat indikator sisa kuota/status koneksi.
  - *Quick Prompt Chips* sesuai halaman yang sedang dibuka user + *cooldown/loading lock* anti double-submit.
  - Tombol interaktif hasil balasan Agent: **Deep-Link Button** (mis. *"Buka Sertifikat Theo"*, *"Buka Matriks Slot Senin Lantai 1"*, *"Buka Antrean Persetujuan"*) yang otomatis menavigasikan & menerapkan filter pada UI!

---

## RENCANA EKSEKUSI BERTAHAP (FASE 1 – FASE 4)

### FASE 1 — Perbaikan UI/UX Non-Gradient, Interaksi Kursor, Sidebar, & `/monitoring` Responsive
1. **Audit & Eliminasi 100% Gradasi:** Bersihkan seluruh `linear-gradient` & `radial-gradient` di `views/reservasi/index.html`, `views/reservasi/dashboard.html`, dan `views/verify_certificate.html`. Terapkan palet solid tonal biru korporat + border presisi + pola kisi SVG/CSS murni.
2. **Restorasi Efek Kursor PLN (`#pln-grid-field`):** Perbaiki transparansi lapisan pembungkus section di `index.html` dan kalibrasi kontras garis induksi + nodus + ripple klik agar terasa hidup, halus, dan menyatu di seluruh halaman.
3. **Overhaul Sidebar (`views/reservasi/index.html` L3800-3866 & `views/reservasi/dashboard.html` L1194-1350):** Tambahkan highlight section aktif, label kategori bernomor, pemisah struktural yang jelas, serta header navy solid.
4. **Cek Layar Sempit `/monitoring` (`views/index.html`):** Pastikan menu Sertifikat Eksternal/Internal & tabel sertifikat tidak tersembunyi/terpotong pada viewport kecil (`<= 768px`).

### FASE 2 — Backend Multi-Provider AI (Omniroute + Gemini 3.5 Flash-Lite BYOK), Optimizer, Tool Registry, & RBAC
1. Buat `controllers/ai_copilot_controller.py` (`/api/ai/status`, `/api/ai/test-connection`, `/api/ai/settings`, `/api/ai/chat`, `/api/ai/agent/confirm`) dan daftarkan di `main.py`.
2. Buat `services/ai_copilot_service.py`:
   - Adapter ganda **Omniroute** (OpenAI-compatible `/chat/completions`, preset `agentic main`) & **Google Gemini Direct** (`gemini-3.5-flash-lite` default dengan adaptive `thinkingConfig`: `minimal` di Chat Mode, `medium` di Agent Mode).
   - Resolusi API Key berjenjang (BYOK browser header / Pengaturan Control Room tersimpan masked / `.env` fallback).
   - **Quota & Token Optimizer:** Sliding history (`6–8` turn) + *tool-JSON pruning*, TTL cache read-only (`20–60 detik`), loop cap (`2` Chat / `3` Agent), per-tier sliding-window rate limiter & kuota harian Guest, serta penanganan `429 Rate Limit` yang ramah.
3. Buat `services/ai_tools_registry.py` dengan **coarse-grained composite tools** + output JSON padat (`limit <= 20` item):
   - Tool Reservasi & Ruangan (`find_free_slots`, `search_agendas_or_bookings`, `track_reservation`, `create_reservation`, `preview_batch_approval`, `execute_batch_approval`, `reject_agenda`, `bridge_jadwal_sync`).
   - Tool Monitoring Sertifikat (`search_monitoring_overview`, `get_employee_certificates`, `search_external_certificates`, `get_weekly_training_schedule`, `get_compliance_kpi`).
   - Tool Admin & Sistem (`list_user_accounts_admin`, `reset_user_password_admin`, `get_audit_logs_admin`).
   - UI Navigation Tool (`generate_ui_navigation_action`).
4. Pastikan **hard RBAC filtering** dan **injeksi tool selektif** berdasarkan JWT user (`monitoring_role` & `reservasi_role`).

### FASE 3 — Frontend Widget "TDC Copilot" Lintas 3 Portal + Pengaturan BYOK & Deep-Link Dispatcher
1. Implementasikan widget shared `tdc_copilot.js` + `tdc_copilot.css` (zero gradient!) dengan mode toggle `Chat` vs `Agent`, setting BYOK/Provider modal, tombol Uji Koneksi, Markdown table/list rendering aman XSS, *Action Confirmation Cards*, *AbortController* anti double-request, dan *UI Navigation Handler* di `/`, `/dashboard`, dan `/monitoring` (hash/query parser `?view=...&search=...`).
2. Tambahkan kartu konfigurasi default AI Provider & API Key di Control Room (`/dashboard` Pengaturan Sistem, masked aman tanpa bocor plaintext ke UI).

### FASE 4 — Automated Testing, Security Testing, Optimization Tests, & Visual Audit Playwright
1. Tambah suite unit & integration test baru (`tests/test_ai_copilot_rbac.py`) memakai mocked Omniroute & Gemini HTTP responses untuk menguji:
   - Adaptor Omniroute & Google Gemini (`gemini-3.5-flash-lite` `thinkingConfig` per mode `minimal` vs `medium`).
   - Guest tidak bisa mengintip data internal / sertifikat pegawai lain / password (`HTTP 403` atau tool terblokir) + rate limit Guest aktif & TTL cache read-only berfungsi mengurangi hit API.
   - `viewer` hanya bisa membaca sertifikat & reservasi miliknya sendiri.
   - `staff` bisa membaca & mengusulkan batch approval, tetapi diblokir mengelola `kode_jabatan` & `reset_user_password_admin`.
   - `manajemen` murni read-only (`execute` mutasi ditolak `403`).
   - `admin` dapat melakukan reset password via `confirm` endpoint + tercatat di `audit_logs`, sekaligus memverifikasi bahwa tool read-only tidak pernah membocorkan `password_hash` maupun plaintext API key di `/api/ai/settings`.
2. Jalankan Playwright verification lintas Desktop Light/Dark, Mobile `390x844`, `/dashboard`, dan `/monitoring` (uji zero CSS `linear-gradient` / `radial-gradient`, sidebar highlight aktif, visibilitas canvas kursor, responsivitas `/monitoring` layar kecil, dan widget TDC Copilot + BYOK settings terbuka bersih tanpa console error / server 5xx).
3. Jalankan full regression suite (`node --test tests/frontend/*.test.mjs` dan `.venv/bin/python run_all_tests.py`).

---

## PROMPT SIAP PAKAI UNTUK NEW CONVERSATION

Salin dan kirimkan blok berikut di chat baru (lengkapi URL/API Key Omniroute milikmu untuk fase testing awal; dukungan Gemini 3.5 Flash-Lite BYOK akan dibangun sekaligus di dalamnya):

```text
Baca file @/home/dapp/Projects/Program_1_Terpadu/GRAND_PLAN_NEXT_CHAT.md dan lanjutkan pengembangan di workspace `/home/dapp/Projects/Program_1_Terpadu` (port MASP 8602).

Kerjakan secara berurutan mulai dari Fase 1 hingga Fase 4 sampai tuntas, lulus seluruh test suite & verifikasi visual Playwright tanpa gradasi AI slop sama sekali:
1. Perbaiki efek interaktif kursor `#pln-grid-field` di seluruh halaman agar kembali hidup/jelas saat digerakkan & diklik.
2. Overhaul sidebar/drawer utama Manajemen TDC (`views/reservasi/index.html`) + sinkronisasi sidebar Control Room (`views/reservasi/dashboard.html`) dengan highlight aktif sesuai section, pemisahan kategori bernomor, dan separator tegas.
3. Hapus 100% semua warna gradasi (`linear-gradient`/`radial-gradient`) di seluruh views dan ganti dengan flat solid tonal corporate styling (nol AI slop).
4. Pastikan tampilan responsif layar kecil `/monitoring` (`views/index.html`) tetap menampilkan daftar sertifikat dengan rapi.
5. Bangun fitur **TDC Copilot (Dual-Mode Chat + Agent)** lintas `/`, `/dashboard`, dan `/monitoring` dengan arsitektur **Multi-Provider Adapter (Omniroute preset `agentic main` untuk testing + Google Gemini `gemini-3.5-flash-lite` BYOK dengan input API Key per klien di UI/Settings)**, lengkap dengan:
   - Penegakan keamanan RBAC 4-Tier keras di backend (tool filtering per JWT, non-plaintext password reset khusus Admin).
   - Coarse-grained Python tools + adaptive `thinkingConfig` (`minimal` untuk Chat, `medium` untuk Agent) + Action Confirmation Card (*Human-in-the-Loop*) & audit log.
   - Optimalisasi & limitasi kuota API agresif (sliding history + tool JSON pruning, TTL cache read-only, selektif tool schema per role, loop cap max 2–3 iterasi, per-tier rate limit + kuota Guest harian, & handler `429` ramah) agar tetap sangat awet di Free Tier / low-quota `gemini-3.5-flash-lite`.

Konfigurasi Omniroute awal (testing):
- Base URL Omniroute: [ISI URL ENDPOINT OMNIROUTE, mis. http://localhost:20128/v1]
- API Key Omniroute: [ISI API KEY OMNIROUTE]
- Model / Preset: agentic main
```
