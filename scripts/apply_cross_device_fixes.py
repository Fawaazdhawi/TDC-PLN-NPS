import re

def main():
    with open('views/index.html', 'r', encoding='utf-8') as f:
        code = f.read()

    # 1. Update syncDataFromCloud mapping to include file_pdf_path
    old_sync_sert_map = """            file_path: s.file_pdf_path || '',
            file_blob: localBlob"""

    new_sync_sert_map = """            file_path: s.file_pdf_path || '',
            file_pdf_path: s.file_pdf_path || '',
            file_blob: localBlob"""

    assert old_sync_sert_map in code, "old_sync_sert_map not found"
    code = code.replace(old_sync_sert_map, new_sync_sert_map)

    old_sync_lat_map = """            file_name: l.file_name || buildFileName(l.nid, l.nama_lengkap || l.nama, l.judul_pelatihan || l.judul),
            file_blob: localBlob"""

    new_sync_lat_map = """            file_name: l.file_name || buildFileName(l.nid, l.nama_lengkap || l.nama, l.judul_pelatihan || l.judul),
            file_pdf_path: l.file_pdf_path || '',
            file_blob: localBlob"""

    assert old_sync_lat_map in code, "old_sync_lat_map not found"
    code = code.replace(old_sync_lat_map, new_sync_lat_map)

    # 2. Update downloadCertPdf to handle /api/ and cloud download
    old_dl_cert = """  if(s.file_pdf_path && s.file_pdf_path.startsWith('http')){
    const a = document.createElement('a'); a.href=s.file_pdf_path; a.download = fname; a.target = '_blank'; a.click();
    return;
  }"""

    new_dl_cert = """  if(s.file_pdf_path && (s.file_pdf_path.startsWith('http') || s.file_pdf_path.startsWith('/api/'))){
    const a = document.createElement('a'); a.href=s.file_pdf_path; a.download = fname; a.target = '_blank'; a.click();
    return;
  }"""

    assert old_dl_cert in code, "old_dl_cert not found"
    code = code.replace(old_dl_cert, new_dl_cert)

    # 3. Update downloadLatPdf to handle /api/
    old_dl_lat = """  if(l.file_pdf_path && l.file_pdf_path.startsWith('http')){
    const a = document.createElement('a'); a.href=l.file_pdf_path; a.download = fname; a.target = '_blank'; a.click();
    return;
  }"""

    new_dl_lat = """  if(l.file_pdf_path && (l.file_pdf_path.startsWith('http') || l.file_pdf_path.startsWith('/api/'))){
    const a = document.createElement('a'); a.href=l.file_pdf_path; a.download = fname; a.target = '_blank'; a.click();
    return;
  }"""

    assert old_dl_lat in code, "old_dl_lat not found"
    code = code.replace(old_dl_lat, new_dl_lat)

    # 4. Update openPdfPreviewModal to check /api/
    old_prev_path = """} else if (item.file_pdf_path && (item.file_pdf_path.startsWith('http') || item.file_pdf_path.startsWith('/storage/'))) {"""
    new_prev_path = """} else if (item.file_pdf_path && (item.file_pdf_path.startsWith('http') || item.file_pdf_path.startsWith('/api/') || item.file_pdf_path.startsWith('/storage/'))) {"""

    assert old_prev_path in code, "old_prev_path not found"
    code = code.replace(old_prev_path, new_prev_path)

    # 5. Update saveEditScan to use appropriate endpoint for pelatihan & capture download_url
    old_edit_upload = """    const resp = await fetch(`/api/sertifikasi/${numId}/upload-pdf`, {
      method: 'POST',
      headers: headers,
      body: fd
    });
    if (resp.ok) {
      const data = await resp.json();
      if (data.storage && data.storage.file_pdf_path) {
        item.file_pdf_path = data.storage.file_pdf_path;
      }
    }"""

    new_edit_upload = """    const uploadUrl = isSert ? `/api/sertifikasi/${numId}/upload-pdf` : `/api/pelatihan/${numId}/upload-pdf`;
    const resp = await fetch(uploadUrl, {
      method: 'POST',
      headers: headers,
      body: fd
    });
    if (resp.ok) {
      const data = await resp.json();
      item.file_pdf_path = data.download_url || (data.storage && data.storage.file_pdf_path) || `/api/sertifikasi/${numId}/download-pdf`;
    }"""

    assert old_edit_upload in code, "old_edit_upload not found"
    code = code.replace(old_edit_upload, new_edit_upload)

    # 6. Update saveManual to automatically upload binary file to Neon Cloud DB
    old_save_manual_sert_block = """    try {
      const res = await fetch('/api/sertifikasi', {
        method: 'POST',
        headers: getAuthHeaders(true),
        body: JSON.stringify({
          id_pegawai: idPeg,
          id_jenis_sertifikasi: idJenisSert,
          nomor_sertifikat: noSertVal,
          judul_sertifikasi: judulVal,
          tahun_sertifikasi: thnVal,
          tgl_terbit: tglVal,
          nama_file_pdf: fname
        })
      });
      if(!res.ok){
        let msg = '';
        try {
          const errJson = await res.json();
          msg = errJson.detail?.message || (typeof errJson.detail === 'string' ? errJson.detail : null) || errJson.message;
        } catch(e){
          msg = await res.text().catch(()=>'');
        }
        msg = msg || res.statusText || `HTTP ${res.status} Gagal simpan ke server`;
        alert(`Gagal menyimpan sertifikasi ke database cloud: ${msg}`);
        return;
      }
    } catch(err){
      console.warn('API POST /api/sertifikasi offline:', err);
    }"""

    new_save_manual_sert_block = """    let createdCertId = null;
    try {
      const res = await fetch('/api/sertifikasi', {
        method: 'POST',
        headers: getAuthHeaders(true),
        body: JSON.stringify({
          id_pegawai: idPeg,
          id_jenis_sertifikasi: idJenisSert,
          nomor_sertifikat: noSertVal,
          judul_sertifikasi: judulVal,
          tahun_sertifikasi: thnVal,
          tgl_terbit: tglVal,
          nama_file_pdf: fname
        })
      });
      if(!res.ok){
        let msg = '';
        try {
          const errJson = await res.json();
          msg = errJson.detail?.message || (typeof errJson.detail === 'string' ? errJson.detail : null) || errJson.message;
        } catch(e){
          msg = await res.text().catch(()=>'');
        }
        msg = msg || res.statusText || `HTTP ${res.status} Gagal simpan ke server`;
        alert(`Gagal menyimpan sertifikasi ke database cloud: ${msg}`);
        return;
      }
      try {
        const resJson = await res.json();
        createdCertId = resJson.data?.id_sertifikasi || resJson.id_sertifikasi;
      } catch(e){}
    } catch(err){
      console.warn('API POST /api/sertifikasi offline:', err);
    }

    // Unggah berkas biner PDF asli ke Cloud Database Neon (Cross-Device)
    if(createdCertId && fileToSave){
      try {
        const fd = new FormData();
        fd.append('nid', p.nid);
        fd.append('nama', p.nama);
        fd.append('kode_sertifikasi', kodeSert);
        fd.append('tahun', thnVal);
        fd.append('file', fileToSave, fname);
        await fetch(`/api/sertifikasi/${createdCertId}/upload-pdf`, {
          method: 'POST',
          headers: getAuthHeaders(false),
          body: fd
        });
      } catch(e){
        console.warn('Gagal unggah berkas fisik ke Neon Cloud DB:', e);
      }
    }"""

    assert old_save_manual_sert_block in code, "old_save_manual_sert_block not found"
    code = code.replace(old_save_manual_sert_block, new_save_manual_sert_block)

    # 7. Update saveManual for pelatihan
    old_save_manual_lat_block = """    try {
      const res = await fetch('/api/pelatihan', {
        method: 'POST',
        headers: getAuthHeaders(true),
        body: JSON.stringify({
          id_pegawai: idPeg,
          judul_pelatihan: judulVal,
          penyelenggara: provVal,
          tahun_pelaksanaan: thnVal,
          tgl_mulai: tglMulai,
          tgl_selesai: tglSelesai
        })
      });
      if(!res.ok){
        const errJson = await res.json().catch(()=>({}));
        const msg = errJson.detail?.message || errJson.detail || res.statusText || 'Gagal simpan ke server';
        alert(`Gagal menyimpan pelatihan ke database cloud: ${msg}`);
        return;
      }
    } catch(err){
      console.warn('API POST /api/pelatihan offline:', err);
    }"""

    new_save_manual_lat_block = """    let createdPelatihanId = null;
    try {
      const res = await fetch('/api/pelatihan', {
        method: 'POST',
        headers: getAuthHeaders(true),
        body: JSON.stringify({
          id_pegawai: idPeg,
          judul_pelatihan: judulVal,
          penyelenggara: provVal,
          tahun_pelaksanaan: thnVal,
          tgl_mulai: tglMulai,
          tgl_selesai: tglSelesai
        })
      });
      if(!res.ok){
        const errJson = await res.json().catch(()=>({}));
        const msg = errJson.detail?.message || errJson.detail || res.statusText || 'Gagal simpan ke server';
        alert(`Gagal menyimpan pelatihan ke database cloud: ${msg}`);
        return;
      }
      try {
        const resJson = await res.json();
        createdPelatihanId = resJson.data?.id_pelatihan || resJson.id_pelatihan;
      } catch(e){}
    } catch(err){
      console.warn('API POST /api/pelatihan offline:', err);
    }

    if(createdPelatihanId && fileToSave){
      try {
        const fd = new FormData();
        fd.append('file', fileToSave, fname);
        await fetch(`/api/pelatihan/${createdPelatihanId}/upload-pdf`, {
          method: 'POST',
          headers: getAuthHeaders(false),
          body: fd
        });
      } catch(e){
        console.warn('Gagal unggah biner bukti pelatihan ke Neon Cloud DB:', e);
      }
    }"""

    assert old_save_manual_lat_block in code, "old_save_manual_lat_block not found"
    code = code.replace(old_save_manual_lat_block, new_save_manual_lat_block)

    with open('views/index.html', 'w', encoding='utf-8') as f:
        f.write(code)

    print('views/index.html successfully updated with Cross-Device Cloud Upload & Download!')

if __name__ == '__main__':
    main()
