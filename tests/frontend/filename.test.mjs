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
import { buildFileName, cleanFileNamePart, nidFromFileName } from '../../public/js/utils/filename.js';

const VEKTOR_BACKEND = [
  ['9924001a', 'Ahmad Dafa', 'SKT-KIT-01 Operator.pdf', '9924001A_Ahmad_Dafa_SKT-KIT-01_Operator.pdf'],
  ['9210002B', 'Sekar Ayu Ningrum', 'K3 Listrik & Kelistrikan (Level 2)', '9210002B_Sekar_Ayu_Ningrum_K3_Listrik_Kelistrikan_Level_2.pdf'],
  ['X1', 'José Müller', 'Judul/Dengan.Titik', 'X1_Jose_Muller_Judul_Dengan_Titik.pdf'],
  ['', '', '', 'sertifikat.pdf'],
  ['7701 3', '  Nama  Ganda  ', '__x__', '7701_3_Nama_Ganda_x.pdf'],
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
  assert.equal(nidFromFileName('tanpa-garis-bawah.pdf'), null);
  assert.equal(nidFromFileName('9924001A_x.docx'), null);
});
