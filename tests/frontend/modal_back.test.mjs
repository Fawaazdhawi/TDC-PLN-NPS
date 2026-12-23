/* ============================================================================
 * KATEGORI        : TESTING - FRONTEND RIWAYAT MODAL & TOMBOL KEMBALI PRATINJAU
 * FUNGSI          : Menguji tumpukan riwayat modal (push/preserveStack/popModal),
 *                   pemulihan konten & scrollTop, pemanggilan onClose saat back,
 *                   serta keberadaan tombol "← Kembali" (data-action="modalBack")
 *                   pada pratinjau PDF, Lampiran Kegiatan, dan Live Preview.
 * CARI            : [CARI: test modalBack, popModal, openModal push, pratinjau pdf kembali]
 * TITIK UBAH UTAMA: tests modal history stack & preview back button markup
 * ============================================================================ */

import { test, beforeEach } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';

function makeClassList() {
  const set = new Set();
  return {
    add: (...cls) => cls.forEach((c) => set.add(c)),
    remove: (...cls) => cls.forEach((c) => set.delete(c)),
    toggle: (c, force) => {
      if (force === undefined) {
        if (set.has(c)) set.delete(c); else set.add(c);
      } else if (force) set.add(c);
      else set.delete(c);
    },
    contains: (c) => set.has(c),
  };
}

function makeEl(id) {
  return {
    id,
    innerHTML: '',
    scrollTop: 0,
    attrs: {},
    classList: makeClassList(),
    focus() {},
    querySelector() { return null; },
    querySelectorAll() { return []; },
    setAttribute(k, v) { this.attrs[k] = String(v); },
    getAttribute(k) { return this.attrs[k] ?? null; },
  };
}

const domMap = new Map();
let overlayEl;
let bodyEl;
let triggerBtn;

globalThis.document = {
  activeElement: null,
  getElementById(id) { return domMap.get(id) || null; },
};

const { openModal, closeModal, popModal, hasModalHistory, isModalOpen } = await import('../../public/js/ui/modal.js');

beforeEach(() => {
  overlayEl = makeEl('overlay');
  bodyEl = makeEl('modalBody');
  triggerBtn = { focused: false, focus() { this.focused = true; } };
  domMap.set('overlay', overlayEl);
  domMap.set('modalBody', bodyEl);
  globalThis.document.activeElement = triggerBtn;
  closeModal({ force: true });
});

test('openModal(push=true) menyimpan modal sebelumnya dan popModal memulihkan konten, scrollTop, serta memicu onClose', () => {
  openModal('<div class="dossier">Detail Personil Budi</div>', { wide: true, label: 'Detail Budi' });
  bodyEl.scrollTop = 180;
  assert.equal(isModalOpen(), true);
  assert.equal(hasModalHistory(), false);

  let viewerCleaned = false;
  openModal('<div class="preview-head"><button data-action="modalBack">← Kembali</button></div>', {
    wide: true,
    label: 'Pratinjau PDF',
    push: true,
    onClose: () => { viewerCleaned = true; },
  });
  assert.equal(hasModalHistory(), true);
  assert.equal(bodyEl.getAttribute('aria-label'), 'Pratinjau PDF');
  assert.equal(bodyEl.scrollTop, 0);

  const restored = popModal();
  assert.equal(restored, true);
  assert.equal(viewerCleaned, true);
  assert.equal(isModalOpen(), true);
  assert.equal(hasModalHistory(), false);
  assert.equal(bodyEl.getAttribute('aria-label'), 'Detail Budi');
  assert.equal(bodyEl.scrollTop, 180);
  assert.match(bodyEl.innerHTML, /Detail Personil Budi/);
  // Tombol close tidak boleh terduplikasi saat snapshot dipulihkan
  const closeCount = (bodyEl.innerHTML.match(/data-action="closeModal"/g) || []).length;
  assert.equal(closeCount, 1);
});

test('tumpukan multi-level (Detail Personil -> Lampiran skeleton/loaded -> Pratinjau PDF) kembali bertahap', () => {
  openModal('<div>Detail Personil</div>', { wide: true, label: 'Detail Personil' });
  // Skeleton lampiran mendorong Detail Personil
  openModal('<div>Skeleton Lampiran</div>', { wide: true, label: 'Lampiran Kegiatan Terkait', push: true });
  assert.equal(hasModalHistory(), true);
  // Data lampiran masuk memakai preserveStack=true sehingga tidak menimpa/menggandakan riwayat
  openModal('<div>Daftar 2 Lampiran</div>', { wide: true, label: 'Lampiran Kegiatan Terkait', preserveStack: true });
  assert.equal(hasModalHistory(), true);

  // Buka Pratinjau PDF dari modal Lampiran
  openModal('<div>PDF Lampiran</div>', { wide: true, label: 'Pratinjau Lampiran Kegiatan', push: true });
  assert.equal(bodyEl.getAttribute('aria-label'), 'Pratinjau Lampiran Kegiatan');

  // Back 1 -> kembali ke Daftar 2 Lampiran
  assert.equal(popModal(), true);
  assert.equal(bodyEl.getAttribute('aria-label'), 'Lampiran Kegiatan Terkait');
  assert.match(bodyEl.innerHTML, /Daftar 2 Lampiran/);
  assert.equal(hasModalHistory(), true);

  // Back 2 -> kembali ke Detail Personil
  assert.equal(popModal(), true);
  assert.equal(bodyEl.getAttribute('aria-label'), 'Detail Personil');
  assert.match(bodyEl.innerHTML, /Detail Personil/);
  assert.equal(hasModalHistory(), false);

  // Back 3 di akar -> menutup overlay dan mengembalikan fokus ke pemicu awal
  assert.equal(popModal(), false);
  assert.equal(isModalOpen(), false);
  assert.equal(triggerBtn.focused, true);
});

test('closeModal mengosongkan seluruh tumpukan riwayat modal', () => {
  openModal('<div>A</div>', { label: 'A' });
  openModal('<div>B</div>', { label: 'B', push: true });
  assert.equal(hasModalHistory(), true);

  closeModal();
  assert.equal(isModalOpen(), false);
  assert.equal(hasModalHistory(), false);
});

test('modul pdf, lampiran, sertifikat_eksternal, dan session mendaftarkan modalBack & tombol Kembali', () => {
  const root = path.resolve(process.cwd());
  const sessionSrc = fs.readFileSync(path.join(root, 'public/js/core/session.js'), 'utf8');
  const pdfSrc = fs.readFileSync(path.join(root, 'public/js/features/pdf.js'), 'utf8');
  const lampSrc = fs.readFileSync(path.join(root, 'public/js/features/lampiran.js'), 'utf8');
  const extSrc = fs.readFileSync(path.join(root, 'public/js/features/sertifikat_eksternal.js'), 'utf8');

  assert.match(sessionSrc, /modalBack:\s*\(\)\s*=>\s*popModal\(\)/);
  assert.match(pdfSrc, /data-action="modalBack">← Kembali/);
  assert.match(pdfSrc, /push:\s*shouldPush/);
  assert.match(lampSrc, /data-action="modalBack">← Kembali/);
  assert.match(lampSrc, /preserveStack:\s*true/);
  assert.match(extSrc, /data-action="modalBack">← Kembali/);
});
