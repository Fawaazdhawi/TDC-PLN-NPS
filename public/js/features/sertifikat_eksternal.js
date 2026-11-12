/**
 * Modul Fitur Sertifikat Pelatihan Eksternal (Non-NID)
 * PT PLN Nusantara Power Services (Divisi TDC)
 *
 * Mengelola 2 Menu:
 * 1. Generate Sertifikat: Form data diri satuan + Upload massal (CSV/Excel tanpa NID)
 * 2. Data Sertifikat Eksternal: Tabel riwayat sertifikat terbit, filter lengkap, unduh & pratinjau PDF
 */

import { api, filenameFromDisposition } from '../core/api.js';
import { state, canManage, isAdmin } from '../core/store.js';
import { registerActions } from '../core/actions.js';
import { registerView, activateView } from '../core/session.js';
import { openModal, closeModal, confirmDialog, withBusy } from '../ui/modal.js';
import { toast } from '../ui/toast.js';
import { pagerHtml, emptyRow } from '../ui/table.js';
import { ICON } from '../ui/icons.js';
import { esc, byId, $$ } from '../utils/html.js';
import { fmtDate, todayWib, toIsoDate } from '../utils/date.js';

let extState = {
  items: [],
  kpi: { total_sertifikat: 0, total_peserta: 0, total_instansi: 0, total_aktif: 0 },
  filterOptions: { judul: [], instansi: [] },
  templateOptions: [],
  page: 1,
  perPage: 15,
  totalPages: 1,
  total: 0,
  parsedBulkRows: [],
  bulkFilename: '',
};

let previewBlobUrl = null;

let currentGenMenu = 'penerbitan';

function getUserGeminiStorageKey() {
  const userObj = state?.user || {};
  const uid = userObj.username || userObj.id_user || userObj.email || 'default_user';
  return `pln_tdc_gemini_api_key_${uid}`;
}

function getPersonalGeminiApiKey() {
  try {
    const inputEl = byId('extUserGeminiApiKey');
    if (inputEl && inputEl.value && inputEl.value.trim()) {
      return inputEl.value.trim();
    }
    return (localStorage.getItem(getUserGeminiStorageKey()) || '').trim();
  } catch (_) {
    return '';
  }
}

function syncGeminiApiKeyUi() {
  try {
    const saved = (localStorage.getItem(getUserGeminiStorageKey()) || '').trim();
    const inputEl = byId('extUserGeminiApiKey');
    if (inputEl && document.activeElement !== inputEl) {
      inputEl.value = saved;
    }
    const badgeEl = byId('extGeminiKeyBadge');
    if (badgeEl) {
      if (saved) {
        const masked = saved.length > 10 ? `${saved.slice(0, 6)}...${saved.slice(-4)}` : 'Tersimpan';
        badgeEl.textContent = `✓ Key Aktif (${masked})`;
        badgeEl.style.background = '#dcfce7';
        badgeEl.style.color = '#15803d';
      } else {
        badgeEl.textContent = 'Belum Diisi';
        badgeEl.style.background = '#f1f5f9';
        badgeEl.style.color = '#475569';
      }
    }
    const dotEl = byId('tabAiKeyDot');
    if (dotEl) {
      dotEl.style.background = saved ? '#22c55e' : '#94a3b8';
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
    localStorage.setItem(getUserGeminiStorageKey(), val);
    syncGeminiApiKeyUi();
    toast.ok('Gemini API Key pribadi Anda berhasil disimpan di browser khusus untuk akun Anda!', 'API Key Tersimpan');
  } catch (e) {
    toast.err('Gagal menyimpan API Key di penyimpanan lokal browser.', 'Error');
  }
}

function clearExtGeminiKey() {
  try {
    localStorage.removeItem(getUserGeminiStorageKey());
    const inputEl = byId('extUserGeminiApiKey');
    if (inputEl) inputEl.value = '';
    syncGeminiApiKeyUi();
    toast.info('Gemini API Key pribadi dihapus. Deteksi tata letak akan menggunakan analisis piksel lokal.', 'API Key Dihapus');
  } catch (_) {}
}

function toggleExtGeminiKeyVis() {
  const inputEl = byId('extUserGeminiApiKey');
  if (!inputEl) return;
  inputEl.type = inputEl.type === 'password' ? 'text' : 'password';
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
  if (!id) return;
  await showCertificatePdfModal(id);
}

async function downloadExtPdf(el) {
  const id = el.dataset.id;
  if (!id) return;
  await downloadCertificatePdf(id);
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
    switchGenMenu(currentGenMenu || 'penerbitan');
    loadTemplateOptions();
  });

  const singleTplSel = byId('genSingleTemplateId');
  if (singleTplSel) {
    singleTplSel.addEventListener('change', updateSingleTemplateMeta);
  }

  registerActions({
    switchGenMenu,
    gotoGenerateSertifikat,
    switchExtSubMenu,
    openExtDataSubMenu,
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
    deleteExtCert,
    exportExtExcel,
    gotoExtPage,
    loadTemplateDesainInfo,
    pickTemplateFile,
    clearPickedTemplate,
    pickSampleFile,
    clearPickedSample,
    submitUploadTemplate,
    resetTemplateToDefault,
    deleteActiveTemplate,
    zoomActiveTemplate,
    refreshTemplateGallery,
    zoomSpecificTemplate,
    activateSpecificTemplate,
    deleteSpecificTemplate,
    openLayoutAdjusterModal,
    openActiveLayoutAdjuster,
    saveTemplateLayout,
    resetLayoutToBaseline,
    refreshAdjusterPreview,
    saveExtGeminiKey,
    clearExtGeminiKey,
    toggleExtGeminiKeyVis,
    openVerifyPage,
  });
}

function openVerifyPage(el) {
  const token = el?.dataset?.token;
  if (!token) {
    toast.err('Token verifikasi tidak ditemukan pada sertifikat ini.', 'Peringatan');
    return;
  }
  window.open(`/verify/cert/${encodeURIComponent(token)}`, '_blank');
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
    <div class="edit-ext-modal">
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
          <input type="text" id="editExtNid" value="${esc(item.nid || '')}" placeholder="Kosongkan jika non-NID" style="width:100%;" autocomplete="off">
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
            <option value="0" ${item.masa_berlaku_tahun === 0 ? 'selected' : ''}>Berlaku Selamanya (Always Active)</option>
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
      <div style="background:var(--bg-subtle,#f8fafc);border:1px solid var(--border,#cbd5e1);padding:14px;border-radius:8px;margin-bottom:16px;">
        <h4 style="margin:0 0 10px 0;font-size:0.9rem;display:flex;align-items:center;gap:6px;">
          <span>✍️</span> Edit Penandatangan Sertifikat (Atasan)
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
      <div style="background:var(--bg-subtle,#f8fafc);border:1px solid var(--border,#cbd5e1);padding:14px;border-radius:8px;margin-bottom:20px;">
        <h4 style="margin:0 0 10px 0;font-size:0.9rem;display:flex;align-items:center;gap:6px;">
          <span>🎨</span> Pilihan Desain Latar Template Sertifikat
        </h4>
        <div>
          <label for="editExtTemplateId" style="display:block;margin-bottom:4px;font-weight:600;font-size:0.8rem;">Pilih Template Desain</label>
          <select id="editExtTemplateId" style="width:100%;">
            <option value="">Gunakan Template Aktif / Default Sistem</option>
            ${(extState.templateOptions || []).map(t => {
              const isSel = (item.id_template !== null && item.id_template !== undefined && String(item.id_template) === String(t.id_template)) || ((item.id_template === null || item.id_template === undefined) && t.is_active);
              const val = (t.id_template !== null && t.id_template !== undefined) ? String(t.id_template) : '';
              return `<option value="${val}" ${isSel ? 'selected' : ''}>${esc(t.nama_template)} ${t.is_active ? '★ (Aktif)' : ''} ${t.is_custom ? '[Kustom]' : '[Standar Bawaan]'}</option>`;
            }).join('')}
          </select>
          <div class="muted" style="font-size:0.75rem;margin-top:4px;">Memilih template akan me-render ulang dokumen PDF sertifikat peserta menggunakan desain latar yang dipilih.</div>
        </div>
      </div>

      <div class="modal-actions" style="justify-content:flex-end;gap:10px;">
        <button type="button" class="btn btn-outline" data-action="closeModal">Batal</button>
        <button type="button" class="btn btn-primary" id="btnSaveEditExtCert" data-action="submitEditExtCert">
          💾 Simpan Perubahan & Regenerate PDF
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
  const nama = (byId('genSingleNama')?.value || '').trim();
  const nid = (byId('genSingleNid')?.value || '').trim();
  const instansi = (byId('genSingleInstansi')?.value || '').trim();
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

  const btn = byId('btnSubmitSingleGen');
  if (btn) btn.disabled = true;

  try {
    toast.info('Sedang me-render desain sertifikat & menyimpan ke sistem...', 'Memproses');
    const res = await api.post('/api/sertifikat-eksternal/generate', payload);
    const created = res.data;

    toast.ok(`Sertifikat untuk ${created.nama_peserta} berhasil digenerate!`, 'Berhasil Diterbitkan');

    openModal(`
      <div class="empty-state" style="padding:10px 0;">
        <div style="font-size:3rem;margin-bottom:8px;">🎓</div>
        <h3>Sertifikat Berhasil Diterbitkan!</h3>
        <p class="muted">Nomor Registrasi: <b>${esc(created.nomor_sertifikat)}</b></p>
        <div class="detail-grid detail-2" style="text-align:left;margin:16px 0;background:var(--bg-subtle,#f1f5f9);padding:14px;border-radius:8px;">
          <div><span>Nama Peserta</span><b>${esc(created.nama_peserta)}</b></div>
          <div><span>NID Peserta</span>${esc(created.nid || '- (Non-NID)')}</div>
          <div><span>Instansi / Asal</span><b>${esc(created.instansi)}</b></div>
          <div><span>Judul Pelatihan</span>${esc(created.judul_pelatihan)}</div>
          <div><span>Masa Berlaku</span>${created.masa_berlaku_tahun > 0 ? created.masa_berlaku_tahun + ' Tahun' : 'Berlaku Selamanya'}</div>
        </div>
        <div class="modal-actions" style="justify-content:center;gap:10px;flex-wrap:wrap;">
          <button type="button" class="btn btn-outline" data-action="closeModal">Tutup</button>
          <button type="button" class="btn btn-outline" data-action="previewExtPdf" data-id="${esc(created.id_sertifikat_eksternal)}">👁️ Pratinjau PDF</button>
          <button type="button" class="btn btn-primary" data-action="downloadExtPdf" data-id="${esc(created.id_sertifikat_eksternal)}">📥 Unduh PDF</button>
          ${created.qr_token ? `<button type="button" class="btn btn-outline" data-action="openVerifyPage" data-token="${esc(created.qr_token)}">🔍 Buka Verifikasi QR</button>` : ''}
          <button type="button" class="btn btn-outline" data-action="openExtDataSubMenu">Buka Data Sertifikat →</button>
        </div>
      </div>
    `, { label: 'Sertifikat Diterbitkan' });

    initGenerateFormDefaults(true);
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
      infoEl.innerHTML = `✓ Berkas <b>${esc(file.name)}</b> berhasil dimuat (<b>${extState.parsedBulkRows.length} peserta</b> siap digenerate).`;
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
    id_template: bulkIdTpl,
    base_url: window.location.origin,
  };

  const btn = byId('btnSubmitBulkGen');
  if (btn) btn.disabled = true;

  try {
    toast.info(`Sedang memproses & meng-generate ${rows.length} sertifikat PDF...`, 'Generate Massal');
    const res = await api.post('/api/sertifikat-eksternal/bulk-generate', {
      rows: rows,
      default_meta: defaultMeta,
    });

    const result = res.result;
    toast.ok(`Selesai! Berhasil membuat ${result.total_berhasil} sertifikat (${result.total_gagal} gagal).`, 'Generate Selesai');

    openModal(`
      <div class="empty-state" style="padding:10px 0;">
        <div style="font-size:3rem;margin-bottom:8px;">🎉</div>
        <h3>Generate Massal Selesai!</h3>
        <p class="muted">Telah selesai memproses berkas <b>${esc(extState.bulkFilename)}</b></p>
        <div class="detail-grid detail-3" style="text-align:left;margin:16px 0;background:var(--bg-subtle,#f1f5f9);padding:14px;border-radius:8px;">
          <div><span>Total Diproses</span><b>${result.total_diproses}</b></div>
          <div><span>Berhasil Terbit</span><b style="color:var(--c-success,#16a34a);">${result.total_berhasil}</b></div>
          <div><span>Gagal / Lewat</span><b style="color:var(--c-danger,#dc2626);">${result.total_gagal}</b></div>
        </div>
        ${result.errors && result.errors.length ? `
          <div class="callout danger" style="max-height:120px;overflow-y:auto;text-align:left;font-size:0.85rem;">
            ${result.errors.map(err => `<div>• ${esc(err)}</div>`).join('')}
          </div>
        ` : ''}
        <div class="modal-actions" style="justify-content:center;gap:10px;margin-top:16px;">
          <button type="button" class="btn btn-outline" data-action="closeModal">Tutup</button>
          <button type="button" class="btn btn-primary" data-action="openExtDataSubMenu">Buka Data Sertifikat Eksternal →</button>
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
        if (item.status_masa_berlaku === 'ALWAYS_ACTIVE') {
          badgeClass = 'status always-active';
          badgeText = 'Selamanya';
        } else if (item.status_masa_berlaku === 'EXPIRED') {
          badgeClass = 'status expired';
          badgeText = 'Expired';
        }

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
              <span class="${badgeClass}">${badgeText}</span>
              ${item.masa_berlaku_tahun > 0 ? `<div class="muted" style="font-size:0.75rem;margin-top:2px;">${item.masa_berlaku_tahun} Thn</div>` : ''}
            </td>
            <td class="nowrap row-actions" style="text-align:center;">
              <button type="button" class="icon-btn edit manage-only" title="Edit Data & Atasan" aria-label="Edit Data" data-action="openEditExtModal" data-id="${esc(item.id_sertifikat_eksternal)}" ${canEdit ? '' : 'hidden'}>
                ${ICON.edit}
              </button>
              <button type="button" class="icon-btn" title="Buka Halaman Verifikasi QR Resmi" aria-label="Verifikasi QR" data-action="openVerifyPage" data-token="${esc(item.qr_token || '')}" style="color:#0284c7;">
                <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="3" y="3" width="7" height="7"></rect><rect x="14" y="3" width="7" height="7"></rect><rect x="3" y="14" width="7" height="7"></rect><rect x="14" y="14" width="3" height="3"></rect><path d="M17 17h4v4h-4z"></path></svg>
              </button>
              <button type="button" class="icon-btn pdf" title="Pratinjau PDF" aria-label="Pratinjau PDF" data-action="previewExtPdf" data-id="${esc(item.id_sertifikat_eksternal)}">
                ${ICON.pdf}
              </button>
              <button type="button" class="icon-btn" title="Unduh PDF" aria-label="Unduh PDF" data-action="downloadExtPdf" data-id="${esc(item.id_sertifikat_eksternal)}">
                <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"></path><polyline points="7 10 12 15 17 10"></polyline><line x1="12" y1="15" x2="12" y2="3"></line></svg>
              </button>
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

async function showCertificatePdfModal(id) {
  if (previewBlobUrl) {
    URL.revokeObjectURL(previewBlobUrl);
    previewBlobUrl = null;
  }

  openModal(`
    <div class="preview-head">
      <div>
        <span class="eyebrow">Pratinjau Sertifikat Pelatihan Eksternal</span>
        <h3>Dokumen Resmi PT PLN Nusantara Power Services</h3>
      </div>
      <div class="modal-actions-inline">
        <button type="button" class="btn btn-primary" data-action="downloadExtPdf" data-id="${esc(id)}">📥 Unduh PDF</button>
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
    const res = await api.get(`/api/sertifikat-eksternal/${id}/preview-pdf`, { raw: true });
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

async function downloadCertificatePdf(id) {
  try {
    toast.info('Mengunduh berkas PDF sertifikat...', 'Unduh PDF');
    const res = await api.get(`/api/sertifikat-eksternal/${id}/download-pdf`, { raw: true });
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
      if (data.is_custom) {
        badge.textContent = 'Template Kustom Aktif';
        badge.style.background = '#e0f2fe';
        badge.style.color = '#0369a1';
      } else {
        badge.textContent = 'Standar Bawaan Korporat';
        badge.style.background = '#f1f5f9';
        badge.style.color = '#475569';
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
        tplImg.src = `/api/sertifikat-eksternal/template-desain/preview-image?t=${Date.now()}`;
        tplImg.style.display = 'block';
      }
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
      thumbImg.src = 'data:image/svg+xml;utf8,<svg xmlns="http://www.w3.org/2000/svg" width="160" height="110" viewBox="0 0 160 110" fill="%23f8fafc"><rect width="160" height="110" rx="8" fill="%23f8fafc" stroke="%23cbd5e1" stroke-width="2"/><path d="M68 28h24l12 12v42H56V28h12z" fill="%23dc2626"/><text x="80" y="65" font-family="sans-serif" font-size="12" font-weight="bold" fill="%23ffffff" text-anchor="middle">PDF</text><text x="80" y="96" font-family="sans-serif" font-size="10" font-weight="600" fill="%23475569" text-anchor="middle">Dokumen Desain PDF</text></svg>';
    }
  } else {
    const reader = new FileReader();
    reader.onload = (evt) => {
      if (thumbImg) thumbImg.src = evt.target.result;
    };
    reader.readAsDataURL(file);
  }

  if (nameEl) nameEl.textContent = (isPdf ? '📄 ' : '🖼️ ') + file.name;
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
  if (nameEl) nameEl.textContent = (isPdf ? '📄 ' : '🖼️ ') + file.name;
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
  if (thumbImg) thumbImg.src = '';
  if (btnSubmit) btnSubmit.disabled = true;
  if (btnCancel) btnCancel.style.display = 'none';

  clearPickedSample();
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
      try { localStorage.setItem(getUserGeminiStorageKey(), personalKey); syncGeminiApiKeyUi(); } catch (_) {}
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
    formData.append('catatan', catatan);
    if (personalKey) {
      formData.append('gemini_api_key', personalKey);
    }

    const res = await api.upload('/api/sertifikat-eksternal/template-desain/upload', formData);
    const aiMsg = res?.data?.ai_message || res?.message || 'Template desain sertifikat berhasil diperbarui dan diterapkan!';
    toast.ok(aiMsg, res?.data?.ai_used ? '🤖 Gemini AI Auto-Layout Berhasil' : 'Berhasil');

    clearPickedTemplate();
    clearPickedSample();
    if (inputNama) inputNama.value = '';
    if (inputCatatan) inputCatatan.value = '';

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

function zoomActiveTemplate() {
  const imgUrl = activeTemplateBlobUrl || `/api/sertifikat-eksternal/template-desain/preview-image?t=${Date.now()}`;
  const nama = activeTemplateData?.nama_template || 'Template Sertifikat';

  openModal(`
    <div style="padding:10px;text-align:center;">
      <h3 style="margin-bottom:6px;font-size:16px;">${esc(nama)}</h3>
      <p style="color:#64748b;font-size:12px;margin-bottom:12px;">Pratinjau Resolusi Asli Latar Belakang Sertifikat</p>
      <div style="max-height:75vh;overflow:auto;border:1px solid #cbd5e1;border-radius:8px;background:#f8fafc;display:flex;align-items:center;justify-content:center;padding:10px;">
        <img src="${imgUrl}" alt="${esc(nama)}" style="max-width:100%;height:auto;object-fit:contain;border-radius:4px;box-shadow:0 4px 12px rgba(0,0,0,0.1);">
      </div>
    </div>
  `, {
    wide: true,
    label: 'Pratinjau Ukuran Penuh Template Desain',
  });
}

async function loadTemplateOptions() {
  try {
    const res = await api.get('/api/sertifikat-eksternal/template-desain/list');
    extState.templateOptions = res.data || [];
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
      const activeMark = t.is_active ? ' ★ (Aktif)' : '';
      const customMark = t.is_custom ? ' [Kustom]' : ' [Standar Bawaan]';
      const val = (t.id_template !== undefined && t.id_template !== null) ? String(t.id_template) : '';
      html += `<option value="${val}">${esc(t.nama_template)}${customMark}${activeMark}</option>`;
    }
    sel.innerHTML = html;
    if (currentVal !== undefined && currentVal !== null && currentVal !== '' && Array.from(sel.options).some(o => o.value === currentVal)) {
      sel.value = currentVal;
    }
  };

  updateSelect('genSingleTemplateId');
  updateSelect('bulkDefaultTemplateId');
  updateSingleTemplateMeta();
}

function updateSingleTemplateMeta() {
  const metaEl = byId('genSingleTemplateMeta');
  if (!metaEl) return;
  const sel = byId('genSingleTemplateId');
  const val = sel?.value;
  const options = extState.templateOptions || [];

  if (val === undefined || val === null || val === '') {
    const activeTpl = options.find(t => t.is_active);
    if (activeTpl) {
      metaEl.innerHTML = `<span style="color:#0284c7;font-weight:600;">✓ Mengikuti template aktif:</span> ${esc(activeTpl.nama_template)} (${activeTpl.is_custom ? 'Kustom' : 'Standar Bawaan'}, ${activeTpl.lebar_px || 2400}×${activeTpl.tinggi_px || 1697} px) ${activeTpl.is_custom && canManage() ? `<a href="javascript:void(0)" data-action="openLayoutAdjusterModal" data-id="${activeTpl.id_template}" data-nama="${esc(activeTpl.nama_template)}" style="margin-left:6px;color:#0284c7;font-weight:600;text-decoration:underline;">[⚙️ Atur Tata Letak]</a>` : ''}`;
    } else {
      metaEl.textContent = 'Mengikuti desain aktif sistem.';
    }
  } else {
    const chosen = options.find(t => String(t.id_template) === String(val));
    if (chosen) {
      metaEl.innerHTML = `<span style="color:#15803d;font-weight:600;">✓ Desain Terpilih:</span> ${esc(chosen.nama_template)} (${chosen.is_custom ? 'Kustom' : 'Standar Bawaan'}) · ${chosen.ukuran_formatted || ''} ${chosen.is_custom && canManage() ? `<a href="javascript:void(0)" data-action="openLayoutAdjusterModal" data-id="${chosen.id_template}" data-nama="${esc(chosen.nama_template)}" style="margin-left:6px;color:#0284c7;font-weight:600;text-decoration:underline;">[⚙️ Atur Tata Letak]</a>` : ''}`;
    } else {
      metaEl.textContent = '';
    }
  }
}

function renderTemplateGalleryGrid() {
  const container = byId('tplGalleryGrid');
  if (!container) return;

  const templates = extState.templateOptions || [];
  if (templates.length === 0) {
    container.innerHTML = `<div class="muted" style="padding:20px;text-align:center;grid-column:1/-1;">Belum ada riwayat template desain tersimpan.</div>`;
    return;
  }

  container.innerHTML = templates.map((tpl) => {
    const isAct = Boolean(tpl.is_active);
    const isCust = Boolean(tpl.is_custom || (tpl.id_template && Number(tpl.id_template) > 0));
    const previewUrl = tpl.id_template
      ? `/api/sertifikat-eksternal/template-desain/${tpl.id_template}/preview-image`
      : `/api/sertifikat-eksternal/template-desain/preview-image`;

    const badgeActive = isAct
      ? `<span class="badge" style="background:#dcfce7;color:#15803d;font-weight:600;font-size:11px;padding:3px 8px;border-radius:12px;">★ Aktif Digunakan</span>`
      : `<span class="badge" style="background:#f1f5f9;color:#64748b;font-size:11px;padding:3px 8px;border-radius:12px;">Tersimpan</span>`;

    const badgeType = isCust
      ? `<span class="badge" style="background:#e0f2fe;color:#0369a1;font-size:11px;padding:3px 8px;border-radius:12px;">Kustom Unggahan</span>`
      : `<span class="badge" style="background:#fef3c7;color:#b45309;font-size:11px;padding:3px 8px;border-radius:12px;">Standar Bawaan</span>`;

    const badgeLayout = tpl.has_custom_layout
      ? `<span class="badge" style="background:#fef9c3;color:#854d0e;font-size:11px;padding:3px 8px;border-radius:12px;" title="Tata letak teks dipelajari dari sampel sertifikat">✨ Tata Letak Kustom</span>`
      : '';

    return `
      <div class="template-card" style="border:${isAct ? '2px solid #0284c7' : '1px solid #cbd5e1'};border-radius:8px;background:#ffffff;overflow:hidden;box-shadow:0 1px 3px rgba(0,0,0,0.05);display:flex;flex-direction:column;">
        <div style="position:relative;width:100%;aspect-ratio:1.414/1;background:#f8fafc;border-bottom:1px solid #e2e8f0;overflow:hidden;display:flex;align-items:center;justify-content:center;">
          <img src="${previewUrl}" alt="${esc(tpl.nama_template)}" loading="lazy" style="width:100%;height:100%;object-fit:contain;display:block;">
          <div style="position:absolute;top:8px;left:8px;display:flex;gap:4px;flex-wrap:wrap;">
            ${badgeActive}
            ${badgeType}
            ${badgeLayout}
          </div>
        </div>
        <div style="padding:14px;flex:1;display:flex;flex-direction:column;justify-content:space-between;">
          <div>
            <h4 style="margin:0 0 6px 0;font-size:14px;color:#0f172a;line-height:1.3;">${esc(tpl.nama_template)}</h4>
            <div style="font-size:12px;color:#64748b;margin-bottom:8px;line-height:1.5;">
              <div>Berkas: <code style="font-size:11px;">${esc(tpl.file_name || '-')}</code></div>
              <div>Dimensi: <b>${tpl.lebar_px || 2400} × ${tpl.tinggi_px || 1697} px</b> (${tpl.ukuran_formatted || '-'})</div>
              <div>Diunggah: ${tpl.created_at ? fmtDate(tpl.created_at) : 'Bawaan Sistem'} ${tpl.uploaded_by_name ? `(${esc(tpl.uploaded_by_name)})` : ''}</div>
              ${tpl.catatan ? `<div style="margin-top:4px;font-style:italic;color:#475569;">"${esc(tpl.catatan)}"</div>` : ''}
            </div>
          </div>
          <div style="display:flex;gap:6px;align-items:center;justify-content:flex-end;margin-top:10px;padding-top:10px;border-top:1px dashed #e2e8f0;flex-wrap:wrap;">
            <button type="button" class="btn btn-outline btn-sm" title="Lihat Ukuran Penuh" data-action="zoomSpecificTemplate" data-id="${tpl.id_template || 0}" data-nama="${esc(tpl.nama_template)}">
              <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" style="vertical-align:middle;margin-right:3px;"><circle cx="11" cy="11" r="8"></circle><line x1="21" y1="21" x2="16.65" y2="16.65"></line></svg>
              Zoom
            </button>
            ${isCust ? `
              <button type="button" class="btn btn-outline btn-sm" title="Sesuaikan Tata Letak Teks Template" data-action="openLayoutAdjusterModal" data-id="${tpl.id_template}" data-nama="${esc(tpl.nama_template)}" style="color:#0284c7;border-color:#bae6fd;">
                <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" style="vertical-align:middle;margin-right:3px;"><circle cx="12" cy="12" r="3"></circle><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 0 1 0 2.83 2 2 0 0 1-2.83 0l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 0 1-2 2 2 2 0 0 1-2-2v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 0 1-2.83 0 2 2 0 0 1 0-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 0 1-2-2 2 2 0 0 1 2-2h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 0 1 0-2.83 2 2 0 0 1 2.83 0l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 0 1 2-2 2 2 0 0 1 2 2v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 0 1 2.83 0 2 2 0 0 1 0 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 0 1 2 2 2 2 0 0 1-2 2h-.09a1.65 1.65 0 0 0-1.51 1z"></path></svg>
                Atur Letak
              </button>
            ` : ''}
            ${!isAct ? `
              <button type="button" class="btn btn-primary btn-sm" title="Jadikan template aktif utama sistem" data-action="activateSpecificTemplate" data-id="${tpl.id_template || 0}" data-nama="${esc(tpl.nama_template)}">
                ★ Jadikan Aktif
              </button>
            ` : ''}
            ${isCust ? `
              <button type="button" class="btn btn-outline btn-sm btn-delete-tpl" title="Hapus template kustom ini dari riwayat agar hemat ruang data" data-action="deleteSpecificTemplate" data-id="${tpl.id_template}" data-nama="${esc(tpl.nama_template)}" style="color:#b91c1c;border-color:#fca5a5;background:#fef2f2;font-weight:700;">
                <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" style="vertical-align:middle;margin-right:3px;"><polyline points="3 6 5 6 21 6"></polyline><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"></path></svg>
                Hapus
              </button>
            ` : ''}
          </div>
        </div>
      </div>
    `;
  }).join('');
}

function zoomSpecificTemplate(el) {
  const id = Number(el?.dataset?.id || 0);
  const nama = el?.dataset?.nama || 'Pratinjau Template';
  const url = id ? `/api/sertifikat-eksternal/template-desain/${id}/preview-image` : `/api/sertifikat-eksternal/template-desain/preview-image`;

  openModal(`
    <div style="padding:10px;text-align:center;">
      <h3 style="margin-bottom:6px;font-size:16px;">${esc(nama)}</h3>
      <p style="color:#64748b;font-size:12px;margin-bottom:12px;">Pratinjau Resolusi Penuh Latar Belakang Desain Sertifikat</p>
      <div style="max-height:75vh;overflow:auto;border:1px solid #cbd5e1;border-radius:8px;background:#f8fafc;display:flex;align-items:center;justify-content:center;padding:10px;">
        <img src="${url}" alt="${esc(nama)}" style="max-width:100%;height:auto;object-fit:contain;border-radius:4px;box-shadow:0 4px 12px rgba(0,0,0,0.1);">
      </div>
    </div>
  `, {
    wide: true,
    label: `Pratinjau Template: ${nama}`,
  });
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
    ? `⚠️ Perhatian: Template "${nama}" saat ini sedang AKTIF DIGUNAKAN.\n\nJika dihapus, sistem akan otomatis beralih ke template tersimpan lainnya atau kembali ke template standar korporat bawaan.\n\nYakin ingin menghapus template ini permanen?`
    : `Yakin ingin menghapus template "${nama}" dari riwayat desain tersimpan?\n\nFile template ini akan dihapus dari sistem agar tidak memenuhi ruang penyimpanan data.`;

  const ok = confirm(confirmMsg);
  if (!ok) return;

  try {
    toast.info(`Menghapus template "${nama}"...`, 'Hapus Template');
    await api.del(`/api/sertifikat-eksternal/template-desain/${id}`);
    toast.ok(`Template "${nama}" berhasil dihapus dari riwayat.`, 'Berhasil Dihapus');
    await loadTemplateDesainInfo();
    await loadTemplateOptions();
  } catch (err) {
    toast.err(err.message, 'Gagal Menghapus Template');
  }
}

async function refreshTemplateGallery() {
  toast.info('Memuat ulang galeri template...', 'Sinkronisasi');
  await loadTemplateOptions();
  toast.ok('Koleksi template berhasil diperbarui.', 'Selesai');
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
  qr_code: { x: 75.0, y: 475.0, size: 62.0, show_caption: true, caption: 'Scan Verifikasi' },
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
        <div style="display:flex;justify-content:space-between;align-items:flex-start;margin-bottom:12px;border-bottom:1px solid #e2e8f0;padding-bottom:10px;">
          <div>
            <span class="badge" style="background:#e0f2fe;color:#0369a1;font-weight:600;padding:3px 8px;border-radius:12px;font-size:11px;margin-bottom:4px;display:inline-block;">⚙️ Penyesuaian Tata Letak Dinamis</span>
            <h3 style="margin:2px 0 4px 0;font-size:17px;color:#0f172a;">${esc(nama)}</h3>
            <p style="margin:0;font-size:12px;color:#64748b;">Atur koordinat teks (Y = atas-bawah, X = kiri-kanan) dan ukuran font agar pas dengan garis / bidang template ini.</p>
          </div>
        </div>

        <div style="display:grid;grid-template-columns:repeat(auto-fit, minmax(320px, 1fr));gap:16px;align-items:start;">
          
          <!-- KOLOM KIRI: LIVE PREVIEW IFRAME -->
          <div style="position:sticky;top:0;">
            <div style="background:#f8fafc;border:1px solid #cbd5e1;border-radius:8px;height:500px;overflow:hidden;position:relative;box-shadow:0 2px 6px rgba(0,0,0,0.06);">
              <iframe id="layoutAdjusterIframe" src="/api/sertifikat-eksternal/template-desain/${id}/preview-pdf?t=${Date.now()}" style="width:100%;height:100%;border:none;display:block;"></iframe>
            </div>
            <div style="display:flex;justify-content:space-between;align-items:center;margin-top:8px;">
              <span id="adjusterLiveStatus" style="font-size:11px;color:#64748b;">✓ Pratinjau langsung aktif</span>
              <button type="button" class="btn btn-outline btn-sm" data-action="refreshAdjusterPreview" style="font-size:11px;padding:3px 8px;">
                🔄 Perbarui Pratinjau
              </button>
            </div>
          </div>

          <!-- KOLOM KANAN: KONTROL SLIDER & INPUT KOORDINAT -->
          <div style="max-height:540px;overflow-y:auto;padding-right:6px;" id="adjusterControlsContainer">
            
            <!-- 1. Nomor Sertifikat -->
            <div style="background:#ffffff;border:1px solid #e2e8f0;border-radius:6px;padding:12px;margin-bottom:10px;">
              <b style="font-size:13px;color:#0f172a;display:block;margin-bottom:8px;">1. Nomor Sertifikat</b>
              <div style="display:grid;grid-template-columns:1fr 1fr;gap:8px;margin-bottom:6px;">
                <div>
                  <label style="font-size:11px;color:#64748b;display:block;">Posisi X (Kiri/Pusat):</label>
                  <input type="number" id="adj_nomor_x" value="${cfg.nomor?.x ?? 420.96}" step="1" min="10" max="800" class="adj-input" style="width:100%;padding:4px 6px;border:1px solid #cbd5e1;border-radius:4px;font-size:12px;">
                </div>
                <div>
                  <label style="font-size:11px;color:#64748b;display:block;">Posisi Y (Atas):</label>
                  <input type="number" id="adj_nomor_y" value="${cfg.nomor?.y ?? 155.0}" step="1" min="20" max="500" class="adj-input" style="width:100%;padding:4px 6px;border:1px solid #cbd5e1;border-radius:4px;font-size:12px;">
                </div>
              </div>
              <div style="display:grid;grid-template-columns:1fr 1fr;gap:8px;margin-bottom:8px;">
                <div>
                  <label style="font-size:11px;color:#64748b;display:block;">Ukuran Font (pt):</label>
                  <input type="number" id="adj_nomor_size" value="${cfg.nomor?.size ?? 11.5}" step="0.5" min="8" max="24" class="adj-input" style="width:100%;padding:4px 6px;border:1px solid #cbd5e1;border-radius:4px;font-size:12px;">
                </div>
                <div>
                  <label style="font-size:11px;color:#64748b;display:block;">Rata Teks:</label>
                  <select id="adj_nomor_align" class="adj-input" style="width:100%;padding:4px 6px;border:1px solid #cbd5e1;border-radius:4px;font-size:12px;">
                    <option value="center" ${cfg.nomor?.align === 'center' ? 'selected' : ''}>Tengah (Center - Rekomendasi)</option>
                    <option value="left" ${cfg.nomor?.align === 'left' ? 'selected' : ''}>Kiri (Left)</option>
                    <option value="right" ${cfg.nomor?.align === 'right' ? 'selected' : ''}>Kanan (Right)</option>
                  </select>
                </div>
              </div>
              <label style="display:flex;align-items:center;gap:6px;font-size:12px;color:#334155;cursor:pointer;">
                <input type="checkbox" id="adj_cover_nomor" class="adj-input" ${cfg.cover_nomor_box ? 'checked' : ''}>
                <span>Tutup nomor dummy bawaan latar di bawah medali dengan kotak putih (Hanya jika template bawaan memiliki nomor lama)</span>
              </label>
            </div>

            <!-- 2. Subtitle / Pengantar -->
            <div style="background:#ffffff;border:1px solid #e2e8f0;border-radius:6px;padding:12px;margin-bottom:10px;">
              <b style="font-size:13px;color:#0f172a;display:block;margin-bottom:4px;">2. Teks Pengantar (Subtitle)</b>
              <small style="color:#64748b;display:block;margin-bottom:8px;font-size:11px;">"This certificate is proudly presented to"</small>
              <label style="display:flex;align-items:center;gap:6px;font-size:12px;color:#334155;cursor:pointer;margin-bottom:8px;">
                <input type="checkbox" id="adj_show_subtitle" class="adj-input" ${cfg.show_subtitle ? 'checked' : ''}>
                <span>Cetak teks pengantar secara otomatis</span>
              </label>
              <small style="color:#0284c7;background:#f0f9ff;border:1px solid #bae6fd;padding:4px 8px;border-radius:4px;display:block;margin-bottom:8px;font-size:11px;">
                💡 <b>Catatan:</b> Jangan centang opsi ini bila gambar template latar Anda sudah memiliki teks pengantar tercetak agar teks tidak dobel / bertumpuk.
              </small>
              <div style="display:grid;grid-template-columns:1fr 1fr;gap:8px;">
                <div>
                  <label style="font-size:11px;color:#64748b;display:block;">Posisi Vertikal Y:</label>
                  <input type="number" id="adj_sub_y" value="${cfg.subtitle?.y ?? 219.6}" step="1" min="100" max="400" class="adj-input" style="width:100%;padding:4px 6px;border:1px solid #cbd5e1;border-radius:4px;font-size:12px;">
                </div>
                <div>
                  <label style="font-size:11px;color:#64748b;display:block;">Ukuran Font (pt):</label>
                  <input type="number" id="adj_sub_size" value="${cfg.subtitle?.size ?? 15}" step="0.5" min="9" max="24" class="adj-input" style="width:100%;padding:4px 6px;border:1px solid #cbd5e1;border-radius:4px;font-size:12px;">
                </div>
              </div>
            </div>

            <!-- 3. Nama Peserta -->
            <div style="background:#ffffff;border:1px solid #e2e8f0;border-radius:6px;padding:12px;margin-bottom:10px;">
              <b style="font-size:13px;color:#0f172a;display:block;margin-bottom:8px;">3. Nama Peserta</b>
              <div style="display:grid;grid-template-columns:1fr 1fr;gap:8px;">
                <div>
                  <label style="font-size:11px;color:#64748b;display:block;">Posisi Vertikal Y:</label>
                  <input type="number" id="adj_nama_y" value="${cfg.nama?.y ?? 252.0}" step="1" min="150" max="450" class="adj-input" style="width:100%;padding:4px 6px;border:1px solid #cbd5e1;border-radius:4px;font-size:12px;">
                </div>
                <div>
                  <label style="font-size:11px;color:#64748b;display:block;">Ukuran Font (pt):</label>
                  <input type="number" id="adj_nama_size" value="${cfg.nama?.size ?? 28}" step="0.5" min="14" max="44" class="adj-input" style="width:100%;padding:4px 6px;border:1px solid #cbd5e1;border-radius:4px;font-size:12px;">
                </div>
              </div>
            </div>

            <!-- 4. NID & Instansi -->
            <div style="background:#ffffff;border:1px solid #e2e8f0;border-radius:6px;padding:12px;margin-bottom:10px;">
              <b style="font-size:13px;color:#0f172a;display:block;margin-bottom:8px;">4. NID &amp; Instansi / Perusahaan</b>
              <div style="display:grid;grid-template-columns:1fr 1fr;gap:8px;margin-bottom:6px;">
                <div>
                  <label style="font-size:11px;color:#64748b;display:block;">Posisi Y NID:</label>
                  <input type="number" id="adj_nid_y" value="${cfg.nid?.y ?? 273.0}" step="1" min="180" max="480" class="adj-input" style="width:100%;padding:4px 6px;border:1px solid #cbd5e1;border-radius:4px;font-size:12px;">
                </div>
                <div>
                  <label style="font-size:11px;color:#64748b;display:block;">Posisi Y Instansi:</label>
                  <input type="number" id="adj_instansi_y" value="${cfg.instansi?.y ?? 285.0}" step="1" min="180" max="490" class="adj-input" style="width:100%;padding:4px 6px;border:1px solid #cbd5e1;border-radius:4px;font-size:12px;">
                </div>
              </div>
              <div>
                <label style="font-size:11px;color:#64748b;display:block;">Ukuran Font NID (pt):</label>
                <input type="number" id="adj_nid_size" value="${cfg.nid?.size ?? 13.5}" step="0.5" min="8" max="20" class="adj-input" style="width:50%;padding:4px 6px;border:1px solid #cbd5e1;border-radius:4px;font-size:12px;">
              </div>
            </div>

            <!-- 5. Kalimat Pengakuan (Recognition) -->
            <div style="background:#ffffff;border:1px solid #e2e8f0;border-radius:6px;padding:12px;margin-bottom:10px;">
              <b style="font-size:13px;color:#0f172a;display:block;margin-bottom:4px;">5. Kalimat Pengakuan (Recognition)</b>
              <small style="color:#64748b;display:block;margin-bottom:8px;font-size:11px;">"In recognition of the successful completion of the:"</small>
              <div style="display:grid;grid-template-columns:1fr 1fr;gap:8px;">
                <div>
                  <label style="font-size:11px;color:#64748b;display:block;">Posisi Vertikal Y:</label>
                  <input type="number" id="adj_rec_y" value="${cfg.recognition?.y ?? 300.0}" step="1" min="200" max="500" class="adj-input" style="width:100%;padding:4px 6px;border:1px solid #cbd5e1;border-radius:4px;font-size:12px;">
                </div>
                <div>
                  <label style="font-size:11px;color:#64748b;display:block;">Ukuran Font (pt):</label>
                  <input type="number" id="adj_rec_size" value="${cfg.recognition?.size ?? 13.5}" step="0.5" min="9" max="22" class="adj-input" style="width:100%;padding:4px 6px;border:1px solid #cbd5e1;border-radius:4px;font-size:12px;">
                </div>
              </div>
            </div>

            <!-- 6. Judul Pelatihan -->
            <div style="background:#ffffff;border:1px solid #e2e8f0;border-radius:6px;padding:12px;margin-bottom:10px;">
              <b style="font-size:13px;color:#0f172a;display:block;margin-bottom:8px;">6. Judul Pelatihan</b>
              <div style="display:grid;grid-template-columns:1fr 1fr;gap:8px;">
                <div>
                  <label style="font-size:11px;color:#64748b;display:block;">Posisi Vertikal Y:</label>
                  <input type="number" id="adj_judul_y" value="${cfg.judul?.y ?? 330.0}" step="1" min="220" max="520" class="adj-input" style="width:100%;padding:4px 6px;border:1px solid #cbd5e1;border-radius:4px;font-size:12px;">
                </div>
                <div>
                  <label style="font-size:11px;color:#64748b;display:block;">Ukuran Font (pt):</label>
                  <input type="number" id="adj_judul_size" value="${cfg.judul?.size ?? 21.0}" step="0.5" min="12" max="36" class="adj-input" style="width:100%;padding:4px 6px;border:1px solid #cbd5e1;border-radius:4px;font-size:12px;">
                </div>
              </div>
            </div>

            <!-- 7. Penyelenggara & Tanggal Pelaksanaan -->
            <div style="background:#ffffff;border:1px solid #e2e8f0;border-radius:6px;padding:12px;margin-bottom:10px;">
              <b style="font-size:13px;color:#0f172a;display:block;margin-bottom:8px;">7. Penyelenggara &amp; Tanggal Pelaksanaan</b>
              <div style="display:grid;grid-template-columns:1fr 1fr;gap:8px;margin-bottom:6px;">
                <div>
                  <label style="font-size:11px;color:#64748b;display:block;">Y Divisi TDC:</label>
                  <input type="number" id="adj_peny_div_y" value="${cfg.penyelenggara_div?.y ?? 352.0}" step="1" min="250" max="540" class="adj-input" style="width:100%;padding:4px 6px;border:1px solid #cbd5e1;border-radius:4px;font-size:12px;">
                </div>
                <div>
                  <label style="font-size:11px;color:#64748b;display:block;">Y PT PLN NPS:</label>
                  <input type="number" id="adj_peny_corp_y" value="${cfg.penyelenggara_corp?.y ?? 368.0}" step="1" min="260" max="550" class="adj-input" style="width:100%;padding:4px 6px;border:1px solid #cbd5e1;border-radius:4px;font-size:12px;">
                </div>
              </div>
              <div>
                <label style="font-size:11px;color:#64748b;display:block;">Y Tanggal Pelaksanaan (Held on):</label>
                <input type="number" id="adj_pelaksanaan_y" value="${cfg.pelaksanaan?.y ?? 385.0}" step="1" min="270" max="560" class="adj-input" style="width:50%;padding:4px 6px;border:1px solid #cbd5e1;border-radius:4px;font-size:12px;">
              </div>
            </div>

            <!-- 8. Kota & Tanggal Terbit -->
            <div style="background:#ffffff;border:1px solid #e2e8f0;border-radius:6px;padding:12px;margin-bottom:10px;">
              <b style="font-size:13px;color:#0f172a;display:block;margin-bottom:8px;">8. Kota &amp; Tanggal Terbit</b>
              <div style="display:grid;grid-template-columns:1fr 1fr;gap:8px;margin-bottom:6px;">
                <div>
                  <label style="font-size:11px;color:#64748b;display:block;">Posisi X:</label>
                  <input type="number" id="adj_kota_x" value="${cfg.kota_tgl?.x ?? 710.0}" step="1" min="300" max="820" class="adj-input" style="width:100%;padding:4px 6px;border:1px solid #cbd5e1;border-radius:4px;font-size:12px;">
                </div>
                <div>
                  <label style="font-size:11px;color:#64748b;display:block;">Posisi Y:</label>
                  <input type="number" id="adj_kota_y" value="${cfg.kota_tgl?.y ?? 445.0}" step="1" min="350" max="585" class="adj-input" style="width:100%;padding:4px 6px;border:1px solid #cbd5e1;border-radius:4px;font-size:12px;">
                </div>
              </div>
              <div style="display:grid;grid-template-columns:1fr 1fr;gap:8px;">
                <div>
                  <label style="font-size:11px;color:#64748b;display:block;">Ukuran Font (pt):</label>
                  <input type="number" id="adj_kota_size" value="${cfg.kota_tgl?.size ?? 11}" step="0.5" min="7" max="18" class="adj-input" style="width:100%;padding:4px 6px;border:1px solid #cbd5e1;border-radius:4px;font-size:12px;">
                </div>
                <div>
                  <label style="font-size:11px;color:#64748b;display:block;">Rata Teks:</label>
                  <select id="adj_kota_align" class="adj-input" style="width:100%;padding:4px 6px;border:1px solid #cbd5e1;border-radius:4px;font-size:12px;">
                    <option value="right" ${cfg.kota_tgl?.align === 'right' ? 'selected' : ''}>Kanan (Right)</option>
                    <option value="center" ${cfg.kota_tgl?.align === 'center' ? 'selected' : ''}>Tengah (Center)</option>
                    <option value="left" ${cfg.kota_tgl?.align === 'left' ? 'selected' : ''}>Kiri (Left)</option>
                  </select>
                </div>
              </div>
            </div>

            <!-- 9. Penandatangan (Atasan) -->
            <div style="background:#ffffff;border:1px solid #e2e8f0;border-radius:6px;padding:12px;margin-bottom:10px;">
              <b style="font-size:13px;color:#0f172a;display:block;margin-bottom:8px;">9. Penandatangan (Atasan)</b>
              <label style="display:flex;align-items:center;gap:6px;font-size:12px;color:#334155;cursor:pointer;margin-bottom:8px;">
                <input type="checkbox" id="adj_show_signer" class="adj-input" ${cfg.show_signer !== false ? 'checked' : ''}>
                <span>Cetak teks nama &amp; jabatan penandatangan (Nonaktifkan bila sudah tercetak pada gambar template)</span>
              </label>
              <div style="display:grid;grid-template-columns:1fr 1fr 1fr;gap:6px;margin-bottom:8px;">
                <div>
                  <label style="font-size:11px;color:#64748b;display:block;">Y Nama:</label>
                  <input type="number" id="adj_signer_nama_y" value="${cfg.signer?.y_nama ?? 455.0}" step="1" min="380" max="580" class="adj-input" style="width:100%;padding:4px 6px;border:1px solid #cbd5e1;border-radius:4px;font-size:12px;">
                </div>
                <div>
                  <label style="font-size:11px;color:#64748b;display:block;">Y Jabatan:</label>
                  <input type="number" id="adj_signer_jabatan_y" value="${cfg.signer?.y_jabatan ?? 472.0}" step="1" min="390" max="585" class="adj-input" style="width:100%;padding:4px 6px;border:1px solid #cbd5e1;border-radius:4px;font-size:12px;">
                </div>
                <div>
                  <label style="font-size:11px;color:#64748b;display:block;">Y Unit:</label>
                  <input type="number" id="adj_signer_unit_y" value="${cfg.signer?.y_unit ?? 485.0}" step="1" min="400" max="590" class="adj-input" style="width:100%;padding:4px 6px;border:1px solid #cbd5e1;border-radius:4px;font-size:12px;">
                </div>
              </div>
              <label style="display:flex;align-items:center;gap:6px;font-size:12px;color:#334155;cursor:pointer;margin-top:6px;">
                <input type="checkbox" id="adj_cover_box" class="adj-input" ${cfg.cover_signer_box ? 'checked' : ''}>
                <span>Tutupi latar penandatangan dengan kotak putih</span>
              </label>
            </div>

            <!-- 10. QR Code Verifikasi Keaslian -->
            <div style="background:#ffffff;border:1px solid #e2e8f0;border-radius:6px;padding:12px;margin-bottom:10px;">
              <b style="font-size:13px;color:#0f172a;display:block;margin-bottom:8px;">10. QR Code Verifikasi Keaslian Resmi</b>
              <label style="display:flex;align-items:center;gap:6px;font-size:12px;color:#334155;cursor:pointer;margin-bottom:8px;">
                <input type="checkbox" id="adj_show_qr" class="adj-input" ${cfg.show_qr !== false ? 'checked' : ''}>
                <span>Tampilkan QR Code Verifikasi pada Sertifikat</span>
              </label>
              <div style="display:grid;grid-template-columns:1fr 1fr;gap:8px;margin-bottom:6px;">
                <div>
                  <label style="font-size:11px;color:#64748b;display:block;">Posisi X (pt):</label>
                  <input type="number" id="adj_qr_x" value="${cfg.qr_code?.x ?? 75.0}" step="1" min="10" max="800" class="adj-input" style="width:100%;padding:4px 6px;border:1px solid #cbd5e1;border-radius:4px;font-size:12px;">
                </div>
                <div>
                  <label style="font-size:11px;color:#64748b;display:block;">Posisi Y (pt):</label>
                  <input type="number" id="adj_qr_y" value="${cfg.qr_code?.y ?? 475.0}" step="1" min="20" max="550" class="adj-input" style="width:100%;padding:4px 6px;border:1px solid #cbd5e1;border-radius:4px;font-size:12px;">
                </div>
              </div>
              <div style="display:grid;grid-template-columns:1fr 1fr;gap:8px;">
                <div>
                  <label style="font-size:11px;color:#64748b;display:block;">Ukuran QR (pt):</label>
                  <input type="number" id="adj_qr_size" value="${cfg.qr_code?.size ?? 62.0}" step="1" min="30" max="150" class="adj-input" style="width:100%;padding:4px 6px;border:1px solid #cbd5e1;border-radius:4px;font-size:12px;">
                </div>
                <div>
                  <label style="font-size:11px;color:#64748b;display:block;">Label Bawah QR:</label>
                  <input type="text" id="adj_qr_caption" value="${esc(cfg.qr_code?.caption ?? 'Scan Verifikasi')}" class="adj-input" style="width:100%;padding:4px 6px;border:1px solid #cbd5e1;border-radius:4px;font-size:12px;">
                </div>
              </div>
            </div>

          </div>
        </div>

        <!-- FOOTER MODAL: RESET & SIMPAN -->
        <div style="display:flex;justify-content:space-between;align-items:center;margin-top:14px;padding-top:12px;border-top:1px solid #e2e8f0;flex-wrap:wrap;gap:8px;">
          <button type="button" class="btn btn-outline btn-sm" id="btnAutoDetectLayoutAi" data-action="resetLayoutToBaseline" style="color:#0369a1;border-color:#7dd3fc;background:#f0f9ff;font-weight:600;">
            🤖 Deteksi Otomatis Sesuai Desain Ini
          </button>
          <div style="display:flex;gap:8px;">
            <button type="button" class="btn btn-primary" id="btnSaveTemplateLayout" data-action="saveTemplateLayout">
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" style="vertical-align:middle;margin-right:4px;"><path d="M19 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11l5 5v11a2 2 0 0 1-2 2z"></path><polyline points="17 21 17 13 7 13 7 21"></polyline><polyline points="7 3 7 8 15 8"></polyline></svg>
              Simpan Tata Letak Template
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
    qr_code: {
      ...(base.qr_code || {}),
      x: getF('adj_qr_x', base.qr_code?.x ?? 75.0),
      y: getF('adj_qr_y', base.qr_code?.y ?? 475.0),
      size: getF('adj_qr_size', base.qr_code?.size ?? 62.0),
      caption: getS('adj_qr_caption', base.qr_code?.caption ?? 'Scan Verifikasi'),
      show_caption: true,
    },
  };
}

function triggerAdjusterDebounce(immediate = false) {
  if (adjusterDebounceTimer) {
    clearTimeout(adjusterDebounceTimer);
    adjusterDebounceTimer = null;
  }
  const statusEl = byId('adjusterLiveStatus');
  if (statusEl) statusEl.textContent = '⏳ Memperbarui pratinjau...';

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
    if (statusEl) statusEl.textContent = '✓ Pratinjau diperbarui';
  } catch (err) {
    const statusEl = byId('adjusterLiveStatus');
    if (statusEl) statusEl.textContent = '⚠️ Gagal memperbarui: ' + err.message;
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
      const res = await api.post(`/api/sertifikat-eksternal/template-desain/${currentAdjusterTemplateId}/auto-layout`, fd);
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

  triggerAdjusterDebounce(true);
  await loadTemplateOptions();
  toast.ok(aiMsg, aiUsed ? '🤖 Gemini AI Vision Selesai' : 'Deteksi Selesai');
}
