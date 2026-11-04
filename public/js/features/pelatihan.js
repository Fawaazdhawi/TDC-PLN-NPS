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
import { stagedFile, clearStaged, downloadItem } from './pdf.js';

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

async function exportExcel() {
  if (!window.XLSX) return toast.err('Pustaka Excel belum termuat.');
  const isSelectedMode = state.selectedLat.size > 0;
  const rows = isSelectedMode ? state.pelatihan.filter((l) => state.selectedLat.has(l.id)) : filteredPelatihan();
  if (!rows.length) return toast.info('Tidak ada data untuk diekspor.');

  const detail = rows.map((l) => {
    const peg = state.pegawai.find((p) => p.nid === l.nid) || {};
    return {
      NID: l.nid,
      Nama_Pegawai: l.nama,
      Email_Korporat: peg.email || `${(l.nid || 'user').toLowerCase()}@plnnps.co.id`,
      Kode_Jabatan: peg.kode_jabatan || 'PLN-STF-01',
      Unit_Kerja: l.unit || peg.unit || 'Divisi TDC',
      Kategori_Data: 'PELATIHAN',
      Judul_Sertifikasi_Atau_Pelatihan: l.judul,
      Penyelenggara: l.provider || 'PLN Corporate University',
      Tahun: l.tahun,
      Tanggal_Terbit_Atau_Mulai: toIsoDate(l.tanggal_mulai),
      Tanggal_Selesai: toIsoDate(l.tanggal_selesai),
      Nama_File_PDF: l.file_name || buildFileName(l.nid, l.nama, l.judul),
      Scan_PDF: l.has_pdf ? 'Ada' : 'Belum',
    };
  });

  const wb = window.XLSX.utils.book_new();
  window.XLSX.utils.book_append_sheet(wb, window.XLSX.utils.json_to_sheet(detail), 'Data_Pelatihan');
  const filePrefix = isSelectedMode ? 'Export_Terpilih_Pelatihan_TDC' : 'Laporan_Pelatihan_TDC';
  window.XLSX.writeFile(wb, `${filePrefix}_${toIsoDate(todayWib())}.xlsx`);

  if (isSelectedMode) {
    const withPdf = rows.filter((l) => l.has_pdf && l.file_pdf_path);
    for (const item of withPdf) {
      await downloadItem(item, 'pelatihan');
    }
    toast.ok(
      withPdf.length
        ? `File Excel (${rows.length} baris siap import) dan ${withPdf.length} berkas PDF pelatihan berhasil diunduh.`
        : `File Excel (${rows.length} baris siap import) berhasil diunduh.`,
      'Export Terpilih Selesai',
    );
  }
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
      toast.ok(`${ids.length} data pelatihan dikemas dalam ZIP (berisi PDF + 1 Excel Gabungan + masing-masing Excel per peserta).`, 'Unduh ZIP Selesai');
    } catch (e) { toast.err(e.message, 'Gagal Mengunduh ZIP'); }
  });
}

// ------------------------------------------------------------------ FASE 5 (WAVE 2): Jadwal Pelatihan Mingguan & Generator Flyer WA
let jadwalMingguanList = [];
let flyerTheme = 'dark';
let cachedLogoImg = null;

function ensureLogoLoaded() {
  if (cachedLogoImg) return Promise.resolve(cachedLogoImg);
  return new Promise((resolve) => {
    const img = new Image();
    img.addEventListener('load', () => { cachedLogoImg = img; resolve(img); });
    img.addEventListener('error', () => resolve(null));
    img.src = '/public/img/pln_logo.png';
  });
}

async function openJadwalMingguanModal() {
  openModal(`<h3>🎨 Jadwal Pelatihan Mingguan &amp; Generator Flyer WA Otomatis</h3>
    <p class="note">Kelola rencana jadwal pelatihan mingguan TDC, pantau konfirmasi 5 PIC TDC (Mas Risanto, Mas Rahman, Pak Juned, Mbak Janne, Mas Oki), dan unduh gambar Flyer resmi siap kirim ke WhatsApp tanpa perlu edit manual di Canva.</p>
    <div class="form-grid two" style="background:var(--bg-subtle); padding:12px 14px; border-radius:10px; border:1px solid var(--border-color);">
      <label class="field"><span>Periode Minggu (Tampil di Header Flyer)</span>
        <input id="jmPeriode" value="Minggu I November 2026 (2–6 Nov 2026)" data-input="renderFlyerCanvas">
      </label>
      <label class="field"><span>Tema Desain Flyer WA</span>
        <select id="jmTheme" data-change="changeFlyerTheme">
          <option value="dark">🌙 Dark Corporate PLN NPS (Executive Navy)</option>
          <option value="light">☀️ Light Clean PLN NPS (Bright Cyan &amp; White)</option>
        </select>
      </label>
      <label class="field full"><span>Judul Program Pelatihan / Sertifikasi Baru <b class="req">*</b></span>
        <input id="jmJudul" placeholder="mis. Pembinaan &amp; Sertifikasi Ahli K3 Listrik Kemnaker RI">
      </label>
      <label class="field"><span>Tanggal Pelaksanaan <b class="req">*</b></span>
        <input id="jmTanggal" placeholder="mis. 2 – 6 November 2026 / 26 &amp; 28 Okt 2026">
      </label>
      <label class="field"><span>Lokasi / Metode</span>
        <input id="jmLokasi" value="Online Zoom Meeting" placeholder="Online Zoom / Offline TDC R. 301 / Hotel Alana">
      </label>
      <label class="field"><span>PIC TDC</span>
        <select id="jmPic">
          <option value="Mas Risanto">Mas Risanto</option>
          <option value="Mas Rahman">Mas Rahman</option>
          <option value="Pak Juned">Pak Juned</option>
          <option value="Mbak Janne">Mbak Janne</option>
          <option value="Mas Oki">Mas Oki</option>
        </select>
      </label>
      <label class="field"><span>Status &amp; Estimasi Peserta</span>
        <div style="display:flex; gap:8px;">
          <select id="jmStatus" style="flex:1.3;">
            <option value="Lanjut">✅ Lanjut (Tampil di Flyer)</option>
            <option value="Menunggu Konfirmasi">⏳ Menunggu Konfirmasi PIC</option>
            <option value="Cancel">❌ Cancel / Ditunda</option>
          </select>
          <input type="number" id="jmPeserta" value="20" min="1" max="500" style="flex:0.7;" title="Estimasi jumlah peserta">
        </div>
      </label>
      <div class="full" style="display:flex; justify-content:flex-end; gap:8px;">
        <button type="button" class="btn btn-primary btn-sm" data-action="addJadwalMingguan">+ Tambahkan ke Jadwal Mingguan</button>
      </div>
    </div>

    <div class="horiz-pair" style="margin-top:16px; align-items:start;">
      <div>
        <div class="panel-header">
          <h4>Daftar Rencana Pelatihan Minggu Ini</h4>
          <button type="button" class="btn btn-outline btn-sm" data-action="copyKonfirmasiPicWa">📋 Salin Teks Konfirmasi 5 PIC WA</button>
        </div>
        <div class="table-scroll-container-sm"><table class="mini-table" id="jadwalMingguanTable"><tbody><tr><td><div class="skeleton-line"></div></td></tr></tbody></table></div>
      </div>
      <div style="text-align:center; background:var(--bg-subtle); padding:12px; border-radius:12px; border:1px solid var(--border-color);">
        <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:8px;">
          <b style="font-size:12.5px;">Pratinjau Flyer Resmi (1080×1920 px)</b>
          <button type="button" class="btn btn-primary btn-sm" data-action="downloadFlyerMingguanPng">⬇️ Unduh Gambar Flyer (.PNG)</button>
        </div>
        <canvas id="flyerMingguanCanvas" width="1080" height="1920" style="width:100%; max-width:300px; height:auto; border-radius:10px; box-shadow:0 10px 25px rgba(0,0,0,0.22); border:1px solid var(--border-color);"></canvas>
      </div>
    </div>`, { wide: true, label: 'Jadwal Mingguan & Flyer WA' });

  await loadJadwalMingguan();
}

async function loadJadwalMingguan() {
  try {
    const res = await api.get('/api/pelatihan/jadwal-mingguan');
    jadwalMingguanList = res.data || [];
    if (jadwalMingguanList.length && byId('jmPeriode') && !byId('jmPeriode').dataset.edited) {
      byId('jmPeriode').value = jadwalMingguanList[0].periode_minggu || 'Minggu I November 2026';
    }
    renderJadwalMingguanTable();
    await renderFlyerCanvas();
  } catch (e) {
    const tbl = byId('jadwalMingguanTable');
    if (tbl) tbl.innerHTML = `<tbody>${emptyRow(5, e.message)}</tbody>`;
  }
}

function renderJadwalMingguanTable() {
  const tbl = byId('jadwalMingguanTable');
  if (!tbl) return;
  const canEdit = canManage();
  tbl.innerHTML = `<thead><tr><th>Program Pelatihan</th><th>Tanggal &amp; Lokasi</th><th>PIC TDC</th><th>Status</th><th>Aksi</th></tr></thead>
    <tbody>${jadwalMingguanList.length ? jadwalMingguanList.map((j) => `<tr>
      <td><b>${esc(j.judul_pelatihan)}</b><small class="muted-block">Est. ${j.estimasi_peserta || 20} peserta</small></td>
      <td><b>${esc(j.tanggal_pelaksanaan)}</b><small class="muted-block">${esc(j.lokasi_metode)}</small></td>
      <td><span class="badge-rc">${esc(j.pic_tdc)}</span></td>
      <td>
        <select class="role-sel-inline" data-change="toggleStatusJadwalMingguan" data-id="${j.id_jadwal}" ${canEdit ? '' : 'disabled'}>
          <option value="Lanjut" ${j.status_pelaksanaan === 'Lanjut' ? 'selected' : ''}>✅ Lanjut</option>
          <option value="Menunggu Konfirmasi" ${j.status_pelaksanaan === 'Menunggu Konfirmasi' ? 'selected' : ''}>⏳ Menunggu</option>
          <option value="Cancel" ${j.status_pelaksanaan === 'Cancel' ? 'selected' : ''}>❌ Cancel</option>
        </select>
      </td>
      <td>
        ${canEdit ? `<button type="button" class="icon-btn danger" title="Hapus jadwal" data-action="deleteJadwalMingguan" data-id="${j.id_jadwal}">${ICON.trash}</button>` : ''}
      </td>
    </tr>`).join('') : emptyRow(5, 'Belum ada jadwal pelatihan mingguan.')}</tbody>`;
}

async function addJadwalMingguan(btn) {
  const periode = (byId('jmPeriode')?.value || 'Minggu Ini').trim();
  const judul = (byId('jmJudul')?.value || '').trim();
  const tanggal = (byId('jmTanggal')?.value || '').trim();
  const lokasi = (byId('jmLokasi')?.value || 'Online Zoom').trim();
  const pic = byId('jmPic')?.value || 'Mas Risanto';
  const statusPel = byId('jmStatus')?.value || 'Lanjut';
  const peserta = parseInt(byId('jmPeserta')?.value || '20', 10);

  if (!judul) return toast.warn('Judul program pelatihan wajib diisi.', 'Data Belum Lengkap');
  if (!tanggal) return toast.warn('Tanggal pelaksanaan wajib diisi.', 'Data Belum Lengkap');

  await withBusy(btn, 'Menyimpan...', async () => {
    try {
      await api.post('/api/pelatihan/jadwal-mingguan', {
        periode_minggu: periode,
        judul_pelatihan: judul,
        tanggal_pelaksanaan: tanggal,
        lokasi_metode: lokasi,
        pic_tdc: pic,
        estimasi_peserta: peserta,
        status_pelaksanaan: statusPel,
      });
      if (byId('jmJudul')) byId('jmJudul').value = '';
      if (byId('jmTanggal')) byId('jmTanggal').value = '';
      toast.ok('Jadwal pelatihan ditambahkan & Flyer WA diperbarui.', 'Jadwal Tersimpan');
      await loadJadwalMingguan();
    } catch (e) {
      toast.err(e.message, 'Gagal Menyimpan Jadwal');
    }
  });
}

async function toggleStatusJadwalMingguan(el) {
  const id = Number(el.dataset.id);
  const item = jadwalMingguanList.find((x) => x.id_jadwal === id);
  if (!item) return;
  try {
    await api.put(`/api/pelatihan/jadwal-mingguan/${id}`, {
      ...item,
      status_pelaksanaan: el.value,
    });
    item.status_pelaksanaan = el.value;
    await renderFlyerCanvas();
    toast.ok(`Status "${item.judul_pelatihan}" diubah menjadi ${el.value}.`);
  } catch (e) {
    toast.err(e.message, 'Gagal Mengubah Status');
  }
}

async function deleteJadwalMingguan(el) {
  const id = Number(el.dataset.id);
  try {
    await api.del(`/api/pelatihan/jadwal-mingguan/${id}`);
    jadwalMingguanList = jadwalMingguanList.filter((x) => x.id_jadwal !== id);
    renderJadwalMingguanTable();
    await renderFlyerCanvas();
    toast.ok('Jadwal pelatihan dihapus.');
  } catch (e) {
    toast.err(e.message, 'Gagal Menghapus Jadwal');
  }
}

function changeFlyerTheme(el) {
  flyerTheme = el.value || 'dark';
  renderFlyerCanvas();
}

function wrapCanvasText(ctx, text, maxWidth) {
  const words = String(text || '').split(/\s+/);
  const lines = [];
  let cur = '';
  words.forEach((w) => {
    const test = cur ? `${cur} ${w}` : w;
    if (ctx.measureText(test).width > maxWidth && cur) {
      lines.push(cur);
      cur = w;
    } else {
      cur = test;
    }
  });
  if (cur) lines.push(cur);
  return lines;
}

async function renderFlyerCanvas() {
  const canvas = byId('flyerMingguanCanvas');
  if (!canvas) return;
  const ctx = canvas.getContext('2d');
  const W = canvas.width;
  const H = canvas.height;
  const isDark = (byId('jmTheme')?.value || flyerTheme) === 'dark';
  const periode = (byId('jmPeriode')?.value || 'Minggu I November 2026').trim();
  const activeItems = jadwalMingguanList.filter((j) => j.status_pelaksanaan === 'Lanjut');

  // Background gradient
  const grad = ctx.createLinearGradient(0, 0, 0, H);
  if (isDark) {
    grad.addColorStop(0, '#041E3A');
    grad.addColorStop(0.5, '#072B52');
    grad.addColorStop(1, '#031529');
  } else {
    grad.addColorStop(0, '#F0F9FF');
    grad.addColorStop(0.5, '#FFFFFF');
    grad.addColorStop(1, '#E0F2FE');
  }
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, W, H);

  // Decorative top accent bar (PLN Yellow & Electric Cyan)
  ctx.fillStyle = '#FFCC00';
  ctx.fillRect(0, 0, W * 0.65, 18);
  ctx.fillStyle = '#00A2B9';
  ctx.fillRect(W * 0.65, 0, W * 0.35, 18);

  // Header Logo & Corporate Identity
  const logo = await ensureLogoLoaded();
  if (logo) {
    ctx.fillStyle = '#FFFFFF';
    ctx.beginPath();
    ctx.roundRect(70, 68, 96, 96, 18);
    ctx.fill();
    ctx.drawImage(logo, 82, 80, 72, 72);
  }

  ctx.textAlign = 'left';
  ctx.fillStyle = isDark ? '#38BDF8' : '#0078C1';
  ctx.font = 'bold 26px Inter, sans-serif';
  ctx.fillText('PT PLN NUSANTARA POWER SERVICES', logo ? 190 : 70, 108);
  ctx.fillStyle = isDark ? '#CBD5E1' : '#475569';
  ctx.font = '600 22px Inter, sans-serif';
  ctx.fillText('DIVISI TRAINING & DEVELOPMENT CENTER (TDC)', logo ? 190 : 70, 144);

  // Main Title
  ctx.fillStyle = isDark ? '#FFFFFF' : '#0F172A';
  ctx.font = '800 54px Inter, sans-serif';
  ctx.fillText('JADWAL PELATIHAN &', 70, 250);
  ctx.fillStyle = isDark ? '#FFCC00' : '#003366';
  ctx.fillText('SERTIFIKASI MINGGUAN', 70, 316);

  // Period Pill Badge
  ctx.fillStyle = isDark ? 'rgba(0, 162, 185, 0.25)' : '#003366';
  ctx.beginPath();
  ctx.roundRect(70, 350, W - 140, 68, 16);
  ctx.fill();
  ctx.fillStyle = isDark ? '#5FD3E2' : '#FFCC00';
  ctx.font = 'bold 28px Inter, sans-serif';
  ctx.fillText(`📅 PERIODE: ${periode.toUpperCase()}`, 100, 394);

  // Cards for each 'Lanjut' training
  let y = 460;
  if (!activeItems.length) {
    ctx.fillStyle = isDark ? 'rgba(255,255,255,0.06)' : '#F8FAFC';
    ctx.beginPath();
    ctx.roundRect(70, y, W - 140, 220, 22);
    ctx.fill();
    ctx.fillStyle = isDark ? '#94A3B8' : '#64748B';
    ctx.font = '600 28px Inter, sans-serif';
    ctx.fillText('Belum ada program berstatus "Lanjut" pada periode ini.', 110, y + 120);
  } else {
    activeItems.slice(0, 6).forEach((item, idx) => {
      const cardH = 205;
      ctx.fillStyle = isDark ? 'rgba(15, 39, 68, 0.92)' : '#FFFFFF';
      ctx.strokeStyle = isDark ? 'rgba(56, 189, 248, 0.35)' : '#BAE6FD';
      ctx.lineWidth = 3;
      ctx.beginPath();
      ctx.roundRect(70, y, W - 140, cardH, 22);
      ctx.fill();
      ctx.stroke();

      // Left number accent stripe
      ctx.fillStyle = idx % 2 === 0 ? '#00A2B9' : '#FFCC00';
      ctx.beginPath();
      ctx.roundRect(70, y, 18, cardH, [22, 0, 0, 22]);
      ctx.fill();

      // Title (wrapped up to 2 lines)
      ctx.fillStyle = isDark ? '#FFFFFF' : '#0F172A';
      ctx.font = 'bold 31px Inter, sans-serif';
      const titleLines = wrapCanvasText(ctx, item.judul_pelatihan, W - 240).slice(0, 2);
      titleLines.forEach((line, lIdx) => {
        ctx.fillText(line, 114, y + 52 + lIdx * 38);
      });

      const metaY = y + (titleLines.length > 1 ? 138 : 112);
      ctx.fillStyle = isDark ? '#38BDF8' : '#0284C7';
      ctx.font = 'bold 24px Inter, sans-serif';
      ctx.fillText(`🗓️ ${item.tanggal_pelaksanaan}`, 114, metaY);

      ctx.fillStyle = isDark ? '#CBD5E1' : '#475569';
      ctx.font = '600 23px Inter, sans-serif';
      ctx.fillText(`📍 ${item.lokasi_metode}   •   👤 PIC: ${item.pic_tdc} (${item.estimasi_peserta || 20} Peserta)`, 114, metaY + 38);

      y += cardH + 24;
    });
  }

  // Footer Bar
  ctx.fillStyle = isDark ? '#020F1F' : '#003366';
  ctx.fillRect(0, H - 110, W, 110);
  ctx.fillStyle = '#FFFFFF';
  ctx.font = '600 22px Inter, sans-serif';
  ctx.fillText('Sistem Informasi Monitoring Pelatihan & Sertifikasi — Divisi TDC PT PLN NPS', 70, H - 58);
  ctx.fillStyle = '#FFCC00';
  ctx.font = 'bold 20px Inter, sans-serif';
  ctx.fillText('energi untuk negeri • www.plnnps.co.id', 70, H - 26);
}

function downloadFlyerMingguanPng() {
  const canvas = byId('flyerMingguanCanvas');
  if (!canvas) return;
  const a = document.createElement('a');
  a.href = canvas.toDataURL('image/png');
  a.download = `Flyer_Jadwal_Pelatihan_TDC_${toIsoDate(todayWib())}.png`;
  document.body.appendChild(a);
  a.click();
  a.remove();
  toast.ok('Gambar Flyer WA (1080×1920 PNG) berhasil diunduh! Siap dikirim ke grup WhatsApp.', 'Flyer WA Siap');
}

async function copyKonfirmasiPicWa() {
  const periode = (byId('jmPeriode')?.value || 'Minggu Ini').trim();
  const lines = [
    `*KONFIRMASI JADWAL PELATIHAN & SERTIFIKASI TDC*`,
    `📅 *Periode:* ${periode}`,
    `Mohon izin konfirmasi Bapak/Ibu PIC TDC (Mas Risanto, Mas Rahman, Pak Juned, Mbak Janne, Mas Oki) terkait status pelaksanaan pelatihan berikut:`,
    '',
  ];
  jadwalMingguanList.forEach((j, idx) => {
    const icon = j.status_pelaksanaan === 'Lanjut' ? '✅' : (j.status_pelaksanaan === 'Cancel' ? '❌' : '⏳');
    lines.push(`${idx + 1}. *${j.judul_pelatihan}*`);
    lines.push(`   🗓️ Tanggal: ${j.tanggal_pelaksanaan} | 📍 ${j.lokasi_metode}`);
    lines.push(`   👤 PIC: *${j.pic_tdc}* — Status: ${icon} *${j.status_pelaksanaan.toUpperCase()}*`);
    lines.push('');
  });
  lines.push('_Terima kasih Bapak/Ibu. Flyer resmi otomatis diterbitkan setelah status terkonfirmasi Lanjut._');
  const txt = lines.join('\n');
  try {
    await navigator.clipboard.writeText(txt);
    toast.ok('Teks konfirmasi 5 PIC TDC berhasil disalin ke clipboard! Siap di-paste ke grup WA.', 'Teks WA Tersalin');
  } catch (_) {
    toast.info(txt, 'Salin Manual');
  }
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
    openJadwalMingguanModal,
    addJadwalMingguan,
    toggleStatusJadwalMingguan,
    deleteJadwalMingguan,
    changeFlyerTheme,
    renderFlyerCanvas,
    downloadFlyerMingguanPng,
    copyKonfirmasiPicWa,
  });
}
