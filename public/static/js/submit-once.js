/* Every form is sent once (server: app/utils/submit_once.py): a post gets a one-time token (_once) and its buttons
   are off until the answer (a few seconds for a file). Forms sent with fetch handle their own buttons. */
(function () {
  'use strict';
  const WAIT_MS = 20000;              // a page that never answers: the buttons come back after this
  const token = () => {
    const a = new Uint8Array(16);
    (window.crypto || window.msCrypto).getRandomValues(a);
    return Array.from(a, b => b.toString(16).padStart(2, '0')).join('');
  };
  function release(form) {
    delete form.dataset.cwSending;
    form.querySelectorAll('[data-cw-held]').forEach(b => { b.disabled = false; delete b.dataset.cwHeld; });
  }
  function hold(form) {
    form.querySelectorAll('button[type="submit"], button:not([type]), input[type="submit"]').forEach(b => {
      if (!b.disabled) { b.disabled = true; b.dataset.cwHeld = '1'; }
    });
    const stays = form.target && form.target !== '_self';
    clearTimeout(form._cwOnce);
    form._cwOnce = setTimeout(() => release(form), stays ? 3000 : WAIT_MS);
  }
  // first, before anything else: a second press of a form already on its way stops here
  document.addEventListener('submit', e => {
    const form = e.target;
    if (!(form instanceof HTMLFormElement) || (form.method || '').toLowerCase() !== 'post') return;
    if (form.dataset.cwSending) { e.preventDefault(); e.stopImmediatePropagation(); }
  }, true);
  // last, once the page's own checks have let it through (on window: after every handler on the document)
  window.addEventListener('submit', e => {
    const form = e.target;
    if (e.defaultPrevented || !(form instanceof HTMLFormElement) || (form.method || '').toLowerCase() !== 'post') return;
    let input = form.querySelector('input[name="_once"]');
    if (!input) {
      input = document.createElement('input');
      input.type = 'hidden'; input.name = '_once'; input.value = token();
      form.appendChild(input);
    }
    form.dataset.cwSending = '1';
    setTimeout(() => hold(form), 0);             // (after the browser has read which button was pressed)
  });
  // Back to a page kept by the browser: its forms are free again, with new tokens (what was sent was sent)
  window.addEventListener('pageshow', e => {
    if (!e.persisted) return;
    document.querySelectorAll('form[data-cw-sending]').forEach(release);
    document.querySelectorAll('input[name="_once"]').forEach(i => { i.value = token(); });
  });
})();
