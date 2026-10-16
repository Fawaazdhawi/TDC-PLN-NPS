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

export function registerActions(map) {
  for (const [k, fn] of Object.entries(map)) {
    if (registry[k]) console.warn(`[aksi] "${k}" didaftarkan ulang`);
    registry[k] = fn;
  }
}

function run(attr, event) {
  const el = event.target instanceof Element ? event.target.closest(`[${attr}]`) : null;
  if (!el || el.disabled || el.getAttribute('aria-disabled') === 'true') return;
  const name = el.getAttribute(attr);
  const fn = registry[name];
  if (!fn) {
    console.warn(`[aksi] tidak dikenal: ${name}`);
    return;
  }
  if (attr === 'data-action' && (el.tagName === 'A' || el.type === 'submit')) event.preventDefault();
  try {
    const r = fn(el, event);
    if (r && typeof r.catch === 'function') r.catch((err) => console.error(`[aksi] ${name}`, err));
  } catch (err) {
    console.error(`[aksi] ${name}`, err);
  }
}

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
