/* ============================================================================
 * KATEGORI        : TESTING - FRONTEND UNDUH .ZIP PER PEGAWAI (NODE)
 * FUNGSI          : Menguji UI opsi 3 mode ZIP (pelatihan / sertifikasi / all),
 *                   checkbox Riwayat & Arsip (> 3 Thn), pembaruan jumlah PDF
 *                   dinamis, serta pemanggilan POST /api/pegawai/{id}/download-zip.
 * CARI            : [CARI: test pegawai zip frontend, togglePegawaiZipPanel, downloadPegawaiZip]
 * TITIK UBAH UTAMA: setupDomEnv, unit tests pegawai ZIP
 * ============================================================================ */

import { test, beforeEach } from 'node:test';
import assert from 'node:assert/strict';

const domElements = new Map();
const fetchLog = [];
let fetchHandler = async () => ({
  ok: true,
  status: 200,
  headers: { get: () => '' },
  blob: async () => new Blob(['PK\x03\x04']),
});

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

function makeEl(id = '', initialValue = '') {
  return {
    id,
    innerHTML: '',
    textContent: '',
    value: initialValue,
    checked: false,
    hidden: false,
    disabled: false,
    dataset: {},
    style: {},
    attrs: {},
    classList: makeClassList(),
    focus() {},
    click() {},
    remove() {},
    closest() { return null; },
    querySelector() { return null; },
    querySelectorAll() { return []; },
    addEventListener() {},
    removeEventListener() {},
    setAttribute(k, v) { this.attrs[k] = String(v); },
    getAttribute(k) { return this.attrs[k] ?? null; },
    removeAttribute(k) { delete this.attrs[k]; },
  };
}

globalThis.window = {
  __BASE_PATH__: '',
  addEventListener() {},
  removeEventListener() {},
  dispatchEvent() {},
  scrollTo() {},
};
globalThis.location = { search: '', hash: '', pathname: '/monitoring' };
globalThis.history = { replaceState() {} };
globalThis.URL = {
  createObjectURL: () => 'blob:mock-zip',
  revokeObjectURL: () => {},
};
globalThis.document = {
  cookie: 'pln_csrf_token=test-csrf',
  visibilityState: 'visible',
  body: { dataset: {}, classList: makeClassList(), appendChild() {} },
  head: { appendChild() {} },
  getElementById(id) { return domElements.get(id) || null; },
  querySelector() { return null; },
  querySelectorAll() { return []; },
  createElement() { return makeEl(); },
  addEventListener() {},
};
globalThis.localStorage = { getItem() { return null; }, setItem() {}, removeItem() {} };
globalThis.sessionStorage = { getItem() { return null; }, setItem() {}, removeItem() {} };
globalThis.fetch = async (url, opts) => {
  fetchLog.push({ url: String(url), method: opts?.method || 'GET', body: opts?.body || null });
  return fetchHandler(String(url), opts);
};

const { state, resetData } = await import('../../public/js/core/store.js');
const {
  personilHtml,
  togglePegawaiZipPanel,
  updatePegawaiZipOptions,
  downloadPegawaiZip,
} = await import('../../public/js/features/pegawai.js');

beforeEach(() => {
  domElements.clear();
  fetchLog.length = 0;
  resetData();
  state.role = 'admin';
  state.currentUser = { id_user: 1, id_pegawai: 1, nid: '8810001A', nama: 'Admin' };
});

test('personilHtml menampilkan tombol Unduh .ZIP, 3 opsi scope, dan checkbox riwayat & arsip', () => {
  const peg = { id_pegawai: 42, nid: '9510004D', nama: 'Budi Santoso', jabatan: 'Analis', kode_jabatan: 'PLN-01', unit: 'UP Gresik', email: 'budi@pln.co.id' };
  const certs = [
    { id: 'SRT_1', judul: 'Sert Aktif', nomor_sertifikat: 'A-1', status: 'AKTIF', is_history: false, is_permanent: false, tanggal_kegiatan: new Date(2025, 0, 1), tanggal_berlaku: new Date(2028, 0, 1), has_pdf: true },
    { id: 'SRT_2', judul: 'Sert Arsip Lama', nomor_sertifikat: 'E-2', status: 'EXPIRED', is_history: false, is_archived_expired: true, is_permanent: false, tanggal_kegiatan: new Date(2016, 0, 1), tanggal_berlaku: new Date(2019, 0, 1), has_pdf: true },
    { id: 'RIW_3', judul: 'Sert Perpanjangan', nomor_sertifikat: 'R-3', status: 'HISTORY', is_history: true, perpanjangan_ke: 1, is_permanent: false, tanggal_kegiatan: new Date(2020, 0, 1), tanggal_berlaku: new Date(2023, 0, 1), has_pdf: true },
  ];
  const lats = [
    { id: 'LAT_1', judul: 'Pelatihan K3', provider: 'TDC', tanggal_mulai: new Date(2025, 2, 1), has_pdf: true },
    { id: 'LAT_2', judul: 'Pelatihan Tanpa PDF', provider: 'TDC', tanggal_mulai: new Date(2025, 3, 1), has_pdf: false },
  ];

  const html = personilHtml(peg, { mode: 'all', certs, lats });
  assert.ok(html.includes('id="btnTogglePegawaiZip"'));
  assert.ok(html.includes('id="pegawaiZipPanel"'));
  assert.ok(html.includes('value="pelatihan"'));
  assert.ok(html.includes('value="sertifikasi"'));
  assert.ok(html.includes('value="all"'));
  assert.ok(html.includes('id="chkPegZipHistory"'));
  assert.ok(html.includes('Unduh .ZIP (4 PDF)'));

  const htmlPel = personilHtml(peg, { mode: 'pelatihan', certs, lats });
  assert.ok(htmlPel.includes('value="pelatihan" data-change="updatePegawaiZipOptions" checked'));
  assert.ok(htmlPel.includes('Unduh .ZIP (1 PDF)'));
});

test('togglePegawaiZipPanel, updatePegawaiZipOptions & downloadPegawaiZip mengirim payload yang tepat', async () => {
  const panel = makeEl('pegawaiZipPanel');
  panel.hidden = true;
  panel.dataset = { sertPdf: '2', histPdf: '3', latPdf: '1' };
  let activeScope = 'all';
  panel.querySelector = () => ({ value: activeScope });

  const toggleBtn = makeEl('btnTogglePegawaiZip');
  const chk = makeEl('chkPegZipHistory');
  chk.checked = true;
  const sertHint = makeEl('pegZipSertCountHint');
  const allHint = makeEl('pegZipAllCountHint');
  const execBtn = makeEl('btnExecPegawaiZip');
  execBtn.dataset = { id: '42', nid: '9510004D', nama: 'Budi Santoso' };
  const btnText = makeEl('pegZipBtnText');

  domElements.set('pegawaiZipPanel', panel);
  domElements.set('btnTogglePegawaiZip', toggleBtn);
  domElements.set('chkPegZipHistory', chk);
  domElements.set('pegZipSertCountHint', sertHint);
  domElements.set('pegZipAllCountHint', allHint);
  domElements.set('btnExecPegawaiZip', execBtn);
  domElements.set('pegZipBtnText', btnText);

  togglePegawaiZipPanel();
  assert.equal(panel.hidden, false);
  assert.equal(toggleBtn.getAttribute('aria-expanded'), 'true');
  assert.equal(btnText.textContent, 'Unduh .ZIP (6 PDF)');

  // Uncheck riwayat & arsip
  chk.checked = false;
  updatePegawaiZipOptions();
  assert.equal(btnText.textContent, 'Unduh .ZIP (3 PDF)');

  // Switch ke pelatihan saja -> checkbox disabled & count = 1
  activeScope = 'pelatihan';
  updatePegawaiZipOptions();
  assert.equal(chk.disabled, true);
  assert.equal(btnText.textContent, 'Unduh .ZIP (1 PDF)');

  // Switch ke sertifikasi + centang riwayat -> count = 5
  activeScope = 'sertifikasi';
  chk.checked = true;
  updatePegawaiZipOptions();
  assert.equal(chk.disabled, false);
  assert.equal(btnText.textContent, 'Unduh .ZIP (5 PDF)');

  fetchHandler = async () => ({
    ok: true,
    status: 200,
    headers: {
      get: (k) => {
        const kl = k.toLowerCase();
        if (kl === 'content-disposition') return 'attachment; filename="Dokumen_9510004D_Budi_Santoso_Sertifikasi_Lengkap_Riwayat.zip"';
        if (kl === 'x-pdf-included') return '5';
        return '';
      },
    },
    blob: async () => new Blob(['PK\x03\x04test']),
  });

  await downloadPegawaiZip(execBtn);
  assert.equal(fetchLog.length, 1);
  assert.equal(fetchLog[0].method, 'POST');
  assert.ok(fetchLog[0].url.endsWith('/api/pegawai/42/download-zip'));
  const sent = JSON.parse(fetchLog[0].body);
  assert.deepEqual(sent, { scope: 'sertifikasi', include_history: true, include_excel: true });
});
