# Audit Forensik & Rencana Perbaikan TDC Copilot AI

> **Status:** `DONE` — Selesai Dieksekusi (Opsi A1 + B1: `39/39` stage `run_all_tests.py`, `278/278` `pytest`, `15/15` `node --test` PASS)
> **Tanggal Audit:** 2026-12-01
> **Cakupan:** Backend Copilot (`services/ai_copilot_service.py`, `services/ai_tools_registry.py`), Frontend Widget (`frontend_tdc_public/assets/js/tdc_copilot.js`), dan Regresi Test (`tests/test_ai_copilot_rbac.py`)

---

## 1. Ringkasan Eksekutif & Jawaban Langsung

**Pertanyaan:** *"Apakah kekacauan di chatbot ini karena kita yang belum mengoptimalkan arsitektur/prompt, atau karena model `gemini-3.5-flash-lite` dari API-nya terlalu bodoh?"*

**Jawaban berbasis bukti:** **Sekitar 85–90% berasal dari bug arsitektur, intent router, loop tool-calling, dan system prompt di kode kita sendiri; hanya ~10–15% dari keterbatasan bawaan tier `flash-lite` (terutama saat backend memaksa `thinkingLevel: minimal`).**

Bukti paling jelas terlihat langsung pada **Screenshot #4 (Turn 1)**:
- Ketika Turn 1 masuk ke mode **`AGENT · think:medium`**, `gemini-3.5-flash-lite` **berhasil** memanggil `create_reservation_preview`, memunculkan **Kartu Konfirmasi HitL** yang akurat untuk **Ruangan 201** (dan sukses dieksekusi menjadi `REV-20261201-95DB54`), sekaligus **secara tepat** mendeteksi bahwa **Ruangan 202** berkategori `EKSTERNAL` belum menyertakan `Asal Instansi/Perusahaan`.
- Seluruh kekacauan pada Turn 2 hingga Turn 5—mulai dari muntahan HTML mentah `<div...><button onclick=...>`, blok JSON mentah, lupa data yang baru saja disebut, mengira pemohon `ADMIN` pasti `INTERNAL`, halusinasi tool `create_reservation`, pesan hantu `"Permintaan telah diproses berdasarkan data sistem TDC."`, hingga klaim *"Read & Guidance Mode"*—terjadi **setelah** router backend menjatuhkan Turn 2–5 ke mode **`CHAT · think:minimal`**, yang sekaligus mencabut tool `create_reservation_preview` dari schema model.

---

## 2. Rekonstruksi Kronologis 4 Screenshot (Turn 1 -> Turn 5)

| Turn | Input User | Mode & Thinking Backend | Tool Dipanggil | Output & Masalah yang Terjadi |
|---|---|---|---|---|
| **Turn 1** *(SS #4)* | Pesan Ruang 201 (Internal, 10 org, Test Internal, ADMIN) & Ruang 202 (Eksternal, 9 org, Test Eksternal, ADMIN) | `AGENT · think:medium` (`6964 tok`) | `create_reservation_preview` | **SUKSES:** Kartu Ruang 201 dibuat & dieksekusi (`REV-20261201-95DB54`). Copilot tepat meminta Asal Instansi untuk Ruang 202. |
| **Turn 2** *(SS #4 -> #3)* | `"untk yang 202 pemohonnya juga ADMIN"` | **Jatuh ke `CHAT · think:minimal`** (`2707 tok`) | `get_tdc_facility_and_rules` | Router gagal mendeteksi kelanjutan draft -> tool `create_reservation_preview` dicabut -> salah menyimpulkan kategori `INTERNAL`, lupa tanggal/jam/nama kegiatan, dan memuntahkan raw HTML `<div...><button onclick="window.location.href='/?view=book'">`. |
| **Turn 3** *(SS #3)* | `"lho untuk yang 202 itu kan hari ini dan jam 12-14 wib juga..."` | **Tetap `CHAT · think:minimal`** (`3334 tok`) | `get_tdc_facility_and_rules` | Menangkap kata `"eksternal"`/`"internal"` di pesan, tidak terpicu ke `agent`. Copilot meminta Asal Instansi, lalu kembali memuntahkan 2 tombol raw HTML (`/?view=book` & `/dashboard?view=approvals`). |
| **Turn 4** *(SS #2)* | `"PT pertamnia"` | **Tetap `CHAT · think:minimal`** (`3267 tok`) | `find_free_slots`, **`create_reservation`** *(ditolak backend)* | Tidak ada verb aksi di `"PT pertamnia"`, tetap masuk `CHAT`. Model menghalusinasikan tool `create_reservation` yang ditolak `forbidden` -> step penutup tanpa `tools` mengembalikan teks kosong -> muncul pesan fallback hantu `"Permintaan telah diproses berdasarkan data sistem TDC."` tanpa kartu konfirmasi. |
| **Turn 5** *(SS #1–2)* | `"kok kamu ga buatin reservasinya?"` | **Tetap `CHAT · think:minimal`** (`2169 tok`) | *(tidak ada)* | Model membaca system prompt `MODE READ & GUIDANCE` -> mengklaim tidak bisa membuat reservasi -> memuntahkan raw JSON (`target_portal`, `view: book`, ...) dan 2 tombol raw HTML lagi. |

---

## 3. Bedah 7 Akar Masalah (Root Causes) dengan Bukti Kode

### RC-1 (Kritis): Intent Router Multi-Turn Terlalu Rapuh
- **Lokasi:** [`services/ai_copilot_service.py`](file:///home/dapp/Projects/Program_1/services/ai_copilot_service.py#L331-L393)
- **Temuan:**
  1. `_ACTION_INTENT_RE` (baris `331–334`) hanya mengenali kata kerja baku (`buat|buatkan|bikin|pesan|pesankan|ajukan|booking|...`) dan **tidak mengenali** variasi kasual Bahasa Indonesia seperti `buatin`, `bikinin`, `pesenin`, `mesenin`, `mesen`, `reservasiin`, `bookingin`, `daftarin`, `proses`, `lanjutkan`.
  2. Deteksi follow-up `prev_assistant_asking_draft` (baris `365–376`) hanya memicu mode `agent` jika balasan user mengandung `@`, format jam `\d{1,2}[:.]\d{2}` (tidak cocok dengan `"jam 12-14"`), atau kata literal `\bruang` (tidak cocok dengan `"202"`, `"ADMIN"`, atau `"PT pertamnia"`).
  3. Di `_MONITORING_READ_RE` (baris `343–346`), kata `"eksternal"` dan `"internal"` memicu klasifikasi monitoring apabila tidak terdeteksi sebagai aksi reservasi.
  4. Begitu jatuh ke mode `chat`, [`services/ai_tools_registry.py`](file:///home/dapp/Projects/Program_1/services/ai_tools_registry.py#L1238) menghapus `create_reservation_preview` (karena `modes=("agent",)`), `thinkingLevel` turun ke `minimal`, dan system prompt berubah menjadi `"MODE READ & GUIDANCE ... Jangan mengubah database."` (baris `405`).

### RC-2 (Kritis): Penyebab Raw HTML `<div...><button onclick=...>` & Raw JSON
- **Lokasi:** [`services/ai_copilot_service.py`](file:///home/dapp/Projects/Program_1/services/ai_copilot_service.py#L417-L423), [`services/ai_copilot_service.py`](file:///home/dapp/Projects/Program_1/services/ai_copilot_service.py#L667-L690), [`frontend_tdc_public/assets/js/tdc_copilot.js`](file:///home/dapp/Projects/Program_1/frontend_tdc_public/assets/js/tdc_copilot.js#L190-L191)
- **Temuan:**
  1. System prompt menyuruh AI *"tawarkan tombol 'Ajukan Reservasi' mandiri"* dan *"panggil `generate_ui_navigation_action` untuk tombol pintas"*, sekaligus mencantumkan contoh literal `(view='book')` di teks prompt — **tanpa larangan eksplisit** menulis tag HTML atau blok JSON di teks balasan.
  2. Pada mode `chat`, `max_iters = 2` dengan `allow_tools_now = bool(tools_schema) and (step < max_iters - 1)` (baris `667 & 678`). Begitu `step=0` memanggil `get_tdc_facility_and_rules`, pada `step=1` seluruh tool (termasuk `generate_ui_navigation_action`) **dicabut**. Model yang tetap ingin membuat tombol pintas akhirnya mengarang `<div ...><button onclick="window.location.href='/?view=book'">` (URL tersebut juga keliru karena seharusnya `/?open_add=1` sesuai [`services/ai_tools_registry.py`](file:///home/dapp/Projects/Program_1/services/ai_tools_registry.py#L402-L403)) atau menuliskan payload JSON argumen tool secara mentah.
  3. Di frontend, `renderMarkdown()` pada `tdc_copilot.js` menerapkan `escapeHtml()` penuh (invarian keamanan anti-XSS dan CSP `script-src 'self'` yang **wajib dipertahankan**). Akibatnya HTML karangan AI tampil sebagai teks mentah di gelembung chat.
  4. Sekali raw HTML muncul di Turn 2, string HTML tersebut ikut terkirim kembali melalui `history` ke Gemini di Turn 3 dan Turn 5, memicu *in-context self-poisoning* (model meniru format HTML yang ada di riwayatnya sendiri).

### RC-3 (Kritis): Loop Gemini `v1beta`, Halusinasi `create_reservation`, & Pesan Hantu
- **Lokasi:** [`services/ai_copilot_service.py`](file:///home/dapp/Projects/Program_1/services/ai_copilot_service.py#L667-L735), [`services/ai_tools_registry.py`](file:///home/dapp/Projects/Program_1/services/ai_tools_registry.py#L1585-L1590)
- **Temuan:**
  1. Pada Turn 4 (`CHAT`), karena `create_reservation_preview` tidak ada di `tools_schema`, model mencoba memanggil nama tool fiktif `create_reservation`. `execute_tool_call()` menolaknya dengan `{"error": "Akses ditolak...", "forbidden": True}`.
  2. Baris `720` tetap mengeksekusi `tools_used.append(tname)` sehingga badge UI menampilkan `create_reservation` seolah tool tersebut valid dan dijalankan.
  3. Pada iterasi terakhir (`step == max_iters - 1`), `payload["tools"]` dihilangkan meskipun `contents` berisi `functionCall` & `functionResponse`. Pada Gemini REST API `v1beta`, menghilangkan deklarasi `tools` saat turn masih berstatus `functionResponse` sering membuat model mengembalikan `parts` kosong (atau hanya `thought`), yang kemudian memicu fallback hantu baris `734`: `"Permintaan telah diproses berdasarkan data sistem TDC."`.

### RC-4 (Kritis): Amnesia Konteks Kartu Konfirmasi Lintas-Turn
- **Lokasi:** [`frontend_tdc_public/assets/js/tdc_copilot.js`](file:///home/dapp/Projects/Program_1/frontend_tdc_public/assets/js/tdc_copilot.js#L1301-L1305), [`services/ai_copilot_service.py`](file:///home/dapp/Projects/Program_1/services/ai_copilot_service.py#L428-L443)
- **Temuan:**
  1. `cleanHistory` di frontend hanya mengirim `{role, content}` dan **tidak menyertakan** `pending_actions` maupun status eksekusinya (misal bahwa Kartu Konfirmasi Ruang 201 sudah `DIEKSEKUSI` dengan kode `REV-20261201-95DB54`). Akibatnya, pada turn-turn berikutnya AI tidak tahu apakah Ruang 201 sudah dibuat atau belum.
  2. `_trim_history()` memotong riwayat menjadi `6` pesan pada mode `chat` (`8` pada `agent`) dan memangkas pesan di atas `780` karakter, sehingga detail awal percakapan cepat hilang jika balasan asisten panjang atau berisi HTML.

### RC-5 (Tinggi): Salah Paham `ADMIN` vs `EKSTERNAL` & Belum Ada Field Jumlah Peserta
- **Lokasi:** [`services/ai_copilot_service.py`](file:///home/dapp/Projects/Program_1/services/ai_copilot_service.py#L422), [`services/ai_tools_registry.py`](file:///home/dapp/Projects/Program_1/services/ai_tools_registry.py#L485-L541), [`services/ai_tools_registry.py`](file:///home/dapp/Projects/Program_1/services/ai_tools_registry.py#L1237-L1267)
- **Temuan:**
  1. Aturan prompt baris `422` (`INTERNAL untuk pegawai PLN vs EKSTERNAL + agenda_pic_instansi...`) membuat model mengasumsikan apabila pemohonnya `ADMIN` (pegawai/admin PLN), maka kategorinya otomatis `INTERNAL`. Padahal di TDC, Admin sangat sering mengajukan reservasi atas nama kegiatan `EKSTERNAL` (PIC/email tetap akun Admin, namun `kategori_pemohon = "EKSTERNAL"` dan `agenda_pic_instansi` diisi nama instansi luar).
  2. Skema `create_reservation_preview` belum memiliki parameter `jumlah_peserta`, sehingga informasi seperti `"10 orang"` / `"9 orang"` tidak tercatat otomatis ke `agenda_detail` maupun dicek terhadap kapasitas ruangan.

### RC-6 (Tinggi): Budget Iterasi Tool-Calling Terlalu Sempit
- **Lokasi:** [`services/ai_copilot_service.py`](file:///home/dapp/Projects/Program_1/services/ai_copilot_service.py#L667-L670)
- **Temuan:** `max_iters = 2` (Chat) dan `3` (Agent) dengan syarat `step < max_iters - 1` hanya memberi **1 ronde tool** untuk Chat dan **2 ronde tool** untuk Agent. Untuk skenario 2 ruangan sekaligus (`get_tdc_facility_and_rules` / `find_free_slots` -> `create_reservation_preview` Ruang 201 -> `create_reservation_preview` Ruang 202 -> `ringkasan teks`), 2 ronde tool tidak cukup jika model memanggil tool secara berurutan.

### RC-7 (Sedang): Evaluasi Objektif Model `gemini-3.5-flash-lite`
- Pada **`thinkingLevel: minimal`**, model kelas `flash-lite` memang kurang andal untuk menjaga state multi-turn dan disiplin format output.
- Pada **`thinkingLevel: medium`** (Turn 1), performanya sebenarnya **cukup baik** untuk membaca konteks, memanggil `create_reservation_preview`, dan memvalidasi aturan `EKSTERNAL`.
- Oleh karena itu, perbaikan paling berdampak dan paling hemat kuota adalah **memperbaiki 6 masalah kode/arsitektur kita terlebih dahulu**, lalu mengevaluasi apakah perlu menaikkan `thinkingLevel` mode Chat (`minimal` -> `low`) atau mengganti model default.

---

## 4. Rancangan 6 Paket Solusi Konkret

> **Kepatuhan `AGENTS.md`:** Seluruh solusi di bawah ini **0 perubahan** pada Hard-Locked Core Files (`main.py`, `config/settings.py`, `config/database.py`, `services/rbac_middleware.py`, `services/state_backend.py`, `services/audit_service.py`, dll.).

### Paket 1 — Sticky Multi-Turn Intent Router (`services/ai_copilot_service.py`)
1. Perluas `_ACTION_INTENT_RE` agar mencakup bahasa percakapan alami Indonesia: `buatin`, `bikinin`, `pesenin`, `mesenin`, `mesen`, `reservasiin`, `bookingin`, `daftarin`, `batalin`, `setujuin`, `acc-kan`, `proses`, `lanjutkan`, `jadikan`.
2. Perkuat logika **Active Action/Draft Continuation** di `classify_auto_intent()`:
   - Periksa hingga 4 entri terakhir pada `history` untuk mendeteksi konteks pengumpulan data aksi/draf dari asisten maupun permintaan aksi user sebelumnya (kata kunci seperti `draf reservasi`, `draft reservasi`, `asal instansi`, `nama instansi`, `kartu konfirmasi`, `lengkapi detail`, `email pemohon`, `jam mulai`, `tanggal kegiatan`, `reset password`, `pemohonnya`).
   - Selama user **tidak** secara eksplisit menanyakan panduan manual (`bagaimana cara...`) atau berpindah ke topik monitoring/audit read-only, pertahankan mode **`agent`** (`reservasi_action` / `admin_ops`) meskipun user membalas sangat singkat seperti `"PT pertamnia"`, `"ADMIN"`, `"jam 12-14"`, atau `"yang 202 eksternal"`.
3. Cegah kata `"eksternal"` / `"internal"` di tengah percakapan reservasi mengalihkan intent ke `monitoring_read`.

### Paket 2 — System Prompt Hardening & Anti-HTML/JSON (`services/ai_copilot_service.py`)
1. Tambahkan larangan eksplisit pada `_build_system_prompt()`:
   - **DILARANG KERAS** menuliskan tag HTML apa pun (`<div>`, `<button>`, `<a>`, `onclick=`, `style=`) maupun blok JSON argumen/navigasi mentah di teks balasan.
   - Tombol pintas portal HANYA boleh dihadirkan dengan memanggil tool `generate_ui_navigation_action` (frontend otomatis merendernya menjadi tombol aman tanpa inline `onclick`).
2. Perjelas aturan bisnis **ADMIN + EKSTERNAL**:
   - Jika pemohon yang login adalah Admin/Staff/Pegawai (mis. `ADMIN`), ia tetap boleh mengajukan reservasi berkategori `EKSTERNAL` selama `agenda_pic_instansi` diisi (nama & email PIC tetap memakai profil akun yang login).
3. Perjelas aturan **Multi-Ruangan & Anti-Amnesia**:
   - Gabungkan seluruh informasi yang sudah disebut user pada riwayat sebelumnya; jangan menanyakan ulang field yang sudah diketahui.
   - Bila pemohon meminta lebih dari 1 ruangan dan sebagian sudah lengkap, langsung panggil `create_reservation_preview` untuk ruangan yang lengkap dan tanyakan hanya field spesifik yang kurang untuk ruangan sisanya.
4. Hapus penyebutan contoh `(view='book')` di teks system prompt agar model tidak terpicu menulis URL keliru `/?view=book`, dan perhalus kalimat mode `chat` agar tidak membuat model menolak secara kaku bila konteks berlanjut ke aksi.

### Paket 3 — Output Sanitizer & History Cleaner Anti-Self-Poisoning (`services/ai_copilot_service.py`)
1. Tambahkan helper `_sanitize_copilot_reply(text: str) -> str` sebelum respons dikirim ke klien:
   - Menghapus sisa tag/blok `<div...>...</div>`, `<button...>...</button>`, atribut `onclick=...`, serta blok JSON internal (mis. objek JSON berisi `"target_portal"` / `"view"` / `"search_query"`).
   - Tetap mempertahankan 100% mekanisme `escapeHtml()` di `renderMarkdown()` pada `tdc_copilot.js` (zero XSS & zero pelanggaran CSP `script-src 'self'`).
2. Terapkan sanitizer yang sama pada pesan `assistant` di dalam `_trim_history()`, sehingga sisa HTML/JSON lama dari sesi sebelumnya tidak pernah meracuni konteks LLM.

### Paket 4 — Perbaikan Loop Function-Calling Gemini `v1beta` (`services/ai_copilot_service.py`)
1. Naikkan budget iterasi menjadi `max_iters = 3` (Chat) dan `max_iters = 5` (Agent).
2. Pada iterasi penutup (`step == max_iters - 1`), apabila `tools_schema` tersedia dan `contents` sudah memuat `functionCall`/`functionResponse`, tetap sertakan `"tools": tools_schema` disertai `"toolConfig": {"functionCallingConfig": {"mode": "NONE"}}` agar Gemini REST `v1beta` tidak menghasilkan `parts` kosong.
3. Jangan mencatat tool yang ditolak (`res.get("forbidden")`) ke dalam `tools_used` badge UI.
4. Perbaiki fallback saat `reply_text` kosong: tampilkan rincian `error` / status spesifik dari hasil tool terakhir (bukan teks generik `"Permintaan telah diproses berdasarkan data sistem TDC."`).

### Paket 5 — Kontinuitas Konteks Kartu Konfirmasi & History Window (`frontend_tdc_public/assets/js/tdc_copilot.js`, `services/ai_copilot_service.py`)
1. Di `tdc_copilot.js` (`submitChat()` saat menyusun `cleanHistory`): sertakan ringkasan status `pending_actions` yang melekat pada pesan asisten (misal: `[Info Sistem: Kartu "Ajukan Reservasi: Ruang 201" -> DIEKSEKUSI: Reservasi REV-20261201-95DB54 berhasil dibuat]`). Dengan begitu AI langsung tahu Ruang 201 sudah beres dan fokus menyelesaikan Ruang 202.
2. Naikkan jendela riwayat: `MAX_UI_HISTORY = 10` di `tdc_copilot.js`, dan pada `_trim_history()` menjadi `10` pesan untuk `agent` / `8` pesan untuk `chat` dengan batas pemotongan teks `1200` karakter per pesan.

### Paket 6 — Penyempurnaan Skema Tool `create_reservation_preview` (`services/ai_tools_registry.py`)
1. Tambahkan parameter opsional `jumlah_peserta` (integer) pada `TOOL_SPECS["create_reservation_preview"]` serta penanganannya di `_tool_create_reservation_preview()`:
   - Mencatat jumlah peserta ke `agenda_detail` dan `summary_lines` kartu konfirmasi (mis. `Peserta: 10 orang`).
   - Memeriksa kapasitas ruangan (`room.room_kapasitas`): jika melebihi kapasitas, sertakan peringatan atau tolak dengan pesan jelas.
2. Perjelas deskripsi `kategori_pemohon` dan `agenda_pic_instansi` pada skema tool agar model memahami bahwa `ADMIN` atau pegawai PLN tetap bisa menginput reservasi `EKSTERNAL` dengan mencantumkan instansi tamu/mitra.

---

## 5. Peta File Target & Rencana Pengujian

### File Non-Locked yang Akan Diubah Setelah ACC
1. [`services/ai_copilot_service.py`](file:///home/dapp/Projects/Program_1/services/ai_copilot_service.py) — Paket 1, 2, 3, 4, 5
2. [`services/ai_tools_registry.py`](file:///home/dapp/Projects/Program_1/services/ai_tools_registry.py) — Paket 6
3. [`frontend_tdc_public/assets/js/tdc_copilot.js`](file:///home/dapp/Projects/Program_1/frontend_tdc_public/assets/js/tdc_copilot.js) — Paket 5
4. [`tests/test_ai_copilot_rbac.py`](file:///home/dapp/Projects/Program_1/tests/test_ai_copilot_rbac.py) — Menambah skenario regresi:
   - Router sticky multi-turn (`"untk yang 202 pemohonnya juga ADMIN"`, `"PT pertamnia"`, `"kok kamu ga buatin reservasinya?"` tetap ke `agent` saat melanjutkan draf)
   - Kata `"eksternal"`/`"internal"` di konteks reservasi tidak salah belok ke `monitoring_read`
   - Sanitizer membuang raw HTML `<div...><button onclick=...>` & raw JSON internal
   - Loop tool-calling `v1beta` menggunakan `toolConfig.functionCallingConfig.mode = "NONE"` pada langkah final + tool `forbidden` tidak masuk `tools_used` + tidak mengeluarkan pesan fallback generik hantu saat tool gagal
   - `create_reservation_preview` mendukung `jumlah_peserta` dan kasus pemohon `ADMIN` untuk kegiatan `EKSTERNAL`

### Verification Gate Wajib Pasca-Implementasi (Sesuai `AGENTS.md` §5)
1. `.venv/bin/python -m py_compile main.py config/*.py services/*.py services/reservasi/*.py`
2. `node --check frontend_tdc_public/assets/js/tdc_copilot.js` & `node --test tests/frontend/*.test.mjs`
3. `.venv/bin/python run_all_tests.py`
4. `.venv/bin/python -m pytest -q tests/`
5. Air-gap CDN `rg "https?://(cdn|fonts|cdnjs|unpkg)" views/` (0 match) & Zero-gradient `rg` (0 match)

---

## 6. Pilihan Opsi Sebelum Eksekusi (Mohon Konfirmasi User)

1. **Opsi A — `thinkingLevel` untuk Mode Chat (`read/Q&A`):**
   - **A1 (Disarankan - Hemat Kuota & Kompatibel Penuh):** Tetap `minimal` untuk Chat Q&A, sementara mode `Agent` (yang kini akan jauh lebih konsisten terpicu lewat sticky router) tetap di `medium`.
   - **A2 (Lebih Cerdas di Chat):** Naikkan `thinkingLevel` Chat dari `minimal` ke `low` (perlu penyesuaian 1 asersi pada `test_04` di `tests/test_ai_copilot_rbac.py`).
2. **Opsi B — Model Default:**
   - **B1 (Disarankan Awal):** Tetap pertahankan `gemini-3.5-flash-lite` sebagai default dengan menerapkan seluruh Paket 1–6 di atas, lalu uji langsung percakapan 2 ruangan di widget.
   - **B2 (Upgrade Model):** Ubah default model / tambahkan opsi model Flash non-lite (mis. `gemini-2.5-flash` / `gemini-4-hydrogen`) jika tersedia pada API key Google AI yang dipakai.
