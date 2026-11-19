/**
 * Fitur Log Aktivitas Pengguna (Audit Trail)
 * Menyajikan riwayat aktivitas per operator/user: siapa yang input, perpanjangan, ubah, atau unggah data.
 */
import { api } from '../core/api.js';
import { registerActions } from '../core/actions.js';
import { registerView } from '../core/session.js';
import { byId, esc } from '../utils/html.js';
import { fmtDateTime } from '../utils/date.js';
import { emptyRow, pagerHtml } from '../ui/table.js';
import { toast } from '../ui/toast.js';

let fullAuditPage = 1;
let cachedActors = null;

const ACTION_MAP = {
  TAMBAH_SERTIFIKASI: { label: 'Tambah Sertifikasi', bg: '#10B981', fg: '#FFFFFF' },
  PERPANJANGAN: { label: 'Perpanjangan', bg: '#F59E0B', fg: '#FFFFFF' },
  UBAH_SERTIFIKASI: { label: 'Ubah Sertifikasi', bg: '#0284C7', fg: '#FFFFFF' },
  HAPUS_SERTIFIKASI: { label: 'Hapus Sertifikasi', bg: '#EF4444', fg: '#FFFFFF' },
  TAMBAH_PELATIHAN: { label: 'Tambah Pelatihan', bg: '#06B6D4', fg: '#FFFFFF' },
  UBAH_PELATIHAN: { label: 'Ubah Pelatihan', bg: '#0284C7', fg: '#FFFFFF' },
  HAPUS_PELATIHAN: { label: 'Hapus Pelatihan', bg: '#EF4444', fg: '#FFFFFF' },
  UNGGAH_PDF: { label: 'Unggah PDF', bg: '#8B5CF6', fg: '#FFFFFF' },
  IMPORT_EXCEL: { label: 'Bulk Import', bg: '#0D9488', fg: '#FFFFFF' },
  TAMBAH_PEGAWAI: { label: 'Tambah Pegawai', bg: '#10B981', fg: '#FFFFFF' },
  UBAH_PEGAWAI: { label: 'Ubah Pegawai', bg: '#0284C7', fg: '#FFFFFF' },
  HAPUS_PEGAWAI: { label: 'Hapus Pegawai', bg: '#EF4444', fg: '#FFFFFF' },
  PULIHKAN_PEGAWAI: { label: 'Pulihkan Pegawai', bg: '#10B981', fg: '#FFFFFF' },
  TAMBAH_JABATAN: { label: 'Tambah Jabatan', bg: '#6366F1', fg: '#FFFFFF' },
  BUAT_AKUN: { label: 'Buat Akun', bg: '#10B981', fg: '#FFFFFF' },
  RESET_PASSWORD: { label: 'Reset Password', bg: '#F59E0B', fg: '#FFFFFF' },
  GANTI_PASSWORD: { label: 'Ganti Password', bg: '#64748B', fg: '#FFFFFF' },
  PINDAI_PENGINGAT: { label: 'Scan Pengingat', bg: '#64748B', fg: '#FFFFFF' },
  CRON_PENGINGAT: { label: 'Cron Pengingat', bg: '#64748B', fg: '#FFFFFF' },
  UJI_EMAIL: { label: 'Uji Email', bg: '#64748B', fg: '#FFFFFF' },
  RESTORE_BASELINE: { label: 'Restore Data', bg: '#3B82F6', fg: '#FFFFFF' },
  RESET_DATA: { label: 'Reset Data', bg: '#EF4444', fg: '#FFFFFF' },
};

export function actionBadge(aksi) {
  const meta = ACTION_MAP[aksi] || { label: aksi || 'Aktivitas', bg: 'rgba(0,90,156,0.14)', fg: '#005A9C' };
  return `<span style="display:inline-block;padding:2px 8px;border-radius:4px;font-size:11px;font-weight:700;background:${meta.bg};color:${meta.fg};white-space:nowrap;">${esc(meta.label)}</span>`;
}

export function actorCell(l) {
  if (!l.nid) {
    return `<div style="display:flex;align-items:center;gap:6px;"><span style="display:inline-block;width:24px;height:24px;border-radius:50%;background:#E2E8F0;color:#64748B;font-size:11px;font-weight:700;text-align:center;line-height:24px;">SYS</span><span class="muted">Sistem (Otomasi)</span></div>`;
  }
  const roleColor = l.role === 'admin' ? '#B91C1C' : l.role === 'staff' ? '#047857' : l.role === 'manajemen' ? '#0369A1' : '#64748B';
  const roleBg = l.role === 'admin' ? 'rgba(185,28,28,0.12)' : l.role === 'staff' ? 'rgba(4,120,87,0.12)' : l.role === 'manajemen' ? 'rgba(3,105,161,0.12)' : 'rgba(100,116,139,0.12)';
  const initial = (l.nama || l.nid || '?').charAt(0).toUpperCase();

  return `<div style="display:flex;align-items:center;gap:8px;">
    <span style="display:inline-flex;align-items:center;justify-content:center;width:28px;height:28px;border-radius:50%;background:${roleBg};color:${roleColor};font-weight:700;font-size:12px;flex-shrink:0;">${esc(initial)}</span>
    <div style="line-height:1.25;">
      <div style="display:flex;align-items:center;gap:5px;">
        <span style="font-weight:700;color:var(--color-ink);">${esc(l.nama || l.nid)}</span>
        <span style="display:inline-block;padding:1px 5px;border-radius:3px;font-size:10px;font-weight:700;text-transform:uppercase;background:${roleBg};color:${roleColor};">${esc(l.role || 'user')}</span>
      </div>
      <small style="color:var(--color-muted);font-family:var(--font-mono);font-size:11px;">NID: ${esc(l.nid)}</small>
    </div>
  </div>`;
}

/** Mengambil daftar aktor unik untuk mengisi dropdown filter. */
export async function fetchActors() {
  if (cachedActors) return cachedActors;
  try {
    const res = await api.get('/api/audit-log/actors');
    cachedActors = (res && res.data) || [];
  } catch (e) {
    cachedActors = [];
  }
  return cachedActors;
}

function fillActorSelect(selectId, actors) {
  const sel = byId(selectId);
  if (!sel) return;
  const curr = sel.value;
  sel.innerHTML = '<option value="">Semua Operator</option>' +
    actors.map(a => `<option value="${esc(a.nid)}">${esc(a.nama)} (${esc(a.nid)} · ${esc(a.role || 'user')}) [${a.total_aksi} aksi]</option>`).join('');
  if (curr) sel.value = curr;
}

/** Memuat feed aktivitas pengguna langsung di Dashboard utama. */
export async function loadDashboardActivityFeed() {
  const tbl = byId('dashActivityTable');
  if (!tbl) return;

  const actors = await fetchActors();
  fillActorSelect('dashAuditUserFilter', actors);

  const nid = byId('dashAuditUserFilter')?.value || '';
  const aksi = byId('dashAuditActionFilter')?.value || '';
  const q = byId('dashAuditSearch')?.value.trim() || '';

  try {
    const params = new URLSearchParams({ page: '1', page_size: '10' });
    if (nid) params.append('nid', nid);
    if (aksi) params.append('aksi', aksi);
    if (q) params.append('q', q);

    const data = await api.get(`/api/audit-log/aktivitas-pengguna?${params.toString()}`);
    const rows = (data && data.data) || [];

    tbl.innerHTML = `<thead>
      <tr>
        <th style="width:145px;">Waktu</th>
        <th style="width:230px;">Pelaksana (User)</th>
        <th style="width:140px;">Aksi</th>
        <th style="width:120px;">Entitas</th>
        <th>Rincian Aktivitas</th>
      </tr>
    </thead>
    <tbody>${
      rows.length ? rows.map(l => `<tr>
        <td class="nowrap" style="font-size:11.5px;color:var(--color-ink-2);">${fmtDateTime(l.waktu)}</td>
        <td>${actorCell(l)}</td>
        <td>${actionBadge(l.aksi)}</td>
        <td><span style="font-weight:600;font-size:12px;">${esc(l.entitas)}</span>${l.entitas_id ? `<br><small style="color:var(--color-muted);font-family:var(--font-mono);">${esc(l.entitas_id)}</small>` : ''}</td>
        <td class="wrap-any" style="font-size:12.5px;">${esc(l.rincian)}</td>
      </tr>`).join('')
      : emptyRow(5, 'Belum ada rekaman aktivitas pengguna yang cocok dengan filter.')
    }</tbody>`;
  } catch (e) {
    tbl.innerHTML = `<tbody>${emptyRow(5, 'Gagal memuat log aktivitas: ' + e.message)}</tbody>`;
  }
}

/** Memuat halaman penuh Log Aktivitas Pengguna. */
export async function renderAuditLogView() {
  const tbl = byId('fullAuditTable');
  if (!tbl) return;

  // 1. Telemetri
  try {
    const tel = await api.get('/api/audit-log/telemetry');
    const d = tel && tel.data;
    if (d) {
      if (byId('auditTelTotal')) byId('auditTelTotal').textContent = d.total_aktivitas;
      if (byId('auditTelSert')) byId('auditTelSert').textContent = d.total_sertifikasi;
      if (byId('auditTelDoc')) byId('auditTelDoc').textContent = d.total_pelatihan + d.total_dokumen;
      if (byId('auditTelTop')) {
        const top = d.top_actor;
        byId('auditTelTop').innerHTML = top ? `${esc(top.nama)} <small style="font-size:11px;font-weight:normal;">(${top.total}x)</small>` : '-';
      }
    }
  } catch (e) {
    // telemetri opsional
  }

  // 2. Actors dropdown
  const actors = await fetchActors();
  fillActorSelect('fullAuditUserFilter', actors);

  // 3. Query
  const nid = byId('fullAuditUserFilter')?.value || '';
  const aksi = byId('fullAuditActionFilter')?.value || '';
  const q = byId('fullAuditSearch')?.value.trim() || '';

  try {
    const params = new URLSearchParams({
      page: String(fullAuditPage),
      page_size: '50'
    });
    if (nid) params.append('nid', nid);
    if (aksi) params.append('aksi', aksi);
    if (q) params.append('q', q);

    const data = await api.get(`/api/audit-log/aktivitas-pengguna?${params.toString()}`);
    const rows = (data && data.data) || [];

    tbl.innerHTML = `<thead>
      <tr>
        <th style="width:150px;">Waktu</th>
        <th style="width:240px;">Pelaksana (User)</th>
        <th style="width:145px;">Aksi</th>
        <th style="width:130px;">Entitas</th>
        <th>Rincian Aktivitas</th>
      </tr>
    </thead>
    <tbody>${
      rows.length ? rows.map(l => `<tr>
        <td class="nowrap" style="font-size:12px;color:var(--color-ink-2);">${fmtDateTime(l.waktu)}</td>
        <td>${actorCell(l)}</td>
        <td>${actionBadge(l.aksi)}</td>
        <td><span style="font-weight:600;font-size:12px;">${esc(l.entitas)}</span>${l.entitas_id ? `<br><small style="color:var(--color-muted);font-family:var(--font-mono);">${esc(l.entitas_id)}</small>` : ''}</td>
        <td class="wrap-any" style="font-size:12.5px;line-height:1.4;">${esc(l.rincian)}</td>
      </tr>`).join('')
      : emptyRow(5, 'Tidak ada data log aktivitas yang cocok.')
    }</tbody>`;

    if (byId('fullAuditPager')) {
      byId('fullAuditPager').innerHTML = pagerHtml('fullAudit', {
        page: data.page,
        pages: data.pages || 1,
        total: data.total,
        from: (data.page - 1) * data.page_size + 1,
        to: Math.min(data.page * data.page_size, data.total)
      });
    }
  } catch (e) {
    tbl.innerHTML = `<tbody>${emptyRow(5, 'Gagal memuat log aktivitas: ' + e.message)}</tbody>`;
  }
}

export function gotoFullAuditPage(page) {
  fullAuditPage = page;
  renderAuditLogView();
}

export function initAudit() {
  registerView('auditLog', renderAuditLogView);
  registerActions({
    reloadFullAudit: () => {
      fullAuditPage = 1;
      renderAuditLogView();
    },
    filterDashAudit: () => {
      loadDashboardActivityFeed();
    },
  });
}
