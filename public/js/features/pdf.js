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
import { openModal, closeModal, isModalOpen } from '../ui/modal.js';
import { toast } from '../ui/toast.js';
import { esc, byId, kb } from '../utils/html.js';
import { buildFileName, formatNidDisplay } from '../utils/filename.js';
import { ICON } from '../ui/icons.js';

export const MAX_UPLOAD = 4 * 1024 * 1024;
const ZOOM_MIN = 0.5;
const ZOOM_MAX = 2.5;
const ZOOM_STEP = 0.25;
let libsLoaded = null;
let activeViewer = null;
let previewSeq = 0;

export function findItem(id, kind) {
  if (kind === 'pelatihan') return state.pelatihan.find((x) => x.id === id);
  if (kind === 'riwayat') {
    if (Array.isArray(state._riwayatCache)) {
      const hit = state._riwayatCache.find((x) => x.id === id);
      if (hit) return hit;
    }
    if (Array.isArray(state._ellipseCache)) {
      const hit = state._ellipseCache.find((x) => x.id === id);
      if (hit) return hit;
    }
    return undefined;
  }
  const hit = state.sertifikasi.find((x) => x.id === id);
  if (hit) return hit;
  if (Array.isArray(state._ellipseCache)) {
    return state._ellipseCache.find((x) => x.id === id);
  }
  return undefined;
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
    }).catch((err) => {
      libsLoaded = null;
      throw err;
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
  if (!item) {
    toast.err('Data dokumen tidak ditemukan untuk pratinjau PDF.', 'Pratinjau PDF');
    return;
  }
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

function cleanupActiveViewer() {
  previewSeq += 1;
  if (!activeViewer) return;
  const v = activeViewer;
  activeViewer = null;
  if (v.renderTask) {
    try { v.renderTask.cancel(); } catch { /* abaikan */ }
    v.renderTask = null;
  }
  if (typeof v.unbindScroll === 'function') {
    try { v.unbindScroll(); } catch { /* abaikan */ }
    v.unbindScroll = null;
  }
  if (v.pdfDoc) {
    try { v.pdfDoc.destroy(); } catch { /* abaikan */ }
    v.pdfDoc = null;
  }
}

function updateViewerToolbar(viewer) {
  const zoomEl = document.getElementById('pdfViewerZoomVal');
  if (zoomEl) zoomEl.textContent = `${Math.round(viewer.zoom * 100)}%`;
  const btnOut = document.querySelector('#modalBody [data-action="pdfZoomOut"]');
  if (btnOut) btnOut.disabled = viewer.zoom <= ZOOM_MIN + 0.001;
  const btnIn = document.querySelector('#modalBody [data-action="pdfZoomIn"]');
  if (btnIn) btnIn.disabled = viewer.zoom >= ZOOM_MAX - 0.001;
  const pageEl = document.getElementById('pdfViewerPageInfo');
  if (pageEl) pageEl.textContent = `Hal. ${viewer.currentPage || 1} / ${viewer.numPages}`;
}

function bindViewerScroll(viewer, pagesEl) {
  if (!pagesEl) return;
  const onScroll = () => {
    if (viewer !== activeViewer) return;
    const wraps = pagesEl.querySelectorAll('.pdf-viewer-page-wrap');
    if (!wraps.length) return;
    const containerTop = pagesEl.getBoundingClientRect().top;
    let bestPage = 1;
    let bestDist = Infinity;
    wraps.forEach((w) => {
      const rect = w.getBoundingClientRect();
      const dist = Math.abs(rect.top - containerTop - 16);
      if (dist < bestDist) {
        bestDist = dist;
        bestPage = Number(w.dataset.page || 1);
      }
    });
    if (bestPage !== viewer.currentPage) {
      viewer.currentPage = bestPage;
      const pageEl = document.getElementById('pdfViewerPageInfo');
      if (pageEl) pageEl.textContent = `Hal. ${viewer.currentPage} / ${viewer.numPages}`;
    }
  };
  pagesEl.addEventListener('scroll', onScroll, { passive: true });
  viewer.unbindScroll = () => pagesEl.removeEventListener('scroll', onScroll);
}

async function renderViewerPages(viewer) {
  if (!viewer || viewer !== activeViewer) return;
  if (viewer.renderTask) {
    try { viewer.renderTask.cancel(); } catch { /* abaikan */ }
    viewer.renderTask = null;
  }
  const seq = ++viewer.renderSeq;
  const pagesEl = document.getElementById('pdfViewerPages');
  if (!pagesEl || viewer !== activeViewer) return;

  updateViewerToolbar(viewer);
  const prevScrollRatio = pagesEl.scrollHeight > 0 ? pagesEl.scrollTop / pagesEl.scrollHeight : 0;
  pagesEl.innerHTML = '';

  for (let pageNum = 1; pageNum <= viewer.numPages; pageNum += 1) {
    if (viewer !== activeViewer || viewer.renderSeq !== seq) return;
    const availW = Math.max(260, (pagesEl.clientWidth || 720) - 32);
    const page = await viewer.pdfDoc.getPage(pageNum);
    if (viewer !== activeViewer || viewer.renderSeq !== seq) return;

    const baseVp = page.getViewport({ scale: 1 });
    const fitScale = Math.min(2.2, Math.max(0.4, availW / baseVp.width));
    const cssScale = fitScale * viewer.zoom;
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const vp = page.getViewport({ scale: cssScale });
    const renderVp = page.getViewport({ scale: cssScale * dpr });

    const wrap = document.createElement('div');
    wrap.className = 'pdf-viewer-page-wrap';
    wrap.dataset.page = String(pageNum);

    const canvas = document.createElement('canvas');
    canvas.className = 'pdf-viewer-canvas';
    canvas.width = Math.max(1, Math.floor(renderVp.width));
    canvas.height = Math.max(1, Math.floor(renderVp.height));
    canvas.style.width = `${Math.floor(vp.width)}px`;
    canvas.style.height = `${Math.floor(vp.height)}px`;

    const ctx = canvas.getContext('2d', { alpha: false });
    ctx.fillStyle = '#ffffff';
    ctx.fillRect(0, 0, canvas.width, canvas.height);

    wrap.appendChild(canvas);
    pagesEl.appendChild(wrap);

    const task = page.render({ canvasContext: ctx, viewport: renderVp });
    viewer.renderTask = task;
    try {
      await task.promise;
    } catch (err) {
      if (err && err.name === 'RenderingCancelledException') return;
      throw err;
    } finally {
      if (viewer.renderTask === task) viewer.renderTask = null;
    }
    if (viewer !== activeViewer || viewer.renderSeq !== seq) return;
  }

  if (prevScrollRatio > 0 && pagesEl.scrollHeight > 0 && viewer === activeViewer && viewer.renderSeq === seq) {
    pagesEl.scrollTop = Math.round(prevScrollRatio * pagesEl.scrollHeight);
  }
}

function pdfZoomOut() {
  if (!activeViewer) return;
  activeViewer.zoom = Math.max(ZOOM_MIN, Number((activeViewer.zoom - ZOOM_STEP).toFixed(2)));
  renderViewerPages(activeViewer);
}

function pdfZoomFit() {
  if (!activeViewer) return;
  activeViewer.zoom = 1.0;
  renderViewerPages(activeViewer);
}

function pdfZoomIn() {
  if (!activeViewer) return;
  activeViewer.zoom = Math.min(ZOOM_MAX, Number((activeViewer.zoom + ZOOM_STEP).toFixed(2)));
  renderViewerPages(activeViewer);
}

/** Buka modal pratinjau PDF HiDPI canvas (dipakai ulang lintas fitur). */
export async function openPdfCanvasModal({ url, fetchBlob, fileName, headerHtml, label = 'Pratinjau PDF', push = false }) {
  cleanupActiveViewer();
  const openSeq = ++previewSeq;
  openModal(`${headerHtml}<div class="pdf-frame-wrap"><div class="pdf-viewer-loading"><div class="skeleton-line tall"></div><span>Memuat pratinjau PDF...</span></div></div>`, { wide: true, label, onClose: cleanupActiveViewer, push });
  try {
    const blobLoader = typeof fetchBlob === 'function' ? fetchBlob() : api.blob(url);
    const [blob] = await Promise.all([blobLoader, ensureLibs()]);
    if (openSeq !== previewSeq) return;
    const data = new Uint8Array(await blob.arrayBuffer());
    if (openSeq !== previewSeq) return;
    const pdfDoc = await window.pdfjsLib.getDocument({ data }).promise;
    if (openSeq !== previewSeq) {
      try { pdfDoc.destroy(); } catch { /* abaikan */ }
      return;
    }
    const wrap = document.querySelector('#modalBody .pdf-frame-wrap');
    if (!wrap) {
      try { pdfDoc.destroy(); } catch { /* abaikan */ }
      return;
    }
    const safeName = fileName || 'dokumen.pdf';
    wrap.innerHTML = `<div class="pdf-viewer-shell">
      <div class="pdf-viewer-bar">
        <div class="pdf-viewer-title" title="${esc(safeName)}">${esc(safeName)}</div>
        <div class="pdf-viewer-controls">
          <span class="pdf-viewer-page" id="pdfViewerPageInfo">Hal. 1 / ${pdfDoc.numPages}</span>
          <button type="button" class="pdf-viewer-btn" data-action="pdfZoomOut" aria-label="Perkecil" title="Perkecil">−</button>
          <span class="pdf-viewer-zoom" id="pdfViewerZoomVal">100%</span>
          <button type="button" class="pdf-viewer-btn" data-action="pdfZoomIn" aria-label="Perbesar" title="Perbesar">+</button>
          <button type="button" class="pdf-viewer-btn pdf-viewer-btn-fit" data-action="pdfZoomFit" title="Sesuaikan lebar">Fit</button>
        </div>
      </div>
      <div class="pdf-viewer-pages" id="pdfViewerPages"></div>
    </div>`;
    const pagesEl = document.getElementById('pdfViewerPages');
    activeViewer = {
      pdfDoc,
      numPages: pdfDoc.numPages,
      currentPage: 1,
      zoom: 1.0,
      renderSeq: 0,
      renderTask: null,
      unbindScroll: null,
    };
    bindViewerScroll(activeViewer, pagesEl);
    await renderViewerPages(activeViewer);
  } catch (e) {
    if (openSeq !== previewSeq) return;
    const wrap = document.querySelector('#modalBody .pdf-frame-wrap');
    if (wrap) wrap.innerHTML = `<div class="empty-state big">${esc(e?.message || 'Gagal menampilkan pratinjau PDF.')}</div>`;
  }
}

/** Buka modal pratinjau PDF atau prompt unggah scan bila berkas belum tersedia. */
async function previewPdf(el) {
  const kind = el.dataset.kind || 'sertifikasi';
  const item = findItem(el.dataset.id, kind);
  if (!item) {
    toast.err('Data dokumen tidak ditemukan untuk pratinjau PDF.', 'Pratinjau PDF');
    return;
  }
  const shouldPush = isModalOpen();
  const effectiveKind = item.is_history ? 'riwayat' : kind;
  const canEdit = canManage();
  const header = `<div class="preview-head"><div><span class="eyebrow">Pratinjau ${kind === 'pelatihan' ? 'Bukti Pelatihan' : item.is_history ? 'Arsip Sertifikat' : 'Sertifikat'}</span>
      <h3>${esc(item.judul)}</h3></div><div class="modal-actions-inline">
      <button type="button" class="btn btn-outline" data-action="modalBack">← Kembali</button>
      ${canEdit ? `<button type="button" class="btn btn-outline" data-action="openEditScan" data-id="${esc(item.id)}" data-kind="${effectiveKind}">${item.has_pdf ? 'Ganti scan' : 'Unggah scan'}</button>` : ''}
      ${item.has_pdf ? `<button type="button" class="btn btn-primary" data-action="downloadPdf" data-id="${esc(item.id)}" data-kind="${effectiveKind}">Unduh PDF</button>` : ''}</div></div>
    <div class="detail-grid detail-3"><div><span>Pegawai</span><b>${esc(item.nama)}</b> (${esc(formatNidDisplay(item.nid, 'Tanpa NID'))})</div>
      <div><span>Lembaga / penyelenggara</span>${esc(item.provider || '-')}</div>
      <div><span>Nama berkas baku</span><code class="wrap">${esc(item.file_name)}</code></div></div>`;
  if (!item.has_pdf) {
    cleanupActiveViewer();
    openModal(`${header}<div class="empty-state big">Scan PDF belum diunggah.${canEdit ? ` Klik <b>${item.has_pdf ? 'Ganti scan' : 'Unggah scan'}</b> untuk melampirkan berkas.` : ''}</div>`, { wide: true, label: 'Pratinjau PDF', push: shouldPush });
    return;
  }
  await openPdfCanvasModal({
    url: item.file_pdf_path,
    fileName: item.file_name,
    headerHtml: header,
    label: 'Pratinjau PDF',
    push: shouldPush,
  });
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
  if (!item) {
    toast.err('Data dokumen tidak ditemukan untuk pratinjau PDF.', 'Pratinjau PDF');
    return;
  }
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
      if (document.getElementById('view-kodeEllipse')?.classList.contains('active')) {
        const { loadEllipseRecords } = await import('./kode_ellipse.js');
        await loadEllipseRecords();
      }
    } catch (e) { toast.err(e.message, 'Unggah Gagal'); }
  });
}

/** Daftarkan aksi pratinjau, unduh, zoom viewer, staging, dan penggantian scan PDF. */
export function initPdf() {
  registerActions({
    previewPdf,
    pdfZoomOut,
    pdfZoomFit,
    pdfZoomIn,
    downloadPdf: (el) => downloadItem(findItem(el.dataset.id, el.dataset.kind || 'sertifikasi'), el.dataset.kind),
    stageFile,
    openEditScan,
    saveEditScan,
  });
}
export { downloadItem };
