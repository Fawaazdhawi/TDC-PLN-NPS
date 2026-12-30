/* ============================================================================
 * KATEGORI        : FRONTEND FITUR - DATA PRIBADI PEGAWAI
 * FUNGSI          : Tampilan profil, portofolio sertifikasi, riwayat, dan
 *                   pelatihan milik akun yang sedang login (semua peran).
 * CARI            : [CARI: data pribadi pegawai, profil viewer, ganti password sesi]
 * TITIK UBAH UTAMA: renderPribadi, initPribadi
 * ============================================================================ */

/** Data Pribadi (semua peran): profil, pengajuan ubah profil (email/nama/NID), sertifikat, riwayat & pelatihan. */
import { api } from '../core/api.js';
import { state } from '../core/store.js';
import { registerActions } from '../core/actions.js';
import { registerView } from '../core/session.js';
import { openModal, closeModal, confirmDialog, withBusy } from '../ui/modal.js';
import { toast } from '../ui/toast.js';
import { byId, esc } from '../utils/html.js';
import { fmtDateTime } from '../utils/date.js';
import { formatEmailDisplay, isPlaceholderEmail } from '../utils/filename.js';
import { loadPersonilBundle, personilHtml } from './pegawai.js';
import { fetchSubfolderLampiranCounts } from './lampiran.js';

let pribadiReqSeq = 0;
let myProfileReqData = { profile: null, data: [], has_pending: false };

function profileReqBannerHtml() {
  const list = myProfileReqData?.data || [];
  const pending = list.find((r) => r.status === 'pending');
  const latest = pending || list[0];
  if (!latest) return '';

  const diffs = [];
  if (latest.requested_email) diffs.push(`Email: <code>${esc(latest.current_email || '-')}</code> → <b><code>${esc(latest.requested_email)}</code></b>`);
  if (latest.requested_nama) diffs.push(`Nama: <b>${esc(latest.current_nama || '-')}</b> → <b>${esc(latest.requested_nama)}</b>`);
  if (latest.requested_nid) diffs.push(`NID: <code>${esc(latest.current_nid || '-')}</code> → <b><code>${esc(latest.requested_nid)}</code></b>`);

  const statusMeta = {
    pending: { cls: 'warn', label: 'Menunggu Persetujuan Admin' },
    approved: { cls: 'aktif', label: 'Disetujui Admin' },
    rejected: { cls: 'danger', label: 'Ditolak Admin' },
    cancelled: { cls: '', label: 'Dibatalkan' },
  }[latest.status] || { cls: '', label: latest.status };

  return `<div class="callout ${statusMeta.cls}" style="margin-bottom:12px;">
    <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:12px;flex-wrap:wrap;">
      <div>
        <b>Pengajuan Perubahan Profil (${esc(statusMeta.label)})</b>
        <div style="margin-top:4px;font-size:0.86rem;">${diffs.join(' · ') || '-'}</div>
        ${latest.alasan ? `<div class="muted" style="font-size:0.82rem;margin-top:2px;">Alasan: ${esc(latest.alasan)}</div>` : ''}
        ${latest.catatan_admin ? `<div class="muted" style="font-size:0.82rem;margin-top:2px;">Catatan Admin: ${esc(latest.catatan_admin)}</div>` : ''}
        <div class="muted" style="font-size:0.78rem;margin-top:2px;">Diajukan: ${latest.created_at ? fmtDateTime(latest.created_at) : '-'}</div>
      </div>
      ${latest.status === 'pending'
        ? `<button type="button" class="btn btn-outline btn-sm" data-action="cancelMyProfileChange" data-id="${latest.id}">Batalkan Pengajuan</button>`
        : ''}
    </div>
  </div>`;
}

function pribadiFooterHtml() {
  return `<div class="callout">
      <div><b>Keamanan akun &amp; bantuan data</b><div class="muted">Anda dapat mengubah email, nama, atau NID/username sendiri melalui tombol <b>Ubah Profil Saya</b> (perubahan aktif setelah disetujui Admin TDC). Ganti kata sandi secara berkala melalui tombol <b>Ganti kata sandi</b>.</div></div>
    </div>`;
}

async function fetchMyProfileRequests() {
  try {
    const r = await api.get('/api/auth/profile-change-requests/my');
    if (r && r.status) myProfileReqData = r;
  } catch {
    // abaikan
  }
}

async function openEditMyProfile() {
  if (!state.currentUser) return;
  await fetchMyProfileRequests();
  const prof = myProfileReqData.profile || {};
  const pending = (myProfileReqData.data || []).find((r) => r.status === 'pending');

  const curNid = prof.nid || state.currentUser.nid || '';
  const curNama = prof.nama_lengkap || state.currentUser.nama || '';
  const curEmail = formatEmailDisplay(prof.email || state.currentUser.email, '');

  const initNid = pending?.requested_nid || curNid;
  const initNama = pending?.requested_nama || curNama;
  const initEmail = pending?.requested_email || curEmail;
  const initAlasan = pending?.alasan || '';

  const histRows = (myProfileReqData.data || []).slice(0, 5);
  const histHtml = histRows.length
    ? `<div style="margin-top:16px;border-top:1px solid var(--border-color,#e2e8f0);padding-top:12px;">
        <h4 style="margin:0 0 8px;">Riwayat Pengajuan Terakhir</h4>
        <div style="display:flex;flex-direction:column;gap:8px;">
          ${histRows.map((r) => {
            const d = [];
            if (r.requested_email) d.push(`Email → ${esc(r.requested_email)}`);
            if (r.requested_nama) d.push(`Nama → ${esc(r.requested_nama)}`);
            if (r.requested_nid) d.push(`NID → ${esc(r.requested_nid)}`);
            return `<div style="padding:8px 10px;border:1px solid var(--border-color,#e2e8f0);border-radius:6px;font-size:0.82rem;display:flex;justify-content:space-between;gap:8px;align-items:center;flex-wrap:wrap;">
              <div><b>${esc(r.status.toUpperCase())}</b> · ${d.join(' · ')}${r.catatan_admin ? `<div class="muted">Admin: ${esc(r.catatan_admin)}</div>` : ''}</div>
              ${r.status === 'pending' ? `<button type="button" class="btn btn-outline btn-sm" data-action="cancelMyProfileChange" data-id="${r.id}">Batalkan</button>` : ''}
            </div>`;
          }).join('')}
        </div>
      </div>`
    : '';

  openModal(`<h3>Ubah Profil &amp; Identitas Saya</h3>
    <div class="callout" style="margin-bottom:12px;">
      Anda dapat memperbarui <b>Email</b>, <b>Nama Lengkap</b>, maupun <b>NID / Username</b> Anda sendiri. Perubahan akan langsung berlaku setelah <b>disetujui Admin TDC</b>.
    </div>
    <div class="form-grid two">
      <label class="field"><span>NID / Username</span><input id="fMyProfNid" value="${esc(initNid)}" autocomplete="off" placeholder="Minimal 4 karakter"></label>
      <label class="field"><span>Nama Lengkap</span><input id="fMyProfNama" value="${esc(initNama)}" placeholder="Nama lengkap Anda"></label>
      <label class="field full"><span>Alamat Email (Pribadi / Korporat)</span><input id="fMyProfEmail" type="email" value="${esc(initEmail)}" placeholder="Ketik alamat email Anda"></label>
      <label class="field full"><span>Alasan Perubahan (Opsional)</span><input id="fMyProfAlasan" value="${esc(initAlasan)}" placeholder="Mis. Mengaitkan email korporat aktif / koreksi nama"></label>
    </div>
    ${histHtml}
    <div class="modal-actions">
      <button type="button" class="btn btn-outline" data-action="closeModal">Tutup</button>
      <button type="button" class="btn btn-primary" data-action="submitMyProfileChange">${pending ? 'Perbarui Pengajuan' : 'Ajukan Perubahan'}</button>
    </div>`, { label: 'Ubah Profil Saya' });
}

async function submitMyProfileChange(btn) {
  const nid = (byId('fMyProfNid')?.value || '').trim().toUpperCase();
  const nama = (byId('fMyProfNama')?.value || '').trim();
  const email = (byId('fMyProfEmail')?.value || '').trim().toLowerCase();
  const alasan = (byId('fMyProfAlasan')?.value || '').trim();

  if (email && (isPlaceholderEmail(email) || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email))) {
    return toast.warn('Format alamat email tidak valid.');
  }

  await withBusy(btn, 'Mengirim...', async () => {
    try {
      const r = await api.post('/api/auth/profile-change-requests', {
        requested_nid: nid || undefined,
        requested_nama: nama || undefined,
        requested_email: email || undefined,
        alasan: alasan || undefined,
      });
      toast.ok(r.message || 'Pengajuan perubahan profil terkirim.', 'Menunggu Persetujuan Admin');
      closeModal();
      await renderPribadi();
    } catch (e) {
      toast.err(e.message, 'Gagal Mengajukan Perubahan');
    }
  });
}

async function cancelMyProfileChange(btn) {
  const id = Number(btn?.dataset?.id || 0);
  if (!id) return;
  if (!(await confirmDialog('Batalkan pengajuan perubahan profil yang sedang menunggu persetujuan?', { title: 'Batalkan Pengajuan', confirmText: 'Ya, Batalkan' }))) return;
  await withBusy(btn, 'Membatalkan...', async () => {
    try {
      const r = await api.del(`/api/auth/profile-change-requests/${id}`);
      toast.ok(r.message || 'Pengajuan dibatalkan.');
      closeModal();
      await renderPribadi();
    } catch (e) {
      toast.err(e.message, 'Gagal Membatalkan');
    }
  });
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

  el.innerHTML = `${profileReqBannerHtml()}${personilHtml(localP, { withActions: false })}${pribadiFooterHtml()}`;

  if (!me.nid) return;
  try {
    const [bundle] = await Promise.all([
      loadPersonilBundle(me.nid, { forceFetch: true }),
      fetchMyProfileRequests(),
    ]);
    if (reqId !== pribadiReqSeq) return;
    if (!bundle || !bundle.pegawai) return;
    const p = bundle.pegawai;
    const subs = [...new Set((bundle.certs || []).map((c) => c.subfolder_ftp).filter(Boolean))];
    const lampiranCounts = subs.length ? await fetchSubfolderLampiranCounts(subs) : {};
    const latestEl = byId('dataPribadiPanel');
    if (reqId !== pribadiReqSeq || !latestEl || !state.currentUser) return;
    latestEl.innerHTML = `${profileReqBannerHtml()}${personilHtml(p, { withActions: false, certs: bundle.certs, lats: bundle.lats, lampiranCounts })}${pribadiFooterHtml()}`;
  } catch {
    // Pertahankan render instan dari cache lokal jika request server sementara gagal
  }
}

export function initPribadi() {
  registerView('dataPribadi', renderPribadi);
  registerActions({
    openEditMyProfile,
    submitMyProfileChange,
    cancelMyProfileChange,
  });
}
