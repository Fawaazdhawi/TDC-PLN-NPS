import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';

const ROOT = process.cwd();

test('VIEW_ACCESS restricts kodeEllipse to admin & staff and keeps viewer_all pure view-only', () => {
  const sessionSrc = fs.readFileSync(path.join(ROOT, 'public/js/core/session.js'), 'utf8');
  assert.match(sessionSrc, /admin:\s*\[[^\]]*'kodeEllipse'/);
  assert.match(sessionSrc, /staff:\s*\[[^\]]*'kodeEllipse'/);
  assert.match(sessionSrc, /manajemen:\s*\[(?![^\]]*'kodeEllipse')[^\]]*\]/);
  assert.match(sessionSrc, /viewer:\s*\['dataPribadi'\]/);
  assert.match(sessionSrc, /viewer_all:\s*\['dataPribadi',\s*'sertifikasi',\s*'history',\s*'sertifikatEksternal',\s*'pelatihan',\s*'pegawai'\]/);
  assert.match(sessionSrc, /ROLE_LABEL[\s\S]*viewer_all:/);
});

test('Kode Ellipse UI uses zero inline event handlers and exposes all 3 sub-tabs', () => {
  const html = fs.readFileSync(path.join(ROOT, 'views/index.html'), 'utf8');
  assert.match(html, /id="nav-kodeEllipse"/);
  assert.match(html, /id="view-kodeEllipse"/);
  assert.match(html, /id="ellipse-panel-records"/);
  assert.match(html, /id="ellipse-panel-catalog"/);
  assert.match(html, /id="ellipse-panel-missing"/);
  assert.match(html, /id="ellipseExportMode"[^>]*class="tab-action-select"/);
  assert.match(html, /class="inline-check tab-action-check"/);
  assert.match(html, /\+ Sheet Belum Ber-Kode/);
  assert.match(html, /data-action="exportForNpsAllExcel"/);
  assert.match(html, /id="ellipseRecCodeSelect"/);
  assert.match(html, /id="btnExportEllipseFiltered"[^>]*data-action="exportForNpsFilteredExcel"/);
  assert.match(html, /id="ellipseRecFilterSummary"/);
  assert.match(html, /value="invalid"/);
  assert.doesNotMatch(html, /\son(click|change|input|submit)=/i);

  const css = fs.readFileSync(path.join(ROOT, 'public/css/app.css'), 'utf8');
  assert.match(css, /\.tab-action-select\b/);
  assert.match(css, /\.ellipse-filter-status\b/);
  assert.doesNotMatch(css, /(linear|radial|conic)-gradient/i);

  const modSrc = fs.readFileSync(path.join(ROOT, 'public/js/features/kode_ellipse.js'), 'utf8');
  assert.match(modSrc, /export function initKodeEllipse/);
  assert.match(modSrc, /exportForNpsAllExcel/);
  assert.match(modSrc, /exportForNpsFilteredExcel/);
  assert.match(modSrc, /onEllipseCodeSelectChange/);
  assert.match(modSrc, /onEllipseCodeInputChange/);
  assert.match(modSrc, /onEllipseIncludeMissingChange/);
  assert.match(modSrc, /used_codes/);
  assert.match(modSrc, /\/api\/kode-ellipse\/export-for-nps/);
  assert.match(modSrc, /\/api\/kode-ellipse\/catalog/);
  assert.match(modSrc, /\/api\/kode-ellipse\/missing/);
  assert.match(modSrc, /\/api\/kode-ellipse\/assign/);
  assert.match(modSrc, /mapEllipsePdfItem/);
  assert.match(modSrc, /RIW_\$\{rawId\}/);
  assert.match(modSrc, /SRT_\$\{rawId\}/);
  assert.match(modSrc, /state\._ellipseCache\s*=\s*items\.map\(mapEllipsePdfItem\)/);
  assert.match(modSrc, /data-id="\$\{esc\(itemId\)\}" data-kind="\$\{kind\}"/);

  const pdfSrc = fs.readFileSync(path.join(ROOT, 'public/js/features/pdf.js'), 'utf8');
  assert.match(pdfSrc, /state\._ellipseCache/);
});

test('Kode Ellipse PDF mapper and findItem resolve sertifikasi and riwayat records', async () => {
  const prevWindow = globalThis.window;
  const prevDocument = globalThis.document;
  globalThis.window = {
    location: { hash: '', pathname: '/monitoring', search: '', origin: 'http://localhost' },
    addEventListener: () => {},
    removeEventListener: () => {},
    history: { replaceState: () => {}, pushState: () => {} },
    __BASE_PATH__: '',
  };
  globalThis.document = {
    getElementById: () => null,
    querySelector: () => null,
    querySelectorAll: () => [],
    addEventListener: () => {},
    body: { dataset: {}, classList: { add: () => {}, remove: () => {}, toggle: () => {}, contains: () => false } },
  };
  try {
    const { state, resetData } = await import('../../public/js/core/store.js');
    const { mapEllipsePdfItem } = await import('../../public/js/features/kode_ellipse.js');
    const { findItem } = await import('../../public/js/features/pdf.js');

    resetData();
    state._riwayatCache = [];

    const certItem = mapEllipsePdfItem({
      source_table: 'sertifikasi',
      id_sertifikasi: 421,
      id_pegawai: 12,
      nid: '8210233RB',
      nama_lengkap: 'ACHMAD RIZAL PRIYANTO',
      unit_kerja: 'PLTD SUPPA',
      judul_sertifikasi: 'Mengoperasikan unit PLTU Batubara',
      ellipse_desc: 'Operasi PLTU',
      tahun_sertifikasi: 2025,
      has_pdf: true,
    });
    const riwItem = mapEllipsePdfItem({
      source_table: 'riwayat',
      id_sertifikasi: 99,
      id_pegawai: 12,
      nid: '8210233RB',
      nama_lengkap: 'ACHMAD RIZAL PRIYANTO',
      unit_kerja: 'PLTD SUPPA',
      judul_sertifikasi: 'Arsip PLTU',
      tahun_sertifikasi: 2022,
      has_pdf: true,
    });

    state._ellipseCache = [certItem, riwItem];

    const foundCert = findItem('SRT_421', 'sertifikasi');
    assert.ok(foundCert);
    assert.equal(foundCert.id_sertifikasi, 421);
    assert.equal(foundCert.id_riwayat, null);
    assert.equal(foundCert.file_pdf_path, '/api/sertifikasi/421/download-pdf');
    assert.equal(foundCert.has_pdf, true);

    const foundRiw = findItem('RIW_99', 'riwayat');
    assert.ok(foundRiw);
    assert.equal(foundRiw.id_riwayat, 99);
    assert.equal(foundRiw.id_sertifikasi, null);
    assert.equal(foundRiw.is_history, true);
    assert.equal(foundRiw.file_pdf_path, '/api/riwayat/99/download-pdf');

    resetData();
    assert.equal(findItem('SRT_421', 'sertifikasi'), undefined);
  } finally {
    if (prevWindow === undefined) delete globalThis.window; else globalThis.window = prevWindow;
    if (prevDocument === undefined) delete globalThis.document; else globalThis.document = prevDocument;
  }
});
