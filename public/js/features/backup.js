/**
 * Backup Database Monitoring Sertifikat (Khusus Admin):
 * Membuat snapshot terkompresi (.json.gz) dari seluruh tabel Monitoring (`public`),
 * mengunduh arsip secara aman dengan otorisasi Bearer, dan mengelola riwayat snapshot.
 */
import { api } from '../core/api.js';
import { isAdmin } from '../core/store.js';
import { registerActions } from '../core/actions.js';
import { registerView } from '../core/session.js';
import { confirmDialog, withBusy } from '../ui/modal.js';
import { toast } from '../ui/toast.js';
import { emptyRow } from '../ui/table.js';
import { esc, byId } from '../utils/html.js';

let overview = null;

function renderOverviewBody(data) {
  const counts = Object.entries(data.tables || {});
  const mid = Math.ceil(counts.length / 2);
  const left = counts.slice(0, mid);
  const right = counts.slice(mid);
  const labels = data.labels || {};
  const listHtml = (rows) => rows.map(([k, v]) => `<li><span>${esc(labels[k] || k)}</span><b>${Number(v).toLocaleString('id-ID')}</b></li>`).join('');

  return `<p class="note"><span class="status aktif">${esc(data.db_mode || 'ACTIVE')}</span> Dialect: <b>${esc(data.dialect || '-')}</b> &middot; Total cakupan saat ini: <b>${Number(data.total_rows || 0).toLocaleString('id-ID')} baris</b> pada ${counts.length} tabel Monitoring. Hash kata sandi akun disamarkan otomatis demi keamanan.</p>
    <div class="reset-grid">
      <div><h4>Tabel Master &amp; Referensi</h4><ul class="count-list">${listHtml(left)}</ul></div>
      <div><h4>Tabel Transaksi &amp; Audit</h4><ul class="count-list">${listHtml(right)}</ul></div>
    </div>
    <div class="modal-actions">
      <button type="button" class="btn btn-outline" data-action="reloadMonitoringBackups">Perbarui Statistik</button>
      <a class="btn btn-outline" style="text-decoration:none" href="/dashboard#backup" title="Buka halaman backup schema Reservasi di Control Room TDC">Backup Schema Reservasi TDC &rarr;</a>
      <button type="button" class="btn btn-outline" data-action="createMonitoringFullBackup" title="Sertakan biner PDF dalam arsip snapshot (ukuran lebih besar)">Buat Snapshot Penuh (+PDF)</button>
      <button type="button" class="btn btn-primary" data-action="createMonitoringBackup" title="Buat snapshot cepat seluruh tabel Monitoring (.json.gz)">+ Buat Backup Sekarang (.json.gz)</button>
    </div>`;
}

function renderBackupTable(backups) {
  const tbl = byId('backupDbTable');
  if (!tbl) return;
  const rows = (backups || []).map((b) => `<tr>
    <td><b>${esc(b.filename)}</b><small class="muted-block">${esc(b.format || 'Snapshot JSON')}</small></td>
    <td class="num-col">${esc(String(b.size_kb))} KB</td>
    <td class="nowrap">${esc(b.created_at)}</td>
    <td class="nowrap row-actions">
      <button type="button" class="btn btn-primary btn-sm" data-action="downloadMonitoringBackup" data-filename="${esc(b.filename)}">Unduh</button>
      <button type="button" class="btn btn-outline btn-sm" data-action="deleteMonitoringBackup" data-filename="${esc(b.filename)}">Hapus</button>
    </td>
  </tr>`).join('');
  tbl.innerHTML = `<thead><tr><th>Nama Berkas Snapshot</th><th class="num-col">Ukuran</th><th>Waktu Dibuat</th><th>Aksi</th></tr></thead><tbody>${rows || emptyRow(4, 'Belum ada snapshot backup tersimpan. Klik "Buat Backup Sekarang".')}</tbody>`;
}

export async function renderBackupView() {
  const wrap = byId('backupDbZone');
  if (!wrap) return;
  wrap.hidden = !isAdmin();
  if (!isAdmin()) return;
  const body = byId('backupDbBody');
  try {
    overview = await api.get('/api/admin/backups');
    if (body) body.innerHTML = renderOverviewBody(overview);
    renderBackupTable(overview.backups || []);
  } catch (e) {
    if (body) body.innerHTML = `<div class="callout danger">${esc(e.message)}</div>`;
  }
}

async function runCreateBackup(btn, includePdfs) {
  const label = includePdfs ? 'Mengarsipkan (+PDF)...' : 'Mencadangkan...';
  await withBusy(btn, label, async () => {
    try {
      const r = await api.post('/api/admin/backups', { include_pdfs: includePdfs }, { timeout: 120000 });
      toast.ok(r.message || 'Backup database Monitoring berhasil dibuat.', 'Backup Berhasil');
      await renderBackupView();
    } catch (e) {
      toast.err(e.message, 'Backup Gagal');
    }
  });
}

async function downloadSnapshot(btn) {
  const filename = btn.dataset.filename;
  if (!filename) return;
  await withBusy(btn, 'Mengunduh...', async () => {
    try {
      const blob = await api.blob(`/api/admin/backups/download/${encodeURIComponent(filename)}`);
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1500);
      toast.ok(`Berkas ${filename} berhasil diunduh.`, 'Unduh Backup');
    } catch (e) {
      toast.err(e.message, 'Gagal Mengunduh');
    }
  });
}

async function removeSnapshot(btn) {
  const filename = btn.dataset.filename;
  if (!filename) return;
  const ok = await confirmDialog(`Hapus berkas snapshot "${filename}" dari penyimpanan cadangan?`, {
    title: 'Hapus Backup',
    confirmText: 'Hapus',
  });
  if (!ok) return;
  await withBusy(btn, 'Menghapus...', async () => {
    try {
      await api.del(`/api/admin/backups/${encodeURIComponent(filename)}`);
      toast.ok(`Snapshot ${filename} telah dihapus.`, 'Backup Dihapus');
      await renderBackupView();
    } catch (e) {
      toast.err(e.message, 'Gagal Menghapus');
    }
  });
}

export function initBackup() {
  registerView('backupDb', renderBackupView);
  registerActions({
    reloadMonitoringBackups: renderBackupView,
    createMonitoringBackup: (btn) => runCreateBackup(btn, false),
    createMonitoringFullBackup: (btn) => runCreateBackup(btn, true),
    downloadMonitoringBackup: downloadSnapshot,
    deleteMonitoringBackup: removeSnapshot,
  });
}
