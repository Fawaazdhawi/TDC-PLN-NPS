/* ============================================================================
 * KATEGORI        : FRONTEND UI - NOTIFIKASI TOAST
 * FUNGSI          : Render notifikasi mengambang aksesibel (role alert/status)
 *                   untuk umpan balik sukses, peringatan, galat, dan aksi coba lagi.
 * CARI            : [CARI: notifikasi toast, alert sukses gagal, toastContainer]
 * TITIK UBAH UTAMA: showToast, toast
 * ============================================================================ */

/** Notifikasi toast (sukses / peringatan / gagal / info) — pengganti alert(). */
import { esc } from '../utils/html.js';

const ICONS = {
  success: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><polyline points="20 6 9 17 4 12"></polyline></svg>',
  error: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><circle cx="12" cy="12" r="10"></circle><line x1="12" y1="8" x2="12" y2="12"></line><line x1="12" y1="16" x2="12.01" y2="16"></line></svg>',
  warning: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><path d="M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"></path><line x1="12" y1="9" x2="12" y2="13"></line><line x1="12" y1="17" x2="12.01" y2="17"></line></svg>',
  info: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><circle cx="12" cy="12" r="10"></circle><line x1="12" y1="16" x2="12" y2="12"></line><line x1="12" y1="8" x2="12.01" y2="8"></line></svg>',
};
const TITLES = { success: 'Berhasil', error: 'Gagal', warning: 'Perhatian', info: 'Informasi' };

/**
 * showToast(pesan, tipe, judul, { aksi: { label, onClick } })
 * Toast gagal bisa menyertakan tombol "Coba lagi".
 */
export function showToast(message, type = 'info', title = null, opts = {}) {
  const box = document.getElementById('toastContainer');
  if (!box) { console.log(`[${type}] ${message}`); return; }
  const el = document.createElement('div');
  el.className = `toast toast-${type}`;
  el.setAttribute('role', type === 'error' ? 'alert' : 'status');
  el.innerHTML = `<div class="toast-icon">${ICONS[type] || ICONS.info}</div>
    <div class="toast-content"><div class="toast-title">${esc(title || TITLES[type] || 'Info')}</div>
    <div class="toast-msg">${esc(message).replace(/\n/g, '<br>')}</div>
    ${opts.aksi ? `<button type="button" class="btn btn-outline toast-action">${esc(opts.aksi.label)}</button>` : ''}</div>
    <button type="button" class="toast-close" aria-label="Tutup">&times;</button>`;
  let closed = false;
  const close = () => { if (closed) return; closed = true; el.classList.add('toast-out'); setTimeout(() => el.remove(), 260); };
  el.querySelector('.toast-close').addEventListener('click', close);
  if (opts.aksi) el.querySelector('.toast-action').addEventListener('click', () => { close(); opts.aksi.onClick(); });
  const ms = opts.durasi || (type === 'error' || String(message).length > 90 ? 7000 : 4000);
  setTimeout(close, ms);
  box.appendChild(el);
}

export const toast = {
  ok: (m, t) => showToast(m, 'success', t),
  err: (m, t, o) => showToast(m, 'error', t, o),
  warn: (m, t) => showToast(m, 'warning', t),
  info: (m, t) => showToast(m, 'info', t),
};
