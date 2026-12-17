/* ============================================================================
 * KATEGORI        : TESTING - FRONTEND RIWAYAT, ARSIP & DATA PRIBADI (NODE)
 * FUNGSI          : Menguji loadPersonilBundle (selalu fetch & multi-page),
 *                   personilHtml (deduplikasi & lencana Perpanjangan vs Arsip >3 Thn),
 *                   renderPribadi (async + reqSeq guard semua peran),
 *                   renderHistory (selalu fetch kedua sub-tab & fallback),
 *                   dan openRiwayat (merge _riwayatCache + data-kind="riwayat").
 * CARI            : [CARI: test riwayat pribadi, loadPersonilBundle, renderHistory, openRiwayat]
 * TITIK UBAH UTAMA: setupDomEnv, pengujian unit/integrasi Track 1
 * ============================================================================ */

import { test, beforeEach } from 'node:test';
import assert from 'node:assert/strict';

const domElements = new Map();
const fetchLog = [];
let fetchHandler = async () => ({ ok: true, status: 200, headers: new Map([['content-type', 'application/json']]), json: async () => ({ status: 'success', data: [] }) });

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
    hidden: false,
    disabled: false,
    dataset: {},
    style: {},
    classList: makeClassList(),
    focus() {},
    closest() { return null; },
    querySelector() { return null; },
    querySelectorAll() { return []; },
    addEventListener() {},
    removeEventListener() {},
    setAttribute() {},
    getAttribute() { return null; },
    removeAttribute() {},
  };
}

function setupGlobals() {
  globalThis.window = {
    __BASE_PATH__: '',
    addEventListener() {},
    removeEventListener() {},
    dispatchEvent() {},
    scrollTo() {},
  };
  globalThis.location = { search: '', hash: '', pathname: '/monitoring' };
  globalThis.history = { replaceState() {} };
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
    fetchLog.push({ url: String(url), method: opts?.method || 'GET' });
    return fetchHandler(String(url), opts);
  };
}

setupGlobals();

const { state, resetData } = await import('../../public/js/core/store.js');
const { loadPersonilBundle, personilHtml } = await import('../../public/js/features/pegawai.js');
const { renderPribadi } = await import('../../public/js/features/pribadi.js');
const { renderHistory } = await import('../../public/js/features/riwayat.js');
const { openRiwayat } = await import('../../public/js/features/sertifikasi.js');
const { findItem } = await import('../../public/js/features/pdf.js');

function jsonRes(body, ok = true, status = 200) {
  return {
    ok,
    status,
    headers: { get: (k) => (k.toLowerCase() === 'content-type' ? 'application/json' : '') },
    json: async () => body,
    text: async () => JSON.stringify(body),
  };
}

beforeEach(() => {
  domElements.clear();
  fetchLog.length = 0;
  resetData();
  state._riwayatCache = [];
  state.pagination = { sertifikasi: null, pelatihan: null, riwayat: null, pegawai: null };
  state.historyTab = 'archived_expired';
  state.page = { sert: 1, lat: 1, peg: 1, riw: 1, user: 1 };
  state.role = 'admin';
  state.currentUser = {
    id_user: 1,
    id_pegawai: 10,
    nid: '9510004D',
    nama: 'Budi Santoso',
    jabatan: 'Analis K3',
    kode_jabatan: 'PLN-01',
    unit: 'UP Gresik',
    email: 'budi@pln.co.id',
  };
});

test('loadPersonilBundle selalu fetch segar & mendukung pagination has_more', async () => {
  state.pegawai = [{ id_pegawai: 10, nid: '9510004D', nama: 'Budi Santoso', jabatan: 'Analis K3', unit: 'UP Gresik' }];
  state.pagination = { sertifikasi: { has_more: false }, riwayat: { has_more: false }, pelatihan: { has_more: false }, pegawai: { has_more: false } };

  fetchHandler = async (url) => {
    if (url.includes('/api/sertifikasi?id_pegawai=10') && !url.includes('page=2')) {
      return jsonRes({
        data: [{
          id_sertifikasi: 101, id_pegawai: 10, nid: '9510004D', nama_lengkap: 'Budi Santoso',
          judul_sertifikasi: 'K3 Aktif', nomor_sertifikat: 'NO-101', tgl_terbit: '2025-01-01',
          tgl_expired: '2028-01-01', masa_berlaku_tahun: 3, has_pdf: true,
        }],
        has_more: true,
      });
    }
    if (url.includes('/api/sertifikasi?id_pegawai=10') && url.includes('page=2')) {
      return jsonRes({
        data: [{
          id_sertifikasi: 102, id_pegawai: 10, nid: '9510004D', nama_lengkap: 'Budi Santoso',
          judul_sertifikasi: 'K3 Arsip Lama', nomor_sertifikat: 'NO-102', tgl_terbit: '2015-01-01',
          tgl_expired: '2018-01-01', masa_berlaku_tahun: 3, is_archived_expired: true, has_pdf: true,
        }],
        has_more: false,
      });
    }
    if (url.includes('/api/riwayat?id_pegawai=10')) {
      return jsonRes({
        data: [{
          id_riwayat: 201, id_sertifikasi_asal: 101, id_pegawai: 10, nid: '9510004D', nama_lengkap: 'Budi Santoso',
          judul_sertifikasi_lama: 'K3 Periode Lama', nomor_sertifikat_lama: 'OLD-201',
          tgl_terbit_lama: '2022-01-01', tgl_expired_lama: '2025-01-01', perpanjangan_ke: 1, has_pdf: true,
        }],
        has_more: false,
      });
    }
    if (url.includes('/api/pelatihan?id_pegawai=10')) {
      return jsonRes({
        data: [{ id_pelatihan: 301, id_pegawai: 10, nid: '9510004D', nama_lengkap: 'Budi Santoso', judul_pelatihan: 'Safety Drill', tahun_pelaksanaan: 2025, has_pdf: false }],
        has_more: false,
      });
    }
    return jsonRes({ data: [] });
  };

  const bundle = await loadPersonilBundle('9510004D');
  assert.ok(bundle);
  assert.equal(bundle.certs.length, 3);
  assert.equal(bundle.lats.length, 1);
  assert.ok(fetchLog.some((x) => x.url.includes('/api/sertifikasi?id_pegawai=10&limit=200&include_archived=true&sort=aktif_dulu')));
  assert.ok(fetchLog.some((x) => x.url.includes('page=2')));
  assert.equal(state._riwayatCache.length, 1);
  assert.equal(state.sertifikasi.length, 3);
});

test('personilHtml menduplikasi id, memisahkan aktif vs arsip, & menampilkan lencana Perpanjangan vs Arsip > 3 Thn', () => {
  const peg = { id_pegawai: 10, nid: '9510004D', nama: 'Budi Santoso', jabatan: 'Analis', kode_jabatan: 'PLN-01', unit: 'UP Gresik', email: 'budi@pln.co.id' };
  const certs = [
    { id: 'SRT_1', judul: 'Sert Aktif', nomor_sertifikat: 'A-1', status: 'AKTIF', is_history: false, is_permanent: false, tanggal_kegiatan: new Date(2025, 0, 1), tanggal_berlaku: new Date(2028, 0, 1), has_pdf: true },
    { id: 'SRT_1', judul: 'Sert Aktif', nomor_sertifikat: 'A-1', status: 'AKTIF', is_history: false, is_permanent: false, tanggal_kegiatan: new Date(2025, 0, 1), tanggal_berlaku: new Date(2028, 0, 1), has_pdf: true },
    { id: 'SRT_2', judul: 'Sert Kedaluwarsa Lama', nomor_sertifikat: 'E-2', status: 'EXPIRED', is_history: false, is_archived_expired: true, is_permanent: false, tanggal_kegiatan: new Date(2016, 0, 1), tanggal_berlaku: new Date(2019, 0, 1), has_pdf: true },
    { id: 'RIW_3', judul: 'Sert Perpanjangan', nomor_sertifikat: 'R-3', status: 'HISTORY', is_history: true, perpanjangan_ke: 2, is_permanent: false, tanggal_kegiatan: new Date(2020, 0, 1), tanggal_berlaku: new Date(2023, 0, 1), has_pdf: true },
  ];

  const html = personilHtml(peg, { withActions: false, certs, lats: [] });
  assert.ok(html.includes('1 Berlaku / 1 Sertifikat · 2 Arsip'));
  assert.ok(html.includes('Perpanjangan'));
  assert.ok(html.includes('Arsip &gt; 3 Thn'));
  assert.ok(html.includes('data-id="RIW_3" data-kind="riwayat"'));
  assert.ok(html.includes('data-id="SRT_2" data-kind="sertifikasi"'));
});

test('renderPribadi async untuk semua peran dan menjaga race condition dengan reqSeq', async () => {
  const panel = makeEl('dataPribadiPanel');
  domElements.set('dataPribadiPanel', panel);

  for (const role of ['viewer', 'admin', 'staff', 'manajemen']) {
    state.role = role;
    state.pegawai = [{ id_pegawai: 10, nid: '9510004D', nama: 'Budi Santoso', jabatan: 'Analis', unit: 'UP Gresik' }];
    state.sertifikasi = [];

    let resolveSlow;
    const slowGate = new Promise((r) => { resolveSlow = r; });
    let callNum = 0;

    fetchHandler = async (url) => {
      if (url.includes('/api/sertifikasi?id_pegawai=10')) {
        callNum += 1;
        if (callNum === 1) {
          await slowGate;
          return jsonRes({
            data: [{ id_sertifikasi: 999, id_pegawai: 10, nid: '9510004D', nama_lengkap: 'Budi Santoso', judul_sertifikasi: 'STALE DATA', nomor_sertifikat: 'STALE', tgl_terbit: '2025-01-01', tgl_expired: '2028-01-01' }],
            has_more: false,
          });
        }
        return jsonRes({
          data: [{ id_sertifikasi: 777, id_pegawai: 10, nid: '9510004D', nama_lengkap: 'Budi Santoso', judul_sertifikasi: `FRESH_${role.toUpperCase()}`, nomor_sertifikat: 'FRESH', tgl_terbit: '2025-01-01', tgl_expired: '2028-01-01', subfolder_ftp: 'SUB_A' }],
          has_more: false,
        });
      }
      if (url.includes('/api/lampiran/by-subfolder')) {
        return jsonRes({ counts: { SUB_A: 3 } });
      }
      return jsonRes({ data: [], has_more: false });
    };

    const p1 = renderPribadi();
    const p2 = renderPribadi();
    await p2;
    resolveSlow();
    await p1;

    assert.ok(panel.innerHTML.includes(`FRESH_${role.toUpperCase()}`), `Role ${role} should render fresh data`);
    assert.ok(!panel.innerHTML.includes('STALE DATA'), `Role ${role} must ignore stale reqSeq response`);
    assert.ok(panel.innerHTML.includes('Lampiran (3)'));
  }
});

test('renderHistory selalu fetch server walaupun dashboard null & has_more false, serta update kedua counter sub-tab', async () => {
  const tbl = makeEl('histSertTable');
  const pager = makeEl('histPager');
  const bArch = makeEl('histTabArchived');
  const bRiw = makeEl('histTabRiwayat');
  const cArch = makeEl('histArchivedCount');
  const cRiw = makeEl('histRiwayatCount');
  const search = makeEl('histSearch', '');
  domElements.set('histSertTable', tbl);
  domElements.set('histPager', pager);
  domElements.set('histTabArchived', bArch);
  domElements.set('histTabRiwayat', bRiw);
  domElements.set('histArchivedCount', cArch);
  domElements.set('histRiwayatCount', cRiw);
  domElements.set('histSearch', search);

  state.dashboard = null;
  state.pagination = { sertifikasi: { has_more: false }, riwayat: { has_more: false } };

  fetchHandler = async (url) => {
    if (url.includes('/api/sertifikasi?archived_only=true')) {
      return jsonRes({
        data: [{ id_sertifikasi: 501, nid: '9510004D', nama_lengkap: 'Budi', judul_sertifikasi: 'Arsip Server 501', nomor_sertifikat: 'AR-501', tgl_terbit: '2016-01-01', tgl_expired: '2019-01-01', is_archived_expired: true }],
        total: 4,
        page: 1,
        limit: 50,
        pages: 1,
      });
    }
    if (url.includes('/api/riwayat?')) {
      return jsonRes({
        data: [{ id_riwayat: 601, id_sertifikasi_asal: 501, nid: '9510004D', nama_lengkap: 'Budi', judul_sertifikasi_lama: 'Riwayat Server 601', nomor_sertifikat_lama: 'RW-601', tgl_terbit_lama: '2020-01-01', tgl_expired_lama: '2023-01-01', perpanjangan_ke: 1, has_pdf: true }],
        total: 7,
        page: 1,
        limit: 50,
        pages: 1,
      });
    }
    return jsonRes({ data: [], total: 0 });
  };

  state.historyTab = 'archived_expired';
  await renderHistory();
  assert.ok(tbl.innerHTML.includes('Arsip Server 501'));
  assert.equal(cArch.textContent, '(4)');
  assert.equal(cRiw.textContent, '(7)');

  state.historyTab = 'riwayat';
  await renderHistory();
  assert.ok(tbl.innerHTML.includes('Riwayat Server 601'));
  assert.equal(cArch.textContent, '(4)');
  assert.equal(cRiw.textContent, '(7)');
  assert.ok(state._riwayatCache.some((r) => r.id === 'RIW_601'));
});

test('openRiwayat merge hasil ke _riwayatCache dan memakai data-kind="riwayat"', async () => {
  const overlay = makeEl('overlay');
  const modalBody = makeEl('modalBody');
  const riwayatModalTable = makeEl('riwayatModalTable');
  domElements.set('overlay', overlay);
  domElements.set('modalBody', modalBody);
  domElements.set('riwayatModalTable', riwayatModalTable);

  state.sertifikasi = [{
    id: 'SRT_88',
    id_sertifikasi: 88,
    nid: '9510004D',
    nama: 'Budi Santoso',
    judul: 'Sertifikasi Aktif',
    tanggal_kegiatan: new Date(2025, 0, 1),
    tanggal_berlaku: new Date(2028, 0, 1),
    perpanjangan_ke: 1,
  }];

  fetchHandler = async (url) => {
    if (url.includes('/api/sertifikasi/88/riwayat')) {
      return jsonRes({
        history: [{
          id_riwayat: 901,
          id_sertifikasi_asal: 88,
          id_pegawai: 10,
          nid: '9510004D',
          nama_lengkap: 'Budi Santoso',
          judul_sertifikasi_lama: 'Sertifikasi Periode Lama',
          nomor_sertifikat_lama: 'OLD-901',
          tgl_terbit_lama: '2022-01-01',
          tgl_expired_lama: '2025-01-01',
          archived_at: '2025-01-02T00:00:00',
          perpanjangan_ke: 1,
          has_pdf: true,
        }],
      });
    }
    return jsonRes({ data: [] });
  };

  await openRiwayat({ dataset: { id: 'SRT_88' } });
  assert.ok(riwayatModalTable.innerHTML.includes('data-id="RIW_901" data-kind="riwayat"'));
  const cached = findItem('RIW_901', 'riwayat');
  assert.ok(cached);
  assert.equal(cached.file_pdf_path, '/api/riwayat/901/download-pdf');
});
