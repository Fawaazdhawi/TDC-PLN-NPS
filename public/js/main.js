/* ============================================================================
 * KATEGORI        : FRONTEND - MONITORING (ENTRYPOINT)
 * FUNGSI          : Bootstrapping ES module konsol Monitoring dan lazy-loading
 *                   dinamis modul fitur berdasarkan view serta aksi aktif.
 * CARI            : [CARI: entrypoint monitoring, lazy load fitur, routing tampilan, boot aplikasi]
 * TITIK UBAH UTAMA: VIEW_LOADERS, ACTION_MODULE_HINTS, ensureViewModule, handleGotoPage, boot
 * ============================================================================ */

/**
 * Titik masuk aplikasi (ES module, tanpa bundler).
 * Seluruh interaksi memakai delegasi event data-* (tanpa handler inline).
 * Modul fitur dimuat lazy via dynamic import() per view/role/aksi aktif (F-52).
 */
import { installDelegation, registerActions, setMissingActionLoader } from './core/actions.js';
import { installModal } from './ui/modal.js';
import { initPlnGridCanvas } from './ui/grid_field.js';
import { initSession, restoreSession, renderCurrent, setViewLoader } from './core/session.js';
import { onDataChanged, state } from './core/store.js';
import { installAutoSync } from './core/data.js';
import { byId } from './utils/html.js';

const loadedFeatures = new Map();

/** Memuat dan menginisialisasi modul fitur sekali saja per kunci (memoized). */
function loadOnce(key, loader) {
  if (!loadedFeatures.has(key)) {
    loadedFeatures.set(key, Promise.resolve().then(loader).catch((err) => {
      loadedFeatures.delete(key);
      throw err;
    }));
  }
  return loadedFeatures.get(key);
}

const VIEW_LOADERS = {
  dashboard: () => Promise.all([
    loadOnce('dashboard', async () => (await import('./features/dashboard.js')).initDashboard()),
    loadOnce('audit', async () => (await import('./features/audit.js')).initAudit()),
  ]),
  dashboardManajemen: () => loadOnce('dashboard', async () => (await import('./features/dashboard.js')).initDashboard()),
  sertifikasi: () => Promise.all([
    loadOnce('sertifikasi', async () => (await import('./features/sertifikasi.js')).initSertifikasi()),
    loadOnce('pdf', async () => (await import('./features/pdf.js')).initPdf()),
  ]),
  pelatihan: () => Promise.all([
    loadOnce('pelatihan', async () => (await import('./features/pelatihan.js')).initPelatihan()),
    loadOnce('pdf', async () => (await import('./features/pdf.js')).initPdf()),
  ]),
  history: () => Promise.all([
    loadOnce('riwayat', async () => (await import('./features/riwayat.js')).initRiwayat()),
    loadOnce('pdf', async () => (await import('./features/pdf.js')).initPdf()),
  ]),
  pegawai: () => Promise.all([
    loadOnce('pegawai', async () => (await import('./features/pegawai.js')).initPegawai()),
    loadOnce('pdf', async () => (await import('./features/pdf.js')).initPdf()),
  ]),
  import: () => loadOnce('importer', async () => (await import('./features/importer.js')).initImporter()),
  email: () => loadOnce('email', async () => (await import('./features/email.js')).initEmail()),
  auditLogSertifikasi: () => loadOnce('audit', async () => (await import('./features/audit.js')).initAudit()),
  auditLog: () => loadOnce('audit', async () => (await import('./features/audit.js')).initAudit()),
  kode: () => loadOnce('jabatan', async () => (await import('./features/jabatan.js')).initJabatan()),
  user: () => loadOnce('users', async () => (await import('./features/users.js')).initUsers()),
  dataPribadi: () => loadOnce('pribadi', async () => (await import('./features/pribadi.js')).initPribadi()),
  backupDb: () => loadOnce('backup', async () => (await import('./features/backup.js')).initBackup()),
  zonaUji: () => loadOnce('reset', async () => (await import('./features/reset.js')).initReset()),
  sertifikatEksternal: () => loadOnce('sertifikat_eksternal', async () => (await import('./features/sertifikat_eksternal.js')).initSertifikatEksternal()),
  generateSertifikat: () => loadOnce('sertifikat_eksternal', async () => (await import('./features/sertifikat_eksternal.js')).initSertifikatEksternal()),
};

/** Memastikan seluruh modul yang dibutuhkan sebuah view telah dimuat. */
async function ensureViewModule(viewName) {
  const fn = VIEW_LOADERS[viewName];
  if (fn) await fn();
}

const ACTION_MODULE_HINTS = {
  previewPdf: 'history',
  downloadPdf: 'history',
  stageFile: 'history',
  openEditScan: 'history',
  saveEditScan: 'history',
  openPersonil: 'pegawai',
  openRiwayat: 'sertifikasi',
  openUploadSert: 'sertifikasi',
  gotoImport: 'sertifikasi',
  openBulkAuditModal: 'sertifikasi',
  openPelatihanForm: 'pelatihan',
  openJadwalMingguanModal: 'pelatihan',
  filterMainDetailTable: 'dashboard',
  filterManajemenDetailTable: 'dashboardManajemen',
  filterDashAudit: 'auditLogSertifikasi',
  gotoGenerateSertifikat: 'sertifikatEksternal',
  exportExtExcel: 'sertifikatEksternal',
};

/** Menunda pemuatan modul fitur hingga aksi terkait pertama kali dipicu pengguna. */
async function ensureActionModule(actionName) {
  const hint = ACTION_MODULE_HINTS[actionName];
  if (hint) {
    await ensureViewModule(hint);
    return;
  }
  if (actionName && (actionName.startsWith('ext') || actionName.includes('Template') || actionName.includes('Gemini') || actionName.includes('Single') || actionName.includes('Bulk'))) {
    await ensureViewModule('sertifikatEksternal');
  }
}

/** Menangani perpindahan halaman paginasi tabel dengan lazy-load modul pemilik tabel. */
async function handleGotoPage(el) {
  const key = el.dataset.pager;
  const page = Number(el.dataset.page) || 1;
  if (key === 'audit') {
    await ensureViewModule('email');
    const m = await import('./features/email.js');
    m.gotoAuditPage(page);
    return;
  }
  if (key === 'fullAudit' || key === 'sertAudit') {
    await ensureViewModule('auditLogSertifikasi');
    const m = await import('./features/audit.js');
    m.gotoSertAuditPage(page);
    return;
  }
  const modMap = {
    sert: { view: 'sertifikasi', load: async () => (await import('./features/sertifikasi.js')).renderSertTable },
    lat: { view: 'pelatihan', load: async () => (await import('./features/pelatihan.js')).renderLatTable },
    peg: { view: 'pegawai', load: async () => (await import('./features/pegawai.js')).renderPegTable },
    riw: { view: 'history', load: async () => (await import('./features/riwayat.js')).renderHistory },
    user: { view: 'user', load: async () => (await import('./features/users.js')).renderUsers },
  };
  const entry = modMap[key];
  if (!entry) return;
  await ensureViewModule(entry.view);
  state.page[key] = page;
  const fn = await entry.load();
  if (typeof fn === 'function') fn();
  const tbl = el.closest('.panel, .view');
  if (tbl) tbl.scrollIntoView({ block: 'start', behavior: 'smooth' });
}

/** Titik inisialisasi awal delegasi event, modal, sesi, dan sinkronisasi data. */
function boot() {
  initPlnGridCanvas();
  setViewLoader(ensureViewModule);
  setMissingActionLoader(ensureActionModule);
  installDelegation(document);
  installModal();
  initSession();
  registerActions({
    gotoPage: handleGotoPage,
  });
  onDataChanged(renderCurrent);
  installAutoSync();
  restoreSession().finally(() => {
    document.body.classList.add('ready');
    if (!state.currentUser) byId('loginNid')?.focus();
  });
}

if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot); else boot();
