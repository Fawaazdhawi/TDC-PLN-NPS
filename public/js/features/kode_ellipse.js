/* ============================================================================
 * KATEGORI        : FRONTEND FITUR - KODE ELLIPSE (MSO765 / FOR NPS 0726)
 * FUNGSI          : Antarmuka 3 sub-tab untuk Admin & Staff TDC:
 *                   (1) Data 10-kolom MSO765 + Ekspor For NPS 0726.xlsx,
 *                   (2) Kamus 1.133 kode resmi & statistik pemakaian + CRUD/Impor,
 *                   (3) Sertifikat tanpa kode + saran otomatis & assign massal.
 * CARI            : [CARI: kode ellipse, MSO765, For NPS 0726, kamus ellipse, assign kode]
 * TITIK UBAH UTAMA: initKodeEllipse, loadEllipseSummary, loadEllipseRecords, loadEllipseCatalog, loadEllipseMissing
 * ============================================================================ */

import { api, apiUrl, filenameFromDisposition } from '../core/api.js';
import { canManage, state } from '../core/store.js';
import { registerActions } from '../core/actions.js';
import { registerView } from '../core/session.js';
import { openModal, closeModal, withBusy } from '../ui/modal.js';
import { toast } from '../ui/toast.js';
import { emptyRow } from '../ui/table.js';
import { statusPill } from '../ui/charts.js';
import { ICON } from '../ui/icons.js';
import { esc, byId } from '../utils/html.js';
import { buildFileName } from '../utils/filename.js';

export const ELLIPSE_TABS = ['records', 'catalog', 'missing'];

const elState = {
  tab: 'records',
  summary: null,
  records: { items: [], page: 1, limit: 50, total: 0, pages: 1 },
  catalog: { items: [], page: 1, limit: 50, total: 0, pages: 1 },
  missing: { items: [], page: 1, limit: 50, total: 0, pages: 1 },
  selectedMissing: new Map(), // id_sertifikasi -> suggestion obj
};

let recSeq = 0;
let catSeq = 0;
let missSeq = 0;

function formatNum(n) {
  return Number(n || 0).toLocaleString('id-ID');
}

export function buildEllipseQueryParams(extra = {}) {
  const p = new URLSearchParams();
  Object.entries(extra).forEach(([k, v]) => {
    if (v === undefined || v === null || v === '' || v === false) return;
    p.set(k, String(v));
  });
  return p;
}

export function buildRecordFilterParams(page = elState.records.page, limit = elState.records.limit) {
  return buildEllipseQueryParams({
    q: (byId('ellipseRecSearch')?.value || '').trim(),
    resource_code: (byId('ellipseRecCodeFilter')?.value || '').trim().toUpperCase(),
    bidang_kode: byId('ellipseRecBidangFilter')?.value || '',
    institute_code: byId('ellipseRecInstFilter')?.value || '',
    nid_type: byId('ellipseRecNidTypeFilter')?.value || 'all',
    status: byId('ellipseRecStatusFilter')?.value || 'all',
    unit_kerja: byId('ellipseRecUnitFilter')?.value || '',
    tahun: byId('ellipseRecYearFilter')?.value || '',
    include_riwayat: byId('ellipseRecIncludeRiwayat')?.checked ? 'true' : '',
    page,
    limit,
  });
}

function renderPager(containerId, stateObj, actionName) {
  const el = byId(containerId);
  if (!el) return;
  const { page, pages, total, limit } = stateObj;
  if (!total || pages <= 1) {
    el.innerHTML = total ? `<div class="pager" style="display:flex;align-items:center;justify-content:space-between;padding:10px 16px;"><div class="pager-info muted">Menampilkan <b>${formatNum(total)}</b> data (maks. ${limit}/hal)</div></div>` : '';
    return;
  }
  el.innerHTML = `<div class="pager" style="display:flex;align-items:center;justify-content:space-between;padding:12px 16px;flex-wrap:wrap;gap:8px;">
    <div class="pager-info muted">Halaman <b>${page}</b> dari <b>${pages}</b> (Total <b>${formatNum(total)}</b> data)</div>
    <div class="pager-btns" style="display:flex;gap:6px;">
      <button type="button" class="btn btn-outline btn-sm" data-action="${actionName}" data-page="1" ${page <= 1 ? 'disabled' : ''}>« Awal</button>
      <button type="button" class="btn btn-outline btn-sm" data-action="${actionName}" data-page="${page - 1}" ${page <= 1 ? 'disabled' : ''}>← Sebelumnya</button>
      <button type="button" class="btn btn-outline btn-sm" data-action="${actionName}" data-page="${page + 1}" ${page >= pages ? 'disabled' : ''}>Berikutnya →</button>
      <button type="button" class="btn btn-outline btn-sm" data-action="${actionName}" data-page="${pages}" ${page >= pages ? 'disabled' : ''}>Akhir »</button>
    </div>
  </div>`;
}

function renderKpi() {
  const el = byId('ellipseKpiGrid');
  if (!el || !elState.summary?.kpi) return;
  const k = elState.summary.kpi;
  el.innerHTML = [
    ['aktif', '<span class="dot-indicator aktif"></span> Ber-Kode Ellipse', `${formatNum(k.total_with_code)} (${k.coverage_pct ?? 0}%)`, ''],
    ['', 'Kode Unik Terpakai', `${formatNum(k.distinct_codes_used)} / ${formatNum(k.total_master_codes)}`, ''],
    ['', 'Organik (2 Huruf) / Lainnya', `${formatNum(k.organic_2letter_count)} / ${formatNum(k.non_organic_count)}`, k.invalid_nid_count > 0 ? `+${formatNum(k.invalid_nid_count)} tanpa NID valid` : ''],
    ['', 'D002 (ESDM) / D001 (K3)', `${formatNum(k.d002_count)} / ${formatNum(k.d001_count)}`, ''],
    [k.total_missing_code ? 'warn' : '', 'Belum Ada Kode', formatNum(k.total_missing_code), ''],
  ].map(([cls, label, val, note]) => `<div class="kpi ${cls}"${note ? ` title="${esc(note)}"` : ''}><div class="label">${label}</div><div class="num" style="font-size:20px;">${val}</div>${note ? `<small class="muted-block ellipse-nid-warn">${esc(note)}</small>` : ''}</div>`).join('');

  const missBadge = byId('ellipseMissingTabBadge');
  if (missBadge) missBadge.textContent = formatNum(k.total_missing_code);
  const catBadge = byId('ellipseCatalogTabBadge');
  if (catBadge) catBadge.textContent = formatNum(k.total_master_codes);
}

function hydrateFilterDropdowns() {
  const opt = elState.summary?.filter_options || {};
  const fillSelect = (id, allLabel, items, getVal, getLabel) => {
    const sel = byId(id);
    if (!sel) return;
    const prev = sel.value;
    sel.innerHTML = `<option value="">${allLabel}</option>${items.map((it) => `<option value="${esc(getVal(it))}">${esc(getLabel(it))}</option>`).join('')}`;
    if (items.some((it) => String(getVal(it)) === prev)) sel.value = prev;
  };
  const bidang = opt.bidang || [];
  const units = opt.units || [];
  const years = opt.years || [];
  const usedCodes = opt.used_codes || opt.top_codes || [];

  fillSelect('ellipseRecBidangFilter', 'Semua Bidang (A–Q)', bidang, (b) => b.kode, (b) => `${b.kode} · ${b.nama} (${formatNum(b.used_records)})`);
  fillSelect('ellipseCatBidangFilter', 'Semua Bidang (A–Q)', bidang, (b) => b.kode, (b) => `${b.kode} · ${b.nama} (${formatNum(b.catalog_count)})`);
  fillSelect('ellipseRecCodeSelect', 'Semua Resource Code', usedCodes, (c) => c.resource_code, (c) => {
    const desc = (c.judul_kompetensi || '').trim();
    const shortDesc = desc.length > 34 ? `${desc.slice(0, 34)}…` : desc;
    return shortDesc && shortDesc !== c.resource_code
      ? `${c.resource_code} · ${shortDesc} (${formatNum(c.count)})`
      : `${c.resource_code} (${formatNum(c.count)})`;
  });
  fillSelect('ellipseRecUnitFilter', 'Semua Unit Kerja', units, (u) => u, (u) => u);
  fillSelect('ellipseMissUnitFilter', 'Semua Unit Kerja', units, (u) => u, (u) => u);
  fillSelect('ellipseRecYearFilter', 'Semua Tahun', years, (y) => y, (y) => y);
  fillSelect('ellipseMissYearFilter', 'Semua Tahun', years, (y) => y, (y) => y);
  syncEllipseCodeSelectFromInput();
  updateEllipseFilterStatus();
}

function syncEllipseCodeSelectFromInput() {
  const sel = byId('ellipseRecCodeSelect');
  const inp = byId('ellipseRecCodeFilter');
  if (!sel || !inp) return;
  const raw = (inp.value || '').trim().toUpperCase();
  if (!raw) {
    sel.value = '';
    return;
  }
  const hasMatch = [...sel.options].some((opt) => opt.value === raw);
  sel.value = hasMatch ? raw : '';
}

export function getActiveEllipseFilterLabels() {
  const labels = [];
  const q = (byId('ellipseRecSearch')?.value || '').trim();
  const code = (byId('ellipseRecCodeFilter')?.value || '').trim().toUpperCase();
  const bidang = byId('ellipseRecBidangFilter')?.value || '';
  const inst = byId('ellipseRecInstFilter')?.value || '';
  const nidType = byId('ellipseRecNidTypeFilter')?.value || 'all';
  const statusVal = byId('ellipseRecStatusFilter')?.value || 'all';
  const unit = byId('ellipseRecUnitFilter')?.value || '';
  const year = byId('ellipseRecYearFilter')?.value || '';
  const riw = Boolean(byId('ellipseRecIncludeRiwayat')?.checked);

  if (q) labels.push(`Cari: "${q}"`);
  if (code) labels.push(`Kode: ${code}`);
  if (bidang) labels.push(`Bidang ${bidang}`);
  if (inst) labels.push(`Institute ${inst}`);
  if (nidType && nidType !== 'all') {
    const nidMap = {
      organic: 'NID Organik (2 Huruf)',
      non_organic: 'NID Bukan 2 Huruf',
      invalid: 'Tanpa NID Valid',
    };
    labels.push(nidMap[nidType] || nidType);
  }
  if (statusVal && statusVal !== 'all') labels.push(`Status: ${statusVal}`);
  if (unit) labels.push(`Unit: ${unit}`);
  if (year) labels.push(`Tahun: ${year}`);
  if (riw) labels.push('+ Riwayat');
  return labels;
}

function updateEllipseFilterStatus() {
  const sumEl = byId('ellipseRecFilterSummary');
  const btn = byId('btnExportEllipseFiltered');
  const labels = getActiveEllipseFilterLabels();
  const total = Number(elState.records.total || 0);
  const codeVal = (byId('ellipseRecCodeFilter')?.value || '').trim();
  const bidangVal = byId('ellipseRecBidangFilter')?.value || '';
  const instVal = byId('ellipseRecInstFilter')?.value || '';
  const hasCodeSpecific = Boolean(codeVal || bidangVal || instVal);
  const incMissing = byId('ellipseExportIncludeMissing')?.checked !== false;

  if (btn) {
    btn.textContent = labels.length
      ? `Ekspor Sesuai Filter (${formatNum(total)})`
      : `Ekspor Sesuai Filter (Semua: ${formatNum(total)})`;
  }
  if (!sumEl) return;

  if (!labels.length) {
    sumEl.innerHTML = `Filter saat ini: <b>Semua data ber-kode (${formatNum(total)} baris)</b> · Tombol <b>Ekspor Sesuai Filter</b> akan mengunduh semuanya.`;
  } else {
    const missNote = incMissing && hasCodeSpecific
      ? ' · <span class="muted">Sheet Belum Ber-Kode dilewati karena filter kode/bidang/institute aktif.</span>'
      : '';
    sumEl.innerHTML = `Filter aktif: ${labels.map((l) => `<span class="ellipse-filter-chip">${esc(l)}</span>`).join(' ')} · <b>${formatNum(total)} baris</b> siap diekspor.${missNote}`;
  }
}

export async function loadEllipseSummary() {
  if (!canManage()) return;
  try {
    const res = await api.get('/api/kode-ellipse/summary');
    elState.summary = res;
    renderKpi();
    hydrateFilterDropdowns();
  } catch (e) {
    toast.err(e.message || 'Gagal memuat ringkasan Kode Ellipse.', 'Kode Ellipse');
  }
}

export function mapEllipsePdfItem(r) {
  const isRiwayat = r.source_table === 'riwayat';
  const rawId = Number(r.id_sertifikasi);
  return {
    id: isRiwayat ? `RIW_${rawId}` : `SRT_${rawId}`,
    id_sertifikasi: isRiwayat ? null : rawId,
    id_riwayat: isRiwayat ? rawId : null,
    id_pegawai: r.id_pegawai,
    nid: r.nid || '',
    nama: r.nama_lengkap || '',
    unit: r.unit_kerja || '',
    judul: r.judul_sertifikasi || r.ellipse_desc || '',
    provider: r.lembaga_penerbit || '-',
    tahun: r.tahun_sertifikasi || '',
    is_history: isRiwayat,
    has_pdf: Boolean(r.has_pdf),
    file_pdf_path: r.has_pdf
      ? (isRiwayat ? `/api/riwayat/${rawId}/download-pdf` : `/api/sertifikasi/${rawId}/download-pdf`)
      : '',
    file_name: buildFileName(r.nid, r.nama_lengkap, r.judul_sertifikasi || r.ellipse_desc || 'sertifikat'),
  };
}

function renderRecordsTable() {
  const tbl = byId('ellipseRecordsTable');
  if (!tbl) return;
  const items = elState.records.items || [];
  state._ellipseCache = items.map(mapEllipsePdfItem);
  if (!items.length) {
    tbl.innerHTML = `<tbody>${emptyRow(14, 'Tidak ada data Kode Ellipse yang cocok dengan filter.')}</tbody>`;
    renderPager('ellipseRecordsPager', elState.records, 'gotoEllipseRecPage');
    return;
  }

  tbl.innerHTML = `<thead><tr>
    <th>NID</th>
    <th>CLASS</th>
    <th>RESOURCE CODE</th>
    <th>LVL</th>
    <th>EFFECTIVE</th>
    <th>GAINED</th>
    <th>EXP DATE</th>
    <th>REQ</th>
    <th>INSTITUTE</th>
    <th>PRI</th>
    <th>Pegawai &amp; Unit</th>
    <th>Keterangan Kode Ellipse</th>
    <th>Status</th>
    <th style="text-align:center;">PDF</th>
  </tr></thead><tbody>${items.map((r) => {
    const instCls = r.institute_code === 'D001' ? 'is-d001' : 'is-d002';
    const isRiwayat = r.source_table === 'riwayat';
    const kind = isRiwayat ? 'riwayat' : 'sertifikasi';
    const itemId = isRiwayat ? `RIW_${r.id_sertifikasi}` : `SRT_${r.id_sertifikasi}`;
    return `<tr>
      <td class="nowrap mono">
        <div><b>${esc(r.nid)}</b></div>
        ${r.is_valid_mso_nid === false
          ? `<small class="muted-block ellipse-nid-warn">Tanpa NID Valid${r.source_table === 'riwayat' ? ' · Riwayat' : ''}</small>`
          : `<small class="muted-block">${r.is_organic_nid ? 'Organik 2H' : 'Non-2H'}${r.source_table === 'riwayat' ? ' · Riwayat' : ''}</small>`}
      </td>
      <td class="mono" style="text-align:center;">${esc(r.resource_class || 'C')}</td>
      <td class="nowrap">
        <button type="button" class="ellipse-code-pill" data-action="filterEllipseByCode" data-code="${esc(r.resource_code)}" title="Filter hanya kode ${esc(r.resource_code)}">${esc(r.resource_code)}</button>
      </td>
      <td class="mono" style="text-align:center;">${r.competency_level ?? '-'}</td>
      <td class="mono nowrap">${r.effective_date ?? '-'}</td>
      <td class="mono nowrap">${r.gained_date ?? '-'}</td>
      <td class="mono nowrap">${r.is_permanent ? 'Tetap' : (r.exp_date ?? '-')}</td>
      <td class="mono" style="text-align:center;">${r.req_type ?? '-'}</td>
      <td style="text-align:center;"><span class="badge-inst ${instCls}">${esc(r.institute_code)}</span></td>
      <td class="mono" style="text-align:center;">${esc(r.primary || 'N')}</td>
      <td style="min-width:190px;">
        <div><b>${esc(r.nama_lengkap)}</b></div>
        <small class="muted-block">${esc(r.unit_kerja || '-')}</small>
      </td>
      <td style="min-width:220px;">
        <div><b>${esc(r.ellipse_desc || r.judul_sertifikasi || '-')}</b></div>
        <small class="muted-block">${r.bidang_kode ? `Bidang ${esc(r.bidang_kode)} · ` : ''}${esc(r.judul_sertifikasi || '-')}</small>
      </td>
      <td>${statusPill(r.status_masa_berlaku)}</td>
      <td style="text-align:center;">
        <button type="button" class="icon-btn pdf ${r.has_pdf ? '' : 'no-pdf'}" title="${r.has_pdf ? 'Pratinjau PDF' : 'Belum ada scan PDF'}" aria-label="Pratinjau PDF" data-action="previewPdf" data-id="${esc(itemId)}" data-kind="${kind}">${ICON.pdf}</button>
      </td>
    </tr>`;
  }).join('')}</tbody>`;
  renderPager('ellipseRecordsPager', elState.records, 'gotoEllipseRecPage');
}

export async function loadEllipseRecords(page = elState.records.page) {
  if (!canManage()) return;
  const tbl = byId('ellipseRecordsTable');
  const seq = ++recSeq;
  elState.records.page = Math.max(1, Number(page) || 1);
  if (tbl) tbl.innerHTML = `<tbody>${emptyRow(14, 'Memuat data Kode Ellipse...')}</tbody>`;
  try {
    const qs = buildRecordFilterParams(elState.records.page, elState.records.limit);
    const res = await api.get(`/api/kode-ellipse/records?${qs.toString()}`);
    if (seq !== recSeq) return;
    elState.records = {
      items: res.data || [],
      page: res.page || 1,
      limit: res.limit || 50,
      total: res.total || 0,
      pages: res.pages || 1,
    };
    renderRecordsTable();
    updateEllipseFilterStatus();
  } catch (e) {
    if (seq !== recSeq) return;
    if (tbl) tbl.innerHTML = `<tbody>${emptyRow(14, e.message || 'Gagal memuat data.')}</tbody>`;
  }
}

function renderCatalogTable() {
  const tbl = byId('ellipseCatalogTable');
  if (!tbl) return;
  const items = elState.catalog.items || [];
  if (!items.length) {
    tbl.innerHTML = `<tbody>${emptyRow(8, 'Tidak ada kode Ellipse di kamus yang cocok dengan filter.')}</tbody>`;
    renderPager('ellipseCatalogPager', elState.catalog, 'gotoEllipseCatPage');
    return;
  }

  tbl.innerHTML = `<thead><tr>
    <th style="width:100px;">Kode</th>
    <th style="width:180px;">Bidang</th>
    <th>Keterangan / Judul Kompetensi</th>
    <th style="width:70px;text-align:center;">Level</th>
    <th>Jabatan Referensi</th>
    <th style="width:90px;text-align:center;">Institute</th>
    <th style="width:140px;text-align:center;">Dipakai di DB</th>
    <th style="width:80px;text-align:center;">Aksi</th>
  </tr></thead><tbody>${items.map((c) => {
    const instCls = c.institute_code === 'D001' ? 'is-d001' : 'is-d002';
    return `<tr>
      <td class="nowrap"><span class="ellipse-code-pill is-static">${esc(c.resource_code)}</span></td>
      <td>
        <div><b>${esc(c.bidang_kode)}</b> · ${esc(c.bidang_nama)}</div>
        ${c.kode_mso010 ? `<small class="muted-block mono">MSO010: ${esc(c.kode_mso010)}</small>` : ''}
      </td>
      <td><b>${esc(c.judul_kompetensi)}</b></td>
      <td style="text-align:center;" class="mono">${c.level_referensi ?? '-'}</td>
      <td>
        <div>${esc(c.jabatan || '-')}</div>
        ${c.kemungkinan_jabatan ? `<small class="muted-block">${esc(c.kemungkinan_jabatan)}</small>` : ''}
      </td>
      <td style="text-align:center;"><span class="badge-inst ${instCls}">${esc(c.institute_code)}</span></td>
      <td style="text-align:center;">
        ${c.sertifikat_count > 0
          ? `<button type="button" class="ellipse-count-btn" data-action="jumpEllipseCodeToRecords" data-code="${esc(c.resource_code)}" title="Lihat ${c.sertifikat_count} sertifikat (${c.pegawai_count} pegawai)">${formatNum(c.sertifikat_count)}</button><small class="muted-block">${formatNum(c.pegawai_count)} pegawai</small>`
          : '<span class="muted">0</span>'}
      </td>
      <td style="text-align:center;">
        <button type="button" class="icon-btn" title="Edit entri kamus" aria-label="Edit ${esc(c.resource_code)}" data-action="openEllipseCatalogModal" data-code="${esc(c.resource_code)}">${ICON.edit}</button>
      </td>
    </tr>`;
  }).join('')}</tbody>`;
  renderPager('ellipseCatalogPager', elState.catalog, 'gotoEllipseCatPage');
}

export async function loadEllipseCatalog(page = elState.catalog.page) {
  if (!canManage()) return;
  const tbl = byId('ellipseCatalogTable');
  const seq = ++catSeq;
  elState.catalog.page = Math.max(1, Number(page) || 1);
  if (tbl) tbl.innerHTML = `<tbody>${emptyRow(8, 'Memuat kamus 1.133 Kode Ellipse...')}</tbody>`;
  try {
    const qs = buildEllipseQueryParams({
      q: (byId('ellipseCatSearch')?.value || '').trim(),
      bidang_kode: byId('ellipseCatBidangFilter')?.value || '',
      institute_code: byId('ellipseCatInstFilter')?.value || '',
      usage: byId('ellipseCatUsageFilter')?.value || 'all',
      sort: byId('ellipseCatSort')?.value || 'usage_desc',
      page: elState.catalog.page,
      limit: elState.catalog.limit,
    });
    const res = await api.get(`/api/kode-ellipse/catalog?${qs.toString()}`);
    if (seq !== catSeq) return;
    elState.catalog = {
      items: res.data || [],
      page: res.page || 1,
      limit: res.limit || 50,
      total: res.total || 0,
      pages: res.pages || 1,
    };
    renderCatalogTable();
  } catch (e) {
    if (seq !== catSeq) return;
    if (tbl) tbl.innerHTML = `<tbody>${emptyRow(8, e.message || 'Gagal memuat kamus.')}</tbody>`;
  }
}

function syncMissingBulkBar() {
  const bar = byId('ellipseMissingBulkBar');
  const cnt = byId('ellipseMissingBulkCount');
  const n = elState.selectedMissing.size;
  if (cnt) cnt.textContent = `${n} dipilih`;
  if (bar) bar.hidden = n === 0;
}

function renderMissingTable() {
  const tbl = byId('ellipseMissingTable');
  if (!tbl) return;
  const items = elState.missing.items || [];
  if (!items.length) {
    tbl.innerHTML = `<tbody>${emptyRow(7, 'Semua sertifikat yang cocok sudah memiliki Kode Ellipse!')}</tbody>`;
    syncMissingBulkBar();
    renderPager('ellipseMissingPager', elState.missing, 'gotoEllipseMissPage');
    return;
  }
  const allChecked = items.length > 0 && items.every((it) => elState.selectedMissing.has(Number(it.id_sertifikasi)));
  tbl.innerHTML = `<thead><tr>
    <th class="sel-col"><input type="checkbox" aria-label="Pilih semua di halaman ini" data-change="toggleSelectAllEllipseMissing" ${allChecked ? 'checked' : ''}></th>
    <th>Pegawai &amp; Unit</th>
    <th>Judul Sertifikat &amp; No.</th>
    <th style="width:90px;">Level</th>
    <th>Status</th>
    <th style="min-width:240px;">Saran Kode Otomatis</th>
    <th style="width:170px;text-align:center;">Aksi</th>
  </tr></thead><tbody>${items.map((it) => {
    const cid = Number(it.id_sertifikasi);
    const sug = it.suggestion;
    const isChecked = elState.selectedMissing.has(cid);
    return `<tr>
      <td class="sel-col"><input type="checkbox" aria-label="Pilih ${esc(it.judul_sertifikasi)}" data-change="toggleSelectEllipseMissing" data-id="${cid}" ${isChecked ? 'checked' : ''}></td>
      <td>
        <div><b>${esc(it.nama_lengkap)}</b></div>
        <small class="muted-block mono">${esc(it.nid)}${it.unit_kerja ? ` · ${esc(it.unit_kerja)}` : ''}</small>
      </td>
      <td>
        <div><b>${esc(it.judul_sertifikasi)}</b></div>
        <small class="muted-block">${esc(it.nomor_sertifikat || '-')} · Thn ${esc(it.tahun_sertifikasi || '-')}</small>
      </td>
      <td class="nowrap">${it.level_skp ? `<span class="badge-lvl">${esc(it.level_skp)}</span>` : '<span class="muted">-</span>'}</td>
      <td>${statusPill(it.status_masa_berlaku)}</td>
      <td>${sug
        ? `<div class="ellipse-sug-box">
            <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
              <span class="ellipse-code-pill is-static">${esc(sug.suggested_code)}</span>
              <span class="badge-inst ${sug.suggested_institute === 'D001' ? 'is-d001' : 'is-d002'}">${esc(sug.suggested_institute)}</span>
              <span class="ellipse-sug-meta">Skor ${Math.round((sug.suggestion_score || 0) * 100)}%</span>
            </div>
            <small class="muted-block">${esc(sug.suggested_desc)}</small>
          </div>`
        : '<span class="muted">Belum ada saran otomatis</span>'}</td>
      <td class="nowrap" style="text-align:center;">
        <div style="display:inline-flex;gap:6px;align-items:center;">
          ${sug ? `<button type="button" class="btn btn-primary btn-sm" data-action="applyEllipseSuggestion" data-id="${cid}" data-code="${esc(sug.suggested_code)}" data-inst="${esc(sug.suggested_institute)}">Terapkan</button>` : ''}
          <button type="button" class="btn btn-outline btn-sm" data-action="openAssignEllipseModal" data-id="${cid}" data-judul="${esc(it.judul_sertifikasi)}">Pilih</button>
        </div>
      </td>
    </tr>`;
  }).join('')}</tbody>`;
  syncMissingBulkBar();
  renderPager('ellipseMissingPager', elState.missing, 'gotoEllipseMissPage');
}

export async function loadEllipseMissing(page = elState.missing.page) {
  if (!canManage()) return;
  const tbl = byId('ellipseMissingTable');
  const seq = ++missSeq;
  elState.missing.page = Math.max(1, Number(page) || 1);
  if (tbl) tbl.innerHTML = `<tbody>${emptyRow(7, 'Memuat sertifikat tanpa Kode Ellipse...')}</tbody>`;
  try {
    const qs = buildEllipseQueryParams({
      q: (byId('ellipseMissSearch')?.value || '').trim(),
      unit_kerja: byId('ellipseMissUnitFilter')?.value || '',
      tahun: byId('ellipseMissYearFilter')?.value || '',
      status: byId('ellipseMissStatusFilter')?.value || 'all',
      has_level_only: byId('ellipseMissLevelOnly')?.checked ? 'true' : '',
      page: elState.missing.page,
      limit: elState.missing.limit,
    });
    const res = await api.get(`/api/kode-ellipse/missing?${qs.toString()}`);
    if (seq !== missSeq) return;
    elState.missing = {
      items: res.data || [],
      page: res.page || 1,
      limit: res.limit || 50,
      total: res.total || 0,
      pages: res.pages || 1,
    };
    renderMissingTable();
  } catch (e) {
    if (seq !== missSeq) return;
    if (tbl) tbl.innerHTML = `<tbody>${emptyRow(7, e.message || 'Gagal memuat data.')}</tbody>`;
  }
}

export function setEllipseTab(tabName) {
  const next = ELLIPSE_TABS.includes(tabName) ? tabName : 'records';
  elState.tab = next;
  ELLIPSE_TABS.forEach((t) => {
    const panel = byId(`ellipse-panel-${t}`);
    const btn = byId(`ellipse-tab-${t}`);
    if (panel) panel.hidden = t !== next;
    if (btn) btn.classList.toggle('active', t === next);
  });
  if (next === 'records') loadEllipseRecords(elState.records.page);
  else if (next === 'catalog') loadEllipseCatalog(elState.catalog.page);
  else if (next === 'missing') loadEllipseMissing(elState.missing.page);
}

async function _downloadForNpsExcel(btn, qs, labelToast) {
  await withBusy(btn, 'Menyiapkan Excel...', async () => {
    try {
      const resp = await fetch(apiUrl(`/api/kode-ellipse/export-for-nps?${qs.toString()}`), {
        credentials: 'same-origin',
      });
      if (!resp.ok) {
        let msg = `Gagal mengekspor Excel (HTTP ${resp.status})`;
        try {
          const j = await resp.json();
          msg = j.detail || j.message || msg;
        } catch { /* abaikan */ }
        throw new Error(msg);
      }
      const blob = await resp.blob();
      const fname = filenameFromDisposition(resp.headers.get('Content-Disposition')) || 'For_NPS_0726.xlsx';
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = fname;
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 5000);
      toast.ok(`Berkas ${fname} berhasil diunduh.`, labelToast);
    } catch (e) {
      toast.err(e.message || 'Gagal mengekspor Excel For NPS.', 'Ekspor Gagal');
    }
  });
}

async function exportForNpsAllExcel(btn) {
  const sheetMode = byId('ellipseExportMode')?.value || 'by_institute';
  const includeMissing = byId('ellipseExportIncludeMissing')?.checked !== false;
  const qs = buildEllipseQueryParams({
    sheet_mode: sheetMode,
    include_missing: includeMissing ? 'true' : 'false',
  });
  await _downloadForNpsExcel(btn, qs, 'Ekspor Keseluruhan');
}

async function exportForNpsFilteredExcel(btn) {
  const sheetMode = byId('ellipseExportMode')?.value || 'by_institute';
  const includeMissing = byId('ellipseExportIncludeMissing')?.checked !== false;
  const qs = buildRecordFilterParams(1, 50);
  qs.delete('page');
  qs.delete('limit');
  qs.set('sheet_mode', sheetMode);
  qs.set('include_missing', includeMissing ? 'true' : 'false');
  const hasFilter = getActiveEllipseFilterLabels().length > 0;
  await _downloadForNpsExcel(btn, qs, hasFilter ? 'Ekspor Sesuai Filter' : 'Ekspor Semua Data');
}

const exportForNpsExcel = exportForNpsFilteredExcel;

function openEllipseCatalogModal(el) {
  const code = (el?.dataset?.code || '').trim().toUpperCase();
  const existing = code ? (elState.catalog.items || []).find((c) => c.resource_code === code) : null;
  const isEdit = Boolean(existing);
  const bidangOpts = (elState.summary?.filter_options?.bidang || []).map(
    (b) => `<option value="${esc(b.kode)}" ${existing?.bidang_kode === b.kode ? 'selected' : ''}>${esc(b.kode)} · ${esc(b.nama)}</option>`,
  ).join('');
  openModal(`
    <h3>${isEdit ? `Edit Kode Ellipse (${esc(code)})` : 'Tambah Kode Ellipse ke Kamus'}</h3>
    <div class="form-grid two">
      <label class="field"><span>Resource Code <b class="req">*</b></span><input id="fEllCode" value="${esc(existing?.resource_code || '')}" ${isEdit ? 'readonly' : ''} placeholder="mis. PK21, K002, AP02" autocomplete="off"></label>
      <label class="field"><span>Institute Code <b class="req">*</b></span>
        <select id="fEllInst">
          <option value="D002" ${(existing?.institute_code || 'D002') === 'D002' ? 'selected' : ''}>D002 — Kementerian ESDM / DJK</option>
          <option value="D001" ${existing?.institute_code === 'D001' ? 'selected' : ''}>D001 — Kemnaker / K3 / BNSP / SMK2</option>
        </select>
      </label>
      <label class="field"><span>Bidang Kerja <b class="req">*</b></span><select id="fEllBidang">${bidangOpts || '<option value="A">A · Operasi</option><option value="B">B · Pemeliharaan</option><option value="E">E · LK3</option><option value="P">P · SMK2</option>'}</select></label>
      <label class="field"><span>Level Referensi (1–9)</span><input id="fEllLevel" type="number" min="1" max="9" value="${esc(existing?.level_referensi ?? '')}" placeholder="Opsional"></label>
      <label class="field full"><span>Judul / Keterangan Kompetensi <b class="req">*</b></span><input id="fEllJudul" value="${esc(existing?.judul_kompetensi || '')}" placeholder="mis. Penanggung jawab SMK2"></label>
      <label class="field"><span>Jabatan Referensi</span><input id="fEllJabatan" value="${esc(existing?.jabatan || '')}" placeholder="Opsional"></label>
      <label class="field"><span>Kode MSO010</span><input id="fEllMso" value="${esc(existing?.kode_mso010 || '')}" placeholder="Opsional, mis. H14A"></label>
      <label class="field full"><span>Kemungkinan Jabatan</span><input id="fEllKem" value="${esc(existing?.kemungkinan_jabatan || '')}" placeholder="Opsional"></label>
    </div>
    <div class="modal-actions">
      <button type="button" class="btn btn-outline" data-action="closeModal">Batal</button>
      <button type="button" class="btn btn-primary" data-action="saveEllipseCatalog" data-edit-code="${esc(isEdit ? code : '')}">Simpan</button>
    </div>
  `, { label: 'Kamus Kode Ellipse' });
}

async function saveEllipseCatalog(btn) {
  const editCode = btn.dataset.editCode || '';
  const payload = {
    resource_code: (byId('fEllCode')?.value || '').trim().toUpperCase(),
    institute_code: byId('fEllInst')?.value || 'D002',
    bidang_kode: byId('fEllBidang')?.value || 'A',
    level_referensi: byId('fEllLevel')?.value ? Number(byId('fEllLevel').value) : null,
    judul_kompetensi: (byId('fEllJudul')?.value || '').trim(),
    jabatan: (byId('fEllJabatan')?.value || '').trim(),
    kode_mso010: (byId('fEllMso')?.value || '').trim(),
    kemungkinan_jabatan: (byId('fEllKem')?.value || '').trim(),
  };
  if (!payload.resource_code || !payload.judul_kompetensi) {
    return toast.warn('Resource Code dan Judul Kompetensi wajib diisi.');
  }
  await withBusy(btn, 'Menyimpan...', async () => {
    try {
      if (editCode) {
        await api.put(`/api/kode-ellipse/catalog/${encodeURIComponent(editCode)}`, payload);
      } else {
        await api.post('/api/kode-ellipse/catalog', payload);
      }
      closeModal();
      toast.ok(`Kode Ellipse ${payload.resource_code} tersimpan.`);
      await Promise.all([loadEllipseSummary(), loadEllipseCatalog(elState.catalog.page)]);
    } catch (e) {
      toast.err(e.message || 'Gagal menyimpan kode Ellipse.');
    }
  });
}

function openImportKomparasiModal() {
  openModal(`
    <h3>Impor / Perbarui Kamus Kode Ellipse (.xlsx)</h3>
    <p class="note">Unggah file <b>Komparasi Kode Baru Sertifikasi NPS 0726.xlsx</b> (wajib memiliki sheet <code>Kode Baru</code>). Kode baru akan ditambahkan dan keterangan kode lama yang berubah akan diperbarui.</p>
    <div class="form-grid">
      <label class="field"><span>File Excel (.xlsx) <b class="req">*</b></span><input type="file" id="fEllKomparasiFile" accept=".xlsx"></label>
    </div>
    <div class="modal-actions">
      <button type="button" class="btn btn-outline" data-action="closeModal">Batal</button>
      <button type="button" class="btn btn-primary" data-action="submitImportKomparasi">Impor Kamus</button>
    </div>
  `, { label: 'Impor Komparasi Kode Ellipse' });
}

async function submitImportKomparasi(btn) {
  const file = byId('fEllKomparasiFile')?.files?.[0];
  if (!file) return toast.warn('Pilih berkas Excel (.xlsx) terlebih dahulu.');
  const fd = new FormData();
  fd.append('file', file);
  await withBusy(btn, 'Mengimpor...', async () => {
    try {
      const res = await api.postForm('/api/kode-ellipse/catalog/import', fd);
      closeModal();
      toast.ok(res.message || 'Kamus Kode Ellipse diperbarui.');
      await Promise.all([loadEllipseSummary(), loadEllipseCatalog(1)]);
    } catch (e) {
      toast.err(e.message || 'Gagal mengimpor file Komparasi.');
    }
  });
}

async function runAssignBatch(assignments, btn = null) {
  const run = async () => {
    const res = await api.post('/api/kode-ellipse/assign', { assignments });
    toast.ok(res.message || 'Kode Ellipse ditetapkan.');
    elState.selectedMissing.clear();
    await Promise.all([loadEllipseSummary(), loadEllipseMissing(elState.missing.page)]);
  };
  if (btn) {
    await withBusy(btn, 'Menyimpan...', async () => {
      try { await run(); } catch (e) { toast.err(e.message || 'Gagal menetapkan kode.'); }
    });
  } else {
    try { await run(); } catch (e) { toast.err(e.message || 'Gagal menetapkan kode.'); }
  }
}

function openAssignEllipseModal(el) {
  const idsRaw = el?.dataset?.ids || '';
  const singleId = Number(el?.dataset?.id || 0);
  const judul = el?.dataset?.judul || '';
  const isBulk = Boolean(idsRaw);
  const targetIds = isBulk ? idsRaw.split(',').map(Number).filter(Boolean) : [singleId];
  openModal(`
    <h3>${isBulk ? `Tetapkan Kode Ellipse Massal (${targetIds.length} Sertifikat)` : 'Tetapkan Kode Ellipse'}</h3>
    ${!isBulk && judul ? `<p class="note">Sertifikat: <b>${esc(judul)}</b></p>` : ''}
    <div class="form-grid two">
      <label class="field"><span>Resource Code <b class="req">*</b></span><input id="fAssignCode" placeholder="mis. E028, E009, PK21, K002" autocomplete="off"></label>
      <label class="field"><span>Institute Code</span>
        <select id="fAssignInst">
          <option value="">Otomatis dari Kamus</option>
          <option value="D002">D002 — ESDM / DJK</option>
          <option value="D001">D001 — Kemnaker / K3 / BNSP / SMK2</option>
        </select>
      </label>
    </div>
    <div class="modal-actions">
      <button type="button" class="btn btn-outline" data-action="closeModal">Batal</button>
      <button type="button" class="btn btn-primary" data-action="submitAssignEllipse" data-ids="${esc(targetIds.join(','))}">Terapkan Kode</button>
    </div>
  `, { label: 'Assign Kode Ellipse' });
}

async function submitAssignEllipse(btn) {
  const ids = (btn.dataset.ids || '').split(',').map(Number).filter(Boolean);
  const rc = (byId('fAssignCode')?.value || '').trim().toUpperCase();
  const ic = byId('fAssignInst')?.value || undefined;
  if (!rc) return toast.warn('Resource Code wajib diisi.');
  if (!ids.length) return;
  closeModal();
  await runAssignBatch(ids.map((id) => ({ id_sertifikasi: id, resource_code: rc, institute_code: ic })), btn);
}

function resetEllipseRecFilters() {
  ['ellipseRecSearch', 'ellipseRecCodeSelect', 'ellipseRecCodeFilter', 'ellipseRecBidangFilter', 'ellipseRecInstFilter', 'ellipseRecUnitFilter', 'ellipseRecYearFilter'].forEach((id) => {
    const el = byId(id);
    if (el) el.value = '';
  });
  const nidSel = byId('ellipseRecNidTypeFilter'); if (nidSel) nidSel.value = 'all';
  const stSel = byId('ellipseRecStatusFilter'); if (stSel) stSel.value = 'all';
  const riwChk = byId('ellipseRecIncludeRiwayat'); if (riwChk) riwChk.checked = false;
  updateEllipseFilterStatus();
  loadEllipseRecords(1);
}

function onEllipseCodeSelectChange(el) {
  const inp = byId('ellipseRecCodeFilter');
  if (inp) inp.value = (el?.value || '').toUpperCase();
  updateEllipseFilterStatus();
  loadEllipseRecords(1);
}

function onEllipseCodeInputChange() {
  syncEllipseCodeSelectFromInput();
  updateEllipseFilterStatus();
  loadEllipseRecords(1);
}

function onEllipseIncludeMissingChange() {
  updateEllipseFilterStatus();
}

function applyEllipseSuggestion(el) {
  const id = Number(el.dataset.id);
  const rc = el.dataset.code;
  const ic = el.dataset.inst;
  if (!id || !rc) return;
  runAssignBatch([{ id_sertifikasi: id, resource_code: rc, institute_code: ic }], el);
}

function openBulkAssignEllipse() {
  const ids = [...elState.selectedMissing.keys()];
  if (!ids.length) return;
  openAssignEllipseModal({ dataset: { ids: ids.join(',') } });
}

async function applySelectedEllipseSuggestions(btn) {
  const list = [];
  elState.selectedMissing.forEach((sug, id) => {
    if (sug && sug.suggested_code) {
      list.push({ id_sertifikasi: id, resource_code: sug.suggested_code, institute_code: sug.suggested_institute });
    }
  });
  if (!list.length) return toast.warn('Tidak ada baris terpilih yang memiliki saran kode otomatis.');
  await runAssignBatch(list, btn);
}

function clearEllipseMissingSelection() {
  elState.selectedMissing.clear();
  renderMissingTable();
}

function toggleSelectEllipseMissing(el) {
  const cid = Number(el.dataset.id);
  if (el.checked) {
    const row = (elState.missing.items || []).find((it) => Number(it.id_sertifikasi) === cid);
    elState.selectedMissing.set(cid, row?.suggestion || null);
  } else {
    elState.selectedMissing.delete(cid);
  }
  syncMissingBulkBar();
}

function toggleSelectAllEllipseMissing(el) {
  (elState.missing.items || []).forEach((it) => {
    const cid = Number(it.id_sertifikasi);
    if (el.checked) elState.selectedMissing.set(cid, it.suggestion || null);
    else elState.selectedMissing.delete(cid);
  });
  renderMissingTable();
}

function filterEllipseByCode(el) {
  const code = (el.dataset.code || '').toUpperCase();
  const inp = byId('ellipseRecCodeFilter');
  if (inp) inp.value = code;
  syncEllipseCodeSelectFromInput();
  updateEllipseFilterStatus();
  loadEllipseRecords(1);
}

function jumpEllipseCodeToRecords(el) {
  const code = (el.dataset.code || '').toUpperCase();
  const inp = byId('ellipseRecCodeFilter');
  if (inp) inp.value = code;
  syncEllipseCodeSelectFromInput();
  updateEllipseFilterStatus();
  setEllipseTab('records');
}

function handleSetEllipseTab(el) { setEllipseTab(el.dataset.tab); }
function handleRefreshEllipseRecords() { updateEllipseFilterStatus(); loadEllipseRecords(1); }
function handleGotoEllipseRecPage(el) { loadEllipseRecords(Number(el.dataset.page) || 1); }
function handleRefreshEllipseCatalog() { loadEllipseCatalog(1); }
function handleGotoEllipseCatPage(el) { loadEllipseCatalog(Number(el.dataset.page) || 1); }
function handleRefreshEllipseMissing() { loadEllipseMissing(1); }
function handleGotoEllipseMissPage(el) { loadEllipseMissing(Number(el.dataset.page) || 1); }

export function initKodeEllipse() {
  registerView('kodeEllipse', () => {
    if (!canManage()) return;
    loadEllipseSummary();
    setEllipseTab(elState.tab);
  });

  registerActions({
    setEllipseTab: handleSetEllipseTab,
    refreshEllipseRecords: handleRefreshEllipseRecords,
    resetEllipseRecFilters,
    filterEllipseByCode,
    jumpEllipseCodeToRecords,
    gotoEllipseRecPage: handleGotoEllipseRecPage,
    refreshEllipseCatalog: handleRefreshEllipseCatalog,
    gotoEllipseCatPage: handleGotoEllipseCatPage,
    refreshEllipseMissing: handleRefreshEllipseMissing,
    gotoEllipseMissPage: handleGotoEllipseMissPage,
    exportForNpsExcel,
    exportForNpsAllExcel,
    exportForNpsFilteredExcel,
    onEllipseCodeSelectChange,
    onEllipseCodeInputChange,
    onEllipseIncludeMissingChange,
    openEllipseCatalogModal,
    saveEllipseCatalog,
    openImportKomparasiModal,
    submitImportKomparasi,
    applyEllipseSuggestion,
    openAssignEllipseModal,
    submitAssignEllipse,
    openBulkAssignEllipse,
    applySelectedEllipseSuggestions,
    clearEllipseMissingSelection,
    toggleSelectEllipseMissing,
    toggleSelectAllEllipseMissing,
  });
}
