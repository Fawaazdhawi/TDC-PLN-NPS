/* ============================================================================
 * KATEGORI        : FRONTEND FITUR - KELOLA AKUN & DUAL-ROLE SSO (ADMIN)
 * FUNGSI          : Manajemen akun SSO terpadu lintas Monitoring & Manajemen TDC
 *                   (selaras 1:1 dengan Control Room /dashboard: permintaan akun,
 *                   daftar dual-role, tambah/edit akun SSO, izin reservasi, & soft-delete).
 * CARI            : [CARI: kelola user, buat akun login, dual-role SSO, account requests, edit user, hapus user]
 * TITIK UBAH UTAMA: loadAccountRequests, loadUsers, renderUsers, openUserDialog, saveUserForm, deleteUser, initUsers
 * ============================================================================ */

/** Kelola Pengguna SSO & Dual-Role + Persetujuan Permintaan Akun (Admin). */
import { api } from '../core/api.js';
import { state } from '../core/store.js';
import { registerActions } from '../core/actions.js';
import { registerView, ROLE_LABEL } from '../core/session.js';
import { openModal, closeModal, confirmDialog, withBusy } from '../ui/modal.js';
import { toast } from '../ui/toast.js';
import { emptyRow, paginate, pagerHtml } from '../ui/table.js';
import { esc, byId } from '../utils/html.js';
import { fmtDateTime } from '../utils/date.js';
import { buildDefaultCorpEmail, formatEmailDisplay, isPlaceholderEmail, isSyntheticNid } from '../utils/filename.js';

let users = [];
let accountRequests = [];
let profileRequests = [];
let userLookupSeq = 0;

const ROLES = ['admin', 'staff', 'manajemen', 'viewer', 'viewer_all'];
const PROTECTED_NIDS = new Set(['ADMIN', '8810001A']);

const MON_ROLE_SELECT_ITEMS = [
  { value: 'admin', text: 'Administrator (Akses Penuh)' },
  { value: 'staff', text: 'Staff Operator' },
  { value: 'manajemen', text: 'Manajemen (Hanya Baca)' },
  { value: 'viewer_all', text: 'Viewer Sertifikat (Baca Semua)' },
  { value: 'viewer', text: 'Viewer / Pengguna Biasa' },
];

const RES_ROLE_SELECT_ITEMS = [
  { value: 'admin', text: 'Administrator (Akses Penuh)' },
  { value: 'staff', text: 'Staff Operator' },
  { value: 'manajemen', text: 'Manajemen (Hanya Baca)' },
  { value: 'viewer', text: 'Viewer / Pengguna Biasa' },
];

function rolePillClass(roleVal) {
  const r = String(roleVal || 'viewer').toLowerCase();
  if (r === 'admin') return 'is-info';
  if (r === 'staff') return 'is-approved';
  if (r === 'manajemen') return 'is-pending';
  return 'is-muted';
}

function isProtectedUser(u, myNid) {
  const nid = String(u?.nid || u?.username || '').trim().toUpperCase();
  return !nid || nid === String(myNid || '').trim().toUpperCase() || PROTECTED_NIDS.has(nid);
}

/* ---------- Permintaan Pembuatan Akun Baru (dev workflow) ---------- */
async function loadAccountRequests() {
  const tbl = byId('userRequestsTable');
  if (!tbl) return;
  const st = byId('userReqStatusFilter')?.value || 'pending';
  try {
    const res = await api.get(`/api/users/requests?status_filter=${encodeURIComponent(st)}`);
    accountRequests = res.data || [];
    const badge = byId('userRequestsBadge');
    if (badge) badge.textContent = `${res.pending_count ?? 0} Menunggu`;
  } catch (e) {
    tbl.innerHTML = `<tbody>${emptyRow(6, e.message)}</tbody>`;
    return;
  }
  renderAccountRequests();
}

function renderAccountRequests() {
  const tbl = byId('userRequestsTable');
  if (!tbl) return;
  const statusMap = {
    pending: '<span class="ctrl-status-pill is-pending"><span class="dot-indicator"></span>Menunggu</span>',
    approved: '<span class="ctrl-status-pill is-approved"><span class="dot-indicator"></span>Disetujui</span>',
    rejected: '<span class="ctrl-status-pill is-rejected"><span class="dot-indicator"></span>Ditolak</span>',
  };
  tbl.innerHTML = `<thead><tr>
    <th>Pemohon</th>
    <th>Email &amp; Unit Kerja</th>
    <th style="width:160px;">Diajukan</th>
    <th style="width:145px;">Role</th>
    <th style="width:130px;">Status</th>
    <th style="width:160px;text-align:center;">Aksi</th>
  </tr></thead><tbody>${accountRequests.length ? accountRequests.map((r) => `<tr>
      <td>
        <div class="user-name-title">${esc(r.fullname)}</div>
        <div class="user-nid-cell" style="font-size:11.5px;">${esc(r.nid)}</div>
      </td>
      <td>
        <div>${esc(r.email)}</div>
        <div class="user-name-sub">${esc(r.unit_kerja || '-')}</div>
      </td>
      <td class="nowrap mono" style="font-size:12px;">${r.created_at ? fmtDateTime(r.created_at) : '-'}</td>
      <td>${r.status === 'pending'
      ? `<select id="reqRole_${r.id}" aria-label="Role untuk ${esc(r.nid)}">${ROLES.map((rl) => `<option value="${rl}" ${rl === (r.requested_role || 'viewer') ? 'selected' : ''}>${esc(rl)}</option>`).join('')}</select>`
      : `<span class="ctrl-status-pill is-info mono">${esc((r.requested_role || 'viewer').toUpperCase())}</span>`}</td>
      <td>${statusMap[r.status] || esc(r.status)}${r.reviewed_by ? `<small class="muted-block">oleh ${esc(r.reviewed_by)}</small>` : ''}</td>
      <td class="user-actions-cell">${r.status === 'pending'
      ? `<div class="user-act-group">
             <button type="button" class="btn btn-primary btn-sm" data-action="approveAccountRequest" data-id="${r.id}" data-nid="${esc(r.nid)}">Setujui</button>
             <button type="button" class="btn btn-danger-outline btn-sm" data-action="rejectAccountRequest" data-id="${r.id}" data-nid="${esc(r.nid)}">Tolak</button>
           </div>`
      : '<span class="muted">Selesai</span>'}</td>
    </tr>`).join('') : emptyRow(6, 'Tidak ada permintaan pembuatan akun.')}</tbody>`;
}

async function approveAccountRequest(btn) {
  const id = Number(btn.dataset.id);
  const nid = btn.dataset.nid || '';
  const roleSel = byId(`reqRole_${id}`);
  const role = roleSel ? roleSel.value : 'viewer';
  if (!(await confirmDialog(`Setujui permintaan akun ${nid} dengan role ${ROLE_LABEL[role] || role}?`, { title: 'Setujui Akun', confirmText: 'Setujui', danger: false }))) return;
  await withBusy(btn, 'Menyetujui...', async () => {
    try {
      const r = await api.post(`/api/users/requests/${id}/approve`, { role });
      toast.ok(r.message);
      await Promise.all([loadAccountRequests(), loadUsers()]);
    } catch (e) { toast.err(e.message, 'Gagal Menyetujui'); }
  });
}

async function rejectAccountRequest(btn) {
  const id = Number(btn.dataset.id);
  const nid = btn.dataset.nid || '';
  if (!(await confirmDialog(`Tolak permintaan pembuatan akun ${nid}?`, { title: 'Tolak Akun', confirmText: 'Tolak' }))) return;
  await withBusy(btn, 'Menolak...', async () => {
    try {
      const r = await api.post(`/api/users/requests/${id}/reject`, {});
      toast.ok(r.message);
      await loadAccountRequests();
    } catch (e) { toast.err(e.message, 'Gagal Menolak'); }
  });
}

/* ---------- Permintaan Perubahan Profil Pegawai (Email/Nama/NID) ---------- */
async function loadProfileRequests() {
  const tbl = byId('profileRequestsTable');
  if (!tbl) return;
  const st = byId('profileReqStatusFilter')?.value || 'pending';
  try {
    const res = await api.get(`/api/users/profile-requests?status_filter=${encodeURIComponent(st)}`);
    profileRequests = res.data || [];
    const badge = byId('profileRequestsBadge');
    if (badge) badge.textContent = `${res.pending_count ?? 0} Menunggu`;
  } catch (e) {
    tbl.innerHTML = `<tbody>${emptyRow(6, e.message)}</tbody>`;
    return;
  }
  renderProfileRequests();
}

function renderProfileRequests() {
  const tbl = byId('profileRequestsTable');
  if (!tbl) return;
  const statusMap = {
    pending: '<span class="ctrl-status-pill is-pending"><span class="dot-indicator"></span>Menunggu</span>',
    approved: '<span class="ctrl-status-pill is-approved"><span class="dot-indicator"></span>Disetujui</span>',
    rejected: '<span class="ctrl-status-pill is-rejected"><span class="dot-indicator"></span>Ditolak</span>',
    cancelled: '<span class="ctrl-status-pill is-muted"><span class="dot-indicator"></span>Dibatalkan</span>',
  };
  tbl.innerHTML = `<thead><tr>
    <th>Pemohon</th>
    <th>Perubahan Diajukan</th>
    <th>Alasan</th>
    <th style="width:155px;">Diajukan</th>
    <th style="width:130px;">Status</th>
    <th style="width:160px;text-align:center;">Aksi</th>
  </tr></thead><tbody>${profileRequests.length ? profileRequests.map((r) => {
    const diffs = [];
    if (r.requested_email) diffs.push(`<div><b>Email:</b> <code>${esc(r.current_email || '-')}</code> → <b><code>${esc(r.requested_email)}</code></b></div>`);
    if (r.requested_nama) diffs.push(`<div><b>Nama:</b> ${esc(r.current_nama || '-')} → <b>${esc(r.requested_nama)}</b></div>`);
    if (r.requested_nid) diffs.push(`<div><b>NID:</b> <code>${esc(r.current_nid || '-')}</code> → <b><code>${esc(r.requested_nid)}</code></b></div>`);
    return `<tr>
      <td>
        <div class="user-name-title">${esc(r.current_nama)}</div>
        <div class="user-nid-cell" style="font-size:11.5px;">${esc(r.current_nid)}</div>
      </td>
      <td class="wrap-any" style="font-size:12.5px;">${diffs.join('') || '-'}</td>
      <td class="wrap-any" style="font-size:12px;">${esc(r.alasan || '-')}</td>
      <td class="nowrap mono" style="font-size:12px;">${r.created_at ? fmtDateTime(r.created_at) : '-'}</td>
      <td>${statusMap[r.status] || esc(r.status)}${r.reviewed_by ? `<small class="muted-block">oleh ${esc(r.reviewed_by)}</small>` : ''}</td>
      <td class="user-actions-cell">${r.status === 'pending'
        ? `<div class="user-act-group">
             <button type="button" class="btn btn-primary btn-sm" data-action="approveProfileRequest" data-id="${r.id}" data-nid="${esc(r.current_nid)}">Setujui</button>
             <button type="button" class="btn btn-danger-outline btn-sm" data-action="rejectProfileRequest" data-id="${r.id}" data-nid="${esc(r.current_nid)}">Tolak</button>
           </div>`
        : '<span class="muted">Selesai</span>'}</td>
    </tr>`;
  }).join('') : emptyRow(6, 'Tidak ada pengajuan perubahan profil.')}</tbody>`;
}

async function approveProfileRequest(btn) {
  const id = Number(btn.dataset.id);
  const nid = btn.dataset.nid || '';
  if (!(await confirmDialog(`Setujui perubahan profil untuk akun ${nid}? Perubahan email/nama/NID langsung berlaku.`, { title: 'Setujui Perubahan Profil', confirmText: 'Setujui', danger: false }))) return;
  await withBusy(btn, 'Menyetujui...', async () => {
    try {
      const r = await api.post(`/api/users/profile-requests/${id}/approve`, {});
      toast.ok(r.message);
      await Promise.all([loadProfileRequests(), loadUsers()]);
    } catch (e) { toast.err(e.message, 'Gagal Menyetujui'); }
  });
}

async function rejectProfileRequest(btn) {
  const id = Number(btn.dataset.id);
  const nid = btn.dataset.nid || '';
  if (!(await confirmDialog(`Tolak pengajuan perubahan profil untuk akun ${nid}?`, { title: 'Tolak Perubahan Profil', confirmText: 'Tolak' }))) return;
  await withBusy(btn, 'Menolak...', async () => {
    try {
      const r = await api.post(`/api/users/profile-requests/${id}/reject`, {});
      toast.ok(r.message);
      await loadProfileRequests();
    } catch (e) { toast.err(e.message, 'Gagal Menolak'); }
  });
}

/* ---------- Direktori Akun Pengguna Dual-Role SSO (Selaras Console) ---------- */
/** Ambil daftar seluruh akun SSO & permintaan akun dari server lalu render tabel. */
async function loadUsers() {
  const tbl = byId('userMgmtTable');
  if (!tbl) return;
  loadAccountRequests();
  loadProfileRequests();
  try {
    users = (await api.get('/api/users')).data || [];
  } catch (e) {
    tbl.innerHTML = `<tbody>${emptyRow(6, e.message)}</tbody>`;
    const pill = byId('userCountPill');
    if (pill) pill.textContent = '0 Terdaftar';
    return;
  }
  renderUsers();
}

/** Render tabel akun SSO dual-role selaras Control Room /dashboard. */
function renderUsers() {
  const tbl = byId('userMgmtTable');
  if (!tbl) return;
  const q = (byId('userSearch')?.value || '').trim().toLowerCase();
  const rows = users.filter((u) => {
    if (!q) return true;
    const hay = `${u.nid || u.username || ''} ${u.fullname || u.nama_lengkap || ''} ${u.email || ''} ${u.unit_kerja || ''} ${u.monitoring_role || u.role || ''} ${u.reservasi_role || ''} ${u.catatan_skenario || ''}`.toLowerCase();
    return hay.includes(q);
  });

  const pill = byId('userCountPill');
  if (pill) pill.textContent = `${rows.length} Terdaftar`;

  const pg = paginate(rows, state.page.user);
  state.page.user = pg.page;
  const me = state.currentUser ? String(state.currentUser.nid || '').trim().toUpperCase() : '';

  const editIco = '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M12 20h9"></path><path d="M16.5 3.5a2.121 2.121 0 0 1 3 3L7 19l-4 1 1-4L16.5 3.5z"></path></svg>';
  const delIco = '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polyline points="3 6 5 6 21 6"></polyline><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"></path></svg>';

  tbl.innerHTML = `<thead><tr>
    <th>NID / Nama Pengguna</th>
    <th>Nama &amp; Unit Kerja</th>
    <th style="width:145px;">Role Monitoring</th>
    <th style="width:165px;">Role Manajemen TDC</th>
    <th style="width:115px;">Status</th>
    <th style="width:110px;text-align:center;">Aksi</th>
  </tr></thead><tbody>${pg.items.length
      ? pg.items.map((u) => {
        const nid = u.nid || u.username || '';
        const fullname = u.fullname || u.nama_lengkap || nid || '-';
        const email = formatEmailDisplay(u.email, '-');
        const unit = u.unit_kerja || 'Divisi TDC';
        const mRole = String(u.monitoring_role || u.role || 'viewer').toLowerCase();
        const rRole = String(u.reservasi_role || mRole || 'viewer').toLowerCase();
        const active = u.is_active !== false && u.is_active !== 0;
        const self = nid.toUpperCase() === me;
        const disableDelete = isProtectedUser(u, me);
        const noteHtml = u.catatan_skenario
          ? `<div class="user-note-line">${esc(u.catatan_skenario)}</div>`
          : '';

        return `<tr>
            <td><span class="user-nid-cell">${esc(nid)}</span></td>
            <td>
              <div class="user-name-title">${esc(fullname)}${self ? ' <span class="muted">· akun Anda</span>' : ''}</div>
              <div class="user-name-sub">${esc(email)} &middot; ${esc(unit)}</div>
              ${noteHtml}
            </td>
            <td><span class="ctrl-status-pill mono ${rolePillClass(mRole)}">${esc(mRole.toUpperCase())}</span></td>
            <td><span class="ctrl-status-pill mono ${rolePillClass(rRole)}">${esc(rRole.toUpperCase())}</span></td>
            <td>
              <span class="ctrl-status-pill ${active ? 'is-approved' : 'is-rejected'}">
                <span class="dot-indicator"></span>
                ${active ? 'Aktif' : 'Nonaktif'}
              </span>
            </td>
            <td class="user-actions-cell">
              <div class="user-act-group">
                <button type="button" class="icon-btn" data-action="openEditUser" data-nid="${esc(nid)}" title="Edit Dual-Role Pengguna" aria-label="Edit ${esc(nid)}">${editIco}</button>
                <button type="button" class="icon-btn danger" data-action="deleteUser" data-nid="${esc(nid)}" title="Hapus Pengguna" aria-label="Hapus ${esc(nid)}" ${disableDelete ? 'disabled' : ''}>${delIco}</button>
              </div>
            </td>
          </tr>`;
      }).join('')
      : emptyRow(6, users.length ? 'Tidak ada pengguna yang cocok dengan pencarian.' : 'Belum ada data pengguna.')
    }</tbody>`;

  const pager = byId('userPager');
  if (pager) pager.innerHTML = pagerHtml('user', pg);
}

/** Buka dialog Tambah / Edit Akun SSO Dual-Role (identik dengan Console /dashboard). */
function openUserDialog(item = null) {
  const isEdit = Boolean(item);
  const me = state.currentUser ? String(state.currentUser.nid || '').trim().toUpperCase() : '';
  const nidVal = isEdit ? (item.nid || item.username || '') : '';
  const unitVal = isEdit ? (item.unit_kerja || 'Divisi TDC') : 'Divisi TDC';
  const nameVal = isEdit ? (item.fullname || item.nama_lengkap || '') : '';
  const emailVal = isEdit ? formatEmailDisplay(item.email, '') : '';
  const monRole = isEdit ? String(item.monitoring_role || item.role || 'viewer').toLowerCase() : 'viewer';
  const resRole = isEdit ? String(item.reservasi_role || monRole || 'viewer').toLowerCase() : 'viewer';
  const catatanVal = isEdit ? (item.catatan_skenario || '') : '';
  const canApprove = isEdit ? Boolean(item.can_approve_reservasi) : ['admin', 'staff'].includes(resRole);
  const canMaster = isEdit ? Boolean(item.can_manage_master) : resRole === 'admin';
  const isActive = isEdit ? (item.is_active !== false && item.is_active !== 0) : true;
  const disableActiveSwitch = isEdit && isProtectedUser(item, me);

  const existingNids = new Set(users.map((u) => String(u.nid || u.username || '').toUpperCase()));
  const kandidat = isEdit ? [] : (state.pegawai || []).filter((p) => !isSyntheticNid(p.nid) && !existingNids.has(String(p.nid || '').toUpperCase()));
  userLookupSeq = 0;

  const roleOpts = (items, selected) => items.map(
    (opt) => `<option value="${esc(opt.value)}" ${opt.value === selected ? 'selected' : ''}>${esc(opt.text)}</option>`,
  ).join('');

  const headIco = '<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"></path><circle cx="12" cy="7" r="4"></circle></svg>';

  const switchesHtml = isEdit
    ? `<div class="user-switch-row">
        <label class="user-switch">
          <input type="checkbox" id="fUserApprove" ${canApprove ? 'checked' : ''}>
          <span class="user-switch-track"></span>
          <span>Approve Reservasi</span>
        </label>
        <label class="user-switch tone-warn">
          <input type="checkbox" id="fUserMaster" ${canMaster ? 'checked' : ''}>
          <span class="user-switch-track"></span>
          <span>Kelola Master &amp; Sistem</span>
        </label>
        <label class="user-switch tone-ok ${disableActiveSwitch ? 'is-disabled' : ''}">
          <input type="checkbox" id="fUserActive" ${isActive ? 'checked' : ''} ${disableActiveSwitch ? 'disabled' : ''}>
          <span class="user-switch-track"></span>
          <span>Akun Aktif</span>
        </label>
      </div>`
    : '';

  const datalistHtml = !isEdit
    ? `<datalist id="userNidList">${kandidat.map((p) => `<option value="${esc(p.nid)}">${esc(p.nama || p.nama_lengkap || '')}</option>`).join('')}</datalist>`
    : '';

  openModal(
    `<div class="user-modal-head">
      ${headIco}
      <h3>${isEdit ? 'Edit Dual-Role Akun SSO' : 'Tambah Akun SSO Baru'}</h3>
    </div>
    <div class="user-form-stack">
      <div class="user-form-grid-top">
        <label class="field">
          <span>NID / Username <b class="req">*</b></span>
          <input id="fUserNid" type="text" value="${esc(nidVal)}" ${isEdit ? 'disabled' : 'list="userNidList" data-input="onUserNidAutofill" data-debounce="250"'} placeholder="Contoh: 9210002B" autocomplete="off">
        </label>
        <label class="field">
          <span>Unit Kerja / Bidang</span>
          <input id="fUserUnit" type="text" value="${esc(unitVal)}" data-input="onUserFieldManualEdit" placeholder="Divisi TDC">
        </label>
      </div>
      ${!isEdit ? '<small id="fUserNidHint" class="muted-block" aria-live="polite"></small>' : ''}
      ${datalistHtml}
      <label class="field">
        <span>Nama Lengkap <b class="req">*</b></span>
        <input id="fUserFullname" type="text" value="${esc(nameVal)}" data-input="onUserFieldManualEdit" placeholder="Nama lengkap pegawai (otomatis mengikuti data pegawai)">
      </label>
      <label class="field">
        <span>Alamat Email Korporat <small class="muted">(default NID@pln-npservices.com)</small></span>
        <input id="fUserEmail" type="email" value="${esc(emailVal)}" data-input="onUserFieldManualEdit" placeholder="NID@pln-npservices.com (otomatis jika dikosongkan)">
      </label>
      <div class="form-grid two" style="margin:0;">
        <label class="field">
          <span>Role Website Monitoring <b class="req">*</b></span>
          <select id="fUserMonRole">${roleOpts(MON_ROLE_SELECT_ITEMS, monRole)}</select>
        </label>
        <label class="field">
          <span>Role Manajemen TDC <b class="req">*</b></span>
          <select id="fUserResRole" data-change="onUserResRoleChange">${roleOpts(RES_ROLE_SELECT_ITEMS, resRole)}</select>
        </label>
      </div>
      <label class="field">
        <span>Catatan Peran / Skenario (Opsional)</span>
        <input id="fUserCatatan" type="text" value="${esc(catatanVal)}" placeholder="Contoh: PIC Reservasi & Monitoring">
      </label>
      <label class="field">
        <span>${isEdit ? 'Kata Sandi Baru (Kosongkan jika tidak diganti)' : 'Kata Sandi (min. 8 karakter) <b class="req">*</b>'}</span>
        <input id="fUserPass" type="password" placeholder="${isEdit ? 'Kosongkan bila tidak ingin mengubah sandi' : 'Minimal 8 karakter'}" autocomplete="new-password" minlength="8">
      </label>
      ${switchesHtml}
    </div>
    <div class="modal-actions">
      <button type="button" class="btn btn-outline" data-action="closeModal">Batal</button>
      <button type="button" class="btn btn-primary" data-action="saveUserForm" data-mode="${isEdit ? 'edit' : 'create'}" data-nid="${esc(nidVal)}">Simpan Akun SSO</button>
    </div>`,
    { label: isEdit ? 'Edit Dual-Role Akun SSO' : 'Tambah Akun SSO Baru', wide: false },
  );
}

function openCreateUser() {
  openUserDialog(null);
}

function openEditUser(btn) {
  const nid = btn.dataset.nid;
  const u = users.find((x) => (x.nid || x.username) === nid);
  if (!u) return;
  openUserDialog(u);
}

/** Tandai field profil telah diubah manual agar tidak tertimpa auto-fill NID. */
function onUserFieldManualEdit(el) {
  if (!el) return;
  el.dataset.manual = el.value.trim() ? '1' : '';
}

/** Auto-lengkapi nama (verbatim), email (default NID@pln-npservices.com), & unit kerja dari Master Pegawai server. */
async function onUserNidAutofill(el) {
  const val = String(el?.value || '').trim().toUpperCase();
  const seq = ++userLookupSeq;
  const fnEl = byId('fUserFullname');
  const emEl = byId('fUserEmail');
  const unEl = byId('fUserUnit');
  const hintEl = byId('fUserNidHint');
  const dlEl = byId('userNidList');

  if (!val) {
    if (fnEl && fnEl.dataset.manual !== '1') fnEl.value = '';
    if (emEl && emEl.dataset.manual !== '1') emEl.value = '';
    if (unEl && unEl.dataset.manual !== '1') unEl.value = 'Divisi TDC';
    if (hintEl) hintEl.textContent = '';
    return;
  }

  // Isi cepat dari cache lokal sambil menunggu lookup penuh dari server
  const localPeg = (state.pegawai || []).find((p) => String(p.nid || '').trim().toUpperCase() === val);
  if (localPeg) {
    if (fnEl && fnEl.dataset.manual !== '1') fnEl.value = localPeg.nama || localPeg.nama_lengkap || '';
    if (emEl && emEl.dataset.manual !== '1') {
      emEl.value = formatEmailDisplay(localPeg.email || localPeg.email_korporat, '') || buildDefaultCorpEmail(val);
    }
    if (unEl && unEl.dataset.manual !== '1' && localPeg.unit) unEl.value = localPeg.unit;
  }

  try {
    const res = await api.get(`/api/users/lookup-pegawai?nid=${encodeURIComponent(val)}&suggest=true`);
    if (seq !== userLookupSeq) return;
    if (dlEl && Array.isArray(res.suggestions) && res.suggestions.length) {
      dlEl.innerHTML = res.suggestions
        .map((s) => `<option value="${esc(s.nid)}">${esc(s.nama_lengkap || '')}</option>`)
        .join('');
    }
    if (res.is_synthetic) {
      if (hintEl) hintEl.textContent = res.message || 'Pegawai tanpa NID resmi (NON-NID) tidak dapat dibuatkan akun login.';
      return;
    }
    if (res.found && res.pegawai) {
      const p = res.pegawai;
      if (fnEl && fnEl.dataset.manual !== '1') fnEl.value = p.nama_lengkap || '';
      if (emEl && emEl.dataset.manual !== '1') emEl.value = p.default_email || buildDefaultCorpEmail(p.nid);
      if (unEl && unEl.dataset.manual !== '1') unEl.value = p.unit_kerja || 'Divisi TDC';
      if (hintEl) {
        hintEl.textContent = res.has_account
          ? `Perhatian: ${p.nama_lengkap} (${p.nid}) sudah memiliki akun login aktif.`
          : `Cocok data pegawai: ${p.nama_lengkap} (${p.unit_kerja || '-'})`;
      }
    } else {
      if (fnEl && fnEl.dataset.manual !== '1') fnEl.value = '';
      if (unEl && unEl.dataset.manual !== '1') unEl.value = 'Divisi TDC';
      if (emEl && emEl.dataset.manual !== '1') emEl.value = res.default_email || buildDefaultCorpEmail(val);
      if (hintEl) hintEl.textContent = 'NID belum ada di Master Pegawai — akan dibuat otomatis saat disimpan.';
    }
  } catch {
    if (seq !== userLookupSeq) return;
    if (!localPeg && emEl && emEl.dataset.manual !== '1' && !isSyntheticNid(val)) {
      emEl.value = buildDefaultCorpEmail(val);
    }
  }
}

/** Sinkronkan switch Approve Reservasi & Kelola Master ketika Role Manajemen TDC diubah (identik Console). */
function onUserResRoleChange(el) {
  const r = String(el?.value || 'viewer').toLowerCase();
  const appEl = byId('fUserApprove');
  const mstEl = byId('fUserMaster');
  if (appEl) appEl.checked = ['admin', 'staff'].includes(r);
  if (mstEl) mstEl.checked = r === 'admin';
}

/** Simpan form Tambah / Edit Akun SSO Dual-Role. */
async function saveUserForm(btn) {
  const isEdit = btn.dataset.mode === 'edit';
  const nid = (isEdit ? btn.dataset.nid : (byId('fUserNid')?.value || '')).trim().toUpperCase();
  const fullname = (byId('fUserFullname')?.value || '').trim();
  const email = (byId('fUserEmail')?.value || '').trim();
  const unitKerja = (byId('fUserUnit')?.value || '').trim() || 'Divisi TDC';
  const monRole = (byId('fUserMonRole')?.value || 'viewer').trim().toLowerCase();
  const resRole = (byId('fUserResRole')?.value || 'viewer').trim().toLowerCase();
  const catatan = (byId('fUserCatatan')?.value || '').trim();
  const password = (byId('fUserPass')?.value || '').trim();

  if (!nid || !fullname) {
    return toast.warn('Harap lengkapi NID dan Nama Lengkap pengguna.');
  }
  if (isSyntheticNid(nid)) {
    return toast.warn('Pegawai tanpa NID resmi (NON-NID) tidak dapat diberi akun login. Promosikan ke NID resmi terlebih dahulu.');
  }
  if (email && (isPlaceholderEmail(email) || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email))) {
    return toast.warn('Format alamat email tidak valid (atau kosongkan jika belum ada).');
  }
  if (!isEdit && (!password || password.length < 8)) {
    return toast.warn('Kata sandi akun baru minimal 8 karakter.');
  }
  if (isEdit && password && password.length < 8) {
    return toast.warn('Kata sandi baru minimal 8 karakter.');
  }

  const payload = {
    nid,
    fullname,
    email,
    unit_kerja: unitKerja,
    role: monRole,
    monitoring_role: monRole,
    reservasi_role: resRole,
    catatan_skenario: catatan,
  };

  if (isEdit) {
    const appEl = byId('fUserApprove');
    const mstEl = byId('fUserMaster');
    const actEl = byId('fUserActive');
    if (appEl) payload.can_approve_reservasi = appEl.checked;
    if (mstEl) payload.can_manage_master = mstEl.checked;
    if (actEl && !actEl.disabled) payload.is_active = actEl.checked;
    if (password) payload.password = password;
  } else {
    payload.password = password;
    payload.can_approve_reservasi = ['admin', 'staff'].includes(resRole);
    payload.can_manage_master = resRole === 'admin';
  }

  await withBusy(btn, 'Menyimpan...', async () => {
    try {
      if (isEdit) {
        await api.put(`/api/users/${encodeURIComponent(nid)}`, payload);
        toast.ok('Akun SSO & dual-role berhasil diperbarui.');
      } else {
        await api.post('/api/users', payload);
        toast.ok('Pengguna SSO baru berhasil ditambahkan.');
      }
      closeModal();
      await loadUsers();
    } catch (e) {
      toast.err(e.message, 'Gagal Menyimpan Pengguna');
    }
  });
}

/** Hapus (soft-delete kepatuhan) akun pengguna dengan konfirmasi dialog. */
async function deleteUser(btn) {
  const nid = btn.dataset.nid;
  const u = users.find((x) => (x.nid || x.username) === nid);
  if (!u) return;
  const label = u.fullname || u.nama_lengkap || nid;
  const ok = await confirmDialog(
    `Hapus pengguna '${label}' (${nid})? Akun akan dinonaktifkan secara permanen (soft-delete) dengan jejak audit tetap tersimpan.`,
    { title: 'Hapus Pengguna', confirmText: 'Hapus Pengguna', danger: true },
  );
  if (!ok) return;

  await withBusy(btn, '...', async () => {
    try {
      await api.del(`/api/users/${encodeURIComponent(nid)}`);
      toast.ok('Pengguna berhasil dihapus.');
      await loadUsers();
    } catch (e) {
      toast.err(e.message, 'Gagal Menghapus Pengguna');
    }
  });
}

/** Daftarkan view user dan seluruh aksi kelola akun SSO dual-role & permintaan akun Admin. */
export function initUsers() {
  registerView('user', loadUsers);
  registerActions({
    renderUsers: () => { state.page.user = 1; renderUsers(); },
    loadAccountRequests,
    approveAccountRequest,
    rejectAccountRequest,
    loadProfileRequests,
    approveProfileRequest,
    rejectProfileRequest,
    openCreateUser,
    openEditUser,
    onUserFieldManualEdit,
    onUserNidAutofill,
    onUserResRoleChange,
    saveUserForm,
    deleteUser,
  });
}
export { renderUsers };
