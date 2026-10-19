/** Grafik SVG ringan tanpa library (warna kontrak API: hijau/kuning/merah). */
import { esc } from '../utils/html.js';

export const WARNA = { AKTIF: '#16A34A', WARNING: '#EAB308', EXPIRED: '#DC2626' };
const TEXT_WARNA = { AKTIF: '#15803D', WARNING: '#B45309', EXPIRED: '#B91C1C' };

export function pct(n, total) { return total ? Number(((n / total) * 100).toFixed(1)) : 0; }

export function kpiCards(counts, labelTahun) {
  const total = counts.AKTIF + counts.WARNING + counts.EXPIRED;
  const card = (cls, color, num, sub, label) => `<div class="kpi ${cls}">
      <div class="kpi-top"><span class="label">${label}</span></div>
      <div class="kpi-body">
        <span class="num">${num}</span>
        ${sub !== null ? `<span class="kpi-pill ${cls || 'aktif'}">${sub}%</span>` : ''}
      </div></div>`;
  return card('', 'var(--text-heading)', total, null, `Total Sertifikasi (${esc(labelTahun)})`)
    + card('aktif', TEXT_WARNA.AKTIF, counts.AKTIF, pct(counts.AKTIF, total), '<span class="dot-indicator aktif"></span> Aktif / Aman')
    + card('warn', TEXT_WARNA.WARNING, counts.WARNING, pct(counts.WARNING, total), '<span class="dot-indicator warn"></span> Akan Expired (≤ 60h)')
    + card('danger', TEXT_WARNA.EXPIRED, counts.EXPIRED, pct(counts.EXPIRED, total), '<span class="dot-indicator danger"></span> Expired');
}

export function barChart(counts) {
  const total = Math.max(counts.AKTIF + counts.WARNING + counts.EXPIRED, 1);
  const row = (key, label, cls) => `<div class="bar-row">
      <div class="bar-head"><span><span class="dot-indicator ${cls}"></span> ${label}</span><span>${counts[key]} data (${pct(counts[key], total)}%)</span></div>
      <div class="bar-track" role="img" aria-label="${label}: ${counts[key]}"><div class="bar-fill" style="background:${WARNA[key]};width:${(counts[key] / total) * 100}%"></div></div></div>`;
  return `<div class="bar-chart">${row('AKTIF', 'Sertifikat aktif', 'aktif')}${row('WARNING', 'Akan expired (H-60 / H-30 / H-7)', 'warn')}${row('EXPIRED', 'Expired', 'danger')}</div>`;
}

export function donutChart(counts) {
  const total = counts.AKTIF + counts.WARNING + counts.EXPIRED;
  const c = 2 * Math.PI * 45;
  const t = Math.max(total, 1);
  const da = (counts.AKTIF / t) * c; const dw = (counts.WARNING / t) * c; const de = (counts.EXPIRED / t) * c;
  return `<div class="donut-wrap">
    <div class="donut"><svg viewBox="0 0 100 100" role="img" aria-label="Komposisi status: ${counts.AKTIF} aktif, ${counts.WARNING} akan expired, ${counts.EXPIRED} expired">
      <circle cx="50" cy="50" r="45" fill="none" class="donut-track" stroke-width="10"/>
      <circle cx="50" cy="50" r="45" fill="none" stroke="${WARNA.AKTIF}" stroke-width="10" stroke-dasharray="${da} ${c}" stroke-dashoffset="0"/>
      <circle cx="50" cy="50" r="45" fill="none" stroke="${WARNA.WARNING}" stroke-width="10" stroke-dasharray="${dw} ${c}" stroke-dashoffset="${-da}"/>
      <circle cx="50" cy="50" r="45" fill="none" stroke="${WARNA.EXPIRED}" stroke-width="10" stroke-dasharray="${de} ${c}" stroke-dashoffset="${-(da + dw)}"/>
    </svg><div class="donut-center"><b>${total}</b><span>Sertifikat</span></div></div>
    <ul class="donut-legend">
      <li><i style="background:${WARNA.AKTIF}"></i>Aktif <b>${pct(counts.AKTIF, total)}%</b> (${counts.AKTIF})</li>
      <li><i style="background:${WARNA.WARNING}"></i>Akan expired <b>${pct(counts.WARNING, total)}%</b> (${counts.WARNING})</li>
      <li><i style="background:${WARNA.EXPIRED}"></i>Expired <b>${pct(counts.EXPIRED, total)}%</b> (${counts.EXPIRED})</li>
    </ul></div>`;
}

/** Sparkline tren kepatuhan bulanan dari kpi_snapshot (1 titik per bulan). */
export function sparkline(points, { width = 160, height = 36, color = '#00A2B9' } = {}) {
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
  const label = sisa < 0 ? `${Math.abs(sisa)} hr lewat` : `${sisa} hari`;
  return `<div class="sisa"><span class="sisa-num">${label}</span><span class="sisa-track"><span style="width:${w}%;background:${WARNA[st]}"></span></span></div>`;
}
