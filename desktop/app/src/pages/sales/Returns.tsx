// Returns (stock/returns.py): from a customer (Sales) or to a supplier (Purchases), each with its own number;
// the person who recorded it or an administrator. Through the bridge (sales/<ref>/return, stock/purchases/<id>/return).
import { useState } from "react";
import type { SaleRow, StockPurchase } from "../../api";
import { useLang } from "../../i18n";
import { amount } from "../../format";
import Icon from "../../components/Icon";
import { act, Field, Modal, todayIso } from "../../components/ui";

const RED = "#ef4444";

export function ReturnSale({ sale, currency, onClose, onSaved }: { sale: SaleRow; currency: string; onClose: () => void; onSaved: () => void }) {
  const { t } = useLang();
  const lines = sale.return_lines ?? [];
  const [qty, setQty] = useState<Record<number, string>>({});
  const [date, setDate] = useState(todayIso);
  const [reason, setReason] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const refund = lines.reduce((sum, l) => sum + Math.min(Number(qty[l.id]) || 0, l.sold - l.returned) * l.price, 0);

  const save = async () => {
    setBusy(true);
    setError("");
    const ids = lines.filter((l) => (qty[l.id] ?? "").trim());
    const res = await act(`sales/${encodeURIComponent(sale.ref)}/return`, {
      item_id: ids.map((l) => String(l.id)), item_qty: ids.map((l) => qty[l.id]), occurred_on: date, reason,
    });
    setBusy(false);
    if (res.ok) onSaved();
    else setError(res.errors.return_error ?? res.error ?? "");
  };

  return (
    <Modal
      wide
      title={t("Return")}
      sub={t("Items come back into stock, the money goes back to the customer")}
      icon="return"
      color={RED}
      onClose={onClose}
      foot={
        <>
          <div className="modal-total">
            {t("Money back")}
            <b>{amount(refund, currency)}</b>
          </div>
          <button type="button" className="btn" onClick={onClose}>
            {t("Cancel")}
          </button>
          <button type="button" className="btn btn-danger" onClick={save} disabled={busy || !refund}>
            <Icon name="return" size={16} />
            {busy ? t("Saving…") : t("Save return")}
          </button>
        </>
      }
    >
      {error && <div className="alert alert-bad">{error}</div>}
      <p className="muted">
        <b>{sale.customer}</b> · {sale.number}
      </p>
      <div className="table-wrap">
        <table className="table">
          <thead>
            <tr>
              <th>{t("Item")}</th>
              <th className="num">{t("Can come back")}</th>
              <th>{t("Coming back")}</th>
              <th className="num">{t("Money back")}</th>
            </tr>
          </thead>
          <tbody>
            {lines.map((l) => {
              const left = l.sold - l.returned;
              const q = Math.min(Number(qty[l.id]) || 0, left);
              return (
                <tr key={l.id}>
                  <td>
                    <b>{l.name}</b>
                    <div className="muted small">
                      {amount(l.price, currency)}
                      {l.returned ? ` · ${t("{n} already back", { n: l.returned })}` : ""}
                    </div>
                  </td>
                  <td className="num">{amount(left)}</td>
                  <td>
                    <input
                      className="input"
                      type="number"
                      min={0}
                      max={left}
                      value={qty[l.id] ?? ""}
                      placeholder="0"
                      disabled={left <= 0 || !l.in_stock_list}
                      onChange={(e) => setQty({ ...qty, [l.id]: e.target.value })}
                      aria-label={l.name}
                    />
                  </td>
                  <td className="num">{q ? amount(q * l.price) : "—"}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <div className="form-grid">
        <Field label={t("Date")}>
          <input className="input" type="date" value={date} min={sale.date} max={todayIso()} onChange={(e) => setDate(e.target.value)} />
        </Field>
        <Field label={t("Why it comes back")}>
          <input className="input" value={reason} onChange={(e) => setReason(e.target.value)} placeholder={t("e.g. damaged, wrong size")} />
        </Field>
      </div>
      <p className="hint">{t("The order stays as it was. The return gets its own number, and the money paid back is recorded in Finance.")}</p>
    </Modal>
  );
}

export function ReturnPurchase({ purchase, currency, onClose, onSaved }: { purchase: StockPurchase; currency: string; onClose: () => void; onSaved: () => void }) {
  const { t } = useLang();
  const left = Math.min(purchase.quantity - purchase.returned, purchase.in_stock);
  const [qty, setQty] = useState(left > 0 ? "1" : "0");
  const [date, setDate] = useState(todayIso);
  const [reason, setReason] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const refund = (Number(qty) || 0) * purchase.cost;

  const save = async () => {
    setBusy(true);
    setError("");
    const res = await act(`stock/purchases/${purchase.id}/return`, { quantity: qty, occurred_on: date, reason });
    setBusy(false);
    if (res.ok) onSaved();
    else setError(res.errors.return_error ?? res.error ?? "");
  };

  return (
    <Modal
      title={t("Send back")}
      sub={t("Items go back to the supplier, the money comes back")}
      icon="return"
      color={RED}
      onClose={onClose}
      foot={
        <>
          <div className="modal-total">
            {t("Money back")}
            <b>{amount(refund, currency)}</b>
          </div>
          <button type="button" className="btn" onClick={onClose}>
            {t("Cancel")}
          </button>
          <button type="button" className="btn btn-danger" onClick={save} disabled={busy || left <= 0}>
            <Icon name="return" size={16} />
            {busy ? t("Saving…") : t("Send back")}
          </button>
        </>
      }
    >
      {error && <div className="alert alert-bad">{error}</div>}
      <p className="muted">
        <b>{purchase.name}</b> · {purchase.number} · {amount(purchase.quantity)} {t("bought")}
        {purchase.returned ? ` · ${amount(purchase.returned)} ${t("already sent back")}` : ""} · {amount(purchase.cost, currency)} {t("each")}
      </p>
      <Field label={`${t("How many go back")} (QoP)`}>
        <input className="input input-big" type="number" min={1} max={left} value={qty} onChange={(e) => setQty(e.target.value)} autoFocus />
      </Field>
      <div className="form-grid">
        <Field label={t("Date")}>
          <input className="input" type="date" value={date} min={purchase.date} max={todayIso()} onChange={(e) => setDate(e.target.value)} />
        </Field>
        <Field label={t("Why they go back")}>
          <input className="input" value={reason} onChange={(e) => setReason(e.target.value)} placeholder={t("e.g. damaged, wrong size")} />
        </Field>
      </div>
      <p className="hint">{t("The purchase stays as it was. The return gets its own number, and the money back is recorded in Finance.")}</p>
    </Modal>
  );
}
