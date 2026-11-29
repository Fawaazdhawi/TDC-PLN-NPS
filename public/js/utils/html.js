/* ============================================================================
 * KATEGORI        : FRONTEND UTILS - SANITASI HTML & HELPER DOM
 * FUNGSI          : Escape HTML pencegah XSS, tagged template html/raw, helper
 *                   selektor DOM ringkas, dan pemformat ukuran kilobita.
 * CARI            : [CARI: escape html, anti xss dom, helper selector, format ukuran kb]
 * TITIK UBAH UTAMA: esc, html, raw, setHtml, $, $$, byId, kb
 * ============================================================================ */

/** Escape HTML — WAJIB dipakai untuk setiap data dari server/pengguna yang masuk ke innerHTML. */
const MAP = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };
export function esc(value) {
  return String(value ?? '').replace(/[&<>"']/g, (c) => MAP[c]);
}

/** Template tag: html`<b>${nilai}</b>` meng-escape semua interpolasi kecuali yang dibungkus raw(). */
export function html(strings, ...values) {
  let out = '';
  strings.forEach((s, i) => {
    out += s;
    if (i < values.length) {
      const v = values[i];
      if (v && v.__raw) out += v.value;
      else if (Array.isArray(v)) out += v.map((x) => (x && x.__raw ? x.value : esc(x))).join('');
      else out += esc(v);
    }
  });
  return { __raw: true, value: out, toString() { return out; } };
}
export function raw(value) {
  return { __raw: true, value: String(value ?? ''), toString() { return this.value; } };
}
export function setHtml(el, content) {
  if (!el) return;
  el.innerHTML = content && content.__raw ? content.value : String(content ?? '');
}
export const $ = (sel, root = document) => root.querySelector(sel);
export const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));
export const byId = (id) => document.getElementById(id);

export function kb(bytes) {
  return `${(Number(bytes || 0) / 1024).toFixed(0)} KB`;
}
