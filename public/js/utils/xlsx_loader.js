/* ============================================================================
 * KATEGORI        : FRONTEND UTILS - LOADER SHEETJS LOKAL (AIR-GAP)
 * FUNGSI          : Pemuatan malas pustaka SheetJS lokal dengan verifikasi hash
 *                   Subresource Integrity (SRI) tanpa ketergantungan jaringan luar.
 * CARI            : [CARI: loader excel, sheetjs lokal, sri xlsx, ensureXlsx]
 * TITIK UBAH UTAMA: XLSX_VENDOR_PATH, XLSX_SRI, ensureXlsx
 * ============================================================================ */

/** Lazy-load SheetJS (xlsx) lokal dengan Subresource Integrity (SRI) agar 100% berjalan offline di intranet PLN. */
import { apiUrl } from '../core/api.js';

const XLSX_VENDOR_PATH = '/assets/vendor/xlsx.full.min.js';
const XLSX_SRI = 'sha384-vtjasyidUo0kW94K5MXDXntzOJpQgBKXmE7e2Ga4LG0skTTLeBi97eFAXsqewJjw';

let xlsxPromise = null;

export function ensureXlsx() {
  if (window.XLSX) return Promise.resolve(window.XLSX);
  if (xlsxPromise) return xlsxPromise;
  xlsxPromise = new Promise((resolve, reject) => {
    const existing = document.querySelector('script[data-tdc-xlsx="1"]');
    if (existing) {
      existing.addEventListener('load', () => (window.XLSX ? resolve(window.XLSX) : reject(new Error('XLSX gagal dimuat.'))), { once: true });
      existing.addEventListener('error', () => { xlsxPromise = null; reject(new Error('Pustaka Excel gagal dimuat.')); }, { once: true });
      return;
    }
    const script = document.createElement('script');
    script.src = apiUrl(XLSX_VENDOR_PATH);
    script.integrity = XLSX_SRI;
    script.crossOrigin = 'anonymous';
    script.async = true;
    script.dataset.tdcXlsx = '1';
    script.addEventListener('load', () => {
      if (window.XLSX) resolve(window.XLSX);
      else {
        xlsxPromise = null;
        reject(new Error('Pustaka Excel tidak tersedia setelah dimuat.'));
      }
    }, { once: true });
    script.addEventListener('error', () => {
      xlsxPromise = null;
      script.remove();
      reject(new Error('Pustaka Excel gagal dimuat. Periksa koneksi lalu coba lagi.'));
    }, { once: true });
    document.head.appendChild(script);
  });
  return xlsxPromise;
}
