/* ============================================================================
 * KATEGORI        : FRONTEND CORE - KLIEN HTTP & SUBPATH
 * FUNGSI          : Wrapper fetch tunggal dengan resolusi subpath aplikasi, header
 *                   CSRF cookie, timeout AbortController, 1x retry GET, dan mapping error.
 * CARI            : [CARI: klien api, csrf token, subpath url, retry get, errorMessage, apiUrl]
 * TITIK UBAH UTAMA: getBasePath, apiUrl, getCsrfToken, request, api, errorMessage
 * ============================================================================ */

/**
 * Klien API tunggal:
 * - header Authorization otomatis dari token sesi
 * - batas waktu (timeout) & 1x coba ulang untuk GET saat jaringan/server sementara bermasalah
 * - 401 → sesi diakhiri & kembali ke layar login
 * - pesan error server diterjemahkan menjadi teks yang bisa ditampilkan (tanpa sukses palsu)
 */
import { state } from './store.js';

const TOKEN_KEY = 'pln_tdc_token';
let onUnauthorized = () => {};
export function setUnauthorizedHandler(fn) { onUnauthorized = fn; }

/** Ambil prefix subpath aplikasi dari runtime window atau tag meta tdc-base-path. */
export function getBasePath() {
  try {
    const raw = (typeof window !== 'undefined' && window.__BASE_PATH__)
      || (typeof document !== 'undefined' && document.querySelector('meta[name="tdc-base-path"]')?.getAttribute('content'))
      || '';
    const cleaned = String(raw).trim().replace(/\/+$/, '');
    if (!cleaned || cleaned === '/' || cleaned === '__BASE_PATH__') return '';
    return cleaned.startsWith('/') ? cleaned : `/${cleaned}`;
  } catch { return ''; }
}

/** Awali path API relatif dengan base path aktif untuk kompatibilitas reverse-proxy subpath. */
export function apiUrl(path) {
  const p = String(path || '');
  if (!p.startsWith('/')) return p;
  const bp = getBasePath();
  if (!bp || p === bp || p.startsWith(`${bp}/`)) return p;
  return `${bp}${p}`;
}

/** Baca nilai cookie CSRF (pln_csrf_token) untuk permintaan mutasi. */
export function getCsrfToken() {
  try {
    const m = document.cookie.match(/(?:^|;\s*)pln_csrf_token=([^;]+)/);
    return m ? decodeURIComponent(m[1]) : '';
  } catch { return ''; }
}
export function getToken() {
  return '';
}
export function setToken(_token) {
  state.token = null;
  try {
    localStorage.removeItem(TOKEN_KEY);
    localStorage.removeItem('access_token');
    sessionStorage.removeItem(TOKEN_KEY);
    sessionStorage.removeItem('access_token');
    localStorage.removeItem('token'); // kunci lama (Fase 0/1)
  } catch { /* penyimpanan diblokir */ }
}

export class ApiError extends Error {
  constructor(message, status, body) { super(message); this.status = status; this.body = body; }
}

/** Terjemahkan respons error FastAPI (string, objek, atau array validasi) ke pesan ramah UI. */
export function errorMessage(body, status) {
  const d = body && body.detail;
  if (typeof d === 'string') return d;
  if (d && d.message) return d.message;
  if (Array.isArray(d) && d[0] && d[0].msg) return `Data tidak valid: ${d[0].loc ? d[0].loc.slice(-1)[0] + ' — ' : ''}${d[0].msg}`;
  if (body && body.message) return body.message;
  if (status === 413) return 'Berkas terlalu besar (maks. 4 MB).';
  if (status === 429) return 'Terlalu banyak percobaan. Coba lagi beberapa menit lagi.';
  if (status >= 500) return 'Server sedang bermasalah. Data belum tersimpan — silakan coba lagi.';
  return `Permintaan ditolak server (HTTP ${status}).`;
}

async function once(method, url, { body, form, timeout = 30000, headers = {} } = {}) {
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), timeout);
  const h = new Headers(headers);
  const upperMethod = String(method || 'GET').toUpperCase();
  if (!['GET', 'HEAD', 'OPTIONS'].includes(upperMethod)) {
    const csrf = getCsrfToken();
    if (csrf && !h.has('X-CSRF-Token')) {
      h.set('X-CSRF-Token', csrf);
    }
  }
  let payload;
  if (form) payload = form;
  else if (body !== undefined) { h.set('Content-Type', 'application/json'); payload = JSON.stringify(body); }
  try {
    return await fetch(apiUrl(url), { method, headers: h, body: payload, signal: ctrl.signal, credentials: 'same-origin' });
  } finally {
    clearTimeout(timer);
  }
}

/**
 * request(method, url, opts) → objek JSON (atau Response bila opts.raw).
 * Satu retry backoff terbatas untuk GET pada error jaringan / 502-504 (tidak digandakan di data.js).
 */
export async function request(method, url, opts = {}) {
  const maxRetries = method === 'GET' ? Math.min(1, Math.max(0, opts.retries ?? 1)) : 0;
  const attempts = 1 + maxRetries;
  let res;
  for (let i = 0; i < attempts; i += 1) {
    try {
      res = await once(method, url, opts);
      if (method === 'GET' && (res.status === 502 || res.status === 503 || res.status === 504) && i < attempts - 1) {
        await new Promise((r) => setTimeout(r, Math.min(1200, 600 * (i + 1))));
        continue;
      }
      break;
    } catch (err) {
      if (i < attempts - 1) { await new Promise((r) => setTimeout(r, Math.min(1200, 600 * (i + 1)))); continue; }
      const msg = err && err.name === 'AbortError'
        ? 'Server terlalu lama merespons. Periksa koneksi lalu coba lagi.'
        : 'Server tidak dapat dihubungi. Periksa koneksi internet.';
      throw new ApiError(msg, 0, null);
    }
  }
  if (res.status === 401 && !url.includes('/api/auth/login')) onUnauthorized();
  if (opts.raw) {
    if (!res.ok) {
      let b = null; try { b = await res.json(); } catch { /* bukan JSON */ }
      throw new ApiError(errorMessage(b, res.status), res.status, b);
    }
    return res;
  }
  let data = null;
  try { data = await res.json(); } catch { /* respons kosong */ }
  if (!res.ok) throw new ApiError(errorMessage(data, res.status), res.status, data);
  return data;
}

export const api = {
  get: (url, o) => request('GET', url, o),
  post: (url, body, o = {}) => request('POST', url, { ...o, body }),
  put: (url, body, o = {}) => request('PUT', url, { ...o, body }),
  patch: (url, body, o = {}) => request('PATCH', url, { ...o, body }),
  del: (url, o) => request('DELETE', url, o),
  upload: (url, form, o = {}) => request('POST', url, { timeout: 90000, ...o, form }),
  blob: async (url) => (await request('GET', url, { raw: true, timeout: 60000 })).blob(),
};

/** Membaca nama berkas dari header Content-Disposition (filename* UTF-8 diutamakan). */
export function filenameFromDisposition(header, fallback) {
  if (!header) return fallback;
  const star = /filename\*=UTF-8''([^;]+)/i.exec(header);
  if (star) { try { return decodeURIComponent(star[1]); } catch { /* lanjut */ } }
  const plain = /filename="?([^";]+)"?/i.exec(header);
  return plain ? plain[1] : fallback;
}
