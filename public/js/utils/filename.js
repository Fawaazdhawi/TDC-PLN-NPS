/**
 * FORMAT BAKU NAMA FILE UNDUHAN (keputusan pemilik proyek, 16 Okt 2026):
 *   {NID}_{Nama}_{JudulSertifikasi}.pdf
 * Aturan identik dengan build_download_filename() di backend (services/pdf_storage_service.py):
 * huruf/angka/tanda hubung dipertahankan, karakter lain (spasi, &, titik, kurung, dll.) menjadi "_",
 * aksen dihapus, NID huruf besar, akhiran ".pdf" pada judul diabaikan.
 * Dikunci oleh unit test tests/frontend/filename.test.mjs.
 */
export function cleanFileNamePart(value) {
  return String(value ?? '')
    .normalize('NFKD').replace(/[̀-ͯ]/g, '')
    .replace(/[^\x00-\x7F]/g, '')
    .trim()
    .replace(/[^A-Za-z0-9-]+/g, '_')
    .replace(/_+/g, '_')
    .replace(/^_+|_+$/g, '');
}

export function buildFileName(nid, nama, judul) {
  const cleanJudul = cleanFileNamePart(String(judul ?? '').replace(/\.pdf$/i, ''));
  const parts = [cleanFileNamePart(nid).toUpperCase(), cleanFileNamePart(nama), cleanJudul].filter(Boolean);
  return parts.length ? `${parts.join('_')}.pdf` : 'sertifikat.pdf';
}

/** Membaca NID dari nama berkas baku (bagian sebelum garis bawah pertama). */
export function nidFromFileName(fileName) {
  const m = /^([A-Za-z0-9.-]+)_.+\.pdf$/i.exec(String(fileName ?? '').trim());
  return m ? m[1].toUpperCase() : null;
}
