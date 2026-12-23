/* ============================================================================
 * KATEGORI        : FRONTEND FITUR - DATA PELATIHAN & JADWAL MINGGUAN
 * FUNGSI          : Tabel pelatihan non-expired, input/scan bukti, ZIP massal,
 *                   rekap jadwal mingguan + broadcast WA, dan terbit PDF+QR resmi.
 * CARI            : [CARI: data pelatihan, jadwal mingguan tdc, broadcast wa pic, sertifikat pelatihan qr]
 * TITIK UBAH UTAMA: filteredPelatihan, renderLatTable, savePelatihan, openJadwalMingguanModal, openGeneratePelatihanCert, initPelatihan
 * ============================================================================ */

/** Data Pelatihan (NON-EXPIRED): tabel, tambah (+PDF), catat pelatihan ulang, ganti scan, hapus, export. */
import { api, apiUrl, filenameFromDisposition } from '../core/api.js';
import { state, canManage, isAdmin, isViewer } from '../core/store.js';
import { registerActions } from '../core/actions.js';
import { registerView } from '../core/session.js';
import { syncData, mapPelatihan } from '../core/data.js';
import { openModal, closeModal, confirmDialog, withBusy } from '../ui/modal.js';
import { toast } from '../ui/toast.js';
import { paginate, pagerHtml, emptyRow } from '../ui/table.js';
import { ICON } from '../ui/icons.js';
import { esc, byId } from '../utils/html.js';
import { fmtDate, toIsoDate, todayWib, parseDateOnly } from '../utils/date.js';
import { buildFileName, formatEmailDisplay, formatNidDisplay, isSyntheticNid, nidDisplayHtml } from '../utils/filename.js';
import { ensureXlsx } from '../utils/xlsx_loader.js';
import { stagedFile, clearStaged, downloadItem } from './pdf.js';

/** Saring dan urutkan daftar pelatihan aktif sesuai pencarian, unit, tahun, dan peran viewer. */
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
  const useServer = !isViewer() && Boolean(state.pagination?.pelatihan?.has_more || state.dashboard?.pelatihan_stats);
  const ps = useServer ? (state.dashboard?.pelatihan_stats || {}) : null;
  const totalCatatan = ps ? (ps.total ?? state.pagination?.pelatihan?.total ?? rows.length) : rows.length;
  const totalProgram = ps ? (ps.program_berbeda ?? new Set(rows.map((l) => l.judul)).size) : new Set(rows.map((l) => l.judul)).size;
  const realisasiTahun = ps ? (ps.tahun_ini ?? state.dashboard?.pelatihan_tahun_ini ?? rows.filter((l) => l.tahun === y).length) : rows.filter((l) => l.tahun === y).length;
  const personilTerlatih = ps ? (ps.personil_terlatih ?? new Set(rows.map((l) => l.nid)).size) : new Set(rows.map((l) => l.nid)).size;
  el.innerHTML = [
    ['Total Catatan Pelatihan', totalCatatan],
    ['Program Pelatihan Berbeda', totalProgram],
    [`Realisasi Tahun ${y}`, realisasiTahun],
    ['Personil Terlatih', personilTerlatih],
  ].map(([label, num]) => `<div class="kpi"><div class="label">${label}</div><div class="num">${num}</div></div>`).join('');
}

let latReqSeq = 0;

function mergeLatCache(mapped) {
  if (!mapped.length) return;
  const existing = new Set(state.pelatihan.map((x) => x.id));
  const extra = mapped.filter((x) => !existing.has(x.id));
  if (extra.length) state.pelatihan.push(...extra);
}

function paintLatRows(tbl, pg, canEdit, admin, hasAnyData) {
  const allChecked = pg.items.length > 0 && pg.items.every((l) => state.selectedLat.has(l.id));
  tbl.innerHTML = `<thead><tr>${canEdit ? `<th class="sel-col"><input type="checkbox" aria-label="Pilih semua" data-change="toggleSelectAllLat" ${allChecked ? 'checked' : ''}></th>` : ''}
    <th>Pegawai</th><th>Judul pelatihan</th><th>Penyelenggara</th><th>Mulai</th><th>Selesai</th><th>Masa berlaku</th><th>Aksi</th></tr></thead><tbody>${
    pg.items.length ? pg.items.map((l) => `<tr>
      ${canEdit ? `<td class="sel-col"><input type="checkbox" aria-label="Pilih ${esc(l.judul)}" data-change="toggleSelectLat" data-id="${esc(l.id)}" ${state.selectedLat.has(l.id) ? 'checked' : ''}></td>` : ''}
      <td><button type="button" class="link-cell" data-action="openPersonil" data-nid="${esc(l.nid)}" data-mode="pelatihan"><b>${esc(l.nama)}</b><small>${nidDisplayHtml(l.nid, esc)}${l.unit ? ' · ' + esc(l.unit) : ''}</small></button></td>
      <td>${esc(l.judul)}</td><td>${esc(l.provider)}</td><td class="nowrap">${fmtDate(l.tanggal_mulai)}</td><td class="nowrap">${fmtDate(l.tanggal_selesai)}</td>
      <td><span class="status history">Tidak kedaluwarsa</span></td>
      <td class="nowrap row-actions">
        ${canEdit ? `<button class="icon-btn" title="${l.has_pdf ? 'Terbitkan Ulang Sertifikat PDF + QR Resmi' : 'Generate Sertifikat PDF + QR Resmi'}" aria-label="Generate Sertifikat QR" data-action="openGeneratePelatihanCert" data-id="${l.id_pelatihan}" style="color:#0284c7;">
          <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="8" r="6"></circle><path d="M15.477 12.89 17 22l-5-3-5 3 1.523-9.11"></path></svg>
        </button>` : ''}
        ${l.qr_token ? `<a class="icon-btn" title="Buka Portal Verifikasi QR Resmi" aria-label="Verifikasi QR" href="${apiUrl('/verify/cert/' + esc(l.qr_token))}" target="_blank" rel="noopener noreferrer" style="color:#16a34a;">
          <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="3" width="7" height="7"></rect><rect x="14" y="3" width="7" height="7"></rect><rect x="3" y="14" width="7" height="7"></rect><path d="M14 14h3v3h-3zM17 17h4v4h-4zM14 20h2"></path></svg>
        </a>` : ''}
        <button class="icon-btn renew" title="Catat pelatihan ulang (tahun baru)" aria-label="Catat ulang" data-action="openPelatihanForm" data-from="${esc(l.id)}" ${canEdit ? '' : 'hidden'}>${ICON.renew}</button>
        <button class="icon-btn" title="${l.has_pdf ? 'Ganti scan' : 'Unggah scan'}" aria-label="Unggah / ganti scan" data-action="openEditScan" data-id="${esc(l.id)}" data-kind="pelatihan" ${canEdit ? '' : 'hidden'}>${ICON.edit}</button>
        <button class="icon-btn pdf ${l.has_pdf ? '' : 'no-pdf'}" title="${l.has_pdf ? 'Pratinjau / unduh PDF' : 'Belum ada scan'}" aria-label="Pratinjau PDF" data-action="previewPdf" data-id="${esc(l.id)}" data-kind="pelatihan">${ICON.pdf}</button>
        <button class="icon-btn danger" title="Hapus (Admin)" aria-label="Hapus" data-action="hapusPelatihan" data-id="${esc(l.id)}" ${admin ? '' : 'hidden'}>${ICON.trash}</button>
      </td></tr>`).join('') : emptyRow(8, hasAnyData ? 'Tidak ada data yang cocok.' : 'Belum ada data pelatihan.')}</tbody>`;
  byId('latPager').innerHTML = pagerHtml('lat', pg);
  const bar = byId('latBulkBar');
  if (bar) { bar.hidden = state.selectedLat.size === 0; byId('latBulkCount').textContent = `${state.selectedLat.size} dipilih`; byId('btnBulkDeleteLat').hidden = !admin; }
}

/** Render tabel pelatihan beserta filter unit/tahun dan dukungan paginasi server. */
export async function renderLatTable() {
  const tbl = byId('latTable');
  if (!tbl) return;
  renderKpi();
  const unitSel = byId('latUnitFilter');
  if (unitSel) {
    const prevU = unitSel.value;
    const dashAvailUnits = state.dashboard?.available_units || [];
    const dashUnits = (state.dashboard?.per_unit || []).map((u) => u.unit_kerja);
    const units = [...new Set([...state.pelatihan.map((l) => l.unit), ...state.pegawai.map((p) => p.unit), ...dashAvailUnits, ...dashUnits].filter(Boolean))].sort();
    unitSel.innerHTML = `<option value="">Semua unit kerja</option>${units.map((u) => `<option value="${esc(u)}">${esc(u)}</option>`).join('')}`;
    if (units.includes(prevU)) unitSel.value = prevU;
  }
  const sel = byId('latYearFilter');
  if (sel) {
    const prev = sel.value;
    const dashYears = state.dashboard?.pelatihan_stats?.daftar_tahun || [];
    const years = [...new Set([...state.pelatihan.map((l) => l.tahun), ...dashYears].filter(Boolean))].sort((a, b) => b - a);
    sel.innerHTML = `<option value="">Semua tahun</option>${years.map((y) => `<option value="${y}">${y}</option>`).join('')}`;
    if (years.map(String).includes(prev)) sel.value = prev;
  }

  const canEdit = canManage();
  const admin = isAdmin();
  const hasMoreServer = Boolean(state.pagination?.pelatihan?.has_more);
  const curPage = Math.max(1, state.page.lat || 1);
  const q = (byId('latSearch')?.value || '').trim();
  const unit = byId('latUnitFilter')?.value || '';
  const year = byId('latYearFilter')?.value || '';

  if (hasMoreServer || curPage > 1) {
    const reqId = ++latReqSeq;
    const params = new URLSearchParams({ page: String(curPage), limit: '50' });
    if (q) params.set('q', q);
    if (unit) params.set('unit_kerja', unit);
    if (year) params.set('tahun', year);
    try {
      const res = await api.get(`/api/pelatihan?${params.toString()}`);
      if (reqId !== latReqSeq) return;
      const items = (res.data || []).map(mapPelatihan);
      mergeLatCache(items);
      const total = Number(res.total || 0);
      const limit = Number(res.limit || 50);
      const page = Number(res.page || curPage);
      const pages = Number(res.pages || Math.max(1, Math.ceil(total / limit)));
      state.page.lat = page;
      paintLatRows(tbl, {
        page, pages, total, items,
        from: total ? (page - 1) * limit + 1 : 0,
        to: Math.min(page * limit, total),
      }, canEdit, admin, total > 0 || state.pelatihan.length > 0);
      return;
    } catch (_err) {
      if (reqId !== latReqSeq) return;
    }
  }

  const rows = filteredPelatihan();
  const pg = paginate(rows, curPage);
  state.page.lat = pg.page;
  paintLatRows(tbl, pg, canEdit, admin, state.pelatihan.length > 0);
}

function openPelatihanForm(el) {
  if (!canManage()) return;
  const from = el && el.dataset.from ? state.pelatihan.find((x) => x.id === el.dataset.from) : null;
  const presetNid = from ? from.nid : (el && el.dataset.nid ? el.dataset.nid : '');
  const maxDate = `${todayWib().getFullYear()}-12-31`;
  openModal(`<h3>${from ? 'Catat pelatihan ulang' : 'Data pelatihan baru'}</h3>
    <p class="note">Pelatihan tidak memiliki masa kedaluwarsa. ${from ? 'Pelatihan sebelumnya tetap tersimpan sebagai catatan tersendiri.' : ''}</p>
    <div class="form-grid two">
      <label class="field"><span>NID pegawai <b class="req">*</b></span><input id="fLatNid" list="nidListLat" value="${esc(presetNid)}" data-input="updateLatPreview" autocomplete="off"></label>
      <div class="field"><span>Nama pegawai</span><div class="readonly" id="fLatNama">—</div></div>
      <label class="field full"><span>Judul pelatihan <b class="req">*</b></span><input id="fLatJudul" value="${esc(from ? from.judul : '')}" data-input="updateLatPreview"></label>
      <label class="field full"><span>Penyelenggara</span><input id="fLatProv" value="${esc(from ? from.provider : 'PLN Corporate University')}"></label>
      <label class="field"><span>Tanggal mulai <b class="req">*</b></span><input type="date" id="fLatMulai" min="1980-01-01" max="${maxDate}"></label>
      <label class="field"><span>Tanggal selesai</span><input type="date" id="fLatSelesai" min="1980-01-01" max="${maxDate}"></label>
      <label class="upload-box full" for="fLatFile"><span class="upload-ico">${ICON.upload}</span><b>Lampirkan bukti / sertifikat pelatihan</b><small>PDF / JPG / PNG · maks. 4 MB</small>
        <input type="file" id="fLatFile" class="visually-hidden" accept="application/pdf,image/jpeg,image/png" data-change="stageFile" data-info="fLatInfo" data-submit="btnSaveLat"></label>
      <div class="file-info full" id="fLatInfo" hidden></div>
      <div class="note full">Nama berkas baku: <code id="fLatName">—</code></div>
    </div>
    <datalist id="nidListLat">${state.pegawai.map((p) => `<option value="${esc(p.nid)}">${esc(p.nama)}${isSyntheticNid(p.nid) ? ' (Tanpa NID)' : ''}</option>`).join('')}</datalist>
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
  if (!(await confirmDialog(`Hapus data pelatihan "${l.judul}" milik ${l.nama} (${formatNidDisplay(l.nid, 'Tanpa NID')}) beserta scan PDF-nya secara permanen?`))) return;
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
  let XLSX;
  try {
    XLSX = await ensureXlsx();
  } catch (e) {
    return toast.err(e?.message || 'Pustaka Excel belum termuat.');
  }
  const isSelectedMode = state.selectedLat.size > 0;
  const rows = isSelectedMode ? state.pelatihan.filter((l) => state.selectedLat.has(l.id)) : filteredPelatihan();
  if (!rows.length) return toast.info('Tidak ada data untuk diekspor.');

  const detail = rows.map((l) => {
    const peg = state.pegawai.find((p) => p.nid === l.nid) || {};
    const cleanEmail = formatEmailDisplay(peg.email, '');
    return {
      NID: formatNidDisplay(l.nid, '-'),
      Nama_Pegawai: l.nama,
      Email_Korporat: cleanEmail || (isSyntheticNid(l.nid) ? '-' : `${(l.nid || 'user').toLowerCase()}@plnnps.co.id`),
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

  const wb = XLSX.utils.book_new();
  XLSX.utils.book_append_sheet(wb, XLSX.utils.json_to_sheet(detail), 'Data_Pelatihan');
  const filePrefix = isSelectedMode ? 'Export_Terpilih_Pelatihan_TDC' : 'Laporan_Pelatihan_TDC';
  XLSX.writeFile(wb, `${filePrefix}_${toIsoDate(todayWib())}.xlsx`);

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

// ------------------------------------------------------------------ FASE 5 (WAVE 2): Jadwal Pelatihan Mingguan & Template Broadcast WA
let jadwalMingguanList = [];

function buildWaBroadcastText() {
  const periode = (byId('jmPeriode')?.value || 'Minggu I November 2026 (2–6 Nov 2026)').trim();
  const lines = [
    `*KONFIRMASI & REKAP JADWAL PELATIHAN MINGGUAN TDC*`,
    `*Periode:* ${periode}`,
    `Mohon izin konfirmasi Bapak/Ibu PIC TDC (Mas Risanto, Mas Rahman, Pak Juned, Mbak Janne, Mas Oki) terkait status pelaksanaan program pelatihan berikut:`,
    '',
  ];
  if (!jadwalMingguanList.length) {
    lines.push('_(Belum ada jadwal pelatihan terdaftar pada periode ini)_');
  } else {
    jadwalMingguanList.forEach((j, idx) => {
      const tag = j.status_pelaksanaan === 'Lanjut' ? '[LANJUT]' : (j.status_pelaksanaan === 'Cancel' ? '[CANCEL]' : '[MENUNGGU]');
      lines.push(`${idx + 1}. *${j.judul_pelatihan}*`);
      lines.push(`   Tanggal: ${j.tanggal_pelaksanaan} | Lokasi: ${j.lokasi_metode}`);
      lines.push(`   PIC TDC: *${j.pic_tdc}* (${j.estimasi_peserta || 20} Peserta) — Status: *${tag}*`);
      lines.push('');
    });
  }
  lines.push('_Terima kasih Bapak/Ibu atas konfirmasinya. Divisi TDC PT PLN Nusantara Power Services._');
  return lines.join('\n');
}

function renderWaBroadcastPreview() {
  const box = byId('jmWaPreviewBox');
  if (box) box.value = buildWaBroadcastText();
}

/** Buka modal pengelolaan jadwal mingguan TDC dan pratinjau teks konfirmasi WA PIC. */
async function openJadwalMingguanModal() {
  openModal(`<h3>${ICON.calendar} Jadwal Pelatihan Mingguan &amp; Template Broadcast WA</h3>
    <p class="note">Kelola rekap jadwal pelatihan mingguan TDC, pantau status konfirmasi 5 PIC TDC (Mas Risanto, Mas Rahman, Pak Juned, Mbak Janne, Mas Oki), dan salin template teks broadcast siap kirim ke grup WhatsApp.</p>
    <div class="form-grid two" style="background:var(--bg-subtle); padding:12px 14px; border-radius:6px; border:1px solid var(--border-color);">
      <label class="field"><span>Periode Minggu</span>
        <input id="jmPeriode" value="Minggu I November 2026 (2–6 Nov 2026)" data-input="renderWaBroadcastPreview">
      </label>
      <label class="field"><span>PIC TDC Penanggung Jawab</span>
        <select id="jmPic">
          <option value="Mas Risanto">Mas Risanto</option>
          <option value="Mas Rahman">Mas Rahman</option>
          <option value="Pak Juned">Pak Juned</option>
          <option value="Mbak Janne">Mbak Janne</option>
          <option value="Mas Oki">Mas Oki</option>
        </select>
      </label>
      <label class="field full"><span>Judul Program Pelatihan / Sertifikasi Baru <b class="req">*</b></span>
        <input id="jmJudul" placeholder="mis. Pembinaan &amp; Sertifikasi Ahli K3 Listrik Kemnaker RI">
      </label>
      <label class="field"><span>Tanggal Pelaksanaan <b class="req">*</b></span>
        <input id="jmTanggal" placeholder="mis. 9 – 13 November 2026">
      </label>
      <label class="field"><span>Lokasi / Metode</span>
        <input id="jmLokasi" value="Online Zoom Meeting" placeholder="Online Zoom / Offline TDC R. 301 / Hotel Alana">
      </label>
      <label class="field full"><span>Status Konfirmasi &amp; Estimasi Peserta</span>
        <div style="display:flex; gap:8px; align-items:center;">
          <select id="jmStatus" style="flex:1.5;">
            <option value="Lanjut">Lanjut (Terkonfirmasi Jalan)</option>
            <option value="Menunggu Konfirmasi">Menunggu Konfirmasi PIC</option>
            <option value="Cancel">Cancel / Ditunda</option>
          </select>
          <input type="number" id="jmPeserta" value="20" min="1" max="500" style="flex:0.6;" title="Estimasi jumlah peserta">
          <button type="button" class="btn btn-primary btn-sm" data-action="addJadwalMingguan">+ Tambahkan ke Jadwal</button>
        </div>
      </label>
    </div>

    <div class="horiz-pair" style="margin-top:14px; align-items:start;">
      <div>
        <div class="panel-header">
          <h4>Daftar Rencana Pelatihan Minggu Ini</h4>
          <span class="muted">Ubah status langsung pada kolom Status</span>
        </div>
        <div class="table-scroll-container-sm"><table class="mini-table" id="jadwalMingguanTable"><tbody><tr><td><div class="skeleton-line"></div></td></tr></tbody></table></div>
      </div>
      <div>
        <div class="panel-header">
          <h4>Template Teks Broadcast &amp; Konfirmasi WA</h4>
          <button type="button" class="btn btn-primary btn-sm" data-action="copyKonfirmasiPicWa">${ICON.copy} Salin Teks Broadcast WA</button>
        </div>
        <textarea id="jmWaPreviewBox" readonly rows="12" style="width:100%; font-family:var(--font-mono); font-size:12px; line-height:1.5; padding:10px 12px; border-radius:6px; border:1px solid var(--border-color); background:var(--bg-subtle); color:var(--text-main); resize:vertical;"></textarea>
      </div>
    </div>`, { wide: true, label: 'Jadwal Pelatihan Mingguan' });

  await loadJadwalMingguan();
}

async function loadJadwalMingguan() {
  try {
    const res = await api.get('/api/pelatihan/jadwal-mingguan');
    jadwalMingguanList = res.data || [];
    if (jadwalMingguanList.length && byId('jmPeriode') && !byId('jmPeriode').dataset.edited) {
      byId('jmPeriode').value = jadwalMingguanList[0].periode_minggu || 'Minggu I November 2026 (2–6 Nov 2026)';
    }
    renderJadwalMingguanTable();
    renderWaBroadcastPreview();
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
          <option value="Lanjut" ${j.status_pelaksanaan === 'Lanjut' ? 'selected' : ''}>Lanjut</option>
          <option value="Menunggu Konfirmasi" ${j.status_pelaksanaan === 'Menunggu Konfirmasi' ? 'selected' : ''}>Menunggu Konfirmasi</option>
          <option value="Cancel" ${j.status_pelaksanaan === 'Cancel' ? 'selected' : ''}>Cancel</option>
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
      toast.ok('Jadwal pelatihan berhasil ditambahkan ke rekap mingguan.', 'Jadwal Tersimpan');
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
    renderWaBroadcastPreview();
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
    renderWaBroadcastPreview();
    toast.ok('Jadwal pelatihan dihapus.');
  } catch (e) {
    toast.err(e.message, 'Gagal Menghapus Jadwal');
  }
}

async function copyKonfirmasiPicWa() {
  const txt = buildWaBroadcastText();
  try {
    await navigator.clipboard.writeText(txt);
    toast.ok('Teks konfirmasi 5 PIC TDC berhasil disalin ke clipboard! Siap di-paste ke grup WA.', 'Teks WA Tersalin');
  } catch (_) {
    toast.info(txt, 'Salin Manual');
  }
}

/** Buka modal penerbitan sertifikat PDF + QR verifikasi resmi untuk catatan pelatihan internal. */
async function openGeneratePelatihanCert(el) {
  if (!canManage()) return;
  const idPel = Number(el?.dataset?.id || 0);
  const item = state.pelatihan.find((x) => x.id_pelatihan === idPel);
  if (!item) return toast.err('Data pelatihan tidak ditemukan.');

  let tplOpts = '<option value="">Template Desain Aktif Saat Ini (Otomatis)</option>';
  try {
    const res = await api.get('/api/sertifikat-eksternal/template-desain/list');
    (res.data || []).forEach((t) => {
      tplOpts += `<option value="${t.id_template}" ${t.is_active ? 'selected' : ''}>${esc(t.nama_template)}${t.is_active ? ' (Aktif)' : ''}</option>`;
    });
  } catch (_) {}

  openModal(`
    <h3>Generate Sertifikat Pelatihan + QR Resmi</h3>
    <p class="note">Menerbitkan berkas PDF sertifikat (&le; 250 KB) lengkap dengan QR Verifikasi Digital langsung ke profil <b>${esc(item.nama)}</b> (${esc(formatNidDisplay(item.nid, 'Tanpa NID'))}).</p>
    <div style="background:var(--bg-subtle,#f8fafc);border:1px solid var(--border-color,#cbd5e1);border-radius:6px;padding:10px 12px;margin-bottom:12px;font-size:0.85rem;">
      <div><b>Program Pelatihan:</b> ${esc(item.judul)}</div>
      <div class="muted">Penyelenggara: ${esc(item.provider)} · Tahun ${esc(item.tahun)} (Non-Expired)</div>
    </div>
    <div class="form-grid two">
      <label class="field"><span>Nomor Sertifikat</span>
        <input id="genLatNomor" value="${esc(item.nomor_sertifikat || '')}" placeholder="Otomatis jika dikosongkan">
      </label>
      <label class="field"><span>Kota Penerbitan</span>
        <input id="genLatKota" value="Surabaya">
      </label>
      <label class="field"><span>Template Desain</span>
        <select id="genLatTpl">${tplOpts}</select>
      </label>
      <label class="field"><span>Predikat Kelulusan</span>
        <select id="genLatPredikat">
          <option value="Lulus Kompeten">Lulus Kompeten</option>
          <option value="Sangat Baik (Distinction)">Sangat Baik (Distinction)</option>
          <option value="Dengan Pujian (Honors)">Dengan Pujian (Honors)</option>
          <option value="Peserta Pelatihan">Peserta Pelatihan</option>
        </select>
      </label>
      <label class="field"><span>Nama Pejabat Penandatangan *</span>
        <input id="genLatSignerNama" value="" placeholder="Masukkan nama pejabat penandatangan" required>
      </label>
      <label class="field"><span>Jabatan Penandatangan *</span>
        <input id="genLatSignerJab" value="" placeholder="Masukkan jabatan penandatangan" required>
      </label>
      <label class="field" style="grid-column:1 / -1;display:flex;align-items:center;gap:8px;flex-direction:row;margin-top:2px;">
        <input type="checkbox" id="genLatIncludeInstansi">
        <span>Sertakan asal direktori / unit kerja pegawai di sertifikat (default nonaktif)</span>
      </label>
    </div>
    <div class="modal-actions">
      <button type="button" class="btn btn-outline" data-action="closeModal">Batal</button>
      <button type="button" class="btn btn-primary" id="btnExecGenLatCert" data-action="submitGeneratePelatihanCert" data-id="${idPel}">
        Terbitkan PDF + QR Verifikasi
      </button>
    </div>
  `, { label: 'Generate Sertifikat Pelatihan' });
}

async function submitGeneratePelatihanCert(btn) {
  const idPel = Number(btn?.dataset?.id || 0);
  if (!idPel) return;
  const signerNama = (byId('genLatSignerNama')?.value || '').trim();
  const signerJab = (byId('genLatSignerJab')?.value || '').trim();
  if (!signerNama) {
    toast.err('Nama pejabat penandatangan wajib diisi.', 'Form Belum Lengkap');
    byId('genLatSignerNama')?.focus();
    return;
  }
  if (!signerJab) {
    toast.err('Jabatan penandatangan wajib diisi.', 'Form Belum Lengkap');
    byId('genLatSignerJab')?.focus();
    return;
  }
  const tplRaw = byId('genLatTpl')?.value;
  const payload = {
    nomor_sertifikat: (byId('genLatNomor')?.value || '').trim(),
    kota_terbit: (byId('genLatKota')?.value || 'Surabaya').trim(),
    predikat: byId('genLatPredikat')?.value || 'Lulus Kompeten',
    nama_penandatangan: signerNama,
    jabatan_penandatangan: signerJab,
    include_instansi: Boolean(byId('genLatIncludeInstansi')?.checked),
    id_template: tplRaw !== '' && tplRaw !== undefined ? Number(tplRaw) : null,
    base_url: window.location.origin,
  };
  await withBusy(btn, 'Menerbitkan PDF...', async () => {
    try {
      const res = await api.post(`/api/pelatihan/${idPel}/generate-certificate`, payload);
      closeModal();
      await syncData({ silent: true });
      renderLatTable();
      toast.ok(res.message || 'Sertifikat pelatihan internal + QR berhasil diterbitkan.', 'Sertifikat Diterbitkan');
    } catch (e) {
      toast.err(e.message, 'Gagal Generate Sertifikat');
    }
  });
}

/** Daftarkan view pelatihan dan seluruh aksi CRUD, jadwal mingguan, ZIP, dan generate QR. */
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
    renderWaBroadcastPreview,
    copyKonfirmasiPicWa,
    openGeneratePelatihanCert,
    submitGeneratePelatihanCert,
  });
}
