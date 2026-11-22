/**
 * Modul Fitur Sertifikat Pelatihan Eksternal (Non-NID)
 * PT PLN Nusantara Power Services (Divisi TDC)
 *
 * Mengelola 2 Menu:
 * 1. Generate Sertifikat: Form data diri satuan + Upload massal (CSV/Excel tanpa NID)
 * 2. Data Sertifikat Eksternal: Tabel riwayat sertifikat terbit, filter lengkap, unduh & pratinjau PDF
 */

import { api, apiUrl, filenameFromDisposition } from '../core/api.js';
import { syncData } from '../core/data.js';
import { state, canManage, isAdmin } from '../core/store.js';
import { registerActions } from '../core/actions.js';
import { registerView, activateView } from '../core/session.js';
import { openModal, closeModal, confirmDialog, withBusy } from '../ui/modal.js';
import { toast } from '../ui/toast.js';
import { pagerHtml, emptyRow } from '../ui/table.js';
import { ICON, svgIcon } from '../ui/icons.js';
import { esc, byId, $$ } from '../utils/html.js';
import { fmtDate, todayWib, toIsoDate } from '../utils/date.js';

const DEFAULT_TEMPLATE_CATEGORIES = [
  'Umum / Korporat',
  'K3 & Keselamatan',
  'Pelatihan Teknis',
  'Kompetensi & Sertifikasi',
  'Kepemimpinan',
];

let extState = {
  items: [],
  kpi: { total_sertifikat: 0, total_peserta: 0, total_instansi: 0, total_aktif: 0 },
  filterOptions: { judul: [], instansi: [] },
  templateOptions: [],
  templateCategories: [...DEFAULT_TEMPLATE_CATEGORIES],
  gallerySearch: '',
  galleryCategory: 'ALL',
  pickerTarget: 'single',
  pickerSearch: '',
  pickerCategory: 'ALL',
  page: 1,
  perPage: 15,
  totalPages: 1,
  total: 0,
  parsedBulkRows: [],
  bulkFilename: '',
};

const templateThumbCache = new Map();

function clearTemplateThumbCache() {
  for (const url of templateThumbCache.values()) {
    try { URL.revokeObjectURL(url); } catch (_) {}
  }
  templateThumbCache.clear();
}

async function getTemplateThumbObjectUrl(idTemplate) {
  const key = String(idTemplate || 0);
  if (templateThumbCache.has(key)) {
    return templateThumbCache.get(key);
  }
  const reqUrl = Number(idTemplate) > 0
    ? `/api/sertifikat-eksternal/template-desain/${Number(idTemplate)}/preview-image?t=${Date.now()}`
    : `/api/sertifikat-eksternal/template-desain/0/preview-image?t=${Date.now()}`;
  const blob = await api.blob(reqUrl);
  const objUrl = URL.createObjectURL(blob);
  templateThumbCache.set(key, objUrl);
  return objUrl;
}

let previewBlobUrl = null;

let currentGenMenu = 'penerbitan';

function getUserGeminiStorageKey() {
  const userObj = state?.currentUser || {};
  const uid = userObj.nid || userObj.id_user || userObj.email || 'default_user';
  return `pln_tdc_gemini_api_key_${uid}`;
}

function getPersonalGeminiApiKey() {
  try {
    const inputEl = byId('extUserGeminiApiKey');
    if (inputEl && inputEl.value && inputEl.value.trim()) {
      return inputEl.value.trim();
    }
    const keyName = getUserGeminiStorageKey();
    const fromSession = (sessionStorage.getItem(keyName) || '').trim();
    if (fromSession) return fromSession;
    const legacy = (localStorage.getItem(keyName) || '').trim();
    if (legacy) {
      sessionStorage.setItem(keyName, legacy);
      localStorage.removeItem(keyName);
      return legacy;
    }
    return '';
  } catch (_) {
    return '';
  }
}

function syncGeminiApiKeyUi() {
  try {
    const keyName = getUserGeminiStorageKey();
    let saved = (sessionStorage.getItem(keyName) || '').trim();
    if (!saved) {
      const legacy = (localStorage.getItem(keyName) || '').trim();
      if (legacy) {
        sessionStorage.setItem(keyName, legacy);
        localStorage.removeItem(keyName);
        saved = legacy;
      }
    }
    const inputEl = byId('extUserGeminiApiKey');
    if (inputEl && document.activeElement !== inputEl) {
      inputEl.value = saved;
    }
    const badgeEl = byId('extGeminiKeyBadge');
    if (badgeEl) {
      badgeEl.style.background = '';
      badgeEl.style.color = '';
      if (saved) {
        const masked = saved.length > 10 ? `${saved.slice(0, 6)}...${saved.slice(-4)}` : 'Tersimpan';
        badgeEl.className = 'tpl-pill tpl-pill-lg tpl-pill-active';
        badgeEl.innerHTML = `${ICON.check}<span>Key Aktif (${esc(masked)})</span>`;
      } else {
        badgeEl.className = 'tpl-pill tpl-pill-lg tpl-pill-neutral';
        badgeEl.textContent = 'Belum Diisi';
      }
    }
    const dotEl = byId('tabAiKeyDot');
    if (dotEl) {
      dotEl.style.background = saved ? '#22c55e' : 'var(--text-muted, #94a3b8)';
      dotEl.title = saved ? 'API Key Gemini AI Aktif' : 'API Key belum diisi';
    }
  } catch (_) {}
}

function saveExtGeminiKey() {
  const inputEl = byId('extUserGeminiApiKey');
  const val = (inputEl?.value || '').trim();
  if (!val) {
    toast.err('Masukkan Gemini API Key pribadi Anda terlebih dahulu (dimulai dengan AIza...).', 'API Key Kosong');
    inputEl?.focus();
    return;
  }
  try {
    const keyName = getUserGeminiStorageKey();
    sessionStorage.setItem(keyName, val);
    localStorage.removeItem(keyName);
    syncGeminiApiKeyUi();
    toast.ok('Gemini API Key pribadi Anda berhasil disimpan di sesi browser khusus untuk akun Anda!', 'API Key Tersimpan');
  } catch (e) {
    toast.err('Gagal menyimpan API Key di penyimpanan sesi browser.', 'Error');
  }
}

function clearExtGeminiKey() {
  try {
    const keyName = getUserGeminiStorageKey();
    sessionStorage.removeItem(keyName);
    localStorage.removeItem(keyName);
    const inputEl = byId('extUserGeminiApiKey');
    if (inputEl) inputEl.value = '';
    const statusBox = byId('geminiTestStatus');
    if (statusBox) {
      statusBox.className = 'gemini-status-box';
      statusBox.style.display = 'none';
      statusBox.textContent = '';
    }
    syncGeminiApiKeyUi();
    toast.info('Gemini API Key pribadi dihapus. Deteksi tata letak akan memakai server .env fallback (jika ada) atau analisis piksel lokal.', 'API Key Dihapus');
  } catch (_) {}
}

async function testGeminiApiKey() {
  const btn = byId('btnTestGeminiKey');
  const statusBox = byId('geminiTestStatus');
  const keyVal = getPersonalGeminiApiKey();

  if (btn) {
    btn.disabled = true;
    btn.innerHTML = '<span class="il-spinner" style="width:13px;height:13px;"></span><span>Menguji...</span>';
  }
  if (statusBox) {
    statusBox.className = 'gemini-status-box';
    statusBox.style.display = 'flex';
    statusBox.innerHTML = `${ICON.clock}<span>Menghubungi Google Gemini API (gemini-flash-lite-latest)...</span>`;
  }

  try {
    const res = await api.post('/api/sertifikat-eksternal/test-gemini-key', { gemini_api_key: keyVal });
    if (statusBox) {
      if (res.ok) {
        statusBox.className = 'gemini-status-box is-ok';
        const srcLabel = res.source === 'user_input' ? 'Browser LocalStorage' : 'Server .env';
        statusBox.innerHTML = `${ICON.checkCircle}<span><b>Terhubung!</b> Model: <code>${esc(res.model_version || res.model)}</code> · Sumber: <b>${esc(srcLabel)}</b> (${esc(res.key_masked || '***')}) · Token uji: ${Number(res.total_tokens || 0)}</span>`;
        toast.ok(res.message || 'API Key Gemini aktif!', 'Koneksi AI Berhasil');
      } else {
        statusBox.className = 'gemini-status-box is-err';
        statusBox.innerHTML = `${ICON.xCircle}<span>${esc(res.message || 'Gagal menguji API Key Gemini.')}</span>`;
        toast.err(res.message || 'Koneksi Gemini gagal.', 'Test API Key Gagal');
      }
    }
  } catch (e) {
    if (statusBox) {
      statusBox.className = 'gemini-status-box is-err';
      statusBox.innerHTML = `${ICON.xCircle}<span>${esc(e.message || 'Gagal menguji API Key Gemini.')}</span>`;
    }
    toast.err(e.message, 'Test API Key Gagal');
  } finally {
    if (btn) {
      btn.disabled = false;
      btn.innerHTML = `${ICON.bolt}<span>Test API Key</span>`;
    }
  }
}

function toggleExtGeminiKeyVis() {
  const inputEl = byId('extUserGeminiApiKey');
  if (!inputEl) return;
  inputEl.type = inputEl.type === 'password' ? 'text' : 'password';
  const toggleBtn = byId('btnToggleGeminiKeyVis');
  if (toggleBtn) {
    toggleBtn.innerHTML = inputEl.type === 'text' ? ICON.eyeOff : ICON.eye;
  }
}

function switchGenMenu(target) {
  const menu = (typeof target === 'string') ? target : (target?.dataset?.menu || 'penerbitan');
  currentGenMenu = menu;
  const tabPenerbitan = byId('tabGenMenuPenerbitan');
  const tabTemplate = byId('tabGenMenuTemplate');
  const tabAiKey = byId('tabGenMenuAiKey');
  if (tabPenerbitan) tabPenerbitan.classList.toggle('active', menu === 'penerbitan');
  if (tabTemplate) tabTemplate.classList.toggle('active', menu === 'template');
  if (tabAiKey) tabAiKey.classList.toggle('active', menu === 'aikey');

  const subGen = byId('subviewExtGenerate');
  const subTemplate = byId('subviewExtTemplate');
  const subAiKey = byId('subviewExtAiKey');
  if (subGen) subGen.hidden = menu !== 'penerbitan';
  if (subTemplate) subTemplate.hidden = menu !== 'template';
  if (subAiKey) subAiKey.hidden = menu !== 'aikey';

  syncGeminiApiKeyUi();
  if (menu === 'penerbitan') {
    initGenerateFormDefaults();
    loadTemplateOptions();
  } else if (menu === 'template') {
    loadTemplateDesainInfo();
    loadTemplateOptions();
  }
}

function gotoGenerateSertifikat() {
  activateView('generateSertifikat');
  switchGenMenu('penerbitan');
}

function openExtDataSubMenu() {
  closeModal();
  activateView('sertifikatEksternal');
}

function switchExtSubMenu(target) {
  const menu = (typeof target === 'string') ? target : (target?.dataset?.menu || 'data');
  if (menu === 'data') {
    activateView('sertifikatEksternal');
  } else {
    activateView('generateSertifikat');
    switchGenMenu(menu === 'template' ? 'template' : 'penerbitan');
  }
}

function switchGenTab(el) {
  const tab = el.dataset.tab || 'single';
  $$('.gen-tab-btn').forEach((b) => b.classList.toggle('active', b.dataset.tab === tab));
  const pSingle = byId('panelGenSingle');
  const pBulk = byId('panelGenBulk');
  if (pSingle) pSingle.hidden = tab !== 'single';
  if (pBulk) pBulk.hidden = tab !== 'bulk';
}

function autoGenNomor() {
  const tglInput = byId('genSingleTglTerbit');
  const d = tglInput && tglInput.value ? new Date(tglInput.value) : todayWib();
  const romanMonths = ['', 'I', 'II', 'III', 'IV', 'V', 'VI', 'VII', 'VIII', 'IX', 'X', 'XI', 'XII'];
  const mRoman = romanMonths[d.getMonth() + 1] || 'I';
  const rnd = Math.floor(100 + Math.random() * 900);
  const generated = `${rnd}/TDC/PLN-NPS/${mRoman}/${d.getFullYear()}`;
  const numInput = byId('genSingleNomor');
  if (numInput) numInput.value = generated;
  toast.info(`Nomor sertifikat terisi: ${generated}`, 'Auto-Generate Nomor');
}

async function submitSingleGenerate() {
  await handleSingleGenerate();
}

async function previewSingleLive() {
  await handlePreviewLive();
}

function resetSingleForm() {
  initGenerateFormDefaults(true);
  toast.info('Formulir berhasil direset.', 'Reset');
}

async function downloadCsvTemplate() {
  const bulkKat = byId('genBulkKategori')?.value || 'EKSTERNAL';
  if (bulkKat === 'INTERNAL_PELATIHAN') {
    const csvSample = [
      '\uFEFFnid,nama_peserta,judul_pelatihan,penyelenggara,tgl_pelaksanaan,tgl_terbit,kota_terbit,predikat,nomor_sertifikat',
      `12345678,Contoh Pegawai PLN NPS,Boiler Operations Optimization,PT PLN Nusantara Power Services (TDC),4–7 Mei 2026,${toIsoDate(todayWib())},Surabaya,Lulus Kompeten,`,
    ].join('\n');
    const blob = new Blob([csvSample], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = 'template_pelatihan_internal_pln_tdc.csv';
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 10000);
    toast.ok('Template CSV Pelatihan Internal (dengan kolom NID) berhasil diunduh.', 'Unduh Template');
    return;
  }

  try {
    const res = await api.get('/api/sertifikat-eksternal/template-csv', { raw: true });
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = 'template_peserta_eksternal_pln_tdc.csv';
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 10000);
    toast.ok('Template CSV berhasil diunduh.', 'Unduh Template');
  } catch (e) {
    toast.err(e.message, 'Gagal Unduh Template');
  }
}

async function onBulkFileChange(el) {
  const file = el.files && el.files[0];
  if (!file) return;
  await parseUploadedBulkFile(file);
}

async function submitBulkGenerate() {
  await handleBulkGenerate();
}

function filterExtCertificates() {
  extState.page = 1;
  loadExternalCertificates();
}

function resetExtFilter() {
  const s = byId('extSearch'); if (s) s.value = '';
  const j = byId('extJudulFilter'); if (j) j.value = '';
  const i = byId('extInstansiFilter'); if (i) i.value = '';
  const st = byId('extStatusFilter'); if (st) st.value = '';
  const y = byId('extYearFilter'); if (y) y.value = '';
  extState.page = 1;
  loadExternalCertificates();
}

async function previewExtPdf(el) {
  const id = el.dataset.id;
  const cat = el.dataset.cat || 'EKSTERNAL';
  if (!id) return;
  await showCertificatePdfModal(id, cat);
}

async function downloadExtPdf(el) {
  const id = el.dataset.id;
  const cat = el.dataset.cat || 'EKSTERNAL';
  if (!id) return;
  await downloadCertificatePdf(id, cat);
}

let revokeTargetId = null;

function revokeExtCert(el) {
  const id = el.dataset.id;
  const nama = el.dataset.nama || 'peserta';
  if (!id) return;
  revokeTargetId = id;
  openModal(`
    <div style="display:grid;gap:12px;">
      <p style="margin:0;line-height:1.5;">Anda akan mencabut (<i>revoke</i>) sertifikat milik <b>${esc(nama)}</b>. Halaman verifikasi QR publik akan menampilkan peringatan resmi bahwa sertifikat telah dicabut dan unduhan PDF akan diblokir.</p>
      <label style="display:block;">
        <span style="display:block;font-weight:600;font-size:0.85rem;margin-bottom:6px;">Alasan Pencabutan (Audit Log &amp; Verifikasi)</span>
        <input type="text" id="revokeReasonInput" value="Dicabut oleh administrator TDC" placeholder="Contoh: Kesalahan penulisan nama / pembatalan kelulusan" style="width:100%;">
      </label>
      <div class="modal-actions" style="justify-content:flex-end;gap:8px;">
        <button type="button" class="btn btn-outline" data-action="closeModal">Batal</button>
        <button type="button" class="btn btn-danger" id="btnConfirmRevoke" data-action="submitRevokeExtCert">Ya, Cabut Sertifikat</button>
      </div>
    </div>
  `, { label: 'Cabut Sertifikat' });
}

async function submitRevokeExtCert() {
  if (!revokeTargetId) return;
  const reason = (byId('revokeReasonInput')?.value || 'Dicabut oleh administrator TDC').trim();
  await withBusy(byId('btnConfirmRevoke'), async () => {
    try {
      const res = await api.post(`/api/sertifikat-eksternal/${revokeTargetId}/revoke`, { reason });
      toast.ok(res.message || 'Sertifikat dicabut.', 'Pencabutan Berhasil');
      closeModal();
      loadExternalCertificates();
    } catch (e) {
      toast.err(e.message, 'Gagal Mencabut');
    }
  });
}

async function restoreExtCert(el) {
  const id = el.dataset.id;
  const nama = el.dataset.nama || 'peserta';
  if (!id) return;
  const ok = await confirmDialog({
    title: 'Pulihkan Keaslian Sertifikat',
    message: `Pulihkan status aktif sertifikat milik <b>${esc(nama)}</b>? Halaman verifikasi QR akan kembali berstatus terverifikasi.`,
    confirmLabel: 'Ya, Pulihkan',
  });
  if (!ok) return;
  try {
    const res = await api.post(`/api/sertifikat-eksternal/${id}/restore`, {});
    toast.ok(res.message || 'Sertifikat dipulihkan.', 'Status Dipulihkan');
    loadExternalCertificates();
  } catch (e) {
    toast.err(e.message, 'Gagal Memulihkan');
  }
}

async function triggerQrBackfill() {
  try {
    toast.info('Menyinkronkan token QR dan URL verifikasi produksi pada seluruh sertifikat...', 'Sync QR');
    const res = await api.post('/api/sertifikat-eksternal/backfill-qr', {});
    toast.ok(res.message || 'Sinkronisasi QR selesai.', 'Sync QR Berhasil');
    loadExternalCertificates();
    await syncData({ silent: true });
  } catch (e) {
    toast.err(e.message, 'Gagal Sync QR');
  }
}

async function deleteExtCert(el) {
  const id = el.dataset.id;
  const nama = el.dataset.nama || 'peserta';
  if (!id) return;
  const ok = await confirmDialog({
    title: 'Hapus Sertifikat Eksternal',
    message: `Apakah Anda yakin ingin menghapus sertifikat untuk <b>${esc(nama)}</b>? Data dokumen PDF yang tersimpan akan dihapus secara permanen.`,
    confirmLabel: 'Ya, Hapus',
    danger: true,
  });
  if (!ok) return;

  try {
    await api.del(`/api/sertifikat-eksternal/${id}`);
    toast.ok(`Sertifikat ${nama} berhasil dihapus.`, 'Berhasil Hapus');
    loadExternalCertificates();
  } catch (e) {
    toast.err(e.message, 'Gagal Menghapus');
  }
}

async function exportExtExcel() {
  try {
    const q = (byId('extSearch')?.value || '').trim();
    const judul = byId('extJudulFilter')?.value || '';
    const instansi = byId('extInstansiFilter')?.value || '';
    const status = byId('extStatusFilter')?.value || '';
    const tahun = byId('extYearFilter')?.value || '';

    const params = new URLSearchParams();
    if (q) params.set('q', q);
    if (judul) params.set('judul', judul);
    if (instansi) params.set('instansi', instansi);
    if (status) params.set('status', status);
    if (tahun) params.set('tahun', tahun);

    toast.info('Menyiapkan berkas Excel rekap sertifikat...', 'Export Excel');
    const res = await api.get(`/api/sertifikat-eksternal/export-excel?${params.toString()}`, { raw: true });
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = 'rekap_sertifikat_eksternal_pln_tdc.xlsx';
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 10000);
    toast.ok('Berkas Excel berhasil diunduh.', 'Export Selesai');
  } catch (e) {
    toast.err(e.message, 'Gagal Export Excel');
  }
}

function gotoExtPage(el) {
  const page = Number(el.dataset.page) || 1;
  extState.page = page;
  loadExternalCertificates();
  const wrap = byId('view-sertifikatEksternal');
  if (wrap) wrap.scrollIntoView({ block: 'start', behavior: 'smooth' });
}

export function initSertifikatEksternal() {
  window.switchExtSubMenu = switchExtSubMenu;
  registerView('sertifikatEksternal', () => {
    loadExternalCertificates();
  });
  registerView('generateSertifikat', () => {
    syncGeminiApiKeyUi();
    populatePegawaiDatalist();
    onGenSingleKategoriChange();
    switchGenMenu(currentGenMenu || 'penerbitan');
    loadTemplateOptions();
  });

  const singleTplSel = byId('genSingleTemplateId');
  if (singleTplSel) {
    singleTplSel.addEventListener('change', updateSingleTemplateMeta);
  }
  const bulkTplSel = byId('bulkDefaultTemplateId');
  if (bulkTplSel) {
    bulkTplSel.addEventListener('change', updateBulkTemplateMeta);
  }
  const gallerySearchInp = byId('tplGallerySearch');
  if (gallerySearchInp) {
    let gallerySearchTimer = null;
    gallerySearchInp.addEventListener('input', () => {
      if (gallerySearchTimer) clearTimeout(gallerySearchTimer);
      gallerySearchTimer = setTimeout(() => {
        extState.gallerySearch = gallerySearchInp.value || '';
        renderTemplateGalleryGrid();
      }, 250);
    });
  }

  registerActions({
    switchGenMenu,
    gotoGenerateSertifikat,
    switchExtSubMenu,
    openExtDataSubMenu,
    onGenSingleKategoriChange,
    onPickInternalPegawai,
    gotoPelatihanFromCert,
    openEditExtModal,
    submitEditExtCert,
    switchGenTab,
    autoGenNomor,
    submitSingleGenerate,
    previewSingleLive,
    resetSingleForm,
    downloadCsvTemplate,
    onBulkFileChange,
    submitBulkGenerate,
    filterExtCertificates,
    resetExtFilter,
    previewExtPdf,
    downloadExtPdf,
    revokeExtCert,
    submitRevokeExtCert,
    restoreExtCert,
    triggerQrBackfill,
    deleteExtCert,
    exportExtExcel,
    gotoExtPage,
    pickTemplateFile,
    clearPickedTemplate,
    pickSampleFile,
    clearPickedSample,
    onTplUploadCategoryChange,
    submitUploadTemplate,
    resetTemplateToDefault,
    deleteActiveTemplate,
    zoomActiveTemplate,
    refreshTemplateGallery,
    setTemplateGalleryCategory,
    openEditTemplateMetaModal,
    onEditTplMetaCategoryChange,
    submitEditTemplateMeta,
    openTemplateCatalogPicker,
    setTemplatePickerCategory,
    selectTemplateFromCatalogPicker,
    zoomSpecificTemplate,
    activateSpecificTemplate,
    deleteSpecificTemplate,
    openLayoutAdjusterModal,
    openActiveLayoutAdjuster,
    saveTemplateLayout,
    resetLayoutToBaseline,
    refreshAdjusterPreview,
    saveExtGeminiKey,
    testGeminiApiKey,
    clearExtGeminiKey,
    toggleExtGeminiKeyVis,
    openVerifyPage,
  });
}

function gotoPelatihanFromCert() {
  closeModal();
  activateView('pelatihan');
}

function populatePegawaiDatalist() {
  const dl = byId('genPegawaiDatalist');
  if (!dl) return;
  const rows = (state.pegawai || []).filter((p) => !p.deleted);
  dl.innerHTML = rows
    .map((p) => `<option value="${esc(p.nid)}">${esc(p.nama)}${p.unit ? ` — ${esc(p.unit)}` : ''}</option>`)
    .join('');
}

function findMatchedPegawai(query) {
  const q = String(query || '').trim().toLowerCase();
  if (!q) return null;
  const list = (state.pegawai || []).filter((p) => !p.deleted);
  return (
    list.find((p) => String(p.nid || '').trim().toLowerCase() === q) ||
    list.find((p) => String(p.nama || '').trim().toLowerCase() === q) ||
    null
  );
}

function onGenSingleKategoriChange() {
  const kat = byId('genSingleKategori')?.value || 'EKSTERNAL';
  const isInternal = kat === 'INTERNAL_PELATIHAN';
  populatePegawaiDatalist();

  const picker = byId('genSingleInternalPickerBox');
  if (picker) picker.hidden = !isInternal;

  const hint = byId('genSingleKategoriHint');
  if (hint) {
    hint.textContent = isInternal
      ? 'Mode Internal: Wajib memilih NID/Nama Pegawai PLN NPS. Sertifikat otomatis masuk ke Data Pelatihan (Non-Expired) + PDF + QR.'
      : 'Eksternal masuk ke Arsip Sertifikat Eksternal. Internal langsung masuk ke Data Pelatihan Pegawai (Non-Expired).';
  }

  const instInput = byId('genSingleInstansi');
  if (isInternal && instInput && (!instInput.value || instInput.value === 'Eksternal')) {
    instInput.value = 'PT PLN Nusantara Power Services';
  }
}

function onPickInternalPegawai(el) {
  const val = (el?.value || '').trim();
  const matched = findMatchedPegawai(val);
  if (!matched) return;
  if (byId('genSingleNid')) byId('genSingleNid').value = matched.nid || '';
  if (byId('genSingleNama')) byId('genSingleNama').value = matched.nama || '';
  if (byId('genSingleInstansi')) {
    byId('genSingleInstansi').value = matched.unit
      ? `PT PLN Nusantara Power Services (${matched.unit})`
      : 'PT PLN Nusantara Power Services';
  }
  if (byId('genSingleEmail') && matched.email) byId('genSingleEmail').value = matched.email;
}

function openVerifyPage(el) {
  const token = el?.dataset?.token;
  if (!token) {
    toast.err('Token verifikasi tidak ditemukan pada sertifikat ini.', 'Peringatan');
    return;
  }
  window.open(apiUrl(`/verify/cert/${encodeURIComponent(token)}`), '_blank', 'noopener,noreferrer');
}

let editTargetCertId = null;

async function openEditExtModal(el) {
  const id = Number(el.dataset.id);
  if (!id) return;

  const item = extState.items.find((x) => x.id_sertifikat_eksternal === id);
  if (!item) {
    toast.err('Data sertifikat tidak ditemukan.', 'Error');
    return;
  }

  editTargetCertId = id;

  if (!extState.templateOptions || extState.templateOptions.length === 0) {
    try {
      const res = await api.get('/api/sertifikat-eksternal/template-desain/list');
      extState.templateOptions = res.data || [];
    } catch (_) {}
  }

  openModal(`
    <div class="edit-ext-modal cert-edit-form">
      <div class="preview-head" style="margin-bottom:16px;">
        <div>
          <span class="eyebrow">Koreksi & Edit Sertifikat Eksternal</span>
          <h3 style="margin:4px 0 0 0;">Edit Data: ${esc(item.nama_peserta)}</h3>
          <span class="muted" style="font-size:0.85rem;">Perubahan data atau nama atasan akan langsung meng-generate ulang dokumen PDF resmi.</span>
        </div>
      </div>

      <div style="display:grid;grid-template-columns:repeat(auto-fit, minmax(240px, 1fr));gap:14px;margin-bottom:14px;">
        <div>
          <label for="editExtNama" style="display:block;margin-bottom:5px;font-weight:600;font-size:0.85rem;">Nama Lengkap Peserta <span style="color:var(--c-danger,#dc2626);">*</span></label>
          <input type="text" id="editExtNama" value="${esc(item.nama_peserta)}" style="width:100%;" autocomplete="off">
        </div>
        <div>
          <label for="editExtNid" style="display:block;margin-bottom:5px;font-weight:600;font-size:0.85rem;">NID Peserta (Opsional)</label>
          <input type="text" id="editExtNid" value="${esc(item.nid || '')}" placeholder="NID Pegawai (opsional)" style="width:100%;" autocomplete="off">
        </div>
        <div>
          <label for="editExtInstansi" style="display:block;margin-bottom:5px;font-weight:600;font-size:0.85rem;">Instansi / Perusahaan Asal <span style="color:var(--c-danger,#dc2626);">*</span></label>
          <input type="text" id="editExtInstansi" value="${esc(item.instansi)}" style="width:100%;" autocomplete="off">
        </div>
      </div>

      <div style="margin-bottom:14px;">
        <label for="editExtJudul" style="display:block;margin-bottom:5px;font-weight:600;font-size:0.85rem;">Judul Program Pelatihan <span style="color:var(--c-danger,#dc2626);">*</span></label>
        <input type="text" id="editExtJudul" value="${esc(item.judul_pelatihan)}" style="width:100%;" autocomplete="off">
      </div>

      <div style="display:grid;grid-template-columns:repeat(auto-fit, minmax(220px, 1fr));gap:14px;margin-bottom:14px;">
        <div>
          <label for="editExtNomor" style="display:block;margin-bottom:5px;font-weight:600;font-size:0.85rem;">Nomor Sertifikat</label>
          <input type="text" id="editExtNomor" value="${esc(item.nomor_sertifikat)}" style="width:100%;" autocomplete="off">
        </div>
        <div>
          <label for="editExtPelaksanaan" style="display:block;margin-bottom:5px;font-weight:600;font-size:0.85rem;">Rentang Waktu Pelaksanaan</label>
          <input type="text" id="editExtPelaksanaan" value="${esc(item.tgl_pelaksanaan || '')}" placeholder="Contoh: 4–7 Mei 2026" style="width:100%;" autocomplete="off">
        </div>
        <div>
          <label for="editExtTglTerbit" style="display:block;margin-bottom:5px;font-weight:600;font-size:0.85rem;">Tanggal Terbit</label>
          <input type="date" id="editExtTglTerbit" value="${esc(item.tgl_terbit || '')}" style="width:100%;">
        </div>
        <div>
          <label for="editExtKota" style="display:block;margin-bottom:5px;font-weight:600;font-size:0.85rem;">Kota Penerbitan</label>
          <input type="text" id="editExtKota" value="${esc(item.kota_terbit || 'Surabaya')}" style="width:100%;" autocomplete="off">
        </div>
      </div>

      <div style="display:grid;grid-template-columns:repeat(auto-fit, minmax(220px, 1fr));gap:14px;margin-bottom:16px;">
        <div>
          <label for="editExtMasa" style="display:block;margin-bottom:5px;font-weight:600;font-size:0.85rem;">Masa Berlaku</label>
          <select id="editExtMasa" style="width:100%;">
            <option value="0" ${item.masa_berlaku_tahun === 0 ? 'selected' : ''}>Berlaku Selamanya</option>
            <option value="1" ${item.masa_berlaku_tahun === 1 ? 'selected' : ''}>1 Tahun</option>
            <option value="2" ${item.masa_berlaku_tahun === 2 ? 'selected' : ''}>2 Tahun</option>
            <option value="3" ${item.masa_berlaku_tahun === 3 ? 'selected' : ''}>3 Tahun</option>
            <option value="5" ${item.masa_berlaku_tahun === 5 ? 'selected' : ''}>5 Tahun</option>
          </select>
        </div>
        <div>
          <label for="editExtPredikat" style="display:block;margin-bottom:5px;font-weight:600;font-size:0.85rem;">Predikat Kelulusan</label>
          <select id="editExtPredikat" style="width:100%;">
            <option value="Lulus Kompeten" ${item.predikat === 'Lulus Kompeten' ? 'selected' : ''}>Lulus Kompeten</option>
            <option value="Sangat Baik (Distinction)" ${item.predikat === 'Sangat Baik (Distinction)' ? 'selected' : ''}>Sangat Baik (Distinction)</option>
            <option value="Dengan Pujian (Honors)" ${item.predikat === 'Dengan Pujian (Honors)' ? 'selected' : ''}>Dengan Pujian (Honors)</option>
            <option value="Peserta Pelatihan" ${item.predikat === 'Peserta Pelatihan' ? 'selected' : ''}>Peserta Pelatihan</option>
          </select>
        </div>
        <div>
          <label for="editExtEmail" style="display:block;margin-bottom:5px;font-weight:600;font-size:0.85rem;">Email Peserta</label>
          <input type="email" id="editExtEmail" value="${esc(item.email || '')}" placeholder="peserta@instansi.co.id" style="width:100%;" autocomplete="off">
        </div>
        <div>
          <label for="editExtTelp" style="display:block;margin-bottom:5px;font-weight:600;font-size:0.85rem;">No. Telepon / HP</label>
          <input type="tel" id="editExtTelp" value="${esc(item.no_telepon || '')}" placeholder="08xxxxxxxxxx" style="width:100%;" autocomplete="off">
        </div>
      </div>

      <!-- KOTAK EDIT ATASAN / PENANDATANGAN -->
      <div class="cert-panel-box" style="padding:14px;">
        <h4 class="cert-panel-title" style="margin:0 0 10px 0;font-size:0.9rem;">
          ${ICON.edit}<span>Edit Penandatangan Sertifikat (Atasan)</span>
        </h4>
        <div style="display:grid;grid-template-columns:repeat(auto-fit, minmax(260px, 1fr));gap:12px;">
          <div>
            <label for="editExtSignerNama" style="display:block;margin-bottom:4px;font-weight:600;font-size:0.8rem;">Nama Atasan Penandatangan <span style="color:var(--c-danger,#dc2626);">*</span></label>
            <input type="text" id="editExtSignerNama" value="${esc(item.nama_penandatangan || 'WILLY SISKA')}" style="width:100%;" autocomplete="off">
          </div>
          <div>
            <label for="editExtSignerJabatan" style="display:block;margin-bottom:4px;font-weight:600;font-size:0.8rem;">Jabatan Penandatangan <span style="color:var(--c-danger,#dc2626);">*</span></label>
            <input type="text" id="editExtSignerJabatan" value="${esc(item.jabatan_penandatangan || 'Director Human Capital')}" style="width:100%;" autocomplete="off">
          </div>
        </div>
      </div>

      <!-- PILIHAN TEMPLATE DESAIN SERTIFIKAT -->
      <div class="cert-panel-box" style="padding:14px;margin-bottom:20px;">
        <h4 class="cert-panel-title" style="margin:0 0 10px 0;font-size:0.9rem;">
          ${ICON.image}<span>Pilihan Desain Latar Template Sertifikat</span>
        </h4>
        <div>
          <label for="editExtTemplateId" style="display:block;margin-bottom:4px;font-weight:600;font-size:0.8rem;">Pilih Template Desain</label>
          <select id="editExtTemplateId" style="width:100%;">
            <option value="">Gunakan Template Aktif / Default Sistem</option>
            ${(extState.templateOptions || []).map(t => {
              const isSel = (item.id_template !== null && item.id_template !== undefined && String(item.id_template) === String(t.id_template)) || ((item.id_template === null || item.id_template === undefined) && t.is_active);
              const val = (t.id_template !== null && t.id_template !== undefined) ? String(t.id_template) : '';
              return `<option value="${val}" ${isSel ? 'selected' : ''}>${esc(t.nama_template)} ${t.is_active ? '(Aktif)' : ''} ${t.is_custom ? '[Kustom]' : '[Standar Bawaan]'}</option>`;
            }).join('')}
          </select>
          <div class="muted" style="font-size:0.75rem;margin-top:4px;">Memilih template akan me-render ulang dokumen PDF sertifikat peserta menggunakan desain latar yang dipilih.</div>
        </div>
      </div>

      <div class="modal-actions" style="justify-content:flex-end;gap:10px;">
        <button type="button" class="btn btn-outline" data-action="closeModal">Batal</button>
        <button type="button" class="btn btn-primary inline-svg-gap" id="btnSaveEditExtCert" data-action="submitEditExtCert">
          ${ICON.save}<span>Simpan Perubahan &amp; Regenerate PDF</span>
        </button>
      </div>
    </div>
  `, {
    wide: true,
    label: `Edit Sertifikat: ${item.nama_peserta}`
  });
}

async function submitEditExtCert() {
  if (!editTargetCertId) return;

  const nama = (byId('editExtNama')?.value || '').trim();
  const nid = (byId('editExtNid')?.value || '').trim();
  const instansi = (byId('editExtInstansi')?.value || '').trim();
  const judul = (byId('editExtJudul')?.value || '').trim();
  const nomor = (byId('editExtNomor')?.value || '').trim();
  const pelaksanaan = (byId('editExtPelaksanaan')?.value || '').trim();
  const tglTerbit = byId('editExtTglTerbit')?.value || '';
  const kota = (byId('editExtKota')?.value || 'Surabaya').trim();
  const masa = parseInt(byId('editExtMasa')?.value || '0', 10);
  const predikat = (byId('editExtPredikat')?.value || 'Lulus Kompeten').trim();
  const email = (byId('editExtEmail')?.value || '').trim();
  const telp = (byId('editExtTelp')?.value || '').trim();
  const signerNama = (byId('editExtSignerNama')?.value || 'WILLY SISKA').trim();
  const signerJabatan = (byId('editExtSignerJabatan')?.value || 'Director Human Capital').trim();
  const tplIdVal = byId('editExtTemplateId')?.value;
  const idTemplate = (tplIdVal !== undefined && tplIdVal !== '') ? parseInt(tplIdVal, 10) : null;

  if (!nama) {
    toast.err('Nama lengkap peserta wajib diisi.', 'Form Belum Lengkap');
    byId('editExtNama')?.focus();
    return;
  }
  if (!instansi) {
    toast.err('Instansi / Perusahaan wajib diisi.', 'Form Belum Lengkap');
    byId('editExtInstansi')?.focus();
    return;
  }
  if (!judul) {
    toast.err('Judul pelatihan wajib diisi.', 'Form Belum Lengkap');
    byId('editExtJudul')?.focus();
    return;
  }
  if (!signerNama) {
    toast.err('Nama atasan penandatangan wajib diisi.', 'Form Belum Lengkap');
    byId('editExtSignerNama')?.focus();
    return;
  }

  const payload = {
    nomor_sertifikat: nomor,
    nama_peserta: nama,
    nid: nid,
    instansi: instansi,
    email: email,
    no_telepon: telp,
    judul_pelatihan: judul,
    tgl_pelaksanaan: pelaksanaan,
    tgl_terbit: tglTerbit,
    kota_terbit: kota,
    masa_berlaku_tahun: masa,
    predikat: predikat,
    nama_penandatangan: signerNama,
    jabatan_penandatangan: signerJabatan,
    id_template: idTemplate,
  };

  const btn = byId('btnSaveEditExtCert');
  if (btn) btn.disabled = true;

  try {
    toast.info('Menyimpan perubahan dan meng-generate ulang PDF...', 'Menyimpan');
    await api.put(`/api/sertifikat-eksternal/${editTargetCertId}`, payload);
    toast.ok('Sertifikat berhasil diperbarui!', 'Koreksi Berhasil');
    closeModal();
    loadExternalCertificates();
  } catch (e) {
    toast.err(e.message, 'Gagal Menyimpan Perubahan');
  } finally {
    if (btn) btn.disabled = false;
  }
}

function initGenerateFormDefaults(force = false) {
  const d = todayWib();
  const todayStr = toIsoDate(d);

  const tglInput = byId('genSingleTglTerbit');
  if (tglInput && (!tglInput.value || force)) tglInput.value = todayStr;

  const kotaInput = byId('genSingleKota');
  if (kotaInput && (!kotaInput.value || force)) kotaInput.value = 'Surabaya';

  const masaInput = byId('genSingleMasa');
  if (masaInput && force) masaInput.value = '0';

  const predikatInput = byId('genSinglePredikat');
  if (predikatInput && force) predikatInput.value = 'Lulus Kompeten';

  const signerNamaInput = byId('genSingleSignerNama');
  if (signerNamaInput && (!signerNamaInput.value || force)) signerNamaInput.value = 'WILLY SISKA';

  const signerJabatanInput = byId('genSingleSignerJabatan');
  if (signerJabatanInput && (!signerJabatanInput.value || force)) signerJabatanInput.value = 'Director Human Capital';

  if (force) {
    const fields = ['genSingleNama', 'genSingleNid', 'genSingleInstansi', 'genSingleEmail', 'genSingleTelp', 'genSingleJudul', 'genSinglePelaksanaan', 'genSingleNomor'];
    fields.forEach((id) => { const el = byId(id); if (el) el.value = ''; });
  }
}

async function handleSingleGenerate() {
  const kategori = byId('genSingleKategori')?.value || 'EKSTERNAL';
  const isInternal = kategori === 'INTERNAL_PELATIHAN';
  let nama = (byId('genSingleNama')?.value || '').trim();
  let nid = (byId('genSingleNid')?.value || '').trim();
  let instansi = (byId('genSingleInstansi')?.value || '').trim();
  const judul = (byId('genSingleJudul')?.value || '').trim();
  const tglTerbit = byId('genSingleTglTerbit')?.value || toIsoDate(todayWib());
  const tglPelaksanaan = (byId('genSinglePelaksanaan')?.value || '').trim();
  const kota = (byId('genSingleKota')?.value || 'Surabaya').trim();
  const nomor = (byId('genSingleNomor')?.value || '').trim();
  const masa = parseInt(byId('genSingleMasa')?.value || '0', 10);
  const predikat = (byId('genSinglePredikat')?.value || 'Lulus Kompeten').trim();
  const email = (byId('genSingleEmail')?.value || '').trim();
  const telp = (byId('genSingleTelp')?.value || '').trim();
  const signerNama = (byId('genSingleSignerNama')?.value || 'WILLY SISKA').trim();
  const signerJabatan = (byId('genSingleSignerJabatan')?.value || 'Director Human Capital').trim();
  const tplIdVal = byId('genSingleTemplateId')?.value;
  const idTemplate = (tplIdVal !== undefined && tplIdVal !== null && tplIdVal !== '') ? parseInt(tplIdVal, 10) : null;

  let matchedPeg = null;
  if (isInternal) {
    matchedPeg = findMatchedPegawai(nid || byId('genSinglePegawaiSearch')?.value || nama);
    if (!nid && !matchedPeg) {
      toast.err('Pilih pegawai PLN NPS atau isi NID pegawai yang terdaftar.', 'Pegawai Wajib Dipilih');
      byId('genSinglePegawaiSearch')?.focus();
      return;
    }
    if (matchedPeg) {
      if (!nid) nid = matchedPeg.nid || '';
      if (!nama) nama = matchedPeg.nama || '';
      if (!instansi) instansi = 'PT PLN Nusantara Power Services (TDC)';
    }
  }

  if (!nama) {
    toast.err('Nama lengkap peserta wajib diisi.', 'Form Belum Lengkap');
    byId('genSingleNama')?.focus();
    return;
  }
  if (!instansi) {
    toast.err('Instansi / Perusahaan asal peserta wajib diisi.', 'Form Belum Lengkap');
    byId('genSingleInstansi')?.focus();
    return;
  }
  if (!judul) {
    toast.err('Judul program pelatihan wajib diisi.', 'Form Belum Lengkap');
    byId('genSingleJudul')?.focus();
    return;
  }

  const btn = byId('btnSubmitSingleGen');
  if (btn) btn.disabled = true;

  try {
    toast.info('Sedang me-render desain sertifikat & menyimpan ke sistem...', 'Memproses');
    if (isInternal) {
      const internalPayload = {
        id_pegawai: matchedPeg?.id_pegawai || undefined,
        nid: nid,
        judul_pelatihan: judul,
        penyelenggara: instansi || 'PT PLN Nusantara Power Services (TDC)',
        tgl_pelaksanaan: tglPelaksanaan,
        tgl_terbit: tglTerbit,
        kota_terbit: kota,
        nomor_sertifikat: nomor,
        masa_berlaku_tahun: masa,
        predikat: predikat,
        nama_penandatangan: signerNama,
        jabatan_penandatangan: signerJabatan,
        id_template: idTemplate,
        base_url: window.location.origin,
      };
      const res = await api.post('/api/sertifikat-eksternal/generate-pelatihan', internalPayload);
      const created = res.data || {};
      await syncData({ silent: true });

      toast.ok(`Sertifikat pelatihan internal untuk ${created.nama_lengkap || nama} berhasil diterbitkan!`, 'Berhasil Diterbitkan');

      openModal(`
        <div class="empty-state" style="padding:10px 0;">
          <div class="cert-success-hero-icon">${svgIcon('award', 28)}</div>
          <h3>Sertifikat Pelatihan Internal Berhasil Diterbitkan!</h3>
          <p class="muted">Nomor Registrasi: <b>${esc(created.nomor_sertifikat || '-')}</b> · Tercatat di <b>Data Pelatihan (Non-Expired)</b></p>
          <div class="detail-grid detail-2 cert-summary-grid">
            <div><span>Nama Pegawai</span><b>${esc(created.nama_lengkap || nama)}</b></div>
            <div><span>NID Pegawai</span>${esc(created.nid || nid)}</div>
            <div><span>Penyelenggara</span><b>${esc(created.penyelenggara || instansi)}</b></div>
            <div><span>Judul Pelatihan</span>${esc(created.judul_pelatihan || judul)}</div>
            <div><span>Status</span>Berlaku Selamanya (Non-Expired)</div>
          </div>
          <div class="modal-actions" style="justify-content:center;gap:10px;flex-wrap:wrap;">
            <button type="button" class="btn btn-outline" data-action="closeModal">Tutup</button>
            <button type="button" class="btn btn-outline inline-svg-gap" data-action="previewExtPdf" data-id="${esc(created.id_pelatihan)}" data-cat="INTERNAL_PELATIHAN">${ICON.eye}<span>Pratinjau PDF</span></button>
            <button type="button" class="btn btn-primary inline-svg-gap" data-action="downloadExtPdf" data-id="${esc(created.id_pelatihan)}" data-cat="INTERNAL_PELATIHAN">${ICON.download}<span>Unduh PDF</span></button>
            ${created.qr_token ? `<button type="button" class="btn btn-outline inline-svg-gap" data-action="openVerifyPage" data-token="${esc(created.qr_token)}">${ICON.qr}<span>Buka Verifikasi QR</span></button>` : ''}
            <button type="button" class="btn btn-outline" data-action="gotoPelatihanFromCert">Buka Data Pelatihan →</button>
          </div>
        </div>
      `, { label: 'Sertifikat Pelatihan Internal' });
    } else {
      const payload = {
        nama_peserta: nama,
        nid: nid,
        instansi: instansi,
        judul_pelatihan: judul,
        tgl_terbit: tglTerbit,
        tgl_pelaksanaan: tglPelaksanaan,
        kota_terbit: kota,
        nomor_sertifikat: nomor,
        masa_berlaku_tahun: masa,
        predikat: predikat,
        email: email,
        no_telepon: telp,
        nama_penandatangan: signerNama,
        jabatan_penandatangan: signerJabatan,
        id_template: idTemplate,
        base_url: window.location.origin,
      };
      const res = await api.post('/api/sertifikat-eksternal/generate', payload);
      const created = res.data;

      toast.ok(`Sertifikat untuk ${created.nama_peserta} berhasil digenerate!`, 'Berhasil Diterbitkan');

      openModal(`
        <div class="empty-state" style="padding:10px 0;">
          <div class="cert-success-hero-icon">${svgIcon('award', 28)}</div>
          <h3>Sertifikat Berhasil Diterbitkan!</h3>
          <p class="muted">Nomor Registrasi: <b>${esc(created.nomor_sertifikat)}</b></p>
          <div class="detail-grid detail-2 cert-summary-grid">
            <div><span>Nama Peserta</span><b>${esc(created.nama_peserta)}</b></div>
            <div><span>NID Peserta</span>${esc(created.nid || '- (Non-NID)')}</div>
            <div><span>Instansi / Asal</span><b>${esc(created.instansi)}</b></div>
            <div><span>Judul Pelatihan</span>${esc(created.judul_pelatihan)}</div>
            <div><span>Masa Berlaku</span>${created.masa_berlaku_tahun > 0 ? created.masa_berlaku_tahun + ' Tahun' : 'Berlaku Selamanya'}</div>
          </div>
          <div class="modal-actions" style="justify-content:center;gap:10px;flex-wrap:wrap;">
            <button type="button" class="btn btn-outline" data-action="closeModal">Tutup</button>
            <button type="button" class="btn btn-outline inline-svg-gap" data-action="previewExtPdf" data-id="${esc(created.id_sertifikat_eksternal)}">${ICON.eye}<span>Pratinjau PDF</span></button>
            <button type="button" class="btn btn-primary inline-svg-gap" data-action="downloadExtPdf" data-id="${esc(created.id_sertifikat_eksternal)}">${ICON.download}<span>Unduh PDF</span></button>
            ${created.qr_token ? `<button type="button" class="btn btn-outline inline-svg-gap" data-action="openVerifyPage" data-token="${esc(created.qr_token)}">${ICON.qr}<span>Buka Verifikasi QR</span></button>` : ''}
            <button type="button" class="btn btn-outline" data-action="openExtDataSubMenu">Buka Data Sertifikat →</button>
          </div>
        </div>
      `, { label: 'Sertifikat Diterbitkan' });
    }

    initGenerateFormDefaults(true);
    const pegSearchEl = byId('genSinglePegawaiSearch');
    if (pegSearchEl) pegSearchEl.value = '';
  } catch (e) {
    toast.err(e.message, 'Gagal Generate');
  } finally {
    if (btn) btn.disabled = false;
  }
}

async function handlePreviewLive() {
  const nama = (byId('genSingleNama')?.value || 'NAMA PESERTA CONTOH').trim();
  const nid = (byId('genSingleNid')?.value || '').trim();
  const instansi = (byId('genSingleInstansi')?.value || 'PT MITRA INDUSTRI INDONESIA').trim();
  const judul = (byId('genSingleJudul')?.value || 'ULTRA-SUPERCRITICAL (USC)BOILER SIMULATOR TRAINING').trim();
  const tglTerbit = byId('genSingleTglTerbit')?.value || toIsoDate(todayWib());
  const tglPelaksanaan = (byId('genSinglePelaksanaan')?.value || '4–7 Mei 2026').trim();
  const kota = (byId('genSingleKota')?.value || 'Surabaya').trim();
  const nomor = (byId('genSingleNomor')?.value || '273/TDC/PLN-NPS/V/2026').trim();
  const masa = parseInt(byId('genSingleMasa')?.value || '0', 10);
  const signerNama = (byId('genSingleSignerNama')?.value || 'WILLY SISKA').trim();
  const signerJabatan = (byId('genSingleSignerJabatan')?.value || 'Director Human Capital').trim();
  const tplIdVal = byId('genSingleTemplateId')?.value;
  const idTemplate = (tplIdVal !== undefined && tplIdVal !== null && tplIdVal !== '') ? parseInt(tplIdVal, 10) : null;

  const payload = {
    nama_peserta: nama,
    nid: nid,
    instansi: instansi,
    judul_pelatihan: judul,
    tgl_terbit: tglTerbit,
    tgl_pelaksanaan: tglPelaksanaan,
    kota_terbit: kota,
    nomor_sertifikat: nomor,
    masa_berlaku_tahun: masa,
    nama_penandatangan: signerNama,
    jabatan_penandatangan: signerJabatan,
    id_template: idTemplate,
  };

  if (previewBlobUrl) {
    URL.revokeObjectURL(previewBlobUrl);
    previewBlobUrl = null;
  }

  openModal(`
    <div class="preview-head">
      <div>
        <span class="eyebrow">Pratinjau Desain Sertifikat (Live Sample)</span>
        <h3>${esc(judul)}</h3>
      </div>
    </div>
    <div class="pdf-frame-wrap" style="height:70vh;min-height:480px;">
      <div class="il-spinner" style="margin:40px auto;"></div>
    </div>
  `, {
    wide: true,
    label: 'Pratinjau Sertifikat',
    onClose: () => {
      if (previewBlobUrl) {
        URL.revokeObjectURL(previewBlobUrl);
        previewBlobUrl = null;
      }
    }
  });

  try {
    const res = await api.post('/api/sertifikat-eksternal/preview-sample', payload, { raw: true });
    const blob = await res.blob();
    previewBlobUrl = URL.createObjectURL(blob);
    const wrap = document.querySelector('#modalBody .pdf-frame-wrap');
    if (wrap) {
      wrap.innerHTML = `<iframe title="Pratinjau Sertifikat" src="${previewBlobUrl}#toolbar=1&navpanes=0" style="width:100%;height:100%;border:none;"></iframe>`;
    }
  } catch (e) {
    const wrap = document.querySelector('#modalBody .pdf-frame-wrap');
    if (wrap) wrap.innerHTML = `<div class="empty-state">${esc(e.message)}</div>`;
  }
}

async function parseUploadedBulkFile(file) {
  const infoEl = byId('bulkFileInfo');
  if (infoEl) {
    infoEl.hidden = false;
    infoEl.className = 'file-info';
    infoEl.innerHTML = `<div class="il-spinner" style="display:inline-block;width:16px;height:16px;vertical-align:middle;margin-right:6px;"></div> Membaca berkas ${esc(file.name)}...`;
  }

  const formData = new FormData();
  formData.append('file', file);

  try {
    const res = await api.upload('/api/sertifikat-eksternal/parse-csv', formData);
    extState.parsedBulkRows = res.rows || [];
    extState.bulkFilename = file.name;

    if (infoEl) {
      infoEl.className = 'file-info success';
      infoEl.innerHTML = `<span class="inline-svg-gap">${ICON.checkCircle}<span>Berkas <b>${esc(file.name)}</b> berhasil dimuat (<b>${extState.parsedBulkRows.length} peserta</b> siap digenerate).</span></span>`;
    }
    renderBulkPreviewBox();
    toast.ok(`${extState.parsedBulkRows.length} data peserta berhasil dibaca.`, 'Berkas Terbaca');
  } catch (e) {
    if (infoEl) {
      infoEl.className = 'file-info error';
      infoEl.textContent = e.message || 'Gagal membaca berkas.';
    }
    toast.err(e.message, 'Gagal Baca File');
  }
}

function renderBulkPreviewBox() {
  const box = byId('bulkPreviewBox');
  if (!box) return;

  const rows = extState.parsedBulkRows;
  if (!rows || rows.length === 0) {
    box.hidden = true;
    return;
  }

  box.hidden = false;
  const countEl = byId('bulkPreviewCount');
  if (countEl) countEl.textContent = `${rows.length} Data Peserta Ditemukan`;

  const tbl = byId('bulkPreviewTable');
  if (tbl) {
    tbl.innerHTML = `
      <thead>
        <tr>
          <th>No</th>
          <th>Nama Peserta</th>
          <th>Instansi / Perusahaan</th>
          <th>Judul Pelatihan</th>
          <th>Pelaksanaan</th>
          <th>Tgl Terbit</th>
          <th>Masa Berlaku</th>
        </tr>
      </thead>
      <tbody>
        ${rows.slice(0, 50).map((r, i) => `
          <tr>
            <td>${i + 1}</td>
            <td><b>${esc(r.nama_peserta)}</b></td>
            <td>${esc(r.instansi || '-')}</td>
            <td>${esc(r.judul_pelatihan || '(Mengikuti Default)')}</td>
            <td>${esc(r.tgl_pelaksanaan || '-')}</td>
            <td>${esc(r.tgl_terbit || '(Default)')}</td>
            <td>${r.masa_berlaku_tahun > 0 ? r.masa_berlaku_tahun + ' Tahun' : 'Selamanya'}</td>
          </tr>
        `).join('')}
      </tbody>
    `;
  }
}

async function handleBulkGenerate() {
  const rows = extState.parsedBulkRows;
  if (!rows || rows.length === 0) {
    toast.err('Pilih dan unggah berkas CSV/Excel peserta terlebih dahulu.', 'Data Kosong');
    return;
  }

  const bulkTplVal = byId('bulkDefaultTemplateId')?.value;
  const bulkIdTpl = (bulkTplVal !== undefined && bulkTplVal !== '') ? parseInt(bulkTplVal, 10) : null;

  const defaultMeta = {
    judul_pelatihan: (byId('bulkDefaultJudul')?.value || '').trim(),
    tgl_pelaksanaan: (byId('bulkDefaultPelaksanaan')?.value || '').trim(),
    tgl_terbit: byId('bulkDefaultTglTerbit')?.value || toIsoDate(todayWib()),
    instansi: (byId('bulkDefaultInstansi')?.value || 'Eksternal').trim(),
    masa_berlaku_tahun: parseInt(byId('bulkDefaultMasa')?.value || '0', 10),
    kota_terbit: 'Surabaya',
    nama_penandatangan: (byId('bulkDefaultSignerNama')?.value || 'WILLY SISKA').trim() || 'WILLY SISKA',
    jabatan_penandatangan: (byId('bulkDefaultSignerJabatan')?.value || 'Director Human Capital').trim() || 'Director Human Capital',
    id_template: bulkIdTpl,
    base_url: window.location.origin,
  };

  const bulkKategori = byId('genBulkKategori')?.value || 'EKSTERNAL';
  const isInternalBulk = bulkKategori === 'INTERNAL_PELATIHAN';
  const btn = byId('btnSubmitBulkGen');
  if (btn) btn.disabled = true;

  try {
    toast.info(`Sedang memproses & meng-generate ${rows.length} sertifikat PDF (${isInternalBulk ? 'Pelatihan Internal' : 'Eksternal'})...`, 'Generate Massal');
    const endpoint = isInternalBulk
      ? '/api/sertifikat-eksternal/bulk-generate-pelatihan'
      : '/api/sertifikat-eksternal/bulk-generate';
    const res = await api.post(endpoint, {
      rows: rows,
      default_meta: defaultMeta,
    });
    if (isInternalBulk) {
      await syncData({ silent: true });
    }

    const result = res.result;
    toast.ok(`Selesai! Berhasil membuat ${result.total_berhasil} sertifikat (${result.total_gagal} gagal).`, 'Generate Selesai');

    openModal(`
      <div class="empty-state" style="padding:10px 0;">
        <div class="cert-success-hero-icon">${svgIcon('checkCircle', 28)}</div>
        <h3>Generate Massal Selesai!</h3>
        <p class="muted">Telah selesai memproses berkas <b>${esc(extState.bulkFilename)}</b></p>
        <div class="detail-grid detail-3 cert-summary-grid">
          <div><span>Total Diproses</span><b>${result.total_diproses}</b></div>
          <div><span>Berhasil Terbit</span><b class="text-accent-ok">${result.total_berhasil}</b></div>
          <div><span>Gagal / Lewat</span><b class="text-accent-danger">${result.total_gagal}</b></div>
        </div>
        ${result.errors && result.errors.length ? `
          <div class="callout danger" style="max-height:120px;overflow-y:auto;text-align:left;font-size:0.85rem;">
            ${result.errors.map(err => `<div>• ${esc(err)}</div>`).join('')}
          </div>
        ` : ''}
        <div class="modal-actions" style="justify-content:center;gap:10px;margin-top:16px;">
          <button type="button" class="btn btn-outline" data-action="closeModal">Tutup</button>
          ${isInternalBulk
            ? '<button type="button" class="btn btn-primary" data-action="gotoPelatihanFromCert">Buka Data Pelatihan →</button>'
            : '<button type="button" class="btn btn-primary" data-action="openExtDataSubMenu">Buka Data Sertifikat Eksternal →</button>'}
        </div>
      </div>
    `, { label: 'Hasil Generate Massal' });

    extState.parsedBulkRows = [];
    const bBox = byId('bulkPreviewBox'); if (bBox) bBox.hidden = true;
    const fInput = byId('bulkCertFileInput'); if (fInput) fInput.value = '';
    const fInfo = byId('bulkFileInfo'); if (fInfo) fInfo.hidden = true;
  } catch (e) {
    toast.err(e.message, 'Gagal Generate Massal');
  } finally {
    if (btn) btn.disabled = false;
  }
}

export async function loadExternalCertificates() {
  const q = (byId('extSearch')?.value || '').trim();
  const judul = byId('extJudulFilter')?.value || '';
  const instansi = byId('extInstansiFilter')?.value || '';
  const status = byId('extStatusFilter')?.value || '';
  const tahun = byId('extYearFilter')?.value || '';

  const params = new URLSearchParams({
    page: String(extState.page || 1),
    per_page: String(extState.perPage || 15),
  });
  if (q) params.set('q', q);
  if (judul) params.set('judul', judul);
  if (instansi) params.set('instansi', instansi);
  if (status) params.set('status', status);
  if (tahun) params.set('tahun', tahun);

  try {
    const res = await api.get(`/api/sertifikat-eksternal?${params.toString()}`);
    extState.items = res.items || [];
    extState.total = res.total || 0;
    extState.totalPages = res.total_pages || 1;
    extState.kpi = res.kpi || extState.kpi;
    extState.filterOptions = res.filter_options || extState.filterOptions;

    renderExtKpi();
    updateExtFilterDropdowns();
    renderExtTable();
    renderExtPager();
  } catch (e) {
    toast.err(e.message, 'Gagal Memuat Data');
  }
}

function renderExtKpi() {
  const k = extState.kpi;
  const el = byId('extKpiGrid');
  if (!el) return;

  el.innerHTML = [
    ['Total Sertifikat Diterbitkan', k.total_sertifikat, 'var(--c-primary,#005792)'],
    ['Peserta Eksternal', k.total_peserta, 'var(--c-info,#0284c7)'],
    ['Mitra / Perusahaan', k.total_instansi, 'var(--c-warning,#d97706)'],
    ['Sertifikat Aktif / Berlaku', k.total_aktif, 'var(--c-success,#16a34a)'],
  ].map(([label, num, col]) => `
    <div class="kpi">
      <div class="label">${esc(label)}</div>
      <div class="num" style="color:${col};">${num}</div>
    </div>
  `).join('');
}

function updateExtFilterDropdowns() {
  const opt = extState.filterOptions;

  const jSel = byId('extJudulFilter');
  if (jSel && opt.judul) {
    const prev = jSel.value;
    jSel.innerHTML = `<option value="">Semua Judul Pelatihan</option>${opt.judul.map(j => `<option value="${esc(j)}">${esc(j)}</option>`).join('')}`;
    if (opt.judul.includes(prev)) jSel.value = prev;
  }

  const iSel = byId('extInstansiFilter');
  if (iSel && opt.instansi) {
    const prevI = iSel.value;
    iSel.innerHTML = `<option value="">Semua Instansi / Perusahaan</option>${opt.instansi.map(ins => `<option value="${esc(ins)}">${esc(ins)}</option>`).join('')}`;
    if (opt.instansi.includes(prevI)) iSel.value = prevI;
  }
}

function renderExtTable() {
  const tbl = byId('extCertTable');
  if (!tbl) return;

  const items = extState.items;
  if (!items || items.length === 0) {
    tbl.innerHTML = `<tbody>${emptyRow(8, 'Belum ada data sertifikat eksternal yang cocok.')}</tbody>`;
    return;
  }

  const startNum = ((extState.page - 1) * extState.perPage);
  const canEdit = canManage();

  tbl.innerHTML = `
    <thead>
      <tr>
        <th style="width:40px;">No</th>
        <th>No. Sertifikat</th>
        <th>Nama Peserta</th>
        <th>Instansi / Perusahaan</th>
        <th>Judul Pelatihan</th>
        <th>Pelaksanaan / Terbit</th>
        <th>Masa Berlaku</th>
        <th style="text-align:center;width:120px;">Aksi</th>
      </tr>
    </thead>
    <tbody>
      ${items.map((item, idx) => {
        let badgeClass = 'status active';
        let badgeText = 'Aktif';
        if (item.is_revoked) {
          badgeClass = 'status expired';
          badgeText = 'DICABUT';
        } else if (item.status_masa_berlaku === 'ALWAYS_ACTIVE') {
          badgeClass = 'status always-active';
          badgeText = 'Selamanya';
        } else if (item.status_masa_berlaku === 'EXPIRED') {
          badgeClass = 'status expired';
          badgeText = 'Expired';
        }

        const revokeBtnHtml = item.is_revoked
          ? `<button type="button" class="icon-btn renew manage-only" title="Pulihkan Status Sertifikat" aria-label="Pulihkan" data-action="restoreExtCert" data-id="${esc(item.id_sertifikat_eksternal)}" data-nama="${esc(item.nama_peserta)}" ${canEdit ? '' : 'hidden'}>${ICON.restore}</button>`
          : `<button type="button" class="icon-btn danger manage-only" title="Cabut (Revoke) Sertifikat" aria-label="Cabut" data-action="revokeExtCert" data-id="${esc(item.id_sertifikat_eksternal)}" data-nama="${esc(item.nama_peserta)}" ${canEdit ? '' : 'hidden'}>${ICON.slash}</button>`;

        return `
          <tr>
            <td>${startNum + idx + 1}</td>
            <td>
              <b><code class="wrap">${esc(item.nomor_sertifikat)}</code></b>
            </td>
            <td>
              <div style="font-weight:600;color:var(--text-main);">${esc(item.nama_peserta)}</div>
              ${item.email ? `<small class="muted">${esc(item.email)}</small>` : ''}
            </td>
            <td>
              <div>${esc(item.instansi)}</div>
              ${item.predikat ? `<small class="badge-subtle">${esc(item.predikat)}</small>` : ''}
              <div class="muted" style="font-size:0.75rem;margin-top:2px;">Atasan: <b>${esc(item.nama_penandatangan || 'WILLY SISKA')}</b></div>
              ${item.id_template ? `<div class="badge-subtle" style="font-size:0.7rem;margin-top:2px;display:inline-block;">Template #${item.id_template}</div>` : ''}
            </td>
            <td>
              <div style="font-weight:500;">${esc(item.judul_pelatihan)}</div>
            </td>
            <td class="nowrap">
              <div>${item.tgl_pelaksanaan ? esc(item.tgl_pelaksanaan) : '-'}</div>
              <small class="muted">Terbit: ${fmtDate(item.tgl_terbit)}</small>
            </td>
            <td>
              <span class="${badgeClass}" ${item.is_revoked && item.revoked_reason ? `title="Alasan: ${esc(item.revoked_reason)}"` : ''}>${badgeText}</span>
              ${item.masa_berlaku_tahun > 0 ? `<div class="muted" style="font-size:0.75rem;margin-top:2px;">${item.masa_berlaku_tahun} Thn</div>` : ''}
            </td>
            <td class="nowrap row-actions" style="text-align:center;">
              <button type="button" class="icon-btn edit manage-only" title="Edit Data & Atasan" aria-label="Edit Data" data-action="openEditExtModal" data-id="${esc(item.id_sertifikat_eksternal)}" ${canEdit ? '' : 'hidden'}>
                ${ICON.edit}
              </button>
              <button type="button" class="icon-btn text-accent-info" title="Buka Halaman Verifikasi QR Resmi" aria-label="Verifikasi QR" data-action="openVerifyPage" data-token="${esc(item.qr_token || '')}">
                ${ICON.qr}
              </button>
              <button type="button" class="icon-btn pdf" title="Pratinjau PDF" aria-label="Pratinjau PDF" data-action="previewExtPdf" data-id="${esc(item.id_sertifikat_eksternal)}">
                ${ICON.pdf}
              </button>
              <button type="button" class="icon-btn" title="Unduh PDF" aria-label="Unduh PDF" data-action="downloadExtPdf" data-id="${esc(item.id_sertifikat_eksternal)}">
                ${ICON.download}
              </button>
              ${revokeBtnHtml}
              <button type="button" class="icon-btn danger" title="Hapus Sertifikat" aria-label="Hapus" data-action="deleteExtCert" data-id="${esc(item.id_sertifikat_eksternal)}" data-nama="${esc(item.nama_peserta)}" ${canEdit ? '' : 'hidden'}>
                ${ICON.trash}
              </button>
            </td>
          </tr>
        `;
      }).join('')}
    </tbody>
  `;
}

function renderExtPager() {
  const pagerEl = byId('extCertPager');
  if (!pagerEl) return;

  const total = extState.total;
  const page = extState.page;
  const totalPages = extState.totalPages;

  if (total === 0 || totalPages <= 1) {
    pagerEl.innerHTML = '';
    return;
  }

  pagerEl.innerHTML = `
    <div class="pager" style="display:flex;align-items:center;justify-content:space-between;padding:12px 16px;">
      <div class="pager-info muted">Halaman <b>${page}</b> dari <b>${totalPages}</b> (Total ${total} sertifikat)</div>
      <div class="pager-btns" style="display:flex;gap:6px;">
        <button type="button" class="btn btn-outline btn-sm" data-action="gotoExtPage" data-page="${page - 1}" ${page <= 1 ? 'disabled' : ''}>← Sebelumnya</button>
        <button type="button" class="btn btn-outline btn-sm" data-action="gotoExtPage" data-page="${page + 1}" ${page >= totalPages ? 'disabled' : ''}>Berikutnya →</button>
      </div>
    </div>
  `;
}

async function showCertificatePdfModal(id, category = 'EKSTERNAL') {
  if (previewBlobUrl) {
    URL.revokeObjectURL(previewBlobUrl);
    previewBlobUrl = null;
  }

  const isInternal = category === 'INTERNAL_PELATIHAN';
  const pdfUrl = isInternal
    ? `/api/pelatihan/${id}/download-pdf?inline=1`
    : `/api/sertifikat-eksternal/${id}/preview-pdf`;

  openModal(`
    <div class="preview-head">
      <div>
        <span class="eyebrow">${isInternal ? 'Pratinjau Sertifikat Pelatihan Internal' : 'Pratinjau Sertifikat Pelatihan Eksternal'}</span>
        <h3>Dokumen Resmi PT PLN Nusantara Power Services</h3>
      </div>
      <div class="modal-actions-inline">
        <button type="button" class="btn btn-primary inline-svg-gap" data-action="downloadExtPdf" data-id="${esc(id)}" data-cat="${esc(category)}">${ICON.download}<span>Unduh PDF</span></button>
      </div>
    </div>
    <div class="pdf-frame-wrap" style="height:72vh;min-height:500px;">
      <div class="il-spinner" style="margin:40px auto;"></div>
    </div>
  `, {
    wide: true,
    label: 'Pratinjau PDF Sertifikat',
    onClose: () => {
      if (previewBlobUrl) {
        URL.revokeObjectURL(previewBlobUrl);
        previewBlobUrl = null;
      }
    }
  });

  try {
    const res = await api.get(pdfUrl, { raw: true });
    const blob = await res.blob();
    previewBlobUrl = URL.createObjectURL(blob);
    const wrap = document.querySelector('#modalBody .pdf-frame-wrap');
    if (wrap) {
      wrap.innerHTML = `<iframe title="Pratinjau Sertifikat" src="${previewBlobUrl}#toolbar=1&navpanes=0" style="width:100%;height:100%;border:none;"></iframe>`;
    }
  } catch (e) {
    const wrap = document.querySelector('#modalBody .pdf-frame-wrap');
    if (wrap) wrap.innerHTML = `<div class="empty-state">${esc(e.message)}</div>`;
  }
}

async function downloadCertificatePdf(id, category = 'EKSTERNAL') {
  try {
    toast.info('Mengunduh berkas PDF sertifikat...', 'Unduh PDF');
    const urlPath = category === 'INTERNAL_PELATIHAN'
      ? `/api/pelatihan/${id}/download-pdf`
      : `/api/sertifikat-eksternal/${id}/download-pdf`;
    const res = await api.get(urlPath, { raw: true });
    const blob = await res.blob();
    const name = filenameFromDisposition(res.headers.get('content-disposition'), `Sertifikat_${id}.pdf`);
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = name;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 10000);
    toast.ok('Berkas sertifikat berhasil diunduh.', 'Unduh Selesai');
  } catch (e) {
    toast.err(e.message, 'Gagal Mengunduh PDF');
  }
}

// ==============================================================================
// MANAJEMEN TEMPLATE DESAIN SERTIFIKAT EKSTERNAL
// ==============================================================================

let pickedTemplateFile = null;
let activeTemplateData = null;
let galleryBlobUrls = [];
let activeTemplateBlobUrl = null;

function installTemplateDropzone() {
  const dz = byId('tplDropZone');
  if (dz && !dz.dataset.ready) {
    dz.dataset.ready = '1';
    ['dragover', 'dragleave', 'drop'].forEach((ev) => dz.addEventListener(ev, (e) => {
      e.preventDefault();
      dz.classList.toggle('drag', ev === 'dragover');
      if (ev === 'drop' && e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files.length) {
        handlePickedTemplateFile(e.dataTransfer.files[0]);
      }
    }));
  }

  const sdz = byId('tplSampleDropZone');
  if (sdz && !sdz.dataset.ready) {
    sdz.dataset.ready = '1';
    ['dragover', 'dragleave', 'drop'].forEach((ev) => sdz.addEventListener(ev, (e) => {
      e.preventDefault();
      sdz.classList.toggle('drag', ev === 'dragover');
      if (ev === 'drop' && e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files.length) {
        handlePickedSampleFile(e.dataTransfer.files[0]);
      }
    }));
  }
}

async function loadTemplateDesainInfo() {
  installTemplateDropzone();
  try {
    const res = await api.get('/api/sertifikat-eksternal/template-desain');
    const data = res.data;
    activeTemplateData = data;

    const badge = byId('tplStatusBadge');
    if (badge) {
      badge.style.background = '';
      badge.style.color = '';
      if (data.is_custom) {
        badge.textContent = 'Template Kustom Aktif';
        badge.className = 'tpl-pill tpl-pill-lg tpl-pill-info';
      } else {
        badge.textContent = 'Standar Bawaan Korporat';
        badge.className = 'tpl-pill tpl-pill-lg tpl-pill-neutral';
      }
    }

    // Ambil gambar biner secara terautentikasi dan buat object URL lokal untuk rendering mulus
    try {
      if (activeTemplateBlobUrl) {
        URL.revokeObjectURL(activeTemplateBlobUrl);
        activeTemplateBlobUrl = null;
      }
      const imgRes = await api.get(`/api/sertifikat-eksternal/template-desain/preview-image?t=${Date.now()}`, { raw: true });
      const imgBlob = await imgRes.blob();
      activeTemplateBlobUrl = URL.createObjectURL(imgBlob);

      const tplImg = byId('tplActivePreviewImg');
      if (tplImg) {
        tplImg.src = activeTemplateBlobUrl;
        tplImg.style.display = 'block';
      }
      const fb = byId('tplImgFallback');
      if (fb) fb.style.display = 'none';
    } catch (imgErr) {
      const tplImg = byId('tplActivePreviewImg');
      if (tplImg) {
        tplImg.removeAttribute('src');
        tplImg.style.display = 'none';
      }
      const fb = byId('tplImgFallback');
      if (fb) fb.style.display = 'block';
    }

    if (byId('tplNamaVal')) byId('tplNamaVal').textContent = data.nama_template || '-';
    if (byId('tplFilenameVal')) byId('tplFilenameVal').textContent = data.file_name || '-';
    if (byId('tplDimenSizeVal')) byId('tplDimenSizeVal').textContent = `${data.lebar_px || 2400} × ${data.tinggi_px || 1697} px (${data.ukuran_formatted || '-'})`;
    if (byId('tplUploaderVal')) byId('tplUploaderVal').textContent = data.uploaded_by_name || '-';
    if (byId('tplUpdatedVal')) {
      byId('tplUpdatedVal').textContent = data.updated_at
        ? new Date(data.updated_at).toLocaleDateString('id-ID', { day: 'numeric', month: 'long', year: 'numeric', hour: '2-digit', minute: '2-digit' })
        : 'Standar Bawaan Sistem';
    }
    if (byId('tplCatatanVal')) byId('tplCatatanVal').textContent = data.catatan || 'Tidak ada catatan tambahan.';

    const btnReset = byId('btnResetTemplate');
    if (btnReset) {
      btnReset.style.display = data.is_custom ? 'inline-flex' : 'none';
    }
    const btnDelAct = byId('btnDeleteActiveTemplate');
    if (btnDelAct) {
      btnDelAct.style.display = data.is_custom ? 'inline-flex' : 'none';
    }
  } catch (err) {
    toast.err(err.message, 'Gagal Memuat Info Template');
  }
}

function handlePickedTemplateFile(file) {
  if (!file) return;

  const validTypes = ['image/png', 'image/jpeg', 'image/jpg', 'image/webp', 'application/pdf'];
  const isPdf = file.type === 'application/pdf' || /\.pdf$/i.test(file.name);
  if (!validTypes.includes(file.type.toLowerCase()) && !/\.(png|jpe?g|webp|pdf)$/i.test(file.name)) {
    toast.err('Harap pilih berkas template bertipe PDF atau gambar PNG, JPG, JPEG, WebP.', 'Format Tidak Valid');
    const el = byId('tplFileInput');
    if (el) el.value = '';
    return;
  }

  pickedTemplateFile = file;
  const promptBox = byId('tplDropPrompt');
  const previewBox = byId('tplPickedPreview');
  const thumbImg = byId('tplPickedThumb');
  const nameEl = byId('tplPickedName');
  const metaEl = byId('tplPickedMeta');
  const btnSubmit = byId('btnUploadTemplateSubmit');
  const btnCancel = byId('btnCancelPickTpl');
  const inputNama = byId('tplInputNama');

  if (promptBox) promptBox.style.display = 'none';
  if (previewBox) previewBox.style.display = 'block';

  if (isPdf) {
    if (thumbImg) {
      thumbImg.src = 'data:image/svg+xml;utf8,<svg xmlns="http://www.w3.org/2000/svg" width="160" height="110" viewBox="0 0 160 110"><rect width="160" height="110" rx="8" fill="%23334155" fill-opacity="0.14" stroke="%2364748b" stroke-width="1.5"/><path d="M68 24h24l12 12v40H56V24h12z" fill="%23dc2626"/><text x="80" y="60" font-family="sans-serif" font-size="12" font-weight="bold" fill="%23ffffff" text-anchor="middle">PDF</text><text x="80" y="95" font-family="sans-serif" font-size="10" font-weight="600" fill="%2364748b" text-anchor="middle">Dokumen Desain PDF</text></svg>';
    }
  } else {
    const reader = new FileReader();
    reader.onload = (evt) => {
      if (thumbImg) thumbImg.src = evt.target.result;
    };
    reader.readAsDataURL(file);
  }

  if (nameEl) nameEl.innerHTML = `${isPdf ? ICON.pdf : ICON.image}<span>${esc(file.name)}</span>`;
  if (metaEl) metaEl.textContent = `${(file.size / 1024).toFixed(1)} KB ${isPdf ? '· Dokumen Desain PDF (A4 Landscape)' : '· Berkas Gambar Desain'}`;

  if (inputNama && !inputNama.value.trim()) {
    inputNama.value = `Desain Template ${file.name.replace(/\.[^/.]+$/, '').replace(/_/g, ' ')}`;
  }

  if (btnSubmit) btnSubmit.disabled = false;
  if (btnCancel) btnCancel.style.display = 'inline-flex';
}

let pickedSampleFile = null;

function pickSampleFile(el) {
  const file = el.files?.[0];
  if (file) handlePickedSampleFile(file);
}

function handlePickedSampleFile(file) {
  pickedSampleFile = file;
  const promptBox = byId('tplSamplePrompt');
  const infoBox = byId('tplSamplePickedInfo');
  const nameEl = byId('tplSamplePickedName');
  const metaEl = byId('tplSamplePickedMeta');
  const btnClear = byId('btnClearSampleFile');

  const isPdf = file.type === 'application/pdf' || /\.pdf$/i.test(file.name);
  if (promptBox) promptBox.style.display = 'none';
  if (infoBox) infoBox.style.display = 'block';
  if (nameEl) nameEl.innerHTML = `${isPdf ? ICON.pdf : ICON.image}<span>${esc(file.name)}</span>`;
  if (metaEl) metaEl.textContent = `Ukuran: ${(file.size / 1024).toFixed(1)} KB ${isPdf ? '(Dokumen PDF Sampel Teks)' : '(Gambar Sampel Teks)'} · Sistem akan mempelajari tata letak penulisan`;
  if (btnClear) btnClear.style.display = 'inline-block';
}

function clearPickedSample() {
  pickedSampleFile = null;
  const fileInput = byId('tplSampleFileInput');
  if (fileInput) fileInput.value = '';
  const promptBox = byId('tplSamplePrompt');
  const infoBox = byId('tplSamplePickedInfo');
  const btnClear = byId('btnClearSampleFile');

  if (promptBox) promptBox.style.display = 'block';
  if (infoBox) infoBox.style.display = 'none';
  if (btnClear) btnClear.style.display = 'none';
}

function pickTemplateFile(el) {
  const file = el.files?.[0];
  if (file) handlePickedTemplateFile(file);
}

function clearPickedTemplate() {
  pickedTemplateFile = null;
  const fileInput = byId('tplFileInput');
  if (fileInput) fileInput.value = '';
  const promptBox = byId('tplDropPrompt');
  const previewBox = byId('tplPickedPreview');
  const btnSubmit = byId('btnUploadTemplateSubmit');
  const btnCancel = byId('btnCancelPickTpl');
  const thumbImg = byId('tplPickedThumb');

  if (promptBox) promptBox.style.display = 'block';
  if (previewBox) previewBox.style.display = 'none';
  if (thumbImg) thumbImg.src = 'data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7';
  if (btnSubmit) btnSubmit.disabled = true;
  if (btnCancel) btnCancel.style.display = 'none';

  clearPickedSample();
}

function onTplUploadCategoryChange() {
  const sel = byId('tplInputKategori');
  const customInp = byId('tplInputKategoriCustom');
  if (!sel || !customInp) return;
  const isCustom = sel.value === '__custom__';
  customInp.style.display = isCustom ? 'block' : 'none';
  if (isCustom) customInp.focus();
}

function resolveUploadCategoryValue() {
  const sel = byId('tplInputKategori');
  const customInp = byId('tplInputKategoriCustom');
  if (!sel) return 'Umum / Korporat';
  if (sel.value === '__custom__') {
    const c = (customInp?.value || '').trim();
    return c || 'Umum / Korporat';
  }
  return (sel.value || 'Umum / Korporat').trim() || 'Umum / Korporat';
}

async function submitUploadTemplate() {
  if (!pickedTemplateFile) {
    toast.err('Silakan pilih berkas gambar template terlebih dahulu.', 'Peringatan');
    return;
  }

  const inputNama = byId('tplInputNama');
  const nama = inputNama ? inputNama.value.trim() : '';
  if (!nama) {
    toast.err('Nama versi / keterangan desain wajib diisi.', 'Form Belum Lengkap');
    if (inputNama) inputNama.focus();
    return;
  }

  const selKategori = byId('tplInputKategori');
  const customKategoriInp = byId('tplInputKategoriCustom');
  if (selKategori && selKategori.value === '__custom__' && !(customKategoriInp?.value || '').trim()) {
    toast.err('Masukkan nama kategori kustom atau pilih salah satu kategori yang tersedia.', 'Kategori Kosong');
    if (customKategoriInp) customKategoriInp.focus();
    return;
  }
  const kategoriTemplate = resolveUploadCategoryValue();

  const inputCatatan = byId('tplInputCatatan');
  const catatan = inputCatatan ? inputCatatan.value.trim() : '';

  const btnSubmit = byId('btnUploadTemplateSubmit');
  const origText = btnSubmit ? btnSubmit.innerHTML : '';
  if (btnSubmit) {
    btnSubmit.disabled = true;
    btnSubmit.innerHTML = '<span class="il-spinner" style="width:14px;height:14px;vertical-align:middle;margin-right:6px;"></span> Mengunggah...';
  }

  try {
    const personalKey = getPersonalGeminiApiKey();
    if (personalKey) {
      try {
        const keyName = getUserGeminiStorageKey();
        sessionStorage.setItem(keyName, personalKey);
        localStorage.removeItem(keyName);
        syncGeminiApiKeyUi();
      } catch (_) {}
    }
    toast.info(
      personalKey && !pickedSampleFile
        ? 'Mengunggah template & menganalisis tata letak otomatis dengan Gemini AI Vision (API Key Anda)...'
        : 'Mengunggah dan mengoptimasi desain template...',
      'Unggah Template'
    );
    const formData = new FormData();
    formData.append('file', pickedTemplateFile);
    if (pickedSampleFile) {
      formData.append('sample_file', pickedSampleFile);
    }
    formData.append('nama_template', nama);
    formData.append('kategori_template', kategoriTemplate);
    formData.append('catatan', catatan);
    if (personalKey) {
      formData.append('gemini_api_key', personalKey);
    }

    const res = await api.upload('/api/sertifikat-eksternal/template-desain/upload', formData);
    const aiMsg = res?.data?.ai_message || res?.message || 'Template desain sertifikat berhasil diperbarui dan diterapkan!';
    toast.ok(aiMsg, res?.data?.ai_used ? 'Gemini AI Auto-Layout Berhasil' : 'Berhasil');

    clearPickedTemplate();
    clearPickedSample();
    clearTemplateThumbCache();
    if (inputNama) inputNama.value = '';
    if (inputCatatan) inputCatatan.value = '';
    if (selKategori) selKategori.value = 'Umum / Korporat';
    if (customKategoriInp) {
      customKategoriInp.value = '';
      customKategoriInp.style.display = 'none';
    }

    await loadTemplateDesainInfo();
    await loadTemplateOptions();
  } catch (err) {
    toast.err(err.message, 'Gagal Unggah Template');
  } finally {
    if (btnSubmit) {
      btnSubmit.disabled = !pickedTemplateFile;
      btnSubmit.innerHTML = origText;
    }
  }
}

async function resetTemplateToDefault() {
  const confirmed = confirm('Yakin ingin mereset desain template kembali ke template standar resmi korporat bawaan?');
  if (!confirmed) return;

  try {
    toast.info('Mereset template ke standar resmi korporat bawaan...', 'Reset Template');
    await api.post('/api/sertifikat-eksternal/template-desain/reset-default');
    toast.ok('Template berhasil dikembalikan ke standar resmi korporat bawaan.', 'Reset Berhasil');
    await loadTemplateDesainInfo();
    await loadTemplateOptions();
  } catch (err) {
    toast.err(err.message, 'Gagal Reset Template');
  }
}

async function deleteActiveTemplate() {
  if (!activeTemplateData || !activeTemplateData.id_template) {
    toast.err('Template standar resmi korporat bawaan tidak dapat dihapus.', 'Peringatan');
    return;
  }
  const id = activeTemplateData.id_template;
  const nama = activeTemplateData.nama_template || 'Template Aktif';
  const ok = confirm(`Template "${nama}" saat ini sedang AKTIF DIGUNAKAN.\n\nJika dihapus, sistem akan otomatis beralih ke template tersimpan lainnya atau kembali ke template standar korporat.\n\nYakin ingin menghapus template ini dari sistem?`);
  if (!ok) return;

  try {
    toast.info(`Menghapus template "${nama}"...`, 'Hapus Template');
    await api.del(`/api/sertifikat-eksternal/template-desain/${id}`);
    toast.ok(`Template "${nama}" berhasil dihapus.`, 'Berhasil Dihapus');
    await loadTemplateDesainInfo();
    await loadTemplateOptions();
  } catch (err) {
    toast.err(err.message, 'Gagal Menghapus Template');
  }
}

async function zoomActiveTemplate() {
  const nama = activeTemplateData?.nama_template || 'Template Sertifikat';
  openModal(`
    <div style="padding:10px;text-align:center;">
      <h3 style="margin-bottom:6px;font-size:16px;">${esc(nama)}</h3>
      <p class="muted" style="font-size:12px;margin-bottom:12px;">Pratinjau Resolusi Asli Latar Belakang Sertifikat</p>
      <div id="zoomActiveTplWrap" class="tpl-preview-zoom">
        <div class="il-spinner"></div>
      </div>
    </div>
  `, {
    wide: true,
    label: 'Pratinjau Ukuran Penuh Template Desain',
  });

  try {
    let imgUrl = activeTemplateBlobUrl;
    if (!imgUrl) {
      const blob = await api.blob(`/api/sertifikat-eksternal/template-desain/preview-image?t=${Date.now()}`);
      activeTemplateBlobUrl = URL.createObjectURL(blob);
      imgUrl = activeTemplateBlobUrl;
    }
    const wrap = byId('zoomActiveTplWrap');
    if (wrap) {
      wrap.innerHTML = `<img src="${imgUrl}" alt="${esc(nama)}" style="max-width:100%;height:auto;object-fit:contain;border-radius:4px;box-shadow:0 4px 12px rgba(0,0,0,0.1);">`;
    }
  } catch (e) {
    const wrap = byId('zoomActiveTplWrap');
    if (wrap) wrap.innerHTML = `<div class="muted">${esc(e.message || 'Gagal memuat pratinjau template.')}</div>`;
  }
}

function getTemplateCategoryLabel(tpl) {
  return ((tpl && tpl.kategori_template) || 'Umum / Korporat').trim() || 'Umum / Korporat';
}

function syncUploadCategoryDropdown() {
  const sel = byId('tplInputKategori');
  if (!sel) return;
  const prev = sel.value || 'Umum / Korporat';
  const cats = extState.templateCategories && extState.templateCategories.length
    ? extState.templateCategories
    : DEFAULT_TEMPLATE_CATEGORIES;
  sel.innerHTML = cats
    .map((c) => `<option value="${esc(c)}">${esc(c)}</option>`)
    .join('') + '<option value="__custom__">+ Tambah Kategori Kustom...</option>';
  if (Array.from(sel.options).some((o) => o.value === prev)) {
    sel.value = prev;
  } else {
    sel.value = cats[0] || 'Umum / Korporat';
  }
  onTplUploadCategoryChange();
}

async function loadTemplateOptions() {
  try {
    const res = await api.get('/api/sertifikat-eksternal/template-desain/list');
    extState.templateOptions = res.data || [];
    const serverCats = Array.isArray(res.categories) && res.categories.length
      ? res.categories
      : DEFAULT_TEMPLATE_CATEGORIES;
    extState.templateCategories = serverCats;
    syncUploadCategoryDropdown();
    renderTemplateSelects();
    renderTemplateGalleryGrid();
  } catch (err) {
    console.warn('Gagal memuat daftar template:', err);
  }
}

function renderTemplateSelects() {
  const options = extState.templateOptions || [];

  const updateSelect = (selectId) => {
    const sel = byId(selectId);
    if (!sel) return;
    const currentVal = sel.value;
    let html = '<option value="">Gunakan Template Aktif / Default Sistem</option>';
    for (const t of options) {
      const activeMark = t.is_active ? ' (Aktif)' : '';
      const catMark = ` · ${getTemplateCategoryLabel(t)}`;
      const val = (t.id_template !== undefined && t.id_template !== null) ? String(t.id_template) : '';
      html += `<option value="${val}">${esc(t.nama_template)}${esc(catMark)}${activeMark}</option>`;
    }
    sel.innerHTML = html;
    if (currentVal !== undefined && currentVal !== null && currentVal !== '' && Array.from(sel.options).some(o => o.value === currentVal)) {
      sel.value = currentVal;
    }
  };

  updateSelect('genSingleTemplateId');
  updateSelect('bulkDefaultTemplateId');
  updateSingleTemplateMeta();
  updateBulkTemplateMeta();
}

function _renderTemplateMiniSelection(selectId, previewId, metaId) {
  const sel = byId(selectId);
  const previewEl = byId(previewId);
  const metaEl = byId(metaId);
  const val = sel?.value;
  const options = extState.templateOptions || [];
  const chosen = (val !== undefined && val !== null && val !== '')
    ? options.find((t) => String(t.id_template) === String(val))
    : options.find((t) => t.is_active) || options[0] || null;

  if (previewEl) {
    if (!chosen) {
      previewEl.hidden = true;
      previewEl.innerHTML = '';
    } else {
      const idNum = Number(chosen.id_template || 0);
      const isDefaultAuto = !val;
      const catLabel = getTemplateCategoryLabel(chosen);
      previewEl.hidden = false;
      previewEl.innerHTML = `
        <div class="tpl-mini-thumb-wrap">
          <img data-mini-tpl-id="${idNum}" src="data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7" alt="${esc(chosen.nama_template)}">
        </div>
        <div class="tpl-mini-info">
          <div class="tpl-mini-title" title="${esc(chosen.nama_template)}">${esc(chosen.nama_template)}</div>
          <div class="tpl-mini-sub">
            <span class="tpl-pill tpl-pill-cat">${esc(catLabel)}</span>
            ${isDefaultAuto ? '<span class="tpl-pill tpl-pill-info">Otomatis (Aktif)</span>' : '<span class="tpl-pill tpl-pill-active">Dipilih</span>'}
            <span>${chosen.lebar_px || 2400}×${chosen.tinggi_px || 1697} px</span>
          </div>
        </div>
      `;
      const imgEl = previewEl.querySelector('img[data-mini-tpl-id]');
      if (imgEl) {
        getTemplateThumbObjectUrl(idNum)
          .then((objUrl) => {
            if (imgEl && imgEl.isConnected && imgEl.getAttribute('data-mini-tpl-id') === String(idNum)) {
              imgEl.src = objUrl;
            }
          })
          .catch(() => {
            if (imgEl) imgEl.style.opacity = '0.35';
          });
      }
    }
  }

  if (!metaEl) return;
  if (!chosen) {
    metaEl.textContent = 'Mengikuti desain aktif sistem.';
    return;
  }
  const adjustLink = chosen.is_custom && canManage()
    ? `<a href="javascript:void(0)" class="inline-svg-gap text-accent-info" data-action="openLayoutAdjusterModal" data-id="${chosen.id_template}" data-nama="${esc(chosen.nama_template)}" style="margin-left:6px;font-weight:600;text-decoration:underline;">${ICON.sliders}<span>Atur Tata Letak</span></a>`
    : '';
  if (!val) {
    metaEl.innerHTML = `<span class="inline-svg-gap text-accent-info" style="font-weight:600;">${ICON.checkCircle}<span>Mengikuti template aktif:</span></span> ${esc(chosen.nama_template)} (${chosen.is_custom ? 'Kustom' : 'Standar Bawaan'}) ${adjustLink}`;
  } else {
    metaEl.innerHTML = `<span class="inline-svg-gap text-accent-ok" style="font-weight:600;">${ICON.checkCircle}<span>Desain Terpilih:</span></span> ${esc(chosen.nama_template)} (${chosen.is_custom ? 'Kustom' : 'Standar Bawaan'}) · ${chosen.ukuran_formatted || ''} ${adjustLink}`;
  }
}

function updateSingleTemplateMeta() {
  _renderTemplateMiniSelection('genSingleTemplateId', 'genSingleTemplatePreview', 'genSingleTemplateMeta');
}

function updateBulkTemplateMeta() {
  _renderTemplateMiniSelection('bulkDefaultTemplateId', 'bulkDefaultTemplatePreview', 'bulkDefaultTemplateMeta');
}

function setTemplateGalleryCategory(el) {
  extState.galleryCategory = el?.dataset?.category || 'ALL';
  renderTemplateGalleryGrid();
}

function _filterTemplatesForCatalog(templates, category, searchQuery) {
  const q = String(searchQuery || '').trim().toLowerCase();
  const cat = String(category || 'ALL').trim();
  return (templates || []).filter((tpl) => {
    const tplCat = getTemplateCategoryLabel(tpl);
    if (cat && cat !== 'ALL' && tplCat.toLowerCase() !== cat.toLowerCase()) {
      return false;
    }
    if (!q) return true;
    const hay = `${tpl.nama_template || ''} ${tplCat} ${tpl.file_name || ''} ${tpl.catatan || ''} ${tpl.uploaded_by_name || ''}`.toLowerCase();
    return hay.includes(q);
  });
}

function _renderCategoryChips(containerId, templates, activeCategory, actionName) {
  const chipsEl = byId(containerId);
  if (!chipsEl) return;
  const counts = new Map();
  for (const t of templates || []) {
    const c = getTemplateCategoryLabel(t);
    counts.set(c, (counts.get(c) || 0) + 1);
  }
  const allCats = Array.from(new Set([
    ...(extState.templateCategories || DEFAULT_TEMPLATE_CATEGORIES),
    ...Array.from(counts.keys()),
  ]));

  const chips = [
    `<button type="button" class="tpl-cat-chip${activeCategory === 'ALL' ? ' is-active' : ''}" data-action="${actionName}" data-category="ALL">Semua (${(templates || []).length})</button>`,
    ...allCats.map((cat) => {
      const cnt = counts.get(cat) || 0;
      const isAct = activeCategory !== 'ALL' && activeCategory.toLowerCase() === cat.toLowerCase();
      return `<button type="button" class="tpl-cat-chip${isAct ? ' is-active' : ''}" data-action="${actionName}" data-category="${esc(cat)}">${esc(cat)} (${cnt})</button>`;
    }),
  ];
  chipsEl.innerHTML = chips.join('');
}

function renderTemplateGalleryGrid() {
  const container = byId('tplGalleryGrid');
  if (!container) return;

  const templates = extState.templateOptions || [];
  _renderCategoryChips('tplGalleryCategoryChips', templates, extState.galleryCategory, 'setTemplateGalleryCategory');

  const filtered = _filterTemplatesForCatalog(templates, extState.galleryCategory, extState.gallerySearch);
  const countEl = byId('tplGalleryCount');
  if (countEl) {
    countEl.textContent = `Menampilkan ${filtered.length} dari ${templates.length} template`;
  }

  if (templates.length === 0) {
    container.innerHTML = `<div class="muted" style="padding:20px;text-align:center;grid-column:1/-1;">Belum ada riwayat template desain tersimpan.</div>`;
    return;
  }

  if (filtered.length === 0) {
    container.innerHTML = `<div class="muted" style="padding:24px;text-align:center;grid-column:1/-1;">Tidak ada template yang cocok dengan pencarian atau filter kategori saat ini.</div>`;
    return;
  }

  container.innerHTML = filtered.map((tpl) => {
    const isAct = Boolean(tpl.is_active);
    const isCust = Boolean(tpl.is_custom || (tpl.id_template && Number(tpl.id_template) > 0));
    const idNum = Number(tpl.id_template || 0);
    const catLabel = getTemplateCategoryLabel(tpl);

    const badgeActive = isAct
      ? `<span class="tpl-pill tpl-pill-active">${ICON.star}<span>Aktif Digunakan</span></span>`
      : `<span class="tpl-pill tpl-pill-neutral">Tersimpan</span>`;

    const badgeType = isCust
      ? `<span class="tpl-pill tpl-pill-info">Kustom</span>`
      : `<span class="tpl-pill tpl-pill-warn">Standar Bawaan</span>`;

    const badgeCat = `<span class="tpl-pill tpl-pill-cat">${esc(catLabel)}</span>`;

    const badgeLayout = tpl.has_custom_layout
      ? `<span class="tpl-pill tpl-pill-warn" title="Tata letak teks kustom aktif">${ICON.sparkles}<span>Tata Letak</span></span>`
      : '';

    return `
      <div class="template-card tpl-gallery-card${isAct ? ' is-active' : ''}">
        <div class="tpl-gallery-thumb">
          <img class="tpl-gallery-thumb" data-thumb-id="${idNum}" src="data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7" alt="${esc(tpl.nama_template)}" style="width:100%;height:100%;object-fit:contain;display:block;border-bottom:0;">
          <div style="position:absolute;top:8px;left:8px;right:8px;display:flex;gap:4px;flex-wrap:wrap;">
            ${badgeActive}
            ${badgeType}
            ${badgeLayout}
          </div>
        </div>
        <div style="padding:14px;flex:1;display:flex;flex-direction:column;justify-content:space-between;">
          <div>
            <div style="display:flex;align-items:flex-start;justify-content:space-between;gap:8px;margin-bottom:6px;">
              <h4 class="tpl-gallery-title" style="margin:0;">${esc(tpl.nama_template)}</h4>
              ${badgeCat}
            </div>
            <div class="tpl-gallery-meta">
              <div>Berkas: <code style="font-size:11px;">${esc(tpl.file_name || '-')}</code></div>
              <div>Dimensi: <b>${tpl.lebar_px || 2400} × ${tpl.tinggi_px || 1697} px</b> (${tpl.ukuran_formatted || '-'})</div>
              <div>Diunggah: ${tpl.created_at ? fmtDate(tpl.created_at) : 'Bawaan Sistem'} ${tpl.uploaded_by_name ? `(${esc(tpl.uploaded_by_name)})` : ''}</div>
              ${tpl.catatan ? `<div class="tpl-gallery-note">"${esc(tpl.catatan)}"</div>` : ''}
            </div>
          </div>
          <div class="tpl-gallery-actions">
            <button type="button" class="btn btn-outline btn-sm inline-svg-gap" title="Lihat Ukuran Penuh" data-action="zoomSpecificTemplate" data-id="${idNum}" data-nama="${esc(tpl.nama_template)}">
              ${ICON.search}<span>Zoom</span>
            </button>
            ${isCust && canManage() ? `
              <button type="button" class="btn btn-outline btn-sm inline-svg-gap" title="Edit Nama, Kategori, atau Catatan Template" data-action="openEditTemplateMetaModal" data-id="${tpl.id_template}">
                <span>Edit Info</span>
              </button>
              <button type="button" class="btn btn-outline btn-sm btn-info-outline inline-svg-gap" title="Sesuaikan Tata Letak Teks Template" data-action="openLayoutAdjusterModal" data-id="${tpl.id_template}" data-nama="${esc(tpl.nama_template)}">
                ${ICON.sliders}<span>Atur Letak</span>
              </button>
            ` : ''}
            ${!isAct && canManage() ? `
              <button type="button" class="btn btn-primary btn-sm inline-svg-gap" title="Jadikan template aktif utama sistem" data-action="activateSpecificTemplate" data-id="${idNum}" data-nama="${esc(tpl.nama_template)}">
                ${ICON.star}<span>Jadikan Aktif</span>
              </button>
            ` : ''}
            ${isCust && canManage() ? `
              <button type="button" class="btn btn-outline btn-sm btn-delete-tpl btn-danger-soft inline-svg-gap" title="Hapus template kustom ini dari riwayat agar hemat ruang data" data-action="deleteSpecificTemplate" data-id="${tpl.id_template}" data-nama="${esc(tpl.nama_template)}">
                ${ICON.trash}<span>Hapus</span>
              </button>
            ` : ''}
          </div>
        </div>
      </div>
    `;
  }).join('');

  container.querySelectorAll('img[data-thumb-id]').forEach((imgEl) => {
    const idNum = Number(imgEl.getAttribute('data-thumb-id') || 0);
    getTemplateThumbObjectUrl(idNum)
      .then((objUrl) => {
        if (imgEl.isConnected) imgEl.src = objUrl;
      })
      .catch(() => {
        imgEl.style.opacity = '0.35';
      });
  });
}

function onEditTplMetaCategoryChange() {
  const sel = byId('editTplMetaKategori');
  const inp = byId('editTplMetaKategoriCustom');
  if (!sel || !inp) return;
  const isCustom = sel.value === '__custom__';
  inp.style.display = isCustom ? 'block' : 'none';
  if (isCustom) inp.focus();
}

function openEditTemplateMetaModal(el) {
  const id = Number(el?.dataset?.id || 0);
  if (!id) return;
  const tpl = (extState.templateOptions || []).find((t) => Number(t.id_template) === id);
  if (!tpl) return;

  const currentCat = getTemplateCategoryLabel(tpl);
  const cats = Array.from(new Set([...(extState.templateCategories || DEFAULT_TEMPLATE_CATEGORIES), currentCat]));
  const catOptionsHtml = cats
    .map((c) => `<option value="${esc(c)}"${c.toLowerCase() === currentCat.toLowerCase() ? ' selected' : ''}>${esc(c)}</option>`)
    .join('') + '<option value="__custom__">+ Kategori Kustom Baru...</option>';

  openModal(`
    <div style="padding:4px 2px;">
      <input type="hidden" id="editTplMetaId" value="${id}">
      <div class="field-block" style="margin-bottom:12px;">
        <label for="editTplMetaNama" style="display:block;font-weight:600;font-size:13px;margin-bottom:6px;">Nama Versi / Desain Template</label>
        <input type="text" id="editTplMetaNama" class="cert-input-control" value="${esc(tpl.nama_template || '')}" maxlength="200" autocomplete="off">
      </div>
      <div class="field-block" style="margin-bottom:12px;">
        <label for="editTplMetaKategori" style="display:block;font-weight:600;font-size:13px;margin-bottom:6px;">Kategori Katalog</label>
        <select id="editTplMetaKategori" class="cert-input-control" data-change="onEditTplMetaCategoryChange">
          ${catOptionsHtml}
        </select>
        <input type="text" id="editTplMetaKategoriCustom" class="cert-input-control" placeholder="Masukkan nama kategori kustom..." maxlength="80" style="margin-top:8px;display:none;" autocomplete="off">
      </div>
      <div class="field-block" style="margin-bottom:16px;">
        <label for="editTplMetaCatatan" style="display:block;font-weight:600;font-size:13px;margin-bottom:6px;">Catatan Perubahan (Opsional)</label>
        <textarea id="editTplMetaCatatan" class="cert-input-control" rows="3">${esc(tpl.catatan || '')}</textarea>
      </div>
      <div style="display:flex;justify-content:flex-end;gap:8px;">
        <button type="button" class="btn btn-outline" data-action="closeModal">Batal</button>
        <button type="button" class="btn btn-primary" id="btnSubmitEditTplMeta" data-action="submitEditTemplateMeta">Simpan Perubahan</button>
      </div>
    </div>
  `, {
    label: `Edit Info & Kategori Template`,
  });
}

async function submitEditTemplateMeta() {
  const id = Number(byId('editTplMetaId')?.value || 0);
  if (!id) return;
  const nama = (byId('editTplMetaNama')?.value || '').trim();
  if (!nama) {
    toast.err('Nama template tidak boleh kosong.', 'Validasi');
    return;
  }
  const selCat = byId('editTplMetaKategori');
  const customCat = byId('editTplMetaKategoriCustom');
  let kategori = selCat ? selCat.value : 'Umum / Korporat';
  if (kategori === '__custom__') {
    kategori = (customCat?.value || '').trim();
    if (!kategori) {
      toast.err('Masukkan nama kategori kustom terlebih dahulu.', 'Validasi');
      return;
    }
  }
  const catatan = (byId('editTplMetaCatatan')?.value || '').trim();
  const btn = byId('btnSubmitEditTplMeta');
  if (btn) btn.disabled = true;

  try {
    await api.patch(`/api/sertifikat-eksternal/template-desain/${id}/meta`, {
      nama_template: nama,
      kategori_template: kategori,
      catatan,
    });
    toast.ok('Informasi & kategori template berhasil diperbarui.', 'Tersimpan');
    closeModal();
    await loadTemplateDesainInfo();
    await loadTemplateOptions();
  } catch (err) {
    toast.err(err.message, 'Gagal Memperbarui Template');
  } finally {
    if (btn) btn.disabled = false;
  }
}

function openTemplateCatalogPicker(el) {
  const target = el?.dataset?.target === 'bulk' ? 'bulk' : 'single';
  extState.pickerTarget = target;
  extState.pickerSearch = '';
  extState.pickerCategory = 'ALL';

  const targetSelId = target === 'bulk' ? 'bulkDefaultTemplateId' : 'genSingleTemplateId';
  const currentSelectedVal = byId(targetSelId)?.value ?? '';

  openModal(`
    <div>
      <div class="tpl-catalog-toolbar" style="margin-bottom:12px;">
        <div class="tpl-catalog-search-row">
          <div class="tpl-catalog-search-wrap" style="max-width:none;">
            <span class="tpl-catalog-search-ico" aria-hidden="true">${ICON.search}</span>
            <input type="search" id="tplPickerSearch" placeholder="Cari desain template berdasarkan nama, kategori, atau catatan..." autocomplete="off">
          </div>
          <div id="tplPickerCount" class="tpl-catalog-count"></div>
        </div>
        <div id="tplPickerCategoryChips" class="tpl-cat-chips"></div>
      </div>
      <div id="tplPickerGrid" class="tpl-picker-grid"></div>
      <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;margin-top:14px;padding-top:12px;border-top:1px solid var(--border-color);flex-wrap:wrap;">
        <button type="button" class="btn btn-outline btn-sm" data-action="selectTemplateFromCatalogPicker" data-id="">
          Gunakan Template Aktif Sistem (Otomatis)
        </button>
        <button type="button" class="btn btn-outline btn-sm" data-action="closeModal">Tutup</button>
      </div>
    </div>
  `, {
    wide: true,
    label: `Pilih Template dari Katalog (${target === 'bulk' ? 'Upload Massal' : 'Input Satuan'})`,
  });

  const searchEl = byId('tplPickerSearch');
  if (searchEl) {
    searchEl.addEventListener('input', () => {
      extState.pickerSearch = searchEl.value || '';
      renderTemplateCatalogPickerGrid(currentSelectedVal);
    });
  }
  renderTemplateCatalogPickerGrid(currentSelectedVal);
}

function setTemplatePickerCategory(el) {
  extState.pickerCategory = el?.dataset?.category || 'ALL';
  const targetSelId = extState.pickerTarget === 'bulk' ? 'bulkDefaultTemplateId' : 'genSingleTemplateId';
  const currentSelectedVal = byId(targetSelId)?.value ?? '';
  renderTemplateCatalogPickerGrid(currentSelectedVal);
}

function renderTemplateCatalogPickerGrid(selectedVal = '') {
  const grid = byId('tplPickerGrid');
  if (!grid) return;

  const templates = extState.templateOptions || [];
  _renderCategoryChips('tplPickerCategoryChips', templates, extState.pickerCategory, 'setTemplatePickerCategory');
  const filtered = _filterTemplatesForCatalog(templates, extState.pickerCategory, extState.pickerSearch);

  const countEl = byId('tplPickerCount');
  if (countEl) {
    countEl.textContent = `${filtered.length} dari ${templates.length} desain`;
  }

  if (filtered.length === 0) {
    grid.innerHTML = `<div class="muted" style="padding:24px;text-align:center;grid-column:1/-1;">Tidak ada template yang cocok pada kategori ini.</div>`;
    return;
  }

  const activeDefault = templates.find((t) => t.is_active);
  grid.innerHTML = filtered.map((tpl) => {
    const idNum = Number(tpl.id_template || 0);
    const idStr = String(idNum);
    const isSelected = selectedVal !== ''
      ? String(selectedVal) === idStr
      : Boolean(activeDefault && Number(activeDefault.id_template || 0) === idNum);
    const catLabel = getTemplateCategoryLabel(tpl);

    return `
      <div class="tpl-picker-card${isSelected ? ' is-selected' : ''}" data-action="selectTemplateFromCatalogPicker" data-id="${idStr}">
        <div class="tpl-gallery-thumb" style="aspect-ratio:1.414/1;">
          <img data-picker-thumb-id="${idNum}" src="data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7" alt="${esc(tpl.nama_template)}" style="width:100%;height:100%;object-fit:contain;display:block;">
          <div style="position:absolute;top:6px;left:6px;display:flex;gap:4px;flex-wrap:wrap;">
            ${tpl.is_active ? `<span class="tpl-pill tpl-pill-active">${ICON.star}<span>Aktif</span></span>` : ''}
            ${isSelected ? `<span class="tpl-pill tpl-pill-info">Terpilih</span>` : ''}
          </div>
        </div>
        <div class="tpl-picker-card-body">
          <div style="font-weight:600;font-size:13px;color:var(--text-heading);line-height:1.3;">${esc(tpl.nama_template)}</div>
          <div style="display:flex;gap:5px;flex-wrap:wrap;align-items:center;">
            <span class="tpl-pill tpl-pill-cat">${esc(catLabel)}</span>
            <span class="muted" style="font-size:11px;">${tpl.lebar_px || 2400}×${tpl.tinggi_px || 1697} px</span>
          </div>
          ${tpl.catatan ? `<div class="muted" style="font-size:11px;line-height:1.35;">${esc(tpl.catatan)}</div>` : ''}
          <div class="tpl-picker-card-foot">
            <span class="muted" style="font-size:11px;">${tpl.is_custom ? 'Kustom' : 'Standar'}</span>
            <span class="btn btn-primary btn-sm" style="pointer-events:none;">${isSelected ? 'Dipilih' : 'Pilih'}</span>
          </div>
        </div>
      </div>
    `;
  }).join('');

  grid.querySelectorAll('img[data-picker-thumb-id]').forEach((imgEl) => {
    const idNum = Number(imgEl.getAttribute('data-picker-thumb-id') || 0);
    getTemplateThumbObjectUrl(idNum)
      .then((objUrl) => {
        if (imgEl.isConnected) imgEl.src = objUrl;
      })
      .catch(() => {
        imgEl.style.opacity = '0.35';
      });
  });
}

function selectTemplateFromCatalogPicker(el) {
  const pickedId = el?.dataset?.id ?? '';
  const targetSelId = extState.pickerTarget === 'bulk' ? 'bulkDefaultTemplateId' : 'genSingleTemplateId';
  const sel = byId(targetSelId);
  if (sel) {
    sel.value = pickedId;
    if (extState.pickerTarget === 'bulk') {
      updateBulkTemplateMeta();
    } else {
      updateSingleTemplateMeta();
    }
  }
  closeModal();
  const chosen = pickedId !== ''
    ? (extState.templateOptions || []).find((t) => String(t.id_template) === String(pickedId))
    : null;
  toast.ok(
    chosen ? `Template "${chosen.nama_template}" dipilih.` : 'Template diatur mengikuti template aktif sistem.',
    'Katalog Template'
  );
}

async function zoomSpecificTemplate(el) {
  const id = Number(el?.dataset?.id || 0);
  const nama = el?.dataset?.nama || 'Pratinjau Template';
  const url = id ? `/api/sertifikat-eksternal/template-desain/${id}/preview-image?t=${Date.now()}` : `/api/sertifikat-eksternal/template-desain/preview-image?t=${Date.now()}`;
  let modalBlobUrl = null;

  openModal(`
    <div style="padding:10px;text-align:center;">
      <h3 style="margin-bottom:6px;font-size:16px;">${esc(nama)}</h3>
      <p class="muted" style="font-size:12px;margin-bottom:12px;">Pratinjau Resolusi Penuh Latar Belakang Desain Sertifikat</p>
      <div id="zoomSpecTplWrap" class="tpl-preview-zoom">
        <div class="il-spinner"></div>
      </div>
    </div>
  `, {
    wide: true,
    label: `Pratinjau Template: ${nama}`,
    onClose: () => {
      if (modalBlobUrl) {
        URL.revokeObjectURL(modalBlobUrl);
        modalBlobUrl = null;
      }
    },
  });

  try {
    const blob = await api.blob(url);
    modalBlobUrl = URL.createObjectURL(blob);
    const wrap = byId('zoomSpecTplWrap');
    if (wrap) {
      wrap.innerHTML = `<img src="${modalBlobUrl}" alt="${esc(nama)}" style="max-width:100%;height:auto;object-fit:contain;border-radius:4px;box-shadow:0 4px 12px rgba(0,0,0,0.1);">`;
    }
  } catch (e) {
    const wrap = byId('zoomSpecTplWrap');
    if (wrap) wrap.innerHTML = `<div class="muted">${esc(e.message || 'Gagal memuat pratinjau template.')}</div>`;
  }
}

async function activateSpecificTemplate(el) {
  const id = Number(el?.dataset?.id || 0);
  const nama = el?.dataset?.nama || 'Template';

  if (id === 0) {
    await resetTemplateToDefault();
    return;
  }

  const ok = confirm(`Aktifkan template "${nama}" sebagai template default sistem? Sertifikat baru akan otomatis menggunakan template ini kecuali ditentukan lain.`);
  if (!ok) return;

  try {
    toast.info(`Mengaktifkan template "${nama}"...`, 'Aktivasi Template');
    await api.put(`/api/sertifikat-eksternal/template-desain/${id}/activate`);
    toast.ok(`Template "${nama}" kini aktif sebagai template utama!`, 'Aktivasi Berhasil');
    await loadTemplateDesainInfo();
    await loadTemplateOptions();
  } catch (err) {
    toast.err(err.message, 'Gagal Mengaktifkan Template');
  }
}

async function deleteSpecificTemplate(el) {
  const id = Number(el?.dataset?.id);
  const nama = el?.dataset?.nama || 'Template';
  if (!id) return;

  const isCurrentlyActive = (extState.templateOptions || []).find(t => t.id_template === id)?.is_active;
  const confirmMsg = isCurrentlyActive
    ? `Perhatian: Template "${nama}" saat ini sedang AKTIF DIGUNAKAN.\n\nJika dihapus, sistem akan otomatis beralih ke template tersimpan lainnya atau kembali ke template standar korporat bawaan.\n\nYakin ingin menghapus template ini permanen?`
    : `Yakin ingin menghapus template "${nama}" dari riwayat desain tersimpan?\n\nFile template ini akan dihapus dari sistem agar tidak memenuhi ruang penyimpanan data.`;

  const ok = confirm(confirmMsg);
  if (!ok) return;

  try {
    toast.info(`Menghapus template "${nama}"...`, 'Hapus Template');
    await api.del(`/api/sertifikat-eksternal/template-desain/${id}`);
    clearTemplateThumbCache();
    toast.ok(`Template "${nama}" berhasil dihapus dari riwayat.`, 'Berhasil Dihapus');
    await loadTemplateDesainInfo();
    await loadTemplateOptions();
  } catch (err) {
    toast.err(err.message, 'Gagal Menghapus Template');
  }
}

async function refreshTemplateGallery() {
  toast.info('Memuat ulang katalog template...', 'Sinkronisasi');
  clearTemplateThumbCache();
  await loadTemplateOptions();
  toast.ok('Katalog template berhasil diperbarui.', 'Selesai');
}

const DEFAULT_BASELINE_LAYOUT = {
  nomor: { x: 420.96, y: 155.0, size: 11.5, align: 'center' },
  cover_nomor_box: false,
  cover_nomor_rect: { x1: 330.0, y1: 144.0, x2: 512.0, y2: 159.0 },
  show_subtitle: false,
  subtitle: { y: 219.6, size: 15.0 },
  nama: { y: 252.0, size: 28.0 },
  nid: { y: 273.0, size: 13.5 },
  instansi: { y: 285.0, size: 13.0 },
  recognition: { y: 300.0, size: 13.5 },
  judul: { y: 330.0, size: 21.0 },
  penyelenggara_div: { y: 352.0, size: 13.5 },
  penyelenggara_corp: { y: 368.0, size: 13.5 },
  pelaksanaan: { y: 385.0, size: 13.5 },
  kota_tgl: { x: 710.0, y: 445.0, size: 11.0, align: 'right' },
  signer: { y_nama: 455.0, y_jabatan: 472.0, y_unit: 485.0, size_nama: 13.0, size_jabatan: 10.5, size_unit: 10.5, align: 'center' },
  show_signer: true,
  cover_signer_box: false,
  show_qr: true,
  qr_with_logo: true,
  qr_code: { x: 75.0, y: 475.0, size: 62.0, show_caption: true, caption: 'Scan Verifikasi', with_logo: true },
};

let currentAdjusterTemplateId = null;
let currentAdjusterBlobUrl = null;
let adjusterDebounceTimer = null;
let currentAdjusterLoadedConfig = null;

async function openActiveLayoutAdjuster() {
  const activeTpl = (extState.templateOptions || []).find(t => t.is_active);
  if (!activeTpl || !activeTpl.id_template) {
    toast.err('Template bawaan sistem memiliki tata letak resmi baku korporat. Untuk menyesuaikan tata letak, pilih salah satu template kustom dari galeri atau unggah template baru.', 'Info');
    return;
  }
  openLayoutAdjusterModal({
    dataset: {
      id: activeTpl.id_template,
      nama: activeTpl.nama_template || 'Template Aktif',
    }
  });
}

async function openLayoutAdjusterModal(el) {
  const id = Number(el?.dataset?.id || 0);
  const nama = el?.dataset?.nama || 'Template';

  if (!id) {
    toast.err('Template bawaan resmi sistem memiliki tata letak baku korporat dan tidak dapat diubah langsung. Silakan pilih atau unggah template kustom untuk penyesuaian posisi teks.', 'Peringatan');
    return;
  }

  currentAdjusterTemplateId = id;

  try {
    toast.info('Memuat konfigurasi tata letak template...', 'Editor Tata Letak');
    const res = await api.get(`/api/sertifikat-eksternal/template-desain/${id}/layout`);
    const cfg = res.data || DEFAULT_BASELINE_LAYOUT;
    currentAdjusterLoadedConfig = JSON.parse(JSON.stringify(cfg));

    const modalHtml = `
      <div style="padding:4px 0 10px 0;">
        <div class="adj-modal-head">
          <div>
            <span class="tpl-pill tpl-pill-info" style="margin-bottom:4px;">${ICON.sliders}<span>Penyesuaian Tata Letak Dinamis</span></span>
            <h3 style="margin:2px 0 4px 0;font-size:17px;">${esc(nama)}</h3>
            <p class="muted" style="margin:0;font-size:12px;">Atur koordinat teks (Y = atas-bawah, X = kiri-kanan) dan ukuran font agar pas dengan garis / bidang template ini.</p>
          </div>
        </div>

        <div style="display:grid;grid-template-columns:repeat(auto-fit, minmax(320px, 1fr));gap:16px;align-items:start;">
          
          <!-- KOLOM KIRI: LIVE PREVIEW IFRAME -->
          <div style="position:sticky;top:0;">
            <div class="adj-preview-box">
              <iframe id="layoutAdjusterIframe" src="${apiUrl(`/api/sertifikat-eksternal/template-desain/${id}/preview-pdf?t=${Date.now()}`)}" style="width:100%;height:100%;border:none;display:block;"></iframe>
            </div>
            <div style="display:flex;justify-content:space-between;align-items:center;margin-top:8px;">
              <span id="adjusterLiveStatus" class="inline-svg-gap muted" style="font-size:11px;">${ICON.checkCircle}<span>Pratinjau langsung aktif</span></span>
              <button type="button" class="btn btn-outline btn-sm inline-svg-gap" data-action="refreshAdjusterPreview" style="font-size:11px;padding:3px 8px;">
                ${ICON.refresh}<span>Perbarui Pratinjau</span>
              </button>
            </div>
          </div>

          <!-- KOLOM KANAN: KONTROL SLIDER & INPUT KOORDINAT -->
          <div style="max-height:540px;overflow-y:auto;padding-right:6px;" id="adjusterControlsContainer">
            
            <!-- 1. Nomor Sertifikat -->
            <div class="adj-section-card">
              <b class="adj-section-title">1. Nomor Sertifikat</b>
              <div style="display:grid;grid-template-columns:1fr 1fr;gap:8px;margin-bottom:6px;">
                <div>
                  <label class="adj-field-label">Posisi X (Kiri/Pusat):</label>
                  <input type="number" id="adj_nomor_x" value="${cfg.nomor?.x ?? 420.96}" step="1" min="10" max="800" class="adj-input">
                </div>
                <div>
                  <label class="adj-field-label">Posisi Y (Atas):</label>
                  <input type="number" id="adj_nomor_y" value="${cfg.nomor?.y ?? 155.0}" step="1" min="20" max="500" class="adj-input">
                </div>
              </div>
              <div style="display:grid;grid-template-columns:1fr 1fr;gap:8px;margin-bottom:8px;">
                <div>
                  <label class="adj-field-label">Ukuran Font (pt):</label>
                  <input type="number" id="adj_nomor_size" value="${cfg.nomor?.size ?? 11.5}" step="0.5" min="8" max="24" class="adj-input">
                </div>
                <div>
                  <label class="adj-field-label">Rata Teks:</label>
                  <select id="adj_nomor_align" class="adj-input">
                    <option value="center" ${cfg.nomor?.align === 'center' ? 'selected' : ''}>Tengah (Center - Rekomendasi)</option>
                    <option value="left" ${cfg.nomor?.align === 'left' ? 'selected' : ''}>Kiri (Left)</option>
                    <option value="right" ${cfg.nomor?.align === 'right' ? 'selected' : ''}>Kanan (Right)</option>
                  </select>
                </div>
              </div>
              <label class="adj-check-label">
                <input type="checkbox" id="adj_cover_nomor" class="adj-input" ${cfg.cover_nomor_box ? 'checked' : ''}>
                <span>Tutup nomor dummy bawaan latar di bawah medali dengan kotak putih (Hanya jika template bawaan memiliki nomor lama)</span>
              </label>
            </div>

            <!-- 2. Subtitle / Pengantar -->
            <div class="adj-section-card">
              <b class="adj-section-title" style="margin-bottom:4px;">2. Teks Pengantar (Subtitle)</b>
              <small class="muted" style="display:block;margin-bottom:8px;font-size:11px;">"This certificate is proudly presented to"</small>
              <label class="adj-check-label" style="margin-bottom:8px;">
                <input type="checkbox" id="adj_show_subtitle" class="adj-input" ${cfg.show_subtitle ? 'checked' : ''}>
                <span>Cetak teks pengantar secara otomatis</span>
              </label>
              <div class="cert-callout-accent">
                <span style="flex-shrink:0;margin-top:1px;">${ICON.info}</span>
                <span><b>Catatan:</b> Jangan centang opsi ini bila gambar template latar Anda sudah memiliki teks pengantar tercetak agar teks tidak dobel / bertumpuk.</span>
              </div>
              <div style="display:grid;grid-template-columns:1fr 1fr;gap:8px;">
                <div>
                  <label class="adj-field-label">Posisi Vertikal Y:</label>
                  <input type="number" id="adj_sub_y" value="${cfg.subtitle?.y ?? 219.6}" step="1" min="100" max="400" class="adj-input">
                </div>
                <div>
                  <label class="adj-field-label">Ukuran Font (pt):</label>
                  <input type="number" id="adj_sub_size" value="${cfg.subtitle?.size ?? 15}" step="0.5" min="9" max="24" class="adj-input">
                </div>
              </div>
            </div>

            <!-- 3. Nama Peserta -->
            <div class="adj-section-card">
              <b class="adj-section-title">3. Nama Peserta</b>
              <div style="display:grid;grid-template-columns:1fr 1fr;gap:8px;">
                <div>
                  <label class="adj-field-label">Posisi Vertikal Y:</label>
                  <input type="number" id="adj_nama_y" value="${cfg.nama?.y ?? 252.0}" step="1" min="150" max="450" class="adj-input">
                </div>
                <div>
                  <label class="adj-field-label">Ukuran Font (pt):</label>
                  <input type="number" id="adj_nama_size" value="${cfg.nama?.size ?? 28}" step="0.5" min="14" max="44" class="adj-input">
                </div>
              </div>
            </div>

            <!-- 4. NID & Instansi -->
            <div class="adj-section-card">
              <b class="adj-section-title">4. NID &amp; Instansi / Perusahaan</b>
              <div style="display:grid;grid-template-columns:1fr 1fr;gap:8px;margin-bottom:6px;">
                <div>
                  <label class="adj-field-label">Posisi Y NID:</label>
                  <input type="number" id="adj_nid_y" value="${cfg.nid?.y ?? 273.0}" step="1" min="180" max="480" class="adj-input">
                </div>
                <div>
                  <label class="adj-field-label">Posisi Y Instansi:</label>
                  <input type="number" id="adj_instansi_y" value="${cfg.instansi?.y ?? 285.0}" step="1" min="180" max="490" class="adj-input">
                </div>
              </div>
              <div>
                <label class="adj-field-label">Ukuran Font NID (pt):</label>
                <input type="number" id="adj_nid_size" value="${cfg.nid?.size ?? 13.5}" step="0.5" min="8" max="20" class="adj-input" style="width:50%;">
              </div>
            </div>

            <!-- 5. Kalimat Pengakuan (Recognition) -->
            <div class="adj-section-card">
              <b class="adj-section-title" style="margin-bottom:4px;">5. Kalimat Pengakuan (Recognition)</b>
              <small class="muted" style="display:block;margin-bottom:8px;font-size:11px;">"In recognition of the successful completion of the:"</small>
              <div style="display:grid;grid-template-columns:1fr 1fr;gap:8px;">
                <div>
                  <label class="adj-field-label">Posisi Vertikal Y:</label>
                  <input type="number" id="adj_rec_y" value="${cfg.recognition?.y ?? 300.0}" step="1" min="200" max="500" class="adj-input">
                </div>
                <div>
                  <label class="adj-field-label">Ukuran Font (pt):</label>
                  <input type="number" id="adj_rec_size" value="${cfg.recognition?.size ?? 13.5}" step="0.5" min="9" max="22" class="adj-input">
                </div>
              </div>
            </div>

            <!-- 6. Judul Pelatihan -->
            <div class="adj-section-card">
              <b class="adj-section-title">6. Judul Pelatihan</b>
              <div style="display:grid;grid-template-columns:1fr 1fr;gap:8px;">
                <div>
                  <label class="adj-field-label">Posisi Vertikal Y:</label>
                  <input type="number" id="adj_judul_y" value="${cfg.judul?.y ?? 330.0}" step="1" min="220" max="520" class="adj-input">
                </div>
                <div>
                  <label class="adj-field-label">Ukuran Font (pt):</label>
                  <input type="number" id="adj_judul_size" value="${cfg.judul?.size ?? 21.0}" step="0.5" min="12" max="36" class="adj-input">
                </div>
              </div>
            </div>

            <!-- 7. Penyelenggara & Tanggal Pelaksanaan -->
            <div class="adj-section-card">
              <b class="adj-section-title">7. Penyelenggara &amp; Tanggal Pelaksanaan</b>
              <div style="display:grid;grid-template-columns:1fr 1fr;gap:8px;margin-bottom:6px;">
                <div>
                  <label class="adj-field-label">Y Divisi TDC:</label>
                  <input type="number" id="adj_peny_div_y" value="${cfg.penyelenggara_div?.y ?? 352.0}" step="1" min="250" max="540" class="adj-input">
                </div>
                <div>
                  <label class="adj-field-label">Y PT PLN NPS:</label>
                  <input type="number" id="adj_peny_corp_y" value="${cfg.penyelenggara_corp?.y ?? 368.0}" step="1" min="260" max="550" class="adj-input">
                </div>
              </div>
              <div>
                <label class="adj-field-label">Y Tanggal Pelaksanaan (Held on):</label>
                <input type="number" id="adj_pelaksanaan_y" value="${cfg.pelaksanaan?.y ?? 385.0}" step="1" min="270" max="560" class="adj-input" style="width:50%;">
              </div>
            </div>

            <!-- 8. Kota & Tanggal Terbit -->
            <div class="adj-section-card">
              <b class="adj-section-title">8. Kota &amp; Tanggal Terbit</b>
              <div style="display:grid;grid-template-columns:1fr 1fr;gap:8px;margin-bottom:6px;">
                <div>
                  <label class="adj-field-label">Posisi X:</label>
                  <input type="number" id="adj_kota_x" value="${cfg.kota_tgl?.x ?? 710.0}" step="1" min="300" max="820" class="adj-input">
                </div>
                <div>
                  <label class="adj-field-label">Posisi Y:</label>
                  <input type="number" id="adj_kota_y" value="${cfg.kota_tgl?.y ?? 445.0}" step="1" min="350" max="585" class="adj-input">
                </div>
              </div>
              <div style="display:grid;grid-template-columns:1fr 1fr;gap:8px;">
                <div>
                  <label class="adj-field-label">Ukuran Font (pt):</label>
                  <input type="number" id="adj_kota_size" value="${cfg.kota_tgl?.size ?? 11}" step="0.5" min="7" max="18" class="adj-input">
                </div>
                <div>
                  <label class="adj-field-label">Rata Teks:</label>
                  <select id="adj_kota_align" class="adj-input">
                    <option value="right" ${cfg.kota_tgl?.align === 'right' ? 'selected' : ''}>Kanan (Right)</option>
                    <option value="center" ${cfg.kota_tgl?.align === 'center' ? 'selected' : ''}>Tengah (Center)</option>
                    <option value="left" ${cfg.kota_tgl?.align === 'left' ? 'selected' : ''}>Kiri (Left)</option>
                  </select>
                </div>
              </div>
            </div>

            <!-- 9. Penandatangan (Atasan) -->
            <div class="adj-section-card">
              <b class="adj-section-title">9. Penandatangan (Atasan)</b>
              <label class="adj-check-label" style="margin-bottom:8px;">
                <input type="checkbox" id="adj_show_signer" class="adj-input" ${cfg.show_signer !== false ? 'checked' : ''}>
                <span>Cetak teks nama &amp; jabatan penandatangan (Nonaktifkan bila sudah tercetak pada gambar template)</span>
              </label>
              <div style="display:grid;grid-template-columns:1fr 1fr 1fr;gap:6px;margin-bottom:8px;">
                <div>
                  <label class="adj-field-label">Y Nama:</label>
                  <input type="number" id="adj_signer_nama_y" value="${cfg.signer?.y_nama ?? 455.0}" step="1" min="380" max="580" class="adj-input">
                </div>
                <div>
                  <label class="adj-field-label">Y Jabatan:</label>
                  <input type="number" id="adj_signer_jabatan_y" value="${cfg.signer?.y_jabatan ?? 472.0}" step="1" min="390" max="585" class="adj-input">
                </div>
                <div>
                  <label class="adj-field-label">Y Unit:</label>
                  <input type="number" id="adj_signer_unit_y" value="${cfg.signer?.y_unit ?? 485.0}" step="1" min="400" max="590" class="adj-input">
                </div>
              </div>
              <label class="adj-check-label" style="margin-top:6px;">
                <input type="checkbox" id="adj_cover_box" class="adj-input" ${cfg.cover_signer_box ? 'checked' : ''}>
                <span>Tutupi latar penandatangan dengan kotak putih</span>
              </label>
            </div>

            <!-- 10. QR Code Verifikasi Keaslian -->
            <div class="adj-section-card">
              <b class="adj-section-title">10. QR Code Verifikasi Keaslian Resmi</b>
              <label class="adj-check-label" style="margin-bottom:8px;">
                <input type="checkbox" id="adj_show_qr" class="adj-input" ${cfg.show_qr !== false ? 'checked' : ''}>
                <span>Tampilkan QR Code Verifikasi pada Sertifikat</span>
              </label>
              <label class="adj-check-label" style="margin-bottom:8px;">
                <input type="checkbox" id="adj_qr_with_logo" class="adj-input" ${(cfg.qr_with_logo ?? cfg.qr_code?.with_logo) !== false ? 'checked' : ''}>
                <span>Sematkan Logo TDC PLN di tengah QR Code (ERROR_CORRECT_H · 30% toleransi)</span>
              </label>
              <div style="display:grid;grid-template-columns:1fr 1fr;gap:8px;margin-bottom:6px;">
                <div>
                  <label class="adj-field-label">Posisi X (pt):</label>
                  <input type="number" id="adj_qr_x" value="${cfg.qr_code?.x ?? 75.0}" step="1" min="10" max="800" class="adj-input">
                </div>
                <div>
                  <label class="adj-field-label">Posisi Y (pt):</label>
                  <input type="number" id="adj_qr_y" value="${cfg.qr_code?.y ?? 475.0}" step="1" min="20" max="550" class="adj-input">
                </div>
              </div>
              <div style="display:grid;grid-template-columns:1fr 1fr;gap:8px;">
                <div>
                  <label class="adj-field-label">Ukuran QR (pt):</label>
                  <input type="number" id="adj_qr_size" value="${cfg.qr_code?.size ?? 62.0}" step="1" min="30" max="150" class="adj-input">
                </div>
                <div>
                  <label class="adj-field-label">Label Bawah QR:</label>
                  <input type="text" id="adj_qr_caption" value="${esc(cfg.qr_code?.caption ?? 'Scan Verifikasi')}" class="adj-input">
                </div>
              </div>
            </div>

          </div>
        </div>

        <!-- FOOTER MODAL: RESET & SIMPAN -->
        <div class="adj-modal-foot">
          <button type="button" class="btn btn-outline btn-sm btn-info-outline inline-svg-gap" id="btnAutoDetectLayoutAi" data-action="resetLayoutToBaseline" style="font-weight:600;">
            ${ICON.sparkles}<span>Deteksi Otomatis Sesuai Desain Ini</span>
          </button>
          <div style="display:flex;gap:8px;">
            <button type="button" class="btn btn-primary inline-svg-gap" id="btnSaveTemplateLayout" data-action="saveTemplateLayout">
              ${ICON.save}<span>Simpan Tata Letak Template</span>
            </button>
          </div>
        </div>
      </div>
    `;

    openModal(modalHtml, {
      wide: true,
      label: `Atur Tata Letak: ${nama}`,
      onClose: () => {
        if (currentAdjusterBlobUrl) {
          URL.revokeObjectURL(currentAdjusterBlobUrl);
          currentAdjusterBlobUrl = null;
        }
        currentAdjusterTemplateId = null;
        currentAdjusterLoadedConfig = null;
      }
    });

    const container = byId('adjusterControlsContainer');
    if (container) {
      container.querySelectorAll('.adj-input').forEach((inp) => {
        inp.addEventListener('input', () => {
          triggerAdjusterDebounce();
        });
        inp.addEventListener('change', () => {
          triggerAdjusterDebounce(true);
        });
      });
    }

  } catch (err) {
    toast.err(err.message, 'Gagal Memuat Konfigurasi Layout');
  }
}

function collectAdjusterLayoutFromForm() {
  const base = currentAdjusterLoadedConfig ? JSON.parse(JSON.stringify(currentAdjusterLoadedConfig)) : JSON.parse(JSON.stringify(DEFAULT_BASELINE_LAYOUT));
  const getF = (id, def) => {
    const el = byId(id);
    if (!el) return def;
    const v = parseFloat(el.value);
    return isNaN(v) ? def : v;
  };
  const getS = (id, def) => {
    const el = byId(id);
    return el ? el.value : def;
  };

  return {
    ...base,
    nomor: {
      ...(base.nomor || {}),
      x: getF('adj_nomor_x', base.nomor?.x ?? 420.96),
      y: getF('adj_nomor_y', base.nomor?.y ?? 155.0),
      size: getF('adj_nomor_size', base.nomor?.size ?? 11.5),
      align: getS('adj_nomor_align', base.nomor?.align ?? 'center'),
    },
    cover_nomor_box: !!(byId('adj_cover_nomor')?.checked),
    cover_nomor_rect: base.cover_nomor_rect || { x1: 330.0, y1: 144.0, x2: 512.0, y2: 159.0 },
    show_subtitle: !!(byId('adj_show_subtitle')?.checked),
    subtitle: {
      ...(base.subtitle || {}),
      y: getF('adj_sub_y', base.subtitle?.y ?? 219.6),
      size: getF('adj_sub_size', base.subtitle?.size ?? 15.0),
    },
    nama: {
      ...(base.nama || {}),
      y: getF('adj_nama_y', base.nama?.y ?? 252.0),
      size: getF('adj_nama_size', base.nama?.size ?? 28.0),
    },
    nid: {
      ...(base.nid || {}),
      y: getF('adj_nid_y', base.nid?.y ?? 273.0),
      size: getF('adj_nid_size', base.nid?.size ?? 13.5),
    },
    instansi: {
      ...(base.instansi || {}),
      y: getF('adj_instansi_y', base.instansi?.y ?? 285.0),
      size: getF('adj_nid_size', base.instansi?.size ?? 13.0),
    },
    recognition: {
      ...(base.recognition || {}),
      y: getF('adj_rec_y', base.recognition?.y ?? 300.0),
      size: getF('adj_rec_size', base.recognition?.size ?? 13.5),
    },
    judul: {
      ...(base.judul || {}),
      y: getF('adj_judul_y', base.judul?.y ?? 330.0),
      size: getF('adj_judul_size', base.judul?.size ?? 21.0),
    },
    penyelenggara_div: {
      ...(base.penyelenggara_div || {}),
      y: getF('adj_peny_div_y', base.penyelenggara_div?.y ?? 352.0),
      size: base.penyelenggara_div?.size ?? 13.5,
    },
    penyelenggara_corp: {
      ...(base.penyelenggara_corp || {}),
      y: getF('adj_peny_corp_y', base.penyelenggara_corp?.y ?? 368.0),
      size: base.penyelenggara_corp?.size ?? 13.5,
    },
    pelaksanaan: {
      ...(base.pelaksanaan || {}),
      y: getF('adj_pelaksanaan_y', base.pelaksanaan?.y ?? 385.0),
      size: base.pelaksanaan?.size ?? 13.5,
    },
    kota_tgl: {
      ...(base.kota_tgl || {}),
      x: getF('adj_kota_x', base.kota_tgl?.x ?? 710.0),
      y: getF('adj_kota_y', base.kota_tgl?.y ?? 445.0),
      size: getF('adj_kota_size', base.kota_tgl?.size ?? 11.0),
      align: getS('adj_kota_align', base.kota_tgl?.align ?? 'right'),
    },
    signer: {
      ...(base.signer || {}),
      y_nama: getF('adj_signer_nama_y', base.signer?.y_nama ?? 455.0),
      y_jabatan: getF('adj_signer_jabatan_y', base.signer?.y_jabatan ?? 472.0),
      y_unit: getF('adj_signer_unit_y', base.signer?.y_unit ?? 485.0),
      size_nama: base.signer?.size_nama ?? 13.0,
      size_jabatan: base.signer?.size_jabatan ?? 10.5,
      size_unit: base.signer?.size_unit ?? 10.5,
      align: base.signer?.align ?? 'center',
    },
    show_signer: !!(byId('adj_show_signer')?.checked),
    cover_signer_box: !!(byId('adj_cover_box')?.checked),
    show_qr: !!(byId('adj_show_qr')?.checked),
    qr_with_logo: byId('adj_qr_with_logo') ? !!(byId('adj_qr_with_logo').checked) : true,
    qr_code: {
      ...(base.qr_code || {}),
      x: getF('adj_qr_x', base.qr_code?.x ?? 75.0),
      y: getF('adj_qr_y', base.qr_code?.y ?? 475.0),
      size: getF('adj_qr_size', base.qr_code?.size ?? 62.0),
      caption: getS('adj_qr_caption', base.qr_code?.caption ?? 'Scan Verifikasi'),
      show_caption: true,
      with_logo: byId('adj_qr_with_logo') ? !!(byId('adj_qr_with_logo').checked) : true,
    },
  };
}

function triggerAdjusterDebounce(immediate = false) {
  if (adjusterDebounceTimer) {
    clearTimeout(adjusterDebounceTimer);
    adjusterDebounceTimer = null;
  }
  const statusEl = byId('adjusterLiveStatus');
  if (statusEl) statusEl.innerHTML = '<span class="il-spinner" style="width:11px;height:11px;"></span><span>Memperbarui pratinjau...</span>';

  if (immediate) {
    refreshAdjusterPreview();
  } else {
    adjusterDebounceTimer = setTimeout(() => {
      refreshAdjusterPreview();
    }, 400);
  }
}

async function refreshAdjusterPreview() {
  if (!currentAdjusterTemplateId) return;
  const layout = collectAdjusterLayoutFromForm();

  try {
    const res = await api.post(`/api/sertifikat-eksternal/template-desain/${currentAdjusterTemplateId}/preview-pdf`, { layout }, { raw: true });
    const blob = await res.blob();
    if (currentAdjusterBlobUrl) {
      URL.revokeObjectURL(currentAdjusterBlobUrl);
    }
    currentAdjusterBlobUrl = URL.createObjectURL(blob);
    const iframe = byId('layoutAdjusterIframe');
    if (iframe) {
      iframe.src = currentAdjusterBlobUrl + '#toolbar=0&navpanes=0';
    }
    const statusEl = byId('adjusterLiveStatus');
    if (statusEl) statusEl.innerHTML = `${ICON.checkCircle}<span>Pratinjau diperbarui</span>`;
  } catch (err) {
    const statusEl = byId('adjusterLiveStatus');
    if (statusEl) statusEl.innerHTML = `${ICON.alertTriangle}<span>Gagal memperbarui: ${esc(err.message)}</span>`;
  }
}

async function saveTemplateLayout() {
  if (!currentAdjusterTemplateId) return;
  const layout = collectAdjusterLayoutFromForm();
  const btn = byId('btnSaveTemplateLayout');
  const origText = btn ? btn.innerHTML : '';
  if (btn) {
    btn.disabled = true;
    btn.innerHTML = '<span class="il-spinner" style="width:14px;height:14px;vertical-align:middle;margin-right:6px;"></span> Menyimpan...';
  }

  try {
    toast.info('Menyimpan konfigurasi tata letak template...', 'Simpan Tata Letak');
    const res = await api.put(`/api/sertifikat-eksternal/template-desain/${currentAdjusterTemplateId}/layout`, layout);
    if (res?.data?.layout_config) {
      currentAdjusterLoadedConfig = JSON.parse(JSON.stringify(res.data.layout_config));
    }
    toast.ok('Tata letak teks berhasil disimpan dan diterapkan khusus untuk template ini!', 'Berhasil Disimpan');
    await loadTemplateOptions();
  } catch (err) {
    toast.err(err.message, 'Gagal Menyimpan Tata Letak');
  } finally {
    if (btn) {
      btn.disabled = false;
      btn.innerHTML = origText;
    }
  }
}

async function resetLayoutToBaseline() {
  let cfg = DEFAULT_BASELINE_LAYOUT;
  let aiMsg = 'Tata letak berhasil dideteksi dan disesuaikan secara otomatis untuk template ini!';
  let aiUsed = false;
  const btn = byId('btnAutoDetectLayoutAi');
  const origHtml = btn ? btn.innerHTML : '';
  if (btn) {
    btn.disabled = true;
    btn.innerHTML = '<span class="il-spinner" style="width:12px;height:12px;vertical-align:middle;margin-right:4px;"></span> Menganalisis dengan AI...';
  }

  if (currentAdjusterTemplateId) {
    try {
      const keyVal = getPersonalGeminiApiKey();
      toast.info(
        keyVal
          ? 'Menganalisis gambar template dengan Gemini AI Vision (API Key Anda) + verifikasi piksel...'
          : 'Menganalisis gambar template dengan deteksi visual piksel...',
        'Deteksi Otomatis'
      );
      const fd = new FormData();
      if (keyVal) {
        fd.append('gemini_api_key', keyVal);
      }
      const res = await api.upload(`/api/sertifikat-eksternal/template-desain/${currentAdjusterTemplateId}/auto-layout`, fd);
      if (res?.data?.layout_config) {
        cfg = res.data.layout_config;
        currentAdjusterLoadedConfig = JSON.parse(JSON.stringify(cfg));
      }
      if (res?.data?.ai_message) {
        aiMsg = res.data.ai_message;
      }
      aiUsed = Boolean(res?.data?.ai_used);
    } catch (_) {}
  }
  if (btn) {
    btn.disabled = false;
    btn.innerHTML = origHtml;
  }

  const setV = (id, v) => { const el = byId(id); if (el) el.value = v; };

  setV('adj_nomor_x', cfg.nomor.x);
  setV('adj_nomor_y', cfg.nomor.y);
  setV('adj_nomor_size', cfg.nomor.size);
  setV('adj_nomor_align', cfg.nomor.align);

  setV('adj_sub_y', cfg.subtitle.y);
  setV('adj_sub_size', cfg.subtitle.size);

  setV('adj_nama_y', cfg.nama.y);
  setV('adj_nama_size', cfg.nama.size);

  setV('adj_nid_y', cfg.nid.y);
  setV('adj_nid_size', cfg.nid.size);
  setV('adj_instansi_y', cfg.instansi.y);

  setV('adj_rec_y', cfg.recognition.y);
  setV('adj_rec_size', cfg.recognition.size);

  setV('adj_judul_y', cfg.judul.y);
  setV('adj_judul_size', cfg.judul.size);

  setV('adj_peny_div_y', cfg.penyelenggara_div.y);
  setV('adj_peny_corp_y', cfg.penyelenggara_corp.y);
  setV('adj_pelaksanaan_y', cfg.pelaksanaan.y);

  setV('adj_kota_x', cfg.kota_tgl.x);
  setV('adj_kota_y', cfg.kota_tgl.y);
  setV('adj_kota_size', cfg.kota_tgl.size);
  setV('adj_kota_align', cfg.kota_tgl.align);

  setV('adj_signer_nama_y', cfg.signer.y_nama);
  setV('adj_signer_jabatan_y', cfg.signer.y_jabatan);
  setV('adj_signer_unit_y', cfg.signer.y_unit);

  const chkCoverNomor = byId('adj_cover_nomor');
  if (chkCoverNomor) chkCoverNomor.checked = Boolean(cfg.cover_nomor_box);

  const chkShowSub = byId('adj_show_subtitle');
  if (chkShowSub) chkShowSub.checked = !!cfg.show_subtitle;

  const chkShowSigner = byId('adj_show_signer');
  if (chkShowSigner) chkShowSigner.checked = cfg.show_signer !== false;

  const chk = byId('adj_cover_box');
  if (chk) chk.checked = Boolean(cfg.cover_signer_box);

  const chkQrLogo = byId('adj_qr_with_logo');
  if (chkQrLogo) chkQrLogo.checked = (cfg.qr_with_logo ?? cfg.qr_code?.with_logo) !== false;

  triggerAdjusterDebounce(true);
  await loadTemplateOptions();
  toast.ok(aiMsg, aiUsed ? 'Gemini AI Vision Selesai' : 'Deteksi Selesai');
}
