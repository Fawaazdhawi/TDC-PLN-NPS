/* ============================================================================
 * KATEGORI        : FRONTEND FITUR - DASHBOARD OPERASIONAL & MANAJEMEN
 * FUNGSI          : Kartu antrean Perlu Tindakan, tren KPI kepatuhan, grafik
 *                   bar/donut berfilter periode, tabel unit, dan tabel detail.
 * CARI            : [CARI: dashboard monitoring, perlu tindakan, filter tahun dashboard, dashboard manajemen]
 * TITIK UBAH UTAMA: getPeriodFilter, renderActionQueue, renderDashboard, renderManajemen, initDashboard
 * ============================================================================ */

/** Dashboard Admin/Staff ("Perlu Tindakan") & Dashboard Eksekutif Manajemen. */
import { state, emitDataChanged } from '../core/store.js';
import { api } from '../core/api.js';
import { mapSertifikasi } from '../core/data.js';
import { registerActions } from '../core/actions.js';
import { registerView, activateView } from '../core/session.js';
import { byId, esc } from '../utils/html.js';
import { fmtDate, fmtDateTime, parseTimestamp } from '../utils/date.js';
import { compareActiveFirst, isArchivedExpired } from '../utils/sort.js';
import { nidDisplayHtml } from '../utils/filename.js';
import { kpiCards, barChart, donutChart, statusPill, sisaBar, pct } from '../ui/charts.js';
import { emptyRow } from '../ui/table.js';
import { ICON } from '../ui/icons.js';
import { loadDashboardActivityFeed } from './audit.js';

const dashSummarySeq = { mainDash: 0, manajemen: 0 };
const reminderReqSeq = { val: 0 };
const detailReqSeq = { mainDetailTable: 0, manajemenDetailTable: 0 };
const unitSelection = { mainDash: new Set(), manajemen: new Set() };
const unitCatalog = { mainDash: [], manajemen: [] };

function useServerSummary() {
  return Boolean(state.pagination?.sertifikasi?.has_more && state.dashboard && state.role !== 'viewer');
}

function selectedUnits(prefix) {
  return [...(unitSelection[prefix] || [])];
}

function appendUnitParams(qs, units) {
  (units || []).forEach((u) => {
    if (u) qs.append('unit_kerja', u);
  });
}

function activeCerts(prefix = '') {
  const units = prefix ? selectedUnits(prefix) : [];
  return state.sertifikasi.filter((s) => (
    !s.is_history
    && !isArchivedExpired(s)
    && (!units.length || units.includes(s.unit || 'Tanpa Unit'))
  ));
}

function updateUnitBtnLabel(prefix) {
  const labelEl = byId(`${prefix}UnitBtnLabel`);
  if (!labelEl) return;
  const sel = selectedUnits(prefix);
  if (!sel.length) labelEl.textContent = 'Semua Unit';
  else if (sel.length === 1) labelEl.textContent = sel[0];
  else labelEl.textContent = `${sel.length} unit dipilih`;
}

function renderUnitChecklistItems(prefix) {
  const listEl = byId(`${prefix}UnitList`);
  if (!listEl) return;
  const q = (byId(`${prefix}UnitSearch`)?.value || '').trim().toLowerCase();
  const list = (unitCatalog[prefix] || []).filter((u) => !q || u.toLowerCase().includes(q));
  const sel = unitSelection[prefix] || new Set();
  if (!list.length) {
    listEl.innerHTML = '<div class="unit-ms-empty">Unit kerja tidak ditemukan.</div>';
    return;
  }
  listEl.innerHTML = list.map((u) => `<label class="unit-ms-item">
    <input type="checkbox" value="${esc(u)}" data-change="toggleUnitCheckbox" data-prefix="${esc(prefix)}" ${sel.has(u) ? 'checked' : ''}>
    <span>${esc(u)}</span>
  </label>`).join('');
}

function fillUnitControls(prefix) {
  const units = new Set();
  state.pegawai.forEach((p) => units.add(p.unit || 'Tanpa Unit'));
  state.sertifikasi.forEach((s) => { if (!s.is_history) units.add(s.unit || 'Tanpa Unit'); });
  (state.dashboard?.available_units || []).forEach((u) => { if (u) units.add(u); });
  (state.dashboard?.per_unit || []).forEach((u) => { if (u?.unit_kerja) units.add(u.unit_kerja); });
  const list = [...units].sort((a, b) => a.localeCompare(b, 'id'));
  const prevCatalog = unitCatalog[prefix] || [];
  const changed = list.length !== prevCatalog.length || list.some((u, idx) => u !== prevCatalog[idx]);
  unitCatalog[prefix] = list;
  const sel = unitSelection[prefix];
  if (sel && list.length) {
    for (const u of [...sel]) {
      if (!units.has(u)) sel.delete(u);
    }
  }
  updateUnitBtnLabel(prefix);
  const listEl = byId(`${prefix}UnitList`);
  if (changed || (listEl && !listEl.children.length)) {
    renderUnitChecklistItems(prefix);
  }
}

function closeAllUnitPanels(exceptPrefix = '') {
  ['mainDash', 'manajemen'].forEach((p) => {
    if (p === exceptPrefix) return;
    const panel = byId(`${p}UnitPanel`);
    const btn = byId(`${p}UnitBtn`);
    if (panel && !panel.hasAttribute('hidden')) panel.setAttribute('hidden', '');
    if (btn) btn.setAttribute('aria-expanded', 'false');
  });
}

function countStatus(certs) {
  const c = { AKTIF: 0, WARNING: 0, EXPIRED: 0 };
  certs.forEach((s) => {
    const key = s.status === 'ALWAYS_ACTIVE' ? 'AKTIF' : s.status;
    c[key] = (c[key] || 0) + 1;
  });
  return c;
}

function getPeriodParams(prefix) {
  const units = selectedUnits(prefix);
  const yearPrefix = prefix === 'manajemen' ? 'manajemenDash' : prefix;
  const modeSel = byId(`${yearPrefix}YearMode`);
  const mode = modeSel ? modeSel.value : 'all';

  if (mode === 'all') {
    return { mode, units, label: 'Semua Tahun', tahun: null, tahun_mulai: null, tahun_selesai: null };
  }

  if (mode === 'single') {
    const yearVal = byId(`${prefix}YearFilter`)?.value || 'all';
    if (!yearVal || yearVal === 'all') {
      return { mode: 'all', units, label: 'Semua Tahun', tahun: null, tahun_mulai: null, tahun_selesai: null };
    }
    const y = Number(yearVal);
    return { mode, units, label: `Tahun ${y}`, tahun: y, tahun_mulai: null, tahun_selesai: null };
  }

  const nowY = new Date().getFullYear();
  const fromVal = byId(`${yearPrefix}YearFrom`)?.value;
  const toVal = byId(`${yearPrefix}YearTo`)?.value;
  const yFrom = fromVal ? Number(fromVal) : (nowY - 1);
  const yTo = toVal ? Number(toVal) : nowY;
  const minY = Math.min(yFrom, yTo);
  const maxY = Math.max(yFrom, yTo);
  const label = minY === maxY ? `Tahun ${minY}` : `Periode ${minY} – ${maxY} (${maxY - minY + 1} Tahun)`;
  return { mode, units, label, tahun: null, tahun_mulai: minY, tahun_selesai: maxY };
}

async function fetchDashboardSummary(prefix) {
  const p = getPeriodParams(prefix);
  if (p.mode === 'all' && !p.units.length && state.dashboard) {
    return { summary: state.dashboard, params: p, stale: false };
  }
  const seq = ++dashSummarySeq[prefix];
  const qs = new URLSearchParams({ include_detail: 'false' });
  appendUnitParams(qs, p.units);
  if (p.tahun) qs.set('tahun', String(p.tahun));
  else if (p.tahun_mulai && p.tahun_selesai) {
    qs.set('tahun_mulai', String(p.tahun_mulai));
    qs.set('tahun_selesai', String(p.tahun_selesai));
  }
  const summary = await api.get(`/api/dashboard/summary?${qs.toString()}`);
  return { summary, params: p, stale: seq !== dashSummarySeq[prefix] };
}

/** Mengambil data sertifikasi dan label berdasarkan mode filter (range, single, all). */
function getPeriodFilter(prefix) {
  const allCerts = activeCerts(prefix);
  const yearPrefix = prefix === 'manajemen' ? 'manajemenDash' : prefix;
  const modeSel = byId(`${yearPrefix}YearMode`);
  const mode = modeSel ? modeSel.value : 'all';

  if (mode === 'all') {
    return { certs: allCerts, label: 'Semua Tahun' };
  }

  if (mode === 'single') {
    const yearVal = byId(`${prefix}YearFilter`)?.value || 'all';
    if (!yearVal || yearVal === 'all') {
      return { certs: allCerts, label: 'Semua Tahun' };
    }
    const y = Number(yearVal);
    const filtered = allCerts.filter((s) => {
      const yB = s.tanggal_berlaku ? s.tanggal_berlaku.getFullYear() : null;
      const yK = s.tanggal_kegiatan ? s.tanggal_kegiatan.getFullYear() : null;
      return yB === y || yK === y;
    });
    return { certs: filtered, label: `Tahun ${y}` };
  }

  // Mode 'range'
  const nowY = new Date().getFullYear();
  const fromVal = byId(`${yearPrefix}YearFrom`)?.value;
  const toVal = byId(`${yearPrefix}YearTo`)?.value;
  const yFrom = fromVal ? Number(fromVal) : (nowY - 1);
  const yTo = toVal ? Number(toVal) : nowY;

  const minY = Math.min(yFrom, yTo);
  const maxY = Math.max(yFrom, yTo);

  const filtered = allCerts.filter((s) => {
    const yB = s.tanggal_berlaku ? s.tanggal_berlaku.getFullYear() : null;
    const yK = s.tanggal_kegiatan ? s.tanggal_kegiatan.getFullYear() : null;
    return (yB !== null && yB >= minY && yB <= maxY) || (yK !== null && yK >= minY && yK <= maxY);
  });

  const label = minY === maxY ? `Tahun ${minY}` : `Periode ${minY} – ${maxY} (${maxY - minY + 1} Tahun)`;
  return { certs: filtered, label, minY, maxY };
}

function fillYearControls(prefix) {
  const years = new Set();
  activeCerts().forEach((s) => {
    if (s.tanggal_berlaku) years.add(s.tanggal_berlaku.getFullYear());
    if (s.tanggal_kegiatan) years.add(s.tanggal_kegiatan.getFullYear());
  });
  (state.dashboard?.available_years || []).forEach((y) => {
    if (Number.isFinite(Number(y))) years.add(Number(y));
  });
  const now = new Date().getFullYear();
  years.add(now);
  years.add(now - 1);
  years.add(now + 1);

  const listDesc = [...years].sort((a, b) => b - a);
  const listAsc = [...years].sort((a, b) => a - b);

  // Single year select
  const singleSel = byId(`${prefix}YearFilter`);
  if (singleSel && singleSel.options.length < listDesc.length + 1) {
    const prev = singleSel.value || String(now);
    singleSel.innerHTML = listDesc.map((y) => `<option value="${y}">Tahun ${y}</option>`).join('') + '<option value="all">Semua Tahun</option>';
    singleSel.value = listDesc.includes(Number(prev)) || prev === 'all' ? prev : String(now);
  }

  // Range from & to selects
  const yearPrefix = prefix === 'manajemen' ? 'manajemenDash' : prefix;
  const fromSel = byId(`${yearPrefix}YearFrom`);
  const toSel = byId(`${yearPrefix}YearTo`);
  if (fromSel && fromSel.options.length < listAsc.length) {
    const prevFrom = fromSel.value || String(now - 1);
    fromSel.innerHTML = listAsc.map((y) => `<option value="${y}">${y}</option>`).join('');
    fromSel.value = listAsc.includes(Number(prevFrom)) ? prevFrom : String(now - 1);
  }
  if (toSel && toSel.options.length < listAsc.length) {
    const prevTo = toSel.value || String(now);
    toSel.innerHTML = listAsc.map((y) => `<option value="${y}">${y}</option>`).join('');
    toSel.value = listAsc.includes(Number(prevTo)) ? prevTo : String(now);
  }
}

export function onDashYearModeChange() {
  const mode = byId('mainDashYearMode')?.value || 'all';
  const rangeWrap = byId('mainDashRangeWrap');
  const singleWrap = byId('mainDashSingleWrap');
  if (rangeWrap) rangeWrap.style.display = mode === 'range' ? 'flex' : 'none';
  if (singleWrap) singleWrap.style.display = mode === 'single' ? 'flex' : 'none';
  renderDashboard();
}

export function onManajemenYearModeChange() {
  const mode = byId('manajemenDashYearMode')?.value || 'all';
  const rangeWrap = byId('manajemenDashRangeWrap');
  const singleWrap = byId('manajemenDashSingleWrap');
  if (rangeWrap) rangeWrap.style.display = mode === 'range' ? 'flex' : 'none';
  if (singleWrap) singleWrap.style.display = mode === 'single' ? 'flex' : 'none';
  renderManajemen();
}

/** Render 3 kartu Top Panel kiri -> kanan (psikologi baca: Aktif -> Segera Berakhir -> Kedaluwarsa). */
function renderActionQueue(prefix = 'mainDash', summaryData = null) {
  const el = byId('actionGrid');
  if (!el) return;
  let aktifCnt = 0; let warnCnt = 0; let expCnt = 0;
  if (summaryData?.status_counts) {
    aktifCnt = Number(summaryData.status_counts.AKTIF || 0);
    warnCnt = Number(summaryData.status_counts.WARNING || 0);
    expCnt = Number(summaryData.status_counts.EXPIRED || 0);
  } else {
    const c = countStatus(getPeriodFilter(prefix).certs);
    aktifCnt = c.AKTIF;
    warnCnt = c.WARNING;
    expCnt = c.EXPIRED;
  }
  const card = (cls, kind, label, num, hint) => `<button type="button" class="action-card ${cls}" data-action="openActionQueue" data-kind="${kind}">
      <span class="ac-top"><span class="ac-label">${label}</span><span class="ac-go">Lihat daftar →</span></span>
      <span class="ac-body-row"><span class="ac-num">${num}</span><span class="ac-hint">${hint}</span></span></button>`;
  el.innerHTML = card('ok', 'aktif', 'Sertifikat Aktif', aktifCnt, 'Berlaku > 60 hari & Tetap')
    + card('warn', 'warning', 'Segera Berakhir ≤ 60 hari', warnCnt, 'Dalam jendela pengingat TDC')
    + card('bad', 'expired', 'Sudah Kedaluwarsa', expCnt, '≤ 3 thn · butuh perpanjangan');
}

function renderArchiveNotice(prefix, summaryData = null) {
  const box = byId(`${prefix}ArchiveNotice`);
  if (!box) return;
  let count = 0;
  if (summaryData && summaryData.archived_expired_count !== undefined) {
    count = Number(summaryData.archived_expired_count || 0);
  } else {
    const units = selectedUnits(prefix);
    count = state.sertifikasi.filter((s) => (
      !s.is_history
      && isArchivedExpired(s)
      && (!units.length || units.includes(s.unit || 'Tanpa Unit'))
    )).length;
  }
  if (count <= 0) {
    box.hidden = true;
    box.innerHTML = '';
    return;
  }
  box.hidden = false;
  const canOpenArchive = state.role !== 'manajemen';
  box.innerHTML = `<span><b>${count}</b> sertifikat kedaluwarsa &gt; 3 tahun otomatis dipindahkan ke Arsip agar dashboard fokus pada sertifikat aktif.</span>${
    canOpenArchive ? '<button type="button" class="btn btn-outline btn-xs" data-action="openExpiredArchive">Lihat Arsip &gt; 3 Thn →</button>' : ''
  }`;
}

function renderStatusCharts(prefix, summaryData = null, periodLabel = '') {
  if (summaryData?.status_counts) {
    const sc = summaryData.status_counts;
    const c = {
      AKTIF: Number(sc.AKTIF || 0),
      WARNING: Number(sc.WARNING || 0),
      EXPIRED: Number(sc.EXPIRED || 0),
    };
    byId(`${prefix}KpiGrid`).innerHTML = kpiCards(c, periodLabel || 'Semua Tahun');
    byId(`${prefix}BarChartWrap`).innerHTML = barChart(c);
    byId(`${prefix}DonutChartWrap`).innerHTML = donutChart(c);
    return null;
  }
  const { certs, label } = getPeriodFilter(prefix);
  const c = countStatus(certs);
  byId(`${prefix}KpiGrid`).innerHTML = kpiCards(c, label);
  byId(`${prefix}BarChartWrap`).innerHTML = barChart(c);
  byId(`${prefix}DonutChartWrap`).innerHTML = donutChart(c);
  return certs;
}

function paintDetailTable(tbl, shown, totalRows, withActions) {
  tbl.innerHTML = `<thead><tr><th>Pegawai</th><th>Sertifikasi</th><th>Lembaga</th><th>Berlaku s/d</th><th>Sisa</th><th>Status</th>${withActions ? '<th>Aksi</th>' : ''}</tr></thead><tbody>${
    shown.length ? shown.map((s) => `<tr>
      <td><button type="button" class="link-cell" data-action="openPersonil" data-nid="${esc(s.nid)}" data-mode="sertifikasi"><b>${esc(s.nama)}</b><small>${nidDisplayHtml(s.nid, esc)}${s.unit ? ' · ' + esc(s.unit) : ''}</small></button></td>
      <td>
        <div style="display:flex; align-items:center; gap:6px; flex-wrap:wrap; margin-bottom:2px;">
          <span><b>${esc(s.judul)}</b></span>
          ${s.resource_code ? `<span class="badge-rc" title="Resource Code: ${esc(s.resource_code)}">${esc(s.resource_code)}</span>` : ''}
          ${s.level_skp ? `<span class="badge-lvl" title="Jenjang SKP: ${esc(s.level_skp)}">${esc(s.level_skp)}</span>` : ''}
        </div>
        <small class="muted-block">${esc(s.kode_sertifikasi || '-')}</small>
      </td>
      <td>${esc(s.provider)}</td><td>${fmtDate(s.tanggal_berlaku)}</td><td>${sisaBar(s.sisa_hari)}</td><td>${statusPill(s.status)}</td>
      ${withActions ? `<td class="nowrap"><button class="icon-btn" title="Riwayat" aria-label="Riwayat" data-action="openRiwayat" data-id="${esc(s.id)}">${ICON.history}</button>
        <button class="icon-btn pdf" title="Pratinjau PDF" aria-label="Pratinjau PDF" data-action="previewPdf" data-id="${esc(s.id)}" data-kind="sertifikasi">${ICON.pdf}</button></td>` : ''}
    </tr>`).join('') : emptyRow(withActions ? 7 : 6, 'Tidak ada data sertifikasi yang cocok.')}</tbody>`;
  if (totalRows > shown.length) tbl.insertAdjacentHTML('beforeend', `<tfoot><tr><td colspan="7" class="table-note">Menampilkan ${shown.length} dari ${totalRows} baris — persempit dengan pencarian atau buka menu Monitoring Sertifikasi.</td></tr></tfoot>`);
}

async function detailTable(tableId, prefix, searchId, statusId, withActions) {
  const tbl = byId(tableId);
  if (!tbl || tbl.closest('[hidden]')) return;
  const q = (byId(searchId)?.value || '').trim();
  const st = byId(statusId)?.value || '';
  if (useServerSummary()) {
    const seq = ++detailReqSeq[tableId];
    const p = getPeriodParams(prefix);
    const qs = new URLSearchParams({ limit: '200', sort: 'aktif_dulu', order: 'asc' });
    appendUnitParams(qs, p.units);
    if (p.tahun) qs.set('tahun', String(p.tahun));
    else if (p.tahun_mulai && p.tahun_selesai) {
      qs.set('tahun_mulai', String(p.tahun_mulai));
      qs.set('tahun_selesai', String(p.tahun_selesai));
    }
    if (st) qs.set('status_masa_berlaku', st);
    if (q) qs.set('q', q);
    try {
      const res = await api.get(`/api/sertifikasi?${qs.toString()}`);
      if (seq !== detailReqSeq[tableId]) return;
      const items = (res.data || []).map(mapSertifikasi);
      paintDetailTable(tbl, items, Number(res.total || items.length), withActions);
      return;
    } catch (_err) {
      if (seq !== detailReqSeq[tableId]) return;
    }
  }
  const qLow = q.toLowerCase();
  let rows = getPeriodFilter(prefix).certs;
  if (qLow) rows = rows.filter((s) => `${s.nama} ${s.nid} ${s.judul}`.toLowerCase().includes(qLow));
  if (st) rows = rows.filter((s) => s.status === st);
  rows = rows.slice().sort(compareActiveFirst);
  const shown = rows.slice(0, 300);
  paintDetailTable(tbl, shown, rows.length, withActions);
}

function renderUnitTable(tableId, certs, prefix = '', summaryData = null) {
  const tbl = byId(tableId);
  if (!tbl) return;
  let rows;
  if (Array.isArray(summaryData?.per_unit)) {
    rows = summaryData.per_unit.map((u) => {
      const aktif = Number(u.AKTIF || 0);
      const warn = Number(u.WARNING || 0);
      const exp = Number(u.EXPIRED || 0);
      const berlaku = Number(u.BERLAKU ?? (aktif + warn));
      const total = Number(u.total ?? (berlaku + exp));
      return {
        unit: u.unit_kerja || 'Tanpa Unit',
        peg: Number(u.pegawai_count ?? 0),
        AKTIF: aktif,
        WARNING: warn,
        BERLAKU: berlaku,
        EXPIRED: exp,
        total,
      };
    }).filter((u) => u.total > 0)
      .sort((a, b) => b.BERLAKU - a.BERLAKU || pct(b.BERLAKU, b.total) - pct(a.BERLAKU, a.total) || a.EXPIRED - b.EXPIRED || a.unit.localeCompare(b.unit, 'id'));
  } else {
    const unitFilter = prefix ? selectedUnits(prefix) : [];
    const units = {};
    state.pegawai.forEach((p) => {
      const u = p.unit || 'Tanpa Unit';
      if (unitFilter.length && !unitFilter.includes(u)) return;
      units[u] = units[u] || { unit: u, peg: 0, AKTIF: 0, WARNING: 0, EXPIRED: 0 };
      units[u].peg += 1;
    });
    (certs || []).forEach((s) => {
      const u = s.unit || 'Tanpa Unit';
      units[u] = units[u] || { unit: u, peg: 0, AKTIF: 0, WARNING: 0, EXPIRED: 0 };
      const key = s.status === 'ALWAYS_ACTIVE' ? 'AKTIF' : s.status;
      units[u][key] = (units[u][key] || 0) + 1;
    });
    rows = Object.values(units).map((u) => {
      const berlaku = u.AKTIF + u.WARNING;
      return { ...u, BERLAKU: berlaku, total: berlaku + u.EXPIRED };
    }).filter((u) => u.total > 0)
      .sort((a, b) => b.BERLAKU - a.BERLAKU || pct(b.BERLAKU, b.total) - pct(a.BERLAKU, a.total) || a.EXPIRED - b.EXPIRED || a.unit.localeCompare(b.unit, 'id'));
  }
  tbl.innerHTML = `<thead><tr><th>Unit Kerja</th><th class="num-col">Aktif</th><th class="num-col">Expired</th><th class="num-col">Total</th><th>Proporsi Aktif / Expired</th></tr></thead><tbody>${
    rows.length ? rows.map((u) => {
      const k = pct(u.BERLAKU, u.total);
      const kExp = u.total ? Number((100 - k).toFixed(1)) : 0;
      const warnHint = u.WARNING > 0 ? `<small class="muted-block">${u.WARNING} ≤ 60h</small>` : '';
      return `<tr><td><b>${esc(u.unit)}</b><small class="muted-block">${u.peg} pegawai</small></td><td class="num-col"><b>${u.BERLAKU}</b>${warnHint}</td><td class="num-col">${u.EXPIRED}</td><td class="num-col">${u.total}</td>
        <td><div class="ratio-wrap"><span class="ratio-pct">${k}%</span><span class="ratio-bar" title="Aktif ${u.BERLAKU} (${k}%) · Expired ${u.EXPIRED} (${kExp}%)"><span class="ratio-seg-aktif" style="width:${k}%"></span><span class="ratio-seg-exp" style="width:${kExp}%"></span></span></div></td></tr>`;
    }).join('') : emptyRow(5, 'Belum ada data sertifikat per unit.')}</tbody>`;
}

function paintReminderRows(tbl, rows) {
  tbl.innerHTML = `<thead><tr><th>Pegawai</th><th>Sertifikasi</th><th>Berlaku s/d</th><th>Sisa</th><th>Status</th></tr></thead><tbody>${
    rows.length ? rows.map((s) => `<tr>
      <td><button type="button" class="link-cell" data-action="openPersonil" data-nid="${esc(s.nid)}" data-mode="sertifikasi"><b>${esc(s.nama)}</b><small>${nidDisplayHtml(s.nid, esc)}</small></button></td>
      <td>${esc(s.judul)}</td><td>${fmtDate(s.tanggal_berlaku)}</td><td>${sisaBar(s.sisa_hari)}</td><td>${statusPill(s.status)}</td></tr>`).join('')
      : emptyRow(5, 'Tidak ada sertifikat yang masih berlaku pada filter ini.')}</tbody>`;
}

async function renderReminderTable() {
  const tbl = byId('reminderTable');
  if (!tbl) return;
  const scope = byId('reminderMonths')?.value || 'BERLAKU';
  if (useServerSummary()) {
    const seq = ++reminderReqSeq.val;
    const p = getPeriodParams('mainDash');
    const qs = new URLSearchParams({ limit: '200', sort: 'aktif_dulu', status_masa_berlaku: scope });
    appendUnitParams(qs, p.units);
    if (p.tahun) qs.set('tahun', String(p.tahun));
    else if (p.tahun_mulai && p.tahun_selesai) {
      qs.set('tahun_mulai', String(p.tahun_mulai));
      qs.set('tahun_selesai', String(p.tahun_selesai));
    }
    try {
      const res = await api.get(`/api/sertifikasi?${qs.toString()}`);
      if (seq !== reminderReqSeq.val) return;
      const items = (res.data || []).map(mapSertifikasi);
      paintReminderRows(tbl, items);
      return;
    } catch (_err) {
      if (seq !== reminderReqSeq.val) return;
    }
  }
  const rows = getPeriodFilter('mainDash').certs.filter((s) => {
    if (scope === 'AKTIF') return s.status === 'AKTIF' || s.status === 'ALWAYS_ACTIVE';
    if (scope === 'WARNING') return s.status === 'WARNING';
    return s.status !== 'EXPIRED';
  }).sort(compareActiveFirst).slice(0, 200);
  paintReminderRows(tbl, rows);
}

function renderRecentUploads() {
  const units = selectedUnits('mainDash');
  const recent = (list, id, kind, mode) => {
    const tbl = byId(id);
    if (!tbl) return;
    const rows = list.filter((x) => x.created_at && (!units.length || units.includes(x.unit || 'Tanpa Unit'))).sort((a, b) => b.created_at - a.created_at).slice(0, 8);
    tbl.innerHTML = `<thead><tr><th>Pegawai</th><th>${kind}</th><th>Dicatat</th></tr></thead><tbody>${
      rows.length ? rows.map((x) => `<tr><td><button type="button" class="link-cell" data-action="openPersonil" data-nid="${esc(x.nid)}" data-mode="${mode}">${esc(x.nama)}</button></td><td>${esc(x.judul)}</td><td class="nowrap">${fmtDateTime(x.created_at)}</td></tr>`).join('')
        : emptyRow(3, 'Belum ada data.')}</tbody>`;
  };
  if (useServerSummary() && Array.isArray(state.dashboard?.recent_sertifikasi)) {
    const recentSert = state.dashboard.recent_sertifikasi.map((r) => ({
      nid: r.nid || '',
      nama: r.nama_lengkap || '',
      unit: r.unit_kerja || 'Tanpa Unit',
      judul: r.judul_sertifikasi || '',
      created_at: parseTimestamp(r.created_at),
    }));
    recent(recentSert, 'dashSertHistTable', 'Sertifikasi', 'sertifikasi');
  } else {
    recent(activeCerts('mainDash'), 'dashSertHistTable', 'Sertifikasi', 'sertifikasi');
  }
  recent(state.pelatihan, 'dashLatHistTable', 'Pelatihan', 'pelatihan');
}

/** Render seluruh panel Dashboard Utama dan memicu activity feed audit sertifikasi. */
export async function renderDashboard() {
  if (!byId('view-dashboard')) return;
  fillUnitControls('mainDash');
  fillYearControls('mainDash');
  if (useServerSummary()) {
    const p = getPeriodParams('mainDash');
    if (p.mode === 'all' && !p.units.length) {
      renderArchiveNotice('mainDash', state.dashboard);
      renderActionQueue('mainDash', state.dashboard);
      renderStatusCharts('mainDash', state.dashboard, p.label);
      renderUnitTable('unitTableMain', null, 'mainDash', state.dashboard);
    } else {
      try {
        const { summary, params, stale } = await fetchDashboardSummary('mainDash');
        if (stale) return;
        renderArchiveNotice('mainDash', summary);
        renderActionQueue('mainDash', summary);
        renderStatusCharts('mainDash', summary, params.label);
        renderUnitTable('unitTableMain', null, 'mainDash', summary);
      } catch (_err) {
        renderArchiveNotice('mainDash');
        renderActionQueue('mainDash');
        const certs = renderStatusCharts('mainDash');
        renderUnitTable('unitTableMain', certs, 'mainDash');
      }
    }
    renderRecentUploads();
    loadDashboardActivityFeed();
    await Promise.all([
      detailTable('mainDetailTable', 'mainDash', 'mainTableSearch', 'mainTableStatusFilter', true),
      renderReminderTable(),
    ]);
    return;
  }
  renderArchiveNotice('mainDash');
  renderActionQueue('mainDash');
  const certs = renderStatusCharts('mainDash');
  renderUnitTable('unitTableMain', certs, 'mainDash');
  detailTable('mainDetailTable', 'mainDash', 'mainTableSearch', 'mainTableStatusFilter', true);
  renderReminderTable();
  renderRecentUploads();
  loadDashboardActivityFeed();
}

/** Render tampilan Executive Management Dashboard dengan filter periode khusus. */
export async function renderManajemen() {
  if (!byId('view-dashboardManajemen')) return;
  fillUnitControls('manajemen');
  fillYearControls('manajemen');
  if (useServerSummary()) {
    const p = getPeriodParams('manajemen');
    if (p.mode === 'all' && !p.units.length) {
      renderArchiveNotice('manajemen', state.dashboard);
      renderStatusCharts('manajemen', state.dashboard, p.label);
      renderUnitTable('unitTableManajemen', null, 'manajemen', state.dashboard);
    } else {
      try {
        const { summary, params, stale } = await fetchDashboardSummary('manajemen');
        if (stale) return;
        renderArchiveNotice('manajemen', summary);
        renderStatusCharts('manajemen', summary, params.label);
        renderUnitTable('unitTableManajemen', null, 'manajemen', summary);
      } catch (_err) {
        renderArchiveNotice('manajemen');
        const certs = renderStatusCharts('manajemen');
        renderUnitTable('unitTableManajemen', certs, 'manajemen');
      }
    }
    await detailTable('manajemenDetailTable', 'manajemen', 'manajemenTableSearch', 'manajemenTableStatusFilter', false);
    return;
  }
  renderArchiveNotice('manajemen');
  const certs = renderStatusCharts('manajemen');
  renderUnitTable('unitTableManajemen', certs, 'manajemen');
  detailTable('manajemenDetailTable', 'manajemen', 'manajemenTableSearch', 'manajemenTableStatusFilter', false);
}

export function filterMainDetailTable() {
  if (!byId('mainDetailTable')) return;
  detailTable('mainDetailTable', 'mainDash', 'mainTableSearch', 'mainTableStatusFilter', true);
}

export function filterManajemenDetailTable() {
  if (!byId('manajemenDetailTable')) return;
  detailTable('manajemenDetailTable', 'manajemen', 'manajemenTableSearch', 'manajemenTableStatusFilter', false);
}

function toggleDetail(el) {
  const wrap = byId(el.dataset.target);
  const open = wrap.hasAttribute('hidden');
  if (open) wrap.removeAttribute('hidden'); else wrap.setAttribute('hidden', '');
  el.setAttribute('aria-expanded', open ? 'true' : 'false');
  el.querySelector('.toggle-text').textContent = open ? 'Tutup detail tabel' : 'Lihat detail tabel';
  if (!open) return;
  if (el.dataset.target === 'mainDetailWrapper') filterMainDetailTable(); else filterManajemenDetailTable();
}

function rerenderPrefix(prefix) {
  if (prefix === 'manajemen') renderManajemen();
  else renderDashboard();
}

function toggleUnitDropdown(el) {
  const prefix = el?.dataset?.prefix || 'mainDash';
  const panel = byId(`${prefix}UnitPanel`);
  const btn = byId(`${prefix}UnitBtn`);
  if (!panel) return;
  const willOpen = panel.hasAttribute('hidden');
  closeAllUnitPanels(willOpen ? prefix : '');
  if (willOpen) {
    panel.removeAttribute('hidden');
    if (btn) btn.setAttribute('aria-expanded', 'true');
    const search = byId(`${prefix}UnitSearch`);
    if (search) search.focus();
  } else {
    panel.setAttribute('hidden', '');
    if (btn) btn.setAttribute('aria-expanded', 'false');
  }
}

function filterUnitChecklist(el) {
  const prefix = el?.dataset?.prefix || 'mainDash';
  renderUnitChecklistItems(prefix);
}

function toggleUnitCheckbox(el) {
  const prefix = el?.dataset?.prefix || 'mainDash';
  const sel = unitSelection[prefix];
  if (!sel) return;
  if (el.checked) sel.add(el.value);
  else sel.delete(el.value);
  updateUnitBtnLabel(prefix);
  rerenderPrefix(prefix);
}

function selectAllUnits(el) {
  const prefix = el?.dataset?.prefix || 'mainDash';
  const sel = unitSelection[prefix];
  if (!sel) return;
  const q = (byId(`${prefix}UnitSearch`)?.value || '').trim().toLowerCase();
  (unitCatalog[prefix] || []).forEach((u) => {
    if (!q || u.toLowerCase().includes(q)) sel.add(u);
  });
  updateUnitBtnLabel(prefix);
  renderUnitChecklistItems(prefix);
  rerenderPrefix(prefix);
}

function clearAllUnits(el) {
  const prefix = el?.dataset?.prefix || 'mainDash';
  const sel = unitSelection[prefix];
  if (!sel) return;
  sel.clear();
  updateUnitBtnLabel(prefix);
  renderUnitChecklistItems(prefix);
  rerenderPrefix(prefix);
}

/** Daftarkan view dashboard/dashboardManajemen dan aksi filter tabel serta antrean. */
export function initDashboard() {
  registerView('dashboard', renderDashboard);
  registerView('dashboardManajemen', renderManajemen);
  document.addEventListener('click', (e) => {
    const target = e.target instanceof Element ? e.target : null;
    if (!target || !target.closest('.unit-ms')) closeAllUnitPanels();
  });
  registerActions({
    openActionQueue: (el) => {
      const kind = el.dataset.kind;
      if (kind === 'aktif') {
        state.sertRange = { status: 'AKTIF', label: 'Aktif & Berlaku' };
      } else if (kind === 'warning' || kind === 'd30') {
        state.sertRange = { min: 0, max: 60, label: '0–60 hari (Segera Berakhir)' };
      } else if (kind === 'd60') {
        state.sertRange = { min: 31, max: 60, label: '31–60 hari' };
      } else {
        state.sertRange = { status: 'EXPIRED', label: 'Kedaluwarsa (≤ 3 thn)' };
      }
      const units = selectedUnits('mainDash');
      const sertUnitEl = byId('sertUnitFilter');
      if (sertUnitEl) sertUnitEl.value = units.length === 1 ? units[0] : '';
      state.page.sert = 1;
      activateView('sertifikasi');
    },
    openExpiredArchive: () => {
      state.historyTab = 'archived_expired';
      state.page.riw = 1;
      activateView('history');
    },
    toggleUnitDropdown,
    filterUnitChecklist,
    toggleUnitCheckbox,
    selectAllUnits,
    clearAllUnits,
    renderDashboard,
    renderManajemen,
    filterMainDetailTable,
    filterManajemenDetailTable,
    renderReminderTable,
    toggleDetail,
    goToHistory: () => activateView('history'),
    onDashYearModeChange,
    onManajemenYearModeChange,
  });
}
export { emitDataChanged };
