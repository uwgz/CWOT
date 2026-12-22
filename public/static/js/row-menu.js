/* Right-click menus for table lines (and ⋮, or a long press), made from the buttons in <td class="row-actions">
   (hidden), so each page keeps its rules:

     <button aria-label="Print receipt" data-menu-main …>     an item (data-menu-main: first, bold)
     <form …><button type="submit" aria-label="Paid">…</form>  an item that sends the form
     <div data-submenu="Change status">…</div>                 a submenu (span.menu-icon; disabled + aria-current = ✓;
                                                               data-disabled + data-tip: greyed, with why)
     <button class="danger" …>                                 red, at the bottom
     data-menu-label="…"                                       the item's words
     <button disabled aria-current="true" data-menu-state>       the line's state, first and greyed

   Then Chat (from data-chat-about / data-chat-find / data-chat-q, or the line itself) and Copy ›. Keys: arrows,
   Enter, Esc. The "seen" eye stays on the line. */
(function () {
  'use strict';
  const me = document.currentScript;
  const W = Object.assign({ copy: 'Copy', line: 'Copy line', seen: 'Mark as seen', unseen: 'Mark as not seen', copied: 'Copied' },
                          me && me.dataset.words ? JSON.parse(me.dataset.words) : {});
  const ACTIONS = '.row-actions';
  const CHAT_SVG = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12a8 8 0 0 1-11.6 7.1L4 20l1-4.6A8 8 0 1 1 21 12z"/><path d="M8.5 11h7M8.5 14h4"/></svg>';
  const COPY_SVG = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="8" y="8" width="12" height="12" rx="2"/><path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2"/></svg>';

  /* ---------- the items, from a line's buttons ---------- */
  const svgOf = el => { const s = el && (el.querySelector(':scope > svg, :scope > .menu-icon > svg') || el.querySelector('svg')); return s ? s.outerHTML : ''; };
  function labelOf(el) {
    if (el.classList.contains('seen-eye')) return el.getAttribute('aria-pressed') === 'true' ? W.unseen : W.seen;
    // data-menu-label (a clearer name for the menu), then the button's name, its words, its tip
    return (el.dataset.menuLabel || el.getAttribute('aria-label') || el.textContent.replace(/\s+/g, ' ').trim()
            || el.dataset.tip || '').trim().replace(/\s*(…|\.\.\.)$/, '');   // no trailing dots in a menu
  }
  function itemsIn(box) {
    const items = [], dangers = [];
    for (const child of box.children) {
      if (child.matches('span.seen-eye, .menu-icon, input, img, svg')) continue;
      let item = null;
      if (!child.matches('button, a, form, [data-submenu]')) {           // a box around the buttons: look inside
        const inner = itemsIn(child).filter(x => x !== '-');
        inner.forEach(x => (x.danger ? dangers : items).push(x));
        continue;
      }
      if (child.matches('[data-submenu]')) {
        const sub = itemsIn(child);
        if (sub.length) item = { label: child.dataset.submenu, icon: svgOf(child), items: sub,
                                 disabled: child.hasAttribute('data-disabled'), tip: child.dataset.tip };
      } else {
        const btn = child.matches('form') ? child.querySelector('button, [type=submit]') : child.matches('button, a[href]') ? child : null;
        if (btn) {
          const label = labelOf(btn);
          const form = btn.closest('form');
          const danger = btn.classList.contains('danger') || btn.dataset.confirmTone === 'danger'
                         || !!(form && form.dataset.confirmTone === 'danger');
          if (label) item = { label, icon: svgOf(btn), danger, main: btn.hasAttribute('data-menu-main'),
                              disabled: btn.disabled, tip: btn.disabled ? btn.dataset.tip : '',
                              current: btn.getAttribute('aria-current') === 'true',
                              state: btn.hasAttribute('data-menu-state'), run: () => btn.click() };
        }
      }
      if (item) (item.danger ? dangers : items).push(item);
    }
    const main = items.findIndex(i => i.main);
    if (main > 0) items.unshift(items.splice(main, 1)[0]);
    return dangers.length ? items.concat(['-'], dangers) : items;
  }
  function menuFor(row) {
    const cell = row.querySelector(':scope > ' + ACTIONS);
    const items = cell ? itemsIn(cell) : [];
    // Copy ›: the whole line, or one cell (named by its column title)
    const heads = [...(row.closest('table')?.querySelectorAll('thead th') || [])].map(th => th.textContent.trim());
    const parts = [...row.children].map((td, i) => ({ name: heads[i] || '', value: td.matches(ACTIONS) ? '' : td.innerText.replace(/\s+/g, ' ').trim() }))
      .filter(p => p.value && p.value !== '—');            // an empty cell ("—") isn't worth copying
    if (parts.length) {
      const copy = text => () => navigator.clipboard && navigator.clipboard.writeText(text).then(() => window.Countwell && Countwell.toast && Countwell.toast(W.copied));
      const sub = [{ label: W.line, run: copy(parts.map(p => p.value).join('\t')) }, '-'];
      parts.forEach(p => p.name && sub.push({ label: p.name, hint: p.value, run: copy(p.value) }));
      const at = items.indexOf('-');
      const entry = [{ label: W.copy, icon: COPY_SVG, items: sub }];
      if (document.body.dataset.chatShare)                        // Chat: a message about this line (business pages)
        entry.unshift({ label: W.chat || 'Chat', icon: CHAT_SVG, run: () => chatAbout(row, cell, parts) });
      if (at < 0) items.push('-', ...entry); else items.splice(at, 0, '-', ...entry);
    }
    const states = items.filter(i => i.state);            // what the line is (e.g. Cancelled): first, greyed, with ✓
    if (states.length) { states.forEach(i => items.splice(items.indexOf(i), 1)); items.unshift(...states, '-'); }
    return items.filter((x, i, all) => x !== '-' || (i > 0 && i < all.length - 1 && all[i - 1] !== '-'));
  }
  function rowAt(target) {
    for (let el = target; el && el !== document.body; el = el.parentElement) {
      if (el.matches && el.matches('thead tr')) return null;
      if (el.querySelector && el.querySelector(':scope > ' + ACTIONS)) return el;
    }
    return null;
  }

  /* ---------- Chat: a message about this line, with a link back to it ---------- */
  function chatAbout(row, cell, parts) {
    const d = (cell && cell.dataset) || {};
    const mono = row.querySelector('.font-mono');
    const find = (d.chatFind || (mono && mono.innerText.trim()) || parts[0].value).slice(0, 80);
    const about = (d.chatAbout || parts.slice(0, 3).map(p => p.value).join(' — ')).slice(0, 180);
    const q = d.chatQ ? '?q=' + encodeURIComponent(find) : location.search;
    const link = location.pathname + q + '#find=' + encodeURIComponent(find);
    if (!window.Countwell || !Countwell.openModal) return;
    const m = Countwell.openModal(
      `<div class="modal max-w-[460px]"><div class="flex items-center gap-3 border-b border-line px-5 py-4">` +
      `<span class="grid size-10 flex-none place-items-center rounded-[11px] bg-brand-soft text-brand [&_svg]:size-5">${CHAT_SVG}</span>` +
      `<div class="min-w-0"><h3 class="text-base font-semibold">${esc(W.chat_title || 'Chat about this')}</h3>` +
      `<p class="mt-0.5 truncate text-xs text-muted">${esc(about)}</p></div>` +
      `<button type="button" class="ml-auto grid size-8 flex-none place-items-center rounded-lg text-muted hover:bg-hover hover:text-ink" data-close aria-label="Close">✕</button></div>` +
      `<div class="m-body flex flex-col gap-3"><div><span class="mb-1.5 block text-xs font-semibold text-muted">${esc(W.to || 'To')}</span>` +
      `<div class="cw-to" data-chat-to><span class="contents" data-chat-chosen></span>` +
      `<input class="cw-to-input" data-chat-find-name placeholder="${esc(W.type_name || 'Type a name…')}" autocomplete="off" role="combobox" aria-expanded="false">` +
      `<div class="cw-to-list" data-chat-list role="listbox" hidden></div></div></div>` +
      `<label class="flex flex-col gap-1.5"><span class="text-xs font-semibold text-muted">${esc(W.message || 'Message')}</span>` +
      `<textarea class="input h-24 resize-y py-2" maxlength="1500" data-chat-body placeholder="${esc(W.placeholder || '')}"></textarea></label>` +
      `<p class="cw-ref-card"><b>${esc(about)}</b><span>${esc(W.linked || 'A link to this line goes with the message.')}</span></p>` +
      `<p class="hidden text-xs font-semibold text-bad" data-chat-error></p></div>` +
      `<div class="m-foot"><button type="button" class="btn" data-close>${esc(W.cancel || 'Cancel')}</button>` +
      `<button type="button" class="btn btn-pri" data-chat-send>${esc(W.send || 'Send')}</button></div></div>`);
    if (!m) return;
    const body = m.querySelector('[data-chat-body]'), err = m.querySelector('[data-chat-error]');
    const field = m.querySelector('[data-chat-to]'), chosenBox = m.querySelector('[data-chat-chosen]');
    const who = m.querySelector('[data-chat-find-name]'), list = m.querySelector('[data-chat-list]');
    const fail = text => { err.textContent = text; err.classList.remove('hidden'); };
    // To: type a name, pick from the short list under it (arrows + Enter, or a tap); each one picked is a chip with ×
    let everybody = [], chosen = [], shown = [], active = 0;
    const plain = t => (t || '').toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '');
    function drawChosen() {
      chosenBox.innerHTML = chosen.map(p => `<span class="cw-chip">${esc(p.name)}<button type="button" data-unpick="${esc(p.code)}" aria-label="×">×</button></span>`).join('');
      who.placeholder = chosen.length ? '' : (W.type_name || 'Type a name…');
    }
    function drawList() {
      const words = plain(who.value).split(/\s+/).filter(Boolean);
      const all = chosen.some(p => p.everyone);
      shown = all ? [] : everybody.filter(p => !chosen.includes(p) && words.every(w => plain(p.name + ' ' + (p.role || '')).includes(w))).slice(0, 8);
      active = Math.min(active, Math.max(0, shown.length - 1));
      list.innerHTML = shown.map((p, i) => `<button type="button" role="option" class="cw-to-opt${i === active ? ' on' : ''}" data-pick="${i}">` +
        `<b>${esc(p.name)}</b>${p.role ? `<small>${esc(p.role)}</small>` : ''}</button>`).join('')
        || (words.length && !all ? `<p class="cw-to-none">${esc(W.no_match || 'Nobody by that name.')}</p>` : '');
      const open = document.activeElement === who && !!list.innerHTML;
      list.hidden = !open; who.setAttribute('aria-expanded', open ? 'true' : 'false');
    }
    function pick(p) {
      if (!p) return;
      chosen = p.everyone ? [p] : chosen.filter(x => !x.everyone).concat(p);   // Everyone: the others aren't needed
      who.value = ''; active = 0; drawChosen(); drawList(); who.focus();
      err.classList.add('hidden');
    }
    who.addEventListener('input', () => { active = 0; drawList(); });
    who.addEventListener('focus', drawList);
    who.addEventListener('blur', () => setTimeout(() => { list.hidden = true; }, 150));
    who.addEventListener('keydown', e => {
      if (e.key === 'ArrowDown') { active = Math.min(active + 1, shown.length - 1); drawList(); }
      else if (e.key === 'ArrowUp') { active = Math.max(active - 1, 0); drawList(); }
      else if (e.key === 'Enter') { if (shown[active]) pick(shown[active]); }
      else if (e.key === 'Backspace' && !who.value && chosen.length) { chosen.pop(); drawChosen(); drawList(); }
      else if (e.key === 'Escape' && !list.hidden) { list.hidden = true; }
      else return;
      e.preventDefault(); e.stopPropagation();
    });
    list.addEventListener('mousedown', e => e.preventDefault());           // keep the typing box focused
    list.addEventListener('click', e => { const b = e.target.closest('[data-pick]'); if (b) pick(shown[+b.dataset.pick]); });
    chosenBox.addEventListener('click', e => {
      const b = e.target.closest('[data-unpick]'); if (!b) return;
      chosen = chosen.filter(p => p.code !== b.dataset.unpick); drawChosen(); drawList(); who.focus();
    });
    field.addEventListener('click', e => { if (e.target === field) who.focus(); });
    fetch(document.body.dataset.chatPeople, { credentials: 'same-origin', headers: { Accept: 'application/json' } })
      .then(r => r.json()).then(j => {
        everybody = j.people || [];
        if (everybody.length < 2) who.placeholder = W.nobody || 'Nobody else is in this business yet.';
        drawList();
      }).catch(() => fail(W.failed || 'Something went wrong. Try again.'));
    setTimeout(() => who.focus(), 50);
    m.querySelector('[data-chat-send]').addEventListener('click', ev => {
      const btn = ev.currentTarget;
      const to = chosen.map(p => p.code);
      if (!to.length) { who.focus(); return fail(W.pick || 'Choose who gets it.'); }
      if (!body.value.trim()) { body.focus(); return fail(W.write || 'Write a message first.'); }
      const csrf = (document.querySelector('meta[name=csrf-token]') || {}).content || '';
      btn.disabled = true;
      fetch(document.body.dataset.chatShare, { method: 'POST', credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json', Accept: 'application/json', 'X-CSRFToken': csrf },
        body: JSON.stringify({ to, body: body.value, about, link }) })
        .then(r => r.json()).then(j => {
          if (!j.ok) { btn.disabled = false; return fail(j.error || W.failed || 'Something went wrong.'); }
          Countwell.closeModal(); Countwell.toast && Countwell.toast(j.message || W.sent || 'Sent');
        }).catch(() => { btn.disabled = false; fail(W.failed || 'Something went wrong. Try again.'); });
    });
  }

  /* ---------- the menu on screen ---------- */
  let stack = [], marked = null;
  const esc = s => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;');
  function closeAll() {
    stack.forEach(m => m.el.remove()); stack = [];
    if (marked) marked.classList.remove('cm-row'); marked = null;
  }
  function closeFrom(level) { while (stack.length > level) stack.pop().el.remove(); }
  function open(items, x, y, level, side) {
    closeFrom(level);
    const el = document.createElement('div');
    el.className = 'cm'; el.setAttribute('role', 'menu'); el.tabIndex = -1;
    el.innerHTML = items.map((it, i) => it === '-' ? '<div class="cm-line" role="separator"></div>' :
      `<button type="button" role="menuitem" class="cm-item${it.danger ? ' danger' : ''}${it.main ? ' main' : ''}" data-i="${i}"` +
      `${it.disabled ? ' disabled' : ''}${it.disabled && it.tip ? ` title="${esc(it.tip)}"` : ''}${it.items ? ' aria-haspopup="menu"' : ''}>` +
      `<span class="cm-icon">${it.current ? '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12l5 5 9-10"/></svg>' : it.icon || ''}</span>` +
      `<span class="cm-label">${esc(it.label)}</span>${it.hint && !it.items ? `<span class="cm-hint">${esc(it.hint)}</span>` : ''}` +
      `${it.items ? '<span class="cm-more">›</span>' : ''}</button>`).join('');
    el.style.visibility = 'hidden';
    document.body.appendChild(el);
    const w = el.offsetWidth, h = el.offsetHeight, vw = window.innerWidth, vh = window.innerHeight;
    let left = side !== undefined ? (side + w > vw - 4 ? x - w + 4 : side - 4) : (x + w > vw - 4 ? x - w : x);
    let top = y + h > vh - 4 ? Math.max(4, (side !== undefined ? y + 36 : y) - h) : y;
    el.style.left = Math.max(4, Math.min(left, vw - w - 4)) + 'px';
    el.style.top = Math.max(4, Math.min(top, vh - h - 4)) + 'px';
    el.style.visibility = '';
    const menu = { el, items, active: -1, timer: 0 };
    stack[level] = menu;
    el.addEventListener('pointerover', e => {
      const b = e.target.closest('.cm-item'); if (!b) return;
      setActive(level, +b.dataset.i);
      clearTimeout(menu.timer);
      const it = items[+b.dataset.i];
      menu.timer = setTimeout(() => it.items && !b.disabled ? openSub(level, +b.dataset.i) : closeFrom(level + 1), it.items ? 120 : 250);
    });
    el.addEventListener('click', e => { const b = e.target.closest('.cm-item'); if (b) choose(level, +b.dataset.i); });
    el.addEventListener('contextmenu', e => e.preventDefault());
    el.addEventListener('keydown', e => onKey(e, level));
    el.focus({ preventScroll: true });
    return menu;
  }
  function setActive(level, i) {
    const m = stack[level]; if (!m) return;
    m.active = i;
    m.el.querySelectorAll('.cm-item').forEach(b => b.classList.toggle('on', +b.dataset.i === i));
  }
  function openSub(level, i) {
    const m = stack[level], b = m.el.querySelector(`[data-i="${i}"]`), r = b.getBoundingClientRect();
    open(m.items[i].items, r.left, r.top - 5, level + 1, r.right);
    m.el.querySelectorAll('.cm-item').forEach(x => x.classList.toggle('on', x === b));
  }
  function choose(level, i) {
    const it = stack[level] && stack[level].items[i];
    if (!it || it === '-' || it.disabled) return;
    if (it.items) { openSub(level, i); stack[level + 1].el.focus(); return; }
    closeAll();
    it.run && it.run();
  }
  function onKey(e, level) {
    const m = stack[level]; if (!m || stack.length - 1 !== level) return;
    const usable = m.items.map((it, i) => (it !== '-' && !it.disabled ? i : -1)).filter(i => i >= 0);
    const at = usable.indexOf(m.active);
    if (e.key === 'ArrowDown') setActive(level, usable[(at + 1) % usable.length]);
    else if (e.key === 'ArrowUp') setActive(level, usable[(at - 1 + usable.length) % usable.length]);
    else if ((e.key === 'Enter' || e.key === ' ') && m.active >= 0) choose(level, m.active);
    else if (e.key === 'ArrowRight' && m.active >= 0 && m.items[m.active].items) { openSub(level, m.active); stack[level + 1].el.focus(); }
    else if (e.key === 'ArrowLeft' && level > 0) { closeFrom(level); stack[level - 1].el.focus(); }
    else if (e.key === 'Escape') closeAll();
    else return;
    e.preventDefault(); e.stopPropagation();
  }
  function showFor(row, x, y) {
    const items = menuFor(row);
    if (!items.length) return false;
    closeAll();
    if (window.Countwell && Countwell.hideTip) Countwell.hideTip();
    marked = row; row.classList.add('cm-row');
    open(items, x, y, 0);
    return true;
  }

  /* ---------- opening and closing ---------- */
  document.addEventListener('contextmenu', e => {
    if (e.target.closest('input, textarea, select, [contenteditable], a[href], .cm')) return;
    const row = rowAt(e.target);
    if (row && showFor(row, e.clientX, e.clientY)) e.preventDefault();
  });
  document.addEventListener('click', e => {                     // the ⋮ in the line's last cell
    if (!e.isTrusted) return;                                    // (a menu item pressing the hidden button)
    const cell = e.target.closest(ACTIONS);
    if (!cell || e.target.closest('.seen-eye')) return;
    const r = cell.getBoundingClientRect(), row = rowAt(cell);
    if (row && showFor(row, r.right - 8, r.bottom - 4)) { e.preventDefault(); e.stopPropagation(); }
  }, true);
  let hold = 0;                                                  // a finger held on a line
  document.addEventListener('pointerdown', e => {
    if (stack.length && !e.target.closest('.cm')) closeAll();
    if (e.pointerType !== 'touch') return;
    const row = rowAt(e.target);
    if (row) hold = setTimeout(() => showFor(row, e.clientX, e.clientY), 550);
  }, true);
  ['pointerup', 'pointermove', 'pointercancel'].forEach(t => document.addEventListener(t, () => clearTimeout(hold), true));
  window.addEventListener('blur', closeAll);
  window.addEventListener('resize', closeAll);
  window.addEventListener('scroll', e => { if (!(e.target.closest && e.target.closest('.cm'))) closeAll(); }, true);
})();
