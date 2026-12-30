/* ============================================================================
 * KATEGORI        : TESTING - FRONTEND FORMAT NAMA BERKAS PDF (NODE)
 * FUNGSI          : Pengujian unit penamaan berkas sertifikat PDF baku, sanitasi
 *                   path traversal, dan ekstraksi NID agar identik dengan backend.
 * CARI            : [CARI: unit test nama file, buildFileName, cleanFileNamePart, nidFromFileName]
 * TITIK UBAH UTAMA: VEKTOR_BACKEND, buildFileName, cleanFileNamePart, nidFromFileName
 * ============================================================================ */

// Unit test format nama berkas baku {NID}_{Nama}_{Judul}.pdf — vektor uji dihasilkan dari
// services/pdf_storage_service.build_download_filename (backend) agar frontend & backend identik.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  buildDefaultCorpEmail,
  buildFileName,
  cleanFileNamePart,
  formatEmailDisplay,
  formatNidDisplay,
  isPlaceholderEmail,
  isSyntheticNid,
  nidDisplayHtml,
  nidFromFileName,
} from '../../public/js/utils/filename.js';

const VEKTOR_BACKEND = [
  ['9924001a', 'Ahmad Dafa', 'SKT-KIT-01 Operator.pdf', '9924001A_Ahmad_Dafa_SKT-KIT-01_Operator.pdf'],
  ['9210002B', 'Sekar Ayu Ningrum', 'K3 Listrik & Kelistrikan (Level 2)', '9210002B_Sekar_Ayu_Ningrum_K3_Listrik_Kelistrikan_Level_2.pdf'],
  ['X1', 'José Müller', 'Judul/Dengan.Titik', 'X1_Jose_Muller_Judul_Dengan_Titik.pdf'],
  ['', '', '', 'sertifikat.pdf'],
  ['7701 3', '  Nama  Ganda  ', '__x__', '7701_3_Nama_Ganda_x.pdf'],
  ['NON-NID-A1B2C3D4E5F6', 'Agus Salim', 'Ahli K3 Umum', 'Agus_Salim_Ahli_K3_Umum.pdf'],
  ['NON-NID', 'Dewi Lestari', 'Pelatihan DCS.pdf', 'Dewi_Lestari_Pelatihan_DCS.pdf'],
  ['-', 'Rina Wijaya', 'K3 Listrik', 'Rina_Wijaya_K3_Listrik.pdf'],
];

test('buildFileName identik dengan backend', () => {
  for (const [nid, nama, judul, expected] of VEKTOR_BACKEND) assert.equal(buildFileName(nid, nama, judul), expected);
});

test('cleanFileNamePart membuang karakter tidak aman', () => {
  assert.equal(cleanFileNamePart('a/b\\c:d*e?f"g<h>i|j'), 'a_b_c_d_e_f_g_h_i_j');
  assert.equal(cleanFileNamePart('../../etc/passwd'), 'etc_passwd');
  assert.equal(cleanFileNamePart(null), '');
});

test('nidFromFileName membaca NID dari nama berkas', () => {
  assert.equal(nidFromFileName('9924001a_Ahmad_Dafa_SKT.pdf'), '9924001A');
  assert.equal(nidFromFileName('NON-NID-A1B2C3D4E5F6_Agus_Salim_K3.pdf'), null);
  assert.equal(nidFromFileName('NON-NID_Agus_Salim_K3.pdf'), null);
  assert.equal(nidFromFileName('tanpa-garis-bawah.pdf'), null);
  assert.equal(nidFromFileName('9924001A_x.docx'), null);
});

test('helper NON-NID dan placeholder email bekerja konsisten', () => {
  assert.equal(isSyntheticNid('NON-NID-A1B2C3D4E5F6'), true);
  assert.equal(isSyntheticNid('non-nid'), true);
  assert.equal(isSyntheticNid('9510004D'), false);
  assert.equal(isPlaceholderEmail('non-nid.a1b2c3d4e5f6@no-email.invalid'), true);
  assert.equal(isPlaceholderEmail('budi@plnnusantarapower.co.id'), false);
  assert.equal(formatNidDisplay('NON-NID-A1B2C3D4E5F6'), '-');
  assert.equal(formatNidDisplay('9510004d'), '9510004D');
  assert.equal(formatEmailDisplay('non-nid.a1b2c3d4e5f6@no-email.invalid'), '-');
  assert.equal(formatEmailDisplay('Budi@PLN.co.id'), 'budi@pln.co.id');
  assert.equal(formatEmailDisplay('9210002b@pln-npservices.com'), '9210002B@pln-npservices.com');
  assert.equal(buildDefaultCorpEmail('9210002b'), '9210002B@pln-npservices.com');
  assert.equal(buildDefaultCorpEmail('NON-NID-A1B2C3D4E5F6'), '');
  assert.equal(buildDefaultCorpEmail(''), '');
  assert.match(nidDisplayHtml('NON-NID-A1B2C3D4E5F6', (s) => s), /Tanpa NID/);
  assert.equal(nidDisplayHtml('9510004d', (s) => s), '9510004D');
});
