/* ============================================================================
 * KATEGORI        : FRONTEND FITUR - DATA PRIBADI PEGAWAI
 * FUNGSI          : Tampilan profil, portofolio sertifikasi, riwayat, dan
 *                   pelatihan milik akun yang sedang login (semua peran).
 * CARI            : [CARI: data pribadi pegawai, profil viewer, ganti password sesi]
 * TITIK UBAH UTAMA: renderPribadi, initPribadi
 * ============================================================================ */

/** Data Pribadi (semua peran): profil, sertifikat, riwayat & pelatihan milik akun yang sedang masuk. */
import { state } from '../core/store.js';
import { registerView } from '../core/session.js';
import { byId, esc } from '../utils/html.js';
import { loadPersonilBundle, personilHtml } from './pegawai.js';
import { fetchSubfolderLampiranCounts } from './lampiran.js';

let pribadiReqSeq = 0;

function pribadiFooterHtml() {
  return `<div class="callout">
      <div><b>Keamanan akun &amp; bantuan data</b><div class="muted">Ganti kata sandi secara berkala melalui tombol <b>Ganti kata sandi</b> di atas. Jika terdapat ketidaksesuaian data kompetensi, hubungi Admin TDC (${esc('perencanaan.tdc@plnnusantarapower.co.id')}).</div></div>
    </div>`;
}

/** Muat dan render profil Data Pribadi untuk semua peran (instan dari cache, lalu segarkan dari server). */
export async function renderPribadi() {
  const el = byId('dataPribadiPanel');
  if (!el || !state.currentUser) return;
  const reqId = ++pribadiReqSeq;
  const me = state.currentUser;
  const targetNid = String(me.nid || '').trim().toUpperCase();
  const localP = state.pegawai.find((x) => String(x.nid || '').trim().toUpperCase() === targetNid)
    || { id_pegawai: me.id_pegawai, nid: me.nid, nama: me.nama, jabatan: me.jabatan, kode_jabatan: me.kode_jabatan, unit: me.unit, email: me.email };

  el.innerHTML = `${personilHtml(localP, { withActions: false })}${pribadiFooterHtml()}`;

  if (!me.nid) return;
  try {
    const bundle = await loadPersonilBundle(me.nid, { forceFetch: true });
    if (reqId !== pribadiReqSeq) return;
    if (!bundle || !bundle.pegawai) return;
    const p = bundle.pegawai;
    const subs = [...new Set((bundle.certs || []).map((c) => c.subfolder_ftp).filter(Boolean))];
    const lampiranCounts = subs.length ? await fetchSubfolderLampiranCounts(subs) : {};
    const latestEl = byId('dataPribadiPanel');
    if (reqId !== pribadiReqSeq || !latestEl || !state.currentUser) return;
    latestEl.innerHTML = `${personilHtml(p, { withActions: false, certs: bundle.certs, lats: bundle.lats, lampiranCounts })}${pribadiFooterHtml()}`;
  } catch {
    // Pertahankan render instan dari cache lokal jika request server sementara gagal
  }
}

export function initPribadi() {
  registerView('dataPribadi', renderPribadi);
}
