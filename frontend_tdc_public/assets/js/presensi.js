(function () {
  'use strict';

  // 1. Dark Mode Toggle (sinkron <meta name="color-scheme">, data-theme, localStorage & storage event)
  var metaScheme = document.querySelector('meta[name="color-scheme"]');
  var themeBtn = document.getElementById('themeToggleBtn');
  var themeLabel = document.getElementById('themeToggleLabel');

  function getSystemScheme() {
    return (window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches) ? 'dark' : 'light';
  }

  function getStoredScheme() {
    try {
      var s = localStorage.getItem('color-scheme') || localStorage.getItem('pln_theme');
      if (s === 'dark' || s === 'light') return s;
    } catch (e) {}
    return null;
  }

  function applyScheme(overrideScheme) {
    var effective = (overrideScheme === 'dark' || overrideScheme === 'light') ? overrideScheme : getSystemScheme();
    if (metaScheme) {
      metaScheme.setAttribute('content', overrideScheme || 'light dark');
    }
    document.documentElement.setAttribute('data-theme', effective);
    if (themeLabel) {
      themeLabel.textContent = effective === 'dark' ? 'Terang' : 'Gelap';
    }
    if (themeBtn) {
      themeBtn.setAttribute('aria-label', effective === 'dark' ? 'Ganti ke mode terang' : 'Ganti ke mode gelap');
    }
  }

  applyScheme(getStoredScheme());

  if (themeBtn) {
    themeBtn.addEventListener('click', function () {
      var current = document.documentElement.getAttribute('data-theme') || getSystemScheme();
      var target = current === 'dark' ? 'light' : 'dark';
      var sys = getSystemScheme();
      try {
        if (target === sys) {
          localStorage.removeItem('color-scheme');
          localStorage.removeItem('pln_theme');
          localStorage.removeItem('dark_theme');
          applyScheme(null);
        } else {
          localStorage.setItem('color-scheme', target);
          localStorage.setItem('pln_theme', target);
          localStorage.setItem('dark_theme', target === 'dark' ? 'true' : 'false');
          applyScheme(target);
        }
      } catch (e) {
        applyScheme(target);
      }
    });
  }

  window.addEventListener('storage', function (ev) {
    if (ev.key === 'color-scheme' || ev.key === 'pln_theme') {
      applyScheme(getStoredScheme());
    }
  });

  var form = document.getElementById('presensiForm');
  if (!form) return;

  // 2. Consistent ARIA & Post-Interaction Validation Fallback
  var announcer = document.createElement('div');
  announcer.setAttribute('aria-live', 'polite');
  announcer.className = 'visually-hidden';
  document.body.appendChild(announcer);

  var supportsUserInvalid = typeof CSS !== 'undefined' && CSS.supports && CSS.supports('selector(:user-invalid)');
  var dirtyMap = new WeakMap();
  var announceTimer = null;

  function linkError(el, shown) {
    var errorId = el.getAttribute('data-error');
    if (!errorId) return;
    var ids = (el.getAttribute('aria-describedby') || '').split(/\s+/).filter(function (id) {
      return id && id !== errorId;
    });
    if (shown) ids.push(errorId);
    if (ids.length) el.setAttribute('aria-describedby', ids.join(' '));
    else el.removeAttribute('aria-describedby');
  }

  function syncFieldAria(el, announce) {
    if (!el || !el.matches || !el.matches('input.text-input')) return;
    var isInvalid = supportsUserInvalid ? el.matches(':user-invalid') : el.classList.contains('user-invalid-fallback');
    el.setAttribute('aria-invalid', isInvalid ? 'true' : 'false');
    linkError(el, isInvalid);
    if (isInvalid && announce) {
      var errNode = document.getElementById(el.getAttribute('data-error') || '');
      if (errNode) {
        clearTimeout(announceTimer);
        announcer.textContent = '';
        announceTimer = setTimeout(function () {
          announcer.textContent = errNode.textContent.trim();
        }, 350);
      }
    }
  }

  form.querySelectorAll('input.text-input').forEach(function (el) {
    el.setAttribute('aria-invalid', 'false');
  });

  form.addEventListener('blur', function (e) {
    var t = e.target;
    if (!t || !t.matches || !t.matches('input.text-input')) return;
    if (!supportsUserInvalid) {
      var st = dirtyMap.get(t) || { interacted: false, blurred: false };
      st.blurred = true;
      dirtyMap.set(t, st);
      if (st.interacted) {
        t.classList.toggle('user-invalid-fallback', !t.validity.valid);
      }
    }
    syncFieldAria(t, true);
  }, true);

  form.addEventListener('input', function (e) {
    var t = e.target;
    if (!t || !t.matches || !t.matches('input.text-input')) return;
    if (!supportsUserInvalid) {
      var st = dirtyMap.get(t) || { interacted: false, blurred: false };
      st.interacted = true;
      dirtyMap.set(t, st);
      if (st.blurred) {
        t.classList.toggle('user-invalid-fallback', !t.validity.valid);
      }
    }
    syncFieldAria(t, false);
  });

  // 3. Checkbox Peserta Eksternal (toggle validasi NID)
  var isEksternalCb = document.getElementById('isEksternal');
  var nidInput = document.getElementById('nidInput');
  var nidLabel = document.getElementById('nidLabel');
  var nidHint = document.getElementById('nid-hint');

  function updateExternalMode() {
    var isEks = !!(isEksternalCb && isEksternalCb.checked);
    if (isEks) {
      nidInput.removeAttribute('required');
      nidInput.removeAttribute('minlength');
      nidInput.removeAttribute('pattern');
      nidInput.placeholder = 'Kosongkan jika tidak ada (otomatis EKSTERNAL)';
      nidLabel.textContent = 'No. Identitas / Instansi (Opsional)';
      nidHint.textContent = 'Boleh dikosongkan — otomatis tercatat sebagai EKSTERNAL.';
      nidInput.classList.remove('user-invalid-fallback');
      nidInput.setAttribute('aria-invalid', 'false');
      linkError(nidInput, false);
    } else {
      nidInput.setAttribute('required', 'required');
      nidInput.setAttribute('minlength', '4');
      nidInput.setAttribute('pattern', '[A-Za-z0-9._/\\-]{4,32}');
      nidInput.placeholder = 'Contoh: 8810001A';
      nidLabel.innerHTML = 'NID Pegawai<span class="req-star" aria-hidden="true">*</span>';
      nidHint.textContent = 'Minimal 4 karakter alfanumerik (otomatis huruf kapital).';
    }
  }

  if (isEksternalCb) {
    isEksternalCb.addEventListener('change', updateExternalMode);
    updateExternalMode();
  }

  if (nidInput) {
    nidInput.addEventListener('input', function () {
      var pos = nidInput.selectionStart;
      var up = nidInput.value.toUpperCase();
      if (up !== nidInput.value) {
        nidInput.value = up;
        if (typeof pos === 'number') {
          try { nidInput.setSelectionRange(pos, pos); } catch (e) {}
        }
      }
    });
  }

  // 4. Client-Side Photo Compression (<canvas> 30-50 KB WebP / JPEG fallback)
  var fotoInput = document.getElementById('fotoInput');
  var fotoTriggerBtn = document.getElementById('fotoTriggerBtn');
  var fotoPreviewWrap = document.getElementById('fotoPreviewWrap');
  var fotoPreviewSlot = document.getElementById('fotoPreviewSlot');
  var fotoStatText = document.getElementById('fotoStatText');
  var fotoChangeBtn = document.getElementById('fotoChangeBtn');
  var fotoRemoveBtn = document.getElementById('fotoRemoveBtn');

  var preparedPhotoBlob = null;
  var preparedPhotoName = '';
  var previewObjectUrl = null;
  var photoBusy = false;

  function formatBytes(bytes) {
    if (bytes >= 1024 * 1024) {
      return (bytes / (1024 * 1024)).toFixed(1).replace('.', ',') + ' MB';
    }
    return Math.max(1, Math.round(bytes / 1024)) + ' KB';
  }

  function renderPreviewThumb(objectUrl) {
    if (!fotoPreviewSlot) return;
    fotoPreviewSlot.textContent = '';
    if (objectUrl) {
      var img = document.createElement('img');
      img.className = 'photo-preview__thumb';
      img.alt = 'Pratinjau foto bukti kehadiran';
      img.src = objectUrl;
      fotoPreviewSlot.appendChild(img);
    }
  }

  function clearPhoto() {
    preparedPhotoBlob = null;
    preparedPhotoName = '';
    if (previewObjectUrl) {
      URL.revokeObjectURL(previewObjectUrl);
      previewObjectUrl = null;
    }
    if (fotoInput) fotoInput.value = '';
    if (fotoPreviewWrap) fotoPreviewWrap.classList.remove('is-visible');
    renderPreviewThumb(null);
    if (fotoTriggerBtn) fotoTriggerBtn.style.display = 'inline-flex';
  }

  function loadImageSource(file) {
    if (typeof createImageBitmap === 'function') {
      return createImageBitmap(file).then(function (bmp) {
        return { source: bmp, width: bmp.width, height: bmp.height, close: function () { try { bmp.close(); } catch (e) {} } };
      });
    }
    return new Promise(function (resolve, reject) {
      var reader = new FileReader();
      reader.onload = function () {
        var img = new Image();
        img.onload = function () {
          resolve({ source: img, width: img.naturalWidth || img.width, height: img.naturalHeight || img.height, close: function () {} });
        };
        img.onerror = function () { reject(new Error('Gagal membaca gambar')); };
        img.src = reader.result;
      };
      reader.onerror = function () { reject(new Error('Gagal membaca file')); };
      reader.readAsDataURL(file);
    });
  }

  function canvasToBlobAsync(canvas, mime, quality) {
    return new Promise(function (resolve) {
      try {
        canvas.toBlob(function (blob) { resolve(blob || null); }, mime, quality);
      } catch (e) {
        resolve(null);
      }
    });
  }

  function drawResized(srcObj, maxSide) {
    var w = srcObj.width;
    var h = srcObj.height;
    var scale = Math.max(w, h) > maxSide ? (maxSide / Math.max(w, h)) : 1;
    var cw = Math.max(1, Math.round(w * scale));
    var ch = Math.max(1, Math.round(h * scale));
    var canvas = document.createElement('canvas');
    canvas.width = cw;
    canvas.height = ch;
    var ctx = canvas.getContext('2d');
    ctx.fillStyle = '#FFFFFF';
    ctx.fillRect(0, 0, cw, ch);
    ctx.drawImage(srcObj.source, 0, 0, cw, ch);
    return canvas;
  }

  async function compressImageClientSide(file) {
    var srcObj = await loadImageSource(file);
    try {
      var targetMax = 55 * 1024;
      var canvas800 = drawResized(srcObj, 800);
      var probeWebp = await canvasToBlobAsync(canvas800, 'image/webp', 0.65);
      var useWebp = !!(probeWebp && probeWebp.type === 'image/webp');
      var mime = useWebp ? 'image/webp' : 'image/jpeg';
      var ext = useWebp ? 'webp' : 'jpg';
      var best = useWebp ? probeWebp : await canvasToBlobAsync(canvas800, mime, 0.65);

      var qualities = [0.50, 0.38];
      for (var i = 0; i < qualities.length && best && best.size > targetMax; i++) {
        var nextBlob = await canvasToBlobAsync(canvas800, mime, qualities[i]);
        if (nextBlob) best = nextBlob;
      }
      if (best && best.size > targetMax) {
        var canvas600 = drawResized(srcObj, 600);
        var smaller = await canvasToBlobAsync(canvas600, mime, 0.42);
        if (smaller) best = smaller;
      }
      if (!best) throw new Error('Canvas encoding returned empty');
      return { blob: best, filename: 'presensi_foto.' + ext };
    } finally {
      srcObj.close();
    }
  }

  async function handlePhotoSelected(file) {
    if (!file) return;
    photoBusy = true;
    fotoPreviewWrap.classList.add('is-visible');
    fotoTriggerBtn.style.display = 'none';
    fotoStatText.textContent = 'Mengompresi foto (' + formatBytes(file.size) + ')...';
    showAlert('');

    try {
      var result = await compressImageClientSide(file);
      preparedPhotoBlob = result.blob;
      preparedPhotoName = result.filename;
      if (previewObjectUrl) URL.revokeObjectURL(previewObjectUrl);
      previewObjectUrl = URL.createObjectURL(result.blob);
      renderPreviewThumb(previewObjectUrl);
      fotoStatText.textContent = formatBytes(file.size) + ' \u2192 ' + formatBytes(result.blob.size) + ' \u00b7 Siap kirim';
    } catch (err) {
      // Fallback: kirim file asli selama <= 2 MB agar diproses Pillow backend
      if (file.size <= 2 * 1024 * 1024) {
        preparedPhotoBlob = file;
        preparedPhotoName = file.name || 'presensi_foto.jpg';
        if (previewObjectUrl) URL.revokeObjectURL(previewObjectUrl);
        previewObjectUrl = URL.createObjectURL(file);
        renderPreviewThumb(previewObjectUrl);
        fotoStatText.textContent = formatBytes(file.size) + ' \u00b7 Akan dikompresi server';
      } else {
        clearPhoto();
        showAlert('Foto gagal dikompresi dan ukurannya melebihi 2 MB. Pilih foto lain yang lebih kecil.');
      }
    } finally {
      photoBusy = false;
    }
  }

  if (fotoTriggerBtn) {
    fotoTriggerBtn.addEventListener('click', function () { fotoInput.click(); });
  }
  if (fotoChangeBtn) {
    fotoChangeBtn.addEventListener('click', function () { fotoInput.click(); });
  }
  if (fotoRemoveBtn) {
    fotoRemoveBtn.addEventListener('click', clearPhoto);
  }
  if (fotoInput) {
    fotoInput.addEventListener('change', function () {
      if (fotoInput.files && fotoInput.files[0]) {
        handlePhotoSelected(fotoInput.files[0]);
      }
    });
  }

  // 5. Submit Handler
  var alertBox = document.getElementById('formAlert');
  var submitBtn = document.getElementById('submitBtn');
  var formSection = document.getElementById('formSection');
  var receiptSection = document.getElementById('receiptSection');
  var isSubmitting = false;

  function showAlert(msg) {
    if (!alertBox) return;
    if (msg) {
      alertBox.textContent = msg;
      alertBox.classList.add('is-visible');
    } else {
      alertBox.textContent = '';
      alertBox.classList.remove('is-visible');
    }
  }

  form.addEventListener('submit', async function (ev) {
    ev.preventDefault();
    if (isSubmitting || photoBusy) return;
    showAlert('');

    if (!form.checkValidity()) {
      var firstBad = null;
      form.querySelectorAll('input.text-input').forEach(function (el) {
        if (!el.validity.valid) {
          if (!firstBad) firstBad = el;
          if (!supportsUserInvalid) {
            dirtyMap.set(el, { interacted: true, blurred: true });
            el.classList.add('user-invalid-fallback');
          }
          el.setAttribute('aria-invalid', 'true');
          linkError(el, true);
        }
      });
      if (firstBad) firstBad.focus();
      showAlert('Mohon lengkapi seluruh kolom wajib dengan format yang benar.');
      return;
    }

    var wajibFoto = form.getAttribute('data-wajib-foto') === '1';
    if (wajibFoto && !preparedPhotoBlob) {
      showAlert('Foto bukti kehadiran wajib diunggah untuk kegiatan ini.');
      if (fotoTriggerBtn) fotoTriggerBtn.focus();
      return;
    }

    isSubmitting = true;
    submitBtn.disabled = true;
    submitBtn.textContent = 'Mengirim Presensi...';

    try {
      var fd = new FormData();
      fd.append('nama_lengkap', document.getElementById('namaLengkap').value.trim());
      fd.append('is_eksternal', isEksternalCb.checked ? '1' : '0');
      fd.append('nid', nidInput.value.trim());
      fd.append('unit_bidang', document.getElementById('unitBidang').value.trim());
      fd.append('email', document.getElementById('emailInput').value.trim());
      fd.append('no_hp', document.getElementById('noHpInput').value.trim());
      fd.append('website', document.getElementById('hpWebsite').value || '');
      if (preparedPhotoBlob) {
        fd.append('foto', preparedPhotoBlob, preparedPhotoName || 'presensi_foto.webp');
      }

      var token = form.getAttribute('data-token');
      var basePath = '';
      try {
        var metaEl = document.querySelector('meta[name="tdc-base-path"]');
        var rawBp = window.__BASE_PATH__ || (metaEl && metaEl.getAttribute('content')) || '';
        if (rawBp && rawBp !== '/' && rawBp !== '__BASE_PATH__') {
          basePath = String(rawBp).replace(/\/+$/, '');
        }
      } catch (_e) {}
      var resp = await fetch(basePath + '/api/presensi/' + encodeURIComponent(token) + '/submit', {
        method: 'POST',
        body: fd,
        credentials: 'same-origin'
      });

      var payload = null;
      try { payload = await resp.json(); } catch (e) {}

      if (!resp.ok || !payload || !payload.status) {
        var errMsg = (payload && (payload.detail || payload.message)) || 'Gagal mengirim presensi. Silakan coba lagi.';
        showAlert(typeof errMsg === 'string' ? errMsg : JSON.stringify(errMsg));
        return;
      }

      var d = payload.data || {};
      document.getElementById('rcpTimestamp').textContent = d.submitted_at_wib || d.tgl_presensi || '-';
      document.getElementById('rcpNama').textContent = d.nama_lengkap || '-';
      document.getElementById('rcpNid').textContent = d.is_eksternal ? (d.nid + ' (Eksternal)') : (d.nid || '-');
      document.getElementById('rcpUnit').textContent = d.unit_bidang || '-';
      document.getElementById('rcpEmail').textContent = d.email || '-';
      document.getElementById('rcpFoto').textContent = d.has_foto
        ? ('Tersimpan (' + formatBytes(d.foto_size_bytes || 0) + ')')
        : 'Tidak melampirkan foto';

      if (formSection) formSection.style.display = 'none';
      if (receiptSection) {
        receiptSection.classList.add('is-visible');
        receiptSection.focus();
      }
      clearPhoto();
    } catch (netErr) {
      showAlert('Koneksi terganggu. Periksa jaringan internet Anda lalu coba kirim kembali.');
    } finally {
      isSubmitting = false;
      submitBtn.disabled = false;
      submitBtn.textContent = 'Kirim Presensi Kehadiran';
    }
  });
})();
