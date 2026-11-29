/* ============================================================================
 * KATEGORI        : FRONTEND UI - PAGINASI & TABEL
 * FUNGSI          : Utilitas pemotongan halaman klien (50 baris per halaman), markup
 *                   pager navigasi, baris kosong, dan baris skeleton pemuatan.
 * CARI            : [CARI: paginasi tabel, pager tabel, emptyRow, skeleton tabel]
 * TITIK UBAH UTAMA: PAGE_SIZE, paginate, pagerHtml, emptyRow, skeletonRows
 * ============================================================================ */

/** Helper tabel: pagination klien sederhana agar ribuan baris tidak dirender sekaligus. */
import { esc } from '../utils/html.js';

export const PAGE_SIZE = 50;

/** Potong array baris sesuai nomor halaman aktif dan ukuran halaman. */
export function paginate(rows, page, size = PAGE_SIZE) {
  const pages = Math.max(1, Math.ceil(rows.length / size));
  const p = Math.min(Math.max(1, page || 1), pages);
  return { page: p, pages, total: rows.length, items: rows.slice((p - 1) * size, p * size), from: rows.length ? (p - 1) * size + 1 : 0, to: Math.min(p * size, rows.length) };
}

/** Bar pager: data-action="gotoPage" data-pager="<kunci>" data-page="<n>". */
export function pagerHtml(key, pg) {
  if (pg.total <= PAGE_SIZE) return pg.total ? `<div class="pager"><span class="pager-info">${pg.total} data</span></div>` : '';
  const btn = (label, page, disabled, aria) => `<button type="button" class="btn btn-outline pager-btn" data-action="gotoPage" data-pager="${esc(key)}" data-page="${page}" ${disabled ? 'disabled' : ''} aria-label="${esc(aria)}">${label}</button>`;
  return `<div class="pager" role="navigation" aria-label="Halaman tabel">
    <span class="pager-info">${pg.from}–${pg.to} dari ${pg.total}</span>
    ${btn('«', 1, pg.page === 1, 'Halaman pertama')}${btn('‹', pg.page - 1, pg.page === 1, 'Sebelumnya')}
    <span class="pager-page">Hal. ${pg.page} / ${pg.pages}</span>
    ${btn('›', pg.page + 1, pg.page === pg.pages, 'Berikutnya')}${btn('»', pg.pages, pg.page === pg.pages, 'Halaman terakhir')}
  </div>`;
}

export function emptyRow(colspan, text) {
  return `<tr><td colspan="${colspan}"><div class="empty-state">${esc(text)}</div></td></tr>`;
}

export function skeletonRows(colspan, n = 4) {
  return Array.from({ length: n }, () => `<tr><td colspan="${colspan}"><div class="skeleton-line"></div></td></tr>`).join('');
}
