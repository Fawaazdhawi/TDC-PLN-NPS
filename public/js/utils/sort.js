/* ============================================================================
 * KATEGORI        : FRONTEND UTILS - URUTAN AKTIF-SENTRIS & ARSIP 3 TAHUN
 * FUNGSI          : Comparator urutan sertifikat (Always Active -> Aktif ->
 *                   Segera Berakhir -> Expired) dan evaluasi arsip > 3 tahun.
 * CARI            : [CARI: sort aktif sentris, arsip 3 tahun, compareActiveFirst]
 * TITIK UBAH UTAMA: statusRank, compareActiveFirst, isArchivedExpired
 * ============================================================================ */

import { addYears, parseDateOnly, todayWib } from './date.js';

const RANK = {
  ALWAYS_ACTIVE: 0,
  AKTIF: 1,
  WARNING: 2,
  EXPIRED: 3,
};

/** Peringkat urutan status aktif-sentris (semakin kecil semakin prioritas). */
export function statusRank(status) {
  return Object.prototype.hasOwnProperty.call(RANK, status) ? RANK[status] : 4;
}

/**
 * Urutkan sertifikat dengan prioritas aktif-sentris:
 * Always Active -> Aktif (sisa terlama dulu) -> Warning (paling mendesak dulu) -> Expired (terbaru lewat dulu).
 */
export function compareActiveFirst(a, b) {
  const rA = statusRank(a?.status);
  const rB = statusRank(b?.status);
  if (rA !== rB) return rA - rB;
  if (rA === 0) return String(a?.judul || '').localeCompare(String(b?.judul || ''), 'id');
  if (rA === 1) return (b?.sisa_hari ?? -999999) - (a?.sisa_hari ?? -999999);
  if (rA === 2) return (a?.sisa_hari ?? 999999) - (b?.sisa_hari ?? 999999);
  if (rA === 3) return (b?.sisa_hari ?? -999999) - (a?.sisa_hari ?? -999999);
  return String(a?.judul || '').localeCompare(String(b?.judul || ''), 'id');
}

/** True bila sertifikat bukan permanen dan telah melewati masa kedaluwarsa lebih dari 3 tahun. */
export function isArchivedExpired(cert, refDate = todayWib()) {
  if (!cert || cert.is_permanent) return false;
  if (cert.is_archived_expired === true) return true;
  const exp = parseDateOnly(cert.tanggal_berlaku);
  if (!exp || exp.getFullYear() >= 9999) return false;
  const base = refDate instanceof Date
    ? new Date(refDate.getFullYear(), refDate.getMonth(), refDate.getDate())
    : todayWib();
  const cutoff = addYears(base, -3);
  return exp < cutoff;
}
