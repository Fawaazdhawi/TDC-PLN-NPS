/* ============================================================================
 * KATEGORI        : FRONTEND FITUR - MONITORING SERTIFIKASI & BULK AUDIT VO
 * FUNGSI          : Tabel sertifikasi aktif berfilter multi-dimensi, input baru
 *                   dan perpanjangan (+PDF), katalog FTP, export, serta Audit VO.
 * CARI            : [CARI: monitoring sertifikasi, perpanjang sertifikat, katalog ftp, bulk audit vo, export sertifikasi]
 * TITIK UBAH UTAMA: filteredSertifikasi, renderSertTable, saveSertifikasi, saveRenew, cariArsipFtp, openBulkAuditModal, initSertifikasi
 * ============================================================================ */

/** Monitoring Sertifikasi: tabel (filter, sort, pagination), input baru + PDF, perpanjangan + PDF, riwayat, hapus, export. */
import { api, filenameFromDisposition } from '../core/api.js';
import { state, canManage, isAdmin, isViewer } from '../core/store.js';
import { registerActions } from '../core/actions.js';
import { registerView, activateView } from '../core/session.js';
import { syncData, mapSertifikasi, mapRiwayat } from '../core/data.js';
import { openModal, closeModal, confirmDialog, withBusy } from '../ui/modal.js';
import { toast } from '../ui/toast.js';
import { paginate, pagerHtml, emptyRow } from '../ui/table.js';
import { statusPill, sisaBar } from '../ui/charts.js';
import { ICON } from '../ui/icons.js';
import { esc, byId } from '../utils/html.js';
import { fmtDate, toIsoDate, addYears, todayWib, parseDateOnly } from '../utils/date.js';
import { compareActiveFirst, isArchivedExpired } from '../utils/sort.js';
import { buildFileName, formatEmailDisplay, formatNidDisplay, isSyntheticNid, nidDisplayHtml } from '../utils/filename.js';
import { ensureXlsx } from '../utils/xlsx_loader.js';
import { stagedFile, clearStaged, downloadItem } from './pdf.js';
import { fetchSubfolderLampiranCounts } from './lampiran.js';

const active = () => state.sertifikasi.filter((s) => !s.is_history);

function refreshSelect(id, values, allLabel) {
  const sel = byId(id);
  if (!sel) return;
  const prev = sel.value;
  sel.innerHTML = `<option value="">${allLabel}</option>${values.map((v) => `<option value="${esc(v)}">${esc(v)}</option>`).join('')}`;
  if (values.map(String).includes(prev)) sel.value = prev;
}

/** Saring dan urutkan sertifikat aktif berdasarkan kata kunci, unit, status, RC, dan sort. */
export function filteredSertifikasi() {
  const q = (byId('sertSearch')?.value || '').trim().toLowerCase();
  const unit = byId('sertUnitFilter')?.value || '';
  const st = byId('sertStatusFilter')?.value || '';
  const resCode = byId('sertResourceFilter')?.value || '';
  const lembaga = byId('sertJenisFilter')?.value || '';
  const year = byId('sertYearFilter')?.value || '';
  const judul = byId('sertJudulFilter')?.value || '';
  const sort = byId('sertSort')?.value || 'aktif_dulu';
  const includeArchived = Boolean(byId('sertIncludeArchived')?.checked);
  let rows = active();
  if (!includeArchived) rows = rows.filter((s) => !isArchivedExpired(s));
  if (isViewer() && state.currentUser) rows = rows.filter((s) => s.nid === state.currentUser.nid);
  if (state.sertRange) {
    if (state.sertRange.status) {
      const targetSt = state.sertRange.status;
      rows = rows.filter((s) => (targetSt === 'AKTIF' ? (s.status === 'AKTIF' || s.status === 'ALWAYS_ACTIVE') : s.status === targetSt));
    } else if (state.sertRange.min !== undefined && state.sertRange.max !== undefined) {
      rows = rows.filter((s) => !s.is_permanent && s.sisa_hari !== null && s.sisa_hari >= state.sertRange.min && s.sisa_hari <= state.sertRange.max);
    }
  }
  if (q) rows = rows.filter((s) => `${s.nama} ${s.nid} ${s.judul} ${s.nomor_sertifikat} ${s.resource_code || ''} ${s.level_skp || ''} ${s.unit || ''}`.toLowerCase().includes(q));
  if (unit) rows = rows.filter((s) => s.unit === unit);
  if (st) {
    rows = rows.filter((s) => (st === 'BERLAKU' ? s.status !== 'EXPIRED' : st === 'AKTIF' ? (s.status === 'AKTIF' || s.status === 'ALWAYS_ACTIVE') : s.status === st));
  }
  if (resCode) rows = rows.filter((s) => s.resource_code === resCode);
  if (lembaga) rows = rows.filter((s) => s.provider === lembaga);
  if (year) rows = rows.filter((s) => s.tanggal_kegiatan && s.tanggal_kegiatan.getFullYear() === Number(year));
  if (judul) rows = rows.filter((s) => s.judul === judul);
  const cmp = {
    aktif_dulu: compareActiveFirst,
    sisa: (a, b) => (a.sisa_hari ?? 999999) - (b.sisa_hari ?? 999999),
    nama: (a, b) => a.nama.localeCompare(b.nama, 'id'),
    terbaru: (a, b) => (b.tanggal_kegiatan || 0) - (a.tanggal_kegiatan || 0),
    judul: (a, b) => a.judul.localeCompare(b.judul, 'id'),
  }[sort] || compareActiveFirst;
  return rows.slice().sort(cmp);
}

function renderKpi() {
  const el = byId('kpiGridSert');
  if (!el) return;
  const rows = active();
  const c = { AKTIF: 0, ALWAYS_ACTIVE: 0, WARNING: 0, EXPIRED: 0 };
  rows.forEach((s) => {
    if (s.status === 'ALWAYS_ACTIVE') {
      c.AKTIF += 1;
      c.ALWAYS_ACTIVE += 1;
    } else {
      c[s.status] = (c[s.status] || 0) + 1;
    }
  });
  const noPdf = rows.filter((s) => !s.has_pdf).length;
  const hasMore = Boolean(state.pagination?.sertifikasi?.has_more);
  const ds = hasMore && state.dashboard ? state.dashboard : null;
  const sc = ds?.status_counts;
  const totalSert = ds ? (ds.total_sertifikasi ?? rows.length) : rows.length;
  const aktifCnt = sc ? (sc.AKTIF ?? c.AKTIF) : c.AKTIF;
  const warnCnt = sc ? (sc.WARNING ?? c.WARNING) : c.WARNING;
  const expCnt = sc ? (sc.EXPIRED ?? c.EXPIRED) : c.EXPIRED;
  el.innerHTML = [
    ['', 'Total Sertifikasi', totalSert],
    ['aktif', `<span class="dot-indicator aktif"></span> Aktif${!sc && c.ALWAYS_ACTIVE ? ` (${c.ALWAYS_ACTIVE} Tetap)` : ''}`, aktifCnt],
    [warnCnt ? 'warn' : '', '<span class="dot-indicator warn"></span> Jatuh Tempo ≤ 60h', warnCnt],
    [expCnt ? 'danger' : '', '<span class="dot-indicator danger"></span> Expired', expCnt],
    [noPdf ? 'warn' : '', hasMore ? 'Belum Ada Scan (Hal. Ini)' : 'Belum Ada Scan PDF', noPdf],
  ].map(([cls, label, num]) => `<div class="kpi ${cls}"><div class="label">${label}</div><div class="num">${num}</div></div>`).join('');
}

let sertReqSeq = 0;

function mergeSertCache(mapped) {
  if (!mapped.length) return;
  const existing = new Set(state.sertifikasi.map((x) => x.id));
  const extra = mapped.filter((x) => !existing.has(x.id));
  if (extra.length) state.sertifikasi.push(...extra);
}

function paintSertRows(tbl, pg, canEdit, admin, hasAnyData) {
  tbl.classList.toggle('sel-mode', state.selMode);
  const allChecked = pg.items.length > 0 && pg.items.every((s) => state.selected.has(s.id));
  tbl.innerHTML = `<thead><tr>
      ${canEdit ? `<th class="sel-col"><input type="checkbox" aria-label="Pilih semua di halaman ini" data-change="toggleSelectAllSert" ${allChecked ? 'checked' : ''}></th>` : ''}
      <th>Pegawai</th><th>Sertifikasi</th><th>Lembaga</th><th>Terbit</th><th>Berlaku s/d</th><th>Sisa</th><th class="num-col">Perp.</th><th>Status</th><th>Aksi</th>
    </tr></thead><tbody>${pg.items.length ? pg.items.map((s) => `<tr>
      ${canEdit ? `<td class="sel-col"><input type="checkbox" aria-label="Pilih ${esc(s.judul)}" data-change="toggleSelectSert" data-id="${esc(s.id)}" ${state.selected.has(s.id) ? 'checked' : ''}></td>` : ''}
      <td><button type="button" class="link-cell" data-action="openPersonil" data-nid="${esc(s.nid)}" data-mode="sertifikasi"><b>${esc(s.nama)}</b><small>${nidDisplayHtml(s.nid, esc)}${s.unit ? ' · ' + esc(s.unit) : ''}</small></button></td>
      <td>
        <div style="display:flex; align-items:center; gap:6px; flex-wrap:wrap; margin-bottom:2px;">
          <span><b>${esc(s.judul)}</b></span>
          ${s.resource_code ? `<span class="badge-rc" title="Resource Code: ${esc(s.resource_code)}">${esc(s.resource_code)}</span>` : ''}
          ${s.level_skp ? `<span class="badge-lvl" title="Jenjang SKP: ${esc(s.level_skp)}">${esc(s.level_skp)}</span>` : ''}
        </div>
        <small class="muted-block">${esc(s.kode_sertifikasi || '-')} · ${/^no\.?\s/i.test(s.nomor_sertifikat || '') ? '' : 'No. '}${esc(s.nomor_sertifikat || '-')}${s.peran_skp ? ` · ${esc(s.peran_skp)}` : ''}</small>
        ${s.subfolder_ftp ? `<span class="lampiran-badge-slot" data-lamp-sub="${esc(s.subfolder_ftp)}"></span>` : ''}
      </td>
      <td>${esc(s.provider)}</td><td class="nowrap">${fmtDate(s.tanggal_kegiatan)}</td><td class="nowrap">${fmtDate(s.tanggal_berlaku)}</td>
      <td>${sisaBar(s.sisa_hari)}</td><td class="num-col">${s.is_permanent ? '-' : (s.perpanjangan_ke || '-')}</td><td>${statusPill(s.status)}</td>
      <td class="nowrap row-actions">
        <button class="icon-btn renew" title="Perpanjang sertifikasi" aria-label="Perpanjang" data-action="openRenew" data-id="${esc(s.id)}" ${canEdit && !s.is_permanent ? '' : 'hidden'}>${ICON.renew}</button>
        <button class="icon-btn" title="Riwayat periode lama" aria-label="Riwayat" data-action="openRiwayat" data-id="${esc(s.id)}">${ICON.history}</button>
        <button class="icon-btn" title="${s.has_pdf ? 'Ganti scan (salah unggah)' : 'Unggah scan'}" aria-label="Unggah / ganti scan" data-action="openEditScan" data-id="${esc(s.id)}" data-kind="sertifikasi" ${canEdit ? '' : 'hidden'}>${ICON.edit}</button>
        <button class="icon-btn pdf ${s.has_pdf ? '' : 'no-pdf'}" title="${s.has_pdf ? 'Pratinjau / unduh PDF' : 'Belum ada scan PDF'}" aria-label="Pratinjau PDF" data-action="previewPdf" data-id="${esc(s.id)}" data-kind="sertifikasi">${ICON.pdf}</button>
        ${!s.has_pdf && canEdit ? `<button class="icon-btn" title="Cari arsip di Katalog FTP Synology (82.989 berkas)" aria-label="Cari di FTP" data-action="cariArsipFtp" data-id="${esc(s.id)}">${ICON.search}</button>` : ''}
        <button class="icon-btn danger" title="Hapus (Admin)" aria-label="Hapus" data-action="hapusSertifikasi" data-id="${esc(s.id)}" ${admin ? '' : 'hidden'}>${ICON.trash}</button>
      </td></tr>`).join('') : emptyRow(canEdit ? 10 : 9, hasAnyData ? 'Tidak ada data yang cocok dengan filter.' : 'Belum ada data sertifikasi. Tambahkan lewat tombol "Sertifikat Baru" atau menu Bulk Import.')}</tbody>`;
  byId('sertPager').innerHTML = pagerHtml('sert', pg);
  updateSelectionUi();
  hydrateLampiranBadges(pg.items, tbl);
}

async function hydrateLampiranBadges(items, rootEl) {
  const subs = [...new Set((items || []).map((s) => s.subfolder_ftp).filter(Boolean))];
  if (!subs.length || !rootEl) return;
  const counts = await fetchSubfolderLampiranCounts(subs);
  rootEl.querySelectorAll('.lampiran-badge-slot[data-lamp-sub]').forEach((slot) => {
    const sub = slot.dataset.lampSub || '';
    const cnt = Number(counts[sub] || 0);
    if (cnt > 0) {
      slot.innerHTML = `<button type="button" class="badge-rc" style="margin-top:4px;cursor:pointer;" data-action="openLampiranBySubfolder" data-subfolder="${esc(sub)}" title="Lihat ${cnt} lampiran kegiatan (${esc(sub)})">Lampiran (${cnt})</button>`;
    } else {
      slot.innerHTML = '';
    }
  });
}

/** Render tabel utama sertifikasi aktif beserta filter multi-dimensi dan paginasi server. */
export async function renderSertTable() {
  const tbl = byId('sertTable');
  if (!tbl) return;
  renderKpi();
  const all = active();
  const dashAvailUnits = state.dashboard?.available_units || [];
  const dashUnits = (state.dashboard?.per_unit || []).map((u) => u.unit_kerja);
  const dashRc = (state.dashboard?.per_resource_code || []).map((r) => r.resource_code);
  const dashYears = state.dashboard?.available_years || [];
  refreshSelect('sertUnitFilter', [...new Set([...all.map((s) => s.unit), ...state.pegawai.map((p) => p.unit), ...dashAvailUnits, ...dashUnits].filter(Boolean))].sort(), 'Semua unit kerja');
  refreshSelect('sertResourceFilter', [...new Set([...all.map((s) => s.resource_code), ...dashRc].filter(Boolean))].sort(), 'Semua resource code');
  refreshSelect('sertJenisFilter', [...new Set(all.map((s) => s.provider).filter(Boolean))].sort(), 'Semua lembaga');
  refreshSelect('sertYearFilter', [...new Set([...all.map((s) => s.tanggal_kegiatan && s.tanggal_kegiatan.getFullYear()), ...dashYears].filter(Boolean))].sort((a, b) => b - a), 'Semua tahun terbit');
  refreshSelect('sertJudulFilter', [...new Set(all.map((s) => s.judul))].sort(), 'Semua judul');
  const chip = byId('sertRangeChip');
  if (chip) {
    chip.hidden = !state.sertRange;
    chip.textContent = state.sertRange
      ? (state.sertRange.status ? `Filter: ${state.sertRange.label} ×` : `Sisa ${state.sertRange.label} ×`)
      : '';
  }

  const canEdit = canManage();
  const admin = isAdmin();
  const hasMoreServer = Boolean(state.pagination?.sertifikasi?.has_more);
  const curPage = Math.max(1, state.page.sert || 1);
  const q = (byId('sertSearch')?.value || '').trim();
  const unit = byId('sertUnitFilter')?.value || '';
  const st = byId('sertStatusFilter')?.value || '';
  const resCode = byId('sertResourceFilter')?.value || '';
  const lembaga = byId('sertJenisFilter')?.value || '';
  const year = byId('sertYearFilter')?.value || '';
  const judul = byId('sertJudulFilter')?.value || '';
  const sortKey = byId('sertSort')?.value || 'aktif_dulu';
  const includeArchived = Boolean(byId('sertIncludeArchived')?.checked);
  const hasServerFilter = Boolean(q || unit || st || resCode || year || state.sertRange || includeArchived || sortKey !== 'aktif_dulu');

  if (hasMoreServer || curPage > 1 || (hasMoreServer && hasServerFilter)) {
    const reqId = ++sertReqSeq;
    const sortMap = { aktif_dulu: ['aktif_dulu', 'asc'], sisa: ['tgl_expired', 'asc'], terbaru: ['tgl_terbit', 'desc'], nama: ['nama', 'asc'], judul: ['judul', 'asc'] };
    const [sortField, orderDir] = sortMap[sortKey] || ['aktif_dulu', 'asc'];
    const params = new URLSearchParams({ page: String(curPage), limit: '50', sort: sortField, order: orderDir });
    if (q) params.set('q', q);
    if (unit) params.set('unit_kerja', unit);
    if (st) params.set('status_masa_berlaku', st);
    if (resCode) params.set('resource_code', resCode);
    if (year) params.set('tahun', year);
    if (includeArchived) params.set('include_archived', 'true');
    if (state.sertRange) {
      if (state.sertRange.status && !st) params.set('status_masa_berlaku', state.sertRange.status);
      else if (state.sertRange.min !== undefined && state.sertRange.max !== undefined) {
        params.set('sisa_min', String(state.sertRange.min));
        params.set('sisa_max', String(state.sertRange.max));
      }
    }
    try {
      const res = await api.get(`/api/sertifikasi?${params.toString()}`);
      if (reqId !== sertReqSeq) return;
      let items = (res.data || []).map(mapSertifikasi);
      mergeSertCache(items);
      if (lembaga) items = items.filter((s) => s.provider === lembaga);
      if (judul) items = items.filter((s) => s.judul === judul);
      const total = Number(res.total || 0);
      const limit = Number(res.limit || 50);
      const page = Number(res.page || curPage);
      const pages = Number(res.pages || Math.max(1, Math.ceil(total / limit)));
      state.page.sert = page;
      paintSertRows(tbl, {
        page, pages, total, items,
        from: total ? (page - 1) * limit + 1 : 0,
        to: Math.min(page * limit, total),
      }, canEdit, admin, total > 0 || all.length > 0);
      return;
    } catch (_err) {
      if (reqId !== sertReqSeq) return;
    }
  }

  const rows = filteredSertifikasi();
  const pg = paginate(rows, curPage);
  state.page.sert = pg.page;
  paintSertRows(tbl, pg, canEdit, admin, all.length > 0);
}

function updateSelectionUi() {
  const n = state.selected.size;
  const bar = byId('sertBulkBar');
  if (bar) { bar.hidden = n === 0; byId('sertBulkCount').textContent = `${n} dipilih`; }
  const del = byId('btnBulkDeleteSert'); if (del) del.hidden = !isAdmin();
}

// ------------------------------------------------------------------ input sertifikat baru (+PDF, 1 transaksi)
const fmtMasterDur = (m) => (m.masa_berlaku_tahun === 0 ? 'Selamanya / Always Active' : `${m.masa_berlaku_tahun} th`);

function openUploadSert(el) {
  if (!canManage()) return;
  const masters = state.masterSertifikasi;
  const presetNid = el && el.dataset.nid ? el.dataset.nid : '';
  const maxDate = `${todayWib().getFullYear()}-12-31`;
  openModal(`<h3>Sertifikat baru</h3>
    <p class="note">Pilih dari katalog kompetensi resmi atau daftarkan jenis sertifikat baru (3 tahun, 5 tahun, atau Selamanya / Always Active). Data &amp; scan PDF disimpan dalam satu transaksi.</p>
    <div class="form-grid two">
      <label class="field"><span>NID pegawai <b class="req">*</b></span><input id="fNid" list="nidList" value="${esc(presetNid)}" autocomplete="off" data-input="updateSertPreview" placeholder="Ketik NID atau nama"></label>
      <div class="field"><span>Nama pegawai</span><div class="readonly" id="fNamaPeg">—</div></div>
      <div class="field full">
        <div class="custom-master-head">
          <span>Kode sertifikasi (master) <b class="req">*</b></span>
          <button type="button" class="btn btn-xs btn-outline" id="btnToggleCustomMaster" data-action="toggleCustomMasterSert">+ Input Jenis Baru (Belum Ada)</button>
        </div>
        <input id="fKodeSertSearch" placeholder="Cari dari katalog kompetensi (ketik nama, kode, atau penerbit)..." data-input="filterKodeSertOptions" autocomplete="off">
        <select id="fKodeSert" data-change="handleKodeSertChange">
          <option value="">— Pilih kode dari katalog (${masters.length} tersedia) —</option>
          <option value="__CUSTOM__">+ Input Jenis Sertifikat Baru (Kustom)...</option>
          ${masters.slice(0, 150).map((m) => `<option value="${m.id}">${esc(m.kode)} — ${esc(m.nama)} (${fmtMasterDur(m)})</option>`).join('')}
        </select>
      </div>

      <div id="fCustomMasterBox" class="full custom-master-box" hidden>
        <div class="custom-master-head">
          <b>Pendaftaran Jenis Sertifikasi Baru ke Database Master</b>
          <button type="button" class="btn btn-xs btn-outline" data-action="cancelCustomMasterSert">Batal &amp; Kembali ke Katalog</button>
        </div>
        <div class="form-grid two">
          <label class="field"><span>Kode Sertifikasi / Resource Code Baru <b class="req">*</b></span>
            <input id="fCustomKode" placeholder="mis. K3-SCAFFOLD-01 / SKK-TETAP-01" autocomplete="off" data-input="updateSertPreview">
          </label>
          <label class="field"><span>Masa Berlaku <b class="req">*</b></span>
            <select id="fCustomMasa" data-change="updateSertPreview">
              <option value="3">3 Tahun (Standar Teknis / K3)</option>
              <option value="5">5 Tahun (DJK ESDM / Manajerial)</option>
              <option value="0">Selamanya — Tanpa Masa Akhir (Always Active)</option>
            </select>
          </label>
          <label class="field full"><span>Nama / Judul Jenis Sertifikasi Baru <b class="req">*</b></span>
            <input id="fCustomNama" placeholder="mis. Sertifikasi Pengawas K3 Scaffolding & Bekerja di Ketinggian" autocomplete="off" data-input="updateSertPreview">
          </label>
          <label class="field"><span>Lembaga Penerbit (opsional)</span>
            <input id="fCustomLembaga" placeholder="mis. Kemnaker RI / DJK ESDM / BNSP" autocomplete="off">
          </label>
          <label class="field"><span>Kategori Bidang (opsional)</span>
            <input id="fCustomKategori" placeholder="mis. K3 & Keselamatan / Operasi Pembangkit" autocomplete="off">
          </label>
        </div>
        <small class="muted-block">Jenis sertifikat baru ini akan otomatis tersimpan permanen di Database Master dan dapat langsung digunakan untuk seluruh pegawai.</small>
      </div>

      <label class="field"><span>Nomor sertifikat <b class="req">*</b></span><input id="fNoSert" placeholder="Sesuai yang tertera di dokumen"></label>
      <label class="field"><span>Tanggal terbit <b class="req">*</b></span><input type="date" id="fTgl" min="1980-01-01" max="${maxDate}" data-change="updateSertPreview"></label>
      <label class="field full"><span>Judul sertifikat</span><input id="fJudul" data-input="updateSertPreview" placeholder="Kosongkan = otomatis sesuai nama jenis sertifikasi"></label>
      <label class="field"><span>Resource Code (opsional)</span><input id="fResourceCode" placeholder="mis. B6P5, BAMT, N010, KTL222"></label>
      <label class="field"><span>Level SKP (opsional)</span><select id="fLevelSkp">
        <option value="">— Otomatis / Tidak ada —</option>
        <option value="Level 1">Level 1 — Pelaksana Muda</option>
        <option value="Level 2">Level 2 — Pelaksana Madya</option>
        <option value="Level 3">Level 3 — Pelaksana Utama</option>
        <option value="Level 4">Level 4 — Teknisi / Analis Muda</option>
        <option value="Level 5">Level 5 — Teknisi / Analis Madya</option>
        <option value="Level 6">Level 6 — Teknisi / Analis Utama</option>
        <option value="Level 7">Level 7 — Ahli Muda</option>
        <option value="Level 8">Level 8 — Ahli Madya</option>
        <option value="Level 9">Level 9 — Ahli Utama</option>
      </select></label>
      <label class="field"><span>Masa berlaku sertifikat</span><select id="fMasaOverride" data-change="updateSertPreview">
        <option value="AUTO">Sesuai Master Katalog (3 / 5 Tahun / Selamanya)</option>
        <option value="0">Selamanya — Tanpa Masa Akhir (Always Active)</option>
        <option value="3">3 Tahun</option>
        <option value="5">5 Tahun</option>
      </select></label>
      <div class="field"><span>Berlaku sampai (otomatis)</span><div class="readonly" id="fBerlaku">—</div></div>
      <label class="upload-box full" for="fPdfFile"><span class="upload-ico">${ICON.upload}</span><b>Lampirkan scan sertifikat (disarankan)</b><small>PDF / JPG / PNG · maks. 4 MB · dioptimalkan otomatis di server</small>
        <input type="file" id="fPdfFile" class="visually-hidden" accept="application/pdf,image/jpeg,image/png" data-change="stageFile" data-info="fPdfInfo" data-submit="btnSaveSert"></label>
      <div class="file-info full" id="fPdfInfo" hidden></div>
      <div class="note full">Nama berkas baku: <code id="fNamePreview">—</code></div>
    </div>
    <datalist id="nidList">${state.pegawai.map((p) => `<option value="${esc(p.nid)}">${esc(p.nama)}${isSyntheticNid(p.nid) ? ' (Tanpa NID)' : ''}</option>`).join('')}</datalist>
    <div class="modal-actions"><button type="button" class="btn btn-outline" data-action="closeModal">Batal</button>
      <button type="button" class="btn btn-primary" id="btnSaveSert" data-action="saveSertifikasi">Simpan sertifikat</button></div>`, { label: 'Sertifikat baru', onClose: clearStaged });
  updateSertPreview();
}

function filterKodeSertOptions() {
  const q = (byId('fKodeSertSearch')?.value || '').trim().toLowerCase();
  const sel = byId('fKodeSert');
  if (!sel) return;
  const prev = sel.value;
  const filtered = state.masterSertifikasi.filter((m) => !q || `${m.kode} ${m.nama} ${m.penerbit}`.toLowerCase().includes(q));
  const displayed = filtered.slice(0, 100);
  sel.innerHTML = `<option value="">— Pilih kode (${filtered.length} hasil) —</option>
    <option value="__CUSTOM__">+ Input Jenis Sertifikat Baru (Kustom)...</option>
    ${displayed.map((m) => `<option value="${m.id}">${esc(m.kode)} — ${esc(m.nama)} (${fmtMasterDur(m)})</option>`).join('')}`;
  if (prev && (prev === '__CUSTOM__' || displayed.some((m) => String(m.id) === prev))) {
    sel.value = prev;
  } else if (filtered.length === 1 && q) {
    sel.value = String(filtered[0].id);
    handleKodeSertChange(sel);
  }
}

function handleKodeSertChange(el) {
  if (!el) return;
  if (el.value === '__CUSTOM__') {
    toggleCustomMasterSert();
  } else {
    const box = byId('fCustomMasterBox');
    if (box && !box.hasAttribute('hidden')) {
      box.setAttribute('hidden', '');
      const btn = byId('btnToggleCustomMaster');
      if (btn) btn.hidden = false;
    }
    const m = state.masterSertifikasi.find((x) => String(x.id) === el.value);
    if (m && m.kode && m.kode.startsWith('RC-') && !byId('fResourceCode')?.value) {
      byId('fResourceCode').value = m.kode.replace('RC-', '');
    }
    updateSertPreview();
  }
}

function toggleCustomMasterSert() {
  const box = byId('fCustomMasterBox');
  const sel = byId('fKodeSert');
  const search = byId('fKodeSertSearch');
  const btn = byId('btnToggleCustomMaster');
  if (!box) return;
  box.removeAttribute('hidden');
  if (sel) {
    sel.value = '__CUSTOM__';
    sel.disabled = true;
  }
  if (search) search.disabled = true;
  if (btn) btn.hidden = true;
  updateSertPreview();
}

function cancelCustomMasterSert() {
  const box = byId('fCustomMasterBox');
  const sel = byId('fKodeSert');
  const search = byId('fKodeSertSearch');
  const btn = byId('btnToggleCustomMaster');
  if (!box) return;
  box.setAttribute('hidden', '');
  if (sel) {
    sel.disabled = false;
    sel.value = '';
  }
  if (search) {
    search.disabled = false;
    search.value = '';
  }
  if (btn) btn.hidden = false;
  filterKodeSertOptions();
  updateSertPreview();
}

function updateSertPreview() {
  const nid = (byId('fNid')?.value || '').trim().toUpperCase();
  const p = state.pegawai.find((x) => x.nid.toUpperCase() === nid);
  const isCustom = byId('fKodeSert')?.value === '__CUSTOM__' || (byId('fCustomMasterBox') && !byId('fCustomMasterBox').hasAttribute('hidden'));

  let masaTahun = 3;
  let defaultJudul = '';
  if (isCustom) {
    masaTahun = parseInt(byId('fCustomMasa')?.value ?? '3', 10);
    defaultJudul = (byId('fCustomNama')?.value || '').trim();
    const customKode = (byId('fCustomKode')?.value || '').trim().toUpperCase();
    if (!byId('fResourceCode')?.value && customKode) {
      byId('fResourceCode').value = customKode.startsWith('RC-') ? customKode.replace('RC-', '') : customKode;
    }
  } else {
    const m = state.masterSertifikasi.find((x) => String(x.id) === byId('fKodeSert')?.value);
    if (m) {
      masaTahun = m.masa_berlaku_tahun;
      defaultJudul = m.nama;
      if (m.kode && m.kode.startsWith('RC-') && !byId('fResourceCode')?.value) {
        byId('fResourceCode').value = m.kode.replace('RC-', '');
      }
    }
  }
  const overrideVal = byId('fMasaOverride')?.value || 'AUTO';
  if (overrideVal !== 'AUTO') {
    masaTahun = parseInt(overrideVal, 10);
  }

  const judul = (byId('fJudul')?.value || '').trim() || defaultJudul;
  if (byId('fNamaPeg')) byId('fNamaPeg').textContent = p ? `${p.nama} · ${p.unit || '-'}` : (nid ? 'NID belum terdaftar' : '—');
  const tgl = parseDateOnly(byId('fTgl')?.value);
  if (byId('fBerlaku')) {
    if (masaTahun === 0) {
      byId('fBerlaku').textContent = '- (Selamanya · Always Active)';
    } else {
      byId('fBerlaku').textContent = tgl && masaTahun ? `${fmtDate(addYears(tgl, masaTahun))} (${masaTahun} tahun)` : '—';
    }
  }
  const name = p && judul ? buildFileName(p.nid, p.nama, judul) : '';
  if (byId('fNamePreview')) byId('fNamePreview').textContent = name || '—';
  const f = byId('fPdfFile'); if (f && name) f.dataset.filename = name;
}

/** Simpan sertifikat baru (opsional buat master kustom) beserta scan PDF dalam satu transaksi. */
async function saveSertifikasi(btn) {
  const nid = byId('fNid').value.trim().toUpperCase();
  const p = state.pegawai.find((x) => x.nid.toUpperCase() === nid);
  let idJenis = byId('fKodeSert').value;
  const isCustom = idJenis === '__CUSTOM__' || (byId('fCustomMasterBox') && !byId('fCustomMasterBox').hasAttribute('hidden'));
  const overrideVal = byId('fMasaOverride')?.value || 'AUTO';
  const nomor = byId('fNoSert').value.trim();
  const tgl = byId('fTgl').value;

  if (!p) return toast.warn('NID tidak ditemukan di data pegawai. Tambahkan pegawainya terlebih dahulu.', 'Data Belum Lengkap');
  if (!isCustom && !idJenis && overrideVal === '0') {
    const permMaster = state.masterSertifikasi.find((m) => m.masa_berlaku_tahun === 0 || m.kode === 'SKK-TETAP-00') || state.masterSertifikasi[0];
    if (permMaster) idJenis = String(permMaster.id);
  }
  if (!isCustom && !idJenis) return toast.warn('Pilih kode sertifikasi dari master atau input jenis baru.', 'Data Belum Lengkap');
  if (!nomor) return toast.warn('Nomor sertifikat wajib diisi sesuai dokumen.', 'Data Belum Lengkap');
  if (!tgl) return toast.warn('Tanggal terbit wajib diisi.', 'Data Belum Lengkap');

  await withBusy(btn, 'Menyimpan...', async () => {
    try {
      if (isCustom) {
        const customKode = (byId('fCustomKode')?.value || '').trim().toUpperCase();
        const customNama = (byId('fCustomNama')?.value || '').trim();
        const customMasa = parseInt(byId('fCustomMasa')?.value ?? '3', 10);
        const customLembaga = (byId('fCustomLembaga')?.value || '').trim();
        const customKategori = (byId('fCustomKategori')?.value || '').trim();

        if (!customKode) throw new Error('Kode Sertifikasi Baru wajib diisi (misal: K3-01 / SKK-TETAP-01).');
        if (!customNama) throw new Error('Nama / Judul Jenis Sertifikasi Baru wajib diisi.');
        if (![0, 3, 5].includes(customMasa)) throw new Error('Masa berlaku harus 3 tahun, 5 tahun, atau Selamanya (Always Active).');

        const existingLocal = state.masterSertifikasi.find((m) => (m.kode || '').toUpperCase() === customKode);
        if (existingLocal) {
          idJenis = String(existingLocal.id);
        } else {
          const resMaster = await api.post('/api/master-sertifikasi', {
            kode_sertifikasi: customKode,
            nama_sertifikasi: customNama,
            masa_berlaku_tahun: customMasa,
            lembaga_penerbit: customLembaga || null,
            kategori_bidang: customKategori || null,
          });

          if (!resMaster || !resMaster.data || !resMaster.data.id_jenis_sertifikasi) {
            throw new Error('Gagal menyimpan Master Jenis Sertifikasi baru ke server.');
          }

          const newId = resMaster.data.id_jenis_sertifikasi;
          idJenis = String(newId);

          state.masterSertifikasi.push({
            id: newId,
            kode: resMaster.data.kode_sertifikasi,
            nama: resMaster.data.nama_sertifikasi,
            penerbit: resMaster.data.lembaga_penerbit || 'Lainnya',
            kategori: resMaster.data.kategori_bidang || '',
            masa_berlaku_tahun: resMaster.data.masa_berlaku_tahun,
          });
        }
      }

      const fd = new FormData();
      fd.append('id_pegawai', p.id_pegawai);
      fd.append('id_jenis_sertifikasi', idJenis);
      fd.append('nomor_sertifikat', nomor);
      fd.append('tahun_sertifikasi', String(parseDateOnly(tgl).getFullYear()));
      fd.append('tgl_terbit', tgl);
      fd.append('judul_sertifikasi', byId('fJudul').value.trim());

      if (overrideVal !== 'AUTO') {
        fd.append('masa_berlaku_tahun', overrideVal);
        if (overrideVal === '0') fd.append('is_permanent', 'true');
      }

      const resCode = (byId('fResourceCode')?.value || '').trim().toUpperCase();
      const levelSkp = (byId('fLevelSkp')?.value || '').trim();
      if (resCode) fd.append('resource_code', resCode);
      if (levelSkp) fd.append('level_skp', levelSkp);

      const file = stagedFile('fPdfFile');
      if (file) fd.append('file', file, file.name);

      const res = await api.upload('/api/sertifikasi/with-pdf', fd);
      closeModal();
      toast.ok(res.message, 'Sertifikat Tersimpan');
      await syncData({ silent: true });
    } catch (e) {
      toast.err(e.message, 'Sertifikat Belum Tersimpan');
    }
  });
}

// ------------------------------------------------------------------ perpanjangan (+PDF, 1 transaksi)
function openRenew(el) {
  const s = state.sertifikasi.find((x) => x.id === el.dataset.id);
  if (!s || !canManage()) return;
  const m = state.masterSertifikasi.find((x) => x.kode === s.kode_sertifikasi);
  const dur = m ? m.masa_berlaku_tahun : (s.masa_berlaku_tahun || 3);
  const name = buildFileName(s.nid, s.nama, s.judul);
  const maxDate = `${todayWib().getFullYear()}-12-31`;
  openModal(`<h3>Perpanjang sertifikasi</h3>
    <div class="callout"><b>${esc(s.judul)}</b> milik <b>${esc(s.nama)}</b> (${esc(formatNidDisplay(s.nid, 'Tanpa NID'))}) — periode saat ini ${fmtDate(s.tanggal_kegiatan)} s/d ${fmtDate(s.tanggal_berlaku)}.
      Data & scan periode lama otomatis diarsipkan ke Riwayat dan tidak akan tertimpa.</div>
    <div class="form-grid two">
      ${!s.has_pdf ? `
      <div class="callout warn full"><b>Prasyarat Perpanjangan (TDC):</b> Sertifikat periode lama belum memiliki scan PDF di sistem. Lampirkan scan sertifikat periode lama di bawah ini agar dapat diarsipkan ke Riwayat Sertifikasi.</div>
      <label class="upload-box full" for="fRenOldFile"><span class="upload-ico">${ICON.upload}</span><b>Scan sertifikat periode lama (Wajib karena belum ada di sistem) <b class="req">*</b></b><small>Diarsipkan ke Riwayat Sertifikasi</small>
        <input type="file" id="fRenOldFile" class="visually-hidden" accept="application/pdf,image/jpeg,image/png" data-change="stageFile" data-info="fRenOldInfo" data-submit="btnSaveRenew" data-filename="${esc(name)}"></label>
      <div class="file-info full" id="fRenOldInfo" hidden></div>` : `<div class="note full">${ICON.check} Scan sertifikat periode lama sudah tersimpan di sistem dan otomatis dipindahkan ke Riwayat.</div>`}
      <label class="field full"><span>Nomor sertifikat baru <b class="req">*</b></span><input id="fRenNomor" placeholder="Sesuai sertifikat baru"></label>
      <label class="field"><span>Tanggal terbit baru <b class="req">*</b></span><input type="date" id="fRenTgl" value="${toIsoDate(todayWib())}" min="${toIsoDate(addYears(s.tanggal_kegiatan || todayWib(), 0))}" max="${maxDate}" data-change="updateRenewPreview" data-dur="${dur}"></label>
      <div class="field"><span>Berlaku sampai (master: ${dur} tahun)</span><div class="readonly" id="fRenBerlaku">${fmtDate(addYears(todayWib(), dur))}</div></div>
      <label class="upload-box full" for="fRenFile"><span class="upload-ico">${ICON.upload}</span><b>Scan sertifikat baru <b class="req">*</b></b><small>Disimpan sebagai ${esc(name)}</small>
        <input type="file" id="fRenFile" class="visually-hidden" accept="application/pdf,image/jpeg,image/png" data-change="stageFile" data-info="fRenInfo" data-submit="btnSaveRenew" data-filename="${esc(name)}"></label>
      <div class="file-info full" id="fRenInfo" hidden></div>
    </div>
    <div class="modal-actions"><button type="button" class="btn btn-outline" data-action="closeModal">Batal</button>
      <button type="button" class="btn btn-primary" id="btnSaveRenew" data-action="saveRenew" data-id="${esc(s.id)}">Simpan perpanjangan</button></div>`, { label: 'Perpanjang sertifikasi', onClose: clearStaged });
}

function updateRenewPreview(el) {
  const d = parseDateOnly(el.value);
  byId('fRenBerlaku').textContent = d ? fmtDate(addYears(d, Number(el.dataset.dur))) : '—';
}

/** Simpan perpanjangan sertifikat baru sekaligus mengarsipkan periode lama dan PDF-nya. */
async function saveRenew(btn) {
  const s = state.sertifikasi.find((x) => x.id === btn.dataset.id);
  const nomor = byId('fRenNomor').value.trim();
  const tgl = byId('fRenTgl').value;
  const file = stagedFile('fRenFile');
  const oldFile = stagedFile('fRenOldFile');
  if (!s.has_pdf && !oldFile) return toast.warn('Scan sertifikat periode lama wajib dilampirkan terlebih dahulu sebelum perpanjangan.', 'Scan Lama Wajib Ada');
  if (!nomor) return toast.warn('Nomor sertifikat baru wajib diisi sesuai dokumen.', 'Data Belum Lengkap');
  if (!tgl) return toast.warn('Tanggal terbit baru wajib diisi.', 'Data Belum Lengkap');
  if (!file) return toast.warn('Lampirkan scan sertifikat baru.', 'Data Belum Lengkap');
  const fd = new FormData();
  fd.append('nomor_sertifikat_baru', nomor); fd.append('tgl_terbit_baru', tgl);
  fd.append('tahun_sertifikasi_baru', String(parseDateOnly(tgl).getFullYear())); fd.append('file', file, file.name);
  if (oldFile) fd.append('file_lama', oldFile, oldFile.name);
  await withBusy(btn, 'Menyimpan...', async () => {
    try {
      const res = await api.upload(`/api/sertifikasi/${s.id_sertifikasi}/renew-with-pdf`, fd);
      closeModal();
      toast.ok(`Perpanjangan ke-${res.updated_sertifikasi.perpanjangan_ke} tersimpan. Berlaku s/d ${fmtDate(res.updated_sertifikasi.tgl_expired)}.`, 'Perpanjangan Berhasil');
      await syncData({ silent: true });
    } catch (e) { toast.err(e.message, 'Perpanjangan Gagal'); }
  });
}

// ------------------------------------------------------------------ riwayat per sertifikat (dari server)
export async function openRiwayat(el) {
  const cur = state.sertifikasi.find((x) => x.id === el.dataset.id);
  if (!cur) return;
  openModal(`<h3>Riwayat sertifikat: ${esc(cur.nama)}</h3>
    <div class="detail-grid detail-2"><div><span>Sertifikat aktif</span><b>${esc(cur.judul)}</b></div><div><span>Periode aktif</span>${fmtDate(cur.tanggal_kegiatan)} s/d <b>${fmtDate(cur.tanggal_berlaku)}</b> · perpanjangan ke-${cur.perpanjangan_ke || 0}</div></div>
    <div class="table-scroll-container-sm"><table class="mini-table" id="riwayatModalTable"><tbody><tr><td><div class="skeleton-line"></div></td></tr></tbody></table></div>`, { wide: true, label: 'Riwayat sertifikat' });
  try {
    const data = await api.get(`/api/sertifikasi/${cur.id_sertifikasi}/riwayat`);
    const rows = data.history || [];
    const mapped = rows.map(mapRiwayat);
    if (!Array.isArray(state._riwayatCache)) state._riwayatCache = [];
    const idxById = new Map(state._riwayatCache.map((item, idx) => [item.id, idx]));
    mapped.forEach((item) => {
      const idx = idxById.get(item.id);
      if (idx !== undefined) state._riwayatCache[idx] = item;
      else {
        idxById.set(item.id, state._riwayatCache.length);
        state._riwayatCache.push(item);
      }
    });
    byId('riwayatModalTable').innerHTML = `<thead><tr><th>Periode</th><th>Nomor</th><th>Terbit</th><th>Berlaku s/d</th><th>Diarsipkan</th><th>PDF</th></tr></thead><tbody>${
      rows.length ? rows.map((h) => `<tr><td>${h.perpanjangan_ke ? `Perpanjangan ke-${h.perpanjangan_ke}` : 'Periode awal'}</td><td><code>${esc(h.nomor_sertifikat_lama)}</code></td>
        <td>${fmtDate(h.tgl_terbit_lama)}</td><td>${fmtDate(h.tgl_expired_lama)}</td><td>${esc((h.archived_at || '').slice(0, 10))}</td>
        <td>${h.has_pdf ? `<button class="icon-btn pdf" title="Pratinjau arsip" aria-label="Pratinjau arsip" data-action="previewPdf" data-id="RIW_${h.id_riwayat}" data-kind="riwayat">${ICON.pdf}</button>` : '<span class="no-scan">Tidak ada scan</span>'}</td></tr>`).join('')
        : emptyRow(6, 'Belum ada perpanjangan. Sertifikat ini masih periode pertama.')}</tbody>`;
  } catch (e) { byId('riwayatModalTable').innerHTML = `<tbody>${emptyRow(6, e.message)}</tbody>`; }
}

// ------------------------------------------------------------------ pencarian katalog FTP Synology (82.989 berkas)
/** Cari berkas scan sertifikat pada indeks katalog FTP Synology berdasarkan NID dan judul. */
async function cariArsipFtp(el) {
  const s = state.sertifikasi.find((x) => x.id === el.dataset.id);
  if (!s) return;
  openModal(`<h3>Pencarian Arsip di Katalog FTP Synology</h3>
    <p class="note">Mencari berkas fisik sertifikat <b>${esc(s.judul)}</b> milik <b>${esc(s.nama)}</b> (${esc(formatNidDisplay(s.nid, 'Tanpa NID'))}) di indeks 82.989 berkas NAS/FTP...</p>
    <div id="ftpSearchModalBody"><div class="skeleton-line"></div></div>`, { wide: true, label: 'Katalog FTP Synology' });
  try {
    let res = await api.get(`/api/ftp-catalog/search?nid=${encodeURIComponent(s.nid)}&q=${encodeURIComponent(s.judul || '')}&limit=25`);
    if (!res.results || !res.results.length) {
      res = await api.get(`/api/ftp-catalog/search?nid=${encodeURIComponent(s.nid)}&limit=25`);
    }
    const items = res.results || [];
    const box = byId('ftpSearchModalBody');
    if (!box) return;
    box.innerHTML = `<div class="table-scroll-container-sm"><table class="mini-table">
      <thead><tr><th>Nama Berkas di NAS/FTP</th><th>Subfolder</th><th>Kategori</th><th>Lokasi Path Lengkap</th></tr></thead>
      <tbody>${items.length ? items.map((it) => `<tr>
        <td><b>${esc(it.filename || '-')}</b></td>
        <td><span class="status history">${esc(it.subfolder || '-')}</span></td>
        <td>${esc(it.category || '-')}</td>
        <td class="wrap-any"><code>${esc(it.ftp_path || '-')}</code></td>
      </tr>`).join('') : emptyRow(4, `Tidak ditemukan berkas dengan NID ${s.nid} di indeks FTP Synology.`)}</tbody>
    </table></div>`;
  } catch (e) {
    const box = byId('ftpSearchModalBody');
    if (box) box.innerHTML = `<div class="callout danger">${esc(e.message)}</div>`;
  }
}

// ------------------------------------------------------------------ hapus & export
async function hapusSertifikasi(el) {
  const s = state.sertifikasi.find((x) => x.id === el.dataset.id);
  if (!s || !isAdmin()) return;
  if (!(await confirmDialog(`Hapus sertifikat "${s.judul}" milik ${s.nama} (${formatNidDisplay(s.nid, 'Tanpa NID')}) beserta riwayat & seluruh scan PDF-nya secara permanen?`))) return;
  try {
    await api.del(`/api/sertifikasi/${s.id_sertifikasi}`);
    state.selected.delete(s.id);
    toast.ok('Data sertifikasi dihapus.');
    await syncData({ silent: true });
  } catch (e) { toast.err(e.message, 'Gagal Menghapus'); }
}

async function hapusTerpilih() {
  if (!isAdmin() || !state.selected.size) return;
  const ids = [...state.selected].map((id) => state.sertifikasi.find((x) => x.id === id)).filter((s) => s && !s.is_history).map((s) => s.id_sertifikasi);
  if (!(await confirmDialog(`${ids.length} sertifikat terpilih akan dihapus permanen beserta riwayat & scan PDF-nya. Lanjutkan?`))) return;
  try {
    const r = await api.post('/api/sertifikasi/bulk-delete', { ids });
    state.selected.clear();
    toast.ok(r.message);
    await syncData({ silent: true });
  } catch (e) { toast.err(e.message, 'Gagal Menghapus'); }
}

async function unduhTerpilih(btn) {
  const items = [...state.selected].map((id) => state.sertifikasi.find((x) => x.id === id)).filter((s) => s && !s.is_history);
  if (!items.length) return toast.info('Pilih minimal satu sertifikat terlebih dahulu.');
  const ids = items.map((s) => s.id_sertifikasi);
  await withBusy(btn, 'Mengemas ZIP...', async () => {
    try {
      const res = await api.post('/api/sertifikasi/bulk-download-zip', { ids, folder_mode: 'flat' }, { raw: true, timeout: 120000 });
      const blob = await res.blob();
      const a = document.createElement('a');
      a.href = URL.createObjectURL(blob);
      a.download = filenameFromDisposition(res.headers.get('content-disposition'), `Sertifikasi_TDC_${toIsoDate(todayWib())}.zip`);
      document.body.appendChild(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(a.href), 5000);
      toast.ok(`${ids.length} sertifikat dikemas dalam ZIP (berisi PDF + 1 Excel Gabungan + masing-masing Excel per peserta).`, 'Unduh ZIP Selesai');
    } catch (e) { toast.err(e.message, 'Gagal Mengunduh ZIP'); }
  });
}

async function exportExcel() {
  let XLSX;
  try {
    XLSX = await ensureXlsx();
  } catch (e) {
    return toast.err(e?.message || 'Pustaka Excel belum termuat. Periksa koneksi lalu coba lagi.');
  }
  const isSelectedMode = state.selected.size > 0;
  const rows = isSelectedMode ? active().filter((s) => state.selected.has(s.id)) : filteredSertifikasi();
  if (!rows.length) return toast.info('Tidak ada data untuk diekspor dengan filter saat ini.');

  const detail = rows.map((s) => {
    const peg = state.pegawai.find((p) => p.nid === s.nid) || {};
    const yr = s.tanggal_kegiatan ? s.tanggal_kegiatan.getFullYear() : todayWib().getFullYear();
    const cleanEmail = formatEmailDisplay(peg.email, '');
    return {
      NID: formatNidDisplay(s.nid, '-'),
      Nama_Pegawai: s.nama,
      Email_Korporat: cleanEmail || (isSyntheticNid(s.nid) ? '-' : `${(s.nid || 'user').toLowerCase()}@plnnps.co.id`),
      Kode_Jabatan: peg.kode_jabatan || 'PLN-STF-01',
      Unit_Kerja: s.unit || peg.unit || 'Divisi TDC',
      Kategori_Data: 'SERTIFIKASI',
      Kode_Sertifikasi: s.kode_sertifikasi || s.resource_code || 'SERT-01',
      Resource_Code: s.resource_code || '',
      Level_SKP: s.level_skp || '',
      Peran_SKP: s.peran_skp || '',
      Institute_Code: s.institute_code || '',
      Nomor_Sertifikat: s.nomor_sertifikat || '',
      Judul_Sertifikasi_Atau_Pelatihan: s.judul || '',
      Tahun: yr,
      Tanggal_Terbit_Atau_Mulai: toIsoDate(s.tanggal_kegiatan),
      Tanggal_Selesai: s.is_permanent ? '-' : toIsoDate(s.tanggal_berlaku),
      Masa_Berlaku_Tahun: s.is_permanent ? 'SELAMANYA' : (s.masa_berlaku_tahun || 3),
      Penyelenggara: s.provider || 'DJK ESDM / Kemnaker',
      Nama_File_PDF: s.file_name || buildFileName(s.nid, s.nama, s.judul),
      Sisa_Hari: s.is_permanent ? '-' : s.sisa_hari,
      Perpanjangan_Ke: s.perpanjangan_ke || 0,
      Status: { ALWAYS_ACTIVE: 'Always Active', AKTIF: 'Aktif', WARNING: 'Akan Expired', EXPIRED: 'Expired' }[s.status] || s.status,
      Scan_PDF: s.has_pdf ? 'Ada' : 'Belum',
    };
  });

  const certManagerRows = rows.map((s, idx) => {
    const peg = state.pegawai.find((p) => p.nid === s.nid) || {};
    const fname = s.file_name || buildFileName(s.nid, s.nama, s.judul);
    return {
      No: idx + 1,
      'File Asal': fname,
      'Nama File Baru': fname,
      NID: formatNidDisplay(s.nid, '-'),
      'Nama Pegawai': s.nama,
      Jabatan: peg.jabatan || 'Pelaksana Teknik',
      'Unit Kerja': s.unit || peg.unit || 'Divisi TDC',
      'Tipe Dokumen': s.level_skp ? 'SKP Ketenagalistrikan' : 'Sertifikat Standar',
      'Judul Sertifikat / Pelatihan': s.judul || '',
      'Level (Khusus SKP)': s.level_skp || '-',
      'Peran Kompetensi (Khusus SKP)': s.peran_skp || '-',
      'Resource Code': s.resource_code || '-',
      'Nomor Sertifikat': s.nomor_sertifikat || '-',
      'Tanggal Terbit': toIsoDate(s.tanggal_kegiatan),
      'Tanggal Expired': s.is_permanent ? '-' : toIsoDate(s.tanggal_berlaku),
      'Status Validasi': s.has_pdf ? 'VALID' : 'BELUM_ADA_SCAN',
      'Keterangan / Alasan Review': s.has_pdf ? 'Siap Import / Arsip' : 'Scan PDF belum diunggah',
    };
  });

  const units = {};
  rows.forEach((s) => {
    const u = s.unit || 'Tanpa Unit';
    units[u] = units[u] || { 'Unit Kerja': u, Total: 0, Aktif: 0, 'Akan Expired': 0, Expired: 0 };
    units[u].Total += 1;
    units[u][{ ALWAYS_ACTIVE: 'Aktif', AKTIF: 'Aktif', WARNING: 'Akan Expired', EXPIRED: 'Expired' }[s.status] || 'Aktif'] += 1;
  });
  const ringkas = Object.values(units).map((u) => ({
    ...u,
    'Kepatuhan (%)': u.Total ? Number(((u.Aktif / u.Total) * 100).toFixed(1)) : 0,
  }));

  const wb = XLSX.utils.book_new();
  // Sheet 1 WAJIB Data_Sertifikasi agar saat dibuka langsung menampilkan data pegawai & sertifikasi (siap di-import kembali)
  XLSX.utils.book_append_sheet(wb, XLSX.utils.json_to_sheet(detail), 'Data_Sertifikasi');
  XLSX.utils.book_append_sheet(wb, XLSX.utils.json_to_sheet(certManagerRows), 'Manifest_Cert_Manager_v3');
  XLSX.utils.book_append_sheet(wb, XLSX.utils.json_to_sheet(ringkas), 'Ringkasan_Unit');

  const filePrefix = isSelectedMode ? 'Export_Terpilih_Sertifikasi_TDC' : 'Laporan_Sertifikasi_TDC';
  XLSX.writeFile(wb, `${filePrefix}_${toIsoDate(todayWib())}.xlsx`);

  // Jika user menekan "Export terpilih", unduh juga berkas PDF dari item yang dipilih (dapat Excel + PDF sekaligus)
  if (isSelectedMode) {
    const withPdf = rows.filter((s) => s.has_pdf && s.file_pdf_path);
    for (const item of withPdf) {
      await downloadItem(item, 'sertifikasi');
    }
    toast.ok(
      withPdf.length
        ? `File Excel (${rows.length} baris siap import) dan ${withPdf.length} berkas PDF berhasil diunduh.`
        : `File Excel (${rows.length} baris siap import) berhasil diunduh (item terpilih belum memiliki scan PDF).`,
      'Export Terpilih Selesai',
    );
  }
}

// ------------------------------------------------------------------ FASE 5 (WAVE 3): Bulk Audit Checker & Tagihan VO
let lastAuditResult = null;
let activeAuditTab = 'ALL';

/** Buka modal Audit Massal daftar nama WA atau Excel VO terhadap database dan katalog FTP. */
function openBulkAuditModal() {
  lastAuditResult = null;
  activeAuditTab = 'ALL';
  openModal(`<h3>${ICON.search} Cek Massal Daftar Nama WA / Audit Excel &amp; Rekap Tagihan VO</h3>
    <p class="note">Otomasi pemeriksaan daftar personil unit (PLTU Tidore, Sofifi, Bawean, MONEV SKTTK, atau Tagihan VO) terhadap <b>Database Aktif</b> dan <b>82.989 Berkas Katalog FTP Synology</b> sekaligus dalam 1 detik.</p>
    <div class="form-grid two">
      <label class="field full">
        <span>1. Paste Daftar Nama / NID dari Chat WhatsApp (opsional jika unggah Excel)</span>
        <textarea id="auditRawText" rows="5" placeholder="Contoh paste dari chat WA Mas Risanto / Mas Satria:&#10;1. Sahbudin Mahifa (Ahli K3 Kimia)&#10;2. 9510004D - Budi Santoso - Pemeliharaan Turbin&#10;3. Sekar Ayu Ningrum (Pengoperasian Generator)"></textarea>
      </label>
      <label class="field">
        <span>Filter Kata Kunci Kompetensi / Sertifikat (opsional)</span>
        <input id="auditFilterJenis" placeholder="mis. Ahli K3 Umum, PMK D, Turbin, BNSP...">
      </label>
      <div class="field">
        <span>2. Atau Unggah Excel Personil Unit / Tagihan VO (.xlsx/.csv)</span>
        <label class="upload-box full" for="auditExcelFile">
          <span class="upload-ico">${ICON.upload}</span>
          <b id="auditExcelFileLabel">Pilih file Excel Unit / MONEV / DataVO (.xlsx / .csv)</b>
          <small>Mendukung multi-sheet (Data VO + Peserta) &amp; tabel daftar nama</small>
          <input type="file" id="auditExcelFile" class="visually-hidden" accept=".xlsx,.xls,.xlsm,.csv" data-change="pickBulkAuditFile">
        </label>
      </div>
    </div>
    <div class="modal-actions">
      <button type="button" class="btn btn-outline" data-action="closeModal">Tutup</button>
      <button type="button" class="btn btn-primary" id="btnRunBulkAudit" data-action="runBulkAuditCheck">${ICON.check} Jalankan Pemeriksaan Massal</button>
    </div>
    <div id="bulkAuditResultArea" hidden>
      <hr style="border:0; border-top:1px solid var(--border-color); margin:16px 0;">
      <div class="kpi-grid kpi-4" id="bulkAuditKpiGrid"></div>
      <div class="toolbar" style="justify-content:space-between;">
        <div class="tab-pill-group">
          <button type="button" class="tab-pill-btn active" data-action="filterBulkAuditTab" data-tab="ALL">Semua</button>
          <button type="button" class="tab-pill-btn" data-action="filterBulkAuditTab" data-tab="TIDAK_ADA">${ICON.slash} Tidak Ada (Kuning)</button>
          <button type="button" class="tab-pill-btn" data-action="filterBulkAuditTab" data-tab="HANYA_LISENSI_ATAU_BEDA">${ICON.alertCircle} Hanya Lisensi / Beda</button>
          <button type="button" class="tab-pill-btn" data-action="filterBulkAuditTab" data-tab="EXPIRED">${ICON.xCircle} Expired</button>
          <button type="button" class="tab-pill-btn" data-action="filterBulkAuditTab" data-tab="ADA_AKTIF">${ICON.checkCircle} Ada &amp; Aktif</button>
        </div>
        <div class="btn-row">
          <button type="button" class="btn btn-outline btn-sm" data-action="copyBulkAuditWaReport">${ICON.copy} Salin Laporan WA</button>
          <button type="button" class="btn btn-outline btn-sm" data-action="downloadBulkAuditExcel">${ICON.table} Unduh Excel (Tanda Kuning)</button>
          <button type="button" class="btn btn-primary btn-sm" data-action="downloadBulkAuditZip">${ICON.archive} Unduh Semua PDF (.ZIP VO)</button>
        </div>
      </div>
      <div class="table-scroll-container-sm"><table class="mini-table" id="bulkAuditTable"></table></div>
      <label class="field full" style="margin-top:12px;">
        <span>Pratinjau Format Laporan WhatsApp (Siap Copy-Paste ke Grup Magang TDC)</span>
        <textarea id="bulkAuditWaPreview" rows="6" readonly></textarea>
      </label>
    </div>`, { wide: true, label: 'Cek Massal & Audit FTP' });
}

function pickBulkAuditFile(el) {
  const f = el.files && el.files[0];
  const lbl = byId('auditExcelFileLabel');
  if (lbl) lbl.textContent = f ? `${f.name} (${Math.max(1, Math.round(f.size / 1024))} KB)` : 'Pilih file Excel Unit / MONEV / DataVO (.xlsx / .csv)';
}

function renderBulkAuditResults() {
  if (!lastAuditResult) return;
  const area = byId('bulkAuditResultArea');
  if (area) area.hidden = false;
  const sum = lastAuditResult.summary || {};
  const kpi = byId('bulkAuditKpiGrid');
  if (kpi) {
    kpi.innerHTML = [
      ['', 'Ada &amp; Aktif', sum.ADA_AKTIF || 0],
      ['warn', 'Hanya Lisensi / Beda', sum.HANYA_LISENSI_ATAU_BEDA || 0],
      ['danger', 'Sudah Expired', sum.EXPIRED || 0],
      ['warn', 'Tidak Ada (Kuning)', sum.TIDAK_ADA || 0],
    ].map(([cls, label, num]) => `<div class="kpi ${cls}"><div class="num">${num}</div><div class="label">${label}</div></div>`).join('');
  }
  const items = (lastAuditResult.items || []).filter((it) => activeAuditTab === 'ALL' || it.status_audit === activeAuditTab);
  const badgeMap = {
    ADA_AKTIF: `<span class="status aktif">${ICON.checkCircle} Ada &amp; Aktif</span>`,
    HANYA_LISENSI_ATAU_BEDA: `<span class="status warn">${ICON.alertCircle} Hanya Lisensi / Beda</span>`,
    EXPIRED: `<span class="status expired">${ICON.xCircle} Expired</span>`,
    TIDAK_ADA: `<span class="status warn">${ICON.slash} Tidak Ada di DB/FTP</span>`,
  };
  const tbl = byId('bulkAuditTable');
  if (tbl) {
    tbl.innerHTML = `<thead><tr><th>No</th><th>Peserta &amp; Unit</th><th>Kompetensi / Kegiatan VO</th><th>Status Audit</th><th>Sertifikat Ditemukan &amp; Masa Berlaku</th><th>Lokasi Path FTP / DB</th></tr></thead>
      <tbody>${items.length ? items.map((it) => `<tr>
        <td>${it.no}</td>
        <td><b>${esc(it.nama)}</b><small class="muted-block">${esc(it.nid)} · ${esc(it.unit)}</small></td>
        <td><b>${esc(it.jenis_dicari)}</b><small class="muted-block">VO: ${esc(it.kegiatan_vo || '-')}</small></td>
        <td>${badgeMap[it.status_audit] || esc(it.status_audit)}</td>
        <td><b>${esc(it.judul_ditemukan)}</b><small class="muted-block">${esc(it.nomor_sertifikat)} · Terbit: ${esc(it.tgl_terbit)} · Exp: ${esc(it.tgl_expired)}</small></td>
        <td class="wrap-any"><code>${esc(it.ftp_path || '-')}</code><small class="muted-block">${esc(it.keterangan)}</small></td>
      </tr>`).join('') : emptyRow(6, 'Tidak ada peserta pada kategori status ini.')}</tbody>`;
  }
  const waBox = byId('bulkAuditWaPreview');
  if (waBox) waBox.value = lastAuditResult.wa_report_text || '';
}

async function runBulkAuditCheck(btn) {
  const rawText = (byId('auditRawText')?.value || '').trim();
  const filterJenis = (byId('auditFilterJenis')?.value || '').trim();
  const fileEl = byId('auditExcelFile');
  const file = fileEl && fileEl.files && fileEl.files[0];
  if (!rawText && !file) {
    return toast.warn('Masukkan daftar nama di kotak teks WA atau pilih file Excel terlebih dahulu.', 'Input Kosong');
  }
  await withBusy(btn, 'Memeriksa DB + 82.989 FTP...', async () => {
    try {
      const fd = new FormData();
      if (rawText) fd.append('raw_text', rawText);
      if (filterJenis) fd.append('filter_jenis', filterJenis);
      if (file) fd.append('file', file, file.name);
      lastAuditResult = await api.upload('/api/sertifikasi/bulk-audit-check', fd);
      activeAuditTab = 'ALL';
      renderBulkAuditResults();
      toast.ok(`${lastAuditResult.total || 0} personil selesai diperiksa terhadap DB & 82.989 berkas FTP.`, 'Audit Massal Selesai');
    } catch (e) {
      toast.err(e.message, 'Gagal Menjalankan Audit');
    }
  });
}

function filterBulkAuditTab(el) {
  activeAuditTab = el.dataset.tab || 'ALL';
  document.querySelectorAll('#bulkAuditResultArea .tab-pill-btn').forEach((b) => {
    b.classList.toggle('active', b.dataset.tab === activeAuditTab);
  });
  renderBulkAuditResults();
}

async function copyBulkAuditWaReport() {
  const text = byId('bulkAuditWaPreview')?.value || lastAuditResult?.wa_report_text || '';
  if (!text) return toast.info('Jalankan pemeriksaan terlebih dahulu.');
  try {
    await navigator.clipboard.writeText(text);
    toast.ok('Format laporan WhatsApp berhasil disalin ke clipboard! Siap di-paste ke grup WA.', 'Laporan WA Tersalin');
  } catch (_) {
    const box = byId('bulkAuditWaPreview');
    if (box) { box.select(); document.execCommand('copy'); }
    toast.ok('Laporan WhatsApp disalin.', 'Tersalin');
  }
}

async function downloadBulkAuditExcel(btn) {
  if (!lastAuditResult || !lastAuditResult.items || !lastAuditResult.items.length) {
    return toast.info('Jalankan pemeriksaan terlebih dahulu.');
  }
  await withBusy(btn, 'Menyiapkan Excel...', async () => {
    try {
      const res = await api.post('/api/sertifikasi/bulk-audit-export-excel', {
        items: lastAuditResult.items,
        filter_jenis: (byId('auditFilterJenis')?.value || '').trim(),
      }, { raw: true, timeout: 60000 });
      const blob = await res.blob();
      const a = document.createElement('a');
      a.href = URL.createObjectURL(blob);
      a.download = filenameFromDisposition(res.headers.get('content-disposition'), `Hasil_Audit_TDC_Highlight_Kuning_${toIsoDate(todayWib())}.xlsx`);
      document.body.appendChild(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(a.href), 5000);
      toast.ok('File Excel dengan highlight warna kuning otomatis berhasil diunduh.', 'Excel Audit Diunduh');
    } catch (e) {
      toast.err(e.message, 'Gagal Mengunduh Excel Audit');
    }
  });
}

async function downloadBulkAuditZip(btn) {
  if (!lastAuditResult || !lastAuditResult.items || !lastAuditResult.items.length) {
    return toast.info('Jalankan pemeriksaan terlebih dahulu.');
  }
  await withBusy(btn, 'Mengemas ZIP VO...', async () => {
    try {
      const res = await api.post('/api/sertifikasi/bulk-audit-download-zip', {
        items: lastAuditResult.items,
        group_by_vo: true,
        filter_jenis: (byId('auditFilterJenis')?.value || '').trim(),
      }, { raw: true, timeout: 120000 });
      const blob = await res.blob();
      const a = document.createElement('a');
      a.href = URL.createObjectURL(blob);
      a.download = filenameFromDisposition(res.headers.get('content-disposition'), `Paket_Tagihan_VO_Audit_TDC_${toIsoDate(todayWib())}.zip`);
      document.body.appendChild(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(a.href), 5000);
      toast.ok('Paket ZIP berisi folder PDF per Kegiatan VO + Excel Gabungan + Excel per Peserta berhasil diunduh.', 'ZIP Tagihan VO Selesai');
    } catch (e) {
      toast.err(e.message, 'Gagal Mengunduh ZIP Audit');
    }
  });
}

/** Daftarkan view sertifikasi beserta seluruh aksi CRUD, perpanjangan, FTP, dan Bulk Audit VO. */
export function initSertifikasi() {
  registerView('sertifikasi', renderSertTable);
  registerActions({
    renderSertTable: () => { state.page.sert = 1; renderSertTable(); },
    clearSertRange: () => { state.sertRange = null; renderSertTable(); },
    toggleSelectSert: (el) => { if (el.checked) state.selected.add(el.dataset.id); else state.selected.delete(el.dataset.id); updateSelectionUi(); },
    toggleSelectAllSert: (el) => {
      const pg = paginate(filteredSertifikasi(), state.page.sert);
      pg.items.forEach((s) => (el.checked ? state.selected.add(s.id) : state.selected.delete(s.id)));
      renderSertTable();
    },
    clearSelectionSert: () => { state.selected.clear(); renderSertTable(); },
    openUploadSert,
    filterKodeSertOptions,
    handleKodeSertChange,
    toggleCustomMasterSert,
    cancelCustomMasterSert,
    updateSertPreview,
    saveSertifikasi,
    openRenew,
    updateRenewPreview,
    saveRenew,
    openRiwayat,
    cariArsipFtp,
    hapusSertifikasi,
    hapusSertifikasiTerpilih: hapusTerpilih,
    unduhSertifikasiTerpilih: unduhTerpilih,
    exportSertExcel: exportExcel,
    openBulkAuditModal,
    pickBulkAuditFile,
    runBulkAuditCheck,
    filterBulkAuditTab,
    copyBulkAuditWaReport,
    downloadBulkAuditExcel,
    downloadBulkAuditZip,
    gotoImport: () => activateView('import'),
    toggleAdvancedFilter: () => {
      const el = byId('sertAdvancedFilters');
      const btn = byId('btnToggleAdvFilter');
      if (el) {
        const isHidden = el.hasAttribute('hidden');
        if (isHidden) {
          el.removeAttribute('hidden');
          if (btn) btn.classList.add('active');
        } else {
          el.setAttribute('hidden', '');
          if (btn) btn.classList.remove('active');
        }
      }
    },
  });
}
