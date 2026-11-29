/* ============================================================================
 * KATEGORI        : FRONTEND FITUR - STUDIO SERTIFIKAT (KALKULASI MURNI)
 * FUNGSI          : Konstanta A4 841.92x595.32 pt, normalisasi layout 15 layer
 *                   v1/v2, konversi px/pt, snap magnetik, undo/redo, dan TTD.
 * CARI            : [CARI: matematika layout sertifikat, ukuran A4 pt, snap guide, HistoryStack, downscaleSignatureFile]
 * TITIK UBAH UTAMA: DEFAULT_V2_LAYOUT, normalizeLayoutToV2, computeSnapPosition, HistoryStack, downscaleSignatureFile
 * ============================================================================ */

/**
 * Logika Murni Certificate Layout Studio (Canva-style) — bebas ketergantungan DOM
 * agar dapat di-unit-test langsung di Node.js (`node --test`).
 * Dimensi resmi kanvas PDF PyMuPDF: A4 Landscape 841.92 × 595.32 pt.
 */

export const PAGE_W_PT = 841.92;
export const PAGE_H_PT = 595.32;
export const SAFE_MARGIN_PT = 56.0;

export const CORPORATE_SWATCHES = [
  '#0A2652',
  '#0D0D0D',
  '#334155',
  '#005A9C',
  '#0F766E',
  '#B45309',
  '#FFFFFF',
];

export const LAYER_META = [
  { key: 'nomor', label: 'Nomor Sertifikat', kind: 'text', defaultColor: '#0D0D0D', defaultBold: true, defaultItalic: false },
  { key: 'cover_nomor_rect', label: 'Penutup Nomor Lama', kind: 'rect', defaultColor: '#FFFFFF' },
  { key: 'subtitle', label: 'Teks Pengantar', kind: 'text', editableText: true, defaultColor: '#0D0D0D', defaultBold: false, defaultItalic: false },
  { key: 'nama', label: 'Nama Peserta', kind: 'text', defaultColor: '#0A2652', defaultBold: true, defaultItalic: false },
  { key: 'nid', label: 'NID Pegawai', kind: 'text', defaultColor: '#262626', defaultBold: true, defaultItalic: false },
  { key: 'instansi', label: 'Instansi / Perusahaan', kind: 'text', defaultColor: '#404040', defaultBold: false, defaultItalic: false },
  { key: 'recognition', label: 'Kalimat Pengakuan', kind: 'text', editableText: true, defaultColor: '#0D0D0D', defaultBold: false, defaultItalic: false },
  { key: 'judul', label: 'Judul Pelatihan', kind: 'text', defaultColor: '#0A2652', defaultBold: true, defaultItalic: false },
  { key: 'penyelenggara_div', label: 'Divisi Penyelenggara', kind: 'text', defaultColor: '#0D0D0D', defaultBold: false, defaultItalic: false },
  { key: 'penyelenggara_corp', label: 'Nama Perusahaan', kind: 'text', defaultColor: '#0D0D0D', defaultBold: false, defaultItalic: false },
  { key: 'pelaksanaan', label: 'Tanggal Pelaksanaan', kind: 'text', defaultColor: '#0D0D0D', defaultBold: false, defaultItalic: false },
  { key: 'signature_image', label: 'Tanda Tangan Digital', kind: 'image' },
  { key: 'kota_tgl', label: 'Kota & Tanggal Terbit', kind: 'text', defaultColor: '#0D0D0D', defaultBold: true, defaultItalic: false },
  { key: 'signer', label: 'Blok Penandatangan', kind: 'signer', defaultColor: '#0A2652', defaultBold: true, defaultItalic: false },
  { key: 'qr_code', label: 'QR Code Verifikasi', kind: 'qr', editableText: true },
];

export const DEFAULT_V2_LAYOUT = {
  layout_version: 2,
  nomor: { x: 420.96, y: 154.0, size: 11.5, align: 'center', color: '#0D0D0D', bold: true, italic: false, visible: true },
  cover_nomor_box: false,
  cover_nomor_rect: { x1: 330.0, y1: 144.0, x2: 512.0, y2: 159.0, visible: false },
  show_subtitle: false,
  subtitle: {
    x: 420.96,
    y: 214.0,
    size: 14.0,
    align: 'center',
    color: '#0D0D0D',
    bold: false,
    italic: false,
    visible: false,
    text: 'This certificate is proudly presented to',
  },
  nama: { x: 420.96, y: 244.0, size: 26.0, align: 'center', color: '#0A2652', bold: true, italic: false, visible: true },
  nid: { x: 420.96, y: 266.0, size: 12.5, align: 'center', color: '#262626', bold: true, italic: false, visible: true },
  instansi: { x: 420.96, y: 284.0, size: 12.5, align: 'center', color: '#404040', bold: false, italic: false, visible: true },
  recognition: {
    x: 420.96,
    y: 304.0,
    size: 12.5,
    align: 'center',
    color: '#0D0D0D',
    bold: false,
    italic: false,
    visible: true,
    text: 'In recognition of the successful completion of the:',
  },
  judul: { x: 420.96, y: 332.0, size: 20.0, align: 'center', color: '#0A2652', bold: true, italic: false, visible: true },
  penyelenggara_div: { x: 420.96, y: 362.0, size: 12.5, align: 'center', color: '#0D0D0D', bold: false, italic: false, visible: true },
  penyelenggara_corp: { x: 420.96, y: 379.0, size: 12.5, align: 'center', color: '#0D0D0D', bold: false, italic: false, visible: true },
  pelaksanaan: { x: 420.96, y: 396.0, size: 12.5, align: 'center', color: '#0D0D0D', bold: false, italic: false, visible: true },
  signature_image: {
    x: 365.96,
    y: 412.0,
    width: 110.0,
    height: 48.0,
    keep_aspect: true,
    visible: true,
  },
  kota_tgl: { x: 745.0, y: 442.0, size: 11.0, align: 'right', color: '#0D0D0D', bold: true, italic: false, visible: true },
  show_signer: true,
  signer: {
    x: 420.96,
    y_nama: 476.0,
    y_jabatan: 496.0,
    y_unit: 511.0,
    size_nama: 13.0,
    size_jabatan: 10.5,
    size_unit: 10.5,
    line_gap: 20.0,
    align: 'center',
    color: '#0A2652',
    bold: true,
    italic: false,
    visible: true,
  },
  cover_signer_box: false,
  cover_rect: { x1: 320.0, y1: 460.0, x2: 560.0, y2: 522.0, visible: false },
  show_qr: true,
  qr_with_logo: true,
  qr_code: {
    x: 72.0,
    y: 470.0,
    size: 62.0,
    show_caption: true,
    caption: 'Scan Verifikasi',
    caption_size: 6.8,
    with_logo: true,
    visible: true,
  },
};

/** Gandakan objek konfigurasi layout secara mendalam (deep clone). */
export function cloneLayout(obj) {
  return JSON.parse(JSON.stringify(obj));
}

/** Bulatkan nilai titik PDF (pt) hingga jumlah desimal tertentu. */
export function roundPt(val, digits = 2) {
  const f = 10 ** digits;
  return Math.round(Number(val) * f) / f;
}

/** Batasi nilai titik PDF ke rentang [min, max] dengan fallback aman. */
export function clampPt(val, min, max, fallback) {
  const num = Number(val);
  if (!Number.isFinite(num)) return fallback;
  return roundPt(Math.max(min, Math.min(max, num)), 2);
}

function normalizeAlign(val, fallback) {
  const v = String(val || '').trim().toLowerCase();
  return (v === 'left' || v === 'center' || v === 'right') ? v : fallback;
}

function normalizeHex(val, fallback) {
  const s = String(val || '').trim();
  return /^#[0-9A-Fa-f]{6}$/.test(s) ? s.toUpperCase() : fallback;
}

/**
 * Mengonversi konfigurasi layout v1/v2 menjadi schema v2 terstruktur lengkap untuk semua 15 layer
 * tanpa menghilangkan koordinat atau opsi v1 lama.
 */
export function normalizeLayoutToV2(rawCfg = {}) {
  const src = (rawCfg && typeof rawCfg === 'object') ? rawCfg : {};
  const out = cloneLayout(DEFAULT_V2_LAYOUT);

  const textKeys = [
    'nomor',
    'subtitle',
    'nama',
    'nid',
    'instansi',
    'recognition',
    'judul',
    'penyelenggara_div',
    'penyelenggara_corp',
    'pelaksanaan',
    'kota_tgl',
  ];

  for (const key of textKeys) {
    const def = out[key];
    const inc = (src[key] && typeof src[key] === 'object') ? src[key] : {};
    out[key] = {
      ...def,
      x: clampPt(inc.x, 0, PAGE_W_PT, def.x),
      y: clampPt(inc.y, 0, PAGE_H_PT, def.y),
      size: clampPt(inc.size, 6, 72, def.size),
      align: normalizeAlign(inc.align, def.align),
      color: normalizeHex(inc.color, def.color),
      bold: typeof inc.bold === 'boolean' ? inc.bold : def.bold,
      italic: typeof inc.italic === 'boolean' ? inc.italic : def.italic,
      visible: typeof inc.visible === 'boolean' ? inc.visible : def.visible,
    };
    if (key === 'subtitle' || key === 'recognition') {
      const txt = typeof inc.text === 'string' && inc.text.trim() ? inc.text.trim().slice(0, 200) : def.text;
      out[key].text = txt;
    }
  }

  out.show_subtitle = typeof src.show_subtitle === 'boolean'
    ? src.show_subtitle
    : (typeof src.subtitle?.visible === 'boolean' ? src.subtitle.visible : DEFAULT_V2_LAYOUT.show_subtitle);
  out.subtitle.visible = typeof src.subtitle?.visible === 'boolean' ? src.subtitle.visible : out.show_subtitle;

  out.cover_nomor_box = typeof src.cover_nomor_box === 'boolean' ? src.cover_nomor_box : DEFAULT_V2_LAYOUT.cover_nomor_box;
  const cnr = (src.cover_nomor_rect && typeof src.cover_nomor_rect === 'object') ? src.cover_nomor_rect : {};
  const cnrX1 = clampPt(cnr.x1, 0, PAGE_W_PT - 10, DEFAULT_V2_LAYOUT.cover_nomor_rect.x1);
  const cnrY1 = clampPt(cnr.y1, 0, PAGE_H_PT - 10, DEFAULT_V2_LAYOUT.cover_nomor_rect.y1);
  out.cover_nomor_rect = {
    x1: cnrX1,
    y1: cnrY1,
    x2: clampPt(cnr.x2, cnrX1 + 12, PAGE_W_PT, Math.max(cnrX1 + 12, DEFAULT_V2_LAYOUT.cover_nomor_rect.x2)),
    y2: clampPt(cnr.y2, cnrY1 + 8, PAGE_H_PT, Math.max(cnrY1 + 8, DEFAULT_V2_LAYOUT.cover_nomor_rect.y2)),
    visible: typeof cnr.visible === 'boolean' ? cnr.visible : out.cover_nomor_box,
  };

  const sig = (src.signer && typeof src.signer === 'object') ? src.signer : {};
  const defSig = DEFAULT_V2_LAYOUT.signer;
  const yNama = clampPt(sig.y_nama, 0, PAGE_H_PT, defSig.y_nama);
  const yJab = clampPt(sig.y_jabatan, 0, PAGE_H_PT, defSig.y_jabatan);
  const yUnit = clampPt(sig.y_unit, 0, PAGE_H_PT, defSig.y_unit);
  const inferredGap = clampPt(yJab - yNama, 6, 48, defSig.line_gap);
  out.show_signer = typeof src.show_signer === 'boolean' ? src.show_signer : DEFAULT_V2_LAYOUT.show_signer;
  out.signer = {
    x: clampPt(sig.x, 0, PAGE_W_PT, defSig.x),
    y_nama: yNama,
    y_jabatan: yJab,
    y_unit: yUnit,
    size_nama: clampPt(sig.size_nama, 6, 72, defSig.size_nama),
    size_jabatan: clampPt(sig.size_jabatan, 6, 72, defSig.size_jabatan),
    size_unit: clampPt(sig.size_unit, 6, 72, defSig.size_unit),
    line_gap: clampPt(sig.line_gap, 6, 48, inferredGap),
    align: normalizeAlign(sig.align, defSig.align),
    color: normalizeHex(sig.color, defSig.color),
    bold: typeof sig.bold === 'boolean' ? sig.bold : defSig.bold,
    italic: typeof sig.italic === 'boolean' ? sig.italic : defSig.italic,
    visible: typeof sig.visible === 'boolean' ? sig.visible : out.show_signer,
  };
  out.show_signer = out.signer.visible;

  out.cover_signer_box = typeof src.cover_signer_box === 'boolean' ? src.cover_signer_box : DEFAULT_V2_LAYOUT.cover_signer_box;
  const cr = (src.cover_rect && typeof src.cover_rect === 'object') ? src.cover_rect : {};
  const crX1 = clampPt(cr.x1, 0, PAGE_W_PT - 10, DEFAULT_V2_LAYOUT.cover_rect.x1);
  const crY1 = clampPt(cr.y1, 0, PAGE_H_PT - 10, DEFAULT_V2_LAYOUT.cover_rect.y1);
  out.cover_rect = {
    x1: crX1,
    y1: crY1,
    x2: clampPt(cr.x2, crX1 + 12, PAGE_W_PT, Math.max(crX1 + 12, DEFAULT_V2_LAYOUT.cover_rect.x2)),
    y2: clampPt(cr.y2, crY1 + 8, PAGE_H_PT, Math.max(crY1 + 8, DEFAULT_V2_LAYOUT.cover_rect.y2)),
    visible: typeof cr.visible === 'boolean' ? cr.visible : out.cover_signer_box,
  };

  const sigImg = (src.signature_image && typeof src.signature_image === 'object') ? src.signature_image : {};
  const defSigImg = DEFAULT_V2_LAYOUT.signature_image;
  out.signature_image = {
    x: clampPt(sigImg.x, 0, PAGE_W_PT, defSigImg.x),
    y: clampPt(sigImg.y, 0, PAGE_H_PT, defSigImg.y),
    width: clampPt(sigImg.width, 20, 420, defSigImg.width),
    height: clampPt(sigImg.height, 12, 240, defSigImg.height),
    keep_aspect: typeof sigImg.keep_aspect === 'boolean' ? sigImg.keep_aspect : defSigImg.keep_aspect,
    visible: typeof sigImg.visible === 'boolean' ? sigImg.visible : defSigImg.visible,
  };

  const qr = (src.qr_code && typeof src.qr_code === 'object') ? src.qr_code : {};
  const defQr = DEFAULT_V2_LAYOUT.qr_code;
  const withLogo = typeof qr.with_logo === 'boolean'
    ? qr.with_logo
    : (typeof src.qr_with_logo === 'boolean' ? src.qr_with_logo : defQr.with_logo);
  const showQr = typeof src.show_qr === 'boolean'
    ? src.show_qr
    : (typeof qr.visible === 'boolean' ? qr.visible : DEFAULT_V2_LAYOUT.show_qr);

  out.show_qr = showQr;
  out.qr_with_logo = withLogo;
  out.qr_code = {
    x: clampPt(qr.x, 0, PAGE_W_PT - 24, defQr.x),
    y: clampPt(qr.y, 0, PAGE_H_PT - 24, defQr.y),
    size: clampPt(qr.size, 24, 220, defQr.size),
    show_caption: typeof qr.show_caption === 'boolean' ? qr.show_caption : defQr.show_caption,
    caption: typeof qr.caption === 'string' ? qr.caption.trim().slice(0, 200) : defQr.caption,
    caption_size: clampPt(qr.caption_size, 5, 18, defQr.caption_size),
    with_logo: withLogo,
    visible: showQr,
  };

  out.layout_version = 2;
  return out;
}

/** Konversi piksel stage layar menjadi koordinat PDF (pt) berdasarkan lebar kanvas. */
export function pxToPt(px, canvasWidthPx) {
  const w = Number(canvasWidthPx);
  if (!Number.isFinite(w) || w <= 0) return 0;
  return roundPt((Number(px) / w) * PAGE_W_PT, 2);
}

/** Konversi koordinat PDF (pt) ke piksel layar pada stage aktif. */
export function ptToPx(pt, canvasWidthPx) {
  const w = Number(canvasWidthPx);
  if (!Number.isFinite(w) || w <= 0) return 0;
  return roundPt((Number(pt) / PAGE_W_PT) * w, 2);
}

/**
 * Menghitung posisi snap magnetik ke sumbu tengah kanvas, margin aman, dan elemen sejajar.
 * Pass `disableSnap: true` (saat tombol Alt ditekan) untuk menonaktifkan snap.
 */
export function computeSnapPosition({
  key,
  nextX,
  nextY,
  allItems = [],
  disableSnap = false,
  threshold = 4,
}) {
  const rawX = roundPt(nextX, 2);
  const rawY = roundPt(nextY, 2);
  if (disableSnap) {
    return { x: rawX, y: rawY, guides: [] };
  }

  const xCandidates = [
    { pos: PAGE_W_PT / 2, kind: 'center', prio: 0 },
    { pos: SAFE_MARGIN_PT, kind: 'margin', prio: 1 },
    { pos: PAGE_W_PT - SAFE_MARGIN_PT, kind: 'margin', prio: 1 },
  ];
  const yCandidates = [
    { pos: PAGE_H_PT / 2, kind: 'center', prio: 0 },
    { pos: SAFE_MARGIN_PT, kind: 'margin', prio: 1 },
    { pos: PAGE_H_PT - SAFE_MARGIN_PT, kind: 'margin', prio: 1 },
  ];

  for (const item of allItems) {
    if (!item || item.key === key || item.visible === false) continue;
    if (Number.isFinite(item.x)) xCandidates.push({ pos: Number(item.x), kind: 'align', prio: 2 });
    if (Number.isFinite(item.y)) yCandidates.push({ pos: Number(item.y), kind: 'align', prio: 2 });
  }

  const pickClosest = (target, candidates) => {
    let best = null;
    for (const cand of candidates) {
      const dist = Math.abs(target - cand.pos);
      if (dist <= threshold) {
        if (
          !best
          || dist < best.dist - 0.01
          || (Math.abs(dist - best.dist) <= 0.01 && cand.prio < best.prio)
        ) {
          best = { ...cand, dist };
        }
      }
    }
    return best;
  };

  const snapX = pickClosest(rawX, xCandidates);
  const snapY = pickClosest(rawY, yCandidates);
  const guides = [];
  const finalX = snapX ? roundPt(snapX.pos, 2) : rawX;
  const finalY = snapY ? roundPt(snapY.pos, 2) : rawY;
  if (snapX) guides.push({ orientation: 'v', pos: finalX, kind: snapX.kind });
  if (snapY) guides.push({ orientation: 'h', pos: finalY, kind: snapY.kind });
  return { x: finalX, y: finalY, guides };
}

/**
 * Stack Undo/Redo berbasis snapshot imutabel (maksimal 40 langkah).
 */
export class HistoryStack {
  constructor(initialState, maxSize = 40) {
    this.maxSize = Math.max(2, Number(maxSize) || 40);
    this._stack = [cloneLayout(initialState)];
    this._index = 0;
  }

  current() {
    return cloneLayout(this._stack[this._index]);
  }

  canUndo() {
    return this._index > 0;
  }

  canRedo() {
    return this._index < this._stack.length - 1;
  }

  push(snapshot) {
    const next = cloneLayout(snapshot);
    const curJson = JSON.stringify(this._stack[this._index]);
    if (JSON.stringify(next) === curJson) return false;
    this._stack = this._stack.slice(0, this._index + 1);
    this._stack.push(next);
    if (this._stack.length > this.maxSize) {
      this._stack.shift();
    }
    this._index = this._stack.length - 1;
    return true;
  }

  undo() {
    if (!this.canUndo()) return null;
    this._index -= 1;
    return this.current();
  }

  redo() {
    if (!this.canRedo()) return null;
    this._index += 1;
    return this.current();
  }
}

/**
 * Pre-downscale berkas gambar tanda tangan di browser (via <canvas>) agar payload
 * jaringan tetap ringan ketika user mengunggah foto kamera HP beresolusi besar.
 * Aman di lingkungan non-browser (Node.js) karena guarded terhadap DOM APIs.
 */
export async function downscaleSignatureFile(file, maxDim = 1000) {
  if (!file || typeof document === 'undefined' || typeof Image === 'undefined') {
    return file;
  }
  if (Number(file.size || 0) <= 120 * 1024) {
    return file;
  }
  const safeMax = Math.max(240, Number(maxDim) || 1000);
  let bitmap = null;
  let objectUrl = null;
  try {
    let srcW = 0;
    let srcH = 0;
    let drawSrc = null;
    if (typeof createImageBitmap === 'function') {
      bitmap = await createImageBitmap(file);
      srcW = bitmap.width || 0;
      srcH = bitmap.height || 0;
      drawSrc = bitmap;
    } else {
      objectUrl = URL.createObjectURL(file);
      const img = await new Promise((resolve, reject) => {
        const el = new Image();
        el.onload = () => resolve(el);
        el.onerror = () => reject(new Error('decode_failed'));
        el.src = objectUrl;
      });
      srcW = img.naturalWidth || img.width || 0;
      srcH = img.naturalHeight || img.height || 0;
      drawSrc = img;
    }
    if (!srcW || !srcH || !drawSrc) return file;
    const scale = Math.min(1, safeMax / Math.max(srcW, srcH));
    const dstW = Math.max(1, Math.round(srcW * scale));
    const dstH = Math.max(1, Math.round(srcH * scale));
    const canvas = document.createElement('canvas');
    canvas.width = dstW;
    canvas.height = dstH;
    const ctx = canvas.getContext('2d');
    if (!ctx) return file;
    ctx.drawImage(drawSrc, 0, 0, dstW, dstH);
    const blob = await new Promise((resolve) => canvas.toBlob(resolve, 'image/png'));
    if (!blob || blob.size <= 0 || blob.size >= Number(file.size || 0)) {
      return file;
    }
    const baseName = String(file.name || 'ttd').replace(/\.[^.]+$/, '') || 'ttd';
    if (typeof File === 'function') {
      return new File([blob], `${baseName}.png`, { type: 'image/png' });
    }
    return blob;
  } catch (_) {
    return file;
  } finally {
    if (bitmap && typeof bitmap.close === 'function') {
      try { bitmap.close(); } catch (_) {}
    }
    if (objectUrl) {
      try { URL.revokeObjectURL(objectUrl); } catch (_) {}
    }
  }
}
