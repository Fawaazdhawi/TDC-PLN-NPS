/* ============================================================================
 * KATEGORI        : FRONTEND FITUR - AUDIT LOG & TELEMETRI
 * FUNGSI          : Tampilan log aktivitas pengguna modul sertifikasi, feed
 *                   aktivitas dashboard, cache aktor, dan lencana aksi RBAC.
 * CARI            : [CARI: audit log monitoring, activity feed dashboard, cache aktor, lencana aksi]
 * TITIK UBAH UTAMA: actionBadge, actorCell, fetchActors, renderAuditSertifikasiView, loadDashboardActivityFeed, initAudit
 * ============================================================================ */

/**
 * Fitur Log Aktivitas Pengguna (Audit Trail)
 * Memisahkan secara terstruktur riwayat aktivitas:
 * 1. Log Aktivitas Sertifikat (Sertifikasi, Pelatihan, Pegawai, Import, PDF, Email, Jabatan)
 * 2. Log Aktivitas Reservasi Ruangan (Pengajuan, Persetujuan, Penolakan, Reschedule, Batal, Bridge)
 */
import { api } from '../core/api.js';
import { registerActions } from '../core/actions.js';
import { registerView } from '../core/session.js';
import { byId, esc } from '../utils/html.js';
import { fmtDateTime } from '../utils/date.js';
import { emptyRow, pagerHtml } from '../ui/table.js';

let sertAuditPage = 1;
const actorsCache = new Map();
let lastDashFeedQueryKey = '';
let lastDashFeedAt = 0;

const ACTION_MAP = {
  // --- Modul Sertifikasi & Pelatihan ---
  TAMBAH_SERTIFIKASI: { label: 'Tambah Sertifikasi', bg: '#10B981', fg: '#FFFFFF' },
  PERPANJANGAN: { label: 'Perpanjangan', bg: '#F59E0B', fg: '#FFFFFF' },
  UBAH_SERTIFIKASI: { label: 'Ubah Sertifikasi', bg: '#0284C7', fg: '#FFFFFF' },
  HAPUS_SERTIFIKASI: { label: 'Hapus Sertifikasi', bg: '#EF4444', fg: '#FFFFFF' },
  TAMBAH_PELATIHAN: { label: 'Tambah Pelatihan', bg: '#06B6D4', fg: '#FFFFFF' },
  UBAH_PELATIHAN: { label: 'Ubah Pelatihan', bg: '#0284C7', fg: '#FFFFFF' },
  HAPUS_PELATIHAN: { label: 'Hapus Pelatihan', bg: '#EF4444', fg: '#FFFFFF' },
  UNGGAH_PDF: { label: 'Unggah PDF', bg: '#8B5CF6', fg: '#FFFFFF' },
  IMPORT_EXCEL: { label: 'Impor Massal', bg: '#0D9488', fg: '#FFFFFF' },
  TAMBAH_PEGAWAI: { label: 'Tambah Pegawai', bg: '#10B981', fg: '#FFFFFF' },
  UBAH_PEGAWAI: { label: 'Ubah Pegawai', bg: '#0284C7', fg: '#FFFFFF' },
  HAPUS_PEGAWAI: { label: 'Hapus Pegawai', bg: '#EF4444', fg: '#FFFFFF' },
  PULIHKAN_PEGAWAI: { label: 'Pulihkan Pegawai', bg: '#10B981', fg: '#FFFFFF' },
  TAMBAH_JABATAN: { label: 'Tambah Jabatan', bg: '#6366F1', fg: '#FFFFFF' },
  UBAH_JABATAN: { label: 'Ubah Jabatan', bg: '#6366F1', fg: '#FFFFFF' },
  HAPUS_JABATAN: { label: 'Hapus Jabatan', bg: '#EF4444', fg: '#FFFFFF' },
  // --- Modul Autentikasi, Akun, & Sistem ---
  LOGIN_SUKSES: { label: 'Login Sukses', bg: '#10B981', fg: '#FFFFFF' },
  LOGIN_GAGAL: { label: 'Login Gagal', bg: '#EF4444', fg: '#FFFFFF' },
  LOGOUT: { label: 'Keluar Sesi', bg: '#64748B', fg: '#FFFFFF' },
  REGISTER_AKUN: { label: 'Pengajuan Akun', bg: '#0284C7', fg: '#FFFFFF' },
  APPROVE_AKUN: { label: 'Setujui Akun', bg: '#10B981', fg: '#FFFFFF' },
  REJECT_AKUN: { label: 'Tolak Akun', bg: '#EF4444', fg: '#FFFFFF' },
  APPROVE_ACCOUNT_REQUEST: { label: 'Setujui Akun', bg: '#10B981', fg: '#FFFFFF' },
  REJECT_ACCOUNT_REQUEST: { label: 'Tolak Akun', bg: '#EF4444', fg: '#FFFFFF' },
  BUAT_AKUN: { label: 'Buat Akun', bg: '#10B981', fg: '#FFFFFF' },
  UBAH_AKUN: { label: 'Ubah Akun', bg: '#0284C7', fg: '#FFFFFF' },
  HAPUS_AKUN: { label: 'Hapus Akun', bg: '#EF4444', fg: '#FFFFFF' },
  RESET_PASSWORD: { label: 'Reset Kata Sandi', bg: '#F59E0B', fg: '#FFFFFF' },
  GANTI_PASSWORD: { label: 'Ganti Kata Sandi', bg: '#64748B', fg: '#FFFFFF' },
  PINDAI_PENGINGAT: { label: 'Pindai Pengingat', bg: '#64748B', fg: '#FFFFFF' },
  CRON_PENGINGAT: { label: 'Cron Pengingat', bg: '#64748B', fg: '#FFFFFF' },
  UJI_EMAIL: { label: 'Uji Email', bg: '#64748B', fg: '#FFFFFF' },
  BACKUP_DATA: { label: 'Backup Data', bg: '#0D9488', fg: '#FFFFFF' },
  BACKUP_MONITORING: { label: 'Backup Monitoring', bg: '#0D9488', fg: '#FFFFFF' },
  RESTORE_MONITORING: { label: 'Restore Monitoring', bg: '#3B82F6', fg: '#FFFFFF' },
  BACKUP_RESERVASI: { label: 'Backup Reservasi', bg: '#0D9488', fg: '#FFFFFF' },
  RESTORE_RESERVASI: { label: 'Restore Reservasi', bg: '#3B82F6', fg: '#FFFFFF' },
  RESTORE_BASELINE: { label: 'Restore Data', bg: '#3B82F6', fg: '#FFFFFF' },
  RESET_DATA: { label: 'Reset Data', bg: '#EF4444', fg: '#FFFFFF' },
  EKSPOR_LAPORAN: { label: 'Ekspor Laporan', bg: '#0D9488', fg: '#FFFFFF' },

  // --- Modul Reservasi Ruangan & Agenda ---
  BUAT_RESERVASI: { label: 'Pengajuan Baru', bg: '#0284C7', fg: '#FFFFFF' },
  CREATE_RESERVASI: { label: 'Pengajuan Baru', bg: '#0284C7', fg: '#FFFFFF' },
  APPROVE_RESERVASI: { label: 'Disetujui', bg: '#10B981', fg: '#FFFFFF' },
  COPILOT_APPROVE: { label: 'Disetujui (Copilot)', bg: '#059669', fg: '#FFFFFF' },
  REJECT_RESERVASI: { label: 'Ditolak', bg: '#EF4444', fg: '#FFFFFF' },
  COPILOT_REJECT: { label: 'Ditolak (Copilot)', bg: '#DC2626', fg: '#FFFFFF' },
  BATAL_RESERVASI: { label: 'Dibatalkan', bg: '#64748B', fg: '#FFFFFF' },
  COPILOT_BATAL_RESERVASI: { label: 'Batal (Copilot)', bg: '#475569', fg: '#FFFFFF' },
  UPDATE_RESERVASI: { label: 'Ubah Jadwal', bg: '#F59E0B', fg: '#FFFFFF' },
  RESCHEDULE_RESERVASI: { label: 'Jadwalkan Ulang', bg: '#8B5CF6', fg: '#FFFFFF' },
  BRIDGE_JADWAL_RUANGAN: { label: 'Bridge Ruang TDC', bg: '#0D9488', fg: '#FFFFFF' },
  ALOKASI_RUANG: { label: 'Alokasi Ruang', bg: '#0D9488', fg: '#FFFFFF' },
};

/** Render lencana aksi berwarna sesuai kamus ACTION_MAP (tanpa underscore mentah). */
export function actionBadge(aksi) {
  const fallbackLabel = aksi
    ? String(aksi).replace(/_/g, ' ').toLowerCase().replace(/\b\w/g, (c) => c.toUpperCase())
    : 'Aktivitas';
  const meta = ACTION_MAP[aksi] || { label: fallbackLabel, bg: 'rgba(0,90,156,0.14)', fg: '#005A9C' };
  return `<span style="display:inline-block;padding:2px 8px;border-radius:4px;font-size:11px;font-weight:700;background:${meta.bg};color:${meta.fg};white-space:nowrap;">${esc(meta.label)}</span>`;
}

/** Render kolom pelaksana audit beserta lencana peran dan NID (atau Otomasi Sistem). */
export function actorCell(l) {
  if (!l.nid) {
    return `<div style="line-height:1.25;">
      <div style="font-weight:700;color:var(--color-ink);">Sistem (Otomasi)</div>
      <small style="color:var(--color-muted);font-family:var(--font-mono);font-size:11px;">system</small>
    </div>`;
  }
  const roleColor = l.role === 'admin' ? '#B91C1C' : l.role === 'staff' ? '#047857' : l.role === 'manajemen' ? '#0369A1' : '#64748B';
  const roleBg = l.role === 'admin' ? 'rgba(185,28,28,0.12)' : l.role === 'staff' ? 'rgba(4,120,87,0.12)' : l.role === 'manajemen' ? 'rgba(3,105,161,0.12)' : 'rgba(100,116,139,0.12)';

  return `<div style="line-height:1.25;">
    <div style="display:flex;align-items:center;gap:5px;">
      <span style="font-weight:700;color:var(--color-ink);">${esc(l.nama || l.nid)}</span>
      <span style="display:inline-block;padding:1px 5px;border-radius:3px;font-size:10px;font-weight:700;text-transform:uppercase;background:${roleBg};color:${roleColor};">${esc(l.role || 'user')}</span>
    </div>
    <small style="color:var(--color-muted);font-family:var(--font-mono);font-size:11px;">NID: ${esc(l.nid)}</small>
  </div>`;
}

/** Mengambil daftar aktor unik per modul (di-cache agar filter tidak memicu request berulang). */
export async function fetchActors(modul = '', force = false) {
  const key = modul || '__all__';
  if (!force && actorsCache.has(key)) return actorsCache.get(key);
  try {
    const url = modul ? `/api/audit-log/actors?modul=${encodeURIComponent(modul)}` : '/api/audit-log/actors';
    const res = await api.get(url);
    const list = (res && res.data) || [];
    actorsCache.set(key, list);
    return list;
  } catch (e) {
    return actorsCache.get(key) || [];
  }
}

function fillActorSelect(selectId, actors) {
  const sel = byId(selectId);
  if (!sel) return;
  const curr = sel.value;
  sel.innerHTML = '<option value="">Semua Operator</option>' +
    actors.map(a => `<option value="${esc(a.nid)}">${esc(a.nama)} (${esc(a.nid)} · ${esc(a.role || 'user')}) [${a.total_aksi} aksi]</option>`).join('');
  if (curr) sel.value = curr;
}

// ==============================================================================
// 1. VIEW LOG AKTIVITAS SERTIFIKASI
// ==============================================================================
export async function renderAuditSertifikasiView() {
  const tbl = byId('sertAuditTable');
  if (!tbl) return;

  // 1. Telemetri Sertifikasi
  try {
    const tel = await api.get('/api/audit-log/telemetry?modul=sertifikasi');
    const d = tel && tel.data;
    if (d) {
      if (byId('sertAuditTelTotal')) byId('sertAuditTelTotal').textContent = d.total_aktivitas ?? '–';
      if (byId('sertAuditTelSert')) byId('sertAuditTelSert').textContent = d.total_sertifikasi ?? '–';
      if (byId('sertAuditTelDoc')) byId('sertAuditTelDoc').textContent = (d.total_pelatihan || 0) + (d.total_dokumen || 0);
      if (byId('sertAuditTelTop')) {
        const top = d.top_actor;
        byId('sertAuditTelTop').innerHTML = top ? `${esc(top.nama)} <small style="font-size:11px;font-weight:normal;">(${top.total}x)</small>` : '-';
      }
    }
  } catch (e) {
    // telemetri opsional
  }

  // 2. Dropdown Aktor
  const actors = await fetchActors('sertifikasi');
  fillActorSelect('sertAuditUserFilter', actors);

  // 3. Query Data
  const nid = byId('sertAuditUserFilter')?.value || '';
  const aksi = byId('sertAuditActionFilter')?.value || '';
  const q = byId('sertAuditSearch')?.value.trim() || '';

  try {
    const params = new URLSearchParams({
      page: String(sertAuditPage),
      page_size: '50',
      modul: 'sertifikasi',
    });
    if (nid) params.append('nid', nid);
    if (aksi) params.append('aksi', aksi);
    if (q) params.append('q', q);

    const data = await api.get(`/api/audit-log/aktivitas-pengguna?${params.toString()}`);
    const rows = (data && data.data) || [];

    tbl.innerHTML = `<thead>
      <tr>
        <th style="width:145px;">Waktu</th>
        <th style="width:235px;">Pelaksana (User)</th>
        <th style="width:145px;">Aksi</th>
        <th style="width:130px;">Entitas Data</th>
        <th>Rincian Aktivitas Sertifikasi / Pelatihan</th>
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
      : emptyRow(5, 'Tidak ada log aktivitas sertifikasi yang cocok.')
    }</tbody>`;

    if (byId('sertAuditPager')) {
      byId('sertAuditPager').innerHTML = pagerHtml('sertAudit', {
        page: data.page,
        pages: data.pages || 1,
        total: data.total,
        from: (data.page - 1) * data.page_size + 1,
        to: Math.min(data.page * data.page_size, data.total)
      });
    }
  } catch (e) {
    tbl.innerHTML = `<tbody>${emptyRow(5, 'Gagal memuat log aktivitas sertifikasi: ' + e.message)}</tbody>`;
  }
}

// ==============================================================================
// 2. DASHBOARD ACTIVITY FEED (MONITORING SERTIFIKAT & PELATIHAN)
// ==============================================================================
export async function loadDashboardActivityFeed(force = false) {
  const tbl = byId('dashActivityTable');
  if (!tbl) return;

  const nid = byId('dashAuditUserFilter')?.value || '';
  const aksi = byId('dashAuditActionFilter')?.value || '';
  const q = byId('dashAuditSearch')?.value.trim() || '';
  const queryKey = `${nid}|${aksi}|${q}`;
  const now = Date.now();
  if (!force && queryKey === lastDashFeedQueryKey && (now - lastDashFeedAt) < 10000 && tbl.tBodies.length) {
    return;
  }
  lastDashFeedQueryKey = queryKey;
  lastDashFeedAt = now;

  const actors = await fetchActors('sertifikasi');
  fillActorSelect('dashAuditUserFilter', actors);

  try {
    const params = new URLSearchParams({
      page: '1',
      limit: '10',
      page_size: '10',
      modul: 'sertifikasi'
    });
    if (nid) params.append('nid', nid);
    if (aksi) params.append('aksi', aksi);
    if (q) params.append('q', q);

    const data = await api.get(`/api/audit-log/aktivitas-pengguna?${params.toString()}`);
    const rows = (data && data.data) || [];

    tbl.innerHTML = `<thead>
      <tr>
        <th style="width:145px;">Waktu</th>
        <th style="width:230px;">Pelaksana</th>
        <th style="width:140px;">Aksi</th>
        <th style="width:120px;">Entitas</th>
        <th>Rincian Aktivitas Sertifikasi &amp; Pelatihan</th>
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
      : emptyRow(5, 'Belum ada rekaman aktivitas sertifikasi yang cocok.')
    }</tbody>`;
  } catch (e) {
    tbl.innerHTML = `<tbody>${emptyRow(5, 'Gagal memuat log aktivitas: ' + e.message)}</tbody>`;
  }
}

export function gotoSertAuditPage(page) {
  sertAuditPage = page;
  renderAuditSertifikasiView();
}

function reloadSertAudit() {
  sertAuditPage = 1;
  fetchActors('sertifikasi', true).catch(() => null);
  renderAuditSertifikasiView();
}

/** Daftarkan view dan handler penyegaran log audit serta activity feed dashboard. */
export function initAudit() {
  registerView('auditLogSertifikasi', renderAuditSertifikasiView);
  registerView('auditLog', renderAuditSertifikasiView);

  registerActions({
    reloadSertAudit,
    filterDashAudit: () => {
      loadDashboardActivityFeed(true);
    },
  });
}
