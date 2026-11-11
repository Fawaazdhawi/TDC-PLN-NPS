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
  page: 1,
  perPage: 15,
  totalPages: 1,
  total: 0,
  parsedBulkRows: [],
  bulkFilename: '',
};

let previewBlobUrl = null;

let currentExtSubMenu = 'generate';

function switchExtSubMenu(target) {
  const menu = (typeof target === 'string') ? target : (target?.dataset?.menu || 'generate');
  currentExtSubMenu = menu;
  const tabGen = byId('tabExtMenuGenerate');
  const tabData = byId('tabExtMenuData');
  const tabTemplate = byId('tabExtMenuTemplate');
  if (tabGen) tabGen.classList.toggle('active', menu === 'generate');
  if (tabData) tabData.classList.toggle('active', menu === 'data');
  if (tabTemplate) tabTemplate.classList.toggle('active', menu === 'template');

  const subGen = byId('subviewExtGenerate');
  const subData = byId('subviewExtData');
  const subTemplate = byId('subviewExtTemplate');
  if (subGen) subGen.hidden = menu !== 'generate';
  if (subData) subData.hidden = menu !== 'data';
  if (subTemplate) subTemplate.hidden = menu !== 'template';

  if (menu === 'generate') {
    initGenerateFormDefaults();
  } else if (menu === 'data') {
    loadExternalCertificates();
  } else if (menu === 'template') {
    loadTemplateDesainInfo();
  }
}

function openExtDataSubMenu() {
  closeModal();
  activateView('sertifikatEksternal');
  switchExtSubMenu('data');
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
  registerView('sertifikatEksternal', () => {
    switchExtSubMenu(currentExtSubMenu || 'generate');
  });

  registerActions({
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
    submitUploadTemplate,
    resetTemplateToDefault,
    zoomActiveTemplate,
  });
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

  openModal(`
    <div class="edit-ext-modal">
      <div class="preview-head" style="margin-bottom:16px;">
        <div>
          <span class="eyebrow">Koreksi & Edit Sertifikat Eksternal</span>
          <h3 style="margin:4px 0 0 0;">Edit Data: ${esc(item.nama_peserta)}</h3>
          <span class="muted" style="font-size:0.85rem;">Perubahan data atau nama atasan akan langsung meng-generate ulang dokumen PDF resmi.</span>
        </div>
      </div>

      <div style="display:grid;grid-template-columns:repeat(auto-fit, minmax(260px, 1fr));gap:14px;margin-bottom:14px;">
        <div>
          <label for="editExtNama" style="display:block;margin-bottom:5px;font-weight:600;font-size:0.85rem;">Nama Lengkap Peserta <span style="color:var(--c-danger,#dc2626);">*</span></label>
          <input type="text" id="editExtNama" value="${esc(item.nama_peserta)}" style="width:100%;" autocomplete="off">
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
      <div style="background:var(--bg-subtle,#f8fafc);border:1px solid var(--border,#cbd5e1);padding:14px;border-radius:8px;margin-bottom:20px;">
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
    const fields = ['genSingleNama', 'genSingleInstansi', 'genSingleEmail', 'genSingleTelp', 'genSingleJudul', 'genSinglePelaksanaan', 'genSingleNomor'];
    fields.forEach((id) => { const el = byId(id); if (el) el.value = ''; });
  }
}

async function handleSingleGenerate() {
  const nama = (byId('genSingleNama')?.value || '').trim();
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
          <div><span>Instansi / Asal</span><b>${esc(created.instansi)}</b></div>
          <div><span>Judul Pelatihan</span>${esc(created.judul_pelatihan)}</div>
          <div><span>Masa Berlaku</span>${created.masa_berlaku_tahun > 0 ? created.masa_berlaku_tahun + ' Tahun' : 'Berlaku Selamanya'}</div>
        </div>
        <div class="modal-actions" style="justify-content:center;gap:10px;">
          <button type="button" class="btn btn-outline" data-action="closeModal">Tutup</button>
          <button type="button" class="btn btn-outline" data-action="previewExtPdf" data-id="${esc(created.id_sertifikat_eksternal)}">👁️ Pratinjau PDF</button>
          <button type="button" class="btn btn-primary" data-action="downloadExtPdf" data-id="${esc(created.id_sertifikat_eksternal)}">📥 Unduh PDF</button>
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
  const instansi = (byId('genSingleInstansi')?.value || 'PT MITRA INDUSTRI INDONESIA').trim();
  const judul = (byId('genSingleJudul')?.value || 'ULTRA-SUPERCRITICAL (USC)BOILER SIMULATOR TRAINING').trim();
  const tglTerbit = byId('genSingleTglTerbit')?.value || toIsoDate(todayWib());
  const tglPelaksanaan = (byId('genSinglePelaksanaan')?.value || '4–7 Mei 2026').trim();
  const kota = (byId('genSingleKota')?.value || 'Surabaya').trim();
  const nomor = (byId('genSingleNomor')?.value || '273/TDC/PLN-NPS/V/2026').trim();
  const masa = parseInt(byId('genSingleMasa')?.value || '0', 10);
  const signerNama = (byId('genSingleSignerNama')?.value || 'WILLY SISKA').trim();
  const signerJabatan = (byId('genSingleSignerJabatan')?.value || 'Director Human Capital').trim();

  const payload = {
    nama_peserta: nama,
    instansi: instansi,
    judul_pelatihan: judul,
    tgl_terbit: tglTerbit,
    tgl_pelaksanaan: tglPelaksanaan,
    kota_terbit: kota,
    nomor_sertifikat: nomor,
    masa_berlaku_tahun: masa,
    nama_penandatangan: signerNama,
    jabatan_penandatangan: signerJabatan,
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

  const defaultMeta = {
    judul_pelatihan: (byId('bulkDefaultJudul')?.value || '').trim(),
    tgl_pelaksanaan: (byId('bulkDefaultPelaksanaan')?.value || '').trim(),
    tgl_terbit: byId('bulkDefaultTglTerbit')?.value || toIsoDate(todayWib()),
    instansi: (byId('bulkDefaultInstansi')?.value || 'Eksternal').trim(),
    masa_berlaku_tahun: parseInt(byId('bulkDefaultMasa')?.value || '0', 10),
    kota_terbit: 'Surabaya',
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
  if (!dz || dz.dataset.ready) return;
  dz.dataset.ready = '1';
  ['dragover', 'dragleave', 'drop'].forEach((ev) => dz.addEventListener(ev, (e) => {
    e.preventDefault();
    dz.classList.toggle('drag', ev === 'dragover');
    if (ev === 'drop' && e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files.length) {
      handlePickedTemplateFile(e.dataTransfer.files[0]);
    }
  }));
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
  } catch (err) {
    toast.err(err.message, 'Gagal Memuat Info Template');
  }
}

function handlePickedTemplateFile(file) {
  if (!file) return;

  const validTypes = ['image/png', 'image/jpeg', 'image/jpg', 'image/webp'];
  if (!validTypes.includes(file.type.toLowerCase()) && !/\.(png|jpe?g|webp)$/i.test(file.name)) {
    toast.err('Harap pilih berkas gambar bertipe PNG, JPG, JPEG, atau WebP.', 'Format Tidak Valid');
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

  const reader = new FileReader();
  reader.onload = (evt) => {
    if (thumbImg) thumbImg.src = evt.target.result;
  };
  reader.readAsDataURL(file);

  if (nameEl) nameEl.textContent = file.name;
  if (metaEl) metaEl.textContent = `${(file.size / 1024).toFixed(1)} KB`;

  if (inputNama && !inputNama.value.trim()) {
    inputNama.value = `Desain Template ${file.name.replace(/\.[^/.]+$/, '').replace(/_/g, ' ')}`;
  }

  if (btnSubmit) btnSubmit.disabled = false;
  if (btnCancel) btnCancel.style.display = 'inline-flex';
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
    toast.info('Mengunggah dan mengoptimasi desain template...', 'Unggah Template');
    const formData = new FormData();
    formData.append('file', pickedTemplateFile);
    formData.append('nama_template', nama);
    formData.append('catatan', catatan);

    await api.upload('/api/sertifikat-eksternal/template-desain/upload', formData);
    toast.ok('Template desain sertifikat berhasil diperbarui dan diterapkan!', 'Berhasil');

    clearPickedTemplate();
    if (inputNama) inputNama.value = '';
    if (inputCatatan) inputCatatan.value = '';

    await loadTemplateDesainInfo();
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
  } catch (err) {
    toast.err(err.message, 'Gagal Reset Template');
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
