(function () {
  'use strict';

  function copyText(text, msg) {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(function () {
        showToast(msg || 'Berhasil disalin!');
      });
    } else {
      var t = document.createElement('textarea');
      t.value = text;
      document.body.appendChild(t);
      t.select();
      document.execCommand('copy');
      t.remove();
      showToast(msg || 'Berhasil disalin!');
    }
  }

  function showToast(msg) {
    var el = document.getElementById('toastMsg');
    if (!el) return;
    el.textContent = msg;
    el.style.display = 'block';
    setTimeout(function () {
      el.style.display = 'none';
    }, 2500);
  }

  function openZoomModal() {
    var m = document.getElementById('zoomModal');
    if (m) m.style.display = 'flex';
  }

  function closeZoomModal() {
    var m = document.getElementById('zoomModal');
    if (m) m.style.display = 'none';
  }

  document.addEventListener('keydown', function (e) {
    if (e.key === 'Escape') closeZoomModal();
  });

  document.addEventListener('DOMContentLoaded', function () {
    var basePath = '';
    try {
      var metaEl = document.querySelector('meta[name="tdc-base-path"]');
      var rawBp = window.__BASE_PATH__ || (metaEl && metaEl.getAttribute('content')) || '';
      if (rawBp && rawBp !== '/' && rawBp !== '__BASE_PATH__') {
        basePath = String(rawBp).replace(/\/+$/, '');
      }
    } catch (_e) {}
    var logo = document.querySelector('.brand-logo');
    if (logo) {
      logo.addEventListener('error', function () {
        var fallbackSrc = basePath + '/public/img/pln_logo.png';
        if (logo.getAttribute('src') !== fallbackSrc) {
          logo.setAttribute('src', fallbackSrc);
        }
      });
    }

    var previewWrap = document.getElementById('certPreviewWrap');
    if (previewWrap) {
      previewWrap.addEventListener('click', openZoomModal);
    }

    var zoomModal = document.getElementById('zoomModal');
    if (zoomModal) {
      zoomModal.addEventListener('click', closeZoomModal);
    }

    var copyUrlBtn = document.getElementById('btnCopyVerifyUrl');
    if (copyUrlBtn) {
      copyUrlBtn.addEventListener('click', function () {
        copyText(window.location.href, 'Tautan verifikasi sertifikat berhasil disalin ke clipboard!');
      });
    }

    var printBtn = document.getElementById('btnPrintVerify');
    if (printBtn) {
      printBtn.addEventListener('click', function () {
        window.print();
      });
    }

    document.querySelectorAll('.copy-cert-btn').forEach(function (btn) {
      btn.addEventListener('click', function () {
        copyText(
          btn.getAttribute('data-copy-text') || '',
          btn.getAttribute('data-copy-msg') || 'Berhasil disalin!'
        );
      });
    });
  });
})();
