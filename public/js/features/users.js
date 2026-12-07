/* ============================================================================
 * KATEGORI        : FRONTEND FITUR - KELOLA AKUN & HAK AKSES (ADMIN)
 * FUNGSI          : Manajemen akun login RBAC 4-peran (buat akun, ubah role,
 *                   aktif/nonaktif, dan reset password sementara sekali tampil).
 * CARI            : [CARI: kelola user, buat akun login, ubah role, reset password akun]
 * TITIK UBAH UTAMA: loadUsers, renderUsers, saveNewUser, changeUserRole, submitResetUserPassword, initUsers
 * ============================================================================ */

/** Kelola User & Hak Akses (Admin): buat akun, ubah role, aktif/nonaktif, reset password. */
import { api } from '../core/api.js';
import { state } from '../core/store.js';
import { registerActions } from '../core/actions.js';
import { registerView, ROLE_LABEL } from '../core/session.js';
import { openModal, closeModal, confirmDialog, withBusy } from '../ui/modal.js';
import { toast } from '../ui/toast.js';
import { emptyRow, paginate, pagerHtml } from '../ui/table.js';
import { esc, byId } from '../utils/html.js';
import { fmtDateTime } from '../utils/date.js';

let users = [];
let accountRequests = [];
const ROLES = ['admin', 'staff', 'manajemen', 'viewer'];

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
    pending: '<span class="status warning">Menunggu</span>',
    approved: '<span class="status aktif">Disetujui</span>',
    rejected: '<span class="status expired">Ditolak</span>',
  };
  tbl.innerHTML = `<thead><tr><th>Pemohon</th><th>Email &amp; Unit</th><th>Diajukan</th><th>Role</th><th>Status</th><th>Aksi</th></tr></thead><tbody>${
    accountRequests.length ? accountRequests.map((r) => `<tr>
      <td><b>${esc(r.fullname)}</b><small class="muted-block">${esc(r.nid)}</small></td>
      <td>${esc(r.email)}<small class="muted-block">${esc(r.unit_kerja || '-')}</small></td>
      <td class="nowrap">${r.created_at ? fmtDateTime(r.created_at) : '-'}</td>
      <td>${r.status === 'pending'
        ? `<select id="reqRole_${r.id}" aria-label="Role untuk ${esc(r.nid)}">${ROLES.map((rl) => `<option value="${rl}" ${rl === (r.requested_role || 'viewer') ? 'selected' : ''}>${esc(ROLE_LABEL[rl])}</option>`).join('')}</select>`
        : esc(ROLE_LABEL[r.requested_role] || r.requested_role)}</td>
      <td>${statusMap[r.status] || esc(r.status)}${r.reviewed_by ? `<small class="muted-block">oleh ${esc(r.reviewed_by)}</small>` : ''}</td>
      <td class="nowrap row-actions">${r.status === 'pending'
        ? `<button type="button" class="btn btn-primary btn-sm" data-action="approveAccountRequest" data-id="${r.id}" data-nid="${esc(r.nid)}">Setujui</button>
           <button type="button" class="btn btn-outline btn-sm" data-action="rejectAccountRequest" data-id="${r.id}" data-nid="${esc(r.nid)}">Tolak</button>`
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

/** Ambil daftar seluruh akun pengguna dari server lalu render tabel manajemen akun. */
async function loadUsers() {
  const tbl = byId('userMgmtTable');
  if (!tbl) return;
  loadAccountRequests();
  try { users = (await api.get('/api/users')).data || []; } catch (e) { tbl.innerHTML = `<tbody>${emptyRow(6, e.message)}</tbody>`; return; }
  renderUsers();
}

/** Render tabel akun terpaginasi lengkap dengan kontrol role, status aktif, dan reset password. */
function renderUsers() {
  const tbl = byId('userMgmtTable');
  if (!tbl) return;
  const q = (byId('userSearch')?.value || '').trim().toLowerCase();
  const role = byId('userRoleFilter')?.value || '';
  const rows = users.filter((u) => (!q || `${u.nama_lengkap || ''} ${u.nid}`.toLowerCase().includes(q)) && (!role || u.role === role));
  const pg = paginate(rows, state.page.user); state.page.user = pg.page;
  const me = state.currentUser ? state.currentUser.nid : '';
  tbl.innerHTML = `<thead><tr><th>Pegawai</th><th>Unit</th><th>Role</th><th>Status</th><th>Login terakhir</th><th>Aksi</th></tr></thead><tbody>${
    pg.items.length ? pg.items.map((u) => { const self = u.nid === me; return `<tr>
      <td><b>${esc(u.nama_lengkap || '-')}</b><small class="muted-block">${esc(u.nid)}${self ? ' · akun Anda' : ''}</small></td><td>${esc(u.unit_kerja || '-')}</td>
      <td><select aria-label="Role ${esc(u.nid)}" data-change="changeUserRole" data-nid="${esc(u.nid)}" ${self ? 'disabled' : ''}>${ROLES.map((r) => `<option value="${r}" ${u.role === r ? 'selected' : ''}>${esc(ROLE_LABEL[r])}</option>`).join('')}</select></td>
      <td><span class="status ${u.is_active ? 'aktif' : 'expired'}">${u.is_active ? 'Aktif' : 'Nonaktif'}</span></td>
      <td class="nowrap">${u.last_login ? fmtDateTime(u.last_login) : '<span class="muted">Belum pernah</span>'}</td>
      <td class="nowrap row-actions"><button class="btn btn-outline btn-sm" data-action="toggleUserActive" data-nid="${esc(u.nid)}" ${self ? 'disabled' : ''}>${u.is_active ? 'Nonaktifkan' : 'Aktifkan'}</button>
        <button class="btn btn-outline btn-sm" data-action="resetUserPassword" data-nid="${esc(u.nid)}">Reset password</button></td></tr>`; }).join('')
      : emptyRow(6, users.length ? 'Tidak ada akun yang cocok.' : 'Belum ada akun.')}</tbody>`;
  byId('userPager').innerHTML = pagerHtml('user', pg);
}

function showTempPassword(nid, pass, title) {
  openModal(`<h3>${esc(title)}</h3>
    <p class="note">Password sementara untuk <b>${esc(nid)}</b> hanya ditampilkan <b>sekali</b>. Sampaikan langsung ke pemilik akun dan minta ia menggantinya setelah masuk.</p>
    <div class="temp-pass"><code id="tempPass">${esc(pass)}</code><button type="button" class="btn btn-outline btn-sm" data-action="copyTempPass">Salin</button></div>
    <div class="modal-actions"><button type="button" class="btn btn-primary" data-action="closeModal">Selesai</button></div>`, { label: title });
}

function openCreateUser() {
  const punya = new Set(users.map((u) => u.nid));
  const kandidat = state.pegawai.filter((p) => !punya.has(p.nid));
  openModal(`<h3>Buat akun login</h3>
    <div class="form-grid two">
      <label class="field"><span>Pegawai <b class="req">*</b></span><input id="fUserNid" list="userNidList" placeholder="Ketik NID atau nama" autocomplete="off"></label>
      <label class="field"><span>Role</span><select id="fUserRole">${ROLES.map((r) => `<option value="${r}" ${r === 'viewer' ? 'selected' : ''}>${esc(ROLE_LABEL[r])}</option>`).join('')}</select></label>
    </div>
    <datalist id="userNidList">${kandidat.map((p) => `<option value="${esc(p.nid)}">${esc(p.nama)}</option>`).join('')}</datalist>
    <label class="field" style="margin-top:10px;"><span>Password Awal (Opsional)</span>
      <input id="fUserPass" type="text" placeholder="Minimal 8 karakter (kosongkan untuk acak otomatis)" autocomplete="new-password" minlength="8">
      <small class="muted">Tentukan password minimal 8 karakter atau kosongkan untuk dibuat acak otomatis.</small>
    </label>
    <p class="note">${kandidat.length} pegawai belum memiliki akun.</p>
    <div class="modal-actions"><button type="button" class="btn btn-outline" data-action="closeModal">Batal</button>
      <button type="button" class="btn btn-primary" data-action="saveNewUser">Buat akun</button></div>`, { label: 'Buat akun' });
}

/** Simpan pembuatan akun baru (password kustom min. 8 karakter atau acak server). */
async function saveNewUser(btn) {
  const nid = byId('fUserNid').value.trim().toUpperCase();
  if (!nid) return toast.warn('Isi NID pegawai.');
  const pass = (byId('fUserPass')?.value || '').trim();
  if (pass && pass.length < 8) return toast.warn('Password awal minimal 8 karakter.');
  const payload = { nid, role: byId('fUserRole').value };
  if (pass) payload.password = pass;
  await withBusy(btn, 'Membuat...', async () => {
    try {
      const r = await api.post('/api/users', payload);
      closeModal(); await loadUsers(); showTempPassword(r.data.nid, r.password_sementara, r.is_custom ? 'Akun berhasil dibuat (Password Kustom)' : 'Akun berhasil dibuat');
    } catch (e) { toast.err(e.message, 'Gagal Membuat Akun'); }
  });
}

async function changeUserRole(el) {
  const u = users.find((x) => x.nid === el.dataset.nid);
  if (!u) return;
  if (!(await confirmDialog(`Ubah role ${u.nama_lengkap || u.nid} dari ${ROLE_LABEL[u.role]} menjadi ${ROLE_LABEL[el.value]}?`, { title: 'Ubah Role', confirmText: 'Ubah', danger: false }))) { el.value = u.role; return; }
  try { const r = await api.put(`/api/users/${encodeURIComponent(u.nid)}`, { role: el.value }); toast.ok(r.message); await loadUsers(); } catch (e) { el.value = u.role; toast.err(e.message); }
}

async function toggleUserActive(btn) {
  const u = users.find((x) => x.nid === btn.dataset.nid);
  if (!u) return;
  if (u.is_active && !(await confirmDialog(`Nonaktifkan akun ${u.nama_lengkap || u.nid}? Sesi yang sedang berjalan langsung berakhir.`, { title: 'Nonaktifkan Akun', confirmText: 'Nonaktifkan' }))) return;
  await withBusy(btn, '...', async () => {
    try { const r = await api.put(`/api/users/${encodeURIComponent(u.nid)}`, { is_active: !u.is_active }); toast.ok(r.message); await loadUsers(); } catch (e) { toast.err(e.message); }
  });
}

function resetUserPassword(btn) {
  const u = users.find((x) => x.nid === btn.dataset.nid);
  if (!u) return;
  openModal(`<h3>Atur Ulang / Reset Password</h3>
    <p class="note">Atur ulang password untuk akun <b>${esc(u.nama_lengkap || u.nid)}</b> (${esc(u.nid)}). Sesi login lama akun ini akan otomatis dicabut.</p>
    <div class="field" style="margin-bottom:12px;">
      <label for="fResetCustomPass"><span>Password Baru</span></label>
      <input id="fResetCustomPass" type="text" placeholder="Minimal 8 karakter atau kosongkan untuk acak" autocomplete="new-password" minlength="8">
      <small class="muted">Ketik password baru minimal 8 karakter atau biarkan kosong untuk menghasilkan password acak otomatis.</small>
    </div>
    <div style="display:flex;gap:8px;margin-bottom:16px;">
      <button type="button" class="btn btn-outline btn-sm" data-action="quickClearResetPass">Kosongkan (Acak)</button>
    </div>
    <div class="modal-actions">
      <button type="button" class="btn btn-outline" data-action="closeModal">Batal</button>
      <button type="button" class="btn btn-primary" data-action="submitResetUserPassword" data-nid="${esc(u.nid)}">Simpan Password</button>
    </div>`, { label: 'Reset Password' });
}

function quickClearResetPass() {
  const el = byId('fResetCustomPass');
  if (el) el.value = '';
}

/** Proses reset password akun di server dan tampilkan sandi sementara sekali lihat. */
async function submitResetUserPassword(btn) {
  const nid = btn.dataset.nid;
  if (!nid) return;
  const pass = (byId('fResetCustomPass')?.value || '').trim();
  if (pass && pass.length < 8) return toast.warn('Password baru minimal 8 karakter.');
  const payload = pass ? { password: pass } : {};
  await withBusy(btn, 'Menyimpan...', async () => {
    try {
      const r = await api.post(`/api/users/${encodeURIComponent(nid)}/reset-password`, payload);
      closeModal();
      showTempPassword(r.nid, r.password_sementara, r.is_custom ? 'Password Berhasil Diatur' : 'Password Berhasil Direset');
    } catch (e) {
      toast.err(e.message, 'Gagal Reset Password');
    }
  });
}

async function copyTempPass() {
  const t = byId('tempPass')?.textContent || '';
  try { await navigator.clipboard.writeText(t); toast.ok('Password berhasil disalin.'); } catch { toast.info('Salin manual: pilih teks password lalu tekan Ctrl+C.'); }
}

/** Daftarkan view user dan seluruh aksi kelola akun Admin. */
export function initUsers() {
  registerView('user', loadUsers);
  registerActions({
    renderUsers: () => { state.page.user = 1; renderUsers(); },
    loadAccountRequests, approveAccountRequest, rejectAccountRequest,
    openCreateUser, saveNewUser, changeUserRole, toggleUserActive, resetUserPassword,
    submitResetUserPassword, quickClearResetPass, copyTempPass,
  });
}
export { renderUsers };
