/* Stock → ≡ → 3D view: the shelves drawn from the location names, and where a product is.

   A shelf place is named SH:<shelf>-<level>-<place>: SH:A-02-03 = shelf A, level 2 from the floor, place 3 from the
   left (Add location → Upload a list makes a whole shelf at once: SH:A-{01-02}-{01-03}). A long product lying across
   places 1 to 3 has one wide place, SH:A-02-01-03, drawn as one box; places it lies over are listed apart until
   their stock is moved into it. Shelves stand side by side, as many as there are in a straight row; the first and
   the last stand at the ends as side walls turned in. Other locations (Bulk H/W …) are listed by name.
   Large screens only: below 1024px the menu hides 3D view and the view asks for a wider window.

   The website (stock/index.html) and the desktop app (pages/stock/Shelves3D.tsx, with vendor/shelves3d.js: keep
   the two files the same) both call:

       const view = Shelves3D.mount(element, {locations: [{name, bulk, items: [[sku, name, qty]]}],
                                               products: [[sku, name]], heights: {"A-2": "tall"}, can_size},
                                    words, {saveHeight: (unit, level, size) => Promise<boolean>});
       view.destroy();

   Products are not all the same size, so each level can be drawn Low, Normal, Tall or Very tall: whoever may manage
   locations clicks the level number (01, 02 …) and picks one. */
(function () {
    'use strict';

    const SHELF = /^SH:([A-Z]{1,2})-(\d{1,3})-(\d{1,3})(?:-(\d{1,3}))?$/i;
    const GAP = 6;                                          // between two places (px)
    const WING = 58;                                        // the first and last units: side walls turned in (degrees)
    const BIN = 46;                                         // a normal level's places (px)
    const HEIGHTS = { low: 0.7, normal: 1, tall: 1.5, very_tall: 2.2 };
    const WORDS = {
        find: 'Type a SKU or a product name…',
        clear: 'Clear',
        unit: 'Shelf {u}',
        zoomIn: 'Zoom in',
        zoomOut: 'Zoom out',
        reset: 'Reset view',
        help: 'Drag to turn · scroll to zoom',
        found: 'Found in {n} spots',
        foundOne: 'Found in 1 spot',
        notFound: 'Not on any shelf.',
        alsoIn: 'Not on shelf',
        noMatch: 'No product with that SKU or name.',
        several: '{n} products match: pick one.',
        empty: 'Empty',
        summary: '{units} shelves · {places} places · {full} hold stock',
        pick: 'Type a SKU to light up every place that holds it, or click a place to see what it holds.',
        others: 'Other locations',
        noShelves: 'No shelf places yet. Name them SH:<shelf>-<level>-<place>, e.g. SH:A-01-01 (shelf A, level 1, place 1). A long product lying across places 1 to 3 gets one wide place: SH:A-01-01-03. Make a whole shelf at once with Add location → Upload a list: SH:A-{01-02}-{01-03}.',
        covered: 'Under a wide place: move their stock into it',
        small: 'The 3D view needs a large screen. Make the window wider.',
        height: 'Shelf {u} · level {l}: height',
        heightTip: 'Change the height of this level',
        low: 'Low',
        normal: 'Normal',
        tall: 'Tall',
        very_tall: 'Very tall',
        heightFailed: 'Could not save the height. Try again.',
    };

    const fill = (text, values) => text.replace(/\{(\w+)\}/g, (m, k) => (k in values ? values[k] : m));
    const two = n => String(n).padStart(2, '0');
    const nice = n => Number(n).toLocaleString('en-US');
    const sum = items => items.reduce((s, i) => s + i[2], 0);
    const el = (tag, cls, text) => {
        const e = document.createElement(tag);
        if (cls) e.className = cls;
        if (text != null) e.textContent = text;
        return e;
    };

    function addStyles() {
        if (document.getElementById('shelves3d-css')) return;
        const style = el('style');
        style.id = 'shelves3d-css';
        style.textContent = `
.s3 { --s3-ink: var(--color-ink, var(--c-ink, #111)); --s3-muted: var(--color-muted, var(--c-muted, #6b7280));
  --s3-line: var(--color-line, var(--c-line, #e5e7eb)); --s3-surface: var(--color-surface, var(--c-surface, #fff));
  --s3-subtle: var(--color-subtle, var(--c-subtle, #f4f4f5)); --s3-brand: var(--color-brand, var(--c-brand, #0f766e));
  --s3-frame: #8b1e24; --s3-board: #16a34a; --s3-hot: #4f46e5;
  display: flex; flex-direction: column; gap: 12px; height: 100%; min-height: 0; color: var(--s3-ink); font-size: 13px; }
.s3-small { display: none; margin: auto; max-width: 340px; color: var(--s3-muted); text-align: center; }
@media (max-width: 1023px) { .s3 > * { display: none !important; } .s3 > .s3-small { display: block !important; } }
.s3-find { position: relative; max-width: 560px; }
.s3-find svg { position: absolute; left: 12px; top: 50%; transform: translateY(-50%); color: var(--s3-muted); }
.s3-find input { width: 100%; height: 40px; border: 1px solid var(--s3-line); border-radius: 10px; background: var(--s3-surface);
  padding: 0 38px; font: inherit; font-size: 14px; color: var(--s3-ink); outline: none; }
.s3-find input:focus { border-color: var(--s3-brand); box-shadow: 0 0 0 1px var(--s3-brand); }
.s3-find input::-webkit-search-cancel-button, .s3-find input::-webkit-calendar-picker-indicator { display: none !important; }
.s3-x { position: absolute; right: 8px; top: 50%; transform: translateY(-50%); border: 0; background: none;
  padding: 4px 6px; font-size: 18px; line-height: 1; color: var(--s3-brand); cursor: pointer; }
.s3-body { display: grid; flex: 1; min-height: 0; grid-template-columns: minmax(0, 1fr) 270px; gap: 12px; }
.s3-stage { position: relative; overflow: hidden; border-radius: 14px; background: var(--s3-subtle); perspective: 850px;
  cursor: grab; touch-action: none; user-select: none; }
.s3-stage.s3-drag { cursor: grabbing; }
.s3-world { position: absolute; left: 50%; top: 50%; display: flex; align-items: flex-end; gap: 22px;
  transform-style: preserve-3d; transition: transform .45s ease; }
.s3-drag .s3-world { transition: none; }
.s3-unit { flex: none; border: 2px solid var(--s3-frame); border-radius: 8px; background: color-mix(in srgb, var(--s3-frame) 5%, var(--s3-surface));
  padding: 8px 8px 10px; box-shadow: 0 14px 24px -12px rgb(0 0 0 / .35); }
.s3-wing-l { transform-origin: right center; transform: rotateY(${WING}deg); }
.s3-wing-r { transform-origin: left center; transform: rotateY(-${WING}deg); }
.s3-head { display: flex; align-items: center; gap: 8px; margin-bottom: 10px; font-size: 12px; color: var(--s3-muted); }
.s3-head b { display: grid; place-items: center; width: 20px; height: 22px; border-radius: 5px; background: var(--s3-frame);
  font-size: 12px; color: #fff; }
.s3-level { display: flex; align-items: center; gap: 6px; }
.s3-lvl { width: 18px; flex: none; font-size: 10px; font-weight: 600; color: var(--s3-muted); }
button.s3-lvl { border: 0; border-radius: 4px; background: none; padding: 3px 0; font: inherit; font-size: 10px; font-weight: 600;
  color: var(--s3-muted); cursor: pointer; }
button.s3-lvl:hover, button.s3-lvl[aria-expanded=true] { background: color-mix(in srgb, var(--s3-brand) 15%, transparent); color: var(--s3-brand); }
.s3-menu { position: absolute; z-index: 5; min-width: 190px; border: 1px solid var(--s3-line); border-radius: 12px;
  background: var(--s3-surface); padding: 5px; box-shadow: 0 12px 30px -10px rgb(0 0 0 / .4); cursor: default; }
.s3-menu h6 { margin: 5px 8px 6px; font-size: 11px; font-weight: 600; color: var(--s3-muted); }
.s3-menu button { display: flex; width: 100%; align-items: center; gap: 10px; border: 0; border-radius: 8px; background: none;
  padding: 7px 9px; font: inherit; color: var(--s3-ink); text-align: left; cursor: pointer; }
.s3-menu button:hover { background: var(--s3-subtle); }
.s3-menu button.s3-on { font-weight: 700; color: var(--s3-brand); }
.s3-menu i { display: grid; width: 22px; height: 26px; align-items: end; }
.s3-menu i::before { content: ''; display: block; height: var(--h); border-radius: 3px; background: currentColor; opacity: .35; }
.s3-menu button.s3-on i::before { opacity: .9; }
.s3-places { display: grid; gap: ${GAP}px; }
.s3-board { height: 4px; margin: 4px 0 10px 24px; border-radius: 2px; background: var(--s3-board); }
.s3-level:last-of-type + .s3-board { margin-bottom: 0; }
.s3-bin, .s3-gap { width: 58px; height: var(--s3-h, ${BIN}px); transition: height .25s ease; }
.s3-bin { display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 1px;
  border: 1px solid transparent; border-radius: 8px; background: color-mix(in srgb, var(--s3-muted) 9%, var(--s3-surface));
  padding: 0; font: inherit; line-height: 1.05; color: var(--s3-muted); cursor: pointer;
  transition: background .2s, opacity .2s, box-shadow .2s; }
.s3-bin:hover { border-color: var(--s3-line); }
.s3-bin small { font-size: 9px; }
.s3-wide { background: color-mix(in srgb, var(--s3-muted) 13%, var(--s3-surface)); }
.s3-bin b { font-size: 13px; font-weight: 600; color: var(--s3-ink); }
.s3-bin i { font-size: 9px; font-style: normal; font-weight: 700; }
.s3-dim .s3-bin:not(.s3-hot) { opacity: .45; }
.s3-picked { border-color: var(--s3-hot); }
.s3-hot { background: var(--s3-hot); color: #fff; box-shadow: 0 0 0 4px color-mix(in srgb, var(--s3-hot) 25%, transparent),
  0 0 22px 2px color-mix(in srgb, var(--s3-hot) 55%, transparent); animation: s3-glow 1.6s ease-in-out infinite; }
.s3-hot b { color: #fff; }
@keyframes s3-glow { 50% { box-shadow: 0 0 0 2px color-mix(in srgb, var(--s3-hot) 20%, transparent), 0 0 10px 0 color-mix(in srgb, var(--s3-hot) 40%, transparent); } }
.s3-tools { position: absolute; left: 10px; bottom: 10px; display: flex; align-items: center; gap: 6px; }
.s3-tools button { height: 30px; min-width: 30px; border: 1px solid var(--s3-line); border-radius: 8px; background: var(--s3-surface);
  padding: 0 10px; font: inherit; font-size: 12px; font-weight: 600; color: var(--s3-ink); cursor: pointer; }
.s3-tools button:hover { background: var(--s3-subtle); }
.s3-tools span { margin-left: 4px; font-size: 12px; color: var(--s3-muted); }
.s3-panel { display: flex; min-height: 0; flex-direction: column; gap: 4px; overflow: auto; border: 1px solid var(--s3-line);
  border-radius: 14px; background: var(--s3-surface); padding: 14px 12px; }
.s3-panel h4 { margin: 0 4px; font-size: 14px; font-weight: 700; }
.s3-panel h5 { margin: 12px 4px 2px; font-size: 12px; font-weight: 600; color: var(--s3-muted); }
.s3-panel p { margin: 0 4px 8px; color: var(--s3-muted); }
.s3-row { display: flex; align-items: center; gap: 8px; border: 0; border-radius: 8px; background: none; padding: 7px 8px;
  font: inherit; color: var(--s3-ink); text-align: left; }
button.s3-row { cursor: pointer; }
button.s3-row:hover { background: var(--s3-subtle); }
.s3-row span { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.s3-row code { font: inherit; font-size: 11px; color: var(--s3-muted); }
`;
        document.head.appendChild(style);
    }

    function readShelves(locations) {
        const units = new Map();
        const others = [];
        const found = [];
        for (const loc of locations) {
            const m = SHELF.exec(loc.name.trim());
            const level = m ? parseInt(m[2], 10) : 0;
            const first = m ? parseInt(m[3], 10) : 0;
            const last = m && m[4] ? parseInt(m[4], 10) : first;
            if (!level || !first || last < first) others.push(loc);
            else found.push({ key: m[1].toUpperCase(), level, first, last, loc });
        }
        /* wide places first: a place they lie over is listed apart (its stock is still to be moved into them) */
        found.sort((a, b) => (b.last - b.first) - (a.last - a.first));
        const covered = [];
        for (const f of found) {
            if (!units.has(f.key)) units.set(f.key, { key: f.key, levels: 0, places: 0, cells: new Map(), taken: new Set() });
            const u = units.get(f.key);
            const spots = [];
            for (let p = f.first; p <= f.last; p++) spots.push(`${f.level}-${p}`);
            if (spots.some(s => u.taken.has(s))) {
                covered.push(f.loc);
                continue;
            }
            spots.forEach(s => u.taken.add(s));
            u.levels = Math.max(u.levels, f.level);
            u.places = Math.max(u.places, f.last);
            u.cells.set(`${f.level}-${f.first}`, { loc: f.loc, span: f.last - f.first + 1 });
        }
        const list = [...units.values()].sort((a, b) => a.key.length - b.key.length || a.key.localeCompare(b.key));
        return { units: list, others, covered };
    }

    function mount(root, data, givenWords, options) {
        addStyles();
        const words = Object.assign({}, WORDS, givenWords || {});
        const locations = data.locations || [];
        const products = data.products || [];
        const { units, others, covered } = readShelves(locations);
        const bins = new Map();                                 // location name → {bin, unit}
        const heights = Object.assign({}, data.heights || {});   // "A-2" → "tall" (normal when missing)
        const save = data.can_size && options && options.saveHeight;

        root.textContent = '';
        const box = el('div', 's3');
        box.appendChild(el('p', 's3-small', words.small));

        const findBox = el('div', 's3-find');
        findBox.innerHTML = '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg>';
        const find = el('input');
        find.type = 'search';
        find.placeholder = words.find;
        find.setAttribute('aria-label', words.find);
        find.autocomplete = 'off';
        const listId = 's3-list-' + Math.random().toString(36).slice(2, 8);
        const datalist = el('datalist');
        datalist.id = listId;
        for (const [sku, name] of products) {
            const o = el('option');
            o.value = sku;
            o.label = name;
            datalist.appendChild(o);
        }
        find.setAttribute('list', listId);
        const clear = el('button', 's3-x', '×');
        clear.type = 'button';
        clear.setAttribute('aria-label', words.clear);
        clear.hidden = true;
        findBox.append(find, clear, datalist);

        const body = el('div', 's3-body');
        const stage = el('div', 's3-stage');
        const world = el('div', 's3-world');
        const tools = el('div', 's3-tools');
        const out = el('button', '', '−');
        const into = el('button', '', '+');
        const reset = el('button', '', words.reset);
        for (const [b, label] of [[out, words.zoomOut], [into, words.zoomIn]]) {
            b.setAttribute('aria-label', label);
            b.title = label;
        }
        for (const b of [out, into, reset]) b.type = 'button';
        tools.append(out, into, reset, el('span', '', words.help));
        stage.append(world, tools);
        const panel = el('aside', 's3-panel');
        body.append(stage, panel);
        box.append(findBox, body);
        root.appendChild(box);

        /* the units: side by side, the first and the last turned in when there are three or more */
        units.forEach((u, i) => {
            const unit = el('div', 's3-unit');
            if (units.length >= 3 && i === 0) unit.classList.add('s3-wing-l');
            if (units.length >= 3 && i === units.length - 1) unit.classList.add('s3-wing-r');
            const head = el('div', 's3-head');
            head.append(el('b', '', u.key), el('span', '', fill(words.unit, { u: u.key })));
            unit.appendChild(head);
            for (let level = u.levels; level >= 1; level--) {
                const row = el('div', 's3-level');
                const places = el('div', 's3-places');
                places.style.gridTemplateColumns = `repeat(${u.places}, auto)`;
                for (let place = 1; place <= u.places; place++) {
                    const cell = u.cells.get(`${level}-${place}`);
                    if (!cell) {
                        if (!u.taken.has(`${level}-${place}`)) places.appendChild(el('div', 's3-gap'));
                        continue;
                    }
                    const { loc, span } = cell;
                    const bin = el('button', 's3-bin');
                    bin.type = 'button';
                    if (span > 1) {                                 // a long product: one box over several places
                        bin.classList.add('s3-wide');
                        bin.style.gridColumn = `span ${span}`;
                        bin.style.width = `${58 * span + GAP * (span - 1)}px`;
                    }
                    const n = loc.items.length;
                    bin.title = n ? `${loc.name} · ${nice(sum(loc.items))}` : `${loc.name} · ${words.empty}`;
                    bin.setAttribute('aria-label', bin.title);
                    bin.append(el('small', '', span > 1 ? `${two(place)}–${two(place + span - 1)}` : two(place)), el('b', '', n ? String(n) : '–'));
                    bin.addEventListener('click', () => pick(loc.name));
                    places.appendChild(bin);
                    bins.set(loc.name, { bin, unit });
                }
                const key = `${u.key}-${level}`;
                row.style.setProperty('--s3-h', BIN * (HEIGHTS[heights[key]] || 1) + 'px');
                const lvl = el(save ? 'button' : 'span', 's3-lvl', two(level));
                if (save) {
                    lvl.type = 'button';
                    lvl.title = words.heightTip;
                    lvl.setAttribute('aria-label', fill(words.height, { u: u.key, l: two(level) }));
                    lvl.setAttribute('aria-expanded', 'false');
                    lvl.addEventListener('click', () => sizeMenu(lvl, row, u.key, level));
                }
                row.append(lvl, places);
                unit.append(row, el('div', 's3-board'));
            }
            world.appendChild(unit);
        });

        /* the camera: drag to turn, scroll to zoom */
        const cam = { yaw: 0, pitch: 8, zoom: 1 };
        function fit() {                                    // the drawn size (the walls come forward): measured, twice
            const r = stage.getBoundingClientRect();
            if (!r.width || !world.offsetWidth) return;
            world.style.transition = 'none';
            for (let i = 0; i < 2; i++) {
                aim();
                let left = Infinity, right = -Infinity, top = Infinity, bottom = -Infinity;
                for (const u of world.children) {
                    const b = u.getBoundingClientRect();
                    left = Math.min(left, b.left);
                    right = Math.max(right, b.right);
                    top = Math.min(top, b.top);
                    bottom = Math.max(bottom, b.bottom);
                }
                cam.zoom = Math.max(0.2, Math.min(1.4, cam.zoom * Math.min((r.width - 40) / (right - left),
                                                                             (r.height - 90) / (bottom - top))));
            }
            aim();
            void world.offsetWidth;
            world.style.transition = '';
        }
        function aim() {
            world.style.transform = `translate(-50%, -50%) scale(${cam.zoom}) rotateX(${-cam.pitch}deg) rotateY(${cam.yaw}deg)`;
        }
        fit();
        aim();

        let drag = null;
        stage.addEventListener('pointerdown', e => {
            if (e.button !== 0 || e.target.closest('button, .s3-menu')) return;
            drag = { x: e.clientX, y: e.clientY, yaw: cam.yaw, pitch: cam.pitch };
            stage.setPointerCapture(e.pointerId);
            stage.classList.add('s3-drag');
        });
        stage.addEventListener('pointermove', e => {
            if (!drag) return;
            cam.yaw = Math.max(-70, Math.min(70, drag.yaw + (e.clientX - drag.x) * 0.3));
            cam.pitch = Math.max(-10, Math.min(55, drag.pitch - (e.clientY - drag.y) * 0.25));
            aim();
        });
        const stop = () => {
            drag = null;
            stage.classList.remove('s3-drag');
        };
        stage.addEventListener('pointerup', stop);
        stage.addEventListener('pointercancel', stop);
        stage.addEventListener('wheel', e => {
            e.preventDefault();
            closeMenu();
            cam.zoom = Math.max(0.2, Math.min(3, cam.zoom * Math.exp(-e.deltaY * 0.0012)));
            aim();
        }, { passive: false });
        into.addEventListener('click', () => { cam.zoom = Math.min(3, cam.zoom * 1.2); aim(); });
        out.addEventListener('click', () => { cam.zoom = Math.max(0.2, cam.zoom / 1.2); aim(); });
        reset.addEventListener('click', () => { cam.yaw = 0; cam.pitch = 8; fit(); aim(); });
        const resize = new ResizeObserver(() => { fit(); aim(); });
        resize.observe(stage);

        /* a level's height: Low / Normal / Tall / Very tall (saved right away; put back if it can't be) */
        let menu = null;
        function closeMenu() {
            if (!menu) return;
            menu.opener.setAttribute('aria-expanded', 'false');
            menu.remove();
            menu = null;
        }
        function sizeMenu(opener, row, unit, level) {
            const again = menu && menu.opener === opener;
            closeMenu();
            if (again) return;
            const key = `${unit}-${level}`;
            const now = heights[key] || 'normal';
            menu = el('div', 's3-menu');
            menu.opener = opener;
            menu.setAttribute('role', 'menu');
            menu.appendChild(el('h6', '', fill(words.height, { u: unit, l: two(level) })));
            for (const size of Object.keys(HEIGHTS)) {
                const b = el('button', size === now ? 's3-on' : '');
                b.type = 'button';
                b.setAttribute('role', 'menuitemradio');
                b.setAttribute('aria-checked', String(size === now));
                const bar = el('i');
                bar.style.setProperty('--h', Math.round(26 * HEIGHTS[size] / HEIGHTS.very_tall) + 'px');
                b.append(bar, el('span', '', words[size]));
                b.addEventListener('click', () => {
                    closeMenu();
                    if (size === now) return;
                    const draw = s => {
                        if (s === 'normal') delete heights[key];
                        else heights[key] = s;
                        row.style.setProperty('--s3-h', BIN * HEIGHTS[s] + 'px');
                    };
                    draw(size);
                    setTimeout(() => { fit(); aim(); }, 280);
                    Promise.resolve(save(unit, level, size)).catch(() => false).then(ok => {
                        if (ok) return;
                        draw(now);
                        panel.prepend(el('p', '', words.heightFailed));
                    });
                });
                menu.appendChild(b);
            }
            stage.appendChild(menu);
            opener.setAttribute('aria-expanded', 'true');
            const s = stage.getBoundingClientRect();
            const r = opener.getBoundingClientRect();
            menu.style.left = Math.min(s.width - menu.offsetWidth - 8, Math.max(8, r.right - s.left + 6)) + 'px';
            menu.style.top = Math.min(s.height - menu.offsetHeight - 8, Math.max(8, r.top - s.top - 10)) + 'px';
            menu.querySelector('.s3-on').focus();
        }
        const awayFromMenu = e => { if (menu && !menu.contains(e.target) && e.target !== menu.opener) closeMenu(); };
        const escape = e => { if (e.key === 'Escape' && menu) { e.stopPropagation(); closeMenu(); } };
        document.addEventListener('pointerdown', awayFromMenu, true);
        document.addEventListener('keydown', escape, true);

        /* the panel */
        let picked = null;
        function row(label, value, onClick) {
            const r = el(onClick ? 'button' : 'div', 's3-row');
            if (onClick) {
                r.type = 'button';
                r.addEventListener('click', onClick);
            }
            r.append(el('span', '', label), typeof value === 'string' ? el('code', '', value) : el('b', '', nice(value)));
            return r;
        }
        function pick(name) {
            if (picked) picked.classList.remove('s3-picked');
            picked = bins.get(name).bin;
            picked.classList.add('s3-picked');
            if (find.value.trim()) return;
            const loc = locations.find(l => l.name === name);
            panel.textContent = '';
            panel.appendChild(el('h4', '', name));
            if (!loc.items.length) panel.appendChild(el('p', '', words.empty));
            for (const [sku, pname, qty] of loc.items) panel.appendChild(row(`${pname} · ${sku}`, qty));
        }
        function overview() {
            panel.textContent = '';
            if (units.length) {
                const places = units.reduce((n, u) => n + u.cells.size, 0);
                const full = [...bins.keys()].filter(n => locations.find(l => l.name === n).items.length).length;
                panel.appendChild(el('h4', '', fill(words.summary, { units: units.length, places, full })));
                panel.appendChild(el('p', '', words.pick));
            } else {
                panel.appendChild(el('p', '', words.noShelves));
            }
            if (covered.length) {
                panel.appendChild(el('h5', '', words.covered));
                for (const o of covered) panel.appendChild(row(o.name, sum(o.items)));
            }
            if (others.length) {
                panel.appendChild(el('h5', '', words.others));
                for (const o of others) panel.appendChild(row(o.name, sum(o.items)));
            }
        }

        /* the lookup */
        function light(sku) {
            const product = products.find(p => p[0] === sku);
            const spots = [];
            const elsewhere = [];
            for (const loc of locations) {
                const qty = sum(loc.items.filter(i => i[0] === sku));
                if (!qty) continue;
                const b = bins.get(loc.name);
                if (b) {
                    b.bin.classList.add('s3-hot');
                    b.bin.appendChild(el('i', 's3-qty', '×' + nice(qty)));
                    spots.push([loc.name, qty]);
                } else {
                    elsewhere.push([loc.name, qty]);
                }
            }
            panel.appendChild(el('h4', '', product[1]));
            panel.appendChild(el('p', '', spots.length === 1 ? words.foundOne
                                          : spots.length ? fill(words.found, { n: spots.length }) : words.notFound));
            for (const [name, qty] of spots) {
                panel.appendChild(row(name, qty, () => {                // turn to face that unit
                    const u = bins.get(name).unit;
                    cam.yaw = u.classList.contains('s3-wing-l') ? -WING : u.classList.contains('s3-wing-r') ? WING : 0;
                    aim();
                }));
            }
            if (elsewhere.length) {
                panel.appendChild(el('h5', '', words.alsoIn));
                for (const [name, qty] of elsewhere) panel.appendChild(row(name, qty));
            }
        }
        function search() {
            const text = find.value.trim().toLowerCase();
            clear.hidden = !text;
            for (const { bin } of bins.values()) {
                bin.classList.remove('s3-hot');
                bin.querySelector('.s3-qty')?.remove();
            }
            stage.classList.toggle('s3-dim', !!text);
            if (!text) {
                overview();
                return;
            }
            panel.textContent = '';
            const exact = products.filter(([sku]) => sku.toLowerCase() === text);
            const like = exact.length ? exact : products.filter(([sku, name]) =>
                sku.toLowerCase().includes(text) || name.toLowerCase().includes(text));
            if (like.length === 1) {
                light(like[0][0]);
            } else if (!like.length || text.length < 2) {
                panel.appendChild(el('p', '', words.noMatch));
            } else {
                panel.appendChild(el('p', '', fill(words.several, { n: like.length })));
                for (const [sku, name] of like.slice(0, 30)) {
                    panel.appendChild(row(name, sku, () => {
                        find.value = sku;
                        search();
                    }));
                }
            }
        }
        find.addEventListener('input', search);
        clear.addEventListener('click', () => {
            find.value = '';
            search();
            find.focus();
        });
        overview();
        setTimeout(() => find.focus(), 50);

        return {
            destroy() {
                resize.disconnect();
                document.removeEventListener('pointerdown', awayFromMenu, true);
                document.removeEventListener('keydown', escape, true);
                root.textContent = '';
            },
        };
    }

    window.Shelves3D = { mount, pattern: SHELF };
})();
