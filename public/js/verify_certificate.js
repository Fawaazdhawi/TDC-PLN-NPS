/* ============================================================================
 * KATEGORI        : FRONTEND - VERIFIKASI SERTIFIKAT PUBLIK
 * FUNGSI          : Skrip standalone halaman verifikasi QR sertifikat (salin kode
 *                   atau tautan, toast umpan balik, dan fallback logo subpath).
 * CARI            : [CARI: verifikasi sertifikat publik, salin kode verifikasi, fallback logo]
 * TITIK UBAH UTAMA: copyText, showToast
 * ============================================================================ */

(function () {
  'use strict';

  /* Salin teks ke clipboard modern dengan fallback textarea untuk peramban lama. */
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

  /* Tampilkan notifikasi toast ringan selama 2.5 detik di halaman verifikasi. */
  function showToast(msg) {
    var el = document.getElementById('toastMsg');
    if (!el) return;
    el.textContent = msg;
    el.style.display = 'block';
    setTimeout(function () {
      el.style.display = 'none';
    }, 2500);
  }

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
