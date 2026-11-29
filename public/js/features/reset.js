/* ============================================================================
 * KATEGORI        : FRONTEND FITUR - ZONA UJI & BASELINE DEMO (ADMIN)
 * FUNGSI          : Panel administratif mode uji untuk mengosongkan data
 *                   transaksi uji atau memulihkan snapshot baseline standar.
 * CARI            : [CARI: zona uji, reset data uji, pulihkan baseline]
 * TITIK UBAH UTAMA: renderResetZone, runResetData, runRestoreBaseline, initReset
 * ============================================================================ */

/**
 * Zona Uji (Admin): Reset Data Uji.
 * Mengosongkan sertifikasi, riwayat, pelatihan, PDF, log email & pegawai tanpa akun — agar skenario
 * Bulk Import bisa diulang dari awal. Akun login & master data tetap. Hanya aktif selama mode uji.
 */
import { api } from '../core/api.js';
import { isAdmin } from '../core/store.js';
import { registerActions } from '../core/actions.js';
import { syncData } from '../core/data.js';
import { activateView, registerView } from '../core/session.js';
import { openModal, closeModal, withBusy } from '../ui/modal.js';
import { toast } from '../ui/toast.js';
import { esc, byId } from '../utils/html.js';

const LABEL = {
  sertifikasi: 'Sertifikasi aktif', riwayat_arsip: 'Riwayat / arsip', pelatihan: 'Pelatihan', berkas_pdf: 'Berkas PDF',
  log_email: 'Log email pengingat', pegawai_tanpa_akun: 'Pegawai tanpa akun login',
  akun_login: 'Akun login', pegawai_pemilik_akun: 'Pegawai pemilik akun', kode_jabatan: 'Kode jabatan',
  master_sertifikasi: 'Master sertifikasi', jejak_audit: 'Jejak audit',
};
let last = null;

const list = (obj) => Object.entries(obj || {}).map(([k, v]) => `<li><span>${esc(LABEL[k] || k)}</span><b>${v}</b></li>`).join('');

/** Muat status ketersediaan Zona Uji beserta rincian jumlah tabel yang terdampak. */
export async function renderResetZone() {
  const wrap = byId('resetZone');
  if (!wrap) return;
  wrap.hidden = !isAdmin();
  if (!isAdmin()) return;
  const body = byId('resetZoneBody');
  try {
    last = await api.get('/api/admin/reset-data');
    body.innerHTML = `<p class="note"><span class="status ${last.aktif ? 'warn' : 'history'}">${last.aktif ? 'Tersedia' : 'Nonaktif'}</span> ${esc(last.alasan)}</p>
      <div class="reset-grid"><div><h4>Akan dihapus</h4><ul class="count-list">${list(last.dihapus)}</ul></div>
        <div><h4>Tetap disimpan</h4><ul class="count-list">${list(last.disimpan)}</ul></div></div>
      <div class="modal-actions"><button type="button" class="btn btn-outline" data-action="reloadResetZone" title="Perbarui indikator jumlah data saat ini">Perbarui angka</button>
        <button type="button" class="btn btn-primary" data-action="openRestoreBaseline" ${last.aktif ? '' : 'disabled'} title="Pulihkan kondisi data terisi penuh (310 sertifikasi, 382 pegawai)">Pulihkan data standar (300+ sertifikat)…</button>
        <button type="button" class="btn btn-danger" data-action="openResetData" ${last.aktif ? '' : 'disabled'} title="Kosongkan data untuk mulai uji mandiri">Reset data uji ke nol…</button></div>`;
  } catch (e) { body.innerHTML = `<div class="callout danger">${esc(e.message)}</div>`; }
}

function openResetData() {
  if (!last || !last.aktif) return;
  const total = Object.values(last.dihapus).reduce((a, b) => a + b, 0);
  openModal(`<h3>Reset data uji</h3>
    <div class="callout danger"><b>${total} baris data akan dihapus permanen</b> (sertifikasi, riwayat, pelatihan, PDF, log email, pegawai tanpa akun).
      Akun login, master jabatan, master sertifikasi & jejak audit tetap ada.</div>
    <div class="form-grid">
      <label class="field"><span>Ketik <code>${esc(last.konfirmasi)}</code> untuk melanjutkan</span><input id="fResetKonfirmasi" autocomplete="off" spellcheck="false"></label>
      <label class="field"><span>Password Admin Anda</span><input id="fResetPassword" type="password" autocomplete="off" data-enter="runResetData"></label>
    </div>
    <div class="modal-actions"><button type="button" class="btn btn-outline" data-action="closeModal">Batal</button>
      <button type="button" class="btn btn-danger" data-action="runResetData">Hapus data uji</button></div>`, { label: 'Reset data uji' });
}

/** Kosongkan data transaksi uji setelah konfirmasi frasa dan password Admin. */
async function runResetData() {
  const konfirmasi = byId('fResetKonfirmasi').value.trim();
  const password = byId('fResetPassword').value;
  if (konfirmasi.toUpperCase() !== last.konfirmasi) return toast.warn(`Ketik "${last.konfirmasi}" persis.`);
  if (!password) return toast.warn('Masukkan password Admin Anda.');
  const btn = document.querySelector('[data-action="runResetData"].btn');
  await withBusy(btn, 'Menghapus...', async () => {
    try {
      const r = await api.post('/api/admin/reset-data', { konfirmasi, password }, { timeout: 120000 });
      closeModal();
      const n = Object.values(r.dihapus || {}).reduce((a, b) => a + b, 0);
      toast.ok(`${n} baris data uji dihapus. Silakan mulai uji dari berkas 01.`, 'Reset Selesai');
      await syncData({ silent: true });
      renderResetZone();
    } catch (e) { toast.err(e.message, 'Reset Gagal'); }
  });
}

function openRestoreBaseline() {
  if (!last || !last.aktif) return;
  openModal(`<h3>Pulihkan data uji standar</h3>
    <div class="callout info"><b>Memulihkan 310 sertifikasi aktif, 382 pegawai, 79 pelatihan, dan arsip riwayat</b> ke kondisi terisi penuh (seperti sebelum direset). Sangat cocok untuk melihat dashboard eksekutif, evaluasi kepatuhan, atau presentasi demo.</div>
    <div class="form-grid">
      <label class="field"><span>Ketik <code>${esc(last.konfirmasi)}</code> untuk melanjutkan</span><input id="fRestoreKonfirmasi" autocomplete="off" spellcheck="false"></label>
      <label class="field"><span>Password Admin Anda</span><input id="fRestorePassword" type="password" autocomplete="off" data-enter="runRestoreBaseline"></label>
    </div>
    <div class="modal-actions"><button type="button" class="btn btn-outline" data-action="closeModal">Batal</button>
      <button type="button" class="btn btn-primary" data-action="runRestoreBaseline">Pulihkan data standar</button></div>`, { label: 'Pulihkan data standar' });
}

/** Pulihkan snapshot baseline demo standar ke database mode uji. */
async function runRestoreBaseline() {
  const konfirmasi = byId('fRestoreKonfirmasi').value.trim();
  const password = byId('fRestorePassword').value;
  if (konfirmasi.toUpperCase() !== last.konfirmasi) return toast.warn(`Ketik "${last.konfirmasi}" persis.`);
  if (!password) return toast.warn('Masukkan password Admin Anda.');
  const btn = document.querySelector('[data-action="runRestoreBaseline"].btn');
  await withBusy(btn, 'Memulihkan...', async () => {
    try {
      const r = await api.post('/api/admin/restore-baseline', { konfirmasi, password }, { timeout: 120000 });
      closeModal();
      const n = r.dipulihkan?.sertifikasi || 310;
      toast.ok(`Data standar berhasil dipulihkan (${n} sertifikasi aktif, 382 pegawai). Dashboard kini terisi penuh.`, 'Pemulihan Selesai');
      await syncData({ silent: true });
      renderResetZone();
    } catch (e) { toast.err(e.message, 'Pemulihan Gagal'); }
  });
}

export function initReset() {
  registerView('zonaUji', renderResetZone);
  registerActions({ reloadResetZone: () => renderResetZone(), openResetData, runResetData, openRestoreBaseline, runRestoreBaseline });
}
