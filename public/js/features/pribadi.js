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
import { personilHtml } from './pegawai.js';

function renderPribadi() {
  const el = byId('dataPribadiPanel');
  if (!el || !state.currentUser) return;
  const me = state.currentUser;
  const p = state.pegawai.find((x) => x.nid === me.nid) || { nid: me.nid, nama: me.nama, jabatan: me.jabatan, kode_jabatan: me.kode_jabatan, unit: me.unit, email: me.email };
  el.innerHTML = `${personilHtml(p, { withActions: false })}
    <div class="callout split">
      <div><b>Keamanan akun &amp; bantuan data</b><div class="muted">Ganti password secara berkala. Jika terdapat ketidaksesuaian data kompetensi, hubungi Admin TDC (${esc('perencanaan.tdc@plnnusantarapower.co.id')}).</div></div>
      <button type="button" class="btn btn-outline btn-sm" data-action="openChangePassword">Ubah password sesi</button>
    </div>`;
}

export function initPribadi() {
  registerView('dataPribadi', renderPribadi);
}
