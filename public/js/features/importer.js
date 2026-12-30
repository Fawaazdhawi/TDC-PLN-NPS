/* ============================================================================
 * KATEGORI        : FRONTEND FITUR - BULK IMPORT EXCEL & PDF MASSAL
 * FUNGSI          : Pratinjau dry-run multi-format Excel/CSV (Internal/Eksternal),
 *                   komit import atomik, unduh 3 template, dan unggah PDF massal.
 * CARI            : [CARI: bulk import excel, upload pdf massal, template import, dry run import]
 * TITIK UBAH UTAMA: updateModeHints, handleFiles, commitImport, uploadPdfs, initImporter
 * ============================================================================ */

/**
 * Bulk Import:
 * 1) Excel/CSV → PRATINJAU dari server (dry-run: BARU / DUPLIKAT / PERPANJANGAN / ARSIP / ERROR per baris)
 *    → Simpan (satu transaksi per berkas). Tidak ada lagi hasil "sukses" yang hanya ada di browser.
 * 2) PDF massal bernama {NID}_{Nama}_{Judul}.pdf (hasil aplikasi "sertifikat manager")
 *    → dicocokkan otomatis dengan data & diunggah satu per satu (batas body Vercel 4,5 MB).
 */
import { api, filenameFromDisposition } from '../core/api.js';
import { state, canManage } from '../core/store.js';
import { registerActions } from '../core/actions.js';
import { registerView } from '../core/session.js';
import { syncData } from '../core/data.js';
import { confirmDialog, setBusy } from '../ui/modal.js';
import { toast } from '../ui/toast.js';
import { esc, byId, kb } from '../utils/html.js';
import { isSyntheticNid, nidDisplayHtml } from '../utils/filename.js';
import { extractFilesFromDataTransfer, filterFilesByExtensions, getFileRelativePath } from '../utils/dropfiles.js';
import { prepareUpload } from './pdf.js';
import { renderResetZone } from './reset.js';
import { initPegawaiImport, installPegawaiImportDropzone, renderPegawaiImportState } from './pegawai_import.js';

let queue = [];       // [{ file, preview, result, committed, error, mode, overrides, refreshing }]
let pdfQueue = [];    // [{ file, status, pesan }]
let pdfPaused = false;
let pdfUploading = false;

const AKSI = {
  BARU: ['aktif', 'Baru'], PERPANJANGAN: ['renew', 'Perpanjangan'], ARSIP: ['history', 'Arsip'],
  DUPLIKAT: ['warn', 'Duplikat (di-skip)'], ERROR: ['expired', 'Error'],
};

function getImportMode() {
  return byId('importTargetMode')?.value || 'auto';
}

function updateModeHints() {
  const mode = getImportMode();
  const s1 = byId('importStep1Sub');
  const s2 = byId('importStep2Sub');
  const ds = byId('importDropSub');
  if (mode === 'external') {
    if (s1) s1.textContent = 'Mode Sertifikat Eksternal: cukup Nama Peserta & Judul (tanpa wajib NID, Unit Kerja, atau Kode Jabatan)';
    if (s2) s2.innerHTML = 'Pola berkas Eksternal: <code>{Nama_Peserta}_{Judul}.pdf</code> (tanpa NID)';
    if (ds) ds.textContent = 'Unggah Excel/CSV peserta eksternal atau hasil data.xlsx dari Certificate Manager (Mode Eksternal).';
  } else if (mode === 'internal') {
    if (s1) s1.textContent = '10 kolom baku TDC & 4 format Certificate Manager (urutan tahun bebas; dukung Tanpa NID)';
    if (s2) s2.innerHTML = 'Pola Internal: <code>{NID}_{Nama}_{Judul}.pdf</code> atau Tanpa NID <code>{Nama}_{Judul}.pdf</code> (opsional <code>_TAHUN.pdf</code>)';
    if (ds) ds.textContent = 'Mendukung format .xlsx, .xls, .xlsm, atau .csv pegawai internal (ber-NID maupun Tanpa NID, bebas urutan tahun).';
  } else {
    if (s1) s1.textContent = 'Deteksi otomatis: mendukung sertifikat Internal (ber-NID / Tanpa NID) & Eksternal';
    if (s2) s2.innerHTML = 'Internal: <code>{NID}_{Nama}_{Judul}.pdf</code> · Tanpa NID / Eksternal: <code>{Nama}_{Judul}.pdf</code> (opsional <code>_TAHUN.pdf</code>)';
    if (ds) ds.textContent = 'Mendukung format .xlsx, .xls, .xlsm, atau .csv (bebas mulai dari tahun mana saja).';
  }
}

function summaryCards(r) {
  const c = (cls, num, label) => `<div class="kpi ${cls}"><div class="num">${num}</div><div class="label">${label}</div></div>`;
  return `<div class="kpi-grid import-kpi">${c('', r.total_rows_read, 'Baris dibaca')}${c('', r.inserted_count, 'Baru')}${c('', r.renewed_count, 'Perpanjangan')}
    ${c('', r.archived_count, 'Arsip riwayat')}${c(r.skipped_duplicates_count ? 'warn' : '', r.skipped_duplicates_count, 'Duplikat di-skip')}${c(r.error_count ? 'danger' : '', r.error_count, 'Baris error')}</div>`;
}

function rowsTable(r, qIdx = 0, q = null) {
  const rows = r.rows || [];
  const filt = byId('importRowFilter')?.value || '';
  const shown = rows.filter((x) => !filt || x.aksi === filt).slice(0, 500);
  const isExt = r.import_mode === 'external' || getImportMode() === 'external';
  const idColHeader = isExt ? 'Instansi / Asal' : 'NID';
  const overrides = (q && q.overrides) || {};
  const busy = Boolean(q && q.refreshing);
  const canResolve = Boolean(q && !q.committed && !isExt);
  return `<div class="table-scroll-container-sm"><table class="mini-table import-table"><thead><tr><th>Baris</th><th>Hasil</th><th>${idColHeader}</th><th>Nama</th><th>Judul</th><th>Tahun</th><th>Keterangan</th></tr></thead><tbody>${
    shown.map((x) => {
      const [cls, label] = AKSI[x.aksi] || ['history', x.aksi];
      const idVal = isExt ? (x.instansi || (x.nid && x.nid !== '-' ? x.nid : 'Umum / Eksternal')) : (x.nid || '-');
      const idCellHtml = (!isExt && isSyntheticNid(x.nid)) ? nidDisplayHtml(x.nid, esc) : `<code>${esc(idVal)}</code>`;
      const rowKey = String(x.baris);
      const sel = overrides[rowKey] || '';
      let resolveHtml = '';
      if (canResolve && x.needs_resolution === 'AMBIGUOUS_NAME' && Array.isArray(x.candidates) && x.candidates.length) {
        const opts = x.candidates.map((c) => {
          const nidC = c.nid || '';
          const txt = `${nidC} — ${c.nama_lengkap || '-'} · ${c.unit_kerja || '-'} · ${c.nama_jabatan || '-'}`;
          return `<option value="${esc(nidC)}" ${sel === nidC ? 'selected' : ''}>${esc(txt)}</option>`;
        }).join('');
        resolveHtml = `<div class="import-resolve-box"><select class="import-resolve-select" data-change="onImportOverrideChange" data-qidx="${qIdx}" data-row="${esc(rowKey)}" ${busy ? 'disabled' : ''} aria-label="Pilih pegawai tujuan baris ${esc(rowKey)}"><option value="">-- Pilih pegawai tujuan --</option>${opts}</select></div>`;
      } else if (canResolve && x.needs_resolution === 'DELETED_NON_NID') {
        resolveHtml = `<div class="import-resolve-box"><select class="import-resolve-select" data-change="onImportOverrideChange" data-qidx="${qIdx}" data-row="${esc(rowKey)}" ${busy ? 'disabled' : ''} aria-label="Aksi pemulihan baris ${esc(rowKey)}"><option value="">-- Lewati baris ini --</option><option value="__RESTORE_NON_NID__" ${sel === '__RESTORE_NON_NID__' ? 'selected' : ''}>Pulihkan data NON-NID ini</option></select></div>`;
      } else if (canResolve && sel) {
        resolveHtml = `<div class="import-resolve-box"><button type="button" class="btn btn-outline btn-xs import-resolve-reset" data-action="clearImportOverride" data-qidx="${qIdx}" data-row="${esc(rowKey)}" ${busy ? 'disabled' : ''}>Batal pilihan</button></div>`;
      }
      return `<tr class="aksi-${esc(x.aksi.toLowerCase())}"><td class="num-col">${x.baris}</td><td><span class="status ${cls}">${label}</span></td>
      <td>${idCellHtml}</td><td>${esc(x.nama || '-')}</td><td>${esc(x.judul || '-')}</td><td>${esc(x.tahun ?? '-')}</td><td class="wrap-any">${esc(x.pesan)}${resolveHtml}</td></tr>`;
    }).join('')
    || '<tr><td colspan="7"><div class="empty-state">Tidak ada baris untuk filter ini.</div></td></tr>'}</tbody></table></div>
    ${rows.length > 500 ? `<p class="table-note">Menampilkan 500 dari ${rows.length} baris.</p>` : ''}`;
}

function renderQueue() {
  const wrap = byId('importResults');
  if (!wrap) return;
  if (!queue.length) { wrap.innerHTML = ''; byId('importActions').hidden = true; return; }
  wrap.innerHTML = queue.map((q, i) => {
    const r = q.result || q.preview;
    const modeTag = r && r.import_mode === 'external' ? ' · Eksternal (Non-NID)' : (r && r.import_mode === 'internal' ? ' · Internal' : '');
    const overrideCount = Object.keys(q.overrides || {}).length;
    const ovTag = overrideCount ? ` · ${overrideCount} pilihan manual` : '';
    const statusText = q.committed ? 'Tersimpan' : q.error ? 'Ditolak' : q.refreshing ? 'Memperbarui pratinjau...' : q.preview ? 'Pratinjau (belum disimpan)' : 'Memeriksa...';
    const head = `<div class="import-file-head"><div><b>${esc(q.file.name)}</b> <small>${kb(q.file.size)}${esc(modeTag)}${esc(ovTag)}</small></div>
      <span class="status ${q.committed ? 'aktif' : q.error ? 'expired' : 'history'}">${statusText}</span></div>`;
    if (q.error) return `<div class="import-file">${head}<div class="callout danger">${esc(q.error)}</div></div>`;
    if (!r) return `<div class="import-file">${head}<div class="skeleton-line"></div></div>`;
    return `<details class="import-file" ${i === 0 ? 'open' : ''}><summary>${head}</summary>${summaryCards(r)}<p class="note">${esc(r.message)}</p>${rowsTable(r, i, q)}</details>`;
  }).join('');
  const pending = queue.filter((q) => q.preview && !q.committed && !q.error);
  byId('importActions').hidden = !pending.length;
  const n = pending.reduce((a, q) => a + q.preview.inserted_count + q.preview.renewed_count + q.preview.archived_count, 0);
  const btn = byId('btnCommitImport');
  if (!btn.hasAttribute('aria-busy')) btn.textContent = `Simpan ${pending.length} berkas (${n} baris berubah)`;
}

async function refreshFilePreview(qIdx) {
  const q = queue[qIdx];
  if (!q || q.committed) return;
  q.refreshing = true;
  renderQueue();
  try {
    const fd = new FormData();
    fd.append('file', q.file, q.file.name);
    const ovKeys = Object.keys(q.overrides || {});
    if (ovKeys.length) fd.append('row_overrides', JSON.stringify(q.overrides));
    const targetMode = q.preview?.import_mode || q.mode || getImportMode();
    q.preview = await api.upload(`/api/import/excel?dry_run=true&mode=${encodeURIComponent(targetMode)}`, fd, { timeout: 180000 });
    q.error = null;
  } catch (e) {
    toast.err(e.message, 'Gagal Memperbarui Pratinjau');
  } finally {
    q.refreshing = false;
    renderQueue();
  }
}

async function onImportOverrideChange(el) {
  const qIdx = Number(el?.dataset?.qidx);
  const rowKey = String(el?.dataset?.row || '').trim();
  const val = String(el?.value || '').trim().toUpperCase();
  const q = queue[qIdx];
  if (!q || !rowKey || q.committed) return;
  if (!q.overrides) q.overrides = {};
  if (val) q.overrides[rowKey] = val;
  else delete q.overrides[rowKey];
  await refreshFilePreview(qIdx);
}

async function clearImportOverride(btn) {
  const qIdx = Number(btn?.dataset?.qidx);
  const rowKey = String(btn?.dataset?.row || '').trim();
  const q = queue[qIdx];
  if (!q || !rowKey || q.committed || !q.overrides) return;
  delete q.overrides[rowKey];
  await refreshFilePreview(qIdx);
}

/** Unggah berkas Excel/CSV terpilih ke endpoint dry-run dan isi antrean pratinjau. */
async function handleFiles(files) {
  if (!canManage()) return toast.warn('Hanya Admin & Staff TDC yang dapat melakukan Bulk Import.');
  const { matched: valid, skippedCount } = filterFilesByExtensions(files, ['.xlsx', '.xlsm', '.xls', '.csv']);
  if (!valid.length) return toast.warn('Pilih berkas Excel (.xlsx/.xls) atau CSV (.csv) sesuai template.');
  if (skippedCount > 0) toast.info(`${skippedCount} berkas dilewati karena bukan .xlsx/.xls/.xlsm/.csv.`);
  const mode = getImportMode();
  queue = valid.map((file) => ({ file, preview: null, result: null, committed: false, error: null, mode, overrides: {}, refreshing: false }));
  renderQueue();
  for (const q of queue) {
    try {
      const fd = new FormData(); fd.append('file', q.file, q.file.name);
      q.preview = await api.upload(`/api/import/excel?dry_run=true&mode=${encodeURIComponent(q.mode || mode)}`, fd, { timeout: 180000 });
    } catch (e) { q.error = e.message; }
    renderQueue();
  }
}

/** Konfirmasi dan simpan seluruh berkas import valid secara berurutan ke database. */
async function commitImport(btn) {
  const pending = queue.filter((q) => q.preview && !q.committed && !q.error);
  if (!pending.length) return;
  const changes = pending.reduce((a, q) => a + q.preview.inserted_count + q.preview.renewed_count + q.preview.archived_count, 0);
  if (!changes) return toast.info('Tidak ada baris baru untuk disimpan (semua duplikat atau error).');
  if (!(await confirmDialog(`Simpan ${changes} perubahan dari ${pending.length} berkas ke database? Baris error & duplikat dilewati.`, { title: 'Simpan Import', confirmText: 'Simpan', danger: false }))) return;
  setBusy(btn, true, 'Menyimpan...');
  let ok = 0;
  const fallbackMode = getImportMode();
  for (const q of pending) {
    try {
      const fd = new FormData(); fd.append('file', q.file, q.file.name);
      if (q.overrides && Object.keys(q.overrides).length) {
        fd.append('row_overrides', JSON.stringify(q.overrides));
      }
      const targetMode = q.preview?.import_mode || q.mode || fallbackMode;
      q.result = await api.upload(`/api/import/excel?mode=${encodeURIComponent(targetMode)}`, fd, { timeout: 180000 });
      q.committed = true; ok += 1;
    } catch (e) { q.error = `Gagal disimpan: ${e.message}`; }
    renderQueue();
  }
  setBusy(btn, false);
  if (ok) {
    const committedYears = new Set();
    for (const q of pending) {
      if (!q.committed || !q.result) continue;
      for (const r of (q.result.rows || [])) {
        if (r.aksi !== 'ERROR' && r.tahun) {
          const yr = Number(r.tahun);
          if (Number.isInteger(yr) && yr >= 1980 && yr <= 2100) committedYears.add(yr);
        }
      }
    }
    const yrEl = byId('pdfTargetYear');
    if (yrEl) {
      if (committedYears.size === 1) {
        const [onlyYr] = committedYears;
        yrEl.value = String(onlyYr);
        toast.info(`Tahun PDF otomatis disetel ke ${onlyYr} (kosongkan bila mengunggah PDF tahun lain).`, 'Siap Tahap 2');
      } else if (committedYears.size > 1) {
        yrEl.value = '';
      }
    }
    toast.ok(`${ok} berkas tersimpan ke database.`, 'Import Selesai');
    await syncData({ silent: true });
    renderResetZone();
  }
}

function cancelImport() {
  queue = [];
  const fi = byId('fileInput'); if (fi) fi.value = '';
  const ffi = byId('fileFolderInput'); if (ffi) ffi.value = '';
  renderQueue();
}

async function downloadTemplate(btn) {
  setBusy(btn, true, 'Mengunduh...');
  try {
    const res = await api.get('/api/import/template', { raw: true });
    const blob = await res.blob();
    const a = document.createElement('a'); a.href = URL.createObjectURL(blob);
    a.download = filenameFromDisposition(res.headers.get('content-disposition'), 'Template_Baku_Monitoring_TDC_PLN.xlsx');
    document.body.appendChild(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 5000);
  } catch (e) { toast.err(e.message, 'Template Gagal Diunduh'); } finally { setBusy(btn, false); }
}

async function downloadCertManagerTemplate(btn) {
  setBusy(btn, true, 'Mengunduh...');
  try {
    const res = await api.get('/api/import/template?format=cert_manager', { raw: true });
    const blob = await res.blob();
    const a = document.createElement('a'); a.href = URL.createObjectURL(blob);
    a.download = filenameFromDisposition(res.headers.get('content-disposition'), 'Template_Certificate_Manager_17Kolom_TDC.xlsx');
    document.body.appendChild(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 5000);
  } catch (e) { toast.err(e.message, 'Template Gagal Diunduh'); } finally { setBusy(btn, false); }
}

async function downloadExternalTemplate(btn) {
  setBusy(btn, true, 'Mengunduh...');
  try {
    const res = await api.get('/api/import/template?format=external', { raw: true });
    const blob = await res.blob();
    const a = document.createElement('a'); a.href = URL.createObjectURL(blob);
    a.download = filenameFromDisposition(res.headers.get('content-disposition'), 'Template_Import_Sertifikat_Eksternal_TDC.xlsx');
    document.body.appendChild(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 5000);
  } catch (e) { toast.err(e.message, 'Template Eksternal Gagal Diunduh'); } finally { setBusy(btn, false); }
}

// ------------------------------------------------------------------ PDF massal berdasarkan nama berkas
function pdfStatusMeta(status) {
  if (status === 'ok') return ['aktif', 'Tersimpan'];
  if (status === 'gagal') return ['expired', 'Gagal'];
  if (status === 'proses') return ['history', 'Mengunggah...'];
  return ['history', pdfPaused ? 'Dijeda' : 'Menunggu'];
}

function updatePdfSummary() {
  const sum = { ok: 0, gagal: 0, tunggu: 0 };
  pdfQueue.forEach((q) => { if (q.status === 'ok') sum.ok += 1; else if (q.status === 'gagal') sum.gagal += 1; else sum.tunggu += 1; });
  const sumEl = byId('pdfQueueSummary');
  if (sumEl) {
    sumEl.textContent = pdfQueue.length
      ? `${sum.ok} tersimpan · ${sum.gagal} gagal · ${sum.tunggu} menunggu${pdfPaused ? ' (dijeda)' : ''}`
      : '';
  }
  const btnUp = byId('btnUploadPdfs');
  if (btnUp) btnUp.disabled = pdfUploading || !pdfQueue.some((q) => q.status === 'tunggu' || q.status === 'gagal');
  const btnPause = byId('btnPausePdfs');
  if (btnPause) {
    btnPause.hidden = !pdfUploading;
    btnPause.textContent = pdfPaused ? 'Lanjutkan' : 'Jeda';
  }
  const btnExp = byId('btnExportFailedPdfs');
  if (btnExp) btnExp.hidden = sum.gagal === 0;
}

function updatePdfRow(index) {
  const tbl = byId('pdfQueueTable');
  const q = pdfQueue[index];
  if (!tbl || !q) return;
  const row = tbl.querySelector(`tbody tr[data-idx="${index}"]`);
  if (!row) { renderPdfQueue(); return; }
  const [cls, label] = pdfStatusMeta(q.status);
  const statusEl = row.querySelector('td:nth-child(3) .status');
  const msgEl = row.querySelector('td:nth-child(4)');
  if (statusEl) { statusEl.className = `status ${cls}`; statusEl.textContent = label; }
  if (msgEl) msgEl.textContent = q.pesan || '';
  updatePdfSummary();
}

function renderPdfQueue() {
  const tbl = byId('pdfQueueTable');
  if (!tbl) return;
  updatePdfSummary();
  tbl.innerHTML = pdfQueue.length ? `<thead><tr><th>Berkas</th><th>Ukuran</th><th>Status</th><th>Keterangan</th></tr></thead><tbody>${pdfQueue.map((q, idx) => {
    const [cls, label] = pdfStatusMeta(q.status);
    return `<tr data-idx="${idx}"><td class="wrap-any"><code>${esc(q.file.name)}</code></td><td class="nowrap">${kb(q.file.size)}</td>
      <td><span class="status ${cls}">${label}</span></td>
      <td class="wrap-any">${esc(q.pesan || '')}</td></tr>`;
  }).join('')}</tbody>` : '';
}

function addPdfFiles(files) {
  const { matched, skippedCount } = filterFilesByExtensions(files, ['.pdf']);
  if (!matched.length) {
    toast.warn('Tidak ada berkas .pdf valid pada pilihan atau folder tersebut.');
    return;
  }
  const existingKeys = new Set(pdfQueue.map((q) => `${q.file.name}::${q.file.size}::${getFileRelativePath(q.file)}`));
  let added = 0;
  let dup = 0;
  for (const file of matched) {
    const key = `${file.name}::${file.size}::${getFileRelativePath(file)}`;
    if (existingKeys.has(key)) {
      dup += 1;
      continue;
    }
    existingKeys.add(key);
    pdfQueue.push({ file, status: 'tunggu', pesan: '' });
    added += 1;
  }
  pdfPaused = false;
  renderPdfQueue();
  const parts = [`${added} PDF ditambahkan ke antrean.`];
  if (dup > 0) parts.push(`${dup} duplikat dilewati.`);
  if (skippedCount > 0) parts.push(`${skippedCount} non-PDF dilewati.`);
  toast.info(parts.join(' '), 'Antrean PDF');
}

function pickPdfs(el) {
  addPdfFiles(el?.files || []);
  if (el) el.value = '';
}

function togglePausePdfs() {
  if (!pdfUploading) return;
  pdfPaused = !pdfPaused;
  updatePdfSummary();
  if (pdfPaused) toast.info('Antrean PDF dijeda setelah berkas saat ini selesai.', 'Dijeda');
}

function sanitizeCsvCell(v) {
  const s = String(v ?? '').replace(/\r?\n/g, ' ');
  const safe = /^[=+\-@\t\r]/.test(s) ? `'${s}` : s;
  return `"${safe.replace(/"/g, '""')}"`;
}

function exportFailedPdfsCsv() {
  const failed = pdfQueue.filter((q) => q.status === 'gagal');
  if (!failed.length) return toast.info('Tidak ada berkas PDF yang gagal.');
  const lines = ['Berkas,Ukuran_Byte,Keterangan'];
  failed.forEach((q) => {
    lines.push([sanitizeCsvCell(q.file.name), q.file.size, sanitizeCsvCell(q.pesan || 'Gagal')].join(','));
  });
  const blob = new Blob([`\ufeff${lines.join('\n')}`], { type: 'text/csv;charset=utf-8' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a'); a.href = url; a.download = 'gagal_unggah_pdf_tdc.csv';
  document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 5000);
}

/** Proses dan unggah batch PDF berdasar pola nama berkas ke endpoint pencocokan otomatis. */
async function uploadPdfs(btn) {
  const timpa = byId('pdfTimpa')?.checked;
  const mode = getImportMode();
  const yrRaw = (byId('pdfTargetYear')?.value || '').trim();
  let tahunParam = '';
  if (yrRaw) {
    if (!/^\d{4}$/.test(yrRaw) || Number(yrRaw) < 1980 || Number(yrRaw) > 2100) {
      return toast.warn('Tahun PDF harus 4 digit antara 1980 dan 2100 (atau kosongkan untuk otomatis).');
    }
    tahunParam = `&tahun=${encodeURIComponent(yrRaw)}`;
  }
  pdfPaused = false;
  pdfUploading = true;
  setBusy(btn, true, 'Mengunggah...');
  updatePdfSummary();
  for (let idx = 0; idx < pdfQueue.length; idx += 1) {
    while (pdfPaused && pdfUploading) {
      await new Promise((r) => setTimeout(r, 300));
    }
    const q = pdfQueue[idx];
    if (q.status === 'ok') continue;
    q.status = 'proses'; q.pesan = ''; updatePdfRow(idx);
    try {
      const prepared = await prepareUpload(q.file, q.file.name);
      const fd = new FormData(); fd.append('file', prepared.file, q.file.name);
      const r = await api.upload(`/api/dokumen/unggah-berdasarkan-nama?mode=${encodeURIComponent(mode)}${timpa ? '&timpa=true' : ''}${tahunParam}`, fd, { timeout: 120000 });
      q.status = 'ok';
      const d = r.dokumen || {};
      const yrTag = r.tahun ? ` (${r.tahun})` : '';
      const jenisLabel = r.jenis === 'sertifikat_eksternal'
        ? 'Eksternal'
        : (r.jenis === 'pelatihan' ? `Pelatihan${yrTag}` : (r.jenis === 'riwayat' ? `Arsip Riwayat${yrTag}` : `Sertifikat${yrTag}`));
      q.pesan = `${jenisLabel} ${r.pegawai} · ${kb(d.ukuran_asli)} → ${kb(d.ukuran)}`;
    } catch (e) {
      q.status = 'gagal';
      const kand = e.body && e.body.detail && e.body.detail.kandidat;
      q.pesan = e.message + (kand && kand.length ? ` Kandidat terdekat: ${kand.slice(0, 3).join(', ')}` : '');
    }
    updatePdfRow(idx);
  }
  pdfUploading = false;
  pdfPaused = false;
  setBusy(btn, false);
  updatePdfSummary();
  const ok = pdfQueue.filter((q) => q.status === 'ok').length;
  if (ok) { toast.ok(`${ok} PDF tersimpan.`, 'Unggah PDF Massal'); await syncData({ silent: true }); }
}

function installDropzones() {
  const dz = byId('dropZone');
  if (dz && !dz.dataset.ready) {
    dz.dataset.ready = '1';
    ['dragover', 'dragleave', 'drop'].forEach((ev) => dz.addEventListener(ev, async (e) => {
      e.preventDefault();
      dz.classList.toggle('drag', ev === 'dragover');
      if (ev === 'drop' && e.dataTransfer) {
        const extracted = await extractFilesFromDataTransfer(e.dataTransfer);
        if (extracted.length) handleFiles(extracted);
      }
    }));
  }

  const pdz = byId('pdfDropZone');
  if (pdz && !pdz.dataset.ready) {
    pdz.dataset.ready = '1';
    ['dragover', 'dragleave', 'drop'].forEach((ev) => pdz.addEventListener(ev, async (e) => {
      e.preventDefault();
      pdz.classList.toggle('drag', ev === 'dragover');
      if (ev === 'drop' && e.dataTransfer) {
        const extracted = await extractFilesFromDataTransfer(e.dataTransfer);
        if (extracted.length) addPdfFiles(extracted);
      }
    }));
  }
}

/** Daftarkan view import beserta dropzone dan aksi unggah Excel maupun PDF massal. */
export function initImporter() {
  initPegawaiImport();
  registerView('import', () => { installDropzones(); installPegawaiImportDropzone(); updateModeHints(); renderQueue(); renderPdfQueue(); renderPegawaiImportState(); renderResetZone(); });
  registerActions({
    pickImportFiles: (el) => { handleFiles(el.files || []); if (el) el.value = ''; },
    commitImport,
    cancelImport,
    downloadTemplate,
    downloadCertManagerTemplate,
    downloadExternalTemplate,
    changeImportMode: () => { updateModeHints(); renderQueue(); },
    rerenderImport: () => renderQueue(),
    onImportOverrideChange,
    clearImportOverride,
    pickPdfs,
    uploadPdfs,
    togglePausePdfs,
    exportFailedPdfsCsv,
    clearPdfs: () => {
      pdfPaused = false;
      pdfQueue = [];
      const i = byId('pdfFiles'); if (i) i.value = '';
      const fi = byId('pdfFolderInput'); if (fi) fi.value = '';
      renderPdfQueue();
    },
  });
}
