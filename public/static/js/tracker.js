/* Trackers: items × periods with + or − amounts and totals (Personal Goals, business Reports; each page passes its
   look and words). Saved as you type (cfg.saveUrl, checked by tracker_table.py); while saving fails a copy stays in
   localStorage (cw-tracker:<code>) and is sent again.
   - columns keep their letter and items their number for good (explanations refer to them)
   - widths are dragged on a header edge (double-click resets); the Item column stays put
   - "Add explanation" lists notes only for columns and items that have one
   Needs: #trk, #trk-notes, #trk-title, #trk-status, #trk-first, #trk-by, #trk-by-wrap, #trk-add-row, #trk-add-col,
   #trk-sign and <meta name="csrf-token">. */
window.CountWellTracker = function (cfg, theme) {
    const W = cfg.words, KEY = 'cw-tracker:' + cfg.code;
    const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
    const WIDTH = { item: 220, column: 150, total: 130, min: 70, max: 800 };
    let data = cfg.data, title = cfg.title;
    const table = document.getElementById('trk'), notesBox = document.getElementById('trk-notes');
    const status = document.getElementById('trk-status'), titleInput = document.getElementById('trk-title');
    const firstSel = document.getElementById('trk-first'), bySel = document.getElementById('trk-by');
    const csrf = (document.querySelector('meta[name="csrf-token"]') || {}).content || '';
    const store = {
        get() { try { return JSON.parse(localStorage.getItem(KEY) || 'null'); } catch (e) { return null; } },
        set(v) { try { localStorage.setItem(KEY, JSON.stringify(v)); } catch (e) {} },
        clear() { try { localStorage.removeItem(KEY); } catch (e) {} },
    };

    // ---- letters for columns, numbers for items: given once, never again ----
    const letters = n => { let s = ''; while (n > 0) { const r = (n - 1) % 26; s = String.fromCharCode(65 + r) + s; n = Math.floor((n - 1) / 26); } return s; };
    const letterNumber = s => /^[A-Z]{1,3}$/.test(s || '') ? [...s].reduce((n, ch) => n * 26 + ch.charCodeAt(0) - 64, 0) : 0;
    function normalise() {
        data.columns = data.columns || []; data.rows = data.rows || [];
        data.sort = data.sort || { by: '', first: '' };
        data.seq = data.seq || { col: 0, row: 0 };
        data.seq.col = Math.max(data.seq.col || 0, ...data.columns.map(c => letterNumber(c.key)), 0);
        data.seq.row = Math.max(data.seq.row || 0, ...data.rows.map(r => +r.key || 0), 0);
        const usedC = new Set(), usedR = new Set();
        data.columns.forEach(c => { const n = letterNumber(c.key); if (!n || usedC.has(n)) c.key = letters(++data.seq.col); usedC.add(letterNumber(c.key)); });
        data.rows.forEach(r => { const n = +r.key || 0; if (!n || usedR.has(n)) r.key = ++data.seq.row; usedR.add(+r.key); });
    }

    // ---- amounts: whole cents ----
    const fmt = new Intl.NumberFormat(undefined, { maximumFractionDigits: 2 });
    const show = (c, plus = true) => c == null || c === 0 && !plus ? '' : (c > 0 && plus ? '+' : c < 0 ? '-' : '') + fmt.format(Math.abs(c) / 100);
    function parse(text) {
        let s = String(text || '').trim().replace(/[−‒–—]/g, '-');
        if (!s) return null;
        let sign = 1;
        if (/^\(.*\)$/.test(s)) { sign = -1; s = s.slice(1, -1); }
        if (s.startsWith('-')) { sign = -sign; s = s.slice(1); } else if (s.startsWith('+')) s = s.slice(1);
        s = s.replace(/[\s,'_]/g, '');
        if (!/^\d*\.?\d+$|^\d+\.$/.test(s)) return NaN;
        return sign * Math.round(parseFloat(s) * 100);
    }
    const cell = (r, cid) => (r.cells || {})[cid] || 0;
    const rowTotal = r => data.columns.reduce((t, c) => t + cell(r, c.id), 0);
    const colTotal = cid => data.rows.reduce((t, r) => t + cell(r, cid), 0);
    const tone = c => c < 0 ? theme.minus : c > 0 ? theme.plus : theme.zero;
    const newId = (p, list) => { let n = 1; const ids = new Set(list.map(x => x.id)); while (ids.has(p + n)) n++; return p + n; };

    function order() {
        const idx = data.rows.map((r, i) => i);
        const { by, first } = data.sort;
        if (!by || !first) return idx;
        const v = i => by === 'total' ? rowTotal(data.rows[i]) : cell(data.rows[i], by);
        return idx.sort((a, b) => (first === 'plus' ? v(b) - v(a) : v(a) - v(b)) || a - b);
    }

    // ---- drawing ----
    const H = theme.head;
    const PIN = 'position:sticky;left:0;z-index:10;box-shadow:1px 0 0 ' + theme.line + ';';   // the Item column stays put when the table scrolls sideways
    function el(tag, attrs = {}, ...kids) {
        const e = document.createElement(tag);
        for (const [k, v] of Object.entries(attrs)) {
            if (k === 'class') e.className = v; else if (k === 'text') e.textContent = v;
            else if (k === 'value') e.value = v;
            else if (k.startsWith('on')) e.addEventListener(k.slice(2), v);
            else if (v === true) e.setAttribute(k, ''); else if (v !== false && v != null) e.setAttribute(k, v);
        }
        kids.flat().forEach(k => k != null && e.append(k));
        return e;
    }
    const grow = t => { t.style.height = 'auto'; t.style.height = (t.scrollHeight + t.offsetHeight - t.clientHeight) + 'px'; };   // + its border
    const growAll = root => root.querySelectorAll('textarea').forEach(grow);
    const xBtn = (label, on) => { const b = el('button', { type: 'button', class: theme.x, title: label, 'aria-label': label, tabindex: '-1', onclick: on });
                                  b.innerHTML = theme.xIcon; return b; };
    // the letter / number chip; with an explanation it is marked, and it jumps to the explanation
    const chip = (text, kind, id, note) => el('button', {
        type: 'button', tabindex: '-1', class: (note ? theme.chipNote : theme.chip), title: note ? W.seeNote : W.addNote,
        'aria-label': `${text}: ${note ? W.seeNote : W.addNote}`, text: String(text) + (note ? ' •' : ''),
        onclick: () => { const x = find(kind, id);          // has one: show it; none yet: open the form for it
                         const shown = x && x.note && document.getElementById(`note-${kind}-${id}`);
                         if (shown) shown.scrollIntoView({ block: 'center', behavior: 'smooth' }); else openNote(kind, id); } });
    const handle = which => el('div', { class: 'trk-resize', 'data-resize': which, title: W.resize, 'aria-hidden': 'true',
        style: 'position:absolute;top:0;right:-4px;width:9px;height:100%;cursor:col-resize;z-index:12;touch-action:none' },
        el('span', { style: `position:absolute;top:20%;bottom:20%;left:4px;width:2px;border-radius:2px;background:${theme.resizeLine}` }));
    // a column's name: shown as text next to its letter; click (or Enter) to rename it in place
    function titleView(c) {
        const span = el('span', { class: theme.colTitleView || theme.colTitle, role: 'button', tabindex: '0', title: W.rename,
                                   'data-col-title': c.id, text: c.title || `${W.column} ${c.key}` });
        span.addEventListener('click', () => editTitle(c, span));
        span.addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); editTitle(c, span); } });
        return span;
    }
    function editTitle(c, span) {
        const box = el('textarea', { class: theme.colTitle, rows: 1, value: c.title || '', maxlength: 80, 'aria-label': `${W.column} ${c.key}`,
                                     spellcheck: 'false', 'data-col-title': c.id, style: 'resize:none;overflow:hidden;text-align:center;display:block;width:100%;margin-top:4px',
                                     oninput: e => { c.title = e.target.value.replace(/\n/g, ' '); grow(e.target); fillBy(); changed(); } });
        box.addEventListener('blur', () => { box.replaceWith(titleView(c)); renderNotes(); });
        span.replaceWith(box);
        grow(box); box.focus(); box.select();
    }
    function cellClass(c, bad) { return theme.cell + ' ' + (bad ? theme.cellBad : c < 0 ? theme.cellMinus : theme.cellPlain); }
    const itemDefault = () => Math.min(WIDTH.item, Math.max(140, Math.round(innerWidth * 0.4)));   // narrower on phones
    const widthOf = which => which === 'item' ? (data.item_width || itemDefault()) : which === 'total' ? (data.total_width || WIDTH.total)
                                              : ((data.columns.find(c => c.id === which) || {}).width || WIDTH.column);
    function tableWidth() { return widthOf('item') + data.columns.reduce((s, c) => s + widthOf(c.id), 0) + widthOf('total'); }

    function render() {
        const cols = el('colgroup', {}, el('col', { 'data-col': 'item', style: `width:${widthOf('item')}px` }),
            data.columns.map(c => el('col', { 'data-col': c.id, style: `width:${widthOf(c.id)}px` })),
            el('col', { 'data-col': 'total', style: `width:${widthOf('total')}px` }));
        const head = el('tr', {},
            el('th', { class: `${H} text-left align-bottom`, style: PIN + 'background:' + theme.headBg },
                el('span', { text: W.item }), handle('item')),
            data.columns.map(c => el('th', { class: `${H} align-bottom`, style: 'position:relative;padding-top:18px' },
                data.columns.length > 1 ? el('span', { style: 'position:absolute;top:2px;right:8px' }, xBtn(W.removeCol, () => removeCol(c))) : null,
                el('div', { class: 'text-center leading-snug', 'data-col-head': c.id },      // "A  What I need …": one centred line that wraps together
                    (() => { const b = chip(c.key, 'c', c.id, c.note); b.style.cssText += ';display:inline-block;vertical-align:baseline;margin:0 6px 0 0'; return b; })(),
                    titleView(c)),
                handle(c.id))),
            el('th', { class: `${H} text-right align-bottom`, style: 'position:relative' }, el('span', { text: W.total }), handle('total')));
        const body = order().map(i => {
            const r = data.rows[i], t = rowTotal(r);
            return el('tr', { 'data-row': r.id, class: theme.rowHover || '' },
                el('td', { class: `${theme.rowLine} px-1.5 py-1 align-top`, style: PIN + 'background:' + theme.pinBg },
                    el('div', { class: 'flex items-start gap-1' },
                        chip(r.key, 'r', r.id, r.note),
                        el('textarea', { class: theme.label, rows: 1, value: r.label || '', maxlength: 120, placeholder: W.itemName,
                                         'aria-label': `${W.item} ${r.key}`, style: 'resize:none;overflow:hidden', 'data-label': r.id,
                                         oninput: e => { r.label = e.target.value.replace(/\n/g, ' '); grow(e.target); changed(); },
                                         onchange: renderNotes }),
                        xBtn(W.removeRow, () => removeRow(r)))),
                data.columns.map(c => {
                    const v = cell(r, c.id);
                    return el('td', { class: `${theme.rowLine} px-1.5 py-1 align-top` },
                        el('input', { class: cellClass(v), value: v ? show(v) : '', inputmode: 'text', autocomplete: 'off', placeholder: '0',
                                      'data-r': r.id, 'data-c': c.id, 'aria-label': `${r.label || W.item} · ${c.title}` }));
                }),
                el('td', { class: `${theme.rowLine} px-3 py-2 text-right tabular-nums font-semibold whitespace-nowrap align-top ${tone(t)}`, 'data-row-total': r.id, text: show(t) || '0' }));
        });
        const foot = el('tr', {},
            el('td', { class: `${theme.foot} px-4 py-3 font-bold`, style: PIN + 'background:' + theme.footBg, text: W.total }),
            data.columns.map(c => { const t = colTotal(c.id);
                return el('td', { class: `${theme.foot} px-3.5 py-3 text-right tabular-nums font-bold whitespace-nowrap ${tone(t)}`, 'data-col-total': c.id, text: show(t) || '0' }); }),
            (() => { const t = data.rows.reduce((s, r) => s + rowTotal(r), 0);
                return el('td', { class: `${theme.grand} px-3.5 py-3 text-right tabular-nums font-bold whitespace-nowrap ${tone(t)}`, 'data-grand': '', text: show(t) || '0' }); })());
        table.style.tableLayout = 'fixed';
        table.style.width = tableWidth() + 'px';
        table.replaceChildren(cols, el('thead', {}, head), el('tbody', {}, body), el('tfoot', {}, foot));
        growAll(table);
        renderNotes();
        renderOverview();
    }

    // ---- explanations: only the columns and items that have one, each typed line numbered ----
    const find = (kind, id) => (kind === 'c' ? data.columns : data.rows).find(x => x.id === id);
    const lines = text => String(text || '').split('\n').map(l => l.replace(/^\s*(?:[-•*·]|\d+[.)])\s+/, '').trim()).filter(Boolean);
    const nameOf = (kind, x) => (kind === 'c' ? x.title : x.label) || `${kind === 'c' ? W.column : W.item} ${x.key}`;
    let composer = null;                               // {target: "c:c1" | "r:r1" | "", text, saved}
    function noteView(x) {
        const parts = lines(x.note);
        if (parts.length === 1) return el('p', { class: theme.noteText, text: parts[0] });
        return el('ol', { class: theme.noteList }, parts.map((p, i) => el('li', { class: 'flex gap-2' },
            el('span', { class: theme.noteNumber, text: `${i + 1}` }), el('span', { class: 'min-w-0', text: p }))));
    }
    function composerForm() {
        const btn = (text, cls, on) => el('button', { type: 'button', class: cls, text, onclick: on });
        const option = (kind, x) => el('option', { value: `${kind}:${x.id}`, text: `${x.key} · ${nameOf(kind, x)}${x.note ? ' ✓' : ''}` });
        const pick = el('select', { class: theme.noteSelect, id: 'trk-note-target', 'aria-label': W.noteFor },
            el('option', { value: '', text: W.choose }),
            el('optgroup', { label: W.columns }, data.columns.map(c => option('c', c))),
            el('optgroup', { label: W.items }, order().map(i => option('r', data.rows[i]))));
        pick.value = composer.target;
        const box = el('textarea', { id: 'trk-note-text', class: theme.noteArea, rows: 4, maxlength: 4000, value: composer.text,
                                     placeholder: W.notePlaceholder, style: 'resize:vertical;overflow:hidden',
                                     oninput: e => { composer.text = e.target.value; grow(e.target); } });
        pick.addEventListener('change', () => {          // another one chosen: show what it already has, to change it
            composer.target = pick.value;
            const [kind, id] = composer.target.split(':'), x = composer.target && find(kind, id);
            composer.text = composer.saved = (x && x.note) || '';
            box.value = composer.text; grow(box); box.focus();
        });
        box.addEventListener('keydown', e => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); saveNote(); }
                                                if (e.key === 'Escape') closeComposer(); });
        const [kind, id] = (composer.target || ':').split(':'), current = composer.target && find(kind, id);
        return el('div', { id: 'trk-composer', class: theme.composer },
            el('label', { class: 'flex flex-col gap-1' }, el('span', { class: theme.notesHead, text: W.noteFor }), pick),
            box,
            el('div', { class: 'flex flex-wrap items-center gap-2' },
                btn(W.save, theme.btnSave, saveNote), btn(W.cancel, theme.btnPlain, closeComposer),
                current && current.note ? btn(W.removeNote, theme.btnDanger, () => { composer.text = ''; saveNote(); }) : null,
                el('span', { class: theme.notesHint, text: W.noteTip })));
    }
    function renderNotes() {
        if (!notesBox) return;
        const noted = (list, kind) => list.filter(x => x.note).map(x => el('div', { id: `note-${kind}-${x.id}`, class: 'flex items-start gap-2.5 scroll-mt-24' },
            el('span', { class: theme.chipNote, style: 'margin-top:2px', text: String(x.key) }),
            el('div', { class: 'flex min-w-0 flex-1 flex-col gap-1.5' },
                el('div', { class: 'flex flex-wrap items-baseline justify-between gap-2' },
                    el('span', { class: theme.notesName, text: nameOf(kind, x) }),
                    el('button', { type: 'button', class: theme.btnPlain, text: W.edit, onclick: () => openNote(kind, x.id) })),
                noteView(x))));
        const cols = noted(data.columns, 'c'), rows = noted(order().map(i => data.rows[i]), 'r');
        const group = (heading, items) => items.length ? el('div', { class: 'flex flex-col gap-4' }, el('h4', { class: theme.notesHead, text: heading }), items) : null;
        notesBox.replaceChildren(el('div', { class: 'flex flex-col gap-5' },
            el('div', { class: 'flex flex-wrap items-start justify-between gap-3' },
                el('div', {}, el('h3', { class: theme.notesTitle, text: W.notesTitle }), el('p', { class: theme.notesHint, text: W.notesHint })),
                composer ? null : el('button', { type: 'button', class: theme.btnAdd, text: '+ ' + W.addNote, onclick: () => openNote('', '') })),
            composer ? composerForm() : null,
            group(W.columns, cols), group(W.items, rows),
            !cols.length && !rows.length && !composer ? el('p', { class: theme.noteEmpty, text: W.noNotes }) : null));
        growAll(notesBox);
    }
    function openNote(kind, id) {
        const x = kind && find(kind, id);
        composer = { target: x ? `${kind}:${id}` : '', text: (x && x.note) || '', saved: (x && x.note) || '' };
        renderNotes();
        const form = document.getElementById('trk-composer');
        form.scrollIntoView({ block: 'center', behavior: 'smooth' });
        const focus = x ? document.getElementById('trk-note-text') : document.getElementById('trk-note-target');
        focus.focus({ preventScroll: true });
        if (x) focus.setSelectionRange(focus.value.length, focus.value.length);
    }
    function closeComposer() { composer = null; renderNotes(); }
    function saveNote() {
        if (!composer) return;
        if (!composer.target) { const pick = document.getElementById('trk-note-target'); pick.focus(); pick.classList.add(...theme.noteMissing.split(' ')); return; }
        const [kind, id] = composer.target.split(':'), x = find(kind, id);
        if (!x) return closeComposer();
        const text = String(composer.text || '').replace(/\r\n/g, '\n').trim();
        if (text) x.note = text; else delete x.note;
        composer = null;
        renderNotes(); markChip(kind, x); changed();
        const shown = document.getElementById(`note-${kind}-${id}`);
        if (shown) shown.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
    }
    function markChip(kind, x) {            // the chip in the table shows whether there is an explanation
        const sel = kind === 'c' ? `[data-col-title="${x.id}"]` : `[data-label="${x.id}"]`;
        const host = table.querySelector(sel);
        const btn = host && host.parentElement.querySelector('button');      // the letter / number chip next to the name
        if (btn) { btn.className = x.note ? theme.chipNote : theme.chip; btn.textContent = String(x.key) + (x.note ? ' •' : ''); }
    }
    function refreshTotals(r) {
        const tones = [theme.minus, theme.plus, theme.zero];
        const set = (node, t) => { if (node) { node.textContent = show(t) || '0'; tones.forEach(x => node.classList.remove(...x.split(' '))); node.classList.add(...tone(t).split(' ')); } };
        if (r) set(table.querySelector(`[data-row-total="${r.id}"]`), rowTotal(r));
        data.columns.forEach(c => set(table.querySelector(`[data-col-total="${c.id}"]`), colTotal(c.id)));
        set(table.querySelector('[data-grand]'), data.rows.reduce((s, x) => s + rowTotal(x), 0));
        renderOverview();
    }
    // ---- overview above the table (#trk-overview, if the page has it): the numbers that matter, and a bar for each
    // column's total, redrawn as you type ----
    const overviewBox = document.getElementById('trk-overview');
    const OW = Object.assign({ grand: 'Total', latest: 'Latest', best: 'Best item', worst: 'Weakest item', chart: 'Totals by column',
                               vs: 'vs {col}', first: 'First column', size: '{c} columns · {r} items', none: '—', empty: 'Add items and amounts to see the overview.' }, W.overview || {});
    const fill = (text, v) => text.replace(/\{(\w+)\}/g, (m, k) => (k in v ? v[k] : m));
    function renderOverview() {
        if (!overviewBox) return;
        const totals = data.columns.map(c => ({ c, t: colTotal(c.id) }));
        const items = data.rows.filter(r => r.label || Object.keys(r.cells || {}).length).map(r => ({ r, t: rowTotal(r) }));
        const grand = totals.reduce((s, x) => s + x.t, 0);
        const name = r => r.label || `${W.item} ${r.key}`;
        const tile = (label, value, tn, note, noteTone) => el('div', { class: theme.ovTile || '' },
            el('span', { class: theme.ovLabel || '', text: label }),
            el('b', { class: `${theme.ovValue || ''} ${tn || ''}`, text: value }),
            el('span', { class: `${theme.ovNote || ''} ${noteTone || ''}`, text: note || '\u00a0' }));
        if (!items.length) {
            overviewBox.replaceChildren(el('p', { class: theme.ovEmpty || theme.noteEmpty, text: OW.empty }));
            return;
        }
        const last = totals[totals.length - 1], prev = totals[totals.length - 2];
        const sorted = items.slice().sort((a, b) => b.t - a.t);
        const best = sorted[0], worst = sorted[sorted.length - 1];
        const change = last && prev ? last.t - prev.t : null;
        const tiles = el('div', { class: theme.ovTiles || '' },
            tile(OW.grand, show(grand) || '0', tone(grand), fill(OW.size, { c: data.columns.length, r: items.length })),
            last ? tile(last.c.title || `${W.column} ${last.c.key}`, show(last.t) || '0', tone(last.t),
                        change == null ? OW.first : `${change > 0 ? '▲' : change < 0 ? '▼' : '='} ${show(change, false) || '0'} ${fill(OW.vs, { col: prev.c.title || prev.c.key })}`,
                        change > 0 ? theme.plus : change < 0 ? theme.minus : theme.zero) : null,
            tile(OW.best, show(best.t) || '0', tone(best.t), name(best.r)),
            tile(OW.worst, items.length > 1 ? (show(worst.t) || '0') : OW.none, items.length > 1 ? tone(worst.t) : theme.zero, items.length > 1 ? name(worst.r) : ''));
        // bars: up for a plus, down for a minus, from one zero line
        const up = Math.max(0, ...totals.map(x => x.t)), down = Math.max(0, ...totals.map(x => -x.t));
        const bars = el('div', { class: theme.ovBars || '', style: `display:grid;grid-template-columns:repeat(${totals.length},minmax(0,1fr));gap:6px;height:150px;align-items:stretch` },
            totals.map(x => el('div', { style: 'display:flex;flex-direction:column;min-width:0', title: `${x.c.key} · ${x.c.title || W.column}: ${show(x.t) || '0'}` },
                el('div', { style: `flex:${up || (down ? 0 : 1)} 1 0;display:flex;align-items:flex-end;justify-content:center` },
                    x.t > 0 ? el('div', { style: `width:min(100%,46px);height:${x.t / (up || 1) * 100}%;min-height:3px;border-radius:6px 6px 2px 2px;background:${theme.ovPlus || '#16a34a'}` }) : null),
                el('div', { style: `height:1px;background:${theme.ovAxis || '#cbd5e1'}` }),
                el('div', { style: `flex:${down} 1 0;display:flex;align-items:flex-start;justify-content:center` },
                    x.t < 0 ? el('div', { style: `width:min(100%,46px);height:${-x.t / (down || 1) * 100}%;min-height:3px;border-radius:2px 2px 6px 6px;background:${theme.ovMinus || '#dc2626'}` }) : null))));
        const labels = el('div', { style: `display:grid;grid-template-columns:repeat(${totals.length},minmax(0,1fr));gap:6px;margin-top:6px` },
            totals.map(x => el('span', { class: theme.ovBarLabel || '', style: 'min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;text-align:center', text: x.c.title || x.c.key })));
        overviewBox.replaceChildren(tiles, totals.length
            ? el('div', { class: theme.ovChart || '' }, el('span', { class: theme.ovLabel || '', text: OW.chart }), bars, labels) : '');
    }
    function fillBy() {
        const keep = data.sort.by;
        bySel.replaceChildren(...data.columns.map(c => el('option', { value: c.id, text: `${c.key} · ${c.title || W.column}` })), el('option', { value: 'total', text: W.total }));
        bySel.value = keep && [...bySel.options].some(o => o.value === keep) ? keep : (data.columns[data.columns.length - 1] || {}).id || 'total';
        firstSel.value = data.sort.first || '';
        document.getElementById('trk-by-wrap').style.display = firstSel.value ? '' : 'none';
    }

    // ---- dragging a column's edge ----
    table.addEventListener('pointerdown', e => {
        const h = e.target.closest('[data-resize]');
        if (!h) return;
        e.preventDefault();
        const which = h.dataset.resize, col = table.querySelector(`col[data-col="${which}"]`);
        const start = e.clientX, startW = widthOf(which);
        h.setPointerCapture(e.pointerId);
        const move = ev => {
            const w = Math.min(WIDTH.max, Math.max(WIDTH.min, Math.round(startW + ev.clientX - start)));
            setWidth(which, w);
            col.style.width = w + 'px';
            table.style.width = tableWidth() + 'px';
        };
        const up = () => { h.removeEventListener('pointermove', move); h.removeEventListener('pointerup', up); h.removeEventListener('pointercancel', up);
                           growAll(table); changed(); };
        h.addEventListener('pointermove', move); h.addEventListener('pointerup', up); h.addEventListener('pointercancel', up);
    });
    table.addEventListener('dblclick', e => {           // back to the normal width
        const h = e.target.closest('[data-resize]');
        if (!h) return;
        setWidth(h.dataset.resize, null);
        render(); changed();
    });
    function setWidth(which, w) {
        if (which === 'item') { if (w) data.item_width = w; else delete data.item_width; }
        else if (which === 'total') { if (w) data.total_width = w; else delete data.total_width; }
        else { const c = data.columns.find(x => x.id === which); if (c) { if (w) c.width = w; else delete c.width; } }
    }

    // ---- typing in a box ----
    let lastCell = null;
    table.addEventListener('focusin', e => { if (e.target.dataset.c) lastCell = e.target; });
    table.addEventListener('input', e => {
        const input = e.target;
        if (!input.dataset.c) return;
        const r = data.rows.find(x => x.id === input.dataset.r), v = parse(input.value);
        input.className = cellClass(Number.isNaN(v) ? 0 : v || 0, Number.isNaN(v));
        input.title = Number.isNaN(v) ? W.notNumber : '';
        if (Number.isNaN(v)) return;                       // keep the last good amount until it reads as a number
        r.cells = r.cells || {};
        if (v) r.cells[input.dataset.c] = v; else delete r.cells[input.dataset.c];
        refreshTotals(r);
        changed();
    });
    table.addEventListener('change', e => {
        const input = e.target;
        if (!input.dataset.c) return;
        const v = parse(input.value);
        if (!Number.isNaN(v)) input.value = v ? show(v) : '';
        if (data.sort.first) render();                     // rows move once you leave the box, not while typing
    });
    table.addEventListener('keydown', e => {
        if (e.key !== 'Enter' || !['INPUT', 'TEXTAREA'].includes(e.target.tagName)) return;
        e.preventDefault();                                 // names stay on one logical line (they still wrap)
        if (e.target.dataset.colTitle) { e.target.blur(); return; }
        const td = e.target.closest('td'), tr = e.target.closest('tr');
        if (!td) return;
        const col = [...tr.children].indexOf(td), next = tr.nextElementSibling;
        if (e.target.dataset.label && tr.parentElement.tagName === 'TBODY') {
            // Enter in an item's name: a new empty item right below it (or the empty one already there)
            const r = data.rows.find(x => x.id === e.target.dataset.label);
            const below = next && data.rows.find(x => x.id === next.dataset.row);
            const empty = x => x && !x.label && !Object.keys(x.cells || {}).length && !x.note;
            if (empty(below)) next.querySelector('textarea').focus();
            else addRow(0, r);
            return;
        }
        const target = next && next.children[col] && next.children[col].querySelector('input, textarea');
        if (target) target.focus();
        else if (tr.parentElement.tagName === 'TBODY') addRow(col);
    });
    const signBtn = document.getElementById('trk-sign');
    signBtn.addEventListener('mousedown', e => e.preventDefault());        // keep the box selected
    signBtn.addEventListener('click', () => {
        if (!lastCell || !document.body.contains(lastCell)) return;
        const v = parse(lastCell.value);
        if (!v || Number.isNaN(v)) { lastCell.value = '-'; lastCell.focus(); return; }
        lastCell.value = show(-v);
        lastCell.dispatchEvent(new Event('input', { bubbles: true }));
        lastCell.focus();
    });

    // ---- rows and columns ----
    function addRow(focusCol = 0, after = null) {       // at the end, or right below the item `after`
        if (data.rows.length >= cfg.limits.rows) return say(W.tooMany);
        const r = { id: newId('r', data.rows), key: ++data.seq.row, label: '', cells: {} };
        const at = after ? data.rows.indexOf(after) : -1;
        if (at >= 0) data.rows.splice(at + 1, 0, r); else data.rows.push(r);
        render(); changed();
        const tr = table.querySelector(`[data-row="${r.id}"]`);
        if (tr) tr.children[focusCol > 0 ? focusCol : 0].querySelector('input, textarea').focus();
    }
    function nextTitle() {
        const last = (data.columns[data.columns.length - 1] || {}).title || '';
        const m = last.match(/^([A-Za-z]+)\.?\s+(\d{4})$/);
        if (m) {
            const i = MONTHS.findIndex(x => x.toLowerCase().startsWith(m[1].toLowerCase().slice(0, 3)));
            if (i >= 0) return i === 11 ? `${MONTHS[0]} ${+m[2] + 1}` : `${MONTHS[i + 1]} ${m[2]}`;
        }
        return `${W.column} ${letters(data.seq.col + 1)}`;
    }
    function addCol() {
        if (data.columns.length >= cfg.limits.columns) return say(W.tooMany);
        const c = { id: newId('c', data.columns), key: letters(data.seq.col + 1), title: nextTitle() };
        data.seq.col += 1;
        data.columns.push(c);
        fillBy(); render(); changed();
        const th = table.querySelector('thead tr').children[data.columns.length];
        th.scrollIntoView({ inline: 'end', block: 'nearest' });
        const first = table.querySelector(`tbody [data-c="${c.id}"]`);
        if (first) first.focus();
    }
    // Our own pop-ups, never the browser's
    const say = msg => window.Countwell && Countwell.toast && Countwell.toast(msg, 'error');
    const sure = (needed, title) => !needed ? Promise.resolve(true)
        : window.Countwell && Countwell.ask ? Countwell.ask({ title, ok: W.remove, tone: 'danger' }) : Promise.resolve(false);
    async function removeRow(r) {
        if (!await sure(Object.keys(r.cells || {}).length || r.note, W.confirmRow)) return;
        data.rows = data.rows.filter(x => x !== r);
        if (!data.rows.length) data.rows.push({ id: 'r1', key: ++data.seq.row, label: '', cells: {} });
        render(); changed();
    }
    async function removeCol(c) {
        if (!await sure(data.rows.some(r => (r.cells || {})[c.id]) || c.note, W.confirmCol)) return;
        data.columns = data.columns.filter(x => x !== c);
        data.rows.forEach(r => { if (r.cells) delete r.cells[c.id]; });
        if (data.sort.by === c.id) data.sort.by = '';
        fillBy(); render(); changed();
    }
    document.getElementById('trk-add-row').addEventListener('click', () => addRow());
    document.getElementById('trk-add-col').addEventListener('click', addCol);
    firstSel.addEventListener('change', () => { data.sort.first = firstSel.value; data.sort.by = firstSel.value ? bySel.value : ''; fillBy(); render(); changed(); });
    bySel.addEventListener('change', () => { data.sort.by = bySel.value; render(); changed(); });
    titleInput.addEventListener('input', () => { title = titleInput.value; changed(); });

    // ---- saving: as you type; a copy stays on this device until the server has it ----
    let timer = null, busy = false, again = false, dirty = false;
    function changed() {
        dirty = true;
        renderOverview();
        store.set({ data, title, at: Date.now() });
        status.innerHTML = theme.savingIcon + W.saving;
        clearTimeout(timer);
        timer = setTimeout(send, 700);
    }
    async function send() {
        if (busy) { again = true; return; }
        busy = true; again = false;
        try {
            const res = await fetch(cfg.saveUrl, { method: 'POST', credentials: 'same-origin',
                headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf, 'Accept': 'application/json' },
                body: JSON.stringify({ data, title }) });
            const body = await res.json().catch(() => ({}));
            if (res.ok && body.ok) {
                if (!again) { dirty = false; store.clear(); status.innerHTML = theme.savedIcon + W.saved; }
            } else if (res.status === 422) {
                status.innerHTML = '<span class="' + theme.minus + '"></span>'; status.firstChild.textContent = body.error || '';
            } else if (res.status === 401 || res.redirected) {
                status.innerHTML = '<span class="' + theme.warn + '"></span>'; status.firstChild.textContent = W.offline;      // signed out: kept here, sent after signing in
            } else throw new Error(res.status);
        } catch (err) {
            status.innerHTML = '<span class="' + theme.warn + '"></span>'; status.firstChild.textContent = W.offline;
            clearTimeout(timer); timer = setTimeout(send, 5000);
        } finally {
            busy = false;
            if (again) send();
        }
    }
    addEventListener('online', () => { if (dirty) send(); });
    // Leaving with changes not sent yet: kept on this device and brought back next time (no browser pop-up)
    addEventListener('pagehide', () => { if (dirty) store.set({ data, title, at: Date.now() }); });
    document.addEventListener('cw:leave', () => { if (dirty) store.set({ data, title, at: Date.now() }); });   // another sidebar page, in place
    addEventListener('resize', () => growAll(document));

    // Changes typed last time that never reached the server come back first
    const kept = store.get();
    if (kept && kept.data && JSON.stringify(kept.data) !== JSON.stringify(data)) {
        data = kept.data; title = kept.title || title; titleInput.value = title;
        normalise();
        status.textContent = W.restored;
        setTimeout(changed, 50);
    } else { store.clear(); normalise(); }
    fillBy();
    render();
};
