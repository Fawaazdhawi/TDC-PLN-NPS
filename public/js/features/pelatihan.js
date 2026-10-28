/** Data Pelatihan (NON-EXPIRED): tabel, tambah (+PDF), catat pelatihan ulang, ganti scan, hapus, export. */
import { api, filenameFromDisposition } from '../core/api.js';
import { state, canManage, isAdmin, isViewer } from '../core/store.js';
import { registerActions } from '../core/actions.js';
import { registerView } from '../core/session.js';
import { syncData } from '../core/data.js';
import { openModal, closeModal, confirmDialog, withBusy } from '../ui/modal.js';
import { toast } from '../ui/toast.js';
import { paginate, pagerHtml, emptyRow } from '../ui/table.js';
import { ICON } from '../ui/icons.js';
import { esc, byId } from '../utils/html.js';
import { fmtDate, toIsoDate, todayWib, parseDateOnly } from '../utils/date.js';
import { buildFileName } from '../utils/filename.js';
import { stagedFile, clearStaged } from './pdf.js';

export function filteredPelatihan() {
  const q = (byId('latSearch')?.value || '').trim().toLowerCase();
  const unit = byId('latUnitFilter')?.value || '';
  const year = byId('latYearFilter')?.value || '';
  let rows = state.pelatihan;
  if (isViewer() && state.currentUser) rows = rows.filter((l) => l.nid === state.currentUser.nid);
  if (q) rows = rows.filter((l) => `${l.nama} ${l.nid} ${l.judul} ${l.provider} ${l.unit || ''}`.toLowerCase().includes(q));
  if (unit) rows = rows.filter((l) => l.unit === unit);
  if (year) rows = rows.filter((l) => String(l.tahun) === year);
  return rows.slice().sort((a, b) => (b.tanggal_mulai || 0) - (a.tanggal_mulai || 0));
}

function renderKpi() {
  const el = byId('kpiGridLat');
  if (!el) return;
  const rows = state.pelatihan;
  const y = todayWib().getFullYear();
  el.innerHTML = [
    ['Total catatan pelatihan', rows.length], ['Judul pelatihan berbeda', new Set(rows.map((l) => l.judul)).size],
    [`Pelatihan tahun ${y}`, rows.filter((l) => l.tahun === y).length], ['Pegawai terlatih', new Set(rows.map((l) => l.nid)).size],
  ].map(([label, num]) => `<div class="kpi"><div class="num">${num}</div><div class="label">${label}</div></div>`).join('');
}

export function renderLatTable() {
  const tbl = byId('latTable');
  if (!tbl) return;
  renderKpi();
  const unitSel = byId('latUnitFilter');
  if (unitSel) {
    const prevU = unitSel.value;
    const units = [...new Set([...state.pelatihan.map((l) => l.unit), ...state.pegawai.map((p) => p.unit)].filter(Boolean))].sort();
    unitSel.innerHTML = `<option value="">Semua unit kerja</option>${units.map((u) => `<option value="${esc(u)}">${esc(u)}</option>`).join('')}`;
    if (units.includes(prevU)) unitSel.value = prevU;
  }
  const sel = byId('latYearFilter');
  if (sel) {
    const prev = sel.value;
    const years = [...new Set(state.pelatihan.map((l) => l.tahun).filter(Boolean))].sort((a, b) => b - a);
    sel.innerHTML = `<option value="">Semua tahun</option>${years.map((y) => `<option value="${y}">${y}</option>`).join('')}`;
    if (years.map(String).includes(prev)) sel.value = prev;
  }
  const rows = filteredPelatihan();
  const pg = paginate(rows, state.page.lat);
  state.page.lat = pg.page;
  const canEdit = canManage(); const admin = isAdmin();
  const allChecked = pg.items.length > 0 && pg.items.every((l) => state.selectedLat.has(l.id));
  tbl.innerHTML = `<thead><tr><th class="sel-col"><input type="checkbox" aria-label="Pilih semua" data-change="toggleSelectAllLat" ${allChecked ? 'checked' : ''}></th>
    <th>Pegawai</th><th>Judul pelatihan</th><th>Penyelenggara</th><th>Mulai</th><th>Selesai</th><th>Masa berlaku</th><th>Aksi</th></tr></thead><tbody>${
    pg.items.length ? pg.items.map((l) => `<tr>
      <td class="sel-col"><input type="checkbox" aria-label="Pilih ${esc(l.judul)}" data-change="toggleSelectLat" data-id="${esc(l.id)}" ${state.selectedLat.has(l.id) ? 'checked' : ''}></td>
      <td><button type="button" class="link-cell" data-action="openPersonil" data-nid="${esc(l.nid)}"><b>${esc(l.nama)}</b><small>${esc(l.nid)}${l.unit ? ' · ' + esc(l.unit) : ''}</small></button></td>
      <td>${esc(l.judul)}</td><td>${esc(l.provider)}</td><td class="nowrap">${fmtDate(l.tanggal_mulai)}</td><td class="nowrap">${fmtDate(l.tanggal_selesai)}</td>
      <td><span class="status history">Tidak kedaluwarsa</span></td>
      <td class="nowrap row-actions">
        <button class="icon-btn renew" title="Catat pelatihan ulang (tahun baru)" aria-label="Catat ulang" data-action="openPelatihanForm" data-from="${esc(l.id)}" ${canEdit ? '' : 'hidden'}>${ICON.renew}</button>
        <button class="icon-btn" title="${l.has_pdf ? 'Ganti scan' : 'Unggah scan'}" aria-label="Unggah / ganti scan" data-action="openEditScan" data-id="${esc(l.id)}" data-kind="pelatihan" ${canEdit ? '' : 'hidden'}>${ICON.edit}</button>
        <button class="icon-btn pdf ${l.has_pdf ? '' : 'no-pdf'}" title="${l.has_pdf ? 'Pratinjau / unduh PDF' : 'Belum ada scan'}" aria-label="Pratinjau PDF" data-action="previewPdf" data-id="${esc(l.id)}" data-kind="pelatihan">${ICON.pdf}</button>
        <button class="icon-btn danger" title="Hapus (Admin)" aria-label="Hapus" data-action="hapusPelatihan" data-id="${esc(l.id)}" ${admin ? '' : 'hidden'}>${ICON.trash}</button>
      </td></tr>`).join('') : emptyRow(8, state.pelatihan.length ? 'Tidak ada data yang cocok.' : 'Belum ada data pelatihan.')}</tbody>`;
  byId('latPager').innerHTML = pagerHtml('lat', pg);
  const bar = byId('latBulkBar');
  if (bar) { bar.hidden = state.selectedLat.size === 0; byId('latBulkCount').textContent = `${state.selectedLat.size} dipilih`; byId('btnBulkDeleteLat').hidden = !admin; }
}

function openPelatihanForm(el) {
  if (!canManage()) return;
  const from = el && el.dataset.from ? state.pelatihan.find((x) => x.id === el.dataset.from) : null;
  openModal(`<h3>${from ? 'Catat pelatihan ulang' : 'Data pelatihan baru'}</h3>
    <p class="note">Pelatihan tidak memiliki masa kedaluwarsa. ${from ? 'Pelatihan sebelumnya tetap tersimpan sebagai catatan tersendiri.' : ''}</p>
    <div class="form-grid two">
      <label class="field"><span>NID pegawai <b class="req">*</b></span><input id="fLatNid" list="nidListLat" value="${esc(from ? from.nid : '')}" data-input="updateLatPreview" autocomplete="off"></label>
      <div class="field"><span>Nama pegawai</span><div class="readonly" id="fLatNama">—</div></div>
      <label class="field full"><span>Judul pelatihan <b class="req">*</b></span><input id="fLatJudul" value="${esc(from ? from.judul : '')}" data-input="updateLatPreview"></label>
      <label class="field full"><span>Penyelenggara</span><input id="fLatProv" value="${esc(from ? from.provider : 'PLN Corporate University')}"></label>
      <label class="field"><span>Tanggal mulai <b class="req">*</b></span><input type="date" id="fLatMulai" max="${toIsoDate(todayWib())}"></label>
      <label class="field"><span>Tanggal selesai</span><input type="date" id="fLatSelesai"></label>
      <label class="upload-box full" for="fLatFile"><span class="upload-ico">${ICON.upload}</span><b>Lampirkan bukti / sertifikat pelatihan</b><small>PDF / JPG / PNG · maks. 4 MB</small>
        <input type="file" id="fLatFile" class="visually-hidden" accept="application/pdf,image/jpeg,image/png" data-change="stageFile" data-info="fLatInfo" data-submit="btnSaveLat"></label>
      <div class="file-info full" id="fLatInfo" hidden></div>
      <div class="note full">Nama berkas baku: <code id="fLatName">—</code></div>
    </div>
    <datalist id="nidListLat">${state.pegawai.map((p) => `<option value="${esc(p.nid)}">${esc(p.nama)}</option>`).join('')}</datalist>
    <div class="modal-actions"><button type="button" class="btn btn-outline" data-action="closeModal">Batal</button>
      <button type="button" class="btn btn-primary" id="btnSaveLat" data-action="savePelatihan">Simpan pelatihan</button></div>`, { label: 'Data pelatihan', onClose: clearStaged });
  updateLatPreview();
}

function updateLatPreview() {
  const nid = (byId('fLatNid')?.value || '').trim().toUpperCase();
  const p = state.pegawai.find((x) => x.nid.toUpperCase() === nid);
  if (byId('fLatNama')) byId('fLatNama').textContent = p ? p.nama : (nid ? 'NID belum terdaftar' : '—');
  const judul = (byId('fLatJudul')?.value || '').trim();
  const name = p && judul ? buildFileName(p.nid, p.nama, judul) : '';
  if (byId('fLatName')) byId('fLatName').textContent = name || '—';
  if (byId('fLatFile') && name) byId('fLatFile').dataset.filename = name;
}

async function savePelatihan(btn) {
  const nid = byId('fLatNid').value.trim().toUpperCase();
  const p = state.pegawai.find((x) => x.nid.toUpperCase() === nid);
  const judul = byId('fLatJudul').value.trim();
  const mulai = byId('fLatMulai').value; const selesai = byId('fLatSelesai').value || mulai;
  if (!p) return toast.warn('NID tidak ditemukan di data pegawai.', 'Data Belum Lengkap');
  if (!judul) return toast.warn('Judul pelatihan wajib diisi.', 'Data Belum Lengkap');
  if (!mulai) return toast.warn('Tanggal mulai wajib diisi.', 'Data Belum Lengkap');
  await withBusy(btn, 'Menyimpan...', async () => {
    try {
      const res = await api.post('/api/pelatihan', { id_pegawai: p.id_pegawai, judul_pelatihan: judul, penyelenggara: byId('fLatProv').value.trim() || 'PLN Corporate University',
        tahun_pelaksanaan: parseDateOnly(mulai).getFullYear(), tgl_mulai: mulai, tgl_selesai: selesai });
      const file = stagedFile('fLatFile');
      if (file) {
        const fd = new FormData(); fd.append('file', file, file.name);
        try { await api.upload(`/api/pelatihan/${res.data.id_pelatihan}/upload-pdf`, fd); }
        catch (e) { toast.err(`Data pelatihan tersimpan, tetapi bukti PDF belum terunggah: ${e.message}. Unggah ulang lewat tombol Ganti scan.`, 'Unggah PDF Gagal'); }
      }
      closeModal();
      toast.ok('Data pelatihan tersimpan.', 'Pelatihan Tersimpan');
      await syncData({ silent: true });
    } catch (e) { toast.err(e.message, 'Pelatihan Belum Tersimpan'); }
  });
}

async function hapusPelatihan(el) {
  const l = state.pelatihan.find((x) => x.id === el.dataset.id);
  if (!l || !isAdmin()) return;
  if (!(await confirmDialog(`Hapus data pelatihan "${l.judul}" milik ${l.nama} (${l.nid}) beserta scan PDF-nya secara permanen?`))) return;
  try { await api.del(`/api/pelatihan/${l.id_pelatihan}`); state.selectedLat.delete(l.id); toast.ok('Data pelatihan dihapus.'); await syncData({ silent: true }); }
  catch (e) { toast.err(e.message, 'Gagal Menghapus'); }
}

async function hapusTerpilih() {
  const ids = [...state.selectedLat].map((id) => state.pelatihan.find((x) => x.id === id)).filter(Boolean).map((l) => l.id_pelatihan);
  if (!ids.length || !(await confirmDialog(`${ids.length} data pelatihan terpilih akan dihapus permanen. Lanjutkan?`))) return;
  try { const r = await api.post('/api/pelatihan/bulk-delete', { ids }); state.selectedLat.clear(); toast.ok(r.message); await syncData({ silent: true }); }
  catch (e) { toast.err(e.message, 'Gagal Menghapus'); }
}

function exportExcel() {
  if (!window.XLSX) return toast.err('Pustaka Excel belum termuat.');
  const rows = state.selectedLat.size ? filteredPelatihan().filter((l) => state.selectedLat.has(l.id)) : filteredPelatihan();
  if (!rows.length) return toast.info('Tidak ada data untuk diekspor.');
  const wb = window.XLSX.utils.book_new();
  window.XLSX.utils.book_append_sheet(wb, window.XLSX.utils.json_to_sheet(rows.map((l) => ({
    NID: l.nid, 'Nama Pegawai': l.nama, 'Unit Kerja': l.unit || '', 'Judul Pelatihan': l.judul, Penyelenggara: l.provider, Tahun: l.tahun,
    'Tanggal Mulai': toIsoDate(l.tanggal_mulai), 'Tanggal Selesai': toIsoDate(l.tanggal_selesai), 'Scan PDF': l.has_pdf ? 'Ada' : 'Belum',
  }))), 'Data_Pelatihan');
  window.XLSX.writeFile(wb, `Laporan_Pelatihan_TDC_${toIsoDate(todayWib())}.xlsx`);
}

async function unduhTerpilih(btn) {
  const items = [...state.selectedLat].map((id) => state.pelatihan.find((x) => x.id === id)).filter(Boolean);
  if (!items.length) return toast.info('Pilih minimal satu data pelatihan terlebih dahulu.');
  const ids = items.map((l) => l.id_pelatihan);
  await withBusy(btn, 'Mengemas ZIP...', async () => {
    try {
      const res = await api.post('/api/pelatihan/bulk-download-zip', { ids }, { raw: true, timeout: 120000 });
      const blob = await res.blob();
      const a = document.createElement('a');
      a.href = URL.createObjectURL(blob);
      a.download = filenameFromDisposition(res.headers.get('content-disposition'), `Pelatihan_TDC_${toIsoDate(todayWib())}.zip`);
      document.body.appendChild(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(a.href), 5000);
      toast.ok(`${ids.length} data pelatihan dikemas dalam satu berkas ZIP beserta manifest Excel.`, 'Unduh ZIP Selesai');
    } catch (e) { toast.err(e.message, 'Gagal Mengunduh ZIP'); }
  });
}

export function initPelatihan() {
  registerView('pelatihan', renderLatTable);
  registerActions({
    renderLatTable: () => { state.page.lat = 1; renderLatTable(); },
    toggleSelectLat: (el) => { if (el.checked) state.selectedLat.add(el.dataset.id); else state.selectedLat.delete(el.dataset.id); renderLatTable(); },
    toggleSelectAllLat: (el) => { paginate(filteredPelatihan(), state.page.lat).items.forEach((l) => (el.checked ? state.selectedLat.add(l.id) : state.selectedLat.delete(l.id))); renderLatTable(); },
    clearSelectionLat: () => { state.selectedLat.clear(); renderLatTable(); },
    openPelatihanForm,
    updateLatPreview,
    savePelatihan,
    hapusPelatihan,
    hapusPelatihanTerpilih: hapusTerpilih,
    unduhPelatihanTerpilih: unduhTerpilih,
    exportLatExcel: exportExcel,
  });
}
