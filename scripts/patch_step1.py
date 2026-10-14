# -*- coding: utf-8 -*-
"""
Patch script for PLN NPS TDC Monitoring System UI refinements.
Addresses all user requests:
1. Delete footer note.
2. Refine see-more into .link-highlight.
3. Fix sidebar brand and toggle collision.
4. Remove hex codes from legend subtitle.
5. Remove illogical segmented tabs from Pegawai, Import, and Kode Jabatan.
6. Replace tofu / square glyphs in AKSI with crisp inline SVGs.
7. Support multi-file upload in bulk import (drop 5 files at once, choose multiple files).
8. Allow Staff to do Bulk Import.
"""
import re

with open('views/index.html', 'r', encoding='utf-8') as f:
    content = f.read()

# 1. Remove Footer Note
content = re.sub(
    r'<div class="footer-note">Program Studi Sains Data, Universitas Negeri Surabaya · Magang PT PLN Nusantara Power Services</div>\s*',
    '',
    content
)

# 2. Add .link-highlight and .icon-btn CSS
css_additions = '''
/* High-end Highlighted Text/Badge Link (No Clunky Button) */
.link-highlight {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 12px;
  font-weight: 600;
  color: var(--pln-blue);
  background: rgba(0, 162, 232, 0.1);
  padding: 4px 10px;
  border-radius: 6px;
  text-decoration: none;
  cursor: pointer;
  transition: all 0.2s ease;
  border: 1px solid rgba(0, 162, 232, 0.2);
}
.link-highlight:hover {
  background: var(--pln-blue);
  color: #ffffff;
  transform: translateX(2px);
}
[data-theme="dark"] .link-highlight {
  background: rgba(0, 162, 232, 0.18);
  color: #38bdf8;
  border-color: rgba(56, 189, 248, 0.3);
}
[data-theme="dark"] .link-highlight:hover {
  background: #0284c7;
  color: #ffffff;
}

/* Crisp Action Icon Buttons (Zero Emojis, Zero Tofu Boxes) */
.icon-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  border-radius: 6px;
  border: 1px solid var(--border-color);
  background: var(--bg-card);
  color: var(--text-muted);
  cursor: pointer;
  transition: all 0.15s ease;
  padding: 0;
  margin: 0 2px;
}
.icon-btn:hover:not(:disabled) {
  color: var(--pln-blue);
  border-color: var(--pln-blue);
  background: rgba(0, 162, 232, 0.08);
}
.icon-btn.pdf {
  color: #dc2626;
}
.icon-btn.pdf:hover:not(:disabled) {
  color: #b91c1c;
  border-color: #dc2626;
  background: rgba(220, 38, 38, 0.08);
}
.icon-btn.renew:hover:not(:disabled) {
  color: #16a34a;
  border-color: #16a34a;
  background: rgba(22, 163, 74, 0.08);
}
.icon-btn:disabled {
  opacity: 0.3;
  cursor: not-allowed;
  border-color: transparent;
  background: transparent;
}
[data-theme="dark"] .icon-btn {
  background: rgba(255, 255, 255, 0.05);
  border-color: rgba(255, 255, 255, 0.12);
  color: #94a3b8;
}
[data-theme="dark"] .icon-btn:hover:not(:disabled) {
  background: rgba(56, 189, 248, 0.15);
  color: #38bdf8;
  border-color: #38bdf8;
}
[data-theme="dark"] .icon-btn.pdf {
  color: #f87171;
}
[data-theme="dark"] .icon-btn.pdf:hover:not(:disabled) {
  background: rgba(239, 68, 68, 0.15);
  color: #ef4444;
  border-color: #ef4444;
}
.modal .close::before {
  content: '×';
  display: block;
}
'''

if '/* High-end Highlighted Text/Badge Link' not in content:
    content = content.replace('/* Layout: Fixed Stay Sidebar */', css_additions + '\n/* Layout: Fixed Stay Sidebar */')

# 3. Replace see-more buttons with link-highlight
content = re.sub(
    r'<button class="see-more" onclick="goToHistory\(\)">Lihat selengkapnya →</button>',
    '<a href="javascript:void(0)" class="link-highlight" onclick="goToHistory()">Lihat selengkapnya &rarr;</a>',
    content
)

# 4. Remove Hex Codes from Legend Subtitle
content = content.replace(
    'Jumlah sertifikat: <span class="dot-indicator aktif"></span> Aktif (#16A34A), <span class="dot-indicator warn"></span> Warning (#EAB308), <span class="dot-indicator danger"></span> Expired (#DC2626)',
    'Status masa berlaku: <span class="dot-indicator aktif"></span> Aktif &nbsp;|&nbsp; <span class="dot-indicator warn"></span> Mendekati Expired &nbsp;|&nbsp; <span class="dot-indicator danger"></span> Kadaluarsa'
)

# 5. Fix Brand and Toggle Overlap
old_brand_html = '''    <div class="brand">
      <div class="brand-left">
        <img src="/public/pln_logo.png" alt="PLN Logo" class="logo-img" onerror="this.src='public/pln_logo.png'">
        <div class="brand-text">
          <h1>PLN Nusantara Power Services</h1>
          <p>Monitoring Pelatihan & Sertifikasi</p>
        </div>
      </div>
      <button class="sidebar-toggle-btn" onclick="toggleSidebar()" title="Kecilkan / Lebarkan Sidebar">
        <svg id="sbToggleIcon" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polyline points="15 18 9 12 15 6"></polyline></svg>
      </button>
    </div>'''

new_brand_html = '''    <div class="brand">
      <div class="brand-left">
        <img src="/public/pln_logo.png" alt="PLN Logo" class="logo-img" onerror="this.src='public/pln_logo.png'">
        <div class="brand-text">
          <h1>PLN NPS TDC</h1>
          <p>Monitoring Sertifikasi</p>
        </div>
      </div>
      <button class="sidebar-toggle-btn" onclick="toggleSidebar()" title="Kecilkan / Lebarkan Sidebar">
        <svg id="sbToggleIcon" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><polyline points="15 18 9 12 15 6"></polyline></svg>
      </button>
    </div>'''

content = content.replace(old_brand_html, new_brand_html)

# Brand CSS refinement
old_brand_css = '''.brand { padding: 18px 16px 14px; border-bottom: 1px solid var(--sidebar-border); display: flex; align-items: center; justify-content: space-between; gap: 10px; }
.brand-left { display: flex; align-items: center; gap: 10px; min-width: 0; }
.brand .logo-img { width: 34px; height: 34px; border-radius: 8px; background: #fff; padding: 2px; object-fit: contain; flex-shrink: 0; }
.brand h1 { font-size: 13px; margin: 0 0 2px; font-weight: 700; letter-spacing: .2px; color: #fff; line-height: 1.3; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.brand p { font-size: 11px; color: var(--sidebar-text-muted); margin: 0; white-space: nowrap; }

.sidebar-toggle-btn { background: none; border: none; color: var(--sidebar-text-muted); padding: 5px; border-radius: 6px; cursor: pointer; display: flex; align-items: center; justify-content: center; transition: all 0.15s ease; flex-shrink: 0; }
.sidebar-toggle-btn:hover { background: var(--bg-sidebar-hover); color: #fff; }'''

new_brand_css = '''.brand { padding: 16px 14px 14px; border-bottom: 1px solid var(--sidebar-border); display: flex; align-items: center; justify-content: space-between; gap: 8px; }
.brand-left { display: flex; align-items: center; gap: 10px; min-width: 0; flex: 1; }
.brand .logo-img { width: 32px; height: 32px; border-radius: 6px; background: #fff; padding: 2px; object-fit: contain; flex-shrink: 0; }
.brand-text { min-width: 0; flex: 1; }
.brand h1 { font-size: 13px; margin: 0; font-weight: 700; color: #fff; line-height: 1.25; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.brand p { font-size: 11px; color: var(--sidebar-text-muted); margin: 2px 0 0; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }

.sidebar-toggle-btn { width: 28px; height: 28px; background: rgba(255, 255, 255, 0.08); border: 1px solid rgba(255, 255, 255, 0.12); color: var(--sidebar-text-muted); border-radius: 6px; cursor: pointer; display: flex; align-items: center; justify-content: center; transition: all 0.2s ease; flex-shrink: 0; }
.sidebar-toggle-btn:hover { background: rgba(255, 255, 255, 0.2); color: #fff; }'''

content = content.replace(old_brand_css, new_brand_css)

# Collapsed Brand CSS
content = content.replace(
    '.sidebar.collapsed .brand { justify-content: center; padding: 18px 10px; }',
    '.sidebar.collapsed .brand { justify-content: center; padding: 14px 8px; flex-direction: column; gap: 8px; }\n.sidebar.collapsed .brand-left { justify-content: center; width: 100%; }\n.sidebar.collapsed .sidebar-toggle-btn { margin: 0 auto; }'
)

# 6. Remove Segmented Tab Nav from Pegawai, Import, and Kode
tab_pegawai = '''    <!-- Segmented Sub-Navigation: Master Data Hub -->
    <div class="segmented-tab-nav">
      <div class="tab-pill-group">
        <button class="tab-pill-btn active" onclick="activateView('pegawai')">Data Master Pegawai</button>
        <button class="tab-pill-btn" onclick="activateView('kode')">Kelola Kode Jabatan (Admin)</button>
        <button class="tab-pill-btn" onclick="activateView('import')">Bulk Import Excel</button>
      </div>
    </div>\n'''

tab_import = '''    <!-- Segmented Sub-Navigation: Master Data Hub -->
    <div class="segmented-tab-nav">
      <div class="tab-pill-group">
        <button class="tab-pill-btn" onclick="activateView('pegawai')">Data Master Pegawai</button>
        <button class="tab-pill-btn" onclick="activateView('kode')">Kelola Kode Jabatan (Admin)</button>
        <button class="tab-pill-btn" class="tab-pill-btn active" onclick="activateView('import')">Bulk Import Excel</button>
      </div>
    </div>\n'''

tab_kode = '''    <!-- Segmented Sub-Navigation: Master Data Hub -->
    <div class="segmented-tab-nav">
      <div class="tab-pill-group">
        <button class="tab-pill-btn" onclick="activateView('pegawai')">Data Master Pegawai</button>
        <button class="tab-pill-btn" class="tab-pill-btn active" onclick="activateView('kode')">Kelola Kode Jabatan (Admin)</button>
        <button class="tab-pill-btn" onclick="activateView('import')">Bulk Import Excel</button>
      </div>
    </div>\n'''

content = content.replace(tab_pegawai, '')
content = content.replace(tab_import, '')
content = content.replace(tab_kode, '')

# Rename button tambah karyawan to tambah pegawai
content = content.replace('+ Tambah Data Karyawan', '+ Tambah Pegawai')

# 7. Allow Staff to do Bulk Import
content = content.replace(
    "const importPanel = document.getElementById('importPanel'); if(importPanel) importPanel.classList.toggle('locked', !isAdmin);",
    "const importPanel = document.getElementById('importPanel'); if(importPanel) importPanel.classList.toggle('locked', !canManage);"
)

# 8. Fix Action Buttons in renderSertTable
new_sert_actions = '''      <td>
        <button class="icon-btn renew" title="Perpanjang Sertifikasi" onclick="event.stopPropagation();openPerpanjangModal('${s.id}')" ${canEdit?'':'disabled'}><svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polyline points="23 4 23 10 17 10"></polyline><polyline points="1 20 1 14 7 14"></polyline><path d="M3.51 9a9 9 0 0 1 14.85-3.36L23 10M1 14l4.64 4.36A9 9 0 0 0 20.49 15"></path></svg></button>
        <button class="icon-btn" title="Lihat Riwayat / History Sertifikat Lama" onclick="event.stopPropagation();openRiwayatModal('${s.id}')"><svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="10"></circle><polyline points="12 6 12 12 16 14"></polyline></svg></button>
        <button class="icon-btn" title="Edit / Ganti Scan Sertifikat (jika salah upload)" onclick="event.stopPropagation();openEditScanModal('${s.id}','sertifikasi')" ${canEdit?'':'disabled'}><svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M11 4H4a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7"></path><path d="M18.5 2.5a2.121 2.121 0 0 1 3 3L12 15l-4 1 1-4 9.5-9.5z"></path></svg></button>
        <button class="icon-btn pdf" title="${hasPdf?'Download PDF Sertifikat':'Belum ada file PDF'}" onclick="event.stopPropagation();downloadCertPdf('${s.id}')" ${hasPdf?'':'disabled'}><svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"></path><polyline points="14 2 14 8 20 8"></polyline><line x1="16" y1="13" x2="8" y2="13"></line><line x1="16" y1="17" x2="8" y2="17"></line></svg></button>
      </td>'''

content = re.sub(
    r'<td>\s*<button class="icon-btn" title="Perpanjang Sertifikasi"[^\>]*>.*?</button>\s*<button class="icon-btn" title="Lihat Riwayat / History Sertifikat Lama"[^\>]*>.*?</button>\s*<button class="icon-btn" title="Edit / Ganti Scan Sertifikat[^\"]*"[^\>]*>.*?</button>\s*<button class="icon-btn pdf"[^\>]*>.*?</button>\s*</td>',
    new_sert_actions.strip(),
    content
)

# 9. Fix Action Buttons in renderLatTable
new_lat_actions = '''      <td>
        <button class="icon-btn renew" title="Perbarui Pelatihan" onclick="event.stopPropagation();openPerpanjangLatModal('${l.id}')" ${canEdit?'':'disabled'}><svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polyline points="23 4 23 10 17 10"></polyline><polyline points="1 20 1 14 7 14"></polyline><path d="M3.51 9a9 9 0 0 1 14.85-3.36L23 10M1 14l4.64 4.36A9 9 0 0 0 20.49 15"></path></svg></button>
        <button class="icon-btn" title="Edit / Ganti Scan Bukti Pelatihan (jika salah upload)" onclick="event.stopPropagation();openEditScanModal('${l.id}','pelatihan')" ${canEdit?'':'disabled'}><svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M11 4H4a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7"></path><path d="M18.5 2.5a2.121 2.121 0 0 1 3 3L12 15l-4 1 1-4 9.5-9.5z"></path></svg></button>
        <button class="icon-btn pdf" title="${hasPdf?'Download Sertifikat PDF':'Belum ada file PDF'}" onclick="event.stopPropagation();downloadLatPdf('${l.id}')" ${hasPdf?'':'disabled'}><svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"></path><polyline points="14 2 14 8 20 8"></polyline><line x1="16" y1="13" x2="8" y2="13"></line><line x1="16" y1="17" x2="8" y2="17"></line></svg></button>
      </td>'''

content = re.sub(
    r'<td>\s*<button class="icon-btn" title="Perbarui Pelatihan"[^\>]*>.*?</button>\s*<button class="icon-btn" title="Edit / Ganti Scan Bukti Pelatihan[^\"]*"[^\>]*>.*?</button>\s*<button class="icon-btn pdf"[^\>]*>.*?</button>\s*</td>',
    new_lat_actions.strip(),
    content
)

# 10. Fix Action Buttons in renderHistory (around line 1848)
new_hist_actions = '''      <td>
        <button class="icon-btn" title="Lihat Riwayat / History" onclick="event.stopPropagation();openRiwayatModal('${s.id}')"><svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="10"></circle><polyline points="12 6 12 12 16 14"></polyline></svg></button>
        <button class="icon-btn pdf" title="Unduh PDF" onclick="event.stopPropagation();downloadCertPdf('${s.id}')"><svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"></path><polyline points="14 2 14 8 20 8"></polyline><line x1="16" y1="13" x2="8" y2="13"></line><line x1="16" y1="17" x2="8" y2="17"></line></svg></button>
      </td>'''

content = re.sub(
    r'<td>\s*<button class="icon-btn" title="Lihat Riwayat / History"[^\>]*>.*?</button>\s*<button class="icon-btn pdf" title="Unduh PDF"[^\>]*>.*?</button>\s*</td>',
    new_hist_actions.strip(),
    content
)

# 11. Fix Mini Table Download PDF buttons in modals
pdf_icon_svg = '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"></path><polyline points="14 2 14 8 20 8"></polyline><line x1="16" y1="13" x2="8" y2="13"></line><line x1="16" y1="17" x2="8" y2="17"></line></svg>'

content = content.replace(
    "<button class=\"icon-btn pdf\" title=\"Download PDF\" onclick=\"downloadCertPdf('${s.id}')\"></button>",
    f"<button class=\"icon-btn pdf\" title=\"Unduh PDF\" onclick=\"downloadCertPdf('${{s.id}}')\">{pdf_icon_svg}</button>"
)
content = content.replace(
    "<button class=\"icon-btn pdf\" title=\"Download PDF\" onclick=\"downloadLatPdf('${l.id}')\"></button>",
    f"<button class=\"icon-btn pdf\" title=\"Unduh PDF\" onclick=\"downloadLatPdf('${{l.id}}')\">{pdf_icon_svg}</button>"
)
content = content.replace(
    "<button class=\"icon-btn pdf\" title=\"Unduh Arsip PDF Lama\" onclick=\"downloadCertPdf('${h.id}')\" ${hasPdf?'':'disabled'}> PDF Lama</button>",
    f"<button class=\"icon-btn pdf\" title=\"Unduh Arsip PDF Lama\" onclick=\"downloadCertPdf('${{h.id}}')\" ${{hasPdf?'':'disabled'}}>{pdf_icon_svg}</button>"
)

# 12. Update File Inputs with multiple attribute
content = content.replace(
    '<input type="file" id="fileInput" accept=".xlsx,.xls" style="font-size:12px;">',
    '<input type="file" id="fileInput" multiple accept=".xlsx,.xls" style="font-size:12px;">'
)
content = content.replace(
    '<input type="file" id="fileInputSertMassal" accept=".xlsx,.xls">',
    '<input type="file" id="fileInputSertMassal" multiple accept=".xlsx,.xls">'
)
content = content.replace(
    '<input type="file" id="fileInputLatMassal" accept=".xlsx,.xls">',
    '<input type="file" id="fileInputLatMassal" multiple accept=".xlsx,.xls">'
)

# Add file queue list UI in Bulk Import
drop_zone_target = '<div class="note" style="margin-top:12px;">Menggunakan template 10 kolom standar PLN NPS TDC:'
if 'id="fileQueueWrap"' not in content:
    drop_zone_addition = '''<div id="fileQueueWrap" style="display:none;margin-top:14px;text-align:left;">
              <div style="font-size:12px;font-weight:700;color:var(--text-heading);margin-bottom:6px;">Berkas Terpilih (<span id="queueFileCount">0</span> berkas):</div>
              <div class="file-queue-list" id="queueList"></div>
            </div>\n            ''' + drop_zone_target
    content = content.replace(drop_zone_target, drop_zone_addition)

with open('views/index.html', 'w', encoding='utf-8') as f:
    f.write(content)

with open('Web_PLN NPS.html', 'w', encoding='utf-8') as f:
    f.write(content)

print('Step 1 UI Patches applied successfully to views/index.html and Web_PLN NPS.html!')
