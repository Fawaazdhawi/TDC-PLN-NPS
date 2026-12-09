/* ============================================================================
 * KATEGORI        : FRONTEND FITUR - BACKUP & RESTORE MONITORING
 * FUNGSI          : Konsol Admin untuk membuat snapshot terkompresi (.json.gz),
 *                   unduh/hapus arsip, dan pemulihan 2-langkah Dry-Run + Step-Up.
 * CARI            : [CARI: backup database, restore database, snapshot json gz, step up restore]
 * TITIK UBAH UTAMA: renderRestoreZone, handleMonitoringRestoreFile, runExecuteMonitoringRestore, renderBackupView, initBackup
 * ============================================================================ */

/**
 * Backup & Controlled Restore Database Monitoring Sertifikat (Khusus Admin):
 * - Membuat snapshot terkompresi (.json.gz) dari seluruh tabel Monitoring (`public`)
 * - Mengunduh arsip secara aman dengan otorisasi cookie + CSRF
 * - Memulihkan snapshot (.json.gz) via alur 2-langkah: Dry-Run Preview -> Step-Up Execute
 */
import { api, apiUrl } from '../core/api.js';
import { syncData } from '../core/data.js';
import { isAdmin } from '../core/store.js';
import { registerActions } from '../core/actions.js';
import { registerView } from '../core/session.js';
import { confirmDialog, withBusy } from '../ui/modal.js';
import { toast } from '../ui/toast.js';
import { emptyRow } from '../ui/table.js';
import { esc, byId } from '../utils/html.js';

let overview = null;
const restoreState = {
  enabled: true,
  file: null,
  preview: null,
  loading: false,
  error: '',
};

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
      <a class="btn btn-outline" style="text-decoration:none" href="${esc(apiUrl('/dashboard#backup'))}" title="Buka halaman backup schema Reservasi di Control Room TDC">Backup Schema Reservasi TDC &rarr;</a>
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

/** Render dropzone pemulihan snapshot beserta panel pratinjau Dry-Run dan konfirmasi Step-Up. */
function renderRestoreZone() {
  const zone = byId('backupRestoreZone');
  if (!zone) return;
  if (!isAdmin()) {
    zone.innerHTML = '';
    return;
  }

  if (!restoreState.enabled) {
    zone.innerHTML = `
      <div class="restore-panel">
        <div class="restore-head">
          <h4>Import &amp; Pemulihan Snapshot Monitoring (.json.gz)</h4>
          <span class="status expired">Web Restore Nonaktif</span>
        </div>
        <div class="callout info">
          Pemulihan basis data via web dinonaktifkan oleh kebijakan server (<code>ALLOW_WEB_DB_RESTORE=0</code>).
          Untuk pemulihan bencana atau berkas &gt; 4 MB, gunakan CLI resmi:
          <code>.venv/bin/python scripts/restore_snapshot.py --scope monitoring --file &lt;path.json.gz&gt; --dry-run</code>
        </div>
      </div>`;
    return;
  }

  const pv = restoreState.preview;
  let previewHtml = '';

  if (restoreState.loading) {
    previewHtml = '<div class="callout info">Menganalisis arsip snapshot &amp; membandingkan baris database (Dry-Run)...</div>';
  } else if (restoreState.error) {
    previewHtml = `<div class="callout danger">${esc(restoreState.error)}</div>`;
  } else if (pv) {
    const tableRows = (pv.tables || []).map((t) => `<tr>
      <td><b>${esc(t.label || t.table)}</b><small class="muted-block">${esc(t.table)}</small></td>
      <td class="num-col">${Number(t.rows_in_file || 0).toLocaleString('id-ID')}</td>
      <td class="num-col">${Number(t.rows_in_db || 0).toLocaleString('id-ID')}</td>
      <td class="num-col">${t.protected ? '<span class="status expired">Dilindungi</span>' : `+${Number(t.to_insert || 0).toLocaleString('id-ID')}`}</td>
      <td class="num-col">${t.protected ? '0' : Number(t.to_update || 0).toLocaleString('id-ID')}</td>
      <td class="num-col">${Number(t.skipped_protected || 0).toLocaleString('id-ID')}</td>
    </tr>`).join('');

    const warns = (pv.warnings || []).map((w) => `<li>${esc(w)}</li>`).join('');
    previewHtml = `
      <div class="restore-preview-card">
        <div class="restore-preview-meta">
          <div>
            <b>Hasil Pratinjau Dry-Run:</b> ${esc(restoreState.file?.name || 'snapshot.json.gz')}
            <small class="muted-block">SHA-256: <code>${esc((pv.sha256 || '').slice(0, 24))}...</code> &middot; Total berkas: ${Number(pv.totals?.rows_in_file || 0).toLocaleString('id-ID')} baris (+${Number(pv.totals?.to_insert || 0).toLocaleString('id-ID')} baru, ${Number(pv.totals?.to_update || 0).toLocaleString('id-ID')} diperbarui)</small>
          </div>
          <button type="button" class="btn btn-outline btn-sm" data-action="clearMonitoringRestore">Ganti Berkas</button>
        </div>
        ${warns ? `<ul class="restore-warnings">${warns}</ul>` : ''}
        <div class="table-scroll-container flush">
          <table>
            <thead><tr><th>Tabel</th><th class="num-col">Di Berkas</th><th class="num-col">Di DB</th><th class="num-col">Tambah</th><th class="num-col">Perbarui</th><th class="num-col">Dilindungi</th></tr></thead>
            <tbody>${tableRows}</tbody>
          </table>
        </div>
        <div class="restore-confirm-box">
          <div class="form-grid two">
            <label class="field">
              <span>Password Admin Aktif (Step-Up Verifikasi)</span>
              <input type="password" id="monRestorePassword" autocomplete="current-password" placeholder="Masukkan password Admin Anda">
            </label>
            <label class="field">
              <span>Ketik Persis: <code>PULIHKAN DATABASE</code></span>
              <input type="text" id="monRestoreConfirm" autocomplete="off" placeholder="PULIHKAN DATABASE">
            </label>
          </div>
          <div class="modal-actions">
            <button type="button" class="btn btn-outline" data-action="clearMonitoringRestore">Batal</button>
            <button type="button" class="btn btn-danger" id="btnExecuteMonitoringRestore" data-action="executeMonitoringRestore">Jalankan Pemulihan Data</button>
          </div>
        </div>
      </div>`;
  }

  zone.innerHTML = `
    <div class="restore-panel">
      <div class="restore-head">
        <div>
          <h4>Import &amp; Pemulihan Snapshot Monitoring (.json.gz)</h4>
          <p class="note">Seret &amp; lepas berkas cadangan <code>.json.gz</code> (maks 4 MB via web; arsip &gt; 4 MB gunakan CLI <code>scripts/restore_snapshot.py</code>). Sistem otomatis membuat safety snapshot sebelum menulis &amp; melindungi <code>audit_log</code>, password hash, serta secret.</p>
        </div>
      </div>
      <input type="file" id="monitoringRestoreInput" accept=".json.gz,.gz,application/gzip" data-change="onMonitoringRestoreFileChange" hidden>
      <div id="monitoringRestoreDropzone" class="restore-dropzone" tabindex="0" role="button" data-action="pickMonitoringRestoreFile" aria-label="Pilih atau seret berkas snapshot .json.gz">
        <strong>Tarik &amp; lepaskan berkas <code>.json.gz</code> di sini</strong>
        <span class="muted">atau klik area ini untuk memilih arsip snapshot Monitoring dari komputer Anda</span>
      </div>
      ${previewHtml}
    </div>`;

  const dz = byId('monitoringRestoreDropzone');
  if (dz) {
    dz.addEventListener('dragover', (ev) => {
      ev.preventDefault();
      dz.classList.add('is-dragover');
    });
    dz.addEventListener('dragleave', (ev) => {
      ev.preventDefault();
      dz.classList.remove('is-dragover');
    });
    dz.addEventListener('drop', (ev) => {
      ev.preventDefault();
      dz.classList.remove('is-dragover');
      const f = ev.dataTransfer?.files?.[0];
      if (f) handleMonitoringRestoreFile(f);
    });
  }
}

function resetMonitoringRestoreState() {
  restoreState.file = null;
  restoreState.preview = null;
  restoreState.loading = false;
  restoreState.error = '';
  const inp = byId('monitoringRestoreInput');
  if (inp) inp.value = '';
  renderRestoreZone();
}

/** Unggah arsip .json.gz ke endpoint preview untuk validasi dan token sekali pakai. */
async function handleMonitoringRestoreFile(file) {
  if (!file) return;
  restoreState.file = file;
  restoreState.preview = null;
  restoreState.error = '';
  restoreState.loading = true;
  renderRestoreZone();

  try {
    const fd = new FormData();
    fd.append('file', file);
    const res = await api.upload('/api/admin/backups/restore/preview', fd);
    restoreState.preview = res;
    restoreState.loading = false;
    renderRestoreZone();
  } catch (err) {
    restoreState.loading = false;
    restoreState.error = err.message || 'Gagal menganalisis arsip snapshot.';
    renderRestoreZone();
  }
}

/** Eksekusi pemulihan atomik menggunakan preview_token, password Admin, dan frasa konfirmasi. */
async function runExecuteMonitoringRestore(btn) {
  if (!restoreState.file || !restoreState.preview?.preview_token) {
    toast.err('Silakan unggah berkas snapshot dan lakukan pratinjau terlebih dahulu.', 'Belum Ada Pratinjau');
    return;
  }
  const password = byId('monRestorePassword')?.value || '';
  const konfirmasi = byId('monRestoreConfirm')?.value || '';
  if (!password) {
    toast.err('Masukkan password Admin aktif untuk verifikasi step-up.', 'Password Diperlukan');
    return;
  }
  if (konfirmasi.trim().toUpperCase() !== 'PULIHKAN DATABASE') {
    toast.err('Ketik persis "PULIHKAN DATABASE" pada kolom konfirmasi.', 'Konfirmasi Salah');
    return;
  }

  await withBusy(btn, 'Memulihkan Database...', async () => {
    try {
      const fd = new FormData();
      fd.append('file', restoreState.file);
      fd.append('preview_token', restoreState.preview.preview_token);
      fd.append('password', password);
      fd.append('konfirmasi', konfirmasi);
      const res = await api.upload('/api/admin/backups/restore/execute', fd, { timeout: 120000 });
      toast.ok(res.message || 'Pemulihan database Monitoring berhasil dijalankan.', 'Restore Selesai');
      resetMonitoringRestoreState();
      await renderBackupView();
      await syncData({ silent: true });
    } catch (err) {
      toast.err(err.message || 'Pemulihan database gagal.', 'Restore Gagal');
    }
  });
}

/** Muat statistik tabel, daftar snapshot tersimpan, dan zona pemulihan Monitoring. */
export async function renderBackupView() {
  const wrap = byId('backupDbZone');
  if (!wrap) return;
  wrap.hidden = !isAdmin();
  if (!isAdmin()) return;
  const body = byId('backupDbBody');
  try {
    overview = await api.get('/api/admin/backups');
    restoreState.enabled = overview.restore_enabled !== false;
    if (body) body.innerHTML = renderOverviewBody(overview);
    renderBackupTable(overview.backups || []);
    renderRestoreZone();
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

/** Daftarkan view Backup & Restore serta aksi snapshot untuk peran Admin. */
export function initBackup() {
  registerView('backupDb', renderBackupView);
  registerActions({
    reloadMonitoringBackups: renderBackupView,
    createMonitoringBackup: (btn) => runCreateBackup(btn, false),
    createMonitoringFullBackup: (btn) => runCreateBackup(btn, true),
    downloadMonitoringBackup: downloadSnapshot,
    deleteMonitoringBackup: removeSnapshot,
    pickMonitoringRestoreFile: () => byId('monitoringRestoreInput')?.click(),
    onMonitoringRestoreFileChange: (el) => {
      const f = el?.files?.[0];
      if (f) handleMonitoringRestoreFile(f);
    },
    clearMonitoringRestore: resetMonitoringRestoreState,
    executeMonitoringRestore: runExecuteMonitoringRestore,
  });
}
