/* ============================================================================
 * KATEGORI        : FRONTEND CORE - SINKRONISASI DATA
 * FUNGSI          : Penarikan dataset server via bootstrap fast-path maupun fallback
 *                   granular, pemetaan model ke state, dan auto-sync berkala.
 * CARI            : [CARI: sinkronisasi data, bootstrap api, mapping sertifikasi, auto sync]
 * TITIK UBAH UTAMA: mapSertifikasi, mapRiwayat, mapPelatihan, mapPegawai, syncData, installAutoSync
 * ============================================================================ */

/**
 * Sinkronisasi data dari server (Neon). Server = satu-satunya sumber kebenaran:
 * - tidak ada data dummy, tidak ada cache berkas di browser
 * - status masa berlaku dihitung dari tgl_expired dengan tanggal WIB (sama dengan server & email)
 * - polling hemat kuota Neon: 60 detik, hanya saat tab terlihat
 */
import { api } from './api.js';
import { state, emitDataChanged, isAdmin, canManage } from './store.js';
import { parseDateOnly, parseTimestamp, daysUntil, statusFromDays } from '../utils/date.js';
import { buildFileName } from '../utils/filename.js';

let syncing = null;
let lastFocusSync = 0;

function setSyncIndicator(mode, text) {
  const pill = document.getElementById('cloudSyncIndicator');
  const label = document.getElementById('cloudSyncText');
  if (!pill || !label) return;
  pill.classList.remove('syncing', 'synced', 'error');
  pill.classList.add(mode);
  label.textContent = text;
}

/** Format label ringkas waktu sinkronisasi terakhir untuk indikator cloud topbar. */
export function describeLastSync() {
  if (!state.lastSync) return 'Belum tersinkron';
  const s = Math.round((Date.now() - state.lastSync) / 1000);
  if (s < 10) return 'Tersimpan di cloud · baru saja';
  if (s < 60) return `Tersimpan di cloud · ${s} detik lalu`;
  if (s < 3600) return `Tersimpan di cloud · ${Math.round(s / 60)} menit lalu`;
  return `Tersimpan di cloud · ${Math.floor(s / 3600)} jam lalu`;
}

/** Petakan payload sertifikasi aktif dari API menjadi objek tampilan UI dengan sisa hari WIB. */
export function mapSertifikasi(s) {
  const isPerm = Boolean(
    s.is_permanent
    || s.masa_berlaku_tahun === 0
    || s.status_masa_berlaku === 'ALWAYS_ACTIVE'
    || !s.tgl_expired
    || String(s.tgl_expired).startsWith('9999')
  );
  const sisa = isPerm ? null : daysUntil(s.tgl_expired);
  return {
    id: `SRT_${s.id_sertifikasi}`,
    id_sertifikasi: s.id_sertifikasi,
    id_pegawai: s.id_pegawai,
    nid: s.nid || '',
    nama: s.nama_lengkap || '',
    unit: s.unit_kerja || '',
    jabatan: s.jabatan || '',
    email: s.email_korporat || '',
    judul: s.judul_sertifikasi || s.nama_sertifikasi || '',
    kode_sertifikasi: s.kode_sertifikasi || '',
    id_jenis_sertifikasi: s.id_jenis_sertifikasi,
    masa_berlaku_tahun: isPerm ? 0 : s.masa_berlaku_tahun,
    is_permanent: isPerm,
    nomor_sertifikat: s.nomor_sertifikat || '',
    provider: s.lembaga_penerbit || '-',
    kategori: s.kategori_bidang || '',
    resource_code: s.resource_code || '',
    level_skp: s.level_skp || '',
    peran_skp: s.peran_skp || '',
    institute_code: s.institute_code || '',
    subfolder_ftp: s.subfolder_ftp || '',
    tahun: s.tahun_sertifikasi,
    tanggal_kegiatan: parseDateOnly(s.tgl_terbit),
    tanggal_berlaku: isPerm ? null : parseDateOnly(s.tgl_expired),
    sisa_hari: sisa,
    status: isPerm ? 'ALWAYS_ACTIVE' : statusFromDays(sisa),
    is_archived_expired: Boolean(s.is_archived_expired),
    perpanjangan_ke: s.perpanjangan_ke || 0,
    is_history: false,
    has_pdf: !!s.has_pdf,
    file_pdf_path: s.has_pdf ? `/api/sertifikasi/${s.id_sertifikasi}/download-pdf` : '',
    file_name: s.file_name || buildFileName(s.nid, s.nama_lengkap, s.judul_sertifikasi),
    created_at: parseTimestamp(s.created_at),
    updated_at: parseTimestamp(s.updated_at),
  };
}

/** Petakan entri arsip riwayat perpanjangan sertifikat. */
export function mapRiwayat(r) {
  return {
    id: `RIW_${r.id_riwayat}`,
    id_riwayat: r.id_riwayat,
    id_sertifikasi: r.id_sertifikasi_asal,
    id_pegawai: r.id_pegawai,
    nid: r.nid || '',
    nama: r.nama_lengkap || '',
    unit: r.unit_kerja || '',
    judul: r.judul_sertifikasi_lama || '',
    kode_sertifikasi: r.kode_sertifikasi || '',
    nomor_sertifikat: r.nomor_sertifikat_lama || '',
    provider: r.lembaga_penerbit || '-',
    resource_code: r.resource_code || '',
    level_skp: r.level_skp || '',
    peran_skp: r.peran_skp || '',
    institute_code: r.institute_code || '',
    subfolder_ftp: r.subfolder_ftp || '',
    tahun: r.tahun_sertifikasi_lama,
    tanggal_kegiatan: parseDateOnly(r.tgl_terbit_lama),
    tanggal_berlaku: parseDateOnly(r.tgl_expired_lama),
    sisa_hari: daysUntil(r.tgl_expired_lama),
    status: 'HISTORY',
    perpanjangan_ke: r.perpanjangan_ke || 0,
    is_history: true,
    has_pdf: !!r.has_pdf,
    file_pdf_path: r.has_pdf ? `/api/riwayat/${r.id_riwayat}/download-pdf` : '',
    file_name: buildFileName(r.nid, r.nama_lengkap, r.judul_sertifikasi_lama),
    created_at: parseTimestamp(r.archived_at),
  };
}

/** Petakan rekaman pelatihan pegawai beserta metadata verifikasi QR jika tersedia. */
export function mapPelatihan(l) {
  return {
    id: `PLT_${l.id_pelatihan}`,
    id_pelatihan: l.id_pelatihan,
    id_pegawai: l.id_pegawai,
    nid: l.nid || '',
    nama: l.nama_lengkap || '',
    unit: l.unit_kerja || '',
    jabatan: l.jabatan || '',
    judul: l.judul_pelatihan || '',
    provider: l.penyelenggara || '-',
    tahun: l.tahun_pelaksanaan,
    tanggal_mulai: parseDateOnly(l.tgl_mulai) || (l.tahun_pelaksanaan ? new Date(l.tahun_pelaksanaan, 0, 1) : null),
    tanggal_selesai: parseDateOnly(l.tgl_selesai) || parseDateOnly(l.tgl_mulai),
    has_pdf: !!l.has_pdf,
    file_pdf_path: l.has_pdf ? `/api/pelatihan/${l.id_pelatihan}/download-pdf` : '',
    file_name: l.file_name || buildFileName(l.nid, l.nama_lengkap, l.judul_pelatihan),
    qr_token: l.qr_token || '',
    verify_url: l.verify_url || '',
    nomor_sertifikat: l.nomor_sertifikat || '',
    is_revoked: !!l.is_revoked,
    created_at: parseTimestamp(l.created_at),
    is_history: false,
  };
}

/** Petakan data master pegawai beserta struktur organisasi dan status soft-delete. */
export function mapPegawai(p) {
  return {
    id_pegawai: p.id_pegawai,
    nid: p.nid,
    nama: p.nama_lengkap,
    jabatan: p.nama_jabatan || '-',
    kode_jabatan: p.kode_jabatan || '',
    id_jabatan: p.id_jabatan,
    unit: p.unit_kerja || '',
    email: p.email_korporat || '',
    tgl_mutasi: p.tgl_mutasi || '',
    direktorat: p.direktorat || '',
    subdit: p.subdit || '',
    fungsi: p.fungsi || '',
    jenjang: p.jenjang || '',
    jumlah_sertifikasi: p.jumlah_sertifikasi ?? null,
    jumlah_pelatihan: p.jumlah_pelatihan ?? null,
    jumlah_riwayat: p.jumlah_riwayat ?? null,
    sumber_info: p.sumber_info || '',
    deleted: !!p.is_deleted,
  };
}

/** Menarik semua data yang dibutuhkan tampilan sesuai peran (Fast-path: GET /api/bootstrap 1 koneksi). */
export async function syncData({ silent = false } = {}) {
  if (!state.currentUser) return;
  if (syncing) return syncing;
  syncing = (async () => {
    if (!silent) setSyncIndicator('syncing', 'Menyinkronkan...');
    try {
      // 1. FAST PATH: Tarik seluruh dataset via 1 round-trip HTTP & 1 koneksi DB (single retry ada di api.js)
      let bootRes = null;
      try {
        bootRes = await api.get('/api/bootstrap');
      } catch (_bootErr) {
        bootRes = null;
      }

      if (bootRes && bootRes.data) {
        const b = bootRes.data;
        if (Array.isArray(b.master)) {
          state.masterSertifikasi = b.master.map((m) => ({
            id: m.id_jenis_sertifikasi, kode: m.kode_sertifikasi, nama: m.nama_sertifikasi,
            penerbit: m.lembaga_penerbit || 'Lainnya', kategori: m.kategori_bidang || '', masa_berlaku_tahun: m.masa_berlaku_tahun,
          }));
        }
        if (Array.isArray(b.pegawai)) state.pegawai = b.pegawai.map(mapPegawai);
        if (Array.isArray(b.sertifikasi)) {
          const aktif = b.sertifikasi.map(mapSertifikasi);
          const arsip = Array.isArray(b.riwayat) ? b.riwayat.map(mapRiwayat) : [];
          state.sertifikasi = [...aktif, ...arsip];
        }
        if (Array.isArray(b.pelatihan)) state.pelatihan = b.pelatihan.map(mapPelatihan);
        if (b.dashboard) state.dashboard = b.dashboard;
        if (Array.isArray(b.jabatan)) state.jabatan = b.jabatan;
        if (b.pagination && typeof b.pagination === 'object') {
          state.pagination = {
            sertifikasi: b.pagination.sertifikasi || null,
            pelatihan: b.pagination.pelatihan || null,
            riwayat: b.pagination.riwayat || null,
            pegawai: b.pagination.pegawai || null,
          };
        }

        state.lastSync = Date.now();
        setSyncIndicator('synced', describeLastSync());
        emitDataChanged();
        return;
      }

      // 2. FALLBACK PATH: Panggilan granular (single retry di api.js)
      const jobs = {
        peg: api.get('/api/pegawai'),
        sert: api.get('/api/sertifikasi'),
        lat: api.get('/api/pelatihan'),
        riw: api.get('/api/riwayat'),
        master: api.get('/api/master-sertifikasi'),
      };
      if (state.role !== 'viewer') jobs.dash = api.get('/api/dashboard/summary?include_detail=false');
      if (canManage() || isAdmin()) jobs.jab = api.get('/api/jabatan');
      const keys = Object.keys(jobs);
      const results = await Promise.allSettled(Object.values(jobs));
      const r = Object.fromEntries(keys.map((k, i) => [k, results[i]]));
      const ok = (k) => r[k] && r[k].status === 'fulfilled';
      if (ok('master')) {
        state.masterSertifikasi = (r.master.value.data || []).map((m) => ({
          id: m.id_jenis_sertifikasi, kode: m.kode_sertifikasi, nama: m.nama_sertifikasi,
          penerbit: m.lembaga_penerbit || 'Lainnya', kategori: m.kategori_bidang || '', masa_berlaku_tahun: m.masa_berlaku_tahun,
        }));
      }
      if (ok('peg')) state.pegawai = (r.peg.value.data || []).map(mapPegawai);
      if (ok('sert')) {
        const aktif = (r.sert.value.data || []).map(mapSertifikasi);
        const arsip = ok('riw') ? (r.riw.value.data || []).map(mapRiwayat) : state.sertifikasi.filter((s) => s.is_history);
        state.sertifikasi = [...aktif, ...arsip];
      }
      if (ok('lat')) state.pelatihan = (r.lat.value.data || []).map(mapPelatihan);
      if (ok('dash')) state.dashboard = r.dash.value;
      if (ok('jab')) state.jabatan = r.jab.value.data || [];
      const failed = keys.filter((k) => !ok(k));
      if (failed.length === keys.length) throw r[keys[0]].reason;
      state.lastSync = Date.now();
      setSyncIndicator(failed.length ? 'error' : 'synced', failed.length ? 'Sebagian data gagal dimuat' : describeLastSync());
      emitDataChanged();
    } catch (err) {
      setSyncIndicator('error', 'Gagal memuat — klik untuk coba lagi');
      if (!silent) throw err;
    } finally {
      syncing = null;
    }
  })();
  return syncing;
}

/** Pasang polling sinkronisasi hemat kuota (60 detik saat tab terlihat dan saat focus). */
export function installAutoSync() {
  setInterval(() => {
    if (document.visibilityState === 'visible' && state.currentUser) syncData({ silent: true }).catch(() => {});
    else if (state.lastSync) setSyncIndicator('synced', describeLastSync());
  }, 60000);
  setInterval(() => { if (state.lastSync && state.currentUser) { const p = document.getElementById('cloudSyncIndicator'); if (p && p.classList.contains('synced')) setSyncIndicator('synced', describeLastSync()); } }, 15000);
  window.addEventListener('focus', () => {
    if (!state.currentUser || Date.now() - lastFocusSync < 30000) return;
    lastFocusSync = Date.now();
    syncData({ silent: true }).catch(() => {});
  });
}
