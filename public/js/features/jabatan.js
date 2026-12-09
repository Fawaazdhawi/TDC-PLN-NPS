/* ============================================================================
 * KATEGORI        : FRONTEND FITUR - MASTER KODE JABATAN (ADMIN)
 * FUNGSI          : CRUD kode jabatan pegawai dan penetapan massal jabatan
 *                   pegawai baru yang masih berstatus belum ditentukan.
 * CARI            : [CARI: kode jabatan, master jabatan, penetapan jabatan pegawai]
 * TITIK UBAH UTAMA: renderKode, openJabatanForm, saveJabatan, assignJabatan, initJabatan
 * ============================================================================ */

/** Kelola Kode Jabatan (Admin) — CRUD langsung ke /api/jabatan + penetapan jabatan pegawai baru hasil import. */
import { api } from '../core/api.js';
import { state, isAdmin } from '../core/store.js';
import { registerActions } from '../core/actions.js';
import { registerView } from '../core/session.js';
import { syncData } from '../core/data.js';
import { openModal, closeModal, confirmDialog, withBusy } from '../ui/modal.js';
import { toast } from '../ui/toast.js';
import { emptyRow } from '../ui/table.js';
import { ICON } from '../ui/icons.js';
import { esc, byId } from '../utils/html.js';
import { nidDisplayHtml } from '../utils/filename.js';

const PLACEHOLDER = 'BELUM-DITENTUKAN';

/** Render tabel master kode jabatan dan daftar pegawai yang belum ditetapkan jabatannya. */
function renderKode() {
  const tbl = byId('kodeMasterTable');
  if (!tbl) return;
  const q = (byId('kodeSearch')?.value || '').trim().toLowerCase();
  const pakai = {};
  state.pegawai.forEach((p) => { if (p.id_jabatan) pakai[p.id_jabatan] = (pakai[p.id_jabatan] || 0) + 1; });
  const rows = state.jabatan.filter((j) => !q || `${j.kode_jabatan} ${j.nama_jabatan} ${j.divisi_unit}`.toLowerCase().includes(q));
  tbl.innerHTML = `<thead><tr><th>Kode</th><th>Nama jabatan</th><th>Divisi / unit</th><th>Level</th><th class="num-col">Pegawai</th><th>Aksi</th></tr></thead><tbody>${
    rows.length ? rows.map((j) => `<tr><td><code>${esc(j.kode_jabatan)}</code></td><td>${esc(j.nama_jabatan)}</td><td>${esc(j.divisi_unit || '-')}</td><td>${esc(j.level_struktural || '-')}</td>
      <td class="num-col">${pakai[j.id_jabatan] || 0}</td>
      <td class="nowrap row-actions"><button class="icon-btn" title="Ubah" aria-label="Ubah ${esc(j.kode_jabatan)}" data-action="openJabatanForm" data-id="${j.id_jabatan}">${ICON.edit}</button>
        <button class="icon-btn danger" title="${pakai[j.id_jabatan] ? 'Masih dipakai pegawai' : 'Hapus'}" aria-label="Hapus ${esc(j.kode_jabatan)}" data-action="hapusJabatan" data-id="${j.id_jabatan}" ${pakai[j.id_jabatan] ? 'disabled' : ''}>${ICON.trash}</button></td></tr>`).join('')
      : emptyRow(6, state.jabatan.length ? 'Tidak ada kode yang cocok.' : 'Belum ada kode jabatan.')}</tbody>`;

  const miss = byId('kodeMissingTable');
  if (!miss) return;
  const kosong = state.pegawai.filter((p) => !p.kode_jabatan || p.kode_jabatan === PLACEHOLDER);
  const opts = state.jabatan.filter((j) => j.kode_jabatan !== PLACEHOLDER).map((j) => `<option value="${j.id_jabatan}">${esc(j.kode_jabatan)} — ${esc(j.nama_jabatan)}</option>`).join('');
  byId('kodeMissingCount').textContent = kosong.length;
  miss.innerHTML = `<thead><tr><th>Pegawai</th><th>Unit</th><th>Tetapkan jabatan</th></tr></thead><tbody>${
    kosong.length ? kosong.map((p) => `<tr><td><b>${esc(p.nama)}</b><small class="muted-block">${nidDisplayHtml(p.nid, esc)}</small></td><td>${esc(p.unit || '-')}</td>
      <td><div class="inline-assign"><select id="assign-${p.id_pegawai}" aria-label="Jabatan untuk ${esc(p.nama)}"><option value="">— Pilih —</option>${opts}</select>
        <button class="btn btn-outline btn-sm" data-action="assignJabatan" data-id="${p.id_pegawai}">Simpan</button></div></td></tr>`).join('')
      : emptyRow(3, 'Semua pegawai sudah memiliki kode jabatan.')}</tbody>`;
}

function openJabatanForm(el) {
  const j = el && el.dataset.id ? state.jabatan.find((x) => String(x.id_jabatan) === el.dataset.id) : null;
  openModal(`<h3>${j ? 'Ubah' : 'Tambah'} kode jabatan</h3>
    <div class="form-grid two">
      <label class="field"><span>Kode <b class="req">*</b></span><input id="fJabKode" value="${esc(j ? j.kode_jabatan : '')}" placeholder="mis. SPV-OM" maxlength="50"></label>
      <label class="field"><span>Nama jabatan <b class="req">*</b></span><input id="fJabNama" value="${esc(j ? j.nama_jabatan : '')}"></label>
      <label class="field"><span>Divisi / unit <b class="req">*</b></span><input id="fJabDivisi" value="${esc(j ? j.divisi_unit : 'TDC')}"></label>
      <label class="field"><span>Level struktural</span><input id="fJabLevel" value="${esc(j ? j.level_struktural || '' : '')}" placeholder="opsional"></label>
    </div>
    <div class="modal-actions"><button type="button" class="btn btn-outline" data-action="closeModal">Batal</button>
      <button type="button" class="btn btn-primary" data-action="saveJabatan" data-id="${j ? j.id_jabatan : ''}">Simpan</button></div>`, { label: 'Kode jabatan' });
}

/** Simpan penambahan atau pembaruan master kode jabatan ke server. */
async function saveJabatan(btn) {
  const body = { kode_jabatan: byId('fJabKode').value.trim().toUpperCase(), nama_jabatan: byId('fJabNama').value.trim(),
    divisi_unit: byId('fJabDivisi').value.trim(), level_struktural: byId('fJabLevel').value.trim() || null };
  if (!body.kode_jabatan || !body.nama_jabatan || !body.divisi_unit) return toast.warn('Kode, nama jabatan, dan divisi wajib diisi.');
  await withBusy(btn, 'Menyimpan...', async () => {
    try {
      const r = btn.dataset.id ? await api.put(`/api/jabatan/${btn.dataset.id}`, body) : await api.post('/api/jabatan', body);
      closeModal(); toast.ok(r.message); await syncData({ silent: true });
    } catch (e) { toast.err(e.message, 'Gagal Menyimpan'); }
  });
}

async function hapusJabatan(el) {
  const j = state.jabatan.find((x) => String(x.id_jabatan) === el.dataset.id);
  if (!j || !(await confirmDialog(`Hapus kode jabatan ${j.kode_jabatan} (${j.nama_jabatan})?`, { title: 'Hapus Kode Jabatan' }))) return;
  try { const r = await api.del(`/api/jabatan/${j.id_jabatan}`); toast.ok(r.message); await syncData({ silent: true }); } catch (e) { toast.err(e.message, 'Gagal Menghapus'); }
}

async function assignJabatan(btn) {
  const sel = byId(`assign-${btn.dataset.id}`);
  if (!sel || !sel.value) return toast.warn('Pilih kode jabatan terlebih dahulu.');
  await withBusy(btn, '...', async () => {
    try { await api.put(`/api/pegawai/${btn.dataset.id}`, { id_jabatan: Number(sel.value) }); toast.ok('Jabatan pegawai diperbarui.'); await syncData({ silent: true }); } catch (e) { toast.err(e.message); }
  });
}

/** Daftarkan view kode jabatan dan aksi CRUD jabatan Admin. */
export function initJabatan() {
  registerView('kode', renderKode);
  registerActions({ renderKode, openJabatanForm, saveJabatan, hapusJabatan, assignJabatan });
}
export { isAdmin };
