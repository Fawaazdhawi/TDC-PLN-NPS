/** Monitoring Sertifikasi: tabel (filter, sort, pagination), input baru + PDF, perpanjangan + PDF, riwayat, hapus, export. */
import { api, filenameFromDisposition } from '../core/api.js';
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
import { stagedFile, clearStaged } from './pdf.js';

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
  const unit = byId('sertUnitFilter')?.value || '';
  const st = byId('sertStatusFilter')?.value || '';
  const resCode = byId('sertResourceFilter')?.value || '';
  const lembaga = byId('sertJenisFilter')?.value || '';
  const year = byId('sertYearFilter')?.value || '';
  const judul = byId('sertJudulFilter')?.value || '';
  const sort = byId('sertSort')?.value || 'sisa';
  let rows = active();
  if (isViewer() && state.currentUser) rows = rows.filter((s) => s.nid === state.currentUser.nid);
  if (state.sertRange) rows = rows.filter((s) => s.sisa_hari >= state.sertRange.min && s.sisa_hari <= state.sertRange.max);
  if (q) rows = rows.filter((s) => `${s.nama} ${s.nid} ${s.judul} ${s.nomor_sertifikat} ${s.resource_code || ''} ${s.level_skp || ''} ${s.unit || ''}`.toLowerCase().includes(q));
  if (unit) rows = rows.filter((s) => s.unit === unit);
  if (st) rows = rows.filter((s) => s.status === st);
  if (resCode) rows = rows.filter((s) => s.resource_code === resCode);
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
  refreshSelect('sertUnitFilter', [...new Set([...all.map((s) => s.unit), ...state.pegawai.map((p) => p.unit)].filter(Boolean))].sort(), 'Semua unit kerja');
  refreshSelect('sertResourceFilter', [...new Set(all.map((s) => s.resource_code).filter(Boolean))].sort(), 'Semua resource code');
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
      <td>
        <div style="display:flex; align-items:center; gap:6px; flex-wrap:wrap; margin-bottom:2px;">
          <span><b>${esc(s.judul)}</b></span>
          ${s.resource_code ? `<span class="badge-rc" title="Resource Code: ${esc(s.resource_code)}">${esc(s.resource_code)}</span>` : ''}
          ${s.level_skp ? `<span class="badge-lvl" title="Jenjang SKP: ${esc(s.level_skp)}">${esc(s.level_skp)}</span>` : ''}
        </div>
        <small class="muted-block">${esc(s.kode_sertifikasi || '-')} · ${/^no\.?\s/i.test(s.nomor_sertifikat || '') ? '' : 'No. '}${esc(s.nomor_sertifikat || '-')}${s.peran_skp ? ` · ${esc(s.peran_skp)}` : ''}</small>
      </td>
      <td>${esc(s.provider)}</td><td class="nowrap">${fmtDate(s.tanggal_kegiatan)}</td><td class="nowrap">${fmtDate(s.tanggal_berlaku)}</td>
      <td>${sisaBar(s.sisa_hari)}</td><td class="num-col">${s.perpanjangan_ke || '-'}</td><td>${statusPill(s.status)}</td>
      <td class="nowrap row-actions">
        <button class="icon-btn renew" title="Perpanjang sertifikasi" aria-label="Perpanjang" data-action="openRenew" data-id="${esc(s.id)}" ${canEdit ? '' : 'hidden'}>${ICON.renew}</button>
        <button class="icon-btn" title="Riwayat periode lama" aria-label="Riwayat" data-action="openRiwayat" data-id="${esc(s.id)}">${ICON.history}</button>
        <button class="icon-btn" title="${s.has_pdf ? 'Ganti scan (salah unggah)' : 'Unggah scan'}" aria-label="Unggah / ganti scan" data-action="openEditScan" data-id="${esc(s.id)}" data-kind="sertifikasi" ${canEdit ? '' : 'hidden'}>${ICON.edit}</button>
        <button class="icon-btn pdf ${s.has_pdf ? '' : 'no-pdf'}" title="${s.has_pdf ? 'Pratinjau / unduh PDF' : 'Belum ada scan PDF'}" aria-label="Pratinjau PDF" data-action="previewPdf" data-id="${esc(s.id)}" data-kind="sertifikasi">${ICON.pdf}</button>
        ${!s.has_pdf ? `<button class="icon-btn" title="Cari arsip di Katalog FTP Synology (82.989 berkas)" aria-label="Cari di FTP" data-action="cariArsipFtp" data-id="${esc(s.id)}">🔍</button>` : ''}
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
    <p class="note">Pilih dari 1.137 katalog kompetensi resmi atau daftarkan jenis sertifikat baru. Data & scan PDF disimpan dalam satu transaksi.</p>
    <div class="form-grid two">
      <label class="field"><span>NID pegawai <b class="req">*</b></span><input id="fNid" list="nidList" value="${esc(presetNid)}" autocomplete="off" data-input="updateSertPreview" placeholder="Ketik NID atau nama"></label>
      <div class="field"><span>Nama pegawai</span><div class="readonly" id="fNamaPeg">—</div></div>
      <div class="field full">
        <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:4px;">
          <span>Kode sertifikasi (master) <b class="req">*</b></span>
          <button type="button" class="btn btn-xs btn-outline" style="font-size:11px; padding:2px 8px;" id="btnToggleCustomMaster" data-action="toggleCustomMasterSert">+ Input Jenis Baru (Belum Ada)</button>
        </div>
        <input id="fKodeSertSearch" placeholder="Cari dari katalog kompetensi (ketik nama, kode, atau penerbit)..." data-input="filterKodeSertOptions" autocomplete="off" style="margin-bottom:6px;">
        <select id="fKodeSert" data-change="handleKodeSertChange">
          <option value="">— Pilih kode dari katalog (${masters.length} tersedia) —</option>
          <option value="__CUSTOM__">➕ + Input Jenis Sertifikat Baru (Kustom)...</option>
          ${masters.slice(0, 150).map((m) => `<option value="${m.id}">${esc(m.kode)} — ${esc(m.nama)} (${m.masa_berlaku_tahun} th)</option>`).join('')}
        </select>
      </div>

      <div id="fCustomMasterBox" class="full" style="background:#f8fafc; border:1px dashed #94a3b8; border-radius:8px; padding:12px; margin-top:2px;" hidden>
        <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:8px;">
          <b style="font-size:13px; color:#0369a1;">➕ Pendaftaran Jenis Sertifikasi Baru ke Database Master</b>
          <button type="button" class="btn btn-xs btn-outline" data-action="cancelCustomMasterSert" style="font-size:11px;">Batal & Kembali ke Katalog</button>
        </div>
        <div class="form-grid two">
          <label class="field"><span>Kode Sertifikasi / Resource Code Baru <b class="req">*</b></span>
            <input id="fCustomKode" placeholder="mis. K3-SCAFFOLD-01 / B6P5" autocomplete="off" data-input="updateSertPreview">
          </label>
          <label class="field"><span>Masa Berlaku <b class="req">*</b></span>
            <select id="fCustomMasa" data-change="updateSertPreview">
              <option value="3">3 Tahun (Standar Teknis / K3)</option>
              <option value="5">5 Tahun (DJK ESDM / Manajerial)</option>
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
        <small class="muted" style="display:block; margin-top:6px; font-size:11px;">ℹ️ Jenis sertifikat baru ini akan otomatis tersimpan permanen di Database Master dan dapat langsung digunakan untuk seluruh pegawai.</small>
      </div>

      <label class="field"><span>Nomor sertifikat <b class="req">*</b></span><input id="fNoSert" placeholder="Sesuai yang tertera di dokumen"></label>
      <label class="field"><span>Tanggal terbit <b class="req">*</b></span><input type="date" id="fTgl" max="${toIsoDate(todayWib())}" data-change="updateSertPreview"></label>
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
      <div class="field full"><span>Berlaku sampai (otomatis)</span><div class="readonly" id="fBerlaku">—</div></div>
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

function filterKodeSertOptions() {
  const q = (byId('fKodeSertSearch')?.value || '').trim().toLowerCase();
  const sel = byId('fKodeSert');
  if (!sel) return;
  const prev = sel.value;
  const filtered = state.masterSertifikasi.filter((m) => !q || `${m.kode} ${m.nama} ${m.penerbit}`.toLowerCase().includes(q));
  const displayed = filtered.slice(0, 100);
  sel.innerHTML = `<option value="">— Pilih kode (${filtered.length} hasil) —</option>
    <option value="__CUSTOM__">➕ + Input Jenis Sertifikat Baru (Kustom)...</option>
    ${displayed.map((m) => `<option value="${m.id}">${esc(m.kode)} — ${esc(m.nama)} (${m.masa_berlaku_tahun} th)</option>`).join('')}`;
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
    masaTahun = parseInt(byId('fCustomMasa')?.value || '3', 10);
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

  const judul = (byId('fJudul')?.value || '').trim() || defaultJudul;
  if (byId('fNamaPeg')) byId('fNamaPeg').textContent = p ? `${p.nama} · ${p.unit || '-'}` : (nid ? 'NID belum terdaftar' : '—');
  const tgl = parseDateOnly(byId('fTgl')?.value);
  if (byId('fBerlaku')) byId('fBerlaku').textContent = tgl && masaTahun ? `${fmtDate(addYears(tgl, masaTahun))} (${masaTahun} tahun)` : '—';
  const name = p && judul ? buildFileName(p.nid, p.nama, judul) : '';
  if (byId('fNamePreview')) byId('fNamePreview').textContent = name || '—';
  const f = byId('fPdfFile'); if (f && name) f.dataset.filename = name;
}

async function saveSertifikasi(btn) {
  const nid = byId('fNid').value.trim().toUpperCase();
  const p = state.pegawai.find((x) => x.nid.toUpperCase() === nid);
  let idJenis = byId('fKodeSert').value;
  const isCustom = idJenis === '__CUSTOM__' || (byId('fCustomMasterBox') && !byId('fCustomMasterBox').hasAttribute('hidden'));
  const nomor = byId('fNoSert').value.trim();
  const tgl = byId('fTgl').value;

  if (!p) return toast.warn('NID tidak ditemukan di data pegawai. Tambahkan pegawainya terlebih dahulu.', 'Data Belum Lengkap');
  if (!isCustom && !idJenis) return toast.warn('Pilih kode sertifikasi dari master atau input jenis baru.', 'Data Belum Lengkap');
  if (!nomor) return toast.warn('Nomor sertifikat wajib diisi sesuai dokumen.', 'Data Belum Lengkap');
  if (!tgl) return toast.warn('Tanggal terbit wajib diisi.', 'Data Belum Lengkap');

  await withBusy(btn, 'Menyimpan...', async () => {
    try {
      if (isCustom) {
        const customKode = (byId('fCustomKode')?.value || '').trim().toUpperCase();
        const customNama = (byId('fCustomNama')?.value || '').trim();
        const customMasa = parseInt(byId('fCustomMasa')?.value || '3', 10);
        const customLembaga = (byId('fCustomLembaga')?.value || '').trim();
        const customKategori = (byId('fCustomKategori')?.value || '').trim();

        if (!customKode) throw new Error('Kode Sertifikasi Baru wajib diisi (misal: K3-01 / B6P5).');
        if (!customNama) throw new Error('Nama / Judul Jenis Sertifikasi Baru wajib diisi.');
        if (![3, 5].includes(customMasa)) throw new Error('Masa berlaku harus 3 atau 5 tahun.');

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

      const fd = new FormData();
      fd.append('id_pegawai', p.id_pegawai);
      fd.append('id_jenis_sertifikasi', idJenis);
      fd.append('nomor_sertifikat', nomor);
      fd.append('tahun_sertifikasi', String(parseDateOnly(tgl).getFullYear()));
      fd.append('tgl_terbit', tgl);
      fd.append('judul_sertifikasi', byId('fJudul').value.trim());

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
  openModal(`<h3>Perpanjang sertifikasi</h3>
    <div class="callout"><b>${esc(s.judul)}</b> milik <b>${esc(s.nama)}</b> (${esc(s.nid)}) — periode saat ini ${fmtDate(s.tanggal_kegiatan)} s/d ${fmtDate(s.tanggal_berlaku)}.
      Data & scan periode lama otomatis diarsipkan ke Riwayat dan tidak akan tertimpa.</div>
    <div class="form-grid two">
      ${!s.has_pdf ? `
      <div class="callout warn full"><b>Prasyarat Perpanjangan (TDC):</b> Sertifikat periode lama belum memiliki scan PDF di sistem. Lampirkan scan sertifikat periode lama di bawah ini agar dapat diarsipkan ke Riwayat Sertifikasi.</div>
      <label class="upload-box full" for="fRenOldFile"><span class="upload-ico">${ICON.upload}</span><b>Scan sertifikat periode lama (Wajib karena belum ada di sistem) <b class="req">*</b></b><small>Diarsipkan ke Riwayat Sertifikasi</small>
        <input type="file" id="fRenOldFile" class="visually-hidden" accept="application/pdf,image/jpeg,image/png" data-change="stageFile" data-info="fRenOldInfo" data-submit="btnSaveRenew" data-filename="${esc(name)}"></label>
      <div class="file-info full" id="fRenOldInfo" hidden></div>` : `<div class="note full">✅ Scan sertifikat periode lama sudah tersimpan di sistem dan otomatis dipindahkan ke Riwayat.</div>`}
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

// ------------------------------------------------------------------ pencarian katalog FTP Synology (82.989 berkas)
async function cariArsipFtp(el) {
  const s = state.sertifikasi.find((x) => x.id === el.dataset.id);
  if (!s) return;
  openModal(`<h3>Pencarian Arsip di Katalog FTP Synology</h3>
    <p class="note">Mencari berkas fisik sertifikat <b>${esc(s.judul)}</b> milik <b>${esc(s.nama)}</b> (${esc(s.nid)}) di indeks 82.989 berkas NAS/FTP...</p>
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
      toast.ok(`${ids.length} sertifikat dikemas dalam satu berkas ZIP beserta manifest Excel.`, 'Unduh ZIP Selesai');
    } catch (e) { toast.err(e.message, 'Gagal Mengunduh ZIP'); }
  });
}

function exportExcel() {
  if (!window.XLSX) return toast.err('Pustaka Excel belum termuat. Periksa koneksi lalu coba lagi.');
  const rows = state.selected.size ? filteredSertifikasi().filter((s) => state.selected.has(s.id)) : filteredSertifikasi();
  if (!rows.length) return toast.info('Tidak ada data untuk diekspor dengan filter saat ini.');
  const detail = rows.map((s) => ({
    NID: s.nid, 'Nama Pegawai': s.nama, 'Unit Kerja': s.unit, 'Judul Sertifikasi': s.judul, 'Kode Sertifikasi': s.kode_sertifikasi,
    'Resource Code': s.resource_code || '', 'Level SKP': s.level_skp || '', 'Peran SKP': s.peran_skp || '',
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
