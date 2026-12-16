// Stock actions: move, price (with the calculator), minimum, locations, labels, purchases, photos, codes — all through
// the website's forms (bridge.py).
import { useEffect, useMemo, useRef, useState } from "react";
import { webAction, webFile, webFileUrl, type Me, type StockPage, type StockProduct, type StockPurchase } from "../../api";
import { useLang } from "../../i18n";
import { amount } from "../../format";
import Icon from "../../components/Icon";
import { act, Confirm, download, Field, Modal, toast, todayIso } from "../../components/ui";
import { barcodeSvg, loadQR, printHtml, qrSvg } from "../../lib/codes";

const ORANGE = "#f97316";

// ---- Move -----------------------------------------------------------------------------------------

export function MoveStock({ page, product, from, onClose, onSaved }: {
  page: StockPage;
  product?: number;
  from?: number;
  onClose: () => void;
  onSaved: () => void;
}) {
  const { t } = useLang();
  const [productId, setProductId] = useState(product ? String(product) : "");
  const p = page.products.find((x) => String(x.id) === productId);
  const places = p?.where ?? [];
  const [fromId, setFromId] = useState(from ? String(from) : "");
  const [toId, setToId] = useState("");
  const [newName, setNewName] = useState("");
  const [qty, setQty] = useState("");
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);

  // The first place that holds it, and all of it, to start with
  useEffect(() => {
    if (!p) return;
    const start = places.find((w) => String(w.id) === fromId) ?? places[0];
    if (start && String(start.id) !== fromId) setFromId(String(start.id));
  }, [productId]); // eslint-disable-line react-hooks/exhaustive-deps
  const source = places.find((w) => String(w.id) === fromId);
  useEffect(() => {
    if (source) setQty(String(source.quantity));
  }, [fromId, productId]); // eslint-disable-line react-hooks/exhaustive-deps

  const save = async () => {
    setBusy(true);
    setErrors({});
    const res = await act("stock/move", {
      "move-product_id": productId,
      "move-from_location": fromId,
      "move-to_location": toId,
      "move-new_location": toId === "new" ? newName : "",
      "move-quantity": qty,
    });
    setBusy(false);
    if (res.ok) onSaved();
    else setErrors(res.errors);
  };

  return (
    <Modal
      title={t("Move stock")}
      sub={t("From one location to another. Into a location that already has it: a refill.")}
      icon="swap"
      color="#8b5cf6"
      onClose={onClose}
      foot={
        <>
          <button type="button" className="btn" onClick={onClose}>
            {t("Cancel")}
          </button>
          <button type="button" className="btn btn-pri" onClick={save} disabled={busy}>
            <Icon name="check" size={16} />
            {busy ? t("Saving…") : t("Move")}
          </button>
        </>
      }
    >
      <Field label={t("Item")} error={errors.product_id}>
        <select className="input" value={productId} onChange={(e) => { setProductId(e.target.value); setFromId(""); }} disabled={Boolean(product)}>
          <option value="">{t("Choose…")}</option>
          {page.products.filter((x) => x.quantity > 0).map((x) => (
            <option key={x.id} value={x.id}>
              {x.name} · {x.sku}
            </option>
          ))}
        </select>
      </Field>
      <div className="form-grid">
        <Field label={t("From")} error={errors.from_location}>
          <select className="input" value={fromId} onChange={(e) => setFromId(e.target.value)} disabled={!p}>
            {places.map((w) => (
              <option key={w.id} value={w.id}>
                {w.name} ({amount(w.quantity)})
              </option>
            ))}
          </select>
        </Field>
        <Field label={t("To")} error={errors.to_location}>
          <select className="input" value={toId} onChange={(e) => setToId(e.target.value)}>
            <option value="">{t("Choose…")}</option>
            {page.all_locations.filter((l) => String(l.id) !== fromId).map((l) => (
              <option key={l.id} value={l.id}>
                {l.name}
                {p?.where.some((w) => w.id === l.id) ? ` · ${t("refill")}` : ""}
              </option>
            ))}
            {page.can_place && <option value="new">+ {t("New location…")}</option>}
          </select>
        </Field>
      </div>
      {toId === "new" && (
        <Field label={t("New location")} error={errors.new_location}>
          <input className="input" value={newName} onChange={(e) => setNewName(e.target.value)} placeholder={t("e.g. Shelf A")} autoFocus />
        </Field>
      )}
      <Field label={t("Quantity to move")} error={errors.quantity} hint={source ? t("{n} there now", { n: amount(source.quantity) }) : undefined}>
        <input className="input" type="number" min={1} max={source?.quantity} value={qty} onChange={(e) => setQty(e.target.value)} />
      </Field>
    </Modal>
  );
}

// ---- Price (with the calculator) --------------------------------------------------------------------

function tidy(value: number, decimals: boolean): number {
  const minor = Math.round(decimals ? value * 100 : value);
  if (minor <= 0) return 0;
  const step = decimals ? (minor >= 10_000 ? 50 : minor >= 1_000 ? 10 : 1) : minor >= 1_000 ? 50 : minor >= 100 ? 10 : 1;
  const out = Math.ceil(minor / step) * step;
  return decimals ? out / 100 : out;
}

export function SetPrice({ page, product, onClose, onSaved }: { page: StockPage; product: StockProduct; onClose: () => void; onSaved: () => void }) {
  const { t } = useLang();
  const s = page.pricing;
  const [transport, setTransport] = useState(String(s?.transport ?? 0));
  const [expenses, setExpenses] = useState(String(s?.expenses ?? 0));
  const [keep, setKeep] = useState(String(s?.keep ?? 25));
  const [price, setPrice] = useState(String(product.price));
  const [tax, setTax] = useState(product.tax ? String(product.tax) : "");
  const rates = page.tax_rates ?? [];
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const decimals = Boolean(page.decimals);
  const suggested = tidy(product.cost * (1 + (Number(transport) || 0) / 100) * (1 + ((Number(expenses) || 0) + (Number(keep) || 0)) / 100), decimals);
  const margin = Number(price) > 0 ? ((Number(price) - product.cost) * 100) / Number(price) : null;

  const save = async () => {
    setBusy(true);
    setErrors({});
    const res = await act(`stock/${encodeURIComponent(product.ref)}/price`, {
      selling_price: price, transport_pct: transport, expenses_pct: expenses, keep_pct: keep,
      ...(rates.length ? { tax_rate: tax } : {}),          // Settings → Receipts and tax: the rate it is sold with
    });
    setBusy(false);
    if (res.ok) onSaved();
    else setErrors(res.errors);
  };

  return (
    <Modal
      title={t("Selling price")}
      sub={`${product.name} · ${t("costs")} ${amount(product.cost, page.currency)}`}
      icon="cash"
      color="#10b981"
      onClose={onClose}
      foot={
        <>
          <button type="button" className="btn" onClick={onClose}>
            {t("Cancel")}
          </button>
          <button type="button" className="btn btn-pri" onClick={save} disabled={busy}>
            <Icon name="check" size={16} />
            {busy ? t("Saving…") : t("Save price")}
          </button>
        </>
      }
    >
      <div className="calc">
        <div className="calc-head">
          <b>{t("Price calculator")}</b>
          <span className="muted small">{t("cost × (1 + transport) × (1 + expenses + keep)")}</span>
        </div>
        <div className="form-grid form-grid-3">
          <Field label={t("Transport %")} error={errors.transport_pct}>
            <input className="input" type="number" min={0} step="0.1" value={transport} onChange={(e) => setTransport(e.target.value)} />
          </Field>
          <Field
            label={t("Expenses %")}
            error={errors.expenses_pct}
            hint={s?.expenses_known ? t("From your last 3 months") : t("Not enough numbers yet")}
          >
            <input className="input" type="number" min={0} step="0.1" value={expenses} onChange={(e) => setExpenses(e.target.value)} />
          </Field>
          <Field label={t("You keep %")} error={errors.keep_pct}>
            <input className="input" type="number" min={0} step="0.1" value={keep} onChange={(e) => setKeep(e.target.value)} />
          </Field>
        </div>
        <div className="calc-out">
          <span>
            {t("Suggested price")} <b>{amount(suggested, page.currency)}</b>
          </span>
          <button type="button" className="btn btn-sm" onClick={() => setPrice(String(suggested))}>
            <Icon name="arrow_down" size={14} />
            {t("Use it")}
          </button>
        </div>
      </div>
      <Field
        label={t("Selling price")}
        error={errors.selling_price}
        hint={margin !== null ? t("You keep {pct}% of the price after the cost.", { pct: margin.toFixed(1) }) : undefined}
      >
        <input className="input input-big" type="number" min={0} step="any" value={price} onChange={(e) => setPrice(e.target.value)} />
      </Field>
      {rates.length > 0 && (
        <Field label={t("Tax")} hint={t("The tax inside this price, printed on the receipt.")}>
          <select className="input" value={tax} onChange={(e) => setTax(e.target.value)}>
            <option value="">{t("Default")} ({rates.find((r) => r.default)?.label ?? "—"})</option>
            {rates.map((r) => (
              <option key={r.id} value={r.id}>
                {r.label}
              </option>
            ))}
          </select>
        </Field>
      )}
    </Modal>
  );
}

// ---- Minimum ----------------------------------------------------------------------------------------

export function SetMinimum({ product, onClose, onSaved }: { product: StockProduct; onClose: () => void; onSaved: () => void }) {
  const { t } = useLang();
  const [value, setValue] = useState(String(product.min_level));
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const save = async () => {
    setBusy(true);
    const res = await act(`stock/${encodeURIComponent(product.ref)}/minimum`, { min_level: value });
    setBusy(false);
    if (res.ok) onSaved();
    else setError(res.errors.min_level ?? res.error ?? "");
  };
  return (
    <Modal
      title={t("Minimum level")}
      sub={`${product.name} · ${amount(product.quantity)} ${product.unit} ${t("in stock")}`}
      icon="warn"
      color="#eab308"
      onClose={onClose}
      foot={
        <>
          <button type="button" className="btn" onClick={onClose}>
            {t("Cancel")}
          </button>
          <button type="button" className="btn btn-pri" onClick={save} disabled={busy}>
            <Icon name="check" size={16} />
            {t("Save")}
          </button>
        </>
      }
    >
      <Field label={t("Minimum level")} error={error} hint={t("Below it, the item shows as Low and administrators are alerted.")}>
        <input className="input input-big" type="number" min={0} value={value} onChange={(e) => setValue(e.target.value)} autoFocus />
      </Field>
    </Modal>
  );
}

// ---- Locations --------------------------------------------------------------------------------------

export function LocationModal({ location, onClose, onSaved }: { location: { id: number; name: string } | null; onClose: () => void; onSaved: () => void }) {
  const { t } = useLang();
  const [name, setName] = useState(location?.name ?? "");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const save = async () => {
    setBusy(true);
    const res = await act("stock/locations", { "loc-location_id": location ? String(location.id) : "", "loc-name": name });
    setBusy(false);
    if (res.ok) onSaved();
    else setError(res.errors.name ?? res.error ?? "");
  };
  return (
    <Modal
      title={location ? t("Rename location") : t("Add location")}
      sub={location ? location.name : t("A shelf, a room, a store … anywhere stock is kept")}
      icon="box"
      color={ORANGE}
      onClose={onClose}
      foot={
        <>
          <button type="button" className="btn" onClick={onClose}>
            {t("Cancel")}
          </button>
          <button type="button" className="btn btn-pri" onClick={save} disabled={busy}>
            <Icon name="check" size={16} />
            {t("Save")}
          </button>
        </>
      }
    >
      <form onSubmit={(e) => { e.preventDefault(); save(); }}>
        <Field label={t("Location name")} error={error}>
          <input className="input" value={name} onChange={(e) => setName(e.target.value)} placeholder={t("e.g. Shelf A")} maxLength={60} autoFocus />
        </Field>
      </form>
    </Modal>
  );
}

// ---- Location labels (PDF) --------------------------------------------------------------------------

const LABEL_LIMITS: Record<string, [number, number, string]> = {
  w: [10, 200, "The sticker's length must be between 10 and 200 mm."],
  h: [5, 100, "The sticker's height must be between 5 and 100 mm."],
  margin: [0, 30, "The margin must be between 0 and 30 mm."],
  gap: [0, 20, "The gap must be between 0 and 20 mm."],
};

export function PrintLabels({ onClose }: { onClose: () => void }) {
  const { t } = useLang();
  const [v, setV] = useState<Record<string, string>>({ w: "60", h: "12", margin: "10", gap: "2", paper: "A4", which: "all" });
  const [cut, setCut] = useState(true);
  const [barcode, setBarcode] = useState(false);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const set = (k: string) => (e: { target: { value: string } }) => setV((o) => ({ ...o, [k]: e.target.value }));

  const make = async () => {
    const bad: Record<string, string> = {};
    for (const [k, [low, high, msg]] of Object.entries(LABEL_LIMITS)) {
      const n = Number(String(v[k]).replace(",", "."));
      if (!Number.isFinite(n) || n < low || n > high) bad[k] = t(msg);
    }
    setErrors(bad);
    if (Object.keys(bad).length) return;
    setBusy(true);
    const q = new URLSearchParams({ ...v, cut: cut ? "1" : "", barcode: barcode ? "1" : "" });
    const { url, error } = await webFile(`stock/locations/labels.pdf?${q}`);
    setBusy(false);
    if (!url) {
      toast(t(error ?? "That file couldn't be made."), "bad");
      return;
    }
    download(url, "location-labels.pdf");
    toast(t("The labels are saved in your Downloads. Open the PDF to print it."), "info");
    onClose();
  };

  return (
    <Modal
      title={t("Print labels")}
      sub={t("Every location name in capitals, as many per page as the sticker size allows")}
      icon="print"
      color={ORANGE}
      onClose={onClose}
      foot={
        <>
          <button type="button" className="btn" onClick={onClose}>
            {t("Cancel")}
          </button>
          <button type="button" className="btn btn-pri" onClick={make} disabled={busy}>
            <Icon name="download" size={16} />
            {busy ? t("Making the PDF…") : t("Download PDF")}
          </button>
        </>
      }
    >
      <div className="form-grid">
        <Field label={t("Sticker length (mm)")} error={errors.w}>
          <input className="input" type="number" value={v.w} onChange={set("w")} />
        </Field>
        <Field label={t("Sticker height (mm)")} error={errors.h}>
          <input className="input" type="number" value={v.h} onChange={set("h")} />
        </Field>
        <Field label={t("Margin (mm)")} error={errors.margin}>
          <input className="input" type="number" value={v.margin} onChange={set("margin")} />
        </Field>
        <Field label={t("Gap (mm)")} error={errors.gap}>
          <input className="input" type="number" value={v.gap} onChange={set("gap")} />
        </Field>
        <Field label={t("Paper")}>
          <select className="input" value={v.paper} onChange={set("paper")}>
            <option>A4</option>
            <option>Letter</option>
            <option>A5</option>
          </select>
        </Field>
        <Field label={t("Which locations")}>
          <select className="input" value={v.which} onChange={set("which")}>
            <option value="all">{t("All locations")}</option>
            <option value="stocked">{t("Only those with stock")}</option>
          </select>
        </Field>
      </div>
      <label className="check">
        <input type="checkbox" checked={cut} onChange={(e) => setCut(e.target.checked)} />
        {t("Cutting lines")}
      </label>
      <label className="check">
        <input type="checkbox" checked={barcode} onChange={(e) => setBarcode(e.target.checked)} />
        {t("Add a barcode")}
      </label>
    </Modal>
  );
}

// ---- Purchases: edit, photos, codes -----------------------------------------------------------------

export function EditPurchase({ page, purchase, onClose, onSaved }: { page: StockPage; purchase: StockPurchase; onClose: () => void; onSaved: () => void }) {
  const { t } = useLang();
  const [qty, setQty] = useState(String(purchase.quantity));
  const [cost, setCost] = useState(String(purchase.cost));
  const [date, setDate] = useState(purchase.date);
  const [note, setNote] = useState(purchase.notes);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [asking, setAsking] = useState(false);
  const save = async () => {
    setBusy(true);
    setErrors({});
    const res = await act(`stock/purchases/${purchase.id}/edit`, {
      "purchase-quantity": qty,
      "purchase-unit_cost": cost,
      "purchase-occurred_on": date,
      "purchase-note": note,
    });
    setBusy(false);
    if (res.ok) onSaved();
    else setErrors(res.errors);
  };
  return (
    <>
      <Modal
        title={`${t("Edit purchase")} ${purchase.number}`}
        sub={`${purchase.name} · ${purchase.sku}`}
        icon="edit"
        color={ORANGE}
        onClose={onClose}
        foot={
          <>
            <div className="modal-total">
              {t("Total")}
              <b>{amount((Number(qty) || 0) * (Number(cost) || 0), page.currency)}</b>
            </div>
            <button type="button" className="btn btn-danger-ghost" onClick={() => setAsking(true)}>
              <Icon name="trash" size={16} />
              {t("Delete")}
            </button>
            <button type="button" className="btn" onClick={onClose}>
              {t("Cancel")}
            </button>
            <button type="button" className="btn btn-pri" onClick={save} disabled={busy}>
              <Icon name="check" size={16} />
              {busy ? t("Saving…") : t("Save changes")}
            </button>
          </>
        }
      >
        <div className="form-grid">
          <Field label={t("Quantity")} error={errors.quantity}>
            <input className="input" type="number" min={1} value={qty} onChange={(e) => setQty(e.target.value)} />
          </Field>
          <Field label={t("Cost per item")} error={errors.unit_cost}>
            <input className="input" type="number" min={1} step="any" value={cost} onChange={(e) => setCost(e.target.value)} />
          </Field>
          <Field label={t("Date")} error={errors.occurred_on}>
            <input className="input" type="date" value={date} max={todayIso()} onChange={(e) => setDate(e.target.value)} />
          </Field>
        </div>
        <Field label={t("Notes")} error={errors.note}>
          <input className="input" value={note} onChange={(e) => setNote(e.target.value)} />
        </Field>
        <p className="hint">{t("Stock and the expense in Finance change with it. Items already sold can't be un-bought.")}</p>
      </Modal>
      {asking && (
        <Confirm
          title={t("Delete purchase {no}?", { no: purchase.number })}
          text={t("Its items leave stock and its expense leaves Finance. This can't be undone.")}
          action={t("Delete purchase")}
          onClose={() => setAsking(false)}
          onYes={async () => {
            const res = await act(`stock/purchases/${purchase.id}/delete`);
            setAsking(false);
            if (res.ok) onSaved();
          }}
        />
      )}
    </>
  );
}

/** A photo of the website, loaded with the sign-in (it can't be a plain address). */
function WebImage({ path, alt, onOpen, onReady }: { path: string; alt: string; onOpen?: (url: string) => void; onReady?: (url: string) => void }) {
  const [url, setUrl] = useState<string | null>(null);
  useEffect(() => {
    let alive = true;
    let made: string | null = null;
    webFileUrl(path).then((u) => {
      made = u;
      if (alive) {
        setUrl(u);
        if (u) onReady?.(u);
      } else if (u) URL.revokeObjectURL(u);
    });
    return () => {
      alive = false;
      if (made) URL.revokeObjectURL(made);
    };
  }, [path]); // eslint-disable-line react-hooks/exhaustive-deps
  return url ? (
    <img src={url} alt={alt} onClick={() => onOpen?.(url)} />
  ) : (
    <span className="photo-wait">
      <Icon name="camera" size={22} />
    </span>
  );
}

export function PhotosModal({ purchase, admin, onClose, onChanged }: { purchase: StockPurchase; admin: boolean; onClose: () => void; onChanged: () => void }) {
  const { t } = useLang();
  const [codes, setCodes] = useState<string[]>(purchase.photos);
  const [most, setMost] = useState(4);
  const [busy, setBusy] = useState(false);
  // The photo opened big: a pop-up a little bigger than this one (never the whole screen), ‹ › through the others
  const [big, setBig] = useState<number | null>(null);
  const urls = useRef<Record<string, string>>({});
  const [error, setError] = useState("");
  useEffect(() => {
    if (big === null) return;
    const keys = (e: KeyboardEvent) => {
      if (e.key === "Escape") setBig(null);
      else if (e.key === "ArrowLeft") setBig((i) => (i === null ? i : (i - 1 + codes.length) % codes.length));
      else if (e.key === "ArrowRight") setBig((i) => (i === null ? i : (i + 1) % codes.length));
      else return;
      e.stopImmediatePropagation(); // Escape closes the big photo, not the photos pop-up under it
      e.preventDefault();
    };
    window.addEventListener("keydown", keys, true);
    return () => window.removeEventListener("keydown", keys, true);
  }, [big, codes.length]);
  const bigUrl = big !== null && codes[big] ? urls.current[codes[big]] : null;
  const file = useRef<HTMLInputElement>(null);
  const base = `stock/products/${purchase.product_id}/photos`;

  const answer = (json: unknown) => {
    const j = json as { photos?: { code: string }[]; most?: number; error?: string } | null;
    if (j?.photos) setCodes(j.photos.map((p) => p.code));
    if (j?.most) setMost(j.most);
    return j;
  };

  const add = async (f: File) => {
    setError("");
    const form = new FormData();
    form.append("photo", f, f.name);
    setBusy(true);
    const res = await webAction(base, form);
    setBusy(false);
    const j = answer(res.json);
    if (res.ok) onChanged();
    else setError(j?.error || res.error || t("Something went wrong. Try again."));
  };
  const remove = async (code: string) => {
    setBusy(true);
    const res = await webAction(`${base}/${code}/delete`);
    setBusy(false);
    answer(res.json);
    if (res.ok) onChanged();
    else setError(res.error ?? "");
  };

  return (
    <Modal
      title={t("Photos of {name}", { name: purchase.name })}
      sub={t("{n} of {most} photos", { n: codes.length, most })}
      icon="camera"
      color={ORANGE}
      wide
      onClose={onClose}
      foot={
        <>
          {admin && codes.length < most && (
            <button type="button" className="btn" onClick={() => file.current?.click()} disabled={busy}>
              <Icon name="upload" size={16} />
              {busy ? t("Uploading…") : t("Add a photo")}
            </button>
          )}
          <button type="button" className="btn btn-pri" onClick={onClose}>
            {t("Close")}
          </button>
        </>
      }
    >
      {error && <div className="alert alert-bad">{error}</div>}
      {codes.length ? (
        <div className="photo-grid">
          {codes.map((code) => (
            <figure key={code} className="photo">
              <WebImage
                path={`${base}/${code}.jpg`}
                alt={purchase.name}
                onReady={(u) => {
                  urls.current[code] = u;
                }}
                onOpen={() => setBig(codes.indexOf(code))}
              />
              {admin && (
                <button type="button" className="photo-x" onClick={() => remove(code)} disabled={busy} aria-label={t("Remove")} data-tip={t("Remove")}>
                  <Icon name="trash" size={15} />
                </button>
              )}
            </figure>
          ))}
        </div>
      ) : (
        <p className="empty">{admin ? t("No photos yet. Add up to {most}.", { most }) : t("No photos yet.")}</p>
      )}
      <input
        ref={file}
        type="file"
        accept="image/jpeg,image/png,image/webp"
        hidden
        onChange={(e) => {
          const f = e.target.files?.[0];
          e.target.value = "";
          if (f) add(f);
        }}
      />
      {big !== null && bigUrl && (
        <div className="photo-big" onClick={() => setBig(null)} role="presentation">
          <div className="photo-big-box" onClick={(e) => e.stopPropagation()} role="dialog" aria-modal="true" aria-label={purchase.name}>
            <div className="photo-big-head">
              <span className="photo-big-icon">
                <Icon name="camera" size={18} />
              </span>
              <div className="grow">
                <b>{purchase.name}</b>
                <small className="muted">{t("Photo {n} of {m}", { n: big + 1, m: codes.length })}</small>
              </div>
              <button type="button" className="icon-btn" onClick={() => setBig(null)} aria-label={t("Close")} data-tip={t("Close")}>
                <Icon name="x" size={18} />
              </button>
            </div>
            <div className="photo-big-stage">
              <img src={bigUrl} alt={purchase.name} />
              {codes.length > 1 && (
                <>
                  <button type="button" className="photo-big-arrow left" onClick={() => setBig((big - 1 + codes.length) % codes.length)} aria-label={t("Previous photo")}>
                    ‹
                  </button>
                  <button type="button" className="photo-big-arrow right" onClick={() => setBig((big + 1) % codes.length)} aria-label={t("Next photo")}>
                    ›
                  </button>
                </>
              )}
            </div>
          </div>
        </div>
      )}
    </Modal>
  );
}

const PRINT_CSS =
  "@page{margin:12mm}body{margin:0;font-family:Inter,system-ui,sans-serif;color:#000;text-align:center}" +
  ".s>div{margin:0 auto 7mm}.lbl{font-size:9pt;font-weight:600;letter-spacing:.06em;text-transform:uppercase;color:#555}" +
  "b{display:block;font-size:16pt;margin-top:1mm}.bar{width:70mm;height:22mm;margin:2mm auto 0}" +
  ".qr{width:50mm;height:50mm;margin:2mm auto 0}svg{width:100%;height:100%;display:block}" +
  ".sku{font:11pt ui-monospace,monospace;letter-spacing:.2em;margin-top:1.5mm}.no{font:11pt ui-monospace,monospace;margin-top:1.5mm}";

export function CodesModal({ me, purchase, onClose }: { me: Me; purchase: StockPurchase; onClose: () => void }) {
  const { t } = useLang();
  const [qr, setQr] = useState("");
  const bar = useMemo(() => barcodeSvg(purchase.sku), [purchase.sku]);
  useEffect(() => {
    if (!purchase.number) return;
    loadQR().then((lib) => lib && setQr(qrSvg(lib, purchase.number, me.business.logo)));
  }, [purchase.number, me.business.logo]);

  const print = () => {
    const esc = (s: string) => s.replace(/[&<>]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" })[c] as string);
    const body =
      `<div class="s"><div><div class="lbl">${esc(t("Item"))}</div><b>${esc(purchase.name)}</b></div>` +
      `<div><div class="lbl">SKU</div><div class="bar">${bar}</div><div class="sku">${esc(purchase.sku)}</div></div>` +
      (qr ? `<div><div class="lbl">${esc(t("Purchase #"))}</div><div class="qr">${qr}</div><div class="no">${esc(purchase.number)}</div></div>` : "") +
      "</div>";
    printHtml(purchase.name, body, PRINT_CSS);
  };

  return (
    <Modal
      title={t("Product codes")}
      sub={t("Print them and stick them on the item or its shelf")}
      icon="qr"
      color={ORANGE}
      onClose={onClose}
      foot={
        <>
          <button type="button" className="btn" onClick={onClose}>
            {t("Close")}
          </button>
          <button type="button" className="btn btn-pri" onClick={print}>
            <Icon name="print" size={16} />
            {t("Print")}
          </button>
        </>
      }
    >
      <div className="codes">
        <div>
          <div className="codes-label">{t("Item")}</div>
          <b className="codes-name">{purchase.name}</b>
        </div>
        <div>
          <div className="codes-label">SKU</div>
          <div className="codes-bar" dangerouslySetInnerHTML={{ __html: bar }} />
          <div className="mono codes-sku">{purchase.sku}</div>
        </div>
        {purchase.number && (
          <div>
            <div className="codes-label">{t("Purchase #")}</div>
            <div className="codes-qr" dangerouslySetInnerHTML={{ __html: qr }} />
            <div className="mono">{purchase.number}</div>
          </div>
        )}
      </div>
    </Modal>
  );
}
