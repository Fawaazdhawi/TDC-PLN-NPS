/* ============================================================================
 * KATEGORI        : FRONTEND CORE - SESI, RBAC & NAVIGASI VIEW
 * FUNGSI          : Autentikasi cookie/CSRF, pemulihan sesi, logout POST beserta
 *                   pembersihan kunci BYOK, routing view per peran, idle timer, dan tema.
 * CARI            : [CARI: login monitoring, logout post, hak akses menu, ganti password, idle timeout]
 * TITIK UBAH UTAMA: VIEW_ACCESS, activateView, restoreSession, doLogin, doLogout, initSession
 * ============================================================================ */

/**
 * Sesi & navigasi: login (wajib lolos server), pemulihan sesi, logout, batas waktu idle,
 * ganti password, menu per peran, tema, sidebar & laci navigasi ponsel.
 */
import { api, apiUrl, getCsrfToken, setToken, setUnauthorizedHandler } from './api.js';
import { state, resetData, isAdmin, isStaff, isManajemen, isViewer } from './store.js';
import { syncData } from './data.js';
import { registerActions } from './actions.js';
import { openModal, closeModal, setBusy } from '../ui/modal.js';
import { showToast, toast } from '../ui/toast.js';
import { esc, byId, $$ } from '../utils/html.js';
import { fmtDate, todayWib } from '../utils/date.js';

export const ROLE_LABEL = {
  admin: 'Admin TDC (Super Admin)',
  staff: 'Staff TDC (Operasional)',
  manajemen: 'Manajemen (Executive View)',
  viewer: 'Viewer (Pegawai)',
};

const ROLE_SHORT_LABEL = {
  admin: 'Admin TDC',
  staff: 'Staff TDC',
  manajemen: 'Manajemen',
  viewer: 'Pegawai',
};

export const VIEW_TITLES = {
  dashboard: 'Dashboard Utama',
  dashboardManajemen: 'Executive Management Dashboard',
  dataPribadi: 'Data Pribadi Pegawai',
  sertifikasi: 'Data Sertifikasi Pegawai',
  pelatihan: 'Data Pelatihan Pegawai',
  sertifikatEksternal: 'Data Sertifikat Eksternal',
  generateSertifikat: 'Generate Sertifikat',
  history: 'Riwayat & Arsip Sertifikasi',
  pegawai: 'Data Pegawai',
  import: 'Bulk Import Excel & PDF',
  email: 'Pengingat Email & Audit',
  kode: 'Kelola Kode Jabatan (Khusus Admin)',
  user: 'Kelola User & Hak Akses',
  backupDb: 'Backup Database Monitoring (Khusus Admin)',
  zonaUji: 'Zona Uji — Reset Data (Khusus Admin)',
};

/** Akses tampilan per peran (selaras dengan RBAC backend). */
const VIEW_ACCESS = {
  admin: ['dashboard', 'dashboardManajemen', 'sertifikasi', 'pelatihan', 'sertifikatEksternal', 'generateSertifikat', 'history', 'pegawai', 'import', 'email', 'auditLogSertifikasi', 'kode', 'user', 'backupDb', 'zonaUji', 'dataPribadi'],
  staff: ['dashboard', 'sertifikasi', 'pelatihan', 'sertifikatEksternal', 'generateSertifikat', 'history', 'pegawai', 'import', 'email', 'auditLogSertifikasi', 'dataPribadi'],
  manajemen: ['dashboardManajemen', 'sertifikatEksternal', 'auditLogSertifikasi', 'dataPribadi'],
  viewer: ['dataPribadi'],
};
const HOME = { admin: 'dashboard', staff: 'dashboard', manajemen: 'dashboardManajemen', viewer: 'dataPribadi' };

const renderers = {};
let ensureViewLoaded = async () => {};
/** Fitur mendaftarkan fungsi render per tampilan, dan main.js mendaftarkan lazy loader. */
export function registerView(name, fn) { renderers[name] = fn; }
export function setViewLoader(fn) { ensureViewLoaded = typeof fn === 'function' ? fn : async () => {}; }
export function currentView() {
  const el = document.querySelector('.view.active');
  return el ? el.id.replace('view-', '') : null;
}
export function renderCurrent() {
  const v = currentView();
  if (!v) return;
  if (renderers[v]) {
    renderers[v]();
  } else {
    ensureViewLoaded(v).then(() => {
      if (currentView() === v && renderers[v]) renderers[v]();
    }).catch(() => {});
  }
}

/** Aktifkan view Monitoring sesuai hak akses peran dan muat modul fiturnya jika belum tersedia. */
export function activateView(v, { push = true } = {}) {
  const allowed = VIEW_ACCESS[state.role] || [];
  if (!allowed.includes(v)) v = HOME[state.role] || 'dataPribadi';
  if (isMobileNav()) toggleMobileNav(false);
  const navView = v === 'history' ? 'sertifikasi' : v;
  $$('.nav button[data-view]').forEach((b) => {
    const on = b.dataset.view === navView;
    b.classList.toggle('active', on);
    if (on) b.setAttribute('aria-current', 'page'); else b.removeAttribute('aria-current');
  });

  // Handle dropdown sidebar Sertifikat
  const ddSertifikat = byId('nav-dropdown-sertifikat');
  const btnDdToggle = byId('nav-btn-sertifikat');
  const isSertView = (v === 'sertifikasi' || v === 'history' || v === 'sertifikatEksternal');
  if (ddSertifikat) {
    if (isSertView) {
      ddSertifikat.classList.add('open');
      if (btnDdToggle) btnDdToggle.classList.add('active-parent');
    } else {
      if (btnDdToggle) btnDdToggle.classList.remove('active-parent');
    }
  }

  $$('.view').forEach((el) => el.classList.toggle('active', el.id === `view-${v}`));
  $$('.tab-pill-btn').forEach((b) => b.classList.toggle('active', b.dataset.view === v));
  const title = byId('pageTitle');
  if (title) title.textContent = VIEW_TITLES[v] || v;
  document.title = `${VIEW_TITLES[v] || 'Monitoring'} · PLN NPS TDC`;
  if (push && location.hash !== `#${v}`) history.replaceState(null, '', `#${v}`);
  if (renderers[v]) {
    renderers[v]();
  } else {
    ensureViewLoaded(v).then(() => {
      if (currentView() === v && renderers[v]) renderers[v]();
    }).catch((err) => console.error(`[view] gagal memuat modul ${v}:`, err));
  }
  const main = document.querySelector('.content');
  if (main) main.scrollTop = 0;
}

/** Sinkronkan visibilitas menu sidebar dan lencana peran sesuai VIEW_ACCESS. */
function applyRoleToNav() {
  const allowed = new Set(VIEW_ACCESS[state.role] || []);
  $$('.nav button[data-view]').forEach((b) => { b.style.display = allowed.has(b.dataset.view) ? '' : 'none'; });
  const show = (id, on) => { const el = byId(id); if (el) el.style.display = on ? '' : 'none'; };
  show('sec-admin', isAdmin());
  show('nav-backupDb', isAdmin());
  show('nav-reset', isAdmin());
  show('sec-pribadi', true);

  // Tampilkan container dropdown Sertifikat bila memiliki akses ke internal atau eksternal
  const canSeeInternal = allowed.has('sertifikasi');
  const canSeeEksternal = allowed.has('sertifikatEksternal');
  const ddSertifikat = byId('nav-dropdown-sertifikat');
  if (ddSertifikat) {
    ddSertifikat.style.display = (canSeeInternal || canSeeEksternal) ? '' : 'none';
  }

  const badge = byId('roleBadge');
  if (badge) { badge.textContent = ROLE_SHORT_LABEL[state.role] || ROLE_LABEL[state.role] || state.role; badge.className = `badge-role role-${state.role}`; }
  const sbName = byId('sbUserName');
  if (sbName) sbName.textContent = state.currentUser.nama || state.currentUser.nid || '-';
  const sbRole = byId('sbUserRole');
  if (sbRole) sbRole.textContent = ROLE_SHORT_LABEL[state.role] || state.role;
  const sbNid = byId('sbUserNid');
  if (sbNid) sbNid.textContent = state.currentUser.nid || '-';
  const sbRoleSub = byId('sbUserRoleSub');
  if (sbRoleSub) sbRoleSub.textContent = ROLE_LABEL[state.role] || state.role;
  document.body.dataset.role = state.role;
}

function userFromServer(u) {
  return {
    id_user: u.id_user,
    id_pegawai: u.id_pegawai,
    nid: u.nid || u.username_nid || u.sub,
    nama: u.nama_lengkap || u.nid,
    jabatan: u.nama_jabatan || '-',
    kode_jabatan: u.kode_jabatan || '',
    unit: u.unit_kerja || '',
    email: u.email_korporat || '',
  };
}

async function enterApp(user) {
  state.currentUser = userFromServer(user);
  state.role = user.role;
  byId('loginScreen').style.display = 'none';
  byId('appRoot').style.display = 'flex';
  document.body.classList.add('ready');
  applyRoleToNav();
  const qp = new URLSearchParams(location.search);
  const fromParam = (qp.get('view') || '').trim();
  const fromHash = (location.hash || '').replace('#', '');
  const initialView = fromParam || fromHash || HOME[state.role];
  activateView(initialView);
  window.dispatchEvent(new CustomEvent('tdc-auth-changed', { detail: { action: 'login' } }));
  startIdleTimer();
  syncData()
    .then(() => {
      const qSearch = qp.get('search');
      const qStatus = qp.get('status');
      if (qSearch !== null || qStatus !== null) {
        applyMonitoringSearchFilter(initialView, qSearch, qStatus);
      }
    })
    .catch((err) => {
      toast.err(err.message || 'Gagal memuat data dari server.', 'Sinkronisasi', { aksi: { label: 'Coba lagi', onClick: () => syncData().catch(() => {}) } });
    });
}

function applyMonitoringSearchFilter(view, searchVal, statusVal) {
  if (view === 'sertifikatEksternal') {
    const inp = byId('extSearch');
    const sel = byId('extStatusFilter');
    if (inp && searchVal !== null && searchVal !== undefined) inp.value = searchVal;
    if (sel && statusVal) sel.value = statusVal;
  } else if (view === 'sertifikasi') {
    const inp = byId('sertSearch');
    const sel = byId('sertStatusFilter');
    if (inp && searchVal !== null && searchVal !== undefined) inp.value = searchVal;
    if (sel && statusVal) sel.value = statusVal;
  }
  renderCurrent();
}

window.tdcMonitoringNav = function (action) {
  if (!action || !state.currentUser) return;
  const view = action.view || HOME[state.role] || 'dataPribadi';
  activateView(view);
  const p = action.params || {};
  if (p.search !== undefined || p.status !== undefined) {
    applyMonitoringSearchFilter(view, p.search, p.status);
  }
};

/** Periksa sesi aktif dari server saat halaman dimuat dan muat direktori akun bila diizinkan. */
export async function restoreSession() {
  setToken(null);
  try {
    const data = await api.get('/api/auth/session');
    if (data && data.allow_public_account_directory === false) {
      accountsDirectoryEnabled = false;
      accountsLoaded = true;
    } else if (data && data.allow_public_account_directory === true) {
      accountsDirectoryEnabled = true;
    }
    if (data && data.authenticated && data.user && data.user.role) {
      await enterApp(data.user);
      return true;
    }
    if (accountsDirectoryEnabled === true) {
      loadRegisteredAccounts();
    }
  } catch {
    setToken(null);
  } finally {
    document.body.classList.add('ready');
  }
  return false;
}

let cachedAccounts = [];
let accountsLoaded = false;
let accountsDirectoryEnabled = null;

export async function loadRegisteredAccounts() {
  if (accountsLoaded || accountsDirectoryEnabled === false) return cachedAccounts;
  try {
    const res = await api.get('/api/auth/registered-accounts');
    if (res && Array.isArray(res.accounts)) {
      cachedAccounts = res.accounts;
      accountsLoaded = true;
      accountsDirectoryEnabled = true;
    }
  } catch (e) {
    if (e && (e.status === 403 || e.status === 401)) {
      accountsLoaded = true;
      accountsDirectoryEnabled = false;
      cachedAccounts = [];
    } else {
      console.warn('Gagal memuat daftar akun terdaftar:', e);
    }
  }
  return cachedAccounts;
}

function renderLoginSuggestions(accounts) {
  const box = byId('loginSuggestions');
  if (!box) return;
  if (!accounts.length) {
    box.innerHTML = '';
    box.hidden = true;
    return;
  }
  box.innerHTML = accounts.slice(0, 8).map((acc) => `
    <div class="login-suggestion-item" data-action="pickLoginAccount" data-nid="${esc(acc.nid)}">
      <div class="lsi-top">
        <span class="lsi-nama">${esc(acc.nama)}</span>
        <span class="lsi-badge role-${esc(acc.role)}">${esc(acc.role_label || acc.role)}</span>
      </div>
      <div class="lsi-sub">
        <span class="lsi-nid">NID: <b>${esc(acc.nid)}</b></span>
        ${acc.unit ? `<span class="lsi-unit">· ${esc(acc.unit)}</span>` : ''}
      </div>
    </div>
  `).join('');
  box.hidden = false;
}

export async function onLoginNidInput(el) {
  const query = (el.value || '').trim().toLowerCase();
  const box = byId('loginSuggestions');
  if (!box) return;
  if (!query) {
    box.innerHTML = '';
    box.hidden = true;
    return;
  }
  const accounts = await loadRegisteredAccounts();
  const filtered = accounts.filter((acc) => {
    const nama = (acc.nama || '').toLowerCase();
    const nid = (acc.nid || '').toLowerCase();
    return nama.includes(query) || nid.includes(query);
  });
  renderLoginSuggestions(filtered);
}

export function pickLoginAccount(el) {
  const nid = el.dataset.nid;
  if (!nid) return;
  const nidInput = byId('loginNid');
  if (nidInput) {
    nidInput.value = nid;
  }
  const box = byId('loginSuggestions');
  if (box) {
    box.innerHTML = '';
    box.hidden = true;
  }
  const passInput = byId('loginPass');
  if (passInput) passInput.focus();
}

async function doLogin(el) {
  const nid = byId('loginNid').value.trim();
  const pass = byId('loginPass').value;
  const err = byId('loginError');
  const box = byId('loginSuggestions');
  if (box) { box.innerHTML = ''; box.hidden = true; }
  if (!nid || !pass) { err.textContent = 'NID dan password wajib diisi.'; return; }
  err.textContent = '';
  const btn = byId('btnLogin');
  setBusy(btn, true, 'Memeriksa...');
  try {
    const data = await api.post('/api/auth/login', { username_nid: nid, password: pass, set_cookie: true });
    setToken(null);
    byId('loginPass').value = '';
    await enterApp(data.user);
  } catch (e) {
    err.textContent = e.message || 'NID atau password salah.';
  } finally {
    setBusy(btn, false);
  }
}

/** Keluar sesi secara aman (bersihkan kunci lokal/BYOK, panggil logout POST + CSRF, reset state). */
export function doLogout(reason) {
  setToken(null);
  try {
    sessionStorage.removeItem('tdc_ai_api_key');
    localStorage.removeItem('tdc_ai_api_key');
    Object.keys(sessionStorage).forEach((k) => {
      if (k && k.startsWith('pln_tdc_gemini_api_key_')) {
        sessionStorage.removeItem(k);
      }
    });
    Object.keys(localStorage).forEach((k) => {
      if (k && ((k.startsWith('tdc_ai_chat_v1:') && k !== 'tdc_ai_chat_v1:guest') || k.startsWith('pln_tdc_gemini_api_key_'))) {
        localStorage.removeItem(k);
      }
    });
  } catch {}
  const csrf = getCsrfToken();
  fetch(apiUrl('/api/auth/logout'), {
    method: 'POST',
    credentials: 'same-origin',
    headers: csrf ? { 'X-CSRF-Token': csrf } : {},
  }).catch(() => {});
  state.currentUser = null;
  state.role = null;
  window.dispatchEvent(new CustomEvent('tdc-auth-changed', { detail: { action: 'logout' } }));
  resetData();
  stopIdleTimer();
  closeModal();
  const box = byId('loginSuggestions');
  if (box) { box.innerHTML = ''; box.hidden = true; }
  byId('loginScreen').style.display = 'flex';
  byId('appRoot').style.display = 'none';
  byId('loginNid').value = '';
  byId('loginPass').value = '';
  byId('loginError').textContent = reason || '';
  history.replaceState(null, '', location.pathname);
}

// ---------------------------------------------------------------- idle timeout
const IDLE_MS = 30 * 60 * 1000;
const WARN_MS = 28 * 60 * 1000;
let lastActivity = Date.now();
let idleTimer = null;
let warned = false;
function bump() { lastActivity = Date.now(); warned = false; }
function startIdleTimer() {
  stopIdleTimer();
  bump();
  idleTimer = setInterval(() => {
    const idle = Date.now() - lastActivity;
    if (idle >= IDLE_MS) doLogout('Sesi berakhir karena tidak ada aktivitas selama 30 menit. Silakan masuk kembali.');
    else if (idle >= WARN_MS && !warned) { warned = true; showToast('Anda akan keluar otomatis dalam 2 menit karena tidak ada aktivitas.', 'warning', 'Sesi Hampir Berakhir'); }
  }, 20000);
}
function stopIdleTimer() { if (idleTimer) clearInterval(idleTimer); idleTimer = null; }

// ---------------------------------------------------------------- ganti password
function openChangePassword() {
  openModal(`
    <h3>Ganti Password</h3>
    <p class="note">Minimal 8 karakter. Setelah diganti, sesi di perangkat lain otomatis berakhir.</p>
    <div class="form-grid">
      <label class="field"><span>Password lama</span><input type="password" id="fPwOld" autocomplete="current-password" required></label>
      <label class="field"><span>Password baru</span><input type="password" id="fPwNew" autocomplete="new-password" minlength="8" required></label>
      <label class="field"><span>Ulangi password baru</span><input type="password" id="fPwNew2" autocomplete="new-password" minlength="8" required data-enter="submitChangePassword"></label>
    </div>
    <div class="modal-actions"><button type="button" class="btn btn-outline" data-action="closeModal">Batal</button>
    <button type="button" class="btn btn-primary" id="btnChangePw" data-action="submitChangePassword">Simpan Password</button></div>`, { label: 'Ganti password' });
}
async function submitChangePassword() {
  const lama = byId('fPwOld').value; const baru = byId('fPwNew').value; const ulang = byId('fPwNew2').value;
  if (baru.length < 8) return toast.warn('Password baru minimal 8 karakter.');
  if (baru !== ulang) return toast.warn('Ulangan password baru tidak sama.');
  const btn = byId('btnChangePw');
  setBusy(btn, true, 'Menyimpan...');
  try {
    await api.post('/api/auth/change-password', { password_lama: lama, password_baru: baru });
    closeModal();
    doLogout('Password berhasil diganti. Silakan masuk dengan password baru.');
  } catch (e) { toast.err(e.message, 'Ganti Password Gagal'); } finally { setBusy(btn, false); }
}

// ---------------------------------------------------------------- tema, sidebar, laci
function updateThemeButton(mode) {
  const label = byId('themeToggleLabel'); const btn = byId('themeToggleBtn');
  if (label) label.textContent = mode === 'dark' ? 'Terang' : 'Gelap';
  if (btn) { btn.classList.toggle('is-dark', mode === 'dark'); btn.setAttribute('aria-pressed', mode === 'dark' ? 'true' : 'false'); }
}
function toggleDarkMode() {
  const target = document.documentElement.getAttribute('data-theme') === 'dark' ? 'light' : 'dark';
  document.documentElement.setAttribute('data-theme', target);
  try {
    localStorage.setItem('pln_theme', target);
    localStorage.setItem('dark_theme', target === 'dark' ? 'true' : 'false');
  } catch { /* abaikan */ }
  updateThemeButton(target);
  renderCurrent();
}
export function isMobileNav() { return window.matchMedia('(max-width: 1024px)').matches; }
export function toggleMobileNav(force) {
  const sb = byId('appSidebar'); const bd = byId('sbBackdrop'); const btn = byId('mobileNavBtn');
  if (!sb) return;
  const open = typeof force === 'boolean' ? force : !sb.classList.contains('open');
  sb.classList.toggle('open', open);
  if (bd) bd.classList.toggle('show', open);
  if (btn) btn.setAttribute('aria-expanded', open ? 'true' : 'false');
}
function toggleSidebar() {
  const sb = document.querySelector('.sidebar');
  sb.classList.toggle('collapsed');
  const c = sb.classList.contains('collapsed');
  try { localStorage.setItem('pln_sb_collapsed', c ? '1' : '0'); } catch { /* abaikan */ }
  byId('sbToggleIcon').innerHTML = c ? '<polyline points="9 18 15 12 9 6"></polyline>' : '<polyline points="15 18 9 12 15 6"></polyline>';
}

function toggleSidebarSertifikat() {
  const dd = byId('nav-dropdown-sertifikat');
  if (dd) dd.classList.toggle('open');
}

/** Inisialisasi listener idle timer, tema, tombol navigasi, dan registrasi aksi sesi. */
export function initSession() {
  setUnauthorizedHandler(() => { if (state.currentUser) doLogout('Sesi login berakhir. Silakan masuk kembali.'); });
  ['mousemove', 'keydown', 'click', 'touchstart', 'scroll'].forEach((ev) => window.addEventListener(ev, bump, { passive: true }));
  const theme = document.documentElement.getAttribute('data-theme') || 'light';
  updateThemeButton(theme);
  try { if (localStorage.getItem('pln_sb_collapsed') === '1') toggleSidebar(); } catch { /* abaikan */ }
  const today = byId('todayDate');
  if (today) today.textContent = fmtDate(todayWib());
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') {
      toggleMobileNav(false);
      const box = byId('loginSuggestions');
      if (box) box.hidden = true;
    }
  });
  document.addEventListener('click', (e) => {
    const box = byId('loginSuggestions');
    if (!box || box.hidden) return;
    if (!e.target.closest('.login-field-wrap')) {
      box.hidden = true;
    }
  });
  window.addEventListener('pageshow', (e) => {
    document.body.classList.add('ready');
    if (e && e.persisted) {
      if (state.currentUser) {
        syncData({ silent: true }).catch(() => {});
      } else {
        restoreSession().catch(() => {});
      }
    }
  });
  window.addEventListener('hashchange', () => { if (state.currentUser) activateView((location.hash || '').replace('#', ''), { push: false }); });
  registerActions({
    doLogin,
    doLogout: () => doLogout(''),
    navigate: (el) => activateView(el.dataset.view),
    toggleSidebarSertifikat,
    toggleDarkMode,
    toggleSidebar,
    toggleMobileNav: () => toggleMobileNav(),
    closeMobileNav: () => toggleMobileNav(false),
    closeModal: () => closeModal(),
    openChangePassword,
    submitChangePassword,
    syncNow: async () => { try { await syncData(); toast.ok('Data terbaru sudah dimuat dari database cloud.', 'Sinkronisasi'); } catch (e) { toast.err(e.message, 'Sinkronisasi Gagal'); } },
    onLoginNidInput,
    pickLoginAccount,
  });
}

export function roleFlags() {
  return { admin: isAdmin(), staff: isStaff(), manajemen: isManajemen(), viewer: isViewer() };
}
export { esc };
