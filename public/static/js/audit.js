/* The auditor's job (Audit jobs): saved to the server a moment after typing stops and at once to localStorage (cw-audit:<token>);
   photos shrunk to 1600 px JPEG; signature on a canvas; requests carry X-Audit: 1 and the CSRF token. */
(function () {
  "use strict";
  const form = document.getElementById("auditForm");
  if (!form) return;
  const W = JSON.parse(form.dataset.words || "{}");
  const KEY = "cw-audit:" + form.dataset.token;
  const status = document.getElementById("auditSaved"), bar = document.getElementById("auditBar"), count = document.getElementById("auditCount");
  const token = document.querySelector('meta[name="csrf-token"]');
  const HEAD = { "X-Audit": "1", "X-CSRFToken": token ? token.content : "" };

  // ---------------------------------------------------------------- what is on the page, as the server expects it
  function collect() {
    const out = { stock: {}, found: [], cash: [], documents: {}, assets: {}, checklist: {}, notes: "" };
    form.querySelectorAll("[data-line]").forEach(line => {
      const kind = line.dataset.kind, id = line.dataset.line, val = f => { const el = line.querySelector(`[data-f="${f}"]`); return el ? el.value.trim() : ""; };
      const picked = () => { const r = line.querySelector('input[type="radio"]:checked'); return r ? r.value : null; };
      if (kind === "stock") out.stock[id] = { count: val("count"), damaged: val("damaged"), note: val("note") };
      else if (kind === "documents") out.documents[id] = { status: picked(), note: val("note") };
      else if (kind === "checklist") out.checklist[id] = { answer: picked(), note: val("note") };
      else if (kind === "assets") out.assets[id] = { count: val("count"), condition: picked(), note: val("note") };
    });
    form.querySelectorAll("[data-found-row]").forEach(r => out.found.push({
      name: r.querySelector('[data-f="name"]').value, quantity: r.querySelector('[data-f="quantity"]').value, note: r.querySelector('[data-f="note"]').value }));
    form.querySelectorAll("[data-cash-row]").forEach(r => out.cash.push({
      place: r.querySelector('[data-f="place"]').value, amount: r.querySelector('[data-f="amount"]').value }));
    const notes = form.querySelector("[data-notes]");
    out.notes = notes ? notes.value : "";
    return out;
  }

  function apply(data) {                                // the copy kept on this device, back into the boxes
    Object.entries(data.stock || {}).forEach(([id, v]) => {
      const line = form.querySelector(`[data-line="${id}"][data-kind="stock"]`); if (!line) return;
      ["count", "damaged", "note"].forEach(f => { const el = line.querySelector(`[data-f="${f}"]`); if (el && v[f] != null) el.value = v[f]; });
    });
    [["documents", "status"], ["checklist", "answer"], ["assets", "condition"]].forEach(([kind, f]) => {
      Object.entries(data[kind] || {}).forEach(([id, v]) => {
        const line = form.querySelector(`[data-line="${id}"][data-kind="${kind}"]`); if (!line) return;
        if (v[f]) { const r = line.querySelector(`input[type="radio"][value="${v[f]}"]`); if (r) r.checked = true; }
        const note = line.querySelector('[data-f="note"]'); if (note && v.note != null) note.value = v.note;
        const c = line.querySelector('[data-f="count"]'); if (c && v.count != null) c.value = v.count;
      });
    });
    const rows = (box, tpl, list, fields) => {
      if (!box || !list || !list.length) return;
      box.replaceChildren();
      list.forEach(item => { const row = tpl.content.firstElementChild.cloneNode(true);
        fields.forEach(f => { row.querySelector(`[data-f="${f}"]`).value = item[f] == null ? "" : item[f]; }); box.append(row); });
    };
    rows(form.querySelector("[data-found]"), form.querySelector('[data-template="found"]'), data.found, ["name", "quantity", "note"]);
    rows(form.querySelector("[data-cash]"), form.querySelector('[data-template="cash"]'), data.cash, ["place", "amount"]);
    const notes = form.querySelector("[data-notes]"); if (notes && data.notes != null) notes.value = data.notes;
  }

  const keep = () => { try { localStorage.setItem(KEY, JSON.stringify({ at: Date.now(), data: collect() })); } catch (e) {} };
  const say = text => { status.textContent = text; };

  // ---------------------------------------------------------------- saving
  let timer = null, busy = false, again = false;
  async function save() {
    if (busy) { again = true; return; }
    busy = true; say(W.saving);
    try {
      const res = await fetch(form.dataset.save, { method: "POST", credentials: "same-origin",
        headers: Object.assign({ "Content-Type": "application/json" }, HEAD), body: JSON.stringify(collect()) });
      const out = await res.json().catch(() => ({}));
      if (res.ok && out.ok) {
        say(W.saved);
        count.textContent = `${out.done} / ${out.total}`;
        bar.style.width = (out.total ? Math.round(100 * out.done / out.total) : 0) + "%";
        try { localStorage.removeItem(KEY); } catch (e) {}
      } else if (res.status === 403 || res.status === 409) {
        location.reload();                            // signed out, or the job was closed: show why
      } else {
        say(out.error || W.offline);
      }
    } catch (e) {
      say(W.offline);
      clearTimeout(timer); timer = setTimeout(save, 8000);
    } finally {
      busy = false;
      if (again) { again = false; save(); }
    }
  }
  const changed = () => { keep(); say(W.saving); clearTimeout(timer); timer = setTimeout(save, 900); };
  form.addEventListener("input", e => { if (!e.target.closest("#part-send")) changed(); cashTotal(); });
  form.addEventListener("change", e => { if (!e.target.closest("#part-send")) changed(); });
  window.addEventListener("online", save);
  window.addEventListener("beforeunload", e => { if (busy || timer && status.textContent !== W.saved) keep(); });

  // a copy on this device that the server doesn't have yet (the internet dropped last time)
  try {
    const kept = JSON.parse(localStorage.getItem(KEY) || "null");
    if (kept && kept.data) {
      apply(kept.data);
      const note = document.getElementById("auditRestored");
      note.textContent = W.restored; note.classList.remove("hidden");
      save();
    }
  } catch (e) {}

  // ---------------------------------------------------------------- rows to add, the cash total, finding a product
  form.querySelectorAll("[data-add]").forEach(btn => btn.addEventListener("click", () => {
    const tpl = form.querySelector(`[data-template="${btn.dataset.add}"]`), box = form.querySelector(`[data-${btn.dataset.add}]`);
    const row = tpl.content.firstElementChild.cloneNode(true);
    box.append(row); row.querySelector("input").focus();
  }));
  const totalBox = form.querySelector("[data-cash-total]");
  function cashTotal() {
    if (!totalBox) return;
    let t = 0;
    form.querySelectorAll('[data-cash-row] [data-f="amount"]').forEach(i => { const n = parseFloat(String(i.value).replace(/[\s,]/g, "")); if (!isNaN(n)) t += n; });
    totalBox.textContent = t.toLocaleString(undefined, { maximumFractionDigits: 2 });
  }
  cashTotal();

  const search = form.querySelector("[data-stock-search]"), place = form.querySelector("[data-stock-place]"), todo = form.querySelector("[data-stock-todo]");
  function filter() {
    const q = (search && search.value || "").trim().toLowerCase(), p = place ? place.value : "", only = todo && todo.checked;
    form.querySelectorAll('[data-kind="stock"]').forEach(line => {
      const counted = line.querySelector('[data-f="count"]').value.trim() !== "";
      line.hidden = (q && !line.dataset.search.includes(q)) || (p && line.dataset.place !== p) || (only && counted);
    });
  }
  [search, place, todo].forEach(el => el && el.addEventListener(el === search ? "input" : "change", filter));
  // Enter in a count goes to the next one (a quick count with a numeric keypad)
  form.addEventListener("keydown", e => {
    if (e.key !== "Enter" || e.target.tagName !== "INPUT") return;
    e.preventDefault();
    if (e.target.dataset.f !== "count") return;
    const all = [...form.querySelectorAll('[data-f="count"]')].filter(i => !i.closest("[hidden]"));
    const next = all[all.indexOf(e.target) + 1]; if (next) next.focus();
  });

  // ---------------------------------------------------------------- photos
  const picker = document.getElementById("photoInput");
  let target = "general";
  function thumb(p) {
    const box = form.querySelector(`[data-thumbs="${p.target}"]`); if (!box) return;
    const wrap = document.createElement("span"); wrap.className = "relative inline-block";
    const img = document.createElement("img"), link = document.createElement("a");
    img.src = link.href = p.url || form.dataset.photoBase + p.code + ".jpg"; img.alt = ""; img.loading = "lazy";
    img.className = "size-16 rounded-lg border border-line object-cover";
    link.className = "block cursor-zoom-in"; link.dataset.viewer = "audit"; link.append(img);   // opens on this page (app.js)
    if (p.caption) link.dataset.caption = p.caption;
    Object.assign(link.dataset, { viewerTitle: W.photo || "Photo", viewerClose: W.close || "Close", viewerPrev: W.prev || "Previous photo", viewerNext: W.next || "Next photo" });
    const x = document.createElement("button"); x.type = "button"; x.textContent = "×"; x.setAttribute("aria-label", W.remove);
    x.className = "absolute -top-1.5 -right-1.5 grid size-6 place-items-center rounded-full bg-bad text-[14px] font-bold leading-none text-white shadow";
    x.addEventListener("click", async () => {
      if (!(window.Countwell && Countwell.ask ? await Countwell.ask({ title: W.removeAsk, ok: W.remove, tone: "danger" }) : confirm(W.removeAsk))) return;
      const res = await fetch(form.dataset.photoBase + p.code + "/delete", { method: "POST", credentials: "same-origin", headers: HEAD });
      if (res.ok) wrap.remove();
    });
    wrap.append(link, x); box.append(wrap);
  }
  JSON.parse(form.dataset.photosNow || "[]").forEach(thumb);
  form.addEventListener("click", e => {
    const b = e.target.closest("[data-photo]"); if (!b) return;
    target = b.dataset.photo; picker.value = ""; picker.click();
  });
  function shrink(file, max = 1600) {
    return new Promise(resolve => {
      const url = URL.createObjectURL(file), img = new Image();
      img.onload = () => {
        const s = Math.min(1, max / Math.max(img.width, img.height)), c = document.createElement("canvas");
        c.width = Math.round(img.width * s); c.height = Math.round(img.height * s);
        c.getContext("2d").drawImage(img, 0, 0, c.width, c.height);
        URL.revokeObjectURL(url);
        c.toBlob(b => resolve(b || file), "image/jpeg", 0.82);
      };
      img.onerror = () => { URL.revokeObjectURL(url); resolve(file); };
      img.src = url;
    });
  }
  picker.addEventListener("change", async () => {
    const file = picker.files && picker.files[0]; if (!file) return;
    say(W.saving);
    const body = new FormData();
    body.append("photo", await shrink(file), "photo.jpg");
    body.append("target", target);
    try {
      const res = await fetch(form.dataset.photos, { method: "POST", credentials: "same-origin", headers: HEAD, body });
      const out = await res.json().catch(() => ({}));
      if (res.ok && out.ok) { thumb(out); say(W.saved); }
      else say(out.error || W.photoFail);
    } catch (e) { say(W.photoFail); }
  });

  // ---------------------------------------------------------------- signature
  const pad = document.getElementById("sigPad"), ctx = pad.getContext("2d");
  let drawing = false, signed = false;
  function size() {
    const r = pad.getBoundingClientRect(), d = window.devicePixelRatio || 1;
    const old = signed ? pad.toDataURL() : null;
    pad.width = Math.round(r.width * d); pad.height = Math.round(r.height * d);
    ctx.setTransform(d, 0, 0, d, 0, 0);
    ctx.lineWidth = 2.4; ctx.lineCap = ctx.lineJoin = "round"; ctx.strokeStyle = "#0f172a";
    if (old) { const im = new Image(); im.onload = () => ctx.drawImage(im, 0, 0, r.width, r.height); im.src = old; }
  }
  size(); window.addEventListener("resize", size);
  const point = e => { const r = pad.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top]; };
  pad.addEventListener("pointerdown", e => { drawing = true; pad.setPointerCapture(e.pointerId); const [x, y] = point(e); ctx.beginPath(); ctx.moveTo(x, y); });
  pad.addEventListener("pointermove", e => { if (!drawing) return; const [x, y] = point(e); ctx.lineTo(x, y); ctx.stroke(); signed = true; });
  ["pointerup", "pointercancel", "pointerleave"].forEach(ev => pad.addEventListener(ev, () => { drawing = false; }));
  document.getElementById("sigClear").addEventListener("click", () => { ctx.clearRect(0, 0, pad.width, pad.height); signed = false; });

  const send = document.getElementById("sendAudit"), err = document.getElementById("sendError");

  // ---------------------------------------------------------------- send
  const fail = text => { err.textContent = text; err.classList.remove("hidden"); };
  send.addEventListener("click", async () => {
    err.classList.add("hidden");
    const missing = [...form.querySelectorAll('[data-kind="stock"] [data-f="count"]')].filter(i => i.value.trim() === "").length;
    if (missing) {
      const text = W.missing.replace("{n}", missing);
      const ok = window.Countwell && Countwell.ask ? await Countwell.ask({ title: text, ok: send.textContent.trim() }) : confirm(text);
      if (!ok) return;
    }
    if (send.disabled) return;
    send.disabled = true; const label = send.innerHTML; send.textContent = W.sending;
    try {
      const res = await fetch(form.dataset.submit, { method: "POST", credentials: "same-origin",
        headers: Object.assign({ "Content-Type": "application/json" }, HEAD),
        body: JSON.stringify({ answers: collect(), signature: signed ? pad.toDataURL("image/png") : "" }) });
      const out = await res.json().catch(() => ({}));
      if (res.ok && out.ok) { try { localStorage.removeItem(KEY); } catch (e) {} location.href = out.next; return; }
      fail(out.error || W.offline);
    } catch (e) { fail(W.offline); }
    send.disabled = false; send.innerHTML = label;
  });
})();
