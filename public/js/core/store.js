/* ============================================================================
 * KATEGORI        : FRONTEND CORE - STATE STORE
 * FUNGSI          : Penyimpanan state reaktif in-memory untuk data Monitoring,
 *                   status paginasi, seleksi massal, dan helper pemeriksa peran.
 * CARI            : [CARI: state aplikasi, role helper, listener perubahan data, reset state]
 * TITIK UBAH UTAMA: state, onDataChanged, emitDataChanged, canManage, resetData
 * ============================================================================ */

/** State aplikasi tunggal. Satu-satunya sumber data adalah server (tanpa data dummy). */
export const state = {
  role: null,
  currentUser: null,
  token: null,
  pegawai: [],
  sertifikasi: [],     // sertifikat aktif (is_history=false) + arsip riwayat (is_history=true)
  pelatihan: [],
  masterSertifikasi: [],
  jabatan: [],
  dashboard: null,     // ringkasan server (/api/dashboard/summary)
  emailLogs: [],
  lastSync: null,
  selected: new Set(),
  selectedLat: new Set(),
  selectedPeg: new Set(),
  selMode: false,
  selModeLat: false,
  sertRange: null,     // filter sisa hari / status dari kartu Top Panel
  historyTab: 'archived_expired', // sub-tab aktif di Riwayat & Arsip
  extKategoriFilter: '', // '' | 'SERTIFIKASI' | 'PELATIHAN'
  page: { sert: 1, lat: 1, peg: 1, riw: 1, user: 1, ellipse: 1, ellipseCat: 1, ellipseMiss: 1 },
  pagination: { sertifikasi: null, pelatihan: null, riwayat: null, pegawai: null },
};

const listeners = new Set();
/* Langganan perubahan data global dan helper pengecekan peran aktif. */
export function onDataChanged(fn) { listeners.add(fn); return () => listeners.delete(fn); }
export function emitDataChanged() { listeners.forEach((fn) => { try { fn(); } catch (e) { console.error(e); } }); }

export const isViewer = () => state.role === 'viewer';
export const isViewerAll = () => state.role === 'viewer_all';
export const isReadOnlyViewer = () => state.role === 'viewer' || state.role === 'viewer_all';
export const isAdmin = () => state.role === 'admin';
export const isStaff = () => state.role === 'staff';
export const isManajemen = () => state.role === 'manajemen';
export const canManage = () => state.role === 'admin' || state.role === 'staff';

export function resetData() {
  state.pegawai = []; state.sertifikasi = []; state.pelatihan = []; state.emailLogs = [];
  state.dashboard = null; state.jabatan = []; state.masterSertifikasi = [];
  state.selected.clear(); state.selectedLat.clear(); state.selectedPeg.clear();
  state._ellipseCache = [];
}
