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
import { api, apiUrl } from './core/api.js';
import { installModal } from './ui/modal.js';
import { initSession, restoreSession, renderCurrent, setViewLoader } from './core/session.js';
import { onDataChanged, state } from './core/store.js';
import { installAutoSync } from './core/data.js';
import { byId } from './utils/html.js';

const loadedFeatures = new Map();
const ASSET_Q = (() => {
  try {
    return new URL(import.meta.url).search || '';
  } catch {
    return '';
  }
})();
const importFeature = (file) => import(`./features/${file}${ASSET_Q}`);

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
    loadOnce('dashboard', async () => (await importFeature('dashboard.js')).initDashboard()),
    loadOnce('audit', async () => (await importFeature('audit.js')).initAudit()),
  ]),
  dashboardManajemen: () => loadOnce('dashboard', async () => (await importFeature('dashboard.js')).initDashboard()),
  sertifikasi: () => Promise.all([
    loadOnce('sertifikasi', async () => (await importFeature('sertifikasi.js')).initSertifikasi()),
    loadOnce('pdf', async () => (await importFeature('pdf.js')).initPdf()),
  ]),
  pelatihan: () => Promise.all([
    loadOnce('pelatihan', async () => (await importFeature('pelatihan.js')).initPelatihan()),
    loadOnce('pdf', async () => (await importFeature('pdf.js')).initPdf()),
  ]),
  lampiranKegiatan: () => Promise.all([
    loadOnce('lampiran', async () => (await importFeature('lampiran.js')).initLampiran()),
    loadOnce('pdf', async () => (await importFeature('pdf.js')).initPdf()),
  ]),
  history: () => Promise.all([
    loadOnce('riwayat', async () => (await importFeature('riwayat.js')).initRiwayat()),
    loadOnce('pdf', async () => (await importFeature('pdf.js')).initPdf()),
  ]),
  pegawai: () => Promise.all([
    loadOnce('pegawai', async () => (await importFeature('pegawai.js')).initPegawai()),
    loadOnce('pdf', async () => (await importFeature('pdf.js')).initPdf()),
  ]),
  import: () => loadOnce('importer', async () => (await importFeature('importer.js')).initImporter()),
  email: () => loadOnce('email', async () => (await importFeature('email.js')).initEmail()),
  auditLogSertifikasi: () => loadOnce('audit', async () => (await importFeature('audit.js')).initAudit()),
  auditLog: () => loadOnce('audit', async () => (await importFeature('audit.js')).initAudit()),
  kode: () => loadOnce('jabatan', async () => (await importFeature('jabatan.js')).initJabatan()),
  user: () => loadOnce('users', async () => (await importFeature('users.js')).initUsers()),
  dataPribadi: () => loadOnce('pribadi', async () => (await importFeature('pribadi.js')).initPribadi()),
  backupDb: () => loadOnce('backup', async () => (await importFeature('backup.js')).initBackup()),
  zonaUji: () => loadOnce('reset', async () => (await importFeature('reset.js')).initReset()),
  sertifikatEksternal: () => loadOnce('sertifikat_eksternal', async () => (await importFeature('sertifikat_eksternal.js')).initSertifikatEksternal()),
  generateSertifikat: () => loadOnce('sertifikat_eksternal', async () => (await importFeature('sertifikat_eksternal.js')).initSertifikatEksternal()),
  kodeEllipse: () => Promise.all([
    loadOnce('kode_ellipse', async () => (await importFeature('kode_ellipse.js')).initKodeEllipse()),
    loadOnce('pdf', async () => (await importFeature('pdf.js')).initPdf()),
  ]),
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
  exportPegawaiExcel: 'pegawai',
  togglePegawaiZipPanel: 'pegawai',
  updatePegawaiZipOptions: 'pegawai',
  downloadPegawaiZip: 'pegawai',
  openRiwayat: 'sertifikasi',
  openUploadSert: 'sertifikasi',
  gotoImport: 'sertifikasi',
  openBulkAuditModal: 'sertifikasi',
  openPelatihanForm: 'pelatihan',
  openJadwalMingguanModal: 'pelatihan',
  filterMainDetailTable: 'dashboard',
  filterManajemenDetailTable: 'dashboardManajemen',
  setHistoryTab: 'history',
  filterDashAudit: 'auditLogSertifikasi',
  gotoGenerateSertifikat: 'sertifikatEksternal',
  exportExtExcel: 'sertifikatEksternal',
  openLampiranBySubfolder: 'lampiranKegiatan',
  gotoLampiranSubfolder: 'lampiranKegiatan',
  previewLampiranPdf: 'lampiranKegiatan',
  downloadLampiranPdf: 'lampiranKegiatan',
  openUploadLampiran: 'lampiranKegiatan',
  setEllipseTab: 'kodeEllipse',
  exportForNpsExcel: 'kodeEllipse',
  exportForNpsAllExcel: 'kodeEllipse',
  exportForNpsFilteredExcel: 'kodeEllipse',
  onEllipseCodeSelectChange: 'kodeEllipse',
  onEllipseCodeInputChange: 'kodeEllipse',
  onEllipseIncludeMissingChange: 'kodeEllipse',
  openEllipseCatalogModal: 'kodeEllipse',
  openImportKomparasiModal: 'kodeEllipse',
  openPegawaiBulkImport: 'import',
  switchImportSection: 'import',
  downloadPegawaiTemplate: 'import',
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
    const m = await importFeature('email.js');
    m.gotoAuditPage(page);
    return;
  }
  if (key === 'fullAudit' || key === 'sertAudit') {
    await ensureViewModule('auditLogSertifikasi');
    const m = await importFeature('audit.js');
    m.gotoSertAuditPage(page);
    return;
  }
  const modMap = {
    sert: { view: 'sertifikasi', load: async () => (await importFeature('sertifikasi.js')).renderSertTable },
    lat: { view: 'pelatihan', load: async () => (await importFeature('pelatihan.js')).renderLatTable },
    peg: { view: 'pegawai', load: async () => (await importFeature('pegawai.js')).renderPegTable },
    riw: { view: 'history', load: async () => (await importFeature('riwayat.js')).renderHistory },
    user: { view: 'user', load: async () => (await importFeature('users.js')).renderUsers },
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

/** Terapkan logo & nama header dinamis dari CMS Portal ke sidebar Monitoring. */
function applyMonitoringBranding(branding) {
  if (!branding || typeof branding !== 'object') return;
  const resolveUrl = (u) => {
    const s = String(u || '').trim();
    if (!s) return '';
    if (/^(https?:|data:|blob:)/i.test(s)) return s;
    return apiUrl(s.startsWith('/') ? s : `/${s}`);
  };
  const logoEl = byId('brandLogoImg');
  const titleEl = byId('brandTitleText');
  const subEl = byId('brandSubtitleText');
  const logoUrl = resolveUrl(branding.primary_logo_url || '/assets/images/pln_logo.png');
  const monTitle = String(branding.monitoring_name || '').trim() || 'Monitoring TDC';
  const orgSub = String(branding.org_subtitle || '').trim() || 'PT PLN NPS · DIVISI TDC';
  if (logoEl && logoUrl) {
    logoEl.src = logoUrl;
    logoEl.alt = monTitle;
  }
  if (titleEl) titleEl.textContent = monTitle;
  if (subEl) subEl.textContent = orgSub;
  try {
    const fav = document.querySelector('link[rel="icon"], link[rel="shortcut icon"]');
    if (fav && logoUrl) fav.setAttribute('href', logoUrl);
  } catch { /* abaikan */ }
}

/** Muat identitas header & logo dari localStorage (instan) lalu sinkronkan dari /api/home/portal-cms. */
function initMonitoringBranding() {
  try {
    const cached = JSON.parse(localStorage.getItem('tdc_portal_branding_v1') || 'null');
    if (cached && typeof cached === 'object') applyMonitoringBranding(cached);
  } catch { /* abaikan */ }
  api.get('/api/home/portal-cms')
    .then((res) => {
      const b = res && res.data && res.data.branding;
      if (b && typeof b === 'object') {
        applyMonitoringBranding(b);
        try { localStorage.setItem('tdc_portal_branding_v1', JSON.stringify(b)); } catch { /* abaikan */ }
      }
    })
    .catch(() => { /* gunakan fallback bawaan */ });
  window.addEventListener('storage', (ev) => {
    if (ev.key !== 'tdc_portal_branding_v1' || !ev.newValue) return;
    try {
      const updated = JSON.parse(ev.newValue);
      if (updated && typeof updated === 'object') applyMonitoringBranding(updated);
    } catch { /* abaikan */ }
  });
}

/** Titik inisialisasi awal delegasi event, modal, sesi, dan sinkronisasi data. */
function boot() {
  initMonitoringBranding();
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
  document.querySelectorAll('.sb-act-btn[href]').forEach((link) => {
    link.addEventListener('click', (e) => {
      if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || e.button !== 0) return;
      if (typeof window.showPreloader === 'function') {
        e.preventDefault();
        const targetHref = link.href;
        window.showPreloader(() => { setTimeout(() => { window.location.href = targetHref; }, 470); });
      }
    });
  });
  restoreSession().finally(() => {
    document.body.classList.add('ready');
    requestAnimationFrame(() => {
      if (typeof window.hidePreloader === 'function') window.hidePreloader();
    });
  });
}

if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot); else boot();
