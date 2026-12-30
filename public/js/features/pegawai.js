/* ============================================================================
 * KATEGORI        : FRONTEND FITUR - DATA PEGAWAI & MUTASI SDM
 * FUNGSI          : Manajemen tabel pegawai paginasi server, dossier personil,
 *                   soft-delete/restore Admin, export Excel, dan sinkron Ellipse/Sheet.
 * CARI            : [CARI: data pegawai, detail personil, mutasi ellipse, sinkron google sheet, pulihkan pegawai]
 * TITIK UBAH UTAMA: renderPegTable, personilHtml, openEllipseSyncModal, runEllipseFileSync, syncGoogleSheetNow, initPegawai
 * ============================================================================ */

/** Data Pegawai: tabel, tambah/ubah, detail personil, hapus (soft delete) & pulihkan (Admin), export per pegawai. */
import { api, filenameFromDisposition } from '../core/api.js';
import { state, canManage, isAdmin, isViewer } from '../core/store.js';
import { registerActions } from '../core/actions.js';
import { registerView } from '../core/session.js';
import { syncData, mapPegawai, mapSertifikasi, mapRiwayat, mapPelatihan } from '../core/data.js';
import { openModal, closeModal, isModalOpen, confirmDialog, withBusy } from '../ui/modal.js';
import { toast } from '../ui/toast.js';
import { paginate, pagerHtml, emptyRow } from '../ui/table.js';
import { statusPill } from '../ui/charts.js';
import { ICON } from '../ui/icons.js';
import { esc, byId } from '../utils/html.js';
import { fmtDate, toIsoDate } from '../utils/date.js';
import { compareActiveFirst, isArchivedExpired } from '../utils/sort.js';
import { formatEmailDisplay, formatNidDisplay, isPlaceholderEmail, isSyntheticNid, nidDisplayHtml } from '../utils/filename.js';
import { ensureXlsx } from '../utils/xlsx_loader.js';
import { fetchSubfolderLampiranCounts } from './lampiran.js';

let deletedList = null; // pegawai terhapus (khusus Admin, dimuat saat diminta)

function filtered() {
  const q = (byId('pegSearch')?.value || '').trim().toLowerCase();
  const unit = byId('pegUnitFilter')?.value || '';
  let rows = state.pegawai;
  if (q) rows = rows.filter((p) => `${p.nama} ${p.nid} ${p.email} ${p.unit} ${p.kode_jabatan}`.toLowerCase().includes(q));
  if (unit) rows = rows.filter((p) => p.unit === unit);
  return rows.slice().sort((a, b) => a.nama.localeCompare(b.nama, 'id'));
}

let pegReqSeq = 0;

function paintPegRows(tbl, pg, can, hasAnyData) {
  const certCount = {}; state.sertifikasi.forEach((s) => { if (!s.is_history) certCount[s.nid] = (certCount[s.nid] || 0) + 1; });
  const pelCount = {}; state.pelatihan.forEach((l) => { pelCount[l.nid] = (pelCount[l.nid] || 0) + 1; });
  const allChecked = pg.items.length > 0 && pg.items.every((p) => state.selectedPeg.has(p.nid));
  tbl.innerHTML = `<thead><tr>${can ? `<th class="sel-col"><input type="checkbox" aria-label="Pilih semua" data-change="toggleSelectAllPeg" ${allChecked ? 'checked' : ''}></th>` : ''}
    <th>Pegawai</th><th>Unit kerja</th><th>Jabatan</th><th>Email korporat</th><th class="num-col">Sertifikat / Pelatihan</th><th>Aksi</th></tr></thead><tbody>${
    pg.items.length ? pg.items.map((p) => {
      const sc = p.jumlah_sertifikasi !== null && p.jumlah_sertifikasi !== undefined ? Number(p.jumlah_sertifikasi) : (certCount[p.nid] || 0);
      const pc = p.jumlah_pelatihan !== null && p.jumlah_pelatihan !== undefined ? Number(p.jumlah_pelatihan) : (pelCount[p.nid] || 0);
      const rc = Number(p.jumlah_riwayat || 0);
      const totalDocs = sc + pc + rc;
      const docCell = totalDocs > 0
        ? `<b>${sc}</b> sert · ${pc} pel${rc > 0 ? `<small class="muted-block">+${rc} riwayat</small>` : ''}`
        : `0<small class="muted-block" title="Tidak memiliki file sertifikat/pelatihan. Sumber data: Data Master SDM (Ellipse / pegawai.xls).">Belum ada file · Master SDM</small>`;
      return `<tr>
      ${can ? `<td class="sel-col"><input type="checkbox" aria-label="Pilih ${esc(p.nama)}" data-change="toggleSelectPeg" data-nid="${esc(p.nid)}" ${state.selectedPeg.has(p.nid) ? 'checked' : ''}></td>` : ''}
      <td><button type="button" class="link-cell" data-action="openPersonil" data-nid="${esc(p.nid)}"><b>${esc(p.nama)}</b><small>${nidDisplayHtml(p.nid, esc)}</small></button></td>
      <td>${esc(p.unit || '-')}</td>
      <td>${p.kode_jabatan && p.kode_jabatan !== 'BELUM-DITENTUKAN' ? `${esc(p.jabatan)}<small class="muted-block">${esc(p.kode_jabatan)}</small>` : '<span class="kode-missing">Belum ditentukan</span>'}</td>
      <td class="wrap-any">${esc(formatEmailDisplay(p.email, '-'))}</td><td class="num-col">${docCell}</td>
      <td class="nowrap row-actions">
        <button class="btn btn-outline btn-sm" data-action="openPersonil" data-nid="${esc(p.nid)}">Detail</button>
        <button class="icon-btn" title="Ubah data pegawai" aria-label="Ubah" data-action="openPegawaiForm" data-nid="${esc(p.nid)}" ${can ? '' : 'hidden'}>${ICON.edit}</button>
        <button class="icon-btn danger" title="Hapus pegawai (dapat dipulihkan Admin)" aria-label="Hapus" data-action="hapusPegawai" data-nid="${esc(p.nid)}" ${can ? '' : 'hidden'}>${ICON.trash}</button>
      </td></tr>`;
    }).join('') : emptyRow(can ? 7 : 6, hasAnyData ? 'Tidak ada pegawai yang cocok.' : 'Belum ada data pegawai. Tambahkan manual atau lewat Bulk Import.')}</tbody>`;
  byId('pegPager').innerHTML = pagerHtml('peg', pg);
  const bar = byId('pegBulkBar');
  if (bar) { bar.hidden = state.selectedPeg.size === 0; byId('pegBulkCount').textContent = `${state.selectedPeg.size} dipilih`; }
  const delWrap = byId('pegDeletedWrap');
  if (delWrap) delWrap.hidden = !isAdmin();
  renderDeleted();
}

/** Render tabel pegawai dengan filter unit dan fallback paginasi server-side. */
export async function renderPegTable() {
  const tbl = byId('pegTable');
  if (!tbl) return;
  const sel = byId('pegUnitFilter');
  if (sel) {
    const prev = sel.value;
    const dashUnits = (state.dashboard?.per_unit || []).map((u) => u.unit_kerja);
    const units = [...new Set([...state.pegawai.map((p) => p.unit), ...dashUnits].filter(Boolean))].sort();
    sel.innerHTML = `<option value="">Semua unit</option>${units.map((u) => `<option value="${esc(u)}">${esc(u)}</option>`).join('')}`;
    if (units.includes(prev)) sel.value = prev;
  }

  const can = canManage();
  const hasMoreServer = Boolean(state.pagination?.pegawai?.has_more);
  const curPage = Math.max(1, state.page.peg || 1);
  const q = (byId('pegSearch')?.value || '').trim();
  const unit = byId('pegUnitFilter')?.value || '';

  if (hasMoreServer || curPage > 1) {
    const reqId = ++pegReqSeq;
    const params = new URLSearchParams({ page: String(curPage), limit: '50' });
    if (q) params.set('q', q);
    if (unit) params.set('unit_kerja', unit);
    try {
      const res = await api.get(`/api/pegawai?${params.toString()}`);
      if (reqId !== pegReqSeq) return;
      const items = (res.data || []).map(mapPegawai);
      const total = Number(res.total || 0);
      const limit = Number(res.limit || 50);
      const page = Number(res.page || curPage);
      const pages = Number(res.pages || Math.max(1, Math.ceil(total / limit)));
      state.page.peg = page;
      paintPegRows(tbl, {
        page, pages, total, items,
        from: total ? (page - 1) * limit + 1 : 0,
        to: Math.min(page * limit, total),
      }, can, total > 0 || state.pegawai.length > 0);
      return;
    } catch (_err) {
      if (reqId !== pegReqSeq) return;
    }
  }

  const rows = filtered();
  const pg = paginate(rows, curPage);
  state.page.peg = pg.page;
  paintPegRows(tbl, pg, can, state.pegawai.length > 0);
}

function renderDeleted() {
  const tbl = byId('pegDeletedTable');
  if (!tbl) return;
  if (!deletedList) { tbl.innerHTML = ''; return; }
  tbl.innerHTML = `<thead><tr><th>Pegawai</th><th>Unit</th><th>Aksi</th></tr></thead><tbody>${
    deletedList.length ? deletedList.map((p) => `<tr><td><b>${esc(p.nama)}</b> <small>${nidDisplayHtml(p.nid, esc)}</small></td><td>${esc(p.unit)}</td>
      <td><button class="btn btn-outline btn-sm" data-action="restorePegawai" data-id="${p.id_pegawai}">${ICON.restore} Pulihkan</button></td></tr>`).join('')
      : emptyRow(3, 'Tidak ada pegawai yang dihapus.')}</tbody>`;
}

async function loadDeleted(btn) {
  await withBusy(btn, 'Memuat...', async () => {
    try {
      const r = await api.get('/api/pegawai?include_deleted=true');
      deletedList = (r.data || []).map(mapPegawai).filter((p) => p.deleted);
      renderDeleted();
    } catch (e) { toast.err(e.message); }
  });
}

async function openPegawaiForm(el) {
  if (!canManage()) return;
  const p = el && el.dataset.nid ? state.pegawai.find((x) => x.nid === el.dataset.nid) : null;
  const isSyn = Boolean(p && isSyntheticNid(p.nid));
  const nidInputVal = p ? (isSyn ? '' : p.nid) : '';
  const emailInputVal = p ? formatEmailDisplay(p.email, '') : '';
  let jab = state.jabatan;
  if (!jab.length) { try { jab = (await api.get('/api/jabatan')).data || []; state.jabatan = jab; } catch { jab = []; } }
  openModal(`<h3>${p ? 'Ubah data pegawai' : 'Tambah pegawai'}</h3>
    ${isSyn ? `<div class="callout warn"><b>Pegawai Tanpa NID:</b> Isi <b>NID Resmi</b> di bawah untuk mempromosikan pegawai ini, atau gunakan tombol <b>Gabung ke Pegawai Ber-NID</b> bila datanya sudah terdaftar pada NID resmi.</div>` : ''}
    <div class="form-grid two">
      <label class="field"><span>NID ${isSyn ? '(isi NID resmi untuk promosi)' : '<b class="req">*</b>'}</span><input id="fPegNid" value="${esc(nidInputVal)}" ${p && !isSyn ? 'readonly' : ''} placeholder="${isSyn ? 'Kosongkan jika belum ada NID resmi' : ''}" autocomplete="off"></label>
      <label class="field"><span>Nama lengkap <b class="req">*</b></span><input id="fPegNama" value="${esc(p ? p.nama : '')}"></label>
      <label class="field full"><span>Email korporat (opsional — kosongkan untuk default NID@pln-npservices.com)</span><input id="fPegEmail" type="email" value="${esc(emailInputVal)}" placeholder="NID@pln-npservices.com (otomatis jika dikosongkan)"></label>
      <label class="field"><span>Kode jabatan <b class="req">*</b></span><select id="fPegJabatan">${jab.map((j) => `<option value="${j.id_jabatan}" ${p && p.id_jabatan === j.id_jabatan ? 'selected' : ''}>${esc(j.kode_jabatan)} — ${esc(j.nama_jabatan)}</option>`).join('') || '<option value="">(Master jabatan kosong)</option>'}</select></label>
      <label class="field"><span>Unit kerja</span><input id="fPegUnit" value="${esc(p ? p.unit : '')}" placeholder="mis. UP Gresik"></label>
    </div>
    <div class="modal-actions">
      ${isSyn ? `<button type="button" class="btn btn-outline" data-action="openMergePegawai" data-id="${p.id_pegawai}">Gabung ke Pegawai Ber-NID</button>` : ''}
      <button type="button" class="btn btn-outline" data-action="closeModal">Batal</button>
      <button type="button" class="btn btn-primary" id="btnSavePegawai" data-action="savePegawai" data-id="${p ? p.id_pegawai : ''}">Simpan</button></div>`, { label: 'Data pegawai' });
}

async function savePegawai(btn) {
  const id = btn.dataset.id;
  const origPeg = id ? state.pegawai.find((x) => String(x.id_pegawai) === String(id)) : null;
  const isOrigSyn = Boolean(origPeg && isSyntheticNid(origPeg.nid));
  const rawNid = byId('fPegNid').value.trim().toUpperCase();
  const rawEmail = byId('fPegEmail').value.trim().toLowerCase();
  const nama = byId('fPegNama').value.trim();
  const idJab = Number(byId('fPegJabatan').value);
  const unit = byId('fPegUnit').value.trim() || 'Belum ditentukan';

  if (!nama) return toast.warn('Nama lengkap wajib diisi.', 'Data Belum Lengkap');
  if (!idJab) return toast.warn('Pilih kode jabatan.', 'Data Belum Lengkap');
  if (rawEmail && (isPlaceholderEmail(rawEmail) || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(rawEmail))) {
    return toast.warn('Format email korporat tidak valid.', 'Data Belum Lengkap');
  }
  if (!isOrigSyn) {
    if (!rawNid) return toast.warn('NID dan nama lengkap wajib diisi.', 'Data Belum Lengkap');
  } else if (rawNid && isSyntheticNid(rawNid)) {
    return toast.warn('Masukkan NID resmi (bukan NON-NID) atau kosongkan.', 'NID Tidak Valid');
  }

  const body = {
    nid: rawNid || (isOrigSyn ? origPeg.nid : ''),
    nama_lengkap: nama,
    id_jabatan: idJab,
    unit_kerja: unit,
  };
  if (rawEmail || (id && !isOrigSyn)) body.email_korporat = rawEmail;

  await withBusy(btn, 'Menyimpan...', async () => {
    try {
      if (id) await api.put(`/api/pegawai/${id}`, body); else await api.post('/api/pegawai', { ...body, status_aktif: 1 });
      closeModal();
      toast.ok(`Data ${body.nama_lengkap} (${formatNidDisplay(body.nid, 'Tanpa NID')}) tersimpan.`);
      await syncData({ silent: true });
    } catch (e) { toast.err(e.message, 'Gagal Menyimpan'); }
  });
}

function openMergePegawai(el) {
  if (!canManage()) return;
  const srcId = Number(el?.dataset?.id || 0);
  const src = state.pegawai.find((x) => Number(x.id_pegawai) === srcId);
  if (!src || !isSyntheticNid(src.nid)) return toast.warn('Hanya pegawai Tanpa NID yang dapat digabungkan.');
  const targets = state.pegawai
    .filter((x) => !isSyntheticNid(x.nid) && Number(x.id_pegawai) !== srcId)
    .sort((a, b) => a.nama.localeCompare(b.nama, 'id'));
  if (!targets.length) return toast.warn('Belum ada pegawai ber-NID resmi sebagai target penggabungan.');
  const normSrc = src.nama.trim().toLowerCase();
  const suggested = targets.find((t) => t.nama.trim().toLowerCase() === normSrc);
  openModal(`<h3>Gabung Pegawai Tanpa NID ke Pegawai Ber-NID</h3>
    <div class="callout warn">Seluruh sertifikat, riwayat, pelatihan, dan scan PDF milik <b>${esc(src.nama)}</b> <span class="badge-non-nid">Tanpa NID</span> akan dipindahkan secara atomik ke pegawai ber-NID resmi yang dipilih, lalu entri Tanpa NID ini di-soft-delete.</div>
    <div class="form-grid">
      <label class="field"><span>Pilih pegawai target ber-NID resmi <b class="req">*</b></span>
        <select id="fMergeTargetId">
          <option value="">— Pilih pegawai ber-NID resmi —</option>
          ${targets.map((t) => `<option value="${t.id_pegawai}" ${suggested && suggested.id_pegawai === t.id_pegawai ? 'selected' : ''}>${esc(t.nid)} — ${esc(t.nama)}${t.unit ? ` (${esc(t.unit)})` : ''}</option>`).join('')}
        </select>
      </label>
    </div>
    <div class="modal-actions">
      <button type="button" class="btn btn-outline" data-action="closeModal">Batal</button>
      <button type="button" class="btn btn-primary" id="btnExecMergePegawai" data-action="submitMergePegawai" data-id="${src.id_pegawai}">Gabungkan Sekarang</button>
    </div>`, { label: 'Gabung pegawai' });
}

async function submitMergePegawai(btn) {
  const srcId = Number(btn?.dataset?.id || 0);
  const tgtId = Number(byId('fMergeTargetId')?.value || 0);
  if (!srcId || !tgtId) return toast.warn('Pilih pegawai target ber-NID resmi terlebih dahulu.');
  await withBusy(btn, 'Menggabungkan...', async () => {
    try {
      const r = await api.post(`/api/pegawai/${srcId}/merge-to/${tgtId}`, {});
      closeModal();
      toast.ok(r.message || 'Data pegawai berhasil digabungkan.', 'Penggabungan Selesai');
      await syncData({ silent: true });
    } catch (e) { toast.err(e.message, 'Gagal Menggabungkan'); }
  });
}

async function hapusPegawai(el) {
  const p = state.pegawai.find((x) => x.nid === el.dataset.nid);
  if (!p) return;
  if (!(await confirmDialog(`Hapus ${p.nama} (${formatNidDisplay(p.nid, 'Tanpa NID')}) dari daftar pegawai?\nData sertifikat, riwayat & scan tetap diarsipkan, akun loginnya dinonaktifkan, dan pengingat email berhenti. Admin dapat memulihkannya.`, { title: 'Hapus Pegawai', confirmText: 'Ya, Hapus' }))) return;
  try { const r = await api.del(`/api/pegawai/${p.id_pegawai}`); state.selectedPeg.delete(p.nid); toast.ok(r.message); deletedList = null; await syncData({ silent: true }); }
  catch (e) { toast.err(e.message, 'Gagal Menghapus'); }
}

async function hapusTerpilih() {
  const ids = [...state.selectedPeg].map((nid) => state.pegawai.find((p) => p.nid === nid)).filter(Boolean).map((p) => p.id_pegawai);
  if (!ids.length || !(await confirmDialog(`${ids.length} pegawai terpilih akan dihapus dari daftar (data sertifikat tetap diarsipkan). Lanjutkan?`))) return;
  try { const r = await api.post('/api/pegawai/bulk-delete', { ids }); state.selectedPeg.clear(); toast.ok(r.message); deletedList = null; await syncData({ silent: true }); }
  catch (e) { toast.err(e.message, 'Gagal Menghapus'); }
}

async function restorePegawai(el) {
  try { const r = await api.post(`/api/pegawai/${el.dataset.id}/restore`); toast.ok(r.message); deletedList = deletedList.filter((p) => String(p.id_pegawai) !== el.dataset.id); await syncData({ silent: true }); }
  catch (e) { toast.err(e.message, 'Gagal Memulihkan'); }
}

// ------------------------------------------------------------------ detail personil
let personilReqSeq = 0;

function normNidKey(nid) {
  return String(nid || '').trim().toUpperCase();
}

function mergePegawaiCache(peg) {
  if (!peg) return;
  const idx = state.pegawai.findIndex((x) => (
    (peg.id_pegawai && Number(x.id_pegawai) === Number(peg.id_pegawai))
    || normNidKey(x.nid) === normNidKey(peg.nid)
  ));
  if (idx >= 0) state.pegawai[idx] = peg;
  else state.pegawai.push(peg);
}

function upsertById(list, items) {
  if (!Array.isArray(list) || !Array.isArray(items) || !items.length) return;
  const indexById = new Map();
  list.forEach((item, idx) => { indexById.set(item.id, idx); });
  items.forEach((item) => {
    const idx = indexById.get(item.id);
    if (idx !== undefined) list[idx] = item;
    else {
      indexById.set(item.id, list.length);
      list.push(item);
    }
  });
}

function mergeSertCache(items) {
  upsertById(state.sertifikasi, items);
}

function mergeRiwayatCache(items) {
  if (!Array.isArray(state._riwayatCache)) state._riwayatCache = [];
  upsertById(state._riwayatCache, items);
}

function mergePelatihanCache(items) {
  upsertById(state.pelatihan, items);
}

function dedupeById(items) {
  if (!Array.isArray(items) || !items.length) return [];
  const seen = new Map();
  items.forEach((item) => {
    if (!item) return;
    if (item.id !== undefined && item.id !== null) seen.set(item.id, item);
    else seen.set(Symbol(), item);
  });
  return [...seen.values()];
}

async function fetchAllPages(basePath, mapper, maxPages = 10) {
  const items = [];
  for (let page = 1; page <= maxPages; page += 1) {
    const url = page === 1
      ? basePath
      : `${basePath}${basePath.includes('?') ? '&' : '?'}page=${page}`;
    const res = await api.get(url);
    const batch = Array.isArray(res?.data) ? res.data.map(mapper) : [];
    items.push(...batch);
    if (res?.has_more !== true) break;
  }
  return items;
}

/** Muat profil & portofolio lengkap pegawai secara segar dari server saat id_pegawai tersedia. */
export async function loadPersonilBundle(nid, { forceFetch = false } = {}) {
  const targetNid = String(nid || '').trim();
  if (!targetNid) return null;
  const targetKey = normNidKey(targetNid);
  let p = state.pegawai.find((x) => normNidKey(x.nid) === targetKey) || null;

  if (!p && state.currentUser && normNidKey(state.currentUser.nid) === targetKey) {
    p = state.currentUser;
  }

  if (!p || (forceFetch && !p.id_pegawai)) {
    const pegRes = await api.get(`/api/pegawai?search=${encodeURIComponent(targetNid)}&limit=20`);
    const found = (pegRes?.data || [])
      .map(mapPegawai)
      .find((x) => normNidKey(x.nid) === targetKey);
    if (found) {
      p = found;
      mergePegawaiCache(p);
    }
  }

  if (!p) return null;

  if (p.id_pegawai) {
    const pegIdQ = encodeURIComponent(p.id_pegawai);
    const [aktif, riwayat, rawLats] = await Promise.all([
      fetchAllPages(`/api/sertifikasi?id_pegawai=${pegIdQ}&limit=200&include_archived=true&sort=aktif_dulu`, mapSertifikasi),
      fetchAllPages(`/api/riwayat?id_pegawai=${pegIdQ}&limit=200`, mapRiwayat),
      fetchAllPages(`/api/pelatihan?id_pegawai=${pegIdQ}&limit=200`, mapPelatihan),
    ]);
    const certs = dedupeById([...aktif, ...riwayat]);
    const lats = dedupeById(rawLats);
    mergeSertCache(certs);
    mergeRiwayatCache(riwayat);
    mergePelatihanCache(lats);
    return { pegawai: p, certs, lats };
  }

  const certs = dedupeById([
    ...state.sertifikasi.filter((s) => normNidKey(s.nid) === targetKey),
    ...(Array.isArray(state._riwayatCache) ? state._riwayatCache.filter((s) => normNidKey(s.nid) === targetKey) : []),
  ]);
  const lats = dedupeById(state.pelatihan.filter((l) => normNidKey(l.nid) === targetKey));
  return { pegawai: p, certs, lats };
}

/** Bangun HTML lengkap dossier personil (sertifikat aktif, riwayat, pelatihan, aksi ekspor). */
export function personilHtml(p, { withActions = true, mode = 'all', certs, lats, lampiranCounts = {} } = {}) {
  const targetKey = normNidKey(p.nid);
  const rawCertRows = Array.isArray(certs)
    ? certs
    : [
        ...state.sertifikasi.filter((s) => normNidKey(s.nid) === targetKey),
        ...(Array.isArray(state._riwayatCache) ? state._riwayatCache.filter((s) => normNidKey(s.nid) === targetKey) : []),
      ];
  const certRows = dedupeById(rawCertRows);
  const aktif = certRows.filter((s) => !s.is_history && !isArchivedExpired(s)).sort(compareActiveFirst);
  const berlakuCount = aktif.filter((s) => s.status !== 'EXPIRED').length;
  const hist = certRows
    .filter((s) => s.is_history || isArchivedExpired(s))
    .slice()
    .sort((a, b) => ((b.tanggal_berlaku || b.tanggal_kegiatan || 0) - (a.tanggal_berlaku || a.tanggal_kegiatan || 0)));
  const latRows = dedupeById(Array.isArray(lats) ? lats : state.pelatihan.filter((l) => normNidKey(l.nid) === targetKey));
  const showSert = mode !== 'pelatihan';
  const showLat = mode !== 'sertifikasi';
  const portfolioSummary = mode === 'sertifikasi'
    ? `${berlakuCount} Berlaku / ${aktif.length} Sertifikat · ${hist.length} Arsip`
    : mode === 'pelatihan'
      ? `${latRows.length} Pelatihan`
      : `${berlakuCount} Berlaku / ${aktif.length} Sertifikat · ${hist.length} Arsip · ${latRows.length} Pelatihan`;
  const initials = String(p.nama || 'PN')
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((w) => w[0].toUpperCase())
    .join('');
  const pdfBtn = (x, kind) => `<button class="icon-btn pdf ${x.has_pdf ? '' : 'no-pdf'}" title="${x.has_pdf ? 'Pratinjau / unduh' : 'Belum ada scan'}" aria-label="PDF" data-action="previewPdf" data-id="${esc(x.id)}" data-kind="${kind}">${ICON.pdf}</button>`;
  const histBadge = (s) => (s.is_history
    ? `<span class="status history">Perpanjangan</span>${s.perpanjangan_ke ? ` <small class="muted">ke-${esc(s.perpanjangan_ke)}</small>` : ''}`
    : '<span class="status expired">Arsip &gt; 3 Thn</span>');
  const lampBtn = (x) => {
    const sub = x.subfolder_ftp || '';
    const cnt = Number(lampiranCounts[sub] || 0);
    return sub && cnt > 0
      ? `<div style="margin-top:4px;"><button type="button" class="badge-rc" style="cursor:pointer;" data-action="openLampiranBySubfolder" data-subfolder="${esc(sub)}" title="Buka lampiran kegiatan (${esc(sub)})">Lampiran (${cnt})</button></div>`
      : '';
  };
  const sertAktifSection = showSert ? `<div class="dossier-section">
      <div class="dossier-sec-head"><h4>Sertifikasi Kompetensi (Aktif Diutamakan)</h4><span class="muted">${berlakuCount} masih berlaku · ${aktif.length} total</span></div>
      <div class="table-scroll-container-sm"><table class="mini-table"><thead><tr><th>Judul Sertifikasi</th><th>Nomor Dokumen</th><th>Berlaku s/d</th><th>Status</th><th>PDF</th></tr></thead><tbody>${
        aktif.map((s) => `<tr><td><b>${esc(s.judul)}</b>${lampBtn(s)}</td><td><code>${esc(s.nomor_sertifikat)}</code></td><td class="nowrap">${fmtDate(s.tanggal_berlaku)}</td><td>${statusPill(s.status)}</td><td>${pdfBtn(s, 'sertifikasi')}</td></tr>`).join('') || emptyRow(5, 'Belum ada sertifikat.')}</tbody></table></div>
    </div>` : '';
  const sertHistSection = showSert ? `<div class="dossier-section">
      <div class="dossier-sec-head"><h4>Riwayat &amp; Arsip (&gt; 3 Thn / Perpanjangan)</h4><span class="muted">${hist.length} arsip</span></div>
      <div class="table-scroll-container-sm"><table class="mini-table"><thead><tr><th>Judul</th><th>Nomor</th><th>Periode</th><th>PDF</th></tr></thead><tbody>${
        hist.map((s) => `<tr><td><div>${esc(s.judul)}</div><div style="margin-top:4px;">${histBadge(s)}</div>${lampBtn(s)}</td><td><code>${esc(s.nomor_sertifikat)}</code></td><td class="nowrap">${fmtDate(s.tanggal_kegiatan)} – ${fmtDate(s.tanggal_berlaku)}</td><td>${pdfBtn(s, s.is_history ? 'riwayat' : 'sertifikasi')}</td></tr>`).join('') || emptyRow(4, 'Tidak ada riwayat.')}</tbody></table></div>
    </div>` : '';
  const latSection = showLat ? `<div class="dossier-section">
      <div class="dossier-sec-head"><h4>Riwayat Pelatihan</h4><span class="muted">${latRows.length} kegiatan</span></div>
      <div class="table-scroll-container-sm"><table class="mini-table"><thead><tr><th>Judul Pelatihan</th><th>Penyelenggara</th><th>Tanggal</th><th>PDF</th></tr></thead><tbody>${
        latRows.map((l) => `<tr><td>${esc(l.judul)}</td><td>${esc(l.provider)}</td><td class="nowrap">${fmtDate(l.tanggal_mulai)}</td><td>${pdfBtn(l, 'pelatihan')}</td></tr>`).join('') || emptyRow(4, 'Belum ada pelatihan.')}</tbody></table></div>
    </div>` : '';
  const noDocsBanner = (aktif.length === 0 && hist.length === 0 && latRows.length === 0)
    ? `<div class="cert-panel-box" style="padding:12px 14px;margin-bottom:12px;display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;">
        <div style="font-size:0.84rem;line-height:1.45;">
          <b>Tidak memiliki file sertifikat atau pelatihan.</b>
          <span class="muted"> Data pegawai ini berasal dari <b>${isSyntheticNid(p.nid) ? 'arsip Eksternal / Sertifikat Pemerintah (tanpa NID resmi)' : 'Data Master SDM (Ellipse / pegawai.xls)'}</b>. Bila peserta tercantum di berkas daftar hadir/SK/dokumen kolektif, bukti fisiknya dapat dicek di menu Lampiran Kegiatan.</span>
        </div>
        ${withActions ? `<button type="button" class="btn btn-outline btn-sm" data-action="navigate" data-view="lampiranKegiatan">Buka Lampiran Kegiatan</button>` : ''}
      </div>`
    : '';
  const bottomBlock = showSert && showLat
    ? `<div class="horiz-pair dossier-split">${sertHistSection}${latSection}</div>`
    : `${sertHistSection}${latSection}`;
  const sertAktifPdfCount = aktif.filter((s) => s.has_pdf).length;
  const histPdfCount = hist.filter((s) => s.has_pdf).length;
  const latPdfCount = latRows.filter((l) => l.has_pdf).length;
  const defaultZipScope = mode === 'pelatihan' ? 'pelatihan' : mode === 'sertifikasi' ? 'sertifikasi' : 'all';
  const defaultIncludeHist = defaultZipScope !== 'pelatihan';
  const initialZipCount = defaultZipScope === 'pelatihan'
    ? latPdfCount
    : defaultZipScope === 'sertifikasi'
      ? (sertAktifPdfCount + (defaultIncludeHist ? histPdfCount : 0))
      : (sertAktifPdfCount + latPdfCount + (defaultIncludeHist ? histPdfCount : 0));
  return `<div class="dossier-head">
      <div class="dossier-id">
        <div class="dossier-avatar" aria-hidden="true">${esc(initials)}</div>
        <div>
          <div class="dossier-title-row">
            <h3>${esc(p.nama)}</h3>
            ${isSyntheticNid(p.nid) ? '<span class="badge-non-nid">Tanpa NID</span>' : `<span class="badge-rc">${esc(p.nid)}</span>`}
          </div>
          <div class="muted">${esc(p.jabatan || 'Jabatan belum ditentukan')} · ${esc(p.unit || 'Unit belum ditentukan')}</div>
        </div>
      </div>
      <div class="modal-actions-inline">
        ${!withActions ? `<button type="button" class="btn btn-primary" data-action="openEditMyProfile">${ICON.edit} Ubah Profil Saya</button><button type="button" class="btn btn-outline" data-action="openChangePassword">${ICON.shield} Ganti kata sandi</button>` : ''}
        ${withActions && canManage() && showSert ? `<button class="btn btn-outline" data-action="openUploadSert" data-nid="${esc(p.nid)}">+ Sertifikat</button>` : ''}
        ${withActions && canManage() && !showSert && showLat ? `<button class="btn btn-outline" data-action="openPelatihanForm" data-nid="${esc(p.nid)}">+ Pelatihan</button>` : ''}
        ${(!withActions || state.role !== 'viewer_all' || Number(p.id_pegawai) === Number(state.currentUser?.id_pegawai)) ? `<button type="button" class="btn btn-outline" id="btnTogglePegawaiZip" data-action="togglePegawaiZipPanel" aria-expanded="false" aria-controls="pegawaiZipPanel" ${p.id_pegawai ? '' : 'disabled title="Data pegawai belum dimuat"'}>${ICON.download} Unduh .ZIP</button>` : ''}
        ${(!withActions || state.role !== 'viewer_all') ? `<button class="btn btn-primary" data-action="exportPegawaiExcel" data-nid="${esc(p.nid)}" data-mode="${esc(mode)}">${ICON.download} Ekspor Excel</button>` : ''}
      </div>
    </div>
    <div id="pegawaiZipPanel" class="peg-zip-panel" hidden
      data-sert-pdf="${sertAktifPdfCount}"
      data-hist-pdf="${histPdfCount}"
      data-lat-pdf="${latPdfCount}">
      <div class="peg-zip-head">
        <div>
          <b>Unduh Paket Dokumen (.ZIP) — ${esc(p.nama)}</b>
          <small class="muted">Pilih dokumen yang ingin dikemas ke dalam satu arsip .ZIP.</small>
        </div>
        <button type="button" class="btn btn-outline btn-sm" data-action="togglePegawaiZipPanel">Tutup</button>
      </div>
      <div class="peg-zip-options" role="radiogroup" aria-label="Opsi unduh ZIP pegawai">
        <label class="peg-zip-opt">
          <input type="radio" name="pegZipScope" value="pelatihan" data-change="updatePegawaiZipOptions" ${defaultZipScope === 'pelatihan' ? 'checked' : ''}>
          <span><b>Sertifikat Pelatihan saja</b><small class="muted">${latPdfCount} berkas PDF</small></span>
        </label>
        <label class="peg-zip-opt">
          <input type="radio" name="pegZipScope" value="sertifikasi" data-change="updatePegawaiZipOptions" ${defaultZipScope === 'sertifikasi' ? 'checked' : ''}>
          <span><b>Sertifikat Kompetensi saja</b><small class="muted" id="pegZipSertCountHint">${sertAktifPdfCount + (defaultIncludeHist ? histPdfCount : 0)} berkas PDF</small></span>
        </label>
        <label class="peg-zip-opt">
          <input type="radio" name="pegZipScope" value="all" data-change="updatePegawaiZipOptions" ${defaultZipScope === 'all' ? 'checked' : ''}>
          <span><b>Semuanya (Sertifikasi &amp; Pelatihan)</b><small class="muted" id="pegZipAllCountHint">${sertAktifPdfCount + latPdfCount + (defaultIncludeHist ? histPdfCount : 0)} berkas PDF</small></span>
        </label>
      </div>
      <div class="peg-zip-foot">
        <label class="peg-zip-check">
          <input type="checkbox" id="chkPegZipHistory" data-change="updatePegawaiZipOptions" ${defaultIncludeHist ? 'checked' : ''} ${defaultZipScope === 'pelatihan' ? 'disabled' : ''}>
          <span>Sertakan Riwayat Perpanjangan &amp; Arsip (&gt; 3 Thn) <small class="muted">(${histPdfCount} PDF)</small></span>
        </label>
        <button type="button" class="btn btn-primary btn-sm" id="btnExecPegawaiZip" data-action="downloadPegawaiZip" data-id="${esc(p.id_pegawai || '')}" data-nid="${esc(p.nid)}" data-nama="${esc(p.nama)}" ${initialZipCount === 0 ? 'disabled' : ''}>
          ${ICON.download} <span id="pegZipBtnText">${initialZipCount > 0 ? `Unduh .ZIP (${initialZipCount} PDF)` : 'Belum ada PDF'}</span>
        </button>
      </div>
    </div>
    <div class="dossier-meta-grid">
      <div class="dm-cell"><span>Unit Kerja</span><b>${esc(p.unit || '-')}</b></div>
      <div class="dm-cell"><span>Jabatan &amp; Kode</span><b>${esc(p.jabatan || '-')}</b> ${p.kode_jabatan ? `<code>${esc(p.kode_jabatan)}</code>` : ''}</div>
      <div class="dm-cell"><span>Email Korporat</span><b class="wrap-any">${esc(formatEmailDisplay(p.email, '-'))}</b></div>
      <div class="dm-cell"><span>Ringkasan Portofolio</span><b>${portfolioSummary}</b></div>
    </div>
    ${noDocsBanner}
    ${sertAktifSection}
    ${bottomBlock}`;
}

async function openPersonil(el) {
  const nid = el.dataset.nid;
  if (isViewer() && state.currentUser && normNidKey(state.currentUser.nid) !== normNidKey(nid)) {
    return toast.info('Anda hanya dapat melihat data Anda sendiri.');
  }
  const reqId = ++personilReqSeq;
  const rawMode = el.dataset.mode;
  const viewMode = state.activeView === 'sertifikasi' || state.activeView === 'history'
    ? 'sertifikasi'
    : state.activeView === 'pelatihan'
      ? 'pelatihan'
      : 'all';
  const mode = rawMode || viewMode;
  openModal(`<div class="dossier-head">
      <div class="dossier-id">
        <div class="dossier-avatar" aria-hidden="true">…</div>
        <div>
          <div class="dossier-title-row"><h3>Memuat profil pegawai...</h3></div>
          <div class="muted">${esc(formatNidDisplay(nid, 'Tanpa NID'))}</div>
        </div>
      </div>
    </div>
    <div class="skeleton-line tall"></div>`, { wide: true, label: 'Memuat Profil Pegawai' });

  try {
    const bundle = await loadPersonilBundle(nid);
    if (reqId !== personilReqSeq || !isModalOpen()) return;
    if (!bundle || !bundle.pegawai) {
      closeModal();
      toast.info('Data pegawai tidak ditemukan.');
      return;
    }
    const p = bundle.pegawai;
    const subs = [...new Set((bundle.certs || []).map((c) => c.subfolder_ftp).filter(Boolean))];
    const lampiranCounts = subs.length ? await fetchSubfolderLampiranCounts(subs) : {};
    if (reqId !== personilReqSeq || !isModalOpen()) return;
    const label = mode === 'sertifikasi' ? `Detail Sertifikasi ${p.nama}` : mode === 'pelatihan' ? `Detail Pelatihan ${p.nama}` : `Detail ${p.nama}`;
    openModal(personilHtml(p, { mode, certs: bundle.certs, lats: bundle.lats, lampiranCounts }), { wide: true, label });
  } catch (e) {
    if (reqId === personilReqSeq && isModalOpen()) {
      closeModal();
      toast.err(e?.message || 'Gagal memuat profil pegawai.');
    }
  }
}

async function exportPegawaiExcel(el) {
  const nid = el?.dataset?.nid;
  if (isViewer() && state.currentUser && normNidKey(state.currentUser.nid) !== normNidKey(nid)) {
    return toast.info('Anda hanya dapat mengekspor data Anda sendiri.');
  }
  await withBusy(el, 'Menyiapkan...', async () => {
    let X;
    try {
      X = await ensureXlsx();
    } catch (e) {
      return toast.err(e?.message || 'Pustaka Excel belum termuat.');
    }
    let bundle = null;
    try {
      bundle = await loadPersonilBundle(nid);
    } catch (e) {
      return toast.err(e?.message || 'Gagal memuat data pegawai untuk ekspor.');
    }
    if (!bundle || !bundle.pegawai) {
      return toast.info('Data pegawai tidak ditemukan.');
    }
    const p = bundle.pegawai;
    const mode = el.dataset.mode || 'all';
    const certs = bundle.certs;
    const lats = bundle.lats;
    const wb = X.utils.book_new();
    X.utils.book_append_sheet(wb, X.utils.json_to_sheet([{ Nama: p.nama, NID: formatNidDisplay(p.nid, '-'), Jabatan: p.jabatan, 'Kode Jabatan': p.kode_jabatan, Unit: p.unit, Email: formatEmailDisplay(p.email, '-') }]), 'Profil');
    if (mode !== 'pelatihan') {
      X.utils.book_append_sheet(wb, X.utils.json_to_sheet(certs.map((s) => ({ Judul: s.judul, Kode: s.kode_sertifikasi, Nomor: s.nomor_sertifikat, Lembaga: s.provider,
        Terbit: toIsoDate(s.tanggal_kegiatan), 'Berlaku Sampai': s.is_permanent ? '-' : toIsoDate(s.tanggal_berlaku), Status: s.is_history ? 'Riwayat' : ({ ALWAYS_ACTIVE: 'Always Active', AKTIF: 'Aktif', WARNING: 'Akan Expired', EXPIRED: 'Expired' }[s.status] || s.status) }))), 'Sertifikasi');
    }
    if (mode !== 'sertifikasi') {
      X.utils.book_append_sheet(wb, X.utils.json_to_sheet(lats.map((l) => ({ Judul: l.judul, Penyelenggara: l.provider, Mulai: toIsoDate(l.tanggal_mulai), Selesai: toIsoDate(l.tanggal_selesai) }))), 'Pelatihan');
    }
    X.writeFile(wb, `Data_${String(p.nama).replace(/[^A-Za-z0-9]+/g, '_')}_${formatNidDisplay(p.nid, 'Tanpa_NID')}.xlsx`);
  });
}

function selectedPegawaiZipScope() {
  const panel = byId('pegawaiZipPanel');
  const checked = panel?.querySelector('input[name="pegZipScope"]:checked');
  const val = checked?.value || 'all';
  return ['pelatihan', 'sertifikasi', 'all'].includes(val) ? val : 'all';
}

export function updatePegawaiZipOptions() {
  const panel = byId('pegawaiZipPanel');
  if (!panel) return;
  const sertPdf = Number(panel.dataset.sertPdf || 0);
  const histPdf = Number(panel.dataset.histPdf || 0);
  const latPdf = Number(panel.dataset.latPdf || 0);
  const scope = selectedPegawaiZipScope();
  const chk = byId('chkPegZipHistory');
  if (chk) chk.disabled = scope === 'pelatihan';
  const includeHistory = scope !== 'pelatihan' && Boolean(chk?.checked);

  const sertHint = byId('pegZipSertCountHint');
  if (sertHint) sertHint.textContent = `${sertPdf + (includeHistory ? histPdf : 0)} berkas PDF`;
  const allHint = byId('pegZipAllCountHint');
  if (allHint) allHint.textContent = `${sertPdf + latPdf + (includeHistory ? histPdf : 0)} berkas PDF`;

  const totalSelected = scope === 'pelatihan'
    ? latPdf
    : scope === 'sertifikasi'
      ? (sertPdf + (includeHistory ? histPdf : 0))
      : (sertPdf + latPdf + (includeHistory ? histPdf : 0));

  const execBtn = byId('btnExecPegawaiZip');
  const txtEl = byId('pegZipBtnText');
  if (execBtn) execBtn.disabled = totalSelected === 0;
  if (txtEl) txtEl.textContent = totalSelected > 0 ? `Unduh .ZIP (${totalSelected} PDF)` : 'Belum ada PDF';
}

export function togglePegawaiZipPanel() {
  const panel = byId('pegawaiZipPanel');
  if (!panel) return;
  panel.hidden = !panel.hidden;
  const toggleBtn = byId('btnTogglePegawaiZip');
  if (toggleBtn) toggleBtn.setAttribute('aria-expanded', String(!panel.hidden));
  updatePegawaiZipOptions();
}

export async function downloadPegawaiZip(btn) {
  const idPeg = Number(btn?.dataset?.id || 0);
  const nid = btn?.dataset?.nid || '';
  const nama = btn?.dataset?.nama || 'Pegawai';
  if (isViewer() && state.currentUser && normNidKey(state.currentUser.nid) !== normNidKey(nid)) {
    return toast.info('Anda hanya dapat mengunduh dokumen Anda sendiri.');
  }
  if (!idPeg) return toast.warn('ID pegawai belum tersedia. Muat ulang profil pegawai lalu coba lagi.');

  const scope = selectedPegawaiZipScope();
  const chk = byId('chkPegZipHistory');
  const includeHistory = scope !== 'pelatihan' && Boolean(chk?.checked);

  await withBusy(btn, 'Mengemas ZIP...', async () => {
    try {
      const res = await api.post(
        `/api/pegawai/${idPeg}/download-zip`,
        { scope, include_history: includeHistory, include_excel: true },
        { raw: true, timeout: 120000 },
      );
      const blob = await res.blob();
      const a = document.createElement('a');
      a.href = URL.createObjectURL(blob);
      const cleanName = String(nama).replace(/[^A-Za-z0-9]+/g, '_').replace(/^_+|_+$/g, '') || 'Pegawai';
      a.download = filenameFromDisposition(
        res.headers.get('content-disposition'),
        `Dokumen_${cleanName}_${scope}.zip`,
      );
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(a.href), 5000);
      const pdfCount = Number(res.headers.get('x-pdf-included') || 0);
      toast.ok(`${pdfCount} berkas PDF ${nama} berhasil dikemas ke dalam .ZIP.`, 'Unduh ZIP Selesai');
    } catch (e) {
      toast.err(e?.message || 'Gagal mengemas arsip ZIP pegawai.', 'Gagal Mengunduh ZIP');
    }
  });
  updatePegawaiZipOptions();
}

// ------------------------------------------------------------------ Sinkronisasi Mutasi SDM (Ellipse Bulanan & Google Spreadsheet Live)
async function openEllipseSyncModal() {
  if (!canManage()) return;
  let cfg = { sheet_url: '', last_synced_at: null, last_sync_summary: '' };
  try {
    const r = await api.get('/api/pegawai/sync-config');
    if (r && r.config) cfg = r.config;
  } catch { /* abaikan */ }
  openModal(`<h3>${ICON.sync} Sinkronisasi Mutasi SDM (Ellipse &amp; Google Spreadsheet)</h3>
    <p class="note">Perbarui Unit Kerja (<code>UNITKET</code>), Jabatan (<code>POSISI</code>), dan Tanggal Mutasi pegawai secara otomatis. Seluruh sertifikat &amp; pelatihan milik pegawai yang dimutasi otomatis mengikuti Unit Kerja baru.</p>
    <div class="modal-section">
      <h4>1 · Unggah Berkas Excel / CSV Data Master SDM (Multi-Format &amp; Fleksibel)</h4>
      <p class="note">Mendukung berbagai format tanpa harus terpaku pada 1 template: <b>Data Master (.xlsm/.xlsx multi-sheet)</b>, <b>pegawai.xls (.xls BIFF8)</b>, <b>Ellipse SDM</b>, maupun <b>Excel/CSV kustom</b> (hingga 15 MB). Sistem otomatis mendeteksi sheet terbaik dan parameter kolom (<code>NID/NIP</code>, <code>Nama</code>, <code>Jabatan/Posisi</code>, <code>Unit/Lokasi</code>, <code>Email</code>, <code>Direktorat</code>, <code>Subdit</code>, <code>Bidang</code>, <code>Status</code>, dll.). Email kosong dibiarkan kosong agar diisi manual.</p>
      <div class="toolbar">
        <input type="file" id="fEllipseFile" accept=".xlsx,.xlsm,.xls,.csv">
        <button type="button" class="btn btn-outline btn-sm" data-action="previewEllipseFile">${ICON.search} Pratinjau Mutasi</button>
        <button type="button" class="btn btn-primary btn-sm" data-action="commitEllipseFile">${ICON.check} Terapkan Sinkronisasi File</button>
      </div>
    </div>
    <div class="modal-section">
      <h4>2 · Sinkronisasi Live dari Google Spreadsheet</h4>
      <p class="note">Tempel tautan Google Spreadsheet SDM yang dibagikan (atau URL CSV ekspor) untuk memperbarui data pegawai secara langsung.${cfg.last_synced_at ? ` Terakhir disinkronkan: <b>${esc(cfg.last_synced_at.slice(0, 19))}</b> (${esc(cfg.last_sync_summary || '-')})` : ''}</p>
      <div class="toolbar">
        <input type="url" id="fGsheetUrl" value="${esc(cfg.sheet_url || '')}" placeholder="https://docs.google.com/spreadsheets/d/.../edit#gid=0" style="flex:1;">
        <button type="button" class="btn btn-primary btn-sm" data-action="syncGoogleSheetNow">${ICON.sync} Sinkronkan Google Sheet</button>
      </div>
    </div>
    <div id="ellipseSyncResultBox" hidden></div>
    <div class="modal-actions"><button type="button" class="btn btn-outline" data-action="closeModal">Tutup</button></div>`, { wide: true, label: 'Sinkronisasi Mutasi SDM' });
}

function renderEllipseSyncSummary(r, isDryRun) {
  const box = byId('ellipseSyncResultBox');
  if (!box) return;
  box.hidden = false;
  const muts = (r.mutations || []).slice(0, 100);
  const mappedCols = Array.isArray(r.columns_mapped) && r.columns_mapped.length
    ? r.columns_mapped.join(', ')
    : '-';
  const detectLine = (r.detected_format || r.detected_sheet)
    ? `<br><small>Format: <b>${esc(String(r.detected_format || '').toUpperCase())}</b> · Sheet: <b>${esc(r.detected_sheet || '-')}</b> (baris header #${esc(r.header_row || 1)}) · Kolom terdeteksi: <code>${esc(mappedCols)}</code></small>`
    : '';
  box.innerHTML = `<div class="callout ${isDryRun ? '' : 'aktif'}">
      <b>${isDryRun ? 'Pratinjau (Belum Disimpan):' : 'Sinkronisasi Berhasil Diterapkan:'}</b> ${esc(r.message || '')}
      <br><small>Baris dibaca: <b>${r.total_rows_read || 0}</b> · Mutasi Unit Kerja: <b>${r.updated_unit_count || 0}</b> · Perubahan Jabatan: <b>${r.updated_jabatan_count || 0}</b> · Pegawai Baru: <b>${r.inserted_count || 0}</b> · Tidak berubah: <b>${r.unchanged_count || 0}</b></small>
      ${detectLine}
    </div>
    ${muts.length ? `<div class="table-scroll-container-sm" style="margin-top:8px;"><table class="mini-table">
      <thead><tr><th>NID</th><th>Nama</th><th>Aksi</th><th>Unit Lama → Baru</th><th>Jabatan Baru</th><th>Sertifikat Terdampak</th></tr></thead>
      <tbody>${muts.map((m) => `<tr>
        <td><code>${esc(m.nid)}</code></td><td><b>${esc(m.nama)}</b></td>
        <td><span class="status ${m.aksi === 'MUTASI' ? 'warn' : 'aktif'}">${esc(m.aksi)}</span></td>
        <td>${esc(m.old_unit || '-')} → <b>${esc(m.new_unit || '-')}</b></td>
        <td>${esc(m.new_jabatan || '-')}</td>
        <td class="num-col">${m.certs_affected || 0}</td>
      </tr>`).join('')}</tbody></table></div>` : ''}`;
}

/** Jalankan pratinjau dry-run atau terapkan mutasi SDM dari berkas Excel/XLSM/XLS/CSV secara versatile. */
async function runEllipseFileSync(btn, dryRun) {
  const fi = byId('fEllipseFile');
  const file = fi && fi.files && fi.files[0];
  if (!file) return toast.warn('Pilih berkas Data Master SDM (.xlsx, .xlsm, .xls, atau .csv) terlebih dahulu.');
  await withBusy(btn, dryRun ? 'Memeriksa...' : 'Menyinkronkan...', async () => {
    try {
      const fd = new FormData();
      fd.append('file', file, file.name);
      const r = await api.upload(`/api/pegawai/sync-sdm?dry_run=${dryRun ? 'true' : 'false'}`, fd, { timeout: 180000 });
      renderEllipseSyncSummary(r, dryRun);
      if (!dryRun) {
        toast.ok(r.message, 'Sinkronisasi SDM Selesai');
        await syncData({ silent: true });
      }
    } catch (e) { toast.err(e.message, 'Sinkronisasi Gagal'); }
  });
}

async function syncGoogleSheetNow(btn) {
  const url = (byId('fGsheetUrl')?.value || '').trim();
  if (!url) return toast.warn('Masukkan tautan Google Spreadsheet terlebih dahulu.');
  await withBusy(btn, 'Menarik Google Sheet...', async () => {
    try {
      const r = await api.post('/api/pegawai/sync-google-sheet', { sheet_url: url, dry_run: false }, { timeout: 120000 });
      renderEllipseSyncSummary(r, false);
      toast.ok(r.message, 'Google Sheet Tersinkron');
      await syncData({ silent: true });
    } catch (e) { toast.err(e.message, 'Gagal Sinkron Google Sheet'); }
  });
}

/** Daftarkan view pegawai serta aksi CRUD, pemulihan Admin, dossier, dan sinkronisasi SDM. */
export function initPegawai() {
  registerView('pegawai', renderPegTable);
  registerActions({
    renderPegTable: () => { state.page.peg = 1; renderPegTable(); },
    toggleSelectPeg: (el) => { if (el.checked) state.selectedPeg.add(el.dataset.nid); else state.selectedPeg.delete(el.dataset.nid); renderPegTable(); },
    toggleSelectAllPeg: (el) => { paginate(filtered(), state.page.peg).items.forEach((p) => (el.checked ? state.selectedPeg.add(p.nid) : state.selectedPeg.delete(p.nid))); renderPegTable(); },
    clearSelectionPeg: () => { state.selectedPeg.clear(); renderPegTable(); },
    openPegawaiForm,
    savePegawai,
    openMergePegawai,
    submitMergePegawai,
    hapusPegawai,
    hapusPegawaiTerpilih: hapusTerpilih,
    loadDeletedPegawai: loadDeleted,
    restorePegawai,
    openPersonil,
    exportPegawaiExcel,
    togglePegawaiZipPanel,
    updatePegawaiZipOptions,
    downloadPegawaiZip,
    openEllipseSyncModal,
    previewEllipseFile: (btn) => runEllipseFileSync(btn, true),
    commitEllipseFile: (btn) => runEllipseFileSync(btn, false),
    syncGoogleSheetNow,
  });
}
