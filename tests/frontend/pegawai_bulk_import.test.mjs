import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { execFileSync } from 'node:child_process';

const ROOT = path.resolve(import.meta.dirname, '..', '..');

test('Bulk Import Pegawai UI markup exists with zero inline handlers', () => {
  const html = fs.readFileSync(path.join(ROOT, 'views', 'index.html'), 'utf8');
  for (const needle of [
    'id="importTabCert"',
    'id="importTabPegawai"',
    'id="importPanelCert"',
    'id="importPanelPegawai"',
    'id="pegImportDropZone"',
    'id="pegImportFileInput"',
    'id="pegImportMergeNonNid"',
    'id="pegImportRowFilter"',
    'id="pegImportResults"',
    'id="pegImportActions"',
    'id="btnCommitPegawaiImport"',
    'data-action="openPegawaiBulkImport"',
    'data-action="downloadPegawaiTemplate"',
    'data-action="switchImportSection"',
    'data-action="commitPegawaiImport"',
    'data-action="cancelPegawaiImport"',
  ]) {
    assert.ok(html.includes(needle), `Missing ${needle} in views/index.html`);
  }

  // Ensure zero inline event handlers in the new section
  const match = html.match(/<section class="view" id="view-import"[\s\S]*?<\/section>/);
  assert.ok(match, 'Missing #view-import section');
  const section = match[0];
  assert.ok(!/\bon(click|change|input|submit|dragover|drop)\s*=/i.test(section), 'Inline event handler found in #view-import');
});

test('pegawai_import.js, importer.js, and main.js pass syntax checks and wire exports', () => {
  const pegImp = path.join(ROOT, 'public', 'js', 'features', 'pegawai_import.js');
  const imp = path.join(ROOT, 'public', 'js', 'features', 'importer.js');
  const main = path.join(ROOT, 'public', 'js', 'main.js');

  for (const f of [pegImp, imp, main]) {
    execFileSync(process.execPath, ['--check', f], { stdio: 'pipe' });
  }

  const pegSrc = fs.readFileSync(pegImp, 'utf8');
  assert.ok(pegSrc.includes('/api/pegawai/import/template'));
  assert.ok(pegSrc.includes('/api/pegawai/import/preview'));
  assert.ok(pegSrc.includes('/api/pegawai/import?dry_run=false'));

  const impSrc = fs.readFileSync(imp, 'utf8');
  assert.ok(impSrc.includes('initPegawaiImport'));
  assert.ok(impSrc.includes('installPegawaiImportDropzone'));

  const mainSrc = fs.readFileSync(main, 'utf8');
  assert.ok(mainSrc.includes("openPegawaiBulkImport: 'import'"));
  assert.ok(mainSrc.includes("switchImportSection: 'import'"));
  assert.ok(mainSrc.includes("downloadPegawaiTemplate: 'import'"));
});
