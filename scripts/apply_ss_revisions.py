import os

files = ['views/index.html', 'Web_PLN NPS.html']

for fn in files:
    with open(fn, 'r', encoding='utf-8') as f:
        c = f.read()

    # 1. SS 2 Fix: Role Switcher border in CSS
    old_role_css = '''.role-switcher-bar { display: flex; align-items: center; background: var(--input-bg); padding: 4px 12px; border-radius: 20px; border: 1px solid var(--input-border); font-size: 12px; }
.role-switcher-bar select { border: none; background: transparent; font-size: 12px; font-weight: 700; color: var(--text-heading); cursor: pointer; outline: none; }'''

    new_role_css = '''.role-switcher-bar {
  display: inline-flex;
  align-items: center;
  background: var(--input-bg);
  padding: 4px 12px;
  border-radius: 20px;
  border: 1px solid var(--input-border);
  font-size: 12px;
}
.role-switcher-bar select, #demoRoleSwitch {
  border: 0 !important;
  outline: 0 !important;
  background: transparent !important;
  box-shadow: none !important;
  -webkit-appearance: none;
  -moz-appearance: none;
  appearance: none;
  padding: 2px 20px 2px 6px;
  font-size: 12px;
  font-weight: 700;
  color: var(--text-heading);
  cursor: pointer;
  background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='11' height='11' viewBox='0 0 24 24' fill='none' stroke='%230078C1' stroke-width='2.5'%3E%3Cpolyline points='6 9 12 15 18 9'%3E%3C/polyline%3E%3C/svg%3E");
  background-repeat: no-repeat;
  background-position: right 2px center;
}
.role-switcher-bar select:focus, #demoRoleSwitch:focus {
  border: 0 !important;
  outline: 0 !important;
  box-shadow: none !important;
}'''

    assert old_role_css in c, f'old_role_css not found in {fn}'
    c = c.replace(old_role_css, new_role_css)

    # 2. Login Page Background Image & Glassmorphism Card
    old_login_css = '''.login-wrap { position: fixed; inset: 0; background: var(--modal-overlay); display: flex; align-items: center; justify-content: center; z-index: 100; backdrop-filter: blur(4px); }
.login-card { background: var(--modal-bg); border-radius: 16px; padding: 32px 30px; width: 380px; max-width: 90%; box-shadow: 0 20px 50px rgba(0,0,0,.3); border: 1px solid var(--border-color); color: var(--text-main); }'''

    new_login_css = '''/* Login Dialog with Premium Corporate BG Image */
.login-wrap {
  position: fixed;
  inset: 0;
  background-image: linear-gradient(135deg, rgba(15, 23, 42, 0.80) 0%, rgba(0, 51, 102, 0.72) 100%),
                    url('/public/bg_login.jpg'),
                    url('public/bg_login.jpg'),
                    url('BG login page.jpg');
  background-size: cover;
  background-position: center;
  background-repeat: no-repeat;
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 100;
  backdrop-filter: blur(3px);
  -webkit-backdrop-filter: blur(3px);
}
.login-card {
  background: rgba(255, 255, 255, 0.94);
  backdrop-filter: blur(20px);
  -webkit-backdrop-filter: blur(20px);
  border-radius: 20px;
  padding: 36px 34px;
  width: 410px;
  max-width: 92%;
  box-shadow: 0 25px 60px rgba(0, 0, 0, 0.45);
  border: 1px solid rgba(255, 255, 255, 0.5);
  color: var(--text-main);
  animation: fade .25s ease;
}
[data-theme="dark"] .login-wrap {
  background-image: linear-gradient(135deg, rgba(10, 15, 26, 0.88) 0%, rgba(5, 25, 55, 0.82) 100%),
                    url('/public/bg_login.jpg'),
                    url('public/bg_login.jpg'),
                    url('BG login page.jpg');
  background-size: cover;
  background-position: center;
}
[data-theme="dark"] .login-card {
  background: rgba(20, 24, 33, 0.94);
  border-color: rgba(255, 255, 255, 0.12);
  box-shadow: 0 25px 60px rgba(0, 0, 0, 0.7);
}'''

    assert old_login_css in c, f'old_login_css not found in {fn}'
    c = c.replace(old_login_css, new_login_css)

    # 3. Add PLN brand header to login-card HTML
    old_login_html = '''<!-- LOGIN SCREEN -->
<div class="login-wrap" id="loginScreen">
  <div class="login-card">
    <h2>Masuk ke Sistem</h2>'''

    new_login_html = '''<!-- LOGIN SCREEN -->
<div class="login-wrap" id="loginScreen">
  <div class="login-card">
    <div style="display:flex;align-items:center;gap:12px;margin-bottom:18px;">
      <img src="/public/pln_logo.png" alt="PLN Logo" onerror="this.src='public/pln_logo.png'" style="height:36px;object-fit:contain;">
      <div>
        <div style="font-size:15px;font-weight:800;color:var(--text-heading);line-height:1.2;">PLN NPS TDC</div>
        <div style="font-size:11px;color:var(--text-muted);font-weight:600;">Sistem Monitoring Terpadu</div>
      </div>
    </div>
    <h2>Masuk ke Sistem</h2>'''

    assert old_login_html in c, f'old_login_html not found in {fn}'
    c = c.replace(old_login_html, new_login_html)

    # 4. SS 3 & SS 4: Email Monitoring Header, Spacing, KPI Cards
    old_email_panel = '''          <div class="panel-header" style="flex-wrap:wrap;gap:12px;margin-bottom:14px;">
            <div>
              <h3 style="margin:0;color:var(--text-heading);"> Panel Monitoring Notifikasi Email Korporat (H-60 &amp; H-30)</h3>
              <p class="note" style="margin:4px 0 0;">Pengingat otomatis dikirim ke <b>Email Resmi Pegawai (@plnnusantarapower.co.id)</b> dan di-CC ke <b>Tim Perencanaan TDC (perencanaan.tdc@plnnusantarapower.co.id)</b> sebagai dasar penganggaran pelatihan ulang.</p>
            </div>
            <!-- Trigger Scan Button (POST /api/notifications/email/trigger-scan) -->
            <button class="btn btn-primary" onclick="triggerEmailScanManual()" style="background:#0078C1;display:flex;align-items:center;gap:8px;font-weight:700;">
               Jalankan Pengecekan &amp; Trigger Email Sekarang
            </button>
          </div>

          <!-- Stat Cards Monitoring Email -->
          <div class="kpi-grid" style="grid-template-columns:repeat(4,1fr);margin-bottom:20px;">
            <div class="kpi" style="border-left-color:var(--text-heading);">
              <div class="num" id="emailStatTotal">3</div>
              <div class="label">Total Pengingat Terkirim</div>
            </div>
            <div class="kpi warn" style="border-left-color:#EAB308;">
              <div class="num" id="emailStatWarning" style="color:#D97706;">1</div>
              <div class="label">Pengingat H-60 &amp; H-30</div>
            </div>
            <div class="kpi danger" style="border-left-color:#DC2626;">
              <div class="num" id="emailStatExpired" style="color:#DC2626;">2</div>
              <div class="label">Pemberitahuan Expired</div>
            </div>
            <div class="kpi" style="border-left-color:var(--cyan);">
              <div class="num" style="font-size:16px;margin-top:6px;color:var(--text-heading);">07:30 WIB</div>
              <div class="label">Jadwal Scan Otomatis Harian</div>
            </div>
          </div>'''

    new_email_panel = '''          <div class="panel-header" style="flex-direction:column;align-items:flex-start;gap:14px;margin-bottom:18px;">
            <div>
              <h3 style="margin:0;color:var(--text-heading);">Panel Monitoring Notifikasi Email Korporat</h3>
              <p class="note" style="margin:6px 0 0;line-height:1.6;">
                Pengingat otomatis berjenjang dikirimkan ke <b>Email Resmi Pegawai</b> dan ditembuskan (CC) ke <b>Tim Perencanaan TDC (perencanaan.tdc@plnnusantarapower.co.id)</b> sebagai dasar tindak lanjut perpanjangan dan penganggaran diklat.
              </p>
            </div>
            <!-- Trigger Scan Button dengan Spacing yang Lega & Jelas (SS 4 Fix) -->
            <div>
              <button class="btn btn-primary" id="btnTriggerScan" onclick="triggerEmailScanManual()" style="background:#0078C1;display:inline-flex;align-items:center;gap:8px;font-weight:700;padding:10px 20px;border-radius:8px;box-shadow:0 2px 6px rgba(0,120,193,0.3);">
                <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M22 2L11 13"></path><polygon points="22 2 15 22 11 13 2 9 22 2"></polygon></svg>
                Jalankan Pengecekan &amp; Trigger Email Sekarang
              </button>
            </div>
          </div>

          <!-- Stat Cards Monitoring Email (SS 3 Generalization) -->
          <div class="kpi-grid" style="grid-template-columns:repeat(4,1fr);margin-bottom:20px;">
            <div class="kpi" style="border-left-color:var(--text-heading);">
              <div class="num" id="emailStatTotal">5</div>
              <div class="label">Total Pengingat Terkirim</div>
            </div>
            <div class="kpi warn" style="border-left-color:#EAB308;">
              <div class="num" id="emailStatWarning" style="color:#D97706;">3</div>
              <div class="label">Pengingat Aktif (Harian &amp; Mingguan)</div>
            </div>
            <div class="kpi danger" style="border-left-color:#DC2626;">
              <div class="num" id="emailStatExpired" style="color:#DC2626;">2</div>
              <div class="label">Pemberitahuan Expired</div>
            </div>
            <div class="kpi" style="border-left-color:var(--cyan);">
              <div class="num" style="font-size:16px;margin-top:6px;color:var(--text-heading);">07:30 WIB</div>
              <div class="label">Jadwal Scan Otomatis Harian</div>
            </div>
          </div>'''

    assert old_email_panel in c, f'old_email_panel not found in {fn}'
    c = c.replace(old_email_panel, new_email_panel)

    # 5. triggerEmailScanManual function real trigger via backend
    old_func = '''async function triggerEmailScanManual(){
  try {
    const res = await fetch('/api/notifications/email/trigger-scan', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' }
    });
    if(res.ok){
      const data = await res.json();
      alert(' ' + (data.message || 'Trigger scan notifikasi email berhasil dijalankan!'));
      await renderEmailLogs();
      return;
    }
  } catch(e){
    console.warn('API /api/notifications/email/trigger-scan offline, menjalankan simulasi in-memory:', e);
  }

  // Fallback In-Memory Scan dengan Multi-Tier Escalating Notification'''

    new_func = '''async function triggerEmailScanManual(){
  const btn = document.getElementById('btnTriggerScan');
  const origHtml = btn ? btn.innerHTML : '';
  if(btn){
    btn.disabled = true;
    btn.innerHTML = `<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" class="spin"><circle cx="12" cy="12" r="10"></circle><path d="M12 2a10 10 0 0 1 10 10"></path></svg> Memindai &amp; Mengirim Email via SMTP...`;
  }

  let serverSuccess = false;
  let serverMsg = '';
  const endpoints = [
    '/api/notifications/email/trigger-scan?force_resend=true',
    'http://localhost:8000/api/notifications/email/trigger-scan?force_resend=true'
  ];

  for(const url of endpoints){
    try {
      const res = await fetch(url, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' }
      });
      if(res.ok){
        const data = await res.json();
        serverSuccess = true;
        serverMsg = data.message || 'Pemindaian selesai dan email berhasil dikirim!';
        break;
      }
    } catch(err){
      // Coba endpoint alternatif
    }
  }

  if(serverSuccess){
    alert('Sukses Mengirim Email!\\n----------------------------------------\\n' + serverMsg + '\\n\\nSilakan periksa kotak masuk (inbox) Gmail penerima.');
  } else {
    alert('Informasi:\\nServer backend FastAPI (localhost:8000) belum terdeteksi aktif.\\n\\nUntuk mengirim email nyata via SMTP Gmail, jalankan server di terminal dengan perintah:\\npython run_demo.py\\n\\nLalu klik tombol ini kembali.');
  }

  if(btn){
    btn.disabled = false;
    btn.innerHTML = origHtml;
  }

  await renderEmailLogs();
  return;

  // Fallback In-Memory Scan dengan Multi-Tier Escalating Notification'''

    assert old_func in c, f'old_func not found in {fn}'
    c = c.replace(old_func, new_func)

    with open(fn, 'w', encoding='utf-8') as f:
        f.write(c)

    print(f'Successfully updated {fn}!')
