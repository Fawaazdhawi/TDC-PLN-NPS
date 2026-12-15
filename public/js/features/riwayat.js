/* ============================================================================
 * KATEGORI        : FRONTEND FITUR - RIWAYAT & ARSIP SERTIFIKASI
 * FUNGSI          : Tabel arsip periode lama hasil perpanjangan sertifikat
 *                   dengan dukungan paginasi server dan pratinjau scan lama.
 * CARI            : [CARI: riwayat sertifikasi, arsip perpanjangan, renderHistory]
 * TITIK UBAH UTAMA: paintHistoryRows, renderHistory, initRiwayat
 * ============================================================================ */

/** Riwayat & Arsip Sertifikasi (arsip kedaluwarsa > 3 tahun & riwayat perpanjangan) — data dari server. */
import { api } from '../core/api.js';
import { state, isViewer, canManage } from '../core/store.js';
import { mapRiwayat, mapSertifikasi } from '../core/data.js';
import { registerActions } from '../core/actions.js';
import { registerView } from '../core/session.js';
import { paginate, pagerHtml, emptyRow } from '../ui/table.js';
import { statusPill, sisaBar } from '../ui/charts.js';
import { ICON } from '../ui/icons.js';
import { esc, byId } from '../utils/html.js';
import { fmtDate, fmtDateTime } from '../utils/date.js';
import { isArchivedExpired } from '../utils/sort.js';
import { nidDisplayHtml } from '../utils/filename.js';

let riwReqSeq = 0;

function mergeSertCache(items) {
  if (!items.length) return;
  const existing = new Set(state.sertifikasi.map((x) => x.id));
  const extra = items.filter((x) => !existing.has(x.id));
  if (extra.length) state.sertifikasi.push(...extra);
}

function updateHistorySubTabs(activeTab, archivedTotal = null, riwayatTotal = null) {
  const bArch = byId('histTabArchived');
  const bRiw = byId('histTabRiwayat');
  if (bArch) bArch.classList.toggle('active', activeTab === 'archived_expired');
  if (bRiw) bRiw.classList.toggle('active', activeTab === 'riwayat');
  const cArch = byId('histArchivedCount');
  const cRiw = byId('histRiwayatCount');
  if (cArch) {
    const val = archivedTotal !== null ? archivedTotal : state.dashboard?.archived_expired_count;
    cArch.textContent = Number.isFinite(Number(val)) ? `(${val})` : '';
  }
  if (cRiw) {
    const val = riwayatTotal !== null ? riwayatTotal : state.pagination?.riwayat?.total;
    cRiw.textContent = Number.isFinite(Number(val)) ? `(${val})` : '';
  }
}

function paintArchivedExpiredRows(tbl, pg) {
  tbl.innerHTML = `<thead><tr><th>Pegawai</th><th>Sertifikasi</th><th>Lembaga</th><th>Terbit – Berlaku s/d</th><th>Lewat</th><th>Status</th><th>Scan</th></tr></thead><tbody>${
    pg.items.length ? pg.items.map((s) => `<tr>
      <td><button type="button" class="link-cell" data-action="openPersonil" data-nid="${esc(s.nid)}" data-mode="sertifikasi"><b>${esc(s.nama)}</b><small>${nidDisplayHtml(s.nid, esc)}${s.unit ? ' · ' + esc(s.unit) : ''}</small></button></td>
      <td>
        <div style="display:flex; align-items:center; gap:6px; flex-wrap:wrap; margin-bottom:2px;">
          <span><b>${esc(s.judul)}</b></span>
          ${s.resource_code ? `<span class="badge-rc">${esc(s.resource_code)}</span>` : ''}
          ${s.level_skp ? `<span class="badge-lvl">${esc(s.level_skp)}</span>` : ''}
        </div>
        <small class="muted-block">${esc(s.kode_sertifikasi || '-')} · ${esc(s.nomor_sertifikat || '-')}</small>
      </td>
      <td>${esc(s.provider)}</td>
      <td class="nowrap">${fmtDate(s.tanggal_kegiatan)} – ${fmtDate(s.tanggal_berlaku)}</td>
      <td>${sisaBar(s.sisa_hari)}</td>
      <td>${statusPill(s.status)}</td>
      <td>${s.has_pdf
        ? `<button class="icon-btn pdf" title="Pratinjau arsip" aria-label="Pratinjau arsip" data-action="previewPdf" data-id="${esc(s.id)}" data-kind="sertifikasi">${ICON.pdf}</button>`
        : '<span class="no-scan">Tidak ada</span>'}</td>
    </tr>`).join('') : emptyRow(7, 'Tidak ada sertifikat kedaluwarsa lebih dari 3 tahun.')}</tbody>`;
  byId('histPager').innerHTML = pagerHtml('riw', pg);
}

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

/** Muat dan render tabel arsip (>3 tahun expired atau riwayat perpanjangan) dengan paginasi server. */
export async function renderHistory() {
  const tbl = byId('histSertTable');
  if (!tbl) return;
  const activeTab = state.historyTab || 'archived_expired';
  const qRaw = (byId('histSearch')?.value || '').trim();
  const curPage = Math.max(1, state.page.riw || 1);
  updateHistorySubTabs(activeTab);

  if (activeTab === 'archived_expired') {
    const hasServer = Boolean(state.pagination?.sertifikasi?.has_more || state.dashboard);
    if (hasServer || curPage > 1) {
      const reqId = ++riwReqSeq;
      const params = new URLSearchParams({
        archived_only: 'true',
        sort: 'tgl_expired',
        order: 'desc',
        page: String(curPage),
        limit: '50',
      });
      if (qRaw) params.set('q', qRaw);
      try {
        const res = await api.get(`/api/sertifikasi?${params.toString()}`);
        if (reqId !== riwReqSeq) return;
        const items = (res.data || []).map(mapSertifikasi);
        mergeSertCache(items);
        const total = Number(res.total || 0);
        const limit = Number(res.limit || 50);
        const page = Number(res.page || curPage);
        const pages = Number(res.pages || Math.max(1, Math.ceil(total / limit)));
        state.page.riw = page;
        if (!qRaw) updateHistorySubTabs(activeTab, total);
        paintArchivedExpiredRows(tbl, {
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
    let rows = state.sertifikasi.filter((s) => !s.is_history && isArchivedExpired(s));
    if (isViewer() && state.currentUser) rows = rows.filter((s) => s.nid === state.currentUser.nid);
    if (q) rows = rows.filter((s) => `${s.nama} ${s.nid} ${s.judul} ${s.nomor_sertifikat}`.toLowerCase().includes(q));
    rows.sort((a, b) => (b.sisa_hari ?? -999999) - (a.sisa_hari ?? -999999));
    const pg = paginate(rows, curPage);
    state.page.riw = pg.page;
    if (!qRaw) updateHistorySubTabs(activeTab, rows.length);
    paintArchivedExpiredRows(tbl, pg);
    return;
  }

  const hasMoreServer = Boolean(state.pagination?.riwayat?.has_more);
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
      if (!qRaw) updateHistorySubTabs(activeTab, null, total);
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
  if (!qRaw) updateHistorySubTabs(activeTab, null, rows.length);
  paintHistoryRows(tbl, pg);
}

/** Daftarkan view history dan aksi penyegaran serta perpindahan sub-tab arsip sertifikat. */
export function initRiwayat() {
  registerView('history', renderHistory);
  registerActions({
    renderHistory: () => { state.page.riw = 1; renderHistory(); },
    setHistoryTab: (el) => {
      state.historyTab = el?.dataset?.tab || 'archived_expired';
      state.page.riw = 1;
      renderHistory();
    },
  });
}
