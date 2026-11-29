/* ============================================================================
 * KATEGORI        : TESTING - FRONTEND UTILITAS TANGGAL WIB (NODE)
 * FUNGSI          : Pengujian unit helper tanggal zona WIB (todayWib, parseDateOnly,
 *                   daysUntil, statusFromDays, addYears, fmtDateTime) agar selaras server.
 * CARI            : [CARI: unit test tanggal, zona WIB, statusFromDays, addYears kabisat, fmtDateTime]
 * TITIK UBAH UTAMA: todayWib, parseDateOnly, daysUntil, statusFromDays, addYears
 * ============================================================================ */

// Unit test utilitas tanggal: zona WIB & ambang status sama dengan server (EXPIRED <0, WARNING 0–60, AKTIF >60).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { todayWib, parseDateOnly, daysUntil, statusFromDays, addYears, toIsoDate } from '../../public/js/utils/date.js';

test('todayWib memakai tanggal Asia/Jakarta, bukan UTC', () => {
  // 17:30 UTC = 00:30 WIB keesokan harinya
  assert.equal(toIsoDate(todayWib(new Date('2026-10-16T17:30:00Z'))), '2026-10-17');
  assert.equal(toIsoDate(todayWib(new Date('2026-10-16T16:59:00Z'))), '2026-10-16');
});

test('parseDateOnly tidak bergeser zona waktu', () => {
  assert.equal(toIsoDate(parseDateOnly('2027-01-31')), '2027-01-31');
  assert.equal(parseDateOnly('bukan tanggal'), null);
  assert.equal(parseDateOnly(''), null);
});

test('daysUntil & statusFromDays mengikuti ambang server', () => {
  const today = parseDateOnly('2026-10-16');
  assert.equal(daysUntil('2026-10-16', today), 0);
  assert.equal(daysUntil('2026-10-15', today), -1);
  assert.equal(daysUntil('2026-12-15', today), 60);
  assert.equal(statusFromDays(-1), 'EXPIRED');
  assert.equal(statusFromDays(0), 'WARNING');
  assert.equal(statusFromDays(60), 'WARNING');
  assert.equal(statusFromDays(61), 'AKTIF');
  assert.equal(statusFromDays(null), 'AKTIF');
});

test('addYears menangani 29 Februari', () => {
  assert.equal(toIsoDate(addYears(parseDateOnly('2024-02-29'), 3)), '2027-02-28');
  assert.equal(toIsoDate(addYears(parseDateOnly('2024-02-29'), 4)), '2028-02-29');
  assert.equal(toIsoDate(addYears(parseDateOnly('2026-10-16'), 5)), '2031-10-16');
});

test('parseTimestamp dan fmtDateTime mengonversi waktu UTC ke WIB (+7 jam)', async () => {
  const { fmtDateTime, parseTimestamp } = await import('../../public/js/utils/date.js');
  // Format standar dengan akhiran Z
  assert.equal(fmtDateTime('2026-10-19T01:38:00Z'), '19 Okt 2026, 08.38 WIB');
  // Format ISO tanpa Z (naive UTC dari kolom TIMESTAMP)
  assert.equal(fmtDateTime('2026-10-19T01:38:00'), '19 Okt 2026, 08.38 WIB');
  // Format SQL tanpa Z
  assert.equal(fmtDateTime('2026-10-19 01:38:00'), '19 Okt 2026, 08.38 WIB');
  // Nilai kosong / null
  assert.equal(fmtDateTime(null), '-');
  assert.equal(fmtDateTime(''), '-');
});
