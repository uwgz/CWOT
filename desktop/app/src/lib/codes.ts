// Product codes: SKU as Code 128 and the purchase number as a QR with the logo (as js/codes.js); the QR encoder
// (public/vendor/qrcode.js) loads when first needed.

const C128 = ("212222 222122 222221 121223 121322 131222 122213 122312 132212 221213 221312 231212 112232 122132 122231 " +
  "113222 123122 123221 223211 221132 221231 213212 223112 312131 311222 321122 321221 312212 322112 322211 212123 " +
  "212321 232121 111323 131123 131321 112313 132113 132311 211313 231113 231311 112133 112331 132131 113123 113321 " +
  "133121 313121 211331 231131 213113 213311 213131 311123 311321 331121 312113 312311 332111 314111 221411 431111 " +
  "111224 111422 121124 121421 141122 141221 112214 112412 122114 122411 142112 142211 241211 221114 413111 241112 " +
  "134111 111242 121142 121241 114212 124112 124211 411212 421112 421211 212141 214121 412121 111143 111341 131141 " +
  "114113 114311 411113 411311 113141 114131 311141 411131 211412 211214 211232 2331112").split(" ");

export function esc(s: string): string {
  return String(s).replace(/[&<>"']/g, (ch) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[ch] as string);
}

export function barcodeSvg(text: string): string {
  const vals = [104];
  let sum = 104;
  for (let i = 0; i < text.length; i++) {
    let v = text.charCodeAt(i) - 32;
    if (v < 0 || v > 94) v = 31;
    vals.push(v);
    sum += v * (i + 1);
  }
  vals.push(sum % 103, 106);
  const widths = vals.map((v) => C128[v]).join("");
  let x = 10;
  let d = "";
  for (let j = 0; j < widths.length; j++) {
    const w = +widths[j];
    if (j % 2 === 0) d += `M${x} 0h${w}v40h-${w}z`;
    x += w;
  }
  const width = x + 10;
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${width} 40" preserveAspectRatio="none" role="img" aria-label="Barcode ${esc(text)}"><rect width="${width}" height="40" fill="#fff"/><path d="${d}" fill="#000" shape-rendering="crispEdges"/></svg>`;
}

interface QRLib {
  QRCode: new (type: number, level: number) => { addData(s: string): void; make(): void; getModuleCount(): number; isDark(r: number, c: number): boolean };
  ErrorCorrectLevel: { H: number };
}

let loading: Promise<QRLib | null> | null = null;

/** The QR encoder (a script of the app itself, so the window's rules allow it). */
export function loadQR(): Promise<QRLib | null> {
  const w = window as unknown as { QRCodeLib?: QRLib };
  if (w.QRCodeLib) return Promise.resolve(w.QRCodeLib);
  if (!loading) {
    loading = new Promise((resolve) => {
      const s = document.createElement("script");
      s.src = `${import.meta.env.BASE_URL ?? "/"}vendor/qrcode.js`;
      s.onload = () => resolve(w.QRCodeLib ?? null);
      s.onerror = () => {
        loading = null;
        resolve(null);
      };
      document.head.appendChild(s);
    });
  }
  return loading;
}

export function qrSvg(lib: QRLib, text: string, logo: string | null): string {
  let qr: ReturnType<typeof make> = null;
  function make(type: number) {
    try {
      const q = new lib.QRCode(type, lib.ErrorCorrectLevel.H);
      q.addData(text);
      q.make();
      return q;
    } catch {
      return null;
    }
  }
  for (let type = 3; type <= 20 && !qr; type++) qr = make(type);
  if (!qr) return "";
  const n = qr.getModuleCount();
  const q = 2;
  const size = n + q * 2;
  let d = "";
  for (let r = 0; r < n; r++) for (let c = 0; c < n; c++) if (qr.isDark(r, c)) d += `M${c + q} ${r + q}h1v1h-1z`;
  const box = Math.round(n * 0.26);
  const at = (size - box) / 2;
  const pad = 0.6;
  const mid = logo
    ? `<rect x="${at}" y="${at}" width="${box}" height="${box}" rx="${box * 0.2}" fill="#fff"/><image href="${esc(logo)}" x="${at + pad}" y="${at + pad}" width="${box - pad * 2}" height="${box - pad * 2}" preserveAspectRatio="xMidYMid meet"/>`
    : "";
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${size} ${size}" role="img" aria-label="QR code ${esc(text)}"><rect width="${size}" height="${size}" fill="#fff"/><path d="${d}" fill="#000" shape-rendering="crispEdges"/>${mid}</svg>`;
}

/** Print some HTML on a page of its own (a hidden frame: no new window). Waits for pictures first. */
export function printHtml(title: string, body: string, css: string): void {
  document.getElementById("cwPrintFrame")?.remove();
  const frame = document.createElement("iframe");
  frame.id = "cwPrintFrame";
  frame.setAttribute("aria-hidden", "true");
  frame.style.cssText = "position:fixed;right:0;bottom:0;width:0;height:0;border:0;visibility:hidden";
  document.body.appendChild(frame);
  const doc = frame.contentDocument;
  if (!doc) return;
  doc.open();
  doc.write(`<!doctype html><html><head><meta charset="utf-8"><title>${esc(title)}</title><style>${css}</style></head><body>${body}</body></html>`);
  doc.close();
  const go = () => {
    frame.contentWindow?.focus();
    frame.contentWindow?.print();
  };
  const img = doc.querySelector("image");
  if (!img) {
    window.setTimeout(go, 50);
    return;
  }
  const probe = new Image();
  probe.onload = probe.onerror = () => window.setTimeout(go, 50);
  probe.src = img.getAttribute("href") ?? "";
}
