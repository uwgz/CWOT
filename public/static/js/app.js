/* Shared page behaviour: tooltips, sidebar, theme, account menu, toasts, password eye, spinners, pop-ups. */
(function () {
  'use strict';
  const $ = id => document.getElementById(id);
  const store = {
    get(k) { try { return localStorage.getItem(k); } catch (e) { return null; } },
    set(k, v) { try { localStorage.setItem(k, v); } catch (e) { /* storage blocked */ } }
  };
  const svg = (paths, cls) => `<svg class="shrink-0 ${cls}" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">${paths}</svg>`;
  const ICON_CHECK = svg('<path d="M4 12l5 5L20 6"/>', 'text-emerald-500');
  const ICON_WARN = svg('<path d="M12 3l9 16H3z"/><path d="M12 10v4M12 17h.01"/>', 'text-red-500');
  const ICON_INFO = svg('<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8h.01"/>', 'text-blue-400');

  /* ---------- Tooltips: data-tip (plain text) or data-tip-html (trusted markup) ---------- */
  const tip = $('tip');
  let tipTarget = null;
  const sidebar = $('sidebar');
  function hideTip() { if (tip) tip.classList.remove('show'); tipTarget = null; }
  function placeTip(x, y) {
    const r = tip.getBoundingClientRect(), pad = 14;
    let lx = x + pad, ly = y + pad;
    if (lx + r.width > innerWidth - 8) lx = x - r.width - pad;
    if (ly + r.height > innerHeight - 8) ly = y - r.height - pad;
    tip.style.left = Math.max(8, lx) + 'px';
    tip.style.top = Math.max(8, ly) + 'px';
  }
  if (tip) {
    document.addEventListener('pointerover', e => {
      let t = e.target.closest('[data-tip], [data-tip-html]');
      if (t && t.dataset.navtip && sidebar && !sidebar.classList.contains('collapsed')) t = null;
      if (t === tipTarget) return;
      if (!t) { hideTip(); return; }
      tipTarget = t;
      if (t.hasAttribute('data-tip-html')) tip.innerHTML = t.getAttribute('data-tip-html');
      else tip.textContent = t.getAttribute('data-tip');
      tip.classList.add('show');
      placeTip(e.clientX, e.clientY);
    });
    document.addEventListener('pointermove', e => { if (tipTarget) placeTip(e.clientX, e.clientY); });
    document.addEventListener('pointerleave', hideTip);
    document.addEventListener('scroll', hideTip, true);
  }

  /* ---------- Sidebar: an expanding icon rail on large screens; a full overlay on phones ---------- */
  if (sidebar && document.querySelector('[data-side-toggle]')) {
    const phone = matchMedia('(max-width: 767.98px)');
    const scrim = $('sideScrim');
    const setCollapsed = c => {
      sidebar.classList.toggle('collapsed', c);
      document.querySelectorAll('[data-side-toggle]').forEach(t => t.setAttribute('aria-expanded', String(!c)));
      if (scrim) scrim.hidden = c || !phone.matches;
    };
    const restore = () => setCollapsed(phone.matches || store.get('countwell-sidebar') !== 'open');
    restore();
    document.addEventListener('cw:page', () => setCollapsed(sidebar.classList.contains('collapsed')));   // new buttons: right state
    document.addEventListener('click', e => {           // one listener for every menu button, also ones a new page brings
      if (!e.target.closest('[data-side-toggle]')) return;
      const collapse = !sidebar.classList.contains('collapsed');
      setCollapsed(collapse);
      if (!phone.matches) store.set('countwell-sidebar', collapse ? 'closed' : 'open');
    });
    document.addEventListener('click', e => {
      if (!phone.matches || sidebar.classList.contains('collapsed')) return;
      if (e.target.closest('[data-side-close]') || e.target.closest('#sidebar a[href]')) setCollapsed(true);
    });
    document.addEventListener('keydown', e => {
      if (e.key === 'Escape' && phone.matches && !sidebar.classList.contains('collapsed')) setCollapsed(true);
    });
    phone.addEventListener('change', restore);          // rotating a tablet / resizing a window

    // Sections (Business ▾, People ▾ …): which ones are closed is kept in a cookie, so every page is drawn that way
    const closedSections = () => (document.cookie.match(/(?:^|; )cw-nav-closed=([^;]*)/) || [, ''])[1].split(',').filter(Boolean);
    const showSections = () => {
      const closed = closedSections();
      sidebar.querySelectorAll('[data-nav-section]').forEach(s => {
        const shut = closed.includes(s.dataset.navSection) && !s.querySelector('[aria-current="page"]');
        s.toggleAttribute('data-closed', shut);
        s.querySelector('[data-nav-toggle]').setAttribute('aria-expanded', String(!shut));
      });
    };
    document.addEventListener('cw:page', showSections);   // (a page loaded ahead of time may have the old ones)
    sidebar.addEventListener('click', e => {
      const head = e.target.closest('[data-nav-toggle]');
      if (!head) return;
      const key = head.parentElement.dataset.navSection;
      const closed = closedSections().filter(k => k !== key);
      if (!head.parentElement.hasAttribute('data-closed')) closed.push(key);
      document.cookie = `cw-nav-closed=${closed.join(',')}; path=/; max-age=31536000; samesite=lax`;
      head.parentElement.toggleAttribute('data-closed');
      head.setAttribute('aria-expanded', String(!head.parentElement.hasAttribute('data-closed')));
    });
  }

  /* ---------- Theme (light / dark, remembered) ---------- */
  /* Any button with data-theme-toggle (see theme_toggle in _ui.html): on every page, signed in or not */
  document.addEventListener('click', e => {
    if (!e.target.closest('[data-theme-toggle]')) return;
    const root = document.documentElement;
    const dark = root.dataset.theme ? root.dataset.theme === 'dark' : matchMedia('(prefers-color-scheme: dark)').matches;
    root.dataset.theme = dark ? 'light' : 'dark';
    try { localStorage.setItem('countwell-theme', root.dataset.theme); } catch (err) {}   // every tab follows (layout.html)
    hideTip();
  });

  /* ---------- Account menu ---------- */
  const avatarBtn = $('avatarBtn'), menuPop = $('menuPop');
  if (avatarBtn && menuPop) {
    avatarBtn.addEventListener('click', e => { e.stopPropagation(); hideTip(); menuPop.hidden = !menuPop.hidden; });
    document.addEventListener('click', e => { if (!e.target.closest('#menuPop')) menuPop.hidden = true; });
    document.addEventListener('keydown', e => { if (e.key === 'Escape') menuPop.hidden = true; });
  }

  /* ---------- Password show / hide ---------- */
  document.addEventListener('click', e => {
    const btn = e.target.closest('[data-eye]'); if (!btn) return;
    const input = document.getElementById(btn.dataset.eye);
    if (input) input.type = input.type === 'password' ? 'text' : 'password';
  });

  /* ---------- Ask before risky actions (our own pop-up) ----------
     On a <form> or its submit button: data-confirm (title), data-confirm-text, data-confirm-ok, data-confirm-tone="danger".
     In code: Countwell.ask({title, text, ok, tone}).then(yes => …) */
  const ICONS_ASK = {
    danger: '<path d="M12 3l9 16H3z"/><path d="M12 10v4M12 17h.01"/>',
    info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8h.01"/>',
  };
  let askBox = null, askDone = null;
  function buildAsk() {
    const wrap = document.createElement('div');
    wrap.className = 'modal-bg z-[70]'; wrap.id = 'askBox'; wrap.hidden = true;
    wrap.innerHTML = `
      <div class="modal max-w-[420px]" role="alertdialog" aria-modal="true" aria-labelledby="askTitle" aria-describedby="askText">
        <div class="flex gap-3.5 px-5 pt-5 pb-4">
          <span class="grid size-10 flex-none place-items-center rounded-full" data-ask-icon></span>
          <div class="min-w-0 pt-0.5">
            <h3 class="text-base font-semibold" id="askTitle"></h3>
            <p class="mt-1 text-[13px] leading-relaxed text-muted empty:hidden" id="askText"></p>
          </div>
        </div>
        <div class="m-foot">
          <button type="button" class="btn" data-ask="no">Cancel</button>
          <button type="button" class="btn" data-ask="yes"></button>
        </div>
      </div>`;
    document.body.appendChild(wrap);
    wrap.addEventListener('mousedown', e => { if (e.target === wrap) closeAsk(false); });
    wrap.addEventListener('click', e => { const b = e.target.closest('[data-ask]'); if (b) closeAsk(b.dataset.ask === 'yes'); });
    wrap.addEventListener('keydown', e => {
      if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); closeAsk(false); }
      if (e.key === 'Tab') {                         // keep the keyboard inside the pop-up
        const btns = [...wrap.querySelectorAll('button')], i = btns.indexOf(document.activeElement);
        e.preventDefault(); btns[(i + (e.shiftKey ? btns.length - 1 : 1)) % btns.length].focus();
      }
    });
    return wrap;
  }
  let askReturnFocus = null;
  function closeAsk(answer) {
    if (!askBox || askBox.hidden) return;
    askBox.hidden = true;
    const done = askDone; askDone = null;
    if (askReturnFocus && askReturnFocus.focus) askReturnFocus.focus();
    if (done) done(answer);
  }
  function ask(opts) {
    askBox = askBox || buildAsk();
    if (askDone) askDone(false);
    const danger = opts.tone === 'danger';
    askBox.querySelector('#askTitle').textContent = opts.title || 'Are you sure?';
    askBox.querySelector('#askText').textContent = opts.text || '';
    const icon = askBox.querySelector('[data-ask-icon]');
    icon.className = 'grid size-10 flex-none place-items-center rounded-full ' + (danger ? 'bg-bad-soft text-bad' : 'bg-brand-soft text-brand');
    icon.innerHTML = svg(danger ? ICONS_ASK.danger : ICONS_ASK.info, '');
    const yes = askBox.querySelector('[data-ask=yes]');
    yes.className = 'btn ' + (danger ? 'btn-danger' : 'btn-pri');
    yes.textContent = opts.ok || 'OK';
    askReturnFocus = document.activeElement;
    hideTip();
    askBox.hidden = false;
    setTimeout(() => yes.focus(), 0);
    return new Promise(resolve => { askDone = resolve; });
  }
  document.addEventListener('submit', e => {
    const form = e.target, btn = e.submitter;
    const src = btn && btn.dataset.confirm ? btn : (form.dataset && form.dataset.confirm ? form : null);
    if (!src) return;
    if (form._askedOk) { form._askedOk = false; return; }          // answered Yes: let it go through
    e.preventDefault(); e.stopImmediatePropagation();
    ask({ title: src.dataset.confirm, text: src.dataset.confirmText, ok: src.dataset.confirmOk, tone: src.dataset.confirmTone })
      .then(yes => {
        if (!yes) return;
        form._askedOk = true;
        if (form.requestSubmit) form.requestSubmit(btn && btn.form === form ? btn : undefined);
        else { if (btn && btn.formAction) form.action = btn.formAction; form.submit(); }
      });
  }, true);

  /* ---------- Spinner on submit (forms with data-loading="Signing in…") ---------- */
  document.addEventListener('submit', e => {                // (bubbling: runs after the page's own checks)
    const form = e.target;
    if (e.defaultPrevented || !form.matches || !form.matches('form[data-loading]')) return;
    const btn = e.submitter || form.querySelector('button[type=submit]');
    if (!btn) return;
    setTimeout(() => {
      if (e.defaultPrevented) return;
      btn.disabled = true;
      btn.innerHTML = '<span class="inline-block size-4 animate-spin rounded-full border-2 border-current/40 border-t-current"></span> ' + form.dataset.loading;
    }, 0);
  });

  /* ---------- Toasts (also shows Flask flash messages) ---------- */
  function toast(message, kind) {
    const t = $('toast'); if (!t) return;
    t.innerHTML = (kind === 'error' ? ICON_WARN : kind === 'info' ? ICON_INFO : ICON_CHECK) + '<span></span>';
    t.querySelector('span').textContent = message;
    requestAnimationFrame(() => t.classList.add('show'));
    clearTimeout(t._h);
    t._h = setTimeout(() => t.classList.remove('show'), 3500);
  }
  function showFlashes(el) {
    if (!el) return;
    try {
      const list = JSON.parse(el.textContent);
      list.forEach(([kind, msg], i) => setTimeout(() => toast(msg, kind), i * 3700));
    } catch (e) { /* ignore */ }
  }
  showFlashes($('flashes'));

  /* ---------- Modal helper (used by the pop-ups in later steps) ---------- */
  function openModal(html) {
    const root = $('modalRoot'); if (!root) return null;
    hideTip();
    root.innerHTML = `<div class="modal-bg" id="mbg">${html}</div>`;
    $('mbg').addEventListener('mousedown', e => { if (e.target.id === 'mbg') closeModal(); });
    root.querySelectorAll('[data-close]').forEach(b => b.addEventListener('click', closeModal));
    const first = root.querySelector('.m-body input:not([readonly]):not([type=checkbox]):not([type=hidden]), .m-body select');
    if (first) first.focus();
    return root.querySelector('.modal');
  }
  function closeModal() { const root = $('modalRoot'); if (root) root.innerHTML = ''; hideTip(); }
  document.addEventListener('keydown', e => { if (e.key === 'Escape' && $('mbg')) closeModal(); });

  /* ---------- Pop-ups written into the page (<div class="modal-bg" id="..." hidden>) ---------- */
  function showModal(id) {
    const m = $(id); if (!m) return;
    hideTip(); m.hidden = false;
    if (m.contains(document.activeElement)) return;   // a page script already put the cursor somewhere in it
    const first = m.querySelector('.m-body input:not([readonly]):not([type=checkbox]):not([type=hidden]):not([type=file]), .m-body select');
    if (first) first.focus();
  }
  function hideModal(m) { if (m && m.id !== 'mbg') m.hidden = true; }
  document.addEventListener('click', e => {
    const opener = e.target.closest('[data-open-modal]');
    if (opener) {
      e.preventDefault();
      if (opener.hasAttribute('data-close')) hideModal(opener.closest('.modal-bg'));
      showModal(opener.dataset.openModal);
      return;
    }
    const closer = e.target.closest('[data-close]');
    if (closer) hideModal(closer.closest('.modal-bg'));
  });
  document.addEventListener('mousedown', e => {      // a click outside closes it, except a pop-up that stays (data-stay)
    if (e.target.classList && e.target.classList.contains('modal-bg') && !e.target.hasAttribute('data-stay')) hideModal(e.target);
  });
  document.addEventListener('keydown', e => {
    if (e.key !== 'Escape') return;           // a pop-up opened on top of another closes first
    const open = document.querySelectorAll('.modal-bg:not([hidden])');
    if (open.length && !open[open.length - 1].hasAttribute('data-stay')) hideModal(open[open.length - 1]);
  });
  const openOnLoad = () => {
    const m = document.querySelector('.modal-bg[data-autofocus]:not([hidden])');
    if (m) showModal(m.id);
  };
  openOnLoad();

  /* ---------- Long lists, 10 at a time: <tbody data-more="stock"> with [data-more-item] rows, and a
     <div data-more-button="stock"> per list; each press shows 10 more of each ---------- */
  const MORE_STEP = 10, moreShown = {};
  function pageMore() {
    const groups = {};
    document.querySelectorAll('[data-more]').forEach(box => { (groups[box.dataset.more] = groups[box.dataset.more] || []).push(box); });
    Object.keys(groups).forEach(name => {
      const key = location.pathname + '|' + name;
      const shown = moreShown[key] || MORE_STEP;
      let left = false;
      groups[name].forEach(box => {
        const all = [...box.children].filter(x => x.hasAttribute('data-more-item'));
        const searching = box.dataset.filtering === '1';        // a search shows every match
        const items = all.filter(x => !x.hasAttribute('data-filtered'));
        all.forEach(x => { if (x.hasAttribute('data-filtered')) x.hidden = true; });
        items.forEach((x, i) => { x.hidden = !searching && i >= shown; });
        if (!searching && items.length > shown) left = true;
      });
      document.querySelectorAll(`[data-more-button="${name}"]`).forEach(b => {
        b.hidden = !left;
        const btn = b.querySelector('button');
        if (btn && !btn.dataset.moreReady) {
          btn.dataset.moreReady = '1';
          btn.addEventListener('click', () => { moreShown[key] = (moreShown[key] || MORE_STEP) + MORE_STEP; pageMore(); });
        }
      });
    });
  }
  pageMore();
  document.addEventListener('cw:page', pageMore);

  /* ---------- <input data-filter="tbodyId">: filter the rows on the page as you type (accents and case ignored) ---------- */
  // (and 79,350 is 79350: numbers are found with or without their thousands commas)
  const plainText = t => (t || '').toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/(\d),(?=\d{3})/g, '$1');
  // Typos forgiven when nothing matches exactly ("cemnt" → "Cement 50kg"): trigrams, as app/utils/search.py
  const grams = w => { const s = new Set(), p = `  ${w} `; for (let i = 0; i < p.length - 2; i++) s.add(p.slice(i, i + 3)); return s; };
  function closeTo(word, text) {                           // how well the word matches its best word (or two) of text
    const g = grams(word), parts = text.split(/[^a-z0-9]+/).filter(Boolean);
    parts.push(...parts.slice(0, -1).map((p, i) => p + ' ' + parts[i + 1]));
    let best = 0;
    for (const part of parts) {
      const h = new Set(); part.split(' ').forEach(x => grams(x).forEach(y => h.add(y)));
      let same = 0; g.forEach(x => { if (h.has(x)) same++; });
      best = Math.max(best, same / g.size);
    }
    return best;
  }
  const CLOSE = 0.5;
  const hasWord = (said, w, close) => said.includes(w) || (close && w.length >= 4 && closeTo(w, said) >= CLOSE);
  // …together with a <select data-filter-type="tbodyId">: only the rows whose data-type is the one chosen
  function filterRows(body) {
    const box = document.querySelector(`input[data-filter="${body.id}"]`);
    const kind = document.querySelector(`select[data-filter-type="${body.id}"]`);
    const words = plainText(box ? box.value : '').split(/\s+/).filter(Boolean);
    const want = kind ? kind.value : '';
    let shown = 0;
    const rows = [...body.children].filter(row => !row.hasAttribute('data-filter-empty'));
    const text = row => plainText([...(row.cells || row.children)].filter(c => !c.classList.contains('row-actions')).map(c => c.textContent).join(' '));
    const pass = close => rows.map(row => (!words.length || words.every(w => hasWord(text(row), w, close))) && (!want || (row.dataset.type || '') === want));
    let oks = pass(false);
    if (words.length && !oks.some(Boolean) && words.some(w => w.length >= 4)) oks = pass(true);   // nothing exact: typos forgiven
    rows.forEach((row, i) => {
      row.toggleAttribute('data-filtered', !oks[i]);
      if (!body.hasAttribute('data-more')) row.hidden = !oks[i];
      if (oks[i]) shown++;
    });
    body.dataset.filtering = words.length || want ? '1' : '';
    let none = body.querySelector('[data-filter-empty]');
    if (!none) {
      none = document.createElement('tr'); none.setAttribute('data-filter-empty', '');
      const td = document.createElement('td'); td.colSpan = 20; td.className = 'text-center text-sm text-muted';
      td.textContent = body.dataset.filterNone || 'Nothing matches.'; none.appendChild(td); body.appendChild(none);
    }
    none.hidden = shown > 0;
    pageMore();
  }
  document.addEventListener('input', e => {
    const box = e.target.closest('input[data-filter], select[data-filter-type]'); if (!box) return;
    const body = document.getElementById(box.dataset.filter || box.dataset.filterType); if (body) filterRows(body);
  });

  /* ---------- A link from a message (⋮ › Chat): #find=S-INV-12 lights up that line on the page ---------- */
  function findFromLink() {
    const m = location.hash.match(/^#find=(.+)$/); if (!m) return;
    let key = ''; try { key = decodeURIComponent(m[1]).trim(); } catch (e) { return; }
    if (!key) return;
    const rows = [...document.querySelectorAll('#cwMain tbody tr, #cwMain [data-row]')];
    const hit = rows.find(r => [...r.querySelectorAll('.font-mono')].some(x => x.textContent.trim() === key))
             || rows.find(r => r.textContent.includes(key));
    if (hit && hit.hidden) hit.hidden = false;
    if (!hit) { toast(document.body.dataset.findMissing || 'That line is not on this page any more.', 'info'); return; }
    hit.scrollIntoView({ block: 'center', behavior: 'smooth' });
    hit.classList.add('cw-found');
    setTimeout(() => hit.classList.remove('cw-found'), 6000);
  }
  setTimeout(findFromLink, 300);
  document.addEventListener('cw:page', () => setTimeout(findFromLink, 100));

  /* ---------- ≡ More menus (<details data-more-menu>): a choice, a click outside or Escape closes them ---------- */
  document.addEventListener('click', e => {
    document.querySelectorAll('details[data-more-menu][open]').forEach(m => {
      if (!m.contains(e.target) || e.target.closest('details[data-more-menu] > div button')) m.open = false;
    });
  });
  document.addEventListener('keydown', e => {
    if (e.key === 'Escape') document.querySelectorAll('details[data-more-menu][open]').forEach(m => { m.open = false; });
  });

  /* ---------- ⋮ › History: <button data-open-modal="historyModal" data-history="url" data-history-title="…"> ---------- */
  document.addEventListener('click', e => {
    const b = e.target.closest('[data-history]'); if (!b) return;
    const m = $('historyModal'); if (!m) return;
    const body = m.querySelector('[data-history-body]'), h = m.querySelector('h3');
    if (h && b.dataset.historyTitle) h.textContent = b.dataset.historyTitle;
    body.innerHTML = '<p class="text-sm text-muted">…</p>';
    fetch(b.dataset.history, { credentials: 'same-origin', headers: { Accept: 'text/html' } })
      .then(r => { if (!r.ok) throw r.status; return r.text(); })
      .then(html => { body.innerHTML = html; })
      .catch(() => { body.textContent = b.dataset.historyFail || 'Could not load the history. Try again.'; });
  }, true);

  /* ---------- Temporary passwords: regenerate + copy ---------- */
  function generatePassword() {
    const sets = ['ABCDEFGHJKLMNPQRSTUVWXYZ', 'abcdefghijkmnpqrstuvwxyz', '23456789', '!@#$%&*?'];
    const rand = n => { const a = new Uint32Array(1); crypto.getRandomValues(a); return a[0] % n; };
    const all = sets.join(''), p = sets.map(s => s[rand(s.length)]);
    while (p.length < 12) p.push(all[rand(all.length)]);
    for (let i = p.length - 1; i > 0; i--) { const j = rand(i + 1); [p[i], p[j]] = [p[j], p[i]]; }
    return p.join('');
  }
  document.addEventListener('click', e => {
    const regen = e.target.closest('[data-regen-password]');
    if (regen) { const input = $(regen.dataset.regenPassword); if (input) input.value = generatePassword(); }
    const copy = e.target.closest('[data-copy], [data-copy-from]');
    if (copy) {
      const text = copy.dataset.copy || ($(copy.dataset.copyFrom) || {}).value || '';
      const done = () => toast(copy.dataset.copied || 'Copied');
      const fail = () => toast('Copying isn\'t allowed here — select the text instead', 'error');
      try { navigator.clipboard.writeText(text).then(done, fail); } catch (err) { fail(); }
    }
  });

  /* ---------- Username suggested from first + last name (until the user edits it) ---------- */
  const usernameFrom = root => root.querySelectorAll('[data-username-from]:not([data-cw-ready])').forEach(input => {
    input.dataset.cwReady = '1';
    const [a, b] = input.dataset.usernameFrom.split(',').map(id => $(id));
    let taken = []; try { taken = JSON.parse(input.dataset.taken || '[]'); } catch (e) { /* ignore */ }
    let touched = input.value !== '';
    const slug = s => (s || '').toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, '').replace(/[^a-z0-9]/g, '');
    const suggest = () => {
      if (touched) return;
      let base = [slug(a && a.value), slug(b && b.value)].filter(Boolean).join('.'), u = base, n = 1;
      while (u && taken.includes(u)) u = base + (++n);
      input.value = u;
    };
    [a, b].forEach(el => el && el.addEventListener('input', suggest));
    input.addEventListener('input', () => { touched = input.value !== ''; });
  });
  usernameFrom(document);

  /* ---------- After a POST that rendered a result, make Refresh safe ---------- */
  const replace = document.querySelector('[data-replace-url]');
  if (replace) history.replaceState(null, '', replace.dataset.replaceUrl);

  /* ---------- Row buttons that open a one-field pop-up (data-edit-url / data-edit-value / data-edit-label) ---------- */
  document.addEventListener('click', e => {
    const b = e.target.closest('[data-edit-url][data-open-modal]'); if (!b) return;
    const m = $(b.dataset.openModal); if (!m) return;
    const form = m.querySelector('[data-edit-form]'), input = m.querySelector('[data-edit-input]'), label = m.querySelector('[data-edit-label]');
    if (form) form.action = b.dataset.editUrl;
    if (input) {
      // A fresh pop-up for another row: forget the previous row's error
      const box = input.closest('[data-field]');
      if (box) { box.classList.remove('[&_.input]:border-bad'); box.querySelector('[data-error]')?.remove(); }
      input.value = b.dataset.editValue || '';
      setTimeout(() => { input.focus(); input.select && input.select(); }, 0);
    }
    if (label) label.textContent = b.dataset.editLabel || '';
  });

  /* ---------- Search box ("combo", see combo_input in _form.html) ----------
     items: [{id, label, sub, search}]; opts: {onChoose(item), onClear(), empty: 'No match.'} */
  /* ---------- Phone numbers: spaces added while typing (+250 788 123 456, or 0788 123 456) ---------- */
  function formatPhone(v) {
    const plus = v.trim().startsWith('+'), d = v.replace(/\D/g, '').slice(0, 15);
    const threes = s => (s.match(/.{1,3}/g) || []).join(' ');
    if (d.startsWith('250')) return ('+250 ' + threes(d.slice(3))).trim();
    if (d.startsWith('0')) return (d.slice(0, 4) + ' ' + threes(d.slice(4))).trim();
    if (plus) return v.replace(/[^\d+\s]/g, '');                 // another country: keep their own spacing
    return threes(d);
  }
  document.addEventListener('input', e => {
    const el = e.target;
    if (!(el instanceof HTMLInputElement) || el.type !== 'tel') return;
    // keep the cursor after the same number of digits
    const digitsBefore = el.value.slice(0, el.selectionStart).replace(/\D/g, '').length;
    el.value = formatPhone(el.value);
    let pos = 0, seen = 0;
    while (pos < el.value.length && seen < digitsBefore) { if (/\d/.test(el.value[pos])) seen++; pos++; }
    el.setSelectionRange(pos, pos);
  });

  /* ---------- find(items, query, fields): every word must appear; exact → starts with → word starts → contains;
     nothing at all: the closest, typos forgiven ("cemnt" → Cement 50kg) ---------- */
  function find(items, query, fields, limit = 8) {
    const q = plainText(String(query || '')).trim().replace(/\s+/g, ' ');
    if (!q) return [];
    const words = q.split(' ');
    const found = pick(items, q, words, fields, false);
    return (found.length || !words.some(w => w.length >= 4) ? found : pick(items, q, words, fields, true)).slice(0, limit);
  }
  function pick(items, q, words, fields, close) {
    const scored = [];
    items.forEach((item, order) => {
      const keys = fields(item).filter(Boolean).map(k => plainText(String(k)));
      const all = keys.join(' ');
      if (!words.every(w => hasWord(all, w, close))) return;
      let score = 4;
      for (const k of keys) {
        if (k === q) score = Math.min(score, 0);
        else if (k.startsWith(q)) score = Math.min(score, 1);
        else if (k.split(/[\s·.,/-]+/).some(part => part.startsWith(words[0]))) score = Math.min(score, 2);
        else if (k.includes(q)) score = Math.min(score, 3);
      }
      if (close && score === 4) score = 5 - words.reduce((s, w) => s + (all.includes(w) ? 1 : closeTo(w, all)), 0) / words.length;
      scored.push({ item, score, order });
    });
    scored.sort((a, b) => a.score - b.score || a.order - b.order);
    return scored.map(s => s.item);
  }

  function combo(input, items, opts) {
    const list = input.closest('.combo').querySelector('.combo-list');
    const esc = s => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;');
    let shown = [], active = -1;
    const close = () => { list.hidden = true; input.setAttribute('aria-expanded', 'false'); active = -1; };
    function render() {
      if (!input.value.trim()) { close(); return; }        // nothing typed yet: no list
      shown = find(items, input.value, i => [i.label, i.search]);
      list.innerHTML = shown.length
        ? shown.map((i, n) => `<div class="combo-opt${n === active ? ' on' : ''}" role="option" data-i="${n}"><b>${esc(i.label)}</b><span>${esc(i.sub || '')}</span></div>`).join('')
        : `<div class="combo-empty">${esc(opts.empty || 'No match.')}</div>`;
      list.hidden = false; input.setAttribute('aria-expanded', 'true');
    }
    function choose(item) { if (!item) return; input.value = item.label; close(); opts.onChoose(item); }
    input.addEventListener('input', () => { active = -1; if (opts.onClear) opts.onClear(); render(); });
    input.addEventListener('focus', () => input.select());
    input.addEventListener('blur', () => setTimeout(close, 120));
    input.addEventListener('keydown', e => {
      if (e.key === 'ArrowDown') { active = Math.min(active + 1, shown.length - 1); render(); e.preventDefault(); }
      else if (e.key === 'ArrowUp') { active = Math.max(active - 1, 0); render(); e.preventDefault(); }
      else if (e.key === 'Enter') { e.preventDefault(); if (!list.hidden && shown.length) choose(shown[Math.max(active, 0)]); }
      else if (e.key === 'Escape' && !list.hidden) { e.preventDefault(); e.stopPropagation(); close(); }
    });
    list.addEventListener('mousedown', e => { const o = e.target.closest('[data-i]'); if (o) { e.preventDefault(); choose(shown[+o.dataset.i]); } });
    return { select(id) { choose(items.find(i => String(i.id) === String(id))); } };
  }

  /* ---------- "Seen" eye: administrators tick a record as seen (or not) without leaving the page ---------- */
  const csrf = () => (document.querySelector('meta[name=csrf-token]') || {}).content || '';
  document.addEventListener('click', async e => {
    const b = e.target.closest('[data-seen-url]'); if (!b) return;
    e.preventDefault(); e.stopPropagation();
    if (b.dataset.busy) return;
    b.dataset.busy = '1';
    const want = !b.classList.contains('on'), body = new FormData();
    body.append('csrf_token', csrf()); body.append('seen', want ? '1' : '0');
    try {
      const r = await fetch(b.dataset.seenUrl, { method: 'POST', body, credentials: 'same-origin',
                                                 headers: { 'X-Requested-With': 'fetch', 'Accept': 'application/json' } });
      if (!r.ok) throw new Error(r.status);
      const d = await r.json();
      document.querySelectorAll('[data-seen-url]').forEach(x => {
        if (x.dataset.seenUrl !== b.dataset.seenUrl) return;
        x.classList.toggle('on', d.seen); x.dataset.tip = d.tip; x.setAttribute('aria-pressed', String(d.seen));
      });
      const badge = b.dataset.seenNav && document.querySelector(`[data-nav-badge="${b.dataset.seenNav}"]`);
      if (badge && d.seen === want) {
        const n = Math.max(0, (parseInt(badge.dataset.count, 10) || 0) + (want ? -1 : 1));
        badge.dataset.count = n; badge.textContent = n < 100 ? n : '99+'; badge.hidden = n === 0;
      }
      hideTip();
      toast(d.seen ? 'Marked as seen' : 'Marked as not seen');
    } catch (err) {
      toast("Couldn't save — check your connection and try again", 'error');
    } finally { delete b.dataset.busy; }
  });

  // ---- Sign out after 60 minutes without activity (utils/session_guard.py); activity pings about once a minute ----
  (function idleWatch() {
    const d = document.body.dataset;
    if (!d.idleSeconds) return;
    const limit = parseInt(d.idleSeconds, 10) * 1000;
    let last = Date.now(), pinged = Date.now();
    const active = () => {
      last = Date.now();
      if (last - pinged > 60000) {
        pinged = last;
        fetch(d.idleKeepalive, { method: 'POST', credentials: 'same-origin', keepalive: true,
                                 headers: { 'X-CSRFToken': csrf(), 'X-Requested-With': 'fetch' } }).catch(() => {});
      }
    };
    ['pointerdown', 'keydown', 'scroll', 'touchstart', 'wheel'].forEach(t =>
      document.addEventListener(t, active, { passive: true, capture: true }));
    setInterval(() => {
      if (Date.now() - last < limit) return;
      const here = location.pathname + location.search;
      location.href = d.idleLogin + '&next=' + encodeURIComponent(here);
    }, 15000);
  })();

  /* ---------- Sidebar pages open in place: only <main id="cwMain">, the active item, counts, bell and title change;
     the page's scripts run again; anything unusual falls back to a normal load ---------- */
  (function softNavigation() {
    if (!$('cwMain') || !sidebar || !window.fetch || !window.DOMParser || !history.pushState) return;
    // scripts of the frame (in <head>, and app.js itself) run once; a page's own scripts run each time it opens
    const shellScripts = new Set([...document.head.querySelectorAll('script[src]'), ...document.querySelectorAll('script[src*="/js/app.js"]')]
      .map(x => x.src.split('?')[0]));
    const warm = new Map();                                     // href -> { at, promise }: pages fetched on hover
    const load = href => fetch(href, { credentials: 'same-origin', headers: { 'X-CW-Soft': '1', Accept: 'text/html' } })
      .then(r => r.text().then(html => ({ ok: r.ok, redirected: r.redirected, url: r.url, html })));
    const take = href => {
      const hit = warm.get(href);
      warm.delete(href);
      return hit && Date.now() - hit.at < 15000 ? hit.promise : load(href);
    };

    // a thin line at the very top while the next page loads
    const line = document.createElement('div');
    line.setAttribute('aria-hidden', 'true');
    line.style.cssText = 'position:fixed;left:0;top:0;height:3px;width:0;z-index:200;background:var(--c-brand2,#f59e0b);opacity:0;transition:width .4s ease,opacity .2s';
    document.body.appendChild(line);
    const progress = on => {
      if (on) { line.style.opacity = '1'; line.style.width = '0'; requestAnimationFrame(() => { line.style.width = '70%'; }); }
      else { line.style.width = '100%'; setTimeout(() => { line.style.opacity = '0'; line.style.width = '0'; }, 220); }
    };

    // listeners and timers a page's scripts set on document/window: removed when leaving the page
    let added = [], timers = [], ready = [];
    const realAdd = EventTarget.prototype.addEventListener, realInterval = window.setInterval;
    const track = on => {
      if (on) {
        EventTarget.prototype.addEventListener = function (type, fn, opts) {
          if ((this === document || this === window) && (type === 'DOMContentLoaded' || type === 'load')) {
            ready.push(fn); return undefined;                    // the page is already loaded: run it right after
          }
          if (this === document || this === window) added.push([this, type, fn, opts]);
          return realAdd.call(this, type, fn, opts);
        };
        window.setInterval = function () { const id = realInterval.apply(window, arguments); timers.push(id); return id; };
      } else {
        EventTarget.prototype.addEventListener = realAdd;
        window.setInterval = realInterval;
      }
    };
    const forgetPage = () => {
      added.forEach(([t, type, fn, opts]) => t.removeEventListener(type, fn, opts));
      timers.forEach(id => clearInterval(id));
      added = []; timers = [];
    };

    // run one script from the new page (a second visit re-declares its names: then it runs in its own block)
    const run = old => new Promise(done => {
      const type = (old.type || '').trim().toLowerCase();
      if (type && !['text/javascript', 'application/javascript', 'module'].includes(type)) { done(); return; }
      if (old.src) {
        if (shellScripts.has(old.src.split('?')[0])) { done(); return; }
        const s = document.createElement('script');
        s.src = old.src; s.async = false;
        s.onload = s.onerror = () => { s.remove(); done(); };
        document.body.appendChild(s);
        return;
      }
      let clash = false;
      const onError = e => { if (/already been declared|redeclaration|duplicate variable/i.test(e.message || '')) { clash = true; e.preventDefault(); } };
      realAdd.call(window, 'error', onError);
      const s = document.createElement('script');
      s.textContent = old.textContent;
      document.body.appendChild(s); s.remove();
      window.removeEventListener('error', onError);
      if (clash) { const b = document.createElement('script'); b.textContent = '{\n' + old.textContent + '\n}'; document.body.appendChild(b); b.remove(); }
      done();
    });

    let ticket = 0, here = location.pathname + location.search;
    let liveV = document.body.dataset.liveV || null;             // the business's "last change" stamp this page shows
    const sigs = {};                                               // href -> what the page said last time
    const signature = html => html
      .replace(/name="csrf_token"[^>]*>/g, '')
      .replace(/\b\d+\s*(s|sec|secs|min|mins|h|hr|hrs|hours?|days?|minutes?|seconds?)\b\s*ago/gi, '')
      .replace(/just now/gi, '');
    // quiet: the same page loaded again to show what changed (keepFresh below): no loading line, same scroll place
    async function go(href, push, quiet) {
      if (window.cwLanguageChanged) { if (!quiet) location.href = href; return; }   // the language changed in another tab: load it whole
      const mine = ++ticket;
      if (!quiet) progress(true);
      let res;
      try { res = await (quiet ? load(href) : take(href)); } catch (e) { if (!quiet) location.href = href; return; }
      if (mine !== ticket) return;                                  // another click came after this one
      if (quiet && !freshOk()) return;                              // they started doing something meanwhile
      const doc = res.ok && !res.redirected ? new DOMParser().parseFromString(res.html, 'text/html') : null;
      const next = doc && doc.getElementById('cwMain'), nextNav = doc && doc.getElementById('sidebar');
      if (doc && doc.body.dataset.liveV) liveV = doc.body.dataset.liveV;
      if (!next || !nextNav) { if (!quiet) location.href = res.url || href; return; }
      // nothing changed (beyond "5 min ago" and the form tokens): leave the page as it is — no flicker, no charts redrawn
      const sig = signature(next.outerHTML + nextNav.innerHTML);
      if (quiet && sigs[href] === sig) return;
      sigs[href] = sig;
      const scrolled = quiet ? [window.scrollY, ($('pageView') || {}).scrollTop || 0, sidebar.scrollTop] : null;

      document.dispatchEvent(new CustomEvent('cw:leave'));        // e.g. a tracker keeps what isn't saved yet
      forgetPage();
      hideTip(); closeModal();
      if (push) history.pushState({ cw: 1 }, '', href);
      here = location.pathname + location.search;
      document.title = doc.title;

      const keepScroll = sidebar.scrollTop;                         // the sidebar: same element, new items
      sidebar.innerHTML = nextNav.innerHTML;
      sidebar.scrollTop = keepScroll;
      // the numbers on the top bar and in its menu (the bar itself stays): notifications, messages, both together
      const bar = document.querySelector('header[data-cw-top]'), nextBar = doc.querySelector('header[data-cw-top]');
      if (bar && nextBar) ['[data-bell-badge]', '[data-msg-badge]', '[data-note-badge]', '[data-total-badge]'].forEach(sel => {
        const now = bar.querySelectorAll(sel), then = nextBar.querySelectorAll(sel);
        now.forEach((b, i) => { if (then[i]) { b.textContent = then[i].textContent; b.hidden = then[i].hidden; } });
      });

      const scripts = [...next.querySelectorAll('script')];        // the page's own scripts, in order
      const shell = [...doc.body.querySelectorAll('script')];
      const appIndex = shell.findIndex(x => x.src && x.src.includes('/js/app.js'));
      const after = appIndex >= 0 ? shell.slice(appIndex + 1).filter(x => !next.contains(x)) : [];
      $('cwMain').replaceWith(document.adoptNode(next));
      document.querySelectorAll('[data-cw-page-data]').forEach(x => x.remove());
      after.filter(x => x.type === 'application/json' && x.id !== 'flashes').forEach(x => {   // data the scripts read
        const d = document.createElement('script'); d.type = 'application/json'; d.id = x.id; d.textContent = x.textContent;
        d.dataset.cwPageData = '1'; document.body.appendChild(d);
      });
      if (scrolled) { window.scrollTo(0, scrolled[0]); if ($('pageView')) $('pageView').scrollTop = scrolled[1]; }
      else window.scrollTo(0, 0);
      track(true);
      try {
        for (const x of [...scripts, ...after]) await run(x);
        const waiting = ready; ready = [];
        waiting.forEach(fn => { try { typeof fn === 'function' ? fn.call(document, new Event('DOMContentLoaded')) : fn.handleEvent(new Event('DOMContentLoaded')); } catch (err) { console.error(err); } });
      } finally { track(false); }

      usernameFrom(document);
      openOnLoad();
      const replace = document.querySelector('[data-replace-url]');
      if (replace) history.replaceState(history.state, '', replace.dataset.replaceUrl);
      showFlashes(doc.getElementById('flashes'));
      document.dispatchEvent(new CustomEvent('cw:page'));
      if (quiet) return;
      progress(false);
      $('cwMain').focus({ preventScroll: true });
    }

    /* Never out of date: reload the open page quietly when the tab returns and every minute in sight — only when
       nothing is open, typed, half-filled or selected, and not on pages that are live already. */
    let lastTouch = Date.now(), lastFresh = Date.now(), hiddenAt = 0;
    ['pointerdown', 'keydown', 'wheel', 'touchstart'].forEach(t => document.addEventListener(t, () => { lastTouch = Date.now(); }, { passive: true, capture: true }));
    const changedForm = () => [...document.querySelectorAll('#cwMain input, #cwMain textarea, #cwMain select')].some(el => {
      if (el.type === 'hidden' || el.type === 'file' || el.closest('[data-offline-page]')) return false;
      if (el.type === 'checkbox' || el.type === 'radio') return el.checked !== el.defaultChecked;
      if (el.tagName === 'SELECT') return [...el.options].some(o => o.selected !== o.defaultSelected);
      return el.value !== el.defaultValue;
    });
    function freshOk() {
      if (document.visibilityState !== 'visible' || window.cwLanguageChanged) return false;
      if (/\/(messages|trackers|work-reports\/(new|form|r)|surveys\/[^/]+\/(edit))(\/|$)/.test(location.pathname)) return false;
      if (document.querySelector('#cwMain [data-no-refresh], .modal-bg:not([hidden]), #askBox:not([hidden]), #photoViewer:not([hidden]), #menuPop:not([hidden]), #cwMain details[open], [id$="Modal"]:not([hidden])')) return false;
      const a = document.activeElement;
      if (a && (a.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(a.tagName))) return false;
      if (String(window.getSelection && window.getSelection()) !== '') return false;
      return !changedForm();
    }
    const keepFresh = why => {
      if (Date.now() - lastTouch < (why === 'timer' ? 20000 : 1500) || !freshOk()) return;
      lastFresh = Date.now();
      go(location.pathname + location.search, false, true);
    };
    document.addEventListener('visibilitychange', () => {
      if (document.visibilityState === 'hidden') { hiddenAt = Date.now(); return; }
      if (hiddenAt && Date.now() - hiddenAt > 15000) setTimeout(() => keepFresh('back'), 300);
      hiddenAt = 0;
    });
    window.addEventListener('focus', () => { if (Date.now() - lastFresh > 30000) setTimeout(() => keepFresh('back'), 300); });
    setInterval(() => { if (Date.now() - lastFresh >= 60000) keepFresh('timer'); }, 15000);

    /* Live (app/utils/live.py): check the business's stamp every 10 seconds in sight; reload, or show a bar while
       someone is busy. */
    const liveUrl = document.body.dataset.liveUrl;
    if (liveUrl) {
      let words = {}; try { words = JSON.parse(document.body.dataset.liveWords || '{}'); } catch (e) { /* defaults */ }
      let behind = false, asking = false, bar = null, joinedLast = null;

      /* someone clocked in: "Patrick Uwigize · Joined" with a chime; goes by itself, or close it with × */
      const JOINED_MS = 6000;
      let sound = null;
      const chime = () => {
        try {
          sound = sound || new (window.AudioContext || window.webkitAudioContext)();
          if (sound.state === 'suspended') sound.resume();
          [[659.25, 0], [880, 0.13]].forEach(([hz, at]) => {
            const o = sound.createOscillator(), g = sound.createGain(), t0 = sound.currentTime + at;
            o.type = 'sine'; o.frequency.value = hz;
            g.gain.setValueAtTime(0.0001, t0);
            g.gain.exponentialRampToValueAtTime(0.18, t0 + 0.02);
            g.gain.exponentialRampToValueAtTime(0.0001, t0 + 0.45);
            o.connect(g).connect(sound.destination); o.start(t0); o.stop(t0 + 0.5);
          });
        } catch (e) { /* no sound here: the notice still shows */ }
      };
      const cameIn = name => {
        const parts = name.trim().split(/\s+/), hue = [...name].reduce((h, c) => (h * 31 + c.charCodeAt(0)) % 360, 7);
        notice({ title: name, sub: words.joined || 'Joined', ms: JOINED_MS, faceBg: `hsl(${hue} 55% 45%)`, online: true,
                 face: ((parts[0] || '?')[0] + (parts.length > 1 ? parts[parts.length - 1][0] : (parts[0] || '?')[1] || '')).toUpperCase() });
        chime();
      };
      const ownPage = () => /\/(messages|trackers|work-reports\/(new|form|r)|surveys\/[^/]+\/(edit))(\/|$)/.test(location.pathname);
      const hideBar = () => { if (bar) bar.hidden = true; };
      const showBar = () => {
        if (!bar) {
          bar = document.createElement('div');
          bar.setAttribute('role', 'status');
          bar.className = 'live-bar';
          const t = document.createElement('span'); t.textContent = words.changed || 'Something changed.';
          const b = document.createElement('button'); b.type = 'button'; b.textContent = words.refresh || 'Refresh';
          b.addEventListener('click', () => { behind = false; hideBar(); lastFresh = Date.now(); go(location.pathname + location.search, false, false); });
          bar.append(t, b); document.body.appendChild(bar);
        }
        bar.hidden = false;
      };
      const catchUp = () => {
        if (!behind || ownPage()) return;
        if (freshOk() && Date.now() - lastTouch > 1500) {
          behind = false; hideBar(); lastFresh = Date.now();
          go(location.pathname + location.search, false, true);
        } else showBar();
      };
      const ask = async () => {
        if (asking || document.visibilityState !== 'visible' || navigator.onLine === false) return;
        asking = true;
        try {
          const url = liveUrl + (joinedLast === null ? '' : '?joined=' + joinedLast);
          const r = await fetch(url, { credentials: 'same-origin', cache: 'no-store', headers: { Accept: 'application/json' } });
          const ct = r.headers.get('content-type') || '';
          if (r.ok && ct.includes('json')) {
            const data = await r.json(), v = String(data.v);
            joinedLast = data.last ?? joinedLast;
            (data.joined || []).forEach((p, i) => setTimeout(() => cameIn(p.name), i * 700));
            if (liveV === null) liveV = v;
            else if (v !== liveV) { liveV = v; behind = true; }
          }
        } catch (e) { /* offline or signed out: try again later */ }
        asking = false;
        catchUp();
      };
      document.addEventListener('cw:page', () => { behind = false; hideBar(); });
      document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'visible') ask(); });
      window.addEventListener('focus', ask);
      window.addEventListener('online', ask);
      setInterval(ask, 10000);
      setInterval(catchUp, 2000);                                  // done typing / window closed: load it now
    }

    document.addEventListener('click', e => {
      const a = e.target.closest('a[data-nav-link]');
      if (!a || e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
      if (a.origin !== location.origin) return;
      e.preventDefault();
      if (a.pathname + a.search === here && !a.hash) { window.scrollTo({ top: 0, behavior: 'smooth' }); return; }
      go(a.href, true);
    });
    // start loading when the pointer rests on a sidebar link, or a finger touches it
    let hover = null;
    const warmUp = a => { if (!warm.has(a.href)) { const p = load(a.href); p.catch(() => warm.delete(a.href)); warm.set(a.href, { at: Date.now(), promise: p }); } };
    document.addEventListener('pointerover', e => {
      const a = e.target.closest && e.target.closest('a[data-nav-link]');
      clearTimeout(hover);
      if (a && a.pathname + a.search !== here) hover = setTimeout(() => warmUp(a), 90);
    });
    document.addEventListener('touchstart', e => {
      const a = e.target.closest && e.target.closest('a[data-nav-link]');
      if (a && a.pathname + a.search !== here) warmUp(a);
    }, { passive: true });
    history.replaceState(Object.assign({}, history.state, { cw: 1 }), '', location.href);
    window.addEventListener('popstate', e => {
      if (!e.state || !e.state.cw) return;
      if (location.pathname + location.search === here) return;   // only the #part changed
      go(location.href, false);
    });
  })();

  /* ---------- Photo viewer: <a href="photo.jpg" data-viewer="group" data-caption="…">; ‹ ›, arrows or swipe ---------- */
  let viewer = null, vList = [], vAt = 0, vBack = null;
  function buildViewer(labels) {
    const w = document.createElement('div');          // looks like the other pop-ups (Buy stock size), not full screen
    w.id = 'photoViewer'; w.hidden = true;
    w.className = 'fixed inset-0 z-[80] grid animate-fade place-items-center bg-slate-900/50 p-2 sm:p-4';
    w.setAttribute('role', 'dialog'); w.setAttribute('aria-modal', 'true');
    const arrow = 'absolute top-1/2 grid size-10 -translate-y-1/2 place-items-center rounded-full bg-black/45 text-2xl leading-none text-white hover:bg-black/65 focus-visible:outline-2 focus-visible:outline-white';
    w.innerHTML = `
      <div class="modal max-w-[720px]" data-v="box">
        <div class="flex items-center gap-3 border-b border-line px-5 py-4">
          <span class="grid size-10 flex-none place-items-center rounded-[11px] bg-brand-soft text-brand">${svg('<rect x="3" y="5" width="18" height="14" rx="2"/><circle cx="12" cy="12" r="3.2"/><path d="M8 5l1.5-2h5L16 5"/>', '')}</span>
          <div class="min-w-0 flex-1"><h3 class="truncate text-base font-semibold" data-v="cap"></h3><p class="mt-0.5 text-xs text-muted tabular-nums" data-v="n"></p></div>
          <button type="button" class="ml-auto grid size-8 flex-none place-items-center rounded-lg text-xl leading-none text-muted hover:bg-hover hover:text-ink" data-v="close" aria-label="${labels.close}">×</button>
        </div>
        <div class="relative grid min-h-0 place-items-center bg-subtle p-3 sm:p-4" data-v="stage">
          <img alt="" class="max-h-[60vh] max-w-full rounded-lg object-contain select-none" data-v="img" draggable="false">
          <button type="button" class="${arrow} left-5 sm:left-7" data-v="prev" aria-label="${labels.prev}">‹</button>
          <button type="button" class="${arrow} right-5 sm:right-7" data-v="next" aria-label="${labels.next}">›</button>
        </div>
      </div>`;
    document.body.appendChild(w);
    const part = k => w.querySelector(`[data-v="${k}"]`);
    w.addEventListener('click', e => {
      const v = e.target.closest('[data-v]'), k = v && v.dataset.v;     
      if (k === 'prev') showPhoto(vAt - 1);
      else if (k === 'next') showPhoto(vAt + 1);
      else if (k === 'close' || !e.target.closest('[data-v="box"]')) closeViewer();   // × or anywhere outside the pop-up
    });
    let x0 = null;
    part('stage').addEventListener('touchstart', e => { x0 = e.touches[0].clientX; }, { passive: true });
    part('stage').addEventListener('touchend', e => {
      if (x0 === null) return;
      const dx = e.changedTouches[0].clientX - x0; x0 = null;
      if (Math.abs(dx) > 50) showPhoto(vAt + (dx < 0 ? 1 : -1));
    });
    return w;
  }
  function showPhoto(i) {
    if (!vList.length) return;
    vAt = (i + vList.length) % vList.length;
    const a = vList[vAt], q = k => viewer.querySelector(`[data-v="${k}"]`);
    const img = q('img');
    img.src = a.getAttribute('href');
    img.alt = a.dataset.caption || (a.querySelector('img') || {}).alt || '';
    q('cap').textContent = a.dataset.caption || a.dataset.viewerTitle || 'Photo';
    q('n').textContent = vList.length > 1 ? `${vAt + 1} / ${vList.length}` : '';
    q('prev').hidden = q('next').hidden = vList.length < 2;
  }
  function closeViewer() {
    if (!viewer || viewer.hidden) return;
    viewer.hidden = true;
    viewer.querySelector('[data-v="img"]').removeAttribute('src');
    document.documentElement.style.overflow = '';
    if (vBack && vBack.focus) vBack.focus();
  }
  document.addEventListener('click', e => {
    const a = e.target.closest('a[data-viewer]');
    if (!a || e.ctrlKey || e.metaKey || e.shiftKey || e.button) return;     // ctrl/cmd-click still opens a tab
    e.preventDefault();
    viewer = viewer || buildViewer({ close: a.dataset.viewerClose || 'Close', prev: a.dataset.viewerPrev || 'Previous photo',
                                     next: a.dataset.viewerNext || 'Next photo' });
    vList = [...document.querySelectorAll(`a[data-viewer="${CSS.escape(a.dataset.viewer)}"]`)];
    vBack = a; hideTip();
    viewer.hidden = false;
    document.documentElement.style.overflow = 'hidden';
    showPhoto(vList.indexOf(a));
    viewer.querySelector('[data-v="close"]').focus();
  });
  document.addEventListener('keydown', e => {
    if (!viewer || viewer.hidden) return;
    if (e.key === 'Escape') { e.preventDefault(); e.stopImmediatePropagation(); closeViewer(); }
    else if (e.key === 'ArrowLeft') showPhoto(vAt - 1);
    else if (e.key === 'ArrowRight') showPhoto(vAt + 1);
    else if (e.key === 'Tab') {                              // keep the keyboard inside the viewer
      const btns = [...viewer.querySelectorAll('button')].filter(b => !b.hidden), i = btns.indexOf(document.activeElement);
      e.preventDefault(); btns[(i + (e.shiftKey ? btns.length - 1 : 1)) % btns.length].focus();
    }
  }, true);

  /* ---------- Search forms (role="search"): results while typing, only the card changes, the address stays ----------
     A search box is known by its place among the page's search boxes: the card (and the box) is replaced by each
     answer, so a search waiting to run, or an answer arriving, always works on the box that is on the page now. */
  const searchForms = () => document.querySelectorAll('form[role="search"]');
  const searchArea = form => form.closest('.card') || form.parentElement;
  const searchTimers = [], searchRuns = [];
  async function liveSearch(i) {
    const form = searchForms()[i]; if (!form) return;
    const run = (searchRuns[i] || 0) + 1; searchRuns[i] = run;
    const action = new URL(form.getAttribute('action') || location.pathname, location.href);
    const params = new URLSearchParams(new FormData(form));
    for (const [k, v] of [...params]) if (!v) params.delete(k);
    action.search = params.toString(); action.hash = '';
    searchArea(form).setAttribute('aria-busy', 'true');
    let html;
    try {
      const res = await fetch(action, { credentials: 'same-origin', headers: { 'X-Search': '1' } });
      if (!res.ok) throw new Error(res.status);
      html = await res.text();
    } catch (e) {
      if (searchRuns[i] !== run) return;
      const now = searchForms()[i]; if (now) searchArea(now).removeAttribute('aria-busy');
      toast && toast('Search did not work. Check the internet and try again.', 'error');
      return;
    }
    if (searchRuns[i] !== run) return;                         // a newer search already started
    const nextForm = new DOMParser().parseFromString(html, 'text/html').querySelectorAll('form[role="search"]')[i];
    const current = searchForms()[i];
    if (!nextForm || !current) { location.assign(action); return; }   // (the page changed: open the answer instead)
    const input = document.activeElement && current.contains(document.activeElement) ? document.activeElement : null;
    const name = input && input.name, caret = input && input.selectionStart;
    const next = document.adoptNode(searchArea(nextForm));
    // keep what is being typed right now (the answer may be for a slightly older text)
    if (name) { const n = next.querySelector(`form[role="search"] [name="${name}"]`); if (n) n.value = input.value; }
    searchArea(current).replaceWith(next);
    if (name) { const n = next.querySelector(`form[role="search"] [name="${name}"]`); if (n) { n.focus(); try { n.setSelectionRange(caret, caret); } catch (e) {} } }
  }
  document.addEventListener('input', e => {
    const form = e.target.closest && e.target.closest('form[role="search"]');
    if (!form || !window.fetch) return;
    const i = [...searchForms()].indexOf(form);
    clearTimeout(searchTimers[i]);
    searchTimers[i] = setTimeout(() => liveSearch(i), 350);
  });
  document.addEventListener('submit', e => {
    const form = e.target;
    if (!form.matches || !form.matches('form[role="search"]') || !window.fetch) return;
    const i = [...searchForms()].indexOf(form);
    e.preventDefault(); clearTimeout(searchTimers[i]); liveSearch(i);
  });
  document.addEventListener('click', e => {             // "Show all" next to results: empty the box and search again
    const a = e.target.closest('[data-search-clear]'); if (!a) return;
    const form = searchArea(a).querySelector('form[role="search"]'); if (!form || !window.fetch) return;
    e.preventDefault();
    form.querySelectorAll('input[type="search"], input:not([type]), input[type="text"]').forEach(i => { i.value = ''; });
    const i = [...searchForms()].indexOf(form);
    clearTimeout(searchTimers[i]); liveSearch(i);
  });

  /* ---------- Language switch (a cookie): return to the page open now, reload pages brought back from memory, and
     make other tabs load their next page whole ---------- */
  const LANG_KEY = 'cw-lang-at', loadedAt = Date.now();
  const langChangedAt = () => { try { return Number(localStorage.getItem(LANG_KEY)) || 0; } catch (e) { return 0; } };
  document.addEventListener('submit', e => {
    const form = e.target;
    if (!form.matches || !form.matches('form[action$="/language"]')) return;
    const next = form.querySelector('input[name="next"]');
    if (next) next.value = location.pathname + location.search;
    try { localStorage.setItem(LANG_KEY, String(Date.now())); } catch (err) { /* private mode */ }
  }, true);
  window.addEventListener('pageshow', e => { if (e.persisted && langChangedAt() > loadedAt) location.reload(); });
  window.addEventListener('storage', e => { if (e.key === LANG_KEY) window.cwLanguageChanged = true; });

  /* a card at the bottom right that goes by itself after `ms` (a line runs down), or closes with ×: someone "Joined",
     the dashboard's greeting. face: letters, or faceSvg (our own icons only); online: the green dot. */
  let noticeStack = null;
  function notice(o) {
    if (!noticeStack || !noticeStack.isConnected) {
      noticeStack = document.createElement('div'); noticeStack.className = 'joined-stack'; noticeStack.setAttribute('aria-live', 'polite');
      document.body.appendChild(noticeStack);
    }
    const card = document.createElement('div'); card.className = 'joined'; card.setAttribute('role', 'status');
    card.style.setProperty('--joined-ms', (o.ms || 6000) + 'ms');
    const face = document.createElement('span'); face.className = 'joined-face' + (o.online ? '' : ' plain');
    face.style.background = o.faceBg || 'var(--c-brand)';
    if (o.faceSvg) face.innerHTML = o.faceSvg; else face.textContent = o.face || '';
    const text = document.createElement('div'); text.className = 'joined-text';
    const title = document.createElement('b'); title.textContent = o.title;
    const sub = document.createElement('span'); sub.textContent = o.sub || '';
    if (!o.online) sub.classList.add('quiet');
    text.append(title, sub);
    const x = document.createElement('button'); x.type = 'button'; x.className = 'joined-x'; x.textContent = '×';
    x.setAttribute('aria-label', o.close || 'Close');
    const time = document.createElement('i'); time.className = 'joined-time';
    if (o.faceBg && !o.online) time.style.background = o.faceBg;
    card.append(face, text, x, time); noticeStack.appendChild(card);
    const gone = () => { if (card.classList.contains('out')) return; card.classList.add('out'); setTimeout(() => card.remove(), 300); };
    x.addEventListener('click', gone);
    time.addEventListener('animationend', gone);
    return card;
  }

  window.Countwell = { ask, toast, openModal, closeModal, hideTip, showModal, combo, find, notice };
})();
