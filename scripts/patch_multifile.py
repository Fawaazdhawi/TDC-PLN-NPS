# -*- coding: utf-8 -*-
"""
Patch script for Multi-File Bulk Import in index.html & Web_PLN NPS.html
"""
import re

with open('views/index.html', 'r', encoding='utf-8') as f:
    content = f.read()

# Replace dropZone event listeners and handleFile + commitImport + cancelImport
old_block_start = "const dropZone = document.getElementById('dropZone');"
old_block_end = "/* ==========================================================================\n   MONITORING NOTIFIKASI EMAIL KORPORAT"

idx_start = content.find(old_block_start)
idx_end = content.find(old_block_end)

if idx_start == -1 or idx_end == -1:
    print(f"Error: Could not locate block. idx_start={idx_start}, idx_end={idx_end}")
    exit(1)

new_multifile_code = '''const dropZone = document.getElementById('dropZone');
['dragover','dragleave','drop'].forEach(ev=>dropZone.addEventListener(ev, e=>{
  e.preventDefault();
  dropZone.classList.toggle('drag', ev==='dragover');
  if(ev==='drop' && e.dataTransfer.files && e.dataTransfer.files.length) {
    handleFiles(Array.from(e.dataTransfer.files));
  }
}));
document.getElementById('fileInput').addEventListener('change', e=>{ 
  if(e.target.files && e.target.files.length) {
    handleFiles(Array.from(e.target.files));
  }
});

async function handleFiles(filesList){
  if(!canManage()){
    alert('Akses Ditolak: Hanya Admin TDC dan Staff yang dapat melakukan Bulk Import.');
    return;
  }
  const validFiles = filesList.filter(f => f.name.toLowerCase().endsWith('.xlsx') || f.name.toLowerCase().endsWith('.xls'));
  if(!validFiles.length){
    alert('Format berkas tidak didukung. Harap pilih satu atau beberapa berkas spreadsheet Excel (.xlsx atau .xls).');
    return;
  }

  state.importRawFiles = validFiles;

  // Render Queue List UI
  const queueWrap = document.getElementById('fileQueueWrap');
  const queueCount = document.getElementById('queueFileCount');
  const queueList = document.getElementById('queueList');
  if(queueWrap && queueCount && queueList){
    queueWrap.style.display = 'block';
    queueCount.textContent = validFiles.length;
    queueList.innerHTML = validFiles.map((f, idx) => `
      <div class="file-queue-item">
        <div class="f-name">
          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"></path><polyline points="14 2 14 8 20 8"></polyline></svg>
          ${escapeHtml(f.name)} (${(f.size/1024).toFixed(1)} KB)
        </div>
        <span class="f-badge">Berkas #${idx+1} Siap Diproses</span>
      </div>
    `).join('');
  }

  // Baca seluruh file secara asynchronous
  const allParsed = [];
  for(const file of validFiles){
    try {
      const data = await new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = e => {
          try {
            const wb = XLSX.read(e.target.result, { type: 'array' });
            const sheet = wb.Sheets[wb.SheetNames[0]];
            const json = XLSX.utils.sheet_to_json(sheet, { defval: '' });
            resolve(json.map((row, rIdx) => ({ ...row, _sourceFile: file.name, _fileRow: rIdx + 2 })));
          } catch(err) {
            reject(err);
          }
        };
        reader.onerror = reject;
        reader.readAsArrayBuffer(file);
      });
      allParsed.push(...data);
    } catch(err) {
      console.error('Gagal membaca berkas Excel:', file.name, err);
    }
  }

  if(!allParsed.length){
    alert('Semua berkas Excel kosong atau tidak memiliki baris data.');
    return;
  }

  // Deduplikasi 4 Parameter: [Nama Pegawai + NID + Judul + Tahun]
  const validRows = [];
  const skippedDetails = [];
  const batchSeenKeys = new Set();

  allParsed.forEach((r, idx)=>{
    const nid = String(r.NID || r.nid || '').trim().toUpperCase();
    const nama = String(r.Nama_Pegawai || r.nama || r.Nama || '').trim();
    const email = String(r.Email_Korporat || r.email || (nid ? `${nama.toLowerCase().replace(/[^a-z]/g,'_')}@plnnusantarapower.co.id` : '')).trim();
    const kodeJbt = String(r.Kode_Jabatan || r.kode_jabatan || '').trim();
    const kategori = String(r.Kategori_Data || r.kategori || (r.Kode_Sertifikasi ? 'SERTIFIKASI' : 'PELATIHAN')).trim().toUpperCase();
    const kodeSert = String(r.Kode_Sertifikasi || r.kode_sertifikasi || '').trim();
    const nomorSert = String(r.Nomor_Sertifikat || r.nomor_sertifikat || '').trim();
    const judul = String(r.Judul_Sertifikasi_Atau_Pelatihan || r.judul || r.Judul || '').trim();
    
    let tglRaw = r.Tanggal_Terbit_Atau_Mulai || r.tanggal || r.tgl;
    let tahun = parseInt(r.Tahun || r.tahun);
    if(!tahun){
      if(tglRaw){
        const parsedD = new Date(tglRaw);
        tahun = isNaN(parsedD.getTime()) ? new Date().getFullYear() : parsedD.getFullYear();
      } else {
        tahun = new Date().getFullYear();
      }
    }

    if(!nid || !nama || !judul){
      return; // Lewati baris tidak lengkap
    }

    const dedupeKey = `${nama.toLowerCase()}|${nid.toLowerCase()}|${judul.toLowerCase()}|${tahun}`;

    // Pengecekan 1: Duplikat antar berkas / dalam batch
    if(batchSeenKeys.has(dedupeKey)){
      skippedDetails.push({
        row: idx + 2,
        file: r._sourceFile,
        nid, nama, judul, tahun,
        reason: `Duplikat antar berkas/baris (${r._sourceFile}) [Nama + NID + Judul + Tahun]`
      });
      return;
    }

    // Pengecekan 2: Duplikat terhadap data Sertifikasi yang sudah ada
    const isDupeSert = state.sertifikasi.some(s => 
      s.nid.toUpperCase() === nid &&
      s.nama.toLowerCase() === nama.toLowerCase() &&
      (s.judul.toLowerCase() === judul.toLowerCase() || baseJudul(s.judul).toLowerCase() === baseJudul(judul).toLowerCase()) &&
      s.tanggal_kegiatan.getFullYear() === tahun
    );

    // Pengecekan 3: Duplikat terhadap data Pelatihan yang sudah ada
    const isDupeLat = state.pelatihan.some(l =>
      l.nid.toUpperCase() === nid &&
      l.nama.toLowerCase() === nama.toLowerCase() &&
      l.judul.toLowerCase() === judul.toLowerCase() &&
      (l.tanggal_mulai ? l.tanggal_mulai.getFullYear() : tahun) === tahun
    );

    if(isDupeSert || isDupeLat){
      skippedDetails.push({
        row: idx + 2,
        file: r._sourceFile,
        nid, nama, judul, tahun,
        reason: `Duplikat dengan data tersimpan di sistem [Nama + NID + Judul + Tahun = ${tahun}]`
      });
    } else {
      batchSeenKeys.add(dedupeKey);
      validRows.push({
        row: idx + 2,
        file: r._sourceFile,
        nid, nama, email, kodeJbt,
        kategori: kategori.includes('LAT') ? 'PELATIHAN' : 'SERTIFIKASI',
        kodeSert, nomorSert, judul, tahun,
        tgl: tglRaw || `${tahun}-01-15`
      });
    }
  });

  state.importValidRows = validRows;
  state.importSkippedRows = skippedDetails;
  state.importPreview = allParsed;

  // Update KPI Card Ringkasan Hasil Import
  const summaryCard = document.getElementById('importSummaryCard');
  const sumTotalEl = document.getElementById('sumTotalRows');
  const sumInsertedEl = document.getElementById('sumInsertedRows');
  const sumSkippedEl = document.getElementById('sumSkippedRows');
  const skippedAlert = document.getElementById('skippedDetailsAlert');
  const skippedList = document.getElementById('skippedDetailsList');

  if(summaryCard){
    summaryCard.style.display = 'block';
    if(sumTotalEl) sumTotalEl.textContent = validRows.length + skippedDetails.length;
    if(sumInsertedEl) sumInsertedEl.textContent = validRows.length;
    if(sumSkippedEl) sumSkippedEl.textContent = skippedDetails.length;

    if(skippedDetails.length > 0 && skippedAlert && skippedList){
      skippedAlert.style.display = 'block';
      skippedList.innerHTML = skippedDetails.map(d => 
        `<li>[${escapeHtml(d.file)}] Baris #${d.row}: <b>${escapeHtml(d.nama)}</b> (<code>${escapeHtml(d.nid)}</code>) — <em>${escapeHtml(d.judul)}</em> [Tahun ${d.tahun}] <span style="color:#DC2626;font-weight:600;">Otomatis Di-skip (${escapeHtml(d.reason)})</span></li>`
      ).join('');
    } else if(skippedAlert){
      skippedAlert.style.display = 'none';
    }
  }

  // Render Preview Table
  const countEl = document.getElementById('importCount');
  if(countEl) countEl.textContent = allParsed.length;

  const sampleRow = allParsed[0] || {};
  const standardCols = ['NID', 'Nama_Pegawai', 'Email_Korporat', 'Kode_Jabatan', 'Kategori_Data', 'Kode_Sertifikasi', 'Nomor_Sertifikat', 'Judul_Sertifikasi_Atau_Pelatihan', 'Tahun', 'Tanggal_Terbit_Atau_Mulai'];
  const displayCols = Object.keys(sampleRow).filter(k => !k.startsWith('_')).slice(0, 10);
  if(!displayCols.length) displayCols.push(...standardCols);

  document.getElementById('importPreviewTable').innerHTML = 
    '<thead><tr><th>Status Ingestion</th><th>Asal Berkas</th>' + displayCols.map(c=>`<th>${escapeHtml(c)}</th>`).join('') + '</tr></thead><tbody>' +
    allParsed.slice(0, 50).map((r, i)=>{
      const isSkipped = skippedDetails.some(d => d.file === r._sourceFile && d.nid === (r.NID||r.nid||'').toUpperCase() && d.judul === (r.Judul_Sertifikasi_Atau_Pelatihan||r.judul||''));
      const badge = isSkipped 
        ? `<span class="status expired" style="font-size:10.5px;">Di-skip</span>`
        : `<span class="status aktif" style="font-size:10.5px;">Masuk</span>`;
      return `<tr><td>${badge}</td><td><small style="color:var(--text-muted);">${escapeHtml(r._sourceFile)}</small></td>` + displayCols.map(c=>`<td>${escapeHtml(r[c]||'-')}</td>`).join('') + '</tr>';
    }).join('') + '</tbody>';

  document.getElementById('importPreviewWrap').style.display = 'block';
}

function handleFile(file){
  handleFiles([file]);
}

async function commitImport(){
  if(!state.importValidRows || !state.importValidRows.length){
    if(state.importSkippedRows && state.importSkippedRows.length){
      alert('Semua baris dalam berkas terdeteksi sebagai duplikat dan di-skip.');
      return;
    }
    alert('Tidak ada data baru yang dapat diimpor.');
    return;
  }

  // Coba kirimkan setiap berkas ke backend FastAPI jika service aktif
  if(state.importRawFiles && state.importRawFiles.length){
    for(const file of state.importRawFiles){
      try {
        const fd = new FormData();
        fd.append('file', file);
        const res = await fetch('/api/import/excel', {
          method: 'POST',
          body: fd
        });
        if(res.ok){
          const resData = await res.json();
          console.log('Bulk import API response for', file.name, resData);
        }
      } catch(err){
        console.warn('API /api/import/excel offline, menerapkan ingestion ke state klien:', err);
      }
    }
  }

  // Terapkan data valid ke state aplikasi
  let addedPegawai = 0, addedSert = 0, addedLat = 0;

  state.importValidRows.forEach(item => {
    // 1. Sinkronisasi Data Pegawai
    let peg = state.pegawai.find(p => p.nid === item.nid);
    if(!peg){
      peg = {
        nid: item.nid,
        nama: item.nama,
        email: item.email,
        jabatan: item.kodeJbt ? `Staf (${item.kodeJbt})` : 'Pegawai TDC',
        kode_jabatan: item.kodeJbt,
        unit: 'Divisi TDC Pusat'
      };
      state.pegawai.push(peg);
      addedPegawai++;
    } else {
      if(item.kodeJbt && !peg.kode_jabatan) peg.kode_jabatan = item.kodeJbt;
      if(item.email) peg.email = item.email;
    }

    // 2. Kategori Sertifikasi vs Pelatihan
    if(item.kategori === 'SERTIFIKASI'){
      const master = state.masterSertifikasi.find(m => m.kode === item.kodeSert || m.nama === item.judul);
      const durasi = master ? master.masa_berlaku_tahun : ((item.kodeSert.includes('05')||item.judul.includes('K3')) ? 5 : 3);
      const tglMulai = new Date(item.tgl);
      const tglExp = addYears(tglMulai, durasi);

      state.sertifikasi.push({
        id: "SRT" + Date.now() + Math.floor(Math.random()*1000),
        nid: item.nid,
        nama: item.nama,
        judul: item.judul,
        jenis_kompetensi: '',
        provider: master ? master.penerbit : 'DJK / LSP',
        kode_sertifikasi: item.kodeSert || (master ? master.kode : ''),
        nomor_sertifikat: item.nomorSert || `SERT/${item.tahun}/${Math.floor(100+Math.random()*900)}`,
        tanggal_kegiatan: tglMulai,
        tanggal_berlaku: tglExp,
        status: 'AKTIF',
        perpanjangan_ke: 0,
        is_history: 0,
        sertifikat_pdf: ''
      });
      addedSert++;
    } else {
      const tglMulai = new Date(item.tgl);
      state.pelatihan.push({
        id: "LAT" + Date.now() + Math.floor(Math.random()*1000),
        nid: item.nid,
        nama: item.nama,
        judul: item.judul,
        jenis_kompetensi: '',
        provider: 'PLN Pusdiklat / Internal',
        tanggal_mulai: tglMulai,
        tanggal_selesai: tglMulai,
        status: 'SELESAI',
        is_non_expired: 1,
        is_history: 0,
        sertifikat_pdf: ''
      });
      addedLat++;
    }
  });

  const numFiles = (state.importRawFiles && state.importRawFiles.length) || 1;
  alert(`Bulk Ingestion Sukses dari ${numFiles} berkas!\n- Sertifikasi Baru: ${addedSert}\n- Pelatihan Baru: ${addedLat}\n- Pegawai Baru Terdaftar: ${addedPegawai}\n- Baris Duplikat Otomatis Di-skip: ${state.importSkippedRows.length}`);

  cancelImport();
  renderPegTable();
  renderSertTable();
  renderLatTable();
  renderKode();
  renderDashboard();
}

function cancelImport(){
  state.importPreview = null;
  state.importValidRows = null;
  state.importSkippedRows = null;
  state.importRawFile = null;
  state.importRawFiles = null;
  const wrap = document.getElementById('importPreviewWrap');
  if(wrap) wrap.style.display = 'none';
  const summaryCard = document.getElementById('importSummaryCard');
  if(summaryCard) summaryCard.style.display = 'none';
  const queueWrap = document.getElementById('fileQueueWrap');
  if(queueWrap) queueWrap.style.display = 'none';
  const fi = document.getElementById('fileInput');
  if(fi) fi.value = '';
}

'''

content = content[:idx_start] + new_multifile_code + content[idx_end:]

with open('views/index.html', 'w', encoding='utf-8') as f:
    f.write(content)

with open('Web_PLN NPS.html', 'w', encoding='utf-8') as f:
    f.write(content)

print('Multi-file Bulk Import patched successfully in views/index.html and Web_PLN NPS.html!')
