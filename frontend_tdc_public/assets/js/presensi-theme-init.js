/* ============================================================================
 * KATEGORI        : FRONTEND - PRESENSI QR (INISIALISASI TEMA)
 * FUNGSI          : Menyelaraskan preferensi tema terang/gelap sebelum render awal
 *                   halaman presensi publik untuk mencegah kedipan layar (FOUC).
 * CARI            : [CARI: tema presensi awal, dark mode presensi, FOUC presensi]
 * TITIK UBAH UTAMA: color-scheme, data-theme
 * ============================================================================ */

(function () {
  try {
    var stored = localStorage.getItem('color-scheme') || localStorage.getItem('pln_theme');
    if (!stored && localStorage.getItem('dark_theme') === 'true') stored = 'dark';
    var meta = document.querySelector('meta[name="color-scheme"]');
    if (stored === 'dark' || stored === 'light') {
      if (meta) meta.setAttribute('content', stored);
      document.documentElement.setAttribute('data-theme', stored);
    } else {
      if (meta) meta.setAttribute('content', 'light dark');
      var prefersDark = window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches;
      document.documentElement.setAttribute('data-theme', prefersDark ? 'dark' : 'light');
    }
  } catch (e) {}
})();
