/* ============================================================================
 * KATEGORI        : FRONTEND UTILS - PENAMAAN BERKAS SERTIFIKAT
 * FUNGSI          : Normalisasi dan pembentukan nama berkas PDF baku selaras
 *                   dengan backend (NID_Nama_JudulSertifikasi.pdf) serta ekstraksi NID.
 * CARI            : [CARI: format nama file pdf, buildFileName, nidFromFileName]
 * TITIK UBAH UTAMA: cleanFileNamePart, buildFileName, nidFromFileName
 * ============================================================================ */

/**
 * FORMAT BAKU NAMA FILE UNDUHAN (keputusan pemilik proyek, 16 Okt 2026):
 *   {NID}_{Nama}_{JudulSertifikasi}.pdf
 * Aturan identik dengan build_download_filename() di backend (services/pdf_storage_service.py):
 * huruf/angka/tanda hubung dipertahankan, karakter lain (spasi, &, titik, kurung, dll.) menjadi "_",
 * aksen dihapus, NID huruf besar, akhiran ".pdf" pada judul diabaikan.
 * Dikunci oleh unit test tests/frontend/filename.test.mjs.
 */
/** Bersihkan bagian nama berkas dari aksen, spasi, dan karakter non-alfanumerik. */
export function cleanFileNamePart(value) {
  return String(value ?? '')
    .normalize('NFKD').replace(/[̀-ͯ]/g, '')
    .replace(/[^\x00-\x7F]/g, '')
    .trim()
    .replace(/[^A-Za-z0-9-]+/g, '_')
    .replace(/_+/g, '_')
    .replace(/^_+|_+$/g, '');
}

export const SYNTHETIC_NID_PREFIX = 'NON-NID-';

const MISSING_NID_TOKENS = new Set([
  '', '-', '--', 'NONE', 'NULL', 'N/A', 'NA', 'TIDAK ADA',
  'NON-NID', 'NON_NID', 'NONNID', 'TANPA NID', 'TANPA-NID', 'TANPA_NID',
  'NO NID', 'NO-NID', 'NO_NID',
]);

/** True bila NID merupakan synthetic key NON-NID-* atau penanda tanpa NID. */
export function isSyntheticNid(nid) {
  const s = String(nid ?? '').trim().toUpperCase();
  return Boolean(s && (s.startsWith(SYNTHETIC_NID_PREFIX) || s === 'NON-NID' || s === 'NON_NID' || s === 'NONNID'));
}

/** True bila email merupakan placeholder domain .invalid / @no-email.invalid. */
export function isPlaceholderEmail(email) {
  const s = String(email ?? '').trim().toLowerCase();
  return Boolean(s && (s.endsWith('@no-email.invalid') || s.endsWith('.invalid')));
}

/** Tampilkan '-' (atau fallback) untuk synthetic/missing NID, dan NID uppercase bila resmi. */
export function formatNidDisplay(nid, fallback = '-') {
  const s = String(nid ?? '').trim().toUpperCase();
  if (!s || MISSING_NID_TOKENS.has(s) || isSyntheticNid(s)) return fallback;
  return s;
}

/** Tampilkan '-' (atau fallback) untuk email placeholder .invalid atau kosong. */
export function formatEmailDisplay(email, fallback = '-') {
  const raw = String(email ?? '').trim();
  if (!raw || MISSING_NID_TOKENS.has(raw.toUpperCase()) || isPlaceholderEmail(raw)) return fallback;
  const atIdx = raw.indexOf('@');
  if (atIdx < 0) return raw.toLowerCase();
  const local = raw.slice(0, atIdx).trim();
  const dom = raw.slice(atIdx + 1).trim().toLowerCase();
  if (dom === 'pln-npservices.com' && /^[A-Za-z0-9_-]+$/.test(local) && /\d/.test(local)) {
    return `${local.toUpperCase()}@${dom}`;
  }
  return `${local.toLowerCase()}@${dom}`;
}

/** Bentuk email bawaan `<UPPERCASE_NID>@pln-npservices.com` (kosong untuk NON-NID / kosong). */
export function buildDefaultCorpEmail(nid, domain = 'pln-npservices.com') {
  const clean = String(nid ?? '').trim().toUpperCase();
  if (!clean || MISSING_NID_TOKENS.has(clean) || isSyntheticNid(clean)) return '';
  const safe = clean.replace(/[^A-Z0-9._-]+/g, '');
  if (!safe) return '';
  return `${safe}@${String(domain || 'pln-npservices.com').trim().toLowerCase()}`;
}

/** Format HTML aman untuk tampilan NID di tabel/kartu (menampilkan badge Tanpa NID untuk synthetic key). */
export function nidDisplayHtml(nid, escFn) {
  const e = escFn || ((v) => String(v ?? ''));
  const s = String(nid ?? '').trim().toUpperCase();
  if (!s || MISSING_NID_TOKENS.has(s) || isSyntheticNid(s)) {
    return '- <span class="badge-non-nid" title="Pegawai internal tanpa NID resmi">Tanpa NID</span>';
  }
  return e(s);
}

/** Susun nama berkas unduhan baku "{NID}_{Nama}_{Judul}.pdf" (atau "{Nama}_{Judul}.pdf" bila Tanpa NID). */
export function buildFileName(nid, nama, judul) {
  const cleanJudul = cleanFileNamePart(String(judul ?? '').replace(/\.pdf$/i, ''));
  const rawNid = String(nid ?? '').trim().toUpperCase();
  const cleanNid = (!rawNid || MISSING_NID_TOKENS.has(rawNid) || isSyntheticNid(rawNid))
    ? ''
    : cleanFileNamePart(nid).toUpperCase();
  const parts = [cleanNid, cleanFileNamePart(nama), cleanJudul].filter(Boolean);
  return parts.length ? `${parts.join('_')}.pdf` : 'sertifikat.pdf';
}

/** Membaca NID dari nama berkas baku (mengembalikan null bila tanpa NID / NON-NID). */
export function nidFromFileName(fileName) {
  const m = /^([A-Za-z0-9.-]+)_.+\.pdf$/i.exec(String(fileName ?? '').trim());
  if (!m) return null;
  const head = m[1].toUpperCase();
  return isSyntheticNid(head) ? null : head;
}
