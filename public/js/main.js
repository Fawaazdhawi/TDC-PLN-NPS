/**
 * Titik masuk aplikasi (ES module, tanpa bundler).
 * Seluruh interaksi memakai delegasi event data-* (tanpa onclick inline).
 */
import { installDelegation, registerActions } from './core/actions.js';
import { installModal } from './ui/modal.js';
import { initPlnGridCanvas } from './ui/grid_field.js';
import { initSession, restoreSession, renderCurrent } from './core/session.js';
import { onDataChanged, state } from './core/store.js';
import { installAutoSync } from './core/data.js';
import { initDashboard } from './features/dashboard.js';
import { initPdf } from './features/pdf.js';
import { initSertifikasi, renderSertTable } from './features/sertifikasi.js';
import { initPelatihan, renderLatTable } from './features/pelatihan.js';
import { initRiwayat, renderHistory } from './features/riwayat.js';
import { initPegawai, renderPegTable } from './features/pegawai.js';
import { initImporter } from './features/importer.js';
import { initEmail, gotoAuditPage } from './features/email.js';
import { initAudit, gotoSertAuditPage } from './features/audit.js';
import { initJabatan } from './features/jabatan.js';
import { initUsers, renderUsers } from './features/users.js';
import { initPribadi } from './features/pribadi.js';
import { initReset } from './features/reset.js';
import { initBackup } from './features/backup.js';
import { initSertifikatEksternal } from './features/sertifikat_eksternal.js';
import { byId } from './utils/html.js';

const PAGERS = { sert: renderSertTable, lat: renderLatTable, peg: renderPegTable, riw: renderHistory, user: renderUsers };

function boot() {
  initPlnGridCanvas();
  installDelegation(document);
  installModal();
  initSession();
  initDashboard();
  initPdf();
  initSertifikasi();
  initPelatihan();
  initRiwayat();
  initPegawai();
  initImporter();
  initEmail();
  initAudit();
  initJabatan();
  initUsers();
  initPribadi();
  initReset();
  initBackup();
  initSertifikatEksternal();
  registerActions({
    gotoPage: (el) => {
      const key = el.dataset.pager; const page = Number(el.dataset.page) || 1;
      if (key === 'audit') { gotoAuditPage(page); return; }
      if (key === 'fullAudit' || key === 'sertAudit') { gotoSertAuditPage(page); return; }
      if (!PAGERS[key]) return;
      state.page[key] = page;
      PAGERS[key]();
      const tbl = el.closest('.panel, .view');
      if (tbl) tbl.scrollIntoView({ block: 'start', behavior: 'smooth' });
    },
  });
  onDataChanged(renderCurrent);
  installAutoSync();
  restoreSession().finally(() => {
    document.body.classList.add('ready');
    if (!state.currentUser) byId('loginNid')?.focus();
  });
}

if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot); else boot();
