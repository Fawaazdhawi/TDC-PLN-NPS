/* ============================================================================
 * KATEGORI        : FRONTEND FITUR - DASHBOARD OPERASIONAL & MANAJEMEN
 * FUNGSI          : Kartu antrean Perlu Tindakan, tren KPI kepatuhan, grafik
 *                   bar/donut berfilter periode, tabel unit, dan tabel detail.
 * CARI            : [CARI: dashboard monitoring, perlu tindakan, filter tahun dashboard, dashboard manajemen]
 * TITIK UBAH UTAMA: getPeriodFilter, renderActionQueue, renderKpiTrend, renderDashboard, renderManajemen, initDashboard
 * ============================================================================ */

/** Dashboard Admin/Staff ("Perlu Tindakan") & Dashboard Eksekutif Manajemen. */
import { state, emitDataChanged } from '../core/store.js';
import { registerActions } from '../core/actions.js';
import { registerView, activateView } from '../core/session.js';
import { byId, esc } from '../utils/html.js';
import { fmtDate, fmtDateTime } from '../utils/date.js';
import { kpiCards, barChart, donutChart, sparkline, statusPill, sisaBar, pct } from '../ui/charts.js';
import { emptyRow } from '../ui/table.js';
import { ICON } from '../ui/icons.js';
import { loadDashboardActivityFeed } from './audit.js';

function selectedUnit(prefix) {
  return byId(`${prefix}UnitFilter`)?.value || '';
}

function activeCerts(prefix = '') {
  const unit = prefix ? selectedUnit(prefix) : '';
  return state.sertifikasi.filter((s) => !s.is_history && (!unit || (s.unit || 'Tanpa Unit') === unit));
}

function fillUnitControls(prefix) {
  const sel = byId(`${prefix}UnitFilter`);
  if (!sel) return;
  const units = new Set();
  state.pegawai.forEach((p) => units.add(p.unit || 'Tanpa Unit'));
  state.sertifikasi.forEach((s) => { if (!s.is_history) units.add(s.unit || 'Tanpa Unit'); });
  const list = [...units].sort((a, b) => a.localeCompare(b, 'id'));
  const prev = sel.value || '';
  sel.innerHTML = '<option value="">Semua Unit</option>' + list.map((u) => `<option value="${esc(u)}">${esc(u)}</option>`).join('');
  sel.value = list.includes(prev) ? prev : '';
}

function countStatus(certs) {
  const c = { AKTIF: 0, WARNING: 0, EXPIRED: 0 };
  certs.forEach((s) => {
    const key = s.status === 'ALWAYS_ACTIVE' ? 'AKTIF' : s.status;
    c[key] = (c[key] || 0) + 1;
  });
  return c;
}

/** Mengambil data sertifikasi dan label berdasarkan mode filter (range, single, all). */
function getPeriodFilter(prefix) {
  const allCerts = activeCerts(prefix);
  const yearPrefix = prefix === 'manajemen' ? 'manajemenDash' : prefix;
  const modeSel = byId(`${yearPrefix}YearMode`);
  const mode = modeSel ? modeSel.value : 'range';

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
  const now = new Date().getFullYear();
  years.add(now);
  years.add(now - 1);
  years.add(now + 1);

  const listDesc = [...years].sort((a, b) => b - a);
  const listAsc = [...years].sort((a, b) => a - b);

  // Single year select
  const singleSel = byId(`${prefix}YearFilter`);
  if (singleSel && (!singleSel.options.length || singleSel.options.length <= 1)) {
    const prev = singleSel.value || String(now);
    singleSel.innerHTML = listDesc.map((y) => `<option value="${y}">Tahun ${y}</option>`).join('') + '<option value="all">Semua Tahun</option>';
    singleSel.value = listDesc.includes(Number(prev)) || prev === 'all' ? prev : String(now);
  }

  // Range from & to selects
  const fromSel = byId(`${prefix}YearFrom`);
  const toSel = byId(`${prefix}YearTo`);
  if (fromSel && (!fromSel.options.length || fromSel.options.length <= 1)) {
    const prevFrom = fromSel.value || String(now - 1);
    fromSel.innerHTML = listAsc.map((y) => `<option value="${y}">${y}</option>`).join('');
    fromSel.value = listAsc.includes(Number(prevFrom)) ? prevFrom : String(now - 1);
  }
  if (toSel && (!toSel.options.length || toSel.options.length <= 1)) {
    const prevTo = toSel.value || String(now);
    toSel.innerHTML = listAsc.map((y) => `<option value="${y}">${y}</option>`).join('');
    toSel.value = listAsc.includes(Number(prevTo)) ? prevTo : String(now);
  }
}

export function onDashYearModeChange() {
  const mode = byId('mainDashYearMode')?.value || 'range';
  const rangeWrap = byId('mainDashRangeWrap');
  const singleWrap = byId('mainDashSingleWrap');
  if (rangeWrap) rangeWrap.style.display = mode === 'range' ? 'flex' : 'none';
  if (singleWrap) singleWrap.style.display = mode === 'single' ? 'flex' : 'none';
  renderDashboard();
}

export function onManajemenYearModeChange() {
  const mode = byId('manajemenDashYearMode')?.value || 'range';
  const rangeWrap = byId('manajemenDashRangeWrap');
  const singleWrap = byId('manajemenDashSingleWrap');
  if (rangeWrap) rangeWrap.style.display = mode === 'range' ? 'flex' : 'none';
  if (singleWrap) singleWrap.style.display = mode === 'single' ? 'flex' : 'none';
  renderManajemen();
}

/** Render 3 kartu prioritas Perlu Tindakan (Expired, <=30 hari, 31-60 hari). */
function renderActionQueue(prefix = 'mainDash') {
  const el = byId('actionGrid');
  if (!el) return;
  let exp = 0; let d30 = 0; let d60 = 0;
  activeCerts(prefix).forEach((s) => {
    if (s.is_permanent || s.sisa_hari === null || s.sisa_hari === undefined) return;
    const d = s.sisa_hari;
    if (d < 0) exp += 1; else if (d <= 30) d30 += 1; else if (d <= 60) d60 += 1;
  });
  const card = (cls, kind, label, num, hint) => `<button type="button" class="action-card ${cls}" data-action="openActionQueue" data-kind="${kind}">
      <span class="ac-top"><span class="ac-label">${label}</span><span class="ac-go">Lihat daftar →</span></span>
      <span class="ac-body-row"><span class="ac-num">${num}</span><span class="ac-hint">${hint}</span></span></button>`;
  el.innerHTML = card('bad', 'expired', 'Sudah Expired', exp, 'Perlu perpanjangan segera')
    + card('warn', 'd30', 'Expired ≤ 30 hari', d30, 'Masa berlaku ≤ 30 hari')
    + card('soon', 'd60', 'Expired 31–60 hari', d60, 'Masa berlaku 31–60 hari');
}

/** Render ringkasan metrik kepatuhan, sparkline tren bulanan, dan realisasi pelatihan. */
function renderKpiTrend(prefix = 'mainDash') {
  const el = byId('kpiTrend');
  if (!el) return;
  const d = state.dashboard;
  const trend = (d && d.tren_bulanan) || [];
  const comp = trend.map((t) => ({ label: t.bulan, value: t.kepatuhan_pct }));
  const last = trend[trend.length - 1]; const prev = trend[trend.length - 2];
  const delta = last && prev && last.kepatuhan_pct !== null && prev.kepatuhan_pct !== null ? (last.kepatuhan_pct - prev.kepatuhan_pct).toFixed(1) : null;
  const unit = selectedUnit(prefix);
  const certs = activeCerts(prefix);
  const c = countStatus(certs);
  const d90 = certs.filter((s) => !s.is_permanent && s.sisa_hari !== null && s.sisa_hari >= 0 && s.sisa_hari <= 90).length;
  const year = new Date().getFullYear();
  const latYear = state.pelatihan.filter((l) => l.tahun === year && (!unit || (l.unit || 'Tanpa Unit') === unit)).length;
  const pegCount = unit ? state.pegawai.filter((p) => (p.unit || 'Tanpa Unit') === unit).length : state.pegawai.length;
  el.innerHTML = `
    <div class="kpi"><div class="label">Tingkat kepatuhan</div><div class="num">${pct(c.AKTIF, c.AKTIF + c.WARNING + c.EXPIRED)}%</div>
      <div class="kpi-foot">${sparkline(comp)}${delta !== null ? `<span class="delta ${delta >= 0 ? 'up' : 'down'}">${delta >= 0 ? '▲' : '▼'} ${Math.abs(delta)} poin vs bulan lalu</span>` : ''}</div></div>
    <div class="kpi"><div class="label">Sertifikat aktif</div><div class="num">${c.AKTIF}</div><div class="kpi-foot">dari ${certs.length} sertifikat tercatat</div></div>
    <div class="kpi warn"><div class="label">Akan expired ≤ 90 hari</div><div class="num">${d90}</div><div class="kpi-foot">perlu masuk rencana diklat</div></div>
    <div class="kpi"><div class="label">Pelatihan tahun ${year}</div><div class="num">${latYear}</div><div class="kpi-foot">${pegCount} pegawai terdaftar</div></div>`;
}

function renderStatusCharts(prefix) {
  const { certs, label } = getPeriodFilter(prefix);
  const c = countStatus(certs);
  byId(`${prefix}KpiGrid`).innerHTML = kpiCards(c, label);
  byId(`${prefix}BarChartWrap`).innerHTML = barChart(c);
  byId(`${prefix}DonutChartWrap`).innerHTML = donutChart(c);
  return certs;
}

function detailTable(tableId, certs, searchId, statusId, withActions) {
  const tbl = byId(tableId);
  if (!tbl || tbl.closest('[hidden]')) return;
  const q = (byId(searchId)?.value || '').toLowerCase();
  const st = byId(statusId)?.value || '';
  let rows = certs;
  if (q) rows = rows.filter((s) => `${s.nama} ${s.nid} ${s.judul}`.toLowerCase().includes(q));
  if (st) rows = rows.filter((s) => s.status === st);
  rows = rows.slice().sort((a, b) => (a.sisa_hari ?? 999999) - (b.sisa_hari ?? 999999));
  const shown = rows.slice(0, 300);
  tbl.innerHTML = `<thead><tr><th>Pegawai</th><th>Sertifikasi</th><th>Lembaga</th><th>Berlaku s/d</th><th>Sisa</th><th>Status</th>${withActions ? '<th>Aksi</th>' : ''}</tr></thead><tbody>${
    shown.length ? shown.map((s) => `<tr>
      <td><button type="button" class="link-cell" data-action="openPersonil" data-nid="${esc(s.nid)}" data-mode="sertifikasi"><b>${esc(s.nama)}</b><small>${esc(s.nid)}${s.unit ? ' · ' + esc(s.unit) : ''}</small></button></td>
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
  if (rows.length > shown.length) tbl.insertAdjacentHTML('beforeend', `<tfoot><tr><td colspan="7" class="table-note">Menampilkan 300 dari ${rows.length} baris — persempit dengan pencarian atau buka menu Monitoring Sertifikasi.</td></tr></tfoot>`);
}

function renderUnitTable(tableId, certs, prefix = '') {
  const tbl = byId(tableId);
  if (!tbl) return;
  const unitFilter = prefix ? selectedUnit(prefix) : '';
  const units = {};
  state.pegawai.forEach((p) => {
    const u = p.unit || 'Tanpa Unit';
    if (unitFilter && u !== unitFilter) return;
    units[u] = units[u] || { unit: u, peg: 0, AKTIF: 0, WARNING: 0, EXPIRED: 0 };
    units[u].peg += 1;
  });
  certs.forEach((s) => {
    const u = s.unit || 'Tanpa Unit';
    units[u] = units[u] || { unit: u, peg: 0, AKTIF: 0, WARNING: 0, EXPIRED: 0 };
    const key = s.status === 'ALWAYS_ACTIVE' ? 'AKTIF' : s.status;
    units[u][key] = (units[u][key] || 0) + 1;
  });
  const rows = Object.values(units).map((u) => ({ ...u, total: u.AKTIF + u.WARNING + u.EXPIRED }))
    .filter((u) => u.total > 0).sort((a, b) => b.EXPIRED - a.EXPIRED || pct(a.AKTIF, a.total) - pct(b.AKTIF, b.total));
  tbl.innerHTML = `<thead><tr><th>Unit kerja</th><th class="num-col">Pegawai</th><th class="num-col">Aktif</th><th class="num-col">Akan expired</th><th class="num-col">Expired</th><th>Kepatuhan</th></tr></thead><tbody>${
    rows.length ? rows.map((u) => {
      const k = pct(u.AKTIF, u.total);
      return `<tr><td><b>${esc(u.unit)}</b></td><td class="num-col">${u.peg}</td><td class="num-col">${u.AKTIF}</td><td class="num-col">${u.WARNING}</td><td class="num-col">${u.EXPIRED}</td>
        <td><div class="sisa"><span class="sisa-num">${k}%</span><span class="sisa-track"><span style="width:${k}%;background:${k >= 90 ? '#16A34A' : k >= 70 ? '#EAB308' : '#DC2626'}"></span></span></div></td></tr>`;
    }).join('') : emptyRow(6, 'Belum ada data sertifikat per unit.')}</tbody>`;
}

function renderReminderTable() {
  const tbl = byId('reminderTable');
  if (!tbl) return;
  const months = Number(byId('reminderMonths')?.value || 2);
  const rows = activeCerts('mainDash').filter((s) => !s.is_permanent && s.sisa_hari !== null && s.sisa_hari <= months * 30).sort((a, b) => a.sisa_hari - b.sisa_hari).slice(0, 200);
  tbl.innerHTML = `<thead><tr><th>Pegawai</th><th>Sertifikasi</th><th>Berlaku s/d</th><th>Sisa</th><th>Status</th></tr></thead><tbody>${
    rows.length ? rows.map((s) => `<tr>
      <td><button type="button" class="link-cell" data-action="openPersonil" data-nid="${esc(s.nid)}" data-mode="sertifikasi"><b>${esc(s.nama)}</b><small>${esc(s.nid)}</small></button></td>
      <td>${esc(s.judul)}</td><td>${fmtDate(s.tanggal_berlaku)}</td><td>${sisaBar(s.sisa_hari)}</td><td>${statusPill(s.status)}</td></tr>`).join('')
      : emptyRow(5, `Tidak ada sertifikat yang berakhir dalam ${months} bulan ke depan.`)}</tbody>`;
}

function renderRecentUploads() {
  const unit = selectedUnit('mainDash');
  const recent = (list, id, kind, mode) => {
    const tbl = byId(id);
    if (!tbl) return;
    const rows = list.filter((x) => x.created_at && (!unit || (x.unit || 'Tanpa Unit') === unit)).sort((a, b) => b.created_at - a.created_at).slice(0, 8);
    tbl.innerHTML = `<thead><tr><th>Pegawai</th><th>${kind}</th><th>Dicatat</th></tr></thead><tbody>${
      rows.length ? rows.map((x) => `<tr><td><button type="button" class="link-cell" data-action="openPersonil" data-nid="${esc(x.nid)}" data-mode="${mode}">${esc(x.nama)}</button></td><td>${esc(x.judul)}</td><td class="nowrap">${fmtDateTime(x.created_at)}</td></tr>`).join('')
        : emptyRow(3, 'Belum ada data.')}</tbody>`;
  };
  recent(activeCerts('mainDash'), 'dashSertHistTable', 'Sertifikasi', 'sertifikasi');
  recent(state.pelatihan, 'dashLatHistTable', 'Pelatihan', 'pelatihan');
}

/** Render seluruh panel Dashboard Utama dan memicu activity feed audit sertifikasi. */
export function renderDashboard() {
  if (!byId('view-dashboard')) return;
  fillUnitControls('mainDash');
  fillYearControls('mainDash');
  renderActionQueue('mainDash');
  renderKpiTrend('mainDash');
  const certs = renderStatusCharts('mainDash');
  renderUnitTable('unitTableMain', certs, 'mainDash');
  detailTable('mainDetailTable', certs, 'mainTableSearch', 'mainTableStatusFilter', true);
  renderReminderTable();
  renderRecentUploads();
  loadDashboardActivityFeed();
}

/** Render tampilan Executive Management Dashboard dengan filter periode khusus. */
export function renderManajemen() {
  fillUnitControls('manajemen');
  fillYearControls('manajemen');
  const certs = renderStatusCharts('manajemen');
  renderUnitTable('unitTableManajemen', certs, 'manajemen');
  detailTable('manajemenDetailTable', certs, 'manajemenTableSearch', 'manajemenTableStatusFilter', false);
}

export function filterMainDetailTable() {
  if (!byId('mainDetailTable')) return;
  const { certs } = getPeriodFilter('mainDash');
  detailTable('mainDetailTable', certs, 'mainTableSearch', 'mainTableStatusFilter', true);
}

export function filterManajemenDetailTable() {
  if (!byId('manajemenDetailTable')) return;
  const { certs } = getPeriodFilter('manajemen');
  detailTable('manajemenDetailTable', certs, 'manajemenTableSearch', 'manajemenTableStatusFilter', false);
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

/** Daftarkan view dashboard/dashboardManajemen dan aksi filter tabel serta antrean. */
export function initDashboard() {
  registerView('dashboard', renderDashboard);
  registerView('dashboardManajemen', renderManajemen);
  registerActions({
    openActionQueue: (el) => {
      const kind = el.dataset.kind;
      state.sertRange = kind === 'expired' ? { min: -100000, max: -1, label: 'sudah expired' }
        : kind === 'd30' ? { min: 0, max: 30, label: '0–30 hari' } : { min: 31, max: 60, label: '31–60 hari' };
      state.page.sert = 1;
      activateView('sertifikasi');
    },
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
