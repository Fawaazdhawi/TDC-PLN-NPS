/* ============================================================================
 * KATEGORI        : FRONTEND UTILS - TANGGAL WIB & STATUS MASA BERLAKU
 * FUNGSI          : Perhitungan tanggal WIB, parsing timestamp UTC server, sisa
 *                   hari kedaluwarsa (ambang 60 hari), dan pemformatan tanggal ID.
 * CARI            : [CARI: tanggal wib, status kedaluwarsa, warning 60 hari, format tanggal]
 * TITIK UBAH UTAMA: WARNING_DAYS, todayWib, parseDateOnly, parseTimestamp, daysUntil, statusFromDays, fmtDate, fmtDateTime
 * ============================================================================ */

/** Utilitas tanggal & status masa berlaku (selaras dengan backend: zona WIB, ambang 60 hari). */
export const WARNING_DAYS = 60;
const MS_DAY = 86400000;

/** Tanggal hari ini (WIB) sebagai Date pukul 00:00 waktu lokal komponen tanggalnya. */
export function todayWib(now = new Date()) {
  const parts = new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Jakarta', year: 'numeric', month: '2-digit', day: '2-digit' })
    .format(now).split('-').map(Number);
  return new Date(parts[0], parts[1] - 1, parts[2]);
}

/** Parse 'YYYY-MM-DD' (tanggal saja) tanpa pergeseran zona waktu. */
export function parseDateOnly(s) {
  if (!s) return null;
  if (s instanceof Date) return new Date(s.getFullYear(), s.getMonth(), s.getDate());
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(s));
  if (!m) return null;
  return new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3]));
}

/** Parse timestamp server (UTC) menjadi Date. Menangani format berakhiran 'Z' maupun naive UTC ISO/SQL string. */
export function parseTimestamp(s) {
  if (!s) return null;
  if (s instanceof Date) return Number.isNaN(s.getTime()) ? null : s;
  let str = String(s).trim();
  // Bila format datetime belum memiliki zona waktu ('Z' atau offset '+/-HH:mm'),
  // tambahkan 'Z' karena kolom TIMESTAMP di database disimpan dalam UTC tanpa zona.
  if (/^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(:\d{2}(\.\d+)?)?$/.test(str)) {
    str = str.replace(' ', 'T') + 'Z';
  }
  const d = new Date(str);
  return Number.isNaN(d.getTime()) ? null : d;
}

/** Hitung selisih hari antara tanggal target dengan hari ini (WIB). */
export function daysUntil(dateOnly, today = todayWib()) {
  const d = parseDateOnly(dateOnly);
  if (!d) return null;
  return Math.round((d - today) / MS_DAY);
}

/** Status sama persis dengan server: EXPIRED (<0), WARNING (0–60), AKTIF (>60). */
export function statusFromDays(sisa) {
  if (sisa === null || sisa === undefined) return 'AKTIF';
  if (sisa < 0) return 'EXPIRED';
  if (sisa <= WARNING_DAYS) return 'WARNING';
  return 'AKTIF';
}

export const STATUS_LABEL = { AKTIF: 'Aktif', WARNING: 'Akan Expired', EXPIRED: 'Expired', HISTORY: 'Riwayat' };
export const STATUS_CLASS = { AKTIF: 'aktif', WARNING: 'warn', EXPIRED: 'expired', HISTORY: 'history' };

/** Tambah sejumlah tahun kalender dengan penyesuaian tahun kabisat (29 Feb). */
export function addYears(d, years) {
  const n = new Date(d);
  const month = n.getMonth();
  n.setFullYear(n.getFullYear() + years);
  if (n.getMonth() !== month) n.setDate(0); // 29 Feb -> 28 Feb
  return n;
}

export function toIsoDate(d) {
  if (!d) return '';
  const x = d instanceof Date ? d : parseDateOnly(d);
  if (!x) return '';
  const p = (n) => String(n).padStart(2, '0');
  return `${x.getFullYear()}-${p(x.getMonth() + 1)}-${p(x.getDate())}`;
}

const fmtD = new Intl.DateTimeFormat('id-ID', { day: '2-digit', month: 'short', year: 'numeric' });
const fmtDT = new Intl.DateTimeFormat('id-ID', { day: '2-digit', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit', timeZone: 'Asia/Jakarta' });

export function fmtDate(d) {
  const x = d instanceof Date ? d : parseDateOnly(d);
  return x ? fmtD.format(x) : '-';
}
export function fmtDateTime(d) {
  const x = d instanceof Date ? d : parseTimestamp(d);
  return x ? `${fmtDT.format(x)} WIB` : '-';
}
