/* ============================================================================
 * KATEGORI        : FRONTEND CORE - INISIALISASI TEMA AWAL
 * FUNGSI          : Menerapkan tema gelap/terang sebelum render pertama untuk
 *                   mencegah flash visual saat halaman Monitoring dimuat.
 * CARI            : [CARI: tema awal, dark mode init, cegah flash tema]
 * TITIK UBAH UTAMA: IIFE baca pln_theme dari localStorage dan preferensi OS
 * ============================================================================ */

(function () {
  try {
    var t = localStorage.getItem('pln_theme');
    if (!t && localStorage.getItem('dark_theme') !== null) {
      t = localStorage.getItem('dark_theme') === 'true' ? 'dark' : 'light';
    }
    if (t === 'dark' || (!t && window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches)) {
      document.documentElement.setAttribute('data-theme', 'dark');
    }
  } catch (e) {}
})();
