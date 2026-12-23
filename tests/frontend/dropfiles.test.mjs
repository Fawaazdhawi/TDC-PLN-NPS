import test from 'node:test';
import assert from 'node:assert/strict';

import {
  extractFilesFromDataTransfer,
  filterFilesByExtensions,
  getFileRelativePath,
} from '../../public/js/utils/dropfiles.js';

function makeFile(name, size = 10, relPath = '') {
  const f = { name, size, webkitRelativePath: relPath };
  return f;
}

function makeFileEntry(file) {
  return {
    isFile: true,
    isDirectory: false,
    name: file.name,
    file: (cb) => cb(file),
  };
}

function makeDirEntry(name, children) {
  // Simulasikan batas pagination 100 entri Chromium: kirim per chunk 40 entri
  let cursor = 0;
  return {
    isFile: false,
    isDirectory: true,
    name,
    createReader: () => ({
      readEntries: (cb) => {
        if (cursor >= children.length) {
          cb([]);
          return;
        }
        const batch = children.slice(cursor, cursor + 40);
        cursor += batch.length;
        cb(batch);
      },
    }),
  };
}

test('extractFilesFromDataTransfer menelusuri folder bersarang & pagination >100 entri', async () => {
  const manyPdfs = Array.from({ length: 125 }, (_, i) =>
    makeFileEntry(makeFile(`cert_${i + 1}.pdf`, 100 + i)),
  );
  const nested = makeDirEntry('2025', [
    makeFileEntry(makeFile('rekap.xlsx', 500)),
    makeFileEntry(makeFile('~$temp.xlsx', 10)),
    makeDirEntry('SCAN', manyPdfs),
  ]);
  const dt = {
    items: [
      {
        kind: 'file',
        webkitGetAsEntry: () => nested,
      },
    ],
    files: [],
  };

  const extracted = await extractFilesFromDataTransfer(dt);
  assert.equal(extracted.length, 127);
  assert.equal(getFileRelativePath(extracted[0]), '2025/~$temp.xlsx');
  assert.ok(extracted.some((f) => getFileRelativePath(f) === '2025/SCAN/cert_125.pdf'));
  assert.ok(extracted.some((f) => getFileRelativePath(f) === '2025/rekap.xlsx'));
});

test('extractFilesFromDataTransfer fallback ke dataTransfer.files bila webkitGetAsEntry absen', async () => {
  const dt = {
    files: [makeFile('b.xlsx'), makeFile('a.pdf')],
  };
  const extracted = await extractFilesFromDataTransfer(dt);
  assert.equal(extracted.length, 2);
  assert.equal(extracted[0].name, 'b.xlsx');
});

test('filterFilesByExtensions memfilter .xlsx/.csv dan .pdf serta membuang file temp OS', () => {
  const files = [
    makeFile('data_2.xlsx', 10, 'batch/data_2.xlsx'),
    makeFile('data_10.XLSX', 10, 'batch/data_10.XLSX'),
    makeFile('~$data_2.xlsx', 10, 'batch/~$data_2.xlsx'),
    makeFile('.DS_Store', 10, 'batch/.DS_Store'),
    makeFile('._scan.pdf', 10, 'batch/._scan.pdf'),
    makeFile('scan_a.PDF', 10, 'batch/scan_a.PDF'),
    makeFile('scan_b.pdf', 10, 'batch/scan_b.pdf'),
    makeFile('notes.txt', 10, 'batch/notes.txt'),
    makeFile('Thumbs.db', 10, 'batch/Thumbs.db'),
  ];

  const excel = filterFilesByExtensions(files, ['.xlsx', '.xlsm', '.xls', '.csv']);
  assert.deepEqual(excel.matched.map((f) => f.name), ['data_2.xlsx', 'data_10.XLSX']);
  assert.equal(excel.skippedCount, 7);

  const pdf = filterFilesByExtensions(files, ['.pdf']);
  assert.deepEqual(pdf.matched.map((f) => f.name), ['scan_a.PDF', 'scan_b.pdf']);
  assert.equal(pdf.skippedCount, 7);
});
