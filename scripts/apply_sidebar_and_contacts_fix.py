import os

files = ['views/index.html', 'Web_PLN NPS.html']

for fn in files:
    with open(fn, 'r', encoding='utf-8') as f:
        c = f.read()

    # 1. Update activateView to keep Monitoring Sertifikasi active in sidebar
    old_activate = '''function activateView(v){
  document.querySelectorAll('.nav button').forEach(b=>b.classList.remove('active'));
  const btn = document.querySelector(`.nav button[data-view="${v}"]`);
  if(btn) btn.classList.add('active');'''

    new_activate = '''function activateView(v){
  // Pemetaan grup menu: 'pelatihan' dan 'history' adalah sub-bagian dari 'sertifikasi' (Monitoring Sertifikasi)
  const parentNavView = (v === 'pelatihan' || v === 'history') ? 'sertifikasi' : v;
  document.querySelectorAll('.nav button').forEach(b=>b.classList.remove('active'));
  const btn = document.querySelector(`.nav button[data-view="${parentNavView}"]`);
  if(btn) btn.classList.add('active');'''

    assert old_activate in c, f'old_activate not found in {fn}'
    c = c.replace(old_activate, new_activate)

    # 2. Update pegawai.push to include Dafa, Fawwaz, and Theo
    old_peg_push = '''  { nid: "8510003C", nama: "Hendra Kusuma", jabatan: "Manajer Perencanaan & Diklat", kode_jabatan: "JBT-MGT-01", unit: "Manajemen TDC" },
  { nid: "9510004D", nama: "Budi Santoso", jabatan: "Teknisi Pemeliharaan Turbin", kode_jabatan: "JBT-KIT-01", unit: "Unit Pembangkitan Gresik" }
);'''

    new_peg_push = '''  { nid: "8510003C", nama: "Hendra Kusuma", jabatan: "Manajer Perencanaan & Diklat", kode_jabatan: "JBT-MGT-01", unit: "Manajemen TDC" },
  { nid: "9510004D", nama: "Budi Santoso", jabatan: "Teknisi Pemeliharaan Turbin", kode_jabatan: "JBT-KIT-01", unit: "Unit Pembangkitan Gresik" },
  { nid: "9924001A", nama: "Ahmad Dafa Salam", jabatan: "Lead Core Engineer TDC", kode_jabatan: "SKT-KIT-01", unit: "Divisi TDC Pusat" },
  { nid: "9924002B", nama: "Muhammad Fawwaz Dhawi", jabatan: "Frontend UI/UX & QA Engineer", kode_jabatan: "SKT-KIT-02", unit: "Divisi TDC Pusat" },
  { nid: "9924003C", nama: "Theo Kawalisa Pinem", jabatan: "Database & Backend Engineer", kode_jabatan: "SKT-KIT-03", unit: "Divisi TDC Pusat" }
);'''

    assert old_peg_push in c, f'old_peg_push not found in {fn}'
    c = c.replace(old_peg_push, new_peg_push)

    # 3. Update emailLogs in state
    old_email_logs = '''  emailLogs: [
    { id: 101, nid: "9924001A", nama: "Ahmad Dafa Salam", email: "Ahmaddafa1017@gmail.com", cc: "perencanaan.tdc@plnnusantarapower.co.id", judul: "Sertifikasi Pemeliharaan Sistem & K3 Kelistrikan", jenis_notifikasi: "H-7 (Mendesak)", tanggal_kirim: new Date(), status: "TERKIRIM" },'''

    new_email_logs = '''  emailLogs: [
    { id: 101, nid: "9924001A", nama: "Ahmad Dafa Salam", email: "ahmaddafa1017@gmail.com", cc: "perencanaan.tdc@plnnusantarapower.co.id", judul: "Sertifikasi Pemeliharaan Sistem & K3 Kelistrikan", jenis_notifikasi: "H-7 (Mendesak - 5 Hari)", tanggal_kirim: new Date(), status: "TERKIRIM" },
    { id: 102, nid: "9924002B", nama: "Muhammad Fawwaz Dhawi", email: "fawaazdhawi@gmail.com", cc: "perencanaan.tdc@plnnusantarapower.co.id", judul: "Sertifikasi Frontend UI/UX & Web Developer Sistem Pembangkit", jenis_notifikasi: "H-7 (Mendesak - 5 Hari)", tanggal_kirim: new Date(), status: "TERKIRIM" },
    { id: 103, nid: "9924003C", nama: "Theo Kawalisa Pinem", email: "nanomushinkakaopage@gmail.com", cc: "perencanaan.tdc@plnnusantarapower.co.id", judul: "Sertifikasi Database Administrator & MySQL Enterprise", jenis_notifikasi: "H-30 (Mingguan - 14 Hari)", tanggal_kirim: new Date(), status: "TERKIRIM" },'''

    assert old_email_logs in c, f'old_email_logs not found in {fn}'
    c = c.replace(old_email_logs, new_email_logs)

    with open(fn, 'w', encoding='utf-8') as f:
        f.write(c)

    print(f'Successfully updated {fn}!')
