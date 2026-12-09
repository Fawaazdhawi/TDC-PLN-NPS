/* ============================================================================
 * KATEGORI        : FRONTEND FITUR - PRATINJAU & KOMPRESI PDF CLIENT
 * FUNGSI          : Konversi gambar ke PDF A4, rasterisasi PDF > 4 MB memakai
 *                   pustaka lokal bersertifikat SRI, staging, pratinjau, dan unduh.
 * CARI            : [CARI: pratinjau pdf, kompresi pdf browser, unggah scan pdf, MAX_UPLOAD]
 * TITIK UBAH UTAMA: MAX_UPLOAD, prepareUpload, stagedFile, previewPdf, downloadItem, initPdf
 * ============================================================================ */

/**
 * Berkas PDF: pratinjau, unduh dengan nama baku {NID}_{Nama}_{Judul}.pdf, dan penyiapan berkas unggahan.
 * Optimasi ukuran adaptif per halaman dilakukan di SERVER (PyMuPDF) agar teks/vektor tetap tajam.
 * Browser hanya mengubah FOTO (JPG/PNG) menjadi PDF dan mengecilkan berkas > 4 MB (batas Vercel).
 */
import { api, apiUrl, filenameFromDisposition } from '../core/api.js';
import { state, canManage } from '../core/store.js';
import { registerActions } from '../core/actions.js';
import { openModal, closeModal } from '../ui/modal.js';
import { toast } from '../ui/toast.js';
import { esc, byId, kb } from '../utils/html.js';
import { buildFileName, formatNidDisplay } from '../utils/filename.js';
import { ICON } from '../ui/icons.js';

export const MAX_UPLOAD = 4 * 1024 * 1024;
let previewUrl = null;
let libsLoaded = null;

export function findItem(id, kind) {
  if (kind === 'pelatihan') return state.pelatihan.find((x) => x.id === id);
  if (kind === 'riwayat' && Array.isArray(state._riwayatCache)) {
    const hit = state._riwayatCache.find((x) => x.id === id);
    if (hit) return hit;
  }
  return state.sertifikasi.find((x) => x.id === id);
}

function loadScript(src, integrity) {
  return new Promise((resolve, reject) => {
    const s = document.createElement('script');
    s.src = apiUrl(src);
    if (integrity) {
      s.integrity = integrity;
      s.crossOrigin = 'anonymous';
    }
    s.onload = resolve;
    s.onerror = () => reject(new Error(`Gagal memuat ${src}`));
    document.head.appendChild(s);
  });
}
/** Muat pustaka pdf.js dan jsPDF lokal terverifikasi SRI secara malas (sekali per sesi). */
function ensureLibs() {
  if (!libsLoaded) {
    libsLoaded = Promise.all([
      loadScript('/assets/vendor/pdf.min.js', 'sha384-/1qUCSGwTur9vjf/z9lmu/eCUYbpOTgSjmpbMQZ1/CtX2v/WcAIKqRv+U1DUCG6e'),
      loadScript('/assets/vendor/jspdf.umd.min.js', 'sha384-JcnsjUPPylna1s1fvi1u12X5qjY5OL56iySh75FdtrwhO/SWXgMjoVqcKyIIWOLk'),
    ]).then(() => {
      if (window.pdfjsLib) window.pdfjsLib.GlobalWorkerOptions.workerSrc = apiUrl('/assets/vendor/pdf.worker.min.js');
    });
  }
  return libsLoaded;
}

function imageToJpeg(file, maxDim = 2000, quality = 0.8) {
  return new Promise((resolve, reject) => {
    const img = new Image();
    const url = URL.createObjectURL(file);
    img.onload = () => {
      URL.revokeObjectURL(url);
      let w = img.width; let h = img.height;
      if (Math.max(w, h) > maxDim) { const r = maxDim / Math.max(w, h); w = Math.round(w * r); h = Math.round(h * r); }
      const c = document.createElement('canvas'); c.width = w; c.height = h;
      const ctx = c.getContext('2d', { alpha: false }); ctx.fillStyle = '#fff'; ctx.fillRect(0, 0, w, h); ctx.drawImage(img, 0, 0, w, h);
      resolve({ dataUrl: c.toDataURL('image/jpeg', quality), width: w, height: h });
    };
    img.onerror = (e) => { URL.revokeObjectURL(url); reject(e); };
    img.src = url;
  });
}

/**
 * Menyiapkan berkas sebelum diunggah. Mengembalikan { file, info } atau melempar Error berisi pesan.
 * - PDF ≤ 4 MB: dikirim apa adanya (server yang mengoptimalkan).
 * - Foto JPG/PNG: dikonversi menjadi PDF A4.
 * - PDF > 4 MB: dirasterisasi ±150 DPI agar lolos batas unggah.
 */
export async function prepareUpload(file, targetName, onProgress = () => {}) {
  if (!file) throw new Error('Pilih berkas terlebih dahulu.');
  const isPdf = file.type === 'application/pdf' || /\.pdf$/i.test(file.name);
  const isImg = /^image\/(jpeg|png)$/.test(file.type);
  if (!isPdf && !isImg) throw new Error('Format berkas harus PDF, JPG, atau PNG.');
  if (isPdf && file.size <= MAX_UPLOAD) return { file: new File([file], targetName, { type: 'application/pdf' }), info: `${kb(file.size)} — dioptimalkan otomatis di server bila perlu` };
  onProgress('Menyiapkan berkas...');
  await ensureLibs();
  const { jsPDF } = window.jspdf;
  let out;
  if (isImg) {
    const img = await imageToJpeg(file);
    const land = img.width >= img.height;
    const pw = land ? 297 : 210; const ph = land ? 210 : 297;
    const r = Math.min(pw / img.width, ph / img.height);
    const w = img.width * r; const h = img.height * r;
    const doc = new jsPDF({ orientation: land ? 'landscape' : 'portrait', unit: 'mm', format: 'a4', compress: true });
    doc.addImage(img.dataUrl, 'JPEG', (pw - w) / 2, (ph - h) / 2, w, h, undefined, 'FAST');
    out = doc.output('blob');
  } else {
    const pdf = await window.pdfjsLib.getDocument({ data: await file.arrayBuffer() }).promise;
    let doc = null;
    const n = Math.min(pdf.numPages, 10);
    for (let i = 1; i <= n; i += 1) {
      onProgress(`Mengecilkan halaman ${i} dari ${n}...`);
      const page = await pdf.getPage(i);
      const vp = page.getViewport({ scale: 150 / 72 });
      const c = document.createElement('canvas'); c.width = Math.floor(vp.width); c.height = Math.floor(vp.height);
      const ctx = c.getContext('2d', { alpha: false }); ctx.fillStyle = '#fff'; ctx.fillRect(0, 0, c.width, c.height);
      await page.render({ canvasContext: ctx, viewport: vp }).promise;
      const wmm = (c.width * 25.4) / 150; const hmm = (c.height * 25.4) / 150;
      const o = wmm >= hmm ? 'landscape' : 'portrait';
      if (!doc) doc = new jsPDF({ orientation: o, unit: 'mm', format: [wmm, hmm], compress: true }); else doc.addPage([wmm, hmm], o);
      doc.addImage(c.toDataURL('image/jpeg', 0.78), 'JPEG', 0, 0, wmm, hmm, undefined, 'FAST');
      c.width = 1; c.height = 1;
    }
    out = doc.output('blob');
  }
  if (out.size > MAX_UPLOAD) throw new Error(`Berkas masih ${kb(out.size)} setelah dikecilkan (maks. 4 MB). Pindai ulang dengan resolusi lebih rendah.`);
  return { file: new File([out], targetName, { type: 'application/pdf' }), info: `${kb(file.size)} → ${kb(out.size)} (dikonversi di browser)` };
}

/** Input berkas di modal: tampilkan info & simpan berkas siap unggah di dataset. */
const staged = new Map();
export function stagedFile(inputId) { return staged.get(inputId) || null; }
export function clearStaged() { staged.clear(); }
async function stageFile(el) {
  const file = el.files && el.files[0];
  const info = byId(el.dataset.info);
  const btn = el.dataset.submit ? byId(el.dataset.submit) : null;
  staged.delete(el.id);
  if (!file) return;
  if (btn) btn.disabled = true;
  if (info) { info.hidden = false; info.className = 'file-info'; info.textContent = 'Memeriksa berkas...'; }
  try {
    const res = await prepareUpload(file, el.dataset.filename || file.name, (m) => { if (info) info.textContent = m; });
    staged.set(el.id, res.file);
    if (info) info.innerHTML = `<b>${esc(res.file.name)}</b> · ${esc(res.info)}`;
  } catch (e) {
    if (info) { info.className = 'file-info error'; info.textContent = e.message || 'Berkas tidak dapat diproses.'; }
    el.value = '';
  } finally {
    if (btn) btn.disabled = false;
  }
}

async function downloadItem(item, kind) {
  if (!item) return;
  if (!item.has_pdf || !item.file_pdf_path) { toast.info('Scan PDF untuk data ini belum diunggah.', 'Belum Ada Scan'); return; }
  try {
    const res = await api.get(`${item.file_pdf_path}?download=1`, { raw: true, timeout: 60000 });
    const blob = await res.blob();
    const name = filenameFromDisposition(res.headers.get('content-disposition'), item.file_name || buildFileName(item.nid, item.nama, item.judul));
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a'); a.href = url; a.download = name; document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 10000);
  } catch (e) { toast.err(e.message, 'Unduh PDF Gagal'); }
}

/** Buka modal pratinjau PDF atau prompt unggah scan bila berkas belum tersedia. */
async function previewPdf(el) {
  const kind = el.dataset.kind || 'sertifikasi';
  const item = findItem(el.dataset.id, kind);
  if (!item) return;
  if (previewUrl) { URL.revokeObjectURL(previewUrl); previewUrl = null; }
  const effectiveKind = item.is_history ? 'riwayat' : kind;
  const canEdit = canManage();
  const header = `<div class="preview-head"><div><span class="eyebrow">Pratinjau ${kind === 'pelatihan' ? 'Bukti Pelatihan' : item.is_history ? 'Arsip Sertifikat' : 'Sertifikat'}</span>
      <h3>${esc(item.judul)}</h3></div><div class="modal-actions-inline">
      ${canEdit ? `<button type="button" class="btn btn-outline" data-action="openEditScan" data-id="${esc(item.id)}" data-kind="${effectiveKind}">${item.has_pdf ? 'Ganti scan' : 'Unggah scan'}</button>` : ''}
      ${item.has_pdf ? `<button type="button" class="btn btn-primary" data-action="downloadPdf" data-id="${esc(item.id)}" data-kind="${effectiveKind}">Unduh PDF</button>` : ''}</div></div>
    <div class="detail-grid detail-3"><div><span>Pegawai</span><b>${esc(item.nama)}</b> (${esc(formatNidDisplay(item.nid, 'Tanpa NID'))})</div>
      <div><span>Lembaga / penyelenggara</span>${esc(item.provider || '-')}</div>
      <div><span>Nama berkas baku</span><code class="wrap">${esc(item.file_name)}</code></div></div>`;
  if (!item.has_pdf) {
    openModal(`${header}<div class="empty-state big">Scan PDF belum diunggah.${canEdit ? ` Klik <b>${item.has_pdf ? 'Ganti scan' : 'Unggah scan'}</b> untuk melampirkan berkas.` : ''}</div>`, { wide: true, label: 'Pratinjau PDF' });
    return;
  }
  openModal(`${header}<div class="pdf-frame-wrap"><div class="skeleton-line tall"></div></div>`, { wide: true, label: 'Pratinjau PDF', onClose: () => { if (previewUrl) { URL.revokeObjectURL(previewUrl); previewUrl = null; } } });
  try {
    const blob = await api.blob(item.file_pdf_path);
    previewUrl = URL.createObjectURL(new Blob([blob], { type: 'application/pdf' }));
    const wrap = document.querySelector('#modalBody .pdf-frame-wrap');
    if (wrap) wrap.innerHTML = `<iframe title="Pratinjau ${esc(item.file_name)}" src="${previewUrl}#toolbar=1&navpanes=0"></iframe>`;
  } catch (e) {
    const wrap = document.querySelector('#modalBody .pdf-frame-wrap');
    if (wrap) wrap.innerHTML = `<div class="empty-state big">${esc(e.message)}</div>`;
  }
}

function openEditScan(el) {
  const kind = el.dataset.kind || 'sertifikasi';
  const item = findItem(el.dataset.id, kind);
  if (!item || !canManage()) return;
  const effectiveKind = item.is_history ? 'riwayat' : kind;
  const name = buildFileName(item.nid, item.nama, item.judul);
  const labelJenis = effectiveKind === 'pelatihan'
    ? 'bukti pelatihan'
    : (effectiveKind === 'riwayat' ? `arsip sertifikat (${item.tahun || 'periode lama'})` : 'sertifikat');
  const noteHtml = effectiveKind === 'riwayat'
    ? 'Melampirkan atau memperbarui scan PDF untuk entri arsip periode lama tanpa mengubah sertifikat aktif.'
    : 'Untuk memperbaiki salah unggah pada periode yang sama. Untuk periode baru gunakan <b>Perpanjang</b> — scan lama otomatis diarsipkan.';
  openModal(`<h3>${item.has_pdf ? 'Ganti' : 'Unggah'} scan ${labelJenis}</h3>
    <p class="note">${noteHtml}</p>
    <div class="detail-grid detail-2"><div><span>Pegawai</span><b>${esc(item.nama)}</b> (${esc(formatNidDisplay(item.nid, 'Tanpa NID'))})</div><div><span>Disimpan sebagai</span><code class="wrap">${esc(name)}</code></div></div>
    <label class="upload-box full" for="fEditScan"><span class="upload-ico">${ICON.upload}</span><b>Pilih PDF / foto scan</b><small>PDF, JPG, PNG · maks. 4 MB · dioptimalkan otomatis di server (adaptif per halaman)</small>
      <input type="file" id="fEditScan" accept="application/pdf,image/jpeg,image/png" data-change="stageFile" data-info="fEditScanInfo" data-submit="btnSaveScan" data-filename="${esc(name)}" class="visually-hidden"></label>
    <div class="file-info" id="fEditScanInfo" hidden></div>
    <div class="modal-actions"><button type="button" class="btn btn-outline" data-action="closeModal">Batal</button>
      <button type="button" class="btn btn-primary" id="btnSaveScan" data-action="saveEditScan" data-id="${esc(item.id)}" data-kind="${effectiveKind}">Simpan berkas</button></div>`,
  { label: 'Unggah scan', onClose: clearStaged });
}

async function saveEditScan(el) {
  const kind = el.dataset.kind;
  const item = findItem(el.dataset.id, kind);
  if (!item) return;
  const file = stagedFile('fEditScan');
  if (!file) { toast.warn('Pilih berkas scan terlebih dahulu.'); return; }
  const { withBusy } = await import('../ui/modal.js');
  await withBusy(el, 'Mengunggah...', async () => {
    try {
      const fd = new FormData(); fd.append('file', file, file.name);
      const url = kind === 'pelatihan'
        ? `/api/pelatihan/${item.id_pelatihan}/upload-pdf`
        : (kind === 'riwayat' || item.is_history
          ? `/api/riwayat/${item.id_riwayat}/upload-pdf`
          : `/api/sertifikasi/${item.id_sertifikasi}/upload-pdf`);
      const res = await api.upload(url, fd);
      closeModal();
      toast.ok(res.message || 'Scan tersimpan.', 'Scan Tersimpan');
      const { syncData } = await import('../core/data.js');
      await syncData({ silent: true });
    } catch (e) { toast.err(e.message, 'Unggah Gagal'); }
  });
}

/** Daftarkan aksi pratinjau, unduh, staging, dan penggantian scan PDF. */
export function initPdf() {
  registerActions({
    previewPdf,
    downloadPdf: (el) => downloadItem(findItem(el.dataset.id, el.dataset.kind || 'sertifikasi'), el.dataset.kind),
    stageFile,
    openEditScan,
    saveEditScan,
  });
}
export { downloadItem };
