/** Riwayat & Arsip Sertifikasi (periode lama hasil perpanjangan) — data dari server. */
import { state, isViewer } from '../core/store.js';
import { registerActions } from '../core/actions.js';
import { registerView } from '../core/session.js';
import { paginate, pagerHtml, emptyRow } from '../ui/table.js';
import { ICON } from '../ui/icons.js';
import { esc, byId } from '../utils/html.js';
import { fmtDate, fmtDateTime } from '../utils/date.js';

export function renderHistory() {
  const tbl = byId('histSertTable');
  if (!tbl) return;
  const q = (byId('histSearch')?.value || '').trim().toLowerCase();
  let rows = state.sertifikasi.filter((s) => s.is_history);
  if (isViewer() && state.currentUser) rows = rows.filter((s) => s.nid === state.currentUser.nid);
  if (q) rows = rows.filter((s) => `${s.nama} ${s.nid} ${s.judul} ${s.nomor_sertifikat}`.toLowerCase().includes(q));
  rows.sort((a, b) => (b.created_at || 0) - (a.created_at || 0));
  const pg = paginate(rows, state.page.riw);
  state.page.riw = pg.page;
  tbl.innerHTML = `<thead><tr><th>Pegawai</th><th>Sertifikasi</th><th>Nomor lama</th><th>Periode</th><th>Diarsipkan</th><th>Scan lama</th></tr></thead><tbody>${
    pg.items.length ? pg.items.map((s) => `<tr>
      <td><button type="button" class="link-cell" data-action="openPersonil" data-nid="${esc(s.nid)}" data-mode="sertifikasi"><b>${esc(s.nama)}</b><small>${esc(s.nid)}${s.unit ? ' · ' + esc(s.unit) : ''}</small></button></td>
      <td>
        <div style="display:flex; align-items:center; gap:6px; flex-wrap:wrap; margin-bottom:2px;">
          <span><b>${esc(s.judul)}</b></span>
          ${s.resource_code ? `<span class="badge-rc" title="Resource Code: ${esc(s.resource_code)}">${esc(s.resource_code)}</span>` : ''}
          ${s.level_skp ? `<span class="badge-lvl" title="Jenjang SKP: ${esc(s.level_skp)}">${esc(s.level_skp)}</span>` : ''}
        </div>
        <small class="muted-block">${s.perpanjangan_ke ? `Periode perpanjangan ke-${s.perpanjangan_ke}` : 'Periode awal'}${s.peran_skp ? ` · ${esc(s.peran_skp)}` : ''}</small>
      </td>
      <td><code>${esc(s.nomor_sertifikat)}</code></td><td class="nowrap">${fmtDate(s.tanggal_kegiatan)} – ${fmtDate(s.tanggal_berlaku)}</td>
      <td class="nowrap">${fmtDateTime(s.created_at)}</td>
      <td>${s.has_pdf ? `<button class="icon-btn pdf" title="Pratinjau arsip" aria-label="Pratinjau arsip" data-action="previewPdf" data-id="${esc(s.id)}" data-kind="sertifikasi">${ICON.pdf}</button>` : '<span class="no-scan">Tidak ada</span>'}</td>
    </tr>`).join('') : emptyRow(6, 'Belum ada arsip. Arsip terbentuk otomatis saat sertifikat diperpanjang.')}</tbody>`;
  byId('histPager').innerHTML = pagerHtml('riw', pg);
}

export function initRiwayat() {
  registerView('history', renderHistory);
  registerActions({ renderHistory: () => { state.page.riw = 1; renderHistory(); } });
}
