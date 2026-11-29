/* ============================================================================
 * KATEGORI        : FRONTEND CORE - DELEGASI AKSI UI
 * FUNGSI          : Registri terpusat event delegation berbasis atribut data
 *                   dengan debounce input pencarian dan pemuatan modul malas.
 * CARI            : [CARI: event delegation, registerActions, debounce pencarian, handler klik]
 * TITIK UBAH UTAMA: registerActions, debounce, installDelegation, setMissingActionLoader
 * ============================================================================ */

/**
 * Delegasi event tunggal (menggantikan ±110 atribut onclick/onchange inline).
 * Markup memakai atribut data-*:
 *   data-action="nama"  -> klik
 *   data-change="nama"  -> change (select/checkbox/file)
 *   data-input="nama"   -> input (ketik)
 *   data-enter="nama"   -> tombol Enter di input
 * Handler menerima (elemen, event) dan membaca parameter dari el.dataset.
 */
const registry = Object.create(null);
const debounceTimers = new Map();
let missingActionLoader = null;

/** Daftarkan loader dinamis ketika nama aksi belum dimuat di memori. */
export function setMissingActionLoader(fn) {
  missingActionLoader = typeof fn === 'function' ? fn : null;
}

/** Bungkus callback dengan jeda debounce (bawaan 250 ms). */
export function debounce(fn, delayMs = 250) {
  let timer = null;
  return (...args) => {
    if (timer) clearTimeout(timer);
    timer = setTimeout(() => { timer = null; fn(...args); }, delayMs);
  };
}

/** Daftarkan peta handler aksi milik modul fitur ke registri global. */
export function registerActions(map) {
  for (const [k, fn] of Object.entries(map)) {
    if (registry[k]) console.warn(`[aksi] "${k}" didaftarkan ulang`);
    registry[k] = fn;
  }
}

function invokeRegistered(fn, name, el, event, attr) {
  if (attr === 'data-action' && (el.tagName === 'A' || el.type === 'submit')) event.preventDefault();
  try {
    const r = fn(el, event);
    if (r && typeof r.catch === 'function') r.catch((err) => console.error(`[aksi] ${name}`, err));
  } catch (err) {
    console.error(`[aksi] ${name}`, err);
  }
}

async function run(attr, event) {
  const el = event.target instanceof Element ? event.target.closest(`[${attr}]`) : null;
  if (!el || el.disabled || el.getAttribute('aria-disabled') === 'true') return;
  const name = el.getAttribute(attr);
  let fn = registry[name];
  if (!fn && missingActionLoader) {
    try { await missingActionLoader(name); } catch (err) { console.error(`[aksi] lazy-load ${name}`, err); }
    fn = registry[name];
  }
  if (!fn) {
    console.warn(`[aksi] tidak dikenal: ${name}`);
    return;
  }
  if (attr === 'data-input') {
    const delay = Number(el.dataset.debounce || (el.getAttribute('type') === 'search' ? 250 : 0));
    if (delay > 0) {
      const prev = debounceTimers.get(el);
      if (prev) clearTimeout(prev);
      debounceTimers.set(el, setTimeout(() => {
        debounceTimers.delete(el);
        invokeRegistered(fn, name, el, event, attr);
      }, delay));
      return;
    }
  }
  invokeRegistered(fn, name, el, event, attr);
}

/** Pasang listener delegasi click, change, input, dan Enter pada elemen akar. */
export function installDelegation(root = document) {
  root.addEventListener('click', (e) => run('data-action', e));
  root.addEventListener('change', (e) => run('data-change', e));
  root.addEventListener('input', (e) => run('data-input', e));
  root.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.isComposing) run('data-enter', e);
  });
}

/** Untuk pengujian: daftar nama aksi yang terdaftar. */
export function registeredActions() {
  return Object.keys(registry);
}
