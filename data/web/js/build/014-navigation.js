$(function() {
  const button = document.querySelector('.mc-menu');
  if (!button) return;
  const nav = document.getElementById('mc-nav');
  const mobile = window.matchMedia('(max-width: 900px)');
  function display(expanded) {
    button.setAttribute('aria-expanded', String(expanded));
    document.body.classList.toggle('mc-compact', !mobile.matches && !expanded);
    document.body.classList.toggle('mc-drawer', mobile.matches && expanded);
    nav.inert = mobile.matches && !expanded;
    // DataTables may need to recalculate which columns fit after a resize.
    window.dispatchEvent(new Event('resize'));
  }
  button.addEventListener('click', () => {
    const open = button.getAttribute('aria-expanded') !== 'true';
    display(open);
    if (open && mobile.matches) nav.querySelector('a').focus();
  });
  function close() {
    if (!document.body.classList.contains('mc-drawer')) return;
    display(false);
    button.focus();
  }
  document.querySelector('.mc-scrim').addEventListener('click', close);
  nav.addEventListener('click', close);
  document.addEventListener('keydown', e => { if (e.key === 'Escape') close(); });
  document.addEventListener('focusin', e => {
    if (!nav.contains(e.target) && e.target !== button && document.body.classList.contains('mc-drawer')) {
      display(false);
    }
  });
  mobile.addEventListener('change', () => display(!mobile.matches));
  display(!mobile.matches);
});
