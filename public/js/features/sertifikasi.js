/** Monitoring Sertifikasi: tabel (filter, sort, pagination), input baru + PDF, perpanjangan + PDF, riwayat, hapus, export. */
import { api } from '../core/api.js';
import { state, canManage, isAdmin, isViewer } from '../core/store.js';
import { registerActions } from '../core/actions.js';
import { registerView, activateView } from '../core/session.js';
import { syncData } from '../core/data.js';
import { openModal, closeModal, confirmDialog, withBusy } from '../ui/modal.js';
import { toast } from '../ui/toast.js';
import { paginate, pagerHtml, emptyRow } from '../ui/table.js';
import { statusPill, sisaBar } from '../ui/charts.js';
import { ICON } from '../ui/icons.js';
import { esc, byId } from '../utils/html.js';
import { fmtDate, toIsoDate, addYears, todayWib, parseDateOnly } from '../utils/date.js';
import { buildFileName } from '../utils/filename.js';
import { stagedFile, clearStaged, downloadItem } from './pdf.js';

const active = () => state.sertifikasi.filter((s) => !s.is_history);

function refreshSelect(id, values, allLabel) {
  const sel = byId(id);
  if (!sel) return;
  const prev = sel.value;
  sel.innerHTML = `<option value="">${allLabel}</option>${values.map((v) => `<option value="${esc(v)}">${esc(v)}</option>`).join('')}`;
  if (values.map(String).includes(prev)) sel.value = prev;
}

export function filteredSertifikasi() {
  const q = (byId('sertSearch')?.value || '').trim().toLowerCase();
  const st = byId('sertStatusFilter')?.value || '';
  const lembaga = byId('sertJenisFilter')?.value || '';
  const year = byId('sertYearFilter')?.value || '';
  const judul = byId('sertJudulFilter')?.value || '';
  const sort = byId('sertSort')?.value || 'sisa';
  let rows = active();
  if (isViewer() && state.currentUser) rows = rows.filter((s) => s.nid === state.currentUser.nid);
  if (state.sertRange) rows = rows.filter((s) => s.sisa_hari >= state.sertRange.min && s.sisa_hari <= state.sertRange.max);
  if (q) rows = rows.filter((s) => `${s.nama} ${s.nid} ${s.judul} ${s.nomor_sertifikat}`.toLowerCase().includes(q));
  if (st) rows = rows.filter((s) => s.status === st);
  if (lembaga) rows = rows.filter((s) => s.provider === lembaga);
  if (year) rows = rows.filter((s) => s.tanggal_kegiatan && s.tanggal_kegiatan.getFullYear() === Number(year));
  if (judul) rows = rows.filter((s) => s.judul === judul);
  const cmp = {
    sisa: (a, b) => (a.sisa_hari ?? 0) - (b.sisa_hari ?? 0),
    nama: (a, b) => a.nama.localeCompare(b.nama, 'id'),
    terbaru: (a, b) => (b.tanggal_kegiatan || 0) - (a.tanggal_kegiatan || 0),
    judul: (a, b) => a.judul.localeCompare(b.judul, 'id'),
  }[sort];
  return rows.slice().sort(cmp);
}

function renderKpi() {
  const el = byId('kpiGridSert');
  if (!el) return;
  const rows = active();
  const c = { AKTIF: 0, WARNING: 0, EXPIRED: 0 };
  rows.forEach((s) => { c[s.status] += 1; });
  const noPdf = rows.filter((s) => !s.has_pdf).length;
  el.innerHTML = [
    ['', 'Total sertifikasi', rows.length], ['', 'Aktif', c.AKTIF],
    [c.WARNING ? 'warn' : '', 'Akan expired (≤ 60 hari)', c.WARNING], [c.EXPIRED ? 'danger' : '', 'Expired', c.EXPIRED],
    [noPdf ? 'warn' : '', 'Belum ada scan PDF', noPdf],
  ].map(([cls, label, num]) => `<div class="kpi ${cls}"><div class="num">${num}</div><div class="label">${label}</div></div>`).join('');
}

export function renderSertTable() {
  const tbl = byId('sertTable');
  if (!tbl) return;
  renderKpi();
  const all = active();
  refreshSelect('sertJenisFilter', [...new Set(all.map((s) => s.provider).filter(Boolean))].sort(), 'Semua lembaga');
  refreshSelect('sertYearFilter', [...new Set(all.map((s) => s.tanggal_kegiatan && s.tanggal_kegiatan.getFullYear()).filter(Boolean))].sort((a, b) => b - a), 'Semua tahun terbit');
  refreshSelect('sertJudulFilter', [...new Set(all.map((s) => s.judul))].sort(), 'Semua judul');
  const chip = byId('sertRangeChip');
  if (chip) { chip.hidden = !state.sertRange; chip.textContent = state.sertRange ? `Sisa ${state.sertRange.label} ✕` : ''; }
  const rows = filteredSertifikasi();
  const pg = paginate(rows, state.page.sert);
  state.page.sert = pg.page;
  const canEdit = canManage();
  const admin = isAdmin();
  tbl.classList.toggle('sel-mode', state.selMode);
  const allChecked = pg.items.length > 0 && pg.items.every((s) => state.selected.has(s.id));
  tbl.innerHTML = `<thead><tr>
      <th class="sel-col"><input type="checkbox" aria-label="Pilih semua di halaman ini" data-change="toggleSelectAllSert" ${allChecked ? 'checked' : ''}></th>
      <th>Pegawai</th><th>Sertifikasi</th><th>Lembaga</th><th>Terbit</th><th>Berlaku s/d</th><th>Sisa</th><th class="num-col">Perp.</th><th>Status</th><th>Aksi</th>
    </tr></thead><tbody>${pg.items.length ? pg.items.map((s) => `<tr>
      <td class="sel-col"><input type="checkbox" aria-label="Pilih ${esc(s.judul)}" data-change="toggleSelectSert" data-id="${esc(s.id)}" ${state.selected.has(s.id) ? 'checked' : ''}></td>
      <td><button type="button" class="link-cell" data-action="openPersonil" data-nid="${esc(s.nid)}"><b>${esc(s.nama)}</b><small>${esc(s.nid)}${s.unit ? ' · ' + esc(s.unit) : ''}</small></button></td>
      <td>${esc(s.judul)}<small class="muted-block">${esc(s.kode_sertifikasi || '-')} · ${/^no\.?\s/i.test(s.nomor_sertifikat || '') ? '' : 'No. '}${esc(s.nomor_sertifikat || '-')}</small></td>
      <td>${esc(s.provider)}</td><td class="nowrap">${fmtDate(s.tanggal_kegiatan)}</td><td class="nowrap">${fmtDate(s.tanggal_berlaku)}</td>
      <td>${sisaBar(s.sisa_hari)}</td><td class="num-col">${s.perpanjangan_ke || '-'}</td><td>${statusPill(s.status)}</td>
      <td class="nowrap row-actions">
        <button class="icon-btn renew" title="Perpanjang sertifikasi" aria-label="Perpanjang" data-action="openRenew" data-id="${esc(s.id)}" ${canEdit ? '' : 'hidden'}>${ICON.renew}</button>
        <button class="icon-btn" title="Riwayat periode lama" aria-label="Riwayat" data-action="openRiwayat" data-id="${esc(s.id)}">${ICON.history}</button>
        <button class="icon-btn" title="${s.has_pdf ? 'Ganti scan (salah unggah)' : 'Unggah scan'}" aria-label="Unggah / ganti scan" data-action="openEditScan" data-id="${esc(s.id)}" data-kind="sertifikasi" ${canEdit ? '' : 'hidden'}>${ICON.edit}</button>
        <button class="icon-btn pdf ${s.has_pdf ? '' : 'no-pdf'}" title="${s.has_pdf ? 'Pratinjau / unduh PDF' : 'Belum ada scan PDF'}" aria-label="Pratinjau PDF" data-action="previewPdf" data-id="${esc(s.id)}" data-kind="sertifikasi">${ICON.pdf}</button>
        <button class="icon-btn danger" title="Hapus (Admin)" aria-label="Hapus" data-action="hapusSertifikasi" data-id="${esc(s.id)}" ${admin ? '' : 'hidden'}>${ICON.trash}</button>
      </td></tr>`).join('') : emptyRow(10, all.length ? 'Tidak ada data yang cocok dengan filter.' : 'Belum ada data sertifikasi. Tambahkan lewat tombol "Sertifikat Baru" atau menu Bulk Import.')}</tbody>`;
  byId('sertPager').innerHTML = pagerHtml('sert', pg);
  updateSelectionUi();
}

function updateSelectionUi() {
  const n = state.selected.size;
  const bar = byId('sertBulkBar');
  if (bar) { bar.hidden = n === 0; byId('sertBulkCount').textContent = `${n} dipilih`; }
  const del = byId('btnBulkDeleteSert'); if (del) del.hidden = !isAdmin();
}

// ------------------------------------------------------------------ input sertifikat baru (+PDF, 1 transaksi)
function openUploadSert(el) {
  if (!canManage()) return;
  const masters = state.masterSertifikasi;
  const presetNid = el && el.dataset.nid ? el.dataset.nid : '';
  openModal(`<h3>Sertifikat baru</h3>
    <p class="note">Masa berlaku dihitung otomatis dari Master Sertifikasi (3 / 5 tahun). Data & scan PDF disimpan dalam satu transaksi.</p>
    <div class="form-grid two">
      <label class="field"><span>NID pegawai <b class="req">*</b></span><input id="fNid" list="nidList" value="${esc(presetNid)}" autocomplete="off" data-input="updateSertPreview" placeholder="Ketik NID atau nama"></label>
      <div class="field"><span>Nama pegawai</span><div class="readonly" id="fNamaPeg">—</div></div>
      <label class="field"><span>Kode sertifikasi (master) <b class="req">*</b></span><select id="fKodeSert" data-change="updateSertPreview">
        <option value="">— Pilih kode —</option>${masters.map((m) => `<option value="${m.id}">${esc(m.kode)} — ${esc(m.nama)} (${m.masa_berlaku_tahun} th)</option>`).join('')}</select></label>
      <label class="field"><span>Nomor sertifikat <b class="req">*</b></span><input id="fNoSert" placeholder="Sesuai yang tertera di dokumen"></label>
      <label class="field full"><span>Judul sertifikat</span><input id="fJudul" data-input="updateSertPreview" placeholder="Kosongkan = nama dari master"></label>
      <label class="field"><span>Tanggal terbit <b class="req">*</b></span><input type="date" id="fTgl" max="${toIsoDate(todayWib())}" data-change="updateSertPreview"></label>
      <div class="field"><span>Berlaku sampai (otomatis)</span><div class="readonly" id="fBerlaku">—</div></div>
      <label class="upload-box full" for="fPdfFile"><span class="upload-ico">${ICON.upload}</span><b>Lampirkan scan sertifikat (disarankan)</b><small>PDF / JPG / PNG · maks. 4 MB · dioptimalkan ≤ 500 KB</small>
        <input type="file" id="fPdfFile" class="visually-hidden" accept="application/pdf,image/jpeg,image/png" data-change="stageFile" data-info="fPdfInfo" data-submit="btnSaveSert"></label>
      <div class="file-info full" id="fPdfInfo" hidden></div>
      <div class="note full">Nama berkas baku: <code id="fNamePreview">—</code></div>
    </div>
    <datalist id="nidList">${state.pegawai.map((p) => `<option value="${esc(p.nid)}">${esc(p.nama)}</option>`).join('')}</datalist>
    <div class="modal-actions"><button type="button" class="btn btn-outline" data-action="closeModal">Batal</button>
      <button type="button" class="btn btn-primary" id="btnSaveSert" data-action="saveSertifikasi">Simpan sertifikat</button></div>`, { label: 'Sertifikat baru', onClose: clearStaged });
  updateSertPreview();
}

function updateSertPreview() {
  const nid = (byId('fNid')?.value || '').trim().toUpperCase();
  const p = state.pegawai.find((x) => x.nid.toUpperCase() === nid);
  const m = state.masterSertifikasi.find((x) => String(x.id) === byId('fKodeSert')?.value);
  const judul = (byId('fJudul')?.value || '').trim() || (m ? m.nama : '');
  if (byId('fNamaPeg')) byId('fNamaPeg').textContent = p ? `${p.nama} · ${p.unit || '-'}` : (nid ? 'NID belum terdaftar' : '—');
  const tgl = parseDateOnly(byId('fTgl')?.value);
  if (byId('fBerlaku')) byId('fBerlaku').textContent = tgl && m ? `${fmtDate(addYears(tgl, m.masa_berlaku_tahun))} (${m.masa_berlaku_tahun} tahun)` : '—';
  const name = p && judul ? buildFileName(p.nid, p.nama, judul) : '';
  if (byId('fNamePreview')) byId('fNamePreview').textContent = name || '—';
  const f = byId('fPdfFile'); if (f && name) f.dataset.filename = name;
}

async function saveSertifikasi(btn) {
  const nid = byId('fNid').value.trim().toUpperCase();
  const p = state.pegawai.find((x) => x.nid.toUpperCase() === nid);
  const idJenis = byId('fKodeSert').value;
  const nomor = byId('fNoSert').value.trim();
  const tgl = byId('fTgl').value;
  if (!p) return toast.warn('NID tidak ditemukan di data pegawai. Tambahkan pegawainya terlebih dahulu.', 'Data Belum Lengkap');
  if (!idJenis) return toast.warn('Pilih kode sertifikasi dari master.', 'Data Belum Lengkap');
  if (!nomor) return toast.warn('Nomor sertifikat wajib diisi sesuai dokumen.', 'Data Belum Lengkap');
  if (!tgl) return toast.warn('Tanggal terbit wajib diisi.', 'Data Belum Lengkap');
  const fd = new FormData();
  fd.append('id_pegawai', p.id_pegawai); fd.append('id_jenis_sertifikasi', idJenis); fd.append('nomor_sertifikat', nomor);
  fd.append('tahun_sertifikasi', String(parseDateOnly(tgl).getFullYear())); fd.append('tgl_terbit', tgl);
  fd.append('judul_sertifikasi', byId('fJudul').value.trim());
  const file = stagedFile('fPdfFile');
  if (file) fd.append('file', file, file.name);
  await withBusy(btn, 'Menyimpan...', async () => {
    try {
      const res = await api.upload('/api/sertifikasi/with-pdf', fd);
      closeModal();
      toast.ok(res.message, 'Sertifikat Tersimpan');
      await syncData({ silent: true });
    } catch (e) { toast.err(e.message, 'Sertifikat Belum Tersimpan'); }
  });
}

// ------------------------------------------------------------------ perpanjangan (+PDF, 1 transaksi)
function openRenew(el) {
  const s = state.sertifikasi.find((x) => x.id === el.dataset.id);
  if (!s || !canManage()) return;
  const m = state.masterSertifikasi.find((x) => x.kode === s.kode_sertifikasi);
  const dur = m ? m.masa_berlaku_tahun : (s.masa_berlaku_tahun || 3);
  const name = buildFileName(s.nid, s.nama, s.judul);
  openModal(`<h3>Perpanjang sertifikasi</h3>
    <div class="callout"><b>${esc(s.judul)}</b> milik <b>${esc(s.nama)}</b> (${esc(s.nid)}) — periode saat ini ${fmtDate(s.tanggal_kegiatan)} s/d ${fmtDate(s.tanggal_berlaku)}.
      Data & scan periode lama otomatis diarsipkan ke Riwayat dan tidak akan tertimpa.</div>
    <div class="form-grid two">
      <label class="field full"><span>Nomor sertifikat baru <b class="req">*</b></span><input id="fRenNomor" placeholder="Sesuai sertifikat baru"></label>
      <label class="field"><span>Tanggal terbit baru <b class="req">*</b></span><input type="date" id="fRenTgl" value="${toIsoDate(todayWib())}" min="${toIsoDate(addYears(s.tanggal_kegiatan || todayWib(), 0))}" data-change="updateRenewPreview" data-dur="${dur}"></label>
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

async function saveRenew(btn) {
  const s = state.sertifikasi.find((x) => x.id === btn.dataset.id);
  const nomor = byId('fRenNomor').value.trim();
  const tgl = byId('fRenTgl').value;
  const file = stagedFile('fRenFile');
  if (!nomor) return toast.warn('Nomor sertifikat baru wajib diisi sesuai dokumen.', 'Data Belum Lengkap');
  if (!tgl) return toast.warn('Tanggal terbit baru wajib diisi.', 'Data Belum Lengkap');
  if (!file) return toast.warn('Lampirkan scan sertifikat baru.', 'Data Belum Lengkap');
  const fd = new FormData();
  fd.append('nomor_sertifikat_baru', nomor); fd.append('tgl_terbit_baru', tgl);
  fd.append('tahun_sertifikasi_baru', String(parseDateOnly(tgl).getFullYear())); fd.append('file', file, file.name);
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
async function openRiwayat(el) {
  const cur = state.sertifikasi.find((x) => x.id === el.dataset.id);
  if (!cur) return;
  openModal(`<h3>Riwayat sertifikat: ${esc(cur.nama)}</h3>
    <div class="detail-grid detail-2"><div><span>Sertifikat aktif</span><b>${esc(cur.judul)}</b></div><div><span>Periode aktif</span>${fmtDate(cur.tanggal_kegiatan)} s/d <b>${fmtDate(cur.tanggal_berlaku)}</b> · perpanjangan ke-${cur.perpanjangan_ke || 0}</div></div>
    <div class="table-scroll-container-sm"><table class="mini-table" id="riwayatModalTable"><tbody><tr><td><div class="skeleton-line"></div></td></tr></tbody></table></div>`, { wide: true, label: 'Riwayat sertifikat' });
  try {
    const data = await api.get(`/api/sertifikasi/${cur.id_sertifikasi}/riwayat`);
    const rows = data.history || [];
    byId('riwayatModalTable').innerHTML = `<thead><tr><th>Periode</th><th>Nomor</th><th>Terbit</th><th>Berlaku s/d</th><th>Diarsipkan</th><th>PDF</th></tr></thead><tbody>${
      rows.length ? rows.map((h) => `<tr><td>${h.perpanjangan_ke ? `Perpanjangan ke-${h.perpanjangan_ke}` : 'Periode awal'}</td><td><code>${esc(h.nomor_sertifikat_lama)}</code></td>
        <td>${fmtDate(h.tgl_terbit_lama)}</td><td>${fmtDate(h.tgl_expired_lama)}</td><td>${esc((h.archived_at || '').slice(0, 10))}</td>
        <td>${h.has_pdf ? `<button class="icon-btn pdf" title="Pratinjau arsip" aria-label="Pratinjau arsip" data-action="previewPdf" data-id="RIW_${h.id_riwayat}" data-kind="sertifikasi">${ICON.pdf}</button>` : '<span class="no-scan">Tidak ada scan</span>'}</td></tr>`).join('')
        : emptyRow(6, 'Belum ada perpanjangan. Sertifikat ini masih periode pertama.')}</tbody>`;
  } catch (e) { byId('riwayatModalTable').innerHTML = `<tbody>${emptyRow(6, e.message)}</tbody>`; }
}

// ------------------------------------------------------------------ hapus & export
async function hapusSertifikasi(el) {
  const s = state.sertifikasi.find((x) => x.id === el.dataset.id);
  if (!s || !isAdmin()) return;
  if (!(await confirmDialog(`Hapus sertifikat "${s.judul}" milik ${s.nama} (${s.nid}) beserta riwayat & seluruh scan PDF-nya secara permanen?`))) return;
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

async function unduhTerpilih() {
  const items = [...state.selected].map((id) => state.sertifikasi.find((x) => x.id === id)).filter(Boolean);
  const withPdf = items.filter((s) => s.has_pdf);
  if (!withPdf.length) return toast.info('Sertifikat terpilih belum memiliki scan PDF.');
  for (const s of withPdf) { await downloadItem(s, 'sertifikasi'); await new Promise((r) => setTimeout(r, 400)); }
  if (withPdf.length < items.length) toast.info(`${items.length - withPdf.length} sertifikat dilewati karena belum ada scan.`);
}

function exportExcel() {
  if (!window.XLSX) return toast.err('Pustaka Excel belum termuat. Periksa koneksi lalu coba lagi.');
  const rows = state.selected.size ? filteredSertifikasi().filter((s) => state.selected.has(s.id)) : filteredSertifikasi();
  if (!rows.length) return toast.info('Tidak ada data untuk diekspor dengan filter saat ini.');
  const detail = rows.map((s) => ({
    NID: s.nid, 'Nama Pegawai': s.nama, 'Unit Kerja': s.unit, 'Judul Sertifikasi': s.judul, 'Kode Sertifikasi': s.kode_sertifikasi,
    'Nomor Sertifikat': s.nomor_sertifikat, Lembaga: s.provider, 'Tanggal Terbit': toIsoDate(s.tanggal_kegiatan),
    'Berlaku Sampai': toIsoDate(s.tanggal_berlaku), 'Sisa Hari': s.sisa_hari, 'Perpanjangan Ke': s.perpanjangan_ke || 0,
    Status: { AKTIF: 'Aktif', WARNING: 'Akan Expired', EXPIRED: 'Expired' }[s.status], 'Scan PDF': s.has_pdf ? 'Ada' : 'Belum',
  }));
  const units = {};
  rows.forEach((s) => { const u = s.unit || 'Tanpa Unit'; units[u] = units[u] || { 'Unit Kerja': u, Total: 0, Aktif: 0, 'Akan Expired': 0, Expired: 0 }; units[u].Total += 1; units[u][{ AKTIF: 'Aktif', WARNING: 'Akan Expired', EXPIRED: 'Expired' }[s.status]] += 1; });
  const ringkas = Object.values(units).map((u) => ({ ...u, 'Kepatuhan (%)': u.Total ? Number(((u.Aktif / u.Total) * 100).toFixed(1)) : 0 }));
  const wb = window.XLSX.utils.book_new();
  window.XLSX.utils.book_append_sheet(wb, window.XLSX.utils.json_to_sheet(ringkas), 'Ringkasan_Unit');
  window.XLSX.utils.book_append_sheet(wb, window.XLSX.utils.json_to_sheet(detail), 'Data_Sertifikasi');
  window.XLSX.writeFile(wb, `Laporan_Sertifikasi_TDC_${toIsoDate(todayWib())}.xlsx`);
}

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
    updateSertPreview,
    saveSertifikasi,
    openRenew,
    updateRenewPreview,
    saveRenew,
    openRiwayat,
    hapusSertifikasi,
    hapusSertifikasiTerpilih: hapusTerpilih,
    unduhSertifikasiTerpilih: unduhTerpilih,
    exportSertExcel: exportExcel,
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
