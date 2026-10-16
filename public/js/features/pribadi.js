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
      <div><b>Keamanan akun</b><div class="muted">Ganti password secara berkala. Setelah diganti, sesi di perangkat lain otomatis berakhir.</div></div>
      <button type="button" class="btn btn-outline" data-action="openChangePassword">Ganti password</button>
    </div>
    <p class="note">Data tidak sesuai? Hubungi Admin TDC (${esc('perencanaan.tdc@plnnusantarapower.co.id')}).</p>`;
}

export function initPribadi() {
  registerView('dataPribadi', renderPribadi);
}
