import test from 'node:test';
import assert from 'node:assert/strict';

import { compareActiveFirst, isArchivedExpired, statusRank } from '../../public/js/utils/sort.js';

test('statusRank prioritizes ALWAYS_ACTIVE -> AKTIF -> WARNING -> EXPIRED', () => {
  assert.ok(statusRank('ALWAYS_ACTIVE') < statusRank('AKTIF'));
  assert.ok(statusRank('AKTIF') < statusRank('WARNING'));
  assert.ok(statusRank('WARNING') < statusRank('EXPIRED'));
});

test('compareActiveFirst puts active certs at top and expired at bottom', () => {
  const input = [
    { judul: 'Exp Lama', status: 'EXPIRED', sisa_hari: -500 },
    { judul: 'Warn 30', status: 'WARNING', sisa_hari: 30 },
    { judul: 'Tetap', status: 'ALWAYS_ACTIVE', sisa_hari: null },
    { judul: 'Aktif 200', status: 'AKTIF', sisa_hari: 200 },
    { judul: 'Exp Baru', status: 'EXPIRED', sisa_hari: -10 },
    { judul: 'Warn 5', status: 'WARNING', sisa_hari: 5 },
    { judul: 'Aktif 400', status: 'AKTIF', sisa_hari: 400 },
  ];
  const sorted = input.slice().sort(compareActiveFirst).map((x) => x.judul);
  assert.deepEqual(sorted, [
    'Tetap',
    'Aktif 400',
    'Aktif 200',
    'Warn 5',
    'Warn 30',
    'Exp Baru',
    'Exp Lama',
  ]);
});

test('isArchivedExpired checks strict > 3 years cutoff and handles leap year & permanent', () => {
  const ref = new Date(2026, 11, 15); // 2026-12-15
  assert.equal(isArchivedExpired({ is_permanent: true, tanggal_berlaku: new Date(2015, 0, 1) }, ref), false);
  assert.equal(isArchivedExpired({ is_permanent: false, tanggal_berlaku: null }, ref), false);
  assert.equal(isArchivedExpired({ is_permanent: false, tanggal_berlaku: new Date(2023, 11, 15) }, ref), false);
  assert.equal(isArchivedExpired({ is_permanent: false, tanggal_berlaku: new Date(2023, 11, 14) }, ref), true);

  const leapRef = new Date(2024, 1, 29); // 2024-02-29 -> cutoff 2021-02-28
  assert.equal(isArchivedExpired({ is_permanent: false, tanggal_berlaku: new Date(2021, 1, 28) }, leapRef), false);
  assert.equal(isArchivedExpired({ is_permanent: false, tanggal_berlaku: new Date(2021, 1, 27) }, leapRef), true);
});
