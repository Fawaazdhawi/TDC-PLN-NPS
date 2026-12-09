/* ============================================================================
 * KATEGORI        : FRONTEND FITUR - PENGINGAT EMAIL & AUDIT EMAIL
 * FUNGSI          : Pemindaian kandidat H-60/H-30 (TDC 2x), kirim pengingat
 *                   massal/uji SMTP, pratinjau template terisolasi, dan log audit.
 * CARI            : [CARI: pengingat email, scan kandidat H-60 H-30, uji smtp, pratinjau email]
 * TITIK UBAH UTAMA: loadLogs, showPlan, scanEmailCandidates, sendEmailRemindersTdc, previewTemplate, loadAudit, initEmail
 * ============================================================================ */

/** Pengingat Email TDC 2x (H-60 & H-30) + Audit Log persisten (Admin). */
import { api } from '../core/api.js';
import { state, isAdmin } from '../core/store.js';
import { registerActions } from '../core/actions.js';
import { registerView } from '../core/session.js';
import { openModal, withBusy } from '../ui/modal.js';
import { toast } from '../ui/toast.js';
import { emptyRow, pagerHtml } from '../ui/table.js';
import { esc, byId } from '../utils/html.js';
import { fmtDate, fmtDateTime } from '../utils/date.js';

const TIPE = {
  'H-60': ['history', 'H-60 · Pengingat ke-1'],
  'H-30': ['warn', 'H-30 · Pengingat ke-2'],
  'H-20': ['expired', 'H-20 · Pengingat ke-2'],
  'H-7': ['expired', 'H-7 · Harian'],
  EXPIRED: ['expired', 'Expired'],
};
let auditPage = 1;

/** Muat riwayat pengiriman pengingat email beserta ringkasan status SMTP dan allowlist. */
async function loadLogs() {
  const tbl = byId('emailLogsTable');
  if (!tbl) return;
  try {
    const data = await api.get('/api/notifications/email/logs?limit=500');
    state.emailLogs = data.logs || [];
    const info = byId('emailConfigInfo');
    if (info) {
      info.innerHTML = `<span class="status ${data.smtp_aktif ? 'aktif' : 'warn'}">${data.smtp_aktif ? 'SMTP aktif' : 'SMTP belum dikonfigurasi (simulasi)'}</span>
        <span class="status ${data.allowlist_aktif ? 'warn' : 'history'}" title="${esc((data.allowlist || []).join(', '))}">${data.allowlist_aktif ? `Mode uji: hanya ${(data.allowlist || []).length} penerima (${esc((data.allowlist || []).join(', '))})` : 'Semua penerima'}</span>
        <span class="muted">CC: ${esc(data.cc_tim_perencanaan_default)}</span>`;
    }
    const sent = state.emailLogs.filter((l) => l.status_kirim === 'SENT');
    const statTotal = byId('emailStatTotal');
    const statH60 = byId('emailStatH60');
    const statH30 = byId('emailStatH30');
    const statFailed = byId('emailStatFailed');
    if (statTotal) statTotal.textContent = sent.length;
    if (statH60) statH60.textContent = sent.filter((l) => l.tipe_pengingat === 'H-60').length;
    if (statH30) statH30.textContent = sent.filter((l) => l.tipe_pengingat === 'H-30').length;
    if (statFailed) statFailed.textContent = state.emailLogs.filter((l) => l.status_kirim === 'FAILED').length;
    tbl.innerHTML = `<thead><tr><th>Waktu</th><th>Pegawai</th><th>Tujuan</th><th>Sertifikat</th><th>Jenis</th><th>Status</th></tr></thead><tbody>${
      state.emailLogs.length ? state.emailLogs.slice(0, 300).map((l) => { const [cls, label] = TIPE[l.tipe_pengingat] || ['history', l.tipe_pengingat]; return `<tr>
        <td class="nowrap">${esc(fmtDateTime(l.waktu_kirim))}</td><td><b>${esc(l.nama_lengkap)}</b><small class="muted-block">${esc(l.nid)}</small></td>
        <td class="wrap-any">${esc(l.email_tujuan)}${l.cc_tim_perencanaan && l.cc_tim_perencanaan !== '-' ? `<small class="muted-block">CC ${esc(l.cc_tim_perencanaan)}</small>` : ''}</td>
        <td>${esc(l.judul_sertifikasi || '-')}<small class="muted-block">exp. ${esc(fmtDate(l.tgl_expired))}</small></td>
        <td><span class="status ${esc(cls)}">${esc(label)}</span></td>
        <td><span class="status ${l.status_kirim === 'SENT' ? 'aktif' : l.status_kirim === 'FAILED' ? 'expired' : 'history'}" title="${esc(l.pesan_error || '')}">${l.status_kirim === 'SENT' ? 'Terkirim' : l.status_kirim === 'FAILED' ? 'Gagal' : 'Proses'}</span></td></tr>`; }).join('')
        : emptyRow(6, 'Belum ada email pengingat yang dikirim.')}</tbody>`;
  } catch (e) { tbl.innerHTML = `<tbody>${emptyRow(6, e.message)}</tbody>`; }
}

async function showPlan(btn) {
  await withBusy(btn, 'Memuat...', async () => {
    try {
      const data = await api.get('/api/notifications/email/rencana?schedule_mode=TDC_2X');
      const label = { AKAN_DIKIRIM: ['aktif', 'Akan dikirim'], SUDAH_TERKIRIM: ['history', 'Sudah terkirim periode ini'], DITAHAN_ALLOWLIST: ['warn', 'Ditahan (mode uji)'] };
      openModal(`<h3>Rencana pengingat hari ini (Jadwal TDC 2x: H-60 &amp; H-30)</h3>
        <p class="note">Aturan Pengingat TDC: Email notifikasi hanya dikirim <b>2 kali</b> sebelum kedaluwarsa, yaitu <b>1x pada H-60</b> (sisa 31–60 hari) dan <b>1x pada H-30</b> (sisa 20–30 hari). Sertifikat berstatus Berlaku Selamanya maupun di luar jendela H-60/H-30 tidak dikirimi email. Cron otomatis berjalan setiap pagi 09.00–10.00 WIB.</p>
        <div class="table-scroll-container-sm"><table class="mini-table"><thead><tr><th>Pegawai</th><th>Email</th><th>Sertifikat</th><th>Sisa</th><th>Jenis</th><th>Rencana</th></tr></thead><tbody>${
          data.data.length ? data.data.map((r) => { const [c1, l1] = TIPE[r.tipe_pengingat] || ['history', r.tipe_pengingat]; const [c2, l2] = label[r.status_rencana] || ['history', r.status_rencana];
            return `<tr><td><b>${esc(r.nama_lengkap)}</b><small class="muted-block">${esc(r.nid)}</small></td><td class="wrap-any">${esc(r.email_korporat)}</td><td>${esc(r.judul_sertifikasi)}</td>
              <td class="num-col">${esc(r.sisa_hari)} hari</td><td><span class="status ${esc(c1)}">${esc(l1)}</span></td><td><span class="status ${esc(c2)}">${esc(l2)}</span></td></tr>`; }).join('')
            : emptyRow(6, 'Tidak ada pengingat H-60 atau H-30 yang jatuh tempo hari ini.')}</tbody></table></div>`, { wide: true, label: 'Rencana pengingat' });
    } catch (e) { toast.err(e.message); }
  });
}

/** Pindai kandidat jatuh tempo jadwal TDC 2x (H-60 dan H-30) sebelum pengiriman massal. */
async function scanEmailCandidates(btn) {
  await withBusy(btn, 'Memindai kandidat...', async () => {
    try {
      const res = await api.get('/api/notifications/email/scan-candidates?schedule_mode=TDC_2X');
      const box = byId('emailScanCandidatesBox');
      if (!box) return;
      box.hidden = false;
      const items = res.candidates || [];
      const sum = res.summary || {};
      const label = { AKAN_DIKIRIM: ['aktif', 'Siap dikirim'], SUDAH_TERKIRIM: ['history', 'Sudah terkirim'], DITAHAN_ALLOWLIST: ['warn', 'Ditahan (mode uji)'] };
      box.innerHTML = `<div class="panel-header wrap">
          <div><h4>Hasil Pengecekan Jatuh Tempo (Jadwal TDC 2x: H-60 &amp; H-30)</h4>
            <p class="note">${esc(res.message || '')} · Siap kirim: <b>${sum.akan_dikirim || 0}</b> (H-60: ${sum.h60_akan_dikirim || 0}, H-30: ${sum.h30_akan_dikirim || 0}) · Sudah terkirim: ${sum.sudah_terkirim || 0}</p></div>
          <button type="button" class="btn btn-primary btn-sm" data-action="sendEmailRemindersTdc">Kirim Email Sekarang (${sum.akan_dikirim || 0})</button>
        </div>
        <div class="table-scroll-container-sm"><table class="mini-table">
          <thead><tr><th>Pegawai</th><th>Unit Kerja</th><th>Email</th><th>Sertifikat</th><th>Sisa Hari</th><th>Tingkat</th><th>Status</th></tr></thead>
          <tbody>${items.length ? items.map((r) => {
            const [c1, l1] = TIPE[r.tipe_pengingat] || ['history', r.tipe_pengingat];
            const [c2, l2] = label[r.status_rencana] || ['history', r.status_rencana];
            return `<tr><td><b>${esc(r.nama_lengkap)}</b><small class="muted-block">${esc(r.nid)}</small></td>
              <td>${esc(r.unit_kerja || '-')}</td><td class="wrap-any">${esc(r.email_korporat)}</td>
              <td>${esc(r.judul_sertifikasi)}</td><td class="num-col">${esc(r.sisa_hari)} hari</td>
              <td><span class="status ${esc(c1)}">${esc(l1)}</span></td><td><span class="status ${esc(c2)}">${esc(l2)}</span></td></tr>`;
          }).join('') : emptyRow(7, 'Tidak ada sertifikat yang berada pada jendela H-60 (31–60 hari) atau H-30 (20–30 hari).')}</tbody>
        </table></div>`;
      toast.ok(res.message || `${items.length} kandidat jatuh tempo ditemukan.`, 'Pemindaian Selesai');
    } catch (e) { toast.err(e.message, 'Pemindaian Gagal'); }
  });
}

/** Kirim batch email pengingat TDC 2x lalu segarkan log dan panel kandidat. */
async function sendEmailRemindersTdc(btn) {
  await withBusy(btn, 'Mengirim email...', async () => {
    try {
      const r = await api.post('/api/notifications/email/send-reminders', { schedule_mode: 'TDC_2X', include_expired: false }, { timeout: 120000 });
      toast.ok(r.message, 'Pengiriman Email Selesai');
      await loadLogs();
      const box = byId('emailScanCandidatesBox');
      if (box && !box.hidden) await scanEmailCandidates(null);
      if (isAdmin()) loadAudit();
    } catch (e) { toast.err(e.message, 'Pengiriman Email Gagal'); }
  });
}

async function triggerScan(btn) {
  await withBusy(btn, 'Memindai & mengirim...', async () => {
    try {
      const r = await api.post('/api/notifications/email/trigger-scan?schedule_mode=TDC_2X', undefined, { timeout: 120000 });
      toast.ok(r.message, 'Pemindaian Selesai');
      await loadLogs();
      if (isAdmin()) loadAudit();
    } catch (e) { toast.err(e.message, 'Pemindaian Gagal'); }
  });
}

function openTestEmail() {
  const me = state.currentUser || {};
  openModal(`<h3>Kirim email uji (SMTP)</h3>
    <p class="note">Mengirim satu email contoh untuk memastikan SMTP produksi berfungsi. Tidak dicatat sebagai pengingat sertifikat.</p>
    <div class="form-grid two">
      <label class="field full"><span>Alamat tujuan</span><input type="email" id="fTestTo" value="${esc(me.email || '')}" placeholder="nama@gmail.com"></label>
      <label class="field"><span>Tampilan</span><select id="fTestTipe"><option value="H-60">H-60 (Pengingat ke-1 · sisa 31–60 hari)</option><option value="H-30" selected>H-30 (Pengingat ke-2 · sisa 20–30 hari)</option></select></label>
    </div>
    <div class="file-info" id="fTestResult" hidden></div>
    <div class="modal-actions"><button type="button" class="btn btn-outline" data-action="closeModal">Tutup</button>
      <button type="button" class="btn btn-primary" id="btnSendTest" data-action="sendTestEmail">Kirim email uji</button></div>`, { label: 'Email uji' });
}

async function sendTestEmail(btn) {
  const to = byId('fTestTo').value.trim();
  if (!to) return toast.warn('Isi alamat email tujuan.');
  await withBusy(btn, 'Mengirim...', async () => {
    const box = byId('fTestResult'); box.hidden = false;
    try {
      const r = await api.post('/api/notifications/email/test', { to, tipe: byId('fTestTipe').value }, { timeout: 60000 });
      box.className = `file-info ${r.terkirim ? '' : 'error'}`;
      box.textContent = `${r.terkirim ? 'Terkirim' : 'Gagal'} — ${r.pesan}${r.pengirim ? ` (pengirim: ${r.pengirim})` : ''}`;
    } catch (e) { box.className = 'file-info error'; box.textContent = e.message; }
  });
}

/** Tampilkan pratinjau HTML template email di dalam frame terisolasi tanpa eksekusi skrip. */
async function previewTemplate(el) {
  try {
    const tipe = el.dataset.tipe || 'H-30';
    const res = await api.get(`/api/notifications/email/preview?tipe=${encodeURIComponent(tipe)}`, { raw: true });
    const htmlText = await res.text();
    openModal(`
      <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:12px;gap:12px;flex-wrap:wrap;">
        <h3 style="margin:0;">Pratinjau Email ${esc(tipe)}</h3>
        <a href="https://pln-nps-monitoring-tdc.vercel.app" target="_blank" rel="noopener noreferrer" class="btn btn-primary btn-sm" style="text-decoration:none;">Buka Sistem Monitoring &rarr;</a>
      </div>
      <iframe class="email-preview" title="Pratinjau email" sandbox="allow-popups allow-popups-to-escape-sandbox" srcdoc="${esc(htmlText)}"></iframe>
    `, { wide: true, label: 'Pratinjau email' });
  } catch (e) { toast.err(e.message); }
}

async function loadAudit() {
  const tbl = byId('auditTrailTable');
  const wrap = byId('auditWrap');
  if (!tbl || !wrap) return;
  wrap.hidden = !isAdmin();
  if (!isAdmin()) return;
  const aksi = byId('auditAksi')?.value || '';
  const q = byId('auditSearch')?.value.trim() || '';
  try {
    const data = await api.get(`/api/audit-log?page=${auditPage}&page_size=50${aksi ? `&aksi=${encodeURIComponent(aksi)}` : ''}${q ? `&q=${encodeURIComponent(q)}` : ''}`);
    tbl.innerHTML = `<thead><tr><th>Waktu</th><th>Pelaksana</th><th>Aksi</th><th>Entitas</th><th>Rincian</th></tr></thead><tbody>${
      data.data.length ? data.data.map((l) => `<tr><td class="nowrap">${fmtDateTime(l.waktu)}</td>
        <td>${l.nid ? `<b>${esc(l.nama || l.nid)}</b><small class="muted-block">${esc(l.nid)} · ${esc(l.role || '')}</small>` : '<span class="muted">Sistem (cron)</span>'}</td>
        <td><code>${esc(l.aksi)}</code></td><td>${esc(l.entitas)}${l.entitas_id ? ` <small>#${esc(l.entitas_id)}</small>` : ''}</td><td class="wrap-any">${esc(l.rincian)}</td></tr>`).join('')
        : emptyRow(5, 'Belum ada catatan audit.')}</tbody>`;
    byId('auditPager').innerHTML = pagerHtml('audit', { page: data.page, pages: data.pages || 1, total: data.total, from: (data.page - 1) * data.page_size + 1, to: Math.min(data.page * data.page_size, data.total) });
  } catch (e) { tbl.innerHTML = `<tbody>${emptyRow(5, e.message)}</tbody>`; }
}

/** Daftarkan view email dan seluruh aksi pengiriman, pratinjau, serta audit Admin. */
export function initEmail() {
  registerView('email', () => { loadLogs(); auditPage = 1; loadAudit(); });
  registerActions({
    reloadEmailLogs: () => loadLogs(),
    scanEmailCandidates,
    sendEmailRemindersTdc,
    showReminderPlan: showPlan,
    triggerEmailScan: triggerScan,
    openTestEmail,
    sendTestEmail,
    previewEmailTemplate: previewTemplate,
    reloadAudit: () => { auditPage = 1; loadAudit(); },
  });
}
export { loadAudit };
export function gotoAuditPage(page) { auditPage = page; loadAudit(); }
