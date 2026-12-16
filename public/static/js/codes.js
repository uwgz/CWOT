/* Product codes: name, SKU as Code 128 and the purchase number as a QR with the logo, drawn in the browser
   (vendor/qrcode.js). */
(function () {
  "use strict";
  var NS = "http://www.w3.org/2000/svg";

  // ---- Code 128 (set B): bar and space widths of each symbol 0–106 (106 = stop) ----
  var C128 = ("212222 222122 222221 121223 121322 131222 122213 122312 132212 221213 221312 231212 112232 122132 122231 " +
    "113222 123122 123221 223211 221132 221231 213212 223112 312131 311222 321122 321221 312212 322112 322211 212123 " +
    "212321 232121 111323 131123 131321 112313 132113 132311 211313 231113 231311 112133 112331 132131 113123 113321 " +
    "133121 313121 211331 231131 213113 213311 213131 311123 311321 331121 312113 312311 332111 314111 221411 431111 " +
    "111224 111422 121124 121421 141122 141221 112214 112412 122114 122411 142112 142211 241211 221114 413111 241112 " +
    "134111 111242 121142 121241 114212 124112 124211 411212 421112 421211 212141 214121 412121 111143 111341 131141 " +
    "114113 114311 411113 411311 113141 114131 311141 411131 211412 211214 211232 2331112").split(" ");

  function code128(text) {
    var vals = [104], sum = 104;                                   // 104 = start B
    for (var i = 0; i < text.length; i++) {
      var v = text.charCodeAt(i) - 32;
      if (v < 0 || v > 94) v = 31;                                 // anything else becomes "?"
      vals.push(v);
      sum += v * (i + 1);
    }
    vals.push(sum % 103, 106);
    var widths = vals.map(function (v) { return C128[v]; }).join("");
    var x = 10, d = "";                                            // 10 modules of white on each side
    for (var j = 0; j < widths.length; j++) {
      var w = +widths[j];
      if (j % 2 === 0) d += "M" + x + " 0h" + w + "v40h-" + w + "z";
      x += w;
    }
    return { d: d, width: x + 10 };
  }

  function barcodeSvg(text) {
    var b = code128(text);
    return '<svg xmlns="' + NS + '" viewBox="0 0 ' + b.width + ' 40" preserveAspectRatio="none" role="img" aria-label="Barcode ' +
      esc(text) + '"><rect width="' + b.width + '" height="40" fill="#fff"/><path d="' + b.d +
      '" fill="#000" shape-rendering="crispEdges"/></svg>';
  }

  // ---- QR with the logo in the middle: error correction H survives the logo ----
  function makeQR(text) {
    for (var type = 3; type <= 20; type++) {                       // 3 and up: room for the logo
      try {
        var qr = new QRCodeLib.QRCode(type, QRCodeLib.ErrorCorrectLevel.H);
        qr.addData(text);
        qr.make();
        return qr;
      } catch (e) { /* too long for this size: try the next one */ }
    }
    return null;
  }

  function qrSvg(text, logo) {
    var qr = window.QRCodeLib && makeQR(text);
    if (!qr) return "";
    var n = qr.getModuleCount(), q = 2, size = n + q * 2, d = "";
    for (var r = 0; r < n; r++)
      for (var c = 0; c < n; c++)
        if (qr.isDark(r, c)) d += "M" + (c + q) + " " + (r + q) + "h1v1h-1z";
    var box = Math.round(n * 0.26), at = (size - box) / 2, pad = 0.6;
    var mid = logo
      ? '<rect x="' + at + '" y="' + at + '" width="' + box + '" height="' + box + '" rx="' + box * 0.2 + '" fill="#fff"/>' +
        '<image href="' + esc(logo) + '" x="' + (at + pad) + '" y="' + (at + pad) + '" width="' + (box - pad * 2) +
        '" height="' + (box - pad * 2) + '" preserveAspectRatio="xMidYMid meet"/>'
      : "";
    return '<svg xmlns="' + NS + '" viewBox="0 0 ' + size + " " + size + '" role="img" aria-label="QR code ' + esc(text) +
      '"><rect width="' + size + '" height="' + size + '" fill="#fff"/><path d="' + d +
      '" fill="#000" shape-rendering="crispEdges"/>' + mid + "</svg>";
  }

  function esc(s) {
    return String(s).replace(/[&<>"']/g, function (ch) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch];
    });
  }

  // ---- the pop-up: <button data-open-modal="codesModal" data-codes='{"name": …, "sku": …, "no": …}'> -------------
  document.addEventListener("click", function (e) {
    var btn = e.target.closest("[data-codes]");
    if (!btn) return;
    var box = document.getElementById("codesModal");
    if (!box) return;
    var d = JSON.parse(btn.dataset.codes), holder = box.querySelector("[data-logo]"), logo = holder ? holder.dataset.logo : "";
    box.querySelector("[data-codes-name]").textContent = d.name;
    box.querySelector("[data-codes-sku]").textContent = d.sku;
    box.querySelector("[data-codes-bar]").innerHTML = barcodeSvg(d.sku);
    box.querySelector("[data-codes-no]").textContent = d.no || "—";
    var qr = box.querySelector("[data-codes-qr]");
    qr.innerHTML = d.no ? qrSvg(d.no, logo) : "";
    qr.parentNode.hidden = !d.no;
  }, true);

  // Print: the three codes alone, on a page of their own (a hidden frame, so no pop-up window is needed).
  document.addEventListener("click", function (e) {
    var btn = e.target.closest("[data-codes-print]");
    if (!btn) return;
    var sheet = document.querySelector("#codesModal [data-codes-sheet]");
    if (!sheet) return;
    var old = document.getElementById("codesPrintFrame");
    if (old) old.remove();
    var frame = document.createElement("iframe");
    frame.id = "codesPrintFrame";
    frame.setAttribute("aria-hidden", "true");
    frame.style.cssText = "position:fixed;right:0;bottom:0;width:0;height:0;border:0;visibility:hidden";
    document.body.appendChild(frame);
    var html = sheet.cloneNode(true);
    html.querySelectorAll("image").forEach(function (im) {                // the logo: a full address in the frame
      im.setAttribute("href", new URL(im.getAttribute("href"), location.href).href);
    });
    var doc = frame.contentDocument;
    doc.open();
    doc.write('<!doctype html><html><head><meta charset="utf-8"><title>' + esc(document.querySelector("#codesModal [data-codes-name]").textContent) +
      '</title><style>@page{margin:12mm}body{margin:0;font-family:Inter,system-ui,sans-serif;color:#000;text-align:center}' +
      '.s>div{margin:0 auto 7mm}.s>div>div:first-child{font-size:9pt;font-weight:600;letter-spacing:.06em;text-transform:uppercase;color:#555}' +
      'b{display:block;font-size:16pt;margin-top:1mm}[data-codes-bar]{width:70mm;height:22mm;margin:2mm auto 0}' +
      '[data-codes-qr]{width:50mm;height:50mm;margin:2mm auto 0}svg{width:100%;height:100%;display:block}' +
      '[data-codes-sku]{font:11pt ui-monospace,monospace;letter-spacing:.2em;margin-top:1.5mm}' +
      '[data-codes-no]{font:11pt ui-monospace,monospace;margin-top:1.5mm}[hidden]{display:none}</style></head><body>' +
      '<div class="s">' + html.innerHTML + "</div></body></html>");
    doc.close();
    var go = function () { frame.contentWindow.focus(); frame.contentWindow.print(); };
    var img = doc.querySelector("image");
    if (!img) return go();
    var probe = new Image();                                              // wait for the logo before printing
    probe.onload = probe.onerror = function () { setTimeout(go, 50); };
    probe.src = img.getAttribute("href");
  });

  window.CountWellCodes = { code128: code128, barcodeSvg: barcodeSvg, qrSvg: qrSvg };
})();
