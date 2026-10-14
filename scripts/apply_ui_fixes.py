import os

files = ['views/index.html', 'Web_PLN NPS.html']

for fn in files:
    with open(fn, 'r', encoding='utf-8') as f:
        c = f.read()

    # 1. Sub-nav pill HTML fix in view-pelatihan
    old_lat_nav = '''      <div class="tab-pill-group">
        <button class="tab-pill-btn" onclick="activateView('sertifikasi')">Data Sertifikasi</button>
        <button class="tab-pill-btn" class="tab-pill-btn active" onclick="activateView('pelatihan')">Pelatihan Pegawai</button>
        <button class="tab-pill-btn" onclick="activateView('history')">Riwayat & Arsip</button>
      </div>'''
    new_lat_nav = '''      <div class="tab-pill-group">
        <button class="tab-pill-btn" onclick="activateView('sertifikasi')">Data Sertifikasi</button>
        <button class="tab-pill-btn active" onclick="activateView('pelatihan')">Data Pelatihan</button>
        <button class="tab-pill-btn" onclick="activateView('history')">Riwayat & Arsip</button>
      </div>'''
    assert old_lat_nav in c, f'old_lat_nav not found in {fn}'
    c = c.replace(old_lat_nav, new_lat_nav)

    # 2. Sub-nav pill HTML fix in view-history
    old_hist_nav = '''      <div class="tab-pill-group">
        <button class="tab-pill-btn" onclick="activateView('sertifikasi')">Data Sertifikasi</button>
        <button class="tab-pill-btn" onclick="activateView('pelatihan')">Data Pelatihan</button>
        <button class="tab-pill-btn" class="tab-pill-btn active" onclick="activateView('history')">Riwayat Perpanjangan (ACID)</button>
      </div>'''
    new_hist_nav = '''      <div class="tab-pill-group">
        <button class="tab-pill-btn" onclick="activateView('sertifikasi')">Data Sertifikasi</button>
        <button class="tab-pill-btn" onclick="activateView('pelatihan')">Data Pelatihan</button>
        <button class="tab-pill-btn active" onclick="activateView('history')">Riwayat & Arsip</button>
      </div>'''
    assert old_hist_nav in c, f'old_hist_nav not found in {fn}'
    c = c.replace(old_hist_nav, new_hist_nav)

    # 3. CSS clean duplicate badge-role
    old_css_line = '.badge-role { background: var(--pln-blue); color: #fff; font-size: 11px; padding: 5px 12px; border-radius: 20px; font-weight: 600; }'
    if old_css_line in c:
        c = c.replace(old_css_line, '/* Consolidated badge-role below */')

    # 4. CSS rich badge-role classes (Admin Royal Blue vs Staff Emerald/Teal)
    old_badge_css = '''.badge-role {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 11px;
  padding: 4px 10px;
  border-radius: 20px;
  font-weight: 700;
  color: #fff;
  white-space: nowrap;
}'''
    new_badge_css = '''/* Distinct Role Badges & Colors (Admin Royal Blue vs Staff Emerald/Teal) */
.badge-role {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 11.5px;
  padding: 4px 10px;
  border-radius: 6px;
  font-weight: 700;
  letter-spacing: 0.3px;
  white-space: nowrap;
  transition: all 0.2s ease;
}
.badge-role.role-admin {
  background: #EFF6FF;
  color: #1D4ED8;
  border: 1px solid #BFDBFE;
}
[data-theme="dark"] .badge-role.role-admin {
  background: #172554;
  color: #93C5FD;
  border: 1px solid #1E40AF;
}
.badge-role.role-staff {
  background: #ECFDF5;
  color: #047857;
  border: 1px solid #A7F3D0;
}
[data-theme="dark"] .badge-role.role-staff {
  background: #064E3B;
  color: #34D399;
  border: 1px solid #059669;
}
.badge-role.role-manajemen {
  background: #F5F3FF;
  color: #6D28D9;
  border: 1px solid #DDD6FE;
}
[data-theme="dark"] .badge-role.role-manajemen {
  background: #2E1065;
  color: #C4B5FD;
  border: 1px solid #7C3AED;
}
.badge-role.role-viewer {
  background: #F1F5F9;
  color: #475569;
  border: 1px solid #CBD5E1;
}
[data-theme="dark"] .badge-role.role-viewer {
  background: #1E2024;
  color: #94A3B8;
  border: 1px solid #333740;
}'''
    assert old_badge_css in c, f'old_badge_css not found in {fn}'
    c = c.replace(old_badge_css, new_badge_css)

    # 5. Topbar initial badge
    old_topbar_badge = '<div class="badge-role" id="roleBadge">Admin TDC</div>'
    new_topbar_badge = '<div class="badge-role role-admin" id="roleBadge">Admin TDC (Super Admin)</div>'
    if old_topbar_badge in c:
        c = c.replace(old_topbar_badge, new_topbar_badge)

    # 6. Topbar badge in applyRole()
    old_apply_badge = '''  const badgeEl = document.getElementById('roleBadge');
  if(badgeEl){
    badgeEl.textContent = ROLE_LABEL[state.role] || state.role;
    badgeEl.style.background = isAdmin ? "var(--midblue)" : isStaff ? "var(--cyan)" : isManajemen ? "#8B5CF6" : "var(--gray-m)";
  }'''
    new_apply_badge = '''  const badgeEl = document.getElementById('roleBadge');
  if(badgeEl){
    badgeEl.textContent = ROLE_LABEL[state.role] || state.role;
    badgeEl.className = 'badge-role role-' + (state.role || 'viewer');
    badgeEl.style.background = '';
    badgeEl.style.color = '';
  }'''
    assert old_apply_badge in c, f'old_apply_badge not found in {fn}'
    c = c.replace(old_apply_badge, new_apply_badge)

    # 7. userMgmtTable rendering
    old_user_render = '''      const role = getRoleForNid(p.nid);
      const roleColor = role==='admin'?'var(--midblue)':role==='manajemen'?'#8B5CF6':role==='staff'?'var(--cyan)':'var(--gray-m)';
      return `<tr>
        <td><strong>${p.nama}</strong></td><td><code>${p.nid}</code></td>
        <td><span class="badge-role" style="background:${roleColor};color:#ffffff;font-weight:700;">${ROLE_LABEL[role]||role}</span></td>'''
    new_user_render = '''      const role = getRoleForNid(p.nid);
      return `<tr>
        <td><strong>${p.nama}</strong></td><td><code>${p.nid}</code></td>
        <td><span class="badge-role role-${role}">${ROLE_LABEL[role]||role}</span></td>'''
    assert old_user_render in c, f'old_user_render not found in {fn}'
    c = c.replace(old_user_render, new_user_render)

    # 8. activateView pill sync
    old_activate = '''  document.getElementById('pageTitle').textContent = VIEW_TITLES[v] || (btn ? btn.textContent.trim() : v);
  if(v==='dashboard') renderDashboard();'''
    new_activate = '''  document.getElementById('pageTitle').textContent = VIEW_TITLES[v] || (btn ? btn.textContent.trim() : v);

  // Sinkronisasi dinamis pill sub-navigasi (Data Sertifikasi, Data Pelatihan, Riwayat & Arsip)
  document.querySelectorAll('.tab-pill-btn').forEach(pb => {
    const fnStr = pb.getAttribute('onclick') || '';
    if (fnStr.includes(`'${v}'`) || fnStr.includes(`"${v}"`)) {
      pb.classList.add('active');
    } else {
      pb.classList.remove('active');
    }
  });

  if(v==='dashboard') renderDashboard();'''
    assert old_activate in c, f'old_activate not found in {fn}'
    c = c.replace(old_activate, new_activate)

    # 9. Clean VIEW_TITLES
    old_vt = '''  pelatihan:"Data Pelatihan Pegawai (Non-Expired)",
  uploadLat:"Upload Data Pelatihan",
  pegawai:"Data Pegawai & Karyawan",
  history:"Riwayat & Arsip Sertifikasi (Stay History)",
  import:"Bulk Import Ingestion Excel (Anti-Duplikat)",
  email:"Monitoring Notifikasi Email Korporat (H-60 / H-30)",'''
    new_vt = '''  pelatihan:"Data Pelatihan Pegawai",
  uploadLat:"Upload Data Pelatihan",
  pegawai:"Data Pegawai & Karyawan",
  history:"Riwayat & Arsip Sertifikasi",
  import:"Bulk Import Excel",
  email:"Monitoring Notifikasi Email Korporat",'''
    assert old_vt in c, f'old_vt not found in {fn}'
    c = c.replace(old_vt, new_vt)

    with open(fn, 'w', encoding='utf-8') as f:
        f.write(c)
    print(f'Successfully updated {fn}!')
