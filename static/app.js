/* Visual preferences only. No provider requests or account data in storage. */
(() => {
  const root = document.documentElement;
  const toggle = document.querySelector('.theme-toggle');
  const setTheme = (theme) => {
    root.dataset.theme = theme;
    if (toggle) {
      const label = `Cambiar a tema ${theme === 'dark' ? 'claro' : 'oscuro'}`;
      toggle.setAttribute('aria-label', label);
      toggle.title = label;
      toggle.querySelector('.theme-label').textContent = theme === 'dark' ? 'Tema claro' : 'Tema oscuro';
    }
  };
  let saved;
  try { saved = localStorage.getItem('codefy-theme'); } catch { /* Storage is optional. */ }
  setTheme(saved === 'light' ? 'light' : 'dark');
  if (toggle) {
    toggle.hidden = false;
    toggle.addEventListener('click', () => {
      const theme = root.dataset.theme === 'dark' ? 'light' : 'dark';
      setTheme(theme);
      try { localStorage.setItem('codefy-theme', theme); } catch { /* Keep this session usable. */ }
    });
  }
  const menu = document.querySelector('.navigation-disclosure');
  if (menu) {
    const mobile = matchMedia('(max-width: 900px)');
    const adapt = () => { menu.open = !mobile.matches; };
    adapt();
    mobile.addEventListener('change', adapt);
    menu.addEventListener('keydown', (event) => {
      if (event.key === 'Escape' && mobile.matches && menu.open) {
        menu.open = false;
        menu.querySelector('summary').focus();
      }
    });
  }
})();
