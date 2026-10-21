/* Apply a saved theme before first paint. Self-hosted; CSP-safe. */
(function () {
  try {
    var saved = localStorage.getItem('lp-theme');
    if (saved === 'dark' || saved === 'light') {
      document.documentElement.setAttribute('data-theme', saved);
    }
  } catch (err) {
    /* localStorage may be blocked; system preference still applies. */
  }
})();
