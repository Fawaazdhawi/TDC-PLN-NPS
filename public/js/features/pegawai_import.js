/* ============================================================================
 * KATEGORI        : FRONTEND FITUR - BULK IMPORT DATA PEGAWAI (MASTER SDM)
 * FUNGSI          : Unduh template Excel berbasis pegawai.xls, pratinjau dry-run
 *                   multi-format (.xls/.xlsx/.csv) beserta pencocokan sertifikat,
 *                   timpa duplikat in-place, dan gabung aman NON-NID 1-to-1.
 * CARI            : [CARI: bulk import pegawai, template pegawai, pegawai.xls, importPanelPegawai]
 * TITIK UBAH UTAMA: switchImportSection, openPegawaiBulkImport, downloadPegawaiTemplate, handlePegawaiFile, commitPegawaiImport, initPegawaiImport
 * ============================================================================ */

import { api, filenameFromDisposition } from '../core/api.js';
import { canManage } from '../core/store.js';
import { registerActions } from '../core/actions.js';
import { activateView } from '../core/session.js';
import { syncData } from '../core/data.js';
import { confirmDialog, setBusy } from '../ui/modal.js';
import { toast } from '../ui/toast.js';
import { esc, byId, kb } from '../utils/html.js';
import { extractFilesFromDataTransfer, filterFilesByExtensions } from '../utils/dropfiles.js';

const MAX_PEGAWAI_FILE_BYTES = 15 * 1024 * 1024;
const ALLOWED_EXTS = ['.xls', '.xlsx', '.xlsm', '.csv'];

let pegImportState = {
  file: null,
  preview: null,
  result: null,
  committed: false,
  error: null,
  busy: false,
};

const PEG_AKSI = {
  BARU: ['aktif', 'Baru'],
  TIMPA: ['warn', 'Duplikat (Timpa)'],
  GABUNG_NON_NID: ['renew', 'Gabung NON-NID'],
  TIDAK_BERUBAH: ['history', 'Tetap (Cocok)'],
  ERROR: ['expired', 'Error'],
};

function isMergeNonNidChecked() {
  const el = byId('pegImportMergeNonNid');
  return el ? Boolean(el.checked) : true;
}

/** Alihkan sub-tab di halaman Bulk Import antara Sertifikat/Pelatihan dan Data Pegawai. */
export function switchImportSection(section = 'cert') {
  const isPeg = section === 'pegawai';
  const tabCert = byId('importTabCert');
  const tabPeg = byId('importTabPegawai');
  const panelCert = byId('importPanelCert');
  const panelPeg = byId('importPanelPegawai');

  if (tabCert) {
    tabCert.classList.toggle('active', !isPeg);
    tabCert.setAttribute('aria-selected', isPeg ? 'false' : 'true');
  }
  if (tabPeg) {
    tabPeg.classList.toggle('active', isPeg);
    tabPeg.setAttribute('aria-selected', isPeg ? 'true' : 'false');
  }
  if (panelCert) panelCert.hidden = isPeg;
  if (panelPeg) panelPeg.hidden = !isPeg;
  if (isPeg) {
    installPegawaiImportDropzone();
    renderPegawaiImportState();
  }
}

/** Pintasan dari toolbar halaman Data Pegawai langsung menuju panel Bulk Import Pegawai. */
export function openPegawaiBulkImport() {
  activateView('import');
  switchImportSection('pegawai');
}

function kpiGridHtml(r) {
  const card = (cls, num, label) => `<div class="kpi ${cls}"><div class="num">${num}</div><div class="label">${label}</div></div>`;
  return `<div class="kpi-grid import-kpi">
    ${card('', r.total_rows_read || 0, 'Baris dibaca')}
    ${card('', r.inserted_count || 0, 'Pegawai baru')}
    ${card((r.overwritten_count || 0) ? 'warn' : '', r.overwritten_count || 0, 'Duplikat ditimpa')}
    ${card('', r.matched_certificates_count || 0, 'Sertifikat cocok')}
    ${card('', r.matched_trainings_count || 0, 'Pelatihan cocok')}
    ${card((r.merged_non_nid_count || 0) ? 'warn' : '', r.merged_non_nid_count || 0, 'NON-NID digabung')}
    ${card((r.error_count || 0) ? 'danger' : '', r.error_count || 0, 'Baris error')}
  </div>`;
}

function rowsTableHtml(r) {
  const rows = r.rows || [];
  const filt = byId('pegImportRowFilter')?.value || '';
  const shown = rows.filter((x) => !filt || x.aksi === filt).slice(0, 500);
  const bodyHtml = shown.length
    ? shown.map((x) => {
      const [cls, label] = PEG_AKSI[x.aksi] || ['history', x.aksi];
      const matchText = `${x.sertifikat_cocok || 0} sert · ${x.pelatihan_cocok || 0} pel`;
      return `<tr class="aksi-${esc(String(x.aksi || '').toLowerCase())}">
        <td class="num-col">${esc(x.baris)}</td>
        <td><span class="status ${cls}">${esc(label)}</span></td>
        <td><code>${esc(x.nid || '-')}</code></td>
        <td>${esc(x.nama || '-')}</td>
        <td>${esc(x.unit_kerja || '-')}</td>
        <td class="nowrap">${esc(matchText)}</td>
        <td class="wrap-any">${esc(x.perubahan ? `${x.perubahan} · ${x.pesan || ''}` : (x.pesan || '-'))}</td>
      </tr>`;
    }).join('')
    : '<tr><td colspan="7"><div class="empty-state">Tidak ada baris untuk filter ini.</div></td></tr>';

  let noteHtml = '';
  if (r.rows_truncated) {
    noteHtml = `<p class="table-note">Menampilkan ${shown.length} baris prioritas dari total ${r.rows_total || rows.length} baris (Error, Gabung NON-NID, &amp; Duplikat Ditimpa didahulukan).</p>`;
  } else if (rows.length > 500) {
    noteHtml = `<p class="table-note">Menampilkan 500 dari ${rows.length} baris.</p>`;
  }

  return `<div class="table-scroll-container-sm">
    <table class="mini-table import-table">
      <thead>
        <tr>
          <th>Baris</th>
          <th>Status</th>
          <th>NID</th>
          <th>Nama Pegawai</th>
          <th>Unit Kerja</th>
          <th>Cocok di DB</th>
          <th>Keterangan / Perubahan</th>
        </tr>
      </thead>
      <tbody>${bodyHtml}</tbody>
    </table>
  </div>${noteHtml}`;
}

export function renderPegawaiImportState() {
  const wrap = byId('pegImportResults');
  const actions = byId('pegImportActions');
  const btnCommit = byId('btnCommitPegawaiImport');
  if (!wrap) return;

  const st = pegImportState;
  if (!st.file) {
    wrap.innerHTML = '';
    if (actions) actions.hidden = true;
    return;
  }

  const r = st.result || st.preview;
  const fmtTag = r && r.detected_format
    ? ` · ${String(r.detected_format).toUpperCase()}${r.detected_sheet ? ` (${r.detected_sheet})` : ''}`
    : '';
  const statusBadge = st.committed
    ? '<span class="status aktif">Tersimpan</span>'
    : st.error
      ? '<span class="status expired">Ditolak</span>'
      : st.preview
        ? '<span class="status history">Pratinjau (belum disimpan)</span>'
        : '<span class="status history">Memeriksa berkas...</span>';

  const head = `<div class="import-file-head">
    <div><b>${esc(st.file.name)}</b> <small>${kb(st.file.size)}${esc(fmtTag)}</small></div>
    ${statusBadge}
  </div>`;

  if (st.error) {
    wrap.innerHTML = `<div class="import-file">${head}<div class="callout danger">${esc(st.error)}</div></div>`;
    if (actions) actions.hidden = true;
    return;
  }

  if (!r) {
    wrap.innerHTML = `<div class="import-file">${head}<div class="skeleton-line"></div></div>`;
    if (actions) actions.hidden = true;
    return;
  }

  const warnings = Array.isArray(r.homonym_non_nid_warnings) ? r.homonym_non_nid_warnings : [];
  const warnHtml = warnings.length
    ? `<div class="callout warn" style="margin-bottom:10px;"><b>Nama kembar NON-NID dilewati dari penggabungan otomatis (${warnings.length}):</b> ${esc(warnings.slice(0, 10).join('; '))}${warnings.length > 10 ? ' ...' : ''}</div>`
    : '';

  const extraStats = [];
  if (r.columns_mapped && r.columns_mapped.length) extraStats.push(`Kolom terdeteksi: ${r.columns_mapped.join(', ')}`);
  if (r.intra_file_duplicates_count) extraStats.push(`${r.intra_file_duplicates_count} NID duplikat di dalam file (baris terakhir dipakai)`);
  if (r.deactivated_count) extraStats.push(`${r.deactivated_count} pegawai berstatus nonaktif/resign`);
  const extraLine = extraStats.length ? `<p class="note">${esc(extraStats.join(' · '))}</p>` : '';

  wrap.innerHTML = `<div class="import-file">
    ${head}
    ${kpiGridHtml(r)}
    <p class="note">${esc(r.message || '')}</p>
    ${extraLine}
    ${warnHtml}
    ${rowsTableHtml(r)}
  </div>`;

  const actionable = (r.inserted_count || 0) + (r.overwritten_count || 0) + (r.merged_non_nid_count || 0);
  if (actions) actions.hidden = Boolean(st.committed || !st.preview);
  if (btnCommit && !btnCommit.hasAttribute('aria-busy')) {
    btnCommit.disabled = actionable === 0;
    btnCommit.textContent = actionable > 0
      ? `Simpan ${actionable} perubahan pegawai ke database`
      : 'Tidak ada perubahan untuk disimpan';
  }
}

async function handlePegawaiFile(files) {
  if (!canManage()) return toast.warn('Hanya Admin & Staff TDC yang dapat melakukan Bulk Import Pegawai.');
  const { matched, skippedCount } = filterFilesByExtensions(files, ALLOWED_EXTS);
  if (!matched.length) {
    return toast.warn('Pilih berkas pegawai berformat .xls, .xlsx, .xlsm, atau .csv.');
  }
  if (skippedCount > 0) {
    toast.info(`${skippedCount} berkas dilewati karena bukan .xls/.xlsx/.xlsm/.csv.`);
  }
  const file = matched[0];
  if (file.size > MAX_PEGAWAI_FILE_BYTES) {
    return toast.warn(`Ukuran berkas (${kb(file.size)}) melebihi batas maksimal 15 MB.`);
  }

  pegImportState = { file, preview: null, result: null, committed: false, error: null, busy: true };
  renderPegawaiImportState();

  try {
    const fd = new FormData();
    fd.append('file', file, file.name);
    const mergeFlag = isMergeNonNidChecked() ? 'true' : 'false';
    const preview = await api.upload(`/api/pegawai/import/preview?merge_non_nid=${mergeFlag}`, fd, { timeout: 180000 });
    pegImportState.preview = preview;
  } catch (e) {
    pegImportState.error = e?.message || 'Gagal memproses pratinjau berkas pegawai.';
  } finally {
    pegImportState.busy = false;
    renderPegawaiImportState();
  }
}

async function commitPegawaiImport(btn) {
  const st = pegImportState;
  if (!st.file || !st.preview || st.committed || st.error) return;
  const r = st.preview;
  const totalChanges = (r.inserted_count || 0) + (r.overwritten_count || 0) + (r.merged_non_nid_count || 0);
  if (!totalChanges) {
    return toast.info('Tidak ada data baru atau perubahan untuk disimpan.');
  }

  const confirmed = await confirmDialog(
    `Simpan ${r.inserted_count || 0} pegawai baru, timpa ${r.overwritten_count || 0} pegawai duplikat, dan gabung ${r.merged_non_nid_count || 0} NON-NID ke database? Seluruh sertifikat & pelatihan yang sudah cocok (${r.matched_certificates_count || 0} sertifikat, ${r.matched_trainings_count || 0} pelatihan) tetap terhubung otomatis.`,
    { title: 'Simpan Bulk Import Pegawai', confirmText: 'Simpan Pegawai', danger: false },
  );
  if (!confirmed) return;

  setBusy(btn, true, 'Menyimpan...');
  try {
    const fd = new FormData();
    fd.append('file', st.file, st.file.name);
    const mergeFlag = isMergeNonNidChecked() ? 'true' : 'false';
    const res = await api.upload(`/api/pegawai/import?dry_run=false&merge_non_nid=${mergeFlag}`, fd, { timeout: 240000 });
    st.result = res;
    st.committed = true;
    toast.ok(res.message || 'Data pegawai berhasil di-import.', 'Import Pegawai Selesai');
    await syncData({ silent: true });
  } catch (e) {
    st.error = `Gagal disimpan: ${e?.message || 'Kesalahan server.'}`;
    toast.err(st.error, 'Import Pegawai Gagal');
  } finally {
    setBusy(btn, false);
    renderPegawaiImportState();
  }
}

function cancelPegawaiImport() {
  pegImportState = { file: null, preview: null, result: null, committed: false, error: null, busy: false };
  const fi = byId('pegImportFileInput');
  if (fi) fi.value = '';
  renderPegawaiImportState();
}

async function downloadPegawaiTemplate(btn) {
  setBusy(btn, true, 'Mengunduh...');
  try {
    const res = await api.get('/api/pegawai/import/template', { raw: true });
    const blob = await res.blob();
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = filenameFromDisposition(res.headers.get('content-disposition'), 'Template_Bulk_Import_Pegawai_TDC.xlsx');
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 5000);
  } catch (e) {
    toast.err(e?.message || 'Template pegawai gagal diunduh.', 'Gagal Mengunduh');
  } finally {
    setBusy(btn, false);
  }
}

export function installPegawaiImportDropzone() {
  const dz = byId('pegImportDropZone');
  if (!dz || dz.dataset.ready) return;
  dz.dataset.ready = '1';
  ['dragover', 'dragleave', 'drop'].forEach((ev) => dz.addEventListener(ev, async (e) => {
    e.preventDefault();
    dz.classList.toggle('drag', ev === 'dragover');
    if (ev === 'drop' && e.dataTransfer) {
      const extracted = await extractFilesFromDataTransfer(e.dataTransfer);
      if (extracted.length) handlePegawaiFile(extracted);
    }
  }));
}

export function initPegawaiImport() {
  registerActions({
    switchImportSection: (el) => switchImportSection(el?.dataset?.section || 'cert'),
    openPegawaiBulkImport,
    downloadPegawaiTemplate,
    pickPegawaiImportFile: (el) => {
      handlePegawaiFile(el?.files || []);
      if (el) el.value = '';
    },
    repreviewPegawaiImport: () => {
      if (pegImportState.file && !pegImportState.committed) {
        handlePegawaiFile([pegImportState.file]);
      }
    },
    rerenderPegawaiImport: () => renderPegawaiImportState(),
    commitPegawaiImport,
    cancelPegawaiImport,
  });
}
