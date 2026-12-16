// Buy stock: refill an item (search it) or add a new one. It arrives in Bulk H/W and is recorded as an expense.
import { useMemo, useState } from "react";
import { call, fieldErrors, ApiError, type StockPage } from "../../api";
import { useLang } from "../../i18n";
import { amount } from "../../format";
import Icon from "../../components/Icon";
import { Field, Modal, toast, todayIso } from "../../components/ui";

export default function BuyStock({ page, refill, onClose, onSaved }: { page: StockPage; refill?: number; onClose: () => void; onSaved: () => void }) {
  const { t } = useLang();
  const [mode, setMode] = useState<"refill" | "new">(page.products.length ? "refill" : "new");
  const [search, setSearch] = useState(() => {
    const p = page.products.find((x) => x.id === refill);
    return p ? `${p.name} · ${p.sku}` : "";
  });
  const [name, setName] = useState("");
  const [quantity, setQuantity] = useState("1");
  const [cost, setCost] = useState("");
  const [date, setDate] = useState(todayIso);
  const [notes, setNotes] = useState("");
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const byLabel = useMemo(() => new Map(page.products.map((p) => [`${p.name} · ${p.sku}`, p])), [page.products]);
  const product = byLabel.get(search);
  const total = (Number(quantity) || 0) * (Number(cost) || 0);

  const save = async () => {
    setBusy(true);
    setErrors({});
    try {
      const res = await call<{ message: string }>("/stock/buy", {
        method: "POST",
        body: { mode, product_id: product?.id ?? "", name, quantity, unit_cost: cost, date, notes },
      });
      toast(res.message);
      onSaved();
    } catch (e) {
      const f = fieldErrors(e);
      setErrors(Object.keys(f).length ? f : { notes: e instanceof ApiError ? e.message : "Something went wrong." });
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal
      title={t("Buy stock")}
      sub={t("It arrives in Bulk H/W and is recorded as an expense")}
      icon="cart"
      color="#f97316"
      onClose={onClose}
      foot={
        <>
          <div className="modal-total">
            {t("Total")}
            <b>{amount(total, page.currency)}</b>
          </div>
          <button type="button" className="btn" onClick={onClose}>
            {t("Cancel")}
          </button>
          <button type="button" className="btn btn-pri" onClick={save} disabled={busy}>
            <Icon name="check" size={16} />
            {busy ? t("Saving…") : t("Save purchase")}
          </button>
        </>
      }
    >
      <div className="seg">
        <button type="button" className={mode === "refill" ? "on" : ""} onClick={() => setMode("refill")} disabled={!page.products.length}>
          {t("Refill an item")}
        </button>
        <button type="button" className={mode === "new" ? "on" : ""} onClick={() => setMode("new")}>
          {t("New item")}
        </button>
      </div>
      {mode === "refill" ? (
        <Field
          label={t("Item")}
          error={errors.product_id}
          hint={product ? `${amount(product.quantity)} ${product.unit} ${t("in stock")} · ${t("last cost")} ${amount(product.cost, page.currency)}` : undefined}
        >
          <input
            className="input"
            list="cwBuyProducts"
            value={search}
            placeholder={t("Search an item…")}
            autoFocus
            onChange={(e) => {
              setSearch(e.target.value);
              const p = byLabel.get(e.target.value);
              if (p && !cost) setCost(String(p.cost));
            }}
          />
          <datalist id="cwBuyProducts">
            {page.products.map((p) => (
              <option key={p.id} value={`${p.name} · ${p.sku}`} />
            ))}
          </datalist>
        </Field>
      ) : (
        <Field label={t("Product name")} error={errors.name}>
          <input className="input" value={name} onChange={(e) => setName(e.target.value)} autoFocus />
        </Field>
      )}
      <div className="form-grid form-grid-3">
        <Field label={t("Quantity")} error={errors.quantity}>
          <input className="input" type="number" min={1} value={quantity} onChange={(e) => setQuantity(e.target.value)} />
        </Field>
        <Field label={t("Cost per item")} error={errors.unit_cost}>
          <input className="input" type="number" min={1} step="any" value={cost} onChange={(e) => setCost(e.target.value)} />
        </Field>
        <Field label={t("Date")} error={errors.purchased_on}>
          <input className="input" type="date" value={date} max={todayIso()} onChange={(e) => setDate(e.target.value)} />
        </Field>
      </div>
      <Field label={t("Notes")} error={errors.notes} hint={t("e.g. supplier or how it was paid")}>
        <input className="input" value={notes} onChange={(e) => setNotes(e.target.value)} />
      </Field>
    </Modal>
  );
}
