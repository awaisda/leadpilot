document.addEventListener('DOMContentLoaded', () => {
  const hDash = document.getElementById('chat-history-dash');
  if (hDash) hDash.scrollTop = hDash.scrollHeight;

  const hChat = document.getElementById('chat-history');
  if (hChat) hChat.scrollTop = hChat.scrollHeight;

  const root = document.documentElement;
  const toggle = document.querySelector('[data-theme-toggle]');
  const label = document.querySelector('[data-theme-label]');
  const systemDark = window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches;

  function currentTheme() {
    const explicit = root.getAttribute('data-theme');
    if (explicit === 'dark' || explicit === 'light') return explicit;
    return systemDark ? 'dark' : 'light';
  }

  function renderTheme() {
    if (!label) return;
    label.textContent = currentTheme() === 'dark' ? 'Light' : 'Dark';
  }

  if (toggle) {
    renderTheme();
    toggle.addEventListener('click', () => {
      const next = currentTheme() === 'dark' ? 'light' : 'dark';
      root.setAttribute('data-theme', next);
      try {
        localStorage.setItem('lp-theme', next);
      } catch (err) {
        /* ignore blocked storage */
      }
      renderTheme();
    });
  }

  const menu = document.querySelector('[data-menu-toggle]');
  const sidebar = document.getElementById('sidebar');
  if (menu && sidebar) {
    menu.addEventListener('click', () => {
      const open = sidebar.classList.toggle('is-open');
      menu.setAttribute('aria-expanded', open ? 'true' : 'false');
    });
  }
});
