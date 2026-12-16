/* Dashboard charts (plain SVG, no library): line chart with hover guide, and a donut. Tooltips use app.js. */
(function () {
  'use strict';
  const el = document.getElementById('dashData'); if (!el) return;
  const data = JSON.parse(el.textContent);
  const cur = data.currency;
  const esc = s => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
  const fmt = n => window.cwMoney ? cwMoney(n) : Math.round(n || 0).toLocaleString('en-US');   // amounts (cents when the currency has them)
  const short = n => Math.abs(n) >= 999500 ? +(n / 1e6).toFixed(1) + 'M' : Math.abs(n) >= 1e3 ? Math.round(n / 1e3) + 'K' : String(+(+n).toFixed(2));
  // Tooltip rows (Tailwind classes; the tooltip itself is styled in layout.html)
  const row = (c, l, v) => `<div class='flex items-center justify-between gap-2.5'><span class='flex items-center gap-1.5 opacity-85'>${c ? `<i class='inline-block size-2 rounded-xs' style='background:${c}'></i>` : ''}${l}</span><b>${v}</b></div>`;
  const head = t => `<div class='mb-[3px] font-semibold'>${t}</div>`;
  const tip = html => `data-tip-html="${esc(html)}"`;
  // Three colours far apart, whatever the business colour is: green in, red out, blue sales
  const BRAND = '#2563eb';
  const SERIES = [
    ['income', 'Money in', '#10b981', 2.5],
    ['out', 'Money out', '#ef4444', 2.5],
    ['sales', 'Orders', BRAND, 3],
  ].filter(s => data.chart[s[0]]);

  /* ---------- Line chart ---------- */
  const box = document.getElementById('lineChart');
  function niceMax(v) {  // top of the axis: 4 equal, round steps (0, 1M, 2M, 3M, 4M)
    if (v <= 0) return 4000;
    const raw = v / 4, p = Math.pow(10, Math.floor(Math.log10(raw))), n = raw / p;
    return 4 * (n <= 1 ? 1 : n <= 2 ? 2 : n <= 2.5 ? 2.5 : n <= 5 ? 5 : 10) * p;
  }
  // monotone cubic curve: smooth, never overshoots, through every point
  function smoothPath(pts) {
    const n = pts.length;
    if (n < 3) return 'M' + pts.map(p => p.join(',')).join('L');
    const dx = [], m = [], t = [];
    for (let i = 0; i < n - 1; i++) { dx[i] = pts[i + 1][0] - pts[i][0]; m[i] = (pts[i + 1][1] - pts[i][1]) / dx[i]; }
    t[0] = m[0]; t[n - 1] = m[n - 2];
    for (let i = 1; i < n - 1; i++) t[i] = m[i - 1] * m[i] <= 0 ? 0 : (3 * (dx[i - 1] + dx[i])) / ((2 * dx[i] + dx[i - 1]) / m[i - 1] + (dx[i] + 2 * dx[i - 1]) / m[i]);
    let d = `M${pts[0][0]},${pts[0][1]}`;
    for (let i = 0; i < n - 1; i++) {
      const h = dx[i] / 3;
      d += `C${pts[i][0] + h},${pts[i][1] + h * t[i]} ${pts[i + 1][0] - h},${pts[i + 1][1] - h * t[i + 1]} ${pts[i + 1][0]},${pts[i + 1][1]}`;
    }
    return d;
  }
  // view: the zoomed part ({from, to}); the axis fits what is shown
  let view = null, geo = null;
  function lineChart() {
    const c = data.chart, all = c.labels.length;
    const from = view ? view.from : 0, to = view ? view.to : all - 1;
    const labels = c.labels.slice(from, to + 1), n = labels.length;
    const series = SERIES.map(([k, name, color, w]) => ({ name, color, w, v: c[k].slice(from, to + 1) }));
    const W = Math.max(480, Math.round(box.clientWidth) || 760), H = 270, pl = 48, pr = 26, pt = 14, pb = 30;  // 1:1 with the card, so text never stretches
    // the value axis: 0 → a round top, or (after selecting a box) exactly the amounts selected
    let lo = 0, max = niceMax(Math.max(1, ...series.flatMap(s => s.v)));
    if (view && view.lo !== undefined) [lo, max] = [Math.max(0, view.lo), Math.max(view.lo + 1, view.hi)];   // exactly the box
    const step = n > 1 ? (W - pl - pr) / (n - 1) : W - pl - pr;
    const x = i => n > 1 ? pl + i * step : (pl + W - pr) / 2, y = v => pt + (1 - (v - lo) / (max - lo)) * (H - pt - pb);
    geo = { W, pl, pr, pt, pb, H, step, n, from, lo, max };
    let g = '';
    for (let t = 0; t <= 4; t++) {
      const v = lo + (max - lo) * t / 4;
      g += `<line x1="${pl}" x2="${W - pr}" y1="${y(v)}" y2="${y(v)}" class="stroke-line" ${t ? 'stroke-dasharray="3 4"' : ''}/>`;
      g += `<text x="${pl - 8}" y="${y(v) + 4}" font-size="11" text-anchor="end" class="fill-faint">${short(v)}</text>`;
    }
    const every = Math.max(1, Math.ceil(n / Math.max(2, Math.floor((W - pl - pr) / 64))));   // skip labels that would overlap
    labels.forEach((l, i) => { if (i % every === 0) g += `<text x="${x(i)}" y="${H - 8}" font-size="11" text-anchor="middle" class="fill-faint">${esc(l)}</text>`; });
    // A squeezed quiet stretch ("Dec 2–8": nothing at all on those days) gets a light grey band
    const span = (c.span || []).slice(from, to + 1);
    span.forEach((k, i) => {
      if (k < 2) return;
      const half = n > 1 ? step / 2 : (W - pl - pr) / 2, left = Math.max(pl, x(i) - half), right = Math.min(W - pr, x(i) + half);
      g += `<rect x="${left}" y="${pt}" width="${right - left}" height="${H - pt - pb}" rx="4" fill="#94a3b8" fill-opacity=".18"/>`;
    });
    const sales = series.find(s => s.name === 'Orders');
    const pathOf = s => smoothPath(s.v.map((v, i) => [x(i), y(v)]));
    // lines outside a selected box are cut at the plot's edges
    g += `<clipPath id="gClip"><rect x="${pl - 6}" y="${pt - 6}" width="${W - pl - pr + 12}" height="${H - pt - pb + 12}"/></clipPath><g clip-path="url(#gClip)">`;
    if (sales) g += `<path d="${pathOf(sales)}L${x(labels.length - 1)},${y(lo)}L${x(0)},${y(lo)}Z" fill="url(#gArea)"/>`;
    series.forEach(s => {
      g += `<path d="${pathOf(s)}" fill="none" stroke="${s.color}" stroke-width="${s.w}" stroke-linejoin="round" stroke-linecap="round"/>`;
    });
    // A small dot on every month's value; the hovered month gets a bigger ring (gDot below)
    series.forEach(s => {
      g += s.v.map((v, i) => `<circle cx="${x(i)}" cy="${y(v)}" r="3.5" fill="${s.color}" class="stroke-surface" stroke-width="1.5"/>`).join('');
    });
    g += '</g>';
    g += `<line id="gLine" y1="${pt}" y2="${H - pb}" class="stroke-muted" style="opacity:0" stroke-dasharray="3 3"/>`;
    series.forEach((s, k) => { g += `<circle class="gDot fill-surface" data-k="${k}" r="5.5" stroke="${s.color}" style="opacity:0" stroke-width="2.5"/>`; });
    labels.forEach((l, i) => {
      const inc = c.income && c.income[from + i], out = c.out && c.out[from + i];
      const empty = series.every(s => !s.v[i]) && !(c.profit && c.profit[from + i]) && !c.orders[from + i];
      let t = head(esc(l));
      const k = (c.span || [])[from + i] || 1;
      if (k > 1) t += `<div class='opacity-85'>${esc((data.quiet || '{n} quiet days in a row').replace('{n}', k))}</div>`
                   + `<div class='opacity-70'>${esc(data.nothing || 'No orders and no money in or out.')}</div>`;
      else if (empty) t += `<div class='opacity-70'>${esc(data.nothing || 'No orders and no money in or out.')}</div>`;   // not a list of zeros
      else {
        t += series.map(s => row(s.color, s.name, fmt(s.v[i]) + ' ' + cur)).join('');
        if (c.income) t += row('', 'Net cash', fmt(inc - out) + ' ' + cur);
        if (c.profit) t += row('#a855f7', 'Profit', fmt(c.profit[from + i]) + ' ' + cur);
        t += `<div class='mt-[3px] opacity-70'>${c.orders[from + i]} sale${c.orders[from + i] === 1 ? '' : 's'}</div>`;
      }
      g += `<rect class="gHit" x="${x(i) - step / 2}" y="${pt}" width="${step}" height="${H - pt - pb}" fill="transparent" ${tip(t)}
             data-cx="${x(i)}" data-ys="${series.map(s => y(s.v[i])).join(',')}"/>`;
    });
    g += `<rect id="gSel" y="${pt}" height="${H - pt - pb}" width="0" fill="#3b82f6" fill-opacity=".14" stroke="#3b82f6" stroke-opacity=".5" style="display:none"/>`;
    const reset = document.getElementById('chartReset');
    if (reset) reset.hidden = !view;
    box.innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Monthly totals">
      <defs><linearGradient id="gArea" x1="0" x2="0" y1="0" y2="1"><stop offset="0" style="stop-color:${BRAND};stop-opacity:.22"/><stop offset="1" style="stop-color:${BRAND};stop-opacity:0"/></linearGradient></defs>${g}</svg>`;
  }
  if (box) {
    box.addEventListener('pointerover', e => {
      const r = e.target.closest('.gHit'); const line = document.getElementById('gLine');
      if (!r || !line) return;
      const cx = r.dataset.cx, ys = r.dataset.ys.split(',');
      line.setAttribute('x1', cx); line.setAttribute('x2', cx); line.style.opacity = 1;
      box.querySelectorAll('.gDot').forEach(d => { d.setAttribute('cx', cx); d.setAttribute('cy', ys[+d.dataset.k]); d.style.opacity = 1; });
    });
    box.addEventListener('pointerleave', () => {
      const line = document.getElementById('gLine'); if (line) line.style.opacity = 0;
      box.querySelectorAll('.gDot').forEach(d => { d.style.opacity = 0; });
    });
  }

  /* ---------- Select an area to zoom in: drag across the chart (mouse or finger), Reset zoom to go back ---------- */
  if (box) {
    let start = null;
    const svgX = e => { const r = box.querySelector('svg').getBoundingClientRect(); return (e.clientX - r.left) * geo.W / r.width; };
    const svgY = e => { const r = box.querySelector('svg').getBoundingClientRect(); return (e.clientY - r.top) * geo.H / r.height; };
    const valueAt = sy => geo.lo + (1 - (sy - geo.pt) / (geo.H - geo.pt - geo.pb)) * (geo.max - geo.lo);
    const clampY = sy => Math.max(geo.pt, Math.min(geo.H - geo.pb, sy));
    let startY = null, mouse = false;
    const index = sx => Math.max(0, Math.min(geo.n - 1, Math.round((sx - geo.pl) / (geo.step || 1))));
    box.style.touchAction = 'pan-y';                          // a finger moving sideways selects, up/down scrolls
    box.addEventListener('pointerdown', e => {
      if (!geo || geo.n < 2 || e.button) return;              // 2 days: only the amounts are worth zooming into, but that works too
      start = svgX(e); startY = svgY(e); mouse = e.pointerType === 'mouse';   // a finger: days only (so the page still scrolls)
      box.setPointerCapture(e.pointerId);
    });
    box.addEventListener('pointermove', e => {
      if (start === null) return;
      const sel = document.getElementById('gSel'), now = svgX(e);
      const a = Math.max(geo.pl, Math.min(start, now)), b = Math.min(geo.W - geo.pr, Math.max(start, now));
      if (b - a < 6) { sel.style.display = 'none'; return; }
      sel.setAttribute('x', a); sel.setAttribute('width', b - a); sel.style.display = '';
      // the mouse selects a box: days (across) and amounts (up and down); a flat drag keeps every amount
      const y0 = clampY(Math.min(startY, svgY(e))), y1 = clampY(Math.max(startY, svgY(e)));
      const tall = mouse && y1 - y0 >= 12;
      sel.setAttribute('y', tall ? y0 : geo.pt); sel.setAttribute('height', tall ? y1 - y0 : geo.H - geo.pt - geo.pb);
    });
    const finish = e => {
      if (start === null) return;
      const end = svgX(e), startX = start, i0 = index(Math.min(start, end)), i1 = index(Math.max(start, end));
      start = null;
      if (i1 - i0 >= 1 && Math.abs(end - startX) >= 12) {             // a real drag over 2 points or more
        view = { from: geo.from + i0, to: geo.from + i1 };
        const y0 = clampY(Math.min(startY, svgY(e))), y1 = clampY(Math.max(startY, svgY(e)));
        if (mouse && y1 - y0 >= 12) { view.lo = valueAt(y1); view.hi = valueAt(y0); }   // the amounts selected too
        lineChart();
      } else { const sel = document.getElementById('gSel'); if (sel) sel.style.display = 'none'; }
    };
    box.addEventListener('pointerup', finish);
    box.addEventListener('pointercancel', () => { start = null; const sel = document.getElementById('gSel'); if (sel) sel.style.display = 'none'; });
    const reset = document.getElementById('chartReset');
    if (reset) reset.addEventListener('click', () => { view = null; lineChart(); });
  }

  /* ---------- Draw, and redraw when the window is resized ---------- */
  let resizeTimer;
  if (box) {
    lineChart();
    window.addEventListener('resize', () => { clearTimeout(resizeTimer); resizeTimer = setTimeout(lineChart, 150); });
  }

  /* ---------- Donut: money out by category ---------- */
  const donut = document.getElementById('donut');
  if (donut && data.categories.length) {
    const COLORS = ['#ef4444', '#f97316', '#a855f7', '#eab308', '#ec4899', '#0ea5e9', '#64748b', '#14b8a6'];
    const total = data.categories.reduce((a, c) => a + c[1], 0);
    // Whole-number shares that add up to exactly 100% (largest remainder); a small share that isn't 0 shows as "<1%"
    const raw = data.categories.map(c => c[1] * 100 / total), whole = raw.map(Math.floor);
    raw.map((v, i) => [v - whole[i], i]).sort((a, b) => b[0] - a[0])
      .slice(0, 100 - whole.reduce((a, b) => a + b, 0)).forEach(([, i]) => { whole[i] += 1; });
    const shareText = i => (whole[i] === 0 && data.categories[i][1] > 0) ? '<1%' : whole[i] + '%';
    const r = 52, C = 2 * Math.PI * r;
    let off = 0, arcs = '';
    data.categories.forEach(([name, amount], i) => {
      const len = amount / total * C, color = COLORS[i % COLORS.length];
      const t = head(esc(name)) + row(color, 'Amount', fmt(amount) + ' ' + cur) + row('', 'Share', (amount * 100 / total).toFixed(1) + '%');
      arcs += `<circle class="cursor-pointer transition-[stroke-width] hover:stroke-[22]" r="${r}" cx="75" cy="75" fill="none" stroke="${color}" stroke-width="18"
               stroke-dasharray="${Math.max(len - 2, 0.5)} ${C - Math.max(len - 2, 0.5)}" stroke-dashoffset="${-off}" transform="rotate(-90 75 75)" ${tip(t)}/>`;
      off += len;
    });
    arcs += `<text x="75" y="72" text-anchor="middle" font-size="19" font-weight="700" class="fill-ink">${short(total)}</text>
             <text x="75" y="91" text-anchor="middle" font-size="11" class="fill-faint">${esc(cur)}</text>`;
    const legend = data.categories.map(([name, amount], i) =>
      `<div class="flex cursor-default items-center justify-between border-b border-dashed border-line py-[5px] last:border-b-0" ${tip(`<b>${esc(name)}</b>: ${fmt(amount)} ${esc(cur)}`)}>` +
      `<span class="flex items-center gap-2"><i class="size-2.5 rounded-[3px]" style="background:${COLORS[i % COLORS.length]}"></i>${esc(name)}</span><b>${shareText(i)}</b></div>`).join('');
    donut.innerHTML = `<div class="flex flex-wrap items-center gap-[18px]"><svg class="size-[150px] flex-none" viewBox="0 0 150 150" role="img" aria-label="Money out by category">${arcs}</svg><div class="min-w-[150px] flex-1 text-[13px]">${legend}</div></div>`;
  }
})();
