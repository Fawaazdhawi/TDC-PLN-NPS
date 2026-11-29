/* ============================================================================
 * KATEGORI        : FRONTEND UI - MODAL & DIALOG KONFIRMASI
 * FUNGSI          : Pengelola modal tunggal dengan focus trap aksesibel, guard
 *                   beforeClose asinkron, dialog konfirmasi in-app, dan status sibuk.
 * CARI            : [CARI: modal dialog, focus trap, dialog konfirmasi, tombol sibuk, beforeClose]
 * TITIK UBAH UTAMA: openModal, closeModal, installModal, confirmDialog, setBusy, withBusy
 * ============================================================================ */

/**
 * Modal tunggal (#overlay > #modalBody) dengan focus trap, tutup lewat Esc / klik latar,
 * dan fokus dikembalikan ke tombol pemicu.
 */
let lastFocus = null;
let onCloseCb = null;
let beforeCloseCb = null;
let closingModal = false;

function focusables(root) {
  return Array.from(root.querySelectorAll('a[href],button:not([disabled]),input:not([disabled]):not([type=hidden]),select:not([disabled]),textarea:not([disabled]),iframe,[tabindex]:not([tabindex="-1"])'))
    .filter((el) => el.offsetParent !== null || el.tagName === 'IFRAME');
}

/** Buka modal tunggal dengan opsi ukuran wide/fullscreen dan hook beforeClose. */
export function openModal(innerHtml, { onClose, beforeClose = null, wide = false, fullscreen = false, label = 'Dialog' } = {}) {
  const overlay = document.getElementById('overlay');
  const body = document.getElementById('modalBody');
  lastFocus = document.activeElement;
  onCloseCb = onClose || null;
  beforeCloseCb = typeof beforeClose === 'function' ? beforeClose : null;
  closingModal = false;
  body.classList.toggle('modal-wide', !!wide);
  body.classList.toggle('modal-fullscreen', !!fullscreen);
  body.setAttribute('role', 'dialog');
  body.setAttribute('aria-modal', 'true');
  body.setAttribute('aria-label', label);
  body.innerHTML = `<button type="button" class="close" data-action="closeModal" aria-label="Tutup dialog"></button>${innerHtml}`;
  overlay.classList.add('show');
  const f = focusables(body).find((el) => !el.classList.contains('close')) || body.querySelector('.close');
  if (f) setTimeout(() => f.focus(), 30);
  return body;
}

function finalizeCloseModal() {
  const overlay = document.getElementById('overlay');
  const body = document.getElementById('modalBody');
  overlay.classList.remove('show');
  body.classList.remove('modal-wide', 'modal-fullscreen');
  body.innerHTML = '';
  beforeCloseCb = null;
  const cb = onCloseCb; onCloseCb = null;
  if (cb) { try { cb(); } catch (e) { console.error(e); } }
  if (lastFocus && typeof lastFocus.focus === 'function') lastFocus.focus();
}

/** Tutup modal dengan menjalankan guard beforeClose terlebih dahulu kecuali force=true. */
export function closeModal({ force = false } = {}) {
  const overlay = document.getElementById('overlay');
  if (!overlay.classList.contains('show')) return;
  if (!force && beforeCloseCb) {
    if (closingModal) return;
    closingModal = true;
    try {
      const verdict = beforeCloseCb();
      if (verdict && typeof verdict.then === 'function') {
        return verdict
          .then((ok) => {
            closingModal = false;
            if (ok !== false) finalizeCloseModal();
          })
          .catch((e) => {
            closingModal = false;
            console.error(e);
          });
      }
      closingModal = false;
      if (verdict === false) return;
    } catch (e) {
      closingModal = false;
      console.error(e);
    }
  }
  finalizeCloseModal();
}

export function isModalOpen() {
  return document.getElementById('overlay').classList.contains('show');
}

/** Pasang handler klik backdrop, Esc, dan Tab focus trap pada modal global. */
export function installModal() {
  const overlay = document.getElementById('overlay');
  overlay.addEventListener('mousedown', (e) => { if (e.target === overlay) closeModal(); });
  document.addEventListener('keydown', (e) => {
    if (!isModalOpen()) return;
    if (e.key === 'Escape') { e.preventDefault(); closeModal(); return; }
    if (e.key === 'Tab') {
      const items = focusables(document.getElementById('modalBody'));
      if (!items.length) return;
      const first = items[0]; const last = items[items.length - 1];
      if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
      else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
    }
  });
}

/** Dialog konfirmasi in-app (pengganti confirm()). Mengembalikan Promise<boolean>. */
export function confirmDialog(message, opts = {}) {
  return new Promise((resolve) => {
    const prev = document.activeElement;
    const danger = opts.danger ?? /hapus|permanen|nonaktif/i.test(String(message));
    const wrap = document.createElement('div');
    wrap.className = 'confirm-overlay';
    wrap.setAttribute('role', 'alertdialog');
    wrap.setAttribute('aria-modal', 'true');
    const e = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
    wrap.innerHTML = `<div class="confirm-box">
      <h4>${e(opts.title || (danger ? 'Konfirmasi Hapus' : 'Konfirmasi'))}</h4>
      <p>${e(message).replace(/\n/g, '<br>')}</p>
      <div class="cf-actions">
        <button type="button" class="btn btn-outline" data-cf="no">${e(opts.cancelText || 'Batal')}</button>
        <button type="button" class="btn ${danger ? 'btn-danger' : 'btn-primary'}" data-cf="yes">${e(opts.confirmText || (danger ? 'Ya, Hapus' : 'Lanjutkan'))}</button>
      </div></div>`;
    const done = (v) => { wrap.remove(); document.removeEventListener('keydown', onKey, true); if (prev && prev.focus) prev.focus(); resolve(v); };
    const onKey = (ev) => { if (ev.key === 'Escape') { ev.stopPropagation(); done(false); } };
    wrap.addEventListener('click', (ev) => {
      if (ev.target === wrap) return done(false);
      const b = ev.target.closest('[data-cf]');
      if (b) done(b.dataset.cf === 'yes');
    });
    document.addEventListener('keydown', onKey, true);
    document.body.appendChild(wrap);
    wrap.querySelector('[data-cf="no"]').focus();
  });
}

/** Tombol sibuk: spinner + terkunci selama proses. */
export function setBusy(btn, busy, label = 'Memproses...') {
  if (!btn) return;
  if (busy) {
    if (!btn.dataset.label) btn.dataset.label = btn.innerHTML;
    btn.disabled = true;
    btn.setAttribute('aria-busy', 'true');
    btn.innerHTML = `<span class="btn-spinner" aria-hidden="true"></span> ${label}`;
  } else {
    btn.disabled = false;
    btn.removeAttribute('aria-busy');
    if (btn.dataset.label) { btn.innerHTML = btn.dataset.label; delete btn.dataset.label; }
  }
}

export async function withBusy(btn, label, fn) {
  setBusy(btn, true, label);
  try { return await fn(); } finally { setBusy(btn, false); }
}
