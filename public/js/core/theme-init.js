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
