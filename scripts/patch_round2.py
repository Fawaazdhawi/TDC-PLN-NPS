# -*- coding: utf-8 -*-
"""
Patch Round 2:
1. Sub-nav clean naming (SS 1): 'Data Sertifikasi', 'Data Pelatihan', 'Riwayat & Arsip' (remove (ACID)).
2. Staff TDC badge role coloring (SS 2): Add --cyan in :root, style .badge-role & .role-sel-inline.
3. Clean all 'Mas Risanto' references from user-facing text & comments.
4. Reminder select styling (SS 3): .reminder-control-bar & .reminder-sel.
5. Export Excel filtered to match active search/dropdown filters (SS 4).
6. Modal horizontal scroll fix (SS 5): .modal overflow-x: hidden; table container overflow-x: auto.
7. Ahmad Dafa Salam test employee & certification (expiring in 5 days, Ahmaddafa1017@gmail.com).
8. Dark/light mode text contrast fixes in top right corner.
"""
import re

with open('views/index.html', 'r', encoding='utf-8') as f:
    content = f.read()

# 1. Add --cyan in :root
root_target = "--teal: #0A3A60;"
if "--cyan:" not in content:
    content = content.replace(
        root_target,
        "--cyan: #0284C7;\n  --cyan-light: #E0F2FE;\n  " + root_target
    )

# 2. Sub-nav clean naming (SS 1)
# Replace in Sertifikasi, Pelatihan, History views
content = re.sub(
    r'<button class="tab-pill-btn active"[^>]*>Sertifikasi Pegawai</button>',
    '<button class="tab-pill-btn active" onclick="activateView(\'sertifikasi\')">Data Sertifikasi</button>',
    content
)
content = re.sub(
    r'<button class="tab-pill-btn" onclick="activateView\(\'sertifikasi\'\)">Sertifikasi Pegawai</button>',
    '<button class="tab-pill-btn" onclick="activateView(\'sertifikasi\')">Data Sertifikasi</button>',
    content
)
content = re.sub(
    r'<button class="tab-pill-btn active"[^>]*>Pelatihan Pegawai</button>',
    '<button class="tab-pill-btn active" onclick="activateView(\'pelatihan\')">Data Pelatihan</button>',
    content
)
content = re.sub(
    r'<button class="tab-pill-btn" onclick="activateView\(\'pelatihan\'\)">Pelatihan Pegawai</button>',
    '<button class="tab-pill-btn" onclick="activateView(\'pelatihan\')">Data Pelatihan</button>',
    content
)
content = re.sub(
    r'<button class="tab-pill-btn active"[^>]*>Riwayat Perpanjangan \(ACID\)</button>',
    '<button class="tab-pill-btn active" onclick="activateView(\'history\')">Riwayat & Arsip</button>',
    content
)
content = re.sub(
    r'<button class="tab-pill-btn" onclick="activateView\(\'history\'\)">Riwayat Perpanjangan \(ACID\)</button>',
    '<button class="tab-pill-btn" onclick="activateView(\'history\')">Riwayat & Arsip</button>',
    content
)

# 3. Clean 'Mas Risanto' in user-facing strings
content = content.replace(
    'Sesuai aturan Mas Risanto, sistem mengecek 4 parameter:',
    'Mengacu pada standar tata kelola data TDC PLN NPS, sistem mengecek 4 parameter:'
)
content = content.replace(
    '<strong> Aturan Kearsipan (Mas Risanto):</strong> Data lama (<b>${escapeHtml(s.judul)}</b>, berlaku s/d ${fmt(s.tanggal_berlaku)}) <b>TETAP STAY</b> di tabel <code>riwayat_sertifikasi</code> dan tidak akan hilang/tertimpa.',
    '<strong> Standar Kearsipan Korporat:</strong> Data lama (<b>${escapeHtml(s.judul)}</b>, berlaku s/d ${fmt(s.tanggal_berlaku)}) tersimpan permanen di tabel <code>riwayat_sertifikasi</code> dan tidak akan terhapus/tertimpa.'
)
content = content.replace(
    '<strong> Bukti Integritas Data (Evaluasi Mas Risanto):</strong> Data sertifikat periode sebelumnya <b>TIDAK PERNAH HILANG</b> atau tertimpa saat dilakukan perpanjangan. Rekam jejak tetap tersimpan secara permanen pada tabel <code>riwayat_sertifikasi</code>.',
    '<strong> Integritas Arsip Data (Standar Tata Kelola TDC):</strong> Data sertifikat periode sebelumnya <b>tersimpan utuh dan permanen</b> saat dilakukan perpanjangan. Rekam jejak kearsipan tersimpan pada tabel <code>riwayat_sertifikasi</code>.'
)
content = content.replace(
    'Membuktikan ke Mas Risanto bahwa sertifikat periode lama TETAP STAY di riwayat_sertifikasi dan tidak hilang',
    'Arsip history sertifikat periode lama tetap tersimpan di riwayat_sertifikasi.'
)
content = content.replace(
    '<!-- Demo Role Switcher untuk Evaluasi bersama Mas Risanto -->',
    '<!-- Role Switcher Cepat -->'
)
content = content.replace(
    '<!-- Diagram Batang (Bar Chart) & Diagram Oval (Donut Chart) Sesuai Arahan Mas Risanto -->',
    '<!-- Diagram Batang & Oval (Executive Summary) -->'
)
content = content.replace(
    "<!-- Tombol Toggle 'Lihat Detail' untuk Menyembunyikan/Membuka Tabel Rincian (Arahan Mas Risanto) -->",
    "<!-- Toggle Kontrol Sembunyikan/Tampilkan Tabel Detail -->"
)
content = content.replace(
    '<!-- EXECUTIVE DASHBOARD MANAJEMEN (AKTOR KE-4: MANAJEMEN - ARAHAN MAS RISANTO) -->',
    '<!-- EXECUTIVE DASHBOARD MANAJEMEN -->'
)
content = content.replace(
    '<!-- Grafik Batang & Oval/Donut (Sesuai Permintaan Mas Risanto) -->',
    '<!-- Grafik Batang & Oval (Executive Overview) -->'
)
content = content.replace(
    '<!-- Toggle Kontrol Sembunyikan/Tampilkan Tabel Detail (Permintaan Khusus Mas Risanto) -->',
    '<!-- Toggle Kontrol Sembunyikan/Tampilkan Tabel Detail -->'
)
content = content.replace(
    '// 1. Menu Kelola Kode Jabatan: HANYA muncul dan bisa diakses oleh Admin TDC! (Aturan Mutlak Mas Risanto)',
    '// 1. Menu Kelola Kode Jabatan: HANYA muncul dan bisa diakses oleh Admin TDC (RBAC Guard)'
)
content = content.replace(
    '/* Simulasi Role Demo Interaktif (Fitur Khusus Fawwaz untuk Demo Bersama Mas Risanto) */',
    '/* Simulasi Role Pengguna */'
)
content = content.replace(
    '/* Executive Dashboard Manajemen (Aktor ke-4 - Arahan Mas Risanto) */',
    '/* Executive Dashboard Manajemen */'
)
content = content.replace(
    '// Sinkronisasi Akun Riil PLN NPS (Mas Risanto, Mbak Sekar, & Database Seeder)',
    '// Sinkronisasi Akun Pegawai PLN NPS'
)

# 4. Reminder control bar & select styling (SS 3)
old_reminder_html = '''          <div style="margin-bottom:10px;font-size:12px;">
            Ingatkan
            <select class="reminder-sel" id="reminderMonths">
              <option value="1">H-1 bulan</option>
              <option value="2" selected>H-2 bulan</option>
              <option value="3">H-3 bulan</option>
              <option value="6">H-6 bulan</option>
            </select>
            sebelum expired
          </div>'''

new_reminder_html = '''          <div class="reminder-control-bar">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="10"></circle><polyline points="12 6 12 12 16 14"></polyline></svg>
            <span>Tampilkan sertifikat yang akan kadaluarsa dalam:</span>
            <select class="reminder-sel" id="reminderMonths" onchange="renderReminderTable()">
              <option value="1">H-1 Bulan (Mendesak)</option>
              <option value="2" selected>H-2 Bulan (Standar)</option>
              <option value="3">H-3 Bulan (Perencanaan)</option>
              <option value="6">H-6 Bulan (Awal)</option>
            </select>
            <span style="color:var(--text-muted);font-size:11.5px;">sebelum masa berlaku habis</span>
          </div>'''

content = content.replace(old_reminder_html, new_reminder_html)

# Add CSS for .reminder-control-bar, .reminder-sel, .role-sel-inline, and modal overflow fix (SS 3 & SS 5)
css_to_add = '''
/* Reminder Control Bar (SS 3 Refinement) */
.reminder-control-bar {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 8px 16px;
  background: var(--bg-subtle);
  border-radius: 20px;
  border: 1px solid var(--border-color);
  font-size: 12.5px;
  color: var(--text-main);
  margin-bottom: 14px;
  flex-wrap: wrap;
}
.reminder-sel {
  padding: 5px 12px;
  border-radius: 8px;
  border: 1px solid var(--border-color);
  background: var(--input-bg);
  color: var(--text-main);
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
  outline: none;
  transition: all 0.2s ease;
}
.reminder-sel:hover, .reminder-sel:focus {
  border-color: var(--pln-blue);
  box-shadow: 0 0 0 2px rgba(0, 120, 193, 0.15);
}

/* Modal Layout & Horizontal Scroll Isolation (SS 5 Fix) */
.modal {
  background: var(--modal-bg);
  border-radius: 14px;
  max-width: 720px;
  width: 92%;
  max-height: 88vh;
  overflow-y: auto;
  overflow-x: hidden !important; /* Mencegah seluruh isi modal bergeser ke samping */
  padding: 24px 28px;
  border: 1px solid var(--border-color);
  box-shadow: var(--shadow);
  color: var(--text-main);
  position: relative;
}
.table-scroll-container-sm {
  max-height: 380px;
  overflow-y: auto;
  overflow-x: auto !important; /* HANYA tabel di dalam container yang bergeser ke samping */
  border: 1px solid var(--border-color);
  border-radius: 8px;
  background: var(--bg-card);
  margin-top: 8px;
  width: 100%;
}
.mini-table {
  width: 100%;
  min-width: 580px;
  border-collapse: separate;
  border-spacing: 0;
  font-size: 12.5px;
}

/* User Management Inline Role Selector & Badges (SS 2 Fix) */
.role-sel-inline {
  padding: 5px 10px;
  border-radius: 8px;
  border: 1px solid var(--border-color);
  background: var(--input-bg);
  color: var(--text-main);
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
  outline: none;
}
.role-sel-inline:focus {
  border-color: var(--pln-blue);
}
.badge-role {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 11px;
  padding: 4px 10px;
  border-radius: 20px;
  font-weight: 700;
  color: #fff;
  white-space: nowrap;
}

/* Dark Mode Contrast for Topbar & Controls */
[data-theme="dark"] .role-switcher-bar {
  background: #1A1B20;
  border-color: #2F313D;
  color: #F3F4F6;
}
[data-theme="dark"] .role-switcher-bar select {
  color: #F3F4F6;
}
[data-theme="dark"] .role-switcher-bar select option {
  background: #1A1B20;
  color: #F3F4F6;
}
[data-theme="dark"] .theme-toggle-btn {
  background: #1A1B20;
  border-color: #2F313D;
  color: #F3F4F6;
}
[data-theme="dark"] .reminder-control-bar {
  background: #1A1B20;
  border-color: #2F313D;
}
'''

if '/* Reminder Control Bar (SS 3 Refinement) */' not in content:
    content = content.replace('/* Cards & KPI Grid (Refrensi UI) */', css_to_add + '\n/* Cards & KPI Grid (Refrensi UI) */')

# 5. Fix Export Excel Buttons to call filtered exports (SS 4)
content = content.replace(
    '<button class="btn btn-outline" onclick="exportExcel(state.sertifikasi.filter(s=>!s.is_history),\'sertifikasi\',\'Sertifikasi\')">⬇ Export Excel</button>',
    '<button class="btn btn-outline" onclick="exportFilteredSertExcel()"><svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"></path><polyline points="7 10 12 15 17 10"></polyline><line x1="12" y1="15" x2="12" y2="3"></line></svg> Export Excel</button>'
)

content = content.replace(
    '<button class="btn btn-outline" onclick="exportExcel(state.pelatihan.filter(l=>!l.is_history),\'pelatihan\',\'Pelatihan\')">⬇ Export Excel</button>',
    '<button class="btn btn-outline" onclick="exportFilteredLatExcel()"><svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"></path><polyline points="7 10 12 15 17 10"></polyline><line x1="12" y1="15" x2="12" y2="3"></line></svg> Export Excel</button>'
)

# 6. Add Filtered Export JavaScript functions
filtered_export_js = '''
/* Filtered Export Excel: Sesuai Kombinasi Filter Aktif (SS 4) */
function getFilteredSertifikasiData(){
  const baseAll = state.sertifikasi.filter(s=>!s.is_history);
  const q = (document.getElementById('sertSearch')?.value||'').toLowerCase();
  const stF = document.getElementById('sertStatusFilter')?.value || '';
  const jF = document.getElementById('sertJenisFilter')?.value || '';
  const yF = document.getElementById('sertYearFilter')?.value || '';
  const judF = document.getElementById('sertJudulFilter')?.value || '';
  const isPerson = state.role==='person';
  let rows = baseAll;
  if(isPerson && state.currentUser) rows = rows.filter(s=>s.nid===state.currentUser.nid);
  rows = rows.map(s=>({...s, st: certStatus(s)}));
  return rows.filter(s=> (s.nama.toLowerCase().includes(q)||s.nid.toLowerCase().includes(q)) &&
    (!stF || s.st===stF) && (!jF || s.provider===jF) && (!yF || s.tanggal_kegiatan.getFullYear()===Number(yF)) &&
    (!judF || s.judul===judF));
}

function exportFilteredSertExcel(){
  const filtered = getFilteredSertifikasiData();
  if(!filtered.length){
    alert('Tidak ada data sertifikasi yang cocok dengan filter aktif saat ini.');
    return;
  }
  const pegMap = Object.fromEntries(state.pegawai.map(p=>[p.nid,p]));
  const exportRows = filtered.map(s => ({
    "NID": s.nid,
    "Nama Pegawai": s.nama,
    "Kode Jabatan": pegMap[s.nid]?.kode_jabatan || "-",
    "Judul Sertifikasi": s.judul,
    "Jenis Kompetensi": s.jenis_kompetensi || "-",
    "Lembaga / Provider": s.provider,
    "Kode Sertifikasi": s.kode_sertifikasi || "-",
    "Nomor Sertifikat": s.nomor_sertifikat || "-",
    "Tanggal Kegiatan": fmt(s.tanggal_kegiatan),
    "Tanggal Berlaku": fmt(s.tanggal_berlaku),
    "Perpanjangan Ke": s.perpanjangan_ke || 0,
    "Status Masa Berlaku": s.st
  }));
  const ws = XLSX.utils.json_to_sheet(exportRows);
  const wb = XLSX.utils.book_new();
  XLSX.utils.book_append_sheet(wb, ws, "Sertifikasi");
  XLSX.writeFile(wb, `Laporan_Sertifikasi_TDC_PLN_${new Date().toISOString().slice(0,10)}.xlsx`);
}

function getFilteredPelatihanData(){
  const baseAll = state.pelatihan.filter(l=>!l.is_history);
  const q = (document.getElementById('latSearch')?.value||'').toLowerCase();
  const yF = document.getElementById('latYearFilter')?.value || '';
  const isPerson = state.role==='person';
  let rows = baseAll;
  if(isPerson && state.currentUser) rows = rows.filter(l=>l.nid===state.currentUser.nid);
  return rows.filter(l=> (l.nama.toLowerCase().includes(q)||l.nid.toLowerCase().includes(q)||l.judul.toLowerCase().includes(q)) &&
    (!yF || (l.tanggal_mulai && l.tanggal_mulai.getFullYear()===Number(yF))));
}

function exportFilteredLatExcel(){
  const filtered = getFilteredPelatihanData();
  if(!filtered.length){
    alert('Tidak ada data pelatihan yang cocok dengan filter saat ini.');
    return;
  }
  const exportRows = filtered.map(l => ({
    "NID": l.nid,
    "Nama Pegawai": l.nama,
    "Judul Pelatihan": l.judul,
    "Jenis Kompetensi": l.jenis_kompetensi || "-",
    "Penyelenggara / Provider": l.provider,
    "Tanggal Mulai": fmt(l.tanggal_mulai),
    "Tanggal Selesai": fmt(l.tanggal_selesai),
    "Status Pelatihan": l.status
  }));
  const ws = XLSX.utils.json_to_sheet(exportRows);
  const wb = XLSX.utils.book_new();
  XLSX.utils.book_append_sheet(wb, ws, "Pelatihan");
  XLSX.writeFile(wb, `Laporan_Pelatihan_TDC_PLN_${new Date().toISOString().slice(0,10)}.xlsx`);
}
'''

if 'function exportFilteredSertExcel()' not in content:
    content = content.replace('/* Export Excel */', filtered_export_js + '\n/* Export Excel */')

# 7. Add Ahmad Dafa Salam to frontend initial mock data
dafa_peg_js = '''    { nid: "9924001A", nama: "Ahmad Dafa Salam", email: "Ahmaddafa1017@gmail.com", jabatan: "Lead System & Monitoring Engineer", kode_jabatan: "JBT-TDC-01", unit: "Divisi TDC Pusat" },'''

if 'Ahmaddafa1017@gmail.com' not in content:
    content = content.replace(
        '{ nid: "9510004D", nama: "Budi Santoso", email: "budi.santoso@plnnusantarapower.co.id", jabatan: "Junior Engineer Turbin", kode_jabatan: "JBT-KIT-01", unit: "Unit Pembangkitan Gresik" },',
        '{ nid: "9510004D", nama: "Budi Santoso", email: "budi.santoso@plnnusantarapower.co.id", jabatan: "Junior Engineer Turbin", kode_jabatan: "JBT-KIT-01", unit: "Unit Pembangkitan Gresik" },\n' + dafa_peg_js
    )

dafa_sert_js = '''    {
      id: "SRT_DAFA_01",
      nid: "9924001A",
      nama: "Ahmad Dafa Salam",
      email: "Ahmaddafa1017@gmail.com",
      judul: "Sertifikasi Pemeliharaan Sistem & K3 Kelistrikan",
      jenis_kompetensi: "Pembangkitan & K3",
      provider: "DJK Kementerian ESDM / BNSP",
      kode_sertifikasi: "SKT-KIT-01",
      nomor_sertifikat: "No. 772/DJK-LISTRIK/2023",
      tanggal_kegiatan: new Date(Date.now() - 3 * 365 * 86400000 + 5 * 86400000),
      tanggal_berlaku: new Date(Date.now() + 5 * 86400000), // Sisa 5 hari (H-5)
      status: "WARNING",
      perpanjangan_ke: 0,
      is_history: 0,
      sertifikat_pdf: ""
    },'''

if 'SRT_DAFA_01' not in content:
    content = content.replace(
        'sertifikasi: [',
        'sertifikasi: [\n' + dafa_sert_js
    )

# 8. User Management Role Styling (SS 2)
# Ensure roleColor logic handles staff with proper cyan background
old_user_row = '''        <td><span class="badge-role" style="background:${roleColor}">${ROLE_LABEL[role]||role}</span></td>
        <td><select class="role-sel-inline" onchange="setUserRole('${p.nid}',this.value)" ${isAdmin?'':'disabled'}>'''

new_user_row = '''        <td><span class="badge-role" style="background:${roleColor};color:#ffffff;font-weight:700;">${ROLE_LABEL[role]||role}</span></td>
        <td><select class="role-sel-inline" onchange="setUserRole('${p.nid}',this.value)" ${isAdmin?'':'disabled'}>'''

content = content.replace(old_user_row, new_user_row)

with open('views/index.html', 'w', encoding='utf-8') as f:
    f.write(content)

with open('Web_PLN NPS.html', 'w', encoding='utf-8') as f:
    f.write(content)

print('Patch Round 2 successfully applied to views/index.html and Web_PLN NPS.html!')
