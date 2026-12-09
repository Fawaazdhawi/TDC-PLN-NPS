/* ============================================================================
 * KATEGORI        : FRONTEND - PRESENSI QR PESERTA (FORM & MEDIA)
 * FUNGSI          : Kontrol tema, validasi form adaptif Internal vs Eksternal,
 *                   kamera selfie dual-path + kompresi kanvas, signature pad, & submit.
 * CARI            : [CARI: form presensi, kamera selfie presensi, tanda tangan digital, submit presensi]
 * TITIK UBAH UTAMA: updateIdentityMode, compressImageClientSide, openLiveCameraOrFallback, setupSignatureCanvas
 * ============================================================================ */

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

  // Terapkan tema aktif ke meta color-scheme dan atribut data-theme dokumen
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

  function resetFieldValidationState(el) {
    if (!el) return;
    el.classList.remove('user-invalid-fallback');
    el.setAttribute('aria-invalid', 'false');
    linkError(el, false);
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

  // 3. Adaptif Internal vs Eksternal + Split Field (NID, Unit/Divisi, Jabatan vs Asal Instansi)
  var agendaKategori = (form.getAttribute('data-kategori-pemohon') || 'INTERNAL').toUpperCase();
  var internalFieldsGroup = document.getElementById('internalFieldsGroup');
  var isEksternalCb = document.getElementById('isEksternal');
  var nidGroup = document.getElementById('nidGroup');
  var nidInput = document.getElementById('nidInput');
  var unitKerjaGroup = document.getElementById('unitKerjaGroup');
  var unitKerjaInput = document.getElementById('unitKerjaInput');
  var jabatanGroup = document.getElementById('jabatanGroup');
  var jabatanInput = document.getElementById('jabatanInput');
  var asalInstansiGroup = document.getElementById('asalInstansiGroup');
  var asalInstansiInput = document.getElementById('asalInstansiInput');

  function isGuestOrExternal() {
    if (agendaKategori === 'EKSTERNAL') return true;
    return !!(isEksternalCb && isEksternalCb.checked);
  }

  // Tampilkan atau sembunyikan kolom NID/Unit/Jabatan vs Asal Instansi sesuai mode peserta
  function updateIdentityMode() {
    var isAgendaEks = agendaKategori === 'EKSTERNAL';
    var isEks = isGuestOrExternal();

    if (internalFieldsGroup) {
      internalFieldsGroup.hidden = isAgendaEks;
    }
    if (nidGroup) nidGroup.hidden = isEks;
    if (unitKerjaGroup) unitKerjaGroup.hidden = isEks;
    if (jabatanGroup) jabatanGroup.hidden = isEks;
    if (asalInstansiGroup) asalInstansiGroup.hidden = !isEks;

    if (isEks) {
      if (nidInput) {
        nidInput.removeAttribute('required');
        nidInput.removeAttribute('minlength');
        nidInput.removeAttribute('pattern');
        resetFieldValidationState(nidInput);
      }
      if (unitKerjaInput) {
        unitKerjaInput.removeAttribute('required');
        unitKerjaInput.removeAttribute('minlength');
        resetFieldValidationState(unitKerjaInput);
      }
      if (jabatanInput) {
        jabatanInput.removeAttribute('required');
        jabatanInput.removeAttribute('minlength');
        resetFieldValidationState(jabatanInput);
      }
      if (asalInstansiInput) {
        asalInstansiInput.setAttribute('required', 'required');
        asalInstansiInput.setAttribute('minlength', '2');
      }
    } else {
      if (nidInput) {
        nidInput.setAttribute('required', 'required');
        nidInput.setAttribute('minlength', '4');
        nidInput.setAttribute('pattern', '[A-Za-z0-9._/\\-]{4,32}');
      }
      if (unitKerjaInput) {
        unitKerjaInput.setAttribute('required', 'required');
        unitKerjaInput.setAttribute('minlength', '2');
      }
      if (jabatanInput) {
        jabatanInput.setAttribute('required', 'required');
        jabatanInput.setAttribute('minlength', '2');
      }
      if (asalInstansiInput) {
        asalInstansiInput.removeAttribute('required');
        asalInstansiInput.removeAttribute('minlength');
        resetFieldValidationState(asalInstansiInput);
      }
    }
  }

  if (isEksternalCb) {
    isEksternalCb.addEventListener('change', updateIdentityMode);
  }
  updateIdentityMode();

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

  // 4. Client-Side Photo Compression (<canvas> 30-50 KB WebP / JPEG fallback) & Dual-Path Selfie Camera
  var fotoInput = document.getElementById('fotoInput');
  var fotoCameraInput = document.getElementById('fotoCameraInput');
  var fotoPickerActions = document.getElementById('fotoPickerActions');
  var fotoCameraBtn = document.getElementById('fotoCameraBtn');
  var fotoTriggerBtn = document.getElementById('fotoTriggerBtn');
  var fotoPreviewWrap = document.getElementById('fotoPreviewWrap');
  var fotoPreviewSlot = document.getElementById('fotoPreviewSlot');
  var fotoStatText = document.getElementById('fotoStatText');
  var fotoChangeBtn = document.getElementById('fotoChangeBtn');
  var fotoRemoveBtn = document.getElementById('fotoRemoveBtn');

  var cameraModal = document.getElementById('cameraModal');
  var cameraVideoEl = document.getElementById('cameraVideoEl');
  var cameraSnapBtn = document.getElementById('cameraSnapBtn');
  var cameraFlipBtn = document.getElementById('cameraFlipBtn');
  var cameraCloseBtn = document.getElementById('cameraCloseBtn');
  var cameraErrorText = document.getElementById('cameraErrorText');

  var preparedPhotoBlob = null;
  var preparedPhotoName = '';
  var previewObjectUrl = null;
  var photoBusy = false;
  var activeStream = null;
  var cameraFacingMode = 'user';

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
    if (fotoCameraInput) fotoCameraInput.value = '';
    if (fotoPreviewWrap) fotoPreviewWrap.classList.remove('is-visible');
    renderPreviewThumb(null);
    if (fotoPickerActions) fotoPickerActions.style.display = 'grid';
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

  // Kompresi foto peserta di sisi klien ke target <= 55 KB (WebP / JPEG fallback)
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
    if (fotoPreviewWrap) fotoPreviewWrap.classList.add('is-visible');
    if (fotoPickerActions) fotoPickerActions.style.display = 'none';
    if (fotoStatText) fotoStatText.textContent = 'Mengompresi foto (' + formatBytes(file.size) + ')...';
    showAlert('');

    try {
      var result = await compressImageClientSide(file);
      preparedPhotoBlob = result.blob;
      preparedPhotoName = result.filename;
      if (previewObjectUrl) URL.revokeObjectURL(previewObjectUrl);
      previewObjectUrl = URL.createObjectURL(result.blob);
      renderPreviewThumb(previewObjectUrl);
      if (fotoStatText) {
        fotoStatText.textContent = formatBytes(file.size) + ' \u2192 ' + formatBytes(result.blob.size) + ' \u00b7 Siap kirim';
      }
    } catch (err) {
      if (file.size <= 2 * 1024 * 1024) {
        preparedPhotoBlob = file;
        preparedPhotoName = file.name || 'presensi_foto.jpg';
        if (previewObjectUrl) URL.revokeObjectURL(previewObjectUrl);
        previewObjectUrl = URL.createObjectURL(file);
        renderPreviewThumb(previewObjectUrl);
        if (fotoStatText) {
          fotoStatText.textContent = formatBytes(file.size) + ' \u00b7 Akan dikompresi server';
        }
      } else {
        clearPhoto();
        showAlert('Foto gagal dikompresi dan ukurannya melebihi 2 MB. Pilih foto lain yang lebih kecil.');
      }
    } finally {
      photoBusy = false;
    }
  }

  function stopCameraStream() {
    if (activeStream) {
      try {
        activeStream.getTracks().forEach(function (t) {
          try { t.stop(); } catch (e) {}
        });
      } catch (e) {}
      activeStream = null;
    }
    if (cameraVideoEl) {
      try { cameraVideoEl.srcObject = null; } catch (e) {}
    }
  }

  function closeCameraDialog() {
    stopCameraStream();
    if (cameraModal) {
      if (typeof cameraModal.close === 'function' && cameraModal.open) {
        cameraModal.close();
      } else {
        cameraModal.removeAttribute('open');
      }
    }
  }

  async function startCameraStream(facing) {
    stopCameraStream();
    if (cameraErrorText) {
      cameraErrorText.hidden = true;
      cameraErrorText.textContent = '';
    }
    if (!navigator.mediaDevices || typeof navigator.mediaDevices.getUserMedia !== 'function') {
      throw new Error('getUserMedia unavailable');
    }
    var stream = await navigator.mediaDevices.getUserMedia({
      video: {
        facingMode: { ideal: facing || 'user' },
        width: { ideal: 1280 },
        height: { ideal: 960 }
      },
      audio: false
    });
    activeStream = stream;
    if (cameraVideoEl) {
      cameraVideoEl.srcObject = stream;
      if (typeof cameraVideoEl.play === 'function') {
        try { await cameraVideoEl.play(); } catch (e) {}
      }
    }
  }

  // Buka dialog kamera selfie langsung (getUserMedia) atau fallback ke input kamera bawaan
  async function openLiveCameraOrFallback() {
    if (!cameraModal || !navigator.mediaDevices || typeof navigator.mediaDevices.getUserMedia !== 'function') {
      if (fotoCameraInput) fotoCameraInput.click();
      return;
    }
    try {
      if (typeof cameraModal.showModal === 'function') {
        if (!cameraModal.open) cameraModal.showModal();
      } else {
        cameraModal.setAttribute('open', 'open');
      }
      await startCameraStream(cameraFacingMode);
    } catch (err) {
      closeCameraDialog();
      if (fotoCameraInput) {
        fotoCameraInput.click();
      } else {
        showAlert('Tidak dapat mengakses kamera secara langsung. Gunakan tombol Pilih dari Galeri.');
      }
    }
  }

  if (cameraModal) {
    cameraModal.addEventListener('close', function () {
      stopCameraStream();
    });
  }
  if (cameraCloseBtn) {
    cameraCloseBtn.addEventListener('click', closeCameraDialog);
  }
  if (cameraFlipBtn) {
    cameraFlipBtn.addEventListener('click', async function () {
      cameraFacingMode = cameraFacingMode === 'user' ? 'environment' : 'user';
      try {
        await startCameraStream(cameraFacingMode);
      } catch (err) {
        if (cameraErrorText) {
          cameraErrorText.textContent = 'Kamera alternatif tidak tersedia pada perangkat ini.';
          cameraErrorText.hidden = false;
        }
      }
    });
  }
  if (cameraSnapBtn) {
    cameraSnapBtn.addEventListener('click', async function () {
      if (!cameraVideoEl || !cameraVideoEl.videoWidth || !cameraVideoEl.videoHeight) return;
      var vw = cameraVideoEl.videoWidth;
      var vh = cameraVideoEl.videoHeight;
      var snapCanvas = document.createElement('canvas');
      snapCanvas.width = vw;
      snapCanvas.height = vh;
      var ctx = snapCanvas.getContext('2d');
      ctx.drawImage(cameraVideoEl, 0, 0, vw, vh);
      var blob = await canvasToBlobAsync(snapCanvas, 'image/jpeg', 0.88);
      closeCameraDialog();
      if (blob) {
        var fileObj = new File([blob], 'selfie_presensi.jpg', { type: 'image/jpeg' });
        await handlePhotoSelected(fileObj);
      }
    });
  }

  if (fotoCameraBtn) {
    fotoCameraBtn.addEventListener('click', openLiveCameraOrFallback);
  }
  if (fotoTriggerBtn) {
    fotoTriggerBtn.addEventListener('click', function () { if (fotoInput) fotoInput.click(); });
  }
  if (fotoChangeBtn) {
    fotoChangeBtn.addEventListener('click', clearPhoto);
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
  if (fotoCameraInput) {
    fotoCameraInput.addEventListener('change', function () {
      if (fotoCameraInput.files && fotoCameraInput.files[0]) {
        handlePhotoSelected(fotoCameraInput.files[0]);
      }
    });
  }

  // 5. Touchscreen Signature Pad (Pointer Events + DPR <= 2 + quadraticCurveTo + Transparent PNG)
  var sigCanvas = document.getElementById('signatureCanvas');
  var sigClearBtn = document.getElementById('signatureClearBtn');
  var sigStatus = document.getElementById('signatureStatus');
  var sigCtx = null;
  var sigDrawing = false;
  var sigActivePointerId = null;
  var sigLastPt = null;
  var sigMidPt = null;
  var sigPointCount = 0;

  function updateSignatureStatus() {
    if (!sigStatus) return;
    if (sigPointCount >= 6) {
      sigStatus.textContent = 'Tanda tangan siap';
      sigStatus.classList.add('sig-status--ready');
    } else {
      sigStatus.textContent = 'Belum ditandatangani';
      sigStatus.classList.remove('sig-status--ready');
    }
  }

  // Siapkan kanvas tanda tangan beresolusi HiDPI (DPR <= 2) untuk pointer/touch
  function setupSignatureCanvas(preserveClear) {
    if (!sigCanvas) return;
    var rect = sigCanvas.getBoundingClientRect();
    var cssW = Math.max(240, Math.round(rect.width || 360));
    var cssH = Math.max(140, Math.round(rect.height || 164));
    var dpr = Math.min(window.devicePixelRatio || 1, 2);
    sigCanvas.width = Math.round(cssW * dpr);
    sigCanvas.height = Math.round(cssH * dpr);
    sigCtx = sigCanvas.getContext('2d');
    if (sigCtx) {
      sigCtx.setTransform(dpr, 0, 0, dpr, 0, 0);
      sigCtx.lineCap = 'round';
      sigCtx.lineJoin = 'round';
      sigCtx.strokeStyle = '#072440';
      sigCtx.lineWidth = 2.4;
      if (preserveClear) {
        sigCtx.clearRect(0, 0, cssW, cssH);
      }
    }
  }

  function clearSignature() {
    sigDrawing = false;
    sigActivePointerId = null;
    sigLastPt = null;
    sigMidPt = null;
    sigPointCount = 0;
    if (sigCanvas && sigCtx) {
      sigCtx.save();
      sigCtx.setTransform(1, 0, 0, 1, 0, 0);
      sigCtx.clearRect(0, 0, sigCanvas.width, sigCanvas.height);
      sigCtx.restore();
    }
    updateSignatureStatus();
  }

  function getCanvasPoint(ev) {
    var rect = sigCanvas.getBoundingClientRect();
    return {
      x: ev.clientX - rect.left,
      y: ev.clientY - rect.top
    };
  }

  if (sigCanvas) {
    setupSignatureCanvas(true);
    updateSignatureStatus();

    sigCanvas.addEventListener('pointerdown', function (ev) {
      if (ev.button !== undefined && ev.button !== 0 && ev.pointerType === 'mouse') return;
      ev.preventDefault();
      if (!sigCtx) setupSignatureCanvas(false);
      sigDrawing = true;
      sigActivePointerId = ev.pointerId;
      if (typeof sigCanvas.setPointerCapture === 'function') {
        try { sigCanvas.setPointerCapture(ev.pointerId); } catch (e) {}
      }
      var pt = getCanvasPoint(ev);
      sigLastPt = pt;
      sigMidPt = pt;
      sigPointCount += 1;
      sigCtx.beginPath();
      sigCtx.moveTo(pt.x, pt.y);
      sigCtx.lineTo(pt.x + 0.01, pt.y + 0.01);
      sigCtx.stroke();
      updateSignatureStatus();
    });

    sigCanvas.addEventListener('pointermove', function (ev) {
      if (!sigDrawing || ev.pointerId !== sigActivePointerId || !sigCtx) return;
      ev.preventDefault();
      var pt = getCanvasPoint(ev);
      var newMid = {
        x: (sigLastPt.x + pt.x) / 2,
        y: (sigLastPt.y + pt.y) / 2
      };
      sigCtx.beginPath();
      sigCtx.moveTo(sigMidPt.x, sigMidPt.y);
      sigCtx.quadraticCurveTo(sigLastPt.x, sigLastPt.y, newMid.x, newMid.y);
      sigCtx.stroke();
      sigLastPt = pt;
      sigMidPt = newMid;
      sigPointCount += 1;
      updateSignatureStatus();
    });

    function finishStroke(ev) {
      if (!sigDrawing || ev.pointerId !== sigActivePointerId) return;
      sigDrawing = false;
      sigActivePointerId = null;
      if (typeof sigCanvas.releasePointerCapture === 'function') {
        try { sigCanvas.releasePointerCapture(ev.pointerId); } catch (e) {}
      }
      updateSignatureStatus();
    }

    sigCanvas.addEventListener('pointerup', finishStroke);
    sigCanvas.addEventListener('pointercancel', finishStroke);
  }

  if (sigClearBtn) {
    sigClearBtn.addEventListener('click', clearSignature);
  }

  // 6. Submit Handler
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

  // Kirim data presensi (identitas, foto terkompresi, dan PNG TTD transparan) ke API publik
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
      if (fotoCameraBtn) fotoCameraBtn.focus();
      return;
    }

    if (sigCanvas && sigPointCount < 6) {
      showAlert('Mohon bubuhkan tanda tangan digital Anda pada kotak yang tersedia sebelum mengirim presensi.');
      sigCanvas.scrollIntoView({ behavior: 'smooth', block: 'center' });
      return;
    }

    var sigBlob = sigCanvas ? await canvasToBlobAsync(sigCanvas, 'image/png', 1.0) : null;
    if (sigCanvas && !sigBlob) {
      showAlert('Gagal memproses tanda tangan digital. Silakan ulangi tanda tangan Anda.');
      return;
    }

    isSubmitting = true;
    submitBtn.disabled = true;
    submitBtn.textContent = 'Mengirim Presensi...';

    try {
      var isEks = isGuestOrExternal();
      var fd = new FormData();
      fd.append('nama_lengkap', document.getElementById('namaLengkap').value.trim());
      fd.append('is_eksternal', isEks ? '1' : '0');
      if (isEks) {
        var asalVal = asalInstansiInput ? asalInstansiInput.value.trim() : '';
        fd.append('nid', '');
        fd.append('unit_kerja', '');
        fd.append('jabatan', '');
        fd.append('asal_instansi', asalVal);
        fd.append('unit_bidang', asalVal);
      } else {
        var ukVal = unitKerjaInput ? unitKerjaInput.value.trim() : '';
        var jbVal = jabatanInput ? jabatanInput.value.trim() : '';
        fd.append('nid', nidInput ? nidInput.value.trim() : '');
        fd.append('unit_kerja', ukVal);
        fd.append('jabatan', jbVal);
        fd.append('asal_instansi', '');
        fd.append('unit_bidang', ukVal + (jbVal ? ' \u2014 ' + jbVal : ''));
      }
      fd.append('email', document.getElementById('emailInput').value.trim());
      fd.append('no_hp', document.getElementById('noHpInput').value.trim());
      fd.append('website', document.getElementById('hpWebsite').value || '');
      if (preparedPhotoBlob) {
        fd.append('foto', preparedPhotoBlob, preparedPhotoName || 'presensi_foto.webp');
      }
      if (sigBlob) {
        fd.append('tanda_tangan', sigBlob, 'tanda_tangan.png');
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
        var alertEl = document.getElementById('formAlert');
        if (alertEl) alertEl.scrollIntoView({ behavior: 'smooth', block: 'center' });
        return;
      }

      var d = payload.data || {};
      document.getElementById('rcpTimestamp').textContent = d.submitted_at_wib || d.tgl_presensi || '-';
      document.getElementById('rcpNama').textContent = d.nama_lengkap || '-';
      document.getElementById('rcpNid').textContent = d.is_eksternal ? (d.nid + ' (Eksternal)') : (d.nid || '-');
      var unitDisplay = d.asal_instansi
        ? d.asal_instansi
        : (d.unit_kerja ? (d.unit_kerja + (d.jabatan ? ' \u2014 ' + d.jabatan : '')) : (d.unit_bidang || '-'));
      document.getElementById('rcpUnit').textContent = unitDisplay;
      document.getElementById('rcpEmail').textContent = d.email || '-';
      document.getElementById('rcpFoto').textContent = d.has_foto
        ? ('Tersimpan (' + formatBytes(d.foto_size_bytes || 0) + ')')
        : 'Tidak melampirkan foto';
      var rcpTtd = document.getElementById('rcpTtd');
      if (rcpTtd) {
        rcpTtd.textContent = d.has_ttd
          ? ('Tersimpan (' + formatBytes(d.ttd_size_bytes || 0) + ')')
          : '-';
      }

      if (formSection) formSection.style.display = 'none';
      if (receiptSection) {
        receiptSection.classList.add('is-visible');
        receiptSection.focus();
      }
      clearPhoto();
      clearSignature();
    } catch (netErr) {
      showAlert('Koneksi terganggu. Periksa jaringan internet Anda lalu coba kirim kembali.');
    } finally {
      isSubmitting = false;
      submitBtn.disabled = false;
      submitBtn.textContent = 'Kirim Presensi Kehadiran';
    }
  });
})();
