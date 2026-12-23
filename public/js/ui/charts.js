/* ============================================================================
 * KATEGORI        : FRONTEND UI - GRAFIK & TELEMETRI SVG
 * FUNGSI          : Komponen visual SVG murni tanpa pustaka eksternal untuk kartu
 *                   KPI, bar chart, donut kepatuhan SLA, sparkline, dan badge status.
 * CARI            : [CARI: grafik dashboard, donut chart, kpi cards, status pill, sisa hari]
 * TITIK UBAH UTAMA: WARNA, kpiCards, barChart, donutChart, sparkline, statusPill, sisaBar
 * ============================================================================ */

/** Grafik SVG & Telemetri Kompak (Surface Mode: Operate). */
import { esc } from '../utils/html.js';

export const WARNA = { AKTIF: '#10B981', WARNING: '#F59E0B', EXPIRED: '#EF4444' };

export function pct(n, total) { return total ? Number(((n / total) * 100).toFixed(1)) : 0; }

/** Render empat kartu KPI ringkasan kepatuhan sertifikasi (Total, Aktif, Jatuh Tempo, Kedaluwarsa). */
export function kpiCards(counts, labelTahun, prefix = 'mainDash') {
  const total = counts.AKTIF + counts.WARNING + counts.EXPIRED;
  const totalCard = `<div class="kpi kpi-total">
      <div class="kpi-top"><span class="label">Total Sertifikasi</span></div>
      <div class="kpi-body"><span class="num">${total}</span></div>
      <div class="kpi-hint">Cakupan: ${esc(labelTahun)}</div>
    </div>`;
  const statusCard = (cls, kind, num, label, hint) => `<button type="button" class="kpi kpi-status ${cls}" data-action="openActionQueue" data-kind="${kind}" data-prefix="${esc(prefix)}">
      <span class="kpi-top"><span class="label">${label}</span><span class="kpi-go">Lihat daftar →</span></span>
      <span class="kpi-body"><span class="num">${num}</span></span>
      <span class="kpi-hint">${hint}</span>
    </button>`;
  return totalCard
    + statusCard('aktif', 'aktif', counts.AKTIF, '<span class="dot-indicator aktif"></span> Aktif &amp; Berlaku', 'Kompetensi memenuhi syarat')
    + statusCard('warn', 'warning', counts.WARNING, '<span class="dot-indicator warn"></span> Jatuh Tempo ≤ 60 hari', 'Dalam jendela pengingat TDC')
    + statusCard('danger', 'expired', counts.EXPIRED, '<span class="dot-indicator danger"></span> Kedaluwarsa', 'Perlu pembaruan segera');
}

/** Render grafik batang horizontal distribusi status sertifikat. */
export function barChart(counts) {
  const total = Math.max(counts.AKTIF + counts.WARNING + counts.EXPIRED, 1);
  const rows = [
    ['Aktif (Berlaku)', counts.AKTIF, WARNA.AKTIF, 'aktif'],
    ['Akan Expired (≤ 60 hari)', counts.WARNING, WARNA.WARNING, 'warn'],
    ['Sudah Expired', counts.EXPIRED, WARNA.EXPIRED, 'danger'],
  ];
  return `<div class="bar-chart">${rows.map(([label, n, color, cls]) => {
    const w = (n / total) * 100;
    const p = pct(n, counts.AKTIF + counts.WARNING + counts.EXPIRED);
    return `<div class="bar-row">
      <div class="bar-head">
        <span class="bar-label"><i class="dot-indicator ${cls}"></i> ${label}</span>
        <span class="bar-val"><b>${n}</b> sertifikat (${p}%)</span>
      </div>
      <div class="bar-track" role="img" aria-label="${label}: ${n} (${p}%)">
        <div class="bar-fill" style="width:${w}%;background:${color}"></div>
      </div>
    </div>`;
  }).join('')}</div>`;
}

/** Render grafik donut SVG rasio kepatuhan beserta indikator status SLA. */
export function donutChart(counts) {
  const total = counts.AKTIF + counts.WARNING + counts.EXPIRED;
  const r = 46;
  const c = 2 * Math.PI * r;
  const t = Math.max(total, 1);
  const da = (counts.AKTIF / t) * c;
  const dw = (counts.WARNING / t) * c;
  const de = (counts.EXPIRED / t) * c;
  const kepatuhan = pct(counts.AKTIF, total);
  const pWarn = pct(counts.WARNING, total);
  const pExp = pct(counts.EXPIRED, total);
  const slaStatus = kepatuhan >= 85 ? 'SLA Optimal' : kepatuhan >= 70 ? 'Perlu Atensi' : 'Risiko Tinggi';
  return `<div class="donut-wrap">
    <div class="donut">
      <svg viewBox="0 0 120 120" role="img" aria-label="Indeks kepatuhan ${kepatuhan}%">
        <circle cx="60" cy="60" r="${r}" fill="none" class="donut-track" stroke-width="12"/>
        <circle cx="60" cy="60" r="${r}" fill="none" stroke="${WARNA.AKTIF}" stroke-width="12" stroke-dasharray="${da} ${c}" stroke-dashoffset="0"/>
        <circle cx="60" cy="60" r="${r}" fill="none" stroke="${WARNA.WARNING}" stroke-width="12" stroke-dasharray="${dw} ${c}" stroke-dashoffset="${-da}"/>
        <circle cx="60" cy="60" r="${r}" fill="none" stroke="${WARNA.EXPIRED}" stroke-width="12" stroke-dasharray="${de} ${c}" stroke-dashoffset="${-(da + dw)}"/>
      </svg>
      <div class="donut-center">
        <b>${kepatuhan}%</b>
        <span>Aktif</span>
      </div>
    </div>
    <ul class="donut-legend">
      <li><span><i style="background:${WARNA.AKTIF}"></i> Aktif</span> <b>${counts.AKTIF} (${kepatuhan}%)</b></li>
      <li><span><i style="background:${WARNA.WARNING}"></i> ≤ 60 hari</span> <b>${counts.WARNING} (${pWarn}%)</b></li>
      <li><span><i style="background:${WARNA.EXPIRED}"></i> Expired</span> <b>${counts.EXPIRED} (${pExp}%)</b></li>
      <li class="donut-legend-foot"><span>Status SLA</span> <b>${slaStatus}</b></li>
    </ul>
  </div>`;
}

/** Sparkline tren kepatuhan bulanan dari kpi_snapshot (1 titik per bulan). */
export function sparkline(points, { width = 140, height = 30, color = '#007A8C' } = {}) {
  const vals = points.map((p) => p.value).filter((v) => v !== null && v !== undefined);
  if (vals.length < 2) return '<span class="spark-empty">Tren muncul setelah ≥ 2 bulan data</span>';
  const min = Math.min(...vals); const max = Math.max(...vals); const span = max - min || 1;
  const step = width / (points.length - 1);
  const d = points.map((p, i) => `${i ? 'L' : 'M'}${(i * step).toFixed(1)},${(height - 4 - ((p.value - min) / span) * (height - 8)).toFixed(1)}`).join(' ');
  return `<svg class="sparkline" width="${width}" height="${height}" viewBox="0 0 ${width} ${height}" role="img" aria-label="Tren ${points.length} bulan"><path d="${d}" fill="none" stroke="${color}" stroke-width="2"/></svg>`;
}

/** Status pill dengan ikon + teks (tidak hanya warna). */
export function statusPill(status) {
  const map = {
    ALWAYS_ACTIVE: ['always-active', 'Always Active', '<polyline points="20 6 9 17 4 12"></polyline>'],
    AKTIF: ['aktif', 'Aktif', '<polyline points="20 6 9 17 4 12"></polyline>'],
    WARNING: ['warn', 'Akan Expired', '<circle cx="12" cy="12" r="9"></circle><polyline points="12 7 12 12 15 14"></polyline>'],
    EXPIRED: ['expired', 'Expired', '<line x1="18" y1="6" x2="6" y2="18"></line><line x1="6" y1="6" x2="18" y2="18"></line>'],
    HISTORY: ['history', 'Riwayat', '<polyline points="1 4 1 10 7 10"></polyline><path d="M3.51 15a9 9 0 1 0 2.13-9.36L1 10"></path>'],
  };
  const [cls, label, icon] = map[status] || map.AKTIF;
  return `<span class="status ${cls}"><svg width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3" aria-hidden="true">${icon}</svg>${label}</span>`;
}

/** Bar mini sisa hari (proporsi terhadap 365 hari). */
export function sisaBar(sisa) {
  if (sisa === null || sisa === undefined) return '-';
  const st = sisa < 0 ? 'EXPIRED' : sisa <= 60 ? 'WARNING' : 'AKTIF';
  const w = sisa < 0 ? 100 : Math.max(4, Math.min(100, (sisa / 365) * 100));
  const label = sisa < 0 ? `${Math.abs(sisa)} hari lewat` : `${sisa} hari`;
  return `<div class="sisa"><span class="sisa-num">${label}</span><span class="sisa-track"><span style="width:${w}%;background:${WARNA[st]}"></span></span></div>`;
}
