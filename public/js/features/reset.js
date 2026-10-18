/**
 * Zona Uji (Admin): Reset Data Uji.
 * Mengosongkan sertifikasi, riwayat, pelatihan, PDF, log email & pegawai tanpa akun — agar skenario
 * Bulk Import bisa diulang dari awal. Akun login & master data tetap. Hanya aktif selama mode uji.
 */
import { api } from '../core/api.js';
import { isAdmin } from '../core/store.js';
import { registerActions } from '../core/actions.js';
import { syncData } from '../core/data.js';
import { activateView } from '../core/session.js';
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
      <div class="modal-actions"><button type="button" class="btn btn-outline" data-action="reloadResetZone">Muat ulang angka</button>
        <button type="button" class="btn btn-danger" data-action="openResetData" ${last.aktif ? '' : 'disabled'}>Reset data uji…</button></div>`;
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
      <label class="field"><span>Password Admin Anda</span><input id="fResetPassword" type="password" autocomplete="current-password" data-enter="runResetData"></label>
    </div>
    <div class="modal-actions"><button type="button" class="btn btn-outline" data-action="closeModal">Batal</button>
      <button type="button" class="btn btn-danger" data-action="runResetData">Hapus data uji</button></div>`, { label: 'Reset data uji' });
}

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

export function goToResetZone() {
  activateView('import');
  setTimeout(() => {
    const el = byId('resetZone');
    if (el) el.scrollIntoView({ behavior: 'smooth', block: 'start' });
  }, 100);
}

export function initReset() {
  registerActions({ reloadResetZone: () => renderResetZone(), openResetData, runResetData, goToResetZone });
}
