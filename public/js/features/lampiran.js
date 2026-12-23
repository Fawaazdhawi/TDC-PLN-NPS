/* ============================================================================
 * KATEGORI        : FRONTEND FITUR - ARSIP LAMPIRAN KEGIATAN (SUBFOLDER FTP)
 * FUNGSI          : Pencarian, filter folder kegiatan/kategori/tahun, pratinjau
 *                   PDF canvas, unduh nama file asli FTP, unggah & soft-delete,
 *                   serta lookup kontekstual lampiran per subfolder_ftp.
 * CARI            : [CARI: lampiran kegiatan, subfolder_ftp, previewLampiranPdf, openLampiranBySubfolder]
 * TITIK UBAH UTAMA: loadLampiranList, openLampiranBySubfolder, openUploadLampiran, initLampiran
 * ============================================================================ */

import { api, filenameFromDisposition } from '../core/api.js';
import { canManage } from '../core/store.js';
import { registerActions } from '../core/actions.js';
import { registerView, activateView } from '../core/session.js';
import { openModal, closeModal, isModalOpen, hasModalHistory, confirmDialog, withBusy } from '../ui/modal.js';
import { toast } from '../ui/toast.js';
import { emptyRow } from '../ui/table.js';
import { ICON } from '../ui/icons.js';
import { esc, byId } from '../utils/html.js';
import { openPdfCanvasModal } from './pdf.js';

const lampiranState = {
  items: [],
  kpi: { total_lampiran: 0, total_subfolder: 0, total_kategori: 0 },
  filterOptions: { subfolder_ftp: [], kategori_lampiran: [], tahun: [] },
  page: 1,
  limit: 50,
  total: 0,
  pages: 1,
};

const subfolderCountCache = new Map();
let listReqSeq = 0;

export function clearLampiranCountCache() {
  subfolderCountCache.clear();
}

/** Ambil hitungan lampiran per subfolder_ftp secara batch (1 request, zero N+1). */
export async function fetchSubfolderLampiranCounts(subfolders) {
  const unique = [...new Set((subfolders || []).map((s) => String(s || '').trim()).filter(Boolean))];
  if (!unique.length) return {};

  const missing = unique.filter((s) => !subfolderCountCache.has(s.toLowerCase()));
  if (missing.length) {
    try {
      const qs = new URLSearchParams({ subfolders: missing.slice(0, 200).join(',') });
      const res = await api.get(`/api/lampiran/by-subfolder?${qs.toString()}`);
      const counts = res?.counts || {};
      missing.forEach((s) => {
        subfolderCountCache.set(s.toLowerCase(), Number(counts[s] || 0));
      });
    } catch {
      return {};
    }
  }

  const out = {};
  unique.forEach((s) => {
    out[s] = subfolderCountCache.get(s.toLowerCase()) || 0;
  });
  return out;
}

function renderLampiranKpi() {
  const el = byId('lampiranKpiGrid');
  if (!el) return;
  const k = lampiranState.kpi || {};
  el.innerHTML = [
    ['', 'Total Lampiran PDF', Number(k.total_lampiran || 0)],
    ['aktif', '<span class="dot-indicator aktif"></span> Folder Kegiatan Unik', Number(k.total_subfolder || 0)],
    ['', 'Kategori Lampiran', Number(k.total_kategori || 0)],
  ].map(([cls, label, num]) => `<div class="kpi ${cls}"><div class="label">${label}</div><div class="num">${num}</div></div>`).join('');
}

function updateLampiranDropdowns() {
  const opt = lampiranState.filterOptions || {};
  const subSel = byId('lampSubfolderFilter');
  if (subSel && Array.isArray(opt.subfolder_ftp)) {
    const prev = subSel.value;
    subSel.innerHTML = `<option value="">Semua Folder Kegiatan (subfolder_ftp)</option>${opt.subfolder_ftp.map((v) => `<option value="${esc(v)}">${esc(v)}</option>`).join('')}`;
    if (opt.subfolder_ftp.includes(prev)) subSel.value = prev;
  }
  const katSel = byId('lampKategoriFilter');
  if (katSel && Array.isArray(opt.kategori_lampiran)) {
    const prevK = katSel.value;
    katSel.innerHTML = `<option value="">Semua Kategori</option>${opt.kategori_lampiran.map((v) => `<option value="${esc(v)}">${esc(v)}</option>`).join('')}`;
    if (opt.kategori_lampiran.includes(prevK)) katSel.value = prevK;
  }
  const yrSel = byId('lampYearFilter');
  if (yrSel && Array.isArray(opt.tahun)) {
    const prevY = yrSel.value;
    const yrs = opt.tahun.map((y) => String(y));
    yrSel.innerHTML = `<option value="">Semua Tahun</option>${yrs.map((y) => `<option value="${esc(y)}">${esc(y)}</option>`).join('')}`;
    if (yrs.includes(prevY)) yrSel.value = prevY;
  }
}

function renderLampiranTable() {
  const tbl = byId('lampiranTable');
  if (!tbl) return;
  const items = lampiranState.items || [];
  if (!items.length) {
    tbl.innerHTML = `<tbody>${emptyRow(7, 'Belum ada arsip lampiran kegiatan yang cocok.')}</tbody>`;
    return;
  }
  const startNum = (lampiranState.page - 1) * lampiranState.limit;
  const canEdit = canManage();
  tbl.innerHTML = `<thead><tr>
      <th style="width:44px;">No</th>
      <th>Nama File Asli (FTP)</th>
      <th>Folder Kegiatan (subfolder_ftp)</th>
      <th>Kategori</th>
      <th>Tahun</th>
      <th>Hal.</th>
      <th style="text-align:center;width:130px;">Aksi</th>
    </tr></thead><tbody>${items.map((it, idx) => `<tr>
      <td>${startNum + idx + 1}</td>
      <td>
        <div style="font-weight:600;color:var(--text-main);">${esc(it.nama_file_asli)}</div>
        ${it.keterangan ? `<small class="muted-block">${esc(it.keterangan)}</small>` : ''}
        ${it.path_ftp_asli ? `<small class="muted-block"><code>${esc(it.path_ftp_asli)}</code></small>` : ''}
      </td>
      <td><span class="badge-rc">${esc(it.subfolder_ftp)}</span></td>
      <td>${it.kategori_lampiran ? `<span class="badge-subtle">${esc(it.kategori_lampiran)}</span>` : '-'}</td>
      <td class="nowrap">${it.tahun || '-'}</td>
      <td class="nowrap">${it.jumlah_halaman ? `${it.jumlah_halaman} hal` : '-'}</td>
      <td class="nowrap row-actions" style="text-align:center;">
        <button type="button" class="icon-btn pdf ${it.has_pdf ? '' : 'no-pdf'}" title="Pratinjau PDF" aria-label="Pratinjau PDF" data-action="previewLampiranPdf" data-id="${esc(it.id_lampiran)}">${ICON.pdf}</button>
        <button type="button" class="icon-btn" title="Unduh PDF" aria-label="Unduh PDF" data-action="downloadLampiranPdf" data-id="${esc(it.id_lampiran)}">${ICON.download}</button>
        <button type="button" class="icon-btn danger manage-only" title="Hapus Lampiran" aria-label="Hapus Lampiran" data-action="deleteLampiran" data-id="${esc(it.id_lampiran)}" data-nama="${esc(it.nama_file_asli)}" ${canEdit ? '' : 'hidden'}>${ICON.trash}</button>
      </td>
    </tr>`).join('')}</tbody>`;
}

function renderLampiranPager() {
  const el = byId('lampiranPager');
  if (!el) return;
  const { page, pages, total } = lampiranState;
  if (!total || pages <= 1) {
    el.innerHTML = '';
    return;
  }
  el.innerHTML = `<div class="pager" style="display:flex;align-items:center;justify-content:space-between;padding:12px 16px;">
    <div class="pager-info muted">Halaman <b>${page}</b> dari <b>${pages}</b> (Total ${total} berkas)</div>
    <div class="pager-btns" style="display:flex;gap:6px;">
      <button type="button" class="btn btn-outline btn-sm" data-action="gotoLampiranPage" data-page="${page - 1}" ${page <= 1 ? 'disabled' : ''}>← Sebelumnya</button>
      <button type="button" class="btn btn-outline btn-sm" data-action="gotoLampiranPage" data-page="${page + 1}" ${page >= pages ? 'disabled' : ''}>Berikutnya →</button>
    </div>
  </div>`;
}

export async function loadLampiranList() {
  const reqId = ++listReqSeq;
  const q = (byId('lampSearch')?.value || '').trim();
  const sub = byId('lampSubfolderFilter')?.value || '';
  const kat = byId('lampKategoriFilter')?.value || '';
  const yr = byId('lampYearFilter')?.value || '';

  const params = new URLSearchParams({
    page: String(lampiranState.page || 1),
    limit: String(lampiranState.limit || 50),
  });
  if (q) params.set('q', q);
  if (sub) params.set('subfolder_ftp', sub);
  if (kat) params.set('kategori_lampiran', kat);
  if (yr) params.set('tahun', yr);

  try {
    const res = await api.get(`/api/lampiran?${params.toString()}`);
    if (reqId !== listReqSeq) return;
    lampiranState.items = res.items || res.data || [];
    lampiranState.total = Number(res.total || 0);
    lampiranState.pages = Number(res.pages || 1);
    lampiranState.page = Number(res.page || 1);
    lampiranState.kpi = res.kpi || lampiranState.kpi;
    lampiranState.filterOptions = res.filter_options || lampiranState.filterOptions;
    renderLampiranKpi();
    updateLampiranDropdowns();
    renderLampiranTable();
    renderLampiranPager();
  } catch (e) {
    if (reqId === listReqSeq) toast.err(e?.message || 'Gagal memuat arsip lampiran.');
  }
}

function filterLampiran() {
  lampiranState.page = 1;
  loadLampiranList();
}

function resetLampiranFilter() {
  const q = byId('lampSearch'); if (q) q.value = '';
  const sub = byId('lampSubfolderFilter'); if (sub) sub.value = '';
  const kat = byId('lampKategoriFilter'); if (kat) kat.value = '';
  const yr = byId('lampYearFilter'); if (yr) yr.value = '';
  lampiranState.page = 1;
  loadLampiranList();
}

function gotoLampiranPage(el) {
  const p = Number(el?.dataset?.page || 1);
  if (p < 1 || p > lampiranState.pages) return;
  lampiranState.page = p;
  loadLampiranList();
}

function openUploadLampiran(el) {
  if (!canManage()) return;
  const presetSub = el?.dataset?.subfolder || (byId('lampSubfolderFilter')?.value || '');
  openModal(`<h3>Unggah Lampiran Kegiatan</h3>
    <p class="note">Arsipkan dokumen pendukung kegiatan (absensi, berita acara, rundown, materi, dsb.) dalam format PDF (maks. 4 MB) berdasarkan <code>subfolder_ftp</code>.</p>
    <div class="form-grid two">
      <label class="field"><span>Folder Kegiatan (<code>subfolder_ftp</code>) <b class="req">*</b></span>
        <input id="fLampSubfolder" value="${esc(presetSub)}" placeholder="mis. 2024/K3_UMUM_BATCH_1" required autocomplete="off">
      </label>
      <label class="field"><span>Kategori Lampiran</span>
        <input id="fLampKategori" placeholder="mis. Daftar Hadir / Berita Acara / Materi" autocomplete="off">
      </label>
      <label class="field"><span>Tahun Kegiatan</span>
        <input type="number" id="fLampTahun" min="1980" max="2100" placeholder="mis. 2024">
      </label>
      <label class="field"><span>Path FTP Asal (opsional)</span>
        <input id="fLampPathFtp" placeholder="mis. /volume1/TDC/2024/LAMPIRAN/..." autocomplete="off">
      </label>
      <label class="field full"><span>Keterangan</span>
        <input id="fLampKet" placeholder="Catatan singkat dokumen lampiran">
      </label>
      <label class="field full"><span>Berkas PDF Lampiran <b class="req">*</b></span>
        <input type="file" id="fLampFile" accept="application/pdf,.pdf" required>
      </label>
    </div>
    <div class="modal-actions">
      <button type="button" class="btn btn-outline" data-action="closeModal">Batal</button>
      <button type="button" class="btn btn-primary" id="btnSubmitLampiran" data-action="submitUploadLampiran">Unggah &amp; Simpan</button>
    </div>`, { label: 'Unggah Lampiran Kegiatan' });
}

async function submitUploadLampiran(btn) {
  if (!canManage()) return;
  const sub = (byId('fLampSubfolder')?.value || '').trim();
  const kat = (byId('fLampKategori')?.value || '').trim();
  const yr = (byId('fLampTahun')?.value || '').trim();
  const pathFtp = (byId('fLampPathFtp')?.value || '').trim();
  const ket = (byId('fLampKet')?.value || '').trim();
  const fileEl = byId('fLampFile');
  const file = fileEl?.files?.[0];

  if (!sub) return toast.warn('Folder Kegiatan (subfolder_ftp) wajib diisi.', 'Data Belum Lengkap');
  if (!file) return toast.warn('Pilih berkas PDF lampiran terlebih dahulu.', 'Data Belum Lengkap');

  await withBusy(btn, 'Mengunggah...', async () => {
    try {
      const fd = new FormData();
      fd.append('file', file, file.name);
      fd.append('subfolder_ftp', sub);
      if (kat) fd.append('kategori_lampiran', kat);
      if (yr) fd.append('tahun', yr);
      if (pathFtp) fd.append('path_ftp_asli', pathFtp);
      if (ket) fd.append('keterangan', ket);
      await api.upload('/api/lampiran/upload', fd);
      clearLampiranCountCache();
      closeModal();
      toast.ok(`Lampiran "${file.name}" berhasil disimpan.`);
      await loadLampiranList();
    } catch (e) {
      toast.err(e?.message || 'Gagal mengunggah lampiran.');
    }
  });
}

async function previewLampiranPdf(el) {
  const id = el?.dataset?.id;
  if (!id) return;
  const shouldPush = isModalOpen();
  const item = lampiranState.items.find((x) => String(x.id_lampiran) === String(id)) || {
    id_lampiran: id,
    nama_file_asli: el?.dataset?.nama || `lampiran_${id}.pdf`,
    subfolder_ftp: el?.dataset?.subfolder || '-',
    kategori_lampiran: el?.dataset?.kategori || '-',
  };
  const header = `<div class="preview-head"><div><span class="eyebrow">Pratinjau Lampiran Kegiatan</span>
      <h3>${esc(item.nama_file_asli)}</h3></div><div class="modal-actions-inline">
      <button type="button" class="btn btn-outline" data-action="modalBack">← Kembali</button>
      <button type="button" class="btn btn-primary" data-action="downloadLampiranPdf" data-id="${esc(item.id_lampiran)}">Unduh PDF</button></div></div>
    <div class="detail-grid detail-3">
      <div><span>Folder Kegiatan</span><code class="wrap">${esc(item.subfolder_ftp || '-')}</code></div>
      <div><span>Kategori</span>${esc(item.kategori_lampiran || '-')}</div>
      <div><span>Tahun / Halaman</span>${esc(item.tahun || '-')} · ${item.jumlah_halaman ? `${item.jumlah_halaman} hal` : '-'}</div>
    </div>`;
  await openPdfCanvasModal({
    url: `/api/lampiran/${encodeURIComponent(id)}/pdf`,
    fileName: item.nama_file_asli,
    headerHtml: header,
    label: 'Pratinjau Lampiran Kegiatan',
    push: shouldPush,
  });
}

async function downloadLampiranPdf(el) {
  const id = el?.dataset?.id;
  if (!id) return;
  const item = lampiranState.items.find((x) => String(x.id_lampiran) === String(id));
  try {
    const res = await api.get(`/api/lampiran/${encodeURIComponent(id)}/pdf?download=1`, { raw: true, timeout: 60000 });
    const blob = await res.blob();
    const fname = filenameFromDisposition(res.headers.get('content-disposition'), item?.nama_file_asli || `lampiran_${id}.pdf`);
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = fname;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 10000);
  } catch (e) {
    toast.err(e?.message || 'Gagal mengunduh berkas lampiran.');
  }
}

async function deleteLampiran(el) {
  if (!canManage()) return;
  const id = el?.dataset?.id;
  const nama = el?.dataset?.nama || 'lampiran ini';
  if (!id) return;
  const ok = await confirmDialog(`Arsip lampiran "${nama}" akan dihapus dari tampilan aktif (soft-delete kepatuhan). Lanjutkan?`, {
    title: 'Hapus Lampiran Kegiatan',
    danger: true,
  });
  if (!ok) return;
  try {
    await api.del(`/api/lampiran/${encodeURIComponent(id)}`);
    clearLampiranCountCache();
    toast.ok('Lampiran kegiatan berhasil dihapus.');
    await loadLampiranList();
  } catch (e) {
    toast.err(e?.message || 'Gagal menghapus lampiran.');
  }
}

async function openLampiranBySubfolder(el) {
  const sub = (el?.dataset?.subfolder || '').trim();
  if (!sub) return;
  const shouldPush = isModalOpen();
  openModal(`<div class="preview-head"><div><h3>Lampiran Kegiatan Terkait</h3></div>${shouldPush ? '<div class="modal-actions-inline"><button type="button" class="btn btn-outline" data-action="modalBack">← Kembali</button></div>' : ''}</div>
    <div class="detail-grid detail-2">
      <div><span>Folder Kegiatan (<code>subfolder_ftp</code>)</span><code class="wrap">${esc(sub)}</code></div>
      <div><span>Aksi Cepat</span><button type="button" class="btn btn-outline btn-sm" data-action="gotoLampiranSubfolder" data-subfolder="${esc(sub)}">Buka di Menu Lampiran Kegiatan →</button></div>
    </div>
    <div class="skeleton-line tall" style="margin-top:12px;"></div>`, { wide: true, label: 'Lampiran Kegiatan Terkait', push: shouldPush });

  try {
    const res = await api.get(`/api/lampiran/by-subfolder?subfolder_ftp=${encodeURIComponent(sub)}`);
    const rows = res?.data || [];
    const body = byId('modalBody');
    if (!body) return;
    const rowsHtml = rows.length
      ? rows.map((it, i) => `<tr>
          <td>${i + 1}</td>
          <td><b>${esc(it.nama_file_asli)}</b>${it.keterangan ? `<small class="muted-block">${esc(it.keterangan)}</small>` : ''}</td>
          <td>${esc(it.kategori_lampiran || '-')}</td>
          <td class="nowrap">${it.tahun || '-'}</td>
          <td class="nowrap">${it.jumlah_halaman ? `${it.jumlah_halaman} hal` : '-'}</td>
          <td class="nowrap row-actions">
            <button type="button" class="icon-btn pdf" title="Pratinjau PDF" data-action="previewLampiranPdf" data-id="${esc(it.id_lampiran)}" data-nama="${esc(it.nama_file_asli)}" data-subfolder="${esc(it.subfolder_ftp)}" data-kategori="${esc(it.kategori_lampiran || '')}">${ICON.pdf}</button>
            <button type="button" class="icon-btn" title="Unduh PDF" data-action="downloadLampiranPdf" data-id="${esc(it.id_lampiran)}">${ICON.download}</button>
          </td>
        </tr>`).join('')
      : emptyRow(6, 'Tidak ada lampiran kegiatan pada folder ini.');

    const backBtn = hasModalHistory()
      ? '<div class="modal-actions-inline"><button type="button" class="btn btn-outline" data-action="modalBack">← Kembali</button></div>'
      : '';
    openModal(`<div class="preview-head"><div><h3>Lampiran Kegiatan Terkait (${rows.length})</h3></div>${backBtn}</div>
      <div class="detail-grid detail-2" style="margin-bottom:12px;">
        <div><span>Folder Kegiatan (<code>subfolder_ftp</code>)</span><code class="wrap">${esc(sub)}</code></div>
        <div><span>Navigasi</span><button type="button" class="btn btn-outline btn-sm" data-action="gotoLampiranSubfolder" data-subfolder="${esc(sub)}">Buka di Menu Lampiran Kegiatan →</button></div>
      </div>
      <div class="table-scroll-container-sm">
        <table class="mini-table">
          <thead><tr><th>No</th><th>Nama File Asli</th><th>Kategori</th><th>Tahun</th><th>Hal.</th><th>Aksi</th></tr></thead>
          <tbody>${rowsHtml}</tbody>
        </table>
      </div>`, { wide: true, label: 'Lampiran Kegiatan Terkait', preserveStack: true });
  } catch (e) {
    toast.err(e?.message || 'Gagal memuat daftar lampiran.');
    closeModal();
  }
}

async function gotoLampiranSubfolder(el) {
  const sub = (el?.dataset?.subfolder || '').trim();
  closeModal();
  const sel = byId('lampSubfolderFilter');
  if (sel && sub) {
    if (![...sel.options].some((o) => o.value === sub)) {
      const opt = document.createElement('option');
      opt.value = sub;
      opt.textContent = sub;
      sel.appendChild(opt);
    }
    sel.value = sub;
  }
  const q = byId('lampSearch');
  if (q && !sel) q.value = sub;
  lampiranState.page = 1;
  activateView('lampiranKegiatan');
}

export function initLampiran() {
  registerView('lampiranKegiatan', loadLampiranList);
  registerActions({
    filterLampiran,
    resetLampiranFilter,
    gotoLampiranPage,
    openUploadLampiran,
    submitUploadLampiran,
    previewLampiranPdf,
    downloadLampiranPdf,
    deleteLampiran,
    openLampiranBySubfolder,
    gotoLampiranSubfolder,
  });
}
