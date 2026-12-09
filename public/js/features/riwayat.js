/* ============================================================================
 * KATEGORI        : FRONTEND FITUR - RIWAYAT & ARSIP SERTIFIKASI
 * FUNGSI          : Tabel arsip periode lama hasil perpanjangan sertifikat
 *                   dengan dukungan paginasi server dan pratinjau scan lama.
 * CARI            : [CARI: riwayat sertifikasi, arsip perpanjangan, renderHistory]
 * TITIK UBAH UTAMA: paintHistoryRows, renderHistory, initRiwayat
 * ============================================================================ */

/** Riwayat & Arsip Sertifikasi (periode lama hasil perpanjangan) — data dari server. */
import { api } from '../core/api.js';
import { state, isViewer, canManage } from '../core/store.js';
import { mapRiwayat } from '../core/data.js';
import { registerActions } from '../core/actions.js';
import { registerView } from '../core/session.js';
import { paginate, pagerHtml, emptyRow } from '../ui/table.js';
import { ICON } from '../ui/icons.js';
import { esc, byId } from '../utils/html.js';
import { fmtDate, fmtDateTime } from '../utils/date.js';
import { nidDisplayHtml } from '../utils/filename.js';

let riwReqSeq = 0;

function paintHistoryRows(tbl, pg) {
  tbl.innerHTML = `<thead><tr><th>Pegawai</th><th>Sertifikasi</th><th>Nomor lama</th><th>Periode</th><th>Diarsipkan</th><th>Scan lama</th></tr></thead><tbody>${
    pg.items.length ? pg.items.map((s) => `<tr>
      <td><button type="button" class="link-cell" data-action="openPersonil" data-nid="${esc(s.nid)}" data-mode="sertifikasi"><b>${esc(s.nama)}</b><small>${nidDisplayHtml(s.nid, esc)}${s.unit ? ' · ' + esc(s.unit) : ''}</small></button></td>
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
      <td>${s.has_pdf
        ? `<button class="icon-btn pdf" title="Pratinjau arsip" aria-label="Pratinjau arsip" data-action="previewPdf" data-id="${esc(s.id)}" data-kind="riwayat">${ICON.pdf}</button>`
        : (canManage()
          ? `<button type="button" class="btn btn-outline btn-xs" title="Unggah scan arsip lama" data-action="openEditScan" data-id="${esc(s.id)}" data-kind="riwayat">Unggah scan</button>`
          : '<span class="no-scan">Tidak ada</span>')}</td>
    </tr>`).join('') : emptyRow(6, 'Belum ada arsip. Arsip terbentuk otomatis saat sertifikat diperpanjang.')}</tbody>`;
  byId('histPager').innerHTML = pagerHtml('riw', pg);
}

/** Muat dan render tabel riwayat sertifikat dengan fallback paginasi server-side. */
export async function renderHistory() {
  const tbl = byId('histSertTable');
  if (!tbl) return;
  const qRaw = (byId('histSearch')?.value || '').trim();
  const hasMoreServer = Boolean(state.pagination?.riwayat?.has_more);
  const curPage = Math.max(1, state.page.riw || 1);

  if (hasMoreServer || curPage > 1) {
    const reqId = ++riwReqSeq;
    const params = new URLSearchParams({ page: String(curPage), limit: '50' });
    if (qRaw) params.set('q', qRaw);
    try {
      const res = await api.get(`/api/riwayat?${params.toString()}`);
      if (reqId !== riwReqSeq) return;
      const items = (res.data || []).map(mapRiwayat);
      state._riwayatCache = items;
      const total = Number(res.total || 0);
      const limit = Number(res.limit || 50);
      const page = Number(res.page || curPage);
      const pages = Number(res.pages || Math.max(1, Math.ceil(total / limit)));
      state.page.riw = page;
      paintHistoryRows(tbl, {
        page, pages, total, items,
        from: total ? (page - 1) * limit + 1 : 0,
        to: Math.min(page * limit, total),
      });
      return;
    } catch (_err) {
      if (reqId !== riwReqSeq) return;
    }
  }

  const q = qRaw.toLowerCase();
  let rows = state.sertifikasi.filter((s) => s.is_history);
  if (isViewer() && state.currentUser) rows = rows.filter((s) => s.nid === state.currentUser.nid);
  if (q) rows = rows.filter((s) => `${s.nama} ${s.nid} ${s.judul} ${s.nomor_sertifikat}`.toLowerCase().includes(q));
  rows.sort((a, b) => (b.created_at || 0) - (a.created_at || 0));
  const pg = paginate(rows, curPage);
  state.page.riw = pg.page;
  paintHistoryRows(tbl, pg);
}

/** Daftarkan view history dan aksi penyegaran tabel riwayat sertifikat. */
export function initRiwayat() {
  registerView('history', renderHistory);
  registerActions({ renderHistory: () => { state.page.riw = 1; renderHistory(); } });
}
