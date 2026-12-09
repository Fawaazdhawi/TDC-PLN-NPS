/* ============================================================================
 * KATEGORI        : FRONTEND FITUR - STUDIO SERTIFIKAT (EDITOR VISUAL)
 * FUNGSI          : Editor kanvas 15 layer berbasis Pointer Events, snap guide,
 *                   undo/redo, upload TTD digital, dan pratinjau PDF PyMuPDF.
 * CARI            : [CARI: studio sertifikat, drag drop layer, TTD digital, cert layout editor, snap guide]
 * TITIK UBAH UTAMA: buildStudioShellHtml, openCertLayoutStudio, getAllSnapItems, onKeyDown
 * ============================================================================ */

/**
 * Visual Certificate Layout Studio (Canva-style) untuk Template Sertifikat Eksternal.
 * Berjalan 100% lokal (zero CDN, zero inline handler) menggunakan Pointer Events & ES Modules.
 */
import { api } from '../core/api.js';
import { openModal, closeModal, confirmDialog } from '../ui/modal.js';
import { toast } from '../ui/toast.js';
import { ICON } from '../ui/icons.js';
import { esc } from '../utils/html.js';
import {
  PAGE_W_PT,
  PAGE_H_PT,
  SAFE_MARGIN_PT,
  CORPORATE_SWATCHES,
  LAYER_META,
  DEFAULT_V2_LAYOUT,
  cloneLayout,
  roundPt,
  clampPt,
  normalizeLayoutToV2,
  computeSnapPosition,
  HistoryStack,
  downscaleSignatureFile,
} from './cert_layout_math.js';

const SAMPLE_PRESETS = {
  normal: {
    nomor: '273/TDC/PLN-NPS/V/2026',
    nama: 'AGUSLIM PUTRA',
    nid: '8816073TN',
    instansi: 'PT PLN NUSANTARA POWER SERVICES',
    judul: 'ULTRA-SUPERCRITICAL (USC) BOILER SIMULATOR TRAINING',
    penyelenggara_div: 'Conducted by the Training Development Centre',
    penyelenggara_corp: 'PT PLN Nusantara Power Services',
    pelaksanaan: 'Held on : 4–7 Mei 2026',
    kota_tgl: 'Surabaya, 7 Mei 2026',
    signer_nama: 'WILLY SISKA',
    signer_jabatan: 'Director Human Capital',
    signer_unit: 'PT PLN Nusantara Power Services',
  },
  long: {
    nomor: '1048/TDC-SERT/PLN-NPS/XI/2026',
    nama: 'MUHAMMAD RADITYA PRATAMA WIJAYA KUSUMA, S.T., M.T.',
    nid: '8816073889TN',
    instansi: 'PT PLN NUSANTARA POWER SERVICES — UNIT PEMBANGKITAN GRESIK',
    judul: 'PELATIHAN DAN SERTIFIKASI KOMPETENSI PENGOPERASIAN PEMBANGKIT LISTRIK TENAGA UAP KAPASITAS BESAR',
    penyelenggara_div: 'Conducted by the Training Development Centre',
    penyelenggara_corp: 'PT PLN Nusantara Power Services',
    pelaksanaan: 'Held on : 14–18 November 2026',
    kota_tgl: 'Surabaya, 18 November 2026',
    signer_nama: 'WILLY SISKA PURNAMASARI, S.T., M.M.',
    signer_jabatan: 'Executive Vice President Human Capital & General Affairs',
    signer_unit: 'PT PLN Nusantara Power Services',
  },
};

function renderQrPlaceholderSvg(withLogo) {
  const logoOverlay = withLogo
    ? '<rect x="13" y="13" width="10" height="10" rx="2" fill="#FFFFFF" stroke="#CBD5E1" stroke-width="0.6"/><rect x="15" y="15" width="6" height="6" rx="1" fill="#005A9C"/>'
    : '';
  return `<svg viewBox="0 0 36 36" width="100%" height="100%" aria-hidden="true">
    <rect x="0" y="0" width="36" height="36" fill="#FFFFFF"/>
    <rect x="2" y="2" width="10" height="10" fill="#0D0D0D"/><rect x="4" y="4" width="6" height="6" fill="#FFFFFF"/><rect x="5.5" y="5.5" width="3" height="3" fill="#0D0D0D"/>
    <rect x="24" y="2" width="10" height="10" fill="#0D0D0D"/><rect x="26" y="4" width="6" height="6" fill="#FFFFFF"/><rect x="27.5" y="5.5" width="3" height="3" fill="#0D0D0D"/>
    <rect x="2" y="24" width="10" height="10" fill="#0D0D0D"/><rect x="4" y="26" width="6" height="6" fill="#FFFFFF"/><rect x="5.5" y="27.5" width="3" height="3" fill="#0D0D0D"/>
    <rect x="14" y="3" width="2" height="2" fill="#0D0D0D"/><rect x="18" y="3" width="4" height="2" fill="#0D0D0D"/>
    <rect x="14" y="7" width="4" height="2" fill="#0D0D0D"/><rect x="20" y="7" width="2" height="4" fill="#0D0D0D"/>
    <rect x="3" y="14" width="2" height="4" fill="#0D0D0D"/><rect x="7" y="14" width="4" height="2" fill="#0D0D0D"/>
    <rect x="3" y="20" width="4" height="2" fill="#0D0D0D"/><rect x="9" y="18" width="2" height="4" fill="#0D0D0D"/>
    <rect x="26" y="14" width="4" height="2" fill="#0D0D0D"/><rect x="32" y="14" width="2" height="6" fill="#0D0D0D"/>
    <rect x="26" y="18" width="2" height="4" fill="#0D0D0D"/><rect x="30" y="20" width="2" height="2" fill="#0D0D0D"/>
    <rect x="14" y="25" width="2" height="4" fill="#0D0D0D"/><rect x="18" y="25" width="4" height="2" fill="#0D0D0D"/>
    <rect x="24" y="25" width="4" height="4" fill="#0D0D0D"/><rect x="30" y="25" width="4" height="2" fill="#0D0D0D"/>
    <rect x="14" y="31" width="6" height="3" fill="#0D0D0D"/><rect x="22" y="30" width="4" height="4" fill="#0D0D0D"/><rect x="28" y="30" width="6" height="4" fill="#0D0D0D"/>
    ${logoOverlay}
  </svg>`;
}

function getLayerMeta(key) {
  return LAYER_META.find((m) => m.key === key) || LAYER_META[0];
}

function isLayerVisible(layout, key) {
  if (key === 'subtitle') return Boolean(layout.show_subtitle && layout.subtitle?.visible !== false);
  if (key === 'signer') return Boolean(layout.show_signer !== false && layout.signer?.visible !== false);
  if (key === 'qr_code') return Boolean(layout.show_qr !== false && layout.qr_code?.visible !== false);
  if (key === 'cover_nomor_rect') return Boolean(layout.cover_nomor_box);
  if (key === 'cover_rect') return Boolean(layout.cover_signer_box);
  return layout[key]?.visible !== false;
}

function setLayerVisible(layout, key, nextVal) {
  const vis = Boolean(nextVal);
  if (key === 'subtitle') {
    layout.show_subtitle = vis;
    layout.subtitle.visible = vis;
    return;
  }
  if (key === 'signer') {
    layout.show_signer = vis;
    layout.signer.visible = vis;
    return;
  }
  if (key === 'qr_code') {
    layout.show_qr = vis;
    layout.qr_code.visible = vis;
    return;
  }
  if (key === 'cover_nomor_rect') {
    layout.cover_nomor_box = vis;
    layout.cover_nomor_rect.visible = vis;
    return;
  }
  if (key === 'cover_rect') {
    layout.cover_signer_box = vis;
    layout.cover_rect.visible = vis;
    return;
  }
  if (layout[key]) {
    layout[key].visible = vis;
  }
}

/** Kumpulkan titik referensi seluruh layer terlihat untuk kalkulasi magnetik snap guide. */
function getAllSnapItems(layout) {
  const items = [];
  for (const meta of LAYER_META) {
    const k = meta.key;
    if (!isLayerVisible(layout, k)) continue;
    if (meta.kind === 'text') {
      items.push({ key: k, x: layout[k].x, y: layout[k].y, visible: true });
    } else if (meta.kind === 'image') {
      items.push({ key: k, x: roundPt(layout[k].x + layout[k].width / 2, 2), y: layout[k].y, visible: true });
    } else if (k === 'signer') {
      items.push({ key: k, x: layout.signer.x, y: layout.signer.y_nama, visible: true });
    } else if (k === 'qr_code') {
      items.push({ key: k, x: layout.qr_code.x, y: layout.qr_code.y, visible: true });
    } else if (meta.kind === 'rect') {
      items.push({ key: k, x: layout[k].x1, y: layout[k].y1, visible: true });
    }
  }
  return items;
}

/** Susun kerangka HTML Studio Tata Letak (header, toolbar, stage kanvas, pane PDF, inspector). */
function buildStudioShellHtml(nama) {
  return `
    <div class="ce-studio" data-ce-root="1">
      <header class="ce-header">
        <div class="ce-header-title">
          <span class="tpl-pill tpl-pill-info">${ICON.sliders}<span>Certificate Layout Studio</span></span>
          <h3 title="${esc(nama)}">${esc(nama)}</h3>
          <span class="ce-dirty-pill" data-ce-role="dirtyBadge">Tersimpan</span>
        </div>
        <div class="ce-mode-switch" role="tablist" aria-label="Mode tampilan studio">
          <button type="button" class="ce-mode-btn is-active" data-ce-act="setMode" data-mode="visual" role="tab" aria-selected="true">Editor Visual</button>
          <button type="button" class="ce-mode-btn" data-ce-act="setMode" data-mode="pdf" role="tab" aria-selected="false">Verifikasi PDF Asli</button>
        </div>
      </header>

      <div class="ce-toolbar" data-ce-role="toolbar"></div>

      <div class="ce-main">
        <div class="ce-workspace" data-ce-role="workspace">
          <div class="ce-desk" data-ce-role="desk">
            <div class="ce-stage-wrap" data-ce-role="stageWrap">
              <div class="ce-stage" data-ce-role="stage">
                <img class="ce-bg-img" data-ce-role="bgImg" alt="Pratinjau latar template sertifikat" draggable="false">
                <div class="ce-static-guides" data-ce-role="staticGuides">
                  <div class="ce-margin-box" style="left:${(SAFE_MARGIN_PT / PAGE_W_PT) * 100}%;top:${(SAFE_MARGIN_PT / PAGE_H_PT) * 100}%;right:${(SAFE_MARGIN_PT / PAGE_W_PT) * 100}%;bottom:${(SAFE_MARGIN_PT / PAGE_H_PT) * 100}%;"></div>
                  <div class="ce-centerline-v"></div>
                  <div class="ce-centerline-h"></div>
                </div>
                <div class="ce-snap-guides" data-ce-role="snapGuides"></div>
                <div class="ce-layers" data-ce-role="layersHost"></div>
              </div>
            </div>
          </div>

          <div class="ce-pdf-pane" data-ce-role="pdfPane" hidden>
            <div class="ce-pdf-bar">
              <span class="ce-pdf-status" data-ce-role="pdfStatus">${ICON.checkCircle}<span>Pratinjau PDF PyMuPDF langsung</span></span>
              <button type="button" class="btn btn-outline btn-sm inline-svg-gap" data-ce-act="refreshPdf">
                ${ICON.refresh}<span>Segarkan PDF</span>
              </button>
            </div>
            <iframe class="ce-pdf-iframe" data-ce-role="pdfIframe" title="Pratinjau PDF Sertifikat Asli"></iframe>
          </div>
        </div>

        <aside class="ce-inspector" aria-label="Inspector layer dan koordinat">
          <div class="ce-inspector-sec">
            <div class="ce-inspector-head">Daftar Layer (${LAYER_META.length} Elemen)</div>
            <div class="ce-layer-list" data-ce-role="layerList"></div>
          </div>
          <div class="ce-inspector-sec" data-ce-role="propsPanel"></div>
          <input type="file" accept="image/png,image/jpeg,image/webp" class="visually-hidden" data-ce-role="sigFileInput">
        </aside>
      </div>

      <footer class="ce-footer">
        <div class="ce-footer-left">
          <button type="button" class="btn btn-outline btn-sm btn-info-outline inline-svg-gap" data-ce-act="autoDetect" data-ce-role="btnAutoDetect">
            ${ICON.sparkles}<span>Deteksi Otomatis AI / Piksel</span>
          </button>
          <button type="button" class="btn btn-outline btn-sm inline-svg-gap" data-ce-act="resetCorporate">
            ${ICON.refresh}<span>Reset ke Standar Korporat</span>
          </button>
        </div>
        <div class="ce-footer-right">
          <button type="button" class="btn btn-outline btn-sm" data-ce-act="cancelStudio">Batal</button>
          <button type="button" class="btn btn-primary btn-sm inline-svg-gap" data-ce-act="saveLayout" data-ce-role="btnSave">
            ${ICON.save}<span>Simpan Tata Letak Template</span>
          </button>
        </div>
      </footer>
    </div>
  `;
}

/** Buka modal fullscreen Certificate Layout Studio dan pasang siklus edit interaktifnya. */
export async function openCertLayoutStudio({ id, nama = 'Template', getGeminiKey = () => '', onSaved = async () => {} } = {}) {
  const tplId = Number(id || 0);
  if (!tplId) {
    toast.err('Template bawaan resmi sistem memiliki tata letak baku korporat dan tidak dapat diubah langsung. Silakan pilih atau unggah template kustom untuk penyesuaian posisi teks.', 'Peringatan');
    return;
  }

  let initialCfg;
  let initialSigId = null;
  try {
    toast.info('Membuka Certificate Layout Studio...', 'Studio Tata Letak');
    const res = await api.get(`/api/sertifikat-eksternal/template-desain/${tplId}/layout`);
    initialCfg = normalizeLayoutToV2(res?.data || DEFAULT_V2_LAYOUT);
    initialSigId = res?.id_dokumen_ttd || null;
  } catch (err) {
    toast.err(err.message || 'Gagal memuat tata letak template.', 'Gagal Memuat Layout');
    return;
  }

  const history = new HistoryStack(initialCfg, 40);
  const st = {
    layout: history.current(),
    selectedKey: 'nama',
    mode: 'visual',
    sampleMode: 'normal',
    showGuides: true,
    zoom: 'fit',
    dirty: false,
    editingTextKey: null,
    activeGuides: [],
    bgBlobUrl: null,
    pdfBlobUrl: null,
    sigBlobUrl: null,
    idDokumenTtd: initialSigId,
    removeWhiteBg: true,
    dragState: null,
    stageWidthPx: 841.92,
  };

  let resizeObserver = null;
  let rootEl = null;

  const modalBody = openModal(buildStudioShellHtml(nama), {
    fullscreen: true,
    label: `Studio Tata Letak: ${nama}`,
    beforeClose: async () => {
      if (!st.dirty) return true;
      return confirmDialog(
        'Perubahan tata letak belum disimpan. Apakah Anda yakin ingin menutup studio tanpa menyimpan?',
        {
          title: 'Perubahan Belum Disimpan',
          confirmText: 'Tutup Tanpa Simpan',
          cancelText: 'Kembali ke Editor',
          danger: true,
        }
      );
    },
    onClose: () => {
      document.removeEventListener('keydown', onKeyDown);
      if (resizeObserver) {
        try { resizeObserver.disconnect(); } catch (_) {}
        resizeObserver = null;
      }
      if (st.bgBlobUrl) {
        URL.revokeObjectURL(st.bgBlobUrl);
        st.bgBlobUrl = null;
      }
      if (st.pdfBlobUrl) {
        const prevPdfUrl = st.pdfBlobUrl;
        st.pdfBlobUrl = null;
        setTimeout(() => { try { URL.revokeObjectURL(prevPdfUrl); } catch (_) {} }, 500);
      }
      if (st.sigBlobUrl && String(st.sigBlobUrl).startsWith('blob:')) {
        URL.revokeObjectURL(st.sigBlobUrl);
      }
      st.sigBlobUrl = null;
    },
  });

  rootEl = modalBody.querySelector('[data-ce-root]');
  if (!rootEl) return;

  const qRole = (name) => rootEl.querySelector(`[data-ce-role="${name}"]`);
  const stageEl = qRole('stage');
  const stageWrapEl = qRole('stageWrap');
  const deskEl = qRole('desk');

  const markDirty = (flag = true) => {
    st.dirty = Boolean(flag);
    const badge = qRole('dirtyBadge');
    if (badge) {
      badge.textContent = st.dirty ? 'Ada perubahan belum disimpan' : 'Tersimpan';
      badge.classList.toggle('is-dirty', st.dirty);
    }
  };

  const commitSnapshot = () => {
    if (history.push(st.layout)) {
      markDirty(true);
    }
  };

  const updateStageDimensions = () => {
    if (!stageEl || !deskEl) return;
    if (st.zoom === 'fit') {
      const pad = 28;
      const availW = Math.max(320, deskEl.clientWidth - pad);
      const availH = Math.max(240, deskEl.clientHeight - pad);
      const ratio = PAGE_W_PT / PAGE_H_PT;
      let targetW = availW;
      let targetH = targetW / ratio;
      if (targetH > availH) {
        targetH = availH;
        targetW = targetH * ratio;
      }
      stageEl.style.width = `${Math.round(targetW)}px`;
      stageEl.style.height = `${Math.round(targetH)}px`;
    } else {
      const z = Number(st.zoom) || 1;
      const targetW = Math.round(PAGE_W_PT * z);
      const targetH = Math.round(PAGE_H_PT * z);
      stageEl.style.width = `${targetW}px`;
      stageEl.style.height = `${targetH}px`;
    }
    st.stageWidthPx = Math.max(200, stageEl.clientWidth || PAGE_W_PT);
    if (stageWrapEl) {
      stageWrapEl.style.minWidth = `${st.stageWidthPx + 24}px`;
    }
  };

  const getSampleText = (key) => {
    const s = SAMPLE_PRESETS[st.sampleMode] || SAMPLE_PRESETS.normal;
    if (key === 'subtitle') return st.layout.subtitle?.text || 'This certificate is proudly presented to';
    if (key === 'recognition') return st.layout.recognition?.text || 'In recognition of the successful completion of the:';
    return s[key] || key;
  };

  const renderToolbar = () => {
    const bar = qRole('toolbar');
    if (!bar) return;
    const key = st.selectedKey;
    const meta = key ? getLayerMeta(key) : null;
    let leftHtml = '<span class="ce-toolbar-hint">Klik elemen pada kanvas atau daftar layer untuk mengatur gaya.</span>';

    if (meta && meta.kind === 'text') {
      const cfg = st.layout[key];
      const vis = isLayerVisible(st.layout, key);
      leftHtml = `
        <span class="ce-tb-label">${esc(meta.label)}</span>
        <div class="ce-tb-group" aria-label="Ukuran huruf">
          <button type="button" class="ce-tb-btn" data-ce-act="stepSize" data-delta="-1" title="Perkecil font">-</button>
          <input type="number" class="ce-tb-num" data-ce-prop="size" min="6" max="72" step="0.5" value="${cfg.size}" aria-label="Ukuran font">
          <button type="button" class="ce-tb-btn" data-ce-act="stepSize" data-delta="1" title="Perbesar font">+</button>
        </div>
        <div class="ce-tb-group">
          <button type="button" class="ce-tb-btn ${cfg.bold ? 'is-active' : ''}" data-ce-act="toggleBold" title="Tebal (Bold)"><b>B</b></button>
          <button type="button" class="ce-tb-btn ${cfg.italic ? 'is-active' : ''}" data-ce-act="toggleItalic" title="Miring (Italic)"><i>I</i></button>
        </div>
        <div class="ce-tb-group" aria-label="Perataan teks">
          <button type="button" class="ce-tb-btn ${cfg.align === 'left' ? 'is-active' : ''}" data-ce-act="setAlign" data-align="left" title="Rata kiri">Kiri</button>
          <button type="button" class="ce-tb-btn ${cfg.align === 'center' ? 'is-active' : ''}" data-ce-act="setAlign" data-align="center" title="Rata tengah">Tengah</button>
          <button type="button" class="ce-tb-btn ${cfg.align === 'right' ? 'is-active' : ''}" data-ce-act="setAlign" data-align="right" title="Rata kanan">Kanan</button>
        </div>
        <button type="button" class="ce-tb-btn" data-ce-act="centerHoriz" title="Tengahkan di halaman (X=420.96 pt)">Tengahkan</button>
        <div class="ce-tb-swatches" aria-label="Warna teks">
          ${CORPORATE_SWATCHES.map((hex) => `
            <button type="button" class="ce-swatch ${cfg.color === hex ? 'is-active' : ''}" data-ce-act="setColor" data-color="${hex}" style="background:${hex};" title="${hex}" aria-label="Warna ${hex}"></button>
          `).join('')}
          <input type="color" class="ce-color-picker" data-ce-prop="color" value="${cfg.color}" title="Pilih warna kustom" aria-label="Pilih warna kustom">
        </div>
        <button type="button" class="ce-tb-btn ${vis ? 'is-active' : ''}" data-ce-act="toggleVisible" data-key="${key}" title="Tampilkan atau sembunyikan elemen">${vis ? 'Tampil' : 'Tersembunyi'}</button>
      `;
    } else if (meta && meta.kind === 'signer') {
      const cfg = st.layout.signer;
      const vis = isLayerVisible(st.layout, 'signer');
      leftHtml = `
        <span class="ce-tb-label">${esc(meta.label)}</span>
        <div class="ce-tb-group" aria-label="Ukuran nama penandatangan">
          <button type="button" class="ce-tb-btn" data-ce-act="stepSize" data-delta="-1" title="Perkecil font nama">-</button>
          <input type="number" class="ce-tb-num" data-ce-prop="size_nama" min="6" max="72" step="0.5" value="${cfg.size_nama}" aria-label="Ukuran font nama">
          <button type="button" class="ce-tb-btn" data-ce-act="stepSize" data-delta="1" title="Perbesar font nama">+</button>
        </div>
        <div class="ce-tb-group">
          <button type="button" class="ce-tb-btn ${cfg.bold ? 'is-active' : ''}" data-ce-act="toggleBold" title="Tebal nama"><b>B</b></button>
          <button type="button" class="ce-tb-btn ${cfg.italic ? 'is-active' : ''}" data-ce-act="toggleItalic" title="Miring nama"><i>I</i></button>
        </div>
        <div class="ce-tb-group">
          <button type="button" class="ce-tb-btn ${cfg.align === 'left' ? 'is-active' : ''}" data-ce-act="setAlign" data-align="left">Kiri</button>
          <button type="button" class="ce-tb-btn ${cfg.align === 'center' ? 'is-active' : ''}" data-ce-act="setAlign" data-align="center">Tengah</button>
          <button type="button" class="ce-tb-btn ${cfg.align === 'right' ? 'is-active' : ''}" data-ce-act="setAlign" data-align="right">Kanan</button>
        </div>
        <button type="button" class="ce-tb-btn" data-ce-act="centerHoriz" title="Tengahkan blok penandatangan">Tengahkan</button>
        <div class="ce-tb-swatches">
          ${CORPORATE_SWATCHES.slice(0, 6).map((hex) => `
            <button type="button" class="ce-swatch ${cfg.color === hex ? 'is-active' : ''}" data-ce-act="setColor" data-color="${hex}" style="background:${hex};" title="${hex}"></button>
          `).join('')}
          <input type="color" class="ce-color-picker" data-ce-prop="color" value="${cfg.color}" title="Warna teks">
        </div>
        <button type="button" class="ce-tb-btn ${vis ? 'is-active' : ''}" data-ce-act="toggleVisible" data-key="signer">${vis ? 'Tampil' : 'Tersembunyi'}</button>
      `;
    } else if (meta && meta.kind === 'image') {
      const sigImg = st.layout.signature_image;
      const vis = isLayerVisible(st.layout, 'signature_image');
      leftHtml = `
        <span class="ce-tb-label">${esc(meta.label)}</span>
        <button type="button" class="ce-tb-btn" data-ce-act="pickSigFile" title="Unggah gambar TTD (.png/.jpg/.webp)">Unggah TTD</button>
        <button type="button" class="ce-tb-btn" data-ce-act="removeSigFile" ${st.idDokumenTtd ? '' : 'disabled'} title="Hapus TTD dari template">Hapus TTD</button>
        <button type="button" class="ce-tb-btn" data-ce-act="centerSigAboveSigner" title="Tengahkan tepat di atas nama penandatangan">Tengahkan di Atas Penandatangan</button>
        <button type="button" class="ce-tb-btn ${sigImg.keep_aspect ? 'is-active' : ''}" data-ce-act="toggleSigKeepAspect" title="Pertahankan rasio aspek saat resize">Jaga Rasio</button>
        <button type="button" class="ce-tb-btn ${vis ? 'is-active' : ''}" data-ce-act="toggleVisible" data-key="signature_image">${vis ? 'Tampil' : 'Tersembunyi'}</button>
      `;
    } else if (meta && meta.kind === 'qr') {
      const qr = st.layout.qr_code;
      const vis = isLayerVisible(st.layout, 'qr_code');
      leftHtml = `
        <span class="ce-tb-label">${esc(meta.label)}</span>
        <label class="ce-tb-range-wrap">
          <span>Ukuran</span>
          <input type="range" class="ce-tb-range" data-ce-prop="qr_size" min="24" max="220" step="1" value="${qr.size}">
          <span class="ce-tb-mono">${Math.round(qr.size)} pt</span>
        </label>
        <button type="button" class="ce-tb-btn ${qr.with_logo ? 'is-active' : ''}" data-ce-act="toggleQrLogo">Logo TDC</button>
        <button type="button" class="ce-tb-btn ${qr.show_caption ? 'is-active' : ''}" data-ce-act="toggleQrCaption">Caption</button>
        <button type="button" class="ce-tb-btn ${vis ? 'is-active' : ''}" data-ce-act="toggleVisible" data-key="qr_code">${vis ? 'Tampil' : 'Tersembunyi'}</button>
      `;
    } else if (meta && meta.kind === 'rect') {
      const r = st.layout[key];
      const vis = isLayerVisible(st.layout, key);
      const w = roundPt(r.x2 - r.x1, 1);
      const h = roundPt(r.y2 - r.y1, 1);
      leftHtml = `
        <span class="ce-tb-label">${esc(meta.label)}</span>
        <span class="ce-tb-mono">Ukuran: ${w} × ${h} pt</span>
        <button type="button" class="ce-tb-btn ${vis ? 'is-active' : ''}" data-ce-act="toggleVisible" data-key="${key}">${vis ? 'Kotak Penutup Aktif' : 'Nonaktif'}</button>
        <button type="button" class="ce-tb-btn" data-ce-act="resetRectSize" data-key="${key}">Reset Ukuran</button>
      `;
    }

    bar.innerHTML = `
      <div class="ce-tb-left">${leftHtml}</div>
      <div class="ce-tb-right">
        <button type="button" class="ce-tb-btn" data-ce-act="undo" ${history.canUndo() ? '' : 'disabled'} title="Urungkan (Ctrl+Z)">Urungkan</button>
        <button type="button" class="ce-tb-btn" data-ce-act="redo" ${history.canRedo() ? '' : 'disabled'} title="Ulangi (Ctrl+Y)">Ulangi</button>
        <button type="button" class="ce-tb-btn ${st.sampleMode === 'long' ? 'is-active' : ''}" data-ce-act="toggleSample" title="Uji ketahanan teks pendek vs panjang">Sampel: ${st.sampleMode === 'long' ? 'Panjang' : 'Normal'}</button>
        <button type="button" class="ce-tb-btn ${st.showGuides ? 'is-active' : ''}" data-ce-act="toggleGuides">Garis Bantu</button>
        <select class="ce-tb-select" data-ce-prop="zoom" aria-label="Zoom kanvas">
          <option value="fit" ${st.zoom === 'fit' ? 'selected' : ''}>Pas Layar</option>
          <option value="0.75" ${st.zoom === '0.75' ? 'selected' : ''}>75%</option>
          <option value="1" ${st.zoom === '1' ? 'selected' : ''}>100%</option>
          <option value="1.25" ${st.zoom === '1.25' ? 'selected' : ''}>125%</option>
        </select>
      </div>
    `;
  };

  const renderGuides = () => {
    const staticEl = qRole('staticGuides');
    if (staticEl) staticEl.hidden = !st.showGuides;
    const snapEl = qRole('snapGuides');
    if (!snapEl) return;
    snapEl.innerHTML = (st.activeGuides || []).map((g) => {
      if (g.orientation === 'v') {
        const pct = (g.pos / PAGE_W_PT) * 100;
        return `<div class="ce-snap-line-v is-${g.kind}" style="left:${pct}%;"></div>`;
      }
      const pct = (g.pos / PAGE_H_PT) * 100;
      return `<div class="ce-snap-line-h is-${g.kind}" style="top:${pct}%;"></div>`;
    }).join('');
  };

  const renderCanvasLayers = () => {
    const host = qRole('layersHost');
    if (!host) return;
    updateStageDimensions();
    const scale = st.stageWidthPx / PAGE_W_PT;
    const sample = SAMPLE_PRESETS[st.sampleMode] || SAMPLE_PRESETS.normal;
    const l = st.layout;
    const pieces = [];

    // 1. Kotak penutup latar (di bawah layer teks)
    for (const rKey of ['cover_nomor_rect', 'cover_rect']) {
      if (!isLayerVisible(l, rKey)) continue;
      const r = l[rKey];
      const leftPct = (r.x1 / PAGE_W_PT) * 100;
      const topPct = (r.y1 / PAGE_H_PT) * 100;
      const wPct = ((r.x2 - r.x1) / PAGE_W_PT) * 100;
      const hPct = ((r.y2 - r.y1) / PAGE_H_PT) * 100;
      const selCls = st.selectedKey === rKey ? 'is-selected' : '';
      pieces.push(`
        <div class="ce-layer ce-layer-rect ${selCls}" data-ce-layer="${rKey}" style="left:${leftPct}%;top:${topPct}%;width:${wPct}%;height:${hPct}%;">
          <span class="ce-rect-tag">${rKey === 'cover_nomor_rect' ? 'Tutup Nomor' : 'Tutup TTD'}</span>
          <span class="ce-resize-handle is-nw" data-ce-resize="nw" data-ce-layer="${rKey}"></span>
          <span class="ce-resize-handle is-ne" data-ce-resize="ne" data-ce-layer="${rKey}"></span>
          <span class="ce-resize-handle is-sw" data-ce-resize="sw" data-ce-layer="${rKey}"></span>
          <span class="ce-resize-handle is-se" data-ce-resize="se" data-ce-layer="${rKey}"></span>
        </div>
      `);
    }

    // 2. 11 layer teks
    for (const meta of LAYER_META) {
      if (meta.kind !== 'text') continue;
      const key = meta.key;
      const cfg = l[key];
      const vis = isLayerVisible(l, key);
      if (!vis) continue;
      const leftPct = (cfg.x / PAGE_W_PT) * 100;
      const topPct = (cfg.y / PAGE_H_PT) * 100;
      const align = cfg.align || 'center';
      const tx = align === 'center' ? '-50%' : (align === 'right' ? '-100%' : '0%');
      const fontPx = Math.max(7, cfg.size * scale);
      const selCls = st.selectedKey === key ? 'is-selected' : '';
      const editableCls = meta.editableText ? 'is-editable' : '';
      const textVal = getSampleText(key);

      let inner = `<span class="ce-text-span">${esc(textVal)}</span>`;
      if (st.editingTextKey === key) {
        inner = `<input type="text" class="ce-inline-edit" data-ce-inline="${key}" value="${esc(cfg.text || textVal)}" style="font-size:${fontPx}px;font-weight:${cfg.bold ? 700 : 400};font-style:${cfg.italic ? 'italic' : 'normal'};color:${cfg.color};">`;
      }

      pieces.push(`
        <div class="ce-layer ce-layer-text ${selCls} ${editableCls}" data-ce-layer="${key}"
          style="left:${leftPct}%;top:${topPct}%;transform:translate(${tx},-82%);font-size:${fontPx}px;font-weight:${cfg.bold ? 700 : 400};font-style:${cfg.italic ? 'italic' : 'normal'};color:${cfg.color};text-align:${align};"
          title="${esc(meta.label)}${meta.editableText ? ' (Double-click untuk ubah teks)' : ''}">
          ${inner}
        </div>
      `);
    }

    // 3. Blok Penandatangan (grup terpadu)
    if (isLayerVisible(l, 'signer')) {
      const sig = l.signer;
      const leftPct = (sig.x / PAGE_W_PT) * 100;
      const topPct = (sig.y_nama / PAGE_H_PT) * 100;
      const align = sig.align || 'center';
      const tx = align === 'center' ? '-50%' : (align === 'right' ? '-100%' : '0%');
      const namaPx = Math.max(7, sig.size_nama * scale);
      const jabPx = Math.max(6, sig.size_jabatan * scale);
      const unitPx = Math.max(6, sig.size_unit * scale);
      const jabOffsetPx = (sig.y_jabatan - sig.y_nama) * scale;
      const unitOffsetPx = (sig.y_unit - sig.y_nama) * scale;
      const selCls = st.selectedKey === 'signer' ? 'is-selected' : '';

      pieces.push(`
        <div class="ce-layer ce-layer-signer ${selCls}" data-ce-layer="signer"
          style="left:${leftPct}%;top:${topPct}%;transform:translate(${tx},-75%);text-align:${align};color:${sig.color};">
          <div class="ce-signer-name" style="font-size:${namaPx}px;font-weight:${sig.bold ? 700 : 400};font-style:${sig.italic ? 'italic' : 'normal'};">${esc(sample.signer_nama)}</div>
          <div class="ce-signer-line"></div>
          <div class="ce-signer-jab" style="font-size:${jabPx}px;margin-top:${Math.max(2, jabOffsetPx - namaPx * 0.9)}px;">${esc(sample.signer_jabatan)}</div>
          <div class="ce-signer-unit" style="font-size:${unitPx}px;margin-top:${Math.max(1, unitOffsetPx - jabOffsetPx - jabPx * 0.95)}px;">${esc(sample.signer_unit)}</div>
        </div>
      `);
    }

    // 3B. Tanda Tangan Digital (Layer Ke-15 — signature_image)
    if (isLayerVisible(l, 'signature_image')) {
      const sigImg = l.signature_image;
      const leftPct = (sigImg.x / PAGE_W_PT) * 100;
      const topPct = (sigImg.y / PAGE_H_PT) * 100;
      const wPct = (sigImg.width / PAGE_W_PT) * 100;
      const hPct = (sigImg.height / PAGE_H_PT) * 100;
      const selCls = st.selectedKey === 'signature_image' ? 'is-selected' : '';
      const innerSig = st.sigBlobUrl
        ? `<img class="ce-sig-img" src="${st.sigBlobUrl}" alt="Tanda Tangan Digital" draggable="false">`
        : `<div class="ce-sig-placeholder"><span>TTD Digital</span><small>Klik Unggah TTD</small></div>`;
      pieces.push(`
        <div class="ce-layer ce-layer-sig ${selCls}" data-ce-layer="signature_image"
          style="left:${leftPct}%;top:${topPct}%;width:${wPct}%;height:${hPct}%;"
          title="Tanda Tangan Digital (Drag untuk geser, tarik sudut untuk ubah ukuran)">
          ${innerSig}
          <span class="ce-resize-handle is-nw" data-ce-resize="nw" data-ce-layer="signature_image"></span>
          <span class="ce-resize-handle is-ne" data-ce-resize="ne" data-ce-layer="signature_image"></span>
          <span class="ce-resize-handle is-sw" data-ce-resize="sw" data-ce-layer="signature_image"></span>
          <span class="ce-resize-handle is-se" data-ce-resize="se" data-ce-layer="signature_image"></span>
        </div>
      `);
    }

    // 4. QR Code Verifikasi + resize handle 4 sudut
    if (isLayerVisible(l, 'qr_code')) {
      const qr = l.qr_code;
      const leftPct = (qr.x / PAGE_W_PT) * 100;
      const topPct = (qr.y / PAGE_H_PT) * 100;
      const wPct = (qr.size / PAGE_W_PT) * 100;
      const hPct = (qr.size / PAGE_H_PT) * 100;
      const capPx = Math.max(6, (qr.caption_size || 6.8) * scale);
      const selCls = st.selectedKey === 'qr_code' ? 'is-selected' : '';
      let capHtml = '';
      if (qr.show_caption) {
        if (st.editingTextKey === 'qr_code') {
          capHtml = `<input type="text" class="ce-inline-edit ce-qr-caption-edit" data-ce-inline="qr_code" value="${esc(qr.caption || 'Scan Verifikasi')}" style="font-size:${capPx}px;">`;
        } else {
          capHtml = `<div class="ce-qr-caption" style="font-size:${capPx}px;">${esc(qr.caption || 'Scan Verifikasi')}</div>`;
        }
      }

      pieces.push(`
        <div class="ce-layer ce-layer-qr ${selCls}" data-ce-layer="qr_code"
          style="left:${leftPct}%;top:${topPct}%;width:${wPct}%;height:${hPct}%;"
          title="QR Code Verifikasi (Drag untuk geser, tarik sudut untuk ubah ukuran, double-click label untuk ubah)">
          <div class="ce-qr-box">${renderQrPlaceholderSvg(qr.with_logo)}</div>
          ${capHtml}
          <span class="ce-resize-handle is-nw" data-ce-resize="nw" data-ce-layer="qr_code"></span>
          <span class="ce-resize-handle is-ne" data-ce-resize="ne" data-ce-layer="qr_code"></span>
          <span class="ce-resize-handle is-sw" data-ce-resize="sw" data-ce-layer="qr_code"></span>
          <span class="ce-resize-handle is-se" data-ce-resize="se" data-ce-layer="qr_code"></span>
        </div>
      `);
    }

    host.innerHTML = pieces.join('');
    renderGuides();

    if (st.editingTextKey) {
      const inlineInp = host.querySelector(`[data-ce-inline="${st.editingTextKey}"]`);
      if (inlineInp) {
        inlineInp.focus();
        inlineInp.select();
      }
    }
  };

  const renderInspector = () => {
    const listEl = qRole('layerList');
    if (listEl) {
      listEl.innerHTML = LAYER_META.map((meta) => {
        const active = st.selectedKey === meta.key;
        const vis = isLayerVisible(st.layout, meta.key);
        return `
          <div class="ce-layer-row ${active ? 'is-selected' : ''} ${vis ? '' : 'is-hidden-layer'}" data-ce-select="${meta.key}">
            <button type="button" class="ce-layer-pick" data-ce-act="selectLayer" data-key="${meta.key}">${esc(meta.label)}</button>
            <button type="button" class="ce-layer-eye" data-ce-act="toggleVisible" data-key="${meta.key}" title="${vis ? 'Sembunyikan' : 'Tampilkan'}" aria-label="${vis ? 'Sembunyikan' : 'Tampilkan'} ${esc(meta.label)}">${vis ? ICON.eye : ICON.eyeOff}</button>
          </div>
        `;
      }).join('');
    }

    const propsEl = qRole('propsPanel');
    if (!propsEl) return;
    const key = st.selectedKey;
    const meta = key ? getLayerMeta(key) : null;
    if (!meta) {
      propsEl.innerHTML = '<div class="ce-inspector-empty">Pilih salah satu elemen untuk menyunting properti detailnya.</div>';
      return;
    }

    const l = st.layout;
    let extraHtml = '';
    let exactHtml = '';

    if (meta.kind === 'text') {
      const c = l[key];
      if (meta.editableText) {
        extraHtml += `
          <label class="ce-prop-field">
            <span>Teks Statis</span>
            <input type="text" class="adj-input" data-ce-prop="text" maxlength="200" value="${esc(c.text || '')}">
          </label>
        `;
      }
      if (key === 'nomor') {
        extraHtml += `
          <label class="adj-check-label" style="margin-top:6px;">
            <input type="checkbox" class="adj-input" data-ce-prop="cover_nomor_box" ${l.cover_nomor_box ? 'checked' : ''}>
            <span>Tutup nomor lama dengan kotak putih</span>
          </label>
        `;
      }
      exactHtml = `
        <div class="ce-coord-grid">
          <label class="ce-prop-field"><span>X (pt)</span><input type="number" class="adj-input" data-ce-prop="x" step="0.5" min="0" max="841.92" value="${c.x}"></label>
          <label class="ce-prop-field"><span>Y (pt)</span><input type="number" class="adj-input" data-ce-prop="y" step="0.5" min="0" max="595.32" value="${c.y}"></label>
          <label class="ce-prop-field"><span>Font (pt)</span><input type="number" class="adj-input" data-ce-prop="size" step="0.5" min="6" max="72" value="${c.size}"></label>
        </div>
      `;
    } else if (meta.kind === 'signer') {
      const sig = l.signer;
      extraHtml = `
        <label class="adj-check-label" style="margin-bottom:8px;">
          <input type="checkbox" class="adj-input" data-ce-prop="cover_signer_box" ${l.cover_signer_box ? 'checked' : ''}>
          <span>Tutup latar TTD dengan kotak putih</span>
        </label>
        <label class="ce-prop-field">
          <span>Jarak Baris Tanda Tangan (pt)</span>
          <input type="number" class="adj-input" data-ce-prop="line_gap" step="1" min="6" max="48" value="${sig.line_gap}">
        </label>
      `;
      exactHtml = `
        <div class="ce-coord-grid">
          <label class="ce-prop-field"><span>X Blok (pt)</span><input type="number" class="adj-input" data-ce-prop="signer_x" step="0.5" min="0" max="841.92" value="${sig.x}"></label>
          <label class="ce-prop-field"><span>Y Nama (pt)</span><input type="number" class="adj-input" data-ce-prop="y_nama" step="0.5" min="0" max="595.32" value="${sig.y_nama}"></label>
          <label class="ce-prop-field"><span>Y Jabatan</span><input type="number" class="adj-input" data-ce-prop="y_jabatan" step="0.5" min="0" max="595.32" value="${sig.y_jabatan}"></label>
          <label class="ce-prop-field"><span>Y Unit</span><input type="number" class="adj-input" data-ce-prop="y_unit" step="0.5" min="0" max="595.32" value="${sig.y_unit}"></label>
          <label class="ce-prop-field"><span>Font Nama</span><input type="number" class="adj-input" data-ce-prop="size_nama" step="0.5" min="6" max="72" value="${sig.size_nama}"></label>
          <label class="ce-prop-field"><span>Font Jabatan</span><input type="number" class="adj-input" data-ce-prop="size_jabatan" step="0.5" min="6" max="72" value="${sig.size_jabatan}"></label>
        </div>
      `;
    } else if (meta.kind === 'image') {
      const sigImg = l.signature_image;
      extraHtml = `
        <div class="ce-sig-actions">
          <button type="button" class="btn btn-primary btn-sm" data-ce-act="pickSigFile">Unggah TTD (.png/.jpg)</button>
          <button type="button" class="btn btn-outline btn-sm" data-ce-act="removeSigFile" ${st.idDokumenTtd ? '' : 'disabled'}>Hapus TTD</button>
        </div>
        <button type="button" class="btn btn-outline btn-sm" data-ce-act="centerSigAboveSigner">Tengahkan di Atas Penandatangan</button>
        <label class="adj-check-label" style="margin-top:4px;">
          <input type="checkbox" class="adj-input" data-ce-prop="sig_remove_white_bg" ${st.removeWhiteBg ? 'checked' : ''}>
          <span>Hapus latar putih otomatis saat unggah</span>
        </label>
        <label class="adj-check-label">
          <input type="checkbox" class="adj-input" data-ce-prop="sig_keep_aspect" ${sigImg.keep_aspect ? 'checked' : ''}>
          <span>Jaga rasio aspek (keep_aspect)</span>
        </label>
        <label class="ce-prop-field">
          <span>Lebar (pt): <b data-ce-role="sigWVal">${roundPt(sigImg.width, 1)}</b></span>
          <input type="range" class="ce-tb-range" style="width:100%;" data-ce-prop="sig_width" min="20" max="420" step="1" value="${sigImg.width}">
        </label>
        <label class="ce-prop-field">
          <span>Tinggi (pt): <b data-ce-role="sigHVal">${roundPt(sigImg.height, 1)}</b></span>
          <input type="range" class="ce-tb-range" style="width:100%;" data-ce-prop="sig_height" min="12" max="240" step="1" value="${sigImg.height}">
        </label>
      `;
      exactHtml = `
        <div class="ce-coord-grid">
          <label class="ce-prop-field"><span>X (pt)</span><input type="number" class="adj-input" data-ce-prop="sig_x" step="0.5" min="0" max="841.92" value="${sigImg.x}"></label>
          <label class="ce-prop-field"><span>Y (pt)</span><input type="number" class="adj-input" data-ce-prop="sig_y" step="0.5" min="0" max="595.32" value="${sigImg.y}"></label>
          <label class="ce-prop-field"><span>Lebar (pt)</span><input type="number" class="adj-input" data-ce-prop="sig_width" step="1" min="20" max="420" value="${sigImg.width}"></label>
          <label class="ce-prop-field"><span>Tinggi (pt)</span><input type="number" class="adj-input" data-ce-prop="sig_height" step="1" min="12" max="240" value="${sigImg.height}"></label>
        </div>
      `;
    } else if (meta.kind === 'qr') {
      const qr = l.qr_code;
      extraHtml = `
        <label class="ce-prop-field">
          <span>Label Bawah QR</span>
          <input type="text" class="adj-input" data-ce-prop="qr_caption" maxlength="200" value="${esc(qr.caption || '')}">
        </label>
        <label class="adj-check-label" style="margin-top:6px;">
          <input type="checkbox" class="adj-input" data-ce-prop="qr_with_logo" ${qr.with_logo ? 'checked' : ''}>
          <span>Sematkan Logo TDC di tengah QR</span>
        </label>
        <label class="adj-check-label" style="margin-top:4px;">
          <input type="checkbox" class="adj-input" data-ce-prop="qr_show_caption" ${qr.show_caption ? 'checked' : ''}>
          <span>Tampilkan label teks di bawah QR</span>
        </label>
      `;
      exactHtml = `
        <div class="ce-coord-grid">
          <label class="ce-prop-field"><span>X (pt)</span><input type="number" class="adj-input" data-ce-prop="qr_x" step="0.5" min="0" max="817.92" value="${qr.x}"></label>
          <label class="ce-prop-field"><span>Y (pt)</span><input type="number" class="adj-input" data-ce-prop="qr_y" step="0.5" min="0" max="571.32" value="${qr.y}"></label>
          <label class="ce-prop-field"><span>Ukuran (pt)</span><input type="number" class="adj-input" data-ce-prop="qr_size" step="1" min="24" max="220" value="${qr.size}"></label>
        </div>
      `;
    } else if (meta.kind === 'rect') {
      const r = l[key];
      extraHtml = `
        <label class="adj-check-label">
          <input type="checkbox" class="adj-input" data-ce-prop="${key === 'cover_nomor_rect' ? 'cover_nomor_box' : 'cover_signer_box'}" ${isLayerVisible(l, key) ? 'checked' : ''}>
          <span>Aktifkan kotak putih penutup</span>
        </label>
      `;
      exactHtml = `
        <div class="ce-coord-grid">
          <label class="ce-prop-field"><span>X1 (pt)</span><input type="number" class="adj-input" data-ce-prop="rect_x1" step="0.5" min="0" max="841.92" value="${r.x1}"></label>
          <label class="ce-prop-field"><span>Y1 (pt)</span><input type="number" class="adj-input" data-ce-prop="rect_y1" step="0.5" min="0" max="595.32" value="${r.y1}"></label>
          <label class="ce-prop-field"><span>X2 (pt)</span><input type="number" class="adj-input" data-ce-prop="rect_x2" step="0.5" min="0" max="841.92" value="${r.x2}"></label>
          <label class="ce-prop-field"><span>Y2 (pt)</span><input type="number" class="adj-input" data-ce-prop="rect_y2" step="0.5" min="0" max="595.32" value="${r.y2}"></label>
        </div>
      `;
    }

    propsEl.innerHTML = `
      <div class="ce-inspector-head">${esc(meta.label)}</div>
      <div class="ce-props-body">${extraHtml}</div>
      <details class="ce-coord-details">
        <summary>Koordinat Eksak (pt)</summary>
        ${exactHtml}
      </details>
    `;
  };

  const renderAll = () => {
    renderToolbar();
    renderCanvasLayers();
    renderInspector();
  };

  const loadPdfPreview = async () => {
    const statusEl = qRole('pdfStatus');
    const iframe = qRole('pdfIframe');
    if (statusEl) statusEl.innerHTML = '<span class="il-spinner" style="width:11px;height:11px;"></span><span>Merender PDF asli via PyMuPDF...</span>';
    try {
      const res = await api.post(
        `/api/sertifikat-eksternal/template-desain/${tplId}/preview-pdf`,
        { layout: st.layout, id_dokumen_ttd: st.idDokumenTtd || null },
        { raw: true }
      );
      const blob = await res.blob();
      if (st.pdfBlobUrl) URL.revokeObjectURL(st.pdfBlobUrl);
      st.pdfBlobUrl = URL.createObjectURL(blob);
      if (iframe) iframe.src = `${st.pdfBlobUrl}#toolbar=0&navpanes=0`;
      if (statusEl) statusEl.innerHTML = `${ICON.checkCircle}<span>Pratinjau PDF asli terbaru (A4 Landscape)</span>`;
    } catch (err) {
      if (statusEl) statusEl.innerHTML = `${ICON.alertTriangle}<span>Gagal merender PDF: ${esc(err.message)}</span>`;
    }
  };

  const setMode = (nextMode) => {
    st.mode = nextMode === 'pdf' ? 'pdf' : 'visual';
    const desk = qRole('desk');
    const pdfPane = qRole('pdfPane');
    if (desk) desk.hidden = st.mode !== 'visual';
    if (pdfPane) pdfPane.hidden = st.mode !== 'pdf';
    rootEl.querySelectorAll('.ce-mode-btn').forEach((b) => {
      const active = b.dataset.mode === st.mode;
      b.classList.toggle('is-active', active);
      b.setAttribute('aria-selected', active ? 'true' : 'false');
    });
    if (st.mode === 'pdf') {
      loadPdfPreview();
    } else {
      updateStageDimensions();
      renderCanvasLayers();
    }
  };

  const applyUndoRedo = (dir) => {
    const snap = dir === 'undo' ? history.undo() : history.redo();
    if (!snap) return;
    st.layout = snap;
    st.editingTextKey = null;
    markDirty(true);
    renderAll();
    if (st.mode === 'pdf') loadPdfPreview();
  };

  const commitInlineEdit = (inp) => {
    if (!inp || !st.editingTextKey) return;
    const key = st.editingTextKey;
    const val = String(inp.value || '').trim().slice(0, 200);
    st.editingTextKey = null;
    if (key === 'qr_code') {
      st.layout.qr_code.caption = val;
    } else if (val && st.layout[key]) {
      st.layout[key].text = val;
    }
    commitSnapshot();
    renderAll();
  };

  const nudgeSelected = (dx, dy) => {
    const key = st.selectedKey;
    if (!key) return;
    const meta = getLayerMeta(key);
    if (meta.kind === 'text') {
      st.layout[key].x = clampPt(st.layout[key].x + dx, 0, PAGE_W_PT, st.layout[key].x);
      st.layout[key].y = clampPt(st.layout[key].y + dy, 0, PAGE_H_PT, st.layout[key].y);
    } else if (key === 'signer') {
      st.layout.signer.x = clampPt(st.layout.signer.x + dx, 0, PAGE_W_PT, st.layout.signer.x);
      const nextNamaY = clampPt(st.layout.signer.y_nama + dy, 0, PAGE_H_PT - 24, st.layout.signer.y_nama);
      const actualDy = nextNamaY - st.layout.signer.y_nama;
      st.layout.signer.y_nama = nextNamaY;
      st.layout.signer.y_jabatan = clampPt(st.layout.signer.y_jabatan + actualDy, 0, PAGE_H_PT, st.layout.signer.y_jabatan);
      st.layout.signer.y_unit = clampPt(st.layout.signer.y_unit + actualDy, 0, PAGE_H_PT, st.layout.signer.y_unit);
    } else if (key === 'signature_image') {
      const sigImg = st.layout.signature_image;
      sigImg.x = clampPt(sigImg.x + dx, 0, PAGE_W_PT - sigImg.width, sigImg.x);
      sigImg.y = clampPt(sigImg.y + dy, 0, PAGE_H_PT - sigImg.height, sigImg.y);
    } else if (key === 'qr_code') {
      st.layout.qr_code.x = clampPt(st.layout.qr_code.x + dx, 0, PAGE_W_PT - st.layout.qr_code.size, st.layout.qr_code.x);
      st.layout.qr_code.y = clampPt(st.layout.qr_code.y + dy, 0, PAGE_H_PT - st.layout.qr_code.size, st.layout.qr_code.y);
    } else if (meta.kind === 'rect') {
      const r = st.layout[key];
      const w = r.x2 - r.x1;
      const h = r.y2 - r.y1;
      const nx1 = clampPt(r.x1 + dx, 0, PAGE_W_PT - w, r.x1);
      const ny1 = clampPt(r.y1 + dy, 0, PAGE_H_PT - h, r.y1);
      r.x1 = nx1;
      r.x2 = roundPt(nx1 + w, 2);
      r.y1 = ny1;
      r.y2 = roundPt(ny1 + h, 2);
    }
    commitSnapshot();
    renderAll();
  };

  const loadSignatureBlob = async (sigId) => {
    if (st.sigBlobUrl && String(st.sigBlobUrl).startsWith('blob:')) {
      URL.revokeObjectURL(st.sigBlobUrl);
    }
    st.sigBlobUrl = null;
    if (!sigId) return;
    try {
      const blob = await api.blob(`/api/sertifikat-eksternal/signature/${Number(sigId)}/image`);
      if (!rootEl.isConnected) return;
      st.sigBlobUrl = URL.createObjectURL(blob);
      renderCanvasLayers();
    } catch (_) {}
  };
  if (st.idDokumenTtd) {
    loadSignatureBlob(st.idDokumenTtd);
  }

  const sigFileInput = qRole('sigFileInput');
  if (sigFileInput) {
    sigFileInput.addEventListener('change', async () => {
      const f = sigFileInput.files && sigFileInput.files[0];
      if (!f) return;
      try {
        toast.info('Mengunggah dan memproses gambar tanda tangan digital...', 'Unggah TTD');
        const uploadFile = await downscaleSignatureFile(f, 1000);
        const fd = new FormData();
        fd.append('file', uploadFile);
        fd.append('remove_white_bg', st.removeWhiteBg ? 'true' : 'false');
        const res = await api.upload(`/api/sertifikat-eksternal/template-desain/${tplId}/signature`, fd);
        const resData = res?.data || {};
        const newSigId = resData.id_dokumen_ttd || null;
        st.idDokumenTtd = newSigId;
        st.layout.signature_image.visible = true;
        const previewDataUrl = resData.preview_data_url || '';
        if (previewDataUrl) {
          if (st.sigBlobUrl && String(st.sigBlobUrl).startsWith('blob:')) {
            URL.revokeObjectURL(st.sigBlobUrl);
          }
          st.sigBlobUrl = previewDataUrl;
        } else {
          await loadSignatureBlob(newSigId);
        }
        renderAll();
        Promise.resolve(onSaved()).catch(() => {});
        if (st.mode === 'pdf') loadPdfPreview();
        const kbInfo = resData.ukuran_bytes ? ` (${(Number(resData.ukuran_bytes) / 1024).toFixed(1)} KB)` : '';
        toast.ok(`Tanda tangan digital berhasil ditautkan ke template${kbInfo}.`, 'TTD Digital Aktif');
      } catch (err) {
        toast.err(err.message || 'Gagal mengunggah gambar tanda tangan.', 'Gagal Unggah TTD');
      } finally {
        sigFileInput.value = '';
      }
    });
  }

  // --- Muat gambar latar template ---
  const bgImg = qRole('bgImg');
  api.blob(`/api/sertifikat-eksternal/template-desain/${tplId}/preview-image?t=${Date.now()}`)
    .then((blob) => {
      if (!rootEl.isConnected) return;
      st.bgBlobUrl = URL.createObjectURL(blob);
      if (bgImg) bgImg.src = st.bgBlobUrl;
    })
    .catch(() => {
      toast.err('Gambar latar template gagal dimuat ke kanvas.', 'Pratinjau Latar');
    });

  if (typeof ResizeObserver !== 'undefined' && deskEl) {
    resizeObserver = new ResizeObserver(() => {
      if (st.mode === 'visual') renderCanvasLayers();
    });
    resizeObserver.observe(deskEl);
  }

  // --- Event Listeners (scoped ke studio, zero inline handler) ---
  rootEl.addEventListener('click', async (ev) => {
    const actEl = ev.target.closest('[data-ce-act]');
    if (!actEl) return;
    const act = actEl.dataset.ceAct;
    const key = actEl.dataset.key || st.selectedKey;
    const meta = key ? getLayerMeta(key) : null;

    if (act === 'setMode') {
      setMode(actEl.dataset.mode);
    } else if (act === 'refreshPdf') {
      loadPdfPreview();
    } else if (act === 'selectLayer') {
      st.selectedKey = key;
      st.editingTextKey = null;
      renderAll();
    } else if (act === 'toggleVisible') {
      setLayerVisible(st.layout, key, !isLayerVisible(st.layout, key));
      st.selectedKey = key;
      commitSnapshot();
      renderAll();
    } else if (act === 'stepSize') {
      const delta = Number(actEl.dataset.delta || 0);
      if (meta?.kind === 'text') {
        st.layout[key].size = clampPt(st.layout[key].size + delta, 6, 72, st.layout[key].size);
      } else if (key === 'signer') {
        st.layout.signer.size_nama = clampPt(st.layout.signer.size_nama + delta, 6, 72, st.layout.signer.size_nama);
      }
      commitSnapshot();
      renderAll();
    } else if (act === 'toggleBold') {
      if (meta?.kind === 'text') st.layout[key].bold = !st.layout[key].bold;
      else if (key === 'signer') st.layout.signer.bold = !st.layout.signer.bold;
      commitSnapshot();
      renderAll();
    } else if (act === 'toggleItalic') {
      if (meta?.kind === 'text') st.layout[key].italic = !st.layout[key].italic;
      else if (key === 'signer') st.layout.signer.italic = !st.layout.signer.italic;
      commitSnapshot();
      renderAll();
    } else if (act === 'setAlign') {
      const al = actEl.dataset.align || 'center';
      if (meta?.kind === 'text') st.layout[key].align = al;
      else if (key === 'signer') st.layout.signer.align = al;
      commitSnapshot();
      renderAll();
    } else if (act === 'centerHoriz') {
      if (meta?.kind === 'text') {
        st.layout[key].x = roundPt(PAGE_W_PT / 2, 2);
        st.layout[key].align = 'center';
      } else if (key === 'signer') {
        st.layout.signer.x = roundPt(PAGE_W_PT / 2, 2);
        st.layout.signer.align = 'center';
      }
      commitSnapshot();
      renderAll();
    } else if (act === 'setColor') {
      const col = actEl.dataset.color || '#0A2652';
      if (meta?.kind === 'text') st.layout[key].color = col;
      else if (key === 'signer') st.layout.signer.color = col;
      commitSnapshot();
      renderAll();
    } else if (act === 'pickSigFile') {
      const inp = qRole('sigFileInput');
      if (inp) inp.click();
    } else if (act === 'removeSigFile') {
      if (!st.idDokumenTtd) return;
      try {
        await api.del(`/api/sertifikat-eksternal/template-desain/${tplId}/signature`);
        st.idDokumenTtd = null;
        await loadSignatureBlob(null);
        renderAll();
        await onSaved();
        if (st.mode === 'pdf') loadPdfPreview();
        toast.ok('Tanda tangan digital dilepaskan dari template.', 'TTD Dihapus');
      } catch (err) {
        toast.err(err.message || 'Gagal menghapus tanda tangan template.', 'Gagal Hapus TTD');
      }
    } else if (act === 'centerSigAboveSigner') {
      const sigImg = st.layout.signature_image;
      const targetCx = st.layout.signer?.x ?? 420.96;
      const targetY = clampPt((st.layout.signer?.y_nama ?? 476.0) - sigImg.height - 16, 0, PAGE_H_PT - sigImg.height, 412.0);
      sigImg.x = clampPt(targetCx - sigImg.width / 2, 0, PAGE_W_PT - sigImg.width, 365.96);
      sigImg.y = targetY;
      commitSnapshot();
      renderAll();
    } else if (act === 'toggleSigKeepAspect') {
      st.layout.signature_image.keep_aspect = !st.layout.signature_image.keep_aspect;
      commitSnapshot();
      renderAll();
    } else if (act === 'toggleQrLogo') {
      st.layout.qr_code.with_logo = !st.layout.qr_code.with_logo;
      st.layout.qr_with_logo = st.layout.qr_code.with_logo;
      commitSnapshot();
      renderAll();
    } else if (act === 'toggleQrCaption') {
      st.layout.qr_code.show_caption = !st.layout.qr_code.show_caption;
      commitSnapshot();
      renderAll();
    } else if (act === 'resetRectSize') {
      const def = cloneLayout(DEFAULT_V2_LAYOUT[key]);
      if (def) {
        st.layout[key] = { ...def, visible: true };
        commitSnapshot();
        renderAll();
      }
    } else if (act === 'undo') {
      applyUndoRedo('undo');
    } else if (act === 'redo') {
      applyUndoRedo('redo');
    } else if (act === 'toggleSample') {
      st.sampleMode = st.sampleMode === 'normal' ? 'long' : 'normal';
      renderAll();
    } else if (act === 'toggleGuides') {
      st.showGuides = !st.showGuides;
      renderToolbar();
      renderGuides();
    } else if (act === 'autoDetect') {
      const btn = qRole('btnAutoDetect');
      const orig = btn ? btn.innerHTML : '';
      if (btn) {
        btn.disabled = true;
        btn.innerHTML = '<span class="btn-spinner" aria-hidden="true"></span><span>Menganalisis...</span>';
      }
      try {
        const gKey = typeof getGeminiKey === 'function' ? String(getGeminiKey() || '').trim() : '';
        const fd = new FormData();
        if (gKey) fd.append('gemini_api_key', gKey);
        const res = await api.upload(`/api/sertifikat-eksternal/template-desain/${tplId}/auto-layout`, fd);
        const detected = normalizeLayoutToV2(res?.data?.layout_config || DEFAULT_V2_LAYOUT);
        st.layout = detected;
        history.push(st.layout);
        markDirty(false);
        renderAll();
        if (st.mode === 'pdf') loadPdfPreview();
        await onSaved();
        toast.ok(res?.data?.ai_message || 'Tata letak otomatis berhasil diterapkan.', res?.data?.ai_used ? 'Gemini AI Vision Selesai' : 'Deteksi Otomatis Selesai');
      } catch (err) {
        toast.err(err.message || 'Deteksi otomatis gagal.', 'Deteksi Otomatis');
      } finally {
        if (btn) {
          btn.disabled = false;
          btn.innerHTML = orig;
        }
      }
    } else if (act === 'resetCorporate') {
      st.layout = cloneLayout(DEFAULT_V2_LAYOUT);
      commitSnapshot();
      renderAll();
      if (st.mode === 'pdf') loadPdfPreview();
      toast.info('Tata letak dikembalikan ke standar korporat. Klik Simpan untuk menerapkan.', 'Reset Standar');
    } else if (act === 'cancelStudio') {
      closeModal();
    } else if (act === 'saveLayout') {
      const btn = qRole('btnSave');
      const orig = btn ? btn.innerHTML : '';
      if (btn) {
        btn.disabled = true;
        btn.innerHTML = '<span class="btn-spinner" aria-hidden="true"></span><span>Menyimpan...</span>';
      }
      try {
        const res = await api.put(`/api/sertifikat-eksternal/template-desain/${tplId}/layout`, st.layout);
        if (res?.data?.layout_config) {
          st.layout = normalizeLayoutToV2(res.data.layout_config);
        }
        markDirty(false);
        renderAll();
        await onSaved();
        toast.ok('Tata letak berhasil disimpan dan disinkronkan ke PDF sertifikat.', 'Berhasil Disimpan');
      } catch (err) {
        toast.err(err.message || 'Gagal menyimpan tata letak.', 'Gagal Menyimpan');
      } finally {
        if (btn) {
          btn.disabled = false;
          btn.innerHTML = orig;
        }
      }
    }
  });

  const handlePropUpdate = (inp, commitToHistory) => {
    const prop = inp.dataset.ceProp;
    if (!prop) return;
    if (prop === 'zoom') {
      st.zoom = inp.value || 'fit';
      updateStageDimensions();
      renderCanvasLayers();
      return;
    }
    const key = st.selectedKey;
    const meta = key ? getLayerMeta(key) : null;
    if (prop === 'size' && meta?.kind === 'text') {
      st.layout[key].size = clampPt(inp.value, 6, 72, st.layout[key].size);
    } else if (prop === 'color' && meta?.kind === 'text') {
      st.layout[key].color = String(inp.value || '#0A2652').toUpperCase();
    } else if (prop === 'color' && key === 'signer') {
      st.layout.signer.color = String(inp.value || '#0A2652').toUpperCase();
    } else if (prop === 'text' && meta?.editableText) {
      st.layout[key].text = String(inp.value || '').slice(0, 200);
    } else if (prop === 'x' && meta?.kind === 'text') {
      st.layout[key].x = clampPt(inp.value, 0, PAGE_W_PT, st.layout[key].x);
    } else if (prop === 'y' && meta?.kind === 'text') {
      st.layout[key].y = clampPt(inp.value, 0, PAGE_H_PT, st.layout[key].y);
    } else if (prop === 'cover_nomor_box') {
      setLayerVisible(st.layout, 'cover_nomor_rect', inp.checked);
    } else if (prop === 'cover_signer_box') {
      setLayerVisible(st.layout, 'cover_rect', inp.checked);
    } else if (prop === 'line_gap') {
      const gap = clampPt(inp.value, 6, 48, st.layout.signer.line_gap);
      st.layout.signer.line_gap = gap;
      st.layout.signer.y_jabatan = clampPt(st.layout.signer.y_nama + gap, 0, PAGE_H_PT, st.layout.signer.y_jabatan);
      st.layout.signer.y_unit = clampPt(st.layout.signer.y_jabatan + Math.max(8, gap - 4), 0, PAGE_H_PT, st.layout.signer.y_unit);
    } else if (prop === 'signer_x') {
      st.layout.signer.x = clampPt(inp.value, 0, PAGE_W_PT, st.layout.signer.x);
    } else if (prop === 'y_nama') {
      st.layout.signer.y_nama = clampPt(inp.value, 0, PAGE_H_PT, st.layout.signer.y_nama);
    } else if (prop === 'y_jabatan') {
      st.layout.signer.y_jabatan = clampPt(inp.value, 0, PAGE_H_PT, st.layout.signer.y_jabatan);
    } else if (prop === 'y_unit') {
      st.layout.signer.y_unit = clampPt(inp.value, 0, PAGE_H_PT, st.layout.signer.y_unit);
    } else if (prop === 'size_nama') {
      st.layout.signer.size_nama = clampPt(inp.value, 6, 72, st.layout.signer.size_nama);
    } else if (prop === 'size_jabatan') {
      st.layout.signer.size_jabatan = clampPt(inp.value, 6, 72, st.layout.signer.size_jabatan);
    } else if (prop === 'sig_remove_white_bg') {
      st.removeWhiteBg = Boolean(inp.checked);
      return;
    } else if (prop === 'sig_keep_aspect') {
      st.layout.signature_image.keep_aspect = Boolean(inp.checked);
    } else if (prop === 'sig_x') {
      const sigImg = st.layout.signature_image;
      sigImg.x = clampPt(inp.value, 0, PAGE_W_PT - sigImg.width, sigImg.x);
    } else if (prop === 'sig_y') {
      const sigImg = st.layout.signature_image;
      sigImg.y = clampPt(inp.value, 0, PAGE_H_PT - sigImg.height, sigImg.y);
    } else if (prop === 'sig_width') {
      const sigImg = st.layout.signature_image;
      const prevW = Math.max(20, sigImg.width);
      const nextW = clampPt(inp.value, 20, 420, prevW);
      if (sigImg.keep_aspect) {
        const ratio = sigImg.height / prevW;
        sigImg.height = clampPt(nextW * ratio, 12, 240, sigImg.height);
      }
      sigImg.width = nextW;
      sigImg.x = clampPt(sigImg.x, 0, PAGE_W_PT - sigImg.width, sigImg.x);
    } else if (prop === 'sig_height') {
      const sigImg = st.layout.signature_image;
      const prevH = Math.max(12, sigImg.height);
      const nextH = clampPt(inp.value, 12, 240, prevH);
      if (sigImg.keep_aspect) {
        const ratio = sigImg.width / prevH;
        sigImg.width = clampPt(nextH * ratio, 20, 420, sigImg.width);
      }
      sigImg.height = nextH;
      sigImg.y = clampPt(sigImg.y, 0, PAGE_H_PT - sigImg.height, sigImg.y);
    } else if (prop === 'qr_size') {
      st.layout.qr_code.size = clampPt(inp.value, 24, 220, st.layout.qr_code.size);
    } else if (prop === 'qr_x') {
      st.layout.qr_code.x = clampPt(inp.value, 0, PAGE_W_PT - 24, st.layout.qr_code.x);
    } else if (prop === 'qr_y') {
      st.layout.qr_code.y = clampPt(inp.value, 0, PAGE_H_PT - 24, st.layout.qr_code.y);
    } else if (prop === 'qr_caption') {
      st.layout.qr_code.caption = String(inp.value || '').slice(0, 200);
    } else if (prop === 'qr_with_logo') {
      st.layout.qr_code.with_logo = Boolean(inp.checked);
      st.layout.qr_with_logo = Boolean(inp.checked);
    } else if (prop === 'qr_show_caption') {
      st.layout.qr_code.show_caption = Boolean(inp.checked);
    } else if (prop === 'rect_x1' && meta?.kind === 'rect') {
      st.layout[key].x1 = clampPt(inp.value, 0, st.layout[key].x2 - 12, st.layout[key].x1);
    } else if (prop === 'rect_y1' && meta?.kind === 'rect') {
      st.layout[key].y1 = clampPt(inp.value, 0, st.layout[key].y2 - 8, st.layout[key].y1);
    } else if (prop === 'rect_x2' && meta?.kind === 'rect') {
      st.layout[key].x2 = clampPt(inp.value, st.layout[key].x1 + 12, PAGE_W_PT, st.layout[key].x2);
    } else if (prop === 'rect_y2' && meta?.kind === 'rect') {
      st.layout[key].y2 = clampPt(inp.value, st.layout[key].y1 + 8, PAGE_H_PT, st.layout[key].y2);
    }

    if (commitToHistory) {
      commitSnapshot();
      renderAll();
    } else {
      markDirty(true);
      renderCanvasLayers();
      if (prop === 'qr_size') {
        const mono = rootEl.querySelector('.ce-toolbar .ce-tb-mono');
        if (mono) mono.textContent = `${Math.round(st.layout.qr_code.size)} pt`;
      } else if (prop === 'sig_width' || prop === 'sig_height') {
        const wEl = qRole('sigWVal');
        const hEl = qRole('sigHVal');
        if (wEl) wEl.textContent = String(roundPt(st.layout.signature_image.width, 1));
        if (hEl) hEl.textContent = String(roundPt(st.layout.signature_image.height, 1));
      }
    }
  };

  rootEl.addEventListener('input', (ev) => {
    const inp = ev.target.closest('[data-ce-prop]');
    if (inp) handlePropUpdate(inp, false);
  });

  rootEl.addEventListener('change', (ev) => {
    const inp = ev.target.closest('[data-ce-prop]');
    if (inp) handlePropUpdate(inp, true);
  });

  rootEl.addEventListener('dblclick', (ev) => {
    const layerEl = ev.target.closest('[data-ce-layer]');
    if (!layerEl) return;
    const key = layerEl.dataset.ceLayer;
    const meta = getLayerMeta(key);
    if (!meta?.editableText) return;
    st.selectedKey = key;
    st.editingTextKey = key;
    renderAll();
  });

  rootEl.addEventListener('focusout', (ev) => {
    const inlineInp = ev.target.closest('[data-ce-inline]');
    if (inlineInp) commitInlineEdit(inlineInp);
  });

  rootEl.addEventListener('keydown', (ev) => {
    const inlineInp = ev.target.closest('[data-ce-inline]');
    if (!inlineInp) return;
    if (ev.key === 'Enter') {
      ev.preventDefault();
      commitInlineEdit(inlineInp);
    } else if (ev.key === 'Escape') {
      ev.preventDefault();
      ev.stopPropagation();
      st.editingTextKey = null;
      renderAll();
    }
  });

  // --- Pointer Drag & Resize ---
  rootEl.addEventListener('pointerdown', (ev) => {
    if (ev.button !== 0) return;
    if (ev.target.closest('[data-ce-inline]')) return;
    const resizeEl = ev.target.closest('[data-ce-resize]');
    const layerEl = ev.target.closest('[data-ce-layer]');
    if (!layerEl) {
      if (ev.target === stageEl || ev.target === bgImg) {
        st.selectedKey = null;
        renderAll();
      }
      return;
    }

    ev.preventDefault();
    const key = layerEl.dataset.ceLayer;
    st.selectedKey = key;
    renderToolbar();
    renderInspector();

    const rect = stageEl.getBoundingClientRect();
    const scalePtPerPx = PAGE_W_PT / Math.max(100, rect.width);

    if (resizeEl) {
      const corner = resizeEl.dataset.ceResize;
      const startBox = key === 'qr_code'
        ? { x: st.layout.qr_code.x, y: st.layout.qr_code.y, size: st.layout.qr_code.size }
        : (key === 'signature_image'
          ? { ...st.layout.signature_image }
          : { ...st.layout[key] });
      st.dragState = {
        mode: 'resize',
        key,
        corner,
        pointerId: ev.pointerId,
        startClientX: ev.clientX,
        startClientY: ev.clientY,
        scalePtPerPx,
        startBox,
        moved: false,
      };
      layerEl.setPointerCapture?.(ev.pointerId);
      return;
    }

    const meta = getLayerMeta(key);
    let startPos;
    if (meta.kind === 'text') {
      startPos = { x: st.layout[key].x, y: st.layout[key].y };
    } else if (key === 'signer') {
      startPos = {
        x: st.layout.signer.x,
        y: st.layout.signer.y_nama,
        dyJab: st.layout.signer.y_jabatan - st.layout.signer.y_nama,
        dyUnit: st.layout.signer.y_unit - st.layout.signer.y_nama,
      };
    } else if (key === 'signature_image') {
      startPos = {
        x: st.layout.signature_image.x,
        y: st.layout.signature_image.y,
        width: st.layout.signature_image.width,
        height: st.layout.signature_image.height,
      };
    } else if (key === 'qr_code') {
      startPos = { x: st.layout.qr_code.x, y: st.layout.qr_code.y };
    } else {
      startPos = {
        x: st.layout[key].x1,
        y: st.layout[key].y1,
        w: st.layout[key].x2 - st.layout[key].x1,
        h: st.layout[key].y2 - st.layout[key].y1,
      };
    }

    st.dragState = {
      mode: 'move',
      key,
      pointerId: ev.pointerId,
      startClientX: ev.clientX,
      startClientY: ev.clientY,
      scalePtPerPx,
      startPos,
      snapItems: getAllSnapItems(st.layout),
      moved: false,
    };
    layerEl.setPointerCapture?.(ev.pointerId);
    renderCanvasLayers();
  });

  rootEl.addEventListener('pointermove', (ev) => {
    const ds = st.dragState;
    if (!ds) return;
    const dxPt = (ev.clientX - ds.startClientX) * ds.scalePtPerPx;
    const dyPt = (ev.clientY - ds.startClientY) * ds.scalePtPerPx;
    if (Math.abs(dxPt) > 0.3 || Math.abs(dyPt) > 0.3) ds.moved = true;

    const key = ds.key;
    if (ds.mode === 'move') {
      const targetSnapX = key === 'signature_image'
        ? (ds.startPos.x + ds.startPos.width / 2 + dxPt)
        : (ds.startPos.x + dxPt);
      const snapped = computeSnapPosition({
        key,
        nextX: targetSnapX,
        nextY: ds.startPos.y + dyPt,
        allItems: ds.snapItems,
        disableSnap: ev.altKey,
      });
      st.activeGuides = snapped.guides;
      const meta = getLayerMeta(key);
      if (meta.kind === 'text') {
        st.layout[key].x = clampPt(snapped.x, 0, PAGE_W_PT, ds.startPos.x);
        st.layout[key].y = clampPt(snapped.y, 0, PAGE_H_PT, ds.startPos.y);
      } else if (key === 'signer') {
        const nx = clampPt(snapped.x, 0, PAGE_W_PT, ds.startPos.x);
        const ny = clampPt(snapped.y, 0, PAGE_H_PT - 24, ds.startPos.y);
        st.layout.signer.x = nx;
        st.layout.signer.y_nama = ny;
        st.layout.signer.y_jabatan = clampPt(ny + ds.startPos.dyJab, 0, PAGE_H_PT, ny + 17);
        st.layout.signer.y_unit = clampPt(ny + ds.startPos.dyUnit, 0, PAGE_H_PT, ny + 30);
      } else if (key === 'signature_image') {
        const sigImg = st.layout.signature_image;
        const nextLeft = snapped.x - ds.startPos.width / 2;
        sigImg.x = clampPt(nextLeft, 0, PAGE_W_PT - sigImg.width, ds.startPos.x);
        sigImg.y = clampPt(snapped.y, 0, PAGE_H_PT - sigImg.height, ds.startPos.y);
      } else if (key === 'qr_code') {
        const s = st.layout.qr_code.size;
        st.layout.qr_code.x = clampPt(snapped.x, 0, PAGE_W_PT - s, ds.startPos.x);
        st.layout.qr_code.y = clampPt(snapped.y, 0, PAGE_H_PT - s, ds.startPos.y);
      } else if (meta.kind === 'rect') {
        const nx1 = clampPt(snapped.x, 0, PAGE_W_PT - ds.startPos.w, ds.startPos.x);
        const ny1 = clampPt(snapped.y, 0, PAGE_H_PT - ds.startPos.h, ds.startPos.y);
        st.layout[key].x1 = nx1;
        st.layout[key].y1 = ny1;
        st.layout[key].x2 = roundPt(nx1 + ds.startPos.w, 2);
        st.layout[key].y2 = roundPt(ny1 + ds.startPos.h, 2);
      }
      renderCanvasLayers();
    } else if (ds.mode === 'resize') {
      if (key === 'qr_code') {
        const delta = Math.abs(dxPt) >= Math.abs(dyPt)
          ? (ds.corner.includes('w') ? -dxPt : dxPt)
          : (ds.corner.includes('n') ? -dyPt : dyPt);
        const nextSize = clampPt(ds.startBox.size + delta, 24, 220, ds.startBox.size);
        st.layout.qr_code.size = nextSize;
        if (ds.corner.includes('w')) {
          st.layout.qr_code.x = clampPt(ds.startBox.x + (ds.startBox.size - nextSize), 0, PAGE_W_PT - nextSize, ds.startBox.x);
        }
        if (ds.corner.includes('n')) {
          st.layout.qr_code.y = clampPt(ds.startBox.y + (ds.startBox.size - nextSize), 0, PAGE_H_PT - nextSize, ds.startBox.y);
        }
      } else if (key === 'signature_image') {
        const b = ds.startBox;
        const sigImg = st.layout.signature_image;
        const rawW = ds.corner.includes('w') ? (b.width - dxPt) : (b.width + dxPt);
        const rawH = ds.corner.includes('n') ? (b.height - dyPt) : (b.height + dyPt);
        let nextW = clampPt(rawW, 20, 420, b.width);
        let nextH = clampPt(rawH, 12, 240, b.height);
        if (sigImg.keep_aspect) {
          const aspect = Math.max(0.1, b.width / Math.max(1, b.height));
          if (Math.abs(dxPt) >= Math.abs(dyPt)) {
            nextH = clampPt(nextW / aspect, 12, 240, b.height);
            nextW = clampPt(nextH * aspect, 20, 420, nextW);
          } else {
            nextW = clampPt(nextH * aspect, 20, 420, b.width);
            nextH = clampPt(nextW / aspect, 12, 240, nextH);
          }
        }
        sigImg.width = nextW;
        sigImg.height = nextH;
        sigImg.x = ds.corner.includes('w')
          ? clampPt(b.x + (b.width - nextW), 0, PAGE_W_PT - nextW, b.x)
          : clampPt(b.x, 0, PAGE_W_PT - nextW, b.x);
        sigImg.y = ds.corner.includes('n')
          ? clampPt(b.y + (b.height - nextH), 0, PAGE_H_PT - nextH, b.y)
          : clampPt(b.y, 0, PAGE_H_PT - nextH, b.y);
      } else {
        const r = st.layout[key];
        const b = ds.startBox;
        if (ds.corner.includes('w')) r.x1 = clampPt(b.x1 + dxPt, 0, b.x2 - 16, b.x1);
        if (ds.corner.includes('e')) r.x2 = clampPt(b.x2 + dxPt, b.x1 + 16, PAGE_W_PT, b.x2);
        if (ds.corner.includes('n')) r.y1 = clampPt(b.y1 + dyPt, 0, b.y2 - 10, b.y1);
        if (ds.corner.includes('s')) r.y2 = clampPt(b.y2 + dyPt, b.y1 + 10, PAGE_H_PT, b.y2);
      }
      renderCanvasLayers();
    }
  });

  const endDrag = () => {
    const ds = st.dragState;
    if (!ds) return;
    st.dragState = null;
    st.activeGuides = [];
    if (ds.moved) {
      commitSnapshot();
      renderAll();
    } else {
      renderGuides();
    }
  };
  rootEl.addEventListener('pointerup', endDrag);
  rootEl.addEventListener('pointercancel', endDrag);

  /** Pintasan keyboard Studio: Ctrl/Cmd+Z undo, Ctrl/Cmd+Shift+Z/Y redo, Esc deselect, panah nudge. */
  function onKeyDown(ev) {
    if (!rootEl || !rootEl.isConnected) return;
    if (document.querySelector('.confirm-overlay')) return;
    const activeTag = document.activeElement?.tagName;
    if (activeTag === 'INPUT' || activeTag === 'TEXTAREA' || activeTag === 'SELECT') return;

    if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === 'z') {
      ev.preventDefault();
      applyUndoRedo(ev.shiftKey ? 'redo' : 'undo');
      return;
    }
    if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === 'y') {
      ev.preventDefault();
      applyUndoRedo('redo');
      return;
    }
    if (ev.key === 'Escape' && st.selectedKey) {
      ev.preventDefault();
      ev.stopPropagation();
      st.selectedKey = null;
      renderAll();
      return;
    }
    const step = ev.shiftKey ? 5 : 1;
    if (ev.key === 'ArrowLeft') { ev.preventDefault(); nudgeSelected(-step, 0); }
    else if (ev.key === 'ArrowRight') { ev.preventDefault(); nudgeSelected(step, 0); }
    else if (ev.key === 'ArrowUp') { ev.preventDefault(); nudgeSelected(0, -step); }
    else if (ev.key === 'ArrowDown') { ev.preventDefault(); nudgeSelected(0, step); }
  }
  document.addEventListener('keydown', onKeyDown);

  renderAll();
}
