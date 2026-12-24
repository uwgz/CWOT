// An old-style copy of a built stylesheet, for phones whose browser is too old for the modern one (Chrome before
// 112, Samsung Internet before 18 …). Such browsers skip the whole modern file and show a bare page. The page loads
// this copy only there (see app/templates/_legacy_css.html); everyone else keeps the modern file.
//
// What changes: style layers (@layer) are unwrapped in their declared order (what has no layer last); nested rules (&) are flattened; :where() and :is() are
// spelled out; oklch() colours become rgb(); screen-size rules like (width >= 40rem) become (min-width: 40rem). What old browsers simply skip (@property, color-mix inside @supports)
// stays as it is.

function splitTop(text, sep) {
    // split at `sep` outside brackets and quotes
    const parts = [];
    let depth = 0, quote = '', start = 0;
    for (let i = 0; i < text.length; i++) {
        const c = text[i];
        if (quote) {
            if (c === '\\') i++;
            else if (c === quote) quote = '';
        } else if (c === '"' || c === "'") quote = c;
        else if (c === '(' || c === '[') depth++;
        else if (c === ')' || c === ']') depth--;
        else if (c === sep && depth === 0) {
            parts.push(text.slice(start, i));
            start = i + 1;
        }
    }
    parts.push(text.slice(start));
    return parts.map(p => p.trim()).filter(Boolean);
}

function parse(css) {
    // minified CSS → [{decl}|{stmt}|{rule: prelude, children}]
    let i = 0;
    function block() {
        const nodes = [];
        let depth = 0, quote = '', start = i;
        while (i < css.length) {
            const c = css[i];
            if (quote) {
                if (c === '\\') i++;
                else if (c === quote) quote = '';
                i++;
                continue;
            }
            if (c === '"' || c === "'") quote = c;
            else if (c === '(') depth++;
            else if (c === ')') depth--;
            else if (depth === 0 && (c === ';' || c === '{' || c === '}')) {
                const text = css.slice(start, i).trim();
                if (c === '{') {
                    i++;
                    nodes.push({ prelude: text, children: block() });
                    start = i;
                    continue;
                }
                if (text) nodes.push(text.startsWith('@') ? { stmt: text } : { decl: text });
                i++;
                if (c === '}') return nodes;
                start = i;
                continue;
            }
            i++;
        }
        const rest = css.slice(start).trim();
        if (rest) nodes.push({ decl: rest });
        return nodes;
    }
    return block();
}

function raw(nodes) {
    return nodes.map(n => n.decl !== undefined ? n.decl + ';' : n.stmt !== undefined ? n.stmt + ';'
        : `${n.prelude}{${raw(n.children)}}`).join('');
}

function nest(parent, child) {
    if (!parent) return child;
    const out = [];
    for (const p of splitTop(parent, ',')) {
        for (const c of splitTop(child, ',')) out.push(c.includes('&') ? c.replace(/&/g, p) : `${p} ${c}`);
    }
    return out.join(',');
}

function spellOut(selector) {
    // a:where(b,c) → a b-ish lists: "a:where(b,c)" → "ab,ac"; one part needs no list
    const out = [];
    for (const sel of splitTop(selector, ',')) {
        const m = /:(where|is)\(/.exec(sel);
        if (!m) {
            out.push(sel);
            continue;
        }
        const open = m.index + m[0].length;
        let depth = 1, j = open;
        while (j < sel.length && depth) {
            if (sel[j] === '(') depth++;
            else if (sel[j] === ')') depth--;
            j++;
        }
        const inner = splitTop(sel.slice(open, j - 1), ',');
        const before = sel.slice(0, m.index), after = sel.slice(j);
        if (/:not\($/.test(before) && inner.length > 1) {
            out.push(before + inner.join(',') + after);   // :not(:is(a,b)): left as a list
            continue;
        }
        for (const part of inner) out.push(...splitTop(spellOut(before + part + after), ','));
    }
    return [...new Set(out)].join(',');
}

function flatten(nodes, parent) {
    let out = '';
    const decls = nodes.filter(n => n.decl !== undefined).map(n => n.decl);
    if (decls.length) out += parent ? `${spellOut(parent)}{${decls.join(';')}}` : decls.join(';');
    for (const n of nodes) {
        if (n.stmt !== undefined) {
            if (!/^@layer\b/.test(n.stmt)) out += n.stmt + ';';
        } else if (n.prelude !== undefined) {
            const at = /^@([\w-]+)/.exec(n.prelude);
            if (!at) out += flatten(n.children, nest(parent, n.prelude));
            else if (at[1] === 'layer') out += flatten(n.children, parent);
            else if (['media', 'supports', 'container', 'document'].includes(at[1])) {
                const inner = flatten(n.children, parent);
                if (inner) out += `${n.prelude}{${inner}}`;
            } else out += `${n.prelude}{${raw(n.children)}}`;   // @keyframes, @font-face, @property …
        }
    }
    return out;
}

function oklchToRgb(match, l, c, h, alpha) {
    const L = l.endsWith('%') ? parseFloat(l) / 100 : parseFloat(l);
    const C = c.endsWith('%') ? parseFloat(c) / 100 * 0.4 : parseFloat(c);
    const H = (parseFloat(h) || 0) * Math.PI / 180;
    if ([L, C].some(Number.isNaN)) return match;
    const a = C * Math.cos(H), b = C * Math.sin(H);
    const l3 = (L + 0.3963377774 * a + 0.2158037573 * b) ** 3;
    const m3 = (L - 0.1055613458 * a - 0.0638541728 * b) ** 3;
    const s3 = (L - 0.0894841775 * a - 1.2914855480 * b) ** 3;
    const lin = [
        4.0767416621 * l3 - 3.3077115913 * m3 + 0.2309699292 * s3,
        -1.2684380046 * l3 + 2.6097574011 * m3 - 0.3413193965 * s3,
        -0.0041960863 * l3 - 0.7034186147 * m3 + 1.7076147010 * s3,
    ];
    const [r, g, bl] = lin.map(x => {
        const v = x <= 0.0031308 ? 12.92 * x : 1.055 * Math.max(x, 0) ** (1 / 2.4) - 0.055;
        return Math.round(Math.min(1, Math.max(0, v)) * 255);
    });
    if (alpha === undefined) return `rgb(${r},${g},${bl})`;
    const A = alpha.endsWith('%') ? parseFloat(alpha) / 100 : parseFloat(alpha);
    return `rgba(${r},${g},${bl},${A})`;
}

export function legacyCss(css) {
    const header = css.startsWith('/*') ? css.slice(0, css.indexOf('*/') + 2) + '\n' : '';
    const body = header ? css.slice(header.length) : css;
    // layers: in the order declared by @layer a, b, c; (not where they sit in the file), then what has no layer
    // (it wins over every layer)
    const nodes = parse(body);
    const order = [];
    for (const n of nodes) {
        if (n.stmt && /^@layer\b/.test(n.stmt)) splitTop(n.stmt.slice(6), ',').forEach(x => order.includes(x) || order.push(x));
        else if (n.prelude && /^@layer\s+[\w-]+$/.test(n.prelude)) {
            const name = n.prelude.slice(6).trim();
            if (!order.includes(name)) order.push(name);
        }
    }
    const inLayer = name => nodes.filter(n => n.prelude && n.prelude.replace(/^@layer\s+/, '') === name && /^@layer\b/.test(n.prelude));
    let out = order.map(name => inLayer(name).map(n => flatten(n.children, '')).join('')).join('')
        + flatten(nodes.filter(n => !(n.prelude && /^@layer\b/.test(n.prelude))), '');
    const num = '(-?[\\d.]+%?)';
    out = out.replace(new RegExp(`oklch\\(${num}\\s+${num}\\s+${num}(?:\\s*/\\s*${num})?\\)`, 'g'), oklchToRgb);
    out = out.replace(/\(width\s*>=\s*([\d.]+)(rem|px|em)\)/g, '(min-width:$1$2)')
        .replace(/\(width\s*<\s*([\d.]+)(rem|px|em)\)/g, (m, n, u) => `(max-width:${(parseFloat(n) - (u === 'px' ? 0.02 : 0.001)).toFixed(3).replace(/\.?0+$/, '')}${u})`);
    return header.replace('Generated from', 'Old-browser copy, generated from') + out;
}
