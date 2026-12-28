/* ============================================================================
 * KATEGORI        : FRONTEND FITUR - SERTIFIKAT EKSTERNAL & GENERATOR STUDIO
 * FUNGSI          : Penerbitan sertifikat satuan/massal (mapper kolom & TTD HD),
 *                   manajemen katalog template desain, BYOK Gemini, dan tabel terbit.
 * CARI            : [CARI: sertifikat eksternal, generate sertifikat, mapper kolom xlsx, galeri template, byok gemini]
 * TITIK UBAH UTAMA: initSertifikatEksternal, handleSingleGenerate, parseUploadedBulkFile, handleBulkGenerate, loadExternalCertificates, submitUploadTemplate, openLayoutAdjusterModal
 * ============================================================================ */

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
import { openModal, closeModal, isModalOpen, confirmDialog, withBusy } from '../ui/modal.js';
import { openCertLayoutStudio } from './cert_layout_editor.js';
import { downscaleSignatureFile } from './cert_layout_math.js';
import { toast } from '../ui/toast.js';
import { pagerHtml, emptyRow } from '../ui/table.js';
import { statusPill, sisaBar } from '../ui/charts.js';
import { ICON, svgIcon } from '../ui/icons.js';
import { esc, byId, $$ } from '../utils/html.js';
import { fmtDate, todayWib, toIsoDate } from '../utils/date.js';
import { openPdfCanvasModal } from './pdf.js';

const DEFAULT_TEMPLATE_CATEGORIES = [
  'Umum / Korporat',
  'K3 & Keselamatan',
  'Pelatihan Teknis',
  'Kompetensi & Sertifikasi',
  'Kepemimpinan',
];

let extState = {
  items: [],
  kpi: {
    total_sertifikat: 0,
    total_peserta: 0,
    total_instansi: 0,
    total_aktif: 0,
    total_always_active: 0,
    total_warning: 0,
    total_expired: 0,
    total_no_pdf: 0,
  },
  filterOptions: { judul: [], instansi: [], tahun: [] },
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
  bulkHeaders: [],
  bulkRawRows: [],
  bulkMapping: {},
  bulkFilename: '',
  bulkSubmitting: false,
  singleSigId: null,
  singleSigBlobUrl: null,
  bulkSigId: null,
  bulkSigBlobUrl: null,
  editSigId: null,
  editSigBlobUrl: null,
  selectedIds: new Set(),
  masterOptions: [],
  jabatanOptions: [],
  personModal: null,
  demoteModal: null,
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
        const srcLabel = res.source === 'user_input'
          ? 'Browser Session'
          : (res.source === 'database' ? 'Database Global (Admin)' : 'Server .env');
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

function installBulkCertDropzone() {
  const bdz = byId('bulkCertDropZone');
  if (!bdz || bdz.dataset.ready) return;
  bdz.dataset.ready = '1';
  ['dragover', 'dragleave', 'drop'].forEach((ev) => bdz.addEventListener(ev, (e) => {
    e.preventDefault();
    bdz.classList.toggle('drag', ev === 'dragover');
    if (ev === 'drop' && e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files.length) {
      const dropped = Array.from(e.dataTransfer.files).find((f) => /\.(xlsx|csv)$/i.test(f.name));
      if (!dropped) {
        toast.warn('Pilih berkas Excel (.xlsx) atau CSV (.csv).', 'Format Tidak Didukung');
        return;
      }
      parseUploadedBulkFile(dropped);
    }
  }));
}

function switchGenTab(el) {
  const tab = el.dataset.tab || 'single';
  $$('.gen-tab-btn').forEach((b) => b.classList.toggle('active', b.dataset.tab === tab));
  const pSingle = byId('panelGenSingle');
  const pBulk = byId('panelGenBulk');
  if (pSingle) pSingle.hidden = tab !== 'single';
  if (pBulk) pBulk.hidden = tab !== 'bulk';
  if (tab === 'bulk') installBulkCertDropzone();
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

async function downloadExcelTemplate() {
  const bulkKat = byId('genBulkKategori')?.value || 'EKSTERNAL';
  try {
    const res = await api.get(
      `/api/sertifikat-eksternal/template-excel?kategori=${encodeURIComponent(bulkKat)}`,
      { raw: true }
    );
    const blob = await res.blob();
    const fallbackName = bulkKat === 'INTERNAL_PELATIHAN'
      ? 'template_pelatihan_internal_pln_tdc.xlsx'
      : 'template_peserta_eksternal_pln_tdc.xlsx';
    const fname = filenameFromDisposition(res.headers.get('content-disposition'), fallbackName);
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = fname;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 10000);
    toast.ok('Template Excel (.xlsx) dengan penanda Wajib & Opsional berhasil diunduh.', 'Unduh Template Excel');
  } catch (e) {
    toast.err(e.message, 'Gagal Unduh Template Excel');
  }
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

function setExtKategoriFilter(el) {
  const kat = String(el?.dataset?.kategori || '').toUpperCase();
  state.extKategoriFilter = (kat === 'SERTIFIKASI' || kat === 'PELATIHAN') ? kat : '';
  extState.page = 1;
  extState.selectedIds.clear();
  syncExtKategoriChrome();
  loadExternalCertificates();
}

function syncExtKategoriChrome() {
  const kat = String(state.extKategoriFilter || '').toUpperCase();
  $$('.ext-kat-btn').forEach((b) => {
    const bk = String(b.dataset.kategori || '').toUpperCase();
    b.classList.toggle('active', bk === kat);
  });
  const tagEl = byId('extContextTag');
  const descEl = byId('extContextDesc');
  const titleEl = byId('pageTitle');
  const isExtView = byId('view-sertifikatEksternal')?.classList.contains('active');
  if (tagEl && descEl) {
    if (kat === 'SERTIFIKASI') {
      tagEl.textContent = 'SERTIFIKAT SERTIFIKASI · EKSTERNAL';
      descEl.textContent = 'Arsip sertifikat sertifikasi kompetensi, lisensi K3/BNSP/DJK, dan penunjukan peserta eksternal atau non-master.';
      if (titleEl && isExtView) titleEl.textContent = 'Sertifikat Sertifikasi · Eksternal';
    } else if (kat === 'PELATIHAN') {
      tagEl.textContent = 'SERTIFIKAT PELATIHAN · EKSTERNAL';
      descEl.textContent = 'Arsip sertifikat pelatihan, diklat, workshop, seminar, dan program pengembangan peserta eksternal atau non-master.';
      if (titleEl && isExtView) titleEl.textContent = 'Sertifikat Pelatihan · Eksternal';
    } else {
      tagEl.textContent = 'DATA SERTIFIKAT EKSTERNAL';
      descEl.textContent = 'Daftar dan pemantauan seluruh sertifikat sertifikasi & pelatihan peserta eksternal resmi PLN NPS & Danantara Indonesia.';
      if (titleEl && isExtView) titleEl.textContent = 'Sertifikat Eksternal';
    }
  }
  const ddSert = byId('nav-dropdown-sertifikat');
  const btnSert = byId('nav-btn-sertifikat');
  const navSertExt = byId('nav-sertifikatEksternal');
  const ddPel = byId('nav-dropdown-pelatihan');
  const btnPel = byId('nav-btn-pelatihan');
  const navPelExt = byId('nav-pelatihanEksternal');
  if (isExtView) {
    if (navSertExt) navSertExt.classList.toggle('active', kat !== 'PELATIHAN');
    if (navPelExt) navPelExt.classList.toggle('active', kat === 'PELATIHAN');
    if (btnSert) btnSert.classList.toggle('active-parent', kat !== 'PELATIHAN');
    if (btnPel) btnPel.classList.toggle('active-parent', kat === 'PELATIHAN');
    if (ddSert && kat !== 'PELATIHAN') ddSert.classList.add('open');
    if (ddPel && kat === 'PELATIHAN') ddPel.classList.add('open');
  }
}

function resetExtFilter() {
  const s = byId('extSearch'); if (s) s.value = '';
  const j = byId('extJudulFilter'); if (j) j.value = '';
  const i = byId('extInstansiFilter'); if (i) i.value = '';
  const st = byId('extStatusFilter'); if (st) st.value = '';
  const y = byId('extYearFilter'); if (y) y.value = '';
  const src = byId('extSourceFilter'); if (src) src.value = '';
  extState.page = 1;
  loadExternalCertificates();
}

let lastCertSummaryModal = null;

function backToCertSummary() {
  if (lastCertSummaryModal) {
    openModal(lastCertSummaryModal.html, { label: lastCertSummaryModal.label });
  } else {
    closeModal();
  }
}

async function previewExtPdf(el) {
  const id = el.dataset.id;
  const cat = el.dataset.cat || 'EKSTERNAL';
  const fromSummary = el.dataset.fromSummary === '1';
  if (!id) return;
  await showCertificatePdfModal(id, cat, fromSummary);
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
  const ok = await confirmDialog(
    `Pulihkan status aktif sertifikat milik <b>${esc(nama)}</b>? Halaman verifikasi QR akan kembali berstatus terverifikasi.`,
    {
      title: 'Pulihkan Keaslian Sertifikat',
      confirmLabel: 'Ya, Pulihkan',
    },
  );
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
  const ok = await confirmDialog(
    `Apakah Anda yakin ingin menghapus sertifikat untuk <b>${esc(nama)}</b>? Data dokumen PDF yang tersimpan akan dihapus secara permanen.`,
    {
      title: 'Hapus Sertifikat Eksternal',
      confirmLabel: 'Ya, Hapus',
      danger: true,
    },
  );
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
    const sourceOrigin = byId('extSourceFilter')?.value || '';
    const kat = String(state.extKategoriFilter || '').toUpperCase();

    const params = new URLSearchParams();
    if (q) params.set('q', q);
    if (judul) params.set('judul', judul);
    if (instansi) params.set('instansi', instansi);
    if (status) params.set('status', status);
    if (tahun) params.set('tahun', tahun);
    if (sourceOrigin) params.set('source_origin', sourceOrigin);
    if (kat) params.set('kategori', kat);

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

/** Daftarkan view sertifikatEksternal/generateSertifikat dan seluruh handler generate, TTD, serta template. */
export function initSertifikatEksternal() {
  window.switchExtSubMenu = switchExtSubMenu;
  window.addEventListener('tdc:ext-kategori-change', () => {
    extState.page = 1;
    extState.selectedIds.clear();
    syncExtKategoriChrome();
  });
  registerView('sertifikatEksternal', () => {
    syncExtKategoriChrome();
    loadExternalCertificates();
  });
  registerView('generateSertifikat', () => {
    syncGeminiApiKeyUi();
    populatePegawaiDatalist();
    onGenSingleKategoriChange();
    switchGenMenu(currentGenMenu || 'penerbitan');
    loadTemplateOptions();
    installBulkCertDropzone();
  });

  const singleTplSel = byId('genSingleTemplateId');
  if (singleTplSel) {
    singleTplSel.addEventListener('change', updateSingleTemplateMeta);
  }
  const bulkTplSel = byId('bulkDefaultTemplateId');
  if (bulkTplSel) {
    bulkTplSel.addEventListener('change', updateBulkTemplateMeta);
  }
  const bulkKatSel = byId('genBulkKategori');
  if (bulkKatSel) {
    bulkKatSel.addEventListener('change', () => {
      if (extState.bulkRawRows && extState.bulkRawRows.length > 0) {
        renderBulkMappingPanel();
        rebuildBulkRowsFromMapping();
      }
    });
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
    setExtKategoriFilter,
    onGenSingleKategoriChange,
    onToggleSingleIncludeInstansi,
    onPickInternalPegawai,
    gotoPelatihanFromCert,
    openEditExtModal,
    submitEditExtCert,
    switchGenTab,
    autoGenNomor,
    submitSingleGenerate,
    previewSingleLive,
    resetSingleForm,
    downloadExcelTemplate,
    downloadCsvTemplate,
    onBulkFileChange,
    onBulkMappingChange,
    submitBulkGenerate,
    onSingleSigFileChange,
    clearSingleSig,
    onBulkSigFileChange,
    clearBulkSig,
    onEditSigFileChange,
    clearEditSig,
    filterExtCertificates,
    resetExtFilter,
    previewExtPdf,
    backToCertSummary,
    downloadExtPdf,
    revokeExtCert,
    submitRevokeExtCert,
    openExtBulkRevokeModal,
    submitExtBulkRevoke,
    confirmExtBulkDelete,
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
    saveExtGeminiKey,
    testGeminiApiKey,
    clearExtGeminiKey,
    toggleExtGeminiKeyVis,
    openVerifyPage,
    toggleExtRowSelect,
    toggleExtSelectAll,
    clearExtSelection,
    openExtPersonModal,
    toggleExtPersonItem,
    toggleExtPersonSelectAll,
    onExtPersonTargetModeChange,
    onExtPersonCreatePegawaiToggle,
    onExtPersonNidInput,
    searchExtPersonPegawai,
    pickExtPersonPegawai,
    applyExtPersonAction,
    openExtBulkEditModal,
    submitExtBulkEdit,
    openExtBulkReclassifyModal,
    onExtBulkTargetTypeChange,
    onExtBulkCreatePegawaiToggle,
    searchExtBulkPegawai,
    pickExtBulkPegawai,
    submitExtBulkReclassify,
    onEditExtKlasifikasiChange,
    onEditExtCreatePegawaiToggle,
    searchEditExtPegawai,
    pickEditExtPegawai,
    openDemoteFromInternalModal,
    searchDemotePegawai,
    pickDemotePegawai,
    toggleDemoteItem,
    submitDemoteFromInternal,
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

  const includeInst = Boolean(byId('genSingleIncludeInstansi')?.checked);
  const instInput = byId('genSingleInstansi');
  if (instInput) {
    instInput.disabled = !includeInst;
    if (isInternal && includeInst && (!instInput.value || instInput.value === 'Eksternal')) {
      instInput.value = 'PT PLN Nusantara Power Services';
    }
  }
}

function onToggleSingleIncludeInstansi(el) {
  const checked = Boolean(el?.checked);
  const instInput = byId('genSingleInstansi');
  if (!instInput) return;
  instInput.disabled = !checked;
  if (!checked) {
    instInput.value = '';
    instInput.placeholder = 'Nonaktif — centang di atas jika ingin dicetak';
  } else {
    instInput.placeholder = 'Contoh: PT PLN Nusantara Power Services (OM)';
    const kat = byId('genSingleKategori')?.value || 'EKSTERNAL';
    if (kat === 'INTERNAL_PELATIHAN' && !instInput.value.trim()) {
      const matched = findMatchedPegawai(byId('genSingleNid')?.value || byId('genSinglePegawaiSearch')?.value || '');
      if (matched) {
        instInput.value = matched.unit
          ? `PT PLN Nusantara Power Services (${matched.unit})`
          : 'PT PLN Nusantara Power Services';
      }
    }
    instInput.focus();
  }
}

function onPickInternalPegawai(el) {
  const val = (el?.value || '').trim();
  const matched = findMatchedPegawai(val);
  if (!matched) return;
  if (byId('genSingleNid')) byId('genSingleNid').value = matched.nid || '';
  if (byId('genSingleNama')) byId('genSingleNama').value = matched.nama || '';
  if (byId('genSingleInstansi') && byId('genSingleIncludeInstansi')?.checked) {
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

function _setSigContextState(ctxKey, sigId, blobUrl, metaText) {
  const idMap = {
    single: { hiddenId: 'genSingleSigId', previewId: 'genSingleSigPreview', imgId: 'genSingleSigImg', metaId: 'genSingleSigMeta', btnClearId: 'btnClearSingleSig', fileId: 'genSingleSigFile', stateIdKey: 'singleSigId', stateUrlKey: 'singleSigBlobUrl' },
    bulk: { hiddenId: 'genBulkSigId', previewId: 'genBulkSigPreview', imgId: 'genBulkSigImg', metaId: 'genBulkSigMeta', btnClearId: 'btnClearBulkSig', fileId: 'genBulkSigFile', stateIdKey: 'bulkSigId', stateUrlKey: 'bulkSigBlobUrl' },
    edit: { hiddenId: 'editExtSigId', previewId: 'editExtSigPreview', imgId: 'editExtSigImg', metaId: 'editExtSigMeta', btnClearId: 'btnClearEditSig', fileId: 'editExtSigFile', stateIdKey: 'editSigId', stateUrlKey: 'editSigBlobUrl' },
  };
  const cfg = idMap[ctxKey];
  if (!cfg) return;
  if (extState[cfg.stateUrlKey]) {
    if (String(extState[cfg.stateUrlKey]).startsWith('blob:')) {
      try { URL.revokeObjectURL(extState[cfg.stateUrlKey]); } catch (_) {}
    }
    extState[cfg.stateUrlKey] = null;
  }
  extState[cfg.stateIdKey] = sigId ? Number(sigId) : null;
  extState[cfg.stateUrlKey] = blobUrl || null;

  const hiddenEl = byId(cfg.hiddenId);
  if (hiddenEl) hiddenEl.value = sigId ? String(sigId) : '';
  const prevEl = byId(cfg.previewId);
  if (prevEl) prevEl.hidden = !sigId;
  const imgEl = byId(cfg.imgId);
  if (imgEl) {
    imgEl.src = blobUrl || 'data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7';
  }
  const metaEl = byId(cfg.metaId);
  if (metaEl) metaEl.textContent = metaText || '';
  const clrEl = byId(cfg.btnClearId);
  if (clrEl) clrEl.hidden = !sigId;
  if (!sigId) {
    const fileEl = byId(cfg.fileId);
    if (fileEl) fileEl.value = '';
  }
}

async function _handleSigFileUpload(ctxKey, fileInputEl, removeWhiteCheckboxId) {
  const file = fileInputEl?.files?.[0];
  if (!file) return;
  const removeWhite = Boolean(byId(removeWhiteCheckboxId)?.checked ?? true);
  try {
    toast.info('Mengunggah dan memproses gambar tanda tangan digital...', 'Unggah TTD');
    const uploadFile = await downscaleSignatureFile(file, 1000);
    const fd = new FormData();
    fd.append('file', uploadFile);
    fd.append('remove_white_bg', removeWhite ? 'true' : 'false');
    const res = await api.upload('/api/sertifikat-eksternal/upload-signature', fd);
    const info = res?.data || {};
    const sigId = info.id_dokumen_ttd;
    if (!sigId) throw new Error('Respon unggah TTD tidak lengkap.');
    let previewUrl = info.preview_data_url || '';
    if (!previewUrl) {
      const blob = await api.blob(`/api/sertifikat-eksternal/signature/${sigId}/image`);
      previewUrl = URL.createObjectURL(blob);
    }
    const kbText = info.ukuran_bytes ? ` · ${(Number(info.ukuran_bytes) / 1024).toFixed(1)} KB` : '';
    _setSigContextState(ctxKey, sigId, previewUrl, `${info.file_name || file.name} (${info.width || '?'}×${info.height || '?'} px${kbText})`);
    toast.ok('Tanda tangan digital siap disematkan ke sertifikat.', 'TTD Terunggah');
  } catch (e) {
    toast.err(e.message || 'Gagal mengunggah gambar tanda tangan.', 'Gagal Unggah TTD');
    if (fileInputEl) fileInputEl.value = '';
  }
}

async function onSingleSigFileChange(el) {
  await _handleSigFileUpload('single', el, 'genSingleSigRemoveWhite');
}
function clearSingleSig() {
  _setSigContextState('single', null, null, '');
}
async function onBulkSigFileChange(el) {
  await _handleSigFileUpload('bulk', el, 'genBulkSigRemoveWhite');
}
function clearBulkSig() {
  _setSigContextState('bulk', null, null, '');
}
async function onEditSigFileChange(el) {
  await _handleSigFileUpload('edit', el, 'editExtSigRemoveWhite');
}
function clearEditSig() {
  _setSigContextState('edit', null, null, '');
}

let editTargetCertId = null;

function isSyntheticNidValue(nid) {
  const s = String(nid || '').trim().toUpperCase();
  return s.startsWith('NON-NID-') || s === 'NON-NID';
}

async function ensureMasterAndJabatanOptions() {
  if (!extState.masterOptions || extState.masterOptions.length === 0) {
    if (Array.isArray(state.master) && state.master.length > 0) {
      extState.masterOptions = state.master;
    } else {
      try {
        const res = await api.get('/api/master-sertifikasi-options');
        extState.masterOptions = res?.data || [];
      } catch (_) {}
    }
  }
  if (!extState.jabatanOptions || extState.jabatanOptions.length === 0) {
    if (Array.isArray(state.jabatan) && state.jabatan.length > 0) {
      extState.jabatanOptions = state.jabatan;
    } else {
      try {
        const res = await api.get('/api/jabatan');
        extState.jabatanOptions = res?.data || [];
      } catch (_) {}
    }
  }
}

async function fetchOfficialPegawaiSearch(query) {
  const q = String(query || '').trim();
  if (!q) return [];
  const res = await api.get(`/api/pegawai?search=${encodeURIComponent(q)}&limit=20`);
  return (res?.data || []).filter((p) => p?.nid && !isSyntheticNidValue(p.nid));
}

function renderPegawaiSuggestionListHtml(rows, actionName, emptyText = 'Ketik NID atau Nama Pegawai untuk mencari...') {
  if (!rows || rows.length === 0) {
    return `<div class="muted" style="font-size:0.8rem;padding:6px 2px;">${esc(emptyText)}</div>`;
  }
  return rows.map((p) => {
    const unit = p.unit_kerja || p.unit || '';
    const nama = p.nama_lengkap || p.nama || '';
    const jab = p.nama_jabatan || p.jabatan || '';
    const badge = p.match_reason === 'nid_exact'
      ? '<span class="badge-rc">Cocok NID</span>'
      : (p.match_reason === 'nama_exact' ? '<span class="badge-rc">Cocok Nama</span>' : '');
    return `
      <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;padding:6px 8px;border:1px solid var(--border-color,#e2e8f0);border-radius:6px;margin-bottom:4px;background:var(--bg-card,transparent);">
        <div style="min-width:0;">
          <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
            <code>${esc(p.nid)}</code>
            <b>${esc(nama)}</b>
            ${badge}
          </div>
          <small class="muted-block">${esc(unit || '—')}${jab ? ` · ${esc(jab)}` : ''}${p.email_korporat ? ` · ${esc(p.email_korporat)}` : ''}</small>
        </div>
        <button type="button" class="btn btn-outline btn-sm" data-action="${esc(actionName)}" data-nid="${esc(p.nid)}" data-nama="${esc(nama)}" data-unit="${esc(unit)}" data-email="${esc(p.email_korporat || '')}">Pilih</button>
      </div>
    `;
  }).join('');
}

function buildMasterJenisOptionsHtml(selectedId = '') {
  const list = extState.masterOptions || [];
  return '<option value="">Otomatis (Sesuaikan judul &amp; masa berlaku)</option>' + list.map((m) => {
    const sel = selectedId && String(m.id_jenis_sertifikasi) === String(selectedId) ? 'selected' : '';
    const dur = Number(m.masa_berlaku_tahun || 0) === 0 ? 'Tetap' : `${m.masa_berlaku_tahun} Thn`;
    return `<option value="${esc(m.id_jenis_sertifikasi)}" ${sel}>${esc(m.kode_sertifikasi)} — ${esc(m.nama_sertifikasi)} (${esc(dur)})</option>`;
  }).join('');
}

function buildJabatanOptionsHtml(selectedId = '') {
  const list = extState.jabatanOptions || [];
  if (!list.length) return '<option value="">Otomatis (BELUM-DITENTUKAN)</option>';
  return '<option value="">Otomatis (BELUM-DITENTUKAN / Default)</option>' + list.map((j) => {
    const sel = selectedId && String(j.id_jabatan) === String(selectedId) ? 'selected' : '';
    return `<option value="${esc(j.id_jabatan)}" ${sel}>${esc(j.kode_jabatan)} — ${esc(j.nama_jabatan)}</option>`;
  }).join('');
}

async function openEditExtModal(el) {
  const id = Number(el.dataset.id);
  if (!id) return;

  const item = extState.items.find((x) => x.id_sertifikat_eksternal === id);
  if (!item) {
    toast.err('Data sertifikat tidak ditemukan.', 'Error');
    return;
  }

  editTargetCertId = id;
  await ensureMasterAndJabatanOptions();

  if (!extState.templateOptions || extState.templateOptions.length === 0) {
    try {
      const res = await api.get('/api/sertifikat-eksternal/template-desain/list');
      extState.templateOptions = res.data || [];
    } catch (_) {}
  }

  const srcOrigin = String(item.source_origin || 'STUDIO_EKSTERNAL').toUpperCase();
  const isStudioOrigin = srcOrigin === 'STUDIO_EKSTERNAL';
  const defaultRegenChecked = isStudioOrigin;

  openModal(`
    <div class="edit-ext-modal cert-edit-form">
      <div class="preview-head" style="margin-bottom:16px;">
        <div>
          <span class="eyebrow">Koreksi &amp; Edit Sertifikat Eksternal</span>
          <h3 style="margin:4px 0 0 0;">Edit Data: ${esc(item.nama_peserta)}</h3>
          <span class="muted" style="font-size:0.85rem;">${isStudioOrigin ? 'Perubahan metadata pada sertifikat Studio dapat meregenerasi PDF resmi.' : 'Arsip migrasi/demote: PDF scan asli dilindungi secara default kecuali opsi Regenerate PDF dicentang.'}</span>
        </div>
      </div>

      <div style="display:grid;grid-template-columns:repeat(auto-fit, minmax(240px, 1fr));gap:14px;margin-bottom:14px;">
        <div>
          <label for="editExtNama" style="display:block;margin-bottom:5px;font-weight:600;font-size:0.85rem;">Nama Lengkap Peserta <span style="color:var(--c-danger,#dc2626);">*</span></label>
          <input type="text" id="editExtNama" value="${esc(item.nama_peserta)}" style="width:100%;" autocomplete="off">
        </div>
        <div>
          <label for="editExtNid" style="display:block;margin-bottom:5px;font-weight:600;font-size:0.85rem;">NID Pegawai (Opsional / Resmi)</label>
          <input type="text" id="editExtNid" value="${esc(item.nid || '')}" placeholder="NID resmi pegawai (bukan NON-NID)" style="width:100%;" autocomplete="off">
        </div>
        <div>
          <label for="editExtInstansi" style="display:block;margin-bottom:5px;font-weight:600;font-size:0.85rem;">Instansi / Perusahaan Asal <span class="muted" style="font-weight:400;">(Opsional)</span></label>
          <input type="text" id="editExtInstansi" value="${esc(item.instansi || '')}" placeholder="Kosongkan jika tidak perlu" style="width:100%;" autocomplete="off">
        </div>
      </div>

      <div style="display:grid;grid-template-columns:repeat(auto-fit, minmax(260px, 1fr));gap:14px;margin-bottom:14px;">
        <div>
          <label for="editExtJudul" style="display:block;margin-bottom:5px;font-weight:600;font-size:0.85rem;">Judul Program Pelatihan <span style="color:var(--c-danger,#dc2626);">*</span></label>
          <input type="text" id="editExtJudul" value="${esc(item.judul_pelatihan)}" style="width:100%;" autocomplete="off">
        </div>
        <div>
          <label for="editExtPenyelenggara" style="display:block;margin-bottom:5px;font-weight:600;font-size:0.85rem;">Penyelenggara</label>
          <input type="text" id="editExtPenyelenggara" value="${esc(item.penyelenggara || 'PT PLN Nusantara Power Services')}" placeholder="Nama lembaga penyelenggara" style="width:100%;" autocomplete="off">
        </div>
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

      <!-- KLASIFIKASI EKSTERNAL / INTERNAL & PERLINDUNGAN SCAN PDF -->
      <div class="cert-panel-box" style="padding:14px;">
        <h4 class="cert-panel-title" style="margin:0 0 10px 0;font-size:0.9rem;">
          ${ICON.shield}<span>Klasifikasi Kepemilikan Data &amp; Pengelolaan PDF</span>
        </h4>
        <div style="display:grid;grid-template-columns:repeat(auto-fit, minmax(260px, 1fr));gap:12px;margin-bottom:10px;">
          <div>
            <label for="editExtKategori" style="display:block;margin-bottom:4px;font-weight:600;font-size:0.8rem;">Kategori Eksternal</label>
            <select id="editExtKategori" style="width:100%;">
              <option value="SERTIFIKASI" ${String(item.kategori_sertifikat || '').toUpperCase() === 'SERTIFIKASI' ? 'selected' : ''}>Sertifikat Sertifikasi (Kompetensi / Lisensi)</option>
              <option value="PELATIHAN" ${String(item.kategori_sertifikat || 'PELATIHAN').toUpperCase() !== 'SERTIFIKASI' ? 'selected' : ''}>Sertifikat Pelatihan (Diklat / Workshop / Seminar)</option>
            </select>
          </div>
          <div>
            <label for="editExtKlasifikasi" style="display:block;margin-bottom:4px;font-weight:600;font-size:0.8rem;">Keterangan / Klasifikasi Data</label>
            <select id="editExtKlasifikasi" data-change="onEditExtKlasifikasiChange" style="width:100%;">
              <option value="EKSTERNAL" selected>Tetap di Sertifikat Eksternal</option>
              <option value="INTERNAL_AUTO">Pindahkan ke Internal Pegawai (Otomatis Sertifikasi/Pelatihan)</option>
              <option value="INTERNAL_SERTIFIKASI">Pindahkan ke Internal → Data Sertifikasi</option>
              <option value="INTERNAL_PELATIHAN">Pindahkan ke Internal → Data Pelatihan</option>
            </select>
          </div>
          <div>
            <label for="editExtPegSearch" style="display:block;margin-bottom:4px;font-weight:600;font-size:0.8rem;">Cari Pegawai Resmi (Autocomplete NID)</label>
            <input type="search" id="editExtPegSearch" data-input="searchEditExtPegawai" data-debounce="250" placeholder="Ketik NID atau Nama Pegawai..." style="width:100%;" autocomplete="off">
          </div>
        </div>
        <div id="editExtPegResults" style="max-height:130px;overflow-y:auto;"></div>

        <div id="editExtInternalOpts" hidden style="margin-top:10px;padding-top:10px;border-top:1px solid var(--border-color,#e2e8f0);">
          <div style="display:grid;grid-template-columns:repeat(auto-fit, minmax(240px, 1fr));gap:12px;margin-bottom:8px;">
            <div id="editExtJenisWrap">
              <label for="editExtJenisSert" style="display:block;margin-bottom:4px;font-weight:600;font-size:0.8rem;">Master Jenis Sertifikasi (Opsional)</label>
              <select id="editExtJenisSert" style="width:100%;">${buildMasterJenisOptionsHtml()}</select>
            </div>
            <div style="display:flex;align-items:flex-end;">
              <label class="adj-check-label">
                <input type="checkbox" id="editExtCreatePegawai" data-change="onEditExtCreatePegawaiToggle">
                <span>Buat data Pegawai baru bila NID belum terdaftar</span>
              </label>
            </div>
          </div>
          <div id="editExtNewPegWrap" hidden style="display:grid;grid-template-columns:repeat(auto-fit, minmax(200px, 1fr));gap:10px;margin-top:8px;">
            <div>
              <label for="editExtNewPegUnit" style="display:block;margin-bottom:4px;font-weight:600;font-size:0.78rem;">Unit Kerja Pegawai Baru</label>
              <input type="text" id="editExtNewPegUnit" value="${esc(item.instansi || 'PT PLN Nusantara Power Services')}" style="width:100%;">
            </div>
            <div>
              <label for="editExtNewPegEmail" style="display:block;margin-bottom:4px;font-weight:600;font-size:0.78rem;">Email Korporat Pegawai Baru</label>
              <input type="email" id="editExtNewPegEmail" value="${esc(item.email || '')}" placeholder="nama@plnnusantarapower.co.id" style="width:100%;">
            </div>
            <div>
              <label for="editExtNewPegJabatan" style="display:block;margin-bottom:4px;font-weight:600;font-size:0.78rem;">Kode Jabatan</label>
              <select id="editExtNewPegJabatan" style="width:100%;">${buildJabatanOptionsHtml()}</select>
            </div>
          </div>
        </div>

        <label class="adj-check-label" style="margin-top:10px;">
          <input type="checkbox" id="editExtRegeneratePdf" ${defaultRegenChecked ? 'checked' : ''}>
          <span><b>Regenerate PDF Studio</b> (${isStudioOrigin ? 'Default aktif untuk sertifikat Studio' : 'Nonaktif secara default agar PDF scan asli arsip migrasi tidak tertimpa'})</span>
        </label>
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
          <div class="muted" style="font-size:0.75rem;margin-top:4px;">Berlaku apabila opsi "Regenerate PDF Studio" dicentang.</div>
        </div>
        <div class="sig-upload-strip" style="margin-top:12px;padding-top:10px;border-top:1px solid var(--border-color,#e2e8f0);">
          <div class="sig-upload-head">
            <div>
              <strong style="font-size:0.82rem;">Tanda Tangan Digital Khusus Sertifikat (Opsional)</strong>
              <small class="muted" style="display:block;">Kosongkan untuk mengikuti TTD bawaan template (jika ada).</small>
            </div>
            <div class="sig-upload-btns">
              <input type="hidden" id="editExtSigId" value="${item.id_dokumen_ttd ? esc(item.id_dokumen_ttd) : ''}">
              <input type="file" id="editExtSigFile" accept="image/png,image/jpeg,image/webp" data-change="onEditSigFileChange" class="visually-hidden">
              <label for="editExtSigFile" class="btn btn-outline btn-sm">Unggah TTD (.png/.jpg)</label>
              <button type="button" id="btnClearEditSig" class="btn btn-outline btn-sm btn-danger-soft" data-action="clearEditSig" ${item.id_dokumen_ttd ? '' : 'hidden'}>Hapus TTD</button>
            </div>
          </div>
          <label class="adj-check-label" style="margin-top:4px;">
            <input type="checkbox" id="editExtSigRemoveWhite" checked>
            <span>Hapus latar putih otomatis</span>
          </label>
          <div id="editExtSigPreview" class="sig-thumb-box" ${item.id_dokumen_ttd ? '' : 'hidden'}>
            <img id="editExtSigImg" class="sig-thumb-img" src="data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7" alt="TTD Digital Sertifikat">
            <span id="editExtSigMeta" class="muted" style="font-size:0.78rem;">${item.id_dokumen_ttd ? `Dokumen TTD #${esc(item.id_dokumen_ttd)}` : ''}</span>
          </div>
        </div>
      </div>

      <div class="modal-actions" style="justify-content:flex-end;gap:10px;">
        <button type="button" class="btn btn-outline" data-action="closeModal">Batal</button>
        <button type="button" class="btn btn-primary inline-svg-gap" id="btnSaveEditExtCert" data-action="submitEditExtCert">
          ${ICON.save}<span>Simpan Perubahan</span>
        </button>
      </div>
    </div>
  `, {
    wide: true,
    label: `Edit Sertifikat: ${item.nama_peserta}`,
    onClose: () => {
      _setSigContextState('edit', null, null, '');
    },
  });

  extState.editSigId = item.id_dokumen_ttd ? Number(item.id_dokumen_ttd) : null;
  if (item.id_dokumen_ttd) {
    api.blob(`/api/sertifikat-eksternal/signature/${Number(item.id_dokumen_ttd)}/image`)
      .then((blob) => {
        const objUrl = URL.createObjectURL(blob);
        _setSigContextState('edit', item.id_dokumen_ttd, objUrl, `Dokumen TTD #${item.id_dokumen_ttd}`);
      })
      .catch(() => {});
  }
}

function onEditExtKlasifikasiChange() {
  const mode = byId('editExtKlasifikasi')?.value || 'EKSTERNAL';
  const box = byId('editExtInternalOpts');
  if (box) box.hidden = mode === 'EKSTERNAL';
  const jenisWrap = byId('editExtJenisWrap');
  if (jenisWrap) jenisWrap.hidden = mode === 'INTERNAL_PELATIHAN';
}

function onEditExtCreatePegawaiToggle() {
  const checked = Boolean(byId('editExtCreatePegawai')?.checked);
  const wrap = byId('editExtNewPegWrap');
  if (wrap) wrap.hidden = !checked;
}

async function searchEditExtPegawai(el) {
  const wrap = byId('editExtPegResults');
  if (!wrap) return;
  const q = (el?.value || '').trim();
  if (!q) {
    wrap.innerHTML = '';
    return;
  }
  try {
    const rows = await fetchOfficialPegawaiSearch(q);
    wrap.innerHTML = renderPegawaiSuggestionListHtml(rows, 'pickEditExtPegawai', 'Tidak ditemukan pegawai ber-NID resmi yang cocok.');
  } catch (e) {
    wrap.innerHTML = `<div class="muted" style="font-size:0.8rem;">${esc(e.message)}</div>`;
  }
}

function pickEditExtPegawai(el) {
  const nid = (el?.dataset?.nid || '').trim();
  const nama = (el?.dataset?.nama || '').trim();
  const unit = (el?.dataset?.unit || '').trim();
  const email = (el?.dataset?.email || '').trim();
  if (nid && byId('editExtNid')) byId('editExtNid').value = nid;
  if (nama && byId('editExtNama') && !byId('editExtNama').value.trim()) byId('editExtNama').value = nama;
  if (unit && byId('editExtInstansi') && !byId('editExtInstansi').value.trim()) byId('editExtInstansi').value = unit;
  if (email && byId('editExtEmail') && !byId('editExtEmail').value.trim()) byId('editExtEmail').value = email;
  const resEl = byId('editExtPegResults');
  if (resEl) resEl.innerHTML = `<div class="muted" style="font-size:0.8rem;">Pegawai terpilih: <code>${esc(nid)}</code> — <b>${esc(nama)}</b></div>`;
}

async function submitEditExtCert() {
  if (!editTargetCertId) return;

  const nama = (byId('editExtNama')?.value || '').trim();
  const nid = (byId('editExtNid')?.value || '').trim().toUpperCase();
  const instansi = (byId('editExtInstansi')?.value || '').trim();
  const judul = (byId('editExtJudul')?.value || '').trim();
  const penyelenggara = (byId('editExtPenyelenggara')?.value || '').trim();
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
  const regeneratePdf = Boolean(byId('editExtRegeneratePdf')?.checked);
  const klasifikasi = byId('editExtKlasifikasi')?.value || 'EKSTERNAL';

  if (!nama) {
    toast.err('Nama lengkap peserta wajib diisi.', 'Form Belum Lengkap');
    byId('editExtNama')?.focus();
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
  if (nid && isSyntheticNidValue(nid)) {
    toast.err('NID tidak boleh berformat NON-NID-*. Gunakan NID resmi pegawai.', 'NID Tidak Valid');
    byId('editExtNid')?.focus();
    return;
  }
  if (klasifikasi !== 'EKSTERNAL' && !nid) {
    toast.err('NID resmi pegawai wajib diisi untuk memindahkan sertifikat ke Internal.', 'NID Wajib Diisi');
    byId('editExtNid')?.focus();
    return;
  }

  const editSigVal = byId('editExtSigId')?.value;
  const editSigId = (editSigVal !== undefined && editSigVal !== '') ? parseInt(editSigVal, 10) : null;

  const payload = {
    nomor_sertifikat: nomor,
    nama_peserta: nama,
    nid: nid,
    instansi: instansi,
    email: email,
    no_telepon: telp,
    judul_pelatihan: judul,
    penyelenggara: penyelenggara || null,
    tgl_pelaksanaan: pelaksanaan,
    tgl_terbit: tglTerbit,
    kota_terbit: kota,
    masa_berlaku_tahun: masa,
    predikat: predikat,
    nama_penandatangan: signerNama,
    jabatan_penandatangan: signerJabatan,
    id_template: idTemplate,
    id_dokumen_ttd: editSigId,
    kategori_sertifikat: byId('editExtKategori')?.value || undefined,
    regenerate_pdf: regeneratePdf,
  };

  const btn = byId('btnSaveEditExtCert');
  if (btn) btn.disabled = true;

  try {
    toast.info(regeneratePdf ? 'Menyimpan perubahan dan meng-generate ulang PDF...' : 'Menyimpan pembaruan metadata...', 'Menyimpan');
    await api.put(`/api/sertifikat-eksternal/${editTargetCertId}`, payload);

    if (klasifikasi !== 'EKSTERNAL') {
      const targetTypeMap = {
        INTERNAL_AUTO: 'auto',
        INTERNAL_SERTIFIKASI: 'sertifikasi',
        INTERNAL_PELATIHAN: 'pelatihan',
      };
      const jenisVal = byId('editExtJenisSert')?.value;
      const createPeg = Boolean(byId('editExtCreatePegawai')?.checked);
      const jabVal = byId('editExtNewPegJabatan')?.value;
      const reclassRes = await api.post('/api/sertifikat-eksternal/reclassify-to-internal', {
        ids: [editTargetCertId],
        nid: nid,
        target_type: targetTypeMap[klasifikasi] || 'auto',
        id_jenis_sertifikasi: jenisVal ? parseInt(jenisVal, 10) : null,
        create_pegawai_if_missing: createPeg,
        nama_lengkap: nama,
        unit_kerja: (byId('editExtNewPegUnit')?.value || instansi || '').trim() || null,
        email_korporat: (byId('editExtNewPegEmail')?.value || email || '').trim() || null,
        id_jabatan: jabVal ? parseInt(jabVal, 10) : null,
      });
      await syncData({ silent: true });
      toast.ok(reclassRes?.message || 'Sertifikat berhasil dipindahkan ke data internal pegawai!', 'Reklasifikasi Berhasil');
    } else {
      toast.ok('Sertifikat berhasil diperbarui!', 'Koreksi Berhasil');
    }

    closeModal();
    loadExternalCertificates();
  } catch (e) {
    toast.err(e.message, 'Gagal Menyimpan Perubahan');
  } finally {
    extState.bulkSubmitting = false;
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
  if (signerNamaInput && force) signerNamaInput.value = '';

  const signerJabatanInput = byId('genSingleSignerJabatan');
  if (signerJabatanInput && force) signerJabatanInput.value = '';

  if (force) {
    const fields = ['genSingleNama', 'genSingleNid', 'genSingleInstansi', 'genSingleEmail', 'genSingleTelp', 'genSingleJudul', 'genSinglePelaksanaan', 'genSingleNomor'];
    fields.forEach((id) => { const el = byId(id); if (el) el.value = ''; });
    const incInstEl = byId('genSingleIncludeInstansi');
    if (incInstEl) incInstEl.checked = false;
    const instEl = byId('genSingleInstansi');
    if (instEl) {
      instEl.disabled = true;
      instEl.placeholder = 'Nonaktif — centang di atas jika ingin dicetak';
    }
    clearSingleSig();
  }
}

/** Validasi dan kirim payload penerbitan sertifikat satuan beserta template dan ID TTD digital. */
async function handleSingleGenerate() {
  const kategori = byId('genSingleKategori')?.value || 'EKSTERNAL';
  const isInternal = kategori === 'INTERNAL_PELATIHAN';
  let nama = (byId('genSingleNama')?.value || '').trim();
  let nid = (byId('genSingleNid')?.value || '').trim();
  const includeInstansi = Boolean(byId('genSingleIncludeInstansi')?.checked);
  let instansi = includeInstansi ? (byId('genSingleInstansi')?.value || '').trim() : '';
  const judul = (byId('genSingleJudul')?.value || '').trim();
  const tglTerbit = byId('genSingleTglTerbit')?.value || toIsoDate(todayWib());
  const tglPelaksanaan = (byId('genSinglePelaksanaan')?.value || '').trim();
  const kota = (byId('genSingleKota')?.value || 'Surabaya').trim();
  const nomor = (byId('genSingleNomor')?.value || '').trim();
  const masa = parseInt(byId('genSingleMasa')?.value || '0', 10);
  const predikat = (byId('genSinglePredikat')?.value || 'Lulus Kompeten').trim();
  const email = (byId('genSingleEmail')?.value || '').trim();
  const telp = (byId('genSingleTelp')?.value || '').trim();
  const signerNama = (byId('genSingleSignerNama')?.value || '').trim();
  const signerJabatan = (byId('genSingleSignerJabatan')?.value || '').trim();
  const tplIdVal = byId('genSingleTemplateId')?.value;
  const idTemplate = (tplIdVal !== undefined && tplIdVal !== null && tplIdVal !== '') ? parseInt(tplIdVal, 10) : null;
  const singleSigVal = byId('genSingleSigId')?.value;
  const idDokumenTtd = (singleSigVal !== undefined && singleSigVal !== null && singleSigVal !== '') ? parseInt(singleSigVal, 10) : (extState.singleSigId || null);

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
      if (includeInstansi && !instansi) instansi = matchedPeg.unit ? `PT PLN Nusantara Power Services (${matchedPeg.unit})` : 'PT PLN Nusantara Power Services';
    }
  }

  if (!nama) {
    toast.err('Nama lengkap peserta wajib diisi.', 'Form Belum Lengkap');
    byId('genSingleNama')?.focus();
    return;
  }
  if (!judul) {
    toast.err('Judul program pelatihan wajib diisi.', 'Form Belum Lengkap');
    byId('genSingleJudul')?.focus();
    return;
  }
  if (!signerNama) {
    toast.err('Nama penandatangan wajib diisi.', 'Form Belum Lengkap');
    byId('genSingleSignerNama')?.focus();
    return;
  }
  if (!signerJabatan) {
    toast.err('Jabatan penandatangan wajib diisi.', 'Form Belum Lengkap');
    byId('genSingleSignerJabatan')?.focus();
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
        include_instansi: includeInstansi,
        instansi: instansi,
        tgl_pelaksanaan: tglPelaksanaan,
        tgl_terbit: tglTerbit,
        kota_terbit: kota,
        nomor_sertifikat: nomor,
        masa_berlaku_tahun: masa,
        predikat: predikat,
        nama_penandatangan: signerNama,
        jabatan_penandatangan: signerJabatan,
        id_template: idTemplate,
        id_dokumen_ttd: idDokumenTtd,
        base_url: window.location.origin,
      };
      const res = await api.post('/api/sertifikat-eksternal/generate-pelatihan', internalPayload);
      const created = res.data || {};
      await syncData({ silent: true });

      toast.ok(`Sertifikat pelatihan internal untuk ${created.nama_lengkap || nama} berhasil diterbitkan!`, 'Berhasil Diterbitkan');

      const summaryHtml = `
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
            <button type="button" class="btn btn-outline inline-svg-gap" data-action="previewExtPdf" data-id="${esc(created.id_pelatihan)}" data-cat="INTERNAL_PELATIHAN" data-from-summary="1">${ICON.eye}<span>Pratinjau PDF</span></button>
            <button type="button" class="btn btn-primary inline-svg-gap" data-action="downloadExtPdf" data-id="${esc(created.id_pelatihan)}" data-cat="INTERNAL_PELATIHAN">${ICON.download}<span>Unduh PDF</span></button>
            ${created.qr_token ? `<button type="button" class="btn btn-outline inline-svg-gap" data-action="openVerifyPage" data-token="${esc(created.qr_token)}">${ICON.qr}<span>Buka Verifikasi QR</span></button>` : ''}
            <button type="button" class="btn btn-outline" data-action="gotoPelatihanFromCert">Buka Data Pelatihan →</button>
          </div>
        </div>
      `;
      lastCertSummaryModal = { html: summaryHtml, label: 'Sertifikat Pelatihan Internal' };
      openModal(summaryHtml, { label: lastCertSummaryModal.label });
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
        id_dokumen_ttd: idDokumenTtd,
        base_url: window.location.origin,
      };
      const res = await api.post('/api/sertifikat-eksternal/generate', payload);
      const created = res.data;

      toast.ok(`Sertifikat untuk ${created.nama_peserta} berhasil digenerate!`, 'Berhasil Diterbitkan');

      const summaryHtml = `
        <div class="empty-state" style="padding:10px 0;">
          <div class="cert-success-hero-icon">${svgIcon('award', 28)}</div>
          <h3>Sertifikat Berhasil Diterbitkan!</h3>
          <p class="muted">Nomor Registrasi: <b>${esc(created.nomor_sertifikat)}</b></p>
          <div class="detail-grid detail-2 cert-summary-grid">
            <div><span>Nama Peserta</span><b>${esc(created.nama_peserta)}</b></div>
            <div><span>NID Peserta</span>${esc(created.nid || '- (Non-NID)')}</div>
            <div><span>Instansi / Asal</span><b>${esc(created.instansi || '- (Tidak Dicantumkan)')}</b></div>
            <div><span>Judul Pelatihan</span>${esc(created.judul_pelatihan)}</div>
            <div><span>Masa Berlaku</span>${created.masa_berlaku_tahun > 0 ? created.masa_berlaku_tahun + ' Tahun' : 'Berlaku Selamanya'}</div>
          </div>
          <div class="modal-actions" style="justify-content:center;gap:10px;flex-wrap:wrap;">
            <button type="button" class="btn btn-outline" data-action="closeModal">Tutup</button>
            <button type="button" class="btn btn-outline inline-svg-gap" data-action="previewExtPdf" data-id="${esc(created.id_sertifikat_eksternal)}" data-from-summary="1">${ICON.eye}<span>Pratinjau PDF</span></button>
            <button type="button" class="btn btn-primary inline-svg-gap" data-action="downloadExtPdf" data-id="${esc(created.id_sertifikat_eksternal)}">${ICON.download}<span>Unduh PDF</span></button>
            ${created.qr_token ? `<button type="button" class="btn btn-outline inline-svg-gap" data-action="openVerifyPage" data-token="${esc(created.qr_token)}">${ICON.qr}<span>Buka Verifikasi QR</span></button>` : ''}
            <button type="button" class="btn btn-outline" data-action="openExtDataSubMenu">Buka Data Sertifikat →</button>
          </div>
        </div>
      `;
      lastCertSummaryModal = { html: summaryHtml, label: 'Sertifikat Diterbitkan' };
      openModal(summaryHtml, { label: lastCertSummaryModal.label });
    }

    initGenerateFormDefaults(true);
    const pegSearchEl = byId('genSinglePegawaiSearch');
    if (pegSearchEl) pegSearchEl.value = '';
  } catch (e) {
    toast.err(e.message, 'Gagal Generate');
  } finally {
    extState.bulkSubmitting = false;
    if (btn) btn.disabled = false;
  }
}

async function handlePreviewLive() {
  const nama = (byId('genSingleNama')?.value || 'NAMA PESERTA CONTOH').trim();
  const nid = (byId('genSingleNid')?.value || '').trim();
  const includeInstansi = Boolean(byId('genSingleIncludeInstansi')?.checked);
  const instansi = includeInstansi ? (byId('genSingleInstansi')?.value || '').trim() : '';
  const judul = (byId('genSingleJudul')?.value || 'ULTRA-SUPERCRITICAL (USC)BOILER SIMULATOR TRAINING').trim();
  const tglTerbit = byId('genSingleTglTerbit')?.value || toIsoDate(todayWib());
  const tglPelaksanaan = (byId('genSinglePelaksanaan')?.value || '4–7 Mei 2026').trim();
  const kota = (byId('genSingleKota')?.value || 'Surabaya').trim();
  const nomor = (byId('genSingleNomor')?.value || '273/TDC/PLN-NPS/V/2026').trim();
  const masa = parseInt(byId('genSingleMasa')?.value || '0', 10);
  const signerNama = (byId('genSingleSignerNama')?.value || 'NAMA PENANDATANGAN').trim();
  const signerJabatan = (byId('genSingleSignerJabatan')?.value || 'Jabatan Penandatangan').trim();
  const tplIdVal = byId('genSingleTemplateId')?.value;
  const idTemplate = (tplIdVal !== undefined && tplIdVal !== null && tplIdVal !== '') ? parseInt(tplIdVal, 10) : null;
  const singleSigVal = byId('genSingleSigId')?.value;
  const idDokumenTtd = (singleSigVal !== undefined && singleSigVal !== null && singleSigVal !== '') ? parseInt(singleSigVal, 10) : (extState.singleSigId || null);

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
    id_dokumen_ttd: idDokumenTtd,
  };

  const shouldPush = isModalOpen();
  const headerHtml = `
    <div class="preview-head">
      <div>
        <span class="eyebrow">Pratinjau Desain Sertifikat (Live Sample)</span>
        <h3>${esc(judul)}</h3>
      </div>
      <div class="modal-actions-inline">
        <button type="button" class="btn btn-outline" data-action="modalBack">← Kembali</button>
      </div>
    </div>`;
  await openPdfCanvasModal({
    fetchBlob: async () => {
      const res = await api.post('/api/sertifikat-eksternal/preview-sample', payload, { raw: true });
      return res.blob();
    },
    fileName: `preview_${judul.replace(/[^a-zA-Z0-9]+/g, '_')}.pdf`,
    headerHtml,
    label: 'Pratinjau Sertifikat',
    push: shouldPush,
  });
}

const BULK_TARGET_FIELDS = {
  EKSTERNAL: [
    { key: 'nama_peserta', label: 'Nama Peserta', required: true },
    { key: 'judul_pelatihan', label: 'Judul Pelatihan', required: false },
    { key: 'instansi', label: 'Instansi / Perusahaan', required: false },
    { key: 'nid', label: 'NID Pegawai', required: false },
    { key: 'nomor_sertifikat', label: 'Nomor Sertifikat', required: false },
    { key: 'tgl_pelaksanaan', label: 'Tanggal Pelaksanaan', required: false },
    { key: 'tgl_terbit', label: 'Tanggal Terbit', required: false },
    { key: 'masa_berlaku_tahun', label: 'Masa Berlaku (Tahun)', required: false },
    { key: 'predikat', label: 'Predikat', required: false },
    { key: 'email', label: 'Email', required: false },
    { key: 'no_telepon', label: 'No. Telepon', required: false },
  ],
  INTERNAL_PELATIHAN: [
    { key: 'nid', label: 'NID Pegawai', required: true },
    { key: 'nama_peserta', label: 'Nama Pegawai', required: false },
    { key: 'judul_pelatihan', label: 'Judul Pelatihan', required: false },
    { key: 'tgl_mulai', label: 'Tanggal Mulai', required: false },
    { key: 'tgl_selesai', label: 'Tanggal Selesai', required: false },
    { key: 'tgl_pelaksanaan', label: 'Tanggal Pelaksanaan', required: false },
    { key: 'tgl_terbit', label: 'Tanggal Terbit', required: false },
    { key: 'tahun_pelaksanaan', label: 'Tahun Pelaksanaan', required: false },
    { key: 'nomor_sertifikat', label: 'Nomor Sertifikat', required: false },
    { key: 'predikat', label: 'Predikat', required: false },
  ],
};

function renderBulkMappingPanel() {
  const panel = byId('bulkMappingPanel');
  const grid = byId('bulkColumnMapGrid');
  if (!panel || !grid) return;

  const headers = extState.bulkHeaders || [];
  if (!headers.length || !(extState.bulkRawRows || []).length) {
    panel.hidden = true;
    grid.innerHTML = '';
    return;
  }

  panel.hidden = false;
  const kat = byId('genBulkKategori')?.value || 'EKSTERNAL';
  const fields = BULK_TARGET_FIELDS[kat] || BULK_TARGET_FIELDS.EKSTERNAL;

  grid.innerHTML = fields.map((f) => {
    const curHeader = extState.bulkMapping[f.key] ?? '';
    const opts = [
      '<option value="">-- Abaikan / Tidak Dipakai --</option>',
      ...headers.map((h) => `<option value="${esc(h)}"${curHeader === h ? ' selected' : ''}>${esc(h)}</option>`),
    ].join('');
    return `
      <div class="bulk-mapper-item">
        <label class="bulk-mapper-label" for="bulkMapSelect_${f.key}">
          <span>${esc(f.label)}</span>
          <span class="${f.required ? 'bulk-badge-req' : 'bulk-badge-opt'}">${f.required ? 'WAJIB' : 'OPSIONAL'}</span>
        </label>
        <select id="bulkMapSelect_${f.key}" data-map-field="${f.key}" data-change="onBulkMappingChange" style="width:100%;">
          ${opts}
        </select>
      </div>
    `;
  }).join('');
}

function rebuildBulkRowsFromMapping() {
  const rawRows = extState.bulkRawRows || [];
  if (!rawRows.length) return;
  const map = extState.bulkMapping || {};
  const incNid = byId('bulkOptIncludeNid')?.checked ?? true;
  const incInst = Boolean(byId('bulkOptIncludeInstansi')?.checked);
  const bulkDefInstEl = byId('bulkDefaultInstansi');
  if (bulkDefInstEl) {
    bulkDefInstEl.disabled = !incInst;
    if (!incInst) {
      bulkDefInstEl.value = '';
      bulkDefInstEl.placeholder = 'Nonaktif — centang Instansi di bawah jika ingin dicetak';
    } else {
      bulkDefInstEl.placeholder = 'Contoh: PT PLN Nusantara Power Services (kosongkan jika per baris)';
    }
  }
  const incPel = byId('bulkOptIncludePelaksanaan')?.checked ?? true;
  const incPred = byId('bulkOptIncludePredikat')?.checked ?? true;
  const kat = byId('genBulkKategori')?.value || 'EKSTERNAL';

  const pickVal = (rawRow, fieldKey) => {
    const hdr = map[fieldKey];
    if (!hdr) return '';
    return String(rawRow[hdr] ?? '').trim();
  };

  const projected = [];
  for (const r of rawRows) {
    const nama = pickVal(r, 'nama_peserta');
    const nidRaw = pickVal(r, 'nid');
    if (kat === 'INTERNAL_PELATIHAN') {
      if (!nidRaw && !nama) continue;
    } else if (!nama && !nidRaw) {
      continue;
    }
    const masaStr = pickVal(r, 'masa_berlaku_tahun');
    const rowObj = {
      nama_peserta: nama,
      nid: incNid ? nidRaw : '',
      instansi: incInst ? pickVal(r, 'instansi') : '',
      judul_pelatihan: pickVal(r, 'judul_pelatihan'),
      nomor_sertifikat: pickVal(r, 'nomor_sertifikat'),
      tgl_pelaksanaan: incPel ? pickVal(r, 'tgl_pelaksanaan') : '',
      tgl_terbit: pickVal(r, 'tgl_terbit'),
      masa_berlaku_tahun: /^\d+$/.test(masaStr) ? parseInt(masaStr, 10) : 0,
      predikat: incPred ? (pickVal(r, 'predikat') || 'Lulus Kompeten') : '',
      email: pickVal(r, 'email'),
      no_telepon: pickVal(r, 'no_telepon'),
    };
    const tglMulai = pickVal(r, 'tgl_mulai');
    const tglSelesai = pickVal(r, 'tgl_selesai');
    const thnPel = pickVal(r, 'tahun_pelaksanaan');
    if (tglMulai) rowObj.tgl_mulai = tglMulai;
    if (tglSelesai) rowObj.tgl_selesai = tglSelesai;
    if (thnPel) rowObj.tahun_pelaksanaan = thnPel;
    projected.push(rowObj);
  }
  extState.parsedBulkRows = projected;
  renderBulkPreviewBox();
}

function onBulkMappingChange(el) {
  const incInst = Boolean(byId('bulkOptIncludeInstansi')?.checked);
  const bulkDefInstEl = byId('bulkDefaultInstansi');
  if (bulkDefInstEl) {
    bulkDefInstEl.disabled = !incInst;
    if (!incInst) {
      bulkDefInstEl.value = '';
      bulkDefInstEl.placeholder = 'Nonaktif — centang Instansi di bawah jika ingin dicetak';
    } else {
      bulkDefInstEl.placeholder = 'Contoh: PT PLN Nusantara Power Services (kosongkan jika per baris)';
    }
  }
  const fieldKey = el?.dataset?.mapField;
  if (fieldKey) {
    extState.bulkMapping[fieldKey] = el.value || '';
  }
  rebuildBulkRowsFromMapping();
}

/** Parsing berkas CSV/XLSX peserta di server dan tampilkan mapper kolom interaktif. */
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
    extState.bulkHeaders = Array.isArray(res.headers) ? res.headers : [];
    extState.bulkRawRows = Array.isArray(res.raw_rows) ? res.raw_rows : [];
    extState.bulkMapping = (res.suggested_mapping && typeof res.suggested_mapping === 'object')
      ? { ...res.suggested_mapping }
      : {};
    extState.parsedBulkRows = res.rows || [];
    extState.bulkFilename = file.name;

    if (extState.bulkHeaders.length && extState.bulkRawRows.length) {
      renderBulkMappingPanel();
      rebuildBulkRowsFromMapping();
    } else {
      const mp = byId('bulkMappingPanel');
      if (mp) mp.hidden = true;
      renderBulkPreviewBox();
    }

    if (infoEl) {
      infoEl.className = 'file-info success';
      infoEl.innerHTML = `<span class="inline-svg-gap">${ICON.checkCircle}<span>Berkas <b>${esc(file.name)}</b> berhasil dimuat (<b>${extState.parsedBulkRows.length} peserta</b> siap digenerate).</span></span>`;
    }
    toast.ok(`${extState.parsedBulkRows.length} data peserta berhasil dibaca.`, 'Berkas Terbaca');
  } catch (e) {
    extState.bulkHeaders = [];
    extState.bulkRawRows = [];
    extState.bulkMapping = {};
    extState.parsedBulkRows = [];
    const mp = byId('bulkMappingPanel');
    if (mp) mp.hidden = true;
    const bx = byId('bulkPreviewBox');
    if (bx) bx.hidden = true;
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

/** Eksekusi penerbitan massal seluruh baris peserta terpilih ke server. */
async function handleBulkGenerate() {
  if (extState.bulkSubmitting) {
    return;
  }
  const rows = extState.parsedBulkRows;
  if (!rows || rows.length === 0) {
    toast.err('Pilih dan unggah berkas CSV/Excel peserta terlebih dahulu.', 'Data Kosong');
    return;
  }

  const bulkTplVal = byId('bulkDefaultTemplateId')?.value;
  const bulkIdTpl = (bulkTplVal !== undefined && bulkTplVal !== '') ? parseInt(bulkTplVal, 10) : null;
  const bulkSigVal = byId('genBulkSigId')?.value;
  const bulkSigId = (bulkSigVal !== undefined && bulkSigVal !== null && bulkSigVal !== '') ? parseInt(bulkSigVal, 10) : (extState.bulkSigId || null);

  const bulkSignerNama = (byId('bulkDefaultSignerNama')?.value || '').trim();
  const bulkSignerJabatan = (byId('bulkDefaultSignerJabatan')?.value || '').trim();
  const missingSignerNama = !bulkSignerNama && rows.some((r) => !String(r?.nama_penandatangan || '').trim());
  const missingSignerJabatan = !bulkSignerJabatan && rows.some((r) => !String(r?.jabatan_penandatangan || '').trim());
  if (missingSignerNama) {
    toast.err('Nama penandatangan (default) wajib diisi karena tidak semua baris memiliki kolom penandatangan.', 'Form Belum Lengkap');
    byId('bulkDefaultSignerNama')?.focus();
    return;
  }
  if (missingSignerJabatan) {
    toast.err('Jabatan penandatangan (default) wajib diisi karena tidak semua baris memiliki kolom jabatan penandatangan.', 'Form Belum Lengkap');
    byId('bulkDefaultSignerJabatan')?.focus();
    return;
  }

  const bulkIncludeInst = Boolean(byId('bulkOptIncludeInstansi')?.checked);
  const defaultMeta = {
    judul_pelatihan: (byId('bulkDefaultJudul')?.value || '').trim(),
    tgl_pelaksanaan: (byId('bulkDefaultPelaksanaan')?.value || '').trim(),
    tgl_terbit: byId('bulkDefaultTglTerbit')?.value || toIsoDate(todayWib()),
    include_instansi: bulkIncludeInst,
    instansi: bulkIncludeInst ? (byId('bulkDefaultInstansi')?.value || '').trim() : '',
    masa_berlaku_tahun: parseInt(byId('bulkDefaultMasa')?.value || '0', 10),
    kota_terbit: 'Surabaya',
    nama_penandatangan: bulkSignerNama,
    jabatan_penandatangan: bulkSignerJabatan,
    id_template: bulkIdTpl,
    id_dokumen_ttd: bulkSigId,
    base_url: window.location.origin,
  };

  const bulkKategori = byId('genBulkKategori')?.value || 'EKSTERNAL';
  const isInternalBulk = bulkKategori === 'INTERNAL_PELATIHAN';
  const btn = byId('btnSubmitBulkGen');
  extState.bulkSubmitting = true;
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
    extState.bulkHeaders = [];
    extState.bulkRawRows = [];
    extState.bulkMapping = {};
    clearBulkSig();
    const mp = byId('bulkMappingPanel'); if (mp) mp.hidden = true;
    const bBox = byId('bulkPreviewBox'); if (bBox) bBox.hidden = true;
    const fInput = byId('bulkCertFileInput'); if (fInput) fInput.value = '';
    const fInfo = byId('bulkFileInfo'); if (fInfo) fInfo.hidden = true;
  } catch (e) {
    toast.err(e.message, 'Gagal Generate Massal');
  } finally {
    extState.bulkSubmitting = false;
    if (btn) btn.disabled = false;
  }
}

/** Muat daftar sertifikat eksternal terpaginasi beserta KPI dan opsi filter dari server. */
export async function loadExternalCertificates() {
  const q = (byId('extSearch')?.value || '').trim();
  const judul = byId('extJudulFilter')?.value || '';
  const instansi = byId('extInstansiFilter')?.value || '';
  const status = byId('extStatusFilter')?.value || '';
  const tahun = byId('extYearFilter')?.value || '';
  const sourceOrigin = byId('extSourceFilter')?.value || '';
  const kat = String(state.extKategoriFilter || '').toUpperCase();
  syncExtKategoriChrome();

  const params = new URLSearchParams({
    page: String(extState.page || 1),
    per_page: String(extState.perPage || 15),
  });
  if (q) params.set('q', q);
  if (judul) params.set('judul', judul);
  if (instansi) params.set('instansi', instansi);
  if (status) params.set('status', status);
  if (tahun) params.set('tahun', tahun);
  if (sourceOrigin) params.set('source_origin', sourceOrigin);
  if (kat) params.set('kategori', kat);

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
  const k = extState.kpi || {};
  const el = byId('extKpiGrid');
  if (!el) return;

  const totalSert = Number(k.total_sertifikat || 0);
  const aktifCnt = Number(k.total_aktif || 0);
  const alwaysCnt = Number(k.total_always_active || 0);
  const warnCnt = Number(k.total_warning || 0);
  const expCnt = Number(k.total_expired || 0);
  const noPdfCnt = Number(k.total_no_pdf || 0);
  const allEkst = byId('extCatAllCnt');
  const sertEkst = byId('extCatSertCnt');
  const pelEkst = byId('extCatPelCnt');
  if (allEkst) allEkst.textContent = Number(k.total_all_eksternal ?? totalSert).toLocaleString('id-ID');
  if (sertEkst) sertEkst.textContent = Number(k.total_sertifikasi ?? 0).toLocaleString('id-ID');
  if (pelEkst) pelEkst.textContent = Number(k.total_pelatihan ?? 0).toLocaleString('id-ID');

  el.innerHTML = [
    ['', 'Total Sertifikat', totalSert],
    ['aktif', `<span class="dot-indicator aktif"></span> Aktif${alwaysCnt ? ` (${alwaysCnt} Tetap)` : ''}`, aktifCnt],
    [warnCnt ? 'warn' : '', '<span class="dot-indicator warn"></span> Jatuh Tempo ≤ 60h', warnCnt],
    [expCnt ? 'danger' : '', '<span class="dot-indicator danger"></span> Expired', expCnt],
    [noPdfCnt ? 'warn' : '', 'Belum Ada Scan PDF', noPdfCnt],
  ].map(([cls, label, num]) => `<div class="kpi ${cls}"><div class="label">${label}</div><div class="num">${num}</div></div>`).join('');
}

function updateExtFilterDropdowns() {
  const opt = extState.filterOptions || {};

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

  const ySel = byId('extYearFilter');
  if (ySel && Array.isArray(opt.tahun)) {
    const prevY = ySel.value;
    const years = opt.tahun.map((yr) => String(yr));
    ySel.innerHTML = `<option value="">Semua Tahun</option>${years.map(yr => `<option value="${esc(yr)}">${esc(yr)}</option>`).join('')}`;
    if (years.includes(prevY)) ySel.value = prevY;
  }
}

function formatExtSourceLabel(origin) {
  switch (String(origin || '').toUpperCase()) {
    case 'MIGRATED_NON_NID_SERTIFIKASI':
      return 'Tanpa NID · Sertifikasi';
    case 'MIGRATED_NON_NID_PELATIHAN':
      return 'Tanpa NID · Pelatihan';
    case 'MIGRATED_NON_NID_RIWAYAT':
      return 'Tanpa NID · Riwayat';
    case 'DEMOTED_INTERNAL_SERTIFIKASI':
      return 'Demote · Sertifikasi';
    case 'DEMOTED_INTERNAL_PELATIHAN':
      return 'Demote · Pelatihan';
    default:
      return 'Studio Eksternal';
  }
}

function renderExtSourceBadge(origin) {
  const label = formatExtSourceLabel(origin);
  const up = String(origin || '').toUpperCase();
  const isArchive = up.startsWith('MIGRATED_NON_NID_') || up.startsWith('DEMOTED_INTERNAL_');
  const cls = isArchive ? 'badge-non-nid' : 'badge-rc';
  return `<span class="${cls}">${esc(label)}</span>`;
}

function syncExtBulkBar() {
  const bar = byId('extBulkBar');
  const cntEl = byId('extBulkCount');
  const revokeBtn = byId('extBulkRevokeBtn');
  const deleteBtn = byId('extBulkDeleteBtn');
  const canEdit = canManage();
  const adminOnly = isAdmin();
  const n = extState.selectedIds ? extState.selectedIds.size : 0;
  if (bar) bar.hidden = !canEdit || n === 0;
  if (cntEl) cntEl.textContent = `${n} dipilih`;
  if (revokeBtn) revokeBtn.hidden = !adminOnly;
  if (deleteBtn) deleteBtn.hidden = !adminOnly;
}

function toggleExtRowSelect(el) {
  const id = Number(el?.dataset?.id || 0);
  if (!id) return;
  if (el.checked) extState.selectedIds.add(id);
  else extState.selectedIds.delete(id);
  syncExtBulkBar();
  renderExtTable();
}

function toggleExtSelectAll(el) {
  const items = extState.items || [];
  items.forEach((it) => {
    const cid = Number(it.id_sertifikat_eksternal);
    if (el.checked) extState.selectedIds.add(cid);
    else extState.selectedIds.delete(cid);
  });
  syncExtBulkBar();
  renderExtTable();
}

function clearExtSelection() {
  extState.selectedIds.clear();
  syncExtBulkBar();
  renderExtTable();
}

function renderExtTable() {
  const tbl = byId('extCertTable');
  if (!tbl) return;

  const items = extState.items;
  const canEdit = canManage();
  if (!items || items.length === 0) {
    tbl.innerHTML = `<tbody>${emptyRow(canEdit ? 10 : 9, 'Belum ada data sertifikat eksternal yang cocok.')}</tbody>`;
    syncExtBulkBar();
    return;
  }

  const startNum = ((extState.page - 1) * extState.perPage);
  const allChecked = items.length > 0 && items.every((it) => extState.selectedIds.has(Number(it.id_sertifikat_eksternal)));

  tbl.innerHTML = `
    <thead>
      <tr>
        ${canEdit ? `<th class="sel-col"><input type="checkbox" aria-label="Pilih semua sertifikat eksternal" data-change="toggleExtSelectAll" ${allChecked ? 'checked' : ''}></th>` : ''}
        <th style="width:40px;">No</th>
        <th>Peserta &amp; Instansi</th>
        <th>Sertifikat &amp; No.</th>
        <th>Penyelenggara</th>
        <th>Terbit</th>
        <th>Berlaku s/d</th>
        <th>Sisa</th>
        <th>Status</th>
        <th style="text-align:center;width:140px;">Aksi</th>
      </tr>
    </thead>
    <tbody>
      ${items.map((item, idx) => {
        const cid = Number(item.id_sertifikat_eksternal);
        const isChecked = extState.selectedIds.has(cid);
        const statusCell = item.is_revoked
          ? `<span class="status expired" ${item.revoked_reason ? `title="Alasan: ${esc(item.revoked_reason)}"` : ''}>DICABUT</span>`
          : statusPill(item.status_masa_berlaku);

        const revokeBtnHtml = item.is_revoked
          ? `<button type="button" class="icon-btn renew manage-only" title="Pulihkan Status Sertifikat" aria-label="Pulihkan" data-action="restoreExtCert" data-id="${esc(cid)}" data-nama="${esc(item.nama_peserta)}" ${canEdit ? '' : 'hidden'}>${ICON.restore}</button>`
          : `<button type="button" class="icon-btn danger manage-only" title="Cabut (Revoke) Sertifikat" aria-label="Cabut" data-action="revokeExtCert" data-id="${esc(cid)}" data-nama="${esc(item.nama_peserta)}" ${canEdit ? '' : 'hidden'}>${ICON.slash}</button>`;

        const berlakuLabel = Number(item.masa_berlaku_tahun || 0) === 0 || !item.tgl_expired
          ? 'Selamanya'
          : fmtDate(item.tgl_expired);

        const isMigrated = String(item.source_origin || '').toUpperCase().startsWith('MIGRATED_NON_NID_');
        const signerLine = item.nama_penandatangan
          ? `Atasan: <b>${esc(item.nama_penandatangan)}</b>`
          : (isMigrated ? 'Arsip Migrasi Tanpa NID' : 'Atasan: <b>WILLY SISKA</b>');
        const verifyBtnHtml = item.qr_token
          ? `<button type="button" class="icon-btn text-accent-info" title="Buka Halaman Verifikasi QR Resmi" aria-label="Verifikasi QR" data-action="openVerifyPage" data-token="${esc(item.qr_token)}">${ICON.qr}</button>`
          : '';

        return `
          <tr>
            ${canEdit ? `<td class="sel-col"><input type="checkbox" aria-label="Pilih ${esc(item.nama_peserta)}" data-change="toggleExtRowSelect" data-id="${esc(cid)}" ${isChecked ? 'checked' : ''}></td>` : ''}
            <td>${startNum + idx + 1}</td>
            <td>
              <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
                <button type="button" class="link-cell" data-action="openExtPersonModal" data-id="${esc(cid)}" title="Buka Profil Peserta &amp; Reklasifikasi">
                  <b>${esc(item.nama_peserta)}</b>
                </button>
                ${renderExtSourceBadge(item.source_origin)}
                <span class="badge-subtle">${String(item.kategori_sertifikat || 'PELATIHAN').toUpperCase() === 'SERTIFIKASI' ? 'Sertifikasi' : 'Pelatihan'}</span>
              </div>
              <small class="muted-block">${esc(item.instansi || '—')}${item.nid ? ` · NID ${esc(item.nid)}` : ''}${item.email ? ` · ${esc(item.email)}` : ''}</small>
            </td>
            <td>
              <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;margin-bottom:2px;">
                <span><b>${esc(item.judul_pelatihan)}</b></span>
                ${item.predikat ? `<span class="badge-subtle">${esc(item.predikat)}</span>` : ''}
                ${item.id_template ? `<span class="badge-subtle">Template #${esc(item.id_template)}</span>` : ''}
              </div>
              <small class="muted-block"><code class="wrap">${esc(item.nomor_sertifikat)}</code>${item.tgl_pelaksanaan ? ` · ${esc(item.tgl_pelaksanaan)}` : ''}</small>
            </td>
            <td>
              <div>${esc(item.penyelenggara || 'PT PLN Nusantara Power Services')}</div>
              <small class="muted-block">${signerLine}</small>
            </td>
            <td class="nowrap">${fmtDate(item.tgl_terbit)}</td>
            <td class="nowrap">${berlakuLabel}</td>
            <td>${sisaBar(item.sisa_hari)}</td>
            <td>${statusCell}</td>
            <td class="nowrap row-actions" style="text-align:center;">
              <button type="button" class="icon-btn edit manage-only" title="Edit Data & Atasan" aria-label="Edit Data" data-action="openEditExtModal" data-id="${esc(cid)}" ${canEdit ? '' : 'hidden'}>
                ${ICON.edit}
              </button>
              ${verifyBtnHtml}
              <button type="button" class="icon-btn pdf ${item.has_pdf ? '' : 'no-pdf'}" title="${item.has_pdf ? 'Pratinjau PDF' : 'Belum ada scan PDF'}" aria-label="Pratinjau PDF" data-action="previewExtPdf" data-id="${esc(cid)}">
                ${ICON.pdf}
              </button>
              <button type="button" class="icon-btn" title="Unduh PDF" aria-label="Unduh PDF" data-action="downloadExtPdf" data-id="${esc(cid)}">
                ${ICON.download}
              </button>
              ${revokeBtnHtml}
              <button type="button" class="icon-btn danger" title="Hapus Sertifikat" aria-label="Hapus" data-action="deleteExtCert" data-id="${esc(cid)}" data-nama="${esc(item.nama_peserta)}" ${canEdit ? '' : 'hidden'}>
                ${ICON.trash}
              </button>
            </td>
          </tr>
        `;
      }).join('')}
    </tbody>
  `;
  syncExtBulkBar();
}

// ==============================================================================
// MODAL PROFIL PESERTA EKSTERNAL, UBAH MASSAL & REKLASIFIKASI TWO-WAY
// ==============================================================================

async function openExtPersonModal(el) {
  const id = Number(el?.dataset?.id || 0);
  if (!id) return;
  openModal(`<div class="skeleton-line tall"></div><p class="muted">Memuat profil peserta dan pencocokan Pegawai...</p>`, {
    wide: true,
    label: 'Profil Peserta & Reklasifikasi',
  });

  try {
    await ensureMasterAndJabatanOptions();
    const res = await api.get(`/api/sertifikat-eksternal/person?id_sertifikat=${encodeURIComponent(id)}`);
    const person = res?.person || {};
    const items = res?.items || [];
    const matched = res?.matched_pegawai || [];
    const defaultNid = person.nid || (matched[0] ? matched[0].nid : '');

    extState.personModal = {
      person,
      items,
      matched_pegawai: matched,
      selectedIds: new Set([id]),
      searchResults: matched,
      selectedNid: defaultNid,
    };
    renderExtPersonModalContent();
  } catch (e) {
    closeModal();
    toast.err(e.message, 'Gagal Memuat Profil Peserta');
  }
}

function renderExtPersonModalContent(bannerMessage = '') {
  const pm = extState.personModal;
  if (!pm) return;
  const p = pm.person || {};
  const items = pm.items || [];
  const canEdit = canManage();
  const allChecked = items.length > 0 && items.every((it) => pm.selectedIds.has(Number(it.id_sertifikat_eksternal)));
  const effNid = (pm.selectedNid || p.nid || '').trim().toUpperCase();
  const hasOfficialNid = Boolean(effNid && !isSyntheticNidValue(effNid));

  const itemsTableHtml = items.length
    ? `<div class="table-scroll-container-sm" style="margin-bottom:14px;">
        <table class="mini-table">
          <thead>
            <tr>
              ${canEdit ? `<th class="sel-col"><input type="checkbox" aria-label="Pilih semua sertifikat peserta" data-change="toggleExtPersonSelectAll" ${allChecked ? 'checked' : ''}></th>` : ''}
              <th>Judul &amp; Nomor</th>
              <th>Sumber</th>
              <th>Penyelenggara</th>
              <th>Terbit / Berlaku</th>
              <th>PDF</th>
            </tr>
          </thead>
          <tbody>
            ${items.map((it) => {
              const cid = Number(it.id_sertifikat_eksternal);
              const chk = pm.selectedIds.has(cid);
              const expTxt = Number(it.masa_berlaku_tahun || 0) === 0 || !it.tgl_expired ? 'Selamanya' : fmtDate(it.tgl_expired);
              return `
                <tr>
                  ${canEdit ? `<td class="sel-col"><input type="checkbox" aria-label="Pilih ${esc(it.judul_pelatihan)}" data-change="toggleExtPersonItem" data-id="${esc(cid)}" ${chk ? 'checked' : ''}></td>` : ''}
                  <td>
                    <b>${esc(it.judul_pelatihan)}</b>
                    <small class="muted-block"><code>${esc(it.nomor_sertifikat)}</code>${it.nid ? ` · NID ${esc(it.nid)}` : ''}</small>
                  </td>
                  <td>${renderExtSourceBadge(it.source_origin)}</td>
                  <td>${esc(it.penyelenggara || '-')}</td>
                  <td class="nowrap">${fmtDate(it.tgl_terbit)}<small class="muted-block">s/d ${esc(expTxt)}</small></td>
                  <td>
                    <button type="button" class="icon-btn pdf ${it.has_pdf ? '' : 'no-pdf'}" title="${it.has_pdf ? 'Pratinjau PDF' : 'Belum ada scan PDF'}" aria-label="PDF" data-action="previewExtPdf" data-id="${esc(cid)}">${ICON.pdf}</button>
                  </td>
                </tr>
              `;
            }).join('')}
          </tbody>
        </table>
      </div>`
    : `<div class="callout aktif" style="margin-bottom:14px;">Seluruh sertifikat eksternal peserta ini sudah dipindahkan atau belum ada sertifikat aktif tersisa.</div>`;

  const actionControlsHtml = canEdit ? `
    <div class="cert-panel-box" style="padding:14px;">
      <h4 class="cert-panel-title" style="margin:0 0 10px 0;font-size:0.9rem;">
        ${ICON.sliders}<span>Pengaturan Penautan NID, Metadata &amp; Reklasifikasi Internal</span>
      </h4>
      <div style="display:grid;grid-template-columns:repeat(auto-fit, minmax(240px, 1fr));gap:12px;margin-bottom:12px;">
        <div>
          <label for="extPersonTargetMode" style="display:block;margin-bottom:4px;font-weight:600;font-size:0.8rem;">Keterangan / Arah Tindakan</label>
          <select id="extPersonTargetMode" data-change="onExtPersonTargetModeChange" style="width:100%;">
            <option value="EKSTERNAL">Eksternal — Ubah Metadata / Tautkan NID Massal</option>
            <option value="INTERNAL_AUTO">Internal — Pindahkan Otomatis (Sertifikasi / Pelatihan)</option>
            <option value="INTERNAL_SERTIFIKASI">Internal — Pindahkan ke Data Sertifikasi</option>
            <option value="INTERNAL_PELATIHAN">Internal — Pindahkan ke Data Pelatihan</option>
          </select>
        </div>
        <div>
          <label for="extPersonNid" style="display:block;margin-bottom:4px;font-weight:600;font-size:0.8rem;">NID Pegawai Resmi Target</label>
          <input type="text" id="extPersonNid" value="${esc(effNid)}" data-input="onExtPersonNidInput" placeholder="Masukkan atau pilih NID resmi..." style="width:100%;" autocomplete="off">
        </div>
      </div>

      <div style="margin-bottom:10px;">
        <label for="extPersonPegSearch" style="display:block;margin-bottom:4px;font-weight:600;font-size:0.8rem;">Cari Pegawai PLN NPS (Autocomplete NID / Nama)</label>
        <input type="search" id="extPersonPegSearch" data-input="searchExtPersonPegawai" data-debounce="250" placeholder="Ketik NID atau Nama Pegawai terdaftar..." style="width:100%;" autocomplete="off">
      </div>
      <div id="extPersonPegResults" style="max-height:150px;overflow-y:auto;margin-bottom:10px;">
        ${renderPegawaiSuggestionListHtml(pm.searchResults || [], 'pickExtPersonPegawai', 'Belum ada kecocokan pegawai otomatis. Cari NID/Nama di atas atau buat pegawai baru.')}
      </div>

      <div id="extPersonExternalFields" style="padding-top:10px;border-top:1px solid var(--border-color,#e2e8f0);">
        <div style="display:grid;grid-template-columns:repeat(auto-fit, minmax(200px, 1fr));gap:10px;">
          <div>
            <label for="extPersonBulkNama" style="display:block;margin-bottom:4px;font-weight:600;font-size:0.78rem;">Ubah Nama Peserta (Opsional)</label>
            <input type="text" id="extPersonBulkNama" placeholder="Kosongkan agar tetap" style="width:100%;">
          </div>
          <div>
            <label for="extPersonBulkInstansi" style="display:block;margin-bottom:4px;font-weight:600;font-size:0.78rem;">Ubah Instansi (Opsional)</label>
            <input type="text" id="extPersonBulkInstansi" placeholder="Kosongkan agar tetap" style="width:100%;">
          </div>
          <div>
            <label for="extPersonBulkPeny" style="display:block;margin-bottom:4px;font-weight:600;font-size:0.78rem;">Ubah Penyelenggara (Opsional)</label>
            <input type="text" id="extPersonBulkPeny" placeholder="Kosongkan agar tetap" style="width:100%;">
          </div>
          <div>
            <label for="extPersonBulkMasa" style="display:block;margin-bottom:4px;font-weight:600;font-size:0.78rem;">Ubah Masa Berlaku (Opsional)</label>
            <select id="extPersonBulkMasa" style="width:100%;">
              <option value="">-- Tidak Diubah --</option>
              <option value="0">Berlaku Selamanya (0 Thn)</option>
              <option value="1">1 Tahun</option>
              <option value="2">2 Tahun</option>
              <option value="3">3 Tahun</option>
              <option value="5">5 Tahun</option>
            </select>
          </div>
        </div>
      </div>

      <div id="extPersonInternalFields" hidden style="padding-top:10px;border-top:1px solid var(--border-color,#e2e8f0);">
        <div style="display:grid;grid-template-columns:repeat(auto-fit, minmax(240px, 1fr));gap:10px;margin-bottom:8px;">
          <div id="extPersonJenisWrap">
            <label for="extPersonJenisSert" style="display:block;margin-bottom:4px;font-weight:600;font-size:0.78rem;">Master Jenis Sertifikasi (Opsional)</label>
            <select id="extPersonJenisSert" style="width:100%;">${buildMasterJenisOptionsHtml()}</select>
          </div>
          <div style="display:flex;align-items:flex-end;">
            <label class="adj-check-label">
              <input type="checkbox" id="extPersonCreatePegawai" data-change="onExtPersonCreatePegawaiToggle">
              <span>Buat Pegawai baru jika NID belum terdaftar</span>
            </label>
          </div>
        </div>
        <div id="extPersonNewPegWrap" hidden style="display:grid;grid-template-columns:repeat(auto-fit, minmax(190px, 1fr));gap:10px;margin-top:8px;">
          <div>
            <label for="extPersonNewNama" style="display:block;margin-bottom:4px;font-weight:600;font-size:0.78rem;">Nama Pegawai Baru</label>
            <input type="text" id="extPersonNewNama" value="${esc(p.nama_peserta || '')}" style="width:100%;">
          </div>
          <div>
            <label for="extPersonNewUnit" style="display:block;margin-bottom:4px;font-weight:600;font-size:0.78rem;">Unit Kerja</label>
            <input type="text" id="extPersonNewUnit" value="${esc(p.instansi || 'PT PLN Nusantara Power Services')}" style="width:100%;">
          </div>
          <div>
            <label for="extPersonNewEmail" style="display:block;margin-bottom:4px;font-weight:600;font-size:0.78rem;">Email Korporat</label>
            <input type="email" id="extPersonNewEmail" value="${esc(p.email || '')}" placeholder="nama@plnnusantarapower.co.id" style="width:100%;">
          </div>
          <div>
            <label for="extPersonNewJabatan" style="display:block;margin-bottom:4px;font-weight:600;font-size:0.78rem;">Kode Jabatan</label>
            <select id="extPersonNewJabatan" style="width:100%;">${buildJabatanOptionsHtml()}</select>
          </div>
        </div>
      </div>
    </div>
  ` : '';

  openModal(`
    <div class="ext-person-modal">
      <div class="dossier-head" style="margin-bottom:12px;">
        <div>
          <span class="eyebrow">Profil Peserta Eksternal &amp; Reklasifikasi</span>
          <div class="dossier-title-row" style="margin-top:4px;">
            <h3 style="margin:0;">${esc(p.nama_peserta || 'Peserta')}</h3>
            ${effNid ? `<span class="badge-rc">${esc(effNid)}</span>` : '<span class="badge-non-nid">Belum Bertaut NID</span>'}
            <span class="badge-subtle">${items.length} Sertifikat Aktif</span>
          </div>
          <div class="muted" style="margin-top:4px;">${esc(p.instansi || '—')}${p.email ? ` · ${esc(p.email)}` : ''}${p.no_telepon ? ` · ${esc(p.no_telepon)}` : ''}</div>
        </div>
        <div class="modal-actions-inline">
          <button type="button" class="btn btn-outline btn-sm" id="btnExtPersonOpenPegawai" data-action="openPersonil" data-nid="${esc(effNid)}" ${hasOfficialNid ? '' : 'disabled title="Pilih atau isi NID pegawai resmi terlebih dahulu"'}>Buka Profil Pegawai</button>
        </div>
      </div>

      ${bannerMessage ? `<div class="callout aktif" style="margin-bottom:12px;">${esc(bannerMessage)}</div>` : ''}

      ${itemsTableHtml}
      ${actionControlsHtml}

      <div class="modal-actions" style="justify-content:flex-end;gap:8px;flex-wrap:wrap;margin-top:14px;">
        <button type="button" class="btn btn-outline" data-action="closeModal">Tutup</button>
        ${canEdit && items.length > 0 ? `
          <button type="button" class="btn btn-primary" id="btnExtPersonApplySelected" data-action="applyExtPersonAction" data-scope="selected">Terapkan ke Item Dipilih</button>
          <button type="button" class="btn btn-outline" id="btnExtPersonApplyAll" data-action="applyExtPersonAction" data-scope="all">Ubah Massal Semua Sertifikat Orang Ini</button>
        ` : ''}
      </div>
    </div>
  `, {
    wide: true,
    label: `Profil Peserta: ${p.nama_peserta || 'Eksternal'}`,
  });
}

function toggleExtPersonItem(el) {
  const pm = extState.personModal;
  if (!pm) return;
  const id = Number(el?.dataset?.id || 0);
  if (!id) return;
  if (el.checked) pm.selectedIds.add(id);
  else pm.selectedIds.delete(id);
}

function toggleExtPersonSelectAll(el) {
  const pm = extState.personModal;
  if (!pm) return;
  (pm.items || []).forEach((it) => {
    const cid = Number(it.id_sertifikat_eksternal);
    if (el.checked) pm.selectedIds.add(cid);
    else pm.selectedIds.delete(cid);
  });
  document.querySelectorAll('[data-change="toggleExtPersonItem"]').forEach((cb) => {
    cb.checked = Boolean(el.checked);
  });
}

function onExtPersonTargetModeChange() {
  const mode = byId('extPersonTargetMode')?.value || 'EKSTERNAL';
  const extBox = byId('extPersonExternalFields');
  const intBox = byId('extPersonInternalFields');
  const jenisWrap = byId('extPersonJenisWrap');
  if (extBox) extBox.hidden = mode !== 'EKSTERNAL';
  if (intBox) intBox.hidden = mode === 'EKSTERNAL';
  if (jenisWrap) jenisWrap.hidden = mode === 'INTERNAL_PELATIHAN';
}

function onExtPersonCreatePegawaiToggle() {
  const checked = Boolean(byId('extPersonCreatePegawai')?.checked);
  const wrap = byId('extPersonNewPegWrap');
  if (wrap) wrap.hidden = !checked;
}

function onExtPersonNidInput(el) {
  const nid = (el?.value || '').trim().toUpperCase();
  if (extState.personModal) extState.personModal.selectedNid = nid;
  const btn = byId('btnExtPersonOpenPegawai');
  if (btn) {
    const valid = Boolean(nid && !isSyntheticNidValue(nid));
    btn.dataset.nid = valid ? nid : '';
    btn.disabled = !valid;
  }
}

async function searchExtPersonPegawai(el) {
  const wrap = byId('extPersonPegResults');
  if (!wrap) return;
  const q = (el?.value || '').trim();
  if (!q) {
    const fallback = extState.personModal?.matched_pegawai || [];
    wrap.innerHTML = renderPegawaiSuggestionListHtml(fallback, 'pickExtPersonPegawai', 'Ketik NID atau Nama Pegawai...');
    return;
  }
  try {
    const rows = await fetchOfficialPegawaiSearch(q);
    if (extState.personModal) extState.personModal.searchResults = rows;
    wrap.innerHTML = renderPegawaiSuggestionListHtml(rows, 'pickExtPersonPegawai', 'Pegawai ber-NID resmi tidak ditemukan.');
  } catch (e) {
    wrap.innerHTML = `<div class="muted" style="font-size:0.8rem;">${esc(e.message)}</div>`;
  }
}

function pickExtPersonPegawai(el) {
  const nid = (el?.dataset?.nid || '').trim().toUpperCase();
  const nama = (el?.dataset?.nama || '').trim();
  const unit = (el?.dataset?.unit || '').trim();
  const email = (el?.dataset?.email || '').trim();
  const nidInp = byId('extPersonNid');
  if (nidInp) nidInp.value = nid;
  if (extState.personModal) extState.personModal.selectedNid = nid;
  if (nama && byId('extPersonNewNama')) byId('extPersonNewNama').value = nama;
  if (unit && byId('extPersonNewUnit')) byId('extPersonNewUnit').value = unit;
  if (email && byId('extPersonNewEmail')) byId('extPersonNewEmail').value = email;
  onExtPersonNidInput(nidInp);
  toast.info(`Pegawai ${nama || nid} (${nid}) dipilih.`, 'Pegawai Terpilih');
}

async function applyExtPersonAction(el) {
  const pm = extState.personModal;
  if (!pm) return;
  const scope = el?.dataset?.scope === 'all' ? 'all' : 'selected';
  const ids = scope === 'all'
    ? (pm.items || []).map((it) => Number(it.id_sertifikat_eksternal))
    : [...pm.selectedIds];

  if (!ids.length) {
    toast.warn('Centang minimal satu sertifikat terlebih dahulu.', 'Belum Ada Pilihan');
    return;
  }

  const mode = byId('extPersonTargetMode')?.value || 'EKSTERNAL';
  const nid = (byId('extPersonNid')?.value || '').trim().toUpperCase();
  if (nid && isSyntheticNidValue(nid)) {
    toast.err('NID tidak boleh berformat NON-NID-*. Gunakan NID resmi.', 'NID Tidak Valid');
    byId('extPersonNid')?.focus();
    return;
  }

  await withBusy(el, 'Memproses...', async () => {
    try {
      let msg = '';
      if (mode === 'EKSTERNAL') {
        const body = scope === 'all'
          ? { match_all_for_person: true, source_id: pm.person?.id_sertifikat_acuan, person_name: pm.person?.nama_peserta }
          : { ids };
        if (nid) body.nid = nid;
        const bNama = (byId('extPersonBulkNama')?.value || '').trim();
        const bInst = (byId('extPersonBulkInstansi')?.value || '').trim();
        const bPeny = (byId('extPersonBulkPeny')?.value || '').trim();
        const bMasa = byId('extPersonBulkMasa')?.value;
        if (bNama) body.nama_peserta = bNama;
        if (bInst) body.instansi = bInst;
        if (bPeny) body.penyelenggara = bPeny;
        if (bMasa !== undefined && bMasa !== '') body.masa_berlaku_tahun = parseInt(bMasa, 10);

        const res = await api.patch('/api/sertifikat-eksternal/bulk-update', body);
        msg = res?.message || 'Metadata sertifikat peserta berhasil diperbarui.';
      } else {
        if (!nid) {
          toast.err('NID resmi pegawai wajib diisi untuk memindahkan sertifikat ke Internal.', 'NID Wajib Diisi');
          byId('extPersonNid')?.focus();
          return;
        }
        const targetTypeMap = {
          INTERNAL_AUTO: 'auto',
          INTERNAL_SERTIFIKASI: 'sertifikasi',
          INTERNAL_PELATIHAN: 'pelatihan',
        };
        const jenisVal = byId('extPersonJenisSert')?.value;
        const createPeg = Boolean(byId('extPersonCreatePegawai')?.checked);
        const jabVal = byId('extPersonNewJabatan')?.value;

        const body = {
          ...(scope === 'all'
            ? { match_all_for_person: true, source_id: pm.person?.id_sertifikat_acuan, person_name: pm.person?.nama_peserta }
            : { ids }),
          nid,
          target_type: targetTypeMap[mode] || 'auto',
          id_jenis_sertifikasi: jenisVal ? parseInt(jenisVal, 10) : null,
          create_pegawai_if_missing: createPeg,
          nama_lengkap: (byId('extPersonNewNama')?.value || pm.person?.nama_peserta || '').trim() || null,
          unit_kerja: (byId('extPersonNewUnit')?.value || pm.person?.instansi || '').trim() || null,
          email_korporat: (byId('extPersonNewEmail')?.value || pm.person?.email || '').trim() || null,
          id_jabatan: jabVal ? parseInt(jabVal, 10) : null,
        };
        const res = await api.post('/api/sertifikat-eksternal/reclassify-to-internal', body);
        ids.forEach((cid) => extState.selectedIds.delete(Number(cid)));
        await syncData({ silent: true });
        msg = res?.message || 'Sertifikat berhasil direklasifikasi ke Internal.';
      }

      toast.ok(msg, 'Berhasil');
      await loadExternalCertificates();

      const qParams = new URLSearchParams();
      if (nid) qParams.set('nid', nid);
      const latestName = (byId('extPersonBulkNama')?.value || '').trim() || pm.person?.nama_peserta || '';
      if (latestName) qParams.set('nama', latestName);
      try {
        const refreshed = await api.get(`/api/sertifikat-eksternal/person?${qParams.toString()}`);
        extState.personModal = {
          person: refreshed?.person || { ...pm.person, nid: nid || pm.person?.nid },
          items: refreshed?.items || [],
          matched_pegawai: refreshed?.matched_pegawai || pm.matched_pegawai,
          selectedIds: new Set(),
          searchResults: refreshed?.matched_pegawai || pm.searchResults,
          selectedNid: nid || refreshed?.person?.nid || pm.selectedNid,
        };
        renderExtPersonModalContent(msg);
      } catch (_) {
        closeModal();
      }
    } catch (e) {
      toast.err(e.message, 'Gagal Memproses');
    }
  });
}

// ==============================================================================
// MODAL UBAH MASSAL, REKLASIFIKASI, REVOKE & HAPUS MASSAL DARI #extBulkBar
// ==============================================================================

function openExtBulkRevokeModal() {
  if (!isAdmin()) {
    toast.err('Aksi revoke massal hanya dapat dilakukan oleh Admin TDC.', 'Akses Ditolak');
    return;
  }
  const ids = [...extState.selectedIds];
  if (!ids.length) {
    toast.warn('Pilih minimal satu sertifikat terlebih dahulu.', 'Belum Ada Pilihan');
    return;
  }
  openModal(`
    <div class="cert-edit-form">
      <div class="preview-head" style="margin-bottom:14px;">
        <div>
          <span class="eyebrow">Cabut Status Keaslian Massal (Admin)</span>
          <h3 style="margin:4px 0 0 0;">Revoke ${ids.length} Sertifikat Terpilih</h3>
          <span class="muted" style="font-size:0.84rem;">Sertifikat yang dicabut akan ditandai tidak berlaku pada portal verifikasi QR. Status dapat dipulihkan satu per satu bila diperlukan.</span>
        </div>
      </div>
      <div style="margin-bottom:14px;">
        <label for="bulkRevokeReason" style="display:block;margin-bottom:4px;font-weight:600;font-size:0.8rem;">Alasan Pencabutan</label>
        <textarea id="bulkRevokeReason" rows="3" style="width:100%;" placeholder="Contoh: Salah penerbitan / digantikan versi baru">Dicabut massal oleh administrator TDC</textarea>
      </div>
      <div class="modal-actions" style="justify-content:flex-end;gap:8px;">
        <button type="button" class="btn btn-outline" data-action="closeModal">Batal</button>
        <button type="button" class="btn btn-danger" id="btnSubmitExtBulkRevoke" data-action="submitExtBulkRevoke">Cabut ${ids.length} Sertifikat</button>
      </div>
    </div>
  `, { label: 'Revoke Massal Sertifikat Eksternal' });
}

async function submitExtBulkRevoke() {
  if (!isAdmin()) return;
  const ids = [...extState.selectedIds];
  if (!ids.length) return;
  const reason = (byId('bulkRevokeReason')?.value || '').trim() || 'Dicabut massal oleh administrator TDC';
  const btn = byId('btnSubmitExtBulkRevoke');
  await withBusy(btn, 'Mencabut...', async () => {
    try {
      const res = await api.post('/api/sertifikat-eksternal/bulk-revoke', { ids, reason });
      toast.ok(res.message || `${ids.length} sertifikat berhasil dicabut.`, 'Revoke Massal Selesai');
      closeModal();
      extState.selectedIds.clear();
      syncExtBulkBar();
      await loadExternalCertificates();
    } catch (e) {
      toast.err(e.message || 'Gagal melakukan revoke massal.', 'Revoke Massal Gagal');
    }
  });
}

async function confirmExtBulkDelete() {
  if (!isAdmin()) {
    toast.err('Aksi hapus massal hanya dapat dilakukan oleh Admin TDC.', 'Akses Ditolak');
    return;
  }
  const ids = [...extState.selectedIds];
  if (!ids.length) {
    toast.warn('Pilih minimal satu sertifikat terlebih dahulu.', 'Belum Ada Pilihan');
    return;
  }
  const ok = await confirmDialog({
    title: `Hapus ${ids.length} Sertifikat Eksternal?`,
    message: `Sebanyak ${ids.length} sertifikat eksternal terpilih akan dinonaktifkan dari daftar aktif (soft-delete). Jejak audit tetap tersimpan.`,
    okText: `Hapus ${ids.length} Data`,
    danger: true,
  });
  if (!ok) return;
  try {
    const res = await api.post('/api/sertifikat-eksternal/bulk-delete', { ids });
    toast.ok(res.message || `${ids.length} sertifikat eksternal berhasil dihapus.`, 'Hapus Massal Selesai');
    extState.selectedIds.clear();
    syncExtBulkBar();
    await loadExternalCertificates();
  } catch (e) {
    toast.err(e.message || 'Gagal melakukan hapus massal.', 'Hapus Massal Gagal');
  }
}

function openExtBulkEditModal() {
  const ids = [...extState.selectedIds];
  if (!ids.length) {
    toast.warn('Centang minimal satu sertifikat di tabel terlebih dahulu.', 'Belum Ada Pilihan');
    return;
  }
  openModal(`
    <div class="cert-edit-form">
      <div class="preview-head" style="margin-bottom:14px;">
        <div>
          <span class="eyebrow">Ubah Massal Metadata Sertifikat Eksternal</span>
          <h3 style="margin:4px 0 0 0;">Perbarui ${ids.length} Sertifikat Terpilih</h3>
          <span class="muted" style="font-size:0.84rem;">Kosongkan field yang tidak ingin diubah. Scan PDF asli tidak akan ditimpa.</span>
        </div>
      </div>
      <div style="display:grid;grid-template-columns:repeat(auto-fit, minmax(220px, 1fr));gap:12px;margin-bottom:16px;">
        <div>
          <label for="bulkEditExtNid" style="display:block;margin-bottom:4px;font-weight:600;font-size:0.82rem;">NID Peserta (Opsional)</label>
          <input type="text" id="bulkEditExtNid" placeholder="Biarkan kosong jika tetap" style="width:100%;" autocomplete="off">
        </div>
        <div>
          <label for="bulkEditExtNama" style="display:block;margin-bottom:4px;font-weight:600;font-size:0.82rem;">Nama Peserta (Opsional)</label>
          <input type="text" id="bulkEditExtNama" placeholder="Biarkan kosong jika tetap" style="width:100%;" autocomplete="off">
        </div>
        <div>
          <label for="bulkEditExtInstansi" style="display:block;margin-bottom:4px;font-weight:600;font-size:0.82rem;">Instansi / Perusahaan (Opsional)</label>
          <input type="text" id="bulkEditExtInstansi" placeholder="Biarkan kosong jika tetap" style="width:100%;" autocomplete="off">
        </div>
        <div>
          <label for="bulkEditExtPeny" style="display:block;margin-bottom:4px;font-weight:600;font-size:0.82rem;">Penyelenggara (Opsional)</label>
          <input type="text" id="bulkEditExtPeny" placeholder="Biarkan kosong jika tetap" style="width:100%;" autocomplete="off">
        </div>
        <div>
          <label for="bulkEditExtSignerNama" style="display:block;margin-bottom:4px;font-weight:600;font-size:0.82rem;">Nama Penandatangan / Atasan (Opsional)</label>
          <input type="text" id="bulkEditExtSignerNama" placeholder="Biarkan kosong jika tetap" style="width:100%;" autocomplete="off">
        </div>
        <div>
          <label for="bulkEditExtSignerJabatan" style="display:block;margin-bottom:4px;font-weight:600;font-size:0.82rem;">Jabatan Penandatangan (Opsional)</label>
          <input type="text" id="bulkEditExtSignerJabatan" placeholder="Biarkan kosong jika tetap" style="width:100%;" autocomplete="off">
        </div>
        <div>
          <label for="bulkEditExtKategori" style="display:block;margin-bottom:4px;font-weight:600;font-size:0.82rem;">Kategori Eksternal (Opsional)</label>
          <select id="bulkEditExtKategori" style="width:100%;">
            <option value="">-- Tidak Diubah --</option>
            <option value="SERTIFIKASI">Sertifikat Sertifikasi</option>
            <option value="PELATIHAN">Sertifikat Pelatihan</option>
          </select>
        </div>
        <div>
          <label for="bulkEditExtMasa" style="display:block;margin-bottom:4px;font-weight:600;font-size:0.82rem;">Masa Berlaku (Opsional)</label>
          <select id="bulkEditExtMasa" style="width:100%;">
            <option value="">-- Tidak Diubah --</option>
            <option value="0">Berlaku Selamanya (0 Thn)</option>
            <option value="1">1 Tahun</option>
            <option value="2">2 Tahun</option>
            <option value="3">3 Tahun</option>
            <option value="5">5 Tahun</option>
          </select>
        </div>
      </div>
      <label class="adj-check-label" style="margin-bottom:14px;display:flex;align-items:flex-start;gap:8px;">
        <input type="checkbox" id="bulkEditExtRegenStudioPdf" checked style="margin-top:2px;">
        <span>Regenerate ulang PDF untuk sertifikat hasil <b>Studio Eksternal</b> agar nama/jabatan atasan baru ikut tercetak di PDF. <small class="muted">(Scan PDF arsip asli tidak akan ditimpa.)</small></span>
      </label>
      <div class="modal-actions" style="justify-content:flex-end;gap:8px;">
        <button type="button" class="btn btn-outline" data-action="closeModal">Batal</button>
        <button type="button" class="btn btn-primary" id="btnSubmitExtBulkEdit" data-action="submitExtBulkEdit">Simpan Perubahan Massal</button>
      </div>
    </div>
  `, { wide: true, label: 'Ubah Massal Sertifikat Eksternal' });
}

async function submitExtBulkEdit(btn) {
  const ids = [...extState.selectedIds];
  if (!ids.length) return;
  const nid = (byId('bulkEditExtNid')?.value || '').trim().toUpperCase();
  const nama = (byId('bulkEditExtNama')?.value || '').trim();
  const inst = (byId('bulkEditExtInstansi')?.value || '').trim();
  const peny = (byId('bulkEditExtPeny')?.value || '').trim();
  const signerNama = (byId('bulkEditExtSignerNama')?.value || '').trim();
  const signerJabatan = (byId('bulkEditExtSignerJabatan')?.value || '').trim();
  const masa = byId('bulkEditExtMasa')?.value;
  const katVal = byId('bulkEditExtKategori')?.value;
  const regenStudioPdf = Boolean(byId('bulkEditExtRegenStudioPdf')?.checked);

  if (nid && isSyntheticNidValue(nid)) {
    toast.err('NID tidak boleh berformat NON-NID-*.', 'NID Tidak Valid');
    return;
  }
  const body = { ids };
  if (nid) body.nid = nid;
  if (nama) body.nama_peserta = nama;
  if (inst) body.instansi = inst;
  if (peny) body.penyelenggara = peny;
  if (signerNama) body.nama_penandatangan = signerNama;
  if (signerJabatan) body.jabatan_penandatangan = signerJabatan;
  if (katVal === 'SERTIFIKASI' || katVal === 'PELATIHAN') body.kategori_sertifikat = katVal;
  if (masa !== undefined && masa !== '') body.masa_berlaku_tahun = parseInt(masa, 10);

  if (Object.keys(body).length <= 1) {
    toast.warn('Isi minimal satu kolom metadata yang ingin diubah.', 'Belum Ada Perubahan');
    return;
  }
  body.regenerate_studio_pdf = regenStudioPdf;
  body.base_url = window.location.origin;

  await withBusy(btn, 'Menyimpan...', async () => {
    try {
      const res = await api.patch('/api/sertifikat-eksternal/bulk-update', body);
      toast.ok(res?.message || 'Metadata massal berhasil diperbarui.', 'Berhasil');
      extState.selectedIds.clear();
      closeModal();
      loadExternalCertificates();
    } catch (e) {
      toast.err(e.message, 'Gagal Ubah Massal');
    }
  });
}

async function openExtBulkReclassifyModal() {
  const ids = [...extState.selectedIds];
  if (!ids.length) {
    toast.warn('Centang minimal satu sertifikat di tabel terlebih dahulu.', 'Belum Ada Pilihan');
    return;
  }
  await ensureMasterAndJabatanOptions();
  openModal(`
    <div class="cert-edit-form">
      <div class="preview-head" style="margin-bottom:14px;">
        <div>
          <span class="eyebrow">Reklasifikasi Eksternal → Internal</span>
          <h3 style="margin:4px 0 0 0;">Pindahkan ${ids.length} Sertifikat ke Pegawai Internal</h3>
          <span class="muted" style="font-size:0.84rem;">Dokumen PDF akan dipindahkan secara utuh tanpa duplikasi dan dicatat pada audit log.</span>
        </div>
      </div>

      <div style="display:grid;grid-template-columns:repeat(auto-fit, minmax(240px, 1fr));gap:12px;margin-bottom:12px;">
        <div>
          <label for="bulkReclassNid" style="display:block;margin-bottom:4px;font-weight:600;font-size:0.82rem;">NID Resmi Pegawai Target <span style="color:var(--c-danger,#dc2626);">*</span></label>
          <input type="text" id="bulkReclassNid" placeholder="Masukkan atau pilih NID resmi..." style="width:100%;" autocomplete="off">
        </div>
        <div>
          <label for="bulkReclassType" style="display:block;margin-bottom:4px;font-weight:600;font-size:0.82rem;">Target Data Internal</label>
          <select id="bulkReclassType" data-change="onExtBulkTargetTypeChange" style="width:100%;">
            <option value="auto">Otomatis (Sertifikasi jika berdurasi / Pelatihan jika tetap)</option>
            <option value="sertifikasi">Data Sertifikasi Pegawai</option>
            <option value="pelatihan">Data Pelatihan Pegawai</option>
          </select>
        </div>
      </div>

      <div style="margin-bottom:10px;">
        <label for="bulkReclassPegSearch" style="display:block;margin-bottom:4px;font-weight:600;font-size:0.82rem;">Cari Pegawai PLN NPS (Autocomplete NID / Nama)</label>
        <input type="search" id="bulkReclassPegSearch" data-input="searchExtBulkPegawai" data-debounce="250" placeholder="Ketik NID atau Nama Pegawai terdaftar..." style="width:100%;" autocomplete="off">
      </div>
      <div id="bulkReclassPegResults" style="max-height:150px;overflow-y:auto;margin-bottom:12px;">
        <div class="muted" style="font-size:0.8rem;">Ketik NID atau Nama Pegawai di atas untuk memilih pegawai resmi.</div>
      </div>

      <div id="bulkReclassJenisWrap" style="margin-bottom:12px;">
        <label for="bulkReclassJenisSert" style="display:block;margin-bottom:4px;font-weight:600;font-size:0.82rem;">Master Jenis Sertifikasi (Opsional)</label>
        <select id="bulkReclassJenisSert" style="width:100%;">${buildMasterJenisOptionsHtml()}</select>
      </div>

      <div class="cert-panel-box" style="padding:12px;">
        <label class="adj-check-label">
          <input type="checkbox" id="bulkReclassCreatePeg" data-change="onExtBulkCreatePegawaiToggle">
          <span>Buat data Pegawai baru bila NID belum terdaftar</span>
        </label>
        <div id="bulkReclassNewPegWrap" hidden style="display:grid;grid-template-columns:repeat(auto-fit, minmax(190px, 1fr));gap:10px;margin-top:10px;">
          <div>
            <label for="bulkReclassNewNama" style="display:block;margin-bottom:4px;font-weight:600;font-size:0.78rem;">Nama Lengkap Pegawai</label>
            <input type="text" id="bulkReclassNewNama" placeholder="Ikuti nama peserta bila kosong" style="width:100%;">
          </div>
          <div>
            <label for="bulkReclassNewUnit" style="display:block;margin-bottom:4px;font-weight:600;font-size:0.78rem;">Unit Kerja</label>
            <input type="text" id="bulkReclassNewUnit" value="PT PLN Nusantara Power Services" style="width:100%;">
          </div>
          <div>
            <label for="bulkReclassNewEmail" style="display:block;margin-bottom:4px;font-weight:600;font-size:0.78rem;">Email Korporat</label>
            <input type="email" id="bulkReclassNewEmail" placeholder="nama@plnnusantarapower.co.id" style="width:100%;">
          </div>
          <div>
            <label for="bulkReclassNewJabatan" style="display:block;margin-bottom:4px;font-weight:600;font-size:0.78rem;">Kode Jabatan</label>
            <select id="bulkReclassNewJabatan" style="width:100%;">${buildJabatanOptionsHtml()}</select>
          </div>
        </div>
      </div>

      <div class="modal-actions" style="justify-content:flex-end;gap:8px;">
        <button type="button" class="btn btn-outline" data-action="closeModal">Batal</button>
        <button type="button" class="btn btn-primary" id="btnSubmitExtBulkReclass" data-action="submitExtBulkReclassify">Pindahkan ke Internal</button>
      </div>
    </div>
  `, { wide: true, label: 'Reklasifikasi Massal ke Internal' });
}

function onExtBulkTargetTypeChange() {
  const t = byId('bulkReclassType')?.value || 'auto';
  const wrap = byId('bulkReclassJenisWrap');
  if (wrap) wrap.hidden = t === 'pelatihan';
}

function onExtBulkCreatePegawaiToggle() {
  const checked = Boolean(byId('bulkReclassCreatePeg')?.checked);
  const wrap = byId('bulkReclassNewPegWrap');
  if (wrap) wrap.hidden = !checked;
}

async function searchExtBulkPegawai(el) {
  const wrap = byId('bulkReclassPegResults');
  if (!wrap) return;
  const q = (el?.value || '').trim();
  if (!q) {
    wrap.innerHTML = '<div class="muted" style="font-size:0.8rem;">Ketik NID atau Nama Pegawai di atas untuk memilih pegawai resmi.</div>';
    return;
  }
  try {
    const rows = await fetchOfficialPegawaiSearch(q);
    wrap.innerHTML = renderPegawaiSuggestionListHtml(rows, 'pickExtBulkPegawai', 'Pegawai ber-NID resmi tidak ditemukan.');
  } catch (e) {
    wrap.innerHTML = `<div class="muted" style="font-size:0.8rem;">${esc(e.message)}</div>`;
  }
}

function pickExtBulkPegawai(el) {
  const nid = (el?.dataset?.nid || '').trim().toUpperCase();
  const nama = (el?.dataset?.nama || '').trim();
  const unit = (el?.dataset?.unit || '').trim();
  const email = (el?.dataset?.email || '').trim();
  if (nid && byId('bulkReclassNid')) byId('bulkReclassNid').value = nid;
  if (nama && byId('bulkReclassNewNama')) byId('bulkReclassNewNama').value = nama;
  if (unit && byId('bulkReclassNewUnit')) byId('bulkReclassNewUnit').value = unit;
  if (email && byId('bulkReclassNewEmail')) byId('bulkReclassNewEmail').value = email;
  toast.info(`Pegawai ${nama || nid} (${nid}) dipilih.`, 'Pegawai Terpilih');
}

async function submitExtBulkReclassify(btn) {
  const ids = [...extState.selectedIds];
  if (!ids.length) return;
  const nid = (byId('bulkReclassNid')?.value || '').trim().toUpperCase();
  if (!nid || isSyntheticNidValue(nid)) {
    toast.err('Masukkan NID resmi pegawai PLN NPS (bukan NON-NID-*).', 'NID Tidak Valid');
    byId('bulkReclassNid')?.focus();
    return;
  }
  const jenisVal = byId('bulkReclassJenisSert')?.value;
  const createPeg = Boolean(byId('bulkReclassCreatePeg')?.checked);
  const jabVal = byId('bulkReclassNewJabatan')?.value;

  await withBusy(btn, 'Memindahkan...', async () => {
    try {
      const res = await api.post('/api/sertifikat-eksternal/reclassify-to-internal', {
        ids,
        nid,
        target_type: byId('bulkReclassType')?.value || 'auto',
        id_jenis_sertifikasi: jenisVal ? parseInt(jenisVal, 10) : null,
        create_pegawai_if_missing: createPeg,
        nama_lengkap: (byId('bulkReclassNewNama')?.value || '').trim() || null,
        unit_kerja: (byId('bulkReclassNewUnit')?.value || '').trim() || null,
        email_korporat: (byId('bulkReclassNewEmail')?.value || '').trim() || null,
        id_jabatan: jabVal ? parseInt(jabVal, 10) : null,
      });
      (res?.items || []).forEach((it) => extState.selectedIds.delete(Number(it.id_sertifikat_eksternal)));
      await syncData({ silent: true });
      toast.ok(res?.message || 'Reklasifikasi selesai.', 'Reklasifikasi Berhasil');
      closeModal();
      loadExternalCertificates();
    } catch (e) {
      toast.err(e.message, 'Gagal Reklasifikasi');
    }
  });
}

// ==============================================================================
// MODAL DEMOTE INTERNAL -> EKSTERNAL (TARIK DARI INTERNAL)
// ==============================================================================

function openDemoteFromInternalModal() {
  extState.demoteModal = {
    selectedPeg: null,
    certs: [],
    lats: [],
    selectedPairs: new Set(),
  };
  openModal(`
    <div class="cert-edit-form">
      <div class="preview-head" style="margin-bottom:14px;">
        <div>
          <span class="eyebrow">Reklasifikasi Internal → Eksternal</span>
          <h3 style="margin:4px 0 0 0;">Tarik Sertifikasi / Pelatihan Internal ke Eksternal</h3>
          <span class="muted" style="font-size:0.84rem;">Memindahkan record internal yang keliru/eksternal ke Arsip Sertifikat Eksternal beserta scan PDF dan Safety Memory.</span>
        </div>
      </div>
      <div style="margin-bottom:10px;">
        <label for="demotePegSearch" style="display:block;margin-bottom:4px;font-weight:600;font-size:0.82rem;">Cari Pegawai Pemilik Sertifikat Internal</label>
        <input type="search" id="demotePegSearch" data-input="searchDemotePegawai" data-debounce="250" placeholder="Ketik NID atau Nama Pegawai..." style="width:100%;" autocomplete="off">
      </div>
      <div id="demotePegResults" style="max-height:140px;overflow-y:auto;margin-bottom:12px;">
        <div class="muted" style="font-size:0.8rem;">Ketik NID atau Nama Pegawai untuk melihat daftar sertifikat internalnya.</div>
      </div>
      <div id="demoteInternalItemsWrap"></div>
      <div class="modal-actions" style="justify-content:flex-end;gap:8px;margin-top:14px;">
        <button type="button" class="btn btn-outline" data-action="closeModal">Tutup</button>
        <button type="button" class="btn btn-primary" id="btnSubmitDemote" data-action="submitDemoteFromInternal" disabled>Pindahkan ke Sertifikat Eksternal</button>
      </div>
    </div>
  `, { wide: true, label: 'Tarik dari Internal ke Eksternal' });
}

async function searchDemotePegawai(el) {
  const wrap = byId('demotePegResults');
  if (!wrap) return;
  const q = (el?.value || '').trim();
  if (!q) {
    wrap.innerHTML = '<div class="muted" style="font-size:0.8rem;">Ketik NID atau Nama Pegawai...</div>';
    return;
  }
  try {
    const res = await api.get(`/api/pegawai?search=${encodeURIComponent(q)}&limit=20`);
    const rows = res?.data || [];
    if (!rows.length) {
      wrap.innerHTML = '<div class="muted" style="font-size:0.8rem;">Pegawai tidak ditemukan.</div>';
      return;
    }
    wrap.innerHTML = rows.map((p) => `
      <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;padding:6px 8px;border:1px solid var(--border-color,#e2e8f0);border-radius:6px;margin-bottom:4px;">
        <div>
          <code>${esc(p.nid)}</code> <b>${esc(p.nama_lengkap)}</b>
          <small class="muted-block">${esc(p.unit_kerja || '—')}</small>
        </div>
        <button type="button" class="btn btn-outline btn-sm" data-action="pickDemotePegawai" data-id="${esc(p.id_pegawai)}" data-nid="${esc(p.nid)}" data-nama="${esc(p.nama_lengkap)}">Lihat Item</button>
      </div>
    `).join('');
  } catch (e) {
    wrap.innerHTML = `<div class="muted" style="font-size:0.8rem;">${esc(e.message)}</div>`;
  }
}

async function pickDemotePegawai(el) {
  const idPeg = Number(el?.dataset?.id || 0);
  if (!idPeg) return;
  const wrap = byId('demoteInternalItemsWrap');
  if (wrap) wrap.innerHTML = '<div class="skeleton-line"></div>';

  try {
    const [sertRes, latRes] = await Promise.all([
      api.get(`/api/sertifikasi?id_pegawai=${encodeURIComponent(idPeg)}&limit=200&include_archived=true`),
      api.get(`/api/pelatihan?id_pegawai=${encodeURIComponent(idPeg)}&limit=200`),
    ]);
    const certs = sertRes?.data || [];
    const lats = latRes?.data || [];
    if (extState.demoteModal) {
      extState.demoteModal.selectedPeg = { id_pegawai: idPeg, nid: el.dataset.nid, nama: el.dataset.nama };
      extState.demoteModal.certs = certs;
      extState.demoteModal.lats = lats;
      extState.demoteModal.selectedPairs = new Set();
    }

    const rowsHtml = [
      ...certs.map((c) => `
        <tr>
          <td class="sel-col"><input type="checkbox" data-change="toggleDemoteItem" data-table="sertifikasi" data-id="${esc(c.id_sertifikasi)}"></td>
          <td><span class="badge-rc">Sertifikasi</span></td>
          <td><b>${esc(c.judul_sertifikasi)}</b><small class="muted-block"><code>${esc(c.nomor_sertifikat)}</code></small></td>
          <td class="nowrap">${fmtDate(c.tgl_terbit)}</td>
        </tr>
      `),
      ...lats.map((l) => `
        <tr>
          <td class="sel-col"><input type="checkbox" data-change="toggleDemoteItem" data-table="pelatihan" data-id="${esc(l.id_pelatihan)}"></td>
          <td><span class="badge-subtle">Pelatihan</span></td>
          <td><b>${esc(l.judul_pelatihan)}</b><small class="muted-block">${esc(l.penyelenggara || '-')}</small></td>
          <td class="nowrap">${esc(l.tahun_pelaksanaan || '-')}</td>
        </tr>
      `),
    ].join('');

    if (wrap) {
      wrap.innerHTML = rowsHtml
        ? `<div style="margin-bottom:8px;font-weight:600;font-size:0.85rem;">Item Internal milik ${esc(el.dataset.nama)} (${esc(el.dataset.nid)})</div>
           <div class="table-scroll-container-sm" style="margin-bottom:10px;">
             <table class="mini-table">
               <thead><tr><th class="sel-col"></th><th>Jenis</th><th>Judul &amp; Nomor</th><th>Tanggal</th></tr></thead>
               <tbody>${rowsHtml}</tbody>
             </table>
           </div>
           <label class="adj-check-label">
             <input type="checkbox" id="demoteClearNid">
             <span>Kosongkan NID pada arsip Sertifikat Eksternal (NID asal tetap disimpan di Safety Memory)</span>
           </label>`
        : `<div class="muted" style="padding:10px 0;">Pegawai ini belum memiliki data sertifikasi/pelatihan internal aktif.</div>`;
    }
    const btn = byId('btnSubmitDemote');
    if (btn) btn.disabled = true;
  } catch (e) {
    if (wrap) wrap.innerHTML = `<div class="muted">${esc(e.message)}</div>`;
  }
}

function toggleDemoteItem(el) {
  const dm = extState.demoteModal;
  if (!dm) return;
  const tbl = el?.dataset?.table;
  const id = Number(el?.dataset?.id || 0);
  if (!tbl || !id) return;
  const key = `${tbl}:${id}`;
  if (el.checked) dm.selectedPairs.add(key);
  else dm.selectedPairs.delete(key);
  const btn = byId('btnSubmitDemote');
  if (btn) btn.disabled = dm.selectedPairs.size === 0;
}

async function submitDemoteFromInternal(btn) {
  const dm = extState.demoteModal;
  if (!dm || dm.selectedPairs.size === 0) return;
  const items = [...dm.selectedPairs].map((k) => {
    const [source_table, sid] = k.split(':');
    return { source_table, source_id: Number(sid) };
  });
  const clearNid = Boolean(byId('demoteClearNid')?.checked);

  await withBusy(btn, 'Memindahkan...', async () => {
    try {
      const res = await api.post('/api/sertifikat-eksternal/demote-from-internal', {
        items,
        clear_nid: clearNid,
      });
      await syncData({ silent: true });
      toast.ok(res?.message || 'Data internal dipindahkan ke Sertifikat Eksternal.', 'Berhasil');
      closeModal();
      loadExternalCertificates();
    } catch (e) {
      toast.err(e.message, 'Gagal Memindahkan');
    }
  });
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

async function showCertificatePdfModal(id, category = 'EKSTERNAL', fromSummary = false) {
  const shouldPush = !fromSummary && isModalOpen();
  const isInternal = category === 'INTERNAL_PELATIHAN';
  const item = !isInternal
    ? (extState.items || []).find((x) => String(x.id_sertifikat_eksternal) === String(id))
    : null;
  const pdfUrl = isInternal
    ? `/api/pelatihan/${encodeURIComponent(id)}/download-pdf?inline=1`
    : `/api/sertifikat-eksternal/${encodeURIComponent(id)}/preview-pdf`;
  const titleText = item?.judul_pelatihan || 'Dokumen Resmi PT PLN Nusantara Power Services';
  const fileName = item
    ? `${item.nama_peserta || 'Sertifikat'}_${item.judul_pelatihan || id}.pdf`.replace(/[\\/:*?"<>|]+/g, '_')
    : `Sertifikat_${id}.pdf`;
  const detailHtml = item
    ? `<div class="detail-grid detail-3">
        <div><span>Peserta</span><b>${esc(item.nama_peserta)}</b></div>
        <div><span>Nomor Sertifikat</span><code class="wrap">${esc(item.nomor_sertifikat || '-')}</code></div>
        <div><span>Sumber</span>${esc(formatExtSourceLabel(item.source_origin))}</div>
      </div>`
    : '';
  const headerHtml = `
    <div class="preview-head">
      <div>
        <span class="eyebrow">${isInternal ? 'Pratinjau Sertifikat Pelatihan Internal' : 'Pratinjau Sertifikat Pelatihan Eksternal'}</span>
        <h3>${esc(titleText)}</h3>
      </div>
      <div class="modal-actions-inline">
        <button type="button" class="btn btn-outline" data-action="${fromSummary && lastCertSummaryModal ? 'backToCertSummary' : 'modalBack'}">← Kembali</button>
        ${(!item || item.has_pdf) ? `<button type="button" class="btn btn-primary inline-svg-gap" data-action="downloadExtPdf" data-id="${esc(id)}" data-cat="${esc(category)}">${ICON.download}<span>Unduh PDF</span></button>` : ''}
      </div>
    </div>${detailHtml}`;

  if (item && !item.has_pdf && String(item.source_origin || '').startsWith('MIGRATED_NON_NID_')) {
    openModal(`${headerHtml}<div class="empty-state big">Scan PDF untuk arsip migrasi Tanpa NID ini belum tersedia.</div>`, {
      wide: true,
      label: 'Pratinjau PDF Sertifikat',
      push: shouldPush,
    });
    return;
  }

  await openPdfCanvasModal({
    url: pdfUrl,
    fileName,
    headerHtml,
    label: 'Pratinjau PDF Sertifikat',
    push: shouldPush,
  });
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

/** Unggah desain template sertifikat baru beserta kategori dan deteksi tata letak awal. */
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
  const confirmed = await confirmDialog(
    'Yakin ingin mereset desain template kembali ke template standar resmi korporat bawaan?',
    { title: 'Reset Template', confirmLabel: 'Ya, Reset', danger: true },
  );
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
  const ok = await confirmDialog(
    `Template <b>${esc(nama)}</b> saat ini sedang <b>AKTIF DIGUNAKAN</b>.<br><br>Jika dihapus, sistem akan otomatis beralih ke template tersimpan lainnya atau kembali ke template standar korporat.<br><br>Yakin ingin menghapus template ini dari sistem?`,
    { title: 'Hapus Template Aktif', confirmLabel: 'Ya, Hapus', danger: true },
  );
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
    extState.bulkSubmitting = false;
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

  const ok = await confirmDialog(
    `Aktifkan template <b>${esc(nama)}</b> sebagai template default sistem? Sertifikat baru akan otomatis menggunakan template ini kecuali ditentukan lain.`,
    { title: 'Aktifkan Template', confirmLabel: 'Ya, Aktifkan' },
  );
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
    ? `Perhatian: Template <b>${esc(nama)}</b> saat ini sedang <b>AKTIF DIGUNAKAN</b>.<br><br>Jika dihapus, sistem akan otomatis beralih ke template tersimpan lainnya atau kembali ke template standar korporat bawaan.<br><br>Yakin ingin menghapus template ini permanen?`
    : `Yakin ingin menghapus template <b>${esc(nama)}</b> dari riwayat desain tersimpan?<br><br>File template ini akan dihapus dari sistem agar tidak memenuhi ruang penyimpanan data.`;

  const ok = await confirmDialog(confirmMsg, { title: 'Hapus Template', confirmLabel: 'Ya, Hapus', danger: true });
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

async function openActiveLayoutAdjuster() {
  const activeTpl = (extState.templateOptions || []).find(t => t.is_active);
  if (!activeTpl || !activeTpl.id_template) {
    toast.err('Template bawaan sistem memiliki tata letak resmi baku korporat. Untuk menyesuaikan tata letak, pilih salah satu template kustom dari galeri atau unggah template baru.', 'Info');
    return;
  }
  await openLayoutAdjusterModal({
    dataset: {
      id: activeTpl.id_template,
      nama: activeTpl.nama_template || 'Template Aktif',
    }
  });
}

/** Buka modal fullscreen Certificate Layout Studio untuk template kustom terpilih. */
async function openLayoutAdjusterModal(el) {
  const id = Number(el?.dataset?.id || 0);
  const nama = el?.dataset?.nama || 'Template';
  await openCertLayoutStudio({
    id,
    nama,
    getGeminiKey: getPersonalGeminiApiKey,
    onSaved: loadTemplateOptions,
  });
}
