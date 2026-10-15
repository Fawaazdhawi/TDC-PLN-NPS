import hashlib
from pathlib import Path

def patch_views():
    target = Path("views/index.html")
    content = target.read_text(encoding="utf-8")

    # 1. Update buildFileName and add getStandardDocFileName
    old_build = """function buildFileName(nid,nama,judul,perpanjanganKe){
  const base = sanitizeFileName(`${nid}_${nama}_${judul}`);
  const suffix = perpanjanganKe ? `_PERPANJANGAN ${perpanjanganKe}` : '';
  return base + suffix + '.pdf';
}"""

    new_build = """function buildFileName(nid,nama,judul,perpanjanganKe,tahun){
  const cleanNid = sanitizeFileName(nid || '');
  const cleanNama = sanitizeFileName(nama || '').replace(/\\s+/g, '_');
  let cleanJudul = sanitizeFileName(judul || '').replace(/\\.pdf$/i, '').replace(/\\s+/g, '_');
  let suffix = '';
  if(perpanjanganKe) suffix += `_PERPANJANGAN_${perpanjanganKe}`;
  if(tahun && !cleanJudul.includes(String(tahun))) suffix += `_${tahun}`;
  const base = `${cleanNid}_${cleanNama}_${cleanJudul}`.replace(/_+/g, '_');
  let result = (base + suffix).replace(/_+/g, '_').replace(/^_|_$/g, '');
  return result ? (result + '.pdf') : 'sertifikat.pdf';
}

function getStandardDocFileName(item, kind){
  if(!item) return 'dokumen.pdf';
  if(item.file_name && item.file_name !== 'download-pdf' && item.file_name.toLowerCase().endsWith('.pdf')){
    return item.file_name;
  }
  const isSert = (kind === 'sertifikasi' || !kind);
  const nid = item.nid || '';
  const nama = item.nama || item.nama_lengkap || '';
  const judul = isSert ? baseJudul(item.judul || item.judul_sertifikasi || item.nama_sertifikasi || '') : (item.judul_pelatihan || item.judul || '');
  const thn = item.tahun_sertifikasi || item.tahun_pelaksanaan || (item.tanggal_kegiatan ? new Date(item.tanggal_kegiatan).getFullYear() : (item.tanggal_mulai ? new Date(item.tanggal_mulai).getFullYear() : null));
  return buildFileName(nid, nama, judul, item.perpanjangan_ke || 0, thn);
}"""

    if old_build in content:
        content = content.replace(old_build, new_build)
        print("[OK] Replaced buildFileName and added getStandardDocFileName")
    else:
        print("[WARN] old_build not found")

    # 2. Update mapping in liveCerts, liveRiw, and livePelatihan
    old_cert_map = """            file_pdf: !!(localBlob || s.file_pdf_path),
            file_name: s.file_pdf_path ? s.file_pdf_path.split(/[\\\\/]/).pop() : (s.file_name || ''),
            file_path: s.file_pdf_path || '',
            file_pdf_path: s.file_pdf_path || '',"""

    new_cert_map = """            file_pdf: !!(localBlob || s.file_pdf_path),
            file_name: (() => {
              if (s.file_name && s.file_name !== 'download-pdf' && s.file_name.endsWith('.pdf')) return s.file_name;
              const fn = s.file_pdf_path ? s.file_pdf_path.split(/[\\\\/]/).pop() : '';
              if (fn && fn !== 'download-pdf' && fn.endsWith('.pdf')) return fn;
              return buildFileName(s.nid, s.nama || s.nama_lengkap, baseJudul(s.judul_sertifikasi || s.nama_sertifikasi || s.judul), s.perpanjangan_ke, s.tahun_sertifikasi || (tglTerbit ? tglTerbit.getFullYear() : null));
            })(),
            file_path: s.file_pdf_path || '',
            file_pdf_path: s.file_pdf_path || '',"""

    if old_cert_map in content:
        content = content.replace(old_cert_map, new_cert_map)
        print("[OK] Replaced cert mapping")
    else:
        print("[WARN] old_cert_map not found")

    old_riw_map = """            file_pdf: !!r.file_pdf_lama_path,
            file_name: r.file_pdf_lama_path ? r.file_pdf_lama_path.split(/[\\\\/]/).pop() : '',
            file_path: r.file_pdf_lama_path || ''"""

    new_riw_map = """            file_pdf: !!r.file_pdf_lama_path,
            file_name: (() => {
              if (r.file_name && r.file_name !== 'download-pdf' && r.file_name.endsWith('.pdf')) return r.file_name;
              const fn = r.file_pdf_lama_path ? r.file_pdf_lama_path.split(/[\\\\/]/).pop() : '';
              if (fn && fn !== 'download-pdf' && fn.endsWith('.pdf')) return fn;
              return buildFileName(r.nid || (p ? p.nid : ''), r.nama_lengkap || (p ? p.nama : ''), baseJudul(r.judul_sertifikasi_lama), 0, tglTerbit ? tglTerbit.getFullYear() : null);
            })(),
            file_path: r.file_pdf_lama_path || ''"""

    if old_riw_map in content:
        content = content.replace(old_riw_map, new_riw_map)
        print("[OK] Replaced riwayat mapping")
    else:
        print("[WARN] old_riw_map not found")

    old_lat_map = """            sertifikat_pdf: !!(localBlob || l.file_pdf_path),
            file_name: l.file_name || buildFileName(l.nid, l.nama_lengkap || l.nama, l.judul_pelatihan || l.judul),
            file_pdf_path: l.file_pdf_path || '',"""

    new_lat_map = """            sertifikat_pdf: !!(localBlob || l.file_pdf_path),
            file_name: (() => {
              if (l.file_name && l.file_name !== 'download-pdf' && l.file_name.endsWith('.pdf')) return l.file_name;
              const fn = l.file_pdf_path ? l.file_pdf_path.split(/[\\\\/]/).pop() : '';
              if (fn && fn !== 'download-pdf' && fn.endsWith('.pdf')) return fn;
              return buildFileName(l.nid, l.nama_lengkap || l.nama, l.judul_pelatihan || l.judul, 0, l.tahun_pelaksanaan || (tglMulai ? tglMulai.getFullYear() : null));
            })(),
            file_pdf_path: l.file_pdf_path || '',"""

    if old_lat_map in content:
        content = content.replace(old_lat_map, new_lat_map)
        print("[OK] Replaced pelatihan mapping")
    else:
        print("[WARN] old_lat_map not found")

    # 3. Update downloadCertPdf
    old_dl_cert = """/* generate/download PDF sertifikat */
async function downloadCertPdf(id){
  const s = state.sertifikasi.find(x=>x.id===id);
  if(!s) return;
  const fname = s.file_name || buildFileName(s.nid, s.nama, baseJudul(s.judul), s.perpanjangan_ke);
  
  if(s.file_blob){
    const a = document.createElement('a'); a.href=URL.createObjectURL(s.file_blob); a.download = fname; a.click();
    return;
  }
  
  const cachedBlob = await getCertBlobFromCache(s.nid, s.judul);
  if(cachedBlob){
    s.file_blob = cachedBlob;
    const a = document.createElement('a'); a.href=URL.createObjectURL(cachedBlob); a.download = fname; a.click();
    return;
  }
  
  if(s.file_pdf_path && (s.file_pdf_path.startsWith('http') || s.file_pdf_path.startsWith('/api/'))){
    const a = document.createElement('a'); a.href=s.file_pdf_path; a.download = fname; a.target = '_blank'; a.click();
    return;
  }
  
  const validBlob = await generateOfficialPdfBlob(s, 'sertifikasi');
  const a = document.createElement('a'); a.href=URL.createObjectURL(validBlob); a.download = fname; a.click();
}"""

    new_dl_cert = """/* generate/download PDF sertifikat */
async function downloadCertPdf(id){
  const s = state.sertifikasi.find(x=>x.id===id);
  if(!s) return;
  const fname = getStandardDocFileName(s, 'sertifikasi');
  
  if(s.file_blob){
    const a = document.createElement('a'); 
    a.href = URL.createObjectURL(s.file_blob); 
    a.download = fname; 
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    return;
  }
  
  const cachedBlob = await getCertBlobFromCache(s.nid, s.judul);
  if(cachedBlob){
    s.file_blob = cachedBlob;
    const a = document.createElement('a'); 
    a.href = URL.createObjectURL(cachedBlob); 
    a.download = fname; 
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    return;
  }
  
  if(s.file_pdf_path && (s.file_pdf_path.startsWith('http') || s.file_pdf_path.startsWith('/api/') || s.file_pdf_path.startsWith('/storage/'))){
    try {
      if(typeof showToast === 'function') showToast('Mengunduh berkas ' + fname + '...', 'info');
      const resp = await fetch(s.file_pdf_path);
      if(resp.ok){
        const blob = await resp.blob();
        s.file_blob = blob;
        const blobUrl = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = blobUrl;
        a.download = fname;
        document.body.appendChild(a);
        a.click();
        document.body.removeChild(a);
        setTimeout(() => URL.revokeObjectURL(blobUrl), 10000);
        if(typeof showToast === 'function') showToast('Berkas ' + fname + ' berhasil diunduh.', 'success');
        return;
      }
    } catch(e){
      console.warn('Fetch blob download error, fallback to direct attachment URL:', e);
    }
    
    let dlUrl = s.file_pdf_path;
    if(dlUrl.includes('/download-pdf')){
      dlUrl = dlUrl.replace('/download-pdf', '/' + encodeURIComponent(fname)) + '?download=1';
    } else {
      dlUrl += (dlUrl.includes('?') ? '&' : '?') + 'download=1&filename=' + encodeURIComponent(fname);
    }
    const a = document.createElement('a');
    a.href = dlUrl;
    a.download = fname;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    return;
  }
  
  const validBlob = await generateOfficialPdfBlob(s, 'sertifikasi');
  const a = document.createElement('a'); 
  a.href = URL.createObjectURL(validBlob); 
  a.download = fname; 
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
}"""

    if old_dl_cert in content:
        content = content.replace(old_dl_cert, new_dl_cert)
        print("[OK] Replaced downloadCertPdf")
    else:
        print("[WARN] old_dl_cert not found")

    # 4. Update downloadLatPdf
    old_dl_lat = """/* generate/download PDF bukti pelatihan */
async function downloadLatPdf(id){
  const l = state.pelatihan.find(x=>x.id===id);
  if(!l) return;
  const fname = l.file_name || buildFileName(l.nid, l.nama, l.judul);
  
  if(l.file_blob){
    const a = document.createElement('a'); a.href=URL.createObjectURL(l.file_blob); a.download = fname; a.click();
    return;
  }
  
  const cachedBlob = await getCertBlobFromCache(l.nid, l.judul);
  if(cachedBlob){
    l.file_blob = cachedBlob;
    const a = document.createElement('a'); a.href=URL.createObjectURL(cachedBlob); a.download = fname; a.click();
    return;
  }
  
  if(l.file_pdf_path && (l.file_pdf_path.startsWith('http') || l.file_pdf_path.startsWith('/api/'))){
    const a = document.createElement('a'); a.href=l.file_pdf_path; a.download = fname; a.target = '_blank'; a.click();
    return;
  }
  
  const validBlob = await generateOfficialPdfBlob(l, 'pelatihan');
  const a = document.createElement('a'); a.href=URL.createObjectURL(validBlob); a.download = fname; a.click();
}"""

    new_dl_lat = """/* generate/download PDF bukti pelatihan */
async function downloadLatPdf(id){
  const l = state.pelatihan.find(x=>x.id===id);
  if(!l) return;
  const fname = getStandardDocFileName(l, 'pelatihan');
  
  if(l.file_blob){
    const a = document.createElement('a'); 
    a.href = URL.createObjectURL(l.file_blob); 
    a.download = fname; 
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    return;
  }
  
  const cachedBlob = await getCertBlobFromCache(l.nid, l.judul);
  if(cachedBlob){
    l.file_blob = cachedBlob;
    const a = document.createElement('a'); 
    a.href = URL.createObjectURL(cachedBlob); 
    a.download = fname; 
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    return;
  }
  
  if(l.file_pdf_path && (l.file_pdf_path.startsWith('http') || l.file_pdf_path.startsWith('/api/') || l.file_pdf_path.startsWith('/storage/'))){
    try {
      if(typeof showToast === 'function') showToast('Mengunduh berkas ' + fname + '...', 'info');
      const resp = await fetch(l.file_pdf_path);
      if(resp.ok){
        const blob = await resp.blob();
        l.file_blob = blob;
        const blobUrl = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = blobUrl;
        a.download = fname;
        document.body.appendChild(a);
        a.click();
        document.body.removeChild(a);
        setTimeout(() => URL.revokeObjectURL(blobUrl), 10000);
        if(typeof showToast === 'function') showToast('Berkas ' + fname + ' berhasil diunduh.', 'success');
        return;
      }
    } catch(e){
      console.warn('Fetch blob download error, fallback to direct attachment URL:', e);
    }
    
    let dlUrl = l.file_pdf_path;
    if(dlUrl.includes('/download-pdf')){
      dlUrl = dlUrl.replace('/download-pdf', '/' + encodeURIComponent(fname)) + '?download=1';
    } else {
      dlUrl += (dlUrl.includes('?') ? '&' : '?') + 'download=1&filename=' + encodeURIComponent(fname);
    }
    const a = document.createElement('a');
    a.href = dlUrl;
    a.download = fname;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    return;
  }
  
  const validBlob = await generateOfficialPdfBlob(l, 'pelatihan');
  const a = document.createElement('a'); 
  a.href = URL.createObjectURL(validBlob); 
  a.download = fname; 
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
}"""

    if old_dl_lat in content:
        content = content.replace(old_dl_lat, new_dl_lat)
        print("[OK] Replaced downloadLatPdf")
    else:
        print("[WARN] old_dl_lat not found")

    # 5. Update preview modal & edit scan modal fname usage
    old_preview_fname = """  const fname = item.file_name || (isSert 
    ? buildFileName(item.nid, item.nama, baseJudul(item.judul), item.perpanjangan_ke)
    : buildFileName(item.nid, item.nama, item.judul));"""

    new_preview_fname = """  const fname = getStandardDocFileName(item, kind);"""

    if old_preview_fname in content:
        content = content.replace(old_preview_fname, new_preview_fname)
        print("[OK] Replaced preview modal fname")
    else:
        print("[WARN] old_preview_fname not found")

    old_edit_fname = """  const currentFile = item.file_name || (isSert 
    ? buildFileName(item.nid, item.nama, baseJudul(item.judul), item.perpanjangan_ke)
    : buildFileName(item.nid, item.nama, item.judul));"""

    new_edit_fname = """  const currentFile = getStandardDocFileName(item, kind);"""

    if old_edit_fname in content:
        content = content.replace(old_edit_fname, new_edit_fname)
        print("[OK] Replaced edit scan currentFile")
    else:
        print("[WARN] old_edit_fname not found")

    old_save_edit_fname = """  const standardizedName = isSert 
    ? buildFileName(item.nid, item.nama, baseJudul(item.judul), item.perpanjangan_ke)
    : buildFileName(item.nid, item.nama, item.judul);"""

    new_save_edit_fname = """  const standardizedName = getStandardDocFileName(item, kind);"""

    if old_save_edit_fname in content:
        content = content.replace(old_save_edit_fname, new_save_edit_fname)
        print("[OK] Replaced saveEditScan standardizedName")
    else:
        print("[WARN] old_save_edit_fname not found")

    # Write updated content to views/index.html
    target.write_text(content, encoding="utf-8")
    print(f"[SUCCESS] Updated {target}")

    # Synchronize to Web_PLN NPS.html and index.html
    p2 = Path("Web_PLN NPS.html")
    p3 = Path("index.html")
    p2.write_text(content, encoding="utf-8")
    p3.write_text(content, encoding="utf-8")
    print(f"[SUCCESS] Mirrored to {p2} and {p3}")

    # Check SHA256 parity
    h1 = hashlib.sha256(target.read_bytes()).hexdigest()
    h2 = hashlib.sha256(p2.read_bytes()).hexdigest()
    h3 = hashlib.sha256(p3.read_bytes()).hexdigest()

    assert h1 == h2 == h3, f"SHA256 mismatch! {h1} vs {h2} vs {h3}"
    print(f"[PARITY CONFIRMED] All 3 files identical! SHA256: {h1}")

if __name__ == "__main__":
    patch_views()
